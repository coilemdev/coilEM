/** One run at its own temperatures (backend/running_point.py), and how the app shows it beside the run as solved. */

import { formatSignificant } from './numberFormat';
import { lossPart, lossSumLabel, type LossPartKey, type LossTable } from './lossTable';
import type { ThermalEstimate } from './thermal';
import { temperatureIn, unitSymbol, type TemperatureUnit } from './thermalUnits';

export type SettledState = 'settled' | 'overheats' | 'not_converged' | 'outside_maps' | 'unavailable';

export interface PointAtTemperature {
  winding_temperature_C: number; magnet_temperature_C: number;
  torque_Nm: number; shaft_torque_Nm: number; input_power_W: number; shaft_power_W: number;
  efficiency_pct: number | null; loss_table: LossTable;
}

export interface RunningPoint {
  kind: 'running_point'; status: 'experimental' | 'unavailable'; state: SettledState; status_reason: string;
  inputs: Record<string, unknown>; speed_rpm: number; phase_current_rms_A: number;
  /** The run as it was solved. */
  entered: PointAtTemperature;
  running: PointAtTemperature | null;
  thermal: ThermalEstimate | null;
  field_solves: number; magnet_steps_C: Array<[number, number]>; notes: string[];
  /** Set when the two columns' fields come from different meshers. A calculation saved before 0.8.0 has none. */
  mesher_note?: string | null;
}

export interface RunningPointRow {
  key: string; label: string; unit: string; entered: string; running: string;
  /** Running against entered, in percent, or in points for the efficiency. Empty for a temperature. */
  change: string;
  emphasis?: boolean;
}

export const RUNNING_LOSSES: Array<[LossPartKey, string]> = [
  ['copper_stack', 'Copper, stack'], ['copper_end_turns', 'Copper, end turns'], ['winding_ac', 'Winding, AC loss'],
  ['stator_iron', 'Stator iron'], ['rotor_iron', 'Rotor iron'], ['magnets', 'Magnets, eddy current'], ['mechanical', 'Mechanical'],
];

export const LEFT_OUT_NAMES: Record<LossPartKey, string> = {
  copper_stack: 'copper loss in the stack', copper_end_turns: 'copper loss in the end turns', winding_ac: 'AC loss of the winding',
  stator_iron: 'stator iron loss', rotor_iron: 'rotor iron loss', magnets: 'magnet loss', mechanical: 'mechanical loss',
};

const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);
const number = (value: number | null | undefined) => finite(value) ? formatSignificant(value).replace('-', '−') : '—';
/** An estimate's temperature: a tenth of a degree in the table, whole degrees in a sentence. */
const degrees = (celsius: number, unit: TemperatureUnit, digits: number) => temperatureIn(celsius, unit).toFixed(digits).replace('-', '−');
const signed = (value: number, digits: number) => `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.abs(value).toFixed(digits)}`;

function relativeChange(entered: number | null | undefined, running: number | null | undefined): string {
  if (!finite(entered) || !finite(running) || entered === 0) return '';
  const percent = (running / entered - 1) * 100;
  return Math.abs(percent) < 0.05 ? '0%' : `${signed(percent, 1)}%`;
}

/** The two columns' names. A run solved warmer than it runs, or than its surroundings, is not called cold. */
export function runningPointColumns({ entered, running, inputs }: RunningPoint): Array<{ name: string; state: string }> {
  const cold = running
    ? running.winding_temperature_C > entered.winding_temperature_C && running.magnet_temperature_C > entered.magnet_temperature_C
    : finite(inputs.ambient_C) && Math.max(entered.winding_temperature_C, entered.magnet_temperature_C) <= inputs.ambient_C;
  return [{ name: 'As solved', state: cold ? '(cold)' : '' }, { name: 'Running', state: cold ? '(warmed up)' : '' }];
}

/** The two columns, row by row. A loss that neither column has is left out here and named by `leftOutText`. */
export function runningPointRows(point: RunningPoint, unit: TemperatureUnit = 'C'): RunningPointRow[] {
  const { entered, running } = point;
  const row = (key: string, label: string, rowUnit: string, a: number | null | undefined, b: number | null | undefined, emphasis = false): RunningPointRow =>
    ({ key, label, unit: rowUnit, entered: number(a), running: number(b), change: relativeChange(a, b), emphasis });
  const temperature = (key: string, label: string, a: number, b: number | undefined): RunningPointRow =>
    ({ key, label, unit: unitSymbol(unit), entered: degrees(a, unit, 1), running: b === undefined ? '—' : degrees(b, unit, 1), change: '' });
  const losses = RUNNING_LOSSES.flatMap(([key, label]) => {
    const a = lossPart(entered.loss_table, key)?.loss_W; const b = running ? lossPart(running.loss_table, key)?.loss_W : null;
    return finite(a) || finite(b) ? [row(key, label, 'W', a, b)] : [];
  });
  const eta = running?.efficiency_pct;
  return [
    temperature('winding', 'Winding temperature', entered.winding_temperature_C, running?.winding_temperature_C),
    temperature('magnets_T', 'Magnet temperature', entered.magnet_temperature_C, running?.magnet_temperature_C),
    row('torque', 'Shaft torque', 'N·m', entered.shaft_torque_Nm, running?.shaft_torque_Nm),
    row('shaft', 'Shaft power', 'W', entered.shaft_power_W, running?.shaft_power_W),
    ...losses,
    row('total', lossSumLabel([entered.loss_table, ...(running ? [running.loss_table] : [])], 'Total losses'), 'W', entered.loss_table.total_loss_W, running?.loss_table.total_loss_W, true),
    row('input', 'Input power', 'W', entered.input_power_W, running?.input_power_W),
    { key: 'efficiency', label: 'Efficiency', unit: '%', emphasis: true,
      entered: finite(entered.efficiency_pct) ? entered.efficiency_pct.toFixed(1) : '—', running: finite(eta) ? eta.toFixed(1) : '—',
      change: finite(entered.efficiency_pct) && finite(eta) ? `${signed(eta - entered.efficiency_pct, 1)} points` : '' },
  ];
}

/** The losses none of the tables counts, in words, or null when each loss is in one of them. */
export function lossesInNone(tables: LossTable[]): string | null {
  const missing = RUNNING_LOSSES.filter(([key]) => tables.every((table) => !finite(lossPart(table, key)?.loss_W)))
    // A blank mechanical loss is the user's own zero.
    .filter(([key]) => key !== 'mechanical').map(([key]) => LEFT_OUT_NAMES[key]);
  if (!missing.length) return null;
  const last = missing.pop();
  return `${missing.length ? `${missing.join(', ')} and ` : ''}${last}`;
}

/** The losses neither column counts, or null when every loss is in. */
export function leftOutText(point: RunningPoint): string | null {
  const names = lossesInNone([point.entered.loss_table, ...(point.running ? [point.running.loss_table] : [])]);
  return names && `Left out of both columns: ${names}.`;
}

/** Why there is no efficiency at running temperature: the reason recorded with its losses, or what stopped the calculation. Null when there is one. */
export function noEfficiencyReason({ running, status_reason }: RunningPoint): string | null {
  return finite(running?.efficiency_pct) ? null : running?.loss_table.efficiency_status_reason || status_reason;
}

/** One line that says what came out. */
export function runningPointHeadline(point: RunningPoint, unit: TemperatureUnit = 'C'): string {
  const { running } = point;
  if (point.state === 'settled' && running && finite(running.efficiency_pct)) {
    return `${running.efficiency_pct.toFixed(1)}% with the winding at ${degrees(running.winding_temperature_C, unit, 0)} ${unitSymbol(unit)} `
      + `and the magnets at ${degrees(running.magnet_temperature_C, unit, 0)} ${unitSymbol(unit)}.`;
  }
  if (point.state === 'overheats') return 'The motor gets too hot to run here for long.';
  return point.state === 'not_converged' ? 'The temperatures did not settle.' : 'No efficiency at running temperature.';
}
