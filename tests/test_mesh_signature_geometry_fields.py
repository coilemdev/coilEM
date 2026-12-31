"""Every dimension that changes the drawing changes the mesh signature.

The signature names its geometry fields one by one, so a dimension the drawing reads and
the signature leaves out lets two different rotors share one cached mesh. The ten HoleM50
dimensions were left out; the last tests here keep any later field from repeating that.
"""

from __future__ import annotations

import json
import typing
from pathlib import Path

import pytest

import backend.solver as solver
from backend.geometry_ir import build_geometry_ir
from backend.models import MotorConfig
from backend.public_policy import parse_public_motor_config
from backend.reference_models import prius
from backend.topology_provenance import HOLEM50_DIMENSIONS, build_mesh_signature_payload

pytestmark = pytest.mark.pr

ROOT = Path(__file__).resolve().parents[1]
PHASE_B = ROOT / "docs/hardware-validation/ornl-prius-2004/phase-b/requests"
SUITE = json.loads((ROOT / "benchmarks/af-v1.10/benchmark_spec.json").read_text(encoding="utf-8"))


def _phase_b(name: str, **solve_params) -> MotorConfig:
    body = json.loads((PHASE_B / f"{name}.json").read_text(encoding="utf-8"))
    body["solve_params"].update(solve_params)
    return parse_public_motor_config(body, allow_experimental_rotors=True)


def _keys(config: MotorConfig) -> tuple[str, str, str]:
    return (json.dumps(build_mesh_signature_payload(config), sort_keys=True, default=str),
            solver._angle_mesh_cache_scope_key(config), solver._angle_mesh_cache_scope_key(config, clockwise_positive=True))


def _all_differ(first: MotorConfig, second: MotorConfig) -> bool:
    return all(a != b for a, b in zip(_keys(first), _keys(second)))


@pytest.mark.parametrize("dimension", HOLEM50_DIMENSIONS)
def test_each_holem50_dimension_moves_the_signature_and_the_cache_scope(dimension):
    reference = _phase_b("magnet-length-18.3")
    body = reference.model_dump(mode="json")
    body["rotor"][dimension] = round(body["rotor"][dimension] + 0.05, 4)
    changed = MotorConfig.model_validate(body)
    assert reference.model_dump(exclude={"rotor"}) == changed.model_dump(exclude={"rotor"})
    assert _all_differ(reference, changed)


@pytest.mark.parametrize("first, second", [("magnet-length-18.3", "magnet-length-18.6"), ("bridge-0.056in", "bridge-0.060in")])
def test_the_phase_b_rotor_variants_do_not_share_a_cached_mesh(first, second):
    assert _all_differ(_phase_b(first), _phase_b(second))


def test_the_same_holem50_rotor_at_another_current_keeps_its_cached_mesh():
    assert _keys(_phase_b("magnet-length-18.3", current_amplitude_A=0.0)) == _keys(_phase_b("magnet-length-18.3", current_amplitude_A=100.0))


def test_other_rotors_keep_the_signature_they_had():
    reference_model = parse_public_motor_config(prius.case_config("prius-2004-loaded-torque-v1"))
    supported = MotorConfig.model_validate_json((ROOT / "tests/fixtures/spm_4p12s_simple.json").read_text(encoding="utf-8"))
    for config in (reference_model, supported):
        assert "holem50" not in build_mesh_signature_payload(config)["topology_provenance"]["geometry"]["rotor"]
    holem50 = build_mesh_signature_payload(_phase_b("magnet-length-18.3"))["topology_provenance"]["geometry"]["rotor"]["holem50"]
    assert set(holem50) == set(HOLEM50_DIMENSIONS)


@pytest.mark.parametrize("fixture, gap, iron_gap, magnets", [
    ("benchmarks/h-v1.0/fixtures/joint_outrunner_36s40p.json", 0.5, 2.3, 40.5),
    ("benchmarks/abcd-v1.5/fixtures/spm_8p12s_example_shoed.json", 1.0, None, None),
])
def test_the_recorded_air_gap_is_the_real_one_with_the_rotor_inside_or_outside(fixture, gap, iron_gap, magnets):
    """An outer rotor used the formula of an inner one, which recorded -14.55 mm for the 0.5 mm of the joint motor."""
    body = json.loads((ROOT / fixture).read_text(encoding="utf-8"))
    config = MotorConfig.model_validate(body.get("config", body))
    derived = build_mesh_signature_payload(config)["topology_provenance"]["geometry"]["derived"]
    assert derived["spm_airgap_mm"] == pytest.approx(gap)
    if config.rotor_layout == "outer":
        assert derived["rotor_to_stator_radial_gap_mm"] == pytest.approx(iron_gap)
        assert derived["spm_magnet_outer_radius_mm"] == pytest.approx(magnets)
    # A thinner magnet leaves a wider gap, and its mesh is not shared.
    thinner = config.model_copy(update={"rotor": config.rotor.model_copy(
        update={"magnet_thickness_mm": config.rotor.magnet_thickness_mm - 0.1})})
    changed = build_mesh_signature_payload(thinner)["topology_provenance"]["geometry"]["derived"]
    assert changed["spm_airgap_mm"] == pytest.approx(gap + 0.1)
    assert _all_differ(config, thinner)


def test_a_shaped_magnet_on_an_outer_rotor_records_the_same_kind_of_gap(monkeypatch):
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    body = json.loads((ROOT / "frontend/src/public/surfaceExamples/outer-bread_loaf.coilem").read_text(encoding="utf-8"))
    config = MotorConfig.model_validate(body.get("config", body))
    derived = build_mesh_signature_payload(config)["topology_provenance"]["geometry"]["derived"]
    iron_gap = (config.rotor.ID_mm - config.stator.OD_mm) / 2
    assert derived["rotor_to_stator_radial_gap_mm"] == pytest.approx(iron_gap)
    assert 0 < derived["spm_airgap_mm"] < iron_gap


def _registered_motors() -> dict[str, MotorConfig]:
    """One request for each distinct drawing in the registered A-F suite, and the HoleM50 rotor."""

    motors: dict[str, tuple[str, MotorConfig]] = {}
    for case in SUITE["cases"]:
        body = json.loads((ROOT / case["jobs"][0]["fixture"]).read_text(encoding="utf-8"))
        try:
            config = MotorConfig.model_validate(body.get("config", body))
        except ValueError:
            continue
        dump = config.model_dump(mode="json")
        drawing = json.dumps([dump["topology"], dump.get("rotor_layout"), dump["rotor"], dump["stator"]], sort_keys=True)
        motors.setdefault(drawing, (case["id"], config))
    named = dict(motors.values())
    named["holem50_phase_b"] = _phase_b("magnet-length-18.3")
    return named


MOTORS = _registered_motors()


def _other_values(model: type, name: str, value):
    """Nearby values for a number, the other state of a switch, the other choices of an option."""

    if isinstance(value, bool):
        return [not value]
    if isinstance(value, (int, float)):
        return [value * 1.01 if value else 0.05, value * 0.99, value + 1, value - 1]
    if isinstance(value, str):
        annotation = model.model_fields[name].annotation
        choices = [choice for part in (annotation, *typing.get_args(annotation))
                   if typing.get_origin(part) is typing.Literal for choice in typing.get_args(part)]
        return [choice for choice in choices if choice != value]
    return []


def test_the_registered_suite_still_covers_every_supported_motor_family():
    assert len(MOTORS) >= 30
    families = {(config.topology, config.rotor.ipm_topology if config.topology == "IPM" else None, config.rotor_layout)
                for config in MOTORS.values()}
    assert {("SPM", None, "inner"), ("SPM", None, "outer"), ("IPM", "flat_buried", "inner"), ("IPM", "v_shape", "inner"),
            ("IPM", "pyleecan_holem50", "inner")} <= families


@pytest.mark.parametrize("motor", sorted(MOTORS))
def test_a_rotor_or_stator_change_that_moves_the_drawing_moves_the_signature(motor):
    reference = MOTORS[motor]
    body = reference.model_dump(mode="json")
    drawing, keys = build_geometry_ir(reference), _keys(reference)
    checked, shared = 0, []
    for section in ("rotor", "stator"):
        model = type(getattr(reference, section))
        for name, value in body[section].items():
            for other in _other_values(model, name, value):
                trial = json.loads(json.dumps(body))
                trial[section][name] = other
                try:
                    changed = MotorConfig.model_validate(trial)
                    moved = build_geometry_ir(changed) != drawing
                except Exception:  # noqa: BLE001 - a value the model or the drawing refuses is not a design
                    continue
                if moved:
                    checked += 1
                    if any(a == b for a, b in zip(_keys(changed), keys)):
                        shared.append(f"{section}.{name}={other!r}")
    assert checked > 20
    assert shared == [], f"a different drawing would reuse this motor's cached mesh: {shared}"
