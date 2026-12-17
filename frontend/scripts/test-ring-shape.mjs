import assert from 'node:assert/strict';
import * as THREE from 'three';
import { ringShape, slotStatorShapes, surfaceRotorShapes, windingWindow } from '../src/public/ringShape.ts';

// A solid disc is a valid end state while a model loads. An empty hole used to
// throw inside Earcut and unmount the workspace. Check actual triangulation.
for (const innerRadius of [0, 3]) {
  const geometry = new THREE.ExtrudeGeometry(ringShape(10, innerRadius), { depth: 1, bevelEnabled: false });
  const positions = geometry.attributes.position;
  assert.ok(positions.count > 0);
  assert.ok(Array.from(positions.array).every(Number.isFinite));
  let area = 0;
  for (let i = 0; i < positions.count; i += 3) {
    if ([0, 1, 2].every(j => Math.abs(positions.getZ(i + j)) < 1e-6)) {
      area += Math.abs((positions.getX(i + 1) - positions.getX(i)) * (positions.getY(i + 2) - positions.getY(i))
        - (positions.getY(i + 1) - positions.getY(i)) * (positions.getX(i + 2) - positions.getX(i))) / 2;
    }
  }
  assert.ok(Math.abs(area / (Math.PI * (100 - innerRadius ** 2)) - 1) < 0.03);
  geometry.dispose();
}
const steel = [[[0, -6], [12.5, -6], [12.5, 6], [0, 6], [0, -6]],
  [[2, -1], [2, 1], [4, 1], [4, -1], [2, -1]]];
const drawn = slotStatorShapes({ regions: [
  { region_type: 'stator_yoke', loops: steel },
  { region_type: 'stator_tooth', loops: [steel[0]] },
  { region_type: 'slot_1_(a+)', loops: [steel[1]] },
  { region_type: 'slot_1_(c−)', loops: [steel[1]] },
] });
assert.equal(drawn.steel.holes.length, 1);
assert.deepEqual(drawn.slots.map(s => [s.index, s.phase, s.direction]), [[0, 'A', '+'], [0, 'C', '-']]);
for (const shape of [drawn.steel, drawn.tooth, ...drawn.slots.map(s => s.shape)]) {
  const mesh = new THREE.ExtrudeGeometry(shape, { depth: 12, bevelEnabled: false });
  assert.ok(mesh.attributes.position.count > 0);
  assert.ok(Array.from(mesh.attributes.position.array).every(Number.isFinite));
  mesh.dispose();
}
// Combine both layers, keep conductors behind the shoe, and clear the
// rounded end of the slot. The outer rotor reverses its radial direction.
for (const outer of [false, true]) {
  const x = r => outer ? 40 - r : r;
  const contour = pts => pts.map(([r, y]) => new THREE.Vector2(x(r), y));
  const shoulder = x(17.7);
  const walls = [contour([[17, -1], [17, 1], [18.5, 1], [18.5, -1]]),
    contour([[18.5, -1], [18.5, 1], [20, 1], [20, -1]])];
  const bounds = windingWindow(walls, shoulder, outer);
  assert.equal(bounds.start, Math.min(shoulder, x(20)));
  assert.equal(bounds.end, Math.max(shoulder, x(20)));
  assert.equal(bounds.halfWidth, 1);
  const cap = Array.from({ length: 65 }, (_, i) => [19 + Math.sin(i * Math.PI / 64), Math.cos(i * Math.PI / 64)]);
  const round = windingWindow([contour([[17, -0.5], [17, 0.5], [17.7, 0.5], [17.7, 1],
    ...cap, [17.7, -1], [17.7, -0.5]])], shoulder, outer);
  assert.ok(round.halfWidth > 0.5 && round.halfWidth < 1);
  assert.ok(Math.hypot(x(outer ? round.start : round.end) - 19, round.halfWidth) <= 1.000001);
}
assert.equal(windingWindow([], 17, false), undefined);
const core = { region_type: 'rotor_core', loops: steel };
assert.equal(surfaceRotorShapes({ regions: [core] }), null);
for (const crown of [true, false]) {
  const edge = crown ? 13.7 : 15.5;
  const loop = [[12.5, -6], [edge, -6], [15.5, 0], [edge, 6], [12.5, 6], [12.5, -6]];
  const shapes = surfaceRotorShapes({ regions: [core, { region_type: 'magnet_n_0', loops: [loop] }] });
  assert.equal(shapes.steel.holes.length, 1);
  for (const [shape, expected] of [[shapes.steel, 146], [shapes.magnet, crown ? 25.2 : 36]]) {
    const mesh = new THREE.ExtrudeGeometry(shape, { depth: 40, bevelEnabled: false });
    const positions = mesh.attributes.position;
    const triangle = new THREE.Triangle();
    let area = 0;
    for (let i = 0; i < positions.count; i += 3) {
      if (![0, 1, 2].every(j => positions.getZ(i+j) === 40)) continue;
      triangle.a.fromBufferAttribute(positions, i);
      triangle.b.fromBufferAttribute(positions, i+1);
      triangle.c.fromBufferAttribute(positions, i+2);
      area += triangle.getArea();
    }
    assert.ok(Math.abs(area - expected) < 1e-5);
    mesh.dispose();
  }
}
console.log('3D rings: solid discs and annular holes triangulate without losing their area');
