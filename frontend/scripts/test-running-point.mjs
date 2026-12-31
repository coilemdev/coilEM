import assert from 'node:assert/strict';
import { importTypeScriptModule } from './import-typescript-module.mjs';

const { leftOutText, noEfficiencyReason, runningPointColumns, runningPointHeadline, runningPointRows } = await importTypeScriptModule(new URL('../src/public/runningPoint.ts', import.meta.url));
const { NO_WIRE_REASON } = await importTypeScriptModule(new URL('../src/public/lossTable.ts', import.meta.url));

const KEYS = ['copper_stack', 'copper_end_turns', 'winding_ac', 'stator_iron', 'rotor_iron', 'magnets', 'mechanical'];
const at = (winding, magnets, watts, efficiency, torque = 2) => {
  const parts = KEYS.map((key, index) => ({ key, loss_W: watts[index], status: watts[index] == null ? 'not_calculated' : 'experimental' }));
  const total = watts.reduce((sum, value) => sum + (value ?? 0), 0);
  return { winding_temperature_C: winding, magnet_temperature_C: magnets, torque_Nm: torque, shaft_torque_Nm: torque, input_power_W: 300 + total, shaft_power_W: 300,
    efficiency_pct: efficiency, loss_table: { kind: 'loss_table', schema_version: 1, speed_rpm: 1500, winding_temperature_C: winding, parts, total_loss_W: total } };
};
const point = { kind: 'running_point', status: 'experimental', state: 'settled', status_reason: 'Estimate.', inputs: {}, speed_rpm: 1500, phase_current_rms_A: 5,
  entered: at(20, 20, [30, 20, null, 10, null, null, 5], 83.24), running: at(105, 82, [40, 26, null, 9, null, null, 5], 81.06, 1.9), thermal: null, field_solves: 2, magnet_steps_C: [], notes: [] };

const rows = Object.fromEntries(runningPointRows(point).map((row) => [row.key, row]));
assert.deepEqual([rows.winding.entered, rows.winding.running, rows.winding.change], ['20.0', '105.0', ''], 'A temperature has no change in percent');
assert.deepEqual([rows.torque.running, rows.torque.change], ['1.90', '−5.0%']);
assert.equal(rows.copper_stack.change, '+33.3%');
assert.equal(rows.mechanical.change, '0%', 'The entered mechanical loss does not depend on temperature');
assert.deepEqual([rows.efficiency.entered, rows.efficiency.running, rows.efficiency.change], ['83.2', '81.1', '−2.2 points']);
assert.ok(!('winding_ac' in rows) && !('magnets' in rows), 'A loss neither column has is not a row of dashes');
assert.equal(leftOutText(point), 'Left out of both columns: AC loss of the winding, rotor iron loss and magnet loss.');
assert.equal(runningPointHeadline(point), '81.1% with the winding at 105 °C and the magnets at 82 °C.');
assert.equal(runningPointRows(point, 'F').find((row) => row.key === 'winding').running, '221.0', 'Temperatures follow the chosen unit');

// A part past its limit: the watts stay, and no efficiency is given.
const hot = { ...point, state: 'overheats', running: { ...point.running, efficiency_pct: null } };
const hotRow = runningPointRows(hot).at(-1);
assert.deepEqual([hotRow.running, hotRow.change], ['—', '']);
assert.match(runningPointHeadline(hot), /too hot/);

assert.equal(noEfficiencyReason(point), null);
assert.equal(noEfficiencyReason(hot), 'Estimate.', 'Without a reason of its own, the thermal one');

// The temperatures settle, and the losses use up the whole shaft output: the reason recorded with the losses.
const drained = { ...point, running: at(105, 82, [40, 26, null, 9, null, null, 5], null) };
drained.running.loss_table.efficiency_status_reason = 'The losses exceed the electromagnetic power.';
assert.equal(noEfficiencyReason(drained), 'The losses exceed the electromagnetic power.');
assert.equal(runningPointHeadline(drained), 'No efficiency at running temperature.');

// A loss that belongs to the run and has no number, in one of the columns: the sum is only what is known.
const sumLabel = (column, key, status, status_reason) => {
  const changed = structuredClone(point);
  Object.assign(changed[column].loss_table.parts.find((item) => item.key === key), { loss_W: null, status, status_reason });
  return runningPointRows(changed).find((row) => row.key === 'total').label;
};
assert.equal(rows.total.label, 'Total losses');
for (const column of ['entered', 'running']) for (const key of ['winding_ac', 'stator_iron', 'rotor_iron', 'magnets']) {
  assert.equal(sumLabel(column, key, 'unavailable', 'No number.'), 'Known loss subtotal', `${key}, ${column}`);
}
assert.equal(sumLabel('running', 'winding_ac', 'unavailable', NO_WIRE_REASON), 'Total losses', 'Without a wire nobody asked for the AC loss');
assert.equal(sumLabel('running', 'mechanical', 'not_entered', 'Left blank.'), 'Total losses');

// No balance at all: only the run as solved.
const none = { ...point, status: 'unavailable', state: 'overheats', running: null };
assert.ok(runningPointRows(none).every((row) => row.running === '—' && row.change === ''));
assert.match(leftOutText(none), /rotor iron/);
assert.equal(leftOutText({ ...point, entered: at(20, 20, [30, 20, 1, 10, 2, 3, null], 80), running: null }), null, 'A blank mechanical loss is the user\'s own');

// Only a run that warms up is called cold. Without a running point, cold means no warmer than the surroundings.
const names = (changes) => runningPointColumns({ ...point, ...changes }).map(({ name, state }) => `${name} ${state}`.trim());
const words = ['As solved (cold)', 'Running (warmed up)']; const plain = ['As solved', 'Running'];
assert.deepEqual(names({}), words);
assert.deepEqual(names({ entered: { ...point.entered, winding_temperature_C: 120 } }), plain);
assert.deepEqual(names({ entered: { ...point.entered, magnet_temperature_C: 100 } }), plain);
assert.deepEqual(names({ running: null, inputs: { ambient_C: 25 } }), words);
assert.deepEqual(names({ running: null, inputs: { ambient_C: 10 } }), plain);
assert.deepEqual(names({ running: null }), plain);
console.log('running point view contracts passed');
