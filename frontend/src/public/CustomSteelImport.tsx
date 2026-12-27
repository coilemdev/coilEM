import { useRef, useState } from 'react';
import { importPublicSteel } from './api';
import { CoreLossFitChart } from './CoreLossFitChart';
import { coreLossFitIsLoose, customSteelModel, type CustomSteel, type SteelTarget } from './customSteel';
import { MaterialCurveChart } from './MaterialWorkspace';
import './customSteel.css';

export function CustomSteelImport({ disabled, onImport }: {
  disabled: boolean;
  onImport: (material: CustomSteel, target: SteelTarget) => void;
}) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  const [source, setSource] = useState('');
  const [thickness, setThickness] = useState('');
  const [csv, setCsv] = useState('');
  const [filename, setFilename] = useState('');
  const [lossCsv, setLossCsv] = useState('');
  const [lossFilename, setLossFilename] = useState('');
  const [density, setDensity] = useState('');
  const [resistivity, setResistivity] = useState('');
  const [target, setTarget] = useState<SteelTarget>('both');
  const [preview, setPreview] = useState<CustomSteel | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const requestId = useRef(0);
  // Each file counts its own reads: only a newer choice of the same file cancels one.
  const curveRead = useRef(0);
  const lossRead = useRef(0);
  const dropPreview = () => { requestId.current++; setChecking(false); setPreview(null); };
  const clearPreview = () => { dropPreview(); setError(null); };

  async function readFile(file: File | undefined) {
    clearPreview(); setCsv(''); setFilename('');
    const read = ++curveRead.current;
    if (!file) return;
    if (file.size > 524288) { setError('Use a CSV smaller than 512 KiB, with no more than 4096 points.'); return; }
    try {
      const text = await file.text();
      if (read !== curveRead.current) return;
      const metadata = (key: string) => text.match(new RegExp(`^#\\s*${key}:\\s*(.+)$`, 'mi'))?.[1]?.trim();
      // A field edited while the file loaded keeps what was typed.
      const fill = (before: string, value: string) => (now: string) => now === before ? value : now;
      dropPreview(); setCsv(text); setFilename(file.name);
      setName(fill(name, metadata('name') ?? file.name.replace(/\.csv$/i, '')));
      setSource(fill(source, metadata('source') ?? 'User-supplied CSV'));
      setThickness(fill(thickness, metadata('lamination_thickness_mm') ?? ''));
    } catch { if (read === curveRead.current) setError('Could not read this CSV. Choose a local UTF-8 file.'); }
  }

  async function readLossFile(file: File | undefined) {
    clearPreview(); setLossCsv(''); setLossFilename('');
    const read = ++lossRead.current;
    if (!file) return;
    if (file.size > 524288) { setError('Use a loss table smaller than 512 KiB, with no more than 2048 points.'); return; }
    try {
      const text = await file.text();
      if (read !== lossRead.current) return;
      const metadata = (key: string) => text.match(new RegExp(`^#\\s*${key}:\\s*(.+)$`, 'mi'))?.[1]?.trim();
      dropPreview(); setLossCsv(text); setLossFilename(file.name);
      const fileDensity = metadata('density_kg_m3');
      if (fileDensity) setDensity((now) => now.trim() ? now : fileDensity);
    } catch { if (read === lossRead.current) setError('Could not read this loss table. Choose a local UTF-8 CSV.'); }
  }

  async function validate() {
    if (thickness.trim() && (!Number.isFinite(Number(thickness)) || Number(thickness) <= 0 || Number(thickness) > 10)) {
      setError('Lamination thickness must be greater than 0 and no more than 10 mm.');
      return;
    }
    if (lossCsv && !(Number(density) >= 6000 && Number(density) <= 9000)) {
      setError('A loss table needs the steel’s mass density, between 6000 and 9000 kg/m³.');
      return;
    }
    if (lossCsv && resistivity.trim() && !(Number(resistivity) >= 5 && Number(resistivity) <= 200)) {
      setError('Resistivity must be between 5 and 200 µΩ·cm.');
      return;
    }
    const id = ++requestId.current;
    setChecking(true); setPreview(null); setError(null);
    try {
      const response = await importPublicSteel({ name: name.trim(), source: source.trim(), csv_text: csv,
        lamination_thickness_mm: thickness.trim() ? Number(thickness) : null,
        ...(lossCsv ? {
          loss_csv_text: lossCsv,
          density_kg_m3: Number(density),
          // µΩ·cm to Ω·m.
          ...(resistivity.trim() ? { resistivity_ohm_m: Number(resistivity) * 1e-8 } : {}),
        } : {}) });
      if (id === requestId.current) setPreview(response.material);
    } catch (reason) {
      if (id === requestId.current) {
        const message = reason && typeof reason === 'object' && 'message' in reason ? String(reason.message) : 'Could not validate the curve.';
        setError(message);
      }
    } finally { if (id === requestId.current) setChecking(false); }
  }

  return <div className="custom-steel-import">
    <button type="button" disabled={disabled} aria-expanded={open} onClick={() => setOpen(!open)}>Import steel material <small>(optional)</small></button>
    {open && <div className="custom-steel-form">
      <p>Import a static magnetization curve. CSV columns: <code>B_T,H_A_per_m</code> (tesla, A/m). Start at 0,0; both columns must increase.</p>
      <a href="/materials/sample-custom-steel.csv" download>Download sample curve</a>
      <small>The sample is synthetic demonstration data, not a measured steel grade.</small>
      <label>B–H curve CSV<input type="file" accept=".csv,text/csv" disabled={disabled || checking}
        onChange={(event) => { void readFile(event.target.files?.[0]); event.target.value = ''; }} /></label>
      {filename && <small>{filename}</small>}
      <label>Material name<input value={name} maxLength={120} disabled={disabled || checking}
        onChange={(event) => { clearPreview(); setName(event.target.value); }} /></label>
      <label>Source / measurement conditions<input value={source} maxLength={500} disabled={disabled || checking}
        onChange={(event) => { clearPreview(); setSource(event.target.value); }} /></label>
      <label>Lamination thickness (mm, optional)<input type="number" min="0.001" max="10" step="any" value={thickness} disabled={disabled || checking}
        onChange={(event) => { clearPreview(); setThickness(event.target.value); }} /></label>
      <fieldset className="custom-steel-loss">
        <legend>Core-loss table <small>(optional)</small></legend>
        <p>Adds iron loss and efficiency for this steel. CSV columns <code>f_Hz,B_T,P_W_per_kg</code> in any order, one measured point
          per row (peak B; peak polarisation J is fine). A table at one frequency also needs the lamination thickness and resistivity.</p>
        <label>Loss table CSV<input type="file" accept=".csv,text/csv" disabled={disabled || checking}
          onChange={(event) => { void readLossFile(event.target.files?.[0]); event.target.value = ''; }} /></label>
        {lossFilename && <small>{lossFilename} <button type="button" className="custom-steel-link" disabled={disabled || checking}
          onClick={() => { clearPreview(); setLossCsv(''); setLossFilename(''); }}>Remove</button></small>}
        {lossCsv && <>
          <label>Mass density (kg/m³, required)<input type="number" min="6000" max="9000" step="any" value={density} disabled={disabled || checking}
            onChange={(event) => { clearPreview(); setDensity(event.target.value); }} /></label>
          <label>Resistivity (µΩ·cm, optional)<input type="number" min="5" max="200" step="any" value={resistivity} disabled={disabled || checking}
            onChange={(event) => { clearPreview(); setResistivity(event.target.value); }} /></label>
        </>}
      </fieldset>
      <button type="button" disabled={disabled || checking || !csv || !name.trim() || !source.trim()}
        onClick={() => void validate()}>{checking ? 'Checking…' : lossCsv ? 'Validate curve and loss table' : 'Validate curve'}</button>
      {error && <p role="alert" className="custom-steel-error">{error}</p>}
      {preview && <div className="custom-steel-preview">
        <strong role="status">Curve valid · {preview.bh_curve.length} points · 0–{preview.bh_curve[preview.bh_curve.length - 1][0]} T</strong>
        <MaterialCurveChart model={customSteelModel(preview)} compact />
        {preview.core_loss ? <div className="custom-steel-loss-preview">
          <strong role="status">Loss table fitted · {preview.core_loss.points.length} points · up to {Math.max(...preview.core_loss.points.map(([f]) => f))} Hz and {Math.max(...preview.core_loss.points.map(([, b]) => b))} T</strong>
          <CoreLossFitChart table={preview.core_loss} />
          <p>Fit error: mean {(preview.core_loss.fit_mean_error * 100).toFixed(1)}%, largest {(preview.core_loss.fit_max_error * 100).toFixed(1)}%
            {preview.core_loss.fit_method === 'single_frequency' ? '. Eddy-current term from thickness and resistivity.' : '.'}
            {' '}Results report the share of loss outside this range.</p>
          {coreLossFitIsLoose(preview.core_loss) && <p role="alert" className="custom-steel-warning">
            The loss model fits this table loosely. Iron loss and efficiency using this steel will carry a warning.</p>}
          <p>Higher fields use linear extrapolation. Temperature data are not included.</p>
        </div> : <p>Higher fields use linear extrapolation. Core-loss and temperature data are not included.</p>}
        <label>Assign to<select value={target} disabled={disabled} onChange={(event) => setTarget(event.target.value as SteelTarget)}>
          <option value="both">Stator and rotor</option><option value="stator">Stator only</option><option value="rotor">Rotor only</option>
        </select></label>
        <button type="button" disabled={disabled} onClick={() => { onImport(preview, target); setOpen(false); }}>Add and assign material</button>
      </div>}
    </div>}
  </div>;
}
