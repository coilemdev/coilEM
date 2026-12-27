import { useMemo } from 'react';
import type { MotorConfig, SolveResult } from './model';
import { formatSignificant } from './numberFormat';
import { publishedBenchmarkFor, publishedComparison } from './publishedBenchmarks';

/** The bench values a paper reports for this motor beside this run's, when the solved design is an unedited bundled example. */
export function PublishedMeasurement({ config, result }: { config: MotorConfig; result: SolveResult }) {
  const benchmark = useMemo(() => publishedBenchmarkFor(config), [config]);
  const rows = benchmark ? publishedComparison(benchmark, result) : [];
  if (!benchmark || rows.length === 0) return null;
  return (
    <section className="public-published-measurement" aria-label="Published measurement">
      <h3>Published measurement</h3>
      <table>
        <thead>
          <tr><th scope="col"><span className="public-visually-hidden">Quantity</span></th><th scope="col">Measured</th><th scope="col">coilEM</th><th scope="col">Difference</th></tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <th scope="row">{row.label}</th>
              <td>{row.measured} {row.unit}</td>
              <td>{formatSignificant(row.solved)} {row.unit}</td>
              <td>{row.differencePct < 0 ? '−' : '+'}{Math.abs(row.differencePct).toFixed(1)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>Measured by <a href={benchmark.url} target="_blank" rel="noreferrer">{benchmark.source}</a>. {benchmark.note}</p>
    </section>
  );
}
