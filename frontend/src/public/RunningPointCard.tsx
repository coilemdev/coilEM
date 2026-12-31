import { StatusBadge } from './OutputStatusBadge';
import { leftOutText, noEfficiencyReason, runningPointColumns, runningPointHeadline, runningPointRows, type RunningPoint } from './runningPoint';
import type { ThermalAnalysis } from './thermal';
import { useTemperatureUnit } from './useTemperatureUnit';

export const RUNNING_POINT_TITLE = 'Efficiency at running temperature';

/** The run as solved and at its own temperatures, side by side. Nothing for a run without that calculation. */
export function RunningPointCard({ analysis, stale = false }: { analysis: ThermalAnalysis | null; stale?: boolean }) {
  const [unit] = useTemperatureUnit();
  if (analysis?.result.kind !== 'running_point') return null;
  const point: RunningPoint = analysis.result;
  const without = noEfficiencyReason(point);
  const leftOut = leftOutText(point);
  return <section className="motor-constants is-report running-point-card" aria-label={RUNNING_POINT_TITLE}>
    <div className="results-card-heading"><h3>{RUNNING_POINT_TITLE}</h3>
      <StatusBadge status={without ? 'unavailable' : 'experimental'} title={without ?? point.status_reason} /></div>
    {stale && <p className="motor-constants-note thermal-summary-previous" role="status">From the previous thermal inputs. Work it out again under Results → Thermal.</p>}
    <p className={`running-point-headline${without ? ' needs-attention' : ''}`} role="status"><strong>{runningPointHeadline(point, unit)}</strong>{without ? ` ${without}` : ''}</p>
    <div className="thermal-table-scroll"><table className={`running-point-table${stale ? ' is-previous' : ''}`}>
      <thead><tr><th scope="col">Same current and speed</th>{runningPointColumns(point).map(({ name, state }) => <th key={name} scope="col">{name}{state && <> <small>{state}</small></>}</th>)}<th scope="col">Change</th></tr></thead>
      <tbody>{runningPointRows(point, unit).map((row) => <tr key={row.key} className={row.emphasis ? 'is-total' : undefined}>
        <th scope="row">{row.label} <small>{row.unit}</small></th><td>{row.entered}</td><td>{row.running}</td><td>{row.change}</td>
      </tr>)}</tbody>
    </table></div>
    {point.mesher_note && <p className="running-point-mesher" role="note">{point.mesher_note}</p>}
    <p className="motor-constants-note">{leftOut ? `${leftOut} ` : ''}The running temperatures come from the cooling you entered. They have not been compared with a measured motor.</p>
  </section>;
}
