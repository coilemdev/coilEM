import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

// The bench values Results shows beside a bundled motor are the ones its design file and
// docs/benchmarks/README.md quote, and the app opens on a motor that has them.
const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');
const source = await read('../src/public/publishedBenchmarks.ts');
const docs = await read('../../docs/benchmarks/README.md');
const examples = await read('../src/public/exampleDesigns.ts');
const profileStorage = await read('../src/public/profileStorage.ts');

const starter = examples.match(/STARTER_EXAMPLE_ID = '([^']+)'/)[1];
assert.ok(profileStorage.includes(`'example:${starter}'`), 'the starter shares its gallery example’s setup library');

const entries = [...source.matchAll(/exampleId: '([^']+)',\s*source: '([^']+)',\s*url: '([^']+)',\s*lineBackEmfPeakV: ([\d.]+),\s*torqueNm: ([\d.]+),/g)];
assert.equal(entries.length, 2);
assert.ok(entries.some(([, id]) => id === starter), 'the starter has published bench values');
const files = { 'joint-outrunner-36s40p': 'joint_outrunner_36s40p', 'drone-outrunner-36s40p-b': 'drone_outrunner_36s40p_b' };
for (const [, id, , url, volts, torque] of entries) {
  const { description } = JSON.parse(await read(`../src/public/examples/${files[id]}.coilem`));
  assert.ok(description.includes(`${volts} V peak`), `${id}: ${volts} V is the design file's value`);
  assert.ok(description.includes(`${torque} N·m at`), `${id}: ${torque} N·m is the design file's value`);
  for (const text of [url, `${volts} V`, `${torque} N·m`]) assert.ok(docs.includes(text), `${id}: the benchmarks page names ${text}`);
}

console.log(`published benchmarks: ok (${entries.length} motors)`);
