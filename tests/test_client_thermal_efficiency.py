"""Efficiency at running temperature from scripts: ``coilem thermal-efficiency`` and ``coilem.thermal_efficiency``."""

import json
import math

import pytest

import coilem
from backend import client
from backend.client import _cli, _solve
from backend.running_point import run_losses, settle_running_point
from tests.test_client_thermal import SPLIT, SPLIT_OPTION, design, run  # noqa: F401 - design is a fixture
from tests.test_running_point import RunSolver as PeakCurrentSolver


class RunSolver(PeakCurrentSolver):
    """The test motor for a design whose current is entered in A rms."""

    def __call__(self, config):
        params = config.solve_params
        if params.current_amplitude_convention == "rms":
            params = params.model_copy(update=dict(
                current_amplitude_A=math.sqrt(2) * params.current_amplitude_A, current_amplitude_convention="peak"))
        return super().__call__(config.model_copy(update={"solve_params": params}))


COOL = dict(housing_h_W_m2K=1000, end_space_h_W_m2K=1000, airgap_h_W_m2K=500)
COOL_OPTIONS = tuple(part for name, value in COOL.items() for part in ("--thermal", f"{name}={value}"))


@pytest.fixture
def solver(monkeypatch):
    """Answers the run and the solves after it with the temperature-aware test motor."""

    import backend.solver

    solve = RunSolver()

    class Fake:
        def __init__(self, **_):
            self.solve = solve

        def cancel_active_solve(self):
            pass

    monkeypatch.setattr(backend.solver, "Magneto2DSolver", Fake)
    monkeypatch.setattr(_solve, "check_main_module", lambda: None)

    def solve_in_process(body, on_progress, *, fields=False):
        config = _solve.prepared_config(body)
        summary = RunSolver()(config).summary
        if summary.get("iron_loss"):
            # As every solve with losses records them.
            summary["loss_breakdown"] = run_losses(config, summary)[0].model_dump(mode="json")
        return {"summary": summary, "solve_metadata": {"mesh_element_count": 10}}

    monkeypatch.setattr(_solve, "_solve_in_process", solve_in_process)
    return solve


@pytest.fixture
def solved(design, solver):  # noqa: F811
    return coilem.solve(design, analyses=["torque", "losses"])


def test_the_function_gives_the_numbers_of_the_app(solved, solver):
    point = coilem.thermal_efficiency(solved, inputs=COOL | {"mechanical_split": SPLIT})
    assert (point.state, point.status) == ("settled", "experimental"), point.status_reason
    config = _solve.prepared_config(solved.request)
    same = settle_running_point(config, solved.summary, coilem_inputs(point.inputs), solve=RunSolver())
    # This design was entered with magnets at 80 C. They run cooler here, so the torque and the efficiency are higher.
    assert point.running["magnet_temperature_C"] < point.entered["magnet_temperature_C"] == 80
    assert point.running["torque_Nm"] > point.entered["torque_Nm"]
    assert point.efficiency_pct == same.running.efficiency_pct and point.efficiency_pct > point.entered["efficiency_pct"]
    assert point.data["field_solves"] == len(solver.designs) == same.field_solves
    assert point.losses == same.running.loss_table and point.losses.total_loss_W == point.metrics()["total_loss_W"]
    # The run's own numbers are those of the solved result.
    assert point.entered["efficiency_pct"] == solved.losses.efficiency_pct
    assert point.entered["loss_table"]["total_loss_W"] == solved.losses.total_loss_W


def coilem_inputs(values):
    from backend.models.thermal import ThermalInputs

    return ThermalInputs.model_validate(values)


def test_a_saved_result_reads_back_and_its_inputs_can_be_reused(solved, tmp_path):
    first = coilem.thermal_efficiency(solved, inputs=COOL | {"mechanical_split": SPLIT})
    again = coilem.ThermalEfficiency.load(first.save(tmp_path / "point.json"))
    assert again.metrics() == first.metrics() and again.losses == first.losses
    document = json.loads((tmp_path / "point.json").read_text(encoding="utf-8"))
    assert coilem.thermal_efficiency(solved, inputs=document).metrics() == first.metrics()
    with pytest.raises(coilem.InputError, match="not a saved thermal estimate"):
        coilem.ThermalEstimate.load(tmp_path / "point.json")


def test_a_motor_that_gets_too_hot_has_a_reason_and_no_efficiency(solved):
    point = coilem.thermal_efficiency(solved, inputs={"mechanical_split": SPLIT, "housing_h_W_m2K": 1, "end_space_h_W_m2K": 1, "airgap_h_W_m2K": 1})
    assert point.state == "overheats" and point.efficiency_pct is None and point.status_reason
    assert point.metrics()["efficiency_as_solved_pct"] is not None
    assert "no efficiency at running temperature (overheats)" in point.summary_text()


def test_it_needs_a_result_with_losses(design, solver):  # noqa: F811
    without = coilem.solve(design, analyses=["torque"])
    without.data["summary"].pop("iron_loss", None)
    with pytest.raises(coilem.InputError) as caught:
        coilem.thermal_efficiency(without)
    assert caught.value.error_code == "THERMAL_LOSSES_MISSING"
    with pytest.raises(coilem.InputError, match="starts from a solved result"):
        coilem.thermal_efficiency(3)


def test_progress_is_told_and_a_callback_error_is_the_callers(solved):
    seen = []
    coilem.thermal_efficiency(solved, inputs=COOL | {"mechanical_split": SPLIT}, on_progress=lambda solves, stage: seen.append((solves, stage)))
    assert seen[0] == (0, "Settling the temperatures") and any("Solving with the magnets at" in stage for _, stage in seen)

    def broken(solves, stage):
        raise RuntimeError("mine")

    with pytest.raises(RuntimeError, match="mine"):
        coilem.thermal_efficiency(solved, inputs=COOL | {"mechanical_split": SPLIT}, on_progress=broken)


def test_the_command_solves_a_design_or_uses_a_result(capsys, design, solver, tmp_path):  # noqa: F811
    code, document, err = run(capsys, "thermal-efficiency", str(design), *SPLIT_OPTION, *COOL_OPTIONS)
    assert code == 0 and document["schema"] == "coilem.cli.thermal_efficiency/v1" and document["source"]["kind"] == "solved"
    assert document["metrics"]["state"] == "settled" and "efficiency at running temperature (experimental)" in err
    out = tmp_path / "result.json"
    assert run(capsys, "solve", str(design), "--analyses", "torque,back_emf,losses", "--out", str(out))[0] == 0
    code, again, _ = run(capsys, "thermal-efficiency", str(out), *SPLIT_OPTION, *COOL_OPTIONS)
    assert code == 0 and again["source"]["kind"] == "result" and again["metrics"] == document["metrics"]
    assert again["efficiency"]["running"]["loss_table"]["efficiency_pct"] == again["metrics"]["efficiency_pct"]
    assert again["efficiency"]["mesher_note"] is None
    # A result that an earlier version meshed with Gmsh gets its note on the way out.
    old = json.loads(out.read_text(encoding="utf-8"))
    old["result"]["solve_metadata"]["mesher"] = "gmsh"
    out.write_text(json.dumps(old), encoding="utf-8")
    code, warmed, err = run(capsys, "thermal-efficiency", str(out), *SPLIT_OPTION, *COOL_OPTIONS)
    assert code == 0 and warmed["efficiency"]["mesher_note"] in err and "Gmsh meshed the run as solved" in err
    # Its document is not a design, and the other thermal command says so.
    written = tmp_path / "efficiency.json"
    written.write_text(json.dumps(again), encoding="utf-8")
    code, refused, _ = run(capsys, "thermal", str(written))
    assert code != 0 and "efficiency at running temperature" in json.dumps(refused)


def test_both_names_of_the_package_have_it():
    assert client.thermal_efficiency is coilem.thermal_efficiency
    assert {"thermal_efficiency", "ThermalEfficiency"} <= set(client.__all__) & set(coilem.__all__)
    assert "thermal-efficiency" in _cli.COMMANDS
