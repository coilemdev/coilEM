"""Bake Lesson 1's open-air field lines into the page: python -m tools.bake_lesson_one_field

Solves the lesson's own fixture (one magnet, no steel, centered, 0 degrees) and
writes its field lines to lessonOneOpenAirField.ts, below the file's header.
"""

import math
import re
from itertools import pairwise
from pathlib import Path

from backend.field_lines import generate_contour_segments
from backend.tutorial_fields import run_follow_flux_fixture

TARGET = Path(__file__).resolve().parent.parent / "frontend/src/components/tutorials/lessonOneOpenAirField.ts"
SPACING_WB_PER_M = 0.00048373  # MagnetAsCoil3D counts lines in this step
LINES_PER_SIDE = 11
TOLERANCE_MM = 0.12
EDGE_MM = 3.0  # lines closer than this to the outer air boundary follow the wall, not the magnet
DOMAIN = (-50.0, 50.0, -34.0, 34.0)

Point = tuple[float, float]


def stitch(segments: list[list[float]]) -> list[list[Point]]:
    """Join a level's segments into lines. A closed line ends on its first point."""
    ends: dict[Point, list[int]] = {}
    pieces = [((round(ax, 4), round(ay, 4)), (round(bx, 4), round(by, 4))) for ax, ay, bx, by in segments]
    pieces = [piece for piece in pieces if piece[0] != piece[1]]
    for index, piece in enumerate(pieces):
        for point in piece:
            ends.setdefault(point, []).append(index)
    used: set[int] = set()

    def walk(point: Point) -> list[Point]:
        line = []
        while (index := next((i for i in ends[point] if i not in used), None)) is not None:
            used.add(index)
            a, b = pieces[index]
            point = b if point == a else a
            line.append(point)
        return line

    lines = []
    for index, (a, b) in enumerate(pieces):
        if index not in used:
            used.add(index)
            lines.append([*reversed(walk(a)), a, b, *walk(b)])
    return lines


def simplify(line: list[Point]) -> list[Point]:
    """Drop points that lie within the tolerance of the line through their neighbours."""
    if len(line) < 3:
        return line
    (ax, ay), (bx, by) = line[0], line[-1]
    length = math.hypot(bx - ax, by - ay)
    if length < 1e-9:  # closed: split at the point farthest from the start
        far = max(range(len(line)), key=lambda i: math.dist(line[0], line[i]))
        return [*simplify(line[: far + 1]), *simplify(line[far:])[1:]]
    off = [abs((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / length for x, y in line]
    far = max(range(len(line)), key=off.__getitem__)
    if off[far] <= TOLERANCE_MM:
        return [line[0], line[-1]]
    return [*simplify(line[: far + 1]), *simplify(line[far:])[1:]]


def arrows(line: list[Point], sign: float) -> list[list[float]]:
    """Two markers per line, a quarter and three quarters of the way round, along B."""
    # B = (dAz/dy, -dAz/dx) circulates counterclockwise where Az is positive.
    turn = sum(ax * by - bx * ay for (ax, ay), (bx, by) in pairwise(line))
    along = 1.0 if turn * sign > 0 else -1.0
    lengths = [math.dist(a, b) for a, b in pairwise(line)]
    found = []
    for share in (0.25, 0.75):
        left = share * sum(lengths)
        for (a, b), length in zip(pairwise(line), lengths, strict=True):
            if left <= length:
                t, dx, dy = left / length, (b[0] - a[0]) / length, (b[1] - a[1]) / length
                found.append([round(a[0] + t * (b[0] - a[0]), 2), round(a[1] + t * (b[1] - a[1]), 2),
                              round(along * dx, 4), round(along * dy, 4)])
                break
            left -= length
    return found


def main() -> None:
    field = run_follow_flux_fixture(steel_return=False, mesh_density="fine")
    levels = [sign * step * SPACING_WB_PER_M for sign in (-1, 1) for step in range(1, LINES_PER_SIDE + 1)]
    contours = generate_contour_segments(field["nodes_mm"], field["triangles"], field["az_nodal"], sorted(levels))
    x0, x1, y0, y1 = DOMAIN
    blocks = []
    for contour in contours:
        lines = [line for line in stitch(contour.segments_mm)
                 if all(min(x - x0, x1 - x, y - y0, y1 - y) >= EDGE_MM for x, y in line)]
        if not lines:
            continue
        if any(line[0] != line[-1] for line in lines):
            raise SystemExit(f"a field line at {contour.level} is not closed")
        paths = ",\n      ".join(
            "[" + ", ".join(f"{round(value, 2):g}" for point in simplify(line) for value in point) + "]" for line in lines
        )
        marks = ",\n      ".join(str(mark) for line in lines for mark in arrows(line, contour.level))
        blocks.append(
            f"  {{\n    level: {contour.level:.7g},\n    paths: [\n      {paths}\n    ],\n"
            f"    arrows: [\n      {marks}\n    ],\n  }},\n"
        )
    text = TARGET.read_text(encoding="utf-8")
    head, name, _ = text.partition("export const LESSON_ONE_OPEN_AIR_FIELD: LessonOneFieldLevel[] = [\n")
    if not name:
        raise SystemExit(f"{TARGET.name} no longer declares LESSON_ONE_OPEN_AIR_FIELD")
    provenance = f" * Provenance: FEA solve, {len(field['nodes_mm'])} nodes / {len(field['triangles'])} triangles, meshed by MagnetoMesh."
    head = re.sub(r" \* Provenance: .*", provenance, head)
    head = re.sub(r" \* Regenerate with .*", " * Regenerate with python -m tools.bake_lesson_one_field.", head)
    TARGET.write_text(head + name + "".join(blocks) + "];\n", encoding="utf-8")
    print(f"{len(blocks)} levels in {TARGET.name}, {TARGET.stat().st_size} bytes")


if __name__ == "__main__":
    main()
