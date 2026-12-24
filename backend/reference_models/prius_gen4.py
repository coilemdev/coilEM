"""Lower the published fourth-generation Prius traction-motor drawing to the shared geometry IR.

Source: Gierczynski, Jakubowski, Kupiec, Seredynski, Jaworski and Grzesiak,
"Modeling of the Fourth-Generation Toyota Prius Traction Machine as the Reference
for Future Designs", Energies 2024, 17(19), 4796, https://doi.org/10.3390/en17194796,
licensed CC BY 4.0. prius_gen4_energies_2024.json holds one pole of the
supplement's drawing (File S3) traced into closed regions, and the steel's B-H
points (File S1); tools/export_prius_gen4_reference.py writes it and records
what the tracing changed.

The drawing has a tooth centre on +x and the pole's axis at 22.5 degrees. The
generic pipeline expects slot k centred at 7.5k degrees and the north pole 0 on
+x at rotor angle zero, so the stator is turned -3.75 degrees and the rotor
-22.5 degrees. The paper's winding (eight conductors in each slot, all of one
phase; A in slots 1, 2, 7, 8, ..., C in 3, 4, ..., B in 5, 6, ...; span 1 to 7;
all in series) is then the generic 48-slot, 8-pole single-layer distributed map,
so the ordinary winding, current and flux-linkage code applies unchanged. The
paper counts its phases the other way round the bore, which on this
mirror-symmetric machine is the other direction of rotation.

What is not the drawing: one outline around the eight conductors of a slot
carries the slot's eight turns, and the shaft is air (the paper's model has a
steel shaft; the rotor yoke outside it carries the flux).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from backend.geometry_ir import GeometryIR, GeometryIRLoop, GeometryIRPoint, GeometryIRRegion, GeometryIRSegment
from backend.geometry_ir_motor import drawing_magnet_issues

REFERENCE = "prius_gen4_energies_2024"
ASSET_SHA256 = "69f1e3f543be5bf571223560c0f0f63e57287041ce287a879bedd3b5cfbd2fef"
MAGNET_GRADE = "Prius_Gen4_N40"

POLES = 8
SLOTS = 48
POLE_PITCH_DEG = 360.0 / POLES
SLOTS_PER_POLE = SLOTS // POLES
STATOR_TURN_DEG = -3.75
ROTOR_TURN_DEG = -22.5

# The paper's Motor-CAD model (File S4) stacks both laminations to 97 %.
STACKING_FACTOR = 0.97
# The paper fits Br = 1.2843 T to its back-EMF test at 20 C and 1.2534 T to its torque
# tests, which with its -0.12 %/K puts the magnets at 40 C there. Its flux-linkage maps
# (File S5) hold the 20 C magnet flux at zero current, 75.15 mWb; its Motor-CAD output
# for the torque tests (File S9) holds the 40 C one, 72.67 mWb.
MAGNET_TEMPERATURES_C = (20, 40)
BR_PER_K = -0.0012
# One hairpin conductor of the drawing, and the round wire of the same area that stands for it.
CONDUCTOR_AREA_MM2 = 7.315663
WIRE_DIAMETER_MM = 3.052
PAPER_PHASE_RESISTANCE_OHM = 0.0436
# The paper's peak-torque point. At these axis currents its model gives 173.4 N·m with the
# magnets at 20 C (File S5) and 171.8 N·m with them at 40 C (File S9), both before losses.
PEAK_TORQUE_ID_A = -202.7
PEAK_TORQUE_IQ_A = 146.3
PEAK_TORQUE_CURRENT_A = round(math.hypot(PEAK_TORQUE_ID_A, PEAK_TORQUE_IQ_A), 1)
PEAK_TORQUE_GAMMA_DEG = round(math.degrees(math.atan2(-PEAK_TORQUE_ID_A, PEAK_TORQUE_IQ_A)), 2)
# Mesh level -> (scale on the base element size; fine patch round the magnet and pocket outlines as
# size, radius, transition in mm). Every pocket of the drawing is filleted, so its outline points lie
# all the way round it and the patch a V-shape rotor gets at its corners (0.15 mm) would cover each
# pocket whole and make the mesh needlessly large. These levels refine the outlines step by step.
# Coarse keeps a patch: without one the surface notches lose their shape when Corner refinement is on.
MESH_LEVELS = {
    "coarse": (1.0, (1.0, 1.5, 2.0)),
    "normal": (1.0, (0.6, 1.5, 2.0)),
    "fine": (1.0, (0.3, 1.5, 2.0)),
    "very_fine": (1.4, (0.3, 1.5, 2.0)),
}


@lru_cache(maxsize=1)
def source():
    raw = Path(__file__).with_name(f"{REFERENCE}.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != ASSET_SHA256:
        raise ValueError("The Prius Gen 4 source asset changed; create and audit a new reference version")
    return json.loads(raw)


def geometry_asset_sha256():
    return ASSET_SHA256


@lru_cache(maxsize=1)
def fixture():
    return json.loads(Path(__file__).with_name(f"{REFERENCE}_config.json").read_text(encoding="utf-8"))


def case_config():
    return copy.deepcopy(fixture())


def check_config(config):
    expected = fixture()
    if config.topology != "IPM" or config.rotor_layout != "inner":
        raise ValueError("The Prius Gen 4 reference is an inner-rotor IPM motor")
    for section in ("stator", "rotor", "winding", "materials"):
        actual = getattr(config, section).model_dump(mode="json")
        if any(actual.get(k) != v for k, v in expected[section].items()):
            raise ValueError(f"The Prius Gen 4 reference has a fixed {section}; load another design to edit its model")
    if config.solve_params is None:
        raise ValueError("The Prius Gen 4 reference requires explicit solve settings")
    if config.reference_case is not None:
        raise ValueError("The Prius Gen 4 reference has no registered cases; its operating point comes from Solve")


@lru_cache(maxsize=1)
def custom_steel():
    """The published B-H points as a content-addressed custom steel, the stacking factor folded into B."""

    from backend.custom_materials import CustomSteel, curve_digest

    mu0 = 4e-7 * math.pi
    steel = source()["steel"]
    curve = [(STACKING_FACTOR * b + (1 - STACKING_FACTOR) * mu0 * h, float(h)) for b, h in steel["bh_points_T_A_per_m"]]
    provisional = CustomSteel.model_construct(
        id="", name=f"Prius Gen 4 {steel['name']}", lamination_thickness_mm=float(steel["lamination_thickness_mm"]),
        source=("Gierczynski et al., Energies 2024, 17(19), 4796, doi:10.3390/en17194796, Supplementary File S1 "
                f"(CC BY 4.0); stacking factor {STACKING_FACTOR:g} folded into B"),
        bh_curve=curve, curve_sha256=curve_digest(curve))
    return CustomSteel.model_validate({**provisional.model_dump(), "id": provisional.content_id()})


def magnet_br_factor(config):
    """Br at the solve's magnet temperature over the grade's 20 C value."""

    return 1 + BR_PER_K * (config.solve_params.magnet_temperature_C - 20)


def solver_overrides(config, armature_only_field):
    from backend.magnet_temperature import solve_magnet_br_scale

    return {"COILEM_MAGNET_BR_SCALE": "0" if armature_only_field else repr(solve_magnet_br_scale(config))}


def winding_side(slot):
    """Phase and direction of generic slot ``slot``: the paper's map in the generic frame."""

    group = slot // 2
    return "ACB"[group % 3], "in" if group % 2 == 0 else "out"


class _Points:
    """One IR point for each place, so regions that meet share their corners exactly."""

    _CELL_MM = 1.0e-5

    def __init__(self):
        self._cells = {}

    def __call__(self, x, y):
        i, j = round(x / self._CELL_MM), round(y / self._CELL_MM)
        for di in (0, -1, 1):
            for dj in (0, -1, 1):
                for known in self._cells.get((i + di, j + dj), ()):
                    if math.hypot(known.x_mm - x, known.y_mm - y) < 1.0e-6:
                        return known
        point = GeometryIRPoint(float(x), float(y))
        self._cells.setdefault((i, j), []).append(point)
        return point


_ORIGIN = GeometryIRPoint(0.0, 0.0)


def _placed(raw, turn_deg, points, reverse=False):
    """Drawing segments turned about the axis, as IR segments; ``reverse`` walks them the other way."""

    cos, sin = math.cos(math.radians(turn_deg)), math.sin(math.radians(turn_deg))

    def at(p):
        return points(p[0] * cos - p[1] * sin, p[0] * sin + p[1] * cos)

    result = []
    for segment in (reversed(raw) if reverse else raw):
        start, end = at(segment["start"]), at(segment["end"])
        if reverse:
            start, end = end, start
        if segment["kind"] == "line":
            result.append(GeometryIRSegment("line", start, end))
            continue
        cx, cy = segment["center"]
        centre = _ORIGIN if cx == 0.0 and cy == 0.0 else GeometryIRPoint(cx * cos - cy * sin, cx * sin + cy * cos)
        sweep = -segment["sweep_deg"] if reverse else segment["sweep_deg"]
        result.append(GeometryIRSegment("arc", start, end, center=centre, radius_mm=float(segment["radius_mm"]), sweep_deg=sweep))
    return result


def _pole_arc(radius):
    """One pole's arc of a circle about the axis, in the drawing's frame."""

    half = radius * math.sqrt(0.5)
    return [{"kind": "arc", "start": [radius, 0.0], "end": [half, half], "center": [0.0, 0.0],
             "radius_mm": radius, "sweep_deg": POLE_PITCH_DEG}]


def _loop(name, segments):
    return GeometryIRLoop(name, "polygon", tuple(segments), tuple(segment.start for segment in segments))


def _loop_area(segments):
    total = 0.0
    for s in segments:
        a, b = s.start, s.end
        if s.kind == "line":
            total += a.x_mm * b.y_mm - b.x_mm * a.y_mm
        else:
            c = s.center
            total += c.x_mm * (b.y_mm - a.y_mm) - c.y_mm * (b.x_mm - a.x_mm) + s.radius_mm**2 * math.radians(s.sweep_deg)
    return abs(total) / 2


def _region(name, kind, material, loops, motion, **extra):
    area = _loop_area(loops[0]) - sum(_loop_area(loop) for loop in loops[1:])
    return GeometryIRRegion(name, kind, material, tuple(_loop(f"{name}-{i}", loop) for i, loop in enumerate(loops)),
                            area, motion, **extra)


def _stator(config, points):
    """The stationary regions and the air gap's stator face."""

    data = source()["stator"]
    radii = source()["radii_mm"]
    steel = f"steel:stator:{config.materials.stator_steel}"
    outer, bore, gap_face, slots = [], [], [], []
    for pole in range(POLES):
        turn = STATOR_TURN_DEG + pole * POLE_PITCH_DEG
        outer += _placed(_pole_arc(radii["stator_outer"]), turn, points)
        chain = _placed(data["bore_chain"], turn, points)
        bore += chain
        walls = {}
        for raw, segment in zip(data["bore_chain"], chain):
            if raw["slot"] is None:
                gap_face.append(segment)
                continue
            if raw["slot"] not in walls:
                # The slot's mouth is stored clockwise; the air gap's face passes it counterclockwise.
                gap_face += _placed([data["slots"][raw["slot"]]["mouth_arc"]], turn, points, reverse=True)
            walls.setdefault(raw["slot"], []).append(segment)
        for slot in data["slots"]:
            index = pole * SLOTS_PER_POLE + slot["slot"]
            mouth = _placed([slot["mouth_arc"]], turn, points)
            winding = _placed(slot["winding"], turn, points)
            phase, direction = winding_side(index)
            slots.append(_region(f"slot_air_{index}", "FluxBarrier", "air", [mouth + walls[slot["slot"]], winding], "stationary"))
            slots.append(_region(f"slot_winding_{index}", "SlotWinding", "conductor:copper", [winding], "stationary",
                                 source_group=f"winding:{phase}:{direction}:slot{index}"))
    return [_region("stator_yoke", "StatorYoke", steel, [outer, bore], "stationary"), *slots], gap_face


# Air in the rotor. The mesher refines around every point of a magnet or of its pocket (the bridges and
# webs there carry the leakage flux); the lightening holes and the surface notches are plain air openings.
_ROTOR_AIR = {
    "pocket_air": ("magnet_pocket_air", "MagnetPocketAir"),
    "hole_air": ("rotor_hole_air", "FluxBarrier"),
    "notch_air": ("rotor_notch_air", "FluxBarrier"),
}


def _rotor(config, points, rotor_angle_deg):
    """The turning regions and the air gap's rotor face."""

    data = source()["rotor"]
    radii = source()["radii_mm"]
    steel = f"steel:rotor:{config.materials.rotor_steel}"
    surface, gap_face, shaft, holes, parts = [], [], [], [], []
    for pole in range(POLES):
        turn = ROTOR_TURN_DEG + pole * POLE_PITCH_DEG + rotor_angle_deg
        north = pole % 2 == 0
        surface += _placed(data["iron_surface_chain"], turn, points)
        gap_face += _placed(data["gap_surface_chain"], turn, points)
        shaft += _placed(_pole_arc(radii["shaft"]), turn, points)
        holes += [_placed(hole, turn, points) for hole in data["iron_holes"]]
        counts = {}
        for raw in data["surfaces"]:
            loop = _placed(raw["loops"][0], turn, points)
            role = raw["role"]
            index = pole * data["per_pole"][role] + counts.get(role, 0)
            counts[role] = counts.get(role, 0) + 1
            if role == "magnet":
                angle = math.radians(raw["north_magnetization_deg"] + turn + (0.0 if north else 180.0))
                parts.append(_region(f"magnet_{index}", "Magnet", f"magnet:{config.materials.magnet_grade}", [loop], "rotor",
                                     source_group=f"pm:{'N' if north else 'S'}:magnet{index}",
                                     magnetization_xy=(math.cos(angle), math.sin(angle))))
            else:
                name, kind = _ROTOR_AIR[role]
                parts.append(_region(f"{name}_{index}", kind, "air", [loop], "rotor"))
    core = _region("rotor_core", "RotorCore", steel, [surface, shaft, *holes], "rotor")
    return [core, _region("shaft", "Shaft", "air", [shaft], "rotor"), *parts], gap_face


@dataclass(frozen=True)
class DrawingIR(GeometryIR):
    """The drawing: three magnets make one pole, which the layout names do not describe."""

    def validation_report(self):
        report = super().validation_report()
        return replace(report, issues=tuple(drawing_magnet_issues(self, report.issues)))


def build(config, geom, rotor_angle_deg=None):
    """The published drawing with the rotor at ``rotor_angle_deg`` (native, counterclockwise)."""

    if rotor_angle_deg is None:
        # Without the angle itself, read it back from the turned stand-in magnets.
        from backend.geometry_drawer import compute_geometry

        rotor_angle_deg = geom.magnets[0].magnetization_angle_deg - compute_geometry(config).magnets[0].magnetization_angle_deg
    points = _Points()
    stator, stator_face = _stator(config, points)
    rotor, rotor_face = _rotor(config, points, float(rotor_angle_deg))
    radii = source()["radii_mm"]
    airgap = _region("airgap", "Airgap", "air", [stator_face, rotor_face], "sliding_airgap")
    return DrawingIR("geometry_ir/v0", "IPM", "v_shape", POLES, SLOTS, (stator[0], airgap, *stator[1:], *rotor), {
        "geometry_reference": REFERENCE, "geometry_asset_sha256": ASSET_SHA256,
        "source_geometry_sha256": source()["source"]["geometry_file_sha256"],
        "stator_od_mm": 2 * radii["stator_outer"], "stator_id_mm": 2 * radii["stator_bore"],
        "rotor_od_mm": 2 * radii["rotor"], "rotor_id_mm": 2 * radii["shaft"],
        "airgap_mm": radii["stator_bore"] - radii["rotor"], "stack_length_mm": config.stator.stack_length_mm,
        "magnets_per_pole": 3, "winding_layers": 1, "winding_type": "distributed",
        "coordinate_policy": "Drawing stator turned -3.75 degrees and rotor -22.5 degrees; rotor angle native CCW",
        # The drawn conductors sit 6 um off their slot's centre line, so the winding regions do not give it.
        "stator_tooth_centre_rad": math.radians(STATOR_TURN_DEG),
    })


def mesh_sizes(level):
    from backend.reference_models import ReferenceMeshSizes

    scale, patch = MESH_LEVELS[level]
    return ReferenceMeshSizes(base_size_scale=scale, corner_patch_mm=patch)


def report_settings(config, solve_params):
    from backend.public_report import _pdf_text

    temperature = solve_params.get("magnet_temperature_C")
    return [
        ("Case ID", "Operating point from Solve"),
        ("Geometry reference", REFERENCE),
        ("Magnet temperature", f"{_pdf_text(temperature)} C" if temperature is not None else "20 C"),
    ]


def model():
    from backend.models.config import WireSpec
    from backend.reference_models import ReferenceModel

    return ReferenceModel(
        reference_id=REFERENCE,
        label="Prius Gen 4",
        build_ir=build,
        check_config=check_config,
        geometry_asset_sha256=geometry_asset_sha256,
        qualification_reason=("Prius Gen 4 published reference: pinned drawing and materials from the paper's supplement; "
                              "hardware identity and release qualification remain separate."),
        magnet_temperatures_C=MAGNET_TEMPERATURES_C,
        magnet_br_scale=magnet_br_factor,
        solver_overrides=solver_overrides,
        report_settings=report_settings,
        mesh_sizes=mesh_sizes,
        # The conductors fill the winding outline by construction, so the usual fill limit does not apply.
        wire=WireSpec(wire_bare_diameter_mm=WIRE_DIAMETER_MM, strands_in_hand=1, slot_fill_limit=0.95),
        wire_note=(
            f"Hairpin conductors of {CONDUCTOR_AREA_MM2:.3f} mm2 (3.5 x 2.1 mm with rounded corners) are entered as a round "
            f"wire of the same area, {WIRE_DIAMETER_MM} mm. The end turns are coilEM's estimate for a six-slot coil span, "
            f"which is longer than a hairpin's: the paper gives {PAPER_PHASE_RESISTANCE_OHM * 1e3:g} mOhm per phase. "
            "The extra loss of hairpins at speed is not modelled."
        ),
    )
