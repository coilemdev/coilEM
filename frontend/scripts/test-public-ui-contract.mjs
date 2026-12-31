import assert from 'node:assert/strict';
import { createServer } from 'node:net';
import { importTypeScriptModule } from './import-typescript-module.mjs';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(scriptDir, '..');
const readOptionalSource = async (relativePath) => {
  try {
    return await readFile(path.join(frontendRoot, relativePath), 'utf8');
  } catch (error) {
    if (error?.code === 'ENOENT') return null;
    throw error;
  }
};
const appSource = await readFile(path.join(frontendRoot, 'src/public/App.tsx'), 'utf8');
const mainSource = await readFile(path.join(frontendRoot, 'src/public/main.tsx'), 'utf8');
const workspaceSource = await readFile(path.join(frontendRoot, 'src/public/CoilEmWorkspace.tsx'), 'utf8');
const rpmFieldSource = await readFile(path.join(frontendRoot, 'src/public/RpmField.tsx'), 'utf8');
const resultSummarySource = await readFile(path.join(frontendRoot, 'src/public/ResultSummary.tsx'), 'utf8');
const motorConstantsComponentSource = await readFile(path.join(frontendRoot, 'src/public/MotorConstants.tsx'), 'utf8');
const bldcChartSource = await readFile(path.join(frontendRoot, 'src/public/BldcTorqueCurrentChart.tsx'), 'utf8');
const exampleDesignsSource = await readFile(path.join(frontendRoot, 'src/public/exampleDesigns.ts'), 'utf8');
const runComparisonSource = await readFile(path.join(frontendRoot, 'src/public/PublicRunComparison.tsx'), 'utf8');
const runHistorySource = await readFile(path.join(frontendRoot, 'src/public/PublicRunHistory.tsx'), 'utf8');
const comparisonMetricsSource = await readFile(path.join(frontendRoot, 'src/public/comparisonMetrics.ts'), 'utf8');
const materialWorkspaceSource = await readFile(
  path.join(frontendRoot, 'src/public/MaterialWorkspace.tsx'),
  'utf8',
);
const modelSource = await readFile(path.join(frontendRoot, 'src/public/model.ts'), 'utf8');
const dimensionsSource = await readFile(path.join(frontendRoot, 'src/public/dimensionAnnotations.ts'), 'utf8');
const motorCanvasSource = await readFile(path.join(frontendRoot, 'src/public/MotorCanvas.tsx'), 'utf8');
const meshQualitySource = await readFile(path.join(frontendRoot, 'src/public/meshQuality.ts'), 'utf8');
const solvePlanSource = await readFile(path.join(frontendRoot, 'src/public/solvePlan.ts'), 'utf8');
const solveProgressSource = await readFile(path.join(frontendRoot, 'src/public/solveProgress.ts'), 'utf8');
const viewportNavigationSource = await readFile(path.join(frontendRoot, 'src/public/ViewportNavigation.tsx'), 'utf8');
const motorThreeSource = await readFile(path.join(frontendRoot, 'src/public/PublicMotor3D.tsx'), 'utf8');
const landingSource = await readFile(path.join(frontendRoot, 'src/public/PublicLanding.tsx'), 'utf8');
const landingWorkflowHeroSource = await readFile(
  path.join(frontendRoot, 'src/components/LandingWorkflowHero.tsx'),
  'utf8',
);
const landingMotorTypesSource = await readFile(path.join(frontendRoot, 'src/public/LandingMotorTypes.tsx'), 'utf8');
const landingHalbachPreviewSource = await readFile(
  path.join(frontendRoot, 'src/components/landing-3d/LandingHalbachPreview.tsx'),
  'utf8',
);
const landingPreviewModeControlSource = await readFile(
  path.join(frontendRoot, 'src/components/landing-3d/LandingPreviewModeControl.tsx'),
  'utf8',
);
const landingHalbachMeshFixture = JSON.parse(await readFile(
  path.join(frontendRoot, 'src/components/landing-3d/hero_linear_halbach_mesh.gmsh.json'),
  'utf8',
));
const landingHalbachFieldFixture = JSON.parse(await readFile(
  path.join(frontendRoot, 'src/components/landing-3d/hero_linear_halbach_field.magneto2d.json'),
  'utf8',
));
const templateSelectorSource = await readOptionalSource('src/components/TemplateSelector.tsx');
const topBarSource = await readOptionalSource('src/components/TopBar.tsx');
const landingThreeSource = await readFile(path.join(frontendRoot, 'src/components/landing-3d/Landing3DPreview.tsx'), 'utf8');
const halbachWorkspaceSource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/HalbachWorkspace.tsx'),
  'utf8',
);
const halbachTwoSource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/Halbach2DViewport.tsx'),
  'utf8',
);
const halbachThreeSource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/Halbach3DViewer.tsx'),
  'utf8',
);
const linearHalbachWorkspaceSource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/LinearHalbachWorkspace.tsx'),
  'utf8',
);
const linearHalbachTwoSource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/LinearHalbach2DViewport.tsx'),
  'utf8',
);
const linearHalbachThreeSource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/LinearHalbach3DViewer.tsx'),
  'utf8',
);
const halbachApiSource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/api.ts'),
  'utf8',
);
const halbachTypesSource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/types.ts'),
  'utf8',
);
const halbachGeometrySource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/geometry.ts'),
  'utf8',
);
const halbachPoleRenderingSource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/poleRendering.ts'),
  'utf8',
);
const halbachStyleSource = await readFile(
  path.join(frontendRoot, 'src/public/halbach/halbach.css'),
  'utf8',
);
const waveformSource = await readFile(path.join(frontendRoot, 'src/public/WaveformChart.tsx'), 'utf8');
const waveformReadoutSource = await readFile(path.join(frontendRoot, 'src/public/WaveformReadout.tsx'), 'utf8');
const fieldResultSource = await readFile(path.join(frontendRoot, 'src/public/FieldResultPlot.tsx'), 'utf8');
const fieldArrowsSource = await readFile(path.join(frontendRoot, 'src/public/fieldArrows.ts'), 'utf8');
const packageSource = await readFile(path.join(frontendRoot, 'package.json'), 'utf8');
const solvedFieldSource = await readFile(path.join(frontendRoot, 'src/public/SolvedFieldViewer.tsx'), 'utf8');
const playbackContractSource = await readFile(path.join(frontendRoot, 'src/public/fieldPlaybackContract.ts'), 'utf8');
const playbackTimingSource = await readFile(path.join(frontendRoot, 'src/public/fieldPlaybackTiming.ts'), 'utf8');
const playbackRasterizerSource = await readFile(path.join(frontendRoot, 'src/public/fieldPlaybackRasterizer.ts'), 'utf8');
const playbackWorkerSource = await readFile(path.join(frontendRoot, 'src/public/fieldPlaybackWorker.ts'), 'utf8');
const apiSource = await readFile(path.join(frontendRoot, 'src/public/api.ts'), 'utf8');
const guidedSource = await readFile(path.join(frontendRoot, 'src/public/GuidedSetup.tsx'), 'utf8');
const styleSource = await readFile(path.join(frontendRoot, 'src/public/styles.css'), 'utf8');
const windingLayoutSource = await readFile(
  path.join(frontendRoot, 'src/public/WindingLayoutView.tsx'),
  'utf8',
);
const windingLayoutDockSource = await readFile(
  path.join(frontendRoot, 'src/public/WindingLayoutDock.tsx'),
  'utf8',
);
const viteSource = await readFile(path.join(frontendRoot, 'vite.public.config.ts'), 'utf8');

assert.match(appSource, /previewRequestId/);
assert.match(appSource, /window\.setTimeout\(\(\) => \{/);
assert.match(appSource, /setGeometryStale\(true\)/);
const previewInvalidationBlock = appSource.slice(
  appSource.indexOf('const invalidateGeometryPreview'),
  appSource.indexOf('const prepareMesh'),
);
assert.match(previewInvalidationBlock, /previewRequestId\.current \+= 1/);
assert.match(previewInvalidationBlock, /setGeometryStale\(true\)/);
assert.match(previewInvalidationBlock, /current === 'geometry' \? null : current/);
const updateSectionBlock = appSource.slice(
  appSource.indexOf('const updateSection'),
  appSource.indexOf('const updateTopology'),
);
assert.match(updateSectionBlock, /section !== 'solve_params'/);
assert.match(updateSectionBlock, /invalidateGeometryPreview\(\)/);
const refreshGeometryBlock = appSource.slice(
  appSource.indexOf('const refreshGeometry'),
  appSource.indexOf('useEffect(() => {', appSource.indexOf('const refreshGeometry')),
);
assert.match(refreshGeometryBlock, /const requestId = \+\+previewRequestId\.current/);
assert.match(refreshGeometryBlock, /setGeometryStale\(true\)/);
assert.match(refreshGeometryBlock, /setGeometryStale\(false\)/);
assert.match(appSource, /<CoilEmWorkspace/);
assert.match(appSource, /setView\('solve'\)/);
assert.match(solvePlanSource, /quick: 'coarse'/);
assert.match(solvePlanSource, /standard: 'normal'/);
assert.match(solvePlanSource, /fine: 'fine'/);
// Each plan button sets an angle grid and a mesh density; Very fine is High accuracy's grid on the Very fine mesh.
assert.match(solvePlanSource, /fine: \{ solve_quality: 'fine', mesh_density: 'fine' \}/);
assert.match(solvePlanSource, /very_fine: \{ solve_quality: 'fine', mesh_density: 'very_fine' \}/);
assert.match(solvePlanSource, /const settings = PUBLIC_SOLVE_PLAN_SETTINGS\[solvePlan\]/);
assert.match(solvePlanSource, /solve_quality: 'custom'/);
assert.match(solvePlanSource, /rotor_sweep_range_deg: PUBLIC_CUSTOM_SWEEP_RANGE_DEG/);
assert.match(solvePlanSource, /rotor_step_deg: rotorStepDeg/);
assert.doesNotMatch(
  solvePlanSource.slice(
    solvePlanSource.indexOf('export function applyPublicCustomSweep'),
    solvePlanSource.indexOf('export function applyPublicSolvePreset'),
  ),
  /mesh_density:/,
);
assert.match(appSource, /void prepareMesh\(/);
assert.match(appSource, /const refreshSolveValidation = useCallback/);
assert.match(appSource, /void refreshSolveValidation\(config, mesh\?\.solve_mesh_key\)/);
assert.match(appSource, /validationChecking=\{validationChecking\}/);
assert.match(appSource, /useState<PublicSolverId>\(initialSetup\.solver \?\? 'magneto2d'\)/);
assert.match(appSource, /elmerCapabilityFromHealth/);
assert.match(appSource, /elmerCapabilityIsReady/);
assert.match(appSource, /feature_enabled: payload\.feature_enabled === true/);
assert.match(appSource, /adapter_ready: payload\.adapter_ready === true/);
assert.match(appSource, /solver: selectedSolver/);
assert.match(appSource, /selectedSolver === 'magneto2d' && preparedMesh\.solve_mesh_key/);
assert.match(appSource, /Elmer remeshes each rotor position/);
const selectSolverBlock = appSource.slice(
  appSource.indexOf('const selectSolver'),
  appSource.indexOf('const updateSolvePlan'),
);
assert.doesNotMatch(selectSolverBlock, /setConfig/, 'Solver selection must not overwrite project settings');
assert.match(workspaceSource, /aria-pressed=\{entry \? entry\.topology === topology : config\.topology === topology\}/);
// Hovering opens the Examples submenu; a click must not toggle it closed again (#22).
assert.match(workspaceSource, /onMouseEnter=\{\(\) => setExamplesMenuOpen\(true\)\}/);
assert.match(workspaceSource, /onClick=\{\(\) => setExamplesMenuOpen\(true\)\}/);
assert.doesNotMatch(workspaceSource, /setExamplesMenuOpen\(\(open\) => !open\)/);
assert.match(workspaceSource, /className="workflow-stepper workflow-stepper-inline"/);
assert.match(workspaceSource, /design-workspace workflow-stage-content\$\{designViewportExpanded/);
assert.match(workspaceSource, /className="design-workspace-main"/);
assert.match(workspaceSource, /className=\{`design-workspace-health\$\{designHealthCollapsed && !props\.guidedActive \? ' is-collapsed' : ''\}`\}/);
// Design health folds to a strip that keeps its status icon, and opens again from it.
assert.match(workspaceSource, /collapsed=\{designHealthCollapsed\} onCollapsedChange=\{setDesignHealthCollapsed\}/);
assert.match(workspaceSource, /if \(collapsed\) return collapsedStrip\(tone, ready \? '✓'/);
assert.match(workspaceSource, /className="design-health-collapse"\s*aria-expanded="true"\s*aria-label="Collapse design health"/);
assert.match(workspaceSource, /className="design-health-expand"\s*aria-expanded="false"/);
assert.match(styleSource, /\.public-coilem-shell \.design-workspace-health\.is-collapsed \{ width: 46px; min-width: 46px; \}/);
assert.match(workspaceSource, /currentGeometryWarnings\(geometry, geometryStale\)/);
assert.match(workspaceSource, /currentToothWidthAdvisory\(geometry, geometryStale\)/);
assert.match(workspaceSource, /'Bore tooth is much narrower' : 'Bore tooth is slightly narrower'/);
assert.match(workspaceSource, /Bore \$\{statorWidths\.boreToothWidthMm\.toFixed\(1\)\} mm · yoke \$\{statorWidths\.toothWidthAtYokeMm/);
assert.match(workspaceSource, /This mild taper is usually acceptable/);
assert.match(workspaceSource, /<HealthPanel[^>]*geometryStale=\{props\.geometryStale\}/);
assert.match(workspaceSource, /className=\{`panel-left public-parameter-panel/);
assert.match(workspaceSource, /const burialHealth = publicFlatIpmBurialHealth\(config\)/);
assert.match(workspaceSource, /\.\.\.\(burialHealth \? \[burialHealth\] : \[\]\)/);
assert.match(workspaceSource, /burialHealth\?\.blocking !== true/);
// A derived width at the physical limit must remain valid after display rounding;
// the setter still clamps against the unrounded geometry limit.
assert.match(workspaceSource, /NumberRow label="Bore Tooth Width".*min=\{minimumBoreToothWidthMm\}.*max=\{Number\(maximumBoreToothWidthMm\.toFixed\(1\)\)\}/);
// Inner rotors keep the 2 mm floor; outer rotors (drone stators) go to 0.5 mm.
assert.match(workspaceSource, /NumberRow label="Yoke Tooth Width".*min=\{outer \? 0\.5 : 2\}/);
assert.match(workspaceSource, /label="Outer Bridge"/);
assert.match(workspaceSource, /value=\{config\.rotor\.bridge_thickness_mm\}/);
assert.match(workspaceSource, /onChange=\{set\('rotor', 'bridge_thickness_mm', 'rotor'\)\}/);
assert.match(workspaceSource, /Minimum radial steel between the rotor outer surface and the nearest magnet-pocket corner/);
assert.match(workspaceSource, /\['Outer bridge', `\$\{config\.rotor\.bridge_thickness_mm\} mm`\]/);
assert.match(workspaceSource, /burial depth outer bridge bridge thickness magnet position/);
assert.match(workspaceSource, /Physical Slot Mouth<small>mm · calc/);
assert.match(workspaceSource, /Tooth Body Opening<small>mm · calc/);
assert.match(workspaceSource, /Slot Width at Yoke<small>mm · calc/);
// Every design shows one panel order: Tooth & Slot Geometry follows the stator, with the tooth profile as a choice.
assert.match(workspaceSource, /label="Tooth & Slot Geometry"/);
assert.match(workspaceSource, /\n\s+<ChoiceRow label="Tooth Profile"/);
assert.doesNotMatch(workspaceSource, /Advanced Geometry'|label="Yoke Thick\."/);
assert.match(workspaceSource, /label="Shoe Height"/);
assert.match(workspaceSource, /label="Shoe Overhang"/);
assert.match(workspaceSource, /statorWidths\.borePitchMm[\s\S]*?\+ toothShoeAdditionMm[\s\S]*?- boundedWidthMm/);
assert.match(workspaceSource, /set\('stator', 'slot_opening_mm', 'advanced'\)\(boreSlotOpeningMm\)/);
assert.match(dimensionsSource, /borePitchMm - boreOpeningMm \+ toothShoeAdditionMm/);
assert.match(dimensionsSource, /label: 'Bore tooth'/);
assert.match(dimensionsSource, /label: 'Yoke tooth'/);
assert.match(dimensionsSource, /label: 'Bore opening'/);
// With tooth shoes the body opening and the physical mouth are separate rows and lines.
assert.match(dimensionsSource, /label: 'Body opening'/);
assert.match(dimensionsSource, /id: 'slot-mouth',\s+label: 'Slot mouth'/);
assert.match(dimensionsSource, /const mouthMm = Math\.max\(0, s\.slot_opening_mm - 2 \* overhangMm\)/);
// Field solution: Coil colors can be turned off under Phases, as in the Geometry view.
assert.match(solvedFieldSource, /aria-pressed=\{phasesOn && showCoilColors\}/);
assert.match(solvedFieldSource, /coilColors: showCoilColors,/);
assert.match(fieldResultSource, /if \(phases\.coilColors\) \{\s+coilOutlines\.forEach/);
assert.match(dimensionsSource, /label: 'Slot at yoke'/);
assert.doesNotMatch(dimensionsSource, /label: 'Tooth width'/);
assert.match(workspaceSource, /className="param-row public-param-row public-derived-row"><span className="param-label">Coverage/);
assert.match(styleSource, /\.public-derived-row strong \{ width: 78px;[^}]*text-align: right; \}/);
assert.match(workspaceSource, /Choose a supported steel/);
assert.match(workspaceSource, /This project uses an unavailable steel/);
assert.match(workspaceSource, /Converting changes the material model and predicted results/);
assert.match(workspaceSource, />Convert project to M350-50A</);
assert.match(workspaceSource, /designErrorTitle\(error\)/);
// The heading itself, solve settings included (#19), is tested in test-design-errors.mjs.
// Every stage shows the benchmark qualification the backend computed (#20).
assert.match(workspaceSource, /function readQualification\(value: unknown\): PublicQualification \| null/);
assert.match(workspaceSource, /docs\/VALIDATION\.md#qualification-status/);
assert.match(workspaceSource, /readQualification\(geometry\?\.metadata\?\.qualification\)/);
assert.match(workspaceSource, /readQualification\(validation\?\.qualification\)/);
assert.match(workspaceSource, /readQualification\(result\.qualification\)/);
// On Results the note sits in the same centred column as the other panels (#51).
assert.match(
  styleSource,
  /\.public-report-stage > \.public-qualification-note \{\s*max-width: 1080px;\s*margin: 0 auto 14px;\s*\}/,
);
assert.equal((workspaceSource.match(/<QualificationNote qualification=/g) ?? []).length, 1, 'Results shows the qualification note');
// Solve shows the same qualification as a short tag in the Run plan header,
// with the reason, caveats and docs link in its hover/focus details (#110).
assert.match(workspaceSource, /\{validationQualification && <QualificationTag qualification=\{validationQualification\} \/>\}/);
assert.match(workspaceSource, /function QualificationTag[\s\S]*?role="note"\s*ariaLabel="Benchmark qualification"[\s\S]*?qualification\.caveats\.map[\s\S]*?How designs are qualified/);
assert.match(workspaceSource, /tone=\{qualification\.status === 'qualified' \? 'good' : 'warning'\}/);
// The live-solve bar comes from the monotonic solve-progress helper, not
// fixed placeholder widths (#53).
assert.match(appSource, /nextPublicSolveProgressBar\(previous, progress\)/);
assert.doesNotMatch(workspaceSource, /finalizing \? '28%'/);
assert.match(workspaceSource, /<span style=\{\{ width: `\$\{progressPercent\}%` \}\} \/>/);
assert.doesNotMatch(workspaceSource, /: '24%' \}\}/);
assert.match(styleSource, /\.progress-track\.is-finishing span::after/);
assert.match(appSource, /const convertProjectSteelToM350 = useCallback/);
assert.match(appSource, /stator_steel: 'M350-50A'/);
assert.match(appSource, /rotor_steel: 'M350-50A'/);
assert.match(appSource, /save a new \.coilem file to preserve the conversion/);
assert.match(workspaceSource, /public-solve-workspace\$\{resizingPanel === 'runPlan'[\s\S]*?solveViewportExpanded/);
assert.match(workspaceSource, /className="public-solve-setup-scroll"/);
assert.match(workspaceSource, /className="public-solve-footer"/);
assert.match(workspaceSource, /function ExcitationRunPlanPreview/);
assert.match(workspaceSource, /runPlanSinePath/);
assert.match(workspaceSource, /runPlanSixStepPath/);
assert.match(workspaceSource, /<ExcitationRunPlanPreview config=\{config\} currentEnabled=\{currentEnabled\} mapEnabled=\{mapEnabled\} \/>/);
assert.match(workspaceSource, /Six-step BLDC/);
assert.match(workspaceSource, /Two phases on · one phase floating · wye/);
assert.match(styleSource, /\.public-excitation-preview-plot \.phase-a/);
assert.match(styleSource, /\.public-excitation-preview-plot \.phase-b/);
assert.match(styleSource, /\.public-excitation-preview-plot \.phase-c/);
const solveFooterIndex = workspaceSource.indexOf('className="public-solve-footer"');
const runActionIndex = workspaceSource.indexOf("busy === 'solve' || busy === 'field' ? 'public-cancel-btn' : 'public-run-btn'");
const runPlanIndex = workspaceSource.indexOf('className="public-run-plan"');
assert.ok(solveFooterIndex >= 0 && runActionIndex > solveFooterIndex && runActionIndex < runPlanIndex, 'Run analysis belongs in the left solve footer');
assert.match(workspaceSource, /export type PublicWorkflowStep = 'design' \| 'solve' \| 'report'/);
// A running stator-only field can be canceled like a solve, from the run
// button. It reports in the Run plan's live card like a solve, not in a
// progress overlay over the field.
assert.match(workspaceSource, /busy === 'field' \? onCancelArmatureField/);
assert.match(workspaceSource, /'■ Cancel stator field'/);
assert.doesNotMatch(workspaceSource, /onCancelArmature=/);
assert.doesNotMatch(solvedFieldSource, /onCancelArmature|armatureProgress/);
assert.match(workspaceSource, /\(busy === 'mesh' \|\| busy === 'solve' \|\| busy === 'field'\) && <LiveSolveMonitor/);
assert.match(workspaceSource, /\{statorField \? 'Stator field extraction' : 'Live solve'\}/);
assert.match(workspaceSource, /Magnets off \(Br = 0\), solved at each rotor position for the Stator view\./);
assert.match(workspaceSource, /\{!statorField && <>[\s\S]*?label="Torque"/);
// Completed results collapse the Analysis section; the stator-only run opens it for its card and restores it after.
assert.match(workspaceSource, /if \(busy === 'field'\) \{\s*if \(analysisOpenBeforeFieldRef\.current !== null\) return;\s*analysisOpenBeforeFieldRef\.current = analysisDetailsOpen;\s*setAnalysisDetailsOpen\(true\);/);
assert.match(workspaceSource, /if \(!error\) setAnalysisDetailsOpen\(analysisOpenBeforeFieldRef\.current\);/);
assert.match(appSource, /const cancelArmatureField = async \(\) => \{[\s\S]*?armatureFieldController\.current\?\.abort\(\);[\s\S]*?await cancelPublicSolve\(\);/);
assert.match(workspaceSource, /\{ id: 'report', label: 'Results', available: resultReady \}/);
assert.match(workspaceSource, /Full results →/);
assert.doesNotMatch(workspaceSource, /\{ id: 'report', label: 'Report'/);
assert.doesNotMatch(workspaceSource, /id: 'mesh'/);
assert.match(workspaceSource, /Continue to Solve/);
assert.doesNotMatch(workspaceSource, /Continue Setup: Mesh/);
assert.match(workspaceSource, /Ready to solve/);
assert.match(workspaceSource, /Valid to solve · review design/);
assert.match(workspaceSource, /checks passed/);
assert.doesNotMatch(workspaceSource, /public-score-ring/);
assert.match(workspaceSource, /Advanced options/);
assert.match(workspaceSource, /aria-label="Electromagnetic solver"/);
assert.match(workspaceSource, /Elmer FEM/);
assert.match(workspaceSource, /elmerAvailable \? `Version \$\{elmerCapability\.solver_version/);
assert.match(workspaceSource, /&& elmerCapability\.adapter_ready/);
assert.match(workspaceSource, /Qualified Elmer 26\.2 profile/);
assert.match(workspaceSource, /magnetoCompositionAvailable=\{selectedSolver === 'magneto2d'\}/);
// #333: mesh settings re-mesh on their own, so there is no separate mesh button; with no mesh the
// run button prepares one (Regenerate after a failed attempt), then becomes Run analysis.
assert.doesNotMatch(workspaceSource, /public-prepare-mesh-btn/);
assert.match(workspaceSource, /const meshNeeded = !mesh && busy === null && !cancellingSolve;/);
assert.match(workspaceSource, /const meshActionLabel = error \? 'Regenerate mesh' : 'Prepare mesh';/);
assert.match(workspaceSource, /onClick=\{meshNeeded \? onGenerateMesh : busy === 'solve' \? onCancelSolve/);
assert.match(workspaceSource, /onClick=\{meshNeeded \? onGenerateMesh : handleStartSolve\}>\{meshNeeded \? meshActionLabel : 'Run again'\}/);
assert.match(workspaceSource, /className="results-dashboard public-report-stage"/);
assert.match(workspaceSource, /className="public-saved-run"/);
const reportStageIndex = workspaceSource.indexOf('className="results-dashboard public-report-stage"');
const savedRunPanelIndex = workspaceSource.indexOf('{savedRunPanel}', reportStageIndex);
const reportMetricsIndex = workspaceSource.indexOf('<ResultSummary', reportStageIndex);
assert.ok(
  savedRunPanelIndex > reportStageIndex && savedRunPanelIndex < reportMetricsIndex,
  'Saved locally panel belongs directly beneath the This run header controls',
);
assert.match(workspaceSource, />Download PDF</);
assert.match(workspaceSource, />Download CSV</);
assert.match(workspaceSource, />Open result folder</);
assert.match(workspaceSource, />Save replayable run package</);
assert.match(workspaceSource, /new Date\(result\.saved_run\.completed_at\)/);
// Results summary (#99 part B): a slim saved bar with Download PDF and a More
// menu, a chip for qualified designs (other statuses keep the full note), and
// the summary in place of the equal-weight tile grid.
assert.match(workspaceSource, /aria-expanded=\{moreActionsOpen\}/);
assert.match(workspaceSource, /role="group" aria-label="More run actions"/);
assert.match(workspaceSource, /reportQualification && !qualificationChip && <QualificationNote/);
// The chip stays the Results page's "Benchmark qualification" note (#20), with its reason for screen readers.
assert.match(workspaceSource, /<span role="note" aria-label="Benchmark qualification">\s*<a className="public-qualification-chip"/);
assert.doesNotMatch(workspaceSource, /className="metric-grid wide"/);
assert.match(resultSummarySource, /aria-label="Operating point"/);
// Run settings sit above the results as one collapsed line; expanding shows
// every setting, and the footer keeps only timings (#110).
assert.match(resultSummarySource, /<details className="public-run-settings">\s*<summary>[\s\S]*?aria-label="Operating point"[\s\S]*?<\/summary>\s*<dl className="public-report-provenance">/);
assert.ok(resultSummarySource.indexOf('public-run-settings') < resultSummarySource.indexOf('public-result-headline'), 'Run settings come before the headline results');
assert.doesNotMatch(workspaceSource, /<div className="public-report-provenance">/);
assert.match(workspaceSource, /\{ label: 'Requested linear solver', value: requestedLinearSolver \}/);
assert.doesNotMatch(resultSummarySource, /rotor positions`,\s*`\$\{solverLabel\}/);
// One winding's voltage: line-to-neutral in a wye, line-to-line in a delta, which has no neutral.
assert.match(resultSummarySource, /Fundamental, rms \{backEmfBasis\(connection\)\} at/);
assert.doesNotMatch(resultSummarySource, /rms line-to-neutral at/);
// The Back EMF card also reads phase and line-to-line as rms and peak.
assert.match(resultSummarySource, /const connection = runConnection\(result\);/);
assert.match(resultSummarySource, /backEmfReadings\(result\.back_emf_waveform, summary\.back_emf_fundamental_V, connection\)/);
assert.match(resultSummarySource, /<table\s+className="public-emf-readings"/);
assert.match(resultSummarySource, /<th scope="col">rms<\/th><th scope="col">peak<\/th><\/tr>/);
// The Back EMF chart's legend reads each trace as the chosen rms or peak.
assert.doesNotMatch(workspaceSource, /measure: 'pk-pk'/);
assert.match(workspaceSource, /aria-label="Back EMF reading"/);
assert.match(workspaceSource, /waveformMeasure\(result\.back_emf_waveform\.electrical_angle_deg, item\.values, backEmfMeasure\)/);
assert.match(workspaceSource, /series=\{backEmfSeries\(\[\{ label: 'Phase A'/);
assert.match(workspaceSource, /series=\{backEmfSeries\(\[\{ label: 'Vab · line-line'/);
assert.match(resultSummarySource, /Torque × speed, before losses/);
assert.match(resultSummarySource, /<MotorConstants summary=\{summary\} connection=\{connection\} variant="report" \/>/);
// Kt and Ke show once each in datasheet units, with the stored SI value as a hover hint.
assert.doesNotMatch(motorConstantsComponentSource, /rowSpan=\{2\}/);
assert.match(motorConstantsComponentSource, /<td className="motor-constants-value" title=\{item\.siHint\}>/);
assert.match(motorConstantsComponentSource, /<Value item=\{view\.kt\} \/>/);
assert.match(motorConstantsComponentSource, /<Value item=\{view\.ke\} \/>/);
assert.match(motorConstantsComponentSource, /<Value item=\{view\.km\} \/>/);
assert.match(styleSource, /\.motor-constants-si-hint \{ border-bottom: 1px dashed/);
assert.match(resultSummarySource, /saturationKneeRangeT\(materials, config\.materials\.stator_steel\)/);
assert.match(workspaceSource, />Open project</);
assert.match(workspaceSource, />Rerun settings</);
assert.match(workspaceSource, />Compare runs</);
assert.match(workspaceSource, /PublicRunComparison/);
assert.match(workspaceSource, /elmerCapability\.feature_enabled && <ParameterSectionBlock id="solver" label="Solver"/);
assert.match(workspaceSource, /aria-label="Previous runs"/);
// Previous runs is the list of saved runs and nothing else; comparing runs is done in Results.
assert.match(workspaceSource, /Every analysis saved on this computer, newest first\. Click a run to open its results\./);
assert.match(workspaceSource, /<PublicRunHistory\s+onOpenRun/);
assert.doesNotMatch(workspaceSource, /<PublicRunComparison\s+manageRuns/);
assert.doesNotMatch(runHistorySource, /PublicRunComparison/);
assert.doesNotMatch(runComparisonSource, /deletePublicRun|manageRuns/);
// The list is in view at once, not inside a section that has to be opened.
assert.doesNotMatch(runHistorySource, /<details/);
// An earlier run's stored result opens from Previous runs, its playback drawn from its frames.
assert.match(runHistorySource, /const canOpen = Boolean\(onOpenRun\) && record\.status === 'complete';/);
assert.match(runHistorySource, /canOpen && <button [^\n]*>\{isOpening \? 'Loading…' : 'Open results'\}<\/button>/);
// The dialog stays, saying it is loading, until the stored result can be shown.
assert.match(workspaceSource, /if \(problem === null\) setRunHistoryOpen\(false\);/);
assert.match(runHistorySource, /Loading the \{runName\(opening\)\} run of \{runClock\(opening\)\}…/);
// A run deleted there leaves an open comparison too.
assert.match(runHistorySource, /window\.dispatchEvent\(new Event\(RUNS_CHANGED_EVENT\)\)/);
assert.match(runComparisonSource, /window\.addEventListener\(RUNS_CHANGED_EVENT, listAgain\)/);
assert.match(workspaceSource, /onOpenRunResults=\{props\.onOpenRunResults\}/);
// The caller waits on it: the promise says when the stored result is shown, or why it is not.
assert.match(appSource, /onOpenRunResults=\{\(savedRun\) => restoreSavedRun\(savedRun, 'results'\)\}/);
// Opening saved results queues setResult(null) and the stored result in one
// React batch, so the clearing effect never runs: the reset itself must drop
// the previous run's stator-only field (review on #215).
assert.match(appSource, /const resetComputedState = useCallback\(\(\) => \{[\s\S]*?setResult\(null\);\s*clearArmatureField\(\);[\s\S]*?\}, \[clearArmatureField\]\);/);
assert.match(appSource, /const clearArmatureField = useCallback\(\(\) => \{[\s\S]*?armatureFieldController\.current\?\.abort\(\);[\s\S]*?setArmatureField\(null\);/);
assert.match(workspaceSource, /Manage previous runs/);
assert.match(workspaceSource, /needsRunStorageRecovery\(props\.error\)/);
assert.match(runHistorySource, /aria-label="Saved runs"/);
assert.match(runHistorySource, /Saved results stay on this computer and are never removed automatically/);
// Field playback is the one part older runs give up (#212); the dialog says so and marks them.
assert.match(runHistorySource, /kept for each design&apos;s newest \{storage\.field_playback_keep_latest_per_project\} runs/);
assert.match(runHistorySource, /record\.field_playback_removed_at \? <small>playback removed<\/small> : null/);
assert.match(runHistorySource, /Storage is full\. Delete a run below to make room for the next analysis\./);
assert.match(runHistorySource, /Delete permanently/);
assert.match(runHistorySource, /record\.status === 'running'/);
assert.match(apiSource, /export function deletePublicRun/);
assert.match(apiSource, /confirm_run_id: runId/);
assert.match(styleSource, /\.run-history-meter/);
// #348: each mesh count says which mesh it counts, and the Solve time card names the map's own time.
assert.match(workspaceSource, /label: 'Mesh elements, first position'/);
assert.match(workspaceSource, /The mesh prepared for the starting rotor position\. Each position is meshed again/);
assert.match(workspaceSource, /mapSeconds=\{result\.torque_speed_analysis && result\.solve_metadata\.time_breakdown/);
const solveTimeCardSource = await readFile(path.join(frontendRoot, 'src/public/SolveTimeCard.tsx'), 'utf8');
assert.match(solveTimeCardSource, /This breakdown is the operating-point solve\. The torque–speed map took a further \{map\}/);
assert.match(workspaceSource, /aria-label="Example designs"/);
assert.match(workspaceSource, /examplesByLayout\(publicExampleOptions\(experimentalRotors, 'motor'\)\)\.map/);
// New magnet and slot shapes stay hidden unless the backend runs with COILEM_EXPERIMENTAL_SHAPES=1.
assert.match(appSource, /slotShapes: \(capabilities as PublicJson\)\.experimental_slot_shapes === true/);
assert.match(appSource, /surfaceMagnets: \(capabilities as PublicJson\)\.experimental_surface_magnets === true/);
// The Triangle stator mesher is offered only where the backend reports the optional package.
assert.match(appSource, /triangleMesher: \(capabilities as PublicJson\)\.triangle_mesher === true/);
// It is one choice of the single Mesher picker, next to MagnetoMesh.
assert.match(workspaceSource, /const triangleOffered = Boolean\(\(config\.topology === 'SPM' && !config\.geometry_reference && selectedSolver !== 'elmer' && experimentalRotors\?\.triangleMesher\) \|\| triangleStator\);/);
assert.match(workspaceSource, /\.\.\.\(triangleOffered \? \[\{ value: 'triangle' as const, label: 'Triangle \(experimental\)'/);
assert.equal(workspaceSource.split('id="public-mesher-label"').length - 1, 1);
assert.doesNotMatch(workspaceSource, /aria-label="Stator mesher"/);
assert.match(workspaceSource, /experimentalRotors\?\.slotShapes && \(\s*<div className="surface-choices slot-choices" role="group" aria-label="Slot shape">/);
assert.match(workspaceSource, /experimentalRotors\?\.surfaceMagnets && \(\s*<div className="surface-choices" role="group" aria-label="Surface magnet shape">/);
assert.equal((workspaceSource.match(/aria-label="Slot shape"/g) ?? []).length, 1);
assert.equal((workspaceSource.match(/aria-label="Surface magnet shape"/g) ?? []).length, 1);

// Each group lists inrunners and outrunners side by side (test-example-layouts checks the declarations).
assert.match(exampleDesignsSource, /export function examplesByLayout/);
assert.match(workspaceSource, /className="public-project-example-layout-label" role="presentation">\{group\.label\}/);
assert.match(styleSource, /\.public-project-examples-menu \.public-project-example-layouts \{[^}]*grid-auto-flow: column;/);
// Hardware-validated motors get their own group, shown only when one is available to this launch.
assert.match(workspaceSource, /publicExampleOptions\(experimentalRotors, 'benchmark'\)\.length > 0/);
assert.match(workspaceSource, />Benchmarks</);
// Benchmarks are experimental for now: every entry carries a yellow Experimental tag.
assert.match(workspaceSource, /examplesByLayout\(publicExampleOptions\(experimentalRotors, 'benchmark'\)\)\.map\(\(group\) => \([\s\S]*?group\.options\.map\(\(example\) => \([\s\S]*?<strong>\{example\.label\}<span className=\"public-example-experimental-tag\">Experimental<\/span><\/strong>/);
assert.match(styleSource, /\.public-project-examples-menu \.public-example-experimental-tag \{[^}]*color: #fbbf24;/);
// A motor example whose design is experimental carries the same tag (tests/test_example_qualification_tags.py checks which).
assert.match(workspaceSource, /examplesByLayout\(publicExampleOptions\(experimentalRotors, 'motor'\)\)\.map\(\(group\) => \([\s\S]*?group\.options\.map\(\(example\) => \([\s\S]*?<strong>\{example\.label\}\{example\.experimentalDesign && <span className="public-example-experimental-tag">Experimental<\/span>\}<\/strong>/);
assert.match(exampleDesignsSource, /id: 'spm-outrunner-14p12s',[^}]*experimentalDesign: true/);
assert.match(exampleDesignsSource, /Boolean\(option\.benchmark\) === \(group === 'benchmark'\)/);
assert.match(exampleDesignsSource, /id: 'ornl-prius-2004-holem50',[\s\S]*?experimental: true,[\s\S]*?benchmark: true/);
assert.match(workspaceSource, /public-project-submenu-trigger/);
assert.match(workspaceSource, />Motor examples</);
assert.match(workspaceSource, />Field examples</);
assert.match(workspaceSource, /onOpenHalbach/);
if (topBarSource !== null) {
  assert.match(topBarSource, /onOpenHalbach/);
  assert.match(topBarSource, /Halbach array/);
  assert.match(topBarSource, /Field design/);
}
assert.match(appSource, /createPublicExampleDesign\(exampleId\)/);
assert.match(exampleDesignsSource, /id: 'spm-8p12s'/);
assert.match(exampleDesignsSource, /id: 'ipm-10p-v-shape-medium'/);
assert.match(exampleDesignsSource, /id: 'ipm-14p-flat-buried-large'/);
assert.match(exampleDesignsSource, /id: 'spm-24p-small'/);
assert.match(styleSource, /\.public-project-examples-menu/);
for (const fixtureName of [
  'validation_ipm_10p_v_shape_medium.openem',
  'validation_ipm_14p_flat_buried_large.openem',
  'validation_spm_24p_small.openem',
]) {
  const bundledFixture = JSON.parse(await readFile(path.join(frontendRoot, 'src/public/examples', fixtureName), 'utf8'));
  const referenceFixture = JSON.parse(await readFile(path.join(frontendRoot, '../references/benchmark_configs', fixtureName), 'utf8'));
  // The reference file keeps the mesher it was measured with. The app's copy names the one the app uses.
  assert.equal(bundledFixture.solve_params.mesher, 'magnetomesh', fixtureName);
  referenceFixture.solve_params.mesher = 'magnetomesh';
  assert.deepEqual(bundledFixture, referenceFixture, `${fixtureName} public copy must match the validation fixture`);
}
assert.match(runComparisonSource, /run\.status === 'complete' && isMagneto2dRun\(run\)/);
assert.match(runComparisonSource, /listPublicRuns/);
assert.match(runComparisonSource, /if \(!records\.length\) return/);
assert.match(runComparisonSource, /return changed \? next : previous/);


assert.match(runComparisonSource, /metric\.deltaUnit \|\| metric\.unit/);




assert.match(runComparisonSource, /Three-phase back EMF comparison/);



assert.match(runComparisonSource, /shared positions/);
// Recorded run details share the input table; the Compare browser flow checks the rows.


assert.match(runComparisonSource, /toggleableSeries/);
assert.match(runComparisonSource, /hiddenSeriesKeys=\{hiddenSeriesKeys\}/);
assert.match(runComparisonSource, /Descriptive run comparison/);
assert.match(runComparisonSource, /not a solver-validation verdict/);
assert.match(runComparisonSource, /aria-label="Run comparison metric differences"/);
assert.doesNotMatch(runComparisonSource, /Solver parity/);
assert.doesNotMatch(runComparisonSource, /Elmer/);
assert.match(waveformSource, /item\.angles \|\| angles/);
assert.match(waveformSource, /pathFor\(item\.angles, item\.values\)/);
assert.match(waveformSource, /aria-pressed=\{visible\}/);
// Legend hide-all/recovery is exercised by the Compare browser flow.
assert.match(waveformSource, /samplingLabel \|\|/);
assert.match(waveformSource, /periodicAxisEnd/);
assert.match(waveformSource, /inferredEnd - 360/);
// The angle axis is labelled at regular steps, 45° over a full cycle.
assert.match(waveformSource, /const angleTicks = electricalAngleTicks\(minX, axisMaxX\)/);
assert.match(waveformSource, /angleTicks\.map\(\(tick\) => \(\s*<text key=\{tick\} x=\{x\(tick\)\}[^>]*>\{formatElectricalAngleTick\(tick\)\}/);
assert.match(waveformSource, /angleTicks\.map\(\(tick\) => \(\s*<line key=\{tick\} x1=\{x\(tick\)\}[^>]*className="chart-grid"/);
assert.match(bldcChartSource, /electricalAngleTicks\(0, 360\)\.map\(\(tick\) => \(\{ tick, x: margin\.left \+ tick \/ 360 \* plotWidth \}\)\)/,
  'six-step ticks use their own scale: x() wraps 360° back to the left edge');
assert.match(waveformSource, /strokeDasharray=\{item\.dashArray\}/);
assert.match(waveformSource, /const renderedSeries = \[\.\.\.plottedSeries\]\.sort/);
assert.match(waveformSource, /renderedSeries\.map/);
assert.match(waveformSource, /chart-label chart-unit-label/);
assert.match(waveformSource, /x=\{margin\.left\} y="12"/);
assert.match(waveformSource, /public-waveform-legend-row/);
assert.match(waveformSource, /group\.entries\.map/);
assert.match(styleSource, /\.public-waveform-legend button\[aria-pressed="false"\]/);
assert.match(styleSource, /\.public-waveform-legend-row \{ display: grid;/);
// Click-to-read plot values (#54): a click, tap or arrow key selects the nearest
// solved position of the shown series and lists their stored values.
assert.match(waveformSource, /const readoutSeries: WaveformReadoutSeries\[\] = plottedSeries\.map/,
  'the readout lists only shown series, so legend-hidden series are left out');
assert.match(waveformSource, /useWaveformReadout\(\{\s*angles: waveformReadoutAngles\(readoutSeries\)/);
assert.match(waveformSource, /waveformReadoutValues\(readoutSeries, readout\.shownAngle\)/);
assert.match(waveformSource, /<WaveformReadoutBar/);
assert.match(waveformSource, /<WaveformReadoutMarker/);
assert.match(waveformSource, /className="public-waveform-plot"[^>]*\{\.\.\.readout\.plotProps\}/);
assert.match(waveformSource, /<svg ref=\{readout\.svgRef\}/);
// Multi-run baseline/readout and phase behavior are exercised in the browser workflows.
assert.match(runComparisonSource, /readoutDifferences=\{differencesFor\(torqueSeries\)\}/);
assert.match(runComparisonSource, /groupLabel: `\$\{run.label\}/);
assert.doesNotMatch(runComparisonSource, /label="Three-phase back EMF comparison"[^\n]*readoutDifference/);
assert.match(bldcChartSource, /\.\.\.\(showTorque \? \[\{ key: 'torque', label: 'Torque'/);
assert.match(bldcChartSource, /\.\.\.\(showPhaseCurrents\s*\? \[phaseA, phaseB, phaseC\]\.map/);
assert.match(bldcChartSource, /angleNote=\{readout\.shownAngle === null \? undefined : `sector S\$\{sectorOf\(readout\.shownAngle\) \+ 1\}`\}/);
// #345: sector bands, the readout and the data table follow the recorded conducting pairs.
assert.match(bldcChartSource, /recordedSectorSegments\(plotAngles, phaseA, phaseB, phaseC, angleSector, cycleComplete\)/);
assert.match(bldcChartSource, /<td>S\{sampleSector\(index\) \+ 1\}<\/td>/);
assert.match(bldcChartSource, /<svg ref=\{readout\.svgRef\}/);
assert.match(waveformReadoutSource, /getScreenCTM\(\)/, 'the click maps through the SVG transform, so letterboxing cannot shift it');
assert.match(waveformReadoutSource, /event\.pointerType !== 'mouse'/, 'only a mouse hover previews; touch selects on tap');
assert.match(waveformReadoutSource, /index === selectedIndex \? null : angles\[index\]/, 'clicking the selected point again clears it');
assert.match(waveformReadoutSource, /event\.key === 'Escape'/);
assert.match(waveformReadoutSource, /setSelectedAngle\(\(previous\) => \{\s*const next = steppedWaveformReadoutIndex\(snapped\(previous\), angles\.length, event\.key\)/, 'keys step from the latest selection');
assert.match(waveformReadoutSource, /document\.addEventListener\('pointerdown', clearOutside\)/, 'clicking outside the chart clears it');
assert.match(waveformReadoutSource, /tabIndex: 0/);
assert.match(waveformReadoutSource, /role="status" aria-live="polite"/);
assert.match(waveformReadoutSource, /formatWaveformReadoutValue\(item\.value, item\.unit\)/);
assert.match(waveformReadoutSource, /'not solved at this angle'/);
assert.match(styleSource, /\.public-waveform-plot:focus-visible \{/);
// The Solve tab's waveform plots read a hovered position with the same readout.
assert.match(workspaceSource, /const readout = useWaveformReadout\(\{\s*angles: waveformReadoutAngles\(readoutSeries\),/);
assert.match(workspaceSource, /className="public-waveform-plot public-live-chart-plot"\s*role="group"\s*aria-label=\{`\$\{label\} plot`\}[\s\S]{0,240}?\{\.\.\.readout\.plotProps\}\s*>\s*<svg ref=\{readout\.svgRef\}/);
assert.match(workspaceSource, /<WaveformReadoutMarker\s+x=\{x\(shownAngle\)\}/);
assert.match(waveformReadoutSource, /closest\('\.chart-shell, \.public-live-chart'\)/);
assert.match(styleSource, /\.public-live-chart \.public-waveform-marker line \{ stroke: var\(--text-secondary\); stroke-width: 1; \}/);
// Element quality is one line: the title, then the gate result and any weak count.
assert.match(workspaceSource, /<span className="public-section-kicker">Element quality<\/span>\s*<strong className=\{qualityPasses \? 'is-pass' : 'is-fail'\}>/);
assert.match(workspaceSource, /`\$\{qualityPasses \? 'Passed' : 'Failed'\} · \$\{weakElementCount\.toLocaleString\(\)\} weak`/);
assert.doesNotMatch(workspaceSource, /No weak elements'|public-mesh-quality-meta/);
assert.match(styleSource, /\.public-mesh-quality-heading strong \{[^}]*white-space: nowrap;/);
assert.match(styleSource, /\.public-waveform-marker \{ pointer-events: none; \}/);
assert.match(styleSource, /\.public-waveform-marker\.is-preview line \{ stroke-dasharray/);
assert.match(styleSource, /\.public-waveform-readout \{ display: flex;/);
// The open design menu stacks above the motor view's toolbars: the top bar's
// own stacking context is lifted while the menu is open.
assert.match(workspaceSource, /\$\{designMenuOpen \? ' is-menu-open' : ''\}/);
assert.match(styleSource, /\.public-coilem-shell \.public-coilem-topbar\.is-menu-open \{ z-index: 100; \}/);
for (const [selector, zIndex] of [['.public-solve-view-switch', 30], ['.public-dock-strip', 40], ['.public-field-dock', 11]]) {
  const rule = styleSource.match(new RegExp(`${selector.replace(/[.]/g, '\\.')} \\{[^}]*z-index: (\\d+)`));
  assert.ok(rule && Number(rule[1]) === zIndex && Number(rule[1]) < 100, `${selector} stays below the open design menu`);
}
assert.doesNotMatch(runComparisonSource, /pdf-compare/);
assert.match(apiSource, /report\.\$\{exportKind\}/);
assert.match(apiSource, /package\.zip/);
assert.match(appSource, /requires explicit new solve|explicitly start a new analysis/);
assert.match(apiSource, /\/runs\/\$\{encodeURIComponent\(projectSlug\)\}/);
assert.match(workspaceSource, /aria-label="Motor view mode"/);
assert.match(workspaceSource, /PublicMotor3D/);
assert.match(workspaceSource, /window\.requestAnimationFrame\(animate\)/);
assert.match(workspaceSource, /DESIGN_INTRO_DURATION_MS/);
assert.match(workspaceSource, /DESIGN_INTRO_CROSSFADE_START/);
assert.match(workspaceSource, /introCameraProgress/);
assert.match(workspaceSource, /public-design-intro-status/);
assert.match(workspaceSource, /finishDesignIntro\('3d'\)/);
assert.match(workspaceSource, /aria-label="Exploded view amount"/);
assert.match(workspaceSource, /setExplodedAmount/);
assert.match(motorThreeSource, /RoomEnvironment/);
assert.match(motorThreeSource, /MeshPhysicalMaterial/);
assert.match(motorThreeSource, /teethGroup/);
assert.match(motorThreeSource, /deriveStatorSectionWidths\(config\)/);
assert.match(motorThreeSource, /statorWidths\.boreToothWidthMm/);
assert.match(motorThreeSource, /statorWidths\.toothWidthAtYokeMm/);
assert.match(motorThreeSource, /function shoedToothShape/);
assert.match(motorThreeSource, /config\.stator\.tooth_shoe_enabled/);
assert.match(motorThreeSource, /statorWidths\.boreToothWidthMm - 2 \* shoeOverhang/);
assert.match(motorThreeSource, /coilBoreRadius = shoulderRadius/);
assert.match(motorThreeSource, /coilToothHalfInner = shoulderHalf/);
assert.match(motorThreeSource, /toothShape = taperedToothShape/);
assert.match(motorThreeSource, /registerRadialExplosion/);
assert.match(motorThreeSource, /displayedExplosion/);
assert.match(motorThreeSource, /crossSectionCameraPosition/);
const rotorFaceTextureBlock = motorThreeSource.match(/function makeRotorFaceTexture[\s\S]*?\n}/)?.[0] ?? '';
assert.match(rotorFaceTextureBlock, /const gridStep = 24/);
assert.match(rotorFaceTextureBlock, /context\.moveTo\(position, 0\)/);
assert.match(rotorFaceTextureBlock, /context\.moveTo\(0, position\)/);
assert.doesNotMatch(rotorFaceTextureBlock, /context\.arc\(/);
assert.match(motorThreeSource, /\[materials\.rotor, materials\.rotorFace, materials\.rotorFace\]/);
assert.match(motorThreeSource, /let fullExplosionAutoFitApplied = false/);
assert.match(motorThreeSource, /normalized > 0\.92 && !fullExplosionAutoFitApplied/);
assert.match(motorThreeSource, /fullExplosionAutoFitApplied = true/);
// What turns with the rotor is named in meshRotorSide.ts; the canvas asks it, per region and per mesh element.
assert.match(await readFile(path.join(frontendRoot, 'src/public/meshRotorSide.ts'), 'utf8'), /inter_pole_air\|ipm_pocket/);
assert.match(motorCanvasSource, /return isRotorRegionName\(regionType\)/);
assert.match(motorCanvasSource, /const rotorElements = meshRotorElements\(data\)/);
assert.match(motorCanvasSource, /export type PublicMagnetPolarityView = 'dominant' \| 'split'/);
assert.match(motorCanvasSource, /magnetPolarityView === 'split'/);
// The 2D canvas always colours a magnet by the pole facing the airgap; the
// Pole / Split choice is gone from the dock.
assert.doesNotMatch(workspaceSource, /Magnet polarity display|'Split view'|setMagnetPolarityView/);
assert.match(workspaceSource, /public-winding-key/);
assert.match(workspaceSource, /⊙ out · ⊗ in/);
// The Design canvas plays its 3D-to-2D intro when a motor is opened, and
// resumes the view that was left when coming back from Solve or Results.
assert.match(workspaceSource, /const \[resumeDesignView\] = useState\(\(\) => designIntroEnabled && designViewMemory\.introPlayed\)/);
assert.match(workspaceSource, /resumeDesignView \? designViewMemory\.view as PublicViewportMode : '3d'/);
assert.match(workspaceSource, /resumeDesignView \? designViewMemory\.layer as PublicCanvasLayer : 'none'/);
assert.equal((appSource.match(/^    resetDesignViewMemory\(\);$/gm) ?? []).length, 5);
// Preparing a mesh no longer raises a notice; the mesh view itself shows it.
assert.doesNotMatch(appSource, /mesh prepared\. Inspect it here|plan ready with a/);
assert.doesNotMatch(workspaceSource, /setCanvasLayer\('dimensions'\)/);
assert.match(workspaceSource, /config\.topology === 'SPM'/);
assert.match(motorCanvasSource, /computeSpmMagnetPolarityHalves/);
assert.match(motorCanvasSource, /isSpmMagnet \|\| isVShapeMagnet/);
assert.match(motorThreeSource, /function vShapeMagnetPlacement/);
assert.match(motorThreeSource, /for \(const sideSign of \[1, -1\] as const\)/);
assert.match(motorThreeSource, /placement\.effectiveLengthMm/);
assert.match(motorThreeSource, /magnetUnit\.rotation\.z = placement\.axisAngleRad/);
assert.match(motorThreeSource, /publicFlatIpmMagnetCenterRadiusMm\(config\)/);
assert.doesNotMatch(motorThreeSource, /rotorRadius \* 0\.67/);
assert.match(motorThreeSource, /DEFAULT_HIDDEN_PARTS[^;]*\['endcaps'\]/);
assert.doesNotMatch(motorThreeSource, /id: 'opposite-poles', label: 'Opposite poles'/);
assert.match(motorThreeSource, /id: 'airgap', label: 'Air gap'/);
assert.match(motorThreeSource, /airgap: \[airgap\]/);
assert.ok(
  [
    "id: 'endcaps'",
    "id: 'stator'",
    "id: 'windings'",
    "id: 'airgap'",
    "id: 'magnets'",
    "id: 'rotor'",
    "id: 'bearings'",
    "id: 'shaft'",
  ].every((token, index, order) => (
    index === 0 || motorThreeSource.indexOf(order[index - 1]) < motorThreeSource.indexOf(token)
  )),
  '3D part toggles must run from the outer housing on the left to the inner rotor on the right',
);
assert.doesNotMatch(motorThreeSource, /oppositePoleBodies|hidden\.has\('opposite-poles'\)/);
assert.match(motorThreeSource, /bearings: \[driveBearingGroup, rearBearingGroup\]/);
assert.match(motorThreeSource, /shaft: \[shaftGroup\]/);
assert.match(motorThreeSource, /interface BearingAnimationRig extends HousingBuild/);
assert.match(motorThreeSource, /outerRace\.name = 'bearing-outer-race-fixed'/);
assert.match(motorThreeSource, /bearing\.innerRace\.rotation\.z = shaftAngle/);
assert.match(motorThreeSource, /bearing\.cage\.rotation\.z = shaftAngle \* bearing\.cageRatio/);
assert.match(motorThreeSource, /ballSpinner\.rotation\.z = -shaftAngle \* bearing\.ballRollRatio/);
assert.match(motorThreeSource, /syncBearingKinematics\(bearingRigs, rotorGroup\.rotation\.z\)/);
// Each 3D magnet is one piece in the colour of the pole it presents to the
// stator; the radial split into two pole halves is gone from this view.
assert.match(motorThreeSource, /sectorShape\(magnetInnerRadius, magnetOuterRadius, magnetHalfSpan\)/);
assert.doesNotMatch(motorThreeSource, /magnetSplitRadius|oppositeHalf|oppositeNorth|oppositeSouth/);
assert.match(motorThreeSource, /lerp\(new THREE\.Color\(0x8d939c\), 0\.22\)/);
assert.doesNotMatch(motorThreeSource, /new THREE\.PlaneGeometry\(\s*placement\.effectiveLengthMm/);
assert.match(motorThreeSource, /side: THREE\.BackSide/);
assert.match(motorThreeSource, /const pocketsGroup = new THREE\.Group\(\)/);
assert.match(motorThreeSource, /rotorCoreGroup\.add\(pocketsGroup\)/);
assert.match(motorThreeSource, /const magnetAxialDepth = stackDepth \* 0\.92/);
assert.match(motorThreeSource, /const pocketAxialDepth = stackDepth \* 0\.98/);
assert.match(motorThreeSource, /placement\.effectiveLengthMm \+ pocketClearance \* 2/);
assert.match(motorThreeSource, /magnetDepth \+ pocketClearance \* 2/);
assert.match(motorThreeSource, /pocketsGroup\.add\(pocket\)/);
assert.match(motorThreeSource, /Lamination cavity and insertion clearance around the buried magnet/);
assert.match(motorThreeSource, /const airgapGeometry = outerRotor\s+\? annulusGeometry\([\s\S]*?: annulusGeometry\(/);
// Outer rotors get the parametric build too (stator teeth pointing out, wound
// coils, rotor ring and magnets on its inner face); only published references
// extrude their preview regions.
assert.match(motorThreeSource, /return props\.config\.geometry_reference\s+\? <ReferenceMotor3D \{\.\.\.props\} \/> : <ParametricMotor3D \{\.\.\.props\} \/>;/);
assert.match(motorThreeSource, /const magnetSeatRadius = outerRotor \?/);
// An outer rotor's can is closed by a spoked bell that turns the shaft and can
// be hidden independently; a fixed tube in the stator hub holds the bearings.
assert.match(motorThreeSource, /function buildRotorBell\(/);
assert.match(motorThreeSource, /rotorBellGroup\.add\(bell\.group\)/);
assert.match(motorThreeSource, /label: 'Stator hub · bearing tube'/);
// A robot-joint motor opens on its open face, as the landing page draws it; the
// cover, housing, shaft and bearings are there to add.
assert.match(motorThreeSource, /const JOINT_HIDDEN_PARTS: readonly HideablePartId\[\] = \['endcaps', 'rotorBell', 'shaft', 'bearings', 'airgap'\]/);
// The landing motor sways on the side Design opens on, which is at 33 degrees.
assert.match(landingThreeSource, /const IDLE_SWAY_MIN_RAD = THREE\.MathUtils\.degToRad\(12\);\nconst IDLE_SWAY_MAX_RAD = THREE\.MathUtils\.degToRad\(50\);/);
// A narrow view draws the wide joint motor smaller, so its rim is not cut off.
assert.match(motorThreeSource, /camera\.zoom = jointMotor \? Math\.min\(1, camera\.aspect\) : 1;/);
assert.match(motorThreeSource, /\? \['endcaps', 'rotorBell', 'shaft', 'bearings', 'rotor', 'magnets', 'airgap', 'windings', 'stator'\]/);
assert.doesNotMatch(motorThreeSource, /new THREE\.TorusGeometry/);
assert.match(motorThreeSource, /statorGroup\.position\.z = -4\.25 \* station/);
assert.match(motorThreeSource, /windingsGroup\.position\.z = -2\.75 \* station/);
assert.match(motorThreeSource, /airgap\.position\.z = -1\.25 \* station/);
assert.match(motorThreeSource, /magnetsGroup\.position\.z = 1\.25 \* station/);
assert.match(motorThreeSource, /rotorCoreGroup\.position\.z = 2\.55 \* station/);
assert.match(motorThreeSource, /const station = stackDepth \* 1\.12 \* eased/);
const easedExplosionAt70Percent = 0.7 * 0.7 * (3 - 2 * 0.7);
const airgapToMagnetCentersAt70Percent = (1.25 - -1.25) * 1.12 * easedExplosionAt70Percent;
const airgapAndMagnetHalfDepths = (0.96 + 0.82) / 2;
assert.ok(
  airgapToMagnetCentersAt70Percent - airgapAndMagnetHalfDepths >= 1.2,
  'air gap and magnets must have at least 120% stack-depth clearance by 70% explode',
);
assert.match(styleSource, /public-viewport-stage-3d/);
assert.match(styleSource, /public-design-intro-status/);
assert.match(workspaceSource, /<MaterialAssignmentStrip/);
assert.match(workspaceSource, /<MaterialBehaviorView/);
assert.match(workspaceSource, /'assignment', 'Assignment'/);
assert.match(workspaceSource, /'behavior', 'Behavior'/);
assert.match(workspaceSource, /const showPlayback = mode === 'geometry'[\s\S]*viewportMode === '2d' \|\| viewportMode === '3d'/);
assert.match(workspaceSource, /showPlayback && \(\s*<span className="vc-group public-preview-transport" role="group" aria-label="Rotor preview">/);
// The rotor preview uses the field playback's transport, and the winding
// legend sits in the canvas corner like the field view's legends.
assert.match(workspaceSource, /<button type="button" className="public-field-transport-play" aria-label=\{isAnimating \? 'Pause preview' : 'Play preview'\}/);
assert.match(workspaceSource, /<RpmField\s+value=\{animationRpm\}\s+min=\{0\.1\}\s+max=\{100\}\s+label="Speed"\s+ariaLabel="Preview speed \(RPM\)"/);
// Phases only means something while the rotor turns, so it is a toggle beside the
// preview speed (2D only), not one of the label overlays.
assert.match(workspaceSource, /\['windings', 'Winding', 'winding labels \(A\+, A-\)'\],\s*\] as Array<\[keyof PublicCanvasOverlays, string, string\]>\)/);
assert.doesNotMatch(workspaceSource, /\['phases', 'Phases'\]/);
assert.match(workspaceSource, /aria-label="Display toggles">[\s\S]{0,700}?\{mode === 'geometry' && \(\s*<button\s*type="button"\s*className="public-dock-toggle"\s*aria-pressed=\{canvasLayer === 'phases'\}/);
assert.match(workspaceSource, /if \(canvasLayer !== 'phases'\) setShowCoilColors\(true\);\s*setCanvasLayer\(\(current\) => \(current === 'phases' \? 'none' : 'phases'\)\);\s*\}\}\s*>\s*Phases\s*<\/button>/);
// Slots and Winding are labels only, each on or off by itself, whatever colours the coils.
assert.match(motorCanvasSource, /const badgeKinds = \(\['slots', 'windings'\] as const\)\.filter\(\(kind\) => overlays\[kind\]\);/);
assert.match(motorCanvasSource, /if \(overlays\.teeth\) \{/);
assert.doesNotMatch(motorCanvasSource, /layer === 'windings' \|\| layer === 'phases'\) \{\n    context\.textAlign/);
// Phases: the motor moves right, smaller, beside A / B / C waveforms wired into it,
// all driven by the solve's own terminal currents (phaseDrive.ts, test-phase-drive.mjs).
assert.match(motorCanvasSource, /const driveFrame = layer === 'phases' && phaseDrive \? phaseDriveFrame\(width, height\) : null;/);
assert.match(motorCanvasSource, /fitTransform\(points, width, height, viewportScale, pan, driveFrame\?\.motor, rotationRad\)/);
assert.match(motorCanvasSource, /drawPhaseDrive\(context, driveFrame\.panel, phaseDrive, rotorElecDeg, currents, origin, outerRadiusPx, previewRpm, driveFrame\.motor\)/);
assert.match(motorCanvasSource, /axisOffsetDeg: Number\.isFinite\(metadataAxis\) \? metadataAxis : 0,/);
assert.doesNotMatch(motorCanvasSource, /Math\.sin\(\(rotorAngleDeg \+ phaseOffset\)/);
// ...and each stator tooth shows the pole the slot currents make it, N red / S blue.
assert.match(motorCanvasSource, /const poleByTooth = showToothPoles && currents && data\.winding_layout\?\.length && statorSlotCount > 0\s*\? toothPoles\(slotCurrents\(data\.winding_layout, statorSlotCount, currents\), data\.metadata\.rotor_layout === 'outer' \? 'outward' : 'inward'\)/);
// Tooth poles has its own toggle beside Phases (2D only), so it works with or without it.
assert.match(motorCanvasSource, /const currents = \(layer === 'phases' \|\| showToothPoles\) && phaseDrive \? phaseCurrents\(phaseDrive, rotorElecDeg\) : null;/);
assert.match(workspaceSource, /const \[showToothPoles, setShowToothPoles\] = useState\(false\);/);
assert.match(workspaceSource, />\s*Phases\s*<\/button>\s*\)\}\s*\{mode === 'geometry' && \(\s*<button\s*type="button"\s*className="public-dock-toggle"\s*aria-pressed=\{showToothPoles\}[\s\S]*?>\s*Tooth poles\s*<\/button>/);
assert.match(workspaceSource, /showToothPoles=\{viewportMode === '2d' && showToothPoles\}/);
assert.match(motorCanvasSource, /strength > 0 \? PUBLIC_MOTOR_COLORS\.magnetNorth : PUBLIC_MOTOR_COLORS\.magnetSouth/);
// Every magnet is lettered N / S by the pole facing the airgap; in the Split view each
// half carries its own (placement: canvasLabels.ts, test-canvas-labels.mjs).
assert.match(motorCanvasSource, /magnetPoleLabels\.push\(\{ points: canvasPoints, north: magnetAirgapPolarity\(region\.region_type\) === 'north', halves: splitHalves \}\);/);
assert.match(motorCanvasSource, /const halvesFit = halfSpots\.length === 2/);
// The Phases strips are a 1 s scope at the preview speed, frequency shown in the
// heading and in each strip (test-phase-drive.mjs checks the cycle count).
assert.match(workspaceSource, /previewRpm=\{animationRpm\}/);
// The waveform drawing is shared by the 2D cross-section, the 3D view and the
// Field solution's Phases (phaseDrivePanel.ts); the Field solution passes its
// solve's recorded currents as `sample`, the others draw the drive settings'.
const phaseDrivePanelSource = await readFile(path.join(frontendRoot, 'src/public/phaseDrivePanel.ts'), 'utf8');
assert.match(phaseDrivePanelSource, /const frequencyHz = electricalFrequencyHz\(previewRpm, drive\.poleCount\);/);
assert.match(phaseDrivePanelSource, /waveformTrace\(drive, index, rotorElecDeg, strip, windowElecDeg, undefined, sample\)/);
assert.match(phaseDrivePanelSource, /const hzLabel = formatHz\(frequencyHz\);/);
assert.match(phaseDrivePanelSource, /context\.fillText\(hzLabel, hzRight - 1, strip\.y \+ 4\);/);
assert.match(motorCanvasSource, /const spot = polygonLabelSpot\(label\.points, origin\);/);
assert.doesNotMatch(workspaceSource, /public-field-playback-rpm|playback-rpm-progress/);
assert.match(workspaceSource, /<div className="public-winding-key public-canvas-legend" aria-label="Winding phase and current direction legend">/);
assert.ok(workspaceSource.indexOf('public-canvas-legend') < workspaceSource.indexOf('className="viewport-dock-resize"'), 'the winding legend is on the canvas, not in the panel');
assert.match(styleSource, /\.public-motor-viewport \.public-canvas-legend \{ position: absolute; z-index: 7; top: 14px; right: 14px;/);
assert.doesNotMatch(styleSource, /\.public-playback /);
assert.match(workspaceSource, /nextMode === 'materials' \|\| nextMode === 'layout'\) setIsAnimating\(false\)/);
assert.doesNotMatch(workspaceSource, /public-material-view-card/);
assert.match(materialWorkspaceSource, /Material assignment/);
assert.match(materialWorkspaceSource, /Select an assignment to highlight it in the motor/);
assert.match(materialWorkspaceSource, /Static nonlinear B–H curve/);
assert.match(materialWorkspaceSource, /knee ·/);
assert.match(materialWorkspaceSource, /solver extrapolation/);
assert.match(materialWorkspaceSource, /Source table: 0–\{chart\.sourceLimitPoint\?\.\[1\]\.toFixed\(2\)\} T/);
assert.match(materialWorkspaceSource, /effective μr/);
assert.match(materialWorkspaceSource, /No hysteresis loop/);
assert.match(materialWorkspaceSource, /Generic Steinmetz loss estimate/);
assert.match(materialWorkspaceSource, /linear recoil approximation/);
assert.match(materialWorkspaceSource, /No demagnetization check/);
assert.match(materialWorkspaceSource, /Current out of plane/);
assert.match(materialWorkspaceSource, /Current into plane/);
assert.match(materialWorkspaceSource, /\[168, 88\], \[192, 88\]/);
assert.match(materialWorkspaceSource, /\[168, 160\], \[192, 160\]/);
assert.match(materialWorkspaceSource, /Applied-current regions · no B–H curve/);
assert.match(materialWorkspaceSource, /CONTINUOUS STATOR YOKE/);
assert.match(materialWorkspaceSource, /SHARED TOOTH/);
assert.match(materialWorkspaceSource, /SLOT OPENING/);
assert.match(materialWorkspaceSource, /outer yoke and bore-facing surface are drawn as concentric arcs/);
assert.match(materialWorkspaceSource, /M30 32 Q280 -12 530 32 L505 222 Q280 178 55 222 Z/);
assert.match(materialWorkspaceSource, /openings face the air gap \/ rotor/);
assert.match(materialWorkspaceSource, /neighboring slots on either side[\s\S]*of one shared tooth/);
assert.doesNotMatch(materialWorkspaceSource, /M80 55 C180 55 160 205/);
assert.match(materialWorkspaceSource, /Model hash/);
assert.match(styleSource, /\.public-material-assignment-strip/);
assert.match(styleSource, /\.public-material-assignment-grid \{[^}]*repeat\(4, minmax\(0, 1fr\)\)/s);
assert.match(styleSource, /\.public-material-behavior-view/);
// The Layout view moved out of CoilEmWorkspace into its own component, so assert
// the new wiring: the workspace mounts it, and the view still names itself and
// draws the two things only it can show — the slot ring with its end turns and the
// parallel paths.
assert.match(workspaceSource, /<WindingLayoutView/);
assert.match(workspaceSource, /public-viewport-expand/);
assert.match(workspaceSource, /Expand motor view/);
assert.match(workspaceSource, /Restore side panels/);
assert.match(workspaceSource, /is-viewport-expanded/);
assert.match(workspaceSource, /solveViewportExpanded/);
assert.match(workspaceSource, /expandControl=/);
assert.match(windingLayoutSource, /cond\.\/slot/);
assert.match(windingLayoutSource, /turns\/path/);
// What the solver makes of the wiring is a question the reader opens, not a box
// beside the wiring.
assert.doesNotMatch(windingLayoutSource, /wl-paths-info/);
assert.match(windingLayoutSource, /className="wl-paths-help-toggle"\s*aria-expanded=\{pathsHelpOpen\}\s*aria-controls=\{pathsHelpId\}/);
assert.match(windingLayoutSource, /Does the solver use this wiring\?/);
assert.match(windingLayoutSource, /\{pathsHelpOpen \? \(\s*<p className="wl-paths-help" id=\{pathsHelpId\}>/);
assert.match(windingLayoutSource, /every coil the phase current divided by\s+the number of paths/);
assert.match(windingLayoutSource, /Winding layout/);
assert.match(windingLayoutSource, /className={`wl-ring public-viewport-navigation/);
assert.match(windingLayoutSource, /endTurnPath\(coil\.slot_in, coil\.slot_out, slotCount, slotAngles\)/);
// The ring marks direction as the cross-section does: an "in" side carries +J
// (backend gmsh_solver), out of the x-y page, so it is ⊙. Drawn markers sized to
// the slot (test-winding-ring.mjs checks the fit), not a typed glyph.
assert.match(windingLayoutSource, /const outOfPage = side\.direction === 'in';/);
assert.match(windingLayoutSource, /<CurrentMarker x=\{markerX\} y=\{markerY\} radius=\{markerRadius\} outOfPage=\{outOfPage\}/);
assert.match(windingLayoutSource, /const markerRadius = slotMarkerRadius\(slotCount, ringLayers, layerSplit\);/);
assert.doesNotMatch(windingLayoutSource, /side\.direction === 'out' \? '⊙'/);
// The ring zooms and pans like the 2D view, with its controls in the same bottom-bar slot.
assert.match(windingLayoutSource, /const navigation = useViewportNavigation\(\);/);
assert.match(windingLayoutSource, /createPortal\(\s*<ViewportNavigationControls/);
assert.match(workspaceSource, /<WindingLayoutView config=\{config\} geometry=\{geometry \?\? null\} navigationSlot=\{navigationSlot\} controlsSlot=\{dockLayoutSlot\} \/>/);
// The Layout tab has its own controls in the dock, drawn by the view into a slot
// there as the 3D view's are: what is lit (a phase, a path), what the ring shows,
// and the winding's figures, with the winding as a table to download.
assert.match(workspaceSource, /const \[dockLayoutSlot, setDockLayoutSlot\] = useState<HTMLElement \| null>\(null\);/);
assert.match(workspaceSource, /\{showWindingLayout && <span className="public-dock-layout-slot" ref=\{setDockLayoutSlot\} \/>\}/);
assert.match(styleSource, /\.public-dock-layout-slot \{ display: contents; \}/);
assert.match(windingLayoutSource, /controlsSlot \? createPortal\(\s*<WindingLayoutDock/);
assert.match(windingLayoutDockSource, /role="group" aria-label="Highlight a phase or a path"/);
assert.match(windingLayoutDockSource, /aria-label=\{`Highlight phase \$\{phase\}`\}\s*aria-pressed=\{highlight\.coil === null && highlight\.phase === phase\}/);
assert.match(windingLayoutDockSource, /role="group" aria-label="What the ring shows"/);
for (const label of ['Slot numbers', 'End turns', 'Direction', 'Coil order', 'Leads']) {
  assert.match(windingLayoutDockSource, new RegExp(`label: '${label}'`), `Layout dock toggle: ${label}`);
}
// The ring opens as it was before the dock had controls: numbers, end turns and
// direction on; the coil order and the lead slots are asked for.
assert.match(windingLayoutDockSource, /slotNumbers: true,\s*endTurns: true,\s*direction: true,\s*coilOrder: false,\s*leads: false,/);
assert.match(windingLayoutDockSource, /className="public-dock-toggle"\s*aria-pressed=\{show\[key\]\}/);
assert.match(windingLayoutDockSource, /role="group" aria-label="Winding numbers"/);
assert.match(windingLayoutDockSource, /Winding table \(\.csv\)/);
// Paths are buttons while there are few, and a list beyond that.
assert.match(windingLayoutDockSource, /branchCount <= MAX_PATH_BUTTONS \? \(/);
assert.match(windingLayoutDockSource, /<select\s*className="public-layout-path-select"\s*aria-label="Highlight a path"/);
// A dock too narrow for the first row's end shows the table's button after the figures.
assert.match(styleSource, /\.public-layout-dock-rows \{[^}]*container-type: inline-size;/);
assert.match(styleSource, /@container \(max-width: 820px\) \{\s*\.public-layout-hint \{ display: none; \}[^@]*button\.public-layout-export\.is-wide \{ display: none; \}[^@]*button\.public-layout-export\.is-narrow \{ display: inline-block; \}\s*\}/);
// A click on a coil picks it in both drawings: a slot side or an end turn in the
// ring (the end turn through a wider, unseen stroke), a box in the wiring, which
// is a button for the keyboard too. The picked coil is named in the ring's corner.
assert.match(windingLayoutSource, /className=\{`wl-ring-coil\$\{isLit\(coil\.coil_index\) \? '' : ' is-dim'\}\$\{lit\.coil === coil\.coil_index \? ' is-picked' : ''\}`\}\s*onClick=\{\(\) => pickCoil\(coil\.coil_index\)\}/);
assert.match(windingLayoutSource, /<path className="wl-ring-end-turn-hit" d=\{path\} \/>/);
assert.match(styleSource, /\.wl-ring-end-turn-hit \{ fill: none; stroke: transparent; stroke-width: 22; pointer-events: stroke; \}/);
assert.match(windingLayoutSource, /const sideOwners = sideCoils\(slots, coils\);/);
assert.match(windingLayoutSource, /onClick=\{owner !== null \? \(\) => pickCoil\(owner\) : undefined\}/);
assert.match(windingLayoutSource, /role="button"\s*tabIndex=\{0\}\s*aria-pressed=\{picked\}\s*aria-label=\{label\}\s*onClick=\{\(\) => onPickCoil\(coil\.coil_index\)\}/);
assert.match(windingLayoutSource, /if \(event\.key !== 'Enter' && event\.key !== ' '\) return;/);
assert.match(windingLayoutSource, /<div className=\{`wl-picked\$\{pickedCoil && pickedText \? ' is-picked' : ''\}`\} aria-live="polite">/);
assert.match(windingLayoutSource, /aria-label="Let go of the picked coil"/);
// A path or coil the winding no longer has drops out of the highlight.
assert.match(windingLayoutSource, /const lit = validHighlight\(highlight, places, branchCount\);/);
// What is not lit is dimmed, not hidden, in both drawings.
assert.match(styleSource, /\.wl-ring-svg \.is-dim \{ opacity: 0\.14; \}/);
assert.match(styleSource, /\.wl-wiring \.is-dim \{ opacity: 0\.2; \}/);
// The Show toggles switch the ring's layers.
assert.match(windingLayoutSource, /\{show\.endTurns \? coils\.map\(/);
assert.match(windingLayoutSource, /\{show\.direction \? \(\s*<CurrentMarker/);
assert.match(windingLayoutSource, /\{show\.slotNumbers && slotIndex % numberStep === 0 \? \(/);
assert.match(windingLayoutSource, /const orderLabels = show\.coilOrder\s*\?/);
assert.match(windingLayoutSource, /const ends = show\.leads \? branchEnds\(wiringPhases, pathCount\) : \[\];/);
// The table is built from the wiring's own branches, so it winds what is drawn.
assert.match(windingLayoutSource, /windingTableCsv\(windingTable\(wiringPhases, pathCount, turnsOf\)\)/);
assert.match(windingLayoutSource, /link\.download = `coilem-winding-\$\{slotCount\}s-\$\{poleCount\}p\.csv`;/);
// The wiring is one drawing: the three phases as chains of coils from their leads,
// joined as the winding's connection joins them, a wye at its star point (N) and
// a delta in a ring through the leads. It is fitted to the room its panel has,
// measured before paint and followed as the panel resizes; the layout itself is
// checked in test-winding-wiring.mjs.
assert.match(windingLayoutSource, /from '\.\/windingWiring'/);
assert.match(windingLayoutSource, /const connection = windingConnection\(config\);/);
assert.match(windingLayoutSource, /<section className="wl-paths" aria-label="Winding connection and parallel paths">/);
assert.match(windingLayoutSource, /<strong>\{connection === 'delta' \? 'Delta connection' : 'Wye connection'\}<\/strong>/);
assert.match(windingLayoutSource, /const \{ layout, scale \} = fitWiring\(/);
assert.match(windingLayoutSource, /<div className="wl-paths-content" ref=\{wiringRef\}>\s*<WiringDiagram/);
assert.match(windingLayoutSource, /available=\{wiringRoom\}/);
assert.match(windingLayoutSource, /useLayoutEffect\(\(\) => \{[\s\S]*?new ResizeObserver\(measure\)[\s\S]*?observer\.disconnect\(\)/);
assert.match(windingLayoutSource, /className=\{`wl-wiring is-\$\{connection\} is-\$\{layout\.arrangement\}/);
assert.match(windingLayoutSource, /d=\{placed\.joins\[coilIndex - 1\]\}/);
assert.match(windingLayoutSource, /textAnchor=\{layout\.neutralLabel\.anchor\}>N</);
assert.match(windingLayoutSource, /<line className="wl-wiring-neutral"/);
// A delta's lead joins two windings, so it carries √3 times the current of
// either: the lead's figure sits over its tag, each winding's where its tail
// arrives, and the heading and the caption state the rule.
assert.match(windingLayoutSource, /const leadCurrentA = windingCurrentA !== null \? windingCurrentA \* lineCurrentPerWinding\(connection\) : null;/);
assert.match(windingLayoutSource, /\{placedPhase\.tailLabel && windingCurrentA !== null \? \(/);
assert.match(windingLayoutSource, /lead current = √3 × winding current/);
assert.match(windingLayoutSource, /Each lead joins two windings whose currents are 120° apart, so it carries √3 × /);
assert.match(windingLayoutSource, /joining the other phases at the star point \(neutral\)/);
assert.match(windingLayoutSource, /Wye or delta changes only what the leads see/);
assert.match(windingLayoutSource, /\{leftover \? 'left over' : `path \$\{branchIndex \+ 1\}`\}/);
assert.match(windingLayoutSource, /\{slotLabel\(coil\.slot_in\)\}&ndash;\{slotLabel\(coil\.slot_out\)\}/);
assert.match(workspaceSource, /public-component-detail-card/);
assert.match(workspaceSource, /Selected component/);
assert.match(workspaceSource, /public-component-canvas-label/);
assert.match(workspaceSource, /public-design-edit-toast/);
assert.match(workspaceSource, /onUndoDesignEdit/);
assert.match(workspaceSource, /onComponentSelect=\{setSelectedComponent\}/);
assert.match(workspaceSource, /value=\{searchQuery\}/);
assert.match(workspaceSource, /onMeshSettingChange\('mesh_density', choice\.value\)/);
assert.match(workspaceSource, /checked=\{config\.solve_params\.corner_refinement\}/);
assert.match(workspaceSource, /onMeshSettingChange\('corner_refinement', event\.target\.checked\)/);
assert.match(workspaceSource, /id="public-mesher-label">Mesher<\/span>/);
assert.match(workspaceSource, /onMeshSettingChange\('mesher', choice\.value\)/);
assert.doesNotMatch(workspaceSource, /MagnetoMesh \(Experimental\)/i);
assert.match(workspaceSource, /const magnetomeshChoiceLabel = 'MagnetoMesh';/);
// Gmsh is offered for Elmer only. A design made for Gmsh says which mesher it gets.
assert.match(workspaceSource, /const mesherChoices:[^\n]+\[\s*selectedSolver === 'elmer'\s*\? \{ value: 'gmsh',[^\n]+\s*: \{ value: 'magnetomesh',/);
assert.match(workspaceSource, /const madeForGmsh = activeMesher === 'magnetomesh' && config\.solve_params\.mesher === 'gmsh';/);
assert.doesNotMatch(workspaceSource, /defaultChecked/);
assert.match(workspaceSource, /onSolvePlanChange\(plan\.value\)/);
assert.match(workspaceSource, /lossesFullCycle \? 'Full-cycle step' : 'Custom\.\.\.'/);
assert.match(workspaceSource, /label="Step Size \(° elec\)"/);
assert.match(workspaceSource, /PUBLIC_CUSTOM_SWEEP_DEFAULT_STEP_DEG/);
assert.match(workspaceSource, /No-current electrical sweep/);
assert.doesNotMatch(workspaceSource, /EMF \+ THD/);
assert.match(workspaceSource, /className="public-custom-sweep-estimate" aria-live="polite"/);
assert.match(styleSource, /\.public-custom-sweep-body \{[\s\S]*?grid-template-columns: minmax\(0, 1fr\) minmax\(118px, \.95fr\)/);
assert.match(workspaceSource, /\(recoveryTarget \?\? advancedOptionsRef\.current\)\?\.scrollIntoView/);
assert.match(workspaceSource, /block: recoveryTarget \? 'center' : 'start'/);
assert.match(workspaceSource, /sectionRef=\{advancedOptionsRef\} className="public-advanced-options"/);
assert.match(modelSource, /SolveQuality = 'quick' \| 'standard' \| 'fine' \| 'custom'/);
assert.match(workspaceSource, /label: 'Preview'/);
assert.match(workspaceSource, /label: 'Standard'/);
assert.match(workspaceSource, /label: 'High accuracy'/);
assert.match(workspaceSource, /recommended: true/);
assert.match(workspaceSource, /meshLabel: 'Coarse mesh'/);
assert.match(workspaceSource, /meshLabel: 'Medium mesh'/);
assert.match(workspaceSource, /meshLabel: 'Fine mesh'/);
assert.ok(workspaceSource.includes('const planSummary = [planLabel, `${meshDensityLabel} mesh`'),
  'Accuracy plan summary follows the active density after a manual mesh override');
assert.match(workspaceSource, /onSolveSettingChange\('current_amplitude_A', value\)/);
assert.match(workspaceSource, /onSolveSettingChange\('rated_speed_rpm', value\)/);
assert.match(workspaceSource, /public-advanced-section public-advanced-mesh-section/);
assert.match(workspaceSource, /public-advanced-section public-advanced-controls-section/);
assert.match(workspaceSource, /public-advanced-section public-advanced-output-section/);
assert.match(workspaceSource, /public-advanced-body[\s\S]*?Mesh preparation[\s\S]*?Electromagnetic controls[\s\S]*?Generated outputs[\s\S]*?<\/details>/);
assert.doesNotMatch(workspaceSource, /public-advanced-fixed/);
assert.doesNotMatch(workspaceSource, /<span>Solver<\/span><strong>Magneto2D<\/strong>/);
assert.match(workspaceSource, /public-output-chips/);
assert.match(workspaceSource, /Three-phase back EMF/);
assert.doesNotMatch(workspaceSource, /Include cogging torque sweep/);
// Analysis selection is separate from the Accuracy plan; behavior is covered by the analysis and browser tests.
assert.match(workspaceSource, /<ParameterSectionBlock id="analysis" label="Analysis"/);
assert.match(workspaceSource, /const coggingWaveform = result\.summary\.cogging \? result\.cogging_torque_waveform : null;/);
assert.match(workspaceSource, /\{coggingWaveform && <button type="button" role="tab"[^\n]*>Cogging<\/button>\}/);
assert.doesNotMatch(workspaceSource, /<SelectRow[^>]*label="Torque method"/);
assert.match(workspaceSource, /<dt>Torque method<\/dt><dd>WST<\/dd>/);
assert.match(workspaceSource, /onSolveSettingChange\('nonlinear_solver'/);
assert.match(workspaceSource, /id="public-newton-recommendation">Recommended<\/small>/);
assert.match(workspaceSource, />Newton<\/button>/);
assert.match(workspaceSource, />Picard<\/button>/);
assert.doesNotMatch(workspaceSource, /Newton \(experimental\)/);
assert.doesNotMatch(workspaceSource, /<SelectRow[^>]*label="Linear solver"/);
assert.match(workspaceSource, /<dt>Linear solver<\/dt><dd>Direct Cholesky<\/dd>/);
assert.match(workspaceSource, /onSolveSettingChange\('current_amplitude_convention'/);
assert.match(workspaceSource, /onSolveSettingChange\('current_angle_deg'/);
assert.match(workspaceSource, /public-report-plot-tabs/);
assert.match(workspaceSource, /label: 'Phase A'/);
assert.match(workspaceSource, /label: 'Phase B'/);
assert.match(workspaceSource, /label: 'Phase C'/);
assert.match(workspaceSource, />Field map</);
assert.match(workspaceSource, /<FieldResultPlot plot=\{fieldPlot\}/);
assert.match(workspaceSource, /Field solution/);
assert.match(workspaceSource, /<SolvedFieldViewer/);
assert.match(workspaceSource, /const solveViewportSwitch = \(/);
assert.match(workspaceSource, /<SolvedFieldViewer[\s\S]*?viewControls=\{solveViewportSwitch\}[\s\S]*?config=\{config\}[\s\S]*?geometry=\{geometry\}/);
assert.match(workspaceSource, /showConfigurationLabel=\{false\}/);
assert.match(workspaceSource, /enableDesignIntro\?: boolean/);
assert.match(workspaceSource, /enableDesignIntro = true/);
assert.match(workspaceSource, /const designIntroEnabled = enableDesignIntro && mode === 'geometry'/);
assert.match(workspaceSource, /showConfigurationLabel=\{false\}[\s\S]*?enableDesignIntro=\{false\}/);
assert.equal((workspaceSource.match(/enableDesignIntro=\{false\}/g) ?? []).length, 1);
assert.match(styleSource, /\.public-solve-view-switch \{[^}]*top: 6px; left: 16px;/);
assert.doesNotMatch(styleSource, /\.public-solve-view-switch \{[^}]*left: 50%/);
assert.match(workspaceSource, /Requested linear solver/);
assert.match(workspaceSource, /Direct Cholesky/);
assert.match(workspaceSource, /Torque method/);
assert.match(modelSource, /corner_refinement: true/);
assert.match(modelSource, /solve_quality: 'standard'/);
assert.match(modelSource, /mesh_density: 'normal'/);
assert.match(modelSource, /torque_method: 'weighted_stress'/);
assert.match(modelSource, /nonlinear_solver: 'newton'/);
assert.match(modelSource, /linear_solver_preconditioner: 'direct'/);
assert.match(modelSource, /cogging_torque_waveform\?/);
assert.match(modelSource, /field_line_plot\?: PublicFieldLinePlot/);
// The mesh panel separates how elements are coloured (one choice) from its
// on/off tools. The element edges are always drawn: a mesh without them is not a mesh view.
assert.match(workspaceSource, /<span className="public-dock-group-label" aria-hidden="true">Color by<\/span>\s*<span className="public-dock-segmented">[\s\S]*?Regions[\s\S]*?Quality[\s\S]*?Weak elements/);
assert.match(workspaceSource, /aria-label="More mesh layers">\s*<button type="button" aria-pressed=\{meshMagnifier\}/);
assert.doesNotMatch(workspaceSource, /Element edges/);
assert.match(workspaceSource, /Quality heatmap/);
// 2D overlays are each on or off by themselves; none pressed is the bare cross-section.
assert.match(workspaceSource, /Overlay<\/span>\s*<span className="public-dock-segmented">\s*\{\(\[\s*\['dimensions', 'Dims', 'dimensions'\],\s*\['slots', 'Slots', 'slot numbers'\],\s*\['teeth', 'Tooth', 'tooth numbers'\]/);
assert.doesNotMatch(workspaceSource, /\['none', 'None'\]/);
assert.match(workspaceSource, /const \[showCoilColors, setShowCoilColors\] = useState\(false\);/);
assert.match(styleSource, /\.public-dock-segmented \{ display: inline-flex;[^}]*border: 1px solid rgba\(148,163,184,\.16\); border-radius: 10px;/);
assert.match(styleSource, /\.public-dock-segmented button\[aria-pressed="true"\] \{ color: var\(--text-accent\); background: rgba\(245,158,11,\.14\);/);
assert.match(styleSource, /button\.public-dock-toggle\[aria-pressed="true"\]::before \{ border-color: var\(--text-accent\); background: var\(--text-accent\);/);
assert.match(styleSource, /\.public-dock-group-label \{ color: rgba\(148,163,184,\.58\); font: 600 10px var\(--font-mono\);/);
assert.match(workspaceSource, /What does element quality mean\?/);
assert.match(workspaceSource, /Triangle shape, not accuracy/);
assert.match(workspaceSource, /1 for an ideal equilateral triangle to 0 for a collapsed triangle/);
assert.match(workspaceSource, /public-quality-shape-scale/);
assert.match(workspaceSource, /role="tooltip"/);
assert.match(workspaceSource, /Required ≥/);
assert.match(workspaceSource, /Ready to run/);
// Run status is a short tag with hover/focus details, not a full-width card,
// and the footer drops the position and output counts (#110).
assert.match(workspaceSource, /function StatusTag\(/);
assert.match(workspaceSource, /aria-describedby=\{detailsId\}/);
assert.match(styleSource, /\.public-status-tag:hover \.public-status-tag-details,\s*\.public-status-tag:focus-within \.public-status-tag-details \{ opacity: 1; visibility: visible; \}/);
assert.doesNotMatch(workspaceSource, /public-run-readiness/);
assert.doesNotMatch(workspaceSource, /\{outputLabels\.length\} outputs/);
assert.match(workspaceSource, /<div className="public-run-consequence">\s*<StatusTag tone=\{actionTagTone\}[^>]*placement="above">[\s\S]*?<strong>\{estimatedTimeText\}<\/strong>/);
assert.match(workspaceSource, /<div className="public-run-plan-tags">\s*<StatusTag[\s\S]*?role="status"\s*ariaBusy=\{solveInProgress\}/);
// The excitation preview labels the peak current on its y-axis (#110).
assert.match(workspaceSource, /current_amplitude_convention === 'rms'\s*\? config\.solve_params\.current_amplitude_A \* Math\.SQRT2/);
assert.match(workspaceSource, /className="public-excitation-preview-axis" aria-hidden="true"/);
assert.match(workspaceSource, /<line className="peak"/);
assert.match(workspaceSource, /public-derived-operating-point/);
assert.match(workspaceSource, /public-mesh-quality-summary/);
assert.match(workspaceSource, /open=\{analysisDetailsOpen\}/);
assert.match(workspaceSource, /open=\{elementQualityDetailsOpen\}/);
assert.match(workspaceSource, /setAnalysisDetailsOpen\(!resultAvailable\)/);
assert.match(workspaceSource, /setElementQualityDetailsOpen\(!resultAvailable\)/);
assert.match(styleSource, /\.public-run-plan-section > summary::after \{[\s\S]*?content: '▼';[\s\S]*?rotate\(-90deg\);/);
assert.match(styleSource, /\.public-run-plan-section\[open\] > summary::after \{[\s\S]*?rotate\(0\);/);
// The Solve setup's sections collapse like Design's: one shared section block
// and one look, one section open at a time, the accuracy plan open first.
assert.match(workspaceSource, /function ParameterSectionBlock<Id extends string = PublicParameterSection>/);
assert.match(workspaceSource, /<ParameterSectionBlock id="operating" label="Operating point" summary=\{operatingSummary\} active=\{openSetupSection === 'operating'\} onToggle=\{toggleSetupSection\} guide="solve-operating">/);
assert.match(workspaceSource, /<ParameterSectionBlock id="plan" label="Accuracy plan" summary=\{planSummary\} active=\{openSetupSection === 'plan'\} onToggle=\{toggleSetupSection\} guide="solve-plan">/);
assert.match(workspaceSource, /<ParameterSectionBlock id="advanced" label="Advanced options" summary=\{advancedSummary\} active=\{advancedOpen\} attention=\{convergenceFailed\}/);
assert.match(workspaceSource, /useState<SolveSetupSection \| null>\(guidedSolveSection \?\? 'plan'\)/);
assert.match(workspaceSource, /const setAdvancedOpen = \(open: boolean\) => setOpenSetupSection/);
assert.doesNotMatch(workspaceSource, /public-setup-section|<details ref=\{advancedOptionsRef\}/);
assert.match(styleSource, /\.public-parameter-panel \.param-group-header\.collapsed \.chevron,\s*\.public-solve-setup \.param-group-header\.collapsed \.chevron \{ transform: rotate\(-90deg\); \}/);
assert.match(styleSource, /\.public-parameter-panel \.param-group-content\.collapsed,\s*\.public-solve-setup \.param-group-content\.collapsed \{ display: none; \}/);
assert.doesNotMatch(styleSource, /\.public-advanced-options > summary/);
// Completed results read as a list like the motor constants: one row per value,
// numbers right-aligned, units in their own column, a rule between groups.
assert.doesNotMatch(workspaceSource, /className="public-result-metrics"/);
assert.match(workspaceSource, /<section className="motor-constants public-result-list" aria-labelledby=\{resultsHeadingId\}>\s*<h3 id=\{resultsHeadingId\}>Performance<\/h3>/);
assert.match(workspaceSource, /<td className="motor-constants-value">\{value\}<\/td>\s*<td className="motor-constants-unit">\{unit\}<\/td>/);
for (const label of ['Average torque', 'Torque ripple', "'Back EMF'", 'thdLabel', "'Solver time'", "'Total elapsed'"]) {
  assert.ok(workspaceSource.includes(`resultRow(${label.startsWith("'") || label === 'thdLabel' ? label : '`' + label}`), label);
}
assert.ok(workspaceSource.includes('statorLoading(result.summary).map(') && workspaceSource.includes('resultRow(peak.label, formatNumber(peak.valueT)'));
assert.match(styleSource, /\.public-result-list \.is-group-start > \* \{ padding-top: 6px; border-top: 1px solid var\(--border-subtle\); \}/);
// Design and Mesh views keep their controls in a resizable section below the motor.
assert.match(workspaceSource, /style=\{\{ \['--viewport-dock-height' as never\]: `\$\{dockHeight\}px` \}\}/);
assert.match(workspaceSource, /className="viewport-dock-resize"\s*role="separator"\s*aria-label="Resize the motor view controls"\s*aria-orientation="horizontal"/);
assert.match(workspaceSource, /setDockUserHeight\(clampDockHeight\(drag\.startHeight \+ drag\.startY - event\.clientY\)\)/);
assert.match(workspaceSource, /onDoubleClick=\{\(\) => setDockUserHeight\(null\)\}/);
assert.match(workspaceSource, /const dockHeight = dockUserHeight \?\? dockFitHeight;/);
// The dock keeps one height across the view tabs: the tallest fit seen at the current width.
assert.match(workspaceSource, /fits\.heights\[viewportMode\] = clampDockHeight\(/);
// Design's section is never shorter than its tallest tab, so Materials and Layout,
// which have fewer controls, do not shrink it before the taller tabs are seen.
assert.match(workspaceSource, /const VIEWPORT_DOCK_DESIGN_HEIGHT = 186;/);
assert.match(workspaceSource, /const designDock = !dockStrip && mode === 'geometry';/);
assert.match(workspaceSource, /const floor = designDock \? clampDockHeight\(VIEWPORT_DOCK_DESIGN_HEIGHT\) : 0;\s*setDockFitHeight\(Math\.max\(floor, \.\.\.Object\.values\(fits\.heights\)\)\);/);
assert.match(styleSource, /--solve-dock-height: max\(var\(--viewport-dock-height\), 186px\);/);
// Tutorial lessons share one shell (components/tutorials/lab): three docked
// cards and a canvas dock, as in the motor workspace. A migrated lesson has no
// drawers of its own. Every lesson and the chapter capstone uses it.
for (const lessonFile of [
  'LearningLessonOneFollowFlux.tsx',
  'LessonTwoAirgapTax.tsx',
  'LessonThreeCurrentField.tsx',
  'LessonFourIronSaturation.tsx',
  'LessonFiveFieldForce.tsx',
  'ChapterOneLinearMotorCapstone.tsx',
  'LessonSixRotorChase.tsx',
  'LessonSevenRotatingField.tsx',
  'LessonEightThreePhaseMotor.tsx',
  'LessonTwoMagneticCircuit.tsx',
  'LessonThreeBackEmf.tsx',
  'LessonElevenMotorConstants.tsx',
  'LessonTwelveRewinding.tsx',
  'LessonThirteenMotorConstantKm.tsx',
  'LessonFourteenMagnetsGapSteel.tsx',
  'LessonFifteenPeakTorque.tsx',
  'LessonSixteenHeatPath.tsx',
  'LessonSeventeenSlotsPoles.tsx',
  'LessonEighteenLayouts.tsx',
  'LessonNineteenCogging.tsx',
  'LessonTwentySpeedGear.tsx',
  'LessonTwentyOneLosses.tsx',
  'LessonTwentyTwoArmJoint.tsx',
]) {
  const lessonSource = await readFile(path.join(frontendRoot, 'src/components/tutorials', lessonFile), 'utf8');
  assert.match(lessonSource, /from '\.\/lab\/LessonLab'/, `${lessonFile} uses the shared lesson shell`);
  assert.match(lessonSource, /<LessonLabPanel[\s\S]*?side="inspect"/, `${lessonFile} docks its inspect panel`);
  assert.match(lessonSource, /<LessonLabPanel[\s\S]*?side="do"/, `${lessonFile} docks its experiment panel`);
  assert.match(lessonSource, /<LessonDock\b/, `${lessonFile} keeps its canvas controls in the dock`);
  assert.doesNotMatch(lessonSource, /labControlsOpen|solveInspectorOpen|drawer-close/, `${lessonFile} has no drawers`);
}
// Solve resumes its tab and mesh display for the same mesh and result, and the
// field view starts from the layer choices it was left with.
assert.match(workspaceSource, /solveViewMemory\.stage\.mesh === mesh && solveViewMemory\.stage\.result === result/);
assert.match(workspaceSource, /solveViewMemory\.stage = \{ result, mesh, solveView, meshDisplayMode, showMeshEdges, stayOnView \};/);
assert.match(solvedFieldSource, /useState\(solveViewMemory\.field\.showMesh\)/);
assert.match(solvedFieldSource, /solveViewMemory\.field = \{ showHeatmap, showMesh, magnifier, showFieldLines, showFluxLines, showMagnets, showAirgap, showPoleLabels, showToothPoles, showPhases, showCoilColors, fieldLineDensity, playbackRpm \};/);
// Phases sits in Show after the arrow density: the coils by phase, which way
// their current flows at the shown position, and the solver's A / B / C currents.
assert.match(solvedFieldSource, /\{showFieldLines && renderDensityControl\(\)\}\s*<button[\s\S]*?aria-pressed=\{showPhases && Boolean\(phaseCycle\)\}[\s\S]*?aria-label="Phases"/);
assert.match(solvedFieldSource, /phaseCycleFromFrames\(\s*result\.slot_excitation_frames, result\.solve_metadata\?\.loaded_cycle_complete/);
assert.match(solvedFieldSource, /source !== 'pm' && \(showPhases \|\| showToothPoles\)\s*\? phaseCurrentsAt\(phaseCycle, shownElectricalAngleDeg\)/);
assert.match(solvedFieldSource, /currentsA: shownCurrents/);
assert.match(solvedFieldSource, /phases=\{phaseView\}/);
// Its panel is the Geometry view's drive panel, wired into the motor, with the
// solve's recorded currents as its waveforms; the field box narrows to make room.
assert.match(fieldResultSource, /drawPhaseDriveWired\(context, driveFrame\.panel, phases\.drive, phases\.angleDeg, sample\(phases\.angleDeg\), leads, phases\.rpm, \{/);
assert.match(fieldResultSource, /\.\.\.\(driveMarginPx \? \{ marginLeft: driveMarginPx \} : \{\}\)/);
assert.match(fieldResultSource, /<div className="public-winding-key public-field-phase-key" aria-label="Winding phase and current direction legend">/);
// Coils and ⊙ / ⊗ are drawn on the field canvas (and the magnifier) at screen
// size with the Geometry view's marker, so they stay crisp and readable zoomed in.
assert.match(fieldResultSource, /drawCoilPhases\(context, toCanvas, pixelRatio, coilOutlines, coilMarks, phases\);/);
assert.match(fieldResultSource, /drawCoilPhases\(context, worldTransform, pixelRatio, coilOutlines, coilMarks, phases\);/);
assert.match(fieldResultSource, /drawCurrentMarker\(context, x, y, radius, outOfPage, phases\.coilColors \? PUBLIC_PHASE_COLORS\[mark\.phase\] : PLAIN_COIL_MARK_RING\);/);
assert.doesNotMatch(fieldResultSource, /public-field-phase-coils|public-field-phase-mark/);
assert.match(phaseDrivePanelSource, /export function drawCurrentMarker\(/);
assert.doesNotMatch(fieldResultSource, /FieldPhaseReadout/);
assert.match(styleSource, /\.public-field-result > \.public-field-drive-panel \{ position: absolute; inset: 0;[^}]*pointer-events: none; \}/);
assert.doesNotMatch(workspaceSource, /Preparing mesh|native Gmsh mesh/);
assert.match(workspaceSource, /setDockFitHeight\(Math\.max\(floor, \.\.\.Object\.values\(fits\.heights\)\)\)/);
// Every bottom panel opens with a title bar of one level of tabs: the Solve
// page's Geometry / Mesh / Field solution, or Design's motor views. Its right
// end is the same everywhere: readout, zoom, fullscreen.
assert.doesNotMatch(workspaceSource, /\{solveView !== 'field' && solveViewportSwitch\}/);
assert.match(workspaceSource, /dockStrip=\{solveViewportSwitch\}\s*isExpanded=\{solveViewportExpanded\}/);
assert.match(workspaceSource, /const titleBar = dockStrip \?\? primaryViewModes;/);
assert.match(workspaceSource, /<div className="public-dock-strip">\s*\{titleBar\}\s*<div className="public-dock-strip-end">\s*<span className="public-dock-nav-slot" ref=\{setNavigationSlot\} \/>/);
assert.match(workspaceSource, /\{onExpandToggle && <ViewportExpandButton expanded=\{isExpanded\} inline onToggle=\{onExpandToggle\} \/>\}/);
// The design viewer's title bar gives its space to sector navigation, zoom and fit: no regions/build-time readout.
assert.doesNotMatch(workspaceSource, /cadStatus/);
assert.doesNotMatch(workspaceSource, /\} regions · \{/);
// Solve's Geometry tab is the 2D section that gets solved: no second row of view tabs.
assert.doesNotMatch(workspaceSource, /\{dockStrip && primaryViewModes\}/);
assert.doesNotMatch(workspaceSource, /is-expandable/);
assert.match(workspaceSource, /navigationSlot=\{navigationSlot\}/);
assert.match(motorCanvasSource, /return navigationSlot \? createPortal\(zoomControls, navigationSlot\) : zoomControls;/);
// The Mesh tab's element count and quality are in the run plan, not the title bar.
assert.doesNotMatch(workspaceSource, /elements\{meshQualitySummary \? ` · min q/);
assert.match(solvedFieldSource, /<div className="public-dock-strip-end">\s*\{\(visibleRaster \|\| visiblePlot\) && \(\s*<div className="viewport-cad-status">\s*\{playbackWaiting && <small className="public-field-playback-buffering" aria-live="polite">Buffering… <\/small>\}\s*\{shownElectricalAngleDeg\.toFixed\(1\)\}° elec<span className="public-field-text-long"> · peak \|B\| \{currentPeakBT\.toFixed\(2\)\} T<\/span>\s*<\/div>\s*\)\}\s*<details className="public-field-physics-info">[\s\S]*?<\/details>\s*<span className="public-field-zoom-slot" ref=\{setZoomSlot\} \/>\s*\{expandControl\}/);
// The field panel matches the motor panels: full width, same title bar,
// segmented field choice, dot toggles and labelled slider boxes.
assert.match(styleSource, /\.public-field-dock \{ border: 0; border-top: 1px solid var\(--border-default\); border-radius: 0;/);
assert.match(styleSource, /\.public-field-dock \.public-field-dock-controls \.public-field-source-controls \{ display: inline-flex;[^}]*border-radius: 10px;/);
assert.match(styleSource, /\.public-field-dock \.public-field-layer-controls button \{[^}]*min-height: 36px;[^}]*font: 600 13px var\(--font-mono\);/);
// Show options are rectangles with the transport buttons' corners, in the motor panels and the field panel,
// and the field panel calls its transport row Spin as the motor panels do.
assert.match(styleSource, /\.viewport-bottom-bar button\.public-dock-toggle \{[^}]*border-radius: 8px;/);
assert.match(styleSource, /\.public-field-dock \.public-field-layer-controls button \{[^}]*border-radius: 8px;/);
assert.match(styleSource, /\.public-field-dock \.public-field-layer-menu > summary \{[^}]*border-radius: 8px;/);
assert.match(styleSource, /\.public-dock-more > summary \{[^}]*border-radius: 8px;/);
assert.match(solvedFieldSource, /<span className="public-field-playback-label" aria-hidden="true">Spin<\/span>/);
assert.doesNotMatch(styleSource, /public-field-density-control/);
// The field panel reads in working order: title bar, then what the field
// shows, then playback. Flux density and field arrows stay in view with arrow
// density right after them; the reference layers wait in More, which counts
// how many are on. The angle and frame details live in the title bar's ⓘ.
assert.match(solvedFieldSource, /<div className="public-field-dock">\s*<div className="public-dock-strip">[\s\S]*?<div className="public-field-dock-controls" role="toolbar" aria-label="Field display">[\s\S]*?<div className="public-field-playback">/);
assert.match(solvedFieldSource, /aria-label="Field solution overlays">\s*<button[\s\S]*?aria-label="Flux density"[\s\S]*?<\/button>\s*<button[\s\S]*?aria-label="Field arrows"[\s\S]*?<\/button>\s*\{showFieldLines && renderDensityControl\(\)\}/);
assert.match(solvedFieldSource, /<span className="public-field-text-long">Field arrows<\/span><span className="public-field-text-short" aria-hidden="true">Arrows<\/span>/);
// Field lines (constant A_z) follow the arrow density and come before Phases. They
// draw from the exact frame when paused and from the playback image while playing,
// and are off while PM and Stator are both shown.
assert.match(solvedFieldSource, /\{showFieldLines && renderDensityControl\(\)\}\s*<button\s+type="button"\s+aria-pressed=\{fluxLinesShown\}\s+disabled=\{overlayActive\}[\s\S]*?aria-label="Field lines"[\s\S]*?<\/button>\s*<button[\s\S]*?aria-label="Phases"/);
assert.match(solvedFieldSource, /<span className="public-field-text-long">Field lines<\/span><span className="public-field-text-short" aria-hidden="true">Lines<\/span>/);
assert.match(solvedFieldSource, /\| \(fluxLinesShown \? FieldRasterLayer\.FluxLines : 0\)/);
assert.match(solvedFieldSource, /showFluxLines=\{fluxLinesShown\}/);
assert.match(fieldResultSource, /\} else if \(showFluxLines && raster\?\.fluxLines\) \{\s*\/\/[^\n]*\n\s*context\.drawImage\(raster\.fluxLines, x, y, drawSize, drawSize\);/);
// The field panel stays two lines (controls, then playback): narrower panels
// tighten the controls, then shorten the two toggles and the readout.
assert.match(solvedFieldSource, /<span className="public-field-text-long">Flux density<\/span><span className="public-field-text-short" aria-hidden="true">Flux<\/span>/);
assert.match(solvedFieldSource, /\{shownElectricalAngleDeg\.toFixed\(1\)\}° elec<span className="public-field-text-long"> · peak \|B\|/);
assert.match(styleSource, /@container \(max-width: 900px\) \{\s*\.public-field-dock \.public-field-dock-controls \{ gap: 8px; \}/);
assert.match(styleSource, /@container \(max-width: 720px\) \{\s*\.public-field-dock \.public-field-text-long \{ display: none; \}/);
assert.match(solvedFieldSource, /<summary>More\{moreLayersOn > 0 && <em>\{moreLayersOn\} on<\/em>\}<\/summary>\s*<div className="public-field-layer-controls" role="group" aria-label="More field layers">\s*\{renderMoreLayerButtons\(\)\}/);
assert.match(solvedFieldSource, /<span className="public-field-density-choice" role="group" aria-label="Field-arrow density" title=\{densityTitle\}>/);
assert.match(solvedFieldSource, /<span className="public-field-density-long">\{stop === 'low' \? 'Low' : stop === 'medium' \? 'Med' : 'High'\}<\/span>/);
assert.match(solvedFieldSource, /<span className="public-field-density-short" aria-hidden="true">\{stop === 'low' \? 'L' : stop === 'medium' \? 'M' : 'H'\}<\/span>/);
assert.match(styleSource, /@container \(max-width: 620px\) \{\s*\.public-field-dock \.public-field-density-long \{ display: none; \}/);
// On a narrow stage the panels stay inside it: the field viewer's column never
// outgrows the stage, and the title bar tightens, then drops ⓘ, then − and +.
assert.match(styleSource, /\.public-solved-field-viewer \{ grid-template-columns: minmax\(0,1fr\); \}/);
assert.match(workspaceSource, /aria-label="Field solution" aria-pressed=\{solveView === 'field'\}[^\n]*?><span className="public-solve-tab-long">Field solution<\/span><span className="public-solve-tab-short" aria-hidden="true">Field<\/span><\/button>/);
assert.match(styleSource, /@container \(max-width: 460px\) \{\s*\.public-motor-viewport \.public-dock-strip \.public-primary-view-modes button,\s*\.public-dock-strip \.public-solve-view-switch button \{ padding: 0 7px; \}\s*\.public-dock-strip \.public-solve-tab-long \{ display: none; \}/);
assert.match(styleSource, /@container \(max-width: 380px\) \{\s*\.public-field-dock \.public-field-physics-info \{ display: none; \}/);
assert.match(styleSource, /@container \(max-width: 340px\) \{\s*\.public-dock-strip-end \.public-viewport-nav-controls button:not\(\.is-fit\):not\(\.is-sector\):not\(\.is-sector-step\) \{ display: none; \}/);
// The flux legend never covers the motor: the field view's canvas box narrows
// so the motor moves left (and shrinks only if it must), checked against each
// legend label at its height; a legend below the plot (Results) moves nothing.
assert.match(fieldResultSource, /const next = motorFitWidthBesideLegend\(root\.clientWidth, box\.clientHeight, parts\);/);
assert.match(fieldResultSource, /\.filter\(\(element\) => !element\.classList\.contains\('public-visually-hidden'\)\)/);
assert.match(fieldResultSource, /\.\.\.\(motorFitWidth === null \? \{\} : \{ flex: `0 0 \$\{motorFitWidth\.toFixed\(1\)\}px` \}\)/);
assert.match(fieldResultSource, /className=\{`public-field-result-legend\$\{legendScale\.fixed \? ' is-fixed' : ''\}`\} ref=\{legendRef\}/);
assert.match(packageSource, /node scripts\/test-field-legend-fit\.mjs/);
// The probe names magnet_pocket_air as air (shaft bore or the air around the
// magnets), from the element's own radius; tests/field-probe-region covers it.
assert.match(packageSource, /node scripts\/test-field-probe-region\.mjs/);
assert.match(solvedFieldSource, /import \{ describeFieldProbe \} from '\.\/fieldProbeRegion';/);
assert.doesNotMatch(solvedFieldSource, /function readableFieldRegion/);
assert.match(fieldResultSource, /radiusMm: Math\.hypot\(\(ax \+ bx \+ cx\) \/ 3, \(ay \+ by \+ cy\) \/ 3\),/);
// Nothing in the playback row changes size while it plays (the speed and
// position sliders jittered when a frame-status column came and went): the
// row has fixed columns, a stall shows inside the position label, and the
// frame count is in the field details.
assert.doesNotMatch(solvedFieldSource, /public-field-playback-meta/);
// Playback matches the Geometry preview: play/pause, stop and the speed. The
// position is set on the Run plan's torque and back-EMF curves (no slider) and
// shows in the title bar; play resumes there, stop goes back to the first.
assert.doesNotMatch(solvedFieldSource, /type="range"|Solved rotor position|public-field-position-control|playbackSliderRef/);
assert.match(solvedFieldSource, /aria-label="Stop and go to the first position"/);
assert.match(solvedFieldSource, /const togglePlayback = \(\) => \{[^}]*setPlaybackWaiting\(false\);\s*setPlaying\(!playing\);/);
// Play waits until a saved run's playback images are drawn (they are drawn after the result is saved).
assert.match(solvedFieldSource, /getPublicPlaybackStatus\(check\.artifactId, check\.composition\)/);
assert.match(solvedFieldSource, /ref\.byte_count === null/);
assert.match(solvedFieldSource, /const ready = statuses\.every\(\(status\) => status\.ready \|\| !status\.drawing\);/);
assert.match(solvedFieldSource, /disabled=\{Boolean\(playbackUnavailableReason\) \|\| angleFrames\.length < 2 \|\| colorRangeMode === 'viewport' \|\| playbackPreparing\}/);
assert.match(solvedFieldSource, /\{playbackPreparing && !playbackUnavailableReason && \(\s*<span className="public-field-playback-preparing" role="status" aria-live="polite">\{playbackPreparingLabel\}<\/span>/);
assert.match(apiSource, /\/solve\/playback-status\/\$\{encodeURIComponent\(artifactId\)\}\?\$\{query\}/);
assert.match(solvedFieldSource, /const stopPlayback = \(\) => \{[\s\S]*?setFrameIndex\(0\);\s*\};/);
assert.match(solvedFieldSource, /positionLink\?\.subscribeRequests\(\(angleDeg\) => scrubToAngleRef\.current\(angleDeg\)\)/);
assert.match(solvedFieldSource, /positionLink\?\.setPlayhead\(running \? running\.position\.angleDeg : angleFrames\.length > 0 \? electricalAngleDeg : null\)/);
assert.match(workspaceSource, /const fieldPositionLink = useMemo\(createFieldPositionLink, \[\]\);/);
assert.match(workspaceSource, /positionLink=\{fieldPositionLink\}\s*onRequestArmature=\{onRequestArmatureField\}/);
assert.match(workspaceSource, /<CompletedResultMonitor result=\{result\} onOpenReport=\{onOpenReport\} positionLink=\{fieldPositionLink\} \/>/);
assert.match(workspaceSource, /if \(requestedAngle !== null && state === 'complete'\) positionLink\?\.requestAngle\(requestedAngle\);/);
assert.match(workspaceSource, /<g className="public-live-chart-playhead" aria-hidden="true">/);
assert.match(workspaceSource, /Move along a curve to show that position in the field view; click to keep it\./);
assert.match(styleSource, /\.public-live-chart \.public-live-chart-playhead line \{ stroke: var\(--accent-primary\);/);
assert.match(packageSource, /node scripts\/test-field-position-link\.mjs/);
// SPM pole coverage follows the magnet width (as the geometry builds the arc)
// everywhere it shows: the Design row, the health tile and check, the magnet
// card and the 3D view. magnet_embrace no longer feeds those for SPM.
assert.match(packageSource, /node scripts\/test-magnet-coverage\.mjs/);
assert.equal((workspaceSource.match(/const coverage = magnetPoleCoveragePct\(config\);/g) || []).length, 2);
assert.match(workspaceSource, /\['Pole coverage', `\$\{magnetPoleCoveragePct\(config\)\}%`\]/);
assert.match(workspaceSource, /<span className="param-label">Coverage<small>% · calc<\/small><\/span>/);
assert.doesNotMatch(workspaceSource, /Math\.round\(config\.rotor\.magnet_embrace \* 100\)/);
assert.match(motorThreeSource, /polePitch \* Math\.min\(1, magnetPoleCoverage\(config\)\) \/ 2/);
assert.match(solvedFieldSource, /<div><dt>Frames<\/dt><dd>\{bufferStatus\}<\/dd><\/div>/);
assert.match(solvedFieldSource, /<div><dt>Mechanical<\/dt><dd>\{mechanicalAngleDeg\.toFixed\(2\)\}°<\/dd><\/div>/);
assert.match(styleSource, /\.public-field-dock > \.public-field-playback \{ display: flex; align-items: center; gap: 8px; padding: 0 16px 8px; \}/);
assert.doesNotMatch(styleSource, /\.public-field-playback-rpm|playback-rpm-progress/);
assert.match(styleSource, /\.public-dock-strip-end \{ display: flex;[^}]*margin-left: auto; \}/);
assert.match(styleSource, /\.public-motor-viewport \.public-dock-strip-end \.viewport-cad-status \{[^}]*border: 0;[^}]*background: transparent;/);
assert.match(solvedFieldSource, /<div className="public-field-dock">\s*<div className="public-dock-strip">\s*\{viewControls\}\s*<div className="public-dock-strip-end">/);
assert.doesNotMatch(solvedFieldSource, /public-solved-field-toolbar/);
assert.match(styleSource, /\.public-solved-field-viewer \{ display: grid; grid-template-rows: minmax\(0,1fr\) auto;/);
assert.match(styleSource, /\.public-motor-viewport \.public-viewport-stage \{ inset: 0 0 var\(--viewport-dock-height\) 0; \}/);
assert.match(styleSource, /\.public-motor-viewport \.viewport-bottom-bar \{ position: absolute;[^}]*height: var\(--viewport-dock-height\);[^}]*border-top: 1px solid var\(--border-default\);/);
assert.match(styleSource, /\.viewport-dock-resize \{[^}]*bottom: calc\(var\(--viewport-dock-height\) - 5px\);[^}]*cursor: row-resize;/);
assert.match(styleSource, /\.public-motor-viewport \.viewport-bottom-bar \.viewport-controls button,\s*\.public-motor-viewport \.viewport-bottom-bar \.public-polarity-view button \{ min-width: 40px; height: 36px;[^}]*font-size: 13px; \}/);
// Percentages keep their unit apart from the number: its own column in the list.
assert.match(workspaceSource, /formatNumber\(ripple\.ripplePct\), ripple\.ripplePct === null \? '' : '%', false, ripple\.note \?\? undefined\)/);
// No current: ripple % is left out and the cogging swing shown (resultMetrics torqueRippleView).
assert.match(workspaceSource, /\{ripple\.ripplePct === null && resultRow\(ripple\.peakToPeakLabel, formatTorqueNm\(ripple\.peakToPeakNm\), 'N·m'/);
assert.doesNotMatch(workspaceSource, /result\.summary\.torque_ripple_pct/);
assert.equal((workspaceSource.match(/\{(?:hasTorque && )?rippleRows\}/g) ?? []).length, 2, 'Key results and Performance share the ripple rows');
assert.match(resultSummarySource, /ripple\.ripplePct === null\s*\? `\$\{ripple\.peakToPeakLabel\} \$\{formatTorqueNm\(ripple\.peakToPeakNm\)\} N·m`/);
assert.match(workspaceSource, /formatNumber\(result\.summary\.back_emf_thd_pct\), '%'\)/);
assert.doesNotMatch(workspaceSource, /(?:torque_ripple_pct|back_emf_thd_pct)\)\}%/);
assert.doesNotMatch(workspaceSource, /Validate on run/i);
assert.doesNotMatch(workspaceSource, /Local update/);
assert.doesNotMatch(motorCanvasSource, /title="Use the mouse wheel to zoom; drag to pan when zoomed"/);
assert.match(meshQualitySource, /2 \* Math\.sqrt\(3\) \* doubledArea/);
assert.match(meshQualitySource, /min_quality_threshold/);
assert.doesNotMatch(motorCanvasSource, /\[\.\.\.meshHitsRef\.current\]\.reverse\(\)/);
assert.match(motorCanvasSource, /displayMode === 'problems'/);
assert.match(fieldResultSource, /Flux-density field map/);
assert.match(fieldResultSource, />Heatmap</);
assert.match(fieldResultSource, />Field arrows</);
assert.doesNotMatch(fieldResultSource, />Field lines</);
assert.match(fieldResultSource, /public-field-result-airgap-overlay/);
assert.match(fieldResultSource, /hasAirgapOverlay/);
assert.match(fieldResultSource, /prepareMagnetOverlay/);
assert.match(fieldResultSource, /public-field-result-magnet is-/);
assert.match(fieldResultSource, /public-field-result-magnet-label/);
assert.match(fieldResultSource, /public-field-tooth-pole/);
assert.match(fieldResultSource, /public-field-result-pm-overlay.*is-reference/);
assert.match(fieldResultSource, /useViewportNavigation/);
assert.match(fieldResultSource, /ViewportNavigationControls/);
assert.match(fieldResultSource, /public-viewport-navigation-content/);
assert.match(fieldResultSource, /public-field-result-overlay-world/);
assert.match(fieldResultSource, /Math\.min\(FIELD_RASTER_SIZE \/ viewWidth, FIELD_RASTER_SIZE \/ viewHeight\)/);
// Small B arrows replace the flux lines and their few animated direction cues:
// sampled from each element's B (fieldArrows.ts) and drawn on the canvas.
assert.doesNotMatch(fieldResultSource, /sampleDirectionCues|public-field-direction-cue|contourPaths/);
assert.match(fieldResultSource, /buildFieldArrowMesh\(plot\.nodes_mm, plot\.triangles, plot\.element_bx_t, plot\.element_by_t\)/);
assert.match(fieldResultSource, /const spacing = fieldArrowSpacingMm\(prepared\.viewSize, density, zoom\);/);
assert.match(fieldResultSource, /visibleFieldArrowRect\(context\)/);
// The magnifier draws only the elements it shows, once per frame from the newest
// pointer position outside React; the probe finds its element through the grid.
assert.match(fieldResultSource, /drawFieldRegion\(\s*context,\s*prepared,/);
assert.match(fieldResultSource, /triangleGridItemsInRect\(grid, rect\)/);
assert.match(fieldResultSource, /if \(loupeFrameRef\.current !== null\) return;/);
assert.match(fieldResultSource, /loupePointRef\.current = \{ x, y \};/);
assert.match(fieldResultSource, /const record = locateFieldRecord\(prepared, worldX, worldY\);/);
assert.doesNotMatch(fieldResultSource, /triangleRecords\.find\(/);
assert.doesNotMatch(fieldResultSource, /setLoupePoint\(/);
assert.match(fieldResultSource, /Waiting for samples|Completed Magneto2D solution/);
assert.match(fieldResultSource, /visibleLayerLabel/);
assert.match(fieldResultSource, /probeEnabled\?: boolean/);
assert.match(fieldResultSource, /\|\| !probeEnabled/);
assert.match(solvedFieldSource, /probeEnabled=\{Boolean\(highResolutionPlot\) && !overlayActive && \(magnifier \|\| !probeSlot\)\}/);
assert.match(solvedFieldSource, /disabled=\{!densityAdjustable\}/);
assert.match(solvedFieldSource, /Playback uses medium arrow density/);
assert.match(materialWorkspaceSource, /<MaterialCurveChart key=\{model\.id\} model=\{model\}/);
assert.match(styleSource, /\.public-field-result-base \{[^}]*stroke: rgba\(255,255,255,\.018\)/s);
assert.match(styleSource, /\.public-field-result-line \{[^}]*stroke: #ffd166[^}]*stroke-width: \.28[^}]*opacity: 1[^}]*drop-shadow\(0 0 \.45px rgba\(255,145,0,\.9\)\)/s);
assert.match(styleSource, /\.public-field-result-magnet\.is-north \{ fill: #ef4444; \}/);
assert.match(styleSource, /\.public-field-result-magnet\.is-south \{ fill: #3b82f6; \}/);
assert.match(styleSource, /\.public-field-result-magnet-label \{[^}]*stroke-width: \.07;[^}]*font-size: 2px;[^}]*font-weight: 750;/s);
assert.match(styleSource, /\.public-field-result-pm-overlay\.is-reference \{ opacity: \.4; \}/);
// Field details share the playback row's one info popover with the composition note.
assert.match(solvedFieldSource, /<details className="public-field-physics-info">\s*<summary aria-label="Field details" title="Field details">i<\/summary>\s*<div className="public-field-summary-panel">[\s\S]*?className="public-field-summary-note">PM-only and Stator-only are separate nonlinear solves/);
assert.doesNotMatch(solvedFieldSource, /<details className="public-field-summary"/);
assert.match(styleSource, /\.public-field-physics-info > \.public-field-summary-panel \{ position: absolute;[^}]*bottom: calc\(100% \+ 8px\);/s);
assert.match(styleSource, /\.public-field-summary-panel \{[^}]*border-left: 2px solid var\(--accent-primary\)/s);
assert.doesNotMatch(styleSource, /public-field-direction-cue|public-field-direction-flow/);
assert.match(styleSource, /\.public-dock-strip \{[^}]*display: flex;/s);
assert.match(styleSource, /\.public-dock-strip \.public-solve-view-switch,[\s\S]*?gap: 5px; padding: 0; border: 0; background: transparent;/);
// The title bar spans the panel and stays put when the controls scroll; its
// selected tab is underlined, unlike the pill toggles below it.
assert.match(styleSource, /\.public-motor-viewport \.viewport-bottom-bar\.has-dock-strip > \.public-dock-strip \{ position: sticky; top: 0; flex: 0 0 calc\(100% \+ 32px\);[^}]*margin: 0 -16px;/);
assert.match(styleSource, /\.public-dock-strip \.public-solve-view-switch button \{ position: relative;[^}]*border: 0; border-radius: 0;/);
assert.match(styleSource, /\.public-dock-strip \.public-solve-view-switch button\[aria-pressed="true"\]::after \{ position: absolute;[^}]*height: 2px;[^}]*background: var\(--accent-primary\);/);
assert.doesNotMatch(styleSource, /\.public-dock-strip \.public-solve-view-switch button,\s*\.public-field-dock-controls/);
assert.match(styleSource, /\.public-field-dock-controls \.public-field-source-controls button::before \{[^}]*border-radius: 50%;[^}]*content: '';/);
assert.match(styleSource, /\.public-field-dock-controls \.public-field-source-controls button\[aria-pressed="true"\]::before \{[^}]*background: var\(--text-accent\);/);
assert.match(styleSource, /\.public-field-dock-controls \.public-field-source-controls button strong \{ font-weight: 600; \}/);
assert.match(styleSource, /\.public-field-dock-controls \.public-field-layer-controls button > i \{[^}]*border-radius: 50%;/);
assert.match(styleSource, /\.public-field-dock-controls \.public-field-layer-controls button\[aria-pressed="true"\] > i \{[^}]*background: var\(--text-accent\);[^}]*box-shadow: none;/);
assert.match(styleSource, /\.public-solved-field-canvas \.public-field-result-canvas > canvas \{ position: absolute; inset: 0; \}/);
assert.match(fieldResultSource, /className="is-mid">\{legendLabel\(\(legendScale\.minB \+ legendScale\.maxB\) \/ 2\)\}/);
assert.match(fieldResultSource, /value\.toFixed\(legendScale\.maxB < 1 \? 2 : 1\)/);
// The finished field view and the in-run preview carry the colour scale as a
// narrow vertical strip over the view's right edge, so the motor keeps the place
// the geometry and mesh views give it. It is not a bar across the bottom.
assert.match(styleSource, /\.public-solved-field-canvas \.public-field-result \{ flex-direction: row; \}/);
assert.match(styleSource, /\.public-field-result > \.public-field-result-legend \{ position: absolute; top: 0; right: 0; bottom: 0;[^}]*width: 62px;/);
assert.doesNotMatch(styleSource, /\.public-field-result > \.public-field-result-legend \{ position: absolute; right: 0; bottom: 0; left: 0;/);
assert.match(styleSource, /\.public-field-result > \.public-field-result-legend > \.public-field-scale > i \{[^}]*linear-gradient\(0deg,/);
assert.match(fieldResultSource, /if \(legendRect\.left >= boxRect\.right - 0\.5 \|\| legendRect\.top >= boxRect\.bottom - 0\.5\)/);
assert.match(styleSource, /\.public-solved-field-canvas \.public-field-result-legend,\s*\.public-viewport-stage-2d > \.public-field-result \.public-field-result-legend \{[^}]*flex: none[^}]*justify-content: center/s);
assert.doesNotMatch(styleSource, /\.public-solved-field-canvas \.public-field-result-legend \{[^}]*width: 10px/s);
assert.doesNotMatch(styleSource, /\.public-solved-field-canvas \.public-field-result-legend small \{ display: none; \}/);
assert.match(styleSource, /\.public-field-range-control \{/);
assert.match(styleSource, /\.public-field-probe \{/);
assert.match(styleSource, /@container \(max-width: 1040px\)/);
assert.doesNotMatch(styleSource, /\.public-solved-field-viewer:has\(\.public-field-layer-menu\[open\]\) \.public-viewport-nav-controls/);
assert.doesNotMatch(styleSource, /\.public-solved-field-viewer:has\(\.public-field-layer-menu\[open\]\) \.public-field-result-legend/);
assert.match(styleSource, /@container \(max-width: 720px\)/);
assert.match(solvedFieldSource, />Resultant</);
assert.match(solvedFieldSource, /<strong>PM<\/strong>/);
assert.match(solvedFieldSource, /<strong>Stator<\/strong>/);
assert.match(solvedFieldSource, />Flux density</);
assert.match(solvedFieldSource, />Airgap</);
assert.match(solvedFieldSource, />Field arrows</);
assert.match(solvedFieldSource, /'PM reference' : 'Magnets'/);
assert.match(solvedFieldSource, />Magnet labels</);
assert.match(solvedFieldSource, />Tooth poles</);
assert.match(solvedFieldSource, /fieldLineDensity/);
assert.match(solvedFieldSource, /FIELD_LINE_DENSITY_STOPS\.map\(\(stop\) => \(/);
assert.match(solvedFieldSource, /aria-pressed=\{displayedDensity === stop\}\s*disabled=\{!densityAdjustable\}/);
assert.match(solvedFieldSource, /\{showFieldLines && renderDensityControl\(\)\}/);
assert.doesNotMatch(solvedFieldSource, /<select[^>]*arrow density/);
assert.match(solvedFieldSource, /showAirgap=\{showAirgap\}/);
assert.match(solvedFieldSource, /airgapInnerRadiusMm=\{config\.rotor_layout === 'outer' \? undefined : rotorAirgapBoundaryRadiusMm\(config\)\}/);
assert.match(solvedFieldSource, /showMagnetPolarityLabels=\{showPoleLabels\}/);
assert.match(solvedFieldSource, /colorRangeMode=\{colorRangeMode\}/);
// One flux-density scale everywhere (0–2.0 T, magenta above, the stator steel's
// knee and saturation marked): a single sharp-corner element no longer sets the
// top of the colours. Fit view rescales a stopped, zoomed frame, never past 2.0 T.
assert.doesNotMatch(solvedFieldSource, /fieldPlaybackSweepMaxT|sweepScaleMaxT/);
assert.doesNotMatch(fieldResultSource, /'sweep'|const HEAT_COLORS/);
assert.match(fieldResultSource, /export type FieldColorRangeMode = 'fixed' \| 'viewport';/);
assert.match(fieldResultSource, /colorRangeMode = 'fixed',/);
assert.match(solvedFieldSource, /useState<FieldColorRangeMode>\('fixed'\)/);
assert.match(fieldResultSource, />\s*Fixed\s*<\/button>/);
// The field legend shows the fixed scale only: the viewer no longer offers Fixed / Fit view.
assert.doesNotMatch(solvedFieldSource, /^\s*showRangeControl\s*$/m);
assert.match(fieldResultSource, /fieldRangeForViewport\(prepared\.triangleRecords/);
assert.match(fieldResultSource, /drawHeat\(context, prepared, visibleRange \? fittedFluxScale\(visibleRange\.minB, visibleRange\.maxB\) : fixedScale\)/);
// The fixed scale is the view's own: 0–2.0 T, or the stator-only field's (#348).
assert.match(fieldResultSource, /fixedScale = FIXED_FLUX_SCALE,/);
assert.match(await readFile(path.join(frontendRoot, 'src/public/SolvedFieldViewer.tsx'), 'utf8'), /fixedScale=\{fixedFluxScaleFor\(drawnFieldSource\)\}/);
// A placeholder drawn while the stator field is solved keeps its own field's scale.
assert.match(await readFile(path.join(frontendRoot, 'src/public/SolvedFieldViewer.tsx'), 'utf8'), /const drawnFieldSource = exactVectorPlot \? source : heldVector \? heldVector\.source : armatureReferencePlot \? 'resultant' : source;/);
assert.match(fieldResultSource, /\|\| \(colorRangeMode === 'viewport' && highResolutionPlot\)/);
assert.match(fieldResultSource, /: raster\.colorScale \?\? \{ minB, maxB, overAboveT: null, fixed: false \};/);
assert.match(fieldResultSource, /className="is-over"[\s\S]*?&gt; \{legendScale\.overAboveT\.toFixed\(1\)\} T/);
assert.match(fieldResultSource, /className=\{`public-field-legend-tick is-\$\{tick\.label\}`\}/);
assert.match(solvedFieldSource, /statorSteelSaturationTicks\(config, materials\)/);
// A Fit-view colour range still disables Play (as does playback that is still being drawn, checked above).
assert.match(solvedFieldSource, /disabled=\{Boolean\(playbackUnavailableReason\) \|\| angleFrames\.length < 2 \|\| colorRangeMode === 'viewport' \|\| playbackPreparing\}/);
assert.match(workspaceSource, /<FieldResultPlot plot=\{fieldPlot\} ring=\{outerRotorRing\(config\)\} saturationTicks=\{statorSteelSaturationTicks\(config, materials\)\} \/>/);
assert.match(styleSource, /\.public-field-result-legend \.is-over b \{[^}]*background: #f43cf5;/);
assert.match(solvedFieldSource, /describeProbe=\{describeProbe\}/);
assert.match(fieldResultSource, /element_bx_t/);
assert.match(fieldResultSource, /element_by_t/);
assert.match(solvedFieldSource, /viewControls: ReactNode/);
assert.match(solvedFieldSource, /\{viewControls\}/);
// Controls sit in a dock below the field (field source and layers, then
// playback; zoom and field details are in its title bar), so nothing floats over the field.
assert.match(solvedFieldSource, /className="public-field-dock-controls"[\s\S]*?<details className="public-field-layer-menu"[^>]*>\s*<summary>More/);
assert.match(styleSource, /\.public-field-layer-menu > \.public-field-layer-controls \{ position: absolute; z-index: 20; bottom: calc\(100% \+ 8px\);/);
assert.match(styleSource, /@container \(max-width: 1040px\) \{\s*\.public-field-control-cluster > span \{ display: none; \}\s*\}/);
assert.doesNotMatch(styleSource, /\.public-field-overlay-cluster \{ display: none; \}/);
assert.match(solvedFieldSource, /className="public-field-dock-controls"[\s\S]*?<span>Field<\/span>[\s\S]*?<span>Show<\/span>[\s\S]*?renderDensityControl\(\)/);
assert.ok(solvedFieldSource.indexOf('className="public-field-summary-panel"') > solvedFieldSource.indexOf('<div className="public-field-dock">'), 'field details live in the dock, not on the canvas');
assert.match(solvedFieldSource, /navigationSlot=\{zoomSlot\}/);
assert.match(fieldResultSource, /return navigationSlot \? createPortal\(zoomControls, navigationSlot\) : zoomControls;/);
assert.match(styleSource, /\.public-field-dock-controls \{ display: flex; flex-wrap: wrap;/);
assert.match(styleSource, /\.public-dock-strip-end \.public-viewport-nav-controls \{ position: static;/);
assert.match(styleSource, /@container \(max-width: 720px\) \{[^@]*\.public-field-zoom-slot \.public-viewport-nav-controls > span \{ display: none; \}/);
assert.match(solvedFieldSource, /className="public-field-physics-info"/);
assert.match(solvedFieldSource, /Solving the zero-remanence rotor sweep locally/);
assert.doesNotMatch(solvedFieldSource, /public-field-stream-status|waiting for first stator frame/);
assert.doesNotMatch(styleSource, /\.public-field-stream-status/);
assert.doesNotMatch(solvedFieldSource, /className="public-field-loading-visual"/);
assert.doesNotMatch(styleSource, /public-field-loading-spin/);
assert.doesNotMatch(solvedFieldSource, /className="public-field-physics-note"/);
assert.match(solvedFieldSource, /showMagnets=\{showMagnets\}/);
assert.match(solvedFieldSource, /magnetReference=\{source === 'armature' && !overlayActive\}/);
// Stator + PM (#120): the PM-only field's lines in cyan over the stator field,
// with no flux-density map, matching arrows and a lines legend. Resultant is
// exclusive; PM and Stator are a pair that can be on alone or together.
assert.doesNotMatch(solvedFieldSource, />Stator \+ PM</);
assert.match(solvedFieldSource, /aria-pressed=\{view === 'resultant'\}/);
assert.match(solvedFieldSource, /className=\{`public-field-source-pair\$\{overlayActive \? ' is-both' : ''\}`\}/);
// PM arrows and the PM button are blue wherever PM shows, alone or with the
// stator, and Stator is always orange; any other field's arrows are light.
assert.match(solvedFieldSource, /pmLines=\{source === 'pm'\}/);
assert.match(fieldResultSource, /const primaryTone: FieldArrowTone = pmLines \? 'pm' : overlay \? 'stator' : 'field';/);
assert.match(fieldResultSource, /drawFieldArrowLayer\(context, prepared, fieldLineDensity, primaryTone, navigation\.scale\)/);
assert.match(fieldResultSource, /raster\.pmArrowsTinted \? raster\.lines : tintedArrowLayer\(raster\.lines, primaryTone\)/);
assert.match(styleSource, /\.public-field-dock \.public-field-dock-controls \.public-field-source-pair \.is-pm\[aria-pressed="true"\] \{ color: #5ed3f3;/);
assert.doesNotMatch(styleSource, /\.public-field-source-pair\.is-both \.is-pm/);
// Every hook in the field plot runs before it returns nothing for a plot without data.
assert.ok(
  fieldResultSource.indexOf('if (!prepared && !raster) return null;') > fieldResultSource.indexOf('useLayoutEffect(() => {'),
  'the plot returns early only after its last hook',
);
assert.match(solvedFieldSource, /aria-pressed=\{pmShown\} disabled=\{!pmAvailable\} onClick=\{\(\) => toggleSeparateField\('pm'\)\}/);
assert.match(solvedFieldSource, /aria-pressed=\{statorShown\} disabled=\{!magnetoCompositionAvailable\} onClick=\{\(\) => toggleSeparateField\('armature'\)\}/);
assert.match(solvedFieldSource, /selectSource\(nextPm && nextStator \? 'stator_pm' : nextPm \? 'pm' : nextStator \? 'armature' : 'resultant'\)/);
assert.match(solvedFieldSource, /const source: FieldSource = overlayActive \? 'armature' : view/);
assert.match(solvedFieldSource, /nearestFrame\(resultantFrames, descriptor\.angle_deg\)/);
assert.match(solvedFieldSource, /OVERLAY_ANGLE_TOLERANCE_DEG/);
assert.match(solvedFieldSource, /showHeatmap=\{showHeatmap && !overlayActive\}/);
assert.match(solvedFieldSource, /Off while PM and Stator are both shown: one \|B\| map cannot belong to both fields/);
assert.match(solvedFieldSource, /overlay=\{fieldLineOverlay\}/);
assert.match(solvedFieldSource, /loadVisualFrame\(nextOverlay, 'pm', overlayLayers\)/);
assert.match(solvedFieldSource, /if \(heldOverlayRaster\) shown\.add\(heldOverlayRaster\)/);
// The playback images' light arrows take the PM or stator colour by multiplying,
// which keeps their dark rims; the PM field's sit between the stator's rings.
assert.match(fieldArrowsSource, /globalCompositeOperation = 'multiply'/);
assert.match(fieldArrowsSource, /globalCompositeOperation = 'destination-in'/);
assert.match(fieldResultSource, /drawFieldArrowLayer\(context, overlayPrepared, fieldLineDensity, 'pm', navigation\.scale\)/);
assert.match(fieldResultSource, /tone === 'pm' \? FIELD_ARROW_RING_OFFSET\.pm : FIELD_ARROW_RING_OFFSET\.primary/);
// Stator + PM: one legend line above the view (colours and the stator lead),
// never over the motor; the longer notes are its tooltip.
assert.match(fieldResultSource, /<div className="public-field-lines-legend" aria-label="Field-arrow colours" title=\{linesLegendNote\}>/);
assert.match(fieldResultSource, /'Separate solves: in saturated steel the resultant is not their sum\.'/);
assert.match(fieldResultSource, /className=\{`public-field-result\$\{overlay \? ' has-lines-legend' : ''\}`\}/);
assert.match(styleSource, /\.public-field-lines-legend i \{ width: 16px; height: 8px; clip-path: polygon\(/);
assert.match(styleSource, /\.public-solved-field-canvas \.public-field-result\.has-lines-legend \{ flex-direction: column; \}/);
assert.match(styleSource, /\.public-solved-field-canvas \.public-field-lines-legend \{ position: static; order: -1;[^}]*white-space: nowrap; \}/);
assert.doesNotMatch(fieldResultSource, /<small>Separate solves/);
assert.match(fieldResultSource, /<span className="public-field-lead-short" aria-hidden="true">Stator \{leadElecDeg >= 0 \? 'leads' : 'lags'\} \{Math\.round\(Math\.abs\(leadElecDeg\)\)\}°<\/span>/);
assert.match(styleSource, /@container \(max-width: 440px\) \{\s*\.public-solved-field-canvas \.public-field-lines-legend \.public-field-lead-long \{ display: none; \}/);
assert.doesNotMatch(styleSource, /\.public-field-toolbar-groups \{ grid-column: 1 \/ -1; grid-row: 2;/);
// Field axes: each field's working-harmonic poles, the stator lead and the caption.
assert.match(solvedFieldSource, /fieldAxes=\{overlayActive \? fieldAxes : null\}/);
// The Stator + PM view notes the run's current angle: the stator field sits at 90° + γ.
assert.match(solvedFieldSource, /\.\.\.CLOCKWISE_FIELD_AXES,\s*currentAngleDeg: config\.solve_params\.excitation_mode === 'sinusoidal'/);
assert.match(solvedFieldSource, /setShowPoleLabels\(true\);\s*setShowToothPoles\(true\);/);
assert.match(fieldResultSource, /airgapHarmonic\(statorPolarityProfile, axisPolePairs\)/);
assert.match(fieldResultSource, /rotorNorthAxisDeg\(magnetOverlay, axisPolePairs\)/);
assert.match(fieldResultSource, /className="public-field-axis is-stator"/);
assert.match(fieldResultSource, /className="public-field-axis is-pm"/);
assert.match(fieldResultSource, /Stator \{leadElecDeg >= 0 \? 'leads' : 'lags'\} magnets by/);
assert.match(fieldResultSource, /The magnets are pulled after the stator field\./);
assert.match(fieldResultSource, /-pole-pair part gives no steady torque/);
// No caption over the motor: the arrows note is in the legend line's tooltip.
assert.doesNotMatch(fieldResultSource, /public-field-axes-caption/);
assert.doesNotMatch(styleSource, /public-field-axes-caption/);
assert.match(fieldResultSource, /strongestAirgapPolePairs\(statorPolarityProfile, axisPolePairs \* 4\)/);
assert.match(styleSource, /\.public-field-axis\.is-stator \{ stroke: #ffb547;/);
assert.match(styleSource, /\.public-field-axis \{ fill: none; stroke-width: \.8px;/);
assert.match(styleSource, /\.public-field-axis-shaft \{ stroke-dasharray: 4 3; \}/);
// Centre lines to the marked rotor arrow and the stator arrow ahead of it frame the lead angle.
assert.match(fieldResultSource, /polar\(axisRotorRadius \* 0\.62, arcRotorDeg\)/);
assert.match(fieldResultSource, /polar\(axisStatorRadius \* 1\.04, arcStatorDeg\)/);
assert.match(fieldResultSource, /className=\"public-field-axis-ray is-pm\" d=\{`M 0 0 L \$\{rayRotorX\} \$\{rayRotorY\}`\}/);
assert.match(fieldResultSource, /className=\"public-field-axis-ray is-stator\" d=\{`M 0 0 L \$\{rayStatorX\} \$\{rayStatorY\}`\}/);
// The lead label's \"?\" explains why 90° elec is not a right angle on screen.
assert.match(fieldResultSource, /<g className=\"public-field-axis-help\" transform=\{upright\(arcLabelX, arcLabelY\)\}>\s*<title>\{leadAngleExplanation\(leadElecDeg \?\? 0, axisPolePairs\)\}<\/title>/);
assert.match(styleSource, /\.public-field-axis-help \{ pointer-events: auto; cursor: help; \}/);
assert.match(fieldResultSource, /fieldAxisArrowPaths\(axisStatorRadius \* 1\.04, axisStatorRadius \* 1\.32, arcStatorDeg\)/);
assert.match(fieldResultSource, /fieldAxisArrowPaths\(axisRotorRadius \* 0\.62, axisRotorRadius \* 0\.96, arcRotorDeg\)/);
assert.match(solvedFieldSource, /nearestAirgapProfile/);
assert.match(solvedFieldSource, /armature\?\.airgap_profiles \?\? \[\]/);
assert.match(solvedFieldSource, /airgap_brbt: airgapProfile\?\.airgap_brbt \?\? solvedFrame\?\.airgap_brbt \?\? null/);
assert.match(solvedFieldSource, /const statorPolarityRotationDeg = source === 'armature'/);
assert.match(solvedFieldSource, /\? -mechanicalAngleDeg/);
assert.match(solvedFieldSource, /statorPolarityRotationDeg=\{statorPolarityRotationDeg\}/);
assert.match(fieldResultSource, /harmonic\.peakDeg \+ statorPolarityRotationDeg/);
assert.match(resultSummarySource, /Solver time is the wall-clock time for meshing, solving and building the result/);
assert.doesNotMatch(workspaceSource, /may sum parallel tasks/);
assert.match(solvedFieldSource, /setPlaying/);
assert.match(solvedFieldSource, /retainedPlot/);
assert.match(solvedFieldSource, /frameRequestsRef/);
assert.match(solvedFieldSource, /warmFieldResultPlot/);
assert.match(solvedFieldSource, /requestIdleCallback/);
assert.match(solvedFieldSource, /publicFieldPlaybackBufferFrames/);
assert.match(solvedFieldSource, /publicFieldPlaybackCacheFrames/);
assert.match(solvedFieldSource, /playbackLookaheadFrameIndices/);
assert.match(solvedFieldSource, /IDLE_BUFFER_FRAMES/);
assert.match(playbackTimingSource, /const bufferedFrames = publicFieldPlaybackBufferFrames\(rpm\) \+ 1/);
assert.match(playbackTimingSource, /PUBLIC_FIELD_PLAYBACK_LOOP_CACHE_FRAMES = 16/);
assert.match(solvedFieldSource, /const angleFrames = resultantFrames\.length > 0 \? resultantFrames : armatureFrames/);
assert.match(solvedFieldSource, /const streamingArmatureFrame = source === 'armature' && armatureBusy/);
assert.match(solvedFieldSource, /const electricalAngleDeg = streamingArmatureFrame\?\.angle_deg/);
assert.doesNotMatch(solvedFieldSource, /counterclockwisePlaybackFrames|frames\.slice\(1\)\.reverse\(\)|solvedElectricalAngleDeg - 360/);
assert.match(solvedFieldSource, /Play field clockwise/);
// The electrical angle rides on the position readout; the mechanical angle and
// the clockwise direction are in the field details, and the frame status shows
// only while frames are still loading.
assert.match(solvedFieldSource, /\{shownElectricalAngleDeg\.toFixed\(1\)\}° elec<span/);
assert.match(solvedFieldSource, /<div><dt>Playback<\/dt><dd>Clockwise<\/dd><\/div>/);
assert.doesNotMatch(solvedFieldSource, /MAX_CACHED_FRAMES/);
assert.match(solvedFieldSource, /window\.requestAnimationFrame\(animate\)/);
assert.match(solvedFieldSource, /advancePlaybackElectricalAngle/);
assert.match(solvedFieldSource, /const nextIndex = positionSliderFrameIndex\(angleFrames, angleDeg, playbackSpan\)/);
assert.match(solvedFieldSource, /playbackCycleSpanDeg/);
assert.match(solvedFieldSource, /normalizePlaybackElectricalAngle/);
assert.match(solvedFieldSource, /for \(const preloadIndex of preloadIndices\)/);
// #59: a Preview window loops in order when played.
assert.match(solvedFieldSource, /playbackSpan\.windowed\s*\? advanceWindowPlaybackAngle\(/);
assert.match(solvedFieldSource, /windowPlaybackFrameIndex\(angleFrames, nextPlaybackAngleDeg, playbackSpan\)/);
// #59: dragging loads only the newest position, preloads nothing until it rests,
// and keeps the last drawn frame (with its magnet angle) while the next decodes.
assert.match(solvedFieldSource, /frameLoaderRef\.current\.request\(\(\) => loadVisualFrame\(descriptor, source\)\)/);
assert.match(solvedFieldSource, /if \(angleFrames\.length < 2 \|\| \(scrubbing && !playing\)\) return;/);
assert.match(solvedFieldSource, /scrubNeighbourIndices\(angleFrames\.length, boundedIndex, scrubDirection, !playbackSpan\.windowed\)/);
assert.match(solvedFieldSource, /const heldFrame = !activeRaster && !partialRaster && !exactVectorPlot && heldRaster\?\.source === source/);
assert.match(solvedFieldSource, /if \(heldRaster\) shown\.add\(heldRaster\.raster\);/, 'a held frame is never closed while on screen');
assert.match(solvedFieldSource, /magnetRotationDeg=\{mechanicalAngleDeg\}/);
// Solve-page updates are a thin banner under the top bar, in the page flow, so
// they never cover the motor view's tabs (owner QA of #64).
assert.match(workspaceSource, /<div className="public-solve-stage">\s*\{\/\*[^]*?\*\/\}\s*\{transientNotice && \(\s*<div className="public-solve-banner" role="status">/);
assert.doesNotMatch(workspaceSource, /public-solve-toast/);
assert.doesNotMatch(styleSource, /public-solve-toast/);
assert.match(styleSource, /\.public-solve-stage > \.public-solve-workspace \{\s*flex: 1 1 auto;/);
assert.doesNotMatch(styleSource.match(/\.public-solve-banner \{[^}]*\}/)?.[0] ?? '', /position: (absolute|fixed)/, 'the banner takes its own space');
// Each selected layer is decoded separately, including just the PM arrows in Stator + PM.
assert.match(playbackRasterizerSource, /layers\.mesh && \(requestedLayers & FieldRasterLayer\.Mesh\) \? load\(layers\.mesh\.artifact_id\)/);
assert.match(solvedFieldSource, /requestedDescriptor\.playback_frame,\s*requestedLayers,/);
assert.match(solvedFieldSource, /const overlayLayers = showFieldLines \? FieldRasterLayer\.Lines : 0;/);
assert.match(solvedFieldSource, /<RpmField\s+value=\{playbackRpm\}\s+min=\{PUBLIC_FIELD_PLAYBACK_MIN_RPM\}\s+max=\{PUBLIC_FIELD_PLAYBACK_MAX_RPM\}\s+label="Speed"\s+ariaLabel="Playback speed \(RPM\)"/);
assert.doesNotMatch(solvedFieldSource, /type="range"[^>]*Playback speed/);
assert.doesNotMatch(solvedFieldSource, /PLAYBACK_RATES|PlaybackRate|Field playback speed/);
assert.match(playbackTimingSource, /PUBLIC_FIELD_PLAYBACK_MIN_RPM = 0\.1;/);
assert.match(playbackTimingSource, /PUBLIC_FIELD_PLAYBACK_MAX_RPM = 100/);
assert.match(playbackTimingSource, /PUBLIC_FIELD_PLAYBACK_DEFAULT_RPM = 5/);
assert.match(workspaceSource, /const \[animationRpm, setAnimationRpm\] = useState\(20\)/);
// Slot and phase badges sit on the yoke behind the slot, clear of the current marks.
assert.match(motorCanvasSource, /const yokeInside = data\.metadata\.rotor_layout === 'outer'/);
assert.match(styleSource, /\.has-dimension-readout \.public-viewport-stage-2d \{ left: 262px; \}/);
assert.doesNotMatch(appSource, /Analysis complete\. Inspect the solved field/);
assert.match(playbackTimingSource, /PUBLIC_FIELD_PLAYBACK_MAX_LOADED_FPS = 30/);
assert.match(solvedFieldSource, /playbackStrideFrameIndex\(/);
assert.match(solvedFieldSource, /evictRasters\(nextCache, rasterCacheLimitRef\.current, keptRasterKeys\(key\), retireRaster\)/);
assert.match(playbackTimingSource, /if \(rpm >= 60\) return 14/);
assert.match(playbackTimingSource, /if \(rpm >= 15\) return 10/);
assert.match(solvedFieldSource, /const cacheLimit = publicFieldPlaybackCacheFrames\(playbackRpm\)/);
assert.match(styleSource, /\.public-field-playback \{[^}]*grid-template-columns: 38px minmax\(180px,1fr\) 176px minmax\(238px,auto\) 28px/);
// Playback speed is a small number field (typed, or stepped with the arrows), the
// same height as the play button.
assert.match(styleSource, /\.public-rpm-field \{[^}]*display: inline-flex;[^}]*min-height: 36px;/);
assert.match(styleSource, /\.public-rpm-field input \{[^}]*width: 54px;[^}]*font-variant-numeric: tabular-nums;/);
assert.match(rpmFieldSource, /type="number"/);
assert.match(rpmFieldSource, /inputMode=\{min < 1 \? 'decimal' : 'numeric'\}/);
assert.match(rpmFieldSource, /step=\{nativeRpmStep\(min\)\}/);
assert.match(rpmFieldSource, /onChange\(clampRpm\(parsed, min, max\)\)/);
assert.match(rpmFieldSource, /const next = steppedRpm\(value, parsed, min, max\);/);
assert.match(rpmFieldSource, /event\.shiftKey/);
assert.match(rpmFieldSource, /commit\(event\.currentTarget\.value\);/);
assert.match(rpmFieldSource, /cancelledRef\.current = true;\s+onChange\(valueBeforeEditRef\.current\);/);
assert.match(solvedFieldSource, /Buffering next frame/);
assert.match(solvedFieldSource, /DETAIL_VIEWPORT_SCALE/);
assert.match(solvedFieldSource, /detailRequestRef/);
assert.match(solvedFieldSource, /replaceDetailRaster/);
assert.match(solvedFieldSource, /renderDetail\(source, descriptor\.playback_frame\)/);
assert.match(solvedFieldSource, /Prefer exact solver vectors for a stopped, zoomed frame/);
assert.match(solvedFieldSource, /loadNumericalDetail\(\)\.then/);
assert.match(solvedFieldSource, /loadedNumericalDetail \|\| detailRequestRef\.current !== requestId/);
assert.match(solvedFieldSource, /highResolutionPlot=\{highResolutionPlot\}/);
assert.match(solvedFieldSource, /onViewportScaleSettled=\{setFieldViewportScale\}/);
assert.match(fieldResultSource, /preparedFieldPlotCache/);
assert.match(fieldResultSource, /cachedFieldPlot/);
assert.match(fieldResultSource, /FIELD_RASTER_SIZE/);
assert.match(fieldResultSource, /DETAIL_RENDER_SCALE/);
assert.match(fieldResultSource, /useVectorDetail/);
assert.match(fieldResultSource, /baseScale \* navigation\.scale/);
assert.match(fieldResultSource, /navigation\.pan\.x \* pixelRatio/);
assert.match(fieldResultSource, /onViewportScaleSettled/);
assert.match(fieldResultSource, /context\.imageSmoothingQuality = 'high'/);
assert.match(fieldResultSource, /canvas\.dataset\.renderMode = 'vector-detail'/);
assert.match(fieldResultSource, /\? 'detail-raster'/);
assert.match(fieldResultSource, /renderedLayers/);
assert.match(fieldResultSource, /context\.drawImage/);
assert.match(motorCanvasSource, /useViewportNavigation/);
assert.match(motorCanvasSource, /ViewportNavigationControls/);
assert.match(motorCanvasSource, /navigation\.scale/);
assert.match(motorCanvasSource, /navigation\.pan\.x/);
assert.match(viewportNavigationSource, /onWheel/);
assert.match(viewportNavigationSource, /Math\.exp\(-event\.deltaY \* 0\.0012\)/);
assert.match(viewportNavigationSource, /setPointerCapture/);
assert.match(viewportNavigationSource, /releasePointerCapture/);
assert.match(viewportNavigationSource, /PAN_UNLOCK_SCALE/);
assert.match(viewportNavigationSource, /const MIN_SCALE = 0\.5/);
assert.match(viewportNavigationSource, /const DEFAULT_SCALE = 1/);
assert.match(viewportNavigationSource, /useState\(DEFAULT_SCALE\)/);
assert.match(viewportNavigationSource, /setScale\(DEFAULT_SCALE\)/);
assert.match(viewportNavigationSource, /anchoredZoomPan\(current, scale, nextScale, anchor\)/);
assert.match(viewportNavigationSource, /viewportTransformOrigin\(rect\.width, rect\.height, frame \?\? undefined\)/);
assert.match(motorCanvasSource, /useViewportNavigation\(undefined, navigationFrame, sectorForSize, ringKey\(ring\)\)/);
// Every motor opens on the fit; only a view already in the sector re-frames a new ring.
assert.match(viewportNavigationSource, /if \(!sectorActiveRef\.current\) return undefined;\s*resetTurntable\(\);/);
assert.match(viewportNavigationSource, /fitSubject = 'motor'/);
assert.match(viewportNavigationSource, /Fit \$\{fitSubject\} to view/);
assert.match(styleSource, /\.public-viewport-navigation\.is-pannable \{ cursor: grab; \}/);
assert.match(styleSource, /\.public-viewport-nav-controls \{/);
assert.match(styleSource, /\.public-coilem-shell \.design-workspace\.is-viewport-expanded \{[^}]*padding: 0;/);
assert.match(styleSource, /\.public-coilem-shell \.design-workspace\.is-viewport-expanded \.public-parameter-panel,[\s\S]*?\.design-workspace-health \{ display: none; \}/);
assert.match(styleSource, /\.public-solve-workspace\.is-viewport-expanded \.public-solve-setup,[\s\S]*?\.public-run-plan \{ display: none; \}/);
assert.match(styleSource, /\.design-workspace\.is-viewport-expanded \.public-3d-part-toggles,[\s\S]*?\.public-solve-workspace\.is-viewport-expanded \.public-3d-part-toggles \{[\s\S]*?top: 16px;[\s\S]*?left: 112px;/);
assert.match(styleSource, /\.public-viewport-expand \{/);
assert.match(styleSource, /\.public-motor-viewport \.viewport-bottom-bar \{[^}]*bottom: 0;/);
assert.match(styleSource, /\.public-winding-layout > header,\s*\.public-winding-layout \.wl-body \{\s*width: min\(100%, 1180px\);\s*margin-inline: auto;/);
// Narrow, the ring fits the top half and the paths take the bottom half and scroll.
assert.match(styleSource, /\.public-winding-layout \.wl-ring \{ flex: 1 1 50%; min-height: 0; \}/);
// Wide, the ring sits left and the paths right, both full height, laid out by the
// view's own width.
assert.match(windingLayoutSource, /<div className="wl-body">\s*\{\/\* The stator as a ring/);
assert.match(styleSource, /\.public-winding-layout \{[^}]*container-type: inline-size;/);
assert.match(styleSource, /@container \(min-width: 720px\) \{\s*\.public-winding-layout \.wl-body \{ flex-direction: row; \}[\s\S]*?\.public-winding-layout \.wl-paths \{[^}]*border-left: 1px solid var\(--border-subtle\);/);
// The wiring takes the room under its heading, centred in it. Where it cannot be
// drawn readably there, the section scrolls down to it; the solver note opens
// above it, never on it.
assert.match(styleSource, /\.public-winding-layout \.wl-paths \{[^}]*display: flex;[^}]*flex-direction: column;[^}]*overflow-x: hidden;\s*overflow-y: auto;/);
assert.match(styleSource, /\.public-winding-layout \.wl-paths-content \{[^}]*flex: 1 0 auto;[^}]*overflow-x: auto;\s*overflow-y: hidden;/);
// The room is read from the section, so a drawing that scrolls does not change
// its own room, and is never taken as less than a readable minimum.
assert.match(windingLayoutSource, /const top = panel\.getBoundingClientRect\(\)\.top - section\.getBoundingClientRect\(\)\.top \+ section\.scrollTop;/);
assert.match(windingLayoutSource, /Math\.max\(WIRING_MIN_ROOM, section\.clientHeight - top\) - 2 \* WIRING_FIT_MARGIN/);
assert.match(windingLayoutSource, /observer\.observe\(section\);\s*observer\.observe\(panel\);/);
assert.match(windingLayoutSource, /\{unevenNote \? <span className="wl-uneven">\{unevenNote\}<\/span> : null\}\s*\{\/\* The wiring fills the room under the heading/);
assert.match(styleSource, /\.public-winding-layout \.wl-wiring \{ display: block; flex: none; margin: auto; overflow: visible; \}/);
assert.doesNotMatch(styleSource, /\.wl-phase-list|\.wl-phase-row|\.wl-phase-tag/);
assert.match(styleSource, /\.public-winding-layout \.wl-chips \{[^}]*flex: 1 0 100%;[^}]*flex-wrap: nowrap;/);
assert.match(styleSource, /\.public-winding-layout \.wl-paths-help \{[^}]*align-self: center;[^}]*max-width: 460px;/);
assert.match(styleSource, /\.public-winding-layout \.wl-paths-help-toggle \{[^}]*font: 600 10px var\(--font-ui\);/);
assert.doesNotMatch(styleSource, /\.wl-paths-info/);
assert.match(styleSource, /\.public-winding-layout \.wl-wiring-wire \{ fill: none;/);
assert.match(playbackRasterizerSource, /navigator\.hardwareConcurrency/);
assert.match(playbackRasterizerSource, /new Worker\(new URL\('\.\/fieldPlaybackWorker\.ts'/);
assert.match(playbackRasterizerSource, /\/solve\/playback-frame\//);
assert.match(playbackRasterizerSource, /createImageBitmap/);
assert.match(playbackRasterizerSource, /renderRasterLayers/);
assert.match(playbackRasterizerSource, /renderDetail/);
assert.match(playbackRasterizerSource, /composition\.detail/);
assert.match(playbackRasterizerSource, /vectorCues: composition\.vector_cues \?\? \[\]/);
assert.match(playbackWorkerSource, /new OffscreenCanvas/);
assert.match(playbackWorkerSource, /const MEDIUM_CONTOUR_LEVEL_STRIDE = 2/);
assert.match(playbackWorkerSource, /index % MEDIUM_CONTOUR_LEVEL_STRIDE === 0/);
assert.match(playbackWorkerSource, /segment_bx_t/);
assert.match(playbackWorkerSource, /segment_by_t/);
assert.match(playbackWorkerSource, /vectorCues/);
assert.match(playbackWorkerSource, /sampleFieldArrows\(arrowMesh, spacing, source === 'pm' \? FIELD_ARROW_RING_OFFSET\.pm : FIELD_ARROW_RING_OFFSET\.primary\)/);
assert.doesNotMatch(playbackWorkerSource, /strokeStyle = '#ffd166'/);
assert.match(playbackWorkerSource, /transferToImageBitmap/);
assert.match(playbackWorkerSource, /Field frame request failed with HTTP/);
assert.doesNotMatch(playbackWorkerSource, /synthetic|interpolat/i);
assert.match(modelSource, /coilem\.field_playback\.v1/);
assert.match(modelSource, /coilem\.field_playback\.v2/);
assert.match(modelSource, /layered-webp-v1/);
assert.match(modelSource, /layered-raster-v1/);
assert.match(solvedFieldSource, /playbackDescriptors/);
assert.match(solvedFieldSource, /normalizeFieldPlaybackManifest/);
assert.match(playbackContractSource, /NormalizedFieldPlaybackSequence/);
assert.match(playbackContractSource, /manifest\.schema_version === 'coilem\.field_playback\.v1'/);
assert.match(playbackContractSource, /manifest\.schema_version !== 'coilem\.field_playback\.v2'/);
assert.match(playbackContractSource, /layerIdForRole\(layers, 'geometry'\)/);
assert.match(playbackContractSource, /layerIdForRole\(layers, 'scalar'\)/);
assert.match(playbackContractSource, /layerIdForRole\(layers, 'contours'\)/);
assert.match(playbackContractSource, /visual\.detail_layers/);
assert.match(playbackContractSource, /manifest\.numerical_snapshots\.length === manifest\.frames\.length/);
assert.match(playbackContractSource, /numerical_artifact: numericalSnapshots\[index\]/);
assert.match(solvedFieldSource, /frame\.numerical_artifact\?\.artifact_id \?\? composition\.base\.artifact_id/);
assert.doesNotMatch(playbackContractSource, /synthetic|interpolat/i);
assert.match(modelSource, /magneto2d_exact_br_zero/);
assert.match(solvedFieldSource, /Loading solved field frame/);
assert.match(apiSource, /getPublicFieldFrame/);
assert.match(apiSource, /runPublicArmatureField/);
assert.match(apiSource, /streamPublicArmatureField/);
assert.match(apiSource, /\/solve\/field-composition\/armature\/stream/);
assert.match(waveformSource, /export interface WaveformSeries/);
assert.match(motorCanvasSource, /isRotorRegion/);
assert.match(motorCanvasSource, /windingToken/);
assert.match(motorCanvasSource, /pointInPolygon/);
assert.match(motorCanvasSource, /componentSelectionFromRegion/);
assert.match(motorCanvasSource, /rotatePoint\(point, -rotorAngleDeg\)/);
assert.match(motorCanvasSource, /const rotorAngleRad = -rotorAngleDeg \* Math\.PI \/ 180/);
assert.match(motorCanvasSource, /const rotateRotor = rotorElements\[index\] === 1/);
assert.match(motorCanvasSource, /drawMesh\(\s*context,\s*mesh,\s*rect\.width,\s*rect\.height,\s*rotorAngleDeg,\s*navigation\.scale/s);
assert.match(motorCanvasSource, /const uniqueEdges = new Set<string>\(\)/);
assert.match(motorCanvasSource, /triangleEdges\.forEach/);
assert.doesNotMatch(motorCanvasSource, /edgeStride/);
assert.match(motorThreeSource, /buildWindingHarness/);
assert.match(motorThreeSource, /Star point \(wye\)/);
assert.match(motorThreeSource, /Drive lead terminal/);
assert.match(workspaceSource, /Open design file/);
assert.match(workspaceSource, /Save design file/);
assert.match(workspaceSource, /public-project-menu/);
assert.match(appSource, /parseDesignFile/);
// The solve request's config serializer, shared by Solve and the Performance map (#142).
const publicRequestSource = await readFile(path.join(frontendRoot, 'src/public/publicRequest.ts'), 'utf8');
assert.match(appSource, /import \{ asPublicConfig \} from '\.\/publicRequest'/);
// Cogging serialization for both solvers is exercised by test-cogging-view.mjs.
assert.match(publicRequestSource, /thd_analysis: thdAnalysis/);
assert.match(publicRequestSource, /solve_quality === 'standard'/);
assert.match(publicRequestSource, /solve_quality === 'fine'/);
assert.match(appSource, /saveDesignFileAs/);
assert.match(styleSource, /\.public-project-menu/);
assert.match(motorThreeSource, /OrbitControls/);
assert.match(motorThreeSource, /THREE\.Raycaster/);
assert.match(motorThreeSource, /publicMotorSelection/);
assert.match(motorThreeSource, /applyExplosion\(displayedExplosion\)/);
assert.match(motorThreeSource, /shaftGroup\.position\.z = 4\.25 \* station/);
assert.match(motorThreeSource, /rotation\.z = -rotorAngleDeg/);
assert.match(motorThreeSource, /Interactive 3D motor view/);
assert.match(motorThreeSource, /flat_buried_magnet_shape === 'legacy_arc'/);
assert.match(motorThreeSource, /Legacy curved magnet/);
assert.match(workspaceSource, /progressPercent/);
assert.match(workspaceSource, /Live solve status/);
assert.match(workspaceSource, /Waiting for samples/);
assert.match(workspaceSource, /Analysis is still running/);
assert.match(workspaceSource, /Building selected results, field plots/);
assert.match(workspaceSource, /Building waveform from solved fields/);
assert.match(workspaceSource, /BackEMFHarmonicSpectrum/);
// The Back EMF spectrum is a vertical column chart like an FFT plot, with
// per-column hover/focus details; the table keeps every value (#110).
assert.match(workspaceSource, /function HarmonicSpectrumChart\(/);
assert.match(workspaceSource, /<HarmonicSpectrumChart harmonics=\{analysis\.harmonics\} compact=\{compact\} \/>\s*<div className="public-harmonic-table"/);
assert.match(workspaceSource, /className=\{`public-harmonic-column\$\{activeIndex === index \? ' is-active' : ''\}`\}\s*role="img"\s*tabIndex=\{0\}/);
assert.doesNotMatch(workspaceSource, /public-harmonic-bar/);
assert.match(styleSource, /\.public-harmonic-column-bar \{[^}]*width: min\(24px, 62%\);[^}]*border-radius: 4px 4px 0 0;/);
assert.match(workspaceSource, /H1–H/);
assert.match(workspaceSource, /Line AB THD H12/);
assert.match(workspaceSource, /periodic no-load flux-linkage DFT/);
// Empty with a shimmer until progress starts; finalizing keeps the reached bar and adds a shimmer (#53).
assert.match(workspaceSource, /progress-track\$\{progressStarted \? '' : ' is-waiting'\}\$\{finalizing \? ' is-finishing' : ''\}/);
assert.match(styleSource, /\.progress-track\.is-waiting::after/);
assert.match(workspaceSource, /window\.setInterval/);
assert.match(workspaceSource, /const runReadinessTone: StatusTagTone = solveInProgress \|\| busy === 'mesh'\s*\? 'running'/);
assert.match(styleSource, /\.public-status-tag\.is-running \.public-status-tag-pill i \{ animation: public-status-tag-pulse/);
assert.match(solveProgressSource, /packaging_results/);
assert.match(solveProgressSource, /saving_run/);
assert.match(solveProgressSource, /solver_timing/);
assert.match(workspaceSource, /Three-phase back EMF/);
assert.match(workspaceSource, /state === 'live' \? 'Live' : 'Completed'/);
assert.match(workspaceSource, /const yTickValues = \[maxY, yMiddle, minY\]/);
assert.match(workspaceSource, /public-live-chart-y-value/);
assert.match(workspaceSource, /formatCompactAxisValue\(tickValue, ySpan\)/);
assert.match(workspaceSource, /\(\(maxY - value\) \/ ySpan\)/);
assert.doesNotMatch(workspaceSource, /Math\.max\(maxY - minY, 1\)/);
assert.match(styleSource, /\.public-live-chart svg \.public-live-chart-y-value/);
assert.match(workspaceSource, /Completed solver results/);
assert.match(workspaceSource, /Completed result plots/);
assert.match(workspaceSource, /state="complete" positionLink=\{positionLink\} label="Torque"/);
assert.match(workspaceSource, /state="complete" positionLink=\{positionLink\} label="Three-phase back EMF"/);
assert.match(workspaceSource, /state="complete" label="Cogging torque"/);
assert.match(workspaceSource, /Resize completed results panel/);
assert.match(workspaceSource, /role="separator"/);
assert.match(workspaceSource, /window\.addEventListener\('pointermove', handlePointerMove\)/);
assert.match(workspaceSource, /onKeyDown=\{handleRunPlanResizeKey\}/);
// "Solver waveforms" heads the plots, after the metrics and Motor constants (#110).
assert.match(workspaceSource, /<span className="public-section-kicker">Completed results<\/span>\s*<button/);
assert.match(workspaceSource, /<MotorConstants summary=\{result\.summary\} connection=\{runConnection\(result\)\} \/>[\s\S]*?className="public-result-list-toggle"[\s\S]*?<strong className="public-completed-waveforms-heading">Solver waveforms<\/strong>\s*<div className="public-compact-result-tabs"/);
// Completed results open on four key numbers (average torque, ripple, back EMF,
// Kt); one toggle shows the full performance and motor-constant tables.
assert.match(workspaceSource, /const \[showAllResults, setShowAllResults\] = useState\(false\);/);
assert.match(workspaceSource, /<h3 id=\{resultsHeadingId\}>Key results<\/h3>/);
assert.match(workspaceSource, /\{showKt && constants && resultRow\('Kt torque constant', constants\.kt\.text, constants\.kt\.unit\)\}/);
assert.match(workspaceSource, /aria-expanded=\{showAllResults\}\s*aria-controls=\{allResultsId\}/);
assert.match(workspaceSource, /\{showAllResults \? 'Show fewer' : `All \$\{allResultCount\} results`\}/);
// The count includes every row of the motor constants table: six, and Torque–λdq when the run has it.
assert.match(workspaceSource, /constants \? 6 \+ \(dqAgreement\(result\.summary\.dq_flux_linkage\)\.status !== 'unavailable' \? 1 : 0\) : 0/);
assert.equal(motorConstantsComponentSource.match(/<Value item=\{view\.\w+\}/g).length, 6);
// The Analysis setup panel resizes the same way from its right edge (#110).
assert.match(workspaceSource, /Resize analysis setup panel/);
assert.match(workspaceSource, /onKeyDown=\{handleSetupResizeKey\}/);
assert.match(workspaceSource, /onPointerDown=\{handleSetupResizeStart\}/);
assert.match(workspaceSource, /onDoubleClick=\{\(\) => setSetupWidth\(null\)\}/);
assert.match(workspaceSource, /if \(panel === 'setup'\) setSetupWidth\(clampSetupWidth\(startWidth \+ event\.clientX - startX\)\)/);
assert.match(styleSource, /\.public-solve-setup-resizer \{ right: -8px; \}/);
assert.match(styleSource, /\.public-run-plan-resizer,\s*\.public-solve-setup-resizer \{ display: none; \}/);
assert.match(workspaceSource, /const RUN_PLAN_ACTIVE_WIDTH = 440/);
assert.match(workspaceSource, /setRunPlanWidth\(\(currentWidth\) => Math\.max/);
assert.match(workspaceSource, /runPlanScrollRef\.current\?\.scrollTo/);
assert.match(workspaceSource, /onClick=\{meshNeeded \? onGenerateMesh : busy === 'solve' \? onCancelSolve : busy === 'field' \? onCancelArmatureField : handleStartSolve\}/);
assert.match(workspaceSource, /solveInProgress \? ' is-run-plan-focused'/);
assert.match(styleSource, /\.public-run-plan-resizer/);
assert.match(styleSource, /cursor: col-resize/);
assert.match(styleSource, /\.public-run-plan \{[\s\S]*?width \.32s cubic-bezier/);
assert.match(styleSource, /\.public-solve-workspace\.is-run-plan-focused \.public-run-plan/);
assert.match(appSource, /setLiveCurves\(\(current\) => withLiveSolveProgress\(current, nextProgress\)\)/);
assert.match(appSource, /setBusy\('solve'\);[\s\S]{0,260}solveViewMemory\.field = \{ \.\.\.solveViewMemory\.field, magnifier: false \}/);
assert.match(appSource, /const solveRequestId = useRef\(0\)/);
assert.match(appSource, /const solveResultBeforeRun = useRef<\{ value: SolveResult \| null \} \| null>\(null\)/);
assert.match(appSource, /solveResultBeforeRun\.current = \{ value: result \}/);
assert.match(appSource, /restoreSolveResultBeforeRun/);
const cancelSolveBlock = appSource.slice(
  appSource.indexOf('const cancelSolve'),
  appSource.indexOf('const reset ='),
);
assert.match(cancelSolveBlock, /solveRequestId\.current \+= 1/);
assert.match(cancelSolveBlock, /The previous completed result is still available/);
// The top bar is a flush 46 px strip with 30 px controls and one backend chip.
assert.match(workspaceSource, /title=\{`Local backend: \$\{connectionStatus === 'online' \? 'ready'/);
assert.match(workspaceSource, /<span className="status-text">Local\{connectionStatus === 'online' \? '' : connectionStatus === 'checking' \? ' · checking' : ' · offline'\}<\/span>/);
assert.doesNotMatch(workspaceSource, /public-backend-select/);
assert.match(styleSource, /--public-topbar-height: 46px;/);
assert.match(styleSource, /\.public-coilem-shell \.public-coilem-topbar \{[^}]*height: var\(--public-topbar-height\);[^}]*margin: 0;[^}]*border-bottom: 1px solid var\(--border-subtle\);[^}]*border-radius: 0;/);
assert.match(styleSource, /\.public-coilem-shell \.workflow-stage-shell \{ height: calc\(100vh - var\(--public-topbar-height, 46px\)\);/);
assert.match(styleSource, /\.public-coilem-shell \.stepper-step \{[^}]*height: 30px;/);
assert.match(styleSource, /\.public-coilem-shell \.project-chip \{[^}]*height: 30px;/);
assert.match(styleSource, /\.public-run-history-button \{ display: grid; width: 30px; height: 30px;/);
assert.doesNotMatch(styleSource, /100vh - 78px\)\); min-height: 0; background: var\(--bg-canvas\)/);
assert.doesNotMatch(workspaceSource, /Loopback API · no account required/);
assert.match(appSource, /issue\.suggestion/);
assert.match(workspaceSource, /connectionStatus === 'checking'/);
assert.match(appSource, /const \[showLanding, setShowLanding\] = useState\(!initialNewDesign && !initialExample\)/);
assert.match(appSource, /<PublicLanding/);
assert.match(appSource, /const \[blankDesign, setBlankDesign\] = useState\(initialNewDesign\)/);
assert.match(appSource, /setDesignName\('New Design'\)/);
assert.match(appSource, /setGeometry\(null\)/);
assert.match(appSource, /workflowDisabled/);
assert.match(workspaceSource, />New Design</);
assert.match(workspaceSource, /workflowDisabled \|\| \(!step\.available && !active\)/);
assert.match(workspaceSource, /aria-label="Blank design canvas"/);
assert.match(appSource, /geometryBlocksSolve = view === 'design' && \(geometryStale \|\| Boolean\(geometry\?\.validation_errors\.length\)\)/);
assert.match(appSource, /step === 'solve' && \(geometryBlocksSolve \|\|/);
assert.match(workspaceSource, /const solveAvailable = !props\.blankDesign && buildComplete && !props\.designInputInvalid && !props\.geometryBlocksSolve/);
assert.match(workspaceSource, /solveAvailable=\{solveAvailable\}/);
assert.match(workspaceSource, /onNext=\{solveAvailable \? \(\) => props.onStepChange\('solve'\) : undefined\}/);
assert.match(workspaceSource, /const \[draftValue, setDraftValue\] = useState\(\(\) => unset \? '' : String\(value\)\)/);
assert.match(workspaceSource, /onBlur=\{\(\) => \{ commitDraft\(\); fieldFocus\?\.setField\(null\); \}\}/);
assert.match(workspaceSource, /event\.key === 'Enter'/);
// Tooth and slot edits apply after a short pause, at once on Enter or blur, and Escape withdraws a waiting edit.
assert.match(workspaceSource, /export const LIVE_EDIT_DELAY_MS = 400;/);
assert.match(workspaceSource, /if \(draftError\(text\)\) cancelLive\(\); else scheduleLive\(parsed\);/);
assert.match(workspaceSource, /window\.setTimeout\(\(\) => \{\s*pendingLive\.current = null;\s*onChangeRef\.current\(next\);\s*\}, LIVE_EDIT_DELAY_MS\)/);
assert.match(workspaceSource, /if \(liveSlot\) \{\s*if \(!flushLive\(\)\) setDraftValue\(String\(value\)\);/);
assert.match(workspaceSource, /cancelDraft\.current = true;\s*cancelLive\(\);/);
// An arrow-key step does not wait: it starts from a typed entry that is still waiting, withdraws it and applies.
assert.match(workspaceSource, /const from = pendingLive\.current\?\.value \?\? value;\s*cancelLive\(\);\s*const next = from \+ \(event\.key === 'ArrowUp' \? step : -step\);/);
assert.match(workspaceSource, /setDraftValue\(String\(bounded\)\);\s*if \(!Object\.is\(bounded, value\)\) onChange\(bounded\);\s*\} else if \(event\.key === 'Enter'\)/);
assert.match(workspaceSource, /liveSlot && \(event\.key === 'ArrowUp' \|\| event\.key === 'ArrowDown'\)/);
assert.match(appSource, /immediateSlotEdit\.current === geometryConfig\.stator[\s\S]*?refreshGeometry\(geometryConfig, false\)[\s\S]*?return undefined;[\s\S]*?window\.setTimeout/);
assert.match(motorThreeSource, /slotWindow = slotted \? windingWindow\(/);
assert.match(motorThreeSource, /slotHalfWidth: slotWindow\?\.halfWidth/);
assert.doesNotMatch(workspaceSource, /onChange=\{\(event\) => onChange\(Number\(event\.target\.value\)\)\}/);
assert.match(landingSource, /LandingWorkflowHero/);
if (templateSelectorSource !== null) {
  assert.match(templateSelectorSource, /LandingWorkflowHero/);
}
assert.match(landingWorkflowHeroSource, /data-active-workflow=\{workflow\}/);
assert.match(landingWorkflowHeroSource, /aria-label="Design workflow"/);
assert.match(landingWorkflowHeroSource, /aria-pressed=\{isMotor\}/);
assert.match(landingWorkflowHeroSource, /aria-pressed=\{!isMotor\}/);
assert.match(landingWorkflowHeroSource, /Electric Motor<br \/>Design,<br \/><em>Simplified<\/em>/);
assert.match(landingWorkflowHeroSource, /Halbach Array<br \/>Design,<br \/><em>Simplified<\/em>/);
assert.match(landingWorkflowHeroSource, /Motor designs/);
assert.match(landingWorkflowHeroSource, /Halbach arrays/);
assert.match(landingWorkflowHeroSource, /Landing3DPreview/);
assert.match(landingWorkflowHeroSource, /LandingHalbachPreview/);
assert.match(landingHalbachPreviewSource, /LinearHalbach3DViewer/);
assert.match(landingHalbachPreviewSource, /presentation="hero"/);
assert.match(landingHalbachPreviewSource, /LandingPreviewModeControl/);
assert.doesNotMatch(landingHalbachPreviewSource, /LIVE 3D · LINEAR ARRAY/);
assert.doesNotMatch(landingHalbachPreviewSource, /Flux focused to the \+Y side/);
assert.match(landingHalbachPreviewSource, /out_of_plane_depth: 12/);
assert.match(landingHalbachPreviewSource, /AUTO_ADVANCE_MS = 2_600/);
assert.match(landingHalbachPreviewSource, /'geometry'/);
assert.match(landingHalbachPreviewSource, /'mesh'/);
assert.match(landingHalbachPreviewSource, /'field'/);
assert.match(landingHalbachPreviewSource, /prefers-reduced-motion: reduce/);
assert.match(landingHalbachPreviewSource, /viewportMode={viewportMode}/);
assert.match(landingHalbachPreviewSource, /showFieldLines={activeMode === 'field'}/);
assert.match(landingHalbachPreviewSource, /hero_linear_halbach_mesh\.gmsh\.json/);
assert.match(landingHalbachPreviewSource, /hero_linear_halbach_field\.magneto2d\.json/);
assert.match(landingHalbachPreviewSource, /data-mesh-source={previewData\?\.mesh\.mesh_info\.mesh_source}/);
assert.match(landingHalbachPreviewSource, /showMeshOverlay={activeMode === 'field'}/);
assert.match(landingHalbachPreviewSource, /onPointerLeave=\{\(\) => setIsOrbiting\(false\)\}/);
assert.match(landingThreeSource, /LandingPreviewModeControl/);
assert.doesNotMatch(landingThreeSource, /setInterval|AUTO_ADVANCE_MS/);
assert.match(landingThreeSource, /stage\.requestFullscreen/);
assert.match(landingThreeSource, /onDoubleClick=\{handleStageDoubleClick\}/);
assert.match(landingThreeSource, /Open fullscreen motor view/);
assert.match(landingThreeSource, /aria-label="Explode motor assembly"/);
assert.match(landingThreeSource, /baseZ \+ phaseProgress \* targetOffsetZ/);
assert.match(landingThreeSource, /stator: \[0, 0\.2\],\s*windings: \[0\.2, 0\.38\],\s*hub: \[0\.38, 0\.54\],\s*bell: \[0\.54, 0\.7\],\s*rotor: \[0\.7, 0\.84\],\s*magnets: \[0\.84, 0\.94\],\s*airgap: \[0\.94, 1\]/);
assert.match(landingThreeSource, /motorGroup\.scale\.setScalar\(assemblyScale\)/);
assert.match(landingThreeSource, /setLoadError\(true\);[\s\S]*?setActiveStep\(0\)/);
assert.doesNotMatch(landingThreeSource, /landing-3d-report/);
assert.doesNotMatch(linearHalbachThreeSource, /Math\.max\(320, host\.clientHeight\)/);
assert.match(linearHalbachThreeSource, /if \(width <= 0 \|\| height <= 0\) return/);
assert.match(landingPreviewModeControlSource, /label: 'Geometry'/);
assert.match(landingPreviewModeControlSource, /label: 'Mesh'/);
assert.match(landingPreviewModeControlSource, /label: 'Field'/);
assert.match(landingPreviewModeControlSource, /aria-pressed={mode\.id === activeMode}/);
assert.equal(landingHalbachMeshFixture.provenance.mesh_engine, 'Gmsh');
assert.equal(landingHalbachMeshFixture.mesh_info.mesh_source, 'gmsh_occ');
assert.equal(landingHalbachMeshFixture.mesh_info.mesh_density, 'normal');
assert.equal(landingHalbachMeshFixture.mesh_info.minimum_elements_across_magnet, 6);
assert.equal(landingHalbachMeshFixture.mesh_info.outer_padding_factor, 2.5);
assert.equal(landingHalbachMeshFixture.mesh_info.gmsh_version, '4.15.2');
assert.equal(landingHalbachMeshFixture.mesh_qa.all_triangles_mapped_once, true);
assert.equal(landingHalbachMeshFixture.mesh_qa.area_relative_error, 0);
assert.ok(landingHalbachMeshFixture.nodes_mm.length > 6_000);
assert.ok(landingHalbachMeshFixture.triangles.length > 12_000);
assert.equal(
  landingHalbachMeshFixture.regions.length,
  landingHalbachMeshFixture.triangles.length,
);
assert.match(landingHalbachMeshFixture.mesh_hash, /^[0-9a-f]{64}$/);
assert.equal(landingHalbachFieldFixture.provenance.solver, 'Magneto2D');
assert.equal(landingHalbachFieldFixture.provenance.mesh_engine, 'Gmsh');
assert.equal(
  landingHalbachFieldFixture.provenance.mesh_hash,
  landingHalbachMeshFixture.mesh_hash,
);
assert.equal(
  landingHalbachFieldFixture.provenance.problem_sha256,
  landingHalbachMeshFixture.magnetostatic_problem_sha256,
);
assert.equal(
  landingHalbachFieldFixture.field_data.element_fields_t.length,
  landingHalbachMeshFixture.triangles.length,
);
assert.equal(
  landingHalbachFieldFixture.field_data.az_nodal_t_m.length,
  landingHalbachMeshFixture.nodes_mm.length,
);
assert.equal(landingHalbachFieldFixture.field_data.contours.length, 18);
assert.ok(landingHalbachFieldFixture.working_field.b_magnitude_t.rms > 0.39);
assert.ok(landingHalbachFieldFixture.leakage_field.b_magnitude_t.rms < 0.053);
assert.match(landingWorkflowHeroSource, /Linear Halbach array preview/);
assert.match(linearHalbachThreeSource, /presentation\?: 'workspace' \| 'hero'/);
assert.match(linearHalbachThreeSource, /presentation === 'hero' \? ' is-hero-presentation'/);
assert.match(landingWorkflowHeroSource, /Design a Halbach array/);
assert.doesNotMatch(landingSource, /magnetic-applications/);
assert.doesNotMatch(halbachStyleSource, /\.magnetic-applications/);
assert.match(appSource, /<HalbachWorkspace/);
assert.match(appSource, /setShowHalbachWorkspace\(true\)/);
assert.match(halbachWorkspaceSource, /data-testid="halbach-workspace"/);
assert.match(halbachWorkspaceSource, /className="logo public-logo-button"/);
assert.match(halbachWorkspaceSource, /className="project-chip"/);
assert.match(halbachWorkspaceSource, /workflow-stepper workflow-stepper-inline/);
assert.match(halbachWorkspaceSource, /className=\{`halbach-ready-card/);
assert.match(halbachStyleSource, /--halbach-deep: var\(--bg-app/);
assert.match(halbachStyleSource, /--halbach-green: var\(--accent-primary/);
assert.match(halbachStyleSource, /\.halbach-stage-panel \{[\s\S]*var\(--bg-canvas/);
assert.match(halbachStyleSource, /\.halbach-viewport-bottom-bar/);
assert.match(halbachStyleSource, /font-family: var\(--font-family/);
assert.match(halbachWorkspaceSource, /<ParameterGroup title="Cylinder geometry"/);
assert.match(halbachWorkspaceSource, /<ParameterGroup title="Field pattern"/);
assert.match(halbachWorkspaceSource, /<ParameterGroup title="Magnet material"/);
assert.match(halbachWorkspaceSource, /<ParameterGroup title="Sample region"/);
assert.match(halbachWorkspaceSource, /<ParameterGroup title="Advanced geometry"/);
assert.match(halbachWorkspaceSource, /Show magnetization arrows/);
assert.match(halbachWorkspaceSource, /Show ROI and leakage overlays/);
assert.match(halbachWorkspaceSource, /Continue to Solve/);
assert.match(halbachWorkspaceSource, /Run Magneto2D solve/);
assert.match(halbachWorkspaceSource, /<h2>Magneto2D<\/h2>/);
assert.doesNotMatch(halbachWorkspaceSource, /Magneto2D 2D/);
assert.match(halbachWorkspaceSource, /Halbach JSON/);
assert.match(halbachWorkspaceSource, /Problem JSON/);
assert.match(halbachWorkspaceSource, /Field JSON/);
assert.match(halbachWorkspaceSource, /Samples CSV/);
assert.match(halbachWorkspaceSource, /Design SVG/);
assert.match(halbachWorkspaceSource, /Design PNG/);
assert.match(halbachWorkspaceSource, /Report PDF/);
// The linear Results panel offers the same seven exports through the shared
// export route (#264).
for (const exportLabel of [
  'Halbach JSON', 'Problem JSON', 'Field JSON', 'Samples CSV',
  'Design SVG', 'Design PNG', 'Report PDF',
]) {
  assert.match(linearHalbachWorkspaceSource, new RegExp(`'${exportLabel}'`));
}
assert.match(linearHalbachWorkspaceSource, /className="halbach-exports" aria-label="Report exports"/);
assert.match(linearHalbachWorkspaceSource, /downloadHalbachExport\(kind, report\)/);
assert.match(halbachApiSource, /report: HalbachReport \| LinearHalbachReport,/);
// A bad radius must never reach canvas arc(), must be reported in Design
// Health, and must not be able to lock the workspace through the autosave
// (#256).
assert.match(halbachTwoSource, /if \(\s*!isDrawableLength\(innerRadius \* scale\)\s*\|\| !isDrawableLength\(outerRadius \* scale\)\s*\|\| outerRadius <= innerRadius\s*\) return;\s*context\.arc\(/);
assert.match(halbachTwoSource, /if \(!isDrawableLength\(radius \* scale\)\) return;\s*context\.beginPath\(\);\s*context\.arc\(/);
assert.equal((halbachTwoSource.match(/context\.arc\(/g) ?? []).length, 3);
assert.match(halbachTwoSource, /halbachViewRadius\(config\)/);
assert.match(halbachGeometrySource, /if \(!halbachRingIsDrawable\(config\)\) return \[\];/);
assert.match(linearHalbachTwoSource, /const magnetCount = linearHalbachDrawableMagnetCount\(config\);/);
assert.match(linearHalbachThreeSource, /const magnetCount = linearHalbachDrawableMagnetCount\(config\);/);
assert.match(halbachWorkspaceSource, /'Bore diameter must be greater than zero\.'/);
assert.match(halbachWorkspaceSource, /'Outer diameter must be greater than zero\.'/);
assert.match(halbachWorkspaceSource, /'Outer diameter must be greater than the bore diameter\.'/);
assert.match(halbachWorkspaceSource, /'Bore ROI radius must be greater than zero\.'/);
assert.match(halbachWorkspaceSource, /'Leakage probe radius must be greater than zero\.'/);
assert.match(halbachWorkspaceSource, /isRestorableHalbachConfig\(parsed\?\.halbach_config\)/);
assert.match(halbachWorkspaceSource, /isRestorableLinearHalbachConfig\(parsed\?\.halbach_config\)/);
assert.match(halbachWorkspaceSource, /if \(!isRestorableHalbachConfig\(config\)\) return;\s*window\.localStorage\?\.setItem\(\s*'openem_halbach_autosave'/);
assert.match(linearHalbachWorkspaceSource, /if \(!isRestorableLinearHalbachConfig\(config\)\) return;/);
for (const boundarySource of [halbachWorkspaceSource, linearHalbachWorkspaceSource]) {
  assert.match(boundarySource, /<div className="halbach-viewport-shell">\s*<WorkspaceErrorBoundary/);
  assert.match(boundarySource, /actionLabel="Reset design"/);
}
assert.match(halbachWorkspaceSource, /title="The Halbach workspace could not be shown"/);
assert.match(halbachWorkspaceSource, /B parallel/);
assert.match(halbachWorkspaceSource, /B perpendicular/);
assert.match(halbachGeometrySource, /return 2 \* segmentCenterDeg - fieldDirectionDeg/);
assert.match(halbachGeometrySource, /halbachMagnetizationAngleDeg\(/);
assert.match(halbachTwoSource, /halbachDisplaySegments\(config\)/);
assert.match(halbachTwoSource, /useViewportNavigation/);
assert.match(halbachTwoSource, /ViewportNavigationControls/);
assert.match(halbachTwoSource, /#ffd166/);
assert.match(halbachTwoSource, /segment_bx_t/);
assert.match(halbachTwoSource, /window\.devicePixelRatio.*navigation\.scale/s);
assert.match(halbachTwoSource, /new ResizeObserver\(draw\)/);
assert.match(halbachTwoSource, /fieldArrowCanvasRef/);
assert.match(halbachTwoSource, /window\.requestAnimationFrame\(draw\)/);
assert.match(halbachTwoSource, /canvas\.dataset\.animationState/);
assert.match(halbachTwoSource, /halbach-requested-field-overlay/);
assert.match(halbachTwoSource, /requestedFieldScreenRotationDeg/);
assert.match(halbachTwoSource, /requestedLabelRotationDeg > 90/);
assert.match(halbachTwoSource, /requestedLabelRotationDeg < -90/);
assert.match(halbachStyleSource, /\.halbach-requested-field-label/);
assert.match(halbachStyleSource, /--halbach-pole-north:\s*#cf4d51/);
assert.match(halbachStyleSource, /--halbach-pole-south:\s*#3978ad/);
assert.match(halbachStyleSource, /\.halbach-pole-legend/);
assert.match(halbachTwoSource, /showTwoTonePoles/);
assert.match(halbachTwoSource, /halbachWedgeCentroid\(/);
assert.match(halbachTwoSource, /red = N face/);
assert.match(halbachTwoSource, /blue = S face/);
assert.match(halbachThreeSource, /clipHalbachPoleHalf\(/);
assert.match(halbachThreeSource, /poleHalves/);
assert.match(halbachThreeSource, /red = N face/);
assert.match(halbachThreeSource, /blue = S face/);
assert.match(halbachPoleRenderingSource, /halbachWedgeCentroid/);
assert.match(halbachPoleRenderingSource, /normal\[0\] \* \(point\[0\] - origin\[0\]\)/);
assert.match(halbachWorkspaceSource, /className="halbach-dock-tabs" role="tablist" aria-label="Halbach view"/);
assert.match(halbachWorkspaceSource, /navigationSlot=\{zoomSlot\}/);
assert.match(halbachTwoSource, /createPortal\(navigationControls, navigationSlot\)/);
assert.match(halbachWorkspaceSource, /\['geometry', 'Geometry'\]/);
assert.match(halbachWorkspaceSource, /\['mesh', 'Mesh'\]/);
assert.match(halbachWorkspaceSource, /\['field', 'Field solution'\]/);
assert.match(halbachWorkspaceSource, /aria-label="Layers shown"/);
assert.match(halbachWorkspaceSource, />Flux density<\/button>/);
assert.match(halbachWorkspaceSource, />Field lines<\/button>/);
assert.match(halbachWorkspaceSource, /Halbach field-line density/);
assert.doesNotMatch(halbachWorkspaceSource, /<option value="field-lines"/);
assert.match(halbachTwoSource, /Draw every visible element into one connected path/);
assert.doesNotMatch(halbachTwoSource, /mesh\.triangles\.length \/ 22000/);
assert.match(halbachStyleSource, /\.halbach-field-legend/);
assert.match(halbachStyleSource, /\.halbach-field-layer-menu/);
assert.match(halbachStyleSource, /--halbach-zoom-control-width:\s*141px/);
assert.match(
  halbachStyleSource,
  /\.halbach-field-layer-menu[\s\S]*?right:\s*calc\([\s\S]*?--halbach-viewport-shell-padding[\s\S]*?--halbach-zoom-control-width[\s\S]*?--halbach-viewport-control-gap[\s\S]*?\)/,
);
assert.match(halbachWorkspaceSource, /Corner refinement/);
assert.match(halbachWorkspaceSource, /corner_size_mm/);
assert.match(halbachThreeSource, /halbachDisplaySegments\(config\)/);
assert.match(halbachThreeSource, /ViewportNavigationControls/);
assert.match(halbachThreeSource, /OrbitControls/);
assert.match(halbachThreeSource, /ExtrudeGeometry/);
assert.match(halbachThreeSource, /Cutaway/);
assert.match(halbachThreeSource, /Radial explode/);
assert.match(halbachThreeSource, /2D field extrusion/);
assert.match(halbachWorkspaceSource, /Axial outputs stale/);
assert.match(halbachWorkspaceSource, /disabled=\{axialOutputsStale\}/);
assert.match(halbachThreeSource, /onSelectSegment\(hit \? Number\(hit\.object\.userData\.segmentIndex\) : null\)/);
assert.match(linearHalbachWorkspaceSource, /useState<ViewDimension>\('2d'\)/);
assert.match(linearHalbachWorkspaceSource, /<h2>Magneto2D<\/h2>/);
assert.doesNotMatch(linearHalbachWorkspaceSource, /Magneto2D 2D/);
assert.match(linearHalbachWorkspaceSource, /<LinearHalbach3DViewer/);
assert.match(linearHalbachWorkspaceSource, />2D<\/button>/);
assert.match(linearHalbachWorkspaceSource, />3D<\/button>/);
assert.match(linearHalbachWorkspaceSource, /viewDimension === '2d'/);
assert.match(linearHalbachWorkspaceSource, /viewDimension\.toUpperCase\(\)/);
assert.match(linearHalbachWorkspaceSource, /Linear Halbach field-line density/);
assert.match(linearHalbachWorkspaceSource, /setFieldLineDensity/);
assert.match(linearHalbachWorkspaceSource, /density === 'low' \? 'Low' : density === 'medium' \? 'Med' : 'High'/);
assert.match(linearHalbachWorkspaceSource, /className="halbach-dock-tabs" role="tablist" aria-label="Linear Halbach view"/);
assert.match(linearHalbachWorkspaceSource, /navigationSlot=\{zoomSlot\}/);
assert.match(linearHalbachTwoSource, /createPortal\(navigationControls, navigationSlot\)/);
assert.match(linearHalbachWorkspaceSource, /source_note: 'User-entered material parameters\.'/);
assert.match(linearHalbachWorkspaceSource, /Material source note/);
assert.match(linearHalbachWorkspaceSource, /next\.solve\.quality = 'custom'/);
assert.match(
  linearHalbachWorkspaceSource,
  /'samples_per_period',[\s\S]*?next\.solve\.quality = 'custom'/,
);
assert.match(linearHalbachTwoSource, /fieldArrowCanvasRef/);
assert.match(linearHalbachTwoSource, /segment_bx_t/);
assert.match(linearHalbachTwoSource, /window\.requestAnimationFrame\(draw\)/);
assert.match(linearHalbachTwoSource, /canvas\.dataset\.animationState/);
assert.match(linearHalbachTwoSource, /context\.textBaseline = labelIsAbove \? 'bottom' : 'top'/);
assert.match(linearHalbachTwoSource, /labelIsAbove \? -8 : 8/);
assert.match(linearHalbachTwoSource, /retainedPeriods \* wavelength \/ 2/);
assert.match(linearHalbachTwoSource, /expandBoundsForZoomOut/);
assert.match(linearHalbachTwoSource, /navigation\.scale < 1/);
assert.match(linearHalbachTwoSource, /data-zoom-rendering=\{semanticZoomOut \? 'expanded-domain' : 'transform'\}/);
assert.match(linearHalbachTwoSource, /Math\.max\(1, navigation\.scale\)/);
assert.match(linearHalbachTwoSource, /HALBACH_POLE_NORTH_FALLBACK/);
assert.match(linearHalbachTwoSource, /HALBACH_POLE_SOUTH_FALLBACK/);
assert.match(linearHalbachTwoSource, /showTwoTonePoles/);
assert.match(linearHalbachTwoSource, /context\.rotate\(-alpha\)/);
assert.match(linearHalbachTwoSource, /aria-label="Linear Halbach pole color legend"/);
assert.match(linearHalbachTwoSource, /red = N face/);
assert.match(linearHalbachTwoSource, /blue = S face/);
assert.match(linearHalbachThreeSource, /new THREE\.ExtrudeGeometry/);
assert.match(linearHalbachThreeSource, /config\.geometry\.out_of_plane_depth/);
assert.match(linearHalbachThreeSource, /report\.field_data/);
assert.match(linearHalbachThreeSource, /data-field-source/);
assert.match(linearHalbachThreeSource, /data-solve-dimensionality="2d"/);
assert.match(linearHalbachThreeSource, /data-extrusion-axis="z"/);
assert.match(linearHalbachThreeSource, /data-default-orientation="tabletop"/);
assert.match(linearHalbachThreeSource, /data-display-rotation-x-deg="-90"/);
assert.match(linearHalbachThreeSource, /modelGroup\.rotation\.x = -Math\.PI \/ 2/);
assert.match(linearHalbachThreeSource, /Tabletop · X array/);
assert.match(linearHalbachThreeSource, /sampledDirectionCues/);
assert.match(linearHalbachThreeSource, /fieldLineDensity === 'low'/);
assert.doesNotMatch(linearHalbachThreeSource, /linear-halbach-3d-model-badge/);
assert.doesNotMatch(linearHalbachWorkspaceSource, /<div className="halbach-model-notice"/);
assert.match(
  linearHalbachWorkspaceSource,
  /className="halbach-fidelity-card">\{LINEAR_HALBACH_MODEL_NOTICE\}/,
);
assert.match(
  halbachTypesSource,
  /2D Magneto2D field extruded for visualization · not a 3D FEM result/,
);
assert.match(linearHalbachThreeSource, /OrbitControls/);
assert.match(linearHalbachThreeSource, /Section at XY solve plane/);
assert.match(linearHalbachThreeSource, /retainedPeriods \* wavelength \/ 2/);
assert.match(linearHalbachThreeSource, /selectedMagnetRef/);
assert.match(linearHalbachThreeSource, /event\.key === 'Escape'/);
assert.doesNotMatch(linearHalbachThreeSource, /\bbz\b|B_z/);
assert.match(halbachApiSource, /\/halbach\/solve\/stream/);
assert.match(halbachApiSource, /\/halbach\/export\/\$\{kind\}/);
assert.match(halbachTypesSource, /axial end effects are not included/);
assert.match(landingWorkflowHeroSource, /Simulate BLDC and PMSM motors, inrunner or outrunner\./);
assert.match(landingWorkflowHeroSource, /'Runs offline', 'Built-in mesh', '2D FEM solver', 'Developer preview'/);
// The app installs from PyPI now; the hero no longer calls it a source build.
assert.doesNotMatch(landingWorkflowHeroSource, /Source-built preview/);
// The landing lists the motor types with the status Design Health gives each
// one, and every tile but the unreleased type opens a shipped example.
assert.match(landingSource, /<LandingMotorTypes onLoadExample=\{onLoadExample\} \/>/);
assert.match(appSource, /<PublicLanding[\s\S]*?onLoadExample=\{loadExampleDesign\}/);
assert.match(landingMotorTypesSource, /name: 'SPM'[^\n]*status: 'supported'[^\n]*exampleId: 'spm-8p12s'/);
assert.match(landingMotorTypesSource, /name: 'Flat IPM'[^\n]*status: 'supported'[^\n]*exampleId: 'ipm-14p-flat-buried-large'/);
assert.match(landingMotorTypesSource, /name: 'V-shape IPM'[^\n]*status: 'experimental'[^\n]*exampleId: 'ipm-10p-v-shape-medium'/);
assert.match(landingMotorTypesSource, /name: 'Outrunner'[^\n]*status: 'experimental'[^\n]*exampleId: 'spm-outrunner-14p12s'/);
assert.match(landingMotorTypesSource, /name: 'Axial Flux'[^\n]*status: 'soon' \}/);
assert.match(landingMotorTypesSource, /supported: 'Supported'[\s\S]*?experimental: 'Experimental'[\s\S]*?soon: 'Coming soon'/);
// The hero motor is drawn as hardware: a robot-joint outrunner with a rotor bell,
// a stator hub and hand-wound coils.
assert.match(landingThreeSource, /\{ id: 'bell', label: 'Bell' \}/);
assert.match(landingThreeSource, /\{ id: 'hub', label: 'Hub' \}/);
assert.match(landingThreeSource, /hero_mesh_36s40p\.compact\.json/);
assert.match(landingThreeSource, /handWound: \{ strands: 13, endTurnRoundness: 0\.6, irregularity: 0\.06 \}/);
// Nothing covers the face of the rotor: no shaft and no front bearing.
assert.doesNotMatch(landingThreeSource, /frontBearing|materials\.shaft|id: 'shaft'/);
// The Design tab's 3D view shares that look: sealed bearings whose seals stay
// with the fixed outer race, soft studio shadows, and coils wound one loop per
// drawn as tightly wound wire.
assert.match(motorThreeSource, /outerRace\.add\(\s*new THREE\.Mesh\(outerRaceGeometry, materials\.race\),\s*new THREE\.Mesh\(sealGeometry, materials\.seal\)/);
assert.match(motorThreeSource, /renderer\.shadowMap\.type = THREE\.PCFSoftShadowMap/);
// The balls never stand proud of the seal faces, however short the bearing.
assert.match(motorThreeSource, /Math\.min\(\(outerRaceInner - innerRaceOuter\) \* 0\.62, dims\.width \* 0\.36\)/);
// One loop for each turn, up to a limit that drops on machines with many teeth.
assert.match(motorThreeSource, /strands: Math\.min\(\s*Math\.max\(1, Math\.round\(config\.winding\.turns_per_coil\) \|\| 1\),\s*config\.stator\.slot_count > 24 \? 24 : HAND_WOUND_STRANDS,\s*\)/);
assert.match(motorThreeSource, /turns per coil · drawn as \$\{concentratedCoil\.strandCount\} wire loops/);
assert.doesNotMatch(landingThreeSource, /landing-3d-steps/);
assert.doesNotMatch(landingThreeSource, /aria-label="Workflow steps"/);
assert.doesNotMatch(landingThreeSource, /Preparing native mesh/);
assert.doesNotMatch(landingThreeSource, /Solving electromagnetic fields/);
assert.doesNotMatch(workspaceSource, />In progress</);
assert.match(landingWorkflowHeroSource, /https:\/\/github\.com\/coilemdev\/coilem/);
assert.match(mainSource, /\.\.\/styles\/variables\.css/);
assert.match(mainSource, /\.\.\/styles\/templateselector\.css/);
assert.match(mainSource, /dataset\.skin = 'fable'/);
assert.match(styleSource, /:focus-visible/);
assert.match(styleSource, /prefers-reduced-motion/);
assert.match(styleSource, /progress-track\.indeterminate/);
assert.match(styleSource, /--public-glass/);
assert.match(styleSource, /\.public-landing/);
assert.match(styleSource, /\.public-coilem-shell/);
assert.doesNotMatch(`${appSource}\n${mainSource}\n${workspaceSource}\n${styleSource}`, /OpenEm|public-openem|openem-amber/);
assert.match(styleSource, /\.public-parameter-panel/);
assert.match(styleSource, /\.public-motor-viewport/);
assert.match(styleSource, /html, body, #root \{[^}]*width: 100%/);
assert.match(styleSource, /\.public-coilem-shell \.logo-mark \{[^}]*width: 26px;[^}]*height: 26px/);
assert.match(styleSource, /\.public-coilem-shell \.logo-word \{ font-size: 17px; \}/);
assert.match(viteSource, /\.\/src\/public/);
assert.match(viteSource, /publicDir:\s*fileURLToPath\(new URL\('\.\/public'/);
assert.doesNotMatch(viteSource, /\.\/src\/main\.tsx/);

// Tooth-coil windings (#91) draw as the backend lays them out: no client-side
// per-tooth phase pattern, no re-splitting of slots, the backend's ⊙/⊗ markers.
// The 3D coils come from the same tooth-coil layout the backend uses.
assert.doesNotMatch(motorCanvasSource, /TOOTH_PHASE_SEQUENCE|toothCoilSidesForSlot/);
assert.doesNotMatch(motorCanvasSource, /region\.region_type === 'winding_symbol'\) return/);
assert.match(motorCanvasSource, /const concentratedWinding = windingType === 'concentrated'/);
assert.match(motorCanvasSource, /clipPolygonToHalfPlane/);
assert.match(motorCanvasSource, /drawCurrentMarker/);
assert.match(motorCanvasSource, /windingType = 'concentrated'/);
assert.match(motorThreeSource, /toothCoilAssignments\(config\.stator\.slot_count, config\.rotor\.pole_count, config\.winding\.layers\)/);
assert.match(workspaceSource, /windingType=\{config\.winding\.type\}/);
// The legend moved into the Layout view with the card it lived on, and it no longer
// mentions +/- because that view marks direction with the glyphs themselves, not
// signs. What matters is that the glyphs are still explained somewhere.
assert.match(windingLayoutSource, /⊙ out of page · ⊗ into page/);
assert.match(modelSource, /toothIndex\?: number/);
// The Winding section exposes layers (#91): only the counts the backend winds are
// selectable, coils per phase are shown, and a layer change keeps the parallel
// paths a divisor of the coils that remain.
assert.match(workspaceSource, /label=\{layerWording\.label\}/);
// #102: the control, summary and edit note are worded by layout, not as "layers".
assert.match(workspaceSource, /windingLayerWording\(config\.stator\.slot_count, config\.rotor\.pole_count, config\.winding\.type, config\.rotor_layout === 'outer'\)/);
assert.match(workspaceSource, /label: layerWording\.choice\[layers\]/);
assert.match(workspaceSource, /layerWording\.summary\[layerCount\]/);
assert.match(appSource, /windingLayerWording\(previous\.stator\.slot_count, previous\.rotor\.pole_count, previous\.winding\.type, previous\.rotor_layout === 'outer'\)/);
assert.match(workspaceSource, /windingLayerOptions\(config\.stator\.slot_count, config\.rotor\.pole_count, config\.winding\.type\)/);
assert.match(workspaceSource, /disabled: !available/);
assert.match(workspaceSource, /Coils per Phase/);
assert.match(workspaceSource, /set\('winding', 'layers', 'winding'\)\(Number\(value\)\)/);
assert.match(appSource, /parallelPathsDividing\(layerCoilsPerPhase, config\.winding\.parallel_paths\)/);
// A type change drops the second layer a q >= 1 concentrated layout cannot wind and
// says so; a file loaded with two keeps its Layers row so the user can fix it.
assert.match(workspaceSource, /set\('winding', 'type', 'winding'\)/);
assert.match(appSource, /section === 'winding' && field === 'type'\s*\? \{ \.\.\.config, winding: windingForType\(config, value as MotorConfig\['winding'\]\['type'\]\) \}/);
assert.match(appSource, /consequence = `\$\{consequence\} · layers \$\{previous\.winding\.layers\} → \$\{next\.winding\.layers\}`/);
assert.match(workspaceSource, /const showLayerRow = !\(layerWording\.hidden && layerCount === 1\);/);
// Design errors keep their field so the parallel-paths check reads in plain words
// and the section holding the field shows a warning instead of a green check.
assert.match(appSource, /const error = errorDetails \? designErrorText\(errorDetails, config\) : null;/);
assert.match(appSource, /setPreviewNetworkFailed\(requestError instanceof TypeError\);\s*setError\(requestFailure\(requestError\)\);/);
assert.match(workspaceSource, /const errorSection = error \? designIssue\?\.section \?\? designErrorSection\(errorDetails\) : null;/);
assert.match(workspaceSource, /className=\{`param-group-header \$\{attention \? 'status-attention' : complete \? 'status-complete' : 'status-pending'\}/);
assert.match(workspaceSource, /<StatusGlyph tone=\{attention \? 'warning' : complete \? 'good' : 'info'\} \/>/);
for (const section of ['stator', 'rotor', 'advanced', 'winding', 'materials']) {
  assert.ok(workspaceSource.includes(`<ParameterSectionBlock id="${section}" attention={errorSection === '${section}'}`), section);
}
assert.match(appSource, /layers: 'Winding layers'/);

// Guided setup coach: landing entry, data-guide anchors, and step coach.
assert.match(landingWorkflowHeroSource, /Start a design/);
assert.match(appSource, /<PublicGuidedSetup/);
assert.match(appSource, /setGuidedActive\(guided\)/);
// Leaving a blank New Design for the example motor restores the starter's setup library, as Reset and launch do.
assert.match(appSource, /if \(blankDesign\) \{\n\s+loadStarterMotor\(\);/);
assert.match(appSource, /restoreActiveProfile\(starterDesign\(\)\.config, loadProfileDocument\(STARTER_SETUP_SCOPE\), BUILTIN_SOLVE_PROFILES\)/);
assert.match(appSource, /topology=\{config\.topology\}/);
assert.match(appSource, /guidedDesignSection=\{guidedDesignSection\}/);
assert.match(appSource, /onDesignSectionChange=\{revealGuidedDesignSection\}/);
assert.match(appSource, /if \(guided\) \{ beginNewDesign\(true\); return; \}/);
assert.doesNotMatch(appSource, /repairGuidedSection\(config, section\)/);
assert.match(appSource, /guidedActive && visitedSection/);
assert.match(appSource, /onDesignSectionVisit=\{visitGuidedDesignSection\}/);
assert.match(workspaceSource, /onDesignSectionVisit\(section\)/);
assert.match(workspaceSource, /onSectionChange\(section, field, value, visitedSection\)/);
assert.match(appSource, /GUIDED_IPM_LAYOUT_PRESETS/);
assert.match(appSource, /v_shape:[\s\S]*?magnet_width_mm: 28[\s\S]*?v_angle_deg: 40[\s\S]*?v_depth_mm: 30[\s\S]*?inner_web_thickness_mm: 6/);
assert.match(appSource, /\.\.\.GUIDED_IPM_LAYOUT_PRESETS\[selectedIpmLayout\]/);
assert.doesNotMatch(appSource, /guidedActive\s*&&\s*section === 'rotor'\s*&&\s*field === 'ipm_topology'/);
assert.match(workspaceSource, /data-guide="topology-selector"/);
assert.match(workspaceSource, /data-guide="ipm-layout-selector"/);
assert.match(workspaceSource, /label: 'Flat \/ buried'/);
assert.match(workspaceSource, /label: 'V-shape'/);
// The Design sections are rendered together, in the layout's order, after the topology choices.
assert.ok(
  workspaceSource.indexOf('data-guide="ipm-layout-selector"')
    < workspaceSource.indexOf('{sectionsInOrder}'),
  'IPM layout selection must appear before the geometry sections',
);
assert.doesNotMatch(workspaceSource, /<SelectRow label="Rotor Layout"/);
assert.match(workspaceSource, /data-guide=\{guide \?\? `section-\$\{id\}`\}/);
assert.match(workspaceSource, /data-guide-active=\{active \? 'true' : 'false'\}/);
assert.match(workspaceSource, /setActiveSection\(guidedDesignSection\)/);
assert.match(workspaceSource, /data-guide="design-continue"/);
assert.match(workspaceSource, /guide="solve-plan"/);
assert.match(workspaceSource, /data-guide="solve-run"/);
assert.match(workspaceSource, /data-guide="open-report"/);
assert.match(workspaceSource, /Review source and limitations/);
assert.match(workspaceSource, /Review material provenance/);
// The Back EMF headline card shows a three-phase sparkline on one scale (#110).
assert.match(resultSummarySource, /sharedSparklinePaths\(\s*\[result\.back_emf_waveform\.phase_a_V, result\.back_emf_waveform\.phase_b_V, result\.back_emf_waveform\.phase_c_V\]/);
assert.match(resultSummarySource, /<article className="public-result-emf">[\s\S]*?className=\{`phase-\$\{'abc'\[index\]\}`\}/);
// Model assumptions live inside the Results Run settings disclosure (#110).
assert.match(resultSummarySource, /<details className="public-run-settings">[\s\S]*?<h4 id=\{assumptionsHeadingId\}>Model assumptions<\/h4>[\s\S]*?<\/details>/);
assert.match(workspaceSource, /assumptions=\{\(\s*<>\s*<span>[\s\S]*?Review material provenance/);
assert.doesNotMatch(workspaceSource, /className="public-report-assumptions"/);
assert.match(workspaceSource, /sixStep \? 'Conducting phase current' : deltaRun \? 'Winding current' : 'Phase current'/);
// A delta run's Back EMF chart reads each winding and takes its line voltage from the delta, not from a − b.
assert.match(workspaceSource, /lineBackEmfWaveforms\(result\.back_emf_waveform, deltaRun \? 'delta' : 'wye'\)/);
assert.match(workspaceSource, /\{deltaRun \? 'Winding' : 'Phase-neutral'\}/);
assert.match(workspaceSource, /\{ label: 'Rated speed', value:/);
assert.match(workspaceSource, /Ideal six-step \(120°\)/);
assert.match(workspaceSource, /Conducting phase current/);
assert.match(workspaceSource, /A plateau/);
assert.match(workspaceSource, /Commutation advance/);
assert.match(workspaceSource, /Phase connection: Wye \(MVP\)/);
assert.match(workspaceSource, /no PWM, switching ripple, Hall timing, dead time, or ESC dynamics/);
assert.match(workspaceSource, /Phase-neutral/);
assert.match(workspaceSource, /Line-line/);
assert.match(workspaceSource, /IdealSixStepCommand/);
const sixStepCommandSource = workspaceSource.slice(
  workspaceSource.indexOf('function IdealSixStepCommand()'),
  workspaceSource.indexOf('function needsRunStorageRecovery('),
);
const sixStepSectors = [...sixStepCommandSource.matchAll(/\['([^']*)',/g)].map((match) => match[1]);
assert.deepEqual(sixStepSectors, ['S1', 'S2', 'S3', 'S4', 'S5', 'S6'],
  'the exported six-step panel must retain all six distinct sector labels and React keys');
assert.match(sixStepCommandSource, /<li key=\{sector\}><strong>\{sector\}<\/strong>/);
assert.match(bldcChartSource, /public-bldc-sector/);
assert.match(bldcChartSource, /Accessible waveform data/);
assert.match(bldcChartSource, /role="region"/);
assert.match(bldcChartSource, /stepSegments/);
assert.match(bldcChartSource, /public-bldc-open-phase/);
assert.match(bldcChartSource, /showTorque, setShowTorque] = useState\(true\)/);
assert.match(bldcChartSource, /showPhaseCurrents, setShowPhaseCurrents] = useState\(true\)/);
assert.match(bldcChartSource, /role="group" aria-label="Visible waveform groups"/);
assert.match(bldcChartSource, /aria-pressed=\{showTorque\}/);
assert.match(bldcChartSource, /aria-pressed=\{showPhaseCurrents\}/);
assert.match(bldcChartSource, /disabled=\{showTorque && !showPhaseCurrents\}/);
assert.match(bldcChartSource, /disabled=\{showPhaseCurrents && !showTorque\}/);
assert.match(bldcChartSource, /showTorque && <path d=\{torquePath\}/);
assert.match(bldcChartSource, /showPhaseCurrents && \[phaseA, phaseB, phaseC\]/);
assert.match(runComparisonSource, /Excitation identity/);
assert.match(appSource, /excitationDraftRef/);
assert.match(workspaceSource, /designName=\{props\.designName \?\? null\}/);
// Guide navigation shares New Design completion and lives in a normal-flow right rail.
assert.match(guidedSource, /PUBLIC_GUIDED_STOPS/);
for (const target of ['arrangement-selector', 'topology-selector', 'ipm-layout-selector', 'section-stator', 'section-advanced', 'section-rotor', 'section-winding', 'section-materials', 'solve-operating', 'solve-analysis', 'solve-plan', 'solve-run', 'open-report']) assert.ok(guidedSource.includes(`target: '${target}'`), target);
assert.ok(guidedSource.indexOf("id: 'advanced'") < guidedSource.indexOf("id: 'rotor'"));
assert.ok(guidedSource.indexOf("id: 'solve-operating'") < guidedSource.indexOf("id: 'solve-analysis'"));
assert.match(guidedSource, /entrySectionComplete/);
assert.match(guidedSource, /GuidedDesignProgressContext/);
assert.match(guidedSource, /createPortal/);
assert.match(guidedSource, /aria-label="Guided setup steps"/);
assert.match(guidedSource, /Exit guided setup/);
assert.match(guidedSource, /onClick=\{handleNext\}/);
assert.match(workspaceSource, /data-guide="guided-setup-panel"/);
assert.match(styleSource, /\.public-guided-card/);
assert.doesNotMatch(guidedSource, /public-guided-highlight|public-guided-scrim/);

// 2D lighting pass and the drive-end shaft convention.
assert.match(motorCanvasSource, /shadedRegionFill/);
assert.match(motorCanvasSource, /REGION_SHADING/);
assert.match(motorCanvasSource, /soft-light/);
assert.match(motorCanvasSource, /ANNULAR_REGIONS/);
assert.match(motorThreeSource, /shaftFrontOverhang/);


// #153: Compare runs shows Kt per rms ampere, from the same view as Results.
assert.match(comparisonMetricsSource, /\{ label: 'Torque constant', unit: 'N·m\/A rms', torque: true, value: \(run\) => motorConstantsView\(run\.summary, runConnection\(run\)\)\.kt\.value \}/);
assert.doesNotMatch(comparisonMetricsSource, /run\.summary\.Kt_Nm_per_A/);
// #154: Advanced Geometry rounds the stored widths for display only.
assert.match(workspaceSource, /summary=\{advancedGeometrySummary\(config, statorWidths\)\}/);
assert.match(workspaceSource, /NumberRow label="Yoke Tooth Width" value=\{shownWidthMm\(config\.stator\.tooth_width_mm\)\}/);
assert.match(workspaceSource, /onChange=\{set\('stator', 'tooth_width_mm', 'advanced'\)\}/);
// Public issue 143: each 0.5.0 output shows its status with the reason in words. The card's
// status pill opens the list (keyboard and touch too), so the reasons stay one step away.
const statusSources = Object.fromEntries(await Promise.all(['DqCard', 'LossesCard', 'PerformancePanel', 'OutputStatusBadge', 'Popover'].map(async (name) => [
  name, await readFile(path.join(frontendRoot, `src/public/${name}.tsx`), 'utf8'),
])));
assert.match(statusSources.DqCard, /<StatusSummary\n\s*statuses=\{\[\n\s*\{ key: 'dq', label: 'd\/q flux linkage'/);
assert.match(statusSources.DqCard, /key: 'inductance', label: 'Ld, Lq, saliency and characteristic current'/, 'Ld and Lq carry their own status');
assert.match(statusSources.LossesCard, /<StatusSummary statuses=\{view\.statuses\}>/);
assert.match(statusSources.LossesCard, /statuses=\{view\.statuses\}\n\s*\/>/, 'the loss map shows the status of the loss it maps');
assert.match(statusSources.LossesCard, /<StatusDot status=\{shownStatus\.status\}/, 'the map heading carries the mapped loss status');
assert.match(statusSources.PerformancePanel, /<StatusSummary statuses=\{statuses\} \/>/);
assert.match(statusSources.OutputStatusBadge, /<OutputStatusList statuses=\{statuses\} \/>/, 'the pill opens every status with its reason');
assert.match(statusSources.Popover, /onFocus=\{\(\) => setFocused\(true\)\}/, 'explanations open on keyboard focus, not only on hover');
assert.match(statusSources.Popover, /event\.key === 'Escape'/);
assert.match(statusSources.PerformancePanel, /magnet_temperature_derated: magnetsDerated/);
assert.match(workspaceSource, /label: 'Magnet derating'/);
assert.match(workspaceSource, /\{row\.status && <StatusBadge status=\{row\.status\.status\} title=\{row\.status\.reason\} \/>\}/);
// A pinned reference without its own wire shows the published conductor its resistance uses, not 'Derived from slot'.
assert.match(workspaceSource, /config\.geometry_reference && !wire \? \(/);
assert.match(workspaceSource, /<span className="param-label">Wire<small>published<\/small><\/span>/);
// Browser shards must not assume a particular loopback port is unused.
{
  const { publicTestPorts } = await importTypeScriptModule(new URL('../playwrightPorts.ts', import.meta.url));
  const occupied = createServer();
  await new Promise(resolve => occupied.listen(0, '127.0.0.1', resolve));
  const probes = [];
  try {
    const busy = occupied.address().port;
    const ports = await publicTestPorts({});
    assert.notEqual(ports.apiPort, ports.uiPort);
    assert.notEqual(ports.apiPort, busy);
    assert.notEqual(ports.uiPort, busy);
    for (const port of [ports.apiPort, ports.uiPort]) {
      const probe = createServer();
      probes.push(probe);
      await new Promise((resolve, reject) => probe.once('error', reject).listen(port, '127.0.0.1', resolve));
    }
    assert.deepEqual(await publicTestPorts({ COILEM_TEST_API_PORT: '12001', COILEM_TEST_UI_PORT: '12002' }), { apiPort: 12001, uiPort: 12002 });
    await assert.rejects(publicTestPorts({ COILEM_TEST_API_PORT: '0' }), /must be a port/);
    await assert.rejects(publicTestPorts({ COILEM_TEST_UI_PORT: 'invalid' }), /must be a port/);
    await assert.rejects(publicTestPorts({ COILEM_TEST_API_PORT: '12345', COILEM_TEST_UI_PORT: '12345' }), /different ports/);
  } finally {
    await Promise.all([occupied, ...probes].map(server => new Promise(resolve => server.close(resolve))));
  }
}
// #333: a mesh-setting change meshes again at once, and the run plan never claims a mesh is preparing when none is.
const meshSettingHandler = appSource.slice(appSource.indexOf('const updateMeshSetting'), appSource.indexOf('const updateSolveSetting'));
assert.match(meshSettingHandler, /void prepareMesh\(next\);/, 'a mesh setting change prepares the new mesh');
assert.doesNotMatch(appSource, /Prepare a new mesh to apply them/, 'no manual Prepare-mesh notice after a setting change');
assert.match(workspaceSource, /busy === 'mesh' \? 'Meshing…' : 'Not prepared'/, 'the run plan reports the real mesh state');
assert.doesNotMatch(workspaceSource, /meshElements\.toLocaleString\(\)\} elements` : 'Preparing…'/);
// The run plan's estimate uses the prepared mesh's element count.
assert.match(appSource, /refreshSolveValidation\(config, mesh\?\.solve_mesh_key\)/);
assert.match(appSource.slice(appSource.indexOf('const refreshSolveValidation'), appSource.indexOf('const refreshSolveValidation') + 1200), /solve_mesh_key: solveMeshKey/);
// A sector's quality counts are the solved sector's, as its Mesh row is; Results list the rotor-loss positions.
assert.match(workspaceSource, /Counts are for the solved sector; the Mesh tab draws its \{qualityRepeats\} copies around the motor\./);
assert.match(resultSummarySource, /rotorHistoryPositions\(summary\.rotor_iron_loss\)[\s\S]{0,900}`Rotor iron loss \$\{rotorPositions\}`/);
console.log('public UI contract audit passed');

// 0.5.11: the Winding section offers the conductor metal, and a running torque curve holds Run again.
assert.match(workspaceSource, /label="Conductor"[\s\S]{0,200}materials\.conductors\.map/);
assert.match(workspaceSource, /onChange=\{set\('materials', 'conductor', 'winding'\)\}/);
assert.match(workspaceSource, /aluminum: 'Aluminium'/);
assert.match(workspaceSource, /\(!runReady \|\| thermalCurveRunning\)/);
assert.match(workspaceSource, /label="V Angle"[\s\S]{0,200}min=\{0\}\s+max=\{175\}/);
