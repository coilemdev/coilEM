"""Write the fourth-generation Prius reference: its pole drawing and its pinned design.

Source: Gierczynski, Jakubowski, Kupiec, Seredynski, Jaworski and Grzesiak,
"Modeling of the Fourth-Generation Toyota Prius Traction Machine as the Reference
for Future Designs", Energies 2024, 17(19), 4796, https://doi.org/10.3390/en17194796,
licensed CC BY 4.0. Its supplement gives one pole of the machine as a drawing
(File S3.dxf) and the steel's B-H curve (File S1.xlsx).

    python tools/export_prius_gen4_reference.py --dxf "File S3.dxf" --steel "File S1.xlsx"

writes backend/reference_models/prius_gen4_energies_2024.json (the drawing, traced
into closed regions, and the steel points) and, from that file alone,
backend/reference_models/prius_gen4_energies_2024_config.json (the pinned design).
Without --dxf only the design is rewritten.

What the tracing changes in the drawing, all of it recorded in the written file:
end points closer than 5 micrometres become one point (the slot corner fillets
miss their lines by 1.6 micrometres); one arc drawn twice is kept once; an edge
that another edge ends on is split there; points on the circles about the axis
and on the two edges of the pole are put exactly on them (they were within a
billionth of a millimetre); each other arc's centre is recomputed from its end
points and radius; an arc across each slot mouth and a line across each end of
the air gap close the air regions; and the eight conductors of a slot are
replaced by one outline around them, which carries the slot's eight turns.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
# Run with ``python -I`` when reading downloaded files; the repository is then put on the path here.
sys.path.insert(0, str(ROOT))
ASSET = ROOT / "backend/reference_models/prius_gen4_energies_2024.json"
CONFIG = ROOT / "backend/reference_models/prius_gen4_energies_2024_config.json"
EXAMPLE = ROOT / "frontend/src/public/examples/prius-gen4-energies-2024.coilem"

# The supplement's files this tool was written against; another file is refused.
DXF_SHA256 = "04232e370d2815696b8437d84cd3d3116a225f850131f5e166bd7a00f6fe3e55"
STEEL_SHA256 = "9942e153a5fb2ee42a2c111c4775c7b528f0a7e1f1fe69fb46ae699cf16892f4"

SNAP_MM = 5.0e-3
SHAFT_R, ROTOR_R, BORE_R, STATOR_R = 23.5, 70.2, 70.85, 107.5
POLE_SPAN_DEG = 45.0
SLOTS_PER_POLE = 6
CONDUCTORS_PER_SLOT = 8
CONDUCTOR_FILLET_MM = 0.2

SOURCE = {
    "title": "Modeling of the Fourth-Generation Toyota Prius Traction Machine as the Reference for Future Designs",
    "authors": "M. Gierczynski, R. Jakubowski, E. Kupiec, M. Seredynski, M. Jaworski, L. M. Grzesiak",
    "journal": "Energies 2024, 17(19), 4796",
    "doi": "10.3390/en17194796",
    "url": "https://www.mdpi.com/1996-1073/17/19/4796",
    "supplement_url": "https://www.mdpi.com/article/10.3390/en17194796/s1",
    "license": "CC BY 4.0",
    "license_url": "https://creativecommons.org/licenses/by/4.0/",
}
ATTRIBUTION = (
    "Geometry and steel data from Gierczynski et al., Energies 2024, 17(19), 4796, "
    "https://doi.org/10.3390/en17194796, Supplementary Files S3 and S1, licensed CC BY 4.0. "
    "Adapted by coilEM; no endorsement by the authors."
)
MODIFICATION_NOTICE = (
    "coilEM traced the one-pole drawing (File S3.dxf) into closed regions: end points closer than "
    "5 micrometres were merged, a duplicated arc was dropped, edges were split where other edges end on "
    "them, points on circles about the axis and on the pole's two edges were put exactly on them, and other "
    "arc centres were recomputed from their end points and radii. An arc at the bore radius "
    "closes each slot mouth and a line closes each end of the air gap. The eight conductors of each slot "
    "are replaced by one outline around them. Coordinates are the drawing's, in millimetres. The steel "
    "points are File S1's B-H columns; the loss columns are not included."
)


# --- the drawing -------------------------------------------------------------

def read_dxf(path: Path) -> list[dict]:
    """LINE and ARC entities of a plain-text DXF; any other entity is an error."""

    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    pairs = [(lines[i].strip(), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
    section, current, raw = None, None, []
    for index, (code, value) in enumerate(pairs):
        if code == "0":
            current = None
            if value == "SECTION":
                section = pairs[index + 1][1]
            elif section == "ENTITIES" and value != "ENDSEC":
                current = {"type": value}
                raw.append(current)
        elif current is not None:
            current.setdefault(code, value)
    entities = []
    for item in raw:
        if item["type"] == "LINE":
            entities.append({"kind": "line", "start": (float(item["10"]), float(item["20"])),
                             "end": (float(item["11"]), float(item["21"]))})
        elif item["type"] == "ARC":
            if float(item.get("230", "1")) != 1.0:
                raise ValueError("A mirrored arc (extrusion direction -Z) is not expected in this drawing")
            cx, cy, radius = float(item["10"]), float(item["20"]), float(item["40"])
            a0, a1 = float(item["50"]), float(item["51"])
            sweep = (a1 - a0) % 360.0 or 360.0
            entities.append({
                "kind": "arc", "center": (cx, cy), "radius": radius, "sweep": sweep,
                "start": (cx + radius * math.cos(math.radians(a0)), cy + radius * math.sin(math.radians(a0))),
                "end": (cx + radius * math.cos(math.radians(a1)), cy + radius * math.sin(math.radians(a1))),
            })
        else:
            raise ValueError(f"Unexpected DXF entity {item['type']}")
    return entities


class Drawing:
    """Lines and arcs as a planar graph: shared nodes, no duplicates, split at every junction."""

    def __init__(self, entities: list[dict]):
        self.nodes: list[tuple[float, float]] = []
        self.edges: list[dict] = []
        self.snapped: list[float] = []
        self.dropped = 0
        self.split = 0
        self.moved = 0.0
        for entity in entities:
            self.add(entity)

    def add(self, entity: dict) -> None:
        a, b = self.node(entity["start"]), self.node(entity["end"])
        if a == b:
            raise ValueError("An entity shorter than the snapping distance")
        edge = {"a": a, "b": b}
        if entity["kind"] == "arc":
            edge.update(center=entity["center"], radius=entity["radius"], sweep=entity["sweep"])
        self.edges.append(edge)

    def node(self, point) -> int:
        for index, other in enumerate(self.nodes):
            distance = math.dist(point, other)
            if distance < SNAP_MM:
                if distance > 0.0:
                    self.snapped.append(distance)
                return index
        self.nodes.append((float(point[0]), float(point[1])))
        return len(self.nodes) - 1

    def point_at(self, edge: dict, t: float) -> tuple[float, float]:
        a, b = self.nodes[edge["a"]], self.nodes[edge["b"]]
        if "center" not in edge:
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        cx, cy = edge["center"]
        angle = math.atan2(a[1] - cy, a[0] - cx) + t * math.radians(edge["sweep"])
        return (cx + edge["radius"] * math.cos(angle), cy + edge["radius"] * math.sin(angle))

    def position(self, edge: dict, point) -> float | None:
        """Where a point lies along an edge's interior (0..1), or None when it is not on it."""

        a, b = self.nodes[edge["a"]], self.nodes[edge["b"]]
        if "center" not in edge:
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            t = ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / length**2
            off = abs((point[0] - a[0]) * dy - (point[1] - a[1]) * dx) / length
            margin = SNAP_MM / length
        else:
            cx, cy = edge["center"]
            off = abs(math.dist(point, (cx, cy)) - edge["radius"])
            sweep = math.radians(edge["sweep"])
            start = math.atan2(a[1] - cy, a[0] - cx)
            t = ((math.atan2(point[1] - cy, point[0] - cx) - start) % math.tau) / sweep
            margin = SNAP_MM / (edge["radius"] * sweep)
        return t if off < SNAP_MM and margin < t < 1.0 - margin else None

    def key(self, edge: dict):
        ends = tuple(sorted((edge["a"], edge["b"])))
        if "center" not in edge:
            return ends, None
        # Two arcs between the same points are the same edge only when they bulge the same way.
        a, b, mid = self.nodes[ends[0]], self.nodes[ends[1]], self.point_at(edge, 0.5)
        side = (b[0] - a[0]) * (mid[1] - a[1]) - (b[1] - a[1]) * (mid[0] - a[0])
        return ends, (round(edge["radius"], 3), side > 0)

    def clean(self) -> None:
        self._drop_duplicates()
        pieces = []
        for edge in self.edges:
            cuts = sorted((t, index) for index, point in enumerate(self.nodes)
                          if index not in (edge["a"], edge["b"]) and (t := self.position(edge, point)) is not None)
            self.split += len(cuts)
            previous_t, previous = 0.0, edge["a"]
            for t, index in [*cuts, (1.0, edge["b"])]:
                piece = {"a": previous, "b": index}
                if "center" in edge:
                    piece.update(center=edge["center"], radius=edge["radius"], sweep=edge["sweep"] * (t - previous_t))
                pieces.append(piece)
                previous_t, previous = t, index
        self.edges = pieces
        self._drop_duplicates()
        # Circles about the axis and the pole's two edges are exact in the machine; make them exact here,
        # so that turned copies of the pole join point for point.
        self.nodes = [_on_pole_edge(node) for node in self.nodes]
        for edge in self.edges:
            if "center" in edge and math.hypot(*edge["center"]) < 1e-6:
                edge["center"] = (0.0, 0.0)
                for index in (edge["a"], edge["b"]):
                    moved = _on_pole_edge(self.nodes[index], edge["radius"])
                    self.moved = max(self.moved, math.dist(moved, self.nodes[index]))
                    self.nodes[index] = moved
        for edge in self.edges:
            if "center" in edge:
                self._recentre(edge)

    def _drop_duplicates(self) -> None:
        seen, kept = set(), []
        for edge in self.edges:
            key = self.key(edge)
            if key in seen:
                self.dropped += 1
            else:
                seen.add(key)
                kept.append(edge)
        self.edges = kept

    def _recentre(self, edge: dict) -> None:
        """The arc's centre and sweep from its end points, radius and side, so both ends lie on it exactly."""

        a, b = self.nodes[edge["a"]], self.nodes[edge["b"]]
        centre = edge["center"]
        if centre != (0.0, 0.0):
            chord = math.dist(a, b)
            height = math.sqrt(max(edge["radius"] ** 2 - (chord / 2) ** 2, 0.0))
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            nx, ny = -(b[1] - a[1]) / chord, (b[0] - a[0]) / chord
            centre = min(((mx + s * height * nx, my + s * height * ny) for s in (1.0, -1.0)),
                         key=lambda c: math.dist(c, edge["center"]))
        start = math.atan2(a[1] - centre[1], a[0] - centre[0])
        end = math.atan2(b[1] - centre[1], b[0] - centre[0])
        edge["center"] = centre
        edge["sweep"] = math.degrees((end - start) % math.tau)

    # --- faces ---------------------------------------------------------------

    def ends(self, signed: int) -> tuple[int, int]:
        edge = self.edges[abs(signed) - 1]
        return (edge["a"], edge["b"]) if signed > 0 else (edge["b"], edge["a"])

    def sweep(self, signed: int) -> float:
        edge = self.edges[abs(signed) - 1]
        return math.copysign(edge["sweep"], signed) if "center" in edge else 0.0

    def _leaving(self, signed: int) -> tuple[float, float]:
        """Direction and signed curvature of an edge as it leaves its start node."""

        edge = self.edges[abs(signed) - 1]
        a, b = (self.nodes[i] for i in self.ends(signed))
        if "center" not in edge:
            return math.atan2(b[1] - a[1], b[0] - a[0]) % math.tau, 0.0
        sweep = self.sweep(signed)
        radial = math.atan2(a[1] - edge["center"][1], a[0] - edge["center"][0])
        return (radial + math.copysign(math.pi / 2, sweep)) % math.tau, math.copysign(1.0 / edge["radius"], sweep)

    def area(self, loop: list[int]) -> float:
        total = 0.0
        for signed in loop:
            edge = self.edges[abs(signed) - 1]
            a, b = (self.nodes[i] for i in self.ends(signed))
            if "center" not in edge:
                total += a[0] * b[1] - b[0] * a[1]
            else:
                cx, cy = edge["center"]
                total += cx * (b[1] - a[1]) - cy * (b[0] - a[0]) + edge["radius"] ** 2 * math.radians(self.sweep(signed))
        return total / 2

    def polygon(self, loop: list[int]) -> list[tuple[float, float]]:
        points = []
        for signed in loop:
            edge = self.edges[abs(signed) - 1]
            steps = max(2, math.ceil(abs(self.sweep(signed)))) if "center" in edge else 1
            base = edge if signed > 0 else None
            for k in range(steps):
                t = k / steps
                points.append(self.point_at(edge, t if base else 1.0 - t))
        return points

    def faces(self) -> list[dict]:
        """Bounded faces, each with the loops of the islands inside it."""

        outgoing = defaultdict(list)
        group = list(range(len(self.nodes)))

        def root(i):
            while group[i] != i:
                group[i] = group[group[i]]
                i = group[i]
            return i

        for index, edge in enumerate(self.edges, 1):
            outgoing[edge["a"]].append(index)
            outgoing[edge["b"]].append(-index)
            group[root(edge["a"])] = root(edge["b"])
        for node, fan in outgoing.items():
            if len(fan) < 2:
                raise ValueError(f"An edge ends in the open at {self.nodes[node]}")
            fan.sort(key=lambda s: (round(self._leaving(s)[0], 7), self._leaving(s)[1]))
        unseen = {signed for fan in outgoing.values() for signed in fan}
        loops = []
        while unseen:
            first = signed = min(unseen)
            loop = []
            while True:
                unseen.remove(signed)
                loop.append(signed)
                fan = outgoing[self.ends(signed)[1]]
                signed = fan[(fan.index(-signed) - 1) % len(fan)]
                if signed == first:
                    break
            loops.append((loop, root(self.ends(first)[0])))
        faces = [{"outer": loop, "holes": [], "component": component, "polygon": self.polygon(loop)}
                 for loop, component in loops if self.area(loop) > 1e-9]
        for loop, component in loops:
            if self.area(loop) >= -1e-9:
                continue
            point = self.nodes[self.ends(loop[0])[0]]
            hosts = [face for face in faces if face["component"] != component and _inside(face["polygon"], point)]
            if hosts:
                min(hosts, key=lambda face: self.area(face["outer"]))["holes"].append(loop)
        for face in faces:
            face["area"] = self.area(face["outer"]) + sum(self.area(hole) for hole in face["holes"])
            face["nodes"] = [self.nodes[self.ends(signed)[0]] for signed in face["outer"]]
        return faces

    def segments(self, loop: list[int]) -> list[dict]:
        result = []
        for signed in loop:
            edge = self.edges[abs(signed) - 1]
            a, b = (self.nodes[i] for i in self.ends(signed))
            if "center" not in edge:
                result.append({"kind": "line", "start": list(a), "end": list(b)})
            else:
                result.append({"kind": "arc", "start": list(a), "end": list(b), "center": list(edge["center"]),
                               "radius_mm": edge["radius"], "sweep_deg": self.sweep(signed)})
        return result


def _on_pole_edge(point, radius: float | None = None) -> tuple[float, float]:
    """The point put exactly on a pole edge it lies on, and on the circle of ``radius`` about the axis."""

    r = math.hypot(*point) if radius is None else radius
    angle = math.atan2(point[1], point[0])
    if r == 0.0 or abs(angle) < 1e-9:
        return (r, 0.0)
    if abs(angle - math.radians(POLE_SPAN_DEG)) < 1e-9:
        return (r * math.sqrt(0.5), r * math.sqrt(0.5))
    return point if radius is None else (r * math.cos(angle), r * math.sin(angle))


def _inside(polygon, point) -> bool:
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(polygon, polygon[-1:] + polygon[:-1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _polar(point) -> tuple[float, float]:
    return math.hypot(*point), math.degrees(math.atan2(point[1], point[0]))


def _reversed(segments: list[dict]) -> list[dict]:
    return [{**s, "start": s["end"], "end": s["start"], **({"sweep_deg": -s["sweep_deg"]} if s["kind"] == "arc" else {})}
            for s in reversed(segments)]


def _on_circle(segment: dict, radius: float) -> bool:
    return (segment["kind"] == "arc" and math.hypot(*segment["center"]) < 1e-6
            and abs(segment["radius_mm"] - radius) < 1e-6)


def _rounded_rectangle(u0, u1, v0, v1, fillet, axis_deg) -> list[dict]:
    """A filleted rectangle given in a slot's frame (u along the slot axis, v across it)."""

    cos, sin = math.cos(math.radians(axis_deg)), math.sin(math.radians(axis_deg))

    def xy(u, v):
        return [u * cos - v * sin, u * sin + v * cos]

    r = fillet
    corners = [(u1 - r, v0 + r, -90.0), (u1 - r, v1 - r, 0.0), (u0 + r, v1 - r, 90.0), (u0 + r, v0 + r, 180.0)]
    starts = [(u0 + r, v0), (u1, v0 + r), (u1 - r, v1), (u0, v1 - r)]
    stops = [(u1 - r, v0), (u1, v1 - r), (u0 + r, v1), (u0, v0 + r)]
    loop = []
    for (su, sv), (eu, ev), (cu, cv, _), after in zip(starts, stops, corners, [starts[1], starts[2], starts[3], starts[0]]):
        loop.append({"kind": "line", "start": xy(su, sv), "end": xy(eu, ev)})
        loop.append({"kind": "arc", "start": xy(eu, ev), "end": xy(*after), "center": xy(cu, cv),
                     "radius_mm": r, "sweep_deg": 90.0})
    return loop


def pole_geometry(dxf: Path) -> dict:
    """The one-pole drawing as closed regions and boundary chains, in the drawing's own frame."""

    drawing = Drawing(read_dxf(dxf))
    # Close the air gap at both ends of the pole and across each slot mouth.
    for angle in (0.0, POLE_SPAN_DEG):
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        drawing.add({"kind": "line", "start": (ROTOR_R * cos, ROTOR_R * sin), "end": (BORE_R * cos, BORE_R * sin)})
    bore = sorted((angle, index) for index, node in enumerate(drawing.nodes)
                  for radius, angle in [_polar(node)] if abs(radius - BORE_R) < 1e-6)
    joined = {frozenset((e["a"], e["b"])) for e in drawing.edges if "center" in e and abs(e["radius"] - BORE_R) < 1e-9}
    mouths = 0
    for (a0, i), (a1, j) in zip(bore, bore[1:]):
        if frozenset((i, j)) not in joined:
            drawing.edges.append({"a": i, "b": j, "center": (0.0, 0.0), "radius": BORE_R, "sweep": a1 - a0})
            mouths += 1
    if mouths != SLOTS_PER_POLE:
        raise ValueError(f"Expected {SLOTS_PER_POLE} slot mouths, found {mouths}")
    drawing.clean()
    faces = drawing.faces()

    def radii(face):
        values = [math.hypot(*node) for node in face["nodes"]]
        return min(values), max(values)

    def centre_angle(face):
        xs, ys = zip(*face["polygon"])
        return math.degrees(math.atan2(sum(ys), sum(xs)))

    def loop(face):
        return drawing.segments(face["outer"])

    stator = max(faces, key=lambda f: radii(f)[1] * 1e6 + f["area"])
    conductors = [f for f in faces if radii(f)[0] > BORE_R and len(f["outer"]) == 8 and not f["holes"] and f is not stator]
    slots = sorted((f for f in faces if len(f["holes"]) == CONDUCTORS_PER_SLOT), key=centre_angle)
    airgap = next(f for f in faces if abs(radii(f)[0] - ROTOR_R) < 1e-6 and abs(radii(f)[1] - BORE_R) < 1e-6)
    shaft = next(f for f in faces if radii(f)[0] < 1e-9)
    rotor = next(f for f in faces if len(f["holes"]) == 6 and radii(f)[1] <= ROTOR_R + 1e-6)
    notches = sorted((f for f in faces if len(f["outer"]) == 2 and abs(radii(f)[1] - ROTOR_R) < 1e-6), key=centre_angle)
    taken = {id(f) for f in (stator, airgap, shaft, rotor, *conductors, *slots, *notches)}
    inner = [f for f in faces if id(f) not in taken]
    magnets = sorted((f for f in inner if all("center" not in drawing.edges[abs(s) - 1] for s in f["outer"])), key=centre_angle)
    others = [f for f in inner if f not in magnets]
    if (len(conductors), len(slots), len(notches), len(magnets), len(others)) != (48, 6, 4, 3, 6):
        raise ValueError("The drawing did not split into the expected regions")

    # Rotor: every hole of the lamination is a pocket (a magnet and the air around it) or an empty hole.
    rotor_surfaces = []
    names = ("side_a", "centre", "side_b")
    axis = POLE_SPAN_DEG / 2
    for name, magnet in zip(names, magnets):
        corners = [node for node, before, after in zip(magnet["nodes"], magnet["nodes"][-1:] + magnet["nodes"][:-1],
                                                      magnet["nodes"][1:] + magnet["nodes"][:1])
                   if abs((node[0] - before[0]) * (after[1] - node[1]) - (node[1] - before[1]) * (after[0] - node[0])) > 1e-6]
        if len(corners) != 4:
            raise ValueError("A magnet is not a rectangle")
        sides = sorted(math.dist(corners[i], corners[(i + 1) % 4]) for i in range(4))
        long_edge = max(((corners[i], corners[(i + 1) % 4]) for i in range(4)), key=lambda e: math.dist(*e))
        along = math.degrees(math.atan2(long_edge[1][1] - long_edge[0][1], long_edge[1][0] - long_edge[0][0]))
        # Magnetised through the thickness, towards the pole's gap face: the normal nearer the pole axis.
        direction = min(((along + 90.0) % 360.0, (along - 90.0) % 360.0),
                        key=lambda a: abs((a - axis + 180.0) % 360.0 - 180.0))
        rotor_surfaces.append({"label": f"magnet_{name}", "role": "magnet", "loops": [loop(magnet)],
                               "area_mm2": magnet["area"], "size_mm": [sides[3], sides[0]],
                               "corners": [list(c) for c in corners], "north_magnetization_deg": direction})
    for hole in rotor["holes"]:
        outline = drawing.polygon(hole)
        inside = [f for f in others if _inside(outline, f["nodes"][0]) or any(_inside(outline, n) for n in f["nodes"])]
        holds_magnet = [m for m in magnets if any(_inside(outline, n) for n in m["polygon"])]
        if len(inside) != 1:
            raise ValueError("A rotor hole does not hold exactly one air region")
        air = inside[0]
        if holds_magnet:
            name = names[magnets.index(holds_magnet[0])]
            label, role = f"pocket_air_{name}", "pocket_air"
        elif abs(centre_angle(air) - axis) < 0.5:
            label, role = "lightening_hole", "hole_air"
        else:
            label, role = f"barrier_{'a' if centre_angle(air) < axis else 'b'}", "hole_air"
        rotor_surfaces.append({"label": label, "role": role, "loops": [loop(air)], "area_mm2": air["area"]})
    for index, notch in enumerate(notches):
        rotor_surfaces.append({"label": f"notch_{index}", "role": "notch_air", "loops": [loop(notch)], "area_mm2": notch["area"]})
    rotor_surfaces.sort(key=lambda s: s["label"])

    def chain(face, keep):
        """The run of a face's outline that ``keep`` selects, ordered from the 0 degree end of the pole."""

        segments = loop(face)
        flags = [keep(s) for s in segments]
        start = next(i for i in range(len(segments)) if flags[i] and not flags[i - 1])
        run = []
        for k in range(len(segments)):
            if not flags[(start + k) % len(segments)]:
                break
            run.append(segments[(start + k) % len(segments)])
        if len(run) != sum(flags):
            raise ValueError("A boundary chain is not one run")
        return run if _polar(run[0]["start"])[1] < _polar(run[-1]["end"])[1] else _reversed(run)

    def radial(segment):
        angles = {round(_polar(segment[k])[1], 6) for k in ("start", "end") if math.hypot(*segment[k]) > 1e-9}
        return segment["kind"] == "line" and len(angles) <= 1 and angles <= {0.0, POLE_SPAN_DEG}

    bore_chain = chain(stator, lambda s: not radial(s) and not _on_circle(s, STATOR_R))
    iron_surface = chain(rotor, lambda s: not radial(s) and not _on_circle(s, SHAFT_R))
    gap_surface = chain(airgap, lambda s: _on_circle(s, ROTOR_R))

    slot_records = []
    for index, slot in enumerate(slots):
        axis_deg = (index + 0.5) * POLE_SPAN_DEG / SLOTS_PER_POLE
        cos, sin = math.cos(math.radians(axis_deg)), math.sin(math.radians(axis_deg))
        mine = [c for c in conductors if _inside(slot["polygon"], c["nodes"][0])]
        if len(mine) != CONDUCTORS_PER_SLOT:
            raise ValueError("A slot does not hold eight conductors")
        u = [n[0] * cos + n[1] * sin for c in mine for n in c["nodes"]]
        v = [-n[0] * sin + n[1] * cos for c in mine for n in c["nodes"]]
        mouth = next(s for s in loop(slot) if _on_circle(s, BORE_R))
        slot_records.append({
            # The mouth arc runs clockwise, as the slot's own counterclockwise outline passes it.
            "slot": index, "axis_deg": axis_deg, "mouth_arc": mouth,
            "winding": _rounded_rectangle(min(u), max(u), min(v), max(v), CONDUCTOR_FILLET_MM, axis_deg),
            "winding_area_mm2": (max(u) - min(u)) * (max(v) - min(v)) - (4 - math.pi) * CONDUCTOR_FILLET_MM**2,
            "conductor_area_mm2": sum(c["area"] for c in mine), "slot_area_mm2": slot["area"] + sum(c["area"] for c in mine),
        })
    # Every bore-chain segment that is not a bore arc is a slot wall; tag it with its slot.
    for segment in bore_chain:
        if _on_circle(segment, BORE_R):
            segment["slot"] = None
        else:
            angle = _polar([(segment["start"][0] + segment["end"][0]) / 2, (segment["start"][1] + segment["end"][1]) / 2])[1]
            segment["slot"] = int(angle // (POLE_SPAN_DEG / SLOTS_PER_POLE))
    covered = sum(f["area"] for f in faces)
    sector = math.pi * STATOR_R**2 * POLE_SPAN_DEG / 360.0
    if not math.isclose(covered, sector, rel_tol=1e-9):
        raise ValueError(f"Regions cover {covered} mm2, not the {sector} mm2 pole")
    return {
        "pole": {"span_deg": POLE_SPAN_DEG, "axis_deg": axis},
        "radii_mm": {"shaft": SHAFT_R, "rotor": ROTOR_R, "stator_bore": BORE_R, "stator_outer": STATOR_R},
        "tracing": {"snap_mm": SNAP_MM, "points_merged": len(drawing.snapped), "largest_merge_mm": max(drawing.snapped, default=0.0),
                    "duplicate_edges_dropped": drawing.dropped, "edges_split": drawing.split,
                    "largest_move_onto_circle_mm": drawing.moved},
        "areas_mm2": {"stator_iron": stator["area"], "rotor_iron": rotor["area"], "airgap": airgap["area"], "shaft": shaft["area"],
                      "pole_sector": sector},
        "stator": {"bore_chain": bore_chain, "slots": slot_records},
        "rotor": {"iron_surface_chain": iron_surface, "gap_surface_chain": gap_surface,
                  "iron_holes": [_reversed(drawing.segments(hole)) for hole in rotor["holes"]],
                  "per_pole": {"magnet": 3, "pocket_air": 3, "hole_air": 3, "notch_air": 4}, "surfaces": rotor_surfaces},
    }


# --- the steel ---------------------------------------------------------------

def read_steel(path: Path) -> list[list[float]]:
    """The B [T] and H [A/m] columns of File S1.xlsx (standard library only)."""

    spreadsheet = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    archive = zipfile.ZipFile(path)
    strings = ["".join(t.text or "" for t in item.iter(f"{spreadsheet}t"))
               for item in ElementTree.fromstring(archive.read("xl/sharedStrings.xml")).findall(f"{spreadsheet}si")]
    sheet = next(name for name in archive.namelist() if re.fullmatch(r"xl/worksheets/sheet1\.xml", name))
    rows = []
    for row in ElementTree.fromstring(archive.read(sheet)).iter(f"{spreadsheet}row"):
        cells = {}
        for cell in row.findall(f"{spreadsheet}c"):
            value = cell.find(f"{spreadsheet}v")
            if value is not None:
                column = re.match(r"[A-Z]+", cell.get("r")).group(0)
                cells[column] = strings[int(value.text)] if cell.get("t") == "s" else float(value.text)
        rows.append(cells)
    header = next(i for i, cells in enumerate(rows) if cells.get("B") == "B [T]" and cells.get("C") == "H[A/m]")
    points = [[cells["B"], cells["C"]] for cells in rows[header + 1:] if isinstance(cells.get("B"), float) and isinstance(cells.get("C"), float)]
    if points[0] != [0.0, 0.0] or len(points) != 27:
        raise ValueError("File S1's B-H columns are not the expected 27 points from the origin")
    return points


def geometry_asset(dxf: Path, steel: Path) -> dict:
    digests = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in (("dxf", dxf), ("steel", steel))}
    if digests != {"dxf": DXF_SHA256, "steel": STEEL_SHA256}:
        raise ValueError("These are not the supplement files this tool was written against")
    return {
        "schema": "coilem.prius_gen4_pole_geometry/v1",
        "source": {**SOURCE, "geometry_file": "File S3.dxf", "geometry_file_sha256": digests["dxf"],
                   "steel_file": "File S1.xlsx", "steel_file_sha256": digests["steel"]},
        "attribution": ATTRIBUTION,
        "modification_notice": MODIFICATION_NOTICE,
        "units": "mm",
        **pole_geometry(dxf),
        "steel": {"name": "27HF1500", "lamination_thickness_mm": 0.27, "bh_points_T_A_per_m": read_steel(steel)},
    }


# --- the pinned design -------------------------------------------------------

def reference_config() -> dict:
    """The pinned design, from the written drawing file alone."""

    from backend.models import MotorConfig
    from backend.reference_models import prius_gen4

    steel = prius_gen4.custom_steel()
    radii = prius_gen4.source()["radii_mm"]
    stator = prius_gen4.source()["stator"]
    mouth = stator["slots"][0]["mouth_arc"]
    slot_bottom = max(math.hypot(*s[k]) for s in stator["bore_chain"] if s["slot"] == 0 for k in ("start", "end"))
    magnet = next(s for s in prius_gen4.source()["rotor"]["surfaces"] if s["role"] == "magnet")
    # The design panel's stand-in sections. The solved geometry is the drawing; these give the
    # main dimensions to the health checks, the mesher's size fields and the winding model.
    config = {
        "schema_version": "1.0",
        "topology": "IPM",
        "stator": {
            "OD_mm": 2 * radii["stator_outer"],
            "ID_mm": 2 * radii["stator_bore"],
            "slot_count": 48,
            # Stator lamination length (the paper's Table 2); the rotor's is 60.0 mm.
            "stack_length_mm": 59.7,
            "slot_opening_mm": round(math.dist(mouth["start"], mouth["end"]), 4),
            # Parallel-sided slots: the tooth at the bore end of the slot body.
            "tooth_width_mm": 5.55,
            "yoke_thickness_mm": round(radii["stator_outer"] - slot_bottom, 4),
            "tooth_shoe_enabled": False,
        },
        "rotor": {
            "OD_mm": 2 * radii["rotor"],
            "ID_mm": 2 * radii["shaft"],
            "magnet_thickness_mm": round(magnet["size_mm"][1], 6),
            "magnet_width_mm": round(magnet["size_mm"][0], 6),
            "pole_count": 8,
            "magnet_embrace": 0.67,
            "ipm_topology": "v_shape",
            "v_angle_deg": 60.0,
            "v_depth_mm": 16.0,
            "inner_web_thickness_mm": 8.0,
            "outer_bridge_thickness_mm": 1.5,
            "pocket_clearance_mm": 0.0,
        },
        # Hairpin winding: eight conductors in each slot, all of one phase, span 1 to 7, in series.
        "winding": {"type": "distributed", "turns_per_coil": 8, "layers": 1, "parallel_paths": 1, "coil_span": 6},
        "materials": {
            "stator_steel": steel.id,
            "rotor_steel": steel.id,
            "magnet_grade": prius_gen4.MAGNET_GRADE,
            "conductor": "copper",
            "custom_steels": {steel.id: steel.model_dump(mode="json")},
        },
        "solve_params": {
            "solve_quality": "custom",
            "rotor_sweep_range_deg": 360.0,
            "rotor_step_deg": 6.0,
            "mesh_density": "normal",
            "mesh_source": "native",
            "mesher": "gmsh",
            "corner_refinement": False,
            "slot_sidewall_refinement": False,
            "current_amplitude_A": prius_gen4.PEAK_TORQUE_CURRENT_A,
            "current_amplitude_convention": "peak",
            "current_angle_deg": prius_gen4.PEAK_TORQUE_GAMMA_DEG,
            "excitation_mode": "sinusoidal",
            "commutation_advance_deg": 0.0,
            "phase_connection": "wye",
            "rated_speed_rpm": 550,
            "motor_input_dc_bus_V": 600.0,
            "max_nonlinear_iterations": 200,
            "nonlinear_solver": "newton",
            "linear_solver_preconditioner": "direct",
            "linear_steel_mu_rel": None,
            "field_composition_source": "resultant",
            "rotor_rotation_model": "remesh_per_step",
            "torque_method": "weighted_stress",
            "mesh_build": "precise",
        },
        "solve_options": {
            "torque_sweep": True, "back_emf": True, "flux_density": False,
            "cogging_torque": False, "torque_speed_envelope": False, "thd_analysis": False,
        },
    }
    # Validated as an ordinary design: the reference check reads the file this writes. The magnet
    # temperature is the reference's own (an ordinary design has no coefficients for this grade).
    validated = MotorConfig.model_validate(config).model_dump(mode="json")
    validated["solve_params"]["magnet_temperature_C"] = 40
    return {**validated, "geometry_reference": prius_gen4.REFERENCE, "reference_case": None}


# The notice the app keeps in saved design files (frontend/src/public/publishedReferences.ts holds the same text).
EXAMPLE_NOTICE = {
    "source": (
        'M. Gierczynski, R. Jakubowski, E. Kupiec, M. Seredynski, M. Jaworski, L. M. Grzesiak, "Modeling of the '
        'Fourth-Generation Toyota Prius Traction Machine as the Reference for Future Designs", Energies 2024, '
        "17(19), 4796, https://doi.org/10.3390/en17194796 (supplementary files S1 and S3)"
    ),
    "license": "CC BY 4.0, https://creativecommons.org/licenses/by/4.0/",
    "modification_notice": (
        "Adapted by coilEM: the one-pole drawing is traced into closed regions and repeated eight times, with the "
        "stator turned -3.75 degrees and the rotor -22.5 degrees; the eight conductors of each slot are one winding "
        "region; the shaft is air; the lamination stacking factor 0.97 is folded into the steel curve."
    ),
    "affiliation_notice": (
        "Adapted from the article's supplementary files. No affiliation with or endorsement by its authors, "
        "the publisher or Toyota."
    ),
}


def example_design() -> dict:
    """The app's bundled design file: the pinned design at the paper's peak-torque point, meshed by MagnetoMesh."""

    config = reference_config()
    config["solve_params"]["mesher"] = "magnetomesh"
    return {
        "openem_schema_version": 4,
        "openem_version": "0.6.1",
        "name": "Prius Gen 4 8p48s",
        "description": (
            "Fourth-generation Toyota Prius traction motor from the published drawing: 250 A peak at the paper's "
            "peak-torque point (id -202.7 A, iq 146.3 A), 550 rpm, magnets at 40 C."
        ),
        "reference_notice": EXAMPLE_NOTICE,
        **config,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dxf", type=Path, help="Supplementary File S3.dxf")
    parser.add_argument("--steel", type=Path, help="Supplementary File S1.xlsx")
    args = parser.parse_args()
    if args.dxf or args.steel:
        if not (args.dxf and args.steel):
            parser.error("--dxf and --steel go together")
        ASSET.write_text(json.dumps(geometry_asset(args.dxf, args.steel), indent=0) + "\n", encoding="utf-8")
    CONFIG.write_text(json.dumps(reference_config(), indent=1) + "\n", encoding="utf-8")
    EXAMPLE.write_text(json.dumps(example_design(), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
