"""One run at its own temperatures: direct solves until the magnets stay where their field was solved."""

import math
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.flux_linkage_map import point_config
from backend.iron_loss import iron_loss_unavailable_reason
from backend.models import LossTable
from backend.public_main import app
from backend.public_routes import solve as solve_routes
from backend.running_point import MAGNET_TOLERANCE_K, MAX_FIELD_SOLVES, run_losses, running_solve_config, settle_running_point
from backend.solver_contract import SolveCancelledError
from backend.sweep_planning import loaded_angle_grid
from backend.temperature_maps import at_temperature
from backend.thermal_rating import coupled_point
from tests.test_flux_linkage_map import PointSolver
from tests.test_performance_routes import _events
from tests.test_settled_point import AT, EveryLossSolver, cooling, design, solved

MECHANICAL = dict(mechanical_loss_W=3, mechanical_reference_speed_rpm=3000, mechanical_air_drag_share=0.5)


class RunSolver(EveryLossSolver):
    """Gives its summaries as a saved run holds them, and keeps every design it was asked for."""

    def __init__(self, **options):
        super().__init__(**options)
        self.designs = []

    def __call__(self, config):
        self.designs.append(config)
        summary = super().__call__(config).summary
        return SimpleNamespace(summary={name: value.model_dump(mode="json") if hasattr(value, "model_dump") else value
                                        for name, value in vars(summary).items()})


def run(config=None, magnet_C=20.0, speed_rpm=AT["speed_rpm"]):
    """A solved operating point: its design and its summary."""

    config = at_temperature(point_config(config or design(**MECHANICAL), AT["current_peak_A"], AT["gamma_deg"]), magnet_C)
    config = config.model_copy(update={"solve_params": config.solve_params.model_copy(update={"rated_speed_rpm": speed_rpm})})
    return config, RunSolver()(config).summary


def settle(config, summary, solver=None, **changes):
    solver = solver or RunSolver()
    return settle_running_point(config, summary, cooling(**changes), solve=solver), solver


def test_a_run_settles_where_the_two_maps_put_the_same_point(tmp_path):
    config, summary = run()
    result, solver = settle(config, summary)
    assert (result.state, result.status) == ("settled", "experimental"), result.status_reason
    # The test motor's field is linear in the magnets' strength, so the maps give the same field as a solve.
    point = coupled_point(solved(tmp_path, design(**MECHANICAL)), cooling(), **AT)
    running = result.running
    assert running.magnet_temperature_C == pytest.approx(point.magnet_temperature_C, abs=MAGNET_TOLERANCE_K)
    assert running.winding_temperature_C == pytest.approx(point.winding_temperature_C, abs=0.2)
    assert running.torque_Nm == pytest.approx(point.torque_Nm, rel=1e-3)
    assert running.efficiency_pct == pytest.approx(point.efficiency_pct, abs=0.02)
    for part in running.loss_table.parts:
        assert part.loss_W == pytest.approx(point.loss_table.part(part.key).loss_W, rel=2e-3), part.key


def test_the_last_field_is_solved_at_the_temperature_the_magnets_settle_at():
    result, solver = settle(*run())
    solved_C = [config.solve_params.magnet_temperature_C for config in solver.designs]
    assert 1 <= result.field_solves == len(solved_C) <= 3
    assert [step[0] for step in result.magnet_steps_C] == [20.0, *solved_C]
    last, settles = result.magnet_steps_C[-1]
    assert result.running.magnet_temperature_C == last and abs(settles - last) <= MAGNET_TOLERANCE_K
    assert result.thermal.nodes["magnets"].temperature_C == settles
    assert result.thermal.total_heat_W == pytest.approx(result.running.loss_table.total_loss_W)


def test_the_run_keeps_its_own_numbers():
    config, summary = run()
    losses, table = run_losses(config, summary)
    summary = summary | {"loss_breakdown": losses.model_dump(mode="json"), "loss_table": table.model_dump(mode="json")}
    result, _ = settle(config, summary)
    entered = result.entered
    assert entered.loss_table == LossTable.model_validate(summary["loss_table"]) and entered.efficiency_pct == losses.efficiency_pct
    assert (entered.torque_Nm, entered.shaft_power_W, entered.input_power_W) == (
        summary["avg_torque_Nm"], losses.shaft_power_W, losses.input_power_W)
    assert entered.shaft_torque_Nm == pytest.approx(losses.shaft_torque_Nm)
    assert (entered.winding_temperature_C, entered.magnet_temperature_C) == (20.0, 20.0)
    # Warmer parts: less torque for the same current, more copper loss, less AC loss.
    running = result.running
    assert running.torque_Nm < entered.torque_Nm and running.winding_temperature_C > 20 and running.magnet_temperature_C > 20
    assert running.loss_table.part("copper_stack").loss_W > table.part("copper_stack").loss_W
    assert running.loss_table.part("winding_ac").loss_W < table.part("winding_ac").loss_W
    assert running.loss_table.part("mechanical").loss_W == table.part("mechanical").loss_W


def test_a_run_entered_at_its_running_temperature_needs_no_new_field():
    first, _ = settle(*run())
    config, summary = run(magnet_C=first.running.magnet_temperature_C)
    again, solver = settle(config, summary)
    assert again.state == "settled" and again.field_solves == 0 and solver.designs == []
    assert again.running.efficiency_pct == pytest.approx(first.running.efficiency_pct, abs=1e-6)


def test_a_new_field_runs_only_what_the_losses_need():
    config, summary = run()
    options = config.solve_options.model_copy(update=dict(back_emf=True, cogging_torque=True, thd_analysis=True, torque_speed_envelope=True))
    config = config.model_copy(update={"solve_options": options})
    _, solver = settle(config, summary)
    asked = solver.designs[0].solve_options
    assert asked.torque_sweep and asked.losses_efficiency and asked.rotor_iron_loss
    assert not (asked.back_emf or asked.cogging_torque or asked.thd_analysis or asked.torque_speed_envelope)
    # Only the magnet temperature changes in the plan of a run whose sweep is its own.
    config, _ = run()
    warm = running_solve_config(config, 61.5).solve_params
    assert warm.magnet_temperature_C == 61.5 and warm == config.solve_params.model_copy(update={"magnet_temperature_C": 61.5})


@pytest.mark.parametrize("excitation", ["sinusoidal", "ideal_six_step_120"])
@pytest.mark.parametrize("analyses", [dict(back_emf=True, thd_analysis=True), dict(back_emf=True, thd_analysis=False),
                                      dict(back_emf=False, thd_analysis=False)])
@pytest.mark.parametrize("plan", [
    dict(solve_quality="standard"), dict(solve_quality="fine"), dict(solve_quality="quick"),
    dict(solve_quality="custom", rotor_sweep_range_deg=360.0, rotor_step_deg=14.4),
    dict(solve_quality="custom", rotor_sweep_range_deg=172.5, rotor_step_deg=7.5)])
def test_a_new_field_keeps_the_rotor_positions_of_the_run(plan, analyses, excitation):
    """Back-EMF and THD widen some sweeps. Leaving them out must not leave the iron loss without a full cycle."""

    config, _ = run()
    config = config.model_copy(update={
        "solve_options": config.solve_options.model_copy(update=analyses),
        "solve_params": config.solve_params.model_copy(update=plan | dict(excitation_mode=excitation))})
    warm = running_solve_config(config, 61.5)
    assert not (warm.solve_options.back_emf or warm.solve_options.thd_analysis)
    angles = loaded_angle_grid(config)
    assert loaded_angle_grid(warm) == pytest.approx(angles, abs=1e-9)
    # A run that has an iron loss gets one again.
    assert iron_loss_unavailable_reason(warm, loaded_angle_grid(warm)) == iron_loss_unavailable_reason(config, angles)


def test_the_starter_plan_gets_a_full_cycle_at_its_running_temperature():
    config, _ = run()
    config = config.model_copy(update={
        "solve_options": config.solve_options.model_copy(update=dict(back_emf=True, thd_analysis=True)),
        "solve_params": config.solve_params.model_copy(update=dict(solve_quality="standard"))})
    warm = running_solve_config(config, 61.5)
    assert len(loaded_angle_grid(warm)) == 48 and iron_loss_unavailable_reason(warm, loaded_angle_grid(warm)) is None


def test_magnets_past_their_limit_have_no_running_efficiency():
    config, summary = run()
    result, _ = settle(config, summary, housing_h_W_m2K=25, end_space_h_W_m2K=5, airgap_h_W_m2K=5)
    assert (result.state, result.status, result.running) == ("overheats", "unavailable", None)
    assert result.entered.efficiency_pct is not None and result.status_reason


def test_magnets_just_past_their_limit_have_no_running_efficiency():
    """The field is solved at the limit, and the magnets end less than the tolerance above it."""

    result, solver = settle(*run(magnet_C=80.0), ambient_C=65.6)
    solved_C, settles_C = result.magnet_steps_C[-1]
    assert solved_C == 80 and 80 < settles_C < 80 + MAGNET_TOLERANCE_K
    assert (result.state, result.status) == ("overheats", "experimental") and "above the 80 C limit" in result.status_reason
    assert solver.designs == []
    # The watts and temperatures stay, as for a part further above its limit. The run keeps its own efficiency.
    assert result.running.efficiency_pct is None and result.running.loss_table.efficiency_pct is None
    assert result.running.loss_table.total_loss_W > 0 and result.entered.efficiency_pct is not None
    assert result.thermal.nodes["magnets"].temperature_C == settles_C
    # A little less heat, and the same run settles.
    assert settle(*run(magnet_C=80.0), ambient_C=65.3)[0].state == "settled"


def test_a_winding_past_its_limit_keeps_the_watts_but_not_the_efficiency():
    config, summary = run()
    result, _ = settle(config, summary, housing_h_W_m2K=80, insulation_class="B", hotspot_allowance_K=80)
    assert (result.state, result.status) == ("overheats", "experimental") and "winding" in result.status_reason
    assert result.running.efficiency_pct is None and result.running.loss_table.total_loss_W > 0


@pytest.mark.parametrize("change, reason", [
    (dict(iron_loss=None), "no stator iron loss"),
    (dict(rotor_iron_loss=None), "requested rotor iron loss is missing"),
])
def test_a_run_without_a_loss_it_needs_says_so(change, reason):
    config, summary = run()
    losses, table = run_losses(config, summary)
    summary = summary | {"loss_breakdown": losses.model_dump(mode="json"), "loss_table": table.model_dump(mode="json")} | change
    result, solver = settle(config, summary)
    assert (result.state, result.running) == ("unavailable", None) and reason in result.status_reason and solver.designs == []


def test_a_later_field_without_its_loss_stops_the_calculation():
    solver = RunSolver()
    plain = solver.__class__.__call__

    def broken(config):
        out = plain(solver, config)
        out.summary["rotor_iron_loss"] = None
        return out

    config, summary = run()
    result = settle_running_point(config, summary, cooling(), solve=broken)
    assert result.state == "unavailable" and "cannot be used" in result.status_reason and result.field_solves == 1


def test_a_magnet_grade_without_coefficients_is_refused():
    config, summary = run()
    config = config.model_copy(update={
        "materials": config.materials.model_copy(update={"magnet_grade": "Ferrite_Y30"}),
        "solve_params": config.solve_params.model_copy(update={"magnet_temperature_C": None})})
    result, solver = settle(config, summary)
    assert result.state == "unavailable" and "Ferrite_Y30" in result.status_reason and "N48SH" in result.status_reason and not solver.designs


def test_magnets_that_never_settle_are_reported():
    solver, count = RunSolver(), []

    def noisy(config):
        out = solver(config)
        count.append(1)
        magnets = out.summary["rotor_iron_loss"]["magnets"]
        magnets["magnet_loss_W"] = magnets["magnet_loss_2d_W"] = 60.0 if len(count) % 2 else 4.0
        return out

    config, summary = run()
    result = settle_running_point(config, summary, cooling(), solve=noisy)
    assert result.state == "not_converged" and result.field_solves == MAX_FIELD_SOLVES and result.running is None


def test_a_cancelled_calculation_is_no_result():
    config, summary = run()
    with pytest.raises(SolveCancelledError):
        settle_running_point(config, summary, cooling(), solve=RunSolver(), should_stop=lambda: True)


def test_the_shaft_torque_is_the_torque_less_the_drag():
    config, summary = run()
    omega = config.solve_params.rated_speed_rpm * math.pi / 30
    result, _ = settle(config, summary)
    assert result.running.shaft_torque_Nm * omega == pytest.approx(result.running.shaft_power_W)


# -- Over the local API ---------------------------------------------------------------------


@pytest.fixture
def api(monkeypatch, tmp_path):
    """The app with a test solver in place of the native one. ``api.solver`` is that solver."""

    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path))
    solver = PointSolver(RunSolver())
    monkeypatch.setattr(solve_routes, "_create_public_solver", lambda *args: solver)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        client.solver = solver
        yield client


def request_body(**changes):
    config, summary = run()
    losses, table = run_losses(config, summary)
    summary = summary | {"loss_breakdown": losses.model_dump(mode="json"), "loss_table": table.model_dump(mode="json")} | changes
    return dict(request={"config": config.model_dump(mode="json")}, source={"summary": summary},
                inputs=cooling().model_dump(mode="json"), design_name="Test motor")


def test_the_route_solves_records_and_frees_the_lane(api):
    events = _events(api.post("/performance/thermal/running/stream", json=request_body()).text)
    assert events[-1][0] == "complete", events[-1]
    record = events[-1][1]
    result = record["result"]
    assert (record["kind"], result["kind"], result["state"]) == ("running", "running_point", "settled")
    assert result["running"]["efficiency_pct"] != result["entered"]["efficiency_pct"]
    assert result["field_solves"] == len(api.solver.points.designs) > 0
    assert any("magnets at" in data["stage"] for name, data in events if name == "progress")
    assert "running_point.py" in record["computation_identity"]["thermal_running_processing"]
    assert not solve_routes._ACTIVE_SOLVE["running"]
    assert api.get(f"/performance/thermal/record/{record['id']}").json() == record
    assert api.get(f"/performance/thermal/report/{record['id']}/pdf").status_code == 200


def test_the_route_refuses_a_run_without_losses_before_it_takes_the_lane(api):
    answer = api.post("/performance/thermal/running/stream", json=request_body(iron_loss=None))
    assert answer.status_code == 422 and "Losses & efficiency" in answer.text and not api.solver.points.designs
    assert not solve_routes._ACTIVE_SOLVE["running"]


def test_a_solve_that_fails_ends_the_stream_with_its_reason(api):
    def failing(config):
        raise RuntimeError("no mesh")

    api.solver.points = failing
    events = _events(api.post("/performance/thermal/running/stream", json=request_body()).text)
    assert events[-1][0] == "error" and events[-1][1]["message"] == "no mesh" and not solve_routes._ACTIVE_SOLVE["running"]
