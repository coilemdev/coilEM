import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { getLatestThermalAnalysis, listPublicRuns, loadPublicRunComparison, type PublicRunListRecord } from './api';
import { RUNS_CHANGED_EVENT, formatRunTime, runKey } from './runRecords';
import { compareRunDq, type ComparisonDqCell } from './dqComparison';
import type { PublicFieldLinePlot, SolveResult } from './model';
import { previousCompletedRun, type ComparisonFields, type ComparisonLossCell, type ComparisonResult } from './runComparison';
import type { ComparisonInputs } from './runInputChanges';
import { RunInputChanges } from './RunChangesTable';
import { COMPARISON_STYLES, addComparisonRun, compareMultipleLosses, compareMultipleTiming, initialComparisonSelection, pinComparisonBaseline, reconcileComparisonSelection, removeComparisonRun, selectComparisonRun, type ComparisonSlotId } from './multiRunComparison';
import { formatSignificant, torqueDecimals } from './numberFormat';
import { WaveformChart } from './WaveformChart';
import { InfoTip } from './Popover';
import { COMPARISON_METRICS as METRICS, actualMeshProvenance, actualPositionsProvenance, actualTorqueProvenance, excitationProvenance } from './comparisonMetrics';
import { comparisonCsv, comparisonCsvFilename } from './comparisonCsv';
import { formatSeconds } from './solveTime';
import { StatusDot } from './OutputStatusBadge';
import { ComparisonCells, ComparisonHeader } from './ComparisonTable';
import { comparisonPercentDelta as percentDelta, comparisonSignificantDelta as lossDelta } from './comparisonNumbers';
import { RunEnvelopeComparison, type EnvelopeComparisonState } from './RunEnvelopeComparison';
import { RunFieldComparison, type FieldComparisonState } from './RunFieldComparison';
import { RUNNING_POINT_TITLE } from './RunningPointCard';
import { compareRunningPoints, type RunRunningPoint, type RunningComparisonRow } from './runningComparison';
import { differenceIn, temperatureIn, unitSymbol, type TemperatureUnit } from './thermalUnits';
import { useTemperatureUnit } from './useTemperatureUnit';

interface LoadedRun {
  record: PublicRunListRecord;
  result: ComparisonResult;
  inputs?: ComparisonInputs | null;
  fields?: ComparisonFields | null;
}

interface PublicRunComparisonProps {
  currentResult?: SolveResult | null;
  compareWithPrevious?: boolean;
}

function solverLabel(solverName: string | null | undefined): string {
  if (!solverName) return 'Unknown solver';
  if (solverName.toLowerCase().startsWith('magneto2d')) return 'Magneto2D';
  return solverName;
}

function isMagneto2dRun(run: PublicRunListRecord): boolean {
  return run.solver_name?.toLowerCase().startsWith('magneto2d') === true;
}

function runLabel(run: PublicRunListRecord): string {
  const name = run.project_name || run.project_slug;
  const timestamp = formatRunTime(run.completed_at, run.run_id);
  return `${name} · ${run.run_setup?.name || 'Setup not recorded'} · ${timestamp}`;
}

function apiErrorMessage(reason: unknown, fallback: string): string {
  if (reason && typeof reason === 'object' && 'message' in reason) {
    return String((reason as { message: unknown }).message);
  }
  return reason instanceof Error ? reason.message : fallback;
}

function number(value: number | null | undefined, digits = 2): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—';
}

function delta(left: number | null | undefined, right: number | null | undefined, digits = 2): string {
  if (typeof left !== 'number' || typeof right !== 'number' || !Number.isFinite(left) || !Number.isFinite(right)) return '—';
  const difference = right - left;
  const rounded = Number(difference.toFixed(digits));
  return `${rounded > 0 ? '+' : ''}${rounded.toFixed(digits)}`;
}

/** A count such as mesh elements or solves, with thousands separators. */
const count = (value: number) => Math.round(value).toLocaleString('en-US');

function timingValue(value: number | null, unit: string): string {
  return value === null ? 'Not recorded' : unit === 's' ? formatSeconds(value) : count(value);
}

function lossNumber(value: number, unit: string): string {
  return unit === '%' ? value.toFixed(1) : formatSignificant(value);
}

function LossComparisonValue({ cell, label, unit }: { cell: ComparisonLossCell; label: string; unit: string }) {
  return <>
    <span className="public-run-compare-loss-value">{cell.value === null ? cell.missing : <>{lossNumber(cell.value, unit)} <small>{unit}</small></>}</span>
    {cell.status && <StatusDot status={cell.status} label={label} reason={cell.reason || 'No status reason was recorded.'} />}
    {cell.partial && <small className="public-run-compare-loss-partial">Partial <InfoTip label={`${label} partial output`}>This recorded shaft output excludes the unavailable iron loss. Deltas require the same loss basis in both runs.</InfoTip></small>}
  </>;
}

function RunningComparisonValue({ cell, row, label, unit }: { cell: ComparisonLossCell; row: RunningComparisonRow; label: string; unit: TemperatureUnit }) {
  return <>
    <span className="public-run-compare-loss-value">{cell.value === null ? cell.missing : row.unit === 'C'
      ? <>{temperatureIn(cell.value, unit).toFixed(1)} <small>{unitSymbol(unit)}</small></> : <>{lossNumber(cell.value, row.unit)} <small>{row.unit}</small></>}</span>
    {cell.reason && <InfoTip label={`${label} ${row.label} availability`}>{cell.reason}</InfoTip>}
  </>;
}

function runningDifference(row: RunningComparisonRow, index: number, unit: TemperatureUnit) {
  const before = row.cells[0].value, after = row.cells[index].value;
  if (!row.comparable[index] || before === null || after === null) return { absolute: row.basisNotes[index] && after !== null && before !== null
    ? <>— <InfoTip label={`${row.label}: different loss basis`}>{row.basisNotes[index]}</InfoTip></> : '—', percent: '—' };
  if (row.unit !== 'C') return { absolute: <>{lossDelta(before, after, row.unit)} <small>{row.unit === '%' ? 'pp' : row.unit}</small></>, percent: percentDelta(before, after) };
  const change = Number(differenceIn(after - before, unit).toFixed(1));
  return { absolute: <>{change > 0 ? '+' : change < 0 ? '−' : ''}{Math.abs(change).toFixed(1)} <small>{unitSymbol(unit)}</small></>, percent: '—' };
}

function DqComparisonValue({ cell, label, unit }: { cell: ComparisonDqCell; label: string; unit: string }) {
  return <>
    {cell.value === null ? <>{cell.missing}{cell.reason && cell.status?.status !== 'unavailable' && <InfoTip label={`${label} availability`}>{cell.reason}</InfoTip>}</>
      : <>{formatSignificant(cell.value)} <small>{unit}</small></>}
    {cell.status && <StatusDot status={cell.status.status} label={label} reason={cell.status.reason || 'No status reason was recorded.'} />}
  </>;
}

function timingDelta(before: number | null, after: number | null, unit: string): string {
  if (before === null || after === null) return '—';
  if (unit !== 's') {
    const change = Math.round(after - before);
    return `${change > 0 ? '+' : ''}${count(change)}`;
  }
  const difference = after - before;
  return `${difference > 0 ? '+' : difference < 0 ? '−' : ''}${formatSeconds(Math.abs(difference))}`;
}

function coggingCoverage(label: string, waveform: ComparisonResult['cogging_torque_waveform']): string {
  if (!waveform) return `${label} not recorded`;
  const angles = waveform.electrical_angle_deg;
  return `${label} ${Number(Math.min(...angles).toFixed(3))}–${Number(Math.max(...angles).toFixed(3))}° electrical`;
}

function sameAngleGrid(left: number[], right: number[]): boolean {
  return left.length === right.length && left.every((angle, index) => Math.abs(angle - right[index]) <= 1e-6);
}

function samplingLabel(runs: Array<{ label: string; angles: number[] }>): string {
  const first = runs[0]?.angles || [];
  if (first.length && runs.every(run => sameAngleGrid(first, run.angles))) {
    const step = first.length >= 2 ? first[1] - first[0] : 0;
    return `${first.length} shared positions${step > 0 ? ` · ${step.toFixed(1)}° step` : ''}`;
  }
  return runs.map(run => `${run.label} ${run.angles.length ? `${run.angles.length} positions` : 'not computed'}`).join(' · ');
}

interface ComparisonColumn extends LoadedRun {
  /** The run at its own temperatures, when that was calculated. */
  running: RunRunningPoint;
  id: ComparisonSlotId;
  label: string;
  color: string;
  dashArray?: string;
  title: string;
}

export function PublicRunComparison({ currentResult, compareWithPrevious = false }: PublicRunComparisonProps) {
  const currentSaved = currentResult?.saved_run;
  const [records, setRecords] = useState<PublicRunListRecord[]>([]);
  const [temperatureUnit] = useTemperatureUnit();
  const [selection, setSelection] = useState(() => initialComparisonSelection());
  const selectionContext = useRef<string | null>(null);
  const [loadErrors, setLoadErrors] = useState<Record<string, string>>({});
  const [runsLoaded, setRunsLoaded] = useState(false);
  const [loaded, setLoaded] = useState<Record<string, LoadedRun>>({});
  // Read apart from the saved solve, which never changes: a running point can be calculated again at any time.
  const [runningPoints, setRunningPoints] = useState<Record<string, RunRunningPoint>>({});
  const [thermalUpdates, setThermalUpdates] = useState(0);
  const comparisonRequests = useRef(new Map<string, Promise<LoadedRun>>());
  const fieldCache = useRef(new Map<string, PublicFieldLinePlot>());
  const [error, setError] = useState<string | null>(null);
  const [exportNotice, setExportNotice] = useState<string | null>(null);
  const [plotChoice, setPlot] = useState<'auto' | 'torque' | 'back-emf' | 'cogging' | 'torque-speed' | 'fields'>('auto');
  const [hiddenSeriesKeys, setHiddenSeriesKeys] = useState<string[]>([]);
  const [envelopeState, setEnvelopeState] = useState<EnvelopeComparisonState>({ limit: 'peak', quantity: 'torque', hidden: [], speed: 0 });
  const [fieldState, setFieldState] = useState<FieldComparisonState>({ position: 'snapshot', source: 'resultant' });

  const refreshRuns = useCallback(async (): Promise<void> => {
    const payload = await listPublicRuns();
    setRecords(payload.runs.filter((run) => run.status === 'complete' && isMagneto2dRun(run)));
    setRunsLoaded(true);
    setError(null);
  }, []);

  useEffect(() => {
    let active = true;
    void refreshRuns().then(() => {
      if (!active) return;
    }).catch((reason: unknown) => {
      if (active) setError(apiErrorMessage(reason, 'Saved runs could not be listed.'));
    });
    return () => { active = false; };
  }, [refreshRuns]);
  // A run deleted in Previous runs leaves this list: read it again rather than offer a run that is gone.
  useEffect(() => {
    const listAgain = () => { void refreshRuns().catch(() => undefined); };
    window.addEventListener(RUNS_CHANGED_EVENT, listAgain);
    return () => window.removeEventListener(RUNS_CHANGED_EVENT, listAgain);
  }, [refreshRuns]);

  const currentKey = currentSaved ? runKey(currentSaved) : '';
  const currentRecord = records.find(run => runKey(run) === currentKey);
  const previousRecord = currentRecord ? previousCompletedRun(records, currentRecord) : undefined;
  const previousKey = previousRecord ? runKey(previousRecord) : '';

  useEffect(() => {
    if (!runsLoaded) return;
    const context = `${compareWithPrevious}:${currentKey}`;
    const available = new Set(records.map(runKey));
    if (selectionContext.current !== context) {
      selectionContext.current = context;
      const baseline = compareWithPrevious ? previousKey : available.has(currentKey) ? currentKey : records[0] ? runKey(records[0]) : '';
      const candidate = compareWithPrevious ? available.has(currentKey) ? currentKey : '' : records.find(run => runKey(run) !== baseline);
      setSelection(initialComparisonSelection(baseline, typeof candidate === 'string' ? candidate : candidate ? runKey(candidate) : ''));
    } else setSelection(previous => reconcileComparisonSelection(previous, available));
  }, [compareWithPrevious, currentKey, previousKey, records, runsLoaded]);

  const selectedKeys = useMemo(() => selection.slots.map(slot => slot.key).filter(Boolean), [selection]);
  useEffect(() => {
    if (!records.length) return;
    const missing = selectedKeys.filter(key => !loaded[key] && !loadErrors[key])
      .map(key => records.find(record => runKey(record) === key)).filter((record): record is PublicRunListRecord => Boolean(record));
    if (!missing.length) return;
    let active = true;
    void Promise.allSettled(missing.map(record => {
      const key = runKey(record);
      let request = comparisonRequests.current.get(key);
      if (!request) {
        request = loadPublicRunComparison(record.project_slug, record.run_id)
          .then(payload => ({ record, result: payload.result, inputs: payload.inputs, fields: payload.fields }))
          .catch(reason => { comparisonRequests.current.delete(key); throw reason; });
        comparisonRequests.current.set(key, request);
      }
      return request;
    })).then(outcomes => {
      if (!active) return;
      setLoaded(previous => {
        const next = { ...previous };
        let changed = false;
        outcomes.forEach((outcome, index) => {
          if (outcome.status === 'fulfilled') { next[runKey(missing[index])] = outcome.value; changed = true; }
        });
        return changed ? next : previous;
      });
      setLoadErrors(previous => {
        const next = { ...previous };
        outcomes.forEach((outcome, index) => {
          if (outcome.status === 'rejected') next[runKey(missing[index])] = apiErrorMessage(outcome.reason, 'This saved run could not be loaded.');
        });
        return next;
      });
    });
    return () => { active = false; };
  }, [selectedKeys, records, loaded, loadErrors]);

  useEffect(() => {
    const readAgain = () => setThermalUpdates(count => count + 1);
    window.addEventListener('coilem-thermal-updated', readAgain);
    return () => window.removeEventListener('coilem-thermal-updated', readAgain);
  }, []);
  // Keeps only the runs on screen, so a run that comes back later is read again instead of showing an old calculation.
  useEffect(() => {
    let active = true;
    const selected = selectedKeys.map(key => records.find(record => runKey(record) === key)).filter((record): record is PublicRunListRecord => Boolean(record));
    void Promise.all(selected.map(async (record): Promise<[string, RunRunningPoint]> => {
      // A run without this calculation answers null. One that cannot be read says so and does not stop the comparison.
      const point = await getLatestThermalAnalysis(record.project_slug, record.run_id, 'running')
        .then((saved): RunRunningPoint => saved?.result.kind === 'running_point' ? saved.result : null, (): RunRunningPoint => 'unreadable');
      return [runKey(record), point];
    })).then(points => { if (active) setRunningPoints(Object.fromEntries(points)); });
    return () => { active = false; };
  }, [selectedKeys, records, thermalUpdates]);

  const baselineSlot = selection.slots.find(slot => slot.id === selection.baselineId)!;
  const orderedSlots = [baselineSlot, ...selection.slots.filter(slot => slot.id !== selection.baselineId)];
  const ready = selection.slots.every(slot => slot.key && loaded[slot.key] && runningPoints[slot.key] !== undefined);
  const runs: ComparisonColumn[] = ready ? orderedSlots.map(slot => ({ ...loaded[slot.key], running: runningPoints[slot.key], title: runLabel(loaded[slot.key].record), ...COMPARISON_STYLES.find(style => style.id === slot.id)! })) : [];
  const noPrevious = compareWithPrevious && runsLoaded && !previousKey && !baselineSlot.key;
  const selectionErrors = selection.slots.filter(slot => loadErrors[slot.key]);
  const loadingStatus = error || selectionErrors.length ? null : !runsLoaded ? 'Loading saved runs…'
    : selectedKeys.length === selection.slots.length && !ready ? 'Preparing comparison…' : null;
  const unused = records.find(record => !selectedKeys.includes(runKey(record)));
  useEffect(() => { setExportNotice(null); }, [selection]);
  const exportCsv = () => {
    if (!ready || error || selectionErrors.length) return;
    let url: string | null = null;
    try {
      url = URL.createObjectURL(new Blob([comparisonCsv(runs)], { type: 'text/csv;charset=utf-8' }));
      const link = document.createElement('a');
      link.href = url;
      link.download = comparisonCsvFilename(runs);
      document.body.append(link);
      link.click();
      link.remove();
      setExportNotice(`Exported ${runs.length} runs with ${runs[0].label} as the baseline.`);
    } catch (reason: unknown) {
      setExportNotice(apiErrorMessage(reason, 'The comparison CSV could not be exported.'));
    } finally {
      if (url) window.setTimeout(() => URL.revokeObjectURL(url!), 1000);
    }
  };
  const changeSelection = (id: ComparisonSlotId, key: string) => {
    setSelection(previous => selectComparisonRun(previous, id, key));
    setHiddenSeriesKeys([]);
    setEnvelopeState(previous => ({ ...previous, hidden: [] }));
  };
  const torqueSeries = runs.map(run => ({ id: `${run.id}:${runKey(run.record)}`, label: `${run.label} · ${solverLabel(run.result.solve_metadata.solver_name)} · ${run.record.project_name || run.record.project_slug}`,
    angles: run.result.torque_waveform.electrical_angle_deg, values: run.result.torque_waveform.torque_Nm, color: run.color, dashArray: run.dashArray }));
  const emfSeries = runs.flatMap(run => {
    const style = COMPARISON_STYLES.find(style => style.id === run.id)!;
    return (['a', 'b', 'c'] as const).map((phase, index) => ({ id: `${run.id}:${runKey(run.record)}:phase-${phase}`,
      label: `${run.label} · ${solverLabel(run.result.solve_metadata.solver_name)} · Phase ${phase.toUpperCase()}`,
      legendLabel: `Phase ${phase.toUpperCase()}`, groupLabel: `${run.label} · ${solverLabel(run.result.solve_metadata.solver_name)}`,
      angles: run.result.back_emf_waveform.electrical_angle_deg, values: run.result.back_emf_waveform[`phase_${phase}_V`], color: style.phases[index], dashArray: run.dashArray }));
  });
  const coggingSeries = runs.map(run => ({ id: `cogging-${run.id}:${runKey(run.record)}`, label: `${run.label} · ${run.inputs?.run_setup?.name || run.record.project_name || run.record.project_slug}`,
    angles: run.result.cogging_torque_waveform?.electrical_angle_deg || [], values: run.result.cogging_torque_waveform?.torque_Nm || [], color: run.color, dashArray: run.dashArray }));
  const differencesFor = (series: typeof torqueSeries) => series.slice(1).map((item, index) => ({ minuendKey: item.id, subtrahendKey: series[0].id, label: `${runs[index + 1].label} − ${runs[0].label}` }));
  const torqueAvailable = torqueSeries.some(series => series.angles.length >= 2 && series.values.length === series.angles.length);
  const emfAvailable = emfSeries.some(series => series.angles.length >= 2 && series.values.length === series.angles.length);
  const coggingAvailable = coggingSeries.some(series => series.angles.length >= 2 && series.values.length === series.angles.length);
  const automaticPlot = torqueAvailable ? 'torque' : emfAvailable ? 'back-emf' : coggingAvailable ? 'cogging' : 'torque-speed';
  const selectedPlotAvailable = plotChoice === 'torque-speed' || plotChoice === 'fields'
    || (plotChoice === 'torque' && torqueAvailable) || (plotChoice === 'back-emf' && emfAvailable) || (plotChoice === 'cogging' && coggingAvailable);
  const plot = selectedPlotAvailable ? plotChoice : automaticPlot;
  const timing = ready ? compareMultipleTiming(runs.map(run => run.result)) : null;
  const losses = ready ? compareMultipleLosses(runs.map(run => run.result)) : [];
  const running = compareRunningPoints(runs.map(run => run.running), runs.map(run => run.label));
  const dq = compareRunDq(runs.map(run => run.result));
  return (
    <section className="public-run-compare" aria-label="Compare saved runs">
      <div className="public-run-compare-heading">
        <div><span className="eyebrow">Run comparison</span><p>Pin a baseline and compare recorded inputs and results. Each delta is relative to the pinned run.</p></div>
        <button type="button" className="public-run-compare-export" disabled={!ready || Boolean(error) || selectionErrors.length > 0} onClick={exportCsv}
          title="Export the selected runs, recorded inputs, comparison tables and waveform samples. No new solve is started.">Export CSV</button>
      </div>
      {exportNotice && <p className="public-run-compare-notice" role="status" aria-live="polite">{exportNotice}</p>}
      <div className="public-run-compare-selectors" aria-busy={Boolean(loadingStatus)}>
        {selection.slots.map(slot => {
          const style = COMPARISON_STYLES.find(style => style.id === slot.id)!;
          const baseline = slot.id === selection.baselineId;
          return <div key={slot.id} className={`public-run-compare-choice${baseline ? ' is-baseline' : ''}`} data-comparison-slot={slot.id}>
            <label><span style={{ color: style.color }}>{style.label} · {baseline ? 'baseline' : 'candidate'}</span>
              <select value={runsLoaded ? slot.key : ''} disabled={!runsLoaded} onChange={event => changeSelection(slot.id, event.target.value)}>
                {(!runsLoaded || !slot.key) && <option value="">{runsLoaded ? baseline ? 'Choose a baseline' : 'Choose a candidate' : 'Loading saved runs…'}</option>}
                {records.map(record => <option key={runKey(record)} value={runKey(record)} disabled={selection.slots.some(other => other.id !== slot.id && other.key === runKey(record))}>{runLabel(record)}</option>)}
              </select>
            </label>
            <div className="public-run-compare-choice-actions">
              {baseline ? <span className="public-run-compare-pinned">Pinned baseline</span> : <button type="button" disabled={!slot.key || !runsLoaded} onClick={() => setSelection(previous => pinComparisonBaseline(previous, slot.id))} aria-label={`Pin ${style.label} as baseline`}>Pin as baseline</button>}
              <button type="button" disabled={baseline || selection.slots.length <= 2} aria-label={`Remove ${style.label} from comparison`} onClick={() => setSelection(previous => removeComparisonRun(previous, slot.id))}>Remove</button>
            </div>
            {loadErrors[slot.key] && <div className="public-run-compare-load-error" role="alert">{style.label}: {loadErrors[slot.key]} <button type="button" onClick={() => setLoadErrors(previous => { const next = { ...previous }; delete next[slot.key]; return next; })}>Retry {style.label}</button></div>}
          </div>;
        })}
        <div className="public-run-compare-add"><button type="button" disabled={!runsLoaded || selection.slots.length >= 6 || !unused || selectedKeys.length !== selection.slots.length} onClick={() => unused && setSelection(previous => addComparisonRun(previous, runKey(unused)))}>+ Add run</button><span>{selection.slots.length} of 6 runs · baseline stays pinned</span></div>
      </div>
      {error && <div className="public-run-compare-message error" role="alert">{error}</div>}
      {!error && noPrevious && <div className="public-run-compare-message" role="status">{currentRecord
        ? 'No earlier completed Magneto2D run with a recorded completion time was found in this saved project. Choose a baseline manually to compare another run.'
        : 'The current run is no longer available in saved runs. Choose two saved runs manually.'}</div>}
      {!error && runsLoaded && !noPrevious && !baselineSlot.key && selectedKeys.length > 0 && <p className="public-run-compare-message" role="status">Choose a baseline to resume the comparison.</p>}
      {!error && runsLoaded && !compareWithPrevious && records.length < 2 && <div className="public-run-compare-message">Complete one more Magneto2D analysis to compare two runs.</div>}
      {loadingStatus && <div className="public-run-compare-message public-run-compare-loading" role="status" aria-live="polite" aria-atomic="true"><i aria-hidden="true" />{loadingStatus}</div>}
      {ready && <>
        {compareWithPrevious && baselineSlot.key === previousKey && selection.slots.find(slot => slot.id === 'run-b')?.key === currentKey && <p className="public-run-compare-previous-note">Run A is the previous completed run in this saved project. Run B is the result you opened.</p>}
        <RunInputChanges runs={runs.map(run => ({ ...run, details: {
          Design: run.record.project_name || run.record.project_slug,
          'Actual mesh': actualMeshProvenance(run.result), 'Rotor positions': actualPositionsProvenance(run.result),
          'Torque extraction': actualTorqueProvenance(run.result),
          'Excitation identity': excitationProvenance(run.result), Completed: formatRunTime(run.record.completed_at, 'Not recorded'),
        } }))} />
        {runs.length > 2 && <p className="public-run-compare-delta-note">Values below include Δ and percentage change from {runs[0].label}, the pinned baseline.</p>}
        <section className="public-run-compare-mode-note design" aria-live="polite">
          <strong>Descriptive run comparison</strong>
          <p>Deltas may come from the motor design, materials, operating point, or numerical setup. They describe change and are not a solver-validation verdict.</p>
        </section>
        <div className={`public-run-compare-metrics${runs.length > 2 ? ' is-multi-run' : ''}`} role="region" aria-label="Run comparison metric differences" tabIndex={0}>
          <table>
            <caption>Results comparison</caption>
            <ComparisonHeader runs={runs} />
            <tbody>{METRICS.filter(metric => !metric.optional || runs.some(run => metric.value(run.result) != null)).map(metric => {
              const values = runs.map(run => metric.value(run.result));
              return <tr key={metric.label}><th scope="row">{metric.label}</th>
                <ComparisonCells runs={runs} values={values.map(value => <>{number(value, metric.torque ? torqueDecimals(value) : metric.digits)} <small>{metric.unit}</small></>)}
                  differences={values.map(value => ({ absolute: <>{delta(values[0], value, metric.torque ? Math.min(torqueDecimals(values[0]), torqueDecimals(value)) : metric.digits)} <small>{metric.deltaUnit || metric.unit}</small></>, percent: percentDelta(values[0], value) }))} />
              </tr>;
            })}</tbody>
          </table>
        </div>
        <div className={`public-run-compare-metrics public-run-compare-dq${runs.length > 2 ? ' is-multi-run' : ''}`} role="region" aria-label="Inductance and d/q comparison" tabIndex={0}>
          <table>
            <caption>Inductance &amp; d/q <InfoTip label="Inductance and d/q comparison help">Recorded values at each run’s operating point. Currents use peak amperes for every run, regardless of the setup’s current units. Ld and Lq are apparent (secant) inductances, with their own output status. Component and inductance deltas require the same recorded d-axis reference and supported conventions.</InfoTip></caption>
            {dq.recorded && <>
              <ComparisonHeader runs={runs} />
              <tbody>
                <tr><th scope="row">D-axis reference</th>{runs.map((run, index) => <td key={run.id} data-run-column={run.id} style={{ color: run.color }}>{dq.references[index]}</td>)}{runs.length === 2 && <><td>—</td><td>—</td></>}</tr>
                {dq.rows.map(row => <tr key={row.key}>
                  <th scope="row" aria-label={row.label}>{row.label}{row.hint && <InfoTip label={`${row.label} help`}>{row.hint}</InfoTip>}</th>
                  <ComparisonCells runs={runs} values={row.cells.map((cell, index) => <DqComparisonValue cell={cell} label={`${runs[index].label} ${row.label}`} unit={row.unit} />)}
                    differences={row.cells.map((cell, index) => ({ absolute: row.comparable[index] ? <>{lossDelta(row.cells[0].value, cell.value, row.unit)} <small>{row.unit}</small></> : '—', percent: row.comparable[index] ? percentDelta(row.cells[0].value, cell.value, row.percentFloor) : '—' }))} />
                </tr>)}
              </tbody>
            </>}
          </table>
          {!dq.recorded && <p className="public-run-compare-timing-note">Inductance and d/q results were not recorded for the selected runs.</p>}
          {dq.notes.some(Boolean) && <p className="public-run-compare-timing-note" role="note">{dq.notes.map((note, index) => note ? `${runs[index].label}: ${note}` : null).filter(Boolean).join(' ')}</p>}
        </div>
        <div className="public-report-plot-tabs" role="tablist" aria-label="Comparison plots">
          {torqueAvailable && <button type="button" role="tab" aria-selected={plot === 'torque'} className={plot === 'torque' ? 'active' : ''} onClick={() => setPlot('torque')}>Torque overlay</button>}
          {emfAvailable && <button type="button" role="tab" aria-selected={plot === 'back-emf'} className={plot === 'back-emf' ? 'active' : ''} onClick={() => setPlot('back-emf')}>Back EMF overlay</button>}
          {coggingAvailable && <button type="button" role="tab" aria-selected={plot === 'cogging'} className={plot === 'cogging' ? 'active' : ''} onClick={() => setPlot('cogging')}>Cogging overlay</button>}
          <button type="button" role="tab" aria-selected={plot === 'torque-speed'} className={plot === 'torque-speed' ? 'active' : ''} onClick={() => setPlot('torque-speed')}>Torque–speed</button>
          <button type="button" role="tab" aria-selected={plot === 'fields'} className={plot === 'fields' ? 'active' : ''} onClick={() => setPlot('fields')}>Fields</button>
        </div>
        {plot === 'torque-speed' && <RunEnvelopeComparison runs={runs} state={envelopeState} onChange={setEnvelopeState} />}
        {plot === 'fields' && <RunFieldComparison runs={runs} cache={fieldCache.current} state={fieldState} onChange={setFieldState} />}
        {!torqueAvailable && !emfAvailable && !coggingAvailable && plot !== 'torque-speed' && plot !== 'fields' && <p className="public-run-compare-message">{runs.length === 2 ? 'Neither run has torque, Back EMF or cogging waveforms to overlay.' : 'No selected run has torque, Back EMF or cogging waveforms to overlay.'} Available summary metrics are shown above.</p>}
        {plot === 'torque' && torqueAvailable && <WaveformChart angles={torqueSeries[0].angles} series={torqueSeries} label="Torque comparison" unit="N·m" samplingLabel={samplingLabel(runs.map((run, index) => ({ label: run.label, angles: torqueSeries[index].angles })))} toggleableSeries hiddenSeriesKeys={hiddenSeriesKeys} onHiddenSeriesKeysChange={setHiddenSeriesKeys} readoutDifferences={differencesFor(torqueSeries)} />}
        {plot === 'back-emf' && emfAvailable && <WaveformChart angles={emfSeries[0].angles} series={emfSeries} label="Three-phase back EMF comparison" unit="V" samplingLabel={samplingLabel(runs.map(run => ({ label: run.label, angles: run.result.back_emf_waveform.electrical_angle_deg })))} toggleableSeries hiddenSeriesKeys={hiddenSeriesKeys} onHiddenSeriesKeysChange={setHiddenSeriesKeys} />}
        {plot === 'cogging' && coggingAvailable && <>
          <p className="public-run-compare-cogging-coverage">{runs.map(run => coggingCoverage(run.label, run.result.cogging_torque_waveform)).join(' · ')}</p>
          <WaveformChart angles={coggingSeries[0].angles} series={coggingSeries} label="Cogging torque comparison" unit="N·m" samplingLabel={samplingLabel(runs.map((run, index) => ({ label: run.label, angles: coggingSeries[index].angles })))} toggleableSeries hiddenSeriesKeys={hiddenSeriesKeys} onHiddenSeriesKeysChange={setHiddenSeriesKeys} readoutDifferences={differencesFor(coggingSeries)} />
        </>}
        <div className={`public-run-compare-metrics public-run-compare-losses${runs.length > 2 ? ' is-multi-run' : ''}`} role="region" aria-label="Losses and efficiency comparison" tabIndex={0}>
          <table>
            <caption>Losses &amp; efficiency <InfoTip label="Losses comparison help">Values and output statuses come from each saved run. Absolute efficiency changes are in percentage points. Total loss and known loss subtotals use separate rows; partial shaft outputs are compared only with other partial outputs.</InfoTip></caption>
            {losses.length > 0 && <>
              <ComparisonHeader runs={runs} />
              <tbody>{losses.map(row => <tr key={row.key} className={row.indent ? 'public-run-compare-loss-component' : undefined}>
                <th scope="row">{row.label}</th>
                <ComparisonCells runs={runs} values={row.cells.map((cell, index) => <LossComparisonValue cell={cell} label={`${runs[index].label} ${row.label}`} unit={row.unit} />)}
                  differences={row.cells.map((cell, index) => ({ absolute: row.comparable[index] ? <>{lossDelta(row.cells[0].value, cell.value, row.unit)} <small>{row.unit === '%' ? 'pp' : row.unit}</small></> : row.basisNotes[index] ? <>— <InfoTip label={`${row.label}: different loss basis`}>{row.basisNotes[index]}</InfoTip></> : '—', percent: row.comparable[index] ? percentDelta(row.cells[0].value, cell.value) : '—' }))} />
              </tr>)}</tbody>
            </>}
          </table>
          {!losses.length && <p className="public-run-compare-timing-note">Losses &amp; efficiency were not recorded for {runs.length === 2 ? 'either run' : 'the selected runs'}. Enable Losses &amp; efficiency in Analysis and solve to compare them.</p>}
        </div>
        {running.rows.length > 0 && <div className={`public-run-compare-metrics public-run-compare-losses${runs.length > 2 ? ' is-multi-run' : ''}`} role="region" aria-label={`${RUNNING_POINT_TITLE} comparison`} tabIndex={0}>
          <table>
            <caption>{RUNNING_POINT_TITLE} <InfoTip label="Efficiency at running temperature comparison help">Each run at the temperatures its own losses give with the cooling entered for it. Same current and speed as the run. Experimental, and not compared with a measured motor.</InfoTip></caption>
            <ComparisonHeader runs={runs} />
            <tbody>{running.rows.map(row => <tr key={row.key}>
              <th scope="row">{row.label}</th>
              <ComparisonCells runs={runs} values={row.cells.map((cell, index) => <RunningComparisonValue cell={cell} row={row} label={runs[index].label} unit={temperatureUnit} />)}
                differences={row.cells.map((_, index) => runningDifference(row, index, temperatureUnit))} />
            </tr>)}</tbody>
          </table>
          {running.notes.map(note => <p key={note} className="public-run-compare-timing-note" role="note">{note}</p>)}
        </div>}
        {timing && <div className={`public-run-compare-metrics public-run-compare-timing${runs.length > 2 ? ' is-multi-run' : ''}`} role="region" aria-label="Solve time breakdown comparison" tabIndex={0}>
          <table>
            <caption>Solve time breakdown <InfoTip label="Solve time breakdown help">Elapsed times for each stage, separate from combined worker time. Mesh and solve counts show how much work each run performed. Changes compare each run with the pinned baseline.</InfoTip></caption>
            <ComparisonHeader runs={runs} label="Stage / workload" />
            {(['Elapsed time', 'Work performed'] as const).map(group => {
              const rows = timing.rows.filter(row => row.group === group);
              return rows.length > 0 && <tbody key={group} aria-label={group}>
                <tr className="public-run-compare-timing-group"><th scope="rowgroup" colSpan={runs.length === 2 ? 5 : runs.length + 1}>{group}</th></tr>
                {rows.map(row => <tr key={row.key}>
                  <th scope="row">{row.label}</th>
                  <ComparisonCells runs={runs} values={row.values.map(value => timingValue(value, row.unit))}
                    differences={row.values.map(value => ({ absolute: timingDelta(row.values[0], value, row.unit), percent: percentDelta(row.values[0], value) }))} />
                </tr>)}
              </tbody>;
            })}
          </table>
          {timing.recorded.some(recorded => !recorded) && <p className="public-run-compare-timing-note" role="note">{timing.recorded.map((recorded, index) => !recorded ? `${runs[index].label}: stage timings were not recorded.` : null).filter(Boolean).join(' ')}</p>}
        </div>}
      </>}
    </section>
  );
}
