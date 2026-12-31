"""Prepare private release records from complete local benchmark runs.

Keep all generated files in the private experiments repository. Public
exports exclude the entire benchmarks/fixture-results directory.

    python -m tools.release.fixture_results build RUN_DIR
    python -m tools.release.fixture_results report VERSION
    python -m tools.release.fixture_results baseline VERSION --reason "..."
    python -m tools.release.fixture_results check [--release VERSION]

``build`` takes the output folder of a complete ``coilem benchmark --suite 2.0``
run (every cell, from a clean source checkout) and writes
``benchmarks/fixture-results/<version>/<platform>.json`` with every value and
every curve of every cell (schema v2), then what ``report`` writes. The version
is read from the measured commit, and the run must have solved exactly the
cells of this checkout's benchmark. Given the report folder of a complete A-F
run instead, it writes that suite's cases (schema v1): three values a case,
where a 2.0 cell has every value its solve computes.

``report`` writes what is derived from a release's results: each platform's
Markdown table and its PDF (the tables, with each motor's back-EMF, cogging
torque and torque curves), and ``changes.md``. Run it again after recording a
reason in ``changes.json``. ``baseline`` makes a release the baseline that
later releases are compared with, and records when and why.

``check`` verifies everything under ``benchmarks/fixture-results``: each JSON
file holds only the fields below, its Markdown is exactly the one generated
from it, its PDF carries the mark of these results and of the comparison on
its first page (so it is drawn again when either changes), ``changes.md`` is
the generated one, every
motor that changed since the release before has a recorded reason, the
baseline is a release with results, and nothing else is in the folder. With
``--release`` it also requires a result for that version whose physics sources
and physics dependencies match this checkout, so a release cannot point at
numbers that describe other physics. Use ``check --release`` in the private
review of the measured candidate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

from tools.release import fixture_changes

ROOT = Path(__file__).resolve().parents[2]
FOLDER = "benchmarks/fixture-results"
SUITE = "benchmarks/af-v1.10/benchmark_spec.json"
SCHEMA = "coilem.fixture_results/v1"

PHASES = {
    "A": "Surface magnets, inner rotor",
    "B": "Interior magnets, inner rotor",
    "C": "Distributed windings",
    "D": "Six-step (BLDC) drive",
    "E": "Cogging torque",
    "F": "Outer rotor",
}
# The values a case may carry, in table order, with their column labels.
VALUES = {
    "mean_torque_Nm": "Mean torque (N·m)",
    "back_emf_fundamental_V": "Back-EMF fundamental (V)",
    "back_emf_peak_V": "Back-EMF peak (V)",
    "lambda_d_Wb": "λd (Wb)",
    "lambda_q_Wb": "λq (Wb)",
    "cogging_peak_to_peak_Nm": "Cogging peak-to-peak (N·m)",
    "cogging_first_harmonic_Nm": "Cogging first harmonic (N·m)",
}
# Six-step cases are solved twice, on a standard and a finer rotor-angle grid with
# the same mesh; each value is named after its stage.
STAGED_VALUE = re.compile(r"^(native-[a-z]+)\.mean_torque_Nm$")
STATUSES = ("COMPLETE", "UNSUPPORTED")
# Schema v2: the cells of Benchmark 2.0, each a motor at an operating point.
CELL_SCHEMA = "coilem.fixture_results/v2"
CELL_TOP_KEYS = {
    "schema", "coilem_version", "platform", "measured_commit", "benchmark_version", "harness_version",
    "solver", "torque_method", "environment", "run", "physics_files", "cells",
}
CELL_KEYS = {"motor", "point", "fixture", "request_sha256", "operating_point", "values", "curves", "mesh_elements", "runtime_s"}
POINT_KEYS = {"excitation", "current_A", "current_convention", "current_angle_deg", "magnet_temperature_C", "speed_rpm", "mesh"}
EXCITATIONS = ("none", "sinusoidal", "six-step")
TOP_KEYS = {
    "schema", "coilem_version", "platform", "measured_commit", "protocol_version", "harness_version",
    "suite_sha256", "solver", "environment", "run", "physics_files", "cases",
}
ENVIRONMENT_KEYS = {"platform", "machine", "python", "dependencies"}
RUN_KEYS = {"started_at", "completed_at"}
CASE_KEYS = {"phase", "fixture", "status", "values", "mesh_elements", "runtime_s", "reason"}
PLATFORM = re.compile(r"^[a-z]+-[a-z0-9_]+$")
VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
NOTE = ("These are coilEM's own results. They include no reference values and no pass or fail "
        "verdicts, and they are not a qualification.")


class FixtureResultsError(ValueError):
    pass


# Build


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _platform_key(identity: dict) -> str:
    system = identity["platform"].split("-", 1)[0].lower()
    machine = identity["machine"].lower()
    system = {"darwin": "macos"}.get(system, system)
    machine = {"amd64": "x86_64", "x64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    return f"{system}-{machine}"


def measured_version(commit: str, root: Path = ROOT) -> str:
    """``backend.__version__`` at the measured commit."""

    try:
        text = subprocess.run(
            ["git", "show", f"{commit}:backend/__init__.py"], cwd=root, check=True, capture_output=True, text=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise FixtureResultsError(f"The measured commit {commit[:12]} is not in this repository") from error
    match = re.search(r'^__version__ = "([^"]+)"$', text, re.MULTILINE)
    if match is None or not VERSION.match(match.group(1)):
        raise FixtureResultsError("The measured commit does not name a release version")
    return match.group(1)


def _native_stages(row: dict) -> dict:
    return {stage: result for stage, result in sorted((row.get("measurements") or {}).items())
            if stage == "native" or stage.startswith("native-")}


def case_values(row: dict) -> tuple[dict, dict]:
    """coilEM's values for one solved case, and the mesh size of each stage that made them."""

    stages = _native_stages(row)
    if not stages:
        raise FixtureResultsError(f"{row['id']}: no coilEM measurement")
    if row["phase"] == "D":
        values = {f"{stage}.mean_torque_Nm": math.fsum(result["torque_Nm"]) / len(result["torque_Nm"])
                  for stage, result in stages.items()}
        meshes = {stage: result.get("mesh_element_count") for stage, result in stages.items()}
        return values, meshes
    native = stages.get("native")
    if native is None:
        raise FixtureResultsError(f"{row['id']}: no native measurement")
    summary = native["summary"]
    if row["phase"] == "E":
        values = {
            "cogging_peak_to_peak_Nm": summary["cogging"]["peak_to_peak_Nm"],
            "cogging_first_harmonic_Nm": summary["cogging"]["first_harmonic_Nm"],
        }
    else:
        values = {
            "mean_torque_Nm": summary["avg_torque_Nm"],
            "back_emf_fundamental_V": summary["back_emf_fundamental_V"],
            "back_emf_peak_V": max(abs(value) for value in native["back_emf_waveform"]["phase_a_V"]),
        }
        if "__dq_" in row["id"]:
            dq = summary["dq_flux_linkage"]
            values["lambda_d_Wb"] = dq["lambda_d_Wb"]
            values["lambda_q_Wb"] = dq["lambda_q_Wb"]
    return values, {"native": (native.get("solve_metadata") or {}).get("mesh_element_count")}


def _seconds(job: dict) -> float | None:
    if not job.get("started_at") or not job.get("completed_at"):
        return None
    return (datetime.fromisoformat(job["completed_at"]) - datetime.fromisoformat(job["started_at"])).total_seconds()


def case_runtimes(run: dict) -> dict:
    """Wall time of each case's coilEM solves, in seconds; None when a job lacks times."""

    totals: dict = {}
    for job in run["jobs"]:
        if job["status"] != "COMPLETE" or not (job["stage"] == "native" or job["stage"].startswith("native-")):
            continue
        seconds = _seconds(job)
        previous = totals.get(job["case_id"], 0.0)
        totals[job["case_id"]] = None if seconds is None or previous is None else previous + seconds
    return {case: None if seconds is None else round(seconds, 1) for case, seconds in totals.items()}


def _solver(rows: list) -> str:
    names = set()
    for row in rows:
        for stage in _native_stages(row).values():
            name = (stage.get("solve_metadata") or {}).get("solver_name") or stage.get("solver_name")
            if name:
                names.add(name)
    if len(names) != 1:
        raise FixtureResultsError(f"Expected one solver across the run, found {sorted(names) or 'none'}")
    return names.pop()


def build(summary: dict, *, root: Path = ROOT, physics_files: dict | None = None, version: str | None = None) -> dict:
    """The fixture results of one complete benchmark run."""

    if summary.get("schema") != "coilem.benchmark_summary/v1":
        raise FixtureResultsError("Not a coilem benchmark summary")
    run = summary["run"]
    identity = run["identity"]
    if run.get("smoke") or run["selection"].get("smoke") or run["status"] != "COMPLETE":
        raise FixtureResultsError("Only a complete run of the full suite can be recorded")
    if identity.get("installation") != "source" or identity.get("dirty") or not COMMIT.match(identity.get("commit") or ""):
        raise FixtureResultsError("The run must measure a clean, committed source checkout")
    suite = json.loads((root / SUITE).read_text(encoding="utf-8"))
    if run["selection"]["spec_sha256"] != _sha256(root / SUITE) or identity["protocol_version"] != suite["protocol_version"]:
        raise FixtureResultsError(f"The run did not use this checkout's suite ({SUITE})")
    registered = {case["id"] for case in suite["cases"]}
    if {row["id"] for row in summary["rows"]} != registered:
        raise FixtureResultsError("The run did not measure exactly the registered cases")
    if physics_files is None:
        from backend.benchmark_suite.physics import physics_sources

        measured = identity["source_files"]
        sources = physics_sources(root)
        missing = [path for path in sources if path not in measured]
        if missing:
            raise FixtureResultsError(f"The run did not record these physics sources: {', '.join(missing)}")
        physics_files = {path: measured[path] for path in sources}

    runtimes = case_runtimes(run)
    cases = {}
    for row in sorted(summary["rows"], key=lambda row: row["id"]):
        case = {"phase": row["phase"], "fixture": row["fixture"]}
        if row["status"] == "UNSUPPORTED":
            case["status"] = "UNSUPPORTED"
            reason = (row.get("evaluation") or {}).get("reason")
            if reason:
                case["reason"] = reason
        elif row["status"] in ("PASS", "YELLOW", "FAIL"):
            # The verdict is the reference comparison; only that coilEM solved the case is recorded.
            values, meshes = case_values(row)
            case.update(status="COMPLETE", values=values, mesh_elements=meshes, runtime_s=runtimes.get(row["id"]))
        else:
            raise FixtureResultsError(f"{row['id']} was not solved ({row['status']})")
        cases[row["id"]] = case

    results = {
        "schema": SCHEMA,
        "coilem_version": version or measured_version(identity["commit"], root),
        "platform": _platform_key(identity),
        "measured_commit": identity["commit"],
        "protocol_version": identity["protocol_version"],
        "harness_version": identity["harness_version"],
        "suite_sha256": run["selection"]["spec_sha256"],
        "solver": _solver(summary["rows"]),
        "environment": {key: identity[key] for key in sorted(ENVIRONMENT_KEYS)},
        "run": {"started_at": run["started_at"], "completed_at": run["completed_at"]},
        "physics_files": dict(sorted(physics_files.items())),
        "cases": cases,
    }
    validate(results)
    return results


def build_cells(run: Path, *, root: Path = ROOT, physics_files: dict | None = None, version: str | None = None) -> dict:
    """The fixture results of one complete Benchmark 2.0 run: every value of every cell."""

    from backend.benchmark_suite import grid, grid_run

    manifest = json.loads((run / grid_run.MANIFEST).read_text(encoding="utf-8"))
    found = json.loads((run / grid_run.RESULTS).read_text(encoding="utf-8"))
    if manifest.get("schema") != "coilem.benchmark_grid_run/v1" or found.get("schema") != "coilem.benchmark_grid_results/v1":
        raise FixtureResultsError("Not a coilem benchmark 2.0 run")
    identity = manifest["identity"]
    if manifest["status"] != "COMPLETE":
        raise FixtureResultsError("Only a complete run of every cell can be recorded")
    if identity.get("installation") != "source" or identity.get("dirty") or not COMMIT.match(identity.get("commit") or ""):
        raise FixtureResultsError("The run must measure a clean, committed source checkout")
    suite = json.loads((root / SUITE).read_text(encoding="utf-8"))
    registered = grid.cells(suite, root)
    if manifest["selection"] != {"suite_version": grid.VERSION, "cells": {cell["id"]: cell["config_sha256"] for cell in registered}}:
        raise FixtureResultsError("The run did not solve exactly the cells of this checkout's benchmark")
    if len(found.get("solvers") or []) != 1:
        raise FixtureResultsError(f"Expected one solver across the run, found {found.get('solvers') or 'none'}")
    if physics_files is None:
        from backend.benchmark_suite.physics import physics_sources

        measured = identity["source_files"]
        sources = physics_sources(root)
        missing = [path for path in sources if path not in measured]
        if missing:
            raise FixtureResultsError(f"The run did not record these physics sources: {', '.join(missing)}")
        physics_files = {path: measured[path] for path in sources}
    fixtures = {case["id"]: case["jobs"][0]["fixture"] for case in suite["cases"] if case.get("jobs")}
    solved = {item["id"]: item for item in manifest["cells"]}
    cells = {}
    for cell in registered:
        row = found["cells"][cell["id"]]
        # The curves come from the solve's own result file, which the run recorded by its hash.
        result = run / solved[cell["id"]]["result"]
        if _sha256(result) != solved[cell["id"]].get("result_sha256"):
            raise FixtureResultsError(f"{cell['id']}: its result file is not the one the run recorded")
        try:
            curves = grid.curves(cell, json.loads(result.read_text(encoding="utf-8"))["result"])
        except ValueError as error:
            raise FixtureResultsError(str(error)) from error
        cells[cell["id"]] = {
            "motor": cell["motor"],
            "point": cell["point"],
            "fixture": fixtures[cell["fixture_case"]],
            "request_sha256": cell["config_sha256"],
            "operating_point": row["operating_point"],
            "values": row["values"],
            "curves": curves,
            "mesh_elements": row["mesh_elements"],
            "runtime_s": row["runtime_s"],
        }
    results = {
        "schema": CELL_SCHEMA,
        "coilem_version": version or measured_version(identity["commit"], root),
        "platform": _platform_key(identity),
        "measured_commit": identity["commit"],
        "benchmark_version": grid.VERSION,
        "harness_version": identity["harness_version"],
        "solver": found["solvers"][0],
        "torque_method": found["torque_method"],
        "environment": {key: identity[key] for key in sorted(ENVIRONMENT_KEYS)},
        "run": {"started_at": manifest["started_at"], "completed_at": manifest["completed_at"]},
        "physics_files": dict(sorted(physics_files.items())),
        "cells": cells,
    }
    validate(results)
    return results


# Markdown


def _number(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, int):
        return f"{value:,}"
    return f"{value:.6g}"


def _hours(started: str, completed: str) -> str:
    seconds = (datetime.fromisoformat(completed) - datetime.fromisoformat(started)).total_seconds()
    hours, rest = divmod(round(seconds / 60), 60)
    return f"{hours} h {rest} min" if hours else f"{rest} min"


def _value_columns(cases: list) -> list:
    names = {name for case in cases for name in case.get("values", {})}
    staged = sorted((name for name in names if STAGED_VALUE.match(name)), key=lambda name: ("standard" not in name, name))
    return [name for name in VALUES if name in names] + staged


def _label(name: str) -> str:
    staged = STAGED_VALUE.match(name)
    if staged:
        return f"Mean torque, {staged.group(1).removeprefix('native-')} angle grid (N·m)"
    return VALUES[name]


def render_cells(results: dict) -> str:
    """The Markdown generated from the fixture results of a Benchmark 2.0 run."""

    from backend.benchmark_suite import grid

    cells = results["cells"]
    lines = [
        f"# coilEM {results['coilem_version']} fixture results: {results['platform']}",
        "",
        NOTE,
        "",
        *(f"- {fact}" for fact in _cell_facts(results, "`")),
        "",
        "The machine-readable file is beside this one; it also holds each cell's curves. "
        f"[{results['platform']}.pdf]({results['platform']}.pdf) shows these tables with each motor's back-EMF, cogging "
        f"torque and torque curves, and [{fixture_changes.PAGE_FILE}]({fixture_changes.PAGE_FILE}) says what changed since "
        "earlier releases. Reproduce with `coilem benchmark --suite 2.0` "
        "on the same release; the [fixture results README](../README.md) says what to expect.",
    ]
    return "\n".join(lines + grid.motor_tables(cells.values())) + "\n"


def _cell_facts(results: dict, quote: str = "") -> list[str]:
    """What a Benchmark 2.0 result measured, where and for how long."""

    from backend.benchmark_suite import grid

    environment = results["environment"]
    dependencies = ", ".join(f"{name} {version}" for name, version in sorted(environment["dependencies"].items()))
    cells = results["cells"]
    return [
        f"Measured commit {quote}{results['measured_commit']}{quote}, solver {quote}{results['solver']}{quote}.",
        f"Benchmark {results['benchmark_version']}, harness {results['harness_version']}. Torque is the weighted stress tensor.",
        *grid.distributed_note(cells.values()),
        f"{environment['platform']}, Python {environment['python']}; {dependencies}.",
        f"{len({cell['motor'] for cell in cells.values()})} motors, {len(cells)} cells (a motor at an operating point) in "
        f"{_hours(results['run']['started_at'], results['run']['completed_at'])}.",
    ]


def pdf_marker(results_text: str, sections: list) -> str:
    """Names the results file and the comparison a PDF was drawn from; the PDF carries it as its subject."""

    drawn = results_text + "\n" + json.dumps(sections, sort_keys=True, ensure_ascii=False)
    return "coilem-fixture-results sha256:" + hashlib.sha256(drawn.encode("utf-8")).hexdigest()


def render_pdf(results: dict, sections: list, marker: str) -> bytes:
    """The PDF of a Benchmark 2.0 result: its tables, and each motor's curves."""

    from backend.benchmark_suite import grid_pdf, grid_picture

    return grid_pdf.render(
        f"coilEM {results['coilem_version']} fixture results: {results['platform']}", [NOTE, " ".join(_cell_facts(results))],
        results["cells"].values(), sections=sections, marker=marker, pictures=grid_picture.registered(),
        footer=f"coilEM {results['coilem_version']} fixture results · {results['platform']} · "
               f"measured commit {results['measured_commit'][:12]}")


def render(results: dict) -> str:
    """The Markdown table generated from a fixture results file."""

    if results.get("schema") == CELL_SCHEMA:
        return render_cells(results)
    environment = results["environment"]
    dependencies = ", ".join(f"{name} {version}" for name, version in sorted(environment["dependencies"].items()))
    lines = [
        f"# coilEM {results['coilem_version']} fixture results: {results['platform']}",
        "",
        NOTE,
        "",
        f"- Measured commit `{results['measured_commit']}`, solver `{results['solver']}`.",
        f"- Protocol {results['protocol_version']} (suite SHA-256 `{results['suite_sha256'][:12]}`), "
        f"harness {results['harness_version']}.",
        f"- {environment['platform']}, Python {environment['python']}; {dependencies}.",
        f"- All {len(results['cases'])} cases in "
        f"{_hours(results['run']['started_at'], results['run']['completed_at'])}.",
        "",
        "The machine-readable file is beside this one. Reproduce with `coilem benchmark` "
        "on the same release; the [fixture results README](../README.md) says what to expect.",
    ]
    cases = results["cases"]
    for phase, title in PHASES.items():
        solved = [(case_id, case) for case_id, case in cases.items() if case["phase"] == phase and case["status"] == "COMPLETE"]
        if not solved:
            continue
        columns = _value_columns([case for _, case in solved])
        meshes = sorted({stage for _, case in solved for stage in case["mesh_elements"]})
        if all(len(set(case["mesh_elements"].values())) == 1 for _, case in solved):
            meshes = meshes[:1]  # every stage of a case used the same mesh
        mesh_labels = ["Mesh elements" if len(meshes) == 1 else f"Mesh elements, {stage.removeprefix('native-')}"
                       for stage in meshes]
        header = ["Case", *(_label(name) for name in columns), *mesh_labels, "Time (s)"]
        lines += ["", f"## {phase}: {title}", "", "| " + " | ".join(header) + " |",
                  "| --- | " + " | ".join("---:" for _ in header[1:]) + " |"]
        for case_id, case in solved:
            cells = [f"`{case_id}`", *(_number(case["values"].get(name)) for name in columns),
                     *(_number(case["mesh_elements"].get(stage, next(iter(case["mesh_elements"].values()))))
                       for stage in meshes),
                     _number(case.get("runtime_s"))]
            lines.append("| " + " | ".join(cells) + " |")
    unsupported = [(case_id, case) for case_id, case in cases.items() if case["status"] == "UNSUPPORTED"]
    if unsupported:
        lines += ["", "## Not solved by this release", ""]
        lines += [f"- `{case_id}`: {case.get('reason', 'unsupported')}" for case_id, case in unsupported]
    return "\n".join(lines) + "\n"


# Check


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise FixtureResultsError(message)


def _finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_header(results: dict, strings: tuple) -> None:
    """The fields every schema shares: what was measured, where, and with which physics."""

    _require(VERSION.match(str(results["coilem_version"])) is not None, "coilem_version must be X.Y.Z")
    _require(PLATFORM.match(str(results["platform"])) is not None, "platform must look like macos-arm64")
    _require(COMMIT.match(str(results["measured_commit"])) is not None, "measured_commit must be a full commit")
    for key in strings:
        _require(isinstance(results[key], str) and results[key], f"{key} must be a string")
    environment = results["environment"]
    _require(isinstance(environment, dict) and set(environment) == ENVIRONMENT_KEYS, "environment fields")
    _require(isinstance(environment["dependencies"], dict)
             and all(isinstance(v, str) for v in environment["dependencies"].values()), "environment dependencies")
    _require(isinstance(results["run"], dict) and set(results["run"]) == RUN_KEYS, "run fields")
    for key in RUN_KEYS:
        datetime.fromisoformat(results["run"][key])
    files = results["physics_files"]
    _require(isinstance(files, dict) and files and all(SHA256.match(str(v)) for v in files.values()),
             "physics_files must map paths to SHA-256")


def _repository_path(value) -> bool:
    return (isinstance(value, str) and value.startswith("benchmarks/") and ".." not in value.split("/")
            and "\\" not in value and ":" not in value)


def validate_cells(results: dict) -> None:
    """Schema v2. Every field, operating point and value name is on a closed list."""

    from backend.benchmark_suite import grid

    _require(set(results) == CELL_TOP_KEYS,
             f"fields must be exactly {sorted(CELL_TOP_KEYS)}; found {sorted(set(results) ^ CELL_TOP_KEYS)}")
    _validate_header(results, ("benchmark_version", "harness_version", "solver"))
    _require(results["torque_method"] == "weighted_stress", "torque_method must be weighted_stress")
    names = {key for key, _, _ in grid.OUTPUTS}
    cells = results["cells"]
    _require(isinstance(cells, dict) and cells, "cells must not be empty")
    for cell_id, cell in cells.items():
        where = f"cell {cell_id}"
        _require(isinstance(cell, dict) and set(cell) == CELL_KEYS, f"{where}: fields must be exactly {sorted(CELL_KEYS)}")
        _require(cell["point"] in grid.POINTS and cell_id == f"{cell['motor']}@{cell['point']}",
                 f"{where}: must be named <motor>@<operating point>")
        _require(re.fullmatch(r"[a-z0-9_]+", str(cell["motor"])) is not None, f"{where}: motor name")
        _require(_repository_path(cell["fixture"]), f"{where}: fixture must be a repository path")
        _require(SHA256.match(str(cell["request_sha256"])) is not None, f"{where}: request_sha256")
        point = cell["operating_point"]
        _require(isinstance(point, dict) and set(point) == POINT_KEYS, f"{where}: operating point fields")
        _require(point["excitation"] in EXCITATIONS, f"{where}: excitation")
        _require(point["current_convention"] in (None, "peak", "rms", "plateau"), f"{where}: current convention")
        _require(isinstance(point["mesh"], str) and point["mesh"], f"{where}: mesh")
        for key in ("current_A", "current_angle_deg", "magnet_temperature_C", "speed_rpm"):
            _require(point[key] is None or _finite(point[key]), f"{where}: {key} must be a number")
        values = cell["values"]
        _require(isinstance(values, dict) and values, f"{where}: values")
        for name, value in values.items():
            _require(name in names, f"{where}: value {name!r} is not allowed")
            _require(_finite(value), f"{where}: {name} must be a finite number")
        _require(set(values) == set(grid.reports(cell["point"])),
                 f"{where}: values must be exactly {', '.join(grid.reports(cell['point']))}")
        shapes = grid.curve_shapes(cell["point"])
        curves = cell["curves"]
        _require(isinstance(curves, dict) and set(curves) == set(shapes), f"{where}: curves must be exactly {', '.join(shapes)}")
        for name, series in shapes.items():
            curve = curves[name]
            _require(isinstance(curve, dict) and set(curve) == {grid.ANGLE, *series}, f"{where}: fields of the {name} curve")
            _require(all(isinstance(samples, list) for samples in curve.values())
                     and len({len(samples) for samples in curve.values()}) == 1 and len(curve[grid.ANGLE]) >= 2,
                     f"{where}: the {name} curve needs the same number of samples, two or more, in each series")
            _require(all(_finite(value) for samples in curve.values() for value in samples),
                     f"{where}: the {name} curve must hold finite numbers")
        count = cell["mesh_elements"]
        _require(isinstance(count, int) and not isinstance(count, bool) and count > 0, f"{where}: mesh element count")
        _require(_finite(cell["runtime_s"]) and cell["runtime_s"] >= 0, f"{where}: runtime_s")


def validate(results: dict) -> None:
    """Refuse anything but coilEM's own values: every field is on a closed list."""

    _require(isinstance(results, dict) and results.get("schema") in (SCHEMA, CELL_SCHEMA), f"schema must be {SCHEMA} or {CELL_SCHEMA}")
    if results["schema"] == CELL_SCHEMA:
        return validate_cells(results)
    _require(set(results) == TOP_KEYS, f"fields must be exactly {sorted(TOP_KEYS)}; found {sorted(set(results) ^ TOP_KEYS)}")
    _require(VERSION.match(str(results["coilem_version"])) is not None, "coilem_version must be X.Y.Z")
    _require(PLATFORM.match(str(results["platform"])) is not None, "platform must look like macos-arm64")
    _require(COMMIT.match(str(results["measured_commit"])) is not None, "measured_commit must be a full commit")
    _require(SHA256.match(str(results["suite_sha256"])) is not None, "suite_sha256 must be a SHA-256")
    for key in ("protocol_version", "harness_version", "solver"):
        _require(isinstance(results[key], str) and results[key], f"{key} must be a string")
    environment = results["environment"]
    _require(isinstance(environment, dict) and set(environment) == ENVIRONMENT_KEYS, "environment fields")
    _require(isinstance(environment["dependencies"], dict)
             and all(isinstance(v, str) for v in environment["dependencies"].values()), "environment dependencies")
    _require(isinstance(results["run"], dict) and set(results["run"]) == RUN_KEYS, "run fields")
    for key in RUN_KEYS:
        datetime.fromisoformat(results["run"][key])
    files = results["physics_files"]
    _require(isinstance(files, dict) and files and all(SHA256.match(str(v)) for v in files.values()),
             "physics_files must map paths to SHA-256")
    cases = results["cases"]
    _require(isinstance(cases, dict) and cases, "cases must not be empty")
    for case_id, case in cases.items():
        where = f"case {case_id}"
        _require(isinstance(case, dict) and set(case) <= CASE_KEYS, f"{where}: fields must be within {sorted(CASE_KEYS)}")
        _require(case.get("phase") in PHASES, f"{where}: unknown phase")
        fixture = case.get("fixture")
        _require(isinstance(fixture, str) and fixture.startswith("benchmarks/") and ".." not in fixture.split("/")
                 and "\\" not in fixture and ":" not in fixture, f"{where}: fixture must be a repository path")
        _require(case.get("status") in STATUSES, f"{where}: status must be one of {STATUSES}")
        if case["status"] == "UNSUPPORTED":
            _require(set(case) <= {"phase", "fixture", "status", "reason"}, f"{where}: an unsupported case has no values")
            continue
        _require("reason" not in case, f"{where}: a solved case has no reason")
        values = case.get("values")
        _require(isinstance(values, dict) and values, f"{where}: values")
        for name, value in values.items():
            _require(name in VALUES or STAGED_VALUE.match(name) is not None, f"{where}: value {name!r} is not allowed")
            _require(_finite(value), f"{where}: {name} must be a finite number")
        meshes = case.get("mesh_elements")
        _require(isinstance(meshes, dict) and meshes, f"{where}: mesh_elements")
        for stage, count in meshes.items():
            _require(stage == "native" or stage.startswith("native-"), f"{where}: mesh stage {stage!r} is not coilEM's")
            _require(count is None or (isinstance(count, int) and not isinstance(count, bool) and count > 0),
                     f"{where}: mesh element count")
        runtime = case.get("runtime_s")
        _require(runtime is None or (_finite(runtime) and runtime >= 0), f"{where}: runtime_s")


def check(root: Path = ROOT, *, release: str | None = None) -> list[str]:
    """Problems with the private fixture results; an empty list when there are none."""

    folder = root / FOLDER
    problems = []
    if not folder.is_dir():
        return [f"{FOLDER} is missing"] if release else []
    try:
        found = fixture_changes.releases(folder)
    except (ValueError, OSError):
        found = {}  # an unreadable file is reported below, where each file is read
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.name != ".DS_Store"):
        relative = path.relative_to(folder).as_posix()
        if relative in ("README.md", fixture_changes.BASELINE_FILE):
            continue
        parts = relative.split("/")
        if len(parts) == 2 and VERSION.match(parts[0]) and parts[1] in (fixture_changes.PAGE_FILE, fixture_changes.REASONS_FILE):
            if parts[0] not in found:
                problems.append(f"{FOLDER}/{relative}: this release has no Benchmark 2.0 results to compare")
            continue
        if len(parts) != 2 or not VERSION.match(parts[0]) or path.suffix not in (".json", ".md", ".pdf") \
                or not PLATFORM.match(path.stem):
            problems.append(f"{FOLDER}/{relative}: only <version>/<platform>.json, .md and .pdf, "
                            f"{fixture_changes.PAGE_FILE} and {fixture_changes.REASONS_FILE} belong here")
            continue
        if path.suffix in (".md", ".pdf"):
            if not path.with_suffix(".json").is_file():
                problems.append(f"{FOLDER}/{relative}: has no JSON beside it")
            continue
        try:
            results = json.loads(path.read_text(encoding="utf-8"))
            validate(results)
            _require(results["coilem_version"] == parts[0], f"coilem_version is not {parts[0]}")
            _require(results["platform"] == path.stem, f"platform is not {path.stem}")
            markdown = path.with_suffix(".md")
            _require(markdown.is_file() and markdown.read_text(encoding="utf-8") == render(results),
                     "its Markdown is missing or differs from the one generated from it")
        except (ValueError, KeyError, TypeError) as error:
            problems.append(f"{FOLDER}/{relative}: {error}")
    for version, platforms in found.items():
        again = f"run `python -m tools.release.fixture_results report {version}`"
        try:
            changes = fixture_changes.page(folder, version, found)
        except (ValueError, KeyError, TypeError) as error:
            problems.append(f"{FOLDER}/{version}: cannot be compared with earlier releases: {error}")
            continue
        page = folder / version / fixture_changes.PAGE_FILE
        if not page.is_file() or page.read_text(encoding="utf-8") != changes:
            problems.append(f"{FOLDER}/{version}/{fixture_changes.PAGE_FILE}: is missing or differs from the generated one; {again}")
        for platform in platforms:
            results = folder / version / f"{platform}.json"
            marker = pdf_marker(results.read_text(encoding="utf-8"),
                                fixture_changes.sections(folder, version, platform, found)).encode("ascii")
            drawn = results.with_suffix(".pdf")
            if not drawn.is_file() or marker not in drawn.read_bytes():
                problems.append(f"{FOLDER}/{version}/{platform}.pdf: is missing or was not drawn from these results; {again}")
        problems += [f"{FOLDER}/{problem}" for problem in fixture_changes.gate(folder, version, found)]
    problems += [f"{FOLDER}/{problem}" for problem in fixture_changes.baseline_problems(folder, found)]
    if release is not None:
        problems += _release_problems(folder, release, root)
    return problems


def locked_versions(root: Path = ROOT) -> dict:
    """``{package: {versions}}`` pinned in requirements.lock."""

    pins: dict = {}
    for line in (root / "requirements.lock").read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Za-z0-9_.-]+)==([^;\s]+)", line.strip())
        if match:
            pins.setdefault(match.group(1).lower(), set()).add(match.group(2))
    return pins


def _release_problems(folder: Path, release: str, root: Path = ROOT) -> list[str]:
    """The release's results must describe this checkout's physics: its sources and its pinned mesher."""

    from backend.benchmark_suite.physics import LEGACY_MESH_PINS, PHYSICS_DEPENDENCIES, physics_sources

    paths = sorted(path for path in (folder / release).glob("*.json") if path.name != fixture_changes.REASONS_FILE) \
        if (folder / release).is_dir() else []
    if not paths:
        return [f"{FOLDER}/{release}: no fixture results for this release"]
    current = {path: _sha256(root / path) for path in physics_sources(root)}
    pins = locked_versions(root)
    problems = []
    for path in paths:
        results = json.loads(path.read_text(encoding="utf-8"))
        where = f"{FOLDER}/{release}/{path.name}"
        measured = results.get("physics_files") or {}
        differs = sorted(name for name in set(current) | set(measured) if current.get(name) != measured.get(name))
        if differs:
            problems.append(f"{where}: measured other physics sources than this checkout: {', '.join(differs[:8])}"
                            + (f" and {len(differs) - 8} more" if len(differs) > 8 else ""))
        dependencies = (results.get("environment") or {}).get("dependencies") or {}
        # Older summaries have no mesher field. Either package identifies a legacy run, which requires both.
        legacy = bool(dependencies.keys() & LEGACY_MESH_PINS.keys())
        expected = LEGACY_MESH_PINS if legacy else {name: pins.get(name, set()) for name in PHYSICS_DEPENDENCIES}
        for name, versions in expected.items():
            if dependencies.get(name) not in versions:
                problems.append(f"{where}: measured {name} {dependencies.get(name)}, expected "
                                f"{', '.join(sorted(versions)) or 'a pinned version'}")
    return problems


def dump(results: dict) -> str:
    """The results as JSON, each curve's samples on one line."""

    text = json.dumps(results, indent=2, allow_nan=False, ensure_ascii=False)
    return re.sub(r"\[\n\s+(-?[0-9][^\[\]{}\"]*?)\n\s+\]",
                  lambda match: "[" + re.sub(r",\n\s+", ", ", match.group(1)) + "]", text) + "\n"


def write(results: dict, root: Path = ROOT) -> Path:
    """Write a result's JSON, then everything ``report`` derives for its release."""

    target = root / FOLDER / results["coilem_version"] / f"{results['platform']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dump(results), encoding="utf-8", newline="\n")
    report(results["coilem_version"], root)
    return target


def report(version: str, root: Path = ROOT) -> list[Path]:
    """Write what is derived from a release's results: each platform's Markdown and PDF, and the comparison page."""

    folder = root / FOLDER
    paths = sorted(path for path in (folder / version).glob("*.json") if path.name != fixture_changes.REASONS_FILE) \
        if VERSION.match(version) and (folder / version).is_dir() else []
    if not paths:
        raise FixtureResultsError(f"{FOLDER}/{version}: no fixture results")
    written = []
    for path in paths:
        path.with_suffix(".md").write_text(render(json.loads(path.read_text(encoding="utf-8"))), encoding="utf-8", newline="\n")
        written.append(path.with_suffix(".md"))
    found = fixture_changes.releases(folder)
    if version in found:
        changes = fixture_changes.page(folder, version, found)
        page = folder / version / fixture_changes.PAGE_FILE
        page.write_text(changes, encoding="utf-8", newline="\n")
        written.append(page)
        for platform, results in found[version].items():
            path = folder / version / f"{platform}.json"
            sections = fixture_changes.sections(folder, version, platform, found)
            path.with_suffix(".pdf").write_bytes(render_pdf(results, sections, pdf_marker(path.read_text(encoding="utf-8"), sections)))
            written.append(path.with_suffix(".pdf"))
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    build_parser = commands.add_parser("build", help="write the fixture results of a complete benchmark run")
    build_parser.add_argument("run", type=Path, help="the output folder of a complete `coilem benchmark --suite 2.0` run "
                              "(or the report folder of an A-F run, holding benchmark_summary.json)")
    report_parser = commands.add_parser("report", help="write a release's Markdown, PDF and comparison page from its results")
    report_parser.add_argument("version")
    baseline_parser = commands.add_parser("baseline", help="make a release the baseline that later releases are compared with")
    baseline_parser.add_argument("version")
    baseline_parser.add_argument("--reason", required=True, help="why the baseline is set or moved; kept in its history")
    check_parser = commands.add_parser("check", help="verify the private fixture results")
    check_parser.add_argument("--release", help="also require results for this version that match this checkout's physics")
    args = parser.parse_args(argv)
    if args.command in ("report", "baseline"):
        try:
            if args.command == "baseline":
                record = fixture_changes.set_baseline(ROOT / FOLDER, args.version, args.reason, date.today().isoformat())
                print(f"The baseline is {record['baseline']}.")
            for path in report(args.version):
                print(path.relative_to(ROOT))
        except (FixtureResultsError, fixture_changes.FixtureChangesError) as error:
            raise SystemExit(f"Not written: {error}") from error
        return 0
    if args.command == "build":
        try:
            if (args.run / "benchmark_summary.json").is_file():
                results = build(json.loads((args.run / "benchmark_summary.json").read_text(encoding="utf-8")))
            else:
                results = build_cells(args.run)
        except FixtureResultsError as error:
            raise SystemExit(f"No record written for {error}") from error
        except OSError as error:
            raise SystemExit(f"No record written for {args.run} is not a benchmark run folder ({error})") from error
        target = write(results)
        size = f"{len(results['cells'])} cells" if "cells" in results else f"{len(results['cases'])} cases"
        print(f"{results['platform']}: {size} -> {target.relative_to(ROOT)}, with its Markdown"
              + (f", PDF and {fixture_changes.PAGE_FILE}" if "cells" in results else ""))
        return 0
    problems = check(release=args.release)
    for problem in problems:
        print(problem, file=sys.stderr)
    if not problems:
        print("fixture results check passed")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
