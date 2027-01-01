"""Mesh build was a setting of the Gmsh mesher. MagnetoMesh makes the same mesh with either value, and older designs keep it."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from backend import gmsh_solver
from backend.magneto2d_adapter import build_magneto2d_mesh_signature
from backend.models import MotorConfig
from backend.public_report import _design_setting_groups
from backend.qualification import BUILD_NOT_PUBLICLY_QUALIFIED_REASON, classify_qualification
from backend.solve_estimate import estimate_solve

QUALIFIED = Path("benchmarks/main-20261009-bad71d9/fixtures/spm_8p12s_concentrated__baseline.json")


def _config(mesh_build: str | None = None) -> MotorConfig:
    config = MotorConfig.model_validate_json(QUALIFIED.read_text(encoding="utf-8"))
    if mesh_build is not None:
        config = config.model_copy(
            update={"solve_params": config.solve_params.model_copy(update={"mesh_build": mesh_build})}
        )
    return config


def test_precise_is_the_default_and_other_values_are_rejected() -> None:
    assert _config().solve_params.mesh_build == "precise"
    payload = _config().model_dump(mode="json")
    payload["solve_params"]["mesh_build"] = "medium"
    with pytest.raises(ValidationError):
        MotorConfig.model_validate(payload)


@pytest.mark.parametrize("mesher", ["gmsh", "magnetomesh"])
def test_the_mesh_build_changes_nothing(monkeypatch, mesher) -> None:
    """A design from before can name either mesher and either value. The app hides the setting with MagnetoMesh."""
    monkeypatch.setattr("backend.qualification.evidence_matches_runtime", lambda: True)
    configs = {build: _config(build) for build in ("precise", "fast")}
    requests = {}
    for build, config in configs.items():
        config.solve_params.mesher = mesher
        config.solve_params.mesh_density = "coarse"
        assert classify_qualification(config)["reason"] == BUILD_NOT_PUBLICLY_QUALIFIED_REASON
        settings = dict(dict(_design_setting_groups(config.model_dump(mode="json")))["Solve plan"])
        assert settings.get("Mesh build") == (build if mesher == "gmsh" else None)
        requests[build] = gmsh_solver.build_magnetomesh_ir_request(config)["model"]
    assert requests["fast"] == requests["precise"]
    assert build_magneto2d_mesh_signature(configs["fast"]) == build_magneto2d_mesh_signature(configs["precise"])
    assert estimate_solve(configs["fast"], mesh_elements=30_000) == estimate_solve(configs["precise"], mesh_elements=30_000)


def test_run_settings_name_the_mesh_build() -> None:
    settings = dict(
        entry
        for _title, entries in _design_setting_groups(_config("fast").model_dump(mode="json"))
        for entry in entries
    )
    assert settings["Mesh build"] == "fast"
