/**
 * Tracing a winding through the Layout view: where a coil sits in its phase's
 * wiring, which slot sides are its two, what the Highlight control keeps lit,
 * where the leads come out, and the same winding as a table to wind from.
 *
 * The order of coils along a branch is the wiring's own (windingWiring.ts
 * branchesForPhase): slot order, a common way to connect them. The solver has no
 * branch topology, so everything here that depends on that order — a coil's
 * place, its path, the lead slots — is that reading, not something read back
 * from the model.
 */
import type { PublicWindingCoil, PublicWindingSlot } from './model';

export type WindingPhase = 'A' | 'B' | 'C';

/** Where a coil sits in the wiring the Layout view draws. */
export interface CoilPlace {
  phase: WindingPhase;
  /** 0-based branch of its phase. */
  branch: number;
  /** 1-based place along its branch, lead end first, out of `of`. */
  order: number;
  of: number;
  /** In the branch left over when the path count does not divide the coils. */
  leftover: boolean;
}

export interface WiringPhaseBranches<T extends { coil_index: number } = PublicWindingCoil> {
  phase: WindingPhase;
  branches: ReadonlyArray<ReadonlyArray<T>>;
}

/** Each coil's place, by coil_index, from the branches the wiring draws. */
export function coilPlaces(phases: ReadonlyArray<WiringPhaseBranches<{ coil_index: number }>>, pathCount: number): Map<number, CoilPlace> {
  const places = new Map<number, CoilPlace>();
  phases.forEach(({ phase, branches }) => {
    branches.forEach((branch, branchIndex) => {
      // A group beyond the requested count is the remainder of an uneven split.
      const leftover = branches.length > pathCount && branchIndex === branches.length - 1;
      branch.forEach((coil, index) => {
        places.set(coil.coil_index, { phase, branch: branchIndex, order: index + 1, of: branch.length, leftover });
      });
    });
  });
  return places;
}

/** A coil's two slot sides, as indices into the layout's list; null where it holds no such side. */
export interface CoilSides {
  go: number | null;
  back: number | null;
}

/**
 * Which two slot sides belong to each coil, by coil_index.
 *
 * The preview sends the coils with their slots but not their sides, so this
 * replays how backend/preview.py _derive_winding_coils paired them. A coil's go
 * side is the side in slot_in of its phase, layer and sense. Its return side is
 * the first side in slot_out of its phase and the opposite sense that no earlier
 * coil has taken: the side a distributed coil was paired with, and layer 1 of
 * the next slot for a tooth coil (backend/winding_utils.py
 * tooth_coil_slot_layer_assignments). A concentrated winding with one phase per
 * slot has no return side in the layout, and its coils keep the go side alone.
 */
export function coilSides(sides: readonly PublicWindingSlot[], coils: readonly PublicWindingCoil[]): Map<number, CoilSides> {
  const taken = new Set<number>();
  const take = (matches: (side: PublicWindingSlot) => boolean): number | null => {
    const index = sides.findIndex((side, sideIndex) => !taken.has(sideIndex) && matches(side));
    if (index < 0) return null;
    taken.add(index);
    return index;
  };
  const found = new Map<number, CoilSides>();
  // The go sides first: a tooth coil's return side shares its slot with the next
  // coil's go side, and may share its phase and sense too.
  const ordered = [...coils].sort((a, b) => a.coil_index - b.coil_index);
  const goSense = (coil: PublicWindingCoil) => (coil.polarity >= 0 ? 'in' : 'out');
  ordered.forEach((coil) => {
    const here = (side: PublicWindingSlot) => side.slot_index === coil.slot_in && side.phase === coil.phase && side.direction === goSense(coil);
    found.set(coil.coil_index, {
      go: take((side) => here(side) && side.layer === coil.layer) ?? take(here),
      back: null,
    });
  });
  ordered.forEach((coil) => {
    const backSense = goSense(coil) === 'in' ? 'out' : 'in';
    found.get(coil.coil_index)!.back = take((side) => (
      side.slot_index === coil.slot_out && side.phase === coil.phase && side.direction === backSense
    ));
  });
  return found;
}

/** The coil each slot side belongs to, in the layout's order; null for a side no coil holds. */
export function sideCoils(sides: readonly PublicWindingSlot[], coils: readonly PublicWindingCoil[]): Array<number | null> {
  const owners: Array<number | null> = sides.map(() => null);
  coilSides(sides, coils).forEach(({ go, back }, coilIndex) => {
    if (go !== null) owners[go] = coilIndex;
    if (back !== null) owners[back] = coilIndex;
  });
  return owners;
}

/** What the Highlight control keeps lit: a phase, one of its paths, or a single coil. */
export interface WindingHighlight {
  phase: WindingPhase | null;
  /** 0-based branch. */
  path: number | null;
  /** coil_index; a picked coil is lit alone, whatever the phase and path say. */
  coil: number | null;
}

export const NO_HIGHLIGHT: WindingHighlight = { phase: null, path: null, coil: null };

export function highlightActive(highlight: WindingHighlight): boolean {
  return highlight.phase !== null || highlight.path !== null || highlight.coil !== null;
}

/** The highlight with anything the winding no longer has taken out. */
export function validHighlight(highlight: WindingHighlight, places: ReadonlyMap<number, CoilPlace>, branchCount: number): WindingHighlight {
  return {
    phase: highlight.phase,
    path: highlight.path !== null && highlight.path < branchCount ? highlight.path : null,
    coil: highlight.coil !== null && places.has(highlight.coil) ? highlight.coil : null,
  };
}

export function coilLit(coil: { coil_index: number; phase: WindingPhase }, place: CoilPlace | undefined, highlight: WindingHighlight): boolean {
  if (highlight.coil !== null) return coil.coil_index === highlight.coil;
  if (highlight.phase !== null && coil.phase !== highlight.phase) return false;
  if (highlight.path !== null && place?.branch !== highlight.path) return false;
  return true;
}

/** A slot side no coil holds follows its phase, and is dark while a path or a coil is picked. */
export function looseSideLit(side: { phase: WindingPhase }, highlight: WindingHighlight): boolean {
  if (highlight.coil !== null || highlight.path !== null) return false;
  return highlight.phase === null || side.phase === highlight.phase;
}

/** Where a branch's lead goes in and where its far end comes out, as 0-based slots. */
export interface BranchEnds {
  phase: WindingPhase;
  branch: number;
  /** The go side of the branch's first coil. */
  leadSlot: number;
  /** The return side of its last coil: to the star point, or on to the next phase's lead. */
  tailSlot: number;
  leftover: boolean;
}

export function branchEnds(phases: ReadonlyArray<WiringPhaseBranches>, pathCount: number): BranchEnds[] {
  return phases.flatMap(({ phase, branches }) => branches.flatMap((branch, branchIndex) => {
    if (!branch.length) return [];
    return [{
      phase,
      branch: branchIndex,
      leadSlot: branch[0].slot_in,
      tailSlot: branch[branch.length - 1].slot_out,
      leftover: branches.length > pathCount && branchIndex === branches.length - 1,
    }];
  }));
}

export interface WindingTableRow {
  /** 1-based, as the ring's tooltips number coils. */
  coil: number;
  phase: WindingPhase;
  /** 1-based path, or "left over". */
  path: string;
  orderInPath: number;
  /** 1-based slots, as drawn. */
  goSlot: number;
  returnSlot: number;
  layer: number;
  turns: number;
  /** The go side's current for positive phase current. */
  goSideCurrent: 'out of page' | 'into page';
}

/**
 * The winding as rows to wind from: phase by phase, path by path, in series
 * order. `turnsOf` gives the turns of one coil of a phase.
 */
export function windingTable(
  phases: ReadonlyArray<WiringPhaseBranches>,
  pathCount: number,
  turnsOf: (phase: WindingPhase) => number,
): WindingTableRow[] {
  const places = coilPlaces(phases, pathCount);
  return phases.flatMap(({ phase, branches }) => branches.flatMap((branch) => branch.map((coil): WindingTableRow => {
    const place = places.get(coil.coil_index)!;
    return {
      coil: coil.coil_index + 1,
      phase,
      path: place.leftover ? 'left over' : String(place.branch + 1),
      orderInPath: place.order,
      goSlot: coil.slot_in + 1,
      returnSlot: coil.slot_out + 1,
      layer: coil.layer,
      turns: turnsOf(phase),
      // The solver drives an "in" side at +J, which is out of the x-y page.
      goSideCurrent: coil.polarity >= 0 ? 'out of page' : 'into page',
    };
  })));
}

const TABLE_COLUMNS = ['coil', 'phase', 'path', 'order_in_path', 'go_slot', 'return_slot', 'layer', 'turns', 'go_side_current'] as const;

/** Turns to at most two decimals, without trailing zeros. */
function trimmed(value: number): string {
  return String(Math.round(value * 100) / 100);
}

export function windingTableCsv(rows: readonly WindingTableRow[]): string {
  const lines = rows.map((row) => [
    row.coil,
    row.phase,
    row.path,
    row.orderInPath,
    row.goSlot,
    row.returnSlot,
    row.layer,
    trimmed(row.turns),
    row.goSideCurrent,
  ].join(','));
  return `${[TABLE_COLUMNS.join(','), ...lines].join('\n')}\n`;
}
