import React from 'react';
import { KnowledgeCheck } from './KnowledgeCheck';
import { useLessonSolveAbort } from './useLessonSolveAbort';
import {
  LessonAccordion,
  LessonChoices,
  LessonDock,
  LessonGoal,
  LessonLab,
  LessonLabCanvas,
  LessonLabPanel,
  LessonLabStage,
  LessonLabViewport,
  LessonLink,
  LessonNextStep,
  LessonTerms,
  LessonQuestion,
} from './lab/LessonLab';
import type { LessonAccordionItem, LessonTerm } from './lab/LessonLab';
import { PENDING, Readout, fmtAmps, fmtRpm, fmtTorque } from './motorConstantsParts';
import {
  Ch3Disclosure,
  Ch3FormulaCard,
  Ch3KpiGrid,
  Ch3RecapBridge,
  Ch3Verdict,
} from './motorConstantsVisuals';
import {
  EnvelopeBudgetSvg,
  EnvelopeCompareBoard,
  InteractiveTorqueSpeedChart,
} from './chapterSixVisuals';
import type { EnvelopeChartSeries } from './chapterSixVisuals';
import type { KnowledgeCheckQuestion } from './magneticCircuit';
import { useLearningProgress } from './useLearningProgress';
import { readLessonSession, useLessonResume, writeLessonSessionValue } from './lessonSession';
import { useLessonSolveClient } from './lessonSolveClient';
import type { MotorConstantsGeometryData, SpeedGearLessonData } from './lessonSolveTypes';
import {
  BUS_24,
  BUS_48,
  CORRECT_CORNER_PREDICTION,
  CORRECT_PEAK_CORNER_PREDICTION,
  CORRECT_POWER_PEAK_PREDICTION,
  CORRECT_VOLTS_PREDICTION,
  canSolve,
  completedTorqueSpeedLabProgress,
  createTorqueSpeedLabProgress,
  hasSolved,
  peakComplete,
  powerComplete,
  readStoredTorqueSpeedAfter,
  readStoredTorqueSpeedProgress,
  speedComplete,
  torqueSpeedLabComplete,
  torqueSpeedLabReducer,
  voltsComplete,
} from './torqueSpeedLab';
import type {
  CornerPrediction,
  PeakCornerPrediction,
  PowerPeakPrediction,
  TorqueSpeedAfterSolve,
  TorqueSpeedSolveKey,
  VoltsPrediction,
} from './torqueSpeedLab';
import type {
  LearningLessonHeaderProgress,
  LearningLessonProgressStep,
  LearningLessonStage,
} from './lessonStage';
import { MotorCanvas, NO_CANVAS_OVERLAYS } from '../../public/MotorCanvas';
import { PublicMotor3D } from '../../public/PublicMotor3D';
import './learning.css';
import './lesson-three-bemf.css';
import './motor-constants.css';
import './chapter-three-revamp.css';

interface LearningLessonTwentySpeedGearProps {
  onBackToCatalog: () => void;
  onBackHome: () => void;
  onNextLesson?: () => void;
  nextLessonLabel?: string;
  stage?: LearningLessonStage;
  onStageChange?: (stage: LearningLessonStage) => void;
  onHeaderProgressChange?: (progress: LearningLessonHeaderProgress | null) => void;
}

type Panel = LearningLessonStage | TorqueSpeedAfterSolve;
type CanvasView = 'curve' | 'motor' | '3d' | 'compare';

const LESSON_ID = 'speed-gear';
const FULL_BUS_V = 48;
const HALF_BUS_V = 24;

const PANELS: ReadonlyArray<{ id: Panel; label: string; title: string; summary: string }> = [
  { id: 'design', label: 'Speed', title: 'Read the torque–speed curve', summary: 'Put our bare 12s/14p motor on a 48 V inverter and trace how thermal current and bus voltage carve its continuous curve.' },
  { id: 'mesh', label: 'Power', title: 'Read the mechanical power curve', summary: 'Torque times speed is mechanical power. Find where shaft power peaks along the envelope.' },
  { id: 'solve', label: 'Peak', title: 'Continuous vs. Peak (3×) burst', summary: 'Push 3× continuous current briefly on the same 48 V bus and see how saturation and voltage drop reshape the burst curve.' },
  { id: 'volts', label: 'Volts', title: 'Halve the DC bus voltage', summary: 'Drop the supply from 48 V to 24 V on the exact same motor and watch speed and power scale while stall torque stays put.' },
  { id: 'check', label: 'Check', title: 'Check your understanding', summary: 'All four torque–speed envelope exercises are complete.' },
];

const CORNER_OPTIONS: ReadonlyArray<{ id: CornerPrediction; label: string }> = [
  { id: 'flat', label: 'Stay flat at every speed' },
  { id: 'falls', label: 'Fall steadily right from 0 rpm' },
  { id: 'corner', label: 'Hold flat up to a base speed, then fall' },
];
const POWER_OPTIONS: ReadonlyArray<{ id: PowerPeakPrediction; label: string }> = [
  { id: 'stall', label: 'At standstill (0 rpm), where torque is highest' },
  { id: 'past-base', label: 'At base speed or just past the corner' },
  { id: 'top-speed', label: 'At maximum speed, where rpm is highest' },
];
const PEAK_CORNER_OPTIONS: ReadonlyArray<{ id: PeakCornerPrediction; label: string }> = [
  { id: 'higher', label: 'At a higher base speed than continuous' },
  { id: 'same', label: 'At the exact same base speed' },
  { id: 'lower', label: 'At a lower base speed than continuous' },
];
const VOLTS_OPTIONS: ReadonlyArray<{ id: VoltsPrediction; label: string }> = [
  { id: 'same', label: 'Stay the same' },
  { id: 'half', label: 'Cut roughly in half' },
  { id: 'quarter', label: 'Drop to a quarter' },
];

const BASE_TERMS: readonly LessonTerm[] = [
  { term: 'Torque–speed envelope', definition: 'The maximum torque a motor can produce at each speed under fixed current and DC bus voltage limits (coilEM Performance tab).' },
  { term: 'MTPA region', definition: 'Maximum Torque Per Amp: the flat constant-torque shelf from 0 rpm to base speed where current is heat-limited and voltage still has headroom.' },
  { term: 'Base speed (corner)', definition: 'The highest speed that holds full rated torque before back-EMF plus inductive and resistive drops hit the inverter’s SVPWM phase ceiling (V_dc / √3).' },
  { term: 'Field weakening (γ > 0°)', definition: 'Advancing the stator current angle past the q-axis to buck rotor magnet flux, keeping terminal voltage within the DC bus so the motor can spin faster at lower torque.' },
];
const POWER_TERM: LessonTerm = {
  term: 'Peak mechanical power',
  definition: 'P = τ · ω. Rises linearly across the MTPA shelf, peaks just past base speed where torque begins to trade off against speed, then falls back to 0 W at no-load / max speed.',
};
const PEAK_TERM: LessonTerm = {
  term: 'Continuous vs. Peak envelope',
  definition: 'Continuous is thermally bounded (all-day current); Peak pushes short-burst current (e.g. 3×), making higher stall torque (bent by saturation) but cornering at a lower base speed because extra I·R and ω·L·I eat voltage headroom.',
};

const KNOWLEDGE_CHECK: KnowledgeCheckQuestion[] = [
  {
    id: 'corner',
    prompt: 'On a motor’s torque–speed curve, what sets the flat torque shelf and what sets the base-speed corner?',
    options: [
      'DC bus voltage sets the flat shelf; thermal current sets the corner.',
      'Thermal (or controller) current sets the flat shelf; DC bus voltage sets the corner.',
      'Both the shelf and the corner are set by magnet strength alone.',
    ],
    correctIndex: 1,
    explanation: 'Below base speed the inverter has spare voltage, so the current limit sets a flat MTPA torque ceiling. At base speed, back-EMF + ω·L·I + I·R reach V_dc / √3 and torque must fall via field weakening.',
  },
  {
    id: 'power-peak',
    prompt: 'Where does mechanical shaft power (P = τ · ω) peak on a torque–speed curve?',
    options: [
      'At stall (0 rpm), where torque is largest.',
      'At base speed or just past it, before field weakening drops torque rapidly.',
      'At maximum speed, where rpm is highest.',
    ],
    correctIndex: 1,
    explanation: 'At 0 rpm power is zero (ω = 0) and at max speed power is zero (τ = 0). Power rises linearly through MTPA and peaks right around or slightly past the base-speed corner.',
  },
  {
    id: 'peak-vs-cont',
    prompt: 'On coilEM’s Performance map at the same 48 V bus, why does the Peak (3× current) curve corner at a LOWER base speed than Continuous?',
    options: [
      'Higher current causes larger inductive (ω·L·I) and resistive (I·R) voltage drops, reaching the inverter’s voltage ceiling earlier.',
      'High current makes the rotor magnets spin faster than the stator field.',
      'Inverters automatically cap peak speed to half of continuous speed.',
    ],
    correctIndex: 0,
    explanation: 'The SVPWM voltage ceiling (V_dc / √3) is shared between back-EMF, I·R, and ω·L·I. Tripling current increases resistive and inductive drops so the voltage ceiling is hit at a lower speed (737 rpm vs. 1,064 rpm).',
  },
  {
    id: 'halve-bus',
    prompt: 'You switch a motor from a 48 V battery to a 24 V battery with the same current limit. What happens to stall torque, base speed, and peak power?',
    options: [
      'Stall torque halves, base speed halves, peak power drops to a quarter.',
      'Stall torque stays the same; base speed and peak power cut roughly in half.',
      'Base speed stays the same; only maximum field-weakening speed drops.',
    ],
    correctIndex: 1,
    explanation: 'At 0 rpm back-EMF is zero, so the same current makes the same stall torque. Halving the bus voltage halves the voltage ceiling, cutting base speed, top speed, and peak power roughly in half.',
  },
];

const fmtW = (value: number) => `${Math.round(value).toLocaleString()} W`;
const peakPowerRpmOf = (curve: SpeedGearLessonData['continuous']): number => {
  let best = 0;
  let at = 0;
  curve.power_W.forEach((p: number, idx: number) => {
    if (p > best) { best = p; at = curve.speed_rpm[idx] ?? 0; }
  });
  return at;
};

export const LearningLessonTwentySpeedGear: React.FC<LearningLessonTwentySpeedGearProps> = ({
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
  const [progress, dispatch] = React.useReducer(torqueSpeedLabReducer, undefined, () => (
    isLessonComplete(LESSON_ID)
      ? completedTorqueSpeedLabProgress()
      : readStoredTorqueSpeedProgress(readLessonSession(LESSON_ID).labProgress) ?? createTorqueSpeedLabProgress()
  ));
  React.useEffect(() => { writeLessonSessionValue(LESSON_ID, 'labProgress', progress); }, [progress]);
  const storedStageRef = React.useRef(readLessonSession(LESSON_ID).stage);
  const storedAfterRef = React.useRef<TorqueSpeedAfterSolve | null>(
    readStoredTorqueSpeedAfter(readLessonSession(LESSON_ID).afterSolve),
  );

  const [internalStage, setInternalStage] = React.useState<LearningLessonStage>('design');
  const [afterSolve, setAfterSolve] = React.useState<TorqueSpeedAfterSolve | null>(null);
  React.useEffect(() => { writeLessonSessionValue(LESSON_ID, 'afterSolve', afterSolve); }, [afterSolve]);

  const [geometry, setGeometry] = React.useState<MotorConstantsGeometryData | null>(null);
  const [solves, setSolves] = React.useState<Partial<Record<TorqueSpeedSolveKey, SpeedGearLessonData>>>({});
  const [asked, setAsked] = React.useState<TorqueSpeedSolveKey | null>(null);
  const [solving, setSolving] = React.useState(false);
  const [solveError, setSolveError] = React.useState<string | null>(null);
  const [canvasView, setCanvasView] = React.useState<CanvasView>(() => (
    hasSolved(progress, BUS_48) ? 'curve' : 'motor'
  ));
  const [zoomSlot, setZoomSlot] = React.useState<HTMLSpanElement | null>(null);
  const [threeDockSlot, setThreeDockSlot] = React.useState<HTMLSpanElement | null>(null);
  const [threeResetSignal, setThreeResetSignal] = React.useState(0);
  const [knowledgePassed, setKnowledgePassed] = React.useState(() => isLessonComplete(LESSON_ID));
  const checkRef = React.useRef<HTMLDivElement | null>(null);
  const mountedRef = React.useRef(true);
  const inFlightRef = React.useRef(false);
  const solveAbort = useLessonSolveAbort();
  React.useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const speedDone = speedComplete(progress);
  const powerDone = powerComplete(progress);
  const peakDone = peakComplete(progress);
  const voltsDone = voltsComplete(progress);
  const labDone = torqueSpeedLabComplete(progress);

  const requestedStage = stage ?? internalStage;
  const lessonStage: LearningLessonStage = !speedDone
    ? 'design'
    : !powerDone && requestedStage === 'solve'
      ? 'mesh'
      : requestedStage;
  const panel: Panel = lessonStage !== 'solve' || afterSolve === null || !peakDone
    ? lessonStage
    : afterSolve === 'check' && labDone
      ? 'check'
      : 'volts';
  const panelIndex = PANELS.findIndex((item) => item.id === panel);
  const panelItem = PANELS[panelIndex];
  const checkOpen = panel === 'check';

  const full = hasSolved(progress, BUS_48) ? solves[BUS_48] ?? null : null;
  const half = hasSolved(progress, BUS_24) ? solves[BUS_24] ?? null : null;
  const needsHalfNow = panel === 'volts' || canvasView === 'compare' || asked === BUS_24;
  const needed = (key: TorqueSpeedSolveKey) => (
    !solves[key]
    && (key === BUS_48 || needsHalfNow)
    && (hasSolved(progress, key) || (asked === key && canSolve(progress, key)))
  );
  const wanted: TorqueSpeedSolveKey | null = needed(BUS_48) ? BUS_48 : needed(BUS_24) ? BUS_24 : null;

  React.useEffect(() => {
    if (wanted === null || solving || solveError !== null || inFlightRef.current) return;
    inFlightRef.current = true;
    setSolving(true);
    const busV = wanted === BUS_48 ? FULL_BUS_V : HALF_BUS_V;
    const signal = solveAbort.start();
    solveClient.fetchSpeedGearSolve(busV, signal).then((result) => {
      if (mountedRef.current) setSolves((current) => ({ ...current, [wanted]: result }));
    }).catch((error: unknown) => {
      if (signal.aborted) return; // The learner left the lesson: not a failure.
      if (mountedRef.current) setSolveError(error instanceof Error ? error.message : 'The solve did not finish.');
    }).finally(() => {
      inFlightRef.current = false;
      if (mountedRef.current) setSolving(false);
    });
  }, [solveAbort, solveClient, solveError, solving, wanted]);

  React.useEffect(() => {
    if (asked && solves[asked] && canSolve(progress, asked)) dispatch({ type: 'solved', key: asked });
  }, [asked, progress, solves]);

  const ask = (key: TorqueSpeedSolveKey) => {
    setSolveError(null);
    setAsked(key);
  };
  const waiting = asked !== null && canSolve(progress, asked) && !hasSolved(progress, asked);
  const busy = solving || waiting;

  React.useEffect(() => {
    if (geometry) return undefined;
    let cancelled = false;
    solveClient.fetchSpeedGearGeometry().then((result) => {
      if (!cancelled && mountedRef.current) setGeometry(result);
    }).catch(() => { /* Canvas falls back cleanly. */ });
    return () => { cancelled = true; };
  }, [geometry, solveClient]);

  const openPanel = React.useCallback((nextPanel: Panel) => {
    const after: TorqueSpeedAfterSolve | null = nextPanel === 'volts' || nextPanel === 'check' ? nextPanel : null;
    const nextStage: LearningLessonStage = after ? 'solve' : nextPanel as LearningLessonStage;
    setInternalStage(nextStage);
    onStageChange?.(nextStage);
    setAfterSolve(after);
    if (nextPanel !== 'check') setCanvasView('curve');
  }, [onStageChange]);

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

  const panelComplete: Record<Panel, boolean> = {
    design: speedDone,
    mesh: powerDone,
    solve: peakDone,
    volts: voltsDone,
    check: labDone && knowledgePassed,
  };
  const progressSteps = React.useMemo<LearningLessonProgressStep[]>(() => {
    const complete = [speedDone, powerDone, peakDone, voltsDone, labDone && knowledgePassed];
    const available = [true, speedDone, powerDone, peakDone, labDone];
    return PANELS.map((item, index) => ({
      id: item.id,
      label: item.label,
      complete: complete[index],
      available: available[index],
    }));
  }, [knowledgePassed, labDone, peakDone, powerDone, speedDone, voltsDone]);

  const headerProgress = React.useMemo<LearningLessonHeaderProgress>(() => ({
    eyebrow: 'Chapter 6 · Lesson 19',
    lessonNumber: 19,
    lessonCount: 22,
    title: 'Torque–Speed & Power Envelope',
    currentStepId: panel,
    steps: progressSteps,
    onStepSelect: (stepId) => {
      if (progressSteps.find((item) => item.id === stepId)?.available) openPanel(stepId as Panel);
    },
  }), [openPanel, panel, progressSteps]);
  React.useEffect(() => { onHeaderProgressChange?.(headerProgress); }, [headerProgress, onHeaderProgressChange]);

  const terms: LessonTerm[] = [
    ...BASE_TERMS,
    ...(powerDone ? [POWER_TERM] : []),
    ...(peakDone ? [PEAK_TERM] : []),
  ];

  const fullContPeakRpm = full ? peakPowerRpmOf(full.continuous) : 0;
  const fullPeakPeakRpm = full ? peakPowerRpmOf(full.peak) : 0;
  const halfContPeakRpm = half ? peakPowerRpmOf(half.continuous) : 0;

  const solvingNote = wanted === BUS_24 || asked === BUS_24
    ? 'Solving the 24 V envelope…'
    : 'Solving the 48 V torque–speed envelope…';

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

  const speedRecap = (
    <Ch3Disclosure title="Recap from earlier lessons" badge="L9–L17" defaultOpen={false}>
      <Ch3RecapBridge
        kicker="Chapter 6 · Reading coilEM’s Performance map"
        items={[
          {
            badge: 'L9 · L10',
            title: 'Spinning builds back-EMF',
            tone: 'cyan',
            body: <>Every rpm raises the motor’s own voltage opposing the inverter (V_emf ∝ rpm).</>,
          },
          {
            badge: 'L14 · L15',
            title: 'Heat sets continuous current',
            tone: 'amber',
            body: <>Lesson 17’s 12s/14p inrunner holds ~8.7 N·m continuously with a fan, measured at 0 rpm.</>,
          },
          {
            badge: 'L19 · New',
            title: 'Full Torque–Speed Envelope',
            tone: 'emerald',
            highlight: true,
            body: <>Put this bare motor on a 48 V inverter and read MTPA, base speed, and field weakening across all rpm.</>,
          },
        ]}
      />
    </Ch3Disclosure>
  );

  const designSections: readonly LessonAccordionItem[] = [
    {
      id: 'predict',
      label: 'Predict torque at speed (48 V)',
      status: progress.cornerPrediction !== null ? 'done' : 'active',
      summary: optionLabel(CORNER_OPTIONS, progress.cornerPrediction),
      content: (
        <>
          <LessonQuestion>Put the motor on a 48 V inverter at its continuous current limit and let it accelerate. Its available torque will…</LessonQuestion>
          <LessonChoices
            label="Torque at speed prediction"
            options={CORNER_OPTIONS}
            value={progress.cornerPrediction}
            correctId={speedDone ? CORRECT_CORNER_PREDICTION : undefined}
            onChange={(prediction) => dispatch({ type: 'predict-corner', prediction })}
          />
        </>
      ),
    },
    {
      id: 'run',
      label: 'Solve 48 V continuous curve',
      status: speedDone ? 'done' : progress.cornerPrediction !== null ? 'active' : 'locked',
      summary: full ? `${fmtTorque(full.continuous.stall_torque_Nm)} → ${fmtRpm(full.continuous.base_speed_rpm)}` : undefined,
      content: !speedDone ? (
        <>
          <p className="lesson-lab-note">Solve the 35-point flux-linkage map and trace the continuous torque–speed curve at 48 V DC.</p>
          <button
            type="button"
            className="learning-primary-button"
            disabled={busy || (asked === BUS_48 && !solveError)}
            onClick={() => { ask(BUS_48); setCanvasView('curve'); }}
          >
            {busy ? 'Solving…' : 'Solve at 48 V'}
          </button>
        </>
      ) : (
        <p className="lesson-lab-note">
          48 V solved: flat <strong>{full ? fmtTorque(full.continuous.stall_torque_Nm) : '…'}</strong> to base speed <strong>{full ? fmtRpm(full.continuous.base_speed_rpm) : '…'}</strong>, zero at {full ? fmtRpm(full.continuous.max_speed_rpm) : '…'}.
        </p>
      ),
    },
    {
      id: 'result',
      label: 'What you found',
      status: speedDone ? 'done' : 'locked',
      summary: full ? `Flat to ${fmtRpm(full.continuous.base_speed_rpm)}, then FW` : undefined,
      content: full ? (
        <>
          <Ch3Verdict
            tone={progress.cornerPrediction === CORRECT_CORNER_PREDICTION ? 'good' : 'bad'}
            title={`Flat ${fmtTorque(full.continuous.stall_torque_Nm)} to ${fmtRpm(full.continuous.base_speed_rpm)}, then falls`}
            tag="MTPA → FW"
          >
            <ul className="ch3-verdict-list">
              <li><strong>MTPA (0 → {fmtRpm(full.continuous.base_speed_rpm)}):</strong> heat limits current ({fmtAmps(full.continuous.phase_current_rms_A)}); voltage has headroom so torque stays flat.</li>
              <li><strong>Base corner:</strong> back-EMF + ω·L·I + I·R reach the SVPWM ceiling ({(FULL_BUS_V / Math.sqrt(3)).toFixed(1)} V phase peak = 48 V ÷ √3).</li>
              <li><strong>Field weakening:</strong> advancing angle γ &gt; 0° bucks rotor flux to stay inside 27.7 V, reaching 0 N·m at {fmtRpm(full.continuous.max_speed_rpm)}.</li>
            </ul>
          </Ch3Verdict>
          <Ch3FormulaCard
            kicker="Hover chart to scrub speed"
            equation="MTPA (γ = 0°) → Base corner → Field weakening (γ > 0°)"
            note="Scrub past base speed to watch γ advance on the live readout bar."
            tone="cyan"
          />
        </>
      ) : null,
    },
  ];

  const meshSections: readonly LessonAccordionItem[] = [
    {
      id: 'predict',
      label: 'Predict peak mechanical power',
      status: progress.powerPeakPrediction !== null ? 'done' : 'active',
      summary: optionLabel(POWER_OPTIONS, progress.powerPeakPrediction),
      content: (
        <>
          <p className="lesson-lab-note">At 0 rpm speed is zero; at top speed ({full ? fmtRpm(full.continuous.max_speed_rpm) : '…'}) torque is zero.</p>
          <LessonQuestion>Where along the continuous curve does mechanical shaft power (P = τ · ω) peak?</LessonQuestion>
          <LessonChoices
            label="Peak power location prediction"
            options={POWER_OPTIONS}
            value={progress.powerPeakPrediction}
            correctId={powerDone ? CORRECT_POWER_PEAK_PREDICTION : undefined}
            onChange={(prediction) => { dispatch({ type: 'predict-power', prediction }); setCanvasView('curve'); }}
          />
        </>
      ),
    },
    {
      id: 'result',
      label: 'What you found',
      status: powerDone ? 'done' : 'locked',
      summary: full ? `${fmtW(full.continuous.peak_power_W)} near ${fmtRpm(fullContPeakRpm)}` : undefined,
      content: full ? (
        <>
          <Ch3Verdict
            tone={progress.powerPeakPrediction === CORRECT_POWER_PEAK_PREDICTION ? 'good' : 'bad'}
            title={`Power peaks at ${fmtW(full.continuous.peak_power_W)} near ${fmtRpm(fullContPeakRpm)}`}
            tag="Past base speed"
          >
            <ul className="ch3-verdict-list">
              <li><strong>MTPA ramp:</strong> constant {fmtTorque(full.continuous.stall_torque_Nm)} × rising rpm climbs linearly to {fmtW(full.continuous.stall_torque_Nm * full.continuous.base_speed_rpm * 2 * Math.PI / 60)}.</li>
              <li><strong>Power dome:</strong> just past base speed, rpm rises slightly faster than FW torque falls → peaks at <strong>{fmtW(full.continuous.peak_power_W)}</strong>.</li>
              <li><strong>High-speed roll-off:</strong> deep in FW, torque collapses back to 0 W at {fmtRpm(full.continuous.max_speed_rpm)}.</li>
            </ul>
          </Ch3Verdict>
          <Ch3FormulaCard
            kicker="Reading both views together"
            equation="P (W) = τ (N·m) × rpm × (2π / 60)"
            note="Toggle Torque (N·m) ↔ Power (W) above the chart to match ramp, corner, and dome."
            tone="emerald"
          />
        </>
      ) : null,
    },
  ];

  const solveSections: readonly LessonAccordionItem[] = [
    {
      id: 'predict',
      label: 'Predict 3× Peak base speed',
      status: progress.peakCornerPrediction !== null ? 'done' : 'active',
      summary: optionLabel(PEAK_CORNER_OPTIONS, progress.peakCornerPrediction),
      content: (
        <>
          <p className="lesson-lab-note">For short bursts, push <strong>{full ? fmtAmps(full.peak.phase_current_rms_A) : '3× current'}</strong> on the same 48 V bus.</p>
          <LessonQuestion>Compared to Continuous base speed ({full ? fmtRpm(full.continuous.base_speed_rpm) : '…'}), the Peak (3×) curve corners…</LessonQuestion>
          <LessonChoices
            label="Peak base speed prediction"
            options={PEAK_CORNER_OPTIONS}
            value={progress.peakCornerPrediction}
            correctId={peakDone ? CORRECT_PEAK_CORNER_PREDICTION : undefined}
            onChange={(prediction) => { dispatch({ type: 'predict-peak', prediction }); setCanvasView('curve'); }}
          />
        </>
      ),
    },
    {
      id: 'result',
      label: 'What you found',
      status: peakDone ? 'done' : 'locked',
      summary: full ? `Earlier: ${fmtRpm(full.peak.base_speed_rpm)} vs ${fmtRpm(full.continuous.base_speed_rpm)}` : undefined,
      content: full ? (
        <>
          <Ch3Verdict
            tone={progress.peakCornerPrediction === CORRECT_PEAK_CORNER_PREDICTION ? 'good' : 'bad'}
            title={`Peak corners earlier: ${fmtRpm(full.peak.base_speed_rpm)} vs. ${fmtRpm(full.continuous.base_speed_rpm)}`}
            tag="ω·L·I + I·R drop"
          >
            <ul className="ch3-verdict-list">
              <li><strong>Saturation bends stall (L14):</strong> 3× current yields {fmtTorque(full.peak.stall_torque_Nm)} ({(full.peak.stall_torque_Nm / full.continuous.stall_torque_Nm).toFixed(2)}×, not 3.0×).</li>
              <li><strong>Corner shifts left:</strong> 3× current adds resistive (I·R) and inductive (ω·L·I) drops, consuming the 27.7 V ceiling sooner.</li>
              <li><strong>Higher burst power:</strong> Peak still hits <strong>{fmtW(full.peak.peak_power_W)}</strong> near {fmtRpm(fullPeakPeakRpm)} in field weakening.</li>
            </ul>
          </Ch3Verdict>
          <Ch3FormulaCard
            kicker="Why coilEM shows two envelopes"
            equation="Peak = short-burst inverter limit · Continuous = thermal limit"
            note="Steady duty points sit inside amber; short acceleration bursts reach into cyan."
            tone="amber"
          />
        </>
      ) : null,
    },
  ];

  const voltsSections: readonly LessonAccordionItem[] = [
    {
      id: 'predict',
      label: 'Predict halving DC bus (48 V → 24 V)',
      status: progress.voltsPrediction !== null ? 'done' : 'active',
      summary: optionLabel(VOLTS_OPTIONS, progress.voltsPrediction),
      content: (
        <>
          <p className="lesson-lab-note">Same motor, turns, and {full ? fmtAmps(full.continuous.phase_current_rms_A) : '19.6 A'} limit: drop bus 48 V → 24 V (ceiling 27.7 → 13.9 V).</p>
          <LessonQuestion>Halve DC bus voltage from 48 V to 24 V. Base speed and peak mechanical power will…</LessonQuestion>
          <LessonChoices
            label="Half voltage prediction"
            options={VOLTS_OPTIONS}
            value={progress.voltsPrediction}
            correctId={voltsDone ? CORRECT_VOLTS_PREDICTION : undefined}
            onChange={(prediction) => dispatch({ type: 'predict-volts', prediction })}
          />
        </>
      ),
    },
    {
      id: 'run',
      label: 'Solve 24 V envelope',
      status: voltsDone ? 'done' : progress.voltsPrediction !== null ? 'active' : 'locked',
      summary: half ? `Base ${fmtRpm(half.continuous.base_speed_rpm)} · ${fmtW(half.continuous.peak_power_W)}` : undefined,
      content: !voltsDone ? (
        <>
          <p className="lesson-lab-note">Solve the 24 V envelope and overlay it directly on the 48 V curves.</p>
          <button
            type="button"
            className="learning-primary-button"
            disabled={busy || (asked === BUS_24 && !solveError)}
            onClick={() => { ask(BUS_24); setCanvasView('curve'); }}
          >
            {busy ? 'Solving…' : 'Solve at 24 V'}
          </button>
        </>
      ) : (
        <p className="lesson-lab-note">
          24 V solved: base speed drops <strong>{full ? fmtRpm(full.continuous.base_speed_rpm) : '…'} → {half ? fmtRpm(half.continuous.base_speed_rpm) : '…'}</strong>, peak power <strong>{full ? fmtW(full.continuous.peak_power_W) : '…'} → {half ? fmtW(half.continuous.peak_power_W) : '…'}</strong>.
        </p>
      ),
    },
    {
      id: 'result',
      label: 'What you found',
      status: voltsDone ? 'done' : 'locked',
      summary: half ? `Stall same (${fmtTorque(half.continuous.stall_torque_Nm)}), speed & W halve` : undefined,
      content: full && half ? (
        <>
          <Ch3Verdict
            tone={progress.voltsPrediction === CORRECT_VOLTS_PREDICTION ? 'good' : 'bad'}
            title={`Stall stays ${fmtTorque(half.continuous.stall_torque_Nm)}; base speed & power halve`}
            tag="V_dc scales rpm"
          >
            <ul className="ch3-verdict-list">
              <li><strong>Stall unchanged:</strong> {fmtTorque(half.continuous.stall_torque_Nm)} vs. {fmtTorque(full.continuous.stall_torque_Nm)}. At 0 rpm back-EMF is zero, so current alone sets torque.</li>
              <li><strong>Base speed &amp; power halve:</strong> {fmtRpm(full.continuous.base_speed_rpm)} → {fmtRpm(half.continuous.base_speed_rpm)} and {fmtW(full.continuous.peak_power_W)} → {fmtW(half.continuous.peak_power_W)} (at {fmtRpm(halfContPeakRpm)}).</li>
              <li><strong>Rewinding link (L11):</strong> halving turns shifts speed like doubling volts, at 2× amps (same copper heat).</li>
            </ul>
          </Ch3Verdict>
          <Ch3FormulaCard
            kicker="coilEM Performance map rule"
            equation="Current → torque height  ·  Bus V ÷ turns → speed width"
            note="Open the Compare tab to inspect 48 V Cont., 48 V Peak, and 24 V Cont. side by side."
            tone="cyan"
          />
        </>
      ) : null,
    },
  ];

  const activeSections = panel === 'design' ? designSections
    : panel === 'mesh' ? meshSections
      : panel === 'solve' ? solveSections
        : voltsSections;
  const activeRecommendedId = panel === 'design'
    ? (progress.cornerPrediction === null ? 'predict' : !speedDone ? 'run' : 'result')
    : panel === 'mesh'
      ? (progress.powerPeakPrediction === null ? 'predict' : 'result')
      : panel === 'solve'
        ? (progress.peakCornerPrediction === null ? 'predict' : 'result')
        : (progress.voltsPrediction === null ? 'predict' : !voltsDone ? 'run' : 'result');

  const exerciseControls = (
    <>
      {panel === 'design' ? speedRecap : null}
      <LessonAccordion
        label={`${panelItem.label} steps`}
        resetKey={panel}
        recommendedId={activeRecommendedId}
        items={activeSections}
      />
    </>
  );

  const nextPanel = PANELS[panelIndex + 1]?.id ?? null;
  const primaryLabel = panel === 'volts' ? 'Next: Check →' : `Next: ${PANELS[panelIndex + 1]?.label ?? ''} →`;

  const chartSeries: EnvelopeChartSeries[] = (() => {
    if (!full) return [];
    if (panel === 'volts' && half) {
      return [
        { id: '48-cont', label: '48 V Continuous', curve: full.continuous, tone: 'amber' },
        { id: '24-cont', label: '24 V Continuous', curve: half.continuous, tone: 'cyan' },
        { id: '48-peak', label: '48 V Peak (3× A)', curve: full.peak, tone: 'emerald', dashed: true },
      ];
    }
    if (peakDone) {
      return [
        { id: '48-cont', label: 'Continuous (all-day)', curve: full.continuous, tone: 'amber' },
        { id: '48-peak', label: 'Peak (burst, 3× A)', curve: full.peak, tone: 'cyan' },
      ];
    }
    return [
      { id: '48-cont', label: 'Continuous (all-day)', curve: full.continuous, tone: 'amber' },
    ];
  })();

  const chartTitle = panel === 'volts' && half
        ? '48 V vs. 24 V Envelopes · Voltage Scales Speed & Power'
    : peakDone
      ? '48 V Continuous & Peak (3×) Envelopes'
      : panel === 'mesh'
        ? '48 V Continuous Mechanical Power & Torque Curve'
        : '48 V Continuous Torque–Speed Curve';
  const chartSubtitle = panel === 'mesh'
    ? 'Mechanical power P = τ · ω rises linearly in MTPA and peaks just past the base-speed corner.'
      : 'Hover to scrub speed, toggle Torque ↔ Power, and read MTPA vs. Field Weakening, just like coilEM’s Performance tab.';
  const chartYMaxTorque = peakDone && full ? Math.ceil((full.peak.stall_torque_Nm * 1.1) / 5) * 5 : 12;
  const defaultQuantity: 'torque' | 'power' = panel === 'mesh' ? 'power' : 'torque';

  const compareRows = full ? [
    {
      id: '48-cont',
      label: '48 V Continuous (all-day)',
      tag: 'Fan thermal limit',
      tone: 'amber' as const,
      stallNm: full.continuous.stall_torque_Nm,
      baseRpm: full.continuous.base_speed_rpm,
      maxRpm: full.continuous.max_speed_rpm,
      peakPowerW: full.continuous.peak_power_W,
      currentA: full.continuous.phase_current_rms_A,
    },
    ...(peakDone ? [{
      id: '48-peak',
      label: '48 V Peak burst (3× current)',
      tag: 'Short acceleration burst',
      tone: 'cyan' as const,
      stallNm: full.peak.stall_torque_Nm,
      baseRpm: full.peak.base_speed_rpm,
      maxRpm: full.peak.max_speed_rpm,
      peakPowerW: full.peak.peak_power_W,
      currentA: full.peak.phase_current_rms_A,
    }] : []),
    ...(half ? [{
      id: '24-cont',
      label: '24 V Continuous (half bus)',
      tag: 'Same current, half volts',
      tone: 'emerald' as const,
      stallNm: half.continuous.stall_torque_Nm,
      baseRpm: half.continuous.base_speed_rpm,
      maxRpm: half.continuous.max_speed_rpm,
      peakPowerW: half.continuous.peak_power_W,
      currentA: half.continuous.phase_current_rms_A,
    }] : []),
  ] : [];

  const views: ReadonlyArray<{ id: CanvasView; label: string; disabled?: boolean }> = [
    { id: 'curve', label: 'Torque–speed map', disabled: !full },
    { id: 'motor', label: '2D motor' },
    { id: '3d', label: '3D motor' },
    { id: 'compare', label: 'Compare', disabled: !full },
  ];
  const shownView: CanvasView = views.some((view) => view.id === canvasView && !view.disabled)
    ? canvasView : (full ? 'curve' : 'motor');

  const canvasBody = shownView === 'motor' ? (
    <LessonLabViewport
      label="12 slots · 14 poles · 120 mm OD × 40 mm stack · bare motor"
      className="mc-field-viewport"
    >
      <div className="mc-field-stack">
        <div className="mc-field-view">
          {geometry ? (
            <MotorCanvas
              geometry={geometry.geometry}
              mesh={null}
              mode="geometry"
              layer="none"
              overlays={NO_CANVAS_OVERLAYS}
              windingType={geometry.config.winding.type}
              config={geometry.config}
              plainWinding
              navigationSlot={zoomSlot}
            />
          ) : <p className="mc-empty">Drawing the motor…</p>}
        </div>
      </div>
    </LessonLabViewport>
  ) : shownView === '3d' ? (
    <LessonLabViewport
      label="3D view · 12s/14p inrunner · drag to orbit"
      className="mc-field-viewport"
    >
      <div className="ch3-three-stage">
        {geometry ? (
          <PublicMotor3D
            config={geometry.config}
            geometry={geometry.geometry}
            resetSignal={threeResetSignal}
            rotorAngleDeg={0}
            explodedAmount={0}
            plainWinding={false}
            controlsInDock
            dockSlot={threeDockSlot}
          />
        ) : <p className="mc-empty">Loading 3D motor…</p>}
      </div>
    </LessonLabViewport>
  ) : shownView === 'compare' ? (
    <LessonLabViewport label="Bare-motor envelope comparison · 48 V vs. 24 V" className="is-centered">
      {compareRows.length > 0 ? (
        <EnvelopeCompareBoard rows={compareRows} />
      ) : <p className="mc-empty">Solve the 48 V curve first.</p>}
    </LessonLabViewport>
  ) : (
    <LessonLabViewport label="coilEM Torque–speed & Power–speed envelope" className="is-centered">
      {full ? (
        <InteractiveTorqueSpeedChart
          title={chartTitle}
          subtitle={chartSubtitle}
          series={chartSeries}
          xMax={4000}
          yMaxTorque={chartYMaxTorque}
          showRegions
          defaultQuantity={defaultQuantity}
        />
      ) : <p className="mc-empty">{busy ? solvingNote : 'Predict first, then click Solve at 48 V.'}</p>}
    </LessonLabViewport>
  );

  const inspectPanel = (
    <LessonLabPanel
      side="inspect"
      kicker="Inspect"
      title="Envelope metrics"
      summary="Live bare-motor stall torque, base speed, peak power, and voltage headroom."
      label="Lesson measurements and terms"
      scrollTopKey={panel}
    >
      <Ch3KpiGrid
        items={[
          {
            label: 'All-day stall',
            value: full ? fmtTorque(full.continuous.stall_torque_Nm) : PENDING,
            sub: full ? `${fmtAmps(full.continuous.phase_current_rms_A)} · fan` : 'Solve 48 V',
            tone: 'amber',
            pending: !full,
          },
          {
            label: 'Base speed (48 V)',
            value: full ? fmtRpm(full.continuous.base_speed_rpm) : PENDING,
            sub: full ? `0 N·m @ ${fmtRpm(full.continuous.max_speed_rpm)}` : 'Corner rpm',
            tone: 'cyan',
            pending: !full,
          },
          {
            label: 'Peak power',
            value: full && powerDone ? fmtW(full.continuous.peak_power_W) : PENDING,
            sub: full && peakDone ? `Burst ${fmtW(full.peak.peak_power_W)}` : 'Unlocked in Power',
            tone: 'emerald',
            pending: !(full && powerDone),
          },
          {
            label: panel === 'volts' && half ? '24 V base speed' : 'Peak burst (3×)',
            value: panel === 'volts' && half
              ? fmtRpm(half.continuous.base_speed_rpm)
              : full && peakDone ? fmtTorque(full.peak.stall_torque_Nm) : PENDING,
            sub: panel === 'volts' && half
              ? `${fmtW(half.continuous.peak_power_W)} peak`
              : full && peakDone ? `Corner ${fmtRpm(full.peak.base_speed_rpm)}` : 'Unlocked in Peak',
            tone: 'cyan',
            pending: !(panel === 'volts' && half) && !(full && peakDone),
          },
        ]}
      />

      <EnvelopeBudgetSvg
        busV={panel === 'volts' && half ? HALF_BUS_V : FULL_BUS_V}
        continuous={panel === 'volts' && half ? half.continuous : full ? full.continuous : null}
        peak={panel === 'volts' && half ? half.peak : full && peakDone ? full.peak : null}
        showDetails={Boolean(full)}
      />


      <Ch3Disclosure title="Envelope rules learned" badge={`${[speedDone, powerDone, peakDone, voltsDone].filter(Boolean).length}/4`}>
        <ol className="mc-derivation">
          <li>Current limit draws the flat MTPA torque shelf; SVPWM voltage (V_dc / √3) sets the base-speed corner.</li>
          {powerDone ? <li>Mechanical power P = τ · ω rises linearly in MTPA and peaks just past base speed.</li> : null}
          {peakDone ? <li>Higher burst current raises stall torque (bent by saturation) but lowers base speed due to ω·L·I and I·R drops.</li> : null}
          {voltsDone ? <li>Bus voltage scales base speed, top speed, and peak power directly while leaving stall torque unchanged.</li> : null}
        </ol>
      </Ch3Disclosure>

      <Ch3Disclosure title="Key terms" badge={`${terms.length}`}>
        <LessonTerms terms={terms} />
      </Ch3Disclosure>

      <Ch3Disclosure title="How coilEM computes this map">
        <dl className="back-emf-readout">
          <Readout label="Motor" value="12s/14p · 120 × 40 mm" formula="Lesson 17 inrunner" />
          <Readout label="SVPWM ceiling" value={`${(FULL_BUS_V / Math.sqrt(3)).toFixed(1)} V peak`} formula="48 V ÷ √3 per phase" />
          <Readout label="All-day current" value={full ? fmtAmps(full.continuous.phase_current_rms_A) : null} formula="Fan-cooled thermal limit" />
          <Readout label="Burst current" value={full && peakDone ? fmtAmps(full.peak.phase_current_rms_A) : null} formula="3× continuous" />
        </dl>
        <p className="lesson-lab-note">coilEM solves a 35-point d–q flux-linkage map across current magnitude and angle, then sweeps every speed optimizing γ for maximum torque inside both current and SVPWM voltage limits.</p>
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
              end={shownView === 'motor' ? <span ref={setZoomSlot} /> : shownView === '3d' ? (
                <button
                  type="button"
                  className="public-dock-reset-view"
                  title="Reset the 3D camera"
                  onClick={() => setThreeResetSignal((n) => n + 1)}
                >
                  Reset view
                </button>
              ) : undefined}
            >
              {shownView === '3d' ? (
                <span ref={setThreeDockSlot} className="ch3-3d-dock-slot" />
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
                ? 'Next: see where electrical power goes inside this same motor on coilEM’s Losses & 2D Efficiency Map.'
                : `Answer all ${KNOWLEDGE_CHECK.length} questions to complete Lesson 19.`}
            >
              {knowledgePassed && onNextLesson ? (
                <button type="button" className="learning-primary-button" onClick={onNextLesson}>
                  Next lesson: {nextLessonLabel ?? 'Losses & 2D Efficiency Map'}
                </button>
              ) : null}
              <div className="lesson-lab-next-row">
                <LessonLink variant="back" onClick={() => openPanel('volts')}>← Review experiment</LessonLink>
                <LessonLink onClick={onBackToCatalog}>All lessons</LessonLink>
              </div>
            </LessonNextStep>
          )}
        >
          <p className="lesson-lab-note">Answer the questions in the center stage to complete Lesson 19.</p>
        </LessonLabPanel>
      ) : (
        <LessonLabPanel
          goal={goalCard}
          side="do"
          kicker={`Experiment · ${panelItem.label}`}
          title="Envelope lab"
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
              Try the solve again
            </button>
          ) : null}
        </LessonLabPanel>
      )}
    </LessonLab>
  );
};
