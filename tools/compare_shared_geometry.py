"""How far the shared-builder geometry is from the production geometry.

For each design this draws the motor twice, with the production code
(``backend.geometry_ir``, the drawing ``COILEM_SHARED_GEOMETRY=0`` keeps) and
with the composable builders through ``backend.geometry_ir_from_config``, and
measures the difference without meshing or solving. Neither side follows the
switch, so the comparison is the same whichever drawing is the default:

* area of each kind of region (yoke, teeth, coil sides, magnets, pockets,
  rotor core, air gap, shaft), in percent of the production area;
* each coil side's phase, direction, layer and turn share, slot by slot;
* each magnet's position and magnetization direction;
* the air-gap radii;
* every corner of every coil side, tooth, magnet and pocket outline.

    python -m tools.compare_shared_geometry            # every design file in the repo, by family
    python -m tools.compare_shared_geometry design.json --json out.json

Each family's report ends with the designs that differ by more than float
noise (``NOISE``), by name; ``--json`` lists them under ``differing``.

A family is ready for the shared builders when its rows are all zero, or when
every non-zero row is a difference that has been accepted on purpose.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.geometry_drawer import compute_geometry  # noqa: E402
from backend.geometry_ir_builders import compose_radial_motor_ir  # noqa: E402
from backend.geometry_ir_from_config import SharedGeometryUnsupported, shared_geometry_specs  # noqa: E402
from backend.geometry_ir_motor import build_analytic_geometry, enrich_geometry_ir_physics  # noqa: E402
from backend.models import MotorConfig  # noqa: E402

# Region kinds that are air in both drawings but are split differently
# (slot mouth, gap between surface magnets, the air gap itself).
AIR_KINDS = ("Airgap", "SlotOpeningAir", "InterPoleAir", "Air")


def _wrap_deg(angle: float) -> float:
    return (angle + 180.0) % 360.0 - 180.0


def _centroid(region) -> tuple[float, float]:
    """Mean of the outline's sampled points: exact enough to pair regions and compare symmetric magnets."""
    xs: list[float] = []
    ys: list[float] = []
    for seg in region.loops[0].segments:
        xs.append(seg.start.x_mm)
        ys.append(seg.start.y_mm)
        if seg.kind == "arc" and seg.center is not None:
            a0 = math.atan2(seg.start.y_mm - seg.center.y_mm, seg.start.x_mm - seg.center.x_mm)
            a1 = math.atan2(seg.end.y_mm - seg.center.y_mm, seg.end.x_mm - seg.center.x_mm)
            sweep = math.radians(seg.sweep_deg) if seg.sweep_deg is not None else math.atan2(math.sin(a1 - a0), math.cos(a1 - a0))
            radius = math.hypot(seg.start.x_mm - seg.center.x_mm, seg.start.y_mm - seg.center.y_mm)
            mid = a0 + 0.5 * sweep
            xs.append(seg.center.x_mm + radius * math.cos(mid))
            ys.append(seg.center.y_mm + radius * math.sin(mid))
    return sum(xs) / len(xs), sum(ys) / len(ys)


OUTLINE_KINDS = ("SlotWinding", "StatorTooth", "Magnet", "MagnetPocketAir")


def _outline_points(ir, frame_deg: float) -> dict[str, list[tuple[float, float]]]:
    """Corner points of every outline, per kind of region, turned into the stator frame."""
    turn = math.radians(-frame_deg)
    cos_t, sin_t = math.cos(turn), math.sin(turn)
    points: dict[str, list[tuple[float, float]]] = collections.defaultdict(list)
    for region in ir.regions:
        if region.kind in OUTLINE_KINDS:
            for loop in region.loops:
                for seg in loop.segments:
                    x, y = seg.start.x_mm, seg.start.y_mm
                    points[region.kind].append((x * cos_t - y * sin_t, x * sin_t + y * cos_t))
    return points


def _outline_distance_mm(a: dict, b: dict) -> float:
    """Largest distance from a corner in one drawing to the nearest corner of the same kind in the other."""
    import numpy as np

    worst = 0.0
    for kind in set(a) | set(b):
        if not a.get(kind) or not b.get(kind):
            return float("inf")
        pa, pb = np.asarray(a[kind]), np.asarray(b[kind])
        distance = np.sqrt(((pa[:, None, :] - pb[None, :, :]) ** 2).sum(axis=2))
        worst = max(worst, float(distance.min(axis=1).max()), float(distance.min(axis=0).max()))
    return worst


def _kind_areas(ir) -> dict[str, float]:
    areas: dict[str, float] = collections.defaultdict(float)
    for region in ir.regions:
        areas["Air" if region.kind in AIR_KINDS else region.kind] += float(region.area_mm2)
    return dict(areas)


def _magnets(ir, frame_deg: float) -> list[tuple[float, float, float]]:
    """(centre angle, centre radius, magnetization direction) per magnet, angles relative to ``frame_deg``."""
    rows = []
    for region in ir.regions:
        if region.kind != "Magnet":
            continue
        cx, cy = _centroid(region)
        mx, my = region.magnetization_xy if region.magnetization_xy else (0.0, 0.0)
        rows.append((_wrap_deg(math.degrees(math.atan2(cy, cx)) - frame_deg), math.hypot(cx, cy),
                     _wrap_deg(math.degrees(math.atan2(my, mx)) - frame_deg)))
    return rows


def _coil_sides(ir, frame_deg: float) -> dict[tuple[int, int], tuple]:
    sides = {}
    turn = math.radians(-frame_deg)
    for region in ir.regions:
        spec = region.winding_spec
        if region.kind == "SlotWinding" and spec is not None:
            cx, cy = _centroid(region)
            centre = (cx * math.cos(turn) - cy * math.sin(turn), cx * math.sin(turn) + cy * math.cos(turn))
            sides[(spec.slot_index, spec.layer)] = (spec.phase, spec.direction, round(spec.turn_fraction, 9),
                                                    float(region.area_mm2), centre)
    return sides


def compare(config: MotorConfig) -> dict:
    """Differences between the two drawings of one design. Raises ``SharedGeometryUnsupported``."""
    if config.rotor.magnet_shape != "arc" or config.stator.slot_shape != "parallel_tooth":
        raise SharedGeometryUnsupported("Only the shared builders draw this shape: there is no second drawing")
    geom = compute_geometry(config)
    # The production code itself, not build_geometry_ir: that follows the switch.
    production = enrich_geometry_ir_physics(build_analytic_geometry(config, geom=geom), config=config)
    specs = shared_geometry_specs(config, geom=geom)
    shared = compose_radial_motor_ir(specs.stator, specs.rotor,
                                     rotor_angle_deg=specs.rotor_offset_deg - specs.stator_offset_deg)

    result: dict = {"area_pct": {}, "count": {}}
    prod_areas, shared_areas = _kind_areas(production), _kind_areas(shared)
    for kind in sorted(set(prod_areas) | set(shared_areas)):
        a, b = prod_areas.get(kind, 0.0), shared_areas.get(kind, 0.0)
        result["area_pct"][kind] = 100.0 * (b - a) / a if a > 0 else (0.0 if b == 0 else float("inf"))
    prod_count = collections.Counter(r.kind for r in production.regions if r.kind not in AIR_KINDS)
    shared_count = collections.Counter(r.kind for r in shared.regions if r.kind not in AIR_KINDS)
    result["count"] = {k: [prod_count.get(k, 0), shared_count.get(k, 0)]
                       for k in sorted(set(prod_count) | set(shared_count)) if prod_count.get(k, 0) != shared_count.get(k, 0)}

    prod_sides, shared_sides = _coil_sides(production, specs.stator_offset_deg), _coil_sides(shared, 0.0)
    result["winding_mismatches"] = sum(
        1 for key in set(prod_sides) | set(shared_sides)
        if prod_sides.get(key, (None,))[:3] != shared_sides.get(key, (None,))[:3]
    )
    common = [k for k in prod_sides if k in shared_sides and prod_sides[k][3] > 0]
    result["coil_side_area_pct"] = max((abs(100.0 * (shared_sides[k][3] - prod_sides[k][3]) / prod_sides[k][3])
                                        for k in common), default=0.0)
    result["coil_side_position_mm"] = max((math.dist(shared_sides[k][4], prod_sides[k][4]) for k in common), default=0.0)

    prod_magnets = _magnets(production, specs.stator_offset_deg)
    shared_magnets = _magnets(shared, 0.0)
    position = direction = radius = 0.0
    for angle, r_mm, m_dir in prod_magnets:
        if not shared_magnets:
            break
        nearest = min(shared_magnets, key=lambda row: (abs(_wrap_deg(row[0] - angle)), abs(row[1] - r_mm)))
        position = max(position, abs(_wrap_deg(nearest[0] - angle)))
        radius = max(radius, abs(nearest[1] - r_mm))
        direction = max(direction, abs(_wrap_deg(nearest[2] - m_dir)))
    result["magnet_position_deg"] = position
    result["magnet_radius_mm"] = radius
    result["magnet_direction_deg"] = direction

    result["outline_mm"] = _outline_distance_mm(_outline_points(production, specs.stator_offset_deg),
                                                _outline_points(shared, 0.0))

    a, b = production.airgap_spec, shared.airgap_spec
    result["airgap_radius_mm"] = max(abs(a.r_inner_mm - b.r_inner_mm), abs(a.r_outer_mm - b.r_outer_mm),
                                     abs(a.r_rotor_mm - b.r_rotor_mm), abs(a.r_stator_mm - b.r_stator_mm))
    result["shared_validation_issues"] = [str(i) for i in shared.validation_report().issues][:5]
    return result


def family(config: MotorConfig) -> str:
    rotor = "SPM" if str(config.topology).upper() == "SPM" else f"IPM {config.rotor.ipm_topology}"
    layout = "outer rotor" if str(getattr(config, "rotor_layout", "inner")) == "outer" else "inner rotor"
    shoe = "shoes" if config.stator.tooth_shoe_enabled else "no shoes"
    reference = ", imported geometry" if getattr(config, "geometry_reference", None) else ""
    return f"{rotor}, {layout}, {config.winding.type} {config.winding.layers}-layer, {shoe}{reference}"


def _find_configs(obj, out: list) -> None:
    if isinstance(obj, dict):
        if isinstance(obj.get("stator"), dict) and "rotor" in obj:
            out.append(obj)
        for value in obj.values():
            _find_configs(value, out)
    elif isinstance(obj, list):
        for value in obj:
            _find_configs(value, out)


DESIGN_FILE_SUFFIXES = (".json", ".openem", ".coilem")


def repo_configs(root: Path = ROOT, folders=("benchmarks", "tests", "backend", "docs", "coilem",
                                             "frontend/src/public", "references")):
    """Every distinct valid design found in the repo's JSON and design files (the app's examples included)."""
    seen: dict[str, tuple[str, MotorConfig]] = {}
    for folder in folders:
        for directory, _dirs, files in os.walk(root / folder):
            for name in sorted(files):
                path = Path(directory) / name
                if not name.endswith(DESIGN_FILE_SUFFIXES) or path.stat().st_size > 3_000_000:
                    continue
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue
                found: list = []
                _find_configs(data, found)
                for raw in found:
                    key = hashlib.sha1(json.dumps(raw, sort_keys=True).encode()).hexdigest()
                    if key in seen:
                        continue
                    try:
                        seen[key] = (str(path.relative_to(root)), MotorConfig.model_validate(raw))
                    except ValueError:
                        continue
    return list(seen.values())


SCALARS = ("outline_mm", "coil_side_area_pct", "coil_side_position_mm", "magnet_position_deg", "magnet_radius_mm",
           "magnet_direction_deg", "airgap_radius_mm")
# A measure above this (mm, degrees or percent) is a difference, not float noise:
# the two drawings agree to about 1e-13 where they agree at all.
NOISE = 1.0e-9


def differences(diff: dict) -> dict:
    """What ``compare`` found beyond float noise; empty when the two drawings agree."""
    found = {key: diff[key] for key in SCALARS if diff[key] > NOISE}
    areas = {kind: pct for kind, pct in diff["area_pct"].items() if abs(pct) > NOISE}
    if areas:
        found["area_pct"] = areas
    for key in ("count", "winding_mismatches", "shared_validation_issues"):
        if diff[key]:
            found[key] = diff[key]
    return found


def summarize(rows: list[tuple[str, MotorConfig]]) -> dict:
    families: dict[str, dict] = {}
    for source, config in rows:
        entry = families.setdefault(family(config), {"designs": 0, "compared": 0, "unsupported": collections.Counter(),
                                                     "errors": collections.Counter(), "area_pct": {}, "winding_mismatches": 0,
                                                     "count_differs": 0, "validation_issues": 0, "worst": {},
                                                     "differing": []})
        entry["designs"] += 1
        try:
            diff = compare(config)
        except SharedGeometryUnsupported as exc:
            entry["unsupported"][str(exc)] += 1
            continue
        except Exception as exc:  # a builder refusing a design is a finding, not a crash
            entry["errors"][f"{type(exc).__name__}: {str(exc)[:100]}"] += 1
            continue
        entry["compared"] += 1
        found = differences(diff)
        if found:
            entry["differing"].append({"source": source, **found})
        for kind, pct in diff["area_pct"].items():
            if abs(pct) > abs(entry["area_pct"].get(kind, 0.0)):
                entry["area_pct"][kind] = pct
                entry["worst"][kind] = source
        for key in SCALARS:
            entry[key] = max(entry.get(key, 0.0), diff[key])
        entry["winding_mismatches"] += diff["winding_mismatches"]
        entry["count_differs"] += 1 if diff["count"] else 0
        entry["validation_issues"] += 1 if diff["shared_validation_issues"] else 0
    for entry in families.values():
        entry["unsupported"] = dict(entry["unsupported"])
        entry["errors"] = dict(entry["errors"])
    return families


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("designs", nargs="*", type=Path, help="Design files; default is every design in the repo")
    parser.add_argument("--json", type=Path, help="Write the full result here")
    args = parser.parse_args(argv)
    if args.designs:
        rows = []
        for path in args.designs:
            found: list = []
            _find_configs(json.loads(path.read_text(encoding="utf-8")), found)
            rows.extend((str(path), MotorConfig.model_validate(raw)) for raw in found)
    else:
        rows = repo_configs()
    families = summarize(rows)
    for name, entry in sorted(families.items()):
        print(f"\n{name}: {entry['compared']} of {entry['designs']} compared")
        for reason, count in {**entry["unsupported"], **entry["errors"]}.items():
            print(f"  not drawn ({count}): {reason}")
        if not entry["compared"]:
            continue
        areas = ", ".join(f"{kind} {pct:+.3f}%" for kind, pct in sorted(entry["area_pct"].items()) if abs(pct) >= 5e-4)
        print(f"  largest area difference: {areas or 'none'}")
        print("  outline corners {outline_mm:.2e} mm apart at most".format(**entry))
        print("  coil side area {coil_side_area_pct:.3f}% and position {coil_side_position_mm:.4f} mm, "
              "magnet position {magnet_position_deg:.4f} deg, "
              "radius {magnet_radius_mm:.4f} mm, direction {magnet_direction_deg:.4f} deg, "
              "air-gap radii {airgap_radius_mm:.4f} mm".format(**entry))
        print(f"  winding mismatches {entry['winding_mismatches']}, designs with a different region count "
              f"{entry['count_differs']}, designs failing validation {entry['validation_issues']}")
        print(f"  designs that differ by more than {NOISE:g}: {len(entry['differing']) or 'none'}")
        for row in entry["differing"]:
            print("    " + row["source"] + ": " + ", ".join(f"{key} {value}" for key, value in row.items() if key != "source"))
    if args.json:
        args.json.write_text(json.dumps(families, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
