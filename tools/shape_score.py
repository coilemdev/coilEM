"""Recompute development comparisons from retained reference and native raw solves."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

from backend.benchmark_suite.abc_metrics import compare, pct
from backend.benchmark_suite.bldc_metrics import relative_delta_pct, ripple_pct
from backend.benchmark_suite.cogging_metrics import evaluate_cogging
from backend.benchmark_suite.dq_metrics import reference_dq, with_dq_gates
from backend.cogging import cogging_period, cogging_record
from backend.excitation import resolve_phase_current_sample
from backend.geometry_shapes import shape_metadata
from tools.femm_reference import ir_helpers, phase_f
from tools.shape_benchmark import FEMM5_TOOLS_MISSING, ROOT, SPEC, config_for, digest, rotor_torque, save
from tools.shape_losses import loss_comparison

GRID = phase_f.GRID



def _stored_shape_fields(found):
    """The id and status of each shape, as the v1.0 points recorded them before versions were added."""
    return {part: {"id": found[part]["id"], "status": found[part]["status"]} for part in ("slot", "magnet") if part in found}

def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def checked_points(root, lane, key, config):
    folder = root / lane / key
    if read(folder / "config.json") != config.model_dump(mode="json"):
        raise ValueError(f"{folder} differs from the registered input")
    points = []
    hashes = hashlib.sha256()
    grid = GRID
    if lane.startswith("cogging"):
        grid = [i*cogging_period(config.stator.slot_count, config.rotor.pole_count)[0]/24 for i in range(25)]
    expected = [1] if lane == "independent5" else range(len(grid))
    if len(list(folder.glob("point-*.json"))) != len(expected):
        raise ValueError(f"Unexpected point count in {folder}")
    for i in expected:
        path = folder / f"point-{i:02}.json"
        point = read(path)
        hashes.update(path.read_bytes())
        theta = grid[i]
        if (point["electrical_deg"] != theta or point["mechanical_deg"] != -theta / (config.rotor.pole_count//2)
                or _stored_shape_fields(point["shapes"]) != _stored_shape_fields(shape_metadata(config))):
            raise ValueError(f"Wrong angle or geometry in {path}")
        files = {"model_sha256": "fem", "answer_sha256": "ans", "settings_sha256": "settings.json"}
        if not lane.endswith("5"):
            files = {"sha256": "json"}
            if lane == "standard":
                files["field_sha256"] = "npz"
            raw = read(folder / f"{i:02}.json")
            result = raw["results"]
            if raw["mesh_info"]["mesh_source"] != "gmsh":
                raise ValueError(f"Unexpected mesh in {path}")
            convergence = raw["solve_info"]["nonlinear_convergence"]
            if not (convergence["scaled_residual"] <= convergence["tolerance"]
                    or convergence["rhs_scaled_residual"] <= convergence["absolute_residual_floor"]):
                raise ValueError(f"Unconverged solve in {path}")
            point["mesh_element_count"] = raw["mesh_info"]["num_triangles"]
            if (rotor_torque(result, config.rotor_layout) != point["rotor_cw_Nm"] or
                    [result[f"flux_linkage_{p}_wb"] for p in "abc"] != point["terminal_flux_linkage_Wb"]):
                raise ValueError(f"Native reduction mismatch in {path}")
            excitation = ir_helpers._clockwise_excitation_config(config)
            point["terminal_current_A"] = resolve_phase_current_sample(excitation, -theta).phase_current_a
        else:
            if any(abs(row["expected_amp_turns_A"] - row["actual_amp_turns_A"]) > row["tolerance_A"]
                   for row in point["current_integral_audit"]):
                raise ValueError(f"Amp-turn audit failed in {path}")
        for k, ext in files.items():
            if digest(folder / f"{i:02}.{ext}") != point[k]:
                raise ValueError(f"Raw {ext} hash mismatch in {path}")
        points.append(point)
    return points, hashes.hexdigest()


def phases(rows, unit):
    return {"electrical_angle_deg": GRID, **{f"phase_{p}_{unit}": [row[i] for row in rows]
                                           for i, p in enumerate("abc")}}


def reduce_sweeps(config, loaded, unloaded, solver):
    poles = config.rotor.pole_count
    torque = [p["rotor_cw_Nm"] for p in loaded]
    flux = [p["terminal_flux_linkage_Wb"] for p in unloaded]
    volts, _, _ = phase_f.emf_from_public_flux(flux, config.solve_params.rated_speed_rpm, poles//2)
    harmonic = phase_f.phase_harmonic([v[0] for v in volts])
    summary = {"avg_torque_Nm": mean(torque), "back_emf_fundamental_V": harmonic["rms_V"],
               "back_emf_peak_V": max(abs(v[0]) for v in volts)}
    result = {
        "summary": summary,
        "torque_waveform": {"electrical_angle_deg": GRID, "torque_Nm": torque},
        "back_emf_waveform": phases(volts, "V"),
        "phase_current_waveform": phases([p["terminal_current_A"] for p in loaded], "A"),
        "loaded_flux_linkage_waveform": phases([p["terminal_flux_linkage_Wb"] for p in loaded], "Wb"),
        "no_load_flux_linkage_waveform": phases(flux, "Wb"),
    }
    if solver:
        result["solve_metadata"] = {"solver_name": solver, "mesh_source": "native", "torque_method": "weighted_stress"}
        summary["dq_flux_linkage"] = reference_dq(result, config.model_dump())
    return result


def convergence(standard, fine, counts):
    avg = relative_delta_pct(mean(standard), mean(fine))
    ripple = abs(ripple_pct(standard)-ripple_pct(fine))
    # Same tolerances as benchmarks/abcd-v1.3/protocols/spm_4p12s_small.json.
    return {"mean_torque_delta_pct": avg, "ripple_delta_pp": ripple, "mean_limit_pct": 2, "ripple_limit_pp": 5,
            "distinct_element_counts": counts["standard"] != counts["fine"],
            "status": "FAIL" if avg > 2 or ripple > 5 else
                      "INCOMPLETE" if counts["standard"] == counts["fine"] else "PASS"}


def independent(point, generated):
    def areas(p):
        return {r["region_id"]: r["solved_area_mm2"] for r in p["current_integral_audit"]}

    a, b = areas(point), areas(generated)
    if a.keys() != b.keys():
        raise ValueError("Independent region list differs")
    return {"regions": len(a), "max_area_delta_pct": max(pct(a[k], b[k]) for k in a),
            "magnet_delta_pct": pct(a["magnet_0"], b["magnet_0"]),
            "torque_delta_pct": pct(point["rotor_cw_Nm"], generated["rotor_cw_Nm"]),
            "flux_vector_delta_pct": 100 * math.dist(point["terminal_flux_linkage_Wb"],
                                                     generated["terminal_flux_linkage_Wb"])
                                     / math.hypot(*generated["terminal_flux_linkage_Wb"])}


def score_cogging(root, name, case, standard, reference):
    config = config_for(*name.split("-"), 0)
    key = name+"-0A"
    for lane, wave in (("cogging", standard), ("cogging5", reference)):
        points, sha = checked_points(root, lane, key, config)
        case["point_stream_sha256"][f"{lane}/{key}"] = sha
        angles = [p["electrical_deg"] for p in points]
        torque = [p["rotor_cw_Nm"] for p in points]
        wave["cogging_torque_waveform"] = {"electrical_angle_deg": angles, "torque_Nm": torque}
        if lane == "cogging":
            record = cogging_record(angles, torque, slot_count=config.stator.slot_count,
                                    pole_count=config.rotor.pole_count, method="weighted_stress")
            wave["summary"]["cogging"] = record.model_dump(mode="json")
    return evaluate_cogging(standard, reference, config.model_dump(),
                            floor_nm=0.005*abs(reference["summary"]["avg_torque_Nm"]))


def score(root, workers=2):
    spec = read(SPEC)
    # The registered reference build is pinned with the reference tools.
    pins_file = ROOT / "tools/femm_reference5/engine.json"
    if not pins_file.is_file():
        raise SystemExit(FEMM5_TOOLS_MISSING)
    pins = read(pins_file)
    sources = {lane: read(root / lane / "source.json") for lane in ("standard", "fine", "femm5", "independent5", "cogging", "cogging5")}
    for lane, source in sources.items():
        spec_sha = source["source_sha256"][str(SPEC.relative_to(ROOT))]
        # The first acquisition used PowerShell's CRLF terminator on an LF here-string.
        original = SPEC.read_bytes().rstrip(b"\r\n") + b"\r\n"
        if spec_sha not in {digest(SPEC), hashlib.sha256(original).hexdigest()}:
            raise ValueError("Suite changed since acquisition")
        if source["base"] != sources["standard"]["base"]:
            raise ValueError("Mismatched source revisions")
        if lane.endswith("5"):
            if source["reference"] != {"version": pins["version"],
                                       "sha256": {**pins["binaries"], "binding": pins["binding_sha256"]}}:
                raise ValueError("Unregistered FEMM build")
        elif source["native_binary"] != sources["standard"]["native_binary"]:
            raise ValueError("Mismatched native solvers")
    cases = {}
    report = {"spec": spec["version"], "spec_sha256": digest(SPEC), "qualified": False,
              "platform": "Windows", "sources": sources, "cases": cases}
    jobs = [(root, layout, shape) for layout in ("inner", "outer") for shape in spec["shapes"]]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        cases.update(pool.map(score_case, jobs))
    return report


def score_case(job):
    root, layout, shape = job
    spec = read(SPEC)
    name = f"{layout}-{shape}"
    loaded, unloaded = spec["peak_A"]
    config = config_for(layout, shape, loaded)
    data = config.model_dump()
    case = {"point_stream_sha256": {}, "mesh_elements": {}, "losses": {}}
    wave = {}
    counts = {}
    reference_points = {}
    for lane in ("standard", "fine", "femm5"):
        rows = {}
        for amp in spec["peak_A"]:
            key = f"{name}-{amp}A"
            request = config_for(layout, shape, amp, "fine" if lane == "fine" else "normal")
            points, sha = checked_points(root, lane, key, request)
            case["point_stream_sha256"][f"{lane}/{key}"] = sha
            rows[amp] = points
        if lane == "femm5":
            reference_points = rows
        counts[lane] = [p["mesh_element_count"] for p in rows[loaded]]
        case["mesh_elements"][lane] = [min(counts[lane]), max(counts[lane])]
        solver = None if lane == "femm5" else "magneto2d-" + read(
            root/lane/f"{name}-{loaded}A"/"00.json")["openem_provenance"]["magneto2d_version"]
        wave[lane] = reduce_sweeps(config, rows[loaded], rows[unloaded], solver)
    ref = wave["femm5"]
    for lane in ("standard", "fine"):
        result = wave[lane]
        case[lane] = with_dq_gates(compare({"result": result}, ref), result, ref, data)
    case["cogging"] = score_cogging(root, name, case, wave["standard"], ref)
    case["back_emf_V"] = {k: {key: v["summary"][key] for key in ("back_emf_fundamental_V", "back_emf_peak_V")}
                          for k, v in wave.items()}
    case["convergence"] = convergence(wave["standard"]["torque_waveform"]["torque_Nm"],
                                      wave["fine"]["torque_waveform"]["torque_Nm"], counts)
    if layout == "inner":
        key = f"{name}-{loaded}A"
        other, sha = checked_points(root, "independent5", key, config)
        case["point_stream_sha256"][f"independent5/{key}"] = sha
        case["independent5"] = independent(other[0], reference_points[loaded][1])
    for amp in spec["peak_A"]:
        key = f"{name}-{amp}A"
        case["losses"][str(amp)] = loss_comparison(config_for(layout, shape, amp), root, key, reference_points[amp],
                                                   wave["standard"]["summary"]["avg_torque_Nm"])
    print(name, case["standard"]["status"], case["cogging"]["status"],
          case["convergence"]["status"], [v["grade"]["status"] for v in case["losses"].values()], flush=True)
    outcomes = [case[s]["status"] for s in ("standard", "fine", "cogging", "convergence")]
    outcomes.extend(v["grade"]["status"] for v in case["losses"].values())
    case["status"] = next((s for s in ("FAIL", "INCOMPLETE", "YELLOW") if s in outcomes), "PASS")
    return name, case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("record", type=Path)
    parser.add_argument("--check", action="store_true", help="Verify the retained record, including failed gates")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Reference reductions require Python assertions enabled")
    record = args.record.resolve()
    if record.is_relative_to(ROOT) and not record.is_relative_to(ROOT / "benchmarks/private-runs"):
        parser.error("Keep results in benchmarks/private-runs or outside the repository")
    result = score(args.matrix, args.workers)
    if args.check:
        if read(args.record) != result:
            parser.error("Retained measurements differ from the raw solves")
        print("Record reproduced. This is an integrity check only.")
    else:
        args.record.parent.mkdir(exist_ok=True, parents=True)
        save(args.record, result)


if __name__ == "__main__":
    main()
