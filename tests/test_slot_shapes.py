"""Slot contracts, independent dimensions and conformance on the product path."""
import math
import re
from collections import Counter
from dataclasses import replace

import pytest

from backend.client import Motor
from backend.geometry import validate_geometry
from backend.geometry_ir_builders import (
    GenericStatorSpec,
    build_generic_stator_regions,
    parallel_slot_wall,
    rounded_slot_wall,
)
from backend.geometry_ir_from_config import PRODUCT_SLOT_BUILDER_NAMES
from backend.geometry_ir_motor import build_geometry_ir
from backend.models import MotorConfig
from backend.preview import generate_preview
from backend.public_policy import parse_public_motor_config
from tools.shape_benchmark import config_for


@pytest.fixture(autouse=True)
def experimental(monkeypatch):
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)


def design(layout, shape, **dimensions):
    data = config_for(layout, "bread_loaf", 10).model_dump(mode="json")
    if shape == "constant_width_tooth":
        del data["stator"]["slot_opening_mm"]
        data["stator"]["tooth_width_mm"] = 4.5
    if shape == "parallel_slot" or (shape == "round_bottom" and "slot_width_mm" in dimensions):
        del data["stator"]["tooth_width_mm"], data["stator"]["slot_opening_mm"]
        data["stator"]["slot_width_mm"] = 3
    data["stator"].update(slot_shape=shape, **dimensions)
    return data


@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("shape", ["constant_width_tooth", "parallel_slot", "round_bottom"])
def test_slot_files_and_preview(monkeypatch, tmp_path, layout, shape):
    data = design(layout, shape)
    # Exercise the stator opt-in independently of the magnet gate.
    for key in ("magnet_shape", "magnet_seat", "magnet_edge_thickness_mm"):
        data["rotor"].pop(key, None)
    c = parse_public_motor_config(data)
    assert MotorConfig.model_validate_json(c.model_dump_json()) == c
    assert Motor.load(Motor.from_request(data).save(tmp_path / "motor.json")).to_request() == data
    preview = generate_preview(c)
    assert not preview.validation_errors
    assert preview.metadata["slot_shape"] == shape
    # Named in the app's words, not by the shape's id (#370).
    words = {"constant_width_tooth": "Parallel teeth", "parallel_slot": "Parallel slots", "round_bottom": "Round-bottom slots"}[shape]
    assert preview.metadata["qualification"]["reason"] == f"Experimental geometry: {words}."
    if shape == "parallel_slot":
        assert preview.metadata["slot_width_at_yoke_mm"] == 3
        st = c.stator
        back = st.OD_mm / 2 - st.yoke_thickness_mm if layout == "inner" else st.ID_mm / 2 + st.yoke_thickness_mm
        assert st.tooth_width_mm == pytest.approx(back * (math.tau / st.slot_count - 2 * math.asin(1.5 / back)))
        data["stator"].update(tooth_width_mm=77, slot_opening_mm=40)
        assert parse_public_motor_config(data) == c
    elif shape == "constant_width_tooth":
        assert preview.metadata["narrowest_tooth_width_mm"] == 4.5
        assert preview.metadata["tooth_width_at_yoke_mm"] == 4.5
        data["stator"]["slot_opening_mm"] = 35
        assert parse_public_motor_config(data) == c
    else:
        assert preview.metadata["slot_bottom_radius_mm"] == preview.metadata["slot_bottom_radius_limit_mm"]
    monkeypatch.delenv("COILEM_EXPERIMENTAL_SHAPES")
    for invoke in [Motor.from_request, parse_public_motor_config]:
        with pytest.raises(ValueError, match=shape + " is experimental"):
            invoke(data)
    with pytest.raises(ValueError, match=shape):
        build_geometry_ir(c)


@pytest.mark.parametrize("shape", ["parallel_slot", "round_bottom"])
@pytest.mark.parametrize("shoes", [False, True])
def test_slot_advice_uses_editable_dimensions(shape, shoes):
    data = design("inner", shape, slot_width_mm=2.5, tooth_shoe_enabled=shoes,
                  tooth_shoe_height_mm=0.5, tooth_shoe_overhang_mm=0.5)
    preview = generate_preview(parse_public_motor_config(data))
    assert not preview.validation_errors
    warnings = " ".join(preview.metadata["geometry_warnings"]).lower()
    assert "reduce slot width" in warnings
    assert "reduce yoke tooth width" not in warnings
    assert "narrow the bore slot opening" not in warnings


@pytest.mark.parametrize("shape,updates,message", [
    ("constant_width_tooth", {"tooth_width_mm": 10}, "Tooth width must be between"),
    ("constant_width_tooth", {"slot_width_mm": 4}, "Only parallel_slot"),
    ("parallel_slot", {"slot_width_mm": 25}, "Slot width must be between"),
    ("parallel_slot", {"slot_bottom_radius_mm": 1}, "Only round_bottom"),
    ("parallel_slot", {"slot_width_mm": None}, "require slot_width_mm"),
    ("round_bottom", {"slot_width_mm": 3, "slot_bottom_radius_mm": 1.6}, "half the slot width"),
    ("round_bottom", {"slot_width_mm": 5, "tooth_shoe_enabled": True, "tooth_shoe_overhang_mm": 0.5}, "Increase slot depth"),
    ("round_bottom", {"slot_bottom_radius_mm": 20}, "at most"),
    ("round_bottom", {"tooth_shoe_enabled": True, "tooth_shoe_overhang_mm": 0.2, "tooth_shoe_height_mm": 4}, "shoe height"),
])
def test_reject_unbuildable_or_irrelevant_dimensions(shape, updates, message):
    with pytest.raises(ValueError, match=message):
        MotorConfig.model_validate(design("inner", shape, **updates))


@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("shape", ["parallel_tooth", "constant_width_tooth", "parallel_slot", "round_bottom"])
def test_shoes_that_nearly_close_the_slot_are_refused(layout, shape):
    """0.0003 mm of opening passed, and only the drawing refused it, without saying what to change."""
    def errors(overhang):
        return validate_geometry(MotorConfig.model_validate(design(layout, shape, **{
            **({"slot_width_mm": 3} if shape == "round_bottom" else {}),
            "tooth_shoe_enabled": True, "tooth_shoe_height_mm": 0.5, "tooth_shoe_overhang_mm": overhang})))

    assert errors(0.4) == []
    # Find where the shoes meet from the message itself, then come within 0.0003 mm of it.
    first = next(e for o in range(41, 2000) for e in errors(o / 100))
    left = float(re.search(r"leaves ([\d.]+)mm of slot opening", first.message).group(1))
    assert left < 0.1
    overhang = float(re.search(r"The ([\d.]+)mm shoe overhang", first.message).group(1))
    closed = errors(overhang + (left - 0.001) / 2)
    widest = float(re.search(r"at most ([\d.]+)mm", closed[0].suggestion).group(1))
    assert [e.field for e in closed] == ["stator.tooth_shoe_overhang_mm"]
    assert "winding" not in closed[0].message + closed[0].suggestion  # the app would head it "Winding needs attention"
    assert overhang - 0.011 < widest < overhang and errors(widest) == []


def spec_for(layout, shape, radius=None):
    return GenericStatorSpec(rotor_layout=layout, slot_count=12, inner_radius_mm=30, outer_radius_mm=60,
                             yoke_thickness_mm=8, slot_shape=PRODUCT_SLOT_BUILDER_NAMES.get(shape, shape),
                             slot_width_mm=6 if shape == "parallel_slot" else None,
                             slot_bottom_radius_mm=radius, tooth_shoe_overhang_mm=0.5)


@pytest.mark.parametrize("layout", ["inner", "outer"])
def test_zero_radius_limit_and_analytic_slot_area(layout):
    spec = replace(spec_for(layout, "round_bottom", 1e-5), layers=1, tooth_shoe_height_mm=0)
    rounded, _ = build_generic_stator_regions(spec, pole_count=4)
    original, _ = build_generic_stator_regions(replace(spec, slot_shape="tapered", slot_bottom_radius_mm=None), pole_count=4)
    assert rounded[0].area_mm2 == pytest.approx(original[0].area_mm2, rel=1e-9)

    straight = replace(spec, slot_shape="parallel_slot", slot_width_mm=6, slot_bottom_radius_mm=None)
    slots, _ = build_generic_stator_regions(straight, pole_count=4)

    def strip(radius):
        # Integral of sqrt(R² - y²) between the two parallel walls at +/-3.
        return 3 * math.sqrt(radius**2 - 9) + radius**2 * math.asin(3 / radius)

    area = strip(52) - strip(30) if layout == "inner" else strip(60) - strip(38)
    assert slots[0].area_mm2 == pytest.approx(area, rel=1e-9)


@pytest.mark.parametrize("layout", ["inner", "outer"])
def test_chord_and_arc_tangencies(layout):
    pitch = math.tau / 12
    wall = parallel_slot_wall(spec_for(layout, "parallel_slot"), pitch)
    assert all(2 * r * math.sin(a) == pytest.approx(6) for r, a in wall[-2:])
    for radius in (None, 0.75):
        points, (cx, cy), limit = rounded_slot_wall(spec_for(layout, "round_bottom", radius), pitch)
        (x, y), (tx, ty), (ex, ey) = [(r * math.cos(a), r * math.sin(a)) for r, a in points[-3:]]
        assert math.hypot(tx - cx, ty - cy) == pytest.approx(radius or limit)
        assert abs(ex - cx) == pytest.approx(radius or limit)
        assert ey == pytest.approx(cy)
        assert (ey == 0) == (radius is None)
        assert (tx - cx) * (tx - x) + (ty - cy) * (ty - y) == pytest.approx(0, abs=1e-10)


@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("height", [0, 1.5])
def test_parallel_teeth_measured_on_the_drawn_flanks(layout, height):
    spec = replace(spec_for(layout, "constant_width_tooth"), layers=1, tooth_shoe_height_mm=height, tooth_width_mm=4.5)
    regions, _ = build_generic_stator_regions(spec, pole_count=4)
    teeth = [r for r in regions if r.kind == "StatorTooth"]
    for i, tooth in enumerate(teeth):
        axis = (i + 0.5) * math.tau / spec.slot_count
        # Project each long side's endpoints onto the tooth normal. Both
        # endpoints must be at the same signed offset, even with a shoe.
        offsets = []
        for e in tooth.loops[0].segments:
            if e.kind != "line" or math.hypot(e.end.x_mm - e.start.x_mm, e.end.y_mm - e.start.y_mm) < 5:
                continue
            a, b = [p.y_mm * math.cos(axis) - p.x_mm * math.sin(axis) for p in (e.start, e.end)]
            assert a == pytest.approx(b, abs=1e-10)
            offsets.append(a)
        assert sorted(offsets) == pytest.approx([-2.25, 2.25], abs=1e-10)


@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("shape,radius", [
    ("constant_width_tooth", None), ("parallel_slot", None), ("round_bottom", None), ("round_bottom", 1),
    ("u_slot", None), ("u_slot", 1),
])
@pytest.mark.parametrize("layers,split", [(1, "radial"), (2, "radial"), (2, "side_by_side")])
@pytest.mark.parametrize("height", [0, 1.5])
def test_slots_tile_the_ring_and_share_every_internal_edge(layout, shape, radius, layers, split, height):
    spec = replace(spec_for(layout, shape, radius), layers=layers, layer_split_mode=split, tooth_shoe_height_mm=height)
    if shape == "u_slot":
        spec = replace(spec, slot_shape="rounded_slot", slot_width_mm=6)
    regions, _ = build_generic_stator_regions(spec, pole_count=4)
    assert sum(r.area_mm2 for r in regions) == pytest.approx(math.pi * (60**2 - 30**2), abs=1e-8)
    areas = [r.area_mm2 for r in regions if r.kind == "SlotWinding"]
    assert len(areas) == 12 * layers
    assert max(areas) == pytest.approx(min(areas), abs=1e-9)

    def xy(p):
        return round(p.x_mm, 7), round(p.y_mm, 7)

    edges = Counter()
    for region in regions:
        for loop in region.loops:
            for e in loop.segments:
                if e.kind == "arc" and xy(e.center) == (0, 0) and e.radius_mm in (30, 60):
                    continue
                edges[e.kind, xy(e.center) if e.center else None, tuple(sorted((xy(e.start), xy(e.end))))] += 1
    assert set(edges.values()) == {2}


@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("radius", [None, 0.7])
def test_u_slot_dimensions_and_area(layout, radius):
    half = 1.25
    spec = replace(spec_for(layout, "round_bottom", radius), slot_width_mm=2*half, layers=1, tooth_shoe_height_mm=0)
    points, (cx, cy), limit = rounded_slot_wall(spec, math.tau / spec.slot_count)
    start, tangent, bottom = [(r * math.cos(a), r * math.sin(a)) for r, a in points]
    r = radius or half
    assert limit == half
    assert start[1] == pytest.approx(half)
    assert tangent == pytest.approx((cx, half))
    assert bottom == pytest.approx((cx + (1 if layout == "inner" else -1) * r, half - r))
    assert cy == half - r
    if layout == "inner":
        assert math.hypot(cx, cy) + r == pytest.approx(52)
    else:
        assert bottom[0] == pytest.approx(38)
    bore = spec.bore_radius_mm
    strip = half * math.sqrt(bore**2 - half**2) + bore**2 * math.asin(half / bore)
    area = abs(2 * half * bottom[0] - strip) - (2 - math.pi / 2) * r**2
    slots, _ = build_generic_stator_regions(spec, pole_count=4)
    assert slots[0].area_mm2 == pytest.approx(area, rel=1e-9)
    data = design(layout, "round_bottom", slot_width_mm=2*half, slot_bottom_radius_mm=radius)
    config = parse_public_motor_config(data)
    assert MotorConfig.model_validate_json(config.model_dump_json()) == config
    preview = generate_preview(config)
    assert not preview.validation_errors
    assert preview.metadata["slot_bottom_radius_mm"] == r
    assert preview.metadata["slot_straight_length_mm"] > 0
    assert preview.metadata["slot_width_mm"] == 2*half


@pytest.mark.weekly
@pytest.mark.parametrize("layout", ["inner", "outer"])
@pytest.mark.parametrize("shape", ["constant_width_tooth", "parallel_slot", "round_bottom", "u_slot", "u_fillet"])
@pytest.mark.parametrize("symmetry", ["auto", "full"])
def test_turned_slot_mesh(layout, shape, symmetry):
    gmsh = pytest.importorskip("backend.gmsh_solver")
    if not gmsh.GMSH_AVAILABLE:
        pytest.skip("Gmsh unavailable")
    data = (design(layout, "round_bottom", slot_width_mm=2.5, slot_bottom_radius_mm=0.7 if shape == "u_fillet" else None)
            if shape.startswith("u_") else design(layout, shape))
    c = MotorConfig.model_validate(data)
    c.solve_params.symmetry = symmetry
    c.solve_params.mesh_density = "coarse"
    for angle in [0, 7.3]:
        artifact = gmsh.run_gmsh_mesh_preview(c, rotor_angle_deg=angle)["solve_mesh_artifact"]
        assert ("sector" in artifact["mesh"]["info"]) == (symmetry == "auto")
        assert "SlotWinding" in artifact["mesh"]["regions"]
