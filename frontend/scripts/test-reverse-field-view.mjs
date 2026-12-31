import assert from 'node:assert/strict';
import { importTypeScriptModule } from './import-typescript-module.mjs';

const { reverseFieldView, sharePercentText } = await importTypeScriptModule(new URL('../src/public/reverseFieldView.ts', import.meta.url));

const record = {
  status: 'experimental', status_reason: 'No verdict.', positions: 48,
  volume_share_above: [{ threshold_kA_per_m: 400, share_pct: 8.16 }, { threshold_kA_per_m: 1000, share_pct: 0.02 }],
  reverse_field_p99_kA_per_m: 462.2, reverse_field_max_kA_per_m: 1481.4, magnet_grade: 'N38SH', magnet_temperature_C: 20, remanence_T: 1.26,
  intrinsic_coercivity_kA_per_m: 1592, intrinsic_coercivity_reason: null, notes: ['Part of a cycle.'],
};
const view = reverseFieldView(record);
assert.deepEqual(view.shares.map((share) => share.value), ['8.2%', '<0.1%']);
assert.equal(view.shares[1].label, `Above ${(1000).toLocaleString()} kA/m`);
assert.deepEqual(view.rows.map((row) => `${row.label}: ${row.value} ${row.unit}`), [
  '99% of the magnet volume stays below: 462 kA/m', `Highest single point: ${(1481).toLocaleString()} kA/m`,
  `N38SH minimum HcJ at 20 °C: ${(1592).toLocaleString()} kA/m`, 'N38SH Br at 20 °C: 1.26 T',
]);
assert.deepEqual(view.notes, ['Part of a cycle.']);
assert.match(view.rows[0].hint, /solved rotor positions\.$/);
assert.match(reverseFieldView({ ...record, equal_magnets_combined: true }).rows[0].hint, /positions and all equal magnets\.$/);

// A small stressed corner never reads as none, and nearly all never reads as all.
assert.deepEqual([0, 0.04, 0.1, 50, 99.96, 100].map(sharePercentText), ['0%', '<0.1%', '0.1%', '50.0%', '>99.9%', '100%']);

const noData = reverseFieldView({ ...record, intrinsic_coercivity_kA_per_m: null, intrinsic_coercivity_reason: 'No cited coercivity data for N30', notes: [] });
assert.equal(noData.rows.length, 3);
assert.deepEqual(noData.notes, ['No cited coercivity data for N30.']);

const unavailable = reverseFieldView({ status: 'unavailable', status_reason: 'The magnets are switched off.' });
assert.deepEqual([unavailable.shares, unavailable.rows, unavailable.notes], [[], [], ['The magnets are switched off.']]);
assert.equal(reverseFieldView(null), null);
console.log('reverse-field view: ok');
