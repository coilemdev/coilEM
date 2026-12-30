"""Design file to shared-geometry specs.

``build_shared_geometry_ir`` draws a design with the composable builders in
``geometry_ir_builders`` instead of the per-topology code in ``geometry_ir``.
Non-default shapes always take this path. Default designs take it unless
``COILEM_SHARED_GEOMETRY=0`` keeps the per-topology drawing;
``tools/compare_shared_geometry.py`` checks that the two drawings agree.

The stator and rotor dimensions come from the design and from the drawn
``MotorGeometry`` (so a clamped magnet or a derived radius is the same value
the production geometry uses). The winding table is the production winding
map, not the builders' own generator, so phase, direction and layer match
slot for slot.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, replace

from backend.geometry_drawer import MotorGeometry, compute_geometry
from backend.geometry_ir import GEOMETRY_IR_VERSION, _circle_loop, shaft_material_key, slot_layer_assignments, slot_layer_split
from backend.geometry_ir_builders import (
    LONGEST_CIRCLE_ARC_RAD,
    CoilSideAssignment,
    FlatIpmRotorSpec,
    GenericRotorSpec,
    GenericStatorSpec,
    SingleVIpmRotorSpec,
    SpmRotorSpec,
    VLayerSpec,
    compose_radial_motor_ir,
)
from backend.geometry_ir_motor import (
    GEOMETRY_GRID_DECIMALS,
    GeometryIR,
    GeometryIRRegion,
    enrich_geometry_ir_physics,
    snap_geometry_ir,
)
from backend.geometry_ir_physics import MagnetizationModel, default_magnet_br_and_mur
from backend.geometry_shapes import radially_magnetized
from backend.magnet_temperature import solve_magnet_remanence_t
from backend.models import MotorConfig
from backend.rotor_layout import is_outer_rotor


class SharedGeometryUnsupported(ValueError):
    """The design uses something the shared builders cannot draw yet."""


@dataclass(frozen=True)
class SharedGeometrySpecs:
    stator: GenericStatorSpec
    rotor: GenericRotorSpec
    # Turn that puts the builders' first pole (north, on the +x axis) where the design has it.
    rotor_offset_deg: float
    # Angle of the design's slot 0. The builders put slot 0 on the +x axis and cannot turn the stator.
    stator_offset_deg: float


def _steel(config: MotorConfig, steel_id: str) -> tuple[str, str | None]:
    custom = (getattr(config.materials, "custom_steels", None) or {}).get(steel_id)
    return steel_id, (custom.curve_sha256 if custom is not None else None)


def _winding_table(config: MotorConfig, geom: MotorGeometry) -> tuple[int, str, tuple[CoilSideAssignment, ...]]:
    turns = int(config.winding.turns_per_coil)
    paths = max(1, int(config.winding.parallel_paths))
    split = slot_layer_split(config)
    table: list[CoilSideAssignment] = []
    if split is None:
        for slot in geom.slots:
            table.append(CoilSideAssignment(slot.slot_index, 1, slot.phase, slot.direction, turns, paths, 1.0))
        return 1, "radial", tuple(table)
    for slot in geom.slots:
        sides = slot_layer_assignments(config, slot.slot_index)
        for side in sides:
            table.append(CoilSideAssignment(slot.slot_index, side.layer, side.phase, side.direction, turns, paths,
                                            1.0 / len(sides)))
    return 2, ("radial" if split == "radial" else "side_by_side"), tuple(table)


def stator_spec_from_config(config: MotorConfig, geom: MotorGeometry) -> GenericStatorSpec:
    layers, split_mode, table = _winding_table(config, geom)
    steel_id, steel_sha = _steel(config, config.materials.stator_steel)
    return replace(slot_spec_from_config(config), layers=layers, layer_split_mode=split_mode,
                   winding_table=table, steel_material_id=steel_id, steel_bh_sha256=steel_sha)


# Product slot ids (MotorConfig.stator.slot_shape) and the builder drawing for each.
# The builder's own parallel_tooth and round_bottom keep main's drawings for
# stored specs, so the product's shapes go by different builder names.
PRODUCT_SLOT_BUILDER_NAMES = {
    "parallel_tooth": "tapered",
    "constant_width_tooth": "constant_width_tooth",
    "parallel_slot": "parallel_slot",
    "round_bottom": "rounded_slot",
}


def slot_spec_from_config(config: MotorConfig) -> GenericStatorSpec:
    """Slot dimensions independent of winding assignment and material lookup."""
    shoe = bool(config.stator.tooth_shoe_enabled)
    return GenericStatorSpec(
        rotor_layout="outer" if is_outer_rotor(config) else "inner",
        slot_count=int(config.stator.slot_count),
        outer_radius_mm=config.stator.OD_mm / 2,
        inner_radius_mm=config.stator.ID_mm / 2,
        yoke_thickness_mm=float(config.stator.yoke_thickness_mm),
        tooth_width_mm=float(config.stator.tooth_width_mm),
        slot_shape=PRODUCT_SLOT_BUILDER_NAMES[config.stator.slot_shape],
        slot_width_mm=config.stator.slot_width_mm,
        slot_bottom_radius_mm=config.stator.slot_bottom_radius_mm,
        slot_opening_mm=float(config.stator.slot_opening_mm),
        tooth_shoe_height_mm=float(config.stator.tooth_shoe_height_mm) if shoe else 0.0,
        tooth_shoe_overhang_mm=float(config.stator.tooth_shoe_overhang_mm) if shoe else 0.0,
        turns_per_coil=int(config.winding.turns_per_coil),
        parallel_paths=max(1, int(config.winding.parallel_paths)),
        stack_length_mm=float(config.stator.stack_length_mm),
        hub_bore_air=False,
    )


def _magnet_frame(corners: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], tuple[float, float], float, float]:
    """Centre, width-axis unit vector, width and thickness of a drawn bar.

    geometry_drawer._oriented_rectangle_corners starts along the designed
    width. Reversing the winding for a flat bar preserves that edge pair.
    This also holds for square bars and V legs shortened to fit the rotor.
    """
    cx = sum(p[0] for p in corners) / len(corners)
    cy = sum(p[1] for p in corners) / len(corners)
    edges = [(corners[(i + 1) % 4][0] - corners[i][0], corners[(i + 1) % 4][1] - corners[i][1]) for i in range(4)]
    lengths = [math.hypot(*e) for e in edges]
    width = 0.5 * (lengths[0] + lengths[2])
    thickness = 0.5 * (lengths[1] + lengths[3])
    ux, uy = edges[0][0] / lengths[0], edges[0][1] / lengths[0]
    return (cx, cy), (ux, uy), width, thickness


def _extent_along(points, origin, axis) -> tuple[float, float]:
    values = [(p[0] - origin[0]) * axis[0] + (p[1] - origin[1]) * axis[1] for p in points]
    return min(values), max(values)


def _rotor_offset_deg(first_pole_angle_rad: float, first_polarity: str, pole_count: int) -> float:
    offset = math.degrees(first_pole_angle_rad)
    if first_polarity != "N":
        offset -= 360.0 / pole_count
    return offset


def rotor_spec_from_config(config: MotorConfig, geom: MotorGeometry) -> tuple[GenericRotorSpec, float]:
    if getattr(config, "geometry_reference", None):
        raise SharedGeometryUnsupported("An imported reference geometry keeps its own drawing")
    poles = int(config.rotor.pole_count)
    pole_pitch = 2.0 * math.pi / poles
    steel_id, steel_sha = _steel(config, config.materials.rotor_steel)
    # The one remanence the solve uses; mu_r stays the catalogue value.
    magnet = dict(magnet_grade=str(config.materials.magnet_grade), br_t=solve_magnet_remanence_t(config),
                  steel_material_id=steel_id, steel_bh_sha256=steel_sha)
    first = geom.magnets[0]

    if str(config.topology).upper() == "SPM":
        if config.rotor.magnet_shape != "arc":
            r = config.rotor
            outer = is_outer_rotor(config)
            return SpmRotorSpec(
                pole_count=poles, rotor_layout=config.rotor_layout,
                outer_radius_mm=r.OD_mm / 2 + (0 if outer else r.magnet_thickness_mm),
                inner_radius_mm=r.ID_mm / 2 - r.magnet_thickness_mm if outer else geom.shaft_r,
                magnet_thickness_mm=r.magnet_thickness_mm, magnet_width_mm=r.magnet_width_mm,
                magnet_shape=r.magnet_shape, magnet_edge_thickness_mm=r.magnet_edge_thickness_mm,
                magnet_seat=r.magnet_seat, **magnet,
            ), _rotor_offset_deg(first.center_angle_rad, first.polarity, poles)
        if any(m.shape != "arc_rect" for m in geom.magnets):
            raise SharedGeometryUnsupported(f"Surface magnet shape {first.shape!r}")
        r_in = min(m.inner_radius_mm for m in geom.magnets)
        r_out = max(m.outer_radius_mm for m in geom.magnets)
        arc_ratio = min(1.0, 2.0 * first.half_width_rad / pole_pitch)
        offset = _rotor_offset_deg(first.center_angle_rad, first.polarity, poles)
        if is_outer_rotor(config):
            return SpmRotorSpec(pole_count=poles, rotor_layout="outer", outer_radius_mm=float(geom.rotor_OD_r),
                                inner_radius_mm=float(r_in), magnet_thickness_mm=float(r_out - r_in),
                                pole_arc_ratio=arc_ratio, magnetization_kind=config.rotor.magnetization, **magnet), offset
        return SpmRotorSpec(pole_count=poles, rotor_layout="inner", outer_radius_mm=float(r_out),
                            inner_radius_mm=float(geom.shaft_r), magnet_thickness_mm=float(r_out - r_in),
                            pole_arc_ratio=arc_ratio, magnetization_kind=config.rotor.magnetization,
                            magnet_mounting=config.rotor.magnet_mounting, **magnet), offset

    if is_outer_rotor(config):
        raise SharedGeometryUnsupported("Buried magnets in an outer rotor")
    topology = str(config.rotor.ipm_topology)
    if any(m.corners_mm is None or len(m.corners_mm) != 4 for m in geom.magnets):
        raise SharedGeometryUnsupported("Buried magnets that are not straight four-corner slabs")

    def clearance(magnet, centre, axis, length) -> float:
        """Margin between the magnet and its pocket; the design file uses one value on all four sides."""
        if not magnet.pocket_corners_mm:
            return 0.0
        lo, hi = _extent_along(magnet.pocket_corners_mm, centre, axis)
        return max(0.0, 0.5 * ((hi - lo) - length))

    if geom.rotor_air_pockets:
        raise SharedGeometryUnsupported("A pocket shared by several magnets")

    if topology == "flat_buried":
        if len(geom.magnets) != poles:
            raise SharedGeometryUnsupported("Flat buried rotor without one magnet per pole")
        centre, axis, width, thickness = _magnet_frame(first.corners_mm)
        offset = _rotor_offset_deg(math.atan2(centre[1], centre[0]), first.polarity, poles)
        return FlatIpmRotorSpec(pole_count=poles, outer_radius_mm=float(geom.rotor_OD_r),
                                shaft_radius_mm=float(geom.shaft_r), magnet_width_mm=float(width),
                                magnet_thickness_mm=float(thickness),
                                magnet_center_radius_mm=float(math.hypot(*centre)),
                                pocket_extension_mm=0.0,
                                pocket_clearance_mm=float(clearance(first, centre, axis, width)), **magnet), offset

    if topology == "v_shape":
        pair = [m for m in geom.magnets if m.pole_index == first.pole_index]
        if len(pair) != 2 or len(geom.magnets) != 2 * poles:
            raise SharedGeometryUnsupported("V rotor without two magnets per pole")
        (c0, u0, len0, thick0), (c1, _u1, _len1, _thick1) = (_magnet_frame(m.corners_mm) for m in pair)
        axis_angle = math.atan2(c0[1] + c1[1], c0[0] + c1[0])
        d_axis = (math.cos(axis_angle), math.sin(axis_angle))
        q_axis = (-d_axis[1], d_axis[0])
        # Each leg makes half the included angle with the d-axis.
        half_v = math.degrees(math.acos(min(1.0, abs(u0[0] * d_axis[0] + u0[1] * d_axis[1]))))
        radial_centre = c0[0] * d_axis[0] + c0[1] * d_axis[1]
        leg_offset = abs(c0[0] * q_axis[0] + c0[1] * q_axis[1])
        layer = VLayerSpec(
            magnet_width_mm=float(len0), magnet_thickness_mm=float(thick0), v_angle_deg=float(2.0 * half_v),
            radial_center_mm=float(radial_centre), center_post_mm=1.0, pocket_inner_mm=0.0, pocket_outer_mm=0.0,
            pocket_clearance_mm=float(clearance(pair[0], c0, u0, len0)), leg_offset_mm=float(leg_offset),
        )
        offset = _rotor_offset_deg(axis_angle, first.polarity, poles)
        return SingleVIpmRotorSpec(pole_count=poles, outer_radius_mm=float(geom.rotor_OD_r),
                                   shaft_radius_mm=float(geom.shaft_r), layer=layer, **magnet), offset

    raise SharedGeometryUnsupported(f"IPM rotor type {topology!r}")


def shared_geometry_specs(config: MotorConfig, *, geom: MotorGeometry | None = None) -> SharedGeometrySpecs:
    geom = geom if geom is not None else compute_geometry(config)
    rotor, rotor_offset = rotor_spec_from_config(config, geom)
    stator = stator_spec_from_config(config, geom)
    return SharedGeometrySpecs(stator=stator, rotor=rotor, rotor_offset_deg=rotor_offset,
                               stator_offset_deg=math.degrees(geom.slots[0].center_angle_rad))


def _tagged(loop, tag: str):
    return replace(loop, boundary_tags=(tag,), segments=tuple(replace(seg, boundary_tag=tag) for seg in loop.segments))


def _reversed_segment(seg):
    return replace(seg, start=seg.end, end=seg.start, sweep_deg=None if seg.sweep_deg is None else -seg.sweep_deg)


def _started_like(loop, first: tuple[float, float], second: tuple[float, float]):
    """The same outline, begun at the corner nearest ``first`` and heading for ``second``.

    The mesher numbers points and curves in outline order, so the product's order is part of its mesh.
    """
    segments = list(loop.segments)
    start = min(range(len(segments)), key=lambda i: math.dist((segments[i].start.x_mm, segments[i].start.y_mm), first))
    forward = segments[start:] + segments[:start]
    backward = [_reversed_segment(seg) for seg in reversed(segments[:start])] + \
        [_reversed_segment(seg) for seg in reversed(segments[start:])]
    heading = min((forward, backward), key=lambda c: math.dist((c[0].end.x_mm, c[0].end.y_mm), second))
    return replace(loop, segments=tuple(heading), points_mm=tuple(seg.start for seg in heading))


def _started_at_lowest_angle(loop):
    """A ring of arcs about the origin, begun at its first break counter-clockwise from the x axis.

    The product lists the breaks of a surface-magnet rotor outline by angle, so the
    outline's first point changes as the rotor turns.
    """
    segments = list(loop.segments)
    ring = len(segments) > 4 and all(
        seg.kind == "arc" and seg.center is not None and abs(seg.center.x_mm) + abs(seg.center.y_mm) < 1.0e-12
        for seg in segments
    )
    if not ring:
        return loop

    def angle(seg) -> float:
        value = math.atan2(seg.start.y_mm, seg.start.x_mm) % (2.0 * math.pi)
        return 0.0 if value > 2.0 * math.pi - 1.0e-9 else value

    start = min(range(len(segments)), key=lambda i: angle(segments[i]))
    turned = segments[start:] + segments[:start]
    return replace(loop, segments=tuple(turned), points_mm=tuple(seg.start for seg in turned))


def _started_on_outer_arc(loop):
    """The same outline, begun with its largest arc about the origin and turning counter-clockwise along it."""
    arcs = [seg for seg in loop.segments if seg.kind == "arc" and seg.radius_mm]
    outer = max(arcs, key=lambda seg: seg.radius_mm)
    ends = sorted(((outer.start.x_mm, outer.start.y_mm), (outer.end.x_mm, outer.end.y_mm)),
                  key=lambda pt: 0 if (outer.sweep_deg or 0.0) > 0 else 1)
    first, second = (ends[0], ends[1]) if (outer.sweep_deg or 0.0) > 0 else \
        ((outer.end.x_mm, outer.end.y_mm), (outer.start.x_mm, outer.start.y_mm))
    return _started_like(loop, first, second)


def _unturned_circle(loop, corners=()):
    """A plain circle as the product draws it: its four quarter arcs start on the x axis whatever the rotor angle.

    A circle with one of the magnet ``corners`` on it is not plain, even when it has four quarters:
    four magnets that touch divide the rotor surface so, and have to keep sharing its points.
    """
    segments = loop.segments
    if any(math.dist((point.x_mm, point.y_mm), corner) < 1.0e-6 for point in loop.points_mm for corner in corners):
        return loop
    plain = len(segments) == 4 and all(
        seg.kind == "arc" and seg.center is not None and abs(seg.center.x_mm) + abs(seg.center.y_mm) < 1.0e-12
        and seg.sweep_deg is not None and abs(abs(seg.sweep_deg) - 90.0) < 1.0e-9 for seg in segments
    )
    if not plain:
        return loop
    tag = loop.boundary_tags[0] if loop.boundary_tags else None
    return _circle_loop(loop.loop_id, float(segments[0].radius_mm), tag)


def _with_shared_corners(ir: GeometryIR) -> GeometryIR:
    """Give long arcs the corners that other outlines have on them.

    The builders divide a circle's arcs above ``LONGEST_CIRCLE_ARC_RAD`` but draw a magnet's
    side as one arc. A magnet wider than that (a two-pole rotor's) then had one curve where the
    rotor core and the air gap had two, the parts shared no nodes along it, and the mesh was
    open there. Outlines without such an arc are returned as they are.
    """

    def about_origin(seg) -> bool:
        return seg.kind == "arc" and seg.center is not None and math.hypot(seg.center.x_mm, seg.center.y_mm) < 1.0e-9

    def is_long(seg) -> bool:
        # At exactly 117 degrees the circle's angle difference can round up
        # while the part's sweep rounds down. Look for actual corners on either
        # side of that boundary. A part with no interior corner stays intact.
        return about_origin(seg) and abs(math.radians(seg.sweep_deg or 0.0)) >= LONGEST_CIRCLE_ARC_RAD - 1.0e-9

    loops = [loop for region in ir.regions for loop in region.loops]
    if not any(is_long(seg) for loop in loops for seg in loop.segments):
        return ir
    corners = [seg.start for loop in loops for seg in loop.segments]

    def divided(seg) -> list:
        if not is_long(seg):
            return [seg]
        sweep = math.radians(seg.sweep_deg)
        turn = 1.0 if sweep > 0.0 else -1.0
        first = math.atan2(seg.start.y_mm, seg.start.x_mm)
        inside: dict[float, object] = {}
        for point in corners:
            if abs(math.hypot(point.x_mm, point.y_mm) - seg.radius_mm) > 1.0e-6:
                continue
            along = (turn * (math.atan2(point.y_mm, point.x_mm) - first)) % (2.0 * math.pi)
            if 1.0e-7 < along < abs(sweep) - 1.0e-7 and all(abs(along - other) > 1.0e-7 for other in inside):
                inside[along] = point
        stops = [(0.0, seg.start), *sorted(inside.items(), key=lambda stop: stop[0]), (abs(sweep), seg.end)]
        return [replace(seg, start=p0, end=p1, sweep_deg=turn * math.degrees(a1 - a0))
                for (a0, p0), (a1, p1) in zip(stops, stops[1:])]

    def shared(loop):
        if not any(is_long(seg) for seg in loop.segments):
            return loop
        segments = tuple(piece for seg in loop.segments for piece in divided(seg))
        return replace(loop, segments=segments, points_mm=tuple(seg.start for seg in segments))

    return replace(ir, regions=tuple(replace(region, loops=tuple(shared(loop) for loop in region.loops)) for region in ir.regions))


def _region_centre(region: GeometryIRRegion) -> tuple[float, float]:
    points = [(seg.start.x_mm, seg.start.y_mm) for seg in region.loops[0].segments]
    arcs = [seg for seg in region.loops[0].segments if seg.kind == "arc" and seg.center is not None]
    if len(points) == 4 and len(arcs) == 2:
        # An arc band: the middle of its mean radius and mean angle.
        radius = 0.5 * (arcs[0].radius_mm + arcs[1].radius_mm)
        x, y = (sum(p[0] for p in points), sum(p[1] for p in points))
        angle = math.atan2(y, x)
        return radius * math.cos(angle), radius * math.sin(angle)
    return sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)


def _magnet_centre(magnet) -> tuple[float, float]:
    if magnet.corners_mm:
        return (sum(p[0] for p in magnet.corners_mm) / len(magnet.corners_mm),
                sum(p[1] for p in magnet.corners_mm) / len(magnet.corners_mm))
    radius = 0.5 * (magnet.inner_radius_mm + magnet.outer_radius_mm)
    return radius * math.cos(magnet.center_angle_rad), radius * math.sin(magnet.center_angle_rad)


def _nearest(point: tuple[float, float], candidates: list[tuple[float, float]]) -> int:
    return min(range(len(candidates)), key=lambda i: math.dist(point, candidates[i]))


def _product_metadata(config: MotorConfig, geom: MotorGeometry, drawn: GeometryIR) -> dict:
    """The metadata the product's own drawing carries, which the mesher and results read."""
    layer_split = slot_layer_split(config)
    metadata: dict = {
        "stator_od_mm": float(config.stator.OD_mm),
        "stator_id_mm": float(config.stator.ID_mm),
        "rotor_od_mm": float(config.rotor.OD_mm),
        "airgap_mm": float(geom.airgap_mm),
        "stack_length_mm": float(config.stator.stack_length_mm),
    }
    if is_outer_rotor(config):
        bottom_r = float(geom.slots[0].inner_radius_mm)
        gap_r = float(geom.stator_OD_r)
        shoe = bool(config.stator.tooth_shoe_enabled)
        shoulder_r = max(gap_r - config.stator.tooth_shoe_height_mm, bottom_r + 1e-6) if shoe else gap_r
        metadata.update({
            "rotor_id_mm": float(config.rotor.ID_mm),
            "winding_type": config.winding.type,
            "winding_layers": int(config.winding.layers),
            "slot_layer_split": layer_split,
            "radial_layout": "outer_rotor",
            "outer_radius_mm": float(geom.rotor_OD_r),
            "airgap_stator_side_radius_mm": gap_r,
            "airgap_rotor_side_radius_mm": float(min(m.inner_radius_mm for m in geom.magnets)),
            "tooth_sample_radius_mm": 0.5 * (bottom_r + shoulder_r),
            "yoke_sample_radius_mm": 0.5 * (float(geom.stator_ID_r) + bottom_r),
        })
        return metadata
    metadata["rotor_id_mm"] = float(config.rotor.ID_mm) if config.rotor.ID_mm is not None else None
    metadata["pocket_clearance_mm"] = float(getattr(config.rotor, "pocket_clearance_mm", 0.0) or 0.0)
    if layer_split is not None:
        metadata["winding_type"] = str(config.winding.type)
        metadata["winding_layers"] = int(config.winding.layers)
        metadata["slot_layer_split"] = layer_split
        if config.winding.type == "distributed" and config.winding.coil_span is not None:
            metadata["coil_span_slots"] = int(config.winding.coil_span)
    return metadata


def as_product_ir(drawn: GeometryIR, config: MotorConfig, geom: MotorGeometry, *, on_grid: bool = True) -> GeometryIR:
    """Give a builder drawing the names, tags, order and metadata of the product's own drawing.

    The mesher, the sector cut, the previews and the results read regions by these
    names and tags, so a builder drawing has to speak the same vocabulary before it
    can stand in for the product's. The typed winding, magnet and steel data is then
    attached by the same step the product uses.

    ``on_grid=False`` leaves the coordinates as the builders computed them (see
    ``build_geometry_ir``).
    """
    outer = is_outer_rotor(config)
    # The product draws an outer rotor's shoed teeth and slots from the air gap inwards.
    from_gap = outer and bool(config.stator.tooth_shoe_enabled)
    stator_steel = f"steel:stator:{config.materials.stator_steel}"
    rotor_steel = f"steel:rotor:{config.materials.rotor_steel}"
    magnet_centres = [_magnet_centre(m) for m in geom.magnets]
    by_angle = sorted(range(len(geom.magnets)), key=lambda i: geom.magnets[i].center_angle_rad % (2 * math.pi))
    gap_centres = []
    for position, index in enumerate(by_angle):
        a0 = geom.magnets[index].center_angle_rad % (2 * math.pi)
        a1 = geom.magnets[by_angle[(position + 1) % len(by_angle)]].center_angle_rad % (2 * math.pi)
        if a1 <= a0:
            a1 += 2 * math.pi
        radius = math.hypot(*magnet_centres[index])
        gap_centres.append((radius * math.cos(0.5 * (a0 + a1)), radius * math.sin(0.5 * (a0 + a1))))

    def plain(region: GeometryIRRegion, **changes) -> GeometryIRRegion:
        cleared = dict(medium=None, air_role=None, steel_spec=None, winding_spec=None, magnet_spec=None)
        return replace(region, **(cleared | changes))

    def radial_field(direction, centre, polarity: str, index: int) -> MagnetizationModel | None:
        """The radial field of magnet ``index``, or None for one direction per magnet.

        ``direction`` is the builders' direction at the middle of the magnet. Whether it
        points away from the axis or towards it is the sign of the radial field.
        """
        if not radially_magnetized(config.rotor):
            return None
        grade = str(config.materials.magnet_grade)
        outward = direction[0] * centre[0] + direction[1] * centre[1] > 0.0
        # The same remanence and permeability the one-direction magnet is given (enrich_geometry_ir_physics).
        return MagnetizationModel.radial(sign=1 if outward else -1, br_t=solve_magnet_remanence_t(config),
                                         mu_r=default_magnet_br_and_mur(f"magnet:{grade}")[2], grade=grade,
                                         polarity=polarity, pole_index=index)

    def single(region: GeometryIRRegion, region_id: str):
        return (replace(region.loops[0], loop_id=f"{region_id}_boundary"), *region.loops[1:])

    stator: list[GeometryIRRegion] = []
    teeth: list[GeometryIRRegion] = []
    coils: list[GeometryIRRegion] = []
    airgap: list[GeometryIRRegion] = []
    core: list[GeometryIRRegion] = []
    seats: list[GeometryIRRegion] = []
    gaps: dict[int, GeometryIRRegion] = {}
    pockets: dict[int, GeometryIRRegion] = {}
    magnets: dict[int, GeometryIRRegion] = {}
    corners = [(point.x_mm, point.y_mm) for region in drawn.regions if region.kind == "Magnet"
               for loop in region.loops for point in loop.points_mm]
    for region in drawn.regions:
        kind = region.kind
        if kind == "StatorYoke":
            stator.append(plain(region, material_key=stator_steel))
        elif kind == "StatorTooth":
            if from_gap:
                region = replace(region, loops=(_started_on_outer_arc(region.loops[0]),))
            teeth.append(plain(region, material_key=stator_steel, loops=single(region, region.region_id)))
        elif kind == "SlotWinding":
            if from_gap:
                region = replace(region, loops=(_started_on_outer_arc(region.loops[0]),))
            coils.append(plain(region, material_key=f"conductor:{config.materials.conductor}",
                               loops=single(region, region.region_id)))
        elif kind == "Airgap":
            loops = tuple(_tagged(loop, loop.loop_id) for loop in region.loops)
            airgap.append(plain(region, boundary_tags=("airgap_inner", "airgap_outer"), loops=loops))
        elif kind == "RotorCore":
            region = replace(region, loops=tuple(_started_at_lowest_angle(_unturned_circle(loop, corners)) for loop in region.loops))
            if outer:
                core.append(plain(region, material_key=rotor_steel))
            else:
                loops = (_tagged(region.loops[0], "rotor_od"), _tagged(region.loops[1], "shaft"), *region.loops[2:])
                core.append(plain(region, material_key=rotor_steel, boundary_tags=("rotor_od",), loops=loops))
        elif kind == "Shaft":
            region = replace(region, loops=tuple(_unturned_circle(loop) for loop in region.loops))
            core.append(plain(region, material_key=shaft_material_key(config), boundary_tags=("shaft",),
                              loops=(_tagged(region.loops[0], "shaft"),)))
        elif kind == "Magnet":
            index = _nearest(_region_centre(region), magnet_centres)
            polarity = geom.magnets[index].polarity
            direction = tuple(0.0 if abs(v) < 1.0e-15 else float(v) for v in region.magnetization_xy)
            if config.rotor.magnet_shape == "arc" and not geom.magnets[index].corners_mm:
                region = replace(region, loops=(_started_on_outer_arc(region.loops[0]),))
            magnets[index] = plain(region, region_id=f"magnet_{index}", source_group=f"pm:{polarity}:magnet{index}",
                                   magnetization_xy=direction,
                                   magnet_spec=radial_field(direction, _region_centre(region), polarity, index),
                                   material_key=f"magnet:{config.materials.magnet_grade}", boundary_tags=("magnet",),
                                   loops=single(region, f"magnet_{index}"))
        elif kind == "MagnetPocketAir" and config.rotor.magnet_shape != "arc":
            # The air around a block spans a whole pole. Seat wedges are
            # distinct connected components, never holes in the magnet.
            index = int(region.region_id.rsplit("_", 1)[1]) if region.region_id.startswith("interpole") else None
            if index is None:
                name = "magnet_pocket_air_" + region.region_id
                seats.append(plain(region, region_id=name, boundary_tags=("magnet_pocket_air",), loops=single(region, name)))
            else:
                name = f"spm_inter_pole_air_{index}"
                gaps[index] = plain(region, region_id=name, boundary_tags=("spm_inter_pole_air",), loops=single(region, name))
        elif kind == "MagnetPocketAir" and len(region.loops) == 1:
            index = _nearest(_region_centre(region), gap_centres)
            region = replace(region, loops=(_started_on_outer_arc(region.loops[0]),))
            gaps[index] = plain(region, region_id=f"spm_inter_pole_air_{index}", boundary_tags=("spm_inter_pole_air",),
                                loops=single(region, f"spm_inter_pole_air_{index}"))
        elif kind == "MagnetPocketAir":
            index = _nearest(_region_centre(replace(region, loops=region.loops[1:])), magnet_centres)
            pockets[index] = plain(region, region_id=f"magnet_pocket_air_{index}", boundary_tags=("magnet_pocket_air",))
        else:
            raise SharedGeometryUnsupported(f"Region kind {kind!r} has no product name")
    if len(magnets) != len(geom.magnets) or (pockets and len(pockets) != len(magnets)):
        raise SharedGeometryUnsupported("Magnets of the two drawings do not pair up")
    # Buried magnets and their pockets: begin each outline where the product's drawing does.
    cutouts = []
    for index, magnet in enumerate(geom.magnets):
        if not magnet.corners_mm:
            continue
        region = magnets[index]
        magnet_loop = _started_like(region.loops[0], magnet.corners_mm[0], magnet.corners_mm[1])
        magnets[index] = replace(region, loops=(magnet_loop,))
        cutout = magnet_loop
        if index in pockets and magnet.pocket_corners_mm:
            outline = _started_like(pockets[index].loops[0], magnet.pocket_corners_mm[0], magnet.pocket_corners_mm[1])
            outline = replace(outline, loop_id=f"magnet_pocket_air_{index}_outer")
            pockets[index] = replace(pockets[index], loops=(outline, magnet_loop))
            cutout = outline
        cutouts.append(replace(cutout, loop_id=f"rotor_pocket_cutout_{index}"))
    if cutouts and not outer:
        core = [replace(r, loops=(*r.loops[:2], *cutouts)) if r.kind == "RotorCore" else r for r in core]

    def slot_key(region: GeometryIRRegion) -> tuple[int, int]:
        parts = (region.source_group or "").split(":")
        slot = int(parts[3][4:])
        return slot, int(parts[4][5:]) if len(parts) > 4 else 1

    teeth.sort(key=lambda r: int(r.region_id.rsplit("_", 1)[1]))
    coils.sort(key=slot_key)
    rotor_parts: list[GeometryIRRegion] = [gaps[i] for i in sorted(gaps)]
    rotor_parts.extend(seats)
    for index in sorted(magnets):
        if index in pockets:
            rotor_parts.append(pockets[index])
        rotor_parts.append(magnets[index])
    ordered = [*stator, *teeth, *coils, *airgap, *rotor_parts, *core] if outer else \
              [*stator, *teeth, *coils, *airgap, *core, *rotor_parts]
    product = GeometryIR(
        version=GEOMETRY_IR_VERSION,
        topology="SPM" if outer else str(config.topology),
        ipm_topology=None if outer else getattr(config.rotor, "ipm_topology", None),
        pole_count=config.rotor.pole_count,
        slot_count=config.stator.slot_count,
        regions=tuple(ordered),
        metadata=_product_metadata(config, geom, drawn),
        rotor_layout=drawn.rotor_layout,
    )
    product = _with_shared_corners(product)
    return enrich_geometry_ir_physics(snap_geometry_ir(product) if on_grid else product, config=config)


def build_shared_geometry_ir(config: MotorConfig, *, geom: MotorGeometry | None = None,
                             rotor_angle_deg: float = 0.0) -> GeometryIR:
    """The design drawn by the shared builders, in the builders' stator frame (slot 0 on +x).

    The rotor is turned so that it sits relative to the stator as in the design.
    """
    specs = shared_geometry_specs(config, geom=geom)
    relative = specs.rotor_offset_deg - specs.stator_offset_deg + float(rotor_angle_deg)
    return compose_radial_motor_ir(specs.stator, specs.rotor, rotor_angle_deg=relative)


def build_product_geometry_ir(config: MotorConfig, *, geom: MotorGeometry | None = None, on_grid: bool = True) -> GeometryIR:
    """The design drawn by the shared builders, ready to stand in for the product's own drawing.

    ``geom`` carries the rotor position, as it does for the product's drawing.
    ``on_grid=False`` leaves the coordinates off the grid (see ``build_geometry_ir``).
    """
    geom = geom if geom is not None else compute_geometry(config)
    if abs(geom.slots[0].center_angle_rad) > 1.0e-12:
        raise SharedGeometryUnsupported("A stator whose first slot is not on the x axis")
    return as_product_ir(build_shared_geometry_ir(config, geom=geom), config, geom, on_grid=on_grid)


SHARED_GEOMETRY_ENV = "COILEM_SHARED_GEOMETRY"


def shared_geometry_enabled() -> bool:
    """On unless COILEM_SHARED_GEOMETRY is set to 0: the shared builders draw every design they can.

    0 (or false, off) keeps the product's own drawing off the coordinate grid, the
    drawing of 0.6.0 and earlier. It stays as the fallback for this release.
    """
    return os.environ.get(SHARED_GEOMETRY_ENV, "").strip().lower() not in ("0", "false", "off")


GEOMETRY_GRID_ENV = "COILEM_GEOMETRY_GRID"


def geometry_grid_enabled() -> bool:
    """Whether the product's own drawing is put on the coordinate grid.

    Always with the shared builders on, so a design they refuse (an imported or
    HoleM50 rotor) is on the grid too. COILEM_GEOMETRY_GRID=1 asks for it with
    the builders off: the like-for-like baseline for the builders.
    """
    return shared_geometry_enabled() or os.environ.get(GEOMETRY_GRID_ENV, "").strip().lower() in ("1", "true", "on")


def draws_with_shared_builders(config: MotorConfig) -> bool:
    """Whether build_geometry_ir draws this design with the shared builders.

    New shapes, inset magnets, radial magnets and Triangle stators always use them. The default
    arc magnet and tapered tooth use them unless COILEM_SHARED_GEOMETRY=0, and
    then only for rotors the builders can draw. Solve results record the answer,
    so a change of drawing is visible even where the outline looks the same.
    """
    if config.rotor.magnet_shape != "arc" or config.stator.slot_shape != "parallel_tooth":
        return True
    if config.rotor.magnet_mounting == "inset" or radially_magnetized(config.rotor):
        return True
    if config.solve_params is not None and config.solve_params.mesher == "triangle":
        return True
    if not shared_geometry_enabled():
        return False
    try:
        rotor_spec_from_config(config, compute_geometry(config))
    except SharedGeometryUnsupported:
        return False
    return True


def geometry_drawing_setting() -> dict[str, object]:
    """How outlines are drawn in this process, as recorded with meshes and samples.

    Empty for the product's own drawing off the grid (COILEM_SHARED_GEOMETRY=0):
    every mesh made by 0.6.0 and earlier was drawn that way, so those keep their
    keys. The default drawing, the shared builders on the grid, names itself.
    """
    if shared_geometry_enabled():
        return {"builders": "shared", "grid_decimals": GEOMETRY_GRID_DECIMALS}
    if geometry_grid_enabled():
        return {"builders": "product", "grid_decimals": GEOMETRY_GRID_DECIMALS}
    return {}
