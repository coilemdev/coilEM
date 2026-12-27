/**
 * One solved position as the few arrays a zoomed view and the magnifier draw
 * while the field plays. The playback images are too coarse to enlarge, and the
 * numerical frame is too large to load for every position, so the server sends
 * the same field compactly (backend/field_frame_drawing.py). A worker prepares
 * it once (fieldDrawingWorker.ts); the elements a canvas shows are then drawn at
 * the screen's own resolution.
 */

import type { FieldLinePathPoint, FieldLinePathSegment } from '../components/tutorials/fieldLineStitching';
import {
  drawFieldArrows,
  FIELD_ARROW_COLORS,
  FIELD_ARROW_LENGTH_FRACTION,
  FIELD_ARROW_REFERENCE_PERCENTILE,
  FIELD_ARROW_RING_OFFSET,
  fieldArrowSpacingMm,
  sampleFieldArrows,
  visibleFieldArrowRect,
  type FieldArrowDensity,
  type FieldArrowTone,
} from './fieldArrows';
import { fieldLineLayers } from './fieldLineLayers';
import { fillFieldTriangles, strokeFieldLines, strokeMeshEdges } from './fieldPainting';
import { fieldStrokeScale } from './fieldStrokeWidth';
import type { FluxColorScale } from './fluxColorScale';
import { buildTriangleGrid, type GridRect } from './triangleGrid';

export const FIELD_DRAWING_SCHEMA = 'coilem.field_drawing.v1';

/** Every field is plain numbers or typed arrays, so a worker can hand it over without copying. */
export interface FieldDrawing {
  /** x, y in mm, y up. */
  nodes: Float32Array;
  /** Node indices, three per element. */
  corners: Uint16Array | Uint32Array;
  /** Each element's B in tesla. Without directions, bx holds |B| and by zero. */
  bx: Float32Array;
  by: Float32Array;
  directions: boolean;
  viewBox: [number, number, number, number];
  /** The farthest node from the axis, mm, and the field's strong |B|: what the arrows are placed and faded by. */
  maxRadius: number;
  referenceT: number;
  /** The field lines' points, x and y in mm; line k is points lineStarts[k] to lineStarts[k + 1]. */
  linePoints: Float32Array;
  lineStarts: Uint32Array;
  /** Each line's box: minX, minY, maxX, maxY. */
  lineBoxes: Float32Array;
  /** Lines layerStarts[k] to layerStarts[k + 1] share one opacity and width. */
  layerStarts: number[];
  layerStyles: Array<{ opacity: number; widthScale: number }>;
}

interface DrawingHeader {
  schema_version: string;
  nodes: number;
  triangles: number;
  directions: boolean;
  levels: number[];
}

/** The memory one drawing holds. */
export function fieldDrawingBytes(drawing: FieldDrawing): number {
  return fieldDrawingBuffers(drawing).reduce((sum, buffer) => sum + buffer.byteLength, 0);
}

export function fieldDrawingBuffers(drawing: FieldDrawing): ArrayBuffer[] {
  return [
    drawing.nodes, drawing.corners, drawing.bx, drawing.by,
    drawing.linePoints, drawing.lineStarts, drawing.lineBoxes,
  ].map((array) => array.buffer as ArrayBuffer);
}

/** Mark the points between two kept ones that lie more than `tolerance` off the chord joining them. */
function keepBends(points: readonly FieldLinePathPoint[], first: number, last: number, tolerance: number, kept: Uint8Array): void {
  const spans: Array<[number, number]> = [[first, last]];
  while (spans.length) {
    const [from, to] = spans.pop() as [number, number];
    const [ax, ay] = points[from];
    const dx = points[to][0] - ax;
    const dy = points[to][1] - ay;
    const length = Math.hypot(dx, dy);
    let farthest = -1;
    let distance = tolerance;
    for (let index = from + 1; index < to; index += 1) {
      const px = points[index][0] - ax;
      const py = points[index][1] - ay;
      const along = length > 0 ? Math.min(length, Math.max(0, (px * dx + py * dy) / length)) : 0;
      const off = length > 0 ? Math.hypot(px - (along * dx) / length, py - (along * dy) / length) : Math.hypot(px, py);
      if (off > distance) {
        distance = off;
        farthest = index;
      }
    }
    if (farthest < 0) continue;
    kept[farthest] = 1;
    spans.push([from, farthest], [farthest, to]);
  }
}

/** The points of a smoothed line that shape it: dropping the rest moves it by at most `tolerance`. */
export function simplifyLine(points: readonly FieldLinePathPoint[], tolerance: number): FieldLinePathPoint[] {
  if (points.length < 3) return [...points];
  const kept = new Uint8Array(points.length);
  // A closed line starts and ends at one point, so its middle is kept as well.
  const middle = points.length >> 1;
  kept[0] = kept[middle] = kept[points.length - 1] = 1;
  keepBends(points, 0, middle, tolerance, kept);
  keepBends(points, middle, points.length - 1, tolerance, kept);
  return points.filter((_, index) => kept[index] === 1);
}

/** The share of the view a field line may move by when its points are thinned: under a pixel at 8x zoom. */
const LINE_TOLERANCE_SHARE = 1 / 25_000;

/** Prepare the server's bytes for drawing; throws when they are not a drawing. */
export function prepareFieldDrawing(buffer: ArrayBuffer): FieldDrawing {
  const view = new DataView(buffer);
  const headerLength = buffer.byteLength >= 4 ? view.getUint32(0, true) : 0;
  if (headerLength === 0 || 4 + headerLength > buffer.byteLength) throw new Error('The field drawing is not readable.');
  const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, headerLength))) as DrawingHeader;
  if (header.schema_version !== FIELD_DRAWING_SCHEMA) throw new Error('The field drawing has an unknown format.');
  const segmentCount = header.levels.reduce((sum, count) => sum + count, 0);
  let offset = 4 + headerLength;
  const floats = (count: number) => {
    const values = new Float32Array(buffer, offset, count);
    offset += 4 * count;
    return values;
  };
  const nodes = floats(header.nodes * 2);
  const triangles = new Uint32Array(buffer, offset, header.triangles * 3);
  offset += 12 * header.triangles;
  const magnitudes = floats(header.triangles);
  const elementBx = header.directions ? floats(header.triangles) : magnitudes;
  const elementBy = header.directions ? floats(header.triangles) : new Float32Array(header.triangles);
  const segments = floats(segmentCount * 4);
  const segmentB = floats(segmentCount);

  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  let maxRadius = 0;
  for (let index = 0; index < nodes.length; index += 2) {
    const x = nodes[index];
    const y = nodes[index + 1];
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
    maxRadius = Math.max(maxRadius, Math.hypot(x, y));
  }
  if (minX === Infinity) throw new Error('The field drawing has no nodes.');
  const width = Math.max(maxX - minX, 1);
  const height = Math.max(maxY - minY, 1);
  const padding = Math.max(width, height) * 0.025;
  const viewBox: FieldDrawing['viewBox'] = [minX - padding, -maxY - padding, width + padding * 2, height + padding * 2];
  const finite = magnitudes.filter(Number.isFinite).sort();
  const referenceT = finite.length ? finite[Math.floor(FIELD_ARROW_REFERENCE_PERCENTILE * (finite.length - 1))] : 0;

  const levels: FieldLinePathSegment[][] = [];
  let segment = 0;
  for (const count of header.levels) {
    const level: FieldLinePathSegment[] = [];
    for (let index = 0; index < count; index += 1, segment += 1) {
      level.push({
        x1: segments[segment * 4],
        y1: segments[segment * 4 + 1],
        x2: segments[segment * 4 + 2],
        y2: segments[segment * 4 + 3],
        bMagT: segmentB[segment],
      });
    }
    levels.push(level);
  }
  const tolerance = Math.max(viewBox[2], viewBox[3]) * LINE_TOLERANCE_SHARE;
  const layers = fieldLineLayers(levels);
  const lines = layers.flatMap((layer) => layer.polylines.map((polyline) => simplifyLine(polyline.points, tolerance)));
  const linePoints = new Float32Array(lines.reduce((sum, line) => sum + line.length, 0) * 2);
  const lineStarts = new Uint32Array(lines.length + 1);
  const lineBoxes = new Float32Array(lines.length * 4);
  let point = 0;
  lines.forEach((line, index) => {
    lineStarts[index] = point;
    const box = [Infinity, Infinity, -Infinity, -Infinity];
    line.forEach(([x, y]) => {
      linePoints[point * 2] = x;
      linePoints[point * 2 + 1] = y;
      point += 1;
      box[0] = Math.min(box[0], x);
      box[1] = Math.min(box[1], y);
      box[2] = Math.max(box[2], x);
      box[3] = Math.max(box[3], y);
    });
    lineBoxes.set(box, index * 4);
  });
  lineStarts[lines.length] = point;
  const layerStarts = [0];
  layers.forEach((layer) => layerStarts.push(layerStarts[layerStarts.length - 1] + layer.polylines.length));

  // Copies, not views: the segments and |B| of the server's reply are not kept.
  return {
    nodes: nodes.slice(),
    corners: header.nodes <= 0x10000 ? Uint16Array.from(triangles) : triangles.slice(),
    bx: elementBx.slice(),
    by: elementBy.slice(),
    directions: header.directions,
    viewBox,
    maxRadius,
    referenceT,
    linePoints,
    lineStarts,
    lineBoxes,
    layerStarts,
    layerStyles: layers.map(({ opacity, widthScale }) => ({ opacity, widthScale })),
  };
}

/** The elements whose box meets the rectangle. */
export function fieldDrawingElementsInRect(drawing: FieldDrawing, rect: GridRect): number[] {
  const { nodes, corners } = drawing;
  const { minX, minY, maxX, maxY } = rect;
  const elements: number[] = [];
  for (let corner = 0; corner < corners.length; corner += 3) {
    const a = corners[corner] * 2;
    const b = corners[corner + 1] * 2;
    const c = corners[corner + 2] * 2;
    const ax = nodes[a];
    const bx = nodes[b];
    const cx = nodes[c];
    if ((ax < minX && bx < minX && cx < minX) || (ax > maxX && bx > maxX && cx > maxX)) continue;
    const ay = nodes[a + 1];
    const by = nodes[b + 1];
    const cy = nodes[c + 1];
    if ((ay < minY && by < minY && cy < minY) || (ay > maxY && by > maxY && cy > maxY)) continue;
    // A node the solve left out is NaN; its elements are not drawn.
    if (Number.isFinite(ax + bx + cx + ay + by + cy)) elements.push(corner / 3);
  }
  return elements;
}

export interface FieldDrawingArrows {
  density: FieldArrowDensity;
  tone: FieldArrowTone;
}

export interface FieldDrawingStyle {
  /** The flux colours' scale; null leaves them out. */
  heatScale: FluxColorScale | null;
  mesh: boolean;
  fieldLines: boolean;
  pmLines: boolean;
}

/** The base, flux colours, mesh edges and field lines inside the context's canvas, through its current transform. */
export function drawFieldDrawing(
  context: CanvasRenderingContext2D,
  drawing: FieldDrawing,
  style: FieldDrawingStyle,
  viewportScale: number,
): void {
  const rect = visibleFieldArrowRect(context);
  if (!rect) return;
  const { nodes, corners } = drawing;
  const strokeScale = fieldStrokeScale(drawing.viewBox[2], drawing.viewBox[3]);
  const elements = fieldDrawingElementsInRect(drawing, rect);
  const paths = fillFieldTriangles(context, (add) => {
    for (const element of elements) {
      const a = corners[element * 3] * 2;
      const b = corners[element * 3 + 1] * 2;
      const c = corners[element * 3 + 2] * 2;
      add(
        nodes[a], nodes[a + 1], nodes[b], nodes[b + 1], nodes[c], nodes[c + 1],
        Math.hypot(drawing.bx[element], drawing.by[element]),
      );
    }
  }, style.heatScale);
  if (style.mesh) strokeMeshEdges(context, paths, strokeScale, viewportScale);
  if (style.fieldLines) drawFieldDrawingLines(context, drawing, style.pmLines, viewportScale);
}

/** The field lines inside the context's canvas. */
export function drawFieldDrawingLines(
  context: CanvasRenderingContext2D,
  drawing: FieldDrawing,
  pmLines: boolean,
  viewportScale: number,
): void {
  const rect = visibleFieldArrowRect(context);
  if (!rect) return;
  const { lineBoxes, linePoints, lineStarts } = drawing;
  strokeFieldLines(context, drawing.layerStyles.map(({ opacity, widthScale }, layer) => {
    const path = new Path2D();
    for (let line = drawing.layerStarts[layer]; line < drawing.layerStarts[layer + 1]; line += 1) {
      if (
        lineBoxes[line * 4] > rect.maxX || lineBoxes[line * 4 + 2] < rect.minX
        || lineBoxes[line * 4 + 1] > rect.maxY || lineBoxes[line * 4 + 3] < rect.minY
      ) continue;
      for (let point = lineStarts[line]; point < lineStarts[line + 1]; point += 1) {
        if (point === lineStarts[line]) path.moveTo(linePoints[point * 2], -linePoints[point * 2 + 1]);
        else path.lineTo(linePoints[point * 2], -linePoints[point * 2 + 1]);
      }
    }
    return { path, opacity, widthScale };
  }), fieldStrokeScale(drawing.viewBox[2], drawing.viewBox[3]), viewportScale, pmLines);
}

/** The field's arrows inside the context's canvas, the ones the paused view draws there. */
export function drawFieldDrawingArrows(
  context: CanvasRenderingContext2D,
  drawing: FieldDrawing,
  { density, tone }: FieldDrawingArrows,
  zoom: number,
): void {
  const rect = visibleFieldArrowRect(context);
  if (!rect || !drawing.directions) return;
  const { nodes, corners } = drawing;
  const elements = fieldDrawingElementsInRect(drawing, rect);
  const xs = new Float64Array(elements.length * 3);
  const ys = new Float64Array(elements.length * 3);
  const boxes = new Float64Array(elements.length * 4);
  elements.forEach((element, item) => {
    for (let corner = 0; corner < 3; corner += 1) {
      const node = corners[element * 3 + corner] * 2;
      xs[item * 3 + corner] = nodes[node];
      ys[item * 3 + corner] = nodes[node + 1];
    }
    const [ax, bx, cx] = xs.subarray(item * 3, item * 3 + 3);
    const [ay, by, cy] = ys.subarray(item * 3, item * 3 + 3);
    boxes[item * 4] = Math.min(ax, bx, cx);
    boxes[item * 4 + 1] = Math.min(ay, by, cy);
    boxes[item * 4 + 2] = Math.max(ax, bx, cx);
    boxes[item * 4 + 3] = Math.max(ay, by, cy);
  });
  const grid = buildTriangleGrid(boxes, elements.length);
  if (!grid) return;
  const spacing = fieldArrowSpacingMm(Math.max(drawing.viewBox[2], drawing.viewBox[3]), density, zoom);
  const arrows = sampleFieldArrows(
    {
      xs,
      ys,
      corners: Int32Array.from(xs, (_, index) => index),
      bx: Float64Array.from(elements, (element) => drawing.bx[element]),
      by: Float64Array.from(elements, (element) => drawing.by[element]),
      grid,
      maxRadius: drawing.maxRadius,
      referenceT: drawing.referenceT,
    },
    spacing,
    tone === 'pm' ? FIELD_ARROW_RING_OFFSET.pm : FIELD_ARROW_RING_OFFSET.primary,
    rect,
  );
  drawFieldArrows(context, arrows, spacing * FIELD_ARROW_LENGTH_FRACTION, FIELD_ARROW_COLORS[tone]);
}
