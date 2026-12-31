"""Random designs mesh with MagnetoMesh, and the tool that draws them reports every way a mesh can fail."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from backend import gmsh_solver
from backend.magnetomesh_native import magnetomesh_cdylib_available
from tools import mesh_robustness

# Designs that a mesher once refused although they can be meshed, with the rotor position that failed.
ONCE_FAILED = json.loads((Path(__file__).parent / "fixtures" / "mesh_robustness.json").read_text(encoding="utf-8"))

needs_magnetomesh = pytest.mark.skipif(not magnetomesh_cdylib_available(), reason="MagnetoMesh is not built")
needs_gmsh = pytest.mark.skipif(not gmsh_solver.GMSH_AVAILABLE, reason="Gmsh is not installed")


@pytest.fixture(autouse=True)
def experimental_shapes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    monkeypatch.delenv("COILEM_MESHER", raising=False)


def test_a_design_depends_only_on_its_seed_and_number() -> None:
    first = [mesh_robustness.random_design(5, index) for index in range(6)]
    assert [mesh_robustness.random_design(5, index) for index in reversed(range(6))] == first[::-1]
    assert mesh_robustness.random_design(6, 0) != first[0]
    assert mesh_robustness.rotor_angles(5, 3, 2) == mesh_robustness.rotor_angles(5, 3, 4)[:2]


def test_the_designs_cover_every_surface_magnet_shape_and_both_rotor_sides() -> None:
    shapes = {mesh_robustness._shape(mesh_robustness.random_design(1, index)["config"]) for index in range(250)}
    for side in ("inner", "outer"):
        for magnet in ("arc", "radial", "rectangular", "bread_loaf"):
            assert f"{side} rotor, {magnet}" in shapes
    assert {"inner rotor, inset", "inner rotor, flat_buried", "inner rotor, v_shape"} <= shapes


@pytest.mark.weekly
@needs_magnetomesh
@pytest.mark.parametrize("block", range(4))
def test_random_designs_mesh(block: int) -> None:
    # Benchmark motors only: they are frozen, so a new example file does not change the designs.
    problems = {}
    for index in range(block * 12, (block + 1) * 12):
        design = mesh_robustness.random_design(0, index, "benchmark")
        result = mesh_robustness.check_design({"design": design, "seed": 0, "index": index, "positions": 2, "mesher": "magnetomesh"})
        if result["problems"]:
            problems[index] = result["problems"]
    assert problems == {}


@needs_magnetomesh
@pytest.mark.parametrize("case", ONCE_FAILED, ids=lambda case: case["id"])
def test_a_design_that_once_failed_meshes(case: dict) -> None:
    problem, facts = mesh_robustness.mesh_problem(case["config"], "magnetomesh", case["angle_deg"])
    assert problem is None
    assert facts["min_quality"] > 0.02


def _beside_the_shaft_join(motor: str, beside_deg: float) -> tuple[dict, float]:
    """A one-sector design and the rotor position whose cut passes this far from a join of the shaft circle."""

    config = json.loads(json.dumps(mesh_robustness.base_motors()[motor]))
    config["solve_params"].update(mesh_density="coarse", symmetry="auto", corner_refinement=False)
    return config, 180.0 / config["rotor"]["pole_count"] - beside_deg


@pytest.mark.parametrize("mesher", [
    pytest.param("magnetomesh", marks=needs_magnetomesh),
    pytest.param("gmsh", marks=needs_gmsh),
])
@pytest.mark.parametrize("motor", ["spm_4p12s_simple__baseline__cogging", "ornl_prius_2004_holem50", "rotating_field_6p36s"])
@pytest.mark.parametrize("beside_deg", [0.112, 0.01, 0.0001, 0.0, -0.01, -0.5])
def test_a_sector_cut_beside_a_join_of_the_shaft_circle_meshes(motor: str, beside_deg: float, mesher: str) -> None:
    """The shaft is drawn as four quarter circles; the cut leaves a sliver of one at these positions."""

    config, angle_deg = _beside_the_shaft_join(motor, beside_deg)
    problem, facts = mesh_robustness.mesh_problem(config, mesher, angle_deg)
    assert problem is None
    assert facts["min_quality"] > (0.05 if mesher == "magnetomesh" else 0.01)


@needs_gmsh
@pytest.mark.parametrize(("beside_deg", "tries"), [(0.0, [0.0]), (0.5, [0.0]), (0.01, [0.0, 1.0])])
def test_gmsh_drops_the_join_only_from_a_sector_that_failed(
    beside_deg: float, tries: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A design that Gmsh could already mesh keeps its mesh, so the mesh version stays the same."""

    seen: list[float] = []
    mesh = gmsh_solver._run_gmsh_ir_mesh_preview

    def recorded(*args, **options):
        seen.append(options.get("min_cut_arc_deg", 0.0))
        return mesh(*args, **options)

    monkeypatch.setattr(gmsh_solver, "_run_gmsh_ir_mesh_preview", recorded)
    config, angle_deg = _beside_the_shaft_join("spm_4p12s_simple__baseline__cogging", beside_deg)
    assert mesh_robustness.mesh_problem(config, "gmsh", angle_deg)[0] is None
    assert seen == tries


@needs_gmsh
def test_a_thin_mesh_with_no_join_to_drop_is_still_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def refuse(artifact, ir, **_):
        calls.append(ir)
        raise gmsh_solver.GmshMeshQualityError("Gmsh mesh quality below threshold")

    monkeypatch.setattr(gmsh_solver, "_validate_gmsh_ir_solve_mesh_artifact", refuse)
    config, angle_deg = _beside_the_shaft_join("spm_4p12s_simple__baseline__cogging", 7.0)
    assert "quality below threshold" in mesh_robustness.mesh_problem(config, "gmsh", angle_deg)[0]
    assert len(calls) == 1


def _crash_hang_or_answer(job: dict) -> dict:
    if job["index"] == 1:
        os._exit(7)
    if job["index"] == 2:
        time.sleep(60)
    return {"index": job["index"]}


def test_a_crash_or_a_hang_is_reported_and_the_other_designs_still_run() -> None:
    jobs = [{"index": index} for index in range(5)]
    seen = {
        job["index"]: (result, ended)
        for job, result, ended in mesh_robustness.run_jobs(jobs, _crash_hang_or_answer, workers=2, timeout_s=5.0)
    }
    assert seen[1] == (None, "the process ended with code 7")
    assert seen[2] == (None, "no answer in 5 s")
    assert {index: seen[index] for index in (0, 3, 4)} == {index: ({"index": index}, None) for index in (0, 3, 4)}


@needs_magnetomesh
def test_the_command_saves_a_summary(tmp_path: Path) -> None:
    code = mesh_robustness.main(["--seed", "0", "--only", "0", "--positions", "1", "--workers", "1", "--out", str(tmp_path)])
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert (code, summary["designs"], summary["failed"]) == (0, 1, 0)


def _refused(job: dict) -> dict:
    """MagnetoMesh meshes nothing; Gmsh cannot mesh design 1, nor design 2 at its first position."""

    angles = job.get("angles") or mesh_robustness.rotor_angles(job["seed"], job["index"], job["positions"])
    if job["mesher"] == "gmsh":
        angles = {1: angles, 2: angles[:1]}.get(job["index"], [])
    problems = [{"angle_deg": angle, "problem": "refused"} for angle in angles]
    return {"index": job["index"], "design": job.get("design") or mesh_robustness.random_design(job["seed"], job["index"]),
            "problems": problems, "min_quality": 1.0, "seconds": 0.0}


def test_only_a_failure_of_this_mesher_alone_fails_the_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mesh_robustness, "check_design", _refused)
    arguments = ["--positions", "1", "--workers", "1", "--out", str(tmp_path)]
    assert mesh_robustness.main(["--only", "1", *arguments]) == 0
    assert json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))["neither_meshes"] == [1]
    assert mesh_robustness.main(["--only", "3", *arguments]) == 1
    saved = json.loads((tmp_path / "failures" / "3.json").read_text(encoding="utf-8"))
    assert [p["problem"] for p in saved["problems"]] == ["refused"] and saved["gmsh_problems"] == []
    # Gmsh meshes one of the two positions that failed here, so this mesher still has something to answer for.
    assert mesh_robustness.main(["--only", "2", *arguments, "--positions", "2"]) == 1
    assert json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))["failed_but_gmsh_meshes"] == [2]


@needs_magnetomesh
@needs_gmsh
def test_a_saved_failure_can_be_repeated(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    design = mesh_robustness.random_design(0, 0, "benchmark")
    saved = tmp_path / "0.json"
    saved.write_text(json.dumps({**design, "mesher": "magnetomesh", "angles": [0.0]}), encoding="utf-8")
    assert mesh_robustness.main(["--replay", str(saved)]) == 0
    assert capsys.readouterr().out.count("fine") == 2
