import React from 'react';
import { KnowledgeCheck } from './KnowledgeCheck';
import { useLessonSolveAbort } from './useLessonSolveAbort';
import {
  LessonAccordion,
  LessonChoices,
  LessonDock,
  LessonDockGroup,
  LessonGoal,
  LessonLab,
  LessonLabCanvas,
  LessonLabPanel,
  LessonLabStage,
  LessonLabViewport,
  LessonLink,
  LessonNextStep,
  LessonSegmented,
  LessonTerms,
  LessonQuestion,
} from './lab/LessonLab';
import type { LessonAccordionItem, LessonTerm } from './lab/LessonLab';
import { PENDING, Readout, fmtRpm, fmtTorque } from './motorConstantsParts';
import {
  Ch3Disclosure,
  Ch3FormulaCard,
  Ch3KpiGrid,
  Ch3RecapBridge,
  Ch3Verdict,
} from './motorConstantsVisuals';
import {
  ActuatorTradeoffBoard,
  HoldingHeatBoard,
  InertiaFeelBoard,
  InteractiveEfficiencyMap,
  InteractiveTorqueSpeedChart,
  LossSplitGaugeSvg,
  estimateIronCrossoverRpm,
} from './chapterSixVisuals';
import type {
  EfficiencyMapMarker,
  EnvelopeChartMarker,
  EnvelopeChartSeries,
} from './chapterSixVisuals';
import type { KnowledgeCheckQuestion } from './magneticCircuit';
import { useLearningProgress } from './useLearningProgress';
import { readLessonSession, useLessonResume, writeLessonSessionValue } from './lessonSession';
import { useLessonSolveClient } from './lessonSolveClient';
import type { LossesLessonData, SpeedGearLessonData } from './lessonSolveTypes';
import {
  COGGING_NM,
  FEEL_RATIO,
  JOINT,
  JOINT_POWER_W,
  LINK_INERTIA_KG_M2,
  RATIOS as GEAR_RATIOS,
  checkRatio,
  inertiaAnswer,
  reflectedInertia,
} from './speedGearLab';
import { holdingHeatW, powerSplit } from './lossesLab';
import {
  ACTUATOR_SOLVE_KEY,
  CORRECT_HOLD_HEAT_PREDICTION,
  CORRECT_INERTIA_PREDICTION,
  CORRECT_POWER_PREDICTION,
  actuatorLabComplete,
  actuatorLabReducer,
  canSolveActuator,
  completedActuatorLabProgress,
  createActuatorLabProgress,
  feelComplete,
  gearComplete,
  hasSolvedActuator,
  heatComplete,
  powerComplete,
  readStoredActuatorAfter,
  readStoredActuatorProgress,
} from './actuatorLab';
import type {
  ActuatorAfterSolve,
  HoldHeatPrediction,
  InertiaPrediction,
  PowerPrediction,
  RatioChoice,
} from './actuatorLab';
import type {
  LearningLessonHeaderProgress,
  LearningLessonProgressStep,
  LearningLessonStage,
} from './lessonStage';
import { LessonDriveTrain } from './LessonDriveTrain';
import { GEARBOX_SLOWDOWN, GEARBOX_STAGES } from './gearboxStages';
import type { GearboxCameraPreset } from './LessonGearbox3D';
import './learning.css';
import './lesson-three-bemf.css';
import './motor-constants.css';
import './chapter-three-revamp.css';
import './gear-primer.css';

interface LearningLessonTwentyOneActuatorProps {
  onBackToCatalog: () => void;
  onBackHome: () => void;
  onNextLesson?: () => void;
  nextLessonLabel?: string;
  stage?: LearningLessonStage;
  onStageChange?: (stage: LearningLessonStage) => void;
  onHeaderProgressChange?: (progress: LearningLessonHeaderProgress | null) => void;
}

type Panel = LearningLessonStage | ActuatorAfterSolve;
type CanvasView = 'train' | 'gear3d' | 'curve' | 'feel' | 'hold' | 'map' | 'tradeoffs';

const LessonGearbox3D = React.lazy(() => (
  import('./LessonGearbox3D').then((module) => ({ default: module.LessonGearbox3D }))
));

const LESSON_ID = 'actuator-gearbox';
const BUS_V = 48;
const JOINT_TORQUE_NM = JOINT.torqueNm;
const JOINT_SPEED_RPM = JOINT.speedRpm;

const PANELS: ReadonlyArray<{ id: Panel; label: string; title: string; summary: string }> = [
  { id: 'design', label: 'Power', title: 'Turn a bare motor into an actuator', summary: 'Match our fast bare motor to a slow, high-torque knee joint (60 N·m @ 90 rpm = 565 W).' },
  { id: 'mesh', label: 'Ratios', title: 'Test four planetary ratios', summary: 'Try 5:1, 10:1, 20:1, and 40:1 on the 48 V envelope, drive train, and 3D planetary gearbox.' },
  { id: 'solve', label: 'Feel', title: 'Reflected rotor inertia (N²)', summary: 'See why a tiny motor rotor feels N² times heavier when pushed from the output joint.' },
  { id: 'heat', label: 'Hold', title: 'Static holding heat (1/N²)', summary: 'Hold 60 N·m at 0 rpm and watch gear ratio slash copper heat by 1/N².' },
  { id: 'efficiency', label: 'Moving η', title: 'Moving efficiency on the 2D map', summary: 'Compare where 10:1 (MTPA) and 20:1 (field weakening) land at 90 rpm.' },
  { id: 'choose', label: 'Choose', title: 'Pick the right actuator ratio', summary: 'Weigh envelope fit, N² feel, 1/N² holding heat, and moving efficiency side by side.' },
  { id: 'check', label: 'Check', title: 'Check your understanding', summary: 'All actuator experiments are complete.' },
];

const POWER_OPTIONS: ReadonlyArray<{ id: PowerPrediction; label: string }> = [
  { id: 'less', label: 'Less power than 565 W' },
  { id: 'same', label: 'The exact same 565 W' },
  { id: 'more', label: 'More power than 565 W' },
];
const INERTIA_OPTIONS: ReadonlyArray<{ id: InertiaPrediction; label: string }> = [
  { id: 'lighter', label: 'Lighter than the leg' },
  { id: 'same', label: 'About the same as the leg' },
  { id: 'heavier', label: 'Heavier than the leg itself' },
];
const HEAT_OPTIONS: ReadonlyArray<{ id: HoldHeatPrediction; label: string }> = [
  { id: 'half', label: 'About half as much heat' },
  { id: 'quarter', label: 'About a quarter as much heat' },
  { id: 'same', label: 'About the same heat' },
];
const RATIO_OPTIONS: ReadonlyArray<{ id: RatioChoice; label: string }> = [
    { id: 'ten', label: '10:1 · lighter, backdrivable feel & higher moving efficiency (more holding heat)' },
    { id: 'twenty', label: '20:1 · 4× cooler static holding & more torque headroom (4× heavier feel)' },
];

const TERMS: readonly LessonTerm[] = [
  { term: 'Actuator', definition: 'A bare electric motor paired with a mechanical transmission (such as a planetary gearbox) and drive to match a real joint’s torque and speed.' },
  { term: 'Gear ratio (N:1)', definition: 'Multiplies torque by N and divides speed by N while keeping mechanical power (τ · ω) unchanged in an ideal gearbox.' },
  { term: 'Constant-power hyperbola', definition: 'The curve τ_motor = P_joint / ω_motor traced across the torque–speed map as you vary gear ratio for a fixed joint job.' },
  { term: 'Reflected rotor inertia', definition: 'How heavy the motor’s spinning rotor feels at the output shaft: J_reflected = J_rotor × N².' },
  { term: 'Quasi-direct-drive (QDD)', definition: 'A high-torque pancake motor paired with a low gear ratio (typically 5:1–12:1) so reflected inertia stays low and the joint stays backdrivable.' },
  { term: 'Holding heat scaling', definition: 'Holding static joint torque scales motor torque as 1/N, so holding copper heat scales as 1/N² (doubling ratio cuts holding heat to a quarter).' },
];

const KNOWLEDGE_CHECK: KnowledgeCheckQuestion[] = [
  {
    id: 'gear-power',
    prompt: 'A joint needs 60 N·m at 90 rpm (565 W). You switch from a 10:1 gearbox to a 20:1 gearbox (ideal, no friction). How much mechanical power must the motor supply?',
    options: ['Half as much (283 W).', 'The exact same 565 W (half the torque at twice the speed).', 'Twice as much (1,130 W).'],
    correctIndex: 1,
    explanation: 'A gearbox trades torque for speed (τ/N × N·ω = τ·ω), moving the motor’s operating point along a constant-power hyperbola without creating or destroying power.',
  },
  {
    id: 'reflected-inertia',
    prompt: 'You double a joint’s gear ratio from 10:1 to 20:1 on the same motor. How does the rotor’s reflected inertia feel at the output shaft?',
    options: ['Twice as heavy (2×).', 'Four times as heavy (4×).', 'Half as heavy (0.5×).'],
    correctIndex: 1,
    explanation: 'Reflected inertia scales with the gear ratio squared: J_ref = J_rotor × N². Doubling N multiplies reflected inertia by 2² = 4×.',
  },
  {
    id: 'holding-heat',
    prompt: 'A robotic joint must hold 60 N·m completely still (0 rpm). Doubling the gear ratio from 10:1 to 20:1 changes the motor’s holding copper heat to…',
    options: ['A quarter of the heat (1/4×).', 'Half the heat (1/2×).', 'The same heat.'],
    correctIndex: 0,
    explanation: 'Doubling N halves the motor torque needed (6 → 3 N·m). Since copper heat P_Cu = (τ_m / Km)² scales with torque squared, holding heat drops to (1/2)² = 1/4 (33.2 W → 8.3 W).',
  },
  {
    id: 'qdd-tradeoff',
    prompt: 'Why do dynamic legged robots prefer low-ratio QDD actuators (e.g. 8:1–10:1) while slow industrial holding arms often use high ratios (20:1–50:1)?',
    options: [
      'Low ratios keep reflected rotor inertia (∝ N²) small for safe ground impacts and backdrivability, whereas high ratios slash holding copper heat (∝ 1/N²) when static torque matters more than impact transparency.',
      'High-ratio gearboxes cannot rotate faster than 10 rpm.',
      'Low ratios reduce copper heat more than high ratios.',
    ],
    correctIndex: 0,
    explanation: 'Ratio is the central actuator trade-off: N² hurts impact feel & pushes moving speed toward field weakening, while 1/N² dramatically reduces static holding heat.',
  },
];

const fmtHeat = (value: number) => `${value < 10 ? value.toFixed(1) : Math.round(value).toLocaleString()} W`;
const fmtPct = (value: number) => `${value < 10 ? value.toFixed(0) : value.toFixed(1)}%`;
const fmtInertia = (value: number) => `${value.toFixed(value < 0.01 ? 5 : 3)} kg·m²`;
const fmtMultiple = (value: number) => (value < 1 ? `${value.toFixed(2)}×` : `${value.toFixed(1)}×`);

export const LearningLessonTwentyOneActuator: React.FC<LearningLessonTwentyOneActuatorProps> = ({
  onBackToCatalog,
  onBackHome,
  onNextLesson,
  nextLessonLabel,
  stage,
  onStageChange,
  onHeaderProgressChange,
}) => {
  const solveClient = useLessonSolveClient();
  const { isLessonComplete, setLessonComplete } = useLearningProgress();
  const [progress, dispatch] = React.useReducer(actuatorLabReducer, undefined, () => (
    isLessonComplete(LESSON_ID)
      ? completedActuatorLabProgress()
      : readStoredActuatorProgress(readLessonSession(LESSON_ID).labProgress) ?? createActuatorLabProgress()
  ));
  React.useEffect(() => { writeLessonSessionValue(LESSON_ID, 'labProgress', progress); }, [progress]);
  const storedStageRef = React.useRef(readLessonSession(LESSON_ID).stage);
  const storedAfterRef = React.useRef<ActuatorAfterSolve | null>(
    readStoredActuatorAfter(readLessonSession(LESSON_ID).afterSolve),
  );

  const [internalStage, setInternalStage] = React.useState<LearningLessonStage>('design');
  const [afterSolve, setAfterSolve] = React.useState<ActuatorAfterSolve | null>(null);
  React.useEffect(() => { writeLessonSessionValue(LESSON_ID, 'afterSolve', afterSolve); }, [afterSolve]);

  const [envelopeData, setEnvelopeData] = React.useState<SpeedGearLessonData | null>(null);
  const [lossesData, setLossesData] = React.useState<LossesLessonData | null>(null);
  const [asked, setAsked] = React.useState(false);
  const [solving, setSolving] = React.useState(false);
  const [solveError, setSolveError] = React.useState<string | null>(null);
  const [ratio, setRatio] = React.useState<number>(10);
  const [canvasView, setCanvasView] = React.useState<CanvasView>('train');
  const [camera, setCamera] = React.useState<{ preset: GearboxCameraPreset; nonce: number }>({ preset: 'angle', nonce: 0 });
  const [gearDockSlot, setGearDockSlot] = React.useState<HTMLSpanElement | null>(null);
  const [knowledgePassed, setKnowledgePassed] = React.useState(() => isLessonComplete(LESSON_ID));
  const checkRef = React.useRef<HTMLDivElement | null>(null);
  const mountedRef = React.useRef(true);
  const inFlightRef = React.useRef(false);
  const solveAbort = useLessonSolveAbort();
  React.useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const powerDone = powerComplete(progress);
  const gearDone = gearComplete(progress);
  const feelDone = feelComplete(progress);
  const heatDone = heatComplete(progress);
  const labDone = actuatorLabComplete(progress);

  const requestedStage = stage ?? internalStage;
  const lessonStage: LearningLessonStage = !powerDone
    ? 'design'
    : !gearDone && requestedStage === 'solve'
      ? 'mesh'
      : requestedStage;
  const panel: Panel = lessonStage !== 'solve' || afterSolve === null || !feelDone
    ? lessonStage
    : afterSolve === 'check' && labDone
      ? 'check'
      : afterSolve === 'choose' && heatDone
        ? 'choose'
        : afterSolve === 'efficiency' && heatDone
          ? 'efficiency'
          : 'heat';
  const panelIndex = PANELS.findIndex((item) => item.id === panel);
  const panelItem = PANELS[panelIndex];
  const checkOpen = panel === 'check';

  const solved = hasSolvedActuator(progress);
  const full = solved ? envelopeData : null;
  const losses = solved ? lossesData : null;
  const wantData = (envelopeData === null || lossesData === null)
    && (solved || (asked && canSolveActuator(progress)));

  React.useEffect(() => {
    if (!wantData || solving || solveError !== null || inFlightRef.current) return;
    inFlightRef.current = true;
    setSolving(true);
    const signal = solveAbort.start();
    // One after the other: both use the app's one solve lane, and it refuses a second solve while the first runs.
    (async () => {
      const envRes = envelopeData ?? await solveClient.fetchSpeedGearSolve(BUS_V, signal);
      const lossRes = lossesData ?? await solveClient.fetchLossesSolve(signal);
      return [envRes, lossRes] as const;
    })().then(([envRes, lossRes]) => {
      if (mountedRef.current) {
        setEnvelopeData(envRes);
        setLossesData(lossRes);
      }
    }).catch((error: unknown) => {
      if (signal.aborted) return; // The learner left the lesson: not a failure.
      if (mountedRef.current) setSolveError(error instanceof Error ? error.message : 'The solve did not finish.');
    }).finally(() => {
      inFlightRef.current = false;
      if (mountedRef.current) setSolving(false);
    });
  }, [envelopeData, lossesData, solveAbort, solveClient, solveError, solving, wantData]);

  React.useEffect(() => {
    if (asked && envelopeData && lossesData && canSolveActuator(progress)) {
      dispatch({ type: 'solved', key: ACTUATOR_SOLVE_KEY });
    }
  }, [asked, envelopeData, lossesData, progress]);

  const ask = () => {
    setSolveError(null);
    setAsked(true);
  };
  const waiting = asked && canSolveActuator(progress) && !solved;
  const busy = solving || waiting;

  const openPanel = React.useCallback((nextPanel: Panel) => {
    const after: ActuatorAfterSolve | null = nextPanel === 'heat' || nextPanel === 'efficiency' || nextPanel === 'choose' || nextPanel === 'check'
      ? nextPanel : null;
    const nextStage: LearningLessonStage = after ? 'solve' : nextPanel as LearningLessonStage;
    setInternalStage(nextStage);
    onStageChange?.(nextStage);
    setAfterSolve(after);
    if (nextPanel === 'design') setCanvasView(solved ? 'curve' : 'train');
    else if (nextPanel === 'mesh') setCanvasView('curve');
    else if (nextPanel === 'solve') setCanvasView('feel');
    else if (nextPanel === 'heat') setCanvasView('hold');
    else if (nextPanel === 'efficiency') setCanvasView('map');
    else if (nextPanel === 'choose') setCanvasView('tradeoffs');
  }, [onStageChange, solved]);

  useLessonResume(LESSON_ID, lessonStage, () => {
    const storedStage = storedStageRef.current;
    if (storedStage === 'solve') openPanel(storedAfterRef.current ?? storedStage);
    else if (storedStage === 'mesh') openPanel(storedStage);
  });
  React.useEffect(() => {
    if (checkOpen) checkRef.current?.focus({ preventScroll: true });
  }, [checkOpen]);
  React.useEffect(() => {
    if (labDone && knowledgePassed) setLessonComplete(LESSON_ID, true);
  }, [knowledgePassed, labDone, setLessonComplete]);

  React.useEffect(() => {
    if (panel === 'mesh' && powerDone && !progress.ratiosTried.includes(ratio)) {
      dispatch({ type: 'try-ratio', ratio });
    }
  }, [panel, powerDone, progress.ratiosTried, ratio]);

  const tryRatio = (next: number) => {
    setRatio(next);
    if (powerDone) dispatch({ type: 'try-ratio', ratio: next });
  };

  const rotorJ = full?.rotor_inertia_kg_m2 ?? 7.21e-4;
  const km = losses?.Km_Nm_per_sqrt_W ?? 1.04;
  const checks = full ? GEAR_RATIOS.map((r) => checkRatio(full.continuous, r)) : [];
  const shownCheck = checks.find((c) => c.ratio === ratio) ?? checks[1] ?? null;
  const tenCheck = checks.find((c) => c.ratio === 10) ?? null;
  const twentyCheck = checks.find((c) => c.ratio === 20) ?? null;
  const feelCheck = full ? reflectedInertia(rotorJ, FEEL_RATIO) : null;
  const feelAnswer = full ? inertiaAnswer(rotorJ) : CORRECT_INERTIA_PREDICTION;

  const movingSplitFor = React.useCallback((r: number) => (
    losses ? powerSplit(losses, JOINT_TORQUE_NM / r, JOINT_SPEED_RPM * r) : null
  ), [losses]);
  const tenMoving = React.useMemo(() => movingSplitFor(10), [movingSplitFor]);
  const twentyMoving = React.useMemo(() => movingSplitFor(20), [movingSplitFor]);
  const shownMoving = React.useMemo(() => movingSplitFor(ratio), [movingSplitFor, ratio]);
  const holdHeatFor = (r: number) => holdingHeatW(JOINT_TORQUE_NM / r, km);
  const tenHoldW = holdHeatFor(10);
  const twentyHoldW = holdHeatFor(20);
  const shownHoldW = holdHeatFor(ratio);

  const crossoverRpm = React.useMemo(() => estimateIronCrossoverRpm(losses), [losses]);

  const panelComplete: Record<Panel, boolean> = {
    design: powerDone,
    mesh: gearDone,
    solve: feelDone,
    heat: heatDone,
    efficiency: heatDone,
    choose: labDone,
    check: labDone && knowledgePassed,
  };
  const progressSteps = React.useMemo<LearningLessonProgressStep[]>(() => {
    const complete = [powerDone, gearDone, feelDone, heatDone, heatDone, labDone, labDone && knowledgePassed];
    const available = [true, powerDone, gearDone, feelDone, heatDone, heatDone, labDone];
    return PANELS.map((item, index) => ({
      id: item.id,
      label: item.label,
      complete: complete[index],
      available: available[index],
    }));
  }, [feelDone, gearDone, heatDone, knowledgePassed, labDone, powerDone]);

  const headerProgress = React.useMemo<LearningLessonHeaderProgress>(() => ({
    eyebrow: 'Chapter 7 · Lesson 21',
    lessonNumber: 21,
    lessonCount: 22,
    title: 'Actuators: Gearboxes, Inertia & Holding Heat',
    currentStepId: panel,
    steps: progressSteps,
    onStepSelect: (stepId) => {
      if (progressSteps.find((item) => item.id === stepId)?.available) openPanel(stepId as Panel);
    },
  }), [openPanel, panel, progressSteps]);
  React.useEffect(() => { onHeaderProgressChange?.(headerProgress); }, [headerProgress, onHeaderProgressChange]);

  const solvingNote = 'Loading the 48 V torque–speed & efficiency maps…';

  const footerHint = solveError ? `The solve did not finish: ${solveError}`
    : busy ? solvingNote : undefined;
  const hintTone = solveError ? 'warn' as const : undefined;

  const optionLabel = <T extends string>(
    options: ReadonlyArray<{ id: T; label: string }>,
    id: T | null,
  ) => options.find((item) => item.id === id)?.label;

  const goalCard = (
    <LessonGoal step={panelIndex + 1} total={PANELS.length} title={panelItem.title} detail={panelItem.summary} />
  );

  const ratioPicker = (
    <div className="back-emf-field">
      <span>Planetary gearbox ratio</span>
      <LessonSegmented
        stretch
        label="Planetary gear ratio"
        value={String(ratio)}
        onChange={(id) => tryRatio(Number(id))}
        options={GEAR_RATIOS.map((r) => ({ id: String(r), label: `${r}:1` }))}
      />
    </div>
  );

  const actuatorRecap = (
    <Ch3Disclosure title="Recap & gear ratios primer" badge="6 min primer" defaultOpen={false}>
      <a className="gear-primer-callout" href="/tutorials/gear-primer">
        <div>
          <strong>New to gear ratios &amp; transmissions?</strong>
          <span>6-min interactive mechanical primer: teeth, power, planetary stages &amp; N² inertia.</span>
        </div>
        <em>Open primer →</em>
      </a>
      <Ch3RecapBridge
        kicker="Chapter 7 · Bare motor → joint actuator"
        items={[
          {
            badge: 'L19–20',
            title: 'Bare motor maps on 48 V',
            tone: 'cyan',
            body: <>Holds 8.69 N·m up to 1,064 rpm (1,080 W peak) with ~94% peak efficiency near base speed.</>,
          },
          {
            badge: 'L21 · Actuator',
            title: 'Add a gearbox for a 60 N·m knee',
            tone: 'emerald',
            highlight: true,
            body: <>Pair that motor with a planetary gearbox to drive a robot knee (60 N·m @ 90 rpm = 565 W).</>,
          },
        ]}
      />
    </Ch3Disclosure>
  );

  const designSections: readonly LessonAccordionItem[] = [
    {
      id: 'predict',
      label: 'Predict actuator motor power',
      status: progress.powerPrediction !== null ? 'done' : 'active',
      summary: optionLabel(POWER_OPTIONS, progress.powerPrediction),
      content: (
        <>
          <p className="lesson-lab-note">A robot knee needs <strong>{JOINT_TORQUE_NM} N·m @ {JOINT_SPEED_RPM} rpm ({Math.round(JOINT_POWER_W)} W)</strong>, nearly 7× our bare motor’s stall torque.</p>
          <LessonQuestion>Putting an ideal gearbox between motor and knee changes the mechanical power the motor must deliver to…</LessonQuestion>
          <LessonChoices
            label="Gearbox power prediction"
            options={POWER_OPTIONS}
            value={progress.powerPrediction}
            correctId={powerDone ? CORRECT_POWER_PREDICTION : undefined}
            onChange={(prediction) => dispatch({ type: 'predict-power', prediction })}
          />
        </>
      ),
    },
    {
      id: 'run',
      label: 'Overlay actuator on 48 V maps',
      status: powerDone ? 'done' : progress.powerPrediction !== null ? 'active' : 'locked',
      summary: full ? `${Math.round(JOINT_POWER_W)} W hyperbola loaded` : undefined,
      content: !powerDone ? (
        <>
          <p className="lesson-lab-note">Load the 48 V torque–speed envelope and 2D efficiency map from Chapter 6 to overlay the {Math.round(JOINT_POWER_W)} W constant-power hyperbola.</p>
          <button
            type="button"
            className="learning-primary-button"
            disabled={busy || (asked && !solveError)}
            onClick={() => { ask(); setCanvasView('curve'); }}
          >
            {busy ? 'Loading maps…' : 'Overlay actuator on 48 V maps'}
          </button>
        </>
      ) : (
        <p className="lesson-lab-note">
          48 V maps loaded: the <strong>{Math.round(JOINT_POWER_W)} W</strong> knee hyperbola sits well below the motor’s {full ? `${Math.round(full.continuous.peak_power_W).toLocaleString()} W` : '…'} peak power.
        </p>
      ),
    },
    {
      id: 'result',
      label: 'What you found',
      status: powerDone ? 'done' : 'locked',
          summary: powerDone ? `Same ${Math.round(JOINT_POWER_W)} W · speed ↔ torque` : undefined,
      content: full ? (
        <>
          <Ch3Verdict
            tone={progress.powerPrediction === CORRECT_POWER_PREDICTION ? 'good' : 'bad'}
            title={`Exact same ${Math.round(JOINT_POWER_W)} W: a gearbox only trades speed for torque`}
            tag="P = τ · ω"
          >
            <ul className="ch3-verdict-list">
              <li><strong>Bare motor vs. joint:</strong> 8.69 N·m is 7× too weak, yet {Math.round(full.continuous.peak_power_W).toLocaleString()} W continuous power easily covers {Math.round(JOINT_POWER_W)} W.</li>
              <li><strong>Constant-power hyperbola:</strong> N:1 slides the operating dot along τ_m = 565 W / ω_m; wherever it dips under the envelope, that ratio fits.</li>
            </ul>
          </Ch3Verdict>
          <Ch3FormulaCard
            kicker="Ideal transmission law"
            equation="τ_joint = N · τ_m  ·  ω_joint = ω_m ÷ N  ·  P unchanged"
            note="Next: test 5:1, 10:1, 20:1, and 40:1 on the 48 V envelope."
            tone="emerald"
          />
        </>
      ) : null,
    },
  ];

  const remainingRatios = GEAR_RATIOS.filter((r) => !progress.ratiosTried.includes(r));
  const meshSections: readonly LessonAccordionItem[] = [
    {
      id: 'ratios',
      label: `Test all 4 planetary ratios (${progress.ratiosTried.length}/${GEAR_RATIOS.length})`,
      status: gearDone ? 'done' : 'active',
      summary: gearDone ? '10:1 & 20:1 fit · 5:1 & 40:1 fail' : `${ratio}:1 (${remainingRatios.length} left)`,
      content: (
        <>
          <p className="lesson-lab-note">Click all four ratios to place {JOINT_TORQUE_NM} N·m @ {JOINT_SPEED_RPM} rpm on the 48 V envelope (try Torque–speed, Drive train &amp; 3D gearbox tabs).</p>
          {ratioPicker}
          {shownCheck ? (
            <Ch3Verdict
              tone={shownCheck.verdict === 'fits' ? 'good' : 'bad'}
              title={`${ratio}:1 → Motor ${fmtTorque(shownCheck.motorTorqueNm)} @ ${fmtRpm(shownCheck.motorSpeedRpm)}`}
              tag={shownCheck.verdict === 'fits' ? 'FITS' : shownCheck.verdict === 'torque' ? 'OVERHEATS' : 'OUT OF VOLTS'}
            >
              <ul className="ch3-verdict-list">
                <li><strong>Ceiling here:</strong> {fmtTorque(shownCheck.availableNm)} motor ({fmtTorque(shownCheck.jointAvailableNm)} joint) · {(GEARBOX_STAGES[ratio] ?? []).length > 1 ? `${(GEARBOX_STAGES[ratio] ?? []).map((s) => `${s}:1`).join('→')} stages` : '1 stage'}.</li>
                {shownCheck.verdict === 'torque' ? <li><strong>Fails on heat:</strong> {fmtTorque(shownCheck.motorTorqueNm)} exceeds the 8.69 N·m continuous limit.</li> : null}
                {shownCheck.verdict === 'speed' ? <li><strong>Fails on volts:</strong> {fmtRpm(shownCheck.motorSpeedRpm)} exceeds the 3,270 rpm voltage ceiling.</li> : null}
                {shownCheck.verdict === 'fits' ? <li><strong>Fits envelope!</strong> {ratio === 10 ? 'Lands squarely in flat MTPA.' : 'Lands in field weakening with spare stall torque.'}</li> : null}
              </ul>
            </Ch3Verdict>
          ) : null}
        </>
      ),
    },
    {
      id: 'result',
      label: 'What you found',
      status: gearDone ? 'done' : 'locked',
      summary: gearDone ? '10:1 & 20:1 clear 48 V' : undefined,
      content: (
        <Ch3Verdict tone="good" title="Feasible window: 10:1 and 20:1 both clear 48 V" tag="2 winners">
          <ul className="ch3-verdict-list">
            <li><strong>5:1 fails (heat):</strong> asks the motor for 12.0 N·m, above its 8.69 N·m all-day limit.</li>
            <li><strong>40:1 fails (volts):</strong> spins the motor to 3,600 rpm, past its 3,270 rpm ceiling.</li>
            <li><strong>10:1 &amp; 20:1 both fit:</strong> next we compare their reflected feel, holding heat, and moving efficiency.</li>
          </ul>
        </Ch3Verdict>
      ),
    },
  ];

  const solveSections: readonly LessonAccordionItem[] = [
    {
      id: 'predict',
      label: `Predict ${FEEL_RATIO}:1 reflected rotor feel`,
      status: progress.inertiaPrediction !== null ? 'done' : 'active',
      summary: optionLabel(INERTIA_OPTIONS, progress.inertiaPrediction),
      content: (
        <>
          <p className="lesson-lab-note">Bare rotor inertia ({fmtInertia(rotorJ)}) is <strong>{Math.round(LINK_INERTIA_KG_M2 / rotorJ)}× lighter</strong> than the {fmtInertia(LINK_INERTIA_KG_M2)} lower leg.</p>
          <LessonQuestion>Through a {FEEL_RATIO}:1 gearbox, when the foot strikes the ground, the spinning rotor feels…</LessonQuestion>
          <LessonChoices
            label="Reflected rotor feel prediction"
            options={INERTIA_OPTIONS}
            value={progress.inertiaPrediction}
            correctId={feelDone ? feelAnswer : undefined}
            onChange={(prediction) => { dispatch({ type: 'predict-inertia', prediction }); setCanvasView('feel'); }}
          />
        </>
      ),
    },
    {
      id: 'result',
      label: 'What you found',
      status: feelDone ? 'done' : 'locked',
      summary: feelCheck ? `${fmtMultiple(feelCheck / LINK_INERTIA_KG_M2)} leg at 10:1 (N²)` : undefined,
      content: (
        <>
          <Ch3Verdict
            tone={progress.inertiaPrediction === feelAnswer ? 'good' : 'bad'}
            title={`Through 10:1, the tiny rotor feels ${feelCheck ? fmtMultiple(feelCheck / LINK_INERTIA_KG_M2) : '1.4×'} heavier than the leg!`}
            tag="N² law"
          >
            <ul className="ch3-verdict-list">
              <li><strong>Why N²?</strong> Rotor accelerates N× faster (N× torque) and multiplies back through N:1 → <strong>N²</strong>.</li>
              <li><strong>10:1 ({fmtMultiple((feelCheck ?? 0) / LINK_INERTIA_KG_M2)} leg):</strong> agile &amp; backdrivable (QDD).</li>
              <li><strong>20:1 ({fmtMultiple(reflectedInertia(rotorJ, 20) / LINK_INERTIA_KG_M2)}) / 40:1 ({fmtMultiple(reflectedInertia(rotorJ, 40) / LINK_INERTIA_KG_M2)}):</strong> 4× to 16× heavier impact feel!</li>
            </ul>
          </Ch3Verdict>
          <Ch3FormulaCard
            kicker="Why robotics favors low ratios (QDD)"
            equation="J_reflected = J_rotor × N²"
            note="Doubling gear ratio quadruples impact inertia, so dynamic legged robots keep N around 6:1–12:1."
            tone="cyan"
          />
        </>
      ),
    },
  ];

  const heatSections: readonly LessonAccordionItem[] = [
    {
      id: 'predict',
      label: 'Predict 10:1 → 20:1 holding heat',
      status: progress.heatPrediction !== null ? 'done' : 'active',
      summary: optionLabel(HEAT_OPTIONS, progress.heatPrediction),
      content: (
        <>
          <p className="lesson-lab-note">Holding <strong>{JOINT_TORQUE_NM} N·m at 0 rpm</strong> through 10:1 asks for 6.0 N·m and burns <strong>{fmtHeat(tenHoldW)}</strong> of copper heat.</p>
          <LessonQuestion>Switch from 10:1 to 20:1 while holding the exact same {JOINT_TORQUE_NM} N·m still. Holding copper heat becomes…</LessonQuestion>
          <LessonChoices
            label="Holding heat scaling prediction"
            options={HEAT_OPTIONS}
            value={progress.heatPrediction}
            correctId={heatDone ? CORRECT_HOLD_HEAT_PREDICTION : undefined}
            onChange={(prediction) => { dispatch({ type: 'predict-heat', prediction }); setCanvasView('hold'); }}
          />
        </>
      ),
    },
    {
      id: 'result',
      label: 'What you found',
      status: heatDone ? 'done' : 'locked',
      summary: heatDone ? `4× cooler (${fmtHeat(tenHoldW)} → ${fmtHeat(twentyHoldW)})` : undefined,
      content: (
        <>
          <Ch3Verdict
            tone={progress.heatPrediction === CORRECT_HOLD_HEAT_PREDICTION ? 'good' : 'bad'}
            title={`Holding heat drops 4× (${fmtHeat(tenHoldW)} → ${fmtHeat(twentyHoldW)})`}
            tag="1/N² copper"
          >
            <ul className="ch3-verdict-list">
              <li><strong>Half the motor torque:</strong> doubling ratio halves motor torque (6.0 → 3.0 N·m).</li>
              <li><strong>Quarter the copper heat:</strong> P_Cu = (τ_m ÷ Km)² scales as τ², cutting heat to <strong>1/4</strong> ({fmtHeat(twentyHoldW)}).</li>
            </ul>
          </Ch3Verdict>
          <Ch3FormulaCard
            kicker="Static holding vs. impact feel"
            equation="Holding heat ∝ 1 ÷ N²   vs.   Reflected feel ∝ N²"
            note="Next: compare where 10:1 and 20:1 land while moving on the 2D Efficiency Map."
            tone="amber"
          />
        </>
      ),
    },
  ];

  const efficiencySections: readonly LessonAccordionItem[] = [
    {
      id: 'compare',
      label: `Compare 10:1 vs 20:1 at ${JOINT_SPEED_RPM} rpm`,
      status: 'done',
      summary: tenMoving && twentyMoving ? `${fmtPct(tenMoving.efficiencyPct)} vs ${fmtPct(twentyMoving.efficiencyPct)}` : undefined,
      content: (
        <>
          <Ch3Verdict
            tone="info"
            title={`Moving @ ${JOINT_SPEED_RPM} rpm: 10:1 (${tenMoving ? fmtPct(tenMoving.efficiencyPct) : '…'}) vs. 20:1 (${twentyMoving ? fmtPct(twentyMoving.efficiencyPct) : '…'})`}
            tag="2D η map"
          >
            <ul className="ch3-verdict-list">
              <li><strong>10:1 (900 rpm):</strong> sits in the MTPA peak island with low iron loss and zero FW current ({tenMoving ? fmtHeat(tenMoving.copperW + tenMoving.ironW) : '…'} total loss).</li>
              <li><strong>20:1 (1,800 rpm):</strong> less copper heat, but higher f² iron loss + FW current ({twentyMoving ? fmtHeat(twentyMoving.copperW + twentyMoving.ironW) : '…'} total loss).</li>
              <li><strong>At 0 rpm hold (left edge):</strong> efficiency is 0% for both, where 20:1 shines.</li>
            </ul>
          </Ch3Verdict>
          <Ch3FormulaCard
            kicker="Moving vs. holding trade-off"
            equation="10:1 → best moving η & feel  ·  20:1 → 4× cooler holding"
            note="Hover the 2D Efficiency Map to inspect copper vs. iron loss."
            tone="cyan"
          />
        </>
      ),
    },
  ];

  const chooseSections: readonly LessonAccordionItem[] = [
    {
      id: 'pick',
      label: 'Pick actuator ratio (10:1 vs 20:1)',
      status: progress.ratioChoice !== null ? 'done' : 'active',
      summary: progress.ratioChoice === 'ten' ? '10:1 (Agile QDD)' : progress.ratioChoice === 'twenty' ? '20:1 (Static holding)' : undefined,
      content: (
        <>
          <p className="lesson-lab-note">Both clear the 48 V envelope for {JOINT_TORQUE_NM} N·m @ {JOINT_SPEED_RPM} rpm. Compare all four ratios on the <strong>Tradeoffs</strong> tab.</p>
          <LessonQuestion>Which planetary ratio would you put in this knee actuator?</LessonQuestion>
          <LessonChoices
            label="Actuator ratio choice"
            options={RATIO_OPTIONS}
            value={progress.ratioChoice}
            graded={false}
            onChange={(choice) => {
              dispatch({ type: 'choose-ratio', choice });
              setRatio(choice === 'ten' ? 10 : 20);
            }}
          />
        </>
      ),
    },
    {
      id: 'result',
      label: 'Your design trade-off',
      status: progress.ratioChoice !== null ? 'done' : 'locked',
      summary: progress.ratioChoice === 'ten' ? 'Agile impact-safe QDD' : progress.ratioChoice === 'twenty' ? '4× cooler static holding' : undefined,
      content: progress.ratioChoice ? (
        <Ch3Verdict
          tone="good"
          title={progress.ratioChoice === 'ten' ? '10:1 · Agile Quasi-Direct-Drive (QDD)' : '20:1 · High-Torque Static Holding Actuator'}
          tag="Valid design"
        >
          <p className="ch3-verdict-body">
            {progress.ratioChoice === 'ten'
              ? `10:1 fits in one compact stage, keeps reflected feel at 1.4× the leg, and hits ${tenMoving ? fmtPct(tenMoving.efficiencyPct) : '93%'} efficiency while moving. Ideal for dynamic impact-safe robotics.`
              : `20:1 cuts holding copper heat 4× down to ${fmtHeat(twentyHoldW)} and doubles stall torque margin to ${twentyCheck ? fmtTorque(twentyCheck.jointStallNm) : '174 N·m'}. Ideal for heavy crouching or slow lifting.`}
          </p>
        </Ch3Verdict>
      ) : null,
    },
  ];

  const activeSections = panel === 'design' ? designSections
    : panel === 'mesh' ? meshSections
      : panel === 'solve' ? solveSections
        : panel === 'heat' ? heatSections
          : panel === 'efficiency' ? efficiencySections
            : chooseSections;
  const activeRecommendedId = panel === 'design'
    ? (progress.powerPrediction === null ? 'predict' : !powerDone ? 'run' : 'result')
    : panel === 'mesh'
      ? (gearDone ? 'result' : 'ratios')
      : panel === 'solve'
        ? (progress.inertiaPrediction === null ? 'predict' : 'result')
        : panel === 'heat'
          ? (progress.heatPrediction === null ? 'predict' : 'result')
          : panel === 'efficiency'
            ? 'compare'
            : (progress.ratioChoice === null ? 'pick' : 'result');

  const exerciseControls = (
    <>
      {panel === 'design' ? actuatorRecap : null}
      <LessonAccordion
        label={`${panelItem.label} steps`}
        resetKey={panel}
        recommendedId={activeRecommendedId}
        items={activeSections}
      />
    </>
  );

  const nextPanel = PANELS[panelIndex + 1]?.id ?? null;
  const primaryLabel = panel === 'choose' ? 'Next: Check →' : `Next: ${PANELS[panelIndex + 1]?.label ?? ''} →`;

  const chartSeries: EnvelopeChartSeries[] = full ? [
    { id: 'cont', label: 'Continuous (all-day)', curve: full.continuous, tone: 'amber' },
    { id: 'peak', label: 'Peak (burst, 3× A)', curve: full.peak, tone: 'cyan', dashed: true },
  ] : [];
  const chartYMaxTorque = React.useMemo(() => {
    const peak = full ? Math.max(full.peak.stall_torque_Nm, full.continuous.stall_torque_Nm) : 14;
    return Math.max(15, Math.ceil((peak * 1.15) / 5) * 5);
  }, [full]);

  const chartMarkers: EnvelopeChartMarker[] = checks
    .filter((c) => progress.ratiosTried.includes(c.ratio) || c.ratio === ratio)
    .map((c) => ({
      id: `r:${c.ratio}`,
      label: `${c.ratio}:1`,
      speedRpm: c.motorSpeedRpm,
      torqueNm: c.motorTorqueNm,
      fits: c.verdict === 'fits',
      active: c.ratio === ratio,
    }));

  const mapMarkers: EfficiencyMapMarker[] = [
    ...(tenMoving ? [{ id: 'm10', torqueNm: tenMoving.torqueNm, speedRpm: tenMoving.speedRpm, label: `10:1 (${fmtPct(tenMoving.efficiencyPct)})`, active: ratio === 10 }] : []),
    ...(twentyMoving ? [{ id: 'm20', torqueNm: twentyMoving.torqueNm, speedRpm: twentyMoving.speedRpm, label: `20:1 (${fmtPct(twentyMoving.efficiencyPct)})`, active: ratio === 20 }] : []),
    ...(losses ? [{ id: 'hold10', torqueNm: JOINT_TORQUE_NM / 10, speedRpm: 0, label: `Hold 10:1 (${fmtHeat(tenHoldW)})` }] : []),
    ...(losses ? [{ id: 'hold20', torqueNm: JOINT_TORQUE_NM / 20, speedRpm: 0, label: `Hold 20:1 (${fmtHeat(twentyHoldW)})` }] : []),
  ];

  const tradeoffRows = checks.map((c) => {
    const mv = movingSplitFor(c.ratio);
    const refJ = reflectedInertia(rotorJ, c.ratio);
    return {
      ratio: c.ratio,
      motorTorqueNm: c.motorTorqueNm,
      motorSpeedRpm: c.motorSpeedRpm,
      fits: c.verdict === 'fits',
      verdictText: c.verdict === 'fits' ? 'Fits envelope' : c.verdict === 'torque' ? 'Overheats (τ > 8.7 N·m)' : 'Out of volts (> 3,270 rpm)',
      reflectedKgM2: refJ,
      feelMultiple: refJ / LINK_INERTIA_KG_M2,
      movingEtaPct: mv ? mv.efficiencyPct : null,
      movingHeatW: mv ? mv.copperW + mv.ironW : null,
      holdingHeatW: holdHeatFor(c.ratio),
    };
  });

  const views: ReadonlyArray<{ id: CanvasView; label: string; disabled?: boolean }> = [
    { id: 'train', label: 'Drive train' },
    { id: 'gear3d', label: '3D gearbox' },
    { id: 'curve', label: 'Torque–speed', disabled: !full },
    { id: 'feel', label: 'Reflected feel', disabled: !full },
    { id: 'hold', label: 'Holding heat', disabled: !losses },
    { id: 'map', label: 'Efficiency map', disabled: !losses },
    { id: 'tradeoffs', label: 'Tradeoffs', disabled: !full },
  ];
  const shownView: CanvasView = views.some((view) => view.id === canvasView && !view.disabled)
    ? canvasView : (full ? 'curve' : 'train');

  const activeMotorRpm = JOINT_SPEED_RPM * ratio;
  const activeMotorNm = JOINT_TORQUE_NM / ratio;

  const canvasBody = shownView === 'curve' ? (
    <LessonLabViewport label="48 V Torque–speed envelope + 565 W actuator hyperbola" className="is-centered">
      {full ? (
        <InteractiveTorqueSpeedChart
          series={chartSeries}
          xMax={4000}
          yMaxTorque={chartYMaxTorque}
          markers={panel === 'design' ? [] : chartMarkers}
          powerLineW={JOINT_POWER_W}
          showRegions
        />
      ) : <p className="mc-empty">{busy ? solvingNote : 'Load the 48 V motor maps first.'}</p>}
    </LessonLabViewport>
  ) : shownView === 'hold' ? (
    <LessonLabViewport label="Static holding copper heat at 0 rpm · 1/N² law" className="is-centered">
      {tradeoffRows.length > 0 ? (
        <HoldingHeatBoard
          jointTorqueNm={JOINT_TORQUE_NM}
          km={km}
          rows={tradeoffRows}
          activeRatio={ratio}
          onSelectRatio={tryRatio}
        />
      ) : <p className="mc-empty">{busy ? solvingNote : 'Load the 48 V motor maps first.'}</p>}
    </LessonLabViewport>
  ) : shownView === 'map' ? (
    <LessonLabViewport label="48 V 2D Efficiency Map · 10:1 vs. 20:1 actuator points" className="is-centered">
      {losses ? (
        <InteractiveEfficiencyMap
          title="Actuator Ratios on coilEM’s 2D Efficiency Map"
          subtitle={`Compare 10:1 (MTPA sweet spot, ${tenMoving ? fmtPct(tenMoving.efficiencyPct) : '…'} moving / ${fmtHeat(tenHoldW)} hold) vs. 20:1 (field weakening, ${twentyMoving ? fmtPct(twentyMoving.efficiencyPct) : '…'} moving / ${fmtHeat(twentyHoldW)} hold).`}
          data={losses}
          markers={mapMarkers}
          defaultGuideOpen={false}
          showControlNote={false}
        />
      ) : <p className="mc-empty">{busy ? solvingNote : 'Load the 48 V motor maps first.'}</p>}
    </LessonLabViewport>
  ) : shownView === 'train' ? (
    <LessonLabViewport label={`48 V battery → 12s/14p motor → ${ratio}:1 gearbox → knee`} className="is-centered">
      <div className="ch3-visual-board">
        <LessonDriveTrain
          ratio={ratio}
          batteryText={`${BUS_V} V`}
          jointName="Knee"
          motor={{
            speedRpm: activeMotorRpm,
            torqueText: fmtTorque(activeMotorNm),
            speedText: fmtRpm(activeMotorRpm),
          }}
          joint={{
            speedRpm: JOINT_SPEED_RPM,
            torqueText: `${JOINT_TORQUE_NM} N·m`,
            speedText: fmtRpm(JOINT_SPEED_RPM),
          }}
          heat={heatDone && shownMoving ? {
            share: Math.min(1, (shownMoving.copperW + shownMoving.ironW) / 90),
            text: `${fmtHeat(shownMoving.copperW + shownMoving.ironW)} moving · ${fmtHeat(shownHoldW)} hold`,
          } : null}
          status={shownCheck ? {
            tone: shownCheck.verdict === 'fits' ? 'ok' : 'danger',
            text: shownCheck.verdict === 'fits' ? 'Fits continuous envelope' : shownCheck.verdict === 'torque' ? 'Overheats (τ too high)' : 'Out of volts (rpm too high)',
          } : null}
        />
        <p className="mc-caption">
          {panel === 'design' && progress.powerPrediction === null
            ? `A ${ratio}:1 planetary gearbox couples our 12s/14p motor to the ${JOINT_TORQUE_NM} N·m @ ${JOINT_SPEED_RPM} rpm knee joint.`
            : panel === 'design'
        ? `Every ideal ratio multiplies torque by N and divides speed by N, keeping mechanical power constant at ${Math.round(JOINT_POWER_W)} W.`
        : `Switch ratios to watch motor shaft speed multiply by N while motor torque divides by N, keeping mechanical power constant at ${Math.round(JOINT_POWER_W)} W.`}
        </p>
      </div>
    </LessonLabViewport>
  ) : shownView === 'gear3d' ? (
    <LessonLabViewport label={`12s/14p motor + ${ratio}:1 planetary gearbox · drag to orbit`}>
      <div className="mc-skew-3d-stack">
        <React.Suspense fallback={<p className="mc-empty">Loading 3D planetary gearbox…</p>}>
          <LessonGearbox3D
            ratio={ratio}
            motorSpeedRpm={activeMotorRpm}
            motorLengthMm={40}
            heatShare={heatDone && shownMoving ? Math.min(1, (shownMoving.copperW + shownMoving.ironW) / 90) : null}
            camera={camera.preset}
            cameraNonce={camera.nonce}
            label={`Motor with a ${ratio}:1 planetary gearbox in three dimensions`}
            dockSlot={gearDockSlot}
          />
        </React.Suspense>
        <p className="mc-caption">
          {(GEARBOX_STAGES[ratio] ?? []).length > 1
            ? `${ratio}:1 stacks ${(GEARBOX_STAGES[ratio] ?? []).map((s) => `${s}:1`).join(' → ')} planetary stages (longer, heavier, more backlash).`
            : `${ratio}:1 fits cleanly in a single compact planetary stage.`} Speeds slowed {GEARBOX_SLOWDOWN}×.
        </p>
      </div>
    </LessonLabViewport>
  ) : shownView === 'feel' ? (
    <LessonLabViewport label="Reflected rotor inertia vs. lower leg inertia (J × N²)" className="is-centered">
      {full ? (
        <InertiaFeelBoard
          linkInertiaKgM2={LINK_INERTIA_KG_M2}
          reflected10={reflectedInertia(rotorJ, 10)}
          reflected20={reflectedInertia(rotorJ, 20)}
          coggingNm={COGGING_NM}
          activeRatio={ratio}
          onSelectRatio={tryRatio}
        />
      ) : <p className="mc-empty">Solve the maps first.</p>}
    </LessonLabViewport>
  ) : (
    <LessonLabViewport label="Unified actuator trade-offs · Envelope · Feel · Heat · Efficiency" className="is-centered">
      {tradeoffRows.length > 0 ? (
        <ActuatorTradeoffBoard
          rows={tradeoffRows}
          chosenRatio={ratio}
          showFeel={feelDone}
          showHeat={heatDone}
          onSelectRatio={tryRatio}
        />
      ) : <p className="mc-empty">Try the ratios first.</p>}
    </LessonLabViewport>
  );

  const inspectPanel = (
    <LessonLabPanel
      side="inspect"
      kicker="Inspect"
      title="Actuator metrics"
      summary="Live torque–speed fit, reflected inertia (N²), moving efficiency, and holding heat (1/N²)."
      label="Lesson measurements and terms"
      scrollTopKey={panel}
    >
      <Ch3KpiGrid
        items={[
          {
            label: 'Gear ratio',
            value: `${ratio}:1`,
            sub: `${fmtTorque(activeMotorNm)} @ ${fmtRpm(activeMotorRpm)}`,
            tone: shownCheck ? (shownCheck.verdict === 'fits' ? 'emerald' : 'rose') : 'amber',
          },
          {
            label: 'Joint power',
            value: `${Math.round(JOINT_POWER_W)} W`,
            sub: `${JOINT_TORQUE_NM} N·m @ ${JOINT_SPEED_RPM} rpm`,
            tone: 'cyan',
          },
          {
            label: 'Rotor feel (N²)',
            value: feelDone ? fmtMultiple(reflectedInertia(rotorJ, ratio) / LINK_INERTIA_KG_M2) : PENDING,
            sub: feelDone ? fmtInertia(reflectedInertia(rotorJ, ratio)) : 'Revealed in Feel',
            tone: feelDone ? (ratio <= 10 ? 'emerald' : ratio === 20 ? 'amber' : 'rose') : 'neutral',
            pending: !feelDone,
          },
          {
            label: 'Holding heat (0 rpm)',
            value: heatDone ? fmtHeat(shownHoldW) : PENDING,
            sub: !heatDone ? 'Revealed in Hold' : shownMoving ? `Moving η ${fmtPct(shownMoving.efficiencyPct)}` : 'Outside 48 V moving map',
            tone: heatDone ? (shownHoldW <= 12 ? 'emerald' : 'amber') : 'neutral',
            pending: !heatDone,
          },
        ]}
      />

      {heatDone && shownMoving ? (
        <LossSplitGaugeSvg
          label={`${ratio}:1 moving (${fmtTorque(activeMotorNm)} @ ${fmtRpm(activeMotorRpm)})`}
          split={shownMoving}
          crossoverRpm={crossoverRpm}
          poles={14}
          showIronSplit
        />
      ) : null}


      <Ch3Disclosure title="Actuator trade-off snapshot" badge={`${ratio}:1`}>
        <dl className="back-emf-readout">
          <Readout label="Motor demand" value={`${fmtTorque(activeMotorNm)} @ ${fmtRpm(activeMotorRpm)}`} formula={`60 ÷ ${ratio} · 90 × ${ratio}`} />
          <Readout label="Stall at knee" value={shownCheck ? fmtTorque(shownCheck.jointStallNm) : null} formula={`8.69 × ${ratio}`} />
          <Readout label="Reflected rotor" value={feelDone ? fmtInertia(reflectedInertia(rotorJ, ratio)) : null} formula={`${fmtInertia(rotorJ)} × ${ratio}²`} />
          <Readout label="Holding copper" value={heatDone ? fmtHeat(shownHoldW) : null} formula="(τ_m ÷ Km)² @ 0 rpm" />
        </dl>
      </Ch3Disclosure>

      <Ch3Disclosure title="Actuator rules learned" badge={`${[powerDone, gearDone, feelDone, heatDone, labDone].filter(Boolean).length}/5`}>
        <ol className="mc-derivation">
          <li>An ideal gearbox trades torque and speed along a constant-power hyperbola (P unchanged).</li>
          {gearDone ? <li>Too low a ratio stalls on thermal torque; too high a ratio hits the bus voltage ceiling.</li> : null}
          {feelDone ? <li>Reflected rotor inertia scales as N², making high ratios feel stiff and non-backdrivable.</li> : null}
          {heatDone ? <li>Static holding copper heat scales as 1/N², while moving efficiency depends on where the ratio lands on the 2D map.</li> : null}
          {labDone ? <li>Every actuator balances QDD agility (low N) against cool static holding (higher N).</li> : null}
        </ol>
      </Ch3Disclosure>

      <Ch3Disclosure title="Key terms" badge={`${TERMS.length}`}>
        <LessonTerms terms={TERMS} />
      </Ch3Disclosure>
    </LessonLabPanel>
  );

  return (
    <LessonLab className="back-emf-lab motor-constants-lab ch3-lab">
      {inspectPanel}
      <LessonLabStage className={checkOpen ? 'is-tall' : ''}>
        {labDone ? (
          <LessonLabViewport
            label={`Knowledge check · ${KNOWLEDGE_CHECK.length} questions`}
            className={`is-scroll${checkOpen ? '' : ' is-parked'}`}
          >
            <div ref={checkRef} tabIndex={-1} className="back-emf-check">
              <KnowledgeCheck questions={KNOWLEDGE_CHECK} onPassedChange={setKnowledgePassed} />
            </div>
          </LessonLabViewport>
        ) : null}
        {checkOpen ? null : (
          <LessonLabCanvas>
            {canvasBody}
            <LessonDock
              tabs={views}
              tab={shownView}
              onTab={setCanvasView}
            >
              {powerDone && panel !== 'mesh' ? (
                <LessonDockGroup label="Ratio">
                  <LessonSegmented
                    label="Gear ratio"
                    value={String(ratio)}
                    onChange={(id) => tryRatio(Number(id))}
                    options={GEAR_RATIOS.map((r) => ({ id: String(r), label: `${r}:1` }))}
                  />
                </LessonDockGroup>
              ) : null}
              {shownView === 'gear3d' ? (
                <>
                  <LessonDockGroup label="View">
                    <LessonSegmented
                      label="Where to look from"
                      value={camera.preset}
                      onChange={(preset) => setCamera((current) => ({ preset: preset as GearboxCameraPreset, nonce: current.nonce + 1 }))}
                      options={[{ id: 'angle', label: 'Angle' }, { id: 'side', label: 'Side' }, { id: 'end', label: 'End' }]}
                    />
                  </LessonDockGroup>
                  <span ref={setGearDockSlot} className="gb3d-dock-slot" />
                </>
              ) : null}
            </LessonDock>
          </LessonLabCanvas>
        )}
      </LessonLabStage>
      {checkOpen ? (
        <LessonLabPanel
          goal={goalCard}
          side="do"
          kicker="Experiment · Check"
          title="Knowledge check"
          label="Knowledge check"
          footer={(
            <LessonNextStep
              tone={knowledgePassed ? 'good' : undefined}
              hint={knowledgePassed
                ? 'Ready for the Capstone! Size a complete motor, gearbox, and winding for a robot arm shoulder.'
                : `Answer all ${KNOWLEDGE_CHECK.length} questions to complete Lesson 21.`}
            >
              {knowledgePassed && onNextLesson ? (
                <button type="button" className="learning-primary-button" onClick={onNextLesson}>
                  Next lesson: {nextLessonLabel ?? 'Capstone: A Motor for a Robot Arm'}
                </button>
              ) : null}
              <div className="lesson-lab-next-row">
                <LessonLink variant="back" onClick={() => openPanel('choose')}>← Review experiment</LessonLink>
                <LessonLink onClick={onBackToCatalog}>All lessons</LessonLink>
              </div>
            </LessonNextStep>
          )}
        >
          <p className="lesson-lab-note">Answer the questions in the center stage to complete Lesson 21.</p>
        </LessonLabPanel>
      ) : (
        <LessonLabPanel
          goal={goalCard}
          side="do"
          kicker={`Experiment · ${panelItem.label}`}
          title="Actuator lab"
          label="Current exercise"
          scrollTopKey={panel}
          footer={(
            <LessonNextStep hint={footerHint} tone={hintTone}>
              <button type="button" className="learning-primary-button" disabled={!panelComplete[panel] || nextPanel === null}
                onClick={() => { if (nextPanel) openPanel(nextPanel); }}>
                {primaryLabel}
              </button>
              <div className="lesson-lab-next-row">
                {panel === 'design' ? (
                  <LessonLink onClick={onBackToCatalog}>← All lessons</LessonLink>
                ) : (
                  <>
                    <LessonLink variant="back" onClick={() => openPanel(PANELS[panelIndex - 1].id)}>
                      ← {PANELS[panelIndex - 1].label}
                    </LessonLink>
                    <LessonLink onClick={onBackToCatalog}>All lessons</LessonLink>
                  </>
                )}
              </div>
            </LessonNextStep>
          )}
        >
          {exerciseControls}
          {solveError ? (
            <button type="button" className="learning-primary-button" onClick={() => setSolveError(null)}>
              Try loading again
            </button>
          ) : null}
        </LessonLabPanel>
      )}
    </LessonLab>
  );
};
