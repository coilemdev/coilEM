"""Shape eligibility and dimensions shared by validation, placement and drawing."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Shape:
    part: Literal["magnet", "slot"]
    record: str | None = None
    # Bump when the shape's parameters change meaning or it draws a different
    # outline for the same parameters. tests/fixtures/geometry_reference.json
    # pins each version's outlines.
    version: str = "1"
    # What warnings call the shape, in the app's words.
    label: str = ""

    @property
    def status(self):
        return "qualified" if self.record else "experimental"


SHAPES = {
    "arc": Shape("magnet", "A-F 1.10.0 @ 5e6fab283d165dc9e2ccec7e1a477c7080a993c4", label="arc magnets"),
    "bread_loaf": Shape("magnet", label="bread-loaf magnets"),
    "rectangular": Shape("magnet", label="rectangular magnets"),
    # An arc magnet with rotor steel between neighbouring magnets (rotor.magnet_mounting = "inset").
    "inset_arc": Shape("magnet", label="inset magnets"),
    # Legacy wire id for the two independent widths (Tapered tooth in the UI).
    "parallel_tooth": Shape("slot", "A-F 1.10.0 @ 5e6fab283d165dc9e2ccec7e1a477c7080a993c4", label="tapered teeth"),
    "constant_width_tooth": Shape("slot", label="parallel teeth"),
    "parallel_slot": Shape("slot", label="parallel slots"),
    "round_bottom": Shape("slot", label="round-bottom slots"),
}


def magnet_shape_id(rotor) -> str:
    """The registry name of a surface-magnet rotor's drawing: its magnet shape, or inset_arc."""
    if getattr(rotor, "magnet_mounting", "surface") == "inset":
        return "inset_arc"
    return rotor.magnet_shape


def require_experimental(name: str) -> None:
    """Refuse something that has no qualification record unless experimental geometry is switched on."""
    if os.getenv("COILEM_EXPERIMENTAL_SHAPES") != "1":
        raise ValueError(f"{name} is experimental. Set COILEM_EXPERIMENTAL_SHAPES=1 to enable experimental geometry.")


def require_enabled(name: str) -> None:
    if name not in SHAPES:
        raise ValueError(f"Unknown geometry shape {name!r}.")
    if SHAPES[name].status == "experimental":
        require_experimental(name)


def radially_magnetized(rotor) -> bool:
    """Whether a rotor's arc magnets are magnetized along the radius (rotor.magnetization = "radial")."""
    return getattr(rotor, "magnetization", "parallel") == "radial"


def experimental_warning(config):
    found = shape_metadata(config)
    names = []
    for part in ("slot", "magnet"):
        entry = found.get(part)
        if entry and entry["status"] == "experimental":
            label = SHAPES[entry["id"]].label
            names.append(f"{label} with radial magnetization" if entry.get("magnetization") == "radial" else label)
    if not names:
        return []
    text = ", ".join(names)
    return [f"Experimental geometry: {text[0].upper()}{text[1:]}"]


def shape_metadata(config):
    """What drew and meshed a design, stored with its solve result.

    ``slot`` and, for SPM, ``magnet`` name the shape, its qualification status,
    its version and the code that drew it: the product's analytic drawing or
    the shared builders. ``mesh`` names the mesher and its sizing-rule version.
    """
    from backend.geometry_ir_from_config import draws_with_shared_builders
    from backend.mesh_generator import effective_mesh_generator
    from backend.mesh_policy import mesh_policy_version

    names = [config.stator.slot_shape]
    if config.topology == "SPM":
        names.append(magnet_shape_id(config.rotor))
    drawing = "builders" if draws_with_shared_builders(config) else "analytic"
    found = {SHAPES[n].part: {"id": n, "status": SHAPES[n].status, "version": SHAPES[n].version, "drawing": drawing}
             for n in names}
    if config.topology == "SPM" and radially_magnetized(config.rotor):
        # The same outline with a different field in the magnets. Radial magnets have no record yet.
        found["magnet"] |= {"magnetization": "radial", "status": "experimental"}
    # The mesher that runs, which COILEM_MESHER can choose for a design that names Gmsh.
    mesher = effective_mesh_generator(config)
    density = getattr(config.solve_params, "mesh_density", None)
    found["mesh"] = {"id": mesher, "status": "experimental" if mesher == "triangle" else "qualified",
                     "version": mesh_policy_version(mesher, density)}
    return found


# A flat-backed magnet needs a side, and room beside the next magnet's corner: below these the mesh has slivers.
MIN_MAGNET_EDGE_MM = 0.1
MIN_BLOCK_GAP_MM = 0.05


@dataclass(frozen=True)
class SurfaceProfile:
    seat: str
    back: float
    iron_radius: float
    half_width: float
    edge: float
    front_radius: float | None
    envelope: float
    interface: float


def surface_profile(*, outer: bool, radius: float, poles: int, width: float, thickness: float,
                    shape: str, edge: float | None, seat: str | None) -> SurfaceProfile:
    """Local coordinates have x along the pole axis and y across the block.

    The nominal radius and centre thickness fix the same minimum clearance
    as an arc magnet. Fit the block inside that envelope, then derive the
    iron behind its back. No steel lip or recess covers a magnet side.
    """
    seat = seat or ("round" if outer else "flat")
    if width <= 0 or seat not in ("flat", "round"):
        raise ValueError("A flat-backed magnet needs positive width and a flat or round seat.")
    h = width / 2
    if h >= radius:
        raise ValueError(f"Magnet width must be below {2 * radius:g} mm to fit the rotor.")
    front_radius = None
    if shape == "bread_loaf":
        if edge is None or not 0 < edge < thickness:
            raise ValueError(f"bread_loaf edge thickness must be positive and below {thickness:g} mm. "
                             "Use rectangular for equal thickness.")
        if edge < MIN_MAGNET_EDGE_MM - 1e-9:
            raise ValueError(f"bread_loaf edge thickness must be at least {MIN_MAGNET_EDGE_MM:g} mm, got {edge:g} mm.")
        rise = thickness - edge
        if rise >= h:
            raise ValueError(f"The front arc cannot reach that edge. Centre minus edge thickness must be below {h:g} mm.")
        front_radius = (h*h + rise*rise) / (2*rise)
    elif shape == "rectangular" and edge is None:
        edge = thickness
    else:
        raise ValueError("Only bread_loaf magnets use magnet_edge_thickness_mm.")
    # A convex circular face has its radial extrema on the axis or at the
    # edges. The face centre always governs on an outer rotor. On an inner
    # rotor a shallow crown (including a rectangle) is corner-limited.
    envelope = radius - thickness if outer else radius + thickness
    back = radius if outer else min(radius, math.sqrt(envelope**2 - h**2) - edge)
    iron_radius = back if seat == "round" and not outer else math.hypot(back, h)
    narrow = back - edge if outer else back
    if narrow <= 0 or math.atan2(h, narrow) >= math.pi / poles:
        raise ValueError(f"Magnet is wider than its pole. Half-angle must be below {180/poles:g} degrees.")
    # The sides are parallel, so neighbours come closest at the corners nearest the shaft.
    corner_gap = 2 * (narrow * math.sin(math.pi / poles) - h * math.cos(math.pi / poles))
    if corner_gap < MIN_BLOCK_GAP_MM - 1e-9:
        raise ValueError(f"The corners of neighbouring magnets are {corner_gap:.3f} mm apart. "
                         f"Leave at least {MIN_BLOCK_GAP_MM:g} mm: reduce magnet width.")
    # Keep the sliding circle strictly clear of tangent points and corners.
    # The thin strip between it and the block is still air, moving with the rotor.
    interface = envelope + (-0.05 if outer else 0.1)
    return SurfaceProfile(seat, back, iron_radius, h, edge, front_radius, envelope, interface)


def profile_for(config) -> SurfaceProfile:
    r = config.rotor
    outer = config.rotor_layout == "outer"
    profile = surface_profile(outer=outer, radius=(r.ID_mm if outer else r.OD_mm)/2,
                              poles=r.pole_count, width=r.magnet_width_mm, thickness=r.magnet_thickness_mm,
                              shape=r.magnet_shape, edge=r.magnet_edge_thickness_mm, seat=r.magnet_seat)
    if outer and r.OD_mm / 2 <= profile.iron_radius + 1:
        raise ValueError(f"Leave over 1 mm of rotor iron behind magnet corners. "
                         f"Outer diameter must exceed {2*(profile.iron_radius+1):g} mm.")
    return profile
