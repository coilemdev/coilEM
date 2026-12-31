/**
 * The shared shell for the tutorial lessons.
 *
 * Every lesson step uses the motor workspace's three cards: what the student
 * does on the left, the canvas (or the questions) in the middle, measurements
 * and reference on the right. A lesson supplies its own content; the layout,
 * the panel chrome and the canvas dock live here and in lesson-lab.css, so the
 * ten lessons stay consistent and a change to the shell is made once.
 */
import React from 'react';
import type { MotorConfig } from '../../../public/model';
import {
  LessonQuizContext,
  LessonQuizProvider,
  LessonQuizStatsBar,
  extractNodeText,
  type LessonQuestionOutcome,
} from './lessonQuizTracker';

import './lesson-lab.css';

export { LessonQuizContext, LessonQuizProvider };

type Children = { children?: React.ReactNode };

/**
 * The right-hand card's width, set by dragging its left edge, as the motor
 * workspace's results panel is. It is kept for the browser and applied to the
 * page, so every lesson opens at the width the learner chose.
 */
const INSPECT_WIDTH_KEY = 'coilem.learning.inspectWidth.v1';
const INSPECT_COLLAPSED_KEY = 'coilem.learning.inspectCollapsed.v1';
const INSPECT_WIDTH_VAR = '--lesson-lab-inspect-width';
const INSPECT_MIN_WIDTH = 200;
const INSPECT_COLLAPSE_THRESHOLD = 148;
const INSPECT_COLLAPSED_WIDTH = 42;
const INSPECT_DEFAULT_WIDTH = 320;
const INSPECT_RESIZE_STEP = 32;
const inspectMaxWidth = () => Math.max(INSPECT_MIN_WIDTH, Math.min(760, Math.round(window.innerWidth * 0.52)));

const DO_WIDTH_KEY = 'coilem.learning.doWidth.v1';
const DO_COLLAPSED_KEY = 'coilem.learning.doCollapsed.v1';
const DO_WIDTH_VAR = '--lesson-lab-do-width';
const DO_MIN_WIDTH = 240;
const DO_DEFAULT_WIDTH = 300;
const doMaxWidth = () => Math.max(DO_MIN_WIDTH, Math.min(540, Math.round(window.innerWidth * 0.42)));

function storedPanelWidth(key: string, minWidth: number): number | null {
  try {
    const value = Number(window.localStorage.getItem(key));
    return Number.isFinite(value) && value >= minWidth ? value : null;
  } catch {
    return null;
  }
}

function storedPanelCollapsed(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === '1';
  } catch {
    return false;
  }
}

function applyPanelLayout(
  cssVar: string,
  widthKey: string,
  collapsedKey: string,
  width: number | null,
  collapsed: boolean,
): void {
  const root = document.documentElement;
  if (collapsed) {
    root.style.setProperty(cssVar, `${INSPECT_COLLAPSED_WIDTH}px`);
  } else if (width === null) {
    root.style.removeProperty(cssVar);
  } else {
    root.style.setProperty(cssVar, `${Math.round(width)}px`);
  }
  try {
    window.localStorage.setItem(collapsedKey, collapsed ? '1' : '0');
    if (width === null) window.localStorage.removeItem(widthKey);
    else window.localStorage.setItem(widthKey, String(Math.round(width)));
  } catch {
    // Blocked storage: the width lasts for this page.
  }
}

/** Drag handle on the inner edge of either side card ('do' left card or 'inspect' right card). */
function PanelResizer({
  side,
  panelRef,
  width,
  collapsed,
  onWidthChange,
  onCollapsedChange,
}: {
  side: 'do' | 'inspect';
  panelRef: React.RefObject<HTMLElement | null>;
  width: number | null;
  collapsed: boolean;
  onWidthChange: (next: number | null) => void;
  onCollapsedChange: (next: boolean) => void;
}) {
  const dragRef = React.useRef<{ startX: number; startWidth: number } | null>(null);
  const isDo = side === 'do';
  const minWidth = isDo ? DO_MIN_WIDTH : INSPECT_MIN_WIDTH;
  const defaultWidth = isDo ? DO_DEFAULT_WIDTH : INSPECT_DEFAULT_WIDTH;
  const maxWidth = isDo ? doMaxWidth : inspectMaxWidth;

  const clamp = (value: number) => Math.min(maxWidth(), Math.max(minWidth, value));
  const currentWidth = () => (collapsed ? INSPECT_COLLAPSED_WIDTH : (panelRef.current?.getBoundingClientRect().width ?? width ?? defaultWidth));

  const onPointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = { startX: event.clientX, startWidth: currentWidth() };
    document.body.classList.add('is-resizing-lesson-inspect');
  };
  const onPointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    // Right card widens when dragging left; left card widens when dragging right.
    const delta = isDo ? (event.clientX - drag.startX) : (drag.startX - event.clientX);
    const raw = drag.startWidth + delta;
    if (raw < INSPECT_COLLAPSE_THRESHOLD) {
      onCollapsedChange(true);
    } else {
      if (collapsed) onCollapsedChange(false);
      onWidthChange(clamp(raw));
    }
  };
  const onPointerEnd = () => {
    dragRef.current = null;
    document.body.classList.remove('is-resizing-lesson-inspect');
  };
  const onKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      onCollapsedChange(!collapsed);
      return;
    }
    const base = collapsed ? minWidth : currentWidth();
    const widenKey = isDo ? 'ArrowRight' : 'ArrowLeft';
    const narrowKey = isDo ? 'ArrowLeft' : 'ArrowRight';
    const next = event.key === widenKey ? base + INSPECT_RESIZE_STEP
      : event.key === narrowKey ? base - INSPECT_RESIZE_STEP
        : event.key === 'Home' ? minWidth
          : event.key === 'End' ? maxWidth()
            : null;
    if (next === null) return;
    event.preventDefault();
    if (next < INSPECT_COLLAPSE_THRESHOLD) {
      onCollapsedChange(true);
    } else {
      onCollapsedChange(false);
      onWidthChange(clamp(next));
    }
  };

  return (
    <div
      className={isDo ? 'lesson-lab-do-resizer' : 'lesson-lab-inspect-resizer'}
      role="separator"
      aria-label={isDo ? 'Resize the experiment panel' : 'Resize the measurements panel'}
      aria-orientation="vertical"
      aria-valuemin={minWidth}
      aria-valuemax={typeof window === 'undefined' ? (isDo ? 540 : 760) : maxWidth()}
      aria-valuenow={Math.round(collapsed ? INSPECT_COLLAPSED_WIDTH : (width ?? defaultWidth))}
      tabIndex={0}
      title={isDo
        ? 'Drag to resize panel (drag left to collapse, double-click to reset)'
        : 'Drag to resize panel (drag right to collapse, double-click to reset)'}
      onDoubleClick={() => {
        onCollapsedChange(false);
        onWidthChange(null);
      }}
      onKeyDown={onKeyDown}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerEnd}
      onPointerCancel={onPointerEnd}
    >
      <span className="lesson-lab-inspect-grip" aria-hidden="true" />
    </div>
  );
}

/** The page: three cards on the app canvas. */
export function LessonLab({ className = '', children }: Children & { className?: string }) {
  const existingQuiz = React.useContext(LessonQuizContext);
  const content = (
    <main className={`learning-shell learning-lesson-shell lesson-lab ${className}`.trim()}>{children}</main>
  );
  if (existingQuiz) return content;
  return <LessonQuizProvider lessonId="standalone">{content}</LessonQuizProvider>;
}

interface LessonLabPanelProps extends Children {
  /** 'do' is the left card (the experiment); 'inspect' is the right card. */
  side: 'do' | 'inspect';
  /** Small uppercase label above the title, e.g. "Experiment · Open air". */
  kicker: string;
  title: React.ReactNode;
  /** One or two sentences under the title. */
  summary?: React.ReactNode;
  /**
   * The step's goal, as a `<LessonGoal>` element. Given one, the card leads
   * with it: the goal is the heading, and `title` moves into a question box
   * directly above the answers when it asks something, or is dropped when it
   * only names the lab.
   */
  goal?: React.ReactElement<LessonGoalProps>;
  /** Accessible name of the panel. */
  label: string;
  /** Pinned to the foot of the card, below the scrolling content. */
  footer?: React.ReactNode;
  /** Briefly ring the card to draw the eye to it. */
  flash?: boolean;
  titleId?: string;
  /**
   * Scroll the card back to its top whenever this value changes, e.g. the
   * number of solved runs, so new measurements are not left out of sight
   * above a student who had scrolled down to the terms.
   */
  scrollTopKey?: string | number;
}

/** A card title that asks the learner something, rather than naming the lab. */
function asksQuestion(title: React.ReactNode): boolean {
  return typeof title === 'string' && title.trim().endsWith('?');
}

export const LessonLabPanel = React.forwardRef<HTMLElement, LessonLabPanelProps>(function LessonLabPanel(
  { side, kicker, title, summary, goal, label, footer, flash = false, titleId, scrollTopKey, children },
  ref,
) {
  const scrollRef = React.useRef<HTMLDivElement | null>(null);
  const panelRef = React.useRef<HTMLElement | null>(null);
  const isDo = side === 'do';
  const widthKey = isDo ? DO_WIDTH_KEY : INSPECT_WIDTH_KEY;
  const collapsedKey = isDo ? DO_COLLAPSED_KEY : INSPECT_COLLAPSED_KEY;
  const cssVar = isDo ? DO_WIDTH_VAR : INSPECT_WIDTH_VAR;
  const minWidth = isDo ? DO_MIN_WIDTH : INSPECT_MIN_WIDTH;

  const [panelWidth, setPanelWidth] = React.useState<number | null>(() => (
    typeof window !== 'undefined' ? storedPanelWidth(widthKey, minWidth) : null
  ));
  const [panelCollapsed, setPanelCollapsed] = React.useState<boolean>(() => (
    typeof window !== 'undefined' ? storedPanelCollapsed(collapsedKey) : false
  ));

  React.useEffect(() => {
    const maxW = isDo ? doMaxWidth() : inspectMaxWidth();
    applyPanelLayout(
      cssVar,
      widthKey,
      collapsedKey,
      panelWidth === null ? null : Math.min(panelWidth, maxW),
      panelCollapsed,
    );
  }, [isDo, cssVar, widthKey, collapsedKey, panelWidth, panelCollapsed]);

  const setPanelRef = React.useCallback((node: HTMLElement | null) => {
    panelRef.current = node;
    if (typeof ref === 'function') ref(node);
    else if (ref) ref.current = node;
  }, [ref]);
  React.useEffect(() => {
    if (scrollTopKey !== undefined) scrollRef.current?.scrollTo({ top: 0 });
  }, [scrollTopKey]);

  const panelActions = (
    <div className="lesson-lab-inspect-actions">
      {panelWidth !== null ? (
        <button
          type="button"
          className="lesson-lab-inspect-btn"
          onClick={() => setPanelWidth(null)}
          title="Reset panel width to default"
          aria-label={isDo ? 'Reset experiment panel width' : 'Reset panel width'}
        >
          Reset
        </button>
      ) : null}
      <button
        type="button"
        className="lesson-lab-inspect-btn is-icon"
        onClick={() => setPanelCollapsed(true)}
        title="Collapse panel to widen canvas"
        aria-label={isDo ? 'Collapse experiment panel' : 'Collapse readout panel'}
      >
        <span aria-hidden="true">{isDo ? '‹' : '›'}</span>
      </button>
    </div>
  );

  const isCollapsed = panelCollapsed;
  return (
    <aside
      ref={setPanelRef}
      className={`lesson-lab-panel is-${side}${flash ? ' is-flash' : ''}${isCollapsed ? ' is-collapsed' : ''}`}
      aria-label={label}
    >
      <PanelResizer
        side={side}
        panelRef={panelRef}
        width={panelWidth}
        collapsed={panelCollapsed}
        onWidthChange={setPanelWidth}
        onCollapsedChange={setPanelCollapsed}
      />
      {isCollapsed ? (
        <button
          type="button"
          className={`lesson-lab-inspect-rail${isDo ? ' is-do' : ''}`}
          onClick={() => setPanelCollapsed(false)}
          title={isDo ? 'Expand experiment panel (or drag edge)' : 'Expand readout panel (or drag edge)'}
          aria-label={isDo ? 'Expand experiment panel' : 'Expand readout panel'}
        >
          <span className="lesson-lab-inspect-rail-icon" aria-hidden="true">{isDo ? '›' : '‹'}</span>
          <span className="lesson-lab-inspect-rail-label">{kicker || (isDo ? 'Steps' : 'Readout')}</span>
        </button>
      ) : (
        <>
          <div ref={scrollRef} className="lesson-lab-panel-scroll">
            {goal ? (
              <>
                <header className="lesson-lab-panel-header">
                  <div className="lesson-lab-kicker-row">
                    <p className="lesson-lab-kicker">{kicker} · Step {goal.props.step} of {goal.props.total}</p>
                    {panelActions}
                  </div>
                  <h2 id={titleId}>{goal.props.title}</h2>
                  {goal.props.detail ? <p className="lesson-lab-panel-summary">{goal.props.detail}</p> : null}
                </header>
                <div className="lesson-lab-panel-body">
                  {asksQuestion(title) ? (
                    <LessonQuestion kicker={typeof kicker === 'string' && /predict/i.test(kicker) ? 'Predict' : 'Question'} detail={summary}>{title}</LessonQuestion>
                  ) : summary ? <p className="lesson-lab-note">{summary}</p> : null}
                  {children}
                </div>
              </>
            ) : (
              <>
                <header className="lesson-lab-panel-header">
                  <div className="lesson-lab-kicker-row">
                    <p className="lesson-lab-kicker">{kicker}</p>
                    {panelActions}
                  </div>
                  <h2 id={titleId}>{title}</h2>
                  {summary ? <p className="lesson-lab-panel-summary">{summary}</p> : null}
                </header>
                <div className="lesson-lab-panel-body">{children}</div>
              </>
            )}
          </div>
          {isDo ? <LessonQuizStatsBar /> : null}
          {footer}
        </>
      )}
    </aside>
  );
});

/** The middle card. `plain` drops the canvas background for a page of questions. */
export function LessonLabStage({ className = '', children }: Children & { className?: string }) {
  return <section className={`learning-main-stage lesson-lab-stage ${className}`.trim()}>{children}</section>;
}

/** Canvas above, dock below. */
export function LessonLabCanvas({ className = '', children }: Children & { className?: string }) {
  return <div className={`lesson-lab-canvas ${className}`.trim()}>{children}</div>;
}

/** The part of the canvas card the picture is drawn in. */
export function LessonLabViewport({ label, hint, className = '', children }: Children & {
  /** Chip at the top-left naming what is drawn, like "SPM 8p/12s" on the motor canvas. */
  label?: React.ReactNode;
  /** A short line beside the chip. */
  hint?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={`lesson-lab-viewport ${className}`.trim()}>
      {label ? (
        <div className="lesson-lab-viewport-heading">
          <span className="lesson-lab-viewport-label">{label}</span>
          {hint ? <span className="lesson-lab-viewport-hint">{hint}</span> : null}
        </div>
      ) : null}
      {children}
    </div>
  );
}

/** "Step 3 of 5" and the goal of the step. */
export interface LessonGoalProps { step: number; total: number; title: string; detail?: string }

/**
 * A step's goal. Pass it to `LessonLabPanel` as `goal`, which makes it the
 * card's heading. Rendered on its own it is the older boxed goal card.
 */
export function LessonGoal({ step, total, title, detail }: LessonGoalProps) {
  return (
    <section className="lesson-lab-goal" aria-label="Current lesson goal">
      <span>{step}/{total}</span>
      <div>
        <p>Step {step} of {total} · Goal</p>
        <strong>{title}</strong>
        {detail ? <small>{detail}</small> : null}
      </div>
    </section>
  );
}

/** The question a step asks, set apart directly above the choices that answer it. */
export function LessonQuestion({ kicker = 'Predict', detail, children }: Children & { kicker?: string; detail?: React.ReactNode }) {
  return (
    <section className="lesson-lab-question" aria-label="Question">
      <p>{kicker}</p>
      <strong>{children}</strong>
      {detail ? <small>{detail}</small> : null}
    </section>
  );
}

/** The foot of the left card: one line of guidance, then the next action. */
/** `bad` is for an answer or prediction that turned out wrong. */
/**
 * Restarts the lesson on screen from its first step, after asking. The page
 * that hosts the lessons supplies it, so every lesson's footer can offer it.
 */
export const LessonRestartContext = React.createContext<(() => void) | null>(null);

/**
 * True while the learner is revisiting a lesson already marked complete.
 * Lets shared controls (e.g. KnowledgeCheck) hydrate into their completed state.
 */
export const LessonCompletedContext = React.createContext<boolean>(false);

/**
 * Hands a tutorial motor configuration off to the main coilEM Design workspace.
 */
export const LessonOpenWorkspaceContext = React.createContext<((config: MotorConfig, name?: string) => void) | null>(null);

export function LessonNextStep({ hint, tone, restart = true, children }: Children & {
  hint?: React.ReactNode;
  tone?: 'good' | 'warn' | 'bad';
  /** False where the footer already carries its own "Restart". */
  restart?: boolean;
}) {
  const onRestart = React.useContext(LessonRestartContext);
  const nodes = React.Children.toArray(children);
  let restartMerged = false;
  const renderedChildren = restart && onRestart
    ? nodes.map((child, idx) => {
      if (
        idx === nodes.length - 1
        && React.isValidElement<{ className?: string; children?: React.ReactNode }>(child)
        && child.type === 'div'
        && typeof child.props.className === 'string'
        && child.props.className.split(/\s+/).includes('lesson-lab-next-row')
      ) {
        restartMerged = true;
        return React.cloneElement(
          child,
          undefined,
          child.props.children,
          <LessonLink key="restart" onClick={onRestart}>Restart</LessonLink>,
        );
      }
      return child;
    })
    : nodes;
  return (
    <footer className="lesson-lab-next" aria-label="Next step">
      {hint ? <p className={tone ? `is-${tone}` : undefined} aria-live="polite">{hint}</p> : null}
      {renderedChildren}
      {restart && onRestart && !restartMerged ? (
        <div className="lesson-lab-next-row"><LessonLink onClick={onRestart}>Restart</LessonLink></div>
      ) : null}
    </footer>
  );
}

/** A quiet text button for the foot of a card ("← All lessons", "← Back"). */
export function LessonLink({ onClick, variant, children }: Children & {
  onClick: () => void;
  variant?: 'back';
}) {
  return (
    <button
      type="button"
      className={`lesson-lab-link${variant === 'back' ? ' is-back' : ''}`}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

export interface LessonTerm { term: React.ReactNode; definition: React.ReactNode }

/** The lesson's vocabulary, kept beside whatever is being read or measured. */
export function LessonTerms({ terms, heading = 'Terms' }: { terms: readonly LessonTerm[]; heading?: string }) {
  return (
    <section className="lesson-lab-card lesson-lab-terms" aria-label="Terms used in this lesson">
      <h3>{heading}</h3>
      <dl>
        {terms.map((item, index) => (
          <div key={index}><dt>{item.term}</dt><dd>{item.definition}</dd></div>
        ))}
      </dl>
    </section>
  );
}

/** The steps of the lesson, with the current one marked. */
export function LessonOutline({ steps, currentId }: {
  steps: ReadonlyArray<{ id: string; label: string; detail: string }>;
  currentId: string;
}) {
  return (
    <section className="lesson-lab-card" aria-label="Steps in this lesson">
      <h3>In this lesson</h3>
      <ol className="lesson-lab-outline">
        {steps.map((step) => (
          <li key={step.id} className={step.id === currentId ? 'is-current' : ''}>
            <strong>{step.label}</strong>
            <span>{step.detail}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

interface AccordionItemContextValue {
  status: LessonAccordionStatus;
}

const AccordionItemContext = React.createContext<AccordionItemContextValue | null>(null);

export interface LessonChoicesProps<Id extends string = string> {
  options: ReadonlyArray<{ id: Id; label: React.ReactNode; detail?: React.ReactNode }>;
  value: Id | null;
  onChange: (id: Id) => void;
  /** Marks the selected answer green when it is this one. */
  correctId?: Id;
  /** Locks selection (e.g. when reopening an already-answered prediction step). */
  disabled?: boolean;
  /** False for open-ended design choices with no right/wrong answer. */
  graded?: boolean;
  label: string;
}

/** Numbered answers, one per row. */
export function LessonChoices<Id extends string>({
  options,
  value,
  onChange,
  correctId,
  disabled = false,
  graded = true,
  label,
}: LessonChoicesProps<Id>) {
  const accordionCtx = React.useContext(AccordionItemContext);
  const answered = value !== null;
  const isGraded = graded && correctId !== undefined && answered;
  const isRightAnswer = isGraded && value === correctId;
  const isWrongAnswer = isGraded && value !== correctId;
  // Reveal the green answer when reviewing a completed/solved step or locked choices,
  // while keeping retry-until-correct active questions unspoiled until solved.
  const revealCorrectOption = isRightAnswer
    || (isWrongAnswer && (disabled || accordionCtx?.status === 'done'));
  const selectedIndex = answered ? options.findIndex((o) => o.id === value) : -1;
  const correctIndex = correctId !== undefined ? options.findIndex((o) => o.id === correctId) : -1;
  const pendingCheck = graded && answered && correctId === undefined && accordionCtx?.status === 'done';

  return (
    <div className="lesson-lab-choices-block">
      <div className={`lesson-lab-choices${disabled ? ' is-locked' : ''}`} role="radiogroup" aria-label={label}>
        {options.map((option, index) => {
          const selected = value === option.id;
          const isCorrect = option.id === correctId && revealCorrectOption;
          const isWrong = selected && isWrongAnswer;
          const glyph = isCorrect ? '✓' : isWrong ? '✕' : index + 1;
          return (
            <button
              key={option.id}
              type="button"
              role="radio"
              aria-checked={selected}
              disabled={disabled}
              className={`${selected ? 'is-selected' : ''}${isCorrect ? ' is-correct' : ''}${isWrong ? ' is-wrong' : ''}`.trim()}
              onClick={() => { if (!disabled) onChange(option.id); }}
            >
              <span>{glyph}</span>
              <strong>{option.label}{option.detail ? <small>{option.detail}</small> : null}</strong>
            </button>
          );
        })}
      </div>
      {isRightAnswer ? (
        <p className="lesson-lab-choice-status is-correct" role="status">
          <span aria-hidden="true">✓</span> Correct
        </p>
      ) : isWrongAnswer ? (
        <p className="lesson-lab-choice-status is-wrong" role="status">
          <span aria-hidden="true">✕</span>{' '}
          {revealCorrectOption && correctIndex >= 0
            ? `You picked #${selectedIndex + 1} · Correct answer is #${correctIndex + 1}`
            : 'Not quite — try another answer'}
        </p>
      ) : pendingCheck ? (
        <p className="lesson-lab-choice-status is-pending" role="status">
          <span aria-hidden="true">•</span> Prediction saved — run the next step to check
        </p>
      ) : null}
    </div>
  );
}

/** Recursively locate the first <LessonChoices> inside an accordion item's ReactNode. */
function findLessonChoicesProps(node: React.ReactNode): LessonChoicesProps | null {
  if (!node || typeof node === 'boolean' || typeof node === 'string' || typeof node === 'number') {
    return null;
  }
  if (Array.isArray(node)) {
    for (const child of node) {
      const found = findLessonChoicesProps(child);
      if (found) return found;
    }
    return null;
  }
  if (React.isValidElement(node)) {
    if (node.type === LessonChoices) {
      return node.props as LessonChoicesProps;
    }
    const props = node.props as { children?: React.ReactNode };
    if (props && props.children !== undefined) {
      return findLessonChoicesProps(props.children);
    }
  }
  return null;
}

export type LessonAccordionStatus = 'done' | 'active' | 'pending' | 'locked';

export interface LessonAccordionItem {
  id: string;
  label: string;
  /** Short one-line summary shown under the title when the section is collapsed. */
  summary?: React.ReactNode;
  /** Step index (1, 2, 3...) shown inside the glyph when not complete. */
  step?: number;
  status: LessonAccordionStatus;
  content: React.ReactNode;
}

/**
 * Linear top-to-bottom collapsible stack modeled on the main Design/Solve
 * parameter panel. Automatically collapses a completed section into a one-line
 * summary chip and opens `recommendedId`, while letting the learner click any
 * unlocked header to review earlier sections without long vertical scroll.
 */
export function LessonAccordion({
  items,
  recommendedId,
  resetKey,
  label = 'Exercise steps',
  onOpenChange,
}: {
  items: readonly LessonAccordionItem[];
  recommendedId: string;
  /** Changing this key (e.g. switching lesson stage) resets manual overrides. */
  resetKey?: string;
  label?: string;
  onOpenChange?: (openId: string | null) => void;
}) {
  const quizCtx = React.useContext(LessonQuizContext);
  const accordionRef = React.useRef<HTMLDivElement | null>(null);
  const [reviewFocusId, setReviewFocusId] = React.useState<string | null>(null);
  const [openState, setOpenState] = React.useState<{
    openId: string | null;
    rec: string;
    reset: string | undefined;
  }>({ openId: recommendedId, rec: recommendedId, reset: resetKey });

  let openId = openState.openId;
  if (openState.rec !== recommendedId || openState.reset !== resetKey) {
    openId = recommendedId;
    setOpenState({ openId: recommendedId, rec: recommendedId, reset: resetKey });
  }

  // Inspect each item's embedded <LessonChoices> (even while collapsed) to show
  // true right/wrong/pending indicators and sync lesson-wide stats.
  const inspected = items.map((item) => {
    const choices = findLessonChoicesProps(item.content);
    let outcome: LessonQuestionOutcome | null = null;
    let selectedText = '';
    let correctText: string | undefined;
    if (choices && choices.graded !== false && choices.value !== null) {
      const selectedOpt = choices.options.find((o) => o.id === choices.value);
      selectedText = selectedOpt ? extractNodeText(selectedOpt.label) : String(choices.value);
      if (choices.correctId !== undefined) {
        outcome = choices.value === choices.correctId ? 'correct' : 'wrong';
        const allowAnswerText = outcome === 'correct' || item.status === 'done' || Boolean(choices.disabled);
        if (allowAnswerText) {
          const correctOpt = choices.options.find((o) => o.id === choices.correctId);
          correctText = correctOpt ? extractNodeText(correctOpt.label) : String(choices.correctId);
        }
      } else if (item.status === 'done') {
        outcome = 'pending';
      }
    }
    return { item, outcome, selectedText, correctText };
  });

  const quizReady = quizCtx?.ready ?? false;
  const stepId = quizCtx?.currentStepId ?? 'current';
  const stepNumber = quizCtx?.currentStepNumber ?? 1;
  const stepLabel = quizCtx?.currentStepLabel ?? '';
  const syncPrefix = `acc::${resetKey ?? label}::${label}::`;
  const syncPayload = inspected
    .filter((entry) => entry.outcome !== null)
    .map((entry) => ({
      key: `${syncPrefix}${entry.item.id}`,
      stepId,
      stepNumber,
      stepLabel,
      itemId: entry.item.id,
      kind: 'accordion' as const,
      label: entry.item.label,
      selectedText: entry.selectedText,
      correctText: entry.correctText,
      outcome: entry.outcome as LessonQuestionOutcome,
    }));
  const syncSignature = JSON.stringify(syncPayload);
  const syncPayloadRef = React.useRef(syncPayload);
  syncPayloadRef.current = syncPayload;
  const syncStepRecords = quizCtx?.syncStepRecords;

  React.useEffect(() => {
    if (!syncStepRecords || !quizReady) return;
    syncStepRecords(syncPrefix, syncPayloadRef.current);
  }, [syncStepRecords, quizReady, syncPrefix, syncSignature]);

  // Honor review navigation jumps targeting an item on this step.
  const pendingJump = quizCtx?.pendingJump ?? null;
  const clearPendingJump = quizCtx?.clearPendingJump;
  const itemIdsKey = items.map((i) => i.id).join('|');
  React.useEffect(() => {
    if (!pendingJump || pendingJump.kind !== 'accordion') return;
    if (pendingJump.stepId !== stepId) return;
    const match = items.find((item) => item.id === pendingJump.itemId && item.status !== 'locked');
    if (!match) return;
    setOpenState({ openId: match.id, rec: recommendedId, reset: resetKey });
    onOpenChange?.(match.id);
    setReviewFocusId(match.id);
    clearPendingJump?.(pendingJump.nonce);
    const raf = window.requestAnimationFrame(() => {
      const el = accordionRef.current?.querySelector(`[data-accordion-item="${CSS.escape(match.id)}"]`);
      el?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    });
    const timer = window.setTimeout(() => setReviewFocusId((prev) => (prev === match.id ? null : prev)), 1600);
    return () => {
      window.cancelAnimationFrame(raf);
      window.clearTimeout(timer);
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingJump, stepId, itemIdsKey, recommendedId, resetKey, clearPendingJump]);

  return (
    <div ref={accordionRef} className="lesson-accordion" role="region" aria-label={label}>
      {inspected.map(({ item, outcome }, index) => {
        const locked = item.status === 'locked';
        const open = !locked && openId === item.id;
        const stepNum = item.step ?? index + 1;
        const glyphTone = outcome ? `is-choice-${outcome}` : `is-${item.status}`;
        const glyphSymbol = outcome === 'correct'
          ? '✓'
          : outcome === 'wrong'
            ? '✕'
            : outcome === 'pending'
              ? '?'
              : item.status === 'done'
                ? '✓'
                : stepNum;
        const outcomeTag = outcome === 'correct'
          ? 'Right'
          : outcome === 'wrong'
            ? (item.status === 'active' ? 'Try again' : 'Missed')
            : outcome === 'pending'
              ? 'Check ↓'
              : null;
        const panelDomId = `lesson-accordion-panel-${item.id}`;
        return (
          <section
            key={item.id}
            data-accordion-item={item.id}
            className={`lesson-accordion-group is-${item.status}${outcome ? ` is-outcome-${outcome}` : ''}${open ? ' is-open' : ''}${reviewFocusId === item.id ? ' is-review-focus' : ''}`}
          >
            <button
              type="button"
              className={`lesson-accordion-header is-${item.status}${outcome ? ` is-outcome-${outcome}` : ''}${open ? '' : ' collapsed'}`}
              aria-expanded={open}
              aria-controls={panelDomId}
              aria-label={`${item.label}${outcomeTag ? ` — ${outcomeTag}` : locked ? ' (locked)' : ''}`}
              disabled={locked}
              onClick={() => {
                if (locked) return;
                const nextId = open ? null : item.id;
                setOpenState({
                  openId: nextId,
                  rec: recommendedId,
                  reset: resetKey,
                });
                onOpenChange?.(nextId);
              }}
            >
              <span className={`lesson-accordion-glyph ${glyphTone}`} aria-hidden="true">
                {glyphSymbol}
              </span>
              <span className="lesson-accordion-titles">
                <span className="lesson-accordion-label">{item.label}</span>
                {!open && item.summary ? (
                  <span className="lesson-accordion-chip">{item.summary}</span>
                ) : null}
              </span>
              {outcomeTag ? (
                <span className={`lesson-accordion-outcome is-${outcome}`}>{outcomeTag}</span>
              ) : null}
              {!locked ? (
                <span className="lesson-accordion-chevron" aria-hidden="true">▼</span>
              ) : null}
            </button>
            {open ? (
              <div id={panelDomId} className="lesson-accordion-content">
                <AccordionItemContext.Provider value={{ status: item.status }}>
                  {item.content}
                </AccordionItemContext.Provider>
              </div>
            ) : null}
          </section>
        );
      })}
    </div>
  );
}

/** One choice at a time, on a shared track (frames, drawing modes). */
export function LessonSegmented<Id extends string>({ options, value, onChange, label, stretch = false }: {
  options: ReadonlyArray<{ id: Id; label: React.ReactNode; disabled?: boolean; title?: string }>;
  value: Id | null;
  onChange: (id: Id) => void;
  label: string;
  /** Fill the width of the card, one equal column per option. */
  stretch?: boolean;
}) {
  return (
    <span className={`lesson-lab-segmented${stretch ? ' is-stretch' : ''}`} role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.id}
          type="button"
          aria-pressed={value === option.id}
          disabled={option.disabled}
          title={option.title}
          onClick={() => onChange(option.id)}
        >
          {option.label}
        </button>
      ))}
    </span>
  );
}

/**
 * The dock under the canvas, laid out like the motor workspace's: view tabs on
 * the left of the title bar and `end` (zoom, a note) on the right, then one
 * row of labeled controls. A view with no layers to switch passes no children
 * and gets the title bar alone.
 */
export function LessonDock<Tab extends string>({ tabs, tab, onTab, feaOnly, strip, end, children }: Children & {
  tabs: ReadonlyArray<{ id: Tab; label: string; disabled?: boolean; title?: string }>;
  tab: Tab;
  onTab: (tab: Tab) => void;
  /**
   * Adds an "FEA only" tab after the 2D one: the solved field with nothing
   * drawn over it. It is the 2D view (`twoDId`) with the overlays switched off.
   */
  feaOnly?: { on: boolean; onChange: (on: boolean) => void; twoDId: Tab; disabled?: boolean };
  /** Controls that sit beside the view tabs, on the first line. */
  strip?: React.ReactNode;
  end?: React.ReactNode;
}) {
  const feaShown = Boolean(feaOnly?.on && !feaOnly.disabled && tab === feaOnly.twoDId);
  // Each fragment numbers its children from zero, so a group's key starts with its fragment's.
  const flatten = (nodes: React.ReactNode, within = ''): React.ReactNode[] => React.Children.toArray(nodes).flatMap((child) => {
    if (!React.isValidElement<{ children?: React.ReactNode }>(child)) return [child];
    const key = `${within}${child.key}`;
    return child.type === React.Fragment ? flatten(child.props.children, key) : [React.cloneElement(child, { key })];
  });
  const groups = flatten(children);
  const isShow = (child: React.ReactNode) => React.isValidElement<{ label?: string }>(child) && child.props.label === 'Show';
  // Keep the tab strip a single fixed-height row across every view; put all control
  // groups below it (non-Show controls first, then Show) so switching tabs never
  // shifts the tab bar or resizes the viewport above.
  const orderedGroups = [
    ...(strip ? [<React.Fragment key="strip">{strip}</React.Fragment>] : []),
    ...groups.filter((child) => !isShow(child)),
    ...groups.filter(isShow),
  ];
  return (
    <div className="lesson-lab-dock" aria-label="View controls">
      <div className="lesson-lab-dock-strip">
        <div className="lesson-lab-dock-tabs" role="group" aria-label="View">
          {tabs.map((item) => (
            <React.Fragment key={item.id}>
              <button
                type="button"
                aria-pressed={tab === item.id && !feaShown}
                disabled={item.disabled}
                title={item.title}
                onClick={() => { feaOnly?.onChange(false); onTab(item.id); }}
              >
                {item.label}
              </button>
              {feaOnly && item.id === feaOnly.twoDId ? (
                <button
                  type="button"
                  aria-pressed={feaShown}
                  disabled={feaOnly.disabled}
                  title={feaOnly.disabled ? 'Solve the field first' : 'The solved field with nothing drawn over it'}
                  onClick={() => { feaOnly.onChange(true); onTab(feaOnly.twoDId); }}
                >
                  FEA only
                </button>
              ) : null}
            </React.Fragment>
          ))}
        </div>
        <span className="lesson-lab-dock-end">{end}</span>
      </div>
      <div className={`lesson-lab-dock-controls${orderedGroups.length === 0 ? ' is-empty' : ''}`}>
        {orderedGroups}
      </div>
    </div>
  );
}

/** A labeled group of dock controls ("FIELD", "SHOW"). */
export function LessonDockGroup({ label, children }: Children & { label: string }) {
  return (
    <span className="lesson-lab-dock-group" role="group" aria-label={label}>
      <span className="lesson-lab-dock-group-label" aria-hidden="true">{label}</span>
      {children}
    </span>
  );
}

/** A layer switched on or off on its own. */
export function LessonDockToggle({ pressed, onChange, disabled, title, nudge = false, children }: Children & {
  pressed: boolean;
  onChange: (pressed: boolean) => void;
  disabled?: boolean;
  title?: string;
  /** Gently pulse, to suggest a first-time learner tries this view. */
  nudge?: boolean;
}) {
  return (
    <button
      type="button"
      className={`lesson-lab-dock-toggle${nudge && !pressed && !disabled ? ' is-nudge' : ''}`}
      aria-pressed={pressed}
      disabled={disabled}
      title={title}
      onClick={() => onChange(!pressed)}
    >
      {children}
    </button>
  );
}
