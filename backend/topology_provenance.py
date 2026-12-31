"""Topology-aware geometry and mesh-policy provenance helpers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from backend.mesh_generator import effective_mesh_generator
from backend.models import MotorConfig
from backend.reference_models import reference_model
from backend.solver_environment import solver_setting

# v3: config.materials joined the payload. The solve-mesh artifact's physics
# contract embeds material KEYS per region (e.g. "magnet:N42",
# "steel:stator:M19", backend/geometry_ir.py) and the Rust solver resolves
# imported-mesh materials FROM those keys (materials.rs
# material_from_contract_key) — so a frozen Mesh-tab artifact is only valid
# for the materials it was built with. Before v3, changing magnet grade or
# steel after freezing a mesh silently solved with the stale grade.
# v4: the stator tooth-shoe settings joined the geometry block. geometry_ir
# builds the bore from them, so before v4 two designs that differed only in
# their tooth shoe shared one signature and could reuse each other's cached
# per-angle meshes.
# v5: concentrated windings with q < 1 became tooth coils (#91). Cached meshes
# carry each slot's phase and direction in their region labels, and a re-bake
# reuses those labels, so a v4 mesh would drive the old slot map.
MAGNETO2D_MESH_SIGNATURE_VERSION = "magneto2d_mesh_signature/v5"
TOPOLOGY_PROVENANCE_SCHEMA_VERSION = "openem.topology_provenance.v1"
HOLEM50_DIMENSIONS = tuple(f"holem50_{axis}{index}_mm" for axis in "wh" for index in range(5))


def _section(config: MotorConfig | Mapping[str, Any], name: str) -> Any:
    if isinstance(config, Mapping):
        return config.get(name) or {}
    return getattr(config, name, None)


def _value(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _effective_solve_value(solve_params: Any, method_name: str) -> float | None:
    method = getattr(solve_params, method_name, None)
    if callable(method):
        return _float_or_none(method())
    return None


def build_topology_geometry_provenance(
    config: MotorConfig | Mapping[str, Any],
) -> dict[str, Any]:
    """Return topology and geometry fields that make mesh artifacts distinct."""
    stator = _section(config, "stator")
    rotor = _section(config, "rotor")
    winding = _section(config, "winding")

    # An outer rotor is a ring around the stator: its inside faces the gap, and the magnets sit on it.
    outer = _value(config, "rotor_layout", "inner") == "outer"

    stator_id_mm = _float_or_none(_value(stator, "ID_mm"))
    rotor_od_mm = _float_or_none(_value(rotor, "OD_mm"))
    magnet_thickness_mm = _float_or_none(_value(rotor, "magnet_thickness_mm"))

    stator_inner_radius_mm = stator_id_mm / 2.0 if stator_id_mm is not None else None
    rotor_outer_radius_mm = rotor_od_mm / 2.0 if rotor_od_mm is not None else None
    if outer:
        rotor_id_mm, stator_od_mm = _float_or_none(_value(rotor, "ID_mm")), _float_or_none(_value(stator, "OD_mm"))
        magnet_outer_radius_mm = rotor_id_mm / 2.0 if rotor_id_mm is not None else None
        iron_gap_mm = (
            magnet_outer_radius_mm - stator_od_mm / 2.0
            if magnet_outer_radius_mm is not None and stator_od_mm is not None
            else None
        )
        airgap_mm = iron_gap_mm - magnet_thickness_mm if iron_gap_mm is not None and magnet_thickness_mm is not None else None
    else:
        magnet_outer_radius_mm = (
            rotor_outer_radius_mm + magnet_thickness_mm
            if rotor_outer_radius_mm is not None and magnet_thickness_mm is not None
            else None
        )
        iron_gap_mm = (
            stator_inner_radius_mm - rotor_outer_radius_mm
            if stator_inner_radius_mm is not None and rotor_outer_radius_mm is not None
            else None
        )
        airgap_mm = (
            stator_inner_radius_mm - magnet_outer_radius_mm
            if stator_inner_radius_mm is not None and magnet_outer_radius_mm is not None
            else None
        )
    block = {}
    if _value(rotor, "magnet_shape", "arc") != "arc":
        from backend.geometry_shapes import surface_profile

        profile = surface_profile(
            outer=outer, radius=_value(rotor, "ID_mm" if outer else "OD_mm") / 2,
            poles=_value(rotor, "pole_count"), width=_value(rotor, "magnet_width_mm"),
            thickness=magnet_thickness_mm, shape=_value(rotor, "magnet_shape"),
            edge=_value(rotor, "magnet_edge_thickness_mm"), seat=_value(rotor, "magnet_seat"),
        )
        block = {"magnet_shape": _value(rotor, "magnet_shape"), "magnet_seat": profile.seat,
                 "magnet_edge_thickness_mm": profile.edge, "rotor_layout": "outer" if outer else "inner",
                 "seat_radius_mm": profile.back, "iron_radius_mm": profile.iron_radius,
                 "magnet_envelope_mm": profile.envelope}
        if not outer or block["magnet_shape"] == "bread_loaf":
            block["slot_corner_mesh_version"] = 2
        magnet_outer_radius_mm = profile.iron_radius if outer else profile.envelope
        airgap_mm = profile.envelope - _value(stator, "OD_mm") / 2 if outer else stator_inner_radius_mm - profile.envelope
    # Steel instead of air between the magnets: a different mesh from the same dimensions.
    mounting = {"magnet_mounting": "inset"} if _value(rotor, "magnet_mounting", "surface") == "inset" else {}
    # A radial field in the magnets: the same outline, other directions in the mesh's magnet elements.
    if _value(rotor, "magnetization", "parallel") == "radial":
        mounting["magnetization"] = "radial"
    winding_payload = {
        "type": _value(winding, "type"),
        "turns_per_coil": _value(winding, "turns_per_coil"),
        "layers": _value(winding, "layers"),
        "parallel_paths": _value(winding, "parallel_paths"),
    }
    coil_span = _value(winding, "coil_span")
    if coil_span is not None:
        winding_payload["coil_span"] = coil_span

    reference = {}
    model = reference_model(_value(config, "geometry_reference"))
    if model is not None:
        reference = {"geometry_reference": model.reference_id, "geometry_asset_sha256": model.geometry_asset_sha256()}
    # The HoleM50 pocket is drawn from these ten dimensions and nothing above names them,
    # so two such rotors would otherwise share one signature and one cached mesh. A
    # reference model is drawn from its asset (hashed above) and no other rotor family
    # reads them, so every other signature stays as it was.
    holem50 = {}
    if model is None and _value(rotor, "ipm_topology") == "pyleecan_holem50":
        holem50 = {"holem50": {name: _value(rotor, name) for name in HOLEM50_DIMENSIONS}}

    return {
        "schema_version": TOPOLOGY_PROVENANCE_SCHEMA_VERSION,
        **reference,
        "topology": _value(config, "topology"),
        "stator": {
            "OD_mm": _value(stator, "OD_mm"),
            "ID_mm": _value(stator, "ID_mm"),
            "slot_count": _value(stator, "slot_count"),
            "stack_length_mm": _value(stator, "stack_length_mm"),
            **({k: _value(stator, k) for k in ("slot_shape", "slot_width_mm", "slot_bottom_radius_mm")
                if _value(stator, k) is not None}
               if _value(stator, "slot_shape", "parallel_tooth") != "parallel_tooth" else {}),
            "slot_opening_mm": _value(stator, "slot_opening_mm"),
            "tooth_width_mm": _value(stator, "tooth_width_mm"),
            "yoke_thickness_mm": _value(stator, "yoke_thickness_mm"),
            "tooth_shoe_enabled": _value(stator, "tooth_shoe_enabled"),
            "tooth_shoe_height_mm": _value(stator, "tooth_shoe_height_mm"),
            "tooth_shoe_overhang_mm": _value(stator, "tooth_shoe_overhang_mm"),
        },
        "rotor": {
            **block,
            **mounting,
            "OD_mm": _value(rotor, "OD_mm"),
            "ID_mm": _value(rotor, "ID_mm"),
            "pole_count": _value(rotor, "pole_count"),
            "magnet_thickness_mm": _value(rotor, "magnet_thickness_mm"),
            "magnet_width_mm": _value(rotor, "magnet_width_mm"),
            "magnet_embrace": _value(rotor, "magnet_embrace"),
            "bridge_thickness_mm": _value(rotor, "bridge_thickness_mm"),
            "ipm_topology": _value(rotor, "ipm_topology"),
            "flat_buried_magnet_shape": _value(
                rotor,
                "flat_buried_magnet_shape",
            ),
            "side_bridge_thickness_mm": _value(rotor, "side_bridge_thickness_mm"),
            "pocket_clearance_mm": _value(rotor, "pocket_clearance_mm"),
            "magnet_angle_deg": _value(rotor, "magnet_angle_deg"),
            "v_angle_deg": _value(rotor, "v_angle_deg"),
            "v_depth_mm": _value(rotor, "v_depth_mm"),
            "inner_web_thickness_mm": _value(rotor, "inner_web_thickness_mm"),
            "outer_bridge_thickness_mm": _value(rotor, "outer_bridge_thickness_mm"),
            "flux_barrier_count": _value(rotor, "flux_barrier_count"),
            "barrier_widths_mm": _value(rotor, "barrier_widths_mm"),
            **holem50,
        },
        "winding": winding_payload,
        "derived": {
            "rotor_outer_radius_mm": rotor_outer_radius_mm,
            "stator_inner_radius_mm": stator_inner_radius_mm,
            "rotor_to_stator_radial_gap_mm": iron_gap_mm,
            "spm_magnet_outer_radius_mm": magnet_outer_radius_mm,
            "spm_airgap_mm": airgap_mm,
        },
    }


# v2: the strip covers only the rotor's side of the gap. The mesher's graded
# air stays on the stator side, so cached v1 meshes are not interchangeable.
SLIDING_AIRGAP = "conforming_sliding_airgap/v2"


def uses_sliding_airgap(config: MotorConfig | Mapping[str, Any]) -> bool:
    """Gmsh slides the rotor of a bread-loaf motor, unless COILEM_SLIDING_AIRGAP is 0.

    MagnetoMesh meshes the whole motor again at each position, also when
    COILEM_MESHER chooses it for a design that names Gmsh.
    """
    params = _section(config, "solve_params")
    # A plain dict may leave the mesher out; it is MagnetoMesh then, as in the mesh policy below.
    mesher = _value(params, "mesher") or "magnetomesh"
    return (
        _value(_section(config, "rotor"), "magnet_shape") == "bread_loaf"
        and _value(config, "topology") == "SPM"
        and mesher == "gmsh"
        and effective_mesh_generator(config) == "gmsh"
        and _value(params, "symmetry", "full") == "full"
        and _value(params, "rotor_rotation_model") == "remesh_per_step"
        and solver_setting("COILEM_SLIDING_AIRGAP", "1") != "0"
    )


def build_mesh_policy_provenance(
    config: MotorConfig | Mapping[str, Any],
) -> dict[str, Any]:
    """Return mesh-policy fields that affect generated or imported mesh use."""
    solve_params = _section(config, "solve_params")
    policy = {
        "mesh_source": _value(solve_params, "mesh_source", "native"),
        "mesh_density": _value(solve_params, "mesh_density", "normal"),
        "mesher": _value(solve_params, "mesher", "magnetomesh"),
        "corner_refinement": bool(_value(solve_params, "corner_refinement", False)),
        "slot_sidewall_refinement": bool(
            _value(solve_params, "slot_sidewall_refinement", False)
        ),
        "rotor_rotation_model": _value(solve_params, "rotor_rotation_model", "fixed_mesh"),
    }
    # Precise is the node placement every earlier mesh used, so it adds no key:
    # those meshes keep their signatures and evidence hashes, and Fast ones differ.
    # It is a Gmsh setting: MagnetoMesh makes the same mesh with either value.
    mesh_build = _value(solve_params, "mesh_build", "precise")
    if mesh_build != "precise" and effective_mesh_generator(config) != "magnetomesh":
        policy["mesh_build"] = mesh_build
    # The full circle is what every earlier mesh covered, so it adds no key
    # either; a sector request gets its own signature and cache entries.
    symmetry = _value(solve_params, "symmetry", "full")
    if symmetry != "full":
        policy["symmetry"] = symmetry
    if policy["mesher"] == "triangle":
        # A plain dict of a version before 0.8.0. The parsed design says the same.
        policy["mesher"] = "magnetomesh"
    if uses_sliding_airgap(config):
        policy["motion_interface"] = SLIDING_AIRGAP
    # The product's own drawing off the coordinate grid (COILEM_SHARED_GEOMETRY=0)
    # adds no key either: it is what every mesh of 0.6.0 and earlier was made from.
    # The shared builders and the grid move mesh nodes, so their meshes must not be
    # reused by a process drawing the other way (or the reverse) from a shared cache.
    from backend.geometry_ir_from_config import geometry_drawing_setting  # noqa: PLC0415 - avoids an import cycle

    drawing = geometry_drawing_setting()
    if drawing:
        policy["geometry_drawing"] = drawing
    # Gmsh adds no key, so its signatures and evidence hashes stay
    # identical; MagnetoMesh (chosen in the design or by COILEM_MESHER) gets its own.
    if effective_mesh_generator(config) == "magnetomesh":
        policy["mesh_generator"] = "magnetomesh"
        # A design that names no largest element adds no key, so its meshes keep their signatures.
        largest = _value(solve_params, "largest_element_mm")
        if largest is not None:
            policy["largest_element_mm"] = float(largest)
    return policy


def build_topology_provenance(
    config: MotorConfig | Mapping[str, Any],
) -> dict[str, Any]:
    """Return the topology provenance block stored on payloads and artifacts."""
    return {
        "schema_version": TOPOLOGY_PROVENANCE_SCHEMA_VERSION,
        "mesh_signature_version": MAGNETO2D_MESH_SIGNATURE_VERSION,
        "geometry": build_topology_geometry_provenance(config),
        "mesh_policy": build_mesh_policy_provenance(config),
    }


def build_mesh_signature_payload(
    config: MotorConfig,
) -> dict[str, Any]:
    """Return the stable payload hashed for mesh cache compatibility."""
    debug = _section(config, "debug")
    solve_params = _section(config, "solve_params")
    materials = _section(config, "materials")
    return {
        "version": MAGNETO2D_MESH_SIGNATURE_VERSION,
        "topology_provenance": build_topology_provenance(config),
        "materials": {
            "stator_steel": _value(materials, "stator_steel"),
            "rotor_steel": _value(materials, "rotor_steel"),
            "magnet_grade": _value(materials, "magnet_grade"),
            "conductor": _value(materials, "conductor"),
        },
        "mesh_policy_effective": {
            "effective_step_deg": _effective_solve_value(solve_params, "effective_step_deg"),
            "effective_native_loaded_sweep_range_deg": _effective_solve_value(
                solve_params,
                "effective_native_loaded_sweep_range_deg",
            ),
        },
        "debug": {
            "slotless_noload_diagnostic": bool(
                _value(debug, "slotless_noload_diagnostic", False)
            ),
            "slotted_noload_diagnostic": bool(
                _value(debug, "slotted_noload_diagnostic", False)
            ),
            "loaded_field_diagnostic": bool(_value(debug, "loaded_field_diagnostic", False)),
            "probe_angle_deg": _value(debug, "probe_angle_deg", None),
        },
    }
