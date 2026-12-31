"""Helpers for storing heavy solved-field artifacts outside UI payloads."""

from __future__ import annotations

import base64
import gzip
import json
import math
import os
import re
import threading
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

from backend import field_frame_codec
from backend.sector_tiling import SECTOR_FOLD_KEY, fold_sector_frame, unfold_sector_frame

AIRGAP_RECORD_ARTIFACT_SCHEMA = "openem.airgap_field_records.v1"
FIELD_LINE_FRAME_ARTIFACT_SCHEMA = "openem.field_line_frame.v1"
DISPLAY_AIRGAP_RECORD_LIMIT = 720
_CACHE_LEASE_LOCK = threading.Lock()
_CACHE_LEASES: dict[Path, int] = {}


@contextmanager
def protect_result_cache(result: Any):
    """Keep an unfinished run's field artifacts through its later map solves."""
    folders = solve_cache_folders(result.model_dump(mode="json"))
    with _CACHE_LEASE_LOCK:
        for folder in folders:
            _CACHE_LEASES[folder] = _CACHE_LEASES.get(folder, 0) + 1
    try:
        yield
    finally:
        with _CACHE_LEASE_LOCK:
            for folder in folders:
                if _CACHE_LEASES[folder] == 1:
                    del _CACHE_LEASES[folder]
                else:
                    _CACHE_LEASES[folder] -= 1


def solve_cache_is_protected(path: Path) -> bool:
    with _CACHE_LEASE_LOCK:
        return _CACHE_LEASES.get(path.resolve(), 0) > 0


# Python and command-line solves in their own process set this to their own
# folder (backend.client), so their cache pruning never removes the app's.
SOLVE_CACHE_ROOT_ENV = "COILEM_SOLVE_CACHE_ROOT"


def solve_cache_root() -> Path:
    """Return the disposable solver-cache root under the coilEM user-data root.

    Resolved on each call so ``COILEM_USER_DATA_ROOT`` also isolates the cache;
    ``COILEM_SOLVE_CACHE_ROOT`` names another folder for it.
    """

    override = os.environ.get(SOLVE_CACHE_ROOT_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    # Imported here because solve_workspace imports this module.
    from backend.solve_workspace import user_data_root

    return user_data_root() / "solve_cache"


# Raw per-position Magneto2D output (inputs, meshes, reports, diagnostics,
# provenance) at the top of a solve's cache folder: about two thirds of it.
# The solve reads these only while it assembles its result; the field frames
# and playback layers it keeps live in subfolders and stay.
_RAW_SOLVER_OUTPUT = re.compile(
    r"^(sweep|single)(_pos\d{3}_(loaded|noload))?_(input|mesh|report|nonlinear_diagnostics|provenance)\.json$"
)
SOLVE_CACHE_DIR_PREFIX = "magneto2d-"


def keep_raw_solver_outputs() -> bool:
    """Whether to keep raw solver output after a saved run.

    Keeping it is a storage choice, read from the environment like the cache
    and workspace limits. The solver's own use of these switches is isolated
    in the public build, where it always writes the raw output.
    """

    for name in ("COILEM_MAGNETO2D_PERSIST_RAW_ARTIFACTS", "COILEM_MAGNETO2D_PERSIST_ARTIFACTS"):
        value = os.environ.get(name)
        if value is not None:
            return value.strip().lower() in {"1", "true", "yes", "on"}
    return False


def solve_cache_folders(result: Any) -> set[Path]:
    """The Magneto2D solve-cache folders whose artifacts a result references."""

    root = solve_cache_root().resolve()
    folders: set[Path] = set()

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            artifact_id = value.get("artifact_id")
            if isinstance(artifact_id, str) and artifact_id:
                try:
                    relative = resolve_solve_cache_artifact_id(artifact_id).relative_to(root)
                except ValueError:
                    relative = None
                if relative is not None and len(relative.parts) > 1 and relative.parts[0].startswith(SOLVE_CACHE_DIR_PREFIX):
                    folders.add(root / relative.parts[0])
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(result)
    return folders


def prune_raw_solver_outputs(folders: set[Path]) -> int:
    """Delete raw solver output from finished solves' cache folders; return the bytes freed."""

    root = solve_cache_root().resolve()
    freed = 0
    for folder in folders:
        folder = folder.resolve()
        if folder.parent != root or not folder.name.startswith(SOLVE_CACHE_DIR_PREFIX) or not folder.is_dir():
            continue
        for candidate in folder.iterdir():
            if not _RAW_SOLVER_OUTPUT.match(candidate.name) or candidate.is_symlink() or not candidate.is_file():
                continue
            try:
                size = candidate.stat().st_size
                candidate.unlink()
            except OSError:
                continue
            freed += size
    return freed


def _b64url_encode(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode("utf-8")).decode("ascii").rstrip("=")


def _b64url_decode(value: str) -> str:
    padded = value + ("=" * (-len(value) % 4))
    return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")


def _write_json_gz(path: Path, payload: dict[str, Any]) -> None:
    """Write compact JSON through gzip in one call.

    ``json.dump`` to a file runs the pure-Python encoder and issues about a
    million small writes for one field frame; ``json.dumps`` uses the C encoder
    and produces the same text. Level 1 compresses about ten times faster than
    gzip's default 9 for files about 9% larger, and decompresses identically.
    """

    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    with gzip.open(path, "wb", compresslevel=1) as fh:
        fh.write(data)


# A frame's PM-only (no-load) plot is solved on the frame's own mesh, so its
# triangles and regions repeat the frame's, and often its nodes too: up to a
# sixth of every stored frame. Each part that is exactly equal is stored once
# and listed under NOLOAD_MESH_FROM_FRAME; the reader restores it. Nodes the
# no-load solve placed differently, even in the last digit, stay as solved.
_SHARED_MESH_KEYS = ("nodes_mm", "triangles", "regions")
NOLOAD_MESH_FROM_FRAME = "mesh_from_frame"


def _share_noload_mesh(frame: dict[str, Any]) -> dict[str, Any]:
    """Return ``frame`` with its no-load plot pointing at the frame's own mesh parts."""

    noload = frame.get("noload_plot")
    if not isinstance(noload, dict):
        return frame
    shared = [key for key in _SHARED_MESH_KEYS if key in noload and key in frame and noload[key] == frame[key]]
    if not shared:
        return frame
    slim = {key: value for key, value in noload.items() if key not in shared}
    slim[NOLOAD_MESH_FROM_FRAME] = shared
    return {**frame, "noload_plot": slim}


def restore_noload_mesh(frame: dict[str, Any]) -> dict[str, Any]:
    """Undo ``_share_noload_mesh``; frames stored before it are returned as they are."""

    noload = frame.get("noload_plot")
    shared = noload.get(NOLOAD_MESH_FROM_FRAME) if isinstance(noload, dict) else None
    if not isinstance(shared, list):
        return frame
    restored = {key: value for key, value in noload.items() if key != NOLOAD_MESH_FROM_FRAME}
    for key in shared:
        if key in _SHARED_MESH_KEYS and key in frame:
            restored[key] = frame[key]
    return {**frame, "noload_plot": restored}


def read_field_line_frame_artifact(path: Path, *, arrays: bool = False) -> dict[str, Any]:
    """Read a stored field-frame artifact, gzipped JSON or compact, with its no-load plot complete again.

    ``arrays`` allows numpy arrays for the numbers, where the frame is stored as
    arrays: about three times as fast. A folded sector frame still comes as lists.
    """

    if field_frame_codec.is_compact_field_frame(path):
        payload = field_frame_codec.decode_compact_field_frame(path.read_bytes(), arrays=arrays)
        if arrays and SECTOR_FOLD_KEY in (payload.get("field_line_frame") or {}):
            payload = field_frame_codec.plain_lists(payload)
    else:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            payload = json.load(fh)
    if isinstance(payload, dict) and isinstance(payload.get("field_line_frame"), dict):
        payload["field_line_frame"] = unfold_sector_frame(restore_noload_mesh(payload["field_line_frame"]))
    return payload


def encode_solve_cache_artifact_id(path: Path) -> str:
    """Return an opaque id for a file under the solve-cache root."""

    root = solve_cache_root().resolve()
    resolved = path.expanduser().resolve()
    rel = resolved.relative_to(root)
    return _b64url_encode(rel.as_posix())


def resolve_solve_cache_artifact_id(artifact_id: str) -> Path:
    """Resolve an opaque artifact id to a safe solve-cache path."""

    try:
        rel_text = _b64url_decode(artifact_id)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("invalid artifact id") from exc
    rel = Path(rel_text)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("artifact id escapes solve cache")
    root = solve_cache_root().resolve()
    resolved = (root / rel).resolve()
    if root not in resolved.parents and resolved != root:
        raise ValueError("artifact id escapes solve cache")
    return resolved


def airgap_record_stats(records: dict[str, Any] | None) -> dict[str, float | int] | None:
    """Compute display stats from full airgap magnitude records."""

    mags = records.get("b_magnitude_t") if isinstance(records, dict) else None
    if not isinstance(mags, list):
        return None
    values = sorted(
        float(value)
        for value in mags
        if isinstance(value, (int, float)) and math.isfinite(float(value)) and float(value) > 0.0
    )
    if not values:
        return None
    p95_index = min(len(values) - 1, max(0, math.floor((len(values) - 1) * 0.95)))
    return {
        "count": len(values),
        "mean_t": sum(values) / len(values),
        "p95_t": values[p95_index],
        "max_t": values[-1],
    }


def airgap_trace_profile_from_records(
    records: dict[str, Any] | None,
    *,
    bin_count: int = 180,
    span_deg: float = 360.0,
) -> dict[str, Any] | None:
    """Build a compact uniformly binned airgap profile from full records."""

    if not isinstance(records, dict):
        return None
    xs = records.get("centroid_x_mm")
    ys = records.get("centroid_y_mm")
    mags = records.get("b_magnitude_t")
    brs = records.get("b_radial_t")
    bts = records.get("b_tangential_t")
    if not (isinstance(xs, list) and isinstance(ys, list) and isinstance(mags, list)):
        return None
    if not (len(xs) == len(ys) == len(mags)) or not mags:
        return None

    normalized_span = max(1.0, min(360.0, float(span_deg)))
    count = max(1, int(bin_count))
    bins = [
        {
            "bmag": 0.0,
            "br": 0.0,
            "bt": 0.0,
            "brbt": 0.0,
            "samples": 0,
            "component_samples": 0,
        }
        for _ in range(count)
    ]
    sample_count = 0
    br_values = brs if isinstance(brs, list) else []
    bt_values = bts if isinstance(bts, list) else []
    have_components = len(br_values) == len(xs) and len(bt_values) == len(xs)

    for index in range(len(mags)):
        try:
            cx = float(xs[index])
            cy = float(ys[index])
            bmag = float(mags[index])
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(cx) and math.isfinite(cy) and math.isfinite(bmag)) or bmag <= 0.0:
            continue

        raw_angle_deg = (math.degrees(math.atan2(cy, cx)) + 360.0) % 360.0
        airgap_angle_deg = raw_angle_deg % normalized_span if normalized_span < 359.5 else raw_angle_deg
        bin_index = min(count - 1, max(0, int((airgap_angle_deg / normalized_span) * count)))
        bin_acc = bins[bin_index]
        bin_acc["bmag"] += bmag
        bin_acc["samples"] += 1
        sample_count += 1

        if have_components:
            try:
                br = float(br_values[index])
                bt = float(bt_values[index])
            except (TypeError, ValueError):
                continue
            if math.isfinite(br) and math.isfinite(bt):
                bin_acc["br"] += br
                bin_acc["bt"] += bt
                bin_acc["brbt"] += br * bt
                bin_acc["component_samples"] += 1

    if sample_count == 0:
        return None

    packed_bins: list[dict[str, Any]] = []
    for index, bin_acc in enumerate(bins):
        samples = int(bin_acc["samples"])
        if samples == 0:
            continue
        component_samples = int(bin_acc["component_samples"])
        packed: dict[str, Any] = {
            "mech_angle_deg": ((index + 0.5) / count) * normalized_span,
            "b_magnitude_t": bin_acc["bmag"] / samples,
            "samples": samples,
        }
        if component_samples > 0:
            packed["br_t"] = bin_acc["br"] / component_samples
            packed["bt_t"] = bin_acc["bt"] / component_samples
            packed["br_bt_t2"] = bin_acc["brbt"] / component_samples
        packed_bins.append(packed)

    return {
        "span_deg": normalized_span,
        "bin_count": count,
        "sample_count": sample_count,
        "bins": packed_bins,
    }


def sample_airgap_records_evenly(
    records: dict[str, Any] | None,
    *,
    limit: int = DISPLAY_AIRGAP_RECORD_LIMIT,
) -> dict[str, Any] | None:
    """Return an aligned display-sized sample of parallel airgap arrays."""

    if not isinstance(records, dict):
        return None
    mags = records.get("b_magnitude_t")
    if not isinstance(mags, list) or not mags:
        return None
    count = len(mags)
    if limit <= 0:
        return None
    if count <= limit:
        return dict(records)

    last_index = count - 1
    indexes = sorted({
        round((index * last_index) / (limit - 1))
        for index in range(limit)
    })
    sampled: dict[str, Any] = {}
    for key, value in records.items():
        if isinstance(value, list) and len(value) == count:
            sampled[key] = [value[index] for index in indexes]
        else:
            sampled[key] = value
    return sampled


def write_airgap_records_artifact(
    records: dict[str, Any] | None,
    cache_dir: Path | None,
    *,
    pos_idx: int,
    elec_angle_deg: float,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Persist full airgap records and return a lightweight artifact ref."""

    stats = airgap_record_stats(records)
    if records is None or stats is None or cache_dir is None:
        return None
    try:
        artifact_dir = cache_dir / "airgap_records"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        angle_token = f"{elec_angle_deg:.3f}".replace("-", "m").replace(".", "p")
        path = artifact_dir / f"pos{pos_idx:03d}_{angle_token}deg_airgap_records.json.gz"
        payload = {
            "schema_version": AIRGAP_RECORD_ARTIFACT_SCHEMA,
            "position_index": int(pos_idx),
            "electrical_angle_deg": float(elec_angle_deg),
            "record_count": int(stats["count"]),
            "stats": stats,
            "airgap_brbt": profile,
            "airgap_b_records": records,
        }
        _write_json_gz(path, payload)
        return {
            "artifact_id": encode_solve_cache_artifact_id(path),
            "format": "json.gz",
            "media_type": "application/json+gzip",
            "schema_version": AIRGAP_RECORD_ARTIFACT_SCHEMA,
            "record_count": int(stats["count"]),
            "byte_count": path.stat().st_size,
            "relative_path": path.resolve().relative_to(solve_cache_root().resolve()).as_posix(),
        }
    except Exception:
        return None


def compact_field_frame_path(path: Path) -> Path:
    """Where the compact copy of a cached ``….json.gz`` field frame is written."""

    return path.with_name(path.name.removesuffix(".json.gz") + field_frame_codec.SUFFIX)


def _write_compact_field_frame(path: Path, payload: dict[str, Any], *, compressed: bool = True) -> bool:
    """Write a frame in the compact form; False if it could not be written."""

    staging = path.with_name(f".{path.name}.writing")
    try:
        staging.write_bytes(field_frame_codec.encode_compact_field_frame(payload, compressed=compressed))
        os.replace(staging, path)
        return True
    except Exception:
        staging.unlink(missing_ok=True)
        return False


def _field_line_frame_segment_count(frame: dict[str, Any] | None) -> int:
    contours = frame.get("contour_levels") if isinstance(frame, dict) else None
    if not isinstance(contours, list):
        return 0
    count = 0
    for level in contours:
        if not isinstance(level, dict):
            continue
        segments = level.get("segments_mm")
        if isinstance(segments, list):
            count += len(segments)
    return count


def _field_line_frame_record_count(frame: dict[str, Any] | None) -> int:
    if not isinstance(frame, dict):
        return 0
    element_b = frame.get("element_b_mag_t")
    if isinstance(element_b, list) and element_b:
        return len(element_b)
    return _field_line_frame_segment_count(frame)


FIRST_FIELD_FRAME_NAME = f"first_field_frame{field_frame_codec.SUFFIX}"


def write_first_field_frame(frame: dict[str, Any], cache_dir: Path, elec_angle_deg: float) -> dict[str, Any] | None:
    """Store the first solved field of a running solve so that it can be read at once, and name it; None if it cannot be.

    It is only shown while the solve runs. ``remove_first_field_frame`` takes it away when the sweep is over; the
    position's own frame is stored as every other one.
    """

    path = cache_dir / "field_line_frames" / FIRST_FIELD_FRAME_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": FIELD_LINE_FRAME_ARTIFACT_SCHEMA, "field_line_frame": fold_sector_frame(dict(frame))}
    if not _write_compact_field_frame(path, payload, compressed=False):
        return None
    return {"angle_deg": float(elec_angle_deg), "field_frame_artifact": {"artifact_id": encode_solve_cache_artifact_id(path)}}


def remove_first_field_frame(cache_dir: Path) -> None:
    with suppress(OSError):  # still being read: it goes with the folder
        (cache_dir / "field_line_frames" / FIRST_FIELD_FRAME_NAME).unlink(missing_ok=True)


def write_field_line_frame_artifact(
    frame: dict[str, Any] | None,
    cache_dir: Path | None,
    *,
    pos_idx: int,
    elec_angle_deg: float,
    artifact_label: str = "field_frame",
) -> dict[str, Any] | None:
    """Persist one solved field-line frame and return a lightweight artifact ref."""

    if frame is None or cache_dir is None:
        return None
    try:
        # A sector solve's frame is stored as its one sector and rebuilt on read.
        frame_payload = _share_noload_mesh(fold_sector_frame(dict(frame)))
        frame_payload.pop("field_frame_artifact", None)
        artifact_dir = cache_dir / "field_line_frames"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        angle_token = f"{elec_angle_deg:.3f}".replace("-", "m").replace(".", "p")
        safe_label = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in artifact_label) or "field_frame"
        path = artifact_dir / f"pos{pos_idx:03d}_{angle_token}deg_{safe_label}.json.gz"
        record_count = _field_line_frame_record_count(frame_payload)
        payload = {
            "schema_version": FIELD_LINE_FRAME_ARTIFACT_SCHEMA,
            "position_index": int(pos_idx),
            "electrical_angle_deg": float(elec_angle_deg),
            "record_count": record_count,
            "field_line_frame": frame_payload,
        }
        # One copy, in the compact form. Writing the gzipped JSON as well took
        # about a third of a frame's time; it is now only the fallback for a
        # frame the compact form cannot hold.
        compact_path = compact_field_frame_path(path)
        if _write_compact_field_frame(compact_path, payload):
            path = compact_path
            stored_format = field_frame_codec.SUFFIX.lstrip(".")
        else:
            _write_json_gz(path, payload)
            stored_format = "json.gz"
        return {
            "artifact_id": encode_solve_cache_artifact_id(path),
            # ``format`` is how the frame is stored; ``media_type`` is how the
            # artifact route serves it, which is JSON either way.
            "format": stored_format,
            "media_type": "application/json+gzip",
            "schema_version": FIELD_LINE_FRAME_ARTIFACT_SCHEMA,
            "record_count": record_count,
            "byte_count": path.stat().st_size,
            "relative_path": path.resolve().relative_to(solve_cache_root().resolve()).as_posix(),
        }
    except Exception:
        return None
