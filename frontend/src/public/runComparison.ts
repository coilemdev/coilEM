import type { SolveResult } from './model';
import { isSolveTimeBreakdown } from './solveTime';
import { rotorHistoryPositions } from './performance';
import type { ComparisonInputs } from './runInputChanges';
import { record } from './solveProfiles';
import { lossPart, lossTable, lossWatts, missingLosses, type LossPartKey } from './lossTable';
import type { LossBreakdown, PerformanceOutputStatus, TorqueSpeedAnalysisResult } from './performance';

/** Envelope curves are stored outputs; map grids, efficiency matrices and field meshes are omitted. */
export type ComparisonResult = Pick<SolveResult, 'summary' | 'solve_metadata' | 'torque_waveform' | 'back_emf_waveform' | 'cogging_torque_waveform'> & {
  rotorLossRequested?: boolean;
  torque_speed_analysis?: Pick<TorqueSpeedAnalysisResult, 'status' | 'status_reason' | 'settings' | 'envelope'> | null;
};

export interface ComparisonFields {
  frames: Array<{ angle_deg: number; artifact_id: string }>;
  snapshot_available: boolean;
  snapshot_angle_deg: number | null;
  playback_removed: boolean;
}

interface RecordedRun {
  project_slug: string;
  run_id: string;
  status: string;
  solver_name?: string | null;
  completed_at?: string | null;
  design_scope?: string | null;
}

/** Never select a newer run, a partial run, or another project's run as the baseline. Unnamed
 * designs share a slug, so design scopes must match where both runs recorded one. */
export function previousCompletedRun<T extends RecordedRun>(runs: T[], current: Pick<RecordedRun, 'project_slug' | 'run_id' | 'completed_at' | 'design_scope'>): T | undefined {
  const completed = Date.parse(current.completed_at ?? '');
  if (!Number.isFinite(completed)) return undefined;
  return runs.filter(run => run.project_slug === current.project_slug && run.run_id !== current.run_id
    && (!run.design_scope || !current.design_scope || run.design_scope === current.design_scope)
    && run.status === 'complete' && run.solver_name?.toLowerCase().startsWith('magneto2d')
    && Date.parse(run.completed_at ?? '') < completed)
    .sort((a, b) => Date.parse(b.completed_at!) - Date.parse(a.completed_at!))[0];
}

const samples = (value: unknown): number[] => Array.isArray(value) ? value : [];

/** Older comparison responses use {} when an analysis has no CSV rows. */
export function normalizeComparisonResult(result: ComparisonResult, inputs?: ComparisonInputs | null): ComparisonResult {
  const options = inputs?.config?.solve_options;
  const cogging = result.cogging_torque_waveform;
  const coggingAngles = samples(cogging?.electrical_angle_deg);
  const coggingValues = samples(cogging?.torque_Nm);
  const hasCogging = coggingAngles.length >= 2 && coggingAngles.length === coggingValues.length
    && coggingAngles.every(Number.isFinite) && coggingValues.every(Number.isFinite);
  return {
    ...result,
    // The saved solve_options object omits rotor_iron_loss when it is off.
    ...(record(options) ? { rotorLossRequested: options.rotor_iron_loss === true } : {}),
    cogging_torque_waveform: hasCogging ? { ...cogging, electrical_angle_deg: coggingAngles, torque_Nm: coggingValues } : null,
    torque_waveform: {
      ...result.torque_waveform,
      electrical_angle_deg: samples(result.torque_waveform?.electrical_angle_deg),
      torque_Nm: samples(result.torque_waveform?.torque_Nm),
    },
    back_emf_waveform: {
      ...result.back_emf_waveform,
      electrical_angle_deg: samples(result.back_emf_waveform?.electrical_angle_deg),
      phase_a_V: samples(result.back_emf_waveform?.phase_a_V),
      phase_b_V: samples(result.back_emf_waveform?.phase_b_V),
      phase_c_V: samples(result.back_emf_waveform?.phase_c_V),
    },
  };
}

export interface ComparisonTimingRow {
  key: string;
  label: string;
  group: 'Elapsed time' | 'Work performed';
  unit: 's' | '';
  before: number | null;
  after: number | null;
}

const nonnegative = (value: unknown): number | null => typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null;
const count = (value: unknown): number | null => Number.isInteger(value) ? nonnegative(value) : null;

function recordedRotorHistoryPositions(result: ComparisonResult): number | null {
  const rotor = result.summary.rotor_iron_loss;
  if (!rotor && result.rotorLossRequested === false) return 0;
  return rotorHistoryPositions(rotor);
}

/** Compare elapsed partitions, never the overlapping sums of worker stage times. */
export function compareRunTiming(before: ComparisonResult, after: ComparisonResult) {
  const a = isSolveTimeBreakdown(before.solve_metadata.time_breakdown) ? before.solve_metadata.time_breakdown : null;
  const b = isSolveTimeBreakdown(after.solve_metadata.time_breakdown) ? after.solve_metadata.time_breakdown : null;
  const rows: ComparisonTimingRow[] = [];
  if (a || b) {
    // Results calls this Solver time; its Total elapsed also counts playback images and saving (QA 0.5.8 UI-5).
    rows.push({ key: 'elapsed', label: 'Solver time', group: 'Elapsed time', unit: 's', before: nonnegative(a?.elapsed_s), after: nonnegative(b?.elapsed_s) });
    for (const [key, label] of [['meshing', 'Meshing'], ['field_solve', 'Field solve'], ['packaging', 'Packaging results']]) {
      rows.push({ key, label, group: 'Elapsed time', unit: 's',
        before: nonnegative(a?.elapsed_steps.find(step => step?.key === key)?.seconds),
        after: nonnegative(b?.elapsed_steps.find(step => step?.key === key)?.seconds) });
    }
  }
  const work = [
    ['mesh_elements', 'Mesh elements, first position', before.solve_metadata.mesh_element_count, after.solve_metadata.mesh_element_count],
    ['rotor_positions', 'Loaded sweep positions', before.solve_metadata.rotor_positions, after.solve_metadata.rotor_positions],
    ['rotor_history_positions', 'Rotor iron loss positions (history + closure)', recordedRotorHistoryPositions(before), recordedRotorHistoryPositions(after)],
    ['meshes_built', 'Meshes generated', a?.counts?.meshes_built, b?.counts?.meshes_built],
    ['meshes_rotated', 'Meshes rotated', a?.counts?.meshes_rotated, b?.counts?.meshes_rotated],
    ['solves', 'Field solves', a?.counts?.solves, b?.counts?.solves],
    ['field_frames', 'Field frames', a?.counts?.field_frames, b?.counts?.field_frames],
  ] as const;
  for (const [key, label, left, right] of work) {
    if (count(left) !== null || count(right) !== null) rows.push({ key, label, group: 'Work performed', unit: '', before: count(left), after: count(right) });
  }
  return { recordedBefore: Boolean(a), recordedAfter: Boolean(b), rows };
}

export interface ComparisonLossCell {
  value: number | null;
  missing?: 'Not recorded' | 'Unavailable' | 'Not applicable' | 'Off' | 'Not calculated';
  status?: PerformanceOutputStatus;
  reason?: string;
  partial?: boolean;
}

export interface ComparisonLossRow {
  key: string;
  label: string;
  unit: 'W' | 'N·m' | '%';
  before: ComparisonLossCell;
  after: ComparisonLossCell;
  comparable: boolean;
  /** Why a delta is withheld although both values exist. */
  basisNote?: string;
  indent?: boolean;
}

const finiteNumber = (value: unknown): number | null => typeof value === 'number' && Number.isFinite(value) ? value : null;
const outputStatus = (value: unknown): PerformanceOutputStatus | undefined => value === 'qualified' || value === 'experimental' || value === 'unavailable' ? value : undefined;

/** Read recorded losses only; incomplete shaft outputs and full outputs have different bases. */
export function compareRunLosses(before: ComparisonResult, after: ComparisonResult, includeAllTotals = false): ComparisonLossRow[] | null {
  if (!before.summary.loss_breakdown && !after.summary.loss_breakdown) return null;
  type Descriptor = { key: string; label: string; field?: keyof LossBreakdown; part?: LossPartKey; unit: ComparisonLossRow['unit']; indent?: boolean; status?: 'efficiency' | 'iron' | 'rotor' | 'copper'; };
  const descriptors: Descriptor[] = [
    { key: 'efficiency', label: 'Efficiency', field: 'efficiency_pct', unit: '%', status: 'efficiency' },
    { key: 'input', label: 'Input power', field: 'input_power_W', unit: 'W' },
    { key: 'shaft', label: 'Shaft power', field: 'shaft_power_W', unit: 'W' },
    { key: 'shaft_torque', label: 'Shaft torque', field: 'shaft_torque_Nm', unit: 'N·m' },
    { key: 'copper', label: 'Copper loss', field: 'copper_loss_W', unit: 'W', status: 'copper' },
    { key: 'copper_active', label: 'Copper, stack', field: 'copper_active_loss_W', unit: 'W', indent: true },
    { key: 'copper_end', label: 'Copper, end turns', field: 'copper_end_winding_loss_W', unit: 'W', indent: true },
    { key: 'iron', label: 'Stator iron loss', field: 'iron_loss_W', unit: 'W', status: 'iron' },
    { key: 'hysteresis', label: 'Stator iron, hysteresis', field: 'iron_hysteresis_loss_W', unit: 'W', indent: true, status: 'iron' },
    { key: 'eddy', label: 'Stator iron, lamination eddy', field: 'iron_eddy_loss_W', unit: 'W', indent: true, status: 'iron' },
    { key: 'rotor_iron', label: 'Rotor iron loss', field: 'rotor_iron_loss_W', unit: 'W', status: 'rotor' },
    { key: 'rotor_hysteresis', label: 'Rotor iron, hysteresis', field: 'rotor_hysteresis_loss_W', unit: 'W', indent: true, status: 'rotor' },
    { key: 'rotor_eddy', label: 'Rotor iron, lamination eddy', field: 'rotor_lamination_eddy_loss_W', unit: 'W', indent: true, status: 'rotor' },
    { key: 'winding_ac', label: 'Winding AC loss', part: 'winding_ac', unit: 'W' },
    { key: 'magnets', label: 'Magnet loss', part: 'magnets', unit: 'W' },
    { key: 'mechanical', label: 'Mechanical loss', field: 'mechanical_loss_W', unit: 'W' },
    { key: 'total', label: 'Total loss', field: 'total_loss_W', unit: 'W' },
    { key: 'subtotal', label: 'Known loss subtotal', field: 'total_loss_W', unit: 'W' },
  ];
  const cell = (run: ComparisonResult, row: Descriptor): ComparisonLossCell => {
    const loss = run.summary.loss_breakdown;
    if (!loss) return { value: null, missing: 'Not recorded' };
    if (row.part) {
      const found = lossPart(lossTable(run.summary)!, row.part);
      const value = finiteNumber(found?.loss_W);
      return { value, ...(value === null ? { missing: found?.status === 'unavailable' ? 'Unavailable' as const : 'Not calculated' as const } : {}),
        status: outputStatus(found?.status), reason: found?.status_reason || undefined };
    }
    const recorded = finiteNumber(row.field && loss[row.field]);
    const without = missingLosses(lossTable(run.summary)!), subtotal = without.length > 0;
    // The AC loss of the winding is on the supply side: without it the sum is a subtotal, and the shaft output is whole.
    const partial = without.some(key => key !== 'winding_ac');
    if (row.key === 'total' && subtotal) return { value: null, missing: 'Unavailable' };
    if (row.key === 'subtotal' && !subtotal) return { value: null, missing: 'Not applicable' };
    // A run solved without the rotor option has no rotor loss to record: it was off, as What changed? says (#348).
    if (row.status === 'rotor' && loss.rotor_iron_loss_status == null && recorded === null) return { value: null, missing: 'Off' };
    const status = outputStatus(row.status === 'efficiency' ? loss.efficiency_status
      : row.status === 'iron' ? loss.iron_loss_status : row.status === 'rotor' ? loss.rotor_iron_loss_status
        : row.status === 'copper' ? run.summary.winding_resistance?.status : undefined);
    const reason = row.status === 'efficiency' ? loss.efficiency_status_reason
      : row.status === 'iron' ? loss.iron_loss_status_reason : row.status === 'rotor' ? loss.rotor_iron_loss_status_reason
        : row.status === 'copper' ? run.summary.winding_resistance?.status_reason : undefined;
    const value = status === 'unavailable' ? null : recorded;
    return { value, ...(value === null ? { missing: status === 'unavailable' ? 'Unavailable' as const : 'Not recorded' as const } : {}),
      status, reason: reason || undefined, partial: value !== null && partial && (row.key === 'shaft' || row.key === 'shaft_torque') };
  };
  const hasRotorRecord = before.summary.loss_breakdown?.rotor_iron_loss_status != null || after.summary.loss_breakdown?.rotor_iron_loss_status != null;
  // These losses enter the total, the shaft output and so the efficiency: with one of them in one
  // run only, those rows are on different loss bases and get no delta (#333).
  const optional: Array<[LossPartKey, string]> = [['rotor_iron', 'rotor iron loss'], ['magnets', 'magnet loss'], ['winding_ac', 'winding AC loss']];
  const tables = [lossTable(before.summary), lossTable(after.summary)];
  const known = (index: number, key: LossPartKey) => tables[index] !== null && lossWatts(tables[index]!, key) !== null;
  const onlyInOne = tables[0] && tables[1] ? optional.filter(([key]) => known(0, key) !== known(1, key)).map(([, name]) => name) : [];
  const scopeRows = new Set(['efficiency', 'shaft', 'shaft_torque', 'total', 'subtotal']);
  const calculated = (key: LossPartKey) => tables.some(table => table && lossPart(table, key)?.status !== 'not_calculated');
  return descriptors.filter(row => (row.status !== 'rotor' || hasRotorRecord) && (!row.part || calculated(row.part))).map(row => {
    const a = cell(before, row), b = cell(after, row);
    const sameBasis = !(onlyInOne.length && scopeRows.has(row.key));
    return { key: row.key, label: row.label, unit: row.unit, indent: row.indent, before: a, after: b,
      comparable: a.value !== null && b.value !== null && Boolean(a.partial) === Boolean(b.partial) && sameBasis,
      ...(sameBasis ? {} : { basisNote: `Only one of these runs includes ${onlyInOne.join(' and ')}, so this value is on a different loss basis.` }) };
  }).filter(row => includeAllTotals || !['total', 'subtotal'].includes(row.key) || row.before.value !== null || row.after.value !== null);
}
