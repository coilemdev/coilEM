"""``coilem benchmark`` (#71): packaged data, published records, the match policy and the shareable report."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from backend import launcher, resources
from backend.benchmark_suite import cli, command, record
from backend.benchmark_suite.contract import DATA_ROOT, SPEC, read
from backend.benchmark_suite.physics import BUILD_INFO_KEY, physics_sources
from backend.benchmark_suite.references import load_suite
from backend.benchmark_suite.share import SHARE_DIR, SHARE_NAME, write_share_report
from backend.local_paths import LOCAL_PATH_PLACEHOLDER, contains_local_path, redact_local_paths
from tools.build_benchmark_record import main as build_record_main
from tools.build_benchmark_record import regrade

REPO_ROOT = Path(__file__).resolve().parents[1]
RECORDS = REPO_ROOT / "benchmarks/records-historical/v040"
LEGACY_SUITE = REPO_ROOT / "benchmarks/abcd-v1.4/benchmark_spec.json"
LEGACY_BUNDLE = REPO_ROOT / "benchmarks/reference-baselines/ipm-high-output-v3"
EVIDENCE = {
    "macos-arm64": REPO_ROOT / "benchmarks/macos-native-20261015-738d951",
    "windows-x86_64": REPO_ROOT / "benchmarks/windows-prius-requal-20261018",
}
MATCHING_PHYSICS = {"status": "MATCH", "files": 0, "differs": [], "unverified": []}
# Home-directory paths, joined at run time so this file passes the publication path check.
WINDOWS_HOME = "\\".join(("C:", "Users", "someone"))
LINUX_HOME = "/".join(("", "home", "someone"))
MAC_HOME = "/".join(("", "Users", "ana"))


# One case of each of the phases A-D, for the shareable report.
SHARED_CASES = (
    "spm_4p12s_simple__tight_airgap",
    "ipm_vshape_8p12s_thin_bridge_contract",
    "spm_8p24s_distributed_femm_validation",
    "spm_4p12s_small",
)


@pytest.fixture(scope="module")
def graded():
    return {key: regrade(read(path / "benchmark_summary.json"), suite=LEGACY_SUITE, bundle=LEGACY_BUNDLE)[0]
            for key, path in EVIDENCE.items()}


def test_frozen_archive_covers_everything_the_suite_registers() -> None:
    files = set(resources.benchmark_data_files(REPO_ROOT))
    spec = load_suite(SPEC)
    assert DATA_ROOT == REPO_ROOT and SPEC == REPO_ROOT / resources.BENCHMARK_SUITE_FILE
    assert {resources.BENCHMARK_SUITE_FILE, spec["golden"]} <= files
    for case in spec["cases"]:
        assert {job["fixture"] for job in case["jobs"]} <= files
        if case["phase"] == "D":
            assert case["protocol"] in files
    bundle = [path for path in files if path.startswith(resources.BENCHMARK_REFERENCE_BUNDLE_DIR)]
    manifest = read(REPO_ROOT / resources.BENCHMARK_REFERENCE_BUNDLE_DIR / "manifest.json")
    assert len(bundle) == 1 + len(manifest.get("review_artifacts", []))
    for component in manifest["components"]:
        child = read(REPO_ROOT / component["reference_bundle"] / "manifest.json")
        assert {f"{component['reference_bundle']}/{entry['file']}" for entry in child["records"].values()} <= files
    assert {f"{resources.BENCHMARK_RECORDS_DIR}/{key}.json" for key in EVIDENCE} <= files
    assert all((REPO_ROOT / path).is_file() for path in files)


def test_a_record_names_the_mesher_its_solves_used(graded) -> None:
    summary = copy.deepcopy(graded["windows-x86_64"])
    built = record.build_record(summary, source="run", physics_files={}, runtimes={})
    assert built["mesher"] == "gmsh"
    solves = [result["solve_metadata"] for row in summary["rows"] for result in row["measurements"].values()
              if "solve_metadata" in result]  # the six-step cases keep no solve metadata
    for metadata in solves:
        metadata["mesher"] = "magnetomesh"
    assert record.build_record(summary, source="run", physics_files={}, runtimes={})["mesher"] == "magnetomesh"
    solves[0]["mesher"] = "gmsh"
    with pytest.raises(ValueError, match="mixes meshers: gmsh, magnetomesh"):
        record.build_record(summary, source="run", physics_files={}, runtimes={})


@pytest.mark.parametrize("silent", ["one solve", "every solve", "no metadata left"])
def test_a_new_record_is_refused_when_a_solve_does_not_name_its_mesher(graded, silent) -> None:
    """A record without a mesher is read as Gmsh, so only one from before 0.8.0 may leave it out."""
    summary = copy.deepcopy(graded["windows-x86_64"])
    results = [result for row in summary["rows"] for result in row["measurements"].values() if "solve_metadata" in result]
    for result in results[:1] if silent == "one solve" else results:
        if silent == "no metadata left":
            del result["solve_metadata"]
        else:
            del result["solve_metadata"]["mesher"]
    with pytest.raises(ValueError, match="do not name their mesher"):
        record.build_record(summary, source="run", physics_files={}, runtimes={})
    old = record.build_record(summary, source="run", physics_files={}, runtimes={}, historical=True)
    assert old.get("mesher") == ("gmsh" if silent == "one solve" else None)


def test_a_new_record_from_a_report_names_its_mesher(tmp_path: Path, monkeypatch) -> None:
    from tools import build_benchmark_record as builder

    # The report is older than some of today's physics sources, and a new record needs them all.
    sources = list(read(RECORDS / "windows-x86_64.json")["physics_files"])
    monkeypatch.setattr(builder, "physics_sources", lambda _root: sources)
    out = tmp_path / "record.json"
    assert build_record_main([str(EVIDENCE["windows-x86_64"]), "--suite", str(LEGACY_SUITE), "--reference-bundle",
                              str(LEGACY_BUNDLE), "--out", str(out)]) == 0
    assert read(out)["mesher"] == "gmsh"


def test_legacy_dependency_identity_follows_the_mesher_that_will_run(monkeypatch):
    from backend.benchmark_suite import contract

    versions = {"gmsh": "4.15.2", "meshio": "5.3.5"}
    monkeypatch.setattr(contract.importlib.metadata, "version", versions.__getitem__)
    legacy = {"solve_params": {"mesher": "gmsh"}}
    native = {"solve_params": {"mesher": "magnetomesh"}}
    monkeypatch.delenv("COILEM_MESHER", raising=False)
    assert contract.mesh_dependencies([legacy]) == versions
    assert contract.mesh_dependencies([native]) == {}
    assert contract.mesh_dependencies([native, legacy]) == contract.mesh_dependencies(None) == versions
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    assert contract.mesh_dependencies([legacy]) == {}


def test_the_mesher_variable_does_not_change_a_runs_identity(monkeypatch, tmp_path: Path) -> None:
    """Benchmark 2.x clears it for its workers, which must still match the registered run."""
    from backend.benchmark_suite.contract import identity

    binary = tmp_path / "solver"
    binary.write_bytes(b"solver")
    monkeypatch.delenv("COILEM_MESHER", raising=False)
    native = [{"solve_params": {"mesher": "magnetomesh"}}]
    without = identity(binary, configs=native)
    assert set(without["dependencies"]) == {"numpy", "pydantic"}
    assert "solvers/magnetomesh/Cargo.lock" in without["source_files"]
    assert set(physics_sources(REPO_ROOT)) <= without["source_files"].keys()
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    assert identity(binary, configs=native) == without


def test_a_collection_that_does_not_name_its_designs_keeps_the_versions_of_gmsh(monkeypatch, tmp_path: Path) -> None:
    """The registered Prius jobs are meshed by Gmsh, and a release refuses their report without its version."""
    from backend.benchmark_suite import contract
    from tools.prius_benchmark_contract import capture_identity

    measured = {"gmsh": "4.15.2", "meshio": "5.3.5"}
    installed = contract.importlib.metadata.version
    monkeypatch.setattr(contract.importlib.metadata, "version", lambda name: measured.get(name) or installed(name))
    binary = tmp_path / "magneto2d"
    binary.write_bytes(b"solver")
    assert capture_identity(REPO_ROOT, binary)["dependencies"].items() >= measured.items()


@pytest.mark.parametrize("key", sorted(EVIDENCE))
def test_records_are_rebuilt_exactly_from_the_committed_evidence(key: str, tmp_path: Path) -> None:
    assert build_record_main([str(EVIDENCE[key]), "--historical-record", str(RECORDS / f"{key}.json"), "--out", str(tmp_path / "record.json")]) == 0
    assert (tmp_path / "record.json").read_text(encoding="utf-8") == (RECORDS / f"{key}.json").read_text(encoding="utf-8")
    published = read(RECORDS / f"{key}.json")
    assert published["platform"] == key
    assert published["measured_commit"] == read(EVIDENCE[key] / "benchmark_summary.json")["run"]["identity"]["commit"]
    if key == "windows-x86_64":
        assert set(published["physics_files"]) <= set(physics_sources(REPO_ROOT))
    else:
        assert len(published["physics_files"]) == 50
        assert not any(name.startswith("backend/reference_models/") for name in published["physics_files"])


def test_regrading_reproduces_the_published_windows_comparison(graded) -> None:
    published = {row["id"]: row for row in read(EVIDENCE["windows-x86_64"] / "benchmark_summary.json")["rows"]}
    for row in graded["windows-x86_64"]["rows"]:
        assert row["status"] == published[row["id"]]["status"]
        assert record.gate_statuses(row["evaluation"]) == record.gate_statuses(published[row["id"]]["evaluation"])


def test_protocol16_record_rebuild_keeps_all_registered_gates_and_original_identity(tmp_path):
    evidence = REPO_ROOT / "benchmarks/windows-v050-20261102-88aae101"
    suite = REPO_ROOT / "benchmarks/abcd-v1.6/benchmark_spec.json"
    bundle = evidence / "reference-bundle"
    summary = read(evidence / "comparison/report/benchmark_summary.json")
    graded, spec = regrade(summary, suite=suite, bundle=bundle)
    assert spec["protocol_version"] == "1.6.0"
    assert graded["run"]["identity"] == summary["run"]["identity"]
    assert [record.case_record(row) for row in graded["rows"]] == [record.case_record(row) for row in summary["rows"]]
    dq_rows = [row for row in graded["rows"] if "__dq_" in row["id"]]
    assert len(dq_rows) == 12
    assert all({"lambda_d", "lambda_q", "reference_dq_torque"} <= row["evaluation"]["gates"].keys() for row in dq_rows)
    expected = {row["id"]: row for row in summary["rows"]}
    for row in dq_rows:
        for metric in ("lambda_d_error_pct", "lambda_q_error_pct", "reference_dq_torque_error_pct"):
            # Trigonometric reductions may differ by a few ulps across platforms.
            # Verdicts, gate statuses and recorded native values stay exact above.
            assert row["evaluation"]["dq"][metric] == pytest.approx(
                expected[row["id"]]["evaluation"]["dq"][metric], rel=1e-12, abs=1e-12,
            )
    assert build_record_main([
        str(evidence / "comparison/report"), "--suite", str(suite),
        "--reference-bundle", str(bundle), "--historical-record", str(evidence / "windows-x86_64.json"),
        "--out", str(tmp_path / "record.json"),
    ]) == 0
    assert (tmp_path / "record.json").read_bytes() == (evidence / "windows-x86_64.json").read_bytes()
    assert read(bundle / "manifest.json")["validation_status"] == "REVIEW_REQUIRED"


def test_protocol16_regrade_cannot_drop_a_missing_dq_gate():
    evidence = REPO_ROOT / "benchmarks/windows-v050-20261102-88aae101"
    summary = read(evidence / "comparison/report/benchmark_summary.json")
    row = next(row for row in summary["rows"] if "__dq_" in row["id"])
    row["measurements"]["native"]["summary"]["dq_flux_linkage"] = None
    graded, _ = regrade(
        summary, suite=REPO_ROOT / "benchmarks/abcd-v1.6/benchmark_spec.json",
        bundle=evidence / "reference-bundle",
    )
    changed = next(result for result in graded["rows"] if result["id"] == row["id"])
    assert changed["status"] == "INCOMPLETE"
    assert changed["evaluation"]["gates"]["lambda_d"] == "MISSING"


def test_windows_requalification_preserves_previous_verdicts_gates_and_values() -> None:
    previous, _ = regrade(read(REPO_ROOT / "benchmarks/windows-v3-20261015-738d951/benchmark_summary.json"),
                          suite=LEGACY_SUITE, bundle=LEGACY_BUNDLE)
    assert read(RECORDS / "windows-x86_64.json")["cases"] == {
        row["id"]: record.case_record(row) for row in previous["rows"]
    }


@pytest.mark.parametrize("folder", ["windows-native-20261018-f390b25", "windows-prius-requal-20261018"])
def test_windows_requalification_publication_hashes_and_self_check(folder) -> None:
    evidence = REPO_ROOT / "benchmarks" / folder
    manifest = read(evidence / "artifact_manifest.json")
    published = {path.relative_to(evidence).as_posix(): path for path in evidence.rglob("*")
                 if path.is_file() and path.name != "artifact_manifest.json"}
    assert set(manifest) == set(published)
    for relative, path in published.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == manifest[relative], relative
        assert path.suffix != ".log" and "jobs" not in path.relative_to(evidence).parts
    pdf_name = "coilem_benchmark_report.pdf"
    original_pdf_sha = read(evidence / "raw-report-hashes.json")[pdf_name]
    assert {name: manifest[name] for name, path in published.items() if path.suffix == ".pdf"} == {
        pdf_name: original_pdf_sha,
    }
    pdf_publication = read(evidence / "pdf-publication.json")
    assert pdf_publication["original_pdf_sha256"] == pdf_publication["published_pdf_sha256"] == original_pdf_sha
    assert pdf_publication["byte_for_byte_unchanged"] and pdf_publication["pages"] == 64
    assert len(pdf_publication["relative_fixture_links"]) == 36
    assert all((evidence / link["target"]).is_file() for link in pdf_publication["relative_fixture_links"])
    assert read(evidence / "self-check-windows-x86_64.json")["cases"] == {
        row["id"]: record.case_record(row)
        for row in regrade(read(evidence / "benchmark_summary.json"), suite=LEGACY_SUITE, bundle=LEGACY_BUNDLE)[0]["rows"]
    }


def _missing_historical_packages():
    from importlib.metadata import PackageNotFoundError, version

    missing = []
    for name in ("gmsh", "meshio"):
        try:
            version(name)
        except PackageNotFoundError:
            missing.append(f"{name} version")
    return missing


def test_historical_macos_record_keeps_its_measured_physics_guard(graded, monkeypatch) -> None:
    monkeypatch.delenv("COILEM_MAGNETO2D_BINARY", raising=False)
    published = read(RECORDS / "macos-arm64.json")
    physics = record.check_physics(published)
    assert physics["status"] == "DIFFERS" and physics["files"] == 50
    assert "backend/gmsh_solver.py" in physics["differs"]
    assert physics["unverified"] == _missing_historical_packages()
    comparison = record.compare_run(graded["macos-arm64"]["rows"], published, physics=physics)
    assert comparison["matched"] == comparison["compared"] == 30
    assert comparison["status"] == "NOT_COMPARABLE"


@pytest.mark.parametrize(("run", "against"), [("macos-arm64", "windows-x86_64"), ("windows-x86_64", "macos-arm64")])
def test_each_platform_matches_the_other_platforms_record(graded, run: str, against: str) -> None:
    # The tolerances come from this spread, so it must stay inside them.
    comparison = record.compare_run(graded[run]["rows"], read(RECORDS / f"{against}.json"), physics=MATCHING_PHYSICS)
    assert comparison["status"] == "MATCH" and comparison["matched"] == comparison["compared"] == 30
    worst = max(abs(v["value"] - v["record"]) / v["tolerance"] for case in comparison["cases"].values() for v in case["values"].values())
    assert 0.3 < worst < 0.5


def test_match_policy_needs_identical_verdicts_and_gates_and_close_values(graded) -> None:
    published = read(RECORDS / "windows-x86_64.json")
    rows = {row["id"]: row for row in graded["windows-x86_64"]["rows"]}
    row = copy.deepcopy(rows["spm_8p12s_concentrated__baseline"])
    assert record.compare_case(row, published["cases"][row["id"]])["match"]

    summary = row["measurements"]["native"]["summary"]
    summary["avg_torque_Nm"] *= 1.004
    assert record.compare_case(row, published["cases"][row["id"]])["match"], "0.4% is inside the 0.5% torque tolerance"
    summary["avg_torque_Nm"] *= 1.004
    outcome = record.compare_case(row, published["cases"][row["id"]])
    assert not outcome["match"] and outcome["differences"][0].startswith("mean_torque_Nm")

    row = copy.deepcopy(rows["spm_8p12s_concentrated__baseline"])
    row["evaluation"]["gates"]["bemf_peak"] = "YELLOW"
    row["status"] = "YELLOW"
    differences = record.compare_case(row, published["cases"][row["id"]])["differences"]
    assert differences == ["verdict YELLOW, record PASS", "gate bemf_peak YELLOW, record PASS"]

    # No-load torque sits near zero, where the absolute floor applies.
    row = copy.deepcopy(rows["spm_4p12s_simple_noload__baseline"])
    row["measurements"]["native"]["summary"]["avg_torque_Nm"] += 0.0009
    assert record.compare_case(row, published["cases"][row["id"]])["match"]
    assert record.compare_case(row, None) == {"match": False, "differences": ["not in the record"], "values": {}}


def test_unsupported_and_failed_cases_must_match_too(graded) -> None:
    published = read(RECORDS / "windows-x86_64.json")
    prius = next(row for row in graded["windows-x86_64"]["rows"] if row["id"] == "ornl_prius_2004_ipm")
    assert record.compare_case(prius, published["cases"]["ornl_prius_2004_ipm"])["match"]
    errored = {**prius, "status": "ERROR", "evaluation": {"status": "ERROR", "gates": [], "errors": ["boom"]}}
    assert record.compare_case(errored, published["cases"]["ornl_prius_2004_ipm"])["differences"] == [
        "verdict ERROR, record UNSUPPORTED"
    ]


def test_physics_check_reads_this_checkout_and_names_a_change(monkeypatch) -> None:
    monkeypatch.delenv("COILEM_MAGNETO2D_BINARY", raising=False)
    published = read(RECORDS / "windows-x86_64.json")
    baseline = record.check_physics(published)
    assert baseline["files"] == len(published["physics_files"])
    actual = {**record.installed_physics_hashes()[0], **record.installed_physics_hashes()[1]}
    expected = sorted({path for path, digest in published["physics_files"].items() if actual.get(path) != digest}
                      | (set(actual) - set(published["physics_files"])))
    assert set(baseline["differs"]) == set(expected) and baseline["unverified"] == _missing_historical_packages()
    changed = copy.deepcopy(published)
    changed["physics_files"]["backend/torque_metrics.py"] = "0" * 64
    assert set(record.check_physics(changed)["differs"]) == set(expected) | {"backend/torque_metrics.py"}
    monkeypatch.setenv("COILEM_MAGNETO2D_BINARY", "/somewhere/magneto2d")
    unverified = record.check_physics(published)
    assert unverified["status"] != "MATCH" and "solvers/magneto2d/Cargo.lock" in unverified["unverified"]
    comparison = record.compare_run([], changed, physics=record.check_physics(changed))
    assert comparison["status"] == "NOT_COMPARABLE"


def test_installed_package_checks_the_solver_by_its_stamped_hashes(monkeypatch) -> None:
    monkeypatch.delenv("COILEM_MAGNETO2D_BINARY", raising=False)
    published = read(RECORDS / "windows-x86_64.json")
    stamped = {path: digest for path, digest in published["physics_files"].items() if path.startswith("solvers/")}
    monkeypatch.setattr(record, "CHECKOUT", None)
    monkeypatch.setattr(record, "stamped_build_info", lambda: {BUILD_INFO_KEY: stamped})
    with_stamp = record.check_physics(published)
    assert with_stamp["unverified"] == _missing_historical_packages(), "Stamped solver identity must be verified even if Python physics changed"
    assert not any(path.startswith("solvers/") for path in with_stamp["differs"])
    monkeypatch.setattr(record, "stamped_build_info", lambda: {BUILD_INFO_KEY: {**stamped, "solvers/magneto2d/src/new.rs": "1" * 64}})
    assert "solvers/magneto2d/src/new.rs" in record.check_physics(published)["differs"]
    monkeypatch.setattr(record, "stamped_build_info", lambda: None)
    assert record.check_physics(published)["status"] != "MATCH"
    assert record.check_physics(published)["unverified"]


def test_cogging_is_guarded_and_missing_or_changed_hashes_are_not_comparable(monkeypatch):
    monkeypatch.delenv("COILEM_MAGNETO2D_BINARY", raising=False)
    monkeypatch.delenv("COILEM_MAGNETOMESH_LIB", raising=False)
    hashes, solver = record.installed_physics_hashes()
    name = "backend/cogging.py"
    assert name in physics_sources(REPO_ROOT)
    assert hashes[name] == hashlib.sha256((REPO_ROOT / name).read_bytes()).hexdigest()
    synthetic = {"mesher": "magnetomesh", "physics_files": {**hashes, **solver},
                 "environment": {"dependencies": record.installed_physics_dependencies()}}
    assert record.check_physics(synthetic)["status"] == "MATCH"
    with monkeypatch.context() as override:
        override.setenv("COILEM_MAGNETOMESH_LIB", "/other/mesher")
        assert "solvers/magnetomesh/Cargo.lock" in record.check_physics(synthetic)["unverified"]
    missing = copy.deepcopy(synthetic)
    del missing["physics_files"][name]
    assert record.check_physics(missing)["differs"] == [name]
    changed = copy.deepcopy(synthetic)
    changed["physics_files"][name] = "0" * 64
    assert record.check_physics(changed)["differs"] == [name]
    # The old measured cohort stays incompatible; a later accepted collection
    # can match without rewriting that historical record's physics hashes.
    historical = read(REPO_ROOT / "benchmarks/records-historical/v050/windows-x86_64.json")
    assert name in record.check_physics(historical)["differs"]
    current = read(REPO_ROOT / "benchmarks/records/windows-x86_64.json")
    # Only this source: whether the whole live tree still matches the record is
    # the PR gate's question (tools.physics_impact), and a branch that changes
    # other physics must fail there, not here.
    assert name not in record.check_physics(current)["differs"]


@pytest.mark.parametrize(
    ("system", "machine", "key", "cross"),
    [
        ("Darwin", "arm64", "macos-arm64", False),
        ("Windows", "AMD64", "windows-x86_64", False),
        ("Linux", "x86_64", "windows-x86_64", True),
        ("Linux", "aarch64", "macos-arm64", True),
        ("Linux", "riscv64", None, False),
    ],
)
def test_each_platform_selects_its_record_or_the_closest(system, machine, key, cross) -> None:
    selected, cross_platform = record.select_record(record.load_records(), record.platform_key(system, machine))
    assert (selected["platform"] if selected else None, cross_platform) == (key, cross)


def test_platform_key_survives_an_environment_without_the_processor_variable(monkeypatch) -> None:
    # Windows Python 3.11 reads platform.machine() from PROCESSOR_ARCHITECTURE; a minimal
    # environment, like the wheel acceptance test's, leaves it empty.
    from backend.benchmark_suite import contract

    monkeypatch.setattr(contract.platform, "machine", lambda: "")
    monkeypatch.setattr(contract.sysconfig, "get_platform", lambda: "win-amd64")
    monkeypatch.setattr(record.platform, "system", lambda: "Windows")
    assert contract.machine_name() == "amd64"
    assert record.platform_key() == "windows-x86_64"


def test_the_tier_options_exclude_each_other_and_a_budget_is_positive(capsys) -> None:
    for arguments in (["--smoke", "--quick"], ["--quick", "--budget", "5"], ["--budget", "0"]):
        with pytest.raises(SystemExit):
            command.main([*arguments, "--list"])
    assert "--budget needs a positive number of minutes" in capsys.readouterr().err


def test_help_describes_the_tiers(capsys) -> None:
    with pytest.raises(SystemExit) as stopped:
        command.main(["--help"])
    assert stopped.value.code == 0
    text = " ".join(capsys.readouterr().out.split())
    assert "--smoke" in text and "up to 5% of the full run time" in text and "up to 25% of the full run time" in text


def test_developer_runner_preserves_the_selected_case_order() -> None:
    selected = [{"id": name} for name in "abcd"]
    assert [case["id"] for case in cli.solve_sequence(selected, ["c", "a"])] == ["c", "a", "b", "d"]
    assert cli.solve_sequence(selected) == selected


def test_launcher_runs_the_benchmark_subcommand(monkeypatch) -> None:
    received = []
    monkeypatch.setattr(command, "main", lambda argv: received.append(argv) or 7)
    assert launcher.main(["benchmark", "--quick", "--list"]) == 7
    assert received == [["--quick", "--list"]]


def test_resume_needs_the_run_folder(capsys) -> None:
    with pytest.raises(SystemExit):
        command.main(["--resume"])
    assert "--resume needs --out" in capsys.readouterr().err


def test_shareable_report_removes_local_paths(graded, tmp_path: Path) -> None:
    summary = copy.deepcopy(graded["macos-arm64"])
    summary["rows"] = [row for row in summary["rows"] if row["id"] in SHARED_CASES]
    output = tmp_path / "run"
    summary["rows"][0] = {
        **summary["rows"][0],
        "status": "ERROR",
        "evaluation": {"status": "ERROR", "gates": [], "errors": [
            f"Disk full writing {output}/jobs/x/native-runtime/solve_cache",
            WINDOWS_HOME + "\\coilem-benchmark\\jobs\\x failed",
            LINUX_HOME + "/cache/mesh.msh missing",
        ]},
    }
    published = read(RECORDS / "macos-arm64.json")
    comparison = record.compare_run(summary["rows"], published, physics=MATCHING_PHYSICS)
    selection = {"phases": list("ABCD"), "tier": "quick", "budget_min": None, "case_ids": list(SHARED_CASES)}
    markdown = write_share_report(output, summary, comparison, selection=selection).read_text(encoding="utf-8")
    payload = json.loads((output / SHARE_DIR / f"{SHARE_NAME}.json").read_text(encoding="utf-8"))
    text = json.dumps(payload)
    for content in (markdown, *[str(error) for error in payload["cases"][0]["errors"]]):
        assert not contains_local_path(content)
    assert str(output) not in markdown and str(output) not in text and str(Path.home()) not in markdown
    assert payload["cases"][0]["errors"][0] == f"Disk full writing {LOCAL_PATH_PLACEHOLDER}/jobs/x/native-runtime/solve_cache"
    assert "## Record match: DIFFERS" in markdown and "3 of 4 cases match" in markdown
    assert "original checkout for replay" in markdown and "coilem benchmark --" not in markdown
    assert payload["record_match"]["record"]["measured_commit"].startswith("738d951")


def test_publication_check_and_shareable_report_use_one_set_of_path_rules() -> None:
    spec = importlib.util.spec_from_file_location("verify_snapshot_under_test", REPO_ROOT / "tools/verify_snapshot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    from backend import local_paths

    assert [p.pattern for p in module.ABSOLUTE_USER_PATH_PATTERNS] == [p.pattern for p in local_paths.ABSOLUTE_USER_PATH_PATTERNS]
    assert redact_local_paths(f"see {MAC_HOME}/coilem-out/report.md now") == f"see {LOCAL_PATH_PLACEHOLDER} now"
    assert redact_local_paths(WINDOWS_HOME + "\\out\\a.json failed") == f"{LOCAL_PATH_PLACEHOLDER} failed"
    assert redact_local_paths("D:\\runs\\x\\a.json", known=["D:\\runs\\x"]) == f"{LOCAL_PATH_PLACEHOLDER}\\a.json"


def test_physics_check_names_a_changed_or_unrecorded_mesher_version(monkeypatch) -> None:
    published = read(RECORDS / "windows-x86_64.json")
    measured = published["environment"]["dependencies"]
    monkeypatch.setattr(record, "installed_physics_dependencies", lambda names: {"gmsh": measured["gmsh"], "meshio": measured["meshio"]})
    baseline = record.check_physics(published)
    assert not any("record measured" in item or item.endswith(" version") for item in baseline["differs"] + baseline["unverified"])

    monkeypatch.setattr(record, "installed_physics_dependencies", lambda names: {"gmsh": "9.9.9", "meshio": measured["meshio"]})
    bumped = record.check_physics(published)
    assert f"gmsh 9.9.9 (record measured {measured['gmsh']})" in bumped["differs"] and bumped["status"] == "DIFFERS"

    monkeypatch.setattr(record, "installed_physics_dependencies", lambda names: {"gmsh": None, "meshio": measured["meshio"]})
    assert "gmsh version" in record.check_physics(published)["unverified"]

    undated = copy.deepcopy(published)
    del undated["environment"]["dependencies"]["meshio"]
    monkeypatch.setattr(record, "installed_physics_dependencies", lambda names: dict(measured, gmsh=measured["gmsh"]))
    assert "meshio version" in record.check_physics(undated)["unverified"]


def test_the_lock_pins_are_read_per_physics_dependency() -> None:
    from backend.benchmark_suite.physics import LEGACY_MESH_DEPENDENCIES, PHYSICS_DEPENDENCIES, pinned_dependencies

    assert not {"gmsh", "meshio"}.intersection(PHYSICS_DEPENDENCIES)
    text = "# comment\nGmsh==4.15.2  # mesher\nmeshio==5.3.5; python_version < '3.15'\nmeshio==5.4.0; python_version >= '3.15'\nnumpy==2.4.6\n"
    assert pinned_dependencies(text) == {}
    assert pinned_dependencies(text, LEGACY_MESH_DEPENDENCIES) == {"gmsh": ("4.15.2",), "meshio": ("5.3.5", "5.4.0")}
    assert pinned_dependencies("", LEGACY_MESH_DEPENDENCIES) == {"gmsh": (), "meshio": ()}
