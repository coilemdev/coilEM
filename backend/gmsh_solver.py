"""Draws the motor for MagnetoMesh and returns the mesh preview and the Magneto2D solve mesh."""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass, field
from typing import Any

from backend import solve_profile
from backend.custom_materials import is_custom_steel_id
from backend.geometry_drawer import (
    MotorGeometry,
    compute_geometry,
)
from backend.geometry_ir import GeometryIRLoop
from backend.geometry_ir_motor import GeometryIR, GeometryIRRegion, build_geometry_ir
from backend.geometry_ir_physics import ExcitationState, MagnetizationModel
from backend.magnetomesh_native import build_mesh_artifact_native
from backend.magnetomesh_shim import active_magnetomesh_recorder, magnetomesh_recorder
from backend.magnetomesh_sizes import bulk_size_mm, gap_size_mm, size_fields
from backend.models import MotorConfig
from backend.reference_models import reference_model
from backend.resources import package_resource
from backend.rotor_layout import is_outer_rotor
from backend.sector_geometry import (
    SECTOR_EDGE_TAG,
    SECTOR_SLOT_PITCH_TAG,
    SectorCurvePair,
    SectorIR,
    SectorUnsupportedError,
    build_sector_ir,
    detect_sector_symmetry,
    rotated_sector_ir,
)
from backend.topology_provenance import build_topology_provenance


class GmshMeshQAError(ValueError):
    """Raised when a design cannot be meshed, or its solve mesh fails the checks."""


#: The shortest arc a sector keeps between its cut and the next join of the shaft circle.
MIN_CUT_ARC_DEG = 1.0


# At some rotor angles a magnet edge meets an air-gap corner, and the two computed
# points differ by under a billionth of a millimetre yet round to different keys.
# MagnetoMesh reads them as a gap in the outline, so they are merged while the
# geometry is built.
_MAGNETOMESH_NEAR_POINT_MM = 1.0e-7


def _mesh_api() -> Any:
    """The recorder this thread draws into. ``build_magnetomesh_ir_request`` opens it."""
    recorder = active_magnetomesh_recorder()
    if recorder is None:
        raise RuntimeError("The geometry can only be built inside magnetomesh_recorder()")
    return recorder


_GMSH_MESH_PROFILE_CONFIG_PATH = package_resource("mesh_profiles", "gmsh_profiles.json")
_GMSH_MESH_PROFILE_CONFIG_REPO_PATH = "backend/mesh_profiles/gmsh_profiles.json"


_IR_KIND_TO_PREVIEW_REGION = {
    "Shaft": "shaft",
    "RotorCore": "rotor_core",
    "Magnet": "magnet",
    "MagnetPocketAir": "magnet_pocket_air",
    "Airgap": "airgap",
    "FluxBarrier": "flux_barrier",
    "SlotWinding": "slot_winding",
    "StatorTooth": "stator_tooth",
    "StatorYoke": "stator_yoke",
}


def _preview_region_for_contract_entry(contract_entry: dict[str, Any]) -> str:
    """Map a physics-contract region to the browser mesh preview tag."""
    kind = str(contract_entry.get("kind") or "")
    base = _IR_KIND_TO_PREVIEW_REGION.get(kind, kind.lower() or "unknown")
    if kind != "Magnet":
        return base
    source = str(contract_entry.get("source_group") or "")
    parts = source.split(":")
    if len(parts) >= 2 and parts[0] == "pm":
        polarity = parts[1].strip().lower()
        if polarity in {"n", "s"}:
            return f"magnet_{polarity}"
    return base


@dataclass
class _GmshGeometryBuilder:
    base_lc_mm: float
    center_tag: int = field(init=False)
    points: dict[tuple[int, int], int] = field(default_factory=dict)
    point_sizes: dict[int, float] = field(default_factory=dict)
    points_by_feature: dict[str, set[int]] = field(default_factory=dict)
    lines: dict[tuple[int, int], int] = field(default_factory=dict)
    arcs: dict[tuple[int, int, int], int] = field(default_factory=dict)
    curves_by_feature: dict[str, set[int]] = field(default_factory=dict)
    surfaces_by_region: dict[str, list[int]] = field(default_factory=dict)
    # Curves an IR segment tags A=0. Only outer-rotor IR tags them; inner
    # rotors keep the stator-OD radius rule.
    dirichlet_curves: set[int] = field(default_factory=set)
    # A sector is meshed from rounded coordinates, and an arc's end recomputed from
    # its radius and angle can then sit a nanometre from the same corner on the other
    # side of a key boundary: points this close to an existing one are that point.
    # Zero (the full motor) keeps exact key matching.
    near_point_tolerance_mm: float = 0.0
    point_xy: dict[int, tuple[float, float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.center_tag = _mesh_api().model.geo.addPoint(0.0, 0.0, 0.0, self.base_lc_mm)

    def point(
        self,
        radius_mm: float,
        theta_rad: float,
        lc_mm: float | None = None,
        feature: str | None = None,
    ) -> int:
        x_mm = radius_mm * math.cos(theta_rad)
        y_mm = radius_mm * math.sin(theta_rad)
        key = (round(x_mm * 1.0e6), round(y_mm * 1.0e6))
        requested_lc_mm = lc_mm or self.base_lc_mm
        existing = self._existing_point(key, x_mm, y_mm)
        if existing is not None:
            self._set_point_size(existing, requested_lc_mm)
            self._register_point_feature(existing, feature)
            return existing
        tag = _mesh_api().model.geo.addPoint(x_mm, y_mm, 0.0, requested_lc_mm)
        self.points[key] = tag
        self.point_xy[tag] = (x_mm, y_mm)
        self._set_point_size(tag, requested_lc_mm)
        self._register_point_feature(tag, feature)
        return tag

    def cartesian_point(
        self,
        x_mm: float,
        y_mm: float,
        lc_mm: float | None = None,
        feature: str | None = None,
    ) -> int:
        key = (round(x_mm * 1.0e6), round(y_mm * 1.0e6))
        requested_lc_mm = lc_mm or self.base_lc_mm
        existing = self._existing_point(key, x_mm, y_mm)
        if existing is not None:
            self._set_point_size(existing, requested_lc_mm)
            self._register_point_feature(existing, feature)
            return existing
        tag = _mesh_api().model.geo.addPoint(x_mm, y_mm, 0.0, requested_lc_mm)
        self.points[key] = tag
        self.point_xy[tag] = (x_mm, y_mm)
        self._set_point_size(tag, requested_lc_mm)
        self._register_point_feature(tag, feature)
        return tag

    def _existing_point(self, key: tuple[int, int], x_mm: float, y_mm: float) -> int | None:
        existing = self.points.get(key)
        if existing is not None or self.near_point_tolerance_mm <= 0.0:
            return existing
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                tag = self.points.get((key[0] + dx, key[1] + dy))
                if tag is not None:
                    px, py = self.point_xy[tag]
                    if math.hypot(px - x_mm, py - y_mm) <= self.near_point_tolerance_mm:
                        return tag
        return None

    def line(self, start: int, end: int, feature: str | None = None) -> int:
        existing = self.lines.get((start, end))
        if existing is not None:
            self._register_curve_feature(existing, feature)
            return existing
        reverse = self.lines.get((end, start))
        if reverse is not None:
            self._register_curve_feature(reverse, feature)
            return -reverse
        tag = _mesh_api().model.geo.addLine(start, end)
        self.lines[(start, end)] = tag
        self._register_curve_feature(tag, feature)
        return tag

    def arc(self, radius_mm: float, theta_start: float, theta_end: float, feature: str | None = None) -> int:
        start = self.point(radius_mm, theta_start)
        end = self.point(radius_mm, theta_end)
        return self.circle_arc(start, self.center_tag, end, feature)

    def circle_arc(
        self,
        start: int,
        center: int,
        end: int,
        feature: str | None = None,
    ) -> int:
        key = (start, center, end)
        existing = self.arcs.get(key)
        if existing is not None:
            self._register_curve_feature(existing, feature)
            return existing
        reverse = self.arcs.get((end, center, start))
        if reverse is not None:
            self._register_curve_feature(reverse, feature)
            return -reverse
        tag = _mesh_api().model.geo.addCircleArc(start, center, end)
        self.arcs[key] = tag
        self._register_curve_feature(tag, feature)
        return tag


    def apply_point_sizes(self) -> None:
        api = _mesh_api()
        for tag, lc_mm in self.point_sizes.items():
            api.model.geo.mesh.setSize([(0, tag)], lc_mm)

    def _set_point_size(self, tag: int, lc_mm: float) -> None:
        current = self.point_sizes.get(tag)
        self.point_sizes[tag] = lc_mm if current is None else min(current, lc_mm)

    def _register_point_feature(self, tag: int, feature: str | None) -> None:
        if feature:
            self.points_by_feature.setdefault(feature, set()).add(tag)

    def _register_curve_feature(self, tag: int, feature: str | None) -> None:
        if feature:
            self.curves_by_feature.setdefault(feature, set()).add(abs(tag))


# How finely the older Gmsh mesher followed the mesh sizes along a curve
# (solve_params.mesh_build). MagnetoMesh makes the same mesh with either value;
# it stays in the request so that a design's request does not change.
GMSH_LC_INTEGRATION_PRECISION = {"precise": 1e-9, "fast": 1e-6}


def _gmsh_lc_integration_precision(config: MotorConfig) -> float:
    mesh_build = getattr(config.solve_params, "mesh_build", "precise")
    return GMSH_LC_INTEGRATION_PRECISION[mesh_build]


# The rotor iron loss turn meshes the air gap, slot mouths and magnet corners at half
# the usual smallest size. The slot openings set the ripple the rotor sees, and the
# usual mesh overstates it, most on a large motor with many slots, so the rotor iron
# loss reads high. Torque and stator loss do not need it.
ROTOR_LOSS_FEATURE_SIZE_SCALE = 0.5


def run_gmsh_mesh_preview(
    config: MotorConfig,
    *,
    rotor_angle_deg: float | None = None,
    rotor_loss_mesh: bool = False,
    magnetomesh_threads: int = 0,
) -> dict[str, Any]:
    """Mesh the motor with MagnetoMesh: the preview and the embedded Magneto2D solve-mesh artifact.

    ``rotor_loss_mesh`` builds the mesh of the rotor iron loss turn
    (``ROTOR_LOSS_FEATURE_SIZE_SCALE``). Safe to call from several threads at once.
    """

    if config.solve_params is None:
        raise ValueError("The mesh preview requires solve_params")

    start = time.monotonic()
    geom = compute_geometry(config)
    _rotate_magnets_in_place(geom, math.radians(rotor_angle_deg or 0.0))
    return _run_magnetomesh_ir_mesh_preview(
        config,
        geom=geom,
        density=config.solve_params.mesh_density or "normal",
        rotor_angle_deg=rotor_angle_deg or 0.0,
        start_time=start,
        feature_size_scale=ROTOR_LOSS_FEATURE_SIZE_SCALE if rotor_loss_mesh else 1.0,
        threads=magnetomesh_threads,
    )


def _magnet_fields_by_region(ir: Any) -> tuple[dict[str, float | None], dict[str, MagnetizationModel]]:
    """Return the one direction [deg] of each uniform magnet, and the field of each radial magnet."""
    angles: dict[str, float | None] = {}
    radial: dict[str, MagnetizationModel] = {}
    for region in ir.regions:
        magnet = region.resolved_magnet_spec
        if magnet is not None and magnet.kind == "radial":
            radial[region.region_id] = magnet
        elif magnet is not None and magnet.kind != "uniform":
            raise GmshMeshQAError("The production motor contract requires a uniform or radial magnet")
        angles[region.region_id] = magnet.angle_deg if magnet is not None and magnet.kind == "uniform" else None
    return angles, radial


def _magnet_contract(
    region_id: str, angles: dict[str, float | None], radial: dict[str, MagnetizationModel]
) -> dict[str, Any]:
    """Return the magnetization keys of a region's contract entry (none for a region that is no magnet)."""
    field = radial.get(region_id)
    if field is not None:
        # No single angle: the elements carry the directions (element_magnetization).
        return {"magnetization_kind": "radial", "magnetization_radial_sign": int(field.radial_sign or 1)}
    angle = angles.get(region_id)
    return {} if angle is None else {"magnetization_angle_deg": angle}


def build_magnetomesh_ir_request(
    config: MotorConfig,
    *,
    geom: MotorGeometry | None = None,
    density: str | None = None,
    rotor_angle_deg: float = 0.0,
    feature_size_scale: float = 1.0,
    threads: int = 0,
    min_quality: float = 0.01,
) -> dict[str, Any]:
    """Build a compact ``magneto2d_mesh_request/v2`` JSON payload for SPM/IPM.

    Records the exact geometry, periodic curve/surface ties, and physics size
    fields via a thread-local recorder (zero global locks).
    """

    if config.solve_params is None:
        raise ValueError("MagnetoMesh requires solve_params")
    if geom is None:
        geom = compute_geometry(config)
        _rotate_magnets_in_place(geom, math.radians(rotor_angle_deg))
    resolved_density = density or config.solve_params.mesh_density or "normal"

    with solve_profile.span("mesh: describe the geometry"):
        ir = build_geometry_ir(config, geom=geom, rotor_angle_deg=rotor_angle_deg)
        ir_report = ir.validation_report()
    if ir_report.issues:
        joined = "; ".join(ir_report.issues)
        raise GmshMeshQAError(f"Geometry IR failed before MagnetoMesh meshing: {joined}")

    for region in ir.regions:
        solve_kind = _ir_solve_region_kind(region)
        if not _material_key_compatible_with_solve_kind(solve_kind, region.material_key):
            raise GmshMeshQAError(
                f"Region '{region.region_id}' material key '{region.material_key}' "
                f"is not accepted by the solver for kind '{solve_kind}'"
            )

    # A drawn reference that names its own sizes keeps them.
    own_sizes = _reference_mesh_sizes(config, resolved_density) is None
    airgap_width_mm = _airgap_width_mm(
        geom,
        config,
        float(ir.metadata["airgap_rotor_side_radius_mm"]) - float(ir.metadata["airgap_stator_side_radius_mm"])
        if is_outer_rotor(config) else None,
    )
    if own_sizes:
        base_lc_mm = bulk_size_mm(config, resolved_density)
        airgap_lc_mm = gap_size_mm(config, resolved_density, airgap_width_mm)
    else:
        base_lc_mm, airgap_lc_mm = _base_lc_mm(config, resolved_density), None
    # A cut that just misses a join of the shaft circle leaves triangles too thin to use.
    sector, sector_fallback = _sector_ir_for_solve(config, ir, base_lc_mm, airgap_lc_mm, min_cut_arc_deg=MIN_CUT_ARC_DEG)
    mesh_sector, turn_back_rad = (None, 0.0) if sector is None else _sector_in_mesh_frame(sector)
    if sector is not None:
        ir = sector.ir

    geometry_started = time.perf_counter()
    with magnetomesh_recorder() as recorder:
        recorder.option.setNumber("General.Terminal", 0)
        recorder.option.setNumber("Mesh.Algorithm", 5)
        recorder.option.setNumber("Mesh.LcIntegrationPrecision", _gmsh_lc_integration_precision(config))
        recorder.model.add("openem_ir_motor_mesh")

        builder = _GmshGeometryBuilder(
            base_lc_mm=base_lc_mm,
            near_point_tolerance_mm=_MAGNETOMESH_NEAR_POINT_MM,
        )
        if mesh_sector is not None:
            region_by_surface = _build_sector_gmsh_surfaces(builder, mesh_sector)
        else:
            region_by_surface = _build_ir_gmsh_surfaces(builder, ir, mid_gap_circle=own_sizes)
        builder.apply_point_sizes()
        recorder.model.geo.synchronize()
        sector_curves = _tie_sector_curves(builder, mesh_sector) if mesh_sector is not None else []
        if mesh_sector is not None:
            _copy_stator_iron_pitches(builder, mesh_sector)
        if own_sizes:
            size_metadata = _apply_magnetomesh_size_fields(
                builder, geom, config, resolved_density, airgap_width_mm, feature_size_scale
            )
        else:
            _apply_gmsh_physics_mesh_fields(
                builder, geom, config, airgap_width_mm=airgap_width_mm, feature_size_scale=feature_size_scale
            )
            size_metadata = {
                **_gmsh_refinement_profile_metadata(config),
                **_gmsh_mesh_size_metadata(config, builder.base_lc_mm),
            }
        for region in ir.regions:
            surfaces = builder.surfaces_by_region.get(region.region_id, [])
            if surfaces:
                recorder.model.addPhysicalGroup(
                    2,
                    surfaces,
                    name=_gmsh_physical_name(region),
                )
        model_dict = recorder.export_model(
            repeats=(config.rotor.pole_count, config.stator.slot_count), threads=threads,
        )
    solve_profile.record("mesh: build geometry and size fields", time.perf_counter() - geometry_started)

    # Each coil side's share of its phase's ampere-turns; MagnetoMesh divides by its own meshed areas.
    phase_ampere_turns = ExcitationState.from_motor_config(config, float(rotor_angle_deg)).phase_ampere_turns_a or {}

    magnetization_by_region, radial_field_by_region = _magnet_fields_by_region(ir)

    stator_outer_radius_mm = config.stator.OD_mm / 2.0
    refined_gmsh = _gmsh_corner_refinement_enabled(config)
    if str(config.topology).upper() == "SPM" and geom.magnets:
        airgap_inner_radius_mm = max(magnet.outer_radius_mm for magnet in geom.magnets)
    else:
        airgap_inner_radius_mm = config.rotor.OD_mm / 2.0
    stator_inner_radius_mm = config.stator.ID_mm / 2.0
    airgap_outer_radius_mm = stator_inner_radius_mm
    magnet_outer_radius_mm = airgap_inner_radius_mm
    slot_outer_radius_mm = _slot_outer_radius_mm(geom)
    outer_rotor_info = None
    if is_outer_rotor(config):
        if not builder.dirichlet_curves:
            raise GmshMeshQAError("An outer-rotor geometry must tag its A=0 boundary curves")
        airgap_inner_radius_mm = float(ir.metadata["airgap_stator_side_radius_mm"])
        airgap_outer_radius_mm = float(ir.metadata["airgap_rotor_side_radius_mm"])
        magnet_outer_radius_mm = airgap_outer_radius_mm
        outer_rotor_info = {
            "tooth_sample_radius_mm": float(ir.metadata["tooth_sample_radius_mm"]),
            "yoke_sample_radius_mm": float(ir.metadata["yoke_sample_radius_mm"]),
        }

    region_contracts: list[dict[str, Any]] = []
    region_requests: list[dict[str, Any]] = []
    for region in ir.regions:
        entry: dict[str, Any] = {
            "id": region.region_id,
            "kind": _ir_solve_region_kind(region),
            "geometry_ir_kind": region.kind,
            "material": region.material_key,
            "motion_group": region.motion_group,
        }
        if region.source_group is not None:
            entry["source_group"] = region.source_group
        # MagnetoMesh reads each element's direction from this entry.
        entry.update(_magnet_contract(region.region_id, magnetization_by_region, radial_field_by_region))
        winding = _winding_contract_metadata(config, region, None, geom, None)
        if winding is not None:
            entry["winding"] = winding
        region_contracts.append(entry)

        reg_req: dict[str, Any] = {
            "id": region.region_id,
            "expected_area_mm2": float(region.area_mm2) if region.area_mm2 > 1.0e-9 else None,
        }
        if region.kind == "SlotWinding":
            side = region.resolved_winding_spec
            if side is None:
                raise GmshMeshQAError(f"Missing winding assignment for {region.region_id}")
            reg_req["ampere_turns_a"] = float(phase_ampere_turns.get(side.phase, 0.0))
            reg_req["direction"] = str(side.direction)
            reg_req["turn_fraction"] = float(side.turn_fraction)
        region_requests.append(reg_req)

    provenance_block = build_topology_provenance(config)
    mesh_info: dict[str, Any] = {
        "num_nodes": 0,
        "num_triangles": 0,
        "pole_pitch_deg": 360.0 / max(1, config.rotor.pole_count),
        "n_pole_pitches": sector.symmetry.n_pole_pitches if sector is not None else config.rotor.pole_count,
        "total_span_deg": sector.symmetry.span_deg if sector is not None else 360.0,
        "angular_divisions": 0,
        "radial_rings": 0,
        "mesh_density": f"gmsh_{resolved_density}",
        **size_metadata,
        "corner_refinement": refined_gmsh,
        "radial_layers": ["geometry_ir"],
        "physics_aware_refinement": True,
        "refinement_features": sorted(
            set(builder.points_by_feature.keys()) | set(builder.curves_by_feature.keys())
        ),
        "geometry_ir_version": ir.version,
        "airgap_inner_radius_mm": airgap_inner_radius_mm,
        "airgap_outer_radius_mm": airgap_outer_radius_mm,
        "mesh_source": "gmsh",
        "mesher": "magnetomesh",
        "mesh_source_detail": "geometry_ir_magnetomesh",
        "magnet_outer_radius_mm": magnet_outer_radius_mm,
        "magnet_embrace": config.rotor.magnet_embrace,
        "stator_inner_radius_mm": stator_inner_radius_mm,
        "stator_slot_outer_radius_mm": slot_outer_radius_mm,
        "stator_outer_radius_mm": stator_outer_radius_mm,
        "topology_provenance": provenance_block,
        "gmsh_physical_names": {
            region.region_id: _gmsh_physical_name(region) for region in ir.regions
        },
    }
    if outer_rotor_info is not None:
        mesh_info["rotor_layout"] = "outer"
        mesh_info["outer_rotor"] = outer_rotor_info
    if sector is not None:
        mesh_info["sector"] = {
            "repeats": sector.symmetry.repeats,
            "anti_periodic": sector.symmetry.anti_periodic,
            "slots": sector.symmetry.slots_per_sector,
            "stator_start_deg": math.degrees(sector.stator_start_rad),
            "rotor_start_deg": math.degrees(sector.rotor_start_rad),
            "mid_gap_radius_mm": sector.mid_gap_radius_mm,
        }
        if sector.first_tooth_rad is not None:
            mesh_info["sector"]["first_tooth_deg"] = math.degrees(sector.first_tooth_rad)
            mesh_info["sector"]["min_mid_gap_offset_mm"] = sector.min_mid_gap_offset_mm
            mesh_info["sector"]["snap_moves"] = sector.snap_moves
    elif sector_fallback is not None:
        mesh_info["sector_fallback_reason"] = sector_fallback

    artifact_template: dict[str, Any] = {
        "mesh": {
            "nodes": [],
            "length_units": "mm",
            "triangles": [],
            "regions": [],
            "boundary_nodes": [],
            "sector_edge_pairs": [],
            "info": mesh_info,
        },
        "element_region_ids": [],
        "element_magnetization": [],
        "element_current_density_a_per_m2": [],
        "topology_provenance": provenance_block,
        "rotor_angle_mech_deg": rotor_angle_deg,
        "physics_contract": {
            "version": "magneto2d_imported_physics/v0",
            "topology_hint": config.topology,
            "geometry_ir_version": ir.version,
            "units": {
                "length": "mm",
                "angle": "deg",
                "current_density": "A_per_m2",
                "magnetization_angle": "deg",
            },
            "motion": {
                "rotor_angle_mech_deg": rotor_angle_deg,
                "rotor_state": "baked_in_mesh",
            },
            "boundary_policy": {
                "outer_boundary": "dirichlet_az_zero",
                "sector_edges": (
                    "none" if sector is None
                    else "anti_periodic" if sector.symmetry.anti_periodic else "periodic"
                ),
            },
            "regions": region_contracts,
            "provenance": {
                "mesh_source": "gmsh",
                "mesh_generator": "magnetomesh",
                "geometry_source": ir.version,
                "topology_provenance": provenance_block,
                "region_source": "geometry_ir",
                "current_density_source": "geometry_ir_winding_table",
                "magnetization_source": "geometry_ir",
                "material_assignment_source": "geometry_ir",
                "element_region_sources": [],
                "element_current_density_sources": [],
                "element_magnetization_sources": [],
                "element_material_sources": [],
            },
        },
    }

    boundary_req: dict[str, Any] = (
        {"curves": sorted(int(c) for c in builder.dirichlet_curves)}
        if outer_rotor_info is not None
        else {"outer_radius_mm": float(stator_outer_radius_mm)}
    )
    sector_req: dict[str, Any] | None = None
    if sector is not None:
        span = sector.symmetry.span_rad
        cut_angles = sorted({
            round(value % (2.0 * math.pi), 15)
            for value in (
                sector.stator_start_rad,
                sector.stator_start_rad + span,
                sector.rotor_start_rad,
                sector.rotor_start_rad + span,
            )
        })
        sector_req = {
            "curve_pairs": [
                {
                    "master_curve": int(master),
                    "slave_curve": int(slave),
                    "rotation_rad": float(pair.rotation_rad),
                }
                for pair, master, slave in sector_curves
            ],
            "turn_back_rad": float(turn_back_rad),
            "cut_angles_rad": cut_angles,
        }

    return {
        "version": "magneto2d_mesh_request/v2",
        "model": model_dict,
        "surface_regions": [
            [int(surface), str(region_id)]
            for surface, region_id in sorted(region_by_surface.items())
        ],
        "regions": region_requests,
        "boundary": boundary_req,
        "sector": sector_req,
        "min_quality": float(min_quality),
        "artifact": artifact_template,
    }


def _run_magnetomesh_ir_mesh_preview(
    config: MotorConfig,
    *,
    geom: MotorGeometry,
    density: str,
    rotor_angle_deg: float,
    start_time: float,
    feature_size_scale: float = 1.0,
    threads: int = 0,
) -> dict[str, Any]:
    """Generate an IR-driven MagnetoMesh mesh in-process via native Rust."""

    request = build_magnetomesh_ir_request(
        config,
        geom=geom,
        density=density,
        rotor_angle_deg=rotor_angle_deg,
        feature_size_scale=feature_size_scale,
        threads=threads,
    )
    with solve_profile.span("mesh: MagnetoMesh generates mesh and QA"):
        try:
            response = build_mesh_artifact_native(request)
        except RuntimeError as exc:
            raise GmshMeshQAError(str(exc)) from exc

    solve_mesh_artifact = response["solve_mesh_artifact"]
    mesh_qa = response["mesh_qa"]
    # The mesher's JSON reader can change the last digit of a number. Put back the exact
    # record of the motor's dimensions: rotor loss turns a mesh only if they match exactly.
    provenance = request["artifact"]["topology_provenance"]
    solve_mesh_artifact["topology_provenance"] = provenance
    solve_mesh_artifact["mesh"]["info"]["topology_provenance"] = provenance
    solve_mesh_artifact["physics_contract"]["provenance"]["topology_provenance"] = provenance
    reference = reference_model(config)
    if reference is not None and reference.exact_currents is not None:
        reference.exact_currents(solve_mesh_artifact, config, rotor_angle_deg)

    mesh = solve_mesh_artifact["mesh"]
    nodes_mm = mesh["nodes"]
    triangles = mesh["triangles"]
    element_region_ids = solve_mesh_artifact["element_region_ids"]
    generation_time_ms = int((time.monotonic() - start_time) * 1000)

    contract_regions = solve_mesh_artifact["physics_contract"]["regions"]
    contract_region_by_id = {entry["id"]: entry for entry in contract_regions}
    preview_by_id = {
        region_id: _preview_region_for_contract_entry(entry)
        for region_id, entry in contract_region_by_id.items()
    }
    regions = [preview_by_id[region_id] for region_id in element_region_ids]

    return {
        "config_summary": {
            "topology": config.topology,
            "ipm_topology": getattr(config.rotor, "ipm_topology", None),
            "slots": config.stator.slot_count,
            "poles": config.rotor.pole_count,
            "stator_od_mm": config.stator.OD_mm,
            "rotor_od_mm": config.rotor.OD_mm,
            "magnet_thickness_mm": config.rotor.magnet_thickness_mm,
            "stack_length_mm": config.stator.stack_length_mm,
        },
        "mesh_info": mesh["info"],
        "mesh_qa": mesh_qa,
        "nodes_mm": nodes_mm,
        "triangles": triangles,
        "regions": regions,
        "element_region_ids": element_region_ids,
        "n_pole_pitches": mesh["info"]["n_pole_pitches"],
        "total_span_deg": mesh["info"]["total_span_deg"],
        "generation_time_ms": generation_time_ms,
        "mesh_core_ms": float(response.get("mesh_core_ms", 0.0)),
        "solve_mesh_artifact": solve_mesh_artifact,
    }


def _sector_ir_for_solve(
    config: MotorConfig,
    ir: GeometryIR,
    base_lc_mm: float,
    airgap_lc_mm: float | None = None,
    min_cut_arc_deg: float = 0.0,
) -> tuple[SectorIR | None, str | None]:
    """The sector to mesh, or None with the reason the full circle is meshed.

    ``solve_params.symmetry = "full"`` always meshes the full circle.
    """

    if getattr(config.solve_params, "symmetry", "full") != "auto":
        return None, None
    symmetry = detect_sector_symmetry(ir)
    if symmetry is None:
        return None, "the geometry and winding do not repeat around the circle"
    try:
        sector = build_sector_ir(
            ir,
            symmetry,
            min_mid_gap_offset_mm=0.5 * (_feature_lc_mm(base_lc_mm, "airgap") if airgap_lc_mm is None else airgap_lc_mm),
            min_cut_arc_deg=min_cut_arc_deg,
        )
    except SectorUnsupportedError as exc:
        return None, str(exc)
    return sector, None


def _sector_in_mesh_frame(sector: SectorIR) -> tuple[SectorIR, float]:
    """The sector as it is meshed, and the angle that turns its mesh back.

    A sector whose stator iron is cut in slot pitches is turned so that its stator
    cut lies on the first tooth: the first pitch, which the others copy, then has
    the same coordinates at every rotor position, so it is meshed the same way and
    every position's stator iron mesh is one mesh. (A turned copy of a shape can be
    meshed differently, so meshing it where it lies would not do.)
    """

    turn = 0.0
    if sector.stator_iron_units and sector.first_tooth_rad is not None:
        turn = sector.stator_start_rad - sector.first_tooth_rad
    return rotated_sector_ir(sector, -turn), turn


def _copy_stator_iron_pitches(builder: _GmshGeometryBuilder, sector: SectorIR) -> int:
    """Make each slot-pitch piece of the stator iron an exact turned copy of the one before.

    Chaining each pitch to the previous one gives every curve between two pitches one
    master. Returns the number of copied pieces.
    """

    if not sector.stator_iron_units or sector.slot_pitch_rad <= 0.0:
        return 0
    by_step: dict[int, list[tuple[int, tuple[float, float]]]] = {}
    for region_id, index, step in sector.stator_iron_units:
        surface = builder.surfaces_by_region[region_id][index]
        by_step.setdefault(step, []).append((surface, _sector_piece_centroid(sector.pieces_by_region[region_id][index])))
    pitch = sector.slot_pitch_rad
    cos_p, sin_p = math.cos(pitch), math.sin(pitch)
    transform = [cos_p, -sin_p, 0.0, 0.0, sin_p, cos_p, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]
    copied = 0
    for step in sorted(by_step):
        previous = by_step.get(step - 1)
        if not previous:
            continue
    # Pair every piece with the piece one pitch back before tying any: a stator whose
    # pitches differ (a notch in one place) keeps its own mesh, which is still valid.
    ties: list[tuple[int, int]] = []
    for step in sorted(by_step):
        previous = by_step.get(step - 1)
        if not previous:
            continue
        if len(previous) != len(by_step[step]):
            return 0
        for surface, (x, y) in by_step[step]:
            def distance(item: tuple[int, tuple[float, float]]) -> float:
                px, py = item[1]
                return math.hypot(px * cos_p - py * sin_p - x, px * sin_p + py * cos_p - y)
            master = min(previous, key=distance)
            if distance(master) > 1.0e-6 * max(1.0, math.hypot(x, y)):
                return 0
            ties.append((surface, master[0]))
    for surface, master_surface in ties:
        _mesh_api().model.mesh.setPeriodic(2, [surface], [master_surface], transform)
        copied += 1
    return copied


def _sector_piece_centroid(piece: Any) -> tuple[float, float]:
    """Area centroid of a piece's outline polygon (segment ends only: enough to tell pieces apart)."""

    points = [(segment.start.x_mm, segment.start.y_mm) for segment in piece.outer.segments]
    area = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(area) < 1.0e-12:
        return (sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points))
    return (cx / (3.0 * area), cy / (3.0 * area))


def _build_sector_gmsh_surfaces(
    builder: _GmshGeometryBuilder,
    sector: SectorIR,
) -> dict[int, str]:
    """One plane surface per piece of each cut region."""

    region_by_surface: dict[int, str] = {}
    cut_points: set[tuple[int, int]] = set()
    for pieces in sector.pieces_by_region.values():
        for piece in pieces:
            for loop in (piece.outer, *piece.holes):
                for segment in loop.segments:
                    if segment.boundary_tag in (SECTOR_EDGE_TAG, SECTOR_SLOT_PITCH_TAG):
                        for point in (segment.start, segment.end):
                            cut_points.add((round(point.x_mm * 1.0e6), round(point.y_mm * 1.0e6)))
    regions = {region.region_id: region for region in sector.ir.regions}
    # The stator iron goes first, pitch by pitch and in angle order within a pitch, so
    # the first pitch (which the others copy) is built the same way, its curves made
    # in the same order and direction, whichever teeth it holds; the rest follow the IR.
    iron = {(region_id, index): step for region_id, index, step in sector.stator_iron_units}

    def iron_order(item: tuple[str, int]) -> tuple[int, float]:
        x, y = _sector_piece_centroid(sector.pieces_by_region[item[0]][item[1]])
        return (iron[item], (math.atan2(y, x) - sector.stator_start_rad) % (2.0 * math.pi))

    order = sorted(iron, key=iron_order) + [
        (region.region_id, index)
        for region in sector.ir.regions
        for index in range(len(sector.pieces_by_region.get(region.region_id, ())))
        if (region.region_id, index) not in iron
    ]
    surface_of: dict[tuple[str, int], int] = {}
    for region_id, index in order:
        region = regions[region_id]
        piece = sector.pieces_by_region[region_id][index]
        outer_loop = _curve_loop_from_ir_loop(builder, region, piece.outer, plain_points=cut_points)
        hole_loops = [
            _curve_loop_from_ir_loop(builder, region, hole, reverse=True, plain_points=cut_points)
            for hole in piece.holes
        ]
        surface = _mesh_api().model.geo.addPlaneSurface([outer_loop, *hole_loops])
        surface_of[(region_id, index)] = surface
        region_by_surface[surface] = region_id
    # Each region's surfaces in piece order, as the pitch copying looks them up.
    for region in sector.ir.regions:
        count = len(sector.pieces_by_region.get(region.region_id, ()))
        if count:
            builder.surfaces_by_region[region.region_id] = [surface_of[(region.region_id, index)] for index in range(count)]
    return region_by_surface


def _builder_point_tag(builder: _GmshGeometryBuilder, xy: tuple[float, float]) -> int:
    tag = builder._existing_point((round(xy[0] * 1.0e6), round(xy[1] * 1.0e6)), xy[0], xy[1])
    if tag is None:
        raise GmshMeshQAError("A sector edge point is missing from the geometry")
    return tag


def _builder_curve_tag(
    builder: _GmshGeometryBuilder,
    kind: str,
    start_xy: tuple[float, float],
    end_xy: tuple[float, float],
) -> int:
    start = _builder_point_tag(builder, start_xy)
    end = _builder_point_tag(builder, end_xy)
    if kind == "line":
        tag = builder.lines.get((start, end)) or builder.lines.get((end, start))
    else:
        tag = builder.arcs.get((start, builder.center_tag, end)) or builder.arcs.get((end, builder.center_tag, start))
    if tag is None:
        raise GmshMeshQAError("A sector edge curve is missing from the geometry")
    return abs(tag)


def _tie_sector_curves(
    builder: _GmshGeometryBuilder,
    sector: SectorIR,
) -> list[tuple[SectorCurvePair, int, int]]:
    """Have the mesher copy each master edge curve's nodes onto its partner one sector away."""

    tied: list[tuple[SectorCurvePair, int, int]] = []
    for pair in sector.curve_pairs:
        master = _builder_curve_tag(builder, pair.kind, pair.master_start, pair.master_end)
        slave = _builder_curve_tag(builder, pair.kind, pair.slave_start, pair.slave_end)
        cos_a, sin_a = math.cos(pair.rotation_rad), math.sin(pair.rotation_rad)
        _mesh_api().model.mesh.setPeriodic(
            1,
            [slave],
            [master],
            [cos_a, -sin_a, 0.0, 0.0, sin_a, cos_a, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0],
        )
        tied.append((pair, master, slave))
    return tied


def _build_ir_gmsh_surfaces(
    builder: _GmshGeometryBuilder,
    ir: GeometryIR,
    *,
    mid_gap_circle: bool = False,
) -> dict[int, str]:
    """``mid_gap_circle`` cuts every circular air gap at its middle, not only one
    too thin for two elements: evenly spaced points there keep mesh noise out of
    the cogging torque.
    """
    region_by_surface: dict[int, str] = {}
    for region in ir.regions:
        if not region.loops:
            continue
        if region.kind == "Airgap" and len(region.loops) == 2:
            outer_radius = _central_circle_radius(region.loops[0])
            inner_radius = _central_circle_radius(region.loops[1])
            if (
                outer_radius is not None
                and inner_radius is not None
                and outer_radius > inner_radius
                and (
                    mid_gap_circle
                    or outer_radius - inner_radius <= 2.0 * _feature_lc_mm(builder.base_lc_mm, "airgap")
                )
            ):
                outer_loop = _curve_loop_from_ir_loop(
                    builder,
                    region,
                    region.loops[0],
                )
                inner_loop = _curve_loop_from_ir_loop(
                    builder,
                    region,
                    region.loops[1],
                    reverse=True,
                )
                midpoint_radius = 0.5 * (inner_radius + outer_radius)
                midpoint_outer = _central_circle_curve_loop(
                    builder,
                    radius_mm=midpoint_radius,
                    reverse=False,
                )
                midpoint_inner = _central_circle_curve_loop(
                    builder,
                    radius_mm=midpoint_radius,
                    reverse=True,
                )
                surfaces = [
                    _mesh_api().model.geo.addPlaneSurface([midpoint_outer, inner_loop]),
                    _mesh_api().model.geo.addPlaneSurface([outer_loop, midpoint_inner]),
                ]
                builder.surfaces_by_region.setdefault(region.region_id, []).extend(
                    surfaces
                )
                region_by_surface.update(
                    {surface: region.region_id for surface in surfaces}
                )
                continue
        outer_loop = _curve_loop_from_ir_loop(builder, region, region.loops[0])
        hole_loops = [
            _curve_loop_from_ir_loop(builder, region, loop, reverse=True)
            for loop in region.loops[1:]
        ]
        surface = _mesh_api().model.geo.addPlaneSurface([outer_loop, *hole_loops])
        builder.surfaces_by_region.setdefault(region.region_id, []).append(surface)
        region_by_surface[surface] = region.region_id
    return region_by_surface


def _central_circle_radius(loop: GeometryIRLoop) -> float | None:
    radii: list[float] = []
    for segment in loop.segments:
        center = segment.center
        radius = segment.radius_mm
        if (
            segment.kind != "arc"
            or center is None
            or abs(center.x_mm) > 1.0e-9
            or abs(center.y_mm) > 1.0e-9
            or radius is None
            or radius <= 0.0
        ):
            return None
        radii.append(float(radius))
    if not radii or max(radii) - min(radii) > 1.0e-9:
        return None
    return radii[0]


def _central_circle_curve_loop(
    builder: _GmshGeometryBuilder,
    *,
    radius_mm: float,
    reverse: bool,
) -> int:
    point_lc = _feature_lc_mm(builder.base_lc_mm, "airgap")
    angles = [index * 0.5 * math.pi for index in range(5)]
    curves: list[int] = []
    for start_angle, end_angle in zip(angles, angles[1:]):
        builder.point(
            radius_mm,
            start_angle,
            point_lc,
            "airgap_interface",
        )
        builder.point(
            radius_mm,
            end_angle,
            point_lc,
            "airgap_interface",
        )
        curves.append(
            builder.arc(
                radius_mm,
                start_angle,
                end_angle,
                "airgap_band",
            )
        )
    if reverse:
        curves = [-curve for curve in reversed(curves)]
    return _mesh_api().model.geo.addCurveLoop(curves)


def _curve_loop_from_ir_loop(
    builder: _GmshGeometryBuilder,
    region: GeometryIRRegion,
    loop: GeometryIRLoop,
    *,
    reverse: bool = False,
    plain_points: set[tuple[int, int]] | None = None,
) -> int:
    """``plain_points`` are points a sector cut created: they are not geometric
    corners, so they get no feature refinement and the mesh near a cut stays
    like the same place in a full-circle mesh.
    """
    curves: list[int] = []
    point_feature = _ir_point_feature(region)
    point_lc = _feature_lc_mm(builder.base_lc_mm, point_feature) if point_feature else None
    curve_feature = _ir_curve_feature(region)

    def loop_point(point: Any) -> int:
        if plain_points and (round(point.x_mm * 1.0e6), round(point.y_mm * 1.0e6)) in plain_points:
            return builder.cartesian_point(point.x_mm, point.y_mm)
        return builder.cartesian_point(point.x_mm, point.y_mm, point_lc, point_feature)

    for segment in loop.segments:
        start = loop_point(segment.start)
        end = loop_point(segment.end)
        if segment.kind == "arc":
            radius = segment.radius_mm
            if radius is None or radius <= 0:
                raise GmshMeshQAError(f"IR loop {loop.loop_id} has arc without radius")
            center = segment.center
            if center is None:
                raise GmshMeshQAError(f"IR loop {loop.loop_id} has arc without center")
            if abs(center.x_mm) <= 1e-9 and abs(center.y_mm) <= 1e-9:
                start_angle = math.atan2(segment.start.y_mm, segment.start.x_mm)
                end_angle = math.atan2(segment.end.y_mm, segment.end.x_mm)
                if segment.sweep_deg is not None and segment.sweep_deg < 0:
                    curves.append(-builder.arc(radius, end_angle, start_angle, curve_feature))
                else:
                    curves.append(builder.arc(radius, start_angle, end_angle, curve_feature))
            else:
                center_tag = builder.cartesian_point(center.x_mm, center.y_mm)
                if segment.sweep_deg is not None and segment.sweep_deg < 0:
                    curves.append(-builder.circle_arc(end, center_tag, start, curve_feature))
                else:
                    curves.append(builder.circle_arc(start, center_tag, end, curve_feature))
        else:
            curves.append(builder.line(start, end, curve_feature))
        if segment.boundary_tag == "dirichlet_az_zero":
            builder.dirichlet_curves.add(abs(curves[-1]))

    if reverse:
        curves = [-curve for curve in reversed(curves)]
    return _mesh_api().model.geo.addCurveLoop(curves)


def _ir_point_feature(region: GeometryIRRegion) -> str | None:
    if region.kind in {"Magnet", "MagnetPocketAir"}:
        return "magnet_corner"
    if region.kind == "SlotWinding":
        return "slot_mouth"
    if region.kind == "StatorTooth":
        return "slot_tooth_corner"
    if region.kind == "Airgap":
        return "airgap_interface"
    return None


def _ir_curve_feature(region: GeometryIRRegion) -> str | None:
    if region.kind == "Airgap":
        return "airgap_band"
    if region.kind == "Shaft":
        return "shaft_bore"
    if region.kind == "SlotWinding":
        return "slot_mouth"
    return None


def _gmsh_physical_name(region: GeometryIRRegion) -> str:
    source = region.source_group or "none"
    return (
        f"{region.region_id}|kind={region.kind}|material={region.material_key}"
        f"|source={source}|motion={region.motion_group}"
    )


def _ir_solve_region_kind(region: GeometryIRRegion) -> str:
    if region.kind == "Shaft":
        if _material_key_compatible_with_solve_kind("RotorCore", region.material_key):
            return "RotorCore"
        return "MagnetPocketAir"
    return region.kind


# Mirrors the acceptance rules of `material_from_contract_key` in
# solvers/magneto2d/src/materials.rs so an incompatible (kind, material)
# pair fails at mesh QA instead of inside the Rust solver.
_QA_STEEL_GRADES = {"M350-50A", "M19", "M27", "M36", "NO20", "NO27", "1018_steel"}
_QA_MAGNET_GRADES = {
    "N35",
    "N38",
    "N38SH",
    "N42",
    "N45",
    "N48",
    "N48SH",
    "N52",
    "Ferrite",
    "Ferrite_Y30",
    "Prius_2004_NdFeB",
    "ORNL_Prius_2004_NdFeB",
    "LRK_NdFeB_40MGOe",
    "Prius_Gen4_N40",
}


def _material_key_compatible_with_solve_kind(solve_kind: str, material_key: str) -> bool:
    key = str(material_key).strip()
    if solve_kind in {"RotorCore", "StatorTooth", "StatorYoke"}:
        grade = key
        for prefix in ("steel:stator:", "steel:rotor:", "steel:"):
            if key.startswith(prefix):
                grade = key[len(prefix):]
                break
        return grade in _QA_STEEL_GRADES or is_custom_steel_id(grade)
    if solve_kind == "Magnet":
        grade = key[len("magnet:"):] if key.startswith("magnet:") else key
        return grade in _QA_MAGNET_GRADES
    if solve_kind in {"Airgap", "FluxBarrier", "MagnetPocketAir"}:
        return key == "air" or key.startswith("air:")
    if solve_kind == "SlotWinding":
        return key == "air" or key.startswith("conductor:")
    return False


def _winding_contract_metadata(
    config: MotorConfig,
    region: GeometryIRRegion,
    current_density_a_per_m2: float | None,
    geom: MotorGeometry,
    area_mm2: float | None = None,
) -> dict[str, Any] | None:
    if region.kind != "SlotWinding":
        return None

    metadata: dict[str, Any] = {
        "winding_type": config.winding.type,
        "turns_per_coil": config.winding.turns_per_coil,
        "layers": config.winding.layers,
        "parallel_paths": config.winding.parallel_paths,
        "current_density_source": "geometry_ir_winding_table",
        "turn_fraction": 1.0,
    }
    if config.winding.coil_span is not None:
        metadata["coil_span"] = config.winding.coil_span
    if current_density_a_per_m2 is not None:
        metadata["current_density_a_per_m2"] = float(current_density_a_per_m2)
    if area_mm2 is not None:
        # The meshed area this coil side's ampere-turns are spread over;
        # cache rotation and re-bake reuse it.
        metadata["area_mm2"] = float(area_mm2)

    side = region.resolved_winding_spec
    if side is None:
        raise GmshMeshQAError(f"Missing winding assignment for {region.region_id}")
    metadata.update(phase=side.phase, direction=side.direction, slot_index=side.slot_index)
    if side.turn_fraction != 1.0 or ":layer" in (region.source_group or ""):
        metadata.update(layer=side.layer, turn_fraction=side.turn_fraction)
    else:
        slot = next((slot for slot in geom.slots if slot.slot_index == side.slot_index), None)
        if slot is not None:
            metadata["layer"] = int(getattr(slot, "layer", 1))

    return metadata


def _rotate_magnets_in_place(geom: MotorGeometry, rotor_angle_rad: float) -> None:
    if abs(rotor_angle_rad) <= 1.0e-12:
        return
    for magnet in geom.magnets:
        magnet.center_angle_rad += rotor_angle_rad
        magnet.magnetization_angle_deg = (magnet.magnetization_angle_deg + math.degrees(rotor_angle_rad)) % 360.0
        if magnet.corners_mm is not None:
            magnet.corners_mm = _rotate_points(magnet.corners_mm, rotor_angle_rad)
        if magnet.pocket_corners_mm is not None:
            magnet.pocket_corners_mm = _rotate_points(
                magnet.pocket_corners_mm,
                rotor_angle_rad,
            )
        if magnet.pocket_label_mm is not None:
            magnet.pocket_label_mm = _rotate_point(magnet.pocket_label_mm, rotor_angle_rad)
    for pocket in geom.rotor_air_pockets:
        pocket.corners_mm = _rotate_points(pocket.corners_mm, rotor_angle_rad)
        if pocket.label_mm is not None:
            pocket.label_mm = _rotate_point(pocket.label_mm, rotor_angle_rad)


def _rotate_points(
    points: tuple[tuple[float, float], ...],
    angle_rad: float,
) -> tuple[tuple[float, float], ...]:
    return tuple(_rotate_point(point, angle_rad) for point in points)


def _rotate_point(point: tuple[float, float], angle_rad: float) -> tuple[float, float]:
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    x, y = point
    return (x * c - y * s, x * s + y * c)


def _gmsh_corner_refinement_enabled(config: MotorConfig) -> bool:
    solve_params = getattr(config, "solve_params", None)
    if solve_params is None:
        return False
    return (
        str(getattr(solve_params, "mesher", "") or "").lower() in {"gmsh", "magnetomesh"}
        and bool(getattr(solve_params, "corner_refinement", False))
    )


def _load_gmsh_mesh_profile_config() -> tuple[dict[str, Any], str]:
    raw = _GMSH_MESH_PROFILE_CONFIG_PATH.read_bytes()
    try:
        document = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Invalid mesh profile JSON in {_GMSH_MESH_PROFILE_CONFIG_REPO_PATH}: {exc}"
        ) from exc
    if not isinstance(document, dict):
        raise RuntimeError(
            f"Mesh profile config {_GMSH_MESH_PROFILE_CONFIG_REPO_PATH} must be a JSON object"
        )
    return document, hashlib.sha256(raw).hexdigest()


def _gmsh_refined_profile_name() -> str:
    document, _ = _load_gmsh_mesh_profile_config()
    name = document.get("active_experimental_profile")
    if not isinstance(name, str) or not name:
        raise RuntimeError(
            "Mesh profile config must define non-empty active_experimental_profile"
        )
    return name


def _gmsh_refined_mesh_profile() -> dict[str, Any]:
    document, _ = _load_gmsh_mesh_profile_config()
    profiles = document.get("profiles")
    if not isinstance(profiles, dict):
        raise RuntimeError("Mesh profile config must define a profiles object")
    profile_name = _gmsh_refined_profile_name()
    profile = profiles.get(profile_name)
    if not isinstance(profile, dict):
        raise RuntimeError(f"Mesh profile {profile_name!r} is missing or invalid")
    return profile


def _gmsh_profile_section(profile: dict[str, Any], section: str) -> dict[str, Any]:
    value = profile.get(section)
    if not isinstance(value, dict):
        raise RuntimeError(f"Mesh profile section {section!r} is missing or invalid")
    return value


def _gmsh_profile_number(profile: dict[str, Any], section: str, key: str) -> float:
    value = _gmsh_profile_section(profile, section).get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RuntimeError(
            f"Mesh profile value {section}.{key} must be numeric"
        )
    return float(value)


def _gmsh_profile_int(profile: dict[str, Any], section: str, key: str) -> int:
    value = _gmsh_profile_number(profile, section, key)
    rounded = int(value)
    if rounded != value:
        raise RuntimeError(
            f"Mesh profile value {section}.{key} must be an integer"
        )
    return rounded


def _gmsh_refinement_profile_metadata(config: MotorConfig) -> dict[str, Any]:
    if not _gmsh_corner_refinement_enabled(config):
        return {"gmsh_refinement_profile": "default"}
    document, digest = _load_gmsh_mesh_profile_config()
    profile = _gmsh_refined_mesh_profile()
    return {
        "gmsh_refinement_profile": _gmsh_refined_profile_name(),
        "gmsh_refinement_profile_version": str(profile.get("version") or "unversioned"),
        "gmsh_refinement_profile_schema_version": document.get("schema_version"),
        "gmsh_refinement_profile_config_path": _GMSH_MESH_PROFILE_CONFIG_REPO_PATH,
        "gmsh_refinement_profile_config_sha256": digest,
    }


def _is_v_shape_ipm(config: MotorConfig) -> bool:
    rotor = getattr(config, "rotor", None)
    return str(config.topology).upper() == "IPM" and getattr(rotor, "ipm_topology", None) == "v_shape"


def _v_shape_corner_patch() -> tuple[float, float, float, int]:
    """Size, radius, transition (mm) and sampling of the V-shape corner patch."""
    profile = _gmsh_refined_mesh_profile()
    return (
        _gmsh_profile_number(profile, "v_shape_magnet_corner", "size_mm"),
        _gmsh_profile_number(profile, "v_shape_magnet_corner", "core_radius_mm"),
        _gmsh_profile_number(profile, "v_shape_magnet_corner", "transition_mm"),
        _gmsh_profile_int(profile, "v_shape_magnet_corner", "sampling"),
    )


def _reference_mesh_sizes(config: MotorConfig, density: str | None = None):
    """The element sizes a drawn reference names for a mesh level; None for other designs."""
    reference = reference_model(config)
    if reference is None or reference.mesh_sizes is None:
        return None
    return reference.mesh_sizes(density or getattr(getattr(config, "solve_params", None), "mesh_density", None) or "normal")


def _magnet_corner_patch(config: MotorConfig) -> tuple[float, float, float, int] | None:
    """Size, radius, transition (mm) and sampling of the wide fine patch round magnet and pocket corners, if any."""
    sizes = _reference_mesh_sizes(config)
    if sizes is not None:
        # A drawing's outline points are not all corners, so it names its own patch.
        return None if sizes.corner_patch_mm is None else (*sizes.corner_patch_mm, _v_shape_corner_patch()[3])
    return _v_shape_corner_patch() if _is_v_shape_ipm(config) else None


def _gmsh_mesh_size_metadata(config: MotorConfig, base_lc_mm: float) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "gmsh_base_lc_mm": base_lc_mm,
        "gmsh_far_lc_mm": base_lc_mm,
    }
    if _gmsh_corner_refinement_enabled(config):
        profile = _gmsh_refined_mesh_profile()
        metadata["gmsh_far_lc_mm"] = _gmsh_refined_far_lc_mm(profile, base_lc_mm)
    patch = _magnet_corner_patch(config)
    if patch is not None:
        metadata["gmsh_v_shape_corner_patch_mm"] = {"size": patch[0], "radius": patch[1]}
    return metadata


def _gmsh_refined_far_lc_mm(profile: dict[str, Any], base_lc_mm: float) -> float:
    """Slightly coarser target away from airgap/corner physics hotspots."""

    return base_lc_mm * _gmsh_profile_number(profile, "far_field", "max_lc_base_scale")


def _gmsh_refined_corner_threshold(
    profile: dict[str, Any],
    *,
    base_lc_mm: float,
    airgap_width_mm: float,
) -> tuple[float, float, float, int]:
    corner_size = max(
        _gmsh_profile_number(profile, "corner", "size_floor_mm"),
        min(
            _gmsh_profile_number(profile, "corner", "size_cap_mm"),
            base_lc_mm * _gmsh_profile_number(profile, "corner", "size_base_scale"),
            airgap_width_mm
            * _gmsh_profile_number(profile, "corner", "size_airgap_width_scale"),
        ),
    )
    dist_min = max(
        _gmsh_profile_number(profile, "corner", "core_radius_mm"),
        corner_size * _gmsh_profile_number(profile, "corner", "core_size_multiplier"),
        base_lc_mm * _gmsh_profile_number(profile, "corner", "core_base_scale"),
    )
    dist_max = max(
        _gmsh_profile_number(profile, "corner", "influence_radius_mm"),
        dist_min + base_lc_mm * _gmsh_profile_number(profile, "corner", "transition_base_scale"),
    )
    return (
        corner_size,
        dist_min,
        dist_max,
        _gmsh_profile_int(profile, "corner", "sampling"),
    )


def _gmsh_refined_shaft_threshold(
    profile: dict[str, Any],
    *,
    base_lc_mm: float,
    shaft_radius_mm: float,
) -> tuple[float, float, float, int]:
    shaft_size = max(
        _gmsh_profile_number(profile, "shaft_bore", "size_floor_mm"),
        min(
            _gmsh_profile_number(profile, "shaft_bore", "size_cap_mm"),
            base_lc_mm
            * _gmsh_profile_number(profile, "shaft_bore", "size_base_scale"),
            shaft_radius_mm
            * _gmsh_profile_number(profile, "shaft_bore", "size_radius_scale"),
        ),
    )
    shaft_dist_min = max(
        shaft_size
        * _gmsh_profile_number(
            profile,
            "shaft_bore",
            "dist_min_size_multiplier",
        ),
        shaft_radius_mm
        * _gmsh_profile_number(
            profile,
            "shaft_bore",
            "dist_min_radius_scale",
        ),
    )
    shaft_dist_max = max(
        shaft_size
        * _gmsh_profile_number(
            profile,
            "shaft_bore",
            "dist_max_size_multiplier",
        ),
        base_lc_mm
        * _gmsh_profile_number(profile, "shaft_bore", "dist_max_base_scale"),
        shaft_radius_mm
        * _gmsh_profile_number(
            profile,
            "shaft_bore",
            "dist_max_radius_scale",
        ),
    )
    return (
        shaft_size,
        shaft_dist_min,
        shaft_dist_max,
        _gmsh_profile_int(profile, "shaft_bore", "sampling"),
    )


def _apply_gmsh_refined_size_options(*, min_lc_mm: float, max_lc_mm: float) -> None:
    api = _mesh_api()
    api.option.setNumber("Mesh.MeshSizeMin", min_lc_mm)
    api.option.setNumber("Mesh.MeshSizeMax", max_lc_mm)
    api.option.setNumber("Mesh.MeshSizeFromPoints", 0)
    api.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
    api.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)


def _airgap_width_mm(geom: MotorGeometry, config: MotorConfig, outer_rotor_gap_mm: float | None) -> float:
    if outer_rotor_gap_mm is not None:
        return max(0.05, outer_rotor_gap_mm)
    magnet_outer_radius = max(
        (m.outer_radius_mm for m in geom.magnets),
        default=geom.rotor_OD_r,
    )
    # Only surface magnets extend the physical rotor/air-gap interface. IPM
    # magnets are embedded inside the rotor, so using their outermost corner
    # radius exaggerates the gap and can leave a one-element radial bridge in
    # narrow IPM air gaps.
    airgap_inner_radius = (
        magnet_outer_radius
        if str(config.topology).upper() == "SPM"
        else geom.rotor_OD_r
    )
    return max(0.05, geom.stator_ID_r - airgap_inner_radius)


def _apply_magnetomesh_size_fields(
    builder: _GmshGeometryBuilder,
    geom: MotorGeometry,
    config: MotorConfig,
    density: str,
    airgap_width_mm: float,
    feature_size_scale: float,
) -> dict[str, Any]:
    """MagnetoMesh's own sizes (backend/magnetomesh_sizes.py) as background fields.

    Returns the sizes for the mesh's record.
    """
    slot_points = _slot_corner_points(builder, config)
    where = {
        "gap": {"curves": sorted(builder.curves_by_feature.get("airgap_band", set()))},
        "magnet_corner": {"points": sorted(builder.points_by_feature.get("magnet_corner", set()))},
        "slot_corner": {"points": slot_points},
        "shaft": {"curves": sorted(builder.curves_by_feature.get("shaft_bore", set()))},
    }
    tip = None
    if _surface_block_mesh(config):
        tip = _surface_block_tip_mm(density, _base_lc_mm(config, density))
    sizes = [
        field
        for field in size_fields(
            config,
            density,
            gap_mm=airgap_width_mm,
            shaft_radius_mm=geom.shaft_r,
            slot_tip_mm=tip,
            scale=feature_size_scale,
        )
        if any(where[field.feature].values())
    ]
    fields = [
        _add_threshold_field(
            **where[field.feature],
            size_min_mm=field.size_mm,
            size_max_mm=builder.base_lc_mm,
            dist_min_mm=field.reach_mm,
            dist_max_mm=field.end_mm,
            sampling=80,
        )
        for field in sizes
    ]
    api = _mesh_api()
    api.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
    min_field = api.model.mesh.field.add("Min")
    api.model.mesh.field.setNumbers(min_field, "FieldsList", fields)
    api.model.mesh.field.setAsBackgroundMesh(min_field)
    return {
        "magnetomesh_bulk_size_mm": builder.base_lc_mm,
        "magnetomesh_size_fields_mm": [
            {"feature": field.feature, "size": field.size_mm, "reach": field.reach_mm, "end": field.end_mm}
            for field in sizes
        ],
    }


def _slot_corner_points(builder: _GmshGeometryBuilder, config: MotorConfig) -> list[int]:
    points = sorted(
        builder.points_by_feature.get("slot_mouth", set())
        | builder.points_by_feature.get("slot_tooth_corner", set())
    )
    if _surface_block_mesh(config) and is_outer_rotor(config):
        # Only the exposed shoe corners need this resolution. A
        # two-layer slot also has winding split points on the OD.
        radius = config.stator.OD_mm / 2
        points = [tag for tag in points if math.isclose(math.hypot(*builder.point_xy[tag]), radius, abs_tol=1e-6)]
    return points


def _surface_block_tip_mm(density: str | None, base_lc_mm: float) -> float:
    return min(0.01 if density in {"fine", "very_fine"} else 0.02, base_lc_mm / 30)


def _apply_gmsh_physics_mesh_fields(
    builder: _GmshGeometryBuilder,
    geom: MotorGeometry,
    config: MotorConfig,
    airgap_width_mm: float | None = None,
    feature_size_scale: float = 1.0,
) -> None:
    """Local size fields at the air gap and physics features.

    ``airgap_width_mm`` overrides the inner-rotor gap read from ``geom``; an
    outer rotor passes its gap from the geometry IR. ``feature_size_scale``
    scales the smallest size of every feature field (``ROTOR_LOSS_FEATURE_SIZE_SCALE``).
    """
    fields: list[int] = []
    base_lc = builder.base_lc_mm
    refined_corner_profile = _gmsh_corner_refinement_enabled(config)
    refined_profile = _gmsh_refined_mesh_profile() if refined_corner_profile else None
    far_lc = (
        _gmsh_refined_far_lc_mm(refined_profile, base_lc)
        if refined_profile is not None
        else base_lc
    )
    airgap_width = _airgap_width_mm(geom, config, airgap_width_mm)

    airgap_curves = sorted(builder.curves_by_feature.get("airgap_band", set()))
    if airgap_curves:
        if refined_profile is not None:
            # The experimental corner profile now shifts density budget from
            # the smooth airgap band into local PM/slot corner patches.
            airgap_base_size = base_lc * _gmsh_profile_number(
                refined_profile,
                "airgap",
                "size_base_scale",
            )
            airgap_width_size = airgap_width * _gmsh_profile_number(
                refined_profile,
                "airgap",
                "size_width_scale",
            )
            airgap_size = max(
                _gmsh_profile_number(refined_profile, "airgap", "size_floor_mm"),
                min(airgap_base_size, airgap_width_size),
            )
            airgap_dist_max = max(
                base_lc
                * _gmsh_profile_number(refined_profile, "airgap", "dist_max_base_scale"),
                airgap_width
                * _gmsh_profile_number(refined_profile, "airgap", "dist_max_width_scale"),
            )
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    curves=airgap_curves,
                    size_min_mm=airgap_size,
                    size_max_mm=far_lc,
                    dist_min_mm=airgap_width
                    * _gmsh_profile_number(refined_profile, "airgap", "dist_min_width_scale"),
                    dist_max_mm=airgap_dist_max,
                    sampling=_gmsh_profile_int(refined_profile, "airgap", "sampling"),
                )
            )
        else:
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    curves=airgap_curves,
                    size_min_mm=min(
                        _feature_lc_mm(base_lc, "airgap"),
                        airgap_width * 0.65,
                        base_lc * 0.19,
                    ),
                    size_max_mm=base_lc,
                    dist_min_mm=airgap_width * 0.60,
                    dist_max_mm=max(base_lc * 1.6, airgap_width * 2.2),
                    sampling=140,
                )
            )

    magnet_points = sorted(builder.points_by_feature.get("magnet_corner", set()))
    if magnet_points:
        if refined_profile is not None:
            corner_size, corner_dist_min, corner_dist_max, corner_sampling = (
                _gmsh_refined_corner_threshold(
                    refined_profile,
                    base_lc_mm=base_lc,
                    airgap_width_mm=airgap_width,
                )
            )
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    points=magnet_points,
                    size_min_mm=corner_size,
                    size_max_mm=far_lc,
                    dist_min_mm=corner_dist_min,
                    dist_max_mm=corner_dist_max,
                    sampling=corner_sampling,
                )
            )
        else:
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    points=magnet_points,
                    size_min_mm=_feature_lc_mm(base_lc, "magnet_corner"),
                    size_max_mm=base_lc,
                    dist_min_mm=max(airgap_width * 0.35, base_lc * 0.20),
                    dist_max_mm=max(base_lc * 1.15, airgap_width * 1.6),
                    sampling=80,
                )
            )

    corner_patch = _magnet_corner_patch(config) if magnet_points else None
    if corner_patch is not None:
        # V-shape rotors: leakage through the bridges depends on the field in
        # the steel around each pocket corner, not only at the corner itself.
        # Without a fine mesh over this wider patch, torque and back EMF read
        # several percent high (#285), so it applies with or without the
        # Corner refinement option.
        patch_size, patch_radius, patch_transition, patch_sampling = corner_patch
        fields.append(
            _add_threshold_field(
                size_min_scale=feature_size_scale,
                points=magnet_points,
                size_min_mm=patch_size,
                size_max_mm=far_lc,
                dist_min_mm=patch_radius,
                dist_max_mm=patch_radius + patch_transition,
                sampling=patch_sampling,
            )
        )

    slot_points = _slot_corner_points(builder, config)
    if slot_points:
        if refined_profile is not None:
            slot_size, corner_dist_min, corner_dist_max, corner_sampling = (
                _gmsh_refined_corner_threshold(
                    refined_profile,
                    base_lc_mm=base_lc,
                    airgap_width_mm=airgap_width,
                )
            )
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    points=slot_points,
                    size_min_mm=slot_size,
                    size_max_mm=far_lc,
                    dist_min_mm=corner_dist_min,
                    dist_max_mm=corner_dist_max,
                    sampling=corner_sampling,
                )
            )
        elif _surface_block_mesh(config):
            # The slot opening is a re-entrant corner in the air domain.
            # Refine locally and grade out to the background size. Global
            # refinement alone leaves the small cogging residual mesh-sensitive.
            tip = _surface_block_tip_mm(config.solve_params.mesh_density, base_lc)
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    points=slot_points,
                    size_min_mm=tip,
                    size_max_mm=base_lc,
                    dist_min_mm=tip * 1.5,
                    dist_max_mm=base_lc * 3.5,
                    sampling=80,
                )
            )
        else:
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    points=slot_points,
                    size_min_mm=_feature_lc_mm(base_lc, "slot_mouth"),
                    size_max_mm=base_lc,
                    dist_min_mm=base_lc * 0.25,
                    dist_max_mm=base_lc * 1.10,
                    sampling=80,
                )
            )

    shaft_curves = sorted(builder.curves_by_feature.get("shaft_bore", set()))
    shaft_points = sorted(builder.points_by_feature.get("shaft_bore", set()))
    if refined_profile is not None and (shaft_curves or shaft_points):
        shaft_size, shaft_dist_min, shaft_dist_max, shaft_sampling = (
            _gmsh_refined_shaft_threshold(
                refined_profile,
                base_lc_mm=base_lc,
                shaft_radius_mm=max(0.05, geom.shaft_r),
            )
        )
        fields.append(
            _add_threshold_field(
                size_min_scale=feature_size_scale,
                curves=shaft_curves or None,
                points=shaft_points or None,
                size_min_mm=shaft_size,
                size_max_mm=far_lc,
                dist_min_mm=shaft_dist_min,
                dist_max_mm=shaft_dist_max,
                sampling=shaft_sampling,
            )
        )

    if not fields:
        return
    if refined_profile is not None:
        mesh_min_base = base_lc * _gmsh_profile_number(
            refined_profile,
            "mesh_size_options",
            "min_lc_base_scale",
        )
        mesh_min_airgap = airgap_width * _gmsh_profile_number(
            refined_profile,
            "mesh_size_options",
            "min_lc_airgap_width_scale",
        )
        _apply_gmsh_refined_size_options(
            min_lc_mm=max(
                _gmsh_profile_number(
                    refined_profile,
                    "mesh_size_options",
                    "min_lc_floor_mm",
                ),
                min(mesh_min_base, mesh_min_airgap),
            ),
            max_lc_mm=far_lc,
        )
    api = _mesh_api()
    min_field = api.model.mesh.field.add("Min")
    api.model.mesh.field.setNumbers(min_field, "FieldsList", fields)
    api.model.mesh.field.setAsBackgroundMesh(min_field)


def _add_threshold_field(
    *,
    points: list[int] | None = None,
    curves: list[int] | None = None,
    size_min_mm: float,
    size_max_mm: float,
    dist_min_mm: float,
    dist_max_mm: float,
    sampling: int,
    size_min_scale: float = 1.0,
) -> int:
    size_min_mm *= size_min_scale
    api = _mesh_api()
    distance_field = api.model.mesh.field.add("Distance")
    if points:
        api.model.mesh.field.setNumbers(distance_field, "PointsList", points)
    if curves:
        api.model.mesh.field.setNumbers(distance_field, "CurvesList", curves)
    api.model.mesh.field.setNumber(distance_field, "Sampling", sampling)

    threshold_field = api.model.mesh.field.add("Threshold")
    api.model.mesh.field.setNumber(threshold_field, "InField", distance_field)
    api.model.mesh.field.setNumber(threshold_field, "SizeMin", size_min_mm)
    api.model.mesh.field.setNumber(threshold_field, "SizeMax", size_max_mm)
    api.model.mesh.field.setNumber(threshold_field, "DistMin", dist_min_mm)
    api.model.mesh.field.setNumber(threshold_field, "DistMax", dist_max_mm)
    return threshold_field


def _surface_block_mesh(config: MotorConfig) -> bool:
    return (
        config.topology == "SPM"
        and getattr(config.rotor, "magnet_shape", "arc") in {"bread_loaf", "rectangular"}
        and (not is_outer_rotor(config) or config.rotor.magnet_shape == "bread_loaf")
        and not _gmsh_corner_refinement_enabled(config)
    )


def _base_lc_mm(config: MotorConfig, density: str) -> float:
    density_scale = {
        "coarse": 1.8,
        # Calibrated with physics-aware local fields to track FEMM's Auto mesh
        # scale on Phase A SPM fixtures (~45-50k triangles / ~24-26k nodes).
        # Small 4p/12s motors otherwise over-refine because the airgap
        # threshold field scales from base_lc; keep normal/fine above a floor
        # so these meshes stay comparable to FEMM instead of 5x dense.
        "normal": 0.78,
        "fine": 0.75,
        "very_fine": 0.3,
    }.get(density, 1.0)
    floor_mm = 0.9 if density in {"normal", "fine"} else 0.15
    if density == "fine" and _surface_block_mesh(config):
        # Keep fine distinct from normal on small flat-backed inrunners.
        floor_mm = 0.6
    if is_outer_rotor(config) and density in {"normal", "fine"}:
        # Outrunners are mostly small: the absolute floor, calibrated on inner
        # rotors of 30 mm and up, would leave a tooth tip one element thick.
        floor_mm = config.stator.OD_mm * 0.015 * (1.0 if density == "normal" else 0.75)
    base_lc_mm = max(floor_mm, config.stator.OD_mm * 0.015 * density_scale)
    sizes = _reference_mesh_sizes(config, density)
    return base_lc_mm if sizes is None else base_lc_mm * sizes.base_size_scale


def _feature_lc_mm(base_lc_mm: float, feature: str) -> float:
    scale = {
        "airgap": 0.42,
        "magnet_corner": 0.34,
        "slot_mouth": 0.46,
        "slot_tooth_corner": 1.0,
        "shaft_bore": 0.42,
    }.get(feature, 1.0)
    return max(0.08, base_lc_mm * scale)


def _slot_outer_radius_mm(geom: MotorGeometry) -> float:
    if geom.slots:
        return max(slot.outer_radius_mm for slot in geom.slots)
    return geom.stator_ID_r
