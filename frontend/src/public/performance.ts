/**
 * Performance outputs as the backend stores them (backend/models/performance.py):
 * d/q flux linkage, losses, the flux-linkage map, the torque-speed envelope
 * and the efficiency map.
 *
 * Currents are peak phase amperes and flux linkages per-phase peak webers, in
 * the amplitude-invariant d/q frame: T = 1.5·P·(λd·iq − λq·id). The current
 * angle γ is measured from the q-axis, positive toward flux weakening, so
 * id = −I·sin γ and iq = I·cos γ. Speeds are mechanical rpm.
 */

export type PerformanceOutputStatus = 'qualified' | 'experimental' | 'unavailable';
export type CurrentAngleConvention = 'q_axis_gamma_flux_weakening_positive';
export type DqTransform = 'amplitude_invariant_park';

export interface WireSpec {
  wire_bare_diameter_mm: number;
  strands_in_hand?: number;
  insulation_build_mm?: number | null;
  end_turn_extension_mm?: number | null;
  slot_fill_limit?: number | null;
}

export interface DqFluxLinkage {
  current_angle_convention: CurrentAngleConvention;
  transform: DqTransform;
  i_d_A: number;
  i_q_A: number;
  lambda_d_Wb: number;
  lambda_q_Wb: number;
  torque_dq_Nm: number;
  torque_agreement_pct?: number | null;
  current_angle_deg?: number | null;
  lambda_pm_Wb?: number | null;
  apparent_L_d_H?: number | null;
  apparent_L_q_H?: number | null;
  positions?: number;
  /** How the d-axis was placed; 'applied_current_angle' when the run had no no-load sweep. */
  d_axis_source?: 'no_load_flux_linkage' | 'applied_current_angle';
  /** Of λd and λq. Absent on runs stored before the record carried it (outputStatus.ts). */
  status?: PerformanceOutputStatus;
  status_reason?: string | null;
  /** Of the apparent Ld and Lq and the quantities from them; absent on runs stored before 0.5.0's freeze. */
  inductance_status?: PerformanceOutputStatus;
  inductance_status_reason?: string | null;
}

/** Losses at the solved point (#138): P_shaft = T·ω − iron − mechanical, P_in = T·ω + copper. */
export interface LossBreakdown {
  speed_rpm: number;
  phase_current_rms_A: number;
  electromagnetic_torque_Nm: number;
  shaft_torque_Nm: number;
  electromagnetic_power_W: number;
  phase_resistance_ohm: number;
  winding_temperature_C: number;
  copper_loss_W: number;
  copper_active_loss_W: number;
  copper_end_winding_loss_W: number;
  /** Skin and proximity loss in the stack, on top of copper_loss_W; null when it is not known. */
  winding_ac_loss_W?: number | null;
  winding_skin_loss_W?: number | null;
  winding_proximity_loss_W?: number | null;
  winding_ac_loss_status?: PerformanceOutputStatus | null;
  winding_ac_loss_status_reason?: string | null;
  iron_loss_W?: number | null;
  iron_hysteresis_loss_W?: number | null;
  iron_eddy_loss_W?: number | null;
  iron_loss_status: PerformanceOutputStatus;
  iron_loss_status_reason?: string | null;
  rotor_iron_loss_W?: number | null;
  rotor_hysteresis_loss_W?: number | null;
  rotor_lamination_eddy_loss_W?: number | null;
  rotor_iron_loss_status?: PerformanceOutputStatus | null;
  rotor_iron_loss_status_reason?: string | null;
  /** Eddy-current loss in the magnets, solved with the rotor iron loss. */
  magnet_loss_W?: number | null;
  magnet_loss_status?: PerformanceOutputStatus | null;
  magnet_loss_status_reason?: string | null;
  loss_scope?: 'stator_only' | 'rotor_only' | 'stator_and_rotor';
  mechanical_loss_W: number;
  mechanical_loss_status_reason?: string | null;
  total_loss_W: number;
  shaft_power_W: number;
  input_power_W: number;
  efficiency_pct?: number | null;
  efficiency_status: PerformanceOutputStatus;
  efficiency_status_reason?: string | null;
}

/** Iron loss per kilogram of each element of the result's field_line_plot mesh; null outside the stator iron. */
export interface IronLossDensity {
  mesh: 'field_line_plot';
  element_w_per_kg: Array<number | null>;
  /** Hysteresis and eddy-current parts of element_w_per_kg; absent on runs saved before the split. */
  element_hysteresis_w_per_kg?: Array<number | null> | null;
  element_eddy_w_per_kg?: Array<number | null> | null;
  max_w_per_kg: number;
}

/** Rotor iron loss from a full mechanical-turn material history (#306). */
export interface RotorIronLoss {
  status: PerformanceOutputStatus;
  status_reason?: string | null;
  method: 'rotor_material_harmonic/v1';
  reference_frame: 'rotor_material';
  solved_region: 'full_motor' | 'sector';
  steel: string;
  coefficient_source?: string | null;
  coefficients?: Record<string, number> | null;
  stacking_factor?: number | null;
  speed_rpm?: number | null;
  mechanical_frequency_Hz?: number | null;
  samples_per_mechanical_turn?: number | null;
  /** Equal parts of the turn that look alike from the rotor; only one is solved. Older results have none and solved the full turn. */
  repeats_per_turn?: number | null;
  mechanical_span_deg: 360;
  rotor_iron_loss_W?: number | null;
  rotor_hysteresis_loss_W?: number | null;
  rotor_lamination_eddy_loss_W?: number | null;
  rotor_iron_mass_kg?: number | null;
  share_above_validated_frequency?: number | null;
  share_above_validated_flux_density?: number | null;
  validated_max_frequency_Hz: number;
  validated_max_flux_density_T: number;
  endpoint_max_component_difference_T?: number | null;
  endpoint_rms_component_difference_T?: number | null;
  history_sha256?: string | null;
  /** Eddy-current loss of the magnets, from the same turn. */
  magnets?: { status: PerformanceOutputStatus; status_reason: string; magnet_loss_W?: number | null } | null;
}

/** Rotor iron and magnet loss at a point whose rotor was not solved, estimated from points that were. */
export interface InterpolatedRotorLoss {
  method: 'between_currents/v1' | 'between_magnet_temperatures/v1';
  status: 'experimental';
  speed_rpm: number;
  rotor_hysteresis_loss_W: number;
  rotor_lamination_eddy_loss_W: number;
  magnet_loss_status?: PerformanceOutputStatus | null;
  magnet_loss_W?: number | null;
}

/** Where a map solved both losses, and how far the estimate was off at points that only checked it. */
export interface RotorLossSampling {
  solved_points: Array<[number, number]>;
  check_points: Array<[number, number]>;
  check_limit_pct: number;
  rotor_iron_difference_pct?: number | null;
  magnet_difference_pct?: number | null;
  /** False when the estimate missed a check point by more than the limit, so every point was solved. */
  accepted: boolean;
  estimated_points: number;
}

/** A completed v1 history has an independent closure position beyond the solved part of the turn. */
export function rotorHistoryPositions(rotor?: RotorIronLoss | null): number | null {
  const samples = rotor?.samples_per_mechanical_turn;
  return rotor?.method === 'rotor_material_harmonic/v1' && (rotor.status === 'experimental' || rotor.status === 'qualified')
    && typeof samples === 'number' && Number.isSafeInteger(samples) && samples >= 8 ? samples / (rotor.repeats_per_turn ?? 1) + 1 : null;
}

/** Stator iron loss over one electrical period at the solved point (#138). */
export interface IronLoss {
  status: PerformanceOutputStatus;
  status_reason?: string | null;
  model: 'grade_limit_harmonic_steinmetz';
  steel: string;
  electrical_frequency_Hz?: number | null;
  iron_loss_W?: number | null;
  iron_hysteresis_loss_W?: number | null;
  iron_eddy_loss_W?: number | null;
  iron_teeth_loss_W?: number | null;
  iron_yoke_loss_W?: number | null;
  stator_iron_mass_kg?: number | null;
  share_above_validated_frequency?: number | null;
  share_above_validated_flux_density?: number | null;
  validated_max_frequency_Hz: number;
  validated_max_flux_density_T: number;
}

export interface FluxLinkageMapPoint {
  current_peak_A: number;
  gamma_deg: number;
  i_d_A: number;
  i_q_A: number;
  status: 'ok' | 'failed' | 'pending';
  avg_torque_Nm?: number | null;
  torque_ripple_pct?: number | null;
  lambda_d_Wb?: number | null;
  lambda_q_Wb?: number | null;
  iron_loss_W?: number | null;
  iron_hysteresis_loss_W?: number | null;
  iron_eddy_loss_W?: number | null;
  rotor_iron_loss?: RotorIronLoss | null;
  rotor_loss_interpolated?: InterpolatedRotorLoss | null;
  nonlinear_iterations_max?: number | null;
  nonlinear_residual_max?: number | null;
  error?: string | null;
}

export interface FluxLinkageMap {
  kind: 'flux_linkage_map';
  schema_version: 1;
  current_angle_convention: CurrentAngleConvention;
  transform: DqTransform;
  scope_key: string;
  pole_pairs: number;
  current_peak_A: number[];
  gamma_deg: number[];
  reference_speed_rpm: number;
  magnet_temperature_C?: number | null;
  rotor_positions: number;
  mesh_density: string;
  torque_method?: string | null;
  rotor_iron_loss_requested?: boolean;
  rotor_loss_sampling?: RotorLossSampling | null;
  points: FluxLinkageMapPoint[];
}

export interface DriveLimits {
  dc_bus_V: number;
  modulation_index_max: number;
  peak_current_A: number;
  continuous_current_A?: number | null;
  max_speed_rpm: number;
  /** The design's winding connection; absent means wye. Currents above are the drive's line currents. */
  phase_connection?: 'wye' | 'delta';
}

export type TorqueSpeedRegion = 'mtpa' | 'field_weakening' | 'mtpv';

/** How the drive picks the current for a torque: the smallest (MTPA, then field weakening) or the least total loss. */
export type DriveControl = 'mtpa' | 'least_loss';

export interface TorqueSpeedCurve {
  limit: 'peak' | 'continuous';
  speed_rpm: number[];
  torque_Nm: number[];
  power_W: number[];
  i_d_A: number[];
  i_q_A: number[];
  phase_voltage_peak_V: number[];
  region: TorqueSpeedRegion[];
  base_speed_rpm: number;
  max_speed_rpm: number;
  peak_power_W: number;
}

export interface TorqueSpeedEnvelope {
  kind: 'torque_speed_envelope';
  schema_version: 1;
  map_scope_key: string;
  limits: DriveLimits;
  phase_resistance_ohm: number;
  winding_temperature_C: number;
  curves: TorqueSpeedCurve[];
  status: PerformanceOutputStatus;
  status_reason?: string | null;
}

/** Matrices have one row per torque_Nm value and one column per speed_rpm value; null is outside the envelope. */
export interface EfficiencyMap {
  kind: 'efficiency_map';
  schema_version: 1;
  map_scope_key: string;
  speed_rpm: number[];
  torque_Nm: number[];
  efficiency_pct: Array<Array<number | null>>;
  copper_loss_W: Array<Array<number | null>>;
  iron_loss_W: Array<Array<number | null>>;
  /** Stator iron on its own and the copper loss's share inside the stack; absent on maps saved before 0.8.0. */
  stator_iron_loss_W?: Array<Array<number | null>> | null;
  copper_active_fraction?: number | null;
  loss_scope?: 'stator_only' | 'stator_and_rotor';
  rotor_iron_loss_W?: Array<Array<number | null>> | null;
  rotor_iron_loss_status?: PerformanceOutputStatus | null;
  /** Eddy-current loss of the magnets, not part of iron_loss_W; absent when the map has no record of it. */
  magnet_loss_W?: Array<Array<number | null>> | null;
  magnet_loss_status?: PerformanceOutputStatus | null;
  /** AC loss of the winding inside the stack, not part of copper_loss_W; null where the method does not hold, absent without a slot field. */
  winding_ac_loss_W?: Array<Array<number | null>> | null;
  winding_ac_loss_status?: PerformanceOutputStatus | null;
  winding_ac_loss_status_reason?: string | null;
  /** The least-loss phase current at each point, rms, and its current angle γ. */
  phase_current_rms_A?: Array<Array<number | null>> | null;
  current_angle_deg?: Array<Array<number | null>> | null;
  control?: DriveControl;
  mechanical_loss_W: number;
  mechanical_reference_speed_rpm?: number | null;
  mechanical_air_drag_share?: number | null;
  /** The mechanical loss used at each speed_rpm; absent on maps that used one value for all. */
  mechanical_loss_by_speed_W?: number[] | null;
  winding_temperature_C: number;
  status: PerformanceOutputStatus;
  status_reason?: string | null;
}

/** Map grid choice for /performance/map/* (#139). */
export interface MapSettings {
  preset: 'preview' | 'standard';
  peak_current_A: number;
}

export interface FluxLinkageMapPayload {
  map: FluxLinkageMap;
  /** Each point's FEM torque as a percentage of its d/q torque; null at zero current or failed points. */
  torque_agreement_pct: Array<number | null>;
}

export interface PerformanceMapStatus {
  scope_key: string;
  solves_total: number;
  solves_finished: number;
  /** Rotor positions each map point solves for its torque and flux. */
  positions_per_point?: number;
  /** Points that also solve rotor iron and magnet loss, those already stored, and the extra rotor positions of each. */
  rotor_loss_points?: number;
  rotor_loss_points_finished?: number;
  rotor_loss_positions_per_point?: number;
  map: FluxLinkageMap | null;
  torque_agreement_pct?: Array<number | null>;
}

export interface PerformanceMapProgress {
  done: number;
  total: number;
  elapsed_s: number;
  stage?: string;
  current_peak_A?: number;
  gamma_deg?: number;
  status?: FluxLinkageMapPoint['status'];
  eta_s?: number | null;
}

/** Downloads of the Torque–speed tab: the PDF, the performance CSV and the id/iq lookup table. */
export type PerformanceReportKind = 'pdf' | 'csv' | 'idiq';

/** What the report needs beyond the drive request (backend/performance_report.py ReportContext). */
export interface PerformanceReportContext {
  thermal_rating?: import('./thermal').ThermalRating | null;
  design_name: string | null;
  current_unit: 'A rms' | 'A peak';
  dc_bus_source: 'design' | 'entered' | 'estimated';
  map_preset: string | null;
  solved_point: { speed_rpm: number; torque_Nm: number; current_angle_deg: number | null } | null;
  /** The run derated its magnets for temperature, so every map point did too. */
  magnet_temperature_derated: boolean;
  /** The status of the winding record the phase resistance comes from, as the tab shows it. */
  phase_resistance: { status: PerformanceOutputStatus; reason: string } | null;
  /** The run's magnet derating status, when it derated its magnets. */
  magnet_temperature: { status: PerformanceOutputStatus; reason: string } | null;
}

export interface DrivePerformance {
  envelope: TorqueSpeedEnvelope;
  efficiency_map: EfficiencyMap;
}

export interface TorqueSpeedAnalysisSettings {
  preset: MapSettings['preset'];
  limits: DriveLimits;
  control: DriveControl;
}

export interface TorqueSpeedAnalysisResult extends FluxLinkageMapPayload {
  status?: 'complete' | 'partial';
  status_reason?: string | null;
  envelope: TorqueSpeedEnvelope | null;
  efficiency_map: EfficiencyMap | null;
  settings: TorqueSpeedAnalysisSettings;
  winding_resistance?: import('./windingResistance').WindingResistance | null;
  mechanical_loss_W: number;
}
