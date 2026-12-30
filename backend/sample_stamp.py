"""What a solved sample was computed with, recorded next to the sample.

Solved samples are only worth pooling when every one came from the same code,
the same outline drawing and the same material data. ``sample_stamp(config)``
returns that record for one design:

- ``environment``: coilEM version, source commit, a digest of the backend
  sources (so an uncommitted edit shows), the Magneto2D executable, the
  drawing the process uses (``geometry_drawing``: the shared builders on the
  coordinate grid by default, the product drawing off the grid with
  ``COILEM_SHARED_GEOMETRY=0``) and the solver settings set in the process. It
  is the same for every design of a run; ``environment_sha256`` compares it at
  a glance.
- ``drawing_versions`` (in ``environment``): the version of every builder
  drawing, product shape and the Gmsh sizing rules that drawing is meshed
  under. A version changes when an outline or mesh changes on purpose, so two
  runs with equal tables drew and meshed the same shapes the same way even
  when ``backend_sha256`` differs.
- ``geometry``: which drawing the design got (the shared builders; or the
  product drawing, when the builders refuse the design or
  ``COILEM_SHARED_GEOMETRY=0`` keeps it), the shape and mesh record its solve
  metadata carries (``geometry_shapes``), and a fingerprint of the outline
  itself, so a change to a builder is visible even when no setting changed.
- ``materials``: the steel curves, magnet and conductor models the solver used.
- ``losses``: the stator iron loss coefficients and a digest of the loss code
  (iron loss, copper loss and winding resistance).
- ``design_sha256`` and ``mesh_signature``: the request and the mesh cache key.

Nothing here solves, meshes or builds the solver: a stamp takes milliseconds.
"""

from __future__ import annotations

import functools
import hashlib
import json
import math
import os
import subprocess
from pathlib import Path
from typing import Any

import backend
from backend.models import MotorConfig

SAMPLE_STAMP_SCHEMA = "coilem.sample_stamp/v1"

#: Decimals the outline fingerprint rounds to: the coordinate grid's, so a drawing off the grid
#: hashes the same on every platform unless it moves by more than float noise.
OUTLINE_FINGERPRINT_DECIMALS = 9

BACKEND_ROOT = Path(backend.__file__).resolve().parent
REPO_ROOT = BACKEND_ROOT.parent

#: Source files whose change can move a loss value.
LOSS_CODE_FILES = (
    "iron_loss.py",
    "loss_breakdown.py",
    "magnet_loss.py",
    "mechanical_loss.py",
    "rotor_iron_loss.py",
    "rotor_loss_samples.py",
    "rotor_loss_solver.py",
    "rotor_motion_mesh.py",
    "rotor_symmetry.py",
    "steel_loss_table.py",
    "thermal_curve_losses.py",
    "winding_ac_loss.py",
    "winding_resistance.py",
)

#: Settings that only name places on this machine; they never change a result.
_PLACE_SUFFIXES = ("_ROOT", "_DIR", "_BINARY", "_PATH", "_HOME", "_FILE")


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rounded(value: Any, decimals: int) -> Any:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("An outline value is not finite")
        return round(value, decimals) + 0.0
    if isinstance(value, dict):
        return {key: _rounded(item, decimals) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_rounded(item, decimals) for item in value]
    return value


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _tree_sha256(root: Path, names: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in names:
        digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update(_file_sha256(path).encode("ascii") + b"\n")
    return digest.hexdigest()


@functools.cache
def backend_sources_sha256() -> str:
    """One digest over every backend Python source, by relative path and content."""
    return _tree_sha256(BACKEND_ROOT, sorted(BACKEND_ROOT.rglob("*.py")))


@functools.cache
def loss_code_sha256() -> str:
    return _tree_sha256(BACKEND_ROOT, [BACKEND_ROOT / name for name in LOSS_CODE_FILES])


@functools.cache
def source_commit() -> dict[str, Any]:
    """The commit the backend came from, and whether tracked files differ from it.

    ``COILEM_SOURCE_COMMIT`` names it where there is no git checkout (a container
    built from a pinned commit). An installed package has neither: both are None,
    and ``backend_sha256`` still identifies the code.
    """
    pinned = os.environ.get("COILEM_SOURCE_COMMIT", "").strip() or None
    if not (REPO_ROOT / ".git").exists():
        return {"commit": pinned, "dirty": None}
    try:
        def git(*args: str) -> str:
            return subprocess.run(
                ["git", "-C", str(REPO_ROOT), *args], check=True, capture_output=True, text=True, timeout=30
            ).stdout.strip()

        commit = git("rev-parse", "HEAD")
        dirty = bool(git("status", "--porcelain", "--untracked-files=no"))
    except (OSError, subprocess.SubprocessError):
        return {"commit": pinned, "dirty": None}
    if pinned and pinned != commit:
        raise RuntimeError(f"COILEM_SOURCE_COMMIT {pinned} is not the checkout's commit {commit}")
    return {"commit": commit, "dirty": dirty}


def _magneto2d_executable() -> Path | None:
    """The executable a solve would run, without building it."""
    from backend.magneto2d_adapter import MAGNETO2D_BINARY, MAGNETO2D_BINARY_ENV  # noqa: PLC0415 - heavy import
    from backend.magneto2d_adapter._state import MAGNETO2D_EXECUTABLE_NAME  # noqa: PLC0415
    from backend.resources import PACKAGED_BIN_DIR, packaged_file_path  # noqa: PLC0415

    override = os.environ.get(MAGNETO2D_BINARY_ENV)
    if override:
        path = Path(override).expanduser().resolve()
        return path if path.is_file() else None
    packaged = packaged_file_path(PACKAGED_BIN_DIR, MAGNETO2D_EXECUTABLE_NAME)
    if packaged is not None:
        return Path(packaged)
    return MAGNETO2D_BINARY if MAGNETO2D_BINARY.is_file() else None


@functools.cache
def _executable_sha256(path: str, size: int, mtime_ns: int) -> str:
    return _file_sha256(Path(path))


def solver_stamp() -> dict[str, Any]:
    from backend.magneto2d_adapter._state import MAGNETO2D_MANIFEST  # noqa: PLC0415

    version = None
    if MAGNETO2D_MANIFEST.is_file():
        import tomllib  # noqa: PLC0415

        version = tomllib.loads(MAGNETO2D_MANIFEST.read_text(encoding="utf-8"))["package"]["version"]
    executable = _magneto2d_executable()
    digest = None
    if executable is not None:
        stat = executable.stat()
        digest = _executable_sha256(str(executable), stat.st_size, stat.st_mtime_ns)
    return {"name": "Magneto2D", "version": version, "executable_sha256": digest}


def process_settings() -> dict[str, str]:
    """coilEM settings set in this process, except ones that only name a place."""
    return {
        name: value
        for name, value in sorted(os.environ.items())
        if name.startswith("COILEM_") and not name.endswith(_PLACE_SUFFIXES) and name != "COILEM_SOURCE_COMMIT"
    }


def drawing_versions() -> dict[str, Any]:
    """The versions of every drawing and of the mesh sizing rules, as one table for the run."""
    from backend.geometry_ir_builders import DRAWING_VERSIONS  # noqa: PLC0415
    from backend.geometry_shapes import SHAPES  # noqa: PLC0415
    from backend.mesh_policy import gmsh_mesh_policy_version  # noqa: PLC0415

    return {
        "builders": dict(DRAWING_VERSIONS),
        "product_shapes": {name: shape.version for name, shape in sorted(SHAPES.items())},
        "gmsh_mesh_policy": gmsh_mesh_policy_version(),
    }


def environment_stamp() -> dict[str, Any]:
    from backend.geometry_ir_from_config import geometry_drawing_setting  # noqa: PLC0415

    return {
        "coilem_version": backend.__version__,
        "source": {**source_commit(), "backend_sha256": backend_sources_sha256()},
        "solver": solver_stamp(),
        "geometry_drawing": geometry_drawing_setting() or {"builders": "product", "grid_decimals": None},
        "drawing_versions": drawing_versions(),
        "settings": process_settings(),
    }


def outline_fingerprint(ir: Any) -> str:
    """sha256 of the drawn outline: regions, loops, materials, magnetization and air gap.

    The IR's metadata is left out: it describes the design, which ``design_sha256`` covers.
    """
    data = ir.to_dict()
    payload = {key: data[key] for key in ("schema", "topology", "ipm_topology", "rotor_layout",
                                          "pole_count", "slot_count", "airgap", "regions")}
    return sha256_text(canonical_json(_rounded(payload, OUTLINE_FINGERPRINT_DECIMALS)))


def geometry_stamp(config: MotorConfig) -> dict[str, Any]:
    from backend.geometry_ir_from_config import (  # noqa: PLC0415
        SharedGeometryUnsupported,
        build_product_geometry_ir,
        draws_with_shared_builders,
        geometry_grid_enabled,
        shared_geometry_enabled,
    )
    from backend.geometry_ir_motor import GEOMETRY_GRID_DECIMALS, build_geometry_ir  # noqa: PLC0415
    from backend.geometry_shapes import shape_metadata  # noqa: PLC0415

    # New shapes and Triangle stators use the builders with or without the switch.
    drawn_by = "shared" if draws_with_shared_builders(config) else "product"
    refused = None
    if drawn_by == "product" and shared_geometry_enabled():
        try:
            build_product_geometry_ir(config)
        except SharedGeometryUnsupported as exc:
            refused = str(exc)
    ir = build_geometry_ir(config)
    return {
        "drawn_by": drawn_by,
        "shared_builders_refused": refused,
        "shapes": shape_metadata(config),
        "grid_decimals": GEOMETRY_GRID_DECIMALS if geometry_grid_enabled() else None,
        "outline_sha256": outline_fingerprint(ir),
        "region_count": len(ir.regions),
    }


@functools.cache
def _material_models() -> dict[str, str]:
    from backend.public_material_catalog import (  # noqa: PLC0415
        PUBLIC_MATERIAL_MODEL_REVISION,
        build_public_material_catalog,
    )

    models = {key: model.model_hash for key, model in build_public_material_catalog().models.items()}
    models["__revision__"] = PUBLIC_MATERIAL_MODEL_REVISION
    return models


def _steel_stamp(config: MotorConfig, steel_id: str) -> dict[str, Any]:
    from backend.material_contract import ELECTRICAL_STEEL_SPECS  # noqa: PLC0415

    custom = (getattr(config.materials, "custom_steels", None) or {}).get(steel_id)
    if custom is not None:
        # A custom steel's id is its content digest: curve, loss table and all.
        return {"id": steel_id, "curve_sha256": custom.curve_sha256, "custom": True}
    spec = ELECTRICAL_STEEL_SPECS.get(steel_id)
    return {"id": steel_id, "curve_sha256": spec.sha256 if spec is not None else None, "custom": False}


def materials_stamp(config: MotorConfig) -> dict[str, Any]:
    materials = config.materials
    models = _material_models()
    return {
        "catalog_revision": models["__revision__"],
        "stator_steel": _steel_stamp(config, materials.stator_steel),
        "rotor_steel": _steel_stamp(config, materials.rotor_steel),
        "magnet": {"grade": materials.magnet_grade, "model_sha256": models.get(materials.magnet_grade)},
        "conductor": {"id": materials.conductor, "model_sha256": models.get(materials.conductor)},
    }


def losses_stamp(config: MotorConfig) -> dict[str, Any]:
    from backend.iron_loss import loss_grade  # noqa: PLC0415

    grade = loss_grade(config)
    stator = None
    if grade is not None:
        c = grade.coefficients
        stator = {"grade": grade.grade, "kh": c.kh, "alpha": c.alpha, "kc": c.kc, "density_kg_m3": c.density_kg_m3}
    return {"code_sha256": loss_code_sha256(), "stator_iron_coefficients": stator}


def design_sha256(config: MotorConfig) -> str:
    return sha256_text(canonical_json(config.model_dump(mode="json")))


def sample_stamp(config: MotorConfig) -> dict[str, Any]:
    """The full record for one design; see the module docstring."""
    from backend.magneto2d_adapter import build_magneto2d_mesh_signature  # noqa: PLC0415

    environment = environment_stamp()
    return {
        "schema": SAMPLE_STAMP_SCHEMA,
        "environment": environment,
        "environment_sha256": sha256_text(canonical_json(environment)),
        "geometry": geometry_stamp(config),
        "materials": materials_stamp(config),
        "losses": losses_stamp(config),
        "design_sha256": design_sha256(config),
        "mesh_signature": build_magneto2d_mesh_signature(config),
    }


def comparable(first: dict[str, Any], second: dict[str, Any]) -> list[str]:
    """Why two samples' labels may not be pooled: empty when they came from the same code and data.

    Geometry, materials and loss coefficients differ between designs on purpose and
    are not compared here; what must match is how each design was turned into labels.
    A process setting that differs is named: a numerical switch set in one run only
    changes the result without changing any code. The geometry switches are compared
    as the drawing they select, and the build commit as the sources it names.
    """
    from backend.geometry_ir_from_config import GEOMETRY_GRID_ENV, SHARED_GEOMETRY_ENV  # noqa: PLC0415

    reasons = []
    if first.get("schema") != second.get("schema"):
        reasons.append("stamp schema")
    a, b = first.get("environment", {}), second.get("environment", {})
    for key in ("coilem_version", "solver", "geometry_drawing", "drawing_versions"):
        if a.get(key) != b.get(key):
            reasons.append(key)
    set_a, set_b = a.get("settings") or {}, b.get("settings") or {}
    compared_elsewhere = {SHARED_GEOMETRY_ENV, GEOMETRY_GRID_ENV, "COILEM_BUILD_COMMIT"}
    differing = sorted(name for name in (set_a.keys() | set_b.keys()) - compared_elsewhere if set_a.get(name) != set_b.get(name))
    if differing:
        reasons.append("settings: " + ", ".join(differing))
    sa, sb = a.get("source", {}), b.get("source", {})
    if sa.get("backend_sha256") != sb.get("backend_sha256"):
        reasons.append("backend sources")
    if first.get("losses", {}).get("code_sha256") != second.get("losses", {}).get("code_sha256"):
        reasons.append("loss code")
    if (first.get("materials", {}).get("catalog_revision")
            != second.get("materials", {}).get("catalog_revision")):
        reasons.append("material catalog revision")
    return reasons
