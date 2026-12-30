"""The reported torque must come from an evaluated operating point."""

import pytest

from backend.thermal_rating import coupled_point
from backend.thermal_targets import target_point
from tests.test_thermal_rating import bracket, cooling  # noqa: F401 - bracket is the imported fixture


def test_settled_torque_reproduces_a_fresh_operating_point(bracket):  # noqa: F811
    def evaluate(current, angle):
        return coupled_point(bracket, cooling(), speed_rpm=1000, current_peak_A=current, gamma_deg=angle)

    samples = [evaluate(i, 20) for i in [1, 3, 5]]
    target = evaluate(2.5, 20).torque_Nm
    found, held = target_point(samples, target, 1000., "mtpa", evaluate)
    assert held is None
    assert found.torque_Nm == pytest.approx(target, rel=1e-3)
    assert found == evaluate(found.current_peak_A, found.gamma_deg)
    assert found.winding_temperature_C > 20
    assert 20 <= found.magnet_temperature_C <= 80


@pytest.mark.parametrize("failure", ["gap", "voltage", "outside", "check"])
def test_no_interpolation_through_a_failed_or_out_of_domain_sample(bracket, failure):  # noqa: F811
    def evaluate(current, angle):
        return coupled_point(bracket, cooling(), speed_rpm=1000, current_peak_A=current, gamma_deg=angle)

    samples = [evaluate(i, 20) for i in [1, 2, 3]]
    target = samples[1].torque_Nm
    if failure == "gap":
        samples[1].status = "unavailable"
    if failure == "check":
        samples[1].verification_status = "FAIL"
    if failure == "outside":
        target = 10 * max(p.torque_Nm for p in samples)
    voltage = 0 if failure == "voltage" else 1000
    found, _ = target_point(samples, target, voltage, "mtpa", evaluate)
    assert found is None


def test_refine_must_check_the_actual_voltage_and_try_another_angle(bracket):  # noqa: F811
    def evaluate(current, angle):
        p = coupled_point(bracket, cooling(), speed_rpm=1000, current_peak_A=current, gamma_deg=angle)
        p.torque_Nm = current**2 / (1 + angle / 20)
        p.phase_voltage_peak_V = 100 if angle == 0 and 1 < current < 4 else 10
        return p

    samples = [evaluate(i, angle) for angle in [0, 20] for i in [1, 4]]
    found, _ = target_point(samples, 4., 50., "mtpa", evaluate)
    assert found.gamma_deg == 20
    assert found.torque_Nm == pytest.approx(4., rel=1e-3)
    assert found.current_peak_A == pytest.approx(8**0.5, rel=1e-3)


def test_running_columns_share_curve_and_settled_states(tmp_path):
    from backend.models import DriveLimits
    from backend.thermal_rating import thermal_rating
    from tests.test_settled_point import design, solved

    maps = solved(tmp_path, design())
    limits = DriveLimits(dc_bus_V=200, peak_current_A=20, continuous_current_A=6, max_speed_rpm=3000)
    options = dict(speed_samples=3, current_samples=4, angle_samples=4)
    plain = thermal_rating(maps, cooling(), limits, **options)
    rating = thermal_rating(maps, cooling(), limits, **options, running_torque_points=10)
    assert plain.points == rating.points
    running = rating.running_map
    assert [c.speed_rpm for c in running.columns] == [p.speed_rpm for p in rating.points[1:]]
    assert [c.continuous_torque_Nm for c in running.columns] == [p.point.torque_Nm for p in rating.points[1:]]
    states = set()
    for column in running.columns:
        for target, cell in zip(running.torque_Nm, column.cells, strict=True):
            states.add(cell.state)
            if cell.state != "settled":
                assert cell.efficiency_pct is None
                assert cell.loss_table is None or cell.loss_table.efficiency_pct is None
            if cell.torque_Nm is not None:
                assert cell.torque_Nm == pytest.approx(target, rel=1e-3)
                assert 20 <= cell.magnet_temperature_C <= 80
                point = coupled_point(maps, cooling(), speed_rpm=column.speed_rpm,
                                      current_peak_A=cell.current_peak_A, gamma_deg=cell.gamma_deg)
                assert cell.torque_Nm == point.torque_Nm
                if cell.state == "settled":
                    assert cell.efficiency_pct == point.efficiency_pct
                    assert cell.loss_table == point.loss_table
    assert {"settled", "above_continuous_current", "overheats"} <= states


@pytest.mark.parametrize("bus", [200, 5])
def test_heat_without_a_crossing_needs_a_cold_sample_inside_the_voltage_limit(tmp_path, bus):
    from backend.models import DriveLimits
    from backend.thermal_rating import thermal_rating
    from tests.test_settled_point import design, solved

    maps = solved(tmp_path, design())
    limits = DriveLimits(dc_bus_V=bus, peak_current_A=20, max_speed_rpm=3000)
    weak = cooling(housing_h_W_m2K=60, end_space_h_W_m2K=60, airgap_h_W_m2K=60)
    rating = thermal_rating(maps, weak, limits, speed_samples=3, current_samples=6, angle_samples=4, running_torque_points=13)
    column = rating.running_map.columns[0]
    assert column.direct_check == "NOT_COMPARED"
    if bus == 5:
        assert all(cell.state == "unavailable" for cell in column.cells)
        return
    assert column.continuous_torque_Nm > 0
    for target, cell in zip(rating.running_map.torque_Nm, column.cells, strict=True):
        if target <= column.continuous_torque_Nm:
            assert cell.state == "settled"
        else:
            assert cell.state == "overheats" and "cold map" in cell.reason
            assert all(value is None for value in cell.model_dump(exclude={"state", "reason"}).values())
    assert "No stable thermal equilibrium" in column.cells[-1].reason


def test_direct_miss_withholds_efficiency_at_only_that_speed(tmp_path):
    from backend.models import DriveLimits
    from backend.thermal_rating import thermal_rating
    from tests.test_settled_point import EveryLossSolver, design, solved

    def solve(config):
        result = EveryLossSolver()(config)
        if config.solve_params.rated_speed_rpm == 1500:
            result.summary.avg_torque_Nm += 0.5
        return result

    maps = solved(tmp_path, design())
    limits = DriveLimits(dc_bus_V=200, peak_current_A=20, continuous_current_A=6, max_speed_rpm=3000)
    rating = thermal_rating(maps, cooling(), limits, speed_samples=3, current_samples=6, angle_samples=4,
                            running_torque_points=13, direct_solve=solve)
    failed, passed = rating.running_map.columns
    assert (failed.direct_check, passed.direct_check) == ("FAIL", "PASS")
    assert failed.continuous_torque_Nm == rating.points[1].point.torque_Nm
    assert any(c.state == "settled" and c.loss_table is not None for c in failed.cells)
    assert any(c.efficiency_pct is not None for c in passed.cells)
    for cell in failed.cells:
        assert cell.efficiency_pct is None and "direct check failed" in cell.reason
        assert rating.points[1].point.verification_reason in cell.reason
        if cell.loss_table is not None:
            assert cell.loss_table.efficiency_pct is None
            assert cell.loss_table.efficiency_status == "unavailable"
            assert "direct check failed" in cell.loss_table.efficiency_status_reason


@pytest.mark.parametrize("bus", [600, 5])
def test_missing_ac_loss_explains_only_targets_within_voltage_and_torque_limits(tmp_path, bus):
    from backend.models import DriveLimits
    from backend.thermal_rating import thermal_rating
    from tests.test_settled_point import design, solved

    maps = solved(tmp_path, design(strand_mm=2, turns=4, rotor_loss=False))
    inputs = cooling(housing_h_W_m2K=5000, end_space_h_W_m2K=5000, airgap_h_W_m2K=5000)
    limits = DriveLimits(dc_bus_V=bus, peak_current_A=8, max_speed_rpm=24000)
    rating = thermal_rating(maps, inputs, limits, speed_samples=2, running_torque_points=13)
    column = rating.running_map.columns[-1]
    # The maps reach this torque within the voltage limit of 600 V, but not with every heat known.
    reached_Nm = 0.267
    assert column.continuous_torque_Nm is None and rating.points[-1].point is None
    assert ("AC loss of the winding is unknown" in rating.points[-1].status_reason) == (bus == 600)
    for target, cell in zip(rating.running_map.torque_Nm, column.cells, strict=True):
        assert cell.state == "unavailable"
        assert all(value is None for value in cell.model_dump(exclude={"state", "reason"}).values())
        if bus == 600 and target <= reached_Nm:
            assert "AC loss of the winding is unknown" in cell.reason
        else:
            assert "no operating point" in cell.reason


def test_settled_cell_explains_why_it_has_no_efficiency(tmp_path):
    from backend.models import DriveLimits
    from backend.thermal_rating import thermal_rating
    from tests.test_settled_point import design, solved

    maps = solved(tmp_path, design())
    limits = DriveLimits(dc_bus_V=200, peak_current_A=12, max_speed_rpm=6000)
    rating = thermal_rating(maps, cooling(), limits, speed_samples=2, running_torque_points=13)
    cell = rating.running_map.columns[-1].cells[0]
    assert cell.state == "settled" and cell.efficiency_pct is None
    assert "losses exceed the electromagnetic power" in cell.loss_table.efficiency_status_reason
    assert cell.loss_table.efficiency_status_reason in cell.reason
