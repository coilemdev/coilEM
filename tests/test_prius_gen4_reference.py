"""The fourth-generation Prius reference (Energies 2024, 17(19), 4796) on the normal geometry, preview and mesh path."""
from __future__ import annotations

import copy
import json
import math
import shutil
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.geometry_ir import build_geometry_ir, slot_layer_assignments
from backend.gmsh_solver import GMSH_AVAILABLE
from backend.magneto2d_adapter import MAGNETO2D_BINARY
from backend.models import MotorConfig
from backend.reference_models import prius_gen4, reference_model

CONFIG = json.loads(Path("backend/reference_models/prius_gen4_energies_2024_config.json").read_text(encoding="utf-8"))
POLE_AREA_MM2 = math.pi * 107.5**2 / 8

requires_solver = pytest.mark.skipif(
    not GMSH_AVAILABLE or not (Path(MAGNETO2D_BINARY).exists() or shutil.which("cargo")),
    reason="Gmsh and a Magneto2D binary or Cargo are required",
)


def config(**solve_params) -> MotorConfig:
    raw = copy.deepcopy(CONFIG)
    raw["solve_params"].update(solve_params)
    return MotorConfig.model_validate(raw)


def turned(point, degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return (c * point[0] - s * point[1], s * point[0] + c * point[1])


def test_reference_is_registered_without_a_case():
    cfg = config()
    assert (cfg.topology, cfg.rotor_layout, cfg.reference_case) == ("IPM", "inner", None)
    reference = reference_model(cfg)
    assert (reference.reference_id, reference.label) == ("prius_gen4_energies_2024", "Prius Gen 4")
    assert not reference.owns_flux_linkage
    raw = copy.deepcopy(CONFIG)
    raw["reference_case"] = "prius-2004-loaded-torque-v1"
    with pytest.raises(ValidationError):
        MotorConfig.model_validate(raw)


@pytest.mark.parametrize(("section", "field", "value"), [
    ("stator", "slot_count", 36), ("stator", "stack_length_mm", 60.0), ("rotor", "magnet_width_mm", 15.0),
    ("winding", "turns_per_coil", 9), ("materials", "magnet_grade", "N42"), ("materials", "stator_steel", "M350-50A"),
])
def test_pinned_design_rejects_edits(section, field, value):
    raw = copy.deepcopy(CONFIG)
    raw[section][field] = value
    with pytest.raises(ValidationError):
        MotorConfig.model_validate(raw)


def test_source_asset_carries_its_citation_and_licence():
    asset = prius_gen4.source()
    assert asset["source"]["doi"] == "10.3390/en17194796"
    assert asset["source"]["license"] == "CC BY 4.0"
    assert "Gierczynski" in asset["attribution"] and "CC BY 4.0" in asset["attribution"]
    assert "coilEM" in asset["modification_notice"]
    assert prius_gen4.geometry_asset_sha256() == prius_gen4.ASSET_SHA256
    areas = asset["areas_mm2"]
    # One pole of the drawing: iron, air gap and shaft as measured from the published file.
    assert areas["pole_sector"] == pytest.approx(POLE_AREA_MM2, rel=1e-12)
    assert (areas["stator_iron"], areas["rotor_iron"]) == pytest.approx((2063.3482, 1293.9610), abs=1e-4)


def test_drawing_lowers_to_the_expected_regions():
    ir = build_geometry_ir(config(), rotor_angle_deg=0.0)
    assert (ir.topology, ir.pole_count, ir.slot_count, ir.metadata["magnets_per_pole"]) == ("IPM", 8, 48, 3)
    assert Counter(region.kind for region in ir.regions) == {
        "StatorYoke": 1, "Airgap": 1, "SlotWinding": 48, "RotorCore": 1, "Shaft": 1, "Magnet": 24,
        # air: 48 slots around the conductors, 24 magnet pockets, and per pole 3 holes and 4 surface notches
        "FluxBarrier": 48 + 8 * 7, "MagnetPocketAir": 24,
    }
    assert ir.validation_report().issues == ()
    assert sum(region.area_mm2 for region in ir.regions) == pytest.approx(8 * POLE_AREA_MM2, rel=1e-12)
    by_id = {region.region_id: region for region in ir.regions}
    areas = prius_gen4.source()["areas_mm2"]
    assert by_id["stator_yoke"].area_mm2 == pytest.approx(8 * areas["stator_iron"], rel=1e-12)
    assert by_id["rotor_core"].area_mm2 == pytest.approx(8 * areas["rotor_iron"], rel=1e-12)
    assert by_id["shaft"].area_mm2 == pytest.approx(math.pi * 23.5**2, rel=1e-12)
    assert by_id["airgap"].area_mm2 == pytest.approx(math.pi * (70.85**2 - 70.2**2), rel=1e-12)
    assert {round(by_id[f"magnet_{i}"].area_mm2, 9) for i in range(24)} == {48.28}
    assert {round(by_id[f"slot_winding_{i}"].area_mm2, 4) for i in range(48)} == {64.5844}
    assert by_id["slot_air_0"].motion_group == "stationary" and by_id["rotor_hole_air_0"].motion_group == "rotor"


def test_magnet_corners_are_the_published_ones_turned_onto_the_pole_axis():
    surfaces = {s["label"]: s for s in prius_gen4.source()["rotor"]["surfaces"] if s["role"] == "magnet"}
    assert {tuple(round(v, 9) for v in s["size_mm"]) for s in surfaces.values()} == {(14.2, 3.4)}
    ir = build_geometry_ir(config(), rotor_angle_deg=0.0)
    drawn = {
        (round(p.x_mm, 6), round(p.y_mm, 6))
        for region in ir.regions if region.region_id in {"magnet_0", "magnet_1", "magnet_2"}
        for loop in region.loops for p in loop.points_mm
    }
    for surface in surfaces.values():
        for corner in surface["corners"]:
            x, y = turned(corner, prius_gen4.ROTOR_TURN_DEG)
            assert (round(x, 6), round(y, 6)) in drawn


def test_turned_stator_carries_the_generic_winding_map():
    cfg = config()
    sides = Counter()
    for region in build_geometry_ir(cfg, rotor_angle_deg=0.0).regions:
        if region.kind == "SlotWinding":
            _, phase, direction, slot = region.source_group.split(":")
            expected = slot_layer_assignments(cfg, int(slot.removeprefix("slot")))[0]
            assert (phase, direction) == (expected.phase, expected.direction)
            sides[phase, direction] += 1
    assert set(sides.values()) == {8}
    # 8 conductors in each of 16 slots per phase, in series: the paper's 64 turns per phase.
    assert cfg.winding.turns_per_coil * 16 // 2 == 64


@pytest.mark.parametrize("angle", [0.0, 10.0])
def test_pole_zero_is_north_on_the_rotor_axis(angle):
    ir = build_geometry_ir(config(), rotor_angle_deg=angle)
    magnets = [region for region in ir.regions if region.kind == "Magnet"]
    assert [m.source_group.split(":")[1] for m in magnets[:6]] == ["N", "N", "N", "S", "S", "S"]
    axis = (math.cos(math.radians(angle)), math.sin(math.radians(angle)))

    def centre(region):
        points = region.loops[0].points_mm
        return (sum(p.x_mm for p in points) / len(points), sum(p.y_mm for p in points) / len(points))

    # The centre magnet sits on the pole axis and points along it; the side magnets lean 60 degrees to either side.
    middle = min(magnets[:3], key=lambda m: abs(centre(m)[0] * axis[1] - centre(m)[1] * axis[0]))
    assert middle.magnetization_xy == pytest.approx(axis)
    leans = sorted(round(math.degrees(math.acos(m.magnetization_xy[0] * axis[0] + m.magnetization_xy[1] * axis[1]))) for m in magnets[:3])
    assert leans == [0, 60, 60]
    south = min(magnets[3:6], key=lambda m: abs(math.hypot(*centre(m)) - math.hypot(*centre(middle))))
    assert south.magnetization_xy == pytest.approx(turned((-1.0, 0.0), angle + 45.0))


def test_magnet_temperature_is_one_of_the_papers_two():
    from backend.magnet_temperature import solve_magnet_br_scale

    # 20 C: the back-EMF test and its fitted remanence. 40 C: the torque tests (-0.12 %/K).
    assert solve_magnet_br_scale(config(magnet_temperature_C=20)) == pytest.approx(1.0)
    assert solve_magnet_br_scale(config(magnet_temperature_C=40)) == pytest.approx(0.976)
    assert 1.2843 * 0.976 == pytest.approx(1.2534, abs=1e-3)
    with pytest.raises(ValidationError, match="20 or 40"):
        config(magnet_temperature_C=60)
    assert prius_gen4.solver_overrides(config(magnet_temperature_C=40), False)["COILEM_MAGNET_BR_SCALE"] == repr(0.976)
    assert prius_gen4.solver_overrides(config(magnet_temperature_C=40), True)["COILEM_MAGNET_BR_SCALE"] == "0"


def test_steel_curve_is_the_published_one_with_the_stacking_factor_folded_in():
    cfg = config()
    steel = cfg.materials.custom_steels[cfg.materials.stator_steel]
    assert cfg.materials.rotor_steel == cfg.materials.stator_steel
    published = prius_gen4.source()["steel"]["bh_points_T_A_per_m"]
    assert len(published) == 27 and published[0] == [0.0, 0.0]
    mu0 = 4e-7 * math.pi
    assert len(steel.bh_curve) == len(published)
    for (b, h), (b_model, h_model) in zip(published, steel.bh_curve):
        assert h_model == pytest.approx(h)
        assert b_model == pytest.approx(0.97 * b + 0.03 * mu0 * h, rel=1e-9, abs=1e-12)


def test_missing_iron_loss_names_the_steel_and_not_its_content_key():
    from backend.iron_loss import iron_loss_unavailable_reason

    # The paper gives the steel's B-H curve and no loss table, so the reference has no iron loss.
    reason = iron_loss_unavailable_reason(config(), [])
    assert reason.startswith("No loss data for Prius Gen 4 27HF1500;")
    assert "custom:" not in reason


def test_hairpin_conductor_is_a_round_wire_of_the_same_area():
    from backend.winding_resistance import winding_resistance

    slot = prius_gen4.source()["stator"]["slots"][0]
    assert slot["conductor_area_mm2"] / 8 == pytest.approx(prius_gen4.CONDUCTOR_AREA_MM2, abs=1e-6)
    assert math.pi * prius_gen4.WIRE_DIAMETER_MM**2 / 4 == pytest.approx(prius_gen4.CONDUCTOR_AREA_MM2, rel=1e-4)
    resistance = winding_resistance(config())
    assert (resistance.series_turns_per_phase, resistance.parallel_paths) == (64, 1)
    assert resistance.fits and resistance.copper_fill == pytest.approx(8 * prius_gen4.CONDUCTOR_AREA_MM2 / 64.5844, rel=1e-4)
    # The end turns add to the copper inside the 48 slots.
    in_slots = 1.72e-8 * 64 * 2 * CONFIG["stator"]["stack_length_mm"] / (prius_gen4.CONDUCTOR_AREA_MM2 * 1e-3)
    assert resistance.phase_resistance_20C_ohm > in_slots
    assert "hairpin" in " ".join(resistance.notes).lower() and "Pyleecan" not in " ".join(resistance.notes)


def test_preview_is_clean_and_colours_three_magnets_as_one_pole():
    from backend.preview import generate_preview

    preview = generate_preview(config())
    assert preview.validation_errors == []
    assert preview.metadata["airgap_mm"] == pytest.approx(0.65)
    magnets = Counter(region.region_type for region in preview.regions if region.region_type.startswith("magnet_"))
    # Three magnets share each pole's name and colour.
    assert magnets == {f"magnet_{'ns'[pole % 2]}_{pole}": 3 for pole in range(8)}
    fills = {region.region_type: region.fill for region in preview.regions if region.region_type.startswith("magnet_")}
    assert fills["magnet_n_0"] == fills["magnet_n_2"] != fills["magnet_s_1"]


@pytest.mark.skipif(not GMSH_AVAILABLE, reason="requires Gmsh")
def test_native_mesh_keeps_every_region_of_one_pole():
    from backend.gmsh_solver import run_gmsh_mesh_preview

    mesh = run_gmsh_mesh_preview(config(symmetry="auto"), rotor_angle_deg=0.0)
    info = mesh["mesh_info"]
    assert (info["sector"]["repeats"], info["sector"]["anti_periodic"], info["sector"]["slots"]) == (8, True, 6)
    counts = Counter(mesh["solve_mesh_artifact"]["element_region_ids"])
    kinds = Counter(name.rstrip("0123456789").rstrip("_") for name in counts)
    assert kinds["magnet"] == 3 and kinds["slot_winding"] == 6 and kinds["magnet_pocket_air"] == 3
    assert {"stator_yoke", "airgap", "rotor_core", "shaft"} <= set(counts)
    assert 12_000 < info["num_triangles"] < 25_000
    # The stator is cut on the drawing's own point in the middle of a tooth face. The drawn conductors sit
    # 6 um off their slot's centre line; a cut placed from them left an element edge that long on every tooth.
    assert math.remainder(info["sector"]["first_tooth_deg"] - prius_gen4.STATOR_TURN_DEG, 360 / 48) == pytest.approx(0.0, abs=1e-9)


def test_one_pole_cut_uses_the_tooth_centre_the_drawing_names():
    from backend import sector_geometry

    ir = build_geometry_ir(config())
    from_windings = sector_geometry._stator_cut_angle(ir)
    cut = sector_geometry._snap_stator_cut(ir, from_windings)
    assert math.remainder(cut - math.radians(prius_gen4.STATOR_TURN_DEG), 2 * math.pi / 48) == pytest.approx(0.0, abs=1e-12)
    # The winding regions alone put the cut 6 um to one side of that point on the bore.
    assert abs(cut - from_windings) * 70.85 == pytest.approx(0.0061, abs=0.0005)
    unnamed = replace(ir, metadata={key: value for key, value in ir.metadata.items() if key != "stator_tooth_centre_rad"})
    assert sector_geometry._snap_stator_cut(unnamed, from_windings) == from_windings


@pytest.mark.weekly
@pytest.mark.skipif(not GMSH_AVAILABLE, reason="requires Gmsh")
@pytest.mark.parametrize("corner_refinement", [False, True])
def test_every_mesh_level_meshes_one_pole_without_sliver_elements(corner_refinement):
    from backend.gmsh_solver import run_gmsh_mesh_preview

    sizes = []
    for level in ("coarse", "normal", "fine", "very_fine"):
        mesh = run_gmsh_mesh_preview(config(symmetry="auto", mesh_density=level, corner_refinement=corner_refinement), rotor_angle_deg=0.0)
        assert mesh["mesh_qa"]["min_triangle_quality"] > 0.05, level
        sizes.append(mesh["mesh_info"]["num_triangles"])
    assert sizes == sorted(sizes) and sizes[0] < 15_000 and sizes[-1] < 60_000


@pytest.mark.weekly
@pytest.mark.skipif(not GMSH_AVAILABLE, reason="requires Gmsh")
def test_full_motor_mesh_runs_from_about_a_hundred_thousand_elements_to_under_half_a_million():
    from backend.gmsh_solver import run_gmsh_mesh_preview

    coarse, finest = (run_gmsh_mesh_preview(config(mesh_density=level), rotor_angle_deg=0.0)["mesh_info"]["num_triangles"]
                      for level in ("coarse", "very_fine"))
    assert 80_000 < coarse < 120_000
    assert 380_000 < finest < 500_000


def test_drawing_names_its_own_element_sizes():
    from backend import gmsh_solver

    # Every pocket of the drawing is filleted, so the 0.15 mm patch a V-shape rotor gets at its magnet corners
    # would cover each pocket whole and make the mesh needlessly large.
    assert config().rotor.ipm_topology == "v_shape"
    patches = {level: gmsh_solver._magnet_corner_patch(config(mesh_density=level))[:3] for level in prius_gen4.MESH_LEVELS}
    assert patches == {"coarse": (1.0, 1.5, 2.0), "normal": (0.6, 1.5, 2.0), "fine": (0.3, 1.5, 2.0), "very_fine": (0.3, 1.5, 2.0)}
    assert gmsh_solver._gmsh_mesh_size_metadata(config(), 2.5)["gmsh_v_shape_corner_patch_mm"] == {"size": 0.6, "radius": 1.5}
    plain = 215.0 * 0.015
    assert gmsh_solver._base_lc_mm(config(), "coarse") == pytest.approx(1.8 * plain)
    assert gmsh_solver._base_lc_mm(config(), "very_fine") == pytest.approx(1.4 * 0.3 * plain)


def test_export_tool_reproduces_the_pinned_config():
    from tools.export_prius_gen4_reference import reference_config

    assert reference_config() == CONFIG


@requires_solver
def test_peak_torque_point_solves_and_hotter_magnets_give_less_torque():
    from backend import client as coilem

    point = coilem.OperatingPoint(
        current_A=prius_gen4.PEAK_TORQUE_CURRENT_A, current_angle_deg=prius_gen4.PEAK_TORQUE_GAMMA_DEG,
        speed_rpm=550.0, current_convention="peak",
    )
    cold, result = (coilem.solve(copy.deepcopy(CONFIG), point, analyses=["torque"], quality="quick", mesh="coarse",
                                 solve_params={"symmetry": "auto", "magnet_temperature_C": celsius}) for celsius in (20, 40))
    # The paper's peak-torque point: id -202.7 A, iq 146.3 A.
    assert (result.dq.i_d_A, result.dq.i_q_A) == pytest.approx((-202.7, 146.3), abs=0.05)
    assert cold.average_torque_Nm > result.average_torque_Nm > 0.0
    # The drawing has teeth and yoke in one part: the yoke value covers the whole stator.
    assert result.peak_flux_density_teeth_T is None
    assert 1.6 < result.peak_flux_density_yoke_T < 2.1
