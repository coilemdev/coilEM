"""The shared builders draw every supported design exactly as the production geometry does."""
from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path

import pytest

from backend.geometry import validate_geometry
from backend.geometry_ir_builders import (
    GenericStatorSpec,
    _build_wall_stator_regions,
    tapered_slot_wall,
)
from backend.geometry_ir_from_config import SharedGeometryUnsupported, shared_geometry_specs
from backend.models import MotorConfig
from tools.compare_shared_geometry import _find_configs, compare, differences, family, repo_configs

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


def _design_file(path: str, *, stator: dict | None = None, rotor: dict | None = None) -> MotorConfig:
    found: list = []
    _find_configs(json.loads(Path(path).read_text(encoding="utf-8")), found)
    raw = json.loads(json.dumps(found[0]))
    raw["stator"].update(stator or {})
    raw["rotor"].update(rotor or {})
    return MotorConfig.model_validate(raw)


_OUTRUNNER = "benchmarks/abcd-v1.8/fixtures/spm_outer_14p12s_drone__baseline.json"
_INNER_SPM = "frontend/src/public/examples/validation_spm_24p_small.openem"


@pytest.mark.parametrize(
    ("stator", "rotor"),
    [
        # The builders capped a slot at 96 % of its pitch; the design file allows 99.8 %.
        ({"OD_mm": 24.9, "slot_opening_mm": 6.48}, {}),
        ({"slot_opening_mm": 7.11}, {}),
        # They asked for over 1 mm of ring behind an outrunner's magnets; the design file sets no minimum.
        ({}, {"OD_mm": 33.0}),
        ({}, {"OD_mm": 32.2}),
        # They asked for slots over 1 mm deep; the design file's own minimum is 0.5 mm.
        ({"yoke_thickness_mm": 8.3, "tooth_shoe_enabled": False}, {}),
        ({"yoke_thickness_mm": 8.5, "tooth_shoe_enabled": False}, {}),
    ],
    ids=["mouth 99 % of the pitch", "mouth 97 % of the pitch", "ring 0.6 mm", "ring 0.2 mm", "slot 0.7 mm deep", "slot 0.5 mm deep"],
)
def test_the_builders_draw_an_outrunner_at_the_limits_the_design_file_allows(stator, rotor):
    config = _design_file(_OUTRUNNER, stator=stator, rotor=rotor)
    assert validate_geometry(config) == []
    diff = compare(config)
    assert differences(diff) == {}
    assert diff["outline_mm"] < 1e-9 and diff["shared_validation_issues"] == []


def test_a_slot_under_half_a_millimetre_deep_is_refused(monkeypatch):
    """Preflight and the shared drawing agree on the minimum slot depth."""
    from backend.geometry_ir_motor import build_geometry_ir
    from backend.preview import generate_preview

    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "1")
    for yoke_mm in (16.3, 16.5):
        config = _design_file(_INNER_SPM, stator={"yoke_thickness_mm": yoke_mm})
        assert validate_geometry(config) == []
        assert differences(compare(config)) == {}
    for yoke_mm in (16.7, 19.0):  # 0.3 mm deep, and a yoke 2 mm thicker than the stator
        config = _design_file(_INNER_SPM, stator={"yoke_thickness_mm": yoke_mm})
        assert validate_geometry(config)[0].field == "stator.yoke_thickness_mm"
        with pytest.raises(ValueError, match="Insufficient slot depth"):
            build_geometry_ir(config)
        assert any("Insufficient slot depth" in error.message for error in generate_preview(config).validation_errors)

    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "0")
    assert validate_geometry(_design_file(_INNER_SPM, stator={"yoke_thickness_mm": 16.7})) == []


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


# --- the switch: on by default, COILEM_SHARED_GEOMETRY=0 keeps the product drawing ---------

# Every drawing below names its settings in full. "Unset" is the default, the shared
# builders, so a product drawing that only cleared the variable would compare the
# builders with themselves.
DEFAULT: dict[str, str] = {}
SHARED = {"COILEM_SHARED_GEOMETRY": "1"}
PRODUCT = {"COILEM_SHARED_GEOMETRY": "0"}
PRODUCT_ON_GRID = {"COILEM_SHARED_GEOMETRY": "0", "COILEM_GEOMETRY_GRID": "1"}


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


def _settings(monkeypatch, env):
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
    monkeypatch.delenv("COILEM_GEOMETRY_GRID", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)


def _drawing(config, monkeypatch, env):
    """What build_geometry_ir returns under exactly these settings, and whether the builders drew it."""
    from backend import geometry_ir_from_config
    from backend.geometry_ir_motor import build_geometry_ir

    _settings(monkeypatch, env)
    used = []
    original = geometry_ir_from_config.build_product_geometry_ir

    def recording(*args, **kwargs):
        drawn = original(*args, **kwargs)
        used.append(True)
        return drawn

    with monkeypatch.context() as patch:
        patch.setattr(geometry_ir_from_config, "build_product_geometry_ir", recording)
        return build_geometry_ir(config), bool(used)


@pytest.mark.parametrize("value, enabled", [
    (None, True), ("", True), ("1", True), ("true", True), ("on", True), ("yes", True),
    ("0", False), ("false", False), ("off", False), (" OFF ", False),
])
def test_the_builders_are_on_unless_the_switch_says_zero(monkeypatch, value, enabled):
    from backend.geometry_ir_from_config import geometry_drawing_setting, geometry_grid_enabled, shared_geometry_enabled

    _settings(monkeypatch, {} if value is None else {"COILEM_SHARED_GEOMETRY": value})
    assert shared_geometry_enabled() is enabled
    assert geometry_grid_enabled() is enabled
    assert geometry_drawing_setting() == ({"builders": "shared", "grid_decimals": 9} if enabled else {})


@pytest.mark.parametrize("name", _SUPPORTED)
def test_the_default_drawing_is_the_builders_and_zero_is_the_product_drawing_untouched(name, monkeypatch):
    from backend.geometry_ir_motor import build_analytic_geometry, enrich_geometry_ir_physics

    _source, config = _FAMILIES[name][0]
    default, default_by_builders = _drawing(config, monkeypatch, DEFAULT)
    shared, shared_by_builders = _drawing(config, monkeypatch, SHARED)
    assert default_by_builders and shared_by_builders
    assert default.to_dict() == shared.to_dict()
    fallback, fallback_by_builders = _drawing(config, monkeypatch, PRODUCT)
    assert not fallback_by_builders
    assert fallback.to_dict() == enrich_geometry_ir_physics(build_analytic_geometry(config), config=config).to_dict()
    assert "builder" not in fallback.metadata


@pytest.mark.parametrize("width, thickness", [(2, 4), (4, 4), (8, 4)])
@pytest.mark.parametrize("angle", [0, 17])
def test_flat_ipm_keeps_tangential_width_and_radial_thickness(monkeypatch, width, thickness, angle):
    config = _design_file(
        "benchmarks/abcd-v1.6/fixtures/ipm_flat_8p12s_fsae_contract__dq_I100_g0.json",
        rotor=dict(magnet_width_mm=width, magnet_thickness_mm=thickness,
                   magnet_angle_deg=angle, pocket_clearance_mm=0.25),
    )
    assert not validate_geometry(config)
    expected, _ = _drawing(config, monkeypatch, PRODUCT_ON_GRID)
    actual, used_builders = _drawing(config, monkeypatch, DEFAULT)
    assert used_builders
    _close(expected.to_dict(), actual.to_dict())


@pytest.mark.parametrize("width, thickness", [(2, 4), (4, 4), (8, 4)])
@pytest.mark.parametrize("angle", [0, 17])
def test_v_ipm_keeps_leg_dimensions_and_included_angle(monkeypatch, width, thickness, angle):
    config = _design_file(
        "benchmarks/main-20261009-bad71d9/fixtures/ipm_vshape_8p12s_baseline_contract.json",
        rotor=dict(magnet_width_mm=width, magnet_thickness_mm=thickness,
                   magnet_angle_deg=angle, pocket_clearance_mm=0.25),
    )
    assert not validate_geometry(config)
    layer = shared_geometry_specs(config).rotor.layer
    assert layer.magnet_width_mm == pytest.approx(width)
    assert layer.magnet_thickness_mm == pytest.approx(thickness)
    assert layer.v_angle_deg == pytest.approx(config.rotor.v_angle_deg)
    expected, _ = _drawing(config, monkeypatch, PRODUCT_ON_GRID)
    actual, used_builders = _drawing(config, monkeypatch, DEFAULT)
    assert used_builders
    _close(expected.to_dict(), actual.to_dict())


@pytest.mark.parametrize("name", _SUPPORTED)
def test_the_builders_hand_the_mesher_the_same_description(name, monkeypatch):
    """Names, order, tags, materials, metadata, typed data and outline order all match the product's drawing."""
    _source, config = _FAMILIES[name][0]
    on_grid, product_by_builders = _drawing(config, monkeypatch, PRODUCT_ON_GRID)
    shared, shared_by_builders = _drawing(config, monkeypatch, DEFAULT)
    assert (product_by_builders, shared_by_builders) == (False, True)
    assert [r.region_id for r in shared.regions] == [r.region_id for r in on_grid.regions]
    _close(on_grid.to_dict(), shared.to_dict())


def test_designs_the_builders_cannot_draw_keep_the_product_drawing(monkeypatch):
    refused = next(config for name, rows in _FAMILIES.items() if name not in _SUPPORTED for _source, config in rows)
    kept, by_builders = _drawing(refused, monkeypatch, DEFAULT)
    on_grid, _ = _drawing(refused, monkeypatch, PRODUCT_ON_GRID)
    assert not by_builders
    assert kept.to_dict() == on_grid.to_dict()


def test_the_grid_moves_a_coordinate_by_less_than_a_billionth_of_a_millimetre(monkeypatch):
    _source, config = _FAMILIES[_SUPPORTED[0]][0]
    off_grid, _ = _drawing(config, monkeypatch, PRODUCT)
    on_grid, _ = _drawing(config, monkeypatch, PRODUCT_ON_GRID)
    moved = 0.0
    for before, after in zip(off_grid.regions, on_grid.regions):
        for loop_before, loop_after in zip(before.loops, after.loops):
            for seg_before, seg_after in zip(loop_before.segments, loop_after.segments):
                assert abs(seg_before.start.x_mm - seg_after.start.x_mm) <= 5.0e-10
                assert abs(seg_before.start.y_mm - seg_after.start.y_mm) <= 5.0e-10
                moved = max(moved, abs(seg_before.start.x_mm - seg_after.start.x_mm), abs(seg_before.start.y_mm - seg_after.start.y_mm))
    assert moved > 0.0  # two different drawings were compared


def _meshes(gmsh_solver, config, monkeypatch, **mesh_args):
    meshes = {}
    for name, env in (("grid", PRODUCT_ON_GRID), ("shared", DEFAULT)):
        _settings(monkeypatch, env)
        meshes[name] = gmsh_solver.run_gmsh_mesh_preview(config, **mesh_args)
    return meshes


def _design(name: str, symmetry: str):
    # The first four examples can all be full motors on Windows. Select the requested
    # symmetry from the complete set, independent of directory enumeration order.
    return next(config for _source, config in sorted(_DESIGNS, key=lambda pair: pair[0])
                if config.solve_params.symmetry == symmetry and family(config) == name)


def test_meshes_match_between_the_product_drawing_and_the_builders(monkeypatch):
    """With both drawings on the grid the mesher returns the same nodes, triangles and solver hand-off."""
    gmsh_solver = pytest.importorskip("backend.gmsh_solver")
    if not gmsh_solver.GMSH_AVAILABLE:
        pytest.skip("Gmsh is not installed")
    config = _design("SPM, inner rotor, concentrated 1-layer, shoes", "full")
    meshes = _meshes(gmsh_solver, config, monkeypatch)
    for key in ("nodes_mm", "triangles", "element_region_ids"):
        assert meshes["grid"][key] == meshes["shared"][key], key
    grid_artifact, shared_artifact = (meshes[n]["solve_mesh_artifact"] for n in ("grid", "shared"))
    # The mesh records which drawing made it (it is part of the mesh cache key); nothing else differs.
    drawings = [a["mesh"]["info"]["topology_provenance"]["mesh_policy"].pop("geometry_drawing")
                for a in (grid_artifact, shared_artifact)]
    assert drawings == [{"builders": "product", "grid_decimals": 9}, {"builders": "shared", "grid_decimals": 9}]
    for key in ("mesh", "element_region_ids", "element_magnetization", "element_current_density_a_per_m2"):
        assert grid_artifact[key] == shared_artifact[key], key


def test_the_grid_does_not_move_the_mesh_of_a_sector(monkeypatch):
    """A sector is cut before the grid and rounded in the frame it is meshed in, as 0.6.0 did.

    The product drawing gives the same sector mesh off and on the grid. The builders give the
    same triangles; their nodes differ in the last digits, from the turn back out of the mesh frame.
    """
    gmsh_solver = pytest.importorskip("backend.gmsh_solver")
    if not gmsh_solver.GMSH_AVAILABLE:
        pytest.skip("Gmsh is not installed")
    config = _design("SPM, inner rotor, concentrated 1-layer, shoes", "auto")
    meshes = {}
    for name, env in (("product", PRODUCT), ("grid", PRODUCT_ON_GRID), ("shared", DEFAULT)):
        _settings(monkeypatch, env)
        meshes[name] = gmsh_solver.run_gmsh_mesh_preview(config)
        assert meshes[name]["mesh_info"]["sector"]
    for key in ("nodes_mm", "triangles", "element_region_ids"):
        assert meshes["product"][key] == meshes["grid"][key], key
    for key in ("triangles", "element_region_ids"):
        assert meshes["shared"][key] == meshes["grid"][key], key
    moved = max(abs(a - b) for one, other in zip(meshes["shared"]["nodes_mm"], meshes["grid"]["nodes_mm"], strict=True)
                for a, b in zip(one, other, strict=True))
    assert moved < 1e-9


@pytest.mark.weekly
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
        meshes = _meshes(gmsh_solver, config, monkeypatch, rotor_angle_deg=angle)
        for key in ("nodes_mm", "triangles", "element_region_ids"):
            assert meshes["grid"][key] == meshes["shared"][key], (angle, key)
