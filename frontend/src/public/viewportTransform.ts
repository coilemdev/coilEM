/** Shared drawing and interaction coordinates for full or shifted viewports. */
export interface ViewportFrame { x: number; y: number; width: number; height: number }
export interface ViewportPoint { x: number; y: number }

/** A map-style scale with a readable 1 / 2 / 5 length in motor millimetres. */
export function viewportScaleBar(pixelsPerMm: number, maximumPixels = 120): { mm: number; pixels: number } | null {
  if (!Number.isFinite(pixelsPerMm) || pixelsPerMm <= 0 || !Number.isFinite(maximumPixels) || maximumPixels <= 0) return null;
  const availableMm = maximumPixels / pixelsPerMm;
  const decade = 10 ** Math.floor(Math.log10(availableMm));
  const fraction = availableMm / decade;
  const mm = Number(((fraction >= 5 ? 5 : fraction >= 2 ? 2 : 1) * decade).toPrecision(12));
  return { mm, pixels: mm * pixelsPerMm };
}

export function viewportFrameContains(point: ViewportPoint, frame?: ViewportFrame | null): boolean {
  return !frame || (point.x >= frame.x && point.x <= frame.x + frame.width
    && point.y >= frame.y && point.y <= frame.y + frame.height);
}

/** Zoom an SVG by changing its viewBox, so it is redrawn at the display's resolution. */
export function zoomedSvgViewBox(extent: number, width: number, height: number, scale: number, pan: ViewportPoint): string {
  const span = 2 * extent / scale;
  const unitsPerPixel = 2 * extent / Math.max(1, Math.min(width, height)) / scale;
  return `${-span / 2 - pan.x * unitsPerPixel} ${-span / 2 - pan.y * unitsPerPixel} ${span} ${span}`;
}

export function viewportTransformOrigin(width: number, height: number, frame?: ViewportFrame): ViewportPoint {
  const box = frame ?? { x: 0, y: 0, width, height };
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

/** Pan that leaves the point beneath the pointer fixed as the scale changes. */
export function anchoredZoomPan(pan: ViewportPoint, scale: number, nextScale: number, anchor: ViewportPoint): ViewportPoint {
  const ratio = nextScale / scale;
  return { x: anchor.x - (anchor.x - pan.x) * ratio, y: anchor.y - (anchor.y - pan.y) * ratio };
}

/** Dense meshes exceed the JS argument limit if all nodes are spread into Math.min/max. */
export function pointBounds(points: readonly (readonly number[])[]) {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const point of points) {
    const x = point[0];
    const y = point[1];
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
    minX = Math.min(minX, x);
    maxX = Math.max(maxX, x);
    minY = Math.min(minY, y);
    maxY = Math.max(maxY, y);
  }
  return minX === Infinity ? null : { minX, maxX, minY, maxY };
}

export function fitTransform(
  points: Array<[number, number]>,
  width: number,
  height: number,
  viewportScale = 1,
  pan: [number, number] = [0, 0],
  /** Part of the canvas to fit into; the whole canvas by default. */
  frame?: ViewportFrame,
  /** The view's rotation about the frame centre, clockwise on screen (the sector turntable). */
  rotationRad = 0,
): { map: (point: [number, number]) => [number, number]; scale: number } {
  const box = frame ?? { x: 0, y: 0, width, height };
  const { minX, maxX, minY, maxY } = pointBounds(points) ?? { minX: 0, maxX: 0, minY: 0, maxY: 0 };
  const spanX = Math.max(maxX - minX, 1);
  const spanY = Math.max(maxY - minY, 1);
  const padding = Math.min(box.width, box.height) * 0.075;
  const scale = Math.min((box.width - padding * 2) / spanX, (box.height - padding * 2) / spanY);
  const offsetX = box.x + (box.width - spanX * scale) / 2 - minX * scale;
  const offsetY = box.y + (box.height - spanY * scale) / 2 + maxY * scale;
  const { x: centerX, y: centerY } = viewportTransformOrigin(width, height, frame);
  const cos = Math.cos(rotationRad);
  const sin = Math.sin(rotationRad);
  return {
    scale: scale * viewportScale,
    map: ([x, y]) => {
      const fittedX = offsetX + x * scale - centerX;
      const fittedY = offsetY - y * scale - centerY;
      const turnedX = rotationRad ? fittedX * cos - fittedY * sin : fittedX;
      const turnedY = rotationRad ? fittedX * sin + fittedY * cos : fittedY;
      return [
        centerX + turnedX * viewportScale + pan[0],
        centerY + turnedY * viewportScale + pan[1],
      ];
    },
  };
}
