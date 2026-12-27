import { fieldDrawingBytes, type FieldDrawing } from './fieldDrawing';

/** One position's field: the solved frame, or its PM-only field. */
export interface FieldDrawingRef {
  artifactId: string;
  composition: 'frame' | 'pm';
}

export function fieldDrawingKey({ artifactId, composition }: FieldDrawingRef): string {
  return `${composition}:${artifactId}`;
}

/** Few enough that the playback's own images keep loading alongside. */
const WORKER_COUNT = 2;
/** While a worker prepares one reply, its next one is on the way. */
const REQUESTS_PER_WORKER = 2;
/** The most memory a loop's drawings may take; a larger loop keeps to its playback images. */
export const FIELD_DRAWING_BYTE_LIMIT = 256 * 1024 * 1024;

interface DrawingReply {
  key: string;
  drawing?: FieldDrawing;
  error?: string;
}

type DrawingWorker = Pick<Worker, 'postMessage' | 'terminate' | 'onmessage' | 'onerror'>;

interface WorkerState {
  worker: DrawingWorker;
  /** The positions it was asked for and has not answered. */
  pending: Set<string>;
}

function createWorker(): DrawingWorker {
  return new Worker(new URL('./fieldDrawingWorker.ts', import.meta.url), { type: 'module' });
}

/**
 * The drawings of the positions a loop shows. They are used only once every one
 * is loaded, so the view changes from images to elements once and does not switch
 * back and forth. A loop that is too large, or that the server cannot
 * send, is given up as a whole.
 */
export class FieldDrawingStore {
  private readonly drawings = new Map<string, FieldDrawing>();
  private workers: WorkerState[] = [];
  private wanted = new Map<string, FieldDrawingRef>();
  private loading = false;
  private bytes = 0;
  private givenUp = false;
  private ready = false;

  constructor(
    private readonly urlOf: (ref: FieldDrawingRef) => string,
    private readonly onReadyChange: (ready: boolean) => void,
    private readonly startWorker: () => DrawingWorker = createWorker,
    private readonly byteLimit = FIELD_DRAWING_BYTE_LIMIT,
  ) {}

  get(key: string): FieldDrawing | null {
    return this.drawings.get(key) ?? null;
  }

  /** The loop's positions: any others are forgotten, and while it plays the missing ones are loaded in this order. */
  setLoop(refs: readonly FieldDrawingRef[], playing: boolean): void {
    this.loading = playing;
    const wanted = new Map(refs.map((ref) => [fieldDrawingKey(ref), ref]));
    if (wanted.size !== this.wanted.size || [...wanted.keys()].some((key) => !this.wanted.has(key))) this.givenUp = false;
    this.wanted = wanted;
    for (const [key, drawing] of this.drawings) {
      if (wanted.has(key)) continue;
      this.drawings.delete(key);
      this.bytes -= fieldDrawingBytes(drawing);
    }
    this.advance();
  }

  dispose(): void {
    this.closeWorkers();
    this.loading = false;
    this.wanted.clear();
    this.drawings.clear();
    this.bytes = 0;
    this.ready = false;
  }

  private advance(): void {
    if (this.loading && !this.givenUp) this.startNext();
    const ready = !this.givenUp && this.wanted.size > 0 && [...this.wanted.keys()].every((key) => this.drawings.has(key));
    // An idle worker holds on to about 100 MB; the next loop starts new ones.
    if (ready || this.givenUp) this.closeWorkers();
    if (ready === this.ready) return;
    this.ready = ready;
    this.onReadyChange(ready);
  }

  private startNext(): void {
    const started = new Set(this.workers.flatMap(({ pending }) => [...pending]));
    for (const [key, ref] of this.wanted) {
      if (this.drawings.has(key) || started.has(key)) continue;
      if (this.workers.length < WORKER_COUNT) {
        try {
          this.addWorker();
        } catch {
          this.giveUp();
          return;
        }
      }
      const state = this.workers.reduce((least, candidate) => candidate.pending.size < least.pending.size ? candidate : least);
      if (state.pending.size >= REQUESTS_PER_WORKER) return;
      state.pending.add(key);
      state.worker.postMessage({ key, url: this.urlOf(ref) });
    }
  }

  private closeWorkers(): void {
    this.workers.forEach(({ worker }) => worker.terminate());
    this.workers = [];
  }

  private addWorker(): void {
    const state: WorkerState = { worker: this.startWorker(), pending: new Set() };
    state.worker.onmessage = (event: MessageEvent<DrawingReply>) => {
      // Sent just before its worker was closed.
      if (!this.workers.includes(state)) return;
      const { key, drawing } = event.data;
      state.pending.delete(key);
      // A reply for a loop that is no longer shown is dropped.
      if (this.wanted.has(key) && !this.givenUp) {
        if (drawing) this.keep(key, drawing);
        else this.giveUp();
      }
      this.advance();
    };
    state.worker.onerror = (event) => {
      event.preventDefault();
      this.workers = this.workers.filter((candidate) => candidate !== state);
      state.worker.terminate();
      this.giveUp();
      this.advance();
    };
    this.workers.push(state);
  }

  private keep(key: string, drawing: FieldDrawing): void {
    this.drawings.set(key, drawing);
    this.bytes += fieldDrawingBytes(drawing);
    // One loop's positions are close to equal in size, so the first few tell whether all will fit.
    if ((this.bytes / this.drawings.size) * this.wanted.size > this.byteLimit) this.giveUp();
  }

  private giveUp(): void {
    this.givenUp = true;
    this.drawings.clear();
    this.bytes = 0;
  }
}
