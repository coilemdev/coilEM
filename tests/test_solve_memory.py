"""Very fine benchmark solves fit in the computer's memory."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from threading import Event, Lock
from types import SimpleNamespace

import pytest

from backend import solver
from backend.benchmark_suite import worker
from backend.solver_contract import SolveCancelledError


def _config(density: str) -> SimpleNamespace:
    return SimpleNamespace(solve_params=SimpleNamespace(mesh_density=density))


@pytest.mark.parametrize(("memory_gb", "positions"), [(4, 1), (8, 1), (16, 3), (24, 4), (32, 6), (36, 7), (40, None), (128, None), (None, None)])
def test_a_very_fine_solve_takes_as_many_positions_as_the_memory_holds(memory_gb, positions) -> None:
    assert worker.positions_at_once(_config("very_fine"), memory_gb) == positions
    assert worker.positions_at_once(_config("fine"), memory_gb) is None
    assert worker.positions_at_once(SimpleNamespace(solve_params=None), memory_gb) is None


def test_this_computer_says_how_much_memory_it_has() -> None:
    assert 1 < worker.installed_memory_gb() < 10_000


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


def test_waiting_for_the_solver_can_be_cancelled() -> None:
    def cancelled() -> None:
        raise SolveCancelledError("stop")

    groups = solver._mesh_groups_as_solved([1], lambda job: pytest.fail("no mesh after a cancel"), [Future()], 1, cancelled)
    with pytest.raises(SolveCancelledError):
        next(groups)
