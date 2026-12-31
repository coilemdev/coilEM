"""Fixture results: coilEM's own values on the benchmark motors, and nothing that compares them."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from backend.benchmark_suite.physics import PHYSICS_DEPENDENCIES, physics_sources
from tools.release import fixture_results as fr

REPO_ROOT = Path(__file__).resolve().parents[1]
COMMIT = "a" * 40
SUITE = {"protocol_version": "1.10.0", "cases": [{"id": "spm_a"}, {"id": "spm_a__cogging"}, {"id": "bldc_d"}, {"id": "prius"}]}


def _native(torque: float, *, dq: bool = False) -> dict:
    summary = {"avg_torque_Nm": torque, "back_emf_fundamental_V": 16.0, "cogging": {"peak_to_peak_Nm": 0.9, "first_harmonic_Nm": 0.13}}
    if dq:
        summary["dq_flux_linkage"] = {"lambda_d_Wb": 0.018, "lambda_q_Wb": 0.0028}
    return {"summary": summary, "back_emf_waveform": {"phase_a_V": [0.0, 23.6, -23.7]},
            "solve_metadata": {"solver_name": "magneto2d-rust-0.6.0", "mesh_element_count": 82938}}


def _summary(root: Path) -> dict:
    spec = root / fr.SUITE
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text(json.dumps(SUITE), encoding="utf-8")
    stage = {"solver_name": "magneto2d-rust-0.6.0", "mesh_element_count": 27080, "torque_Nm": [14.0, 15.0]}
    jobs = [
        {"case_id": case, "stage": stage_name, "status": "COMPLETE",
         "started_at": "2026-12-16T22:00:00+00:00", "completed_at": "2026-12-16T22:00:30+00:00"}
        for case, stage_name in (("spm_a", "native"), ("spm_a__cogging", "native"), ("bldc_d", "native-standard"),
                                 ("bldc_d", "native-fine"), ("bldc_d", "analytical"))
    ]
    return {
        "schema": "coilem.benchmark_summary/v1",
        "run": {
            "status": "COMPLETE", "smoke": False, "started_at": "2026-12-16T22:00:00+00:00",
            "completed_at": "2026-12-16T23:00:00+00:00", "jobs": jobs,
            "selection": {"smoke": False, "spec_sha256": hashlib.sha256(spec.read_bytes()).hexdigest()},
            "identity": {
                "installation": "source", "commit": COMMIT, "dirty": False, "platform": "macOS-27.2-arm64-arm-64bit",
                "machine": "arm64", "python": "3.12.13", "dependencies": {"gmsh": "4.15.2", "meshio": "5.3.5"},
                "harness_version": "1.12.0", "protocol_version": "1.10.0", "source_files": {},
            },
        },
        "rows": [
            {"id": "spm_a", "phase": "A", "fixture": "benchmarks/x/spm_a.json", "status": "PASS",
             "evaluation": {"status": "PASS", "gates": {"mean_torque": "PASS"}, "reference_average_Nm": 2.2},
             "reference": {"summary": {"avg_torque_Nm": 2.2}}, "measurements": {"native": _native(2.2085)}},
            {"id": "spm_a__cogging", "phase": "E", "fixture": "benchmarks/x/spm_a__cogging.json", "status": "FAIL",
             "evaluation": {"status": "FAIL"}, "measurements": {"native": _native(0.0)}},
            {"id": "bldc_d", "phase": "D", "fixture": "benchmarks/x/bldc_d.json", "status": "PASS",
             "evaluation": {"status": "PASS"},
             "measurements": {"native-standard": stage, "native-fine": {**stage, "torque_Nm": [14.0, 14.5, 15.0, 15.5]},
                              "analytical": {**stage, "torque_Nm": [99.0]}}},
            {"id": "prius", "phase": "C", "fixture": "benchmarks/x/prius.json", "status": "UNSUPPORTED",
             "evaluation": {"status": "UNSUPPORTED", "reason": "Outside the supported rotor types."}, "measurements": {}},
        ],
    }


def _build(tmp_path: Path, summary: dict | None = None) -> dict:
    return fr.build(summary or _summary(tmp_path), root=tmp_path, physics_files={"backend/geometry.py": "b" * 64},
                    version="0.6.1")


def test_build_keeps_coilems_values_and_drops_every_reference_and_verdict(tmp_path: Path) -> None:
    results = _build(tmp_path)

    assert results["platform"] == "macos-arm64"
    assert results["solver"] == "magneto2d-rust-0.6.0"
    cases = results["cases"]
    assert cases["spm_a"]["values"] == {"mean_torque_Nm": 2.2085, "back_emf_fundamental_V": 16.0, "back_emf_peak_V": 23.7}
    assert cases["spm_a"]["mesh_elements"] == {"native": 82938}
    assert cases["spm_a"]["runtime_s"] == 30.0
    # A case whose reference comparison failed is published as solved, without the verdict.
    assert cases["spm_a__cogging"]["status"] == "COMPLETE"
    assert cases["spm_a__cogging"]["values"] == {"cogging_peak_to_peak_Nm": 0.9, "cogging_first_harmonic_Nm": 0.13}
    # Six-step: coilEM's two angle grids only, not the analytical stage.
    assert cases["bldc_d"]["values"] == {"native-fine.mean_torque_Nm": 14.75, "native-standard.mean_torque_Nm": 14.5}
    assert cases["bldc_d"]["runtime_s"] == 60.0
    assert cases["prius"] == {"phase": "C", "fixture": "benchmarks/x/prius.json", "status": "UNSUPPORTED",
                              "reason": "Outside the supported rotor types."}
    text = json.dumps(results).lower()
    for word in ("pass", "fail", "verdict", "gate", "reference_", "delta"):
        assert word not in text


def test_dq_cases_carry_flux_linkage(tmp_path: Path) -> None:
    summary = _summary(tmp_path)
    summary["rows"][0]["id"] = "spm_a__dq_I20_g30"
    summary["rows"][0]["measurements"]["native"] = _native(1.92, dq=True)
    SUITE_DQ = {**SUITE, "cases": [{"id": "spm_a__dq_I20_g30"}, *SUITE["cases"][1:]]}
    (tmp_path / fr.SUITE).write_text(json.dumps(SUITE_DQ), encoding="utf-8")
    summary["run"]["selection"]["spec_sha256"] = hashlib.sha256((tmp_path / fr.SUITE).read_bytes()).hexdigest()

    values = _build(tmp_path, summary)["cases"]["spm_a__dq_I20_g30"]["values"]

    assert values["lambda_d_Wb"] == 0.018 and values["lambda_q_Wb"] == 0.0028


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda s: s["run"].update(smoke=True), "complete run"),
        (lambda s: s["run"].update(status="COMPLETE_WITH_ERRORS"), "complete run"),
        (lambda s: s["run"]["identity"].update(dirty=True), "clean"),
        (lambda s: s["run"]["identity"].update(installation="wheel"), "source checkout"),
        (lambda s: s["run"]["selection"].update(spec_sha256="0" * 64), "suite"),
        (lambda s: s["rows"].pop(), "registered cases"),
        (lambda s: s["rows"][0].update(status="ERROR"), "not solved"),
    ],
)
def test_build_refuses_a_run_that_cannot_be_published(tmp_path: Path, change, message: str) -> None:
    summary = _summary(tmp_path)
    change(summary)
    with pytest.raises(fr.FixtureResultsError, match=message):
        _build(tmp_path, summary)


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r.update(verdict="PASS"),
        lambda r: r["cases"]["spm_a"]["values"].update(reference_mean_torque_Nm=2.2),
        lambda r: r["cases"]["spm_a"]["values"].update(mean_torque_delta_pct=0.1),
        lambda r: r["cases"]["spm_a"].update(status="PASS"),
        lambda r: r["cases"]["spm_a"].update(gates={"mean_torque": "PASS"}),
        lambda r: r["cases"]["spm_a"]["mesh_elements"].update({"femm-standard": 1000}),
        lambda r: r["cases"]["bldc_d"]["values"].update({"analytical.mean_torque_Nm": 1.0}),
        lambda r: r["cases"]["prius"].update(values={"mean_torque_Nm": 1.0}),
        lambda r: r["cases"]["spm_a"]["values"].update(mean_torque_Nm=float("nan")),
        lambda r: r["cases"]["spm_a"].update(fixture="benchmarks/../../outside/fixture.json"),
    ],
)
def test_validate_refuses_anything_beyond_coilems_own_values(tmp_path: Path, change) -> None:
    results = _build(tmp_path)
    changed = copy.deepcopy(results)
    change(changed)
    with pytest.raises(fr.FixtureResultsError):
        fr.validate(changed)


def test_check_accepts_generated_files_and_refuses_edits_and_strays(tmp_path: Path) -> None:
    results = _build(tmp_path)
    target = fr.write(results, tmp_path)
    (tmp_path / fr.FOLDER / "README.md").write_text("# Fixture results\n", encoding="utf-8")
    assert fr.check(tmp_path) == []

    markdown = target.with_suffix(".md")
    markdown.write_text(markdown.read_text(encoding="utf-8") + "\nFEMM agrees within 1%.\n", encoding="utf-8")
    assert any("Markdown" in problem for problem in fr.check(tmp_path))
    markdown.write_text(fr.render(results), encoding="utf-8")

    (tmp_path / fr.FOLDER / "0.6.1" / "comparison.csv").write_text("case,femm\n", encoding="utf-8")
    assert any("comparison.csv" in problem for problem in fr.check(tmp_path))
    (tmp_path / fr.FOLDER / "0.6.1" / "comparison.csv").unlink()

    moved = tmp_path / fr.FOLDER / "0.6.2" / "macos-arm64.json"
    moved.parent.mkdir()
    moved.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
    moved.with_suffix(".md").write_text(markdown.read_text(encoding="utf-8"), encoding="utf-8")
    assert any("coilem_version is not 0.6.2" in problem for problem in fr.check(tmp_path))


def test_markdown_states_what_the_results_are_and_lists_each_phase(tmp_path: Path) -> None:
    text = fr.render(_build(tmp_path))

    assert fr.NOTE in text
    assert "## A: Surface magnets, inner rotor" in text
    assert "| `spm_a` | 2.2085 | 16 | 23.7 | 82,938 | 30 |" in text
    assert "Mean torque, standard angle grid (N·m) | Mean torque, fine angle grid (N·m)" in text
    assert "- `prius`: Outside the supported rotor types." in text


def _release_results(tmp_path: Path) -> tuple[Path, dict]:
    pins = fr.locked_versions(REPO_ROOT)
    results = _build(tmp_path)
    results["physics_files"] = {path: hashlib.sha256((REPO_ROOT / path).read_bytes()).hexdigest()
                                for path in physics_sources(REPO_ROOT)}
    results["environment"]["dependencies"] = {name: sorted(pins[name])[0] for name in PHYSICS_DEPENDENCIES}
    folder = tmp_path / "published"
    (folder / "0.6.1").mkdir(parents=True)
    return folder, results


def test_old_fixture_results_need_both_measured_packages_after_removal_from_installer(tmp_path, monkeypatch):
    folder, results = _release_results(tmp_path)
    monkeypatch.setattr(fr, "locked_versions", lambda root: {})
    path = folder / "0.6.1" / "macos-arm64.json"
    deps = results["environment"]["dependencies"] = {"gmsh": "4.15.2", "meshio": "5.3.5"}
    path.write_text(json.dumps(results), encoding="utf-8")
    assert fr._release_problems(folder, "0.6.1", REPO_ROOT) == []
    del deps["gmsh"]
    deps["meshio"] = "5.4.0"
    path.write_text(json.dumps(results), encoding="utf-8")
    problems = fr._release_problems(folder, "0.6.1", REPO_ROOT)
    assert any("gmsh None, expected 4.15.2" in problem for problem in problems)
    assert any("meshio 5.4.0, expected 5.3.5" in problem for problem in problems)


def test_release_check_requires_results_that_measured_this_checkouts_physics(tmp_path: Path) -> None:
    folder, results = _release_results(tmp_path)
    assert fr._release_problems(folder, "0.6.1", REPO_ROOT) == ["benchmarks/fixture-results/0.6.1: no fixture results for this release"]

    path = folder / "0.6.1" / "macos-arm64.json"
    path.write_text(json.dumps(results), encoding="utf-8")
    assert fr._release_problems(folder, "0.6.1", REPO_ROOT) == []

    first = next(iter(results["physics_files"]))
    changed = copy.deepcopy(results)
    changed["physics_files"][first] = "0" * 64
    changed["environment"]["dependencies"]["gmsh"] = "0.0.1"
    path.write_text(json.dumps(changed), encoding="utf-8")
    problems = fr._release_problems(folder, "0.6.1", REPO_ROOT)
    assert any(first in problem for problem in problems)
    assert any("gmsh 0.0.1" in problem for problem in problems)


def test_published_fixture_results_pass_the_check() -> None:
    assert fr.check(REPO_ROOT) == []
