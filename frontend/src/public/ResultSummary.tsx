import { meshDensityLabel } from './meshLabels';
import { runConnection } from './windingConnection';
import { RunningPointCard } from './RunningPointCard';
import { ThermalSummaryCard } from './ThermalPanel';
import { useThermalRun } from './ThermalRun';
import { useId, type ReactNode } from 'react';
import { MotorConstants } from './MotorConstants';
import { LossesCard } from './LossesCard';
import { DqCard } from './DqCard';
import { ReverseFieldCard } from './ReverseFieldCard';
import { CoggingCard } from './CoggingCard';
import type { MaterialCatalog, MotorConfig, SolveResult } from './model';
import { rotorHistoryPositions } from './performance';
import {
  backEmfBasis,
  backEmfReadings,
  electricalFrequencyHz,
  electromagneticPower,
  formatVolts,
  formatFrequencyHz,
  loadingScaleMaxT,
  statorLoading,
  saturationKneeRangeT,
  sharedSparklinePaths,
  sparklinePath,
  solvedPhaseCurrent,
  torqueRange,
  torqueRippleView,
} from './resultMetrics';
import { formatSignificant, formatTorqueNm, torqueDecimals } from './numberFormat';
import { BENCHMARKS_URL } from './publishedBenchmarks';
import { PublishedMeasurement } from './PublishedMeasurement';

const TIMING_HELP = 'Solver time is the wall-clock time for meshing, solving and building the result. '
  + 'Total elapsed also covers playback images and saving, measured in the browser through receipt of the saved result.';
const SPARKLINE_WIDTH = 132;
const SPARKLINE_HEIGHT = 36;
// The Back EMF value is smaller than the torque hero's, so its sparkline is
// shorter and keeps the three headline values on one line.
const EMF_SPARKLINE_HEIGHT = 26;

function fixed(value: number | null | undefined, digits = 2): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—';
}

interface ResultSummaryProps {
  result: SolveResult;
  config: MotorConfig;
  /** The catalog with the project's custom steels, for the stator steel's knee. */
  materials: MaterialCatalog;
  sixStep: boolean;
  completeLoadedCycle: boolean;
  thdLabel: string;
  /** Every run setting, label then value, shown when Run settings is expanded. */
  settings: Array<{ label: string; value: string }>;
  /** The model assumptions note, shown under the settings when expanded. */
  assumptions: ReactNode;
}

function LoadingBar({ label, valueT, scaleMaxT, knee }: { label: string; valueT: number; scaleMaxT: number; knee: [number, number] | null }) {
  const share = (value: number) => `${(Math.min(Math.max(value, 0), scaleMaxT) / scaleMaxT) * 100}%`;
  return (
    <div className="public-loading-row">
      <div><span>{label}</span><strong>{fixed(valueT)} <small>T</small></strong></div>
      <div className="public-loading-track" role="img" aria-label={`${label} ${fixed(valueT)} T on a 0 to ${scaleMaxT} T scale`}>
        {knee && <span className="public-loading-knee" style={{ left: share(knee[0]), width: `calc(${share(knee[1])} - ${share(knee[0])})` }} />}
        <span className="public-loading-fill" style={{ width: share(valueT) }} />
      </div>
    </div>
  );
}

/**
 * The Results summary (#99 part B): the run settings and model assumptions as
 * one collapsed line (#110), the headline numbers with their conventions, motor constants, the
 * d/q point and magnetic loading side by side, the cogging sweep and the losses below them,
 * and the run timings demoted to one footer line.
 */
export function ResultSummary({
  result,
  config,
  materials,
  sixStep,
  completeLoadedCycle,
  thdLabel,
  settings,
  assumptions,
}: ResultSummaryProps) {
  const loadingHeadingId = useId();
  const assumptionsHeadingId = useId();
  // The same thermal state as Solve and the Thermal tab, so an estimate from earlier inputs says so here too.
  const thermal = useThermalRun(config, result, null);
  const { summary, solve_metadata: metadata } = result;
  const hasTorque = metadata.torque_sweep_computed !== false && summary.avg_torque_Nm !== null;
  const hasBackEmf = metadata.back_emf_computed !== false && summary.back_emf_fundamental_V !== null;
  const rpm = config.solve_params.rated_speed_rpm;
  const preview = sixStep && !completeLoadedCycle ? ' · preview only' : '';
  const range = torqueRange(result.torque_waveform.torque_Nm);
  // One precision for the average and its range, so the three numbers line up.
  const torquePlaces = torqueDecimals(summary.avg_torque_Nm, range?.min, range?.max);
  const ripple = torqueRippleView(result);
  const sparkline = sparklinePath(result.torque_waveform.torque_Nm, SPARKLINE_WIDTH, SPARKLINE_HEIGHT);
  // Phases A, B and C on one scale, in the Back EMF chart's colours.
  const emfSparklines = sharedSparklinePaths(
    [result.back_emf_waveform.phase_a_V, result.back_emf_waveform.phase_b_V, result.back_emf_waveform.phase_c_V],
    SPARKLINE_WIDTH,
    EMF_SPARKLINE_HEIGHT,
  );
  // Phase and line-to-line, as rms and peak: the headline's convention and the one papers and datasheets often quote.
  const connection = runConnection(result);
  const emfReadings = hasBackEmf ? backEmfReadings(result.back_emf_waveform, summary.back_emf_fundamental_V, connection) : null;
  const power = electromagneticPower(summary.avg_torque_Nm, rpm);
  const loading = statorLoading(summary);
  const scaleMaxT = loadingScaleMaxT(loading.map((peak) => peak.valueT));
  const knee = saturationKneeRangeT(materials, config.materials.stator_steel);
  const thd = summary.back_emf_thd_pct;
  const rotorPositions = rotorHistoryPositions(summary.rotor_iron_loss);
  const positionCounts = [
    ...(hasTorque ? [`Torque ${result.torque_waveform.electrical_angle_deg.length}`] : []),
    ...(hasBackEmf ? [`Back EMF ${result.back_emf_waveform.electrical_angle_deg.length}`] : []),
    ...(result.cogging_torque_waveform ? [`Cogging ${result.cogging_torque_waveform.electrical_angle_deg.length}`] : []),
    ...(summary.loss_breakdown ? [`Losses ${metadata.rotor_positions}`] : []),
    // The solved poses plus the closure solve, counted as the run plan counts them (#333).
    ...(rotorPositions ? [`Rotor iron loss ${rotorPositions}`] : []),
  ].join(' · ');
  const chips = [
    !hasTorque && !summary.loss_breakdown
      ? result.torque_speed_analysis ? 'Torque–speed map' : 'No-current analyses'
      : sixStep
      ? `${fixed(solvedPhaseCurrent(config, result))} A plateau`
      : `${fixed(solvedPhaseCurrent(config, result))} A ${config.solve_params.current_amplitude_convention}`,
    `${rpm.toLocaleString()} rpm · ${formatFrequencyHz(electricalFrequencyHz(rpm, config.rotor.pole_count))} Hz`,
    sixStep
      ? `${fixed(metadata.commutation_advance_deg ?? config.solve_params.commutation_advance_deg, 0)}° advance`
      : `${fixed(config.solve_params.current_angle_deg, 0)}° current angle`,
    sixStep ? 'Ideal six-step (120°)' : 'Sinusoidal',
    `${positionCounts ? `${positionCounts} positions` : result.torque_speed_analysis ? `${result.torque_speed_analysis.map.points.length} map points` : `${metadata.rotor_positions} preview position`} · ${meshDensityLabel(metadata.mesh_density) ?? 'native'} mesh`,
  ];
  // Solver, torque method and positions are in Run settings, so the footer
  // keeps only the timings.
  const timings = [
    `Solver ${fixed(summary.solve_time_s, 1)} s`,
    ...(result.workflow_elapsed_s != null ? [`total elapsed ${fixed(result.workflow_elapsed_s, 1)} s`] : []),
  ];

  const magneticLoading = (
    <section className="public-magnetic-loading" aria-labelledby={loadingHeadingId}>
      <h3 id={loadingHeadingId}>Magnetic loading</h3>
      {loading.map((peak) => <LoadingBar key={peak.label} label={peak.label} valueT={peak.valueT} scaleMaxT={scaleMaxT} knee={knee} />)}
      <p>
        Scale 0–{scaleMaxT} T.
        {knee ? ` Shaded: the stator steel's saturation knee, ${knee[0]}–${knee[1]} T.` : ' This steel declares no saturation knee.'}
      </p>
      {hasBackEmf && <p>{thd != null && Number.isFinite(thd) ? `${thdLabel} ${fixed(thd, 1)}%` : 'Back-EMF THD: not computed for this run'}</p>}
    </section>
  );
  const sizing = summary.sizing;
  const massParts = sizing ? [
    ['stator steel', sizing.stator_steel_mass_kg], ['rotor steel', sizing.rotor_steel_mass_kg],
    ['magnets', sizing.magnet_mass_kg], ['winding', sizing.winding_mass_kg],
  ].map(([label, kg]) => `${label} ${formatSignificant(kg as number | null | undefined)} kg`).join(', ') : '';
  return (
    <div className="public-result-summary">
      {metadata.run_setup && <p className="public-result-setup">Run setup: {metadata.run_setup.name} · version {metadata.run_setup.version}</p>}
      {result.torque_speed_analysis?.status === 'partial' && <p className="performance-message is-warning" role="status">
        Torque–speed map incomplete: completed analyses and points are saved. Review failed points under Torque–speed and run again to retry.
      </p>}
      <details className="public-run-settings">
        <summary>
          <span className="public-run-settings-label">Run settings</span>
          <ul className="public-operating-point" aria-label="Operating point">
            {chips.map((chip) => <li key={chip}>{chip}</li>)}
          </ul>
          <span className="public-run-settings-toggle" aria-hidden="true">Settings &amp; assumptions</span>
        </summary>
        <dl className="public-report-provenance">
          {settings.map(({ label, value }) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
        </dl>
        <section className="public-run-settings-assumptions" role="note" aria-labelledby={assumptionsHeadingId}>
          <h4 id={assumptionsHeadingId}>Model assumptions</h4>
          <div className="public-report-assumptions-body">{assumptions}</div>
        </section>
      </details>
      <div className="public-result-headline">
        {hasTorque && <article className="public-result-hero">
          <span>Average torque{preview}</span>
          <div>
            <strong>{formatTorqueNm(summary.avg_torque_Nm, torquePlaces)} <small>N·m</small></strong>
            {sparkline && (
              <svg viewBox={`0 0 ${SPARKLINE_WIDTH} ${SPARKLINE_HEIGHT}`} width={SPARKLINE_WIDTH} height={SPARKLINE_HEIGHT} aria-hidden="true">
                <path d={sparkline} />
              </svg>
            )}
          </div>
          <p title={ripple.note ?? undefined}>
            {ripple.ripplePct === null
              ? `${ripple.peakToPeakLabel} ${formatTorqueNm(ripple.peakToPeakNm)} N·m`
              : `Ripple ${fixed(ripple.ripplePct, 1)}%`}{preview}
            {range ? ` · ${formatTorqueNm(range.min, torquePlaces)} – ${formatTorqueNm(range.max, torquePlaces)} N·m` : ''}
          </p>
        </article>}
        {hasBackEmf && <article className="public-result-emf">
          <span>Back EMF</span>
          <div>
            <strong>{fixed(summary.back_emf_fundamental_V)} <small>V</small></strong>
            {emfSparklines.some(Boolean) && (
              <svg viewBox={`0 0 ${SPARKLINE_WIDTH} ${EMF_SPARKLINE_HEIGHT}`} width={SPARKLINE_WIDTH} height={EMF_SPARKLINE_HEIGHT} aria-hidden="true">
                {emfSparklines.map((path, index) => path && <path key={index} className={`phase-${'abc'[index]}`} d={path} />)}
              </svg>
            )}
          </div>
          <p title={connection === 'delta' ? 'Each delta winding sits between two leads, so its voltage is the line-to-line voltage.' : undefined}>
            Fundamental, rms {backEmfBasis(connection)} at {rpm.toLocaleString()} rpm
          </p>
          {emfReadings && (
            <table
              className="public-emf-readings"
              aria-label={`Back EMF in volts at ${rpm.toLocaleString()} rpm`}
              title="rms is the fundamental's, as in the headline. Peak is read from the solved waveform, harmonics included; peak-to-peak is twice it, as back-EMF is half-wave symmetric. Line is phase A − B, the terminals of a wye connection; a delta's terminals show the phase voltage without its third harmonic."
            >
              <thead>
                <tr><th scope="col"><span className="public-visually-hidden">Voltage</span></th><th scope="col">rms</th><th scope="col">peak</th></tr>
              </thead>
              <tbody>
                {emfReadings.map((reading) => (
                  <tr key={reading.label}>
                    <th scope="row">{reading.label}</th>
                    <td>{formatVolts(reading.rmsV)}</td>
                    <td>{formatVolts(reading.peakV)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </article>}
        {hasTorque && <article>
          <span>Electromagnetic power{preview}</span>
          <strong>{power ? power.text : '—'} <small>{power?.unit ?? ''}</small></strong>
          <p>Torque × speed, before losses</p>
        </article>}
        {sizing && <>
          {sizing.airgap_shear_stress_kPa != null && <article title={`Average torque / (2π · r² · stack), at the middle of the air gap, r = ${formatSignificant(sizing.airgap_radius_mm, 4)} mm`}>
            <span>Air-gap shear stress{preview}</span>
            <strong>{formatSignificant(sizing.airgap_shear_stress_kPa)} <small>kPa</small></strong>
            <p>Torque for the rotor’s size, at this current</p>
          </article>}
          {sizing.active_mass_kg != null && <article title={`${massParts}. Steel counts as solid over the stack.${sizing.steel_density_assumed ? ' A custom steel gives no density, so 7650 kg/m³ is used.' : ''}`}>
            <span>Active mass</span>
            <strong>{formatSignificant(sizing.active_mass_kg)} <small>kg</small></strong>
            <p>Steel, magnets and winding; no shaft, housing or bearings</p>
          </article>}
          {sizing.torque_per_active_mass_Nm_per_kg != null && <article>
            <span>Torque per active mass{preview}</span>
            <strong>{formatSignificant(sizing.torque_per_active_mass_Nm_per_kg)} <small>N·m/kg</small></strong>
            <p>At this current, not a peak or thermal limit</p>
          </article>}
        </>}
      </div>
      <PublishedMeasurement config={config} result={result} />
      <div className="public-result-detail">
        <MotorConstants summary={summary} connection={connection} variant="report" />
        {magneticLoading}
        <DqCard
          dq={summary.dq_flux_linkage}
          currentUnit={config.solve_params.current_amplitude_convention === 'peak' ? 'A peak' : 'A rms'}
          variant="report"
        />
        {/* Full width below the three compact cards: the cogging period and its harmonics (#185). */}
        <CoggingCard result={result} poleCount={config.rotor.pole_count} variant="report" />
        <ReverseFieldCard record={summary.magnet_reverse_field} />
        {/* Thermal starts from the losses, so it sits after every electromagnetic card and directly before them. */}
        <ThermalSummaryCard analysis={thermal.analysis} stale={thermal.stale} />
        <LossesCard
          loss={summary.loss_breakdown}
          table={summary.loss_table}
          iron={summary.iron_loss}
          rotor={summary.rotor_iron_loss}
          density={result.iron_loss_density}
          plot={result.field_line_plot}
          winding={summary.winding_resistance}
          slotCount={config.stator.slot_count}
          variant="report"
          map={false}
        />
        <RunningPointCard analysis={thermal.runningPoint} stale={thermal.runningPointStale} />
      </div>
      <p className="public-result-timings" title={TIMING_HELP}>{timings.join(' · ')}</p>
      <p className="public-result-benchmarks"><a href={BENCHMARKS_URL} target="_blank" rel="noreferrer">Benchmarks and published measurements</a></p>
    </div>
  );
}
