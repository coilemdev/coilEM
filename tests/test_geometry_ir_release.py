"""Generic geometry and physical metadata for the release motor families."""
import json
from dataclasses import replace

import pytest

from backend.custom_materials import CustomSteel, curve_digest
from backend.geometry_ir import build_geometry_ir as build_analytic_geometry
from backend.geometry_ir_builders import (
    FlatIpmRotorSpec,
    GenericStatorSpec,
    SingleVIpmRotorSpec,
    SpmRotorSpec,
    compose_radial_motor_ir,
    rotate_geometry_ir,
)
from backend.geometry_ir_motor import GeometryIR, build_geometry_ir, enrich_geometry_ir_physics
from backend.geometry_ir_physics import ExcitationState, GeometryIRPhysicsError
from backend.models import MotorConfig
from backend.reference_models import prius as prius_ref


def _custom_rotor_steel() -> CustomSteel:
    pts = [(0.0, 0.0), (1.0, 200.0), (1.5, 1800.0), (1.9, 25000.0), (2.1, 150000.0)]
    sha = curve_digest(pts)
    tmp = CustomSteel.model_construct(
        id="custom:" + "0" * 64,
        name="NO20 Synthetic",
        source="unit-test",
        lamination_thickness_mm=0.2,
        bh_curve=pts,
        curve_sha256=sha,
    )
    return CustomSteel(
        id=tmp.content_id(),
        name="NO20 Synthetic",
        source="unit-test",
        lamination_thickness_mm=0.2,
        bh_curve=pts,
        curve_sha256=sha,
    )


def _inner_spm_config(*, layers: int = 2, shoe: bool = True, winding_type: str = "concentrated") -> MotorConfig:
    rotor_custom = _custom_rotor_steel()
    return MotorConfig.model_validate(
        {
            "topology": "SPM",
            "stator": {
                "OD_mm": 120.0,
                "ID_mm": 72.0,
                "slot_count": 12,
                "stack_length_mm": 50.0,
                "slot_opening_mm": 5.0,
                "tooth_width_mm": 8.0,
                "yoke_thickness_mm": 8.0,
                "tooth_shoe_enabled": shoe,
                "tooth_shoe_height_mm": 1.5,
                "tooth_shoe_overhang_mm": 1.2,
            },
            "rotor": {
                "OD_mm": 62.0,
                "ID_mm": 24.0,
                "magnet_thickness_mm": 4.0,
                "magnet_width_mm": 19.0,
                "pole_count": 8,
            },
            "winding": {
                "type": winding_type,
                "layers": layers,
                "turns_per_coil": 20,
                "parallel_paths": 1,
            },
            "materials": {
                "stator_steel": "M350-50A",
                "rotor_steel": rotor_custom.id,
                "custom_steels": {rotor_custom.id: rotor_custom.model_dump(mode="json")},
                "magnet_grade": "N42",
                "conductor": "copper",
            },
            "solve_params": {
                "current_amplitude_A": 15.0,
                "current_amplitude_convention": "rms",
                "current_angle_deg": 0.0,
                "rated_speed_rpm": 3000.0,
            },
        }
    )


def _outer_spm_config(*, shoe: bool = True, layers: int = 2) -> MotorConfig:
    rotor_custom = _custom_rotor_steel()
    return MotorConfig.model_validate(
        {
            "topology": "SPM",
            "rotor_layout": "outer",
            "stator": {
                "OD_mm": 52.0,
                "ID_mm": 20.0,
                "slot_count": 12,
                "stack_length_mm": 20.0,
                "slot_opening_mm": 3.0,
                "tooth_width_mm": 4.5,
                "yoke_thickness_mm": 4.0,
                "tooth_shoe_enabled": shoe,
                "tooth_shoe_height_mm": 1.0,
                "tooth_shoe_overhang_mm": 0.8,
            },
            "rotor": {
                "OD_mm": 64.0,
                "ID_mm": 58.0,
                "magnet_thickness_mm": 2.2,
                "magnet_width_mm": 10.0,
                "pole_count": 14,
            },
            "winding": {
                "type": "concentrated",
                "layers": layers,
                "turns_per_coil": 12,
                "parallel_paths": 1,
            },
            "materials": {
                "stator_steel": "M350-50A",
                "rotor_steel": rotor_custom.id,
                "custom_steels": {rotor_custom.id: rotor_custom.model_dump(mode="json")},
                "magnet_grade": "N48",
                "conductor": "copper",
            },
            "solve_params": {
                "current_amplitude_A": 10.0,
                "current_amplitude_convention": "rms",
                "current_angle_deg": 0.0,
                "rated_speed_rpm": 4000.0,
            },
        }
    )


def _v_shape_ipm_config() -> MotorConfig:
    rotor_custom = _custom_rotor_steel()
    return MotorConfig.model_validate(
        {
            "topology": "IPM",
            "stator": {
                "OD_mm": 160.0,
                "ID_mm": 104.0,
                "slot_count": 24,
                "stack_length_mm": 60.0,
                "slot_opening_mm": 3.5,
                "tooth_width_mm": 7.0,
                "yoke_thickness_mm": 12.0,
                "tooth_shoe_enabled": True,
                "tooth_shoe_height_mm": 1.5,
                "tooth_shoe_overhang_mm": 0.8,
            },
            "rotor": {
                "OD_mm": 102.0,
                "ID_mm": 36.0,
                "magnet_thickness_mm": 4.5,
                "magnet_width_mm": 15.0,
                "pole_count": 4,
                "ipm_topology": "v_shape",
                "v_angle_deg": 115.0,
                "v_depth_mm": 18.0,
                "inner_web_thickness_mm": 3.0,
                "outer_bridge_thickness_mm": 0.8,
                "side_bridge_thickness_mm": 1.2,
                "pocket_clearance_mm": 0.3,
            },
            "winding": {
                "type": "distributed",
                "layers": 2,
                "turns_per_coil": 16,
                "parallel_paths": 1,
            },
            "materials": {
                "stator_steel": "M350-50A",
                "rotor_steel": rotor_custom.id,
                "custom_steels": {rotor_custom.id: rotor_custom.model_dump(mode="json")},
                "magnet_grade": "N42",
                "conductor": "copper",
            },
            "solve_params": {
                "current_amplitude_A": 40.0,
                "current_amplitude_convention": "rms",
                "current_angle_deg": 25.0,
                "rated_speed_rpm": 3000.0,
            },
        }
    )


def _flat_ipm_config() -> MotorConfig:
    return MotorConfig.model_validate(
        {
            "topology": "IPM",
            "stator": {
                "OD_mm": 140.0,
                "ID_mm": 90.0,
                "slot_count": 12,
                "stack_length_mm": 50.0,
                "slot_opening_mm": 4.5,
                "tooth_width_mm": 10.0,
                "yoke_thickness_mm": 10.0,
                "tooth_shoe_enabled": False,
            },
            "rotor": {
                "OD_mm": 88.0,
                "ID_mm": 30.0,
                "magnet_thickness_mm": 4.0,
                "magnet_width_mm": 22.0,
                "pole_count": 4,
                "ipm_topology": "flat_buried",
                "bridge_thickness_mm": 0.9,
                "side_bridge_thickness_mm": 1.5,
                "pocket_clearance_mm": 0.25,
            },
            "winding": {
                "type": "concentrated",
                "layers": 2,
                "turns_per_coil": 18,
                "parallel_paths": 1,
            },
            "materials": {
                "stator_steel": "M350-50A",
                "rotor_steel": "M350-50A",
                "magnet_grade": "N42",
                "conductor": "copper",
            },
            "solve_params": {
                "current_amplitude_A": 25.0,
                "current_amplitude_convention": "rms",
                "current_angle_deg": 15.0,
                "rated_speed_rpm": 2000.0,
            },
        }
    )


def test_physical_metadata_and_json_roundtrip_across_families():
    configs = [
        ("inner_spm", _inner_spm_config()),
        ("outer_spm", _outer_spm_config()),
        ("flat_ipm", _flat_ipm_config()),
        ("v_shape_ipm", _v_shape_ipm_config()),
        ("prius_2004", MotorConfig.model_validate(prius_ref.case_config("prius-2004-loaded-torque-v1"))),
    ]
    for name, cfg in configs:
        # Attaching the typed physical data changes nothing in the drawing it is given.
        original = build_analytic_geometry(cfg, rotor_angle_deg=0.0)
        typed = enrich_geometry_ir_physics(original, config=cfg)
        assert len(original.regions) == len(typed.regions)
        for before, after in zip(original.regions, typed.regions, strict=True):
            for attr, value in vars(before).items():
                assert getattr(after, attr) == value, (name, before.region_id, attr)
        # The drawing a solve uses (the shared builders where they can draw the design)
        # has the same regions in the same order, under the same names.
        ir = build_geometry_ir(cfg, rotor_angle_deg=0.0)
        named = ("region_id", "kind", "material_key", "motion_group")
        assert [tuple(getattr(r, attr) for attr in named) for r in ir.regions] == [
            tuple(getattr(r, attr) for attr in named) for r in original.regions
        ], name
        report = ir.validation_report()
        assert report.issues == (), f"{name} failed validation: {report.issues}"

        # Distinct rotor vs stator steel preserved
        stator_steels = {r.resolved_steel_spec.material_id for r in ir.regions if r.kind in {"StatorYoke", "StatorTooth"}}
        rotor_steels = {r.resolved_steel_spec.material_id for r in ir.regions if r.kind == "RotorCore"}
        assert stator_steels == {cfg.materials.stator_steel}
        assert rotor_steels == {cfg.materials.rotor_steel}

        # Every region has valid 4-class physical medium
        for r in ir.regions:
            assert r.physical_medium in {"steel", "magnet", "winding", "air"}
            if r.kind == "Magnet":
                assert r.resolved_magnet_spec is not None
                assert r.resolved_magnet_spec.br_t > 0.0
            if r.kind == "SlotWinding":
                ws = r.resolved_winding_spec
                assert ws is not None and ws.area_mm2 == pytest.approx(r.area_mm2)
            if r.kind == "Airgap":
                assert r.resolved_air_role == "airgap"

        # Explicit AirgapSpec inner vs outer consistency
        ag = ir.airgap_spec
        assert ag.r_outer_mm > ag.r_inner_mm > 0.0
        assert ag.r_mid_mm == pytest.approx(0.5 * (ag.r_inner_mm + ag.r_outer_mm))
        if ir.rotor_layout == "outer":
            assert ag.r_stator_mm == pytest.approx(ag.r_inner_mm)
            assert ag.r_rotor_mm == pytest.approx(ag.r_outer_mm)
        else:
            assert ag.r_rotor_mm == pytest.approx(ag.r_inner_mm)
            assert ag.r_stator_mm == pytest.approx(ag.r_outer_mm)

        # JSON serialization round-trip preserves exact physical specs
        raw_json = json.dumps(ir.to_dict())
        restored = GeometryIR.from_dict(json.loads(raw_json))
        assert restored.topology == ir.topology
        assert restored.rotor_layout == ir.rotor_layout
        assert restored.airgap_spec == ir.airgap_spec
        assert len(restored.regions) == len(ir.regions)
        for orig, rec in zip(ir.regions, restored.regions):
            assert rec.region_id == orig.region_id
            assert rec.physical_medium == orig.physical_medium
            assert rec.resolved_air_role == orig.resolved_air_role
            assert rec.resolved_steel_spec == orig.resolved_steel_spec
            assert rec.resolved_winding_spec == orig.resolved_winding_spec
            assert rec.resolved_magnet_spec == orig.resolved_magnet_spec


def _stator_inner(
    *,
    slot_count: int = 24,
    r_in: float = 52.0,
    r_out: float = 82.0,
    yoke: float = 11.0,
    tooth: float = 6.5,
    slot_shape: str = "parallel_tooth",
    layers: int = 2,
    split_mode: str = "radial",
) -> GenericStatorSpec:
    return GenericStatorSpec(
        rotor_layout="inner",
        slot_count=slot_count,
        inner_radius_mm=r_in,
        outer_radius_mm=r_out,
        yoke_thickness_mm=yoke,
        tooth_width_mm=tooth,
        slot_shape=slot_shape,  # type: ignore[arg-type]
        slot_opening_mm=3.0,
        tooth_shoe_height_mm=1.4,
        layers=layers,
        layer_split_mode=split_mode,  # type: ignore[arg-type]
        turns_per_coil=14,
        parallel_paths=1,
        stack_length_mm=60.0,
    )


def _stator_outer(slot_shape: str = "parallel_tooth") -> GenericStatorSpec:
    return GenericStatorSpec(
        rotor_layout="outer",
        slot_count=12,
        inner_radius_mm=10.0,
        outer_radius_mm=28.0,
        yoke_thickness_mm=4.5,
        tooth_width_mm=3.8,
        slot_shape=slot_shape,  # type: ignore[arg-type]
        slot_opening_mm=2.0,
        tooth_shoe_height_mm=1.0,
        layers=2,
        layer_split_mode="side_by_side",
        turns_per_coil=18,
        parallel_paths=1,
        stack_length_mm=25.0,
    )



@pytest.mark.parametrize("rotor", [
    SpmRotorSpec(pole_count=8),
    SpmRotorSpec(pole_count=14, rotor_layout="outer", inner_radius_mm=29.0, outer_radius_mm=36.0, magnet_thickness_mm=3.0),
    FlatIpmRotorSpec(pole_count=8, outer_radius_mm=51.0, shaft_radius_mm=18.0,
                     magnet_width_mm=16.0, magnet_thickness_mm=4.0, magnet_center_radius_mm=43.0, pocket_extension_mm=2.5),
    SingleVIpmRotorSpec(pole_count=8, outer_radius_mm=51.0, shaft_radius_mm=18.0),
])
def test_compose_radial_motor(rotor):
    stator = _stator_outer() if rotor.rotor_layout == "outer" else _stator_inner(
        slot_count=24, r_in=52.0, r_out=82.0, slot_shape="parallel_tooth"
    )
    ir = compose_radial_motor_ir(stator, rotor)
    restored = GeometryIR.from_dict(json.loads(json.dumps(ir.to_dict())))
    assert not restored.validation_report().issues
    assert restored.to_dict() == ir.to_dict()
    moved = rotate_geometry_ir(restored, 15.0)
    assert not moved.validation_report().issues
    for a, b in zip(restored.regions, moved.regions):
        if a.motion_group == "stationary":
            assert a == b
        if a.kind == "Magnet":
            assert a.magnetization_xy != b.magnetization_xy
            assert a.magnet_spec.br_t == b.magnet_spec.br_t


def test_solve_uses_typed_winding_and_actual_meshed_area(monkeypatch):
    from backend import gmsh_solver

    config = _inner_spm_config()
    config.solve_params.mesh_density = "coarse"
    artifact = gmsh_solver.run_gmsh_mesh_preview(config, rotor_angle_deg=13.0)["solve_mesh_artifact"]
    densities = {}
    for region, density in zip(artifact["element_region_ids"], artifact["element_current_density_a_per_m2"], strict=True):
        densities.setdefault(region, set()).add(density)
    excitation = ExcitationState.from_motor_config(config, 13.0)
    windings = [r for r in build_geometry_ir(config).regions if r.kind == "SlotWinding"]
    meshed = {r["id"]: r["winding"]["area_mm2"] for r in artifact["physics_contract"]["regions"] if r["kind"] == "SlotWinding"}
    expected = {r.region_id: excitation.current_density_for_winding(r.winding_spec, area_mm2=meshed[r.region_id]) for r in windings}
    assert any(expected.values())
    for region_id, density in expected.items():
        assert list(densities[region_id]) == [pytest.approx(density, rel=1e-12)]
    with pytest.raises(GeometryIRPhysicsError, match="positive area"):
        excitation.current_density_for_winding(windings[0].winding_spec, area_mm2=0.0)

    # The typed winding says which phase a coil side carries, not the name of its group.
    drawn = gmsh_solver.build_geometry_ir
    monkeypatch.setattr(gmsh_solver, "build_geometry_ir", lambda *args, **options: (
        lambda ir: replace(ir, regions=tuple(replace(r, source_group=None) for r in ir.regions)))(drawn(*args, **options)))
    unnamed = gmsh_solver.run_gmsh_mesh_preview(config, rotor_angle_deg=13.0)["solve_mesh_artifact"]
    assert unnamed["element_current_density_a_per_m2"] == artifact["element_current_density_a_per_m2"]


def test_unsupported_ir_schema_rejected():
    data = build_geometry_ir(_flat_ipm_config()).to_dict()
    data["schema"] = "geometry_ir/v999"
    with pytest.raises(ValueError, match="schema"):
        GeometryIR.from_dict(data)

def test_generic_builder_rejects_missing_coil_sides():
    with pytest.raises(ValueError, match="winding layer"):
        compose_radial_motor_ir(GenericStatorSpec(winding_table=()), SpmRotorSpec())


def test_custom_steel_records_curve_digest_separately_from_material_id():
    config = _inner_spm_config()
    steel = _custom_rotor_steel()
    assert config.materials.rotor_steel == steel.id
    rotor = next(r for r in build_geometry_ir(config).regions if r.kind == "RotorCore")
    assert rotor.steel_spec.material_id == steel.id
    assert rotor.steel_spec.bh_curve_sha256 == steel.curve_sha256

def test_builder_rejects_flat_pocket_crossing_pole_boundary():
    rotor = FlatIpmRotorSpec(
        pole_count=12, outer_radius_mm=51.0, shaft_radius_mm=18.0,
        magnet_center_radius_mm=40.0, magnet_width_mm=22.0, magnet_thickness_mm=4.0,
        pocket_extension_mm=1.5,
    )
    with pytest.raises(ValueError, match="pole boundary"):
        compose_radial_motor_ir(GenericStatorSpec(), rotor)


@pytest.mark.parametrize("case", ["hot", "room", "prius"])
def test_geometry_remanence_is_the_one_the_solver_is_given(case):
    from backend.magnet_temperature import magnet_temperature_record
    from backend.magneto2d_adapter import _magneto2d_env_overrides
    from backend.public_material_catalog import MAGNET_SOLVER_INPUTS

    if case == "prius":
        config = MotorConfig.model_validate(prius_ref.case_config("prius-2004-loaded-torque-v1"))
    else:
        config = _inner_spm_config()
        if case == "hot":
            config = config.model_copy(update={"solve_params": config.solve_params.model_copy(update={"magnet_temperature_C": 100.0})})
    scale = float(_magneto2d_env_overrides(config).get("COILEM_MAGNET_BR_SCALE", "1"))
    assert (scale == 1.0) == (case == "room")
    solver_br = MAGNET_SOLVER_INPUTS[config.materials.magnet_grade][1] * scale
    magnets = [r.magnet_spec for r in build_geometry_ir(config).regions if r.kind == "Magnet"]
    assert magnets and all(m.br_t == solver_br for m in magnets)
    record = magnet_temperature_record(config)
    if record is not None:
        assert record["magnet_remanence_T"] == solver_br


def test_rotation_keeps_boundary_tags_and_outer_rotor_field_boundaries():
    rotor = SpmRotorSpec(pole_count=14, rotor_layout="outer", inner_radius_mm=29.0, outer_radius_mm=36.0, magnet_thickness_mm=3.0)
    ir = compose_radial_motor_ir(_stator_outer(), rotor)

    def tagged(geometry):
        return sorted((loop.loop_id, seg.boundary_tag) for region in geometry.regions for loop in region.loops
                      for seg in loop.segments if seg.boundary_tag)

    tags = tagged(ir)
    assert {loop_id for loop_id, _ in tags} == {"rotor_core_outer", "stator_yoke_ext"}
    assert {tag for _, tag in tags} == {"dirichlet_az_zero"}
    assert tagged(rotate_geometry_ir(ir, 15.0)) == tags
    assert tagged(compose_radial_motor_ir(_stator_outer(), rotor, rotor_angle_deg=15.0)) == tags
    assert ir.metadata["slot_layer_split"] == "tangential"
    inner = compose_radial_motor_ir(_stator_inner(slot_count=24, r_in=52.0, r_out=82.0, slot_shape="parallel_tooth"), SpmRotorSpec(pole_count=8))
    assert not tagged(inner)
