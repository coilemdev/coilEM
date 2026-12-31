"""A torque-speed map leaves the stored field pictures alone: the run keeps its own, and earlier runs keep theirs."""

from __future__ import annotations

import os
import tempfile

import pytest

from backend import field_artifacts, flux_linkage_map, rotor_loss_solver, solver
from backend.flux_linkage_map import MapStore, map_scope_key, point_config, point_from_result
from backend.models.config import MotorConfig, SolveOptionsConfig, TorqueSpeedAnalysisConfig
from backend.run_field_playback import run_playback_dir
from backend.selected_analyses import solve_selected_analyses
from backend.solver_contract import SolveCancelledError
from tests.test_flux_linkage_map import RAW
from tests.test_packed_mesh import SPM, config_from

LIMITS = {"dc_bus_V": 48, "peak_current_A": 20, "continuous_current_A": 10, "max_speed_rpm": 7200}


def _config(*, with_map: bool, sweep: bool = True):
    config = config_from(SPM, mesher="magnetomesh", rotor_step_deg=15.0, rotor_sweep_range_deg=165.0)
    options = config.solve_options
    options.thd_analysis = options.cogging_torque = options.back_emf = False
    options.torque_sweep = options.losses_efficiency = sweep
    options.torque_speed_envelope = with_map
    config.torque_speed_analysis = TorqueSpeedAnalysisConfig.model_validate(
        {"preset": "preview", "control": "mtpa", "limits": LIMITS})
    return config


@pytest.fixture(autouse=True)
def runs(monkeypatch, tmp_path):
    """An empty store of runs, and a map of four points instead of 29."""

    monkeypatch.setitem(flux_linkage_map._PRESETS, "preview", {"currents": 2, "gamma_step_deg": 45.0, "sweep_step_deg": 30.0})
    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("COILEM_SOLVE_CACHE_ROOT", str(tmp_path / "runs"))
    (tmp_path / "runs").mkdir()
    solver.clear_per_angle_gmsh_mesh_cache()
    yield tmp_path / "runs"
    solver.clear_per_angle_gmsh_mesh_cache()


def _earlier_runs(runs) -> list:
    """The pictures of nine earlier runs, oldest first. One holds the drawn playback of a saved run."""

    folders = [run_playback_dir("motor", "run-1"), *(runs / f"{field_artifacts.SOLVE_CACHE_DIR_PREFIX}earlier{n}" for n in range(8))]
    pictures = []
    for age, folder in enumerate(folders):
        picture = folder / "field_line_frames" / "frame_0000.json"
        picture.parent.mkdir(parents=True)
        picture.write_text("{}", encoding="utf-8")
        os.utime(folder, (1_700_000_000 + age, 1_700_000_000 + age))
        pictures.append(picture)
    return pictures


def _stored(runs) -> set[str]:
    return {path.name for path in runs.glob(f"{field_artifacts.SOLVE_CACHE_DIR_PREFIX}*")}


def _picture(frame) -> dict:
    """What a viewer draws: the picture itself, or the stored one it names."""

    if "field_frame_artifact" not in frame:
        return frame
    path = field_artifacts.resolve_solve_cache_artifact_id(frame["field_frame_artifact"]["artifact_id"])
    return field_artifacts.read_field_line_frame_artifact(path)["field_line_frame"]


@pytest.mark.parametrize(("sweep", "with_map"), [(True, False), (True, True), (False, True)], ids=["run", "run-with-map", "map-only"])
def test_a_run_stores_and_shows_its_pictures_and_the_ten_latest_runs_keep_theirs(runs, sweep, with_map) -> None:
    earlier = _earlier_runs(runs)
    shown = []

    def watch(position, total, torque=None, stage="", angle=None, a=None, b=None, c=None, frame=None, solver_detail=None):
        if stage == "torque_speed_map":
            shown.append("map")
        elif frame is not None:
            picture = _picture(frame)
            assert picture["angle_deg"] == angle and len(picture["element_b_mag_t"]) == len(picture["triangles"]) > 100
            shown.append(angle)

    result = solve_selected_analyses(solver.Magneto2DSolver(launch_surface=True), _config(with_map=with_map, sweep=sweep), on_progress=watch)

    angles = list(result.torque_waveform.electrical_angle_deg) if sweep else [0.0]
    live = shown[:shown.index("map")] if with_map else shown
    assert live and set(live) <= set(angles) and live == sorted(set(live)), "the live view shows the run while it is solved"
    assert set(shown[len(live):]) <= {"map"}, "and keeps it while the map is solved"
    frames = [frame if isinstance(frame, dict) else frame.model_dump(mode="json") for frame in result.field_line_frames]
    assert [_picture(frame)["angle_deg"] for frame in frames] == angles and len(frames) == (12 if sweep else 1)
    assert (result.torque_speed_analysis is not None) == with_map
    if with_map:
        assert result.torque_speed_analysis.status == "complete" and len(result.torque_speed_analysis.map.points) >= 4
    assert [picture.parent.parent.name for picture in earlier if not picture.is_file()] == []
    assert len(_stored(runs)) == solver.SOLVE_CACHE_KEEP_LATEST == len(earlier) + 1


@pytest.mark.parametrize(("gamma_deg", "rotor_loss"), [(0.0, True), (45.0, False)], ids=["rotor-and-magnet-loss", "without"])
def test_a_map_point_is_the_same_with_and_without_the_pictures(monkeypatch, runs, gamma_deg, rotor_loss) -> None:
    monkeypatch.setattr(rotor_loss_solver, "POSITIONS", 32)  # enough to compare two solves
    config = MotorConfig.model_validate(RAW)
    # The rotor loss needs the whole motor.
    symmetry = "full" if rotor_loss else "auto"
    config.solve_params = config.solve_params.model_copy(update={"mesher": "magnetomesh", "mesh_density": "coarse", "symmetry": symmetry})
    config.solve_options = SolveOptionsConfig(torque_speed_envelope=True, rotor_iron_loss=True)

    def point(run) -> dict:
        solver.clear_per_angle_gmsh_mesh_cache()
        result = run.solve(point_config(config, 20.0, gamma_deg, "preview", rotor_loss=rotor_loss))
        return point_from_result(20.0, gamma_deg, result).model_dump(mode="json")

    without = point(solver.Magneto2DSolver(launch_surface=True).numbers_only())
    assert not _stored(runs)
    with_pictures = point(solver.Magneto2DSolver(launch_surface=True))
    assert len(_stored(runs)) == 1
    assert without["status"] == "ok" and without["iron_loss_W"] > 0
    assert (without["rotor_iron_loss"] is not None) == rotor_loss
    if rotor_loss:
        assert without["rotor_iron_loss"]["rotor_iron_loss_W"] > 0 and without["rotor_iron_loss"]["magnets"]["magnet_loss_W"] > 0
        # The last digit of the magnet loss follows the order in which the rotor positions finish, in any two solves.
        magnets, expected = (data["rotor_iron_loss"].pop("magnets") for data in (without, with_pictures))
        assert magnets.pop("loss_by_magnet_W") == pytest.approx(expected.pop("loss_by_magnet_W"), rel=1e-12)
        # Not every pytest version takes a record with words in it, so only the numbers get a tolerance.
        assert magnets == {name: pytest.approx(value, rel=1e-12, abs=1e-12) if isinstance(value, float) else value
                           for name, value in expected.items()}
    assert without == with_pictures


def test_a_map_stopped_inside_a_point_leaves_no_folder_behind(monkeypatch, tmp_path, runs) -> None:
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setenv("TMPDIR", str(temporary))
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    earlier = _earlier_runs(runs)
    config = _config(with_map=True)
    run = solver.Magneto2DSolver(launch_surface=True)
    before, finished = [], []
    sample = solver._sample_loss_fields

    def stopped_in_the_second_point(*args, **kwargs):
        if finished:
            run.cancel_active_solve()
        return sample(*args, **kwargs)

    def watch(position, total, torque=None, stage="", *_args, **_kwargs):
        if stage == "torque_speed_map":
            finished.extend([position] if position else [])
            before[:] = before or [_stored(runs)]

    monkeypatch.setattr(solver, "_sample_loss_fields", stopped_in_the_second_point)
    with pytest.raises(SolveCancelledError):
        solve_selected_analyses(run, config, on_progress=watch)

    assert finished == [1]
    assert _stored(runs) == before[0] and len(before[0]) == len(earlier) + 1
    assert all(picture.is_file() for picture in earlier)
    assert list(temporary.iterdir()) == []
    store = MapStore(tmp_path / "data" / "performance_maps", map_scope_key(config, "preview"))
    assert store.load(0.0, 0.0) is not None, "the finished point is kept for the next try"
