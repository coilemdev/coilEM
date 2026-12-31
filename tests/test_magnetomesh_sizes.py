"""MagnetoMesh's own element sizes: enough layers in the gap, coarse steel, and clear steps between levels."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from backend import gmsh_solver
from backend.gmsh_solver import build_magnetomesh_ir_request, run_gmsh_mesh_preview
from backend.magneto2d_adapter import build_magneto2d_mesh_signature
from backend.magnetomesh_native import magnetomesh_cdylib_available
from backend.magnetomesh_sizes import LEVELS, bulk_size_mm, gap_size_mm, size_fields
from backend.models import MotorConfig
from backend.topology_provenance import build_mesh_policy_provenance

REPO_ROOT = Path(__file__).resolve().parent.parent
MOTORS = {
    "surface": REPO_ROOT / "tests/fixtures/spm_4p12s_simple.json",
    "v_shape": REPO_ROOT / "frontend/src/public/examples/validation_ipm_10p_v_shape_medium.openem",
    "outrunner": REPO_ROOT / "benchmarks/abcd-v1.8/fixtures/spm_outer_14p12s_drone__angle30.json",
}
PRIUS_GEN4 = REPO_ROOT / "frontend/src/public/examples/prius-gen4-energies-2024.coilem"
native = pytest.mark.skipif(not magnetomesh_cdylib_available(), reason="MagnetoMesh is not built")


def _config(path: Path, density: str = "normal", **solve) -> MotorConfig:
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw = raw.get("config", raw)
    raw["solve_params"].update(mesher="magnetomesh", mesh_density=density, symmetry="full", **solve)
    return MotorConfig.model_validate(raw)


def _mesh(config: MotorConfig):
    mesh = run_gmsh_mesh_preview(config)["solve_mesh_artifact"]["mesh"]
    return np.asarray(mesh["nodes"], float), np.asarray(mesh["triangles"], int), mesh["info"]


@pytest.mark.parametrize("motor", MOTORS)
def test_each_level_is_finer_than_the_one_before(motor):
    config = _config(MOTORS[motor])
    sizes = [
        [field.size_mm for field in size_fields(config, level, gap_mm=0.8)] + [bulk_size_mm(config, level)]
        for level in ("coarse", "normal", "fine", "very_fine")
    ]
    for coarser, finer in zip(sizes, sizes[1:]):
        assert all(small < large for large, small in zip(coarser, finer, strict=True))


@native
@pytest.mark.parametrize("motor", MOTORS)
def test_every_level_adds_elements(motor):
    counts = [len(_mesh(_config(MOTORS[motor], level))[1]) for level in ("coarse", "normal", "fine", "very_fine")]
    assert all(finer > 1.5 * coarser for coarser, finer in zip(counts, counts[1:])), counts


@native
@pytest.mark.parametrize("level", ["coarse", "normal", "fine"])
@pytest.mark.parametrize("motor", MOTORS)
def test_the_gap_gets_its_layers(motor, level):
    nodes, triangles, info = _mesh(_config(MOTORS[motor], level))
    inner, outer = sorted((info["airgap_inner_radius_mm"], info["airgap_outer_radius_mm"]))
    corners = nodes[triangles]
    radius = np.hypot(*np.moveaxis(corners.mean(axis=1), -1, 0))
    gap = corners[(radius > inner) & (radius < outer)]
    edges = np.linalg.norm(gap - np.roll(gap, 1, axis=1), axis=2)
    assert np.median(edges) <= 1.3 * (outer - inner) / LEVELS[level].gap_layers


def test_a_wide_gap_still_follows_the_slot_pitch():
    config = _config(MOTORS["surface"])
    pitch = math.pi * config.stator.ID_mm / config.stator.slot_count
    assert gap_size_mm(config, "normal", 50.0) == pytest.approx(pitch / LEVELS["normal"].pitch_elements)


def test_the_rotor_loss_mesh_halves_every_feature_and_keeps_the_bulk():
    config = _config(MOTORS["surface"])
    plain, finer = (size_fields(config, "normal", gap_mm=0.8, shaft_radius_mm=2.0, scale=scale) for scale in (1.0, 0.5))
    assert [field.size_mm for field in finer] == pytest.approx([0.5 * field.size_mm for field in plain])


@pytest.mark.parametrize("bridge_mm", [0.5, 1.0, 2.0])
def test_buried_magnet_corners_follow_the_bridge(bridge_mm):
    config = _config(MOTORS["v_shape"])
    config.rotor.outer_bridge_thickness_mm = bridge_mm
    core, patch = (field for field in size_fields(config, "normal", gap_mm=0.8) if field.feature == "magnet_corner")
    assert core.size_mm < patch.size_mm < 0.25 * bridge_mm
    assert core.reach_mm < bridge_mm < patch.reach_mm


@pytest.mark.parametrize("bridge_mm", [0.0, 0.01])
def test_a_missing_bridge_does_not_ask_for_vanishing_elements(bridge_mm):
    config = _config(MOTORS["v_shape"])
    config.rotor.outer_bridge_thickness_mm = bridge_mm
    gap, *_, core, patch = [field for field in size_fields(config, "normal", gap_mm=0.8) if field.feature != "shaft"]
    assert 0.05 * gap.size_mm < core.size_mm < patch.size_mm


def test_corner_refinement_makes_only_the_corners_finer():
    plain, refined = (
        {field.feature: field.size_mm for field in size_fields(_config(MOTORS["surface"], corner_refinement=on), "normal", gap_mm=0.8)}
        for on in (False, True)
    )
    assert refined["gap"] == plain["gap"]
    assert refined["magnet_corner"] < plain["magnet_corner"] and refined["slot_corner"] < plain["slot_corner"]


def test_gmsh_keeps_the_benchmarked_sizes(monkeypatch):
    if not gmsh_solver.GMSH_AVAILABLE:
        pytest.skip("Gmsh is not installed")
    monkeypatch.setattr(gmsh_solver, "size_fields", lambda *_args, **_kwargs: pytest.fail("Gmsh used MagnetoMesh's sizes"))
    config = _config(MOTORS["surface"], "coarse")
    config.solve_params.mesher = "gmsh"
    assert run_gmsh_mesh_preview(config)["solve_mesh_artifact"]["mesh"]["triangles"]


def test_a_drawn_reference_keeps_the_sizes_it_names(monkeypatch):
    monkeypatch.setattr(gmsh_solver, "size_fields", lambda *_args, **_kwargs: pytest.fail("the reference lost its own sizes"))
    build_magnetomesh_ir_request(_config(PRIUS_GEN4))


def test_the_mesh_records_the_sizes_it_was_made_with():
    config = _config(MOTORS["surface"])
    info = _mesh(config)[2]
    assert info["magnetomesh_bulk_size_mm"] == bulk_size_mm(config, "normal")
    sizes = {field["feature"]: field["size"] for field in info["magnetomesh_size_fields_mm"]}
    assert sizes["slot_corner"] < sizes["gap"] < info["magnetomesh_bulk_size_mm"]
    assert "gmsh_base_lc_mm" not in info and "gmsh_refinement_profile" not in info


@pytest.mark.parametrize("corner_refinement", [False, True])
@pytest.mark.parametrize("level", LEVELS)
def test_corner_fields_end_before_the_middle_of_the_gap(level, corner_refinement):
    config = _config(MOTORS["surface"], corner_refinement=corner_refinement)
    gap, slot, magnet = size_fields(config, level, gap_mm=0.8)
    for corner in (slot, magnet):
        growth = (bulk_size_mm(config, level) - corner.size_mm) / (corner.end_mm - corner.reach_mm)
        assert corner.size_mm + growth * (0.4 - corner.reach_mm) >= gap.size_mm


@pytest.mark.parametrize("motor", MOTORS)
def test_a_design_that_names_no_largest_element_keeps_its_size_and_signature(motor):
    plain = _config(MOTORS[motor], "coarse")
    stored = plain.model_copy(deep=True)
    level = bulk_size_mm(plain, "coarse")
    assert "largest_element_mm" not in build_mesh_policy_provenance(plain)
    assert "largest_element_mm" not in plain.model_dump()["solve_params"]  # saved designs stay as they were

    stored.solve_params.largest_element_mm = level / 2
    assert bulk_size_mm(stored, "coarse") == level / 2
    assert build_magneto2d_mesh_signature(stored) != build_magneto2d_mesh_signature(plain)
    # It only makes a mesh finer: a level that is already finer keeps its own size.
    stored.solve_params.largest_element_mm = level * 2
    assert bulk_size_mm(stored, "coarse") == level


@native
def test_the_largest_element_makes_the_steel_finer_and_never_coarsens_the_gap():
    def measure(config):
        nodes, triangles, _ = _mesh(config)
        corners = nodes[triangles]
        radius = np.hypot(*corners.mean(axis=1).T)
        sides = np.linalg.norm(corners - np.roll(corners, 1, axis=1), axis=2)
        magnet_face = config.rotor.OD_mm / 2 + config.rotor.magnet_thickness_mm
        in_gap = (radius > magnet_face) & (radius < config.stator.ID_mm / 2)
        return int(in_gap.sum()), float(sides.max())

    plain = _config(MOTORS["surface"], "coarse")
    limited = _config(MOTORS["surface"], "coarse", largest_element_mm=bulk_size_mm(plain, "coarse") / 3)
    # Each feature keeps its size and reach; only the way back up to the steel's size gets shorter.
    asked = [
        [(field.feature, field.size_mm, field.reach_mm) for field in size_fields(config, "coarse", gap_mm=1.5)]
        for config in (plain, limited)
    ]
    assert asked[0] == asked[1]
    gap, longest = measure(plain)
    finer_gap, finer_longest = measure(limited)
    assert finer_longest < 0.7 * longest
    # Finer steel can only pull the gap's elements down with it.
    assert finer_gap >= gap > 500
