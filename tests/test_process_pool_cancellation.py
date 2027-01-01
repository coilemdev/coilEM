"""Cancellation stays valid for late spawned workers and overlapping pools (#234)."""

from __future__ import annotations

import gc
import os
import subprocess
import sys
import threading
import time
from contextlib import ExitStack
from multiprocessing import get_all_start_methods, get_context
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import public_field_playback as playback
from backend import solver
from backend.solver import _process_pool
from backend.solver_contract import SolveCancelledError

pytestmark = pytest.mark.pr


def _live_solver_pools() -> list:
    """Only solver pools carry a cancellation flag. An earlier test's playback, built in the background, may still run."""
    return [pool for pool, flag in list(_process_pool._LIVE_POOLS.items()) if flag is not None]


@pytest.mark.skipif(os.name != "nt", reason="Windows console process groups")
@pytest.mark.parametrize("pool_kind", ["solver", "playback"])
def test_console_break_is_handled_by_the_parent(pool_kind, monkeypatch):
    # Start a separate group so the real Ctrl+Break cannot interrupt pytest.
    monkeypatch.delenv("COILEM_MAGNETO2D_ALLOW_PY_PROCESS_POOL", raising=False)
    monkeypatch.delenv("COILEM_MAGNETO2D_ALLOW_PLAYBACK_PROCESS_POOL", raising=False)
    script = """
import os, signal, sys, threading, time
from backend.public_field_playback import _playback_executor, _PLAYBACK_PROCESS_MIN_FRAMES
from backend.solver._process_pool import cancellable_process_pool

received = threading.Event()
signal.signal(signal.SIGBREAK, lambda *_: received.set())
group = int(input())
pool = cancellable_process_pool(1) if sys.argv[1] == 'solver' else _playback_executor(_PLAYBACK_PROCESS_MIN_FRAMES)
with pool as executor:
    worker = executor.submit(os.getpid).result(timeout=20)
    assert worker != os.getpid()
    os.kill(group, signal.CTRL_BREAK_EVENT)
    deadline = time.monotonic() + 5
    while not received.is_set() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert received.is_set(), 'parent never received Ctrl+Break'
    assert executor.submit(signal.getsignal, signal.SIGBREAK).result(timeout=5) == signal.SIG_IGN
"""
    with subprocess.Popen(
        [sys.executable, "-c", script, pool_kind],
        cwd=Path(__file__).resolve().parents[1],
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as process:
        try:
            _, error = process.communicate(str(process.pid), timeout=45)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise
    assert process.returncode == 0, error


def _probe_cancellation(started: str, release: str) -> tuple[int, bool]:
    Path(started).touch()
    deadline = time.monotonic() + 20
    while not Path(release).exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("test worker was not released")
        time.sleep(0.01)
    try:
        _process_pool.check_process_worker_cancelled()
    except SolveCancelledError:
        return os.getpid(), True
    return os.getpid(), False


def _wait_for(paths: list[Path]) -> None:
    deadline = time.monotonic() + 20
    while not all(path.is_file() for path in paths):
        assert time.monotonic() < deadline, "spawned workers did not start"
        time.sleep(0.01)


def test_cancellation_is_visible_to_a_worker_started_after_the_signal(tmp_path):
    release = tmp_path / "release"
    started = [tmp_path / f"started-{index}" for index in range(2)]
    with _process_pool.cancellable_process_pool(2, start_method="spawn") as pool:
        try:
            first = pool.submit(_probe_cancellation, str(started[0]), str(release))
            _wait_for(started[:1])
            flag = _process_pool._LIVE_POOLS[pool]
            directory = flag.path.parent
            flag.set()
            gc.collect()
            # The first worker is still busy, so this starts a second worker
            # after cancellation, rather than reusing an idle process.
            second = pool.submit(_probe_cancellation, str(started[1]), str(release))
            _wait_for(started)
            release.touch()
            results = [future.result(timeout=20) for future in (first, second)]
            workers = list(pool._processes.values())
            assert len({pid for pid, _ in results}) == 2
            assert all(cancelled for _, cancelled in results)
            assert directory.is_dir()
        finally:
            release.touch()
    assert all(not worker.is_alive() for worker in workers)
    assert not directory.exists()


def test_overlapping_spawned_pools_keep_cancellation_separate(tmp_path):
    release = tmp_path / "release"
    workers = []
    with ExitStack() as stack:
        stack.callback(release.touch)
        pools = [stack.enter_context(_process_pool.cancellable_process_pool(2, start_method="spawn"))
                 for _ in range(3)]
        futures = [[] for _ in pools]
        started = []
        try:
            # Leave one busy worker in each pool, then start their remaining
            # workers while all three pools and their signals remain live.
            for wave in range(2):
                for index, pool in enumerate(pools):
                    marker = tmp_path / f"started-{index}-{wave}"
                    started.append(marker)
                    futures[index].append(pool.submit(_probe_cancellation, str(marker), str(release)))
                _wait_for(started)
                gc.collect()
            flags = [_process_pool._LIVE_POOLS[pool] for pool in pools]
            assert len({flag.path for flag in flags}) == 3
            # Only a string is transferred to the initializer: no Event's
            # lock, condition or semaphore handle needs duplication.
            assert all(pool._initargs[0] == str(flag.path) for pool, flag in zip(pools, flags, strict=True))
            flags[0].set()
            release.touch()
            results = [[future.result(timeout=20) for future in group] for group in futures]
            assert all(cancelled for _, cancelled in results[0])
            assert not any(cancelled for group in results[1:] for _, cancelled in group)
            assert len({pid for group in results for pid, _ in group}) == 6
            workers = [worker for pool in pools for worker in pool._processes.values()]
        finally:
            release.touch()
    assert all(not worker.is_alive() for worker in workers)
    assert all(not flag.path.parent.exists() for flag in flags)


@pytest.mark.parametrize("outcome", ["normal", "cancelled", "refused"])
def test_marker_directory_is_cleaned_on_every_exit(monkeypatch, outcome):
    directories = []
    original = _process_pool.TemporaryDirectory

    def temporary_directory(**kwargs):
        directory = original(**kwargs)
        directories.append(Path(directory.name))
        return directory

    monkeypatch.setattr(_process_pool, "TemporaryDirectory", temporary_directory)
    latch = threading.Event()
    monkeypatch.setattr(_process_pool, "_EXITING", latch)
    if outcome == "refused":
        latch.set()

    def use_pool():
        with _process_pool.cancellable_process_pool(1, start_method="spawn"):
            if outcome == "cancelled":
                raise SolveCancelledError("cancel before submission")

    if outcome == "normal":
        use_pool()
    else:
        with pytest.raises(SolveCancelledError):
            use_pool()
    assert len(directories) == 1 and not directories[0].exists()
    assert not _live_solver_pools()


def test_a_playback_still_being_built_is_not_a_left_over_solver_pool(monkeypatch):
    with _process_pool.tracked_process_pool(playback._playback_executor(playback._PLAYBACK_PROCESS_MIN_FRAMES)) as executor, executor:
        assert executor in _process_pool._LIVE_POOLS
        test_marker_directory_is_cleaned_on_every_exit(monkeypatch, "normal")


def test_pool_does_not_create_a_multiprocessing_event(monkeypatch):
    context = get_context("spawn")

    def event(*args, **kwargs):
        raise AssertionError("cancellation must not create an inherited Event")

    monkeypatch.setattr(context, "Event", event)
    with _process_pool.cancellable_process_pool(1, start_method="spawn") as pool:
        assert pool.submit(abs, -3).result(timeout=20) == 3


@pytest.mark.parametrize("pool_kind", ["solver", "playback"])
def test_workers_use_the_settings_in_force_when_their_pool_opens(monkeypatch, pool_kind):
    """A fork server, the Linux default from Python 3.14, keeps the environment it was started with."""
    context = get_context("forkserver" if "forkserver" in get_all_start_methods() else "spawn")
    monkeypatch.setattr(solver, "_playback_process_pool_enabled", lambda: True)
    for module in (_process_pool, playback):
        monkeypatch.setattr(module, "get_context", lambda method=None: context)

    def settings_in_worker() -> list[str | None]:
        pool = (
            _process_pool.cancellable_process_pool(1) if pool_kind == "solver"
            else playback._playback_executor(playback._PLAYBACK_PROCESS_MIN_FRAMES)
        )
        with pool as executor:
            names = ("COILEM_TEST_CHANGED", "COILEM_TEST_REMOVED", "COILEM_TEST_ADDED")
            return [executor.submit(os.getenv, name).result(timeout=60) for name in names]

    monkeypatch.setenv("COILEM_TEST_CHANGED", "before")
    monkeypatch.setenv("COILEM_TEST_REMOVED", "before")
    assert settings_in_worker() == ["before", "before", None]
    monkeypatch.setenv("COILEM_TEST_CHANGED", "after")
    monkeypatch.delenv("COILEM_TEST_REMOVED")
    monkeypatch.setenv("COILEM_TEST_ADDED", "after")
    assert settings_in_worker() == ["after", None, "after"]


@pytest.mark.skipif(sys.platform not in _process_pool._SMALL_WORKER_SETTINGS, reason="no setting on this platform")
@pytest.mark.parametrize("pool_kind", ["solver", "playback"])
def test_workers_start_with_the_setting_that_keeps_them_small(monkeypatch, pool_kind):
    """NumPy and the system read it as a worker starts, so the pool's initializer would be too late."""
    name, value = _process_pool._SMALL_WORKER_SETTINGS[sys.platform]
    monkeypatch.setattr(solver, "_playback_process_pool_enabled", lambda: True)

    def setting_at_start() -> str:
        pool = (
            _process_pool.cancellable_process_pool(1) if pool_kind == "solver"
            else playback._playback_executor(playback._PLAYBACK_PROCESS_MIN_FRAMES)
        )
        with pool as executor:
            return executor.submit(os.getenv, name).result(timeout=60)

    monkeypatch.setenv(name, "2")
    assert setting_at_start() == "2"
    monkeypatch.delenv(name)
    assert setting_at_start() == value


@pytest.mark.parametrize(("platform", "changed"), [
    ("win32", {"OPENBLAS_NUM_THREADS": "1"}), ("darwin", {"MallocLargeCache": "0"}), ("linux", {}),
])
def test_only_the_setting_a_platform_needs_is_made(monkeypatch, platform, changed):
    environment: dict[str, str] = {}
    monkeypatch.setattr(_process_pool, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(_process_pool, "os", SimpleNamespace(environ=environment))
    _process_pool.keep_new_workers_small()
    assert environment == changed


def test_marker_write_failure_still_joins_and_unregisters_workers(monkeypatch):
    def fail_to_set():
        raise OSError("synthetic marker write failure")

    with pytest.raises(OSError, match="synthetic marker write failure"):
        with _process_pool.cancellable_process_pool(1, start_method="spawn") as pool:
            assert pool.submit(abs, -3).result(timeout=20) == 3
            flag = _process_pool._LIVE_POOLS[pool]
            workers = list(pool._processes.values())
            monkeypatch.setattr(flag, "set", fail_to_set)
            raise SolveCancelledError("cancelled by the user")
    assert not _live_solver_pools()
    assert not flag.path.parent.exists()
    assert all(not worker.is_alive() for worker in workers)


def test_a_failed_solve_drops_the_mesh_threads_queue():
    """A plain thread pool works through its queue first, so Cancel would wait for every queued mesh."""
    stopped, started, ran = threading.Event(), threading.Event(), []

    def mesh(index: int) -> None:
        ran.append(index)
        started.set()
        assert stopped.wait(timeout=20), "a running task is told that its solve is over"

    with pytest.raises(SolveCancelledError):
        with _process_pool.cancellable_thread_pool(1, stopped) as pool:
            futures = [pool.submit(mesh, index) for index in range(20)]
            assert started.wait(timeout=20)
            raise SolveCancelledError("cancelled")
    assert ran == [0]
    assert all(future.cancelled() for future in futures[1:])


def test_mesh_threads_finish_their_queue_after_a_good_solve():
    stopped = threading.Event()
    with _process_pool.cancellable_thread_pool(2, stopped) as pool:
        futures = [pool.submit(pow, 2, index) for index in range(8)]
    assert [future.result() for future in futures] == [2**index for index in range(8)]
    assert not stopped.is_set()
