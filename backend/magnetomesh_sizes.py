"""Element sizes for MagnetoMesh.

Torque is decided in the air gap, so the gap is sized by the number of element
layers across it and the steel around it grows coarser with distance. The Gmsh
rules in gmsh_solver.py size both from the stator diameter instead, which gives
a distributed winding fewer than two layers and spends the elements in the yoke.
They stay as they are: the benchmark measured them.

A drawn reference that names its own sizes, such as the Prius Gen 4, keeps them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from backend.models import MotorConfig
from backend.rotor_layout import is_outer_rotor


@dataclass(frozen=True)
class MeshLevel:
    gap_layers: float
    #: Fewest elements along the gap in one slot pitch, for a gap wide enough that its layers alone would be coarse.
    pitch_elements: float
    #: Largest element, as a part of the motor's outside diameter.
    bulk: float
    #: Growth of the element size per millimetre away from a feature.
    growth: float
    #: Element at a magnet or slot corner, as a part of the element in the gap.
    corner: float
    #: Element at the corners of a buried magnet, and in the wider patch around them,
    #: as parts of the steel bridge beside them.
    pocket_core: float
    pocket_patch: float


LEVELS: dict[str, MeshLevel] = {
    "coarse": MeshLevel(2.6, 14.0, 0.045, 0.8, 0.7, 0.08, 0.30),
    # Flat-backed magnets need enough gap layers to keep cogging stable as the mesh changes.
    # Growth above 0.3 costs more accuracy than the elements it saves, most of all in the torque ripple of a distributed winding.
    "normal": MeshLevel(4.5, 31.0, 0.0234, 0.3, 0.5, 0.07, 0.20),
    # Intermediate gap resolution for checking convergence before Very fine.
    "fine": MeshLevel(6.25, 43.0, 0.0153, 0.3, 0.2, 0.05, 0.14),
    "very_fine": MeshLevel(8.66, 60.0, 0.010, 0.3, 0.2, 0.035, 0.10),
}
#: Reach of the two pocket fields, as parts of the bridge. The leakage flux through this steel
#: sets the torque of a buried-magnet rotor; past it the elements may grow quickly.
_POCKET_CORE_REACH = 0.3
_POCKET_PATCH_REACH = 1.5
_POCKET_GROWTH = 0.9
#: A full circle keeps at least this many elements, which keeps its area within 0.4 %.
_CIRCLE_ELEMENTS = 40


@dataclass(frozen=True)
class SizeField:
    """``size_mm`` up to ``reach_mm`` from a feature, then growing to the bulk size at ``end_mm``."""

    feature: str  # "gap", "magnet_corner", "slot_corner" or "shaft"
    size_mm: float
    reach_mm: float
    end_mm: float


def mesh_level(density: str | None) -> MeshLevel:
    return LEVELS[density or "normal"]


def bulk_size_mm(config: MotorConfig, density: str | None) -> float:
    bulk = max(config.stator.OD_mm, config.rotor.OD_mm) * mesh_level(density).bulk
    largest = config.solve_params.largest_element_mm if config.solve_params else None
    return min(bulk, largest) if largest else bulk


def gap_size_mm(config: MotorConfig, density: str | None, gap_mm: float) -> float:
    level = mesh_level(density)
    bore = config.stator.OD_mm if is_outer_rotor(config) else config.stator.ID_mm
    pitch = math.pi * bore / config.stator.slot_count
    return min(gap_mm / level.gap_layers, pitch / level.pitch_elements)


def _bridge_mm(config: MotorConfig) -> float:
    """The thin steel between a buried magnet and the rotor surface."""
    rotor = config.rotor
    if rotor.ipm_topology == "v_shape":
        return rotor.outer_bridge_thickness_mm
    if rotor.ipm_topology == "pyleecan_holem50":
        return rotor.holem50_h1_mm
    return rotor.bridge_thickness_mm


def size_fields(
    config: MotorConfig,
    density: str | None,
    *,
    gap_mm: float,
    shaft_radius_mm: float = 0.0,
    slot_tip_mm: float | None = None,
    scale: float = 1.0,
) -> list[SizeField]:
    """The size fields of one mesh.

    ``slot_tip_mm`` is the element at the slot corners of a stator facing flat-backed
    magnets. ``scale`` makes every feature finer, for the rotor loss mesh.
    """
    level = mesh_level(density)
    bulk = bulk_size_mm(config, density)

    def field(feature: str, size: float, reach: float, growth: float = level.growth) -> SizeField:
        size = min(size * scale, bulk)
        return SizeField(feature, size, reach, reach + max((bulk - size) / growth, 1.0e-6))

    gap = gap_size_mm(config, density, gap_mm)
    corner = gap * level.corner * (0.5 if config.solve_params.corner_refinement else 1.0)
    # A corner's field ends before the middle of the gap. The points of the circle there stay evenly
    # spaced, so neither the slots nor the poles leave their pattern in the cogging torque.
    corner_growth = max(level.growth, (gap - corner) / max(0.45 * gap_mm - corner, 0.1 * gap_mm))
    fields = [
        field("gap", gap, 0.6 * gap_mm),
        field("slot_corner", corner, corner, corner_growth)
        if slot_tip_mm is None
        else field("slot_corner", slot_tip_mm, 1.5 * slot_tip_mm, min(level.growth, 0.3)),
    ]
    if str(config.topology).upper() == "IPM":
        # A design may leave next to no bridge; the elements there stop at a part of the gap's.
        bridge = max(_bridge_mm(config), gap)
        fields.append(field("magnet_corner", level.pocket_core * bridge, _POCKET_CORE_REACH * bridge))
        fields.append(field("magnet_corner", level.pocket_patch * bridge, _POCKET_PATCH_REACH * bridge, _POCKET_GROWTH))
    else:
        fields.append(field("magnet_corner", corner, corner, corner_growth))
    if shaft_radius_mm > 0.0:
        fields.append(field("shaft", 2.0 * math.pi * shaft_radius_mm / _CIRCLE_ELEMENTS, 0.0))
    return fields
