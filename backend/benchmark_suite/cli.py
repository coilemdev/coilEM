"""Run native fields and reuse compatible, immutable reference evidence."""

from __future__ import annotations

import argparse
import copy
import os
import shutil
import subprocess
import sys
from pathlib import Path

from backend.benchmark_suite import HARNESS_VERSION, PHASE_LABELS, PROTOCOL_VERSION
from backend.benchmark_suite.bldc_metrics import validate_lane_result
from backend.benchmark_suite.contract import (
    CHECKOUT,
    DATA_ROOT,
    DEFAULT_BUNDLE,
    ROOT,
    SPEC,
    canonical,
    checked_json,
    identity,
    now,
    read,
    run_lock,
    sha,
    write,
)
from backend.benchmark_suite.dq_metrics import with_dq_gates
from backend.benchmark_suite.hardware import no_load_back_emf_line_to_line
from backend.benchmark_suite.metrics import energy_balance_ratio, evaluate_abc, evaluate_bldc, validate_abc
from backend.benchmark_suite.references import load_bundle, load_suite, verify_materials
from backend.benchmark_suite.report import build
from backend.benchmark_suite.worker import compact

# Each job's native runtime (meshes, field frames, solve cache) can reach about
# 1 GB. It is deleted when the job finishes, and no job starts below this much
# free space on the output drive (#71).
DEFAULT_MIN_FREE_GB = 3.0


class DiskFloorError(ValueError):
    """Free space on the output drive fell below the floor between jobs."""


def check_free_space(output, job, floor_gb):
    free = shutil.disk_usage(output).free
    if free < floor_gb * 1e9:
        raise DiskFloorError(
            f"Stopped before {job['case_id']} / {job['stage']}: the output drive has {free / 1e9:.1f} GB free, "
            f"below the {floor_gb:g} GB floor. Free some space, then rerun with --resume to continue from this job."
        )


def native_runtime_root(directory):
    path = str((directory / "native-runtime").resolve())
    if os.name == "nt":
        # Persisted mesh/frame filenames can exceed Windows' legacy 260-character limit.
        return "\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path
    return path


def inputs(spec, selected):
    golden = checked_json(DATA_ROOT, spec["golden"], spec["golden_sha256"])
    configs, protocols = {}, {}
    for case in selected:
        for job in case["jobs"]:
            config = checked_json(DATA_ROOT, job["fixture"], job["fixture_sha256"])
            if canonical(config) != job["input_sha256"]:
                raise ValueError(f"Registered request mismatch: {case['id']}")
            configs[case["id"], job["stage"]] = config
        if case["phase"] == "D":
            protocols[case["id"]] = checked_json(DATA_ROOT, case["protocol"], case["protocol_sha256"])
            if spec["protocol_version"] in {"1.3.0", "1.4.0"}:
                from backend.benchmark_suite.bldc_metrics import golden_sector

                protocol = protocols[case["id"]]
                if not isinstance(protocol.get("current_angle_convention"), dict):
                    raise ValueError("Protocol 1.3 requires an explicit BLDC current-angle convention")
                golden_sector(0.0, protocol)
    return configs, protocols, golden


def hardware_targets(selected):
    """Measured hardware data for cases that register an exploratory correlation."""

    return {
        case["id"]: checked_json(DATA_ROOT, case["hardware_reference"]["file"], case["hardware_reference"]["sha256"])
        for case in selected
        if case.get("hardware_reference")
    }


def verify_artifact(output, job, registered_identity):
    request = read(output / job["request"])
    if sha(output / job["request"]) != job["request_sha256"] or request["identity"] != registered_identity:
        raise ValueError("Registered job request changed")
    path = output / job["result"]
    if job.get("result_sha256") and sha(path) != job["result_sha256"]:
        raise ValueError("Registered native evidence changed")
    data = read(path)
    if data["request_sha256"] != job["request_sha256"]:
        raise ValueError("Native evidence belongs to a different request")
    if data["status"] == "COMPLETE" and (data["identity_before"] != registered_identity or data["identity_after"] != registered_identity):
        raise ValueError("Native evidence runtime identity mismatch")
    return data


def evaluate(output, manifest, selected, configs, protocols, golden, references, hardware=None):
    rows = []
    for case in selected:
        jobs = [j for j in manifest["jobs"] if j["case_id"] == case["id"]]
        measurements, sector_repeats = {}, {}
        for job in jobs:
            if sha(output / job["request"]) != job["request_sha256"]:
                raise ValueError("Registered request changed")
            if job["status"] == "COMPLETE":
                data = verify_artifact(output, job, manifest["identity"])
                measurements[job["stage"]] = compact(data["result"]) if case["phase"] == "D" else data["result"]
                # What a sector request (protocol 1.11.0) actually solved: None is the full motor.
                if read(output / job["request"])["config"]["solve_params"].get("symmetry") == "auto":
                    sector_repeats[job["stage"]] = data["result"]["solve_metadata"].get("sector_repeats")
        reference = references.get(case["id"])
        if all(j["status"] == "UNSUPPORTED" for j in jobs):
            evaluation = {"status": "UNSUPPORTED", "gates": [], "reason": jobs[0]["reason"]}
        elif any(j["status"] == "ERROR" for j in jobs):
            evaluation = {"status": "ERROR", "gates": [], "errors": [j.get("error") for j in jobs if j["status"] == "ERROR"]}
        elif len(measurements) != len(jobs):
            evaluation = {"status": "INCOMPLETE", "gates": []}
        elif manifest["smoke"]:
            evaluation = {"status": "NON_GATING_SMOKE", "gates": [], "reason": "Reduced grid; historical numerical gates not evaluated"}
        elif case["phase"] == "D":
            raw = {s: {"result": v} for s, v in measurements.items()}
            if reference is not None:
                raw["femm-standard"] = {"result": reference}
            try:
                evaluation = evaluate_bldc(protocols[case["id"]], raw, golden)
            except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
                evaluation = {"status": "INCOMPLETE", "gates": [], "reason": str(exc)}
        elif case["phase"] == "E":
            # Cogging (protocol 1.7.0): its own gates, with the case's registered floor.
            # Imported here, so --help and listing stay free of the solver models.
            from backend.benchmark_suite.cogging_metrics import evaluate_cogging

            try:
                evaluation = evaluate_cogging(measurements["native"], reference, configs[case["id"], "native"], case["cogging_floor_Nm"])
            except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
                evaluation = {"status": "INCOMPLETE", "gates": [], "reason": str(exc)}
        else:
            try:
                evaluation = evaluate_abc(measurements["native"], reference, configs[case["id"], "native"])
                # Registered λd/λq points (protocol 1.6.0) add their gates on top of the amplitude gates.
                if case.get("dq_reference") and reference is not None and evaluation["status"] in ("PASS", "YELLOW", "FAIL"):
                    evaluation = with_dq_gates(evaluation, measurements["native"], reference, configs[case["id"], "native"])
            except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
                evaluation = {"status": "INCOMPLETE", "gates": [], "reason": str(exc)}
        row = {
            "id": case["id"],
            "phase": case["phase"],
            "fixture": case["jobs"][0]["fixture"],
            "status": evaluation["status"],
            "evaluation": evaluation,
            "measurements": measurements,
            "reference": reference,
            "configurations": {job["stage"]: read(output / job["request"])["config"] for job in jobs},
            "reference_mode": "FROZEN_REFERENCE" if reference is not None and not manifest["smoke"] else "NOT_COMPARED",
        }
        if case["phase"] == "D":
            row["protocol"] = protocols[case["id"]]
        elif case["phase"] == "E":
            row["base_case"] = case["base_case"]
        else:
            # Diagnostic only, outside the recorded evaluation: torque over the
            # torque its own back-EMF and current imply (#80).
            config = configs[case["id"], "native"]
            native = measurements.get("native")
            row["energy_balance"] = {
                "candidate_ratio": energy_balance_ratio(native, config) if native else None,
                "reference_ratio": energy_balance_ratio(reference, config) if reference is not None else None,
            }
        if case.get("experimental_rotor"):
            row["experimental_rotor"] = True
        if sector_repeats:
            # Row level, outside the evaluation: which region each stage solved.
            row["sector_repeats"] = sector_repeats
        targets = (hardware or {}).get(case["id"])
        if targets is not None and not manifest["smoke"] and "native" in measurements:
            # Row level, outside the evaluation, so registered gate results stay unchanged.
            try:
                row["hardware_comparison"] = {
                    "reference": case["hardware_reference"],
                    **no_load_back_emf_line_to_line(measurements["native"], configs[case["id"], "native"], targets),
                }
            except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
                row["hardware_comparison"] = {"reference": case["hardware_reference"], "status": "INCOMPLETE", "reason": str(exc)}
        rows.append(row)
    return rows


def solve_sequence(selected, order=None):
    """The selected cases in the order they are solved: ``order``'s ids first, then the rest in suite order.

    Only the solves follow it. Evaluation and reports keep the suite's order.
    """

    rank = {case_id: index for index, case_id in enumerate(order or ())}
    return sorted(selected, key=lambda case: rank.get(case["id"], len(rank)))


def execute(args):
    spec_path = getattr(args, "suite", SPEC).resolve()
    spec = load_suite(spec_path)
    selected = [c for c in spec["cases"] if c["phase"] in args.phases and (not args.case or c["id"] in args.case)]
    if args.case and set(args.case) - {c["id"] for c in selected}:
        raise ValueError("Unknown case or case excluded by --phases")
    if not selected:
        raise ValueError("No cases selected")
    configs, protocols, golden = inputs(spec, selected)
    hardware = hardware_targets(selected)
    if args.list:
        for case in selected:
            print(case["phase"], PHASE_LABELS[case["phase"]], case["id"], ", ".join(j["stage"] for j in case["jobs"]))
        return 0
    if args.out_dir is None:
        raise ValueError("--out-dir is required; use a directory outside the source checkout")
    output = args.out_dir.resolve()
    if output.is_relative_to(ROOT) or (CHECKOUT is not None and output.is_relative_to(CHECKOUT)):
        raise ValueError("Keep generated artifacts outside the source checkout or installation (--out-dir ../benchmark-output/run-id)")
    references, reference_manifest, bundle_sha = {}, {}, None
    if not args.no_reference and not args.smoke:
        reference_manifest, references, bundle_sha = load_bundle(args.reference_bundle.resolve(), spec)
        # Reject corrupt or mismatched frozen numerical arrays before spending time on fields.
        for case in selected:
            reference = references.get(case["id"])
            if reference is None:
                continue
            if case["phase"] == "D":
                validate_lane_result("femm-standard", reference, protocols[case["id"]], golden=golden)
            elif case["phase"] != "E":
                # A cogging reference carries only its period's waveform; evaluate_cogging checks it.
                validate_abc(reference, configs[case["id"], "native"], native=False)
    selection = {
        "case_ids": [c["id"] for c in selected],
        "spec_sha256": sha(spec_path),
        "bundle_sha256": bundle_sha,
        "smoke": args.smoke,
        "no_reference": args.no_reference,
    }
    with run_lock(output):
        path = output / "run_manifest.json"
        if args.report_only:
            manifest = read(path)
            if manifest["selection"] != selection:
                raise ValueError("Report selection or input bundle differs from the registered run")
            return finish(output, manifest, selected, configs, protocols, golden, references, hardware, pdf=args.pdf)
        from backend.magneto2d_adapter import ensure_magneto2d_binary
        from backend.public_policy import PublicConfigError, parse_public_solve_request

        verify_materials(spec["material_contract"])
        binary = ensure_magneto2d_binary()
        runtime = identity(binary, protocol_version=spec["protocol_version"], configs=configs.values())
        if runtime["dirty"] and not args.allow_dirty:
            raise ValueError("Checkout has local changes; commit them or use --allow-dirty to register the actual source hashes")
        if path.exists():
            if not args.resume:
                raise ValueError("Existing run; use --resume or --report-only, or select a new output directory")
            manifest = read(path)
            if manifest["selection"] != selection or manifest["identity"] != runtime:
                raise ValueError("Resume refused: solver, harness, inputs, selection or reference bundle changed")
        else:
            if args.resume:
                raise ValueError("No registered run to resume")
            jobs = []
            for case in solve_sequence(selected, getattr(args, "order", None)):
                for job in case["jobs"]:
                    config = copy.deepcopy(configs[case["id"], job["stage"]])
                    if args.smoke:
                        config["solve_params"].update(solve_quality="custom", rotor_sweep_range_deg=30.0, rotor_step_deg=30.0, mesh_density="coarse")
                    directory = Path("jobs") / case["id"] / job["stage"]
                    record = {
                        "case_id": case["id"],
                        "phase": case["phase"],
                        "stage": job["stage"],
                        "status": "READY",
                        "request": (directory / "request.json").as_posix(),
                        "result": (directory / "result.json").as_posix(),
                        "fixture_sha256": job["fixture_sha256"],
                    }
                    experimental = bool(case.get("experimental_rotor"))
                    try:
                        parse_public_solve_request(config, allow_experimental_rotors=experimental)
                    except PublicConfigError as exc:
                        record.update(status="UNSUPPORTED", reason=str(exc))
                    request = {
                        "config": config,
                        "config_sha256": canonical(config),
                        "identity": runtime,
                        "binary": binary.relative_to(ROOT).as_posix() if binary.is_relative_to(ROOT) else str(binary),
                    }
                    if experimental:
                        request["experimental_rotor"] = True
                    write(output / record["request"], request)
                    record["request_sha256"] = sha(output / record["request"])
                    jobs.append(record)
            manifest = {
                "schema": "coilem.benchmark_run/v1",
                "started_at": now(),
                "identity": runtime,
                "selection": selection,
                "reference_mode": "NONE_SMOKE" if args.smoke else "NATIVE_ONLY" if args.no_reference else "FROZEN_REFERENCE",
                "reference_commit": reference_manifest.get("reference_commit"),
                "reference_commits": reference_manifest.get("reference_commits", []),
                "smoke": args.smoke,
                "jobs": jobs,
                "status": "RUNNING",
            }
            write(path, manifest)
        floor_gb = getattr(args, "min_free_gb", DEFAULT_MIN_FREE_GB)
        keep_runtime = getattr(args, "keep_runtime", False)
        for index, job in enumerate(manifest["jobs"], 1):
            if job["status"] in ("UNSUPPORTED", "ERROR"):
                continue
            directory = (output / job["result"]).parent
            # An orphaned live worker owns this lock; never launch a duplicate.
            with run_lock(directory):
                if (output / job["result"]).exists():
                    data = verify_artifact(output, job, runtime)
                    job.update(status=data["status"], result_sha256=sha(output / job["result"]), error=data.get("error"))
                    write(path, manifest)
                    continue
                if sha(output / job["request"]) != job["request_sha256"]:
                    raise ValueError("Registered request changed")
            try:
                check_free_space(output, job, floor_gb)
            except DiskFloorError:
                manifest.update(status="STOPPED_LOW_DISK")
                write(path, manifest)
                raise
            job.update(status="RUNNING", started_at=now())
            write(path, manifest)
            print(f"[{index}/{len(manifest['jobs'])}] {job['phase']} / {job['case_id']} / {job['stage']}: starting native solve", flush=True)
            env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONUTF8="1", COILEM_USER_DATA_ROOT=native_runtime_root(directory))
            env.pop("PYTHONPATH", None)
            with (directory / "worker.log").open("ab") as log:
                process = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "backend.benchmark_suite.worker",
                        "--request",
                        str(output / job["request"]),
                        "--output",
                        str(output / job["result"]),
                    ],
                    cwd=ROOT,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                job["pid"] = process.pid
                write(path, manifest)
                code = process.wait()
            job.update(exit_code=code, completed_at=now())
            if (output / job["result"]).exists():
                data = verify_artifact(output, job, runtime)
                job.update(status=data["status"], result_sha256=sha(output / job["result"]), error=data.get("error"))
            else:
                job.update(status="ERROR", error="Worker exited without a measurement artifact")
            if not keep_runtime:
                # The measurement is in result.json; the runtime only fed it.
                runtime_directory = Path(native_runtime_root(directory))
                if getattr(args, "archive_runtime", False) and runtime_directory.is_dir():
                    from tools.benchmark_archive import archive_runtime

                    archive_runtime(runtime_directory, directory / "native-runtime.tar.gz")
                else:
                    shutil.rmtree(runtime_directory, ignore_errors=True)
            write(path, manifest)
            print(f"{job['case_id']} / {job['stage']}: {job['status']}", flush=True)
            # Check again before registering or launching the next solve.
            inputs(spec, selected)
            hardware_targets(selected)
            if sha(spec_path) != selection["spec_sha256"]:
                raise ValueError("Registered suite changed")
            if bundle_sha is not None and load_bundle(args.reference_bundle.resolve(), spec)[2] != bundle_sha:
                raise ValueError("Reference bundle changed during the run")
            if identity(binary, protocol_version=spec["protocol_version"], configs=configs.values()) != runtime:
                raise ValueError("Runtime changed; remaining jobs were not launched")
        manifest.update(status="COMPLETE_WITH_ERRORS" if any(j["status"] == "ERROR" for j in manifest["jobs"]) else "COMPLETE", completed_at=now())
        write(path, manifest)
        return finish(output, manifest, selected, configs, protocols, golden, references, hardware, pdf=args.pdf)


def finish(output, manifest, selected, configs, protocols, golden, references, hardware=None, *, pdf=False):
    rows = evaluate(output, manifest, selected, configs, protocols, golden, references, hardware)
    verdict = build(output, manifest, rows, pdf=pdf)
    print(f"{verdict}: {output / 'report/coilem_benchmark_report.html'}", flush=True)
    if any(r["status"] in ("ERROR", "INCOMPLETE") for r in rows):
        return 2
    return 1 if any(r["status"] == "FAIL" for r in rows) else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"Coilem benchmark harness {HARNESS_VERSION} (default protocol {PROTOCOL_VERSION})")
    parser.add_argument("--phases", nargs="+", choices=list(PHASE_LABELS), default=list(PHASE_LABELS))
    parser.add_argument("--case", action="append", help="Select a registered case id; repeat for multiple cases")
    parser.add_argument(
        "--suite", type=Path, default=SPEC,
        help="Select a registered suite; default is the combined A-F protocol 1.10.0",
    )
    parser.add_argument("--reference-bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--list", action="store_true", help="List the verified suite without building or solving")
    parser.add_argument("--resume", action="store_true", help="Resume identical inputs and runtime; reuse completed native jobs")
    parser.add_argument("--report-only", action="store_true", help="Rebuild artifacts from verified recorded measurements")
    parser.add_argument("--no-reference", action="store_true", help="Evaluate native checks; no FEMM parity verdict")
    parser.add_argument("--smoke", action="store_true", help="Reduced coarse grid; never a numerical parity result")
    parser.add_argument("--allow-dirty", action="store_true", help="Explicitly register actual uncommitted source hashes")
    parser.add_argument("--pdf", action="store_true", help="Also export a PDF using the existing reportlab dependency")
    parser.add_argument(
        "--min-free-gb", type=float, default=DEFAULT_MIN_FREE_GB,
        help=f"Stop before a job when the output drive has less free space (default {DEFAULT_MIN_FREE_GB:g} GB)",
    )
    retention = parser.add_mutually_exclusive_group()
    retention.add_argument("--keep-runtime", action="store_true", help="Keep each job's native runtime and solve cache")
    retention.add_argument("--archive-runtime", action="store_true", help="Verify and archive each runtime before cleanup (CI artifacts only)")
    args = parser.parse_args()
    if args.resume and args.report_only:
        parser.error("--resume and --report-only are mutually exclusive")
    try:
        return execute(args)
    except DiskFloorError as exc:
        print(f"Benchmark stopped: {exc}", file=sys.stderr)
        return 2
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Benchmark refused: {exc}", file=sys.stderr)
        return 2
