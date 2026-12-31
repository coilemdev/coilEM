import assert from 'node:assert/strict';

import { importTypeScriptModule } from './import-typescript-module.mjs';

const {
  EMPTY_PUBLIC_SOLVE_PROGRESS_BAR,
  PUBLIC_SOLVE_MESH_SHARE,
  nextPublicSolveProgressBar,
  nextPublicSolveRotorTurn,
  publicProgressSolvedPosition,
  withCarriedPublicSolveState,
  publicSolveMeshFraction,
  publicSolvePositionFraction,
} = await importTypeScriptModule(new URL('../src/public/solveProgress.ts', import.meta.url));

const event = (stage, position, total, solverDetail) => ({
  position, total, elapsed_s: 0, stage, ...(solverDetail ? { solver_detail: solverDetail } : {}),
});

function replay(stream, start = EMPTY_PUBLIC_SOLVE_PROGRESS_BAR) {
  let bar = start;
  return stream.map((progress) => {
    bar = nextPublicSolveProgressBar(bar, progress);
    return bar.percent;
  });
}

function assertMonotonic(shown, label) {
  for (let index = 1; index < shown.length; index += 1) {
    assert.ok(shown[index] >= shown[index - 1], `${label}: the bar never moves backwards (event ${index}: ${shown[index - 1]} -> ${shown[index]})`);
  }
}

// The event order of a Standard IPM 14p solve: 48 mesh ticks at position 0,
// timing events with stale or empty counts, interleaved loaded and no-load
// solves reported after meshing, then finalization with a different total (#53).
const stream = [event('Validating', 0, 1), event('starting', 0, 0)];
for (let mesh = 1; mesh <= 48; mesh += 1) stream.push(event('gmsh_mesh', 0, 97, { mesh_completed: mesh, mesh_total: 48 }));
stream.push(event('solver_timing', 0, 97, { timing_key: 'gmsh_mesh' }));
for (let position = 1; position <= 96; position += 1) {
  stream.push(event(position % 2 ? 'noload_sweep' : 'magneto2d_sweep', position, 97));
  if (position === 40) stream.push(event('magneto2d_sweep', 38, 97)); // a late, out-of-order report
}
stream.push(
  event('solver_timing', 96, 97, { timing_key: 'loaded_field_solve' }),
  event('magneto2d_sweep', 96, 97),
  event('magneto2d_complete', 49, 49),
  event('solver_timing', 0, 0, { timing_key: 'result_packaging' }),
  event('packaging_results', 49, 49),
  event('saving_run', 49, 49),
);
const shown = replay(stream);
assertMonotonic(shown, 'mesh-stage solve');
const meshEnd = stream.findIndex((progress) => progress.stage === 'solver_timing');
assert.equal(shown[0], 0, 'a new solve starts empty');
assert.ok(shown[2] > 0 && shown[2] < 2, 'the first mesh tick moves the bar a little');
assert.ok(Math.abs(shown[meshEnd - 1] - PUBLIC_SOLVE_MESH_SHARE * 100) < 1e-9, 'meshing fills its share');
assert.ok(shown[meshEnd + 1] > PUBLIC_SOLVE_MESH_SHARE * 100, 'the first field solve continues from meshing instead of dropping');
assert.equal(shown.at(-1), 100, 'finalizing holds the full bar');

// A solve without a mesh stage fills the whole bar from solve positions,
// instead of jumping to the mesh share on its first position.
const plain = replay([event('Validating', 0, 1), ...[1, 2, 3, 2, 4].map((position) => event('magneto2d_sweep', position, 4)), event('packaging_results', 4, 4)]);
assertMonotonic(plain, 'solve without mesh stage');
assert.equal(plain[1], 25, 'first of four positions is a quarter of the bar');
assert.equal(plain.at(-1), 100);

// Timing events and position 0 report no solve progress; only mesh events report meshes.
assert.equal(publicSolvePositionFraction(event('solver_timing', 0, 0)), null);
assert.equal(publicSolvePositionFraction(event('magneto2d_sweep', 0, 97)), null);
assert.equal(publicSolvePositionFraction(null), null);
assert.equal(publicSolveMeshFraction(event('gmsh_mesh', 0, 97, { mesh_completed: 12, mesh_total: 48 })), 0.25);
assert.equal(publicSolveMeshFraction(event('magneto2d_sweep', 3, 97)), null);

// The next solve, or a cleared progress, restarts the bar.
const done = { percent: 100, meshStage: true };
assert.deepEqual(nextPublicSolveProgressBar(done, event('Validating', 0, 1)), EMPTY_PUBLIC_SOLVE_PROGRESS_BAR);
assert.deepEqual(nextPublicSolveProgressBar(done, null), EMPTY_PUBLIC_SOLVE_PROGRESS_BAR);

// Completing the preview must leave room for the selected map and final save.
const mapped = replay([
  event('Validating', 0, 1),
  event('magneto2d_complete', 1, 1, { analysis_fraction: 0.05 }),
  event('torque_speed_map', 1, 29, { analysis_fraction: 0.08 }),
  event('torque_speed_map', 29, 29, { analysis_fraction: 0.95 }),
  event('saving_run', 29, 29),
]);
assertMonotonic(mapped, 'operating point followed by a map');
assert.equal(mapped[1], 5);
assert.equal(mapped[3], 95);
assert.equal(mapped.at(-1), 100);

console.log('solve progress checks passed (monotonic bar across meshing, solving and finalizing)');

// The viewport turns the rotor while meshing and holds it while the field is solved.
{
  const meshed = (ready, total) => event('gmsh_mesh', 0, 48, { mesh_completed: ready, mesh_total: total });
  const turn = (previous, progress) => nextPublicSolveRotorTurn(previous, progress, 360, 8);
  assert.equal(turn(null, null), null, 'no solve, no turn');
  assert.equal(turn(null, event('Validating', 0, 0)), null, 'validating shows the design as it is');
  assert.deepEqual(turn(null, event('starting', 0, 0)), { turnDeg: 0, phase: 'meshing', finished: false }, 'the solve is meshing from its first report, before any mesh is ready');
  const quarter = turn(null, meshed(12, 48));
  assert.deepEqual(quarter, { turnDeg: 22.5, phase: 'meshing', finished: false }, 'a quarter of the meshes is a quarter of the 90 degree sweep of an 8-pole motor');
  assert.equal(turn(quarter, event('solver_timing', 0, 0)), quarter, 'an event with no counts keeps the rotor and its phase');
  assert.equal(turn(quarter, meshed(6, 48)).turnDeg, 22.5, 'it never turns backwards');
  const whole = turn(quarter, meshed(48, 48));
  assert.equal(whole.turnDeg, 90, 'the last mesh completes the turn');
  const solving = turn(whole, event('magneto2d_sweep', 5, 48));
  assert.deepEqual(solving, { turnDeg: 90, phase: 'solving', finished: false }, 'the field solve holds the rotor where meshing left it');
  assert.equal(turn(solving, event('noload_sweep', 40, 48)).turnDeg, 90, 'and keeps holding it as positions are solved');
  assert.deepEqual(turn(null, event('magneto2d_sweep', 5, 48)), { turnDeg: 0, phase: 'solving', finished: false }, 'a solve that reports no meshing leaves the rotor as designed');
  const finished = turn(solving, event('magneto2d_complete', 48, 48));
  assert.equal(finished.finished, true, 'finalizing ends it');
  assert.equal(turn(finished, event('solver_timing', 3, 48)), finished, 'a late timing event does not start it again');
  assert.equal(turn(finished, event('Validating', 0, 0)), null, 'the next solve starts clean');
  assert.equal(turn(null, event('magneto2d_complete', 48, 48)), null, 'finalizing with nothing shown stays empty');
  assert.equal(turn(quarter, event('torque_speed_map', 3, 10, { analysis_fraction: 0.3 })), null, 'a map does not sweep the rotor once');
  assert.equal(nextPublicSolveRotorTurn(null, meshed(1, 4), 360, 0), null, 'no poles, no turn');
  assert.deepEqual(nextPublicSolveRotorTurn(null, meshed(4, 4), 60, 14), { turnDeg: 60 / 7, phase: 'meshing', finished: false }, 'the span is the electrical range over the pole pairs');
}

// Positions are solved while later meshes are still being made. Only the latest event of a burst is kept, so what the
// others said is carried along: how far meshing has got, and the newest solved position.
{
  const mesh = (ready, solved) => event('gmsh_mesh', solved, 97, { mesh_completed: ready, mesh_total: 48 });
  const mixed = [event('Validating', 0, 1), event('starting', 0, 0)];
  let solved = 0;
  for (let ready = 1; ready <= 48; ready += 1) {
    mixed.push(mesh(ready, solved));
    if (ready > 3) for (const stage of ['magneto2d_sweep', 'noload_sweep']) mixed.push(event(stage, solved += 1, 97));
  }
  while (solved < 96) mixed.push(event('magneto2d_sweep', solved += 1, 97));
  let kept = null;
  const carried = mixed.map((progress) => { kept = withCarriedPublicSolveState(kept, progress); return kept; });
  const bar = replay(carried);
  assertMonotonic(bar, 'meshes and solves side by side');
  const atMesh = (ready) => bar[mixed.findIndex((progress) => progress.solver_detail?.mesh_completed === ready)];
  assert.ok(atMesh(4) < 8, 'the first solved positions do not fill the mesh share');
  assert.ok(atMesh(25) > 45 && atMesh(25) < 55, 'half of the meshes and solves is half of the bar');
  assert.ok(atMesh(48) > 90 && atMesh(48) < 100, 'solves reported during meshing count too');

  let rotor = null;
  const phases = carried.map((progress) => { rotor = nextPublicSolveRotorTurn(rotor, progress, 360, 8); return rotor?.phase; });
  const lastMesh = mixed.findIndex((progress) => progress.solver_detail?.mesh_completed === 48);
  assert.deepEqual([...new Set(phases.slice(1, lastMesh + 1).slice(0, -1))], ['meshing'], 'the rotor turns on until the last mesh, without a stop for every solve');
  assert.equal(phases.at(-1), 'solving');
}

// A progress event names the stored field of a solved position, with the angle, torque and number of the same position.
{
  assert.equal(publicProgressSolvedPosition(null), null);
  assert.equal(publicProgressSolvedPosition(event('magneto2d_sweep', 1, 48)), null, 'most events name no field');
  const named = (id, detail) => ({ ...event('magneto2d_sweep', 9, 97, detail), angle_deg: 30, field_line_frame: { angle_deg: 30, field_frame_artifact: { artifact_id: id } } });
  assert.deepEqual(
    publicProgressSolvedPosition(named('abc', { stream_field_line_frame: true, field_position: 5, field_positions: 48, field_torque_Nm: 10.6 })),
    { artifactId: 'abc', angleDeg: 30, torqueNm: 10.6, position: 5, positions: 48 },
  );
  assert.equal(publicProgressSolvedPosition(named('abc', { field_position: 5, field_positions: 48 })).torqueNm, null, 'a run without torque shows none');
  assert.equal(publicProgressSolvedPosition(named('')), null, 'an empty id is no field');
  assert.equal(publicProgressSolvedPosition({ ...event('magneto2d_sweep', 1, 48), field_frame: { field_frame_artifact: {} } }), null);
  assert.equal(publicProgressSolvedPosition({ ...named('slim'), field_line_frame: { angle_deg: 285, field_frame_artifact: { artifact_id: 'slim' }, full_field_frame_artifact: { artifact_id: 'full' } } }).artifactId, 'full', 'the full field is the one to show');

  const plain = event('noload_sweep', 2, 97);
  assert.equal(withCarriedPublicSolveState(null, plain), plain, 'nothing to carry at the start');
  const first = withCarriedPublicSolveState(plain, named('first', { field_torque_Nm: 1 }));
  const later = withCarriedPublicSolveState(first, plain);
  assert.equal(later.solved_position.artifactId, 'first', 'later events carry it');
  assert.equal(later.stage, 'noload_sweep', 'and are otherwise themselves');
  const second = withCarriedPublicSolveState(later, named('second', { field_torque_Nm: 2 }));
  assert.deepEqual([second.solved_position.artifactId, second.solved_position.torqueNm], ['second', 2], 'the newest takes its place, with its own torque');
  assert.equal(withCarriedPublicSolveState(second, event('Validating', 0, 0)).solved_position, undefined, 'a new solve starts clean');
}
