"""Locate runtime files in an installed package or a source checkout.

A wheel carries everything the runtime reads inside the ``backend`` package:
repository data files under ``_data/``, the built UI under ``_ui/``, the
Magneto2D executable under ``_bin/`` and the stamped ``_build_info.json``.
``setup.py`` copies them in at build time. A source checkout, including an
editable install, reads the same files from the repository instead.

This module uses only the standard library: ``setup.py`` loads it by path to
share the packaged-file list and the build-identity derivation.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from collections.abc import Iterable
from functools import reduce
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Any

PACKAGED_DATA_DIR = "_data"
PACKAGED_UI_DIR = "_ui"
PACKAGED_BIN_DIR = "_bin"
PACKAGED_LICENSES_DIR = "_licenses"
MAGNETO2D_LICENSES_FILE = "magneto2d-rust-crates.txt"
BUILD_INFO_FILE = "_build_info.json"
SOURCE_UI_DIR = "frontend/dist-public-boundary"

# Repository files outside ``backend/`` that the runtime reads. The build copies
# each one into ``backend/_data/<same relative path>`` after checking its bytes
# against ``snapshot-manifest.json``. Thermal gates and fixtures only: measured
# thermal records and native comparison bundles are private evidence
# (tools/release/private_evidence.py) and never go into a wheel, so an installed
# thermal rating reports its native interpolation check as NOT_COMPARED.
PACKAGED_DATA_FILES = (
    "benchmarks/thermal-v0.6/map-interpolation-gates.json",
    "benchmarks/thermal-v0.6/conduction-gates.json",
    "benchmarks/thermal-v0.6/bench-gate.json",
    "benchmarks/thermal-v0.6/analytical-fixtures.json",
    "benchmarks/thermal-v0.6/path-audit-fixtures.json",
    "materials/electrical-steel/M350-50A.csv",
    "schemas/v1/field_solution_report.schema.json",
    "schemas/v1/halbach_array_config.schema.json",
    "schemas/v1/halbach_solution_report.schema.json",
    "schemas/v1/linear_halbach_array_config.schema.json",
    "schemas/v1/linear_halbach_solution_report.schema.json",
    "schemas/v1/magnetostatic_problem.schema.json",
)
# Data files that already live inside the package; declared as package data.
PACKAGE_DATA_FILES = (
    "backend/elmer/profiles/v1.json",
    "backend/mesh_profiles/gmsh_profiles.json",
    "backend/reference_models/pyleecan_prius_2004.json",
    "backend/reference_models/pyleecan_prius_2004_config.json",
    "backend/reference_models/lrk_12s14p_source.json",
    "backend/reference_models/lrk_12s14p_config.json",
    "backend/reference_models/prius_gen4_energies_2024.json",
    "backend/reference_models/prius_gen4_energies_2024_config.json",
)
# Benchmark 2.0 builds its cells from the registered motor inputs. The archived
# reference bundles and sector jobs remain available to source-only review tools.
BENCHMARK_SUITE_FILE = "benchmarks/af-v1.10/benchmark_spec.json"
# The same cases solved as one repeating sector (protocol 1.11.0), graded against the same references.
BENCHMARK_SECTOR_SUITE_FILE = "benchmarks/af-v1.11-sector/benchmark_spec.json"
BENCHMARK_REFERENCE_BUNDLE_DIR = "benchmarks/reference-baselines/protocol110-combined-20261110"
# Beside a reviewed geometry review: renewals that accept changed sources whose geometry is unchanged.
GEOMETRY_RENEWALS_FILE = "geometry-renewals.json"
BENCHMARK_RECORDS_DIR = "benchmarks/records"
# The last public A-F platform records measured 5e6fab283d16. New release
# evidence is retained privately. A package may only carry these exact records.
FROZEN_PUBLIC_PLATFORMS = ("windows-x86_64", "macos-arm64")
# The checksum of the benchmark data that a package may carry, with the reason for its last change.
# It has a file of its own because it changes with every reviewed renewal, and a change of this
# module also builds and tests the package on every platform. Only a source checkout reads it.
BENCHMARK_DATA_PIN_FILE = "backend/benchmark_data.sha256"


def package_resource(*parts: str) -> Traversable:
    """Return a file or directory inside the installed ``backend`` package."""

    return reduce(lambda node, part: node / part, parts, resources.files("backend"))


def source_checkout_root() -> Path | None:
    """Return the repository root when ``backend`` is imported from a checkout."""

    root = Path(__file__).resolve().parents[1]
    markers = (
        root / "pyproject.toml",
        root / "snapshot-manifest.json",
        root / "solvers" / "magneto2d" / "Cargo.toml",
    )
    return root if all(marker.is_file() for marker in markers) else None


def data_file(relative_path: str) -> Traversable:
    """Return a repository data file such as ``schemas/v1/<name>.json``."""

    packaged = package_resource(PACKAGED_DATA_DIR, *relative_path.split("/"))
    if packaged.is_file():
        return packaged
    root = source_checkout_root()
    if root is not None and (root / relative_path).is_file():
        return root / relative_path
    raise FileNotFoundError(f"coilEM data file {relative_path} is missing from this installation")


def benchmark_data_pin(root: Path) -> str:
    """The reviewed checksum in ``BENCHMARK_DATA_PIN_FILE``: its one line that is no comment."""

    lines = (root / BENCHMARK_DATA_PIN_FILE).read_text(encoding="utf-8").splitlines()
    (pin,) = (line.strip() for line in lines if line.strip() and not line.startswith("#"))
    return pin


def benchmark_data_files(root: Path) -> tuple[str, ...]:
    """Complete frozen source archive, including the historical reference evidence."""

    files = set()

    def read(relative):
        path = (root / relative).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError("Benchmark package resource escapes the checkout")
        files.add(relative)
        return json.loads(path.read_text(encoding="utf-8"))

    def suite(relative):
        if relative in files:
            return
        spec = read(relative)
        files.add(spec["golden"])
        for change in spec.get("reference_compatibility", {}).values():
            if isinstance(change, dict) and change.get("measured_suite"):
                suite(change["measured_suite"])
        for case in spec["cases"]:
            files.update(job["fixture"] for job in case["jobs"])
            if case.get("protocol"):
                files.add(case["protocol"])
            if case.get("hardware_reference"):
                files.add(case["hardware_reference"]["file"])
        for component in spec.get("components", []):
            suite(component["suite"])
            bundle(component["reference_bundle"])

    def bundle(relative):
        if relative + "/manifest.json" in files:
            return
        manifest = read(relative + "/manifest.json")
        if manifest.get("schema") != "coilem.combined_reference_bundle/v1":
            files.update(f"{relative}/{entry['file']}" for entry in manifest["records"].values())
        files.update(f"{relative}/{entry['file']}" for entry in manifest.get("review_artifacts", []))
        if manifest.get("review"):
            review = read(relative + "/" + manifest["review"]["file"])
            files.update(review.get("evidence_files", {}))
            if review.get("source_policy"):
                policy = read(review["source_policy"]["file"])
                files.add(policy["evidence"]["inherited_lrk"])
            if review.get("current_geometry_review"):
                geometry = read(relative + "/" + review["current_geometry_review"]["file"])
                files.update(geometry["current_sources"])
                if (root / relative / GEOMETRY_RENEWALS_FILE).is_file():
                    read(relative + "/" + GEOMETRY_RENEWALS_FILE)

    suite(BENCHMARK_SUITE_FILE)
    suite(BENCHMARK_SECTOR_SUITE_FILE)
    bundle(BENCHMARK_REFERENCE_BUNDLE_DIR)
    files.update(f"{BENCHMARK_RECORDS_DIR}/{platform}.json" for platform in FROZEN_PUBLIC_PLATFORMS)
    # Pin the complete package data list and its bytes, including the sector
    # requests. Geometry source code is shipped separately and checked against
    # the historical physics by the runtime qualification check.
    package_data = hashlib.sha256()
    geometry_sources = {"backend/geometry_drawer.py", "backend/geometry_ir.py", "backend/models/config.py"}
    for name in sorted(files - geometry_sources):
        package_data.update(name.encode("utf-8") + b"\0" + hashlib.sha256((root / name).read_bytes()).digest())
    if package_data.hexdigest() != benchmark_data_pin(root):
        raise ValueError("Package benchmark data differ from the frozen public A-F registration")
    return tuple(sorted(files))


def grid_data_files(root: Path) -> tuple[str, ...]:
    """Wheel inputs for Benchmark 2.0, all drawn from the verified frozen registration.

    The loader compares every job to its registered component before selecting
    the grid fixtures. Platform records supply timing and the historical source
    guard used by the app. No reference bundle is needed for either operation.
    """
    frozen = set(benchmark_data_files(root))
    files = {f"{BENCHMARK_RECORDS_DIR}/{platform}.json" for platform in FROZEN_PUBLIC_PLATFORMS}

    def add_inputs(relative):
        if relative not in frozen:
            raise ValueError(f"Unregistered benchmark spec: {relative}")
        spec = json.loads((root / relative).read_text(encoding="utf-8"))
        files.add(relative)
        files.update(job["fixture"] for case in spec["cases"] for job in case["jobs"])
        return spec

    for component in add_inputs(BENCHMARK_SUITE_FILE)["components"]:
        add_inputs(component["suite"])
    if not files <= frozen:
        raise ValueError("Unregistered benchmark grid input")
    return tuple(sorted(files))


def read_data_json(relative_path: str) -> Any:
    return json.loads(data_file(relative_path).read_text(encoding="utf-8"))


def packaged_file_path(*parts: str) -> Path | None:
    """Return a real filesystem path for a packaged file, when it exists.

    Executables and served files need an OS path. Packages installed from a
    wheel always provide one; a zip import does not, and is treated as absent.
    """

    resource = package_resource(*parts)
    return resource if isinstance(resource, Path) and resource.is_file() else None


def ui_bundle_root() -> Path | None:
    """Return the built UI: the packaged copy, else a source-checkout build."""

    index = packaged_file_path(PACKAGED_UI_DIR, "index.html")
    if index is not None:
        return index.parent
    root = source_checkout_root()
    if root is not None and (root / SOURCE_UI_DIR / "index.html").is_file():
        return root / SOURCE_UI_DIR
    return None


def stamped_build_info() -> dict[str, Any] | None:
    """Return the build identity stamped into an installed package, if any."""

    resource = package_resource(BUILD_INFO_FILE)
    try:
        payload = json.loads(resource.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


BUILD_IDENTITY_FIELDS = (
    "application_version",
    "application_commit",
    "magneto2d_version",
    "magneto2d_target",
    "magneto2d_sha256",
    "ui_bundle_sha256",
    "toolchain",
)


def bundle_sha256(files: Iterable[tuple[str, bytes]]) -> str:
    """Hash a file tree from ``(relative POSIX path, content)`` pairs.

    The build info's ``ui_bundle_sha256``. Files are ordered by their path
    string, so every OS agrees: Windows orders ``Path`` objects without case.
    """

    lines = "".join(f"{path} {hashlib.sha256(data).hexdigest()}\n" for path, data in sorted(files))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def directory_sha256(root: Path) -> str:
    return bundle_sha256((path.relative_to(root).as_posix(), path.read_bytes()) for path in root.rglob("*") if path.is_file())


def build_identity() -> dict[str, Any]:
    """What this installation runs: an installed package's stamped build, or a source checkout."""

    stamped = stamped_build_info()
    if stamped is None:
        return {"installation": "source"}
    return {"installation": "package", **{field: stamped.get(field) for field in BUILD_IDENTITY_FIELDS}}


def source_checkout_commit(root: Path) -> str:
    """The commit of a source tree: a Git checkout's own HEAD, else what its published snapshot records.

    The snapshot's ``source_commit`` is not renewed by every commit, so in a checkout it named an
    older tree (#371). ``.git`` is a file in a worktree. A tree unpacked inside another repository
    has none of its own and must not report that repository's commit.
    """

    if (root / ".git").exists():
        commit = _git_head(root)
        if commit is not None:
            return commit
    try:
        snapshot_commit = json.loads((root / "snapshot-manifest.json").read_text(encoding="utf-8")).get("source_commit")
    except (OSError, json.JSONDecodeError):
        snapshot_commit = None
    if isinstance(snapshot_commit, str) and re.fullmatch(r"[0-9a-f]{40}", snapshot_commit):
        return snapshot_commit
    return _git_head(root) or "unknown"


def _git_head(root: Path) -> str | None:
    try:
        # Resolve through Python's PATH, even if the native Windows search
        # path has changed since Python started.
        completed = subprocess.run(
            [shutil.which("git") or "git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            check=False,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.strip() or None if completed.returncode == 0 else None


def application_commit() -> str:
    """``COILEM_BUILD_COMMIT``, else the stamped build identity, else the checkout's."""

    configured = os.environ.get("COILEM_BUILD_COMMIT")
    if configured:
        return configured.strip()
    stamped = stamped_build_info()
    if stamped is not None and isinstance(stamped.get("application_commit"), str):
        return stamped["application_commit"]
    root = source_checkout_root()
    return source_checkout_commit(root) if root is not None else "unknown"
