"""Input integrity, runtime provenance and process-safe resumable output."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sysconfig
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from backend.benchmark_suite import HARNESS_VERSION, PROTOCOL_VERSION, SUPPORTED_PROTOCOL_VERSIONS
from backend.benchmark_suite.physics import LEGACY_MESH_DEPENDENCIES, PHYSICS_DATA_SOURCES, PHYSICS_DEPENDENCIES, mesh_sources
from backend.resources import (
    BENCHMARK_REFERENCE_BUNDLE_DIR,
    BENCHMARK_SECTOR_SUITE_FILE,
    BENCHMARK_SUITE_FILE,
    BUILD_INFO_FILE,
    PACKAGED_DATA_DIR,
    application_commit,
    source_checkout_root,
)

# The directory holding the ``backend`` package: the repository in a source
# checkout, ``site-packages`` in an installed package. Provenance hashes files
# relative to it, so both layouts name them alike.
ROOT = Path(__file__).resolve().parents[2]
CHECKOUT = source_checkout_root()


def _data_root():
    """Where the registered suite lives: the wheel's packaged copy, else the checkout."""

    packaged = ROOT / "backend" / PACKAGED_DATA_DIR
    if (packaged / BENCHMARK_SUITE_FILE).is_file():
        return packaged
    return CHECKOUT if CHECKOUT is not None else packaged


DATA_ROOT = _data_root()
SPEC = DATA_ROOT / BENCHMARK_SUITE_FILE
SECTOR_SPEC = DATA_ROOT / BENCHMARK_SECTOR_SUITE_FILE
DEFAULT_BUNDLE = DATA_ROOT / BENCHMARK_REFERENCE_BUNDLE_DIR
# Native solver isolation can change process PATH. Provenance calls must use the
# Git executable/environment resolved before that scope, without changing solve options.
_GIT_EXECUTABLE = shutil.which("git")
_GIT_ENV = dict(os.environ)


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def read(path):
    def reject(value):
        raise ValueError(f"Non-finite JSON number: {value}")

    return json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=reject)


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    temp.replace(path)


def checked_path(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Input path escapes its bundle")
    return path


def checked_json(root, relative, expected_sha):
    path = checked_path(root, relative)
    if sha(path) != expected_sha:
        raise ValueError(f"Input SHA-256 mismatch: {relative}")
    return read(path)


def machine_name():
    """The processor architecture, even where ``platform.machine()`` is empty.

    Windows Python 3.11 and older read it from PROCESSOR_ARCHITECTURE, which a
    minimal environment may lack; the interpreter's build platform names it.
    """

    return platform.machine() or sysconfig.get_platform().rsplit("-", 1)[-1]


def git(*args):
    if not _GIT_EXECUTABLE:
        raise ValueError("Git is required to register candidate provenance")
    return subprocess.check_output([_GIT_EXECUTABLE, "-C", str(ROOT), *args], env=_GIT_ENV, text=True).strip()


def source_files():
    """Hash the sources a run executes, including uncommitted code when explicitly allowed.

    A checkout adds the solver sources it builds Magneto2D from; an installed
    package adds its stamped build identity, which records them (#71).
    """

    sources = {}
    for root, directory, suffixes in (
        (ROOT, "backend", {".py"}),
        (DATA_ROOT, "materials", {".csv", ".json"}),
        *(((CHECKOUT, "solvers/magneto2d/src", {".rs"}),) if CHECKOUT is not None else ()),
    ):
        for path in sorted((root / directory).rglob("*")):
            if path.is_file() and path.suffix in suffixes:
                sources[path.relative_to(root).as_posix()] = sha(path)
    for name in PHYSICS_DATA_SOURCES:
        if name.startswith("backend/") and (ROOT / name).is_file():
            sources[name] = sha(ROOT / name)
    if CHECKOUT is not None:
        for name in (*mesh_sources(CHECKOUT), "tools/run_benchmarks.py", "solvers/magneto2d/Cargo.toml",
                     "solvers/magneto2d/Cargo.lock", "snapshot-manifest.json"):
            sources[name] = sha(CHECKOUT / name)
    elif (ROOT / "backend" / BUILD_INFO_FILE).is_file():
        sources[f"backend/{BUILD_INFO_FILE}"] = sha(ROOT / "backend" / BUILD_INFO_FILE)
    return sources


def installed_physics_dependencies(names=PHYSICS_DEPENDENCIES):
    """``{package: version}`` for the installed physics dependencies; ``None`` where one is missing."""

    versions = {}
    for name in names:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def mesh_dependencies(configs):
    """Keep external package versions unless every one of the named requests is meshed by MagnetoMesh."""
    from backend.mesh_generator import effective_mesh_generator

    legacy = configs is None or any(effective_mesh_generator(config) == "gmsh" for config in configs)
    return installed_physics_dependencies(LEGACY_MESH_DEPENDENCIES if legacy else PHYSICS_DEPENDENCIES)


def identity(binary, *, protocol_version=PROTOCOL_VERSION, configs=None):
    """What a run is solved with. Without ``configs``, its requests are not known, and Gmsh's version is kept."""

    from backend.geometry_ir_from_config import geometry_drawing_setting

    if protocol_version not in SUPPORTED_PROTOCOL_VERSIONS:
        raise ValueError("Unsupported suite protocol")
    sources = source_files()
    # A checkout names its commit and whether it is clean. An installed package
    # has no Git: its stamped build names the commit, and the file hashes
    # above are what a benchmark record is matched against.
    versioned = CHECKOUT is not None and _GIT_EXECUTABLE is not None and (CHECKOUT / ".git").exists()
    return {
        "installation": "source" if CHECKOUT is not None else "package",
        "commit": git("rev-parse", "HEAD") if versioned else application_commit(),
        "dirty": bool(git("status", "--porcelain")) if versioned else None,
        "source_sha256": canonical(sources),
        "source_files": sources,
        "binary_sha256": sha(binary),
        "geometry_drawing": geometry_drawing_setting(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": machine_name(),
        "python_executable_sha256": sha(Path(os.sys.executable)),
        "dependencies": {"numpy": importlib.metadata.version("numpy"), "pydantic": importlib.metadata.version("pydantic"),
                         **mesh_dependencies(configs)},
        "harness_version": HARNESS_VERSION,
        "protocol_version": protocol_version,
    }


@contextmanager
def run_lock(output):
    """Kernel-owned lock; released even after a crash, unlike a stale PID file."""
    output.mkdir(parents=True, exist_ok=True)
    with (output / "run.lock").open("a+b") as stream:
        try:
            if os.fstat(stream.fileno()).st_size == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("A benchmark process already owns this output directory") from exc
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
