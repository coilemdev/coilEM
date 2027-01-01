"""MagnetoMesh meshes every design. One that names an older mesher opens, solves and says so."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.gmsh_solver import run_gmsh_mesh_preview
from backend.mesh_generator import MESHER
from backend.models import MotorConfig
from backend.public_main import app
from backend.public_policy import (
    GMSH_DESIGN_NOTE,
    NO_MESHER_NOTE,
    TRIANGLE_DESIGN_NOTE,
    meshed_by_magnetomesh,
    mesher_note,
    parse_public_solve_request,
)
from backend.public_report import _design_setting_groups
from backend.running_point import mesher_note as running_mesher_note
from backend.solve_workspace import SolveWorkspace
from backend.topology_provenance import build_mesh_policy_provenance

FIXTURE = Path(__file__).parent / "fixtures/spm_4p12s_simple.json"


def _design(mesher: str | None) -> dict:
    """A small motor, quick to solve, that names ``mesher`` or, with None, no mesher."""

    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    body = copy.deepcopy(raw.get("config", raw))
    body["solve_params"].update(mesh_density="coarse", solve_quality="quick")
    body["solve_params"].pop("mesher", None)
    if mesher is not None:
        body["solve_params"]["mesher"] = mesher
    return body


def _client() -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1")


def test_a_design_without_a_mesher_means_magnetomesh_everywhere():
    body = _design(None)
    config = MotorConfig.model_validate(body)
    assert config.solve_params.mesher == "magnetomesh"
    # The raw design and the parsed one give one answer, so a stored mesh is found again from either.
    assert build_mesh_policy_provenance(body) == build_mesh_policy_provenance(config)
    assert build_mesh_policy_provenance(body)["mesher"] == build_mesh_policy_provenance(body)["mesh_generator"] == MESHER == "magnetomesh"


@pytest.mark.parametrize("variable", ["gmsh", "magnetomesh", "magnetomsh"])
def test_magnetomesh_meshes_a_design_that_names_gmsh(monkeypatch, variable):
    """Nothing chooses the mesher any more, not even the variable that did in a source checkout."""

    monkeypatch.setenv("COILEM_MESHER", variable)
    old, new = (MotorConfig.model_validate(_design(mesher)) for mesher in ("gmsh", "magnetomesh"))
    meshes = [run_gmsh_mesh_preview(config, rotor_angle_deg=3.0) for config in (old, new)]
    for mesh in meshes:
        assert mesh["mesh_info"]["mesher"] == "magnetomesh"
        assert mesh["mesh_info"]["mesh_source_detail"] == "geometry_ir_magnetomesh"
    assert all(meshes[0][key] == meshes[1][key] for key in ("nodes_mm", "triangles", "element_region_ids"))
    # Its mesh is stored with the name the design gave, so the record of a registered request still matches the request.
    assert build_mesh_policy_provenance(old) == {**build_mesh_policy_provenance(new), "mesher": "gmsh"}


def test_only_a_users_design_changes_its_mesher_name():
    # The benchmark worker reads its registered requests with this function.
    registered, _, _ = parse_public_solve_request(_design("gmsh"))
    assert registered.solve_params.mesher == "gmsh"
    assert meshed_by_magnetomesh(registered).solve_params.mesher == "magnetomesh"
    assert registered.solve_params.mesher == "gmsh"  # The request itself does not change.
    before, after = registered.model_dump(), meshed_by_magnetomesh(registered).model_dump()
    assert before["solve_params"].pop("mesher") != after["solve_params"].pop("mesher")
    assert before == after


def test_a_design_that_names_triangle_is_the_same_design_on_magnetomesh():
    """The experimental Triangle mesher is gone. It took full-circle surface-magnet motors only; its designs open with any setting now."""

    body = _design("triangle")
    config = MotorConfig.model_validate(body)
    assert config == MotorConfig.model_validate(_design("magnetomesh"))
    assert build_mesh_policy_provenance(body) == build_mesh_policy_provenance(config)
    assert parse_public_solve_request(body) == parse_public_solve_request(_design("magnetomesh"))
    body["solve_params"]["symmetry"] = "auto"
    assert parse_public_solve_request(body)[0].solve_params.symmetry == "auto"


@pytest.mark.parametrize("mesher,note", [
    ("gmsh", GMSH_DESIGN_NOTE), ("triangle", TRIANGLE_DESIGN_NOTE), (None, NO_MESHER_NOTE), ("magnetomesh", None),
])
def test_the_note_follows_what_the_request_named(mesher, note):
    body = _design(mesher)
    assert mesher_note(body) == note
    assert mesher_note({"config": body, "project_name": "Motor"}) == note
    response = _client().post("/solve/validate", json={"config": body})
    assert response.status_code == 200, response.text
    assert [text for text in response.json()["input_notes"] if "mesher" in text] == ([note] if note else [])


@pytest.mark.parametrize("mesher,note", [("gmsh", GMSH_DESIGN_NOTE), ("triangle", TRIANGLE_DESIGN_NOTE)])
def test_a_solved_older_design_says_which_mesher_it_got(mesher, note, monkeypatch, tmp_path):
    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path))
    response = _client().post("/solve", json={"config": _design(mesher), "project_name": "Made for another mesher"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["solve_metadata"]["mesher"] == "magnetomesh"
    assert result["input_notes"][0] == note
    # The saved run keeps what was sent and what was solved.
    saved = SolveWorkspace().load_run(result["saved_run"]["project_slug"], result["saved_run"]["run_id"])
    assert saved["request"]["submitted"]["config"]["solve_params"]["mesher"] == mesher
    assert saved["request"]["resolved_config"]["solve_params"]["mesher"] == "magnetomesh"
    assert saved["result"]["input_notes"][0] == note


@pytest.mark.parametrize("mesher,note", [("gmsh", GMSH_DESIGN_NOTE), ("triangle", TRIANGLE_DESIGN_NOTE)])
def test_the_python_client_solves_an_older_design_the_same_way(mesher, note, monkeypatch, tmp_path):
    import coilem

    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr("backend.client._solve.check_main_module", lambda: None)
    result = coilem.solve(_design(mesher), analyses=["torque"])
    assert result.data["solve_metadata"]["mesher"] == "magnetomesh"
    assert result.data["input_notes"][0] == note


@pytest.mark.parametrize("mesher", ["gmsh", "triangle"])
def test_a_run_that_another_mesher_made_keeps_its_name(mesher):
    old = {"solve_metadata": {"mesher": mesher}}
    settings = {label: value for _, rows in _design_setting_groups(_design(mesher), old) for label, value in rows}
    assert settings["Mesher"] == mesher


@pytest.mark.parametrize("mesher,solves,running,noted", [
    ("gmsh", 1, True, True), ("triangle", 1, True, True), ("magnetomesh", 1, True, False), (None, 1, True, False),
    ("gmsh", 0, True, False),  # Entered at its running temperature: both columns come from the run's own field.
    ("gmsh", 1, False, False),  # No values at running temperature, so there is nothing to compare.
])
def test_a_warmed_up_older_run_says_that_its_columns_have_two_meshers(mesher, solves, running, noted):
    point = SimpleNamespace(running=object() if running else None, field_solves=solves)
    note = running_mesher_note(point, {"solve_metadata": {"mesher": mesher}} if mesher else {})
    assert (note is not None) == noted
    assert not noted or note.startswith(f"{mesher.capitalize()} meshed the run as solved, and MagnetoMesh")


def test_a_registered_benchmark_design_reaches_the_solver_as_it_is_stored(monkeypatch, tmp_path):
    """Its record names the request by checksum, so the request keeps the mesher it names. MagnetoMesh meshes it."""

    from backend import solver
    from backend.benchmark_suite.contract import identity
    from backend.benchmark_suite.worker import measure
    from tests.test_benchmark_suite import CONFIGS, ROOT, SPECIFICATION, canonical, historical, read, write

    case = SPECIFICATION["cases"][0]
    config, reached = CONFIGS[case["id"], "native"], []
    assert config["solve_params"]["mesher"] == "gmsh"

    class RecordedSolver:
        def __init__(self, **_):
            pass

        def solve(self, design, **_):
            reached.append(design.solve_params.mesher)
            return SimpleNamespace(model_dump=lambda **_: copy.deepcopy(historical(case)["candidate"]))

    monkeypatch.setattr(solver, "Magneto2DSolver", RecordedSolver)
    binary = ROOT / "solvers/magneto2d/Cargo.toml"
    runtime = identity(binary, protocol_version="1.1.0")
    write(tmp_path / "request.json", {"identity": runtime, "binary": binary.relative_to(ROOT).as_posix(),
                                      "config": config, "config_sha256": canonical(config)})
    assert measure(SimpleNamespace(request=tmp_path / "request.json", output=tmp_path / "result.json")) == 0
    assert reached == ["gmsh"]
    assert read(tmp_path / "result.json")["resolved_config"]["solve_params"]["mesher"] == "gmsh"


def test_the_largest_element_has_a_lower_bound():
    body = _design("magnetomesh")
    diameter = max(body["stator"]["OD_mm"], body["rotor"]["OD_mm"])
    body["solve_params"]["largest_element_mm"] = diameter / 400
    assert MotorConfig.model_validate(body).solve_params.largest_element_mm == diameter / 400
    body["solve_params"]["largest_element_mm"] = 0.01
    with pytest.raises(ValidationError, match=f"largest_element_mm must be at least {diameter / 400:.3g} mm"):
        MotorConfig.model_validate(body)
    response = _client().post("/solve/validate", json={"config": body})
    assert response.status_code == 400
    assert "largest_element_mm" in response.json()["detail"]["message"]
