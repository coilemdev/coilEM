"""Runtime files in an installed package: layout, resolution order and build identity."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from backend import __version__, resources
from backend import magneto2d_adapter as adapter

# Imported here because it finds the checkout's files on import, and the installed fixture hides the checkout.
from backend.benchmark_suite.contract import SPEC
from backend.material_contract import M350_50A_SPEC, load_electrical_steel_curve
from tools.release import private_evidence

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = {entry["path"]: entry for entry in json.loads((REPO_ROOT / "snapshot-manifest.json").read_text())["files"]}


def test_packaged_files_cover_every_runtime_schema_and_the_frozen_curve() -> None:
    schemas = {f"schemas/v1/{path.name}" for path in (REPO_ROOT / "schemas" / "v1").glob("*.json")}
    assert set(resources.PACKAGED_DATA_FILES) == schemas | {
        M350_50A_SPEC.relative_path, "benchmarks/thermal-v0.6/map-interpolation-gates.json",
        "benchmarks/thermal-v0.6/conduction-gates.json",
        "benchmarks/thermal-v0.6/bench-gate.json",
        "benchmarks/thermal-v0.6/analytical-fixtures.json",
        "benchmarks/thermal-v0.6/path-audit-fixtures.json",
    }
    assert M350_50A_SPEC.sha256 == MANIFEST[M350_50A_SPEC.relative_path]["sha256"]
    assert M350_50A_SPEC.sha256 == "d6096df7cc7103e8b9fc77407b1750e8ddf9f5d0cd1fdf8ad748d9febf896c3d"
    pyproject = (REPO_ROOT / "pyproject.toml").read_text()
    for relative in resources.PACKAGE_DATA_FILES:
        assert Path(relative).parent.relative_to("backend").as_posix() + "/*.json" in pyproject


def test_no_packaged_file_is_private_benchmark_evidence() -> None:
    packaged = (*resources.PACKAGED_DATA_FILES, *resources.PACKAGE_DATA_FILES, *resources.grid_data_files(REPO_ROOT))
    assert private_evidence.private_paths(packaged) == []
    # The runtime registrations the thermal preview needs are public definitions.
    thermal = [relative for relative in resources.PACKAGED_DATA_FILES if relative.startswith("benchmarks/")]
    assert thermal and all(private_evidence.is_public_definition(relative) for relative in thermal)


def test_checkout_reads_repository_files() -> None:
    assert resources.source_checkout_root() == REPO_ROOT
    assert Path(str(resources.data_file(M350_50A_SPEC.relative_path))) == REPO_ROOT / M350_50A_SPEC.relative_path
    assert resources.stamped_build_info() is None
    assert resources.build_identity() == {"installation": "source"}


def test_analytical_suite_runs_from_installed_resources_without_the_private_records(installed: Path) -> None:
    from backend.benchmark_suite import thermal_analytical

    # build_py copies Python modules before staging data. Supply those files
    # for the suite's source-identity reads in this simulated installed layout.
    for relative in thermal_analytical.SOURCES:
        target = installed / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / "backend" / relative, target)
    assert resources.source_checkout_root() is None
    assert str(resources.data_file(thermal_analytical.REGISTRATION)).startswith(str(installed))
    assert len(thermal_analytical.registration()["cases"]) == 23
    result = thermal_analytical.run_suite(["copper_two_separate_temperatures"])
    assert result["status"] == "PASS" and result["selection"] == "subset"
    assert thermal_analytical.run_suite(["layered_combined"])["status"] == "PASS"
    # The stored analytical records are private evidence: never packaged.
    for record in ("analytical-results.json", "analytical-surface-mean-results.json"):
        with pytest.raises(FileNotFoundError, match="missing from this installation"):
            resources.data_file(f"benchmarks/thermal-v0.6/{record}")


def test_packaged_reference_assets_are_the_same_fixed_model(installed: Path) -> None:
    from backend.reference_models import prius

    for filename in ("pyleecan_prius_2004.json", "pyleecan_prius_2004_config.json"):
        assert (installed / "reference_models" / filename).read_bytes() == (REPO_ROOT / "backend/reference_models" / filename).read_bytes()
    geometry = json.loads((installed / "reference_models/pyleecan_prius_2004.json").read_text(encoding="utf-8"))
    config = json.loads((installed / "reference_models/pyleecan_prius_2004_config.json").read_text(encoding="utf-8"))
    assert geometry["source_machine_sha256"] == prius.source()["source_machine_sha256"]
    assert config == prius.fixture()
    from backend.reference_models import prius_gen4

    for filename in ("prius_gen4_energies_2024.json", "prius_gen4_energies_2024_config.json"):
        assert (installed / "reference_models" / filename).read_bytes() == (REPO_ROOT / "backend/reference_models" / filename).read_bytes()
    # The drawing travels with its citation and licence.
    assert prius_gen4.source()["source"]["license"] == "CC BY 4.0"
    assert json.loads((installed / "reference_models/prius_gen4_energies_2024_config.json").read_text(encoding="utf-8")) == prius_gen4.fixture()


def test_prebuilt_artifacts_need_their_sidecars(tmp_path: Path, monkeypatch) -> None:
    bundle = tmp_path / "ui"
    bundle.mkdir()
    (bundle / "index.html").write_text("<!doctype html>")
    monkeypatch.setenv("COILEM_BUILD_UI_DIST", str(bundle))
    with pytest.raises(SystemExit, match="ui.build.json is missing"):
        _load_setup()._ui_bundle()
    binary = tmp_path / "magneto2d"
    binary.write_bytes(b"binary")
    monkeypatch.setenv("COILEM_BUILD_MAGNETO2D_BINARY", str(binary))
    with pytest.raises(SystemExit, match="magneto2d.licenses.txt is missing"):
        _load_setup()._magneto2d_binary()


def _install_backend_at(monkeypatch, package: Path) -> None:
    """Resolve ``backend`` package resources from ``package``; other packages are unaffected."""

    original = resources.resources.files
    monkeypatch.setattr(resources.resources, "files", lambda name: package if name == "backend" else original(name))


def _load_setup():
    spec = importlib.util.spec_from_file_location("coilem_setup", REPO_ROOT / "setup.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def installed(tmp_path: Path, monkeypatch, request) -> Path:
    """Stage a package from release artifacts as a wheel build does, then
    resolve files as if installed there."""

    bundle = tmp_path / "artifacts" / "ui"
    (bundle / "assets").mkdir(parents=True)
    (bundle / "index.html").write_text("<!doctype html>")
    (bundle / "assets" / "index-AbCd1234.js").write_text("export {};")
    (bundle.parent / "ui.build.json").write_text(json.dumps({"toolchain": {"node": "v24.1.0", "npm": "11.3.0"}}))
    binary = tmp_path / "artifacts" / "magneto2d" / "magneto2d"
    binary.parent.mkdir()
    binary.write_bytes(b"\x7fELF not really")
    (binary.parent / "magneto2d.licenses.txt").write_text("Third-party licenses for the Magneto2D executable\n")
    record = {"magneto2d_version": "0.3.3", "target": "aarch64-apple-darwin", "toolchain": {"rustc": "rustc 1.94.0", "cargo": "cargo 1.94.0"}}
    (binary.parent / "magneto2d.build.json").write_text(json.dumps(record))
    monkeypatch.setenv("COILEM_BUILD_UI_DIST", str(bundle))
    monkeypatch.setenv("COILEM_BUILD_MAGNETO2D_BINARY", str(binary))
    monkeypatch.setenv("COILEM_BUILD_COMMIT", "1" * 40)
    package = tmp_path / "site-packages" / "backend"
    package.mkdir(parents=True)
    shutil.copyfile(REPO_ROOT / "backend" / "__init__.py", package / "__init__.py")
    # setuptools' build_py copies package data before the runtime staging hook.
    for relative in resources.PACKAGE_DATA_FILES:
        target = package / Path(relative).relative_to("backend")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / relative, target)
    _load_setup().stage_runtime_files(package, getattr(request, "param", "0.2.1"))
    for name in ("COILEM_BUILD_UI_DIST", "COILEM_BUILD_MAGNETO2D_BINARY", "COILEM_BUILD_COMMIT", "COILEM_MAGNETO2D_BINARY"):
        monkeypatch.delenv(name, raising=False)
    _install_backend_at(monkeypatch, package)
    monkeypatch.setattr(resources, "source_checkout_root", lambda: None)
    return package


@pytest.mark.parametrize("installed", ["0.2.1", "0.2.1.dev17"], indirect=True)
def test_packaged_backend_has_the_distribution_version(installed: Path) -> None:
    spec = importlib.util.spec_from_file_location("packaged_backend_version", installed / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    build = json.loads((installed / "_build_info.json").read_text())
    assert module.__version__ == build["application_version"]
    assert (REPO_ROOT / "backend" / "__init__.py").read_text().endswith(f'__version__ = "{__version__}"\n')


def test_installed_package_resolves_every_runtime_file(installed: Path) -> None:
    for relative in resources.PACKAGED_DATA_FILES:
        assert (installed / "_data" / relative).read_bytes() == (REPO_ROOT / relative).read_bytes()
    staged = [path.relative_to(installed / "_data").as_posix() for path in (installed / "_data").rglob("*") if path.is_file()]
    assert staged and private_evidence.private_paths(staged) == []
    curve = load_electrical_steel_curve("M350-50A")
    assert curve.sha256 == M350_50A_SPEC.sha256
    assert Path(str(curve.path)) == installed / "_data" / M350_50A_SPEC.relative_path
    assert resources.read_data_json("schemas/v1/magnetostatic_problem.schema.json")["type"] == "object"
    assert resources.ui_bundle_root() == installed / "_ui"
    executable = installed / "_bin" / adapter.MAGNETO2D_EXECUTABLE_NAME
    assert adapter.ensure_magneto2d_binary() == executable
    if os.name != "nt":
        assert os.access(executable, os.X_OK)


def test_installed_grid_reproduces_every_pinned_request_without_reference_bundles(installed, monkeypatch):
    from backend.benchmark_suite import grid, references

    data = installed / resources.PACKAGED_DATA_DIR
    assert not (data / "benchmarks/reference-baselines").exists()
    assert not (data / resources.BENCHMARK_SECTOR_SUITE_FILE).exists()
    source = grid.cells(references.load_suite(SPEC))
    monkeypatch.setattr(references, "DATA_ROOT", data)
    packaged = grid.cells(references.load_suite(data / resources.BENCHMARK_SUITE_FILE), data)
    assert len(packaged) == 124 and packaged == source


def test_build_identity_is_stamped_and_env_still_overrides(installed: Path, monkeypatch) -> None:
    info = json.loads((installed / "_build_info.json").read_text())
    assert info["application_version"] == "0.2.1"
    assert info["application_commit"] == "1" * 40
    assert len(info["magneto2d_sha256"]) == len(info["ui_bundle_sha256"]) == 64
    assert (info["magneto2d_version"], info["magneto2d_target"]) == ("0.3.3", "aarch64-apple-darwin")
    assert info["toolchain"] == {"rustc": "rustc 1.94.0", "cargo": "cargo 1.94.0", "node": "v24.1.0", "npm": "11.3.0"}
    assert (installed / "_licenses" / "magneto2d-rust-crates.txt").read_text().startswith("Third-party licenses")
    assert resources.build_identity() == {"installation": "package", **{field: info[field] for field in resources.BUILD_IDENTITY_FIELDS}}
    assert resources.application_commit() == "1" * 40
    monkeypatch.setenv("COILEM_BUILD_COMMIT", "2" * 40)
    assert resources.application_commit() == "2" * 40


def test_binary_override_comes_first(installed: Path, monkeypatch, tmp_path: Path) -> None:
    override = tmp_path / "custom-magneto2d"
    override.write_bytes(b"binary")
    monkeypatch.setenv("COILEM_MAGNETO2D_BINARY", str(override))
    assert adapter.ensure_magneto2d_binary() == override.resolve()
    monkeypatch.setenv("COILEM_MAGNETO2D_BINARY", str(tmp_path / "missing"))
    with pytest.raises(adapter.Magneto2DExecutionError, match="COILEM_MAGNETO2D_BINARY"):
        adapter.ensure_magneto2d_binary()


def test_installation_without_packaged_files_fails_clearly(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("COILEM_MAGNETO2D_BINARY", raising=False)
    _install_backend_at(monkeypatch, tmp_path)
    monkeypatch.setattr(resources, "source_checkout_root", lambda: None)
    monkeypatch.setattr(adapter, "MAGNETO2D_MANIFEST", tmp_path / "Cargo.toml")
    with pytest.raises(FileNotFoundError, match="missing from this installation"):
        resources.data_file(M350_50A_SPEC.relative_path)
    with pytest.raises(adapter.Magneto2DExecutionError, match="does not include the Magneto2D solver"):
        adapter.ensure_magneto2d_binary()
    assert resources.ui_bundle_root() is None


def test_build_rejects_data_that_differs_from_the_snapshot_manifest(monkeypatch, tmp_path: Path) -> None:
    setup_module = _load_setup()
    shutil.copy(REPO_ROOT / "snapshot-manifest.json", tmp_path / "snapshot-manifest.json")
    for relative in (*resources.PACKAGED_DATA_FILES, *resources.PACKAGE_DATA_FILES, *resources.benchmark_data_files(REPO_ROOT),
                     resources.BENCHMARK_DATA_PIN_FILE):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / relative, tmp_path / relative)
    monkeypatch.setattr(setup_module, "ROOT", tmp_path)
    setup_module._check_packaged_sources()
    with (tmp_path / M350_50A_SPEC.relative_path).open("a") as curve:
        curve.write("# edited\n")
    with pytest.raises(SystemExit, match="M350-50A.csv differs from its snapshot-manifest.json entry"):
        setup_module._check_packaged_sources()


def test_build_refuses_to_package_private_benchmark_evidence(monkeypatch) -> None:
    setup_module = _load_setup()
    leaked = "benchmarks/thermal-v0.6/spm_8p12s_concentrated-native.json"
    monkeypatch.setattr(setup_module.resources, "PACKAGED_DATA_FILES", (*setup_module.resources.PACKAGED_DATA_FILES, leaked))
    with pytest.raises(SystemExit, match="spm_8p12s_concentrated-native.json is private benchmark evidence"):
        setup_module._check_packaged_sources()


def test_health_run_provenance_and_report_carry_the_build(installed: Path, monkeypatch, tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from backend.public_main import create_app
    from backend.public_report import _build_rows
    from backend.solve_workspace import SolveWorkspace

    stamped = json.loads((installed / "_build_info.json").read_text())
    health = TestClient(create_app(), base_url="http://127.0.0.1").get("/health").json()
    assert health["build"]["installation"] == "package"
    assert health["build"]["magneto2d_sha256"] == stamped["magneto2d_sha256"]

    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path / "user-data"))
    config = json.loads((REPO_ROOT / "tests/fixtures/spm_4p12s_simple.json").read_text())
    writer = SolveWorkspace().begin_run(project_name="provenance", config=config, submitted_request={"config": config})
    provenance = json.loads((writer.partial_path / "manifest.json").read_text())["provenance"]
    assert provenance["build"] == health["build"]
    writer.fail(error_code="SOLVE_FAILED", message="test")

    labels = [label for label, _ in _build_rows(provenance["build"])]
    assert labels == ["Magneto2D build", "Magneto2D binary SHA-256", "UI bundle SHA-256"]
    assert _build_rows({"installation": "source"}) == []


def test_packaged_path_audit_runs_and_native_acceptance_is_not_compared(installed: Path):
    from backend.benchmark_suite import thermal_path_audit
    from backend.public_routes import thermal

    for relative in thermal_path_audit.SOURCES:
        target = installed / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / 'backend' / relative, target)
    assert thermal_path_audit.run_suite()['status'] == 'PASS'
    for record in ('path-audit-results.json', 'path-audit-recomputed.json', 'rotor-heat-recomputed.json',
                   'spm_8p12s_concentrated-native.json', 'ipm_flat_8p12s_fsae-native.json'):
        with pytest.raises(FileNotFoundError, match='missing from this installation'):
            resources.data_file(f'benchmarks/thermal-v0.6/{record}')
    # Without the native comparison bundles an installed rating reports its interpolation check as NOT_COMPARED.
    assert thermal._acceptance(object()) is None


def test_a_checkout_reports_its_own_commit(tmp_path: Path) -> None:
    """#371: the snapshot's commit is not renewed by every commit, so it named an older tree."""

    recorded = "a" * 40
    # Gmsh shortens the native PATH on Windows, where a bare "git" is then not found.
    executable = shutil.which("git") or "git"
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "snapshot-manifest.json").write_text(json.dumps({"source_commit": recorded}), encoding="utf-8")

    def git(where: Path, *arguments: str) -> str:
        identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false"]
        return subprocess.run([executable, "-C", str(where), *identity, *arguments], capture_output=True, check=True, text=True).stdout.strip()

    # A published source tree, also when it is unpacked inside another repository.
    assert resources.source_checkout_commit(tree) == recorded
    git(tmp_path, "init", "-q")
    git(tmp_path, "commit", "-q", "--allow-empty", "-m", "outer")
    assert resources.source_checkout_commit(tree) == recorded
    # A repository of its own, before and after its first commit, and a worktree of it.
    git(tree, "init", "-q")
    assert resources.source_checkout_commit(tree) == recorded
    git(tree, "add", ".")
    git(tree, "commit", "-q", "-m", "inner")
    head = git(tree, "rev-parse", "HEAD")
    assert resources.source_checkout_commit(tree) == head != recorded
    git(tree, "worktree", "add", "-q", str(tmp_path / "side"))
    assert resources.source_checkout_commit(tmp_path / "side") == head
