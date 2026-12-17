import assert from 'node:assert/strict';
import { importTypeScriptModule } from './import-typescript-module.mjs';

// The Layout view's wiring: the three phases as chains of coils running down
// from their leads, joined at a star point (wye) or in a ring through the leads
// (delta). Side by side while that reads; one under another when it would not.
const {
  BRANCH_GAP,
  CAPTION_SPACE,
  CHAIN_DROP,
  COIL_GAP,
  COIL_H,
  COIL_W,
  COLUMNS_SCALE,
  DELTA_LANE_DROP,
  DELTA_LANE_GAP,
  FOLD_GAP,
  JOIN_DROP,
  MAX_SCALE,
  MIN_SCALE,
  NEUTRAL_DROP,
  NODE_Y,
  PHASE_GAP,
  SIDE_MARGIN,
  TURN_REACH,
  branchesForPhase,
  columnLengths,
  fitWiring,
  layoutWiring,
} = await importTypeScriptModule(new URL('../src/public/windingWiring.ts', import.meta.url));

const coils = (count) => Array.from({ length: count }, (_, index) => ({ slot_in: (index * 5) % count, id: index }));
const numbers = (path) => [...path.matchAll(/-?\d+(?:\.\d+)?/g)].map(Number);
/** The points a wire passes through: its "M x y" start, then each H / V / A step's end. */
const walk = (path) => {
  const values = numbers(path);
  let [x, y] = values;
  const points = [[x, y]];
  for (const step of path.matchAll(/([HVA])\s*([^HVAM]*)/g)) {
    const args = numbers(step[2]);
    if (step[1] === 'H') x = args[0];
    else if (step[1] === 'V') y = args[0];
    else [x, y] = args.slice(-2);
    points.push([x, y]);
  }
  return points;
};
const ends = (path) => {
  const points = walk(path);
  return { start: points[0], end: points[points.length - 1] };
};
/** The straight stretches of a wire, as [x1, y1, x2, y2] with x1 <= x2 and y1 <= y2. */
const segments = (path) => {
  const points = walk(path);
  return points.slice(1)
    .map(([x, y], index) => [Math.min(points[index][0], x), Math.min(points[index][1], y), Math.max(points[index][0], x), Math.max(points[index][1], y)])
    .filter(([x1, y1, x2, y2]) => (x1 === x2) !== (y1 === y2));
};
const near = (a, b, label) => assert.ok(Math.abs(a[0] - b[0]) < 1e-9 && Math.abs(a[1] - b[1]) < 1e-9, `${label}: ${a} != ${b}`);
/** True when an upright and a level stretch cross away from the ends of both. */
const crosses = (a, b) => {
  const upright = a[0] === a[2] ? a : b[0] === b[2] ? b : null;
  const level = a[1] === a[3] ? a : b[1] === b[3] ? b : null;
  if (!upright || !level || upright === level) return false;
  return upright[0] > level[0] && upright[0] < level[2] && level[1] > upright[1] && level[1] < upright[3];
};
/** True when a stretch passes through a coil's box, edges aside. */
const hitsCoil = (segment, coil) => {
  const [x1, y1, x2, y2] = segment;
  const left = coil.x - COIL_W / 2;
  return x2 > left && x1 < left + COIL_W && y2 > coil.y && y1 < coil.y + COIL_H;
};

// Branches split evenly in slot order; the remainder is left over; 1 path is one chain.
assert.deepEqual(branchesForPhase(coils(12), 1).map((branch) => branch.length), [12]);
assert.deepEqual(branchesForPhase(coils(12), 2).map((branch) => branch.length), [6, 6]);
assert.deepEqual(branchesForPhase(coils(14), 4).map((branch) => branch.length), [3, 3, 3, 3, 2]);
assert.deepEqual(branchesForPhase(coils(3), 4).map((branch) => branch.length), [1, 1, 1]);
assert.deepEqual(branchesForPhase(coils(6), 2)[0].map((coil) => coil.slot_in), [0, 1, 2]);

// A chain folds into an odd number of columns, as even as they go, longest first.
assert.deepEqual(columnLengths(4, 1), [4]);
assert.deepEqual(columnLengths(12, 3), [4, 4, 4]);
assert.deepEqual(columnLengths(13, 3), [5, 4, 4]);
assert.deepEqual(columnLengths(4, 3), [2, 1, 1]);
assert.deepEqual(columnLengths(2, 3), [2]);
assert.deepEqual(columnLengths(6, 9), [2, 1, 1, 1, 1]);
assert.deepEqual(columnLengths(12, 4), [4, 4, 4]);
assert.deepEqual(columnLengths(0, 3), []);
for (let count = 1; count <= 40; count += 1) {
  for (const folds of [1, 2, 3, 5, 7, 9]) {
    const lengths = columnLengths(count, folds);
    assert.equal(lengths.length % 2, 1, `${count} coils in ${folds}: an odd number of columns`);
    assert.ok(lengths.length <= folds, `${count} coils in ${folds}: no more columns than asked`);
    assert.equal(lengths.reduce((sum, length) => sum + length, 0), count, `${count} coils in ${folds}: every coil`);
    assert.ok(lengths.every((length, index) => index === 0 || length <= lengths[index - 1]), `${count} coils in ${folds}: longest first`);
    assert.ok(lengths[0] - lengths[lengths.length - 1] <= 1, `${count} coils in ${folds}: even`);
  }
}

/** Invariants every layout keeps, whatever its connection, arrangement and folds. */
function checkLayout(phaseBranches, connection, folds, arrangement, label) {
  const layout = layoutWiring(phaseBranches, connection, folds, arrangement);
  assert.equal(layout.connection, connection);
  assert.equal(layout.arrangement, arrangement);
  assert.equal(layout.phases.length, phaseBranches.length, `${label}: one layout per phase`);
  const allCoils = layout.phases.flatMap((phase) => phase.branches.flatMap((branch) => branch.coils));
  const inside = ([x, y], what) => assert.ok(x >= 0 && x <= layout.width && y >= 0 && y <= layout.height, `${label}: ${what} inside the drawing (${x}, ${y})`);

  layout.phases.forEach((phase, phaseIndex) => {
    const counts = phaseBranches[phaseIndex];
    assert.equal(phase.branches.length, counts.length, `${label}: one chain per branch`);
    phase.branches.forEach((branch, index) => {
      const name = `${label} phase ${phaseIndex + 1} branch ${index + 1}`;
      assert.equal(branch.coils.length, counts[index], `${name}: every coil placed`);
      assert.equal(branch.columns % 2, 1, `${name}: an odd number of columns`);
      // Down the first column, up the second, and so on.
      branch.coils.forEach((coil) => assert.equal(coil.direction, coil.column % 2 === 0 ? 1 : -1, `${name}: columns alternate`));
      near(ends(branch.leadIn).start, [branch.entryX, phase.nodeY], `${name}: starts at the node level`);
      near(ends(branch.leadOut).end, [branch.exitX, phase.joinY], `${name}: ends at the rejoin level`);
      if (branch.coils.length) {
        const first = branch.coils[0];
        const last = branch.coils[branch.coils.length - 1];
        assert.equal(first.row, 0, `${name}: starts at the top`);
        assert.equal(first.y, phase.nodeY + CHAIN_DROP, `${name}: the first coil hangs a drop below the node`);
        near(ends(branch.leadIn).end, [first.x, first.y], `${name}: lead into the top of the first coil`);
        assert.equal(last.direction, 1, `${name}: ends running down`);
        near(ends(branch.leadOut).start, [last.x, last.y + COIL_H], `${name}: lead out of the bottom of the last coil`);
        assert.equal(branch.entryX, first.x);
        assert.equal(branch.exitX, last.x);
        assert.ok(last.y + COIL_H < phase.joinY, `${name}: the chain ends above the rejoin level`);
      }
      // Each join leaves one coil's exit edge and arrives at the next coil's entry edge.
      branch.joins.forEach((join, joinIndex) => {
        const from = branch.coils[joinIndex];
        const to = branch.coils[joinIndex + 1];
        near(ends(join).start, [from.x, from.direction > 0 ? from.y + COIL_H : from.y], `${name} join ${joinIndex + 1}: leaves its coil`);
        if (from.column === to.column) {
          near(ends(join).end, [to.x, to.direction > 0 ? to.y : to.y + COIL_H], `${name} join ${joinIndex + 1}: reaches the next`);
          assert.equal(to.row, from.row + from.direction, `${name}: one row on`);
        } else {
          // A U-turn joins the same ends of two neighbours on one row: under a
          // column that ran down, over one that ran up.
          assert.equal(to.column, from.column + 1, `${name}: U-turns go to the next column`);
          assert.equal(to.row, from.row, `${name}: the next column starts beside the last coil`);
          const edge = from.direction > 0 ? from.y + COIL_H : from.y;
          near(ends(join).end, [to.x, edge], `${name} join ${joinIndex + 1}: reaches the next`);
          const ys = walk(join).map(([, y]) => y);
          const reach = from.direction > 0 ? Math.max(...ys) : Math.min(...ys);
          assert.equal(reach, edge + from.direction * TURN_REACH, `${name}: the U-turn runs just past the coils`);
          assert.ok(ys.every((y) => (from.direction > 0 ? y >= edge : y <= edge)), `${name}: the U-turn stays clear of its coils`);
          assert.ok(TURN_REACH < COIL_GAP, 'a U-turn fits in the gap between rows');
          assert.ok(reach > phase.nodeY && reach < phase.joinY, `${name}: U-turn between the node and rejoin levels`);
        }
      });
    });

    // The junctions: a lone chain needs none; several share a bus at each end.
    const entries = phase.branches.map((branch) => branch.entryX);
    const exits = phase.branches.map((branch) => branch.exitX);
    if (counts.length > 1) {
      assert.ok(phase.splitBus && phase.joinBus && phase.joinNode, `${label}: several chains share their ends`);
      assert.equal(phase.splitBus.y, phase.nodeY);
      assert.equal(phase.joinBus.y, phase.joinY);
      assert.ok(phase.splitBus.x1 <= Math.min(...entries, phase.node.x) && phase.splitBus.x2 >= Math.max(...entries, phase.node.x), `${label}: the split bus reaches every chain and the node`);
      assert.ok(phase.joinBus.x1 <= Math.min(...exits, phase.joinNode.x) && phase.joinBus.x2 >= Math.max(...exits, phase.joinNode.x), `${label}: the rejoin bus reaches every chain and the tail`);
      near(ends(phase.tail).start, [phase.joinNode.x, phase.joinY], `${label}: the tail leaves the rejoin bus`);
    } else {
      assert.equal(phase.splitBus, null);
      assert.equal(phase.joinBus, null);
      assert.equal(phase.joinNode, null);
      near(ends(phase.tail).start, [exits[0], phase.joinY], `${label}: the tail carries on from the chain`);
      assert.equal(phase.node.x, entries[0], `${label}: a lone chain hangs from its node`);
    }
    // The lead runs from the tag's edge to the node, and the current is written by the tag.
    near(ends(phase.lead).end, [phase.node.x, phase.node.y], `${label}: the lead reaches the node`);
    assert.equal(phase.node.y, phase.nodeY);
    inside([phase.tag.x, phase.tag.y], 'tag');
    inside([phase.current.x, phase.current.y], 'lead current');
    walk(phase.lead).forEach((point) => inside(point, 'lead'));
    walk(phase.tail).forEach((point) => inside(point, 'tail'));
  });

  // No two coils overlap, and all sit inside the drawing.
  for (let i = 0; i < allCoils.length; i += 1) {
    inside([allCoils[i].x - COIL_W / 2, allCoils[i].y], 'coil');
    inside([allCoils[i].x + COIL_W / 2, allCoils[i].y + COIL_H], 'coil');
    for (let j = i + 1; j < allCoils.length; j += 1) {
      const apart = Math.abs(allCoils[i].x - allCoils[j].x) >= COIL_W + FOLD_GAP || Math.abs(allCoils[i].y - allCoils[j].y) >= COIL_H + COIL_GAP;
      assert.ok(apart, `${label}: coils ${i + 1} and ${j + 1} overlap`);
    }
  }

  // The connection. A wye's tails all end on the star point's bar.
  const first = layout.phases[0];
  if (connection === 'wye') {
    assert.ok(layout.neutral && layout.neutralLabel, `${label}: a wye has a star point`);
    assert.equal(layout.neutralNodes.length, layout.phases.length);
    const { x1, y1, x2, y2 } = layout.neutral;
    assert.ok(x1 === x2 || y1 === y2, `${label}: the star point is one straight bar`);
    layout.phases.forEach((phase, index) => {
      const end = ends(phase.tail).end;
      near(end, [layout.neutralNodes[index].x, layout.neutralNodes[index].y], `${label}: tail ${index + 1} ends on the star point`);
      assert.ok(end[0] >= Math.min(x1, x2) && end[0] <= Math.max(x1, x2) && end[1] >= Math.min(y1, y2) && end[1] <= Math.max(y1, y2), `${label}: tail ${index + 1} on the bar`);
      assert.equal(phase.tailLabel, null, `${label}: a wye's tails carry no figure`);
    });
    inside([layout.neutralLabel.x, layout.neutralLabel.y], 'N');
  } else {
    // A delta's tail ends on the next phase's node, the last on the first's:
    // on the node itself or on the bus that is the same junction.
    assert.equal(layout.neutral, null);
    assert.equal(layout.neutralLabel, null);
    assert.deepEqual(layout.neutralNodes, []);
    layout.phases.forEach((phase, index) => {
      const next = layout.phases[(index + 1) % layout.phases.length];
      const [x, y] = ends(phase.tail).end;
      assert.equal(y, next.nodeY, `${label}: tail ${index + 1} ends at the next node's level`);
      const from = next.splitBus ? next.splitBus.x1 : next.node.x;
      const to = next.splitBus ? next.splitBus.x2 : next.node.x;
      assert.ok(x >= from && x <= to, `${label}: tail ${index + 1} ends on the next phase's node (${x} in ${from}..${to})`);
      assert.ok(phase.tailLabel, `${label}: a delta's tail carries its winding's current`);
      inside([phase.tailLabel.x, phase.tailLabel.y], 'tail current');
    });
  }
  assert.ok(first.node.y >= 0);
  inside([layout.caption.x, layout.caption.y + 11], 'caption');

  // No tail runs through a coil, and no wire crosses another away from their ends.
  const wires = layout.phases.flatMap((phase, index) => [
    { net: `tail ${index + 1}`, parts: segments(phase.tail) },
    { net: `lead ${index + 1}`, parts: segments(phase.lead) },
    ...phase.branches.flatMap((branch, branchIndex) => [branch.leadIn, branch.leadOut, ...branch.joins].map((path) => ({ net: `chain ${index + 1}.${branchIndex + 1}`, parts: segments(path) }))),
    ...[phase.splitBus, phase.joinBus].filter(Boolean).map((bus) => ({ net: `bus ${index + 1}`, parts: [[bus.x1, bus.y, bus.x2, bus.y]] })),
  ]);
  if (layout.neutral) {
    const { x1, y1, x2, y2 } = layout.neutral;
    wires.push({ net: 'star point', parts: [[Math.min(x1, x2), Math.min(y1, y2), Math.max(x1, x2), Math.max(y1, y2)]] });
  }
  wires.filter((wire) => wire.net.startsWith('tail') || wire.net.startsWith('lead') || wire.net === 'star point').forEach((wire) => {
    wire.parts.forEach((part) => allCoils.forEach((coil) => assert.ok(!hitsCoil(part, coil), `${label}: ${wire.net} runs through a coil`)));
  });
  for (let i = 0; i < wires.length; i += 1) {
    for (let j = i + 1; j < wires.length; j += 1) {
      wires[i].parts.forEach((a) => wires[j].parts.forEach((b) => {
        assert.ok(!crosses(a, b), `${label}: ${wires[i].net} crosses ${wires[j].net} (${a} x ${b})`);
      }));
    }
  }
  return layout;
}

// A 14-pole 12-slot outrunner, one path: four coils a phase, three columns side by side.
const outrunner = checkLayout([[4], [4], [4]], 'wye', 1, 'columns', '14p/12s wye');
assert.equal(outrunner.width, 2 * SIDE_MARGIN + 3 * COIL_W + 2 * PHASE_GAP);
assert.equal(outrunner.height, NODE_Y + CHAIN_DROP + 4 * (COIL_H + COIL_GAP) - COIL_GAP + JOIN_DROP + NEUTRAL_DROP + CAPTION_SPACE);
assert.equal(outrunner.folded, false);
assert.equal(outrunner.rows, 4);
assert.deepEqual(outrunner.phases[0].branches[0].coils.map((coil) => [coil.x, coil.y]), [[52, 82], [52, 114], [52, 146], [52, 178]]);
assert.deepEqual(outrunner.phases.map((phase) => phase.node.x), [52, 148, 244]);
// The star point is one level bar from the first tail to the last.
assert.deepEqual(outrunner.neutral, { x1: 52, y1: 238, x2: 244, y2: 238 });
// The same motor as a delta is the same chains with the ring under them.
const outrunnerDelta = checkLayout([[4], [4], [4]], 'delta', 1, 'columns', '14p/12s delta');
assert.equal(outrunnerDelta.width, outrunner.width);
assert.equal(outrunnerDelta.height, 214 + DELTA_LANE_DROP + DELTA_LANE_GAP + CAPTION_SPACE);
assert.deepEqual(outrunnerDelta.phases[0].branches, outrunner.phases[0].branches);
// A's tail rises in the gap before B and ends on B's node; C's goes round the left to A's.
assert.equal(outrunnerDelta.phases[0].tail, `M 52 214 V 228 H ${78 + PHASE_GAP / 2} V ${NODE_Y} H 148`);
assert.equal(outrunnerDelta.phases[2].tail, `M 244 214 V 240 H ${SIDE_MARGIN - PHASE_GAP / 2} V ${NODE_Y} H 52`);

// Two paths: the lead sits over the middle of its two chains, which share a bus at each end.
const twoPaths = checkLayout([[2, 2], [2, 2], [2, 2]], 'wye', 1, 'columns', '2 paths wye');
assert.equal(twoPaths.phases[0].node.x, SIDE_MARGIN + COIL_W + BRANCH_GAP / 2);
assert.deepEqual(twoPaths.phases[0].splitBus, { x1: 52, x2: 124, y: NODE_Y });
assert.deepEqual(twoPaths.phases[0].joinNode, { x: 88, y: twoPaths.phases[0].joinY });

// A long chain folded into three columns ends at the bottom of the third.
const folded = checkLayout([[12], [12], [12]], 'wye', 3, 'columns', '36 slots folded');
assert.equal(folded.folded, true);
assert.equal(folded.rows, 4);
assert.deepEqual(folded.phases[0].branches[0].coils.map((coil) => [coil.column, coil.row]), [
  [0, 0], [0, 1], [0, 2], [0, 3], [1, 3], [1, 2], [1, 1], [1, 0], [2, 0], [2, 1], [2, 2], [2, 3],
]);
assert.equal(folded.phases[0].node.x, folded.phases[0].branches[0].entryX);
assert.ok(folded.phases[0].branches[0].exitX > folded.phases[0].branches[0].entryX);

// One under another: leads down the left, the star point a rail down the right.
const stacked = checkLayout([[3, 3, 3, 3], [3, 3, 3, 3], [3, 3, 3, 3]], 'wye', 1, 'rows', '4 paths stacked');
assert.ok(stacked.neutral.x1 === stacked.neutral.x2 && stacked.neutral.x1 > Math.max(...stacked.phases.map((phase) => phase.right)));
assert.ok(stacked.phases.every((phase, index) => index === 0 || phase.nodeY > stacked.phases[index - 1].joinY), 'each phase below the one before');
assert.ok(stacked.phases.every((phase) => phase.tag.x < phase.left), 'tags left of the chains');
assert.ok(stacked.width < layoutWiring([[3, 3, 3, 3], [3, 3, 3, 3], [3, 3, 3, 3]], 'wye', 1, 'columns').width / 2, 'stacked is the narrower arrangement');

// A sweep over windings, connections, arrangements and folds keeps the invariants.
const windings = [
  [[1], [1], [1]],
  [[2], [2], [2]],
  [[4], [4], [4]],
  [[7], [7], [7]],
  [[12], [12], [12]],
  [[24], [24], [24]],
  [[2, 2], [2, 2], [2, 2]],
  [[6, 6], [6, 6], [6, 6]],
  [[1, 1, 1, 1], [1, 1, 1, 1], [1, 1, 1, 1]],
  [[3, 3, 3, 3], [3, 3, 3, 3], [3, 3, 3, 3]],
  [[3, 3, 3, 3, 2], [3, 3, 3, 3, 2], [3, 3, 3, 3, 2]],
  [[4], [3], [5]],
  [[0], [0], [0]],
];
for (const winding of windings) {
  for (const connection of ['wye', 'delta']) {
    for (const arrangement of ['columns', 'rows']) {
      for (const folds of [1, 3, 5, 9]) {
        checkLayout(winding, connection, folds, arrangement, `${winding.map((phase) => phase.join('+')).join(' | ')} ${connection} ${arrangement} x${folds}`);
      }
    }
  }
}

// An empty phase still draws its lead and its tail.
const empty = layoutWiring([[0], [0], [0]], 'wye');
assert.equal(empty.phases[0].branches[0].coils.length, 0);
near(ends(empty.phases[0].branches[0].leadOut).end, [empty.phases[0].branches[0].exitX, empty.phases[0].joinY], 'empty phase reaches the rejoin level');

// Fitting. Unmeasured: side by side, unfolded, at its own size.
const unmeasured = fitWiring([[4], [4], [4]], 'wye', null);
assert.equal(unmeasured.scale, 1);
assert.equal(unmeasured.layout.arrangement, 'columns');
assert.equal(unmeasured.layout.folded, false);
// A small drawing in a large panel grows only so far.
const roomy = fitWiring([[4], [4], [4]], 'wye', { width: 565, height: 560 });
assert.equal(roomy.scale, MAX_SCALE);
assert.equal(roomy.layout.arrangement, 'columns');
// A 12-coil chain in a tall panel stays one chain, scaled to the panel's height.
const tall = fitWiring([[12], [12], [12]], 'wye', { width: 565, height: 604 });
assert.equal(tall.layout.folded, false);
assert.equal(tall.layout.arrangement, 'columns');
assert.ok(Math.abs(tall.scale - 604 / tall.layout.height) < 1e-9);
// In a short wide panel it folds instead.
const short = fitWiring([[12], [12], [12]], 'wye', { width: 700, height: 300 });
assert.equal(short.layout.folded, true);
assert.equal(short.layout.arrangement, 'columns');
// A 24-coil chain folds even in a square panel.
assert.equal(fitWiring([[24], [24], [24]], 'wye', { width: 480, height: 480 }).layout.folded, true);
// Twelve chains side by side would be too small to read: the phases go one under another.
const many = fitWiring([[3, 3, 3, 3], [3, 3, 3, 3], [3, 3, 3, 3]], 'wye', { width: 565, height: 556 });
assert.equal(many.layout.arrangement, 'rows');
assert.ok(many.scale >= COLUMNS_SCALE);
assert.ok(many.layout.width * many.scale <= 565 + 1e-9 && many.layout.height * many.scale <= 556 + 1e-9);
// With the width for it, the same winding stays side by side.
assert.equal(fitWiring([[3, 3, 3, 3], [3, 3, 3, 3], [3, 3, 3, 3]], 'wye', { width: 1000, height: 556 }).layout.arrangement, 'columns');

// Too small a panel for any layout to show whole: the drawing scrolls, and it is
// the one that scrolls down only. A 12-coil chain in a narrow, short panel is
// three straight chains at the smallest scale, no wider than the panel.
const cramped = fitWiring([[12], [12], [12]], 'wye', { width: 277, height: 160 });
assert.equal(cramped.scale, MIN_SCALE);
assert.equal(cramped.layout.arrangement, 'columns');
assert.equal(cramped.layout.folded, false);
assert.ok(cramped.layout.width * cramped.scale <= 277);
assert.ok(cramped.layout.height * cramped.scale > 160);
// Wider than tall, the same winding folds to the shortest drawing that still fits the width.
const wideShort = fitWiring([[12], [12], [12]], 'wye', { width: 664, height: 165 });
assert.equal(wideShort.scale, MIN_SCALE);
assert.equal(wideShort.layout.arrangement, 'columns');
assert.equal(wideShort.layout.folded, true);
assert.ok(wideShort.layout.width * wideShort.scale <= 664);

// Whatever the panel, the scale keeps to its limits, a drawing that can fit does,
// side by side is kept whenever it shows large enough, and a drawing that has to
// scroll scrolls down only wherever some layout is narrow enough for that.
for (const winding of windings) {
  for (const connection of ['wye', 'delta']) {
    for (const [width, height] of [[277, 160], [300, 180], [360, 500], [425, 285], [488, 520], [565, 560], [692, 190], [900, 700], [1200, 300]]) {
      const label = `${winding.map((phase) => phase.join('+')).join(' | ')} ${connection} in ${width}x${height}`;
      const { layout, scale } = fitWiring(winding, connection, { width, height });
      assert.ok(scale >= MIN_SCALE && scale <= MAX_SCALE, `${label}: scale ${scale} within limits`);
      const candidates = ['columns', 'rows'].flatMap((arrangement) => [1, 3, 5, 7, 9].map((folds) => layoutWiring(winding, connection, folds, arrangement)));
      const fitOf = (candidate) => Math.min(MAX_SCALE, width / candidate.width, height / candidate.height);
      const sideBySide = Math.max(...candidates.filter((candidate) => candidate.arrangement === 'columns').map(fitOf));
      const best = Math.max(...candidates.map(fitOf));
      if (sideBySide >= COLUMNS_SCALE) assert.equal(layout.arrangement, 'columns', `${label}: side by side while it reads`);
      if (best >= MIN_SCALE) {
        // Something shows whole: the drawing fits, as large as any layout can show.
        assert.ok(layout.width * scale <= width + 1e-6 && layout.height * scale <= height + 1e-6, `${label}: fits its panel`);
        if (sideBySide < COLUMNS_SCALE) assert.ok(scale >= best - 1e-9, `${label}: as large as any layout shows`);
      } else {
        assert.equal(scale, MIN_SCALE, `${label}: a drawing that scrolls is at the smallest scale`);
        const narrow = candidates.filter((candidate) => candidate.width * MIN_SCALE <= width + 1e-9);
        if (narrow.length) {
          assert.ok(layout.width * scale <= width + 1e-6, `${label}: scrolls down only`);
          assert.ok(layout.height <= Math.min(...narrow.map((candidate) => candidate.height)) + 1e-9, `${label}: the shortest that fits the width`);
        }
      }
    }
  }
}

console.log('winding wiring checks passed');
