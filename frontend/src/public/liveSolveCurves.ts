import type { PublicSolveProgress } from './api';

/** A solved position on a curve that a running solve draws. */
export interface LiveCurveSample {
  /** Its number in the sweep, from 0, or null when the solver does not name it. */
  position: number | null;
  /** Electrical degrees. */
  angleDeg: number;
  values: number[];
}

export interface LiveCurve {
  /** In the order of their angles. */
  samples: LiveCurveSample[];
  /** The one that was solved last. */
  newest: LiveCurveSample | null;
  /** First and last angle of the finished curve, or null when the solver does not name them. */
  axisDeg: [number, number] | null;
}

/** What a running solve has worked out so far. Every value is final: the finished curves hold the same ones. */
export interface LiveSolveCurves {
  /** One value per position, in N·m. */
  torque: LiveCurve;
  /** Phases A, B and C, in V. */
  backEmf: LiveCurve;
}

const EMPTY_CURVE: LiveCurve = { samples: [], newest: null, axisDeg: null };
export const EMPTY_LIVE_SOLVE_CURVES: LiveSolveCurves = { torque: EMPTY_CURVE, backEmf: EMPTY_CURVE };

const LOADED_SWEEP_STAGES = new Set(['magneto2d_sweep', 'torque_sweep']);

function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' ? value as Record<string, unknown> : {};
}

function liveSample(position: unknown, angle: unknown, values: unknown[]): LiveCurveSample | null {
  const angleDeg = finiteNumber(angle);
  const numbers = values.map(finiteNumber);
  if (angleDeg === null || !numbers.length || numbers.includes(null)) return null;
  return { position: finiteNumber(position), angleDeg, values: numbers as number[] };
}

function withSamples(curve: LiveCurve, added: LiveCurveSample[], grid: Record<string, unknown>): LiveCurve {
  const first = finiteNumber(grid.first_angle_deg);
  const last = finiteNumber(grid.last_angle_deg);
  const namesAxis = curve.axisDeg === null && first !== null && last !== null && last > first;
  if (!added.length && !namesAxis) return curve;
  const angles = new Set(added.map((sample) => sample.angleDeg));
  return {
    samples: added.length
      ? [...curve.samples.filter((sample) => !angles.has(sample.angleDeg)), ...added].sort((left, right) => left.angleDeg - right.angleDeg)
      : curve.samples,
    newest: added[added.length - 1] ?? curve.newest,
    axisDeg: namesAxis ? [first, last] : curve.axisDeg,
  };
}

/** The curves after a progress event. Positions are solved side by side, so they arrive in any order. */
export function withLiveSolveProgress(curves: LiveSolveCurves, progress: PublicSolveProgress): LiveSolveCurves {
  const detail = record(progress.solver_detail);
  const torqueGrid = record(detail.torque_curve);
  const backEmfGrid = record(detail.back_emf_curve);
  // Only a loaded position has a torque to show: solves without current report 0 N·m.
  const loaded = LOADED_SWEEP_STAGES.has(progress.stage);
  const torque = loaded ? liveSample(torqueGrid.index, progress.angle_deg, [progress.torque_Nm]) : null;
  const backEmf = [
    loaded ? liveSample(null, progress.angle_deg, [progress.phase_a_V, progress.phase_b_V, progress.phase_c_V]) : null,
    ...(Array.isArray(backEmfGrid.samples) ? backEmfGrid.samples : []).map((entry) => {
      const { index, angle_deg: angleDeg, phase_V: phases } = record(entry);
      return liveSample(index, angleDeg, Array.isArray(phases) && phases.length === 3 ? phases : []);
    }),
  ].filter((sample): sample is LiveCurveSample => sample !== null);
  const next = {
    torque: withSamples(curves.torque, torque ? [torque] : [], torqueGrid),
    backEmf: withSamples(curves.backEmf, backEmf, backEmfGrid),
  };
  return next.torque === curves.torque && next.backEmf === curves.backEmf ? curves : next;
}

/** Whether the curve is solved between two samples that follow each other, or has positions still to come there. */
export function liveSamplesAreNeighbors(left: number | null | undefined, right: number | null | undefined): boolean {
  return left === null || left === undefined || right === null || right === undefined || right - left === 1;
}
