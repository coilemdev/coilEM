"""One solved field as the few arrays a drawing of it needs.

While the field plays, a zoomed view and the magnifier draw every position from
its solved elements. The numerical frame is 10 to 25 MB of JSON for that, most of it text
the drawing does not use. This is the same field in about a tenth of the bytes:

- a little-endian uint32, the header's length, then the header: JSON padded
  with spaces so that the arrays start on a multiple of four bytes;
- ``nodes`` x, y pairs in mm (float32) and ``triangles`` node triples (uint32);
- each element's |B| in tesla and, when ``directions`` is true, its Bx and
  then its By (float32);
- the field lines' segments as x1, y1, x2, y2 in mm, level after level, then
  the |B| of each (float32). ``levels`` holds every level's segment count.

A value the solve left out is NaN.
"""

from __future__ import annotations

import json
import struct
from typing import Any

import numpy as np

SCHEMA_VERSION = "coilem.field_drawing.v1"
MEDIA_TYPE = "application/octet-stream"


def _floats(values: Any, shape: tuple[int, ...], name: str) -> np.ndarray:
    # A None becomes NaN; rows of another width, or too few of them, are refused.
    try:
        array = np.asarray(values, dtype="<f4")
    except (TypeError, ValueError) as exc:
        raise ValueError(f"field drawing: {name} are not numbers") from exc
    if array.size == 0 and 0 in shape:
        return np.zeros(shape, dtype="<f4")
    if array.shape != shape:
        raise ValueError(f"field drawing: {name} do not match the mesh")
    return array


def _count(values: Any) -> int:
    return 0 if values is None else len(values)


def encode_field_drawing(plot: dict[str, Any]) -> bytes:
    """Return a field plot's drawing arrays; ValueError when it has no drawable mesh.

    The plot's numbers may be lists or numpy arrays.
    """

    nodes, triangles = plot.get("nodes_mm"), plot.get("triangles")
    if not _count(nodes) or not _count(triangles):
        raise ValueError("field drawing: the frame has no mesh")
    node_array = _floats(nodes, (len(nodes), 2), "nodes")
    triangle_array = np.asarray(triangles, dtype=np.int64)
    if triangle_array.shape != (len(triangles), 3) or triangle_array.min() < 0 or triangle_array.max() >= len(nodes):
        raise ValueError("field drawing: triangles do not match the nodes")
    count = len(triangles)
    arrays = [node_array, triangle_array.astype("<u4"), _floats(plot.get("element_b_mag_t"), (count,), "element fluxes")]
    bx, by = plot.get("element_bx_t"), plot.get("element_by_t")
    directions = _count(bx) > 0 and _count(by) > 0
    if directions:
        arrays += [_floats(bx, (count,), "element Bx"), _floats(by, (count,), "element By")]

    levels: list[int] = []
    strengths: list[np.ndarray] = []
    for level in plot.get("contour_levels") or []:
        segments, fluxes = level.get("segments_mm"), level.get("segment_b_mag_t")
        length = _count(segments)
        levels.append(length)
        arrays.append(_floats([] if length == 0 else segments, (length, 4), "field-line segments"))
        strengths.append(
            _floats(fluxes, (length,), "field-line fluxes")
            if length and _count(fluxes) == length
            else np.full(length, np.nan, dtype="<f4")
        )
    header = json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "nodes": len(nodes),
            "triangles": count,
            "directions": directions,
            "levels": levels,
        },
        separators=(",", ":"),
    ).encode("ascii")
    header += b" " * (-len(header) % 4)
    return b"".join([struct.pack("<I", len(header)), header, *(array.tobytes() for array in (*arrays, *strengths))])
