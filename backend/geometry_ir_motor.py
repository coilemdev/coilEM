"""Typed GeometryIR for the production motor mesher and composable builders.

MotorConfig designs keep the reviewed analytic regions and loop objects. This
layer adds the physics needed to lower those regions to the field solver.
The optional v1 exchange format is independent of the design file version.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

from backend.geometry_drawer import MotorGeometry
from backend.geometry_ir import (
    GEOMETRY_IR_VERSION,
    GeometryIRLoop,
    GeometryIRPoint,
    GeometryIRSegment,
    GeometryIRValidationReport,
    validate_geometry_ir,
)
from backend.geometry_ir import (
    GeometryIR as AnalyticGeometry,
)
from backend.geometry_ir import (
    GeometryIRRegion as AnalyticRegion,
)
from backend.geometry_ir import (
    build_geometry_ir as build_analytic_geometry,
)
from backend.geometry_ir_physics import (
    AirgapSpec,
    AirRole,
    MagnetizationModel,
    PhysicalMedium,
    SteelMaterialSpec,
    WindingRegionSpec,
    default_magnet_br_and_mur,
    infer_air_role,
    infer_magnet_spec,
    infer_physical_medium,
    infer_steel_spec,
    infer_winding_spec,
)
from backend.magnet_temperature import solve_magnet_remanence_t
from backend.models import MotorConfig

GEOMETRY_IR_SERIALIZATION_VERSION = "geometry_ir/v1"


def _loop_dict(loop: GeometryIRLoop) -> dict[str, Any]:
    def point(p: GeometryIRPoint) -> list[float]:
        return [p.x_mm, p.y_mm]

    def segment(seg: GeometryIRSegment) -> dict[str, Any]:
        data = dict(kind=seg.kind, start=point(seg.start), end=point(seg.end))
        if seg.center is not None:
            data["center"] = point(seg.center)
        for name in ("radius_mm", "sweep_deg", "boundary_tag"):
            if getattr(seg, name) is not None:
                data[name] = getattr(seg, name)
        return data

    return dict(loop_id=loop.loop_id, kind=loop.kind,
                segments=[segment(seg) for seg in loop.segments],
                points_mm=[point(p) for p in loop.points_mm],
                boundary_tags=list(loop.boundary_tags))


def _read_loop(data: dict[str, Any]) -> GeometryIRLoop:
    def point(pair) -> GeometryIRPoint:
        x, y = pair
        return GeometryIRPoint(float(x), float(y))

    segments = tuple(
        GeometryIRSegment(
            kind=seg["kind"], start=point(seg["start"]), end=point(seg["end"]),
            center=point(seg["center"]) if seg.get("center") is not None else None,
            radius_mm=seg.get("radius_mm"), sweep_deg=seg.get("sweep_deg"),
            boundary_tag=seg.get("boundary_tag"),
        )
        for seg in data["segments"]
    )
    points = (tuple(point(p) for p in data["points_mm"]) if "points_mm" in data
              else tuple(seg.start for seg in segments))
    return GeometryIRLoop(data["loop_id"], data["kind"], segments, points,
                          tuple(data.get("boundary_tags") or ()))


@dataclass(frozen=True)
class GeometryIRRegion(AnalyticRegion):
    medium: PhysicalMedium | None = None
    air_role: AirRole | None = None
    magnet_spec: MagnetizationModel | None = None
    steel_spec: SteelMaterialSpec | None = None
    winding_spec: WindingRegionSpec | None = None

    @property
    def physical_medium(self) -> PhysicalMedium:
        if self.medium is not None:
            return self.medium
        return infer_physical_medium(self.kind, self.material_key)

    @property
    def resolved_air_role(self) -> AirRole | None:
        if self.air_role is not None:
            return self.air_role
        return infer_air_role(self.region_id, self.kind, self.physical_medium)

    @property
    def resolved_steel_spec(self) -> SteelMaterialSpec | None:
        if self.steel_spec is not None:
            return self.steel_spec
        return infer_steel_spec(self.kind, self.material_key)

    @property
    def resolved_winding_spec(self) -> WindingRegionSpec | None:
        if self.winding_spec is not None:
            return self.winding_spec
        return infer_winding_spec(
            region_id=self.region_id,
            kind=self.kind,
            source_group=self.source_group,
            area_mm2=self.area_mm2,
        )

    @property
    def resolved_magnet_spec(self) -> MagnetizationModel | None:
        if self.magnet_spec is not None:
            return self.magnet_spec
        return infer_magnet_spec(
            kind=self.kind,
            material_key=self.material_key,
            source_group=self.source_group,
            magnetization_xy=self.magnetization_xy,
        )

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "region_id": self.region_id,
            "kind": self.kind,
            "medium": self.physical_medium,
            "material_key": self.material_key,
            "loops": [_loop_dict(loop) for loop in self.loops],
            "area_mm2": float(self.area_mm2),
            "motion_group": self.motion_group,
        }
        if self.source_group is not None:
            payload["source_group"] = self.source_group
        if self.magnetization_xy is not None:
            payload["magnetization_xy"] = [
                float(self.magnetization_xy[0]),
                float(self.magnetization_xy[1]),
            ]
        if self.boundary_tags:
            payload["boundary_tags"] = list(self.boundary_tags)
        air_role = self.resolved_air_role
        if air_role is not None:
            payload["air_role"] = air_role
        magnet_spec = self.resolved_magnet_spec
        if magnet_spec is not None:
            payload["magnet_spec"] = magnet_spec.to_dict()
        steel_spec = self.resolved_steel_spec
        if steel_spec is not None:
            payload["steel_spec"] = steel_spec.to_dict()
        winding_spec = self.resolved_winding_spec
        if winding_spec is not None:
            payload["winding_spec"] = winding_spec.to_dict()
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GeometryIRRegion:
        mag_xy_raw = data.get("magnetization_xy")
        mag_xy = (float(mag_xy_raw[0]), float(mag_xy_raw[1])) if mag_xy_raw is not None else None
        return cls(
            region_id=str(data["region_id"]),
            kind=data["kind"],
            material_key=str(data["material_key"]),
            loops=tuple(_read_loop(lp) for lp in data["loops"]),
            area_mm2=float(data["area_mm2"]),
            motion_group=data["motion_group"],
            source_group=data.get("source_group"),
            magnetization_xy=mag_xy,
            boundary_tags=tuple(data.get("boundary_tags") or ()),
            medium=data.get("medium"),
            air_role=data.get("air_role"),
            magnet_spec=(
                MagnetizationModel.from_dict(data["magnet_spec"])
                if data.get("magnet_spec") is not None
                else None
            ),
            steel_spec=(
                SteelMaterialSpec.from_dict(data["steel_spec"])
                if data.get("steel_spec") is not None
                else None
            ),
            winding_spec=(
                WindingRegionSpec.from_dict(data["winding_spec"])
                if data.get("winding_spec") is not None
                else None
            ),
        )


def drawing_magnet_issues(ir: AnalyticGeometry, issues: tuple[str, ...]) -> list[str]:
    """Count the magnets against the number a drawing gives for one pole.

    ``validate_geometry_ir`` expects one magnet per pole, or two for the paired
    layouts. A reference drawing with another number says so in its metadata
    (``magnets_per_pole``), and that number is checked here instead.
    """

    per_pole = ir.metadata.get("magnets_per_pole")
    if not per_pole:
        return list(issues)
    magnets = sum(1 for region in ir.regions if region.kind == "Magnet")
    kept = [issue for issue in issues if not (issue.startswith("expected ") and issue.endswith(f" Magnet regions, found {magnets}"))]
    expected = ir.pole_count * int(per_pole)
    if magnets != expected:
        kept.append(f"expected {expected} Magnet regions, found {magnets}")
    return kept


@dataclass(frozen=True)
class GeometryIR(AnalyticGeometry):
    regions: tuple[GeometryIRRegion, ...]
    airgap: AirgapSpec | None = None

    @property
    def airgap_spec(self) -> AirgapSpec:
        if self.airgap is not None:
            return self.airgap
        return infer_airgap_spec(self)

    def validation_report(self) -> GeometryIRValidationReport:
        report = validate_geometry_ir(self)
        issues = drawing_magnet_issues(self, report.issues)
        if self.topology.upper() not in {"SPM", "IPM"}:
            issues.append(f"Unsupported motor topology {self.topology}")
        for region in self.regions:
            if region.kind == "SlotWinding" and region.resolved_winding_spec is None:
                issues.append(f"{region.region_id} missing winding assignment")
            if region.kind == "Magnet":
                magnet = region.resolved_magnet_spec
                if magnet is None or not math.isfinite(magnet.br_t) or magnet.br_t <= 0:
                    issues.append(f"{region.region_id} missing valid remanence")
        gap = self.airgap_spec
        if not (math.isfinite(gap.r_outer_mm) and gap.r_outer_mm > gap.r_inner_mm > 0):
            issues.append("Invalid airgap annulus bounds")
        return replace(report, issues=tuple(issues))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": GEOMETRY_IR_SERIALIZATION_VERSION,
            "version": self.version,
            "topology": self.topology,
            "ipm_topology": self.ipm_topology,
            "rotor_layout": self.rotor_layout,
            "pole_count": int(self.pole_count),
            "slot_count": int(self.slot_count),
            "airgap": self.airgap_spec.to_dict(),
            "metadata": dict(self.metadata),
            "regions": [region.to_dict() for region in self.regions],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GeometryIR:
        schema = data.get("schema", "geometry_ir/v0")
        if schema not in (GEOMETRY_IR_VERSION, GEOMETRY_IR_SERIALIZATION_VERSION):
            raise ValueError(f"Unsupported geometry IR schema {schema!r}")
        airgap_raw = data.get("airgap")
        return cls(
            version=str(data.get("version", GEOMETRY_IR_VERSION)),
            topology=str(data["topology"]),
            ipm_topology=data.get("ipm_topology"),
            pole_count=int(data["pole_count"]),
            slot_count=int(data["slot_count"]),
            regions=tuple(GeometryIRRegion.from_dict(r) for r in data["regions"]),
            metadata=dict(data.get("metadata") or {}),
            rotor_layout=data.get("rotor_layout", "inner"),
            airgap=AirgapSpec.from_dict(airgap_raw) if airgap_raw is not None else None,
        )


def _loop_radial_span_mm(loop: GeometryIRLoop) -> tuple[float, float]:
    radii: list[float] = []
    for seg in loop.segments:
        radii.append(math.hypot(seg.start.x_mm, seg.start.y_mm))
        radii.append(math.hypot(seg.end.x_mm, seg.end.y_mm))
        if (
            seg.kind == "arc"
            and seg.center is not None
            and seg.radius_mm is not None
            and abs(seg.center.x_mm) <= 1.0e-6
            and abs(seg.center.y_mm) <= 1.0e-6
        ):
            radii.append(float(seg.radius_mm))
    if not radii:
        return (0.0, 0.0)
    return (min(radii), max(radii))


def infer_airgap_spec(ir: GeometryIR) -> AirgapSpec:
    """Derive explicit pure sliding-annulus AirgapSpec from the IR's Airgap region."""
    ag_regions = [
        r for r in ir.regions
        if r.resolved_air_role == "airgap" and r.motion_group == "sliding_airgap"
    ]
    if not ag_regions:
        ag_regions = [r for r in ir.regions if r.resolved_air_role == "airgap"]
    r_inner: float | None = None
    r_outer: float | None = None
    if ag_regions:
        # For an annular airgap with outer boundary loop and inner boundary loop,
        # the pure obstacle-free sliding annulus is [max(inner_loop), min(outer_loop)].
        # This excludes slot-opening air notches or interpole pockets that an imported
        # drawing (such as Prius 2004) may merge into the Airgap polygon.
        annular_bounds: list[tuple[float, float]] = []
        for r in ag_regions:
            if len(r.loops) >= 2:
                spans = [_loop_radial_span_mm(lp) for lp in r.loops]
                # Outer boundary loop has the largest max radius; inner has the smallest min radius
                outer_span = max(spans, key=lambda b: b[1])
                inner_span = min(spans, key=lambda b: b[0])
                if outer_span[0] > inner_span[1]:
                    annular_bounds.append((inner_span[1], outer_span[0]))
                else:
                    annular_bounds.append((inner_span[0], outer_span[1]))
            elif len(r.loops) == 1:
                annular_bounds.append(_loop_radial_span_mm(r.loops[0]))
        if annular_bounds:
            r_inner = max(b[0] for b in annular_bounds)
            r_outer = min(b[1] for b in annular_bounds)
    if r_inner is None or r_outer is None or r_outer <= r_inner:
        if ir.rotor_layout == "outer":
            st_r = ir.metadata.get("airgap_stator_side_radius_mm")
            ro_r = ir.metadata.get("airgap_rotor_side_radius_mm")
            if st_r is not None and ro_r is not None:
                r_inner, r_outer = float(st_r), float(ro_r)
            else:
                r_inner = float(ir.metadata.get("stator_od_mm") or 0.0) * 0.5
                r_outer = r_inner + float(ir.metadata.get("airgap_mm") or 0.0)
        else:
            r_outer = float(ir.metadata.get("stator_id_mm") or 0.0) * 0.5
            r_inner = r_outer - float(ir.metadata.get("airgap_mm") or 0.0)
    if ir.rotor_layout == "outer":
        r_stator, r_rotor = float(r_inner), float(r_outer)
    else:
        r_rotor, r_stator = float(r_inner), float(r_outer)
    return AirgapSpec(
        rotor_layout=ir.rotor_layout,
        r_inner_mm=float(r_inner),
        r_outer_mm=float(r_outer),
        r_rotor_mm=r_rotor,
        r_stator_mm=r_stator,
        r_mid_mm=0.5 * (float(r_inner) + float(r_outer)),
    )


def enrich_geometry_ir_physics(
    ir: AnalyticGeometry,
    *,
    config: MotorConfig | None = None,
) -> GeometryIR:
    """Attach exact typed physical metadata to every region without clobbering explicit specs."""
    custom_sha_by_id: dict[str, str] = {}
    br_t_override: float | None = None
    mu_r_override: float | None = None
    turns_per_coil: int | None = None
    parallel_paths = 1
    winding_layers = int(ir.metadata.get("winding_layers") or 1)

    if config is not None:
        raw_custom = getattr(config.materials, "custom_steels", None) or {}
        custom_iter = raw_custom.values() if isinstance(raw_custom, dict) else raw_custom
        for cs in custom_iter:
            custom_sha_by_id[cs.id] = cs.curve_sha256
        turns_per_coil = int(config.winding.turns_per_coil)
        parallel_paths = max(1, int(config.winding.parallel_paths))
        winding_layers = max(1, int(config.winding.layers))
        _, _, mu_r_override = default_magnet_br_and_mur(f"magnet:{config.materials.magnet_grade}")
        # The same remanence the solver is given; it is derived in one place.
        br_t_override = solve_magnet_remanence_t(config)

    enriched: list[GeometryIRRegion] = []
    for source in ir.regions:
        region = source if isinstance(source, GeometryIRRegion) else GeometryIRRegion(**vars(source))
        medium = region.medium if region.medium is not None else infer_physical_medium(
            region.kind, region.material_key
        )
        air_role = region.air_role if region.air_role is not None else infer_air_role(
            region.region_id, region.kind, medium
        )
        steel_spec = region.steel_spec
        if steel_spec is None and medium == "steel":
            inferred = infer_steel_spec(region.kind, region.material_key)
            if inferred is not None:
                sha = custom_sha_by_id.get(inferred.material_id, inferred.bh_curve_sha256)
                steel_spec = SteelMaterialSpec(
                    material_id=inferred.material_id,
                    role=inferred.role,
                    bh_curve_sha256=sha,
                )
        winding_spec = region.winding_spec
        if winding_spec is None and medium == "winding":
            winding_spec = infer_winding_spec(
                region_id=region.region_id,
                kind=region.kind,
                source_group=region.source_group,
                area_mm2=region.area_mm2,
                winding_layers=winding_layers,
                turns_per_coil=turns_per_coil,
                parallel_paths=parallel_paths,
            )
        magnet_spec = region.magnet_spec
        if magnet_spec is None and medium == "magnet" and region.magnetization_xy is not None:
            magnet_spec = infer_magnet_spec(
                kind=region.kind,
                material_key=region.material_key,
                source_group=region.source_group,
                magnetization_xy=region.magnetization_xy,
                br_t_override=br_t_override,
                mu_r_override=mu_r_override,
            )
        enriched.append(
            replace(
                region,
                medium=medium,
                air_role=air_role,
                steel_spec=steel_spec,
                winding_spec=winding_spec,
                magnet_spec=magnet_spec,
            )
        )

    typed = GeometryIR(**(vars(ir) | {"regions": tuple(enriched)}))
    return replace(typed, airgap=typed.airgap_spec)


GEOMETRY_GRID_DECIMALS = 9


def snap_geometry_ir(ir: AnalyticGeometry, decimals: int = GEOMETRY_GRID_DECIMALS) -> AnalyticGeometry:
    """Round every coordinate, radius, sweep and area to a fixed grid (a billionth of a millimetre).

    Two drawings of the same outline differ in the last bits of their floats, which
    is enough for the mesher to place a few nodes differently. On the grid they are
    the same numbers, so they give the same mesh.
    """

    def value(number: float | None) -> float | None:
        return None if number is None else round(float(number), decimals) + 0.0

    def point(pt):
        return None if pt is None else replace(pt, x_mm=value(pt.x_mm), y_mm=value(pt.y_mm))

    regions = []
    for region in ir.regions:
        loops = []
        for loop in region.loops:
            segments = tuple(
                replace(seg, start=point(seg.start), end=point(seg.end), center=point(seg.center),
                        radius_mm=value(seg.radius_mm), sweep_deg=value(seg.sweep_deg))
                for seg in loop.segments
            )
            loops.append(replace(loop, segments=segments, points_mm=tuple(point(pt) for pt in loop.points_mm)))
        direction = region.magnetization_xy
        if direction is not None:
            # A unit vector: twelve places keeps the direction to a billionth of a degree.
            direction = tuple(round(float(v), 12) + 0.0 for v in direction)
        regions.append(replace(region, loops=tuple(loops), area_mm2=value(region.area_mm2), magnetization_xy=direction))
    return replace(ir, regions=tuple(regions))


def build_geometry_ir(
    config: MotorConfig,
    *,
    geom: MotorGeometry | None = None,
    rotor_angle_deg: float | None = None,
    on_grid: bool = True,
) -> GeometryIR:
    """Preserve exact production boundaries, including imported references and legacy arcs.

    The composable builders draw every design they can; the rest (imported and
    HoleM50 rotors) keep the drawing below. COILEM_SHARED_GEOMETRY=0 keeps the
    drawing below for every default design: the fallback to the 0.6.0 drawing.

    Either drawing is put on the coordinate grid when the builders are on, or when
    COILEM_GEOMETRY_GRID=1 asks for it with them off: on the grid the two drawings
    give the same mesh, so that setting is the like-for-like baseline for the builders.

    ``on_grid=False`` gives the same drawing before the grid. The mesher asks for it
    when it cuts a sector, which it puts on the grid in the frame it meshes it in.
    """
    from backend.geometry_ir_from_config import (  # noqa: PLC0415 - the conversion imports this module
        SharedGeometryUnsupported,
        build_product_geometry_ir,
        geometry_grid_enabled,
        shared_geometry_enabled,
    )
    from backend.geometry_shapes import magnet_shape_id, radially_magnetized, require_enabled, require_experimental

    inset = config.rotor.magnet_mounting == "inset"
    radial = radially_magnetized(config.rotor)
    if config.rotor.magnet_shape != "arc" or config.stator.slot_shape != "parallel_tooth" or inset or radial:
        # Only the builders draw these, whatever COILEM_SHARED_GEOMETRY says.
        require_enabled(magnet_shape_id(config.rotor))
        require_enabled(config.stator.slot_shape)
        if radial:
            require_experimental("Radial magnetization")
        return build_product_geometry_ir(config, geom=geom, on_grid=on_grid)
    if config.solve_params and config.solve_params.mesher == "triangle":
        # Triangle needs a single shared point for each coincident endpoint.
        # Use the gridded builders even when legacy Gmsh geometry is selected.
        return build_product_geometry_ir(config, geom=geom, on_grid=on_grid)
    if shared_geometry_enabled():
        try:
            return build_product_geometry_ir(config, geom=geom, on_grid=on_grid)
        except SharedGeometryUnsupported:
            pass
    analytic = build_analytic_geometry(config, geom=geom, rotor_angle_deg=rotor_angle_deg)
    if on_grid and geometry_grid_enabled():
        analytic = snap_geometry_ir(analytic)
    return enrich_geometry_ir_physics(analytic, config=config)
