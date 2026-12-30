"""Spawn-safe solver workers with cooperative cancellation of queued tasks."""

from __future__ import annotations

import os
import signal
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import FIRST_COMPLETED, Executor, Future, ProcessPoolExecutor, ThreadPoolExecutor, wait
from contextlib import contextmanager
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from backend.solver_contract import SolveCancelledError


class _CancellationFlag:
    """A monotonic marker whose directory lives until the pool has shut down.

    Workers receive only its path. In particular, cancellation checks need
    no multiprocessing condition or inherited Windows semaphore handles (#234).
    """

    def __init__(self, path: str) -> None:
        self.path = Path(path)

    def set(self) -> None:
        self.path.touch(exist_ok=True)

    def is_set(self) -> bool:
        return self.path.is_file()


_worker_cancelled: _CancellationFlag | None = None

# Live solver process pools and their cooperative-cancellation flags. A user's
# cancellation lets running tasks finish; application exit stops their workers,
# because the interpreter otherwise waits for those tasks before it exits (#55).
_LIVE_POOLS: dict[ProcessPoolExecutor, _CancellationFlag | None] = {}
_LIVE_POOLS_LOCK = threading.Lock()
# Set, under the lock, once application exit has begun: later pools are refused.
_EXITING = threading.Event()


@contextmanager
def tracked_process_pool(pool: Executor, cancelled: _CancellationFlag | None = None) -> Iterator[Executor]:
    """Register a process pool so application exit can stop its workers.

    Once exit has begun the pool is refused instead, like a native solve, so a
    pool created after ``terminate_process_pools`` cannot outlive it.
    """

    if not isinstance(pool, ProcessPoolExecutor):
        yield pool
        return
    with _LIVE_POOLS_LOCK:
        refused = _EXITING.is_set()
        if not refused:
            _LIVE_POOLS[pool] = cancelled
    if refused:
        pool.shutdown(wait=False, cancel_futures=True)
        raise SolveCancelledError("coilEM is stopping; no new solver workers are started.")
    try:
        yield pool
    finally:
        with _LIVE_POOLS_LOCK:
            _LIVE_POOLS.pop(pool, None)


def terminate_process_pools() -> None:
    """Stop every solver process pool's workers and refuse new pools, for application exit.

    Pending futures then fail with ``BrokenProcessPool``, so a solver or
    playback build waiting on them unwinds at once instead of after its
    running tasks, such as Gmsh meshes on Windows, finish.
    """

    with _LIVE_POOLS_LOCK:
        _EXITING.set()
        pools = list(_LIVE_POOLS)
    # Forced exit does not wait for workers to finish their current task.
    for pool in pools:
        _stop_pool_workers(pool)


def _stop_pool_workers(pool: ProcessPoolExecutor) -> None:
    # submit() starts workers into this dict under the pool's shutdown lock.
    # Shutting down first refuses later submissions, so the dict then holds
    # every worker the pool will ever have, even ones a submission in flight
    # just started; shutdown() drops the pool's own references to it and to
    # the result queue.
    processes = getattr(pool, "_processes", None)
    results = getattr(pool, "_result_queue", None)
    try:
        pool.shutdown(wait=False, cancel_futures=True)
    except Exception:  # noqa: BLE001 - still stop the workers
        pass
    if processes is None:
        kill = getattr(pool, "kill_workers", None)  # Python 3.14+, if the layout changes
        if callable(kill):
            try:
                kill()
            except Exception:  # noqa: BLE001 - best effort at exit
                pass
        return
    for process in list(processes.values()):
        try:
            process.kill()
        except Exception:  # noqa: BLE001 - best effort at exit
            pass
    # A worker killed while sending its result, such as a large mesh, leaves
    # part of a message in the result pipe. The pool's manager thread then
    # waits in recv() for the rest while any process holds the pipe's write
    # end, and interpreter exit joins that thread. Once the workers are gone,
    # only this process does: closing it ends the read, and the manager
    # thread winds the pool down as broken.
    writer = getattr(results, "_writer", None)
    if writer is not None:
        try:
            writer.close()
        except Exception:  # noqa: BLE001 - best effort at exit
            pass


# A setting that keeps a worker process small, by platform. It is read once, as the process starts or first imports
# NumPy, so an initializer comes too late for it.
_SMALL_WORKER_SETTINGS = {
    # macOS otherwise keeps the large blocks a process has freed, so every mesh a worker sent still counts against
    # the computer's memory.
    "darwin": ("MallocLargeCache", "0"),
    # NumPy's OpenBLAS otherwise takes memory for every processor thread in each worker, before it has any work.
    # Workers run side by side, and meshing and drawing have no use for more than one.
    "win32": ("OPENBLAS_NUM_THREADS", "1"),
}


def keep_new_workers_small() -> None:
    """Call before a process pool starts its workers. A value the user has set stays."""
    setting = _SMALL_WORKER_SETTINGS.get(sys.platform)
    if setting is not None:
        os.environ.setdefault(*setting)


def coilem_settings() -> dict[str, str]:
    """This process's ``COILEM_*`` environment, for ``initialize_pool_worker``."""
    return {name: value for name, value in os.environ.items() if name.startswith("COILEM_")}


def initialize_pool_worker(settings: Mapping[str, str]) -> None:
    """Give a new worker its parent's settings, and on Windows leave console signals to the parent.

    Workers do not always inherit the settings: Linux starts them from a fork
    server by default from Python 3.14, and that server keeps the environment
    it was started with, so a ``COILEM_*`` value set later never reached them.
    """
    for name in coilem_settings().keys() - settings.keys():
        del os.environ[name]
    os.environ.update(settings)
    if os.name == "nt":
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGBREAK, signal.SIG_IGN)


def _initialize_worker(cancelled_path: str, settings: Mapping[str, str]) -> None:
    global _worker_cancelled
    initialize_pool_worker(settings)
    _worker_cancelled = _CancellationFlag(cancelled_path)


def check_process_worker_cancelled() -> None:
    if _worker_cancelled is not None and _worker_cancelled.is_set():
        raise SolveCancelledError("Solve cancelled before returning a worker result.")


@contextmanager
def cancellable_process_pool(workers: int, *, start_method: str | None = None) -> Iterator[ProcessPoolExecutor]:
    # Windows workers start from the backend's executor thread using spawn.
    # Keep the existing process-start default on other platforms.
    # Overlapped field work explicitly uses spawn: it starts while native
    # launch threads are active, so POSIX workers must not inherit their locks.
    context = get_context(start_method if start_method is not None else ("spawn" if os.name == "nt" else None))
    keep_new_workers_small()
    # A fresh private directory isolates overlapping pools and later solves.
    # Keep it through shutdown, including when cancellation or submission fails:
    # workers starting late must still see the same cancellation state.
    with TemporaryDirectory(prefix="coilem-pool-") as directory:
        cancelled = _CancellationFlag(str(Path(directory) / "cancelled"))
        pool = ProcessPoolExecutor(
            max_workers=workers,
            mp_context=context,
            initializer=_initialize_worker,
            initargs=(str(cancelled.path), coilem_settings()),
        )
        # Registered until shutdown returns: application exit usually finds the
        # solver already waiting there for running tasks after its cancellation.
        with tracked_process_pool(pool, cancelled):
            try:
                yield pool
            except BaseException:
                # Serialize publication with exit's latch; forced exit kills
                # workers instead. Join even if publishing the marker fails.
                try:
                    with _LIVE_POOLS_LOCK:
                        if not _EXITING.is_set():
                            cancelled.set()
                finally:
                    pool.shutdown(wait=True, cancel_futures=True)
                raise
            else:
                pool.shutdown(wait=True)


@contextmanager
def cancellable_thread_pool(workers: int, stopped: threading.Event) -> Iterator[ThreadPoolExecutor]:
    """A thread pool that drops its queue when the solve using it fails or is cancelled.

    A plain ``with ThreadPoolExecutor()`` first works through everything queued.
    ``stopped`` is set too, for tasks to check between their steps.
    """

    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        yield pool
    except BaseException:
        stopped.set()
        pool.shutdown(wait=True, cancel_futures=True)
        raise
    else:
        pool.shutdown(wait=True)


def completed_process_futures(
    futures: dict[Future[Any], Any],
    check_cancelled: Callable[[], None] | None,
) -> Iterator[Future[Any]]:
    pending = set(futures)
    while pending:
        if check_cancelled is not None:
            check_cancelled()
        completed, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
        for future in completed:
            if check_cancelled is not None:
                check_cancelled()
            yield future
