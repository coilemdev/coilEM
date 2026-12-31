/** Saved runs side by side at their own temperatures, from the last calculation each run has. */

import { lossPart, lossSumLabel, type LossPartKey, type LossTable } from './lossTable';
import type { ComparisonLossCell } from './runComparison';
import { LEFT_OUT_NAMES, lossesInNone, noEfficiencyReason, RUNNING_LOSSES, type RunningPoint } from './runningPoint';
import { sameThermalInputs } from './thermal';

/** A run's calculation; null when it has none, and 'unreadable' when it could not be loaded. */
export type RunRunningPoint = RunningPoint | null | 'unreadable';

export interface RunningComparisonRow {
  key: string; label: string;
  /** 'C' is a temperature: shown in the chosen unit, and without a percentage. */
  unit: '%' | 'C' | 'N·m' | 'W';
  cells: ComparisonLossCell[];
  comparable: boolean[];
  basisNotes: Array<string | null>;
}

const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);

/** No rows when no run has the calculation. The first run is the baseline. With `labels`, a run without an efficiency gets its reason as a note. */
export function compareRunningPoints(points: RunRunningPoint[], labels: string[] = []): { rows: RunningComparisonRow[]; notes: string[] } {
  if (!points.some((point) => point && point !== 'unreadable')) return { rows: [], notes: [] };
  const losses = points.map((point) => point && point !== 'unreadable' ? point.running?.loss_table ?? null : null);
  const watts = (index: number, key: LossPartKey) => { const table = losses[index]; const value = table ? lossPart(table, key)?.loss_W : null; return finite(value) ? value : null; };
  const cell = (point: RunRunningPoint, value: number | null | undefined, key: string): ComparisonLossCell => {
    if (point === 'unreadable') return { value: null, missing: 'Unavailable', reason: 'The saved calculation could not be read.' };
    if (!point) return { value: null, missing: 'Not calculated' };
    return finite(value) ? { value } : { value: null, missing: 'Unavailable', reason: (key === 'efficiency' && noEfficiencyReason(point)) || point.status_reason };
  };
  // A loss that only one of two runs counts puts their totals on different bases, as in the table of the runs as solved.
  const onlyInOne = points.map((_, index) => index === 0 || !losses[0] || !losses[index] ? []
    : RUNNING_LOSSES.filter(([key]) => (watts(0, key) === null) !== (watts(index, key) === null)).map(([key]) => LEFT_OUT_NAMES[key]));
  const row = (key: string, label: string, unit: RunningComparisonRow['unit'], values: Array<number | null | undefined>, dependsOnBasis = false): RunningComparisonRow => {
    const cells = points.map((point, index) => cell(point, values[index], key));
    return { key, label, unit, cells,
      comparable: cells.map((item, index) => index > 0 && item.value !== null && cells[0].value !== null && !(dependsOnBasis && onlyInOne[index].length)),
      basisNotes: cells.map((_, index) => dependsOnBasis && onlyInOne[index].length
        ? `Only one of these runs includes ${onlyInOne[index].join(' and ')}, so this value is on a different loss basis.` : null) };
  };
  const running = points.map((point) => point && point !== 'unreadable' ? point.running : null);
  const parts = RUNNING_LOSSES.filter(([key]) => points.some((_, index) => watts(index, key) !== null)).map(([key, label]) => {
    const found = row(key, label, 'W', points.map((_, index) => watts(index, key)));
    // The run has a result and leaves this loss out: that is not a failure.
    return { ...found, cells: found.cells.map((item, index) => item.value === null && losses[index] ? { value: null, missing: 'Not calculated' as const } : item) };
  });
  const recorded = points.map((point) => point && point !== 'unreadable' ? point.inputs : null);
  const reference = recorded.find(Boolean);
  const counted = losses.filter((table): table is LossTable => table !== null);
  const leftOut = counted.length ? lossesInNone(counted) : null;
  const otherCooling = recorded.some((inputs) => inputs && reference && !(sameThermalInputs(reference, inputs) && sameThermalInputs(inputs, reference)));
  return {
    rows: [
      row('efficiency', 'Efficiency', '%', running.map((point) => point?.efficiency_pct), true),
      row('winding_T', 'Winding temperature', 'C', running.map((point) => point?.winding_temperature_C)),
      row('magnets_T', 'Magnet temperature', 'C', running.map((point) => point?.magnet_temperature_C)),
      row('torque', 'Shaft torque', 'N·m', running.map((point) => point?.shaft_torque_Nm), true),
      row('shaft', 'Shaft power', 'W', running.map((point) => point?.shaft_power_W), true),
      ...parts,
      row('total', lossSumLabel(counted, 'Total losses'), 'W', running.map((point) => point?.loss_table.total_loss_W), true),
      row('input', 'Input power', 'W', running.map((point) => point?.input_power_W), true),
    ],
    notes: [
      // A loss that only some runs leave out has its own row, with "Not calculated" for them.
      ...(leftOut ? [`Left out of these losses: ${leftOut}.`] : []),
      ...points.flatMap((point, index) => {
        const reason = labels[index] && point && point !== 'unreadable' ? noEfficiencyReason(point) : null;
        return reason ? [`${labels[index]}: ${reason}`] : [];
      }),
      ...(otherCooling ? ['These runs were calculated with different thermal inputs, so part of a difference can come from the cooling and not from the motor.'] : []),
    ],
  };
}
