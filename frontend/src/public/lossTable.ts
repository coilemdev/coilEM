/**
 * Every loss of a run by part, as the backend records it (backend/models/losses.py).
 * Everything in the app that lists losses reads this table; a run saved before
 * the table existed gets one made from its loss breakdown.
 */

import { PHASE_RESISTANCE_UNRECORDED_STATUS_REASON, recordStatus } from './outputStatus';
import type { IronLoss, LossBreakdown, PerformanceOutputStatus, RotorIronLoss } from './performance';

/** The winding record's own status, which its copper loss takes. */
type WindingStatus = { status?: PerformanceOutputStatus | null; status_reason?: string | null };

export type LossPartKey = 'copper_stack' | 'copper_end_turns' | 'winding_ac' | 'stator_iron' | 'rotor_iron' | 'magnets' | 'mechanical';

export type LossPartStatus = PerformanceOutputStatus | 'not_calculated' | 'entered' | 'not_entered';

export interface LossPart {
  key: LossPartKey;
  /** Null when the loss is not known; never a stand-in zero. */
  loss_W?: number | null;
  /** The same loss by cause: dc, skin, proximity, hysteresis, lamination_eddy or eddy. */
  components_W?: Record<string, number>;
  /** The same loss by place: teeth and yoke. */
  locations_W?: Record<string, number>;
  status: LossPartStatus;
  status_reason?: string | null;
  method?: string | null;
}

export interface LossTable {
  kind: 'loss_table';
  schema_version: 1;
  speed_rpm: number;
  winding_temperature_C: number;
  parts: LossPart[];
  total_loss_W: number;
  efficiency_pct?: number | null;
  efficiency_status: PerformanceOutputStatus;
  efficiency_status_reason?: string | null;
}

export interface LossRecords {
  loss_table?: LossTable | null;
  loss_breakdown?: LossBreakdown | null;
  iron_loss?: IronLoss | null;
  rotor_iron_loss?: RotorIronLoss | null;
  winding_resistance?: WindingStatus | null;
}

const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);

/** A split is given whole or not at all. */
function split(values: Record<string, number | null | undefined>): Record<string, number> {
  return Object.values(values).every(finite) ? values as Record<string, number> : {};
}

function part(key: LossPartKey, loss: number | null | undefined, status: PerformanceOutputStatus | null | undefined, reason: string | null | undefined,
  more: Pick<LossPart, 'components_W' | 'locations_W' | 'method'> = {}): LossPart {
  if (!finite(loss)) return { key, loss_W: null, status: 'unavailable', status_reason: reason };
  return { key, loss_W: loss, status: status && status !== 'unavailable' ? status : 'experimental', status_reason: reason, ...more };
}

const notCalculated = (key: LossPartKey, reason: string): LossPart => ({ key, loss_W: null, status: 'not_calculated', status_reason: reason });

/** The table of a run saved without one. No value is recalculated: each is the recorded one. */
export function lossTableFromBreakdown(loss: LossBreakdown, iron?: IronLoss | null, rotor?: RotorIronLoss | null, winding?: WindingStatus | null): LossTable {
  const copper = recordStatus(winding, PHASE_RESISTANCE_UNRECORDED_STATUS_REASON);
  return {
    kind: 'loss_table',
    schema_version: 1,
    speed_rpm: loss.speed_rpm,
    winding_temperature_C: loss.winding_temperature_C,
    parts: [
      part('copper_stack', loss.copper_active_loss_W, copper.status, copper.reason || null, { components_W: split({ dc: loss.copper_active_loss_W }) }),
      part('copper_end_turns', loss.copper_end_winding_loss_W, copper.status, copper.reason || null, { components_W: split({ dc: loss.copper_end_winding_loss_W }) }),
      loss.winding_ac_loss_status == null
        ? notCalculated('winding_ac', 'Skin and proximity loss in the winding were not calculated for this run.')
        : part('winding_ac', loss.winding_ac_loss_W, loss.winding_ac_loss_status, loss.winding_ac_loss_status_reason, {
          method: 'round_wire_uniform_field/v1',
          components_W: split({ skin: loss.winding_skin_loss_W, proximity: loss.winding_proximity_loss_W }),
        }),
      part('stator_iron', loss.iron_loss_W, loss.iron_loss_status, loss.iron_loss_status_reason, {
        method: iron?.model,
        components_W: split({ hysteresis: loss.iron_hysteresis_loss_W, lamination_eddy: loss.iron_eddy_loss_W }),
        locations_W: split({ teeth: iron?.iron_teeth_loss_W, yoke: iron?.iron_yoke_loss_W }),
      }),
      loss.rotor_iron_loss_status == null && !finite(loss.rotor_iron_loss_W)
        ? notCalculated('rotor_iron', 'Rotor iron loss was not requested for this run.')
        : part('rotor_iron', loss.rotor_iron_loss_W, loss.rotor_iron_loss_status, loss.rotor_iron_loss_status_reason, {
          method: rotor?.method,
          components_W: split({ hysteresis: loss.rotor_hysteresis_loss_W, lamination_eddy: loss.rotor_lamination_eddy_loss_W }),
        }),
      loss.magnet_loss_status == null
        ? notCalculated('magnets', 'Eddy-current loss in the magnets was not calculated. It comes with rotor iron loss.')
        : part('magnets', loss.magnet_loss_W, loss.magnet_loss_status, loss.magnet_loss_status_reason, {
          method: 'magnet_vector_potential_harmonic/v1',
        }),
      loss.mechanical_loss_W > 0 || loss.mechanical_loss_status_reason
        ? { key: 'mechanical', loss_W: loss.mechanical_loss_W, status: 'entered', status_reason: loss.mechanical_loss_status_reason ?? 'Mechanical loss stays constant at every speed.' }
        : { key: 'mechanical', loss_W: null, status: 'not_entered', status_reason: 'No mechanical loss is included: it was left blank or entered as 0.' },
    ],
    total_loss_W: loss.total_loss_W,
    efficiency_pct: loss.efficiency_pct,
    efficiency_status: loss.efficiency_status,
    efficiency_status_reason: loss.efficiency_status_reason,
  };
}

/** A run's loss table: its own, or one made from the records it was saved with. Null without a loss analysis. */
export function lossTable(records: LossRecords): LossTable | null {
  if (records.loss_table) return records.loss_table;
  return records.loss_breakdown ? lossTableFromBreakdown(records.loss_breakdown, records.iron_loss, records.rotor_iron_loss, records.winding_resistance) : null;
}

/** The backend's reason for no AC loss when no wire is set (backend/winding_ac_loss.py). Nobody asked for that loss then. */
export const NO_WIRE_REASON = 'Set the wire: AC loss depends on the strand diameter.';

/** The losses that belong to the run and have no number. One that nobody asked for is not missing. */
export function missingLosses(table: LossTable): LossPartKey[] {
  return table.parts.filter((item) => item.status === 'unavailable' && !(item.key === 'winding_ac' && item.status_reason === NO_WIRE_REASON)).map((item) => item.key);
}

/** What the sum of the losses is called: only what is known, as soon as one of the tables misses a loss. */
export function lossSumLabel(tables: LossTable[], whole = 'Total loss'): string {
  return tables.some((table) => missingLosses(table).length > 0) ? 'Known loss subtotal' : whole;
}

export function lossPart(table: LossTable, key: LossPartKey): LossPart | undefined {
  return table.parts.find((item) => item.key === key);
}

/** The watts of a part, or of one of its components; null when the table has no number for it. */
export function lossWatts(table: LossTable, key: LossPartKey, component?: string): number | null {
  const found = lossPart(table, key);
  const value = component ? found?.components_W?.[component] : found?.loss_W;
  return finite(value) ? value : null;
}
