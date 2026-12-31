"""Radial magnetization: along the rotor radius at every point of an arc magnet, not one direction per magnet."""
from __future__ import annotations

import json
import math
import os
from collections import defaultdict
from pathlib import Path

import pytest

from backend.client import Motor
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


def outrunner(**rotor) -> dict:
    """A 40-pole 36-slot outer-rotor motor with arc magnets."""
    data = json.loads((ROOT / "frontend/src/public/examples/joint_outrunner_36s40p.coilem").read_text())
    config = {key: data[key] for key in ("topology", "rotor_layout", "stator", "rotor", "winding", "materials")}
    config["rotor"].update(rotor)
    config["solve_params"] = design()["solve_params"]
    return config


def magnets(config):
    return [region for region in build_geometry_ir(config).regions if region.kind == "Magnet"]


def test_parallel_is_the_default_and_stays_out_of_files():
    plain = MotorConfig.model_validate(design())
    explicit = MotorConfig.model_validate(design(magnetization="parallel"))
    assert plain.rotor.magnetization == "parallel"
    assert "magnetization" not in plain.rotor.model_dump()
    assert explicit.model_dump_json() == plain.model_dump_json()
    assert "magnetization" not in shape_metadata(plain)["magnet"]
    assert experimental_warning(plain) == []
    assert all(magnet.resolved_magnet_spec.kind == "uniform" for magnet in magnets(plain))


@pytest.mark.parametrize("make", [design, outrunner])
def test_the_drawing_is_unchanged_and_each_magnet_carries_a_radial_field(make):
    parallel = build_geometry_ir(MotorConfig.model_validate(make()))
    radial = build_geometry_ir(MotorConfig.model_validate(make(magnetization="radial")))
    assert [(r.region_id, r.kind, r.loops) for r in radial.regions] == [(r.region_id, r.kind, r.loops) for r in parallel.regions]
    assert radial.validation_report().issues == ()

    pairs = [(a.resolved_magnet_spec, b.resolved_magnet_spec, a) for a, b in zip(radial.regions, parallel.regions) if a.kind == "Magnet"]
    assert len(pairs) == MotorConfig.model_validate(make()).rotor.pole_count
    for field, one_direction, region in pairs:
        assert field.kind == "radial" and one_direction.kind == "uniform"
        assert (field.br_t, field.mu_r, field.polarity) == (one_direction.br_t, one_direction.mu_r, one_direction.polarity)
        # At the middle of the magnet a radial field and a one-direction field agree.
        xs = [seg.start.x_mm for seg in region.loops[0].segments]
        ys = [seg.start.y_mm for seg in region.loops[0].segments]
        centre = (sum(xs) / len(xs), sum(ys) / len(ys))
        mx, my = field.evaluate_M_xy(*centre)
        ux, uy = one_direction.evaluate_M_xy(*centre)
        assert math.hypot(mx - ux, my - uy) < 1e-6 * math.hypot(ux, uy)
    assert sorted(field.radial_sign for field, _, _ in pairs) == [-1] * (len(pairs) // 2) + [1] * (len(pairs) // 2)


@pytest.mark.weekly
@pytest.mark.parametrize("make,angle,solve", [
    (design, 0.0, {}),
    (design, 7.3, {}),
    (design, 137.0, {}),
    (design, 7.3, {"symmetry": "auto"}),
    (design, 7.3, {"mesher": "triangle"}),
    (design, 7.3, {"mesher": "magnetomesh"}),
    (design, 137.0, {"mesher": "magnetomesh", "symmetry": "auto"}),
    (outrunner, 3.7, {}),
    (outrunner, 2.2, {"symmetry": "auto"}),
    (outrunner, 3.7, {"mesher": "magnetomesh"}),
    (outrunner, 2.2, {"mesher": "magnetomesh", "symmetry": "auto"}),
])
def test_every_magnet_element_points_along_the_radius(make, angle, solve):
    gmsh = pytest.importorskip("backend.gmsh_solver")
    if not gmsh.GMSH_AVAILABLE and solve.get("mesher") != "magnetomesh":
        pytest.skip("Gmsh unavailable")
    if solve.get("mesher") == "triangle":
        pytest.importorskip("triangle")

    def outward_by_magnet(**rotor) -> tuple[dict[str, list[float]], dict]:
        data = make(**rotor)
        data["solve_params"].update(mesh_density="coarse", rotor_rotation_model="remesh_per_step", **solve)
        artifact = gmsh.run_gmsh_mesh_preview(MotorConfig.model_validate(data), rotor_angle_deg=angle)["solve_mesh_artifact"]
        mesh = artifact["mesh"]
        found = defaultdict(list)
        for index, (triangle, kind) in enumerate(zip(mesh["triangles"], mesh["regions"])):
            if kind != "Magnet":
                assert artifact["element_magnetization"][index] is None
                continue
            x = sum(mesh["nodes"][node][0] for node in triangle) / 3
            y = sum(mesh["nodes"][node][1] for node in triangle) / 3
            direction = math.radians(artifact["element_magnetization"][index])
            # +1: straight out along the radius. -1: straight in.
            found[artifact["element_region_ids"][index]].append((math.cos(direction) * x + math.sin(direction) * y) / math.hypot(x, y))
        return found, artifact

    radial, artifact = outward_by_magnet(magnetization="radial")
    parallel, plain = outward_by_magnet()
    assert ("sector" in artifact["mesh"]["info"]) == (solve.get("symmetry") == "auto")
    assert radial.keys() == parallel.keys() and radial
    for magnet, outward in radial.items():
        sign = 1.0 if outward[0] > 0 else -1.0
        assert min(sign * value for value in outward) == pytest.approx(1.0, abs=1e-9)
        # The same pole as with one direction per magnet, whose elements lean away from the radius.
        assert all(sign * value > 0 for value in parallel[magnet])
        assert min(sign * value for value in parallel[magnet]) < 1.0 - 1e-4

    contract = {entry["id"]: entry for entry in artifact["physics_contract"]["regions"] if entry["geometry_ir_kind"] == "Magnet"}
    for magnet, outward in radial.items():
        assert contract[magnet]["magnetization_kind"] == "radial"
        assert contract[magnet]["magnetization_radial_sign"] == (1 if outward[0] > 0 else -1)
        assert "magnetization_angle_deg" not in contract[magnet]
    assert all("magnetization_kind" not in entry and "magnetization_angle_deg" in entry
               for entry in plain["physics_contract"]["regions"] if entry["geometry_ir_kind"] == "Magnet")


@pytest.mark.parametrize("change,message", [
    ({"rotor": {"magnet_shape": "rectangular"}}, "Radial magnetization is for arc magnets"),
    ({"rotor": {"magnet_shape": "bread_loaf", "magnet_edge_thickness_mm": 1.5}}, "Radial magnetization is for arc magnets"),
    ({"topology": "IPM"}, "parametric SPM design"),
    ({"rotor": {"magnetization": "tangential"}}, "parallel"),
])
def test_invalid_radial_designs(change, message):
    data = design(magnetization="radial")
    for key, value in change.items():
        if isinstance(value, dict):
            data[key].update(value)
        else:
            data[key] = value
    with pytest.raises(ValueError, match=message):
        MotorConfig.model_validate(data)


def test_an_imported_geometry_is_refused():
    data = json.loads((ROOT / "frontend/src/public/examples/lrk-12s14p-fixed-current-v1.coilem").read_text())
    config = {key: data[key] for key in ("topology", "rotor_layout", "geometry_reference", "reference_case",
                                          "stator", "rotor", "winding", "materials", "solve_params")}
    assert MotorConfig.model_validate(config).geometry_reference == "lrk_12s14p"
    config["rotor"]["magnetization"] = "radial"
    with pytest.raises(ValueError, match="parametric SPM design"):
        MotorConfig.model_validate(config)


def test_opt_in_round_trip_and_preview(monkeypatch, tmp_path):
    data = design(magnetization="radial")
    config = MotorConfig.model_validate(data)
    assert config.rotor.model_dump()["magnetization"] == "radial"
    assert parse_public_motor_config(config.model_dump(mode="json")) == config
    motor = Motor.from_request(config.model_dump(mode="json"))
    assert Motor.load(motor.save(tmp_path / "motor.json")).to_request()["rotor"]["magnetization"] == "radial"

    assert shape_metadata(config)["magnet"] == {
        "id": "arc", "status": "experimental", "version": SHAPES["arc"].version, "drawing": "builders", "magnetization": "radial"}
    assert experimental_warning(config) == ["Experimental geometry: Arc magnets with radial magnetization"]
    inset = MotorConfig.model_validate(design(magnetization="radial", magnet_mounting="inset"))
    assert shape_metadata(inset)["magnet"]["id"] == "inset_arc" and shape_metadata(inset)["magnet"]["magnetization"] == "radial"

    preview = generate_preview(config)
    assert preview.metadata["magnetization"] == "radial"
    assert preview.metadata["qualification"]["status"] == "experimental"
    assert not preview.validation_errors
    assert "magnetization" not in generate_preview(MotorConfig.model_validate(design())).metadata

    for value in ("0", ""):
        monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", value)
        for entry in (parse_public_motor_config, Motor.from_request, MotorConfig.model_validate):
            with pytest.raises(ValueError, match="Radial magnetization is experimental"):
                entry(data)
        with pytest.raises(ValueError, match="Radial magnetization is experimental"):
            build_geometry_ir(config)
        # Without the setting nothing is asked of the switch.
        MotorConfig.model_validate(design())


def test_a_report_lists_the_option_only_for_radial_magnets():
    from backend.public_report import _design_setting_groups

    def rotor_settings(**rotor):
        return dict(dict(_design_setting_groups(MotorConfig.model_validate(design(**rotor)).model_dump(mode="json")))["Rotor"])

    assert not [label for label in rotor_settings() if "magnetization" in label.lower()]
    radial = rotor_settings(magnetization="radial")
    assert radial["Magnetization"] == "Radial (along the rotor radius)"
    assert radial["Magnetization status"] == "experimental"


def test_the_fallback_drawing_never_draws_radial_magnets(monkeypatch):
    config = MotorConfig.model_validate(design(magnetization="radial"))
    default = build_geometry_ir(config)
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "0")
    assert draws_with_shared_builders(config)
    assert not draws_with_shared_builders(MotorConfig.model_validate(design()))
    fallback = build_geometry_ir(config)
    assert [r.resolved_magnet_spec.kind for r in fallback.regions if r.kind == "Magnet"] == ["radial"] * 4
    assert [r.area_mm2 for r in fallback.regions] == pytest.approx([r.area_mm2 for r in default.regions], rel=1e-9)


def test_only_a_rotor_meshed_at_each_position_is_solved():
    data = design(magnetization="radial")
    assert get_magneto2d_support_error(MotorConfig.model_validate(data)) is None
    data["solve_params"]["rotor_rotation_model"] = "fixed_mesh"
    assert "Radial magnetization requires" in get_magneto2d_support_error(MotorConfig.model_validate(data))
    data = design()
    data["solve_params"]["rotor_rotation_model"] = "fixed_mesh"
    assert get_magneto2d_support_error(MotorConfig.model_validate(data)) is None


def test_elmer_refuses_radial_magnets():
    from types import SimpleNamespace

    from backend.elmer.adapter import ElmerSolver, ElmerUnsupportedError

    elmer = ElmerSolver.__new__(ElmerSolver)
    elmer.capabilities = SimpleNamespace(require_available=lambda: None)
    with pytest.raises(ElmerUnsupportedError, match="radial magnetization"):
        elmer._validate_config(MotorConfig.model_validate(design(magnetization="radial")), None)


def test_radial_magnets_never_share_a_mesh_with_parallel_ones():
    parallel = MotorConfig.model_validate(design())
    radial = MotorConfig.model_validate(design(magnetization="radial"))
    assert build_magneto2d_mesh_signature(radial) != build_magneto2d_mesh_signature(parallel)
    assert build_magneto2d_mesh_signature(MotorConfig.model_validate(design(magnetization="parallel"))) == \
        build_magneto2d_mesh_signature(parallel)


def test_radial_magnets_change_the_back_emf_as_the_rotor_steel_dictates(monkeypatch, tmp_path):
    if not os.environ.get("COILEM_MAGNETO2D_BINARY"):
        pytest.skip("Set COILEM_MAGNETO2D_BINARY to the built solver for the back-EMF check")
    from backend.client import OperatingPoint, solve

    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path / "data"))
    point = OperatingPoint(current_A=10.0, current_angle_deg=0.0, speed_rpm=3000, current_convention="peak")

    def back_emf(symmetry="full", **rotor) -> float:
        data = design(**rotor)
        data.pop("solve_params")
        result = solve(data, point, analyses=["torque", "back_emf"], quality="quick", mesh="coarse",
                       solve_params={"magneto2d_workers": 1, "symmetry": symmetry})
        assert result.metadata["geometry_shapes"]["magnet"].get("magnetization", "parallel") == rotor.get("magnetization", "parallel")
        return result.back_emf_fundamental_V

    whole = back_emf(magnetization="radial")
    surface = whole / back_emf()
    inset = back_emf(magnetization="radial", magnet_mounting="inset") / back_emf(magnet_mounting="inset")
    # On a round core the two fields give nearly the same back-EMF: this design gives 0.990.
    assert 0.96 < surface < 1.02
    # With steel beside the magnets, a one-direction magnet also feeds flux into that steel through its
    # side faces. A radial magnet does not, and gives less: this design gives 0.944.
    assert 0.90 < inset < 0.965
    assert inset < surface - 0.02
    # One pole, with the field mirrored into its neighbours, gives the whole motor's answer (0.005 % apart here).
    assert back_emf(symmetry="auto", magnetization="radial") == pytest.approx(whole, rel=2e-3)
