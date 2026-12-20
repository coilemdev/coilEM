// meshRotorSide.ts: which elements of a mesh turn with the rotor. A mesh names
// air cut into iron `flux_barrier` on the rotor and on the stator alike, so
// the side of the air gap decides for those, not the name.
import assert from 'node:assert/strict';
import { isRotorRegionName, meshRotorElements } from '../src/public/meshRotorSide.ts';

// One small triangle at a radius and an angle, appended to a mesh.
function addElement(mesh, radiusMm, angleDeg, region) {
  const angle = angleDeg * Math.PI / 180;
  const first = mesh.nodes_mm.length;
  for (const [dr, da] of [[-0.1, -0.001], [0.1, -0.001], [0, 0.001]]) {
    mesh.nodes_mm.push([(radiusMm + dr) * Math.cos(angle + da), (radiusMm + dr) * Math.sin(angle + da)]);
  }
  mesh.triangles.push([first, first + 1, first + 2]);
  mesh.regions.push(region);
  return mesh.triangles.length - 1;
}

const emptyMesh = () => ({ nodes_mm: [], triangles: [], regions: [] });

// By name alone: the rotor's parts and the air cut into it turn; the stator's do not.
for (const name of ['rotor_core', 'magnet', 'magnet_n', 'shaft', 'magnet_pocket_air', 'ipm_pocket_3', 'spm_inter_pole_air_2', 'flux_barrier']) {
  assert.equal(isRotorRegionName(name), true, name);
}
for (const name of ['stator_yoke', 'stator_tooth', 'slot_winding', 'airgap', 'mesh']) {
  assert.equal(isRotorRegionName(name), false, name);
}

// An inner rotor: rotor out to 70 mm, air gap 70 to 71 mm, stator beyond.
{
  const mesh = emptyMesh();
  const core = addElement(mesh, 40, 10, 'rotor_core');
  const magnet = addElement(mesh, 60, 20, 'magnet');
  const pocket = addElement(mesh, 62, 25, 'magnet_pocket_air');
  const hole = addElement(mesh, 30, 40, 'flux_barrier');
  const notch = addElement(mesh, 69.8, 50, 'flux_barrier');
  addElement(mesh, 70.2, 0, 'airgap');
  addElement(mesh, 70.8, 180, 'airgap');
  const slotMouth = addElement(mesh, 71.3, 60, 'flux_barrier');
  const slotLiner = addElement(mesh, 85, 60, 'flux_barrier');
  const winding = addElement(mesh, 85, 61, 'slot_winding');
  const yoke = addElement(mesh, 100, 70, 'stator_yoke');
  const rotor = meshRotorElements(mesh);
  assert.equal(rotor.length, mesh.triangles.length);
  for (const index of [core, magnet, pocket, hole, notch]) assert.equal(rotor[index], 1, `${mesh.regions[index]} at element ${index} turns`);
  for (const index of [slotMouth, slotLiner, winding, yoke]) assert.equal(rotor[index], 0, `${mesh.regions[index]} at element ${index} stays`);
  assert.equal(meshRotorElements(mesh), rotor, 'worked out once per mesh');
}

// An outer rotor: stator inside, air gap 50 to 51 mm, rotor beyond.
{
  const mesh = emptyMesh();
  const statorAir = addElement(mesh, 45, 10, 'flux_barrier');
  addElement(mesh, 30, 0, 'stator_yoke');
  addElement(mesh, 50.2, 0, 'airgap');
  addElement(mesh, 50.8, 90, 'airgap');
  const magnet = addElement(mesh, 53, 20, 'magnet');
  const rotorAir = addElement(mesh, 58, 30, 'flux_barrier');
  addElement(mesh, 60, 40, 'rotor_core');
  const rotor = meshRotorElements(mesh);
  assert.equal(rotor[statorAir], 0, 'air cut into an inner stator stays');
  assert.equal(rotor[magnet], 1);
  assert.equal(rotor[rotorAir], 1, 'air cut into an outer rotor turns');
}

// A mesh with no air gap to measure against keeps the name's answer.
{
  const mesh = emptyMesh();
  addElement(mesh, 40, 10, 'rotor_core');
  const barrier = addElement(mesh, 90, 20, 'flux_barrier');
  assert.equal(meshRotorElements(mesh)[barrier], 1);
}

console.log('mesh rotor side: ok');
