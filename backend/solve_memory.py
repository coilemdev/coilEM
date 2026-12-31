"""Fit a solve into the memory this computer has free, and recognise a solve that ran out of it.

A solve works on up to eight rotor positions at once. Each needs a worker
process that meshes it or draws its field and a native solver process, and a
fine mesh makes both large. Fewer positions at once need less memory and more
time; the numbers a solve gives are the same.
"""

from __future__ import annotations

import errno
import math
import os
import sys
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from pathlib import Path

#: The memory a solve may use, in GB, instead of what is free now. 0 sets no limit.
SOLVE_MEMORY_SETTING = "COILEM_SOLVE_MEMORY_GB"

OUT_OF_MEMORY_CODE = "OUT_OF_MEMORY"
OUT_OF_MEMORY_MESSAGE = "This computer did not have enough free memory to complete the solve."
OUT_OF_MEMORY_SUGGESTION = (
    "Close other programs, choose a coarser mesh or solve fewer rotor positions, then try again."
)

# What a solve needs, from whole solves of 50,000 to 466,000 elements.
_BASE_GB = 0.4  # the solving process before it holds any mesh
_POSITION_GB_PER_ELEMENT = 2.9e-6  # one position's worker process and native solver
_MESH_GB_PER_ELEMENT = 0.14e-6  # one mesh, held as the text its solver reads
_SPARE_GB = 0.5  # left for everything else on the computer
#: The share of the computer's memory that meshes kept for a later solve may take.
_KEPT_MESHES_SHARE = 0.2


@dataclass(frozen=True)
class SolvePlan:
    """How a solve uses memory. ``at_once`` is None when it needs no limit."""

    at_once: int | None
    keep_meshes: bool


def installed_memory_gb() -> float | None:
    """This computer's memory, or None when the system does not say."""

    try:
        if sys.platform == "win32":
            import ctypes

            kilobytes = ctypes.c_ulonglong()
            known = ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kilobytes))
            return kilobytes.value / 1024**2 if known else None
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024**3
    except (AttributeError, OSError, ValueError):
        return None


def _windows_free_gb() -> float | None:
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            *((name, ctypes.c_ulonglong) for name in (
                "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual",
            )),
        ]

    status = MemoryStatus(dwLength=ctypes.sizeof(MemoryStatus))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
        return None
    # An allocation fails once the commit limit is used up (AvailPageFile), which can be before the memory is.
    return min(status.ullAvailPhys, status.ullAvailPageFile) / 1024**3


def _macos_free_gb() -> float | None:
    import ctypes

    level = ctypes.c_int()
    size = ctypes.c_size_t(ctypes.sizeof(level))
    if ctypes.CDLL(None).sysctlbyname(b"kern.memorystatus_level", ctypes.byref(level), ctypes.byref(size), None, 0):
        return None
    installed = installed_memory_gb()
    return None if installed is None else installed * level.value / 100


_LINUX_MEMORY = Path("/proc/meminfo")
_LINUX_CONTAINER = Path("/sys/fs/cgroup")


def _linux_free_gb() -> float | None:
    fields = dict(line.split(":", 1) for line in _LINUX_MEMORY.read_text(encoding="ascii").splitlines())
    free = int(fields["MemAvailable"].split()[0]) / 1024**2
    try:  # a container's own limit
        limit = int((_LINUX_CONTAINER / "memory.max").read_text(encoding="ascii"))
        used = int((_LINUX_CONTAINER / "memory.current").read_text(encoding="ascii"))
    except (OSError, ValueError):
        return free
    try:  # Files the system keeps in memory count as used, but it gives their room back when a program needs it.
        fields = dict(line.split() for line in (_LINUX_CONTAINER / "memory.stat").read_text(encoding="ascii").splitlines())
        used = max(0, used - int(fields["inactive_file"]))
    except (KeyError, OSError, ValueError):
        pass
    return min(free, max(0, limit - used) / 1024**3)


def _allowed_gb() -> float | None:
    """The amount the user has set, or None when that is no amount."""

    try:
        allowed = float(os.environ.get(SOLVE_MEMORY_SETTING, ""))
    except ValueError:
        return None
    return allowed if math.isfinite(allowed) and allowed >= 0 else None


def free_memory_gb() -> float | None:
    """Memory a solve can use now, or None when there is no limit to keep or the system does not say."""

    allowed = _allowed_gb()
    if allowed is not None:
        return allowed or None
    try:
        if sys.platform == "win32":
            return _windows_free_gb()
        return _macos_free_gb() if sys.platform == "darwin" else _linux_free_gb()
    except (AttributeError, KeyError, OSError, ValueError):
        return None


def kept_meshes_limit_bytes() -> int | None:
    """The most memory that meshes kept for a later solve may take, or None when the system does not say."""

    installed = installed_memory_gb()
    return None if installed is None else int(installed * _KEPT_MESHES_SHARE * 1024**3)


def solve_plan(
    *, elements: int, positions: int, workers: int, keep_meshes: bool, free_gb: float | None, kept_limit_bytes: int | None = None,
    meshes_each: float = 2,
) -> SolvePlan:
    """How many of ``positions`` to work on at once, up to ``workers``, and whether to keep their meshes afterwards.

    ``meshes_each`` is the number of meshes that come with each position at work, its turned copies included.
    """

    mesh = elements * _MESH_GB_PER_ELEMENT
    if kept_limit_bytes is not None and positions * mesh * 1024**3 > kept_limit_bytes:
        keep_meshes = False
    if free_gb is None:
        return SolvePlan(None, keep_meshes)
    position = elements * _POSITION_GB_PER_ELEMENT
    room = free_gb - _BASE_GB - _SPARE_GB
    # Without a limit every finished mesh can wait for its solves: one text for the loaded, one for the no-load solve.
    if room >= workers * position + 2 * positions * mesh:
        return SolvePlan(None, keep_meshes)
    # With one, no more meshes wait than are being solved, and none is kept: the room goes to this solve.
    at_once = max(1, min(workers, int(room / (position + meshes_each * mesh))))
    return SolvePlan(at_once, False)


def one_position_fits(elements: int, free_gb: float | None, meshes_each: float = 2) -> bool:
    """Whether the free memory holds one rotor position at a time."""

    needed = _BASE_GB + elements * (_POSITION_GB_PER_ELEMENT + meshes_each * _MESH_GB_PER_ELEMENT)
    return free_gb is None or free_gb >= needed


# How a failed allocation reads when it does not arrive as a MemoryError. A native solver stops with Rust's
# message, or Windows refuses to start it; Linux and macOS stop the process that used the most.
_MESSAGES = (
    "memory allocation of",
    "cannot allocate memory",
    "paging file is too small",
    "not enough memory resources",
    "terminated by signal 9",
    f"exit code {0xC0000017}",  # STATUS_NO_MEMORY
    f"exit code {0xC000012D}",  # STATUS_COMMITMENT_LIMIT
)
_WINDOWS_ERRORS = frozenset({8, 14, 1455})  # NOT_ENOUGH_MEMORY, OUTOFMEMORY, COMMITMENT_LIMIT


def _chain(exc: BaseException) -> list[BaseException]:
    pending, found, seen = [exc], [], set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        found.append(current)
        pending.extend(linked for linked in (current.__cause__, current.__context__) if linked is not None)
    return found


def ran_out_of_memory(exc: BaseException) -> bool:
    """Whether a failure, or what caused it, was a failed allocation in this process or one it started."""

    return any(
        isinstance(current, MemoryError)
        or (isinstance(current, OSError) and (
            current.errno == errno.ENOMEM or getattr(current, "winerror", None) in _WINDOWS_ERRORS))
        or any(message in str(current).casefold() for message in _MESSAGES)
        for current in _chain(exc)
    )


def lost_a_worker(exc: BaseException) -> bool:
    """Whether a worker process disappeared: a failed allocation in the mesher ends its process without an error."""

    return any(isinstance(current, BrokenProcessPool) for current in _chain(exc))


#: Told with the result of a solve that ran out of memory at first.
REPEATED_NOTE = (
    "The computer ran out of memory during this solve, so coilEM solved it again with 1 rotor position at a time. "
    "The solve took longer. The results are the same."
)


WORKER_RETRY_NOTE = (
    "Part of the solve stopped unexpectedly, so coilEM repeated the solve with 1 rotor position at a time. "
    "The solve took longer. The results are the same."
)


def limited_note(at_once: int, workers: int, free_gb: float) -> str:
    positions = "1 rotor position" if at_once == 1 else f"{at_once} rotor positions"
    reason = f"Only {free_gb:.1f} GB of memory was free" if _allowed_gb() is None else f"{SOLVE_MEMORY_SETTING} is {free_gb:g}"
    return (
        f"{reason}, so coilEM solved {positions} at a time instead of {workers}. "
        "The solve took longer. The results are the same."
    )
