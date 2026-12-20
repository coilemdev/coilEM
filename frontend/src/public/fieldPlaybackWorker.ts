/// <reference lib="webworker" />

import {
  buildFieldArrowMesh,
  drawFieldArrows,
  FIELD_ARROW_COLORS,
  FIELD_ARROW_LENGTH_FRACTION,
  FIELD_ARROW_RING_OFFSET,
  fieldArrowSpacingMm,
  sampleFieldArrows,
  tintFieldArrowImage,
} from './fieldArrows';
import { fieldStrokeScale } from './fieldStrokeWidth';
import { MAX_PATH_TRIANGLES, PathBatch, paintAsOnePath } from './canvasPathBatch';
import { pointBounds } from './viewportTransform';
import { FLUX_OVER_RANGE_INDEX, fixedFluxScaleFor, fluxColor, fluxColorIndex } from './fluxColorScale';

type RasterSource = 'resultant' | 'pm' | 'armature';

interface RasterRequest {
  requestId: number;
  apiBase: string;
  artifactId: string;
  source: RasterSource;
}

interface PmArrowRequest {
  requestId: number;
  pmArrowBlob: Blob;
}

let pmArrowCanvas: OffscreenCanvas | null = null;

function tintPmArrows(image: ImageBitmap): ImageBitmap {
  if (pmArrowCanvas?.width !== image.width || pmArrowCanvas.height !== image.height) {
    pmArrowCanvas = new OffscreenCanvas(image.width, image.height);
  }
  const context = pmArrowCanvas.getContext('2d');
  if (!context) throw new Error('Arrow tinting is unavailable.');
  tintFieldArrowImage(context, image, FIELD_ARROW_COLORS.pm);
  return pmArrowCanvas.transferToImageBitmap();
}

interface FieldPlotPayload {
  nodes_mm: number[][];
  triangles: number[][];
  element_b_mag_t: number[];
  element_bx_t?: number[];
  element_by_t?: number[];
  contour_levels: Array<{
    segments_mm: number[][];
    segment_b_mag_t?: number[];
    segment_bx_t?: number[];
    segment_by_t?: number[];
  }>;
  noload_plot?: FieldPlotPayload | null;
}

const RASTER_SIZE = 768;
const DIRECTION_CUE_TARGET = 32;
const MEDIUM_CONTOUR_LEVEL_STRIDE = 2;

function validTriangle(plot: FieldPlotPayload, triangle: number[]): number[][] | null {
  if (!Array.isArray(triangle) || triangle.length !== 3) return null;
  const points = triangle.map((nodeIndex) => plot.nodes_mm[nodeIndex]);
  return points.every((point) => Array.isArray(point) && point.length >= 2 && point.slice(0, 2).every(Number.isFinite))
    ? points
    : null;
}

// An explicit closing edge, not closePath(): Chromium's closePath() cost grows
// with the path built so far, which makes whole-mesh paths quadratic.
function addTriangle(path: Path2D, points: number[][]): void {
  path.moveTo(points[0][0], -points[0][1]);
  path.lineTo(points[1][0], -points[1][1]);
  path.lineTo(points[2][0], -points[2][1]);
  path.lineTo(points[0][0], -points[0][1]);
}

/** Paths for any number of triangles, none longer than a browser draws (see canvasPathBatch). */
function trianglePathBatch(): PathBatch<Path2D> {
  return new PathBatch(MAX_PATH_TRIANGLES, () => new Path2D());
}

function configuredCanvas(
  viewBox: [number, number, number, number],
): { canvas: OffscreenCanvas; context: OffscreenCanvasRenderingContext2D } {
  const canvas = new OffscreenCanvas(RASTER_SIZE, RASTER_SIZE);
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Offscreen canvas rendering is unavailable.');
  const [viewX, viewY, viewWidth, viewHeight] = viewBox;
  const scale = Math.min(RASTER_SIZE / viewWidth, RASTER_SIZE / viewHeight);
  const offsetX = (RASTER_SIZE - viewWidth * scale) / 2;
  const offsetY = (RASTER_SIZE - viewHeight * scale) / 2;
  context.setTransform(scale, 0, 0, scale, offsetX - viewX * scale, offsetY - viewY * scale);
  return { canvas, context };
}

function rasterize(plot: FieldPlotPayload, source: RasterSource) {
  const bounds = pointBounds(plot.nodes_mm);
  if (!bounds) throw new Error('The solved field frame has no drawable nodes.');
  const { minX, maxX, minY, maxY } = bounds;
  const width = Math.max(maxX - minX, 1);
  const height = Math.max(maxY - minY, 1);
  const padding = Math.max(width, height) * 0.025;
  const viewBox: [number, number, number, number] = [
    minX - padding,
    -maxY - padding,
    width + padding * 2,
    height + padding * 2,
  ];
  const strokeScale = fieldStrokeScale(viewBox[2], viewBox[3]);
  let minB = Infinity;
  let maxB = -Infinity;
  for (const value of plot.element_b_mag_t) {
    if (!Number.isFinite(value)) continue;
    minB = Math.min(minB, value);
    maxB = Math.max(maxB, value);
  }
  if (minB === Infinity) minB = maxB = 0;
  // The view's fixed scale (0–2.0 T, or the stator-only field's own), with an over-range colour, as in the server's images.
  const scale = fixedFluxScaleFor(source);
  const buckets = Array.from({ length: FLUX_OVER_RANGE_INDEX + 1 }, () => [] as number[]);
  let triangleCount = 0;
  plot.triangles.forEach((triangle, index) => {
    if (!validTriangle(plot, triangle)) return;
    triangleCount += 1;
    const value = plot.element_b_mag_t[index];
    if (!Number.isFinite(value)) return;
    buckets[fluxColorIndex(value, scale)].push(index);
  });

  const everyTriangle = trianglePathBatch();
  plot.triangles.forEach((triangle) => {
    const points = validTriangle(plot, triangle);
    if (points) addTriangle(everyTriangle.next(), points);
  });

  const baseLayer = configuredCanvas(viewBox);
  baseLayer.context.fillStyle = '#202733';
  everyTriangle.paths.forEach((path) => baseLayer.context.fill(path));
  paintAsOnePath(baseLayer.context, everyTriangle.paths, 0.03, 'source-over', (target, path) => {
    target.strokeStyle = 'rgb(255,255,255)';
    target.lineWidth = 0.08 * strokeScale;
    target.stroke(path);
  });

  const meshLayer = configuredCanvas(viewBox);
  paintAsOnePath(meshLayer.context, everyTriangle.paths, 0.42, 'source-over', (target, path) => {
    target.strokeStyle = 'rgb(203,213,225)';
    target.lineWidth = 0.11 * strokeScale;
    target.lineJoin = 'round';
    target.stroke(path);
  });

  const heatLayer = configuredCanvas(viewBox);
  buckets.forEach((triangleIndices, bucket) => {
    const batch = trianglePathBatch();
    triangleIndices.forEach((triangleIndex) => {
      const points = validTriangle(plot, plot.triangles[triangleIndex]);
      if (points) addTriangle(batch.next(), points);
    });
    heatLayer.context.fillStyle = fluxColor(bucket);
    batch.paths.forEach((path) => heatLayer.context.fill(path));
  });

  const playbackContourLevels = plot.contour_levels.filter(
    (_, index) => index % MEDIUM_CONTOUR_LEVEL_STRIDE === 0,
  );
  let contourSegmentCount = 0;
  playbackContourLevels.forEach((level) => {
    contourSegmentCount += level.segments_mm.filter(
      (segment) => segment.length >= 4 && segment.slice(0, 4).every(Number.isFinite),
    ).length;
  });
  // Light arrows along B at the medium spacing, as in the server's images; the
  // viewer tints them to the PM or stator colour where it needs to.
  const lineLayer = configuredCanvas(viewBox);
  const arrowMesh = buildFieldArrowMesh(plot.nodes_mm, plot.triangles, plot.element_bx_t, plot.element_by_t);
  const spacing = fieldArrowSpacingMm(Math.max(viewBox[2], viewBox[3]), 'medium');
  const arrows = arrowMesh
    ? sampleFieldArrows(arrowMesh, spacing, source === 'pm' ? FIELD_ARROW_RING_OFFSET.pm : FIELD_ARROW_RING_OFFSET.primary)
    : [];
  drawFieldArrows(lineLayer.context, arrows, spacing * FIELD_ARROW_LENGTH_FRACTION, FIELD_ARROW_COLORS.field);

  const vectorCandidates = playbackContourLevels.flatMap((level) => (
    level.segments_mm.flatMap((segment, index) => {
      const bx = level.segment_bx_t?.[index];
      const by = level.segment_by_t?.[index];
      if (
        segment.length < 4
        || !segment.slice(0, 4).every(Number.isFinite)
        || !Number.isFinite(bx)
        || !Number.isFinite(by)
      ) return [];
      const length = Math.hypot(bx ?? 0, by ?? 0);
      if (length <= 1e-12) return [];
      const magnitude = level.segment_b_mag_t?.[index];
      return [{
        x: (segment[0] + segment[2]) / 2,
        y: (segment[1] + segment[3]) / 2,
        dx: (bx ?? 0) / length,
        dy: (by ?? 0) / length,
        ...(Number.isFinite(magnitude) ? { magnitude } : {}),
      }];
    })
  ));
  const vectorCues = vectorCandidates.length <= DIRECTION_CUE_TARGET
    ? vectorCandidates
    : Array.from({ length: DIRECTION_CUE_TARGET }, (_, index) => (
      vectorCandidates[Math.round(index * (vectorCandidates.length - 1) / (DIRECTION_CUE_TARGET - 1))]
    ));

  let lines = lineLayer.canvas.transferToImageBitmap();
  let pmArrowsTinted = false;
  if (source === 'pm') {
    try {
      const tinted = tintPmArrows(lines);
      lines.close();
      lines = tinted;
      pmArrowsTinted = true;
    } catch {
      // Keep the neutral image for display on browsers without worker compositing.
    }
  }
  return {
    base: baseLayer.canvas.transferToImageBitmap(),
    heat: heatLayer.canvas.transferToImageBitmap(),
    mesh: meshLayer.canvas.transferToImageBitmap(),
    lines,
    pmArrowsTinted,
    viewBox: viewBox.join(' '),
    minB,
    maxB,
    colorScale: scale,
    triangleCount,
    contourLevelCount: playbackContourLevels.length,
    contourSegmentCount,
    vectorCues,
  };
}

self.onmessage = async (event: MessageEvent<RasterRequest | PmArrowRequest>) => {
  const request = event.data;
  try {
    if ('pmArrowBlob' in request) {
      const original = await createImageBitmap(request.pmArrowBlob);
      try {
        const lines = tintPmArrows(original);
        self.postMessage({ requestId: request.requestId, ok: true, lines }, { transfer: [lines] });
      } finally {
        original.close();
      }
      return;
    }
    const response = await fetch(`${request.apiBase}/solve/field-frame/${encodeURIComponent(request.artifactId)}`);
    if (!response.ok) throw new Error(`Field frame request failed with HTTP ${response.status}.`);
    const payload = await response.json() as { field_line_frame?: FieldPlotPayload };
    const outerPlot = payload.field_line_frame;
    if (!outerPlot) throw new Error('The field frame payload is missing.');
    const selectedPlot = request.source === 'pm' ? outerPlot.noload_plot : outerPlot;
    if (!selectedPlot) throw new Error('The requested field composition is unavailable.');
    const raster = rasterize(selectedPlot, request.source);
    self.postMessage(
      { requestId: request.requestId, ok: true, raster },
      { transfer: [raster.base, raster.heat, raster.mesh, raster.lines] },
    );
  } catch (error) {
    self.postMessage({
      requestId: request.requestId,
      ok: false,
      error: error instanceof Error ? error.message : 'Field frame rasterization failed.',
    });
  }
};

export {};
