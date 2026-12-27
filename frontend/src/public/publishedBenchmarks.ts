import { createPublicExampleDesign, type PublicExampleId } from './exampleDesigns';
import type { MotorConfig, SolveResult } from './model';
import { lineBackEmfWaveforms, waveformMeasure } from './resultMetrics';
import { runConnection } from './windingConnection';

/** The list of benchmarks and published measurements every result links to. */
export const BENCHMARKS_URL = 'https://github.com/coilemdev/coilem/blob/main/docs/benchmarks/README.md';

/** Bench values a paper reports for a bundled motor. docs/benchmarks/README.md lists the same numbers. */
export interface PublishedBenchmark {
  exampleId: PublicExampleId;
  source: string;
  url: string;
  lineBackEmfPeakV: number;
  torqueNm: number;
  note: string;
}

export const PUBLISHED_BENCHMARKS: readonly PublishedBenchmark[] = [
  {
    exampleId: 'joint-outrunner-36s40p',
    source: 'Zhang et al., Electronics 12(2):397 (2023)',
    url: 'https://doi.org/10.3390/electronics12020397',
    lineBackEmfPeakV: 7.3,
    torqueNm: 0.21,
    note: 'The paper’s two values imply magnet flux linkages about 16% apart, so no model matches both. M350-50A stands in for its 20WTG1500 steel, and the paper gives no remanence for its N38SH magnets.',
  },
  {
    exampleId: 'drone-outrunner-36s40p-b',
    source: 'Koo & Shin, Energies 19(16):3845 (2026)',
    url: 'https://doi.org/10.3390/en19163845',
    lineBackEmfPeakV: 8.86,
    torqueNm: 1.56,
    note: 'The motor is delta-connected: the back-EMF is the voltage between two leads.',
  },
];

/** One text for equal values: keys sorted, unset fields dropped. */
function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (!value || typeof value !== 'object') return JSON.stringify(value ?? null);
  return `{${Object.entries(value)
    .filter(([, entry]) => entry !== null && entry !== undefined)
    .sort(([a], [b]) => (a < b ? -1 : 1))
    .map(([key, entry]) => `${key}:${canonical(entry)}`)
    .join(',')}}`;
}

/** What a measurement depends on: the motor and its operating point, not the mesh or the sweep. */
export function measuredConditions(config: MotorConfig): string {
  const params = config.solve_params;
  const rms = params.current_amplitude_convention === 'peak' ? params.current_amplitude_A / Math.SQRT2 : params.current_amplitude_A;
  return canonical({
    topology: config.topology,
    layout: config.rotor_layout ?? 'inner',
    stator: config.stator,
    rotor: config.rotor,
    winding: { ...config.winding, wire: null, connection: config.winding.connection ?? 'wye' },
    materials: [config.materials.stator_steel, config.materials.rotor_steel, config.materials.magnet_grade],
    current: rms.toFixed(6),
    angle: params.current_angle_deg,
    rpm: params.rated_speed_rpm,
    drive: params.excitation_mode,
    magnets: params.magnet_temperature_C ?? null,
  });
}

/** The published bench values for this motor at this operating point, if a bundled example has them. */
export function publishedBenchmarkFor(config: MotorConfig): PublishedBenchmark | null {
  const conditions = measuredConditions(config);
  return PUBLISHED_BENCHMARKS.find((entry) => measuredConditions(createPublicExampleDesign(entry.exampleId).config) === conditions) ?? null;
}

export interface PublishedComparisonRow {
  label: string;
  unit: string;
  measured: number;
  solved: number;
  differencePct: number;
}

/** Measured beside solved, for the values this run computed. */
export function publishedComparison(benchmark: PublishedBenchmark, result: SolveResult): PublishedComparisonRow[] {
  const { summary, solve_metadata: metadata, back_emf_waveform: emf } = result;
  const linePeak = metadata.back_emf_computed !== false && emf.electrical_angle_deg.length > 1
    ? waveformMeasure(emf.electrical_angle_deg, lineBackEmfWaveforms(emf, runConnection(result)).ab, 'peak') : null;
  const row = (label: string, unit: string, measured: number, solved: number | null | undefined): PublishedComparisonRow[] => (
    typeof solved === 'number' && Number.isFinite(solved)
      ? [{ label, unit, measured, solved, differencePct: (solved / measured - 1) * 100 }] : []
  );
  return [
    ...row('Line back-EMF, peak', 'V', benchmark.lineBackEmfPeakV, linePeak),
    ...row('Average torque', 'N·m', benchmark.torqueNm, metadata.torque_sweep_computed === false ? null : summary.avg_torque_Nm),
  ];
}
