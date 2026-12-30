"""Temperature interpolation, native-reference acceptance and cache integration."""

from __future__ import annotations

import math

import pytest

from backend.benchmark_suite.temperature_metrics import BANDS, TemperatureReference, _metric, check_temperature_interpolation
from backend.drive_performance import MapModel
from backend.flux_linkage_map import map_scope_key, point_config, point_from_result, run_flux_linkage_map
from backend.magnet_temperature import br_scale
from backend.models import DriveLimits, RotorIronLoss
from backend.models.config import SolveOptionsConfig
from backend.models.magnet_eddy import MagnetEddyLoss
from backend.temperature_maps import (
    TemperatureMapBracket,
    at_temperature,
    interpolate_temperature_map,
    solve_temperature_bracket,
)
from tests.test_flux_linkage_map import FakeSolver, _config
from tests.test_rotor_loss_accounting import rotor
from tests.test_thermal_network import inputs


class TemperatureSolver(FakeSolver):
    def __call__(self, config):
        result = super().__call__(config)
        scale = br_scale(config.materials.magnet_grade, config.solve_params.magnet_temperature_C)
        dq = result.summary.dq_flux_linkage
        dq.lambda_d_Wb *= scale
        dq.lambda_q_Wb *= scale
        dq.torque_dq_Nm *= scale
        result.summary.avg_torque_Nm *= scale
        result.summary.iron_loss = result.summary.iron_loss.model_copy(update={
            "iron_loss_W": 3 * scale, "iron_hysteresis_loss_W": 2 * scale, "iron_eddy_loss_W": scale,
        })
        return result


@pytest.fixture
def bracket(tmp_path):
    return solve_temperature_bracket(_config(), 20, 80, peak_current_A=20, solve=TemperatureSolver(), store_root=tmp_path)


def test_two_resumable_maps_and_no_solver_inside_interpolation(tmp_path):
    solver = TemperatureSolver()
    bracket = solve_temperature_bracket(_config(), 20, 80, peak_current_A=20, solve=solver, store_root=tmp_path)
    assert len(solver.calls) == 58
    resumed = solve_temperature_bracket(_config(), 20, 80, peak_current_A=20, solve=solver, store_root=tmp_path)
    assert len(solver.calls) == 58
    assert resumed.low.rotor_positions == bracket.low.rotor_positions == 12
    result = interpolate_temperature_map(resumed, 35)
    assert len(solver.calls) == 58
    assert result.br_weight == pytest.approx(0.25)
    a, b, c = bracket.low.points[10], bracket.high.points[10], result.map.points[10]
    for field in ("lambda_d_Wb", "lambda_q_Wb", "avg_torque_Nm", "iron_loss_W", "iron_hysteresis_loss_W", "iron_eddy_loss_W"):
        assert getattr(c, field) == pytest.approx(0.75 * getattr(a, field) + 0.25 * getattr(b, field))
    assert c.nonlinear_iterations_max is None and c.torque_ripple_pct is None
    assert result.map.scope_key not in {bracket.low.scope_key, bracket.high.scope_key, map_scope_key(at_temperature(_config(), 35))}
    assert type(result).model_validate_json(result.model_dump_json()) == result
    assert result.status == "experimental"


@pytest.mark.parametrize("temperature", [19, 81, float("nan"), float("inf")])
def test_no_extrapolation(bracket, temperature):
    with pytest.raises(ValueError, match="never extrapolate") as refused:
        interpolate_temperature_map(bracket, temperature)
    if temperature in (19, 81):
        assert ("below the cold map" if temperature == 19 else "above the hot map") in str(refused.value)


def test_every_point_field_has_an_explicit_temperature_interpolation_policy(bracket):
    from backend.models import FluxLinkageMapPoint

    interpolated = {"avg_torque_Nm", "lambda_d_Wb", "lambda_q_Wb", "iron_loss_W",
                    "iron_hysteresis_loss_W", "iron_eddy_loss_W"}
    nulled = {"torque_ripple_pct", "nonlinear_iterations_max", "nonlinear_residual_max", "rotor_iron_loss"}
    # Made from the rotor iron loss and the slot field of both maps; none here, because these maps have neither.
    derived_record = {"rotor_loss_interpolated", "slot_field"}
    inherited = {"current_peak_A", "gamma_deg", "i_d_A", "i_q_A", "status", "error"}
    known = interpolated | nulled | derived_record | inherited
    assert set(FluxLinkageMapPoint.model_fields) == known, "Classify new map-point fields before interpolation"
    derived = interpolate_temperature_map(bracket, 35).map
    for low, high, result in zip(bracket.low.points, bracket.high.points, derived.points, strict=True):
        for name in interpolated:
            assert getattr(result, name) == pytest.approx(0.75 * getattr(low, name) + 0.25 * getattr(high, name))
        for name in nulled | derived_record:
            assert getattr(result, name) is None
        for name in inherited:
            assert getattr(result, name) == getattr(low, name) == getattr(high, name)


def test_endpoint_values_and_temperature_changes_preserve_separate_constraints(bracket):
    for temperature, original in ((20, bracket.low), (80, bracket.high)):
        derived = interpolate_temperature_map(bracket, temperature).map
        assert derived.points[10].avg_torque_Nm == pytest.approx(original.points[10].avg_torque_Nm)
    cold, hot = bracket.low.points[10], bracket.high.points[10]
    assert cold.avg_torque_Nm > hot.avg_torque_Nm
    # Hotter magnets reduce the inductive/no-load voltage here, so colder is
    # the stricter voltage condition while hotter delivers less torque.
    assert math.hypot(cold.lambda_d_Wb, cold.lambda_q_Wb) > math.hypot(hot.lambda_d_Wb, hot.lambda_q_Wb)


def test_brackets_reject_other_design_missing_points_and_unknown_temperature_grade(bracket, tmp_path):
    changed = bracket.design.model_copy(update={"name": "Same physics"})
    assert TemperatureMapBracket(design=changed, preset="preview", low=bracket.low, high=bracket.high)
    changed = bracket.design.model_copy(update={"stator": bracket.design.stator.model_copy(update={"stack_length_mm": 45})})
    with pytest.raises(ValueError, match="identity"):
        TemperatureMapBracket(design=changed, preset="preview", low=bracket.low, high=bracket.high)
    with pytest.raises(ValueError, match="every grid point"):
        TemperatureMapBracket(design=bracket.design, preset="preview",
                              low=bracket.low.model_copy(update={"points": bracket.low.points[:-1]}), high=bracket.high)
    changed = bracket.design.model_copy(update={"materials": bracket.design.materials.model_copy(update={"magnet_grade": "Ferrite_Y30"})})
    solver = TemperatureSolver()
    with pytest.raises(ValueError, match="No cited"):
        solve_temperature_bracket(changed, 20, 80, peak_current_A=20, solve=solver, store_root=tmp_path)
    assert not solver.calls


class RotorLossSolver(TemperatureSolver):
    """Also gives rotor iron and magnet loss, when the point asks for them. ``broken`` points give none."""

    def __init__(self, broken=(), without_magnets=()):
        super().__init__()
        self.broken, self.without_magnets, self.requested = broken, without_magnets, []

    def __call__(self, config):
        result = super().__call__(config)
        params = config.solve_params
        self.requested.append(bool(config.solve_options and config.solve_options.rotor_iron_loss))
        if self.requested[-1]:
            at = (params.magnet_temperature_C, params.current_amplitude_A, params.current_angle_deg)
            scale = br_scale(config.materials.magnet_grade, params.magnet_temperature_C)
            speed = params.rated_speed_rpm
            magnets = MagnetEddyLoss(status="unavailable", status_reason="No field") if at in self.without_magnets else MagnetEddyLoss(
                status="experimental", status_reason="Test", magnet_loss_W=4 * scale, magnet_loss_2d_W=4 * scale, length_factor=1)
            result.summary.rotor_iron_loss = (
                RotorIronLoss(status="unavailable", status_reason="No field", steel="M350-50A") if at in self.broken else
                rotor(2 * scale, 3 * scale, speed_rpm=speed, mechanical_frequency_Hz=speed / 60, magnets=magnets))
        return result


def with_rotor_loss():
    plain = _config()
    return plain.model_copy(update={"solve_options": SolveOptionsConfig(rotor_iron_loss=True)})


def test_a_design_with_rotor_loss_gets_it_and_the_magnet_loss_at_both_temperatures(tmp_path):
    solver = RotorLossSolver()
    bracket = solve_temperature_bracket(with_rotor_loss(), 20, 80, peak_current_A=20, solve=solver, store_root=tmp_path)
    assert len(solver.requested) == 58 and sum(solver.requested) == 18  # nine points of each map
    derived = interpolate_temperature_map(bracket, 35).map
    assert bracket.low.rotor_loss_sampling.accepted and derived.rotor_loss_sampling is None
    for low, high, point in zip(bracket.low.points, bracket.high.points, derived.points, strict=True):
        found = point.rotor_loss_interpolated
        assert point.rotor_iron_loss is None and found.br_weight == pytest.approx(0.25) and (found.low_C, found.high_C) == (20, 80)
        # The same whether each map solved this point's rotor or estimated it from others.
        assert (low.rotor_iron_loss is None) == (high.rotor_iron_loss is None) == (low.rotor_loss_interpolated is not None)
        weight = 0.75 + 0.25 * br_scale(bracket.design.materials.magnet_grade, 80)
        assert found.rotor_hysteresis_loss_W == pytest.approx(2 * weight) and found.rotor_lamination_eddy_loss_W == pytest.approx(3 * weight)
        assert found.magnet_loss_W == pytest.approx(4 * weight)
    model = MapModel.from_map(derived)
    assert model.rotor_loss_available and model.magnet_loss_available and (model.magnet_W > 0).all()
    # The cold end is the cold map.
    cold = interpolate_temperature_map(bracket, 20).map.points[10].rotor_loss_interpolated
    assert cold.magnet_loss_W == pytest.approx(4) and cold.rotor_hysteresis_loss_W == pytest.approx(2)


def test_one_solved_point_without_a_rotor_or_magnet_loss_makes_it_unavailable_and_never_zero(tmp_path):
    broken = solve_temperature_bracket(with_rotor_loss(), 20, 80, peak_current_A=20, store_root=tmp_path / "a",
                                       solve=RotorLossSolver(broken=[(80, 10.0, 45.0)]))
    derived = interpolate_temperature_map(broken, 35).map
    # The hot map has no estimate without that point, so only the points that both maps solved are left.
    assert broken.low.rotor_loss_sampling.accepted and broken.high.rotor_loss_sampling is None
    assert {(point.current_peak_A, point.gamma_deg) for point in derived.points if point.rotor_loss_interpolated and point.current_peak_A} == {
        (10, 0), (10, 90), (20, 0), (20, 45), (20, 90), (15, 30), (15, 75)}
    model = MapModel.from_map(derived)
    assert model.rotor_loss_requested and not model.rotor_loss_available
    assert model.magnet_loss_recorded and not model.magnet_loss_available
    partly = solve_temperature_bracket(with_rotor_loss(), 20, 80, peak_current_A=20, store_root=tmp_path / "b",
                                       solve=RotorLossSolver(without_magnets=[(20, 10.0, 45.0)]))
    derived = interpolate_temperature_map(partly, 35).map
    assert all(point.rotor_loss_interpolated.rotor_hysteresis_loss_W > 0 for point in derived.points)
    assert {point.rotor_loss_interpolated.magnet_loss_status for point in derived.points} == {"experimental", "unavailable"}
    missing = next(point for point in derived.points if (point.current_peak_A, point.gamma_deg) == (10, 45))
    assert missing.rotor_loss_interpolated.magnet_loss_W is None
    model = MapModel.from_map(derived)
    assert model.rotor_loss_available and model.magnet_loss_recorded and not model.magnet_loss_available


def test_a_design_without_rotor_loss_keeps_its_plain_thermal_solves(tmp_path):
    from backend.thermal_rating import coupled_point, verify_limiting_point

    solver = RotorLossSolver()
    assert at_temperature(_config(), 20).solve_options is None
    bracket = solve_temperature_bracket(_config(), 20, 80, peak_current_A=20, solve=solver, store_root=tmp_path)
    assert len(solver.requested) == 58 and not any(solver.requested)
    assert all(point.rotor_loss_interpolated is None for point in interpolate_temperature_map(bracket, 35).map.points)
    # A map with rotor loss has its own identity, so neither is ever taken for the other.
    for temperature, flux_map in ((20, bracket.low), (80, bracket.high)):
        assert not flux_map.rotor_iron_loss_requested
        assert flux_map.scope_key != map_scope_key(at_temperature(with_rotor_loss(), temperature))
    cooling = inputs(housing_h_W_m2K=1000, end_space_h_W_m2K=1000, airgap_h_W_m2K=500)
    point = coupled_point(bracket, cooling, speed_rpm=1000, current_peak_A=2, gamma_deg=20)
    assert point.status == "experimental", point.status_reason
    verify_limiting_point(bracket, cooling, DriveLimits(dc_bus_V=24, peak_current_A=20, max_speed_rpm=1000), point, solver)
    assert solver.requested[58:] == [False] and point.verification_metrics


def reference(bracket, temperature):
    config = at_temperature(bracket.design, temperature)
    solver = TemperatureSolver()
    direct = run_flux_linkage_map(config, solve=solver, peak_current_A=20)
    off_grid = []
    for current, gamma in ((7.5, 22.5), (17.5, 52.5), (17.5, 82.5)):
        off_grid.append(point_from_result(current, gamma, solver(point_config(config, current, gamma))))
    return TemperatureReference(temperature_C=temperature, computation_scope_key=direct.scope_key,
                                points=[*direct.points, *off_grid], direct_map=direct, source="Analytic test, not native evidence")


def check(bracket, references):
    return check_temperature_interpolation(bracket, references,
        limits=DriveLimits(dc_bus_V=12, peak_current_A=20, max_speed_rpm=10000), phase_resistance_ohm=0.01,
        thermal_inputs=inputs(magnet_frequency_limit_Hz=1000))


def test_broader_acceptance_includes_off_grid_loss_temperature_and_fw(bracket):
    refs = [reference(bracket, temperature) for temperature in (35, 50, 65)]
    result = check(bracket, refs)
    assert result.status == "PASS", result.model_dump()
    assert result.output_status == "experimental"
    names = {metric["name"] for metric in result.metrics}
    assert {"lambda_d", "lambda_q", "torque", "iron_loss", "temperature", "voltage", "voltage_feasibility", "base_speed", "max_speed"} <= names


def test_the_iron_loss_check_is_of_the_stator_when_the_maps_also_have_the_rotors(tmp_path):
    bracket = solve_temperature_bracket(with_rotor_loss(), 20, 80, peak_current_A=20, solve=RotorLossSolver(), store_root=tmp_path)
    result = check(bracket, [reference(bracket, temperature) for temperature in (35, 50, 65)])
    iron = [metric for metric in result.metrics if metric["name"] == "iron_loss"]
    assert iron and all(metric["status"] == "PASS" for metric in iron) and result.status == "PASS", iron[:2]


def test_missing_acceptance_is_not_compared_and_bad_reference_is_rejected(bracket):
    assert check(bracket, []).status == "NOT_COMPARED"
    ref = reference(bracket, 50)
    ref.direct_map = None
    result = check(bracket, [ref])
    assert result.status == "NOT_COMPARED"
    ref.computation_scope_key = "wrong-computation"
    with pytest.raises(ValueError, match="identity"):
        check(bracket, [ref])


def test_bad_midpoint_remains_experimental_and_reports_failure(bracket):
    refs = [reference(bracket, temperature) for temperature in (35, 50, 65)]
    refs[1].points[-1] = refs[1].points[-1].model_copy(update={"iron_hysteresis_loss_W": 1000.0})
    result = check(bracket, refs)
    assert result.status == "FAIL" and result.output_status == "experimental"
    assert any(metric["name"] == "iron_loss" and metric["status"] == "FAIL" for metric in result.metrics)


def test_frozen_bands_and_yellow_absolute_floor():
    assert BANDS["lambda_d"] == (0.01, 1e-6)
    assert BANDS["temperature"] == (0, 2)
    assert _metric("torque", 0.075, 0)["status"] == "YELLOW"
    assert _metric("torque", 0.2, 0)["status"] == "FAIL"


def test_registered_fixtures_bands_and_collectable_off_grid_points(tmp_path):
    import hashlib

    from backend.models.thermal import ThermalInputs
    from backend.resources import data_file
    from tools.check_temperature_maps import collect, registration

    spec = registration()
    assert spec["intermediate_C"] == [35, 50, 65]
    assert set(spec["bands"]) == set(BANDS)
    for name, (relative, floor) in BANDS.items():
        assert spec["bands"][name] == dict(relative=relative, absolute_floor=floor, yellow_multiplier=2)
    for case in spec["cases"]:
        assert hashlib.sha256(data_file(case["fixture"]).read_bytes()).hexdigest() == case["fixture_sha256"]
    assert ThermalInputs.model_validate(spec["thermal_inputs"])
    # Exercise the same collector against an analytic fake without labelling
    # it a native record. This checks serialization and registration plumbing.
    result = collect(spec["cases"][0], spec, tmp_path, TemperatureSolver())
    assert len(result["references"]) == 3
    assert all(len(ref["points"]) == 38 for ref in result["references"])
    assert result["acceptance"]["output_status"] == "experimental"
    assert result["registration_sha256"] == hashlib.sha256(data_file(
        "benchmarks/thermal-v0.6/map-interpolation-gates.json").read_bytes()).hexdigest()


def test_a_bracket_reports_its_place_in_both_maps(tmp_path):
    reported, solver = [], TemperatureSolver()
    solve_temperature_bracket(_config(), 20, 80, peak_current_A=20, solve=solver, store_root=tmp_path,
                              progress=lambda index, done, total: reported.append((index, done, total)))
    total = reported[0][2]
    assert 2 * total == len(solver.calls) == 58
    assert [row for row in reported if row[0] == 0] == [(0, done, total) for done in range(1, total + 1)]
    assert [row for row in reported if row[0] == 1] == [(1, done, total) for done in range(1, total + 1)]
    # A resumed job solves nothing again and still reports where it stands.
    again = []
    solve_temperature_bracket(_config(), 20, 80, peak_current_A=20, solve=solver, store_root=tmp_path,
                              progress=lambda *row: again.append(row))
    assert again == reported and len(solver.calls) == 58
