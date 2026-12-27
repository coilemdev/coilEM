"""Air-gap shear stress, active mass and torque per mass (backend/motor_sizing.py)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.models import MotorConfig
from backend.motor_sizing import motor_sizing

JOINT = Path("frontend/src/public/examples/joint_outrunner_36s40p.coilem")
SPAN_NODES = 721


def _config() -> MotorConfig:
    design = json.loads(JOINT.read_text(encoding="utf-8"))
    return MotorConfig.model_validate({key: design[key] for key in MotorConfig.model_fields if key in design})


def _ring_mesh(rings, span_deg: float):
    """A mesh of plain rings: ``rings`` is (region, inner radius, outer radius)."""

    nodes, triangles, regions = [], [], []
    for region, inner, outer in rings:
        start = len(nodes)
        for index in range(SPAN_NODES):
            angle = math.radians(span_deg * index / (SPAN_NODES - 1))
            nodes += [[inner * math.cos(angle), inner * math.sin(angle)], [outer * math.cos(angle), outer * math.sin(angle)]]
        for index in range(0, 2 * (SPAN_NODES - 1), 2):
            a = start + index
            triangles += [[a, a + 1, a + 2], [a + 1, a + 3, a + 2]]
            regions += [region, region]
    return SimpleNamespace(nodes_mm=nodes, triangles=triangles, regions=regions, mesh_info=SimpleNamespace(total_span_deg=span_deg))


def _result(plot, torque=0.2, current=1.8, winding=True, swept=True):
    record = SimpleNamespace(conductors_per_slot=26, mean_turn_length_mm=40.0, turn_copper_area_mm2=0.5, conductor="copper")
    return SimpleNamespace(
        field_line_plot=plot,
        summary=SimpleNamespace(avg_torque_Nm=torque, winding_resistance=record if winding else None),
        solve_metadata=SimpleNamespace(torque_sweep_computed=swept, current_amplitude_A=current),
    )


OUTER_RINGS = [
    ("stator_yoke", 30.0, 32.0), ("stator_tooth", 32.0, 38.0), ("airgap", 38.0, 39.0),
    ("magnet", 39.0, 41.0), ("rotor_core", 41.0, 42.0), ("magnet_pocket_air", 42.0, 43.0),
]


def _ring_kg(inner: float, outer: float, density: float, stack: float = 7.0) -> float:
    return math.pi * (outer**2 - inner**2) * stack * density * 1e-9


@pytest.mark.parametrize("span_deg", [360.0, 90.0])
def test_masses_and_shear_stress_match_hand_arithmetic_for_a_full_motor_and_a_sector(span_deg):
    sizing = motor_sizing(_config(), _result(_ring_mesh(OUTER_RINGS, span_deg)))
    assert sizing.stator_steel_mass_kg == pytest.approx(_ring_kg(30, 38, 7650), rel=1e-4)
    assert sizing.rotor_steel_mass_kg == pytest.approx(_ring_kg(41, 42, 7650), rel=1e-4)
    assert sizing.magnet_mass_kg == pytest.approx(_ring_kg(39, 41, 7450), rel=1e-4)
    # 36 slots of 26 conductors are 468 turns.
    assert sizing.winding_mass_kg == pytest.approx(468 * 40.0 * 0.5 * 8960e-9)
    total = sizing.stator_steel_mass_kg + sizing.rotor_steel_mass_kg + sizing.magnet_mass_kg + sizing.winding_mass_kg
    assert sizing.active_mass_kg == pytest.approx(total)
    assert sizing.torque_per_active_mass_Nm_per_kg == pytest.approx(0.2 / total)
    # Middle of the gap between the stator's 38 mm face and the magnets' 39 mm face.
    assert sizing.airgap_radius_mm == pytest.approx(38.5, rel=1e-5)
    assert sizing.airgap_shear_stress_kPa == pytest.approx(0.2 / (2 * math.pi * 0.0385**2 * 0.007) / 1000, rel=1e-4)
    assert sizing.steel_density_assumed is False


@pytest.mark.parametrize("changes", [{"current": 0.0}, {"swept": False}, {"torque": None}])
def test_a_run_without_working_torque_keeps_its_mass_and_reports_no_torque_numbers(changes):
    sizing = motor_sizing(_config(), _result(_ring_mesh(OUTER_RINGS, 360.0), **changes))
    assert sizing.active_mass_kg > 0
    assert sizing.airgap_shear_stress_kPa is None and sizing.torque_per_active_mass_Nm_per_kg is None


def test_a_part_that_cannot_be_weighed_leaves_the_total_out():
    sizing = motor_sizing(_config(), _result(_ring_mesh(OUTER_RINGS, 360.0), winding=False))
    assert sizing.winding_mass_kg is None and sizing.active_mass_kg is None
    assert sizing.airgap_shear_stress_kPa > 0
    assert motor_sizing(_config(), _result(None)) is None
    assert motor_sizing(_config(), _result(_ring_mesh(OUTER_RINGS[:3], 360.0))) is None


def test_a_braking_motor_reports_the_size_of_its_shear_stress():
    sizing = motor_sizing(_config(), _result(_ring_mesh(OUTER_RINGS, 360.0), torque=-0.2))
    assert sizing.airgap_shear_stress_kPa > 0 and sizing.torque_per_active_mass_Nm_per_kg > 0
