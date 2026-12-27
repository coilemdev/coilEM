"""A motor's cross-section for a Benchmark 2.0 report.

The picture is made of the regions coilEM builds for the mesher out of the
motor's fixture, so it shows the geometry the motor's cells are solved on: the
steel of the stator and of the rotor, each coil side by its phase and each
magnet by its polarity. Air is left empty.
"""

from __future__ import annotations

import math

from backend.benchmark_suite import grid
from backend.benchmark_suite.contract import DATA_ROOT, SPEC
from backend.benchmark_suite.references import load_suite

# Degrees of arc in one straight piece of an outline: smooth in a picture a few centimetres across, enlarged several times.
ARC_STEP_DEG = 2.0
STEEL = {"StatorYoke": "stator", "StatorTooth": "stator", "RotorCore": "rotor"}
PHASES = {"A": "phase_a", "B": "phase_b", "C": "phase_c"}
POLES = {"N": "north", "S": "south"}
PARTS = ("stator", "rotor", *PHASES.values(), *POLES.values())
ROTORS = {"inner": "inner rotor", "outer": "outer rotor"}
MAGNETS = {"flat_buried": "flat interior magnets", "v_shape": "V-shape interior magnets"}
SURFACE_MAGNETS = {"arc": "surface magnets", "bread_loaf": "bread-loaf surface magnets", "rectangular": "rectangular surface magnets",
                   "inset_arc": "inset surface magnets"}
SLOTS = {"constant_width_tooth": "teeth of constant width", "parallel_slot": "slots of constant width",
         "round_bottom": "round-bottom slots"}


def _part(region):
    """What a region is drawn as; None for air (the gap, the pockets beside a magnet, the shaft bore)."""

    if region.kind in STEEL:
        return STEEL[region.kind]
    if region.kind == "SlotWinding":
        return PHASES[region.source_group.split(":")[1]]
    if region.kind == "Magnet":
        return POLES[region.source_group.split(":")[1]]
    return None


def _centre(loop):
    """The centroid of the area inside a closed outline."""

    area = at_x = at_y = 0.0
    for (x0, y0), (x1, y1) in zip(loop, loop[1:] + loop[:1]):
        cross = x0 * y1 - x1 * y0
        area, at_x, at_y = area + cross, at_x + (x0 + x1) * cross, at_y + (y0 + y1) * cross
    return at_x / (3 * area), at_y / (3 * area)


def _facts(model, drawn, radius_mm, gap_mm):
    winding = model.winding
    layers = f"{winding.layers} layer{'s' if winding.layers != 1 else ''}"
    span = f", coil span {winding.coil_span} slots" if winding.coil_span else ""
    from backend.geometry_shapes import magnet_shape_id, radially_magnetized

    if drawn.topology == "SPM":
        magnets = SURFACE_MAGNETS[magnet_shape_id(model.rotor)] + (", magnetized radially" if radially_magnetized(model.rotor) else "")
    else:
        magnets = MAGNETS[drawn.ipm_topology]
    slots = SLOTS.get(model.stator.slot_shape)
    return [
        f"{drawn.pole_count} poles, {drawn.slot_count} slots",
        f"{ROTORS[drawn.rotor_layout]}, {magnets}",
        f"{winding.type} winding, {layers}{span}" + (f", {slots}" if slots else ""),
        f"outside diameter {2 * radius_mm:.4g} mm, air gap {gap_mm:.3g} mm, stack {drawn.metadata['stack_length_mm']:.4g} mm",
    ]


def picture(config):
    """The cross-section of one motor's fixture, in millimetres about the shaft axis.

    ``shapes`` are ``{"part", "loops"}``: the part is one of ``PARTS`` and each loop a
    closed outline; a point is inside the shape when an odd number of its loops go
    round it. ``pole_axis_deg`` is the direction of the first pole and
    ``gap_radius_mm`` the middle of the air gap. ``facts`` say in words what the
    picture shows.
    """

    from backend.geometry_ir_motor import build_geometry_ir
    from backend.geometry_ir_tessellation import tessellate_ir_loop
    from backend.models import MotorConfig

    model = MotorConfig.model_validate(config)
    drawn = build_geometry_ir(model)

    def outline(loop):
        return [(round(x, 4), round(y, 4)) for x, y in tessellate_ir_loop(loop, degrees_per_segment=ARC_STEP_DEG)]

    shapes = [{"part": _part(region), "loops": [outline(loop) for loop in region.loops]}
              for region in drawn.regions if _part(region) is not None]
    radius = max(math.hypot(x, y) for shape in shapes for loop in shape["loops"] for x, y in loop)
    gap = next(region for region in drawn.regions if region.kind == "Airgap")
    low, high = sorted(math.hypot(*outline(loop)[0]) for loop in gap.loops)
    clearance = high - low
    if model.rotor.magnet_shape != "arc":
        # The band the rotor turns in is drawn a little short of a flat-backed magnet;
        # the air gap is from the stator to where the magnet comes nearest.
        from backend.geometry_shapes import profile_for

        clearance = abs((low if drawn.rotor_layout == "outer" else high) - profile_for(model).envelope)
    # The first pole: one magnet, or the magnets of a V.
    magnets = [shape["loops"][0] for shape in shapes if shape["part"] in POLES.values()]
    axis_x = axis_y = 0.0
    for loop in magnets[:len(magnets) // drawn.pole_count]:
        x, y = _centre(loop)
        axis_x, axis_y = axis_x + x / math.hypot(x, y), axis_y + y / math.hypot(x, y)
    return {
        "radius_mm": radius,
        "gap_radius_mm": (low + high) / 2,
        "pole_axis_deg": math.degrees(math.atan2(axis_y, axis_x)),
        "pole_count": drawn.pole_count,
        "slot_count": drawn.slot_count,
        "shapes": shapes,
        "facts": _facts(model, drawn, radius, clearance),
    }


def registered(spec=None, root=DATA_ROOT, version=grid.VERSION):
    """The picture of each motor of a benchmark version, from the motor its cells are solved on."""

    spec = load_suite(SPEC) if spec is None else spec
    return {motor: picture(grid.motor_fixture(spec, motor, root)) for motor, *_ in grid.motors(version)}
