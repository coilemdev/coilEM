import assert from 'node:assert/strict';

import { importTypeScriptModule } from './import-typescript-module.mjs';

const {
  CANVAS_PATH_BYTE_LIMIT,
  CANVAS_PATH_BYTES_PER_POINT,
  MAX_PATH_EDGES,
  MAX_PATH_TRIANGLES,
  PathBatch,
  paintAsOnePath,
} = await importTypeScriptModule(new URL('../src/public/canvasPathBatch.ts', import.meta.url));

// A path stays under half of what the browser accepts.
assert.ok(MAX_PATH_TRIANGLES * 4 * CANVAS_PATH_BYTES_PER_POINT <= CANVAS_PATH_BYTE_LIMIT / 2);
assert.ok(MAX_PATH_EDGES * 2 * CANVAS_PATH_BYTES_PER_POINT <= CANVAS_PATH_BYTE_LIMIT / 2);

// A synthetic half-million triangle region exceeds Chromium's path limit.
const regionTriangles = 500_000;
assert.ok(regionTriangles * 4 * CANVAS_PATH_BYTES_PER_POINT > CANVAS_PATH_BYTE_LIMIT);
const batch = new PathBatch(MAX_PATH_TRIANGLES, () => ({ shapes: 0 }));
for (let index = 0; index < regionTriangles; index += 1) batch.next().shapes += 1;
assert.deepEqual(batch.paths.map((path) => path.shapes), [200_000, 200_000, 100_000]);

// A region of ordinary size is still one path, and a region with nothing in it none.
const small = new PathBatch(MAX_PATH_TRIANGLES, () => ({ shapes: 0 }));
for (let index = 0; index < 20_812; index += 1) small.next().shapes += 1;
assert.deepEqual(small.paths.map((path) => path.shapes), [20_812]);
assert.equal(new PathBatch(MAX_PATH_TRIANGLES, () => ({})).paths.length, 0);

// A path is opened only when a shape needs it: a full path is not followed by an empty one.
const full = new PathBatch(3, () => ({ shapes: 0 }));
for (let index = 0; index < 6; index += 1) full.next().shapes += 1;
assert.deepEqual(full.paths.map((path) => path.shapes), [3, 3]);

// A stand-in for a 2D context that records what is done to it.
function recordingContext(log, name) {
  const stack = [];
  const context = {
    canvas: { width: 300, height: 200 },
    globalAlpha: 1,
    globalCompositeOperation: 'source-over',
    transform: 'page',
    save() { stack.push([context.globalAlpha, context.transform]); },
    restore() { [context.globalAlpha, context.transform] = stack.pop(); },
    getTransform: () => context.transform,
    setTransform(...values) { context.transform = values.length === 1 ? values[0] : values.join(','); },
    fill(path) { log.push(`${name} fill ${path} alpha ${context.globalAlpha} ${context.globalCompositeOperation} at ${context.transform}`); },
    drawImage(image, x, y) { log.push(`${name} draw ${image.name} ${x},${y} alpha ${context.globalAlpha} at ${context.transform}`); },
  };
  return context;
}
const fillIt = (target, path) => target.fill(path);

// One path is painted straight onto the canvas at the opacity asked for, under whatever opacity is already set.
{
  const log = [];
  const context = recordingContext(log, 'canvas');
  context.globalAlpha = 0.5;
  paintAsOnePath(context, ['a'], 0.68, 'lighter', fillIt);
  assert.deepEqual(log, ['canvas fill a alpha 0.34 source-over at page']);
  assert.equal(context.globalAlpha, 0.5);
  paintAsOnePath(context, [], 0.68, 'lighter', fillIt);
  assert.equal(log.length, 1);
}

// Several paths are painted at full strength on a clear surface of the canvas's size, under the canvas's own
// transform, and the surface is drawn once, pixel for pixel, at the opacity asked for.
{
  const log = [];
  const surfaces = [];
  globalThis.OffscreenCanvas = class {
    constructor(width, height) {
      this.name = `surface ${width}x${height}`;
      this.context = recordingContext(log, 'surface');
      surfaces.push(this);
    }
    getContext() { return this.context; }
  };
  const context = recordingContext(log, 'canvas');
  paintAsOnePath(context, ['a', 'b', 'c'], 0.68, 'lighter', fillIt);
  assert.deepEqual(log, [
    'surface fill a alpha 1 lighter at page',
    'surface fill b alpha 1 lighter at page',
    'surface fill c alpha 1 lighter at page',
    'canvas draw surface 300x200 0,0 alpha 0.68 at 1,0,0,1,0,0',
  ]);
  assert.equal(surfaces.length, 1);
  assert.equal(context.globalAlpha, 1);
  assert.equal(context.transform, 'page');
  delete globalThis.OffscreenCanvas;
}

// With no surface to be had, the paths are still all painted.
{
  const log = [];
  paintAsOnePath(recordingContext(log, 'canvas'), ['a', 'b'], 0.42, 'source-over', fillIt);
  assert.deepEqual(log, ['canvas fill a alpha 0.42 source-over at page', 'canvas fill b alpha 0.42 source-over at page']);
}

console.log('canvas path batch tests passed');
