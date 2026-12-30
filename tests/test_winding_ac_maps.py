"""AC winding loss in the maps: from the slot field that each map point keeps."""

import math
from types import SimpleNamespace

import numpy as np
import pytest

from backend.drive_performance import NO_SLOT_FIELD_REASON, MapModel, _with_winding_ac, efficiency_map
from backend.flux_linkage_map import point_from_result
from backend.models import DqFluxLinkage, FluxLinkageMap, LossTable
from backend.models.slot_field import SlotFieldHarmonics, WindingStrands
from backend.models.winding_ac import WindingAcLoss
from backend.temperature_maps import interpolated_slot_field
from backend.winding_ac_loss import NO_FIELD_REASON, NO_WIRE_REASON, WindingAcGrid, strands_at, winding_ac_grid, winding_ac_loss
from tests.test_drive_performance import LIMITS, POLE_PAIRS, _map

ORDERS = [1, 3, 5, 7, 9, 11]
STRANDS = WindingStrands(wire_source="specified", strand_diameter_mm=0.5, count=2400, length_mm=60, sharing_current=4,
                         resistivity_20C_ohm_m=1.724e-8, temperature_coefficient_per_K=0.00393)
KWARGS = dict(phase_resistance_ohm=0.05, winding_temperature_C=80.0, speed_points=9, torque_points=7, copper_active_fraction=0.6)


def field(current: float, gamma: float, scale: float = 1.0) -> SlotFieldHarmonics:
    """A slot field that grows with the current and has a part from the magnets, which leaves with field weakening."""

    armature, magnets = 0.0008 * current, 0.02 * math.cos(math.radians(gamma) / 2)
    return SlotFieldHarmonics(orders=ORDERS, positions=24, mean_squared_peak_T2=[
        scale * (armature**2 + magnets**2) / order**3 for order in ORDERS])


def slot_map(strands: WindingStrands | None = STRANDS, scale: float = 1.0) -> FluxLinkageMap:
    flux_map = _map(0.0005, 0.0005)
    points = [point.model_copy(update={"slot_field": field(point.current_peak_A, point.gamma_deg, scale)}) for point in flux_map.points]
    return flux_map.model_copy(update={"points": points, "winding_strands": strands})


def test_a_map_point_keeps_the_slot_field_of_its_solve():
    slot = field(10, 0)
    summary = SimpleNamespace(
        dq_flux_linkage=DqFluxLinkage.model_construct(lambda_d_Wb=0.01, lambda_q_Wb=0.002), avg_torque_Nm=1.0, iron_loss=None,
        torque_ripple_pct=None, winding_ac_loss=WindingAcLoss(status="unavailable", status_reason=NO_WIRE_REASON, slot_field=slot))
    result = SimpleNamespace(summary=summary, solve_metadata=None)
    assert point_from_result(10, 0, result).slot_field == slot, "also without a wire: the field does not depend on it"
    summary.winding_ac_loss = None
    assert point_from_result(10, 0, result).slot_field is None


def test_many_points_at_once_give_the_single_point_result():
    points = [(0.0, 0.0), (12.5, 40.0), (60.0, 0.0), (60.0, 85.0)]
    squared = np.array([field(*point).mean_squared_peak_T2 for point in points])
    # One with a strong order high up, so that the highest order used differs between the points.
    squared[1, -1] = squared[1, 0]
    currents = np.array([current for current, _ in points])
    for hertz, celsius in ((0.0, 20.0), (300.0, 20.0), (2000.0, 120.0), (9000.0, 80.0)):
        grid = winding_ac_grid(STRANDS, np.asarray(ORDERS), squared, currents, electrical_frequency_hz=hertz, winding_temperature_C=celsius)
        for index, current in enumerate(currents):
            one = winding_ac_loss(strands_at(STRANDS, celsius, current), np.asarray(ORDERS), squared[index], hertz)
            assert grid.total_w[index] == pytest.approx(one.total_w, rel=1e-12, abs=1e-15)


@pytest.mark.parametrize("control", ["mtpa", "least_loss"])
def test_the_map_counts_the_ac_loss_once_and_on_the_supply_side(control):
    flux_map = slot_map()
    result, without = (efficiency_map(m, LIMITS, control=control, mechanical_loss_W=5, **KWARGS) for m in (flux_map, slot_map(strands=None)))
    assert result.winding_ac_loss_status == "experimental" and without.winding_ac_loss_status is None and without.winding_ac_loss_W is None
    checked = 0
    for row, torque in enumerate(result.torque_Nm):
        for column, rpm in enumerate(result.speed_rpm):
            table = LossTable.from_map(result, row, column)
            if table is None:
                assert result.winding_ac_loss_W[row][column] is None
                continue
            current = result.phase_current_rms_A[row][column] * math.sqrt(2)
            hertz = rpm * POLE_PAIRS / 60
            slot = field(current, result.current_angle_deg[row][column])
            expected = winding_ac_loss(strands_at(STRANDS, 80, current), np.asarray(ORDERS), np.asarray(slot.mean_squared_peak_T2), hertz).total_w
            loss = table.part("winding_ac")
            assert loss.loss_W == result.winding_ac_loss_W[row][column] == pytest.approx(expected, rel=1e-4)
            assert table.total_loss_W == pytest.approx(sum(part.loss_W or 0 for part in table.parts))
            power = torque * rpm * math.pi / 30
            shaft = power - result.iron_loss_W[row][column] - 5
            if shaft > 0:
                assert result.efficiency_pct[row][column] == pytest.approx(100 * shaft / (power + result.copper_loss_W[row][column] + loss.loss_W))
                checked += 1
                if control == "mtpa":
                    assert result.copper_loss_W[row][column] == without.copper_loss_W[row][column], "the copper loss stays the DC loss"
                    assert result.efficiency_pct[row][column] < without.efficiency_pct[row][column]
    assert checked
    assert "AC winding loss is included" in result.status_reason and NO_SLOT_FIELD_REASON in without.status_reason


def test_least_loss_compares_every_candidate_with_the_same_losses():
    # 2.2 mm strands: at the top speeds the method covers no candidate, and the choice is then the one without AC loss.
    thick = slot_map(STRANDS.model_copy(update={"strand_diameter_mm": 2.2}), scale=10)
    result, without = (efficiency_map(m, LIMITS, control="least_loss", **KWARGS) for m in (thick, slot_map(strands=None)))
    compared = 0
    for row, losses in enumerate(result.winding_ac_loss_W):
        for column, loss in enumerate(losses):
            if loss is None and result.efficiency_pct[row][column] is not None:
                compared += 1
                assert result.current_angle_deg[row][column] == without.current_angle_deg[row][column]
                assert result.efficiency_pct[row][column] == without.efficiency_pct[row][column]
    assert compared


@pytest.mark.parametrize("holds, chosen, why", [
    ([True, True, True], 1, "every candidate has its AC loss, so it counts"),
    ([False, False, False], 0, "none has one, so none counts it"),
    ([False, True, True], 0, "candidate 0 could still be the best, so it is not ruled out by the loss it lacks"),
    ([True, True, False], 1, "candidate 2 loses more than candidate 1 even without its AC loss"),
])
def test_a_candidate_gains_nothing_from_a_missing_ac_loss(holds, chosen, why):
    loss = np.array([[10.0, 11.0, 14.0, np.inf]])
    ac = WindingAcGrid(np.array([[5.0, 1.0, 0.0, 0.0]]), np.array([[*holds, True]]))
    assert int(np.argmin(_with_winding_ac(loss, ac))) == chosen, why
    assert np.isinf(_with_winding_ac(np.full((1, 4), np.inf), ac)).all(), "a torque no candidate reaches stays out"


def test_a_hotter_winding_has_less_proximity_loss():
    cold, hot = (efficiency_map(slot_map(), LIMITS, **{**KWARGS, "winding_temperature_C": celsius}) for celsius in (20.0, 150.0))
    pairs = [(a, b) for a, b in zip(cold.winding_ac_loss_W[0], hot.winding_ac_loss_W[0]) if a is not None and b is not None]
    assert pairs and all(a > b > 0 for a, b in pairs)


def test_a_strand_too_thick_at_high_speed_is_left_out_there_and_named():
    result = efficiency_map(slot_map(STRANDS.model_copy(update={"strand_diameter_mm": 2.2})), LIMITS, **KWARGS)
    columns = [index for index, value in enumerate(result.efficiency_pct[0]) if value is not None]
    known = [result.winding_ac_loss_W[0][index] is not None for index in columns]
    assert known[0] and not known[-1] and known == sorted(known, reverse=True), "included up to one speed"
    first = result.speed_rpm[known.index(False)]
    assert result.winding_ac_loss_status == "experimental" and f"from about {first:.0f} rpm up" in result.status_reason
    part = LossTable.from_map(result, 0, columns[-1]).part("winding_ac")
    assert part.status == "unavailable" and part.loss_W is None and "skin depths" in part.status_reason


@pytest.mark.parametrize("change, reason", [
    (dict(winding_strands=STRANDS.model_copy(update={"wire_source": "derived"})), NO_WIRE_REASON),
    (dict(drop=True), NO_FIELD_REASON),
])
def test_a_missing_input_is_never_zero_loss(change, reason):
    flux_map = slot_map()
    if change.pop("drop", False):
        change["points"] = [flux_map.points[0].model_copy(update={"slot_field": None}), *flux_map.points[1:]]
    result = efficiency_map(flux_map.model_copy(update=change), LIMITS, **KWARGS)
    assert result.winding_ac_loss_status == "unavailable" and result.winding_ac_loss_status_reason == reason
    assert all(value is None for row in result.winding_ac_loss_W for value in row) and reason in result.status_reason
    part = LossTable.from_map(result, 0, 0).part("winding_ac")
    assert part.status == "unavailable" and part.loss_W is None and part.status_reason == reason


def test_the_slot_field_is_read_at_any_point_and_between_magnet_temperatures():
    model = MapModel.from_map(slot_map())
    # 2 A is far below the map's first current of 10 A, where the squared field is a parabola.
    for current, gamma in ((20.0, 45.0), (37.0, 22.0), (2.0, 45.0)):
        record = model.slot_field_record(current, gamma)
        assert record.orders == ORDERS and record.positions == 24
        assert record.mean_squared_peak_T2 == pytest.approx(field(current, gamma).mean_squared_peak_T2, rel=1e-4)
    assert MapModel.from_map(_map(0.0005, 0.0005)).slot_field_record(20, 45) is None
    cold, hot = field(20, 0), field(20, 0, scale=0.8)
    assert interpolated_slot_field(cold, hot, 0.0) == cold and interpolated_slot_field(cold, hot, 1.0) == hot
    assert interpolated_slot_field(cold, hot, 0.25).mean_squared_peak_T2 == pytest.approx(field(20, 0, scale=0.95).mean_squared_peak_T2)
    assert interpolated_slot_field(cold, None, 0.5) is None
    assert interpolated_slot_field(cold, hot.model_copy(update={"positions": 48}), 0.5) is None


def test_a_map_saved_before_the_slot_field_still_opens():
    old = _map(0.0005, 0.0005).model_dump(mode="json", exclude={"winding_strands": True, "points": {"__all__": {"slot_field"}}})
    flux_map = FluxLinkageMap.model_validate(old)
    result = efficiency_map(flux_map, LIMITS, **KWARGS)
    assert result.winding_ac_loss_W is None and NO_SLOT_FIELD_REASON in result.status_reason
    assert LossTable.from_map(result, 0, 0).part("winding_ac").status == "not_calculated"
