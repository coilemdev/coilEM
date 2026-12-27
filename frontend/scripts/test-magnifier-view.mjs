import assert from 'node:assert/strict';
import { importTypeScriptModule } from './import-typescript-module.mjs';

// The magnifier follows the pointer over the motor and rests on slot 1 anywhere
// else, so its panel is never empty (magnifierView.ts).
const { magnifierMotor, magnifierPoint, magnifierReachPx } = await importTypeScriptModule(new URL('../src/public/magnifierView.ts', import.meta.url));
const { DEFAULT_CONFIG } = await importTypeScriptModule(new URL('../src/public/model.ts', import.meta.url));

// An inner rotor is solid to its centre; slot 1 opens at the stator bore.
const inner = magnifierMotor(DEFAULT_CONFIG);
assert.deepEqual(inner, { innerMm: 0, outerMm: 100, gapMm: 59.5 });
// An outer rotor's hub is empty inside the stator, and its gap is outside the stator.
const outer = magnifierMotor({
  ...DEFAULT_CONFIG,
  rotor_layout: 'outer',
  stator: { ...DEFAULT_CONFIG.stator, OD_mm: 80, ID_mm: 50 },
  rotor: { ...DEFAULT_CONFIG.rotor, OD_mm: 100, ID_mm: 88, magnet_thickness_mm: 3 },
});
assert.deepEqual(outer, { innerMm: 25, outerMm: 50, gapMm: 40.5 });
assert.equal(magnifierMotor(null), null);
assert.equal(magnifierMotor({ ...DEFAULT_CONFIG, stator: { ...DEFAULT_CONFIG.stator, OD_mm: Number.NaN } }), null);

const placement = { x: 300, y: 200, pixelsPerMm: 2, rotationDeg: 0 };
const reach = magnifierReachPx(360, 240, 3);
assert.equal(reach, 20);
const at = (pointer, motor = outer, place = placement) => magnifierPoint(pointer, motor, place, reach);
const slotOne = { x: 381, y: 200, atPointer: false };
// Before the first hover, beside the motor and over an outer rotor's empty hub: slot 1.
assert.deepEqual(at(null), slotOne);
assert.deepEqual(at({ x: 5, y: 5 }), slotOne);
assert.deepEqual(at({ x: 300, y: 200 }), slotOne);
// On the motor, and just past either edge, it follows the pointer.
for (const x of [381, 300 + 100 + 19, 300 + 50 - 19]) assert.deepEqual(at({ x, y: 200 }), { x, y: 200, atPointer: true });
assert.deepEqual(at({ x: 300 + 100 + 21, y: 200 }), slotOne);
assert.deepEqual(at({ x: 300 + 50 - 21, y: 200 }), slotOne);
// An inner rotor has no empty hub.
assert.equal(at({ x: 300, y: 200 }, inner).atPointer, true);
// The sector view turns the motor clockwise on screen, and slot 1 with it.
const turned = at(null, outer, { ...placement, rotationDeg: -90 });
assert.ok(Math.abs(turned.x - 300) < 1e-9 && Math.abs(turned.y - 119) < 1e-9);
// Without a motor (the lessons' plots) it only follows the pointer.
assert.equal(at(null, null), null);
assert.deepEqual(at({ x: 5, y: 5 }, null), { x: 5, y: 5, atPointer: true });

console.log('Magnifier view: PASS');
