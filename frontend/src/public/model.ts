import type { MagnetReverseField } from './reverseFieldView';
import type { AirgapBrBtProfile } from '../components/tutorials/lessonSolveTypes';
import type { CustomSteel } from './customSteel';
import type { LossTable } from './lossTable';
import type { DqFluxLinkage, IronLoss, IronLossDensity, LossBreakdown, PerformanceOutputStatus, RotorIronLoss, TorqueSpeedAnalysisResult, TorqueSpeedAnalysisSettings, WireSpec } from './performance';
import type { SolveTimeBreakdown } from './solveTime';
import type { WindingResistance } from './windingResistance';

export type Topology = 'SPM' | 'IPM';
export type RotorLayout = 'inner' | 'outer';
export type IpMTopology = 'flat_buried' | 'v_shape' | 'pyleecan_holem50';
// Experimental rotor families: accepted only when the local app was started with
// COILEM_EXPERIMENTAL_ROTORS=1. Not public support and no qualification claim.
export const EXPERIMENTAL_IPM_TOPOLOGIES: ReadonlySet<IpMTopology> = new Set(['pyleecan_holem50']);
export const HOLEM50_FIELDS = [
  'holem50_w0_mm', 'holem50_w1_mm', 'holem50_w2_mm', 'holem50_w3_mm', 'holem50_w4_mm',
  'holem50_h0_mm', 'holem50_h1_mm', 'holem50_h2_mm', 'holem50_h3_mm', 'holem50_h4_mm',
] as const;
export type HoleM50Field = typeof HOLEM50_FIELDS[number];
export type SolveQuality = 'quick' | 'standard' | 'fine' | 'custom';
export type MeshDensity = 'coarse' | 'normal' | 'fine' | 'very_fine';
/** 2D mesh generator. Magneto2D runs use MagnetoMesh. 'gmsh' marks a design made for Gmsh, or a run it meshed. */
export type Mesher = 'gmsh' | 'triangle' | 'magnetomesh';
/** How exactly Gmsh places nodes along curves: Precise is what the benchmark measured. */
export type MeshBuild = 'precise' | 'fast';
/** How much of the motor is meshed and solved: one repeating sector when it has one, or always the full circle. */
export type SolveSymmetry = 'auto' | 'full';

export const PUBLIC_MAGNETO2D_SETTINGS = {
  torque_method: 'weighted_stress',
  linear_solver_preconditioner: 'direct',
} as const;

/** Keep public requests and saved projects aligned with the fixed UI profile. */
export function applyPublicSolverSettings(config: MotorConfig): MotorConfig {
  return {
    ...config,
    solve_params: { ...config.solve_params, ...PUBLIC_MAGNETO2D_SETTINGS },
  };
}
export type PublicSolverId = 'magneto2d' | 'elmer';

export interface PublicExperimentalRotorCapability {
  slotShapes?: boolean;
  surfaceMagnets?: boolean;
  /** The backend has the optional Triangle package, so the Triangle stator mesher can be offered. */
  triangleMesher?: boolean;
  enabled: boolean;
  families: IpMTopology[];
  switch: string;
}

export interface PublicElmerCapability {
  feature_enabled: boolean;
  available: boolean;
  qualified: boolean;
  adapter_ready: boolean;
  gmsh_available?: boolean;
  meshio_available?: boolean;
  solver_version?: string | null;
  grid_version?: string | null;
  reason?: string | null;
}

// `bearing` and `endcap` are drawn by the 3D viewer only. They are illustrative
// housing, never solver regions, so they carry no region index and their facts
// say as much.
export type PublicMotorComponentKind = 'stator' | 'rotor' | 'magnet' | 'winding' | 'harness' | 'shaft' | 'airgap' | 'bearing' | 'endcap';

export interface PublicMotorComponentSelection {
  id: string;
  kind: PublicMotorComponentKind;
  label: string;
  role: string;
  regionType?: string;
  regionIndex?: number;
  slotIndex?: number;
  toothIndex?: number;
  poleIndex?: number;
  phase?: 'A' | 'B' | 'C';
  direction?: '+' | '-';
  windingModel?: string;
}

export interface MotorConfig {
  schema_version: '1.0';
  geometry_reference?: 'pyleecan_prius_2004' | 'lrk_12s14p' | 'prius_gen4_energies_2024';
  reference_case?: 'prius-2004-tutorial-bemf-v1' | 'prius-2004-loaded-torque-v1' | 'lrk-12s14p-fixed-current-v1' | null;
  topology: Topology;
  /** Absent means an inner rotor; the backend omits it for inner rotors too. */
  rotor_layout?: RotorLayout;
  stator: {
    OD_mm: number;
    ID_mm: number;
    slot_count: number;
    stack_length_mm: number;
    // The legacy parallel_tooth id has independently editable bore and yoke widths.
    slot_shape?: 'parallel_tooth' | 'constant_width_tooth' | 'parallel_slot' | 'round_bottom';
    slot_width_mm?: number;
    slot_bottom_radius_mm?: number;
    slot_opening_mm: number;
    tooth_width_mm: number;
    yoke_thickness_mm: number;
    tooth_shoe_enabled?: boolean;
    tooth_shoe_height_mm?: number;
    tooth_shoe_overhang_mm?: number;
  };
  rotor: {
    OD_mm: number;
    ID_mm: number | null;
    magnet_thickness_mm: number;
    magnet_width_mm: number;
    magnet_shape?: 'arc' | 'bread_loaf' | 'rectangular';
    /** Left out for surface magnets. inset: rotor steel, not air, between neighbouring arc magnets. */
    magnet_mounting?: 'surface' | 'inset';
    /** Left out for parallel (one direction per magnet). radial: along the rotor radius everywhere in an arc magnet. */
    magnetization?: 'parallel' | 'radial';
    magnet_edge_thickness_mm?: number;
    magnet_seat?: 'flat' | 'round';
    /** Insulated pieces of each magnet, for the magnet loss only. Left out for one piece. */
    magnet_segments_across_width?: number;
    magnet_segments_along_stack?: number;
    pole_count: number;
    magnet_embrace: number;
    bridge_thickness_mm: number;
    ipm_topology: IpMTopology;
    flat_buried_magnet_shape: 'straight' | 'legacy_arc';
    side_bridge_thickness_mm: number;
    pocket_clearance_mm: number;
    magnet_angle_deg: number;
    v_angle_deg: number;
    v_depth_mm: number;
    inner_web_thickness_mm: number;
    outer_bridge_thickness_mm: number;
  } & Partial<Record<HoleM50Field, number>>;
  winding: {
    type: 'concentrated' | 'distributed';
    turns_per_coil: number;
    layers: number;
    parallel_paths: number;
    coil_span?: number | null;
    /** Conductor of each turn (#136); the backend refuses it until phase resistance ships. */
    wire?: WireSpec | null;
    /** How the windings connect to the drive; absent means wye (the historical connection). */
    connection?: 'wye' | 'delta';
  };
  materials: {
    stator_steel: string;
    rotor_steel: string;
    magnet_grade: string;
    /** In µΩ·m, for the magnet loss only. Left out for the grade's own value. */
    magnet_resistivity_uohm_m?: number;
    conductor: string;
    custom_steels?: Record<string, CustomSteel>;
  };
  solve_params: {
    solve_quality: SolveQuality;
    rotor_sweep_range_deg: number;
    rotor_step_deg: number;
    mesh_density: MeshDensity;
    mesh_source: 'native';
    mesher: Mesher;
    corner_refinement: boolean;
    mesh_build: MeshBuild;
    symmetry: SolveSymmetry;
    rotor_rotation_model: 'remesh_per_step';
    torque_method: 'contour' | 'arkkio' | 'weighted_stress';
    nonlinear_solver: 'picard' | 'newton';
    linear_solver_preconditioner: 'direct' | 'ic0' | 'jacobi';
    current_amplitude_A: number;
    current_amplitude_convention: 'rms' | 'peak' | 'plateau';
    current_angle_deg: number;
    excitation_mode: 'sinusoidal' | 'ideal_six_step_120';
    commutation_advance_deg: number;
    phase_connection: 'wye';
    rated_speed_rpm: number;
    magnet_temperature_C?: number | null;
    /** Winding temperature and mechanical loss (#136, #138); refused by the backend until those ship. */
    winding_temperature_C?: number | null;
    mechanical_loss_W?: number | null;
    mechanical_reference_speed_rpm?: number | null;
    mechanical_air_drag_share?: number | null;
    max_nonlinear_iterations?: number;
    magneto2d_workers?: number;
    motor_input_dc_bus_V?: number;
  };
  solve_options: {
    torque_sweep: boolean;
    back_emf: boolean;
    flux_density: boolean;
    cogging_torque: boolean;
    losses_efficiency: boolean;
    rotor_iron_loss?: boolean;
    torque_speed_envelope: boolean;
    thd_analysis: boolean;
  };
  torque_speed_analysis?: TorqueSpeedAnalysisSettings | null;
}

export interface PreviewRegion {
  region_type: string;
  points: Array<[number, number]>;
  /** Outer contour followed by holes, without artificial connecting edges. */
  loops?: Array<Array<[number, number]>> | null;
  fill?: string | null;
  label?: string | null;
}

/** One conductor bundle in one slot, as the backend lays the winding out. */
export interface PublicWindingSlot {
  slot_index: number;
  phase: 'A' | 'B' | 'C';
  direction: 'in' | 'out';
  layer: number;
}

/** One coil and the two slots its sides sit in. */
export interface PublicWindingCoil {
  coil_index: number;
  phase: 'A' | 'B' | 'C';
  polarity: number;
  slot_in: number;
  slot_out: number;
  tooth_wound: boolean;
  layer: number;
}

export interface GeometryPreview {
  regions: PreviewRegion[];
  /** Client-only construction dimensions before the teeth are drawn; never a solver region. */
  stator_guide?: {
    outerDiameterMm: number;
    innerDiameterMm: number;
    yokeThicknessMm: number;
    outerRotor: boolean;
    boreConfigured?: boolean;
    yokeConfigured?: boolean;
  };
  /** Both were already sent by /preview; the Layout view is the first reader. */
  winding_layout?: PublicWindingSlot[];
  winding_coils?: PublicWindingCoil[];
  metadata: Record<string, unknown>;
  validation_errors: Array<Record<string, unknown>>;
  generation_time_ms: number;
}

/**
 * Where one solved sector is cut while the rotor is turned from the meshed angle
 * (backend/sector_geometry.py sector_cuts_by_turn). Each entry holds from its turn
 * (degrees, counter-clockwise positive) to the next one's: the stator cut in the
 * stator's frame and the rotor cut in the rotor's own frame.
 */
export interface SectorCut {
  turn_from_deg: number;
  stator_cut_deg: number;
  rotor_cut_deg: number;
  /** The two cuts are too close to mesh between: the rotor is cut at the tooth... */
  rotor_on_stator_cut?: boolean;
  /** ...or, for a rotor with no room for that, the stator where the rotor is. */
  stator_on_rotor_cut?: boolean;
}

export interface MeshPreview {
  nodes_mm: Array<[number, number]>;
  triangles: Array<[number, number, number]>;
  regions: string[];
  mesh_info: Record<string, unknown>;
  mesh_qa: Record<string, unknown>;
  generation_time_ms: number;
  solve_mesh_key?: string;
  /** A sector mesh: the cuts the solver makes at every rotor angle, over one revolution. */
  sector_cuts?: SectorCut[] | null;
}

/** Benchmark qualification of a design (backend/qualification.py). */
export type PublicQualificationStatus = 'qualified' | 'experimental' | 'unsupported';

export interface PublicQualification {
  status: PublicQualificationStatus;
  reason: string;
  caveats: string[];
}

export interface SolveValidation {
  torque_speed_map?: {
    solves: number; solves_remaining?: number; positions_per_point: number;
    /** Points that also solve rotor iron and magnet loss, and the extra rotor positions of each (when the design asks for them). */
    rotor_loss_points?: number; rotor_loss_points_remaining?: number; rotor_loss_positions_per_point?: number;
  } | null;
  valid: boolean;
  errors: Array<{ code?: string; message: string; suggestion?: string }>;
  warnings: Array<{ code?: string; message: string; suggestion?: string }>;
  estimated_solve_time_s: number;
  /** Low and high run time in seconds; machines differ (backend/solve_estimate.py). */
  estimated_solve_time_range_s?: [number, number];
  estimated_mesh_elements: number;
  sweep_positions: number;
  /** Cogging positions per period for the selected preset (#185), solved when Cogging torque is on. */
  cogging_positions_per_period?: number;
  analysis_positions?: Partial<Record<'torque_sweep' | 'back_emf' | 'cogging_torque' | 'losses_efficiency' | 'rotor_iron_loss', number>>;
  qualification?: PublicQualification;
}

/** One harmonic of the cogging waveform, in cycles per mechanical revolution (backend/models/performance.py). */
export interface CoggingHarmonic {
  order: number;
  multiple: number;
  amplitude_Nm: number;
}

/** The zero-current cogging sweep over one cogging period (#185), as backend/cogging.py records it. */
export interface CoggingTorqueRecord {
  method: string;
  positions_per_period: number;
  period_elec_deg: number;
  period_mech_deg: number;
  fundamental_order: number;
  peak_to_peak_Nm: number;
  peak_Nm: number;
  first_harmonic_Nm: number;
  mean_Nm: number;
  endpoint_mismatch_Nm: number | null;
  harmonics: CoggingHarmonic[];
  loaded_mean_torque_Nm?: number | null;
  loaded_comparison_reason?: string | null;
  peak_to_peak_of_loaded_pct?: number | null;
  status?: PerformanceOutputStatus | null;
  status_reason?: string | null;
}

export interface FieldLineContourLevel {
  level: number;
  segments_mm: number[][];
  segment_b_mag_t?: number[];
  segment_bx_t?: number[];
  segment_by_t?: number[];
}

export interface PublicFieldLinePlot {
  angle_deg?: number;
  nodes_mm: number[][];
  triangles: number[][];
  regions: string[];
  element_b_mag_t: number[];
  element_bx_t?: number[];
  element_by_t?: number[];
  contour_levels: FieldLineContourLevel[];
  az_min: number;
  az_max: number;
  n_pole_pitches: number;
  total_span_deg: number;
  airgap_brbt?: AirgapBrBtProfile | null;
  noload_plot?: PublicFieldLinePlot | null;
}

export interface PublicFieldFrameDescriptor {
  angle_deg: number;
  field_frame_artifact: { artifact_id: string };
  has_pm_only?: boolean;
  airgap_brbt?: AirgapBrBtProfile | null;
  playback_frame?: PublicFieldPlaybackFrame;
}

export interface PublicAirgapProfileDescriptor {
  angle_deg: number;
  airgap_brbt: AirgapBrBtProfile;
}

export type PublicFieldPlaybackMediaType = 'image/png' | 'image/webp';

export interface PublicFieldPlaybackArtifact {
  artifact_id: string;
  media_type: PublicFieldPlaybackMediaType;
  /** Null until the image is drawn: a solve's images are drawn after its result is saved. */
  byte_count: number | null;
}

export interface PublicFieldNumericalArtifact {
  artifact_id: string;
  media_type: 'application/json+gzip';
}

export interface PublicFieldVectorCue {
  x: number;
  y: number;
  dx: number;
  dy: number;
  magnitude?: number;
}

/** The colour scale a playback image was drawn with (a fixed 0–2.0 T scale). */
export interface PublicFieldColorScale {
  kind: 'fixed';
  min: number;
  max: number;
  over_range_color: string;
}

export interface PublicFieldPlaybackComposition {
  base: PublicFieldPlaybackArtifact;
  flux_density: PublicFieldPlaybackArtifact;
  mesh?: PublicFieldPlaybackArtifact;
  field_lines: PublicFieldPlaybackArtifact;
  /** Lines of constant A_z; absent in playbacks drawn before this layer existed. */
  flux_lines?: PublicFieldPlaybackArtifact;
  detail?: {
    base: PublicFieldPlaybackArtifact;
    flux_density: PublicFieldPlaybackArtifact;
    mesh?: PublicFieldPlaybackArtifact;
    field_lines: PublicFieldPlaybackArtifact;
    flux_lines?: PublicFieldPlaybackArtifact;
  };
  view_box: string;
  min_b_t: number;
  max_b_t: number;
  /** Absent for images drawn before the fixed scale, which used min_b_t–max_b_t. */
  color_scale?: PublicFieldColorScale | null;
  triangle_count: number;
  contour_level_count: number;
  contour_segment_count: number;
  vector_cues?: PublicFieldVectorCue[];
}

export interface PublicFieldPlaybackFrame {
  index: number;
  angle_deg: number;
  compositions: Record<string, PublicFieldPlaybackComposition>;
  numerical_artifact?: PublicFieldNumericalArtifact;
}

export interface PublicFieldPlaybackManifestV1 {
  schema_version: 'coilem.field_playback.v1';
  encoding: 'layered-webp-v1';
  width_px: number;
  height_px: number;
  frame_count: number;
  frames: PublicFieldPlaybackFrame[];
  numerical_snapshots: PublicFieldNumericalArtifact[];
  manifest_artifact_id?: string;
}

export type PublicFieldPlaybackTimelineKind = 'angle' | 'time' | 'phase' | 'step';
export type PublicFieldPlaybackLayerRole = 'geometry' | 'scalar' | 'contours' | 'vectors' | 'annotations';

export interface PublicFieldPlaybackTimeline {
  kind: PublicFieldPlaybackTimelineKind;
  unit: string;
  loop: boolean;
  direction?: 'increasing' | 'decreasing';
}

export interface PublicFieldPlaybackLayerDefinition {
  id: string;
  label: string;
  role: PublicFieldPlaybackLayerRole;
  media_type: PublicFieldPlaybackMediaType;
  default_visible: boolean;
  quantity?: string;
  unit?: string;
}

export interface PublicFieldPlaybackCompositionDefinition {
  id: string;
  label: string;
  description?: string;
}

export interface PublicFieldPlaybackVisualV2 {
  layers: Record<string, PublicFieldPlaybackArtifact>;
  detail_layers?: Record<string, PublicFieldPlaybackArtifact>;
  view_box: string;
  vector_cues?: PublicFieldVectorCue[];
  legend?: {
    label: string;
    quantity?: string;
    unit: string;
    min: number;
    max: number;
    color_scale?: PublicFieldColorScale;
  };
  statistics?: Record<string, string | number | boolean | null>;
}

export interface PublicFieldPlaybackFrameV2 {
  index: number;
  coordinate: number;
  duration_ms?: number;
  compositions: Record<string, PublicFieldPlaybackVisualV2>;
}

export interface PublicFieldPlaybackAnnotation {
  id: string;
  label: string;
  frame_start?: number;
  frame_end?: number;
  body?: string;
  target_ids?: string[];
}

export interface PublicFieldPlaybackManifestV2 {
  schema_version: 'coilem.field_playback.v2';
  encoding: 'layered-raster-v1' | 'layered-webp-v1';
  width_px: number;
  height_px: number;
  detail_width_px?: number;
  detail_height_px?: number;
  frame_count: number;
  timeline: PublicFieldPlaybackTimeline;
  layers: PublicFieldPlaybackLayerDefinition[];
  compositions: PublicFieldPlaybackCompositionDefinition[];
  frames: PublicFieldPlaybackFrameV2[];
  annotations?: PublicFieldPlaybackAnnotation[];
  numerical_snapshots: PublicFieldNumericalArtifact[];
  manifest_artifact_id?: string;
}

export type PublicFieldPlaybackManifest =
  | PublicFieldPlaybackManifestV1
  | PublicFieldPlaybackManifestV2;

export interface PublicArmatureFieldComposition {
  schema_version: 'coilem.public_field_composition.armature.v1';
  source: 'magneto2d_exact_br_zero';
  cache_hit: boolean;
  elapsed_s: number;
  frame_count: number;
  frames: PublicFieldFrameDescriptor[];
  airgap_profiles?: PublicAirgapProfileDescriptor[];
  field_playback?: PublicFieldPlaybackManifest | null;
}

/** Air-gap shear stress, active mass and torque per mass (backend/motor_sizing.py). */
export interface MotorSizing {
  airgap_shear_stress_kPa?: number | null;
  airgap_radius_mm: number;
  active_mass_kg?: number | null;
  stator_steel_mass_kg: number;
  rotor_steel_mass_kg: number;
  magnet_mass_kg?: number | null;
  winding_mass_kg?: number | null;
  torque_per_active_mass_Nm_per_kg?: number | null;
  steel_density_assumed?: boolean;
}

export interface SolveResult {
  warnings?: string[];
  input_notes?: string[];
  field_playback_unavailable_reason?: string | null;
  torque_speed_analysis?: TorqueSpeedAnalysisResult | null;
  summary: {
    avg_torque_Nm: number | null;
    torque_ripple_pct: number | null;
    back_emf_fundamental_V: number | null;
    back_emf_thd_pct?: number | null;
    back_emf_thd_h6_pct?: number | null;
    back_emf_thd_h12_pct?: number | null;
    back_emf_thd_h24_pct?: number | null;
    back_emf_line_thd_h12_pct?: number | null;
    back_emf_line_thd_h24_pct?: number | null;
    Kt_Nm_per_A?: number | null;
    Ke_Vs_per_rad_mech?: number | null;
    lambda_pm_Wb?: number | null;
    /** Null when the drawing has no separate teeth; see `statorLoading`. */
    peak_flux_density_teeth_T: number | null;
    peak_flux_density_yoke_T: number;
    /** Peak-to-peak of the cogging sweep, when the run had one. */
    cogging_torque_Nm?: number | null;
    cogging?: CoggingTorqueRecord | null;
    dq_flux_linkage?: DqFluxLinkage | null;
    /** Absent on runs saved before 0.8.0, and on runs without current. */
    magnet_reverse_field?: MagnetReverseField | null;
    loss_breakdown?: LossBreakdown | null;
    /** Every loss by part; absent on runs saved before 0.8.0 (see lossTable). */
    loss_table?: LossTable | null;
    iron_loss?: IronLoss | null;
    rotor_iron_loss?: RotorIronLoss | null;
    winding_resistance?: WindingResistance | null;
    sizing?: MotorSizing | null;
    solve_time_s: number;
  };
  torque_waveform: {
    electrical_angle_deg: number[];
    torque_Nm: number[];
  };
  phase_current_waveform?: {
    electrical_angle_deg: number[];
    phase_a_A: number[];
    phase_b_A: number[];
    phase_c_A: number[];
  } | null;
  cogging_torque_waveform?: {
    electrical_angle_deg: number[];
    mechanical_angle_deg?: number[];
    torque_Nm: number[];
  } | null;
  back_emf_waveform: {
    electrical_angle_deg: number[];
    phase_a_V: number[];
    phase_b_V: number[];
    phase_c_V: number[];
    line_ab_V?: number[] | null;
    line_bc_V?: number[] | null;
    line_ca_V?: number[] | null;
  };
  back_emf_harmonic_analysis?: {
    schema_version: string;
    method: string;
    source: string;
    amplitude_convention: string;
    sample_count: number;
    electrical_fundamental_frequency_Hz: number;
    headline_harmonic_max: number;
    extended_harmonic_max: number;
    phase_a_thd_h6_pct?: number | null;
    phase_a_thd_h12_pct?: number | null;
    phase_a_thd_h24_pct?: number | null;
    line_ab_thd_h12_pct?: number | null;
    line_ab_thd_h24_pct?: number | null;
    harmonics: Array<{
      order: number;
      frequency_Hz: number;
      phase_a_rms_V: number;
      phase_b_rms_V: number;
      phase_c_rms_V: number;
      line_ab_rms_V: number;
      line_bc_rms_V: number;
      line_ca_rms_V: number;
      phase_a_pct_fundamental?: number | null;
      line_ab_pct_fundamental?: number | null;
    }>;
  } | null;
  solve_metadata: {
    run_setup?: { id: string; version: number; name: string; kind: 'reference' | 'user'; includes_numerics: boolean };
    solver_name: string;
    mesh_element_count: number;
    /** Copies of the solved sector that make the motor; null or absent when the full motor was solved. */
    sector_repeats?: number | null;
    rotor_positions: number;
    /** Where the solve's time went; absent on runs solved before it was recorded. */
    time_breakdown?: SolveTimeBreakdown | null;
    /** Hot-magnet runs (#137): the temperature and the derated Br and HcJ the solve used. */
    magnet_temperature_C?: number | null;
    magnet_remanence_T?: number | null;
    magnet_temperature_status?: PerformanceOutputStatus | null;
    magnet_temperature_status_reason?: string | null;
    magnet_intrinsic_coercivity_kA_m?: number | null;
    topology?: string;
    current_amplitude_A?: number | null;
    current_angle_deg?: number | null;
    excitation_mode?: string | null;
    current_amplitude_convention?: string | null;
    commutation_advance_deg?: number | null;
    phase_connection?: string | null;
    excitation_convention_version?: string | null;
    loaded_cycle_complete?: boolean | null;
    back_emf_computed?: boolean | null;
    torque_sweep_computed?: boolean | null;
    rated_speed_rpm?: number | null;
    mesher?: string | null;
    mesh_density?: string;
    mesh_source?: string | null;
    mesh_source_detail?: string | null;
    geometry_ir_version?: string | null;
    rotor_rotation_model?: string | null;
    torque_method?: string | null;
    nonlinear_tolerance?: number | null;
    physics_contract_version?: string | null;
  };
  field_line_plot?: PublicFieldLinePlot | null;
  iron_loss_density?: IronLossDensity | null;
  field_line_frames?: PublicFieldFrameDescriptor[] | null;
  /** The A / B / C currents the solver applied at each solved position (the Field solution's Phases). */
  slot_excitation_frames?: Array<{ angle_deg: number; phase_current_a: number[] }> | null;
  field_playback?: PublicFieldPlaybackManifest | null;
  saved_run?: PublicSavedRun | null;
  /** Read-only presentation of recorded solver evidence; absent in older responses. */
  solver_convergence?: SolverConvergenceReport | null;
  /** Absent for runs saved before qualification was recorded. */
  qualification?: PublicQualification | null;
  /** Browser wall time from Run through receipt of the saved result; absent on older/reloaded runs. */
  workflow_elapsed_s?: number;
}

export interface ConvergenceRow {
  key: string;
  label: string;
  value: string;
}

export interface SolverConvergenceReport {
  schema_version: 'coilem.solver_convergence.v1';
  status: 'ok' | 'review' | 'partial' | 'not_recorded';
  status_label: string;
  summary: ConvergenceRow[];
  methods: Array<{ method: string; label: string; summary: ConvergenceRow[]; details: ConvergenceRow[] }>;
  warnings: string[];
  notes: string[];
  positions: Array<{
    sweep: 'loaded' | 'no_load';
    index: number;
    electrical_angle_deg: number | null;
    review: boolean;
    stopping_ratio: number | null;
    iteration_fraction: number | null;
    record: {
      method: 'picard' | 'newton' | 'linear';
      iterations: number;
      max_iterations: number;
      stage_iterations: number[];
      stage_iteration_cap: number;
      solution_reused: boolean;
      raw_max_residual: number | null;
      scaled_residual: number | null;
      tolerance: number;
      residual_definition: string;
      stopping_test: string;
    } | null;
  }>;
}

export interface PublicSavedRun {
  schema_version: 'coilem.solve_run.v2';
  project_slug: string;
  run_id: string;
  path: string;
  completed_at?: string | null;
}

export interface MaterialCatalog {
  steels: string[];
  magnet_grades: string[];
  conductors: string[];
  models?: Record<string, PublicMaterialModel>;
}

export interface PublicMaterialCapabilities {
  material_curve: boolean;
  saturation_visualization: boolean;
  hysteresis_loop: boolean;
  demagnetization_assessment: boolean;
  temperature_dependence: boolean;
  core_loss: boolean;
}

export interface PublicMaterialCurve {
  x_quantity: 'field_strength';
  x_unit: 'A/m';
  x_scale: 'log1p' | 'linear';
  y_quantity: 'flux_density';
  y_unit: 'T';
  points: Array<[number, number]>;
}

export interface PublicMaterialModel {
  id: string;
  display_name: string;
  kind: 'electrical_steel' | 'permanent_magnet' | 'conductor';
  model_kind: 'nonlinear_bh' | 'linear_recoil' | 'electromagnetic_region';
  model_revision: string;
  model_hash: string;
  properties: Record<string, number | string | number[]>;
  capabilities: PublicMaterialCapabilities;
  curve?: PublicMaterialCurve | null;
  limitations: string[];
  source?: {
    label: string;
    url: string;
  } | null;
}

export const DEFAULT_CONFIG: MotorConfig = {
  schema_version: '1.0',
  topology: 'SPM',
  stator: {
    OD_mm: 200,
    ID_mm: 120,
    slot_count: 12,
    stack_length_mm: 100,
    // A 6 mm body opening plus 1.5 mm shoe overhang per side leaves a 3 mm
    // physical mouth. The 26.2 mm yoke-side tooth leaves a 16.7 mm slot body,
    // replacing the old full-depth 2-to-17.3 mm triangular winding pocket.
    slot_opening_mm: 6,
    tooth_width_mm: 26.2,
    yoke_thickness_mm: 18,
    tooth_shoe_enabled: true,
    tooth_shoe_height_mm: 2.5,
    tooth_shoe_overhang_mm: 1.5,
  },
  rotor: {
    OD_mm: 110,
    ID_mm: 30,
    magnet_thickness_mm: 4,
    // 31.8 mm (71% of the pole at the magnet's centre radius) sits on this
    // motor's cogging minimum: at Standard accuracy it gives 10.67 N·m with
    // 10.5% torque ripple, against 10.59 N·m and 17.8% at the former 31.4 mm.
    // Ripple rises fast either side (about 30% at 31.0 mm, 25% at 32.2 mm).
    magnet_width_mm: 31.8,
    pole_count: 8,
    magnet_embrace: 0.7,
    bridge_thickness_mm: 1,
    ipm_topology: 'flat_buried',
    flat_buried_magnet_shape: 'straight',
    side_bridge_thickness_mm: 1.2,
    pocket_clearance_mm: 0.25,
    magnet_angle_deg: 0,
    v_angle_deg: 60,
    v_depth_mm: 8,
    inner_web_thickness_mm: 2,
    outer_bridge_thickness_mm: 1.5,
  },
  winding: {
    type: 'concentrated',
    turns_per_coil: 15,
    layers: 1,
    parallel_paths: 2,
  },
  materials: {
    stator_steel: 'M350-50A',
    rotor_steel: 'M350-50A',
    magnet_grade: 'N42',
    conductor: 'copper',
  },
  solve_params: {
    solve_quality: 'standard',
    rotor_sweep_range_deg: 60,
    rotor_step_deg: 15,
    mesh_density: 'normal',
    mesh_source: 'native',
    mesher: 'magnetomesh',
    corner_refinement: true,
    mesh_build: 'precise',
    symmetry: 'full',
    rotor_rotation_model: 'remesh_per_step',
    torque_method: 'weighted_stress',
    nonlinear_solver: 'newton',
    linear_solver_preconditioner: 'direct',
    current_amplitude_A: 30,
    current_amplitude_convention: 'rms',
    current_angle_deg: 0,
    excitation_mode: 'sinusoidal',
    commutation_advance_deg: 0,
    phase_connection: 'wye',
    rated_speed_rpm: 2400,
    // Unset means 20 °C; kept in the defaults so a design file keeps the field (#136).
    winding_temperature_C: null,
  },
  solve_options: {
    torque_sweep: true,
    back_emf: true,
    flux_density: true,
    cogging_torque: false,
    losses_efficiency: false,
    torque_speed_envelope: false,
    thd_analysis: true,
  },
};

export function cloneDefaultConfig(): MotorConfig {
  return structuredClone(DEFAULT_CONFIG);
}
