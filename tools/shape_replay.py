"""Replay the ten bread-loaf cogging cases without retained run files.

From the repo root after building Magneto2D, use a new output directory outside
the checkout. Run either or both native modes on macOS, Linux or Windows.

    python -m tools.shape_replay check
    python -m tools.shape_replay sliding ../loaf --cases O4 I6
    python -m tools.shape_replay remesh ../loaf --cases O4 I6

The reference run needs Windows, pywin32 and the shape reference tools, which
are not part of this tree.

    python -m tools.shape_replay femm5 ../loaf --cases O4 I6

Omit --cases to run all ten. Use --fine for the finer mesh, --periods 3 to
check repeatability, or --steps 48 for double angular sampling. Each mode
writes its own summary and raw files. Never publish measurement outputs.

Grade a native run against the FEMM run made with the same options.

    python -m tools.shape_replay compare ../loaf --cases O4 I6
    python -m tools.shape_replay compare ../loaf --candidate remesh

A design passes when peak to peak and the first harmonic are each within 1%
of the FEMM value or within FEMM's own uncertainty, whichever is larger. That
uncertainty is the largest of the difference between FEMM's rotor and gap
integrals, its period closure error and, with --periods, its spread between
periods. A design whose FEMM uncertainty or offset exceeds 10% of the FEMM
peak to peak is reported as UNRESOLVED: the reference cannot test it. The
registered Phase E result (10% or 0.5% of the loaded torque from the single
loaded solve that starts each FEMM run) is printed beside it as acceptance.
"""

import argparse
import json
import math
import os
import subprocess
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from backend.benchmark_suite import cogging_metrics
from backend.cogging import cogging_period, cogging_record
from backend.models import MotorConfig
from backend.topology_provenance import uses_sliding_airgap
from tools.shape_benchmark import ROOT, config_for, digest, femm5, geometry, native, save

FIXTURES = ROOT / "benchmarks/shapes-v1.0/bread-loaf"
CASES = ("I1", "I2", "I3", "I4", "I5", "I6", "O1", "O2", "O3", "O4")
# Development pass rule for this comparison: percent of the FEMM value for
# pass and for yellow, widened to FEMM's own uncertainty where that is larger.
RELATIVE_PCT = (1.0, 2.0)
# Above this share of its own peak to peak, FEMM's uncertainty or offset
# leaves the design untestable.
RESOLUTION_SHARE = 0.10
# The registered Phase E floor, as a fraction of the loaded torque. Acceptance only.
FLOOR_FRACTION = 0.005


def case(key, amps, fine=False):
    """Keep the design's physical inputs and reconstruct the original point settings."""
    data = json.loads((FIXTURES / f"{key}.coilem").read_text(encoding="utf8"))
    data.pop("name")
    data.pop("openem_schema_version")
    # The file selects cogging in the UI. The benchmark calls single-point solves.
    layout = "outer" if key.startswith("O") else "inner"
    data["solve_options"] = config_for(layout, "bread_loaf", 10).solve_options
    data["solve_params"]["current_amplitude_A"] = amps
    if fine:
        data["solve_params"].update(mesh_density="fine", solve_quality="fine")
    c = MotorConfig.model_validate(data)
    if c.rotor.magnet_shape != "bread_loaf" or c.rotor_layout != layout:
        raise ValueError(f"Unexpected rotor in {key}")
    return c


def measure(c, theta, wave):
    record = cogging_record(theta, wave, slot_count=c.stator.slot_count, pole_count=c.rotor.pole_count,
                            method="weighted_stress", independent_endpoints=False)
    if record is None or not all(math.isfinite(t) for t in wave):
        raise ValueError("Invalid cogging waveform")
    return dict(peak_to_peak_mNm=1000 * record.peak_to_peak_Nm, closure_mNm=1000 * abs(wave[0] - wave[-1]),
                electrical_deg=theta, rotor_cw_Nm=wave)


def run(args, key, root):
    loaded = case(key, 10)
    c = case(key, 0, args.fine and args.mode != "femm5")
    folder = root / key
    folder.mkdir()
    save(folder / "config.json", c.model_dump(mode="json"))
    if args.mode == "femm5":
        context = femm5("femm_reference5.shape_band").moving_band(folder, loaded, args.fine)
    else:
        context = nullcontext(lambda c, i, theta, angle: native(c, folder, i, angle, False))
    period = cogging_period(c.stator.slot_count, c.rotor.pole_count)[0]
    result = []
    with context as solve:
        for p in range(args.periods):
            wave, grid = [], []
            for j in range(args.steps + 1):
                i = p * (args.steps + 1) + j
                theta = j * period / args.steps + p * period
                angle = -theta / (c.rotor.pole_count // 2)
                row = solve(c, i, theta, angle)
                save(folder / f"point-{i:02}.json", dict(row, electrical_deg=theta, mechanical_deg=angle))
                wave.append(row["rotor_cw_Nm"])
                grid.append(theta)
            result.append(measure(c, grid, wave))
            print(key, args.mode, p + 1, f"{result[-1]['peak_to_peak_mNm']:.6f} mN m peak to peak", flush=True)
    return result


def _record(c, row, method):
    record = cogging_record(row["electrical_deg"], row["rotor_cw_Nm"], slot_count=c.stator.slot_count,
                            pole_count=c.rotor.pole_count, method=method, independent_endpoints=False)
    if record is None:
        raise ValueError("Invalid cogging waveform")
    return record


def reference_uncertainty(c, reference, gap_Nm=None, other_periods=()):
    """How far FEMM disagrees with itself about one period, in N m.

    Three measurements of the same peak to peak should coincide: the rotor
    and gap integrals, the two ends of the period, and physically identical
    periods. The largest difference is the least the reference can resolve.
    The mean is reported apart from these: an offset shows the same noise
    but does not change a peak to peak.
    """
    wave = reference["rotor_cw_Nm"]
    expected = _record(c, reference, "reference")
    parts = {"period_closure_Nm": abs(wave[-1] - wave[0])}
    if gap_Nm is not None:
        parts["rotor_gap_spread_Nm"] = abs(expected.peak_to_peak_Nm - (max(gap_Nm) - min(gap_Nm)))
    if other_periods:
        parts["period_spread_Nm"] = max(
            abs(expected.peak_to_peak_Nm - _record(c, row, "reference").peak_to_peak_Nm) for row in other_periods)
    return dict(parts, uncertainty_Nm=max(parts.values()), mean_Nm=abs(expected.mean_Nm))


def grade(c, candidate, reference, loaded_Nm, gap_Nm=None, other_periods=()):
    """One period against FEMM: within 1% or within what FEMM itself resolves.

    UNRESOLVED means the reference cannot test this design: its own
    uncertainty or offset exceeds RESOLUTION_SHARE of its peak to peak.
    The registered Phase E result is kept beside it as the acceptance line.
    """

    def wave(row):
        return {"electrical_angle_deg": row["electrical_deg"], "torque_Nm": row["rotor_cw_Nm"]}

    actual, expected = _record(c, candidate, "weighted_stress"), _record(c, reference, "reference")
    own = reference_uncertainty(c, reference, gap_Nm, other_periods)
    gates = {}
    for name in ("peak_to_peak_Nm", "first_harmonic_Nm"):
        value, target = getattr(actual, name), getattr(expected, name)
        tolerance = max(RELATIVE_PCT[0] / 100 * abs(target), own["uncertainty_Nm"])
        error = value - target
        gates[name] = dict(
            candidate=value, reference=target, error_Nm=error, tolerance_Nm=tolerance,
            error_pct=100 * error / abs(target) if target else None,
            status="PASS" if abs(error) <= tolerance
            else "YELLOW" if abs(error) <= RELATIVE_PCT[1] / RELATIVE_PCT[0] * tolerance else "FAIL")
    resolved = max(own["uncertainty_Nm"], own["mean_Nm"]) <= RESOLUTION_SHARE * expected.peak_to_peak_Nm
    worst = next(s for s in ("FAIL", "YELLOW", "PASS") if s in [g["status"] for g in gates.values()])
    # The registered module is pinned by hash and is used as it stands.
    result = {"solve_metadata": {"solver_name": "magneto2d-replay", "mesh_source": "native"},
              "summary": {"cogging": actual.model_dump(mode="json")}, "cogging_torque_waveform": wave(candidate)}
    floor = FLOOR_FRACTION * abs(loaded_Nm)
    phase_e = cogging_metrics.evaluate_cogging(result, {"cogging_torque_waveform": wave(reference)}, c.model_dump(),
                                               floor_nm=floor)
    return dict(status=worst if resolved else "UNRESOLVED", resolved=resolved, gates=gates, reference_own=own,
                acceptance=dict(status=phase_e["status"], floor_Nm=floor, gates=phase_e["gates"]))


def compare(args):
    """Grade the candidate run against the FEMM run made with the same options."""

    def read(path):
        return json.loads(path.read_text(encoding="utf8"))

    tag = f"{'fine' if args.fine else 'normal'}-{args.steps}x{args.periods}"
    roots = {mode: args.output.resolve() / f"{mode}-{tag}" for mode in (args.candidate, "femm5")}
    pins = {mode: read(root / "inputs.json") for mode, root in roots.items()}
    waves = {mode: read(root / "summary.json") for mode, root in roots.items()}
    cases = {}
    for key in args.cases:
        if {pin["fixtures"].get(key) for pin in pins.values()} != {digest(FIXTURES / f"{key}.coilem")}:
            raise ValueError(f"{key} was not run from the current design in both modes")
        c = case(key, 0)
        # The FEMM run starts from one loaded solve at rotor position zero.
        # It is the only loaded reference torque here, not a mean over a period.
        loaded = read(roots["femm5"] / key / "seed" / "point.json")["rotor_cw_Nm"]
        reference = waves["femm5"][key]
        periods = []
        for i, (a, b) in enumerate(zip(waves[args.candidate][key], reference, strict=True)):
            points = [roots["femm5"] / key / f"point-{i * (args.steps + 1) + j:02}.json" for j in range(args.steps + 1)]
            gap = [read(path)["gap_torque_Nm"] for path in points] if all(path.is_file() for path in points) else None
            periods.append(grade(c, a, b, loaded, gap, reference[:i] + reference[i + 1:]))
        order = ("FAIL", "YELLOW", "UNRESOLVED", "PASS")
        status = next(s for s in order if s in [p["status"] for p in periods])
        accepted = all(p["acceptance"]["status"] in ("PASS", "YELLOW") for p in periods)
        cases[key] = dict(status=status, accepted=accepted, loaded_torque_Nm=loaded, periods=periods)
        for i, p in enumerate(periods):
            g, own = p["gates"]["peak_to_peak_Nm"], p["reference_own"]
            print(key, args.candidate, i + 1, p["status"],
                  f"{1000 * g['candidate']:.4f} against {1000 * g['reference']:.4f} mN m peak to peak,",
                  f"error {1000 * g['error_Nm']:+.4f} ({g['error_pct']:+.1f}%), tolerance {1000 * g['tolerance_Nm']:.4f},",
                  f"FEMM uncertainty {1000 * own['uncertainty_Nm']:.4f} and offset {1000 * own['mean_Nm']:.4f};",
                  "Phase E", p["acceptance"]["status"], flush=True)
    rule = dict(pass_pct=RELATIVE_PCT[0], yellow_pct=RELATIVE_PCT[1], resolution_share=RESOLUTION_SHARE,
                tolerance="larger of pass_pct of the FEMM value and FEMM's own uncertainty",
                acceptance_floor_fraction_of_loaded_torque=FLOOR_FRACTION,
                loaded_torque="FEMM seed solve at 10 A and rotor position zero")
    save(args.output.resolve() / f"compare-{args.candidate}-{tag}.json",
         dict(rule=rule, commits={mode: pin["commit"] for mode, pin in pins.items()}, cases=cases))
    # A yellow result is outside the stated tolerance. UNRESOLVED is a reference
    # limit to track, not a candidate failure.
    return all(row["status"] in ("PASS", "UNRESOLVED") and row["accepted"] for row in cases.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("check", "sliding", "remesh", "femm5", "compare"))
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    parser.add_argument("--fine", action="store_true")
    parser.add_argument("--steps", type=int, choices=(24, 48), default=24)
    parser.add_argument("--periods", type=int, default=1)
    parser.add_argument("--candidate", choices=("sliding", "remesh"), default="sliding",
                        help="Native run that compare grades against femm5")
    args = parser.parse_args()
    if not __debug__ or args.periods < 1 or len(set(args.cases)) != len(args.cases):
        parser.error("Use normal Python assertions, positive periods and unique designs.")
    os.environ.update(COILEM_EXPERIMENTAL_SHAPES="1", COILEM_SHARED_GEOMETRY="1")
    if args.mode == "check":
        for key in args.cases:
            for amps in (0, 10):
                c = case(key, amps, args.fine)
                issues = geometry(c, 0).validation_report().issues
                if issues:
                    raise ValueError(f"{key} at {amps} A: {issues}")
            print(key, c.rotor_layout, c.rotor.pole_count, "poles", c.stator.slot_count, "slots")
        return
    if args.output is None or args.output.resolve().is_relative_to(ROOT):
        parser.error("Supply a private output directory outside the checkout.")
    if args.mode == "compare":
        raise SystemExit(0 if compare(args) else 1)
    name = f"{args.mode}-{'fine' if args.fine else 'normal'}-{args.steps}x{args.periods}"
    root = args.output.resolve() / name
    os.environ["COILEM_USER_DATA_ROOT"] = str(root / "data")
    if args.mode == "femm5":
        engine = femm5("femm_reference5.engine")
        engine.check_environment()
        solver = dict(version=engine.EXPECTED["version"], hashes=engine.binary_hashes(required=True))
    else:
        from backend.magneto2d_adapter import ensure_magneto2d_binary

        solver = dict(binary_sha256=digest(ensure_magneto2d_binary()))
    root.mkdir(parents=True, exist_ok=False)
    pin = dict(commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
               mode=args.mode, fine=args.fine, steps=args.steps, periods=args.periods, solver=solver,
               fixtures={k: digest(FIXTURES / f"{k}.coilem") for k in args.cases})
    save(root / "inputs.json", pin)
    # Select only the meshing policy in this single-process diagnostic.
    # Leave isolation of the native solver and its numerical options intact.
    with patch("backend.topology_provenance.solver_setting", return_value="0" if args.mode == "remesh" else "1"):
        summary = {}
        for key in args.cases:
            if uses_sliding_airgap(case(key, 0)) != (args.mode != "remesh"):
                raise RuntimeError("Mesh policy mismatch")
            summary[key] = run(args, key, root)
        save(root / "summary.json", summary)


if __name__ == "__main__":
    main()
