import assert from 'node:assert/strict';
import { importTypeScriptModule } from './import-typescript-module.mjs';

// The Layout view's dock: tracing a coil between the ring and the wiring, what
// Highlight keeps lit, the lead slots, the winding table, and the winding numbers.
const {
  NO_HIGHLIGHT,
  branchEnds,
  coilLit,
  coilPlaces,
  coilSides,
  highlightActive,
  looseSideLit,
  sideCoils,
  validHighlight,
  windingTable,
  windingTableCsv,
} = await importTypeScriptModule(new URL('../src/public/windingTrace.ts', import.meta.url));
const {
  evenPathCounts,
  formatSlotsPerPolePerPhase,
  pitchFactor,
  slotsPerPolePerPhase,
  windingFactorParts,
} = await importTypeScriptModule(new URL('../src/public/windingNumbers.ts', import.meta.url));
const { branchesForPhase } = await importTypeScriptModule(new URL('../src/public/windingWiring.ts', import.meta.url));

// Layouts and coils as backend/preview.py sends them (_generate_winding_layout and
// _derive_winding_coils), one per kind of winding. Sides: slot, phase, sense, layer.
// Coils: phase, polarity, slot_in, slot_out, layer. Slots are 0-based.
const FIXTURES = {
  "distributed 12s 2p, one layer, full pitch": {"slotCount":12,"poleCount":2,"kw":0.965926,"span":6.0,"kp":null,"sides":[[0,"A","i",1],[1,"A","i",1],[2,"C","o",1],[3,"C","o",1],[4,"B","i",1],[5,"B","i",1],[6,"A","o",1],[7,"A","o",1],[8,"C","i",1],[9,"C","i",1],[10,"B","o",1],[11,"B","o",1]],"coils":[["A",1,0,6,1],["A",1,1,7,1],["B",1,4,10,1],["B",1,5,11,1],["C",1,8,2,1],["C",1,9,3,1]]},
  "distributed 12s 2p, two layers, span 5": {"slotCount":12,"poleCount":2,"kw":0.933013,"span":5.0,"kp":0.9659258262890683,"sides":[[0,"A","i",1],[0,"A","i",2],[1,"A","i",1],[1,"C","o",2],[2,"C","o",1],[2,"C","o",2],[3,"C","o",1],[3,"B","i",2],[4,"B","i",1],[4,"B","i",2],[5,"B","i",1],[5,"A","o",2],[6,"A","o",1],[6,"A","o",2],[7,"A","o",1],[7,"C","i",2],[8,"C","i",1],[8,"C","i",2],[9,"C","i",1],[9,"B","o",2],[10,"B","o",1],[10,"B","o",2],[11,"B","o",1],[11,"A","i",2]],"coils":[["A",1,0,5,1],["A",1,0,7,2],["A",1,1,6,1],["B",1,3,10,2],["B",1,4,9,1],["B",1,4,11,2],["B",1,5,10,1],["C",1,7,2,2],["C",1,8,1,1],["C",1,8,3,2],["C",1,9,2,1],["A",1,11,6,2]]},
  "distributed 12s 4p, two layers, full pitch": {"slotCount":12,"poleCount":4,"kw":1.0,"span":3.0,"kp":null,"sides":[[0,"A","i",1],[0,"A","i",2],[1,"C","o",1],[1,"C","o",2],[2,"B","i",1],[2,"B","i",2],[3,"A","o",1],[3,"A","o",2],[4,"C","i",1],[4,"C","i",2],[5,"B","o",1],[5,"B","o",2],[6,"A","i",1],[6,"A","i",2],[7,"C","o",1],[7,"C","o",2],[8,"B","i",1],[8,"B","i",2],[9,"A","o",1],[9,"A","o",2],[10,"C","i",1],[10,"C","i",2],[11,"B","o",1],[11,"B","o",2]],"coils":[["A",1,0,3,1],["A",1,0,3,2],["B",1,2,5,1],["B",1,2,5,2],["C",1,4,7,1],["C",1,4,7,2],["A",1,6,9,1],["A",1,6,9,2],["B",1,8,11,1],["B",1,8,11,2],["C",1,10,1,1],["C",1,10,1,2]]},
  "tooth coils 12s 10p, all teeth": {"slotCount":12,"poleCount":10,"kw":0.933013,"span":1.0,"kp":null,"sides":[[0,"A","i",1],[0,"B","o",2],[1,"B","i",1],[1,"B","i",2],[2,"B","o",1],[2,"C","i",2],[3,"C","o",1],[3,"C","o",2],[4,"C","i",1],[4,"A","o",2],[5,"A","i",1],[5,"A","i",2],[6,"A","o",1],[6,"B","i",2],[7,"B","o",1],[7,"B","o",2],[8,"B","i",1],[8,"C","o",2],[9,"C","i",1],[9,"C","i",2],[10,"C","o",1],[10,"A","i",2],[11,"A","o",1],[11,"A","o",2]],"coils":[["B",-1,0,1,2],["B",1,1,2,2],["C",1,2,3,2],["C",-1,3,4,2],["A",-1,4,5,2],["A",1,5,6,2],["B",1,6,7,2],["B",-1,7,8,2],["C",-1,8,9,2],["C",1,9,10,2],["A",1,10,11,2],["A",-1,11,0,2]]},
  "tooth coils 12s 8p, alternate teeth": {"slotCount":12,"poleCount":8,"kw":0.866025,"span":1.0,"kp":null,"sides":[[0,"B","o",1],[1,"B","i",1],[2,"A","o",1],[3,"A","i",1],[4,"C","o",1],[5,"C","i",1],[6,"B","o",1],[7,"B","i",1],[8,"A","o",1],[9,"A","i",1],[10,"C","o",1],[11,"C","i",1]],"coils":[["B",-1,0,1,1],["A",-1,2,3,1],["C",-1,4,5,1],["B",-1,6,7,1],["A",-1,8,9,1],["C",-1,10,11,1]]},
  "concentrated 12s 4p, one phase per slot": {"slotCount":12,"poleCount":4,"kw":1.0,"span":3.0,"kp":null,"sides":[[0,"A","i",1],[1,"C","o",1],[2,"B","i",1],[3,"A","o",1],[4,"C","i",1],[5,"B","o",1],[6,"A","i",1],[7,"C","o",1],[8,"B","i",1],[9,"A","o",1],[10,"C","i",1],[11,"B","o",1]],"coils":[["A",1,0,1,1],["C",-1,1,2,1],["B",1,2,3,1],["A",-1,3,4,1],["C",1,4,5,1],["B",-1,5,6,1],["A",1,6,7,1],["C",-1,7,8,1],["B",1,8,9,1],["A",-1,9,10,1],["C",1,10,11,1],["B",-1,11,0,1]]},
};

const winding = (name) => {
  const fixture = FIXTURES[name];
  return {
    ...fixture,
    sides: fixture.sides.map(([slot_index, phase, sense, layer]) => ({ slot_index, phase, direction: sense === 'i' ? 'in' : 'out', layer })),
    coils: fixture.coils.map(([phase, polarity, slot_in, slot_out, layer], coil_index) => ({
      coil_index, phase, polarity, slot_in, slot_out, layer, tooth_wound: false,
    })),
  };
};
const phasesOf = (coils, pathCount) => ['A', 'B', 'C'].map((phase) => ({
  phase,
  branches: branchesForPhase(coils.filter((coil) => coil.phase === phase), pathCount),
}));
const near = (actual, expected, label) => assert.ok(Math.abs(actual - expected) < 1e-6, `${label}: ${actual} != ${expected}`);

// Every winding whose coils have two sides in the layout: each side belongs to
// one coil, and a coil's two sides are in its two slots, of its phase, in
// opposite senses, the go side in the sense its polarity gives.
for (const name of Object.keys(FIXTURES).filter((key) => !key.startsWith('concentrated'))) {
  const { sides, coils } = winding(name);
  const found = coilSides(sides, coils);
  const owners = sideCoils(sides, coils);
  assert.equal(found.size, coils.length, `${name}: every coil`);
  assert.ok(owners.every((owner) => owner !== null), `${name}: every side has a coil`);
  coils.forEach((coil) => {
    const { go, back } = found.get(coil.coil_index);
    assert.ok(go !== null && back !== null && go !== back, `${name} coil ${coil.coil_index}: two sides`);
    assert.equal(sides[go].slot_index, coil.slot_in, `${name} coil ${coil.coil_index}: go side in slot_in`);
    assert.equal(sides[back].slot_index, coil.slot_out, `${name} coil ${coil.coil_index}: return side in slot_out`);
    assert.equal(sides[go].phase, coil.phase);
    assert.equal(sides[back].phase, coil.phase);
    assert.equal(sides[go].direction, coil.polarity >= 0 ? 'in' : 'out', `${name} coil ${coil.coil_index}: go sense`);
    assert.notEqual(sides[go].direction, sides[back].direction, `${name} coil ${coil.coil_index}: opposite senses`);
    assert.equal(sides[go].layer, coil.layer, `${name} coil ${coil.coil_index}: go side in the coil's layer`);
    assert.equal(owners[go], coil.coil_index);
    assert.equal(owners[back], coil.coil_index);
  });
  assert.equal(new Set([...found.values()].flatMap(({ go, back }) => [go, back])).size, sides.length, `${name}: no side shared`);
}

// A short-pitched double layer: the return side is the one the backend paired,
// first come first served where two coils return to one slot.
{
  const { sides, coils } = winding('distributed 12s 2p, two layers, span 5');
  const found = coilSides(sides, coils);
  const back = (coilIndex) => {
    const side = sides[found.get(coilIndex).back];
    return [side.slot_index, side.layer];
  };
  assert.deepEqual(back(0), [5, 2]);
  assert.deepEqual(back(1), [7, 1]);
  assert.deepEqual(back(2), [6, 1]);
  assert.deepEqual(back(11), [6, 2]);
}
// Two coils in the same two slots, one a layer: each keeps its own layer's sides.
{
  const { sides, coils } = winding('distributed 12s 4p, two layers, full pitch');
  const found = coilSides(sides, coils);
  coils.forEach((coil) => {
    assert.equal(sides[found.get(coil.coil_index).go].layer, coil.layer);
    assert.equal(sides[found.get(coil.coil_index).back].layer, coil.layer);
  });
}
// A coil on every tooth: the go side is layer 2 of its own slot and the return
// side layer 1 of the next, even where the next coil's go side there has the same
// phase and sense.
{
  const { sides, coils } = winding('tooth coils 12s 10p, all teeth');
  const found = coilSides(sides, coils);
  coils.forEach((coil) => {
    assert.equal(sides[found.get(coil.coil_index).go].layer, 2);
    assert.equal(sides[found.get(coil.coil_index).back].layer, 1);
  });
}
// One phase per slot: the layout has one side a slot, so a coil keeps its go side alone.
{
  const { sides, coils } = winding('concentrated 12s 4p, one phase per slot');
  const found = coilSides(sides, coils);
  const owners = sideCoils(sides, coils);
  coils.forEach((coil) => {
    assert.equal(sides[found.get(coil.coil_index).go].slot_index, coil.slot_in);
    assert.equal(found.get(coil.coil_index).back, null);
  });
  assert.deepEqual(owners, coils.map((coil) => coil.coil_index));
}

// A coil's place: its branch, and its order along it. Phase A of the 12-slot
// 4-pole double layer has coils 0, 1, 6 and 7.
{
  const { coils } = winding('distributed 12s 4p, two layers, full pitch');
  const onePath = coilPlaces(phasesOf(coils, 1), 1);
  assert.deepEqual(onePath.get(0), { phase: 'A', branch: 0, order: 1, of: 4, leftover: false });
  assert.deepEqual(onePath.get(7), { phase: 'A', branch: 0, order: 4, of: 4, leftover: false });
  const twoPaths = coilPlaces(phasesOf(coils, 2), 2);
  assert.deepEqual(twoPaths.get(1), { phase: 'A', branch: 0, order: 2, of: 2, leftover: false });
  assert.deepEqual(twoPaths.get(6), { phase: 'A', branch: 1, order: 1, of: 2, leftover: false });
  assert.equal(twoPaths.size, coils.length);
  // Three paths do not divide four coils: the fourth coil is left over.
  const uneven = coilPlaces(phasesOf(coils, 3), 3);
  assert.equal(uneven.get(6).leftover, false);
  assert.deepEqual(uneven.get(7), { phase: 'A', branch: 3, order: 1, of: 1, leftover: true });

  // Highlight: a phase, one of its paths, or one coil alone.
  const lit = (coilIndex, highlight) => coilLit(coils[coilIndex], twoPaths.get(coilIndex), highlight);
  assert.equal(highlightActive(NO_HIGHLIGHT), false);
  assert.ok(coils.every((coil) => lit(coil.coil_index, NO_HIGHLIGHT)));
  assert.equal(lit(0, { phase: 'A', path: null, coil: null }), true);
  assert.equal(lit(2, { phase: 'A', path: null, coil: null }), false);
  assert.equal(lit(0, { phase: 'A', path: 1, coil: null }), false);
  assert.equal(lit(6, { phase: 'A', path: 1, coil: null }), true);
  // A path with no phase is that path of every phase.
  assert.equal(lit(8, { phase: null, path: 1, coil: null }), true);
  assert.equal(lit(2, { phase: null, path: 1, coil: null }), false);
  // A picked coil is lit alone, whatever the phase and path say.
  assert.equal(lit(2, { phase: 'A', path: 1, coil: 2 }), true);
  assert.equal(lit(6, { phase: 'A', path: 1, coil: 2 }), false);
  assert.equal(highlightActive({ phase: null, path: null, coil: 2 }), true);
  // A side no coil holds follows its phase, and is dark while a path or coil is picked.
  assert.equal(looseSideLit({ phase: 'B' }, NO_HIGHLIGHT), true);
  assert.equal(looseSideLit({ phase: 'B' }, { phase: 'A', path: null, coil: null }), false);
  assert.equal(looseSideLit({ phase: 'A' }, { phase: 'A', path: 0, coil: null }), false);
  assert.equal(looseSideLit({ phase: 'A' }, { phase: null, path: null, coil: 3 }), false);
  // A path or coil the winding no longer has drops out of the highlight.
  assert.deepEqual(validHighlight({ phase: 'B', path: 1, coil: 6 }, twoPaths, 2), { phase: 'B', path: 1, coil: 6 });
  assert.deepEqual(validHighlight({ phase: 'B', path: 2, coil: 40 }, twoPaths, 2), { phase: 'B', path: null, coil: null });

  // The lead goes in at the go side of a branch's first coil; its far end comes
  // out at the return side of its last.
  assert.deepEqual(branchEnds(phasesOf(coils, 2), 2).filter((end) => end.phase === 'A'), [
    { phase: 'A', branch: 0, leadSlot: 0, tailSlot: 3, leftover: false },
    { phase: 'A', branch: 1, leadSlot: 6, tailSlot: 9, leftover: false },
  ]);
  assert.equal(branchEnds(phasesOf(coils, 3), 3).filter((end) => end.leftover).length, 3);

  // The table: a row a coil, phase by phase, path by path, in series order, in
  // the 1-based numbers the drawings use.
  const rows = windingTable(phasesOf(coils, 2), 2, () => 5);
  assert.equal(rows.length, coils.length);
  assert.deepEqual(rows[0], { coil: 1, phase: 'A', path: '1', orderInPath: 1, goSlot: 1, returnSlot: 4, layer: 1, turns: 5, goSideCurrent: 'out of page' });
  assert.deepEqual(rows[3], { coil: 8, phase: 'A', path: '2', orderInPath: 2, goSlot: 7, returnSlot: 10, layer: 2, turns: 5, goSideCurrent: 'out of page' });
  assert.deepEqual(rows.map((row) => row.phase), [...'AAAABBBBCCCC']);
  const csv = windingTableCsv(rows);
  assert.equal(csv.split('\n')[0], 'coil,phase,path,order_in_path,go_slot,return_slot,layer,turns,go_side_current');
  assert.equal(csv.split('\n')[1], '1,A,1,1,1,4,1,5,out of page');
  assert.equal(csv.split('\n').length, coils.length + 2);
  assert.ok(csv.endsWith('\n'));
  assert.equal(windingTable(phasesOf(coils, 3), 3, () => 2.5).filter((row) => row.path === 'left over').length, 3);
  assert.match(windingTableCsv(windingTable(phasesOf(coils, 3), 3, () => 10 / 3)), /,3\.33,out of page/);
}
// A tooth coil wound the other way carries its go side into the page.
{
  const { coils } = winding('tooth coils 12s 8p, alternate teeth');
  const rows = windingTable(phasesOf(coils, 1), 1, () => 15);
  assert.ok(rows.every((row) => row.goSideCurrent === 'into page'));
  assert.deepEqual(rows.filter((row) => row.phase === 'A').map((row) => [row.goSlot, row.returnSlot]), [[3, 4], [9, 10]]);
}

// Slots per pole per phase.
assert.equal(slotsPerPolePerPhase(36, 6), 2);
assert.equal(slotsPerPolePerPhase(12, 8), 0.5);
near(slotsPerPolePerPhase(12, 10), 0.4, 'q of 12s10p');
assert.equal(slotsPerPolePerPhase(0, 6), null);
assert.equal(formatSlotsPerPolePerPhase(2), '2');
assert.equal(formatSlotsPerPolePerPhase(12 / 30), '0.4');
assert.equal(formatSlotsPerPolePerPhase(9 / 24), '0.375');
assert.equal(formatSlotsPerPolePerPhase(27 / 24), '1.125');

// The pitch factor: 1 at full pitch, the backend's own figure for a short pitch,
// and sin(pi p / Q) for a tooth coil.
near(pitchFactor(6, 12, 2), 1, 'full pitch');
near(pitchFactor(5, 12, 2), FIXTURES['distributed 12s 2p, two layers, span 5'].kp, 'span 5 of 6');
near(pitchFactor(1, 12, 10), Math.sin((75 * Math.PI) / 180), 'tooth coil 12s10p');
near(pitchFactor(1, 12, 8), Math.sin((60 * Math.PI) / 180), 'tooth coil 12s8p');
assert.equal(pitchFactor(1, 0, 8), 0);

// k_w = k_d x k_p for each kind of winding.
for (const [name, distribution, pitch] of [
  ['distributed 12s 2p, one layer, full pitch', 0.965926, 1],
  ['distributed 12s 2p, two layers, span 5', 0.965926, 0.965926],
  ['distributed 12s 4p, two layers, full pitch', 1, 1],
  ['tooth coils 12s 10p, all teeth', 0.965926, 0.965926],
  ['tooth coils 12s 8p, alternate teeth', 1, 0.866025],
  ['concentrated 12s 4p, one phase per slot', 1, 1],
]) {
  const { kw, span, kp, slotCount, poleCount } = FIXTURES[name];
  const parts = windingFactorParts(kw, span, slotCount, poleCount, kp);
  assert.ok(parts, `${name}: splits`);
  assert.ok(Math.abs(parts.distribution - distribution) < 2e-6, `${name}: k_d ${parts.distribution}`);
  assert.ok(Math.abs(parts.pitch - pitch) < 2e-6, `${name}: k_p ${parts.pitch}`);
  assert.ok(Math.abs(parts.distribution * parts.pitch - kw) < 2e-6, `${name}: k_d x k_p = k_w`);
}
// No split without a factor or a span, or where the parts would exceed 1.
assert.equal(windingFactorParts(null, 6, 12, 2), null);
assert.equal(windingFactorParts(0, 6, 12, 2), null);
assert.equal(windingFactorParts(0.9, null, 12, 2), null);
assert.equal(windingFactorParts(0.9, 0, 12, 2), null);
assert.equal(windingFactorParts(0.9, 1, 12, 2), null);
// The backend's pitch factor is used where it sends one.
near(windingFactorParts(0.8, 6, 12, 2, 0.9).pitch, 0.9, 'known pitch');

// Parallel-path counts that divide the coils per phase.
assert.deepEqual(evenPathCounts(6), [1, 2, 3, 6]);
assert.deepEqual(evenPathCounts(12), [1, 2, 3, 4, 6, 12]);
assert.deepEqual(evenPathCounts(2), [1, 2]);
assert.deepEqual(evenPathCounts(0), [1]);
assert.deepEqual(evenPathCounts(64), [1, 2, 4, 8, 16, 32]);

console.log('winding trace and numbers checks passed');
