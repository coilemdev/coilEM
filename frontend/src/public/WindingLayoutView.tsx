/**
 * The Layout view: the winding drawn as a wiring diagram.
 *
 * The top half is the stator as a ring of numbered slots, each coil side in its
 * phase colour with its current direction, and every coil's end turn arcing from
 * one side to the other outside the ring. It keeps the cross-section's
 * orientation, so a phase belt sits where it does in the 2D view, and the end
 * turns show how the coils join slots, which the cross-section cannot. Beside it,
 * the three windings are drawn as wiring: their parallel paths, which had no
 * representation anywhere in the app (the cross-section is pixel-identical for
 * 1, 2 or 4), and the wye or delta that joins the phases.
 *
 * The view's controls sit in the motor view's dock (WindingLayoutDock): a phase,
 * a path or a single coil can be lit in both drawings at once, the ring's layers
 * switch on and off, and clicking a coil in either drawing picks it in the other.
 */
import { useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { zoomedSvgViewBox } from './viewportTransform';
import type { GeometryPreview, MotorConfig, PublicWindingCoil } from './model';
import { PUBLIC_PHASE_COLORS, type PublicPhaseId } from './motorPalette';
import { useViewportNavigation, ViewportNavigationControls } from './ViewportNavigation';
import {
  LEAD_MARKER,
  WINDING_RING,
  WINDING_RING_EXTENT,
  endTurnApex,
  endTurnPath,
  leadMarkerPositions,
  polar,
  previewSlotAngles,
  slotAngle,
  slotMarkerRadius,
  slotSideCentre,
  slotSidePath,
  type SlotLayerSplit,
} from './windingRing';
import { coilsPerPhase } from './toothCoils';
import { lineCurrentPerWinding, windingConnection, type WindingConnection } from './windingConnection';
import { DEFAULT_LAYOUT_SHOW, WindingLayoutDock, type WindingLayoutShow, type WindingNumber } from './WindingLayoutDock';
import { evenPathCounts, formatSlotsPerPolePerPhase, slotsPerPolePerPhase, windingFactorParts } from './windingNumbers';
import { readWindingResistance, windingReadout } from './windingResistance';
import {
  NO_HIGHLIGHT,
  branchEnds,
  coilLit,
  coilPlaces,
  looseSideLit,
  sideCoils,
  validHighlight,
  windingTable,
  windingTableCsv,
  type WindingHighlight,
} from './windingTrace';
import {
  COIL_H,
  COIL_W,
  LABEL_DROP,
  TAG_SIZE,
  branchesForPhase,
  fitWiring,
} from './windingWiring';

const PHASES: PublicPhaseId[] = ['A', 'B', 'C'];

/**
 * A coil side's current direction, drawn the way the 2D view draws it (MotorCanvas
 * drawCurrentMarker): a dark disc ringed in the phase colour with a light dot for
 * current out of the page or a cross for into it. Drawn rather than typed, so it
 * can fill its slot side and the dot stays round in every font.
 */
function CurrentMarker({ x, y, radius, outOfPage, colour }: {
  x: number;
  y: number;
  /** Outer edge, ring stroke included. */
  radius: number;
  outOfPage: boolean;
  colour: string;
}) {
  const ring = radius / 1.09;
  const reach = ring * 0.52;
  return (
    <g className="wl-ring-marker" transform={`translate(${x.toFixed(2)} ${y.toFixed(2)})`}>
      <circle className="wl-ring-marker-disc" r={ring} stroke={colour} strokeWidth={ring * 0.18} />
      {outOfPage ? (
        <circle className="wl-ring-marker-dot" r={ring * 0.34} />
      ) : (
        <path
          className="wl-ring-marker-cross"
          d={`M ${-reach} ${-reach} L ${reach} ${reach} M ${reach} ${-reach} L ${-reach} ${reach}`}
          strokeWidth={ring * 0.22}
        />
      )}
    </g>
  );
}

/** Room kept round the fitted drawing, so it never raises its panel's scrollbars. */
const WIRING_FIT_MARGIN = 10;
/** The wiring is fitted to at least this much height; a shorter section scrolls. */
const WIRING_MIN_ROOM = 180;

/** A current to a tenth of an amp, without the tenth when it is zero. */
function amps(value: number): string {
  const tenths = Math.round(value * 10) / 10;
  return `${Number.isInteger(tenths) ? tenths.toFixed(0) : tenths.toFixed(1)} A`;
}

/** A count of turns to a tenth, without the tenth when it is zero. */
function turns(value: number): string {
  return String(Math.round(value * 10) / 10);
}

/**
 * The three windings drawn as wiring rather than as a list of groups.
 *
 * Each phase runs down from its lead. A branch is a series chain between two
 * junctions, and that is the whole difference between 1, 2 and 4 paths: the slots
 * hold exactly the same conductors either way, only the joins move. Listing which
 * coils group together read as sorting; drawing lead → coil → jumper → coil → tail
 * shows that a=1 is one long chain and a=4 is four short ones in parallel, and
 * labelling the drops shows the winding current dividing as it goes.
 *
 * Under the chains is what joins the phases: the star point of a wye, where the
 * three tails meet inside the motor, or the ring of a delta, where each tail runs
 * to the next phase's lead so every winding sits between two leads. A delta's
 * lead therefore joins two windings whose currents are 120° apart, and carries
 * √3 times either: the drawing writes both winding currents at the lead's node
 * and the lead's own over its tag, so the three figures can be read together.
 *
 * The drawing is scaled to its panel. A chain too tall for it folds into columns,
 * so a=1 on a 72-slot machine is still one chain, and where three phases side by
 * side would be too small to read they go one under another (see windingWiring.ts).
 */
function WiringDiagram({ phases, pathCount, connection, slotLabel, windingCurrentA, convention, available, isLit, pickedCoil, onPickCoil }: {
  phases: Array<{ phase: PublicPhaseId; branches: PublicWindingCoil[][] }>;
  pathCount: number;
  connection: WindingConnection;
  slotLabel: (slotIndex: number) => number;
  /** The current in each winding, as it is entered and solved. */
  windingCurrentA: number | null;
  convention: 'rms' | 'peak' | 'plateau';
  /** The panel's size; unmeasured, the drawing keeps its own. */
  available: { width: number; height: number } | null;
  /** Whether the Highlight control keeps a coil lit; the rest is dimmed. */
  isLit: (coilIndex: number) => boolean;
  /** The coil picked by a click, by coil_index, and the click itself. */
  pickedCoil: number | null;
  onPickCoil: (coilIndex: number) => void;
}) {
  const { layout, scale } = fitWiring(
    phases.map(({ branches }) => branches.map((branch) => branch.length)),
    connection,
    available,
  );
  // What the solver actually does with the path count: divide the branch current.
  // A lead carries the winding current in a wye and √3 times it in a delta.
  const branchCurrentA = windingCurrentA !== null ? windingCurrentA / pathCount : null;
  const leadCurrentA = windingCurrentA !== null ? windingCurrentA * lineCurrentPerWinding(connection) : null;
  // The drop carries a figure where it differs from the one over the lead.
  const labelBranchCurrent = branchCurrentA !== null && (pathCount > 1 || connection === 'delta');
  const delta = connection === 'delta';
  const describedPhases = phases.map(({ phase, branches }) => (
    `phase ${phase} ${branches.length} branch${branches.length === 1 ? '' : 'es'} of ${branches.map((branch) => branch.length).join(', ')} coil${branches.length === 1 && branches[0].length === 1 ? '' : 's'}`
  )).join('; ');

  return (
    <svg
      className={`wl-wiring is-${connection} is-${layout.arrangement}${layout.folded ? ' is-folded' : ''}`}
      width={layout.width * scale}
      height={layout.height * scale}
      viewBox={`0 0 ${layout.width} ${layout.height}`}
      role="img"
      aria-label={`${delta ? 'Delta' : 'Wye'} connection: ${describedPhases}. ${delta ? 'Each winding sits between two leads; there is no neutral.' : 'The three phases join at the star point.'}`}
    >
      {/* The star point: one bar the three tails end on. */}
      {layout.neutral ? (
        <line className="wl-wiring-neutral" x1={layout.neutral.x1} y1={layout.neutral.y1} x2={layout.neutral.x2} y2={layout.neutral.y2} />
      ) : null}
      {layout.neutralLabel ? (
        <text x={layout.neutralLabel.x} y={layout.neutralLabel.y} className="wl-wiring-node" textAnchor={layout.neutralLabel.anchor}>N</text>
      ) : null}
      <text x={layout.caption.x} y={layout.caption.y} className="wl-wiring-caption" textAnchor="middle">
        {delta ? 'Delta: no neutral' : 'Star point (neutral)'}
      </text>
      <text x={layout.caption.x} y={layout.caption.y + 11} className="wl-wiring-note" textAnchor="middle">
        {delta ? 'lead current = √3 × winding current' : 'joined inside the motor'}
      </text>

      {phases.map(({ phase, branches }, phaseIndex) => {
        const colour = PUBLIC_PHASE_COLORS[phase];
        const placedPhase = layout.phases[phaseIndex];
        const evenSplit = branches.length === pathCount;
        // The lead, the junctions and the tail stay lit while any coil of the phase is.
        const phaseLit = !branches.flat().length || branches.some((branch) => branch.some((coil) => isLit(coil.coil_index)));
        return (
          <g key={phase}>
            <g className={phaseLit ? undefined : 'is-dim'}>
              {/* The current in the lead, over its tag. */}
              {leadCurrentA !== null ? (
                <text x={placedPhase.current.x} y={placedPhase.current.y} className="wl-wiring-current is-total" textAnchor={placedPhase.current.anchor}>
                  {amps(leadCurrentA)} {convention}
                </text>
              ) : null}
              <rect
                className="wl-wiring-tag"
                x={placedPhase.tag.x - TAG_SIZE / 2}
                y={placedPhase.tag.y - TAG_SIZE / 2}
                width={TAG_SIZE}
                height={TAG_SIZE}
                rx={6}
                stroke={colour}
              />
              <text x={placedPhase.tag.x} y={placedPhase.tag.y + 4} className="wl-wiring-tag-letter" fill={colour} textAnchor="middle">{phase}</text>
              <path className="wl-wiring-wire" d={placedPhase.lead} stroke={colour} />
              {/* In a delta the tail ends on the next phase's node, in this phase's colour,
                  and carries this winding's current there: the lead it meets joins two windings. */}
              <path className="wl-wiring-wire" d={placedPhase.tail} stroke={colour} />
              {placedPhase.tailLabel && windingCurrentA !== null ? (
                <text x={placedPhase.tailLabel.x} y={placedPhase.tailLabel.y} className="wl-wiring-current" textAnchor={placedPhase.tailLabel.anchor}>
                  {amps(windingCurrentA)}
                </text>
              ) : null}
              {/* The junctions a phase's branches share. */}
              {placedPhase.splitBus ? (
                <line x1={placedPhase.splitBus.x1} y1={placedPhase.splitBus.y} x2={placedPhase.splitBus.x2} y2={placedPhase.splitBus.y} stroke={colour} strokeWidth={1.6} />
              ) : null}
              {placedPhase.joinBus ? (
                <line x1={placedPhase.joinBus.x1} y1={placedPhase.joinBus.y} x2={placedPhase.joinBus.x2} y2={placedPhase.joinBus.y} stroke={colour} strokeWidth={1.6} />
              ) : null}
              {placedPhase.joinNode ? (
                <circle className="wl-wiring-junction" cx={placedPhase.joinNode.x} cy={placedPhase.joinNode.y} r={2.4} fill={colour} />
              ) : null}
              <circle className="wl-wiring-junction" cx={placedPhase.node.x} cy={placedPhase.node.y} r={2.4} fill={colour} />
              {layout.neutralNodes[phaseIndex] ? (
                <circle className="wl-wiring-junction is-neutral" cx={layout.neutralNodes[phaseIndex].x} cy={layout.neutralNodes[phaseIndex].y} r={2.6} />
              ) : null}
            </g>

            {branches.map((branch, branchIndex) => {
              const placed = placedPhase.branches[branchIndex];
              // A group beyond the requested count is the remainder of an uneven split.
              const leftover = branches.length > pathCount && branchIndex === branches.length - 1;
              const leadStroke = leftover ? '#f87171' : colour;
              const branchLit = !branch.length || branch.some((coil) => isLit(coil.coil_index));
              return (
                <g key={branchIndex}>
                  <g className={branchLit ? undefined : 'is-dim'}>
                    <path className="wl-wiring-wire" d={placed.leadIn} stroke={leadStroke} strokeDasharray={leftover ? '3 2' : undefined} />
                    <path className="wl-wiring-wire" d={placed.leadOut} stroke={leadStroke} strokeDasharray={leftover ? '3 2' : undefined} />

                    {/* Branch current beside the drop into the chain. */}
                    {labelBranchCurrent && branchCurrentA !== null ? (
                      <text
                        x={placed.entryX + 5}
                        y={placedPhase.nodeY + LABEL_DROP}
                        className={`wl-wiring-current${leftover || !evenSplit ? ' is-uneven' : ''}`}
                      >
                        {evenSplit ? amps(branchCurrentA) : '?'}
                      </text>
                    ) : null}
                    {branches.length > 1 ? (
                      <text x={placed.entryX - 5} y={placedPhase.nodeY + LABEL_DROP} className="wl-wiring-label" textAnchor="end">
                        {leftover ? 'left over' : `path ${branchIndex + 1}`}
                      </text>
                    ) : null}
                  </g>

                  {branch.map((coil, coilIndex) => {
                    const { x, y } = placed.coils[coilIndex];
                    const picked = pickedCoil === coil.coil_index;
                    const label = `Phase ${phase} coil in slots ${slotLabel(coil.slot_in)} and ${slotLabel(coil.slot_out)}`;
                    return (
                      // A coil is a button: a click picks it here and in the ring.
                      <g
                        key={coil.coil_index}
                        className={`wl-wiring-coil-group${isLit(coil.coil_index) ? '' : ' is-dim'}${picked ? ' is-picked' : ''}`}
                        role="button"
                        tabIndex={0}
                        aria-pressed={picked}
                        aria-label={label}
                        onClick={() => onPickCoil(coil.coil_index)}
                        onKeyDown={(event) => {
                          if (event.key !== 'Enter' && event.key !== ' ') return;
                          event.preventDefault();
                          onPickCoil(coil.coil_index);
                        }}
                      >
                        {/* The jumper between coils in series — the join that disappears
                            as paths increase — or, at a column's end, the U-turn to the next. */}
                        {coilIndex > 0 ? (
                          <path className="wl-wiring-wire" d={placed.joins[coilIndex - 1]} stroke={colour} />
                        ) : null}
                        <rect
                          className="wl-wiring-coil-box"
                          x={x - COIL_W / 2}
                          y={y}
                          width={COIL_W}
                          height={COIL_H}
                          rx={4}
                          fill={`${colour}24`}
                          stroke={colour}
                        />
                        <text x={x} y={y + COIL_H / 2 + 3.5} className="wl-wiring-coil" textAnchor="middle">
                          {slotLabel(coil.slot_in)}&ndash;{slotLabel(coil.slot_out)}
                        </text>
                        <title>{`${label}. Click to trace it in the ring.`}</title>
                      </g>
                    );
                  })}
                </g>
              );
            })}
          </g>
        );
      })}
    </svg>
  );
}

export function WindingLayoutView({ config, geometry, navigationSlot = null, controlsSlot = null }: {
  config: MotorConfig;
  geometry: GeometryPreview | null;
  /** The bottom bar's zoom slot, where the 2D view puts its controls too. */
  navigationSlot?: HTMLElement | null;
  /** The dock's controls area, where this view draws its own controls. */
  controlsSlot?: HTMLElement | null;
}) {
  // Zoom and pan the ring the way the 2D view zooms the motor: wheel about the
  // pointer, drag once zoomed in, and the same - / + / Fit controls.
  const navigation = useViewportNavigation();
  const slots = geometry?.winding_layout ?? [];
  // The wiring is fitted to the room the paths section gives it, so follow the
  // panel as it resizes. Measured before paint, so it never shows unfitted first.
  const wiringRef = useRef<HTMLDivElement | null>(null);
  const [wiringRoom, setWiringRoom] = useState<{ width: number; height: number } | null>(null);
  // What the solver makes of the wiring, behind a question the reader can open,
  // so it never takes the wiring's room unasked.
  const [pathsHelpOpen, setPathsHelpOpen] = useState(false);
  const pathsHelpId = useId();
  // The dock's choices: what is lit in both drawings, and what the ring shows.
  const [highlight, setHighlight] = useState<WindingHighlight>(NO_HIGHLIGHT);
  const [show, setShow] = useState<WindingLayoutShow>(DEFAULT_LAYOUT_SHOW);
  const hasLayout = slots.length > 0;
  const [ringSize, setRingSize] = useState({ width: 1, height: 1 });
  useLayoutEffect(() => {
    const ring = navigation.viewportRef.current;
    if (!hasLayout || !ring) return undefined;
    const measure = () => {
      const { width, height } = ring.getBoundingClientRect();
      setRingSize({ width, height });
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(ring);
    return () => observer.disconnect();
  }, [hasLayout, navigation.viewportRef]);
  const coils = geometry?.winding_coils ?? [];
  const slotCount = config.stator.slot_count;
  const slotAngles = previewSlotAngles(geometry?.regions ?? [], slotCount);
  const pathCount = Math.max(1, config.winding.parallel_paths);
  const metadata = (geometry?.metadata ?? {}) as Record<string, unknown>;
  const windingFactor = typeof metadata.winding_factor === 'number' ? metadata.winding_factor : null;
  const coilSpanLabel = typeof metadata.coil_span_label === 'string' ? metadata.coil_span_label : null;
  const layerCount = Math.max(1, config.winding.layers);
  const phaseCurrentA = typeof config.solve_params?.current_amplitude_A === 'number'
    ? config.solve_params.current_amplitude_A
    : null;
  const currentConvention = config.solve_params?.current_amplitude_convention ?? 'rms';
  const connection = windingConnection(config);
  useLayoutEffect(() => {
    const panel = wiringRef.current;
    const section = panel?.parentElement;
    if (!panel || !section) return undefined;
    const measure = () => {
      // The room is what the section has under its heading. It is read from the
      // section, not from the wiring's own box, which is never shorter than the
      // drawing in it: so a drawing that scrolls does not change its own room.
      const top = panel.getBoundingClientRect().top - section.getBoundingClientRect().top + section.scrollTop;
      const width = Math.floor(panel.clientWidth - 2 * WIRING_FIT_MARGIN);
      const height = Math.floor(Math.max(WIRING_MIN_ROOM, section.clientHeight - top) - 2 * WIRING_FIT_MARGIN);
      setWiringRoom((room) => (room && room.width === width && room.height === height ? room : { width, height }));
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(section);
    observer.observe(panel);
    return () => observer.disconnect();
    // The answer, and the note on branches that do not divide evenly, open above
    // the wiring and take from its room.
  }, [hasLayout, pathsHelpOpen, pathCount, coils.length]);

  if (!hasLayout) {
    return (
      <div className="public-winding-layout is-empty">
        Start the local backend to load the winding layout.
      </div>
    );
  }

  // Turns the field carries per slot; series turns per phase is S*N/6 because each
  // physical turn has two active sides. See backend/winding_utils.py.
  const seriesTurnsPerPhase = (slotCount * config.winding.turns_per_coil) / 6;
  // The payload indexes slots from 0 (winding_layout.slot_index and
  // winding_coils.slot_in/out all run 0..slotCount-1). Everything shown to the
  // reader is 1-based, the way a slot would be numbered on a drawing.
  const slotLabel = (slotIndex: number) => slotIndex + 1;
  // How a two-layer slot divides, as the geometry builds it.
  const layerSplit: SlotLayerSplit = metadata.slot_layer_split === 'radial' || metadata.slot_layer_split === 'tangential'
    ? metadata.slot_layer_split
    : null;
  const ringLayers = layerSplit ? layerCount : 1;
  // Marker and number sizes follow the space a slot side and a slot pitch have.
  const markerRadius = slotMarkerRadius(slotCount, ringLayers, layerSplit);
  const numberSize = Math.max(12, Math.min(22, ((2 * Math.PI * WINDING_RING.numbers) / slotCount) * 0.42));
  const numberStep = slotCount > 48 ? 2 : 1;
  const wiringPhases = PHASES.map((phase) => ({
    phase,
    branches: branchesForPhase(coils.filter((coil) => coil.phase === phase), pathCount),
  }));
  // Where each coil sits in the wiring, and which coil each slot side belongs to:
  // what ties a coil in the ring to the same coil in the wiring.
  const places = coilPlaces(wiringPhases, pathCount);
  const branchCount = Math.max(1, ...wiringPhases.map(({ branches }) => branches.length));
  const lit = validHighlight(highlight, places, branchCount);
  const coilByIndex = new Map(coils.map((coil) => [coil.coil_index, coil]));
  const isLit = (coilIndex: number) => {
    const coil = coilByIndex.get(coilIndex);
    return coil ? coilLit(coil, places.get(coilIndex), lit) : false;
  };
  const sideOwners = sideCoils(slots, coils);
  // A click picks a coil in both drawings; a second click on it lets go.
  const pickCoil = (coilIndex: number) => setHighlight((current) => ({
    ...current,
    coil: current.coil === coilIndex ? null : coilIndex,
  }));
  // One coil's turns: a phase's series turns over the coils that share them.
  const turnsOf = (phase: PublicPhaseId) => {
    const count = coils.filter((coil) => coil.phase === phase).length;
    return count ? seriesTurnsPerPhase / count : 0;
  };
  const pickedCoil = lit.coil !== null ? coilByIndex.get(lit.coil) : undefined;
  const pickedPlace = pickedCoil ? places.get(pickedCoil.coil_index) : undefined;
  const pickedText = pickedCoil && pickedPlace
    ? [
      `Phase ${pickedCoil.phase}`,
      `coil ${pickedPlace.order} of ${pickedPlace.of}${branchCount > 1 ? (pickedPlace.leftover ? ' left over' : ` in path ${pickedPlace.branch + 1}`) : ''}`,
      `slots ${slotLabel(pickedCoil.slot_in)} → ${slotLabel(pickedCoil.slot_out)}`,
      ...(layerCount > 1 ? [`layer ${pickedCoil.layer}`] : []),
      `${turns(turnsOf(pickedCoil.phase))} turns`,
    ].join(' · ')
    : null;
  // Coil order: each coil's place along its chain, written at its end turn. Coils
  // that share an end turn (one a layer in the same two slots) share a label.
  const orderSize = Math.max(14, numberSize * 1.1);
  const orderLabels = show.coilOrder
    ? [...coils.reduce((groups, coil) => {
      const key = `${coil.slot_in}:${coil.slot_out}`;
      groups.set(key, [...(groups.get(key) ?? []), coil]);
      return groups;
    }, new Map<string, PublicWindingCoil[]>()).entries()].map(([key, group]) => {
      const orders = group.map((coil) => places.get(coil.coil_index)?.order ?? 0).sort((a, b) => a - b);
      const place = places.get(group[0].coil_index);
      const [x, y] = endTurnApex(group[0].slot_in, group[0].slot_out, slotCount, slotAngles);
      return {
        key,
        x,
        y,
        text: orders.join('·'),
        phase: group[0].phase,
        lit: group.some((coil) => isLit(coil.coil_index)),
        title: `Phase ${group[0].phase} · coil${orders.length > 1 ? 's' : ''} ${orders.join(' and ')} of ${place?.of ?? orders.length} in series${branchCount > 1 && place ? (place.leftover ? ', left over' : `, path ${place.branch + 1}`) : ''}`,
      };
    })
    : [];
  // Leads: the slot each branch's lead goes into and the slot its far end comes
  // out of, inside the bore, each clear of the others.
  const leadSize = LEAD_MARKER.size;
  const ends = show.leads ? branchEnds(wiringPhases, pathCount) : [];
  const endPoints = leadMarkerPositions(ends.flatMap((end) => [end.leadSlot, end.tailSlot]), slotCount, slotAngles);
  const leadMarkers = ends.flatMap((end, index) => {
    const branch = wiringPhases.find(({ phase }) => phase === end.phase)?.branches[end.branch] ?? [];
    const endLit = branch.some((coil) => isLit(coil.coil_index));
    const which = branchCount > 1 ? (end.leftover ? ', left-over coils' : `, path ${end.branch + 1}`) : '';
    const nextPhase = PHASES[(PHASES.indexOf(end.phase) + 1) % PHASES.length];
    const [leadX, leadY] = endPoints[2 * index];
    const [tailX, tailY] = endPoints[2 * index + 1];
    return [
      {
        key: `lead-${end.phase}-${end.branch}`,
        x: leadX,
        y: leadY,
        kind: 'lead' as const,
        phase: end.phase,
        text: end.phase as string,
        lit: endLit,
        title: `Phase ${end.phase} lead${which}: into slot ${slotLabel(end.leadSlot)}`,
      },
      {
        key: `tail-${end.phase}-${end.branch}`,
        x: tailX,
        y: tailY,
        kind: 'tail' as const,
        phase: end.phase,
        text: connection === 'delta' ? nextPhase as string : 'N',
        lit: endLit,
        title: connection === 'delta'
          ? `Phase ${end.phase} far end${which}: out of slot ${slotLabel(end.tailSlot)}, on to phase ${nextPhase}'s lead`
          : `Phase ${end.phase} far end${which}: out of slot ${slotLabel(end.tailSlot)} to the star point`,
      },
    ];
  });
  // The figures a designer reads off the winding, for the dock.
  const poleCount = config.rotor.pole_count;
  const q = slotsPerPolePerPhase(slotCount, poleCount);
  const factorParts = windingFactorParts(
    windingFactor,
    typeof metadata.coil_span_slots === 'number' ? metadata.coil_span_slots : null,
    slotCount,
    poleCount,
    typeof metadata.pitch_factor === 'number' ? metadata.pitch_factor : null,
  );
  const coilsEachPhase = coilsPerPhase(slotCount, poleCount, config.winding.type, layerCount);
  const resistanceRecord = readWindingResistance(metadata.winding_resistance);
  const resistanceRows = resistanceRecord
    ? windingReadout(resistanceRecord, config.solve_params?.winding_temperature_C ?? 20, connection)
    : [];
  const terminalResistance = resistanceRows.find((row) => row.key === 'terminal-resistance');
  const phaseResistance = resistanceRows.find((row) => row.key === 'resistance');
  // The dock's row of figures: the ones the header and the wiring do not already
  // give (turns per path are a chip above; the lead current is on the wiring).
  const windingNumbers: WindingNumber[] = [
    ...(q !== null ? [{
      key: 'q',
      label: 'Slots/pole/phase',
      value: formatSlotsPerPolePerPhase(q),
      hint: `q = ${slotCount} slots ÷ (${poleCount} poles × 3 phases)`,
    }] : []),
    ...(windingFactor !== null ? [{
      key: 'factor',
      label: 'k_w',
      value: windingFactor.toFixed(3),
      note: factorParts ? `= k_d ${factorParts.distribution.toFixed(3)} × k_p ${factorParts.pitch.toFixed(3)}` : undefined,
      hint: 'Winding factor k_w = k_d × k_p: the share of the turns that links the fundamental flux. k_d is what spreading a phase over several slots costs; k_p is what a coil shorter or longer than a pole pitch costs.',
    }] : []),
    {
      key: 'paths',
      label: 'Even paths',
      value: evenPathCounts(coilsEachPhase).join(', '),
      hint: `Parallel-path counts that give every path the same number of coils: the divisors of the ${coilsEachPhase} coil${coilsEachPhase === 1 ? '' : 's'} per phase.`,
    },
    ...(terminalResistance ? [{
      key: 'resistance',
      label: 'Line-to-line R',
      value: terminalResistance.text,
      note: phaseResistance?.tag,
      hint: terminalResistance.hint,
    }] : []),
  ];
  const exportTable = () => {
    const csv = windingTableCsv(windingTable(wiringPhases, pathCount, turnsOf));
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `coilem-winding-${slotCount}s-${poleCount}p.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };
  const unevenPhase = wiringPhases.find(({ branches }) => branches.flat().length % pathCount !== 0);
  const unevenNote = unevenPhase
    ? `${unevenPhase.branches.flat().length} coils a phase do not divide into ${pathCount} equal branches`
    : null;
  // The heading says in words what the wiring shows: where the current goes in,
  // how it divides, and what joins the three phases.
  const branchWords = `${pathCount} branch${pathCount === 1 ? '' : 'es'}`;
  const perBranch = phaseCurrentA !== null && pathCount > 1 ? ` at ${amps(phaseCurrentA / pathCount)} each` : '';
  const leadCurrent = phaseCurrentA !== null
    ? `${amps(phaseCurrentA * lineCurrentPerWinding(connection))} ${currentConvention}`
    : null;
  let wiringSummary: string;
  if (connection === 'delta') {
    wiringSummary = phaseCurrentA !== null
      ? `${amps(phaseCurrentA)} ${currentConvention} in each winding${pathCount > 1 ? `, splitting across ${branchWords}${perBranch}` : ''}. Each lead joins two windings whose currents are 120° apart, so it carries √3 × ${amps(phaseCurrentA)} = ${leadCurrent}; there is no neutral`
      : `Each lead joins two windings${pathCount > 1 ? `, each split into ${branchWords},` : ''} and carries √3 times the current of either; there is no neutral`;
  } else {
    wiringSummary = phaseCurrentA !== null
      ? `${amps(phaseCurrentA)} ${currentConvention} into each lead${pathCount > 1 ? `, splitting across ${branchWords}${perBranch}` : ''}, and joining the other phases at the star point (neutral)`
      : `Each phase runs from its lead${pathCount > 1 ? `, split into ${branchWords},` : ''} to the star point (neutral)`;
  }

  return (
    <div className="public-winding-layout">
      <header>
        <div className="wl-title">
          <span className="wl-kicker">Winding layout</span>
          <h3>{slotCount} slots · {config.rotor.pole_count} poles</h3>
          <span className="wl-legend" aria-label="Phase colours and current direction">
            {PHASES.map((phase) => (
              <b key={phase} style={{ color: PUBLIC_PHASE_COLORS[phase], borderColor: PUBLIC_PHASE_COLORS[phase] }}>{phase}</b>
            ))}
            <em>⊙ out of page · ⊗ into page</em>
          </span>
        </div>
        <div className="wl-chips">
          <span>{config.winding.type}</span>
          <span>{config.winding.turns_per_coil} cond./slot</span>
          <span>{layerCount} layer{layerCount === 1 ? '' : 's'}</span>
          <span className="is-accent">{pathCount} path{pathCount === 1 ? '' : 's'}</span>
          {coilSpanLabel ? <span>span {coilSpanLabel.replace(' slot pitch', ' slot')}</span> : null}
          {windingFactor !== null ? <span>k_w {windingFactor.toFixed(3)}</span> : null}
          <span>{(seriesTurnsPerPhase / pathCount).toFixed(1)} turns/path</span>
        </div>
      </header>

      {/* The ring and the paths below the header: stacked in a narrow panel, side by
          side (ring left, paths right) in a wide one, so both stay on screen. */}
      <div className="wl-body">
        {/* The stator as a ring of slots, in the cross-section's orientation, with
            each coil's end turn outside it: a hop between neighbours for a tooth
            coil, an arc across its span for a distributed one. */}
        <div
          className={`wl-ring public-viewport-navigation${navigation.panEnabled ? ' is-pannable' : ''}${navigation.isDragging ? ' is-dragging' : ''}`}
          ref={navigation.viewportRef}
          {...navigation.bind}
        >
            <svg
              className="wl-ring-svg"
              viewBox={zoomedSvgViewBox(WINDING_RING_EXTENT, ringSize.width, ringSize.height, navigation.scale, navigation.pan)}
              preserveAspectRatio="xMidYMid meet"
              role="img"
              aria-label={`${slotCount} slots around the bore, numbered to match the cross-section, with each coil's end turn`}
            >
              <circle className="wl-ring-bore" r={WINDING_RING.inner} />
              <circle className="wl-ring-back" r={WINDING_RING.outer} />
              {show.endTurns ? coils.map((coil) => {
                const path = endTurnPath(coil.slot_in, coil.slot_out, slotCount, slotAngles);
                return (
                  <g
                    key={coil.coil_index}
                    className={`wl-ring-coil${isLit(coil.coil_index) ? '' : ' is-dim'}${lit.coil === coil.coil_index ? ' is-picked' : ''}`}
                    onClick={() => pickCoil(coil.coil_index)}
                  >
                    <path className="wl-ring-end-turn" d={path} stroke={PUBLIC_PHASE_COLORS[coil.phase]} />
                    {/* A wider, unseen stroke over the thin one, so the end turn is easy to click. */}
                    <path className="wl-ring-end-turn-hit" d={path} />
                    <title>{`Coil ${coil.coil_index + 1} · phase ${coil.phase} · slots ${slotLabel(coil.slot_in)}→${slotLabel(coil.slot_out)}`}</title>
                  </g>
                );
              }) : null}
              {Array.from({ length: slotCount }, (_, index) => index).map((slotIndex) => {
                const sides = slots
                  .map((side, sideIndex) => ({ side, sideIndex }))
                  .filter(({ side }) => side.slot_index === slotIndex);
                const slotNumber = slotLabel(slotIndex);
                const [numberX, numberY] = polar(WINDING_RING.numbers, slotAngle(slotIndex, slotCount, slotAngles));
                return (
                  <g key={slotIndex}>
                    {sides.length === 0 ? (
                      <path className="wl-ring-slot is-empty" d={slotSidePath(slotIndex, slotCount, 1, 1, null, slotAngles)}>
                        <title>{`Slot ${slotNumber}: no winding`}</title>
                      </path>
                    ) : sides.map(({ side, sideIndex }) => {
                      const colour = PUBLIC_PHASE_COLORS[side.phase];
                      const layer = layerSplit ? side.layer : 1;
                      const [markerX, markerY] = slotSideCentre(slotIndex, slotCount, layer, ringLayers, layerSplit, slotAngles);
                      // The solver drives an "in" side at +J, which in the x-y plane is
                      // out of the page; the cross-section marks it ⊙ too.
                      const outOfPage = side.direction === 'in';
                      // The side is lit with its coil, and a click on it picks that coil.
                      const owner = sideOwners[sideIndex];
                      const sideLit = owner !== null ? isLit(owner) : looseSideLit(side, lit);
                      return (
                        <g
                          key={`${side.layer}-${side.phase}-${side.direction}`}
                          className={`wl-ring-side${sideLit ? '' : ' is-dim'}${owner !== null && lit.coil === owner ? ' is-picked' : ''}`}
                          onClick={owner !== null ? () => pickCoil(owner) : undefined}
                        >
                          <path
                            className="wl-ring-slot"
                            d={slotSidePath(slotIndex, slotCount, layer, ringLayers, layerSplit, slotAngles)}
                            fill={`${colour}3d`}
                            stroke={colour}
                          >
                            <title>{`Slot ${slotNumber}${layerCount > 1 ? ` layer ${side.layer}` : ''}: phase ${side.phase}, current ${outOfPage ? 'out of' : 'into'} the page`}</title>
                          </path>
                          {/* The cross-section's ⊙ / ⊗, so the two views tie together. */}
                          {show.direction ? (
                            <CurrentMarker x={markerX} y={markerY} radius={markerRadius} outOfPage={outOfPage} colour={colour} />
                          ) : null}
                        </g>
                      );
                    })}
                    {show.slotNumbers && slotIndex % numberStep === 0 ? (
                      <text
                        className="wl-ring-number"
                        x={numberX}
                        y={numberY}
                        fontSize={numberSize}
                        textAnchor="middle"
                        dominantBaseline="central"
                      >
                        {slotNumber}
                      </text>
                    ) : null}
                  </g>
                );
              })}
              {orderLabels.map((label) => (
                <text
                  key={label.key}
                  className={`wl-ring-order${label.lit ? '' : ' is-dim'}`}
                  x={label.x}
                  y={label.y}
                  fontSize={orderSize}
                  fill={PUBLIC_PHASE_COLORS[label.phase]}
                  textAnchor="middle"
                  dominantBaseline="central"
                >
                  {label.text}
                  <title>{label.title}</title>
                </text>
              ))}
              {leadMarkers.map((marker) => (
                <g
                  key={marker.key}
                  className={`wl-ring-lead is-${marker.kind}${marker.lit ? '' : ' is-dim'}`}
                  transform={`translate(${marker.x.toFixed(2)} ${marker.y.toFixed(2)})`}
                >
                  {marker.kind === 'lead' ? (
                    <rect
                      x={-leadSize / 2}
                      y={-leadSize / 2}
                      width={leadSize}
                      height={leadSize}
                      rx={leadSize * 0.28}
                      stroke={PUBLIC_PHASE_COLORS[marker.phase]}
                    />
                  ) : (
                    <circle r={leadSize / 2} stroke={PUBLIC_PHASE_COLORS[marker.phase]} />
                  )}
                  <text
                    fontSize={leadSize * 0.6}
                    fill={marker.kind === 'lead' ? PUBLIC_PHASE_COLORS[marker.phase] : undefined}
                    textAnchor="middle"
                    dominantBaseline="central"
                  >
                    {marker.text}
                  </text>
                  <title>{marker.title}</title>
                </g>
              ))}
            </svg>
            {/* The picked coil in words, in the ring's corner, where the click was. */}
            <div className={`wl-picked${pickedCoil && pickedText ? ' is-picked' : ''}`} aria-live="polite">
              {pickedCoil && pickedText ? (
                <>
                  <i aria-hidden="true" style={{ background: PUBLIC_PHASE_COLORS[pickedCoil.phase] }} />
                  <span>{pickedText}</span>
                  <button
                    type="button"
                    aria-label="Let go of the picked coil"
                    title="Let go of the picked coil"
                    onClick={() => setHighlight((current) => ({ ...current, coil: null }))}
                  >
                    ×
                  </button>
                </>
              ) : null}
            </div>
        </div>
        {controlsSlot ? createPortal(
          <WindingLayoutDock
            highlight={lit}
            onHighlight={setHighlight}
            pathCount={pathCount}
            branchCount={branchCount}
            show={show}
            onShow={setShow}
            numbers={windingNumbers}
            onExport={exportTable}
          />,
          controlsSlot,
        ) : null}
        {navigationSlot ? createPortal(
          <ViewportNavigationControls
            scale={navigation.scale}
            onZoomIn={navigation.zoomIn}
            onZoomOut={navigation.zoomOut}
            onReset={navigation.reset}
            fitSubject="winding"
          />,
          navigationSlot,
        ) : null}

        <section className="wl-paths" aria-label="Winding connection and parallel paths">
          <div className="wl-paths-heading">
            <strong>{connection === 'delta' ? 'Delta connection' : 'Wye connection'}</strong>
            <span>{wiringSummary}</span>
            <button
              type="button"
              className="wl-paths-help-toggle"
              aria-expanded={pathsHelpOpen}
              aria-controls={pathsHelpId}
              onClick={() => setPathsHelpOpen((open) => !open)}
            >
              <span className="wl-paths-help-icon" aria-hidden="true">i</span>
              Does the solver use this wiring?
            </button>
          </div>
          {pathsHelpOpen ? (
            <p className="wl-paths-help" id={pathsHelpId}>
              <strong>Not directly.</strong> The branches are drawn in slot order, a common
              way to connect them. The solver gives every coil the phase current divided by
              the number of paths, so the number of paths changes the result but which coils
              share a branch does not. Wye or delta changes only what the leads see: currents
              are entered and solved per winding. Current circulating between unequal
              branches, or round a delta, is not modeled.
            </p>
          ) : null}
          {unevenNote ? <span className="wl-uneven">{unevenNote}</span> : null}
          {/* The wiring fills the room under the heading. Where it cannot be drawn
              readably there, the section scrolls down to it. */}
          <div className="wl-paths-content" ref={wiringRef}>
            <WiringDiagram
              phases={wiringPhases}
              pathCount={pathCount}
              connection={connection}
              slotLabel={slotLabel}
              windingCurrentA={phaseCurrentA}
              convention={currentConvention}
              available={wiringRoom}
              isLit={isLit}
              pickedCoil={lit.coil}
              onPickCoil={pickCoil}
            />
          </div>
        </section>
      </div>
    </div>
  );
}
