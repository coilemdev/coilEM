"""The curves of a running solve: every value it sends is the value of the finished result."""

import math
import random

import pytest

import backend.solver as solver
from backend.models import MotorConfig
from backend.solver import _helpers as helpers
from backend.sweep_planning import full_cycle_back_emf_angle_grid
from tests.test_field_frame_pipeline import FIXTURE, frame_pipeline  # noqa: F401  (fixture)

ANGLES = [index * 7.5 for index in range(48)]
OMEGA = 2.0 * math.pi * 3000.0 / 60.0 * 7


def _report(angle_deg: float) -> dict:
    return {"results": {
        f"flux_linkage_{phase}_wb": 0.01 * math.cos(math.radians(angle_deg - shift)) + 0.001 * math.cos(math.radians(5 * angle_deg))
        for phase, shift in zip("abc", (0.0, 120.0, 240.0))
    }}


def _finished() -> list[list[float]]:
    return [
        helpers._back_emf_from_flux_linkage(
            [_report(angle)["results"][f"flux_linkage_{phase}_wb"] for angle in ANGLES], math.radians(7.5), OMEGA, periodic=True,
        )
        for phase in "abc"
    ]


@pytest.mark.parametrize("seed", [None, 1, 2])
def test_live_back_emf_is_the_finished_waveform_position_by_position(seed):
    order = list(range(len(ANGLES)))
    if seed is not None:
        random.Random(seed).shuffle(order)
    live = helpers._LiveBackEmf(ANGLES, OMEGA)
    finished = _finished()
    solved, shown = set(), {}
    for index in order:
        curve = live.progress_detail(ANGLES[index], _report(ANGLES[index]))["back_emf_curve"]
        solved.add(index)
        assert (curve["positions"], curve["first_angle_deg"], curve["last_angle_deg"]) == (48, 0.0, 352.5)
        for sample in curve["samples"]:
            position = sample["index"]
            assert {(position - 1) % 48, (position + 1) % 48} <= solved, "no value before both neighbors are solved"
            assert position not in shown, "a value is sent once"
            assert sample["angle_deg"] == ANGLES[position]
            shown[position] = sample["phase_V"]
    assert [shown[position] for position in range(48)] == [list(values) for values in zip(*finished)]


def test_positions_outside_the_back_emf_grid_add_nothing_to_it():
    live = helpers._LiveBackEmf(ANGLES, OMEGA)
    live.progress_detail(0.0, _report(0.0))
    assert live.progress_detail(3.75, _report(3.75)) == {}
    assert [sample["index"] for sample in live.progress_detail(15.0, _report(15.0))["back_emf_curve"]["samples"]] == [1]
    assert helpers._LiveBackEmf([], OMEGA).progress_detail(0.0, _report(0.0)) == {}, "a run without back EMF has no curve"


def test_a_running_solve_sends_both_curves_with_their_whole_axis(frame_pipeline, monkeypatch):  # noqa: F811
    class Producer:
        source = "gmsh"
        display_name = "Gmsh"

        @staticmethod
        def build(config, angle):
            return {"angle": angle}, 0

    angles = [0.0, 60.0, 120.0, 180.0, 240.0, 300.0]
    monkeypatch.setattr(solver, "estimate_magneto2d_sweep_angle_grid", lambda config: angles[:2])
    monkeypatch.setattr(solver, "_full_cycle_back_emf_angle_grid", lambda *args: angles)
    native = solver.run_magneto2d_report

    def with_flux(config, **kwargs):
        report = native(config, **kwargs)
        report["results"].update(_report(report["angle"])["results"])
        return report

    monkeypatch.setattr(solver, "run_magneto2d_report", with_flux)
    torque, axes, back_emf = {}, [], []

    def progress(*args):
        detail = args[9] if len(args) > 9 and isinstance(args[9], dict) else {}
        if "torque_curve" in detail:
            assert args[3] == "magneto2d_sweep"
            torque[detail["torque_curve"]["index"]] = args[4]
            axes.append({key: value for key, value in detail["torque_curve"].items() if key != "index"})
        if "back_emf_curve" in detail:
            assert args[3] != "magneto2d_sweep", "the page reads the 0 N·m of these solves as no torque"
            back_emf.extend(detail["back_emf_curve"]["samples"])

    solver._solve_with_per_angle_producer_meshes(frame_pipeline.config, Producer(), solve_cache_dir=None, on_progress=progress)
    assert torque == {0: 0.0, 1: 60.0}
    assert axes == [{"positions": 2, "first_angle_deg": 0.0, "last_angle_deg": 60.0}] * 2
    assert sorted(sample["index"] for sample in back_emf) == list(range(6))


def test_the_back_emf_grid_is_one_whole_cycle_so_its_ends_are_neighbors():
    config = MotorConfig.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
    grid = full_cycle_back_emf_angle_grid(config, [0.0, 7.5])
    assert grid[-1] + grid[1] - grid[0] == pytest.approx(360.0)
