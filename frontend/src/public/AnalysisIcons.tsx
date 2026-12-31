import type { ReactNode } from 'react';
import type { AnalysisKey } from './analysisOptions';

/** One electrical cycle across the icon, shifted by a share of the cycle. */
function wave(shift: number): string {
  return Array.from({ length: 27 }, (_, i) => (
    `${i ? 'L' : 'M'}${3 + i} ${(16 - 9 * Math.sin(2 * Math.PI * (i / 26 - shift))).toFixed(2)}`
  )).join('');
}

// Each icon draws the machine or the axes in the text color and what the analysis finds in the accent color ("hot").
const DRAWINGS: Record<AnalysisKey, ReactNode> = {
  // A rotor with the turning force around it.
  torque_sweep: <>
    <circle cx="16" cy="16" r="6" /><circle className="is-solid" cx="16" cy="16" r="1.6" />
    <path className="is-hot" d="M12.2 26.3A11 11 0 1 1 24.6 9.1M25 3.4V9.3H19" />
  </>,
  // The voltages of three phases.
  back_emf: <>
    <path className="is-faint" d="M3 16H29" /><path className="is-faint" d={wave(1 / 3)} /><path className="is-faint" d={wave(2 / 3)} />
    <path className="is-hot" d={wave(0)} />
  </>,
  // Two stator teeth pull a magnet to and fro.
  cogging_torque: <>
    <path d="M3 4.5H29M5 4.5V13H12V4.5M20 4.5V13H27V4.5" />
    <path className="is-hot" d="M9.5 17H22.5V22.5H9.5ZM16 17V22.5M8.5 27.5H23.5M11 25L8.5 27.5L11 30M21 25L23.5 27.5L21 30" />
  </>,
  // Heat.
  losses_efficiency: <>
    <path className="is-hot" d="M17 3C17.6 9 24.5 12 24.5 19.5A8.5 8.5 0 0 1 7.5 19.5C7.5 15.8 9.4 13.4 11.3 11.8C11.5 14 12.3 15.3 13.6 16C13 11.2 14 6.4 17 3Z" />
    <path d="M16.4 18.5C16.8 20.8 19 21.4 19 23.8A3 3 0 0 1 13 23.8C13 21.6 15.2 20.9 16.4 18.5Z" />
  </>,
  // The rotor's steel with its magnets.
  rotor_iron_loss: <>
    <circle className="is-hot" cx="16" cy="16" r="12" /><circle cx="16" cy="16" r="3" />
    <path d="M11.5 8H20.5M11.5 24H20.5M8 11.5V20.5M24 11.5V20.5" />
  </>,
  // The torque limit over speed, with lines of equal efficiency under it.
  torque_speed_envelope: <>
    <path d="M4.5 3.5V27.5H29" />
    <path className="is-hot" d="M4.5 7.5H13C19 8.5 24 14 27 22.5" />
    <path className="is-faint" d="M9 17.5C9 13.4 13 12 16 13.4C19.6 15 21.2 19 19.4 21.4C17.4 24 9 22.6 9 17.5ZM12.4 17.8C12.4 16 14.2 15.6 15.4 16.4C16.8 17.4 17.2 19 16.2 19.8C15 20.7 12.4 19.8 12.4 17.8Z" />
  </>,
};

/** A small drawing of what an analysis finds. The name beside it carries the meaning, so screen readers skip it. */
export function AnalysisIcon({ analysis }: { analysis: AnalysisKey }) {
  return <svg className="public-analysis-icon" viewBox="0 0 32 32" aria-hidden="true" focusable="false">{DRAWINGS[analysis]}</svg>;
}
