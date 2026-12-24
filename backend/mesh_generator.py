"""Select which 2D mesh generator produces geometry-IR meshes.

Gmsh remains the default so all existing benchmark qualification records and
tests remain unchanged. Users can pick ``solve_params.mesher = "magnetomesh"``
in Advanced solver options to route meshing through the native Rust
``magnetomesh`` engine (in-process via ctypes or embedded directly inside
``magneto2d``). In a source checkout, ``COILEM_MESHER=magnetomesh`` (aliases
``rust`` / ``native``) does the same for every design that names Gmsh. An
installed coilEM ignores that variable: its meshes come from the design alone.

The experimental Triangle stator (``solve_params.mesher = "triangle"``) is its own
choice: chosen in the design, it is never overridden by ``COILEM_MESHER``.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Literal

from backend.resources import source_checkout_root

MeshGenerator = Literal["gmsh", "triangle", "magnetomesh"]
SUPPORTED_MESHERS: tuple[MeshGenerator, ...] = ("gmsh", "triangle", "magnetomesh")

_ALIASES: dict[str, MeshGenerator] = {
    "": "gmsh",
    "gmsh": "gmsh",
    "magnetomesh": "magnetomesh",
    "rust": "magnetomesh",
    "native": "magnetomesh",
    "magneto": "magnetomesh",
}

_REQUIRED: ContextVar[MeshGenerator | None] = ContextVar("coilem_required_mesh_generator", default=None)


@contextmanager
def required_mesh_generator(mesher: MeshGenerator) -> Iterator[None]:
    """Mesh with ``mesher`` in this thread, whatever the design or ``COILEM_MESHER`` says."""
    token = _REQUIRED.set(mesher)
    try:
        yield
    finally:
        _REQUIRED.reset(token)


def mesher_from_environment() -> MeshGenerator:
    """The mesher ``COILEM_MESHER`` names in a source checkout; ``'gmsh'`` when it is unset."""
    raw = os.environ.get("COILEM_MESHER", "").strip().lower()
    if not raw or source_checkout_root() is None:
        return "gmsh"
    resolved = _ALIASES.get(raw)
    if resolved is None:
        raise ValueError(f"Unknown COILEM_MESHER={raw!r}; expected 'gmsh' or 'magnetomesh'")
    return resolved


def _config_mesher(config: Any) -> str | None:
    if config is None:
        return None
    if isinstance(config, Mapping):
        solve_params = config.get("solve_params")
        raw = solve_params.get("mesher") if isinstance(solve_params, Mapping) else None
    else:
        solve_params = getattr(config, "solve_params", None)
        raw = getattr(solve_params, "mesher", None) if solve_params is not None else None
    if raw is None:
        return None
    text = str(raw).strip().lower()
    return text or None


def effective_mesh_generator(config: Any = None) -> MeshGenerator:
    """Return the active mesh generator (``'gmsh'``, ``'triangle'`` or ``'magnetomesh'``).

    Explicit ``solve_params.mesher = "magnetomesh"`` or ``"triangle"`` on ``config``
    always selects that mesher; otherwise ``COILEM_MESHER`` can override the
    default ``'gmsh'`` with MagnetoMesh in a source checkout.
    """
    required = _REQUIRED.get()
    if required is not None:
        return required
    cfg_mesher = _config_mesher(config)
    if cfg_mesher == "triangle":
        return "triangle"
    if cfg_mesher is not None and _ALIASES.get(cfg_mesher) == "magnetomesh":
        return "magnetomesh"
    return mesher_from_environment()


def is_magnetomesh_enabled(config: Any = None) -> bool:
    """Return True when the native Rust magnetomesh backend is active."""
    return effective_mesh_generator(config) == "magnetomesh"
