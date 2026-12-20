"""The benchmark as an experiment: factors, coverage and the order cases run in.

A case is one motor geometry at one operating point. This module reads the
level of each factor (rotor type, winding, load, ...) from the case's
registered fixture, measures how much of the factor space a set of cases
covers, and orders the cases so that a run covers the most in the least time.
``coilem benchmark`` solves in that order; its ``--smoke`` and ``--quick``
tiers and ``--budget`` are the first cases of it.

The order is a function of the registered fixtures and of the run times in the
published platform records. It uses no measured result.
"""

from __future__ import annotations

import hashlib
import json
import math
from fractions import Fraction
from itertools import combinations
from statistics import median

from backend.benchmark_suite.contract import DATA_ROOT, checked_json

# The parts of a fixture that describe the motor; the rest is how it is run.
GEOMETRY_KEYS = ("topology", "rotor_layout", "stator", "rotor", "winding", "materials", "geometry_reference")
# A tier is the first cases of the order, up to this share of the full suite's run time.
TIERS = {"smoke": 0.05, "quick": 0.25}
# The order first covers every pair of factor levels the suite has, then every triple.
STRENGTHS = (2, 3)


def _rotor(config, case):
    if config["topology"] == "SPM":
        return "surface magnets, outer rotor" if config.get("rotor_layout") == "outer" else "surface magnets, inner rotor"
    shape = config["rotor"].get("ipm_topology")
    return {"flat_buried": "interior magnets, flat", "v_shape": "interior magnets, V"}.get(shape, "interior magnets, imported shape")


def _winding(config, case):
    winding = config["winding"]
    if winding["type"] == "concentrated":
        return "concentrated"
    full_pitch = Fraction(config["stator"]["slot_count"], config["rotor"]["pole_count"])
    span = winding.get("coil_span")
    return "distributed, short pitch" if span is not None and span < full_pitch else "distributed, full pitch"


def _layers(config, case):
    return "1 layer" if config["winding"]["layers"] == 1 else "2 layers"


def _slots_per_pole_per_phase(config, case):
    q = Fraction(config["stator"]["slot_count"], 3 * config["rotor"]["pole_count"])
    return "under 0.5" if q < Fraction(1, 2) else "0.5" if q == Fraction(1, 2) else "over 0.5 to 1" if q <= 1 else "over 1"


def _poles(config, case):
    poles = config["rotor"]["pole_count"]
    return "4 or fewer" if poles <= 4 else "6 to 16" if poles <= 16 else "over 16"


def _size(config, case):
    diameter = max(config["stator"]["OD_mm"], config["rotor"]["OD_mm"])
    return "under 35 mm" if diameter < 35 else "35 to 80 mm" if diameter < 80 else "80 to 220 mm" if diameter < 220 else "over 220 mm"


def _tooth_tip(config, case):
    return "shoe" if config["stator"].get("tooth_shoe_enabled") else "none"


def _excitation(config, case):
    params = config["solve_params"]
    if params.get("excitation_mode"):
        return "six-step"
    return "sinusoidal" if params["current_amplitude_A"] else "zero current"


def electric_loading_kA_per_m(config):
    """RMS ampere-conductors per metre of air-gap circumference: slots x conductors per slot x I / (paths x pi x D)."""

    params, stator, winding = config["solve_params"], config["stator"], config["winding"]
    scale = {"rms": 1.0, "peak": 1 / math.sqrt(2), "plateau": math.sqrt(2 / 3)}[params.get("current_amplitude_convention", "peak")]
    diameter_m = (stator["OD_mm"] if config.get("rotor_layout") == "outer" else stator["ID_mm"]) / 1000
    conductors = stator["slot_count"] * winding["turns_per_coil"] / max(1, winding.get("parallel_paths") or 1)
    return conductors * params["current_amplitude_A"] * scale / (math.pi * diameter_m) / 1000


def _load(config, case):
    loading = electric_loading_kA_per_m(config)
    return "none" if loading == 0 else "under 10 kA/m" if loading < 10 else "10 to 20 kA/m" if loading < 20 else "over 20 kA/m"


def _current_angle(config, case):
    if _excitation(config, case) != "sinusoidal":
        return None
    return f"{config['solve_params'].get('current_angle_deg') or 0:g}°"


def _magnet_temperature(config, case):
    temperature = config["solve_params"].get("magnet_temperature_C")
    return "catalog (room temperature)" if temperature is None else f"{temperature:g} °C"


def _mesh(config, case):
    params = config["solve_params"]
    return params["mesh_density"].replace("_", " ") + (", corners refined" if params.get("corner_refinement") else "")


def _quantity(config, case):
    if case["phase"] == "E":
        return "cogging torque"
    if case["phase"] == "D":
        return "six-step torque"
    return "d/q flux linkage" if case.get("dq_reference") else "torque and back-EMF"


# (key, group, title, level of a case). A level of None means the factor does not apply to the case.
FACTORS = (
    ("rotor", "Geometry", "Rotor", _rotor),
    ("winding", "Geometry", "Winding", _winding),
    ("layers", "Geometry", "Winding layers", _layers),
    ("slots_per_pole_per_phase", "Geometry", "Slots per pole per phase", _slots_per_pole_per_phase),
    ("poles", "Geometry", "Poles", _poles),
    ("size", "Geometry", "Outer diameter", _size),
    ("tooth_tip", "Geometry", "Tooth tip", _tooth_tip),
    ("excitation", "Operating point", "Excitation", _excitation),
    ("load", "Operating point", "Electric loading", _load),
    ("current_angle", "Operating point", "Current angle", _current_angle),
    ("magnet_temperature", "Operating point", "Magnet temperature", _magnet_temperature),
    ("mesh", "Numerics", "Mesh", _mesh),
    ("quantity", "Result", "Quantity checked", _quantity),
)
FACTOR_LEVEL = {key: level for key, _, _, level in FACTORS}


def geometry_id(config):
    """Eight hex digits that two cases share exactly when they solve the same motor."""

    geometry = {key: config.get(key) for key in GEOMETRY_KEYS}
    return hashlib.sha256(json.dumps(geometry, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:8]


def cell(case, config):
    return {
        "id": case["id"],
        "phase": case["phase"],
        "geometry": geometry_id(config),
        "request": case["jobs"][0]["input_sha256"],
        "levels": {key: level(config, case) for key, _, _, level in FACTORS},
    }


def cells(spec, root=DATA_ROOT):
    """One cell per registered case, read from its first native fixture."""

    return [cell(case, checked_json(root, case["jobs"][0]["fixture"], case["jobs"][0]["fixture_sha256"])) for case in spec["cases"]]


def tuples(levels, strength=2):
    """Every combination of ``strength`` factor levels a case exercises together."""

    present = sorted((key, level) for key, level in levels.items() if level is not None)
    return frozenset(combinations(present, strength))


def covered(cells_, strength=2):
    return frozenset().union(*(tuples(c["levels"], strength) for c in cells_)) if cells_ else frozenset()


def reference_cost(records, case_ids):
    """Each case's share of the full suite's run time, averaged over the published records.

    A case no record timed gets the median share, unless a record marks it
    unsupported: such a case solves nothing and gets ``None``.
    """

    shares = {case_id: [] for case_id in case_ids}
    unsupported = set()
    for record in records.values():
        times = record.get("case_runtime_s", {})
        total = sum(times.get(case_id, 0.0) for case_id in case_ids)
        for case_id in case_ids:
            if (record.get("cases", {}).get(case_id) or {}).get("status") == "UNSUPPORTED":
                unsupported.add(case_id)
            elif total and case_id in times:
                shares[case_id].append(times[case_id] / total)
    known = {case_id: sum(values) / len(values) for case_id, values in shares.items() if values}
    typical = median(known.values()) if known else 1.0 / max(1, len(case_ids))
    return {case_id: None if case_id in unsupported and case_id not in known else known.get(case_id, typical) for case_id in case_ids}


def run_order(cells_, cost):
    """Case ids, most new coverage per unit of run time first.

    Greedy covering: the next case is the one that adds the most factor-level
    pairs not yet covered, per unit of its cost. When every pair is covered the
    same rule continues on triples, and what is left then repeats a combination
    already solved and runs cheapest first. A case that solves nothing is last.
    """

    by_id = {c["id"]: c for c in cells_}
    remaining = sorted(case_id for case_id in by_id if cost[case_id] is not None)
    order = []
    for strength in STRENGTHS:
        seen = set(covered([by_id[case_id] for case_id in order], strength))
        while remaining:
            gain = {case_id: len(tuples(by_id[case_id]["levels"], strength) - seen) for case_id in remaining}
            best = min(remaining, key=lambda case_id: (-gain[case_id] / cost[case_id], cost[case_id], case_id))
            if not gain[best]:
                break
            order.append(best)
            remaining.remove(best)
            seen |= tuples(by_id[best]["levels"], strength)
    order += sorted(remaining, key=lambda case_id: (cost[case_id], case_id))
    return order + sorted(case_id for case_id in by_id if cost[case_id] is None)


def tier_cases(order, cost, share):
    """The first cases of the order that fit in ``share`` of the full suite's run time."""

    chosen, spent = [], 0.0
    for case_id in order:
        if cost[case_id] is None or spent + cost[case_id] > share + 1e-12:
            break
        chosen.append(case_id)
        spent += cost[case_id]
    return chosen


def within_budget(order, seconds, budget_s):
    """The first cases of the order whose expected run times fit in ``budget_s``; at least one case."""

    chosen, spent = [], 0.0
    for case_id in order:
        expected = seconds.get(case_id)
        if expected is None or (chosen and spent + expected > budget_s):
            break
        chosen.append(case_id)
        spent += expected
    return chosen


def solved(cells_, cost):
    """The cells this release solves: an unsupported case covers nothing."""

    return [c for c in cells_ if cost[c["id"]] is not None]


def progress(cells_, order, cost):
    """For each solved case of the order: the cumulative share of run time and of the suite's pairs covered."""

    by_id = {c["id"]: c for c in cells_}
    total = len(covered(solved(cells_, cost))) or 1
    seen, spent, rows = set(), 0.0, {}
    for case_id in order:
        if cost[case_id] is None:
            continue
        seen |= tuples(by_id[case_id]["levels"])
        spent += cost[case_id]
        rows[case_id] = {"time_share": spent, "pair_share": len(seen) / total}
    return rows


def plan(spec, records, root=DATA_ROOT):
    """Everything the command and the design document need for one suite."""

    cells_ = cells(spec, root)
    cost = reference_cost(records, [c["id"] for c in cells_])
    order = run_order(cells_, cost)
    return {
        "cells": cells_,
        "cost": cost,
        "order": order,
        "tiers": {name: tier_cases(order, cost, share) for name, share in TIERS.items()},
        "progress": progress(cells_, order, cost),
    }
