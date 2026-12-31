import { slotControls } from './slotShapes';
import { validSlotCount, slotPitchText } from './designHealth';
import { VersionLabel } from './VersionLabel';
import { solveViewMemory } from './solveViewMemory';
import { useWorkflowStepsCentre } from './useWorkflowStepsCentre';
import { useTurningRotorAngle } from './useTurningRotorAngle';
import { useLayerMenu } from './useLayerMenu';
import { useRunningSolveField } from './useRunningSolveField';
import { designViewMemory } from './designViewMemory';
import { NewDesignEntryContext, GuidedDesignProgressContext, DesignSectionContext, useNewDesignEntry, useEntryField, entryKey, hasEntry, entrySectionComplete, enteredDesignParts, type NewDesignEntrySnapshot } from './newDesignEntry';
import { DESIGN_PARTS, buildIssues, designPartsOrder, designSectionOrder, designPartsComplete, magnetSeatGuide, maximumShoeOverhangMm, progressiveGeometry, shoeOverhangLimitNotice, signedBuildAirgap, withEnteredRotor, type BuiltParts, type DesignIssue } from './progressiveDesign';
import { MOST_MAGNET_PIECES, gradeResistivityUohmM } from './magnetLossInputs';
import { windingBuildChecks } from './windingBuild';
import { AWG_SIZES, awgFor, awgNote, awgStoredDiameterMm } from './wireGauge';
import { CustomSteelImport } from './CustomSteelImport';
import { projectMaterialCatalog, steelDisplayName, type CustomSteel, type SteelTarget } from './customSteel';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  Fragment,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  type Ref,
} from 'react';
import type { PublicApiError } from './api';
import { DESIGN_FILE_ACCEPT, DESIGN_FILE_EXTENSION } from './designFile';
import { BENCHMARKS_URL } from './publishedBenchmarks';
import { publishedReference } from './publishedReferences';
import { RotorArrangement } from './RotorArrangement';
import { RotorArrangementPreview } from './RotorArrangementPreview';
import { useMotorHoverPreview } from './useMotorHoverPreview';
import { outerRotorRing } from './sectorFraming';

import {
  MotorCanvas,
  type PublicCanvasLayer,
  type PublicCanvasOverlays,
  NO_CANVAS_OVERLAYS,
  type PublicMeshDisplayMode,
  type PublicMeshElementSelection,
} from './MotorCanvas';
import { WindingLayoutView } from './WindingLayoutView';
import { coilsPerPhase, wholeSlotConcentratedNote, windingLayerOptions, windingLayerWording } from './toothCoils';
import { CONNECTION_HINT, DELTA_WINDING_CURRENT_HINT, lineCurrentPerWinding, runConnection, windingConnection } from './windingConnection';
import { DimensionReadout } from './DimensionReadout';
import {
  advancedGeometrySummary,
  buildDimensionAnnotations,
  designFieldDimension,
  deriveStatorSectionWidths,
  shownWidthMm,
  type DimensionId,
} from './dimensionAnnotations';
import { FieldResultPlot } from './FieldResultPlot';
import { statorSteelSaturationTicks } from './fluxColorScale';
import {
  MaterialAssignmentStrip,
  MaterialBehaviorView,
  materialTargetKind,
  type PublicMaterialSubview,
  type PublicMaterialTarget,
} from './MaterialWorkspace';
import { PublicMotor3D } from './PublicMotor3D';
import { SolvedFieldViewer } from './SolvedFieldViewer';
import { WaveformChart, type WaveformSeries } from './WaveformChart';
import { WaveformReadoutMarker, useWaveformReadout } from './WaveformReadout';
import { createFieldPositionLink, type FieldPositionLink } from './fieldPositionLink';
import {
  formatWaveformReadoutAngle,
  formatWaveformReadoutValue,
  nearestWaveformReadoutIndex,
  waveformReadoutAngles,
  waveformReadoutValues,
  type WaveformReadoutSeries,
} from './chartReadout';
import { BldcTorqueCurrentChart } from './BldcTorqueCurrentChart';
import { PublicRunComparison } from './PublicRunComparison';
import { PublicRunHistory } from './PublicRunHistory';
import { designDcBusV } from './torqueSpeedAnalysis';
import { MESH_DENSITY_LABELS, meshDensityLabel, mesherLabel } from './meshLabels';
import { MotorConstants } from './MotorConstants';
import { CompactTorqueSpeedChart, PerformancePanel } from './PerformancePanel';
import { ResultDiagnostics } from './SolverConvergenceCard';
import { ThermalResultsTab } from './ThermalResultsTab';
import { LossMapPanel, hasLossMap } from './LossesCard';
import { ThermalRatingControls, ThermalRunControls, ThermalRunMonitor, useThermalRecord, useThermalRun } from './ThermalRun';
import { TemperatureUnitPicker, ThermalAdvancedFields, ThermalConstructionFields, ThermalCoolingFields, ThermalInsulationFields, ThermalRotorFields, useThermalSetup } from './ThermalSetup';
import { useTemperatureUnit } from './useTemperatureUnit';
import { rotorLayoutOf, thermalProblemSection, thermalSectionSummary, type ThermalSetupSection } from './thermal';
import { currentThermalJob, subscribeThermalJob } from './thermalJob';
import { GRADE_TEMPERATURE, isDeratedRun, magnetTemperatureView } from './magnetTemperature';
import { hasMotorConstants, motorConstantsView } from './machineConstants';
import { dqAgreement } from './dqView';
import { rotorHistoryPositions, type TorqueSpeedAnalysisSettings, type WireSpec } from './performance';
import { readWindingResistance, windingReadout } from './windingResistance';
import { StatusBadge } from './OutputStatusBadge';
import { MAGNET_TEMPERATURE_STATUS_REASON, STATUS_LABEL } from './outputStatus';
import { ResultSummary } from './ResultSummary';
import { AnalysisOptions } from './AnalysisSelector';
import { analysisSummary, analysisPositions, selectedAnalyses, hasTorqueResult, hasBackEmfResult, defaultResultPlot, type AnalysisKey } from './analysisOptions';
import { sectorCoggingNote, smallCoggingNote } from './coggingView';
import { examplesByLayout, publicExampleOptions, type PublicExampleId } from './exampleDesigns';
import {
  magneticAirgapMm,
  PUBLIC_AIRGAP_LAUNCH_MIN_MM,
  PUBLIC_AIRGAP_PRACTICAL_MAX_MM,
  OUTER_ROTOR_AIRGAP_PRACTICAL_MAX_MM,
  publicAirgapHealth,
} from './motorAirgap';
import { publicFlatIpmBurialHealth } from './flatIpmBurialHealth';
import type {
  GeometryPreview,
  MaterialCatalog,
  MeshPreview,
  MotorConfig,
  PublicArmatureFieldComposition,
  PublicElmerCapability,
  PublicExperimentalRotorCapability,
  PublicMotorComponentKind,
  PublicMotorComponentSelection,
  PublicQualification,
  PublicSavedRun,
  PublicSolverId,
  RotorLayout,
  SolveResult,
  SolveValidation,
} from './model';
import { HOLEM50_FIELDS } from './model';
import type { PublicRunExportKind, RunThermalRecords } from './api';
import type { PublicSolveProgress } from './api';
import { LessonProgressStepper } from '../components/tutorials/LessonProgressStepper';
import { designErrorSection, designErrorText, designErrorTitle, enteredGeometryError, humanizeGeometryMessage } from './designErrors';
import { lossSumLabel, lossTable } from './lossTable';
import { airDragPercent, unavailableEfficiencyMessage } from './lossesView';
import { hasPoleCoverageEstimate, magnetPoleCoveragePct } from './magnetCoverage';
import { RpmField } from './RpmField';
import { formatVolts, lineBackEmfWaveforms, solvedPhaseCurrent, statorLoading, torqueRippleView, waveformMeasure, type WaveformMeasure } from './resultMetrics';
import type { LearningLessonHeaderProgress } from '../components/tutorials/lessonStage';
import {
  publicMeshQualityBand,
  summarizePublicMeshQuality,
  type PublicMeshQualitySummary,
} from './meshQuality';
import {
  PUBLIC_CUSTOM_SWEEP_DEFAULT_STEP_DEG,
  PUBLIC_CUSTOM_SWEEP_MAX_STEP_DEG,
  PUBLIC_CUSTOM_SWEEP_MIN_STEP_DEG,
  ensureLossesFullCycle,
  type PublicSolvePlanChoice,
  selectedSolvePlan,
} from './solvePlan';
import {
  isPublicSolveFinalizing,
  projectedPublicSolveElapsedSeconds,
  nextPublicSolveRotorTurn,
  publicSolveMeshFraction,
  type PublicSolveRotorTurn,
} from './solveProgress';
import { liveSamplesAreNeighbors, type LiveSolveCurves } from './liveSolveCurves';
import { formatTorqueNm } from './numberFormat';

export type PublicWorkflowStep = 'design' | 'solve' | 'report';
export type PublicBusyAction = 'geometry' | 'mesh' | 'solve' | 'field' | null;
export type PublicConnectionStatus = 'checking' | 'online' | 'offline';
export type PublicEditableSection = 'stator' | 'rotor' | 'winding' | 'materials' | 'solve_params';
export type PublicParameterSection = 'stator' | 'rotor' | 'advanced' | 'winding' | 'materials';
const SECTION_TITLES: Record<PublicParameterSection, string> = {
  stator: 'Stator Geometry', advanced: 'Tooth & Slot Geometry', rotor: 'Rotor & Magnets', winding: 'Winding', materials: 'Materials',
};

export interface PublicDesignEditFeedback {
  id: number;
  message: string;
  consequence: string | null;
  affectedKind: PublicMotorComponentKind | null;
  previousEntry?: NewDesignEntrySnapshot;
}

interface CoilEmWorkspaceProps {
  config: MotorConfig;
  materials: MaterialCatalog;
  geometry: GeometryPreview | null;
  mesh: MeshPreview | null;
  validation: SolveValidation | null;
  validationChecking: boolean;
  validationError: string | null;
  result: SolveResult | null;
  armatureField: PublicArmatureFieldComposition | null;
  armatureFieldError: string | null;
  progress: PublicSolveProgress | null;
  liveCurves: LiveSolveCurves;
  activeStep: PublicWorkflowStep;
  guidedActive?: boolean;
  guidedDesignSection?: PublicParameterSection | null;
  guidedSolveSection?: SolveSetupSection | null;
  guidedSetup?: ReactNode;
  runSetupControl?: ReactNode;
  busy: PublicBusyAction;
  connectionStatus: PublicConnectionStatus;
  appVersion?: string | null;
  selectedSolver: PublicSolverId;
  elmerCapability: PublicElmerCapability;
  experimentalRotors?: PublicExperimentalRotorCapability;
  geometryStale: boolean;
  geometryBlocksSolve: boolean;
  error: string | null;
  errorDetails?: PublicApiError | null;
  notice: string | null;
  progressPercent: number;
  meshElements: number;
  meshQuality: number;
  designName?: string | null;
  blankDesign?: boolean;
  newDesignParts?: BuiltParts | null;
  designInputInvalid?: boolean;
  designInputIssue?: DesignIssue | null;
  onDesignInputIssueChange?: (field: string, issue: DesignIssue | null) => void;
  onAcceptDesignSection?: (section: PublicParameterSection) => void;
  editFeedback?: PublicDesignEditFeedback | null;
  onNewDesign?: () => void;
  onOpenDesignFile?: (file: File) => void;
  onSaveDesign?: () => void;
  onResetDesign?: () => void;
  onLoadExample?: (exampleId: PublicExampleId) => void;
  onOpenHalbach?: () => void;
  onHome: () => void;
  onStepChange: (step: PublicWorkflowStep) => void;
  onTopologyChange: (topology: MotorConfig['topology'], entrySnapshot?: NewDesignEntrySnapshot) => void;
  onRotorLayoutChange: (layout: RotorLayout) => void;
  onSectionChange: (
    section: PublicEditableSection,
    field: string,
    value: unknown,
    visitedSection?: PublicParameterSection,
    entrySnapshot?: NewDesignEntrySnapshot,
  ) => void;
  onDesignSectionVisit: (section: PublicParameterSection) => void;
  onConvertProjectSteelToM350: () => void;
  onImportSteel: (material: CustomSteel, target: SteelTarget) => void;
  onMeshSettingChange: (
    field: 'mesher' | 'mesh_density' | 'corner_refinement' | 'mesh_build' | 'symmetry',
    value: MotorConfig['solve_params']['mesher'] | MotorConfig['solve_params']['mesh_density'] | MotorConfig['solve_params']['mesh_build'] | MotorConfig['solve_params']['symmetry'] | boolean,
  ) => void;
  onSolvePlanChange: (solvePlan: PublicSolvePlanChoice) => void;
  onCustomSweepChange: (stepDeg: number) => void;
  onSolveSettingChange: (
    field: 'current_amplitude_A' | 'rated_speed_rpm' | 'nonlinear_solver' | 'current_amplitude_convention' | 'current_angle_deg' | 'excitation_mode' | 'commutation_advance_deg' | 'mechanical_loss_W' | 'mechanical_reference_speed_rpm' | 'mechanical_air_drag_share' | 'motor_input_dc_bus_V' | 'magnet_temperature_C' | 'max_nonlinear_iterations',
    value: MotorConfig['solve_params']['nonlinear_solver'] | MotorConfig['solve_params']['current_amplitude_convention'] | MotorConfig['solve_params']['excitation_mode'] | number,
  ) => void;
  /** Changes which analyses are included in the next run. */
  onAnalysisChange: (key: AnalysisKey, enabled: boolean) => void;
  onTorqueSpeedChange: (settings: TorqueSpeedAnalysisSettings) => void;
  onSolverChange: (solver: PublicSolverId) => void;
  onReset: () => void;
  onRefreshGeometry: () => void;
  onGenerateMesh: () => void;
  onStartSolve: () => void;
  onCancelSolve: () => void;
  /** Cancel was pressed and the backend has not released the solve yet. */
  cancellingSolve?: boolean;
  onRequestArmatureField: () => void;
  onCancelArmatureField: () => void;
  onOpenRunFolder: (savedRun: PublicSavedRun) => Promise<void>;
  onDownloadRunExport: (
    savedRun: PublicSavedRun,
    exportKind: PublicRunExportKind,
    thermal?: RunThermalRecords,
  ) => Promise<void>;
  onOpenRunProject: (savedRun: PublicSavedRun) => void;
  onRerun: (savedRun: PublicSavedRun) => void;
  /** Opens a saved run's stored result, field playback included, from Previous runs. */
  onOpenRunResults: (savedRun: PublicSavedRun) => Promise<string | null>;
  onUndoDesignEdit?: () => void;
  onDismissDesignEdit?: () => void;
}

function formatNumber(value: number | null | undefined, digits = 2): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—';
}

const RUN_PLAN_WAVEFORM_WIDTH = 264;
const RUN_PLAN_WAVEFORM_HEIGHT = 74;
const RUN_PLAN_WAVEFORM_CENTER_Y = RUN_PLAN_WAVEFORM_HEIGHT / 2;
const RUN_PLAN_WAVEFORM_AMPLITUDE = 22;
const RUN_PLAN_SIX_STEP_TABLE = [
  [1, -1, 0],
  [0, -1, 1],
  [-1, 0, 1],
  [-1, 1, 0],
  [0, 1, -1],
  [1, 0, -1],
] as const;

function runPlanSinePath(phaseOffsetRad: number): string {
  return Array.from({ length: 49 }, (_, index) => {
    const ratio = index / 48;
    const x = ratio * RUN_PLAN_WAVEFORM_WIDTH;
    const y = RUN_PLAN_WAVEFORM_CENTER_Y
      - Math.sin(ratio * Math.PI * 2 + phaseOffsetRad) * RUN_PLAN_WAVEFORM_AMPLITUDE;
    return `${index === 0 ? 'M' : 'L'} ${x.toFixed(2)} ${y.toFixed(2)}`;
  }).join(' ');
}

function runPlanSixStepPath(phaseIndex: 0 | 1 | 2): string {
  const sectorWidth = RUN_PLAN_WAVEFORM_WIDTH / RUN_PLAN_SIX_STEP_TABLE.length;
  const yFor = (value: number) => RUN_PLAN_WAVEFORM_CENTER_Y
    - value * RUN_PLAN_WAVEFORM_AMPLITUDE;
  let path = `M 0 ${yFor(RUN_PLAN_SIX_STEP_TABLE[0][phaseIndex])}`;
  RUN_PLAN_SIX_STEP_TABLE.forEach((sector, index) => {
    const nextX = (index + 1) * sectorWidth;
    path += ` L ${nextX} ${yFor(sector[phaseIndex])}`;
    if (index < RUN_PLAN_SIX_STEP_TABLE.length - 1) {
      path += ` L ${nextX} ${yFor(RUN_PLAN_SIX_STEP_TABLE[index + 1][phaseIndex])}`;
    }
  });
  return path;
}

function ExcitationRunPlanPreview({ config, currentEnabled, mapEnabled }: { config: MotorConfig; currentEnabled: boolean; mapEnabled: boolean }) {
  if (!currentEnabled) {
    return (
      <section className="public-excitation-preview" aria-label={mapEnabled ? 'Excitation: map current sweep' : 'Excitation: no current'}>
        <div className="public-excitation-preview-heading">
          <div><span>Excitation</span><strong>{mapEnabled ? 'Map current sweep' : 'No current'}</strong></div>
          {!mapEnabled && <small>0 A</small>}
        </div>
        <p>{mapEnabled ? 'Torque–speed uses its own sinusoidal current and angle grid.' : 'Back EMF and cogging use independent no-current sweeps.'}</p>
      </section>
    );
  }
  const sixStep = config.solve_params.excitation_mode === 'ideal_six_step_120';
  const currentConvention = sixStep
    ? 'plateau'
    : config.solve_params.current_amplitude_convention === 'rms'
      ? 'RMS'
      : 'peak';
  const operatingIdentity = sixStep
    ? `${formatNumber(config.solve_params.current_amplitude_A, 1)} A ${currentConvention} · ${formatNumber(config.solve_params.commutation_advance_deg, 1)}° advance`
    : `${formatNumber(config.solve_params.current_amplitude_A, 1)} A ${currentConvention} · ${formatNumber(config.solve_params.current_angle_deg, 1)}° current angle`;
  // The y-axis reads the peak: the six-step plateau, or the sinusoid's crest
  // (√2 × the rms input under the rms convention) (#110).
  const peakCurrentA = !sixStep && config.solve_params.current_amplitude_convention === 'rms'
    ? config.solve_params.current_amplitude_A * Math.SQRT2
    : config.solve_params.current_amplitude_A;
  const peakLabel = `${formatNumber(peakCurrentA, 1)} A`;
  const peakY = RUN_PLAN_WAVEFORM_CENTER_Y - RUN_PLAN_WAVEFORM_AMPLITUDE;
  const troughY = RUN_PLAN_WAVEFORM_CENTER_Y + RUN_PLAN_WAVEFORM_AMPLITUDE;
  const yPercent = (y: number) => `${(100 * y) / RUN_PLAN_WAVEFORM_HEIGHT}%`;
  const accessibleDescription = sixStep
    ? `Ideal six-step BLDC phase currents. Two phases conduct at positive and negative plateau current of ${peakLabel} while one phase floats in each of six sectors.`
    : `Balanced sinusoidal phase currents with a ${peakLabel} peak. Phase A, B, and C are shifted by 120 electrical degrees.`;
  const paths = sixStep
    ? [runPlanSixStepPath(0), runPlanSixStepPath(1), runPlanSixStepPath(2)]
    : [
      runPlanSinePath(0),
      runPlanSinePath(-2 * Math.PI / 3),
      runPlanSinePath(2 * Math.PI / 3),
    ];

  return (
    <section className={`public-excitation-preview ${sixStep ? 'six-step' : 'sinusoidal'}`} aria-label={`Excitation: ${accessibleDescription}`}>
      <div className="public-excitation-preview-heading">
        <div>
          <span>Excitation</span>
          <strong>{sixStep ? 'Six-step BLDC' : 'Sinusoidal current'}</strong>
        </div>
        <small>{sixStep ? '120° conduction' : 'Three-phase'}</small>
      </div>
      <div className="public-excitation-preview-chart">
        <div className="public-excitation-preview-axis" aria-hidden="true">
          <span style={{ top: yPercent(peakY) }}>{peakLabel}</span>
          <span style={{ top: yPercent(RUN_PLAN_WAVEFORM_CENTER_Y) }}>0</span>
          <span style={{ top: yPercent(troughY) }}>−{peakLabel}</span>
        </div>
        <svg
          className="public-excitation-preview-plot"
          viewBox={`0 0 ${RUN_PLAN_WAVEFORM_WIDTH} ${RUN_PLAN_WAVEFORM_HEIGHT}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={accessibleDescription}
        >
          <title>{accessibleDescription}</title>
          <line className="peak" x1="0" y1={peakY} x2={RUN_PLAN_WAVEFORM_WIDTH} y2={peakY} />
          <line className="peak" x1="0" y1={troughY} x2={RUN_PLAN_WAVEFORM_WIDTH} y2={troughY} />
          <line className="axis" x1="0" y1={RUN_PLAN_WAVEFORM_CENTER_Y} x2={RUN_PLAN_WAVEFORM_WIDTH} y2={RUN_PLAN_WAVEFORM_CENTER_Y} />
          {sixStep && Array.from({ length: 7 }, (_, index) => (
            <line
              className="sector"
              x1={index * RUN_PLAN_WAVEFORM_WIDTH / 6}
              y1="6"
              x2={index * RUN_PLAN_WAVEFORM_WIDTH / 6}
              y2={RUN_PLAN_WAVEFORM_HEIGHT - 6}
              key={index}
            />
          ))}
          {paths.map((path, index) => (
            <path className={`phase phase-${String.fromCharCode(97 + index)}`} d={path} key={index} />
          ))}
        </svg>
      </div>
      <div className="public-excitation-preview-footer">
        <span className="public-excitation-preview-legend" aria-label="Phase colors">
          <i className="phase-a" />A <i className="phase-b" />B <i className="phase-c" />C
        </span>
        <strong>{operatingIdentity}</strong>
      </div>
      {sixStep && <small className="public-excitation-preview-state">Two phases on · one phase floating · wye</small>}
    </section>
  );
}

function resultUsesSixStep(result: SolveResult, config?: MotorConfig): boolean {
  return result.solve_metadata.excitation_mode === 'ideal_six_step_120'
    || config?.solve_params.excitation_mode === 'ideal_six_step_120';
}

const BACK_EMF_MEASURES: ReadonlyArray<{ measure: WaveformMeasure; label: string; title: string }> = [
  { measure: 'rms', label: 'RMS', title: "Each trace's fundamental, rms: the Back EMF headline's convention" },
  { measure: 'peak', label: 'Peak', title: "Each trace's largest magnitude, harmonics included: what papers and datasheets often quote. Peak-to-peak is twice it." },
];

function IdealSixStepCommand() {
  const states = [
    ['S1', 'A+', 'B−', 'C open'],
    ['S2', 'C+', 'B−', 'A open'],
    ['S3', 'C+', 'A−', 'B open'],
    ['S4', 'B+', 'A−', 'C open'],
    ['S5', 'B+', 'C−', 'A open'],
    ['S6', 'A+', 'C−', 'B open'],
  ];
  return <section className="public-six-step-command" aria-label="Ideal six-step command states"><div><span>Drive interpretation</span><strong>Ideal six-step command</strong><p>Each 60° sector commands one positive phase, one negative phase, and one open phase. This is an ideal current boundary condition, not an ESC switching simulation.</p></div><ol>{states.map(([sector, positive, negative, open]) => <li key={sector}><strong>{sector}</strong><span>{positive}</span><span>{negative}</span><span>{open}</span></li>)}</ol></section>;
}

function needsRunStorageRecovery(message: string | null): boolean {
  if (!message) return false;
  return /saved-run workspace is full|solve workspace size limit|not have enough free disk space/i.test(message);
}

function StatusGlyph({ tone = 'good' }: { tone?: 'good' | 'info' | 'warning' | 'error' }) {
  return (
    <span className={`public-status-glyph ${tone}`} aria-hidden="true">
      {tone === 'good' ? '✓' : tone === 'info' ? 'i' : '!'}
    </span>
  );
}

type StatusTagTone = 'good' | 'info' | 'warning' | 'running';

/** A short status pill whose details open on hover or keyboard focus, so run
 * status and qualification don't take a full-width card each (#110). */
function StatusTag({
  tone,
  label,
  heading,
  children,
  placement = 'below',
  align = 'start',
  role,
  ariaLabel,
  ariaBusy,
}: {
  tone: StatusTagTone;
  label: string;
  heading?: string;
  children?: ReactNode;
  placement?: 'above' | 'below';
  align?: 'start' | 'end';
  role?: 'status' | 'note';
  ariaLabel?: string;
  ariaBusy?: boolean;
}) {
  const detailsId = useId();
  return (
    <span
      className={`public-status-tag is-${tone} opens-${placement} align-${align}`}
      role={role}
      aria-label={ariaLabel}
      aria-busy={ariaBusy}
    >
      <button type="button" className="public-status-tag-pill" aria-describedby={detailsId}>
        <i aria-hidden="true" />{label}
      </button>
      <span className="public-status-tag-details" id={detailsId}>
        {heading && <strong>{heading}</strong>}
        {children}
      </span>
    </span>
  );
}

function WorkflowStepper({
  activeStep,
  solveAvailable,
  resultReady,
  solveRunning,
  workflowDisabled = false,
  onStepChange,
}: {
  activeStep: PublicWorkflowStep;
  solveAvailable: boolean;
  resultReady: boolean;
  solveRunning: boolean;
  workflowDisabled?: boolean;
  onStepChange: (step: PublicWorkflowStep) => void;
}) {
  const steps: Array<{ id: PublicWorkflowStep; label: string; available: boolean }> = [
    { id: 'design', label: 'Design', available: true },
    { id: 'solve', label: 'Solve', available: solveAvailable },
    { id: 'report', label: 'Results', available: resultReady },
  ];
  const activeIndex = steps.findIndex((step) => step.id === activeStep);

  return (
    <nav className="workflow-stepper workflow-stepper-inline" aria-label="Motor workflow">
      {steps.map((step, index) => {
        const active = !workflowDisabled && step.id === activeStep;
        const done = !workflowDisabled && index < activeIndex;
        const disabled = workflowDisabled || (!step.available && !active);
        return (
          <span className="public-step-wrap" key={step.id}>
            <button
              type="button"
              className={`stepper-step${active ? ' active' : ''}${done ? ' done' : ''}${disabled ? ' disabled' : ''}`}
              disabled={disabled}
              aria-current={active ? 'step' : undefined}
              onClick={() => onStepChange(step.id)}
            >
              <span className="stepper-step-num">{done ? '✓' : index + 1}</span>
              <span>{step.label}</span>
              {active && solveRunning && step.id === 'solve' && (
                <span className="stepper-step-chip running">Running</span>
              )}
            </button>
            {index < steps.length - 1 && <span className="stepper-arrow" aria-hidden="true" />}
          </span>
        );
      })}
    </nav>
  );
}

export function CoilEmTopBar({
  config,
  activeStep,
  solveAvailable,
  resultReady,
  solveRunning,
  connectionStatus,
  appVersion = null,
  designName = null,
  onHome,
  onStepChange,
  onOpenDesignFile,
  onSaveDesign,
  onResetDesign,
  onLoadExample,
  onOpenHalbach,
  onNewDesign,
  experimentalRotors = false,
  workflowDisabled = false,
  tutorialProgress = null,
  tutorialCatalog = false,
  onTutorialCatalog,
  runHistoryOpen: controlledRunHistoryOpen,
  onRunHistoryOpenChange,
  onOpenRunResults,
}: Pick<CoilEmWorkspaceProps, 'config' | 'activeStep' | 'connectionStatus' | 'appVersion' | 'onHome' | 'onStepChange'> & {
  solveAvailable: boolean;
  resultReady: boolean;
  solveRunning: boolean;
  designName?: string | null;
  onOpenDesignFile?: (file: File) => void;
  onSaveDesign?: () => void;
  onResetDesign?: () => void;
  onLoadExample?: (exampleId: PublicExampleId) => void;
  onOpenHalbach?: () => void;
  onNewDesign?: () => void;
  experimentalRotors?: boolean;
  workflowDisabled?: boolean;
  tutorialProgress?: LearningLessonHeaderProgress | null;
  tutorialCatalog?: boolean;
  onTutorialCatalog?: () => void;
  runHistoryOpen?: boolean;
  onRunHistoryOpenChange?: (open: boolean) => void;
  onOpenRunResults?: (savedRun: PublicSavedRun) => Promise<string | null>;
}) {
  const [designMenuOpen, setDesignMenuOpen] = useState(false);
  const [examplesMenuOpen, setExamplesMenuOpen] = useState(false);
  const [internalRunHistoryOpen, setInternalRunHistoryOpen] = useState(false);
  const runHistoryOpen = controlledRunHistoryOpen ?? internalRunHistoryOpen;
  const setRunHistoryOpen = (open: boolean) => {
    setInternalRunHistoryOpen(open);
    onRunHistoryOpenChange?.(open);
  };
  const designMenuRef = useRef<HTMLDivElement>(null);
  const designFileInputRef = useRef<HTMLInputElement>(null);
  const topbarRef = useRef<HTMLElement>(null);
  useWorkflowStepsCentre(topbarRef, `${activeStep}|${workflowDisabled}|${tutorialCatalog}|${tutorialProgress ? 'lesson' : ''}`);
  useEffect(() => {
    if (!designMenuOpen) return undefined;
    const onPointerDown = (event: PointerEvent) => {
      if (designMenuRef.current && !designMenuRef.current.contains(event.target as Node)) {
        setDesignMenuOpen(false);
        setExamplesMenuOpen(false);
      }
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      if (examplesMenuOpen) setExamplesMenuOpen(false);
      else setDesignMenuOpen(false);
    };
    document.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('keydown', closeOnEscape);
    };
  }, [designMenuOpen, examplesMenuOpen]);
  useEffect(() => {
    if (!runHistoryOpen) return undefined;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setRunHistoryOpen(false);
    };
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [runHistoryOpen]);
  const closeMenuThen = (action?: () => void) => () => {
    setDesignMenuOpen(false);
    setExamplesMenuOpen(false);
    action?.();
  };
  return (
    <>
    <header ref={topbarRef} className={`topbar public-coilem-topbar${tutorialCatalog ? ' is-tutorial-catalog' : ''}${designMenuOpen ? ' is-menu-open' : ''}`}>
      <div className="topbar-left">
        <button className="logo public-logo-button" type="button" onClick={onHome} aria-label="Return to coilEM home">
          <img className="logo-mark" src="/brand/coilem-mark.svg" alt="" aria-hidden="true" />
          <span className="logo-word">coil<span className="logo-em">EM</span><sup className="logo-stage">Beta</sup></span>
        </button>
        <VersionLabel version={appVersion} />
        {tutorialProgress ? (
          <button
            type="button"
            className="tutorial-context-chip"
            onClick={onTutorialCatalog}
            title={`${tutorialProgress.title} — Back to all lessons`}
          >
            <span>Tutorials</span>
            <strong>{tutorialProgress.eyebrow ?? `Lesson ${tutorialProgress.lessonNumber} of ${tutorialProgress.lessonCount}`}</strong>
            <em>{tutorialProgress.title}</em>
          </button>
        ) : tutorialCatalog ? (
          <button
            type="button"
            className="tutorial-context-chip is-catalog"
            onClick={onHome}
            title="Back to coilEM home"
          >
            <span>‹ Home</span>
            <strong>Tutorials</strong>
          </button>
        ) : (
        <div className="public-project-chip-wrap" ref={designMenuRef}>
          <button
            className="project-chip"
            type="button"
            onClick={() => setDesignMenuOpen((open) => {
              if (open) setExamplesMenuOpen(false);
              return !open;
            })}
            aria-haspopup="menu"
            aria-expanded={designMenuOpen}
            aria-label="Design file menu"
          >
            <span className="project-save-indicator autosaved" aria-hidden="true" />
            <span className="project-name">{designName ?? `Example ${config.topology} ${config.rotor.pole_count}p/${config.stator.slot_count}s`}</span>
            <span className="caret" aria-hidden="true">▾</span>
          </button>
          {designMenuOpen && (
            <div className="public-project-menu" role="menu" aria-label="Design file actions">
              <button type="button" role="menuitem" disabled={!onNewDesign} onClick={closeMenuThen(onNewDesign)}>
                New Design
              </button>
              <div
                className="public-project-submenu"
                onMouseEnter={() => setExamplesMenuOpen(true)}
                onMouseLeave={() => setExamplesMenuOpen(false)}
              >
                <button
                  className="public-project-submenu-trigger"
                  type="button"
                  role="menuitem"
                  aria-haspopup="menu"
                  aria-expanded={examplesMenuOpen}
                  // Open, never toggle: with a mouse, hovering has already opened
                  // the submenu, so a toggle would close it. Escape, leaving it,
                  // choosing an example or clicking outside closes it.
                  onClick={() => setExamplesMenuOpen(true)}
                >
                  <span>Examples</span><span aria-hidden="true">›</span>
                </button>
                {examplesMenuOpen && (
                  <div className="public-project-examples-menu" role="menu" aria-label="Example designs">
                    <span className="public-project-example-group-label" role="presentation">Motor examples</span>
                    {/* Each group lists inrunners and outrunners side by side. */}
                    <div className="public-project-example-layouts">
                      {examplesByLayout(publicExampleOptions(experimentalRotors, 'motor')).map((group) => (
                        <div className="public-project-example-layout" role="group" aria-label={`${group.label} motor examples`} key={group.layout}>
                          <span className="public-project-example-layout-label" role="presentation">{group.label}</span>
                          {group.options.map((example) => (
                            <button
                              type="button"
                              role="menuitem"
                              key={example.id}
                              title={example.experimentalDesign ? 'Experimental: the benchmark does not qualify this design yet. Design Health says why.' : undefined}
                              onClick={closeMenuThen(() => onLoadExample?.(example.id))}
                            >
                              {/* A design Design Health rates experimental carries the same yellow tag as the benchmarks. */}
                              <strong>{example.label}{example.experimentalDesign && <span className="public-example-experimental-tag">Experimental</span>}</strong>
                              <small>{example.detail}</small>
                            </button>
                          ))}
                        </div>
                      ))}
                    </div>
                    {publicExampleOptions(experimentalRotors, 'benchmark').length > 0 && (
                      <>
                        <span className="menu-divider" role="presentation" />
                        <span className="public-project-example-group-label" role="presentation">Benchmarks</span>
                        <div className="public-project-example-layouts">
                          {examplesByLayout(publicExampleOptions(experimentalRotors, 'benchmark')).map((group) => (
                            <div className="public-project-example-layout" role="group" aria-label={`${group.label} benchmarks`} key={group.layout}>
                              <span className="public-project-example-layout-label" role="presentation">{group.label}</span>
                              {/* Benchmarks are experimental for now: each carries a yellow tag. */}
                              {group.options.map((example) => (
                                <button
                                  type="button"
                                  role="menuitem"
                                  key={example.id}
                                  title="Experimental for now: benchmark designs and their reference comparisons are still being qualified."
                                  onClick={closeMenuThen(() => onLoadExample?.(example.id))}
                                >
                                  <strong>{example.label}<span className="public-example-experimental-tag">Experimental</span></strong>
                                  <small>{example.detail}</small>
                                </button>
                              ))}
                            </div>
                          ))}
                        </div>
                      </>
                    )}
                    {onOpenHalbach && (
                      <>
                        <span className="menu-divider" role="presentation" />
                        <span className="public-project-example-group-label" role="presentation">Field examples</span>
                        <button
                          type="button"
                          role="menuitem"
                          onClick={closeMenuThen(onOpenHalbach)}
                        >
                          <strong>Halbach arrays</strong>
                          <small>Cylindrical &amp; linear</small>
                        </button>
                      </>
                    )}
                  </div>
                )}
              </div>
              <span className="menu-divider" aria-hidden="true" />
              <button type="button" role="menuitem" onClick={closeMenuThen(() => designFileInputRef.current?.click())}>
                Open design file… ({DESIGN_FILE_EXTENSION})
              </button>
              <button type="button" role="menuitem" disabled={!onSaveDesign} onClick={closeMenuThen(onSaveDesign)}>
                Save design file ({DESIGN_FILE_EXTENSION})
              </button>
              <span className="menu-divider" aria-hidden="true" />
              <button type="button" role="menuitem" disabled={!onResetDesign} onClick={closeMenuThen(onResetDesign)}>
                Reset to example design
              </button>
              <button type="button" role="menuitem" onClick={closeMenuThen(onHome)}>
                Back to home
              </button>
              <span className="menu-note">Design files stay on this computer.</span>
            </div>
          )}
          <input
            ref={designFileInputRef}
            type="file"
            accept={DESIGN_FILE_ACCEPT}
            hidden
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = '';
              if (file) onOpenDesignFile?.(file);
            }}
          />
        </div>
        )}
      </div>
      <div className="topbar-workflow">
        {tutorialCatalog ? (
          <span className="tutorial-catalog-title">Motor fundamentals</span>
        ) : tutorialProgress ? (
          <LessonProgressStepper progress={tutorialProgress} />
        ) : (
          <WorkflowStepper
            activeStep={activeStep}
            solveAvailable={solveAvailable}
            resultReady={resultReady}
            solveRunning={solveRunning}
            workflowDisabled={workflowDisabled}
            onStepChange={onStepChange}
          />
        )}
      </div>
      <div className="topbar-right">
        {!tutorialCatalog && <button
          type="button"
          className="public-run-history-button"
          aria-label="Previous runs"
          title="Previous runs"
          aria-haspopup="dialog"
          onClick={() => setRunHistoryOpen(true)}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4.5 7.5V3.8m0 0H8m-3.5 0 2.7 2.7A8 8 0 1 1 4 12" />
            <path d="M12 7.5V12l3 1.8" />
          </svg>
        </button>}
        {/* One chip for the local backend: "● Local" when ready, the state in
            words otherwise, and the full sentence as its tooltip. */}
        <div className="topbar-utility-panel">
          <span
            className={`backend-status ${connectionStatus === 'online' ? 'connected' : connectionStatus === 'checking' ? 'checking' : 'disconnected'}`}
            role="status"
            title={`Local backend: ${connectionStatus === 'online' ? 'ready' : connectionStatus === 'checking' ? 'checking' : 'not running'}`}
            aria-label={`Local backend: ${connectionStatus === 'online' ? 'ready' : connectionStatus === 'checking' ? 'checking' : 'not running'}`}
          >
            <span className="status-dot" aria-hidden="true" />
            <span className="status-text">Local{connectionStatus === 'online' ? '' : connectionStatus === 'checking' ? ' · checking' : ' · offline'}</span>
          </span>
        </div>
      </div>
    </header>
    {runHistoryOpen && (
        <div
          className="public-run-history-overlay"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setRunHistoryOpen(false);
          }}
        >
          <section className="public-run-history-dialog" role="dialog" aria-modal="true" aria-labelledby="public-run-history-title">
            <header>
              <div><h1 id="public-run-history-title">Previous runs</h1><p>Every analysis saved on this computer, newest first. Click a run to open its results.</p></div>
              <button type="button" onClick={() => setRunHistoryOpen(false)} aria-label="Close previous runs">×</button>
            </header>
            <div className="public-run-history-content">
              <PublicRunHistory
                onOpenRun={onOpenRunResults ? async (run) => {
                  // A stored result can take seconds to read. The dialog stays, saying so, until
                  // Results can be shown; closing it first would show the page behind it instead.
                  const problem = await onOpenRunResults({
                    schema_version: 'coilem.solve_run.v2',
                    project_slug: run.project_slug,
                    run_id: run.run_id,
                    path: run.path,
                    completed_at: run.completed_at,
                  });
                  if (problem === null) setRunHistoryOpen(false);
                  return problem;
                } : undefined}
              />
            </div>
          </section>
        </div>
      )}
    </>
  );
}

interface NumberRowProps {
  label: string;
  value: number;
  unit?: string;
  hint?: string;
  /** Always shown under the field, for one whose name does not explain itself. */
  note?: string | null;
  advisory?: string | null;
  min?: number;
  max?: number;
  step?: number;
  disabled?: boolean;
  clampToBounds?: boolean;
  /** On leaving the field, bring the entry inside min, max and whole-number steps. An empty entry keeps the value. */
  keepInRange?: boolean;
  /** An entry at or below this, or above max, puts the previous value back on leaving the field. */
  mustExceed?: number;
  entryOptional?: boolean;
  onChange: (value: number) => void;
}

/**
 * How long a tooth or slot field waits after the last typed character before it
 * applies the entry. Each applied edit clears the results and redraws the motor, so
 * typing "12.5" applies once, after the pause. An arrow-key step, Enter and leaving
 * the field apply at once.
 */
export const LIVE_EDIT_DELAY_MS = 400;

const NewDesignDraftContext = createContext<((field: string, issue: DesignIssue | null) => void) | null>(null);
const DesignIssueContext = createContext<DesignIssue | null>(null);
const DesignFieldFocusContext = createContext<{
  field: { section: string; label: string } | null;
  setField: (field: { section: string; label: string } | null) => void;
} | null>(null);

function NumberRow({ label, value, unit = '', hint, note, advisory, min, max, step = 1, disabled, clampToBounds = false, keepInRange = false, mustExceed, entryOptional = false, onChange }: NumberRowProps) {
  const entryField = useEntryField(label, !entryOptional);
  const unset = entryField.unset && !entryOptional;
  const reportDraftValidity = useContext(NewDesignDraftContext);
  const section = useContext(DesignSectionContext);
  const designIssue = useContext(DesignIssueContext);
  const fieldFocus = useContext(DesignFieldFocusContext);
  const reportDraftValidityRef = useRef(reportDraftValidity);
  reportDraftValidityRef.current = reportDraftValidity;
  useEffect(() => () => reportDraftValidityRef.current?.(label, null), [label]);
  const inputRef = useRef<HTMLInputElement>(null);
  const [draftValue, setDraftValue] = useState(() => unset ? '' : String(value));
  const [touched, setTouched] = useState(false);
  const cancelDraft = useRef(false);
  const liveSlot = section === 'advanced' && !reportDraftValidity;
  const valueOnFocus = useRef(value);
  // A live edit waiting out LIVE_EDIT_DELAY_MS. The latest onChange is used when it
  // fires, so the edit lands on the design as it is then.
  const pendingLive = useRef<{ timer: number; value: number } | null>(null);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  const cancelLive = () => {
    if (pendingLive.current) window.clearTimeout(pendingLive.current.timer);
    pendingLive.current = null;
  };
  const scheduleLive = (next: number) => {
    cancelLive();
    if (Object.is(next, value)) return;
    const timer = window.setTimeout(() => {
      pendingLive.current = null;
      onChangeRef.current(next);
    }, LIVE_EDIT_DELAY_MS);
    pendingLive.current = { timer, value: next };
  };
  /** Apply a waiting edit now; true when there was one. */
  const flushLive = () => {
    const pending = pendingLive.current;
    if (!pending) return false;
    cancelLive();
    onChangeRef.current(pending.value);
    return true;
  };
  useEffect(() => () => {
    if (pendingLive.current) window.clearTimeout(pendingLive.current.timer);
  }, []);
  const draftError = (text: string): string | null => {
    const range = min !== undefined && max !== undefined ? ` Valid range: ${min}–${max}${unit ? ` ${unit}` : ''}.`
      : min !== undefined ? ` Minimum: ${min}${unit ? ` ${unit}` : ''}.`
      : max !== undefined ? ` Maximum: ${max}${unit ? ` ${unit}` : ''}.` : '';
    if (text.trim() === '' || !Number.isFinite(Number(text))) return `Enter a numeric value for ${label}.${range}`;
    if (min !== undefined && Number(text) < min) return `${label} must be at least ${min}${unit ? ` ${unit}` : ''}.${range}`;
    if (max !== undefined && Number(text) > max) return `${label} must be at most ${max}${unit ? ` ${unit}` : ''}.${range}`;
    if (Number.isInteger(step) && step >= 1 && !Number.isInteger(Number(text))) return `${label} must be a whole number.${range}`;
    return null;
  };
  const reportDraft = (text: string) => {
    const message = draftError(text);
    reportDraftValidity?.(label, message ? { label, message, section: section ?? undefined } : null);
    return message !== null;
  };
  const fieldError = reportDraftValidity
    ? ((!unset || touched) ? draftError(draftValue) : null) ?? (designIssue?.label === label ? designIssue.message : null)
    : liveSlot && touched ? draftError(draftValue) : null;
  const errorId = `design-field-error-${label.replace(/\W+/g, '-').toLowerCase()}`;
  const advisoryId = `design-field-advisory-${label.replace(/\W+/g, '-').toLowerCase()}`;
  const noteId = `design-field-note-${label.replace(/\W+/g, '-').toLowerCase()}`;

  useEffect(() => {
    if (unset || inputRef.current !== document.activeElement) {
      setDraftValue(unset ? '' : String(value));
    }
  }, [value, unset]);

  const commitDraft = () => {
    if (cancelDraft.current) { cancelDraft.current = false; return; }
    if (unset && !touched && !draftValue.trim()) return;
    if (reportDraftValidity) {
      const invalid = reportDraft(draftValue);
      if (!invalid) { entryField.confirm(); onChange(Number(draftValue)); }
      return;
    }
    // Leaving the field applies a waiting edit at once. Without one the model already
    // holds the last valid entry, so an incomplete draft is discarded and an empty
    // string is never submitted as zero.
    if (liveSlot) {
      if (!flushLive()) setDraftValue(String(value));
      return;
    }
    let parsed = Number(draftValue);
    const refused = mustExceed !== undefined && !(parsed > mustExceed && parsed <= (max ?? Infinity));
    if (!Number.isFinite(parsed) || refused || (keepInRange && !draftValue.trim())) {
      setDraftValue(String(value));
      return;
    }
    if (keepInRange) {
      if (Number.isInteger(step)) parsed = Math.round(parsed);
      parsed = Math.min(max ?? Infinity, Math.max(min ?? -Infinity, parsed));
    }
    setDraftValue(String(parsed));
    if (!Object.is(parsed, value)) onChange(parsed);
  };

  return (
    <label className={`param-row public-param-row${fieldError ? ' has-field-error' : advisory ? ' has-field-warning' : ''}${note ? ' has-field-note' : ''}`} title={hint} data-entry-field={entryField.active ? entryField.key : undefined} data-entry-configured={!unset} data-entry-required={entryField.required}>
      <span className="param-label">{label}{unit && <small>{unit}</small>}</span>
      <span className="param-control">
        <input
          ref={inputRef}
          className="param-number-input"
          type="number"
          value={draftValue}
          placeholder={unset ? 'Enter…' : undefined}
          aria-label={label}
          aria-invalid={reportDraftValidity || liveSlot ? Boolean(fieldError) : undefined}
          aria-describedby={[note ? noteId : '', fieldError ? errorId : advisory ? advisoryId : ''].filter(Boolean).join(' ') || undefined}
          min={min}
          max={max}
          step={step}
          disabled={disabled}
          onChange={(event) => {
            const text = event.target.value;
            setTouched(true);
            const parsed = Number(text);
            if (clampToBounds && text.trim() && Number.isFinite(parsed)) {
              const bounded = Math.min(max ?? Infinity, Math.max(min ?? -Infinity, parsed));
              if (bounded !== parsed) {
                setDraftValue(String(bounded));
                reportDraftValidity?.(label, null);
                entryField.confirm();
                onChange(bounded);
                return;
              }
            }
            setDraftValue(text);
            if (liveSlot) {
              // An entry that stops being valid also withdraws the edit that was waiting.
              if (draftError(text)) cancelLive(); else scheduleLive(parsed);
            }
            if (reportDraftValidity) {
              const invalid = reportDraft(text);
              if (!invalid) { entryField.confirm(); onChange(Number(text)); }
            }
          }}
          onFocus={() => {
            valueOnFocus.current = value;
            fieldFocus?.setField({ section: section ?? '', label });
          }}
          onBlur={() => { commitDraft(); fieldFocus?.setField(null); }}
          onKeyDown={(event) => {
            if (liveSlot && (event.key === 'ArrowUp' || event.key === 'ArrowDown')) {
              // Native steppers snap to min + n * step (e.g. 3.5 → 3.501 for slot depth).
              event.preventDefault();
              // A step is one complete change, so it applies at once. It starts from a typed
              // entry that is still waiting and takes that entry's place.
              const from = pendingLive.current?.value ?? value;
              cancelLive();
              const next = from + (event.key === 'ArrowUp' ? step : -step);
              const bounded = Math.min(max ?? Infinity, Math.max(min ?? -Infinity, Number(next.toFixed(9))));
              setDraftValue(String(bounded));
              if (!Object.is(bounded, value)) onChange(bounded);
            } else if (event.key === 'Enter') {
              event.preventDefault();
              event.currentTarget.blur();
            } else if (event.key === 'Escape') {
              cancelDraft.current = true;
              cancelLive();
              const restored = liveSlot ? valueOnFocus.current : value;
              if (liveSlot && restored !== value) onChange(restored);
              setDraftValue(unset ? '' : String(restored));
              setTouched(false);
              reportDraftValidity?.(label, null);
              event.currentTarget.blur();
            }
          }}
        />
      </span>
      {note && <span className="public-param-field-note" id={noteId}>{note}</span>}
      {fieldError && <span className="public-param-field-error" id={errorId}>{fieldError}</span>}
      {!fieldError && advisory && <span className="public-param-field-warning" id={advisoryId}>{advisory}</span>}
    </label>
  );
}

/** The catalogue's conductor ids as a reader's names. */
const CONDUCTOR_LABELS: Record<string, string> = { copper: 'Copper', aluminum: 'Aluminium' };

function SelectRow({ label, value, choices, hint, disabled, onChange, selectRef, entryOptional = false, entryAlias }: {
  label: string;
  value: string;
  choices: Array<{ value: string; label: string; disabled?: boolean }>;
  hint?: string;
  disabled?: boolean;
  selectRef?: Ref<HTMLSelectElement>;
  entryOptional?: boolean;
  entryAlias?: string;
  onChange: (value: string) => void;
}) {
  const field = useEntryField(label, !entryOptional, entryAlias);
  return (
    <label className="param-row public-param-row" title={hint} data-entry-field={field.active ? field.key : undefined} data-entry-configured={!field.unset} data-entry-required={field.required}>
      <span className="param-label">{label}</span>
      <select ref={selectRef} className="param-select" value={field.unset ? '' : value} disabled={disabled} onChange={(event) => { field.confirm(); onChange(event.target.value); }}>
        {field.active && <option value="" disabled>Select…</option>}
        {choices.map((choice) => <option value={choice.value} disabled={choice.disabled} key={choice.value}>{choice.label}</option>)}
      </select>
    </label>
  );
}

/** A choice between a few options as side-by-side buttons: one click to switch, where a list takes two. */
function ChoiceRow({ label, value, choices, hint, disabled, onChange }: {
  label: string;
  value: string;
  choices: Array<{ value: string; label: string; disabled?: boolean }>;
  hint?: string;
  disabled?: boolean;
  onChange: (value: string) => void;
}) {
  const field = useEntryField(label);
  return (
    <div className="param-row public-param-row public-choice-row" role="group" aria-label={label} title={hint} data-entry-field={field.active ? field.key : undefined} data-entry-configured={!field.unset} data-entry-required={field.required}>
      <span className="param-label">{label}</span>
      <span className="public-param-choices">
        {choices.map((choice) => (
          <button
            type="button"
            aria-pressed={!field.unset && choice.value === value}
            disabled={disabled || choice.disabled}
            onClick={() => { if (field.unset || choice.value !== value) { field.confirm(); onChange(choice.value); } }}
            key={choice.value}
          >
            {choice.label}
          </button>
        ))}
      </span>
    </div>
  );
}

function componentFacts(
  selection: PublicMotorComponentSelection,
  config: MotorConfig,
  geometry: GeometryPreview | null,
): Array<[string, string]> {
  const airgap = magneticAirgapMm(config);
  // The entered current is one winding's, in the unit it was entered in; a delta's leads carry √3 times it.
  const delta = windingConnection(config) === 'delta';
  const currentLabel = delta ? 'Winding current' : 'Phase current';
  const currentText = `${config.solve_params.current_amplitude_A} A ${config.solve_params.current_amplitude_convention}`;
  switch (selection.kind) {
    case 'stator': {
      // A tooth is picked as a stator part; the 2D canvas names it in region_type,
      // the 3D viewer only in the label, so check both.
      const isTooth = /tooth/i.test(`${selection.regionType ?? ''} ${selection.label}`);
      const statorWidths = deriveStatorSectionWidths(config, geometry);
      return [
        ['Material', steelDisplayName(config, config.materials.stator_steel)],
        ['Outer diameter', `${config.stator.OD_mm} mm`],
        ['Inner diameter', `${config.stator.ID_mm} mm`],
        ...(isTooth
          ? ([
            ['Bore tooth', `${statorWidths.boreToothWidthMm.toFixed(1)} mm`],
            ['Yoke tooth', `${statorWidths.toothWidthAtYokeMm.toFixed(1)} mm`],
            ['Bore slot opening', `${config.stator.slot_opening_mm} mm`],
            ['Slot at yoke', `${statorWidths.slotWidthAtYokeMm.toFixed(1)} mm`],
            ['Yoke thickness', `${config.stator.yoke_thickness_mm} mm`],
          ] as Array<[string, string]>)
          : []),
        ['Stack length', `${config.stator.stack_length_mm} mm`],
      ];
    }
    case 'rotor':
      return [
        ['Material', config.materials.rotor_steel],
        ['Outer diameter', `${config.rotor.OD_mm} mm`],
        ['Poles', String(config.rotor.pole_count)],
        ['Stack length', `${config.stator.stack_length_mm} mm`],
      ];
    case 'magnet':
      return [
        ['Material', config.materials.magnet_grade],
        ['Thickness', `${config.rotor.magnet_thickness_mm} mm`],
        ['Width', `${config.rotor.magnet_width_mm} mm`],
        ...(config.topology === 'IPM' && config.rotor.ipm_topology === 'flat_buried'
          ? ([['Outer bridge', `${config.rotor.bridge_thickness_mm} mm`]] as Array<[string, string]>)
          : []),
        ...(config.geometry_reference || !hasPoleCoverageEstimate(config) ? [] : [['Pole coverage', `${magnetPoleCoveragePct(config)}%`]] as Array<[string, string]>),
      ];
    case 'winding': {
      const facts: Array<[string, string]> = [
        ['Conductor', config.materials.conductor],
        ['Turns / coil', String(config.winding.turns_per_coil)],
        ['Winding', config.winding.type],
        [currentLabel, currentText],
      ];
      if (selection.windingModel) facts.push(['3D coil model', selection.windingModel]);
      return facts;
    }
    case 'harness':
      return [
        ['Connection', delta ? 'Delta' : 'Wye (star)'],
        ['Conductor', config.materials.conductor],
        ['Parallel paths', String(config.winding.parallel_paths)],
        [currentLabel, currentText],
      ];
    case 'shaft':
      return [
        ['Material', 'Not assigned'],
        ['Diameter', config.rotor.ID_mm ? `${config.rotor.ID_mm} mm` : 'Derived preview'],
        ['Stack reference', `${config.stator.stack_length_mm} mm`],
      ];
    case 'airgap':
      return [
        ['Material', 'Air'],
        ['Radial clearance', `${airgap.toFixed(2)} mm`],
        ['Stator bore', `${config.stator.ID_mm} mm`],
        ['Rotor diameter', `${config.rotor.OD_mm} mm`],
      ];
    // The housing parts are drawn from the solved radii but are not solved
    // themselves — the first fact says so before any dimension is read.
    case 'bearing':
      return [
        ['Model role', 'Illustrative · not part of the EM model'],
        ['Type', 'Deep-groove ball bearing'],
        ['Bore reference', config.rotor.ID_mm ? `${config.rotor.ID_mm} mm shaft` : 'Derived preview shaft'],
        ['Stack reference', `${config.stator.stack_length_mm} mm`],
      ];
    case 'endcap':
      return [
        ['Model role', 'Illustrative · not part of the EM model'],
        ['Type', 'Bolted end housing'],
        ['Outer diameter', `${config.stator.OD_mm} mm`],
        ['Stack reference', `${config.stator.stack_length_mm} mm`],
      ];
  }
}

function ComponentDetailCard({ selection, config, geometry, onClose }: {
  selection: PublicMotorComponentSelection;
  config: MotorConfig;
  geometry: GeometryPreview | null;
  onClose: () => void;
}) {
  return (
    <section className={`public-component-detail-card kind-${selection.kind}`} aria-live="polite">
      <div className="public-component-detail-heading">
        <div>
          <span className="public-section-kicker">Selected component</span>
          <h3>{selection.label}</h3>
        </div>
        <button type="button" onClick={onClose} aria-label="Close component details">×</button>
      </div>
      <p>{selection.role}</p>
      <dl>
        {componentFacts(selection, config, geometry).map(([label, value]) => (
          <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
        ))}
      </dl>
      <span className="public-component-detail-hint">Click another motor part to inspect it.</span>
    </section>
  );
}

/** A collapsible panel section: Design's parameter groups and the Solve setup. */
function ParameterSectionBlock<Id extends string = PublicParameterSection>({
  id,
  label,
  summary,
  active,
  attention = false,
  onToggle,
  children,
  nextLabel,
  onNext,
  guide,
  sectionRef,
  className,
}: {
  id: Id;
  label: string;
  summary: string;
  active: boolean;
  /** The current design error names a field in this section. */
  attention?: boolean;
  onToggle: (id: Id) => void;
  children: ReactNode;
  nextLabel?: string;
  onNext?: () => void;
  /** The guided tour's target name; defaults to `section-<id>`. */
  guide?: string;
  sectionRef?: Ref<HTMLElement>;
  className?: string;
}) {
  const entry = useContext(NewDesignEntryContext);
  const complete = !entry || entrySectionComplete(entry, id);
  const mountSection = entry?.mountSection;
  useLayoutEffect(() => mountSection?.(id), [mountSection, id]);
  const required = entry ? Object.values(entry.requirements).filter((field) => field.section === id && field.required) : [];
  const nextBlocked = Boolean(entry && !complete);
  return (
    <section ref={sectionRef} className={`param-group${className ? ` ${className}` : ''}`} data-guide={guide ?? `section-${id}`} data-guide-active={active ? 'true' : 'false'} data-entry-complete={complete}>
      <button
        type="button"
        className={`param-group-header ${attention ? 'status-attention' : complete ? 'status-complete' : 'status-pending'}${active ? '' : ' collapsed'}`}
        // The chevron is aria-hidden, so without this the header gave no clue
        // that it opens and closes anything.
        aria-expanded={active}
        aria-controls={`param-group-content-${id}`}
        onClick={() => onToggle(id)}
      >
        <StatusGlyph tone={attention ? 'warning' : complete ? 'good' : 'info'} />
        <span className="param-group-titles">
          <span className="param-group-label">{label}{attention && <span className="public-visually-hidden"> needs attention</span>}</span>
          {!active && <span className="param-group-chip">{complete ? summary : `${required.filter((field) => entry && hasEntry(entry, id, field.label)).length} of ${required.length} fields configured`}</span>}
        </span>
        <span className="chevron" aria-hidden="true">▼</span>
      </button>
      <div id={`param-group-content-${id}`} className={`param-group-content${active ? '' : ' collapsed'}`}>
        <DesignSectionContext.Provider value={id}>
        {children}
        {nextLabel && onNext && <button className="param-section-advance" type="button" disabled={nextBlocked} title={nextBlocked ? 'Configure each field in this section to continue.' : undefined} onClick={onNext}>Continue Setup: {nextLabel} →</button>}
        {nextBlocked && <div className="public-entry-guidance">Configure each field in this section to continue.</div>}
        </DesignSectionContext.Provider>
      </div>
    </section>
  );
}

function ParameterPanel({ config, materials, geometry, geometryStale, busy, error, errorDetails, designIssue, notice, blankDesign = false, newDesignParts, designInputInvalid, onDesignInputIssueChange, onAcceptDesignSection, guidedActive, guidedDesignSection, selectedComponent, experimentalRotors, onTopologyChange, onRotorLayoutChange, onSectionChange, onDesignSectionVisit, onConvertProjectSteelToM350, onImportSteel, onReset, onNext, onClearComponent }: Pick<CoilEmWorkspaceProps,
  'config' | 'materials' | 'geometry' | 'geometryStale' | 'busy' | 'error' | 'errorDetails' | 'notice' | 'blankDesign' | 'newDesignParts' | 'designInputInvalid' | 'onDesignInputIssueChange' | 'onAcceptDesignSection' | 'experimentalRotors' | 'onTopologyChange' | 'onRotorLayoutChange' | 'onSectionChange' | 'onDesignSectionVisit' | 'onConvertProjectSteelToM350' | 'onImportSteel' | 'onReset'
> & {
  designIssue: DesignIssue | null;
  guidedActive?: boolean;
  guidedDesignSection?: PublicParameterSection | null;
  selectedComponent: PublicMotorComponentSelection | null;
  onNext?: () => void;
  onClearComponent: () => void;
}) {
  // null = every section collapsed. Clicking the open section's header used to be
  // a no-op: the toggle tested `current === section` and then returned `section`
  // from both branches, so a group could be opened but never closed.
  const entry = useContext(NewDesignEntryContext);
  const [activeSection, setActiveSection] = useState<PublicParameterSection | null>(
    guidedActive || entry ? null : designSectionOrder(config.rotor_layout)[0],
  );
  const [searchQuery, setSearchQuery] = useState('');
  const panelRef = useRef<HTMLElement>(null);
  const pendingFirstControl = useRef<PublicParameterSection | null>(newDesignParts ? designSectionOrder(config.rotor_layout)[0] : null);
  const setNext = (section: PublicParameterSection) => () => {
    if (designInputInvalid || (newDesignParts && designIssue) || (entry && activeSection && !entrySectionComplete(entry, activeSection))) return;
    if (activeSection) onAcceptDesignSection?.(activeSection);
    onDesignSectionVisit(section);
    if (newDesignParts) pendingFirstControl.current = section;
    setActiveSection(section);
  };
  const toggle = (section: PublicParameterSection) => setActiveSection((current) => {
    const next = current === section ? null : section;
    if (next) {
      onDesignSectionVisit(next);
      if (newDesignParts) pendingFirstControl.current = next;
    }
    return next;
  });
  const disabled = busy !== null || Boolean(config.geometry_reference);
  useEffect(() => {
    if (!entry || activeSection !== 'advanced' || !entrySectionComplete(entry, 'stator')) return;
    // These are already the dimensions of the slotted stator the user built.
    // Opening tooth setup accepts them without rewriting rounded display values.
    entry.confirm('advanced', config.rotor_layout === 'outer' ? 'Slot Opening' : 'Bore Tooth Width');
    entry.confirm('advanced', 'Yoke Tooth Width');
  }, [activeSection, entry?.fields, entry?.requirements, config.rotor_layout]);
  useLayoutEffect(() => {
    if (!entry) return;
    if (entry.ready) {
      const first = designSectionOrder(entry.layout)[0];
      pendingFirstControl.current = first;
      setActiveSection(first);
    } else {
      setActiveSection(null);
      const selector = !entry.layout ? '[aria-label="Rotor arrangement"] button:not(:disabled)'
        : !entry.topology ? '[data-guide="topology-selector"] .topo-card:not(:disabled)'
        : '[aria-label="IPM rotor layout"] button:not(:disabled)';
      panelRef.current?.querySelector<HTMLElement>(selector)?.focus({ preventScroll: true });
    }
  }, [entry?.ready, entry?.layout, entry?.topology]);
  useLayoutEffect(() => {
    if (!newDesignParts || (entry && !entry.ready) || pendingFirstControl.current !== activeSection) return;
    const row = panelRef.current?.querySelector<HTMLElement>(`[data-guide="section-${activeSection}"] .param-group-content .public-param-row`);
    const control = row?.querySelector<HTMLElement>('button[aria-pressed="true"]:not(:disabled)')
      ?? row?.querySelector<HTMLElement>('input:not(:disabled), select:not(:disabled), button:not(:disabled)');
    if (!control) return;
    pendingFirstControl.current = null;
    control.focus({ preventScroll: true });
    row?.scrollIntoView({ block: 'nearest' });
  }, [activeSection, disabled, Boolean(newDesignParts), entry?.ready]);
  const buildComplete = designPartsComplete(newDesignParts) && (!entry || entry.ready && ['stator', 'advanced', 'rotor', 'winding', 'materials'].every((section) => entrySectionComplete(entry, section)));
  const reference = publishedReference(config);
  const outer = config.rotor_layout === 'outer';
  const topologyHover = useMotorHoverPreview<'SPM' | 'IPM'>(disabled || Boolean(entry && !entry.layout));
  const ipmLayoutHover = useMotorHoverPreview<'flat_buried' | 'v_shape'>(disabled || (entry ? entry.topology !== 'IPM' : config.topology !== 'IPM'));
  const set = (
    section: PublicEditableSection,
    field: string,
    visitedSection?: PublicParameterSection,
  ) => (value: unknown) => onSectionChange(section, field, value, visitedSection);
  // Resistance and fill come with the preview; while it is stale they would
  // describe the previous wire, so they wait for the new one (#136).
  const windingResistanceRecord = geometryStale ? null : readWindingResistance(geometry?.metadata?.winding_resistance);
  const windingTemperatureC = config.solve_params.winding_temperature_C ?? 20;
  const windingRows = windingResistanceRecord ? windingReadout(windingResistanceRecord, windingTemperatureC, windingConnection(config)) : [];
  const wire = config.winding.wire ?? null;
  const magnetResistivity = config.materials.magnet_resistivity_uohm_m;
  const setWire = (next: WireSpec | null) => set('winding', 'wire', 'winding')(next);
  const sixStepDrive = config.solve_params.excitation_mode === 'ideal_six_step_120';
  // Every section header showed a green check, even beside "Winding needs
  // attention"; the one holding the faulty field now shows the warning instead.
  const errorSection = error ? designIssue?.section ?? designErrorSection(errorDetails) : null;
  const statorWidths = deriveStatorSectionWidths(
    config,
    geometryStale ? null : geometry,
  );
  const minimumBoreSlotOpeningMm = Math.max(
    2,
    config.stator.tooth_shoe_enabled
      ? 2 * (config.stator.tooth_shoe_overhang_mm ?? 0) + 0.1
      : 2,
  );
  const toothShoeAdditionMm = config.stator.tooth_shoe_enabled
    ? 2 * Math.max(0, config.stator.tooth_shoe_overhang_mm ?? 0)
    : 0;
  const toothShoeOverhangMm = Math.max(0, config.stator.tooth_shoe_overhang_mm ?? 1.5);
  const maximumToothShoeOverhangMm = maximumShoeOverhangMm(config);
  const physicalSlotMouthMm = Math.max(
    0,
    config.stator.slot_opening_mm
      - (config.stator.tooth_shoe_enabled ? 2 * toothShoeOverhangMm : 0),
  );
  const minimumBoreToothWidthMm = Math.max(
    2,
    Math.ceil(
      (statorWidths.borePitchMm - 50 + toothShoeAdditionMm) * 10,
    ) / 10,
  );
  const maximumBoreToothWidthMm = Math.max(
    minimumBoreToothWidthMm,
    statorWidths.borePitchMm - minimumBoreSlotOpeningMm + toothShoeAdditionMm,
  );
  const setBoreToothWidth = (requestedWidthMm: number) => {
    const boundedWidthMm = Math.min(
      maximumBoreToothWidthMm,
      Math.max(minimumBoreToothWidthMm, requestedWidthMm),
    );
    const boreSlotOpeningMm = Math.min(
      50,
      Math.max(
        minimumBoreSlotOpeningMm,
        statorWidths.borePitchMm + toothShoeAdditionMm - boundedWidthMm,
      ),
    );
    set('stator', 'slot_opening_mm', 'advanced')(boreSlotOpeningMm);
  };
  const airgap = magneticAirgapMm(config);
  // The magnetic air gap stops at zero; an overlapping rotor reads as its overlap instead of 0.00.
  const rotorOverlapMm = Math.max(0, -signedBuildAirgap(config));
  const largeAirgapNotice = airgap > (outer ? OUTER_ROTOR_AIRGAP_PRACTICAL_MAX_MM : PUBLIC_AIRGAP_PRACTICAL_MAX_MM)
    ? publicAirgapHealth(airgap, config.rotor_layout) : null;
  const coverage = magnetPoleCoveragePct(config);
  const steelChoices = (current: string) => [
    ...(!materials.steels.includes(current)
      ? [{ value: current, label: 'Choose a supported steel', disabled: true }]
      : []),
    ...materials.steels.map((value) => ({ value, label: `${steelDisplayName(config, value)}${value.startsWith('custom:') ? ` · Custom ${value.slice(7, 13)}` : ''}` })),
  ];
  const unsupportedSteels = Array.from(new Set([
    config.materials.stator_steel,
    config.materials.rotor_steel,
  ].filter((value) => !materials.steels.includes(value))));
  const hasUnsupportedSteel = unsupportedSteels.length > 0;
  const normalizedSearch = searchQuery.trim().toLowerCase();
  const searchTerms: Record<PublicParameterSection | 'topology', string> = {
    topology: 'topology spm ipm surface permanent magnet flat buried v shape',
    stator: 'stator geometry outer diameter inner diameter slot count stack length bore pitch',
    rotor: 'rotor magnets pole count rotor od air gap magnet thickness magnet width burial depth outer bridge bridge thickness magnet position coverage magnet grade v angle v depth magnet loss pieces across width along stack segments magnet resistivity',
    advanced: 'advanced geometry bore tooth width tooth width at yoke bore slot opening physical slot mouth slot width at yoke yoke thickness tooth shoe shoulder height overhang',
    winding: 'winding type wound teeth alternate all coil sides slot layers layer single double tooth coils per phase turns coil parallel paths phase current amp rms',
    materials: 'materials stator steel rotor steel magnet grade conductor',
  };
  const layerWording = windingLayerWording(config.stator.slot_count, config.rotor.pole_count, config.winding.type, config.rotor_layout === 'outer');
  const layerCount: 1 | 2 = config.winding.layers === 2 ? 2 : 1;
  const showLayerRow = !(layerWording.hidden && layerCount === 1);
  const unavailableLayerReasons = windingLayerOptions(config.stator.slot_count, config.rotor.pole_count, config.winding.type)
    .filter(({ available }) => !available)
    .map(({ layers, reason }) => `${layerWording.choice[layers]} is unavailable: ${reason}.`);
  const wholeSlotNote = wholeSlotConcentratedNote(config.stator.slot_count, config.rotor.pole_count, config.winding.type);
  const matchesSearch = (section: PublicParameterSection | 'topology') => (
    !normalizedSearch || searchTerms[section].includes(normalizedSearch)
  );
  const visibleSections = (['stator', 'rotor', 'advanced', 'winding', 'materials'] as const)
    .filter(matchesSearch);

  useEffect(() => {
    if (!selectedComponent) return;
    const section = selectedComponent.kind === 'stator'
      ? 'stator'
      : selectedComponent.kind === 'winding'
        ? 'winding'
        : 'rotor';
    onDesignSectionVisit(section);
    setActiveSection(section);
  }, [onDesignSectionVisit, selectedComponent]);

  useEffect(() => {
    if (guidedActive && guidedDesignSection) {
      if (newDesignParts) pendingFirstControl.current = guidedDesignSection;
      setActiveSection(guidedDesignSection);
    }
  }, [guidedActive, guidedDesignSection, Boolean(newDesignParts)]);

  const sectionOrder = designSectionOrder(config.rotor_layout);
  const nextSection = (section: 'stator' | 'advanced' | 'rotor') => sectionOrder[sectionOrder.indexOf(section) + 1];
  const outerStatorMaxMm = outer ? (config.rotor.ID_mm ?? 0) - 2 * config.rotor.magnet_thickness_mm - 2 : 0;
  const toothProfileChosen = !entry || hasEntry(entry, 'advanced', 'Tooth Profile');
  const slotShape = config.stator.slot_shape ?? 'parallel_tooth';
  const slot = slotControls(config);
  const fullRound = config.stator.slot_bottom_radius_mm == null;
  const toothFieldsDisabled = disabled || !toothProfileChosen;
  const advancedGeometrySection = (
    matchesSearch('advanced') && <ParameterSectionBlock id="advanced" attention={errorSection === 'advanced'} label="Tooth & Slot Geometry" active={Boolean(normalizedSearch) || activeSection === 'advanced'} onToggle={toggle} summary={advancedGeometrySummary(config, statorWidths)} nextLabel={normalizedSearch ? undefined : SECTION_TITLES[nextSection('advanced')]} onNext={normalizedSearch ? undefined : setNext(nextSection('advanced'))}>
        {!config.geometry_reference && config.rotor.ipm_topology !== 'pyleecan_holem50'
          && (!entry || buildComplete) && !guidedActive && experimentalRotors?.slotShapes && (
          <div className="surface-choices slot-choices" role="group" aria-label="Slot shape">
            <div className="surface-caption">Slot shape</div>
            {([
              ['parallel_tooth', 'Tapered tooth', 'M6 21 L10 2 H22 L26 21 Z'],
              ['constant_width_tooth', 'Parallel tooth', 'M9 21 V2 H23 V21 Z'],
              ['parallel_slot', 'Parallel slot', 'M9 21 V3 H23 V21'],
              ['round_bottom', 'Round bottom', 'M8 21 V10 A8 8 0 0 1 24 10 V21'],
            ] as const).map(([id, label, d]) => (
              <button key={id} type="button" aria-pressed={slotShape === id} disabled={disabled}
                className={`topo-card${slotShape === id ? ' active' : ''}`}
                onClick={() => slotShape !== id && set('stator', 'slot_shape', 'advanced')(id)}>
                <svg width="32" height="22" viewBox="0 0 32 22" aria-hidden="true">
                  <path d={d} stroke="currentColor" strokeWidth="1.5" fill="currentColor" fillOpacity=".14" strokeLinejoin="round" />
                </svg>
                <span>{label}</span>
                <small>{id === 'parallel_tooth' ? 'Default' : 'Experimental'}</small>
              </button>
            ))}
          </div>
        )}
        <ChoiceRow label="Tooth Profile" value={config.stator.tooth_shoe_enabled ? 'shoed' : 'plain'} choices={[{ value: 'plain', label: 'Plain' }, { value: 'shoed', label: 'Tooth shoes' }]} disabled={disabled} onChange={(profile) => set('stator', 'tooth_shoe_enabled', 'advanced')(profile === 'shoed')} />
        {/* A new design picks its tooth profile first: the dimensions below stay visible but wait for it. */}
        {!toothProfileChosen && <div className="public-entry-guidance">Choose Plain or Tooth shoes to continue.</div>}
        {slotShape === 'round_bottom' && <ChoiceRow label="Slot Walls" value={slot.uSlot ? 'parallel' : 'tapered'}
          choices={[{ value: 'parallel', label: 'U-shaped' }, { value: 'tapered', label: 'Tapered' }]}
          disabled={toothFieldsDisabled} onChange={set('stator', 'slot_walls', 'advanced')} />}
        {slotShape === 'constant_width_tooth' ? (
          <NumberRow key="constant-tooth" label="Tooth Width" entryOptional value={config.stator.tooth_width_mm}
            min={slot.min} max={Math.floor(slot.max * 1000) / 1000} step={0.1} unit="mm"
            hint="Perpendicular distance between the parallel sides of each tooth. Shoes widen the tips only."
            disabled={toothFieldsDisabled} onChange={set('stator', 'tooth_width_mm', 'advanced')} />
        ) : slotShape === 'parallel_slot' || slot.uSlot ? <>
          <NumberRow label="Slot Width" entryOptional value={config.stator.slot_width_mm ?? slot.min} min={slot.min} max={Math.floor(slot.max * 1000) / 1000}
            hint="Distance between the parallel slot walls, measured across the slot body." unit="mm" step={0.1}
            disabled={toothFieldsDisabled} onChange={set('stator', 'slot_width_mm', 'advanced')} />
          {slot.uSlot ? <NumberRow label="Slot Depth" entryOptional value={Number(slot.depth.toFixed(6))} unit="mm"
            hint="Radial depth from the air-gap face to the bottom, including the round. Editing depth adjusts yoke thickness while both stator diameters stay fixed."
            min={1.001} max={(config.stator.OD_mm - config.stator.ID_mm) / 2 - (outer ? 0.5 : 2)}
            step={0.1} disabled={toothFieldsDisabled} onChange={set('stator', 'slot_depth_mm', 'advanced')} />
          : <div className="public-stator-derived-measures" aria-label="Calculated tooth widths">
            {([['Bore Tooth Width', statorWidths.boreToothWidthMm], ['Yoke Tooth Width', statorWidths.toothWidthAtYokeMm]] as const).map(([label, width]) => (
              <div key={label} className="param-row public-param-row public-derived-row">
                <span className="param-label">{label}<small>mm · calc</small></span><strong>{width.toFixed(2)}</strong>
              </div>
            ))}
          </div>}
        </> : <>
        {outer
          ? <NumberRow label="Slot Opening" value={shownWidthMm(config.stator.slot_opening_mm)} unit="mm" hint={config.stator.tooth_shoe_enabled ? 'Tooth-body opening at the stator OD; the shoes narrow the physical mouth by two overhangs.' : 'Slot mouth at the stator OD, facing the rotor.'} min={0.5} step={0.1} disabled={toothFieldsDisabled} onChange={set('stator', 'slot_opening_mm', 'advanced')} />
          : <NumberRow label="Bore Tooth Width" value={Number(statorWidths.boreToothWidthMm.toFixed(1))} unit="mm" hint="Tangential tooth width at the stator bore. Bore slot opening is calculated from the remaining pitch." min={minimumBoreToothWidthMm} max={Number(maximumBoreToothWidthMm.toFixed(1))} step={0.1} disabled={toothFieldsDisabled} onChange={setBoreToothWidth} />}
        <NumberRow label="Yoke Tooth Width" value={shownWidthMm(config.stator.tooth_width_mm)} unit="mm" hint="Tangential tooth-body width where the slot terminates beside the yoke." min={outer ? 0.5 : 2} step={0.1} disabled={toothFieldsDisabled} onChange={set('stator', 'tooth_width_mm', 'advanced')} />
        </>}
        {slotShape === 'round_bottom' && <>
          <ChoiceRow label="Slot Bottom" value={fullRound ? 'full' : 'custom'}
            choices={[{ value: 'full', label: 'Full round' }, { value: 'custom', label: 'Custom' }]}
            disabled={toothFieldsDisabled} onChange={mode => set('stator', 'slot_bottom_radius_mm', 'advanced')(
              mode === 'full' ? undefined : Math.max(0.01, Math.floor(Math.min(slot.full, slot.available) * 50) / 100),
            )} />
          {fullRound ? <div className="param-row public-param-row public-derived-row">
            <span className="param-label">Bottom Radius<small>mm · calc</small></span><strong>{slot.full.toFixed(3)}</strong>
          </div> : <NumberRow label="Bottom Radius" entryOptional value={config.stator.slot_bottom_radius_mm ?? slot.full}
            hint={`Two tangent fillets with a flat between them. Full round at ${slot.full.toFixed(3)} mm.`}
            min={0.001} max={Math.floor(Math.min(slot.full, slot.available) * 1000) / 1000} step={0.1} unit="mm" disabled={toothFieldsDisabled}
            onChange={set('stator', 'slot_bottom_radius_mm', 'advanced')} />}
        </>}
        {slot.uSlot && !slot.error && <div className="public-stator-derived-measures" aria-label="U slot dimensions">
          <div className="param-row public-param-row public-derived-row" title="Length of each straight wall between the mouth or shoe and the rounded base.">
            <span className="param-label">Straight Wall<small>mm · calc</small></span><strong>{slot.straight.toFixed(2)}</strong>
          </div>
          {!fullRound && <div className="param-row public-param-row public-derived-row">
            <span className="param-label">Bottom Flat<small>mm · calc</small></span><strong>{slot.flat.toFixed(2)}</strong>
          </div>}
          <div className="param-row public-param-row public-derived-row" title="Slot depth and yoke thickness share the space between the stator diameters.">
            <span className="param-label">Yoke Thickness<small>mm · calc</small></span><strong>{config.stator.yoke_thickness_mm.toFixed(2)}</strong>
          </div>
        </div>}
        {slotShape !== 'parallel_tooth' && slot.error && <div role="alert" className="slot-limit">{slot.error}</div>}
        {config.stator.tooth_shoe_enabled && <>
          <NumberRow
            label="Shoe Height"
            value={config.stator.tooth_shoe_height_mm ?? 1.5}
            unit="mm"
            hint={outer ? 'Radial distance in from the stator OD to the tooth-body shoulder.' : 'Radial distance from the bore to the tooth-body shoulder.'}
            min={0.5}
            max={10}
            step={0.1}
            disabled={toothFieldsDisabled}
            onChange={(value) => set('stator', 'tooth_shoe_height_mm', 'advanced')(Math.min(10, Math.max(0.5, value)))}
          />
          <NumberRow
            label="Shoe Overhang"
            advisory={!entry || hasEntry(entry, 'advanced', 'Tooth Profile', 'Shoe Overhang') ? shoeOverhangLimitNotice(config) : null}
            value={toothShoeOverhangMm}
            unit="mm / side"
            hint="Tangential extension on each side of the tooth body. Two overhangs are subtracted from the body opening to give the physical slot mouth."
            min={0}
            max={maximumToothShoeOverhangMm}
            clampToBounds
            step={0.1}
            disabled={toothFieldsDisabled}
            onChange={(value) => set('stator', 'tooth_shoe_overhang_mm', 'advanced')(
              Math.min(maximumToothShoeOverhangMm, Math.max(0, value)),
            )}
          />
        </>}
        <div className="public-stator-derived-measures" aria-label="Calculated stator slot widths">
          <div className="param-row public-param-row public-derived-row" title="Remaining open mouth after subtracting the tooth-shoe overhang on both sides.">
            <span className="param-label">Physical Slot Mouth<small>mm · calc</small></span>
            <strong>{physicalSlotMouthMm.toFixed(1)}</strong>
          </div>
          {!slot.uSlot && <div className="param-row public-param-row public-derived-row" title="Slot opening at the underlying tooth body before the optional shoe overhang.">
            <span className="param-label">Tooth Body Opening<small>mm · calc</small></span>
            <strong>{config.stator.slot_opening_mm.toFixed(1)}</strong>
          </div>}
          {(slotShape === 'parallel_tooth' || slotShape === 'constant_width_tooth') && <div className="param-row public-param-row public-derived-row" title="Yoke-side pitch minus the tooth width at the yoke.">
            <span className="param-label">Slot Width at Yoke<small>mm · calc</small></span>
            <strong>{statorWidths.slotWidthAtYokeMm.toFixed(1)}</strong>
          </div>}
        </div>
    </ParameterSectionBlock>
  );

  // The air gap reads out in the section entered second: an inrunner's rotor, an outrunner's stator.
  // Advice about its size is in Design Health, with the other checks.
  const airgapReadout = (
    <>
      <div className={`param-row public-param-row public-derived-row public-airgap-row${largeAirgapNotice || rotorOverlapMm > 0 ? ' has-warning' : ''}`}>
        <span className="param-label">Air Gap<small>mm</small></span>
        <strong>{rotorOverlapMm > 0 ? `${rotorOverlapMm.toFixed(2)} overlap` : airgap.toFixed(2)}</strong>
      </div>
    </>
  );
  const boreRow = (
    <NumberRow label={outer ? 'Hub Bore (ID)' : 'Bore Diameter (ID)'} value={config.stator.ID_mm} unit="mm" hint={outer ? 'Stator centre hole, inside the yoke.' : 'Stator bore at the tooth tips, facing the rotor. This is separate from the inner edge of the yoke.'} min={outer ? 2 : 20} step={outer ? 0.1 : 1} disabled={disabled} onChange={set('stator', 'ID_mm', 'stator')} />
  );
  const seatGuide = magnetSeatGuide(config, entry?.fields);
  const poleRow = (
    <NumberRow label="Pole Count" value={config.rotor.pole_count} min={2} max={64} step={2} disabled={disabled} onChange={set('rotor', 'pole_count', 'rotor')} />
  );
  const statorSection = (
    matchesSearch('stator') && <ParameterSectionBlock id="stator" attention={errorSection === 'stator'} label="Stator Geometry" active={Boolean(normalizedSearch) || activeSection === 'stator'} onToggle={toggle} summary={`${config.stator.OD_mm} mm OD · ${config.stator.slot_count} slots · ${config.stator.stack_length_mm} mm stack`} nextLabel={normalizedSearch ? undefined : SECTION_TITLES[nextSection('stator')]} onNext={normalizedSearch ? undefined : setNext(nextSection('stator'))}>
      <NumberRow label="Outer Diameter" value={config.stator.OD_mm} unit="mm" hint={outer ? `Tooth-tip diameter facing the rotor magnets across the air gap.${outerStatorMaxMm > 0 ? ` With this rotor, ${Number(outerStatorMaxMm.toFixed(1))} mm or less leaves a 1 mm air gap.` : ''}` : undefined} min={outer ? 10 : 30} max={500} step={outer ? 0.1 : 1} disabled={disabled} onChange={set('stator', 'OD_mm', 'stator')} />
      {outer && airgapReadout}
      {outer && boreRow}
      <NumberRow label="Yoke Thickness" value={shownWidthMm(config.stator.yoke_thickness_mm)} unit="mm" hint={outer ? 'Back-iron thickness outside the hub bore.' : 'Back-iron thickness. The yoke inner diameter is OD minus twice this thickness.'} min={outer ? 0.5 : 1} step={0.1} disabled={disabled} onChange={set('stator', 'yoke_thickness_mm', 'stator')} />
      <NumberRow label="Slot Count" value={config.stator.slot_count} hint="Three-phase slot counts run from 6 to 96 in multiples of 3. Use the arrows to choose the next valid count." min={6} max={96} step={3} disabled={disabled} onChange={set('stator', 'slot_count', 'stator')} />
      {!outer && boreRow}
      <NumberRow label="Stack Length" value={config.stator.stack_length_mm} unit="mm" min={outer ? 2 : 10} step={1} disabled={disabled} onChange={set('stator', 'stack_length_mm', 'stator')} />
      <div className="fable-derived"><span className="fable-derived-fx">ƒ</span><span>{slotPitchText(config.stator.slot_count, outer ? config.stator.OD_mm : config.stator.ID_mm, outer)}</span></div>
    </ParameterSectionBlock>
  );
  const rotorSection = (
    matchesSearch('rotor') && <ParameterSectionBlock id="rotor" attention={errorSection === 'rotor'} label="Rotor & Magnets" active={Boolean(normalizedSearch) || activeSection === 'rotor'} onToggle={toggle} summary={`${config.rotor.pole_count} poles · ${config.rotor.OD_mm} mm rotor · ${config.rotor.magnet_thickness_mm} mm magnet`} nextLabel={normalizedSearch ? undefined : SECTION_TITLES[nextSection('rotor')]} onNext={normalizedSearch ? undefined : setNext(nextSection('rotor'))}>
      {config.topology === 'SPM' && !config.geometry_reference && (!entry || buildComplete) && !guidedActive && experimentalRotors?.surfaceMagnets && (
        <div className="surface-choices" role="group" aria-label="Surface magnet shape">
          <div className="surface-caption">Surface magnet <small>Experimental shapes</small></div>
          {([
            ['arc', 'Arc', 'M1 6 Q16 -2 31 6 L28 14 Q16 8 4 14 Z'],
            ['bread_loaf', 'Bread-loaf', 'M2 9 Q16 -4 30 9 V14 H2 Z'],
            ['rectangular', 'Rectangle', 'M2 4 H30 V14 H2 Z'],
          ] as const).map(([shape, label, d]) => {
            const selected = (config.rotor.magnet_shape ?? 'arc') === shape;
            return (
              <button key={shape} type="button" aria-pressed={selected} disabled={disabled}
                className={`topo-card${selected ? ' active' : ''}`}
                onClick={() => !selected && set('rotor', 'magnet_shape', 'rotor')(shape)}>
                <svg width="32" height="16" viewBox="0 0 32 16" aria-hidden="true">
                  <path d={d} fill="currentColor" fillOpacity="0.2" stroke="currentColor" strokeLinejoin="round" />
                </svg>
                {label}
              </button>
            );
          })}
        </div>
      )}
      {config.topology === 'SPM' && !config.geometry_reference && (!entry || buildComplete) && !guidedActive && experimentalRotors?.surfaceMagnets
        && !outer && (config.rotor.magnet_shape ?? 'arc') === 'arc' && (
        <div className="surface-choices slot-choices" role="group" aria-label="Magnet mounting">
          <div className="surface-caption">Between magnets <small>Experimental</small></div>
          {([
            ['surface', 'Air (surface)', 'M9 4 Q16 1 23 4 L22 9 Q16 7 10 9 Z M2 12 Q16 5 30 12 V15 H2 Z'],
            ['inset', 'Steel (inset)', 'M9 4 Q16 1 23 4 L22 9 Q16 7 10 9 Z M2 12 L3 7.4 L9 4.4 L10 9.4 Q16 7.4 22 9.4 L23 4.4 L29 7.4 L30 12 V15 H2 Z'],
          ] as const).map(([mounting, label, d]) => {
            const selected = (config.rotor.magnet_mounting ?? 'surface') === mounting;
            return (
              <button key={mounting} type="button" aria-pressed={selected} disabled={disabled}
                className={`topo-card${selected ? ' active' : ''}`}
                onClick={() => !selected && set('rotor', 'magnet_mounting', 'rotor')(mounting)}>
                <svg width="32" height="16" viewBox="0 0 32 16" aria-hidden="true">
                  <path d={d} fill="currentColor" fillOpacity="0.2" stroke="currentColor" strokeLinejoin="round" />
                </svg>
                {label}
              </button>
            );
          })}
        </div>
      )}
      {config.topology === 'SPM' && !config.geometry_reference && (!entry || buildComplete) && !guidedActive && experimentalRotors?.surfaceMagnets
        && (config.rotor.magnet_shape ?? 'arc') === 'arc' && (
        <div className="surface-choices slot-choices" role="group" aria-label="Magnetization">
          <div className="surface-caption">Magnetization <small>Experimental</small></div>
          {([
            ['parallel', 'Parallel', 'M8 14 V4 M6 6 L8 4 L10 6 M16 14 V3 M14 5 L16 3 L18 5 M24 14 V4 M22 6 L24 4 L26 6'],
            ['radial', 'Radial', 'M11 14 L6 5 M8.6 6.4 L6 5 L5.8 8 M16 14 V3 M14 5 L16 3 L18 5 M21 14 L26 5 M23.4 6.4 L26 5 L26.2 8'],
          ] as const).map(([magnetization, label, d]) => {
            const selected = (config.rotor.magnetization ?? 'parallel') === magnetization;
            return (
              <button key={magnetization} type="button" aria-pressed={selected} disabled={disabled}
                className={`topo-card${selected ? ' active' : ''}`}
                onClick={() => !selected && set('rotor', 'magnetization', 'rotor')(magnetization)}>
                <svg width="32" height="16" viewBox="0 0 32 16" aria-hidden="true">
                  <path d={d} fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                {label}
              </button>
            );
          })}
        </div>
      )}
      {!outer && poleRow}
      <NumberRow label="Rotor OD" value={config.rotor.OD_mm} unit="mm" hint={outer ? 'Outside of the rotor back-iron ring.' : config.rotor.magnet_shape && config.rotor.magnet_shape !== 'arc'
        ? 'Nominal diameter. The magnet envelope stays at this radius plus centre thickness. The steel follows the flat seats.' : undefined} min={outer ? 10 : 15} step={outer ? 0.1 : 1} disabled={disabled} onChange={set('rotor', 'OD_mm', 'rotor')} />
      {outer && <NumberRow label="Magnet Seat" value={config.rotor.ID_mm ?? 0} unit="mm" hint="The stator is then fitted inside the magnets, across the air gap." note={seatGuide?.note} advisory={seatGuide?.warning} min={4} step={0.1} disabled={disabled} onChange={set('rotor', 'ID_mm', 'rotor')} />}
      {outer && poleRow}
      {!outer && airgapReadout}
      {config.topology === 'IPM' && config.rotor.ipm_topology === 'pyleecan_holem50' ? (
        HOLEM50_FIELDS.map((field) => (
          <div className="param-row public-param-row public-derived-row" key={field}>
            <span className="param-label">HoleM50 {field.slice(8, 10).toUpperCase()}<small>mm</small></span>
            <strong>{typeof config.rotor[field] === 'number' ? config.rotor[field]?.toFixed(2) : '—'}</strong>
          </div>
        ))
      ) : (
        <>
          <NumberRow label="Magnet Thick." value={config.rotor.magnet_thickness_mm} unit="mm" min={outer ? 0.5 : 2} step={outer ? 0.1 : 0.5} disabled={disabled} onChange={set('rotor', 'magnet_thickness_mm', 'rotor')} />
          {config.topology === 'SPM' && config.rotor.magnet_shape === 'bread_loaf' &&
            <NumberRow entryOptional label="Edge thickness" value={config.rotor.magnet_edge_thickness_mm ?? 0} unit="mm" min={0.1}
              max={config.rotor.magnet_thickness_mm - 0.01} step={0.1} disabled={disabled}
              hint="Thickness at the two ends of the curved face. The centre is set by Magnet Thick."
              onChange={set('rotor', 'magnet_edge_thickness_mm', 'rotor')} />}
          <NumberRow label="Magnet Width" value={config.rotor.magnet_width_mm} unit="mm" min={1} step={0.1} disabled={disabled} onChange={set('rotor', 'magnet_width_mm', 'rotor')} />
          {config.rotor.magnet_shape === 'bread_loaf' && (
            <div className="param-row public-param-row public-derived-row" title="Radius of the circular air-gap face">
              <span className="param-label">Front radius<small>mm</small></span>
              <strong>{!geometryStale && typeof geometry?.metadata.magnet_front_radius_mm === 'number'
                ? geometry.metadata.magnet_front_radius_mm.toFixed(2) : '—'}</strong>
            </div>
          )}
        </>
      )}
      {config.topology === 'IPM' && config.rotor.ipm_topology === 'v_shape' && <>
        <NumberRow entryOptional label="Minimum Outer Bridge" value={config.rotor.outer_bridge_thickness_mm} unit="mm" min={0.1} max={20} step={0.1} disabled={disabled} hint="Minimum clearance from a magnet pocket to the rotor surface. The actual bridge also depends on V Depth, V Angle and magnet dimensions." onChange={set('rotor', 'outer_bridge_thickness_mm', 'rotor')} />
        {!geometryStale && geometry?.metadata?.interpreted_rotor_inputs && <p className="ipm-layout-note">Actual outer bridge: {Number((geometry.metadata.interpreted_rotor_inputs as Record<string, number>).actual_outer_bridge_mm).toFixed(3)} mm. Coverage follows the slab geometry; the saved magnet coverage is not used for V-shape rotors.</p>}
        <NumberRow label="V Angle" value={config.rotor.v_angle_deg} unit="deg" hint="Included angle between the paired magnets buried in each rotor pole." min={0} max={175} step={1} disabled={disabled} onChange={set('rotor', 'v_angle_deg', 'rotor')} />
        <NumberRow label="V Depth" value={config.rotor.v_depth_mm} unit="mm" hint="Radial depth of the magnet pair's V apex from the rotor outer surface." min={0} max={200} step={0.1} disabled={disabled} onChange={set('rotor', 'v_depth_mm', 'rotor')} />
      </>}
      {config.topology === 'IPM' && config.rotor.ipm_topology === 'flat_buried' && (
        <NumberRow
          label="Outer Bridge"
          value={config.rotor.bridge_thickness_mm}
          unit="mm"
          hint="Minimum radial steel between the rotor outer surface and the nearest magnet-pocket corner."
          min={0}
          max={20}
          step={0.1}
          disabled={disabled}
          onChange={set('rotor', 'bridge_thickness_mm', 'rotor')}
        />
      )}
      {config.rotor.ipm_topology !== 'pyleecan_holem50' && hasPoleCoverageEstimate(config) && (
        // A surface or flat-buried magnet's coverage follows from its width, as the geometry builds it.
        <div className="param-row public-param-row public-derived-row"><span className="param-label">Coverage<small>% · calc</small></span><strong>{coverage}</strong></div>
      )}
      <SelectRow label="Magnet Grade" value={config.materials.magnet_grade} choices={materials.magnet_grades.map((value) => ({ value, label: value }))} disabled={disabled} onChange={set('materials', 'magnet_grade', 'rotor')} />
      {(!entry || buildComplete) && !guidedActive && !config.geometry_reference && (config.topology === 'SPM' || config.rotor.ipm_topology === 'flat_buried') && <>
        {/* Only where the magnet loss can be calculated: it comes with rotor iron loss (analysisOptions.ts). */}
        <p className="public-param-group-label">Magnet loss</p>
        <NumberRow entryOptional keepInRange label="Pieces Across Width" value={config.rotor.magnet_segments_across_width ?? 1} min={1} max={MOST_MAGNET_PIECES.magnet_segments_across_width} step={1} disabled={disabled}
          hint="Insulated pieces each magnet is cut into across its width. Smaller pieces lower the magnet loss; the torque and the field do not change. Used when a solve includes rotor iron loss."
          onChange={set('rotor', 'magnet_segments_across_width', 'rotor')} />
        <NumberRow entryOptional keepInRange label="Pieces Along Stack" value={config.rotor.magnet_segments_along_stack ?? 1} min={1} max={MOST_MAGNET_PIECES.magnet_segments_along_stack} step={1} disabled={disabled}
          hint="Insulated pieces each magnet is cut into along the stack length. Used when a solve includes rotor iron loss."
          onChange={set('rotor', 'magnet_segments_along_stack', 'rotor')} />
        <SelectRow entryOptional label="Magnet Resistivity" value={magnetResistivity === undefined ? 'grade' : 'entered'} disabled={disabled}
          choices={[{ value: 'grade', label: 'From the grade' }, { value: 'entered', label: 'Entered' }]}
          hint="How well the magnet resists the currents induced in it. Enter the value from your magnet's data sheet. Used when a solve includes rotor iron loss."
          onChange={(value) => set('materials', 'magnet_resistivity_uohm_m', 'rotor')(value === 'entered' ? gradeResistivityUohmM(config.materials.magnet_grade) : undefined)} />
        {magnetResistivity !== undefined && <NumberRow entryOptional mustExceed={0} label="Entered Resistivity" value={magnetResistivity} unit="µΩ·m" min={0} max={1e12} step={0.1} disabled={disabled}
          onChange={set('materials', 'magnet_resistivity_uohm_m', 'rotor')} />}
      </>}
    </ParameterSectionBlock>
  );
  // Design builds from the outside inward: an inrunner from its stator, an outrunner from its rotor.
  const sectionsInOrder = sectionOrder.slice(0, 3).map((section) => (
    <Fragment key={section}>{{ stator: statorSection, advanced: advancedGeometrySection, rotor: rotorSection }[section as 'stator' | 'advanced' | 'rotor']}</Fragment>
  ));

  return (
    <NewDesignDraftContext.Provider value={newDesignParts ? onDesignInputIssueChange ?? null : null}>
    <DesignIssueContext.Provider value={designIssue}>
    <aside ref={panelRef} className={`panel-left public-parameter-panel${newDesignParts ? ' is-building' : ''}`} data-tour="parameter-panel">
      {/* Title and selected-component card are pinned; everything from the search
          box down through the parameter accordion is one scroll region.
          Previously the accordion and footer were fixed-height siblings that
          claimed most of the panel, leaving the scroller about a third of its
          height — a selected component's card landed in a ~300px window and had
          to be scrolled to be read. Measured at 848px the panel holds 980px of
          content once a card is open, so something has to scroll; the accordion
          is the right thing to give up, not the card or the topology selector.
          With nothing selected the content fits and nothing scrolls at all. */}
      <div className="panel-header">
        <span className="panel-header-title">Design</span>
        <button className="public-panel-reset" type="button" disabled={busy !== null} onClick={onReset}>Reset</button>
      </div>
      {selectedComponent && (
        <ComponentDetailCard
          selection={selectedComponent}
          config={config}
          geometry={geometry ?? null}
          onClose={onClearComponent}
        />
      )}
      <div className="panel-left-scroll">
        {reference && <div className="public-design-notice">{reference.designNotice}</div>}
        {reference?.affiliationNotice && <p className="public-design-notice">{reference.affiliationNotice}</p>}
        <div className="param-search-section" role="search">
          <label className="param-search-input-wrap">
            <span className="param-search-icon" aria-hidden="true">⌕</span>
            <input
              className="param-search-input"
              type="search"
              disabled={Boolean(entry && !entry.ready)}
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="Search slot, magnet, turns…"
              aria-label="Search design parameters"
            />
          </label>
        </div>
        {matchesSearch('topology') && <RotorArrangement value={entry ? entry.layout : outer ? 'outer' : 'inner'} disabled={disabled} onChange={onRotorLayoutChange} />}
        {matchesSearch('topology') && <div className="param-section param-primary-section" data-guide="topology-selector">
          <div className="param-section-label">Topology</div>
          <div ref={topologyHover.groupRef} className="topology-cards">
            {(['SPM', 'IPM'] as const).map((topology) => (
              <button
                type="button"
                className={`topo-card is-compact${(entry ? entry.topology === topology : config.topology === topology) ? ' active' : ''}`}
                aria-pressed={entry ? entry.topology === topology : config.topology === topology}
                {...topologyHover.triggerProps(topology, outer && topology === 'IPM')}
                disabled={disabled || Boolean(entry && !entry.layout) || (outer && topology === 'IPM')}
                title={outer && topology === 'IPM' ? 'Outer rotors use surface magnets' : undefined}
                onClick={() => { topologyHover.dismiss(); onTopologyChange(topology); }}
                key={topology}
              >
                <span className="topo-icon" aria-hidden="true">{(entry ? entry.topology === topology : config.topology === topology) ? '◉' : '○'}</span>
                <span className="topo-text"><span className="topo-name">{topology}</span></span>
                <span className="topo-badge topo-badge-guided">Guided</span>
              </button>
            ))}
          </div>
          {topologyHover.renderPreview((topology) => <RotorArrangementPreview layout={outer ? 'outer' : 'inner'} variant={topology === 'SPM' ? 'spm' : 'flat_buried'} />)}
          {(entry ? entry.topology === 'IPM' : config.topology === 'IPM') && (
            <div className="ipm-layout-selector" data-guide="ipm-layout-selector">
              <div className="param-section-label">IPM rotor layout</div>
              <div ref={ipmLayoutHover.groupRef} className="ipm-layout-cards" role="group" aria-label="IPM rotor layout">
                {([
                  { value: 'flat_buried', label: 'Flat / buried' },
                  { value: 'v_shape', label: 'V-shape' },
                ] as const).map((layout) => (
                  <button
                    type="button"
                    className={`ipm-layout-card${(!entry || hasEntry(entry, 'topology', 'IPM rotor layout')) && config.rotor.ipm_topology === layout.value ? ' active' : ''}`}
                    aria-pressed={(!entry || hasEntry(entry, 'topology', 'IPM rotor layout')) && config.rotor.ipm_topology === layout.value}
                    {...ipmLayoutHover.triggerProps(layout.value)}
                    disabled={disabled}
                    onClick={() => { ipmLayoutHover.dismiss(); entry?.confirm('topology', 'IPM rotor layout'); set('rotor', 'ipm_topology')(layout.value); }}
                    key={layout.value}
                  >
                    <span>{layout.label}</span>
                  </button>
                ))}
              </div>
              {ipmLayoutHover.renderPreview((layout) => <RotorArrangementPreview layout="inner" variant={layout} />)}
              {config.rotor.ipm_topology === 'pyleecan_holem50' ? (
                <p className="ipm-layout-note ipm-experimental-note" role="note">
                  <strong>HoleM50 (experimental). </strong>
                  {config.geometry_reference
                    ? 'Pinned published model. Its analytic curves, winding and materials are fixed; no startup flag is required.'
                    : experimentalRotors?.enabled
                    ? 'An experimental rotor path: not public support, and results carry no qualification claim. Pick a layout above to switch to a public rotor.'
                    : `This rotor needs coilEM started with ${experimentalRotors?.switch ?? 'COILEM_EXPERIMENTAL_ROTORS'}=1 to preview and solve.`}
                </p>
              ) : (
                <p className="ipm-layout-note">Configure magnet dimensions{config.rotor.ipm_topology === 'v_shape' ? ', V angle and V depth' : ''} in Rotor &amp; Magnets.</p>
              )}
            </div>
          )}
        </div>}

      {(!entry || entry.ready) && <>
      {sectionsInOrder}

      {matchesSearch('winding') && <ParameterSectionBlock id="winding" attention={errorSection === 'winding'} label="Winding" active={Boolean(normalizedSearch) || activeSection === 'winding'} onToggle={toggle} summary={`${config.winding.type}${showLayerRow ? ` · ${layerWording.summary[layerCount]}` : ''} · ${config.winding.turns_per_coil} turns × ${config.winding.parallel_paths}p${windingConnection(config) === 'delta' ? ' · delta' : ''}`} nextLabel={normalizedSearch ? undefined : 'Materials'} onNext={normalizedSearch ? undefined : setNext('materials')}>
        {/* Four steps, each what is set and then what follows from it: layout, turns, wire, resistance. */}
        <p className="public-param-group-label">Layout</p>
        <ChoiceRow label="Type" value={config.winding.type} choices={[{ value: 'concentrated', label: 'Concentrated' }, { value: 'distributed', label: 'Distributed' }]} disabled={disabled} onChange={set('winding', 'type', 'winding')} />
        {wholeSlotNote && <p className="public-winding-note" role="note">{wholeSlotNote}</p>}
        {showLayerRow && <ChoiceRow
          label={layerWording.label}
          value={String(config.winding.layers)}
          choices={windingLayerOptions(config.stator.slot_count, config.rotor.pole_count, config.winding.type).map(({ layers, available }) => ({
            value: String(layers),
            label: layerWording.choice[layers],
            disabled: !available,
          }))}
          hint={[layerWording.hint, ...unavailableLayerReasons].join(' ')}
          disabled={disabled}
          onChange={(value) => set('winding', 'layers', 'winding')(Number(value))}
        />}
        <div className="param-row public-param-row public-derived-row" title="Coils in each phase; parallel paths must divide them.">
          <span className="param-label">Coils per Phase<small>calc</small></span>
          <strong>{coilsPerPhase(config.stator.slot_count, config.rotor.pole_count, config.winding.type, config.winding.layers)}</strong>
        </div>
        <ChoiceRow
          label="Connection"
          value={windingConnection(config)}
          choices={[
            { value: 'wye', label: 'Wye' },
            { value: 'delta', label: 'Delta', disabled: sixStepDrive && windingConnection(config) !== 'delta' },
          ]}
          hint={CONNECTION_HINT + (sixStepDrive ? ' Six-step drive supports wye windings only.' : '')}
          disabled={disabled}
          onChange={set('winding', 'connection', 'winding')}
        />
        <p className="public-param-group-label">Turns</p>
        <NumberRow label="Turns / Coil" value={config.winding.turns_per_coil} min={1} step={1} hint="How many times the conductor goes round each coil. Each dark copper dot in a coil-side region represents one turn, not one strand; dot sizes are schematic. More turns raise back-EMF and inductance; the field depends on turns × current." disabled={disabled} onChange={set('winding', 'turns_per_coil', 'winding')} />
        <NumberRow label="Parallel Paths" value={config.winding.parallel_paths} min={1} step={1} disabled={disabled} onChange={set('winding', 'parallel_paths', 'winding')} />
        <p className="public-param-group-label">Wire</p>
        {materials.conductors.length > 1 && !(config.geometry_reference && !wire) && <SelectRow
          label="Conductor"
          value={config.materials.conductor}
          choices={materials.conductors.map((value) => ({ value, label: CONDUCTOR_LABELS[value] ?? value }))}
          hint="The metal of the wire. Aluminium has about 1.6 times copper's resistance for the same wire and about a third of its weight."
          disabled={disabled}
          onChange={set('materials', 'conductor', 'winding')}
        />}
        {config.geometry_reference && !wire ? (
          // A pinned reference without its own wire uses its published conductor (backend/winding_resistance.py).
          <div className="param-row public-param-row public-derived-row" title={windingResistanceRecord?.notes[0] ?? "The reference's published conductor."}>
            <span className="param-label">Wire<small>published</small></span>
            <strong>{windingResistanceRecord ? `${windingResistanceRecord.strands_in_hand} × ${windingResistanceRecord.strand_diameter_mm} mm` : '—'}</strong>
          </div>
        ) : <ChoiceRow
          label="Wire"
          value={wire ? 'specified' : 'derived'}
          choices={[{ value: 'derived', label: 'Derived' }, { value: 'specified', label: 'Specified' }]}
          hint="Derived sizes the wire so its metal fills 45% of the slot. Specify the wire for the real phase resistance."
          disabled={disabled}
          onChange={(value) => { entry?.forget('winding', ['Wire Gauge', 'Wire Ø (bare)', 'Strands in Hand', 'End-turn Extension']); setWire(value === 'specified'
            ? { wire_bare_diameter_mm: Number((windingResistanceRecord?.strand_diameter_mm ?? 1).toFixed(2)), strands_in_hand: 1 }
            : null); }}
        />}
        {!wire && windingResistanceRecord?.wire_source === 'derived' && (
          // The derived wire, shown so its thickness is seen to change with the turns and the slot.
          <div className="param-row public-param-row public-derived-row is-wide" title="The wire the slot would take at 45% copper fill, for the turns set above. More turns give a thinner wire. Beside it, where that sits among the standard gauges. Choose Specified to set a real one.">
            <span className="param-label">Wire Ø (bare)<small>mm · derived</small></span>
            <strong>{Number(windingResistanceRecord.strand_diameter_mm.toFixed(2))} · {awgNote(windingResistanceRecord.strand_diameter_mm)}</strong>
          </div>
        )}
        {wire && <>
          <SelectRow
            label="Wire Gauge"
            entryOptional entryAlias="Wire Ø (bare)"
            value={String(awgFor(wire.wire_bare_diameter_mm) ?? 'custom')}
            choices={[
              { value: 'custom', label: 'Custom', disabled: awgFor(wire.wire_bare_diameter_mm) !== null },
              ...AWG_SIZES.map(({ gauge, diameterMm }) => ({ value: String(gauge), label: `AWG ${gauge} · ${diameterMm} mm` })),
            ]}
            hint="Pick a standard gauge to set the diameter, or type any diameter below for a wire that is not a standard size."
            disabled={disabled}
            onChange={(value) => { if (value !== 'custom') setWire({ ...wire, wire_bare_diameter_mm: awgStoredDiameterMm(Number(value)) }); }}
          />
          <NumberRow label="Wire Ø (bare)" value={wire.wire_bare_diameter_mm} unit="mm" min={0.06} max={10} step={0.01} disabled={disabled} onChange={(value) => setWire({ ...wire, wire_bare_diameter_mm: value })} />
          <NumberRow label="Strands in Hand" value={wire.strands_in_hand ?? 1} min={1} max={200} step={1} hint="Wires wound together as one turn. They share the turn's current and lower the resistance; they do not add turns." disabled={disabled} onChange={(value) => setWire({ ...wire, strands_in_hand: Math.max(1, Math.round(value)) })} />
          <NumberRow label="End-turn Extension" value={wire.end_turn_extension_mm ?? 0} unit="mm" min={0} max={200} step={1} hint="Straight length each coil side runs out of the stack before its end turn bends." disabled={disabled} onChange={(value) => setWire({ ...wire, end_turn_extension_mm: value > 0 ? value : null })} />
        </>}
        {windingResistanceRecord && (
          // Turns and wires are different counts: a turn of several strands in hand is still one turn.
          <div className="param-row public-param-row public-derived-row is-wide" title="Wires passing through each slot: turns in the slot × strands in hand. The field solve uses the turns; the wires set resistance and slot fill.">
            <span className="param-label">Wires per Slot<small>calc</small></span>
            <strong>
              {`${windingResistanceRecord.conductors_per_slot} × ${windingResistanceRecord.strands_in_hand} = ${windingResistanceRecord.conductors_per_slot * windingResistanceRecord.strands_in_hand}`}
            </strong>
          </div>
        )}
        {/* Slot fill and mean turn follow from the wire; the temperature only moves the resistance. */}
        {windingRows.filter((row) => row.key !== 'resistance').map((row) => (
          <div key={row.key} className={`param-row public-param-row public-derived-row${row.warning ? ' is-warning' : ''}`} title={row.hint}>
            <span className="param-label">{row.label}<small>{row.tag}</small></span>
            <strong>{row.text}</strong>
            {row.status && <StatusBadge status={row.status.status} title={row.status.reason} />}
          </div>
        ))}
        <p className="public-param-group-label">Resistance</p>
        <NumberRow label="Winding Temp" value={windingTemperatureC} unit="°C" min={-50} max={250} step={5} hint="Winding temperature for the phase resistance." disabled={disabled} onChange={set('solve_params', 'winding_temperature_C', 'winding')} />
        {windingRows.filter((row) => row.key === 'resistance').map((row) => (
          <div key={row.key} className={`param-row public-param-row public-derived-row${row.warning ? ' is-warning' : ''}`} title={row.hint}>
            <span className="param-label">{row.label}<small>{row.tag}</small></span>
            <strong>{row.text}</strong>
            {row.status && <StatusBadge status={row.status.status} title={row.status.reason} />}
          </div>
        ))}
        <p className="public-param-group-label">Drive</p>
        <NumberRow label={windingConnection(config) === 'delta' ? 'Winding Current' : 'Phase Current'} value={config.solve_params.current_amplitude_A} unit={`A ${config.solve_params.current_amplitude_convention}`} min={0} step={0.5} hint={windingConnection(config) === 'delta' ? DELTA_WINDING_CURRENT_HINT : undefined} disabled={disabled} onChange={set('solve_params', 'current_amplitude_A', 'winding')} />
      </ParameterSectionBlock>}

      {matchesSearch('materials') && <ParameterSectionBlock id="materials" attention={errorSection === 'materials'} label="Materials" active={Boolean(normalizedSearch) || activeSection === 'materials'} onToggle={toggle} summary={`${steelDisplayName(config, config.materials.stator_steel)} stator · ${steelDisplayName(config, config.materials.rotor_steel)} rotor`}>
        <SelectRow label="Stator Steel" value={config.materials.stator_steel} choices={steelChoices(config.materials.stator_steel)} disabled={disabled} onChange={set('materials', 'stator_steel', 'materials')} />
        <SelectRow label="Rotor Steel" value={config.materials.rotor_steel} choices={steelChoices(config.materials.rotor_steel)} disabled={disabled} onChange={set('materials', 'rotor_steel', 'materials')} />
        {hasUnsupportedSteel && (
          <div className="public-material-compat-warning" role="alert">
            <strong>This project uses an unavailable steel</strong>
            <span>Select M350-50A or import the curve for your steel. Converting changes the material model and predicted results; it does not rewrite the original file.</span>
            <button type="button" disabled={disabled} onClick={onConvertProjectSteelToM350}>Convert project to M350-50A</button>
          </div>
        )}
        <CustomSteelImport disabled={disabled} onImport={onImportSteel} />
        <p className="public-fixed-output-note">
          M350-50A is an open reference model. Import measured supplier data to model your own steel.{' '}
          <a className="public-material-source-link" href="https://github.com/coilemdev/coilem/blob/main/MATERIALS.md#electrical-steel" target="_blank" rel="noreferrer">
            Review source and limitations
          </a>.
        </p>
      </ParameterSectionBlock>}

      </>}
      {normalizedSearch && visibleSections.length === 0 && !matchesSearch('topology') && (
        <div className="public-search-empty" role="status">No design parameters match “{searchQuery}”.</div>
      )}
      </div>

      <div className="panel-footer-cta" data-guide="design-continue">
        {notice && <div className="public-design-notice" role="status">{notice}</div>}
        <button type="button" className={`panel-next-btn ${error || !onNext ? 'is-blocked' : 'is-ready'}`} disabled={Boolean(error) || !onNext || busy !== null} onClick={onNext}>Continue to Solve</button>
        {newDesignParts && !buildComplete && <div className="panel-next-feedback is-progress">{DESIGN_PARTS.filter(({ id }) => newDesignParts[id]).length} of 6 parts {geometry?.metadata?.diagnostic_rotor ? 'configured' : 'drawn'} · configure each field, then continue to the next section.</div>}
        {blankDesign && <div className="panel-next-feedback is-progress">Change a design parameter to enable Solve.</div>}

      </div>
    </aside>
    </DesignIssueContext.Provider>
    </NewDesignDraftContext.Provider>
  );
}

/**
 * A stator-only field needs a loaded sweep to follow. A cogging-only run has no
 * stator current, and a zero phase current gives no stator field at all (#267).
 */
function statorFieldUnavailableReason(config: MotorConfig): string | null {
  const options = config.solve_options;
  const loadedSweep = options.torque_sweep || options.back_emf || options.thd_analysis || options.losses_efficiency;
  if (options.cogging_torque && !loadedSweep) return 'A cogging-only run has no stator current, so there is no stator-only field';
  if (!(config.solve_params.current_amplitude_A > 0)) return 'The phase current is zero, so there is no stator-only field';
  return null;
}

type PublicViewportMode = '2d' | '3d' | 'materials' | 'layout';
/**
 * The one-off 3D-to-cross-section reveal when a design first opens. Down from
 * 5.2 s: past a couple of seconds it stops reading as an establishing shot and
 * starts reading as the app being slow to load, since the panels are already
 * interactive behind it.
 */
const DESIGN_INTRO_DURATION_MS = 2_000;
/** Whether opening a motor plays the 3D-to-2D intro. Off: the 2D view shows the 3D motor in its corner. */
const DESIGN_INTRO_PLAYS = false as boolean;
const DESIGN_INTRO_CROSSFADE_START = 0.68;

function ViewportExpandButton({
  expanded,
  inline = false,
  onToggle,
}: {
  expanded: boolean;
  inline?: boolean;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      className={`public-viewport-expand${inline ? ' is-inline' : ''}`}
      aria-label={expanded ? 'Restore side panels' : 'Expand motor view'}
      aria-pressed={expanded}
      aria-keyshortcuts={expanded ? 'Escape' : undefined}
      title={expanded ? 'Restore the side panels (Esc)' : 'Hide the side panels and expand the motor view'}
      onClick={onToggle}
    >
      <svg viewBox="0 0 20 20" aria-hidden="true" focusable="false">
        {expanded ? (
          <path d="M8 3v5H3m9 9v-5h5m0-4h-5V3M3 12h5v5" />
        ) : (
          <path d="M3 7V3h4m6 0h4v4m0 6v4h-4m-6 0H3v-4" />
        )}
      </svg>
    </button>
  );
}

// The Design and Mesh views keep their controls in a section below the motor;
// its height can be dragged between these limits.
const VIEWPORT_DOCK_DEFAULT_HEIGHT = 64;
// With the Solve page's view tabs on a strip above the controls.
const VIEWPORT_DOCK_DEFAULT_HEIGHT_WITH_STRIP = 104;
// Design's section is never shorter than its tallest tab at full width: the
// view tabs over the three rows of controls that 2D and 3D have. Materials has
// one row and Layout none, and a fit that follows only the tabs already opened
// forgets them whenever the width changes, so the canvas edge moved from tab to
// tab. Solve keeps the same floor in styles.css (--solve-dock-height).
const VIEWPORT_DOCK_DESIGN_HEIGHT = 186;
const VIEWPORT_DOCK_MIN_HEIGHT = 48;
const VIEWPORT_DOCK_MAX_FRACTION = 0.45;
const VIEWPORT_DOCK_STEP = 16;

/** The mesh edges while the field is solved: light orange, so the pulsing mesh reads as warm. */
const SOLVING_MESH_EDGE_COLOR = 'rgba(253, 186, 116, 0.6)';

function ViewportChrome({
  config,
  designName = null,
  materials,
  geometry,
  mesh,
  mode,
  stale,
  previewFailed = false,
  busy,
  showConfigurationLabel = true,
  enableDesignIntro = true,
  show3dInset = false,
  magnifierSlot = null,
  isExpanded = false,
  onExpandToggle,
  selectedComponent = null,
  highlightComponentKind = null,
  onComponentSelect,
  meshDisplayMode = 'geometry',
  showMeshEdges = true,
  meshQualitySummary,
  focusedMeshElementIndex = null,
  onMeshDisplayModeChange,
  onShowMeshEdgesChange,
  onFocusedMeshElementChange,
  dockStrip,
  solveRotorAngleDeg = null,
  solveRotorCaption = null,
  solvePulse = false,
  partialDesign = false,
}: Pick<CoilEmWorkspaceProps, 'config' | 'designName' | 'materials' | 'geometry' | 'mesh' | 'geometryStale' | 'busy' | 'meshElements' | 'meshQuality'> & {
  /** While a solve sweeps: the rotor turn to draw in place of the preview's own, and a line saying what it is. */
  solveRotorAngleDeg?: number | null;
  solveRotorCaption?: string | null;
  /** While the field is being solved: a slow glow on the 2D view. */
  solvePulse?: boolean;
  /** A solved field to show in place of the drawing while the rest of the sweep runs. */
  /** Shown on a strip at the top of the bottom section (the Solve page's view tabs). */
  dockStrip?: ReactNode;
  mode: 'geometry' | 'mesh';
  stale: boolean;
  /** A rejected update is explained in Design Health, not an ongoing preview. */
  previewFailed?: boolean;
  showConfigurationLabel?: boolean;
  enableDesignIntro?: boolean;
  /** A small live 3D view in the corner of the 2D view; clicking it opens the 3D view. */
  show3dInset?: boolean;
  partialDesign?: boolean;
  magnifierSlot?: HTMLElement | null;
  isExpanded?: boolean;
  onExpandToggle?: () => void;
  selectedComponent?: PublicMotorComponentSelection | null;
  highlightComponentKind?: PublicMotorComponentKind | null;
  onComponentSelect?: (component: PublicMotorComponentSelection | null) => void;
  meshDisplayMode?: PublicMeshDisplayMode;
  showMeshEdges?: boolean;
  meshQualitySummary?: PublicMeshQualitySummary;
  focusedMeshElementIndex?: number | null;
  onMeshDisplayModeChange?: (mode: PublicMeshDisplayMode) => void;
  onShowMeshEdgesChange?: (show: boolean) => void;
  onFocusedMeshElementChange?: (elementIndex: number | null) => void;
}) {
  const entry = useContext(NewDesignEntryContext);
  const enteredCounts = entry ? [hasEntry(entry, 'rotor', 'Pole Count') ? `${config.rotor.pole_count}p` : '', hasEntry(entry, 'stator', 'Slot Count') ? `${config.stator.slot_count}s` : ''].filter(Boolean).join('/') : '';
  const fieldFocus = useContext(DesignFieldFocusContext)?.field;
  const editingDimension = fieldFocus && (!entry || hasEntry(entry, fieldFocus.section, fieldFocus.label)
    || entry.requirements[entryKey(fieldFocus.section, fieldFocus.label)]?.required === false
    || fieldFocus.section === 'rotor' && Boolean(geometry?.metadata?.diagnostic_rotor))
    // An outrunner's yoke stands on its hub: until the Hub Bore is entered there is nothing to measure it from.
    && !(entry && config.rotor_layout === 'outer' && fieldFocus.label === 'Yoke Thickness' && !hasEntry(entry, 'stator', 'Hub Bore (ID)'))
    ? designFieldDimension(fieldFocus.section, fieldFocus.label) : null;
  const configurationLabel = entry
    ? !entry.ready ? 'New Design' : `${entry.topology}${enteredCounts ? ` ${enteredCounts}` : ''}`
    : `${config.topology} ${config.rotor.pole_count}p/${config.stator.slot_count}s`;
  const constructionPrompt = entry && !entry.layout ? 'Choose Inrunner or Outrunner to begin.'
    : entry && !entry.topology ? 'Choose SPM or IPM.' : entry && !entry.ready ? 'Choose the IPM rotor layout.'
    : config.rotor_layout === 'outer' ? 'Enter the rotor outer diameter to start the drawing.'
    : 'Enter the stator outer diameter to start the drawing.';
  const designIntroEnabled = enableDesignIntro && mode === 'geometry';
  // The intro plays when a motor is first opened. Coming back to Design from
  // Solve or Results resumes the view that was left (designViewMemory).
  const [resumeDesignView] = useState(() => designIntroEnabled && designViewMemory.introPlayed);
  // The 2D view carries a small live 3D view, so a motor opens straight on 2D
  // unless the 3D-to-2D intro is switched back on.
  const playDesignIntro = DESIGN_INTRO_PLAYS && designIntroEnabled && !resumeDesignView;
  const [viewportMode, setViewportMode] = useState<PublicViewportMode>(() => {
    if (!designIntroEnabled || (!playDesignIntro && !resumeDesignView)) return '2d';
    return resumeDesignView ? designViewMemory.view as PublicViewportMode : '3d';
  });
  const [introProgress, setIntroProgress] = useState(() => (playDesignIntro ? 0 : 1));
  const [canvasLayer, setCanvasLayer] = useState<PublicCanvasLayer>(() => (
    resumeDesignView ? designViewMemory.layer as PublicCanvasLayer : 'none'
  ));
  // Dims, Slots, Tooth and Winding are labels over the motor, each on or off by itself.
  const [overlays, setOverlays] = useState<PublicCanvasOverlays>(() => (
    resumeDesignView ? designViewMemory.overlays : NO_CANVAS_OVERLAYS
  ));
  const toggleOverlay = (overlay: keyof PublicCanvasOverlays) => setOverlays((current) => ({ ...current, [overlay]: !current[overlay] }));
  // Each stator tooth's N / S pole as the rotor turns; its own toggle, so it
  // works with or without Phases.
  const [showToothPoles, setShowToothPoles] = useState(false);
  const [meshMagnifier, setMeshMagnifier] = useState(false);
  const meshLayerMenu = useLayerMenu();
  // Where the 3D view draws its part controls: the right-hand column of the dock.
  const [dock3dSlot, setDock3dSlot] = useState<HTMLElement | null>(null);
  // The Layout view draws its own controls into the dock, as the 3D view does.
  const [dockLayoutSlot, setDockLayoutSlot] = useState<HTMLElement | null>(null);
  const [showCoilColors, setShowCoilColors] = useState(false);
  const meshMoreOn = Number(meshMagnifier) + Number(showToothPoles) + Number(showCoilColors);
  const [materialSubview, setMaterialSubview] = useState<PublicMaterialSubview>('assignment');
  const [materialTarget, setMaterialTarget] = useState<PublicMaterialTarget>('stator');
  const [previewMaterialTarget, setPreviewMaterialTarget] = useState<PublicMaterialTarget | null>(null);
  const [activeDimension, setActiveDimension] = useState<DimensionId | null>(null);
  const [hoveredDimension, setHoveredDimension] = useState<DimensionId | null>(null);
  const [isAnimating, setIsAnimating] = useState(false);
  const [animationRpm, setAnimationRpm] = useState(20);
  const [rotorAngleDeg, setRotorAngleDeg] = useState(0);
  const [explodedAmount, setExplodedAmount] = useState(0);
  const [threeResetSignal, setThreeResetSignal] = useState(0);
  const [hoveredMeshElement, setHoveredMeshElement] = useState<PublicMeshElementSelection | null>(null);
  const viewportRef = useRef<HTMLElement | null>(null);
  const bottomBarRef = useRef<HTMLDivElement | null>(null);
  // The 2D canvas puts its zoom controls in the title bar, beside fullscreen.
  const [navigationSlot, setNavigationSlot] = useState<HTMLSpanElement | null>(null);
  // The section fits its controls until it is dragged; double-click returns to fitting.
  // Design shows its own view tabs; Solve passes its strip and keeps its floor in CSS.
  const designDock = !dockStrip && mode === 'geometry';
  const [dockFitHeight, setDockFitHeight] = useState(designDock
    ? VIEWPORT_DOCK_DESIGN_HEIGHT
    : dockStrip ? VIEWPORT_DOCK_DEFAULT_HEIGHT_WITH_STRIP : VIEWPORT_DOCK_DEFAULT_HEIGHT);
  const [dockUserHeight, setDockUserHeight] = useState<number | null>(null);
  const dockFitByViewRef = useRef<{ width: number; mode: string; heights: Record<string, number> }>({ width: 0, mode: '', heights: {} });
  const dockHeight = dockUserHeight ?? dockFitHeight;
  const [dockResizing, setDockResizing] = useState(false);
  const dockDragRef = useRef<{ startY: number; startHeight: number } | null>(null);
  const maxDockHeight = useCallback(() => Math.max(
    VIEWPORT_DOCK_MIN_HEIGHT,
    Math.round((viewportRef.current?.clientHeight ?? 600) * VIEWPORT_DOCK_MAX_FRACTION),
  ), []);
  const clampDockHeight = useCallback((height: number) => (
    Math.min(maxDockHeight(), Math.max(VIEWPORT_DOCK_MIN_HEIGHT, Math.round(height)))
  ), [maxDockHeight]);
  const handleDockResizeStart = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    dockDragRef.current = { startY: event.clientY, startHeight: dockHeight };
    setDockUserHeight(dockHeight);
    setDockResizing(true);
  };
  const handleDockResizeKey = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const keyHeights: Partial<Record<string, number>> = {
      ArrowUp: dockHeight + VIEWPORT_DOCK_STEP,
      ArrowDown: dockHeight - VIEWPORT_DOCK_STEP,
      Home: VIEWPORT_DOCK_MIN_HEIGHT,
      End: maxDockHeight(),
    };
    const nextHeight = keyHeights[event.key];
    if (nextHeight === undefined) return;
    event.preventDefault();
    setDockUserHeight(clampDockHeight(nextHeight));
  };
  useEffect(() => {
    if (!dockResizing) return undefined;
    // The handle sits on the section's top edge, so dragging up makes it taller.
    const handlePointerMove = (event: PointerEvent) => {
      const drag = dockDragRef.current;
      if (drag) setDockUserHeight(clampDockHeight(drag.startHeight + drag.startY - event.clientY));
    };
    const handlePointerUp = () => {
      dockDragRef.current = null;
      setDockResizing(false);
    };
    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);
    window.addEventListener('pointercancel', handlePointerUp);
    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
      window.removeEventListener('pointercancel', handlePointerUp);
    };
  }, [clampDockHeight, dockResizing]);
  useEffect(() => {
    const bar = bottomBarRef.current;
    if (!bar || typeof ResizeObserver === 'undefined') return undefined;
    // Fit the section to its controls, however many lines they wrap onto.
    // The control groups flow as the bar's own items, so measure them, not their wrapper.
    const items = () => Array.from(bar.querySelectorAll<HTMLElement>(':scope > *, :scope > .viewport-controls > *'));
    const measure = () => {
      const style = window.getComputedStyle(bar);
      const barTop = bar.getBoundingClientRect().top;
      const contentBottom = items().reduce((bottom, item) => {
        const rect = item.getBoundingClientRect();
        return rect.height > 0 ? Math.max(bottom, rect.bottom - barTop + bar.scrollTop) : bottom;
      }, 0);
      if (contentBottom <= 0) return;
      // One height for every view tab: the section is as tall as the tallest
      // set of controls seen at this width, so switching 2D / 3D / Materials /
      // Layout swaps the controls without moving the canvas edge. A new width
      // rewraps the controls and Solve has its own tabs, so either starts over;
      // in Design the floor below holds the height until the tabs are seen again.
      const fits = dockFitByViewRef.current;
      const width = Math.round(bar.clientWidth);
      if (fits.width !== width || fits.mode !== mode) {
        fits.width = width;
        fits.mode = mode;
        fits.heights = {};
      }
      fits.heights[viewportMode] = clampDockHeight(contentBottom + parseFloat(style.paddingBottom));
      const floor = designDock ? clampDockHeight(VIEWPORT_DOCK_DESIGN_HEIGHT) : 0;
      setDockFitHeight(Math.max(floor, ...Object.values(fits.heights)));
    };
    const observer = new ResizeObserver(measure);
    observer.observe(bar);
    items().forEach((item) => observer.observe(item));
    measure();
    return () => observer.disconnect();
  }, [clampDockHeight, designDock, dockStrip, mode, viewportMode]);
  const animationFrameRef = useRef(0);
  const introAnimationFrameRef = useRef(0);
  const introCompleteRef = useRef(!playDesignIntro);
  const previousFrameRef = useRef<number | null>(null);

  const finishDesignIntro = useCallback((finalMode: PublicViewportMode) => {
    introCompleteRef.current = true;
    window.cancelAnimationFrame(introAnimationFrameRef.current);
    setIntroProgress(1);
    setViewportMode(finalMode);
  }, []);

  /**
   * Only the 2D canvas draws mesh elements; the 3D viewer always shows the solid
   * model. The mount-time state above already starts the mesh view in 2D, but
   * switching to the Mesh tab later only changes `mode` — so the mesh landed
   * behind an unchanged 3D model, complete with a triangle count in the status
   * bar, which read as "the mesh built and looks like the motor".
   */
  useEffect(() => {
    if (mode !== 'mesh') return;
    setViewportMode((current) => (current === '3d' ? '2d' : current));
  }, [mode]);

  // Remember the Design view once its intro is over. No dependency list: a
  // motor loaded while this canvas stays mounted resets the memory, and the
  // next render records again that the intro has already been seen here.
  useEffect(() => {
    if (!designIntroEnabled || !introCompleteRef.current) return;
    designViewMemory.introPlayed = true;
    designViewMemory.view = viewportMode;
    designViewMemory.layer = canvasLayer;
    designViewMemory.overlays = overlays;
  });

  useEffect(() => {
    if (!designIntroEnabled || introCompleteRef.current) return undefined;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      finishDesignIntro('2d');
      return undefined;
    }

    let startedAt: number | null = null;
    const animateIntro = (timestamp: number) => {
      startedAt ??= timestamp;
      const progress = Math.min(1, (timestamp - startedAt) / DESIGN_INTRO_DURATION_MS);
      setIntroProgress(progress);
      if (progress >= 1) {
        introCompleteRef.current = true;
        setViewportMode('2d');
        return;
      }
      introAnimationFrameRef.current = window.requestAnimationFrame(animateIntro);
    };
    introAnimationFrameRef.current = window.requestAnimationFrame(animateIntro);
    return () => window.cancelAnimationFrame(introAnimationFrameRef.current);
  }, [designIntroEnabled, finishDesignIntro]);

  useEffect(() => {
    if (!isAnimating) {
      previousFrameRef.current = null;
      return undefined;
    }
    const animate = (timestamp: number) => {
      const previous = previousFrameRef.current ?? timestamp;
      previousFrameRef.current = timestamp;
      const elapsedSeconds = Math.min((timestamp - previous) / 1_000, 0.1);
      setRotorAngleDeg((angle) => (angle + animationRpm * 6 * elapsedSeconds) % 360);
      animationFrameRef.current = window.requestAnimationFrame(animate);
    };
    animationFrameRef.current = window.requestAnimationFrame(animate);
    return () => window.cancelAnimationFrame(animationFrameRef.current);
  }, [animationRpm, isAnimating]);

  const selectViewportMode = (nextMode: PublicViewportMode) => {
    finishDesignIntro(nextMode);
    if (nextMode === 'materials') setCanvasLayer('materials');
    if (nextMode === 'layout') setCanvasLayer('windings');
    if (nextMode === 'materials' || nextMode === 'layout') setIsAnimating(false);
    if (nextMode === '2d' && (canvasLayer === 'materials' || canvasLayer === 'windings')) {
      setCanvasLayer('none');
    }
  };
  const introActive = designIntroEnabled && introProgress < 1;
  const introCrossfade = Math.max(
    0,
    Math.min(
      1,
      (introProgress - DESIGN_INTRO_CROSSFADE_START)
        / (1 - DESIGN_INTRO_CROSSFADE_START),
    ),
  );
  const introCameraProgress = Math.min(
    1,
    introProgress / DESIGN_INTRO_CROSSFADE_START,
  );

  const displayLayer: PublicCanvasLayer = viewportMode === 'materials'
    ? 'materials'
    : viewportMode === 'layout'
      ? 'windings'
      : canvasLayer;
  const showDimensionReadout = viewportMode === '2d' && overlays.dimensions;
  // Layout is no longer a recolour of the cross-section: it unrolls the winding,
  // which is the only place slot order, coil spans and parallel paths are legible.
  const showWindingLayout = viewportMode === 'layout' && mode === 'geometry';
  const showPlayback = mode === 'geometry'
    ? (viewportMode === '2d' || viewportMode === '3d')
    : mode === 'mesh';
  const showMaterialAssignment = viewportMode === 'materials'
    && materialSubview === 'assignment'
    && mode === 'geometry';
  const showMaterialBehavior = viewportMode === 'materials'
    && materialSubview === 'behavior'
    && mode === 'geometry';
  const materialHighlightKind = materialTargetKind(previewMaterialTarget ?? materialTarget);
  const effectiveHighlightKind = showMaterialAssignment
    ? materialHighlightKind
    : highlightComponentKind;
  // Keep the scene paired with the contour that produced it. Rebuilding it
  // with each keystroke and again on the preview response stalls the 2D view.
  const lastScene = useRef({ config, geometry });
  useEffect(() => {
    if (!stale) lastScene.current = { config, geometry };
  }, [config, geometry, stale]);
  const sceneConfig = stale && geometry && geometry === lastScene.current.geometry
    ? lastScene.current.config : config;
  const dimensionAnnotations = useMemo(
    () => (showDimensionReadout ? buildDimensionAnnotations(config, stale ? null : geometry ?? null) : []),
    [showDimensionReadout, config, geometry, stale],
  );
  const focusedMeshElement = useMemo<PublicMeshElementSelection | null>(() => {
    if (
      mode !== 'mesh'
      || !mesh
      || !meshQualitySummary
      || focusedMeshElementIndex === null
      || focusedMeshElementIndex < 0
      || focusedMeshElementIndex >= mesh.triangles.length
    ) return null;
    const quality = meshQualitySummary.qualities[focusedMeshElementIndex] ?? 0;
    return {
      index: focusedMeshElementIndex,
      quality,
      band: publicMeshQualityBand(quality, meshQualitySummary.threshold),
      region: mesh.regions[focusedMeshElementIndex] || 'mesh',
    };
  }, [focusedMeshElementIndex, mesh, meshQualitySummary, mode]);
  const activeMeshElement = hoveredMeshElement ?? focusedMeshElement;

  // The title bar has no regions/build-time readout: its space goes to the
  // sector navigation, zoom and fit controls.
  const primaryViewModes = mode === 'geometry' ? (
    <span className="vc-group public-primary-view-modes" role="group" aria-label="Motor view mode">
      {(['2d', '3d', 'materials', 'layout'] as const).map((viewMode) => {
        return (
          <button
            type="button"
            className={viewportMode === viewMode ? 'is-active' : ''}
            aria-label={`Show ${viewMode === '2d' ? '2D motor' : viewMode === '3d' ? '3D motor' : viewMode} view`}
            aria-pressed={viewportMode === viewMode}
            disabled={partialDesign && viewMode !== '2d'}
            title={partialDesign && viewMode !== '2d' ? 'Add the remaining motor parts first' : undefined}
            onClick={() => selectViewportMode(viewMode)}
            key={viewMode}
          >
            {viewMode === '2d' ? '2D' : viewMode === '3d' ? '3D' : viewMode === 'materials' ? 'Materials' : 'Layout'}
          </button>
        );
      })}
    </span>
  ) : null;
  // The panel's title bar holds one level of tabs: the page's own on the Solve
  // page, where Geometry is the 2D section that gets solved, and the motor view
  // tabs on Design. Its right end is the same everywhere: readout, zoom, fullscreen.
  const titleBar = dockStrip ?? primaryViewModes;

  return (
    <section
      ref={viewportRef}
      className={`viewport viewport-cad viewport-cad-grid public-motor-viewport${viewportMode === 'materials' ? ' is-materials-view' : ''}${showDimensionReadout && dimensionAnnotations.length > 0 ? ' has-dimension-readout' : ''}${showMaterialAssignment ? ' is-material-assignment' : ''}${showMaterialBehavior ? ' is-material-behavior' : ''}${dockResizing ? ' is-dock-resizing' : ''}`}
      style={{ ['--viewport-dock-height' as never]: `${dockHeight}px` }}
    >
      {showConfigurationLabel && (
        <div className="viewport-label viewport-label-cad">{configurationLabel}</div>
      )}
      {partialDesign && !geometry?.regions.length && <div className="public-viewport-message">{constructionPrompt}</div>}

      {solveRotorCaption && viewportMode !== '3d' && (
        <div className="viewport-label viewport-label-cad public-solve-rotor-caption" role="status" aria-live="off">{solveRotorCaption}</div>
      )}
      {showDimensionReadout && (
        <DimensionReadout
          annotations={dimensionAnnotations}
          activeDimension={activeDimension}
          onSelect={setActiveDimension}
          onHover={setHoveredDimension}
        />
      )}
      {(viewportMode === '3d' || introActive) && (
        <div
          className="public-viewport-stage public-viewport-stage-3d"
          style={{
            opacity: introActive ? 1 - introCrossfade : 1,
            pointerEvents: introActive && introCrossfade > 0.5 ? 'none' : 'auto',
          }}
        >
          <PublicMotor3D
            config={sceneConfig}
            designName={designName}
            geometry={geometry}
            resetSignal={threeResetSignal}
            rotorAngleDeg={rotorAngleDeg}
            plainWinding={!showCoilColors}
            showToothPoles={showToothPoles}
            showPhases={canvasLayer === 'phases'}
            overlays={overlays}
            previewRpm={animationRpm}
            controlsInDock
            dockSlot={dock3dSlot}
            explodedAmount={explodedAmount}
            introProgress={introActive ? introCameraProgress : null}
            onInteraction={() => finishDesignIntro('3d')}
            onComponentSelect={onComponentSelect}
          />
        </div>
      )}
      {(viewportMode !== '3d' || introActive) && (
        <div
          className={`public-viewport-stage public-viewport-stage-2d${solvePulse ? ' is-solving-field' : ''}`}
          style={{
            opacity: introActive ? introCrossfade : 1,
            pointerEvents: introActive && introCrossfade <= 0.5 ? 'none' : 'auto',
          }}
        >
          {showMaterialBehavior ? (
            <MaterialBehaviorView
              config={config}
              catalog={materials}
              activeTarget={materialTarget}
              onTargetChange={setMaterialTarget}
            />
          ) : showWindingLayout ? (
            <WindingLayoutView config={config} geometry={geometry ?? null} navigationSlot={navigationSlot} controlsSlot={dockLayoutSlot} />
          ) : (
            <MotorCanvas
              geometry={geometry}
              geometryStale={stale}
              mesh={mesh}
              mode={mode}
              layer={displayLayer}
              overlays={viewportMode === '2d' ? overlays : NO_CANVAS_OVERLAYS}
              rotorAngleDeg={solveRotorAngleDeg ?? rotorAngleDeg}
              windingType={config.winding.type}
              selectedComponent={selectedComponent}
              highlightComponentKind={effectiveHighlightKind}
              onComponentSelect={mode === 'geometry' ? onComponentSelect : undefined}
              config={config}
              activeDimension={showDimensionReadout ? activeDimension : null}
              editingDimension={viewportMode === '2d' && mode === 'geometry' ? editingDimension : null}
              hoveredDimension={showDimensionReadout ? hoveredDimension : null}
              onDimensionSelect={showDimensionReadout ? setActiveDimension : undefined}
              showToothPoles={viewportMode === '2d' && showToothPoles}
              previewRpm={animationRpm}
              rotorTurning={isAnimating || solveRotorAngleDeg !== null}
              meshDisplayMode={meshDisplayMode}
              showMeshEdges={showMeshEdges}
              meshEdgeColor={solvePulse ? SOLVING_MESH_EDGE_COLOR : null}
              magnifier={mode === 'mesh' && meshMagnifier}
              magnifierSlot={magnifierSlot}
              plainWinding={!showCoilColors}
              meshQualities={meshQualitySummary?.qualities}
              meshQualityThreshold={meshQualitySummary?.threshold}
              focusedMeshElementIndex={focusedMeshElementIndex}
              onMeshElementHover={mode === 'mesh' ? setHoveredMeshElement : undefined}
              onMeshElementSelect={mode === 'mesh'
                ? (element) => onFocusedMeshElementChange?.(
                  element?.index === focusedMeshElementIndex ? null : element?.index ?? null,
                )
                : undefined}
              navigationSlot={navigationSlot}
            />
          )}
        </div>
      )}
      {showMaterialAssignment && (
        <MaterialAssignmentStrip
          config={config}
          activeTarget={materialTarget}
          previewTarget={previewMaterialTarget}
          onTargetChange={setMaterialTarget}
          onPreviewTargetChange={setPreviewMaterialTarget}
        />
      )}
      {introActive && (
        <div className="public-design-intro-status" aria-live="polite">
          <span style={{ transform: `scaleX(${Math.max(0.04, introProgress)})` }} />
          <strong>{introCrossfade > 0 ? 'Cross-section' : '3D assembly'}</strong>
          <em>{introCrossfade > 0 ? 'Opening the engineering view' : 'Turning to the front plane'}</em>
        </div>
      )}
      {show3dInset && !partialDesign && viewportMode === '2d' && mode === 'geometry' && !introActive && geometry && (
        <div className="public-viewport-3d-inset">
          <div className="public-viewport-3d-inset-scene" aria-hidden="true">
            <PublicMotor3D
              config={sceneConfig}
              designName={designName}
              geometry={geometry}
              resetSignal={threeResetSignal}
              rotorAngleDeg={rotorAngleDeg}
              plainWinding={!showCoilColors}
              showToothPoles={showToothPoles}
              showPhases={canvasLayer === 'phases'}
              explodedAmount={0}
              introProgress={null}
            />
          </div>
          <button type="button" aria-label="Open the 3D view" title="Open the 3D view" onClick={() => selectViewportMode('3d')}>
            <span>3D</span>
          </button>
        </div>
      )}
      {!geometry && mode === 'geometry' && viewportMode !== '3d' && <div className="public-viewport-message">Start the local backend to load geometry.</div>}
      {!mesh && mode === 'mesh' && viewportMode === '2d' && <div className="public-viewport-message">Generate the mesh to inspect its elements.</div>}
      {mode === 'geometry' && stale && !previewFailed && viewportMode !== '3d' && !shoeOverhangLimitNotice(config) && <div className="viewport-preview-note">Updating preview…</div>}
      {busy === 'mesh' && <div className="public-canvas-progress"><span>Meshing…</span><i /></div>}
      {/* The floating layout card is gone: WindingLayoutView states the same slots,
          poles, type, turns and paths in its own header, and the card sat on top of
          the chips row. Its phase legend moved into that header instead. */}
      {selectedComponent && viewportMode !== 'materials' && (
        <div className="public-component-canvas-label" aria-live="polite">
          <i aria-hidden="true" />
          <strong>{selectedComponent.label}</strong>
          <span>
            {selectedComponent.kind === 'stator'
              ? steelDisplayName(config, config.materials.stator_steel)
              : selectedComponent.kind === 'rotor'
                ? steelDisplayName(config, config.materials.rotor_steel)
                : selectedComponent.kind === 'magnet'
                  ? config.materials.magnet_grade
                  : selectedComponent.kind === 'winding' || selectedComponent.kind === 'harness'
                    ? config.materials.conductor
                    : selectedComponent.kind === 'airgap'
                      ? 'Air'
                      : selectedComponent.role}
          </span>
        </div>
      )}
      {mode === 'mesh' && meshQualitySummary && meshDisplayMode !== 'geometry' && (
        <div className="public-mesh-quality-legend" aria-label="Mesh element quality legend">
          <div className="public-quality-legend-heading">
            <strong>Element quality</strong>
            <span className="public-quality-help">
              <button
                type="button"
                aria-label="What does element quality mean?"
                aria-describedby="public-mesh-quality-tooltip"
              >
                ?
              </button>
              <span className="public-quality-tooltip" id="public-mesh-quality-tooltip" role="tooltip">
                <strong>Triangle shape, not accuracy</strong>
                <span
                  className="public-quality-shape-scale"
                  role="img"
                  aria-label="Element quality ranges from 1 for an ideal equilateral triangle to 0 for a collapsed triangle whose points form a straight line."
                >
                  <span className="public-quality-shape-sample is-ideal">
                    <svg viewBox="0 0 56 42" aria-hidden="true">
                      <polygon points="28,4 51,38 5,38" />
                      <circle cx="28" cy="4" r="2.5" />
                      <circle cx="51" cy="38" r="2.5" />
                      <circle cx="5" cy="38" r="2.5" />
                    </svg>
                    <span><b>1</b> · ideal</span>
                  </span>
                  <span className="public-quality-shape-arrow" aria-hidden="true">→</span>
                  <span className="public-quality-shape-sample is-collapsed">
                    <svg viewBox="0 0 56 42" aria-hidden="true">
                      <line x1="5" y1="22" x2="51" y2="22" />
                      <circle cx="5" cy="22" r="2.5" />
                      <circle cx="28" cy="22" r="2.5" />
                      <circle cx="51" cy="22" r="2.5" />
                    </svg>
                    <span><b>0</b> · collapsed</span>
                  </span>
                </span>
                <span>The minimum is the worst element. The mesh passes when every element stays above the solver requirement.</span>
                <em>Marginal elements can solve, but inspect them. Result accuracy also depends on element size, local refinement, and mesh convergence.</em>
              </span>
            </span>
          </div>
          <span><i className="good" />Good <em>≥ 0.30</em></span>
          <span><i className="acceptable" />Acceptable <em>0.10–0.30</em></span>
          <span><i className="marginal" />Marginal <em>{meshQualitySummary.threshold.toFixed(3)}–0.10</em></span>
          <span><i className="failing" />Failing <em>&lt; {meshQualitySummary.threshold.toFixed(3)}</em></span>
        </div>
      )}
      {mode === 'mesh' && activeMeshElement && meshDisplayMode !== 'geometry' && (
        <div className={`public-mesh-element-card ${activeMeshElement.band}`} aria-live="polite">
          <span>{activeMeshElement.band} element</span>
          <strong>#{activeMeshElement.index + 1} · {activeMeshElement.quality.toFixed(3)}</strong>
          <small>{activeMeshElement.region.replace(/[_-]+/g, ' ')}</small>
        </div>
      )}
      {/* Legends are read, not clicked, so they sit in the canvas's top-right
          corner as the field view's do, and the panel below holds controls only. */}
      {viewportMode === '2d' && mode === 'geometry' && (
        <div className="public-winding-key public-canvas-legend" aria-label="Winding phase and current direction legend">
          <span><i className="phase-a" />A</span>
          <span><i className="phase-b" />B</span>
          <span><i className="phase-c" />C</span>
          <span className="direction-key">⊙ out · ⊗ in</span>
        </div>
      )}
      <div
        className="viewport-dock-resize"
        role="separator"
        aria-label="Resize the motor view controls"
        aria-orientation="horizontal"
        aria-valuemin={VIEWPORT_DOCK_MIN_HEIGHT}
        aria-valuemax={maxDockHeight()}
        aria-valuenow={dockHeight}
        tabIndex={0}
        title="Drag to resize the controls"
        onDoubleClick={() => setDockUserHeight(null)}
        onKeyDown={handleDockResizeKey}
        onPointerDown={handleDockResizeStart}
      />
      <div ref={bottomBarRef} className={`viewport-bottom-bar${titleBar ? ' has-dock-strip' : ''}`}>
        {titleBar && (
          <div className="public-dock-strip">
            {titleBar}
            <div className="public-dock-strip-end">
              <span className="public-dock-nav-slot" ref={setNavigationSlot} />
              {viewportMode === '3d' && (
                <button type="button" className="public-dock-reset-view" onClick={() => setThreeResetSignal((value) => value + 1)}>Reset view</button>
              )}
              {onExpandToggle && <ViewportExpandButton expanded={isExpanded} inline onToggle={onExpandToggle} />}
            </div>
          </div>
        )}
        <div className={`viewport-controls viewport-controls-cad${viewportMode === '3d' && mode === 'geometry' ? ' is-3d' : ''}`} aria-label="Motor view and overlay controls">
          {/* Each group has a small label and one of two shapes: a segmented
              control picks one way to draw the view, a dot toggle switches a
              layer on or off on its own. Tabs in the title bar pick the view. */}
          {mode === 'mesh' && (
            <span className="vc-group public-mesh-inspection-controls" role="group" aria-label="Mesh inspection controls">
              <span className="public-dock-group-label" aria-hidden="true">Color by</span>
              <span className="public-dock-segmented">
                <button
                  type="button"
                  aria-pressed={meshDisplayMode === 'geometry'}
                  title="Color each element by its region"
                  onClick={() => onMeshDisplayModeChange?.('geometry')}
                >
                  Regions
                </button>
                <button
                  type="button"
                  aria-pressed={meshDisplayMode === 'quality'}
                  title="Quality heatmap: color each element by its shape quality"
                  onClick={() => onMeshDisplayModeChange?.('quality')}
                >
                  Quality
                </button>
                <button
                  type="button"
                  aria-pressed={meshDisplayMode === 'problems'}
                  disabled={!meshQualitySummary?.weakElementIndices.length}
                  onClick={() => {
                    onMeshDisplayModeChange?.('problems');
                    onFocusedMeshElementChange?.(meshQualitySummary?.weakElementIndices[0] ?? null);
                  }}
                >
                  Weak elements{meshQualitySummary ? ` ${meshQualitySummary.weakElementIndices.length}` : ''}
                </button>
              </span>
            </span>
          )}
          {mode === 'mesh' && <span className="public-dock-row-break" aria-hidden="true" />}
          {mode === 'mesh' && (
            <span className="vc-group public-view-modes" role="group" aria-label="Mesh overlays">
              <span className="public-dock-group-label" aria-hidden="true">Overlay</span>
              <span className="public-dock-segmented">
                {([
                  ['slots', 'Slots', 'slot numbers'],
                  ['teeth', 'Tooth', 'tooth numbers'],
                  ['windings', 'Winding', 'winding labels'],
                ] as Array<[keyof PublicCanvasOverlays, string, string]>).map(([overlay, label, what]) => {
                  const pressed = meshDisplayMode === 'geometry' && overlays[overlay];
                  return (
                    <button
                      type="button"
                      aria-pressed={pressed}
                      disabled={meshDisplayMode !== 'geometry'}
                      title={meshDisplayMode !== 'geometry' ? 'Overlays show with the Regions colouring' : `${pressed ? 'Hide' : 'Show'} the ${what} over the mesh`}
                      onClick={() => toggleOverlay(overlay)}
                      key={overlay}
                    >
                      {label}
                    </button>
                  );
                })}
              </span>
            </span>
          )}
          {mode === 'mesh' && (
            // The on/off layers wait in More, as on the Field tab, so the dock keeps to three rows at any width.
            <details
              className="public-field-layer-menu public-dock-more"
              {...meshLayerMenu}
            >
              <summary>More{meshMoreOn > 0 && <em>{meshMoreOn} on</em>}</summary>
              <div className="public-field-layer-controls" role="group" aria-label="More mesh layers">
                <button type="button" aria-pressed={meshMagnifier} title="Show an enlarged view of the area under the pointer" onClick={() => setMeshMagnifier((value) => !value)}><i aria-hidden="true" />Magnifier</button>
                <button type="button" aria-pressed={showToothPoles} title="Show each stator tooth's N / S pole as the rotor turns" onClick={() => setShowToothPoles((shown) => !shown)}><i aria-hidden="true" />Tooth poles</button>
                <button type="button" aria-pressed={showCoilColors} title="Color each coil by its phase; off draws them all in one plain color" onClick={() => setShowCoilColors((shown) => !shown)}><i aria-hidden="true" />Coil colors</button>
              </div>
            </details>
          )}
          {viewportMode === 'materials' && mode === 'geometry' && (
            <span className="vc-group public-material-subview-controls" role="group" aria-label="Materials view mode">
              <span className="public-dock-group-label" aria-hidden="true">Show</span>
              <span className="public-dock-segmented">
                {([
                  ['assignment', 'Assignment'],
                  ['behavior', 'Behavior'],
                ] as Array<[PublicMaterialSubview, string]>).map(([value, label]) => (
                  <button
                    type="button"
                    aria-pressed={materialSubview === value}
                    onClick={() => setMaterialSubview(value)}
                    key={value}
                  >
                    {label}
                  </button>
                ))}
              </span>
            </span>
          )}
          {/* Layout: Highlight, Show and the picked coil, with the winding's numbers
              beside them, which the Layout view draws into the slot (WindingLayoutDock). */}
          {showWindingLayout && <span className="public-dock-layout-slot" ref={setDockLayoutSlot} />}
          {(viewportMode === '2d' || viewportMode === '3d') && mode === 'geometry' && (
            <span className="vc-group public-view-modes" role="group" aria-label="Display layers">
              <span className="public-dock-group-label" aria-hidden="true">Overlay</span>
              <span className="public-dock-segmented">
                {([
                  ['dimensions', 'Dims', 'dimensions'],
                  ['slots', 'Slots', 'slot numbers'],
                  ['teeth', 'Tooth', 'tooth numbers'],
                  ['windings', 'Winding', 'winding labels (A+, A-)'],
                ] as Array<[keyof PublicCanvasOverlays, string, string]>).filter(([overlay]) => (
                  // The 3D view carries the number chips, not the dimension lines.
                  viewportMode === '2d' || overlay !== 'dimensions'
                )).map(([overlay, label, what]) => (
                  // Each overlay is on or off by itself; none pressed is the bare cross-section.
                  <button
                    type="button"
                    aria-pressed={overlays[overlay]}
                    disabled={partialDesign && overlay === 'dimensions'}
                    title={`${overlays[overlay] ? 'Hide' : 'Show'} the ${what}`}
                    onClick={() => toggleOverlay(overlay)}
                    key={overlay}
                  >
                    {label}
                  </button>
                ))}
              </span>
            </span>
          )}
          {/* Three rows on every tab, so the motor never moves between them:
              what is drawn, what is shown over it, and the transport. */}
          {(viewportMode === '2d' || viewportMode === '3d') && mode === 'geometry' && <span className="public-dock-row-break" aria-hidden="true" />}
          {(viewportMode === '2d' || viewportMode === '3d') && mode === 'geometry' && (
            <span className="vc-group public-view-toggles" role="group" aria-label="Display toggles">
              <span className="public-dock-group-label" aria-hidden="true">Show</span>
              {/* Phases only means something while the rotor turns: it shades the
                  coils by each phase's current, so it sits with the preview
                  rather than among the label overlays. */}
              {mode === 'geometry' && (
                <button
                  type="button"
                  className="public-dock-toggle"
                  aria-pressed={canvasLayer === 'phases'}
                  title={canvasLayer === 'phases' ? 'Stop shading the winding by phase current' : 'Shade the winding by phase current as the rotor turns'}
                  onClick={() => {
                    // Phases brings the coil colours on with it; Coil colors can then be turned off again for copper coils.
                    if (canvasLayer !== 'phases') setShowCoilColors(true);
                    setCanvasLayer((current) => (current === 'phases' ? 'none' : 'phases'));
                  }}
                >
                  Phases
                </button>
              )}
              {mode === 'geometry' && (
                <button
                  type="button"
                  className="public-dock-toggle"
                  aria-pressed={showToothPoles}
                  title={showToothPoles ? 'Hide the stator teeth\'s N / S poles' : 'Show each stator tooth\'s N / S pole as the rotor turns'}
                  onClick={() => setShowToothPoles((shown) => !shown)}
                >
                  Tooth poles
                </button>
              )}
              {mode === 'geometry' && (
                <button
                  type="button"
                  className="public-dock-toggle"
                  aria-pressed={showCoilColors}
                  title={showCoilColors ? 'Draw every coil in one plain color, to follow the N / S fields' : 'Color each coil by its phase'}
                  onClick={() => setShowCoilColors((shown) => !shown)}
                >
                  Coil colors
                </button>
              )}
            </span>
          )}
          {/* 3D only, in a right-hand column beside Overlay, Show and Spin: Explode here, then the
              peel slider and the part list, which the 3D view draws into the slot (PublicMotor3D). */}
          {viewportMode === '3d' && mode === 'geometry' && <span className="public-dock-3d-slot" ref={setDock3dSlot} />}
          {viewportMode === '3d' && (
            <span className="vc-group public-explode-controls" role="group" aria-label="Exploded view">
              <span className="public-dock-group-label" aria-hidden="true">Explode</span>
              <button
                type="button"
                className="public-dock-toggle"
                aria-pressed={explodedAmount > 0.04}
                title={explodedAmount > 0.04 ? 'Assemble the motor' : 'Explode the motor into its parts'}
                onClick={() => setExplodedAmount((value) => (value > 0.04 ? 0 : 1))}
              >
                Exploded
              </button>
              <input
                type="range"
                min="0"
                max="100"
                step="1"
                value={Math.round(explodedAmount * 100)}
                aria-label="Exploded view amount"
                title={`Exploded view: ${Math.round(explodedAmount * 100)}%`}
                onChange={(event) => setExplodedAmount(Number(event.target.value) / 100)}
              />
              <output aria-live="polite">{Math.round(explodedAmount * 100)}%</output>
            </span>
          )}
          {/* The rotor preview uses the field playback's transport: the same
              play button and the same speed field. */}
          {/* Spin always starts its own line, so it sits in the same place on
              the 2D and 3D tabs and its label lines up under the one above. */}
          {showPlayback && <span className="public-dock-row-break" aria-hidden="true" />}
          {showPlayback && (
            <span className="vc-group public-preview-transport" role="group" aria-label="Rotor preview">
              <span className="public-dock-group-label" aria-hidden="true">Spin</span>
              <button type="button" className="public-field-transport-play" aria-label={isAnimating ? 'Pause preview' : 'Play preview'} onClick={() => setIsAnimating((value) => !value)}>{isAnimating ? 'Ⅱ' : '▶'}</button>
              <button type="button" className="public-field-transport-play" aria-label="Stop and reset preview" onClick={() => { setIsAnimating(false); setRotorAngleDeg(0); }}>■</button>
              <RpmField
                value={animationRpm}
                min={0.1}
                max={100}
                label="Speed"
                ariaLabel="Preview speed (RPM)"
                title="Preview speed — not the solve operating point. Type 0.1 to 100 or use the arrows (tenths below 1 RPM); Shift+arrow steps by 10."
                onChange={setAnimationRpm}
              />
            </span>
          )}
        </div>
      </div>
    </section>
  );
}

function currentGeometryWarnings(
  geometry: GeometryPreview | null,
  geometryStale: boolean,
): string[] {
  if (geometryStale || !Array.isArray(geometry?.metadata?.geometry_warnings)) return [];
  return (geometry.metadata.geometry_warnings as unknown[]).filter(
    (entry): entry is string => typeof entry === 'string',
  );
}

interface ToothWidthAdvisory {
  severity: 'info' | 'warning';
  kind: 'bore_tooth' | 'tooth_shoe_shoulder';
  relativeNarrowing: number;
}

function currentToothWidthAdvisory(
  geometry: GeometryPreview | null,
  geometryStale: boolean,
): ToothWidthAdvisory | null {
  if (geometryStale || !geometry?.metadata) return null;
  const raw = geometry.metadata.tooth_width_advisory;
  if (!raw || typeof raw !== 'object') return null;
  const value = raw as Record<string, unknown>;
  if (
    (value.severity !== 'info' && value.severity !== 'warning')
    || (value.kind !== 'bore_tooth' && value.kind !== 'tooth_shoe_shoulder')
    || typeof value.relative_narrowing !== 'number'
    || !Number.isFinite(value.relative_narrowing)
  ) return null;
  return {
    severity: value.severity,
    kind: value.kind,
    relativeNarrowing: value.relative_narrowing,
  };
}

const QUALIFICATION_DOCS_URL = 'https://github.com/coilemdev/coilem/blob/main/docs/VALIDATION.md#qualification-status';
const QUALIFICATION_LABELS: Record<PublicQualification['status'], string> = {
  qualified: 'Qualified',
  experimental: 'Experimental',
  unsupported: 'Unsupported',
};

// The first sentence of BUILD_NOT_PUBLICLY_QUALIFIED_REASON in backend/qualification.py,
// and the wording stored in runs saved before it. Recognizing both needs no saved-run migration.
const BUILD_NOT_PUBLICLY_QUALIFIED_PREFIXES = [
  "The public benchmark record does not cover this build's physics.",
  "This build's physics do not match the measured benchmark basis.",
];

/** True when the status describes this build's benchmark record, not the design. The app then shows no
 * label: Results and Design Health link to the benchmarks instead. */
function aboutTheBuildOnly(qualification: PublicQualification): boolean {
  return qualification.status === 'experimental'
    && BUILD_NOT_PUBLICLY_QUALIFIED_PREFIXES.some((prefix) => qualification.reason.startsWith(prefix));
}

function qualificationLabel(qualification: PublicQualification, suffix = ''): string {
  return `${QUALIFICATION_LABELS[qualification.status]}${suffix}`;
}

/** The backend's qualification of a design (backend/qualification.py), read
 * defensively because previews, validations and old saved runs may lack it. */
function readQualification(value: unknown): PublicQualification | null {
  if (!value || typeof value !== 'object') return null;
  const raw = value as Record<string, unknown>;
  if (raw.status !== 'qualified' && raw.status !== 'experimental' && raw.status !== 'unsupported') return null;
  if (typeof raw.reason !== 'string') return null;
  const caveats = Array.isArray(raw.caveats) ? raw.caveats.filter((caveat): caveat is string => typeof caveat === 'string') : [];
  return { status: raw.status, reason: raw.reason, caveats };
}

function qualificationForDisplay(qualification: PublicQualification | null, config: MotorConfig): PublicQualification | null {
  if (qualification && aboutTheBuildOnly(qualification)) return null;
  if (qualification?.status === 'experimental' && config.stator.slot_shape && config.stator.slot_shape !== 'parallel_tooth') {
    const slot = config.stator.slot_shape === 'constant_width_tooth' ? 'Parallel teeth'
      : config.stator.slot_shape === 'parallel_slot' ? 'Parallel slots' : 'Round-bottom slots';
    const magnet = config.rotor.magnet_shape;
    const also = magnet === 'bread_loaf' ? ' and bread-loaf magnets' : magnet === 'rectangular' ? ' and rectangular magnets'
      : config.rotor.magnet_mounting === 'inset' ? ' and inset magnets' : '';
    const radial = config.rotor.magnetization === 'radial' ? ' and radial magnetization' : '';
    return { ...qualification, reason: `Experimental geometry · ${slot}${also}${radial}` };
  }
  if (qualification?.status === 'experimental' && config.topology === 'SPM'
      && qualification.reason.startsWith('Experimental geometry: ') && config.rotor.magnetization === 'radial') {
    const what = config.rotor.magnet_mounting === 'inset' ? 'Inset magnets and radial magnetization are' : 'Radial magnetization is';
    return { ...qualification, reason: `${what} experimental. Results still need validation.` };
  }
  if (qualification?.status === 'experimental' && config.topology === 'SPM'
      && qualification.reason.startsWith('Experimental geometry: ') && config.rotor.magnet_mounting === 'inset') {
    return { ...qualification, reason: 'Inset magnets are experimental. Results still need validation.' };
  }
  if (qualification?.status === 'experimental' && config.topology === 'SPM'
      && qualification.reason.startsWith('Experimental geometry: ') && config.rotor.magnet_shape) {
    const name = config.rotor.magnet_shape === 'bread_loaf' ? 'Bread-loaf' : 'Rectangular';
    return { ...qualification, reason: `${name} surface magnets are experimental. Loss estimates still need validation.` };
  }
  if (qualification?.status === 'experimental' && config.topology === 'IPM' && config.rotor.ipm_topology === 'v_shape') {
    return { status: qualification.status, reason: 'Qualification Pending', caveats: [] };
  }
  return qualification;
}

/** Status, reason and caveats, so experimental results never look qualified. */
function QualificationNote({ qualification }: { qualification: PublicQualification }) {
  return (
    <div className={`public-qualification-note is-${qualification.status}`} role="note" aria-label="Benchmark qualification">
      <span className="public-qualification-badge">{qualificationLabel(qualification)}</span>
      <div>
        <span>{qualification.reason}</span>
        {qualification.caveats.map((caveat) => <span key={caveat}>{caveat}</span>)}
        <a href={QUALIFICATION_DOCS_URL} target="_blank" rel="noreferrer">How designs are qualified</a>
      </div>
    </div>
  );
}

/** The same status, reason and caveats as QualificationNote, as a Solve-page
 * tag. Experimental and Unsupported keep the warning tone (#110). */
function QualificationTag({ qualification }: { qualification: PublicQualification }) {
  return (
    <StatusTag
      tone={qualification.status === 'qualified' ? 'good' : 'warning'}
      label={qualificationLabel(qualification)}
      align="end"
      role="note"
      ariaLabel="Benchmark qualification"
    >
      <span>{qualification.reason}</span>
      {qualification.caveats.map((caveat) => <span key={caveat}>{caveat}</span>)}
      <a href={QUALIFICATION_DOCS_URL} target="_blank" rel="noreferrer">How designs are qualified</a>
    </StatusTag>
  );
}

type DesignHealthSeverity = 'positive' | 'info' | 'warning' | 'error';

interface DesignHealthIssue {
  severity: DesignHealthSeverity;
  title: string;
  copy: string;
}

/** One home for design messages that are not attached to a parameter field. */
function HealthAttention({ issues }: { issues: DesignHealthIssue[] }) {
  if (!issues.length) return null;
  return <section className="public-health-attention" aria-label="Need attention">
    {issues.map((issue) => <div className={`design-health-issue severity-${issue.severity}`} key={`${issue.title}:${issue.copy}`}
      role={issue.severity === 'error' ? 'alert' : 'status'}>
      <span className="design-health-issue-icon"><StatusGlyph tone={issue.severity === 'error' ? 'error' : 'warning'} /><span className="public-visually-hidden">{issue.severity === 'error' ? 'Error' : 'Warning'}</span></span>
      <span className="design-health-issue-body"><span className="design-health-issue-title">{issue.title}</span><span className="design-health-issue-copy">{issue.copy}</span></span>
    </div>)}
  </section>;
}

function HealthPanel({
  config,
  error,
  geometry,
  mesh,
  geometryStale,
  blankDesign = false,
  newDesignParts = null,
  collapsed = false,
  onCollapsedChange,
  errorTitle = 'Design needs attention',
  geometryLimitNotice = null,
}: Pick<CoilEmWorkspaceProps, 'config' | 'error' | 'geometry' | 'mesh' | 'geometryStale' | 'blankDesign' | 'newDesignParts'> & {
  /** Folded to a strip that keeps the status, to give the motor view the room. */
  collapsed?: boolean;
  onCollapsedChange?: (collapsed: boolean) => void;
  errorTitle?: string;
  geometryLimitNotice?: string | null;
}) {
  const entry = useContext(NewDesignEntryContext);
  const reference = publishedReference(config);
  const collapseButton = onCollapsedChange ? (
    <button
      type="button"
      className="design-health-collapse"
      aria-expanded="true"
      aria-label="Collapse design health"
      title="Collapse design health"
      onClick={() => onCollapsedChange(true)}
    >
      ›
    </button>
  ) : null;
  const collapsedStrip = (tone: 'good' | 'warning' | 'error' | 'updating', icon: string, label: string) => (
    <aside className={`design-health-panel is-collapsed tone-${tone}`}>
      <button
        type="button"
        className="design-health-expand"
        aria-expanded="false"
        aria-label={`Show design health: ${label}`}
        title={`Show design health · ${label}`}
        onClick={() => onCollapsedChange?.(false)}
      >
        <span className="public-health-status-icon" aria-hidden="true">{icon}</span>
        <span className="design-health-expand-label">Design health</span>
      </button>
    </aside>
  );
  const toothConfigured = !entry || hasEntry(entry, 'advanced', 'Tooth Profile');
  const geometryWarnings = currentGeometryWarnings(geometry, geometryStale)
    .filter(warning => !warning.startsWith('Experimental geometry: ') || !geometry?.metadata.qualification)
    .filter((warning) => toothConfigured || !/tooth|shoulder/i.test(warning));
  const currentErrorTitle = errorTitle === 'Design needs attention' && error ? designErrorTitle(error) : errorTitle;
  const seatWarning = magnetSeatGuide(config, entry?.fields)?.warning;
  const currentIssues: DesignHealthIssue[] = [
    ...(error ? [{ severity: 'error' as const, title: currentErrorTitle, copy: error }] : []),
    ...(geometryLimitNotice ? [{ severity: 'warning' as const, title: 'Shoe Overhang needs attention', copy: geometryLimitNotice }] : []),
    ...(seatWarning ? [{ severity: 'warning' as const, title: 'Magnet Seat needs review', copy: seatWarning }] : []),
    // Do not stack downstream winding errors on a faulty geometry field, or
    // report a winding made from a pole count the user has not chosen yet.
    ...(!geometryStale && (!error || geometry?.metadata?.diagnostic_only) && (!entry || hasEntry(entry, 'rotor', 'Pole Count')) ? geometry?.validation_errors.map((issue) => {
      const copy = designErrorText({ error_code: String(issue.error_code ?? 'INVALID_GEOMETRY'), message: String(issue.message ?? 'Review the geometry.'), field: typeof issue.field === 'string' ? issue.field : null, suggestion: typeof issue.suggestion === 'string' ? issue.suggestion : null }, config);
      const control = enteredGeometryError(typeof issue.field === 'string' ? issue.field : null, copy);
      return { severity: 'error' as const, title: /winding|coil|phase|parallel|turns/i.test(`${issue.field ?? ''} ${copy}`) ? 'Winding needs attention' : control ? `${control.label} needs attention` : 'Geometry needs attention', copy };
    // A winding the user has not chosen yet is only the drawing's placeholder; the slot or
    // pole count check names the actual problem.
    }).filter((issue) => issue.copy !== error && !(entry && !hasEntry(entry, 'winding', 'Type') && issue.title === 'Winding needs attention')) ?? [] : []),
    ...[...new Set(geometryWarnings)].map((copy) => ({ severity: 'warning' as const,
      title: /mesh-sensitive/i.test(copy) ? 'Mesh convergence needs review' : /tooth-shoe shoulder/i.test(copy) ? 'Tooth-shoe shoulder needs review' : /bore tooth/i.test(copy) ? 'Bore tooth needs review' : 'Geometry needs review', copy: humanizeGeometryMessage(copy) })),
  ];
  const hasCurrentErrors = currentIssues.some((issue) => issue.severity === 'error');
  // While a design is being built, its air gap is advised on once both sides of it are drawn.
  const draftAirgap = newDesignParts?.stator && newDesignParts.magnets ? publicAirgapHealth(magneticAirgapMm(config), config.rotor_layout) : null;
  const draftIssues: DesignHealthIssue[] = [...currentIssues, ...(draftAirgap?.severity === 'warning' ? [{ ...draftAirgap,
    copy: `${draftAirgap.copy} Review the ${config.rotor_layout === 'outer' ? 'stator OD, Magnet Seat' : config.topology === 'SPM' ? 'Rotor OD, bore diameter' : 'Rotor OD and bore diameter'}${config.topology === 'SPM' ? ' and magnet thickness' : ''}. This is advice, not a limit.` }] : [])];
  const draftTone = hasCurrentErrors ? 'error' : draftIssues.length ? 'warning' : 'updating';
  if (newDesignParts && (!designPartsComplete(newDesignParts) || entry && !['stator', 'advanced', 'rotor', 'winding', 'materials'].every((section) => entrySectionComplete(entry, section)))) {
    if (collapsed) return collapsedStrip(draftTone, draftIssues.length ? '!' : '○', draftIssues.length ? 'Need attention' : 'Design in progress');
    return <aside className={`design-health-panel tone-${draftTone}`}>
      <div className="design-health-header"><div><div className="design-health-eyebrow">Design Health</div><div className="design-health-caption">The cross-section follows the parts you define.</div></div>{collapseButton}</div>
      <div className={`public-health-status-card ${draftTone}`} role="status">
        <div className="public-health-status-icon" aria-hidden="true">{draftIssues.length ? '!' : '○'}</div>
        <div><div className={`design-health-score-label tone-${draftTone}`}>{draftIssues.length ? 'Need attention' : 'Design in progress'}</div><p>{DESIGN_PARTS.filter(({ id }) => newDesignParts[id]).length} of 6 parts {geometry?.metadata?.diagnostic_rotor ? 'configured' : 'drawn'}</p></div>
      </div>
      <HealthAttention issues={draftIssues} />
      <div className="design-health-issue-list">{designPartsOrder(config.rotor_layout).map(({ id, label }) => <div className={`design-health-issue severity-${newDesignParts[id] ? 'positive' : 'info'}`} key={id}>
        <span className="design-health-issue-icon"><StatusGlyph tone={newDesignParts[id] ? 'good' : 'info'} /></span>
        <span className="design-health-issue-body"><span className="design-health-issue-title">{label}</span><span className="design-health-issue-copy">{id === 'magnets' && geometry?.metadata?.diagnostic_rotor && newDesignParts.rotor
          ? geometry.metadata.diagnostic_only ? 'Requested magnets shown · correct the highlighted geometry issues' : newDesignParts.magnets ? 'Shown in the cross-section' : 'Suggested magnets shown · finish configuring their dimensions'
          : newDesignParts[id] ? 'Shown in the cross-section' : 'Set its parameters to add it'}</span></span>
      </div>)}</div>
    </aside>;
  }
  if (blankDesign) {
    if (collapsed) return collapsedStrip('updating', '○', 'Blank design');
    return (
      <aside className="design-health-panel tone-updating">
        <div className="design-health-header">
          <div>
            <div className="design-health-eyebrow">Design Health</div>
            <div className="design-health-caption">Checks begin after the first design change.</div>
          </div>
          {collapseButton}
        </div>
        <div className="public-health-status-card updating" role="status">
          <div className="public-health-status-icon" aria-hidden="true">○</div>
          <div>
            <div className="design-health-score-label tone-updating">Blank design</div>
            <p>No geometry, mesh, or results yet.</p>
          </div>
        </div>
      </aside>
    );
  }
  const airgap = magneticAirgapMm(config);
  const airgapHealth = publicAirgapHealth(airgap, config.rotor_layout);
  const coverage = magnetPoleCoveragePct(config);
  const burialHealth = publicFlatIpmBurialHealth(config);
  const statorWidths = deriveStatorSectionWidths(config, geometryStale ? null : geometry);
  const toothWidthAdvisory = currentToothWidthAdvisory(geometry, geometryStale);
  const qualification = geometryStale ? null : qualificationForDisplay(readQualification(geometry?.metadata?.qualification), config);
  // Can it be wound: the wire against the slot, the slot mouth and the bends it has to make (windingBuild.ts).
  const windingRecord = geometryStale ? null : readWindingResistance(geometry?.metadata?.winding_resistance);
  const windingChecks = windingRecord ? windingBuildChecks({
    record: windingRecord,
    slotMouthMm: Math.max(0, config.stator.slot_opening_mm - (config.stator.tooth_shoe_enabled ? 2 * Math.max(0, config.stator.tooth_shoe_overhang_mm ?? 1.5) : 0)),
    windingType: config.winding.type,
    toothWidthMm: statorWidths.narrowestToothWidthMm,
    formedBars: Boolean(reference?.formedConductors),
  }) : [];
  const validSlots = validSlotCount(config.stator.slot_count);
  // Whether the count divides across three phases does not depend on the rest of the design.
  const balancedSlots = validSlots && config.stator.slot_count % 3 === 0;
  const issues: DesignHealthIssue[] = [
    ...currentIssues,
    airgapHealth,
    ...(burialHealth ? [burialHealth] : []),
    ...(config.geometry_reference || hasPoleCoverageEstimate(config) ? [{ severity: config.geometry_reference || coverage >= 55 && coverage <= 90 ? 'positive' : 'warning',
      title: config.geometry_reference ? 'Pinned published geometry' : coverage >= 55 && coverage <= 90 ? 'Magnet coverage is in a practical range' : 'Magnet coverage needs review',
      copy: reference ? reference.healthCopy : `${coverage}% pole coverage for the current rotor.` }] as DesignHealthIssue[] : []),
    { severity: balancedSlots ? 'positive' : 'warning', title: !validSlots ? 'Slot count is not evaluated' : balancedSlots ? 'Slot count supports three phases' : 'Slot count does not divide across three phases', copy: validSlots ? `${config.stator.slot_count} stator slots across three phases.` : 'Enter an integer from 6 through 96 before evaluating winding balance.' },
    { severity: !error && geometry && !geometryStale ? 'positive' : 'info', title: error ? 'Preview waiting for valid inputs' : geometry && !geometryStale ? 'Geometry preview is current' : 'Updating geometry preview', copy: error ? 'Correct the input errors to refresh the preview.' : geometry && !geometryStale ? `${geometry.regions.length} regions returned by the local backend.` : 'The preview will refresh after the local backend responds.' },
    // A build without a published benchmark record says nothing about this design:
    // it is shown as a note below and never counts as a warning.
    ...(qualification ? [{
      severity: qualification.status === 'qualified' ? 'positive' as const : 'warning' as const,
      title: qualificationLabel(qualification, ' motor combination'),
      copy: [qualification.reason, ...qualification.caveats].join(' '),
    }] : []),
    ...windingChecks,
    ...(mesh ? [{ severity: 'positive' as const, title: 'Mesh quality gate passed', copy: `${Number(mesh.mesh_info.num_triangles ?? mesh.triangles.length).toLocaleString()} generated triangles.` }] : []),
    ...(toothWidthAdvisory && !geometryWarnings.some((warning) => /tooth-shoe shoulder|bore tooth/i.test(warning)) ? [{
      severity: toothWidthAdvisory.severity,
      title: toothWidthAdvisory.kind === 'tooth_shoe_shoulder'
        ? toothWidthAdvisory.severity === 'warning' ? 'Tooth-shoe shoulder is much narrower' : 'Tooth-shoe shoulder is slightly narrower'
        : toothWidthAdvisory.severity === 'warning' ? 'Bore tooth is much narrower' : 'Bore tooth is slightly narrower',
      copy: toothWidthAdvisory.kind === 'tooth_shoe_shoulder'
        ? `Narrowest section ${statorWidths.narrowestToothWidthMm.toFixed(1)} mm · yoke tooth ${statorWidths.toothWidthAtYokeMm.toFixed(1)} mm (${(toothWidthAdvisory.relativeNarrowing * 100).toFixed(1)}%).`
        : `Bore ${statorWidths.boreToothWidthMm.toFixed(1)} mm · yoke ${statorWidths.toothWidthAtYokeMm.toFixed(1)} mm (${(toothWidthAdvisory.relativeNarrowing * 100).toFixed(1)}%). ${toothWidthAdvisory.severity === 'warning' ? 'Review peak tooth flux after solving.' : 'This mild taper is usually acceptable.'}`,
    }] : []),
  ];
  const positiveCount = issues.filter((issue) => issue.severity === 'positive').length;
  const infoCount = issues.filter((issue) => issue.severity === 'info').length;
  const warningCount = issues.filter((issue) => issue.severity === 'warning').length;
  const errorCount = issues.filter((issue) => issue.severity === 'error').length;
  const attentionIssues = issues.filter((issue) => issue.severity === 'error' || issue.severity === 'warning');
  const tone = errorCount > 0 ? 'error' : warningCount > 0 ? 'warning' : infoCount > 0 ? 'updating' : 'good';
  const ready = tone === 'good';
  const validToSolve = !error && errorCount === 0
    && airgap >= PUBLIC_AIRGAP_LAUNCH_MIN_MM
    && burialHealth?.blocking !== true
    && balancedSlots;
  const statusLabel = attentionIssues.length ? 'Need attention' : ready ? 'Ready to solve' : 'Updating preview';

  if (collapsed) return collapsedStrip(tone, ready ? '✓' : tone === 'updating' ? '↻' : '!', statusLabel);
  return (
    <aside className={`design-health-panel tone-${tone}`}>
      <div className="design-health-header"><div><div className="design-health-eyebrow">Design Health</div><div className="design-health-caption">Basic heuristic checks for the current draft.</div></div>{collapseButton}</div>
      <div className={`public-health-status-card ${tone}`} role="status">
        <div className="public-health-status-icon" aria-hidden="true">{ready ? '✓' : tone === 'updating' ? '↻' : '!'}</div>
        <div>
          <div className={`design-health-score-label tone-${tone}`}>{statusLabel}</div>
          <p>{positiveCount} checks passed{errorCount > 0 ? ` · ${errorCount} ${errorCount === 1 ? 'error' : 'errors'}` : ''} · {warningCount} {warningCount === 1 ? 'warning' : 'warnings'}{infoCount > 0 ? ` · ${infoCount} updating` : ''}</p>
          {validToSolve && warningCount > 0 && errorCount === 0 && <p>Valid to solve · review design</p>}
        </div>
      </div>
      <HealthAttention issues={attentionIssues} />
      <div className="design-health-metrics">
        <div className="design-health-metric"><span>Airgap</span><strong>{airgap.toFixed(2)} mm</strong></div>
        {(config.geometry_reference || hasPoleCoverageEstimate(config)) && <div className="design-health-metric"><span>{config.geometry_reference ? 'Reference' : 'Coverage'}</span><strong>{reference ? reference.shortName : `${coverage}%`}</strong></div>}
        <div className="design-health-metric"><span>Q</span><strong>{validSlots && !error && config.rotor.pole_count > 0 ? Number((config.stator.slot_count / (config.rotor.pole_count * 3)).toFixed(3)) : '—'} </strong></div>
      </div>
      <div className="public-check-heading"><span>Pre-solve checks</span><strong>{positiveCount} ✓{infoCount > 0 ? ` · ${infoCount} i` : ''}{warningCount > 0 ? ` · ${warningCount} △` : ''}</strong></div>
      <div className="design-health-issue-list">
        {issues.filter((issue) => issue.severity !== 'error' && issue.severity !== 'warning').map((issue) => (
          <div className={`design-health-issue severity-${issue.severity}`} key={issue.title}>
            <span className="design-health-issue-icon"><StatusGlyph tone={issue.severity === 'positive' ? 'good' : issue.severity} /></span>
            <span className="design-health-issue-body"><span className="design-health-issue-title">{issue.title}</span><span className="design-health-issue-copy">{issue.copy}</span></span>
          </div>
        ))}
      </div>
    </aside>
  );
}

interface CompactLiveSeries {
  label: string;
  values: number[];
  color: string;
}

function formatCompactAxisValue(value: number, span: number): string {
  const digits = span >= 50 ? 0 : span >= 5 ? 1 : span >= 0.5 ? 2 : span >= 0.05 ? 3 : 4;
  const zeroThreshold = 0.5 * (10 ** -digits);
  return (Math.abs(value) < zeroThreshold ? 0 : value).toFixed(digits);
}

const RUN_PLAN_MIN_WIDTH = 312;
const RUN_PLAN_MAX_WIDTH = 640;
const RUN_PLAN_RESIZE_STEP = 32;
const RUN_PLAN_COMFORT_MAX_WIDTH = 368;
const RUN_PLAN_ACTIVE_WIDTH = 440;
const RUN_PLAN_COMFORT_VIEWPORT = '(min-width: 1800px) and (min-height: 900px)';
// The Analysis setup panel resizes like the Run plan (#110). Its narrowest is
// the compact rail width the stylesheet uses below 1220 px.
const SETUP_MIN_WIDTH = 284;
const SETUP_MAX_WIDTH = 640;
// Width kept for the viewport, the workspace padding and the gaps whenever
// either side panel grows.
const SOLVE_STAGE_RESERVE = 368;

function defaultRunPlanWidth(): number {
  if (typeof window === 'undefined' || !window.matchMedia(RUN_PLAN_COMFORT_VIEWPORT).matches) {
    return RUN_PLAN_MIN_WIDTH;
  }
  return Math.min(RUN_PLAN_COMFORT_MAX_WIDTH, Math.max(RUN_PLAN_MIN_WIDTH, Math.round(window.innerWidth * 0.175)));
}

/** "about 30–55 s" or "about 2–4 min": a range, because run time varies by computer. */
function formatRunTimeRange(validation: SolveValidation): string {
  const [low, high] = validation.estimated_solve_time_range_s
    ?? [validation.estimated_solve_time_s, validation.estimated_solve_time_s];
  if (high < 90) {
    const lowS = Math.max(5, Math.floor(low / 5) * 5);
    return `about ${lowS}–${Math.max(lowS + 5, Math.ceil(high / 5) * 5)} s`;
  }
  const lowMin = Math.max(1, Math.floor(low / 60));
  return `about ${lowMin}–${Math.max(lowMin + 1, Math.ceil(high / 60))} min`;
}

function solveStageLabel(progress: PublicSolveProgress | null, busy: PublicBusyAction): string {
  if (busy === 'mesh') return 'Meshing';
  const stage = progress?.stage;
  if (!stage) return 'Starting analysis';
  // Meshes and solves are reported side by side: one name for the whole of it, so that the heading does not flicker.
  if ((publicSolveMeshFraction(progress) ?? 1) < 1) return progress?.solved_position ? 'Meshing and solving' : 'Meshing rotor positions';
  const labels: Record<string, string> = {
    Validating: 'Validating setup',
    starting: 'Starting solver',
    magneto2d_sweep: 'Solving rotor sweep',
    magneto2d_iteration: 'Solving field system',
    magneto2d_single: 'Final field solve',
    magneto2d_complete: 'Finalizing results',
    magneto2d_cogging: 'Solving cogging sweep',
    rotor_iron_loss: 'Solving rotor iron and magnet loss',
    torque_speed_map: 'Solving torque–speed map',
    // Both solvers emit these stages; the Run plan already names the solver.
    torque_sweep: 'Loaded-torque sweep',
    noload_sweep: 'Back-EMF sweep',
    postprocess: 'Post-processing',
    solver_timing: 'Finalizing results',
    packaging_results: 'Building waveforms and metrics',
    saving_run: 'Saving completed run',
  };
  if (labels[stage]) return labels[stage];
  if (stage.toLowerCase().includes('mesh')) return 'Meshing rotor positions';
  if (stage.toLowerCase().includes('no_load')) return 'Computing back EMF';
  return stage.replace(/_/g, ' ');
}

const subscribeToNothing = () => () => {};
const noPlayhead = () => null;

function CompactLiveChart({
  label,
  unit,
  angles,
  series,
  state = 'live',
  emptyStatus = '0 samples',
  emptyMessage = 'Waiting for samples',
  emptyWorking = false,
  sweepPositions,
  axisDeg,
  newestAngleDeg = null,
  positionLink,
}: {
  label: string;
  unit: string;
  angles: number[];
  series: CompactLiveSeries[];
  state?: 'live' | 'complete';
  emptyStatus?: string;
  emptyMessage?: string;
  emptyWorking?: boolean;
  /** Number of each sample in the sweep. The curve has a gap where numbers are missing: those positions are still to come. */
  sweepPositions?: (number | null)[];
  /** First and last angle of the axis, when the samples do not reach that far yet. */
  axisDeg?: [number, number] | null;
  /** The sample solved last, which a running curve marks. A single trace also shows its value. */
  newestAngleDeg?: number | null;
  /** Links the plot to the field view: the position it shows is marked here. In a completed plot, hovering moves the field. */
  positionLink?: FieldPositionLink;
}) {
  const plottedSeries = series.filter((item) => item.values.length === angles.length);
  const hasSamples = angles.length > 0 && plottedSeries.length > 0;
  const width = 272;
  const height = 92;
  const padding = { top: 10, right: 8, bottom: 12, left: 38 };
  const minX = axisDeg ? axisDeg[0] : hasSamples ? Math.min(...angles) : 0;
  const maxX = axisDeg ? axisDeg[1] : hasSamples ? Math.max(...angles) : 0;
  // Hover reads a solved position, as on the Results plots: a mouse hover
  // previews one, a click keeps it, and arrow keys step when the plot has focus.
  const readoutSeries: WaveformReadoutSeries[] = plottedSeries.map((item) => ({
    key: item.label,
    label: item.label,
    color: item.color,
    unit,
    angles,
    values: item.values,
  }));
  const readout = useWaveformReadout({
    angles: waveformReadoutAngles(readoutSeries),
    angleAtX: (svgX) => minX + ((svgX - padding.left) / (width - padding.left - padding.right)) * Math.max(maxX - minX, 1),
    dataKey: `${state}|${label}`,
  });
  // The hovered or kept position moves the field view; the field's position
  // shows as a playhead on the curve.
  const requestedAngle = readout.shownAngle;
  useEffect(() => {
    if (requestedAngle !== null && state === 'complete') positionLink?.requestAngle(requestedAngle);
  }, [positionLink, requestedAngle, state]);
  const playheadAngle = useSyncExternalStore(
    positionLink?.subscribePlayhead ?? subscribeToNothing,
    positionLink?.getPlayhead ?? noPlayhead,
  );
  if (!hasSamples) {
    return (
      <div className={`public-live-chart waiting${emptyWorking ? ' is-processing' : ''}`} aria-label={`${label}: ${emptyMessage}`}>
        <div className="public-live-chart-heading"><strong>{label}</strong><span>{emptyStatus}</span></div>
        <div className="public-live-chart-waiting"><i />{emptyMessage}</div>
      </div>
    );
  }

  const allValues = plottedSeries.flatMap((item) => item.values);
  const rawMinY = Math.min(...allValues);
  const rawMaxY = Math.max(...allValues);
  const yPadding = Math.max((rawMaxY - rawMinY) * 0.12, Math.abs(rawMaxY) * 0.04, 0.01);
  const minY = rawMinY - yPadding;
  const maxY = rawMaxY + yPadding;
  const ySpan = maxY - minY;
  const yMiddle = minY < 0 && maxY > 0 ? 0 : (maxY + minY) / 2;
  const yTickValues = [maxY, yMiddle, minY];
  const x = (value: number) => maxX <= minX
    ? width / 2
    : padding.left + ((value - minX) / Math.max(maxX - minX, 1)) * (width - padding.left - padding.right);
  const y = (value: number) => padding.top + ((maxY - value) / ySpan) * (height - padding.top - padding.bottom);
  const pathFor = (values: number[]) => values
    .map((value, index) => {
      const point = `${x(angles[index]).toFixed(2)} ${y(value).toFixed(2)}`;
      if (index > 0 && liveSamplesAreNeighbors(sweepPositions?.[index - 1], sweepPositions?.[index])) return `L ${point}`;
      // A position without a solved neighbor shows as a dot: a line to itself, with round ends.
      return `M ${point} L ${point}`;
    })
    .join(' ');
  const shownAngle = readout.shownAngle;
  const readoutValues = shownAngle === null ? [] : waveformReadoutValues(readoutSeries, shownAngle);
  const readoutText = (value: number | null) => value === null ? 'not solved' : formatWaveformReadoutValue(value, unit);
  const readoutAngles = waveformReadoutAngles(readoutSeries);
  const playheadIndex = playheadAngle === null || playheadAngle < minX - 1e-6 || playheadAngle > maxX + 1e-6
    ? -1
    : nearestWaveformReadoutIndex(readoutAngles, playheadAngle);
  // A curve that is still being solved is marked only where it has the shown position itself.
  const playheadSolved = !axisDeg || (playheadIndex >= 0 && Math.abs(readoutAngles[playheadIndex] - playheadAngle!) < 1e-3);
  const playheadOnCurve = playheadIndex >= 0 && playheadSolved && readoutAngles[playheadIndex] !== shownAngle
    ? readoutAngles[playheadIndex]
    : null;
  const newestIndex = newestAngleDeg === null ? -1 : angles.indexOf(newestAngleDeg);
  const markedIndex = newestIndex < 0 ? angles.length - 1 : newestIndex;
  const playheadValues = playheadOnCurve === null ? [] : waveformReadoutValues(readoutSeries, playheadOnCurve);

  return (
    <div className="public-live-chart">
      {/* The sample count gives way to the hovered position; with one trace its
          value follows, and with several each value sits by its legend swatch. */}
      <div className="public-live-chart-heading">
        <strong>{label}</strong>
        <span
          id={readout.readoutId}
          className={shownAngle === null ? undefined : `public-live-chart-readout${readout.previewing ? ' is-preview' : ''}`}
          aria-live={shownAngle === null ? 'off' : 'polite'}
        >
          {shownAngle === null
            ? newestIndex >= 0 && plottedSeries.length === 1
              ? <span className="public-live-chart-readout is-newest">{formatWaveformReadoutAngle(angles[newestIndex])} elec · <b>{formatWaveformReadoutValue(plottedSeries[0].values[newestIndex], unit)}</b></span>
              : `${angles.length} ${angles.length === 1 ? 'sample' : 'samples'}`
            : <>{formatWaveformReadoutAngle(shownAngle)} elec{plottedSeries.length === 1 && readoutValues[0] ? <> · <b>{readoutText(readoutValues[0].value)}</b></> : null}</>}
        </span>
      </div>
      {plottedSeries.length > 1 && <div className="public-live-chart-legend">{plottedSeries.map((item) => {
        const shown = readoutValues.find((value) => value.key === item.label);
        return <span key={item.label}><i style={{ backgroundColor: item.color }} />{item.label}{shown && <b>{readoutText(shown.value)}</b>}</span>;
      })}</div>}
      <div
        className="public-waveform-plot public-live-chart-plot"
        role="group"
        aria-label={`${label} plot`}
        title={positionLink && state === 'complete' ? 'Move along the curve to show that position in the field view; click to keep it' : undefined}
        {...readout.plotProps}
      >
      <svg ref={readout.svgRef} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${state === 'live' ? 'Live' : 'Completed'} ${label} curve from ${angles.length} solver samples`}>
        {yTickValues.map((tickValue) => (
          <g key={tickValue}>
            <line x1={padding.left} x2={width - padding.right} y1={y(tickValue)} y2={y(tickValue)} />
            <text className="public-live-chart-y-value" x={padding.left - 5} y={y(tickValue) + 2.5} textAnchor="end">{formatCompactAxisValue(tickValue, ySpan)}</text>
          </g>
        ))}
        {plottedSeries.map((item) => (
          <g key={item.label}><path d={pathFor(item.values)} fill="none" stroke={item.color} /><circle cx={x(angles[markedIndex])} cy={y(item.values[markedIndex])} r="2.5" fill={item.color} /></g>
        ))}
        <text x={padding.left} y={height - 2}>{formatNumber(minX, 0)}°</text>
        <text x={width - padding.right} y={height - 2} textAnchor="end">{formatNumber(maxX, 0)}° · {unit}</text>
        {playheadOnCurve !== null && (
          <g className="public-live-chart-playhead" aria-hidden="true">
            <line x1={x(playheadOnCurve)} x2={x(playheadOnCurve)} y1={padding.top} y2={height - padding.bottom} />
            {playheadValues.flatMap((item) => item.value === null ? [] : [<circle key={item.key} cx={x(playheadOnCurve)} cy={y(item.value)} r="2.5" fill={item.color} />])}
          </g>
        )}
        {shownAngle !== null && (
          <WaveformReadoutMarker
            x={x(shownAngle)}
            top={padding.top}
            bottom={height - padding.bottom}
            points={readoutValues.flatMap((item) => item.value === null ? [] : [{ key: item.key, y: y(item.value), color: item.color }])}
            previewing={readout.previewing}
          />
        )}
      </svg>
      </div>
    </div>
  );
}

function LiveSolveMonitor({ config, busy, progress, liveCurves, progressPercent, positionLink }: Pick<CoilEmWorkspaceProps, 'config' | 'busy' | 'progress' | 'liveCurves' | 'progressPercent'> & { positionLink?: FieldPositionLink }) {
  const [displayElapsedSeconds, setDisplayElapsedSeconds] = useState(progress?.elapsed_s ?? 0);
  const { torque, backEmf } = liveCurves;
  const currentPosition = progress?.position ?? 0;
  const totalPositions = progress?.total ?? 0;
  // Selecting Stator runs a magnets-off sweep (busy 'field'); it reports here
  // like a solve, with no torque or back-EMF samples to chart.
  const statorField = busy === 'field';
  const finalizing = busy === 'solve' && isPublicSolveFinalizing(progress);
  const progressStarted = progressPercent > 0;
  const sweepComplete = finalizing
    && totalPositions > 0
    && currentPosition >= totalPositions - 1;

  useEffect(() => {
    const observedAtMs = Date.now();
    setDisplayElapsedSeconds(progress?.elapsed_s ?? 0);
    if (busy !== 'solve' && busy !== 'field') return undefined;
    const intervalId = window.setInterval(() => {
      setDisplayElapsedSeconds(projectedPublicSolveElapsedSeconds(
        progress?.elapsed_s,
        observedAtMs,
        Date.now(),
      ));
    }, 250);
    return () => window.clearInterval(intervalId);
  }, [busy, progress?.elapsed_s]);

  return (
    <section className={`public-live-monitor${finalizing ? ' is-finalizing' : ''}`} aria-label={statorField ? 'Stator field extraction status' : 'Live solve status'} aria-busy={busy === 'solve' || statorField}>
      <div className="public-live-monitor-heading"><span className="public-section-kicker">{statorField ? 'Stator field extraction' : 'Live solve'}</span><strong>{solveStageLabel(progress, busy)}</strong></div>
      {/* Empty with a shimmer until meshing or a field solve reports progress,
          then a fill that only grows; finalizing keeps the full bar (#53). */}
      <div
        className={`progress-track${progressStarted ? '' : ' is-waiting'}${finalizing ? ' is-finishing' : ''}`}
        role="progressbar"
        aria-label={finalizing ? 'Post-processing solved field data' : statorField ? 'Stator field extraction progress' : 'Solve progress'}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={progressStarted ? Math.round(progressPercent) : undefined}
      >
        <span style={{ width: `${progressPercent}%` }} />
      </div>
      {finalizing && (
        <div className="public-finalization-status">
          <i aria-hidden="true" />
          <div>
            <strong>Analysis is still running</strong>
            <span>The field sweep is complete. Building selected results, field plots, and the local run package.</span>
          </div>
        </div>
      )}
      {statorField && (
        <div className="public-finalization-status">
          <i aria-hidden="true" />
          <div>
            <strong>Computing the stator-only field</strong>
            <span>Magnets off (Br = 0), solved at each rotor position for the Stator view. Your completed results stay as they are.</span>
          </div>
        </div>
      )}
      <dl className="public-live-stats">
        <div><dt>Total elapsed</dt><dd>{formatNumber(displayElapsedSeconds, 1)} s</dd></div>
        <div><dt>{progress?.stage === 'torque_speed_map' ? 'Map points' : finalizing ? 'Sweep' : 'Positions'}</dt><dd>{sweepComplete ? 'Complete' : `${currentPosition} / ${totalPositions > 0 ? totalPositions : '—'}`}</dd></div>
      </dl>
      {!statorField && <>
      {config.solve_options.torque_sweep && <CompactLiveChart
        label="Torque"
        unit="N·m"
        angles={torque.samples.map((sample) => sample.angleDeg)}
        series={[{ label: 'Torque', values: torque.samples.map((sample) => sample.values[0]), color: '#f59e0b' }]}
        sweepPositions={torque.samples.map((sample) => sample.position)}
        axisDeg={torque.axisDeg}
        newestAngleDeg={torque.newest?.angleDeg}
        positionLink={positionLink}
      />}
      {config.solve_options.back_emf && <CompactLiveChart
        label="Three-phase back EMF"
        unit="V"
        angles={backEmf.samples.map((sample) => sample.angleDeg)}
        series={(['A', 'B', 'C'] as const).map((phase, index) => ({
          label: phase, values: backEmf.samples.map((sample) => sample.values[index]), color: ['#f87171', '#4ade80', '#60a5fa'][index],
        }))}
        sweepPositions={backEmf.samples.map((sample) => sample.position)}
        axisDeg={backEmf.axisDeg}
        newestAngleDeg={backEmf.newest?.angleDeg}
        // A value needs the solved positions on both sides of it.
        emptyStatus={finalizing ? 'Post-processing' : '0 samples'}
        emptyMessage={finalizing ? 'Building waveform from solved fields' : 'Starts when neighboring positions are solved'}
        emptyWorking={finalizing}
      />}
      </>}
    </section>
  );
}

function ResultInputNotes({ result }: { result: SolveResult }) {
  if (!result.input_notes?.length) return null;
  return <details className="performance-message"><summary>Notes on this run’s inputs</summary>
    {result.input_notes.map((note) => <p key={note}>{humanizeGeometryMessage(note)}</p>)}
  </details>;
}

function CompletedResultMonitor({ result, onOpenReport, positionLink }: { result: SolveResult; onOpenReport: () => void; positionLink?: FieldPositionLink }) {
  const sixStep = resultUsesSixStep(result);
  const completeCycle = result.solve_metadata.loaded_cycle_complete === true;
  const hasTorque = hasTorqueResult(result);
  const hasBackEmf = hasBackEmfResult(result);
  const cogging = result.summary.cogging;
  const coggingNote = smallCoggingNote(result);
  const losses = result.summary.loss_breakdown;
  const torqueSpeed = result.torque_speed_analysis;
  const firstPlot = hasTorque ? 'torque' : hasBackEmf ? 'back-emf' : result.cogging_torque_waveform ? 'cogging' : 'torque-speed';
  const [activePlot, setActivePlot] = useState<'torque' | 'back-emf' | 'cogging' | 'torque-speed'>(firstPlot);
  useEffect(() => { setActivePlot(firstPlot); }, [result, firstPlot]);
  const thdLabel = result.back_emf_harmonic_analysis
    ? 'Back EMF THD H12'
    : 'Back EMF THD legacy';
  const resultsHeadingId = useId();
  const allResultsId = useId();
  const [showAllResults, setShowAllResults] = useState(false);
  const preview = result.solve_metadata.loaded_cycle_complete === false ? ' · partial window' : '';
  // The panel opens on the few numbers people check first; the rest are one
  // click away, and Full results has everything.
  const constants = hasMotorConstants(result.summary) ? motorConstantsView(result.summary, runConnection(result)) : null;
  const showKt = constants !== null && constants.kt.value !== null;
  // With no current (or a near-zero average) ripple % means nothing: show the swing.
  const ripple = torqueRippleView(result);
  const allResultCount = 3 + (hasTorque ? 2 + (ripple.ripplePct === null ? 1 : 0) : 0) + (hasBackEmf ? 2 : 0)
    + (cogging ? 1 : 0) + (result.torque_speed_analysis ? 1 : 0) + (losses ? 2 : 0) + (result.workflow_elapsed_s != null ? 1 : 0)
    // The motor constants, and the Torque–λdq row they carry when the run has a d/q record.
    + (constants ? 6 + (dqAgreement(result.summary.dq_flux_linkage).status !== 'unavailable' ? 1 : 0) : 0);
  // Read like the motor constants below: one row per value, numbers in one
  // right-aligned column, units beside them, a rule between groups.
  const resultRow = (label: string, value: string, unit: string, groupStart = false, title?: string) => (
    <tr className={groupStart ? 'is-group-start' : undefined} title={title}>
      <th scope="row">{label}</th>
      <td className="motor-constants-value">{value}</td>
      <td className="motor-constants-unit">{unit}</td>
    </tr>
  );
  const rippleRows = (
    <>
      {resultRow(`Torque ripple${preview}`, formatNumber(ripple.ripplePct), ripple.ripplePct === null ? '' : '%', false, ripple.note ?? undefined)}
      {ripple.ripplePct === null && resultRow(ripple.peakToPeakLabel, formatTorqueNm(ripple.peakToPeakNm), 'N·m', false, ripple.note ?? undefined)}
    </>
  );

  return (
    <section className="public-completed-results" aria-label="Completed solver results">
      <ResultInputNotes result={result} />
      {losses?.efficiency_pct == null && losses && <p className="performance-message" role="status">{unavailableEfficiencyMessage(losses)}</p>}
      {result.solve_metadata.loaded_cycle_complete === false && hasTorque
        && !result.warnings?.some((warning) => warning.startsWith('Partial electrical sweep:'))
        && <p className="performance-message" role="status">Average torque and d/q values cover a partial angular window. Use a full electrical cycle for cycle-average comparisons.</p>}
      {result.warnings?.map((warning) => <p className="performance-message" role="status" key={warning}>{humanizeGeometryMessage(warning)}</p>)}
      <div className="public-completed-results-heading">
        <span className="public-section-kicker">Completed results</span>
        <button type="button" data-guide="open-report" onClick={onOpenReport}>Full results →</button>
      </div>
      {torqueSpeed?.status === 'partial' && <p className="performance-message is-warning" role="status">
        Torque–speed map incomplete: completed analyses and points are saved. Review failed points under Torque–speed and run again to retry.
      </p>}
      {showAllResults ? (
        <div id={allResultsId}>
          <section className="motor-constants public-result-list" aria-labelledby={resultsHeadingId}>
            <h3 id={resultsHeadingId}>Performance</h3>
            <table>
              <tbody>
                {torqueSpeed && resultRow('Torque–speed map', torqueSpeed.status === 'partial'
                  ? `${torqueSpeed.map.points.filter((point) => point.status === 'ok').length} / ${torqueSpeed.map.points.length}`
                  : String(torqueSpeed.map.points.length), torqueSpeed.status === 'partial' ? 'solved · incomplete' : 'points')}
                {cogging && resultRow('Cogging torque p-p', formatTorqueNm(cogging.peak_to_peak_Nm), 'N·m')}
                {losses && resultRow(lossSumLabel([lossTable(result.summary)!]), formatNumber(losses.total_loss_W), 'W')}
                {losses && resultRow('Efficiency', formatNumber(losses.efficiency_pct), '%')}
                {hasTorque && resultRow(`Average torque${preview}`, formatTorqueNm(result.summary.avg_torque_Nm), 'N·m')}
                {hasTorque && rippleRows}
                {hasBackEmf && resultRow('Back EMF', formatNumber(result.summary.back_emf_fundamental_V), 'V', true)}
                {hasBackEmf && resultRow(thdLabel, formatNumber(result.summary.back_emf_thd_pct), '%')}
                {statorLoading(result.summary).map((peak, index) => <Fragment key={peak.label}>{resultRow(peak.label, formatNumber(peak.valueT), 'T', index === 0)}</Fragment>)}
                {resultRow('Solver time', formatNumber(result.summary.solve_time_s, 1), 's', true)}
                {result.workflow_elapsed_s != null && resultRow('Total elapsed', formatNumber(result.workflow_elapsed_s, 1), 's')}
              </tbody>
            </table>
          </section>
          <MotorConstants summary={result.summary} connection={runConnection(result)} />
        </div>
      ) : (
        <section id={allResultsId} className="motor-constants public-result-list" aria-labelledby={resultsHeadingId}>
          <h3 id={resultsHeadingId}>Key results</h3>
          <table>
            <tbody>
                {torqueSpeed && resultRow('Torque–speed map', torqueSpeed.status === 'partial'
                  ? `${torqueSpeed.map.points.filter((point) => point.status === 'ok').length} / ${torqueSpeed.map.points.length}`
                  : String(torqueSpeed.map.points.length), torqueSpeed.status === 'partial' ? 'solved · incomplete' : 'points')}
                {cogging && resultRow('Cogging torque p-p', formatTorqueNm(cogging.peak_to_peak_Nm), 'N·m')}
                {losses && resultRow(lossSumLabel([lossTable(result.summary)!]), formatNumber(losses.total_loss_W), 'W')}
                {losses && resultRow('Efficiency', formatNumber(losses.efficiency_pct), '%')}
              {hasTorque && resultRow(`Average torque${preview}`, formatTorqueNm(result.summary.avg_torque_Nm), 'N·m')}
              {hasTorque && rippleRows}
              {hasBackEmf && resultRow('Back EMF', formatNumber(result.summary.back_emf_fundamental_V), 'V')}
              {showKt && constants && resultRow('Kt torque constant', constants.kt.text, constants.kt.unit)}
            </tbody>
          </table>
        </section>
      )}
      {coggingNote && <p className="public-plan-advisory" role="note">{coggingNote}</p>}
      <button
        type="button"
        className="public-result-list-toggle"
        aria-expanded={showAllResults}
        aria-controls={allResultsId}
        onClick={() => setShowAllResults((value) => !value)}
      >
        {showAllResults ? 'Show fewer' : `All ${allResultCount} results`}
        <span aria-hidden="true">{showAllResults ? '▴' : '▾'}</span>
      </button>
      {/* The waveform heading labels the plots below it, not the metrics and
          constants above (#110). */}
      {(hasTorque || hasBackEmf || result.cogging_torque_waveform || torqueSpeed) && <>
      <strong className="public-completed-waveforms-heading">Solver waveforms</strong>
      <div className="public-compact-result-tabs" data-has-map={Boolean(torqueSpeed)} role="tablist" aria-label="Completed result plots">
        {hasTorque && <button type="button" role="tab" aria-selected={activePlot === 'torque'} className={activePlot === 'torque' ? 'active' : ''} onClick={() => setActivePlot('torque')}>Torque</button>}
        {hasBackEmf && <button type="button" role="tab" aria-selected={activePlot === 'back-emf'} className={activePlot === 'back-emf' ? 'active' : ''} onClick={() => setActivePlot('back-emf')}>Back EMF</button>}
        {result.cogging_torque_waveform && <button type="button" role="tab" aria-selected={activePlot === 'cogging'} onClick={() => setActivePlot('cogging')}>Cogging</button>}
        {torqueSpeed && <button type="button" role="tab" aria-selected={activePlot === 'torque-speed'} className={activePlot === 'torque-speed' ? 'active' : ''} onClick={() => setActivePlot('torque-speed')}>Torque–speed</button>}
      </div>
      {activePlot === 'torque' && sixStep && result.phase_current_waveform
        ? <BldcTorqueCurrentChart angles={result.torque_waveform.electrical_angle_deg} torqueNm={result.torque_waveform.torque_Nm} phaseA={result.phase_current_waveform.phase_a_A} phaseB={result.phase_current_waveform.phase_b_A} phaseC={result.phase_current_waveform.phase_c_A} commutationAdvanceDeg={result.solve_metadata.commutation_advance_deg ?? 0} cycleComplete={completeCycle} />
        : activePlot === 'torque' && <CompactLiveChart state="complete" positionLink={positionLink} label="Torque" unit="N·m" angles={result.torque_waveform.electrical_angle_deg} series={[{ label: 'Torque', values: result.torque_waveform.torque_Nm, color: '#f59e0b' }]} />}
      {activePlot === 'back-emf' && <>
        <CompactLiveChart state="complete" positionLink={positionLink} label="Three-phase back EMF" unit="V" angles={result.back_emf_waveform.electrical_angle_deg} series={[{ label: 'A', values: result.back_emf_waveform.phase_a_V, color: '#f87171' }, { label: 'B', values: result.back_emf_waveform.phase_b_V, color: '#4ade80' }, { label: 'C', values: result.back_emf_waveform.phase_c_V, color: '#60a5fa' }]} />
        {result.back_emf_harmonic_analysis && <BackEMFHarmonicSpectrum analysis={result.back_emf_harmonic_analysis} compact />}
      </>}
      {activePlot === 'cogging' && result.cogging_torque_waveform && <CompactLiveChart state="complete" label="Cogging torque" unit="N·m" angles={result.cogging_torque_waveform.electrical_angle_deg} series={[{ label: 'Cogging', values: result.cogging_torque_waveform.torque_Nm, color: '#f59e0b' }]} />}
      {activePlot === 'torque-speed' && torqueSpeed && <CompactTorqueSpeedChart analysis={torqueSpeed} currentConvention={result.solve_metadata.current_amplitude_convention} />}
      <p>{activePlot === 'torque-speed'
        ? torqueSpeed?.status === 'partial' ? 'Completed map points are retained for retry.' : 'Open Full results for power–speed curves and the efficiency map.'
        : 'Move along a curve to show that position in the field view; click to keep it.'}</p>
      </>}
    </section>
  );
}

type BackEmfHarmonic = NonNullable<SolveResult['back_emf_harmonic_analysis']>['harmonics'][number];

/** Below this a harmonic shows as 0.00% of H1, so it gets no bar or label. */
const HARMONIC_ZERO_PCT = 0.005;
/** Orders under 1% of H1 keep a 2 px stub; their values are in the tooltip
 * and the table, so the labels stay on the harmonics that matter. */
const HARMONIC_LABEL_MIN_PCT = 1;

function harmonicCapLabel(pct: number): string {
  if (pct >= 99.95) return '100';
  return pct >= 1 ? pct.toFixed(1) : pct.toFixed(2);
}

/** Vertical spectrum, like an FFT plot: one column per order, height = phase A
 * as a percentage of H1 on a linear axis. Hover or focus a column for its
 * frequency and voltages; the table below keeps every value (#110). */
function HarmonicSpectrumChart({ harmonics, compact }: { harmonics: BackEmfHarmonic[]; compact: boolean }) {
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const values = harmonics.map((harmonic) => Math.max(0, harmonic.phase_a_pct_fundamental ?? 0));
  const axisMax = Math.max(100, Math.ceil(Math.max(...values) / 25) * 25);
  const tickStep = compact ? axisMax / 2 : axisMax / 4;
  const ticks = Array.from({ length: Math.round(axisMax / tickStep) + 1 }, (_, index) => index * tickStep);
  // Dense spectra (H24) label H1 and at most the three largest harmonics, and
  // every other order on the x-axis, so labels never collide.
  const dense = harmonics.length > 12;
  const largest = new Set(
    values
      .map((value, index) => ({ value, index }))
      .filter(({ index }) => harmonics[index].order !== 1)
      .sort((a, b) => b.value - a.value)
      .slice(0, 3)
      .map(({ index }) => index),
  );
  const labelled = (index: number) => harmonics[index].order === 1
    || (values[index] >= HARMONIC_LABEL_MIN_PCT && (!dense || largest.has(index)));
  const active = activeIndex === null ? null : harmonics[activeIndex];
  const activeAlign = activeIndex === null
    ? 'center'
    : activeIndex <= 1 ? 'start' : activeIndex >= harmonics.length - 2 ? 'end' : 'center';

  return (
    <div className={`public-harmonic-chart${compact ? ' compact' : ''}`} role="group" aria-label="Phase A back EMF harmonics as a percentage of H1">
      <span className="public-harmonic-chart-unit" aria-hidden="true">% of H1</span>
      <div className="public-harmonic-chart-y" aria-hidden="true">
        {ticks.map((tick) => <span key={tick} style={{ bottom: `${(100 * tick) / axisMax}%` }}>{tick}</span>)}
      </div>
      <div className="public-harmonic-chart-plot" onPointerLeave={() => setActiveIndex(null)}>
        {ticks.map((tick) => <i key={tick} className="public-harmonic-chart-grid" style={{ bottom: `${(100 * tick) / axisMax}%` }} aria-hidden="true" />)}
        <div className="public-harmonic-chart-columns" style={{ gridTemplateColumns: `repeat(${harmonics.length}, minmax(0, 1fr))` }}>
          {harmonics.map((harmonic, index) => {
            const pct = values[index];
            const height = (100 * pct) / axisMax;
            return (
              <span
                key={harmonic.order}
                className={`public-harmonic-column${activeIndex === index ? ' is-active' : ''}`}
                role="img"
                tabIndex={0}
                aria-label={`H${harmonic.order}, ${formatNumber(harmonic.frequency_Hz, 0)} Hz: ${formatNumber(pct, 2)}% of H1; phase A ${formatNumber(harmonic.phase_a_rms_V, 3)} V; line AB ${formatNumber(harmonic.line_ab_rms_V, 3)} V rms`}
                onPointerEnter={() => setActiveIndex(index)}
                onFocus={() => setActiveIndex(index)}
                onBlur={() => setActiveIndex((current) => current === index ? null : current)}
              >
                {pct >= HARMONIC_ZERO_PCT && <i className="public-harmonic-column-bar" style={{ height: `${height}%` }} />}
                {labelled(index) && (
                  <em className="public-harmonic-column-value" style={{ bottom: `${height}%` }} aria-hidden="true">{harmonicCapLabel(pct)}</em>
                )}
              </span>
            );
          })}
        </div>
        {active && activeIndex !== null && (
          <div
            className={`public-harmonic-chart-tooltip align-${activeAlign}`}
            style={{
              left: `${(100 * (activeIndex + 0.5)) / harmonics.length}%`,
              // Tall columns keep the tooltip inside the plot, over the bar.
              bottom: `calc(${Math.min(55, (100 * values[activeIndex]) / axisMax)}% + 16px)`,
            }}
            aria-hidden="true"
          >
            <strong>{formatNumber(values[activeIndex], 2)}% of H1</strong>
            <span>H{active.order} · {formatNumber(active.frequency_Hz, active.frequency_Hz < 100 ? 1 : 0)} Hz</span>
            <span>Phase A {formatNumber(active.phase_a_rms_V, 3)} V · Line AB {formatNumber(active.line_ab_rms_V, 3)} V</span>
          </div>
        )}
      </div>
      <div className="public-harmonic-chart-x" style={{ gridTemplateColumns: `repeat(${harmonics.length}, minmax(0, 1fr))` }} aria-hidden="true">
        {harmonics.map((harmonic, index) => <span key={harmonic.order}>{!dense || index % 2 === 0 ? `H${harmonic.order}` : ''}</span>)}
      </div>
    </div>
  );
}

function BackEMFHarmonicSpectrum({
  analysis,
  compact = false,
}: {
  analysis: NonNullable<SolveResult['back_emf_harmonic_analysis']>;
  compact?: boolean;
}) {
  const thdMetrics = [
    ['Phase THD H6', analysis.phase_a_thd_h6_pct],
    ['Phase THD H12', analysis.phase_a_thd_h12_pct],
    ['Phase THD H24', analysis.phase_a_thd_h24_pct],
    ['Line AB THD H12', analysis.line_ab_thd_h12_pct],
    ['Line AB THD H24', analysis.line_ab_thd_h24_pct],
  ].filter((metric): metric is [string, number] => typeof metric[1] === 'number');

  return (
    <section className={`public-harmonic-spectrum${compact ? ' compact' : ''}`} aria-label="Back EMF harmonic spectrum">
      <div className="public-harmonic-spectrum-heading">
        <div><span>Back EMF spectrum</span><strong>H1–H{analysis.extended_harmonic_max}</strong></div>
        <small>{analysis.sample_count} samples · {formatNumber(analysis.electrical_fundamental_frequency_Hz, 1)} Hz fundamental</small>
      </div>
      <dl className="public-harmonic-thd-metrics">
        {thdMetrics.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{formatNumber(value)}%</dd></div>)}
      </dl>
      <HarmonicSpectrumChart harmonics={analysis.harmonics} compact={compact} />
      <div className="public-harmonic-table" role="table" aria-label="Harmonic order, frequency, and RMS voltage">
        <div className="public-harmonic-row header" role="row"><span>Order</span><span>Frequency</span><span>Phase A / H1</span><span>Phase A</span><span>Line AB</span></div>
        {analysis.harmonics.map((harmonic) => (
          <div className="public-harmonic-row" role="row" key={harmonic.order}>
            <strong>H{harmonic.order}</strong>
            <span>{formatNumber(harmonic.frequency_Hz, harmonic.frequency_Hz < 100 ? 1 : 0)} Hz</span>
            <span>{formatNumber(harmonic.phase_a_pct_fundamental ?? 0, 2)}%</span>
            <span>{formatNumber(harmonic.phase_a_rms_V, 3)} V</span>
            <span>{formatNumber(harmonic.line_ab_rms_V, 3)} V</span>
          </div>
        ))}
      </div>
      <p>All electrical orders are retained, including even and triplen harmonics. Line-to-line values show natural triplen cancellation. RMS values come from a periodic no-load flux-linkage DFT.</p>
    </section>
  );
}

export type SolveSetupSection = 'solver' | 'operating' | 'analysis' | 'plan' | 'advanced';

function SolveStage({ config, designName, runSetupControl, guidedActive, guidedSolveSection, materials, geometry, mesh, validation, validationChecking, validationError, result, armatureField, armatureFieldError, progress, liveCurves, busy, error, errorDetails, notice, progressPercent, meshElements, meshQuality, selectedSolver, elmerCapability, experimentalRotors, onBack, onOpenReport, onGenerateMesh, onStartSolve, onCancelSolve, cancellingSolve = false, onRequestArmatureField, onCancelArmatureField, onMeshSettingChange, onSolvePlanChange, onCustomSweepChange, onSolveSettingChange, onAnalysisChange, onTorqueSpeedChange, onSolverChange, onManageRuns }: Pick<CoilEmWorkspaceProps,
  'experimentalRotors' | 'config' | 'designName' | 'runSetupControl' | 'guidedActive' | 'guidedSolveSection' | 'materials' | 'geometry' | 'mesh' | 'validation' | 'validationChecking' | 'validationError' | 'result' | 'armatureField' | 'armatureFieldError' | 'progress' | 'liveCurves' | 'busy' | 'error' | 'errorDetails' | 'notice' | 'progressPercent' | 'meshElements' | 'meshQuality' | 'selectedSolver' | 'elmerCapability' | 'onGenerateMesh' | 'onStartSolve' | 'onCancelSolve' | 'cancellingSolve' | 'onRequestArmatureField' | 'onCancelArmatureField' | 'onMeshSettingChange' | 'onSolvePlanChange' | 'onCustomSweepChange' | 'onSolveSettingChange' | 'onAnalysisChange' | 'onTorqueSpeedChange' | 'onSolverChange'
> & { onBack: () => void; onOpenReport: () => void; onManageRuns?: () => void }) {
  const reference = publishedReference(config);
  // The setup sections open one at a time, as Design's do. The accuracy plan
  // starts open for ordinary runs. The guide opens the section for its stop.
  const [openSetupSection, setOpenSetupSection] = useState<SolveSetupSection | null>(guidedSolveSection ?? 'plan');
  // The left panel shows one setup at a time: the electromagnetic run, or the
  // thermal estimate that starts from its losses. Each has its own sections
  // and run button. The electromagnetic setup stays mounted while hidden, so
  // its open section and the guided tour's targets are kept.
  const [setupMode, setSetupMode] = useState<'em' | 'thermal'>('em');
  // One thermal run for the whole page: the button in the footer and the monitor beside the motor show the same state.
  const thermalRun = useThermalRun(config, result ?? null, designName ?? null);
  const [thermalValues, setThermalValues] = useThermalSetup(config);
  const [openThermalSection, setOpenThermalSection] = useState<`thermal-${ThermalSetupSection | 'curve'}` | null>('thermal-cooling');
  const toggleThermalSection = (section: `thermal-${ThermalSetupSection | 'curve'}`) => setOpenThermalSection((current) => current === section ? null : section);
  const thermalMechanicalW = config.solve_params.mechanical_loss_W ?? 0;
  const thermalLayout = rotorLayoutOf(config);
  const [temperatureUnit] = useTemperatureUnit();
  const thermalProblem = thermalProblemSection(thermalValues, thermalMechanicalW, thermalLayout);
  const thermalGroup = { values: thermalValues, onChange: setThermalValues, mechanicalW: thermalMechanicalW, layout: thermalLayout };
  useEffect(() => {
    if (guidedSolveSection) { setSetupMode('em'); setOpenSetupSection(guidedSolveSection); }
  }, [guidedSolveSection]);
  // The result plots set the field view's position, and show it.
  const fieldPositionLink = useMemo(createFieldPositionLink, []);
  const toggleSetupSection = (section: SolveSetupSection) => setOpenSetupSection((current) => current === section ? null : section);
  const advancedOpen = openSetupSection === 'advanced';
  const setAdvancedOpen = (open: boolean) => setOpenSetupSection((current) => open ? 'advanced' : current === 'advanced' ? null : current);
  const [customSweepOpen, setCustomSweepOpen] = useState(
    () => config.solve_params.solve_quality === 'custom',
  );
  // A custom step with losses always solves a full cycle; a preset is requested as one only when
  // it does not solve one already (ensureLossesFullCycle). The chosen plan itself is unchanged.
  const lossesFullCycle = selectedSolver !== 'elmer' && config.solve_options.losses_efficiency;
  const lossesSweep = ensureLossesFullCycle(config, selectedSolver);
  // Coming back to Solve with the same mesh and result resumes the tab and
  // mesh display that were left (solveViewMemory); anything new opens on its default.
  const [resumeSolveView] = useState(() => (
    Boolean(mesh || result) && solveViewMemory.stage.mesh === mesh && solveViewMemory.stage.result === result
  ));
  const [solveView, setSolveView] = useState<'geometry' | 'mesh' | 'field'>(() => (
    resumeSolveView ? solveViewMemory.stage.solveView as 'geometry' | 'mesh' | 'field' : mesh ? 'mesh' : 'geometry'
  ));
  const [solveViewportExpanded, setSolveViewportExpanded] = useState(false);
  const [magnifierSlot, setMagnifierSlot] = useState<HTMLDivElement | null>(null);
  const [fieldDataSlot, setFieldDataSlot] = useState<HTMLDivElement | null>(null);
  // While a solve meshes and solves, the viewport turns the rotor steadily, so
  // the wait reads as work in progress; during the field solve it pulses too. Both
  // read progress the solver already reports, so they add nothing to the
  // solve; the mesh view turns a picture of the rotor it drew once.
  const [solveRotorTurn, setSolveRotorTurn] = useState<PublicSolveRotorTurn | null>(null);
  const sweepRangeDeg = config.solve_params.rotor_sweep_range_deg;
  const hasLoadedWindow = config.solve_options.torque_sweep || config.solve_options.losses_efficiency;
  const partialPlanNote = !hasLoadedWindow ? null : lossesSweep.solve_params.solve_quality === 'quick'
    ? 'Preview samples a partial electrical window. Torque and d/q averages describe that window.'
    : lossesSweep.solve_params.solve_quality === 'custom' && lossesSweep.solve_params.rotor_sweep_range_deg < 360
      ? 'This custom sweep covers a partial electrical window. Torque and d/q averages describe only that window.' : null;
  const sweepPoleCount = config.rotor.pole_count;
  useEffect(() => {
    setSolveRotorTurn((previous) => (busy === 'solve'
      ? nextPublicSolveRotorTurn(previous, progress, sweepRangeDeg, sweepPoleCount)
      : null));
  }, [busy, progress, sweepRangeDeg, sweepPoleCount]);
  // It keeps turning while the result is put together: the turn ends when the solve does.
  const shownRotorTurn = solveRotorTurn;
  const solvingField = shownRotorTurn?.phase === 'solving';
  const solveRotorAngleDeg = useTurningRotorAngle(shownRotorTurn ? true : null, 12);
  const [meshDisplayMode, setMeshDisplayMode] = useState<PublicMeshDisplayMode>(() => (
    resumeSolveView ? solveViewMemory.stage.meshDisplayMode as PublicMeshDisplayMode : 'geometry'
  ));
  const [showMeshEdges, setShowMeshEdges] = useState(() => (resumeSolveView ? solveViewMemory.stage.showMeshEdges : true));
  // The mesh and result these view choices were made for: the effects below
  // reset the view only when one of them is replaced, not on a resumed mount.
  const viewedMeshRef = useRef<unknown>(resumeSolveView ? mesh : undefined);
  const viewedResultRef = useRef<unknown>(resumeSolveView ? result : undefined);
  // As soon as the first position is solved its field opens, with its torque, and follows the sweep. Someone who
  // opens Geometry or Mesh after Run stays there, also when the solve completes.
  const [stayOnView, setStayOnView] = useState(() => busy === 'solve' && resumeSolveView && solveViewMemory.stage.stayOnView);
  const openSolveView = (next: 'geometry' | 'mesh' | 'field') => {
    if (busy === 'solve') setStayOnView(next !== 'field');
    setSolveView(next);
  };
  const solveStarting = busy === 'solve' && progress?.stage === 'Validating';
  useEffect(() => { if (solveStarting) setStayOnView(false); }, [solveStarting]);
  const solvingForField = busy === 'solve' && !cancellingSolve && !result;
  const runningField = useRunningSolveField(solvingForField, progress, solveView === 'field' || !stayOnView);
  const fieldViewAvailable = Boolean(result?.field_line_plot) || (solvingForField && Boolean(progress?.solved_position));
  useLayoutEffect(() => {
    if (runningField && !stayOnView) setSolveView('field');
  }, [runningField, stayOnView]);
  // A solve that was canceled or failed leaves no field to look at.
  const noFieldToShow = solveView === 'field' && !result && !solvingForField;
  useLayoutEffect(() => { if (noFieldToShow) setSolveView(mesh ? 'mesh' : 'geometry'); }, [mesh, noFieldToShow]);
  const solveRotorCaption = !shownRotorTurn || solveRotorAngleDeg === null
    ? null
    : shownRotorTurn.finished
      ? 'Putting the results together'
      : solvingField
        ? 'Solving the field at each rotor position'
        : progress?.solved_position ? 'Meshing and solving the rotor positions' : 'Meshing the rotor positions';
  useEffect(() => {
    solveViewMemory.stage = { result, mesh, solveView, meshDisplayMode, showMeshEdges, stayOnView };
  });
  const [focusedMeshElementIndex, setFocusedMeshElementIndex] = useState<number | null>(null);
  const [transientNotice, setTransientNotice] = useState<string | null>(null);
  const [analysisDetailsOpen, setAnalysisDetailsOpen] = useState(() => !result);
  const [elementQualityDetailsOpen, setElementQualityDetailsOpen] = useState(() => !result);
  const [runPlanWidth, setRunPlanWidth] = useState(defaultRunPlanWidth);
  // null keeps the stylesheet's rail width until the user drags the handle.
  const [setupWidth, setSetupWidth] = useState<number | null>(null);
  const [resizingPanel, setResizingPanel] = useState<'setup' | 'runPlan' | null>(null);
  const completedResultAvailableRef = useRef(Boolean(result));
  const advancedOptionsRef = useRef<HTMLElement>(null);
  const nonlinearSolverRef = useRef<HTMLButtonElement>(null);
  const fineMeshRef = useRef<HTMLButtonElement>(null);
  const recoveryFocusTargetRef = useRef<HTMLElement | null>(null);
  const [recoveryFocusRequest, setRecoveryFocusRequest] = useState(0);
  const runPlanScrollRef = useRef<HTMLDivElement>(null);
  const runPlanAutoExpandedRef = useRef(false);
  const runPlanUserSizedRef = useRef(false);
  const panelDragRef = useRef<{ panel: 'setup' | 'runPlan'; startX: number; startWidth: number } | null>(null);
  const setupRef = useRef<HTMLElement>(null);
  const runPlanRef = useRef<HTMLElement>(null);
  const solvePlans: Array<{ value: PublicSolvePlanChoice; label: string; meshLabel: string; tradeoff: string; recommended?: boolean }> = [
    { value: 'quick', label: 'Preview', meshLabel: 'Coarse mesh', tradeoff: 'Fast iteration' },
    { value: 'standard', label: 'Standard', meshLabel: 'Medium mesh', tradeoff: 'Balanced', recommended: true },
    { value: 'fine', label: 'High accuracy', meshLabel: 'Fine mesh', tradeoff: 'Finer detail' },
    { value: 'very_fine', label: 'Maximum accuracy', meshLabel: 'Very fine mesh', tradeoff: 'Cogging, convergence' },
  ];
  const elmerAvailable = elmerCapability.available
    && elmerCapability.qualified
    && elmerCapability.adapter_ready;
  const selectedSolverAvailable = selectedSolver === 'magneto2d' || elmerAvailable;
  const sixStepSelected = config.solve_params.excitation_mode === 'ideal_six_step_120';
  const deltaWinding = windingConnection(config) === 'delta';
  const sixStepSupported = config.topology === 'SPM' && selectedSolver === 'magneto2d';
  const solverLabel = selectedSolver === 'elmer' ? 'Elmer FEM' : 'Magneto2D';
  const triangleStator = config.solve_params.mesher === 'triangle';
  // The mesher that runs: MagnetoMesh for Magneto2D, also for a design made for Gmsh, and Gmsh for Elmer.
  // A design saved with Triangle keeps showing it, so it can be switched back.
  const activeMesher: MotorConfig['solve_params']['mesher'] = triangleStator ? 'triangle' : selectedSolver === 'elmer' ? 'gmsh' : 'magnetomesh';
  const madeForGmsh = activeMesher === 'magnetomesh' && config.solve_params.mesher === 'gmsh';
  const veryFineHint = activeMesher === 'magnetomesh'
    ? 'Very fine typically uses about 3× as many elements as Medium.'
    : activeMesher === 'gmsh'
      ? 'Very fine typically uses 3–6× as many elements as Medium.'
      : 'Very fine uses more elements than Medium.';
  const densityChoices: Array<{ value: MotorConfig['solve_params']['mesh_density']; label: string; title?: string }> = [
    { value: 'coarse', label: MESH_DENSITY_LABELS.coarse },
    { value: 'normal', label: MESH_DENSITY_LABELS.normal },
    { value: 'fine', label: MESH_DENSITY_LABELS.fine },
    { value: 'very_fine', label: MESH_DENSITY_LABELS.very_fine, title: `${veryFineHint} Use it to check cogging and mesh convergence.` },
  ];
  // Triangle is offered only where the backend has the Triangle package.
  const triangleOffered = Boolean((config.topology === 'SPM' && !config.geometry_reference && selectedSolver !== 'elmer' && experimentalRotors?.triangleMesher) || triangleStator);
  const magnetomeshChoiceLabel = 'MagnetoMesh';
  const mesherChoices: Array<{ value: MotorConfig['solve_params']['mesher']; label: string; title: string }> = [
    selectedSolver === 'elmer'
      ? { value: 'gmsh', label: 'Gmsh', title: 'Elmer meshes with Gmsh.' }
      : { value: 'magnetomesh', label: magnetomeshChoiceLabel, title: 'The native Rust mesher for Magneto2D.' },
    ...(triangleOffered ? [{ value: 'triangle' as const, label: 'Triangle (experimental)', title: 'Triangle meshes the stator and Gmsh the rotor, joined by a sliding air gap. Full-circle SPM designs only. Requires the optional Triangle package.' }] : []),
  ];
  const meshBuild = config.solve_params.mesh_build ?? 'precise';
  const meshBuildChoices: Array<{ value: MotorConfig['solve_params']['mesh_build']; label: string; title: string }> = [
    { value: 'precise', label: 'Precise', title: 'Places mesh nodes as the benchmark report measured.' },
    { value: 'fast', label: 'Fast', title: 'About 4x faster meshing. Results move at mesh-noise level and are experimental.' },
  ];
  const symmetry = config.solve_params.symmetry ?? 'full';
  const sectorChoiceLabel = 'One sector (Experimental)';
  const symmetryChoices: Array<{ value: MotorConfig['solve_params']['symmetry']; label: string; title: string }> = [
    { value: 'full', label: 'Full motor', title: 'Meshes and solves the whole cross-section, as the benchmark report measured.' },
    { value: 'auto', label: sectorChoiceLabel, title: 'Solves one repeating sector when the geometry and winding repeat. Other designs use the full motor.' },
  ];
  const meshSector = mesh?.mesh_info.sector as { repeats: number; anti_periodic: boolean } | undefined;
  // What is actually solved: a prepared mesh says so; before that, the request does.
  const solvedRegionLabel = meshSector
    ? `1/${meshSector.repeats} sector (Experimental), shown as the full motor`
    : symmetry === 'auto' && !mesh
      ? `${sectorChoiceLabel} if the motor repeats`
      : symmetry === 'auto'
        ? 'Full motor (does not repeat)'
        : 'Full motor';
  const appliedRefinement = mesh?.mesh_info.corner_refinement === true;
  const meshQualitySummary = useMemo(() => summarizePublicMeshQuality(mesh), [mesh]);
  const qualityPasses = Boolean(mesh) && meshQualitySummary.minimum >= meshQualitySummary.threshold;
  // A sector's copies around the motor repeat its elements exactly, so the run plan counts
  // the solved sector, as its Mesh row does (#333).
  const qualityRepeats = meshSector && meshSector.repeats > 1
    && meshQualitySummary.qualities.length === meshSector.repeats * meshElements ? meshSector.repeats : 1;
  const qualityCounts = Object.fromEntries(Object.entries(meshQualitySummary.counts)
    .map(([band, count]) => [band, Math.round(count / qualityRepeats)])) as typeof meshQualitySummary.counts;
  const weakElementCount = Math.round(meshQualitySummary.weakElementIndices.length / qualityRepeats);
  const qualityElementCount = Math.max(1, meshQualitySummary.qualities.length / qualityRepeats);
  const planLabel = config.solve_params.solve_quality === 'custom'
    ? `${lossesFullCycle ? '360° full cycle' : 'Custom'} · ${config.solve_params.rotor_step_deg}° elec`
    : `${solvePlans.find((plan) => plan.value === selectedSolvePlan(config))?.label
      ?? config.solve_params.solve_quality}${lossesSweep !== config ? ` · 360° at ${lossesSweep.solve_params.rotor_step_deg}° for losses` : ''}`;
  const estimatedTimeText = validation
    ? formatRunTimeRange(validation)
    : validationChecking
      ? 'Calculating…'
      : 'Estimate unavailable';
  const validationQualification = qualificationForDisplay(readQualification(validation?.qualification), config);
  const positionsText = validation
    ? analysisPositions(config, validation, selectedSolver)
    : validationChecking
      ? 'Calculating positions…'
      : 'Positions unavailable';
  const electricalFrequencyHz = config.solve_params.rated_speed_rpm * config.rotor.pole_count / 120;
  const outputLabels = [
    ...(config.solve_options.torque_sweep ? ['Torque sweep'] : []),
    ...(config.solve_options.back_emf ? ['Three-phase back EMF'] : []),
    'Flux-density field map',
    ...(config.solve_options.cogging_torque && selectedSolver !== 'elmer' ? ['Cogging torque'] : []),
    ...(config.solve_options.losses_efficiency && selectedSolver !== 'elmer' ? ['Losses & efficiency'] : []),
    ...(config.solve_options.torque_speed_envelope && selectedSolver !== 'elmer' ? ['Torque–speed map'] : []),
  ];
  const torqueMethodLabel = selectedSolver === 'elmer'
    ? 'Arkkio'
    : config.solve_params.torque_method === 'weighted_stress'
    ? 'WST'
    : config.solve_params.torque_method === 'contour'
      ? 'Contour MST'
      : 'Arkkio';
  const nonlinearSolverLabel = selectedSolver === 'elmer'
    ? 'Elmer nonlinear'
    : config.solve_params.nonlinear_solver === 'picard' ? 'Picard' : 'Newton';
  const linearSolverLabel = selectedSolver === 'elmer'
    ? 'UMFPACK'
    : config.solve_params.linear_solver_preconditioner === 'direct'
    ? 'Direct'
    : config.solve_params.linear_solver_preconditioner === 'ic0'
      ? 'IC(0)'
      : 'Jacobi';
  const meshDensityLabel = densityChoices.find((choice) => choice.value === config.solve_params.mesh_density)?.label
    ?? config.solve_params.mesh_density.replace('_', ' ');
  const currentEnabled = selectedAnalyses(config, selectedSolver).some((key) => key === 'torque_sweep' || key === 'losses_efficiency');
  const mapEnabled = selectedSolver !== 'elmer' && config.solve_options.torque_speed_envelope;
  const operatingSummary = currentEnabled ? [
    sixStepSelected ? 'Six-step 120°' : 'Sinusoidal',
    `${Number(config.solve_params.current_amplitude_A.toFixed(2))} A ${sixStepSelected ? 'plateau' : config.solve_params.current_amplitude_convention}`,
    `${config.solve_params.rated_speed_rpm} rpm`,
  ].join(' · ') : `${mapEnabled ? 'Map current limits' : 'No current'} · ${config.solve_params.rated_speed_rpm} rpm`;
  const selectedPreset = selectedSolvePlan(config);
  // Advanced options can override the preset density without changing the sweep.
  const planSummary = [planLabel, `${meshDensityLabel} mesh`, estimatedTimeText].filter(Boolean).join(' · ');
  const advancedSummary = `${torqueMethodLabel} · ${nonlinearSolverLabel} · ${linearSolverLabel} · ${meshDensityLabel}${activeMesher === 'magnetomesh' ? ' · MagnetoMesh' : meshBuild === 'fast' ? ' · Fast mesh' : ''} · ${symmetry === 'auto' ? sectorChoiceLabel : 'Full motor'}`;
  const runReady = Boolean(mesh)
    && Boolean(validation?.valid)
    && selectedSolverAvailable
    && !validationChecking
    && !validationError
    && qualityPasses
    && (!sixStepSelected || sixStepSupported);
  const solveInProgress = busy === 'solve';
  const convergenceFailed = Boolean(error) && errorDetails?.error_code === 'NONLINEAR_CONVERGENCE_FAILED';
  const reviewDesignForConvergence = config.solve_params.nonlinear_solver === 'newton'
    && ['fine', 'very_fine'].includes(config.solve_params.mesh_density);
  const convergenceTip = config.solve_params.nonlinear_solver === 'picard'
    ? 'In Advanced options, change Nonlinear solver to Newton, then run the analysis again.'
    : reviewDesignForConvergence
      ? 'Newton and a fine mesh are already selected. Review the geometry and steel B–H curve, especially near saturation, before retrying.'
      : 'Try a finer mesh: in Advanced options, choose Fine or Very fine under Mesh preparation (the mesh is rebuilt at once), then rerun. If it still fails, review the geometry and steel B–H curve.';
  const openConvergenceSettings = () => {
    recoveryFocusTargetRef.current = config.solve_params.nonlinear_solver === 'picard'
      ? nonlinearSolverRef.current
      : fineMeshRef.current;
    setAdvancedOpen(true);
    setRecoveryFocusRequest((request) => request + 1);
  };
  // A shown result stays viewable while a mesh is prepared for the next run
  // (as when a saved run is opened); Run again waits for the mesh.
  const completedAnalysisAvailable = Boolean(result) && (busy === null || busy === 'mesh');
  const finalizingResults = solveInProgress && isPublicSolveFinalizing(progress);
  // A torque curve holds the solver until it ends, so a solve started meanwhile would only be refused.
  const [thermalJob, setThermalJob] = useState(currentThermalJob);
  useEffect(() => subscribeThermalJob(setThermalJob), []);
  const thermalCurveRunning = thermalJob?.phase === 'running';
  const runDisabled = busy === 'mesh'
    || (busy !== 'solve' && busy !== 'field' && (!runReady || thermalCurveRunning));
  // Mesh settings re-mesh on their own; with no mesh and nothing running (the guided setup
  // skipped it, or the last attempt failed) the run button prepares one, then becomes
  // Run analysis (#333).
  const meshNeeded = !mesh && busy === null && !cancellingSolve;
  const meshActionLabel = error ? 'Regenerate mesh' : 'Prepare mesh';
  // [tag label, popover heading]
  const [runReadinessTag, runReadinessTitle] = cancellingSolve
    ? ['Stopping', 'Stopping the analysis']
    : solveInProgress
    ? finalizingResults
      ? ['Finalizing', 'Finalizing results']
      : ['Running', 'Analysis in progress']
    : busy === 'mesh'
      ? ['Meshing', 'Meshing…']
      : validationChecking
        ? ['Checking', 'Checking setup']
        // A finished run reads Complete here as it does beside the Run button (#348).
        : result
          ? ['Complete', 'Analysis complete']
          : runReady
            ? ['Ready to run', 'Ready to run']
            : ['Needs review', 'Review before running'];
  const runReadinessTone: StatusTagTone = solveInProgress || busy === 'mesh'
    ? 'running'
    : runReady
      ? 'good'
      : validationError || validation?.valid === false
        ? 'warning'
        : 'info';
  const runReadinessCopy = validationError
    ? validationError
    : cancellingSolve
      ? 'Stopping the solver. This can take a few seconds while a mesh is being built.'
    : solveInProgress
      ? finalizingResults
        ? 'The rotor sweep is complete. The solver is assembling waveforms, metrics, field plots, and the saved run.'
        : 'The local solver is active. Live position and waveform progress appears below.'
      : !selectedSolverAvailable
        ? elmerCapability.reason || 'Install the qualified Elmer 26.2 runtime to enable this solver.'
      : sixStepSelected && !sixStepSupported
        ? 'Ideal six-step excitation requires an inner-rotor SPM design and the built-in Magneto2D solver.'
      : runReady
      ? `${planLabel} · ${positionsText} · ${estimatedTimeText}`
      : validation?.errors[0]?.message ?? 'Complete the mesh and input checks to enable the analysis.';
  const actionTone: 'good' | 'info' | 'warning' = error || validationError || validation?.valid === false
    ? 'warning'
    : runReady
      ? 'good'
      : 'info';
  // [tag label, popover heading]
  const [actionTag, actionStatus] = error
    ? convergenceFailed
      ? ['Convergence failed', 'Convergence failed — review solver settings']
      : ['Needs review', 'Review the request details before running']
    : cancellingSolve
      ? ['Stopping', 'Stopping the analysis']
    : busy === 'solve'
      ? finalizingResults
        ? ['Finalizing', 'Preparing playback and saving results']
        : ['Running', 'Analysis running locally']
      : busy === 'mesh'
        ? ['Meshing', 'Meshing…']
        : busy === 'field'
          ? ['Stator field', 'Computing the stator-only field']
          : result
            ? ['Complete', 'Analysis complete — view your results']
            : validationError
              ? ['No estimate', 'Run estimate unavailable — check the local backend']
              : validationChecking
                ? ['Checking', 'Checking inputs and estimating the run']
                : runReady
                  ? ['Ready to run', 'Ready to run']
                  : mesh
                    ? ['Needs review', 'Review the setup before running']
                    : ['Mesh needed', 'Prepare a mesh to continue'];
  const actionTagTone: StatusTagTone = actionTone === 'warning'
    ? 'warning'
    : busy !== null
      ? 'running'
      : actionTone;
  const actionDetails = error
    ? convergenceFailed ? errorDetails?.message ?? error : error
    : runReadinessCopy;

  useEffect(() => {
    // A cleared notice (a new run starts) hides the toast too: the cleanup below
    // cancels its 4 s timer, which otherwise left it up through the next run.
    if (!notice) {
      setTransientNotice(null);
      return undefined;
    }
    setTransientNotice(notice);
    const timer = window.setTimeout(() => setTransientNotice(null), 4_000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (!advancedOpen) return undefined;
    const animationFrame = window.requestAnimationFrame(() => {
      const recoveryTarget = recoveryFocusTargetRef.current;
      recoveryFocusTargetRef.current = null;
      recoveryTarget?.focus({ preventScroll: true });
      (recoveryTarget ?? advancedOptionsRef.current)?.scrollIntoView({
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
        block: recoveryTarget ? 'center' : 'start',
      });
    });
    return () => window.cancelAnimationFrame(animationFrame);
  }, [advancedOpen, recoveryFocusRequest]);

  useEffect(() => {
    if (config.solve_params.solve_quality === 'custom') setCustomSweepOpen(true);
  }, [config.solve_params.solve_quality]);

  useEffect(() => {
    if (viewedMeshRef.current === mesh && viewedResultRef.current === result) return;
    const meshChanged = viewedMeshRef.current !== mesh;
    const resultChanged = viewedResultRef.current !== result;
    viewedMeshRef.current = mesh;
    viewedResultRef.current = result;
    if (meshChanged) {
      setFocusedMeshElementIndex(null);
      setMeshDisplayMode('geometry');
    }
    if (!result && mesh) setSolveView('mesh');
    if (resultChanged && result && !stayOnView) setSolveView('field');
  }, [mesh, result]);

  useEffect(() => {
    const resultAvailable = Boolean(result);
    if (resultAvailable === completedResultAvailableRef.current) return;
    setAnalysisDetailsOpen(!resultAvailable);
    setElementQualityDetailsOpen(!resultAvailable);
    completedResultAvailableRef.current = resultAvailable;
  }, [result]);

  useEffect(() => {
    // A failed retry may restore an earlier result. Keep the new failure visible
    // even when completed results normally collapse this section.
    if (error) setAnalysisDetailsOpen(true);
  }, [error, result]);

  // Selecting Stator runs a stator-only sweep that reports in this section's
  // live card, as a solve does, while the completed result stays. Open the
  // section for it and put it back afterwards; a failure stays open (above).
  const analysisOpenBeforeFieldRef = useRef<boolean | null>(null);
  useEffect(() => {
    if (busy === 'field') {
      if (analysisOpenBeforeFieldRef.current !== null) return;
      analysisOpenBeforeFieldRef.current = analysisDetailsOpen;
      setAnalysisDetailsOpen(true);
      window.requestAnimationFrame(() => runPlanScrollRef.current?.scrollTo({ top: 0 }));
      return;
    }
    if (analysisOpenBeforeFieldRef.current === null) return;
    if (!error) setAnalysisDetailsOpen(analysisOpenBeforeFieldRef.current);
    analysisOpenBeforeFieldRef.current = null;
  }, [analysisDetailsOpen, busy, error]);

  useEffect(() => {
    if (!solveViewportExpanded) return undefined;
    const restoreOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setSolveViewportExpanded(false);
    };
    window.addEventListener('keydown', restoreOnEscape);
    return () => window.removeEventListener('keydown', restoreOnEscape);
  }, [solveViewportExpanded]);

  // Each side panel's limit leaves the viewport its reserve beside the other
  // panel's rendered width, read from the DOM so window-resize handlers see the
  // current layout.
  const renderedWidth = (panel: HTMLElement | null, fallback: number) => panel?.offsetWidth || fallback;
  const maxRunPlanWidth = () => typeof window === 'undefined'
    ? RUN_PLAN_MAX_WIDTH
    : Math.max(RUN_PLAN_MIN_WIDTH, Math.min(
      RUN_PLAN_MAX_WIDTH,
      window.innerWidth - renderedWidth(setupRef.current, RUN_PLAN_MIN_WIDTH) - SOLVE_STAGE_RESERVE,
    ));
  const clampRunPlanWidth = (value: number) => Math.max(RUN_PLAN_MIN_WIDTH, Math.min(maxRunPlanWidth(), value));
  const maxSetupWidth = () => typeof window === 'undefined'
    ? SETUP_MAX_WIDTH
    : Math.max(SETUP_MIN_WIDTH, Math.min(
      SETUP_MAX_WIDTH,
      window.innerWidth - renderedWidth(runPlanRef.current, RUN_PLAN_MIN_WIDTH) - SOLVE_STAGE_RESERVE,
    ));
  const clampSetupWidth = (value: number) => Math.max(SETUP_MIN_WIDTH, Math.min(maxSetupWidth(), value));

  useEffect(() => {
    const syncPanelWidths = () => {
      setSetupWidth((width) => width === null ? null : clampSetupWidth(width));
      if (runPlanUserSizedRef.current) {
        setRunPlanWidth((width) => clampRunPlanWidth(width));
        return;
      }
      setRunPlanWidth(runPlanAutoExpandedRef.current
        ? clampRunPlanWidth(RUN_PLAN_ACTIVE_WIDTH)
        : defaultRunPlanWidth());
    };
    window.addEventListener('resize', syncPanelWidths);
    return () => window.removeEventListener('resize', syncPanelWidths);
  }, []);

  const handleRunPlanResizeStart = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    runPlanAutoExpandedRef.current = false;
    runPlanUserSizedRef.current = true;
    panelDragRef.current = { panel: 'runPlan', startX: event.clientX, startWidth: runPlanWidth };
    setResizingPanel('runPlan');
  };
  const handleRunPlanResizeKey = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const keyWidths: Partial<Record<string, number>> = {
      ArrowLeft: runPlanWidth + RUN_PLAN_RESIZE_STEP,
      ArrowRight: runPlanWidth - RUN_PLAN_RESIZE_STEP,
      Home: RUN_PLAN_MIN_WIDTH,
      End: maxRunPlanWidth(),
    };
    const nextWidth = keyWidths[event.key];
    if (nextWidth === undefined) return;
    event.preventDefault();
    runPlanAutoExpandedRef.current = false;
    runPlanUserSizedRef.current = true;
    setRunPlanWidth(clampRunPlanWidth(nextWidth));
  };

  const resetRunPlanWidth = () => {
    runPlanAutoExpandedRef.current = false;
    runPlanUserSizedRef.current = false;
    setRunPlanWidth(defaultRunPlanWidth());
  };

  // The setup handle sits on the panel's right edge, so it grows rightwards.
  const handleSetupResizeStart = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    panelDragRef.current = {
      panel: 'setup',
      startX: event.clientX,
      startWidth: renderedWidth(setupRef.current, SETUP_MIN_WIDTH),
    };
    setResizingPanel('setup');
  };
  const handleSetupResizeKey = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const currentWidth = renderedWidth(setupRef.current, SETUP_MIN_WIDTH);
    const keyWidths: Partial<Record<string, number>> = {
      ArrowRight: currentWidth + RUN_PLAN_RESIZE_STEP,
      ArrowLeft: currentWidth - RUN_PLAN_RESIZE_STEP,
      Home: SETUP_MIN_WIDTH,
      End: maxSetupWidth(),
    };
    const nextWidth = keyWidths[event.key];
    if (nextWidth === undefined) return;
    event.preventDefault();
    setSetupWidth(clampSetupWidth(nextWidth));
  };

  const handleStartSolve = () => {
    runPlanAutoExpandedRef.current = true;
    setAnalysisDetailsOpen(true);
    setRunPlanWidth((currentWidth) => Math.max(
      currentWidth,
      clampRunPlanWidth(RUN_PLAN_ACTIVE_WIDTH),
    ));
    window.requestAnimationFrame(() => {
      runPlanScrollRef.current?.scrollTo({
        top: 0,
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
      });
    });
    onStartSolve();
  };

  useEffect(() => {
    if (!resizingPanel) return undefined;
    const handlePointerMove = (event: PointerEvent) => {
      if (!panelDragRef.current) return;
      const { panel, startX, startWidth } = panelDragRef.current;
      if (panel === 'setup') setSetupWidth(clampSetupWidth(startWidth + event.clientX - startX));
      else setRunPlanWidth(clampRunPlanWidth(startWidth + startX - event.clientX));
    };
    const handlePointerUp = () => {
      panelDragRef.current = null;
      setResizingPanel(null);
    };
    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);
    window.addEventListener('pointercancel', handlePointerUp);
    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
      window.removeEventListener('pointercancel', handlePointerUp);
    };
  }, [resizingPanel]);

  const solveViewportSwitch = (
    <div className="public-solve-view-switch" role="group" aria-label="Solve viewport">
      <button type="button" aria-pressed={solveView === 'geometry'} onClick={() => openSolveView('geometry')}>Geometry</button>
      <button type="button" aria-pressed={solveView === 'mesh'} disabled={!mesh} onClick={() => openSolveView('mesh')}>Mesh</button>
      <button type="button" aria-label="Field solution" aria-pressed={solveView === 'field'} disabled={!fieldViewAvailable} onClick={() => openSolveView('field')}><span className="public-solve-tab-long">Field solution</span><span className="public-solve-tab-short" aria-hidden="true">Field</span></button>
    </div>
  );

  return (
    <div className="public-solve-stage">
      {/* Updates show in a thin banner under the top bar that takes its own
          space, so they never cover the view tabs (owner QA of #64). */}
      {transientNotice && (
        <div className="public-solve-banner" role="status">
          <StatusGlyph tone="good" />
          <span>{transientNotice}</span>
          <button type="button" aria-label="Dismiss update" onClick={() => setTransientNotice(null)}>×</button>
        </div>
      )}
    <div className={`public-solve-workspace${resizingPanel === 'runPlan' ? ' is-resizing-run-plan' : ''}${resizingPanel === 'setup' ? ' is-resizing-setup' : ''}${solveInProgress ? ' is-run-plan-focused' : ''}${solveViewportExpanded ? ' is-viewport-expanded' : ''}${guidedActive ? ' has-guided-setup' : ''}`}>
      <aside
        ref={setupRef}
        className="public-solve-setup"
        style={setupWidth === null ? undefined : { width: setupWidth, minWidth: setupWidth }}
      >
        <div
          className="public-solve-setup-resizer"
          role="separator"
          aria-label="Resize analysis setup panel"
          aria-orientation="vertical"
          aria-valuemin={SETUP_MIN_WIDTH}
          aria-valuemax={maxSetupWidth()}
          aria-valuenow={Math.round(setupWidth ?? defaultRunPlanWidth())}
          tabIndex={0}
          title="Drag to resize setup panel"
          onDoubleClick={() => setSetupWidth(null)}
          onKeyDown={handleSetupResizeKey}
          onPointerDown={handleSetupResizeStart}
        />
        <div className="public-solve-setup-frame">
        <div className="mesh-panel-header"><span className="mesh-panel-header-title">Analysis setup</span></div>
        <div className="public-setup-mode" role="tablist" aria-label="Setup shown">
          <button type="button" role="tab" aria-selected={setupMode === 'em'} className={setupMode === 'em' ? 'active' : ''} onClick={() => setSetupMode('em')}>Electromagnetic</button>
          <button type="button" role="tab" aria-selected={setupMode === 'thermal'} className={setupMode === 'thermal' ? 'active' : ''} onClick={() => setSetupMode('thermal')}>Thermal</button>
        </div>
        <div className="public-solve-setup-scroll">
        <div className="public-setup-mode-body" hidden={setupMode !== 'em'}>
        {runSetupControl}
        {elmerCapability.feature_enabled && <ParameterSectionBlock id="solver" label="Solver" summary={selectedSolver === 'elmer' ? 'Elmer FEM' : 'Magneto2D · built in'} active={openSetupSection === 'solver'} onToggle={toggleSetupSection} className="public-solver-section">
          <div className="public-solver-selector" role="radiogroup" aria-label="Electromagnetic solver">
            <button
              type="button"
              role="radio"
              aria-checked={selectedSolver === 'magneto2d'}
              className={selectedSolver === 'magneto2d' ? 'active' : ''}
              disabled={busy !== null}
              onClick={() => onSolverChange('magneto2d')}
            >
              <span><strong>Magneto2D</strong><em>Built in</em></span>
              <small>Fast native field solve</small>
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={selectedSolver === 'elmer'}
              aria-disabled={!elmerAvailable || busy !== null || sixStepSelected || Boolean(config.geometry_reference)}
              className={selectedSolver === 'elmer' ? 'active' : ''}
              disabled={!elmerAvailable || busy !== null || sixStepSelected || Boolean(config.geometry_reference)}
              title={config.geometry_reference
                ? 'The Pyleecan reference uses the native Magneto2D solver and its embedded steel curve.'
                : sixStepSelected
                ? 'Ideal six-step excitation uses Magneto2D in the MVP.'
                : !elmerAvailable
                  ? elmerCapability.reason || 'Qualified Elmer 26.2 runtime not detected.'
                  : undefined}
              onClick={() => onSolverChange('elmer')}
            >
              <span><strong>Elmer FEM</strong><em>{elmerAvailable ? 'Detected' : 'Not detected'}</em></span>
              <small>{elmerAvailable ? `Version ${elmerCapability.solver_version || '26.2'}` : 'Install Elmer 26.2 to enable'}</small>
            </button>
          </div>
          {!elmerAvailable && <p className="public-solver-diagnostic">{elmerCapability.reason || 'Qualified Elmer 26.2 runtime not detected.'}</p>}
        </ParameterSectionBlock>}
        <ParameterSectionBlock id="operating" label="Operating point" summary={operatingSummary} active={openSetupSection === 'operating'} onToggle={toggleSetupSection} guide="solve-operating">
          {reference && <p className="public-design-notice">{reference.solveNotice(config)}</p>}
          {reference?.affiliationNotice && <p className="public-design-notice">{reference.affiliationNotice}</p>}
          <div className="public-excitation-selector" role="radiogroup" aria-label="Stator excitation">
            <button
              type="button"
              role="radio"
              aria-checked={!sixStepSelected}
              className={!sixStepSelected ? 'active' : ''}
              disabled={busy !== null}
              onClick={() => onSolveSettingChange('excitation_mode', 'sinusoidal')}
            >
              <strong>Sinusoidal</strong>
              <small>Three-phase rotating field</small>
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={sixStepSelected}
              aria-disabled={config.topology !== 'SPM' || deltaWinding || busy !== null}
              className={sixStepSelected ? 'active' : ''}
              disabled={config.topology !== 'SPM' || deltaWinding || busy !== null}
              title={config.topology !== 'SPM'
                ? 'Choose an SPM topology to enable ideal six-step excitation.'
                : deltaWinding ? 'Six-step drive supports wye windings only. Set Design → Winding → Connection to Wye to use it.' : undefined}
              onClick={() => onSolveSettingChange('excitation_mode', 'ideal_six_step_120')}
            >
              <strong>Ideal six-step (120°)</strong>
              <small>Two phases conduct per sector</small>
            </button>
          </div>
          {!currentEnabled && <p className="public-design-notice">The selected analyses use zero current. Select Torque or Losses & efficiency to use the phase-current settings.</p>}
          <NumberRow label={sixStepSelected ? 'Conducting phase current' : deltaWinding ? 'Winding Current' : 'Phase Current'} value={config.solve_params.current_amplitude_A} unit={sixStepSelected ? 'A plateau' : `A ${config.solve_params.current_amplitude_convention}`} min={0} max={1000} step={0.5} hint={deltaWinding ? DELTA_WINDING_CURRENT_HINT : undefined} disabled={busy !== null || !currentEnabled} onChange={(value) => onSolveSettingChange('current_amplitude_A', value)} />
          {deltaWinding && !sixStepSelected && <div className="param-row public-param-row public-derived-row" title="A delta's line current is √3 times its winding current.">
            <span className="param-label">Line Current<small>calc</small></span>
            <strong>{Number((config.solve_params.current_amplitude_A * lineCurrentPerWinding('delta')).toPrecision(3))} A {config.solve_params.current_amplitude_convention}</strong>
          </div>}
          {sixStepSelected && <NumberRow label="Commutation advance" value={config.solve_params.commutation_advance_deg} unit="electrical degrees" min={-180} max={180} step={1} disabled={busy !== null} onChange={(value) => onSolveSettingChange('commutation_advance_deg', value)} />}
          <NumberRow label="Rated Speed" value={config.solve_params.rated_speed_rpm} unit="rpm" min={0} max={30000} step={50} disabled={busy !== null} onChange={(value) => onSolveSettingChange('rated_speed_rpm', value)} />
          <NumberRow label="DC bus voltage" value={designDcBusV(config)} unit="V" min={1} max={2000} step={1} hint="The supply voltage at the inverter. It limits the speed the torque–speed map can reach; the solved torque is unchanged." disabled={busy !== null} onChange={(value) => onSolveSettingChange('motor_input_dc_bus_V', value)} />
          <NumberRow label="Mechanical loss" value={config.solve_params.mechanical_loss_W ?? 0} unit="W" min={0} max={100000} step={1} hint="Bearing friction and air drag in watts. This reduces shaft power and efficiency." disabled={busy !== null} onChange={(value) => onSolveSettingChange('mechanical_loss_W', value)} />
          <NumberRow label="Reference speed" entryOptional value={config.solve_params.mechanical_reference_speed_rpm ?? 0}
            unit="rpm" min={0} max={100000} step={1} disabled={busy !== null}
            hint="Enter the speed at which mechanical loss was measured, or leave 0 for constant loss."
            onChange={(value) => onSolveSettingChange('mechanical_reference_speed_rpm', value)} />
          {config.solve_params.mechanical_reference_speed_rpm != null &&
            <NumberRow label="Air drag share" entryOptional value={airDragPercent(config.solve_params.mechanical_air_drag_share)}
              unit="%" min={0} max={100} step={1} disabled={busy !== null}
              hint="The percentage at the reference speed that grows with speed cubed. The rest grows in proportion to speed."
              onChange={(value) => onSolveSettingChange('mechanical_air_drag_share', value / 100)} />}
          {config.geometry_reference === 'pyleecan_prius_2004' && <SelectRow label="Magnet temp" value={String(config.solve_params.magnet_temperature_C ?? 20)} disabled={busy !== null}
            choices={[{ value: '20', label: '20 °C reference' }, { value: '60', label: '60 °C reference' }]}
            onChange={value => onSolveSettingChange('magnet_temperature_C', Number(value))} />}
          {reference?.magnetTemperaturesC && <SelectRow label="Magnet temp" value={String(config.solve_params.magnet_temperature_C ?? reference.magnetTemperaturesC[0])} disabled={busy !== null}
            choices={reference.magnetTemperaturesC.map(value => ({ value: String(value), label: `${value} °C` }))}
            onChange={value => onSolveSettingChange('magnet_temperature_C', Number(value))} />}
          {!config.geometry_reference && (() => {
            const grade = config.materials.magnet_grade;
            const temperature = config.solve_params.magnet_temperature_C ?? 20;
            const remanence = materials.models?.[grade]?.properties?.remanence_T;
            const view = magnetTemperatureView(grade, typeof remanence === 'number' ? remanence : null, temperature, validationQualification?.status === 'qualified');
            return (
              <>
                <NumberRow
                  label="Magnet temp"
                  value={temperature}
                  unit="°C"
                  min={view.range?.[0] ?? 20}
                  max={view.range ? Math.floor(view.range[1]) : 20}
                  step={5}
                  hint="Magnet temperature for the solve. Br falls with temperature by the grade's cited coefficient, lowering back EMF and torque; 20 °C uses the catalogue values."
                  disabled={busy !== null || !view.available}
                  onChange={(value) => onSolveSettingChange('magnet_temperature_C', value)}
                />
                <p className="public-magnet-temperature-note">{view.note}</p>
                {view.status && (
                  <p className="public-magnet-temperature-note">
                    <StatusBadge status={view.status.status} /> Derating: {view.status.reason}
                  </p>
                )}
                {view.warning && <p className="public-magnet-temperature-note is-warning" role="note">{view.warning}</p>}
              </>
            );
          })()}
          <div className="public-derived-operating-point" aria-label="Derived operating point">
            <span>{formatNumber(electricalFrequencyHz, 0)} Hz electrical</span>
            <span>{sixStepSelected ? `${config.solve_params.commutation_advance_deg.toFixed(0)}° commutation advance` : `${config.solve_params.current_angle_deg.toFixed(0)}° current angle`}</span>
            <span>{sixStepSelected ? 'Wye · plateau current' : `${config.solve_params.current_amplitude_convention.toUpperCase()} ${deltaWinding ? 'winding' : 'phase'} current`}</span>
          </div>
          {sixStepSelected && <div className="public-six-step-limitation" role="note"><strong>Phase connection: Wye (MVP)</strong><span>Ideal current excitation only — no PWM, switching ripple, Hall timing, dead time, or ESC dynamics.</span></div>}
        </ParameterSectionBlock>
        <ParameterSectionBlock id="analysis" label="Analysis" summary={analysisSummary(config, selectedSolver)} active={openSetupSection === 'analysis'} attention={selectedAnalyses(config, selectedSolver).length === 0} onToggle={toggleSetupSection} guide="solve-analysis">
          <AnalysisOptions config={config} solver={selectedSolver} busy={busy !== null} coggingPositions={validation?.cogging_positions_per_period} onChange={onAnalysisChange} onTorqueSpeedChange={onTorqueSpeedChange} />
        </ParameterSectionBlock>
        <ParameterSectionBlock id="plan" label="Accuracy plan" summary={planSummary} active={openSetupSection === 'plan'} onToggle={toggleSetupSection} guide="solve-plan">
          <div className="public-solve-plan-frame"><div className="public-choice-row public-solve-plan-choices">
            {solvePlans.map((plan) => (
              <button
                type="button"
                className={selectedPreset === plan.value ? 'active' : ''}
                aria-pressed={selectedPreset === plan.value}
                disabled={busy !== null}
                onClick={() => {
                  setCustomSweepOpen(false);
                  onSolvePlanChange(plan.value);
                }}
                key={plan.value}
              >
                {plan.recommended && <em>Recommended</em>}
                <span>{plan.label}</span>
                <small>{plan.meshLabel}</small>
                <small>{selectedPreset === plan.value && validation
                  ? estimatedTimeText
                  : plan.tradeoff}</small>
              </button>
            ))}
          </div></div>
          <div className={`public-custom-sweep${config.solve_params.solve_quality === 'custom' ? ' active' : ''}`}>
            <button
              type="button"
              className="public-custom-sweep-toggle"
              aria-expanded={customSweepOpen}
              aria-controls="public-custom-sweep-controls"
              disabled={busy !== null}
              onClick={() => {
                const nextOpen = !customSweepOpen;
                setCustomSweepOpen(nextOpen);
                if (nextOpen && config.solve_params.solve_quality !== 'custom') {
                  onCustomSweepChange(PUBLIC_CUSTOM_SWEEP_DEFAULT_STEP_DEG);
                }
              }}
            >
              <span>{lossesFullCycle ? 'Full-cycle step' : 'Custom...'}</span>
              <small>Choose the electrical-angle step</small>
              <i aria-hidden="true">{customSweepOpen ? '▴' : '▾'}</i>
            </button>
            {customSweepOpen && (
              <div className="public-custom-sweep-body" id="public-custom-sweep-controls">
                <NumberRow
                  label="Step Size (° elec)"
                  value={config.solve_params.solve_quality === 'custom'
                    ? config.solve_params.rotor_step_deg
                    : PUBLIC_CUSTOM_SWEEP_DEFAULT_STEP_DEG}
                  min={PUBLIC_CUSTOM_SWEEP_MIN_STEP_DEG}
                  max={PUBLIC_CUSTOM_SWEEP_MAX_STEP_DEG}
                  step={0.5}
                  disabled={busy !== null}
                  onChange={onCustomSweepChange}
                />
                <div className="public-custom-sweep-estimate" aria-live="polite">
                  <strong>{validation
                    ? analysisPositions(config, validation, selectedSolver)
                    : validationChecking
                      ? 'Calculating…'
                      : 'Unavailable'}</strong>
                  <span>{estimatedTimeText}</span>
                  <small>{config.solve_options.torque_sweep || config.solve_options.losses_efficiency ? 'Loaded electrical sweep' : config.solve_options.back_emf ? 'No-current electrical sweep' : 'One cogging period'}</small>
                </div>
              </div>
            )}
          </div>
          {selectedPreset === 'quick' && (
            <p className="public-plan-advisory">Preview is intended for iteration, not final result sign-off.</p>
          )}

        </ParameterSectionBlock>
        <ParameterSectionBlock id="advanced" label="Advanced options" summary={advancedSummary} active={advancedOpen} attention={convergenceFailed} onToggle={toggleSetupSection} sectionRef={advancedOptionsRef} className="public-advanced-options">
          <div className="public-advanced-body">
            <section className="public-advanced-section public-advanced-mesh-section" aria-labelledby="public-mesh-preparation-heading">
              <span className="public-section-kicker" id="public-mesh-preparation-heading">Mesh preparation</span>
              <div className="mesh-segmented-control">{densityChoices.map((choice) => <button ref={choice.value === 'fine' ? fineMeshRef : undefined} type="button" className={config.solve_params.mesh_density === choice.value ? 'active' : ''} aria-pressed={config.solve_params.mesh_density === choice.value} disabled={busy !== null} title={choice.title} onClick={() => onMeshSettingChange('mesh_density', choice.value)} key={choice.value}>{choice.label}</button>)}</div>
              {config.solve_params.mesh_density === 'very_fine' && <p className="public-mesh-build-note">{veryFineHint} Solves take longer and saved runs are larger. Use Very fine to check cogging and mesh convergence.</p>}
              <label className="public-check-row"><input type="checkbox" checked={config.solve_params.corner_refinement} disabled={busy !== null} onChange={(event) => onMeshSettingChange('corner_refinement', event.target.checked)} /> Corner refinement</label>
              <div className="public-mesh-build" role="group" aria-labelledby="public-mesher-label">
                <span id="public-mesher-label">Mesher</span>
                <div className="mesh-segmented-control">{mesherChoices.map((choice) => <button type="button" className={activeMesher === choice.value ? 'active' : ''} aria-pressed={activeMesher === choice.value} title={choice.title} disabled={busy !== null || selectedSolver === 'elmer'} onClick={() => onMeshSettingChange('mesher', choice.value)} key={choice.value}>{choice.label}</button>)}</div>
              </div>
              {triangleStator && <p className="public-mesh-build-note">Triangle meshes the stator. Gmsh meshes the rotor. A sliding air gap connects them across the full motor. Requires the optional Triangle package.</p>}
              {madeForGmsh && <p className="public-mesh-build-note" role="note">This design was made for the Gmsh mesher. coilEM meshes it with MagnetoMesh instead, so its values can differ slightly from an earlier Gmsh run.</p>}
              {activeMesher !== 'magnetomesh' && <>
                <div className="public-mesh-build" role="group" aria-labelledby="public-mesh-build-label">
                  <span id="public-mesh-build-label">Mesh build</span>
                  <div className="mesh-segmented-control">{meshBuildChoices.map((choice) => <button type="button" className={meshBuild === choice.value ? 'active' : ''} aria-pressed={meshBuild === choice.value} title={choice.title} disabled={busy !== null} onClick={() => onMeshSettingChange('mesh_build', choice.value)} key={choice.value}>{choice.label}</button>)}</div>
                </div>
                {activeMesher === 'gmsh' && meshBuild === 'fast' && <p className="public-mesh-build-note">About 4× faster meshing. Results move at mesh-noise level and are marked experimental.</p>}
              </>}
              <div className="public-mesh-build" role="group" aria-labelledby="public-solve-symmetry-label">
                <span id="public-solve-symmetry-label">Solved region</span>
                <div className="mesh-segmented-control">{symmetryChoices.map((choice) => <button type="button" className={symmetry === choice.value ? 'active' : ''} aria-pressed={symmetry === choice.value} title={choice.title} disabled={busy !== null || selectedSolver === 'elmer' || triangleStator} onClick={() => onMeshSettingChange('symmetry', choice.value)} key={choice.value}>{choice.label}</button>)}</div>
              </div>
              {meshSector && <p className="public-mesh-build-note">This motor repeats {meshSector.repeats} times: one sector of {Number(mesh?.mesh_info.num_triangles ?? 0).toLocaleString()} triangles is solved. In the Mesh view the solved sector is bright and its copies around the motor are dimmed. While the rotor turns the whole motor is drawn; stop it to see the sector solved at that angle.</p>}
              {symmetry === 'auto' && !meshSector && mesh && <p className="public-mesh-build-note">This motor is solved in full{typeof mesh.mesh_info.sector_fallback_reason === 'string' ? `: ${mesh.mesh_info.sector_fallback_reason}` : ''}.</p>}
              {symmetry === 'auto' && <p className="public-mesh-build-note">Shows the full motor after solving one repeating sector. Designs with no repeating sector use a full-motor solve. Release qualification covers full-motor solves.</p>}
              {sectorCoggingNote(config, selectedSolver) && <p className="public-plan-advisory" role="note">{sectorCoggingNote(config, selectedSolver)}</p>}
            </section>
            <section className="public-advanced-section public-advanced-controls-section" aria-labelledby="public-electromagnetic-controls-heading">
              <span className="public-section-kicker" id="public-electromagnetic-controls-heading">Electromagnetic controls</span>
              {selectedSolver === 'elmer' ? (
                <div className="public-elmer-profile-note">
                  <strong>Qualified Elmer 26.2 profile</strong>
                  <span>Arkkio torque · nonlinear relaxation · direct UMFPACK · remesh per rotor position</span>
                  <small>These numerical controls are fixed so Elmer and Magneto2D comparisons remain reproducible.</small>
                </div>
              ) : <>
                <dl className="public-solver-settings" aria-label="Solver settings">
                  <div><dt>Torque method</dt><dd>WST</dd></div>
                  <div><dt>Linear solver</dt><dd>Direct Cholesky</dd></div>
                </dl>
                <div className="param-row public-param-row public-choice-row public-nonlinear-choice" role="group" aria-label="Nonlinear solver">
                  <span className="param-label">Nonlinear solver</span>
                  <span className="public-param-choices">
                    <span className="public-recommended-choice">
                      <small id="public-newton-recommendation">Recommended</small>
                      <button type="button" ref={nonlinearSolverRef} aria-describedby="public-newton-recommendation" aria-pressed={config.solve_params.nonlinear_solver === 'newton'} disabled={busy !== null} onClick={() => { if (config.solve_params.nonlinear_solver !== 'newton') onSolveSettingChange('nonlinear_solver', 'newton'); }}>Newton</button>
                    </span>
                    <button type="button" aria-pressed={config.solve_params.nonlinear_solver === 'picard'} disabled={busy !== null} onClick={() => { if (config.solve_params.nonlinear_solver !== 'picard') onSolveSettingChange('nonlinear_solver', 'picard'); }}>Picard</button>
                  </span>
                </div>
                <NumberRow label="Maximum nonlinear iterations" value={config.solve_params.max_nonlinear_iterations ?? 200} min={1} max={200} step={1} disabled={busy !== null} onChange={value => onSolveSettingChange('max_nonlinear_iterations', value)} />
                <p className="public-solver-help">Newton is the default and needs far fewer iterations. It falls back to Picard at any position where it doesn't converge.</p>
              </>}
              {!sixStepSelected && <SelectRow label="Current convention" value={config.solve_params.current_amplitude_convention} disabled={busy !== null} choices={[{ value: 'rms', label: 'RMS' }, { value: 'peak', label: 'Peak' }]} onChange={(value) => onSolveSettingChange('current_amplitude_convention', value as MotorConfig['solve_params']['current_amplitude_convention'])} />}
              {!sixStepSelected && <NumberRow label={reference?.currentAngleLabel ?? "Current angle"} value={config.solve_params.current_angle_deg} unit="deg" min={-180} max={180} step={1} disabled={busy !== null} onChange={(value) => onSolveSettingChange('current_angle_deg', value)} />}
            </section>
            <section className="public-advanced-section public-advanced-output-section" aria-labelledby="public-generated-outputs-heading">
              <span className="public-section-kicker" id="public-generated-outputs-heading">Generated outputs</span>
              <div className="public-output-chips">
                {outputLabels.map((label) => <span key={label}><i aria-hidden="true">✓</i>{label}</span>)}
              </div>
            </section>
          </div>
        </ParameterSectionBlock>
        </div>
        {setupMode === 'thermal' && <div className="public-setup-mode-body">
          <p className="thermal-mode-intro">Estimates how hot each part runs in steady state, from the losses of the solved run. Results are experimental until checked against a bench test.</p>
          <TemperatureUnitPicker />
          <ParameterSectionBlock id="thermal-cooling" label="Cooling" summary={thermalSectionSummary('cooling', thermalValues, thermalLayout, temperatureUnit)} active={openThermalSection === 'thermal-cooling'} attention={thermalProblem === 'cooling'} onToggle={toggleThermalSection}>
            <ThermalCoolingFields {...thermalGroup} />
          </ParameterSectionBlock>
          <ParameterSectionBlock id="thermal-insulation" label="Winding insulation" summary={thermalSectionSummary('insulation', thermalValues, thermalLayout, temperatureUnit)} active={openThermalSection === 'thermal-insulation'} attention={thermalProblem === 'insulation'} onToggle={toggleThermalSection}>
            <ThermalInsulationFields {...thermalGroup} />
          </ParameterSectionBlock>
          <ParameterSectionBlock id="thermal-construction" label="Construction" summary={thermalSectionSummary('construction', thermalValues, thermalLayout, temperatureUnit)} active={openThermalSection === 'thermal-construction'} attention={thermalProblem === 'construction'} onToggle={toggleThermalSection}>
            <ThermalConstructionFields {...thermalGroup} />
          </ParameterSectionBlock>
          <ParameterSectionBlock id="thermal-rotor" label="Rotor and magnets" summary={thermalSectionSummary('rotor', thermalValues, thermalLayout, temperatureUnit)} active={openThermalSection === 'thermal-rotor'} onToggle={toggleThermalSection}>
            <ThermalRotorFields {...thermalGroup} />
          </ParameterSectionBlock>
          <ParameterSectionBlock id="thermal-advanced" label="Advanced" summary={thermalSectionSummary('advanced', thermalValues, thermalLayout, temperatureUnit)} active={openThermalSection === 'thermal-advanced'} attention={thermalProblem === 'advanced'} onToggle={toggleThermalSection}>
            <ThermalAdvancedFields {...thermalGroup} />
          </ParameterSectionBlock>
          <ParameterSectionBlock id="thermal-curve" label="Torque curve" summary="Optional · two extra maps" active={openThermalSection === 'thermal-curve'} onToggle={toggleThermalSection}>
            <ThermalRatingControls config={config} result={result ?? null} designName={designName ?? null} />
          </ParameterSectionBlock>
        </div>}
        </div>
        <div className="public-solve-footer">
          <div className="public-setup-mode-body" hidden={setupMode !== 'em'}>
          <div className="public-run-consequence">
            <StatusTag tone={actionTagTone} label={actionTag} heading={actionStatus} placement="above">
              <span>{actionDetails}</span>
            </StatusTag>
            <strong>{estimatedTimeText}</strong>
          </div>
          {partialPlanNote && <p className="public-mesh-build-note" role="status">{partialPlanNote}</p>}
          {completedAnalysisAvailable ? (
            <>
              <button className="public-run-btn" type="button" data-guide="open-report" onClick={onOpenReport}>View Results →</button>
              <button className="public-run-again-btn" type="button" data-guide="solve-run" disabled={!meshNeeded && runDisabled} onClick={meshNeeded ? onGenerateMesh : handleStartSolve}>{meshNeeded ? meshActionLabel : 'Run again'}</button>
            </>
          ) : (
            <button className={busy === 'solve' || busy === 'field' ? 'public-cancel-btn' : 'public-run-btn'} type="button" data-guide="solve-run" disabled={!meshNeeded && (runDisabled || cancellingSolve)} onClick={meshNeeded ? onGenerateMesh : busy === 'solve' ? onCancelSolve : busy === 'field' ? onCancelArmatureField : handleStartSolve}>{cancellingSolve ? 'Stopping…' : busy === 'solve' ? '■ Cancel solve' : busy === 'mesh' ? 'Meshing…' : busy === 'field' ? '■ Cancel stator field' : meshNeeded ? meshActionLabel : validationChecking ? 'Checking setup…' : '▶ Run analysis'}</button>
          )}
          </div>
          {setupMode === 'thermal' && <ThermalRunControls run={thermalRun} solving={busy === 'solve'} onOpenReport={onOpenReport}
            onShowElectromagnetic={() => { setSetupMode('em'); setOpenSetupSection('analysis'); }} />}
          <button className="public-back-link" type="button" onClick={onBack}>← Back to Design</button>
        </div>
        </div>
      </aside>
      <div className="public-live-stage">
        {solveView === 'field' && (result || runningField)
          ? (
            <SolvedFieldViewer
              materials={materials}
              magnifierSlot={solveViewportExpanded ? null : magnifierSlot}
              probeSlot={solveViewportExpanded ? null : fieldDataSlot}
              viewControls={solveViewportSwitch}
              expandControl={(
                <ViewportExpandButton
                  expanded={solveViewportExpanded}
                  inline
                  onToggle={() => setSolveViewportExpanded((expanded) => !expanded)}
                />
              )}
              config={config}
              geometry={geometry}
              result={result}
              running={result ? null : runningField}
              armature={armatureField}
              armatureBusy={busy === 'field'}
              armatureError={armatureFieldError}
              magnetoCompositionAvailable={selectedSolver === 'magneto2d'}
              statorFieldUnavailableReason={statorFieldUnavailableReason(config)}
              positionLink={fieldPositionLink}
              onRequestArmature={onRequestArmatureField}
            />
          )
          : (
            <ViewportChrome
              config={config}
              designName={designName}
              materials={materials}
              geometry={geometry}
              mesh={mesh}
              mode={solveView === 'mesh' && mesh ? 'mesh' : 'geometry'}
              stale={false}
              geometryStale={false}
              busy={busy}
              meshElements={meshElements}
              meshQuality={meshQuality}
              showConfigurationLabel={false}
              enableDesignIntro={false}
              magnifierSlot={solveViewportExpanded ? null : magnifierSlot}
              solveRotorAngleDeg={solveRotorAngleDeg}
              solveRotorCaption={solveRotorCaption}
              solvePulse={solvingField}
              dockStrip={solveViewportSwitch}
              isExpanded={solveViewportExpanded}
              onExpandToggle={() => setSolveViewportExpanded((expanded) => !expanded)}
              meshDisplayMode={meshDisplayMode}
              showMeshEdges={showMeshEdges}
              meshQualitySummary={meshQualitySummary}
              focusedMeshElementIndex={focusedMeshElementIndex}
              onMeshDisplayModeChange={setMeshDisplayMode}
              onShowMeshEdgesChange={setShowMeshEdges}
              onFocusedMeshElementChange={setFocusedMeshElementIndex}
            />
          )}
      </div>
      <aside ref={runPlanRef} className="public-run-plan" style={{ width: runPlanWidth, minWidth: runPlanWidth }}>
        <div
          className="public-run-plan-resizer"
          role="separator"
          aria-label="Resize completed results panel"
          aria-orientation="vertical"
          aria-valuemin={RUN_PLAN_MIN_WIDTH}
          aria-valuemax={maxRunPlanWidth()}
          aria-valuenow={Math.round(runPlanWidth)}
          tabIndex={0}
          title="Drag to resize results panel"
          onDoubleClick={resetRunPlanWidth}
          onKeyDown={handleRunPlanResizeKey}
          onPointerDown={handleRunPlanResizeStart}
        />
        <div ref={runPlanScrollRef} className="public-run-plan-scroll">
        {guidedActive && <div data-guide="guided-setup-panel" />}
        <div className="mesh-panel-header">
          <span className="mesh-panel-header-title">Run plan</span>
          {!error && (
            <div className="public-run-plan-tags">
              <StatusTag
                tone={runReadinessTone}
                label={runReadinessTag}
                heading={runReadinessTitle}
                align="end"
                role="status"
                ariaBusy={solveInProgress}
              >
                <span>{runReadinessCopy}</span>
              </StatusTag>
              {validationQualification && <QualificationTag qualification={validationQualification} />}
            </div>
          )}
        </div>
        {setupMode === 'thermal' && <ThermalRunMonitor run={thermalRun} solving={busy === 'solve'} onOpenReport={onOpenReport} />}
        <div className="public-run-magnifier-slot" ref={setMagnifierSlot} />
        <div className="public-run-field-data-slot" ref={setFieldDataSlot} />
        <details
          className="public-run-plan-section public-run-analysis"
          open={analysisDetailsOpen}
          onToggle={(event) => setAnalysisDetailsOpen(event.currentTarget.open)}
        >
          <summary className="public-run-copy">
            <span className="eyebrow">Analysis</span>
          </summary>
          <div className="public-run-analysis-body">
            {error && <div className="error-banner" role="alert">
              <strong>{convergenceFailed ? 'Convergence failed' : 'Request stopped'}</strong>
              <span>{convergenceFailed ? errorDetails?.message : error}</span>
              {convergenceFailed && <>
                <span>No completed results were produced for this run.</span>
                <div className="public-convergence-tip"><strong>Try this next</strong><span>{convergenceTip}</span></div>
                <button type="button" disabled={busy !== null} onClick={reviewDesignForConvergence ? onBack : openConvergenceSettings}>
                  {reviewDesignForConvergence ? 'Review design' : 'Open Advanced options'}
                </button>
              </>}
              {onManageRuns && <button type="button" onClick={onManageRuns}>Manage previous runs</button>}
            </div>}
            <ExcitationRunPlanPreview config={config} currentEnabled={currentEnabled} mapEnabled={mapEnabled} />
            {(busy === 'mesh' || busy === 'solve' || busy === 'field') && <LiveSolveMonitor positionLink={fieldPositionLink} config={config} busy={busy} progress={progress} liveCurves={liveCurves} progressPercent={progressPercent} />}
            <dl className="public-quality-list">
              <div><dt>Solver</dt><dd>{solverLabel}</dd></div>
              <div><dt>Accuracy plan</dt><dd>{planLabel}</dd></div>
              <div><dt>Mesh</dt><dd title={mesh ? 'The mesh prepared for the starting rotor position. Each position is meshed again when the run solves it, so its count can differ a little.' : undefined}>{mesh ? `${meshElements.toLocaleString()} elements` : busy === 'mesh' ? 'Meshing…' : 'Not prepared'}</dd></div>
              <div><dt>Mesher</dt><dd>{activeMesher === 'magnetomesh' ? magnetomeshChoiceLabel : activeMesher === 'triangle' ? 'Triangle stator, Gmsh rotor' : 'Gmsh'}</dd></div>
              <div><dt>Solved region</dt><dd>{solvedRegionLabel}</dd></div>
              <div className="public-minimum-quality-row">
                <dt>Minimum quality</dt>
                <dd>
                  {mesh ? (
                    <button
                      type="button"
                      className={qualityPasses ? 'pass' : 'fail'}
                      onClick={() => {
                        setSolveView('mesh');
                        setMeshDisplayMode('quality');
                        setFocusedMeshElementIndex(meshQualitySummary.minimumElementIndex);
                      }}
                    >
                      <strong>{formatNumber(meshQualitySummary.minimum, 3)} · {qualityPasses ? 'Pass' : 'Fail'}</strong>
                      <small>Required ≥ {formatNumber(meshQualitySummary.threshold, 3)} · inspect</small>
                    </button>
                  ) : 'Pending'}
                </dd>
              </div>
              <div><dt>Corner refinement</dt><dd className={mesh && appliedRefinement ? 'pass' : ''}>{mesh ? (appliedRefinement ? 'Applied' : 'Off') : 'Pending'}</dd></div>
              <div><dt>Positions</dt><dd>{positionsText}</dd></div>
              <div><dt>Run-time estimate</dt><dd>{estimatedTimeText}</dd></div>
              {validationQualification && <div><dt>Qualification</dt><dd>{qualificationLabel(validationQualification)}</dd></div>}
              <div><dt>Benchmarks</dt><dd><a href={BENCHMARKS_URL} target="_blank" rel="noreferrer">Published results</a></dd></div>
            </dl>
          </div>
        </details>
        {mesh && (
          <details
            className="public-run-plan-section public-mesh-quality-summary"
            aria-label="Mesh quality distribution"
            open={elementQualityDetailsOpen}
            onToggle={(event) => setElementQualityDetailsOpen(event.currentTarget.open)}
          >
            {/* One line: the title, then the gate result with any weak count. */}
            <summary
              className="public-mesh-quality-heading"
              title={`Solver gate ${qualityPasses ? 'passed' : 'failed'}; ${weakElementCount > 0 ? `${weakElementCount.toLocaleString()} weak ${weakElementCount === 1 ? 'element' : 'elements'}` : 'no weak elements'}`}
            >
              <span className="public-section-kicker">Element quality</span>
              <strong className={qualityPasses ? 'is-pass' : 'is-fail'}>
                {weakElementCount > 0
                  ? `${qualityPasses ? 'Passed' : 'Failed'} · ${weakElementCount.toLocaleString()} weak`
                  : `Solver gate ${qualityPasses ? 'passed' : 'failed'}`}
              </strong>
            </summary>
            <div className="public-mesh-quality-body">
              {weakElementCount > 0 && (
                <div className="public-mesh-quality-actions">
                  <button
                    className="public-mesh-quality-action"
                    type="button"
                    onClick={() => {
                      setSolveView('mesh');
                      setMeshDisplayMode('problems');
                      setFocusedMeshElementIndex(meshQualitySummary.weakElementIndices[0] ?? null);
                    }}
                  >
                    Inspect {weakElementCount} weak
                  </button>
                </div>
              )}
              <div className="public-quality-distribution" aria-hidden="true">
                {(['good', 'acceptable', 'marginal', 'failing'] as const).map((band) => (
                  <i
                    className={band}
                    style={{ width: `${qualityCounts[band] / qualityElementCount * 100}%` }}
                    key={band}
                  />
                ))}
              </div>
              <div className="public-quality-counts">
                <span><i className="good" />Good <strong>{qualityCounts.good.toLocaleString()}</strong></span>
                <span><i className="acceptable" />Acceptable <strong>{qualityCounts.acceptable.toLocaleString()}</strong></span>
                <span><i className="marginal" />Marginal <strong>{qualityCounts.marginal.toLocaleString()}</strong></span>
                <span><i className="failing" />Failing <strong>{qualityCounts.failing.toLocaleString()}</strong></span>
              </div>
              <p>{qualityPasses
                ? weakElementCount > 0
                  ? `${weakElementCount.toLocaleString()} marginal elements pass the solver threshold but merit inspection.`
                  : 'All elements are comfortably above the solver threshold.'
                : 'One or more elements must be improved before solving.'}</p>
              {qualityRepeats > 1 && <p>Counts are for the solved sector; the Mesh tab draws its {qualityRepeats} copies around the motor.</p>}
            </div>
          </details>
        )}
        {result && <CompletedResultMonitor result={result} onOpenReport={onOpenReport} positionLink={fieldPositionLink} />}
        </div>
      </aside>
    </div>
    </div>
  );
}

function ReportStage({
  result,
  config,
  materials,
  designName,
  onBack,
  onOpenRunFolder,
  onDownloadRunExport,
  onOpenRunProject,
  onRerun,
}: {
  result: SolveResult;
  config: MotorConfig;
  materials: MaterialCatalog;
  designName: string | null;
  onBack: () => void;
  onOpenRunFolder: (savedRun: PublicSavedRun) => Promise<void>;
  onDownloadRunExport: (
    savedRun: PublicSavedRun,
    exportKind: PublicRunExportKind,
    thermal?: RunThermalRecords,
  ) => Promise<void>;
  onOpenRunProject: (savedRun: PublicSavedRun) => void;
  onRerun: (savedRun: PublicSavedRun) => void;
}) {
  const reference = publishedReference(config);
  const [reportMode, setReportMode] = useState<'single' | 'compare' | 'previous'>('single');
  useEffect(() => { setReportMode('single'); }, [result]);
  const [activePlot, setActivePlot] = useState<'torque' | 'back-emf' | 'cogging' | 'field-map' | 'losses' | 'performance' | 'thermal'>(() => defaultResultPlot(result));
  useEffect(() => { setActivePlot(defaultResultPlot(result)); }, [result]);
  const [backEmfView, setBackEmfView] = useState<'phase-neutral' | 'line-line'>('phase-neutral');
  // Which size each Back EMF trace's legend reads: the headline's rms, or the peak papers quote.
  const [backEmfMeasure, setBackEmfMeasure] = useState<WaveformMeasure>('rms');
  const [exportState, setExportState] = useState<{
    action: string;
    tone: 'working' | 'success' | 'error';
    message: string;
  } | null>(null);
  const [moreActionsOpen, setMoreActionsOpen] = useState(false);
  const moreActionsId = useId();
  const moreActionsRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!moreActionsOpen) return undefined;
    const closeOnOutsidePointer = (event: PointerEvent) => {
      if (!moreActionsRef.current?.contains(event.target as Node)) setMoreActionsOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMoreActionsOpen(false);
    };
    document.addEventListener('pointerdown', closeOnOutsidePointer);
    document.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsidePointer);
      document.removeEventListener('keydown', closeOnEscape);
    };
  }, [moreActionsOpen]);
  const fieldPlot = result.field_line_plot;
  const coggingWaveform = result.summary.cogging ? result.cogging_torque_waveform : null;
  // The loss map is a diagram like the field map, so it has a tab of its own; the numbers stay on the Losses card.
  const lossMapSource = {
    loss: result.summary.loss_breakdown, iron: result.summary.iron_loss, rotor: result.summary.rotor_iron_loss,
    density: result.iron_loss_density, plot: result.field_line_plot, winding: result.summary.winding_resistance, slotCount: config.stator.slot_count,
  };
  const lossMap = hasLossMap(lossMapSource);
  const sixStep = resultUsesSixStep(result, config);
  const reportQualification = qualificationForDisplay(readQualification(result.qualification), config);
  const completeLoadedCycle = result.solve_metadata.loaded_cycle_complete === true;
  // A delta has no neutral: its chart reads each winding, and its line voltage is the winding's own.
  const deltaRun = runConnection(result) === 'delta';
  const backEmfLine = lineBackEmfWaveforms(result.back_emf_waveform, deltaRun ? 'delta' : 'wye');
  const backEmfSeries = (series: WaveformSeries[]): WaveformSeries[] => series.map((item) => {
    const value = waveformMeasure(result.back_emf_waveform.electrical_angle_deg, item.values, backEmfMeasure);
    return value === null ? item : { ...item, legendValue: `${formatVolts(value)} V ${backEmfMeasure}` };
  });
  const resultUsesElmer = result.solve_metadata.solver_name.toLowerCase().startsWith('elmer');
  const reportSolverLabel = resultUsesElmer ? 'Elmer FEM' : 'Magneto2D';
  const reportThdLabel = result.back_emf_harmonic_analysis
    ? 'Back EMF THD H12'
    : 'Back EMF THD legacy';
  const torqueMethod = resultUsesElmer
    ? 'Arkkio'
    : config.solve_params.torque_method === 'weighted_stress'
      ? 'WST'
      : config.solve_params.torque_method === 'contour'
        ? 'Contour MST'
        : 'Arkkio';
  const nonlinearSolver = resultUsesElmer
    ? 'Elmer nonlinear profile'
    : config.solve_params.nonlinear_solver === 'picard'
      ? 'Picard'
      : 'Newton';
  const requestedLinearSolver = resultUsesElmer
    ? 'Direct UMFPACK'
    : config.solve_params.linear_solver_preconditioner === 'direct'
      ? 'Direct Cholesky'
      : config.solve_params.linear_solver_preconditioner === 'ic0'
        ? 'IC(0) PCG'
        : 'Jacobi PCG';
  const projectName = designName ?? `Example ${config.topology} ${config.rotor.pole_count}p/${config.stator.slot_count}s`;
  const materialName = config.materials.stator_steel === config.materials.rotor_steel
    ? steelDisplayName(config, config.materials.stator_steel)
    : `${steelDisplayName(config, config.materials.stator_steel)} stator / ${steelDisplayName(config, config.materials.rotor_steel)} rotor`;
  // Every run setting, shown when the Results page's Run settings line is
  // expanded (#110), in the order the old settings block listed them.
  const reportSettings: Array<{ label: string; value: string }> = [
    { label: 'Project', value: projectName },
    { label: 'Material', value: materialName },
    ...(reference ? [
      { label: 'Reference case', value: config.reference_case ?? 'Not recorded' },
      ...(config.solve_params.magnet_temperature_C != null
        ? [{ label: 'Magnet temperature', value: `${config.solve_params.magnet_temperature_C}°C` }] : []),
      { label: reference.currentAngleLabel, value: `${config.solve_params.current_angle_deg}° electrical` },
    ] : []),
    {
      label: sixStep ? 'Conducting phase current' : deltaRun ? 'Winding current' : 'Phase current',
      value: `${formatNumber(solvedPhaseCurrent(config, result))} A ${sixStep ? 'plateau' : config.solve_params.current_amplitude_convention}`,
    },
    { label: 'Excitation', value: sixStep ? 'Ideal six-step (120°)' : 'Sinusoidal' },
    ...(reportQualification ? [{ label: 'Qualification', value: qualificationLabel(reportQualification) }] : []),
    ...(sixStep ? [
      { label: 'Commutation advance', value: `${formatNumber(result.solve_metadata.commutation_advance_deg ?? config.solve_params.commutation_advance_deg)}° electrical` },
      { label: 'Phase connection', value: 'Wye (MVP)' },
    ] : []),
    { label: 'Rated speed', value: `${formatNumber(config.solve_params.rated_speed_rpm, 0)} rpm` },
    ...(typeof result.solve_metadata.magnet_temperature_C === 'number' ? [{
      label: 'Magnet temperature',
      value: `${formatNumber(result.solve_metadata.magnet_temperature_C, 0)} °C`
        + (typeof result.solve_metadata.magnet_remanence_T === 'number' ? ` · Br ${result.solve_metadata.magnet_remanence_T.toFixed(3)} T` : '')
        + ((GRADE_TEMPERATURE[config.materials.magnet_grade]?.maxOperating ?? Infinity) < result.solve_metadata.magnet_temperature_C
          ? ` · above ${config.materials.magnet_grade}'s ${GRADE_TEMPERATURE[config.materials.magnet_grade].maxOperating} °C rating`
          : ''),
    }] : []),
    ...(isDeratedRun(result.solve_metadata) ? [{
      label: 'Magnet derating',
      // Runs stored before the derating carried a status were experimental for the same reason.
      value: `${STATUS_LABEL[result.solve_metadata.magnet_temperature_status ?? 'experimental']}: `
        + (result.solve_metadata.magnet_temperature_status_reason ?? MAGNET_TEMPERATURE_STATUS_REASON),
    }] : []),
    { label: 'Solver', value: result.solve_metadata.solver_name },
    { label: 'Torque method', value: torqueMethod },
    { label: 'Nonlinear solver', value: nonlinearSolver },
    { label: 'Requested linear solver', value: requestedLinearSolver },
    // Each rotor position is meshed again, so counts differ a little between positions and from the
    // mesh prepared in Solve. The recorded count is the first solved position's (#348).
    { label: 'Mesh elements, first position', value: result.solve_metadata.mesh_element_count.toLocaleString() },
    { label: 'Rotor positions', value: String(result.solve_metadata.rotor_positions) },
    { label: 'Mesher', value: mesherLabel(result.solve_metadata.mesher) ?? 'Gmsh' },
    { label: 'Mesh density', value: meshDensityLabel(result.solve_metadata.mesh_density) ?? 'native' },
  ];
  // The run's saved thermal estimate, torque curve and efficiency at running temperature, if any: its PDF and CSV include them.
  const thermalEstimate = useThermalRecord(config, result);
  const thermalCurve = useThermalRecord(config, result, 'rating');
  const runningPoint = useThermalRecord(config, result, 'running');
  const thermalRecords: RunThermalRecords = { estimate: thermalEstimate?.id ?? null, curve: thermalCurve?.id ?? null, running: runningPoint?.id ?? null };
  const runSavedAction = async (
    action: string,
    workingMessage: string,
    successMessage: string,
    operation: () => Promise<void>,
  ) => {
    setExportState({ action, tone: 'working', message: workingMessage });
    try {
      await operation();
      setExportState({ action, tone: 'success', message: successMessage });
    } catch (actionError) {
      const message = actionError && typeof actionError === 'object' && 'message' in actionError
        ? String(actionError.message)
        : 'The stored run action could not be completed.';
      setExportState({ action, tone: 'error', message });
    }
  };
  const exportBusy = exportState?.tone === 'working';
  const completedAt = result.saved_run?.completed_at ? new Date(result.saved_run.completed_at) : null;
  const completedText = completedAt && !Number.isNaN(completedAt.getTime())
    ? completedAt.toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
    : result.saved_run?.completed_at ?? null;
  const moreAction = (operation: () => void) => () => {
    setMoreActionsOpen(false);
    operation();
  };
  // A qualified design's note becomes a chip in the saved bar; any other status keeps the full note.
  const qualificationChip = reportQualification && result.saved_run && reportQualification.status === 'qualified';
  const savedRunPanel = result.saved_run ? (
    <section className="public-saved-run" aria-label="Saved solve run">
      <div className="public-saved-run-summary" title={`${result.saved_run.path}\nRun ${result.saved_run.run_id}. Stored results are immutable; replay loads inputs without solving.`}>
        <span className="public-saved-run-label">Saved</span>
        {completedText && <span>{completedText}</span>}
        {qualificationChip && (
          <span role="note" aria-label="Benchmark qualification">
            <a className="public-qualification-chip" href={QUALIFICATION_DOCS_URL} target="_blank" rel="noreferrer" title={reportQualification.reason}>
              {qualificationLabel(reportQualification)}
            </a>
            <span className="public-visually-hidden">{reportQualification.reason}</span>
          </span>
        )}
      </div>
      <div className="public-saved-run-actions" ref={moreActionsRef}>
        <button type="button" className="primary" disabled={exportBusy} onClick={() => void runSavedAction('pdf', 'Preparing stored PDF…', thermalRecords.estimate || thermalRecords.curve ? 'Downloaded the PDF report with its thermal results.' : 'Downloaded the immutable PDF report.', () => onDownloadRunExport(result.saved_run!, 'pdf', thermalRecords))}>Download PDF</button>
        <button type="button" aria-expanded={moreActionsOpen} aria-controls={moreActionsId} onClick={() => setMoreActionsOpen((open) => !open)}>More ▾</button>
        {moreActionsOpen && (
          <div id={moreActionsId} className="public-saved-run-menu" role="group" aria-label="More run actions">
            <button type="button" disabled={exportBusy} onClick={moreAction(() => void runSavedAction('csv', 'Preparing stored CSV…', thermalRecords.estimate || thermalRecords.curve ? 'Downloaded the CSV data with its thermal results.' : 'Downloaded the immutable CSV data.', () => onDownloadRunExport(result.saved_run!, 'csv', thermalRecords)))}>Download CSV</button>
            <button type="button" disabled={exportBusy} onClick={moreAction(() => void runSavedAction('folder', 'Opening result folder…', 'Opened the local result folder.', () => onOpenRunFolder(result.saved_run!)))}>Open result folder</button>
            <button type="button" disabled={exportBusy} onClick={moreAction(() => void runSavedAction('package', 'Preparing replay package…', 'Saved the replayable run package.', () => onDownloadRunExport(result.saved_run!, 'package')))}>Save replayable run package</button>
            <button type="button" onClick={moreAction(() => onOpenRunProject(result.saved_run!))}>Open project</button>
            <button type="button" onClick={moreAction(() => onRerun(result.saved_run!))}>Rerun settings</button>
          </div>
        )}
      </div>
      {exportState && (
        <div
          className={`public-export-status ${exportState.tone}`}
          role={exportState.tone === 'error' ? 'alert' : 'status'}
        >
          {exportState.message}
        </div>
      )}
    </section>
  ) : null;
  return (
    <div className="results-dashboard public-report-stage">
      <div className="public-report-header">
        <div><span className="eyebrow">Completed analysis</span><h1>Electromagnetic performance</h1><p>Local {reportSolverLabel} result for the current motor definition.</p></div>
        <div className="public-report-header-actions">
          <div className="public-report-mode" role="group" aria-label="Results view">
            <button type="button" className={reportMode === 'single' ? 'active' : ''} onClick={() => setReportMode('single')}>This run</button>
            <button type="button" className={reportMode !== 'single' ? 'active' : ''} onClick={() => setReportMode('compare')}>Compare runs</button>
            <button type="button" disabled={!result.saved_run || resultUsesElmer}
              title={!result.saved_run ? 'This shortcut requires a saved run.' : resultUsesElmer ? 'Run comparison currently supports Magneto2D results.' : 'Use the previous completed run in this saved project as the baseline'}
              onClick={() => setReportMode('previous')}>Compare with previous run</button>
          </div>
          <button type="button" onClick={onBack}>← Back to Solve</button>
        </div>
      </div>
      {reportMode !== 'single' ? <PublicRunComparison key={reportMode} currentResult={result} compareWithPrevious={reportMode === 'previous'} /> : <>
      {savedRunPanel}
      <ResultInputNotes result={result} />
      {reportQualification && !qualificationChip && <QualificationNote qualification={reportQualification} />}
      {result.warnings?.map((warning) => <p className="performance-message" role="status" key={warning}>{humanizeGeometryMessage(warning)}</p>)}
      {result.solve_metadata.loaded_cycle_complete === false && hasTorqueResult(result)
        && !result.warnings?.some((warning) => warning.startsWith('Partial electrical sweep:'))
        && <p className="performance-message" role="status">Average torque and d/q values cover a partial angular window. Use a full electrical cycle for cycle-average comparisons.</p>}
      <ResultSummary
        result={result}
        config={config}
        materials={projectMaterialCatalog(materials, config)}
        sixStep={sixStep}
        completeLoadedCycle={completeLoadedCycle}
        thdLabel={reportThdLabel}
        settings={reportSettings}
        assumptions={(
          <>
            <span>{sixStep ? 'Ideal current excitation only — no PWM, switching ripple, Hall timing, dead time, ESC dynamics, switching loss, or startup behavior. ' : ''}This is an electromagnetic result only. {config.materials.stator_steel.startsWith('custom:') || config.materials.rotor_steel.startsWith('custom:') ? 'Custom steel uses your imported B-H data.' : 'M350-50A is an open reference B-H model;'} Supplier-specific loss data and temperature prediction are not included.</span>
            <a href="https://github.com/coilemdev/coilem/blob/main/MATERIALS.md#electrical-steel" target="_blank" rel="noreferrer">Review material provenance</a>
          </>
        )}
      />
      <div className="public-report-plot-tabs" role="tablist" aria-label="Result plots">
        {hasTorqueResult(result) && <button type="button" role="tab" aria-selected={activePlot === 'torque'} className={activePlot === 'torque' ? 'active' : ''} onClick={() => setActivePlot('torque')}>Torque</button>}
        {hasBackEmfResult(result) && <button type="button" role="tab" aria-selected={activePlot === 'back-emf'} className={activePlot === 'back-emf' ? 'active' : ''} onClick={() => setActivePlot('back-emf')}>Back EMF</button>}
        {coggingWaveform && <button type="button" role="tab" aria-selected={activePlot === 'cogging'} className={activePlot === 'cogging' ? 'active' : ''} onClick={() => setActivePlot('cogging')}>Cogging</button>}
        {fieldPlot && <button type="button" role="tab" aria-selected={activePlot === 'field-map'} className={activePlot === 'field-map' ? 'active' : ''} onClick={() => setActivePlot('field-map')}>Field map</button>}
        {lossMap && <button type="button" role="tab" aria-selected={activePlot === 'losses'} className={activePlot === 'losses' ? 'active' : ''} onClick={() => setActivePlot('losses')}>Losses</button>}
        {result.torque_speed_analysis && <button type="button" role="tab" aria-selected={activePlot === 'performance'} className={activePlot === 'performance' ? 'active' : ''} onClick={() => setActivePlot('performance')}>Torque–speed</button>}
        <button type="button" role="tab" aria-selected={activePlot === 'thermal'} className={activePlot === 'thermal' ? 'active' : ''} onClick={() => setActivePlot('thermal')}>Thermal</button>
      </div>
      {activePlot === 'performance' && <PerformancePanel config={config} result={result} designName={designName} />}
      {activePlot === 'thermal' && <ThermalResultsTab config={config} result={result} designName={designName} />}
      {activePlot === 'torque' && sixStep && result.phase_current_waveform
        ? <><BldcTorqueCurrentChart angles={result.torque_waveform.electrical_angle_deg} torqueNm={result.torque_waveform.torque_Nm} phaseA={result.phase_current_waveform.phase_a_A} phaseB={result.phase_current_waveform.phase_b_A} phaseC={result.phase_current_waveform.phase_c_A} commutationAdvanceDeg={result.solve_metadata.commutation_advance_deg ?? config.solve_params.commutation_advance_deg} cycleComplete={completeLoadedCycle} /><IdealSixStepCommand /></>
        : activePlot === 'torque' && <WaveformChart angles={result.torque_waveform.electrical_angle_deg} values={result.torque_waveform.torque_Nm} label="Torque waveform" unit="N·m" />}
      {activePlot === 'back-emf' && <>
        <div className="public-back-emf-controls">
          <div className="public-back-emf-view" role="group" aria-label="Back EMF voltage reference"><button type="button" className={backEmfView === 'phase-neutral' ? 'active' : ''} aria-pressed={backEmfView === 'phase-neutral'} onClick={() => setBackEmfView('phase-neutral')}>{deltaRun ? 'Winding' : 'Phase-neutral'}</button><button type="button" className={backEmfView === 'line-line' ? 'active' : ''} aria-pressed={backEmfView === 'line-line'} onClick={() => setBackEmfView('line-line')}>Line-line</button></div>
          <div className="public-back-emf-view" role="group" aria-label="Back EMF reading">
            {BACK_EMF_MEASURES.map(({ measure, label, title }) => (
              <button type="button" key={measure} className={backEmfMeasure === measure ? 'active' : ''} aria-pressed={backEmfMeasure === measure} title={title} onClick={() => setBackEmfMeasure(measure)}>{label}</button>
            ))}
          </div>
        </div>
        {backEmfView === 'phase-neutral'
          ? <WaveformChart angles={result.back_emf_waveform.electrical_angle_deg} series={backEmfSeries([{ label: 'Phase A', values: result.back_emf_waveform.phase_a_V, color: '#f87171' }, { label: 'Phase B', values: result.back_emf_waveform.phase_b_V, color: '#4ade80' }, { label: 'Phase C', values: result.back_emf_waveform.phase_c_V, color: '#60a5fa' }])} label={deltaRun ? 'Back EMF · winding' : 'Back EMF · phase-neutral'} unit="V" />
          : <WaveformChart angles={result.back_emf_waveform.electrical_angle_deg} series={backEmfSeries([{ label: 'Vab · line-line', values: backEmfLine.ab, color: '#f87171' }, { label: 'Vbc · line-line', values: backEmfLine.bc, color: '#4ade80' }, { label: 'Vca · line-line', values: backEmfLine.ca, color: '#60a5fa' }])} label="Back EMF · line-line" unit="V" />}
        {result.back_emf_harmonic_analysis && <BackEMFHarmonicSpectrum analysis={result.back_emf_harmonic_analysis} />}
      </>}
      {activePlot === 'cogging' && coggingWaveform && <WaveformChart angles={coggingWaveform.electrical_angle_deg} values={coggingWaveform.torque_Nm} label="Cogging torque · one cogging period, no current" unit="N·m" samplingLabel={`${result.summary.cogging?.positions_per_period ?? coggingWaveform.electrical_angle_deg.length - 1} positions per period`} />}
      {activePlot === 'field-map' && fieldPlot && <FieldResultPlot plot={fieldPlot} ring={outerRotorRing(config)} saturationTicks={statorSteelSaturationTicks(config, materials)} />}
      {activePlot === 'losses' && lossMap && <LossMapPanel {...lossMapSource} />}
      <ResultDiagnostics report={result.solver_convergence} timeBreakdown={result.solve_metadata.time_breakdown}
        rotorHistoryPositions={rotorHistoryPositions(result.summary.rotor_iron_loss)}
        // The recorded solve time covers the operating point and the map; the breakdown only the first.
        mapSeconds={result.torque_speed_analysis && result.solve_metadata.time_breakdown
          ? (result.summary.solve_time_s ?? 0) - result.solve_metadata.time_breakdown.elapsed_s : null} />
      </>}
    </div>
  );
}

export function CoilEmWorkspace(props: CoilEmWorkspaceProps) {
  const [focusedField, setFocusedField] = useState<{ section: string; label: string } | null>(null);
  const fieldFocus = useMemo(() => ({ field: focusedField, setField: setFocusedField }), [focusedField]);
  const setup = useNewDesignEntry(props.activeStep === 'design');
  const entry = props.newDesignParts ? setup.entry : null;
  const entrySnapshot: NewDesignEntrySnapshot | undefined = entry
    ? { layout: entry.layout, topology: entry.topology, fields: entry.fields } : undefined;
  const entryUndoScope = useRef<{ id: number; keys: string[]; topologyChanged: boolean } | null>(null);
  useLayoutEffect(() => {
    if (entryUndoScope.current?.id === props.editFeedback?.id) return;
    const previous = props.editFeedback?.previousEntry;
    if (!entry || !previous || !props.editFeedback) { entryUndoScope.current = null; return; }
    // Capture this edit's entry changes once. Later confirmations of unrelated
    // rows must survive Undo even when they keep the same configured value.
    entryUndoScope.current = {
      id: props.editFeedback.id,
      keys: Object.keys({ ...previous.fields, ...entry.fields }).filter((key) => previous.fields[key] !== entry.fields[key]),
      topologyChanged: previous.topology !== entry.topology,
    };
  }, [entry, props.editFeedback]);
  const drawnParts = props.newDesignParts && entry ? enteredDesignParts(props.config, props.newDesignParts, entry) : props.newDesignParts;
  const reportAvailable = Boolean(props.result);
  const buildComplete = designPartsComplete(drawnParts) && (!entry || entry.ready && ['stator', 'advanced', 'rotor', 'winding', 'materials'].every((section) => entrySectionComplete(entry, section)));
  const geometryLimitNotice = !entry || hasEntry(entry, 'advanced', 'Tooth Profile', 'Shoe Overhang') ? shoeOverhangLimitNotice(props.config) : null;
  const enteredIssues = props.newDesignParts ? buildIssues(props.config, props.newDesignParts).filter((issue) => {
    if (!entry) return true;
    if (!hasEntry(entry, issue.section ?? '', issue.label)) return false;
    if (issue.section === 'stator' && issue.label === 'Yoke Thickness') return hasEntry(entry, 'stator', props.config.rotor_layout === 'outer' ? 'Hub Bore (ID)' : 'Bore Diameter (ID)');
    if (issue.label === 'Magnet Thick.') return Boolean(drawnParts?.magnets);
    // A slot and pole count is judged once both counts are entered, not against a placeholder.
    if (/balanced three-phase winding/.test(issue.message)) return hasEntry(entry, 'stator', 'Slot Count') && hasEntry(entry, 'rotor', 'Pole Count');
    return true;
  }) : [];
  const backendFieldIssue = props.error ? enteredGeometryError(props.errorDetails?.field, props.error) : null;
  const enteredBackendIssue = entry && backendFieldIssue && (hasEntry(entry, backendFieldIssue.section ?? '', backendFieldIssue.label)
    || Boolean(drawnParts?.rotor && props.geometry?.metadata?.diagnostic_only))
    ? backendFieldIssue : null;
  const localDesignIssue = props.designInputIssue
    ?? enteredIssues[0] ?? enteredBackendIssue ?? null;
  const designError = localDesignIssue?.message ?? (!entry || !props.errorDetails?.field || entrySectionComplete(entry, 'stator') && entrySectionComplete(entry, 'advanced') && entrySectionComplete(entry, 'rotor') ? props.error : null);
  const solveAvailable = !props.blankDesign && buildComplete && !props.designInputInvalid && !props.geometryBlocksSolve;
  const designAlertTitle = localDesignIssue ? `${localDesignIssue.label} needs attention`
    : 'Design needs attention';
  // A refused preview (an overlapping rotor, say) leaves its last drawing on screen, which
  // would show the old rotor. Draw the rotor as entered so the problem is visible.
  const previewRefused = props.geometryStale && Boolean(props.error);
  const designGeometry = useMemo(() => {
    const drawn = drawnParts && !buildComplete
      ? progressiveGeometry(props.config, drawnParts, props.geometry, entry?.fields)
      : props.geometry;
    return previewRefused && drawn && (!drawnParts || drawnParts.rotor)
      ? withEnteredRotor(drawn, props.config, !drawnParts || Boolean(drawnParts.magnets))
      : drawn;
  }, [props.config, props.geometry, drawnParts, buildComplete, entry?.fields, previewRefused]);
  const designHealth = useMemo(() => ({ geometry: props.geometry, mesh: props.mesh }), [props.geometry, props.mesh]);
  const [selectedComponent, setSelectedComponent] = useState<PublicMotorComponentSelection | null>(null);
  const [designViewportExpanded, setDesignViewportExpanded] = useState(false);
  // Design health folds to a status strip, so the motor view (and the Phases
  // waveforms) can have its width without hiding the parameters too.
  const [designHealthCollapsed, setDesignHealthCollapsed] = useState(false);
  const [liveEditHighlight, setLiveEditHighlight] = useState<PublicMotorComponentKind | null>(null);
  const [runHistoryOpen, setRunHistoryOpen] = useState(false);

  useEffect(() => {
    setSelectedComponent(null);
  }, [props.config.topology]);

  useEffect(() => {
    if (props.activeStep !== 'design' || props.guidedActive) {
      setDesignViewportExpanded(false);
    }
  }, [props.activeStep, props.guidedActive]);

  useEffect(() => {
    if (!designViewportExpanded) return undefined;
    const restoreOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setDesignViewportExpanded(false);
    };
    window.addEventListener('keydown', restoreOnEscape);
    return () => window.removeEventListener('keydown', restoreOnEscape);
  }, [designViewportExpanded]);

  useEffect(() => {
    if (!props.editFeedback?.affectedKind) {
      setLiveEditHighlight(null);
      return undefined;
    }
    setLiveEditHighlight(props.editFeedback.affectedKind);
    const timer = window.setTimeout(() => setLiveEditHighlight(null), 1_100);
    return () => window.clearTimeout(timer);
  }, [props.editFeedback?.id, props.editFeedback?.affectedKind]);

  return (
    <NewDesignEntryContext.Provider value={props.activeStep === 'design' ? entry : null}>
    <DesignFieldFocusContext.Provider value={props.activeStep === 'design' ? fieldFocus : null}>
    <div className="public-coilem-shell">
      <CoilEmTopBar
        config={props.config}
        activeStep={props.activeStep}
        solveAvailable={solveAvailable}
        resultReady={reportAvailable}
        solveRunning={props.busy === 'solve'}
        connectionStatus={props.connectionStatus}
        appVersion={props.appVersion}
        designName={props.designName ?? null}
        onHome={props.onHome}
        onStepChange={props.onStepChange}
        onOpenDesignFile={props.onOpenDesignFile}
        onSaveDesign={buildComplete && !props.designInputInvalid ? props.onSaveDesign : undefined}
        onResetDesign={props.onResetDesign}
        onLoadExample={props.onLoadExample}
        onOpenHalbach={props.onOpenHalbach}
        onNewDesign={props.onNewDesign}
        experimentalRotors={props.experimentalRotors?.enabled ?? false}
        runHistoryOpen={runHistoryOpen}
        onRunHistoryOpenChange={setRunHistoryOpen}
        onOpenRunResults={props.onOpenRunResults}
      />
      <main className="workflow-stage-shell">
        <div className="workflow-stage-content">
          {props.activeStep === 'design' && (
            <div className={`design-workspace workflow-stage-content${designViewportExpanded ? ' is-viewport-expanded' : ''}${props.guidedActive ? ' has-guided-setup' : ''}`}>
              <div className="design-workspace-main">
                <ParameterPanel
                  config={props.config}
                  experimentalRotors={props.experimentalRotors}
                  materials={props.materials}
                  geometry={props.geometry}
                  geometryStale={props.geometryStale}
                  busy={props.busy}
                  error={designError}
                  errorDetails={localDesignIssue ? null : props.errorDetails}
                  designIssue={localDesignIssue}
                  notice={entry ? !entry.layout ? 'Choose Inrunner or Outrunner to start.' : !entry.topology ? 'Choose a motor topology.' : !entry.ready ? 'Choose the IPM rotor layout.' : 'Enter each field to build your motor.' : props.notice}
                  blankDesign={props.blankDesign}
                  newDesignParts={drawnParts}
                  designInputInvalid={props.designInputInvalid}
                  onDesignInputIssueChange={props.onDesignInputIssueChange}
                  onAcceptDesignSection={props.onAcceptDesignSection}
                  guidedActive={props.guidedActive}
                  guidedDesignSection={props.guidedDesignSection}
                  selectedComponent={selectedComponent}
                  onTopologyChange={(topology) => { setSelectedComponent(null); if (entry && entry.topology !== topology) setup.chooseTopology(topology); props.onTopologyChange(topology, entrySnapshot); }}
                  onRotorLayoutChange={(layout) => { setSelectedComponent(null); if (entry && entry.layout !== layout) setup.chooseLayout(layout); props.onRotorLayoutChange(layout); }}
                  onSectionChange={(section, field, value, visitedSection) => props.onSectionChange(section, field, value, visitedSection, entrySnapshot)}
                  onDesignSectionVisit={props.onDesignSectionVisit}
                  onConvertProjectSteelToM350={props.onConvertProjectSteelToM350}
                  onImportSteel={props.onImportSteel}
                  onReset={() => { setSelectedComponent(null); props.onReset(); }}
                  onClearComponent={() => setSelectedComponent(null)}
                  onNext={solveAvailable ? () => props.onStepChange('solve') : undefined}
                />
                {props.blankDesign && !props.newDesignParts ? (
                  <section className="viewport viewport-cad viewport-cad-grid public-motor-viewport public-blank-design" aria-label="Blank design canvas">
                    <div className="public-blank-design-copy">
                      <span>New Design</span>
                      <strong>Start with a design parameter</strong>
                      <p>The motor preview will appear after your first change.</p>
                    </div>
                  </section>
                ) : (
                  <ViewportChrome
                    config={props.config}
                    designName={props.designName}
                    materials={props.materials}
                    geometry={designGeometry}
                    mesh={props.mesh}
                    mode="geometry"
                    show3dInset
                    partialDesign={!buildComplete}
                    enableDesignIntro={!props.newDesignParts}
                    stale={props.geometryStale}
                    previewFailed={Boolean(designError)}
                    geometryStale={props.geometryStale}
                    busy={props.busy}
                    meshElements={props.meshElements}
                    meshQuality={props.meshQuality}
                    isExpanded={designViewportExpanded}
                    onExpandToggle={() => setDesignViewportExpanded((expanded) => !expanded)}
                    selectedComponent={selectedComponent}
                    highlightComponentKind={liveEditHighlight}
                    onComponentSelect={setSelectedComponent}
                  />
                )}
              </div>
              <div className={`design-workspace-health${designHealthCollapsed && !props.guidedActive ? ' is-collapsed' : ''}`}><div className="design-workspace-health-scroll">{props.guidedActive && <div data-guide="guided-setup-panel" />}<HealthPanel config={props.config} error={designError} errorTitle={designAlertTitle} geometryLimitNotice={geometryLimitNotice} geometry={designHealth.geometry} mesh={designHealth.mesh} geometryStale={props.geometryStale} blankDesign={props.blankDesign} newDesignParts={drawnParts} collapsed={designHealthCollapsed} onCollapsedChange={setDesignHealthCollapsed} /></div></div>
              {!designError && !geometryLimitNotice && props.editFeedback && (
                <div className="public-design-edit-toast" role="status" aria-live="polite">
                  <span className="public-design-edit-toast-icon" aria-hidden="true">✓</span>
                  <span className="public-design-edit-toast-copy">
                    <strong>{props.editFeedback.message}</strong>
                    {!entry && props.editFeedback.consequence && <small>{props.editFeedback.consequence}</small>}
                  </span>
                  {props.editFeedback && props.onUndoDesignEdit && <button type="button" className="public-design-edit-undo" onClick={() => {
                    if (props.editFeedback?.previousEntry) {
                      const scope = entryUndoScope.current;
                      setup.restore(props.editFeedback.previousEntry, scope?.keys ?? [], scope?.topologyChanged ?? false);
                    }
                    props.onUndoDesignEdit?.();
                  }}>Undo</button>}
                  {props.onDismissDesignEdit && <button type="button" className="public-design-edit-dismiss" aria-label="Dismiss edit confirmation" onClick={props.onDismissDesignEdit}>×</button>}
                </div>
              )}
            </div>
          )}
          {props.activeStep === 'solve' && <NewDesignEntryContext.Provider value={null}><SolveStage experimentalRotors={props.experimentalRotors} config={props.config} designName={props.designName} runSetupControl={props.runSetupControl} guidedActive={props.guidedActive} guidedSolveSection={props.guidedSolveSection} materials={props.materials} geometry={props.geometry} mesh={props.mesh} validation={props.validation} validationChecking={props.validationChecking} validationError={props.validationError} result={props.result} armatureField={props.armatureField} armatureFieldError={props.armatureFieldError} progress={props.progress} liveCurves={props.liveCurves} busy={props.busy} error={props.error} errorDetails={props.errorDetails} notice={props.notice} progressPercent={props.progressPercent} meshElements={props.meshElements} meshQuality={props.meshQuality} selectedSolver={props.selectedSolver} elmerCapability={props.elmerCapability} onBack={() => props.onStepChange('design')} onOpenReport={() => props.onStepChange('report')} onGenerateMesh={props.onGenerateMesh} onStartSolve={props.onStartSolve} onCancelSolve={props.onCancelSolve} cancellingSolve={props.cancellingSolve} onRequestArmatureField={props.onRequestArmatureField} onCancelArmatureField={props.onCancelArmatureField} onMeshSettingChange={props.onMeshSettingChange} onSolvePlanChange={props.onSolvePlanChange} onCustomSweepChange={props.onCustomSweepChange} onSolveSettingChange={props.onSolveSettingChange} onAnalysisChange={props.onAnalysisChange} onTorqueSpeedChange={props.onTorqueSpeedChange} onSolverChange={props.onSolverChange} onManageRuns={needsRunStorageRecovery(props.error) ? () => setRunHistoryOpen(true) : undefined} /></NewDesignEntryContext.Provider>}
          {props.activeStep === 'report' && props.result && <ReportStage result={props.result} config={props.config} materials={props.materials} designName={props.designName ?? null} onBack={() => props.onStepChange('solve')} onOpenRunFolder={props.onOpenRunFolder} onDownloadRunExport={props.onDownloadRunExport} onOpenRunProject={props.onOpenRunProject} onRerun={props.onRerun} />}
        </div>
      </main>
    </div>
    <NewDesignEntryContext.Provider value={entry}>
    <GuidedDesignProgressContext.Provider value={{ blocked: Boolean(designError || props.designInputInvalid), complete: buildComplete }}>
      {props.guidedSetup}
    </GuidedDesignProgressContext.Provider>
    </NewDesignEntryContext.Provider>
    </DesignFieldFocusContext.Provider>
    </NewDesignEntryContext.Provider>
  );
}
