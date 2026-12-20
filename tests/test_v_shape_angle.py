"""Wide V-shape IPM included angles up to 175 degrees."""

from __future__ import annotations

import json
import math
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.geometry import validate_geometry
from backend.geometry_drawer import compute_v_shape_magnet_placements
from backend.geometry_ir import build_geometry_ir, validate_geometry_ir
from backend.gmsh_solver import run_gmsh_mesh_preview
from backend.models import MotorConfig
from backend.public_main import app


def _wide_v_ipm_config(
    *,
    v_angle_deg: float = 145.0,
    v_depth_mm: float = 14.0,
    magnet_width_mm: float = 18.0,
    magnet_thickness_mm: float = 6.0,
    inner_web_thickness_mm: float = 4.0,
    outer_bridge_thickness_mm: float = 1.5,
    pocket_clearance_mm: float = 0.2,
) -> dict:
    """8-pole / 48-slot traction-scale V-shape IPM fixture."""
    return {
        "schema_version": "1.0",
        "topology": "IPM",
        "stator": {
            "OD_mm": 269.0,
            "ID_mm": 162.0,
            "slot_count": 48,
            "stack_length_mm": 84.0,
            "slot_opening_mm": 2.5,
            "tooth_width_mm": 6.5,
            "yoke_thickness_mm": 20.0,
        },
        "rotor": {
            "OD_mm": 160.4,
            "ID_mm": 110.0,
            "pole_count": 8,
            "ipm_topology": "v_shape",
            "magnet_thickness_mm": magnet_thickness_mm,
            "magnet_width_mm": magnet_width_mm,
            "magnet_embrace": 0.7,
            "v_angle_deg": v_angle_deg,
            "v_depth_mm": v_depth_mm,
            "inner_web_thickness_mm": inner_web_thickness_mm,
            "outer_bridge_thickness_mm": outer_bridge_thickness_mm,
            "pocket_clearance_mm": pocket_clearance_mm,
        },
        "winding": {
            "type": "distributed",
            "turns_per_coil": 9,
            "layers": 1,
            "parallel_paths": 1,
        },
        "materials": {
            "stator_steel": "M350-50A",
            "rotor_steel": "M350-50A",
            "magnet_grade": "N42",
            "conductor": "copper",
        },
        "solve_params": {
            "solve_quality": "quick",
            "mesh_density": "coarse",
            "current_amplitude_A": 100.0,
            "current_angle_deg": 40.0,
            "rated_speed_rpm": 2000,
        },
    }


@pytest.mark.parametrize("angle_deg", [121.0, 136.7, 145.1, 175.0])
def test_v_angle_accepts_wide_angles_up_to_175(angle_deg: float) -> None:
    config = MotorConfig.model_validate(_wide_v_ipm_config(v_angle_deg=angle_deg))
    assert config.rotor.v_angle_deg == pytest.approx(angle_deg)


@pytest.mark.parametrize("angle_deg", [-0.1, 175.1, 180.0])
def test_v_angle_rejects_angles_outside_0_to_175(angle_deg: float) -> None:
    with pytest.raises(ValidationError, match="v_angle_deg"):
        MotorConfig.model_validate(_wide_v_ipm_config(v_angle_deg=angle_deg))


@pytest.mark.parametrize(
    ("angle_deg", "v_depth_mm", "magnet_width_mm", "inner_web_mm"),
    [
        (136.7, 15.0, 18.0, 4.0),
        (145.1, 14.0, 18.0, 4.0),
        (175.0, 10.0, 16.0, 4.0),
    ],
)
def test_wide_v_angle_geometry_ir_and_preview_succeed(
    angle_deg: float,
    v_depth_mm: float,
    magnet_width_mm: float,
    inner_web_mm: float,
) -> None:
    raw = _wide_v_ipm_config(
        v_angle_deg=angle_deg,
        v_depth_mm=v_depth_mm,
        magnet_width_mm=magnet_width_mm,
        inner_web_thickness_mm=inner_web_mm,
    )
    config = MotorConfig.model_validate(raw)
    assert validate_geometry(config) == []

    magnets = compute_v_shape_magnet_placements(config)
    assert len(magnets) == 16
    assert all(not mag.length_clamped_mm for mag in magnets)
    for mag in magnets:
        assert mag.corners_mm is not None
        assert all(math.isfinite(x) and math.isfinite(y) for x, y in mag.corners_mm)

    ir = build_geometry_ir(config)
    report = validate_geometry_ir(ir)
    assert report.issues == ()

    response = TestClient(app, base_url="http://127.0.0.1").post("/preview", json=raw)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["metadata"]["v_angle_deg"] == pytest.approx(angle_deg)


def test_wide_v_angle_still_enforces_pole_pitch_and_inner_web_validators() -> None:
    crossing = MotorConfig.model_validate(
        _wide_v_ipm_config(v_angle_deg=165.0, v_depth_mm=18.0, magnet_width_mm=28.0)
    )
    crossing_errors = validate_geometry(crossing)
    assert [(err.field, err.message) for err in crossing_errors] == [
        ("rotor.v_angle_deg", "V-shape IPM magnet pocket crosses into the adjacent pole pitch")
    ]

    bridge_violation = MotorConfig.model_validate(
        _wide_v_ipm_config(v_angle_deg=145.0, v_depth_mm=5.0, magnet_width_mm=22.0)
    )
    bridge_errors = validate_geometry(bridge_violation)
    assert any(err.field == "rotor.v_depth_mm" for err in bridge_errors)

    overlapping = MotorConfig.model_validate(
        _wide_v_ipm_config(v_angle_deg=145.0, v_depth_mm=14.0, inner_web_thickness_mm=0.5)
    )
    overlap_errors = validate_geometry(overlapping)
    assert any(err.field == "rotor.inner_web_thickness_mm" for err in overlap_errors)


def test_wide_v_angle_diagnostic_construction_preview_succeeds() -> None:
    raw = deepcopy(_wide_v_ipm_config(v_angle_deg=145.0, v_depth_mm=14.0))
    response = TestClient(app, base_url="http://127.0.0.1").post(
        "/preview?construction=true&diagnostic=true",
        json=raw,
    )
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["validation_errors"] == []
    magnets = [r for r in preview["regions"] if r["region_type"].startswith("magnet_")]
    assert len(magnets) == 16


def test_wide_v_angle_keeps_the_side_bridge_between_neighbouring_poles() -> None:
    # At 160 degrees these pockets stay inside their own pole pitch and below
    # the outer bridge, yet leave about 1.03 mm of steel between two poles.
    raw = _wide_v_ipm_config(v_angle_deg=160.0, v_depth_mm=19.5, magnet_width_mm=22.5)
    errors = validate_geometry(MotorConfig.model_validate(raw))
    assert [err.field for err in errors] == ["rotor.v_angle_deg"]
    assert "neighbouring poles are only 1.03mm apart" in errors[0].message
    assert "side bridge 1.20mm" in errors[0].message

    raw["rotor"]["side_bridge_thickness_mm"] = 1.0
    assert validate_geometry(MotorConfig.model_validate(raw)) == []


@pytest.mark.parametrize("magnet_width_mm", [24.0, 24.0103])
def test_wide_v_angle_rejects_a_sliver_between_neighbouring_poles(magnet_width_mm: float) -> None:
    """19 um and 0.3 um of steel between poles; the second cannot be meshed."""
    config = MotorConfig.model_validate(
        _wide_v_ipm_config(v_angle_deg=175.0, v_depth_mm=14.5, magnet_width_mm=magnet_width_mm)
    )
    errors = validate_geometry(config)
    assert [err.field for err in errors] == ["rotor.v_angle_deg"]
    assert "neighbouring poles" in errors[0].message


@pytest.mark.parametrize(
    ("v_depth_mm", "magnet_width_mm"),
    [
        (10.0, 16.0),
        # About 1.29 mm between poles, just above the default 1.2 mm side bridge.
        (14.5, 23.3),
    ],
)
def test_widest_v_angle_that_passes_validation_meshes(v_depth_mm: float, magnet_width_mm: float) -> None:
    config = MotorConfig.model_validate(
        _wide_v_ipm_config(v_angle_deg=175.0, v_depth_mm=v_depth_mm, magnet_width_mm=magnet_width_mm)
    )
    assert validate_geometry(config) == []
    assert run_gmsh_mesh_preview(config, rotor_angle_deg=0)["mesh_qa"]["status"] == "pass"


@pytest.mark.parametrize("v_angle_deg", [0.0, 5.0, 28.6, 30.0, 60.0, 120.0, 150.0, 174.0, 174.3, 175.0])
def test_the_shared_builders_draw_every_v_angle_the_product_accepts(v_angle_deg: float, monkeypatch) -> None:
    """The builders once refused a V under about 29 degrees or over about 174, which the product draws.

    Small magnets set deep, so the same rotor is valid from one end of the range to the other.
    """
    from backend.geometry_ir_from_config import draws_with_shared_builders
    from tools.compare_shared_geometry import compare, differences

    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "1")
    config = MotorConfig.model_validate(
        _wide_v_ipm_config(v_angle_deg=v_angle_deg, v_depth_mm=22.0, magnet_width_mm=4.0, magnet_thickness_mm=2.0)
    )
    assert validate_geometry(config) == []
    assert draws_with_shared_builders(config)
    difference = compare(config)
    assert differences(difference) == {}
    assert difference["outline_mm"] < 1e-9 and difference["shared_validation_issues"] == []


def _ten_pole_example(v_angle_deg: float) -> dict:
    """The shipped 10-pole V-shape example (65 degrees) at another V angle."""
    raw = json.loads(
        Path("frontend/src/public/examples/validation_ipm_10p_v_shape_medium.openem").read_text(encoding="utf-8")
    )
    raw["rotor"]["v_angle_deg"] = v_angle_deg
    return raw


def test_narrow_v_with_steel_between_poles_is_not_reported_as_crossing() -> None:
    # The pole-pitch check used to bound each pocket by a symmetric angular
    # half-width and report a crossing here, with 3.2 mm of steel between poles.
    config = MotorConfig.model_validate(_ten_pole_example(72.0))
    assert validate_geometry(config) == []
    assert run_gmsh_mesh_preview(config, rotor_angle_deg=0)["mesh_qa"]["status"] == "pass"

    # Same on the 8-pole fixture: 4.6 mm between poles.
    assert validate_geometry(
        MotorConfig.model_validate(_wide_v_ipm_config(v_angle_deg=120.0, v_depth_mm=21.0, magnet_width_mm=26.0))
    ) == []


@pytest.mark.parametrize(
    ("v_angle_deg", "message"),
    [
        (79.0, None),
        (80.0, "neighbouring poles are only 1.43mm apart, below the requested side bridge 1.50mm"),
        (90.0, "crosses into the adjacent pole pitch"),
    ],
)
def test_opening_a_narrow_v_meets_the_side_bridge_before_the_pockets_cross(
    v_angle_deg: float, message: str | None
) -> None:
    errors = validate_geometry(MotorConfig.model_validate(_ten_pole_example(v_angle_deg)))
    if message is None:
        assert errors == []
    else:
        assert [err.field for err in errors] == ["rotor.v_angle_deg"]
        assert message in errors[0].message


@pytest.mark.parametrize(
    ("inner_web_mm", "v_angle_deg", "v_depth_mm"),
    [
        # Pockets start beyond the pole boundary and overlap the pockets two
        # poles over, 1.5 mm clear of the neighbouring pole's own pockets.
        (16.0, 150.0, 26.0),
        # Pockets sit wholly inside the neighbouring pole pitch (16.8 to 22
        # degrees from the pole axis, half pitch 15) and overlap nothing.
        (20.0, 30.0, 22.0),
    ],
)
def test_wide_inner_web_cannot_carry_a_pocket_into_another_pole(
    inner_web_mm: float, v_angle_deg: float, v_depth_mm: float
) -> None:
    raw = _wide_v_ipm_config(
        v_angle_deg=v_angle_deg,
        v_depth_mm=v_depth_mm,
        magnet_width_mm=8.0,
        magnet_thickness_mm=2.0,
        inner_web_thickness_mm=inner_web_mm,
    )
    raw["stator"].update(
        OD_mm=170.0, ID_mm=102.0, slot_count=18, tooth_width_mm=9.0, yoke_thickness_mm=12.0, slot_opening_mm=3.0
    )
    raw["rotor"].update(OD_mm=100.0, ID_mm=30.0, pole_count=12)
    raw["winding"].update(type="concentrated", layers=2)
    errors = validate_geometry(MotorConfig.model_validate(raw))
    assert [(err.field, err.message) for err in errors] == [
        ("rotor.v_angle_deg", "V-shape IPM magnet pocket crosses into the adjacent pole pitch")
    ]
    assert "inner_web_thickness_mm" in errors[0].suggestion

    # The same rotor with a narrow inner web keeps each pocket in its own pole.
    raw["rotor"].update(inner_web_thickness_mm=4.0, v_angle_deg=60.0, v_depth_mm=20.0)
    assert validate_geometry(MotorConfig.model_validate(raw)) == []
