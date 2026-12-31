// The solved position that a running solve sends to the page (backend/field_frame_codec.py), read back to its lists.
// tests/test_compact_run_storage.py checks that these bytes are what the backend writes.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { importTypeScriptModule } from './import-typescript-module.mjs';

const { readCompactFieldFrame } = await importTypeScriptModule(new URL('../src/public/compactFieldFrame.ts', import.meta.url));
const example = JSON.parse(readFileSync(new URL('./compact-field-frame.json', import.meta.url), 'utf8'));
const bytes = Uint8Array.from(Buffer.from(example.base64, 'base64'));

assert.deepEqual(readCompactFieldFrame(bytes.buffer), example.frame);
assert.throws(() => readCompactFieldFrame(bytes.slice(0, -4).buffer), /not readable/, 'an array is cut off');
assert.throws(() => readCompactFieldFrame(Uint8Array.from([...bytes, 0]).buffer), /not readable/, 'something follows the arrays');
assert.throws(() => readCompactFieldFrame(new TextEncoder().encode('{"detail":"not found"}').buffer), /not readable/);
console.log('compact field frame checks passed');
