"""Lesson drawings: outlines cut where they meet, and meshed by MagnetoMesh."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from backend import tutorial_fields
from backend.magnetomesh_native import magnetomesh_cdylib_available
from backend.teaching_mesh import Ring, SizeField, disk, drawing_model, mesh_drawing, rectangle, rotated

DOMAIN = rectangle(-50.0, -34.0, 100.0, 68.0)
SIZE = SizeField(edge_mm=1.0, far_mm=3.0, near_mm=1.0, reach_mm=6.0)
needs_mesher = pytest.mark.skipif(not magnetomesh_cdylib_available(), reason="needs the MagnetoMesh library")


def _quality(nodes: list[list[float]], triangle: list[int]) -> float:
    a, b, c = (nodes[index] for index in triangle)
    area = 0.5 * ((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]))
    return 4.0 * math.sqrt(3.0) * area / (math.dist(a, b) ** 2 + math.dist(b, c) ** 2 + math.dist(c, a) ** 2)


def _area(nodes: list[list[float]], triangles: list[list[int]], shape) -> float:
    area = 0.0
    for triangle in triangles:
        (ax, ay), (bx, by), (cx, cy) = (nodes[index] for index in triangle)
        if shape.contains((ax + bx + cx) / 3.0, (ay + by + cy) / 3.0):
            area += 0.5 * ((bx - ax) * (cy - ay) - (cx - ax) * (by - ay))
    return area


def test_two_halves_of_a_magnet_share_one_line() -> None:
    model = drawing_model(DOMAIN, [[rectangle(-18, -6, 18, 12)], [rectangle(0, -6, 18, 12)]], SIZE)
    # Four domain edges, and seven around and between the halves.
    assert len(model["curves"]) == 11
    assert len(model["surfaces"]) == 3
    assert sorted(len(surface["loops"]) for surface in model["surfaces"]) == [1, 1, 2]


def test_shapes_of_one_region_lose_the_lines_where_they_overlap() -> None:
    legs = [rectangle(-20, -6, 8, 26), rectangle(12, -6, 8, 26), rectangle(-20, 12, 40, 8)]
    assert len(drawing_model(DOMAIN, [legs], SIZE)["surfaces"]) == 2
    assert len(drawing_model(DOMAIN, [[leg] for leg in legs], SIZE)["surfaces"]) > 2


def test_a_ring_with_teeth_is_one_part_around_its_bore() -> None:
    tooth = rectangle(13.5, -4, 17, 8)
    stator = [Ring((0.0, 0.0), 33.0, 29.0), *(rotated(tooth, angle) for angle in (0.0, 120.0, 240.0))]
    model = drawing_model(DOMAIN, [[disk(0, 0, 11)], stator], SIZE)
    # Outside air, stator, bore and rotor.
    assert len(model["surfaces"]) == 4


@pytest.mark.parametrize(("angle", "magnet", "puck", "touch"), [
    (0.0, (0.0, 0.0), (26.0, 3.0), (18.0, 3.0)),
    (180.0, (0.0, 0.0), (-26.0, 3.0), (-18.0, 3.0)),
    (90.0, (12.0, 14.0), (9.0, -12.0), (9.0, -4.0)),
    (-90.0, (0.0, 0.0), (-14.0, -4.0), (-6.0, -4.0)),
])
def test_a_disk_that_touches_a_magnet_shares_one_point_with_it(angle, magnet, puck, touch) -> None:
    """Parts in whole millimetres can touch exactly. The lesson page and the solver keep 0.5 mm between them, a drawing need not."""
    x, y = magnet
    bar = rotated(rectangle(x - 18.0, y - 6.0, 36.0, 12.0), angle, magnet)
    model = drawing_model(DOMAIN, [[bar], [disk(*puck, 8.0)]], SIZE)
    shared = [point["id"] for point in model["points"] if math.dist((point["x"], point["y"]), touch) < 1.0e-5]
    assert len(shared) == 1
    # Two pieces of the magnet's side and two of the circle.
    assert sum(shared[0] in (curve["start"], curve["end"]) for curve in model["curves"]) == 4
    if magnetomesh_cdylib_available():
        mesh_drawing(DOMAIN, [[bar], [disk(*puck, 8.0)]], SIZE)  # raises unless the triangles fill the drawing


def test_a_part_is_cut_off_at_the_edge_of_the_drawing_with_its_fine_corners() -> None:
    """A request may place a magnet half outside. Its corners out there have no mesh to refine."""
    bar = rectangle(32.0, -6.0, 36.0, 12.0)
    model = drawing_model(DOMAIN, [[bar]], replace(SIZE, points=bar.points))
    at = {point["id"]: (point["x"], point["y"]) for point in model["points"]}
    refined = {tuple(round(value, 6) for value in at[tag]) for field in model["fields"] for tag in field["points"]}
    assert refined == {(32.0, -6.0), (32.0, 6.0)}
    with pytest.raises(ValueError, match="not on an outline"):
        drawing_model(DOMAIN, [[bar]], replace(SIZE, points=((0.0, 0.0),)))


def test_circles_that_cross_are_refused() -> None:
    with pytest.raises(ValueError, match="touch or cross"):
        drawing_model(DOMAIN, [[disk(0, 0, 5)], [disk(8, 0, 5)]], SIZE)


@needs_mesher
def test_triangles_follow_every_outline_and_fill_the_drawing() -> None:
    magnet, wire = rotated(rectangle(-18, -6, 36, 12), 30.0), disk(30, 0, 5)
    nodes, triangles = mesh_drawing(DOMAIN, [[magnet], [wire]], SIZE)
    assert _area(nodes, triangles, DOMAIN) == pytest.approx(6800.0, rel=1e-9)
    assert _area(nodes, triangles, magnet) == pytest.approx(432.0, rel=1e-9)
    # The circle is a polygon of at least 24 sides.
    assert _area(nodes, triangles, wire) == pytest.approx(math.pi * 25.0, rel=0.012)
    assert min(_quality(nodes, triangle) for triangle in triangles) > 0.4


@needs_mesher
@pytest.mark.parametrize("surface_magnet", [False, True])
def test_lesson_four_tooth_has_no_sliver_triangles(surface_magnet: bool) -> None:
    """The yoke's curve and the magnet's seat used to leave slivers of quality 0.01."""
    mesh = tutorial_fields._build_iron_saturation_tooth_mesh(mesh_density="normal", surface_magnet=surface_magnet)
    assert min(_quality(mesh["nodes_mm"], triangle) for triangle in mesh["triangles"]) > 0.4
    assert mesh["source_detail"].startswith("MagnetoMesh")
