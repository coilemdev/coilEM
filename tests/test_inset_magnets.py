"""Inset magnets: rotor steel, not air, between neighbouring arc magnets of an inner rotor."""
from __future__ import annotations

import json
import math
import os
from collections import Counter
from pathlib import Path

import pytest

from backend.client import Motor
from backend.geometry_ir_builders import SpmRotorSpec, build_generic_rotor_regions
from backend.geometry_ir_from_config import draws_with_shared_builders
from backend.geometry_ir_motor import build_geometry_ir
from backend.geometry_shapes import SHAPES, experimental_warning, shape_metadata
from backend.magneto2d_adapter import build_magneto2d_mesh_signature, get_magneto2d_support_error
from backend.models import MotorConfig
from backend.preview import generate_preview
from backend.public_policy import parse_public_motor_config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def opt_in(monkeypatch):
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
    monkeypatch.delenv("COILEM_GEOMETRY_GRID", raising=False)


def design(**rotor) -> dict:
    """A 4-pole 12-slot surface-magnet motor: 3 mm magnets over 75 % of the pole on a 25 mm core."""
    data = json.loads((ROOT / "tests/fixtures/spm_4p12s_simple.json").read_text())
    data["rotor"].update(rotor)
    return data


def regions(config) -> dict[str, list]:
    found: dict[str, list] = {}
    for region in build_geometry_ir(config).regions:
        found.setdefault(region.kind, []).append(region)
    return found


def test_surface_is_the_default_and_stays_out_of_files():
    plain = MotorConfig.model_validate(design())
    explicit = MotorConfig.model_validate(design(magnet_mounting="surface"))
    assert plain.rotor.magnet_mounting == "surface"
    assert "magnet_mounting" not in plain.rotor.model_dump()
    assert explicit.model_dump_json() == plain.model_dump_json()
    assert shape_metadata(plain)["magnet"]["id"] == "arc"
    assert experimental_warning(plain) == []


def test_steel_takes_the_place_of_the_air_between_magnets():
    surface = regions(MotorConfig.model_validate(design()))
    inset = regions(MotorConfig.model_validate(design(magnet_mounting="inset")))

    assert len(surface["MagnetPocketAir"]) == 4
    assert "MagnetPocketAir" not in inset
    assert Counter({kind: len(found) for kind, found in inset.items()}) == Counter(
        {kind: len(found) for kind, found in surface.items() if kind != "MagnetPocketAir"})

    # The rotor core gains exactly the area the air had, and reaches the magnets' outer radius.
    (core,), (plain_core,) = inset["RotorCore"], surface["RotorCore"]
    air = sum(region.area_mm2 for region in surface["MagnetPocketAir"])
    assert core.area_mm2 == pytest.approx(plain_core.area_mm2 + air, rel=1e-9)
    reach = max(math.hypot(seg.start.x_mm, seg.start.y_mm) for seg in core.loops[0].segments)
    assert reach == pytest.approx(25.0 / 2 + 3.0, abs=1e-6)
    outline = core.loops[0].segments
    assert all(a.end == b.start for a, b in zip(outline, outline[1:] + outline[:1]))

    # Magnets, stator, coils and air gap are drawn as before.
    for kind in ("Magnet", "StatorTooth", "SlotWinding", "Airgap"):
        for a, b in zip(inset[kind], surface[kind]):
            assert a.loops == b.loops and a.area_mm2 == b.area_mm2
    assert build_geometry_ir(MotorConfig.model_validate(design(magnet_mounting="inset"))).validation_report().issues == ()


def test_builder_refuses_what_it_cannot_inset():
    spec = dict(pole_count=4, outer_radius_mm=15.5, inner_radius_mm=4.0, magnet_thickness_mm=3.0, magnet_mounting="inset")
    kinds = Counter(r.kind for r in build_generic_rotor_regions(SpmRotorSpec(pole_arc_ratio=0.75, **spec))[0])
    assert kinds == {"Magnet": 4, "RotorCore": 1, "Shaft": 1}
    with pytest.raises(ValueError, match="steel between them"):
        build_generic_rotor_regions(SpmRotorSpec(pole_arc_ratio=1.0, **spec))
    with pytest.raises(ValueError, match="inner rotor"):
        build_generic_rotor_regions(SpmRotorSpec(pole_arc_ratio=0.75, **{**spec, "rotor_layout": "outer",
                                                                        "outer_radius_mm": 20.0, "inner_radius_mm": 12.0}))
    with pytest.raises(ValueError, match="arc magnets"):
        build_generic_rotor_regions(SpmRotorSpec(pole_arc_ratio=0.75, magnet_shape="rectangular", magnet_width_mm=10.0, **spec))


@pytest.mark.parametrize("change,message", [
    ({"rotor": {"magnet_shape": "rectangular"}}, "Inset magnets are arc magnets"),
    ({"topology": "IPM"}, "inner-rotor SPM"),
    # 4.9 mm of steel between magnets shrinks to 0.34 mm at a 21.6 mm magnet width.
    ({"rotor": {"magnet_width_mm": 21.6}}, "at least 0.5 mm of rotor steel"),
])
def test_invalid_inset_designs(change, message):
    data = design(magnet_mounting="inset")
    for key, value in change.items():
        if isinstance(value, dict):
            data[key].update(value)
        else:
            data[key] = value
    with pytest.raises(ValueError, match=message):
        MotorConfig.model_validate(data)


def test_outer_rotor_is_refused():
    data = json.loads((ROOT / "frontend/src/public/examples/joint_outrunner_36s40p.coilem").read_text())
    config = {key: data[key] for key in ("topology", "rotor_layout", "stator", "rotor", "winding", "materials")}
    MotorConfig.model_validate(config)
    config["rotor"]["magnet_mounting"] = "inset"
    with pytest.raises(ValueError, match="inner-rotor SPM"):
        MotorConfig.model_validate(config)


def test_opt_in_round_trip_and_preview(monkeypatch, tmp_path):
    data = design(magnet_mounting="inset")
    config = MotorConfig.model_validate(data)
    assert config.rotor.model_dump()["magnet_mounting"] == "inset"
    assert parse_public_motor_config(config.model_dump(mode="json")) == config
    motor = Motor.from_request(config.model_dump(mode="json"))
    assert Motor.load(motor.save(tmp_path / "motor.json")).to_request()["rotor"]["magnet_mounting"] == "inset"

    assert shape_metadata(config)["magnet"] == {
        "id": "inset_arc", "status": "experimental", "version": SHAPES["inset_arc"].version, "drawing": "builders"}
    preview = generate_preview(config)
    assert preview.metadata["magnet_mounting"] == "inset"
    assert preview.metadata["qualification"]["status"] == "experimental"
    assert not preview.validation_errors
    assert not any("inter_pole" in region.region_type for region in preview.regions)
    assert "magnet_mounting" not in generate_preview(MotorConfig.model_validate(design())).metadata

    for value in ("0", ""):
        monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", value)
        for entry in (parse_public_motor_config, Motor.from_request, MotorConfig.model_validate):
            with pytest.raises(ValueError, match="inset_arc is experimental"):
                entry(data)
        with pytest.raises(ValueError, match="inset_arc"):
            build_geometry_ir(config)


def test_a_report_lists_the_option_only_for_an_inset_rotor():
    from backend.public_report import _design_setting_groups

    def rotor_settings(**rotor):
        return dict(dict(_design_setting_groups(MotorConfig.model_validate(design(**rotor)).model_dump(mode="json")))["Rotor"])

    assert not [label for label in rotor_settings() if "mounting" in label.lower()]
    inset = rotor_settings(magnet_mounting="inset")
    assert inset["Magnet mounting"] == "Inset (rotor steel between magnets)"
    assert inset["Magnet mounting status"] == "experimental"


def test_the_fallback_drawing_never_draws_an_inset_rotor(monkeypatch):
    config = MotorConfig.model_validate(design(magnet_mounting="inset"))
    default = build_geometry_ir(config)
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "0")
    assert draws_with_shared_builders(config)
    assert not draws_with_shared_builders(MotorConfig.model_validate(design()))
    fallback = build_geometry_ir(config)
    assert not [region for region in fallback.regions if region.kind == "MagnetPocketAir"]
    assert [r.area_mm2 for r in fallback.regions] == pytest.approx([r.area_mm2 for r in default.regions], rel=1e-9)


def test_only_a_rotor_meshed_at_each_position_is_solved():
    data = design(magnet_mounting="inset")
    assert get_magneto2d_support_error(MotorConfig.model_validate(data)) is None
    data["solve_params"]["rotor_rotation_model"] = "fixed_mesh"
    assert "Inset magnets require" in get_magneto2d_support_error(MotorConfig.model_validate(data))
    data = design()
    data["solve_params"]["rotor_rotation_model"] = "fixed_mesh"
    assert get_magneto2d_support_error(MotorConfig.model_validate(data)) is None


def test_an_inset_rotor_never_shares_a_mesh_with_a_surface_rotor():
    surface = MotorConfig.model_validate(design())
    inset = MotorConfig.model_validate(design(magnet_mounting="inset"))
    assert build_magneto2d_mesh_signature(inset) != build_magneto2d_mesh_signature(surface)
    assert build_magneto2d_mesh_signature(MotorConfig.model_validate(design(magnet_mounting="surface"))) == \
        build_magneto2d_mesh_signature(surface)


def test_inset_rotor_has_more_q_than_d_inductance(monkeypatch, tmp_path):
    if not os.environ.get("COILEM_MAGNETO2D_BINARY"):
        pytest.skip("Set COILEM_MAGNETO2D_BINARY to the built solver for the inductance check")
    from backend.client import OperatingPoint, solve

    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path / "data"))
    point = OperatingPoint(current_A=10.0, current_angle_deg=45.0, speed_rpm=3000, current_convention="peak")
    ratio = {}
    for mounting in ("surface", "inset"):
        data = design(magnet_mounting=mounting)
        data.pop("solve_params")
        result = solve(data, point, analyses=["torque", "back_emf"], quality="quick", mesh="coarse",
                       solve_params={"magneto2d_workers": 1})
        ratio[mounting] = result.dq.L_q_H / result.dq.L_d_H
        assert result.metadata["geometry_shapes"]["magnet"]["id"] == ("inset_arc" if mounting == "inset" else "arc")
    # Steel between the magnets carries q-axis flux past the magnets; d-axis flux still crosses them.
    # This design gives 1.08 with surface magnets and 1.79 with inset ones.
    assert ratio["surface"] < 1.25
    assert ratio["inset"] > 1.5
