import { useId } from 'react';
import { coggingPlanNote, sectorCoggingNote } from './coggingView';
import { AnalysisIcon } from './AnalysisIcons';
import { rotorIronLossUnavailableReason, type AnalysisKey } from './analysisOptions';
import type { MotorConfig, PublicSolverId } from './model';
import { InfoTip } from './Popover';
import { StatusBadge } from './OutputStatusBadge';
import { FLUX_LINKAGE_MAP_STATUS_REASON } from './outputStatus';
import { TorqueSpeedSettings } from './TorqueSpeedSettings';
import type { TorqueSpeedAnalysisSettings } from './performance';

export function AnalysisOptions({ config, solver, busy, coggingPositions, onChange, onTorqueSpeedChange }: {
  config: MotorConfig;
  solver: PublicSolverId;
  busy: boolean;
  coggingPositions?: number;
  onChange: (key: AnalysisKey, enabled: boolean) => void;
  onTorqueSpeedChange: (settings: TorqueSpeedAnalysisSettings) => void;
}) {
  const id = useId();
  const options = config.solve_options;
  const elmer = solver === 'elmer';
  const rotorLossUnavailable = rotorIronLossUnavailableReason(config, solver);
  const rotorLossSelected = !rotorLossUnavailable && Boolean(options.rotor_iron_loss);
  const rows: Array<{ key: AnalysisKey; label: string; hint: string; unavailable?: boolean; experimentalReason?: string }> = [
    { key: 'torque_sweep', label: 'Torque', hint: 'Loaded torque waveform, mean torque and ripple.' },
    { key: 'back_emf', label: 'Back EMF', hint: 'No-current voltage waveform at the rated speed.' },
    { key: 'cogging_torque', label: 'Cogging torque', hint: 'No-current torque over one cogging period.', unavailable: elmer },
    { key: 'losses_efficiency', label: 'Losses & efficiency', hint: 'Estimated copper and iron losses, and efficiency. Automatically uses a full 360° electrical sweep for the loaded fields needed for iron loss.', unavailable: elmer,
      experimentalReason: 'Includes experimental iron-loss and efficiency estimates. Copper-loss qualification is reported separately in Results.' },
    { key: 'torque_speed_envelope', label: 'Torque–speed map', hint: 'Torque, power and efficiency across speeds and loads.', unavailable: elmer,
      experimentalReason: FLUX_LINKAGE_MAP_STATUS_REASON },
  ];
  return (
    <div className="public-analysis-options" role="group" aria-label="Analyses to run">
      {rows.map((row) => (
        <div className={`public-analysis-option${!row.unavailable && options[row.key] ? ' is-selected' : ''}`} key={row.key}>
          <div className="public-analysis-heading">
            <label className="public-check-row">
              <input type="checkbox" checked={!row.unavailable && options[row.key]} disabled={busy || row.unavailable}
                aria-describedby={`${id}-${row.key}`} onChange={(event) => onChange(row.key, event.target.checked)} />
              <AnalysisIcon analysis={row.key} />
              <span>{row.label}</span>
            </label>
            {row.experimentalReason && <span className="public-analysis-badge"><StatusBadge status="experimental" /></span>}
            <InfoTip label={`${row.label} analysis help`} align="end">
              <div id={`${id}-${row.key}`} className="public-analysis-help">
                <p>{row.key === 'cogging_torque' && !elmer
                  ? coggingPlanNote(config.stator.slot_count, config.rotor.pole_count, coggingPositions, config.solve_params.corner_refinement)
                  : row.hint}</p>
                {row.unavailable && <p className="popover-note">Available with Magneto2D.</p>}
                {row.experimentalReason && <p className="popover-note">{row.experimentalReason}</p>}
              </div>
            </InfoTip>
          </div>
          {row.key === 'cogging_torque' && sectorCoggingNote(config, solver) && (
            <p className="public-plan-advisory" role="note">{sectorCoggingNote(config, solver)}</p>
          )}
          {row.key === 'losses_efficiency' && !elmer && options.losses_efficiency && (
            <div className={`public-analysis-extra${rotorLossSelected ? ' is-selected' : ''}`}>
              <div className="public-analysis-heading">
                <label className="public-check-row">
                  <input type="checkbox" checked={rotorLossSelected} disabled={busy || rotorLossUnavailable !== null}
                    aria-describedby={`${id}-rotor-loss-status ${id}-rotor-loss-note`} onChange={(event) => onChange('rotor_iron_loss', event.target.checked)} />
                  <AnalysisIcon analysis="rotor_iron_loss" />
                  <span>Include rotor iron loss</span>
                </label>
                <span className="public-analysis-badge" id={`${id}-rotor-loss-status`}><StatusBadge status="experimental" /></span>
                <InfoTip label="Rotor iron loss help" align="end">
                  <p id={rotorLossUnavailable ? undefined : `${id}-rotor-loss-note`}>Adds a separate set of rotor positions, 65 for many motors and at most 385. The run plan shows how many.</p>
                </InfoTip>
              </div>
              {rotorLossUnavailable && <p className="public-analysis-reason" role="note" id={`${id}-rotor-loss-note`}>{rotorLossUnavailable}</p>}
            </div>
          )}
          {row.key === 'torque_speed_envelope' && !elmer && options.torque_speed_envelope && (
            <TorqueSpeedSettings config={config} busy={busy} onChange={onTorqueSpeedChange} />
          )}
        </div>
      ))}
    </div>
  );
}
