"""The hybrid mesher is opt-in, full-circle and independent of reference data."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from backend import gmsh_solver
from backend.geometry_ir_motor import build_geometry_ir
from backend.models import MotorConfig
from backend.public_policy import parse_public_motor_config, public_config_support_error
from backend.qualification import classify_qualification
from backend.rotor_motion_mesh import triangle_metrics
from backend.topology_provenance import build_mesh_signature_payload, uses_sliding_airgap
from backend.triangle_stator import _straight_divisions, mesh_sizes_mm, stator_mesh

ROOT = Path(__file__).resolve().parents[1]
INNER = "tests/fixtures/spm_4p12s_simple.json"
OUTER = "benchmarks/abcd-v1.8/fixtures/spm_outer_10p12s_single_layer__baseline.json"
SHOED = "benchmarks/abcd-v1.5/fixtures/spm_8p12s_example_shoed.json"


def design(path=INNER):
    return json.loads((ROOT / path).read_text(encoding="utf-8-sig"))


@pytest.mark.parametrize("length", [0.02, 0.25, 0.5, 0.501, 1.334, 5.441])
def test_shoe_chord_refinement_keeps_midpoints_and_size_limit(length):
    previous = 1
    for size in (0.375, 0.25, 0.1875, 0.125):
        n = _straight_divisions(17.7 - 0.5j * length, 17.7 + 0.5j * length, size)
        assert n >= 1 and n & (n - 1) == 0
        assert n % previous == 0
        assert length / n <= size
        assert n == 1 or length / (n // 2) > size
        previous = n


def test_shoe_refinement_leaves_radial_flanks_unchanged():
    assert _straight_divisions(17 + 0j, 17.7 + 0j, 0.25) == 3


def test_opt_in_survives_round_trip_and_cannot_reuse_another_meshers_mesh():
    data = design()
    data["solve_params"].pop("mesher", None)
    old = parse_public_motor_config(data)
    assert old.solve_params.mesher == "magnetomesh"
    assert not uses_sliding_airgap(old)
    data["solve_params"]["mesher"] = "magnetomesh"
    assert build_mesh_signature_payload(old) == build_mesh_signature_payload(parse_public_motor_config(data))
    data["solve_params"]["mesher"] = "gmsh"
    assert build_mesh_signature_payload(old) != build_mesh_signature_payload(parse_public_motor_config(data))
    data["solve_params"]["mesher"] = "triangle"
    new = parse_public_motor_config(data)
    assert uses_sliding_airgap(new)
    policy = build_mesh_signature_payload(new)["topology_provenance"]["mesh_policy"]
    assert policy["mesh_method"] == "triangle_stator_gmsh_rotor_v4"
    assert classify_qualification(new)["status"] == "experimental"
    assert MotorConfig.model_validate_json(new.model_dump_json()) == new
    assert build_mesh_signature_payload(old) != build_mesh_signature_payload(new)


@pytest.mark.parametrize("density, version", [("coarse", 4), ("normal", 4), ("fine", 5), ("very_fine", 5)])
def test_triangle_mesh_cache_version(density, version):
    data = design()
    data["solve_params"].update(mesher="triangle", mesh_density=density)
    signature = build_mesh_signature_payload(parse_public_motor_config(data))
    method = signature["topology_provenance"]["mesh_policy"]["mesh_method"]
    assert method == f"triangle_stator_gmsh_rotor_v{version}"


@pytest.mark.parametrize("refine, expected", [(True, 0.48), (False, 0.54)])
def test_plain_very_fine_preserves_bulk_and_rotor_profile(refine, expected):
    data = design(SHOED)
    data["stator"]["tooth_shoe_enabled"] = False
    ir = build_geometry_ir(parse_public_motor_config(data), rotor_angle_deg=0)
    bulk, edge = mesh_sizes_mm(ir, "very_fine", refine=refine, tooth_shoes=False)
    assert bulk == pytest.approx(expected)
    assert edge is None


def test_compact_triangle_keeps_original_mesh_sizes():
    ir = build_geometry_ir(parse_public_motor_config(design()), rotor_angle_deg=0)
    for density in ("fine", "very_fine"):
        assert mesh_sizes_mm(ir, density, refine=True, tooth_shoes=True) == (None, None)


def test_coarse_triangle_preview_budget_and_sliding_pitch(monkeypatch):
    pytest.importorskip("triangle")
    pytest.importorskip("gmsh")
    monkeypatch.setattr(gmsh_solver, "_sliding_template", None)
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
    monkeypatch.delenv("COILEM_GEOMETRY_GRID", raising=False)
    data = design(SHOED)
    data["solve_params"].update(mesh_density="coarse", corner_refinement=True, symmetry="full")
    gmsh = gmsh_solver.run_gmsh_mesh_preview(parse_public_motor_config(data), rotor_angle_deg=0)
    data["solve_params"]["mesher"] = "triangle"
    preview = gmsh_solver.run_gmsh_mesh_preview(parse_public_motor_config(data), rotor_angle_deg=0)
    assert preview["mesh_qa"]["status"] == "pass"
    # Allow for triangulator variation while guarding against the old 6.8x cost.
    for key in ("nodes_mm", "triangles"):
        assert len(preview[key]) < 1.5 * len(gmsh[key])
    motion = preview["mesh_info"]["material_motion_mesh"]
    assert motion["stator_divisions"] == 1152
    assert motion["radial_layers"] == 3


@pytest.mark.parametrize("refine", [False, True])
@pytest.mark.parametrize("density, low, high, divisions, layers", [
    ("normal", 30_000, 51_000, 2304, 5),
    ("fine", 90_000, 110_000, 3456, 5),
    ("very_fine", 270_000, 330_000, 4608, 7),
])
def test_triangle_budget_and_sliding_pitch(monkeypatch, refine, density, low, high, divisions, layers):
    pytest.importorskip("triangle")
    pytest.importorskip("gmsh")
    monkeypatch.setattr(gmsh_solver, "_sliding_template", None)
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
    monkeypatch.delenv("COILEM_GEOMETRY_GRID", raising=False)
    data = design(SHOED)
    data["solve_params"].update(mesher="triangle", mesh_density=density, corner_refinement=refine, symmetry="full")
    preview = gmsh_solver.run_gmsh_mesh_preview(parse_public_motor_config(data), rotor_angle_deg=0)
    assert preview["mesh_qa"]["status"] == "pass"
    # Leave a small margin for platform-dependent Gmsh triangulation.
    assert low <= len(preview["triangles"]) <= high
    motion = preview["mesh_info"]["material_motion_mesh"]
    assert motion["stator_divisions"] == divisions
    assert motion["radial_layers"] == layers
    features = preview["mesh_info"]["refinement_features"]
    if density == "normal":
        assert "magnet_boundary" not in features
        return

    # Check the actual perimeter, including the magnet/back-iron interface.
    # A fine sliding ring by itself leaves long edges hidden inside the rotor.
    artifact = preview["solve_mesh_artifact"]
    magnets = [r["id"] for r in artifact["physics_contract"]["regions"] if r["kind"] == "Magnet"]
    cells = np.asarray(preview["triangles"])[np.isin(artifact["element_region_ids"], magnets)]
    edges = np.concatenate((cells[:, :2], cells[:, 1:], cells[:, [2, 0]]))
    edges, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    a, b = np.asarray(preview["nodes_mm"])[edges[counts == 1]].transpose(1, 0, 2)
    target = 0.4 if density == "fine" else 0.2
    assert np.max(np.linalg.norm(a - b, axis=1)) <= 1.1 * target


@pytest.mark.parametrize("field,value", [("symmetry", "auto"), ("rotor_rotation_model", "fixed_mesh")])
def test_invalid_triangle_settings_fail_closed(field, value):
    data = design()
    data["solve_params"].update(mesher="triangle", **{field: value})
    with pytest.raises(ValueError, match="full-circle SPM"):
        parse_public_motor_config(data)


def test_missing_optional_dependency_is_actionable(monkeypatch):
    monkeypatch.setitem(sys.modules, "triangle", None)
    assert parse_public_motor_config(design()).solve_params.mesher == "gmsh"
    data = design()
    data["solve_params"]["mesher"] = "triangle"
    problem = public_config_support_error(parse_public_motor_config(data), require_solve_params=True)
    assert problem and "select MagnetoMesh" in str(problem)
    with pytest.raises(ValueError, match="triangle==20250106 or select MagnetoMesh"):
        stator_mesh(None, "normal", False)


@pytest.mark.parametrize("path", [INNER, OUTER])
def test_triangle_motion_and_winding_areas(path, monkeypatch):
    pytest.importorskip("triangle")
    pytest.importorskip("gmsh")
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
    monkeypatch.delenv("COILEM_GEOMETRY_GRID", raising=False)
    monkeypatch.setattr(gmsh_solver, "_sliding_template", None)
    data = design(path)
    data["solve_params"].update(mesher="triangle", mesh_density="coarse")
    c = parse_public_motor_config(data)
    stamps = []
    currents = []
    for angle in [7.3, 0]:
        preview = gmsh_solver.run_gmsh_mesh_preview(c, rotor_angle_deg=angle)
        assert preview["mesh_qa"]["status"] == "pass"
        artifact = preview["solve_mesh_artifact"]
        mesh = artifact["mesh"]
        assert mesh["info"]["mesh_source_detail"] == "triangle_stator_gmsh_rotor"
        stamps.append(mesh["info"]["material_motion_mesh"]["template_sha256"])
        contract = artifact["physics_contract"]
        sources = contract["provenance"]["element_region_sources"]
        assert set(sources) == {"triangle_region", "gmsh_physical_surface", "conforming_airgap_band"}
        ids = np.asarray(artifact["element_region_ids"])
        area, _ = triangle_metrics(mesh["nodes"], mesh["triangles"])
        assert np.min(area) > 0
        regions = {r["id"]: r for r in contract["regions"] if r["kind"] == "SlotWinding"}
        actual = {key: float(area[ids == key].sum()) for key in regions}
        assert len(actual) >= c.stator.slot_count
        ir = build_geometry_ir(c, rotor_angle_deg=angle)
        expected = gmsh_solver._current_density_by_ir_region(c, ir, angle, actual)
        for key, r in regions.items():
            assert r["winding"]["area_mm2"] == pytest.approx(actual[key])
            assert r["current_density_a_per_m2"] == pytest.approx(expected[key], abs=1e-6)
        currents.append(expected)
    assert stamps[0] == stamps[1]
    assert currents[0] != currents[1]


def test_sliding_mesh_backpressure(monkeypatch):
    from concurrent.futures import Future

    from backend import solver

    finished, active, waiting = Future(), Future(), Future()
    finished.set_result(None)
    queue = {finished: 1, active: 2, waiting: 3}
    calls = []

    def release_one(pending, **kwargs):
        calls.append(set(pending))
        active.set_result(None)
        return {active}, {waiting}

    monkeypatch.setattr(solver, "wait", release_one)
    solver._wait_for_mesh_capacity(queue, 2, None)
    assert calls == [{active, waiting}]
    assert len(queue) == 3  # Completed reports remain available to the reducer.
    solver._wait_for_mesh_capacity(queue, 2, None)
    assert len(calls) == 1


def test_sliding_mesh_wait_honors_cancellation():
    from concurrent.futures import Future

    from backend.solver import _wait_for_mesh_capacity

    def cancel():
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        _wait_for_mesh_capacity({Future(): None}, 1, cancel)


@pytest.mark.parametrize("path", [INNER, OUTER])
def test_rotor_loss_keeps_graded_stator_air(path, monkeypatch):
    pytest.importorskip("triangle")
    pytest.importorskip("gmsh")
    from backend import rotor_loss_solver as rotor
    from backend.rotor_motion_mesh import FixedMaterialRotorMesh

    data = design(path)
    data["solve_params"].update(mesher="triangle", mesh_density="normal", rated_speed_rpm=3000)
    config = parse_public_motor_config(data)

    class CheckedMotion(Exception):
        pass

    def check_motion(template, *, stator_air_radius_mm):
        info = template["mesh"]["info"]
        inner, outer = info["airgap_inner_radius_mm"], info["airgap_outer_radius_mm"]
        split = inner + (outer - inner) * (1 if config.rotor_layout == "outer" else 2) / 3
        assert stator_air_radius_mm == pytest.approx(split)
        motion = FixedMaterialRotorMesh(template, stator_air_radius_mm=stator_air_radius_mm)
        for angle in (0, -0.9375):
            mesh = motion.at_angle(config, angle)["mesh"]
            area, quality = triangle_metrics(mesh["nodes"], mesh["triangles"][len(motion.keep):])
            assert np.min(area) > 0
            assert np.min(quality) > 0.2
        raise CheckedMotion

    monkeypatch.setattr(rotor, "FixedMaterialRotorMesh", check_motion)
    with pytest.raises(CheckedMotion):
        rotor.rotor_field_samples(config)
