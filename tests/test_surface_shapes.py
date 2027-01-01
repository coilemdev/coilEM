"""Independent dimensions, topology and API checks for the experimental SPM shapes."""
from __future__ import annotations

import argparse
import cmath
import json
import math
from collections import Counter
from dataclasses import replace

import numpy as np
import pytest

from backend.client import Motor
from backend.geometry import magnet_radial_center_mm, validate_geometry
from backend.geometry_ir_builders import (
    GenericStatorSpec,
    SpmRotorSpec,
    _build_wall_stator_regions,
    build_generic_rotor_regions,
    compose_radial_motor_ir,
)
from backend.geometry_ir_motor import build_geometry_ir
from backend.geometry_shapes import SHAPES, profile_for
from backend.gmsh_solver import run_gmsh_mesh_preview
from backend.magnetomesh_native import magnetomesh_cdylib_available
from backend.models import MotorConfig
from backend.preview import generate_preview
from backend.public_policy import parse_public_motor_config
from tools.shape_benchmark import ROOT, config_for, geometry


@pytest.fixture(autouse=True)
def opt_in(monkeypatch):
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)


def test_old_files_and_explicit_defaults():
    old = json.loads((ROOT / "tests/fixtures/spm_4p12s_simple.json").read_text())
    config = MotorConfig.model_validate(old)
    old["rotor"]["magnet_shape"] = "arc"
    old["stator"]["slot_shape"] = "parallel_tooth"
    assert MotorConfig.model_validate(old).model_dump_json() == config.model_dump_json()
    assert "magnet_shape" not in config.rotor.model_dump()
    assert "slot_shape" not in config.stator.model_dump()
    assert config.schema_version == "1.0"


@pytest.mark.parametrize("shape", ["bread_loaf", "rectangular"])
def test_opt_in_and_client_round_trip(shape, monkeypatch, tmp_path):
    c = config_for("inner", shape, 10)
    data = c.model_dump(mode="json")
    assert parse_public_motor_config(data) == c
    motor = Motor.from_request(data)
    saved = motor.save(tmp_path / "motor.json")
    assert Motor.load(saved).to_request() == data
    preview = generate_preview(c)
    assert preview.metadata["qualification"]["status"] == "experimental"
    assert preview.metadata["magnet_shape"] == shape
    assert not preview.validation_errors
    for value in ("0", "true", ""):
        monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", value)
        for entry in (parse_public_motor_config, Motor.from_request):
            with pytest.raises(ValueError, match=shape + " is experimental"):
                entry(data)
        with pytest.raises(ValueError, match=shape):
            build_geometry_ir(c)


@pytest.mark.parametrize("change,message", [
    ({"magnet_shape": "arc", "magnet_seat": "flat", "magnet_edge_thickness_mm": None}, "magnet_seat"),
    ({"magnet_shape": "rectangular"}, "Only bread_loaf"),
    ({"magnet_edge_thickness_mm": 3}, "below 3"),
    ({"magnet_width_mm": 5, "magnet_edge_thickness_mm": 0.2}, "front arc"),
    ({"magnet_width_mm": 24}, "wider than its pole"),
    ({"magnet_edge_thickness_mm": 0.09}, "at least 0.1 mm"),
    ({"ID_mm": 23.5}, "rotor iron or shaft"),
    ({"magnet_thickness_mm": 4.3}, "air gap"),
    ({"ipm_topology": "pyleecan_holem50"}, "HoleM50"),
])
def test_invalid_geometry(change, message):
    data = config_for("inner", "bread_loaf", 10).model_dump()
    data["rotor"].update(change)
    with pytest.raises(ValueError, match=message):
        MotorConfig.model_validate(data)


def _accepted(data, mesher="magnetomesh"):
    config = MotorConfig.model_validate(data)
    errors = validate_geometry(config)
    if errors:
        raise ValueError(errors[0].message + " " + errors[0].suggestion)
    config.solve_params.mesher = mesher
    return config


def _limit(data, key, good, bad):
    """The last value of a rotor dimension that Design accepts on the way from ``good`` to ``bad``."""
    def ok(value):
        try:
            _accepted(data | {"rotor": data["rotor"] | {key: value}})
        except ValueError:
            return False
        return True

    assert ok(good) and not ok(bad)
    for _ in range(40):
        middle = (good + bad) / 2
        good, bad = (middle, bad) if ok(middle) else (good, middle)
    return good


@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("shape", ["bread_loaf", "rectangular"])
def test_the_widest_flat_magnet_leaves_a_gap_that_meshes(layout, shape):
    data = config_for(layout, shape, 10).model_dump()
    width = data["rotor"]["magnet_width_mm"]
    data["rotor"]["magnet_width_mm"] = _limit(data, "magnet_width_mm", width, 3 * width)
    config = _accepted(data)
    profile, poles = profile_for(config), config.rotor.pole_count
    narrow = profile.back - profile.edge if layout == "outer" else profile.back
    corner = complex(narrow, profile.half_width)
    neighbour = corner.conjugate() * cmath.exp(2j * math.pi / poles)
    assert abs(neighbour - corner) >= 0.05 - 1e-6
    if magnetomesh_cdylib_available():
        for angle in (0.0, 41.7):
            assert run_gmsh_mesh_preview(config, rotor_angle_deg=angle)["mesh_qa"]["status"] == "pass"


def test_flat_magnets_that_touch_are_refused():
    data = config_for("inner", "rectangular", 10).model_dump()
    width = data["rotor"]["magnet_width_mm"]
    widest = _limit(data, "magnet_width_mm", width, 3 * width)
    data["rotor"]["magnet_width_mm"] = widest + 0.02
    with pytest.raises(ValueError, match="corners of neighbouring magnets are 0.0.. mm apart. Leave at least 0.05 mm"):
        _accepted(data)


def test_an_outer_flat_magnet_leaves_room_for_the_air_gap_mesh():
    data = config_for("outer", "rectangular", 10).model_dump()
    clearance = profile_for(MotorConfig.model_validate(data)).envelope - data["stator"]["OD_mm"] / 2
    data["rotor"]["ID_mm"] -= 2 * (clearance - 0.1)
    with pytest.raises(ValueError, match="Leave at least 0.15 mm, got 0.1 mm"):
        _accepted(data)
    data["rotor"]["ID_mm"] += 0.1
    config = _accepted(data)
    if magnetomesh_cdylib_available():
        assert run_gmsh_mesh_preview(config, rotor_angle_deg=0.0)["mesh_qa"]["status"] == "pass"


@pytest.mark.parametrize("layout", ["inner", "outer"])
def test_arc_magnets_touch_or_leave_a_gap_that_meshes(layout):
    data = config_for(layout, "bread_loaf", 10).model_dump()
    data["rotor"].pop("magnet_edge_thickness_mm")
    data["rotor"]["magnet_shape"] = "arc"
    centre = magnet_radial_center_mm(MotorConfig.model_validate(data))
    inner = centre - data["rotor"]["magnet_thickness_mm"] / 2
    touching = 2 * math.pi * centre / data["rotor"]["pole_count"]

    def with_gap(gap):
        return data | {"rotor": data["rotor"] | {"magnet_width_mm": touching - gap * centre / inner}}

    with pytest.raises(ValueError, match="Neighbouring magnets are 0.0020mm apart. At least 0.01mm is needed. Reduce magnet width to <= "):
        _accepted(with_gap(0.002))
    for gap in (0.0, 0.01) if layout == "inner" else (0.01,):
        config = _accepted(with_gap(gap))
        if magnetomesh_cdylib_available():
            assert run_gmsh_mesh_preview(config, rotor_angle_deg=0.0)["mesh_qa"]["status"] == "pass"


@pytest.mark.parametrize("symmetry", ["full", "auto"])
@pytest.mark.parametrize("poles,share", [(4, 1.0), (2, 0.5), (8, 1.0)])
def test_magnets_whose_corners_quarter_the_rotor_share_its_surface(poles, share, symmetry):
    """Four corners on the rotor surface make four quarter arcs. They were redrawn as a plain circle, off the magnets."""
    if not magnetomesh_cdylib_available():
        pytest.skip("MagnetoMesh is not built")
    data = config_for("inner", "bread_loaf", 10).model_dump()
    data["rotor"].pop("magnet_edge_thickness_mm")
    data["rotor"].update(magnet_shape="arc", pole_count=poles)
    centre = magnet_radial_center_mm(MotorConfig.model_validate(data))
    data["rotor"]["magnet_width_mm"] = share * 2 * math.pi * centre / poles
    data["solve_params"].update(symmetry=symmetry, mesh_density="coarse")
    config = _accepted(data)
    core = next(r for r in build_geometry_ir(config).regions if r.kind == "RotorCore")
    corners = 2 * poles if share < 1 else poles
    assert len(core.loops[0].segments) == corners
    for angle in (0.0, 33.3):
        assert run_gmsh_mesh_preview(config, rotor_angle_deg=angle)["mesh_qa"]["connected_components"] == 1


@pytest.mark.parametrize("change", [{"topology": "IPM"}, {"geometry_reference": "prius_gen4_energies_2024"}])
def test_no_shape_on_fixed_or_buried_designs(change):
    with pytest.raises(ValueError, match="parametric SPM"):
        MotorConfig.model_validate(config_for("inner", "rectangular", 10).model_dump() | change)


@pytest.mark.parametrize("layout,expected", [("inner", 1.5), ("outer", 0.7)])
@pytest.mark.parametrize("seat", ["flat", "round"])
@pytest.mark.parametrize("shape", ["arc", "bread_loaf", "shallow", "rectangular"])
def test_switch_preserves_clearance_on_drawn_faces(layout, expected, seat, shape):
    data = config_for(layout, "bread_loaf", 10).model_dump()
    rotor = data["rotor"]
    if shape == "shallow":
        rotor["magnet_edge_thickness_mm"] = rotor["magnet_thickness_mm"] - 0.05
    elif shape != "bread_loaf":
        rotor.pop("magnet_edge_thickness_mm")
        rotor["magnet_shape"] = shape
    if shape != "arc":
        rotor["magnet_seat"] = seat
    c = MotorConfig.model_validate(data)
    preview = generate_preview(c)
    assert preview.metadata["airgap_mm"] == pytest.approx(expected)
    pole = next(r for r in preview.regions if r.region_type == "magnet_n_0")
    radii = [math.hypot(x, y) for x, y in pole.points]
    # Straight outer faces reach minimum radius at the midpoint. A sampled
    # crown may straddle the pole axis, so include each segment's midpoint.
    if layout == "outer":
        radii.extend(math.hypot(x+u, y+v)/2 for (x, y), (u, v) in zip(pole.points, pole.points[1:]))
        gap = min(radii) - c.stator.OD_mm/2
    else:
        gap = c.stator.ID_mm/2 - max(radii)
    assert gap == pytest.approx(expected, abs=0.001)


def test_outer_iron_at_block_corner():
    data = config_for("outer", "rectangular", 10).model_dump()
    data["rotor"]["OD_mm"] = data["rotor"]["ID_mm"] + 2.1
    with pytest.raises(ValueError, match="iron behind magnet corners"):
        MotorConfig.model_validate(data)


def check_edges(ir, radii):
    counts = Counter()
    for region in ir.regions:
        for loop in region.loops:
            for seg in loop.segments:
                def key(p):
                    return (round(p.x_mm, 7), round(p.y_mm, 7))
                counts[seg.kind, tuple(sorted([key(seg.start), key(seg.end)])), key(seg.center) if seg.center else None] += 1
    for (kind, (a, b), centre), count in counts.items():
        boundary = kind == "arc" and centre == (0, 0) and any(
            math.isclose(math.hypot(*a), r, abs_tol=1e-6) for r in radii
        )
        assert count == (1 if boundary else 2), (a, b, centre)


@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("seat", ["flat", "round"])
@pytest.mark.parametrize("shape", ["bread_loaf", "rectangular"])
def test_area_front_radius_edges_and_turned_grid(layout, seat, shape):
    c = config_for(layout, shape, 10)
    c.rotor.magnet_seat = seat
    r = c.rotor
    w, t = r.magnet_width_mm, r.magnet_thickness_mm
    expected = w*t
    if shape == "bread_loaf":
        rise = t-r.magnet_edge_thickness_mm
        alpha = 2*math.atan(2*rise/w)
        radius = w/(2*math.sin(alpha))
        expected = w*r.magnet_edge_thickness_mm + radius**2*(alpha-math.sin(alpha)*math.cos(alpha))
        assert profile_for(c).front_radius == pytest.approx(radius, rel=1e-12)
    inner, outer = (0, c.stator.OD_mm/2) if layout == "inner" else (c.stator.ID_mm/2, r.OD_mm/2)
    for theta in (0, 1.0714285714, 7.3):
        ir = geometry(c, theta)
        assert not ir.validation_report().issues
        check_edges(ir, (inner, outer))
        assert sum(reg.area_mm2 for reg in ir.regions) == pytest.approx(math.pi*(outer**2-inner**2), rel=1e-9)
        for reg in ir.regions:
            if reg.kind == "Magnet":
                assert reg.area_mm2 == pytest.approx(expected, rel=1e-9)
                arcs = [e for e in reg.loops[0].segments if e.kind == "arc"]
                if shape == "bread_loaf":
                    assert len(arcs) == 1 and arcs[0].radius_mm == pytest.approx(radius, rel=1e-9)
                    assert math.hypot(arcs[0].center.x_mm, arcs[0].center.y_mm) > 0
                else:
                    assert not arcs


@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("layers,split", [(1, "radial"), (2, "radial"), (2, "side_by_side")])
@pytest.mark.parametrize("shoe", [0, 1.5])
@pytest.mark.parametrize("shape", ["rectangular", "bread_loaf"])
def test_shared_regions_tile_every_winding(layout, layers, split, shoe, shape):
    outer = layout == "outer"
    stator = GenericStatorSpec(rotor_layout=layout, slot_count=12, inner_radius_mm=30, outer_radius_mm=60,
                              slot_shape="tapered", tooth_shoe_height_mm=shoe, tooth_shoe_overhang_mm=0.5,
                              layers=layers, layer_split_mode=split)
    rotor = SpmRotorSpec(rotor_layout=layout, pole_count=10, inner_radius_mm=62 if outer else 10,
                         outer_radius_mm=72 if outer else 28, magnet_shape=shape, magnet_width_mm=10,
                         magnet_edge_thickness_mm=2.5 if shape == "bread_loaf" else None)
    ir = compose_radial_motor_ir(stator, rotor, rotor_angle_deg=9.31)
    assert not ir.validation_report().issues
    assert sum(r.area_mm2 for r in ir.regions) == pytest.approx(math.pi*(72 if outer else 60)**2, rel=1e-9)
    areas = [r.area_mm2 for r in ir.regions if r.kind == "SlotWinding"]
    assert len(areas) == 12*layers and max(areas) == pytest.approx(min(areas), rel=1e-9)


@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("split", ["radial", "side_by_side"])
def test_curved_wall_shares_arcs_with_teeth_and_splits_equally(layout, split):
    spec = GenericStatorSpec(rotor_layout=layout, slot_count=12, inner_radius_mm=30, outer_radius_mm=60,
                             layers=2, layer_split_mode=split)
    start, end = (30, 48) if layout == "inner" else (60, 42)
    start, end = (math.sqrt(r*r-9) for r in (start, end))
    wall = tuple((math.hypot(x, 3), math.atan2(3, x)) for x in (start, end))
    regions, _ = _build_wall_stator_regions(spec, wall, pole_count=10, arc_centres={1: ((start+end)/2, 103)})
    coils = [r for r in regions if r.kind == "SlotWinding"]
    assert all(any(seg.center and abs(seg.center.y_mm)+abs(seg.center.x_mm) > 1 for seg in r.loops[0].segments)
               for r in coils)
    assert coils[0].area_mm2 == pytest.approx(coils[1].area_mm2, rel=1e-9)
    assert sum(r.area_mm2 for r in regions) == pytest.approx(math.pi*(60**2-30**2), rel=1e-9)


def test_shallow_arc_converges_to_block():
    block = SpmRotorSpec(magnet_shape="rectangular", magnet_width_mm=12)
    loaf = replace(block, magnet_shape="bread_loaf", magnet_edge_thickness_mm=block.magnet_thickness_mm-1e-5)
    for spec in [block, loaf]:
        regions, *_ = build_generic_rotor_regions(spec)
        assert sum(r.area_mm2 for r in regions if r.kind == "Magnet") == pytest.approx(8*4*12, rel=1e-6)


@pytest.mark.weekly
@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("shape", ["bread_loaf", "rectangular"])
@pytest.mark.parametrize("symmetry", ["auto", "full"])
def test_turned_mesh(layout, shape, symmetry):
    config = config_for(layout, shape, 10)
    config.solve_params.symmetry = symmetry
    config.solve_params.mesh_density = "coarse"
    for angle in [0, 1.0714285714, 7.3]:
        mesh = run_gmsh_mesh_preview(config, rotor_angle_deg=angle)["solve_mesh_artifact"]
        assert ("sector" in mesh["mesh"]["info"]) == (symmetry == "auto")
        # The magnets in the mesh are the blocks or loaves of the drawing.
        corners = np.asarray(mesh["mesh"]["nodes"])[[t for t, k in zip(mesh["mesh"]["triangles"], mesh["mesh"]["regions"]) if k == "Magnet"]]
        one, other = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
        meshed = 0.5 * np.abs(one[:, 0] * other[:, 1] - one[:, 1] * other[:, 0]).sum()
        drawn = sum(r.area_mm2 for r in geometry(config, angle).regions if r.kind == "Magnet")
        repeats = mesh["mesh"]["info"]["sector"]["repeats"] if symmetry == "auto" else 1
        assert meshed * repeats == pytest.approx(drawn, rel=2e-3)
        assert all(m is not None for m, k in zip(mesh["element_magnetization"], mesh["mesh"]["regions"])
                   if k == "Magnet")


@pytest.mark.parametrize("layout", ["inner", "outer"])
def test_bread_loaf_resolves_each_airgap_tooth_corner(layout):
    c = config_for(layout, "bread_loaf", 10)
    radius = (c.stator.OD_mm if layout == "outer" else c.stator.ID_mm) / 2
    # Check actual edge lengths, since the same angular step gives
    # different resolution on different stator diameters.
    corners = {
        (p.x_mm, p.y_mm)
        for region in geometry(c, 0).regions if region.kind == "StatorTooth"
        for loop in region.loops for segment in loop.segments for p in (segment.start, segment.end)
        if math.isclose(math.hypot(p.x_mm, p.y_mm), radius, abs_tol=1e-6)
    }
    assert len(corners) == 2 * c.stator.slot_count
    mesh = run_gmsh_mesh_preview(c, rotor_angle_deg=0)["solve_mesh_artifact"]["mesh"]
    boundary = [xy for xy in mesh["nodes"] if math.isclose(math.hypot(*xy), radius, abs_tol=1e-6)]
    for corner in corners:
        lengths = sorted(math.dist(corner, node) for node in boundary)
        assert lengths[0] < 1e-6
        assert 0.015 < lengths[1] <= lengths[2] < 0.025


def test_block_slot_refinement_distinguishes_normal_and_fine():
    from backend import gmsh_solver
    from backend.topology_provenance import build_topology_provenance

    c = config_for("inner", "bread_loaf", 10)
    assert gmsh_solver._surface_block_mesh(c)
    assert gmsh_solver._base_lc_mm(c, "normal") > gmsh_solver._base_lc_mm(c, "fine")
    assert "slot_corner_mesh_version" in json.dumps(build_topology_provenance(c))
    outer = config_for("outer", "bread_loaf", 10)
    assert gmsh_solver._surface_block_mesh(outer)
    assert gmsh_solver._base_lc_mm(outer, "normal") > gmsh_solver._base_lc_mm(outer, "fine")
    assert "slot_corner_mesh_version" in json.dumps(build_topology_provenance(outer))
    assert not gmsh_solver._surface_block_mesh(config_for("outer", "rectangular", 10))
    c.rotor.magnet_shape = "arc"
    c.rotor.magnet_edge_thickness_mm = None
    assert not gmsh_solver._surface_block_mesh(c)
    assert gmsh_solver._base_lc_mm(c, "fine") == 0.9
    assert "slot_corner_mesh_version" not in json.dumps(build_topology_provenance(c))


def test_mesh_cache_distinguishes_the_profile_and_seat():
    from backend.magneto2d_adapter import build_magneto2d_mesh_signature

    config = config_for("inner", "bread_loaf", 10)
    signatures = {build_magneto2d_mesh_signature(config), build_magneto2d_mesh_signature(
        config_for("inner", "rectangular", 10))}
    config.rotor.magnet_edge_thickness_mm = 1.3
    signatures.add(build_magneto2d_mesh_signature(config))
    config.rotor.magnet_seat = "round"
    signatures.add(build_magneto2d_mesh_signature(config))
    assert len(signatures) == 4


def test_shape_solve_routes_agree_and_do_not_share_mesh(monkeypatch, tmp_path):
    import os

    if not os.environ.get("COILEM_MAGNETO2D_BINARY"):
        pytest.skip("Set COILEM_MAGNETO2D_BINARY to the built solver for the cross-route check")
    from fastapi.testclient import TestClient

    from backend.client import solve
    from backend.client._cli import main
    from backend.public_main import app

    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path / "data"))
    api = TestClient(app, base_url="http://127.0.0.1:2645")
    means = []
    for shape in ("bread_loaf", "rectangular"):
        data = config_for("inner", shape, 10).model_dump(mode="json")
        data["solve_params"].update(solve_quality="custom", rotor_sweep_range_deg=30, rotor_step_deg=15,
                                    mesh_density="coarse", magneto2d_workers=1, symmetry="auto")
        data["solve_options"] = dict(torque_sweep=True, back_emf=False, flux_density=False, losses_efficiency=False)
        path = tmp_path / f"{shape}.json"
        path.write_text(json.dumps(data))
        client = solve(Motor.load(path)).data
        output = tmp_path / f"{shape}-result.json"
        assert main(["solve", str(path), "--out", str(output)]) == 0
        response = api.post("/solve", json=data)
        assert response.status_code == 200, response.text[:500]
        means.append(client["summary"]["avg_torque_Nm"])
        for result in (client, json.loads(output.read_text())["result"], response.json()):
            assert result["summary"]["avg_torque_Nm"] == pytest.approx(means[-1])
            assert result["solve_metadata"]["geometry_shapes"]["magnet"] == {
                "id": shape, "status": "experimental", "version": SHAPES[shape].version, "drawing": "builders"}
            assert f"Experimental geometry: {SHAPES[shape].label.capitalize()}" in result["warnings"]
    assert means[0] != pytest.approx(means[1])


def test_the_shape_benchmark_runs_on_the_default_geometry_and_not_on_the_fallback(monkeypatch):
    """The tool used to ask for COILEM_SHARED_GEOMETRY=1; the shared geometry is on unless it is turned off."""
    from tools.shape_benchmark import settings_problem

    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    for value in (None, "1"):
        if value is None:
            monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
        else:
            monkeypatch.setenv("COILEM_SHARED_GEOMETRY", value)
        assert settings_problem() is None
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "0")
    assert "COILEM_SHARED_GEOMETRY" in settings_problem()
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY")
    monkeypatch.delenv("COILEM_EXPERIMENTAL_SHAPES")
    assert "COILEM_EXPERIMENTAL_SHAPES" in settings_problem()


def test_reference_lanes_say_that_the_reference_tools_are_kept_apart():
    """The reference automation is not in this tree; its lanes stop with one clear message, the native ones run."""
    from tools import shape_benchmark, shape_score

    if (ROOT / "tools/femm_reference5").is_dir():
        pytest.skip("the shape reference tools are checked out")
    for name in ("femm_reference5.engine", "femm_reference5.shape_band", "shape_reference"):
        with pytest.raises(SystemExit, match="shape reference tools"):
            shape_benchmark.femm5(name)
    with pytest.raises(SystemExit, match="shape reference tools"):
        shape_score.score(ROOT / "missing-matrix")
    # A missing module of another package is not relabelled.
    with pytest.raises(ModuleNotFoundError):
        shape_benchmark.femm5("no_such_package.module")


def test_shape_score_rejects_missing_samples_and_identical_meshes(tmp_path):
    from tools.shape_score import checked_points, convergence

    c = config_for("inner", "bread_loaf", 10)
    folder = tmp_path / "standard" / "inner-bread_loaf-10A"
    folder.mkdir(parents=True)
    (folder / "config.json").write_text(c.model_dump_json())
    with pytest.raises(ValueError, match="point count"):
        checked_points(tmp_path, "standard", folder.name, c)
    counts = {"standard": [100], "fine": [100]}
    assert convergence([1, 2], [1, 2], counts)["status"] == "INCOMPLETE"
    counts["fine"] = [140]
    assert convergence([1, 2], [1, 2], counts)["status"] == "PASS"
    assert convergence([1, 2], [1, 2.2], counts)["status"] == "FAIL"


def test_shape_replay_grades_cogging_within_one_percent_or_the_reference_uncertainty(tmp_path):
    from backend.benchmark_suite import cogging_metrics
    from backend.cogging import cogging_period
    from tools import shape_replay
    from tools.shape_benchmark import digest

    c = shape_replay.case("I1", 0)
    period = cogging_period(c.stator.slot_count, c.rotor.pole_count)[0]

    def wave(peak_to_peak_Nm, drift_Nm=0.0, offset_Nm=0.0):
        return {"electrical_deg": [i * period / 24 for i in range(25)],
                "rotor_cw_Nm": [peak_to_peak_Nm / 2 * math.sin(math.tau * i / 24) + drift_Nm * i / 24 + offset_Nm
                                for i in range(25)]}

    def status(scale, gap_scale=1.0, **reference):
        target = wave(0.1, **reference)
        gap = [gap_scale * value for value in wave(0.1)["rotor_cw_Nm"]]
        return shape_replay.grade(c, wave(0.1 * scale), target, 0.4, gap)["status"]

    # A reference that agrees with itself holds the candidate to 1%, then 2%.
    assert [status(scale) for scale in (1.009, 1.015, 1.025)] == ["PASS", "YELLOW", "FAIL"]
    # FEMM's rotor and gap integrals 3% apart: the tolerance widens to that, no further.
    assert [status(scale, gap_scale=1.03) for scale in (1.025, 1.05, 1.07)] == ["PASS", "YELLOW", "FAIL"]
    # A reference that does not close, or sits on an offset, cannot test the design.
    assert status(1.5, drift_Nm=0.02) == status(1.5, offset_Nm=0.02) == "UNRESOLVED"
    # Identical periods that disagree count as well.
    assert shape_replay.grade(c, wave(0.1), wave(0.1), 0.4, None, [wave(0.12)])["status"] == "UNRESOLVED"
    assert shape_replay.grade(c, wave(0.103), wave(0.1), 0.4, None, [wave(0.104)])["status"] == "PASS"
    # Phase E stays as registered and is reported beside the result.
    assert cogging_metrics.COGGING_RELATIVE_PCT == (10.0, 20.0)
    graded = shape_replay.grade(c, wave(0.1025), wave(0.1), 0.4)
    assert graded["status"] == "FAIL" and graded["acceptance"]["status"] == "PASS"
    assert graded["acceptance"]["floor_Nm"] == pytest.approx(0.002)

    def run(candidate_scale, gap_scale):
        for mode, scale in (("remesh", candidate_scale), ("femm5", 1.0)):
            root = tmp_path / f"{mode}-normal-24x1"
            (root / "I1" / "seed").mkdir(parents=True, exist_ok=True)
            (root / "summary.json").write_text(json.dumps({"I1": [wave(0.1 * scale)]}))
            (root / "inputs.json").write_text(json.dumps(
                {"commit": mode, "fixtures": {"I1": digest(shape_replay.FIXTURES / "I1.coilem")}}))
        folder = tmp_path / "femm5-normal-24x1" / "I1"
        (folder / "seed" / "point.json").write_text(json.dumps({"rotor_cw_Nm": -0.4}))
        for i, value in enumerate(wave(0.1 * gap_scale)["rotor_cw_Nm"]):
            (folder / f"point-{i:02}.json").write_text(json.dumps({"gap_torque_Nm": value}))
        args = argparse.Namespace(output=tmp_path, cases=["I1"], fine=False, steps=24, periods=1)
        passed = shape_replay.compare(args)
        return passed, json.loads((tmp_path / "compare-remesh-normal-24x1.json").read_text())["cases"]["I1"]

    passed, graded = run(1.025, 1.03)
    assert passed and graded["status"] == "PASS"
    assert graded["periods"][0]["reference_own"]["rotor_gap_spread_Nm"] == pytest.approx(0.003)
    # Yellow is outside the stated tolerance and does not pass the run.
    passed, graded = run(1.015, 1.0)
    assert not passed and graded["status"] == "YELLOW"
    # An untestable design is reported and tracked, not failed.
    passed, graded = run(1.08, 1.2)
    assert passed and graded["status"] == "UNRESOLVED" and not graded["periods"][0]["resolved"]
    # Unless it also misses the registered Phase E band.
    passed, graded = run(1.5, 1.2)
    assert not passed and graded["status"] == "UNRESOLVED" and not graded["accepted"]
