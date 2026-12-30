"""Mechanical loss follows speed in the same way at a point and across the map."""
import math

import pytest

from backend.drive_performance import efficiency_map
from backend.flux_linkage_map import map_scope_key
from backend.loss_breakdown import operating_point_losses
from backend.mechanical_loss import mechanical_loss_at_speed
from backend.models import LossTable
from tests.test_drive_performance import LIMITS, _map
from tests.test_loss_breakdown import _config, _iron


@pytest.mark.parametrize("share,half,twice", [(0, 4, 16), (1, 1, 64), (0.25, 3.25, 28)])
def test_bearing_and_air_drag_at_speed(share, half, twice):
    assert mechanical_loss_at_speed(8, 0, 3000, share) == 0
    assert mechanical_loss_at_speed(8, 1500, 3000, share) == half
    assert mechanical_loss_at_speed(8, 6000, 3000, share) == twice
    assert mechanical_loss_at_speed(8, -6000, 3000, share) == twice
    assert mechanical_loss_at_speed(7.123456789, 3000, 3000, share) == 7.123456789


@pytest.mark.parametrize("speed,share", [(None, .3), (2000, None), (0, 0), (3000, 1.1), (3000, -1), (math.inf, 1)])
def test_invalid_law_is_never_treated_as_constant(speed, share):
    with pytest.raises(ValueError):
        mechanical_loss_at_speed(8, 3000, speed, share)


def test_reference_speed_and_legacy_point_are_identical_and_share_a_map():
    legacy = _config(mechanical_loss_W=8, rated_speed_rpm=3000)
    design = _config(mechanical_loss_W=8, rated_speed_rpm=3000, mechanical_reference_speed_rpm=3000, mechanical_air_drag_share=.25)
    assert map_scope_key(design) == map_scope_key(legacy)
    _, a = operating_point_losses(legacy, 2., _iron())
    _, b = operating_point_losses(design, 2., _iron())
    assert a.model_dump(exclude={"mechanical_loss_status_reason"}) == b.model_dump(exclude={"mechanical_loss_status_reason"})
    assert "constant" in LossTable.from_breakdown(a).part("mechanical").status_reason
    assert "25%" in LossTable.from_breakdown(b).part("mechanical").status_reason
    for speed, expected in ((0, 0), (1500, 3.25), (6000, 28)):
        design.solve_params.rated_speed_rpm = speed
        _, loss = operating_point_losses(design, 2., _iron())
        assert loss.mechanical_loss_W == expected
        assert LossTable.from_breakdown(loss).part("mechanical").loss_W == expected
        assert loss.shaft_power_W == pytest.approx(loss.electromagnetic_power_W - 40 - expected)
        assert loss.total_loss_W == pytest.approx(loss.copper_loss_W + 40 + expected)


def test_efficiency_at_every_map_speed_uses_the_same_law():
    settings = dict(phase_resistance_ohm=.05, winding_temperature_C=80, mechanical_loss_W=8, speed_points=9,
                    torque_points=6, copper_active_fraction=.6)
    flux = _map(.0005, .0005)
    fixed = efficiency_map(flux, LIMITS, **settings)
    scaled = efficiency_map(flux, LIMITS, mechanical_reference_speed_rpm=3000, mechanical_air_drag_share=.25, **settings)
    assert fixed.mechanical_loss_by_speed_W == [8.] * 9 and "constant" in fixed.status_reason
    checked = 0
    for column, rpm in enumerate(scaled.speed_rpm):
        ratio = rpm / 3000.
        mechanical = 6 * ratio + 2 * ratio**3
        assert scaled.mechanical_loss_at(column) == pytest.approx(mechanical)
        for row, torque in enumerate(scaled.torque_Nm):
            cell = LossTable.from_map(scaled, row, column)
            if cell is None:
                continue
            checked += 1
            copper, iron = scaled.copper_loss_W[row][column], scaled.iron_loss_W[row][column]
            power = torque * rpm * math.pi / 30
            assert cell.total_loss_W == pytest.approx(copper + iron + mechanical)
            assert cell.part("mechanical").loss_W == pytest.approx(mechanical)
            assert scaled.efficiency_pct[row][column] == pytest.approx(max(0, 100 * (power - iron - mechanical) / (power + copper)))
    assert checked > 0
