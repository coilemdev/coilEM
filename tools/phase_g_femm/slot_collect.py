"""C1 FEMM 4.2 collector. Run one matched slot/isolated pair in a fresh external directory."""

from __future__ import annotations

import argparse
import cmath
import math
import subprocess
import time
from pathlib import Path

import numpy as np

from tools.femm_reference import automation, rotor_airgap, runtime
from tools.phase_g_femm import contract, slot

COPPER = 1
ARC_DEG = 2.5
LEVELS = (8, 16, 32)


def _circle(femm, x, y, radius, boundary=None):
    femm.mi_drawarc(x + radius, y, x - radius, y, 180, ARC_DEG)
    femm.mi_drawarc(x - radius, y, x + radius, y, 180, ARC_DEG)
    if boundary:
        femm.mi_selectarcsegment(x, y + radius)
        femm.mi_selectarcsegment(x, y - radius)
        femm.mi_setarcsegmentprop(ARC_DEG, boundary, 0, 0)
        femm.mi_clearselected()


def _slot(femm, inputs):
    # Natural Neumann sides and back. The short bore arc has prescribed zero potential.
    (x0, y0), (x1, y1) = inputs["upper_wall_mm"]
    for x, y in ((x0, y0), (x1, y1)):
        femm.mi_drawarc(x, -y, x, y, 2 * math.degrees(math.atan2(y, x)), 0.25)
    femm.mi_addsegment(x0, y0, x1, y1)
    femm.mi_addsegment(x0, -y0, x1, -y1)
    femm.mi_selectarcsegment(inputs["bore_and_back_radii_mm"][0], 0)
    femm.mi_setarcsegmentprop(0.25, "zero", 0, 0)
    femm.mi_clearselected()


def _label(femm, x, y, material, size, circuit="<None>", group=0):
    femm.mi_addblocklabel(x, y)
    femm.mi_selectlabel(x, y)
    femm.mi_setblockprop(material, 0, size, circuit, 0, group, 1)
    femm.mi_clearselected()


def _mesh_counts(answer, centres):
    """Count copper triangles crossed by a diameter at 0.137 radians to avoid mesh vertices."""
    lines = answer.read_text(encoding="latin-1").splitlines()
    start = lines.index("[Solution]") + 1
    end = start + 1 + int(lines[start])
    nodes = np.array([line.split()[:2] for line in lines[start + 1:end]], dtype=float)
    faces = np.array([line.split()[:4] for line in lines[end + 1:end + 1 + int(lines[end])]], dtype=int)
    # Copper labels are added first in strand order. Air is the final label.
    if set(faces[:, 3]) != set(range(len(centres) + 1)):
        raise ValueError("Unexpected FEMM block labels")
    copper = faces[faces[:, 3] < len(centres)]
    labels = copper[:, 3]
    relative = nodes[copper[:, :3]] - np.asarray(centres)[labels, None, :]
    side = relative @ np.array([-math.sin(0.137), math.cos(0.137)])
    crossed = (side.min(axis=1) < 0) & (side.max(axis=1) >= 0)
    counts = np.bincount(labels[crossed], minlength=len(centres))
    if counts.min() < 1:
        raise ValueError("Missing strand mesh")
    return {"triangles": len(faces), "diameter_crossings": counts.tolist()}


def solve(femm, directory, inputs, case, layout, across, isolated):
    diameter = layout["bare_diameter_mm"]
    size = diameter / across
    current = cmath.rect(layout["strand_current_peak_A"], math.radians(layout["strand_phase_deg"]))
    model = directory / ("isolated.fem" if isolated else "slot.fem")
    answer = model.with_suffix(".ans")
    centres = [[0, 0]] if isolated else layout["centres_mm"]
    femm.newdocument(0)
    femm.mi_probdef(case["frequency_Hz"], "millimeters", "planar", 1e-10, inputs["depth_mm"], 30, 0)
    femm.mi_smartmesh(0)
    femm.mi_addmaterial("air", 1, 1, 0, 0, 0)
    femm.mi_addmaterial("solid", 1, 1, 0, 0, 1e-6 / case["copper_resistivity_ohm_m"])
    femm.mi_addboundprop("zero", 0, 0, 0, 0, 0, 0, 0, 0, 0)
    if isolated:
        _circle(femm, 0, 0, 2 * diameter, "zero")
        air = (diameter, 0)
    else:
        _slot(femm, inputs)
        air = (inputs["bore_and_back_radii_mm"][0] + 0.1, 0)
    for i, (x, y) in enumerate(centres):
        name = f"wire{i}"
        _circle(femm, x, y, diameter / 2)
        femm.mi_addcircprop(name, current, 1)
        _label(femm, x, y, "solid", size, name, COPPER)
    _label(femm, *air, "air", 2 * size)
    femm.mi_saveas(str(model))
    femm.mi_analyze(1)
    femm.mi_loadsolution()
    readings = [femm.mo_getcircuitproperties(f"wire{i}") for i in range(len(centres))]
    current_error = max(abs(row[0] - current) for row in readings)
    if not all(math.isfinite(abs(row[0])) for row in readings) or current_error > 1e-6:
        raise ValueError("FEMM strand current differs from the imposed phasor")
    femm.mo_groupselectblock(COPPER)
    watts = float(femm.mo_blockintegral(4).real)
    area = float(femm.mo_blockintegral(5).real) * 1e6
    expected = len(centres) * math.pi * (diameter / 2) ** 2
    if not math.isclose(area, expected, rel_tol=0.001) or not (0 < watts < math.inf):
        raise ValueError(f"Invalid FEMM integral: {area} mm2 for {expected} mm2, {watts} W")
    femm.mo_close()
    femm.mi_close()
    return {
        "cycle_average_W": watts, "copper_area_mm2": area, "max_current_error_A": current_error,
        "mesh": _mesh_counts(answer, centres), "mesh_sha256": rotor_airgap.mesh_signature(answer),
        "files": {p.name: contract.sha(p) for p in (model, answer)},
    }


def components(case, layout, depth_mm, isolated, loaded):
    n = len(layout["centres_mm"])
    resistance_factor = case["copper_resistivity_ohm_m"] * depth_mm * 1e3
    i2 = layout["strand_current_peak_A"] ** 2 / 2
    # Use the modelled polygon area for the numerical DC baseline. Report nominal round-wire DC too.
    if not math.isclose(n * isolated["copper_area_mm2"], loaded["copper_area_mm2"], rel_tol=1e-7):
        raise ValueError("Isolated and slot conductors must have the same area")
    dc = n * i2 * resistance_factor / isolated["copper_area_mm2"]
    alone = n * isolated["cycle_average_W"]
    total = loaded["cycle_average_W"]
    return {
        "nominal_round_dc_W": n * i2 * resistance_factor / (math.pi * (layout["bare_diameter_mm"] / 2) ** 2),
        "mesh_dc_W": dc, "isolated_ac_sum_W": alone, "skin_W": alone - dc,
        "proximity_W": total - alone, "total_ac_W": total,
    }


def main():
    inputs = slot.slot_request()
    cases = {case["id"]: case for case in inputs["cases"]}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--case", required=True, choices=cases)
    parser.add_argument("--across", required=True, type=int, choices=LEVELS)
    args = parser.parse_args()
    case = cases[args.case]
    layout = next(row for row in inputs["layouts"] if row["strands_per_turn"] == case["strands_per_turn"])
    root = contract.ROOT.resolve()
    if contract.canonical(inputs) != slot.INPUTS_SHA256:
        parser.error("The reviewed C1 inputs changed")
    if args.out.resolve().is_relative_to(root):
        parser.error("Place FEMM files outside the source checkout")
    if not Path(__file__).resolve().is_relative_to(root):
        parser.error("Collect from the pinned checkout")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=root):
        parser.error("Use a clean, pinned checkout")
    directory = args.out.resolve() / args.case / str(args.across)
    directory.mkdir(parents=True, exist_ok=False)
    contract.enough_disk(directory)
    started = time.monotonic()
    contract.write(directory / "inputs.json", inputs)
    scripts = (__file__, contract.__file__, slot.__file__, automation.__file__, rotor_airgap.__file__, runtime.__file__)
    contract.write(directory / "protocol.json", {
        "schema": "coilem.c1_femm/v1", "source": source, "inputs_sha256": contract.canonical(inputs),
        "solver": "FEMM 4.2", "binaries": runtime.binary_hashes(required=True), "adapter_sha256": runtime.sha(runtime.MANIFEST),
        "scripts": {p.name: contract.sha(p) for p in map(Path, scripts)},
        "case": case, "target_elements_across": args.across, "max_wire_arc_deg": ARC_DEG,
    })
    runtime.verify_sources()
    session = automation.Automation(directory)
    try:
        session.open(1)
        isolated = solve(session.femm, directory, inputs, case, layout, args.across, True)
        loaded = solve(session.femm, directory, inputs, case, layout, args.across, False)
    finally:
        session.close()
    losses = components(case, layout, inputs["depth_mm"], isolated, loaded)
    contract.write(directory / "result.json", {
        "protocol_sha256": contract.sha(directory / "protocol.json"), "status": "ungraded",
        "isolated": isolated, "slot": loaded, "losses": losses, "elapsed_s": time.monotonic() - started,
    })
    print(case["id"], args.across, losses, flush=True)


if __name__ == "__main__":
    main()
