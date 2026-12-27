import { MeshViewer } from '../src/components/tutorials/MeshViewer';
import type { MeshPreviewData } from '../src/components/tutorials/lessonSolveTypes';
import { FieldResultPlot } from '../src/public/FieldResultPlot';
import { statorSteelSaturationTicks } from '../src/public/fluxColorScale';
import { LossMapPanel, LossesCard } from '../src/public/LossesCard';
import { PublicRunComparison } from '../src/public/PublicRunComparison';
import { PublicRunHistory } from '../src/public/PublicRunHistory';
import { savedResultPlayback } from '../src/public/savedRunPlayback';
import type { IronLoss, IronLossDensity, LossBreakdown } from '../src/public/performance';
/** Browser-only fixtures for canvas interaction; never imported by the production entry point. */
import { createRoot } from 'react-dom/client';
import { useState, type CSSProperties } from 'react';
import { MotorCanvas } from '../src/public/MotorCanvas';
import { SolvedFieldViewer } from '../src/public/SolvedFieldViewer';
import { WindingLayoutView } from '../src/public/WindingLayoutView';
import { phaseDriveFrame } from '../src/public/phaseDrive';
import { createFieldPositionLink } from '../src/public/fieldPositionLink';
import { DEFAULT_CONFIG, type GeometryPreview, type MaterialCatalog, type MeshPreview, type PublicFieldLinePlot, type SolveResult } from '../src/public/model';
import m350Curve from '../../materials/electrical-steel/M350-50A.csv?raw';
import { useLayerMenu } from '../src/public/useLayerMenu';
import '../src/styles/variables.css';
import '../src/public/styles.css';

document.documentElement.dataset.theme = 'coilem-amber';
document.documentElement.dataset.skin = 'fable';

const mesh: MeshPreview = {
  nodes_mm: [[-10, -10], [10, -10], [10, 10], [-10, 10], [7, 0], [9, 0], [8, 2], [-8, 0], [-6, 0], [-7, 2]],
  triangles: [[4, 5, 6], [7, 8, 9]],
  regions: ['rotor_core', 'stator_tooth'],
  mesh_info: {}, mesh_qa: {}, generation_time_ms: 0,
};
const denseMesh: MeshPreview = {
  ...mesh,
  triangles: Array.from({ length: 20_000 }, (_, index) => mesh.triangles[index % 2]),
  regions: Array.from({ length: 20_000 }, (_, index) => mesh.regions[index % 2]),
};
const plot: PublicFieldLinePlot = {
  nodes_mm: mesh.nodes_mm,
  triangles: mesh.triangles,
  regions: mesh.regions,
  element_b_mag_t: [1, 1.5],
  element_bx_t: [0.6, 0.9],
  element_by_t: [0.8, 1.2],
  contour_levels: [{ level: 0, segments_mm: [[-10, -10, 10, 10]] }],
  az_min: 0, az_max: 1, n_pole_pitches: 8, total_span_deg: 360,
};
const result = { field_line_plot: plot } as SolveResult;
const materialCatalog = {
  models: { 'M350-50A': { curve: { points: m350Curve.split('\n')
    .filter(line => line && !line.startsWith('#') && !line.startsWith('B_T'))
    .map(line => line.split(',').map(Number)).map(([b, h]) => [h, b]) } } },
} as MaterialCatalog;
const saturatedResult = { field_line_plot: { ...plot,
  element_b_mag_t: [2.133, 1.65], element_bx_t: [1.2798, 0.99], element_by_t: [1.7064, 1.32],
} } as SolveResult;
const smallConfig = {
  ...DEFAULT_CONFIG,
  stator: { ...DEFAULT_CONFIG.stator, OD_mm: 20, ID_mm: 12, yoke_thickness_mm: 2 },
  rotor: { ...DEFAULT_CONFIG.rotor, OD_mm: 10, magnet_thickness_mm: 0.5 },
};
const root = createRoot(document.getElementById('root')!);
const state = { selection: null as unknown };

function MeshMenu() {
  const menu = useLayerMenu();
  return <div className="public-live-stage" style={{ width: 900, height: 650 }}>
    <section className="viewport public-motor-viewport" style={{ width: '100%', height: '100%', '--viewport-dock-height': '186px' } as CSSProperties}>
      <div className="viewport-bottom-bar has-dock-strip">
        <div className="public-dock-strip">Mesh</div>
        <div className="viewport-controls viewport-controls-cad">
          <span className="vc-group">Regions · Quality · Weak elements</span>
          <span className="public-dock-row-break" />
          <span className="vc-group">Overlay · Slots · Tooth · Winding</span>
          <details className="public-field-layer-menu public-dock-more" {...menu}>
            <summary>More</summary>
            <div className="public-field-layer-controls" role="group" aria-label="More mesh layers">
              <button type="button">Magnifier</button>
              <button type="button">Tooth poles</button>
              <button type="button">Coil colors</button>
            </div>
          </details>
          <span className="public-dock-row-break" />
          <span className="vc-group">Spin</span>
        </div>
      </div>
    </section>
  </div>;
}

function renderMesh(angle: number, width = 600, height = 600, dense = false) {
  root.render(<section className="public-motor-viewport" style={{ width, height }}>
    <MotorCanvas geometry={null} mesh={dense ? denseMesh : mesh} mode="mesh" layer="none" rotorAngleDeg={angle}
      onMeshElementSelect={(hit) => { state.selection = hit; }} />
  </section>);
}

function DockedMagnifier({ field, fieldResult = result }: { field: boolean; fieldResult?: SolveResult }) {
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  const [probeSlot, setProbeSlot] = useState<HTMLDivElement | null>(null);
  const [enabled, setEnabled] = useState(false);
  return <div style={{ display: 'flex', gap: 12, width: 1120, height: 700 }}>
    <section className="public-motor-viewport" style={{ width: 740, height: 700 }}>
      {field ? <SolvedFieldViewer magnifierSlot={slot} probeSlot={probeSlot} viewControls="Field solution" config={smallConfig} materials={materialCatalog} geometry={null} result={fieldResult}
        armature={null} armatureBusy={false} armatureError={null} magnetoCompositionAvailable={false} onRequestArmature={() => {}} />
        : <><button type="button" aria-label="Toggle mesh magnifier" onClick={() => setEnabled(value => !value)}>Magnifier</button>
          <div style={{ height: 600 }}><MotorCanvas config={smallConfig} geometry={null} mesh={mesh} mode="mesh" layer="none" magnifier={enabled} magnifierSlot={slot} /></div></>}
    </section>
    <aside className="public-run-plan" style={{ width: 360, minWidth: 360 }}>
      <div className="public-run-plan-scroll">
        <div className="mesh-panel-header">Run plan</div>
        <div className="public-run-magnifier-slot" ref={setSlot} />
        <div className="public-run-field-data-slot" ref={setProbeSlot} />
        <div className="public-run-plan-section" style={{ minHeight: 1000 }}>Analysis</div>
      </div>
    </aside>
  </div>;
}

const circle = (radius: number): Array<[number, number]> => Array.from({ length: 80 }, (_, i) => [radius * Math.cos(i * Math.PI / 40), radius * Math.sin(i * Math.PI / 40)]);
const phaseGeometry: GeometryPreview = {
  regions: [{ region_type: 'stator_yoke', points: circle(10) }, { region_type: 'rotor_core', points: circle(5) }],
  metadata: { stator_od_mm: 20, rotor_od_mm: 10, slot_count: 12, pole_count: 8 },
  validation_errors: [], generation_time_ms: 0,
};
const windingConfig = { ...DEFAULT_CONFIG, stator: { ...DEFAULT_CONFIG.stator, slot_count: 54 }, rotor: { ...DEFAULT_CONFIG.rotor, pole_count: 18 } };
const windingGeometry = { ...phaseGeometry, regions: [],
  winding_layout: Array.from({ length: 54 }, (_, slot_index) => ({ slot_index, phase: ['A', 'B', 'C'][Math.floor(slot_index / 2) % 3], direction: slot_index % 2 ? 'in' : 'out', layer: 1 })),
  winding_coils: Array.from({ length: 27 }, (_, coil_index) => ({ coil_index, slot_in: coil_index * 2, slot_out: coil_index * 2 + 1, phase: ['A', 'B', 'C'][coil_index % 3], polarity: 1, layer: 1, tooth_wound: true })),
} as GeometryPreview;
function WindingHarness() {
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  return <section className="public-motor-viewport" style={{ width: 1100, height: 700 }}>
    <WindingLayoutView config={windingConfig} geometry={windingGeometry} navigationSlot={slot} />
    <div ref={setSlot} />
  </section>;
}

Object.assign(window, { viewportTest: { renderMesh, state, phaseDriveFrame } });
const mode = new URLSearchParams(location.search).get('view');
if (mode === 'run-comparison' || mode === 'run-comparison-with-history') {
  // Compare lives in Results. Here it stands alone, so its tests need no solved run; the run list sits
  // beside it only to check that deleting a run there reaches an open comparison.
  root.render(<div style={{ padding: 20 }}>
    <PublicRunComparison />
    {mode === 'run-comparison-with-history' && <PublicRunHistory />}
  </div>);
} else if (mode === 'tutorial-scale') {
  const tutorialMesh = { ...mesh, config_summary: { topology: 'SPM', slots: 12, poles: 8,
    stator_od_mm: 20, rotor_od_mm: 10, magnet_thickness_mm: 1, stack_length_mm: 10 },
    mesh_info: { num_nodes: mesh.nodes_mm.length, num_triangles: mesh.triangles.length,
      pole_pitch_deg: 45, n_pole_pitches: 8, total_span_deg: 360 },
    n_pole_pitches: 8, total_span_deg: 360,
  } as MeshPreviewData;
  root.render(<div style={{ width: '100%', height: 550 }}><MeshViewer meshData={tutorialMesh} embedded toolbarMode="zoom-only" /></div>);
} else if (mode === 'horizontal-legend') {
  root.render(<div style={{ width: '100%', maxWidth: 900, padding: 24, boxSizing: 'border-box' }}>
    <FieldResultPlot plot={plot} saturationTicks={statorSteelSaturationTicks(DEFAULT_CONFIG, materialCatalog)} />
  </div>);
} else if (mode === 'losses-unavailable') {
  const loss = { speed_rpm: 3000, phase_current_rms_A: 10, electromagnetic_torque_Nm: 1, shaft_torque_Nm: 1,
    electromagnetic_power_W: 314, phase_resistance_ohm: 0.05, winding_temperature_C: 20, copper_loss_W: 15,
    copper_active_loss_W: 10, copper_end_winding_loss_W: 5, iron_loss_W: null,
    iron_hysteresis_loss_W: null, iron_eddy_loss_W: null, iron_loss_status: 'unavailable',
    iron_loss_status_reason: 'Iron loss needs a full or half electrical cycle in equal steps.',
    mechanical_loss_W: 0, total_loss_W: 15, shaft_power_W: 314, input_power_W: 329,
    efficiency_pct: null, efficiency_status: 'unavailable', efficiency_status_reason: 'Efficiency needs the iron loss.' } as LossBreakdown;
  root.render(<div style={{ width: 850, padding: 24 }}><LossesCard loss={loss} /></div>);
} else if (mode === 'losses-split') {
  // Results keeps the loss numbers on a card and shows the map as a plot tab: the two halves of one card, apart.
  const loss = { speed_rpm: 3000, phase_current_rms_A: 10, electromagnetic_torque_Nm: 1, shaft_torque_Nm: 1,
    electromagnetic_power_W: 314, phase_resistance_ohm: 0.05, winding_temperature_C: 20, copper_loss_W: 15,
    copper_active_loss_W: 10, copper_end_winding_loss_W: 5, iron_loss_W: 20,
    iron_hysteresis_loss_W: 12, iron_eddy_loss_W: 8, iron_loss_status: 'experimental',
    iron_loss_status_reason: 'Experimental.', mechanical_loss_W: 0, total_loss_W: 35, shaft_power_W: 314, input_power_W: 349,
    efficiency_pct: 89.97, efficiency_status: 'experimental', efficiency_status_reason: 'Experimental.' } as LossBreakdown;
  const iron = { status: 'experimental', model: 'grade_limit_harmonic_steinmetz', steel: 'M350-50A', electrical_frequency_Hz: 200,
    iron_loss_W: 20, iron_hysteresis_loss_W: 12, iron_eddy_loss_W: 8, stator_iron_mass_kg: 1,
    validated_max_frequency_Hz: 1000, validated_max_flux_density_T: 1.5 } as IronLoss;
  const density = { mesh: 'field_line_plot', element_w_per_kg: plot.triangles.map((_, index) => 3 + 6 * index),
    element_hysteresis_w_per_kg: plot.triangles.map((_, index) => 2 + 3 * index),
    element_eddy_w_per_kg: plot.triangles.map((_, index) => 1 + 3 * index), max_w_per_kg: 9 } as IronLossDensity;
  // As on the Results page: the card sits in the card grid, the panel below it at full width.
  root.render(<div style={{ width: 1100, padding: 24 }}>
    <div className="public-result-detail"><LossesCard loss={loss} iron={iron} density={density} plot={plot} variant="report" map={false} /></div>
    <LossMapPanel loss={loss} iron={iron} density={density} plot={plot} />
  </div>);
} else if (mode === 'tooth-poles' || mode === 'field-axes') {
  const geometry: GeometryPreview = {
    ...phaseGeometry,
    regions: [
      { region_type: 'stator_tooth', points: [[6, 1], [8, 1], [8, 3], [6, 3]] },
      { region_type: 'stator_tooth', points: [[-6, -1], [-8, -1], [-8, -3], [-6, -3]] },
      { region_type: 'slot_0_(a+)', points: [[6, -1], [8, -1], [8, 0], [6, 0]] },
      { region_type: 'magnet_0_north', points: [[4, -1], [5, -1], [5, 1], [4, 1]] },
    ],
    winding_layout: [
      { slot_index: 0, phase: 'A', direction: 'in', layer: 1 },
      { slot_index: 1, phase: 'A', direction: 'out', layer: 1 },
      { slot_index: 6, phase: 'B', direction: 'in', layer: 1 },
      { slot_index: 7, phase: 'B', direction: 'out', layer: 1 },
    ],
  };
  const frames = [0, 180].map(angle => ({ angle_deg: angle, field_frame_artifact: { artifact_id: `tooth-test-${angle}` }, has_pm_only: true }));
  const loadedResult = { ...result, field_line_frames: frames, slot_excitation_frames: [
    { angle_deg: 0, phase_current_a: [2, -2, 0] }, { angle_deg: 150, phase_current_a: [-2, 2, 0] },
    { angle_deg: 180, phase_current_a: [2, -2, 0] },
  ] };
  const armatureFrames = mode === 'field-axes' ? frames.map(frame => {
    const bins = Array.from({ length: 32 }, (_, i) => {
      const angle = i * 360 / 32;
      const br = Math.cos((4 * angle + frame.angle_deg + 90) * Math.PI / 180);
      return { mech_angle_deg: angle, br_t: br, bt_t: 0, br_bt_t2: 0, samples: 1 };
    });
    return { ...frame, airgap_brbt: { span_deg: 360, bin_count: bins.length, sample_count: bins.length, bins } };
  }) : [frames[0], { ...frames[1], angle_deg: 150 }];
  const positionLink = createFieldPositionLink();
  Object.assign(window, { toothPoleFixture: { frame: { ...plot, noload_plot: plot }, positionLink } });
  root.render(<div style={{ width: 1100, height: 700 }}>
    <SolvedFieldViewer viewControls="Field solution" config={smallConfig} geometry={geometry} result={loadedResult}
      armature={{ schema_version: 'coilem.public_field_composition.armature.v1', source: 'magneto2d_exact_br_zero',
        cache_hit: true, elapsed_s: 0, frame_count: armatureFrames.length, frames: armatureFrames }}
      armatureBusy={false} armatureError={null} magnetoCompositionAvailable onRequestArmature={() => {}} positionLink={positionLink} />
  </div>);
} else if (mode === 'image-playback') {
  const positionLink = createFieldPositionLink();
  Object.assign(window, { imagePlaybackFixture: { frame: plot, positionLink } });
  const frames = Array.from({ length: 24 }, (_, index) => {
    const image = (layer: string) => ({ artifact_id: `image-test-${index}-${layer}`, media_type: 'image/png' as const, byte_count: 80 });
    const resultant = { base: image('base'), flux_density: image('heat'), mesh: image('mesh'), field_lines: image('arrows'),
      view_box: '-10 -10 20 20', min_b_t: 0, max_b_t: 1.5, triangle_count: 2, contour_level_count: 1, contour_segment_count: 1 };
    return { index, angle_deg: index * 15, compositions: {
      resultant, pm: { ...resultant, field_lines: image('pm-arrows') },
    } };
  });
  const imageResult: SolveResult = {
    ...result, field_line_plot: null, field_playback: {
      schema_version: 'coilem.field_playback.v1', encoding: 'layered-webp-v1', width_px: 32, height_px: 32,
      frame_count: frames.length, frames, numerical_snapshots: frames.map(({ index }) => ({
        artifact_id: `image-test-${index}-values`, media_type: 'application/json+gzip',
      })),
    },
  };
  root.render(<div style={{ width: 1100, height: 700 }}>
    <SolvedFieldViewer viewControls="Field solution" config={smallConfig} geometry={null} result={imageResult}
      armature={null} armatureBusy={false} armatureError={null} magnetoCompositionAvailable={false}
      onRequestArmature={() => {}} positionLink={positionLink} />
  </div>);
} else if (mode === 'field' || mode === 'pruned-field') {
  root.render(<div style={{ width: 1100, height: 700 }}>
    <SolvedFieldViewer viewControls="Field solution" config={DEFAULT_CONFIG} geometry={null} result={mode === 'pruned-field' ? savedResultPlayback({ ...result, field_line_frames: [{ angle_deg: 0, field_frame_artifact: { artifact_id: 'removed' } }, { angle_deg: 30, field_frame_artifact: { artifact_id: 'removed-too' } }] }, { available: false }) : result}
      armature={null} armatureBusy={false} armatureError={null} magnetoCompositionAvailable={false} onRequestArmature={() => {}} />
  </div>);
} else if (mode === 'saturated-field') root.render(<DockedMagnifier field fieldResult={saturatedResult} />);
else if (mode === 'winding') root.render(<WindingHarness />);
else if (mode === 'phases') root.render(<section className="public-motor-viewport" style={{ width: 1100, height: 700 }}>
  <MotorCanvas config={smallConfig} geometry={phaseGeometry} mode="geometry" layer="phases" onComponentSelect={selection => { state.selection = selection; }} />
</section>);
else if (mode === 'docked-field' || mode === 'docked-mesh') root.render(<DockedMagnifier field={mode === 'docked-field'} />);
else if (mode === 'mesh-menu') root.render(<MeshMenu />);
else renderMesh(90);
