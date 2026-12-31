import type { MotorConfig, PublicSolverId } from './model';
import { asPublicConfig } from './publicRequest';
import { parseTorqueSpeedSettings } from './torqueSpeedAnalysis';

export const OPERATING_KEYS = ['rated_speed_rpm', 'current_amplitude_A', 'current_amplitude_convention',
  'current_angle_deg', 'magnet_temperature_C', 'winding_temperature_C', 'mechanical_loss_W', 'mechanical_reference_speed_rpm', 'mechanical_air_drag_share',
  'excitation_mode', 'phase_connection', 'commutation_advance_deg', 'motor_input_dc_bus_V'] as const;
const NUMERICAL_KEYS = ['solve_quality', 'rotor_sweep_range_deg', 'rotor_step_deg', 'mesh_density',
  'mesh_source', 'mesher', 'corner_refinement', 'mesh_build', 'symmetry', 'rotor_rotation_model', 'torque_method',
  'nonlinear_solver', 'linear_solver_preconditioner', 'max_nonlinear_iterations', 'magneto2d_workers'] as const;
const OUTPUT_KEYS = ['torque_sweep', 'back_emf', 'flux_density', 'cogging_torque', 'losses_efficiency',
  'torque_speed_envelope', 'thd_analysis'] as const;
const MAX_PROFILES = 100;
type Parameters = MotorConfig['solve_params'];
/** Accepted values of each enumerated setting, checked against the model's types below. */
const ENUMS = {
  current_amplitude_convention: ['rms', 'peak', 'plateau'], excitation_mode: ['sinusoidal', 'ideal_six_step_120'],
  phase_connection: ['wye'], solve_quality: ['quick', 'standard', 'fine', 'custom'],
  mesh_density: ['coarse', 'normal', 'fine', 'very_fine'], mesh_source: ['native'], mesher: ['gmsh', 'triangle', 'magnetomesh'],
  mesh_build: ['precise', 'fast'], symmetry: ['full', 'auto'], rotor_rotation_model: ['remesh_per_step'], torque_method: ['contour', 'arkkio', 'weighted_stress'],
  nonlinear_solver: ['picard', 'newton'], linear_solver_preconditioner: ['direct', 'ic0', 'jacobi'],
} as const satisfies { [K in keyof Parameters]?: readonly Parameters[K][] };
// A value added to one of these model unions without listing it above is a type error here,
// rather than a saved setup that later fails to load.
type UnlistedEnumValue = { [K in keyof typeof ENUMS]: Exclude<NonNullable<Parameters[K]>, (typeof ENUMS)[K][number]> }[keyof typeof ENUMS];
const ENUMS_COMPLETE: [UnlistedEnumValue] extends [never] ? true : never = true;
/** Settings the app leaves unset (null) at their catalogue default. The backend and design
 * files treat an explicit value differently: a magnet grade without temperature coefficients
 * refuses any temperature, and the LRK reference requires none. */
const UNSET_DEFAULTS = { magnet_temperature_C: 20, winding_temperature_C: 20, mechanical_loss_W: 0 } as const;
export type SolveProfile = {
  id: string; version: number; name: string; builtin?: boolean;
  angleConvention: 'pyleecan_d_axis' | 'q_axis';
  referenceModel: MotorConfig['geometry_reference'] | null;
  referenceCase?: MotorConfig['reference_case'];
  referenceRevision?: string;
  physicalModel?: string;
  includesNumerics: boolean;
  solver?: PublicSolverId;
  parameters: Partial<Parameters>;
  outputs: MotorConfig['solve_options'];
  map: MotorConfig['torque_speed_analysis'];
};
export type SolveProfileDocument = { schema: 1; scope: string; profiles: SolveProfile[]; activeId: string | null; activeVersion: number | null };
export type RunSetupProvenance = { id: string; version: number; name: string; kind: 'reference' | 'user'; includes_numerics: boolean };
/** What could be read from stored or imported setups; unreadable setups are counted, not fatal. */
export type ProfileDocumentRead = { document?: SolveProfileDocument; skipped: number; error?: string };
const copy = <T,>(v: T): T => v == null ? v : JSON.parse(JSON.stringify(v));
export const record = (v: unknown): v is Record<string, unknown> => Boolean(v) && typeof v === 'object' && !Array.isArray(v);
const sameName = (a: string, b: string) => a.toLocaleLowerCase() === b.toLocaleLowerCase();
export function canonical(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(canonical).join(',')}]`;
  if (record(v)) return `{${Object.keys(v).sort().filter(k => v[k] !== undefined).map(k => `${JSON.stringify(k)}:${canonical(v[k])}`).join(',')}}`;
  return JSON.stringify(v);
}
export function physicalModel(config: MotorConfig): string {
  return canonical({ topology: config.topology, rotor_layout: config.rotor_layout ?? 'inner',
    geometry_reference: config.geometry_reference ?? null, stator: config.stator, rotor: config.rotor,
    winding: config.winding, materials: config.materials });
}
/** Store catalogue defaults as unset, as Solve's own controls do. Only the Prius reference
 * pins an explicit magnet temperature, because its registered case requires one. */
function withUnsetDefaults(parameters: Partial<Parameters>, config: MotorConfig): Partial<Parameters> {
  const next = { ...parameters };
  for (const key of Object.keys(UNSET_DEFAULTS) as (keyof typeof UNSET_DEFAULTS)[]) {
    const value = next[key] ?? null;
    next[key] = key === 'magnet_temperature_C' && config.geometry_reference === 'pyleecan_prius_2004'
      ? value ?? UNSET_DEFAULTS[key]
      : value === UNSET_DEFAULTS[key] ? null : value;
  }
  // The full motor is left out, as saved run configs leave it out, so a setup saved before
  // sector solves existed still matches a full-motor design.
  if (next.symmetry === 'full') delete next.symmetry;
  return next;
}
export function newProfileDocument(scope: string = crypto.randomUUID()): SolveProfileDocument {
  return { schema: 1, scope, profiles: [], activeId: null, activeVersion: null };
}
export function captureProfile(config: MotorConfig, name: string, includesNumerics: boolean,
  solver: PublicSolverId, id: string = crypto.randomUUID(), version = 1): SolveProfile {
  // An operating-only setup is solver-independent: it keeps the design's Magneto2D analyses,
  // which Elmer requests leave out, rather than recording them as off. It records the plan as
  // chosen, without the full-cycle sweep a loss request adds.
  config = asPublicConfig(config, includesNumerics ? solver : 'magneto2d', { lossesSweep: false }) as unknown as MotorConfig;
  const captured: Partial<Parameters> = {};
  for (const key of [...OPERATING_KEYS, ...(includesNumerics ? NUMERICAL_KEYS : [])]) {
    if (config.solve_params[key] !== undefined) Object.assign(captured, { [key]: config.solve_params[key] });
  }
  const parameters = withUnsetDefaults(captured, config);
  // Unset (null) leaves each solver its own limit; Elmer v1 accepts only its frozen 100.
  if (includesNumerics) Object.assign(parameters, { max_nonlinear_iterations: config.solve_params.max_nonlinear_iterations ?? null });
  const cleanName = name.trim();
  if (!cleanName || cleanName.length > 100) throw new Error('Give the setup a name of 1–100 characters.');
  return { id, version, name: cleanName, includesNumerics, parameters, outputs: { ...copy(config.solve_options), ...(!includesNumerics ? { thd_analysis: false } : {}) },
    map: copy(config.torque_speed_analysis ?? null),
    angleConvention: config.geometry_reference === 'pyleecan_prius_2004' ? 'pyleecan_d_axis' : 'q_axis',
    referenceModel: config.geometry_reference ?? null,
    ...(config.geometry_reference ? { referenceCase: config.reference_case } : {}),
    ...(includesNumerics ? { solver } : {}) };
}
export function profileCompatible(profile: SolveProfile, config: MotorConfig): boolean {
  if (profile.referenceModel !== (config.geometry_reference ?? null)) return false;
  if (profile.angleConvention !== (config.geometry_reference === 'pyleecan_prius_2004' ? 'pyleecan_d_axis' : 'q_axis')) return false;
  if (profile.builtin && (profile.referenceRevision !== 'prius-2004-v1' || profile.physicalModel !== physicalModel(config))) return false;
  return true;
}
export function applyProfile(config: MotorConfig, profile: SolveProfile): MotorConfig {
  if (!profileCompatible(profile, config)) throw new Error('This setup uses a different reference model, revision or current-angle convention.');
  // A setup with accuracy and solver settings that names no solved region solves the full motor.
  const parameters = { ...config.solve_params, ...(profile.includesNumerics ? { symmetry: 'full' as const } : {}),
    ...withUnsetDefaults(copy(profile.parameters), config) };
  if (profile.parameters.mechanical_reference_speed_rpm == null && profile.parameters.mechanical_air_drag_share == null) {
    delete parameters.mechanical_reference_speed_rpm;
    delete parameters.mechanical_air_drag_share;
  }
  if (parameters.max_nonlinear_iterations == null) delete parameters.max_nonlinear_iterations;
  // A setup captured with the map off records no map; the design keeps its drive limits.
  return { ...config, solve_params: parameters,
    solve_options: { ...copy(profile.outputs), thd_analysis: profile.outputs.back_emf && ['standard', 'fine'].includes(parameters.solve_quality) }, torque_speed_analysis: profile.map ? { ...copy(profile.map),
      preset: profile.includesNumerics ? profile.map.preset : config.torque_speed_analysis?.preset ?? 'preview' } : config.torque_speed_analysis ?? null,
    ...(profile.referenceModel ? { reference_case: profile.referenceCase } : {}) };
}
/** Restore a browser library's active setup without carrying it to another model. */
export function restoreActiveProfile(config: MotorConfig, document: SolveProfileDocument, builtins: SolveProfile[] = []) {
  const active = [...builtins, ...document.profiles].find(p => p.id === document.activeId && p.version === document.activeVersion);
  if (!active || !profileCompatible(active, config)) {
    return { config, document: { ...document, activeId: null, activeVersion: null }, solver: undefined };
  }
  // Published references solve on Magneto2D only.
  return { config: applyProfile(config, active), document, solver: active.includesNumerics && !config.geometry_reference ? active.solver : undefined };
}
export function profileMatches(profile: SolveProfile, config: MotorConfig, solver: PublicSolverId): boolean {
  if (!profileCompatible(profile, config)) return false;
  const actual = captureProfile(config, profile.name, profile.includesNumerics, solver, profile.id, profile.version);
  return canonical(actual.parameters) === canonical(withUnsetDefaults(profile.parameters, config))
    && canonical(actual.outputs) === canonical(profile.outputs)
    && canonical(actual.map ? { ...actual.map, ...(!profile.includesNumerics ? { preset: null } : {}) } : null)
      === canonical(profile.map ? { ...profile.map, ...(!profile.includesNumerics ? { preset: null } : {}) } : null)
    && (!profile.includesNumerics || profile.solver === solver) && actual.referenceCase === profile.referenceCase;
}
export function profileProvenance(profile: SolveProfile | undefined, config: MotorConfig, solver: PublicSolverId): RunSetupProvenance | null {
  return profile && profileMatches(profile, config, solver) ? {
    id: profile.id, version: profile.version, name: profile.name, kind: profile.builtin ? 'reference' : 'user',
    includes_numerics: profile.includesNumerics,
  } : null;
}
export function builtinProfiles(noLoad: MotorConfig, loaded: MotorConfig): SolveProfile[] {
  return [[noLoad, 'Prius · no-load BEMF reference'], [loaded, 'Prius · loaded torque reference']].map(([value, name]) => {
    const config = value as MotorConfig;
    return { ...captureProfile(config, name as string, true, 'magneto2d', `builtin:${config.reference_case}`, 1),
      builtin: true, physicalModel: physicalModel(config), referenceRevision: 'prius-2004-v1' };
  });
}
export function saveProfile(doc: SolveProfileDocument, profile: SolveProfile): SolveProfileDocument {
  if (profile.builtin || profile.id.startsWith('builtin:')) throw new Error('Reference setups cannot be overwritten. Save a user copy instead.');
  const old = doc.profiles.find(p => p.id === profile.id);
  if (!old && doc.profiles.length >= MAX_PROFILES) throw new Error('A design can hold up to 100 saved setups.');
  if (old && profile.version <= old.version) throw new Error('Updating a setup requires a new version.');
  if (doc.profiles.some(p => p.id !== profile.id && sameName(p.name, profile.name))) throw new Error('A setup with that name already exists.');
  return { ...doc, profiles: [...doc.profiles.filter(p => p.id !== profile.id), copy(profile)], activeId: profile.id, activeVersion: profile.version };
}
/** Add a portable file's setups to this browser's library for the same design. Where both hold
 * a setup, the newer version wins, so opening an older copy never discards later edits. A setup
 * edited separately to the same version, or whose name is taken, is added as a renamed copy
 * with its own identity rather than dropped. */
export function mergeProfileDocuments(local: SolveProfileDocument, incoming: SolveProfileDocument): SolveProfileDocument {
  const profiles = [...local.profiles];
  const copyName = (name: string) => {
    for (let n = 1; ; n += 1) {
      const candidate = `${name.slice(0, 80)} (from file${n > 1 ? ` ${n}` : ''})`;
      if (!profiles.some(p => sameName(p.name, candidate))) return candidate;
    }
  };
  for (const profile of incoming.profiles) {
    const index = profiles.findIndex(p => p.id === profile.id);
    const existing = index >= 0 ? profiles[index] : undefined;
    const nameTaken = profiles.some(p => p.id !== profile.id && sameName(p.name, profile.name));
    const conflict = existing ? (profile.version > existing.version && nameTaken)
      || (profile.version === existing.version && canonical(profile) !== canonical(existing)) : nameTaken;
    // Settings already held under another name (for example a copy made when this file was
    // last opened) are not copied again.
    const settings = (p: SolveProfile) => canonical({ ...p, id: null, name: null });
    if (conflict) {
      if (profiles.length < MAX_PROFILES && !profiles.some(p => settings(p) === settings(profile))) {
        profiles.push({ ...copy(profile), id: crypto.randomUUID(), name: copyName(profile.name) });
      }
    } else if (existing) {
      if (profile.version > existing.version) profiles[index] = profile;
    } else if (profiles.length < MAX_PROFILES) {
      profiles.push(profile);
    }
  }
  return { ...incoming, profiles };
}
function documentHeader(value: unknown) {
  if (!record(value) || value.schema !== 1 || typeof value.scope !== 'string' || value.scope.length > 200
    || !value.scope || !Array.isArray(value.profiles)
    || !(value.activeId == null || typeof value.activeId === 'string')
    || !(value.activeVersion == null || (Number.isInteger(value.activeVersion) && (value.activeVersion as number) > 0))) throw new Error('This file has an unsupported run-setup format.');
  return { scope: value.scope, profiles: value.profiles as unknown[],
    activeId: (value.activeId ?? null) as string | null, activeVersion: (value.activeVersion ?? null) as number | null };
}
function parseProfile(raw: unknown): SolveProfile {
  if (!record(raw) || typeof raw.id !== 'string' || !raw.id || raw.id.length > 200 || raw.id.startsWith('builtin:')
    || raw.builtin || typeof raw.name !== 'string' || !raw.name.trim() || raw.name.length > 100
    || !Number.isInteger(raw.version) || (raw.version as number) < 1
    || typeof raw.includesNumerics !== 'boolean' || !record(raw.parameters) || !record(raw.outputs)
    || !['q_axis', 'pyleecan_d_axis'].includes(String(raw.angleConvention))
    || !new Set<unknown>([null, 'pyleecan_prius_2004', 'lrk_12s14p', 'prius_gen4_energies_2024']).has(raw.referenceModel)
    || (raw.includesNumerics && !['magneto2d', 'elmer'].includes(String(raw.solver)))
    // Published references solve on Magneto2D only.
    || (raw.referenceModel != null && raw.solver === 'elmer')) throw new Error('This file has an invalid saved run setup.');
  const allowed = new Set<string>([...OPERATING_KEYS, ...(raw.includesNumerics ? NUMERICAL_KEYS : [])]);
  if (Object.entries(raw.parameters).some(([k, v]) => !allowed.has(k) || !(v === null || typeof v === 'boolean' || typeof v === 'string' || (typeof v === 'number' && Number.isFinite(v))))
    || OUTPUT_KEYS.some(k => typeof (raw.outputs as Record<string, unknown>)[k] !== 'boolean')
    || Object.keys(raw.outputs).some(k => k !== 'rotor_iron_loss' && !OUTPUT_KEYS.includes(k as typeof OUTPUT_KEYS[number]))
    || ('rotor_iron_loss' in raw.outputs && typeof (raw.outputs as Record<string, unknown>).rotor_iron_loss !== 'boolean')
    || ((raw.outputs as Record<string, unknown>).rotor_iron_loss === true && (raw.outputs as Record<string, unknown>).losses_efficiency !== true)) {
    throw new Error('This file has invalid run-setup settings.');
  }
  const enums: Record<string, readonly unknown[]> = ENUMS;
  const nullable = new Set<string>([...Object.keys(UNSET_DEFAULTS), 'max_nonlinear_iterations', 'mechanical_reference_speed_rpm', 'mechanical_air_drag_share']);
  for (const [key, v] of Object.entries(raw.parameters)) {
    const valid = enums[key] ? enums[key].includes(v)
      : key === 'corner_refinement' ? typeof v === 'boolean'
      : (nullable.has(key) && v === null) || (typeof v === 'number' && Number.isFinite(v));
    if (!valid) throw new Error('This file has invalid run-setup values.');
  }
  for (const key of ['rated_speed_rpm', 'current_amplitude_A', 'current_amplitude_convention', 'current_angle_deg', 'excitation_mode', 'phase_connection', 'commutation_advance_deg']) {
    if (!(key in raw.parameters)) throw new Error('This file has an incomplete run setup.');
  }
  const profile: SolveProfile = {
    id: raw.id, version: raw.version as number, name: raw.name.trim(), includesNumerics: raw.includesNumerics,
    angleConvention: raw.angleConvention as SolveProfile['angleConvention'], referenceModel: raw.referenceModel as SolveProfile['referenceModel'],
    parameters: copy(raw.parameters) as Partial<Parameters>, outputs: copy(raw.outputs) as MotorConfig['solve_options'],
    map: raw.map == null ? null : parseTorqueSpeedSettings(raw.map),
    ...(raw.includesNumerics ? { solver: raw.solver as PublicSolverId } : {}),
  };
  if (!profile.outputs.rotor_iron_loss) delete profile.outputs.rotor_iron_loss;
  if (profile.referenceModel) {
    const cases = profile.referenceModel === 'pyleecan_prius_2004'
      ? ['prius-2004-tutorial-bemf-v1', 'prius-2004-loaded-torque-v1']
      : profile.referenceModel === 'lrk_12s14p' ? [null, 'lrk-12s14p-fixed-current-v1'] : [null];
    if (!cases.includes((raw.referenceCase ?? null) as string | null)) throw new Error('This setup names an incompatible reference case.');
    profile.referenceCase = (raw.referenceCase ?? null) as SolveProfile['referenceCase'];
  }
  return profile;
}
/** Strict reading, for checks that must reject anything unrecognized. */
export function parseProfileDocument(value: unknown): SolveProfileDocument | undefined {
  if (value == null) return undefined;
  const header = documentHeader(value);
  if (header.profiles.length > MAX_PROFILES) throw new Error('This file has an unsupported run-setup format.');
  const profiles: SolveProfile[] = [];
  for (const raw of header.profiles) {
    const profile = parseProfile(raw);
    if (profiles.some(p => p.id === profile.id || sameName(p.name, profile.name))) throw new Error('This file has duplicate run setups.');
    profiles.push(profile);
  }
  return { schema: 1, scope: header.scope, profiles, activeId: header.activeId, activeVersion: header.activeVersion };
}
/** Tolerant reading for opening designs, runs and browser storage: a setup this version
 * cannot read (for example one saved by a newer coilEM) is skipped and counted, and an
 * unreadable library is reported, never allowed to block the motor it belongs to. */
export function readProfileDocument(value: unknown): ProfileDocumentRead {
  if (value == null) return { skipped: 0 };
  let header: ReturnType<typeof documentHeader>;
  try { header = documentHeader(value); } catch (error) {
    return { skipped: 0, error: error instanceof Error ? error.message : 'This file has an unsupported run-setup format.' };
  }
  const profiles: SolveProfile[] = [];
  let skipped = 0;
  for (const raw of header.profiles) {
    try {
      const profile = parseProfile(raw);
      if (profiles.length >= MAX_PROFILES || profiles.some(p => p.id === profile.id || sameName(p.name, profile.name))) skipped += 1;
      else profiles.push(profile);
    } catch { skipped += 1; }
  }
  return { document: { schema: 1, scope: header.scope, profiles, activeId: header.activeId, activeVersion: header.activeVersion }, skipped };
}
void ENUMS_COMPLETE;
