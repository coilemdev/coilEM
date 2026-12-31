"""A magnet wider than the longest arc of a circle shares every node with the parts around it."""
from __future__ import annotations

import math
from collections import Counter

import pytest

import backend.geometry_ir_from_config as from_config
from backend.geometry_ir_motor import build_geometry_ir
from backend.magneto2d_adapter import run_magneto2d_mesh_preview
from backend.magnetomesh_native import magnetomesh_cdylib_available
from backend.models import MotorConfig
from backend.public_routes.tutorials import _apply_lesson_one_geometry_settings, _lesson_one_tutorial_config
from tools.compare_shared_geometry import repo_configs


def _design(*, arc_pct: float, poles: int = 2, mesher: str = "magnetomesh") -> MotorConfig:
    config = _lesson_one_tutorial_config()
    config.rotor.pole_count = poles
    _apply_lesson_one_geometry_settings(config, 1.0, arc_pct, 4.0)
    config.solve_params.mesher = mesher
    config.solve_params.mesh_density = "coarse"
    return config


def _open_edges(nodes, triangles) -> Counter:
    """Edges with one triangle, by radius. A sound disk has them on its outside only."""
    edges = Counter(tuple(sorted(pair)) for a, b, c in triangles for pair in ((a, b), (b, c), (c, a)))
    outside = max(math.hypot(*node) for node in nodes)
    radii = (math.hypot((nodes[a][0] + nodes[b][0]) / 2, (nodes[a][1] + nodes[b][1]) / 2)
             for (a, b), count in edges.items() if count == 1)
    return Counter(round(radius, 1) for radius in radii if radius < 0.99 * outside)


# A two-pole pocket (35%) or magnet (65%) can hit the 117 degree split exactly.
@pytest.mark.weekly
@pytest.mark.parametrize("mesher", ["magnetomesh", "gmsh"])
@pytest.mark.parametrize("arc_pct", [30.0, 35.0, 60.0, 65.0, 66.0, 74.0, 90.0, 100.0])
def test_a_two_pole_mesh_has_no_open_edges_inside(arc_pct, mesher):
    if mesher == "magnetomesh" and not magnetomesh_cdylib_available():
        pytest.skip("the MagnetoMesh library is not built")
    if mesher == "gmsh":
        pytest.importorskip("gmsh")
    mesh = run_magneto2d_mesh_preview(_design(arc_pct=arc_pct, mesher=mesher))
    assert _open_edges(mesh["nodes_mm"], mesh["triangles"]) == Counter()


def _corners_on(ir, region_id: str, radius_mm: float) -> set[tuple[float, float]]:
    region = next(region for region in ir.regions if region.region_id == region_id)
    return {(point.x_mm, point.y_mm) for loop in region.loops for point in loop.points_mm
            if abs(math.hypot(point.x_mm, point.y_mm) - radius_mm) < 1.0e-6}


# A narrow magnet leaves an air space wider than the limit instead.
@pytest.mark.parametrize("arc_pct", [30.0, 35.0, 65.0, 74.0, 90.0, 100.0])
def test_wide_parts_have_the_corners_of_the_circles_they_touch(arc_pct):
    ir = build_geometry_ir(_design(arc_pct=arc_pct))
    parts = [region.region_id for region in ir.regions if region.kind in {"Magnet", "MagnetPocketAir"}]
    for circle, radius in (("rotor_core", 32.0), ("airgap", 36.0)):
        around = _corners_on(ir, circle, radius)
        assert around and around == set().union(*(_corners_on(ir, part, radius) for part in parts))


@pytest.mark.parametrize("angle", [0.0, 21.0, 90.0, 179.0])
def test_full_pitch_magnets_occupy_opposite_semicircles(angle):
    ir = build_geometry_ir(_design(arc_pct=100.0), rotor_angle_deg=angle)
    for circle, radius in (("rotor_core", 32.0), ("airgap", 36.0)):
        a, b = (_corners_on(ir, f"magnet_{i}", radius) for i in (0, 1))
        assert len(a & b) == 2  # Only the two pole boundaries are shared.
        assert len(a | b) == 4
        assert a | b == _corners_on(ir, circle, radius)


def test_designs_without_a_wide_part_keep_their_drawing(monkeypatch):
    designs = [config for _, config in repo_configs()][:40] + [_design(arc_pct=74.0, poles=poles) for poles in (4, 6, 8)]
    drawn = [build_geometry_ir(config) for config in designs]
    monkeypatch.setattr(from_config, "_with_shared_corners", lambda ir: ir)
    assert drawn == [build_geometry_ir(config) for config in designs]
