// Design errors in plain words: the parallel-paths check reads as a sentence with
// the fixes that work, and each error flags the Design section holding its field.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { importTypeScriptModule } from './import-typescript-module.mjs';

const {
  designErrorSection,
  designErrorText,
  designErrorTitle,
  parallelPathsMessage,
  enteredGeometryError,
  humanizeGeometryMessage,
} = await importTypeScriptModule(new URL('../src/public/designErrors.ts', import.meta.url));
const { coilsPerPhase } = await importTypeScriptModule(new URL('../src/public/toothCoils.ts', import.meta.url));
const { cloneDefaultConfig } = await importTypeScriptModule(new URL('../src/public/model.ts', import.meta.url));

// #369: "rotor steel" in a dimension error is not a material fault.
assert.equal(designErrorTitle('Inset magnets need at least 0.5 mm of rotor steel between them, got 0.258 mm. Reduce magnet width.'), 'Geometry needs attention');
assert.equal(designErrorTitle('Elmer v1 requires M350-50A stator and rotor steel'), 'Material not supported');
assert.equal(designErrorTitle('solve_params.rotor_step_deg: out of range'), 'Solve settings need attention');
// #368: the shoe refusal (backend/geometry.py) is not a winding fault.
assert.equal(designErrorTitle('The 2.5mm tooth shoe leaves 0.00mm of the 2.40mm slot depth. Use a shoe of at most 1.90mm or deepen the slots.'), 'Design needs attention');
assert.equal(designErrorTitle('Unbalanced winding'), 'Winding needs attention');
assert.equal(designErrorTitle('Review the design.'), 'Design needs attention');

function design(slots, poles, type, layers, paths) {
  const config = cloneDefaultConfig();
  config.stator.slot_count = slots;
  config.rotor.pole_count = poles;
  config.winding.type = type;
  config.winding.layers = layers;
  config.winding.parallel_paths = paths;
  return config;
}

// The reported case: 6 slots, 4 poles, coils on alternate teeth, 2 parallel paths.
const reported = design(6, 4, 'concentrated', 1, 2);
const plain = '2 parallel paths can\'t split this winding evenly: it has 1 coil per phase '
  + '(6 slots, coils on alternate teeth), and each path needs the same number of coils in series. '
  + 'Use 1 parallel path, or set Wound teeth to All, which gives 2 coils per phase.';
assert.equal(parallelPathsMessage(reported), plain);

// Fixes list every dividing count, and Wound teeth: All only when it divides too.
assert.equal(
  parallelPathsMessage(design(12, 8, 'concentrated', 1, 3)),
  '3 parallel paths can\'t split this winding evenly: it has 2 coils per phase '
    + '(12 slots, coils on alternate teeth), and each path needs the same number of coils in series. '
    + 'Use 1 or 2 parallel paths.',
);
assert.match(parallelPathsMessage(design(12, 8, 'concentrated', 1, 4)), /Use 1 or 2 parallel paths, or set Wound teeth to All, which gives 4 coils per phase\.$/);
assert.equal(
  parallelPathsMessage(design(24, 4, 'distributed', 2, 3)),
  '3 parallel paths can\'t split this winding evenly: it has 4 coils per phase '
    + '(24 slots, distributed), and each path needs the same number of coils in series. '
    + 'Use 1, 2 or 4 parallel paths.',
);
assert.match(parallelPathsMessage(design(6, 4, 'concentrated', 2, 4)), /\(6 slots, a coil on every tooth\)/);

// No message whenever the paths divide the coils, for every layout the backend winds.
const layouts = JSON.parse(
  await readFile(new URL('../../tests/fixtures/tooth_coil_layouts.json', import.meta.url), 'utf8'),
).cases;
for (const { slot_count: slots, pole_count: poles, layers } of layouts) {
  const coils = coilsPerPhase(slots, poles, 'concentrated', layers);
  for (let paths = 1; paths <= 8; paths += 1) {
    const message = parallelPathsMessage(design(slots, poles, 'concentrated', layers, paths));
    assert.equal(message === null, paths === 1 || coils % paths === 0, `${slots}s${poles}p layers=${layers} paths=${paths}`);
  }
}

// The text shown: the plain sentence for this check, whether the error keeps its
// field (preview, mesh) or arrives flattened from /solve/validate; others unchanged.
const backendMessage = 'parallel_paths=2 does not evenly divide the 1 coils per phase of this concentrated layout '
  + '(6 slots, one coil on every other tooth).';
assert.equal(designErrorText({
  error_code: 'INVALID_GEOMETRY',
  message: backendMessage,
  field: 'winding.parallel_paths',
  suggestion: 'Use one of: [1]',
}, reported), plain);
assert.equal(designErrorText({
  error_code: 'LOCAL_REQUEST_FAILED',
  message: `${backendMessage} Use one of: [1]`,
}, reported), plain);
// Edited since the request so it no longer applies: the backend text stays.
assert.equal(designErrorText({
  error_code: 'INVALID_GEOMETRY',
  message: backendMessage,
  field: 'winding.parallel_paths',
  suggestion: 'Use one of: [1]',
}, design(6, 4, 'concentrated', 1, 1)), `${backendMessage} Use one of: [1]`);
assert.equal(designErrorText({
  error_code: 'INVALID_GEOMETRY',
  message: 'Tooth too narrow.',
  field: 'stator.tooth_width_mm',
  suggestion: 'Widen it.',
}, reported), 'Tooth too narrow. Widen it.');

// Each error flags the section whose control sets its field.
const section = (field) => designErrorSection({ error_code: 'INVALID_GEOMETRY', message: 'x', field });
assert.equal(section('winding.parallel_paths'), 'winding');
assert.equal(section('winding.coil_span'), 'winding');
assert.equal(section('solve_params.current_amplitude_A'), 'winding');
assert.equal(section('stator.slot_count'), 'stator');
assert.equal(section('stator.tooth_width_mm'), 'advanced');
assert.equal(section('rotor.pole_count'), 'rotor');
assert.equal(section('rotor.v_angle_deg'), 'rotor');
assert.equal(section('rotor.v_depth_mm'), 'rotor');
assert.equal(section('materials.stator_steel'), 'materials');
assert.equal(section('solve_params.solve_quality'), null);
assert.equal(section(null), null);
assert.equal(designErrorSection(null), null);
assert.deepEqual(enteredGeometryError('rotor.v_depth_mm', 'Pocket overlaps the shaft'), {
  section: 'rotor', label: 'V Depth', message: 'Pocket overlaps the shaft',
});
assert.equal(enteredGeometryError('stator.slot_count', 'Unbalanced winding'), null);
assert.equal(enteredGeometryError(null, 'Unknown fault'), null);
// The same rotor field is an inrunner's shaft bore and an outrunner's Magnet Seat.
assert.equal(humanizeGeometryMessage('Review rotor.ID_mm.'), 'Review Shaft Bore.');
assert.equal(humanizeGeometryMessage('Review rotor.ID_mm.', true), 'Review Magnet Seat.');
assert.equal(humanizeGeometryMessage('Increase v_depth_mm, reduce magnet_width_mm or magnet_thickness_mm, and review rotor OD_mm.'),
  'Increase V Depth, reduce Magnet Width or Magnet Thick., and review Rotor OD.');
const vMotor = cloneDefaultConfig();
vMotor.topology = 'IPM'; vMotor.rotor.ipm_topology = 'v_shape';
assert.match(designErrorText({ error_code: 'INVALID_GEOMETRY', message: 'V-shape IPM magnet does not fit below the outer bridge' }, vMotor), /Increase V Depth.*reduce Magnet Width/);
assert.match(designErrorText({ error_code: 'INVALID_GEOMETRY', message: 'V-shape IPM pocket overlaps the shaft\/inner-rotor margin' }, vMotor), /Reduce V Depth.*outward/);
// A wide V: the side bridge has no control in the app, so the text names V Angle and Magnet Width.
assert.equal(designErrorText({
  error_code: 'INVALID_GEOMETRY',
  message: 'V-shape IPM magnet pockets of neighbouring poles are only 0.02mm apart, below the requested side bridge 1.20mm',
  field: 'rotor.v_angle_deg',
  suggestion: 'Reduce v_angle_deg or magnet_width_mm, or lower side_bridge_thickness_mm.',
}, vMotor), 'The magnet pockets of neighbouring poles are only 0.02 mm apart; at least 1.20 mm is needed. Reduce V Angle or Magnet Width.');
assert.equal(designErrorText({
  error_code: 'INVALID_GEOMETRY',
  message: 'V-shape IPM magnet pocket crosses into the adjacent pole pitch',
  field: 'rotor.v_angle_deg',
  suggestion: 'Reduce v_angle_deg, magnet_width_mm or inner_web_thickness_mm.',
}, vMotor), 'A magnet pocket extends past its own pole into the next one. Reduce V Angle or Magnet Width.');
assert.equal(designErrorSection({ error_code: 'LOCAL_REQUEST_FAILED', message: `${backendMessage} Use one of: [1]` }), 'winding');

console.log('design error wording and section checks passed');
