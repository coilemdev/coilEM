/**
 * How a solved field is painted from its elements: shared by the paused view
 * (FieldResultPlot.tsx) and the drawing the magnifier uses while the field
 * plays (fieldDrawing.ts), so that the two look the same. Paths are in the
 * plot's drawing space, x and -y in mm.
 */

import { MAX_PATH_TRIANGLES, PathBatch, paintAsOnePath } from './canvasPathBatch';
import { FLUX_OVER_RANGE_INDEX, fluxColor, fluxColorIndex, type FluxColorScale } from './fluxColorScale';

type Context2D = CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D;

export function trianglePathBatch(): PathBatch<Path2D> {
  return new PathBatch(MAX_PATH_TRIANGLES, () => new Path2D());
}

// Close each triangle with an explicit edge back to its first vertex, never
// closePath(). Chromium's Path2D closePath() costs time proportional to the
// path built so far, so a 33k-triangle solver mesh took ~1.6 s to prepare on
// every new rotor position. The explicit edge fills and strokes identically.
export function addTriangle(path: Path2D, ax: number, ay: number, bx: number, by: number, cx: number, cy: number): void {
  path.moveTo(ax, -ay);
  path.lineTo(bx, -by);
  path.lineTo(cx, -cy);
  path.lineTo(ax, -ay);
}

/** Take one element: its corners in mm (y up) and its |B|, null when it has none. */
export type AddFieldTriangle = (
  ax: number, ay: number, bx: number, by: number, cx: number, cy: number, value: number | null,
) => void;

/** Fill the elements `visit` hands over, then their flux colours; returns their paths, for the mesh edges. */
export function fillFieldTriangles(
  context: Context2D,
  visit: (add: AddFieldTriangle) => void,
  heatScale: FluxColorScale | null,
): Path2D[] {
  const base = trianglePathBatch();
  const heat = heatScale ? Array.from({ length: FLUX_OVER_RANGE_INDEX + 1 }, () => trianglePathBatch()) : null;
  visit((ax, ay, bx, by, cx, cy, value) => {
    addTriangle(base.next(), ax, ay, bx, by, cx, cy);
    if (!heat || !heatScale || value === null || !Number.isFinite(value)) return;
    addTriangle(heat[fluxColorIndex(value, heatScale)].next(), ax, ay, bx, by, cx, cy);
  });
  context.fillStyle = '#202733';
  base.paths.forEach((path) => context.fill(path));
  heat?.forEach((batch, bucket) => {
    context.fillStyle = fluxColor(bucket);
    batch.paths.forEach((path) => context.fill(path));
  });
  return base.paths;
}

/** The element edges of the given paths, at one opacity even where two paths hold the same edge. */
export function strokeMeshEdges(
  context: Context2D,
  paths: readonly Path2D[],
  strokeScale: number,
  viewportScale: number,
): void {
  const lineWidth = (0.11 * strokeScale) / Math.max(viewportScale, Number.EPSILON);
  paintAsOnePath(context, paths, 0.42, 'source-over', (target, path) => {
    target.strokeStyle = 'rgb(203,213,225)';
    target.lineWidth = lineWidth;
    target.lineJoin = 'round';
    target.stroke(path);
  });
}

export interface FieldLinePath {
  path: Path2D;
  opacity: number;
  widthScale: number;
}

/** Field lines, thinner on screen than the zoom alone would make them. */
export function strokeFieldLines(
  context: Context2D,
  lines: readonly FieldLinePath[],
  strokeScale: number,
  viewportScale: number,
  pmLines: boolean,
): void {
  if (!lines.length) return;
  const baseWidth = (0.24 * strokeScale) / Math.sqrt(Math.max(viewportScale, 1));
  context.save();
  context.lineCap = 'round';
  context.lineJoin = 'round';
  for (const line of lines) {
    const strokeWidth = baseWidth * line.widthScale;
    context.strokeStyle = `rgba(6,10,18,${(line.opacity * 0.52).toFixed(3)})`;
    context.lineWidth = strokeWidth * 2.15;
    context.stroke(line.path);
    context.strokeStyle = pmLines
      ? `rgba(210,245,255,${line.opacity.toFixed(3)})`
      : `rgba(241,245,249,${line.opacity.toFixed(3)})`;
    context.lineWidth = strokeWidth;
    context.stroke(line.path);
  }
  context.restore();
}
