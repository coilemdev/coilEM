"""Air-gap shear stress, active mass and torque per mass of a solved motor.

These are the numbers motors of different sizes are compared by. They are
arithmetic on a finished result: areas come from the solved mesh, densities
from the material catalogue, and torque from the run's own average.

Active mass is the stator steel, rotor steel, magnets and winding (end turns
included). A shaft, housing, bearings, insulation and any part the model does
not draw are left out. Steel counts as solid over the stack, as iron loss does.
"""

from __future__ import annotations

import math

import numpy as np

from backend.iron_loss import LOSS_GRADES
from backend.material_catalog import CONDUCTOR_PROPERTIES, MAGNET_PROPERTIES, STEEL_ANALYSIS_PROPERTIES
from backend.models import MotorConfig
from backend.models.field import FieldLinePlot
from backend.models.result import MotorSizing, SolveResult
from backend.rotor_layout import is_outer_rotor

# M350-50A's density (backend/iron_loss.py), for a custom steel whose file declares none.
_ASSUMED_STEEL_DENSITY_KG_M3 = 7650.0
# Below this peak current a run has no working torque to compare.
_NO_CURRENT_A = 1e-9


def _part(region: str) -> str | None:
    if region == "magnet_pocket_air":
        return None
    for prefix in ("stator", "rotor", "magnet"):
        if region.startswith(prefix):
            return prefix
    return None


def _steel_density(config: MotorConfig, steel: str) -> tuple[float, bool]:
    """The steel's density and whether it was assumed."""

    if steel in LOSS_GRADES:
        return LOSS_GRADES[steel].coefficients.density_kg_m3, False
    if steel in STEEL_ANALYSIS_PROPERTIES:
        return float(STEEL_ANALYSIS_PROPERTIES[steel]["density_kg_m3"]), False
    custom = config.materials.custom_steels.get(steel)
    table = custom.core_loss if custom is not None else None
    if table is not None:
        return float(table.density_kg_m3), False
    return _ASSUMED_STEEL_DENSITY_KG_M3, True


def _cross_section(plot: FieldLinePlot, outer_rotor: bool) -> tuple[dict[str, float], float] | None:
    """Area of each part over the whole motor in mm², and the mid-gap radius in mm."""

    nodes = np.asarray(plot.nodes_mm or [], dtype=float)
    triangles = np.asarray(plot.triangles or [], dtype=int)
    regions = plot.regions or []
    if not len(nodes) or not len(triangles) or len(regions) != len(triangles):
        return None
    corners = nodes[triangles][:, :, :2]
    first, second = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    areas = np.abs(first[:, 0] * second[:, 1] - first[:, 1] * second[:, 0]) / 2
    parts = np.asarray([_part(region) or "" for region in regions])
    # A sector solve saves one repeating sector: scale it to the full circle.
    span = float(plot.mesh_info.total_span_deg)
    totals = {part: float(areas[parts == part].sum()) * 360.0 / span for part in ("stator", "rotor", "magnet")}
    if not all(totals.values()):
        return None
    radii = np.hypot(corners[:, :, 0], corners[:, :, 1])
    stator, rotor = radii[parts == "stator"], radii[(parts == "rotor") | (parts == "magnet")]
    faces = (stator.max(), rotor.min()) if outer_rotor else (rotor.max(), stator.min())
    return totals, float(sum(faces)) / 2


def motor_sizing(config: MotorConfig, result: SolveResult) -> MotorSizing | None:
    """The sizing record of a solved motor, or None without a saved mesh."""

    plot = result.field_line_plot
    section = _cross_section(plot, is_outer_rotor(config)) if plot is not None else None
    if section is None:
        return None
    areas, radius_mm = section
    stack_mm = config.stator.stack_length_mm

    def solid_kg(area_mm2: float, density_kg_m3: float) -> float:
        return area_mm2 * stack_mm * density_kg_m3 * 1e-9

    stator_density, stator_assumed = _steel_density(config, config.materials.stator_steel)
    rotor_density, rotor_assumed = _steel_density(config, config.materials.rotor_steel)
    magnet = MAGNET_PROPERTIES.get(config.materials.magnet_grade)
    stator_kg = solid_kg(areas["stator"], stator_density)
    rotor_kg = solid_kg(areas["rotor"], rotor_density)
    magnet_kg = solid_kg(areas["magnet"], float(magnet["density_kg_m3"])) if magnet else None

    winding = result.summary.winding_resistance
    winding_kg = None
    if winding is not None:
        # Half the conductors of all slots make the turns; every turn is one mean turn long.
        turns = config.stator.slot_count * winding.conductors_per_slot / 2
        volume_mm3 = turns * winding.mean_turn_length_mm * winding.turn_copper_area_mm2
        winding_kg = volume_mm3 * float(CONDUCTOR_PROPERTIES[winding.conductor]["density_kg_m3"]) * 1e-9

    mass_kg = stator_kg + rotor_kg + magnet_kg + winding_kg if magnet_kg is not None and winding_kg is not None else None
    torque = result.summary.avg_torque_Nm
    metadata = result.solve_metadata
    current = metadata.current_amplitude_A
    if metadata.torque_sweep_computed is False or torque is None or not math.isfinite(torque) or (
        current is not None and current <= _NO_CURRENT_A
    ):
        torque = None
    return MotorSizing(
        airgap_shear_stress_kPa=(
            abs(torque) / (2 * math.pi * radius_mm**2 * stack_mm * 1e-9) / 1000 if torque is not None else None
        ),
        airgap_radius_mm=radius_mm,
        active_mass_kg=mass_kg,
        stator_steel_mass_kg=stator_kg,
        rotor_steel_mass_kg=rotor_kg,
        magnet_mass_kg=magnet_kg,
        winding_mass_kg=winding_kg,
        torque_per_active_mass_Nm_per_kg=abs(torque) / mass_kg if torque is not None and mass_kg else None,
        steel_density_assumed=stator_assumed or rotor_assumed,
    )
