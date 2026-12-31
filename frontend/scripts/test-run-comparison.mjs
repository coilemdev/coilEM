import assert from 'node:assert/strict';
import { importTypeScriptModule } from './import-typescript-module.mjs';
import { parseCsv } from './csv-test-helpers.mjs';

const { normalizeComparisonResult, previousCompletedRun, compareRunTiming, compareRunLosses } = await importTypeScriptModule(new URL('../src/public/runComparison.ts', import.meta.url));
const { inputChanges } = await importTypeScriptModule(new URL('../src/public/runInputChanges.ts', import.meta.url));
const { NO_WIRE_REASON } = await importTypeScriptModule(new URL('../src/public/lossTable.ts', import.meta.url));
const emptyTorque = { electrical_angle_deg: [], torque_Nm: [] };
const emptyEmf = { electrical_angle_deg: [], phase_a_V: [], phase_b_V: [], phase_c_V: [] };

{
const { comparisonEnvelope, validEnvelopeCurve, envelopePoint } = await importTypeScriptModule(new URL('../src/public/envelopeComparison.ts', import.meta.url));
const { comparisonFieldAngles, comparisonFieldTarget } = await importTypeScriptModule(new URL('../src/public/fieldComparison.ts', import.meta.url));
const { comparisonPercentDelta, comparisonSignificantDelta } = await importTypeScriptModule(new URL('../src/public/comparisonNumbers.ts', import.meta.url));
const curve = { limit: 'peak', speed_rpm: [0, 1000, 3000], torque_Nm: [10, 10, 5], power_W: [0, 1000, 1500], i_d_A: [0, 0, -10], i_q_A: [20, 20, 10], region: ['mtpa', 'mtpa', 'field_weakening'] };
assert.equal(validEnvelopeCurve(curve), true);
assert.equal(envelopePoint(curve, 2000).torque, 7.5);
assert.equal(envelopePoint(curve, 2000).power, 1250);
assert.equal(envelopePoint(curve, -1), null);
assert.equal(envelopePoint(curve, 3001), null);
for (const override of [{ speed_rpm: [0, 1000, 1000] }, { speed_rpm: [0, 3000, 1000] }, { speed_rpm: [0] }, { torque_Nm: [10, NaN, 5] }, { i_q_A: [] }]) {
  assert.equal(validEnvelopeCurve({ ...curve, ...override }), false);
  assert.equal(envelopePoint({ ...curve, ...override }, 1000), null);
}
const envelope = { curves: [curve], status: 'experimental', status_reason: 'Stored envelope coverage.' };
const mapRun = { summary: {}, torque_speed_analysis: { status: 'complete', envelope, settings: { preset: 'preview', control: 'mtpa' } } };
assert.deepEqual(comparisonEnvelope(mapRun).curves, [curve]);
assert.deepEqual(comparisonEnvelope(mapRun).status, { status: 'experimental', reason: 'Stored envelope coverage.' });
assert.equal(comparisonEnvelope({ summary: {} }).missing, 'Not recorded');
assert.equal(comparisonEnvelope({ summary: {}, torque_speed_analysis: { status: 'partial', envelope: null, status_reason: 'Recorded failed points.' } }).reason, 'Recorded failed points.');
assert.equal(comparisonEnvelope({ ...mapRun, torque_speed_analysis: { ...mapRun.torque_speed_analysis, status: 'partial' } }).envelope, null, 'an incomplete map cannot expose a completed envelope');
assert.equal(comparisonEnvelope({ ...mapRun, torque_speed_analysis: { envelope: { ...envelope, status: 'unavailable' } } }).curves.length, 0);
assert.equal(comparisonEnvelope({ ...mapRun, torque_speed_analysis: { envelope: { ...envelope, status: undefined, status_reason: undefined } } }).status.status, 'experimental');
assert.equal(comparisonSignificantDelta(0.1, 0.15), '+0.050');
assert.equal(comparisonSignificantDelta(1000, 900), '−100');
assert.equal(comparisonSignificantDelta(90, 85, '%'), '-5.0');
assert.equal(comparisonSignificantDelta(null, 1), '—');
assert.equal(comparisonPercentDelta(0, 1), '—');
assert.equal(comparisonPercentDelta(0, 0), '0.0%');
assert.equal(comparisonPercentDelta(-10, -5), '+50.0%');
assert.equal(comparisonPercentDelta(0.0146, -6.8, 0.2), '—', 'a near-zero baseline gives no percentage');
assert.equal(comparisonPercentDelta(0.0146, 0.0146, 0.2), '0.0%');
assert.equal(comparisonPercentDelta(0.5, 1, 0.2), '+100.0%');
const fields = { frames: [{ angle_deg: 0, artifact_id: 'frame0' }, { angle_deg: 30, artifact_id: 'frame30' }], snapshot_available: true, snapshot_angle_deg: 15, playback_removed: false };
assert.deepEqual(comparisonFieldAngles([fields, { ...fields, frames: [{ angle_deg: 30.00001, artifact_id: 'other' }] }]), [0, 15, 30]);
assert.equal(comparisonFieldTarget(fields, 30).artifactId, 'frame30');
assert.equal(comparisonFieldTarget(fields, 15).id, 'snapshot');
assert.equal(comparisonFieldTarget(fields, 14), null, 'no nearest-frame substitution');
assert.equal(comparisonFieldTarget(fields, 360), null, 'do not wrap periods');
assert.equal(comparisonFieldTarget({ ...fields, snapshot_angle_deg: null }, 15), null, 'unknown snapshot angle cannot match an angle');
assert.equal(comparisonFieldTarget({ ...fields, snapshot_angle_deg: null }, 'snapshot').angle, null);
assert.equal(comparisonFieldTarget({ ...fields, frames: [], playback_removed: true }, 'snapshot').id, 'snapshot');
assert.equal(comparisonFieldTarget(null, 0), null);
assert.equal(curve.torque_Nm[2], 5, 'saved data is not changed');
console.log('Envelope and field comparisons preserve recorded data, limit interpolation and match exact saved positions.');
}

const { compareRunDq } = await importTypeScriptModule(new URL('../src/public/dqComparison.ts', import.meta.url));
const dqRecord = { transform: 'amplitude_invariant_park', current_angle_convention: 'q_axis_gamma_flux_weakening_positive',
  d_axis_source: 'no_load_flux_linkage', i_d_A: -10, i_q_A: 20, current_angle_deg: 26.565,
  lambda_d_Wb: 0.01, lambda_q_Wb: 0.004, lambda_pm_Wb: 0.011,
  apparent_L_d_H: 0.0001, apparent_L_q_H: 0.0002, torque_dq_Nm: 1.44,
  status: 'qualified', status_reason: 'Stored flux qualification.',
  inductance_status: 'experimental', inductance_status_reason: 'Stored inductance uncertainty.' };
const dqRun = (record) => ({ summary: { dq_flux_linkage: record } });
const dqRow = (comparison, key) => comparison.rows.find(row => row.key === key);
const dqComparison = compareRunDq([dqRun(dqRecord), dqRun({ ...dqRecord, i_d_A: -15, apparent_L_d_H: 0.00015 })]);
assert.deepEqual(dqRow(dqComparison, 'apparent_L_d_H').cells.map(cell => cell.value), [0.1, 0.15], 'H → mH');
assert.deepEqual(dqRow(dqComparison, 'lambda_d_Wb').cells.map(cell => cell.value), [10, 10], 'Wb → mWb');
assert.deepEqual(dqRow(dqComparison, 'i_d_A').cells.map(cell => cell.value), [-10, -15], 'currents keep their signs and peak units');
assert.deepEqual(dqRow(dqComparison, 'apparent_L_d_H').cells[0].status, { status: 'experimental', reason: 'Stored inductance uncertainty.' });
assert.deepEqual(dqRow(dqComparison, 'lambda_d_Wb').cells[0].status, { status: 'qualified', reason: 'Stored flux qualification.' });
assert.equal(dqRow(dqComparison, 'i_d_A').cells[0].status, undefined, 'flux status is not a current qualification');
assert.equal(dqRow(dqComparison, 'apparent_L_d_H').comparable[1], true);
// QA 0.5.8 UI-2: a 0° run records γ −0.0198° and id 0.0146 A; no five-digit percentages from those.
const allQ = { ...dqRecord, i_d_A: 0.0146, i_q_A: 20, current_angle_deg: -0.0198 };
const nearZero = compareRunDq([dqRun(allQ), dqRun(dqRecord)]);
assert.equal(dqRow(nearZero, 'current_angle_deg').percentFloor, 0.5);
assert.ok(Math.abs(dqRow(nearZero, 'i_d_A').percentFloor - 0.01 * Math.hypot(0.0146, 20)) < 1e-12);
assert.ok(Math.abs(dqRow(nearZero, 'lambda_q_Wb').percentFloor - 0.01 * Math.hypot(10, 4)) < 1e-9, 'flux floors are in mWb');
assert.equal(dqRow(nearZero, 'i_q_A').percentFloor < 20, true, 'the dominant component keeps its percentage');
assert.equal(dqRow(nearZero, 'apparent_L_d_H').percentFloor, 0);
assert.equal(dqRow(compareRunDq([dqRun(null), dqRun(dqRecord)]), 'i_d_A').percentFloor, 0);

const differentReference = { ...dqRecord, d_axis_source: 'applied_current_angle', apparent_L_d_H: null, lambda_pm_Wb: null };
const unavailableDq = { ...dqRecord, status: 'unavailable', status_reason: 'Stored failure.', inductance_status: 'unavailable' };
const openDq = { ...dqRecord, i_d_A: 0, i_q_A: 0, current_angle_deg: null, apparent_L_d_H: null, apparent_L_q_H: null, torque_dq_Nm: 0, lambda_q_Wb: 0 };
const sixDq = compareRunDq([dqRun(dqRecord), dqRun(differentReference), dqRun(null), dqRun(unavailableDq), dqRun(openDq), dqRun({ ...dqRecord, lambda_d_Wb: 0 })]);
assert.deepEqual(sixDq.references.slice(0, 3), ['No-load flux linkage', 'Applied current angle', 'Not recorded']);
assert.deepEqual(dqRow(sixDq, 'lambda_d_Wb').comparable, [true, false, false, false, true, true], 'comparability is pairwise with the pinned baseline');
assert.equal(dqRow(sixDq, 'torque_dq_Nm').comparable[1], true, 'torque is frame independent under the same transform and sign convention');
assert.equal(dqRow(sixDq, 'lambda_d_Wb').cells[3].value, null, 'an unavailable status overrides any stored number');
assert.equal(dqRow(sixDq, 'torque_dq_Nm').cells[3].value, null, 'torque derived from unavailable flux linkage is also unavailable');
assert.equal(dqRow(sixDq, 'lambda_d_Wb').cells[3].status.reason, 'Stored failure.');
assert.equal(dqRow(sixDq, 'apparent_L_d_H').cells[4].missing, 'Not applicable', 'open-circuit Ld is not a zero inductance');
assert.equal(dqRow(sixDq, 'torque_dq_Nm').cells[4].missing, 'Not applicable');
assert.equal(dqRow(sixDq, 'i_d_A').cells[4].value, 0, 'zero applied current is valid');
assert.equal(dqRow(sixDq, 'lambda_q_Wb').cells[4].value, 0, 'zero flux linkage is valid');
assert.equal(dqRow(sixDq, 'lambda_d_Wb').cells[5].value, 0);
assert.equal(dqRow(sixDq, 'lambda_d_Wb').cells[2].missing, 'Not recorded');
assert.match(sixDq.notes[1], /references differ/);
assert.equal(sixDq.notes[5], null);
assert.equal(compareRunDq([dqRun(null), { summary: {} }]).recorded, false);
assert.equal(compareRunDq([]).recorded, false);
const missingBaseline = compareRunDq([dqRun(null), dqRun(dqRecord)]);
assert.equal(dqRow(missingBaseline, 'i_q_A').comparable[1], false);
assert.match(missingBaseline.notes[1], /recorded baseline/);
const repinnedDq = compareRunDq([dqRun(differentReference), dqRun(dqRecord), dqRun({ ...differentReference, i_d_A: -20 })]);
assert.deepEqual(dqRow(repinnedDq, 'i_d_A').comparable, [true, false, true]);
for (const override of [{ transform: 'other' }, { current_angle_convention: 'other' }, { transform: undefined }]) {
  const result = compareRunDq([dqRun(dqRecord), dqRun({ ...dqRecord, ...override })]);
  assert.equal(dqRow(result, 'torque_dq_Nm').comparable[1], false);
  assert.match(result.notes[1], /convention/);
}
for (const override of [{ d_axis_source: undefined }, { d_axis_source: 'future_reference' }]) {
  assert.equal(dqRow(compareRunDq([dqRun(dqRecord), dqRun({ ...dqRecord, ...override })]), 'lambda_d_Wb').comparable[1], false);
}
for (const value of [null, undefined, NaN, Infinity, -0.1, 0]) {
  assert.equal(dqRow(compareRunDq([dqRun({ ...dqRecord, apparent_L_d_H: value })]), 'apparent_L_d_H').cells[0].value, null);
}
const legacyDq = { ...dqRecord, status: undefined, status_reason: undefined, inductance_status: undefined, inductance_status_reason: undefined };
const legacyComparison = compareRunDq([dqRun(legacyDq)]);
assert.equal(dqRow(legacyComparison, 'lambda_d_Wb').cells[0].status.status, 'experimental', 'historical results are not requalified by current policy');
assert.equal(dqRow(legacyComparison, 'apparent_L_d_H').cells[0].status.status, 'experimental');
assert.equal(dqRecord.i_d_A, -10, 'comparison does not mutate saved records');
console.log('D/q comparison preserves recorded units, signs and statuses and gates deltas by the pinned reference.');

// The old comparison route emits {} for analyses with no CSV rows. Opening
// Previous runs must not hand undefined angle arrays to the comparison view.
for (const missing of [undefined, null, {}]) {
  const source = { summary: {}, solve_metadata: {}, torque_waveform: missing, back_emf_waveform: missing };
  const normalized = normalizeComparisonResult(source);
  assert.deepEqual(normalized.torque_waveform, emptyTorque);
  assert.deepEqual(normalized.back_emf_waveform, emptyEmf);
  assert.equal(normalized.cogging_torque_waveform, null);
  assert.equal(source.torque_waveform, missing, 'normalization must not change stored input');
}
const torqueOnly = { summary: {}, solve_metadata: {}, torque_waveform: { electrical_angle_deg: [0, 30], torque_Nm: [4.2, 4.3] }, back_emf_waveform: {} };
assert.deepEqual(normalizeComparisonResult(torqueOnly).torque_waveform, torqueOnly.torque_waveform);
assert.deepEqual(normalizeComparisonResult(torqueOnly).back_emf_waveform, emptyEmf);
assert.deepEqual(normalizeComparisonResult({ ...torqueOnly, torque_waveform: emptyTorque, back_emf_waveform: emptyEmf }).torque_waveform, emptyTorque);
console.log('Saved-run comparison preserves samples and handles unrequested/legacy waveforms.');

const cogging = { electrical_angle_deg: [0, 10, 20, 30], torque_Nm: [0, 0.002, -0.002, 0] };
assert.deepEqual(normalizeComparisonResult({ ...torqueOnly, cogging_torque_waveform: cogging }).cogging_torque_waveform, cogging);
for (const malformed of [null, {}, { electrical_angle_deg: [0, 30], torque_Nm: [1] },
  { electrical_angle_deg: [0, 30], torque_Nm: [0, NaN] }, { electrical_angle_deg: [0, Infinity], torque_Nm: [0, 1] }]) {
  assert.equal(normalizeComparisonResult({ ...torqueOnly, cogging_torque_waveform: malformed }).cogging_torque_waveform, null);
}

const timed = (elapsed, stages, counts) => ({ ...torqueOnly, solve_metadata: {
  mesh_element_count: 1000, rotor_positions: 48,
  time_breakdown: { schema_version: 'coilem.solve_time_breakdown.v1', elapsed_s: elapsed,
    elapsed_steps: ['meshing', 'field_solve', 'packaging'].map((key, index) => ({ key, seconds: stages[index] })),
    steps: [{ key: 'meshing', work_s: 99999, parts: [{ total_s: 99999 }] }], counts },
} });
const timedA = timed(60, [30, 20, 10], { meshes_built: 42, meshes_rotated: 0, solves: 144, field_frames: 72 });
const timedB = timed(90, [45, 30, 15], { meshes_built: 48, meshes_rotated: 8, solves: 192, field_frames: 96 });
const timing = compareRunTiming(timedA, timedB);
assert.equal(timing.recordedBefore, true);
assert.deepEqual(timing.rows.filter(row => row.group === 'Elapsed time').map(row => [row.before, row.after]), [[60, 90], [30, 45], [20, 30], [10, 15]]);
assert.deepEqual(timing.rows.find(row => row.key === 'meshes_rotated'), { key: 'meshes_rotated', label: 'Meshes rotated', group: 'Work performed', unit: '', before: 0, after: 8 });
assert.equal(timing.rows.find(row => row.key === 'solves').after, 192);
const completedRotor = { status: 'experimental', method: 'rotor_material_harmonic/v1', samples_per_mechanical_turn: 384 };
const rotorOn = { ...timedB, summary: { ...timedB.summary, rotor_iron_loss: completedRotor } };
const rotorOff = normalizeComparisonResult(timedA, { config: { solve_options: {} } });
const incomplete = { ...timedA, summary: { ...timedA.summary, rotor_iron_loss: { ...completedRotor, status: 'unavailable' } } };
const history = (before, after) => compareRunTiming(before, after).rows.find(row => row.key === 'rotor_history_positions');
assert.equal(timing.rows.find(row => row.key === 'rotor_positions').label, 'Loaded sweep positions');
assert.deepEqual([history(rotorOff, rotorOn).before, history(rotorOff, rotorOn).after], [0, 385]);
const repeating = { ...timedB, summary: { ...timedB.summary, rotor_iron_loss: { ...completedRotor, repeats_per_turn: 6 } } };
assert.equal(history(rotorOff, repeating).after, 65);
assert.equal(history(incomplete, rotorOn).before, null);
assert.equal(history(torqueOnly, rotorOn).before, null);
assert.equal(history(normalizeComparisonResult(timedA, { config: { solve_options: { rotor_iron_loss: true } } }), rotorOn).before, null);
const missingTime = compareRunTiming(torqueOnly, timedB);
assert.equal(missingTime.recordedBefore, false);
assert.equal(missingTime.rows.find(row => row.key === 'meshing').before, null);
assert.equal(missingTime.rows.find(row => row.key === 'meshes_built').before, null);
const invalid = structuredClone(timedA);
invalid.solve_metadata.time_breakdown.elapsed_steps[0].seconds = -1;
invalid.solve_metadata.time_breakdown.counts.solves = NaN;
assert.equal(compareRunTiming(invalid, timedB).rows.find(row => row.key === 'meshing').before, null);
assert.equal(compareRunTiming(invalid, timedB).rows.find(row => row.key === 'solves').before, null);
assert.equal(compareRunTiming(torqueOnly, torqueOnly).rows.length, 0);
assert.equal(compareRunTiming({ ...timedA, solve_metadata: { time_breakdown: { schema_version: 'unknown' } } }, torqueOnly).recordedBefore, false);
console.log('Cogging samples remain unmodified; timing comparisons use elapsed partitions, preserve zero counts and leave missing/invalid data unrecorded.');

const fullLoss = { efficiency_pct: 90, efficiency_status: 'experimental', efficiency_status_reason: 'Recorded efficiency scope.',
  input_power_W: 1000, shaft_power_W: 900, shaft_torque_Nm: 2.86,
  copper_loss_W: 50, copper_active_loss_W: 30, copper_end_winding_loss_W: 20,
  iron_loss_W: 40, iron_hysteresis_loss_W: 40, iron_eddy_loss_W: 0, iron_loss_status: 'experimental', iron_loss_status_reason: 'Recorded iron scope.',
  mechanical_loss_W: 10, total_loss_W: 100 };
const withLoss = loss => ({ ...torqueOnly, summary: { loss_breakdown: loss,
  winding_resistance: { status: 'qualified', status_reason: 'Recorded resistance scope.' } } });
const lossA = withLoss(fullLoss), lossB = withLoss({ ...fullLoss, efficiency_pct: 92, copper_loss_W: 40, total_loss_W: 80 });
const lossesOriginal = JSON.stringify([lossA, lossB]);
const lossRows = compareRunLosses(lossA, lossB);
assert.equal(lossRows.find(row => row.key === 'efficiency').after.value, 92);
assert.equal(lossRows.find(row => row.key === 'efficiency').before.reason, 'Recorded efficiency scope.');
assert.equal(lossRows.find(row => row.key === 'copper').before.status, 'qualified');
assert.equal(lossRows.find(row => row.key === 'eddy').before.value, 0);
assert.equal(lossRows.find(row => row.key === 'total').after.value, 80, 'compare reads stored totals without summing component fields');
assert.equal(lossRows.some(row => row.key === 'subtotal'), false);
assert.equal(JSON.stringify([lossA, lossB]), lossesOriginal);
// #333: rotor iron loss in one run only puts the totals, shaft output and efficiency on different bases.
const withRotor = withLoss({ ...fullLoss, rotor_iron_loss_W: 20, rotor_hysteresis_loss_W: 5, rotor_lamination_eddy_loss_W: 15,
  rotor_iron_loss_status: 'experimental', total_loss_W: 120, shaft_power_W: 880, efficiency_pct: 88 });
const scopeRows = compareRunLosses(lossA, withRotor);
for (const key of ['efficiency', 'shaft', 'shaft_torque', 'total']) {
  const row = scopeRows.find(item => item.key === key);
  assert.equal(row.comparable, false, `${key} has no delta across loss bases`);
  assert.match(row.basisNote, /Only one of these runs includes rotor iron loss/);
}
for (const key of ['copper', 'iron', 'input']) assert.equal(scopeRows.find(item => item.key === key).comparable, true, `${key} is unaffected by rotor loss`);
assert.equal(compareRunLosses(withRotor, withRotor).find(row => row.key === 'total').comparable, true, 'same basis keeps its delta');
// The parts of the loss table: a loss only one run has calculated is a row, says so for the other run, and blocks the totals' delta.
{
  const part = (key, loss_W, status, status_reason) => ({ key, loss_W, status, status_reason });
  const tableOf = (magnets) => ({ kind: 'loss_table', schema_version: 1, speed_rpm: 3000, winding_temperature_C: 20, total_loss_W: 100, efficiency_status: 'experimental',
    parts: [part('copper_stack', 30, 'qualified'), part('copper_end_turns', 20, 'qualified'), part('winding_ac', null, 'not_calculated', 'Not in this version.'),
      part('stator_iron', 40, 'experimental'), part('rotor_iron', null, 'not_calculated', 'Not requested.'), magnets, part('mechanical', 10, 'entered')] });
  const withMagnets = { ...lossA, summary: { ...lossA.summary, loss_table: tableOf(part('magnets', 7, 'experimental', 'Estimate.')) } };
  const rows = compareRunLosses(lossA, withMagnets);
  const magnets = rows.find(row => row.key === 'magnets');
  assert.deepEqual([magnets.before.value, magnets.before.missing, magnets.after.value, magnets.comparable], [null, 'Not calculated', 7, false]);
  assert.match(rows.find(row => row.key === 'total').basisNote, /Only one of these runs includes magnet loss/);
  assert.equal(rows.some(row => row.key === 'winding_ac'), false, 'a loss neither run has calculated has no row');
  const failed = { ...lossA, summary: { ...lossA.summary, loss_table: tableOf(part('magnets', null, 'unavailable', 'V-shape magnets.')) } };
  assert.equal(compareRunLosses(lossA, failed).find(row => row.key === 'magnets').after.missing, 'Unavailable');
  assert.deepEqual(compareRunLosses(lossA, lossB).map(row => row.key).filter(key => ['magnets', 'winding_ac'].includes(key)), []);
}
const unavailableRotor = withLoss({ ...fullLoss, rotor_iron_loss_W: null, rotor_iron_loss_status: 'unavailable' });
assert.equal(compareRunLosses(lossA, unavailableRotor).find(row => row.key === 'shaft').basisNote, undefined, 'an unavailable term is the partial rule, not this one');
assert.equal(compareRunLosses(torqueOnly, torqueOnly), null);
// A run solved with the rotor option off says Off for its rotor rows, as What changed? does (#348):
// "Not recorded" is for a run that has no loss record at all.
{
  const rotorRows = compareRunLosses(lossA, withRotor).filter(row => row.key.startsWith('rotor_'));
  assert.equal(rotorRows.length, 3);
  for (const row of rotorRows) {
    assert.equal(row.before.missing, 'Off', `${row.key} of the run without rotor loss`);
    assert.equal(row.after.missing, undefined);
  }
  assert.equal(compareRunLosses(torqueOnly, withRotor).find(row => row.key === 'rotor_iron').before.missing, 'Not recorded');
  assert.equal(compareRunLosses(unavailableRotor, withRotor).find(row => row.key === 'rotor_iron').before.missing, 'Unavailable');
}
assert.equal(compareRunLosses(torqueOnly, lossB).find(row => row.key === 'efficiency').before.missing, 'Not recorded');
const partialLoss = { ...fullLoss, iron_loss_W: null, iron_hysteresis_loss_W: null, iron_eddy_loss_W: null,
  iron_loss_status: 'unavailable', iron_loss_status_reason: 'Requires a full electrical cycle.',
  efficiency_pct: null, efficiency_status: 'unavailable', total_loss_W: 60, shaft_power_W: 940 };
const partialRows = compareRunLosses(withLoss(partialLoss), lossB);
assert.equal(partialRows.find(row => row.key === 'total').before.value, null);
assert.equal(partialRows.find(row => row.key === 'subtotal').before.value, 60);
assert.equal(partialRows.find(row => row.key === 'subtotal').after.missing, 'Not applicable');
assert.equal(partialRows.find(row => row.key === 'efficiency').before.missing, 'Unavailable');
assert.equal(partialRows.find(row => row.key === 'shaft').before.partial, true);
assert.equal(partialRows.find(row => row.key === 'shaft').comparable, false, 'partial and complete shaft outputs have different bases');
const bothPartial = compareRunLosses(withLoss(partialLoss), withLoss({ ...partialLoss, total_loss_W: 70 }));
assert.equal(bothPartial.some(row => row.key === 'total'), false);
assert.equal(bothPartial.find(row => row.key === 'subtotal').comparable, true);
// An entered wire without its AC loss: a subtotal, while the shaft output is whole. Without a wire nothing changes.
for (const [wire_source, missing, reason] of [['specified', 'Unavailable', 'Strands too thick.'], ['derived', undefined, NO_WIRE_REASON]]) {
  const run = withLoss({ ...fullLoss, winding_ac_loss_W: null, winding_ac_loss_status: 'unavailable', winding_ac_loss_status_reason: reason });
  const rows = compareRunLosses({ ...run, summary: { ...run.summary, loss_table: null, winding_resistance: { ...run.summary.winding_resistance, wire_source } } }, lossB);
  assert.equal(rows.find(row => row.key === 'total').before.missing, missing, wire_source);
  assert.equal(rows.find(row => row.key === 'subtotal')?.before.value ?? null, missing ? fullLoss.total_loss_W : null, wire_source);
  assert.equal(rows.find(row => row.key === 'shaft').before.partial, false, wire_source);
}
// Magnets without a number: a subtotal too, and the shaft output is not whole, because their loss brakes the rotor.
{
  const run = withLoss({ ...fullLoss, magnet_loss_W: null, magnet_loss_status: 'unavailable', magnet_loss_status_reason: 'The field could not be read.' });
  const rows = compareRunLosses({ ...run, summary: { ...run.summary, loss_table: null } }, lossB);
  const before = key => rows.find(row => row.key === key).before;
  assert.deepEqual([before('total').missing, before('subtotal').value, before('shaft').partial], ['Unavailable', fullLoss.total_loss_W, true]);
  assert.equal(rows.find(row => row.key === 'shaft').comparable, false);
}
assert.equal(compareRunLosses(withLoss({ ...fullLoss, copper_end_winding_loss_W: NaN }), lossB).find(row => row.key === 'copper_end').before.value, null);
console.log('Loss comparisons preserve archived statuses and zeros, distinguish full totals from known subtotals, and suppress mixed-basis shaft deltas.');

const left = { config: { topology: 'SPM', rotor: { magnet_thickness_mm: 4 }, winding: { turns_per_coil: 20 },
  materials: { magnet_grade: 'N42' }, solve_params: { current_amplitude_A: 20, current_amplitude_convention: 'rms', mesh_density: 'normal' },
  solve_options: { cogging_torque: false } }, run_setup: { id: 'setup-1', name: 'Report', version: 1 } };
const right = structuredClone(left);
right.config.rotor.magnet_thickness_mm = 4.5;
right.config.winding.turns_per_coil = 24;
right.config.materials.magnet_grade = 'N52';
right.config.solve_params.current_amplitude_A = 30;
right.config.solve_params.mesh_density = 'fine';
right.config.solve_options.cogging_torque = true;
right.run_setup.version = 2;
const original = JSON.stringify([left, right]);
const changes = inputChanges(left, right);
assert.equal(changes.length, 7);
assert.deepEqual(new Set(changes.map(row => row.group)), new Set(['Geometry', 'Materials', 'Analyses', 'Operating point', 'Accuracy and solver', 'Winding', 'Saved setup']));
assert.deepEqual(changes.find(row => row.path === 'config.rotor.magnet_thickness_mm'), {
  path: 'config.rotor.magnet_thickness_mm', group: 'Geometry', label: 'Magnet thickness', before: '4 mm', after: '4.5 mm', missing: false,
});
assert.equal(changes.find(row => row.path === 'config.solve_params.current_amplitude_A').before, '20 A rms');
assert.equal(changes.find(row => row.path === 'config.solve_options.cogging_torque').before, 'Off');
assert.equal(JSON.stringify([left, right]), original, 'diffs must not rewrite saved input snapshots');
assert.deepEqual(inputChanges(left, structuredClone(left)), []);
assert.deepEqual(inputChanges({ config: { rotor: { a: 1, b: 2 } } }, { config: { rotor: { b: 2, a: 1 } } }), []);
const legacy = inputChanges({ config: { solve_params: { winding_temperature_C: null } } }, { config: { solve_params: { winding_temperature_C: 20, magnet_temperature_C: 20 } } });
assert.equal(legacy.find(row => row.path.endsWith('winding_temperature_C')).before, 'Not set');
assert.equal(legacy.find(row => row.path.endsWith('winding_temperature_C')).missing, false);
assert.equal(legacy.find(row => row.path.endsWith('magnet_temperature_C')).before, 'Not recorded');
assert.equal(legacy.find(row => row.path.endsWith('magnet_temperature_C')).missing, true);
// A run without a config snapshot is reported by the table notice, not leaf by leaf.
assert.deepEqual(inputChanges(null, { config: { winding: { coil_map: [] } } }), []);
assert.deepEqual(inputChanges({ config: null, solver: 'magneto2d' }, { config: left.config, solver: 'magneto2d' }), []);
assert.equal(inputChanges({ config: { winding: { coil_map: [0, 1] } } }, { config: { winding: { coil_map: [1, 0] } } }).length, 2);
// Entries both runs recorded, but only one has, read 'Not set' and are not counted as missing.
const grown = inputChanges({ config: { winding: { coil_map: [0, 1] } } }, { config: { winding: { coil_map: [0, 1, 2, 3] } } });
assert.deepEqual(grown.map(row => [row.path, row.before, row.after, row.missing]),
  [['config.winding.coil_map.3', 'Not set', '2', false], ['config.winding.coil_map.4', 'Not set', '3', false]]);
for (const steels of [undefined, {}]) {
  const added = inputChanges({ config: { materials: { stator_steel: 'M19', ...(steels ? { custom_steels: steels } : {}) } } },
    { config: { materials: { stator_steel: 'Mine', custom_steels: { Mine: { density_kg_m3: 7650 } } } } });
  assert.equal(added.find(row => row.path === 'config.materials.custom_steels.Mine.density_kg_m3').before, 'Not set');
  assert.equal(added.filter(row => row.missing).length, 0);
}
// An unset section is compared field by field, never printed as one JSON cell.
const envelope = inputChanges({ config: { torque_speed_analysis: null } }, { config: { torque_speed_analysis: { preset: 'preview', speeds_rpm: [1000, 2000] } } });
assert.deepEqual(envelope.map(row => [row.path, row.before, row.after, row.missing]), [
  ['config.torque_speed_analysis.preset', 'Not set', 'preview', false],
  ['config.torque_speed_analysis.speeds_rpm.1', 'Not set', '1000', false],
  ['config.torque_speed_analysis.speeds_rpm.2', 'Not set', '2000', false]]);
assert.deepEqual(inputChanges(null, null), []);
// Saved configs leave out the full motor and an inner rotor, so a run without them solved those.
const sectorRun = inputChanges({ config: { solve_params: { mesh_build: 'precise' } } }, { config: { solve_params: { mesh_build: 'precise', symmetry: 'auto' } } });
assert.deepEqual(sectorRun, [{ path: 'config.solve_params.symmetry', group: 'Accuracy and solver', label: 'Solved region',
  before: 'Full motor', after: 'One sector', missing: false }]);
assert.deepEqual(inputChanges({ config: { solve_params: {} } }, { config: { solve_params: { symmetry: 'full' } } }), []);
const mesherRun = inputChanges({ config: { solve_params: {} } }, { config: { solve_params: { mesher: 'magnetomesh' } } });
assert.deepEqual(mesherRun, [{ path: 'config.solve_params.mesher', group: 'Accuracy and solver', label: 'Mesher',
  before: 'Gmsh', after: 'MagnetoMesh', missing: false }]);
assert.deepEqual(inputChanges({ config: { solve_params: {} } }, { config: { solve_params: { mesher: 'gmsh' } } }), []);
// A saved Triangle run keeps the name of its mesher beside a new run, although coilEM no longer includes it.
assert.deepEqual(inputChanges({ config: { solve_params: { mesher: 'triangle' } } }, { config: { solve_params: { mesher: 'magnetomesh' } } })
  .map(row => [row.label, row.before, row.after]), [['Mesher', 'Triangle', 'MagnetoMesh']]);
// #333: a request leaves rotor iron loss out whenever it is off, so absent reads as Off, not Not recorded.
assert.deepEqual(inputChanges({ config: { solve_options: { losses_efficiency: true } } }, { config: { solve_options: { losses_efficiency: true, rotor_iron_loss: true } } })
  .map(row => [row.label, row.before, row.after, row.missing]), [['Rotor iron loss', 'Off', 'On', false]]);
{
  const motor = (rotor, materials) => ({ config: { rotor: { magnet_width_mm: 9, ...rotor }, materials: { magnet_grade: 'N42', ...materials } } });
  assert.deepEqual(inputChanges(motor(), motor({ magnet_segments_across_width: 4 }, { magnet_resistivity_uohm_m: 1.5 })).map(({ label, before, after, missing }) => [label, before, after, missing]),
    [['Magnet resistivity', "The grade's own value", '1.5 µΩ·m', false], ['Magnet pieces across the width', '1', '4', false]], 'a run that names no pieces was solved with whole magnets');
}
const outerRun = inputChanges({ config: { topology: 'SPM' } }, { config: { topology: 'SPM', rotor_layout: 'outer' } });
assert.deepEqual(outerRun.map(row => [row.label, row.before, row.after, row.missing]), [['Rotor arrangement', 'inner', 'outer', false]]);

const current = { project_slug: 'motor', run_id: 'current', status: 'complete', solver_name: 'magneto2d-test', completed_at: '2026-11-14T12:00:00Z' };
const run = (run_id, minutes, extra = {}) => ({ ...current, run_id, completed_at: `2026-11-14T11:${minutes}:00Z`, ...extra });
const records = [run('older', '00'), run('future', '59', { completed_at: '2026-11-14T13:00:00Z' }),
  run('other', '59', { project_slug: 'other' }), run('failed', '58', { status: 'failed' }),
  run('running', '57', { status: 'running' }), run('elmer', '56', { solver_name: 'Elmer' }),
  run('missing-time', '55', { completed_at: null }), run('previous', '30'), current];
const order = records.map(row => row.run_id);
assert.equal(previousCompletedRun(records, current).run_id, 'previous');
assert.deepEqual(records.map(row => row.run_id), order, 'selection must not reorder saved run records');
// Unnamed designs share a slug; a different design (scope) is never the previous run.
const scoped = { ...current, design_scope: 'design-1' };
assert.equal(previousCompletedRun([run('other-design', '40', { design_scope: 'design-2' }), run('same', '20', { design_scope: 'design-1' })], scoped).run_id, 'same');
assert.equal(previousCompletedRun([run('unscoped', '40')], scoped).run_id, 'unscoped', 'runs from before setup scopes stay comparable');
assert.equal(previousCompletedRun(records.filter(row => row.project_slug === 'other'), current), undefined);
assert.equal(previousCompletedRun(records, { ...current, completed_at: null }), undefined);
assert.equal(previousCompletedRun([current], current), undefined);
console.log('Saved input diffs preserve units, missing historical values and profile versions; previous-run selection stays in the completed project history.');

const { initialComparisonSelection, addComparisonRun, removeComparisonRun, pinComparisonBaseline,
  selectComparisonRun, reconcileComparisonSelection, compareMultipleLosses, compareMultipleTiming } = await importTypeScriptModule(new URL('../src/public/multiRunComparison.ts', import.meta.url));
const { multipleInputChanges, recordedInputValue } = await importTypeScriptModule(new URL('../src/public/runInputChanges.ts', import.meta.url));
let selection = initialComparisonSelection('baseline', 'candidate');
for (const key of ['third', 'fourth', 'fifth', 'sixth']) selection = addComparisonRun(selection, key);
assert.equal(addComparisonRun(selection, 'seventh'), selection, 'at most six distinct runs');
assert.equal(selectComparisonRun(selection, 'run-b', 'baseline'), selection, 'a run cannot occupy two columns');
assert.equal(removeComparisonRun(selection, 'run-a'), selection, 'the pinned baseline cannot be removed');
selection = pinComparisonBaseline(selection, 'run-c');
selection = removeComparisonRun(selection, 'run-a');
assert.equal(selection.baselineId, 'run-c');
assert.deepEqual(selection.slots.map(slot => slot.id), ['run-b', 'run-c', 'run-d', 'run-e', 'run-f']);
assert.equal(selection.slots.find(slot => slot.id === 'run-c').key, 'third');
selection = reconcileComparisonSelection(selection, new Set(['candidate', 'fourth', 'fifth', 'sixth']));
assert.equal(selection.slots.find(slot => slot.id === 'run-c').key, '', 'a missing pinned run is never silently replaced');
const unchangedPoint = structuredClone(left);
unchangedPoint.config.solve_params.current_amplitude_convention = 'peak';
const multiInputs = multipleInputChanges([left, right, unchangedPoint, null]);
assert.deepEqual(multiInputs.find(row => row.path === 'config.solve_params.current_amplitude_A').values,
  ['20 A rms', '30 A rms', '20 A peak', 'Not recorded']);
assert.equal(multiInputs.find(row => row.path === 'config.rotor.magnet_thickness_mm').knownChanged, true, 'a missing third record does not hide known changes');
assert.equal(recordedInputValue({ config: { rotor: { test: null } } }, 'config.rotor.test'), 'Not set');
assert.equal(recordedInputValue({ config: { solve_params: {} } }, 'config.solve_params.symmetry'), 'Full motor');
assert.equal(recordedInputValue({ config: null }, 'config.solve_params.symmetry'), 'Not recorded');
const multipleLosses = compareMultipleLosses([withLoss(fullLoss), lossB, withLoss(partialLoss), torqueOnly]);
assert.deepEqual(multipleLosses.find(row => row.key === 'total').cells.map(cell => cell.missing ?? cell.value),
  [fullLoss.total_loss_W, lossB.summary.loss_breakdown.total_loss_W, 'Unavailable', 'Not recorded']);
assert.deepEqual(multipleLosses.find(row => row.key === 'subtotal').cells.map(cell => cell.missing ?? cell.value),
  ['Not applicable', 'Not applicable', partialLoss.total_loss_W, 'Not recorded']);
assert.deepEqual(multipleLosses.find(row => row.key === 'shaft').comparable, [false, true, false, false]);
const partialBaseline = compareMultipleLosses([withLoss(partialLoss), withLoss({ ...partialLoss, total_loss_W: 70 }), lossB]);
assert.deepEqual(partialBaseline.find(row => row.key === 'shaft').comparable, [false, true, false]);
const multipleTiming = compareMultipleTiming([torqueOnly, timedA, timedB]);
assert.deepEqual(multipleTiming.recorded, [false, true, true]);
assert.deepEqual(multipleTiming.rows.find(row => row.key === 'elapsed').values, [null, 60, 90]);
assert.deepEqual(multipleTiming.rows.find(row => row.key === 'meshes_rotated').values, [null, 0, 8]);
assert.equal(JSON.stringify([left, right]), original, 'multi-run input tables preserve archived inputs');
console.log('Multi-run comparison preserves pinned identities, the six-run limit, units, missing evidence, partial loss bases and elapsed timings.');

{
  const { comparisonCsv, comparisonCsvFilename } = await importTypeScriptModule(new URL('../src/public/comparisonCsv.ts', import.meta.url));
  const makeRun = (index) => ({ id: `run-${index}`, label: `Run ${String.fromCharCode(65 + index)}`,
    record: { project_slug: 'motor', project_name: 'Motor, "α"\r\nsecond line', run_id: `r${index}`, status: 'complete', completed_at: '2026-11-15T01:00:00Z' },
    inputs: { config: { rotor: { magnet_thickness_mm: 4 + index }, solve_params: { current_amplitude_A: 20 + index, current_amplitude_convention: 'rms' } },
      run_setup: { id: `setup-${index}`, name: index === 2 ? '=HYPERLINK("example", "profile")' : `Setup ${index}`, version: 1 } },
    result: { ...timedA, summary: { avg_torque_Nm: 10 + index, torque_ripple_pct: 5, back_emf_fundamental_V: 20, Ke_Vs_per_rad_mech: 0.1,
      peak_flux_density_teeth_T: 1.2, peak_flux_density_yoke_T: 1,
      dq_flux_linkage: index === 5 ? null : { ...dqRecord, d_axis_source: index === 3 ? 'applied_current_angle' : 'no_load_flux_linkage' },
      loss_breakdown: index === 5 ? null : index === 4 ? partialLoss : fullLoss,
      cogging: { peak_to_peak_Nm: 0.004, status: 'experimental', status_reason: 'Archived cogging, not qualified.' } },
      torque_waveform: { electrical_angle_deg: index === 1 ? [0, 0, 90] : index === 2 ? [0, 30, 90] : [0, 90], torque_Nm: index === 1 ? [1, 2, 3] : index === 2 ? [4, 5, 6] : [-1, 2] },
      back_emf_waveform: { electrical_angle_deg: [0, 90], phase_a_V: [0, 1], phase_b_V: [1, 0], phase_c_V: [-1, 0] },
      cogging_torque_waveform: { electrical_angle_deg: [0, 15], mechanical_angle_deg: [0, 7.5], torque_Nm: [-0.002, 0.002] },
      torque_speed_analysis: { settings: { preset: 'preview', control: 'mtpa' }, envelope: { status: 'experimental', status_reason: 'Stored envelope coverage.',
        limits: { dc_bus_V: 48, peak_current_A: 30, continuous_current_A: null }, winding_temperature_C: 80, phase_resistance_ohm: 0.05,
        curves: [{ limit: 'peak', speed_rpm: [0, 1000], torque_Nm: [10, 8], power_W: [0, 2000], i_d_A: [0, -1], i_q_A: [20, 18], region: ['mtpa', 'field_weakening'],
          base_speed_rpm: 500, max_speed_rpm: 1000, peak_power_W: 2000 }] } } },
  });
  const runs = [2, 0, 1, 3, 4, 5].map(makeRun);
  runs[0].result = normalizeComparisonResult(runs[0].result, { config: { solve_options: {} } });
  runs[1].result.summary.rotor_iron_loss = completedRotor;
  const before = structuredClone(runs);
  const csv = comparisonCsv(runs), table = parseCsv(csv), header = table[0];
  assert.equal(csv.charCodeAt(0), 0xfeff, 'UTF-8 BOM keeps scientific symbols readable in spreadsheets');
  assert.ok(table.every(row => row.length === header.length), 'every section uses the same columns');
  assert.deepEqual(header.slice(9, 15), ['Run C', 'Run A', 'Run B', 'Run D', 'Run E', 'Run F']);
  const row = (section, metric, record = 'value', coordinate = '', group) => table.find(item => item[0] === section && item[2] === metric && item[3] === record && item[6] === String(coordinate) && (group === undefined || item[1] === group));
  assert.deepEqual(row('Solve time breakdown', 'Loaded sweep positions').slice(9, 11), ['48', '48']);
  assert.deepEqual(row('Solve time breakdown', 'Rotor iron loss positions (history + closure)').slice(9, 12), ['0', '385', 'Not recorded']);
  assert.match(row('Run details', 'Rotor positions')[10], /384 rotor history \+ 1 closure/);
  assert.deepEqual(row('Run details', 'Role').slice(9, 15), ['Pinned baseline', 'Candidate', 'Candidate', 'Candidate', 'Candidate', 'Candidate']);
  assert.equal(row('Run details', 'Design')[9], 'Motor, "α"\r\nsecond line', 'quoted multiline names round-trip');
  assert.equal(row('Run details', 'Setup name')[9], '\'=HYPERLINK("example", "profile")', 'formula-like text is escaped');
  const torque = row('Results comparison', 'Average torque');
  assert.equal(torque[9], '12'); assert.equal(torque[10], '10'); assert.equal(torque[15], '-2');
  assert.ok(Math.abs(Number(torque[20]) - (-2 / 12 * 100)) < 1e-12);
  assert.equal(row('What changed?', 'Phase current')[10], '20 A rms');
  assert.equal(row('Results comparison', 'Back EMF constant (Ke)')[4], 'V/krpm L-L rms');
  assert.ok(Math.abs(Number(row('Results comparison', 'Back EMF constant (Ke)')[9]) - 12.82549830161864) < 1e-10);
  assert.equal(row('Inductance & d/q', 'Ld · d-axis inductance')[9], '0.1');
  assert.equal(row('Inductance & d/q', 'Ld · d-axis inductance', 'status')[9], 'experimental');
  assert.equal(row('Inductance & d/q', 'λd · d-axis flux linkage', 'status')[9], 'qualified');
  assert.equal(row('Inductance & d/q', 'λd · d-axis flux linkage')[17], '', 'different references have no component delta');
  assert.match(row('Inductance & d/q', 'λd · d-axis flux linkage', 'comparison note')[12], /references differ/);
  assert.equal(row('Inductance & d/q', 'λd · d-axis flux linkage')[14], 'Not recorded');
  assert.equal(row('Losses & efficiency', 'Efficiency')[5], 'pp');
  assert.equal(row('Losses & efficiency', 'Shaft power')[18], '', 'full and partial loss bases never produce a delta');
  assert.match(row('Losses & efficiency', 'Shaft power', 'basis')[13], /Partial/);
  assert.equal(row('Torque samples', 'Torque', 'value', 30)[10], 'Not sampled', 'grids are not interpolated');
  assert.equal(row('Torque samples', 'Torque', 'sample index', 90)[9], '2');
  assert.equal(row('Torque samples', 'Torque', 'sample index', 90)[10], '1');
  assert.equal(row('Torque samples', 'Torque', 'value', 0)[10], '-1', 'negative numeric readings are not formula-escaped');
  assert.equal(table.filter(item => item[0] === 'Torque samples' && item[2] === 'Torque' && item[3] === 'value' && item[6] === '0').length, 2, 'repeated coordinates keep both samples');
  assert.equal(row('Torque–speed samples', 'Power', 'value', 1000, 'peak')[9], '2');
  assert.equal(row('Torque–speed samples', 'Power', 'value', 1000, 'peak')[4], 'kW');
  assert.equal(row('Cogging samples', 'Mechanical angle', 'value', 15)[9], '7.5', 'recorded mechanical angles are retained without deriving a new grid');
  assert.equal(row('Solve time breakdown', 'Meshes rotated')[9], '0', 'zero counts are not missing');
  assert.equal(row('Run details', 'Stored field snapshot')[9], 'Not recorded', 'no field fetch or fabricated snapshot');
  assert.deepEqual(runs, before, 'export never mutates stored results');
  const zero = makeRun(0); zero.result.summary.avg_torque_Nm = 0;
  const two = parseCsv(comparisonCsv([zero, makeRun(1)]));
  const changed = two.find(item => item[0] === 'Results comparison' && item[2] === 'Average torque' && item[3] === 'value');
  assert.equal(changed[11], '11'); assert.equal(changed[12], '', 'nonzero change from zero has no percentage');
  const allQ = makeRun(0); allQ.result.summary.dq_flux_linkage = { ...dqRecord, i_d_A: 0.0146, i_q_A: 20, current_angle_deg: -0.0198 };
  const fromAllQ = parseCsv(comparisonCsv([allQ, makeRun(1)]));
  const dqValue = (metric, record = 'value') => fromAllQ.find(item => item[0] === 'Inductance & d/q' && item[2] === metric && item[3] === record);
  assert.equal(dqValue('γ · current angle')[12], '', 'near-zero γ baseline has no percentage');
  assert.equal(dqValue('id · d-axis current')[12], '', 'near-zero id baseline has no percentage');
  assert.match(dqValue('id · d-axis current', 'comparison note')[10], /near-zero baseline/);
  assert.notEqual(dqValue('iq · q-axis current')[12], '', 'the q-axis current keeps its percentage');
  assert.equal(comparisonCsvFilename(runs), 'coilem-comparison-r2.csv');

  // Runs at their own temperatures, from the calculation saved with each run.
  const { compareRunningPoints } = await importTypeScriptModule(new URL('../src/public/runningComparison.ts', import.meta.url));
  const atTemperature = (winding, magnets, efficiency, magnetLoss = null) => {
    const watts = { copper_stack: 30, copper_end_turns: 20, winding_ac: null, stator_iron: 10, rotor_iron: null, magnets: magnetLoss, mechanical: 5 };
    return { winding_temperature_C: winding, magnet_temperature_C: magnets, torque_Nm: 2, shaft_torque_Nm: 2, input_power_W: 365, shaft_power_W: 300, efficiency_pct: efficiency,
      loss_table: { kind: 'loss_table', schema_version: 1, speed_rpm: 1500, winding_temperature_C: winding, total_loss_W: 65 + (magnetLoss ?? 0),
        parts: Object.entries(watts).map(([key, loss_W]) => ({ key, loss_W, status: loss_W === null ? 'not_calculated' : 'experimental' })) } };
  };
  const settledPoint = (winding, efficiency, more = {}, magnetLoss = null) => ({ kind: 'running_point', status: 'experimental', state: 'settled', status_reason: 'Estimate.', inputs: { ambient_C: 25 },
    speed_rpm: 1500, phase_current_rms_A: 5, entered: atTemperature(20, 20, 85, magnetLoss), running: atTemperature(winding, 60, efficiency, magnetLoss), thermal: null, field_solves: 2, magnet_steps_C: [], notes: [], ...more });
  assert.deepEqual(compareRunningPoints([null, null, 'unreadable']).rows, [], 'Runs without the calculation get no table of dashes');
  const hot = { ...settledPoint(90, null), state: 'overheats', status_reason: 'The magnets pass their limit.', running: null };
  const side = compareRunningPoints([settledPoint(80, 82), settledPoint(100, 80), null, hot, 'unreadable']);
  const line = (result, key) => result.rows.find(item => item.key === key);
  assert.deepEqual(line(side, 'efficiency').cells.map(item => item.value ?? item.missing), [82, 80, 'Not calculated', 'Unavailable', 'Unavailable']);
  assert.equal(line(side, 'efficiency').cells[3].reason, 'The magnets pass their limit.', 'A run that overheats says why it has no efficiency');
  assert.deepEqual(line(side, 'efficiency').comparable, [false, true, false, false, false]);
  assert.deepEqual([line(side, 'winding_T').unit, line(side, 'winding_T').cells[1].value], ['C', 100]);
  assert.ok(!line(side, 'magnets') && !line(side, 'winding_ac'), 'A loss no run counts is not a row');
  const omitted = 'Left out of these losses: AC loss of the winding, rotor iron loss and magnet loss.';
  assert.deepEqual(side.notes, [omitted], 'A loss no run counts is named under the table');
  assert.deepEqual(compareRunningPoints([settledPoint(80, 82), hot, null], ['Run A', 'Run C', 'Run B']).notes, [omitted, 'Run C: The magnets pass their limit.'], 'The reason is under the table once, with the run it belongs to');
  const otherBasis = compareRunningPoints([settledPoint(80, 82), settledPoint(80, 81, { inputs: { ambient_C: 40 } }, 3)]);
  assert.deepEqual(line(otherBasis, 'magnets').cells.map(item => item.value ?? item.missing), ['Not calculated', 3]);
  assert.equal(line(otherBasis, 'efficiency').comparable[1], false, 'Different loss bases give no delta');
  assert.match(line(otherBasis, 'efficiency').basisNotes[1], /magnet loss/);
  assert.equal(line(otherBasis, 'copper_stack').comparable[1], true);
  assert.match(otherBasis.notes[0], /AC loss of the winding and rotor iron loss\.$/, 'the magnet loss has a row, because one run counts it');
  assert.match(otherBasis.notes[1], /different thermal inputs/);
  const zeroLoss = settledPoint(80, 82); zeroLoss.running.loss_table.parts.forEach(part => { part.loss_W ??= 0; });
  assert.deepEqual(compareRunningPoints([zeroLoss, zeroLoss]).notes, [], 'A loss of zero is counted, not left out');
  assert.deepEqual(compareRunningPoints([hot, hot]).notes, [], 'Without any result there are no losses to complete');
  // One run with a loss it lacks is enough: the row says what is known. The reason for a blank efficiency is the one recorded with its losses.
  const change = (at, key, more) => ({ ...at, loss_table: { ...at.loss_table, ...more, parts: at.loss_table.parts.map(part => part.key === key ? { ...part, loss_W: null, status: 'unavailable', status_reason: 'No number.' } : part) } });
  const sums = [compareRunningPoints([settledPoint(80, 82), settledPoint(80, 81)]), ...['winding_ac', 'magnets'].map(key => {
    const good = settledPoint(80, 81); return compareRunningPoints([settledPoint(80, 82), { ...good, running: change(good.running, key) }]);
  })].map(result => line(result, 'total').label);
  assert.deepEqual(sums, ['Total losses', 'Known loss subtotal', 'Known loss subtotal']);
  const drained = settledPoint(80, null); drained.running.loss_table.efficiency_status_reason = 'The losses exceed the power.';
  const blank = compareRunningPoints([settledPoint(80, 82), drained], ['Run A', 'Run B']);
  assert.equal(line(blank, 'efficiency').cells[1].reason, 'The losses exceed the power.');
  assert.ok(blank.notes.includes('Run B: The losses exceed the power.') && !blank.notes.some(note => note.includes('Estimate.')));
  const withRunning = parseCsv(comparisonCsv([{ ...makeRun(2), running: settledPoint(80, 82) }, { ...makeRun(1), running: settledPoint(100, 80) }]));
  const runningRow = metric => withRunning.find(item => item[0] === 'Efficiency at running temperature' && item[2] === metric && item[3] === 'value');
  assert.deepEqual(runningRow('Efficiency').slice(9, 12), ['82', '80', '-2']);
  assert.deepEqual([runningRow('Winding temperature')[4], runningRow('Winding temperature')[11]], ['°C', '20']);
  assert.deepEqual([runningRow('Winding temperature')[12], runningRow('Magnet temperature')[12]], ['', ''], 'A change of temperature has no percentage');
  assert.notEqual(runningRow('Efficiency')[12], '');
  assert.ok(!withRunning.some(item => item[2] === 'Winding temperature' && item[3] === 'comparison note'), 'and no note about a missing percentage');
  assert.ok(withRunning.some(item => item.includes(omitted)), 'The export names the losses left out');
  assert.ok(!table.some(item => item[0] === 'Efficiency at running temperature'), 'Runs without the calculation add no rows');
  const withLineVoltage = makeRun(0); withLineVoltage.result.back_emf_waveform.line_ab_V = [10, 20];
  const sparse = parseCsv(comparisonCsv([makeRun(2), withLineVoltage]));
  const lineVoltage = sparse.find(item => item[0] === 'Back EMF samples' && item[2] === 'Line A–B' && item[3] === 'value' && item[6] === '0');
  assert.equal(lineVoltage[9], 'Not recorded', 'missing optional waveforms do not inherit another quantity’s coordinates');
  assert.equal(lineVoltage[10], '10'); assert.equal(lineVoltage[11], '');
  for (const name of ['=1+1', '+1', '-1', '@SUM(1,2)', '  =1', '\t=1', '\n=1']) {
    const named = makeRun(0); named.record.project_name = name;
    const exported = parseCsv(comparisonCsv([named, makeRun(1)]));
    assert.equal(exported.find(item => item[0] === 'Run details' && item[2] === 'Design')[9], `'${name}`);
  }
  assert.throws(() => comparisonCsv([runs[0]]), /two to six/);
  assert.throws(() => comparisonCsv([runs[0], runs[0]]), /distinct completed/);
  assert.throws(() => comparisonCsv([{ ...runs[0], record: { ...runs[0].record, status: 'running' } }, runs[1]]), /completed/);
  const missing = makeRun(5); missing.result.summary.avg_torque_Nm = NaN;
  assert.doesNotMatch(comparisonCsv([zero, missing]), /NaN|Infinity/);
  console.log('Comparison CSV preserves pinned identities, precision, statuses, partial bases and exact sample grids with safe spreadsheet text.');
}

{
  // Run details name what each run actually solved: its sector and its rotor positions.
  const { COMPARISON_METRICS, actualMeshProvenance, actualPositionsProvenance } = await importTypeScriptModule(new URL('../src/public/comparisonMetrics.ts', import.meta.url));
  const run = (metadata, summary = {}, angles = []) => ({ solve_metadata: { mesh_source: 'native', mesher: 'gmsh', mesh_density: 'fine', ...metadata },
    summary, torque_waveform: { electrical_angle_deg: angles, torque_Nm: angles.map(() => 1) } });
  const grid = (count) => Array.from({ length: count }, (_, index) => index * 360 / count);
  assert.equal(actualMeshProvenance(run({ sector_repeats: 2 })), 'native · gmsh · Fine · 1/2 sector');
  assert.equal(actualMeshProvenance(run({ sector_repeats: null })), 'native · gmsh · Fine');
  assert.equal(actualMeshProvenance(run({})), 'native · gmsh · Fine');
  assert.equal(actualPositionsProvenance(run({}, { cogging: { positions_per_period: 48 } }, grid(96))), '96 loaded · 48 per cogging period');
  assert.equal(actualPositionsProvenance(run({}, {}, grid(48))), '48 loaded');
  assert.equal(actualPositionsProvenance(run({}, {})), 'Not recorded');
  // A drawing with teeth and yoke in one part is not compared under the name of either.
  const peaks = (teeth, yoke) => COMPARISON_METRICS.filter((metric) => /^Peak .* B$/.test(metric.label))
    .map((metric) => metric.value(run({}, { peak_flux_density_teeth_T: teeth, peak_flux_density_yoke_T: yoke })) ?? null);
  assert.deepEqual(peaks(1.6, 1.3), [1.6, 1.3, null]);
  assert.deepEqual(peaks(null, 1.81), [null, null, 1.81]);
  assert.deepEqual(peaks(0, 1.81), [null, null, 1.81]);
  // Km is compared as Results shows it; a run without load or resistance has none, and the row then stays out.
  const km = COMPARISON_METRICS.find((metric) => metric.label === 'Motor constant (Km)');
  const winding = { phase_resistance_ohm: 0.03, winding_temperature_C: 80 };
  assert.equal(km.unit, 'N·m/√W');
  assert.equal(km.optional, true);
  // Small motors keep three significant figures in both constants, not 0.00.
  assert.deepEqual(COMPARISON_METRICS.filter((metric) => /^(Torque constant|Motor constant)/.test(metric.label)).map((metric) => metric.torque), [true, true]);
  for (const phase_connection of ['wye', 'delta']) {
    assert.ok(Math.abs(km.value(run({ phase_connection }, { Kt_Nm_per_A: 0.3, winding_resistance: winding })) - 0.3 / Math.sqrt(1.5 * 0.03)) < 1e-12);
  }
  assert.equal(km.value(run({}, { winding_resistance: winding })), null);
  assert.equal(km.value(run({}, { Kt_Nm_per_A: 0.3 })), null);
  console.log('Run details name the solved sector and the rotor positions of each run.');
}
