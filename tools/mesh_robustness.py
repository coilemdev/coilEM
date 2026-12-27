"""Mesh many random designs and report every one that a mesher cannot handle.

Each design starts from a benchmark or example motor. Its dimensions, magnet shape, slot
shape, mesh level and solved region are then varied at random, and only designs that
Design would accept are kept. A design depends on nothing but the seed and its number,
so any result can be repeated from those two:

    COILEM_EXPERIMENTAL_SHAPES=1 python -m tools.mesh_robustness --designs 2000 --out runs/mesh
    COILEM_EXPERIMENTAL_SHAPES=1 python -m tools.mesh_robustness --seed 1 --only 1234 --out runs/one
    COILEM_EXPERIMENTAL_SHAPES=1 python -m tools.mesh_robustness --replay runs/mesh/failures/1234.json

A failure is a refused mesh, a crash of the process, or no answer within ``--timeout``.
Each is saved with its complete design, and meshed again with the other mesher, which
tells a weakness of this mesher from a design that neither can mesh. Those last ones are
designs that Design should have refused. The exit code is 1 when the other mesher meshes
a design that this one cannot, or when this one crashes or hangs.
"""

from __future__ import annotations

import argparse
import collections
import copy
import json
import math
import multiprocessing
import os
import random
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from functools import lru_cache
from multiprocessing import connection
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MESHERS = ("magnetomesh", "gmsh")
SOURCES = {"magnetomesh": "geometry_ir_magnetomesh", "gmsh": "geometry_ir"}

# Diameters move a little, because the air gap is the small difference of two of them.
DIAMETERS = ("OD_mm", "ID_mm")
MAX_DRAWS = 2000


@lru_cache(maxsize=2)
def base_motors(motors: str = "all") -> dict[str, dict[str, Any]]:
    """The distinct motors of the registered benchmark, and of the examples unless ``motors`` is "benchmark".

    Motors that follow a published drawing are left out: their dimensions belong together.
    """

    from backend.models import MotorConfig

    files = sorted((ROOT / "benchmarks/af-v1.10/measured-fixtures").glob("*.json"))
    if motors == "all":
        files += sorted((ROOT / "frontend/src/public/examples").glob("*"))
    found: dict[str, dict[str, Any]] = {}
    seen = set()
    for path in files:
        raw = json.loads(path.read_text(encoding="utf-8"))
        config = MotorConfig.model_validate(raw.get("config", raw))
        shape = json.dumps([config.stator.model_dump(), config.rotor.model_dump()], sort_keys=True)
        if config.geometry_reference is None and shape not in seen:
            seen.add(shape)
            found[path.stem] = config.model_dump(mode="json")
    return found


def random_design(seed: int, index: int, motors: str = "all") -> dict[str, Any]:
    """Design ``index`` of a seed: its base motor, settings that Design accepts, and the mesh settings."""

    from backend.geometry import validate_geometry
    from backend.models import MotorConfig

    rng = random.Random(f"{seed}/{index}")
    bases = base_motors(motors)
    for _ in range(MAX_DRAWS):
        name = rng.choice(sorted(bases))
        raw = _varied(rng, bases[name])
        try:
            config = MotorConfig.model_validate(raw)
            refused = bool(validate_geometry(config))
        except ValueError:
            continue
        if not refused:
            return {"seed": seed, "index": index, "motor": name, "config": config.model_dump(mode="json")}
    raise RuntimeError(f"No valid design in {MAX_DRAWS} draws for seed {seed}, design {index}")


def _varied(rng: random.Random, base: dict[str, Any]) -> dict[str, Any]:
    raw = copy.deepcopy(base)
    stator, rotor = raw["stator"], raw["rotor"]
    if raw["topology"] == "SPM":
        thickness = rotor["magnet_thickness_mm"]
        rotor.update(rng.choice((
            {}, {}, {"magnet_mounting": "inset"}, {"magnetization": "radial"}, {"magnet_shape": "rectangular"},
            {"magnet_shape": "bread_loaf", "magnet_edge_thickness_mm": thickness * rng.uniform(0.3, 0.95)},
        )))
    if rng.random() < 0.3:
        slot = rng.choice(("constant_width_tooth", "parallel_slot", "round_bottom"))
        bore = max(stator["ID_mm"], rotor["OD_mm"]) if raw.get("rotor_layout", "inner") == "inner" else stator["OD_mm"]
        stator["slot_shape"] = slot
        if slot != "constant_width_tooth":
            stator["slot_width_mm"] = math.pi * bore / stator["slot_count"] * rng.uniform(0.3, 0.7)
    scale = _log_uniform(rng, 0.4, 2.0) if rng.random() < 0.3 else 1.0
    spread = rng.choice((1.15, 1.6, 3.0))
    for part in (stator, rotor):
        for key, value in part.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not key.endswith(("_mm", "v_angle_deg", "magnet_embrace")):
                continue
            if key.endswith("_mm") and key != "stack_length_mm":
                value *= scale
            if rng.random() < 0.5:
                value *= rng.uniform(0.97, 1.03) if key in DIAMETERS else _log_uniform(rng, 1 / spread, spread)
            if "bridge" in key and rng.random() < 0.05:
                value = 0.0
            part[key] = round(min(value, 1.0) if key == "magnet_embrace" else value, rng.choice((1, 2, 3, 6)))
    raw["solve_params"].update(
        mesh_density=rng.choice(("coarse", "coarse", "normal", "normal", "fine")),
        symmetry=rng.choice(("full", "auto")),
        corner_refinement=rng.random() < 0.7,
    )
    return raw


def _log_uniform(rng: random.Random, low: float, high: float) -> float:
    return math.exp(rng.uniform(math.log(low), math.log(high)))


def rotor_angles(seed: int, index: int, positions: int) -> list[float]:
    """The rotor positions of a design: its start position, then random ones."""

    rng = random.Random(f"{seed}/{index}/angles")
    return [0.0] + [round(rng.uniform(0.0, 360.0), 4) for _ in range(positions - 1)]


def mesh_problem(config: dict[str, Any], mesher: str, angle_deg: float) -> tuple[str | None, dict[str, Any]]:
    """What is wrong with one mesh, or None, and its size and lowest quality."""

    from backend.gmsh_solver import run_gmsh_mesh_preview
    from backend.models import MotorConfig

    raw = copy.deepcopy(config)
    raw["solve_params"]["mesher"] = mesher
    try:
        mesh = run_gmsh_mesh_preview(MotorConfig.model_validate(raw), rotor_angle_deg=angle_deg)
    except Exception as error:  # Any refusal is a result here.
        return f"{type(error).__name__}: {error}", {}
    checks, info = mesh["mesh_qa"], mesh["mesh_info"]
    facts = {
        "triangles": info["num_triangles"],
        "min_quality": checks["min_triangle_quality"],
        "area_error_pct": checks["max_region_area_delta_pct"],
    }
    if info["mesh_source_detail"] != SOURCES[mesher]:
        return f"meshed by {info['mesh_source_detail']} instead of {mesher}", facts
    if checks["status"] != "pass":
        return f"mesh checks: {checks['status']}", facts
    return None, facts


def check_design(job: dict[str, Any]) -> dict[str, Any]:
    """Mesh one design at each of its rotor positions."""

    design = job.get("design") or random_design(job["seed"], job["index"])
    angles = job.get("angles") or rotor_angles(job["seed"], job["index"], job["positions"])
    result = {"index": job["index"], "design": design, "problems": [], "triangles": 0, "min_quality": 1.0, "area_error_pct": 0.0}
    started = time.perf_counter()
    for angle in angles:
        problem, facts = mesh_problem(design["config"], job["mesher"], angle)
        if problem is not None:
            result["problems"].append({"angle_deg": angle, "problem": problem})
        if facts:
            result["triangles"] = max(result["triangles"], facts["triangles"])
            result["min_quality"] = min(result["min_quality"], facts["min_quality"])
            result["area_error_pct"] = max(result["area_error_pct"], facts["area_error_pct"])
    result["seconds"] = time.perf_counter() - started
    return result


def _worker(pipe: connection.Connection, work: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    while (job := pipe.recv()) is not None:
        pipe.send(work(job))


def run_jobs(
    jobs: Iterable[dict[str, Any]], work: Callable[[dict[str, Any]], dict[str, Any]], *, workers: int, timeout_s: float
) -> Iterator[tuple[dict[str, Any], dict[str, Any] | None, str | None]]:
    """Each job with its result, or with what ended its process.

    A crash in native code takes the whole process down, so every job runs in a worker
    that can be replaced without losing which job it had.
    """

    context = multiprocessing.get_context("spawn")
    waiting = iter(jobs)
    running: dict[connection.Connection, tuple[Any, dict[str, Any], float]] = {}

    def start() -> tuple[Any, connection.Connection]:
        ours, theirs = context.Pipe()
        process = context.Process(target=_worker, args=(theirs, work), daemon=True)
        process.start()
        theirs.close()
        return process, ours

    def give(process: Any, pipe: connection.Connection) -> None:
        job = next(waiting, None)
        pipe.send(job)
        if job is None:
            process.join()
            pipe.close()
        else:
            running[pipe] = (process, job, time.monotonic() + timeout_s)

    try:
        for _ in range(workers):
            give(*start())
        while running:
            ready = connection.wait(list(running), timeout=1.0)
            for pipe in list(running):
                process, job, deadline = running[pipe]
                if pipe in ready:
                    del running[pipe]
                    try:
                        result = pipe.recv()
                    except EOFError:
                        process.join()
                        yield job, None, f"the process ended with code {process.exitcode}"
                        give(*start())
                    else:
                        yield job, result, None
                        give(process, pipe)
                elif time.monotonic() > deadline:
                    del running[pipe]
                    process.kill()
                    process.join()
                    yield job, None, f"no answer in {timeout_s:g} s"
                    give(*start())
    finally:
        for process, _, _ in running.values():
            process.kill()


def _shape(config: dict[str, Any]) -> str:
    rotor = config["rotor"]
    if config["topology"] == "IPM":
        magnet = rotor["ipm_topology"]
    elif rotor.get("magnet_mounting") == "inset":
        magnet = "inset"
    else:
        magnet = "radial" if rotor.get("magnetization") == "radial" else rotor.get("magnet_shape", "arc")
    return f"{config.get('rotor_layout', 'inner')} rotor, {magnet}"


def run(arguments: argparse.Namespace) -> int:
    out = Path(arguments.out)
    failures = out / "failures"
    failures.mkdir(parents=True, exist_ok=True)
    first = arguments.first if arguments.only is None else arguments.only
    count = arguments.designs if arguments.only is None else 1
    common = {"seed": arguments.seed, "positions": arguments.positions}
    jobs = ({**common, "index": index, "mesher": arguments.mesher} for index in range(first, first + count))
    other = next(mesher for mesher in MESHERS if mesher != arguments.mesher)
    tried: collections.Counter[str] = collections.Counter()
    failed: collections.Counter[str] = collections.Counter()
    records: dict[int, dict[str, Any]] = {}
    lost = []
    lowest, slowest = (1.0, -1), (0.0, -1)
    started = time.monotonic()
    for job, result, ended in run_jobs(jobs, check_design, workers=arguments.workers, timeout_s=arguments.timeout):
        index = job["index"]
        design = result["design"] if result else random_design(arguments.seed, index)
        group = _shape(design["config"])
        tried[group] += 1
        if result:
            lowest = min(lowest, (result["min_quality"], index))
            slowest = max(slowest, (result["seconds"], index))
        else:
            lost.append(index)
        problems = result["problems"] if result else [{"angle_deg": None, "problem": ended}]
        if problems:
            failed[group] += 1
            angles = rotor_angles(arguments.seed, index, arguments.positions)
            records[index] = {**design, "mesher": arguments.mesher, "angles": angles, "problems": problems}
            _save(failures, records[index])
            print(f"design {index} ({design['motor']}, {group}): {problems[0]['problem'][:200]}", flush=True)
        if sum(tried.values()) % 500 == 0:
            print(f"{sum(tried.values())} designs, {len(records)} failed, {time.monotonic() - started:.0f} s", flush=True)
    meshing_s = time.monotonic() - started

    # Mesh the failures again with the other mesher, only at the positions that failed.
    retries = []
    for index, record in sorted(records.items()):
        angles = [p["angle_deg"] for p in record["problems"] if p["angle_deg"] is not None] or record["angles"]
        retries.append({"index": index, "design": record, "angles": angles, "mesher": other})
    only_here = []
    for job, result, ended in run_jobs(retries, check_design, workers=arguments.workers, timeout_s=arguments.timeout):
        record = records[job["index"]]
        record[f"{other}_problems"] = result["problems"] if result else [{"angle_deg": None, "problem": ended}]
        _save(failures, record)
        # One position that only the other mesher can mesh is enough.
        if result and {p["angle_deg"] for p in result["problems"]} < set(job["angles"]):
            only_here.append(job["index"])
    summary = {
        "mesher": arguments.mesher, **common, "first": first, "designs": sum(tried.values()),
        "meshes": sum(tried.values()) * arguments.positions, "failed": len(records), "failed_designs": sorted(records),
        "crashed_or_hung": sorted(lost), f"failed_but_{other}_meshes": sorted(only_here),
        "neither_meshes": sorted(set(records) - set(only_here)),
        "designs_by_shape": dict(sorted(tried.items())), "failed_by_shape": dict(sorted(failed.items())),
        "lowest_quality": {"value": lowest[0], "design": lowest[1]}, "slowest": {"seconds": round(slowest[0], 2), "design": slowest[1]},
        "meshing_seconds": round(meshing_s, 1),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 1 if only_here or lost else 0


def _save(folder: Path, record: dict[str, Any]) -> None:
    (folder / f"{record['index']}.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def replay(path: Path) -> int:
    """Mesh a saved failure again with both meshers."""

    record = json.loads(path.read_text(encoding="utf-8"))
    bad = 0
    for mesher in MESHERS:
        for angle in record["angles"]:
            problem, facts = mesh_problem(record["config"], mesher, angle)
            bad += problem is not None and mesher == record["mesher"]
            print(f"{mesher:12s} {angle:9.4f} deg  {problem or 'fine'}  {facts}")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mesher", choices=MESHERS, default="magnetomesh")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--first", type=int, default=0, help="number of the first design")
    parser.add_argument("--designs", type=int, default=1000)
    parser.add_argument("--only", type=int, help="mesh just this design number")
    parser.add_argument("--positions", type=int, default=3, help="rotor positions per design")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--timeout", type=float, default=60.0, help="seconds allowed for one design")
    parser.add_argument("--out", default="mesh-robustness")
    parser.add_argument("--replay", type=Path, help="mesh a saved failure again with both meshers")
    arguments = parser.parse_args(argv)
    if os.environ.get("COILEM_EXPERIMENTAL_SHAPES") != "1":
        parser.error("set COILEM_EXPERIMENTAL_SHAPES=1: the designs include experimental shapes")
    if arguments.positions < 1 or arguments.workers < 1:
        parser.error("--positions and --workers must be at least 1")
    return replay(arguments.replay) if arguments.replay else run(arguments)


if __name__ == "__main__":
    sys.exit(main())
