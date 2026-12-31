import assert from 'node:assert/strict';

import { importTypeScriptModule } from './import-typescript-module.mjs';

const {
  DQ_FLUX_LINKAGE_STATUS_REASON,
  MAGNET_TEMPERATURE_STATUS_REASON,
  PHASE_RESISTANCE_STATUS_REASON,
  PHASE_RESISTANCE_UNRECORDED_STATUS_REASON,
} = await importTypeScriptModule(new URL('../src/public/outputStatus.ts', import.meta.url));

const { NO_WIRE_REASON, lossTable, lossTableFromBreakdown } = await importTypeScriptModule(new URL('../src/public/lossTable.ts', import.meta.url));
const { SEGMENTS, STEEL_RAMP, airDragPercent, densityColor, formatPower, lossesView, lossSegments, notModelledText, rampColor, roundShares, rotorSamplingText, shareText, stackCopperWPerKg, unavailableEfficiencyMessage } = await importTypeScriptModule(
  new URL('../src/public/lossesView.ts', import.meta.url),
);

const missingSteel = 'No loss data for custom steel.';
const subtotal = 'Known loss subtotal excludes unavailable iron loss.';
const unavailable = { iron_loss_W: null, iron_loss_status_reason: missingSteel };
for (const reason of ['Efficiency needs the iron loss. ' + missingSteel, 'Efficiency needs a nonzero speed.', null]) {
  const message = unavailableEfficiencyMessage({ ...unavailable, efficiency_status_reason: reason });
  assert.equal(message.split(missingSteel).length, 2);
  assert.ok(message.endsWith(subtotal));
  if (reason) assert.ok(message.startsWith(reason));
}
assert.equal(unavailableEfficiencyMessage({ iron_loss_W: 10, efficiency_status_reason: 'Zero speed.' }), 'Zero speed.');

// A motoring point: 10 N·m at 3,000 rpm, 20 A rms through 50 mΩ, 40 W of iron loss.
const omega = 3000 * 2 * Math.PI / 60;
const copper = 3 * 20 ** 2 * 0.05;
const loss = {
  speed_rpm: 3000,
  phase_current_rms_A: 20,
  electromagnetic_torque_Nm: 10,
  shaft_torque_Nm: 10 - 50 / omega,
  electromagnetic_power_W: 10 * omega,
  phase_resistance_ohm: 0.05,
  winding_temperature_C: 80,
  copper_loss_W: copper,
  copper_active_loss_W: copper * 0.6,
  copper_end_winding_loss_W: copper * 0.4,
  iron_loss_W: 40,
  iron_hysteresis_loss_W: 30,
  iron_eddy_loss_W: 10,
  iron_loss_status: 'experimental',
  iron_loss_status_reason: 'Grade limits.',
  mechanical_loss_W: 10,
  total_loss_W: copper + 50,
  shaft_power_W: 10 * omega - 50,
  input_power_W: 10 * omega + copper,
  efficiency_pct: 100 * (10 * omega - 50) / (10 * omega + copper),
  efficiency_status: 'experimental',
  efficiency_status_reason: 'Uses the experimental iron loss.',
};
const iron = {
  status: 'experimental', model: 'grade_limit_harmonic_steinmetz', steel: 'M350-50A',
  iron_teeth_loss_W: 25, iron_yoke_loss_W: 15,
  share_above_validated_frequency: 0.012, share_above_validated_flux_density: 0.69,
  validated_max_frequency_Hz: 1000, validated_max_flux_density_T: 1.5,
};

const view = lossesView(loss, iron);
for (let percent = 0; percent <= 100; percent++) assert.equal(airDragPercent(percent / 100), percent);
assert.equal(airDragPercent(0.29375), 29.375);
const mechanicalHint = changes => lossesView({ ...loss, ...changes }, iron).rows.find(row => row.key === 'mechanical').hint;
assert.match(mechanicalHint({ mechanical_loss_W: 0 }), /0 W when not set/);
assert.match(mechanicalHint({}), /constant/);
assert.equal(mechanicalHint({ mechanical_loss_W: 0, mechanical_loss_status_reason: 'At rest.' }), 'At rest.');
{
  const combined = { ...loss, rotor_iron_loss_W: 5, rotor_hysteresis_loss_W: 2, rotor_lamination_eddy_loss_W: 3,
    rotor_iron_loss_status: 'experimental', loss_scope: 'stator_and_rotor', total_loss_W: loss.total_loss_W + 5 };
  const rotor = { status: 'experimental', steel: 'M350-50A', samples_per_mechanical_turn: 384,
    share_above_validated_frequency: 0.986, validated_max_frequency_Hz: 1000 };
  const rotorView = lossesView({ ...combined, rotor_iron_loss_status_reason: 'Pilot.' }, iron, null, rotor);
  assert.ok(rotorView.rows.some(row => row.key === 'rotor_iron'));
  assert.deepEqual(rotorView.rows.filter((row) => row.parent === 'rotor_iron').map((row) => row.key), ['rotor_hysteresis', 'rotor_eddy']);
  assert.equal(rotorView.rows.find((row) => row.key === 'rotor_iron').expanded, false, 'a breakdown starts closed, whatever its share');
  // The sampling note sits on the rotor row's tooltip and status, not between the table and the bar.
  const note = 'Rotor iron: M350-50A, 384 positions over a full mechanical turn. 98.6% of the estimate is above the material model’s 1000 Hz range.';
  assert.equal(rotorSamplingText(rotor), note);
  assert.equal(rotorSamplingText({ ...rotor, share_above_validated_frequency: 0 }), 'Rotor iron: M350-50A, 384 positions over a full mechanical turn.');
  assert.equal(rotorSamplingText({ ...rotor, repeats_per_turn: 6, share_above_validated_frequency: 0 }),
    'Rotor iron: M350-50A, 64 positions over 1/6 of a mechanical turn, which repeats.');
  assert.equal(rotorSamplingText({ ...rotor, status: 'unavailable' }), '');
  assert.ok(rotorView.rows.find((row) => row.key === 'rotor_iron').hint.includes(note));
  assert.equal(rotorView.statuses.find((item) => item.key === 'rotor_iron').reason, `Pilot. ${note}`);
  // A negligible rotor loss reads "<1%", as in a surface-magnet motor.
  const tiny = { ...combined, rotor_iron_loss_W: 0.0132, rotor_hysteresis_loss_W: 0.004, rotor_lamination_eddy_loss_W: 0.0092,
    total_loss_W: loss.total_loss_W + 0.0132 };
  const tinyRow = lossesView(tiny, iron).rows.find((row) => row.key === 'rotor_iron');
  assert.equal(tinyRow.expanded, false);
  assert.equal(tinyRow.share, '<1%');
  const { segments, totalW } = lossSegments(combined);
  assert.equal(segments.length, 7);
  assert.equal(totalW, combined.total_loss_W);
  assert.equal(segments.reduce((sum, segment) => sum + segment.watts, 0), combined.total_loss_W);
  assert.doesNotMatch(notModelledText(combined), /rotor iron loss/);
  const missing = lossesView({ ...combined, rotor_iron_loss_W: null, rotor_iron_loss_status: 'unavailable',
    efficiency_pct: null, efficiency_status: 'unavailable' }, iron);
  assert.equal(missing.efficiency.status, 'unavailable');
  assert.equal(missing.rows.find(row => row.key === 'rotor_iron').value, '—');
}
assert.equal(view.efficiency.text, '96.6%'); // 3,091.6 W shaft of 3,201.6 W input
assert.equal(view.efficiency.value, '96.6', 'the table cell takes the number; % sits in the unit column');
assert.equal(view.efficiency.status, 'experimental');
// Each loss row is followed by its bar segments' rows: the table is the bar's legend.
assert.deepEqual(view.rows.map((row) => row.key),
  ['input', 'shaft', 'torque', 'copper', 'copper_stack', 'copper_end', 'iron', 'iron_hysteresis', 'iron_eddy', 'mechanical', 'total']);
{
  const byKey = Object.fromEntries(view.rows.map((row) => [row.key, row]));
  assert.equal(byKey.iron.label, 'Stator iron loss', 'named apart from the rotor iron loss');
  assert.deepEqual([byKey.iron_hysteresis.label, byKey.iron_eddy.label], ['Hysteresis', 'Lamination eddy']);
  assert.deepEqual([byKey.iron_hysteresis.parent, byKey.copper_end.parent], ['iron', 'copper']);
  assert.match(byKey.iron_eddy.hint, /^Stator iron, lamination eddy: .*frequency squared.*magnets is a different loss/);
  assert.deepEqual(byKey.iron.segments, ['iron_hysteresis', 'iron_eddy']);
  assert.equal(byKey.iron_eddy.color, 'var(--loss-iron-eddy)', 'the row carries its bar segment\'s swatch');
  assert.equal(byKey.iron.color, undefined, 'a loss row with segment rows has no swatch of its own');
  assert.equal(byKey.mechanical.color, 'var(--loss-mechanical)', 'a loss row with one segment carries its swatch');
  assert.equal(byKey.mechanical.expanded, undefined, 'and has nothing to open');
  assert.equal(byKey.iron.expanded, false, 'a row with parts can be opened and starts closed');
  assert.equal(byKey.total.share, undefined, 'the total row has no share');
  // 60 + 40 + 10 W: shares of 100 split by largest remainder, then within each loss row.
  assert.deepEqual(['copper', 'copper_stack', 'copper_end', 'iron', 'iron_hysteresis', 'iron_eddy', 'mechanical'].map((key) => byKey[key].share),
    ['55%', '33%', '22%', '36%', '27%', '9%', '9%']);
  assert.equal(view.rows.find((row) => row.key === 'iron').hint.startsWith('Hysteresis 30.0 W, lamination eddy 10.0 W.'), true);
}
assert.equal(view.rows.find((row) => row.key === 'copper').value, '60.0', 'three significant figures keep their trailing zero');
assert.match(view.rows.find((row) => row.key === 'copper').hint, /3 × \(20 A rms\)² × 50 mΩ at 80 °C/);
assert.equal(view.rows.find((row) => row.key === 'iron').status, 'experimental');
assert.match(view.rows.find((row) => row.key === 'iron').hint, /Teeth 25\.0 W, yoke 15\.0 W\./);
assert.match(view.rows.find((row) => row.key === 'iron').hint, /69% comes from flux densities above 1\.5 T/);
assert.match(view.rows.find((row) => row.key === 'torque').hint, /The solved torque, 10 N·m/);
assert.equal(view.rows.find((row) => row.key === 'torque').value, '9.84', 'shaft torque to three significant figures like the other rows');
// What the breakdown leaves out sits on the Total loss row, not in a paragraph under the card.
assert.equal(view.rows.find((row) => row.key === 'total').hint, notModelledText(loss));
assert.match(notModelledText(loss), /inverter loss\.$/, 'mechanical loss is modelled once entered');
assert.match(notModelledText({ ...loss, mechanical_loss_W: 0 }), /mechanical loss unless entered under Operating point\.$/);

// Segments follow the five components in order and their shares add to one.
const { segments, totalW, groupShares } = lossSegments(loss);
assert.deepEqual(segments.map((segment) => segment.key), ['copper_stack', 'copper_end', 'iron_hysteresis', 'iron_eddy', 'mechanical']);
assert.deepEqual(segments.map((segment) => segment.label),
  ['Copper, stack', 'Copper, end turns', 'Stator iron, hysteresis', 'Stator iron, lamination eddy', 'Mechanical']);
assert.equal(segments.reduce((sum, segment) => sum + Number(segment.shareText.replace('%', '')), 0), 100, 'rounded shares add to 100');
assert.deepEqual(['copper', 'winding_ac', 'iron', 'rotor_iron', 'magnets', 'mechanical'].map((group) => groupShares[group].percent), [55, 0, 36, 0, 0, 9]);
// The loss table: every part is the recorded number, an uncalculated one has none, and every part is drawn.
{
  const table = lossTableFromBreakdown(loss, iron);
  assert.deepEqual(table.parts.map((part) => part.key),
    ['copper_stack', 'copper_end_turns', 'winding_ac', 'stator_iron', 'rotor_iron', 'magnets', 'mechanical']);
  assert.deepEqual(table.parts.filter((part) => part.loss_W === null).map((part) => [part.key, part.status]),
    [['winding_ac', 'not_calculated'], ['rotor_iron', 'not_calculated'], ['magnets', 'not_calculated']]);
  assert.deepEqual(new Set(SEGMENTS.map((segment) => segment.part)), new Set(table.parts.map((part) => part.key)));
  assert.deepEqual(table.parts.find((part) => part.key === 'stator_iron').locations_W, { teeth: 25, yoke: 15 });
  assert.equal(lossTableFromBreakdown({ ...loss, mechanical_loss_W: 0 }).parts.at(-1).status, 'not_entered');
  // Copper loss takes the winding record's status; without a recorded one it is not called qualified.
  const copper = (winding) => lossTable({ loss_breakdown: loss, iron_loss: iron, winding_resistance: winding }).parts.slice(0, 2).map((part) => [part.status, part.status_reason]);
  assert.deepEqual(copper({ status: 'qualified', status_reason: PHASE_RESISTANCE_STATUS_REASON }), Array(2).fill(['qualified', PHASE_RESISTANCE_STATUS_REASON]));
  assert.deepEqual(copper({ status: 'experimental', status_reason: 'No wire is set.' }), Array(2).fill(['experimental', 'No wire is set.']));
  assert.deepEqual(copper(undefined), Array(2).fill(['experimental', PHASE_RESISTANCE_UNRECORDED_STATUS_REASON]));
  // A run that has its own table is read from it; a run without a loss analysis has none.
  assert.equal(lossTable({ loss_table: table, loss_breakdown: loss }), table);
  assert.equal(lossTable({}), null);
  assert.deepEqual(lossesView(loss, iron, null, null, table), view, 'the recorded table and the one made for an old run read the same');
  // A loss calculated later gets its row, its bar segment and its place in "Not modelled" without another change here.
  const withMagnets = { ...table, total_loss_W: table.total_loss_W + 7, parts: table.parts.map((part) => part.key === 'magnets'
    ? { key: 'magnets', loss_W: 7, status: 'experimental', status_reason: 'Estimate.' } : part) };
  const magnetView = lossesView({ ...loss, total_loss_W: loss.total_loss_W + 7 }, iron, null, null, withMagnets);
  const row = magnetView.rows.find((item) => item.key === 'magnets');
  assert.deepEqual([row.label, row.value, row.status, row.color], ['Magnet loss', '7.00', 'experimental', 'var(--loss-magnets)']);
  assert.equal(magnetView.totalW, loss.total_loss_W + 7);
  assert.doesNotMatch(magnetView.rows.find((item) => item.key === 'total').hint, /magnet\/component/);
  const failed = { ...table, parts: table.parts.map((part) => part.key === 'winding_ac'
    ? { key: 'winding_ac', loss_W: null, status: 'unavailable', status_reason: 'Strands too thick.' } : part) };
  const failedRow = lossesView(loss, iron, null, null, failed).rows.find((item) => item.key === 'winding_ac');
  assert.deepEqual([failedRow.value, failedRow.hint, failedRow.status], ['—', 'Strands too thick.', 'unavailable'], 'never a zero');
  // Magnet loss from the breakdown brakes the rotor: its own row, in the total, and named in the shaft power.
  const withMagnetLoss = { ...loss, magnet_loss_W: 5, magnet_loss_status: 'experimental', magnet_loss_status_reason: 'One full turn.',
    total_loss_W: loss.total_loss_W + 5, shaft_power_W: loss.shaft_power_W - 5 };
  const eddyView = lossesView(withMagnetLoss, iron);
  const eddyRow = eddyView.rows.find((item) => item.key === 'magnets');
  assert.deepEqual([eddyRow.value, eddyRow.status, eddyRow.hint], ['5.00', 'experimental', 'One full turn.']);
  assert.equal(eddyView.totalW, loss.total_loss_W + 5);
  assert.match(eddyView.rows.find((item) => item.key === 'shaft').hint, /less iron, magnet and mechanical loss\.$/);
  assert.match(lossesView(loss, iron).rows.find((item) => item.key === 'shaft').hint, /less iron and mechanical loss\.$/);
  // Winding AC loss from the breakdown: its own row with the split, in the total, and named in the input power.
  const withAc = { ...loss, winding_ac_loss_W: 3, winding_skin_loss_W: 1, winding_proximity_loss_W: 2, winding_ac_loss_status: 'experimental',
    winding_ac_loss_status_reason: 'Round wire.', total_loss_W: loss.total_loss_W + 3, input_power_W: loss.input_power_W + 3 };
  const acView = lossesView(withAc, iron);
  const acRow = acView.rows.find((item) => item.key === 'winding_ac');
  assert.deepEqual([acRow.value, acRow.status, acRow.hint], ['3.00', 'experimental', 'Skin effect 1.00 W, proximity effect 2.00 W. Round wire.']);
  assert.equal(acView.totalW, loss.total_loss_W + 3);
  assert.match(acView.rows.find((item) => item.key === 'input').hint, /copper loss and winding AC loss\.$/);
  assert.doesNotMatch(acView.rows.find((item) => item.key === 'total').hint, /AC copper loss/);
  // An entered wire whose AC loss has no number: the efficiency stays, with a warning, and the sum is a subtotal.
  const refused = { ...loss, winding_ac_loss_W: null, winding_ac_loss_status: 'unavailable', winding_ac_loss_status_reason: 'Strands too thick.' };
  const wire = (wire_source) => ({ wire_source, status: 'qualified', status_reason: '' });
  const refusedView = lossesView(refused, iron, wire('specified'));
  assert.equal(refusedView.efficiency.text, lossesView(loss, iron).efficiency.text);
  assert.equal(refusedView.efficiencyWarning, 'This efficiency leaves out the winding’s AC loss, so it reads too high. Strands too thick.');
  assert.equal(refusedView.rows.find((item) => item.key === 'total').label, 'Known loss subtotal');
  // Without a wire nobody asked for this loss, and a run saved before it existed has no record of it.
  const noWire = { ...refused, winding_ac_loss_status_reason: NO_WIRE_REASON };
  for (const other of [lossesView(noWire, iron, wire('derived')), lossesView(noWire, iron), lossesView(loss, iron, wire('specified')), lossesView(withAc, iron, wire('specified'))]) {
    assert.equal(other.efficiencyWarning, null);
    assert.equal(other.rows.find((item) => item.key === 'total').label, 'Total loss');
  }
  // Magnets whose loss could not be calculated belong to the run too.
  const noMagnets = { ...loss, magnet_loss_W: null, magnet_loss_status: 'unavailable', magnet_loss_status_reason: 'The field could not be read.' };
  assert.equal(lossesView(noMagnets, iron).rows.find((item) => item.key === 'total').label, 'Known loss subtotal');
  assert.equal(lossesView({ ...noMagnets, magnet_loss_W: 2, magnet_loss_status: 'experimental' }, iron).rows.find((item) => item.key === 'total').label, 'Total loss');
}
// Largest-remainder rounding: the parts add up to the whole they are part of.
assert.deepEqual(roundShares([11.7, 79.1], 97), [12, 85], "the screenshot case: 13% + 85% used to show beside a 97% stator row");
assert.deepEqual(roundShares([2.62, 90.8, 0.0132, 0], 100), [3, 97, 0, 0]);
assert.deepEqual(roundShares([0, 0], 100), [0, 0]);
assert.equal(shareText(0, 0.0001), '<1%');
assert.equal(shareText(0, 0), '0%');
assert.ok(Math.abs(totalW - (copper + 50)) < 1e-9);
assert.ok(Math.abs(segments.reduce((sum, segment) => sum + segment.share, 0) - 1) < 1e-12);
assert.equal(segments[2].color, 'var(--loss-iron-hysteresis)');

// Without iron loss, efficiency is unavailable and says why.
const noIron = lossesView({ ...loss, iron_loss_W: null, iron_hysteresis_loss_W: null, iron_eddy_loss_W: null,
  iron_loss_status: 'unavailable', iron_loss_status_reason: 'Needs one full electrical cycle.',
  efficiency_pct: null, efficiency_status: 'unavailable', efficiency_status_reason: 'Efficiency needs the iron loss.' }, null);
assert.equal(noIron.efficiency.text, '—');
assert.equal(noIron.efficiency.status, 'unavailable');
assert.equal(noIron.rows.find((row) => row.key === 'iron').value, '—');
assert.match(noIron.rows.find((row) => row.key === 'iron').hint, /full electrical cycle/);
assert.equal(lossesView(null, null), null);

assert.deepEqual(formatPower(1234), { value: '1.23', unit: 'kW' });
assert.deepEqual(formatPower(2.527), { value: '2.53', unit: 'W' });
assert.deepEqual(formatPower(1400), { value: '1.40', unit: 'kW' });
assert.deepEqual(formatPower(0), { value: '0', unit: 'W' });
// The iron-loss map runs slate to pale steel: lighter is more loss.
assert.equal(densityColor(0), 'rgb(65, 82, 99)');
assert.equal(densityColor(1), 'rgb(218, 235, 247)');
assert.equal(densityColor(5), densityColor(1), 'values clamp to the scale');
assert.equal(rampColor(['#000000', '#ffffff'], 0.5), 'rgb(128, 128, 128)');
assert.deepEqual([...STEEL_RAMP], ['#415263', '#5d748b', '#7c99b2', '#a5c2d9', '#daebf7']);

// Copper loss per kilogram of stack copper: 12 slots × 40% of 100 mm² × 50 mm of copper = 0.215 kg.
const winding = { conductor: 'copper', copper_fill: 0.4, slot_area_mm2: 100, stack_length_mm: 50 };
const stackKg = 12 * 0.4 * 100e-6 * 0.05 * 8960;
assert.ok(Math.abs(stackCopperWPerKg({ ...loss, copper_active_loss_W: 10 }, winding, 12) - 10 / stackKg) < 1e-9);
assert.ok(Math.abs(stackCopperWPerKg({ ...loss, copper_active_loss_W: 10 }, { ...winding, conductor: 'aluminum' }, 12) - 10 / (stackKg * 2700 / 8960)) < 1e-9);
assert.equal(stackCopperWPerKg(loss, null, 12), null);
assert.equal(stackCopperWPerKg(loss, winding, 0), null);


// Public issue 143: efficiency, iron loss and copper loss each say whether they are qualified, and why.
assert.deepEqual(view.statuses.map((item) => [item.key, item.status]), [['efficiency', 'experimental'], ['iron', 'experimental'], ['copper', 'experimental']]);
assert.equal(view.statuses[0].reason, loss.efficiency_status_reason);
assert.equal(view.statuses[1].reason, loss.iron_loss_status_reason, 'the loss record reason when the iron record has none');
assert.equal(view.statuses[2].reason, PHASE_RESISTANCE_UNRECORDED_STATUS_REASON, 'a run stored before the winding carried a status');
assert.equal(view.rows.find((row) => row.key === 'copper').status, 'experimental', 'the copper row carries the badge');
const recorded = lossesView(loss, iron, { status: 'experimental', status_reason: 'As recorded.' });
assert.equal(recorded.statuses[2].reason, 'As recorded.');
const qualified = lossesView(loss, iron, { status: 'qualified', status_reason: PHASE_RESISTANCE_STATUS_REASON });
assert.deepEqual(qualified.statuses[2], { key: 'copper', label: 'Copper loss, from the phase resistance', status: 'qualified', reason: PHASE_RESISTANCE_STATUS_REASON });
assert.equal(qualified.rows.find((row) => row.key === 'copper').status, 'qualified', 'a qualified winding badges its copper loss');
assert.deepEqual(noIron.statuses.map((item) => item.key), ['efficiency', 'iron', 'copper'], 'unavailable outputs retain their explanation');

console.log('losses view: rows, efficiency status, bar segments, density scale and copper per kilogram pass');

assert.equal(noIron.rows.find(row => row.key === 'total').label, 'Known loss subtotal');
assert.match(noIron.statuses.find(row => row.key === 'iron').reason, /full electrical cycle/);
