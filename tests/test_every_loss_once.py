"""Every loss counts once when rotor iron, magnets and speed-dependent mechanical loss are all present."""
import math

import pytest

from backend.drive_performance import efficiency_map
from backend.loss_breakdown import operating_point_losses
from backend.models import LossTable
from tests.test_drive_performance import LIMITS
from tests.test_magnet_loss import PLAN, flat_motor, history
from tests.test_rotor_loss_accounting import config, rotor, stator
from tests.test_rotor_loss_integration import magnet_map

LAW = dict(mechanical_loss_W=8.0, mechanical_reference_speed_rpm=3000.0, mechanical_air_drag_share=0.25)


@pytest.mark.parametrize("speed", [1500.0, 3000.0, 6000.0])
def test_a_point_adds_every_loss_once(speed):
    magnets = history().record(flat_motor(), PLAN)
    record = rotor().model_copy(update={"magnets": magnets})
    plain, motor = config(), config()
    for design in (plain, motor):
        design.solve_params.rated_speed_rpm = speed
    for name, value in LAW.items():
        setattr(motor.solve_params, name, value)
    plain.solve_params.mechanical_loss_W = 0
    _, without = operating_point_losses(plain, 2.0, stator(), rotor_iron_loss=record)
    _, losses = operating_point_losses(motor, 2.0, stator(), rotor_iron_loss=record)
    expected = 6 * speed / 3000 + 2 * (speed / 3000) ** 3
    assert losses.mechanical_loss_W == pytest.approx(expected) and losses.magnet_loss_W == magnets.magnet_loss_W > 0
    assert losses.total_loss_W == pytest.approx(without.total_loss_W + expected, rel=1e-12)
    assert losses.shaft_power_W == pytest.approx(without.shaft_power_W - expected, rel=1e-12)
    assert losses.input_power_W == pytest.approx(without.input_power_W, rel=1e-12), "the mechanical loss is paid on the shaft side"
    table = LossTable.from_breakdown(losses, stator())
    assert table.total_loss_W == pytest.approx(sum(part.loss_W or 0 for part in table.parts))


def test_the_map_adds_every_loss_once():
    kwargs = dict(phase_resistance_ohm=0.05, winding_temperature_C=80, speed_points=9, torque_points=5, copper_active_fraction=0.6)
    result = efficiency_map(magnet_map(), LIMITS, **LAW, **kwargs)
    checked = 0
    for row, torque in enumerate(result.torque_Nm):
        for column, rpm in enumerate(result.speed_rpm):
            table = LossTable.from_map(result, row, column)
            if table is None:
                continue
            magnet, mechanical = 4 * (rpm / 3000) ** 2, 6 * rpm / 3000 + 2 * (rpm / 3000) ** 3
            assert table.part("magnets").loss_W == pytest.approx(magnet) and table.part("mechanical").loss_W == pytest.approx(mechanical)
            copper, iron = result.copper_loss_W[row][column], result.iron_loss_W[row][column]
            assert table.total_loss_W == pytest.approx(copper + iron + magnet + mechanical)
            power = torque * rpm * math.pi / 30
            assert result.efficiency_pct[row][column] == pytest.approx(max(0.0, 100 * (power - iron - magnet - mechanical) / (power + copper)))
            checked += result.efficiency_pct[row][column] > 0
    assert checked
