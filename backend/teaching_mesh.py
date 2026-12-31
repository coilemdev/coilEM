"""Mesh the lessons' small 2D drawings with MagnetoMesh.

A lesson fixture is a rectangle of air with a few rectangles, disks, rings and
polygons in it. ``mesh_drawing`` cuts their outlines where they meet, joins the
pieces into closed surfaces and hands them to the native mesher. Shapes in one
``Region`` are drawn as a single part, without the lines where they overlap.

The solver tags each triangle by its centroid, so the mesh carries no region
names: what matters is that triangle edges follow every material boundary.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from backend.magnetomesh_native import generate_raw_mesh_native

Point = tuple[float, float]

_SNAP_MM = 1.0e-6
# How far beside an edge's middle its two sides are looked up.
_SIDE_MM = 1.0e-4
_QUARTER_TURN = 0.5 * math.pi


@dataclass(frozen=True)
class Polygon:
    points: tuple[Point, ...]

    def contains(self, x_mm: float, y_mm: float) -> bool:
        inside = False
        previous = self.points[-1]
        for current in self.points:
            (x0, y0), (x1, y1) = previous, current
            if (y0 > y_mm) != (y1 > y_mm) and x_mm < (x1 - x0) * (y_mm - y0) / (y1 - y0) + x0:
                inside = not inside
            previous = current
        return inside


@dataclass(frozen=True)
class Ring:
    """A disk, or a ring when ``inner_radius_mm`` is above zero."""

    center: Point
    radius_mm: float
    inner_radius_mm: float = 0.0

    def contains(self, x_mm: float, y_mm: float) -> bool:
        return self.inner_radius_mm < math.dist(self.center, (x_mm, y_mm)) < self.radius_mm


Shape = Polygon | Ring
Region = Sequence[Shape]


@dataclass(frozen=True)
class SizeField:
    """``edge_mm`` up to ``near_mm`` from the refined outlines, ``far_mm`` from ``reach_mm`` on."""

    edge_mm: float
    far_mm: float
    near_mm: float
    reach_mm: float
    # Refine around these points only; every material boundary when empty.
    points: tuple[Point, ...] = ()
    min_circle_nodes: int = 24


def rectangle(x_mm: float, y_mm: float, width_mm: float, height_mm: float) -> Polygon:
    """A rectangle from its lower left corner."""
    return Polygon((
        (x_mm, y_mm),
        (x_mm + width_mm, y_mm),
        (x_mm + width_mm, y_mm + height_mm),
        (x_mm, y_mm + height_mm),
    ))


def disk(x_mm: float, y_mm: float, radius_mm: float) -> Ring:
    return Ring((x_mm, y_mm), radius_mm)


def rotated(shape: Polygon, angle_deg: float, about: Point = (0.0, 0.0)) -> Polygon:
    if abs(angle_deg) <= 1.0e-10:
        return shape
    cos_angle = math.cos(math.radians(angle_deg))
    sin_angle = math.sin(math.radians(angle_deg))
    return Polygon(tuple(
        (
            about[0] + (x - about[0]) * cos_angle - (y - about[1]) * sin_angle,
            about[1] + (x - about[0]) * sin_angle + (y - about[1]) * cos_angle,
        )
        for x, y in shape.points
    ))


@dataclass(frozen=True)
class _Edge:
    """A straight line, or an arc of at most a quarter turn run anticlockwise."""

    start: int
    end: int
    center: Point | None = None


class _Points:
    """Points by index; two closer than the snap distance are the same point."""

    def __init__(self) -> None:
        self.xy: list[Point] = []
        self._cells: dict[tuple[int, int], list[int]] = defaultdict(list)

    def add(self, point: Point) -> int:
        column, row = round(point[0] / _SNAP_MM), round(point[1] / _SNAP_MM)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for index in self._cells.get((column + dx, row + dy), ()):
                    if math.dist(self.xy[index], point) <= _SNAP_MM:
                        return index
        self.xy.append(point)
        self._cells[(column, row)].append(len(self.xy) - 1)
        return len(self.xy) - 1


def _line_line(p: Point, q: Point, r: Point, s: Point) -> list[Point]:
    """Where segments pq and rs meet; the ends of the overlap when they share a line."""
    d1, d2 = (q[0] - p[0], q[1] - p[1]), (s[0] - r[0], s[1] - r[1])
    length1, length2 = math.hypot(*d1), math.hypot(*d2)
    cross = d1[0] * d2[1] - d1[1] * d2[0]
    offset = (r[0] - p[0], r[1] - p[1])
    if abs(cross) <= 1.0e-12 * length1 * length2:
        return [point for point in (p, q, r, s) if _on_segment(point, p, q) and _on_segment(point, r, s)]
    t = (offset[0] * d2[1] - offset[1] * d2[0]) / cross
    point = (p[0] + t * d1[0], p[1] + t * d1[1])
    return [point] if _on_segment(point, p, q) and _on_segment(point, r, s) else []


def _on_segment(point: Point, p: Point, q: Point) -> bool:
    dx, dy = q[0] - p[0], q[1] - p[1]
    t = min(1.0, max(0.0, ((point[0] - p[0]) * dx + (point[1] - p[1]) * dy) / (dx * dx + dy * dy)))
    return math.dist(point, (p[0] + t * dx, p[1] + t * dy)) <= _SNAP_MM


def _line_circle(p: Point, q: Point, center: Point, radius: float) -> list[Point]:
    dx, dy = q[0] - p[0], q[1] - p[1]
    fx, fy = p[0] - center[0], p[1] - center[1]
    a, b, c = dx * dx + dy * dy, 2.0 * (fx * dx + fy * dy), fx * fx + fy * fy - radius * radius
    nearest = (p[0] - 0.5 * b / a * dx, p[1] - 0.5 * b / a * dy)
    if abs(math.dist(center, nearest) - radius) <= _SNAP_MM:
        # They only touch. Rounding would decide between two points, one and none.
        return [nearest] if _on_segment(nearest, p, q) else []
    root = b * b - 4.0 * a * c
    if root < 0.0:
        return []
    points = [
        (p[0] + t * dx, p[1] + t * dy)
        for t in ((-b - math.sqrt(root)) / (2.0 * a), (-b + math.sqrt(root)) / (2.0 * a))
    ]
    return [point for point in points if _on_segment(point, p, q)]


def _cut_outlines(shapes: Sequence[Shape], points: _Points) -> list[_Edge]:
    """Every outline, cut where another one meets it. Shared pieces appear once."""
    segments = [
        (shape.points[index - 1], shape.points[index])
        for shape in shapes if isinstance(shape, Polygon)
        for index in range(len(shape.points))
    ]
    circles = [
        (shape.center, radius)
        for shape in shapes if isinstance(shape, Ring)
        for radius in (shape.radius_mm, shape.inner_radius_mm) if radius > 0.0
    ]
    for index, (center, radius) in enumerate(circles):
        for other_center, other_radius in circles[:index]:
            apart = math.dist(center, other_center)
            if abs(radius - other_radius) - _SNAP_MM < apart < radius + other_radius + _SNAP_MM and (
                apart > _SNAP_MM or abs(radius - other_radius) <= _SNAP_MM
            ):
                raise ValueError("Two circles of a lesson drawing touch or cross.")

    on_segment: list[list[Point]] = [[p, q] for p, q in segments]
    on_circle: list[list[Point]] = [[] for _ in circles]
    for index, (p, q) in enumerate(segments):
        for other in range(index):
            met = _line_line(p, q, *segments[other])
            on_segment[index].extend(met)
            on_segment[other].extend(met)
        for number, (center, radius) in enumerate(circles):
            met = _line_circle(p, q, center, radius)
            on_segment[index].extend(met)
            on_circle[number].extend(met)

    edges: dict[tuple[int, int, bool], _Edge] = {}
    for (p, q), cuts in zip(segments, on_segment):
        along = sorted(cuts, key=lambda point: (point[0] - p[0]) * (q[0] - p[0]) + (point[1] - p[1]) * (q[1] - p[1]))
        indices = [points.add(point) for point in along]
        for start, end in zip(indices, indices[1:]):
            if start != end:
                edges.setdefault((min(start, end), max(start, end), False), _Edge(start, end))
    for (center, radius), cuts in zip(circles, on_circle):
        angles = [math.atan2(y - center[1], x - center[0]) for x, y in cuts]
        for start, end, arc in _arcs(center, radius, angles, points):
            edges.setdefault((min(start, end), max(start, end), True), arc)
    return list(edges.values())


def _arcs(center: Point, radius: float, angles: list[float], points: _Points) -> list[tuple[int, int, _Edge]]:
    def at(angle: float) -> int:
        return points.add((center[0] + radius * math.cos(angle), center[1] + radius * math.sin(angle)))

    stops: dict[int, float] = {}
    for angle in sorted(angles) or [index * _QUARTER_TURN for index in range(4)]:
        stops.setdefault(at(angle), angle)
    turns = list(stops.values())
    arcs = []
    for index, first in enumerate(turns):
        sweep = (turns[(index + 1) % len(turns)] - first) % (2.0 * math.pi) or 2.0 * math.pi
        pieces = max(1, math.ceil(sweep / _QUARTER_TURN - 1.0e-9))
        indices = [at(first + sweep * piece / pieces) for piece in range(pieces + 1)]
        arcs.extend((start, end, _Edge(start, end, center)) for start, end in zip(indices, indices[1:]))
    return arcs


def _middle_and_normal(edge: _Edge, xy: list[Point]) -> tuple[Point, Point]:
    """The edge's middle and the unit normal on its left, walking start to end."""
    (x0, y0), (x1, y1) = xy[edge.start], xy[edge.end]
    if edge.center is None:
        length = math.dist((x0, y0), (x1, y1))
        return (0.5 * (x0 + x1), 0.5 * (y0 + y1)), (-(y1 - y0) / length, (x1 - x0) / length)
    cx, cy = edge.center
    mx, my = 0.5 * (x0 + x1) - cx, 0.5 * (y0 + y1) - cy
    out = (mx / math.hypot(mx, my), my / math.hypot(mx, my))
    radius = math.dist((x0, y0), edge.center)
    return (cx + radius * out[0], cy + radius * out[1]), (-out[0], -out[1])


def _leaving_direction(edge: _Edge, forward: bool, xy: list[Point]) -> tuple[float, float]:
    """Angle at which a walk along the edge leaves its first point, then how it bends (left is positive)."""
    first, last = (edge.start, edge.end) if forward else (edge.end, edge.start)
    if edge.center is None:
        return math.atan2(xy[last][1] - xy[first][1], xy[last][0] - xy[first][0]), 0.0
    radius = math.dist(xy[first], edge.center)
    turn = 1.0 if forward else -1.0
    rx, ry = xy[first][0] - edge.center[0], xy[first][1] - edge.center[1]
    return math.atan2(turn * rx, -turn * ry), turn / radius


def _walk_loops(edges: list[_Edge], xy: list[Point]) -> list[list[tuple[int, bool]]]:
    """Closed walks that keep their surface on the left: anticlockwise outside, clockwise round a hole."""
    leaving: dict[int, list[tuple[float, float, int, bool]]] = defaultdict(list)
    for index, edge in enumerate(edges):
        for forward in (True, False):
            angle, bend = _leaving_direction(edge, forward, xy)
            leaving[edge.start if forward else edge.end].append((round(angle, 9), bend, index, forward))
    after: dict[tuple[int, bool], tuple[int, bool]] = {}
    for spokes in leaving.values():
        # -pi and pi are the same direction.
        spokes.sort(key=lambda spoke: (spoke[0] if spoke[0] > -round(math.pi, 9) else round(math.pi, 9), spoke[1]))
        for position, (_angle, _bend, index, forward) in enumerate(spokes):
            # Arriving against this spoke, the next edge is the one clockwise of it.
            _a, _b, next_index, next_forward = spokes[position - 1]
            after[(index, not forward)] = (next_index, next_forward)
    loops, seen = [], set()
    for first in after:
        if first in seen:
            continue
        loop, step = [], first
        while step not in seen:
            seen.add(step)
            loop.append(step)
            step = after[step]
        loops.append(loop)
    return loops


def _loop_area(loop: list[tuple[int, bool]], edges: list[_Edge], xy: list[Point]) -> float:
    area = 0.0
    for index, forward in loop:
        edge = edges[index]
        (x0, y0), (x1, y1) = xy[edge.start], xy[edge.end]
        piece = 0.5 * (x0 * y1 - x1 * y0)
        if edge.center is not None:
            radius = math.dist((x0, y0), edge.center)
            sweep = 2.0 * math.asin(min(1.0, math.dist((x0, y0), (x1, y1)) / (2.0 * radius)))
            piece += 0.5 * radius * radius * (sweep - math.sin(sweep))
        area += piece if forward else -piece
    return area


def _loop_outline(loop: list[tuple[int, bool]], edges: list[_Edge], xy: list[Point]) -> Polygon:
    """The loop as a polygon with each arc drawn through its middle; enough to place one loop in another."""
    outline: list[Point] = []
    for index, forward in loop:
        edge = edges[index]
        outline.append(xy[edge.start if forward else edge.end])
        if edge.center is not None:
            outline.append(_middle_and_normal(edge, xy)[0])
    return Polygon(tuple(outline))


def drawing_model(domain: Polygon, regions: Sequence[Region], size: SizeField, *, smoothing: int = 2) -> dict[str, Any]:
    """The ``magnetomesh`` model of ``regions`` drawn in ``domain``."""
    points = _Points()
    drawn = [shape for region in regions for shape in region]
    edges = _cut_outlines([domain, *drawn], points)
    xy = points.xy

    def label(x_mm: float, y_mm: float) -> frozenset[int] | None:
        if not domain.contains(x_mm, y_mm):
            return None
        return frozenset(
            number for number, region in enumerate(regions) if any(shape.contains(x_mm, y_mm) for shape in region)
        )

    kept: list[_Edge] = []
    boundary: list[int] = []
    for edge in edges:
        (x, y), (nx, ny) = _middle_and_normal(edge, xy)
        left = label(x + _SIDE_MM * nx, y + _SIDE_MM * ny)
        right = label(x - _SIDE_MM * nx, y - _SIDE_MM * ny)
        if left != right:
            if left is not None and right is not None:
                boundary.append(len(kept) + 1)
            kept.append(edge)

    loops = _walk_loops(kept, xy)
    areas = [_loop_area(loop, kept, xy) for loop in loops]
    outlines = [_loop_outline(loop, kept, xy) for loop in loops]
    holes: dict[int, list[int]] = {number: [] for number, area in enumerate(areas) if area > 0.0}
    for number, area in enumerate(areas):
        if area > 0.0:
            continue
        # A point just outside the hole's own outline, on its surface's side.
        index, forward = loops[number][0]
        (x, y), (nx, ny) = _middle_and_normal(kept[index], xy)
        side = _SIDE_MM if forward else -_SIDE_MM
        around = [outer for outer in holes if outlines[outer].contains(x + side * nx, y + side * ny)]
        if around:
            holes[min(around, key=lambda outer: areas[outer])].append(number)
        elif abs(area + abs(_polygon_area(domain))) > 1.0e-6 * abs(area):
            raise ValueError("A lesson drawing has a part outside its domain.")

    used = sorted({index for edge in kept for index in (edge.start, edge.end)})
    centers: dict[Point, int] = {}
    curves = []
    for number, edge in enumerate(kept, 1):
        curve: dict[str, Any] = {"id": number, "kind": "line", "start": edge.start + 1, "end": edge.end + 1}
        if edge.center is not None:
            center = centers.setdefault(edge.center, len(xy) + len(centers) + 1)
            curve.update(kind="arc", center=center)
        curves.append(curve)
    refine_points = []
    for point in size.points:
        index = points.add(point)
        if index in used:
            refine_points.append(index + 1)
        elif domain.contains(*point):
            raise ValueError("A lesson drawing refines around a point that is not on an outline.")
        # The rest belong to the piece of a part that the domain cuts off.
    return {
        "points": [
            *({"id": index + 1, "x": xy[index][0], "y": xy[index][1]} for index in used),
            *({"id": tag, "x": x, "y": y} for (x, y), tag in centers.items()),
        ],
        "curves": curves,
        "loops": [
            {"id": number + 1, "curves": [(index + 1) if forward else -(index + 1) for index, forward in loop]}
            for number, loop in enumerate(loops)
        ],
        "surfaces": [
            {"id": number, "loops": [outer + 1, *(hole + 1 for hole in inner)]}
            for number, (outer, inner) in enumerate(holes.items(), 1)
        ],
        "fields": [{
            "points": sorted(set(refine_points)),
            "curves": [] if size.points else boundary,
            "size_min": size.edge_mm,
            "size_max": size.far_mm,
            "dist_min": size.near_mm,
            "dist_max": size.reach_mm,
        }],
        "options": {
            "size_min": size.edge_mm,
            "size_max": size.far_mm,
            "size_from_points": False,
            "extend_from_boundary": False,
            "smoothing": smoothing,
            "min_circle_nodes": size.min_circle_nodes,
        },
    }


def _polygon_area(shape: Polygon) -> float:
    return 0.5 * sum(
        x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(shape.points, (*shape.points[1:], shape.points[0]))
    )


def mesh_drawing(domain: Polygon, regions: Sequence[Region], size: SizeField) -> tuple[list[list[float]], list[list[int]]]:
    """Nodes in mm and anticlockwise triangles of ``regions`` drawn in ``domain``."""
    mesh = generate_raw_mesh_native(drawing_model(domain, regions, size))
    nodes = [[float(x), float(y)] for x, y in mesh["nodes"]]
    triangles = [[int(a), int(b), int(c)] for a, b, c in mesh["triangles"]]
    covered = 0.0
    for a, b, c in triangles:
        (ax, ay), (bx, by), (cx, cy) = nodes[a], nodes[b], nodes[c]
        covered += 0.5 * ((bx - ax) * (cy - ay) - (cx - ax) * (by - ay))
    if abs(covered - _polygon_area(domain)) > 1.0e-6 * _polygon_area(domain):
        raise RuntimeError("MagnetoMesh did not fill the lesson drawing.")
    return nodes, triangles
