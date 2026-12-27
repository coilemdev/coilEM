// The solved elements a zoomed view draws while the field plays: reading the
// server's bytes (backend/field_frame_drawing.py), finding the elements in the
// window, thinning the field lines, and loading a loop's positions as a whole.
import assert from 'node:assert/strict';
import { drawingBytes } from './field-drawing-bytes.mjs';
import { importTypeScriptModule } from './import-typescript-module.mjs';

const {
  fieldDrawingBytes,
  fieldDrawingElementsInRect,
  prepareFieldDrawing,
  simplifyLine,
} = await importTypeScriptModule(new URL('../src/public/fieldDrawing.ts', import.meta.url));
const { FieldDrawingStore, fieldDrawingKey } = await importTypeScriptModule(new URL('../src/public/fieldDrawingStore.ts', import.meta.url));

// Four elements around the axis of a 20 mm square; one of them has no value.
const nodes = [[-10, -10], [10, -10], [10, 10], [-10, 10], [0, 0]];
const triangles = [[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]];
const line = Array.from({ length: 8 }, (_, index) => [-8 + index * 2, 1, -6 + index * 2, 1, 1.5]);
const square = { nodes, triangles, b: [0.5, 1, 1.5, NaN], bx: [0.3, 1, 0, NaN], by: [0.4, 0, -1.5, NaN], levels: [[], line] };
const drawing = prepareFieldDrawing(drawingBytes(square));
assert.deepEqual([...drawing.corners], triangles.flat());
assert.ok(drawing.corners instanceof Uint16Array, 'a mesh of few nodes keeps small indices');
assert.deepEqual(drawing.viewBox, [-10.5, -10.5, 21, 21]);
assert.ok(Math.abs(Math.hypot(drawing.bx[0], drawing.by[0]) - 0.5) < 1e-6);
assert.equal(drawing.directions, true);
assert.ok(Math.abs(drawing.maxRadius - Math.hypot(10, 10)) < 1e-5);
assert.equal(drawing.referenceT, 1, 'the strong |B| skips elements without a value');
// The straight line keeps its ends and its middle; the empty level draws nothing.
assert.deepEqual(drawing.layerStarts, [0, 1]);
assert.equal(drawing.lineStarts.length, 2);
assert.ok(drawing.linePoints.length / 2 <= 4);
assert.deepEqual([...drawing.lineBoxes], [-8, 1, 8, 1]);
assert.ok(fieldDrawingBytes(drawing) < 400);

const scalar = prepareFieldDrawing(drawingBytes({ ...square, bx: undefined, by: undefined }));
assert.equal(scalar.directions, false);
assert.equal(Math.hypot(scalar.bx[1], scalar.by[1]), 1, 'without directions the colour still comes from |B|');

const inside = (minX, minY, maxX, maxY) => fieldDrawingElementsInRect(drawing, { minX, minY, maxX, maxY });
assert.deepEqual(inside(2, -9, 3, -8), [0, 1], 'only the elements whose box meets the window');
assert.deepEqual(inside(-20, -20, 20, 20), [0, 1, 2, 3]);
assert.deepEqual(inside(11, 11, 12, 12), []);
const holed = prepareFieldDrawing(drawingBytes({ ...square, nodes: [[NaN, NaN], ...nodes.slice(1)] }));
assert.deepEqual(fieldDrawingElementsInRect(holed, { minX: -20, minY: -20, maxX: 20, maxY: 20 }), [1, 2]);

assert.throws(() => prepareFieldDrawing(new TextEncoder().encode('<!DOCTYPE html><title>not a drawing</title>').buffer), /not readable/);
assert.throws(() => prepareFieldDrawing(new ArrayBuffer(2)), /not readable/);
assert.throws(() => prepareFieldDrawing(drawingBytes({ ...square, schema: 'other' })), /unknown format/);

// A thinned circle stays within the tolerance everywhere and still closes.
const circle = Array.from({ length: 721 }, (_, index) => [30 * Math.cos((index * Math.PI) / 360), 30 * Math.sin((index * Math.PI) / 360)]);
const thinned = simplifyLine(circle, 0.01);
assert.ok(thinned.length < 250 && thinned.length > 100, `${thinned.length} points`);
assert.deepEqual([thinned[0], thinned.at(-1)], [circle[0], circle.at(-1)]);
thinned.slice(1).forEach(([x, y], index) => {
  const [px, py] = thinned[index];
  assert.ok(30 - Math.hypot((x + px) / 2, (y + py) / 2) <= 0.0101);
});

// A loop is ready once, when every position is loaded.
const urlOf = ({ artifactId, composition }) => `/${artifactId}?${composition}`;
class FakeWorker {
  static all = [];
  asked = [];
  terminated = false;
  constructor() { FakeWorker.all.push(this); }
  postMessage(message) { this.asked.push(message); }
  terminate() { this.terminated = true; }
  answer(reply = { drawing }) { this.onmessage({ data: { key: this.asked.shift().key, ...reply } }); }
}
const loopOf = (...ids) => ids.map((artifactId) => ({ artifactId, composition: 'frame' }));
function newStore(limit) {
  FakeWorker.all = [];
  const changes = [];
  return { changes, store: new FieldDrawingStore(urlOf, (ready) => changes.push(ready), () => new FakeWorker(), limit) };
}
const asked = () => FakeWorker.all.flatMap((worker) => worker.asked.map(({ key }) => key));
const busy = () => FakeWorker.all.find((worker) => worker.asked.length > 0);

{
  const { store, changes } = newStore();
  const loop = loopOf('a', 'b', 'c', 'd', 'e', 'f');
  store.setLoop(loop, false);
  assert.equal(FakeWorker.all.length, 0, 'a paused loop loads nothing');
  store.setLoop(loop, true);
  assert.equal(FakeWorker.all.length, 2);
  assert.deepEqual(asked().sort(), ['frame:a', 'frame:b', 'frame:c', 'frame:d'], 'two each, so the images keep loading');
  assert.deepEqual(FakeWorker.all[0].asked[0], { key: 'frame:a', url: '/a?frame' });
  for (let index = 0; index < 5; index += 1) busy().answer();
  assert.deepEqual(changes, [], 'five of six positions are not a loop');
  busy().answer();
  assert.deepEqual(changes, [true]);
  assert.ok(FakeWorker.all.every((worker) => worker.terminated), 'a loaded loop needs no workers');
  assert.equal(store.get(fieldDrawingKey(loop[3])), drawing);
  store.setLoop(loop, false);
  store.setLoop(loop, true);
  assert.deepEqual(changes, [true], 'pausing keeps the loop');
  assert.equal(FakeWorker.all.length, 2, 'and starts no worker');
  store.setLoop(loopOf('a', 'c', 'e'), true);
  assert.deepEqual(changes, [true], 'a coarser loop of the same positions is ready at once');
  assert.equal(store.get('frame:b'), null);
  store.setLoop(loopOf('x', 'y'), true);
  assert.deepEqual(changes, [true, false]);
  assert.equal(store.get('frame:a'), null, 'another result forgets the first');
  store.setLoop([], false);
  busy().answer();
  busy().answer();
  assert.equal(store.get('frame:x'), null, 'a late reply is dropped');
  store.dispose();
  assert.ok(FakeWorker.all.every((worker) => worker.terminated));
}
{
  const { store, changes } = newStore(fieldDrawingBytes(drawing) * 3);
  store.setLoop(loopOf('a', 'b', 'c', 'd'), true);
  busy().answer();
  while (busy()) busy().answer();
  assert.deepEqual(changes, [], 'a loop too large for memory is given up');
  assert.equal(store.get('frame:a'), null);
  store.setLoop(loopOf('a', 'c'), true);
  while (busy()) busy().answer();
  assert.deepEqual(changes, [true], 'a smaller one is tried');
}
{
  const { store, changes } = newStore();
  store.setLoop(loopOf('a', 'b', 'c', 'd', 'e', 'f'), true);
  busy().answer({ error: 'HTTP 404' });
  assert.equal(asked().length, 3, 'nothing more is asked for');
  assert.ok(FakeWorker.all.every((worker) => worker.terminated));
  while (busy()) busy().answer();
  assert.deepEqual(changes, []);
}
{
  const { store, changes } = newStore();
  store.setLoop(loopOf('a'), true);
  FakeWorker.all[0].onerror({ preventDefault() {} });
  assert.ok(FakeWorker.all[0].terminated);
  assert.deepEqual(changes, []);
}
{
  const changes = [];
  const blocked = new FieldDrawingStore(urlOf, (ready) => changes.push(ready), () => { throw new Error('Worker blocked'); });
  blocked.setLoop(loopOf('a', 'b'), true);
  assert.deepEqual(changes, []);
}
console.log('field drawing tests passed');
