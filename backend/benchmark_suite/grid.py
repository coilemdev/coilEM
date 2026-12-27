"""Benchmark 2.0: each motor of the suite at named operating points, one solve per cell.

A cell is one motor at one operating point. Its request is the motor's
registered fixture with the operating point changed and, at a loaded point, a
rotor sweep over whole torque periods; it reports every value that solve
computes. Torque is the weighted stress tensor. A cell holds no reference
value and no verdict.

The motors are the distinct motors of the registered A-F suite. One motor of
each class of geometry is solved on the whole operating grid; the others at no
current and at rated current. Nothing here is new packaged data: a cell is
built from a packaged fixture when the command starts.

Benchmark 2.1 is Benchmark 2.0 with the shape motors added, a motor of 2.0
with one magnet or slot shape changed, and with a second cogging solve on the very
fine mesh for the motors whose cogging torque is small. It is meshed by MagnetoMesh
and Benchmark 2.0 by Gmsh, unless a run names the other one. Solved with the same
mesher, a cell of 2.0 has the same request in 2.1.
"""

from __future__ import annotations

import copy
import math

from backend.benchmark_suite import design
from backend.benchmark_suite.contract import DATA_ROOT, canonical, checked_json

VERSION = "2.0.0"
# Benchmark 2.0 with the shape motors. ``--suite`` takes the keys.
SHAPES_VERSION = "2.1.3"
SUITES = {"2.0": VERSION, "2.1": SHAPES_VERSION}
# The meshers a run may name, and the one each version is meshed by when it names none.
MESHERS = {"gmsh": "Gmsh", "magnetomesh": "MagnetoMesh"}
DEFAULT_MESHER = {VERSION: "gmsh", SHAPES_VERSION: "magnetomesh"}

# Operating points, in the order one motor's worker solves them.
POINTS = {
    "open_circuit": "No current: back-EMF and cogging torque",
    "rated": "Rated current",
    "angle_30": "Rated current at a 30° current angle",
    "angle_60": "Rated current at a 60° current angle",
    "double_current": "Twice the rated current",
    "magnet_100C": "Rated current with the magnets at 100 °C",
    "six_step": "Six-step (120°) commutation",
    "cogging_very_fine": "No current: the cogging torque alone, again on the very fine mesh",
}
# The points without current. The second repeats the cogging torque of the first.
NO_CURRENT = ("open_circuit", "cogging_very_fine")
FOLLOW_UP = NO_CURRENT[1]
BASE = ("open_circuit", "rated")
GRID = (*BASE, "angle_30", "angle_60", "double_current", "magnet_100C")

# (motor, registered case whose fixture gives the motor and its rated current, operating points).
# A GRID motor stands for one class of geometry: together they hold every pair of
# geometry levels that the sinusoidal motors of the suite have.
MOTORS = (
    ("spm_4p12s_simple", "spm_4p12s_simple__baseline", (*GRID, "six_step")),
    ("spm_4p12s_simple_tight_airgap", "spm_4p12s_simple__tight_airgap", BASE),
    ("spm_8p12s_concentrated", "spm_8p12s_concentrated__baseline", GRID),
    ("spm_8p12s_concentrated_tight_airgap", "spm_8p12s_concentrated__tight_airgap", BASE),
    ("spm_8p12s_shoed", "spm_8p12s_example_shoed", GRID),
    ("spm_8p12s_reference", "spm_8p12s_reference_angle30__baseline", (*BASE, "six_step")),
    ("spm_14p12s_high_pole", "spm_14p12s_high_pole", ("open_circuit", "six_step")),
    ("spm_8p24s_distributed", "spm_8p24s_distributed_femm_validation", GRID),
    ("spm_12p36s_distributed", "spm_12p36s_distributed_femm_validation", BASE),
    ("spm_8p48s_distributed", "spm_8p48s_distributed_femm_validation", GRID),
    ("spm_8p48s_chorded", "spm_8p48s_chorded_5_6", GRID),
    ("ipm_flat_4p12s_micro", "ipm_flat_4p12s_micro_contract", GRID),
    ("ipm_flat_8p12s_fsae", "ipm_flat_8p12s_fsae_contract", GRID),
    ("ipm_flat_8p12s_fsae_angled_pocket", "ipm_flat_8p12s_fsae_angled_pocket_contract", BASE),
    ("ipm_flat_8p12s_fsae_thin_bridge", "ipm_flat_8p12s_fsae_thin_bridge_contract", BASE),
    ("ipm_flat_12s10p_fscw", "ipm_flat_12s10p_fscw_contract", GRID),
    ("ipm_flat_24s16p_industrial", "ipm_flat_24s16p_industrial_contract", GRID),
    ("ipm_vshape_8p12s", "ipm_vshape_8p12s_baseline_contract", GRID),
    ("ipm_vshape_8p12s_deep_apex", "ipm_vshape_8p12s_deep_apex_high_output_v1", BASE),
    ("ipm_vshape_8p12s_narrow_angle", "ipm_vshape_8p12s_narrow_angle_contract", BASE),
    ("ipm_vshape_8p12s_pocket_offset", "ipm_vshape_8p12s_pocket_offset_contract", BASE),
    ("ipm_vshape_8p12s_thin_bridge", "ipm_vshape_8p12s_thin_bridge_contract", BASE),
    ("ipm_vshape_8p12s_wide_angle", "ipm_vshape_8p12s_wide_angle_high_output_v1", BASE),
    ("spm_outer_10p12s_single_layer", "spm_outer_10p12s_single_layer__baseline", GRID),
    ("spm_outer_12p9s_micro", "spm_outer_12p9s_micro__baseline", GRID),
    ("spm_outer_14p12s_drone", "spm_outer_14p12s_drone__baseline", GRID),
    ("spm_outer_14p12s_drone_tight_airgap", "spm_outer_14p12s_drone__tight_airgap", BASE),
    ("spm_outer_28p24s_multirotor", "spm_outer_28p24s_multirotor__baseline", GRID),
    ("spm_outer_30p27s_hub", "spm_outer_30p27s_hub__baseline", GRID),
)
# The six-step request of a motor is the first fixture of this registered case, unchanged.
SIX_STEP_CASES = {
    "spm_4p12s_simple": "spm_4p12s_small",
    "spm_8p12s_reference": "spm_8p12s_reference",
    "spm_14p12s_high_pole": "spm_14p12s_high_pole",
}
SIX_STEP_KEYS = ("excitation_mode", "commutation_advance_deg", "phase_connection")

# Benchmark 2.1: (motor, the motor of MOTORS it is made from, what changes in that motor's fixture, operating points).
# A shape motor is its base motor with a magnet shape, a slot shape or both changed and nothing else, so
# its cells differ from the base motor's only in the shape. Every shape of backend.geometry_shapes.SHAPES
# is solved on an inner and on an outer rotor where the shape allows both, each slot shape with and without
# tooth tips, under surface and interior magnets, and with a concentrated and a distributed winding.
# A flat-backed magnet keeps the width and the centre thickness of the arc magnet it replaces, and so the
# same least clearance to the stator. A tooth of constant width keeps the base motor's tooth width. The
# width of a slot of constant width is chosen motor by motor: it leaves the tooth about as wide at the bore
# as the base motor's tooth, or keeps the base motor's slot opening where the motor has tooth tips or an
# outer rotor, and it leaves at least 1 mm of slot mouth and 1.5 mm of tooth (tests/test_benchmark_shapes.py),
# except in LIMIT_MOTORS: the request itself is accepted from a 0.1 mm mouth.
_BREAD_LOAF = "bread_loaf"
# Shape motors at the limits of what a design may ask for (backend.geometry_shapes, backend.geometry). They are not
# motors to build: a thin magnet edge, a nearly closed slot or a thin steel web is where a mesh or a drawing fails first.
LIMIT_MOTORS = (
    # The thinnest edge a bread-loaf magnet may have.
    ("spm_8p12s_concentrated_bread_loaf_thin_edge", "spm_8p12s_concentrated",
     {"rotor": {"magnet_shape": _BREAD_LOAF, "magnet_edge_thickness_mm": 0.1}}, BASE),
    ("spm_outer_14p12s_drone_bread_loaf_thin_edge", "spm_outer_14p12s_drone",
     {"rotor": {"magnet_shape": _BREAD_LOAF, "magnet_edge_thickness_mm": 0.1}}, BASE),
    # Slot mouths of 0.3, 0.1, 0.3 and 0.2 mm between the tooth tips; the least a design may have is 0.1 mm.
    ("spm_8p12s_shoed_parallel_slot_narrow_mouth", "spm_8p12s_shoed",
     {"stator": {"slot_shape": "parallel_slot", "slot_width_mm": 3.3}}, BASE),
    ("spm_8p12s_shoed_round_bottom_narrow_mouth", "spm_8p12s_shoed",
     {"stator": {"slot_shape": "round_bottom", "slot_width_mm": 3.1}}, BASE),
    ("spm_8p12s_shoed_constant_tooth_narrow_mouth", "spm_8p12s_shoed",
     {"stator": {"slot_shape": "constant_width_tooth", "tooth_width_mm": 27.85}}, BASE),
    ("spm_outer_28p24s_multirotor_u_slot_narrow_mouth", "spm_outer_28p24s_multirotor",
     {"stator": {"slot_shape": "round_bottom", "slot_width_mm": 2.14}}, BASE),
    # Inset magnets on two more motors, and with the least steel (0.5 mm) between two magnets.
    ("spm_4p12s_simple_inset", "spm_4p12s_simple", {"rotor": {"magnet_mounting": "inset"}}, (*BASE, "angle_30")),
    ("spm_8p12s_shoed_inset", "spm_8p12s_shoed", {"rotor": {"magnet_mounting": "inset"}}, (*BASE, "angle_30")),
    ("spm_8p12s_concentrated_inset_thin_web", "spm_8p12s_concentrated",
     {"rotor": {"magnet_mounting": "inset", "magnet_width_mm": 21.13}}, BASE),
    # Flat magnets as wide as the rotor allows, their corners 0.06 mm apart.
    ("spm_8p12s_concentrated_rectangular_widest", "spm_8p12s_concentrated",
     {"rotor": {"magnet_shape": "rectangular", "magnet_width_mm": 20.74}}, BASE),
    # Four wide radial magnets, 2.1 mm apart in spite of the name.
    ("spm_4p12s_simple_radial_ring", "spm_4p12s_simple", {"rotor": {"magnetization": "radial", "magnet_width_mm": 19.63}}, BASE),
    # A ring: neighbouring magnets share their corners. A magnet's width is measured at the middle of its thickness, here a radius of 14 mm.
    ("spm_4p12s_simple_touching_ring", "spm_4p12s_simple",
     {"rotor": {"magnetization": "radial", "magnet_width_mm": 2 * math.pi * 14.0 / 4}}, BASE),
)
SHAPE_MOTORS = (
    # Magnets on an inner rotor.
    ("spm_8p12s_concentrated_bread_loaf", "spm_8p12s_concentrated",
     {"rotor": {"magnet_shape": _BREAD_LOAF, "magnet_edge_thickness_mm": 1.5}}, BASE),
    ("spm_8p12s_concentrated_rectangular", "spm_8p12s_concentrated", {"rotor": {"magnet_shape": "rectangular"}}, BASE),
    # Steel between the magnets gives the rotor saliency, so the current angle matters.
    ("spm_8p12s_concentrated_inset", "spm_8p12s_concentrated", {"rotor": {"magnet_mounting": "inset"}}, (*BASE, "angle_30")),
    ("spm_8p12s_concentrated_radial", "spm_8p12s_concentrated", {"rotor": {"magnetization": "radial"}}, BASE),
    # A flat back on a small rotor of few poles, where it departs most from the round seat.
    ("spm_4p12s_simple_bread_loaf", "spm_4p12s_simple",
     {"rotor": {"magnet_shape": _BREAD_LOAF, "magnet_edge_thickness_mm": 1.8}}, BASE),
    # Magnets on an outer rotor. Inset magnets are for inner rotors only.
    ("spm_outer_14p12s_drone_bread_loaf", "spm_outer_14p12s_drone",
     {"rotor": {"magnet_shape": _BREAD_LOAF, "magnet_edge_thickness_mm": 0.9}}, BASE),
    ("spm_outer_14p12s_drone_rectangular", "spm_outer_14p12s_drone", {"rotor": {"magnet_shape": "rectangular"}}, BASE),
    ("spm_outer_14p12s_drone_radial", "spm_outer_14p12s_drone", {"rotor": {"magnetization": "radial"}}, BASE),
    # Slots, inner rotor, no tooth tips.
    ("spm_8p12s_concentrated_constant_tooth", "spm_8p12s_concentrated", {"stator": {"slot_shape": "constant_width_tooth"}}, BASE),
    ("spm_8p12s_concentrated_parallel_slot", "spm_8p12s_concentrated",
     {"stator": {"slot_shape": "parallel_slot", "slot_width_mm": 6.7}}, BASE),
    ("spm_8p12s_concentrated_u_slot", "spm_8p12s_concentrated",
     {"stator": {"slot_shape": "round_bottom", "slot_width_mm": 6.7}}, BASE),
    # Slots, inner rotor, tooth tips.
    ("spm_8p12s_shoed_constant_tooth", "spm_8p12s_shoed", {"stator": {"slot_shape": "constant_width_tooth"}}, BASE),
    # 6 mm between the tooth bodies is the base motor's slot at the bore: the same 3 mm mouth between the tooth tips.
    ("spm_8p12s_shoed_parallel_slot", "spm_8p12s_shoed", {"stator": {"slot_shape": "parallel_slot", "slot_width_mm": 6.0}}, BASE),
    ("spm_8p12s_shoed_round_bottom", "spm_8p12s_shoed", {"stator": {"slot_shape": "round_bottom"}}, BASE),
    # Slots, outer rotor.
    ("spm_outer_14p12s_drone_constant_tooth", "spm_outer_14p12s_drone", {"stator": {"slot_shape": "constant_width_tooth"}}, BASE),
    ("spm_outer_14p12s_drone_round_bottom", "spm_outer_14p12s_drone", {"stator": {"slot_shape": "round_bottom"}}, BASE),
    ("spm_outer_10p12s_single_layer_parallel_slot", "spm_outer_10p12s_single_layer",
     {"stator": {"slot_shape": "parallel_slot", "slot_width_mm": 3.0}}, BASE),
    # 3 mm between the tooth bodies leaves a 1.06 mm mouth between this motor's tooth tips (the base motor: 2 mm).
    ("spm_outer_28p24s_multirotor_u_slot", "spm_outer_28p24s_multirotor",
     {"stator": {"slot_shape": "round_bottom", "slot_width_mm": 3.0}}, BASE),
    # Slots under interior magnets.
    ("ipm_flat_8p12s_fsae_constant_tooth", "ipm_flat_8p12s_fsae", {"stator": {"slot_shape": "constant_width_tooth"}}, BASE),
    ("ipm_flat_8p12s_fsae_parallel_slot", "ipm_flat_8p12s_fsae",
     {"stator": {"slot_shape": "parallel_slot", "slot_width_mm": 13.8}}, BASE),
    ("ipm_vshape_8p12s_u_slot", "ipm_vshape_8p12s", {"stator": {"slot_shape": "round_bottom", "slot_width_mm": 13.8}}, BASE),
    # Slots with a distributed winding: the second has a corner radius smaller than half its width.
    ("spm_8p24s_distributed_parallel_slot", "spm_8p24s_distributed",
     {"stator": {"slot_shape": "parallel_slot", "slot_width_mm": 8.7}}, BASE),
    ("spm_8p24s_distributed_filleted_slot", "spm_8p24s_distributed",
     {"stator": {"slot_shape": "round_bottom", "slot_width_mm": 8.7, "slot_bottom_radius_mm": 2.0}}, BASE),
    # A new magnet and a new slot together, as such motors are built.
    ("spm_outer_14p12s_drone_bread_loaf_constant_tooth", "spm_outer_14p12s_drone",
     {"rotor": {"magnet_shape": _BREAD_LOAF, "magnet_edge_thickness_mm": 0.9}, "stator": {"slot_shape": "constant_width_tooth"}}, BASE),
    ("spm_8p12s_shoed_bread_loaf_constant_tooth", "spm_8p12s_shoed",
     {"rotor": {"magnet_shape": _BREAD_LOAF, "magnet_edge_thickness_mm": 2.4}, "stator": {"slot_shape": "constant_width_tooth"}}, BASE),
    *LIMIT_MOTORS,
)

# Motors of Benchmark 2.1 whose peak-to-peak cogging torque at no current is below 2 % of the mean torque of their rated
# cell. Cogging that small is close to what the mesh itself adds, so it alone is solved again on the very fine mesh, and a report
# gives both values. The list was read once, from the run of 2.1.2 on the normal mesh with MagnetoMesh, and is fixed: every
# platform and mesher solves the same cells, whatever ratio it finds.
SMALL_COGGING_MOTORS = (
    "spm_outer_30p27s_hub",
    "spm_outer_14p12s_drone_bread_loaf_thin_edge",
    "spm_8p12s_shoed_parallel_slot_narrow_mouth",
    "spm_8p12s_shoed_round_bottom_narrow_mouth",
    "spm_8p12s_shoed_constant_tooth_narrow_mouth",
    "spm_outer_28p24s_multirotor_u_slot_narrow_mouth",
)
# A partial selection may include the very fine solve alone.
SMALL_COGGING_NOTE = ("For cogging torque below 2 % of rated torque, use the Very fine value. "
                      "If only the Normal value is available, the Very fine solve is still needed.")

# Said on a report of the cells: which mesh a distributed winding is solved on, and why.
DISTRIBUTED_NOTE = ("For now a distributed winding needs the very fine mesh for accuracy: the motors with a distributed "
                    "winding are solved on it in every cell.")
# Rotor positions in one torque period when a loaded cell replaces a partial fixture sweep.
STEPS_PER_PERIOD = {"concentrated": 16, "distributed": 32}

# Factors of a cell: those of a registered case, without the quantity a case was registered to check.
FACTORS = tuple(factor for factor in design.FACTORS if factor[0] != "quantity")
GEOMETRY_FACTORS = tuple(key for key, group, _, _ in FACTORS if group == "Geometry")

MAGNET_SHAPES = {"arc": "arc", "bread_loaf": "bread loaf", "rectangular": "rectangular"}
SLOT_SHAPES = {"parallel_tooth": "tapered tooth", "constant_width_tooth": "constant-width tooth", "parallel_slot": "parallel slot"}


def _magnet_shape(config, case):
    rotor = config["rotor"]
    if config["topology"] != "SPM":
        return "interior slab"
    if rotor.get("magnet_mounting") == "inset":
        return "inset arc"
    name = MAGNET_SHAPES[rotor.get("magnet_shape", "arc")]
    return f"{name}, radial magnetization" if rotor.get("magnetization") == "radial" else name


def _slot_shape(config, case):
    stator = config["stator"]
    shape = stator.get("slot_shape", "parallel_tooth")
    if shape == "round_bottom":
        return "round bottom, parallel walls" if stator.get("slot_width_mm") is not None else "round bottom, tapered walls"
    return SLOT_SHAPES[shape]


# The factors Benchmark 2.1 adds: the shape of a surface magnet and of a slot.
SHAPE_FACTORS = (
    ("magnet_shape", "Shape", "Magnet", _magnet_shape),
    ("slot_shape", "Shape", "Slot", _slot_shape),
)


def factors(version=VERSION):
    """The factors of a cell in this version of the benchmark."""

    return FACTORS + SHAPE_FACTORS if version == SHAPES_VERSION else FACTORS

# (key, title, unit). Each value is read from the solve's own result; a cell omits what its solve does not compute.
OUTPUTS = (
    ("torque_mean_Nm", "Mean torque", "N·m"),
    ("torque_ripple_pct", "Torque ripple", "%"),
    ("torque_constant_Nm_per_A", "Torque constant", "N·m/A"),
    ("flux_linkage_d_Wb", "d-axis flux linkage", "Wb"),
    ("flux_linkage_q_Wb", "q-axis flux linkage", "Wb"),
    ("back_emf_fundamental_V", "Back-EMF fundamental", "V"),
    ("back_emf_thd_pct", "Back-EMF distortion", "%"),
    ("back_emf_constant_Vs_per_rad", "Back-EMF constant", "V·s/rad"),
    ("magnet_flux_linkage_Wb", "Magnet flux linkage", "Wb"),
    ("cogging_peak_to_peak_Nm", "Cogging torque, peak to peak", "N·m"),
    ("cogging_first_harmonic_Nm", "Cogging torque, first harmonic", "N·m"),
    ("cogging_mean_Nm", "Mean torque at no current", "N·m"),
    ("tooth_flux_density_peak_T", "Peak tooth flux density", "T"),
    ("yoke_flux_density_peak_T", "Peak yoke flux density", "T"),
)
# The values each kind of cell reports; results that lack one of them are not published.
_FLUX_DENSITY = ("tooth_flux_density_peak_T", "yoke_flux_density_peak_T")
REPORTS = {
    "open_circuit": ("back_emf_fundamental_V", "back_emf_thd_pct", "back_emf_constant_Vs_per_rad", "magnet_flux_linkage_Wb",
                     "cogging_peak_to_peak_Nm", "cogging_first_harmonic_Nm", "cogging_mean_Nm", *_FLUX_DENSITY),
    "loaded": ("torque_mean_Nm", "torque_ripple_pct", "torque_constant_Nm_per_A", "flux_linkage_d_Wb", "flux_linkage_q_Wb", *_FLUX_DENSITY),
    "six_step": ("torque_mean_Nm", "torque_ripple_pct", *_FLUX_DENSITY),
    FOLLOW_UP: ("cogging_peak_to_peak_Nm", "cogging_first_harmonic_Nm", "cogging_mean_Nm"),
}


def reports(point):
    """The value names a cell at this operating point reports."""

    return REPORTS[point if point in REPORTS else "loaded"]


# The curves each kind of cell reports, all against electrical angle: (key, title, unit, the result's field, its series).
ANGLE = "electrical_angle_deg"
CURVES = {
    "open_circuit": (
        ("back_emf", "Phase back-EMF", "V", "back_emf_waveform", ("phase_a_V", "phase_b_V", "phase_c_V")),
        ("cogging_torque", "Cogging torque", "N·m", "cogging_torque_waveform", ("torque_Nm",)),
    ),
    "loaded": (("torque", "Torque", "N·m", "torque_waveform", ("torque_Nm",)),),
}
CURVES[FOLLOW_UP] = CURVES["open_circuit"][1:]


def curve_shapes(point):
    """``{curve name: its series names}`` for a cell at this operating point."""

    return {key: series for key, _, _, _, series in CURVES.get(point, CURVES["loaded"])}


def distributed_mesh(config):
    """A motor with a distributed winding is solved on the very fine mesh, at no current and under load.

    For now a distributed winding needs that mesh for accuracy. Its torque has sharp spikes as
    the magnets pass the slots, and on the normal mesh they come out too large: the mean torque
    and the ripple move with them, and the cogging torque is too small to resolve.
    """

    if config["winding"]["type"] != "concentrated":
        config["solve_params"]["mesh_density"] = "very_fine"
    return config


def distributed_note(rows):
    """The note for a report of these cells: given when their very-fine-mesh motors are on that mesh in every cell."""

    rows = [row for row in rows if row.get("point") != FOLLOW_UP]
    fine = {row["motor"] for row in rows if row["operating_point"]["mesh"].startswith("very fine")}
    every = all(row["operating_point"]["mesh"].startswith("very fine") for row in rows if row["motor"] in fine)
    return [DISTRIBUTED_NOTE] if fine and every else []


def small_cogging_note(rows):
    """The note for a report of these cells: given when a motor among them has a second cogging solve."""

    return [SMALL_COGGING_NOTE] if any(row["point"] == FOLLOW_UP for row in rows) else []


# Said on a report of the cells that have a shape with no qualification record.
EXPERIMENTAL_NOTE = "Experimental geometry, with no qualification record yet"


def experimental_note(rows):
    """The note for a report of these cells: the shapes among them that have no qualification record, with their motors."""

    found = {}
    for row in rows:
        for part in ("magnet", "slot"):
            entry = (row.get("geometry_shapes") or {}).get(part)
            if entry and entry["status"] == "experimental":
                name = f"{entry['id']} with radial magnetization" if entry.get("magnetization") == "radial" else entry["id"]
                found.setdefault(name, set()).add(row["motor"])
    if not found:
        return []
    return [f"{EXPERIMENTAL_NOTE}: " + "; ".join(f"{name} ({len(motors_)} motor{'s' if len(motors_) != 1 else ''})"
                                                 for name, motors_ in sorted(found.items())) + "."]


def open_circuit(config):
    """No current: one solve gives back-EMF, its distortion and the cogging sweep."""

    params, options = config["solve_params"], config["solve_options"]
    if params.get("excitation_mode"):
        for key in SIX_STEP_KEYS:
            params.pop(key)
        params["current_amplitude_convention"] = "peak"
    params.update(current_amplitude_A=0.0, current_angle_deg=0.0, corner_refinement=True)
    options.update(torque_sweep=False, back_emf=True, cogging_torque=True, thd_analysis=True)
    return distributed_mesh(config)


def cogging_very_fine(config):
    """The cogging sweep of the no-current solve on the very fine mesh, for a cogging torque below 2 % of the rated torque.

    Without the back-EMF it needs a fraction of the rotor positions, and so of the memory their meshes take.
    """

    config = open_circuit(config)
    config["solve_params"]["mesh_density"] = "very_fine"
    config["solve_options"].update(back_emf=False, thd_analysis=False, losses_efficiency=False)  # losses are on unless named
    return config


def torque_period_deg(config):
    """Electrical degrees after which a sinusoidal loaded solve repeats.

    Balanced three-phase current repeats the field every 60 = 360/6 electrical
    degrees, and the slots repeat it every cogging period, 360/m with
    m = lcm(slots, poles) / pole pairs. The torque repeats after both: 360/gcd(6, m).
    """

    slots, poles = int(config["stator"]["slot_count"]), int(config["rotor"]["pole_count"])
    return 360.0 / math.gcd(6, math.lcm(slots, poles) // (poles // 2))


def whole_periods(config):
    """A loaded sweep over whole torque periods that never samples one rotor angle twice.

    The mean torque and the ripple are then those of the motor, not of where the
    sweep stops. A fixture that sweeps the full 360° cycle already does this: the
    solver leaves out its end angle. A partial sweep becomes one period, in steps
    fine enough for the torque spikes of a distributed winding.
    """

    params = config["solve_params"]
    if params["solve_quality"] != "custom":
        raise ValueError("a loaded cell's fixture names its own sweep")
    if params["rotor_sweep_range_deg"] >= 360.0:
        return config
    period = torque_period_deg(config)
    step = period / STEPS_PER_PERIOD[config["winding"]["type"]]
    # A partial sweep includes its end angle, so it stops one step short of the period.
    params.update(rotor_step_deg=step, rotor_sweep_range_deg=period - step)
    return config


def loaded(config, *, current=1.0, angle_deg=None, magnet_temperature_C=None):
    """The motor's loaded sweep at this operating point. Back-EMF belongs to the open-circuit cell."""

    params, options = config["solve_params"], config["solve_options"]
    params["current_amplitude_A"] *= current
    if angle_deg is not None:
        params["current_angle_deg"] = angle_deg
    if magnet_temperature_C is not None:
        params["magnet_temperature_C"] = magnet_temperature_C
    options.update(torque_sweep=True, back_emf=False, cogging_torque=False, thd_analysis=False)
    return distributed_mesh(whole_periods(config))


CHANGES = {
    "open_circuit": open_circuit,
    "rated": loaded,
    "angle_30": lambda config: loaded(config, angle_deg=30.0),
    "angle_60": lambda config: loaded(config, angle_deg=60.0),
    "double_current": lambda config: loaded(config, current=2.0),
    "magnet_100C": lambda config: loaded(config, magnet_temperature_C=100.0),
    "six_step": lambda config: config,
    "cogging_very_fine": cogging_very_fine,
}


def operating_point(config):
    """What a cell's request applies to the motor, in the request's own conventions."""

    params = config["solve_params"]
    current = params["current_amplitude_A"]
    return {
        "excitation": "six-step" if params.get("excitation_mode") else "sinusoidal" if current else "none",
        "current_A": current,
        "current_convention": params.get("current_amplitude_convention", "peak") if current else None,
        "current_angle_deg": params.get("current_angle_deg") if current else None,
        "magnet_temperature_C": params.get("magnet_temperature_C"),
        "speed_rpm": params.get("rated_speed_rpm"),
        "mesh": design.FACTOR_LEVEL["mesh"](config, None),
    }


def point_text(point):
    """One operating point in words, for a table row."""

    if point["excitation"] == "none":
        return f"Back-EMF at {point['speed_rpm']:g} rpm"
    text = f"{point['current_A']:g} A {point['current_convention']}"
    text += ", six-step" if point["excitation"] == "six-step" else f", {point['current_angle_deg']:g}° current angle"
    return text + (f", magnets at {point['magnet_temperature_C']:g} °C" if point["magnet_temperature_C"] is not None else "")


def row_text(row):
    """A cell in words, for a table row."""

    return "Cogging torque, very fine mesh" if row["point"] == FOLLOW_UP else point_text(row["operating_point"])


def fixture(spec, case_id, root=DATA_ROOT):
    job = next(case for case in spec["cases"] if case["id"] == case_id)["jobs"][0]
    return checked_json(root, job["fixture"], job["fixture_sha256"])


def motors(version=VERSION):
    """``[(motor, fixture case, operating points, shape change)]`` of a version; the change is None for a motor of 2.0."""

    if version not in SUITES.values():
        raise ValueError(f"Unknown benchmark version {version!r}")
    listed = [(motor, case_id, points, None) for motor, case_id, points in MOTORS]
    if version == SHAPES_VERSION:
        case = {motor: case_id for motor, case_id, _ in MOTORS}
        listed += [(motor, case[base], points, change) for motor, base, change, points in SHAPE_MOTORS]
        listed = [(motor, case_id, (*points, FOLLOW_UP) if motor in SMALL_COGGING_MOTORS else points, change)
                  for motor, case_id, points, change in listed]
    return listed


def shaped(config, change):
    """A fixture with a shape motor's change applied: the named fields of its rotor and stator."""

    for section, values in (change or {}).items():
        config[section].update(values)
    return config


def motor_fixture(spec, motor, root=DATA_ROOT):
    """The motor a motor's cells are solved on: its fixture, with its shape change if it is a shape motor."""

    _, case_id, _, change = next(entry for entry in motors(SHAPES_VERSION) if entry[0] == motor)
    return shaped(copy.deepcopy(fixture(spec, case_id, root)), change)


def cells(spec, root=DATA_ROOT, version=VERSION, mesher=None):
    """Every cell of the suite, motor by motor, each with its complete request, which names the mesher.

    ``mesher`` is a key of MESHERS; without one the cells are meshed by the version's own.
    """

    listed = motors(version)
    mesher = mesher or DEFAULT_MESHER[version]
    if mesher not in MESHERS:
        raise ValueError(f"Unknown mesher {mesher!r}")
    result = []
    levels = factors(version)
    for motor, case_id, points, change in listed:
        for point in points:
            source = SIX_STEP_CASES[motor] if point == "six_step" else case_id
            config = CHANGES[point](shaped(copy.deepcopy(fixture(spec, source, root)), change))
            config["solve_params"]["mesher"] = mesher
            result.append({
                "id": f"{motor}@{point}",
                "motor": motor,
                "point": point,
                "fixture_case": source,
                "config": config,
                "config_sha256": canonical(config),
                "levels": {key: level(config, None) for key, _, _, level in levels},
            })
    return result


def values(cell, result):
    """The published values of one solved cell: exactly those its operating point reports."""

    summary = result["summary"]
    loaded_point = cell["point"] not in NO_CURRENT
    flux = summary.get("dq_flux_linkage") or {}
    cogging = summary.get("cogging") or {}
    found = {
        "torque_mean_Nm": summary.get("avg_torque_Nm") if loaded_point else None,
        "torque_ripple_pct": summary.get("torque_ripple_pct") if loaded_point else None,
        "torque_constant_Nm_per_A": summary.get("Kt_Nm_per_A") if loaded_point else None,
        "flux_linkage_d_Wb": flux.get("lambda_d_Wb") if loaded_point else None,
        "flux_linkage_q_Wb": flux.get("lambda_q_Wb") if loaded_point else None,
        "back_emf_fundamental_V": summary.get("back_emf_fundamental_V"),
        "back_emf_thd_pct": summary.get("back_emf_thd_pct"),
        "back_emf_constant_Vs_per_rad": summary.get("Ke_Vs_per_rad_mech"),
        "magnet_flux_linkage_Wb": summary.get("lambda_pm_Wb"),
        "cogging_peak_to_peak_Nm": cogging.get("peak_to_peak_Nm"),
        "cogging_first_harmonic_Nm": cogging.get("first_harmonic_Nm"),
        "cogging_mean_Nm": cogging.get("mean_Nm"),
        "tooth_flux_density_peak_T": summary.get("peak_flux_density_teeth_T"),
        "yoke_flux_density_peak_T": summary.get("peak_flux_density_yoke_T"),
    }
    if result["solve_metadata"].get("torque_method") != "weighted_stress":
        raise ValueError(f"{cell['id']}: torque is not the weighted stress tensor")
    names = reports(cell["point"])
    missing = [key for key in names if found[key] is None]
    if missing:
        raise ValueError(f"{cell['id']}: the solve did not report {', '.join(missing)}")
    return {key: found[key] for key, _, _ in OUTPUTS if key in names}


def curves(cell, result):
    """The published curves of one solved cell, as the solve wrote them: back-EMF and cogging torque at no current, else torque.

    The torque is the one the cell's mean torque is the mean of, so the weighted stress tensor.
    """

    found = {}
    for key, _, _, field, series in CURVES.get(cell["point"], CURVES["loaded"]):
        wave = result.get(field) or {}
        curve = {name: wave.get(name) for name in (ANGLE, *series)}
        if (any(not isinstance(samples, list) or not samples for samples in curve.values())
                or len({len(samples) for samples in curve.values()}) != 1):
            raise ValueError(f"{cell['id']}: the solve did not report its {key} curve")
        found[key] = curve
    return found


def number(value):
    return "" if value is None else f"{value:.6g}"


def table(rows, first):
    """One Markdown table: these cells down, the values any of them has across."""

    used = [column for column in OUTPUTS if any(column[0] in row.get("values", {}) for row in rows)]
    lines = ["", f"| {first} | " + " | ".join(f"{title} ({unit})" for _, title, unit in used) + " | Mesh elements | Time (s) |",
             "| --- |" + " ---: |" * (len(used) + 2)]
    for row in rows:
        name = row_text(row)
        if row.get("status", "COMPLETE") != "COMPLETE":
            lines.append(f"| {name} | {row['status']}: {row.get('error', '')} |" + " |" * (len(used) + 1))
        else:
            lines.append(f"| {name} | " + " | ".join(number(row["values"].get(key)) for key, _, _ in used)
                         + f" | {row['mesh_elements']} | {row['runtime_s']:g} |")
    return lines


def motor_tables(rows):
    """Markdown for a run's cells, motor by motor: the no-current solve, then the loaded operating points."""

    motors = {}
    for row in rows:
        motors.setdefault(row["motor"], []).append(row)
    points = list(POINTS)
    lines = []
    for motor, cells_ in motors.items():
        cells_ = sorted(cells_, key=lambda row: points.index(row["point"]))
        lines += ["", f"## {motor}"]
        for first, part in (("No current", [row for row in cells_ if row["point"] in NO_CURRENT]),
                            ("Operating point", [row for row in cells_ if row["point"] not in NO_CURRENT])):
            if part:
                lines += table(part, first)
    return lines
