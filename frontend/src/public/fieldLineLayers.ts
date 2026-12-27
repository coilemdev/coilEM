import {
  selectRenderableFieldLinePolylines,
  stitchFieldLineSegments,
  type FieldLinePathSegment,
  type FieldLinePolyline,
} from '../components/tutorials/fieldLineStitching';

/** One contour level's field lines, drawn stronger and wider where |B| along them is high. */
export interface FieldLineLayer {
  polylines: FieldLinePolyline[];
  opacity: number;
  widthScale: number;
}

const CORE_LOOP_SUPPRESS_RADIUS_RATIO = 0.52;
const CORE_LOOP_KEEP_PER_LEVEL = 2;

/** A plot's field lines from each contour level's loose segments; levels with nothing to draw are left out. */
export function fieldLineLayers(levels: readonly (readonly FieldLinePathSegment[])[]): FieldLineLayer[] {
  let maxRadiusMm = 0;
  const allStrengths: number[] = [];
  for (const segments of levels) {
    for (const { x1, y1, x2, y2, bMagT } of segments) {
      maxRadiusMm = Math.max(maxRadiusMm, Math.hypot(x1, y1), Math.hypot(x2, y2));
      if (typeof bMagT === 'number' && Number.isFinite(bMagT) && bMagT > 0) allStrengths.push(bMagT);
    }
  }
  allStrengths.sort((a, b) => a - b);
  const quantile = (fraction: number): number => {
    if (!allStrengths.length) return 0;
    const index = (allStrengths.length - 1) * fraction;
    const lower = Math.floor(index);
    const upper = Math.ceil(index);
    if (lower === upper) return allStrengths[lower];
    return allStrengths[lower] + (allStrengths[upper] - allStrengths[lower]) * (index - lower);
  };
  const lowB = quantile(0.08);
  const highB = quantile(0.94);
  const suppressClosedLoopsInsideRadiusMm = maxRadiusMm * CORE_LOOP_SUPPRESS_RADIUS_RATIO;

  const layers: FieldLineLayer[] = [];
  for (const segments of levels) {
    if (!segments.length) continue;
    const stitched = stitchFieldLineSegments([...segments], {
      coreLoopKeepPerLevel: CORE_LOOP_KEEP_PER_LEVEL,
      suppressClosedLoopsInsideRadiusMm,
    });
    const polylines = selectRenderableFieldLinePolylines(stitched, CORE_LOOP_KEEP_PER_LEVEL)
      .filter((polyline) => polyline.points.length >= 2);
    if (!polylines.length) continue;
    const strengths = polylines
      .map((polyline) => polyline.strengthT)
      .filter((strength): strength is number => strength !== null && Number.isFinite(strength))
      .sort((a, b) => a - b);
    const repB = strengths.length ? strengths[Math.floor((strengths.length - 1) * 0.82)] : null;
    const normalized = repB !== null && highB > lowB
      ? Math.max(0, Math.min(1, (repB - lowB) / (highB - lowB)))
      : 0.65;
    layers.push({ polylines, opacity: 0.56 + normalized * 0.36, widthScale: 0.86 + normalized * 0.44 });
  }
  return layers;
}
