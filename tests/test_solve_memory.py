"""A solve fits in the memory that is free, and says so when it does not."""

from __future__ import annotations

import copy
import gc
import os
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from functools import lru_cache
from threading import Event, Lock
from types import SimpleNamespace

import pytest

from backend import field_artifacts, solve_memory, solver
from backend.benchmark_suite import worker
from backend.client._solve import _solve_error
from backend.magneto2d_adapter import Magneto2DExecutionError, _summarize_process_failure
from backend.packed_mesh import PackedSolveMesh
from backend.public_routes import solve as solve_routes
from backend.solve_estimate import planned_work
from backend.solver_contract import SolveCancelledError
from tests.test_packed_mesh import SPM, config_from


def _config(density: str) -> SimpleNamespace:
    return SimpleNamespace(solve_params=SimpleNamespace(mesh_density=density))


@pytest.mark.parametrize(("memory_gb", "positions"), [(4, 1), (8, 1), (16, 3), (24, 4), (32, 6), (36, 7), (40, None), (128, None), (None, None)])
def test_a_very_fine_solve_takes_as_many_positions_as_the_memory_holds(memory_gb, positions) -> None:
    assert worker.positions_at_once(_config("very_fine"), memory_gb) == positions
    assert worker.positions_at_once(_config("fine"), memory_gb) is None
    assert worker.positions_at_once(SimpleNamespace(solve_params=None), memory_gb) is None


def test_this_computer_says_how_much_memory_it_has(monkeypatch) -> None:
    installed = solve_memory.installed_memory_gb()
    assert installed is not None and 1 < installed < 10_000
    monkeypatch.delenv(solve_memory.SOLVE_MEMORY_SETTING)
    free = solve_memory.free_memory_gb()
    assert free is not None and 0 < free <= installed


@pytest.mark.parametrize(("setting", "free_gb"), [("3.5", 3.5), ("0", None), ("0.25", 0.25)])
def test_the_memory_a_solve_may_use_can_be_set(monkeypatch, setting, free_gb) -> None:
    monkeypatch.setenv(solve_memory.SOLVE_MEMORY_SETTING, setting)
    assert solve_memory.free_memory_gb() == free_gb


@pytest.mark.parametrize("setting", ["", "lots", "-1", "nan", "inf"])
def test_a_setting_that_is_no_amount_is_ignored(monkeypatch, setting) -> None:
    monkeypatch.setenv(solve_memory.SOLVE_MEMORY_SETTING, setting)
    assert solve_memory.free_memory_gb() not in {None, 0.0}


@pytest.mark.parametrize(("files", "free_gb"), [
    # 7 of the 8 GB are used, and 5 of those are files the system drops when a program needs the room.
    ({"memory.max": 8, "memory.current": 7, "memory.stat": "anon 2147483648\ninactive_file 5368709120\nactive_file 0\n"}, 6),
    ({"memory.max": 8, "memory.current": 7, "memory.stat": "anon 7516192768\n"}, 1),
    ({"memory.max": 8, "memory.current": 7}, 1),
    ({"memory.max": 8, "memory.current": 1, "memory.stat": "inactive_file 5368709120\n"}, 8),
    ({"memory.max": 64, "memory.current": 7}, 20),
    ({"memory.max": "max\n", "memory.current": 7, "memory.stat": "inactive_file 0\n"}, 20),
    ({}, 20),
], ids=["full file cache", "cache not recorded", "no memory.stat", "more cache than used", "limit above the computer", "no limit", "no container"])
def test_a_containers_file_cache_counts_as_free(monkeypatch, tmp_path, files, free_gb) -> None:
    computer = tmp_path / "meminfo"
    computer.write_text(f"MemTotal: {32 * 1024**2} kB\nMemAvailable: {20 * 1024**2} kB\n", encoding="ascii")
    for name, value in files.items():
        (tmp_path / name).write_text(value if isinstance(value, str) else f"{value * 1024**3}\n", encoding="ascii")
    monkeypatch.setattr(solve_memory, "_LINUX_MEMORY", computer)
    monkeypatch.setattr(solve_memory, "_LINUX_CONTAINER", tmp_path)
    assert solve_memory._linux_free_gb() == pytest.approx(free_gb)


def _plan(free_gb, *, elements=140_000, positions=48, keep_meshes=True, kept_limit_bytes=None) -> solve_memory.SolvePlan:
    return solve_memory.solve_plan(
        elements=elements, positions=positions, workers=min(8, positions), keep_meshes=keep_meshes,
        free_gb=free_gb, kept_limit_bytes=kept_limit_bytes,
    )


def test_a_solve_takes_as_many_positions_as_the_free_memory_holds() -> None:
    limits = [_plan(free_gb).at_once for free_gb in (0.2, 1.5, 2, 3, 4)]
    assert limits == sorted(limits) and limits[0] == 1 and 1 < limits[-1] < 8
    assert _plan(64) == _plan(None) == solve_memory.SolvePlan(None, True)
    assert _plan(64, keep_meshes=False) == solve_memory.SolvePlan(None, False)
    # A finer mesh leaves room for fewer. A solve of few positions is not held up by what 48 would need.
    assert _plan(6, elements=620_000).at_once < _plan(6).at_once or _plan(6).at_once is None
    assert _plan(3, positions=2) == solve_memory.SolvePlan(None, True)


def test_the_meshes_of_turned_copies_count() -> None:
    few, many = (
        solve_memory.solve_plan(elements=600_000, positions=360, workers=8, keep_meshes=False, free_gb=16, meshes_each=each).at_once
        for each in (2, 13)
    )
    assert few > many >= 1
    elements = 400_000
    enough = next(gb / 10 for gb in range(1, 200) if solve_memory.one_position_fits(elements, gb / 10))
    assert not solve_memory.one_position_fits(elements, enough, 13)


@pytest.mark.parametrize(("mode", "meshes"), [("sinusoidal", 4), ("ideal_six_step_120", 6)])
def test_a_position_comes_with_the_meshes_of_its_copies(mode, meshes) -> None:
    """36 positions, 12 of them meshed: two copies each, which only six-step mode solves with and without current."""

    config = config_from(SPM, mesher="magnetomesh", rotor_step_deg=10.0, rotor_sweep_range_deg=360.0, excitation_mode=mode)
    config.solve_options.cogging_torque = False
    config.solve_options.torque_sweep = config.solve_options.back_emf = True
    assert solver._meshes_with_each_position(config, planned_work(config)) == pytest.approx(meshes)


def test_meshes_are_not_kept_when_memory_is_short_or_they_are_too_large() -> None:
    assert not _plan(3).keep_meshes
    assert not _plan(64, kept_limit_bytes=100 * 1024**2).keep_meshes
    assert _plan(64, kept_limit_bytes=100 * 1024**2).at_once is None


def test_kept_meshes_stay_below_their_limit_and_are_packed(monkeypatch) -> None:
    solver.clear_per_angle_gmsh_mesh_cache()
    mesh = {"mesh": {"nodes": [[0.5, 1.5]] * 50}}
    size = len(PackedSolveMesh.pack(mesh).text)
    monkeypatch.setattr(solve_memory, "kept_meshes_limit_bytes", lambda: 3 * size)
    try:
        for angle in range(5):
            solver._angle_mesh_cache_store("one design", angle, mesh)
        solver._angle_mesh_cache_store("another", 0, PackedSolveMesh.pack(mesh))
        kept = solver._PER_ANGLE_GMSH_MESH_CACHE
        assert list(kept) == [("one design", 3), ("one design", 4), ("another", 0)]
        assert all(isinstance(entry, PackedSolveMesh) and entry.unpack() == mesh for entry in kept.values())
        solver.clear_per_angle_gmsh_mesh_cache(except_scope="another")
        assert list(kept) == [("another", 0)]
        monkeypatch.setattr(solve_memory, "kept_meshes_limit_bytes", lambda: size - 1)
        solver._angle_mesh_cache_store("another", 1, mesh)
        assert not kept
    finally:
        solver.clear_per_angle_gmsh_mesh_cache()


def test_meshes_are_built_only_as_fast_as_they_are_solved() -> None:
    lock, solved, held, most = Lock(), Event(), 0, 0
    solves: dict[Future, int] = {}

    def build(job: int) -> int:
        nonlocal held, most
        with lock:
            held += 1
            most = max(most, held)
        return job

    def solve(job: int) -> None:
        nonlocal held
        solved.wait(0.01)
        with lock:
            held -= 1

    with ThreadPoolExecutor(4) as builders, ThreadPoolExecutor(1) as solvers:
        ready = []
        for job, mesh in solver._mesh_groups_as_solved(range(30), lambda job: builders.submit(build, job), solves, 2, None):
            assert mesh.result() == job
            ready.append(job)
            solves[solvers.submit(solve, job)] = job
    assert sorted(ready) == list(range(30))
    assert most <= 4, "two being built and two waiting for the solver"


def test_no_mesh_is_built_while_too_many_solved_positions_wait_for_their_picture() -> None:
    built, picture, undrawn = [], Future(), [2]

    def submit(job: int) -> Future:
        built.append(job)
        mesh: Future = Future()
        mesh.set_result(job)
        return mesh

    looks = []

    def look() -> None:
        looks.append(len(built))
        if len(looks) == 3:
            undrawn[0] = 1
            picture.set_result(None)

    groups = solver._mesh_groups_as_solved([1, 2], submit, [], 2, look, lambda: (undrawn[0], [picture]))
    assert sorted(job for job, _ in groups) == [1, 2]
    assert looks[:3] == [0, 0, 0], "a mesh was built although two positions waited to be drawn"


def test_waiting_for_the_solver_can_be_cancelled() -> None:
    def cancelled() -> None:
        raise SolveCancelledError("stop")

    groups = solver._mesh_groups_as_solved([1], lambda job: pytest.fail("no mesh after a cancel"), [Future()], 1, cancelled)
    with pytest.raises(SolveCancelledError):
        next(groups)


def _windows_error(code: int) -> OSError:
    error = OSError(22, "The paging file is too small for this operation to complete")
    error.winerror = code  # type: ignore[attr-defined]
    return error


def _caused_by(cause: BaseException) -> Exception:
    error = RuntimeError("The solve failed")
    error.__cause__ = cause
    return error


OUT_OF_MEMORY = [
    MemoryError(),
    OSError(12, "Cannot allocate memory"),
    _windows_error(1455),
    _windows_error(8),
    _caused_by(MemoryError()),
    # What a native solver that could not allocate leaves behind.
    Magneto2DExecutionError("magneto2d CLI failed: " + _summarize_process_failure(
        "progress 1/2\nmemory allocation of 50331648 bytes failed\n", "", 3221226505)),
    Magneto2DExecutionError("magneto2d CLI failed: " + _summarize_process_failure(
        "error: solver step\nmemory allocation of 64 bytes failed\n", "", -6)),
    Magneto2DExecutionError("magneto2d CLI failed: " + _summarize_process_failure("", "", 0xC000012D)),
    Magneto2DExecutionError("magneto2d CLI failed: " + _summarize_process_failure("", "", -9)),
]


@pytest.mark.parametrize("failure", OUT_OF_MEMORY, ids=[f"{type(e).__name__}-{i}" for i, e in enumerate(OUT_OF_MEMORY)])
def test_running_out_of_memory_has_its_own_answer(monkeypatch, failure) -> None:
    monkeypatch.setattr(solve_routes.crash_report, "record", lambda *args: pytest.fail("an ordinary answer, not a crash report"))
    answer = solve_routes._stream_error_payload(failure)
    assert answer["error_code"] == "OUT_OF_MEMORY"
    assert "memory" in answer["message"] and "mesh" in answer["suggestion"]
    client = _solve_error(failure).to_dict()
    assert {key: client[key] for key in answer} == answer


@pytest.mark.parametrize("failure", [
    RuntimeError("something else"), ValueError("The slot opening is too wide"), OSError(28, "No space left on device"),
    BrokenProcessPool("A process in the process pool was terminated abruptly"),
    Magneto2DExecutionError("magneto2d CLI failed: nonlinear solve failed to converge after 40 iterations"),
])
def test_other_failures_keep_their_answers(failure) -> None:
    assert not solve_memory.ran_out_of_memory(failure)
    assert solve_routes._stream_error_payload(failure)["error_code"] != "OUT_OF_MEMORY"


def test_a_cancelled_solve_is_not_reported_as_out_of_memory(monkeypatch) -> None:
    monkeypatch.setitem(solve_routes._ACTIVE_SOLVE, "cancelled", True)
    stopped = Magneto2DExecutionError("magneto2d CLI failed: " + _summarize_process_failure("", "", -9))
    assert solve_routes._stream_error_payload(stopped)["error_code"] == "SOLVER_CANCELLED"


def test_a_solve_cancelled_while_it_ran_out_of_memory_is_reported_as_cancelled() -> None:
    try:
        try:
            raise MemoryError
        except MemoryError:
            raise SolveCancelledError("Solve cancelled.")  # as the solver raises it
    except SolveCancelledError as exc:
        cancelled = exc
    assert isinstance(cancelled.__context__, MemoryError)
    assert _solve_error(cancelled).error_code == "SOLVER_CANCELLED"
    assert solve_routes._stream_error_payload(cancelled)["error_code"] == "SOLVER_CANCELLED"


def test_the_note_says_where_the_limit_came_from(monkeypatch) -> None:
    monkeypatch.delenv(solve_memory.SOLVE_MEMORY_SETTING)
    assert solve_memory.limited_note(3, 8, 2.04).startswith("Only 2.0 GB of memory was free, so coilEM solved 3 rotor positions at a time")
    monkeypatch.setenv(solve_memory.SOLVE_MEMORY_SETTING, "2.5")
    assert solve_memory.limited_note(3, 8, 2.5).startswith("COILEM_SOLVE_MEMORY_GB is 2.5, so coilEM solved 3 rotor positions at a time")


# -- Whole solves --------------------------------------------------------------------


def _small_solve(*, losses: bool = False, step_deg: float = 30.0, range_deg: float = 360.0):
    config = config_from(SPM, mesher="magnetomesh", rotor_step_deg=step_deg, rotor_sweep_range_deg=range_deg)
    for option in ("thd_analysis", "cogging_torque"):
        setattr(config.solve_options, option, False)
    config.solve_options.losses_efficiency = losses
    config.solve_options.torque_sweep = config.solve_options.back_emf = True
    return config


@pytest.fixture
def sweeps(monkeypatch):
    """The memory plan of every sweep a solve makes. The first ``fail`` of them end in that error."""

    state = SimpleNamespace(plans=[], fail=[], in_process=0)
    real, build = solver._solve_with_per_angle_producer_meshes, solver._GmshMeshProducer.build

    def sweep(*args, keep_meshes, max_positions, **kwargs):
        state.plans.append((max_positions, keep_meshes))
        if len(state.fail) >= len(state.plans):
            raise state.fail[len(state.plans) - 1]
        return real(*args, keep_meshes=keep_meshes, max_positions=max_positions, **kwargs)

    def counted(*args, **kwargs):
        state.in_process += 1
        return build(*args, **kwargs)

    monkeypatch.setattr(solver, "_solve_with_per_angle_producer_meshes", sweep)
    monkeypatch.setattr(solver._GmshMeshProducer, "build", staticmethod(counted))
    solver.clear_per_angle_gmsh_mesh_cache()
    yield state
    solver.clear_per_angle_gmsh_mesh_cache()


def _numbers(result) -> dict:
    data = result.model_dump(mode="json", exclude={"solve_metadata", "warnings"})
    data["summary"].pop("solve_time_s")
    return _without_file_names(data)


def _without_file_names(value):
    """A run that keeps its files names each by its own folder."""

    if isinstance(value, dict):
        return {key: _without_file_names(item) for key, item in value.items() if "artifact" not in key and "movie" not in key}
    return [_without_file_names(item) for item in value] if isinstance(value, list) else value


@pytest.fixture(scope="module")
def reference_numbers():
    """Only retain the numerical result. Each retry still starts with a fresh solver and empty caches."""
    @lru_cache(maxsize=3)
    def solve(*, losses=False, visual_outputs=False):
        result = solver.Magneto2DSolver(visual_outputs=visual_outputs).solve(_small_solve(losses=losses))
        return _numbers(result)

    return solve


def test_little_free_memory_changes_how_a_solve_runs_but_not_its_numbers(monkeypatch, sweeps) -> None:
    usual = solver.Magneto2DSolver(visual_outputs=False).solve(_small_solve())
    assert sweeps.plans == [(None, True)] and solver._PER_ANGLE_GMSH_MESH_CACHE
    assert not any("memory" in warning for warning in usual.warnings)
    monkeypatch.setenv(solve_memory.SOLVE_MEMORY_SETTING, "0.5")
    solver.clear_per_angle_gmsh_mesh_cache()
    tight = solver.Magneto2DSolver(visual_outputs=False).solve(_small_solve())
    assert sweeps.plans[1:] == [(1, False)] and not solver._PER_ANGLE_GMSH_MESH_CACHE
    assert not sweeps.in_process, "meshes built in this process take many times the memory"
    assert _numbers(tight) == _numbers(usual)
    assert "COILEM_SOLVE_MEMORY_GB is 0.5, so coilEM solved 1 rotor position at a time" in tight.warnings[-1]


@pytest.mark.parametrize("at_once", [None, 1])
def test_a_watched_solve_names_pictures_with_their_final_torque_and_gives_the_same_numbers(monkeypatch, tmp_path, sweeps, at_once) -> None:
    monkeypatch.setenv("COILEM_SOLVE_CACHE_ROOT", str(tmp_path / "solve_cache"))
    named = []

    def watch(position, total, torque=None, stage="", angle=None, a=None, b=None, c=None, frame=None, detail=None):
        if frame is None:
            return
        # What the page does with a name: read the picture while the solve runs.
        path = field_artifacts.resolve_solve_cache_artifact_id(frame["field_frame_artifact"]["artifact_id"])
        shown = field_artifacts.read_field_line_frame_artifact(path)["field_line_frame"]
        assert shown["angle_deg"] == angle == frame["angle_deg"]
        assert len(shown["element_b_mag_t"]) == len(shown["triangles"]) > 100
        named.append((angle, torque, detail))

    watched = solver.Magneto2DSolver(max_positions=at_once).solve(_small_solve(range_deg=150.0), on_progress=watch)
    solver.clear_per_angle_gmsh_mesh_cache()
    unwatched = solver.Magneto2DSolver(max_positions=at_once).solve(_small_solve(range_deg=150.0))
    assert _numbers(watched) == _numbers(unwatched)

    waveform = watched.torque_waveform
    final = dict(zip(waveform.electrical_angle_deg, waveform.torque_Nm, strict=True))
    assert named and all(torque is None for _, torque, _ in named), "a picture is no second sample of the torque curve"
    assert [detail["field_torque_Nm"] for _, _, detail in named] == pytest.approx([final[angle] for angle, _, _ in named], abs=0)
    assert [angle for angle, _, _ in named] == sorted({angle for angle, _, _ in named}), "the view turns one way"
    assert {detail["field_positions"] for _, _, detail in named} == {len(final)}
    assert not list(tmp_path.rglob(field_artifacts.FIRST_FIELD_FRAME_NAME))


@pytest.fixture(scope="module")
def field_sweep():
    """The worker limit varies, but all five rotor-loss requests use the same field solution."""
    # Cache below the memory planner. Each limit must reach the actual rotor worker selection.
    real_sweep = solver._solve_with_per_angle_producer_meshes
    reports = {}

    def once(config, *args, **kwargs):
        key = config.model_dump_json(), kwargs["clockwise_positive"]
        if key not in reports:
            reports[key] = real_sweep(config, *args, **kwargs)
        return copy.deepcopy(reports[key])

    return once


@pytest.mark.parametrize(("at_once", "workers"), [(None, 4), (8, 4), (6, 3), (3, 1), (1, 1)])
def test_the_rotor_loss_turn_takes_half_as_many_positions(monkeypatch, field_sweep, at_once, workers) -> None:
    config = _small_solve(losses=True)
    config.solve_options.rotor_iron_loss = True
    config.solve_params.magneto2d_workers = None
    asked = []

    class Asked(Exception):
        pass

    def compute(*args, workers, **kwargs):
        asked.append(workers)
        raise Asked

    monkeypatch.setattr(solver, "_solve_with_per_angle_producer_meshes", field_sweep)
    monkeypatch.setattr("backend.rotor_loss_solver.compute_or_cached", compute)
    with pytest.raises(Asked):
        solver.Magneto2DSolver(visual_outputs=False, max_positions=at_once).solve(config)
    assert asked == [workers]


def test_a_solve_with_its_own_limit_keeps_it(monkeypatch, sweeps) -> None:
    monkeypatch.setenv(solve_memory.SOLVE_MEMORY_SETTING, "0.5")
    result = solver.Magneto2DSolver(visual_outputs=False, max_positions=2).solve(_small_solve(range_deg=150.0))
    assert sweeps.plans == [(2, True)] and not any("memory" in warning for warning in result.warnings)


@pytest.mark.parametrize(("failure", "note"), [
    (MemoryError(), solve_memory.REPEATED_NOTE),
    (BrokenProcessPool("terminated abruptly"), solve_memory.WORKER_RETRY_NOTE),
    (OUT_OF_MEMORY[5], solve_memory.REPEATED_NOTE),
], ids=["python", "worker", "native"])
def test_retry_reports_only_the_known_cause(sweeps, failure, note, reference_numbers, capsys) -> None:
    usual = reference_numbers()
    solver.clear_per_angle_gmsh_mesh_cache()
    sweeps.plans.clear()
    sweeps.fail.append(failure)
    again = solver.Magneto2DSolver(visual_outputs=False).solve(_small_solve())
    assert sweeps.plans == [(None, True), (1, False)]
    assert _numbers(again) == usual
    assert again.warnings[-1] == note
    assert f"magneto2d: {note}" in capsys.readouterr().err
    if isinstance(failure, BrokenProcessPool):
        assert "memory" not in note.lower()
        assert "stopped" in note and "repeated" in note
    else:
        assert "ran out of memory" in note


def _limited_solve(step_deg: float):
    return solver.Magneto2DSolver(visual_outputs=False, keep_meshes=False, max_positions=1).solve(_small_solve(step_deg=step_deg))


def test_a_limited_solve_lets_go_of_the_meshes_of_solved_positions(monkeypatch) -> None:
    """Every position of this motor stands for two more, one and two slots on. Their turned meshes go when it is solved."""

    held, copies, groups = [], [], solver._mesh_groups_as_solved

    def counted(*args):
        for group in groups(*args):
            held.append(sum(type(item) is PackedSolveMesh for item in gc.get_objects()))
            # Newer Python versions also list plain tables of names, whose "job" is a text.
            entries = [item for item in gc.get_objects() if type(item) is dict and "n_slots" in item
                       and item.get("artifact") is not None and type(item.get("job")) is dict]
            copies.append({entry["job"]["angle_elec_deg"] for entry in entries})
            yield group

    monkeypatch.setattr(solver, "_mesh_groups_as_solved", counted)
    _limited_solve(20.0)
    assert len(held) == 6, "18 positions, a third of them meshed"
    # The next mesh is built when the last one is solved, and by then that position and its copies are taken in.
    assert not any(copies), f"copies of solved positions waited: {copies}"
    assert max(held) <= 8, f"two positions with four meshes each, not the meshes of all: {held}"


def test_a_copy_whose_report_cannot_be_made_is_solved_with_its_own_mesh(monkeypatch) -> None:
    solved, real_report = [], solver.run_magneto2d_report

    def report(*args, **kwargs):
        solved.append(kwargs["rotor_angle_deg"])
        return real_report(*args, **kwargs)

    def no_copy(*args, **kwargs):
        raise ValueError("no copy")

    monkeypatch.setattr(solver, "run_magneto2d_report", report)
    monkeypatch.setattr(solver, "derive_congruent_solve_report", no_copy)
    _limited_solve(30.0)
    assert len(solved) == 24 and len(set(solved)) == 12, "12 positions, each solved with and without current"


def _worker_that_dies(*args, **kwargs):
    os._exit(1)


@pytest.mark.parametrize(("place", "visual_outputs"), [("solve", True), ("solve", False), ("worker", True)])
def test_memory_that_runs_out_during_a_sweep_leaves_nothing_behind(
    monkeypatch, sweeps, place, visual_outputs, reference_numbers,
) -> None:
    """The first sweep has built meshes, solved positions and, in the app, written files when it fails."""

    usual = reference_numbers(losses=True, visual_outputs=visual_outputs)
    solver.clear_per_angle_gmsh_mesh_cache()
    sweeps.plans.clear()
    real_report, real_worker = solver.run_magneto2d_report, solver._prepare_packed_mesh_group_in_subprocess
    lock, solved = Lock(), []

    def report(*args, **kwargs):
        with lock:
            solved.append(len(sweeps.plans))
            failing = len(solved) == 5
        if failing:
            raise MemoryError
        return real_report(*args, **kwargs)

    if place == "solve":
        monkeypatch.setattr(solver, "run_magneto2d_report", report)
    else:
        monkeypatch.setattr(solver, "_prepare_packed_mesh_group_in_subprocess", _worker_that_dies)
        clear = solver.clear_per_angle_gmsh_mesh_cache

        def clear_and_mend(**kwargs):
            monkeypatch.setattr(solver, "_prepare_packed_mesh_group_in_subprocess", real_worker)
            clear(**kwargs)

        monkeypatch.setattr(solver, "clear_per_angle_gmsh_mesh_cache", clear_and_mend)
    again = solver.Magneto2DSolver(visual_outputs=visual_outputs).solve(_small_solve(losses=True))
    assert sweeps.plans == [(None, True), (1, False)]
    assert place == "worker" or {1, 2} == set(solved)
    assert _numbers(again) == usual
    expected = solve_memory.WORKER_RETRY_NOTE if place == "worker" else solve_memory.REPEATED_NOTE
    assert again.warnings[-1] == expected


@pytest.mark.parametrize(("first", "second", "raised", "code"), [
    (MemoryError(), MemoryError(), MemoryError, "OUT_OF_MEMORY"),
    (RuntimeError("something else"), None, RuntimeError, "SOLVE_FAILED"),
    (BrokenProcessPool("lost"), BrokenProcessPool("lost"), BrokenProcessPool, "SOLVE_FAILED"),
])
def test_a_solve_is_repeated_once_and_only_for_memory(sweeps, first, second, raised, code) -> None:
    sweeps.fail += [failure for failure in (first, second) if failure is not None]
    with pytest.raises(raised) as caught:
        solver.Magneto2DSolver(visual_outputs=False).solve(_small_solve())
    assert len(sweeps.plans) == (2 if second is not None else 1)
    assert solve_routes._stream_error_payload(caught.value)["error_code"] == code


def test_a_worker_lost_without_room_for_one_position_is_out_of_memory(monkeypatch, sweeps) -> None:
    monkeypatch.setenv(solve_memory.SOLVE_MEMORY_SETTING, "0.2")
    sweeps.fail.append(BrokenProcessPool("lost"))
    with pytest.raises(MemoryError) as caught:
        solver.Magneto2DSolver(visual_outputs=False).solve(_small_solve())
    assert sweeps.plans == [(1, False)], "the smallest solve is not repeated"
    assert solve_routes._stream_error_payload(caught.value)["error_code"] == "OUT_OF_MEMORY"


def test_a_cancelled_solve_is_not_repeated(sweeps) -> None:
    instance = solver.Magneto2DSolver(visual_outputs=False)

    class FailsWhileCancelled(MemoryError):
        def __init__(self) -> None:
            instance._cancelled.set()

    sweeps.fail.append(FailsWhileCancelled)
    with pytest.raises(SolveCancelledError):
        instance.solve(_small_solve())
    assert len(sweeps.plans) == 1
