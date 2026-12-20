/**
 * Chromium draws nothing for a canvas path whose data passes 16 MiB, and nothing
 * that is drawn after it on the same canvas: a finely meshed region then goes
 * missing from the mesh view, with every region filled after it. Each point of a
 * path takes 9 bytes (two numbers and the step that leads to it), so the paths
 * made here stop well short of that.
 */
export const CANVAS_PATH_BYTE_LIMIT = 16 * 1024 * 1024;
export const CANVAS_PATH_BYTES_PER_POINT = 9;
/** Filled triangles in one path; each is three corners and its closing edge. */
export const MAX_PATH_TRIANGLES = 200_000;
/** Stroked element edges in one path; each is two points. */
export const MAX_PATH_EDGES = 400_000;

/** Paths that between them hold any number of shapes, none holding more than the limit. */
export class PathBatch<Path> {
  readonly paths: Path[] = [];
  private readonly limit: number;
  private readonly create: () => Path;
  private count = 0;

  constructor(limit: number, create: () => Path) {
    this.limit = limit;
    this.create = create;
  }

  /** The path the next shape belongs in. */
  next(): Path {
    if (this.count % this.limit === 0) this.paths.push(this.create());
    this.count += 1;
    return this.paths[this.paths.length - 1];
  }
}

type Context2D = CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D;

/** A clear surface of the given size in pixels: a canvas in a page, an offscreen one in a worker. */
function clearSurface(width: number, height: number): { surface: HTMLCanvasElement | OffscreenCanvas; context: Context2D } | null {
  if (typeof document !== 'undefined') {
    const surface = document.createElement('canvas');
    surface.width = width;
    surface.height = height;
    const context = surface.getContext('2d');
    return context ? { surface, context } : null;
  }
  if (typeof OffscreenCanvas === 'undefined') return null;
  const surface = new OffscreenCanvas(width, height);
  const context = surface.getContext('2d');
  return context ? { surface, context } : null;
}

/**
 * Paint the paths of one batch so that they look like a single path painted at
 * `alpha`; `paint` fills or strokes one path at full strength. Painted one
 * after another at that opacity, two paths can show a line where they meet: a
 * filled pixel on a shared edge is covered in part by each, and an element edge
 * that both hold is stroked twice. More than one path is therefore painted on
 * a clear surface first, which is then drawn at `alpha`. Fills are added there
 * ('lighter'), so the parts of a pixel sum to the whole; strokes of a solid
 * colour are laid over each other ('source-over'), where a second coat changes
 * nothing.
 */
export function paintAsOnePath(
  context: Context2D,
  paths: readonly Path2D[],
  alpha: number,
  blend: 'lighter' | 'source-over',
  paint: (target: Context2D, path: Path2D) => void,
): void {
  if (paths.length === 0) return;
  const clear = paths.length > 1 ? clearSurface(context.canvas.width, context.canvas.height) : null;
  context.save();
  context.globalAlpha *= alpha;
  if (clear) {
    clear.context.setTransform(context.getTransform());
    clear.context.globalCompositeOperation = blend;
    paths.forEach((path) => paint(clear.context, path));
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.drawImage(clear.surface, 0, 0);
  } else {
    paths.forEach((path) => paint(context, path));
  }
  context.restore();
}
