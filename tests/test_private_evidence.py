"""The declared private benchmark evidence: what it covers, and that the A-F record stays public."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend import resources
from tools import verify_snapshot
from tools.release import private_evidence

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_every_file_under_an_evidence_root_is_classified() -> None:
    present = [path.relative_to(REPO_ROOT).as_posix() for root in private_evidence.EVIDENCE_ROOTS
               for path in (REPO_ROOT / root).rglob("*") if path.is_file() and path.name != ".DS_Store"]
    assert present
    assert private_evidence.unclassified(present) == []


def test_generated_records_are_private_and_their_definitions_public() -> None:
    for path in (
        "benchmarks/g-v2.0/RESULTS.md",
        "benchmarks/g-v2.0/results/coilem.json",
        "benchmarks/g-v2.0/references/femm-rotor/inner_spm_loaded.json",
        "benchmarks/g-v2.0/references/femm-stator-copper-20261117/manifest.json",
        "benchmarks/h-v1.0/RESULTS.md",
        "benchmarks/h-v1.0/references/femm5/outrunner_14p12s__still_air__in_plane.json",
        "benchmarks/thermal-v0.6/analytical-results.json",
        "benchmarks/thermal-v0.6/analytical-metrics.csv",
        "benchmarks/thermal-v0.6/spm_8p12s_concentrated-native.json",
        "benchmarks/thermal-v0.6/ipm_flat_8p12s_fsae-native.json",
        "benchmarks/thermal-v0.6/rotor-heat-recomputed.json",
        "benchmarks/thermal-v0.6/femm/spm_concentrated_iron.json",
        "benchmarks/thermal-v0.6/screenshots/thermal-results.png",
        "benchmarks/thermal-v0.6/PUBLISHED_PRIUS_RESULTS.md",
        "benchmarks/thermal-v0.6/THERMAL_PATH_AUDIT.md",
        "benchmarks/g-v2.0/MEASURED_CLAIMS.md",
        "benchmarks/h-v1.0/MEASURED_CLAIMS.md",
        "benchmarks/thermal-v0.6/MEASURED_CLAIMS.md",
        "tests/private_records/test_phase_g_records.py",
        "tests/private_records/known_disclosures.txt",
        "docs/hardware-validation/odrive-n5065/README.md",
        "docs/hardware-validation/odrive-n5065/request.json",
        "docs/hardware-validation/odrive-n5065/target-torque.json",
        "docs/hardware-validation/odrive-n5065/first-comparison/comparison.json",
        "docs/hardware-validation/odrive-n5065/first-comparison/steel-sensitivity.json",
        "docs/hardware-validation/odrive-n5065/scripts/odrive_n5065_comparison.py",
        "docs/hardware-validation/odrive-n5065/scripts/odrive_n5065_request.py",
        "benchmarks/geometry-renewal-proofs/cogging-refined-20261110/v-angle-cap-geometry-after.json",
    ):
        assert private_evidence.is_private(path), path
        assert not private_evidence.is_public_definition(path), path
    for path in (
        "benchmarks/g-v2.0/README.md",
        "benchmarks/g-v2.0/benchmark_spec.json",
        "benchmarks/g-v2.0/fixtures/loss_inner_spm_loaded_1500rpm.json",
        "benchmarks/g-v2.0/femm-requests/inner_spm_loaded.json",
        "benchmarks/h-v1.0/fixtures/outrunner_14p12s.json",
        "benchmarks/thermal-v0.6/map-interpolation-gates.json",
        "benchmarks/thermal-v0.6/bench-gate.json",
        "benchmarks/thermal-v0.6/analytical-fixtures.json",
        "benchmarks/thermal-v0.6/ANALYTICAL_PROTOCOL.md",
        "benchmarks/thermal-v0.6/published/ornl-tm-2005-33.json",
        "benchmarks/shapes-v1.0/spec.json",
        "benchmarks/shapes-v1.0/bread-loaf/I1.coilem",
    ):
        assert private_evidence.is_public_definition(path), path
        assert not private_evidence.is_private(path), path
    # The shape suite's replay inputs are named one by one: a new design or a result is unclassified.
    for path in ("benchmarks/shapes-v1.0/bread-loaf/I7.coilem", "benchmarks/shapes-v1.0/results.json",
                 "benchmarks/shapes-v1.0/bread-loaf/I1.json"):
        assert private_evidence.unclassified([path]) == [path]
    # One segment per star: a deeper file is not silently covered by a top-level pattern.
    assert private_evidence.unclassified(["benchmarks/thermal-v0.6/extra/a-results.json"]) == ["benchmarks/thermal-v0.6/extra/a-results.json"]
    assert private_evidence.is_private("benchmarks\\h-v1.0\\results\\coilem.json")


def test_only_the_declared_evidence_roots_can_hold_private_files() -> None:
    # Widening this is a deliberate decision: nothing else in the public tree may ever be filtered.
    assert private_evidence.is_private("benchmarks/private-runs/example/record.json")
    for suffix in ("0.6.1/macos-arm64.json", "0.6.1/windows.pdf", "0.6.1/changes.md", "baseline.json"):
        name = f"benchmarks/fixture-results/{suffix}"
        assert private_evidence.is_private(name)
        assert not private_evidence.is_public_definition(name)
    assert private_evidence.EVIDENCE_ROOTS == (
        "benchmarks/fixture-results", "benchmarks/private-runs",
        "benchmarks/g-v2.0", "benchmarks/h-v1.0", "benchmarks/thermal-v0.6", "tests/private_records",
        "docs/hardware-validation/odrive-n5065", "benchmarks/geometry-renewal-proofs", "benchmarks/shapes-v1.0",
        "docs/benchmarks/0.6.1", "docs/benchmarks/0.7.0", "docs/benchmarks/README.md")
    # The hardware comparisons already on public main stay public.
    for path in ("tests/test_loss_phase_g.py", "tests/_private_evidence.py", "tests/private_records_other/test_a.py",
                 "tests/fixtures/private_records/a.json", "tools/release/disclosure_fingerprints.json",
                 "tools/release/disclosures.py", "docs/RELEASING.md", "MATERIALS.md",
                 "docs/hardware-validation/honda-accord-2005/README.md",
                 "docs/hardware-validation/ornl-prius-2004/README.md",
                 "docs/hardware-validation/odrive-n5065-other/README.md",
                 "tools/rotor_default_geometry_proof.py",
                 "benchmarks/reference-baselines/cogging-refined-20261110/geometry-renewals.json"):
        assert not private_evidence.is_private(path), path
        assert not private_evidence.in_evidence_root(path), path
    # Every file a private record test needs to run beside it is private with it.
    assert private_evidence.unclassified(["tests/private_records/data/case.json", "tests/private_records/conftest.py"]) == []


def test_only_the_reviewed_windows_report_is_public_for_061() -> None:
    root = "docs/benchmarks/0.6.1/"
    assert private_evidence.is_public_definition(root + "README.md")
    for extension, digest in {
        "json": "a338e0b0a32b59b8bd622c2924918cbbe47ad76f922e88e6cf8aa42b618ae981",
        "md": "1445508c35527539066a8ca9696c4c44080c9a2c9578c4efde780c7378fe6fcb",
        "pdf": "4e4ec647bcf14fdf11835289c75a8b7ad941bfa9144e32bc0c7443c0fb9d2635",
    }.items():
        path = root + "windows-x86_64." + extension
        assert private_evidence.is_public_definition(path)
        assert hashlib.sha256((REPO_ROOT / path).read_bytes()).hexdigest() == digest
    for name in ("macos-arm64.json", "comparison.md", "raw/windows-x86_64.json", "windows-x86_64.csv"):
        assert private_evidence.unclassified([root + name]) == [root + name]


def test_only_the_reviewed_reports_are_public_for_070() -> None:
    root = "docs/benchmarks/0.7.0/"
    assert private_evidence.is_public_definition(root + "README.md")
    for name, digest in {
        "macos-arm64.json": "c141e913e088ea571835660e9c6f7a3b359a2cf55ae24d4dcc0197768225224f",
        "macos-arm64.md": "1611119e8b2219c10107f8512fa8364ebafc4294758ffe8443c2db6dd99e1e78",
        "macos-arm64.pdf": "6a7fd0879d60f4cbf3e63ce3e46f0cfc0cf959471498036377de34a0b3458e49",
        "windows-x86_64.json": "0b0bca47cea4e19ace670dbbc3e03022b55549d777b0ce93b51f7aed52047cb3",
        "windows-x86_64.md": "46b693a5e56e9ad9227cfd04e99672152e2ec2df0772f1a0216693d4134f2df2",
        "windows-x86_64.pdf": "5f0f639bebdb942c5c0cd732237a3f7c61b1d8c095d16f36af8faa6af7ba4ecc",
    }.items():
        path = root + name
        assert private_evidence.is_public_definition(path)
        assert hashlib.sha256((REPO_ROOT / path).read_bytes()).hexdigest() == digest
    for name in ("linux-x86_64.json", "comparison.md", "raw/windows-x86_64.json", "windows-x86_64.csv", "grid_run.json"):
        assert private_evidence.unclassified([root + name]) == [root + name]


def test_the_public_ci_gate_accepts_every_benchmark_file_changed_since_the_frozen_record() -> None:
    """The check of ci.yml's ``qualification evidence required`` job, on what a public export would hold.

    A benchmark folder added without a classification passes every private check and
    fails that job in the public repository, so it is caught here first.
    """
    workflow = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    script = workflow[workflow.index("Check the frozen public A-F records and package inputs"):]
    script = script[:script.index("\n          PY\n")]
    frozen = re.search(r'frozen = "([0-9a-f]{40})"', script).group(1)
    git = shutil.which("git")
    if git is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("needs the git history")
    if subprocess.run([git, "-C", str(REPO_ROOT), "cat-file", "-e", frozen + "^{commit}"],
                      capture_output=True, check=False).returncode:
        pytest.skip("the frozen public record's commit is not in this checkout")
    changed = subprocess.check_output(
        [git, "-C", str(REPO_ROOT), "diff", "--name-only", "--no-renames", frozen, "--",
         "benchmarks", "docs/benchmarks", "docs/qualification"], text=True).splitlines()
    allowed = set(resources.benchmark_data_files(REPO_ROOT)) | set(re.findall(r'"(benchmarks/[^"]+\.md)"', script))
    # The export leaves private evidence out, so the public job never sees it.
    unexpected = sorted(path for path in set(changed) - allowed
                        if not private_evidence.is_public_definition(path) and not private_evidence.is_private(path))
    assert unexpected == [], "classify these in tools/release/private_evidence.py: " + ", ".join(unexpected)


def test_the_public_a_to_f_record_and_its_qualification_evidence_are_never_private() -> None:
    manifest = json.loads((REPO_ROOT / "snapshot-manifest.json").read_text(encoding="utf-8"))
    outside = [entry["path"] for entry in manifest["files"] if not private_evidence.in_evidence_root(entry["path"])]
    assert outside and private_evidence.private_paths(outside) == []
    frozen = resources.benchmark_data_files(REPO_ROOT)
    assert any(path.startswith("benchmarks/records/") for path in frozen)
    assert private_evidence.private_paths(frozen) == []
    for path in ("benchmarks/qualification-5e6fab283d16/macos-arm64/report/benchmark_results.csv",
                 "benchmarks/records/macos-arm64.json", "benchmarks/README.md"):
        assert not private_evidence.is_private(path)


def test_geometry_renewal_proofs_stay_out_of_the_reference_bundles() -> None:
    """Public CI ("qualification evidence required") refuses a new file beside the frozen A-F
    records unless ``coilem benchmark`` reads it. A renewal's proof records therefore live in the
    private proofs folder, and the renewal names each of them by its hash."""

    frozen = set(resources.benchmark_data_files(REPO_ROOT))
    proofs = REPO_ROOT / "benchmarks/geometry-renewal-proofs"
    records = sorted((REPO_ROOT / "benchmarks").rglob(resources.GEOMETRY_RENEWALS_FILE))
    assert records
    for record in records:
        beside = {path.relative_to(REPO_ROOT).as_posix() for path in record.parent.iterdir()
                  if path.is_file() and path.name not in ("README.md", ".DS_Store")}
        assert sorted(beside - frozen) == [], "a proof record belongs in benchmarks/geometry-renewal-proofs"
        if not proofs.is_dir():  # a public tree: the proof records are kept in the private repository
            continue
        named = {name: digest for entry in json.loads(record.read_text(encoding="utf-8"))["renewals"]
                 for name, digest in entry.get("evidence_sha256", {}).items()}
        present = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                   for path in (proofs / record.parent.name).glob("*.json")}
        assert present and present.items() <= named.items()


def test_the_public_tree_snapshot_check_refuses_private_evidence() -> None:
    manifest = {"public_patches": [{"path": "benchmarks/g-v2.0/RESULTS.md"}, {"path": "docs/VALIDATION.md"}]}
    paths = {"benchmarks/h-v1.0/results/coilem.json", "benchmarks/h-v1.0/README.md", "README.md"}
    assert verify_snapshot.public_tree_failures(paths, manifest) == [
        "private benchmark evidence in a public tree: benchmarks/h-v1.0/results/coilem.json",
        "private benchmark evidence named in public_patches: benchmarks/g-v2.0/RESULTS.md",
    ]
    assert verify_snapshot.public_tree_failures({"benchmarks/h-v1.0/README.md"}, {"public_patches": []}) == []


def test_the_phase_runners_say_the_stored_records_are_private_when_absent(tmp_path, monkeypatch, capsys) -> None:
    from tools import run_phase_g, run_phase_h

    monkeypatch.setattr(run_phase_g, "ROOT", tmp_path)
    assert run_phase_g.main(["--check"]) == 0
    assert "kept in the private repository" in capsys.readouterr().out
    assert run_phase_g.main(["--regrade"]) == 1
    assert "nothing to regrade" in capsys.readouterr().out
    assert not any(tmp_path.iterdir())

    monkeypatch.setattr(run_phase_h, "ROOT", tmp_path)
    monkeypatch.setattr("sys.argv", ["run_phase_h", "--check"])
    assert run_phase_h.main() == 0
    assert "kept in the private repository" in capsys.readouterr().out
    assert not any(tmp_path.iterdir())
