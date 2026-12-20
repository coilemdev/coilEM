/**
 * Which elements of a mesh turn with the rotor.
 *
 * A mesh names each element by what it is, not by the side of the air gap it is
 * on. For steel, magnets and windings the name settles the side. For air cut
 * into iron it does not: a mesh names that `flux_barrier` on both sides. On a
 * rotor it is the lightening holes and the notches; on a stator drawn from a
 * lamination drawing it is the slot openings and the gap around each winding.
 * So an element with that name turns only where it lies on the rotor's side of
 * the air gap.
 */

/** The parts of a mesh this needs; a `MeshPreview` has them. */
export interface MeshRotorSideSource {
  nodes_mm: ReadonlyArray<readonly [number, number]>;
  triangles: ReadonlyArray<readonly [number, number, number]>;
  regions: ReadonlyArray<string>;
}

const ROTOR_NAME = /rotor|magnet|shaft|inter_pole_air|ipm_pocket|pocket_air|flux_barrier/i;
const STATOR_NAME = /stator/i;
/** Air cut into iron: the one name a mesh uses on both sides of the air gap. */
const EITHER_SIDE_NAME = /flux_barrier/i;
const AIR_GAP_NAME = /^air_?gap$/i;

/** Whether a region with this name turns with the rotor, going by the name alone. */
export function isRotorRegionName(regionType: string): boolean {
  // V-shape IPM pockets are separate dark clearance polygons named
  // `ipm_pocket_*`. They are cut into the rotor, so they must follow the
  // magnets during playback; leaving them stationary produces a second set of
  // "ghost" V outlines as soon as the rotor moves. The same holds for the
  // other air cut into a rotor: flux barriers, lightening holes and notches.
  return ROTOR_NAME.test(regionType) && !STATOR_NAME.test(regionType);
}

const NOT_ROTOR = 0;
const ROTOR = 1;
const EITHER_SIDE = 2;
const AIR_GAP = 3;

function nameSide(regionType: string): number {
  if (AIR_GAP_NAME.test(regionType)) return AIR_GAP;
  if (!isRotorRegionName(regionType)) return NOT_ROTOR;
  return EITHER_SIDE_NAME.test(regionType) ? EITHER_SIDE : ROTOR;
}

const rotorElementCache = new WeakMap<MeshRotorSideSource, Uint8Array>();

/** One entry per element: 1 where the element turns with the rotor, 0 where it stays. */
export function meshRotorElements(mesh: MeshRotorSideSource): Uint8Array {
  const cached = rotorElementCache.get(mesh);
  if (cached) return cached;
  const { nodes_mm: nodes, triangles, regions } = mesh;
  const rotor = new Uint8Array(triangles.length);
  const sideOfName = new Map<string, number>();
  const eitherSide: number[] = [];
  // Radial extent of the air-gap band, and of what is the rotor by its name alone.
  let gapInner = Infinity;
  let gapOuter = 0;
  let rotorInner = Infinity;
  let rotorOuter = 0;
  for (let index = 0; index < triangles.length; index += 1) {
    const name = regions[index] || 'mesh';
    let side = sideOfName.get(name);
    if (side === undefined) {
      side = nameSide(name);
      sideOfName.set(name, side);
    }
    if (side === NOT_ROTOR) continue;
    if (side === EITHER_SIDE) {
      eitherSide.push(index);
      continue;
    }
    for (const node of triangles[index]) {
      const radius = Math.hypot(nodes[node][0], nodes[node][1]);
      if (side === AIR_GAP) {
        gapInner = Math.min(gapInner, radius);
        gapOuter = Math.max(gapOuter, radius);
      } else {
        rotorInner = Math.min(rotorInner, radius);
        rotorOuter = Math.max(rotorOuter, radius);
      }
    }
    if (side === ROTOR) rotor[index] = 1;
  }
  if (eitherSide.length > 0) {
    // Without an air gap or a rotor to measure against, the name is all there is.
    const measurable = gapOuter > 0 && rotorOuter > 0;
    const gapRadius = (gapInner + gapOuter) / 2;
    const rotorIsInside = (rotorInner + rotorOuter) / 2 < gapRadius;
    for (const index of eitherSide) {
      if (!measurable) {
        rotor[index] = 1;
        continue;
      }
      const [a, b, c] = triangles[index];
      const radius = Math.hypot(
        (nodes[a][0] + nodes[b][0] + nodes[c][0]) / 3,
        (nodes[a][1] + nodes[b][1] + nodes[c][1]) / 3,
      );
      rotor[index] = (radius < gapRadius) === rotorIsInside ? 1 : 0;
    }
  }
  rotorElementCache.set(mesh, rotor);
  return rotor;
}
