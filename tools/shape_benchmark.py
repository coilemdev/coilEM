"""Development measurements for the experimental surface magnet shapes. No publication or qualification."""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import multiprocessing
import os
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from backend.cogging import cogging_period
from backend.geometry_drawer import compute_geometry
from backend.geometry_ir_from_config import shared_geometry_enabled
from backend.geometry_ir_motor import build_geometry_ir
from backend.geometry_shapes import shape_metadata
from backend.models import MotorConfig
from tools.femm_reference import ir_helpers, phase_f

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "benchmarks/shapes-v1.0/spec.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def settings_problem() -> str | None:
    """Why these measurements cannot run in this environment, or None.

    They need the experimental shapes, and the shared geometry for the arc and
    parallel-tooth baselines too, so every design is drawn and meshed the same way.
    The shared geometry is on unless COILEM_SHARED_GEOMETRY turns it off.
    """
    if os.getenv("COILEM_EXPERIMENTAL_SHAPES") != "1":
        return "Set COILEM_EXPERIMENTAL_SHAPES=1"
    if not shared_geometry_enabled():
        return "The shared geometry is turned off: unset COILEM_SHARED_GEOMETRY"
    return None


def save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf8")


def config_for(layout, shape, current, density="normal"):
    spec = json.loads(SPEC.read_text())
    case = spec[layout]
    data = json.loads((ROOT / case["fixture"]).read_text())
    data["rotor"].update(magnet_shape=shape, magnet_width_mm=case["width_mm"])
    if shape == "bread_loaf":
        data["rotor"]["magnet_edge_thickness_mm"] = spec["edge_mm"]
    data["stator"].update(case.get("stator", {}))
    data["winding"]["layers"] = case.get("layers", 1)
    data["solve_params"].update(current_amplitude_A=current, current_amplitude_convention="peak",
                                symmetry="full", torque_method="weighted_stress", mesh_density=density,
                                solve_quality="fine" if density == "fine" else "standard",
                                nonlinear_solver="newton", linear_solver_preconditioner="direct")
    config = MotorConfig.model_validate(data)
    if not math.isclose(compute_geometry(config).airgap_mm, case["minimum_gap_mm"], abs_tol=1e-10):
        raise ValueError("The case does not preserve its registered mechanical air gap")
    return config


def geometry(config, angle):
    geom = compute_geometry(config)
    ir_helpers._rotate_magnets_in_place(geom, math.radians(angle))
    ir = build_geometry_ir(config, geom=geom)
    if ir.validation_report().issues:
        raise ValueError(ir.validation_report().issues)
    return ir


def rotor_torque(result, layout):
    # WST acts on the inner body: the stator in an outrunner.
    from backend.solver import _torque_in_ui_direction

    return _torque_in_ui_direction(result["torque_weighted_stress_nm"], clockwise_positive=True,
                                   metric="weighted_stress", outer_rotor=layout == "outer")


def native(config, folder, index, angle, save_fields):
    from backend.magneto2d_adapter import run_magneto2d_report

    report = run_magneto2d_report(ir_helpers._clockwise_excitation_config(config), sweep=False, rotor_angle_deg=angle)
    result = report["results"]
    raw = folder / f"{index:02}.json"
    field = {}
    if save_fields:
        import numpy as np

        path = raw.with_suffix(".npz")
        plot = report["field_plot"]
        np.savez(path, nodes=plot["nodes_mm"], triangles=plot["triangles"], az=plot["az_nodal"],
                 regions=plot["regions"])
        field["field_sha256"] = digest(path)
    save(raw, {k: v for k, v in report.items() if k != "field_plot"})
    return {"rotor_cw_Nm": rotor_torque(result, config.rotor_layout),
            "terminal_flux_linkage_Wb": [result[f"flux_linkage_{p}_wb"] for p in "abc"],
            "sha256": digest(raw), **field}


FEMM5_TOOLS_MISSING = (
    "The shape reference tools are not part of this tree. "
    "Collecting, replaying or scoring a reference comparison needs them checked out beside it."
)


def femm5(name):
    """A module of the shape reference tools, which are kept apart from this tree."""
    try:
        return importlib.import_module(f"tools.{name}")
    except ModuleNotFoundError as exc:
        # Only the tools themselves: a dependency missing inside them keeps its own error.
        if not (exc.name or "").startswith(("tools.femm_reference5", "tools.shape_reference")):
            raise
        raise SystemExit(FEMM5_TOOLS_MISSING) from exc


def _pin_worker(masks):
    global _cpu_mask
    _cpu_mask = masks.get()


def collect(job):
    output, mode, layout, shape, current, indices = job
    folder = output / mode / f"{layout}-{shape}-{current}A"
    folder.mkdir(parents=True, exist_ok=False)
    config = config_for(layout, shape, current, "fine" if mode == "fine" else "normal")
    save(folder / "config.json", config.model_dump(mode="json"))
    automation = None
    try:
        if mode.endswith("5"):
            reference = femm5("shape_reference").reference
            automation = femm5("femm_reference5.session").Automation(folder, cpu_mask=_cpu_mask)
            automation.open(1)
        for i in indices:
            theta = phase_f.GRID[i]
            if mode.startswith("cogging"):
                theta = i * cogging_period(config.stator.slot_count, config.rotor.pole_count)[0] / 24
            angle = -theta / (config.rotor.pole_count // 2)
            if automation:
                point = reference(automation.femm, config, folder, i, theta, geometry(config, angle),
                                  mode == "independent5")
            else:
                point = native(config, folder, i, angle, mode == "standard")
            save(folder / f"point-{i:02}.json", dict(point, electrical_deg=theta, mechanical_deg=angle,
                                                    shapes=shape_metadata(config)))
            print(folder.name, mode, i, point["rotor_cw_Nm"], flush=True)
    finally:
        if automation:
            try:
                if automation.sessions:
                    automation.femm.closefemm()
            finally:
                automation.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("mode", choices=["standard", "fine", "femm5", "independent5", "cogging", "cogging5"])
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--points", type=int, default=48, choices=range(1, 49))
    args = parser.parse_args()
    if not __debug__:
        parser.error("FEMM reference audits require Python assertions enabled")
    out = args.output.resolve()
    if out.is_relative_to(ROOT):
        parser.error("Keep runtime output outside the checkout")
    if problem := settings_problem():
        parser.error(problem)
    os.environ["COILEM_USER_DATA_ROOT"] = str(out / "data")
    spec = json.loads(SPEC.read_text())
    if [i * spec["electrical_step_deg"] for i in range(48)] != phase_f.GRID:
        raise ValueError("Grid differs from Phase F")
    independent = args.mode == "independent5"
    engine = None
    pool_options = {}
    if args.mode.endswith("5"):
        runtime = femm5("femm_reference5.engine")
        core_masks = femm5("femm_reference5.cores").core_masks
        runtime.check_environment()
        if runtime.settings.MIN_ANGLE not in (None, 30):
            parser.error("The registered minimum angle is 30 degrees")
        engine = {"version": runtime.EXPECTED["version"], "sha256": runtime.binary_hashes(required=True)}
        masks = multiprocessing.Queue()
        cores = core_masks()
        if not 1 <= args.workers <= len(cores):
            parser.error("Choose at most one FEMM worker per physical core")
        for mask in cores:
            masks.put(mask)
        pool_options = {"initializer": _pin_worker, "initargs": (masks,)}
    indices = [1] if independent else list(range(args.points))
    currents = spec["peak_A"][:1 if independent else 2]
    if args.mode.startswith("cogging"):
        indices, currents = list(range(25)), [0]
    jobs = [(out, args.mode, layout, shape, amp, indices)
            for amp in currents
            for shape in spec["shapes"]
            for layout in (["inner"] if independent else ["inner", "outer"])]
    directory = out / args.mode
    directory.mkdir(parents=True, exist_ok=False)
    save(directory / "source.json", {
        "base": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "source_sha256": {str(p.relative_to(ROOT)): digest(p) for p in [
            SPEC, Path(__file__).resolve(), *[ROOT / spec[k]["fixture"] for k in ["inner", "outer"]],
            *[ROOT / s for s in subprocess.check_output(["git", "diff", "--name-only", "HEAD"], cwd=ROOT,
                                                       text=True).splitlines() if s.endswith((".rs", ".py"))],
            ROOT / "backend/geometry_shapes.py",
            # The shape reference tools, where they are checked out beside this tree.
            *[p for p in (ROOT / "tools/shape_reference.py", *sorted((ROOT / "tools/femm_reference5").glob("*.py")))
              if p.is_file()]]},
        "experimental": True, "qualified": False, "reference": engine,
        "native_binary": digest(Path(os.environ["COILEM_MAGNETO2D_BINARY"])) if not engine else None,
    })
    with ProcessPoolExecutor(max_workers=args.workers, **pool_options) as pool:
        list(pool.map(collect, jobs))


if __name__ == "__main__":
    main()
