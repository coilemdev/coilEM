/**
 * Geometry for the Layout view's wiring diagram, in px: the three phase windings,
 * each a chain of coils running down from its lead, and the connection that
 * joins the three.
 *
 * A phase with parallel paths splits at its lead into that many chains and
 * rejoins under them. Under a wye the three tails meet at the star point; in a
 * delta each tail runs to the next phase's lead, and the last one back round to
 * the first, so every winding sits between two leads and no wire crosses another.
 *
 * The phases stand side by side as three columns. Where that would have to be
 * drawn too small to read, many paths in a narrow panel, they go one under
 * another instead, with the leads down the left and the connection down the right.
 *
 * A chain taller than the panel folds like a snake: down one column, up the
 * next, down the third. It always folds into an odd number of columns, so it
 * starts at the top and ends at the bottom whatever its length.
 */

export type WiringConnection = 'wye' | 'delta';
/** The phases side by side, or one under another. */
export type WiringArrangement = 'columns' | 'rows';

export const COIL_W = 52;
export const COIL_H = 20;
/** Between the coils of one column. */
export const COIL_GAP = 12;
/** Between the columns of a folded chain, the chains of one phase, and the phases side by side. */
export const FOLD_GAP = 16;
export const BRANCH_GAP = 20;
export const PHASE_GAP = 44;
export const SIDE_MARGIN = 26;
export const TAG_SIZE = 22;
/** Side by side: a lead's current, its tag under that, and the node its chains leave from. */
export const CURRENT_Y = 10;
export const TAG_Y = 16;
export const NODE_Y = 54;
/** From a phase's node down to its first coil; the drop carries the branch's current. */
export const CHAIN_DROP = 28;
/** Baseline of the labels beside that drop, below the node. */
export const LABEL_DROP = 17;
/** A delta tail's current is written this far above the wire it arrives on. */
export const TAIL_LABEL_LIFT = 4;
/** How far a fold's U-turn runs beyond the two coils it joins, and its corner radius. */
export const TURN_REACH = 9;
const TURN_RADIUS = 5;
/** From the lowest coil down to where a phase's chains rejoin. */
export const JOIN_DROP = 16;
/** Side by side: from there to the star point. */
export const NEUTRAL_DROP = 24;
/** Side by side: to the lane a delta's tails run along, and on to the lane that returns to the first lead. */
export const DELTA_LANE_DROP = 14;
export const DELTA_LANE_GAP = 12;
/** Room under the connection for its two-line caption. */
export const CAPTION_SPACE = 36;
/** One under another: the tags' centre line, where the chains start, and the first node. */
export const ROWS_TAG_X = 44;
export const ROWS_BLOCK_LEFT = 88;
export const ROWS_TOP = 30;
/** One under another: between a phase's rejoin level and the next phase's node. */
export const ROWS_GAP = 30;
/** One under another: from the chains out to the rail that joins the phases. */
export const RAIL_GAP = 26;
/** The drawing is scaled to its panel between these; smaller than that, it scrolls. */
export const MIN_SCALE = 0.75;
export const MAX_SCALE = 1.6;
/** Side by side is kept while it shows at least this large; above MIN_SCALE. */
export const COLUMNS_SCALE = 0.9;
/** The most columns a chain folds into. */
export const MAX_FOLDS = 9;

const ROW = COIL_H + COIL_GAP;
const COLUMN = COIL_W + FOLD_GAP;

/**
 * Coils split into `pathCount` branches, evenly, in slot order.
 *
 * The solver models parallel paths only as a divisor on branch current — it has no
 * branch topology — so this grouping is the conventional reading rather than
 * something read back from the model, and the view says so. When the count does not
 * divide the coils the remainder is left over, which is the case the caller warns
 * about.
 */
export function branchesForPhase<T extends { slot_in: number }>(coils: T[], pathCount: number): T[][] {
  const ordered = [...coils].sort((a, b) => a.slot_in - b.slot_in);
  const paths = Math.max(1, Math.floor(pathCount));
  if (paths <= 1 || ordered.length === 0) return [ordered];
  const per = Math.floor(ordered.length / paths);
  if (per < 1) return ordered.map((coil) => [coil]);
  const groups: T[][] = [];
  for (let index = 0; index < paths; index += 1) {
    groups.push(ordered.slice(index * per, (index + 1) * per));
  }
  const remainder = ordered.slice(paths * per);
  if (remainder.length) groups.push(remainder);
  return groups;
}

/**
 * A chain of `count` coils as at most `folds` columns: an odd number of them, as
 * even as they go and longest first, so a folded chain does not trail one coil.
 */
export function columnLengths(count: number, folds: number): number[] {
  if (count <= 0) return [];
  let columns = Math.max(1, Math.min(Math.floor(folds), count));
  if (columns % 2 === 0) columns -= 1;
  const base = Math.floor(count / columns);
  const extra = count % columns;
  return Array.from({ length: columns }, (_, column) => base + (column < extra ? 1 : 0));
}

export interface WiringPoint {
  x: number;
  y: number;
}

export interface WiringLabel extends WiringPoint {
  anchor: 'start' | 'middle' | 'end';
}

export interface WiringCoil {
  /** Centre line and top edge of the coil's box. */
  x: number;
  y: number;
  column: number;
  row: number;
  /** +1 where the column runs down, -1 where it runs up. */
  direction: 1 | -1;
}

export interface WiringBranch {
  /** In series order, lead end first. */
  coils: WiringCoil[];
  /** The join from each coil to the next: a jumper down a column, a U-turn at its end. */
  joins: string[];
  /** From the phase's node level into the first coil, and from the last coil to the rejoin level. */
  leadIn: string;
  leadOut: string;
  entryX: number;
  exitX: number;
  columns: number;
}

/** A level wire several chains share. */
export interface WiringBus {
  x1: number;
  x2: number;
  y: number;
}

export interface WiringPhase {
  left: number;
  right: number;
  /** The level the chains leave from and the level they rejoin on. */
  nodeY: number;
  joinY: number;
  /** Centre of the lead's tag, and where its current is written. */
  tag: WiringPoint;
  current: WiringLabel;
  /** Where the lead meets its chains; in a delta the phase before ends here too. */
  node: WiringPoint;
  /** Where the tail leaves the rejoin level when chains meet there; none for a lone chain. */
  joinNode: WiringPoint | null;
  branches: WiringBranch[];
  /** The junctions the phase's chains share; none for a lone chain. */
  splitBus: WiringBus | null;
  joinBus: WiringBus | null;
  /** From the tag to the node. */
  lead: string;
  /** From the rejoin level to the star point, or round to the next phase's node in a delta. */
  tail: string;
  /**
   * In a delta, where the tail's current is written as it arrives at the next
   * phase's node: a lead there joins two windings, and both figures show.
   */
  tailLabel: WiringLabel | null;
}

export interface WiringLayout {
  arrangement: WiringArrangement;
  connection: WiringConnection;
  width: number;
  height: number;
  phases: WiringPhase[];
  /** Most coils in any one column. */
  rows: number;
  folded: boolean;
  /** The star point: the bar the tails end on, where each meets it, and its N. A delta has none. */
  neutral: { x1: number; y1: number; x2: number; y2: number } | null;
  neutralNodes: WiringPoint[];
  neutralLabel: WiringLabel | null;
  /** Centre and first baseline of the connection's caption. */
  caption: WiringPoint;
}

/** A U-turn between the same ends of two neighbouring columns: under them, or over them. */
function uTurn(x1: number, x2: number, y: number, under: boolean): string {
  const r = TURN_RADIUS;
  const far = under ? y + TURN_REACH : y - TURN_REACH;
  const near = under ? far - r : far + r;
  const sweep = under ? 0 : 1;
  return [
    `M ${x1} ${y}`,
    `V ${near}`,
    `A ${r} ${r} 0 0 ${sweep} ${x1 + r} ${far}`,
    `H ${x2 - r}`,
    `A ${r} ${r} 0 0 ${sweep} ${x2} ${near}`,
    `V ${y}`,
  ].join(' ');
}

function layoutBranch(count: number, folds: number, left: number, nodeY: number, joinY: number): WiringBranch {
  const lengths = columnLengths(count, folds);
  const firstCoilY = nodeY + CHAIN_DROP;
  const coils: WiringCoil[] = [];
  // Each column starts on the row the last one ended on, so the U-turn joins neighbours.
  let row = 0;
  lengths.forEach((length, column) => {
    const direction = column % 2 === 0 ? 1 : -1;
    for (let index = 0; index < length; index += 1) {
      if (index > 0) row += direction;
      coils.push({ x: left + COIL_W / 2 + column * COLUMN, y: firstCoilY + row * ROW, column, row, direction });
    }
  });
  const joins = coils.slice(1).map((next, index) => {
    const coil = coils[index];
    if (coil.column === next.column) {
      return coil.direction > 0
        ? `M ${coil.x} ${coil.y + COIL_H} V ${next.y}`
        : `M ${coil.x} ${coil.y} V ${next.y + COIL_H}`;
    }
    // A column that ran down turns under its last coil; one that ran up, over it.
    return coil.direction > 0
      ? uTurn(coil.x, next.x, coil.y + COIL_H, true)
      : uTurn(coil.x, next.x, coil.y, false);
  });
  const entryX = left + COIL_W / 2;
  const last = coils.length ? coils[coils.length - 1] : undefined;
  const exitX = last ? last.x : entryX;
  return {
    coils,
    joins,
    leadIn: `M ${entryX} ${nodeY} V ${firstCoilY}`,
    leadOut: `M ${exitX} ${last ? last.y + COIL_H : firstCoilY} V ${joinY}`,
    entryX,
    exitX,
    columns: Math.max(1, lengths.length),
  };
}

/** One phase's chains from `left`, hanging from `nodeY`, with `rows` coils in the tallest column. */
function layoutChains(branchCounts: number[], folds: number, left: number, nodeY: number, rows: number) {
  const joinY = nodeY + CHAIN_DROP + rows * ROW - COIL_GAP + JOIN_DROP;
  let branchLeft = left;
  const branches = branchCounts.map((count) => {
    const branch = layoutBranch(count, folds, branchLeft, nodeY, joinY);
    branchLeft += branch.columns * COIL_W + (branch.columns - 1) * FOLD_GAP + BRANCH_GAP;
    return branch;
  });
  return { branches, right: branchLeft - BRANCH_GAP, joinY };
}

/**
 * Lay out the phases, each given as the coil counts of its branches, with every
 * chain folded into at most `folds` columns.
 */
export function layoutWiring(
  phaseBranches: number[][],
  connection: WiringConnection,
  folds = 1,
  arrangement: WiringArrangement = 'columns',
): WiringLayout {
  const counts = phaseBranches.map((branches) => (branches.length ? branches : [0]));
  const rows = Math.max(1, ...counts.flat().map((count) => columnLengths(count, folds)[0] ?? 0));
  const layout = arrangement === 'rows'
    ? layoutRows(counts, connection, folds, rows)
    : layoutColumns(counts, connection, folds, rows);
  return {
    arrangement,
    connection,
    rows,
    folded: layout.phases.some((phase) => phase.branches.some((branch) => branch.columns > 1)),
    ...layout,
  };
}

type Assembled = Pick<WiringLayout, 'width' | 'height' | 'phases' | 'neutral' | 'neutralNodes' | 'neutralLabel' | 'caption'>;

/** The phases side by side: leads along the top, the connection along the bottom. */
function layoutColumns(counts: number[][], connection: WiringConnection, folds: number, rows: number): Assembled {
  let nextLeft = SIDE_MARGIN;
  const phases = counts.map((branchCounts): WiringPhase => {
    const left = nextLeft;
    const { branches, right, joinY } = layoutChains(branchCounts, folds, left, NODE_Y, rows);
    nextLeft = right + PHASE_GAP;
    // A lone chain hangs straight from its lead; several share a lead over their middle.
    const lone = branches.length === 1;
    const middle = (left + right) / 2;
    const leadX = lone ? branches[0].entryX : middle;
    const tailX = lone ? branches[0].exitX : middle;
    const entries = branches.map((branch) => branch.entryX);
    const exits = branches.map((branch) => branch.exitX);
    return {
      left,
      right,
      nodeY: NODE_Y,
      joinY,
      tag: { x: leadX, y: TAG_Y + TAG_SIZE / 2 },
      current: { x: leadX, y: CURRENT_Y, anchor: 'middle' },
      node: { x: leadX, y: NODE_Y },
      joinNode: lone ? null : { x: tailX, y: joinY },
      branches,
      splitBus: lone ? null : { x1: Math.min(leadX, ...entries), x2: Math.max(leadX, ...entries), y: NODE_Y },
      joinBus: lone ? null : { x1: Math.min(tailX, ...exits), x2: Math.max(tailX, ...exits), y: joinY },
      lead: `M ${leadX} ${TAG_Y + TAG_SIZE} V ${NODE_Y}`,
      tail: '',
      tailLabel: null,
    };
  });

  const first = phases[0];
  const last = phases[phases.length - 1];
  const joinY = first.joinY;
  const tailX = (phase: WiringPhase) => phase.joinNode?.x ?? phase.branches[0].exitX;
  // Where a wire from the left reaches a phase's node: the near end of its bus.
  const nodeLeft = (phase: WiringPhase) => phase.splitBus?.x1 ?? phase.node.x;
  const centre = (first.left + last.right) / 2;
  if (connection === 'delta') {
    // Each tail runs along the lane to the gap before the next phase and up to
    // that phase's node. The last returns along a lower lane, round the left.
    const lane = joinY + DELTA_LANE_DROP;
    const returnLane = lane + DELTA_LANE_GAP;
    phases.forEach((phase, index) => {
      const next = phases[index + 1];
      const riserX = next ? phase.right + PHASE_GAP / 2 : first.left - PHASE_GAP / 2;
      const target = next ?? first;
      phase.tail = `M ${tailX(phase)} ${joinY} V ${next ? lane : returnLane} H ${riserX} V ${NODE_Y} H ${nodeLeft(target)}`;
      // Over the last stretch into the node, under the tag.
      phase.tailLabel = { x: (riserX + nodeLeft(target)) / 2, y: NODE_Y - TAIL_LABEL_LIFT, anchor: 'middle' };
    });
    return {
      width: last.right + SIDE_MARGIN,
      height: returnLane + CAPTION_SPACE,
      phases,
      neutral: null,
      neutralNodes: [],
      neutralLabel: null,
      caption: { x: centre, y: returnLane + 17 },
    };
  }
  const neutralY = joinY + NEUTRAL_DROP;
  phases.forEach((phase) => {
    phase.tail = `M ${tailX(phase)} ${joinY} V ${neutralY}`;
  });
  return {
    width: last.right + SIDE_MARGIN,
    height: neutralY + CAPTION_SPACE,
    phases,
    neutral: { x1: tailX(first), y1: neutralY, x2: tailX(last), y2: neutralY },
    neutralNodes: phases.map((phase) => ({ x: tailX(phase), y: neutralY })),
    neutralLabel: { x: tailX(last) + 9, y: neutralY + 3.5, anchor: 'start' },
    caption: { x: centre, y: neutralY + 17 },
  };
}

/** The phases one under another: leads down the left, the connection down the right. */
function layoutRows(counts: number[][], connection: WiringConnection, folds: number, rows: number): Assembled {
  let nextNodeY = ROWS_TOP;
  const phases = counts.map((branchCounts): WiringPhase => {
    const nodeY = nextNodeY;
    const { branches, right, joinY } = layoutChains(branchCounts, folds, ROWS_BLOCK_LEFT, nodeY, rows);
    nextNodeY = joinY + ROWS_GAP;
    const lone = branches.length === 1;
    const entries = branches.map((branch) => branch.entryX);
    const exits = branches.map((branch) => branch.exitX);
    // The lead comes in from the left, so the node is where the first chain leaves.
    // A wye's tail leaves the far end of the rejoin level; a delta's, the near end.
    const tailX = connection === 'delta' ? exits[0] : exits[exits.length - 1];
    return {
      left: ROWS_BLOCK_LEFT,
      right,
      nodeY,
      joinY,
      tag: { x: ROWS_TAG_X, y: nodeY },
      current: { x: ROWS_TAG_X, y: nodeY - TAG_SIZE / 2 - 5, anchor: 'middle' },
      node: { x: entries[0], y: nodeY },
      joinNode: lone ? null : { x: tailX, y: joinY },
      branches,
      splitBus: lone ? null : { x1: entries[0], x2: entries[entries.length - 1], y: nodeY },
      joinBus: lone ? null : { x1: Math.min(...exits), x2: Math.max(...exits), y: joinY },
      lead: `M ${ROWS_TAG_X + TAG_SIZE / 2} ${nodeY} H ${entries[0]}`,
      tail: '',
      tailLabel: null,
    };
  });

  const first = phases[0];
  const last = phases[phases.length - 1];
  const right = Math.max(...phases.map((phase) => phase.right));
  const railX = right + RAIL_GAP;
  const lastExit = (phase: WiringPhase) => phase.branches[phase.branches.length - 1].exitX;
  const caption = { x: (ROWS_BLOCK_LEFT + right) / 2, y: last.joinY + 20 };
  const size = { width: railX + SIDE_MARGIN, height: last.joinY + CAPTION_SPACE };
  if (connection === 'delta') {
    // Each tail drops to the node of the phase under it. The last runs out to
    // the rail and back up it to the first phase's node.
    phases.forEach((phase, index) => {
      const next = phases[index + 1];
      const from = phase.branches[0].exitX;
      if (!next) {
        const nodeRight = first.splitBus?.x2 ?? first.node.x;
        phase.tail = `M ${lastExit(phase)} ${phase.joinY} H ${railX} V ${first.nodeY} H ${nodeRight}`;
        phase.tailLabel = { x: (railX + nodeRight) / 2, y: first.nodeY - TAIL_LABEL_LIFT, anchor: 'middle' };
        return;
      }
      phase.tail = from === next.node.x
        ? `M ${from} ${phase.joinY} V ${next.nodeY}`
        : `M ${from} ${phase.joinY} V ${(phase.joinY + next.nodeY) / 2} H ${next.node.x} V ${next.nodeY}`;
      // Beside the drop, in the gap between the two phases.
      phase.tailLabel = { x: next.node.x + 5, y: next.nodeY - ROWS_GAP / 2 + 9, anchor: 'start' };
    });
    // The last phase's tail leaves the far end of its rejoin level, not the near one.
    if (last.joinNode) last.joinNode = { x: lastExit(last), y: last.joinY };
    return { ...size, phases, neutral: null, neutralNodes: [], neutralLabel: null, caption };
  }
  phases.forEach((phase) => {
    phase.tail = `M ${lastExit(phase)} ${phase.joinY} H ${railX}`;
  });
  return {
    ...size,
    phases,
    neutral: { x1: railX, y1: first.joinY, x2: railX, y2: last.joinY },
    neutralNodes: phases.map((phase) => ({ x: railX, y: phase.joinY })),
    neutralLabel: { x: railX + 9, y: (first.joinY + last.joinY) / 2 + 3.5, anchor: 'start' },
    caption,
  };
}

export interface FittedWiring {
  layout: WiringLayout;
  /** What the drawing is scaled by to fill its panel. */
  scale: number;
}

/**
 * The layout that shows largest in a panel `available` px in size.
 *
 * The phases stay side by side while that shows at a readable size, with the
 * chains folded where they are too tall for the panel. Smaller than that, the
 * phases go one under another if they show larger that way. Unmeasured, the
 * phases are side by side, unfolded, at their own size.
 *
 * Where nothing shows whole at the smallest readable scale, the drawing has to
 * scroll, and it is laid out to scroll down only where that is possible: of the
 * layouts no wider than the panel at that scale, the shortest.
 */
export function fitWiring(
  phaseBranches: number[][],
  connection: WiringConnection,
  available: { width: number; height: number } | null,
): FittedWiring {
  if (!available || !(available.width > 0) || !(available.height > 0)) {
    return { layout: layoutWiring(phaseBranches, connection, 1, 'columns'), scale: 1 };
  }
  const fitOf = (layout: WiringLayout) => Math.min(MAX_SCALE, available.width / layout.width, available.height / layout.height);
  const longest = Math.max(0, ...phaseBranches.flat());
  /** Every way to fold an arrangement, fewest columns first. */
  const layouts = (arrangement: WiringArrangement) => {
    const found = [layoutWiring(phaseBranches, connection, 1, arrangement)];
    for (let folds = 3; folds <= Math.min(MAX_FOLDS, longest); folds += 2) {
      found.push(layoutWiring(phaseBranches, connection, folds, arrangement));
    }
    return found;
  };
  // Fewer folds win a tie: a straight chain reads more easily than a folded one.
  const largest = (found: WiringLayout[]) => found.reduce(
    (best, layout) => (fitOf(layout) > best.fit + 1e-9 ? { layout, fit: fitOf(layout) } : best),
    { layout: found[0], fit: fitOf(found[0]) },
  );
  const columns = layouts('columns');
  let chosen = largest(columns);
  if (chosen.fit >= COLUMNS_SCALE) return { layout: chosen.layout, scale: chosen.fit };
  const rows = layouts('rows');
  const stacked = largest(rows);
  if (stacked.fit > chosen.fit + 1e-9) chosen = stacked;
  if (chosen.fit >= MIN_SCALE) return { layout: chosen.layout, scale: chosen.fit };
  // Side by side comes first, so it wins a tie in height.
  const narrow = [...columns, ...rows].filter((layout) => layout.width * MIN_SCALE <= available.width + 1e-9);
  if (!narrow.length) return { layout: chosen.layout, scale: MIN_SCALE };
  return {
    layout: narrow.reduce((best, layout) => (layout.height < best.height - 1e-9 ? layout : best)),
    scale: MIN_SCALE,
  };
}
