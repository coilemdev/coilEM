/**
 * The Layout view's controls, drawn into the motor view's dock.
 *
 * Three rows, as on the other tabs: which part of the winding is lit (and, at the
 * row's end, the winding as a table to download), what the ring shows, and the
 * figures a designer reads off the winding. The coil picked by a click is named
 * beside the ring.
 */
import { PUBLIC_PHASE_COLORS, type PublicPhaseId } from './motorPalette';
import { NO_HIGHLIGHT, highlightActive, type WindingHighlight } from './windingTrace';

const PHASES: PublicPhaseId[] = ['A', 'B', 'C'];

/** Paths are buttons up to this many; a winding with more picks from a list. */
const MAX_PATH_BUTTONS = 6;

/** What the ring draws besides the slots themselves. */
export interface WindingLayoutShow {
  slotNumbers: boolean;
  endTurns: boolean;
  direction: boolean;
  /** Each coil's place along its series chain, at its end turn. */
  coilOrder: boolean;
  /** Where each branch's lead goes in and where its far end comes out. */
  leads: boolean;
}

export const DEFAULT_LAYOUT_SHOW: WindingLayoutShow = {
  slotNumbers: true,
  endTurns: true,
  direction: true,
  coilOrder: false,
  leads: false,
};

const SHOW_TOGGLES: Array<{ key: keyof WindingLayoutShow; label: string; what: string }> = [
  { key: 'slotNumbers', label: 'Slot numbers', what: 'the slot numbers' },
  { key: 'endTurns', label: 'End turns', what: 'each coil\'s end turn outside the ring' },
  { key: 'direction', label: 'Direction', what: 'each coil side\'s current direction (⊙ out of the page, ⊗ into it)' },
  { key: 'coilOrder', label: 'Coil order', what: 'each coil\'s place along its series chain, counted from the lead' },
  { key: 'leads', label: 'Leads', what: 'the slots where each phase\'s lead goes in and where its far end comes out, for the order the wiring is drawn in' },
];

/** One figure of the winding: a short label, its value, and what it means on hover. */
export interface WindingNumber {
  key: string;
  label: string;
  value: string;
  /** A quieter addition after the value, such as how it is made up. */
  note?: string;
  hint: string;
}

export function WindingLayoutDock({
  highlight,
  onHighlight,
  pathCount,
  branchCount,
  show,
  onShow,
  numbers,
  onExport,
}: {
  highlight: WindingHighlight;
  onHighlight: (next: WindingHighlight) => void;
  /** The paths asked for, and the branches drawn: one more when the coils do not divide. */
  pathCount: number;
  branchCount: number;
  show: WindingLayoutShow;
  onShow: (next: WindingLayoutShow) => void;
  numbers: WindingNumber[];
  onExport: () => void;
}) {
  const pathLabel = (branch: number) => (branch >= pathCount ? 'Left over' : String(branch + 1));
  // Picking a phase or a path lets go of a picked coil: the newer choice wins.
  const pickPhase = (phase: PublicPhaseId) => onHighlight({
    phase: highlight.coil === null && highlight.phase === phase ? null : phase,
    path: highlight.path,
    coil: null,
  });
  const pickPath = (path: number | null) => onHighlight({
    phase: highlight.phase,
    path: highlight.coil === null && highlight.path === path ? null : path,
    coil: null,
  });
  const branches = Array.from({ length: branchCount }, (_, branch) => branch);
  // The table's button sits at the first row's end; a dock too narrow for that
  // shows it after the figures instead, so the controls come first (styles.css
  // shows one of the two).
  const exportButton = (where: 'wide' | 'narrow') => (
    <button
      type="button"
      className={`public-layout-export is-${where}`}
      title="Download the winding as a table: a row a coil, with its phase, path, place in the path, slots, layer and turns"
      onClick={onExport}
    >
      Winding table (.csv)
    </button>
  );

  return (
    <span className="public-layout-dock-rows">
        <span className="vc-group public-layout-highlight" role="group" aria-label="Highlight a phase or a path">
          <span className="public-dock-group-label" aria-hidden="true">Highlight</span>
          <span className="public-dock-segmented">
            <button
              type="button"
              aria-label="Highlight the whole winding"
              aria-pressed={!highlightActive(highlight)}
              title="Light the whole winding"
              onClick={() => onHighlight(NO_HIGHLIGHT)}
            >
              All
            </button>
            {PHASES.map((phase) => (
              <button
                type="button"
                className="public-layout-phase"
                aria-label={`Highlight phase ${phase}`}
                aria-pressed={highlight.coil === null && highlight.phase === phase}
                title={`Light phase ${phase} in the ring and the wiring, and dim the rest`}
                onClick={() => pickPhase(phase)}
                key={phase}
              >
                <i aria-hidden="true" style={{ background: PUBLIC_PHASE_COLORS[phase] }} />
                {phase}
              </button>
            ))}
          </span>
          {branchCount > 1 ? (
            // The label and its buttons wrap as one.
            <span className="public-layout-path">
              <span className="public-dock-group-label public-layout-path-label" aria-hidden="true">Path</span>
              {branchCount <= MAX_PATH_BUTTONS ? (
                <span className="public-dock-segmented">
                  <button
                    type="button"
                    aria-label="Highlight every path"
                    aria-pressed={highlight.coil !== null || highlight.path === null}
                    title="Light every parallel path"
                    onClick={() => pickPath(null)}
                  >
                    All
                  </button>
                  {branches.map((branch) => (
                    <button
                      type="button"
                      aria-label={branch >= pathCount ? 'Highlight the coils left over' : `Highlight path ${branch + 1}`}
                      aria-pressed={highlight.coil === null && highlight.path === branch}
                      title={branch >= pathCount
                        ? 'Light the coils left over when the paths do not divide them evenly'
                        : `Light parallel path ${branch + 1} of each highlighted phase`}
                      onClick={() => pickPath(branch)}
                      key={branch}
                    >
                      {pathLabel(branch)}
                    </button>
                  ))}
                </span>
              ) : (
                <select
                  className="public-layout-path-select"
                  aria-label="Highlight a path"
                  value={highlight.coil === null && highlight.path !== null ? String(highlight.path) : ''}
                  onChange={(event) => onHighlight({
                    phase: highlight.phase,
                    path: event.target.value === '' ? null : Number(event.target.value),
                    coil: null,
                  })}
                >
                  <option value="">All</option>
                  {branches.map((branch) => <option value={branch} key={branch}>{pathLabel(branch)}</option>)}
                </select>
              )}
            </span>
          ) : null}
          <span className="public-layout-hint">Click a coil in either drawing to trace it</span>
          {exportButton('wide')}
        </span>

        <span className="vc-group public-layout-show" role="group" aria-label="What the ring shows">
          <span className="public-dock-group-label" aria-hidden="true">Show</span>
          {SHOW_TOGGLES.map(({ key, label, what }) => (
            <button
              type="button"
              className="public-dock-toggle"
              aria-pressed={show[key]}
              title={`${show[key] ? 'Hide' : 'Show'} ${what}`}
              onClick={() => onShow({ ...show, [key]: !show[key] })}
              key={key}
            >
              {label}
            </button>
          ))}
        </span>

        <span className="vc-group public-layout-numbers" role="group" aria-label="Winding numbers">
          <span className="public-dock-group-label" aria-hidden="true">Winding</span>
          {numbers.map(({ key, label, value, note, hint }) => (
            <span className="public-layout-number" title={hint} key={key}>
              <em>{label}</em>
              <b>{value}</b>
              {note ? <small>{note}</small> : null}
            </span>
          ))}
          {exportButton('narrow')}
        </span>
    </span>
  );
}
