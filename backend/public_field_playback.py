"""Layered, publication-safe solved-field playback artifacts.

The native solver writes exact numerical JSON frames for diagnostics,
post-processing, and resolution-independent inspection. Browser playback uses
independently toggleable high-resolution raster layers so animation does not
need to download or rasterize those full arrays. Flat geometry, heatmap and
mesh layers use lossless WebP (the same pixels as PNG at well under half the
size); the field-arrow layer uses lossy WebP, which its antialiased edges
compress far better than lossless.

One numerical frame is retained for every raster frame behind the lazy
field-frame endpoint. This keeps animation network usage lightweight while
allowing every stopped frame—not only the first angle—to switch back to exact
solver geometry when the user zooms. The retained 1536px layers and exact
frames make these artifacts deliberately larger than the former compact
pyramid; solve-cache cleanup and the durable workspace's configurable 10 GiB
limit bound storage.
"""

from __future__ import annotations

import json
import math
import os
from concurrent.futures import Executor, ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path
from typing import Any, Literal

import numpy as np

from backend import field_frame_codec
from backend.field_artifacts import (
    encode_solve_cache_artifact_id,
    read_field_line_frame_artifact,
    resolve_solve_cache_artifact_id,
)
from backend.public_field_playback_contract import (
    PLAYBACK_ENCODING_LAYERED_RASTER,
    PLAYBACK_SCHEMA_V2,
    validate_field_playback_v2,
)

PLAYBACK_SCHEMA = PLAYBACK_SCHEMA_V2
PLAYBACK_ENCODING = PLAYBACK_ENCODING_LAYERED_RASTER
PLAYBACK_SIZE_PX = 1536
PLAYBACK_STYLE_REFERENCE_SIZE_PX = 768
PLAYBACK_DIRECTION_CUE_TARGET = 32
PLAYBACK_DIRECTION_CUE_LIMIT = 48
# The contour statistics and direction cues describe every second contour level.
PLAYBACK_CONTOUR_LEVEL_STRIDE = 2
# v4 drew small B arrows in the lines layer in place of flux lines; v5 thins them.
# v8 adds a flux-lines layer beside the arrows, so earlier playbacks are drawn again.
# v9 spaces the flux-line heads across the image instead of by segment count.
PLAYBACK_RENDERER_REVISION = "medium-b-arrows-mesh-fixed-flux-scale-stator-0p5t-flux-lines-v9"
# Field arrows: the viewer draws the same ones from an exact frame
# (frontend/src/public/fieldArrows.ts); tests hold these constants equal. The
# images carry the Medium spacing; a paused frame draws Low or High itself.
FIELD_ARROW_SPACING_FRACTION = {"low": 1 / 24, "medium": 1 / 34, "high": 1 / 48}
FIELD_ARROW_LENGTH_FRACTION = 0.64
# Shaft half-width, head half-width and dark rim, as shares of the arrow's length.
FIELD_ARROW_SHAFT_HALF_WIDTH = 0.045
FIELD_ARROW_HEAD_HALF_WIDTH = 0.18
FIELD_ARROW_RIM = 0.055
FIELD_ARROW_RING_OFFSET = {"primary": 0.5, "pm": 1.0}
# Fading is a share of each field's strong |B| (its 95th-percentile element),
# so the stator's field alone reads as clearly as the resultant.
FIELD_ARROW_REFERENCE_PERCENTILE = 0.95
FIELD_ARROW_HIDE_BELOW_SHARE = 0.015
FIELD_ARROW_MIN_T = 1e-4
FIELD_ARROW_OPACITY_STEPS = ((0.07, 0.35), (0.2, 0.65), (math.inf, 1.0))
# Light arrows with a dark rim (rgba(3,7,15,.82)); the viewer tints the light
# part to the PM or stator colour where a view needs it.
_ARROW_FILL = (248, 250, 252)
_ARROW_HALO = (3, 7, 15, 209)
# Drawn at twice the size and reduced, for smooth edges.
_ARROW_SUPERSAMPLE = 2
_PLAYBACK_PROCESS_MIN_FRAMES = 8
_PLAYBACK_MAX_PROCESSES = 8
# View box, pixel mapper and (triangle index, pixel-space corners) pairs.
_DrawableGeometry = tuple[tuple[float, float, float, float], Any, "list[tuple[int, list[tuple[float, float]]]] | range"]
_HEAT_COLORS = (
    (20, 42, 97, 255),
    (24, 85, 167, 255),
    (27, 142, 183, 255),
    (42, 182, 115, 255),
    (167, 200, 58, 255),
    (241, 194, 50, 255),
    (245, 139, 36, 255),
    (220, 61, 61, 255),
)
# One flux-density scale for every frame, rotor position and design: the eight
# colours span 0–2.0 T and anything above is magenta. A per-frame minimum to
# maximum let a single sharp-corner element (2.6 T in the example motor, where
# 99% of the steel is below 1.4 T) set the top and squash the steel into the
# lower colours. The browser uses the same scale (frontend fluxColorScale.ts).
FLUX_SCALE_MAX_T = 2.0
_FLUX_OVER_RANGE_COLOR = (244, 60, 245, 255)
FLUX_COLOR_SCALE = {
    "kind": "fixed",
    "min": 0.0,
    "max": FLUX_SCALE_MAX_T,
    "over_range_color": "#f43cf5",
}
# The stator-only field is a few tenths of a tesla, nearly all the lowest colour on 0-2 T (#348). Its
# view has a fixed scale of its own; the browser uses the same (fluxColorScale.ts STATOR_FIELD_SCALE_MAX_T).
STATOR_FIELD_SCALE_MAX_T = 0.5
STATOR_FLUX_COLOR_SCALE = {**FLUX_COLOR_SCALE, "max": STATOR_FIELD_SCALE_MAX_T}

PlaybackMode = Literal["resultant_pm", "armature"]


def _payload(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        dumped = value.model_dump(mode="json")
        return dumped if isinstance(dumped, dict) else {}
    return dict(value) if isinstance(value, dict) else {}


def _artifact_id(frame: Any) -> str | None:
    payload = _payload(frame)
    for key in ("full_field_frame_artifact", "field_frame_artifact"):
        artifact = _payload(payload.get(key))
        value = artifact.get("artifact_id")
        if isinstance(value, str) and value:
            return value
    return None


def _load_frame(artifact_id: str) -> tuple[Path, dict[str, Any]]:
    path = resolve_solve_cache_artifact_id(artifact_id)
    if (
        not path.is_file()
        or path.parent.name != "field_line_frames"
        or not path.name.endswith((".json.gz", field_frame_codec.SUFFIX))
    ):
        raise ValueError("field playback source is not a numerical field frame")
    artifact = read_field_line_frame_artifact(path)
    frame = artifact.get("field_line_frame")
    if not isinstance(frame, dict):
        raise ValueError("field playback source has no field frame")
    return path, frame


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _view_geometry(plot: dict[str, Any]) -> tuple[
    list[list[float]],
    tuple[float, float, float, float],
]:
    nodes: list[list[float]] = []
    for raw_node in plot.get("nodes_mm") or []:
        if not isinstance(raw_node, list) or len(raw_node) < 2:
            nodes.append([])
            continue
        x = _finite_number(raw_node[0])
        y = _finite_number(raw_node[1])
        nodes.append([x, y] if x is not None and y is not None else [])
    valid_nodes = [node for node in nodes if len(node) == 2]
    if not valid_nodes:
        raise ValueError("field playback source has no drawable nodes")
    min_x = min(node[0] for node in valid_nodes)
    max_x = max(node[0] for node in valid_nodes)
    min_y = min(node[1] for node in valid_nodes)
    max_y = max(node[1] for node in valid_nodes)
    width = max(max_x - min_x, 1.0)
    height = max(max_y - min_y, 1.0)
    padding = max(width, height) * 0.025
    return nodes, (
        min_x - padding,
        -max_y - padding,
        width + padding * 2.0,
        height + padding * 2.0,
    )


def _pixel_mapper(
    view_box: tuple[float, float, float, float],
    *,
    size_px: int = PLAYBACK_SIZE_PX,
) -> Any:
    view_x, view_y, view_width, view_height = view_box
    scale = min(size_px / view_width, size_px / view_height)
    offset_x = (size_px - view_width * scale) / 2.0
    offset_y = (size_px - view_height * scale) / 2.0

    def point(x: float, y: float) -> tuple[float, float]:
        return (
            offset_x + (x - view_x) * scale,
            offset_y + (-y - view_y) * scale,
        )

    return point


def _triangles(
    plot: dict[str, Any],
    nodes: list[list[float]],
) -> list[tuple[int, list[tuple[float, float]]]]:
    valid: list[tuple[int, list[tuple[float, float]]]] = []
    for index, triangle in enumerate(plot.get("triangles") or []):
        if not isinstance(triangle, list) or len(triangle) != 3:
            continue
        try:
            points = [nodes[int(node_index)] for node_index in triangle]
        except (IndexError, TypeError, ValueError):
            continue
        if any(len(point) != 2 for point in points):
            continue
        valid.append((index, [(point[0], point[1]) for point in points]))
    return valid


def _drawable_triangle_count(plot: dict[str, Any], nodes: list[list[float]]) -> int:
    """``len(_triangles(plot, nodes))`` without building the triangles."""

    drawable = [len(node) == 2 for node in nodes]
    count = 0
    for triangle in plot.get("triangles") or []:
        if not isinstance(triangle, list) or len(triangle) != 3:
            continue
        try:
            count += drawable[int(triangle[0])] and drawable[int(triangle[1])] and drawable[int(triangle[2])]
        except (IndexError, TypeError, ValueError):
            continue
    return count


def _drawable_geometry(plot: dict[str, Any], *, draw: bool = True) -> _DrawableGeometry:
    """Return a plot's view box, pixel mapper and drawable triangles.

    With ``draw`` False only their number is wanted (a frame described now and
    drawn later), so the triangles are a ``range`` of that length.
    """

    nodes, view_box = _view_geometry(plot)
    triangles = _triangles(plot, nodes) if draw else range(_drawable_triangle_count(plot, nodes))
    if not triangles:
        raise ValueError("field playback source has no drawable triangles")
    return view_box, _pixel_mapper(view_box), triangles


def _contour_levels(
    plot: dict[str, Any],
    *,
    level_stride: int = 1,
) -> list[dict[str, Any]]:
    stride = max(1, int(level_stride))
    return [
        level
        for index, level in enumerate(plot.get("contour_levels") or [])
        if index % stride == 0 and isinstance(level, dict)
    ]


def _contour_segments(
    plot: dict[str, Any],
    *,
    level_stride: int = 1,
) -> list[tuple[float, float, float, float]]:
    segments: list[tuple[float, float, float, float]] = []
    for level in _contour_levels(plot, level_stride=level_stride):
        for segment in level.get("segments_mm") or []:
            if not isinstance(segment, list) or len(segment) < 4:
                continue
            values = [_finite_number(value) for value in segment[:4]]
            if any(value is None for value in values):
                continue
            segments.append((values[0], values[1], values[2], values[3]))  # type: ignore[arg-type]
    return segments


def _direction_cues(
    plot: dict[str, Any],
    *,
    level_stride: int = 1,
) -> list[dict[str, float]]:
    """Sample physics-derived B-vector cues without retaining full contour arrays."""

    candidates_by_level: list[list[dict[str, float]]] = []
    for level in _contour_levels(plot, level_stride=level_stride):
        if not isinstance(level, dict):
            continue
        segments = level.get("segments_mm") or []
        bx_values = level.get("segment_bx_t") or []
        by_values = level.get("segment_by_t") or []
        magnitude_values = level.get("segment_b_mag_t") or []
        candidates: list[dict[str, float]] = []
        for index, segment in enumerate(segments):
            if (
                not isinstance(segment, list)
                or len(segment) < 4
                or index >= len(bx_values)
                or index >= len(by_values)
            ):
                continue
            coordinates = [_finite_number(value) for value in segment[:4]]
            bx = _finite_number(bx_values[index])
            by = _finite_number(by_values[index])
            if any(value is None for value in coordinates) or bx is None or by is None:
                continue
            vector_length = math.hypot(bx, by)
            if vector_length <= 1e-12:
                continue
            magnitude = (
                _finite_number(magnitude_values[index])
                if index < len(magnitude_values)
                else vector_length
            )
            x1, y1, x2, y2 = coordinates
            candidates.append(
                {
                    "x": round((x1 + x2) * 0.5, 4),  # type: ignore[operator]
                    "y": round((y1 + y2) * 0.5, 4),  # type: ignore[operator]
                    "dx": round(bx / vector_length, 6),
                    "dy": round(by / vector_length, 6),
                    "magnitude": round(
                        magnitude if magnitude is not None else vector_length,
                        6,
                    ),
                }
            )
        if candidates:
            candidates_by_level.append(candidates)

    if not candidates_by_level:
        return []

    target = min(
        PLAYBACK_DIRECTION_CUE_LIMIT,
        max(1, PLAYBACK_DIRECTION_CUE_TARGET),
    )
    per_level = max(1, target // len(candidates_by_level))
    selected: list[dict[str, float]] = []
    selected_ids: set[int] = set()
    for candidates in candidates_by_level:
        count = min(per_level, len(candidates))
        if count == 1:
            indices = [len(candidates) // 2]
        else:
            indices = [
                round(index * (len(candidates) - 1) / (count - 1))
                for index in range(count)
            ]
        for index in indices:
            candidate = candidates[index]
            selected.append(candidate)
            selected_ids.add(id(candidate))

    remaining = [
        candidate
        for candidates in candidates_by_level
        for candidate in candidates
        if id(candidate) not in selected_ids
    ]
    if remaining and len(selected) < target:
        needed = min(target - len(selected), len(remaining))
        if needed == 1:
            fill_indices = [len(remaining) // 2]
        else:
            fill_indices = [
                round(index * (len(remaining) - 1) / (needed - 1))
                for index in range(needed)
            ]
        selected.extend(remaining[index] for index in fill_indices)
    return selected[:target]


def _save_webp(image: Any, path: Path, *, quality: int) -> dict[str, Any]:
    temporary = path.with_name(f".{path.name}.tmp")
    image.save(
        temporary,
        format="WEBP",
        quality=quality,
        method=2,
        exact=True,
    )
    temporary.replace(path)
    return {
        "artifact_id": encode_solve_cache_artifact_id(path),
        "media_type": "image/webp",
        "byte_count": path.stat().st_size,
    }


def _save_lossless_webp(image: Any, path: Path) -> dict[str, Any]:
    temporary = path.with_name(f".{path.name}.tmp")
    # Lossless WebP keeps every pixel. Its fastest setting writes these 1536 px
    # layers in about half of PNG level 3's time at 44% of the bytes; the
    # slower settings shrink them only a little more.
    image.save(
        temporary,
        format="WEBP",
        lossless=True,
        quality=0,
        method=0,
        exact=True,
    )
    temporary.replace(path)
    return {
        "artifact_id": encode_solve_cache_artifact_id(path),
        "media_type": "image/webp",
        "byte_count": path.stat().st_size,
    }


def _render_base(
    image_module: Any,
    image_draw_module: Any,
    triangles: list[tuple[int, list[tuple[float, float]]]],
    point: Any,
    *,
    size_px: int = PLAYBACK_SIZE_PX,
) -> Any:
    image = image_module.new(
        "RGBA",
        (size_px, size_px),
        (0, 0, 0, 0),
    )
    draw = image_draw_module.Draw(image, "RGBA")
    for _, triangle in triangles:
        pixels = [point(x, y) for x, y in triangle]
        draw.polygon(pixels, fill=(32, 39, 51, 255), outline=(47, 57, 72, 105))
    return image


def _render_mesh(
    image_module: Any,
    image_draw_module: Any,
    triangles: list[tuple[int, list[tuple[float, float]]]],
    point: Any,
    *,
    size_px: int = PLAYBACK_SIZE_PX,
) -> Any:
    """Render solver-element edges on a transparent layer.

    Keeping this separate from the geometry and scalar layers lets the public
    viewer place the triangulation above the flux-density heatmap.
    """

    image = image_module.new(
        "RGBA",
        (size_px, size_px),
        (0, 0, 0, 0),
    )
    draw = image_draw_module.Draw(image, "RGBA")
    line_scale = size_px / PLAYBACK_STYLE_REFERENCE_SIZE_PX
    for _, triangle in triangles:
        pixels = [point(x, y) for x, y in triangle]
        draw.line(
            [*pixels, pixels[0]],
            fill=(203, 213, 225, 105),
            width=max(1, round(0.65 * line_scale)),
            joint="curve",
        )
    return image


def _flux_color(value: float, scale_max_t: float = FLUX_SCALE_MAX_T) -> tuple[int, int, int, int]:
    if value > scale_max_t:
        return _FLUX_OVER_RANGE_COLOR
    bucket = int((max(0.0, value) / scale_max_t) * len(_HEAT_COLORS))
    return _HEAT_COLORS[min(len(_HEAT_COLORS) - 1, bucket)]


def _heat_range(plot: dict[str, Any]) -> tuple[float, float]:
    """The flux-density data range a heat layer's legend reports."""

    finite_values = [
        number
        for value in plot.get("element_b_mag_t") or []
        if (number := _finite_number(value)) is not None
    ]
    # The data range is still reported (the legend's min and max, and the peak
    # readout); the colours use the fixed scale.
    return min(finite_values, default=0.0), max(finite_values, default=0.0)


def _deferred_image_ref(path: Path) -> dict[str, Any]:
    """A playback image that will be drawn later, under this name: its size is not known yet."""

    return {
        "artifact_id": encode_solve_cache_artifact_id(path),
        "media_type": "image/webp",
        "byte_count": None,
    }


def _render_heat(
    image_module: Any,
    image_draw_module: Any,
    plot: dict[str, Any],
    triangles: list[tuple[int, list[tuple[float, float]]]],
    point: Any,
    *,
    size_px: int = PLAYBACK_SIZE_PX,
    scale_max_t: float = FLUX_SCALE_MAX_T,
) -> tuple[Any, float, float]:
    values = plot.get("element_b_mag_t") or []
    min_b, max_b = _heat_range(plot)
    image = image_module.new(
        "RGBA",
        (size_px, size_px),
        (0, 0, 0, 0),
    )
    draw = image_draw_module.Draw(image, "RGBA")
    for index, triangle in triangles:
        if index >= len(values):
            continue
        value = _finite_number(values[index])
        if value is None:
            continue
        draw.polygon(
            [point(x, y) for x, y in triangle],
            fill=_flux_color(value, scale_max_t),
        )
    return image, min_b, max_b


@dataclass(frozen=True, slots=True)
class _ArrowMesh:
    """A plot's elements indexed for finding the one under a point (FieldArrowMesh in fieldArrows.ts)."""

    xs: list[float]
    ys: list[float]
    corners: list[list[int]]
    bx: list[float]
    by: list[float]
    min_x: float
    min_y: float
    cell: float
    columns: int
    rows: int
    # Elements whose bounding box meets cell c are cell_items[cell_start[c]:cell_start[c + 1]].
    cell_start: list[int]
    cell_items: list[int]
    max_radius: float
    # The field's strong |B| (T), which the fading is a share of.
    reference_t: float


def _arrow_mesh(plot: dict[str, Any]) -> _ArrowMesh | None:
    """Index a plot's usable elements (finite corners and B); None when there are none."""

    raw_nodes = plot.get("nodes_mm") or []
    raw_triangles = plot.get("triangles") or []
    raw_bx = plot.get("element_bx_t")
    raw_by = plot.get("element_by_t")
    if not raw_nodes or not raw_triangles or not isinstance(raw_bx, list) or not isinstance(raw_by, list):
        return None
    nodes = np.full((len(raw_nodes), 2), np.nan)
    for index, node in enumerate(raw_nodes):
        if isinstance(node, (list, tuple)) and len(node) >= 2:
            x, y = _finite_number(node[0]), _finite_number(node[1])
            if x is not None and y is not None:
                nodes[index] = (x, y)
    try:
        triangles = np.asarray(raw_triangles, dtype=np.int64)
    except (TypeError, ValueError):
        return None
    if triangles.ndim != 2 or triangles.shape[1] != 3:
        return None
    count = len(triangles)
    bx = np.full(count, np.nan)
    by = np.full(count, np.nan)
    for target, values in ((bx, raw_bx), (by, raw_by)):
        for index, value in enumerate(values[:count]):
            number = _finite_number(value)
            if number is not None:
                target[index] = number
    in_range = np.all((triangles >= 0) & (triangles < len(nodes)), axis=1)
    safe = np.where(in_range[:, None], triangles, 0)
    corners_xy = nodes[safe]  # (count, 3, 2)
    usable = in_range & np.all(np.isfinite(corners_xy), axis=(1, 2)) & np.isfinite(bx) & np.isfinite(by)
    if not np.any(usable):
        return None
    triangles, corners_xy, bx, by = triangles[usable], corners_xy[usable], bx[usable], by[usable]
    finite_nodes = nodes[np.all(np.isfinite(nodes), axis=1)]
    max_radius = float(np.max(np.hypot(finite_nodes[:, 0], finite_nodes[:, 1])))
    low = corners_xy.min(axis=1)
    high = corners_xy.max(axis=1)
    min_x, min_y = float(low[:, 0].min()), float(low[:, 1].min())
    width = max(float(high[:, 0].max()) - min_x, 1e-9)
    height = max(float(high[:, 1].max()) - min_y, 1e-9)
    usable_count = len(triangles)
    # About two elements per cell on average; large elements span several.
    cell = max(math.sqrt(width * height / usable_count) * 1.4, 1e-6)
    columns = max(1, math.ceil(width / cell))
    rows = max(1, math.ceil(height / cell))
    column0 = np.clip(np.floor((low[:, 0] - min_x) / cell), 0, columns - 1).astype(np.int64)
    column1 = np.clip(np.floor((high[:, 0] - min_x) / cell), 0, columns - 1).astype(np.int64)
    row0 = np.clip(np.floor((low[:, 1] - min_y) / cell), 0, rows - 1).astype(np.int64)
    row1 = np.clip(np.floor((high[:, 1] - min_y) / cell), 0, rows - 1).astype(np.int64)
    span_columns = column1 - column0 + 1
    spans = span_columns * (row1 - row0 + 1)
    elements = np.repeat(np.arange(usable_count), spans)
    within = np.arange(int(spans.sum())) - np.repeat(np.cumsum(spans) - spans, spans)
    cells = (row0[elements] + within // span_columns[elements]) * columns + column0[elements] + within % span_columns[elements]
    order = np.argsort(cells, kind="stable")
    magnitudes = np.sort(np.hypot(bx, by))
    cell_start = np.zeros(columns * rows + 1, dtype=np.int64)
    cell_start[1:] = np.cumsum(np.bincount(cells, minlength=columns * rows))
    return _ArrowMesh(
        xs=nodes[:, 0].tolist(),
        ys=nodes[:, 1].tolist(),
        corners=triangles.tolist(),
        bx=bx.tolist(),
        by=by.tolist(),
        min_x=min_x,
        min_y=min_y,
        cell=cell,
        columns=columns,
        rows=rows,
        cell_start=cell_start.tolist(),
        cell_items=elements[order].tolist(),
        max_radius=max_radius,
        reference_t=float(magnitudes[math.floor(FIELD_ARROW_REFERENCE_PERCENTILE * (usable_count - 1))]),
    )


def _locate_arrow_element(mesh: _ArrowMesh, x: float, y: float) -> int:
    """The usable element under a point, or -1 outside the mesh."""

    column = math.floor((x - mesh.min_x) / mesh.cell)
    row = math.floor((y - mesh.min_y) / mesh.cell)
    # The bounding box's far edges fall in the last cell.
    if not (0 <= column <= mesh.columns and 0 <= row <= mesh.rows):
        return -1
    cell = min(mesh.rows - 1, row) * mesh.columns + min(mesh.columns - 1, column)
    xs, ys = mesh.xs, mesh.ys
    for element in mesh.cell_items[mesh.cell_start[cell] : mesh.cell_start[cell + 1]]:
        a, b, c = mesh.corners[element]
        denominator = (ys[b] - ys[c]) * (xs[a] - xs[c]) + (xs[c] - xs[b]) * (ys[a] - ys[c])
        if abs(denominator) <= 1e-18:
            continue
        first = ((ys[b] - ys[c]) * (x - xs[c]) + (xs[c] - xs[b]) * (y - ys[c])) / denominator
        second = ((ys[c] - ys[a]) * (x - xs[c]) + (xs[a] - xs[c]) * (y - ys[c])) / denominator
        if first >= -1e-9 and second >= -1e-9 and 1 - first - second >= -1e-9:
            return element
    return -1


def _sample_field_arrows(mesh: _ArrowMesh, spacing: float, ring_offset: float) -> list[tuple[float, float, float, float, float, float]]:
    """(x, y, ux, uy, |B|, opacity) on rings at (k + ring_offset) * spacing, as fieldArrows.ts samples them."""

    arrows: list[tuple[float, float, float, float, float, float]] = []
    if not spacing > 0:
        return arrows
    last_ring = math.floor(mesh.max_radius / spacing - ring_offset)
    for ring in range(0, last_ring + 1):
        radius = (ring + ring_offset) * spacing
        if radius <= 0:
            continue
        # JavaScript's Math.round, not Python's round-half-to-even.
        count = max(1, math.floor(2 * math.pi * radius / spacing + 0.5))
        step = 2 * math.pi / count
        phase = (ring % 2) * step / 2
        for index in range(count):
            angle = phase + index * step
            x = radius * math.cos(angle)
            y = radius * math.sin(angle)
            element = _locate_arrow_element(mesh, x, y)
            if element < 0:
                continue
            bx, by = mesh.bx[element], mesh.by[element]
            magnitude = math.hypot(bx, by)
            opacity = _field_arrow_opacity(magnitude, mesh.reference_t)
            if opacity <= 0:
                continue
            arrows.append((x, y, bx / magnitude, by / magnitude, magnitude, opacity))
    return arrows


def _field_arrow_opacity(magnitude: float, reference_t: float) -> float:
    """fieldArrowOpacity: 0 to leave the arrow out, else by its share of the field's strong |B|."""

    if not magnitude >= max(FIELD_ARROW_MIN_T, FIELD_ARROW_HIDE_BELOW_SHARE * reference_t):
        return 0.0
    share = magnitude / reference_t
    return next(opacity for upper, opacity in FIELD_ARROW_OPACITY_STEPS if share < upper)


def _arrow_outline(
    centre: tuple[float, float],
    direction: tuple[float, float],
    length: float,
    shaft_half_width: float,
) -> list[tuple[float, float]]:
    """One arrow's outline in pixels (y down), as fieldArrowOutline draws it."""

    ux, uy = direction
    nx, ny = -uy, ux
    cx, cy = centre
    tail, tip = -length / 2, length / 2
    head_base = tip - length * 0.4
    head_half_width = max(length * FIELD_ARROW_HEAD_HALF_WIDTH, shaft_half_width * 2.2)

    def point(along: float, across: float) -> tuple[float, float]:
        return (cx + ux * along + nx * across, cy + uy * along + ny * across)

    return [
        point(tail, -shaft_half_width),
        point(head_base, -shaft_half_width),
        point(head_base, -head_half_width),
        point(tip, 0.0),
        point(head_base, head_half_width),
        point(head_base, shaft_half_width),
        point(tail, shaft_half_width),
    ]


def _offset_outline(outline: list[tuple[float, float]], distance: float) -> list[tuple[float, float]]:
    """The outline moved outward by ``distance`` along each corner's mitre (offsetFieldArrowOutline)."""

    count = len(outline)
    twice_area = sum(
        x * outline[(index + 1) % count][1] - outline[(index + 1) % count][0] * y
        for index, (x, y) in enumerate(outline)
    )
    sign = 1.0 if twice_area >= 0 else -1.0

    def normal(start: tuple[float, float], end: tuple[float, float]) -> tuple[float, float]:
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = math.hypot(dx, dy) or 1.0
        return sign * dy / length, -sign * dx / length

    offset: list[tuple[float, float]] = []
    for index, point in enumerate(outline):
        ax, ay = normal(outline[index - 1], point)
        bx, by = normal(point, outline[(index + 1) % count])
        factor = distance / max(1 + ax * bx + ay * by, 2 / 9)
        offset.append((point[0] + (ax + bx) * factor, point[1] + (ay + by) * factor))
    return offset


def _render_arrows(
    image_module: Any,
    image_draw_module: Any,
    plot: dict[str, Any],
    view_box: tuple[float, float, float, float],
    *,
    ring_offset: float,
    size_px: int = PLAYBACK_SIZE_PX,
) -> Any:
    """The field-arrow layer at the Medium spacing (transparent where the plot has no B)."""

    mesh = _arrow_mesh(plot)
    if mesh is None:
        return image_module.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
    spacing = max(view_box[2], view_box[3]) * FIELD_ARROW_SPACING_FRACTION["medium"]
    arrows = _sample_field_arrows(mesh, spacing, ring_offset)
    drawn_px = size_px * _ARROW_SUPERSAMPLE
    point = _pixel_mapper(view_box, size_px=drawn_px)
    pixels_per_mm = min(drawn_px / view_box[2], drawn_px / view_box[3])
    length = spacing * FIELD_ARROW_LENGTH_FRACTION * pixels_per_mm
    # fieldArrowWidths, with one output pixel being _ARROW_SUPERSAMPLE drawn ones.
    shaft_half_width = max(length * FIELD_ARROW_SHAFT_HALF_WIDTH, 0.55 * _ARROW_SUPERSAMPLE)
    rim = max(length * FIELD_ARROW_RIM, 0.8 * _ARROW_SUPERSAMPLE)
    image = image_module.new("RGBA", (drawn_px, drawn_px), (0, 0, 0, 0))
    draw = image_draw_module.Draw(image, "RGBA")
    by_opacity: dict[float, list[tuple[float, float, float, float, float, float]]] = {}
    for arrow in arrows:
        by_opacity.setdefault(arrow[5], []).append(arrow)
    for opacity in sorted(by_opacity):
        halo = (*_ARROW_HALO[:3], round(_ARROW_HALO[3] * opacity))
        fill = (*_ARROW_FILL, round(255 * opacity))
        for x, y, ux, uy, _, _ in by_opacity[opacity]:
            # Pixels run down the image, so the direction's y turns over.
            outline = _arrow_outline(point(x, y), (ux, -uy), length, shaft_half_width)
            draw.polygon(_offset_outline(outline, rim), fill=halo)
            draw.polygon(outline, fill=fill)
    return image.resize((size_px, size_px), image_module.Resampling.BOX)


def field_arrow_layer(plot: dict[str, Any], view_box: tuple[float, float, float, float], size_px: int) -> Any:
    """The app's B arrows for one stored plot, as an RGBA layer over a square view (x, -y, width, height in mm).

    The PDF draws its field page with these, so a report shows what the app shows (#348).
    """
    from PIL import Image, ImageDraw

    return _render_arrows(Image, ImageDraw, plot, view_box, ring_offset=FIELD_ARROW_RING_OFFSET["primary"], size_px=size_px)


# Flux lines: the stored equal-A_z contours, each one a closed path the flux
# follows. White with a thin dark rim, and a few heads for direction.
FLUX_LINE_WIDTH_PX = 4
FLUX_LINE_RIM_PX = 1
FLUX_LINE_HEAD_PX = 13.0
# Heads sit near the points of a staggered grid with this spacing, as a share of
# the image's side: at most one per point, and only where a line passes within
# FLUX_LINE_HEAD_REACH of it (a share of the spacing). Their number then follows
# the picture and not the mesh, which put a head on every 48th segment and
# crowded them where the elements are small. The grid is fixed in the image, so
# the heads stay about where they are from one playback frame to the next.
FLUX_LINE_HEAD_SPACING_SHARE = 1.0 / 9.0
FLUX_LINE_HEAD_REACH = 0.35
FLUX_LINE_MIN_LEVEL_SHARE = 0.03
_FLUX_LINE_COLOR = (255, 255, 255, 255)
_FLUX_LINE_RIM_COLOR = (3, 7, 15, 150)


def _flux_line_heads(
    candidates: list[tuple[float, float, float, float]],
    size_px: int,
) -> list[tuple[float, float, float, float]]:
    """The (x, y, ux, uy) segment midpoints that carry a head: the nearest one to each grid point within reach."""

    spacing = size_px * FLUX_LINE_HEAD_SPACING_SHARE
    reach_squared = (spacing * FLUX_LINE_HEAD_REACH) ** 2
    nearest: dict[tuple[int, int], tuple[float, tuple[float, float, float, float]]] = {}
    for candidate in candidates:
        x, y = candidate[0], candidate[1]
        row = math.floor(y / spacing)
        # Every second row is moved half a spacing, so the heads do not line up in columns.
        shift = spacing / 2.0 if row % 2 else 0.0
        column = math.floor((x + shift) / spacing)
        distance_squared = ((column + 0.5) * spacing - shift - x) ** 2 + ((row + 0.5) * spacing - y) ** 2
        if distance_squared > reach_squared:
            continue
        held = nearest.get((row, column))
        if held is None or distance_squared < held[0]:
            nearest[(row, column)] = (distance_squared, candidate)
    return [nearest[key][1] for key in sorted(nearest)]


def _render_flux_lines(
    image_module: Any,
    image_draw_module: Any,
    plot: dict[str, Any],
    point: Any,
    *,
    size_px: int = PLAYBACK_SIZE_PX,
) -> Any:
    """The connected flux lines of one plot, on a transparent layer."""

    image = image_module.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
    draw = image_draw_module.Draw(image, "RGBA")
    lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
    head_candidates: list[tuple[float, float, float, float]] = []
    levels = _contour_levels(plot)
    strongest = max((abs(_finite_number(level.get("level")) or 0.0) for level in levels), default=0.0)
    for level in levels:
        # A line near zero potential wanders through the weak field between the
        # loops and out past the stator; it is left out.
        if abs(_finite_number(level.get("level")) or 0.0) < FLUX_LINE_MIN_LEVEL_SHARE * strongest:
            continue
        bx_values = level.get("segment_bx_t") or []
        by_values = level.get("segment_by_t") or []
        for index, segment in enumerate(level.get("segments_mm") or []):
            if not isinstance(segment, list) or len(segment) < 4:
                continue
            values = [_finite_number(value) for value in segment[:4]]
            if any(value is None for value in values):
                continue
            start = point(values[0], values[1])  # type: ignore[arg-type]
            end = point(values[2], values[3])  # type: ignore[arg-type]
            lines.append((start, end))
            bx = _finite_number(bx_values[index]) if index < len(bx_values) else None
            by = _finite_number(by_values[index]) if index < len(by_values) else None
            magnitude = math.hypot(bx or 0.0, by or 0.0)
            if magnitude <= 0.0:
                continue
            # Pixels run y down.
            head_candidates.append((
                (start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0,
                (bx or 0.0) / magnitude, -(by or 0.0) / magnitude,
            ))
    half = FLUX_LINE_HEAD_PX * 0.55
    heads = [
        [
            (cx + ux * FLUX_LINE_HEAD_PX, cy + uy * FLUX_LINE_HEAD_PX),
            (cx - ux * half - uy * half, cy - uy * half + ux * half),
            (cx - ux * half + uy * half, cy - uy * half - ux * half),
        ]
        for cx, cy, ux, uy in _flux_line_heads(head_candidates, size_px)
    ]
    rim_width = FLUX_LINE_WIDTH_PX + 2 * FLUX_LINE_RIM_PX
    for start, end in lines:
        draw.line([start, end], fill=_FLUX_LINE_RIM_COLOR, width=rim_width)
    for head in heads:
        draw.polygon(head, fill=_FLUX_LINE_RIM_COLOR, outline=_FLUX_LINE_RIM_COLOR, width=FLUX_LINE_RIM_PX * 2)
    for start, end in lines:
        draw.line([start, end], fill=_FLUX_LINE_COLOR, width=FLUX_LINE_WIDTH_PX)
    for head in heads:
        draw.polygon(head, fill=_FLUX_LINE_COLOR)
    return image


def _add_flux_line_layer(frame: Any, entry: dict[str, Any], frame_index: int) -> None:
    from PIL import Image, ImageDraw  # type: ignore

    layers = entry["compositions"]["resultant"]["layers"]
    if "flux_lines" in layers:
        # The playback already draws this layer for every composition.
        return
    output_dir = resolve_solve_cache_artifact_id(layers["geometry"]["artifact_id"]).parent
    path = output_dir / f"frame_{frame_index:04d}_resultant_fluxlines_white.webp"
    if path.is_file():
        layers["flux_lines"] = _deferred_image_ref(path)
        return
    artifact_id = _artifact_id(frame)
    if artifact_id is None:
        return
    _, plot = _load_frame(artifact_id)
    _, view_box = _view_geometry(plot)
    image = _render_flux_lines(Image, ImageDraw, plot, _pixel_mapper(view_box))
    layers["flux_lines"] = _save_webp(image, path, quality=90)


def add_flux_line_layers(frames: list[Any], manifest: dict[str, Any]) -> None:
    """Add a ``flux_lines`` layer to each frame of a drawn playback manifest.

    The layer draws the field as connected lines, where ``field_lines`` draws
    it as arrows. It is saved beside the other layers, so the same
    playback-frame route serves it. A frame whose lines cannot be drawn is
    left without the layer.
    """

    entries = manifest.get("frames") or []

    def add(index: int) -> None:
        try:
            _add_flux_line_layer(frames[index], entries[index], index)
        except (KeyError, OSError, TypeError, ValueError):
            return

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(add, range(min(len(frames), len(entries)))))


def _render_composition(
    image_module: Any,
    image_draw_module: Any,
    plot: dict[str, Any],
    *,
    output_dir: Path,
    frame_index: int,
    composition: str,
    base_ref: dict[str, Any],
    mesh_ref: dict[str, Any],
    geometry: _DrawableGeometry | None = None,
    draw: bool = True,
) -> dict[str, Any]:
    # The caller passes the geometry it already built for the same plot.
    view_box, point, triangles = geometry if geometry is not None else _drawable_geometry(plot, draw=draw)
    contour_levels = _contour_levels(
        plot,
        level_stride=PLAYBACK_CONTOUR_LEVEL_STRIDE,
    )
    segments = _contour_segments(
        plot,
        level_stride=PLAYBACK_CONTOUR_LEVEL_STRIDE,
    )
    heat_path = output_dir / f"frame_{frame_index:04d}_{composition}_flux.webp"
    # The field-arrow layer keeps the "lines" name the playback contract and
    # saved runs use for it.
    lines_path = output_dir / f"frame_{frame_index:04d}_{composition}_lines.webp"
    # The field as connected lines; the lessons' flux_lines layer uses the same name.
    flux_lines_path = output_dir / f"frame_{frame_index:04d}_{composition}_fluxlines_white.webp"
    # The PM field's arrows sit between the others' rings, so the Stator + PM
    # view's two sets interleave.
    ring_offset = FIELD_ARROW_RING_OFFSET["pm" if composition == "pm" else "primary"]
    color_scale = STATOR_FLUX_COLOR_SCALE if composition == "armature" else FLUX_COLOR_SCALE
    if draw:
        heat, min_b, max_b = _render_heat(
            image_module,
            image_draw_module,
            plot,
            triangles,
            point,
            scale_max_t=color_scale["max"],
        )
        lines = _render_arrows(
            image_module,
            image_draw_module,
            plot,
            view_box,
            ring_offset=ring_offset,
        )
        heat_ref = _save_lossless_webp(heat, heat_path)
        lines_ref = _save_webp(lines, lines_path, quality=90)
        flux_lines = _render_flux_lines(image_module, image_draw_module, plot, point)
        flux_lines_ref = _save_webp(flux_lines, flux_lines_path, quality=90)
    else:
        # Everything but the pixels: the images are drawn later from the
        # same field frame, under these names (backend/run_field_playback.py).
        min_b, max_b = _heat_range(plot)
        heat_ref = _deferred_image_ref(heat_path)
        lines_ref = _deferred_image_ref(lines_path)
        flux_lines_ref = _deferred_image_ref(flux_lines_path)
    return {
        "layers": {
            "geometry": base_ref,
            "flux_density": heat_ref,
            "mesh": mesh_ref,
            "field_lines": lines_ref,
            "flux_lines": flux_lines_ref,
        },
        "vector_cues": _direction_cues(
            plot,
            level_stride=PLAYBACK_CONTOUR_LEVEL_STRIDE,
        ),
        "view_box": " ".join(f"{value:.9g}" for value in view_box),
        "legend": {
            "label": "Flux density",
            "quantity": "magnetic_flux_density",
            "unit": "T",
            "min": min_b,
            "max": max_b,
            "color_scale": dict(color_scale),
        },
        "statistics": {
            "triangle_count": len(triangles),
            "contour_level_count": len(contour_levels),
            "contour_segment_count": len(segments),
        },
    }


def _layer_catalog() -> list[dict[str, Any]]:
    return [
        {
            "id": "geometry",
            "label": "Geometry",
            "role": "geometry",
            "media_type": "image/webp",
            "default_visible": True,
        },
        {
            "id": "flux_density",
            "label": "Flux density",
            "role": "scalar",
            "media_type": "image/webp",
            "default_visible": True,
            "quantity": "magnetic_flux_density",
            "unit": "T",
        },
        {
            # Small arrows along B; the id and role are the contract's names
            # for the layer drawn over the flux density.
            "id": "field_lines",
            "label": "Field arrows",
            "role": "contours",
            "media_type": "image/webp",
            "default_visible": True,
            "quantity": "magnetic_flux_density_direction",
        },
        {
            "id": "mesh",
            "label": "Mesh",
            "role": "annotations",
            "media_type": "image/webp",
            "default_visible": False,
        },
        {
            # Lines of constant A_z: the paths the flux follows.
            "id": "flux_lines",
            "label": "Field lines",
            "role": "annotations",
            "media_type": "image/webp",
            "default_visible": False,
        },
    ]


def _composition_catalog(composition_ids: set[str]) -> list[dict[str, Any]]:
    definitions = {
        "armature": {
            "id": "armature",
            "label": "Stator only",
            "description": "Exact zero-remanence current-produced field",
        },
        "resultant": {
            "id": "resultant",
            "label": "Resultant",
            "description": "Permanent-magnet and applied-current field",
        },
        "pm": {
            "id": "pm",
            "label": "PM only",
            "description": "Exact zero-current permanent-magnet field",
        },
    }
    return [
        definitions.get(
            composition_id,
            {"id": composition_id, "label": composition_id.replace("_", " ").title()},
        )
        for composition_id in sorted(composition_ids)
    ]


def _existing_manifest(manifest_path: Path) -> tuple[dict[str, Any] | None, set[str]]:
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, set()
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != PLAYBACK_SCHEMA
        or payload.get("encoding") != PLAYBACK_ENCODING
        or payload.get("renderer_revision") != PLAYBACK_RENDERER_REVISION
    ):
        return None, set()
    try:
        validate_field_playback_v2(payload)
    except ValueError:
        return None, set()
    snapshots = payload.get("numerical_snapshots")
    retained = {
        artifact_id
        for snapshot in (snapshots if isinstance(snapshots, list) else [])
        if isinstance(snapshot, dict)
        if isinstance((artifact_id := snapshot.get("artifact_id")), str)
    }
    return payload, retained


def _package_playback_frame(
    frame_index: int,
    artifact_id: str,
    cache_dir_text: str,
    output_dir_text: str,
    mode: PlaybackMode,
    angle_deg: float,
    draw: bool = True,
) -> tuple[str, dict[str, Any]]:
    """Render and save one frame's layers (or only describe them); module-level so a process pool can run it."""

    output_dir = Path(output_dir_text)
    source_path, outer = _load_frame(artifact_id)
    if source_path.parent.parent != Path(cache_dir_text):
        raise ValueError("field playback frames span multiple solve caches")
    return str(source_path), _render_playback_layers(outer, output_dir, frame_index, mode, angle_deg, draw=draw)


def render_stored_playback_frame(frame_index: int, frame_path_text: str, output_dir_text: str, mode: PlaybackMode) -> int:
    """Draw a saved run's playback layers for one position again from its stored field frame.

    Saved runs keep their field frames but not these images; this makes the
    same files, under the same names, once the solve cache has dropped them.
    Module-level so a process pool can run it.
    """

    artifact = read_field_line_frame_artifact(Path(frame_path_text))
    outer = artifact.get("field_line_frame")
    if not isinstance(outer, dict):
        raise ValueError("stored field frame has no field")
    output_dir = Path(output_dir_text)
    output_dir.mkdir(parents=True, exist_ok=True)
    _render_playback_layers(outer, output_dir, frame_index, mode, float(artifact.get("electrical_angle_deg") or 0.0))
    return frame_index


def _render_playback_layers(
    outer: dict[str, Any],
    output_dir: Path,
    frame_index: int,
    mode: PlaybackMode,
    angle_deg: float,
    *,
    draw: bool = True,
) -> dict[str, Any]:
    """One frame's playback entry; with ``draw`` False, its images are named but not drawn."""

    geometry = _drawable_geometry(outer, draw=draw)
    _, point, triangles = geometry
    base_path = output_dir / f"frame_{frame_index:04d}_base.webp"
    mesh_path = output_dir / f"frame_{frame_index:04d}_mesh.webp"
    if draw:
        from PIL import Image, ImageDraw  # type: ignore

        base_ref = _save_lossless_webp(_render_base(Image, ImageDraw, triangles, point), base_path)
        mesh_ref = _save_lossless_webp(_render_mesh(Image, ImageDraw, triangles, point), mesh_path)
    else:
        Image = ImageDraw = None
        base_ref = _deferred_image_ref(base_path)
        mesh_ref = _deferred_image_ref(mesh_path)
    compositions: dict[str, Any] = {
        "armature" if mode == "armature" else "resultant": _render_composition(
            Image,
            ImageDraw,
            outer,
            output_dir=output_dir,
            frame_index=frame_index,
            composition="armature" if mode == "armature" else "resultant",
            base_ref=base_ref,
            mesh_ref=mesh_ref,
            geometry=geometry,
            draw=draw,
        )
    }
    if mode == "resultant_pm":
        pm_plot = outer.get("noload_plot")
        if isinstance(pm_plot, dict):
            compositions["pm"] = _render_composition(
                Image,
                ImageDraw,
                pm_plot,
                output_dir=output_dir,
                frame_index=frame_index,
                composition="pm",
                base_ref=base_ref,
                mesh_ref=mesh_ref,
                # The PM-only plot is nearly always solved on the frame's own
                # mesh; converting it a second time was a quarter of a frame.
                geometry=geometry if _same_mesh(pm_plot, outer) else None,
                draw=draw,
            )
    return {
        "index": frame_index,
        "coordinate": angle_deg,
        "compositions": compositions,
    }


# Far below a pixel at any zoom: the PM-only solve can place a node a few
# 1e-15 mm from the loaded frame's.
_SAME_MESH_TOLERANCE_MM = 1e-9


def _same_mesh(plot: dict[str, Any], other: dict[str, Any]) -> bool:
    """Whether two plots can share drawable geometry: equal triangles, nodes within rounding."""

    triangles, nodes, other_nodes = plot.get("triangles"), plot.get("nodes_mm"), other.get("nodes_mm")
    if triangles is None or nodes is None or other_nodes is None:
        return False
    if not (triangles is other.get("triangles") or triangles == other.get("triangles")):
        return False
    if nodes is other_nodes:
        return True
    try:
        first, second = np.asarray(nodes, dtype=float), np.asarray(other_nodes, dtype=float)
    except (TypeError, ValueError):
        return False
    return first.shape == second.shape and bool(np.all(np.abs(first - second) <= _SAME_MESH_TOLERANCE_MM))


def _playback_executor(frame_count: int) -> Executor:
    """Render large sweeps in processes, including Windows spawn workers.

    Geometry conversion and drawing contain Python loops, so threads contend
    for the GIL. Small sweeps stay on threads to avoid process startup costs.
    """

    from backend.solver import _playback_process_pool_enabled

    if frame_count >= _PLAYBACK_PROCESS_MIN_FRAMES and _playback_process_pool_enabled():
        from backend.solver._process_pool import coilem_settings, initialize_pool_worker, keep_new_workers_small

        keep_new_workers_small()
        return ProcessPoolExecutor(
            max_workers=max(1, min(_PLAYBACK_MAX_PROCESSES, os.cpu_count() or 1, frame_count)),
            mp_context=get_context("spawn" if os.name == "nt" else None),
            initializer=initialize_pool_worker,
            initargs=(coilem_settings(),),
        )
    return ThreadPoolExecutor(
        max_workers=max(1, min(4, frame_count)),
        thread_name_prefix="coilem-field-playback",
    )


def build_public_field_playback(
    frames: Any,
    *,
    mode: PlaybackMode,
    draw_images: bool = True,
) -> tuple[dict[str, Any] | None, set[str]]:
    """Build hybrid raster playback and return its manifest and numerical JSON ids.

    With ``draw_images`` False the manifest is complete but its images are not
    drawn yet (their ``byte_count`` is None): a saved run draws them from its
    field frames afterwards, in the background or when the viewer asks
    (backend/run_field_playback.py). If any source or render step fails,
    ``None`` is returned so callers can continue through the numerical-frame
    fallback.
    """

    frame_values = list(frames) if isinstance(frames, (list, tuple)) else []
    source_ids = [
        artifact_id
        for frame in frame_values
        if (artifact_id := _artifact_id(frame)) is not None
    ]
    if not source_ids:
        return None, set()

    try:
        first_source_path = resolve_solve_cache_artifact_id(source_ids[0])
        cache_dir = first_source_path.parent.parent
        output_dir = cache_dir / "field_playback" / mode
        manifest_path = output_dir / "manifest.json"
        existing, retained = _existing_manifest(manifest_path)
        if existing is not None:
            return existing, retained

        output_dir.mkdir(parents=True, exist_ok=True)
        jobs = [
            (
                frame_index,
                artifact_id,
                str(cache_dir),
                str(output_dir),
                mode,
                float(_payload(frame_values[frame_index]).get("angle_deg", 0.0)),
                draw_images,
            )
            for frame_index, artifact_id in enumerate(source_ids)
        ]
        from backend.solver._process_pool import tracked_process_pool

        executor = _playback_executor(len(jobs))
        # Registered until the executor's shutdown returns.
        with tracked_process_pool(executor), executor:
            packaged = list(executor.map(_package_playback_frame, *zip(*jobs)))
        manifest_frames = [frame for _, frame in packaged]
        expected_compositions = set(manifest_frames[0]["compositions"])
        if any(
            set(frame["compositions"]) != expected_compositions
            for frame in manifest_frames[1:]
        ):
            raise ValueError("field playback compositions are not aligned")

        manifest = {
            "schema_version": PLAYBACK_SCHEMA,
            "encoding": PLAYBACK_ENCODING,
            "renderer_revision": PLAYBACK_RENDERER_REVISION,
            "width_px": PLAYBACK_SIZE_PX,
            "height_px": PLAYBACK_SIZE_PX,
            "frame_count": len(manifest_frames),
            "timeline": {
                "kind": "angle",
                "unit": "deg_electrical",
                "loop": True,
                "direction": "increasing",
            },
            "layers": _layer_catalog(),
            "compositions": _composition_catalog(expected_compositions),
            "frames": manifest_frames,
            "annotations": [],
            "numerical_snapshots": [
                {
                    "artifact_id": artifact_id,
                    "media_type": "application/json+gzip",
                }
                for artifact_id in source_ids
            ],
            "manifest_artifact_id": encode_solve_cache_artifact_id(manifest_path),
        }
        validate_field_playback_v2(manifest)
        manifest_path_tmp = manifest_path.with_name(".manifest.json.tmp")
        manifest_path_tmp.write_text(
            json.dumps(manifest, separators=(",", ":"), allow_nan=False),
            encoding="utf-8",
        )
        manifest_path_tmp.replace(manifest_path)

        retained = set(source_ids)
        return manifest, retained
    except Exception:
        return None, set()
