import React from 'react';
import type {
  FieldLinePlotData,
  LessonOneFieldCompositionResult,
  LiveFieldLineFrameData,
  MeshPreviewData,
  SolveProgress,
  TorqueWaveformData,
  TutorialLessonOneDesignOptions,
  TutorialLessonOneSolveResult,
} from './lessonSolveTypes';
import { snapToGrid, useLessonInputGrid, useLessonSolveClient } from './lessonSolveClient';
import { MeshViewer } from './MeshViewer';
import { KnowledgeCheck } from './KnowledgeCheck';
import { useLearningProgress } from './useLearningProgress';
import { useLessonResume, useLessonSessionState } from './lessonSession';
import {
  LessonAccordion,
  LessonDock,
  LessonDockGroup,
  LessonDockToggle,
  LessonGoal,
  LessonLab,
  LessonLabCanvas,
  LessonLabPanel,
  LessonLabStage,
  LessonLabViewport,
  LessonLink,
  LessonNextStep,
  LessonOpenWorkspaceContext,
  LessonRestartContext,
  LessonSegmented,
  type LessonTerm,
} from './lab/LessonLab';
import { DimensionReadout } from '../../public/DimensionReadout';
import {
  FIELD_FIT_LIKE_MOTOR_CANVAS,
  FieldResultPlot,
  type FieldColorRangeMode,
  type FieldLineDensity,
  type FieldProbe,
  type FieldProbeDescription,
} from '../../public/FieldResultPlot';
import { MotorCanvas, NO_CANVAS_OVERLAYS, type PublicCanvasOverlays } from '../../public/MotorCanvas';
import { PublicMotor3D } from '../../public/PublicMotor3D';
import { buildDimensionAnnotations, type DimensionId } from '../../public/dimensionAnnotations';
import { isSteppedCycle, phaseCurrentsAt, phaseCycleFromFrames, type FieldPhaseView } from '../../public/fieldPhases';
import { describeFieldProbe } from '../../public/fieldProbeRegion';
import { fixedFluxScaleFor } from '../../public/fluxColorScale';
import { rotorAirgapBoundaryRadiusMm } from '../../public/motorAirgap';
import { phaseCurrents, slotCurrents, toothPoles, type PhaseDrive } from '../../public/phaseDrive';
import { useLayerMenu } from '../../public/useLayerMenu';
import {
  type PublicFieldLinePlot,
  type PublicMotorComponentSelection,
} from '../../public/model';
import {
  buildLessonNineGeometryPreview,
  LESSON_EIGHT_TOOTH_SHOE,
  LESSON_NINE_WINDING,
  lessonNineMotorConfig,
  MOTOR_OVERLAY_OPTIONS,
} from './lesson2p6sMotor';
import type {
  LearningLessonHeaderProgress,
  LearningLessonProgressStep,
} from './lessonStage';
import {
  MAGNETIC_CIRCUIT_DEFAULT_DESIGN,
  MAGNETIC_CIRCUIT_DESIGN_FIELDS,
  MAGNETIC_CIRCUIT_KNOWLEDGE_CHECK,
  MAGNETIC_CIRCUIT_PHASE_CURRENT,
  LESSON_TWO_SHAFT_RADIUS_MM,
  LESSON_TWO_SOLVE_POSITIONS,
  clampNumber,
  circularAngleDistance,
  designSettingsEqual,
  peakAirgapRadialB,
  type MagneticCircuitDesignKey,
  type MagneticCircuitDesignSettings,
  type MagneticCircuitStage,
} from './magneticCircuit';
import { RpmField } from '../../public/RpmField';
import { PUBLIC_FIELD_PLAYBACK_MAX_RPM, PUBLIC_FIELD_PLAYBACK_MIN_RPM } from '../../public/fieldPlaybackTiming';
import './learning.css';
import './lesson-two.css';

interface LearningMotorMagneticCircuitProps {
  onBackToCatalog: () => void;
  onBackHome: () => void;
  stage?: MagneticCircuitStage;
  onStageChange?: (stage: MagneticCircuitStage) => void;
  onHeaderProgressChange?: (progress: LearningLessonHeaderProgress | null) => void;
}

type LessonNineStage = Exclude<MagneticCircuitStage, 'mesh'>;
type LessonNineFieldSource = 'stator' | 'rotor' | 'combined';
type SolveStatus = 'idle' | 'running' | 'complete' | 'error';

/**
 * What the canvas is drawing. Working this out once keeps the picture, the
 * chip that names it and the dock under it in agreement.
 */
type CanvasPicture =
  | 'three-d'
  | 'diagram'
  | 'source-loading'
  | 'source-error'
  | 'field'
  | 'frame-loading'
  | 'frame-error'
  | 'solve-error'
  | 'mesh'
  | 'waiting';

// The generic `normal` profile produces ~89k triangles for this large 2p/6s
// teaching motor, nearly the same as `fine` (~96k). The physics-aware coarse
// profile still resolves the airgap and material boundaries while keeping the
// tutorial's medium-detail mesh near 18k triangles.
/** Replay speed of the solved turn, in turns of the rotor a minute. */
const DEFAULT_PLAYBACK_RPM = 6;

const LESSON_NINE_TEACHING_MESH_DENSITY = 'coarse' as const;
const FIELD_ARROW_DENSITY_STOPS: readonly FieldLineDensity[] = ['low', 'medium', 'high'];

const LESSON_NINE_FIELD_SOURCES: Array<{ id: LessonNineFieldSource; label: string }> = [
  { id: 'stator', label: 'Stator only' },
  { id: 'rotor', label: 'Rotor only' },
  { id: 'combined', label: 'Combined' },
];

const LESSON_TWO_STAGES: Array<{ id: LessonNineStage; title: string; summary: string }> = [
  { id: 'design', title: 'Design', summary: 'Identify the 2p/6s SPM geometry.' },
  { id: 'solve', title: 'Solve', summary: 'Mesh the motor, solve the field, and compare torque across rotor angle.' },
];

const LESSON_ID = 'motor-magnetic-circuit';

const designSettingsStored = (value: unknown): boolean => (
  typeof value === 'object' && value !== null
  && MAGNETIC_CIRCUIT_DESIGN_FIELDS.every((field) => {
    const item = (value as Record<string, unknown>)[field.key];
    return typeof item === 'number' && item >= field.min && item <= field.max;
  })
);

const LESSON_NINE_GOAL_TITLES: Record<LessonNineStage | 'check', string> = {
  design: 'Set the motor’s geometry',
  solve: 'Read the torque over one turn',
  check: 'Explain the torque waveform',
};

const LESSON_NINE_TERMS: readonly LessonTerm[] = [
  { term: '2p/6s SPM', definition: 'A surface permanent-magnet motor with two magnet poles (2p) on the rotor and six slots (6s) in the stator. The magnets sit on the outside of the rotor.' },
  { term: 'Airgap', definition: 'The thin ring of air between the rotor magnets and the stator teeth, in millimeters (mm). All the flux that makes torque has to cross it.' },
  { term: 'Tooth shoe', definition: 'The flared tip of a stator tooth at the airgap bore. It widens the iron face to collect more magnet flux, narrows the slot mouth to smooth the airgap field, and mechanically holds the copper windings inside the slot.' },
  { term: 'Phase current', definition: 'The current in one of the three windings A, B and C, in amperes (A). The three rise and fall in turn, 120° apart.' },
  { term: 'Electrical angle', definition: 'How far through one cycle of the phase currents the motor is, in degrees. This motor has one pair of poles, so it equals the rotor angle.' },
  { term: 'q-axis', definition: 'The direction a quarter of a cycle (90° electrical) ahead of the rotor’s north pole. A stator field pointing there pulls the rotor round hardest.' },
  { term: 'Torque', definition: 'The turning effort on the rotor, in newton-meters (N·m). The sign tells you which way it turns the rotor.' },
  { term: 'Flux density, |B|', definition: 'How strong the magnetic field is at one spot, in tesla (T).' },
  { term: 'FEA', definition: 'Finite element analysis. The solver divides the motor into small triangles (the mesh) and works out the field in each one.' },
];

function tutorialDesignOptions(settings: MagneticCircuitDesignSettings): TutorialLessonOneDesignOptions {
  return {
    airgapMm: settings.airgapMm,
    magnetArcPct: settings.magnetArcPct,
    magnetThicknessMm: settings.magnetThicknessMm,
    meshDensity: LESSON_NINE_TEACHING_MESH_DENSITY,
  };
}

// MeshViewer reads nodes_mm.map(...) directly, so never hand it
// a frame whose geometry hasn't been merged in yet.
function hasRenderableGeometry(
  data: { nodes_mm?: unknown; triangles?: unknown } | null | undefined,
): boolean {
  return Boolean(
    data
    && Array.isArray(data.nodes_mm) && data.nodes_mm.length > 0
    && Array.isArray(data.triangles) && data.triangles.length > 0,
  );
}

function stageOrder(stage: LessonNineStage): number {
  return LESSON_TWO_STAGES.findIndex((item) => item.id === stage);
}

function solveProgressPercent(
  progress: SolveProgress | null,
  status: SolveStatus,
): number {
  if (status === 'complete' || status === 'error') return 100;
  if (status !== 'running') return 0;
  if (!progress || progress.total <= 0) return 6;
  return Math.max(6, Math.min(99, (progress.position / progress.total) * 100));
}

function solveProgressLabel(
  progress: SolveProgress | null,
  status: SolveStatus,
): string {
  if (status === 'complete') return `${LESSON_TWO_SOLVE_POSITIONS} / ${LESSON_TWO_SOLVE_POSITIONS} positions complete`;
  if (status === 'error') return 'Solve stopped';
  if (status !== 'running') return 'Not run';
  if (!progress || progress.total <= 0) return 'Starting FEA';
  const stage = progress.stage;
  // Meshes and solved positions can arrive mixed. Once a position is solved,
  // the count stays on screen instead of switching back to the mesh text.
  const meshing = stage?.endsWith('_mesh') ?? false;
  if (meshing && !(progress.position > 0)) return 'Building mesh';
  if (meshing || stage === 'magneto2d_sweep' || stage === 'torque_sweep') {
    const completed = Math.max(0, Math.min(LESSON_TWO_SOLVE_POSITIONS, progress.position));
    return `${completed} / ${LESSON_TWO_SOLVE_POSITIONS} sweep positions`;
  }
  if (stage === 'magneto2d_single') return 'Solving the selected field frame';
  return `${Math.max(0, progress.position)} / ${Math.max(1, progress.total)} solve steps`;
}

function torquePreview(
  currentMagnitude: number,
  designSettings: MagneticCircuitDesignSettings,
): TorqueWaveformData {
  const scale = Math.pow(1 / Math.max(designSettings.airgapMm, 0.4), 0.65)
    * Math.pow(designSettings.magnetThicknessMm / 4, 0.55)
    * Math.sin((designSettings.magnetArcPct / 100) * Math.PI / 2);
  // The solve times the currents to the rotor, so the torque keeps one
  // direction and pulses once per stator slot (six per turn). The preview has
  // the same shape; its size is only a rough guide until the solve replaces it.
  const electrical_angle_deg = Array.from({ length: 145 }, (_, index) => index * 2.5);
  return {
    electrical_angle_deg,
    torque_Nm: electrical_angle_deg.map((angle) => (
      currentMagnitude * 0.24 * scale * 0.5 * (1 - Math.cos((6 * angle * Math.PI) / 180))
    )),
  };
}

function TrendChart({
  waveform,
  selectedAngleDeg,
  preview,
}: {
  waveform?: TorqueWaveformData | null;
  selectedAngleDeg: number;
  preview: TorqueWaveformData;
}) {
  const hasSolvedWaveform = Boolean(
    waveform
    && waveform.electrical_angle_deg.length === waveform.torque_Nm.length
    && waveform.electrical_angle_deg.length > 2,
  );
  const source = hasSolvedWaveform ? waveform as TorqueWaveformData : preview;
  const points = source.electrical_angle_deg
    .map((angle, index) => ({ angle, torque: source.torque_Nm[index] }))
    .filter((point) => Number.isFinite(point.angle) && Number.isFinite(point.torque));
  // Drawn at about the width of the Inspect card, so the axis text is read at
  // the size it is written.
  const width = 300;
  const height = 196;
  const left = 42;
  const right = width - 16;
  const top = 16;
  const bottom = height - 32;
  const maxAbs = Math.max(0.5, ...points.map((point) => Math.abs(point.torque)));
  const x = (angle: number) => left + (Math.max(0, Math.min(360, angle)) / 360) * (right - left);
  const y = (torque: number) => top + ((maxAbs - torque) / (maxAbs * 2)) * (bottom - top);
  const path = points
    .map((point, index) => `${index === 0 ? 'M' : 'L'} ${x(point.angle).toFixed(1)} ${y(point.torque).toFixed(1)}`)
    .join(' ');
  const selected = points.reduce((nearest, point) => (
    Math.abs(point.angle - selectedAngleDeg) < Math.abs(nearest.angle - selectedAngleDeg) ? point : nearest
  ), points[0] ?? { angle: selectedAngleDeg, torque: 0 });
  const peak = Math.max(...points.map((point) => point.torque), 0);
  const minimum = points.length ? Math.min(...points.map((point) => point.torque)) : 0;

  return (
    <section className="lesson-nine-torque-panel">
      <div className="lesson-nine-torque-heading">
        <div>
          <span>Solved output</span>
          <h2>Torque vs rotor angle</h2>
        </div>
        <em className={waveform ? 'is-solved' : ''}>{waveform ? 'FEA sweep' : 'concept preview'}</em>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Torque versus electrical rotor angle" className="lesson-nine-torque-chart">
        <line x1={left} y1={y(0)} x2={right} y2={y(0)} className="lesson-nine-chart-zero" />
        <line x1={left} y1={top} x2={left} y2={bottom} className="lesson-nine-chart-axis" />
        {[0, 90, 180, 270, 360].map((angle) => (
          <g key={angle}>
            <line x1={x(angle)} y1={top} x2={x(angle)} y2={bottom} className="lesson-nine-chart-grid" />
            <text x={x(angle)} y={height - 12} textAnchor="middle">{angle}°</text>
          </g>
        ))}
        <text x={left - 8} y={top + 4} textAnchor="end">+{maxAbs.toFixed(1)}</text>
        <text x={left - 8} y={y(0) + 4} textAnchor="end">0</text>
        <text x={left - 8} y={bottom + 4} textAnchor="end">−{maxAbs.toFixed(1)}</text>
        <path d={path} className="lesson-nine-torque-line" />
        <line x1={x(selected.angle)} y1={top} x2={x(selected.angle)} y2={bottom} className="lesson-nine-chart-cursor" />
        <circle cx={x(selected.angle)} cy={y(selected.torque)} r="5" className="lesson-nine-chart-point" />
      </svg>
      <div className="lesson-nine-torque-readout">
        <div><span>Selected angle</span><strong>{selected.angle.toFixed(1)}°</strong></div>
        <div><span>Torque</span><strong>{selected.torque >= 0 ? '+' : ''}{selected.torque.toFixed(2)} N·m</strong></div>
        <div><span>Highest torque</span><strong>{peak.toFixed(2)} N·m</strong></div>
        <div><span>Lowest torque</span><strong>{Math.abs(minimum) < 0.005 ? '0.00' : minimum.toFixed(2)} N·m</strong></div>
      </div>
      <p className="lesson-nine-torque-note">
        The phase currents advance with the rotor, so the stator field stays ahead of it and the average torque keeps
        one direction. It rises and falls six times in one turn as the magnets pass the six stator slots.
      </p>
    </section>
  );
}

function ElectricalCycleChart({
  selectedAngleDeg,
  currentMagnitude,
}: {
  selectedAngleDeg: number;
  currentMagnitude: number;
}) {
  const width = 300;
  const height = 168;
  const left = 34;
  const right = width - 16;
  const top = 16;
  const bottom = height - 30;
  const amplitude = Math.max(1, currentMagnitude);
  const cursorAngle = Math.max(0, Math.min(360, selectedAngleDeg));
  const x = (angle: number) => left + (angle / 360) * (right - left);
  const y = (current: number) => top + ((amplitude - current) / (amplitude * 2)) * (bottom - top);
  const phaseDefinitions = [
    { id: 'a', label: 'Iₐ', offsetDeg: 0 },
    { id: 'b', label: 'Iᵦ', offsetDeg: -120 },
    { id: 'c', label: 'I꜀', offsetDeg: 120 },
  ];
  // Keep the plot on the same q-axis convention as the FEA solve:
  // source angle = rotor electrical angle - 90 degrees at gamma = 0.
  const currentAt = (angleDeg: number, offsetDeg: number) => (
    currentMagnitude * Math.sin(((angleDeg - 90 + offsetDeg) * Math.PI) / 180)
  );
  const pathFor = (offsetDeg: number) => Array.from({ length: 73 }, (_, index) => index * 5)
    .map((angle, index) => `${index === 0 ? 'M' : 'L'} ${x(angle).toFixed(1)} ${y(currentAt(angle, offsetDeg)).toFixed(1)}`)
    .join(' ');
  const signedCurrent = (value: number) => `${value >= 0 ? '+' : '−'}${Math.abs(value).toFixed(2)} A`;

  return (
    <section className="lesson-nine-cycle-panel">
      <div className="lesson-nine-torque-heading">
        <div>
          <span>Electrical cycle</span>
          <h2>Balanced phase currents</h2>
        </div>
        <em>120° apart</em>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Three-phase current electrical cycle" className="lesson-nine-cycle-chart">
        <line x1={left} y1={y(0)} x2={right} y2={y(0)} className="lesson-nine-chart-zero" />
        <line x1={left} y1={top} x2={left} y2={bottom} className="lesson-nine-chart-axis" />
        {[0, 90, 180, 270, 360].map((angle) => (
          <g key={angle}>
            <line x1={x(angle)} y1={top} x2={x(angle)} y2={bottom} className="lesson-nine-chart-grid" />
            <text x={x(angle)} y={height - 10} textAnchor="middle">{angle}°</text>
          </g>
        ))}
        <text x={left - 7} y={top + 4} textAnchor="end">+{amplitude.toFixed(0)}</text>
        <text x={left - 7} y={y(0) + 4} textAnchor="end">0</text>
        <text x={left - 7} y={bottom + 4} textAnchor="end">−{amplitude.toFixed(0)}</text>
        {phaseDefinitions.map((phase) => (
          <path key={phase.id} d={pathFor(phase.offsetDeg)} className={`lesson-nine-current-line is-${phase.id}`} />
        ))}
        <line x1={x(cursorAngle)} y1={top} x2={x(cursorAngle)} y2={bottom} className="lesson-nine-chart-cursor" />
        {phaseDefinitions.map((phase) => (
          <circle
            key={phase.id}
            cx={x(cursorAngle)}
            cy={y(currentAt(cursorAngle, phase.offsetDeg))}
            r="4"
            className={`lesson-nine-current-point is-${phase.id}`}
          />
        ))}
      </svg>
      <div className="lesson-nine-current-readout">
        {phaseDefinitions.map((phase) => (
          <div key={phase.id} className={`is-${phase.id}`}>
            <span>{phase.label}</span>
            <strong>{signedCurrent(currentAt(cursorAngle, phase.offsetDeg))}</strong>
          </div>
        ))}
      </div>
      <p className="lesson-nine-cycle-note">
        The balanced source currents follow the rotor q-axis through the solved sweep.
      </p>
    </section>
  );
}

export const LearningMotorMagneticCircuit: React.FC<LearningMotorMagneticCircuitProps> = ({
  onBackToCatalog,
  stage,
  onStageChange,
  onHeaderProgressChange,
}) => {
  const [internalStage, setInternalStage] = React.useState<MagneticCircuitStage>('design');
  // The machine settings are kept for the tab, so a reload or a trip to the
  // catalog comes back to the same motor. The solved frames are not kept.
  const [designSettings, setDesignSettings] = useLessonSessionState<MagneticCircuitDesignSettings>(
    LESSON_ID, 'designSettings', MAGNETIC_CIRCUIT_DEFAULT_DESIGN, designSettingsStored,
  );
  const [currentMagnitude, setCurrentMagnitude] = useLessonSessionState(
    LESSON_ID, 'currentMagnitude', MAGNETIC_CIRCUIT_PHASE_CURRENT.default,
    (value) => typeof value === 'number'
      && value >= MAGNETIC_CIRCUIT_PHASE_CURRENT.min && value <= MAGNETIC_CIRCUIT_PHASE_CURRENT.max,
  );
  // Whether the motor had been solved when the lesson was left.
  const [, setSolvedBefore] = useLessonSessionState(LESSON_ID, 'solved', false);
  const [showFieldLines, setShowFieldLines] = React.useState(true);
  const [showContourLines, setShowContourLines] = React.useState(false);
  const [showFluxDensity, setShowFluxDensity] = React.useState(true);
  const [showMeshOverlay, setShowMeshOverlay] = React.useState(false);
  const [fieldArrowDensity, setFieldArrowDensity] = React.useState<FieldLineDensity>('medium');
  const [fieldColorRangeMode, setFieldColorRangeMode] = React.useState<FieldColorRangeMode>('fixed');
  const [fieldMagnifier, setFieldMagnifier] = React.useState(false);
  const [showFieldMagnets, setShowFieldMagnets] = React.useState(false);
  const [showFieldAirgap, setShowFieldAirgap] = React.useState(false);
  const [showFieldMagnetLabels, setShowFieldMagnetLabels] = React.useState(false);
  const [fieldProbeReading, setFieldProbeReading] = React.useState<{
    probe: FieldProbe;
    description: FieldProbeDescription;
  } | null>(null);
  const fieldLayerMenu = useLayerMenu();
  const [showThreeD, setShowThreeD] = React.useState(false);
  // The mesh viewer draws its zoom buttons into this element in the dock.
  const [zoomSlot, setZoomSlot] = React.useState<HTMLSpanElement | null>(null);
  // The solved field view (FieldResultPlot) draws its zoom/fit controls here.
  const [fieldZoomSlot, setFieldZoomSlot] = React.useState<HTMLSpanElement | null>(null);
  // The 2D CAD motor view draws its zoom/fit controls into this dock slot.
  const [motorNavSlot, setMotorNavSlot] = React.useState<HTMLSpanElement | null>(null);
  // The 3D view portals its Outside-in peel slider and Parts list into the dock.
  const [dock3dSlot, setDock3dSlot] = React.useState<HTMLSpanElement | null>(null);
  const [threeResetSignal, setThreeResetSignal] = React.useState(0);
  const [viewOverlays, setViewOverlays] = React.useState<PublicCanvasOverlays>(NO_CANVAS_OVERLAYS);
  const [showPhases, setShowPhases] = React.useState(false);
  const [showToothPoles, setShowToothPoles] = React.useState(false);
  const [showCoilColors, setShowCoilColors] = React.useState(true);
  const [activeDimension, setActiveDimension] = React.useState<DimensionId | null>(null);
  const [hoveredDimension, setHoveredDimension] = React.useState<DimensionId | null>(null);
  const [editingDimension, setEditingDimension] = React.useState<DimensionId | null>(null);
  const [selectedComponent, setSelectedComponent] = React.useState<PublicMotorComponentSelection | null>(null);
  const [threeExplodedAmount, setThreeExplodedAmount] = React.useState(0);
  const [previewSpinning, setPreviewSpinning] = React.useState(false);
  const [previewRpm, setPreviewRpm] = React.useState(20);
  const [previewAngleDeg, setPreviewAngleDeg] = React.useState(0);
  const previewSpinFrameRef = React.useRef(0);
  const previewSpinPrevTimeRef = React.useRef<number | null>(null);
  const [meshStatus, setMeshStatus] = React.useState<'idle' | 'meshing' | 'complete' | 'error'>('idle');
  const [meshData, setMeshData] = React.useState<MeshPreviewData | null>(null);
  const [meshDesignSettings, setMeshDesignSettings] = React.useState<MagneticCircuitDesignSettings | null>(null);
  const [meshError, setMeshError] = React.useState<string | null>(null);
  const [solveStatus, setSolveStatus] = React.useState<SolveStatus>('idle');
  const [solveResult, setSolveResult] = React.useState<TutorialLessonOneSolveResult | null>(null);
  const [solveProgress, setSolveProgress] = React.useState<SolveProgress | null>(null);
  const [solveError, setSolveError] = React.useState<string | null>(null);
  const [fieldSource, setFieldSource] = React.useState<LessonNineFieldSource>('combined');
  const [fieldSourceSweeps, setFieldSourceSweeps] = React.useState<{
    stator: LessonOneFieldCompositionResult | null;
    rotor: LessonOneFieldCompositionResult | null;
  }>({ stator: null, rotor: null });
  const [fieldSourceStatus, setFieldSourceStatus] = React.useState<'idle' | 'loading' | 'ready' | 'error'>('idle');
  const [fieldSourceError, setFieldSourceError] = React.useState<string | null>(null);
  const [hasSolvedOnce, setHasSolvedOnce] = React.useState(false);
  const [activeFieldFrameData, setActiveFieldFrameData] = React.useState<FieldLinePlotData | null>(null);
  const [fieldFrameStatus, setFieldFrameStatus] = React.useState<'idle' | 'loading' | 'ready' | 'error'>('idle');
  const [inspectionAngle, setInspectionAngle] = React.useState<number | null>(null);
  const [playing, setPlaying] = React.useState(false);
  // How fast the solved turn is replayed. A drawing speed, not the motor's.
  const [playbackRpm, setPlaybackRpm] = React.useState(DEFAULT_PLAYBACK_RPM);
  const [lessonCheckOpen, setLessonCheckOpen] = React.useState(false);
  const { isLessonComplete, setLessonComplete } = useLearningProgress();
  const [knowledgePassed, setKnowledgePassed] = React.useState(() => isLessonComplete(LESSON_ID));
  const openInWorkspace = React.useContext(LessonOpenWorkspaceContext);
  const solveClient = useLessonSolveClient();
  // On coilem.com the settings step on the precomputed grid, one design value at a time.
  const webGrid = useLessonInputGrid().magneticCircuit;
  const designFields = React.useMemo(
    () => MAGNETIC_CIRCUIT_DESIGN_FIELDS.map((field) => (webGrid ? { ...field, ...webGrid[field.key] } : field)),
    [webGrid],
  );
  const phaseCurrentRange = webGrid?.phaseCurrentA ?? MAGNETIC_CIRCUIT_PHASE_CURRENT;
  const changedDesignKey = webGrid?.oneAtATime
    ? designFields.find((field) => Math.abs(designSettings[field.key] - MAGNETIC_CIRCUIT_DEFAULT_DESIGN[field.key]) > 1e-9)?.key
    : undefined;

  React.useEffect(() => {
    if (knowledgePassed) setLessonComplete(LESSON_ID, true);
  }, [knowledgePassed, setLessonComplete]);

  const meshRequestIdRef = React.useRef(0);
  const solveRequestIdRef = React.useRef(0);
  const fieldFrameRequestIdRef = React.useRef(0);
  const fieldSourceRequestIdRef = React.useRef(0);
  const fieldFrameCacheRef = React.useRef(new Map<string, FieldLinePlotData>());
  const solveAbortRef = React.useRef<AbortController | null>(null);
  const mountedRef = React.useRef(true);

  const requestedStage = stage ?? internalStage;
  // Lesson 9 intentionally folds its former Mesh stop into Solve. Treat any
  // persisted/legacy mesh stage as Solve so old sessions cannot reopen the
  // removed intermediate screen.
  const lessonStage: LessonNineStage = requestedStage === 'design' ? 'design' : 'solve';
  const currentStageOrder = stageOrder(lessonStage);
  const activeStageItem = LESSON_TWO_STAGES[currentStageOrder] ?? LESSON_TWO_STAGES[0];
  const meshMatchesDesign = designSettingsEqual(meshDesignSettings, designSettings);
  const meshComplete = meshStatus === 'complete' && meshData !== null && meshMatchesDesign;

  const solvedFieldFrames = React.useMemo(() => {
    const frames = fieldSource === 'combined'
      ? solveResult?.field_line_frames ?? solveResult?.live_field_line_frames ?? []
      : fieldSourceSweeps[fieldSource]?.frames ?? [];
    return frames.filter((frame): frame is LiveFieldLineFrameData => (
      typeof frame?.angle_deg === 'number' && Number.isFinite(frame.angle_deg)
    ));
  }, [fieldSource, fieldSourceSweeps, solveResult]);

  const playbackAngles = React.useMemo(() => {
    const sorted = solvedFieldFrames
      .map((frame) => ((frame.angle_deg % 360) + 360) % 360)
      .sort((a, b) => a - b);
    return sorted.filter((angle, index) => index === 0 || Math.abs(angle - sorted[index - 1]) > 0.05);
  }, [solvedFieldFrames]);

  // The frame with the strongest airgap flux best shows the closed loop.
  const bestFrame = React.useMemo(() => {
    if (solvedFieldFrames.length === 0) return null;
    return solvedFieldFrames.reduce((best, frame) => {
      const framePeak = peakAirgapRadialB(frame.airgap_brbt, frame.airgap_b_stats) ?? -1;
      const bestPeak = peakAirgapRadialB(best.airgap_brbt, best.airgap_b_stats) ?? -1;
      return framePeak > bestPeak ? frame : best;
    }, solvedFieldFrames[0]);
  }, [solvedFieldFrames]);

  const activeFieldFrame = React.useMemo(() => {
    if (solvedFieldFrames.length === 0) return null;
    const target = inspectionAngle ?? bestFrame?.angle_deg ?? solvedFieldFrames[0].angle_deg;
    return solvedFieldFrames.reduce((nearest, frame) => (
      circularAngleDistance(frame.angle_deg, target) < circularAngleDistance(nearest.angle_deg, target)
        ? frame
        : nearest
    ), solvedFieldFrames[0]);
  }, [bestFrame, inspectionAngle, solvedFieldFrames]);

  const activeFieldFrameArtifactId = activeFieldFrame?.full_field_frame_artifact?.artifact_id
    ?? activeFieldFrame?.field_frame_artifact?.artifact_id
    ?? null;

  const setLessonStage = React.useCallback((nextStage: LessonNineStage) => {
    setLessonCheckOpen(false);
    if (nextStage === 'design') {
      setPlaying(false);
      setShowThreeD(false);
    }
    setInternalStage(nextStage);
    onStageChange?.(nextStage);
  }, [onStageChange]);

  const resetSolveForReSolve = React.useCallback(() => {
    setPlaying(false);
    fieldSourceRequestIdRef.current += 1;
    fieldFrameCacheRef.current.clear();
    setSolveResult(null);
    setFieldSource('combined');
    setFieldSourceSweeps({ stator: null, rotor: null });
    setFieldSourceStatus('idle');
    setFieldSourceError(null);
    setActiveFieldFrameData(null);
    setFieldFrameStatus('idle');
    setInspectionAngle(null);
    if (solveStatus !== 'running') {
      setSolveStatus('idle');
      setSolveProgress(null);
      setSolveError(null);
    }
  }, [solveStatus]);

  const resetMeshAndSolve = React.useCallback(() => {
    setPlaying(false);
    meshRequestIdRef.current += 1;
    solveRequestIdRef.current += 1;
    fieldFrameRequestIdRef.current += 1;
    fieldSourceRequestIdRef.current += 1;
    fieldFrameCacheRef.current.clear();
    void solveClient.cancelSolve().catch(() => undefined);
    solveAbortRef.current?.abort();
    solveAbortRef.current = null;
    setMeshData(null);
    setMeshDesignSettings(null);
    setMeshStatus('idle');
    setMeshError(null);
    setSolveResult(null);
    setSolveStatus('idle');
    setSolveProgress(null);
    setSolveError(null);
    setFieldSource('combined');
    setFieldSourceSweeps({ stator: null, rotor: null });
    setFieldSourceStatus('idle');
    setFieldSourceError(null);
    setActiveFieldFrameData(null);
    setFieldFrameStatus('idle');
    setInspectionAngle(null);
  }, [solveClient]);

  const handleDesignSettingChange = React.useCallback((key: MagneticCircuitDesignKey, value: number) => {
    if (!Number.isFinite(value)) return;
    const field = designFields.find((item) => item.key === key);
    if (!field) return;
    const nextValue = webGrid ? snapToGrid(value, field) : clampNumber(value, field.min, field.max);
    if (Math.abs(designSettings[key] - nextValue) < 1e-9) return;
    if (changedDesignKey && changedDesignKey !== key) return;
    setLessonCheckOpen(false);
    resetMeshAndSolve();
    setDesignSettings((current) => ({ ...current, [key]: nextValue }));
  }, [changedDesignKey, designFields, designSettings, resetMeshAndSolve, webGrid]);

  const resetDesignSettings = React.useCallback(() => {
    setLessonCheckOpen(false);
    resetMeshAndSolve();
    setDesignSettings({ ...MAGNETIC_CIRCUIT_DEFAULT_DESIGN });
  }, [resetMeshAndSolve]);

  const handlePhaseCurrentChange = React.useCallback((value: number) => {
    if (!Number.isFinite(value)) return;
    setLessonCheckOpen(false);
    resetSolveForReSolve();
    setCurrentMagnitude(webGrid
      ? snapToGrid(value, webGrid.phaseCurrentA)
      : clampNumber(value, MAGNETIC_CIRCUIT_PHASE_CURRENT.min, MAGNETIC_CIRCUIT_PHASE_CURRENT.max));
  }, [resetSolveForReSolve, webGrid]);

  const runMesh = React.useCallback(async (): Promise<MeshPreviewData | null> => {
    const requestId = meshRequestIdRef.current + 1;
    const requestDesign = { ...designSettings };
    meshRequestIdRef.current = requestId;
    setMeshStatus('meshing');
    setMeshError(null);
    setMeshDesignSettings(null);
    try {
      const mesh = await solveClient.fetchTutorialLessonOneMeshPreview(tutorialDesignOptions(requestDesign));
      if (!mountedRef.current || meshRequestIdRef.current !== requestId) return null;
      setMeshData(mesh);
      setMeshDesignSettings(requestDesign);
      setMeshStatus('complete');
      return mesh;
    } catch (error) {
      if (!mountedRef.current || meshRequestIdRef.current !== requestId) return null;
      setMeshData(null);
      setMeshDesignSettings(null);
      setMeshStatus('error');
      const message = error instanceof Error ? error.message : 'Mesh preview failed.';
      setMeshError(message);
      throw error instanceof Error ? error : new Error(message);
    }
  }, [designSettings, solveClient]);

  const startSolveStream = React.useCallback((requestId: number) => {
    if (!mountedRef.current || solveRequestIdRef.current !== requestId) return;
    setSolveProgress({ position: 0, total: 0, stage: 'starting', elapsed_s: 0 });

    const controller = solveClient.solveTutorialLessonOneStream(
      {
        phaseCurrentA: currentMagnitude,
        currentAngleDeg: 0,
        ...tutorialDesignOptions(designSettings),
      },
      (progress) => {
        if (!mountedRef.current || solveRequestIdRef.current !== requestId) return;
        setSolveProgress(progress);
      },
      (result) => {
        if (!mountedRef.current || solveRequestIdRef.current !== requestId) return;
        const completedPositions = result.tutorial_solve?.positions ?? LESSON_TWO_SOLVE_POSITIONS;
        setSolveResult(result);
        setSolveProgress({ position: completedPositions, total: completedPositions, stage: 'complete', elapsed_s: 0 });
        setSolveStatus('complete');
        setFieldSource('combined');
        setFieldSourceStatus('ready');
        setHasSolvedOnce(true);
        solveAbortRef.current = null;
      },
      (error) => {
        if (!mountedRef.current || solveRequestIdRef.current !== requestId) return;
        setSolveResult(null);
        setSolveStatus('error');
        setSolveError(error.message || 'Lesson solve failed.');
        solveAbortRef.current = null;
      },
    );
    solveAbortRef.current = controller;
  }, [currentMagnitude, designSettings, solveClient]);

  const runSolvePipeline = React.useCallback(async () => {
    const requestId = solveRequestIdRef.current + 1;
    solveRequestIdRef.current = requestId;
    solveAbortRef.current?.abort();
    solveAbortRef.current = null;
    setLessonStage('solve');
    setPlaying(false);
    fieldFrameCacheRef.current.clear();
    setLessonCheckOpen(false);
    setSolveStatus('running');
    setSolveProgress({ position: 0, total: 1, stage: 'gmsh_mesh', elapsed_s: 0 });
    setSolveError(null);
    setFieldSource('combined');
    setFieldSourceSweeps({ stator: null, rotor: null });
    setFieldSourceStatus('idle');
    setFieldSourceError(null);
    setSolveResult(null);
    setActiveFieldFrameData(null);
    setFieldFrameStatus('idle');
    setInspectionAngle(null);

    try {
      const mesh = meshComplete && meshData ? meshData : await runMesh();
      if (!mountedRef.current || solveRequestIdRef.current !== requestId || !mesh) return;
      startSolveStream(requestId);
    } catch (error) {
      if (!mountedRef.current || solveRequestIdRef.current !== requestId) return;
      setSolveStatus('error');
      setSolveProgress(null);
      setSolveError(error instanceof Error ? error.message : 'Mesh generation failed.');
    }
  }, [meshComplete, meshData, runMesh, setLessonStage, startSolveStream]);

  React.useEffect(() => {
    if (solveStatus === 'complete') setSolvedBefore(true);
    // A setting changed after the solve: that solve no longer stands.
    else if (solveStatus === 'idle' && hasSolvedOnce) setSolvedBefore(false);
  }, [hasSolvedOnce, setSolvedBefore, solveStatus]);

  // Reopened on the Solve step after a reload or a trip to the catalog: restore
  // the step without auto-starting a heavy full-motor FEA solve unprompted.
  useLessonResume(LESSON_ID, lessonStage, () => {
    setLessonStage('solve');
  });

  const handleCancelSolve = React.useCallback(() => {
    if (solveStatus !== 'running') return;
    meshRequestIdRef.current += 1;
    solveRequestIdRef.current += 1;
    fieldFrameRequestIdRef.current += 1;
    fieldSourceRequestIdRef.current += 1;
    void solveClient.cancelSolve().catch(() => undefined);
    solveAbortRef.current?.abort();
    solveAbortRef.current = null;
    setSolveResult(null);
    setPlaying(false);
    setSolveStatus('idle');
    setSolveProgress(null);
    setSolveError(null);
    setFieldSource('combined');
    setFieldSourceSweeps({ stator: null, rotor: null });
    setFieldSourceStatus('idle');
    setFieldSourceError(null);
    setActiveFieldFrameData(null);
    setFieldFrameStatus('idle');
    if (meshStatus === 'meshing') {
      setMeshData(null);
      setMeshDesignSettings(null);
      setMeshStatus('idle');
      setMeshError(null);
    }
  }, [meshStatus, solveClient, solveStatus]);

  const handlePrimaryAdvance = React.useCallback(() => {
    if (solveStatus === 'running') {
      handleCancelSolve();
      return;
    }
    void runSolvePipeline();
  }, [handleCancelSolve, runSolvePipeline, solveStatus]);

  const selectFieldSource = React.useCallback(async (nextSource: LessonNineFieldSource) => {
    if (solveStatus !== 'complete' || showThreeD || fieldSourceStatus === 'loading') return;
    const cachedSweep = nextSource === 'combined' ? null : fieldSourceSweeps[nextSource];
    if (nextSource === fieldSource && (nextSource === 'combined' || cachedSweep)) return;

    setPlaying(false);
    fieldFrameRequestIdRef.current += 1;
    setActiveFieldFrameData(null);
    setFieldSourceError(null);
    setFieldSource(nextSource);

    if (nextSource === 'combined' || cachedSweep) {
      setFieldSourceStatus('ready');
      setFieldFrameStatus('loading');
      return;
    }

    const requestId = fieldSourceRequestIdRef.current + 1;
    fieldSourceRequestIdRef.current = requestId;
    setFieldSourceStatus('loading');
    setFieldFrameStatus('loading');
    try {
      const result = await solveClient.fetchLessonOneFieldComposition(
        nextSource === 'stator' ? 'armature' : 'pm',
        {
          phaseCurrentA: currentMagnitude,
          currentAngleDeg: 0,
          ...tutorialDesignOptions(designSettings),
        },
      );
      if (!mountedRef.current || fieldSourceRequestIdRef.current !== requestId) return;
      setFieldSourceSweeps((current) => ({ ...current, [nextSource]: result }));
      setFieldSourceStatus('ready');
    } catch (error) {
      if (!mountedRef.current || fieldSourceRequestIdRef.current !== requestId) return;
      setFieldSourceStatus('error');
      setFieldFrameStatus('error');
      setFieldSourceError(
        error instanceof Error ? error.message : `The ${nextSource}-only field solve failed.`,
      );
    }
  }, [
    currentMagnitude,
    designSettings,
    fieldSource,
    fieldSourceStatus,
    fieldSourceSweeps,
    showThreeD,
    solveClient,
    solveStatus,
  ]);

  // Mount / unmount lifecycle.
  React.useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      meshRequestIdRef.current += 1;
      solveRequestIdRef.current += 1;
      fieldFrameRequestIdRef.current += 1;
      fieldSourceRequestIdRef.current += 1;
      solveAbortRef.current?.abort();
      solveAbortRef.current = null;
    };
  }, []);

  // Default-select the strongest-flux frame once a solve completes.
  React.useEffect(() => {
    if (solveStatus === 'complete' && bestFrame) {
      setInspectionAngle((prev) => (prev ?? bestFrame.angle_deg));
    }
  }, [bestFrame, solveStatus]);

  // Fetch the full field-frame artifact for the selected frame (carries
  // element_b_mag_t + airgap stats), merging in the mesh geometry like Lesson 1.
  React.useEffect(() => {
    if (lessonStage !== 'solve' || solveStatus !== 'complete' || !activeFieldFrameArtifactId) {
      if (solveStatus !== 'complete') {
        setActiveFieldFrameData(null);
        setFieldFrameStatus('idle');
      }
      return undefined;
    }
    const cachedFrame = fieldFrameCacheRef.current.get(activeFieldFrameArtifactId);
    if (cachedFrame) {
      setActiveFieldFrameData(cachedFrame);
      setFieldFrameStatus('ready');
      return undefined;
    }
    const requestId = fieldFrameRequestIdRef.current + 1;
    fieldFrameRequestIdRef.current = requestId;
    setFieldFrameStatus('loading');

    solveClient.fetchSolveFieldFrameArtifact(activeFieldFrameArtifactId)
      .then((payload) => {
        if (!mountedRef.current || fieldFrameRequestIdRef.current !== requestId) return;
        const frame = payload.field_line_frame;
        const frameData = {
          ...(meshData ?? {}),
          ...frame,
          // Full field artifacts carry geometry at the solved rotor position.
          // Preserve the frame metadata so the viewer never pairs a newly
          // selected angle with the preceding artifact while the next loads.
          angle_deg: frame.angle_deg ?? activeFieldFrame?.angle_deg,
          config_summary: frame.config_summary ?? meshData?.config_summary,
          mesh_info: frame.mesh_info ?? meshData?.mesh_info,
          nodes_mm: frame.nodes_mm?.length ? frame.nodes_mm : meshData?.nodes_mm,
          triangles: frame.triangles?.length ? frame.triangles : meshData?.triangles,
          regions: frame.regions?.length ? frame.regions : meshData?.regions,
          n_pole_pitches: frame.n_pole_pitches ?? meshData?.n_pole_pitches,
          total_span_deg: frame.total_span_deg ?? meshData?.total_span_deg,
        } as FieldLinePlotData;

        // Geometry is supplied by the mesh; if it hasn't arrived yet, wait for
        // it rather than handing MeshViewer a frame with no nodes. This effect
        // re-runs when meshData lands (it's a dependency).
        if (!hasRenderableGeometry(frameData)) {
          setFieldFrameStatus('loading');
          return;
        }
        fieldFrameCacheRef.current.set(activeFieldFrameArtifactId, frameData);
        setActiveFieldFrameData(frameData);
        setFieldFrameStatus('ready');
      })
      .catch(() => {
        if (!mountedRef.current || fieldFrameRequestIdRef.current !== requestId) return;
        setPlaying(false);
        setActiveFieldFrameData(null);
        setFieldFrameStatus('error');
      });

    return () => {
      fieldFrameRequestIdRef.current += 1;
    };
  }, [activeFieldFrame, activeFieldFrameArtifactId, lessonStage, meshData, solveClient, solveStatus]);

  const solveStale = lessonStage === 'solve' && solveStatus === 'idle' && hasSolvedOnce;
  // Once the solve is complete the primary button moves on to the check, so
  // there is no label for that case here.
  const primaryActionLabel = lessonStage === 'design'
    ? 'Solve motor'
    : solveStatus === 'running'
      ? 'Cancel solve'
      : solveStatus === 'error'
        ? 'Retry solve'
        : solveStale
          ? 'Re-solve'
          : 'Solve motor';

  const solveComplete = solveStatus === 'complete';
  const progressSteps = React.useMemo<LearningLessonProgressStep[]>(() => [
    ...LESSON_TWO_STAGES.map((item, index) => ({
      id: item.id,
      label: item.title,
      complete: lessonCheckOpen || index < currentStageOrder || (item.id === 'solve' && (solveComplete || knowledgePassed)),
      available: true,
    })),
    {
      id: 'check',
      label: 'Check',
      complete: knowledgePassed,
      available: solveComplete || lessonCheckOpen || knowledgePassed,
    },
  ], [currentStageOrder, knowledgePassed, lessonCheckOpen, solveComplete]);
  const headerProgress = React.useMemo<LearningLessonHeaderProgress>(() => ({
    lessonNumber: 8,
    lessonCount: 22,
    title: 'Build the 2p/6s Three-Phase Motor',
    currentStepId: lessonCheckOpen ? 'check' : lessonStage,
    steps: progressSteps,
    onStepSelect: (stepId) => {
      if (stepId === 'check') {
        if (solveComplete || knowledgePassed) {
          setPlaying(false);
          setLessonCheckOpen(true);
        }
        return;
      }
      setLessonCheckOpen(false);
      if (stepId === 'design') {
        if (solveStatus === 'running') handleCancelSolve();
        setLessonStage('design');
      } else if (stepId === 'solve') {
        if (lessonStage === 'design' && solveStatus !== 'complete') {
          void runSolvePipeline();
        } else {
          setLessonStage('solve');
        }
      }
    },
  }), [handleCancelSolve, knowledgePassed, lessonCheckOpen, lessonStage, progressSteps, runSolvePipeline, setLessonStage, solveComplete, solveStatus]);

  React.useEffect(() => {
    onHeaderProgressChange?.(headerProgress);
  }, [headerProgress, onHeaderProgressChange]);

  const selectedFrameAngle = inspectionAngle ?? activeFieldFrame?.angle_deg ?? 0;
  const renderedFrameAngle = activeFieldFrameData?.angle_deg ?? selectedFrameAngle;
  const playbackFrameIndex = selectedFrameAngle >= 359.9
    ? playbackAngles.length
    : playbackAngles.reduce((nearestIndex, angle, index) => (
      circularAngleDistance(angle, selectedFrameAngle)
        < circularAngleDistance(playbackAngles[nearestIndex] ?? angle, selectedFrameAngle)
        ? index
        : nearestIndex
    ), 0);

  const selectPlaybackFrame = React.useCallback((nextIndex: number) => {
    if (!playbackAngles.length) return;
    setPlaying(false);
    setInspectionAngle(nextIndex >= playbackAngles.length ? 360 : playbackAngles[Math.max(0, nextIndex)]);
  }, [playbackAngles]);

  const playCycle = React.useCallback(() => {
    if (!playbackAngles.length) return;
    setInspectionAngle(playbackAngles[0]);
    setPlaying(true);
  }, [playbackAngles]);

  React.useEffect(() => {
    if (
      !playing
      || solveStatus !== 'complete'
      || fieldFrameStatus !== 'ready'
      || !playbackAngles.length
    ) return undefined;
    const timer = window.setTimeout(() => {
      setInspectionAngle((currentAngle) => {
        const target = currentAngle ?? playbackAngles[0];
        const currentIndex = target >= 359.9
          ? playbackAngles.length
          : playbackAngles.reduce((nearestIndex, angle, index) => (
            circularAngleDistance(angle, target)
              < circularAngleDistance(playbackAngles[nearestIndex] ?? angle, target)
              ? index
              : nearestIndex
          ), 0);
        // Keep turning until paused, as the motor's solve view does.
        if (currentIndex >= playbackAngles.length - 1) return playbackAngles[0];
        return playbackAngles[currentIndex + 1];
      });
      // One mechanical turn of this two-pole motor is one electrical cycle.
    }, Math.max(16, 60_000 / playbackRpm / playbackAngles.length));
    return () => window.clearTimeout(timer);
  }, [fieldFrameStatus, playbackAngles, playbackRpm, playing, selectedFrameAngle, solveStatus]);

  const motorPreviewVisible = showThreeD || lessonStage === 'design';

  React.useEffect(() => {
    if (!motorPreviewVisible || solveStatus === 'complete' || !previewSpinning) {
      previewSpinPrevTimeRef.current = null;
      return undefined;
    }
    const animate = (timestamp: number) => {
      const previous = previewSpinPrevTimeRef.current ?? timestamp;
      previewSpinPrevTimeRef.current = timestamp;
      const elapsedSeconds = Math.min((timestamp - previous) / 1_000, 0.1);
      setPreviewAngleDeg((angle) => (angle + previewRpm * 6 * elapsedSeconds) % 360);
      previewSpinFrameRef.current = window.requestAnimationFrame(animate);
    };
    previewSpinFrameRef.current = window.requestAnimationFrame(animate);
    return () => window.cancelAnimationFrame(previewSpinFrameRef.current);
  }, [motorPreviewVisible, previewRpm, previewSpinning, solveStatus]);

  React.useEffect(() => {
    if (!motorPreviewVisible) setPreviewSpinning(false);
  }, [motorPreviewVisible]);

  const motorViewRotorAngle = solveStatus === 'complete'
    ? selectedFrameAngle
    : previewAngleDeg;
  const motorViewActiveRpm = solveStatus === 'complete' ? playbackRpm : previewRpm;
  const toggleViewOverlay = (overlay: keyof PublicCanvasOverlays) => {
    setViewOverlays((current) => ({ ...current, [overlay]: !current[overlay] }));
  };
  const previewTorqueWaveform = torquePreview(currentMagnitude, designSettings);
  const threeDMotorConfig = React.useMemo(
    () => lessonNineMotorConfig(designSettings, currentMagnitude),
    [currentMagnitude, designSettings],
  );
  const motorGeometryPreview = React.useMemo(
    () => buildLessonNineGeometryPreview(threeDMotorConfig),
    [threeDMotorConfig],
  );
  const showDimensionReadout = !showThreeD && lessonStage === 'design' && viewOverlays.dimensions;
  const dimensionAnnotations = React.useMemo(
    () => (showDimensionReadout ? buildDimensionAnnotations(threeDMotorConfig, motorGeometryPreview) : []),
    [motorGeometryPreview, showDimensionReadout, threeDMotorConfig],
  );
  const activeFieldPlot = React.useMemo<PublicFieldLinePlot | null>(() => {
    if (!activeFieldFrameData || !hasRenderableGeometry(activeFieldFrameData)) return null;
    return {
      angle_deg: activeFieldFrameData.angle_deg,
      nodes_mm: activeFieldFrameData.nodes_mm,
      triangles: activeFieldFrameData.triangles,
      regions: activeFieldFrameData.regions,
      element_b_mag_t: activeFieldFrameData.element_b_mag_t ?? [],
      element_bx_t: activeFieldFrameData.element_bx_t,
      element_by_t: activeFieldFrameData.element_by_t,
      contour_levels: activeFieldFrameData.contour_levels ?? [],
      az_min: activeFieldFrameData.az_min,
      az_max: activeFieldFrameData.az_max,
      n_pole_pitches: activeFieldFrameData.n_pole_pitches,
      total_span_deg: activeFieldFrameData.total_span_deg,
      airgap_brbt: activeFieldFrameData.airgap_brbt ?? null,
    };
  }, [activeFieldFrameData]);
  const fieldPhaseDrive = React.useMemo<PhaseDrive>(() => ({
    mode: 'sinusoidal',
    currentAngleDeg: threeDMotorConfig.solve_params.current_angle_deg,
    currentAngleReference: 'q_axis',
    currentAmplitudeA: currentMagnitude,
    commutationAdvanceDeg: threeDMotorConfig.solve_params.commutation_advance_deg,
    axisOffsetDeg: Number(motorGeometryPreview.metadata.phase_axis_offset_elec_deg ?? 0),
    poleCount: threeDMotorConfig.rotor.pole_count,
  }), [currentMagnitude, motorGeometryPreview.metadata.phase_axis_offset_elec_deg, threeDMotorConfig]);
  const fieldPhaseCycle = React.useMemo(() => {
    const recorded = phaseCycleFromFrames(
      solveResult?.slot_excitation_frames,
      true,
      solveResult?.tutorial_solve?.positions,
      solveResult?.torque_waveform?.electrical_angle_deg,
    );
    if (recorded) return recorded;
    if (!solvedFieldFrames.length) return null;
    const angles = playbackAngles.length ? playbackAngles : [0];
    const syntheticFrames = angles.map((angleDeg) => {
      const unit = phaseCurrents(fieldPhaseDrive, angleDeg);
      return {
        angle_deg: angleDeg,
        phase_current_a: [
          unit[0] * currentMagnitude,
          unit[1] * currentMagnitude,
          unit[2] * currentMagnitude,
        ],
      };
    });
    return phaseCycleFromFrames(syntheticFrames, true, angles.length, angles);
  }, [currentMagnitude, fieldPhaseDrive, playbackAngles, solveResult, solvedFieldFrames.length]);
  const isPmOnlyField = fieldSource === 'rotor';
  const fieldCurrentsA = React.useMemo(() => (
    fieldPhaseCycle && !isPmOnlyField && (showPhases || showToothPoles)
      ? phaseCurrentsAt(fieldPhaseCycle, renderedFrameAngle)
      : null
  ), [fieldPhaseCycle, isPmOnlyField, renderedFrameAngle, showPhases, showToothPoles]);
  const fieldToothPolesAvailable = !isPmOnlyField && Boolean(fieldPhaseCycle?.peakA);
  const fieldToothPoleStrengths = React.useMemo(() => {
    if (!showToothPoles || !fieldToothPolesAvailable || !fieldCurrentsA || !motorGeometryPreview.winding_layout) return null;
    const slotCount = Number(motorGeometryPreview.metadata.slot_count || 6);
    const currents = slotCurrents(motorGeometryPreview.winding_layout, slotCount, fieldCurrentsA);
    return toothPoles(currents, 'inward');
  }, [fieldCurrentsA, fieldToothPolesAvailable, motorGeometryPreview, showToothPoles]);
  const fieldPhaseView = React.useMemo<FieldPhaseView | null>(() => (
    showPhases && fieldPhaseCycle
      ? {
        angleDeg: renderedFrameAngle,
        currentsA: fieldCurrentsA,
        pmOnly: isPmOnlyField,
        coilColors: showCoilColors,
        cycle: fieldPhaseCycle,
        drive: {
          ...fieldPhaseDrive,
          mode: fieldPhaseCycle.peakA > 0 && isSteppedCycle(fieldPhaseCycle) ? 'ideal_six_step_120' : 'sinusoidal',
          currentAmplitudeA: fieldPhaseCycle.peakA,
        },
        rpm: playbackRpm,
      }
      : null
  ), [fieldCurrentsA, fieldPhaseCycle, fieldPhaseDrive, isPmOnlyField, playbackRpm, renderedFrameAngle, showCoilColors, showPhases]);
  const describeFieldProbeCallback = React.useCallback(
    (probe: FieldProbe) => describeFieldProbe(probe, threeDMotorConfig, null),
    [threeDMotorConfig],
  );
  const handleFieldProbeChange = React.useCallback(
    (probe: FieldProbe | null, description: FieldProbeDescription | null) => {
      setFieldProbeReading(probe && description ? { probe, description } : null);
    },
    [],
  );
  const hasActiveContourLines = Boolean(
    activeFieldPlot?.contour_levels?.some((level) => level.segments_mm.length > 0),
  );
  const fieldPolePairs = Math.max(1, threeDMotorConfig.rotor.pole_count / 2);
  const fieldMechanicalAngleDeg = renderedFrameAngle / fieldPolePairs;
  const fieldScaleSource = fieldSource === 'stator' ? 'armature' : fieldSource === 'rotor' ? 'pm' : 'resultant';
  const machineSettings: Array<[string, string]> = [
    ['Machine', '2p/6s SPM'],
    ['Tooth shoe', `${LESSON_EIGHT_TOOTH_SHOE.heightMm.toFixed(1)} mm tall · ${LESSON_EIGHT_TOOTH_SHOE.overhangMm.toFixed(1)} mm overhang`],
    ['Airgap', designSettings.airgapMm.toFixed(1) + ' mm'],
    ['Magnet thick.', designSettings.magnetThicknessMm.toFixed(1) + ' mm'],
    ['Magnet arc', designSettings.magnetArcPct.toFixed(0) + '%'],
    ['Phase current', currentMagnitude.toFixed(1) + ' A'],
    ['Sweep', `0–360 elec deg, ${LESSON_TWO_SOLVE_POSITIONS} positions`],
  ];
  const canShowSolvedField = Boolean(
    activeFieldFrameData && hasRenderableGeometry(activeFieldFrameData),
  );
  const fieldSourceLabel = LESSON_NINE_FIELD_SOURCES.find((item) => item.id === fieldSource)?.label
    ?? 'Combined';

  const canvasPicture: CanvasPicture = showThreeD
    ? 'three-d'
    : lessonStage === 'design'
      ? 'diagram'
      : fieldSourceStatus === 'loading'
        ? 'source-loading'
        : fieldSourceStatus === 'error'
          ? 'source-error'
          : canShowSolvedField
            ? 'field'
            : solveStatus === 'complete' && fieldFrameStatus === 'loading'
              ? 'frame-loading'
              : solveStatus === 'complete' && fieldFrameStatus === 'error'
                ? 'frame-error'
                : solveStatus === 'error'
                  ? 'solve-error'
                  : meshData
                    ? 'mesh'
                    : 'waiting';

  const canvasLabel = canvasPicture === 'three-d'
    ? '2p/6s SPM · 3D machine'
    : canvasPicture === 'diagram'
      ? '2p/6s SPM · geometry'
      : canvasPicture === 'field'
        ? `2p/6s SPM · ${fieldSourceLabel} · ${renderedFrameAngle.toFixed(0)}° electrical`
        : solveStatus === 'complete'
          ? `2p/6s SPM · ${fieldSourceLabel}`
          : solveStatus === 'running'
            ? '2p/6s SPM · solving'
            : '2p/6s SPM · not solved yet';

  const renderCanvasPicture = () => {
    switch (canvasPicture) {
      case 'three-d':
        return (
          <PublicMotor3D
            config={threeDMotorConfig}
            geometry={motorGeometryPreview}
            resetSignal={threeResetSignal}
            rotorAngleDeg={motorViewRotorAngle}
            explodedAmount={threeExplodedAmount}
            plainWinding={!showCoilColors}
            showToothPoles={showToothPoles}
            showPhases={showPhases}
            overlays={viewOverlays}
            previewRpm={motorViewActiveRpm}
            controlsInDock
            dockSlot={dock3dSlot}
          />
        );
      case 'diagram':
        return (
          <>
            {showDimensionReadout && (
              <DimensionReadout
                annotations={dimensionAnnotations}
                activeDimension={activeDimension}
                onSelect={setActiveDimension}
                onHover={setHoveredDimension}
              />
            )}
            <MotorCanvas
              geometry={motorGeometryPreview}
              mesh={null}
              mode="geometry"
              layer={showPhases ? 'phases' : 'none'}
              overlays={viewOverlays}
              rotorAngleDeg={motorViewRotorAngle}
              windingType={threeDMotorConfig.winding.type}
              selectedComponent={selectedComponent}
              onComponentSelect={setSelectedComponent}
              config={threeDMotorConfig}
              activeDimension={showDimensionReadout ? activeDimension : null}
              editingDimension={editingDimension}
              hoveredDimension={showDimensionReadout ? hoveredDimension : null}
              onDimensionSelect={showDimensionReadout ? setActiveDimension : undefined}
              showToothPoles={showToothPoles}
              previewRpm={motorViewActiveRpm}
              rotorTurning={solveStatus === 'complete' ? playing : previewSpinning}
              plainWinding={!showCoilColors}
              navigationSlot={motorNavSlot}
            />
            <div className="public-winding-key public-canvas-legend" aria-label="Winding phase and current direction legend">
              <span><i className="phase-a" />A</span>
              <span><i className="phase-b" />B</span>
              <span><i className="phase-c" />C</span>
              <span className="direction-key">⊙ out · ⊗ in</span>
            </div>
          </>
        );
      case 'source-loading':
        return (
          <div className="learning-mesh-placeholder">
            <div className="learning-spinner" />
            <strong>Solving {fieldSourceLabel.toLowerCase()} field…</strong>
            <span>Running the source-separated FEA sweep once, then caching all {LESSON_TWO_SOLVE_POSITIONS} positions.</span>
          </div>
        );
      case 'source-error':
        return (
          <div className="learning-mesh-placeholder is-error">
            <strong>{fieldSourceLabel} field solve failed</strong>
            <span>{fieldSourceError ?? 'Select the field source again to retry.'}</span>
          </div>
        );
      case 'field':
        return activeFieldPlot ? (
          <div className="public-solved-field-canvas lesson-nine-solved-field-canvas">
            <FieldResultPlot
              plot={activeFieldPlot}
              highResolutionPlot={activeFieldPlot}
              probeEnabled
              showProbeVector
              showFloatingProbe={false}
              onProbeChange={handleFieldProbeChange}
              geometry={motorGeometryPreview}
              magnetRotationDeg={fieldMechanicalAngleDeg}
              showMagnets={showFieldMagnets}
              showStatistics={false}
              magnifier={fieldMagnifier}
              fitScale={FIELD_FIT_LIKE_MOTOR_CANVAS}
              rotorMarkDeg={fieldMechanicalAngleDeg}
              showAirgap={showFieldAirgap}
              airgapInnerRadiusMm={rotorAirgapBoundaryRadiusMm(threeDMotorConfig)}
              showMagnetPolarityLabels={showFieldMagnetLabels}
              magnetReference={fieldSource === 'stator'}
              toothPoleStrengths={fieldToothPoleStrengths}
              statorPolarityProfile={activeFieldPlot.airgap_brbt}
              statorInnerRadiusMm={threeDMotorConfig.stator.ID_mm / 2}
              poles={threeDMotorConfig.rotor.pole_count}
              showHeatmap={showFluxDensity}
              showMesh={showMeshOverlay}
              showFieldLines={showFieldLines}
              showFluxLines={showContourLines}
              fieldLineDensity={fieldArrowDensity}
              colorRangeMode={fieldColorRangeMode}
              fixedScale={fixedFluxScaleFor(fieldScaleSource)}
              onColorRangeModeChange={setFieldColorRangeMode}
              showControls={false}
              showHeading={false}
              title={fieldSourceLabel}
              describeProbe={describeFieldProbeCallback}
              pmLines={fieldSource === 'rotor'}
              navigationSlot={fieldZoomSlot}
              phases={fieldPhaseView}
            />
          </div>
        ) : null;
      case 'frame-loading':
        return (
          <div className="learning-mesh-placeholder">
            <div className="learning-spinner" />
            <strong>Loading solved field frame…</strong>
            <span>Fetching the field at the selected rotor angle.</span>
          </div>
        );
      case 'frame-error':
        return (
          <div className="learning-mesh-placeholder is-error">
            <strong>Field frame could not be loaded</strong>
            <span>Select another angle or field source to retry.</span>
          </div>
        );
      case 'solve-error':
        return (
          <div className="learning-mesh-placeholder is-error">
            <strong>Motor solve failed</strong>
            <span>{solveError ?? meshError ?? 'Try the mesh and solve again.'}</span>
          </div>
        );
      case 'mesh':
        return meshData ? (
          <MeshViewer
            meshData={meshData}
            embedded
            compactEmbedded
            minScale={0.2}
            shaftRadiusMm={LESSON_TWO_SHAFT_RADIUS_MM}
            concentratedWinding={LESSON_NINE_WINDING}
            showMeshEdges={showMeshOverlay}
            toolbarMode="zoom-only"
            zoomControlsSlot={zoomSlot}
          />
        ) : null;
      default:
        return (
          <div className="learning-mesh-placeholder">
            {solveStatus === 'running' ? <div className="learning-spinner" /> : null}
            <strong>{solveStatus === 'running' ? 'Generating mesh…' : 'Ready to solve'}</strong>
            <span>{solveStatus === 'running'
              ? 'Meshing the full motor before the balanced field sweep starts automatically.'
              : 'One solve builds the mesh, traces the field, and computes the torque waveform.'}</span>
          </div>
        );
    }
  };

  // The canvas controls, in the same dock as the motor workspace. In Design 2D
  // and 3D, the dock carries the same motor console (Overlay, Show, Spin, plus
  // Explode, Outside in, and Parts in 3D); in Solve 2D after solving, it shows
  // the same Field / Show / More controls as the main motor solve view, and
  // Spin plays the solved turn there too, beside the motor it moves.
  const renderViewDock = () => {
    const meshPreviewShown = canvasPicture === 'mesh';
    const fieldShown = canvasPicture === 'field';
    const design2dShown = canvasPicture === 'diagram';
    const motorConsoleShown = showThreeD || design2dShown;
    const solvedNow = solveStatus === 'complete';
    const fieldDockShown = !showThreeD && lessonStage === 'solve' && solvedNow;
    const spinActive = solvedNow ? playing : previewSpinning;
    const handleSpinToggle = () => {
      if (solvedNow) {
        if (playing) setPlaying(false);
        else if (inspectionAngle !== null) setPlaying(true);
        else playCycle();
      } else {
        setPreviewSpinning((value) => !value);
      }
    };
    const handleSpinStop = () => {
      if (solvedNow) {
        setPlaying(false);
        setInspectionAngle(0);
      } else {
        setPreviewSpinning(false);
        setPreviewAngleDeg(0);
      }
    };
    const overlayOptions = showThreeD
      ? MOTOR_OVERLAY_OPTIONS.filter(([overlay]) => overlay !== 'dimensions')
      : MOTOR_OVERLAY_OPTIONS;
    const fieldPhasesOn = showPhases && Boolean(fieldPhaseCycle);
    const fieldMoreLayersOn = [
      fieldPhasesOn && showCoilColors,
      fieldMagnifier,
      showFieldMagnets,
      showMeshOverlay,
      showFieldAirgap,
      showFieldMagnets && showFieldMagnetLabels,
      fieldToothPolesAvailable && showToothPoles,
    ].filter(Boolean).length;
    const fieldControlsDisabled = !fieldShown || fieldSourceStatus === 'loading';
    const playbackLocked = !playbackAngles.length || fieldSourceStatus === 'loading';

    return (
      <LessonDock
        tabs={[
          { id: '2d', label: '2D' },
          { id: '3d', label: '3D', title: 'The same machine drawn in 3D' },
        ]}
        tab={showThreeD ? '3d' : '2d'}
        onTab={(tab) => setShowThreeD(tab === '3d')}
        end={showThreeD
          ? (
            <button
              type="button"
              className="public-dock-reset-view"
              title="Reset the 3D camera"
              onClick={() => setThreeResetSignal((value) => value + 1)}
            >
              Reset view
            </button>
          )
          : design2dShown
            ? <span className="public-dock-nav-slot" ref={setMotorNavSlot} />
            : fieldDockShown
              ? <span className="public-field-zoom-slot" ref={setFieldZoomSlot} />
              : meshPreviewShown
                ? <span ref={setZoomSlot} />
                : !solvedNow ? 'Solve to see the field' : undefined}
      >
        {motorConsoleShown ? (
          <div className={`lesson-nine-motor-console${showThreeD ? ' is-3d' : ' is-2d'}`}>
            <span className="vc-group public-view-modes" role="group" aria-label="Display layers">
              <span className="public-dock-group-label" aria-hidden="true">Overlay</span>
              <span className="public-dock-segmented">
                {overlayOptions.map(([overlay, label, what]) => (
                  <button
                    key={overlay}
                    type="button"
                    aria-pressed={viewOverlays[overlay]}
                    title={`${viewOverlays[overlay] ? 'Hide' : 'Show'} the ${what}`}
                    onClick={() => toggleViewOverlay(overlay)}
                  >
                    {label}
                  </button>
                ))}
              </span>
            </span>

            <span className="vc-group public-view-toggles" role="group" aria-label="Display toggles">
              <span className="public-dock-group-label" aria-hidden="true">Show</span>
              <button
                type="button"
                className="public-dock-toggle"
                aria-pressed={showPhases}
                title={showPhases ? 'Stop shading the winding by phase current' : 'Shade the winding by phase current as the rotor turns'}
                onClick={() => {
                  if (!showPhases) setShowCoilColors(true);
                  setShowPhases((shown) => !shown);
                }}
              >
                Phases
              </button>
              <button
                type="button"
                className="public-dock-toggle"
                aria-pressed={showToothPoles}
                title={showToothPoles ? 'Hide the stator teeth\'s N / S poles' : 'Show each stator tooth\'s N / S pole as the rotor turns'}
                onClick={() => setShowToothPoles((shown) => !shown)}
              >
                Tooth poles
              </button>
              <button
                type="button"
                className="public-dock-toggle"
                aria-pressed={showCoilColors}
                title={showCoilColors ? 'Draw every coil in one plain color, to follow the N / S fields' : 'Color each coil by its phase'}
                onClick={() => setShowCoilColors((shown) => !shown)}
              >
                Coil colors
              </button>
            </span>

            <span className="vc-group public-preview-transport" role="group" aria-label="Rotor preview">
              <span className="public-dock-group-label" aria-hidden="true">Spin</span>
              <button
                type="button"
                className="public-field-transport-play"
                aria-label={spinActive ? 'Pause preview' : 'Play preview'}
                onClick={handleSpinToggle}
              >
                {spinActive ? 'Ⅱ' : '▶'}
              </button>
              <button
                type="button"
                className="public-field-transport-play"
                aria-label="Stop and reset preview"
                onClick={handleSpinStop}
              >
                ■
              </button>
              <RpmField
                value={motorViewActiveRpm}
                min={solvedNow ? PUBLIC_FIELD_PLAYBACK_MIN_RPM : 0.1}
                max={solvedNow ? PUBLIC_FIELD_PLAYBACK_MAX_RPM : 100}
                label="Speed"
                ariaLabel="Preview speed (RPM)"
                  title="Preview speed (not the solve operating point). Type 0.1 to 100 or use the arrows; Shift+arrow steps by 10."
                onChange={(rpm) => {
                  if (solvedNow) setPlaybackRpm(rpm);
                  else setPreviewRpm(rpm);
                }}
              />
            </span>

            {showThreeD && <span className="public-dock-3d-slot" ref={setDock3dSlot} />}

            {showThreeD && (
              <span className="vc-group public-explode-controls" role="group" aria-label="Exploded view">
                <span className="public-dock-group-label" aria-hidden="true">Explode</span>
                <button
                  type="button"
                  className="public-dock-toggle"
                  aria-pressed={threeExplodedAmount > 0.04}
                  title={threeExplodedAmount > 0.04 ? 'Assemble the motor' : 'Explode the motor into its parts'}
                  onClick={() => setThreeExplodedAmount((value) => (value > 0.04 ? 0 : 1))}
                >
                  Exploded
                </button>
                <input
                  type="range"
                  min="0"
                  max="100"
                  step="1"
                  value={Math.round(threeExplodedAmount * 100)}
                  aria-label="Exploded view amount"
                  title={`Exploded view: ${Math.round(threeExplodedAmount * 100)}%`}
                  onChange={(event) => setThreeExplodedAmount(Number(event.target.value) / 100)}
                />
                <output aria-live="polite">{Math.round(threeExplodedAmount * 100)}%</output>
              </span>
            )}
          </div>
        ) : fieldDockShown ? (
          <div className="public-field-dock lesson-nine-field-dock">
            <div className="public-field-dock-controls" role="toolbar" aria-label="Field display">
              <div className="public-field-control-cluster">
                <span>Field</span>
                <div className="public-field-source-controls" role="group" aria-label="Field composition">
                  <button
                    type="button"
                    aria-label="Resultant field, permanent magnets plus stator current"
                    title="Permanent magnets plus stator current"
                    aria-pressed={fieldSource === 'combined'}
                    disabled={fieldSourceStatus === 'loading'}
                    onClick={() => void selectFieldSource('combined')}
                  >
                    <strong>Resultant</strong>
                  </button>
                  <span className="public-field-source-pair" role="group" aria-label="Separate fields: PM or Stator">
                    <button
                      type="button"
                      className="is-pm"
                      aria-label="PM-only field, zero current"
                      title="Exact zero-current Magneto2D field"
                      aria-pressed={fieldSource === 'rotor'}
                      disabled={fieldSourceStatus === 'loading'}
                      onClick={() => void selectFieldSource('rotor')}
                    >
                      <strong>PM</strong>
                    </button>
                    <button
                      type="button"
                      className="is-stator"
                      aria-label="Stator-current-only field, permanent-magnet remanence disabled"
                      title="Exact zero-remanence Magneto2D field"
                      aria-pressed={fieldSource === 'stator'}
                      disabled={fieldSourceStatus === 'loading'}
                      onClick={() => void selectFieldSource('stator')}
                    >
                      <strong>Stator</strong>
                    </button>
                  </span>
                </div>
              </div>

              <div className="public-field-control-cluster public-field-overlay-cluster">
                <span>Show</span>
                <div className="public-field-layer-controls public-field-layer-controls-inline" role="group" aria-label="Field solution overlays">
                  <button
                    type="button"
                    aria-pressed={showFluxDensity}
                    disabled={fieldControlsDisabled}
                    title="Color by magnetic flux density, |B|"
                    aria-label="Flux density"
                    onClick={() => setShowFluxDensity((value) => !value)}
                  >
                    <i aria-hidden="true" />
                    <span className="public-field-text-long">Flux density</span>
                    <span className="public-field-text-short" aria-hidden="true">Flux</span>
                  </button>
                  <button
                    type="button"
                    aria-pressed={showFieldLines}
                    disabled={fieldControlsDisabled}
                    aria-label="Field arrows"
                    title="Small arrows along the magnetic field B"
                    onClick={() => setShowFieldLines((value) => !value)}
                  >
                    <i aria-hidden="true" />
                    <span className="public-field-text-long">Field arrows</span>
                    <span className="public-field-text-short" aria-hidden="true">Arrows</span>
                  </button>
                  {showFieldLines && (
                    <span
                      className="public-field-density-choice"
                      role="group"
                      aria-label="Field-arrow density"
                      title="Arrow density: how closely the field arrows are spaced"
                    >
                      {FIELD_ARROW_DENSITY_STOPS.map((stop) => (
                        <button
                          key={stop}
                          type="button"
                          aria-pressed={fieldArrowDensity === stop}
                          disabled={fieldControlsDisabled}
                          aria-label={`${stop === 'low' ? 'Low' : stop === 'medium' ? 'Medium' : 'High'} arrow density`}
                          onClick={() => setFieldArrowDensity(stop)}
                        >
                          <span className="public-field-density-long">{stop === 'low' ? 'Low' : stop === 'medium' ? 'Med' : 'High'}</span>
                          <span className="public-field-density-short" aria-hidden="true">{stop === 'low' ? 'L' : stop === 'medium' ? 'M' : 'H'}</span>
                        </button>
                      ))}
                    </span>
                  )}
                  <button
                    type="button"
                    aria-pressed={showContourLines}
                    disabled={fieldControlsDisabled || !hasActiveContourLines}
                    aria-label="Field lines"
                    title={hasActiveContourLines
                      ? 'Magnetic flux contour lines tracing closed flux paths'
                      : 'Contour lines are not available on this frame'}
                    onClick={() => setShowContourLines((value) => !value)}
                  >
                    <i aria-hidden="true" />
                    <span className="public-field-text-long">Field lines</span>
                    <span className="public-field-text-short" aria-hidden="true">Lines</span>
                  </button>
                  <button
                    type="button"
                    aria-pressed={fieldPhasesOn}
                    disabled={fieldControlsDisabled || !fieldPhaseCycle}
                    title={fieldPhaseCycle
                      ? 'Coils by phase, which way their current flows at this position, and the A / B / C currents the solver applied'
                      : 'Solve the motor to show the applied phase currents'}
                    aria-label="Phases"
                    onClick={() => setShowPhases((value) => !value)}
                  >
                    <i aria-hidden="true" />
                    <span className="public-field-text-long">Phases</span>
                    <span className="public-field-text-short" aria-hidden="true">Phases</span>
                  </button>
                </div>
                <details className="public-field-layer-menu" {...fieldLayerMenu}>
                  <summary>More{fieldMoreLayersOn > 0 && <em>{fieldMoreLayersOn} on</em>}</summary>
                  <div className="public-field-layer-controls" role="group" aria-label="More field layers">
                    <button
                      type="button"
                      aria-pressed={fieldMagnifier}
                      disabled={fieldControlsDisabled}
                      title="Show an enlarged view of the area under the pointer"
                      onClick={() => setFieldMagnifier((value) => !value)}
                    >
                      <i aria-hidden="true" />Magnifier
                    </button>
                    <button
                      type="button"
                      aria-pressed={showFieldMagnets}
                      disabled={fieldControlsDisabled}
                      onClick={() => setShowFieldMagnets((value) => !value)}
                    >
                      <i aria-hidden="true" />{fieldSource === 'stator' ? 'PM reference' : 'Magnets'}
                    </button>
                    <button
                      type="button"
                      aria-pressed={showMeshOverlay}
                      disabled={fieldControlsDisabled}
                      onClick={() => setShowMeshOverlay((value) => !value)}
                    >
                      <i aria-hidden="true" />Mesh
                    </button>
                    <button
                      type="button"
                      aria-pressed={showFieldAirgap}
                      disabled={fieldControlsDisabled}
                      onClick={() => setShowFieldAirgap((value) => !value)}
                    >
                      <i aria-hidden="true" />Airgap
                    </button>
                    <button
                      type="button"
                      aria-pressed={showFieldMagnets && showFieldMagnetLabels}
                      disabled={fieldControlsDisabled || !showFieldMagnets}
                      title="Label the displayed rotor magnets N or S"
                      onClick={() => setShowFieldMagnetLabels((value) => !value)}
                    >
                      <i aria-hidden="true" />Magnet labels
                    </button>
                    <button
                      type="button"
                      aria-pressed={fieldToothPolesAvailable && showToothPoles}
                      disabled={fieldControlsDisabled || !fieldToothPolesAvailable}
                      title={fieldToothPolesAvailable
                        ? 'Color each stator tooth red for north or blue for south at this position'
                        : isPmOnlyField
                          ? 'The PM-only field has zero stator current'
                          : 'Tooth poles need stator tooth geometry and recorded winding currents with nonzero excitation'}
                      onClick={() => setShowToothPoles((value) => !value)}
                    >
                      <i aria-hidden="true" />Tooth poles
                    </button>
                    <button
                      type="button"
                      aria-pressed={fieldPhasesOn && showCoilColors}
                      disabled={fieldControlsDisabled || !fieldPhasesOn}
                      title={!fieldPhasesOn
                        ? 'Turn on Phases to color the coils by phase'
                        : showCoilColors
                          ? 'Hide the phase colors on the coils; the current marks and the A / B / C traces stay'
                          : 'Outline each coil in its phase color'}
                      onClick={() => setShowCoilColors((value) => !value)}
                    >
                      <i aria-hidden="true" />Coil colors
                    </button>
                  </div>
                </details>
              </div>

              <div className="public-field-control-cluster lesson-nine-field-spin" role="group" aria-label="Solved turn playback">
                <span>Spin</span>
                <button
                  type="button"
                  className="public-field-transport-play"
                  aria-label={playing ? 'Pause the solved turn' : 'Play the solved turn'}
                  title={playing ? 'Pause' : 'Play the solved field through one turn of the rotor'}
                  aria-pressed={playing}
                  disabled={playbackLocked}
                  onClick={handleSpinToggle}
                >
                  {playing ? 'Ⅱ' : '▶'}
                </button>
                <button
                  type="button"
                  className="public-field-transport-play"
                  aria-label="Stop and go back to 0°"
                  title="Stop and go back to 0°"
                  disabled={playbackLocked}
                  onClick={handleSpinStop}
                >
                  ■
                </button>
                <RpmField
                  value={playbackRpm}
                  min={PUBLIC_FIELD_PLAYBACK_MIN_RPM}
                  max={PUBLIC_FIELD_PLAYBACK_MAX_RPM}
                  label="Speed"
                  ariaLabel="Playback speed (rpm)"
                  title="Visual playback speed, not the speed of the reading. Type 0.1 to 100 or use the arrows."
                  onChange={setPlaybackRpm}
                />
              </div>
            </div>
          </div>
        ) : (
          <LessonDockGroup label="Show">
            <LessonDockToggle
              pressed={showMeshOverlay}
              onChange={setShowMeshOverlay}
              disabled={!meshPreviewShown}
              title="The triangles the solver divides the motor into"
            >
              Mesh
            </LessonDockToggle>
          </LessonDockGroup>
        )}
      </LessonDock>
    );
  };

  const goalCard = (
    <LessonGoal
      step={currentStageOrder + 1}
      total={LESSON_TWO_STAGES.length}
      title={LESSON_NINE_GOAL_TITLES[lessonCheckOpen ? 'check' : lessonStage]}
      detail={lessonCheckOpen
        ? 'Explain why the torque keeps one direction and why it pulses.'
        : activeStageItem.summary}
    />
  );

  const windingCard = (
    <section className="lesson-nine-phase-card" aria-label="Full-pitch winding, one phase per slot">
      <div>
        <span>Winding topology</span>
        <strong>One phase per slot, full pitch</strong>
      </div>
      <ol>
        <li><b className="is-a">A+</b><em>slot 1</em><b className="is-a">A−</b><em>slot 4</em></li>
        <li><b className="is-b">B+</b><em>slot 3</em><b className="is-b">B−</b><em>slot 6</em></li>
        <li><b className="is-c">C+</b><em>slot 5</em><b className="is-c">C−</b><em>slot 2</em></li>
      </ol>
      <p>Each phase is a coil that goes down one slot and comes back up the slot opposite it, half a turn away. Its two sides always sit under opposite magnet poles, so their pushes add in full. Each slot holds one coil side; ⊙ and ⊗ show the current coming out of the screen or going into it. This is how coilEM’s Design view winds 2p/6s. Robot-joint motors use more poles, so each coil can wrap just one tooth, as in the 8p/12s example.</p>
    </section>
  );

  const toothShoeCard = (
    <details className="lesson-nine-terms-disclosure lesson-nine-shoe-card">
      <summary>Why stator teeth have shoes</summary>
      <div className="lesson-lab-card" aria-label="Why stator teeth have shoes">
        <p className="lesson-lab-note">
          Notice the flared ledges at the bore tip of every stator tooth in both the 2D FEA mesh and 3D machine:
        </p>
        <ul>
                <li><strong>Collect more airgap flux:</strong> widening the tooth face gives rotor flux a larger iron area to cross the airgap (lowering effective gap reluctance) without stealing slot area from the copper behind it.</li>
                <li><strong>Hold the coils in place:</strong> the overhanging tips narrow each slot mouth into a semi-closed opening that retains the windings and wedges against magnetic and vibration forces.</li>
                <li><strong>Smooth the airgap field:</strong> smaller slot openings soften abrupt reluctance dips between teeth, cutting high-order slot harmonics and rotor eddy losses while keeping room to insert wire.</li>
                <li><strong>Mind the trade-off:</strong> switch on <strong>Flux density (0–2 T)</strong> to watch the shoe tips: if shoes are too thin or too close together, their corners saturate early and flux leaks tip-to-tip across the slot mouth instead of linking the rotor.</li>
        </ul>
      </div>
    </details>
  );

  const solved = solveStatus === 'complete';
  const inspectPanel = (
    <LessonLabPanel
      side="inspect"
      kicker="Inspect"
      title={solved ? 'Solved results' : 'Nothing solved yet'}
      summary={solved
        ? 'The torque keeps one average direction across the turn and pulses six times.'
        : 'One solve builds the mesh, traces the field, and computes the torque waveform.'}
      label="Lesson evidence and solved results"
      // A finished solve brings the new charts to the top of the card.
      scrollTopKey={`${lessonStage}-${solved ? 'solved' : 'unsolved'}`}
    >
      {solveStatus === 'running' ? (
        <section className="lesson-lab-card magnetic-circuit-progress" aria-label="Solve progress">
          <h3>Mesh + balanced solve</h3>
          <p aria-live="polite">{solveProgressLabel(solveProgress, solveStatus)}</p>
          <div
            className="learning-solve-progress-track"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(solveProgressPercent(solveProgress, solveStatus))}
          >
            <span style={{ width: solveProgressPercent(solveProgress, solveStatus) + '%' }} />
          </div>
        </section>
      ) : null}

      {solved ? (
        <div className="lesson-nine-results-stack">
          <section
            className={`lesson-nine-probe-card${fieldProbeReading ? ` is-${fieldProbeReading.description.saturationTone}` : ' is-idle'}`}
            aria-label="Live cursor B-field probe"
          >
            <div className="lesson-nine-probe-head">
              <div>
                <span>Live cursor probe</span>
                {fieldProbeReading ? <em>{fieldProbeReading.description.regionLabel}</em> : null}
              </div>
              <small>
                {fieldProbeReading && fieldProbeReading.probe.xMm != null && fieldProbeReading.probe.yMm != null
                  ? `(${fieldProbeReading.probe.xMm.toFixed(1)}, ${fieldProbeReading.probe.yMm.toFixed(1)}) mm`
                  : (showThreeD || lessonStage !== 'solve' ? 'Switch to 2D Solve' : 'Hover 2D field')}
              </small>
            </div>
            {fieldProbeReading ? (() => {
              const { probe, description } = fieldProbeReading;
              const formattedB = probe.bMagT >= 0.01
                ? `${probe.bMagT.toFixed(3)} T`
                : `${(probe.bMagT * 1e3).toFixed(2)} mT`;
              const dirText = probe.bxT !== null && probe.byT !== null && probe.bMagT > 1e-6
                ? `${Math.round((Math.atan2(probe.byT, probe.bxT) * 180) / Math.PI)}°`
                : '—';
              const signedT = (v: number | null) => (v === null ? '—' : `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(2)}`);
              return (
                <>
                  <div className="lesson-nine-probe-metrics">
                    <div>
                      <span>Flux |B|</span>
                      <strong className="is-amber">{formattedB}</strong>
                    </div>
                    <div>
                      <span>Angle</span>
                      <strong>{dirText}</strong>
                    </div>
                    <div>
                      <span>Bx / By (T)</span>
                      <strong className="is-components">{signedT(probe.bxT)} / {signedT(probe.byT)}</strong>
                    </div>
                  </div>
                  <p className="lesson-nine-probe-note">
                    {description.materialLabel} · {description.saturationLabel}
                  </p>
                </>
              );
            })() : (
              <p className="lesson-nine-probe-hint">
                {showThreeD || lessonStage !== 'solve'
                  ? 'Switch to the solved 2D field and hover anywhere to inspect |B| and its direction.'
                  : 'Hover anywhere on the solved 2D field to probe local flux density |B| and direction.'}
              </p>
            )}
          </section>
          <TrendChart
            waveform={solveResult?.torque_waveform}
            selectedAngleDeg={selectedFrameAngle}
            preview={previewTorqueWaveform}
          />
          <ElectricalCycleChart
            selectedAngleDeg={selectedFrameAngle}
            currentMagnitude={currentMagnitude}
          />
          {lessonStage !== 'design' ? toothShoeCard : null}
        </div>
      ) : null}

      {lessonStage === 'design' ? (
        <>
          {windingCard}
          {toothShoeCard}
          <section className="lesson-lab-card" aria-label="About the picture">
            <h3>2p/6s SPM baseline</h3>
            <p className="lesson-lab-note"><strong>SPM</strong> stands for <em>Surface Permanent Magnet</em> (magnets glued on the outside of the rotor steel). With 2 poles (1 pole pair, p = 1), one mechanical turn equals one 360° electrical cycle (θₑ = p·θₘ). The gray sectors are steel teeth with flared bore shoes; A/B/C colors mark the copper coil sides tucked behind them.</p>
          </section>
        </>
      ) : null}

      <details className="lesson-nine-terms-disclosure">
        <summary>Reference · Terms ({LESSON_NINE_TERMS.length})</summary>
        <dl className="lesson-nine-terms-list">
          {LESSON_NINE_TERMS.map((item, index) => (
            <div key={index}>
              <dt>{item.term}</dt>
              <dd>{item.definition}</dd>
            </div>
          ))}
        </dl>
      </details>

      <details className="magnetic-circuit-details">
        <summary>Details · {lessonStage === 'design' ? 'machine settings' : 'winding and machine settings'}</summary>
        <div>
          {/* On the Design step the winding card is shown in full above. */}
          {lessonStage === 'design' ? null : windingCard}
          <dl className="learning-settings-list">
            {machineSettings.map(([label, value]) => (
              <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
            ))}
          </dl>
        </div>
      </details>
    </LessonLabPanel>
  );

  const onRestart = React.useContext(LessonRestartContext);

  if (lessonCheckOpen) {
    return (
      <LessonLab className="magnetic-circuit-lab">
        {inspectPanel}
        <LessonLabStage className="is-tall">
          <LessonLabViewport label={`Knowledge check · ${MAGNETIC_CIRCUIT_KNOWLEDGE_CHECK.length} questions`} className="is-scroll">
            <KnowledgeCheck questions={MAGNETIC_CIRCUIT_KNOWLEDGE_CHECK} onPassedChange={setKnowledgePassed} />
          </LessonLabViewport>
        </LessonLabStage>
        <LessonLabPanel
          goal={goalCard}
          side="do"
          kicker="Experiment · Check"
          title="Knowledge check"
          label="Knowledge check"
          footer={(
            <LessonNextStep restart={false}>
              {knowledgePassed ? (
                <a className="learning-primary-button" href="/tutorials/back-emf">Next: BEMF &amp; Voltage Headroom →</a>
              ) : (
                <button type="button" className="learning-primary-button" disabled>Complete check →</button>
              )}
              {openInWorkspace ? (
                <button
                  type="button"
                  className="learning-ghost-button"
                  onClick={() => openInWorkspace(threeDMotorConfig, 'Lesson 8 · 2p/6s Three-Phase Motor')}
                >
                  Open this motor in coilEM →
                </button>
              ) : null}
              <div className="lesson-lab-next-row">
                <LessonLink variant="back" onClick={() => setLessonCheckOpen(false)}>← Solve</LessonLink>
                <LessonLink onClick={onBackToCatalog}>All lessons</LessonLink>
                {onRestart ? <LessonLink onClick={onRestart}>Restart</LessonLink> : null}
              </div>
            </LessonNextStep>
          )}
        >
          <LessonAccordion
            resetKey="check"
            recommendedId="check"
            items={[
              {
                id: 'check',
                label: 'Connect geometry to torque waveform',
                status: knowledgePassed ? 'done' : 'active',
                summary: knowledgePassed ? 'Passed ✓' : `${MAGNETIC_CIRCUIT_KNOWLEDGE_CHECK.length} questions`,
                content: (
                  <p className="lesson-lab-note">Use the six winding sides, magnetic circuit, and solved rotor-angle sweep to answer all {MAGNETIC_CIRCUIT_KNOWLEDGE_CHECK.length} questions.</p>
                ),
              },
            ]}
          />
        </LessonLabPanel>
      </LessonLab>
    );
  }

  const sourceLocked = showThreeD || !solved || fieldSourceStatus === 'loading';
  const playerLocked = !playbackAngles.length || fieldSourceStatus === 'loading';

  return (
    <LessonLab className="magnetic-circuit-lab">
      {inspectPanel}
      <LessonLabStage>
        <LessonLabCanvas>
          <LessonLabViewport label={canvasLabel}>
            <div className={`magnetic-circuit-picture${showDimensionReadout && dimensionAnnotations.length > 0 ? ' has-dimension-readout' : ''}`}>
              {renderCanvasPicture()}
            </div>
          </LessonLabViewport>
          {renderViewDock()}
        </LessonLabCanvas>
      </LessonLabStage>
      <LessonLabPanel
        goal={goalCard}
        side="do"
        kicker={`Experiment · ${activeStageItem.title}`}
        title="2p/6s motor lab"
        label="Motor experiment"
        footer={(
          <LessonNextStep restart={false}>
            {lessonStage === 'solve' && solved ? (
              <>
                <button
                  type="button"
                  className="learning-primary-button"
                  disabled={fieldSourceStatus === 'loading'}
                  onClick={() => {
                    setPlaying(false);
                    setLessonCheckOpen(true);
                  }}
                >
                  Next: Check →
                </button>
                {openInWorkspace ? (
                  <button
                    type="button"
                    className="learning-ghost-button"
                    onClick={() => openInWorkspace(threeDMotorConfig, 'Lesson 8 · 2p/6s Three-Phase Motor')}
                  >
                    Open in coilEM workspace →
                  </button>
                ) : null}
              </>
            ) : (
              <button type="button" className="learning-primary-button" onClick={handlePrimaryAdvance}>
                {primaryActionLabel}
              </button>
            )}
            <div className="lesson-lab-next-row">
              {lessonStage === 'solve' ? (
                <LessonLink
                  variant="back"
                  onClick={() => {
                    if (solveStatus === 'running') handleCancelSolve();
                    setLessonStage('design');
                  }}
                >
                  ← Design
                </LessonLink>
              ) : null}
              <LessonLink onClick={onBackToCatalog}>{lessonStage === 'solve' ? 'All lessons' : '← All lessons'}</LessonLink>
              {onRestart ? <LessonLink onClick={onRestart}>Restart</LessonLink> : null}
            </div>
          </LessonNextStep>
        )}
      >
        {lessonStage === 'design' ? (
          <LessonAccordion
            resetKey="design"
            recommendedId="geometry"
            items={[
              {
                id: 'geometry',
                label: 'Motor geometry settings',
                status: 'active',
                summary: `g ${designSettings.airgapMm} mm · h ${designSettings.magnetThicknessMm} mm`,
                content: (
                  <section className="lesson-lab-card magnetic-circuit-controls" aria-label="Design settings">
                    {changedDesignKey ? (
                      <p className="lesson-lab-note">
                        One setting changed.{' '}
                        <button type="button" className="learning-ghost-button" onClick={resetDesignSettings}>Reset baseline</button>
                      </p>
                    ) : null}
                    {designFields.map((field) => {
                      const fieldDimension: DimensionId = field.key === 'airgapMm'
                        ? 'airgap'
                        : field.key === 'magnetThicknessMm'
                          ? 'magnet-thickness'
                          : 'magnet-width';
                      return (
                        <label
                          key={field.key}
                          className="learning-setting-field"
                          onFocus={() => setEditingDimension(fieldDimension)}
                          onBlur={() => setEditingDimension((current) => (current === fieldDimension ? null : current))}
                          onPointerEnter={() => setEditingDimension(fieldDimension)}
                          onPointerLeave={() => setEditingDimension((current) => (current === fieldDimension ? null : current))}
                        >
                          <span>{field.label}</span>
                          <div>
                            <input
                              type="number"
                              min={field.min}
                              max={field.max}
                              step={field.step}
                              value={designSettings[field.key]}
                              onChange={(event) => handleDesignSettingChange(field.key, event.currentTarget.valueAsNumber)}
                              disabled={meshStatus === 'meshing' || solveStatus === 'running' || Boolean(changedDesignKey && changedDesignKey !== field.key)}
                            />
                            <em>{field.unit}</em>
                          </div>
                          <input
                            className="learning-setting-range"
                            type="range"
                            aria-label={`${field.label} slider`}
                            min={field.min}
                            max={field.max}
                            step={field.step}
                            value={designSettings[field.key]}
                            onChange={(event) => handleDesignSettingChange(field.key, Number(event.currentTarget.value))}
                            disabled={meshStatus === 'meshing' || solveStatus === 'running' || Boolean(changedDesignKey && changedDesignKey !== field.key)}
                          />
                        </label>
                      );
                    })}
                  </section>
                ),
              },
              {
                id: 'topology',
                label: '2p/6s baseline & run plan',
                status: 'pending',
                summary: `2p / 6s · ${designSettings.magnetArcPct}% arc · ${currentMagnitude.toFixed(0)} A`,
                content: (
                  <p className="lesson-lab-note">
                    Surface-PM rotor (N42) inside a 6-slot, full-pitch 3-phase stator (M350-50A). Click <strong>Solve motor</strong> below to build the mesh and sweep rotor angles.
                  </p>
                ),
              },
            ]}
          />
        ) : (
          <>
            <LessonAccordion
              resetKey="solve"
              recommendedId={solved ? 'playback' : 'drive'}
              items={[
                {
                  id: 'drive',
                  label: 'Phase current & field source',
                  status: solved ? 'done' : 'active',
                  summary: `${currentMagnitude.toFixed(1)} A · ${fieldSourceLabel}`,
                  content: (
                    <section className="lesson-lab-card magnetic-circuit-controls" aria-label="Field controls">
                      <label className="learning-slider">
                        <span><strong>Phase current</strong><em>{currentMagnitude.toFixed(1)} A</em></span>
                        <input
                          type="range"
                          aria-label="Phase current"
                          min={phaseCurrentRange.min}
                          max={phaseCurrentRange.max}
                          step={phaseCurrentRange.step}
                          value={currentMagnitude}
                          onChange={(event) => handlePhaseCurrentChange(Number(event.target.value))}
                          disabled={solveStatus === 'running'}
                        />
                      </label>
                      <div className="magnetic-circuit-control">
                        <span>Field source</span>
                        <LessonSegmented
                          stretch
                          label="Magnetic field source"
                          value={fieldSource}
                          onChange={(source) => { void selectFieldSource(source); }}
                          options={LESSON_NINE_FIELD_SOURCES.map((source) => ({
                            ...source,
                            disabled: sourceLocked,
                            title: showThreeD
                              ? 'Switch to the 2D view to change this'
                              : solved ? undefined : 'Solve the motor first',
                          }))}
                        />
                      </div>
                      {solveStale ? (
                        <p className="lesson-lab-note tutorial-stale-note">Inputs changed. Re-solve to refresh the field.</p>
                      ) : null}
                    </section>
                  ),
                },
                {
                  id: 'playback',
                  label: 'Electrical angle',
                  status: solved ? 'active' : 'locked',
                  summary: solved ? `${selectedFrameAngle.toFixed(1)}°${playing ? ' · playing' : ''}` : 'Solve first',
                  content: (
                    <section className="lesson-lab-card magnetic-circuit-controls" aria-label="Electrical angle">
                      <label className="learning-slider">
                        <span><strong>Electrical angle</strong><em>{selectedFrameAngle.toFixed(1)}°</em></span>
                        <input
                          type="range"
                          min={0}
                          max={playbackAngles.length}
                          step={1}
                          value={playbackFrameIndex}
                          onChange={(event) => selectPlaybackFrame(Number(event.currentTarget.value))}
                          aria-label="Solved motor electrical angle frame"
                          disabled={playerLocked}
                        />
                      </label>
                      <p className="lesson-lab-note">To watch the rotor turn, press ▶ in Spin, under the motor.</p>
                    </section>
                  ),
                },
              ]}
            />
            {solveError ? <p className="lesson-lab-error">{solveError}</p> : null}
          </>
        )}
      </LessonLabPanel>
    </LessonLab>
  );
};
