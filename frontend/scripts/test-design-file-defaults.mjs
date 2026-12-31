import assert from 'node:assert/strict';
import { readdir, readFile } from 'node:fs/promises';
import { importTypeScriptModule } from './import-typescript-module.mjs';

// A loaded design must describe the geometry its file does. Fields a file
// leaves out must not inherit starter-motor values the backend would not use:
// the SPM 24p example inherited tooth shoes wider than its slot opening.
const { LOADED_STATOR_FALLBACKS, parseDesignFile, serializeDesignFile } = await importTypeScriptModule(
  new URL('../src/public/designFile.ts', import.meta.url),
);
const { cloneDefaultConfig } = await importTypeScriptModule(new URL('../src/public/model.ts', import.meta.url));
const { PYLEECAN_REFERENCE_NOTICE } = await importTypeScriptModule(new URL('../src/public/pyleecanReferenceNotice.ts', import.meta.url));
const { changeSlotShape, deriveParallelSlot, slotControls } = await importTypeScriptModule(new URL('../src/public/slotShapes.ts', import.meta.url));
const { changeMagnetLossInput } = await importTypeScriptModule(new URL('../src/public/magnetLossInputs.ts', import.meta.url));
const { asPublicConfig } = await importTypeScriptModule(new URL('../src/public/publicRequest.ts', import.meta.url));
{
  // How the magnets are cut reaches the solve and survives a save; a design without it says nothing about it.
  const plain = cloneDefaultConfig();
  const edits = [['magnet_segments_across_width', 4], ['magnet_segments_along_stack', 10], ['magnet_resistivity_uohm_m', 1.5]];
  const cut = edits.reduce((design, [field, value]) => changeMagnetLossInput(design, field, value), plain);
  const entered = (design) => [design.rotor.magnet_segments_across_width, design.rotor.magnet_segments_along_stack, design.materials.magnet_resistivity_uohm_m];
  assert.deepEqual(entered(cut), [4, 10, 1.5]);
  assert.deepEqual(entered(parseDesignFile(serializeDesignFile(cut, 'cut magnets')).config), [4, 10, 1.5], 'a saved design reopens with its cut magnets');
  assert.deepEqual(entered(asPublicConfig(cut)), [4, 10, 1.5], 'the solve gets them');
  assert.deepEqual(changeMagnetLossInput(changeMagnetLossInput(changeMagnetLossInput(cut, 'magnet_segments_across_width', 1),
    'magnet_segments_along_stack', 1), 'magnet_resistivity_uohm_m', undefined), plain, 'one piece and the grade leave no trace');
  assert.equal(changeMagnetLossInput(plain, 'magnet_width_mm', 9), null);
  assert.equal(changeMagnetLossInput(plain, 'magnet_resistivity_uohm_m', 0.005).materials.magnet_resistivity_uohm_m, 0.005);
  // What the backend and the design file refuse is never stored.
  for (const [field, typed, kept] of [['magnet_segments_across_width', 101, 100], ['magnet_segments_across_width', 2.6, 3], ['magnet_segments_along_stack', 900, 500],
    ['magnet_segments_along_stack', -3, undefined], ['magnet_segments_along_stack', NaN, undefined]]) {
    assert.equal(changeMagnetLossInput(plain, field, typed).rotor[field], kept, `${field} ${typed}`);
  }
  for (const text of [serializeDesignFile(plain, 'plain'), JSON.stringify(asPublicConfig(parseDesignFile(serializeDesignFile(plain, 'plain')).config))]) {
    assert.doesNotMatch(text, /magnet_segments|magnet_resistivity/, 'an ordinary design does not name them');
  }
  const design = JSON.parse(serializeDesignFile(cut, 'cut magnets'));
  for (const [section, field, value] of [['rotor', 'magnet_segments_across_width', 101], ['rotor', 'magnet_segments_across_width', 2.5], ['rotor', 'magnet_segments_along_stack', 501],
    ['rotor', 'magnet_segments_along_stack', 0], ['materials', 'magnet_resistivity_uohm_m', 0], ['materials', 'magnet_resistivity_uohm_m', '1.5']]) {
    assert.throws(() => parseDesignFile(JSON.stringify({ ...design, [section]: { ...design[section], [field]: value } })), /Magnet (pieces|resistivity)/, `${field} ${value}`);
  }
}
for (const layout of ['inner', 'outer']) {
  const file = new URL(`../src/public/surfaceExamples/${layout}-bread_loaf.coilem`, import.meta.url);
  const { config } = parseDesignFile(await readFile(file, 'utf8'));
  const memory = {};
  const tooth = changeSlotShape(config, 'constant_width_tooth', memory);
  assert.equal(tooth.stator.tooth_width_mm, config.stator.tooth_width_mm);
  tooth.stator.tooth_width_mm = 4.25;
  const constant = deriveParallelSlot(tooth);
  const gap = (layout === 'inner' ? constant.stator.ID_mm : constant.stator.OD_mm) / 2;
  const half = Math.PI / constant.stator.slot_count - constant.stator.slot_opening_mm / (2 * gap);
  assert.ok(Math.abs(2 * gap * Math.sin(half) - 4.25) < 1e-10);
  const constantFile = serializeDesignFile(constant, 'parallel tooth');
  assert.equal(JSON.parse(constantFile).stator.slot_opening_mm, undefined);
  assert.deepEqual(parseDesignFile(constantFile).config.stator, constant.stator);
  assert.equal(slotControls(constant).error, '');
  assert.deepEqual(changeSlotShape(constant, 'parallel_tooth', memory), config);
  assert.deepEqual(changeSlotShape(config, 'constant_width_tooth', memory), constant);
  const parallel = changeSlotShape(config, 'parallel_slot', memory);
  parallel.stator.slot_width_mm = 3.25;
  const edited = deriveParallelSlot(parallel);
  assert.equal(slotControls(edited).error, '');
  const saved = JSON.parse(serializeDesignFile(edited, 'parallel'));
  assert.equal(saved.stator.slot_width_mm, 3.25);
  assert.equal(saved.stator.tooth_width_mm, undefined);
  assert.equal(saved.stator.slot_opening_mm, undefined);
  assert.deepEqual(parseDesignFile(JSON.stringify(saved)).config.stator, edited.stator);
  const rounded = changeSlotShape(edited, 'round_bottom', memory);
  assert.equal(rounded.stator.slot_width_mm, 3.25);
  assert.equal(slotControls(rounded).error, '');
  assert.equal(slotControls(rounded).full, 1.625);
  assert.ok(slotControls(rounded).straight > 0);
  const fullFile = serializeDesignFile(rounded, 'full U');
  assert.equal(JSON.parse(fullFile).stator.tooth_width_mm, undefined);
  assert.equal(JSON.parse(fullFile).stator.slot_opening_mm, undefined);
  assert.equal(JSON.parse(fullFile).stator.slot_bottom_radius_mm, undefined);
  assert.deepEqual(parseDesignFile(fullFile).config.stator, rounded.stator);
  const tapered = changeSlotShape(rounded, 'round_bottom', memory, true);
  assert.equal(tapered.stator.tooth_width_mm, config.stator.tooth_width_mm);
  assert.equal(tapered.stator.slot_width_mm, undefined);
  assert.ok(Math.abs(slotControls(tapered).full - (layout === 'inner' ? 1.870 : 1.429)) < 0.001);
  assert.deepEqual(parseDesignFile(serializeDesignFile(tapered, 'legacy round')).config.stator, tapered.stator);
  assert.deepEqual(changeSlotShape(tapered, 'round_bottom', memory, false), rounded);
  rounded.stator.slot_bottom_radius_mm = 0.7;
  assert.equal(slotControls(rounded).flat, 1.85);
  assert.match(slotControls({ ...rounded, stator: { ...rounded.stator, slot_bottom_radius_mm: 2 } }).error, /1.625/);
  assert.deepEqual(parseDesignFile(serializeDesignFile(rounded, 'custom')).config.stator, rounded.stator);
  const restored = changeSlotShape(rounded, 'parallel_tooth', memory);
  assert.deepEqual(restored, config);
  assert.deepEqual(changeSlotShape(restored, 'parallel_slot', memory), edited);
  assert.deepEqual(changeSlotShape(edited, 'round_bottom', memory), rounded);
  assert.throws(() => parseDesignFile(JSON.stringify({ ...saved, stator: { ...saved.stator, slot_bottom_radius_mm: 2 } })));
  assert.equal(config.rotor_layout ?? 'inner', layout);
  assert.equal(config.rotor.magnet_shape, 'bread_loaf');
  assert.equal(config.solve_params.symmetry, 'full');
  if (layout === 'inner') {
    assert.equal(config.rotor.ID_mm, null);
    const example = JSON.parse(await readFile(file, 'utf8'));
    delete example.rotor.ID_mm;
    assert.equal(parseDesignFile(JSON.stringify(example)).config.rotor.ID_mm, null);
  } else {
    assert.equal(config.rotor.ID_mm, 46.8);
  }
}
const surface = cloneDefaultConfig();
Object.assign(surface.rotor, { magnet_shape: 'bread_loaf', magnet_edge_thickness_mm: 1.2, magnet_seat: 'flat' });
const reopenedSurface = parseDesignFile(serializeDesignFile(surface, 'Bread-loaf')).config;
assert.equal(reopenedSurface.rotor.magnet_shape, 'bread_loaf');
assert.equal(reopenedSurface.rotor.magnet_edge_thickness_mm, 1.2);
assert.equal(reopenedSurface.rotor.magnet_seat, 'flat');
delete surface.rotor.magnet_edge_thickness_mm;
assert.throws(() => parseDesignFile(serializeDesignFile(surface, 'Incomplete')), /edge thickness/);

// Inset magnets: kept on save and reopen, left out for surface magnets, refused off an arc SPM inrunner.
const inset = cloneDefaultConfig();
assert.equal('magnet_mounting' in parseDesignFile(serializeDesignFile(inset, 'Surface')).config.rotor, false);
inset.rotor.magnet_mounting = 'inset';
assert.equal(parseDesignFile(serializeDesignFile(inset, 'Inset')).config.rotor.magnet_mounting, 'inset');
for (const change of [
  config => { config.rotor_layout = 'outer'; },
  config => { config.topology = 'IPM'; },
  config => { Object.assign(config.rotor, { magnet_shape: 'rectangular' }); },
  config => { config.rotor.magnet_mounting = 'flush'; },
]) {
  const refused = JSON.parse(serializeDesignFile(inset, 'Refused'));
  change(refused);
  assert.throws(() => parseDesignFile(JSON.stringify(refused)), /Inset magnets need|Unsupported surface magnet/);
}

// Radial magnetization: kept on save and reopen, left out for parallel, refused off an arc SPM design.
const radial = cloneDefaultConfig();
assert.equal('magnetization' in parseDesignFile(serializeDesignFile(radial, 'Parallel')).config.rotor, false);
radial.rotor.magnetization = 'parallel';
assert.equal('magnetization' in parseDesignFile(serializeDesignFile(radial, 'Parallel')).config.rotor, false);
radial.rotor.magnetization = 'radial';
assert.equal(parseDesignFile(serializeDesignFile(radial, 'Radial')).config.rotor.magnetization, 'radial');
const radialOuter = JSON.parse(serializeDesignFile(radial, 'Radial outrunner'));
radialOuter.rotor_layout = 'outer';
assert.equal(parseDesignFile(JSON.stringify(radialOuter)).config.rotor.magnetization, 'radial');
const radialInset = JSON.parse(serializeDesignFile(radial, 'Radial inset'));
radialInset.rotor.magnet_mounting = 'inset';
assert.deepEqual([parseDesignFile(JSON.stringify(radialInset)).config.rotor.magnet_mounting,
  parseDesignFile(JSON.stringify(radialInset)).config.rotor.magnetization], ['inset', 'radial']);
for (const change of [
  config => { config.topology = 'IPM'; },
  config => { Object.assign(config.rotor, { magnet_shape: 'rectangular' }); },
  config => { config.rotor.magnetization = 'tangential'; },
]) {
  const refused = JSON.parse(serializeDesignFile(radial, 'Refused'));
  change(refused);
  assert.throws(() => parseDesignFile(JSON.stringify(refused)), /Radial magnetization needs|Unsupported surface magnet/);
}

const SECTIONS = ['stator', 'rotor', 'winding', 'materials', 'solve_params', 'solve_options'];
const SHOE_FIELDS = Object.keys(LOADED_STATOR_FALLBACKS);

function assertShoeFitsSlot(stator, label) {
  // Mirrors StatorConfig.tooth_shoe_must_fit_slot_pitch in backend/models/config.py.
  if (stator.tooth_shoe_enabled) {
    assert.ok(2 * stator.tooth_shoe_overhang_mm < stator.slot_opening_mm, `${label}: tooth shoes close the slot mouth`);
  }
}

const examplesDir = new URL('../src/public/examples/', import.meta.url);
const examples = (await readdir(examplesDir)).filter((name) => name.endsWith('.openem') || name.endsWith('.coilem')).sort();
assert.ok(examples.length >= 3, 'expected the bundled example designs');
for (const name of examples) {
  const file = JSON.parse(await readFile(new URL(name, examplesDir), 'utf8'));
  const { config } = parseDesignFile(JSON.stringify(file));
  for (const section of SECTIONS) {
    for (const [key, value] of Object.entries(file[section] ?? {})) {
      if (config[section][key] === undefined) continue; // not part of the public model
      assert.deepEqual(config[section][key], value, `${name}: ${section}.${key} changed on load`);
    }
  }
  for (const key of SHOE_FIELDS) {
    if (!(key in file.stator)) assert.equal(config.stator[key], LOADED_STATOR_FALLBACKS[key], `${name}: inherited ${key}`);
  }
  assertShoeFitsSlot(config.stator, name);
}

// A design saved before tooth shoes existed loads without them.
const legacy = JSON.parse(serializeDesignFile(cloneDefaultConfig(), 'Before tooth shoes'));
for (const key of SHOE_FIELDS) delete legacy.stator[key];
const legacyStator = parseDesignFile(JSON.stringify(legacy)).config.stator;
assert.equal(legacyStator.tooth_shoe_enabled, false);
assert.equal(legacyStator.slot_opening_mm, legacy.stator.slot_opening_mm);

// A file that enables shoes without sizing them gets the backend's sizes.
const unsized = JSON.parse(JSON.stringify(legacy));
unsized.stator.tooth_shoe_enabled = true;
const unsizedStator = parseDesignFile(JSON.stringify(unsized)).config.stator;
assert.equal(unsizedStator.tooth_shoe_enabled, true);
assert.equal(unsizedStator.tooth_shoe_height_mm, LOADED_STATOR_FALLBACKS.tooth_shoe_height_mm);
assert.equal(unsizedStator.tooth_shoe_overhang_mm, LOADED_STATOR_FALLBACKS.tooth_shoe_overhang_mm);

// New designs and saved designs keep the starter motor's shoes.
const starter = cloneDefaultConfig();
assert.equal(starter.stator.tooth_shoe_enabled, true);
const reopened = parseDesignFile(serializeDesignFile(starter, 'Starter')).config.stator;
for (const key of SHOE_FIELDS) assert.equal(reopened[key], starter.stator[key], `saved design lost ${key}`);
assertShoeFitsSlot(reopened, 'starter motor');

// A file without a stator section still falls back to the whole starter stator.
const statorless = JSON.parse(serializeDesignFile(starter, 'No stator'));
delete statorless.stator;
assert.deepEqual(parseDesignFile(JSON.stringify(statorless)).config.stator, starter.stator);

console.log(`design file defaults passed (${examples.length} bundled examples)`);

// An experimental HoleM50 design keeps its rotor family and pocket parameters,
// which are not part of the default design the section merge starts from.
const prius = JSON.parse(await readFile(new URL('ornl_prius_2004_holem50.coilem', examplesDir), 'utf8'));
const priusRotor = parseDesignFile(JSON.stringify(prius)).config.rotor;
assert.equal(priusRotor.ipm_topology, 'pyleecan_holem50');
for (const [key, value] of Object.entries(prius.rotor).filter(([key]) => key.startsWith('holem50_'))) {
  assert.equal(priusRotor[key], value, `HoleM50 ${key} lost on load`);
}
const reopenedPrius = parseDesignFile(serializeDesignFile(parseDesignFile(JSON.stringify(prius)).config, 'Prius')).config.rotor;
assert.deepEqual(reopenedPrius, priusRotor, 'HoleM50 rotor changed on save and reopen');
// Other rotor families never pick up HoleM50 fields.
const flat = JSON.parse(JSON.stringify(prius));
flat.rotor.ipm_topology = 'flat_buried';
assert.equal(parseDesignFile(JSON.stringify(flat)).config.rotor.holem50_w0_mm, undefined);

// Mesh build: new designs and files saved before it existed use Precise, the
// node placement the benchmark measured; a design saved with Fast keeps it.
const oldMeshDesign = cloneDefaultConfig();
delete oldMeshDesign.solve_params.mesher;
assert.equal(parseDesignFile(JSON.stringify(oldMeshDesign)).config.solve_params.mesher, 'gmsh');
const triangleDesign = cloneDefaultConfig();
triangleDesign.solve_params.mesher = 'triangle';
assert.equal(parseDesignFile(serializeDesignFile(triangleDesign, 'Triangle')).config.solve_params.mesher, 'triangle');
// The Triangle mesher is gone. Its designs open with any other setting, and MagnetoMesh meshes them.
triangleDesign.solve_params.symmetry = 'auto';
assert.equal(parseDesignFile(JSON.stringify(triangleDesign)).config.solve_params.symmetry, 'auto');
assert.equal(cloneDefaultConfig().solve_params.mesh_build, 'precise');
const beforeMeshBuild = JSON.parse(serializeDesignFile(cloneDefaultConfig(), 'Before mesh build'));
delete beforeMeshBuild.solve_params.mesh_build;
assert.equal(parseDesignFile(JSON.stringify(beforeMeshBuild)).config.solve_params.mesh_build, 'precise');
const fastDesign = cloneDefaultConfig();
fastDesign.solve_params.mesh_build = 'fast';
assert.equal(parseDesignFile(serializeDesignFile(fastDesign, 'Fast mesh')).config.solve_params.mesh_build, 'fast');
console.log('mesh build defaults passed');

// The new design default must not change saved or legacy designs.
assert.equal(cloneDefaultConfig().solve_params.mesher, 'magnetomesh');
const gmshDesign = cloneDefaultConfig();
gmshDesign.solve_params.mesher = 'gmsh';
assert.equal(parseDesignFile(serializeDesignFile(gmshDesign, 'Gmsh')).config.solve_params.mesher, 'gmsh');
const beforeMesher = JSON.parse(serializeDesignFile(cloneDefaultConfig(), 'Before mesher'));
delete beforeMesher.solve_params.mesher;
assert.equal(parseDesignFile(JSON.stringify(beforeMesher)).config.solve_params.mesher, 'gmsh');
const magnetoMeshDesign = cloneDefaultConfig();
magnetoMeshDesign.solve_params.mesher = 'magnetomesh';
assert.equal(parseDesignFile(serializeDesignFile(magnetoMeshDesign, 'MagnetoMesh')).config.solve_params.mesher, 'magnetomesh');
const oddMesher = JSON.parse(serializeDesignFile(cloneDefaultConfig(), 'Odd mesher'));
oddMesher.solve_params.mesher = 'spade';
assert.equal(parseDesignFile(JSON.stringify(oddMesher)).config.solve_params.mesher, 'gmsh');
// Every bundled example names the mesher that new designs use, so its runs carry no note about another one.
for (const folder of ['examples', 'surfaceExamples']) {
  const directory = new URL(`../src/public/${folder}/`, import.meta.url);
  for (const name of (await readdir(directory)).filter(entry => /\.(coilem|openem)$/.test(entry))) {
    assert.equal(parseDesignFile(await readFile(new URL(name, directory), 'utf8')).config.solve_params.mesher, 'magnetomesh', name);
  }
}
console.log('mesher defaults passed');

// Solved region: new designs and files saved before it existed solve the full
// motor, as the benchmark measured; a design saved as a sector keeps it, and
// an unknown value falls back to the full motor.
assert.equal(cloneDefaultConfig().solve_params.symmetry, 'full');
const beforeSymmetry = JSON.parse(serializeDesignFile(cloneDefaultConfig(), 'Before solved region'));
delete beforeSymmetry.solve_params.symmetry;
assert.equal(parseDesignFile(JSON.stringify(beforeSymmetry)).config.solve_params.symmetry, 'full');
const sectorDesign = cloneDefaultConfig();
sectorDesign.solve_params.symmetry = 'auto';
assert.equal(parseDesignFile(serializeDesignFile(sectorDesign, 'Sector')).config.solve_params.symmetry, 'auto');
const oddSymmetry = JSON.parse(serializeDesignFile(cloneDefaultConfig(), 'Odd solved region'));
oddSymmetry.solve_params.symmetry = 'quarter';
assert.equal(parseDesignFile(JSON.stringify(oddSymmetry)).config.solve_params.symmetry, 'full');
console.log('solved region defaults passed');

// The wire is an object the section merge would drop, and the winding
// temperature defaults to null; both survive a save and reload (#136).
const wired = cloneDefaultConfig();
assert.equal(wired.solve_params.winding_temperature_C, null, 'an unset winding temperature means 20 °C');
assert.equal(wired.winding.wire, undefined, 'new designs derive their wire');
wired.winding.wire = { wire_bare_diameter_mm: 0.9, strands_in_hand: 4, end_turn_extension_mm: 12, bogus: 'x' };
wired.solve_params.winding_temperature_C = 120;
const reloadedWire = parseDesignFile(serializeDesignFile(wired, 'Wired')).config;
assert.deepEqual(reloadedWire.winding.wire, { wire_bare_diameter_mm: 0.9, strands_in_hand: 4, end_turn_extension_mm: 12 });
assert.equal(reloadedWire.solve_params.winding_temperature_C, 120);
const ordinary = cloneDefaultConfig();
ordinary.solve_params.motor_input_dc_bus_V = 120;
assert.equal(parseDesignFile(serializeDesignFile(ordinary, '120 V motor')).config.solve_params.motor_input_dc_bus_V, 120);

const badWire = cloneDefaultConfig();
badWire.winding.wire = { wire_bare_diameter_mm: -1 };
assert.equal(parseDesignFile(serializeDesignFile(badWire, 'Bad wire')).config.winding.wire, undefined, 'an unusable wire is dropped');
console.log('wire and winding temperature round-trip passed');

for (const caseId of ['prius-2004-tutorial-bemf-v1', 'prius-2004-loaded-torque-v1']) {
  const file = JSON.parse(await readFile(new URL(`${caseId}.coilem`, examplesDir), 'utf8'));
  const first = parseDesignFile(JSON.stringify(file)).config;
  const saved = JSON.parse(serializeDesignFile(first, caseId));
  const reopened = parseDesignFile(JSON.stringify(saved)).config;
  assert.deepEqual(file.reference_notice, PYLEECAN_REFERENCE_NOTICE, `${caseId}: bundled attribution missing`);
  assert.deepEqual(saved.reference_notice, file.reference_notice, `${caseId}: attribution lost on save`);
  // Earlier files had no portable notice; save regenerates it from the fixed
  // reference identity, including when the user changes an operating point.
  const legacyReference = structuredClone(file);
  delete legacyReference.reference_notice;
  const experiment = parseDesignFile(JSON.stringify(legacyReference)).config;
  experiment.solve_params.rated_speed_rpm += 100;
  assert.deepEqual(JSON.parse(serializeDesignFile(experiment, caseId)).reference_notice, file.reference_notice);
  assert.equal(first.geometry_reference, 'pyleecan_prius_2004');
  assert.equal(first.reference_case, caseId);
  assert.deepEqual(reopened, first);
  for (const section of ['stator', 'rotor', 'winding', 'materials']) {
    for (const [key, value] of Object.entries(file[section])) {
      if (value === null && first[section][key] === undefined) continue; // backend null defaults
      assert.deepEqual(first[section][key], value, `${caseId}: changed fixed ${section}.${key}`);
    }
  }
  assert.equal(first.solve_params.magnet_temperature_C, file.solve_params.magnet_temperature_C);
  assert.equal(first.solve_params.max_nonlinear_iterations, 200);
  assert.equal(first.solve_params.current_angle_deg, 140);
  const wrong = structuredClone(file); wrong.solve_params.magnet_temperature_C = 99;
  assert.throws(() => parseDesignFile(JSON.stringify(wrong)), /magnet temperature/);
}
const upstreamNotice = (await readFile(new URL('../../THIRD_PARTY_NOTICES.md', import.meta.url), 'utf8'))
  .split('## Pyleecan Prius reference data')[1].split('```')[1].trim();
assert.equal(PYLEECAN_REFERENCE_NOTICE.license_text.trim(), upstreamNotice, 'standalone designs must carry the complete upstream license');
assert.equal(JSON.parse(serializeDesignFile(cloneDefaultConfig(), 'Ordinary motor')).reference_notice, undefined);
console.log('both Pyleecan reference cases preserve source identity and fixed model on save/reopen');

// The rotor layout survives save and reopen; inner rotors stay unmarked, as
// the backend omits the field for them.
const outer = { ...cloneDefaultConfig(), rotor_layout: 'outer' };
assert.equal(parseDesignFile(serializeDesignFile(outer, 'Outrunner')).config.rotor_layout, 'outer');
assert.equal(parseDesignFile(serializeDesignFile(cloneDefaultConfig(), 'Inrunner')).config.rotor_layout, undefined);
assert.equal(JSON.parse(serializeDesignFile(cloneDefaultConfig(), 'Inrunner')).rotor_layout, undefined);
console.log('rotor layout preserved on save/reopen');

// The Prius Gen 4 reference has no registered case: it opens with its operating point from Solve and
// keeps one of the paper's two magnet temperatures (20 C stays unset, 40 C is written down).
{
  const text = await readFile(new URL('../src/public/examples/prius-gen4-energies-2024.coilem', import.meta.url), 'utf8');
  const gen4 = parseDesignFile(text).config;
  assert.equal(gen4.geometry_reference, 'prius_gen4_energies_2024');
  assert.equal(gen4.reference_case, null);
  assert.equal(gen4.solve_params.magnet_temperature_C, 40);
  const saved = JSON.parse(serializeDesignFile(gen4, 'Prius Gen 4'));
  assert.match(saved.reference_notice.source, /10\.3390\/en17194796/);
  assert.match(saved.reference_notice.license, /CC BY 4\.0/);
  assert.equal(parseDesignFile(JSON.stringify(saved)).config.solve_params.magnet_temperature_C, 40);
  const raw = JSON.parse(text);
  raw.solve_params.magnet_temperature_C = null;
  assert.equal(parseDesignFile(JSON.stringify(raw)).config.solve_params.magnet_temperature_C, null);
  // The Python client writes the 20 C down; the app keeps it unset, as it saves it.
  raw.solve_params.magnet_temperature_C = 20;
  assert.equal(parseDesignFile(JSON.stringify(raw)).config.solve_params.magnet_temperature_C, null);
  raw.solve_params.magnet_temperature_C = 60;
  assert.throws(() => parseDesignFile(JSON.stringify(raw)), /fixed magnet temperature/);
  raw.solve_params.magnet_temperature_C = 40;
  raw.reference_case = 'prius-2004-loaded-torque-v1';
  assert.throws(() => parseDesignFile(JSON.stringify(raw)), /registered case/);
  console.log('Prius Gen 4 reference opens without a case and keeps its magnet temperature and source notice');
}
