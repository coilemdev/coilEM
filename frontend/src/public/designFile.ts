import { deriveParallelSlot } from './slotShapes';
import { readProfileDocument, type SolveProfileDocument } from './solveProfiles';
import { migrateProjectFile, COILEM_SCHEMA_VERSION } from '../api/projectSchema';
import { parseTorqueSpeedSettings, torqueSpeedSettings } from './torqueSpeedAnalysis';
import { applyPublicSolverSettings, cloneDefaultConfig, HOLEM50_FIELDS, PUBLIC_MAGNETO2D_SETTINGS } from './model';
import type { MotorConfig, PublicSolverId } from './model';
import { readMagnetLossInputs } from './magnetLossInputs';
import { effectiveRotorLossOptions } from './analysisOptions';
import { parseCustomSteels } from './customSteel';
import type { WireSpec } from './performance';
import { PUBLISHED_REFERENCES, publishedReference, type PublishedReferenceId } from './publishedReferences';

/**
 * Local `.coilem` design files, with legacy `.openem` import compatibility.
 *
 * The payload is the same plain JSON the desktop workflow writes:
 * `{ openem_schema_version, openem_version, name, ...config }`. Loading is
 * shape-tolerant on purpose: unknown keys are ignored, missing sections fall
 * back to the example design, a stator without tooth-shoe settings loads
 * without shoes (`LOADED_STATOR_FALLBACKS`), legacy mesher names are
 * read as Gmsh, and files stamped by a newer schema
 * still load with their unknown settings dropped.
 *
 * It is the *same* format the desktop workflow reads, so the version and the
 * migrations come from `api/projectSchema` rather than being restated here.
 * They diverged once: this module declared 2 while the desktop app moved to 3,
 * so a design saved here was re-migrated on the way in (the v3 default's
 * 25.6mm tooth became 37.1mm) and an old v2 file opened here was never
 * migrated at all.
 */

export const DESIGN_FILE_EXTENSION = '.coilem';
export const DESIGN_FILE_ACCEPT = `${DESIGN_FILE_EXTENSION},.openem,.json,application/json`;
export const DESIGN_FILE_SCHEMA_VERSION = COILEM_SCHEMA_VERSION;
/** Application version stamped into saved designs; tests/test_public_candidate.py keeps it in sync. */
export const COILEM_APP_VERSION = '0.8.0';

export interface ParsedDesignFile {
  name: string | null;
  config: MotorConfig;
  declaredSchemaVersion: number;
  fromFuture: boolean;
  solverSettingsNotice: string | null;
  runSetups?: SolveProfileDocument;
  /** Saved run setups that could not be read; the motor still opens without them. */
  runSetupsNotice: string | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

const WINDING_TYPES = new Set(['concentrated', 'distributed']);
const IPM_TOPOLOGIES = new Set(['flat_buried', 'v_shape', 'pyleecan_holem50']);
const FLAT_BURIED_MAGNET_SHAPES = new Set(['straight', 'legacy_arc']);
const SOLVE_QUALITIES = new Set(['quick', 'standard', 'fine', 'custom']);
const MESH_DENSITIES = new Set(['coarse', 'normal', 'fine', 'very_fine']);
const MESHERS = new Set(['gmsh', 'triangle', 'magnetomesh']);
const NONLINEAR_SOLVERS = new Set(['picard', 'newton']);
const SOLVE_SYMMETRIES = new Set(['auto', 'full']);
const CURRENT_CONVENTIONS = new Set(['rms', 'peak', 'plateau']);
const EXCITATION_MODES = new Set(['sinusoidal', 'ideal_six_step_120']);

/**
 * Backend defaults for stator fields that the app's default design sets differently.
 * A loaded file means what the backend reads from it, so a field the file
 * leaves out takes the backend default rather than the default design's value.
 * Bundled examples and designs saved before tooth shoes existed carry no shoe
 * settings and describe stators without shoes; inheriting the default design's
 * shoes narrowed their slot mouths, or closed them, as in the SPM 24p example.
 * tests/test_public_validation_fixtures.py keeps them equal to the backend's.
 */
export const LOADED_STATOR_FALLBACKS = {
  tooth_shoe_enabled: false,
  tooth_shoe_height_mm: 1.5,
  tooth_shoe_overhang_mm: 1.5,
};

const WIRE_OPTIONAL_NUMBERS = ['insulation_build_mm', 'end_turn_extension_mm', 'slot_fill_limit'] as const;

/** The winding's wire, keeping only well-formed fields; null when absent or unusable. */
function parseWire(raw: unknown): WireSpec | null {
  if (!isRecord(raw)) return null;
  const diameter = raw.wire_bare_diameter_mm;
  if (typeof diameter !== 'number' || !Number.isFinite(diameter) || diameter <= 0) return null;
  const wire: WireSpec = { wire_bare_diameter_mm: diameter };
  const strands = raw.strands_in_hand;
  if (typeof strands === 'number' && Number.isInteger(strands) && strands >= 1) wire.strands_in_hand = strands;
  for (const field of WIRE_OPTIONAL_NUMBERS) {
    const value = raw[field];
    if (typeof value === 'number' && Number.isFinite(value)) wire[field] = value;
  }
  return wire;
}

/** Merge one config section onto its defaults, keeping only known keys whose
 * incoming value matches the default's primitive type. */
function mergeSection<T extends Record<string, unknown>>(defaults: T, incoming: unknown): T {
  if (!isRecord(incoming)) return defaults;
  const merged: Record<string, unknown> = { ...defaults };
  for (const key of Object.keys(defaults)) {
    if (!(key in incoming)) continue;
    const fallback = defaults[key];
    const value = incoming[key];
    if (typeof fallback === 'number') {
      if (typeof value === 'number' && Number.isFinite(value)) merged[key] = value;
    } else if (typeof fallback === 'boolean') {
      if (typeof value === 'boolean') merged[key] = value;
    } else if (typeof fallback === 'string') {
      if (typeof value === 'string' && value) merged[key] = value;
    } else if (fallback === null) {
      if (value === null || (typeof value === 'number' && Number.isFinite(value))) merged[key] = value;
    }
  }
  return merged as T;
}

export function parseDesignFile(text: string): ParsedDesignFile {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw new Error('the file is not readable JSON');
  }
  if (!isRecord(raw)) throw new Error('expected a JSON design object');
  const declared = typeof raw.openem_schema_version === 'number'
    && Number.isInteger(raw.openem_schema_version)
    && raw.openem_schema_version >= 0
    ? raw.openem_schema_version
    : 0;
  // Upgrade before reading any field: v2 and older stored tooth_width_mm against
  // the bore pitch, so merging it straight onto the v3 defaults would silently
  // reinterpret the saved tooth as a much thinner one.
  const migrated = migrateProjectFile(raw);
  const upgraded = isRecord(migrated.data) ? migrated.data : raw;
  const source = isRecord(upgraded.openem_config) ? upgraded.openem_config : upgraded;
  if (!['topology', 'stator', 'rotor', 'winding'].some((key) => key in source)) {
    throw new Error('no motor definition found in the file');
  }
  const defaults = cloneDefaultConfig();
  const config: MotorConfig = {
    ...defaults,
    topology: source.topology === 'IPM' ? 'IPM' : 'SPM',
    stator: mergeSection(
      isRecord(source.stator) ? { ...defaults.stator, ...LOADED_STATOR_FALLBACKS } : defaults.stator,
      source.stator,
    ),
    rotor: mergeSection(defaults.rotor, source.rotor),
    winding: mergeSection(defaults.winding, source.winding),
    materials: mergeSection(defaults.materials, source.materials),
    // A design saved before the mesher field existed was made for Gmsh. It keeps that name: the
    // server meshes it with MagnetoMesh and notes on the run that the mesher changed.
    solve_params: mergeSection({ ...defaults.solve_params, mesher: 'gmsh' as const }, source.solve_params),
    solve_options: mergeSection(defaults.solve_options, source.solve_options),
  };
  config.schema_version = '1.0';
  if (isRecord(source.rotor)) {
    const { magnet_shape: shape, magnet_edge_thickness_mm: edge, magnet_seat: seat } = source.rotor;
    if (shape !== undefined && shape !== 'arc') {
      if ((shape !== 'bread_loaf' && shape !== 'rectangular') || config.topology !== 'SPM' || source.geometry_reference) {
        throw new Error('Unsupported surface magnet shape or rotor type.');
      }
      config.rotor.magnet_shape = shape;
      // A missing inrunner bore uses the backend's proportional shaft.
      if (source.rotor_layout !== 'outer' && source.rotor.ID_mm == null) config.rotor.ID_mm = null;
    }
    if (seat != null) {
      if (!config.rotor.magnet_shape || (seat !== 'flat' && seat !== 'round')) throw new Error('Invalid surface magnet seat.');
      config.rotor.magnet_seat = seat;
    }
    if (shape === 'bread_loaf') {
      if (typeof edge !== 'number' || !(edge > 0 && edge < config.rotor.magnet_thickness_mm)) {
        throw new Error('Bread-loaf edge thickness must be positive and below centre thickness.');
      }
      config.rotor.magnet_edge_thickness_mm = edge;
    } else if (edge != null) throw new Error('Only bread-loaf magnets use edge thickness.');
    const mounting = source.rotor.magnet_mounting;
    if (mounting !== undefined && mounting !== 'surface') {
      if (mounting !== 'inset' || config.topology !== 'SPM' || config.rotor.magnet_shape
          || source.rotor_layout === 'outer' || source.geometry_reference) {
        throw new Error('Inset magnets need an inner-rotor SPM design with arc magnets.');
      }
      config.rotor.magnet_mounting = 'inset';
    }
    const magnetization = source.rotor.magnetization;
    if (magnetization !== undefined && magnetization !== 'parallel') {
      if (magnetization !== 'radial' || config.topology !== 'SPM' || config.rotor.magnet_shape || source.geometry_reference) {
        throw new Error('Radial magnetization needs an SPM design with arc magnets.');
      }
      config.rotor.magnetization = 'radial';
    }
  }
  readMagnetLossInputs(config, isRecord(source.rotor) ? source.rotor : {}, isRecord(source.materials) ? source.materials : {});
  // Settings without a starter default, which the section merge does not carry. Saved setups
  // and their run labels depend on them, so they reopen as saved.
  if (isRecord(source.solve_params)) {
    for (const key of [
      'magnet_temperature_C', 'mechanical_loss_W', 'mechanical_reference_speed_rpm', 'mechanical_air_drag_share',
    ] as const) {
      const value = source.solve_params[key];
      if (value === null || (typeof value === 'number' && Number.isFinite(value))) config.solve_params[key] = value;
    }
    const iterations = source.solve_params.max_nonlinear_iterations;
    if (typeof iterations === 'number' && Number.isInteger(iterations) && iterations > 0) config.solve_params.max_nonlinear_iterations = iterations;
  }
  // A missing layout is an inner rotor, so only an outer rotor is carried.
  if (source.rotor_layout === 'outer') config.rotor_layout = 'outer';
  if (isRecord(source.stator)) {
    const { slot_shape: shape, slot_width_mm: width, slot_bottom_radius_mm: radius } = source.stator;
    if (shape != null && shape !== 'parallel_tooth') {
      if ((shape !== 'parallel_slot' && shape !== 'constant_width_tooth' && shape !== 'round_bottom') || source.geometry_reference
          || config.rotor.ipm_topology === 'pyleecan_holem50') throw new Error('Unsupported slot shape for this stator.');
      config.stator.slot_shape = shape;
    }
    if (shape === 'parallel_slot' || (shape === 'round_bottom' && width != null)) {
      if (typeof width !== 'number' || !(width > 0)) throw new Error('Parallel slots require a positive width.');
      config.stator.slot_width_mm = width;
      config.stator = deriveParallelSlot(config).stator;
    } else if (width != null) throw new Error('Only parallel-sided slots use slot width.');
    if (shape === 'constant_width_tooth') {
      const tooth = source.stator.tooth_width_mm;
      if (typeof tooth !== 'number' || !(tooth > 0)) throw new Error('Parallel teeth require a positive tooth width.');
      config.stator = deriveParallelSlot(config).stator;
    }
    if (radius != null) {
      if (shape !== 'round_bottom' || typeof radius !== 'number' || !(radius > 0)) throw new Error('Only round bottoms use a positive bottom radius.');
      config.stator.slot_bottom_radius_mm = radius;
    }
  }
  // The wire is an object, which the section merge does not carry (#136).
  const wire = parseWire(isRecord(source.winding) ? source.winding.wire : undefined);
  if (wire) config.winding.wire = wire;
  // A null rotor bore uses the backend's inferred shaft geometry. The starter
  // has a numeric bore, so primitive-type merging would replace an explicit
  // null with 30 mm (larger than some imported micro rotors).
  if (isRecord(source.rotor) && source.rotor.ID_mm === null) config.rotor.ID_mm = null;
  if (isRecord(source.winding) && typeof source.winding.coil_span === 'number' && Number.isInteger(source.winding.coil_span)) {
    config.winding.coil_span = source.winding.coil_span;
  }
  // Absent means wye, the historical connection; only a delta is written down.
  if (isRecord(source.winding) && source.winding.connection === 'delta') config.winding.connection = 'delta';
  if (source.geometry_reference !== undefined && source.geometry_reference !== null) {
    const reference = typeof source.geometry_reference === 'string' && Object.prototype.hasOwnProperty.call(PUBLISHED_REFERENCES, source.geometry_reference)
      ? PUBLISHED_REFERENCES[source.geometry_reference as PublishedReferenceId] : null;
    if (!reference) throw new Error('Unknown published geometry reference.');
    config.geometry_reference = source.geometry_reference as PublishedReferenceId;
    const caseId = source.reference_case;
    const registered = typeof caseId === 'string' && Object.prototype.hasOwnProperty.call(reference.cases, caseId)
      ? reference.cases[caseId] : caseId == null && reference.caseOptional ? { magnetTemperatureC: null } : null;
    // Without a case, a reference that lists magnet temperatures keeps the saved one of them. The app
    // stores the first as unset; the Python client can write it down.
    const written = isRecord(source.solve_params) ? source.solve_params.magnet_temperature_C ?? null : null;
    const saved = caseId == null && reference.magnetTemperaturesC?.[0] === written ? null : written;
    const listed = typeof saved === 'number' && caseId == null && Boolean(reference.magnetTemperaturesC?.includes(saved));
    const temperature = listed ? saved as number : registered?.magnetTemperatureC ?? null;
    if (!registered || !isRecord(source.solve_params) || saved !== temperature) {
      throw new Error('The published reference requires a registered case and its fixed magnet temperature.');
    }
    config.reference_case = (caseId ?? null) as MotorConfig['reference_case'];
    config.solve_params.magnet_temperature_C = temperature;
    if (typeof source.solve_params.magneto2d_workers === 'number') config.solve_params.magneto2d_workers = source.solve_params.magneto2d_workers;
    config.solve_params.max_nonlinear_iterations = typeof source.solve_params.max_nonlinear_iterations === "number" ? source.solve_params.max_nonlinear_iterations : 200;
  }
  const bus = isRecord(source.solve_params) ? source.solve_params.motor_input_dc_bus_V : undefined;
  if (typeof bus === 'number' && Number.isFinite(bus)) config.solve_params.motor_input_dc_bus_V = bus;
  const customSteels = parseCustomSteels(isRecord(source.materials) ? source.materials.custom_steels : undefined);
  if (Object.keys(customSteels).length) config.materials.custom_steels = customSteels;
  for (const id of [config.materials.stator_steel, config.materials.rotor_steel]) {
    if (id.startsWith('custom:') && !customSteels[id]) throw new Error('The design is missing its custom steel curve. Reimport the CSV.');
  }
  if (!WINDING_TYPES.has(config.winding.type)) config.winding.type = defaults.winding.type;
  if (!IPM_TOPOLOGIES.has(config.rotor.ipm_topology)) config.rotor.ipm_topology = defaults.rotor.ipm_topology;
  // HoleM50 pocket parameters are not part of the default design, so the
  // section merge above drops them; carry them over for HoleM50 rotors only.
  if (config.rotor.ipm_topology === 'pyleecan_holem50' && isRecord(source.rotor)) {
    for (const field of HOLEM50_FIELDS) {
      const value = source.rotor[field];
      if (typeof value === 'number' && Number.isFinite(value)) config.rotor[field] = value;
    }
  }
  if (!FLAT_BURIED_MAGNET_SHAPES.has(config.rotor.flat_buried_magnet_shape)) {
    config.rotor.flat_buried_magnet_shape = defaults.rotor.flat_buried_magnet_shape;
  }
  const solve = config.solve_params;
  if (!SOLVE_QUALITIES.has(solve.solve_quality)) solve.solve_quality = defaults.solve_params.solve_quality;
  if (solve.solve_quality === 'custom') {
    // The public UI intentionally offers no partial-range control. A custom
    // grid covers one full electrical cycle for consistent waveform sampling,
    // including when an older public design is reloaded.
    solve.rotor_sweep_range_deg = 360;
    solve.rotor_step_deg = Math.min(30, Math.max(0.5, solve.rotor_step_deg));
  }
  if (!MESH_DENSITIES.has(solve.mesh_density)) solve.mesh_density = defaults.solve_params.mesh_density;
  const solverSettingsChanged = solve.torque_method !== PUBLIC_MAGNETO2D_SETTINGS.torque_method
    || solve.linear_solver_preconditioner !== PUBLIC_MAGNETO2D_SETTINGS.linear_solver_preconditioner;
  Object.assign(solve, PUBLIC_MAGNETO2D_SETTINGS);
  if (!NONLINEAR_SOLVERS.has(solve.nonlinear_solver)) solve.nonlinear_solver = defaults.solve_params.nonlinear_solver;
  if (!SOLVE_SYMMETRIES.has(solve.symmetry)) solve.symmetry = defaults.solve_params.symmetry;
  if (!CURRENT_CONVENTIONS.has(solve.current_amplitude_convention)) {
    solve.current_amplitude_convention = defaults.solve_params.current_amplitude_convention;
  }
  if (!EXCITATION_MODES.has(solve.excitation_mode)) {
    solve.excitation_mode = defaults.solve_params.excitation_mode;
  }
  // Six-step drive supports SPM motors with wye windings only.
  if (solve.excitation_mode === 'ideal_six_step_120' && (config.topology !== 'SPM' || config.winding.connection === 'delta')) {
    solve.excitation_mode = 'sinusoidal';
  }
  if (solve.excitation_mode === 'ideal_six_step_120') {
    solve.current_amplitude_convention = 'plateau';
  } else if (solve.current_amplitude_convention === 'plateau') {
    solve.current_amplitude_convention = defaults.solve_params.current_amplitude_convention;
  }
  solve.phase_connection = 'wye';
  solve.mesh_source = 'native';
  if (!MESHERS.has(solve.mesher)) solve.mesher = 'gmsh';
  if (solve.mesher === 'triangle' && (config.topology !== 'SPM' || config.geometry_reference || solve.symmetry === 'auto')) {
    throw new Error('Triangle requires a generated full-circle SPM design.');
  }
  solve.rotor_rotation_model = 'remesh_per_step';
  config.solve_options.torque_speed_envelope = config.solve_options.torque_speed_envelope === true;
  if (source.torque_speed_analysis != null) config.torque_speed_analysis = parseTorqueSpeedSettings(source.torque_speed_analysis);
  if (config.solve_options.torque_speed_envelope && !config.torque_speed_analysis) config.torque_speed_analysis = torqueSpeedSettings(config);
  config.solve_options.cogging_torque = config.solve_options.cogging_torque === true;
  config.solve_options.losses_efficiency = config.solve_options.losses_efficiency === true;
  if (isRecord(source.solve_options) && source.solve_options.rotor_iron_loss === true) {
    config.solve_options.rotor_iron_loss = true;
    config.solve_options.losses_efficiency = true;
  }
  else delete config.solve_options.rotor_iron_loss;
  config.solve_options.torque_sweep = config.solve_options.torque_sweep !== false;
  config.solve_options.back_emf = config.solve_options.back_emf !== false;
  // Public presets own the spectrum bandwidth: Standard reports H1-H12 and
  // Fine reports H1-H24. Quick and Custom remain waveform-only.
  config.solve_options.thd_analysis = config.solve_options.back_emf && (solve.solve_quality === 'standard'
    || solve.solve_quality === 'fine');
  const name = typeof raw.name === 'string' && raw.name.trim() ? raw.name.trim() : null;
  const setups = readProfileDocument(raw.run_setups);
  return {
    name, config, runSetups: setups.document, declaredSchemaVersion: declared, fromFuture: migrated.fromFuture,
    runSetupsNotice: setups.error
      ? 'Its saved run setups use a format this version cannot read, so they were not loaded.'
      : setups.skipped
        ? `${setups.skipped === 1 ? 'One saved run setup' : `${setups.skipped} saved run setups`} could not be read and ${setups.skipped === 1 ? 'was' : 'were'} skipped.`
        : null,
    solverSettingsNotice: solverSettingsChanged
      ? 'Solver settings changed to WST torque and Direct Cholesky for the public app. Other methods are available in the dev build.'
      : null,
  };
}

export function designFileBaseName(name: string, fallback = 'coilem-design'): string {
  return name.trim().replace(/\.(?:coilem|openem|json)$/i, '').trim() || fallback;
}

export function serializeDesignFile(config: MotorConfig, name: string, runSetups?: SolveProfileDocument, solver: PublicSolverId = 'magneto2d'): string {
  const stator: Partial<MotorConfig['stator']> = { ...config.stator };
  if (stator.slot_shape === 'constant_width_tooth') delete stator.slot_opening_mm;
  if (stator.slot_width_mm != null) {
    delete stator.slot_opening_mm;
    delete stator.tooth_width_mm;
  }
  return `${JSON.stringify(
    {
      openem_schema_version: DESIGN_FILE_SCHEMA_VERSION,
      openem_version: COILEM_APP_VERSION,
      name: designFileBaseName(name),
      ...(runSetups ? { run_setups: runSetups } : {}),
      ...(publishedReference(config)?.fileNotice
        ? { reference_notice: publishedReference(config)?.fileNotice } : {}),
      ...applyPublicSolverSettings(config),
      stator,
      solve_options: effectiveRotorLossOptions(config, solver),
    },
    null,
    2,
  )}\n`;
}

/** Save via the browser's file picker when available, else download. */
export async function saveDesignFileAs(config: MotorConfig, name: string, runSetups?: SolveProfileDocument, solver: PublicSolverId = 'magneto2d'): Promise<boolean> {
  const filename = `${designFileBaseName(name)}${DESIGN_FILE_EXTENSION}`;
  const blob = new Blob([serializeDesignFile(config, name, runSetups, solver)], { type: 'application/json' });
  const picker = (window as { showSaveFilePicker?: (options: unknown) => Promise<any> }).showSaveFilePicker;
  if (typeof picker === 'function') {
    try {
      const handle = await picker.call(window, {
        suggestedName: filename,
        types: [{ description: 'coilEM design file', accept: { 'application/json': [DESIGN_FILE_EXTENSION] } }],
      });
      const writable = await handle.createWritable();
      await writable.write(blob);
      await writable.close();
      return true;
    } catch (error) {
      if ((error as { name?: string })?.name === 'AbortError') return false;
    }
  }
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
  return true;
}
