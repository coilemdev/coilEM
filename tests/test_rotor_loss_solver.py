"""Full-turn execution preserves native angles, field frames and failure status."""

import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from backend import rotor_iron_loss as rotor_iron
from backend import rotor_loss_solver as rotor
from backend.magnet_loss import MagnetHistory
from backend.models import MotorConfig
from backend.solver_contract import SolveCancelledError

FIXTURE = Path(__file__).resolve().parents[1] / "benchmarks/abcd-v1.9/fixtures/spm_8p12s_concentrated__baseline__native.json"


def config():
    cfg = MotorConfig.model_validate(json.loads(FIXTURE.read_text()))
    cfg.solve_params.current_angle_deg = 180
    cfg.solve_params.rated_speed_rpm = 3000
    return cfg


def analytic_report(angle, *, reused=False, orders=(3, 7)):
    corners = np.array([[10., 0.], [12., 0.], [11., 2.]])
    a = math.radians(angle)
    rotation = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    nodes = corners @ rotation.T
    material_b = np.array([0.2+0.1*math.cos(orders[0]*a), 0.05*math.sin(orders[1]*a)])
    global_b = material_b @ rotation.T
    az = (global_b[0]*nodes[:, 1]-global_b[1]*nodes[:, 0])*1e-3
    return {"mesh_info": {"total_span_deg": 360}, "solve_info": {"nonlinear_convergence": {
        "solution_reused": reused, "tolerance": 1e-5, "scaled_residual": 1e-8,
        "rhs_scaled_residual": 1e-8, "absolute_residual_floor": 1e-12}},
        "field_plot": {"total_span_deg": 360, "nodes_mm": nodes.tolist(), "triangles": [[0, 1, 2]],
                       "regions": ["rotor_core"], "az_nodal": az.tolist()}}


# This winding repeats six times a turn. A field that does as well needs one part of eight positions and the closing one.
# A field of orders 3 and 7 does not repeat, so the closing position is off and the full turn is solved after all.
@pytest.mark.parametrize("orders, solved, repeats", [((6, 18), 9, 6), ((3, 7), 9+33, 1)])
@pytest.mark.parametrize("direction", [-1, 1])
def test_a_turn_and_its_independent_endpoint_produce_the_prescribed_loss(monkeypatch, direction, orders, solved, repeats, tmp_path):
    cfg = config()
    cfg.solve_params.corner_refinement = True
    cfg.solve_params.solve_quality = "standard"
    calls, progress, meshes = [], [], []
    monkeypatch.setattr(rotor, "POSITIONS", 32)

    def mesh(config, *, rotor_angle_deg, rotor_loss_mesh):
        meshes.append((config.solve_params.corner_refinement, rotor_angle_deg, rotor_loss_mesh))
        return {"solve_mesh_artifact": "template"}

    monkeypatch.setattr(rotor, "run_gmsh_mesh_preview", mesh)

    class Motion:
        def __init__(self, template):
            assert template == "template"

        def at_angle(self, config, angle):
            return {"pose": angle}

    def solve(config, *, sweep, rotor_angle_deg, solve_mesh_artifact, nonlinear_tolerance):
        assert not sweep and solve_mesh_artifact["pose"] == rotor_angle_deg
        assert config.solve_params.current_angle_deg == 180
        # The turn's own tolerance, not the one Standard quality would pick (0.01).
        assert nonlinear_tolerance == rotor.NONLINEAR_TOLERANCE == 1e-7
        calls.append(rotor_angle_deg)
        return analytic_report(rotor_angle_deg, orders=orders)

    monkeypatch.setattr(rotor, "FixedMaterialRotorMesh", Motion)
    monkeypatch.setattr(rotor, "run_magneto2d_report", solve)
    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("COILEM_SOLVE_PROFILE", "1")
    rotor.solve_profile._close_own_records()
    rotor.solve_profile.begin()
    try:
        value = rotor.compute_rotor_iron_loss(cfg, direction=direction, workers=2,
                                             on_progress=lambda n, total, angle: progress.append((n, total)))
    finally:
        profile = rotor.solve_profile.finish(None)
    counts = rotor.solve_profile.breakdown(profile)["counts"]
    assert counts["solves"] == solved and counts["meshes_built"] == 1 and counts["meshes_rotated"] == solved
    # One rotor-loss mesh, without the corner profile, and the design itself is left as it was.
    assert meshes == [(False, 0, True)] and cfg.solve_params.corner_refinement
    assert value.status == "experimental", value.status_reason
    part = [direction*60*k/8 for k in range(9)]
    whole = [direction*360*k/32 for k in range(33)] if repeats == 1 else []
    assert sorted(calls) == pytest.approx(sorted(part+whole))
    assert progress[-1] == (solved, solved) and [n for n, _ in progress] == list(range(1, solved+1))
    assert value.repeats_per_turn == repeats and value.samples_per_mechanical_turn == (48 if repeats == 6 else 32)
    assert value.history_positions_including_closure == (9 if repeats == 6 else 33)
    assert value.mechanical_frequency_Hz == 50 and len(value.history_sha256) == 64
    mass = 2e-6*0.05*7650
    c = rotor.MATERIAL.coefficients
    low, high = (50*order for order in orders)
    expected_h = mass*c.kh*(low*0.1**c.alpha+high*0.05**c.alpha)
    expected_e = mass*c.kc*(low**2*0.1**2+high**2*0.05**2)
    assert value.rotor_hysteresis_loss_W == pytest.approx(expected_h, rel=1e-10)
    assert value.rotor_lamination_eddy_loss_W == pytest.approx(expected_e, rel=1e-10)
    assert value.rotor_iron_loss_W == pytest.approx(expected_h+expected_e, rel=1e-10)


class Magnets(MagnetHistory):
    """Magnets whose potential follows the given order of the turn. ``unread`` ones give nothing."""

    def __init__(self, order, *, unread=False):
        super().__init__()
        self.order, self.unread, self.mesh = order, unread, object()

    def add(self, index, artifact, report, mechanical_angle_deg):
        if self.unread:
            self.problem = "No magnets"
        else:
            self.potentials[index] = np.array([math.sin(self.order*math.radians(mechanical_angle_deg)), 0.0])


@pytest.fixture
def turn(monkeypatch):
    """Solves the repeating steel of orders 6 and 18 with the given magnets; ``fail_after`` positions raise ``error``."""

    monkeypatch.setattr(rotor, "POSITIONS", 32)
    monkeypatch.setattr(rotor, "run_gmsh_mesh_preview", lambda *args, **kwargs: {"solve_mesh_artifact": "template"})
    monkeypatch.setattr(rotor, "FixedMaterialRotorMesh", lambda template: SimpleNamespace(at_angle=lambda config, angle: {}))

    def run(magnets, *, fail_after=None, error=None, steel=(6, 18)):
        calls = []

        def solve(config, *, rotor_angle_deg, **_):
            calls.append(rotor_angle_deg)
            if fail_after is not None and len(calls) > fail_after:
                raise error
            return analytic_report(rotor_angle_deg, orders=steel)

        monkeypatch.setattr(rotor, "run_magneto2d_report", solve)
        native, plan, samples = rotor.rotor_field_samples(config(), workers=1, magnets=magnets)
        assert len(samples) == plan.positions+1
        return len(calls), plan, rotor.record_from_samples(native, plan, samples)

    return run


def test_magnets_that_need_the_full_turn_get_it_though_the_steel_repeats(turn):
    magnets = Magnets(1)
    solved, plan, steel = turn(magnets)
    assert solved == 9+33 and plan.parts == 1 and len(magnets.potentials) == 33 and not magnets.needs_more_of_the_turn()
    assert steel.status == "experimental" and steel.repeats_per_turn == 1
    solved, plan, _ = turn(Magnets(6))
    assert solved == 9 and plan.parts == 6


def test_magnets_that_cannot_be_read_do_not_ask_for_more_positions(turn):
    magnets = Magnets(1, unread=True)
    solved, plan, _ = turn(magnets)
    assert solved == 9 and plan.parts == 6
    assert "No magnets" in magnets.record(config(), plan).status_reason


def test_a_full_turn_that_only_the_magnets_needed_may_fail_without_losing_the_steel(turn):
    error = rotor.Magneto2DExecutionError("The solver stopped")
    magnets = Magnets(1)
    _, plan, steel = turn(magnets, fail_after=20, error=error)
    assert plan.parts == 6 and steel.status == "experimental"
    assert steel.rotor_iron_loss_W == pytest.approx(turn(Magnets(6))[2].rotor_iron_loss_W)
    lost = magnets.record(config(), plan)
    assert lost.status == "unavailable" and "does not return to its start" in lost.status_reason
    # The steel needs the full turn itself, so without it there is no result at all.
    with pytest.raises(rotor.Magneto2DExecutionError):
        turn(Magnets(1), fail_after=20, error=error, steel=(3, 7))
    with pytest.raises(SolveCancelledError):
        turn(Magnets(1), fail_after=20, error=SolveCancelledError("Stopped"))


OUTER_FIXTURE = FIXTURE.parents[2] / "af-v1.10/measured-fixtures/spm_outer_14p12s_drone__baseline.json"


def test_an_outer_rotor_is_solved_and_its_result_says_the_ring_is_taken_as_laminated(monkeypatch):
    cfg = MotorConfig.model_validate(json.loads(OUTER_FIXTURE.read_text()))
    cfg.solve_params.nonlinear_solver = "newton"
    assert cfg.rotor_layout == "outer" and rotor.unavailable_reason(cfg) is None
    assert rotor.planned_positions(cfg.model_copy(update={"solve_options": cfg.solve_options.model_copy(
        update={"rotor_iron_loss": True})})) == rotor.POSITIONS//6+1
    monkeypatch.setattr(rotor, "POSITIONS", 32)
    monkeypatch.setattr(rotor, "run_gmsh_mesh_preview", lambda *a, **kw: {"solve_mesh_artifact": "template"})
    monkeypatch.setattr(rotor, "FixedMaterialRotorMesh", lambda template: type("Motion", (), {
        "at_angle": staticmethod(lambda config, angle: {"pose": angle})})())
    monkeypatch.setattr(rotor, "run_magneto2d_report",
                        lambda config, *, sweep, rotor_angle_deg, solve_mesh_artifact, nonlinear_tolerance:
                        analytic_report(rotor_angle_deg))
    value = rotor.compute_rotor_iron_loss(cfg, workers=2)
    assert value.status == "experimental", value.status_reason
    assert value.rotor_iron_loss_W > 0 and "solid steel rotor shell" in value.status_reason
    inner = rotor.compute_rotor_iron_loss(config(), workers=2)
    assert inner.status == "experimental" and "solid steel" not in inner.status_reason


def test_sector_is_explicitly_unavailable_without_starting_an_expensive_full_solve(monkeypatch):
    cfg = config()
    cfg.solve_params.symmetry = "auto"
    monkeypatch.setattr(rotor, "run_gmsh_mesh_preview", lambda *a, **kw: pytest.fail("unsupported solve must not start"))
    value = rotor.compute_rotor_iron_loss(cfg)
    assert value.status == "unavailable" and value.solved_region == "sector"
    assert value.rotor_iron_loss_W is None and "sector" in value.status_reason


def test_picard_is_explicitly_unavailable_without_starting_an_expensive_full_solve(monkeypatch):
    cfg = config()
    cfg.solve_params.nonlinear_solver = "picard"
    monkeypatch.setattr(rotor, "run_gmsh_mesh_preview", lambda *a, **kw: pytest.fail("unsupported solve must not start"))
    assert rotor.planned_positions(cfg) == 0
    value = rotor.compute_rotor_iron_loss(cfg)
    assert value.status == "unavailable" and value.rotor_iron_loss_W is None
    assert "Newton" in value.status_reason and "NoneType" not in value.status_reason


def test_a_position_solved_by_the_picard_fallback_is_refused_in_plain_words():
    # Picard reports raw_max_residual and leaves Newton's residuals empty.
    fallback = analytic_report(0)
    fallback["solve_info"]["nonlinear_convergence"].update(
        method="picard", fallback_from="newton", tolerance=0.05, raw_max_residual=0.04,
        scaled_residual=None, rhs_scaled_residual=None, absolute_residual_floor=None)
    with pytest.raises(ValueError, match="Picard fallback"):
        rotor.field_sample(fallback, 0)
    newton = analytic_report(0)
    newton["solve_info"]["nonlinear_convergence"]["method"] = "newton"
    assert rotor.field_sample(newton, 0) is not None


def test_reused_or_unconverged_native_fields_cannot_be_loss_inputs():
    with pytest.raises(ValueError, match="fresh, converged"):
        rotor.field_sample(analytic_report(0, reused=True), 0)
    bad = analytic_report(0)
    bad["solve_info"]["nonlinear_convergence"].update(scaled_residual=1, rhs_scaled_residual=1)
    with pytest.raises(ValueError, match="fresh, converged"):
        rotor.field_sample(bad, 0)


def test_duplicate_zero_is_not_an_independently_unwrapped_endpoint():
    plan = rotor.RotorSamplingPlan(3000, 32)
    samples = [rotor.field_sample(analytic_report(angle), angle) for angle in (*plan.mechanical_angles_deg, 0.)]
    with pytest.raises(ValueError, match="independent endpoint"):
        rotor.record_from_samples(config(), plan, samples)


def test_cancellation_is_not_converted_to_a_zero_or_unavailable_loss():
    def cancelled():
        raise SolveCancelledError("cancelled")

    with pytest.raises(SolveCancelledError):
        rotor.compute_rotor_iron_loss(config(), check_cancelled=cancelled)


def test_complete_cache_reuses_only_the_same_sampling_and_operating_point(monkeypatch, tmp_path):
    monkeypatch.setattr(rotor, "POSITIONS", 32)
    calls = []

    def compute(cfg, *, direction, **kwargs):
        calls.append(cfg.solve_params.rated_speed_rpm)
        plan = rotor.RotorSamplingPlan(cfg.solve_params.rated_speed_rpm, 32, direction)
        samples = [rotor.field_sample(analytic_report(a), a) for a in (*plan.mechanical_angles_deg, direction*360.)]
        return rotor.record_from_samples(cfg, plan, samples)

    monkeypatch.setattr(rotor, "compute_rotor_iron_loss", compute)
    cfg = config()
    first = rotor.compute_or_cached(cfg, cache_dir=tmp_path)
    progress = []
    second = rotor.compute_or_cached(cfg, cache_dir=tmp_path, on_progress=lambda n, total, a: progress.append((n, total)))
    assert first == second and calls == [3000] and progress == [(33, 33)]
    cfg.solve_params.rated_speed_rpm = 6000
    third = rotor.compute_or_cached(cfg, cache_dir=tmp_path)
    assert calls == [3000, 6000]
    assert third.rotor_hysteresis_loss_W == pytest.approx(2*first.rotor_hysteresis_loss_W)
    assert third.rotor_lamination_eddy_loss_W == pytest.approx(4*first.rotor_lamination_eddy_loss_W)


def test_unavailable_results_do_not_poison_the_complete_history_cache(monkeypatch, tmp_path):
    calls = []

    def compute(cfg, **kwargs):
        calls.append(1)
        return rotor.unavailable(cfg, "Temporary native solver failure.")

    monkeypatch.setattr(rotor, "compute_rotor_iron_loss", compute)
    rotor.compute_or_cached(config(), cache_dir=tmp_path)
    rotor.compute_or_cached(config(), cache_dir=tmp_path)
    assert len(calls) == 2 and not (tmp_path / "rotor-iron-loss-v1.json").exists()


def test_the_rotor_loss_mesh_halves_the_air_gap_slot_mouth_and_magnet_corner_sizes_and_nothing_else():
    pytest.importorskip("gmsh")  # tests/test_magnetomesh_sizes.py checks MagnetoMesh's sizes
    from backend.gmsh_solver import ROTOR_LOSS_FEATURE_SIZE_SCALE, run_gmsh_mesh_preview

    def smallest(out):
        nodes, triangles = np.asarray(out["nodes_mm"]), np.asarray(out["triangles"])
        corners = nodes[triangles]
        edges = np.stack([np.linalg.norm(corners[:, i]-corners[:, (i+1) % 3], axis=1) for i in range(3)], axis=1).max(axis=1)
        regions = np.asarray(out["element_region_ids"])
        return {kind: edges[np.char.startswith(regions, kind)].min() for kind in ("airgap", "stator_tooth", "magnet")}

    cfg = config()
    usual = run_gmsh_mesh_preview(cfg, rotor_angle_deg=0)
    assert usual["triangles"] == run_gmsh_mesh_preview(cfg, rotor_angle_deg=0, rotor_loss_mesh=False)["triangles"]
    fine = run_gmsh_mesh_preview(cfg, rotor_angle_deg=0, rotor_loss_mesh=True)
    before, after = smallest(usual), smallest(fine)
    assert ROTOR_LOSS_FEATURE_SIZE_SCALE == 0.5
    for kind in before:
        assert 0.35 < after[kind] / before[kind] < 0.65, (kind, before[kind], after[kind])
    assert len(usual["triangles"]) < len(fine["triangles"]) < 2.5 * len(usual["triangles"])


@pytest.mark.parametrize("name, parts, positions", [("inner_spm", 6, 64), ("flat_ipm", 6, 64), ("outer_spm", 6, 64), ("distributed_spm", 24, 16)])
def test_a_part_is_sampled_as_finely_as_the_full_turn(name, parts, positions):
    path = Path(__file__).resolve().parents[1] / f"benchmarks/g-v2.0/fixtures/loss_{name}_loaded_3000rpm.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    cfg = MotorConfig.model_validate(raw.get("config", raw))
    plan = rotor.sampling_plan(cfg)
    assert (plan.parts, plan.positions, plan.positions_per_turn) == (parts, positions, rotor.POSITIONS)
    assert plan.closing_angle_deg == pytest.approx(-360/parts) and plan.base_frequency_hz == pytest.approx(50*parts)
    whole = rotor.sampling_plan(cfg, whole_turn=True)
    assert (whole.parts, whole.positions, whole.closing_angle_deg) == (1, rotor.POSITIONS, -360)


# A field that swings by 0.1 T is held to 0.1 mT rms. One that swings by 1 mT is held to 1% of its change.
@pytest.mark.parametrize("swing, near, far", [(0.1, 1e-4, 2e-4), (1e-3, 5e-6, 1e-5)])
def test_a_part_that_ends_near_its_start_is_accepted_and_one_that_does_not_is_refused(swing, near, far):
    plan = rotor.RotorSamplingPlan(3000, 8, -1, parts=6)
    corners = np.array([[[10., 0.], [12., 0.], [11., 2.]]])

    def samples(end):
        angles = (*plan.mechanical_angles_deg, plan.closing_angle_deg)
        fields = [swing*math.cos(6*math.radians(angle)) for angle in angles[:-1]]
        return [rotor_iron.RotorFieldSample(angle, corners, np.array([b]), np.zeros(1), np.array([0]))
                for angle, b in zip(angles, [*fields, fields[0]+end])]

    assert rotor.repeats(plan, samples(near)) and not rotor.repeats(plan, samples(far))
    accepted = rotor.record_from_samples(config(), plan, samples(near))
    assert accepted.repeats_per_turn == 6 and accepted.mechanical_frequency_Hz == 50
    with pytest.raises(ValueError, match="closure"):
        rotor.record_from_samples(config(), plan, samples(far))
