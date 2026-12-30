import assert from 'node:assert/strict';
import { importTypeScriptModule } from './import-typescript-module.mjs';

const { cloneDefaultConfig } = await importTypeScriptModule(new URL('../src/public/model.ts', import.meta.url));
const { analysisSummary, analysisPositions, setAnalysisOption, hasTorqueResult, hasBackEmfResult, defaultResultPlot, rotorIronLossUnavailableReason, rotorIronLossSelected } = await importTypeScriptModule(new URL('../src/public/analysisOptions.ts', import.meta.url));
const { asPublicConfig } = await importTypeScriptModule(new URL('../src/public/publicRequest.ts', import.meta.url));
const { LOSSES_FULL_CYCLE_STEP_DEG, applyPublicSolvePreset, ensureLossesFullCycle, selectedSolvePlan } = await importTypeScriptModule(new URL('../src/public/solvePlan.ts', import.meta.url));
const { parseDesignFile } = await importTypeScriptModule(new URL('../src/public/designFile.ts', import.meta.url));

let config = cloneDefaultConfig();
{
  assert.equal(asPublicConfig(config).solve_options.rotor_iron_loss, undefined, 'legacy requests do not opt in');
  const selected = setAnalysisOption(config, 'rotor_iron_loss', true);
  assert.equal(selected.solve_options.losses_efficiency, true, 'rotor selection includes its loss dependency');
  assert.equal(asPublicConfig(selected).solve_options.rotor_iron_loss, true);
  assert.equal(asPublicConfig(selected, 'elmer').solve_options.rotor_iron_loss, undefined);
  assert.equal(setAnalysisOption(selected, 'losses_efficiency', false).solve_options.rotor_iron_loss, undefined);
  assert.equal(parseDesignFile(JSON.stringify(selected)).config.solve_options.rotor_iron_loss, true);
  assert.match(analysisPositions(selected, { analysis_positions: { rotor_iron_loss: 385 } }, 'magneto2d'), /Rotor iron loss 385/);
}
{
  // Rotor iron loss is only offered, sent and listed for designs the backend can solve it for.
  const supported = setAnalysisOption(cloneDefaultConfig(), 'rotor_iron_loss', true);
  assert.equal(rotorIronLossUnavailableReason(supported), null);
  assert.equal(rotorIronLossSelected(supported), true);
  const cases = [
    [(c) => { c.topology = 'IPM'; c.rotor.ipm_topology = 'v_shape'; }, /V-shape/],
    [(c) => { c.solve_params.excitation_mode = 'ideal_six_step_120'; }, /sinusoidal/],
    [(c) => { c.solve_params.symmetry = 'auto'; }, /full motor/],
    [(c) => { c.solve_params.nonlinear_solver = 'picard'; }, /Newton/],
    [(c) => { c.materials.rotor_steel = 'M400-50A'; }, /M350-50A/],
    [(c) => { c.solve_params.rated_speed_rpm = 0; }, /speed/],
    [(c) => { c.geometry_reference = 'pyleecan_prius_2004'; }, /reference/],
  ];
  for (const [change, reason] of cases) {
    const unsupported = structuredClone(supported);
    change(unsupported);
    assert.match(rotorIronLossUnavailableReason(unsupported), reason);
    assert.equal(rotorIronLossSelected(unsupported), false);
    const request = asPublicConfig(unsupported).solve_options;
    assert.equal(request.rotor_iron_loss, undefined, 'an unsupported design is sent without the rotor request');
    assert.equal(request.losses_efficiency, true, 'the other losses and efficiency are still requested');
    assert.doesNotMatch(analysisSummary(unsupported), /Rotor iron loss/);
    assert.equal(unsupported.solve_options.rotor_iron_loss, true, 'the choice is kept for when the design supports it again');
  }
  // An outer-rotor motor is supported like an inner one (its magnets are always surface magnets).
  const outer = structuredClone(supported);
  outer.rotor_layout = 'outer'; outer.topology = 'SPM';
  assert.equal(rotorIronLossUnavailableReason(outer), null);
  assert.equal(rotorIronLossSelected(outer), true);
  const flat = structuredClone(supported);
  flat.topology = 'IPM'; flat.rotor.ipm_topology = 'flat_buried';
  assert.equal(rotorIronLossUnavailableReason(flat), null);
  assert.match(rotorIronLossUnavailableReason(supported, 'elmer'), /Magneto2D/);
}
assert.equal(analysisSummary(config), 'Torque · Back EMF');
assert.equal(config.solve_options.cogging_torque, false);
assert.equal(config.solve_options.losses_efficiency, false);
assert.equal(config.solve_options.torque_speed_envelope, false);
config = setAnalysisOption(config, 'torque_sweep', false);
assert.equal(analysisSummary(config), 'Back EMF');
config = setAnalysisOption(config, 'back_emf', false);
config = setAnalysisOption(config, 'cogging_torque', true);
config = setAnalysisOption(config, 'losses_efficiency', true);
assert.equal(analysisSummary(config), 'Cogging · Losses & efficiency');
{
  // The map line counts only the solves a run will do: stored points are reused.
  const mapped = setAnalysisOption(setAnalysisOption(cloneDefaultConfig(), 'back_emf', false), 'torque_speed_envelope', true);
  const positions = (map) => analysisPositions(mapped, { sweep_positions: 17, analysis_positions: { torque_sweep: 17 }, torque_speed_map: map }, 'magneto2d');
  assert.equal(positions({ solves: 29, positions_per_point: 12 }), 'Torque 17 · Map 29 solves');
  assert.equal(positions({ solves: 29, solves_remaining: 29, positions_per_point: 12 }), 'Torque 17 · Map 29 solves');
  assert.equal(positions({ solves: 29, solves_remaining: 11, positions_per_point: 12 }), 'Torque 17 · Map 11 of 29 solves');
  assert.equal(positions({ solves: 29, solves_remaining: 0, positions_per_point: 12 }), 'Torque 17 · Map stored');
  // Rotor iron and magnet loss add positions at a few points of the map only.
  const rotor = { positions_per_point: 12, rotor_loss_points: 9, rotor_loss_positions_per_point: 65 };
  assert.equal(positions({ solves: 29, solves_remaining: 29, rotor_loss_points_remaining: 9, ...rotor }), 'Torque 17 · Map 29 solves + 9 × 65 rotor positions for rotor loss');
  assert.equal(positions({ solves: 29, solves_remaining: 20, rotor_loss_points_remaining: 0, ...rotor }), 'Torque 17 · Map 20 of 29 solves');
  assert.equal(positions({ solves: 29, solves_remaining: 0, rotor_loss_points_remaining: 0, ...rotor }), 'Torque 17 · Map stored');
}
// Losses keep the chosen plan; only the request is widened to a full cycle at the plan's step.
const lossPlan = c => [c.solve_params.solve_quality, c.solve_params.rotor_sweep_range_deg, c.solve_params.rotor_step_deg, c.solve_params.mesh_density];
for (const [preset, request] of [['quick', ['custom', 360, 14.4, 'coarse']], ['standard', ['custom', 360, 7.5, 'normal']], ['fine', ['fine', 360, 7.5, 'fine']]]) {
  const planned = applyPublicSolvePreset(config, preset, { rotor_sweep_range_deg: preset === 'fine' ? 360 : 60, rotor_step_deg: 7.5 });
  assert.equal(planned.solve_params.solve_quality, preset, 'losses do not rewrite the chosen plan');
  assert.deepEqual(lossPlan(asPublicConfig(planned)), request, `${preset} requests solve a full cycle at the plan's own step`);
  assert.equal(planned.solve_params.solve_quality, preset, 'request preparation must not mutate stored settings');
}
{
  // Torque repeats every 60° electrical. Preview's loss sweep must not land on the same few phases
  // of that ripple in every period, which a position count sharing a factor with 6 does (24 at 15°).
  const positions = 360 / LOSSES_FULL_CYCLE_STEP_DEG.quick;
  const gcd = (a, b) => (b ? gcd(b, a % b) : a);
  assert.ok(Math.abs(positions - Math.round(positions)) < 1e-9, 'the step divides the cycle into whole positions');
  assert.equal(Math.round(positions), 25);
  assert.equal(gcd(Math.round(positions), 6), 1, 'the positions fall on as many different phases of the torque ripple');
}
const withBackEmf = setAnalysisOption(config, 'back_emf', true);
assert.equal(asPublicConfig(withBackEmf).solve_params.solve_quality, 'standard', 'Standard with Back EMF already solves a full cycle');
assert.equal(asPublicConfig(withBackEmf).solve_options.thd_analysis, true, 'and keeps its harmonic analysis');
const customLosses = structuredClone(config);
Object.assign(customLosses.solve_params, { solve_quality: 'custom', rotor_sweep_range_deg: 60, rotor_step_deg: 2 });
assert.deepEqual(lossPlan(asPublicConfig(customLosses)), ['custom', 360, 2, 'normal']);
const request = asPublicConfig(config);
assert.equal(ensureLossesFullCycle(request), request, 'already normalized settings remain stable');
assert.deepEqual(lossPlan(asPublicConfig(config, 'elmer')), lossPlan(config), 'unsupported Elmer analyses do not promote its sweep');
assert.deepEqual(lossPlan(parseDesignFile(JSON.stringify(config)).config), lossPlan(config), 'files open with the plan they were saved with');
const disabled = setAnalysisOption(config, 'losses_efficiency', false);
assert.deepEqual(lossPlan(asPublicConfig(disabled)), lossPlan(config));
assert.equal(asPublicConfig(config).solve_options.thd_analysis, false);
const fine = applyPublicSolvePreset(config, 'fine', { rotor_sweep_range_deg: 360, rotor_step_deg: 7.5 });
assert.equal(fine.solve_options.thd_analysis, false, 'changing accuracy must not re-enable Back EMF');
assert.equal(analysisSummary(config, 'elmer'), 'Select analyses');
assert.equal(asPublicConfig(config, 'elmer').solve_options.losses_efficiency, false);
assert.equal(asPublicConfig(config, 'elmer').solve_options.cogging_torque, false);

// Save/import preserves standalone selections and opt-in analyses.
const reopened = parseDesignFile(JSON.stringify({ ...config, name: 'Standalone analysis' })).config;
assert.deepEqual(reopened.solve_options, config.solve_options);

const result = { summary: { avg_torque_Nm: null, back_emf_fundamental_V: 12 }, solve_metadata: { torque_sweep_computed: false, back_emf_computed: true } };
assert.equal(hasTorqueResult(result), false);
assert.equal(hasBackEmfResult(result), true);
assert.equal(defaultResultPlot(result), 'back-emf');
assert.equal(defaultResultPlot({ ...result, summary: { ...result.summary, back_emf_fundamental_V: null, cogging: {} }, cogging_torque_waveform: {} }), 'cogging');
const mapOnly = setAnalysisOption({ ...cloneDefaultConfig(), solve_options: { ...cloneDefaultConfig().solve_options,
  torque_sweep: false, back_emf: false, thd_analysis: false } }, 'torque_speed_envelope', true);
assert.equal(analysisSummary(mapOnly), 'Torque–speed map');
assert.equal(mapOnly.torque_speed_analysis.preset, 'preview');
assert.equal(mapOnly.torque_speed_analysis.limits.peak_current_A, 60 * Math.SQRT2);
assert.equal(asPublicConfig(mapOnly).solve_options.torque_sweep, false);
assert.equal(asPublicConfig(mapOnly).solve_options.back_emf, false);
assert.equal(asPublicConfig(mapOnly, 'elmer').solve_options.torque_speed_envelope, false);
assert.equal(analysisSummary(mapOnly, 'elmer'), 'Select analyses');
const reopenedMap = parseDesignFile(JSON.stringify(mapOnly)).config;
assert.equal(reopenedMap.solve_options.torque_speed_envelope, true);
assert.deepEqual(reopenedMap.torque_speed_analysis, mapOnly.torque_speed_analysis);
const deselected = setAnalysisOption(reopenedMap, 'torque_speed_envelope', false);
assert.equal(asPublicConfig(deselected).torque_speed_analysis, null, 'unticked maps are omitted from the solve request');
assert.deepEqual(deselected.torque_speed_analysis, reopenedMap.torque_speed_analysis, 'the design keeps settings for a later requested map');
assert.deepEqual(asPublicConfig(setAnalysisOption(deselected, 'torque_speed_envelope', true)).torque_speed_analysis, reopenedMap.torque_speed_analysis);
assert.equal(defaultResultPlot({ ...result, summary: { ...result.summary, back_emf_fundamental_V: null }, torque_speed_analysis: {} }), 'performance');
assert.throws(() => parseDesignFile(JSON.stringify({ ...mapOnly, torque_speed_analysis: {
  ...mapOnly.torque_speed_analysis, limits: { ...mapOnly.torque_speed_analysis.limits, dc_bus_V: -5 },
} })), /Invalid torque–speed map settings/);
// The Maximum accuracy plan is High accuracy's grid on the Very fine mesh, and lights up only for that pair.
{
  const sweep = { rotor_sweep_range_deg: 60, rotor_step_deg: 15 };
  const base = setAnalysisOption(cloneDefaultConfig(), 'back_emf', true);
  const veryFine = applyPublicSolvePreset(base, 'very_fine', sweep);
  assert.equal(veryFine.solve_params.solve_quality, 'fine');
  assert.equal(veryFine.solve_params.mesh_density, 'very_fine');
  assert.equal(veryFine.solve_options.thd_analysis, true);
  assert.equal(selectedSolvePlan(veryFine), 'very_fine');
  assert.equal(selectedSolvePlan(applyPublicSolvePreset(base, 'fine', sweep)), 'fine');
  assert.equal(selectedSolvePlan({ ...base, solve_params: { ...base.solve_params, solve_quality: 'standard', mesh_density: 'very_fine' } }), 'standard');
  assert.equal(applyPublicSolvePreset(veryFine, 'standard', sweep).solve_params.mesh_density, 'normal');
  assert.equal(selectedSolvePlan(parseDesignFile(JSON.stringify(veryFine)).config), 'very_fine', 'files reopen on the Maximum accuracy plan');
}
console.log('Analysis defaults, selection, standalone requests, roundtrip and result availability pass.');
