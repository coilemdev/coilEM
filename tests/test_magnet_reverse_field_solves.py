"""The magnet reverse field of real solves: with and without symmetry, and on every path that solves a sweep."""

from __future__ import annotations

import pytest

from backend import solver
from tests.test_packed_mesh import SPM, config_from


@pytest.fixture(autouse=True)
def runs(monkeypatch, tmp_path):
    monkeypatch.setenv("COILEM_SOLVE_CACHE_ROOT", str(tmp_path / "runs"))
    solver.clear_per_angle_gmsh_mesh_cache()
    yield
    solver.clear_per_angle_gmsh_mesh_cache()


def _record(sweep_deg: float, **changes):
    config = config_from(SPM, mesher="magnetomesh", rotor_step_deg=30.0, rotor_sweep_range_deg=sweep_deg, **changes)
    options = config.solve_options
    options.thd_analysis = options.cogging_torque = options.back_emf = options.losses_efficiency = False
    options.torque_sweep = True
    return solver.Magneto2DSolver(launch_surface=True).solve(config).summary.magnet_reverse_field


def test_a_sector_and_the_whole_motor_push_the_magnets_equally_hard() -> None:
    # The sector is cut at another pole gap as the rotor turns, so its positions hold different magnets.
    sector, whole = _record(330.0, symmetry="auto"), _record(330.0, symmetry="full")
    for record in (sector, whole):
        assert (record.status, record.positions) == ("experimental", 12), record.status_reason
        assert record.equal_magnets_combined is True and record.notes == []
    # Two different coarse meshes. The gap shrinks with a finer one.
    assert sector.reverse_field_p99_kA_per_m == pytest.approx(whole.reverse_field_p99_kA_per_m, rel=0.04)
    for ours, theirs in zip(sector.volume_share_above, whole.volume_share_above, strict=True):
        assert ours.share_pct == pytest.approx(theirs.share_pct, abs=1.0)


@pytest.mark.parametrize("path", ["batch", "parallel", "serial"])
def test_every_way_to_solve_a_sweep_gives_a_record(monkeypatch, path) -> None:
    usual = _record(90.0)
    solver.clear_per_angle_gmsh_mesh_cache()
    monkeypatch.setattr(solver, "_gmsh_imported_mesh_pipeline_enabled", lambda *_args: False)
    monkeypatch.setattr(solver, "_imported_mesh_batch_enabled", lambda *_args: path == "batch")
    monkeypatch.setattr(solver, "_per_angle_parallel_workers", lambda *_args: 2 if path == "parallel" else 1)
    record = _record(90.0)
    assert usual.status == "experimental" and usual.positions == 4
    if path == "batch":
        # A batch keeps the field of its first position only, which is too little for the highest value.
        assert record.status == "unavailable" and "a position has no readable field in the magnets" in record.status_reason
    else:
        assert record == usual
