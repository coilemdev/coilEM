"""In-process native Rust ``magnetomesh`` execution via ctypes (with CLI fallback).

Loads ``libmagnetomesh.{dylib,so,dll}`` directly into the Python process so
meshing, node compaction, boundary/sector pairing, coil current calculation,
and QA run in compiled Rust with the Python GIL released — eliminating Gmsh
startup, process pools, and temp-file I/O. If the shared library has not been
built, or is older than the mesher's sources, falls back transparently to the
solver program: ``magneto2d --mesh-request`` for a motor and ``--mesh-drawing``
for a plain drawing. An installed coilEM has only that program, and a source
checkout rebuilds it when it is stale.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from backend import fast_json

_REPO_ROOT = Path(__file__).resolve().parent.parent
_CRATE = _REPO_ROOT / "solvers" / "magnetomesh"
_LOGGER = logging.getLogger(__name__)


def _shared_lib_filename() -> str:
    if sys.platform == "darwin":
        return "libmagnetomesh.dylib"
    if sys.platform == "win32":
        return "magnetomesh.dll"
    return "libmagnetomesh.so"


def _latest_source_mtime() -> float:
    sources = [_CRATE / "Cargo.toml", _CRATE / "Cargo.lock", *(_CRATE / "src").rglob("*.rs")]
    return max((path.stat().st_mtime for path in sources if path.is_file()), default=0.0)


def _candidate_library_paths() -> list[Path]:
    """The library ``COILEM_MAGNETOMESH_LIB`` names, then this checkout's builds that match its sources."""
    env_override = os.environ.get("COILEM_MAGNETOMESH_LIB", "").strip()
    candidates: list[Path] = []
    if env_override:
        candidates.append(Path(env_override))
    newest_source = _latest_source_mtime()
    for profile in ("release", "debug"):
        built = _CRATE / "target" / profile / _shared_lib_filename()
        if not built.is_file():
            continue
        if built.stat().st_mtime < newest_source:
            _LOGGER.warning(
                "The %s MagnetoMesh library is older than its sources and is not used. Rebuild it with: "
                "cargo build --release --manifest-path solvers/magnetomesh/Cargo.toml", profile,
            )
            continue
        candidates.append(built)
    return candidates


_LIB_LOCK = threading.Lock()
_LOADED_LIB: ctypes.CDLL | None = None
_LIB_CHECKED = False


def _load_cdylib() -> ctypes.CDLL | None:
    global _LOADED_LIB, _LIB_CHECKED
    if _LIB_CHECKED:
        return _LOADED_LIB
    with _LIB_LOCK:
        if _LIB_CHECKED:
            return _LOADED_LIB
        for path in _candidate_library_paths():
            if not path.is_file():
                continue
            try:
                lib = ctypes.CDLL(str(path))
                for fn_name in ("magnetomesh_generate_json", "magnetomesh_build_artifact_json"):
                    fn = getattr(lib, fn_name)
                    fn.argtypes = [
                        ctypes.c_char_p,
                        ctypes.c_size_t,
                        ctypes.POINTER(ctypes.c_void_p),
                        ctypes.POINTER(ctypes.c_size_t),
                        ctypes.POINTER(ctypes.c_void_p),
                        ctypes.POINTER(ctypes.c_size_t),
                    ]
                    fn.restype = ctypes.c_int
                lib.magnetomesh_free_buffer.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
                lib.magnetomesh_free_buffer.restype = None
                _LOADED_LIB = lib
                break
            except (OSError, AttributeError) as exc:
                # Not loadable here, or built before one of these functions existed.
                _LOGGER.warning("The MagnetoMesh library %s cannot be used: %s", path, exc)
                continue
        _LIB_CHECKED = True
        return _LOADED_LIB


def magnetomesh_cdylib_available() -> bool:
    """Return True if the in-process native shared library is loaded."""
    return _load_cdylib() is not None


def _call_cdylib_json(lib: ctypes.CDLL, fn_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    req_bytes = fast_json.dumps_bytes(payload)
    out_ptr = ctypes.c_void_p()
    out_len = ctypes.c_size_t()
    err_ptr = ctypes.c_void_p()
    err_len = ctypes.c_size_t()

    fn = getattr(lib, fn_name)
    # ctypes.CDLL releases the Python GIL for the duration of the native Rust call.
    rc = fn(
        req_bytes,
        len(req_bytes),
        ctypes.byref(out_ptr),
        ctypes.byref(out_len),
        ctypes.byref(err_ptr),
        ctypes.byref(err_len),
    )
    if rc != 0:
        err_msg = "magnetomesh native error"
        if err_ptr.value:
            try:
                err_msg = ctypes.string_at(err_ptr.value, err_len.value).decode("utf-8", errors="replace")
            finally:
                lib.magnetomesh_free_buffer(err_ptr, err_len)
        if out_ptr.value:
            lib.magnetomesh_free_buffer(out_ptr, out_len)
        raise RuntimeError(err_msg)

    if not out_ptr.value:
        raise RuntimeError("magnetomesh native call returned null output buffer")
    try:
        raw = ctypes.string_at(out_ptr.value, out_len.value)
    finally:
        lib.magnetomesh_free_buffer(out_ptr, out_len)
    return fast_json.loads(raw)


def _mesh_with_solver_program(option: str, request: dict[str, Any]) -> dict[str, Any]:
    """Run ``magneto2d <option> request --mesh-output mesh``, the only mesher an installed coilEM has."""
    from backend.magneto2d_adapter import _summarize_process_failure, ensure_magneto2d_binary, run_native_process
    from backend.solver_environment import solver_process_environment

    binary = ensure_magneto2d_binary()
    with tempfile.TemporaryDirectory(prefix="openem_magnetomesh_") as tmp_dir:
        tmp = Path(tmp_dir)
        req_path = tmp / "mesh_request.json"
        out_path = tmp / "mesh_response.json"
        req_path.write_bytes(fast_json.dumps_bytes(request))
        # The shared runner lets Cancel and application exit stop it, like a solve.
        completed = run_native_process(
            [str(binary), option, str(req_path), "--mesh-output", str(out_path)],
            cwd=tmp, env=solver_process_environment(), motor=True,
        )
        if completed.returncode != 0:
            failure = _summarize_process_failure(completed.stderr, completed.stdout, completed.returncode)
            raise RuntimeError(f"magneto2d {option} failed: {failure}")
        return fast_json.loads(out_path.read_bytes())


def generate_raw_mesh_native(model: dict[str, Any]) -> dict[str, Any]:
    """Mesh a plain drawing: a ``Model`` dict in, a ``MeshOut`` dict out."""
    lib = _load_cdylib()
    if lib is not None:
        return _call_cdylib_json(lib, "magnetomesh_generate_json", model)
    return _mesh_with_solver_program("--mesh-drawing", model)


def build_mesh_artifact_native(request: dict[str, Any]) -> dict[str, Any]:
    """Execute a ``MeshRequest`` and return the ``ArtifactResponse`` dict."""
    lib = _load_cdylib()
    if lib is not None:
        return _call_cdylib_json(lib, "magnetomesh_build_artifact_json", request)
    return _mesh_with_solver_program("--mesh-request", request)
