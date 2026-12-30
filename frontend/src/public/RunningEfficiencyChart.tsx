import { useId, useState } from 'react';
import { efficiencyBands, efficiencyColor } from './performanceView';
import { thermalCurvePath, type RunningCell, type RunningMap, type ThermalRating } from './thermal';
import { temperatureText } from './thermalVisual';
import { useTemperatureUnit } from './useTemperatureUnit';

function shortTime(cell: RunningCell) {
  return cell.state === 'overheats' || cell.state === 'above_continuous_current';
}

function label(cell: RunningCell): string {
  if (shortTime(cell)) return 'Short-time only';
  if (cell.state === 'settled' && cell.efficiency_pct != null) return `${cell.efficiency_pct.toFixed(1)}%`;
  return 'No efficiency';
}

export function RunningEfficiencyChart({ rating, map }: { rating: ThermalRating; map: RunningMap }) {
  const pattern = useId();
  const [unit] = useTemperatureUnit();
  const [selected, select] = useState<[number, number]>([0, 0]);
  const { columns, torque_Nm: torques } = map;
  const column = Math.min(columns.length - 1, selected[0]);
  const row = Math.min(torques.length - 1, selected[1]);
  const cell = columns[column].cells[row];
  const speeds = columns.map(c => c.speed_rpm);
  const bands = efficiencyBands({ efficiency_pct: columns.map(c => c.cells.map(p => p.efficiency_pct)) });
  const values = [];
  for (let n = bands.floor; n < bands.top; n += bands.step) values.push(n);
  const topSpeed = speeds[speeds.length - 1];
  const topTorque = Math.max(torques[torques.length - 1], ...rating.points.map(r => r.point?.torque_Nm ?? 0));
  const dx = 492 / (speeds.length + .5);
  const dy = 250 / (torques.length + .5) * torques[torques.length - 1] / topTorque;
  const x = (speed: number) => 66 + dx * speeds.length * speed / topSpeed;
  const y = (torque: number) => 268 - dy * torques.length * torque / torques[torques.length - 1];
  const digits = (n: number) => Number(n.toPrecision(3));
  const speed = speeds[column];
  const target = torques[row];
  const readout = `${digits(target)} N·m at ${speed} rpm · ${label(cell)}`;
  return <figure className="chart-shell performance-chart running-efficiency">
    <div className="chart-heading performance-chart-heading">
      <span>Efficiency at running temperature · experimental</span>
      <span className="performance-band-legend" aria-label="Efficiency scale">
        <small>≤ {bands.floor}</small>
        <span>{values.map(v => <span key={v} style={{ background: efficiencyColor(v, bands) }} />)}</span>
        <small>{bands.top}%</small>
      </span>
    </div>
    <svg viewBox="0 0 580 309" role="group" aria-label="Running efficiency over speed and electromagnetic torque. Use arrow keys to select a point."
      tabIndex={0} onKeyDown={event => {
        const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[event.key];
        if (!step) return;
        event.preventDefault();
        select([Math.min(speeds.length - 1, Math.max(0, column + step[0])),
          Math.min(torques.length - 1, Math.max(0, row + step[1]))]);
      }}>
      <defs><pattern id={pattern} width="7" height="7" patternUnits="userSpaceOnUse">
        <rect width="7" height="7" fill="#ffe5b6" />
        <path d="M-2 2L2 -2M0 7L7 0M5 9L9 5" stroke="#ad620c" strokeWidth="1.5" />
      </pattern></defs>
      {columns.map((c, i) => c.cells.map((p, j) =>
        <rect key={`${i}-${j}`} x={x(c.speed_rpm) - dx / 2} y={y(torques[j]) - dy / 2} width={dx - .7} height={dy - .7}
          fill={shortTime(p) ? `url(#${pattern})` : p.efficiency_pct == null ? 'var(--border-subtle)' : efficiencyColor(p.efficiency_pct, bands)}
          onPointerEnter={() => select([i, j])} onClick={() => select([i, j])}>
          <title>{digits(torques[j])} N·m at {c.speed_rpm} rpm · {label(p)}</title>
        </rect>))}
      <g fill="currentColor" fontSize="11">
        <text x="4" y="12">Electromagnetic torque (N·m)</text><text x="558" y="301" textAnchor="end">rpm</text>
        {torques.map((t, j) => j % 2 === 0 && <text key={j} x="57" y={y(t) + 4} textAnchor="end">{digits(t)}</text>)}
        {speeds.map((s, i) => (speeds.length - i - 1) % Math.max(1, Math.ceil(speeds.length / 6)) === 0 &&
          <text key={i} x={x(s)} y="284" textAnchor="middle">{s}</text>)}
      </g>
      <g fill="none" pointerEvents="none">
        <path d="M66 16V268H558" stroke="currentColor" opacity=".55" />
        <path d={thermalCurvePath(rating, x, y)} stroke="#152337" strokeWidth="5" />
        <path d={thermalCurvePath(rating, x, y)} stroke="#fafafa" strokeWidth="2" />
        <rect x={x(speed) - dx / 2} y={y(target) - dy / 2} width={dx} height={dy} stroke="currentColor" strokeWidth="2" />
      </g>
    </svg>
    <figcaption>
      <p>White line · continuous torque &nbsp; / &nbsp; Stripes · short-time only &nbsp; / &nbsp; Grey · no efficiency</p>
      <div aria-live="polite">
        <strong>{readout}</strong>
        {cell.winding_temperature_C != null && cell.magnet_temperature_C != null &&
          <p>Winding {temperatureText(cell.winding_temperature_C, unit)} · magnets {temperatureText(cell.magnet_temperature_C, unit)} · {digits(cell.current_peak_A!)} A peak at {digits(cell.gamma_deg!)}°</p>}
        <p>{cell.reason}</p>
      </div>
    </figcaption>
  </figure>;
}
