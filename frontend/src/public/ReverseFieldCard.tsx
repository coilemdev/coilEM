import { useId } from 'react';
import { StatusSummary } from './OutputStatusBadge';
import { reverseFieldView, type MagnetReverseField } from './reverseFieldView';

/** How hard the run pushes its magnets backwards. Renders nothing for a run without the record. */
export function ReverseFieldCard({ record }: { record?: MagnetReverseField | null }) {
  const headingId = useId();
  const view = reverseFieldView(record);
  if (!view) return null;
  return (
    <section className="motor-constants is-report reverse-field-card" aria-labelledby={headingId}>
      <div className="results-card-heading">
        <h3 id={headingId}>Magnet reverse field</h3>
        <StatusSummary statuses={[view.status]} />
      </div>
      {view.shares.length > 0 && <div className="reverse-field-body">
        <div>
          <p className="motor-constants-note">Share of the magnet volume that this run pushes backwards harder than:</p>
          <ul className="reverse-field-shares">
            {view.shares.map((share) => (
              <li key={share.label}>
                <span>{share.label}</span>
                <span className="reverse-field-bar" aria-hidden="true"><span style={{ width: `${Math.min(100, Math.max(0, share.percent))}%` }} /></span>
                <strong>{share.value}</strong>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <p className="motor-constants-note">Highest values in this run, and the magnet&rsquo;s own data:</p>
          <table>
            <tbody>
              {view.rows.map((row) => (
                <tr key={row.label} title={row.hint}>
                  <th scope="row">{row.label}</th>
                  <td className="motor-constants-value">{row.value}</td>
                  <td className="motor-constants-unit">{row.unit}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>}
      {view.notes.map((note) => <p className="motor-constants-note" key={note}>{note}</p>)}
      {view.shares.length > 0 && <p className="motor-constants-note">
        This is not a safe or unsafe verdict. A magnet starts to lose strength before HcJ, and coilEM has no data for where that starts.
      </p>}
    </section>
  );
}
