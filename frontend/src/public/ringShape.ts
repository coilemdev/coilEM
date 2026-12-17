import type { GeometryPreview } from './model';
import * as THREE from 'three';

const path = (loop: Array<[number, number]>) => loop.map(([x, y]) => new THREE.Vector2(x, y));

export function ringShape(outerRadius: number, innerRadius: number): THREE.Shape {
  const shape = new THREE.Shape();
  shape.absarc(0, 0, outerRadius, 0, Math.PI * 2, false);
  // A zero-radius path collapses to an empty contour and crashes Earcut.
  if (innerRadius > 0) {
    const hole = new THREE.Path();
    hole.absarc(0, 0, innerRadius, 0, Math.PI * 2, true);
    shape.holes.push(hole);
  }
  return shape;
}

// Fit the straight conductors behind the shoe. Slot zero lies on +X, so
// horizontal cuts through its combined layers give the radial limits. Intersect
// successive cuts to keep the bundle inside tapered flanks and rounded ends.
export function windingWindow(contours: THREE.Vector2[][], shoulder: number, outer: boolean) {
  const points = contours.flat();
  if (!points.length) return undefined;
  const half = Math.max(...points.map(p => p.y));
  const cuts = new Set(points.map(p => p.y).filter(y => y > 0));
  for (let i = 1; i <= 48; i++) cuts.add(half * i / 48);
  let start = outer ? 0 : shoulder;
  let end = outer ? shoulder : Infinity;
  let area = 0;
  let best;
  // Include the centreline, avoiding edges coincident with a layer split.
  for (const y of [0, ...Array.from(cuts).sort((a, b) => a - b)]) {
    const slice = Math.max(1e-8, y - 1e-8);
    let lo = Infinity;
    let hi = -Infinity;
    for (const loop of contours) {
      let a = loop[loop.length - 1];
      for (const b of loop) {
        if ((a.y > slice) !== (b.y > slice)) {
          const x = a.x + (b.x - a.x) * (slice - a.y) / (b.y - a.y);
          lo = Math.min(lo, x);
          hi = Math.max(hi, x);
        }
        a = b;
      }
    }
    start = Math.max(start, lo);
    end = Math.min(end, hi);
    if (end <= start) break;
    if ((end - start) * y > area) {
      best = { start, end, halfWidth: y };
      area = (end - start) * y;
    }
  }
  return best;
}

// The preview puts tooth zero at half a pitch. Slot layer contours are
// already rotated into their final positions, including side-by-side splits.
export function slotStatorShapes(preview: GeometryPreview) {
  const yoke = preview.regions.find(r => r.region_type === 'stator_yoke')?.loops;
  const tooth = preview.regions.find(r => r.region_type === 'stator_tooth')?.loops?.[0];
  if (!yoke?.[0]?.length || !tooth?.length) return null;
  const steel = new THREE.Shape(path(yoke[0]));
  for (const hole of yoke.slice(1)) steel.holes.push(new THREE.Path(path(hole)));
  const slots = preview.regions.flatMap(region => {
    const match = /^slot_(\d+)_\(([abc])([+−-])\)$/.exec(region.region_type);
    if (!match || !region.loops?.[0]?.length) return [];
    return [{
      index: Number(match[1]) - 1,
      phase: match[2].toUpperCase() as 'A' | 'B' | 'C',
      direction: match[3] === '+' ? '+' as const : '-' as const,
      shape: new THREE.Shape(path(region.loops[0])),
    }];
  });
  return { steel, tooth: new THREE.Shape(path(tooth)), slots };
}

// The preview contours are in motor coordinates (mm), with the first pole on +X.
// Preserve the shaft hole or the outer rotor bore when extruding the steel.
export function surfaceRotorShapes(preview: GeometryPreview) {
  const core = preview.regions.find(region => region.region_type === 'rotor_core')?.loops;
  const pole = preview.regions.find(region => region.region_type === 'magnet_n_0')?.loops;
  if (!core?.[0]?.length || !pole?.[0]?.length) return null;
  const steel = new THREE.Shape(path(core[0]));
  for (const hole of core.slice(1)) steel.holes.push(new THREE.Path(path(hole)));
  return { steel, magnet: new THREE.Shape(path(pole[0])) };
}
