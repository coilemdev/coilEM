import assert from 'node:assert/strict';

import { importTypeScriptModule } from './import-typescript-module.mjs';

// What a running solve draws of its torque and back EMF. Positions are solved
// side by side, so they arrive in any order (liveSolveCurves.ts).
const { EMPTY_LIVE_SOLVE_CURVES, liveSamplesAreNeighbors, withLiveSolveProgress } = await importTypeScriptModule(new URL('../src/public/liveSolveCurves.ts', import.meta.url));

const event = (stage, extra) => ({ position: 1, total: 97, elapsed_s: 1, stage, ...extra });
const grid = { positions: 48, first_angle_deg: 0, last_angle_deg: 352.5 };
const loaded = (index, torque) => event('magneto2d_sweep', { angle_deg: index * 7.5, torque_Nm: torque, solver_detail: { torque_curve: { ...grid, index } } });
const noLoad = (index, samples) => event('noload_sweep', { angle_deg: index * 7.5, torque_Nm: 0,
  solver_detail: { back_emf_curve: { ...grid, samples: samples.map(([at, ...phases]) => ({ index: at, angle_deg: at * 7.5, phase_V: phases })) } } });
const after = (events) => events.reduce(withLiveSolveProgress, EMPTY_LIVE_SOLVE_CURVES);

const solving = after([loaded(3, 10.3), loaded(0, 10), loaded(1, 10.1)]);
assert.deepEqual(solving.torque.samples.map(({ position, angleDeg, values }) => [position, angleDeg, ...values]), [[0, 0, 10], [1, 7.5, 10.1], [3, 22.5, 10.3]], 'in the order of the angle');
assert.deepEqual([solving.torque.newest.angleDeg, solving.torque.newest.values[0]], [7.5, 10.1], 'the newest is the last to arrive, not the furthest');
assert.deepEqual(solving.torque.axisDeg, [0, 352.5], 'the axis is the whole sweep from the first position');
assert.deepEqual(solving.torque.samples.slice(1).map((sample, index) => liveSamplesAreNeighbors(solving.torque.samples[index].position, sample.position)), [true, false], 'position 2 is still to come');

// A solve without current reports 0 N·m at an angle of the loaded sweep; that is no torque of this motor.
const withBackEmf = after([loaded(1, 10.1), noLoad(1, []), noLoad(3, [[2, 1, -2, 1]])]);
assert.deepEqual(withBackEmf.torque.samples.map((sample) => sample.values[0]), [10.1]);
assert.deepEqual(withBackEmf.backEmf.samples, [{ position: 2, angleDeg: 15, values: [1, -2, 1] }], 'a value appears with the second of its neighbors');
assert.deepEqual(after([noLoad(1, [])]).backEmf, { samples: [], newest: null, axisDeg: [0, 352.5] });

// Other solvers name no positions and send their voltages with the torque.
const plain = after([event('torque_sweep', { angle_deg: 0, torque_Nm: 5, phase_a_V: 1, phase_b_V: 2, phase_c_V: 3 }), event('torque_sweep', { angle_deg: 30, torque_Nm: 6 })]);
assert.deepEqual(plain.torque.samples.map((sample) => sample.values[0]), [5, 6]);
assert.deepEqual(plain.backEmf.samples.map((sample) => sample.values), [[1, 2, 3]]);
assert.equal(plain.torque.axisDeg, null);
assert.ok(liveSamplesAreNeighbors(null, null), 'without numbers the curve has no gaps');

// Events without a solved position change nothing, so the page has nothing to draw again.
for (const quiet of [event('gmsh_mesh', { solver_detail: { mesh_completed: 1, mesh_total: 48 } }), event('magneto2d_sweep', { torque_Nm: 0 }), event('magneto2d_sweep', { angle_deg: 7.5, field_line_frame: {} }), event('magneto2d_sweep', { angle_deg: 7.5, torque_Nm: null })]) {
  assert.equal(withLiveSolveProgress(solving, quiet), solving, JSON.stringify(quiet));
}
assert.deepEqual(after([loaded(0, 1), loaded(0, 2)]).torque.samples.map((sample) => sample.values[0]), [2], 'one value per position');

console.log('Live solve curves: PASS');
