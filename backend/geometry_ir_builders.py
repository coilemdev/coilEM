"""Compose generic radial stators with surface, flat or single-V magnet rotors.

These builders accept component dimensions directly. Saved MotorConfig designs
can use the shared builders via geometry_ir_from_config.
Both produce the same typed regions and physical metadata.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal, Sequence, Union

from backend.geometry_ir import (
    GEOMETRY_IR_VERSION,
    OUTER_ROTOR_DIRICHLET_TAG,
    GeometryIRLoop,
    GeometryIRPoint,
    GeometryIRSegment,
    _circle_loop,
    _equal_area_radius,
    _loop_area_mm2,
    _point,
    _polygon_loop,
    _wall_angle_at_radius,
)
from backend.geometry_ir_motor import GeometryIR, GeometryIRRegion
from backend.geometry_ir_physics import (
    AirgapSpec,
    MagnetizationModel,
    SteelMaterialSpec,
    WindingRegionSpec,
    default_magnet_br_and_mur,
    magnet_grade_from_key,
)
from backend.geometry_shapes import SurfaceProfile, surface_profile
from backend.winding_utils import (
    concentrated_slot_layer_assignments,
    distributed_slot_layer_assignments,
)

_TWO_PI = 2.0 * math.pi

SlotShape = Literal[
    # Dataset vocabulary, drawn as on main (see LEGACY_SLOT_SHAPES).
    "parallel_tooth", "trapezoidal", "open_rectangular", "round_bottom",
    # Product slot shapes (geometry_ir_from_config.PRODUCT_SLOT_BUILDER_NAMES).
    "tapered", "constant_width_tooth", "parallel_slot", "rounded_slot",
]
LayerSplitMode = Literal["radial", "side_by_side"]
RotorLayout = Literal["inner", "outer"]


# ---------------------------------------------------------------------------
# Winding specification helpers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CoilSideAssignment:
    """Explicit winding assignment for one coil side inside a stator slot."""

    slot_index: int
    layer: int  # 1-based layer index
    phase: Literal["A", "B", "C"]
    direction: Literal["in", "out"]
    turns_per_coil: int = 10
    parallel_paths: int = 1
    turn_fraction: float = 1.0


def generate_three_phase_winding(
    slot_count: int,
    pole_count: int,
    *,
    layers: int = 2,
    coil_pitch_slots: int | None = None,
    turns_per_coil: int = 10,
    parallel_paths: int = 1,
    winding_type: Literal["auto", "distributed", "concentrated"] = "auto",
) -> tuple[CoilSideAssignment, ...]:
    """Generate a balanced 3-phase slot-layer winding table using CoilEM's canonical rules."""
    if slot_count < 3 or pole_count < 2 or pole_count % 2 != 0:
        raise ValueError(f"Invalid slot_count={slot_count}, pole_count={pole_count}")
    if layers < 1:
        raise ValueError(f"layers must be >= 1, got {layers}")

    q_num = slot_count
    q_den = 3 * pole_count
    use_conc = (
        winding_type == "concentrated"
        or (winding_type == "auto" and (q_num < q_den or (slot_count % (3 * pole_count) != 0 and slot_count <= 2 * pole_count)))
    )

    out: list[CoilSideAssignment] = []
    full_pitch = max(1, round(slot_count / pole_count))
    pitch = full_pitch if coil_pitch_slots is None else max(1, int(coil_pitch_slots))

    for s in range(slot_count):
        base_layers = min(layers, 2)
        if use_conc:
            base_sides = concentrated_slot_layer_assignments(s, slot_count, pole_count, base_layers)
        else:
            base_sides = distributed_slot_layer_assignments(s, slot_count, pole_count, base_layers, pitch)

        if not base_sides:
            raise ValueError(f"No winding assignment for slot {s}")
        for index in range(layers):
            side = base_sides[index % len(base_sides)]
            fraction = float(side.turn_fraction) if len(base_sides) == layers else 1.0 / layers
            out.append(CoilSideAssignment(
                slot_index=s, layer=index + 1, phase=side.phase, direction=side.direction,
                turns_per_coil=turns_per_coil, parallel_paths=parallel_paths, turn_fraction=fraction,
            ))
    return tuple(out)


# ---------------------------------------------------------------------------
# Generic Stator specification & watertight builder
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GenericStatorSpec:
    """Topology-agnostic radial-flux stator specification."""

    rotor_layout: RotorLayout = "inner"
    slot_count: int = 24
    outer_radius_mm: float = 80.0
    inner_radius_mm: float = 52.0
    yoke_thickness_mm: float = 12.0
    tooth_width_mm: float = 7.0
    slot_shape: SlotShape = "parallel_tooth"
    slot_opening_mm: float = 3.0
    tooth_shoe_height_mm: float = 1.5
    slot_width_mm: float | None = None
    slot_bottom_radius_mm: float | None = None  # used by "round_bottom" and "rounded_slot"
    tooth_shoe_overhang_mm: float = 0.0  # used when slot_shape == "tapered": how far each shoe tip overhangs the tooth
    layers: int = 2
    layer_split_mode: LayerSplitMode = "radial"
    turns_per_coil: int = 12
    parallel_paths: int = 1
    coil_pitch_slots: int | None = None
    winding_type: Literal["auto", "distributed", "concentrated"] = "auto"
    winding_table: tuple[CoilSideAssignment, ...] | None = None
    steel_material_id: str = "M350-50A"
    steel_bh_sha256: str | None = None
    stack_length_mm: float = 60.0
    # Outer rotor only: draw the hole inside the stator as an air region. Without it
    # the hub bore is the edge of the model, where the field boundary condition applies.
    hub_bore_air: bool = True

    @property
    def bore_radius_mm(self) -> float:
        return self.inner_radius_mm if self.rotor_layout == "inner" else self.outer_radius_mm


def _rot_xy(x: float, y: float, angle_rad: float) -> tuple[float, float]:
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    return (x * c - y * s, x * s + y * c)


def _local_to_global_pt(r_along: float, t_perp: float, angle_rad: float) -> GeometryIRPoint:
    """Convert pole/slot local (radial_x, tangential_y) at axis ``angle_rad`` to global XY."""
    x, y = _rot_xy(r_along, t_perp, angle_rad)
    return GeometryIRPoint(x, y)


def _seg_arc_origin(p0: GeometryIRPoint, p1: GeometryIRPoint, radius_mm: float) -> GeometryIRSegment:
    """Build an origin-centered circular arc segment taking the shortest sweep from p0 to p1."""
    a0 = math.atan2(p0.y_mm, p0.x_mm)
    a1 = math.atan2(p1.y_mm, p1.x_mm)
    sweep = math.atan2(math.sin(a1 - a0), math.cos(a1 - a0))
    return GeometryIRSegment(
        kind="arc",
        start=p0,
        end=p1,
        center=GeometryIRPoint(0.0, 0.0),
        radius_mm=radius_mm,
        sweep_deg=math.degrees(sweep),
    )


# A circle's arcs are divided above this (117 degrees). A part that shares the circle then needs the
# same corners: see geometry_ir_from_config._with_shared_corners.
LONGEST_CIRCLE_ARC_RAD = 0.65 * math.pi


def _circle_loop_at_angles(loop_id: str, radius_mm: float, angles_rad: Sequence[float]) -> GeometryIRLoop:
    """Create an origin-centered full circle split exactly at the given sorted vertex angles."""
    uniq: list[float] = []
    for a in sorted(ang % _TWO_PI for ang in angles_rad):
        if not uniq or abs(a - uniq[-1]) > 1.0e-7:
            uniq.append(a)
    if len(uniq) > 1 and abs((uniq[0] + _TWO_PI) - uniq[-1]) <= 1.0e-7:
        uniq.pop()
    if len(uniq) < 3:
        return _circle_loop(loop_id, radius_mm)

    # Subdivide any longer arc so the mesher stays well-conditioned (< 180 deg per arc)
    refined: list[float] = []
    n = len(uniq)
    for i in range(n):
        a0 = uniq[i]
        a1 = uniq[(i + 1) % n]
        if a1 <= a0:
            a1 += _TWO_PI
        span = a1 - a0
        steps = max(1, int(math.ceil(span / LONGEST_CIRCLE_ARC_RAD)))
        for k in range(steps):
            refined.append((a0 + span * (k / steps)) % _TWO_PI)

    origin = GeometryIRPoint(0.0, 0.0)
    pts = tuple(_point(radius_mm, a) for a in refined)
    segs: list[GeometryIRSegment] = []
    m = len(pts)
    for i in range(m):
        a0 = refined[i]
        a1 = refined[(i + 1) % m]
        sweep = (a1 - a0) % _TWO_PI
        if sweep <= 1.0e-9:
            sweep = _TWO_PI
        segs.append(
            GeometryIRSegment(
                kind="arc",
                start=pts[i],
                end=pts[(i + 1) % m],
                center=origin,
                radius_mm=radius_mm,
                sweep_deg=math.degrees(sweep),
            )
        )
    return GeometryIRLoop(loop_id=loop_id, kind="circle", segments=tuple(segs), points_mm=pts)


def _loop_from_segments(loop_id: str, kind: str, segs: Sequence[GeometryIRSegment]) -> GeometryIRLoop:
    pts = tuple(s.start for s in segs)
    return GeometryIRLoop(loop_id=loop_id, kind=kind, segments=tuple(segs), points_mm=pts)


def _tapered_slot_ends(spec: GenericStatorSpec, slot_pitch_rad: float) -> tuple[float, float, float]:
    """(half angle at the bore, half angle at the yoke face, yoke-face radius) of a tapered slot."""
    r_bore = spec.bore_radius_mm
    if spec.rotor_layout == "inner":
        r_back = spec.outer_radius_mm - spec.yoke_thickness_mm
    else:
        r_back = spec.inner_radius_mm + spec.yoke_thickness_mm
    # The design-file drawing lets a slot take up to 99.8 % of its pitch, at the mouth and at the yoke face.
    limit = 0.499 * slot_pitch_rad
    # 0.5 mm is the narrowest slot body the design-file drawing emits.
    body_width = max(0.5, slot_pitch_rad * r_back - spec.tooth_width_mm)
    return min(limit, 0.5 * spec.slot_opening_mm / r_bore), min(limit, 0.5 * body_width / r_back), r_back


def _winding_by_slot(spec: GenericStatorSpec, pole_count: int) -> dict[int, list[CoilSideAssignment]]:
    """The coil sides of every slot in layer order, from the given table or the built-in generator."""
    q_s = spec.slot_count
    if spec.winding_table is not None:
        winding_entries = spec.winding_table
    else:
        winding_entries = generate_three_phase_winding(
            q_s,
            pole_count,
            layers=spec.layers,
            coil_pitch_slots=spec.coil_pitch_slots,
            turns_per_coil=spec.turns_per_coil,
            parallel_paths=spec.parallel_paths,
            winding_type=spec.winding_type,
        )
    by_slot: dict[int, list[CoilSideAssignment]] = {s: [] for s in range(q_s)}
    for entry in winding_entries:
        if not 0 <= entry.slot_index < q_s:
            raise ValueError(f"Invalid winding slot {entry.slot_index}")
        if (entry.phase not in ("A", "B", "C") or entry.direction not in ("in", "out")
                or entry.turns_per_coil <= 0 or entry.parallel_paths <= 0 or not 0 < entry.turn_fraction <= 1):
            raise ValueError(f"Invalid winding in slot {entry.slot_index}")
        by_slot[entry.slot_index].append(entry)
    for slot, entries in by_slot.items():
        entries.sort(key=lambda e: e.layer)
        if [e.layer for e in entries] != list(range(1, spec.layers + 1)):
            raise ValueError(f"Missing or duplicate winding layer in slot {slot}")
        if not math.isclose(sum(e.turn_fraction for e in entries), 1.0):
            raise ValueError(f"Turn fractions in slot {slot} must sum to one")
    return by_slot


SlotWall = tuple[tuple[float, float], ...]


def tapered_slot_wall(spec: GenericStatorSpec, slot_pitch_rad: float) -> SlotWall:
    """Wall of the design-file slot as (radius, half angle from the slot centre), air gap first.

    Without a shoe the wall is one straight line from the mouth to the yoke face.
    A shoe adds a tip that is ``tooth_shoe_overhang_mm`` wider than the tooth on each
    side, a radial ledge ``tooth_shoe_height_mm`` deep and a step back to the tooth body.

    Any tooth style is one of these walls: a new style adds a function like this one
    and nothing else in the stator needs to know about it.
    """
    mouth_half, back_half, r_back = _tapered_slot_ends(spec, slot_pitch_rad)
    r_bore = spec.bore_radius_mm
    if spec.tooth_shoe_height_mm <= 1.0e-9:
        return ((r_bore, mouth_half), (r_back, back_half))
    inward = 1.0 if r_back > r_bore else -1.0
    r_shoulder = r_bore + inward * spec.tooth_shoe_height_mm
    r_shoulder = min(r_shoulder, r_back - 1.0e-6) if inward > 0 else max(r_shoulder, r_back + 1.0e-6)
    fraction = max(0.0, min(1.0, (r_shoulder - r_bore) / (r_back - r_bore)))
    half_pitch = 0.5 * slot_pitch_rad
    tooth_bore_half = half_pitch - mouth_half
    tooth_shoulder_half = tooth_bore_half + fraction * ((half_pitch - back_half) - tooth_bore_half)
    tip_half = min(tooth_bore_half + spec.tooth_shoe_overhang_mm / r_bore, max(tooth_shoulder_half, half_pitch - 1.0e-9))
    return ((r_bore, half_pitch - tip_half), (r_shoulder, half_pitch - tip_half),
            (r_shoulder, half_pitch - tooth_shoulder_half), (r_back, back_half))


def parallel_tooth_wall(spec: GenericStatorSpec, pitch: float) -> SlotWall:
    """Offset each flank from the adjacent tooth axis by half the tooth width."""
    bore = spec.bore_radius_mm
    _, _, back = _tapered_slot_ends(spec, pitch)
    half = spec.tooth_width_mm / 2
    if not 0 < half < min(bore, back) * math.sin(pitch / 2):
        raise ValueError("Tooth width must be positive and leave room for a slot.")

    def body(r):
        return pitch / 2 - math.asin(half / r)

    overhang = spec.tooth_shoe_overhang_mm
    if spec.tooth_shoe_height_mm <= 0 or overhang <= 0:
        return ((bore, body(bore)), (back, body(back)))
    if spec.tooth_shoe_height_mm >= abs(back - bore):
        raise ValueError("Shoe height must be less than the slot depth.")
    shoulder = bore + math.copysign(spec.tooth_shoe_height_mm, back - bore)
    return ((bore, body(bore) - overhang / bore), (shoulder, body(shoulder) - overhang / shoulder),
            (shoulder, body(shoulder)), (back, body(back)))


def parallel_slot_wall(spec: GenericStatorSpec, pitch: float) -> SlotWall:
    """Both walls are straight, at constant transverse distance from the slot axis."""
    bore = spec.bore_radius_mm
    _, _, back = _tapered_slot_ends(spec, pitch)
    half = (spec.slot_width_mm or 0.0) / 2
    if not 0 < half < min(bore, back) * math.sin(pitch / 2):
        raise ValueError("Slot width must be positive and leave room for a tooth.")
    if spec.tooth_shoe_height_mm <= 0 or spec.tooth_shoe_overhang_mm <= 0:
        return ((bore, math.asin(half / bore)), (back, math.asin(half / back)))
    shoulder = bore + math.copysign(spec.tooth_shoe_height_mm, back - bore)
    tip = math.asin(half / bore) - spec.tooth_shoe_overhang_mm / bore
    if tip <= 0 or spec.tooth_shoe_height_mm >= abs(back - bore):
        raise ValueError("Reduce shoe height or overhang to keep the slot open.")
    return ((bore, tip), (shoulder, math.asin(bore * math.sin(tip) / shoulder)),
            (shoulder, math.asin(half / shoulder)), (back, math.asin(half / back)))


def _u_slot_wall(spec: GenericStatorSpec, pitch: float) -> tuple[SlotWall, tuple[float, float], float]:
    """Parallel sides ending in two tangent quadrants, mirrored about the slot axis."""
    wall = parallel_slot_wall(spec, pitch)
    half = spec.slot_width_mm / 2
    radius = half if spec.slot_bottom_radius_mm is None else spec.slot_bottom_radius_mm
    if not 0 < radius <= half:
        raise ValueError(f"Bottom radius must be positive and at most half the slot width ({half:g} mm).")
    outer = spec.rotor_layout == "outer"
    back = wall[-1][0]
    cy = half - radius
    # Keep the minimum iron thickness even with a flat between the fillets.
    # For an inrunner the farthest point lies on the fillet, not on the flat.
    cx = back + radius if outer else math.sqrt((back - radius)**2 - cy**2)
    x_back = cx - radius if outer else cx + radius
    start = _point(*wall[-2])
    straight = (start.x_mm - cx) if outer else (cx - start.x_mm)
    if straight <= 1e-6:
        raise ValueError("The slot bottom reaches the mouth or shoe. Increase slot depth, reduce shoe height "
                         "or choose a smaller bottom radius.")
    tangent = (math.hypot(cx, half), math.atan2(half, cx))
    bottom = (math.hypot(x_back, cy), math.atan2(cy, x_back))
    return (*wall[:-1], tangent, bottom), (cx, cy), half


def rounded_slot_wall(spec: GenericStatorSpec, pitch: float) -> tuple[SlotWall, tuple[float, float], float]:
    """Fillet the straight body against a transverse back, in slot-local coordinates.

    The back replaces the default yoke arc with an equal-area flat, so the
    slot area converges to the default as the radius tends to zero. A full
    round is where the two reflected fillet centres coincide.
    """
    # Previously saved tapered slots have two independent tooth dimensions
    # and no slot_width_mm. Preserve their geometry exactly.
    if spec.slot_width_mm is not None:
        return _u_slot_wall(spec, pitch)
    wall = tapered_slot_wall(spec, pitch)
    start, end = (_point(r, h) for r, h in wall[-2:])
    sign = -1 if spec.rotor_layout == "outer" else 1
    if sign * (end.x_mm - start.x_mm) <= 1e-6:
        raise ValueError("Round bottom needs more slot depth. Reduce the yoke or shoe height.")
    slope = (end.y_mm - start.y_mm) / (end.x_mm - start.x_mm)
    # Moving the chord by z adds 2*y*z + slope*z². Equate that to
    # the circular segment and use the cancellation-safe quadratic root.
    back, angle = wall[-1]
    segment = back**2 * (angle - math.sin(angle) * math.cos(angle))
    discriminant = end.y_mm**2 + slope * segment
    if discriminant <= 0:
        raise ValueError("Reduce the tooth width to leave room for the slot bottom.")
    x_back = end.x_mm + segment / (end.y_mm + math.sqrt(discriminant))
    norm = math.hypot(1, slope)
    factor = norm + sign * slope
    limit = (start.y_mm + slope * (x_back - start.x_mm)) / factor
    radius = spec.slot_bottom_radius_mm if spec.slot_bottom_radius_mm is not None else limit
    if not 0 < radius <= limit + 1e-9:
        raise ValueError(f"Slot bottom radius must be positive and at most {limit:.6g} mm (full round).")
    radius = min(radius, limit)
    cx, cy = x_back - sign * radius, (limit - radius) * factor
    tx, ty = cx - slope * radius / norm, cy + radius / norm
    available = sign * (x_back - start.x_mm) * norm / factor
    if sign * (tx - start.x_mm) <= 1e-6:
        raise ValueError(f"Slot bottom radius must be below {available:.6g} mm to clear the mouth or shoe.")
    tangent = (math.hypot(tx, ty), math.atan2(ty, tx))
    bottom = (math.hypot(x_back, cy), math.atan2(cy, x_back))
    if (sign < 0 and x_back <= spec.inner_radius_mm) or (
        sign > 0 and math.hypot(cx, cy) + radius >= spec.outer_radius_mm
    ):
        raise ValueError("Increase yoke thickness to keep the round bottom inside the stator.")
    return (*wall[:-1], tangent, bottom), (cx, cy), limit


@dataclass(frozen=True)
class WallVertex:
    """Polar vertex with optional incoming arc centre in the slot's local frame."""
    radius: float
    angle: float
    centre: GeometryIRPoint | None = None

    @property
    def point(self):
        return _point(self.radius, self.angle)


def _wall_edge(a: WallVertex, b: WallVertex, reverse: bool = False):
    start, end = (b.point, a.point) if reverse else (a.point, b.point)
    if b.centre is None:
        return GeometryIRSegment("line", start, end)
    c = b.centre
    radius = math.hypot(start.x_mm-c.x_mm, start.y_mm-c.y_mm)
    if not math.isclose(radius, math.hypot(end.x_mm-c.x_mm, end.y_mm-c.y_mm), abs_tol=1e-9):
        raise ValueError("Wall arc endpoints must be equidistant from the centre.")
    return _arc_between_with_center(start, end, c, radius)


def _wall_loop(loop_id: str, kind: str, left: Sequence[WallVertex], right: Sequence[WallVertex],
               *, flat_back: bool = False) -> GeometryIRLoop:
    """Traverse from the smaller radius, reversing incoming arcs with their edges."""
    outer = left[0].radius > left[-1].radius

    def along(wall, reverse):
        pairs = list(zip(wall, wall[1:]))
        for a, b in reversed(pairs) if reverse else pairs:
            yield _wall_edge(a, b, reverse)

    first, last = (-1, 0) if outer else (0, -1)
    def across(a, b, index):
        if flat_back and index == -1:
            return GeometryIRSegment("line", a[index].point, b[index].point)
        return _seg_arc_origin(a[index].point, b[index].point, a[index].radius)

    edges = [
        across(left, right, first),
        *along(right, outer),
        across(right, left, last),
        *along(left, not outer),
    ]
    return _loop_from_segments(loop_id, kind, [
        e for e in edges if math.hypot(e.start.x_mm-e.end.x_mm, e.start.y_mm-e.end.y_mm) > 1e-9
    ])


def _build_wall_stator_regions(spec: GenericStatorSpec, wall: SlotWall, *, pole_count: int,
                               arc_centres: dict[int, tuple[float, float]] | None = None,
                               ) -> tuple[list[GeometryIRRegion], list[float]]:
    """Stator from one slot wall: coil sides fill the slot from the air gap to the yoke face."""
    q_s = spec.slot_count
    slot_pitch = _TWO_PI / q_s
    is_outer = spec.rotor_layout == "outer"
    r_bore, r_back = wall[0][0], wall[-1][0]
    r_ext = spec.inner_radius_mm if is_outer else spec.outer_radius_mm
    depth = spec.outer_radius_mm - spec.inner_radius_mm - spec.yoke_thickness_mm
    # Half a millimetre is the shallowest slot the design-file validation accepts (for an outer rotor).
    if depth < 0.5 - 1.0e-9 or abs(r_ext - r_back) <= 0.0:
        raise ValueError("Insufficient slot depth or yoke thickness")
    rounded = spec.slot_shape == "rounded_slot"
    if any(not 1.0e-4 < half < 0.5 * slot_pitch for _r, half in (wall[:-1] if rounded else wall)):
        raise ValueError("Infeasible stator slot geometry")
    by_slot = _winding_by_slot(spec, pole_count)
    side_by_side = spec.layers == 2 and spec.layer_split_mode == "side_by_side"
    if spec.layers > 2 or (spec.layers == 2 and not side_by_side and spec.layer_split_mode != "radial"):
        raise ValueError("This slot supports one layer or two layers split radially or side by side")

    arcs = arc_centres or {}
    if any(i <= 0 or i >= len(wall) for i in arcs):
        raise ValueError("Each wall arc needs the index of its ending vertex.")
    walls = [WallVertex(r, h, GeometryIRPoint(*arcs[i]) if i in arcs else None)
             for i, (r, h) in enumerate(wall)]

    def sides_of(centre: float, points: Sequence[WallVertex]):
        def side(sign):
            return [WallVertex(v.radius, centre + sign*v.angle,
                               _local_to_global_pt(v.centre.x_mm, sign*v.centre.y_mm, centre) if v.centre else None)
                    for v in points]
        return side(-1), side(1)

    split_index = None
    if spec.layers == 2 and not side_by_side:
        def area(points):
            return _loop_area_mm2(_wall_loop("probe", "slot_winding", *sides_of(0.0, points),
                                             flat_back=rounded and points[-1] is walls[-1]))

        target = 0.5 * area(walls)
        # Preserve the historical straight-body calculation exactly. An arc
        # can sit beyond the split or itself be cut by the equal-area radius.
        split_index = len(walls) - 1
        piecewise = bool(arcs) or spec.slot_shape in ("parallel_slot", "constant_width_tooth")
        if piecewise:
            split_index = next(i for i in range(1, len(walls)) if area(walls[:i+1]) >= target)
        start, end = walls[split_index-1:split_index+1]

        def wall_at(t: float) -> WallVertex:
            if end.centre:
                arc = _wall_edge(start, end)
                c = end.centre
                x, y = _rot_xy(arc.start.x_mm-c.x_mm, arc.start.y_mm-c.y_mm, t*math.radians(arc.sweep_deg))
                x, y = x+c.x_mm, y+c.y_mm
                return WallVertex(math.hypot(x, y), math.atan2(y, x), c)
            radius = start.radius + t * (end.radius - start.radius)
            angle = _wall_angle_at_radius(start.radius, start.angle, end.radius, end.angle, radius)
            return WallVertex(radius, abs(angle))

        def bore_side_area(t: float) -> float:
            return area([*walls[:split_index], wall_at(t)])

        low = 1.0e-3 if len(wall) > 2 and not piecewise else 0.0
        t_split = _equal_area_radius(bore_side_area, low, 1.0-low, target)
        walls.insert(split_index, wall_at(t_split))

    steel = SteelMaterialSpec(material_id=spec.steel_material_id, role="stator", bh_curve_sha256=spec.steel_bh_sha256)
    regions: list[GeometryIRRegion] = []
    bore_angles: list[float] = []
    back_angles: list[float] = []

    def coil_side(slot: int, side: CoilSideAssignment, loop: GeometryIRLoop, layered: bool) -> GeometryIRRegion:
        area = _loop_area_mm2(loop)
        suffix = f"_layer{side.layer}" if layered else ""
        return GeometryIRRegion(
            region_id=f"slot_winding_{slot}{suffix}",
            kind="SlotWinding",
            material_key="copper",
            motion_group="stationary",
            loops=(loop,),
            area_mm2=area,
            source_group=f"winding:{side.phase}:{side.direction}:slot{slot}" + (f":layer{side.layer}" if layered else ""),
            medium="winding",
            winding_spec=WindingRegionSpec(
                slot_index=slot, layer=side.layer, phase=side.phase, direction=side.direction,
                turn_fraction=side.turn_fraction, turns_per_coil=side.turns_per_coil,
                parallel_paths=side.parallel_paths, area_mm2=area,
            ),
        )

    for s in range(q_s):
        centre = s * slot_pitch
        left, right = sides_of(centre, walls)
        bore_angles.extend((left[0].angle, right[0].angle))
        back_angles.extend((left[-1].angle, right[-1].angle))
        sides = by_slot[s]
        if side_by_side:
            bore_angles.append(centre)
            back_angles.append(centre)
            middle = [WallVertex(r_bore, centre), WallVertex(walls[-1].point.x_mm if rounded else r_back, centre)]
            regions.append(coil_side(s, sides[0], _wall_loop(f"slot_{s}_layer_{sides[0].layer}", "slot_winding",
                                                             left, middle, flat_back=rounded), True))
            regions.append(coil_side(s, sides[1], _wall_loop(f"slot_{s}_layer_{sides[1].layer}", "slot_winding",
                                                             middle, right, flat_back=rounded), True))
        elif split_index is not None:
            regions.append(coil_side(s, sides[0], _wall_loop(f"slot_{s}_layer_{sides[0].layer}", "slot_winding",
                                                             left[:split_index + 1], right[:split_index + 1]), True))
            regions.append(coil_side(s, sides[1], _wall_loop(f"slot_{s}_layer_{sides[1].layer}", "slot_winding",
                                                             left[split_index:], right[split_index:], flat_back=rounded), True))
        else:
            regions.append(coil_side(s, sides[0], _wall_loop(f"slot_{s}_layer_{sides[0].layer}", "slot_winding",
                                                             left, right, flat_back=rounded), False))

    # At a fillet the tooth ends at the tangent. The yoke shares the rest
    # of the slot boundary, including any winding division through the arc.
    heel = next(i for i, v in enumerate(walls) if v.centre) - 1 if rounded else len(walls) - 1
    face_edges = []
    for s in range(q_s):
        # Tooth s sits between slot s and slot s + 1 and reuses their wall points.
        _left, own_right = sides_of(s * slot_pitch, walls)
        next_left, _right = sides_of((s + 1) * slot_pitch, walls)
        loop = _wall_loop(f"stator_tooth_{s}_outer", "stator_tooth", own_right[:heel+1], next_left[:heel+1])
        if rounded:
            for a, b in zip(_left[heel:], _left[heel+1:]):
                face_edges.append(_wall_edge(a, b))
            if walls[-1].angle > 1e-10:
                bridge = [_left[-1].point, own_right[-1].point]
                if side_by_side:
                    bridge.insert(1, _point(walls[-1].point.x_mm, s * slot_pitch))
                face_edges.extend(GeometryIRSegment("line", a, b) for a, b in zip(bridge, bridge[1:]))
            for i in range(len(walls) - 1, heel, -1):
                face_edges.append(_wall_edge(own_right[i-1], own_right[i], True))
            face_edges.append(_seg_arc_origin(own_right[heel].point, next_left[heel].point, walls[heel].radius))
        regions.append(GeometryIRRegion(
            region_id=f"stator_tooth_{s}", kind="StatorTooth", material_key=f"steel:{spec.steel_material_id}",
            motion_group="stationary", loops=(loop,), area_mm2=_loop_area_mm2(loop), medium="steel", steel_spec=steel,
        ))

    if rounded:
        face_loop = _loop_from_segments("stator_yoke_face", "stator_yoke", face_edges)
        yoke_area = abs(math.pi * r_ext**2 - _loop_area_mm2(face_loop))
    else:
        face_loop = _circle_loop_at_angles("stator_yoke_face", r_back, back_angles)
        yoke_area = math.pi * abs(r_ext**2 - r_back**2)
    # An outer rotor's hub bore is a field boundary, as in the production geometry.
    ext_loop = _circle_loop("stator_yoke_ext", r_ext, OUTER_ROTOR_DIRICHLET_TAG if is_outer else None)
    regions.append(GeometryIRRegion(
        region_id="stator_yoke", kind="StatorYoke", material_key=f"steel:{spec.steel_material_id}",
        motion_group="stationary", loops=(face_loop, ext_loop) if is_outer else (ext_loop, face_loop),
        area_mm2=yoke_area, medium="steel", steel_spec=steel,
    ))
    return regions, bore_angles


# Builder slot names as main drew them before v0.6.0. Stored specs use these
# names, so each must keep drawing exactly this stator: a stored spec has to
# reproduce its design. Product slot shapes use their own names below.
LEGACY_SLOT_SHAPES = ("parallel_tooth", "trapezoidal", "open_rectangular", "round_bottom")

# Version of each builder drawing. Bump an entry when that name draws a different
# outline for the same spec, so labels drawn before and after never share a version.
# tests/fixtures/geometry_reference.json pins each version's outlines.
DRAWING_VERSIONS = {
    "slot:parallel_tooth": "1",
    "slot:trapezoidal": "1",
    "slot:open_rectangular": "1",
    "slot:round_bottom": "1",
    # 2: a slot may take up to 99.8 % of its pitch, as in the design-file drawing (1 capped it at 96 %).
    "slot:tapered": "2",
    "slot:constant_width_tooth": "1",
    "slot:parallel_slot": "1",
    "slot:rounded_slot": "1",
}


def _slot_half_angle_at_radius(
    spec: GenericStatorSpec,
    r_mm: float,
    slot_pitch_rad: float,
) -> float:
    """Half angular width of the slot opening/body at radius ``r_mm``."""
    if spec.slot_shape == "trapezoidal":
        # Tooth has constant angular width determined by tooth_width_mm at bore_radius_mm
        tooth_half_ang = math.asin(min(0.95, 0.5 * spec.tooth_width_mm / max(1.0e-6, spec.bore_radius_mm)))
        slot_half = 0.5 * slot_pitch_rad - tooth_half_ang
    elif spec.slot_shape == "open_rectangular":
        # Slot has constant physical width = (pitch_arc_at_bore - tooth_width_mm)
        slot_w = max(0.5, slot_pitch_rad * spec.bore_radius_mm - spec.tooth_width_mm)
        slot_half = math.asin(min(0.95, 0.5 * slot_w / max(1.0e-6, r_mm)))
    else:
        # parallel_tooth & round_bottom: tooth has constant physical width tooth_width_mm
        tooth_half_ang = math.asin(min(0.95, 0.5 * spec.tooth_width_mm / max(1.0e-6, r_mm)))
        slot_half = 0.5 * slot_pitch_rad - tooth_half_ang
    if slot_half <= 1.0e-4 or slot_half >= 0.49 * slot_pitch_rad:
        raise ValueError(
            f"Infeasible stator slot geometry at r={r_mm:.3f} mm: slot_half_rad={slot_half:.5f}, "
            f"slot_pitch_rad={slot_pitch_rad:.5f}"
        )
    return slot_half


def _build_legacy_stator_regions(
    spec: GenericStatorSpec,
    *,
    pole_count: int,
) -> tuple[list[GeometryIRRegion], list[float]]:
    """Build watertight stator iron, winding, and slot-opening air regions.

    Returns ``(regions, bore_boundary_angles_rad)`` where ``bore_boundary_angles_rad``
    lists every vertex angle on the stator bore circle so the sliding ``Airgap`` loop
    can share exact vertices with every tooth tip and slot opening, so that the mesh conforms.
    """
    is_outer = spec.rotor_layout == "outer"
    q_s = spec.slot_count
    if q_s < 3 or spec.layers < 1 or spec.stack_length_mm <= 0:
        raise ValueError("A stator requires at least three slots, a winding layer and positive stack length")
    if spec.rotor_layout not in ("inner", "outer"):
        raise ValueError("Unsupported rotor layout")
    if spec.slot_shape not in ("parallel_tooth", "open_rectangular", "trapezoidal", "round_bottom"):
        raise ValueError("Unsupported slot shape")
    if spec.layer_split_mode != "radial" and not (spec.layers == 2 and spec.layer_split_mode == "side_by_side"):
        raise ValueError("Side-by-side splitting requires exactly two layers")
    slot_pitch = _TWO_PI / q_s

    if spec.outer_radius_mm <= spec.inner_radius_mm + spec.yoke_thickness_mm + 0.5:
        raise ValueError("Stator radial thickness must exceed yoke_thickness_mm + 0.5 mm")

    if not is_outer:
        r_bore = spec.inner_radius_mm
        r_yoke_face = spec.outer_radius_mm - spec.yoke_thickness_mm
        r_yoke_ext = spec.outer_radius_mm
        sgn = +1.0  # radially outward from bore into slot
    else:
        r_bore = spec.outer_radius_mm
        r_yoke_face = spec.inner_radius_mm + spec.yoke_thickness_mm
        r_yoke_ext = spec.inner_radius_mm
        sgn = -1.0  # radially inward from bore into slot

    slot_depth = abs(r_yoke_face - r_bore)
    if slot_depth <= 1.0:
        raise ValueError(f"Insufficient slot depth ({slot_depth:.3f} mm)")

    has_shoe = spec.slot_shape != "open_rectangular" and spec.tooth_shoe_height_mm > 1.0e-4
    shoe_h = spec.tooth_shoe_height_mm if has_shoe else 0.0
    if has_shoe and shoe_h >= 0.4 * slot_depth:
        raise ValueError(f"tooth_shoe_height_mm ({shoe_h}) too large for slot depth ({slot_depth:.2f})")

    r_shoe_face = r_bore + sgn * shoe_h
    taper_h = min(0.5 * shoe_h, 0.12 * slot_depth) if has_shoe else 0.0
    r_wind_start = r_shoe_face + sgn * taper_h
    r_wind_end = r_yoke_face

    # Winding table
    if spec.winding_table is not None:
        winding_entries = spec.winding_table
    else:
        winding_entries = generate_three_phase_winding(
            q_s,
            pole_count,
            layers=spec.layers,
            coil_pitch_slots=spec.coil_pitch_slots,
            turns_per_coil=spec.turns_per_coil,
            parallel_paths=spec.parallel_paths,
            winding_type=spec.winding_type,
        )
    by_slot: dict[int, list[CoilSideAssignment]] = {s: [] for s in range(q_s)}
    for entry in winding_entries:
        if not 0 <= entry.slot_index < q_s:
            raise ValueError(f"Invalid winding slot {entry.slot_index}")
        if (entry.phase not in ("A", "B", "C") or entry.direction not in ("in", "out")
                or entry.turns_per_coil <= 0 or entry.parallel_paths <= 0 or not 0 < entry.turn_fraction <= 1):
            raise ValueError(f"Invalid winding in slot {entry.slot_index}")
        by_slot[entry.slot_index].append(entry)
    for slot, entries in by_slot.items():
        entries.sort(key=lambda e: e.layer)
        if [e.layer for e in entries] != list(range(1, spec.layers + 1)):
            raise ValueError(f"Missing or duplicate winding layer in slot {slot}")
        if not math.isclose(sum(e.turn_fraction for e in entries), 1.0):
            raise ValueError(f"Turn fractions in slot {slot} must sum to one")

    steel_spec_tooth = SteelMaterialSpec(
        material_id=spec.steel_material_id,
        role="stator",
        bh_curve_sha256=spec.steel_bh_sha256,
    )
    steel_spec_yoke = SteelMaterialSpec(
        material_id=spec.steel_material_id,
        role="stator",
        bh_curve_sha256=spec.steel_bh_sha256,
    )

    regions: list[GeometryIRRegion] = []
    bore_angles: list[float] = []
    yoke_face_angles: list[float] = []

    # Per-slot profile breakpoints along left (-) and right (+) slot walls
    # For each slot s:
    #   bore_pts[s] = (p_bore_neg, p_bore_pos) on r_bore
    #   shoe_pts[s] = (p_shoe_neg, p_shoe_pos) on r_shoe_face (if has_shoe)
    #   layer_r_edges = [r_wind_start, ..., r_wind_end] (or rounded bottom cap)
    #   wall_pts[s][k] = (p_neg, p_pos) at layer_r_edges[k]
    n_radial_layers = 1 if (spec.layers == 2 and spec.layer_split_mode == "side_by_side") else max(1, spec.layers)
    use_round_bottom = spec.slot_shape == "round_bottom"

    # Compute radial layer edges
    if use_round_bottom:
        # Reserve space at the slot back for the rounded bottom cap
        half_back = _slot_half_angle_at_radius(spec, r_yoke_face, slot_pitch)
        max_cap_r = abs(r_yoke_face * math.sin(half_back)) * 0.92
        cap_r = min(max_cap_r, 0.35 * abs(r_wind_end - r_wind_start))
        if spec.slot_bottom_radius_mm is not None:
            cap_r = min(max_cap_r, max(0.3, float(spec.slot_bottom_radius_mm)))
        r_cap_join = r_yoke_face - sgn * cap_r
        r_layer_edges = [
            r_wind_start + (r_cap_join - r_wind_start) * (k / n_radial_layers)
            for k in range(n_radial_layers + 1)
        ]
    else:
        cap_r = 0.0
        r_cap_join = r_wind_end
        r_layer_edges = [
            r_wind_start + (r_wind_end - r_wind_start) * (k / n_radial_layers)
            for k in range(n_radial_layers + 1)
        ]

    # Store per-slot wall vertices so adjacent teeth match vertices 1-to-1
    slot_bore_ang: list[tuple[float, float]] = []
    slot_shoe_pts: list[tuple[GeometryIRPoint, GeometryIRPoint]] = []
    slot_wall_pts: list[list[tuple[GeometryIRPoint, GeometryIRPoint]]] = []
    slot_bottom_pts: list[tuple[GeometryIRPoint, GeometryIRPoint, GeometryIRPoint]] = []  # (neg, mid, pos) for round_bottom

    if has_shoe:
        open_half_ang = math.asin(min(0.95, 0.5 * spec.slot_opening_mm / max(1.0e-6, r_bore)))
    else:
        open_half_ang = _slot_half_angle_at_radius(spec, r_bore, slot_pitch)
    body_start_half = _slot_half_angle_at_radius(spec, r_wind_start, slot_pitch)
    if has_shoe and open_half_ang >= body_start_half:
        open_half_ang = 0.85 * body_start_half

    for s in range(q_s):
        th_c = s * slot_pitch
        a_b_neg = th_c - open_half_ang
        a_b_pos = th_c + open_half_ang
        slot_bore_ang.append((a_b_neg, a_b_pos))
        bore_angles.extend((a_b_neg, a_b_pos))

        if has_shoe:
            p_sh_neg = _point(r_shoe_face, a_b_neg)
            p_sh_pos = _point(r_shoe_face, a_b_pos)
            slot_shoe_pts.append((p_sh_neg, p_sh_pos))
        else:
            slot_shoe_pts.append((_point(r_bore, a_b_neg), _point(r_bore, a_b_pos)))

        w_list: list[tuple[GeometryIRPoint, GeometryIRPoint]] = []
        for r_edge in r_layer_edges:
            ha = _slot_half_angle_at_radius(spec, r_edge, slot_pitch)
            w_list.append((_point(r_edge, th_c - ha), _point(r_edge, th_c + ha)))
        slot_wall_pts.append(w_list)

        if use_round_bottom:
            # Smooth 2-segment circular arc bottom tangent to r_yoke_face at th_c
            p_j_neg, p_j_pos = w_list[-1]
            # Midpoint on r_yoke_face along slot centerline
            p_mid = _point(r_yoke_face, th_c)
            slot_bottom_pts.append((p_j_neg, p_mid, p_j_pos))
            yoke_face_angles.append(th_c)
        else:
            ha_back = _slot_half_angle_at_radius(spec, r_yoke_face, slot_pitch)
            yoke_face_angles.extend((th_c - ha_back, th_c + ha_back))

    # Build SlotOpeningAir and SlotWinding regions for each slot
    for s in range(q_s):
        th_c = s * slot_pitch
        a_b_neg, a_b_pos = slot_bore_ang[s]
        p_b_neg = _point(r_bore, a_b_neg)
        p_b_pos = _point(r_bore, a_b_pos)
        p_sh_neg, p_sh_pos = slot_shoe_pts[s]
        w_list = slot_wall_pts[s]

        # 1) Slot-opening air (when shoes or taper separate bore from winding)
        if has_shoe:
            p_w0_neg, p_w0_pos = w_list[0]
            # CCW loop: bore_neg -> bore_pos (arc) -> sh_pos -> w0_pos -> w0_neg (arc) -> sh_neg -> bore_neg
            # (or reversed for outer-rotor so area is always positive)
            if not is_outer:
                open_segs = [
                    _seg_arc_origin(p_b_neg, p_b_pos, r_bore),
                    GeometryIRSegment("line", p_b_pos, p_sh_pos),
                    GeometryIRSegment("line", p_sh_pos, p_w0_pos),
                    _seg_arc_origin(p_w0_pos, p_w0_neg, r_wind_start),
                    GeometryIRSegment("line", p_w0_neg, p_sh_neg),
                    GeometryIRSegment("line", p_sh_neg, p_b_neg),
                ]
            else:
                open_segs = [
                    _seg_arc_origin(p_b_pos, p_b_neg, r_bore),
                    GeometryIRSegment("line", p_b_neg, p_sh_neg),
                    GeometryIRSegment("line", p_sh_neg, p_w0_neg),
                    _seg_arc_origin(p_w0_neg, p_w0_pos, r_wind_start),
                    GeometryIRSegment("line", p_w0_pos, p_sh_pos),
                    GeometryIRSegment("line", p_sh_pos, p_b_pos),
                ]
            open_loop = _loop_from_segments(f"slot_opening_{s}_outer", "slot_opening", open_segs)
            regions.append(
                GeometryIRRegion(
                    region_id=f"slot_opening_air_{s}",
                    kind="Airgap",
                    material_key="air",
                    motion_group="stationary",
                    loops=(open_loop,),
                    area_mm2=_loop_area_mm2(open_loop),
                    medium="air",
                    air_role="slot_opening",
                )
            )

        # 2) SlotWinding regions
        sides = by_slot[s]
        if spec.layers == 2 and spec.layer_split_mode == "side_by_side":
            # Split slot along centerline th_c into neg half (layer 1) and pos half (layer 2)
            p_w0_neg, p_w0_pos = w_list[0]
            p_w1_neg, p_w1_pos = w_list[-1]
            p_c0 = _point(r_layer_edges[0], th_c)
            p_c1 = _point(r_yoke_face if use_round_bottom else r_layer_edges[-1], th_c)

            for side_idx, is_pos_half in enumerate((False, True)):
                side = sides[side_idx]
                if not is_pos_half:
                    p_a0, p_b0 = p_w0_neg, p_c0
                    p_a1, p_b1 = p_w1_neg, p_c1
                else:
                    p_a0, p_b0 = p_c0, p_w0_pos
                    p_a1, p_b1 = p_c1, p_w1_pos
                if not is_outer:
                    back_seg = (
                        GeometryIRSegment("line", p_b1, p_a1)
                        if use_round_bottom
                        else _seg_arc_origin(p_b1, p_a1, r_layer_edges[-1])
                    )
                    segs = [
                        _seg_arc_origin(p_a0, p_b0, r_layer_edges[0]),
                        GeometryIRSegment("line", p_b0, p_b1),
                        back_seg,
                        GeometryIRSegment("line", p_a1, p_a0),
                    ]
                else:
                    back_seg = (
                        GeometryIRSegment("line", p_a1, p_b1)
                        if use_round_bottom
                        else _seg_arc_origin(p_a1, p_b1, r_layer_edges[-1])
                    )
                    segs = [
                        _seg_arc_origin(p_b0, p_a0, r_layer_edges[0]),
                        GeometryIRSegment("line", p_a0, p_a1),
                        back_seg,
                        GeometryIRSegment("line", p_b1, p_b0),
                    ]
                lp = _loop_from_segments(f"slot_{s}_layer_{side.layer}", "slot_winding", segs)
                area = _loop_area_mm2(lp)
                w_spec = WindingRegionSpec(
                    slot_index=s,
                    layer=side.layer,
                    phase=side.phase,
                    direction=side.direction,
                    turn_fraction=side.turn_fraction,
                    turns_per_coil=side.turns_per_coil,
                    parallel_paths=side.parallel_paths,
                    area_mm2=area,
                )
                regions.append(
                    GeometryIRRegion(
                        region_id=f"slot_winding_{s}_layer{side.layer}",
                        kind="SlotWinding",
                        material_key="copper",
                        motion_group="stationary",
                        loops=(lp,),
                        area_mm2=area,
                        source_group=f"winding:{side.phase}:{side.direction}:slot{s}:layer{side.layer}",
                        medium="winding",
                        winding_spec=w_spec,
                    )
                )
        else:
            for k in range(n_radial_layers):
                side = sides[k]
                p_in_neg, p_in_pos = w_list[k]
                p_out_neg, p_out_pos = w_list[k + 1]
                r_in_k = r_layer_edges[k]
                r_out_k = r_layer_edges[k + 1]
                is_last = k == n_radial_layers - 1

                if is_last and use_round_bottom:
                    _, p_mid, _ = slot_bottom_pts[s]
                    # Build exact circular arc bottom through (p_out_neg, p_mid, p_out_pos)
                    cx_c, cy_c, r_arc_c = _circumcircle_3pts(
                        (p_out_neg.x_mm, p_out_neg.y_mm),
                        (p_mid.x_mm, p_mid.y_mm),
                        (p_out_pos.x_mm, p_out_pos.y_mm),
                    )
                    ctr = GeometryIRPoint(cx_c, cy_c)
                    if not is_outer:
                        segs = [
                            _seg_arc_origin(p_in_neg, p_in_pos, r_in_k),
                            GeometryIRSegment("line", p_in_pos, p_out_pos),
                            _arc_between_with_center(p_out_pos, p_mid, ctr, r_arc_c),
                            _arc_between_with_center(p_mid, p_out_neg, ctr, r_arc_c),
                            GeometryIRSegment("line", p_out_neg, p_in_neg),
                        ]
                    else:
                        segs = [
                            _seg_arc_origin(p_in_pos, p_in_neg, r_in_k),
                            GeometryIRSegment("line", p_in_neg, p_out_neg),
                            _arc_between_with_center(p_out_neg, p_mid, ctr, r_arc_c),
                            _arc_between_with_center(p_mid, p_out_pos, ctr, r_arc_c),
                            GeometryIRSegment("line", p_out_pos, p_in_pos),
                        ]
                else:
                    if not is_outer:
                        segs = [
                            _seg_arc_origin(p_in_neg, p_in_pos, r_in_k),
                            GeometryIRSegment("line", p_in_pos, p_out_pos),
                            _seg_arc_origin(p_out_pos, p_out_neg, r_out_k),
                            GeometryIRSegment("line", p_out_neg, p_in_neg),
                        ]
                    else:
                        segs = [
                            _seg_arc_origin(p_in_pos, p_in_neg, r_in_k),
                            GeometryIRSegment("line", p_in_neg, p_out_neg),
                            _seg_arc_origin(p_out_neg, p_out_pos, r_out_k),
                            GeometryIRSegment("line", p_out_pos, p_in_pos),
                        ]

                lp = _loop_from_segments(f"slot_{s}_layer_{side.layer}", "slot_winding", segs)
                area = _loop_area_mm2(lp)
                w_spec = WindingRegionSpec(
                    slot_index=s,
                    layer=side.layer,
                    phase=side.phase,
                    direction=side.direction,
                    turn_fraction=side.turn_fraction,
                    turns_per_coil=side.turns_per_coil,
                    parallel_paths=side.parallel_paths,
                    area_mm2=area,
                )
                reg_id = f"slot_winding_{s}" if n_radial_layers == 1 else f"slot_winding_{s}_layer{side.layer}"
                src_grp = (
                    f"winding:{side.phase}:{side.direction}:slot{s}"
                    if n_radial_layers == 1
                    else f"winding:{side.phase}:{side.direction}:slot{s}:layer{side.layer}"
                )
                regions.append(
                    GeometryIRRegion(
                        region_id=reg_id,
                        kind="SlotWinding",
                        material_key="copper",
                        motion_group="stationary",
                        loops=(lp,),
                        area_mm2=area,
                        source_group=src_grp,
                        medium="winding",
                        winding_spec=w_spec,
                    )
                )

    # 3) Build StatorTooth_s (between slot s positive side and slot (s+1)%Q negative side)
    for s in range(q_s):
        s_next = (s + 1) % q_s
        p_b_left = _point(r_bore, slot_bore_ang[s][1])
        p_b_right = _point(r_bore, slot_bore_ang[s_next][0])

        # Build chain along left side (slot s positive wall, from bore to yoke_face)
        left_chain_segs: list[GeometryIRSegment] = []
        if has_shoe:
            left_chain_segs.append(GeometryIRSegment("line", p_b_left, slot_shoe_pts[s][1]))
            left_chain_segs.append(GeometryIRSegment("line", slot_shoe_pts[s][1], slot_wall_pts[s][0][1]))
        for k in range(n_radial_layers):
            left_chain_segs.append(GeometryIRSegment("line", slot_wall_pts[s][k][1], slot_wall_pts[s][k + 1][1]))
        if use_round_bottom:
            p_jn, p_mid, p_jp = slot_bottom_pts[s]
            cx_c, cy_c, r_arc_c = _circumcircle_3pts(
                (p_jn.x_mm, p_jn.y_mm), (p_mid.x_mm, p_mid.y_mm), (p_jp.x_mm, p_jp.y_mm)
            )
            left_chain_segs.append(_arc_between_with_center(p_jp, p_mid, GeometryIRPoint(cx_c, cy_c), r_arc_c))
            p_y_left = p_mid
        else:
            p_y_left = slot_wall_pts[s][-1][1]

        # Build chain along right side (slot s_next negative wall, from yoke_face back to bore)
        right_chain_segs: list[GeometryIRSegment] = []
        if use_round_bottom:
            p_jn2, p_mid2, p_jp2 = slot_bottom_pts[s_next]
            cx2, cy2, r_arc2 = _circumcircle_3pts(
                (p_jn2.x_mm, p_jn2.y_mm), (p_mid2.x_mm, p_mid2.y_mm), (p_jp2.x_mm, p_jp2.y_mm)
            )
            right_chain_segs.append(_arc_between_with_center(p_mid2, p_jn2, GeometryIRPoint(cx2, cy2), r_arc2))
            p_y_right = p_mid2
        else:
            p_y_right = slot_wall_pts[s_next][-1][0]
        for k in range(n_radial_layers - 1, -1, -1):
            right_chain_segs.append(
                GeometryIRSegment("line", slot_wall_pts[s_next][k + 1][0], slot_wall_pts[s_next][k][0])
            )
        if has_shoe:
            right_chain_segs.append(GeometryIRSegment("line", slot_wall_pts[s_next][0][0], slot_shoe_pts[s_next][0]))
            right_chain_segs.append(GeometryIRSegment("line", slot_shoe_pts[s_next][0], p_b_right))

        # Assemble closed loop: bore_left -> bore_right -> (reverse right_chain) -> yoke_right -> yoke_left -> (reverse left_chain)
        # Simpler: follow CCW:
        #   inner-rotor: p_b_left -> p_b_right (arc) -> up right_chain_reversed -> p_y_right -> p_y_left (arc) -> down left_chain_reversed
        def _rev_seg(seg: GeometryIRSegment) -> GeometryIRSegment:
            if seg.kind == "arc":
                return GeometryIRSegment(
                    kind="arc",
                    start=seg.end,
                    end=seg.start,
                    center=seg.center,
                    radius_mm=seg.radius_mm,
                    sweep_deg=-float(seg.sweep_deg) if seg.sweep_deg is not None else None,
                )
            return GeometryIRSegment("line", seg.end, seg.start)

        if not is_outer:
            tooth_segs = (
                [_seg_arc_origin(p_b_left, p_b_right, r_bore)]
                + [_rev_seg(sg) for sg in reversed(right_chain_segs)]
                + [_seg_arc_origin(p_y_right, p_y_left, r_yoke_face)]
                + [_rev_seg(sg) for sg in reversed(left_chain_segs)]
            )
        else:
            tooth_segs = (
                [_seg_arc_origin(p_b_right, p_b_left, r_bore)]
                + left_chain_segs
                + [_seg_arc_origin(p_y_left, p_y_right, r_yoke_face)]
                + right_chain_segs
            )
        t_loop = _loop_from_segments(f"stator_tooth_{s}_outer", "stator_tooth", tooth_segs)
        regions.append(
            GeometryIRRegion(
                region_id=f"stator_tooth_{s}",
                kind="StatorTooth",
                material_key=f"steel:{spec.steel_material_id}",
                motion_group="stationary",
                loops=(t_loop,),
                area_mm2=_loop_area_mm2(t_loop),
                medium="steel",
                steel_spec=steel_spec_tooth,
            )
        )

    # 4) StatorYoke annulus sharing exact vertices on r_yoke_face
    yoke_face_loop = _circle_loop_at_angles("stator_yoke_face", r_yoke_face, yoke_face_angles)
    # An outer rotor's hub bore is a field boundary, as in the production geometry.
    yoke_ext_loop = _circle_loop("stator_yoke_ext", r_yoke_ext, OUTER_ROTOR_DIRICHLET_TAG if is_outer else None)
    if not is_outer:
        yoke_loops = (yoke_ext_loop, yoke_face_loop)
        yoke_area = math.pi * (r_yoke_ext**2 - r_yoke_face**2)
    else:
        yoke_loops = (yoke_face_loop, yoke_ext_loop)
        yoke_area = math.pi * (r_yoke_face**2 - r_yoke_ext**2)
    regions.append(
        GeometryIRRegion(
            region_id="stator_yoke",
            kind="StatorYoke",
            material_key=f"steel:{spec.steel_material_id}",
            motion_group="stationary",
            loops=yoke_loops,
            area_mm2=yoke_area,
            medium="steel",
            steel_spec=steel_spec_yoke,
        )
    )

    return regions, bore_angles


def _circumcircle_3pts(
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
) -> tuple[float, float, float]:
    """Return ``(cx, cy, radius)`` of the circle passing through 3 non-collinear 2D points."""
    x1, y1 = p1
    x2, y2 = p2
    x3, y3 = p3
    d = 2.0 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1.0e-12:
        raise ValueError("Round-bottom slot points are collinear")
    s1 = x1 * x1 + y1 * y1
    s2 = x2 * x2 + y2 * y2
    s3 = x3 * x3 + y3 * y3
    cx = (s1 * (y2 - y3) + s2 * (y3 - y1) + s3 * (y1 - y2)) / d
    cy = (s1 * (x3 - x2) + s2 * (x1 - x3) + s3 * (x2 - x1)) / d
    r = math.hypot(x1 - cx, y1 - cy)
    return (cx, cy, r)


def build_generic_stator_regions(
    spec: GenericStatorSpec,
    *,
    pole_count: int,
) -> tuple[list[GeometryIRRegion], list[float]]:
    """Build watertight stator iron, winding, and slot-opening air regions.

    Returns ``(regions, bore_boundary_angles_rad)`` where ``bore_boundary_angles_rad``
    lists every vertex angle on the stator bore circle so the sliding ``Airgap`` loop
    can share exact vertices with every tooth tip and slot opening, so that the mesh conforms.
    """
    q_s = spec.slot_count
    if q_s < 3 or spec.layers < 1 or spec.stack_length_mm <= 0:
        raise ValueError("A stator requires at least three slots, a winding layer and positive stack length")
    if spec.rotor_layout not in ("inner", "outer"):
        raise ValueError("Unsupported rotor layout")
    if spec.layer_split_mode != "radial" and not (spec.layers == 2 and spec.layer_split_mode == "side_by_side"):
        raise ValueError("Side-by-side splitting requires exactly two layers")
    if spec.slot_shape == "constant_width_tooth":
        return _build_wall_stator_regions(spec, parallel_tooth_wall(spec, _TWO_PI / q_s), pole_count=pole_count)
    if spec.slot_shape == "parallel_slot":
        return _build_wall_stator_regions(spec, parallel_slot_wall(spec, _TWO_PI / q_s), pole_count=pole_count)
    if spec.slot_shape == "rounded_slot":
        wall, centre, _ = rounded_slot_wall(spec, _TWO_PI / q_s)
        return _build_wall_stator_regions(spec, wall, pole_count=pole_count, arc_centres={len(wall)-1: centre})
    if spec.slot_shape == "tapered":
        return _build_wall_stator_regions(spec, tapered_slot_wall(spec, _TWO_PI / q_s), pole_count=pole_count)
    if spec.slot_shape in LEGACY_SLOT_SHAPES:
        return _build_legacy_stator_regions(spec, pole_count=pole_count)
    raise ValueError("Unsupported slot shape")


def _arc_between_with_center(
    p0: GeometryIRPoint,
    p1: GeometryIRPoint,
    center: GeometryIRPoint,
    radius_mm: float,
) -> GeometryIRSegment:
    a0 = math.atan2(p0.y_mm - center.y_mm, p0.x_mm - center.x_mm)
    a1 = math.atan2(p1.y_mm - center.y_mm, p1.x_mm - center.x_mm)
    sweep = math.atan2(math.sin(a1 - a0), math.cos(a1 - a0))
    return GeometryIRSegment(
        kind="arc",
        start=p0,
        end=p1,
        center=center,
        radius_mm=radius_mm,
        sweep_deg=math.degrees(sweep),
    )


# ---------------------------------------------------------------------------
# Generic Rotor specifications (8 families)
# ---------------------------------------------------------------------------

def _resolve_magnet_grade(
    magnet_grade: str,
    br_t: float | None,
    mu_r: float | None,
) -> tuple[str, float, float]:
    if br_t is not None and mu_r is not None:
        # A magnet outside the catalog is fully described by its own Br and mu_r.
        return (magnet_grade_from_key(magnet_grade) or "custom", float(br_t), float(mu_r))
    grade_norm, default_br, default_mur = default_magnet_br_and_mur(magnet_grade)
    return (
        grade_norm,
        float(default_br if br_t is None else br_t),
        float(default_mur if mu_r is None else mu_r),
    )


@dataclass(frozen=True)
class SpmRotorSpec:
    """Surface-PM rotor (inner or outer) with radial or parallel magnetization."""

    pole_count: int = 8
    rotor_layout: RotorLayout = "inner"
    outer_radius_mm: float = 51.0  # includes magnets for inner-rotor; back-iron OD for outer-rotor
    inner_radius_mm: float = 18.0  # shaft radius for inner-rotor; magnet inner face for outer-rotor
    magnet_thickness_mm: float = 4.0
    pole_arc_ratio: float = 0.80  # fraction of pole pitch occupied by magnet
    magnetization_kind: Literal["radial", "parallel"] = "parallel"
    magnet_grade: str = "N42"
    br_t: float | None = None
    mu_r: float | None = None
    steel_material_id: str = "M350-50A"
    steel_bh_sha256: str | None = None
    shaft_is_steel: bool = False
    magnet_shape: Literal["arc", "rectangular", "bread_loaf"] = "arc"
    magnet_width_mm: float | None = None
    magnet_edge_thickness_mm: float | None = None
    magnet_seat: Literal["flat", "round"] | None = None
    # inset: rotor steel, not air, between neighbouring arc magnets of an inner rotor.
    magnet_mounting: Literal["surface", "inset"] = "surface"

    def surface(self) -> SurfaceProfile:
        outer = self.rotor_layout == "outer"
        t = self.magnet_thickness_mm
        radius = self.inner_radius_mm + t if outer else self.outer_radius_mm - t
        mid = radius + (-0.5 if outer else 0.5) * t
        return surface_profile(outer=outer, radius=radius, poles=self.pole_count,
                               width=self.magnet_width_mm if self.magnet_width_mm is not None else
                               mid * _TWO_PI * self.pole_arc_ratio / self.pole_count,
                               thickness=t, shape=self.magnet_shape, edge=self.magnet_edge_thickness_mm,
                               seat=self.magnet_seat)

    @property
    def airgap_facing_radius_mm(self) -> float:
        if self.magnet_shape != "arc":
            return self.surface().interface
        return self.outer_radius_mm if self.rotor_layout == "inner" else self.inner_radius_mm


@dataclass(frozen=True)
class FlatIpmRotorSpec:
    """Single-layer flat tangential buried-magnet IPM rotor with side flux-barrier pockets."""

    pole_count: int = 8
    outer_radius_mm: float = 51.0
    shaft_radius_mm: float = 18.0
    magnet_width_mm: float = 18.0
    magnet_thickness_mm: float = 4.5
    magnet_center_radius_mm: float = 42.0
    pocket_extension_mm: float = 3.0
    # When set, the pocket is the magnet outline grown by this clearance on all four
    # sides (the design-file pocket) instead of the two end pockets.
    pocket_clearance_mm: float | None = None
    magnet_grade: str = "N42"
    br_t: float | None = None
    mu_r: float | None = None
    steel_material_id: str = "M350-50A"
    steel_bh_sha256: str | None = None
    shaft_is_steel: bool = False

    @property
    def rotor_layout(self) -> RotorLayout:
        return "inner"

    @property
    def airgap_facing_radius_mm(self) -> float:
        return self.outer_radius_mm


@dataclass(frozen=True)
class VLayerSpec:
    """Geometry of one V-shaped magnet pair layer per pole."""

    magnet_width_mm: float
    magnet_thickness_mm: float
    v_angle_deg: float  # full included angle between the two V legs (e.g. 110..150 deg)
    radial_center_mm: float  # radial distance of each magnet center from origin along d-axis projection
    center_post_mm: float = 2.0  # iron rib width between inner tips of V legs
    pocket_inner_mm: float = 1.5
    pocket_outer_mm: float = 2.5
    # When set, each leg's pocket is its outline grown by this clearance on all four
    # sides (the design-file pocket) instead of the two end pockets.
    pocket_clearance_mm: float | None = None
    # Distance of each leg's centre from the pole's d-axis. None places the legs so
    # their pockets leave center_post_mm of iron between them.
    leg_offset_mm: float | None = None


@dataclass(frozen=True)
class SingleVIpmRotorSpec:
    """Single-layer V-shape IPM rotor."""

    pole_count: int = 8
    outer_radius_mm: float = 51.0
    shaft_radius_mm: float = 18.0
    layer: VLayerSpec = field(
        default_factory=lambda: VLayerSpec(
            magnet_width_mm=13.0,
            magnet_thickness_mm=4.0,
            v_angle_deg=128.0,
            radial_center_mm=40.5,
            center_post_mm=2.2,
            pocket_inner_mm=1.2,
            pocket_outer_mm=2.0,
        )
    )
    magnet_grade: str = "N42"
    br_t: float | None = None
    mu_r: float | None = None
    steel_material_id: str = "M350-50A"
    steel_bh_sha256: str | None = None
    shaft_is_steel: bool = False

    @property
    def rotor_layout(self) -> RotorLayout:
        return "inner"

    @property
    def airgap_facing_radius_mm(self) -> float:
        return self.outer_radius_mm


GenericRotorSpec = Union[SpmRotorSpec, FlatIpmRotorSpec, SingleVIpmRotorSpec]


def _rect_in_frame(
    cx: float,
    cy: float,
    ux: float,
    uy: float,
    vx: float,
    vy: float,
    half_u: float,
    half_v: float,
) -> list[tuple[float, float]]:
    """Return 4 CCW corners of a rectangle centered at (cx, cy) along unit axes u, v."""
    pts = [
        (cx - half_u * ux - half_v * vx, cy - half_u * uy - half_v * vy),
        (cx + half_u * ux - half_v * vx, cy + half_u * uy - half_v * vy),
        (cx + half_u * ux + half_v * vx, cy + half_u * uy + half_v * vy),
        (cx - half_u * ux + half_v * vx, cy - half_u * uy + half_v * vy),
    ]
    return _ensure_ccw(pts)


def _signed_poly_area(pts: Sequence[tuple[float, float]]) -> float:
    s = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return 0.5 * s


def _ensure_ccw(pts: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    out = [(float(x), float(y)) for x, y in pts]
    if _signed_poly_area(out) < 0.0:
        out.reverse()
    return out


def _assert_inside_annulus(
    pts: Sequence[tuple[float, float]],
    r_min_mm: float,
    r_max_mm: float,
    label: str,
    *,
    margin_mm: float = 0.2,
) -> None:
    for i, (x, y) in enumerate(pts):
        bx, by = pts[i - 1]
        dx, dy = bx - x, by - y
        length_sq = dx * dx + dy * dy
        if not math.isfinite(length_sq) or length_sq <= 0:
            raise ValueError(f"{label} contains a degenerate edge")
        # The closest point to the shaft can be inside an edge.
        t = max(0.0, min(1.0, -(x * dx + y * dy) / length_sq))
        nearest = math.hypot(x + t * dx, y + t * dy)
        r = math.hypot(x, y)
        if nearest < r_min_mm + margin_mm or r > r_max_mm - margin_mm:
            raise ValueError(
                f"{label} edge spanning r={nearest:.3f} to {r:.3f} mm violates rotor iron annulus "
                f"[{r_min_mm + margin_mm:.3f}, {r_max_mm - margin_mm:.3f}] mm"
            )


def _clearance_pocket_region(region_id: str, loop_id: str, pocket_pts, magnet_loop: GeometryIRLoop,
                             ) -> tuple[GeometryIRLoop, GeometryIRRegion]:
    """Air pocket that surrounds one magnet: the pocket outline with the magnet as its hole."""
    pocket_lp = _polygon_loop(loop_id, pocket_pts)
    return pocket_lp, GeometryIRRegion(
        region_id=region_id,
        kind="MagnetPocketAir",
        material_key="air",
        motion_group="rotor",
        loops=(pocket_lp, magnet_loop),
        area_mm2=max(0.0, _loop_area_mm2(pocket_lp) - _loop_area_mm2(magnet_loop)),
        medium="air",
        air_role="pocket_air",
    )


def _build_flat_bar_with_pockets_in_pole(
    *,
    pole_idx: int,
    pole_angle: float,
    polarity: int,
    r_center: float,
    width_mm: float,
    thickness_mm: float,
    pocket_ext_mm: float,
    r_shaft: float,
    r_od: float,
    br_t: float,
    mu_r: float,
    grade: str,
    prefix: str,
    pocket_clearance_mm: float | None = None,
) -> tuple[GeometryIRLoop, list[GeometryIRRegion]]:
    """Build one tangential buried bar magnet flanked by left/right air pockets.

    Returns ``(composite_hole_loop, [magnet_region, pocket_neg_region, pocket_pos_region])``
    where ``composite_hole_loop`` is the exact union boundary cut out of ``RotorCore``.
    """
    if width_mm <= 0 or thickness_mm <= 0 or pocket_ext_mm < 0:
        raise ValueError("Invalid flat magnet or pocket dimensions")
    hw = 0.5 * width_mm
    ht = 0.5 * thickness_mm
    pe = pocket_ext_mm

    # Local pole coords: x = radial (+d-axis), y = tangential (+t-axis)
    # Magnet rectangle: x in [r_center - ht, r_center + ht], y in [-hw, +hw]
    r_in = r_center - ht
    r_out = r_center + ht
    m_local = [(r_in, -hw), (r_out, -hw), (r_out, hw), (r_in, hw)]
    m_pts = _ensure_ccw([_rot_xy(x, y, pole_angle) for x, y in m_local])
    _assert_inside_annulus(m_pts, r_shaft, r_od, f"{prefix}_magnet_{pole_idx}")

    mag_ang = pole_angle if polarity > 0 else (pole_angle + math.pi) % _TWO_PI
    mx, my = math.cos(mag_ang), math.sin(mag_ang)
    m_spec = MagnetizationModel.uniform(
        angle_deg=math.degrees(mag_ang) % 360.0,
        br_t=br_t,
        mu_r=mu_r,
        grade=grade,
        polarity="N" if polarity > 0 else "S",
        pole_index=pole_idx,
    )
    m_loop = _polygon_loop(f"{prefix}_mag_{pole_idx}_outer", m_pts)
    m_reg = GeometryIRRegion(
        region_id=f"{prefix}_magnet_{pole_idx}",
        kind="Magnet",
        material_key=f"magnet:{grade}",
        motion_group="rotor",
        loops=(m_loop,),
        area_mm2=_loop_area_mm2(m_loop),
        magnetization_xy=(mx, my),
        medium="magnet",
        magnet_spec=m_spec,
    )

    if pocket_clearance_mm is not None:
        if pocket_clearance_mm <= 1.0e-9:
            return m_loop, [m_reg]
        c = pocket_clearance_mm
        pocket_pts = _ensure_ccw([_rot_xy(x, y, pole_angle) for x, y in
                                  ((r_in - c, -hw - c), (r_out + c, -hw - c), (r_out + c, hw + c), (r_in - c, hw + c))])
        _assert_inside_annulus(pocket_pts, r_shaft, r_od, f"{prefix}_pocket_{pole_idx}")
        pocket_lp, pocket_reg = _clearance_pocket_region(f"{prefix}_pocket_{pole_idx}", f"{prefix}_hole_{pole_idx}",
                                                         pocket_pts, m_loop)
        return pocket_lp, [m_reg, pocket_reg]
    if pe <= 1.0e-4:
        return m_loop, [m_reg]

    # Chamfered trapezoidal side pockets sharing exact magnet side edges
    r_tip_in = r_in + 0.15 * thickness_mm
    r_tip_out = r_out - 0.15 * thickness_mm
    p_neg_local = [(r_in, -hw), (r_out, -hw), (r_tip_out, -(hw + pe)), (r_tip_in, -(hw + pe))]
    p_pos_local = [(r_in, hw), (r_tip_in, hw + pe), (r_tip_out, hw + pe), (r_out, hw)]
    comp_local = [
        (r_in, -hw),
        (r_in, hw),
        (r_tip_in, hw + pe),
        (r_tip_out, hw + pe),
        (r_out, hw),
        (r_out, -hw),
        (r_tip_out, -(hw + pe)),
        (r_tip_in, -(hw + pe)),
    ]

    p_neg_pts = _ensure_ccw([_rot_xy(x, y, pole_angle) for x, y in p_neg_local])
    p_pos_pts = _ensure_ccw([_rot_xy(x, y, pole_angle) for x, y in p_pos_local])
    comp_pts = _ensure_ccw([_rot_xy(x, y, pole_angle) for x, y in comp_local])
    _assert_inside_annulus(comp_pts, r_shaft, r_od, f"{prefix}_pocket_{pole_idx}")

    p_neg_lp = _polygon_loop(f"{prefix}_pneg_{pole_idx}", p_neg_pts)
    p_pos_lp = _polygon_loop(f"{prefix}_ppos_{pole_idx}", p_pos_pts)
    comp_lp = _polygon_loop(f"{prefix}_hole_{pole_idx}", comp_pts)

    regs = [
        m_reg,
        GeometryIRRegion(
            region_id=f"{prefix}_pocket_neg_{pole_idx}",
            kind="MagnetPocketAir",
            material_key="air",
            motion_group="rotor",
            loops=(p_neg_lp,),
            area_mm2=_loop_area_mm2(p_neg_lp),
            medium="air",
            air_role="pocket_air",
        ),
        GeometryIRRegion(
            region_id=f"{prefix}_pocket_pos_{pole_idx}",
            kind="MagnetPocketAir",
            material_key="air",
            motion_group="rotor",
            loops=(p_pos_lp,),
            area_mm2=_loop_area_mm2(p_pos_lp),
            medium="air",
            air_role="pocket_air",
        ),
    ]
    return comp_lp, regs


def _build_v_layer_in_pole(
    *,
    layer: VLayerSpec,
    pole_idx: int,
    pole_angle: float,
    polarity: int,
    r_shaft: float,
    r_od: float,
    br_t: float,
    mu_r: float,
    grade: str,
    prefix: str,
) -> tuple[list[GeometryIRLoop], list[GeometryIRRegion]]:
    """Build one symmetric V-pair of magnets + end flux-barrier pockets in pole ``pole_idx``.

    Each V leg is a single composite hole in ``RotorCore`` cleanly partitioned into
    ``Magnet`` + inner/outer ``MagnetPocketAir`` sharing exact vertices.
    """
    half_v = math.radians(0.5 * layer.v_angle_deg)
    # From legs along the d-axis (0) up to, not including, legs in one line across it (180).
    # The product accepts 0 to 175 degrees and measures the angle back from its magnets,
    # so the limit must not sit on 175. Whether the legs fit is checked from their corners.
    if not (0.0 <= half_v < 0.5 * math.pi):
        raise ValueError(f"v_angle_deg must be at least 0 and below 180, got {layer.v_angle_deg}")

    hw = 0.5 * layer.magnet_width_mm
    ht = 0.5 * layer.magnet_thickness_mm
    if (min(hw, ht, layer.center_post_mm) <= 0
            or min(layer.pocket_inner_mm, layer.pocket_outer_mm) < 0):
        raise ValueError("Invalid V magnet, pocket or center post dimensions")
    pi_ext = layer.pocket_inner_mm
    po_ext = layer.pocket_outer_mm
    half_post = 0.5 * layer.center_post_mm

    holes: list[GeometryIRLoop] = []
    regs: list[GeometryIRRegion] = []

    for side_idx, side_sgn in enumerate((-1.0, +1.0)):
        # Unit axis u along magnet width pointing from inner V vertex toward outer rotor rim:
        # In pole local (x=radial, y=tangential):
        #   ux = cos(half_v) > 0  (outward radial component)
        #   uy = side_sgn * sin(half_v)  (tangential splay)
        ux = math.cos(half_v)
        uy = side_sgn * math.sin(half_v)
        # Unit normal v perpendicular to magnet face, pointing outward-and-toward-d-axis (N-pole flux direction):
        vx = math.sin(half_v)
        vy = -side_sgn * math.cos(half_v)

        # Position inner-most corner of the inner pocket cleanly at |y| >= half_post
        # Inner end of inner pocket along u is at -(hw + pi_ext); corner closest to d-axis has
        # y = cy - (hw + pi_ext)*uy + ht*vy  (if side_sgn > 0, vy < 0 so +ht*vy moves closer to y=0)
        # Solve cy so min(|y|) == half_post:
        clearance = layer.pocket_clearance_mm
        if clearance is not None:
            y_offset_min = (hw + clearance) * abs(uy) + (ht + clearance) * abs(vy)
        else:
            y_offset_min = (hw + pi_ext) * abs(uy) + ht * abs(vy)
        cy = side_sgn * (half_post + y_offset_min if layer.leg_offset_mm is None else layer.leg_offset_mm)
        cx = layer.radial_center_mm

        # Local corners of magnet along (u, v)
        def _pt(u_c: float, v_c: float) -> tuple[float, float]:
            lx = cx + u_c * ux + v_c * vx
            ly = cy + u_c * uy + v_c * vy
            return _rot_xy(lx, ly, pole_angle)

        m_pts = _ensure_ccw([_pt(-hw, -ht), _pt(hw, -ht), _pt(hw, ht), _pt(-hw, ht)])
        _assert_inside_annulus(m_pts, r_shaft, r_od, f"{prefix}_mag_{pole_idx}_{side_idx}")

        # Magnetization normal vector in global XY
        gvx, gvy = _rot_xy(vx, vy, pole_angle)
        mx, my = (polarity * gvx, polarity * gvy)
        m_spec = MagnetizationModel.uniform(
            angle_deg=math.degrees(math.atan2(my, mx)) % 360.0,
            br_t=br_t,
            mu_r=mu_r,
            grade=grade,
            polarity="N" if polarity > 0 else "S",
            pole_index=pole_idx,
        )
        m_lp = _polygon_loop(f"{prefix}_mag_{pole_idx}_{side_idx}_outer", m_pts)
        m_reg = GeometryIRRegion(
            region_id=f"{prefix}_magnet_{pole_idx}_{side_idx}",
            kind="Magnet",
            material_key=f"magnet:{grade}",
            motion_group="rotor",
            loops=(m_lp,),
            area_mm2=_loop_area_mm2(m_lp),
            magnetization_xy=(mx, my),
            medium="magnet",
            magnet_spec=m_spec,
        )
        regs.append(m_reg)
        if clearance is not None:
            if clearance <= 1.0e-9:
                holes.append(m_lp)
                continue
            pocket_pts = _ensure_ccw([_pt(-hw - clearance, -ht - clearance), _pt(hw + clearance, -ht - clearance),
                                      _pt(hw + clearance, ht + clearance), _pt(-hw - clearance, ht + clearance)])
            _assert_inside_annulus(pocket_pts, r_shaft, r_od, f"{prefix}_hole_{pole_idx}_{side_idx}")
            pocket_lp, pocket_reg = _clearance_pocket_region(
                f"{prefix}_pocket_{pole_idx}_{side_idx}", f"{prefix}_hole_{pole_idx}_{side_idx}", pocket_pts, m_lp)
            regs.append(pocket_reg)
            holes.append(pocket_lp)
            continue

        # Build composite hole and end pockets sharing exact magnet end edges
        # Traverse CCW around (u, v): bottom edge v=-ht from -hw to +hw, outer pocket, top edge v=+ht from +hw to -hw, inner pocket
        comp_uv: list[tuple[float, float]] = [(-hw, -ht), (hw, -ht)]
        if po_ext > 1.0e-4:
            comp_uv.extend([(hw + po_ext, -0.75 * ht), (hw + po_ext, 0.75 * ht)])
            po_pts = _ensure_ccw([_pt(hw, -ht), _pt(hw + po_ext, -0.75 * ht), _pt(hw + po_ext, 0.75 * ht), _pt(hw, ht)])
            _assert_inside_annulus(po_pts, r_shaft, r_od, f"{prefix}_pout_{pole_idx}_{side_idx}")
            po_lp = _polygon_loop(f"{prefix}_pout_{pole_idx}_{side_idx}", po_pts)
            regs.append(
                GeometryIRRegion(
                    region_id=f"{prefix}_pocket_out_{pole_idx}_{side_idx}",
                    kind="MagnetPocketAir",
                    material_key="air",
                    motion_group="rotor",
                    loops=(po_lp,),
                    area_mm2=_loop_area_mm2(po_lp),
                    medium="air",
                    air_role="pocket_air",
                )
            )
        comp_uv.extend([(hw, ht), (-hw, ht)])
        if pi_ext > 1.0e-4:
            comp_uv.extend([(-(hw + pi_ext), 0.75 * ht), (-(hw + pi_ext), -0.75 * ht)])
            pi_pts = _ensure_ccw([_pt(-hw, ht), _pt(-(hw + pi_ext), 0.75 * ht), _pt(-(hw + pi_ext), -0.75 * ht), _pt(-hw, -ht)])
            _assert_inside_annulus(pi_pts, r_shaft, r_od, f"{prefix}_pin_{pole_idx}_{side_idx}")
            pi_lp = _polygon_loop(f"{prefix}_pin_{pole_idx}_{side_idx}", pi_pts)
            regs.append(
                GeometryIRRegion(
                    region_id=f"{prefix}_pocket_in_{pole_idx}_{side_idx}",
                    kind="MagnetPocketAir",
                    material_key="air",
                    motion_group="rotor",
                    loops=(pi_lp,),
                    area_mm2=_loop_area_mm2(pi_lp),
                    medium="air",
                    air_role="pocket_air",
                )
            )

        comp_pts = _ensure_ccw([_pt(u_c, v_c) for u_c, v_c in comp_uv])
        _assert_inside_annulus(comp_pts, r_shaft, r_od, f"{prefix}_hole_{pole_idx}_{side_idx}")
        holes.append(_polygon_loop(f"{prefix}_hole_{pole_idx}_{side_idx}", comp_pts))

    return holes, regs


def _make_shaft_region(r_shaft: float, *, shaft_is_steel: bool, steel_id: str, steel_sha: str | None) -> GeometryIRRegion:
    lp = _circle_loop("shaft_outer", r_shaft)
    area = math.pi * r_shaft * r_shaft
    if shaft_is_steel:
        return GeometryIRRegion(
            region_id="shaft",
            kind="Shaft",
            material_key=f"steel:{steel_id}",
            motion_group="rotor",
            loops=(lp,),
            area_mm2=area,
            medium="steel",
            steel_spec=SteelMaterialSpec(material_id=steel_id, role="shaft", bh_curve_sha256=steel_sha),
        )
    return GeometryIRRegion(
        region_id="shaft",
        kind="Shaft",
        material_key="air",
        motion_group="rotor",
        loops=(lp,),
        area_mm2=area,
        medium="air",
        air_role="shaft",
    )


def _block_loop_area(loop: GeometryIRLoop) -> float:
    """Chord polygon plus circular segments, stable even for a very shallow crown."""
    total = 0.0
    for edge in loop.segments:
        a, b = edge.start, edge.end
        total += a.x_mm*b.y_mm - b.x_mm*a.y_mm
        if edge.kind == "arc":
            angle = math.radians(edge.sweep_deg)
            segment = (angle**3 * (1/6 - angle**2/120 + angle**4/5040)
                       if abs(angle) < 0.01 else angle - math.sin(angle))
            total += edge.radius_mm**2 * segment
    return abs(total) / 2


def _block_pole(spec: SpmRotorSpec, profile: SurfaceProfile, pole: int,
                iron: list[GeometryIRSegment], regions: list[GeometryIRRegion]) -> GeometryIRLoop:
    """Draw one block and the air up to the circular sliding interface.

    Split at pole boundaries. Both adjacent materials reuse each edge, including
    the two halves of the tangent seat on a round inner rotor.
    """
    outer = spec.rotor_layout == "outer"
    sign = -1 if outer else 1
    pitch = _TWO_PI / spec.pole_count
    angle = pole * pitch
    x, h, radius = profile.back, profile.half_width, profile.iron_radius

    def point(u, v):
        return _local_to_global_pt(u, v, angle)

    def line(a, b):
        return GeometryIRSegment("line", a, b)

    def air(name, edges):
        loop = _loop_from_segments(name + "_outer", "air", edges)
        regions.append(GeometryIRRegion(
            region_id=name, kind="MagnetPocketAir", material_key="air", motion_group="rotor",
            loops=(loop,), area_mm2=_block_loop_area(loop), medium="air",
            air_role="pocket_air" if name.startswith("seat_") else "interpole_air",
        ))

    left, right = point(x, -h), point(x, h)
    a, b = point(x + sign * profile.edge, -h), point(x + sign * profile.edge, h)
    face = [line(left, a)]
    if profile.front_radius is None:
        face.append(line(a, b))
    else:
        r = profile.front_radius
        centre = point(x + sign * (spec.magnet_thickness_mm - r), 0)
        face.append(_arc_between_with_center(a, b, centre, r))
    face.append(line(b, right))
    lo, hi = angle - pitch / 2, angle + pitch / 2
    start, end = _point(radius, lo), _point(radius, hi)
    back = [line(right, left)]
    air_face = face
    if profile.seat == "round" and not outer:
        middle = point(x, 0)
        back = [line(right, middle), line(middle, left)]
        half = math.atan2(h, x)
        seat_left, seat_right = _point(radius, angle - half), _point(radius, angle + half)
        seat = [_seg_arc_origin(seat_left, middle, radius), _seg_arc_origin(middle, seat_right, radius)]
        air(f"seat_{pole}_left", [seat[0], back[1], line(left, seat_left)])
        air(f"seat_{pole}_right", [seat[1], line(seat_right, right), back[0]])
        air_face = [line(seat_left, left), *face, line(right, seat_right)]
    else:
        seat_left, seat_right = left, right
        seat = [line(seat_left, seat_right)]
        if profile.seat == "round":
            seat = [_seg_arc_origin(seat_left, seat_right, radius)]
            air(f"seat_{pole}", [seat[0], back[0]])
    leading, trailing = _seg_arc_origin(start, seat_left, radius), _seg_arc_origin(seat_right, end, radius)
    iron.extend([leading, *seat, trailing])
    gap = profile.interface
    p, q, m = _point(gap, lo), _point(gap, hi), _point(gap, angle)
    air(f"interpole_air_{pole}", [leading, *air_face, trailing, line(end, q),
                                 _seg_arc_origin(q, m, gap), _seg_arc_origin(m, p, gap), line(p, start)])
    return _loop_from_segments(f"magnet_{pole}_outer", spec.magnet_shape, [*face, *back])


def build_generic_rotor_regions(
    spec: GenericRotorSpec,
) -> tuple[list[GeometryIRRegion], list[float], str, str | None]:
    """Build watertight rotor regions for supported permanent magnet rotors.

    Returns ``(regions, airgap_boundary_angles_rad, topology_label, ipm_topology_label)``.
    """
    p_count = spec.pole_count
    if p_count < 2 or p_count % 2 != 0:
        raise ValueError(f"pole_count must be an even integer >= 2, got {p_count}")
    pole_pitch = _TWO_PI / p_count

    # 1. Surface-PM (inner or outer, radial / parallel)
    if isinstance(spec, SpmRotorSpec):
        grade, br_t, mu_r = _resolve_magnet_grade(spec.magnet_grade, spec.br_t, spec.mu_r)
        if spec.inner_radius_mm <= 0 or spec.magnet_thickness_mm <= 0:
            raise ValueError("Surface magnets require a positive inner radius and thickness")
        is_outer = spec.rotor_layout == "outer"
        steel_spec = SteelMaterialSpec(
            material_id=spec.steel_material_id,
            role="rotor",
            bh_curve_sha256=spec.steel_bh_sha256,
        )
        regions: list[GeometryIRRegion] = []
        ag_angles: list[float] = []
        yoke_angles: list[float] = []

        if not is_outer:
            r_mag_out = spec.outer_radius_mm
            r_mag_in = spec.outer_radius_mm - spec.magnet_thickness_mm
            r_shaft = spec.inner_radius_mm
            if r_mag_in <= r_shaft + 1.0:
                raise ValueError("SPM inner-rotor back iron thickness must exceed 1 mm")
        else:
            r_mag_in = spec.inner_radius_mm
            r_mag_out = spec.inner_radius_mm + spec.magnet_thickness_mm
            r_od = spec.outer_radius_mm
            # The design file sets no least thickness for the ring behind the magnets, and
            # small outrunners have one well under a millimetre.
            if r_od <= r_mag_out:
                raise ValueError("SPM outer-rotor back iron needs a positive thickness")

        if spec.magnetization_kind not in ("radial", "parallel"):
            raise ValueError("Expected radial or parallel surface magnets")
        arc_ratio = spec.pole_arc_ratio
        if not 0.0 < arc_ratio <= 1.0:
            raise ValueError("Magnet pole arc ratio must be in (0, 1]")

        if spec.magnet_shape == "arc" and (spec.magnet_seat is not None or spec.magnet_edge_thickness_mm is not None):
            raise ValueError("Arc magnets do not use a seat or edge thickness.")
        profile = spec.surface() if spec.magnet_shape != "arc" else None
        inset = spec.magnet_mounting == "inset"
        if inset and (profile or is_outer):
            raise ValueError("Inset magnets are drawn for arc magnets on an inner rotor.")
        if inset and arc_ratio >= 1.0:
            raise ValueError("Inset magnets need rotor steel between them: the pole arc ratio must be below 1.")
        iron: list[GeometryIRSegment] = []
        if profile and is_outer and r_od <= profile.iron_radius + 1:
            raise ValueError("Leave over 1 mm of rotor iron behind magnet corners.")
        if profile and not is_outer and profile.back <= r_shaft + 1:
            raise ValueError("Magnet seat cuts through the rotor iron or shaft.")

        # Partition magnet ring into magnet arcs (+ interpole air arcs if arc_ratio < 1)
        mag_idx = 0
        for p in range(p_count):
            pole_ang = p * pole_pitch
            polarity = +1 if (p % 2 == 0) else -1
            full_span = pole_pitch * arc_ratio
            seg_span = full_span
            a_start_pole = pole_ang - 0.5 * full_span

            a0 = a_start_pole
            a1 = a0 + seg_span
            a_mid = 0.5 * (a0 + a1)
            if profile:
                ag_angles.extend((pole_ang - 0.5 * pole_pitch, pole_ang))
                lp = _block_pole(spec, profile, p, iron, regions)
                area = _block_loop_area(lp)
            else:
                ag_angles.extend((a0, a1))
                yoke_angles.extend((a0, a1))

                p_in0, p_in1 = _point(r_mag_in, a0), _point(r_mag_in, a1)
                p_out0, p_out1 = _point(r_mag_out, a0), _point(r_mag_out, a1)
                if seg_span == math.pi:
                    # A two-pole magnet covering the full pitch has antipodal
                    # ends. The shortest arc is ambiguous. Route both sides
                    # through this pole's centre line, also on the two circles.
                    ag_angles.append(a_mid)
                    yoke_angles.append(a_mid)
                    mid_in, mid_out = _point(r_mag_in, a_mid), _point(r_mag_out, a_mid)
                    inner = [_seg_arc_origin(p_in0, mid_in, r_mag_in), _seg_arc_origin(mid_in, p_in1, r_mag_in)]
                    outer = [_seg_arc_origin(p_out1, mid_out, r_mag_out), _seg_arc_origin(mid_out, p_out0, r_mag_out)]
                else:
                    inner = [_seg_arc_origin(p_in0, p_in1, r_mag_in)]
                    outer = [_seg_arc_origin(p_out1, p_out0, r_mag_out)]
                segs = [
                    *inner,
                    GeometryIRSegment("line", p_in1, p_out1),
                    *outer,
                    GeometryIRSegment("line", p_out0, p_in0),
                ]
                lp = _loop_from_segments(f"magnet_{mag_idx}_outer", "arc_band", segs)
                area = 0.5 * (r_mag_out**2 - r_mag_in**2) * seg_span
                if inset:
                    # The rotor core follows the seat, then climbs the magnet's far side.
                    iron.extend(segs[:2])

            # Exact MagnetizationModel
            radial_sign = -1 if is_outer else +1
            pol_str: Literal["N", "S"] = "N" if polarity > 0 else "S"
            if spec.magnetization_kind == "radial":
                r_sgn: Literal[1, -1] = 1 if (polarity * radial_sign) > 0 else -1
                m_spec = MagnetizationModel.radial(
                    sign=r_sgn,
                    br_t=br_t,
                    mu_r=mu_r,
                    grade=grade,
                    polarity=pol_str,
                    pole_index=p,
                )
                mx = r_sgn * math.cos(a_mid)
                my = r_sgn * math.sin(a_mid)
            elif spec.magnetization_kind == "parallel":
                ang_m = pole_ang if (polarity * radial_sign) > 0 else (pole_ang + math.pi)
                mx, my = math.cos(ang_m), math.sin(ang_m)
                m_spec = MagnetizationModel.uniform(
                    angle_deg=math.degrees(ang_m) % 360.0,
                    br_t=br_t,
                    mu_r=mu_r,
                    grade=grade,
                    polarity=pol_str,
                    pole_index=p,
                )
            regions.append(
                GeometryIRRegion(
                    region_id=f"magnet_{mag_idx}",
                    kind="Magnet",
                    material_key=f"magnet:{grade}",
                    motion_group="rotor",
                    loops=(lp,),
                    area_mm2=area,
                    magnetization_xy=(mx, my),
                    medium="magnet",
                    magnet_spec=m_spec,
                )
            )
            mag_idx += 1

            if inset:
                # Steel between pole p and pole (p + 1) % P: the core runs along the magnets'
                # outer radius to the next magnet, whose own corner points it ends on, and
                # drops down that magnet's near side to the seat.
                next_a0 = ((p + 1) % p_count) * pole_pitch - 0.5 * full_span
                next_out, next_in = _point(r_mag_out, next_a0), _point(r_mag_in, next_a0)
                iron.append(_seg_arc_origin(p_out1, next_out, r_mag_out))
                iron.append(GeometryIRSegment("line", next_out, next_in))
            # Interpole air gap between pole p and pole (p + 1) % P
            elif not profile and arc_ratio < 1.0:
                gap_a0 = pole_ang + 0.5 * full_span
                gap_a1 = (p + 1) * pole_pitch - 0.5 * full_span
                p_in0, p_in1 = _point(r_mag_in, gap_a0), _point(r_mag_in, gap_a1)
                p_out0, p_out1 = _point(r_mag_out, gap_a0), _point(r_mag_out, gap_a1)
                gap_segs = [
                    _seg_arc_origin(p_in0, p_in1, r_mag_in),
                    GeometryIRSegment("line", p_in1, p_out1),
                    _seg_arc_origin(p_out1, p_out0, r_mag_out),
                    GeometryIRSegment("line", p_out0, p_in0),
                ]
                gap_lp = _loop_from_segments(f"interpole_air_{p}_outer", "arc_band", gap_segs)
                regions.append(
                    GeometryIRRegion(
                        region_id=f"interpole_air_{p}",
                        kind="MagnetPocketAir",
                        material_key="air",
                        motion_group="rotor",
                        loops=(gap_lp,),
                        area_mm2=0.5 * (r_mag_out**2 - r_mag_in**2) * (gap_a1 - gap_a0),
                        medium="air",
                        air_role="interpole_air",
                    )
                )

        # Rotor back iron (+ shaft for inner-rotor)
        if not is_outer:
            yoke_outer = (_loop_from_segments("rotor_core_outer", "seat", iron) if profile or inset else
                          _circle_loop_at_angles("rotor_core_outer", r_mag_in, yoke_angles))
            # Steel between inset magnets: the part of the magnet ring the magnets leave free.
            web_area = math.pi * (r_mag_out**2 - r_mag_in**2) * (1.0 - arc_ratio) if inset else 0.0
            shaft_loop = _circle_loop("rotor_core_shaft_hole", r_shaft)
            regions.append(
                GeometryIRRegion(
                    region_id="rotor_core",
                    kind="RotorCore",
                    material_key=f"steel:{spec.steel_material_id}",
                    motion_group="rotor",
                    loops=(yoke_outer, shaft_loop),
                    area_mm2=(_loop_area_mm2(yoke_outer) - math.pi * r_shaft**2 if profile else
                              math.pi * (r_mag_in**2 - r_shaft**2) + web_area),
                    medium="steel",
                    steel_spec=steel_spec,
                )
            )
            regions.append(
                _make_shaft_region(
                    r_shaft,
                    shaft_is_steel=spec.shaft_is_steel,
                    steel_id=spec.steel_material_id,
                    steel_sha=spec.steel_bh_sha256,
                )
            )
        else:
            yoke_outer = _circle_loop("rotor_core_outer", spec.outer_radius_mm, OUTER_ROTOR_DIRICHLET_TAG)
            yoke_inner = (_loop_from_segments("rotor_core_inner", "seat", iron) if profile else
                          _circle_loop_at_angles("rotor_core_inner", r_mag_out, yoke_angles))
            regions.append(
                GeometryIRRegion(
                    region_id="rotor_core",
                    kind="RotorCore",
                    material_key=f"steel:{spec.steel_material_id}",
                    motion_group="rotor",
                    loops=(yoke_outer, yoke_inner),
                    area_mm2=(math.pi * spec.outer_radius_mm**2 - _loop_area_mm2(yoke_inner) if profile else
                              math.pi * (spec.outer_radius_mm**2 - r_mag_out**2)),
                    medium="steel",
                    steel_spec=steel_spec,
                )
            )
        return regions, ag_angles, "SPM", None

    # Common inner-rotor core assembly helper for buried magnets
    steel_spec = SteelMaterialSpec(
        material_id=spec.steel_material_id,
        role="rotor",
        bh_curve_sha256=spec.steel_bh_sha256,
    )
    r_od = spec.outer_radius_mm
    r_shaft = spec.shaft_radius_mm
    if r_od <= r_shaft + 4.0:
        raise ValueError(f"Rotor radial depth ({r_od - r_shaft:.2f} mm) too small")

    holes: list[GeometryIRLoop] = [_circle_loop("rotor_core_shaft_hole", r_shaft)]
    inner_regions: list[GeometryIRRegion] = []
    hole_area_sum = math.pi * r_shaft * r_shaft

    # 2. Flat IPM
    if isinstance(spec, FlatIpmRotorSpec):
        grade, br_t, mu_r = _resolve_magnet_grade(spec.magnet_grade, spec.br_t, spec.mu_r)
        for p in range(p_count):
            comp_lp, pole_regs = _build_flat_bar_with_pockets_in_pole(
                pole_idx=p,
                pole_angle=p * pole_pitch,
                polarity=+1 if p % 2 == 0 else -1,
                r_center=spec.magnet_center_radius_mm,
                width_mm=spec.magnet_width_mm,
                thickness_mm=spec.magnet_thickness_mm,
                pocket_ext_mm=spec.pocket_extension_mm,
                pocket_clearance_mm=spec.pocket_clearance_mm,
                r_shaft=r_shaft,
                r_od=r_od,
                br_t=br_t,
                mu_r=mu_r,
                grade=grade,
                prefix="flat",
            )
            holes.append(comp_lp)
            hole_area_sum += _loop_area_mm2(comp_lp)
            inner_regions.extend(pole_regs)
        topo, sub = "IPM", "flat_buried"

    # 3. Single-V IPM
    elif isinstance(spec, SingleVIpmRotorSpec):
        grade, br_t, mu_r = _resolve_magnet_grade(spec.magnet_grade, spec.br_t, spec.mu_r)
        for p in range(p_count):
            p_holes, p_regs = _build_v_layer_in_pole(
                layer=spec.layer,
                pole_idx=p,
                pole_angle=p * pole_pitch,
                polarity=+1 if p % 2 == 0 else -1,
                r_shaft=r_shaft,
                r_od=r_od,
                br_t=br_t,
                mu_r=mu_r,
                grade=grade,
                prefix="v1",
            )
            holes.extend(p_holes)
            hole_area_sum += sum(_loop_area_mm2(h) for h in p_holes)
            inner_regions.extend(p_regs)
        topo, sub = "IPM", "v_shape"

    else:
        raise TypeError(f"Unsupported rotor spec: {type(spec)!r}")

    # Each composite pocket is a convex polygon. Check both pole faces;
    # radial bounds alone cannot prevent intersecting neighboring cavities.
    per_pole = 2 if isinstance(spec, SingleVIpmRotorSpec) else 1
    for index, pocket in enumerate(holes[1:]):
        center = (index // per_pole) * pole_pitch
        for edge in pocket.segments:
            x, y = _rot_xy(edge.start.x_mm, edge.start.y_mm, -center)
            clearance = x * math.sin(0.5 * pole_pitch) - abs(y) * math.cos(0.5 * pole_pitch)
            if clearance <= 1e-9:
                raise ValueError(f"Pocket {pocket.loop_id} touches or crosses a pole boundary")

    rotor_outer_loop = _circle_loop("rotor_core_outer", r_od)
    rotor_core_area = math.pi * r_od * r_od - hole_area_sum
    if rotor_core_area <= 0.0:
        raise ValueError("Rotor cavities exceed rotor core area")

    regions = [
        GeometryIRRegion(
            region_id="rotor_core",
            kind="RotorCore",
            material_key=f"steel:{spec.steel_material_id}",
            motion_group="rotor",
            loops=(rotor_outer_loop, *holes),
            area_mm2=rotor_core_area,
            medium="steel",
            steel_spec=steel_spec,
        ),
        _make_shaft_region(
            r_shaft,
            shaft_is_steel=spec.shaft_is_steel,
            steel_id=spec.steel_material_id,
            steel_sha=spec.steel_bh_sha256,
        ),
        *inner_regions,
    ]
    return regions, [], topo, sub


# ---------------------------------------------------------------------------
# Composition & rigid rotor rotation
# ---------------------------------------------------------------------------

def compose_radial_motor_ir(
    stator: GenericStatorSpec,
    rotor: GenericRotorSpec,
    *,
    rotor_angle_deg: float = 0.0,
    validate: bool = True,
) -> GeometryIR:
    """Compose any compatible ``GenericStatorSpec`` + ``GenericRotorSpec`` into a validated ``GeometryIR``."""
    if stator.rotor_layout != rotor.rotor_layout:
        raise ValueError(
            f"Stator layout ({stator.rotor_layout!r}) != rotor layout ({rotor.rotor_layout!r})"
        )
    is_outer = stator.rotor_layout == "outer"
    r_stator_ag = stator.bore_radius_mm
    r_rotor_ag = rotor.airgap_facing_radius_mm

    if not is_outer:
        r_ag_in, r_ag_out = r_rotor_ag, r_stator_ag
    else:
        r_ag_in, r_ag_out = r_stator_ag, r_rotor_ag

    if r_ag_out <= r_ag_in + 0.05:
        raise ValueError(
            f"Airgap clearance too small or negative: r_inner={r_ag_in:.3f} mm, r_outer={r_ag_out:.3f} mm"
        )

    stator_regions, stator_ag_angles = build_generic_stator_regions(stator, pole_count=rotor.pole_count)
    rotor_regions, rotor_ag_angles, topo, sub = build_generic_rotor_regions(rotor)

    # Rotate rotor regions if requested BEFORE creating the sliding airgap circle vertices
    if abs(rotor_angle_deg) > 1.0e-12:
        rot_rad = math.radians(rotor_angle_deg)
        rotor_regions = [_rotate_region(r, rot_rad) for r in rotor_regions]
        rotor_ag_angles = [(a + rot_rad) % _TWO_PI for a in rotor_ag_angles]

    # Exact sliding Airgap annulus sharing vertices with both stator bore and rotor facing boundary
    if not is_outer:
        ag_outer_lp = _circle_loop_at_angles("airgap_outer", r_ag_out, stator_ag_angles)
        ag_inner_lp = _circle_loop_at_angles("airgap_inner", r_ag_in, rotor_ag_angles)
    else:
        ag_outer_lp = _circle_loop_at_angles("airgap_outer", r_ag_out, rotor_ag_angles)
        ag_inner_lp = _circle_loop_at_angles("airgap_inner", r_ag_in, stator_ag_angles)

    ag_region = GeometryIRRegion(
        region_id="airgap",
        kind="Airgap",
        material_key="air",
        motion_group="sliding_airgap",
        loops=(ag_outer_lp, ag_inner_lp),
        area_mm2=math.pi * (r_ag_out**2 - r_ag_in**2),
        medium="air",
        air_role="airgap",
    )

    ag_spec = AirgapSpec(
        rotor_layout=stator.rotor_layout,
        r_inner_mm=r_ag_in,
        r_outer_mm=r_ag_out,
        r_rotor_mm=r_rotor_ag,
        r_stator_mm=r_stator_ag,
        r_mid_mm=0.5 * (r_ag_in + r_ag_out),
    )

    # For outer-rotor, also emit an inner shaft air bore inside stator ID if inner_radius_mm > 0
    extra_regions: list[GeometryIRRegion] = []
    if is_outer and stator.hub_bore_air and stator.inner_radius_mm > 0.1:
        bore_lp = _circle_loop("stator_inner_bore", stator.inner_radius_mm)
        extra_regions.append(
            GeometryIRRegion(
                region_id="shaft",
                kind="Shaft",
                material_key="air",
                motion_group="stationary",
                loops=(bore_lp,),
                area_mm2=math.pi * stator.inner_radius_mm**2,
                medium="air",
                air_role="shaft",
            )
        )

    all_regions = tuple([*rotor_regions, ag_region, *stator_regions, *extra_regions])
    ir = GeometryIR(
        version=GEOMETRY_IR_VERSION,
        topology=topo,
        ipm_topology=sub,
        pole_count=rotor.pole_count,
        slot_count=stator.slot_count,
        regions=all_regions,
        rotor_layout=stator.rotor_layout,
        airgap=ag_spec,
        metadata={
            "builder": "geometry_ir_builders",
            "slot_shape": stator.slot_shape,
            "rotor_angle_deg": float(rotor_angle_deg),
            "winding_layers": stator.layers,
            "stack_length_mm": float(stator.stack_length_mm),
            "airgap_mm": float(r_ag_out - r_ag_in),
            "stator_od_mm": float(2.0 * stator.outer_radius_mm),
            "stator_id_mm": float(2.0 * stator.inner_radius_mm),
            "airgap_stator_side_radius_mm": float(r_stator_ag),
            "airgap_rotor_side_radius_mm": float(r_rotor_ag),
        },
    )
    if stator.layers > 1:
        # The same values the production geometry records; absent for a whole-slot winding.
        ir.metadata["slot_layer_split"] = "tangential" if stator.layer_split_mode == "side_by_side" else "radial"
    if validate:
        report = ir.validation_report()
        if report.issues:
            raise ValueError(f"Composed GeometryIR failed validation: {report.issues}")
    return ir


def _rotate_point(pt: GeometryIRPoint, c: float, s: float) -> GeometryIRPoint:
    return GeometryIRPoint(pt.x_mm * c - pt.y_mm * s, pt.x_mm * s + pt.y_mm * c)


def _rotate_loop(loop: GeometryIRLoop, c: float, s: float) -> GeometryIRLoop:
    segs = tuple(
        GeometryIRSegment(
            kind=seg.kind,
            start=_rotate_point(seg.start, c, s),
            end=_rotate_point(seg.end, c, s),
            center=_rotate_point(seg.center, c, s) if seg.center is not None else None,
            radius_mm=seg.radius_mm,
            sweep_deg=seg.sweep_deg,
            boundary_tag=seg.boundary_tag,
        )
        for seg in loop.segments
    )
    pts = tuple(_rotate_point(p, c, s) for p in loop.points_mm)
    return GeometryIRLoop(loop_id=loop.loop_id, kind=loop.kind, segments=segs, points_mm=pts,
                          boundary_tags=loop.boundary_tags)


def _rotate_region(region: GeometryIRRegion, delta_rad: float) -> GeometryIRRegion:
    c = math.cos(delta_rad)
    s = math.sin(delta_rad)
    loops = tuple(_rotate_loop(lp, c, s) for lp in region.loops)
    mag_xy = region.magnetization_xy
    if mag_xy is not None:
        mag_xy = (mag_xy[0] * c - mag_xy[1] * s, mag_xy[0] * s + mag_xy[1] * c)
    mag_spec = region.magnet_spec
    if mag_spec is not None:
        delta_deg = math.degrees(delta_rad)
        if mag_spec.kind == "uniform" and mag_spec.angle_deg is not None:
            mag_spec = MagnetizationModel.uniform(
                angle_deg=(mag_spec.angle_deg + delta_deg) % 360.0,
                br_t=mag_spec.br_t,
                mu_r=mag_spec.mu_r,
                grade=mag_spec.grade,
                polarity=mag_spec.polarity,
                pole_index=mag_spec.pole_index,
            )
    return GeometryIRRegion(
        region_id=region.region_id,
        kind=region.kind,
        material_key=region.material_key,
        motion_group=region.motion_group,
        loops=loops,
        area_mm2=region.area_mm2,
        source_group=region.source_group,
        magnetization_xy=mag_xy,
        medium=region.medium,
        boundary_tags=region.boundary_tags,
        air_role=region.air_role,
        magnet_spec=mag_spec,
        steel_spec=region.steel_spec,
        winding_spec=region.winding_spec,
    )


def rotate_geometry_ir(ir: GeometryIR, delta_angle_mech_deg: float) -> GeometryIR:
    """Return a copy of ``ir`` with all rotor regions rigidly rotated by ``delta_angle_mech_deg``."""
    if abs(delta_angle_mech_deg) <= 1.0e-12:
        return ir
    rot_rad = math.radians(float(delta_angle_mech_deg))
    c, s = math.cos(rot_rad), math.sin(rot_rad)
    is_outer = ir.rotor_layout == "outer"

    new_regions: list[GeometryIRRegion] = []
    for region in ir.regions:
        if region.motion_group == "rotor":
            new_regions.append(_rotate_region(region, rot_rad))
        elif region.motion_group == "sliding_airgap" and len(region.loops) == 2:
            # Rotate only the rotor-facing loop of the sliding airgap so shared vertices stay aligned
            lp_out, lp_in = region.loops
            if not is_outer:
                lp_in = _rotate_loop(lp_in, c, s)
            else:
                lp_out = _rotate_loop(lp_out, c, s)
            new_regions.append(
                GeometryIRRegion(
                    region_id=region.region_id,
                    kind=region.kind,
                    material_key=region.material_key,
                    motion_group=region.motion_group,
                    loops=(lp_out, lp_in),
                    area_mm2=region.area_mm2,
                    source_group=region.source_group,
                    magnetization_xy=region.magnetization_xy,
                    boundary_tags=region.boundary_tags,
                    medium=region.medium,
                    air_role=region.air_role,
                    magnet_spec=region.magnet_spec,
                    steel_spec=region.steel_spec,
                    winding_spec=region.winding_spec,
                )
            )
        else:
            new_regions.append(region)

    new_meta = dict(ir.metadata)
    new_meta["rotor_angle_deg"] = float(new_meta.get("rotor_angle_deg") or 0.0) + float(delta_angle_mech_deg)
    return GeometryIR(
        version=ir.version,
        topology=ir.topology,
        ipm_topology=ir.ipm_topology,
        pole_count=ir.pole_count,
        slot_count=ir.slot_count,
        regions=tuple(new_regions),
        rotor_layout=ir.rotor_layout,
        airgap=ir.airgap,
        metadata=new_meta,
    )
