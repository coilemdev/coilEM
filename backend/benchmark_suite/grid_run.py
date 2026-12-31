"""Run Benchmark 2.0 (``coilem benchmark --suite 2.0``): plan the cells, solve them, report every value.

Cells are ordered like the cases of the A-F suite: the cell that adds the most
new coverage per unit of run time comes first, and a tier is the first cells of
that order. One process solves all the selected cells of a motor, so its
operating points share the meshes of each rotor position; motors run in the
order their first cell appears.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from backend import __version__
from backend.benchmark_suite import design, grid
from backend.benchmark_suite.cli import DiskFloorError, native_runtime_root, verify_artifact
from backend.benchmark_suite.contract import CHECKOUT, ROOT, SPEC, identity, now, read, run_lock, sha, write
from backend.benchmark_suite.grid_times import FOLLOW_UP_SECONDS, SECONDS, SHAPE_SECONDS
from backend.benchmark_suite.grid_times import PLATFORM as TIMED_PLATFORM
from backend.benchmark_suite.record import load_records, platform_key, select_record
from backend.benchmark_suite.references import load_suite
from backend.mesh_generator import mesher_from_environment
from backend.resources import source_checkout_root

# A release candidate samples the existing 2.1 requests, including very fine cogging.
# Keep the set independent of local timings so that machines check the same cases.
# The smoke and quick tiers remain prefixes of the normal run order.
CANDIDATE_CELLS = frozenset({
    "ipm_flat_24s16p_industrial@magnet_100C",
    "ipm_flat_8p12s_fsae@open_circuit",
    "ipm_vshape_8p12s_wide_angle@open_circuit",
    "ipm_vshape_8p12s_wide_angle@rated",
    "spm_4p12s_simple@six_step",
    "spm_4p12s_simple_inset@angle_30",
    "spm_4p12s_simple_inset@open_circuit",
    "spm_4p12s_simple_inset@rated",
    "spm_4p12s_simple_radial_ring@open_circuit",
    "spm_4p12s_simple_radial_ring@rated",
    "spm_4p12s_simple_touching_ring@rated",
    "spm_8p12s_concentrated_rectangular_widest@rated",
    "spm_8p12s_shoed_constant_tooth_narrow_mouth@rated",
    "spm_8p12s_shoed_parallel_slot_narrow_mouth@rated",
    "spm_8p12s_shoed_round_bottom@open_circuit",
    "spm_8p48s_chorded@open_circuit",
    "spm_8p48s_distributed@double_current",
    "spm_outer_12p9s_micro@angle_60",
    "spm_outer_14p12s_drone_bread_loaf_thin_edge@cogging_very_fine",
    "spm_outer_28p24s_multirotor_u_slot_narrow_mouth@rated",
})

OPTIONS_FILE = "benchmark-options.json"
MANIFEST = "grid_run.json"
RESULTS = "report/grid_results.json"
REPORT = "report/grid_report.md"
PDF = "report/grid_report.pdf"
IDENTITY_KEYS = ("installation", "commit", "dirty", "source_sha256", "binary_sha256", "python", "platform", "machine",
                 "geometry_drawing")


def platform_scale(records, platform=None):
    """A platform's published A-F run time over that of the platform that timed the cells (default: this platform)."""

    timed = records.get(TIMED_PLATFORM)
    record = select_record(records)[0] if platform is None else records.get(platform)
    if timed is None or record is None:
        return 1.0
    shared = set(timed.get("case_runtime_s", {})) & set(record.get("case_runtime_s", {}))
    return sum(record["case_runtime_s"][c] for c in shared) / sum(timed["case_runtime_s"][c] for c in shared) if shared else 1.0


def default_mesher(version):
    """The mesher of a run that names none: ``COILEM_MESHER`` in a source checkout that sets it, else the version's own."""

    if source_checkout_root() is not None and os.environ.get("COILEM_MESHER", "").strip():
        return mesher_from_environment()
    return grid.DEFAULT_MESHER[version]


def plan(spec, records=None, version=grid.VERSION, mesher=None):
    """The cells, their run order, the tiers and the seconds each cell is expected to take here.

    The order and the times are the same for both meshers, so a tier is the same cells with either.
    """

    cells_ = grid.cells(spec, version=version, mesher=mesher)
    seconds = reference_seconds(cells_)
    total = sum(seconds.values())
    cost = {cell_id: value / total for cell_id, value in seconds.items()}
    order = design.run_order(cells_, cost)
    scale = platform_scale(load_records() if records is None else records)
    return {
        "cells": cells_,
        "cost": cost,
        "order": order,
        "tiers": {name: design.tier_cases(order, cost, share) for name, share in design.TIERS.items()},
        "progress": design.progress(cells_, order, cost),
        "seconds": {cell_id: value * scale for cell_id, value in seconds.items()},
    }


def reference_seconds(cells_):
    """Seconds each cell took on the platform that timed the cells."""

    times = {**SECONDS, **SHAPE_SECONDS, **FOLLOW_UP_SECONDS}
    untimed = [c["id"] for c in cells_ if c["id"] not in times]
    if untimed:
        raise ValueError(f"No reference run time for {', '.join(untimed)}")
    return {c["id"]: times[c["id"]] for c in cells_}


def select(plan_, tier=None, budget_min=None, motors=None):
    """The selected cell ids, in run order."""

    by_id = {c["id"]: c for c in plan_["cells"]}
    order = [cell_id for cell_id in plan_["order"] if not motors or by_id[cell_id]["motor"] in motors]
    if tier == "candidate":
        if motors or budget_min is not None or not CANDIDATE_CELLS.issubset(order):
            raise ValueError("The candidate check needs the complete 2.1 plan")
        return [cell_id for cell_id in order if cell_id in CANDIDATE_CELLS]
    if tier:
        members = set(plan_["tiers"][tier])
        return [cell_id for cell_id in order if cell_id in members]
    if budget_min is not None:
        return design.within_budget(order, plan_["seconds"], budget_min * 60)
    return order


def batches(selected, by_id):
    """``[(motor, [cell ids])]``: motors as their first cell appears, each motor's cells in the order of POINTS."""

    points = list(grid.POINTS)
    groups = {}
    for cell_id in selected:
        groups.setdefault(by_id[cell_id]["motor"], []).append(cell_id)
    return [(motor, sorted(ids, key=lambda cell_id: points.index(by_id[cell_id]["point"]))) for motor, ids in groups.items()]


def execute(output, selected, by_id, *, resume=False, min_free_gb=3.0, keep_runtime=False, version=grid.VERSION):
    """Solve the selected cells into ``output`` and return the run's manifest."""

    from backend.magneto2d_adapter import ensure_magneto2d_binary

    output = output.resolve()
    if output.is_relative_to(ROOT) or (CHECKOUT is not None and output.is_relative_to(CHECKOUT)):
        raise ValueError("Keep generated artifacts outside the source checkout or installation")
    spec = load_suite(SPEC)
    binary = ensure_magneto2d_binary()
    runtime = identity(binary, protocol_version=spec["protocol_version"])
    selection = {"suite_version": version, "cells": {cell_id: by_id[cell_id]["config_sha256"] for cell_id in selected}}
    with run_lock(output):
        path = output / MANIFEST
        if path.exists():
            if not resume:
                raise ValueError("Existing run; use --resume, or select a new output folder")
            manifest = read(path)
            if manifest["selection"] != selection or manifest["identity"] != runtime:
                raise ValueError("Resume refused: the runtime, geometry settings, suite or selection changed")
        else:
            if resume:
                raise ValueError("No run to resume in this folder")
            entries = []
            for motor, ids in batches(selected, by_id):
                for cell_id in ids:
                    cell = by_id[cell_id]
                    directory = Path("jobs") / motor / cell["point"]
                    request = {
                        "config": cell["config"],
                        "config_sha256": cell["config_sha256"],
                        "identity": runtime,
                        "binary": binary.relative_to(ROOT).as_posix() if binary.is_relative_to(ROOT) else str(binary),
                    }
                    write(output / directory / "request.json", request)
                    entries.append({
                        "id": cell_id,
                        "motor": motor,
                        "point": cell["point"],
                        "status": "READY",
                        "request": (directory / "request.json").as_posix(),
                        "result": (directory / "result.json").as_posix(),
                        "request_sha256": sha(output / directory / "request.json"),
                    })
            manifest = {
                "schema": "coilem.benchmark_grid_run/v1",
                "started_at": now(),
                "identity": runtime,
                "selection": selection,
                "cells": entries,
                "status": "RUNNING",
            }
            write(path, manifest)
        entry = {item["id"]: item for item in manifest["cells"]}
        groups = batches([item["id"] for item in manifest["cells"]], by_id)
        done = 0
        for motor, ids in groups:
            pending = [entry[cell_id] for cell_id in ids if entry[cell_id]["status"] not in ("COMPLETE", "ERROR")]
            done += len(ids) - len(pending)
            if not pending:
                continue
            free = shutil.disk_usage(output).free
            if free < min_free_gb * 1e9:
                manifest.update(status="STOPPED_LOW_DISK")
                write(path, manifest)
                raise DiskFloorError(f"Stopped before {motor}: the output drive has {free / 1e9:.1f} GB free, below the "
                                     f"{min_free_gb:g} GB floor. Free some space, then rerun with --resume.")
            directory = output / "jobs" / motor
            for item in pending:
                item.update(status="RUNNING", started_at=now())
            write(path, manifest)
            print(f"[{done + 1}-{done + len(pending)}/{len(entry)}] {motor}: {', '.join(item['point'] for item in pending)}", flush=True)
            env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONUTF8="1", COILEM_USER_DATA_ROOT=native_runtime_root(directory))
            env.pop("PYTHONPATH", None)
            env.pop("COILEM_MESHER", None)  # each request names its mesher, and this variable would override it
            if version == grid.SHAPES_VERSION:
                # The shape motors are what qualifies a shape, so their solves accept shapes that have no record yet.
                env["COILEM_EXPERIMENTAL_SHAPES"] = "1"
            command = [sys.executable, "-m", "backend.benchmark_suite.grid_worker"]
            for item in pending:
                command += ["--job", str(output / item["request"]), str(output / item["result"])]
            with (directory / "worker.log").open("ab") as log:
                code = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, check=False).returncode
            for item in pending:
                item.update(exit_code=code, completed_at=now())
                if (output / item["result"]).exists():
                    data = verify_artifact(output, item, runtime)
                    status, error = data["status"], data.get("error")
                    if status == "COMPLETE":
                        try:
                            cell = by_id[item["id"]]
                            check_mesher(cell, data["result"])
                            grid.values(cell, data["result"])
                            grid.curves(cell, data["result"])
                        except ValueError as exc:  # a solve on another mesher, or without one of its cell's values or curves, is not a result
                            status, error = "ERROR", str(exc)
                    item.update(status=status, result_sha256=sha(output / item["result"]), error=error)
                else:
                    item.update(status="ERROR", error="The worker exited without a measurement")
            done += len(pending)
            if not keep_runtime:
                # The measurements are in the result files; the runtime only fed them.
                shutil.rmtree(Path(native_runtime_root(directory)), ignore_errors=True)
            write(path, manifest)
        manifest.update(status="COMPLETE" if all(item["status"] == "COMPLETE" for item in manifest["cells"]) else "INCOMPLETE",
                        completed_at=now())
        write(path, manifest)
    return manifest


def check_mesher(cell, result):
    """Refuse a solve whose meshes were not made by the mesher its request names."""

    named = cell["config"]["solve_params"]["mesher"]
    metadata = result.get("solve_metadata")
    used = metadata.get("mesher") if isinstance(metadata, dict) else None
    if not isinstance(used, str) or used not in grid.MESHERS:
        raise ValueError(f"{cell['id']}: missing or unknown solve_metadata.mesher {used!r}")
    if used != named:
        raise ValueError(f"{cell['id']}: meshed by {grid.MESHERS[used]}, but the run asked for {grid.MESHERS[named]}")

    # The solver can omit the source detail. When supplied, both records must agree with the mesher.
    detail = metadata.get("mesh_source_detail")
    expected = {"gmsh": "geometry_ir", "magnetomesh": "geometry_ir_magnetomesh"}
    if detail is not None and detail != expected[used]:
        raise ValueError(f"{cell['id']}: mesh_source_detail {detail!r} is inconsistent with {grid.MESHERS[used]}")
    shapes = metadata.get("geometry_shapes")
    if shapes is not None and not isinstance(shapes, dict):
        raise ValueError(f"{cell['id']}: invalid geometry_shapes")
    if shapes and "mesh" in shapes:
        mesh = shapes["mesh"]
        if not isinstance(mesh, dict) or mesh.get("id") != used:
            raise ValueError(f"{cell['id']}: geometry_shapes.mesh is inconsistent with {grid.MESHERS[used]}")


def results(output, manifest, by_id):
    """Every value of every solved cell of a run."""

    rows, solvers = {}, set()
    meshers = {by_id[item["id"]]["config"]["solve_params"]["mesher"] for item in manifest["cells"]}
    if len(meshers) != 1:
        raise ValueError("The cells of a run name more than one mesher")
    version = manifest["selection"]["suite_version"]
    for item in manifest["cells"]:
        cell = by_id[item["id"]]
        row = {"motor": item["motor"], "point": item["point"], "status": item["status"],
               "config_sha256": cell["config_sha256"], "operating_point": grid.operating_point(cell["config"])}
        if item["status"] == "COMPLETE":
            if not item.get("result_sha256"):
                raise ValueError(f"Missing result hash for completed cell {item['id']}")
            data = verify_artifact(output, item, manifest["identity"])
            if data["status"] != "COMPLETE":
                raise ValueError(f"Expected a completed result for {item['id']}")
            check_mesher(cell, data["result"])
            metadata = data["result"]["solve_metadata"]
            solvers.add(metadata.get("solver_name"))
            row.update(values=grid.values(cell, data["result"]), curves=grid.curves(cell, data["result"]),
                       mesh_elements=metadata.get("mesh_element_count"), runtime_s=round(data["runtime_s"], 1))
            if version == grid.SHAPES_VERSION:
                # What drew the motor: each shape with its qualification status, as the solve recorded it.
                row["geometry_shapes"] = metadata.get("geometry_shapes")
        elif item.get("error"):
            row["error"] = item["error"]
        rows[item["id"]] = row
    return {
        "schema": "coilem.benchmark_grid_results/v1",
        "suite_version": version,
        "coilem_version": __version__,
        "platform": platform_key(),
        "identity": {key: manifest["identity"][key] for key in IDENTITY_KEYS},
        "status": manifest["status"],
        "solvers": sorted(name for name in solvers if name),
        "mesher": meshers.pop(),
        "torque_method": "weighted_stress",
        "cells": rows,
    }


def _title(found):
    return f"coilEM {found['coilem_version']} benchmark {found['suite_version']} on {found['platform']}"


def _notes(found, selection_text):
    counts = {}
    for row in found["cells"].values():
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return [f"{selection_text} Torque is the weighted stress tensor. These are coilEM's own values: "
            f"the run holds no reference value and gives no verdict. The meshes are made by {grid.MESHERS[found['mesher']]}.",
            *grid.distributed_note(found["cells"].values()),
            *grid.small_cogging_note(found["cells"].values()),
            *grid.experimental_note(found["cells"].values()),
            "Cells: " + ", ".join(f"{count} {status.lower()}" for status, count in sorted(counts.items())) + "."]


def markdown(found, selection_text):
    """The run's values as Markdown."""

    lines = [f"# {_title(found)}", "", *"\n\n".join(_notes(found, selection_text)).split("\n")]
    return "\n".join(lines + grid.motor_tables(found["cells"].values())) + "\n"


def pdf(found, selection_text):
    """The run's values and curves as a PDF: one page per motor, opening with the motor's picture."""

    from backend.benchmark_suite import grid_pdf, grid_picture  # the PDF library is only needed to write the report

    return grid_pdf.render(_title(found), _notes(found, selection_text), found["cells"].values(),
                           pictures=grid_picture.registered(version=found["suite_version"]),
                           footer=f"coilEM {found['coilem_version']} benchmark {found['suite_version']} · {found['platform']}")


def _minutes(seconds):
    return f"{max(1, round(seconds / 60))} min"


def run_command(args, parser):
    """``coilem benchmark --suite 2.0``. Returns the process exit code."""

    if args.phase or args.sector:
        parser.error("--phase and --sector belong to the A-F suite; Benchmark 2.0 takes --motor")
    options_path = args.out / OPTIONS_FILE if args.out is not None else None
    if args.resume and options_path.is_file():
        options = {"mesher": "gmsh", **read(options_path)}  # a run from before the option was meshed by Gmsh
        if args.mesher and args.mesher != options["mesher"]:
            parser.error(f"The run in {args.out} is meshed by {grid.MESHERS[options['mesher']]}. "
                         "Resume it without --mesher, or choose a new --out folder.")
    else:
        options = {"suite": grid.SUITES[args.suite], "mesher": args.mesher or default_mesher(grid.SUITES[args.suite]),
                   "tier": next((name for name in (*design.TIERS, "candidate") if getattr(args, name)), None),
                   "budget_min": args.budget, "motors": sorted(set(args.motor or []))}
    version = options["suite"]
    if args.candidate and options["tier"] != "candidate":
        parser.error("The run to resume is not a candidate check")
    if options["tier"] == "candidate":
        if version != grid.SHAPES_VERSION:
            parser.error("--candidate requires --suite 2.1")
        if options["motors"] or args.motor or options["budget_min"] is not None:
            parser.error("--candidate uses a fixed set of motors and operating points")
        if args.budget is not None or any(getattr(args, name) for name in design.TIERS):
            parser.error("Resume a candidate check without changing its selection")
    if version == grid.SHAPES_VERSION:
        # The report draws the shape motors in this process, and the workers solve them.
        os.environ["COILEM_EXPERIMENTAL_SHAPES"] = "1"
    spec = load_suite(SPEC)
    mesher = options["mesher"]
    plan_ = plan(spec, version=version, mesher=mesher)
    by_id = {c["id"]: c for c in plan_["cells"]}
    unknown = set(options["motors"]) - {c["motor"] for c in plan_["cells"]}
    if unknown:
        parser.error(f"unknown motor: {', '.join(sorted(unknown))}")
    selected = select(plan_, options["tier"], options["budget_min"], options["motors"])
    expected = sum(plan_["seconds"][cell_id] for cell_id in selected)
    scope = (f"{options['tier']} tier" if options["tier"] else f"the first {options['budget_min']:g} min of the run order"
             if options["budget_min"] is not None else "every cell") + (f" of {', '.join(options['motors'])}" if options["motors"] else "")
    if options["tier"] == "candidate":
        scope = f"the {len(selected)} candidate cases, a subset of the full suite"
        if args.list:
            print(f"Selected {scope}.")
    if args.list:
        print(f"Cells in run order, meshed by {grid.MESHERS[mesher]}. The percentage is the share of the suite's factor-level pairs covered so far.")
        reached = design.progress(plan_["cells"], selected, plan_["cost"])
        for cell_id in selected:
            cell = by_id[cell_id]
            print(f"{cell['motor']:<38} {cell['point']:<15} {round(100 * reached[cell_id]['pair_share']):>3}%  "
                  f"{plan_['seconds'][cell_id]:.0f} s")
        print(f"{len(selected)} cells, about {_minutes(expected)}")
        return 0
    if mesher == "gmsh":
        from backend import gmsh_solver  # loads Gmsh, which a list or a run on MagnetoMesh does without

        if not gmsh_solver.GMSH_AVAILABLE:
            other = "" if args.resume else "\nTo run the benchmark on MagnetoMesh, add --mesher magnetomesh."
            print(f"coilem benchmark refused: {gmsh_solver.gmsh_unavailable_message()}{other}")
            return 2
    output = (args.out or Path.cwd() / f"coilem-benchmark-{datetime.now():%Y%m%d-%H%M%S}").resolve()
    print(f"coilEM {__version__} benchmark {version} on {platform_key()}: {len(selected)} cells ({scope}), "
          f"meshed by {grid.MESHERS[mesher]}.", flush=True)
    print(f"Expect about {_minutes(expected)}.\nWriting to {output}", flush=True)
    if not args.resume and not (output / MANIFEST).exists():
        write(output / OPTIONS_FILE, options)
    resume_hint = f"coilem benchmark --resume --out \"{output}\""
    try:
        manifest = execute(output, selected, by_id, resume=args.resume, min_free_gb=args.min_free_gb, keep_runtime=args.keep_runtime,
                           version=version)
        found = results(output, manifest, by_id)
    except DiskFloorError as exc:
        print(f"coilem benchmark stopped: {exc}\nContinue with: {resume_hint}")
        return 2
    except KeyboardInterrupt:
        print(f"\ncoilem benchmark stopped. Continue with: {resume_hint}")
        return 130
    except (ValueError, KeyError, OSError) as exc:
        print(f"coilem benchmark refused: {exc}")
        return 2
    write(output / RESULTS, found)
    (output / REPORT).write_text(markdown(found, f"Solved {scope}."), encoding="utf-8")
    (output / PDF).write_bytes(pdf(found, f"Solved {scope}."))
    failed = [cell_id for cell_id, row in found["cells"].items() if row["status"] != "COMPLETE"]
    print(f"\n{len(found['cells']) - len(failed)} of {len(found['cells'])} cells solved.")
    for cell_id in failed:
        print(f"  {cell_id}: {found['cells'][cell_id].get('error') or found['cells'][cell_id]['status']}")
    print(f"Values: {output / REPORT}\nValues and curves: {output / PDF}")
    return 1 if failed else 0
