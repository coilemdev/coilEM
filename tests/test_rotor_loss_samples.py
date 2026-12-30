"""Rotor iron and magnet loss over a map from a few solved points."""

import math

import pytest

from backend.drive_performance import MapModel, efficiency_map
from backend.flux_linkage_map import MapStore, map_grid, map_scope_key, run_flux_linkage_map
from backend.models import SolveOptionsConfig
from backend.models.performance import DriveLimits, InterpolatedRotorLoss, MagnetEddyLoss, RotorIronLoss
from backend.performance_report import _rotor_sampling_description
from backend.rotor_loss_samples import sample_keys
from backend.solve_estimate import stored_map_points
from backend.solver_contract import SolveCancelledError
from tests.test_flux_linkage_map import FakeSolver, _config
from tests.test_rotor_loss_accounting import rotor

SAMPLES = {(0, 0), (10, 0), (10, 45), (10, 90), (20, 0), (20, 45), (20, 90), (15, 30), (15, 75)}


def smooth(i_d, i_q):
    """A loss that saturates a little: what the estimate is made for."""

    d, q = i_d / 20, i_q / 20
    return 2 + 0.5 * d + 0.3 * d * d + 0.8 * q * q + 0.05 * d**3 - 0.1 * d * q * q


def kinked(i_d, i_q):
    """A loss with a corner at half the current, which no smooth estimate follows."""

    return 2 + 4 * max(0.0, math.hypot(i_d, i_q) / 20 - 0.5)


class LossSolver(FakeSolver):
    def __init__(self, loss=smooth, *, broken=(), without_magnets=(), cancel_after=None):
        super().__init__(cancel_after=cancel_after)
        self.loss, self.broken, self.without_magnets, self.rotor_calls = loss, broken, without_magnets, []

    def __call__(self, config):
        result = super().__call__(config)
        result.summary.rotor_iron_loss = None
        if config.solve_options.rotor_iron_loss:
            at = self.calls[-1]
            self.rotor_calls.append(at)
            dq, speed = result.summary.dq_flux_linkage, config.solve_params.rated_speed_rpm
            watts = self.loss(dq.i_d_A, dq.i_q_A)
            magnets = MagnetEddyLoss(status="unavailable", status_reason="No field") if at in self.without_magnets else MagnetEddyLoss(
                status="experimental", status_reason="Test", magnet_loss_W=3 * watts, magnet_loss_2d_W=3 * watts, length_factor=1)
            result.summary.rotor_iron_loss = (
                RotorIronLoss(status="unavailable", status_reason="No field", steel="M350-50A") if at in self.broken else
                rotor(0.4 * watts, 0.6 * watts, speed_rpm=speed, mechanical_frequency_Hz=speed / 60, magnets=magnets))
        return result


def design():
    return _config().model_copy(update={"solve_options": SolveOptionsConfig(rotor_iron_loss=True)})


def solve(solver, store=None):
    return run_flux_linkage_map(design(), solve=solver, peak_current_A=20, store=store)


@pytest.mark.parametrize("preset, count", [("preview", 9), ("standard", 9)])
def test_both_presets_have_nine_separate_sample_points_on_their_grid(preset, count):
    currents, gammas = map_grid(20, preset)
    fit, check = sample_keys(currents, gammas)
    assert len({*fit, *check}) == len(fit) + len(check) == count and len(check) == 2
    assert all(current in currents and gamma in gammas for current, gamma in [*fit, *check])
    if preset == "preview":
        assert {*fit, *check} == SAMPLES


def test_nine_points_are_solved_and_the_others_are_estimated_and_say_so():
    solver = LossSolver()
    found = solve(solver)
    assert len(solver.calls) == 29 and set(solver.rotor_calls) == SAMPLES and solver.calls[:9] == solver.rotor_calls
    for point in found.points:
        solved = point.current_peak_A == 0 or (point.current_peak_A, point.gamma_deg) in SAMPLES
        assert (point.rotor_iron_loss is not None, point.rotor_loss_interpolated is not None) == (solved, not solved)
        if not solved:
            between, watts = point.rotor_loss_interpolated, smooth(point.i_d_A, point.i_q_A)
            assert between.method == "between_currents/v1" and between.low_C is None
            assert between.rotor_hysteresis_loss_W == pytest.approx(0.4 * watts)
            assert between.rotor_lamination_eddy_loss_W == pytest.approx(0.6 * watts)
            assert between.magnet_loss_W == pytest.approx(3 * watts) and between.magnet_loss_status == "experimental"
    how = found.rotor_loss_sampling
    assert how.accepted and how.estimated_points == 20 and len(how.solved_points) == 9 and how.rotor_iron_difference_pct < 1e-6
    assert "An estimate from 7 points" in _rotor_sampling_description(found) and "20 grid rows are estimated" in _rotor_sampling_description(found)
    model = MapModel.from_map(found)
    assert model.rotor_loss_available and model.magnet_loss_available and (model.magnet_W > 0).all()
    limits = DriveLimits(dc_bus_V=48, peak_current_A=20, max_speed_rpm=4000)
    efficiency = efficiency_map(found, limits, phase_resistance_ohm=0.1, winding_temperature_C=20)
    assert "solved at 9 map points and estimated at the others" in efficiency.status_reason


def test_a_missed_check_solves_every_point():
    solver = LossSolver(kinked)
    found = solve(solver)
    assert len(solver.calls) == len(solver.rotor_calls) == 29
    assert all(point.rotor_loss_interpolated is None and point.rotor_iron_loss is not None for point in found.points)
    how = found.rotor_loss_sampling
    assert not how.accepted and how.estimated_points == 0 and how.rotor_iron_difference_pct > how.check_limit_pct
    assert "every point was solved" in _rotor_sampling_description(found)


def test_a_point_without_a_result_leaves_the_loss_unavailable_and_never_zero():
    solver = LossSolver(broken=[(20, 45)])
    found = solve(solver)
    # Nothing can be estimated, so the other points are not made to solve it either.
    assert set(solver.rotor_calls) == SAMPLES and found.rotor_loss_sampling is None
    assert all(point.rotor_loss_interpolated is None for point in found.points)
    model = MapModel.from_map(found)
    assert model.rotor_loss_requested and not model.rotor_loss_available and not model.magnet_loss_available
    found = solve(LossSolver(without_magnets=[(20, 45)]))
    assert {point.rotor_loss_interpolated.magnet_loss_status for point in found.points if point.rotor_loss_interpolated} == {"unavailable"}
    model = MapModel.from_map(found)
    assert model.rotor_loss_available and model.magnet_loss_recorded and not model.magnet_loss_available


def test_a_cancelled_map_goes_on_without_solving_a_rotor_twice(tmp_path):
    store = MapStore(tmp_path, map_scope_key(design()))
    first = LossSolver(cancel_after=12)
    with pytest.raises(SolveCancelledError):
        solve(first, store)
    grid = map_grid(20)
    assert stored_map_points(store, *grid, require_rotor_loss=True) == (12, 9)
    second = LossSolver()
    found = solve(second, store)
    assert len(second.calls) == 17 and second.rotor_calls == [] and found.rotor_loss_sampling.estimated_points == 20
    # A lower peak takes the stored map, estimates and all.
    assert store.covering_map(15).rotor_loss_sampling == found.rotor_loss_sampling
    # A plain point is not enough where the map solves the rotor.
    store.save(next(p for p in found.points if (p.current_peak_A, p.gamma_deg) == (20, 45)).model_copy(update={"rotor_iron_loss": None}))
    assert stored_map_points(store, *grid, require_rotor_loss=True) == (28, 8)
    assert stored_map_points(store, *grid) == (29, 0)


def test_an_estimate_says_which_kind_it_is():
    losses = dict(speed_rpm=3000, rotor_hysteresis_loss_W=1, rotor_lamination_eddy_loss_W=1)
    with pytest.raises(ValueError, match="magnet temperatures"):
        InterpolatedRotorLoss(method="between_magnet_temperatures/v1", **losses)
    with pytest.raises(ValueError, match="magnet temperatures"):
        InterpolatedRotorLoss(method="between_currents/v1", low_C=20, high_C=80, br_weight=0.5, **losses)
