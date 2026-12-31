/**
 * How hard a run pushes its magnets backwards, for the Results card (backend/demag_screening.py).
 *
 * The share of magnet volume above fixed levels comes first. There is no safe or unsafe verdict: loss starts at the
 * knee of the demagnetization curve, for which there is no data. The grade's HcJ stands beside the values as context.
 */

import type { NamedOutputStatus } from './outputStatus';
import { formatSignificant } from './numberFormat';
import type { PerformanceOutputStatus } from './performance';

export interface MagnetReverseField {
  status: PerformanceOutputStatus;
  status_reason: string;
  positions?: number | null;
  equal_magnets_combined?: boolean | null;
  volume_share_above?: Array<{ threshold_kA_per_m: number; share_pct: number }>;
  reverse_field_p99_kA_per_m?: number | null;
  reverse_field_max_kA_per_m?: number | null;
  magnet_grade?: string | null;
  magnet_temperature_C?: number | null;
  remanence_T?: number | null;
  intrinsic_coercivity_kA_per_m?: number | null;
  intrinsic_coercivity_reason?: string | null;
  notes?: string[];
}

export interface ReverseFieldRow { label: string; value: string; unit: string; hint?: string }

export interface ReverseFieldView {
  status: NamedOutputStatus;
  /** Magnet volume above each level, from the lowest level up. Empty when the run has no values. */
  shares: Array<{ label: string; percent: number; value: string }>;
  rows: ReverseFieldRow[];
  notes: string[];
}

/** 0 and 100 only where they are exact, so that a small stressed corner never reads as none. */
export function sharePercentText(percent: number): string {
  if (percent <= 0) return '0%';
  if (percent < 0.1) return '<0.1%';
  if (percent > 99.9 && percent < 100) return '>99.9%';
  return `${percent.toFixed(percent < 100 ? 1 : 0)}%`;
}

const kiloamps = (value: number | null | undefined): string => (value == null || !Number.isFinite(value) ? '—' : Math.round(value).toLocaleString());

export function reverseFieldView(record: MagnetReverseField | null | undefined): ReverseFieldView | null {
  if (!record) return null;
  const status: NamedOutputStatus = { key: 'magnet_reverse_field', label: 'Magnet reverse field', status: record.status, reason: record.status_reason };
  if (record.status === 'unavailable') return { status, shares: [], rows: [], notes: [record.status_reason] };
  const grade = record.magnet_grade ?? 'Magnet';
  const at = record.magnet_temperature_C != null ? ` at ${Number(record.magnet_temperature_C.toFixed(1))} °C` : '';
  const coercivity = record.intrinsic_coercivity_kA_per_m;
  return {
    status,
    shares: (record.volume_share_above ?? []).map((share) => ({
      label: `Above ${kiloamps(share.threshold_kA_per_m)} kA/m`, percent: share.share_pct, value: sharePercentText(share.share_pct),
    })),
    rows: [
      {
        label: '99% of the magnet volume stays below', value: kiloamps(record.reverse_field_p99_kA_per_m), unit: 'kA/m',
        hint: `Every part of the magnets counts at its highest value over the solved rotor positions${record.equal_magnets_combined ? ' and all equal magnets' : ''}.`,
      },
      {
        label: 'Highest single point', value: kiloamps(record.reverse_field_max_kA_per_m), unit: 'kA/m',
        hint: 'It sits at a sharp magnet corner and changes with the mesh. Read the shares first.',
      },
      ...(coercivity != null ? [{
        label: `${grade} minimum HcJ${at}`, value: kiloamps(coercivity), unit: 'kA/m',
        hint: 'From the Arnold Magnetic Technologies grade table. A magnet starts to lose strength before this field, so it is not a limit.',
      }] : []),
      { label: `${grade} Br${at}`, value: formatSignificant(record.remanence_T), unit: 'T', hint: 'The remanence this run was solved with.' },
    ],
    notes: [
      ...(coercivity == null && record.intrinsic_coercivity_reason ? [`${record.intrinsic_coercivity_reason}.`] : []),
      ...(record.notes ?? []),
    ],
  };
}
