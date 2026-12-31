import { useEffect, useRef, useState } from 'react';

import { getPublicLoadedField, type PublicSolveProgress } from './api';
import type { PublicFieldLinePlot } from './model';
import type { PublicSolvedPosition } from './solveProgress';

/** One solved position of a running solve: its field, with the angle and torque of the same position. */
export interface RunningSolveField {
  plot: PublicFieldLinePlot;
  position: PublicSolvedPosition;
}

/**
 * Between two pictures the page rests this many times as long as the last one took, so that it takes little from the
 * solve. The longest rest keeps the map moving on a busy computer, where one picture can take seconds.
 */
const REST_PER_PICTURE = 4;
const SHORTEST_REST_MS = 500;
const LONGEST_REST_MS = 4000;
const HIDDEN_PAGE_CHECK_MS = 1000;

/**
 * The field of the newest solved position of a running solve, or null until there is one.
 *
 * A solve stores each position's field as it goes and names it in its progress. This reads one picture at a time and
 * then the newest one named by then, so positions are skipped, never queued, when drawing is slower than solving.
 * With `wanted` off it reads nothing and keeps the last picture.
 */
export function useRunningSolveField(solving: boolean, progress: PublicSolveProgress | null, wanted: boolean): RunningSolveField | null {
  const [shown, setShown] = useState<RunningSolveField | null>(null);
  const running = solving && progress !== null && progress.stage !== 'Validating';
  const newest = running ? progress.solved_position ?? null : null;
  const latest = useRef({ newest, wanted });
  latest.current = { newest, wanted };
  const readNextRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    if (!running) return undefined;
    const controller = new AbortController();
    let timer = 0;
    let reading = false;
    let lastId: string | null = null;
    let restUntil = 0;
    const readNext = () => {
      // Before the timer is cleared: until a picture is drawn, it is the one that ends the reading.
      if (reading) return;
      window.clearTimeout(timer);
      const next = latest.current.newest;
      if (!latest.current.wanted || !next || next.artifactId === lastId) return;
      const rest = document.visibilityState === 'hidden' ? HIDDEN_PAGE_CHECK_MS : restUntil - performance.now();
      if (rest > 0) {
        timer = window.setTimeout(readNext, rest);
        return;
      }
      reading = true;
      lastId = next.artifactId;
      const startedAt = performance.now();
      getPublicLoadedField(next.artifactId, controller.signal)
        .then((plot) => {
          if (!controller.signal.aborted) setShown({ plot, position: next });
        })
        .catch(() => {
          // A picture that cannot be read is skipped: the next one named takes its place.
        })
        .finally(() => {
          if (controller.signal.aborted) return;
          // After the picture is drawn, so that drawing counts towards the rest.
          timer = window.setTimeout(() => {
            reading = false;
            const now = performance.now();
            restUntil = now + Math.min(LONGEST_REST_MS, Math.max(SHORTEST_REST_MS, REST_PER_PICTURE * (now - startedAt)));
            readNext();
          }, 0);
        });
    };
    readNextRef.current = readNext;
    readNext();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      readNextRef.current = null;
      setShown(null);
    };
  }, [running]);

  const newestId = newest?.artifactId ?? null;
  useEffect(() => { readNextRef.current?.(); }, [newestId, wanted]);

  return running ? shown : null;
}
