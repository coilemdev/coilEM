"""Thread-safe Gmsh-API recorder for the native Rust ``magnetomesh`` mesher.

Each call enters ``magnetomesh_recorder()`` which binds a fresh, private
``MagnetoMeshRecorder`` on ``threading.local()`` — zero process-global state,
zero locks. It takes the calls of the Gmsh Python API that gmsh_solver.py makes, including
``setPeriodic(1, ...)`` (sector edges) and ``setPeriodic(2, ...)`` (stator iron
slot-pitch copies).
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

_ACTIVE_RECORDER = threading.local()


def active_magnetomesh_recorder() -> MagnetoMeshRecorder | None:
    """Return the thread-local recorder if one is active on this thread."""
    return getattr(_ACTIVE_RECORDER, "current", None)


@contextmanager
def magnetomesh_recorder() -> Iterator[MagnetoMeshRecorder]:
    """Bind a fresh ``MagnetoMeshRecorder`` for the current thread."""
    prev = getattr(_ACTIVE_RECORDER, "current", None)
    recorder = MagnetoMeshRecorder()
    _ACTIVE_RECORDER.current = recorder
    try:
        yield recorder
    finally:
        _ACTIVE_RECORDER.current = prev


def _extract_affine_2d(transform: list[float] | tuple[float, ...]) -> list[float]:
    if len(transform) != 16:
        raise ValueError(f"Expected 16-element 4x4 affine transform, got {len(transform)}")
    return [
        float(transform[0]),
        float(transform[1]),
        float(transform[3]),
        float(transform[4]),
        float(transform[5]),
        float(transform[7]),
    ]


class _OptionApi:
    def __init__(self, recorder: MagnetoMeshRecorder) -> None:
        self._r = recorder

    def setNumber(self, name: str, value: float) -> None:
        self._r._options[name] = float(value)


class _GeoMeshApi:
    def __init__(self, recorder: MagnetoMeshRecorder) -> None:
        self._r = recorder

    def setSize(self, dim_tags: list[tuple[int, int]], size: float) -> None:
        lc = float(size)
        for dim, tag in dim_tags:
            if int(dim) == 0:
                pt = self._r._points.get(int(tag))
                if pt is not None:
                    pt["lc"] = lc


class _GeoApi:
    def __init__(self, recorder: MagnetoMeshRecorder) -> None:
        self._r = recorder
        self.mesh = _GeoMeshApi(recorder)

    def addPoint(self, x: float, y: float, z: float = 0.0, meshSize: float = 0.0, tag: int = -1) -> int:
        _ = z
        r = self._r
        if tag < 0:
            r._next_point += 1
            tag = r._next_point
        else:
            r._next_point = max(r._next_point, int(tag))
        pt: dict[str, Any] = {"id": int(tag), "x": float(x), "y": float(y)}
        if meshSize and float(meshSize) > 0.0:
            pt["lc"] = float(meshSize)
        r._points[int(tag)] = pt
        r._point_order.append(int(tag))
        return int(tag)

    def addLine(self, startTag: int, endTag: int, tag: int = -1) -> int:
        r = self._r
        if tag < 0:
            r._next_curve += 1
            tag = r._next_curve
        else:
            r._next_curve = max(r._next_curve, int(tag))
        r._curves.append({
            "id": int(tag),
            "kind": "line",
            "start": int(startTag),
            "end": int(endTag),
        })
        return int(tag)

    def addCircleArc(self, startTag: int, centerTag: int, endTag: int, tag: int = -1) -> int:
        r = self._r
        if tag < 0:
            r._next_curve += 1
            tag = r._next_curve
        else:
            r._next_curve = max(r._next_curve, int(tag))
        r._curves.append({
            "id": int(tag),
            "kind": "arc",
            "start": int(startTag),
            "end": int(endTag),
            "center": int(centerTag),
        })
        return int(tag)

    def addCurveLoop(self, curveTags: list[int], tag: int = -1) -> int:
        r = self._r
        if tag < 0:
            r._next_loop += 1
            tag = r._next_loop
        else:
            r._next_loop = max(r._next_loop, int(tag))
        r._loops.append({
            "id": int(tag),
            "curves": [int(c) for c in curveTags],
        })
        return int(tag)

    def addPlaneSurface(self, wireTags: list[int], tag: int = -1) -> int:
        r = self._r
        if tag < 0:
            r._next_surface += 1
            tag = r._next_surface
        else:
            r._next_surface = max(r._next_surface, int(tag))
        r._surfaces.append({
            "id": int(tag),
            "loops": [int(w) for w in wireTags],
        })
        return int(tag)

    def synchronize(self) -> None:
        return None


class _FieldApi:
    def __init__(self, recorder: MagnetoMeshRecorder) -> None:
        self._r = recorder

    def add(self, fieldType: str, tag: int = -1) -> int:
        r = self._r
        if tag < 0:
            r._next_field += 1
            tag = r._next_field
        else:
            r._next_field = max(r._next_field, int(tag))
        r._fields[int(tag)] = {"type": str(fieldType), "numbers": {}, "lists": {}}
        return int(tag)

    def setNumber(self, tag: int, option: str, value: float) -> None:
        self._r._fields[int(tag)]["numbers"][str(option)] = float(value)

    def setNumbers(self, tag: int, option: str, values: list[float] | list[int]) -> None:
        self._r._fields[int(tag)]["lists"][str(option)] = [int(v) for v in values]

    def setAsBackgroundMesh(self, tag: int) -> None:
        self._r._background_field = int(tag)


class _MeshApi:
    def __init__(self, recorder: MagnetoMeshRecorder) -> None:
        self._r = recorder
        self.field = _FieldApi(recorder)

    def setPeriodic(
        self,
        dim: int,
        tags: list[int],
        tagsMaster: list[int],
        affineTransform: list[float],
    ) -> None:
        affine = _extract_affine_2d(affineTransform)
        if len(tags) != len(tagsMaster):
            raise ValueError("setPeriodic tags and tagsMaster must have equal length")
        if int(dim) == 1:
            for slave, master in zip(tags, tagsMaster):
                self._r._periodic_curves.append({
                    "slave": int(slave),
                    "master": int(master),
                    "transform": affine,
                })
        elif int(dim) == 2:
            for slave, master in zip(tags, tagsMaster):
                self._r._periodic_surfaces.append({
                    "slave": int(slave),
                    "master": int(master),
                    "transform": affine,
                })

    def generate(self, dim: int = 2) -> None:
        _ = dim


class _ModelApi:
    def __init__(self, recorder: MagnetoMeshRecorder) -> None:
        self._r = recorder
        self.geo = _GeoApi(recorder)
        self.mesh = _MeshApi(recorder)

    def add(self, name: str) -> None:
        self._r._model_name = str(name)

    def addPhysicalGroup(self, dim: int, tags: list[int], tag: int = -1, name: str = "") -> int:
        _ = tag
        self._r._physical_groups.append((int(dim), [int(t) for t in tags], str(name)))
        return len(self._r._physical_groups)


class MagnetoMeshRecorder:
    """Per-call Gmsh API compatible geometry and sizing recorder."""

    def __init__(self) -> None:
        self._model_name: str = ""
        self._options: dict[str, float] = {}
        self._points: dict[int, dict[str, Any]] = {}
        self._point_order: list[int] = []
        self._curves: list[dict[str, Any]] = []
        self._loops: list[dict[str, Any]] = []
        self._surfaces: list[dict[str, Any]] = []
        self._fields: dict[int, dict[str, Any]] = {}
        self._background_field: int | None = None
        self._periodic_curves: list[dict[str, Any]] = []
        self._periodic_surfaces: list[dict[str, Any]] = []
        self._physical_groups: list[tuple[int, list[int], str]] = []
        self._next_point = 0
        self._next_curve = 0
        self._next_loop = 0
        self._next_surface = 0
        self._next_field = 0

        self.option = _OptionApi(self)
        self.model = _ModelApi(self)

    def _collect_threshold_fields(self, field_tag: int) -> list[dict[str, Any]]:
        entry = self._fields.get(field_tag)
        if entry is None:
            return []
        kind = entry["type"]
        if kind == "Min":
            out: list[dict[str, Any]] = []
            for child in entry["lists"].get("FieldsList", []):
                out.extend(self._collect_threshold_fields(int(child)))
            return out
        if kind == "Threshold":
            nums = entry["numbers"]
            in_tag = int(nums.get("InField", -1))
            dist = self._fields.get(in_tag)
            if dist is None or dist["type"] != "Distance":
                return []
            lists = dist["lists"]
            return [{
                "points": list(lists.get("PointsList", [])),
                "curves": list(lists.get("CurvesList", [])),
                "size_min": float(nums.get("SizeMin", 0.0)),
                "size_max": float(nums.get("SizeMax", 1.0e22)),
                "dist_min": float(nums.get("DistMin", 0.0)),
                "dist_max": float(nums.get("DistMax", 0.0)),
            }]
        return []

    def export_model(self, *, repeats: tuple[int, ...] = (), threads: int = 0) -> dict[str, Any]:
        """Export the recorded model as a ``magnetomesh::model::Model`` dict.

        ``repeats`` holds the pole and slot counts. Full circles then get a node
        count that shares no factor with them, so the poles' and slots' mesh
        errors cancel in the cogging torque instead of adding up.
        """
        fields: list[dict[str, Any]] = []
        if self._background_field is not None:
            fields = self._collect_threshold_fields(self._background_field)

        opts = self._options
        size_min = float(opts.get("Mesh.MeshSizeMin", 0.0))
        size_max = float(opts.get("Mesh.MeshSizeMax", 1.0e22))
        size_from_points = bool(opts.get("Mesh.MeshSizeFromPoints", 1.0) != 0.0)
        extend_from_boundary = bool(opts.get("Mesh.MeshSizeExtendFromBoundary", 1.0) != 0.0)

        return {
            "points": [self._points[tag] for tag in self._point_order],
            "curves": self._curves,
            "loops": self._loops,
            "surfaces": self._surfaces,
            "fields": fields,
            "periodic_curves": self._periodic_curves,
            "periodic_surfaces": self._periodic_surfaces,
            "options": {
                "size_min": size_min,
                "size_max": size_max,
                "size_from_points": size_from_points,
                "extend_from_boundary": extend_from_boundary,
                "smoothing": 2,
                "min_circle_nodes": 7,
                "max_growth": 0.5,
                "repeats": [int(count) for count in repeats],
                "threads": max(0, int(threads)),
            },
        }
