"""The shared builders draw every supported design exactly as the production geometry does."""
from __future__ import annotations

import dataclasses
import math

import pytest

from backend.geometry_ir_builders import (
    GenericStatorSpec,
    _build_wall_stator_regions,
    tapered_slot_wall,
)
from backend.geometry_ir_from_config import SharedGeometryUnsupported, shared_geometry_specs
from tools.compare_shared_geometry import compare, family, repo_configs

_DESIGNS = repo_configs()


def _one_per_family(limit: int = 4):
    chosen: dict[str, list] = {}
    for source, config in _DESIGNS:
        chosen.setdefault(family(config), [])
        if len(chosen[family(config)]) < limit:
            chosen[family(config)].append((source, config))
    return chosen


_FAMILIES = _one_per_family()
_SUPPORTED = sorted(name for name in _FAMILIES if "imported geometry" not in name and "holem50" not in name)


def test_the_repo_covers_the_families_this_guards():
    assert len(_SUPPORTED) >= 12
    assert any("outer rotor" in name and ", shoes" in name for name in _SUPPORTED)
    assert any("IPM v_shape" in name for name in _SUPPORTED)
    assert any("distributed 2-layer" in name for name in _SUPPORTED)


@pytest.mark.parametrize("name", _SUPPORTED)
def test_shared_builders_match_the_production_geometry(name):
    for source, config in _FAMILIES[name]:
        diff = compare(config)
        assert diff["outline_mm"] < 1e-9, source
        assert all(abs(pct) < 1e-9 for pct in diff["area_pct"].values()), (source, diff["area_pct"])
        assert diff["count"] == {}, source
        assert diff["winding_mismatches"] == 0, source
        assert diff["coil_side_position_mm"] < 1e-9 and diff["coil_side_area_pct"] < 1e-9, source
        assert diff["magnet_direction_deg"] < 1e-9 and diff["magnet_position_deg"] < 1e-9, source
        assert diff["airgap_radius_mm"] < 1e-12, source
        assert diff["shared_validation_issues"] == [], source


def test_designs_the_builders_cannot_draw_are_refused_not_approximated():
    refused = [config for name, rows in _FAMILIES.items() if name not in _SUPPORTED for _source, config in rows]
    assert refused
    for config in refused:
        with pytest.raises(SharedGeometryUnsupported):
            shared_geometry_specs(config)


def _stator_area(regions) -> float:
    return sum(region.area_mm2 for region in regions)


@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("layers,split", [(1, "radial"), (2, "radial"), (2, "side_by_side")])
@pytest.mark.parametrize("wall_name", ["plain", "shoe", "custom"])
def test_any_slot_wall_gives_a_stator_that_fills_its_ring(layout, layers, split, wall_name):
    """A new tooth style is only a new wall: teeth, coil sides and yoke must still tile the stator ring."""
    spec = GenericStatorSpec(
        rotor_layout=layout, slot_count=12, outer_radius_mm=60.0, inner_radius_mm=30.0, yoke_thickness_mm=8.0,
        tooth_width_mm=7.0, slot_shape="tapered", slot_opening_mm=4.0, layers=layers, layer_split_mode=split,
        tooth_shoe_height_mm=1.5 if wall_name == "shoe" else 0.0, tooth_shoe_overhang_mm=1.0,
    )
    pitch = 2.0 * math.pi / spec.slot_count
    wall = tapered_slot_wall(spec, pitch)
    if wall_name == "custom":
        (r_bore, mouth), (r_back, back) = wall
        r_mid = 0.5 * (r_bore + r_back)
        wall = ((r_bore, mouth), (r_mid, 0.9 * back), (r_back, back))
    regions, bore_angles = _build_wall_stator_regions(spec, wall, pole_count=10)
    assert _stator_area(regions) == pytest.approx(math.pi * (60.0**2 - 30.0**2), rel=1e-12)
    coil_sides = [r for r in regions if r.kind == "SlotWinding"]
    assert len(coil_sides) == 12 * layers
    slot_areas = [sum(r.area_mm2 for r in coil_sides if r.winding_spec.slot_index == s) for s in range(12)]
    assert max(slot_areas) == pytest.approx(min(slot_areas), rel=1e-12)
    if layers == 2:
        for s in range(12):
            first, second = (r.area_mm2 for r in coil_sides if r.winding_spec.slot_index == s)
            assert first == pytest.approx(second, rel=1e-6)
    assert len(bore_angles) >= 24


def test_a_shoe_changes_only_the_tooth_tip():
    plain = GenericStatorSpec(slot_shape="tapered", tooth_shoe_height_mm=0.0)
    shoed = dataclasses.replace(plain, tooth_shoe_height_mm=1.5, tooth_shoe_overhang_mm=0.8)
    pitch = 2.0 * math.pi / plain.slot_count
    assert tapered_slot_wall(shoed, pitch)[-1] == tapered_slot_wall(plain, pitch)[-1]
    assert tapered_slot_wall(shoed, pitch)[0][1] < tapered_slot_wall(plain, pitch)[0][1]


# --- the off-by-default switch -------------------------------------------------------------


def _close(a, b, path="ir"):
    """Same structure and values; floats may differ in their last bits."""
    if isinstance(a, dict) and isinstance(b, dict):
        assert a.keys() == b.keys(), path
        for key in a:
            if key not in ("loop_id", "kind") or "loops" not in path:
                _close(a[key], b[key], f"{path}.{key}")
    elif isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        assert len(a) == len(b), path
        for index, (left, right) in enumerate(zip(a, b)):
            _close(left, right, f"{path}[{index}]")
    elif isinstance(a, float) and isinstance(b, float):
        assert a == pytest.approx(b, rel=1e-9, abs=1e-9), path
    else:
        assert a == b, path


def _product_drawing(config, monkeypatch, **env):
    from backend.geometry_ir_motor import build_geometry_ir

    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
    monkeypatch.delenv("COILEM_GEOMETRY_GRID", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return build_geometry_ir(config)


@pytest.mark.parametrize("name", _SUPPORTED)
def test_the_switch_hands_the_mesher_the_same_description(name, monkeypatch):
    """Names, order, tags, materials, metadata, typed data and outline order all match the product's drawing."""
    _source, config = _FAMILIES[name][0]
    on_grid = _product_drawing(config, monkeypatch, COILEM_GEOMETRY_GRID="1")
    shared = _product_drawing(config, monkeypatch, COILEM_SHARED_GEOMETRY="1")
    assert [r.region_id for r in shared.regions] == [r.region_id for r in on_grid.regions]
    _close(on_grid.to_dict(), shared.to_dict())


def test_the_switch_is_off_by_default_and_the_default_drawing_is_untouched(monkeypatch):
    from backend.geometry_ir_motor import build_analytic_geometry, enrich_geometry_ir_physics

    _source, config = _FAMILIES[_SUPPORTED[0]][0]
    default = _product_drawing(config, monkeypatch)
    assert default.to_dict() == enrich_geometry_ir_physics(build_analytic_geometry(config), config=config).to_dict()
    assert "builder" not in default.metadata


def test_designs_the_builders_cannot_draw_keep_the_product_drawing_under_the_switch(monkeypatch):
    refused = next(config for name, rows in _FAMILIES.items() if name not in _SUPPORTED for _source, config in rows)
    kept = _product_drawing(refused, monkeypatch, COILEM_SHARED_GEOMETRY="1")
    on_grid = _product_drawing(refused, monkeypatch, COILEM_GEOMETRY_GRID="1")
    assert kept.to_dict() == on_grid.to_dict()


def test_the_grid_moves_a_coordinate_by_less_than_a_billionth_of_a_millimetre(monkeypatch):
    _source, config = _FAMILIES[_SUPPORTED[0]][0]
    default = _product_drawing(config, monkeypatch)
    on_grid = _product_drawing(config, monkeypatch, COILEM_GEOMETRY_GRID="1")
    for before, after in zip(default.regions, on_grid.regions):
        for loop_before, loop_after in zip(before.loops, after.loops):
            for seg_before, seg_after in zip(loop_before.segments, loop_after.segments):
                assert abs(seg_before.start.x_mm - seg_after.start.x_mm) <= 5.0e-10
                assert abs(seg_before.start.y_mm - seg_after.start.y_mm) <= 5.0e-10


def test_meshes_match_between_the_product_drawing_and_the_builders(monkeypatch):
    """With both drawings on the grid the mesher returns the same nodes, triangles and solver hand-off."""
    gmsh_solver = pytest.importorskip("backend.gmsh_solver")
    if not gmsh_solver.GMSH_AVAILABLE:
        pytest.skip("Gmsh is not installed")
    _source, config = _FAMILIES["SPM, inner rotor, concentrated 1-layer, shoes"][0]
    meshes = {}
    for name, env in (("grid", "COILEM_GEOMETRY_GRID"), ("shared", "COILEM_SHARED_GEOMETRY")):
        monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
        monkeypatch.delenv("COILEM_GEOMETRY_GRID", raising=False)
        monkeypatch.setenv(env, "1")
        meshes[name] = gmsh_solver.run_gmsh_mesh_preview(config)
    for key in ("nodes_mm", "triangles", "element_region_ids"):
        assert meshes["grid"][key] == meshes["shared"][key], key
    grid_artifact, shared_artifact = (meshes[n]["solve_mesh_artifact"] for n in ("grid", "shared"))
    # The mesh records which drawing made it (it is part of the mesh cache key); nothing else differs.
    drawings = [a["mesh"]["info"]["topology_provenance"]["mesh_policy"].pop("geometry_drawing")
                for a in (grid_artifact, shared_artifact)]
    assert drawings == [{"builders": "product", "grid_decimals": 9}, {"builders": "shared", "grid_decimals": 9}]
    for key in ("mesh", "element_region_ids", "element_magnetization", "element_current_density_a_per_m2"):
        assert grid_artifact[key] == shared_artifact[key], key


def test_a_turned_rotor_meshes_and_matches_on_the_grid(monkeypatch):
    """On the grid an arc's recomputed end can sit a billionth of a millimetre from its corner.

    Without merging the two the outline does not close at some rotor angles
    (1.0714 degrees on a 14-pole 12-slot design in the A-F suite).
    """
    gmsh_solver = pytest.importorskip("backend.gmsh_solver")
    if not gmsh_solver.GMSH_AVAILABLE:
        pytest.skip("Gmsh is not installed")
    _source, config = _FAMILIES["SPM, inner rotor, concentrated 2-layer, no shoes"][0]
    for angle in (1.0714285714, 7.3):
        meshes = {}
        for name, env in (("grid", "COILEM_GEOMETRY_GRID"), ("shared", "COILEM_SHARED_GEOMETRY")):
            monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
            monkeypatch.delenv("COILEM_GEOMETRY_GRID", raising=False)
            monkeypatch.setenv(env, "1")
            meshes[name] = gmsh_solver.run_gmsh_mesh_preview(config, rotor_angle_deg=angle)
        for key in ("nodes_mm", "triangles", "element_region_ids"):
            assert meshes["grid"][key] == meshes["shared"][key], (angle, key)
