"""Mesh a round or a linear Halbach array with MagnetoMesh and pose its field problem.

Both arrays are drawn from the same few parts: magnets, the air between them,
and one air region around them whose outer edge carries A_z = 0. Element sizes
follow what a curve is (a magnet edge, a corner, the outer edge), never which
segment it belongs to, so equal segments get equal meshes.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from backend.magnetomesh_native import generate_raw_mesh_native
from backend.mesh_policy import MAGNETOMESH_MESH_POLICY_VERSION

from .geometry import PlanarEmGeometryArtifact
from .linear_geometry import LinearPlanarGeometryArtifact
from .linear_models import LinearHalbachArrayConfig
from .models import HalbachArrayConfig

# Corners closer than this are one point: neighbours compute the same corner twice.
_SNAP_MM = 1.0e-6
# A gap between magnets narrower than this is a rounding error, not a gap.
_SLIVER_MM = 1.0e-4
# The drawn element size as a share of the requested one, and a corner's share of that. Both ends of a magnet's edge are
# corners, so its whole outline gets the corner size. Over nine arrays these keep the magnets' reverse field (99th
# percentile) within 1.1 % of a mesh about ten times as fine.
_ELEMENT_SHARE = 0.55
_CORNER_SHARE = 0.75
# Keeps the polygon that stands for the outer circle within 0.2 % of its area.
_MIN_CIRCLE_NODES = 72


class HalbachMeshError(ValueError):
    """A Halbach geometry could not be turned into a complete mesh."""


@dataclass(frozen=True)
class HalbachMesh:
    kind: str
    nodes_mm: tuple[tuple[float, float], ...]
    triangles: tuple[tuple[int, int, int], ...]
    element_region_ids: tuple[str, ...]
    outer_boundary_nodes: tuple[int, ...]
    physical_groups: dict[str, dict[str, Any]]
    feature_physical_groups: dict[str, dict[str, Any]]
    mesh_info: dict[str, Any]
    mesh_qa: dict[str, Any]
    mesh_hash: str
    geometry_time_ms: float
    mesh_generation_time_ms: float
    mesh_time_ms: float

    def preview_payload(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "version": "1.0",
            "nodes_mm": [list(node) for node in self.nodes_mm],
            "triangles": [list(triangle) for triangle in self.triangles],
            "regions": list(self.element_region_ids),
            "outer_boundary_nodes": list(self.outer_boundary_nodes),
            "physical_groups": self.physical_groups,
            "feature_physical_groups": self.feature_physical_groups,
            "mesh_info": self.mesh_info,
            "mesh_qa": self.mesh_qa,
            "mesh_hash": self.mesh_hash,
            "timings_ms": self.timings_ms(),
        }

    def timings_ms(self) -> dict[str, float]:
        return {
            "mesh_geometry": self.geometry_time_ms,
            "mesh_generation": self.mesh_generation_time_ms,
            "mesh_total": self.mesh_time_ms,
        }


def canonical_json_bytes(payload: Any) -> bytes:
    """Serialize a retained solver artifact exactly as its identity is hashed."""

    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _canonical_hash(payload: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


@dataclass(frozen=True)
class _Sizes:
    interface_mm: float
    corner_mm: float
    far_mm: float


def _interface_and_corner_size(mesh_settings: Any, smallest_magnet_side_mm: float) -> tuple[float, float]:
    """Density may refine the requested number of elements across a magnet, never coarsen it."""
    density = {"coarse": 1.0, "normal": 1.0, "fine": 0.65}[mesh_settings.density]
    requested = smallest_magnet_side_mm / mesh_settings.minimum_elements_across_magnet
    interface = requested * density * _ELEMENT_SHARE
    return interface, interface * (_CORNER_SHARE if mesh_settings.corner_refinement else 1.0)


@dataclass
class _Drawing:
    """Points, curves and surfaces. What two neighbours share is drawn once."""

    points: list[dict[str, Any]] = field(default_factory=list)
    curves: list[dict[str, Any]] = field(default_factory=list)
    loops: list[dict[str, Any]] = field(default_factory=list)
    surfaces: list[dict[str, Any]] = field(default_factory=list)
    region_ids: list[str] = field(default_factory=list)
    _cells: dict[tuple[int, int], int] = field(default_factory=dict)
    _drawn: dict[tuple[int, int, int | None], int] = field(default_factory=dict)

    def point(self, x_mm: float, y_mm: float, size_mm: float | None = None) -> int:
        column, row = round(x_mm / _SNAP_MM), round(y_mm / _SNAP_MM)
        for dx in (0, -1, 1):
            for dy in (0, -1, 1):
                tag = self._cells.get((column + dx, row + dy))
                if tag is not None:
                    return tag
        tag = self._cells[(column, row)] = len(self.points) + 1
        size = {} if size_mm is None else {"lc": size_mm}  # the name MagnetoMesh reads; it ignores any other
        self.points.append({"id": tag, "x": x_mm, "y": y_mm, **size})
        return tag

    def curve(self, start: int, end: int, center: int | None = None) -> int:
        """A line, or the short arc around ``center``; negative when it was drawn the other way round."""
        if (end, start, center) in self._drawn:
            return -self._drawn[(end, start, center)]
        if (start, end, center) not in self._drawn:
            tag = self._drawn[(start, end, center)] = len(self.curves) + 1
            shape = {"kind": "line"} if center is None else {"kind": "arc", "center": center}
            self.curves.append({"id": tag, **shape, "start": start, "end": end})
        return self._drawn[(start, end, center)]

    def surface(self, region_id: str, outline: list[int], *holes: list[int]) -> int:
        """The outline runs anticlockwise, each hole clockwise."""
        loops = []
        for curves in (outline, *holes):
            loops.append(len(self.loops) + 1)
            self.loops.append({"id": loops[-1], "curves": curves})
        self.surfaces.append({"id": len(self.surfaces) + 1, "loops": loops})
        self.region_ids.append(region_id)
        return len(self.surfaces)


def _reversed(curves: list[int]) -> list[int]:
    return [-curve for curve in reversed(curves)]


def _tags(*curves: int) -> set[int]:
    return {abs(curve) for curve in curves}


def generate_halbach_mesh(config: HalbachArrayConfig, geometry: PlanarEmGeometryArtifact) -> HalbachMesh:
    """The full ring, its bore and the air around it."""
    started = time.perf_counter()
    inner_mm, outer_mm, edge_mm = geometry.inner_radius_mm, geometry.outer_radius_mm, geometry.outer_boundary_radius_mm
    interface, corner = _interface_and_corner_size(config.solve.mesh, outer_mm - inner_mm)
    sizes = _Sizes(interface, corner, min(edge_mm / 8.0, max(interface * 5.0, outer_mm / 8.0)))
    drawing = _Drawing()
    center = drawing.point(0.0, 0.0)

    def at(radius_mm: float, angle_deg: float, size_mm: float) -> int:
        angle = math.radians(angle_deg)
        return drawing.point(radius_mm * math.cos(angle), radius_mm * math.sin(angle), size_mm)

    bore: list[int] = []
    rim: list[int] = []
    magnet_rims: set[int] = set()
    magnet_sides: set[int] = set()
    gaps: set[int] = set()
    for region in geometry.regions:
        if region.start_angle_deg is None or region.end_angle_deg is None:
            continue
        width_mm = inner_mm * math.radians(region.end_angle_deg - region.start_angle_deg)
        if region.kind == "gap_air" and width_mm <= _SLIVER_MM:
            raise HalbachMeshError(f"{region.id} is a numerical sliver ({width_mm:g} mm at the bore)")
        inner_start, inner_end = (at(inner_mm, angle, corner) for angle in (region.start_angle_deg, region.end_angle_deg))
        outer_start, outer_end = (at(outer_mm, angle, corner) for angle in (region.start_angle_deg, region.end_angle_deg))
        bore.append(drawing.curve(inner_start, inner_end, center))
        rim.append(drawing.curve(outer_start, outer_end, center))
        sides = drawing.curve(inner_start, outer_start), drawing.curve(inner_end, outer_end)
        surface = drawing.surface(region.id, [rim[-1], -sides[1], -bore[-1], sides[0]])
        if region.kind == "permanent_magnet":
            magnet_rims |= _tags(rim[-1])
            magnet_sides |= _tags(*sides)
        else:
            gaps.add(surface)
    if not bore:
        raise HalbachMeshError("Halbach geometry contains no annular regions")
    drawing.surface("bore_air", bore)
    edge = [
        drawing.curve(at(edge_mm, start, sizes.far_mm), at(edge_mm, start + 90.0, sizes.far_mm), center)
        for start in (0.0, 90.0, 180.0, 270.0)
    ]
    drawing.surface("exterior_air", edge, _reversed(rim))

    interfaces = _tags(*bore, *rim) | magnet_sides
    return _mesh(
        drawing,
        kind="halbach_mesh_preview",
        geometry=geometry,
        sizes=sizes,
        refined=interfaces,
        refined_within_mm=(0.5 * (outer_mm - inner_mm), 3.0 * (outer_mm - inner_mm)),
        edge=edge,
        features={
            "bore_roi_boundary": (1, _tags(*bore)),
            "critical_curve": (1, _tags(*bore) | magnet_rims),
            "material_interface": (1, interfaces),
            "permanent_magnet_edge": (1, magnet_sides),
            "critical_corner": (1, magnet_sides),
            "critical_gap": (2, gaps),
            "far_field": (1, _tags(*edge)),
            "dirichlet_boundary": (1, _tags(*edge)),
        },
        domain_area_mm2=math.pi * edge_mm**2,
        area_tolerance=2.5e-3,
        info={
            **_mesh_settings_info(config.solve.mesh),
            "outer_boundary_radius_mm": edge_mm,
            "sizing_policy": "halbach_tag_driven_v2",
        },
        started=started,
    )


def generate_linear_halbach_mesh(
    config: LinearHalbachArrayConfig, geometry: LinearPlanarGeometryArtifact
) -> HalbachMesh:
    """The row of blocks in a rectangle of air."""
    started = time.perf_counter()
    gap_mm = config.geometry.block_gap
    if 0.0 < gap_mm <= _SLIVER_MM:
        raise HalbachMeshError(f"block_gap is a numerical sliver ({gap_mm:g} mm)")
    smallest_mm = min(config.geometry.block_width, config.geometry.magnet_height)
    wavelength_mm = geometry.metadata["wavelength_mm"]
    left, bottom, right, top = geometry.domain_bounds_mm
    interface, corner = _interface_and_corner_size(config.solve.mesh, smallest_mm)
    span_mm = max(right - left, top - bottom)
    sizes = _Sizes(interface, corner, min(wavelength_mm / 2.0, max(interface * 6.0, span_mm / 24.0)))
    drawing = _Drawing()

    def box(bounds: tuple[float, float, float, float], size_mm: float) -> list[int]:
        """Bottom, right, top and left side, anticlockwise."""
        x0, y0, x1, y1 = bounds
        corners = [drawing.point(x, y, size_mm) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        return [drawing.curve(start, end) for start, end in zip(corners, (*corners[1:], corners[0]))]

    blocks: list[list[int]] = []
    for region in geometry.regions:
        if region.kind == "permanent_magnet":
            blocks.append(box(region.bounds_mm, corner))
            drawing.surface(region.id, blocks[-1])
    if not blocks:
        raise HalbachMeshError("linear Halbach geometry contains no magnets")
    edge = box(geometry.domain_bounds_mm, sizes.far_mm)
    # Blocks that touch leave one hole in the air, blocks with gaps one hole each.
    rows = [[block] for block in blocks] if gap_mm else [blocks]
    drawing.surface("exterior_air", edge, *(
        _reversed([*(block[0] for block in row), row[-1][1], *(block[2] for block in reversed(row)), row[0][3]])
        for row in rows
    ))

    sides = _tags(*(side for block in blocks for side in block))
    corners = {drawing.curves[side - 1][end] for side in sides for end in ("start", "end")}
    return _mesh(
        drawing,
        kind="linear_halbach_mesh_preview",
        geometry=geometry,
        sizes=sizes,
        refined=sides,
        refined_within_mm=(smallest_mm, max(2.0 * smallest_mm, wavelength_mm)),
        edge=edge,
        features={
            "material_interface": (1, sides),
            "permanent_magnet_edge": (1, sides),
            "critical_corner": (0, corners),
            "far_field": (1, _tags(*edge)),
            "dirichlet_boundary": (1, _tags(*edge)),
        },
        domain_area_mm2=(right - left) * (top - bottom),
        area_tolerance=2.5e-6,
        info={
            **_mesh_settings_info(config.solve.mesh),
            "domain_bounds_mm": list(geometry.domain_bounds_mm),
            "outer_padding_factor": config.solve.mesh.outer_padding_factor,
            "sizing_policy": "linear_halbach_tag_driven_v2",
        },
        started=started,
    )


def _mesh_settings_info(settings: Any) -> dict[str, Any]:
    return {
        "mesh_source": "magnetomesh",
        "mesh_version": MAGNETOMESH_MESH_POLICY_VERSION,
        "mesh_density": settings.density,
        "minimum_elements_across_magnet": settings.minimum_elements_across_magnet,
        "corner_refinement": settings.corner_refinement,
    }


def _mesh(
    drawing: _Drawing,
    *,
    kind: str,
    geometry: PlanarEmGeometryArtifact | LinearPlanarGeometryArtifact,
    sizes: _Sizes,
    refined: set[int],
    refined_within_mm: tuple[float, float],
    edge: list[int],
    features: dict[str, tuple[int, set[int]]],
    domain_area_mm2: float,
    area_tolerance: float,
    info: dict[str, Any],
    started: float,
) -> HalbachMesh:
    """Mesh the drawing, name every triangle's region and refuse an incomplete mesh."""
    drawn = time.perf_counter()
    made = generate_raw_mesh_native({
        "points": drawing.points,
        "curves": drawing.curves,
        "loops": drawing.loops,
        "surfaces": drawing.surfaces,
        "fields": [{
            "curves": sorted(refined),
            "size_min": sizes.interface_mm,
            "size_max": sizes.far_mm,
            "dist_min": refined_within_mm[0],
            "dist_max": refined_within_mm[1],
        }],
        "options": {"size_max": sizes.far_mm, "min_circle_nodes": _MIN_CIRCLE_NODES},
    })
    meshed = time.perf_counter()

    # The arcs' center is a point of the drawing, but no corner of a triangle.
    used, corners = np.unique(np.asarray(made["triangles"], dtype=np.int64), return_inverse=True)
    corners = corners.reshape(-1, 3)
    nodes = np.asarray(made["nodes"], dtype=float)[used]
    surface = np.asarray(made["triangle_surface"], dtype=np.int64) - 1
    curve_nodes = dict(made["curve_nodes"])
    on_edge = np.unique([node for curve in _tags(*edge) for node in curve_nodes[curve]])
    outer_boundary_nodes = tuple(np.searchsorted(used, on_edge).tolist())
    region_ids = drawing.region_ids

    a, b, c = (nodes[corners[:, index]] for index in range(3))
    area = 0.5 * ((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0])
    quality = 4.0 * math.sqrt(3.0) * area / sum(np.sum(side**2, axis=1) for side in (b - a, c - b, a - c))
    if area.min() <= 1.0e-14:
        raise HalbachMeshError(f"degenerate triangle in region {region_ids[surface[area.argmin()]]}")
    if {region.id for region in geometry.regions} != set(region_ids):
        raise HalbachMeshError("the drawing does not hold every region of the geometry")
    counts = np.bincount(surface, minlength=len(region_ids))
    if not counts.all():
        raise HalbachMeshError(f"regions without triangles: {[region_ids[i] for i in np.flatnonzero(counts == 0)]}")
    total_area = float(area.sum())
    area_error = abs(total_area - domain_area_mm2) / domain_area_mm2
    if area_error > area_tolerance:
        raise HalbachMeshError(f"mesh area closure exceeds tolerance: {area_error:.3%}")

    physical_groups = {
        region_id: {
            "dimension": 2,
            "tag": tag,
            "name": f"region::{region_id}",
            "entity_tags": [tag],
            "triangle_count": int(counts[tag - 1]),
        }
        for tag, region_id in enumerate(region_ids, 1)
    }
    physical_groups["az_zero"] = {
        "dimension": 1,
        "tag": len(physical_groups) + 1,
        "name": "boundary::az_zero",
        "entity_tags": sorted(_tags(*edge)),
        "node_count": len(outer_boundary_nodes),
    }
    feature_physical_groups = {
        name: {
            "dimension": dimension,
            "tag": len(physical_groups) + number,
            "name": f"feature::{name}",
            "entity_tags": sorted(entities),
        }
        for number, (name, (dimension, entities)) in enumerate(
            ((name, entry) for name, entry in features.items() if entry[1]), 1
        )
    }
    nodes_mm = tuple(map(tuple, nodes.tolist()))
    triangles = tuple(map(tuple, corners.tolist()))
    element_region_ids = tuple(region_ids[index] for index in surface.tolist())
    return HalbachMesh(
        kind=kind,
        nodes_mm=nodes_mm,
        triangles=triangles,
        element_region_ids=element_region_ids,
        outer_boundary_nodes=outer_boundary_nodes,
        physical_groups=physical_groups,
        feature_physical_groups=feature_physical_groups,
        mesh_info={
            **info,
            "num_nodes": len(nodes_mm),
            "num_triangles": len(triangles),
            "interface_size_mm": sizes.interface_mm,
            "corner_size_mm": sizes.corner_mm,
            "far_field_size_mm": sizes.far_mm,
            "sizing_keys": sorted(feature_physical_groups),
        },
        mesh_qa={
            "all_triangles_mapped_once": True,
            "region_triangle_counts": dict(zip(region_ids, counts.tolist())),
            "triangle_area_by_region_mm2": dict(zip(region_ids, np.bincount(surface, weights=area).tolist())),
            "total_mesh_area_mm2": total_area,
            "expected_domain_area_mm2": domain_area_mm2,
            "area_relative_error": area_error,
            "minimum_triangle_area_mm2": float(area.min()),
            "minimum_triangle_quality": float(quality.min()),
            "mean_triangle_quality": float(quality.mean()),
            "physical_group_count": len(physical_groups),
            "feature_group_count": len(feature_physical_groups),
        },
        mesh_hash=_canonical_hash({
            "nodes_mm": nodes_mm,
            "triangles": triangles,
            "element_region_ids": element_region_ids,
            "outer_boundary_nodes": outer_boundary_nodes,
        }),
        geometry_time_ms=(drawn - started) * 1000.0,
        mesh_generation_time_ms=(meshed - drawn) * 1000.0,
        mesh_time_ms=(meshed - started) * 1000.0,
    )


def build_magnetostatic_problem(
    config: HalbachArrayConfig | LinearHalbachArrayConfig,
    geometry: PlanarEmGeometryArtifact | LinearPlanarGeometryArtifact,
    mesh: HalbachMesh,
    *,
    magnet_mu_r: float,
) -> tuple[dict[str, Any], str]:
    """The application-neutral field problem of a meshed array, and its hash."""

    regions = {region.id: region for region in geometry.regions}
    elements: list[dict[str, Any]] = []
    for region_id in mesh.element_region_ids:
        region = regions.get(region_id)
        if region is None:
            raise HalbachMeshError(f"mesh references unknown physical region {region_id!r}")
        magnet = region.kind == "permanent_magnet"
        if magnet and region.magnetization_xy is None:
            raise HalbachMeshError(f"permanent-magnet region {region_id!r} lacks remanence")
        elements.append({
            "material_id": 1 if magnet else 0,
            "current_density_z_a_per_m2": 0.0,
            "remanence_t": list(region.magnetization_xy) if magnet else [0.0, 0.0],
            "pm_source_scale": 1.0,
        })
    problem = {
        "kind": "magnetostatic_problem",
        "version": "1.0",
        "units": {"length": "mm"},
        "mesh": {
            "nodes": [list(node) for node in mesh.nodes_mm],
            "triangles": [list(triangle) for triangle in mesh.triangles],
        },
        "materials": [
            {"kind": "linear", "mu_r": 1.0},
            {"kind": "linear", "mu_r": magnet_mu_r},
        ],
        "elements": elements,
        "boundaries": {
            "dirichlet_az_zero_nodes": list(mesh.outer_boundary_nodes),
            "paired_nodes": [],
            "periodic_penalty": 10_000_000_000.0,
        },
        "options": {
            "linear": {
                "solver": config.solve.linear.solver,
                "pcg_preconditioner": config.solve.linear.pcg_preconditioner,
                "pcg_parallel": False,
                "pcg_residual_check_interval": 8,
                "tolerance": config.solve.linear.tolerance,
                "max_iterations": config.solve.linear.max_iterations,
            }
        },
    }
    return problem, _canonical_hash(problem)
