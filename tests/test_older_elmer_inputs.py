"""Designs, run setups and requests that name the removed Elmer solver still work. Magneto2D solves them, and they say so."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import client as coilem
from backend.client import _setups as setups
from backend.public_main import app
from backend.public_policy import ELMER_NOTE, PublicConfigError, input_notes, parse_public_motor_config, parse_public_solve_request
from backend.solve_workspace import SolveWorkspace

ROOT = Path(__file__).resolve().parents[1]
PARITY = json.loads((ROOT / "tests/fixtures/run_setup_parity.json").read_text(encoding="utf-8"))


def _design(**solve_options) -> dict:
    raw = json.loads((ROOT / "tests/fixtures/spm_4p12s_simple.json").read_text(encoding="utf-8"))
    body = copy.deepcopy(raw.get("config", raw))
    body["solve_params"].update(mesh_density="coarse", solve_quality="quick", mesher="magnetomesh")
    body["solve_options"] = {**(body.get("solve_options") or {"torque_sweep": True}), **solve_options}
    return body


def _client() -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.parametrize("body", [
    {"config": _design(), "solver": "elmer"}, {"config": {**_design(), "solver": "Elmer"}}, {**_design(), "solver": "elmer"},
])
def test_a_request_that_names_elmer_is_the_same_solve_with_a_note(body):
    plain = parse_public_solve_request({"config": _design(), "solver": "magneto2d"})
    assert parse_public_solve_request(body) == plain
    assert input_notes(body) == [ELMER_NOTE]
    assert input_notes({"config": _design(), "solver": "magneto2d"}) == []


def test_an_unknown_solver_is_still_refused():
    with pytest.raises(PublicConfigError, match="Magneto2D only") as refused:
        parse_public_motor_config({**_design(), "solver": "femm"})
    assert refused.value.field == "solver"


def test_the_old_switch_brings_nothing_back(monkeypatch):
    monkeypatch.setenv("COILEM_ENABLE_ELMER", "1")
    assert "elmer" not in _client().get("/health").json()["capabilities"]


def test_an_elmer_request_gets_every_analysis_of_magneto2d():
    # Elmer refused cogging, losses and maps. The same request solves them now.
    body = {"config": _design(cogging_torque=True), "solver": "elmer"}
    response = _client().post("/solve/validate", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["solver_lane"]["lane"] == "magneto2d"
    assert response.json()["input_notes"][0] == ELMER_NOTE


def test_a_solved_elmer_request_says_which_solver_it_got(monkeypatch, tmp_path):
    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path))
    response = _client().post("/solve", json={"config": _design(), "solver": "elmer", "project_name": "Made for Elmer"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["solve_metadata"]["solver_name"].startswith("magneto2d")
    assert result["input_notes"][0] == ELMER_NOTE
    saved = SolveWorkspace().load_run(result["saved_run"]["project_slug"], result["saved_run"]["run_id"])
    assert saved["result"]["input_notes"][0] == ELMER_NOTE


def test_a_setup_saved_for_elmer_applies_and_says_what_solves_it():
    design = PARITY["designs"]["starter"]
    prepared = coilem.prepare(design, setup="Elmer numerics")
    assert prepared.setup.source == "requested" and prepared.setup.label["name"] == "Elmer numerics"
    assert any("Elmer numerics" in note and "Magneto2D" in note for note in prepared.setup.notes)
    # The design's own active setup is found the same way.
    active = copy.deepcopy(design)
    saved = next(row for row in active["run_setups"]["profiles"] if row["name"] == "Elmer numerics")
    active["run_setups"].update(activeId=saved["id"], activeVersion=saved["version"])
    body, use = setups.resolve_setup(active, None)
    assert body == active and use.source == "active" and any("Magneto2D" in note for note in use.notes)
    # A setup that was saved for Magneto2D says nothing.
    assert coilem.prepare(design, setup="High Speed").setup.notes == ()


def test_the_command_line_uses_an_elmer_setup(capsys, tmp_path):
    from backend.client._cli import main

    design = tmp_path / "motor.coilem"
    design.write_text(json.dumps(PARITY["designs"]["starter"]), encoding="utf-8")
    assert main(["check", str(design), "--setup", "Elmer numerics", "--compact"]) == 0
    assert "Magneto2D" in capsys.readouterr().out
