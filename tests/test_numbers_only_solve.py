"""Solves that nobody opens, such as a map's points: every number of a full solve, without its pictures and files."""

from __future__ import annotations

import pytest

from backend import solver
from backend.solver_contract import SolveCancelledError
from tests.test_packed_mesh import SPM, config_from
from tests.test_solve_memory import _without_file_names

# What only the viewers use, and the values that are read from the pictures of every position.
PICTURES = ("field_line_frames", "slot_excitation_frames")
READ_FROM_PICTURES = ("rms_flux_density_teeth_T", "rms_flux_density_yoke_T", "magnet_reverse_field")


def _config(**changes):
    config = config_from(SPM, **{"mesher": "magnetomesh", "rotor_step_deg": 15.0, "rotor_sweep_range_deg": 165.0, **changes})
    options = config.solve_options
    options.thd_analysis = options.cogging_torque = options.back_emf = False
    options.torque_sweep = options.losses_efficiency = True
    return config


@pytest.fixture(autouse=True)
def stored_runs(monkeypatch, tmp_path):
    monkeypatch.setenv("COILEM_SOLVE_CACHE_ROOT", str(tmp_path / "runs"))
    solver.clear_per_angle_gmsh_mesh_cache()
    yield tmp_path / "runs"
    solver.clear_per_angle_gmsh_mesh_cache()


def _numbers(result) -> dict:
    data = result.model_dump(mode="json", exclude={"solve_metadata", "warnings", *PICTURES})
    for name in ("solve_time_s", *READ_FROM_PICTURES):
        data["summary"].pop(name)
    return _without_file_names(data)


@pytest.mark.parametrize(("changes", "positions"), [
    ({"symmetry": "full", "rotor_step_deg": 30.0, "rotor_sweep_range_deg": 150.0}, 6),
    ({"symmetry": "auto"}, 12),
], ids=["full", "sector"])
def test_every_number_is_the_same_and_no_run_is_stored(stored_runs, changes, positions) -> None:
    full = solver.Magneto2DSolver(launch_surface=True).solve(_config(**changes))
    kept = sorted(stored_runs.glob("magneto2d-*"))
    assert len(kept) == 1 and len(full.field_line_frames) == positions
    assert ((full.solve_metadata.sector_repeats or 1) > 1) == (changes["symmetry"] == "auto")
    for at_once in (None, 1):
        solver.clear_per_angle_gmsh_mesh_cache()
        result = solver.Magneto2DSolver(launch_surface=True, max_positions=at_once).numbers_only().solve(_config(**changes))
        assert _numbers(result) == _numbers(full)
        # No record at all, rather than one that says the magnets could not be read.
        assert result.summary.magnet_reverse_field is None and full.summary.magnet_reverse_field.status == "experimental"
        assert result.summary.iron_loss.iron_loss_W > 0 and result.summary.winding_ac_loss.slot_field is not None
        assert not result.field_line_frames and result.solve_metadata.solve_cache_dir is None
        assert sorted(stored_runs.glob("magneto2d-*")) == kept


def test_each_positions_field_leaves_the_memory_once_it_is_sampled(monkeypatch) -> None:
    reports = []
    aggregate = solver._aggregate_per_angle_mesh_sweep

    def watched(config, loaded, *args, **kwargs):
        reports.extend(loaded)
        return aggregate(config, loaded, *args, **kwargs)

    monkeypatch.setattr(solver, "_aggregate_per_angle_mesh_sweep", watched)
    solver.Magneto2DSolver().numbers_only().solve(_config())
    assert ["field_plot" in report for report in reports] == [True] + 11 * [False], "the result shows the first position"


def test_a_failed_sample_ends_the_solve(monkeypatch) -> None:
    def broken(*_args):
        raise RuntimeError("sample")

    monkeypatch.setattr(solver, "_sample_loss_fields", broken)
    with pytest.raises(RuntimeError, match="sample"):
        solver.Magneto2DSolver().numbers_only().solve(_config())


def test_cancelling_either_solver_cancels_both(monkeypatch) -> None:
    monkeypatch.setattr(solver, "cancel_active_magneto2d_processes", lambda: None)
    for cancelled, other in ((0, 1), (1, 0)):
        run = solver.Magneto2DSolver()
        pair = (run, run.numbers_only())
        pair[cancelled].cancel_active_solve()
        with pytest.raises(SolveCancelledError):
            pair[other].solve(_config())


def test_losses_still_come_from_the_pictures_where_no_position_is_sampled(monkeypatch) -> None:
    run = solver.Magneto2DSolver(keep_meshes=False, max_positions=3, launch_surface=True)
    points = run.numbers_only()
    assert (points._keep_meshes, points._max_positions, points._launch_surface) == (False, 3, True)
    config = _config()
    assert run._keeps_fields(config) and not points._keeps_fields(config)
    assert not solver.Magneto2DSolver(visual_outputs=False)._keeps_fields(config)
    one_mesh = config.model_copy(deep=True)
    one_mesh.solve_params.rotor_rotation_model = "fixed_mesh"
    assert points._keeps_fields(one_mesh)
    monkeypatch.setattr(solver, "_gmsh_imported_mesh_pipeline_enabled", lambda *_args: False)
    assert points._keeps_fields(config)
    config.solve_options.losses_efficiency = False
    assert not points._keeps_fields(config), "without losses nothing reads the pictures"
