"""The record kept with every solved sample says what code, drawing and data produced it."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.mesh_policy import MAGNETOMESH_MESH_POLICY_VERSION
from backend.models import MotorConfig
from backend.sample_stamp import (
    SAMPLE_STAMP_SCHEMA,
    comparable,
    environment_stamp,
    process_settings,
    sample_stamp,
)
from backend.topology_provenance import build_mesh_policy_provenance

FIXTURES = Path(__file__).resolve().parents[1] / "benchmarks" / "af-v1.11-sector" / "fixtures"


def _design(name: str) -> MotorConfig:
    return MotorConfig.model_validate(json.loads((FIXTURES / name).read_text(encoding="utf-8")))


SPM = "spm_8p12s_concentrated__baseline__native.json"
PRIUS = "ornl_prius_2004_ipm__native.json"


@pytest.fixture(autouse=True)
def _default_drawing(monkeypatch):
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
    monkeypatch.delenv("COILEM_GEOMETRY_GRID", raising=False)


def test_a_stamp_is_plain_json_and_the_same_every_time():
    config = _design(SPM)
    first = sample_stamp(config)
    assert first["schema"] == SAMPLE_STAMP_SCHEMA
    assert json.loads(json.dumps(first)) == first
    assert sample_stamp(_design(SPM)) == first
    assert first["geometry"]["drawn_by"] == "shared"
    assert first["geometry"]["grid_decimals"] == 9
    assert first["materials"]["stator_steel"]["curve_sha256"]
    assert first["losses"]["stator_iron_coefficients"]["grade"] == "M350-50A"
    assert len(first["environment"]["source"]["backend_sha256"]) == 64


def test_the_switch_shows_in_the_stamp_and_in_the_mesh_cache_key(monkeypatch):
    config = _design(SPM)
    on = sample_stamp(config)
    assert on["geometry"]["drawn_by"] == "shared"
    assert on["geometry"]["grid_decimals"] == 9
    assert on["environment"]["geometry_drawing"] == {"builders": "shared", "grid_decimals": 9}
    assert on["geometry"]["shapes"]["mesh"]["version"] == MAGNETOMESH_MESH_POLICY_VERSION
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "1")
    assert comparable(on, sample_stamp(config)) == []  # the default, said out loud
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "0")
    off = sample_stamp(config)
    assert off["geometry"]["drawn_by"] == "product"
    assert off["geometry"]["grid_decimals"] is None
    assert off["environment"]["geometry_drawing"] == {"builders": "product", "grid_decimals": None}
    assert off["geometry"]["shapes"]["mesh"]["version"] == MAGNETOMESH_MESH_POLICY_VERSION
    assert on["design_sha256"] == off["design_sha256"]
    assert on["mesh_signature"] != off["mesh_signature"]
    assert on["geometry"]["outline_sha256"] != off["geometry"]["outline_sha256"]
    # The table of versions still tells the two drawings apart by their Gmsh sizing version, as stored samples do.
    assert comparable(off, on) == ["geometry_drawing", "drawing_versions"]


def test_the_fallback_mesh_cache_key_is_the_one_0_6_0_used(monkeypatch):
    """Meshes cached by 0.6.0 and earlier keep their keys: the product's own drawing off the grid adds no field."""
    assert build_mesh_policy_provenance(_design(SPM))["geometry_drawing"] == {"builders": "shared", "grid_decimals": 9}
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "0")
    assert "geometry_drawing" not in build_mesh_policy_provenance(_design(SPM))
    monkeypatch.setenv("COILEM_GEOMETRY_GRID", "1")
    assert build_mesh_policy_provenance(_design(SPM))["geometry_drawing"] == {"builders": "product", "grid_decimals": 9}


def test_a_design_the_builders_refuse_says_why(monkeypatch):
    stamp = sample_stamp(_design(PRIUS))
    assert stamp["geometry"]["drawn_by"] == "product"
    assert stamp["geometry"]["shared_builders_refused"]
    assert stamp["geometry"]["grid_decimals"] == 9
    assert stamp["geometry"]["shapes"]["mesh"]["version"] == MAGNETOMESH_MESH_POLICY_VERSION
    # With the builders off nothing refused it, and its drawing is the one off the grid.
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "0")
    kept = sample_stamp(_design(PRIUS))
    assert (kept["geometry"]["drawn_by"], kept["geometry"]["shared_builders_refused"]) == ("product", None)
    assert kept["geometry"]["grid_decimals"] is None


def test_the_outline_fingerprint_follows_the_outline_not_the_operating_point():
    config = _design(SPM)
    base = sample_stamp(config)["geometry"]["outline_sha256"]
    louder = config.model_copy(update={"solve_params": config.solve_params.model_copy(
        update={"current_amplitude_A": config.solve_params.current_amplitude_A + 1.0})})
    thicker = config.model_copy(update={"rotor": config.rotor.model_copy(
        update={"magnet_thickness_mm": config.rotor.magnet_thickness_mm + 0.1})})
    assert sample_stamp(louder)["geometry"]["outline_sha256"] == base
    assert sample_stamp(louder)["design_sha256"] != sample_stamp(config)["design_sha256"]
    assert sample_stamp(thicker)["geometry"]["outline_sha256"] != base


def test_samples_from_different_code_are_not_pooled():
    stamp = sample_stamp(_design(SPM))
    assert comparable(stamp, json.loads(json.dumps(stamp))) == []
    edited = json.loads(json.dumps(stamp))
    edited["losses"]["code_sha256"] = "0" * 64
    edited["environment"]["source"]["backend_sha256"] = "0" * 64
    assert comparable(stamp, edited) == ["backend sources", "loss code"]
    other_solver = json.loads(json.dumps(stamp))
    other_solver["environment"]["solver"]["executable_sha256"] = "1" * 64
    assert comparable(stamp, other_solver) == ["solver"]


def test_samples_made_with_different_process_settings_are_not_pooled(monkeypatch):
    """A numerical switch set in one run only changes the labels with identical code, so it is a reason by name."""
    switch = "COILEM_MAGNETO2D_WEIGHTED_STRESS_ELEMENT_B"
    for name in process_settings():  # whatever the test run itself has set
        monkeypatch.delenv(name)
    plain = sample_stamp(_design(SPM))
    assert plain["environment"]["settings"] == {}
    monkeypatch.setenv(switch, "1")
    switched = sample_stamp(_design(SPM))
    assert comparable(plain, switched) == [f"settings: {switch}"]
    assert comparable(switched, plain) == [f"settings: {switch}"]
    monkeypatch.setenv(switch, "0")
    assert comparable(switched, sample_stamp(_design(SPM))) == [f"settings: {switch}"]
    # A stamp written without the settings table is not taken to match one that has a switch set.
    without = json.loads(json.dumps(plain))
    del without["environment"]["settings"]
    assert comparable(without, plain) == []
    assert comparable(without, switched) == [f"settings: {switch}"]


def test_settings_that_are_compared_elsewhere_are_not_reasons_twice(monkeypatch):
    """The geometry switches count as the drawing they select, and a build commit as the sources it names."""
    for name in ("COILEM_GEOMETRY_GRID", "COILEM_BUILD_COMMIT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "1")
    one = sample_stamp(_design(SPM))
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "true")
    monkeypatch.setenv("COILEM_GEOMETRY_GRID", "1")
    monkeypatch.setenv("COILEM_BUILD_COMMIT", "0" * 40)
    other = sample_stamp(_design(SPM))
    assert other["environment"]["settings"] != one["environment"]["settings"]
    assert comparable(one, other) == []


def test_settings_record_switches_but_not_places(monkeypatch):
    monkeypatch.setenv("COILEM_MAGNETO2D_NATIVE_DISTRIBUTED", "1")
    monkeypatch.setenv("COILEM_SOLVE_CACHE_ROOT", "/somewhere/private")
    monkeypatch.setenv("COILEM_MAGNETO2D_BINARY", "/somewhere/magneto2d")
    settings = process_settings()
    assert settings["COILEM_MAGNETO2D_NATIVE_DISTRIBUTED"] == "1"
    assert "COILEM_SOLVE_CACHE_ROOT" not in settings
    assert "COILEM_MAGNETO2D_BINARY" not in settings
    assert "/somewhere" not in json.dumps(environment_stamp())


def test_the_stamp_carries_the_solve_metadata_versions():
    """The stamp's shape and mesh record is the one solve metadata stores, not a copy of its own."""
    from backend.geometry_ir_builders import DRAWING_VERSIONS
    from backend.geometry_shapes import shape_metadata
    from backend.mesh_policy import GMSH_MESH_POLICY_VERSION

    config = _design(SPM)
    stamp = sample_stamp(config)
    assert stamp["geometry"]["shapes"] == shape_metadata(config)
    assert stamp["geometry"]["shapes"]["mesh"]["version"] == MAGNETOMESH_MESH_POLICY_VERSION
    versions = stamp["environment"]["drawing_versions"]
    assert versions["builders"] == DRAWING_VERSIONS
    assert versions["gmsh_mesh_policy"] == GMSH_MESH_POLICY_VERSION
    assert versions["product_shapes"]["arc"] == stamp["geometry"]["shapes"]["magnet"]["version"]


def test_samples_drawn_by_another_drawing_version_are_not_pooled(monkeypatch):
    from backend import geometry_ir_builders

    stamp = sample_stamp(_design(SPM))
    monkeypatch.setitem(geometry_ir_builders.DRAWING_VERSIONS, "slot:parallel_tooth", "2")
    redrawn = sample_stamp(_design(SPM))
    assert comparable(stamp, redrawn) == ["drawing_versions"]


def test_a_new_shape_is_drawn_by_the_builders_without_the_switch(monkeypatch):
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    from tools.shape_benchmark import config_for

    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "0")
    stamp = sample_stamp(config_for("inner", "bread_loaf", 10))
    assert stamp["environment"]["geometry_drawing"] == {"builders": "product", "grid_decimals": None}
    assert stamp["geometry"]["drawn_by"] == "shared"
    assert stamp["geometry"]["shared_builders_refused"] is None
    assert stamp["geometry"]["shapes"]["magnet"] == {
        "id": "bread_loaf", "status": "experimental", "version": "1", "drawing": "builders"}


def test_the_loss_stamp_names_every_file_that_works_out_a_loss():
    from backend.sample_stamp import BACKEND_ROOT, LOSS_CODE_FILES

    found = {path.name for path in BACKEND_ROOT.glob("*loss*.py")} | {
        "rotor_motion_mesh.py", "rotor_symmetry.py", "steel_loss_table.py", "winding_resistance.py"}
    assert set(LOSS_CODE_FILES) == found
