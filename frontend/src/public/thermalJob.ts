import { streamRunningPoint, streamThermalRating, type PublicSolveProgress } from './api';
import type { ThermalAnalysis } from './thermal';

interface ThermalJob { key: string; kind: 'rating' | 'running'; phase: 'running' | 'done' | 'error'; stage: string; done?: number; total?: number; analysis?: ThermalAnalysis; error?: string }
let job: ThermalJob | null = null;
const listeners = new Set<(value: ThermalJob | null) => void>();
const emit = () => listeners.forEach((listener) => listener(job));
export const currentThermalJob = () => job;
export function subscribeThermalJob(listener: (value: ThermalJob | null) => void) { listeners.add(listener); return () => { listeners.delete(listener); }; }
/** Where a run's latest result of each kind is remembered, so that no kind replaces another. */
export const thermalSlot = (key: string, kind: ThermalAnalysis['kind']) => (kind === 'point' ? key : `${key}.${kind}`);
export function rememberThermal(key: string, analysis: ThermalAnalysis) {
  try { localStorage.setItem(thermalSlot(key, analysis.kind), analysis.id); } catch { /* Storage can be disabled; the in-memory job still works. */ }
  window.dispatchEvent(new Event('coilem-thermal-updated'));
}
/** Only one job of either kind runs at a time: both use the solver. */
export function startThermalJob(key: string, body: Record<string, unknown>, kind: ThermalJob['kind'] = 'rating'): boolean {
  if (job?.phase === 'running') return false;
  job = {key, kind, phase: 'running', stage: 'Starting'}; emit();
  (kind === 'rating' ? streamThermalRating : streamRunningPoint)(body, {
    onProgress: (progress: PublicSolveProgress) => {
      // The thermal stream counts its own steps: `done` of `total` within the stage it names.
      const { done, total } = progress as unknown as { done?: number; total?: number };
      job = {key, kind, phase: 'running', stage: progress.stage, done, total}; emit();
    },
    onComplete: (value) => { const analysis = value as unknown as ThermalAnalysis; job = {key, kind, phase: 'done', stage: 'Complete', analysis}; rememberThermal(key, analysis); emit(); },
    onError: (error) => { job = {key, kind, phase: 'error', stage: 'Stopped', error: error.message}; emit(); },
  });
  return true;
}
