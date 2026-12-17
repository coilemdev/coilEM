"""Stator loss from independent solver fields, plus FEMM winding-geometry DC loss."""
from __future__ import annotations

import io
import json
import math
from statistics import mean

import numpy as np

from backend.benchmark_suite.loss_phase_g import STATOR_KEYS, grade_stator, spec
from backend.iron_loss import M350_50A_LOSS, FieldFrame, estimate_iron_loss, stator_flux_history
from backend.loss_breakdown import operating_point_losses
from tools.femm_reference.phase_f import GRID


def _sample(nodes, triangles, az, regions):
    # B = curl(Az) on first-order planar elements, with mm converted to metres.
    vertices = nodes[triangles] * 0.001
    v = az[triangles]
    a, b = (vertices[:, i] - vertices[:, 0] for i in (1, 2))
    da, db = (v[:, i] - v[:, 0] for i in (1, 2))
    det = a[:, 0]*b[:, 1] - a[:, 1]*b[:, 0]
    bx = (a[:, 0]*db - b[:, 0]*da)/det
    by = (a[:, 1]*db - b[:, 1]*da)/det
    if not np.isfinite(bx).all() or not np.isfinite(by).all():
        raise ValueError("Invalid flux density")
    return FieldFrame(nodes, triangles, regions, bx, by).stator_sample()


def _native(path):
    with np.load(path) as frame:
        return _sample(frame["nodes"], frame["triangles"], frame["az"], frame["regions"].tolist())


def _answer(path):
    """Read the reference planar DC answer, checking the block-label order against the saved model."""
    header, data = path.read_bytes().split(b"[Solution]", 1)
    labels = json.loads(path.with_suffix(".settings.json").read_text())["labels"]
    lines = header.split(b"[NumBlockLabels] = ")[1].splitlines()
    if int(lines[0]) != len(labels):
        raise ValueError("Unexpected block count")
    for line, point in zip(lines[1:], labels.values()):
        if math.dist(tuple(map(float, line.split()[:2])), point) > 1e-8:
            raise ValueError("FEMM block labels reordered")
    rows = io.BytesIO(data.strip())
    n = int(rows.readline())
    nodes = np.loadtxt(rows, max_rows=n, usecols=(0, 1, 2))
    m = int(rows.readline())
    elements = np.loadtxt(rows, max_rows=m, dtype=int, usecols=(0, 1, 2, 3))
    ids = np.asarray(list(labels), dtype=object)[elements[:, 3]]
    names = {name: "stator_tooth" if name.startswith("stator_tooth_") else name for name in labels}
    sample = _sample(nodes[:, :2], elements[:, :3], nodes[:, 2], [names[i] for i in ids])
    return sample, (nodes[:, :2], elements[:, :3], ids)


def _resistance(config, mesh):
    """These fixtures have identical adjacent-slot tooth coils and one parallel path."""
    nodes, triangles, ids = mesh
    winding = config.winding
    wire = winding.wire
    if winding.parallel_paths != 1 or config.solve_params.winding_temperature_C not in (None, 20):
        raise ValueError("DC reference requires one path at 20 C")
    centres = [[], []]
    area = 0
    for name in set(ids):
        if not name.startswith(("slot_winding_0", "slot_winding_1")):
            continue
        index = int(name.split("_")[2])
        if index > 1:
            continue
        xy = nodes[triangles[ids == name]]
        a, b = xy[:, 1]-xy[:, 0], xy[:, 2]-xy[:, 0]
        weights = abs(a[:, 0]*b[:, 1] - a[:, 1]*b[:, 0])/2
        centres[index].append(np.average(xy.mean(axis=1), weights=weights, axis=0))
        if not index:
            area += weights.sum()
    first, second = min(((x, y) for x in centres[0] for y in centres[1]), key=lambda p: math.dist(*p))
    arc = math.acos(np.dot(first, second)/(math.hypot(*first)*math.hypot(*second)))
    turn = 2*config.stator.stack_length_mm + math.pi*arc*(math.hypot(*first)+math.hypot(*second))/2
    if wire:
        turn += 4*wire.end_turn_extension_mm
        copper = wire.strands_in_hand * math.pi * (wire.wire_bare_diameter_mm/2)**2
    else:
        copper = 0.45*area/winding.turns_per_coil
    turns = config.stator.slot_count*winding.turns_per_coil/6
    return float(turns*turn*0.001/(58*copper))


def _eddy_components(config, frames, record):
    """Locate differences without discarding harmonics or changing the loss estimate."""
    history = stator_flux_history(frames)
    n = len(frames)
    orders = np.arange(1, n // 2)
    power = sum(abs(np.fft.rfft(b, axis=0)[orders])**2 for b in (history.bx_t, history.by_t))
    mass = history.area_m2 * config.stator.stack_length_mm * 1e-3 * M350_50A_LOSS.density_kg_m3
    watts = M350_50A_LOSS.kc * (2*record.electrical_frequency_Hz*orders/n)**2 * (power @ mass)
    if not math.isclose(float(watts.sum()), record.iron_eddy_loss_W, rel_tol=1e-9):
        raise ValueError("Harmonic loss decomposition differs from total")
    return watts.tolist()


def loss_comparison(config, directory, key, femm_points, native_torque):
    samples, reference = [], []
    peaks = {"standard": [], "femm5": []}
    for i in range(len(GRID)):
        sample = _native(directory / "standard" / key / f"{i:02}.npz")
        other, mesh = _answer(directory / "femm5" / key / f"{i:02}.ans")
        if not i:
            resistance = _resistance(config, mesh)
        samples.append(sample)
        reference.append(other)
        for lane, field in [("standard", sample), ("femm5", other)]:
            peaks[lane].append(float(np.hypot(field.bx_t, field.by_t).max()))
    coil, femm = [estimate_iron_loss(config, history, GRID) for history in (samples, reference)]
    for record in (coil, femm):
        if record.status == "unavailable":
            raise ValueError(record.status_reason)
    winding, losses = operating_point_losses(config, native_torque, coil)
    actual = {k: getattr(coil, k) for k in STATOR_KEYS}
    expected = {k: getattr(femm, k) for k in STATOR_KEYS}
    actual.update(phase_resistance_ohm=winding.phase_resistance_ohm, copper_loss_W=losses.copper_loss_W)
    current_sq = mean(sum(x*x for x in row["terminal_current_A"]) for row in femm_points)
    expected.update(phase_resistance_ohm=resistance, copper_loss_W=resistance*current_sq)
    return {"stator_meshes": {"standard": len({s.signature for s in samples}),
                              "femm5": len({s.signature for s in reference})},
            "eddy_W_orders_1_to_23": {"standard": _eddy_components(config, samples, coil),
                                      "femm5": _eddy_components(config, reference, femm)},
            "grade": grade_stator(actual, expected, spec()["gates"]),
            "stator_peak_T": {k: max(v) for k, v in peaks.items()},
            "coilEM": coil.model_dump(), "FEMM5": femm.model_dump(),
            "wire_source": winding.wire_source, "fill": winding.copper_fill,
            "method": "Az curl in each solver mesh, common coilEM harmonic loss law. DC copper from FEMM slot "
                      "centroids, conductor dimensions and solved circuit currents, including modelled end turns."}
