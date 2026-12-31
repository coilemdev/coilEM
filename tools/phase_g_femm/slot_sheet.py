"""C1 field-only control. Evaluate the peak-phase uniform current sheet, with no copper loss model."""

from __future__ import annotations

import argparse
import math
import subprocess
from pathlib import Path

from tools.femm_reference import automation, rotor_airgap, runtime
from tools.phase_g_femm import contract, slot, slot_collect

PROBES_MM = ((50, 0), (54, 0), (58, 0), (50, 3), (54, 4.5), (58, 6))
MESH_MM = (0.16, 0.08, 0.04)


def compare(reference, candidate):
    """Signed peak components, in tesla. Require the same six coordinates, in order."""
    result = []
    for xy, ref, other in zip(PROBES_MM, reference, candidate, strict=True):
        if tuple(ref["xy_mm"]) != xy or tuple(other["xy_mm"]) != xy:
            raise ValueError("Sheet probe coordinates differ")
        bx, by = ref["B_T"]
        cx, cy = other["B_T"]
        if not all(math.isfinite(v) for v in (bx, by, cx, cy)):
            raise ValueError("Non-finite sheet field")
        limit = max(0.001, 0.03 * math.hypot(bx, by))
        dx, dy = cx - bx, cy - by
        result.append({"xy_mm": xy, "delta_T": [dx, dy], "vector_error_T": math.hypot(dx, dy),
                       "limit_T": limit, "pass": max(abs(dx), abs(dy)) <= limit})
    return result


def solve(femm, directory, inputs, size):
    # A nonconducting current sheet is linear and in phase. Evaluate at the
    # positive current peak (omega*t = -30 degrees), in the fixed stator frame.
    name = f"sheet-{size:g}"
    model, answer = directory / (name + ".fem"), directory / (name + ".ans")
    femm.newdocument(0)
    femm.mi_probdef(0, "millimeters", "planar", 1e-10, inputs["depth_mm"], 30, 0)
    femm.mi_smartmesh(0)
    femm.mi_addmaterial("sheet", 1, 1, 0, 0, 0)
    femm.mi_addboundprop("zero", 0, 0, 0, 0, 0, 0, 0, 0, 0)
    slot_collect._slot(femm, inputs)
    femm.mi_addcircprop("sheet_current", 400, 1)
    slot_collect._label(femm, 54, 0, "sheet", size, "sheet_current")
    femm.mi_saveas(str(model))
    femm.mi_analyze(1)
    femm.mi_loadsolution()
    femm.mo_smooth("off")
    femm.mo_groupselectblock(0)
    amps = float(femm.mo_blockintegral(7).real)
    if not math.isclose(amps, 400, abs_tol=1e-5):
        raise ValueError(f"Sheet current {amps} A instead of +400 A")
    probes = []
    for x, y in PROBES_MM:
        _, bx, by, *_ = femm.mo_getpointvalues(x, y)
        probes.append({"xy_mm": [x, y], "B_T": [float(bx), float(by)]})
    count = int(femm.mo_numelements())
    femm.mo_close()
    femm.mi_close()
    return {"target_mm": size, "triangles": count, "current_A": amps, "probes": probes,
            "mesh_sha256": rotor_airgap.mesh_signature(answer),
            "files": {p.name: contract.sha(p) for p in (model, answer)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    directory = parser.parse_args().out.resolve()
    root = contract.ROOT.resolve()
    if directory.is_relative_to(root) or subprocess.check_output(["git", "status", "--porcelain"], cwd=root):
        parser.error("Use a clean checkout and a new directory outside it")
    inputs = slot.slot_request()
    if contract.canonical(inputs) != slot.INPUTS_SHA256:
        parser.error("The reviewed C1 inputs changed")
    directory.mkdir(parents=True, exist_ok=False)
    runtime.verify_sources()
    session = automation.Automation(directory)
    try:
        session.open(1)
        levels = [solve(session.femm, directory, inputs, h) for h in MESH_MM]
    finally:
        session.close()
    refinement = [compare(b["probes"], a["probes"]) for a, b in zip(levels, levels[1:])]
    scripts = (__file__, slot.__file__, slot_collect.__file__, automation.__file__, rotor_airgap.__file__, contract.__file__, runtime.__file__)
    contract.write(directory / "sheet.json", {
        "schema": "coilem.c1_sheet/v1", "source": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "solver": "FEMM 4.2", "binaries": runtime.binary_hashes(required=True),
        "scripts": {p.name: contract.sha(p) for p in map(Path, scripts)}, "inputs_sha256": slot.INPUTS_SHA256,
        "convention": "Signed Bx, By at +400 A-turn peak of slot 0 (omega*t = -30 degrees), unsmoothed, no conductivity",
        "levels": levels, "refinement": refinement, "independent_field_gate": "pending",
    })
    print(levels[-1]["probes"])


if __name__ == "__main__":
    main()
