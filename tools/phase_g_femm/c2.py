"""C2: fixed, electrically segmented magnet meshes and field history extraction for FEMM 4.2.

All coordinates are millimetres in the zero-pose drawing. A is nodal (Wb/m),
B is elementwise (T). An air-gap boundary moves the fields, not the drawing.
"""

from __future__ import annotations

import math
import re
import subprocess
from pathlib import Path

import numpy as np

from tools.phase_g_femm import contract

# Magnet radii (local x on the flat IPM), half-width (angle in radians on SPM).
# The signed phase and the magnet material come from the original FEMM drawing.
SHAPES = {
    "inner_spm": (27.0, 29.5, 16.5 / (2 * 28.25)),
    "flat_ipm": (36.455909502136144, 39.455909502136144, 11.820242359131596),
    "outer_spm": (21.4, 23.4, 11.96 / (2 * 22.4)),
}
PROBES = {
    "inner_spm": ((36, 15), (46, 0), (37.366093835, 0), (24, 0), (28.25, 0), (28.9, 8.4)),
    "flat_ipm": ((54.4, 15), (70.4, 0), (55.208184562, 0), (33, 0), (37.9559, 0), (39.3014, 8.634)),
    "outer_spm": ((17, 15), (11.5, 0), (17.023220376, 0), (24.65, 0), (22.4, 0), (21.8, 7.6)),
}
PROBE_NAMES = ("tooth", "yoke", "slot", "rotor", "magnet_centre", "magnet_edge")
FIRST_GROUP = 1000


def register(directory: Path, motor: str) -> dict:
    """Keep C2 off the original Phase G protocol and bind resumes to the clean source."""
    if motor not in PROBES or directory.is_relative_to(contract.ROOT):
        raise ValueError("C2 needs a registered motor and an external output directory")
    if (directory / "preparation.json").exists() and not (directory / "protocol.json").exists():
        raise ValueError("Unregistered preparation in C2 output directory")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=contract.ROOT):
        raise ValueError("C2 requires a clean checkout")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=contract.ROOT, text=True).strip()
    return {
        "schema": "coilem.c2_femm_history/v1",
        "source_commit": source,
        "solver": "FEMM 4.2",
        "segment_index": "3 * zero-based pole + width third (increasing local angle or y)",
        "fields": "magnet_A at triangle corners (Wb/m), slot and rotor element B and unsmoothed probe_B (T)",
        "probes": [{"name": name, "radius_mm": r, "angle_deg": deg, "frame": "stator" if i < 3 else "rotor"}
                   for i, (name, (r, deg)) in enumerate(zip(PROBE_NAMES, PROBES[motor], strict=True))],
    }


def polar(radius, angle):
    return radius * math.cos(angle), radius * math.sin(angle)


def local_point(motor, theta, radius, across):
    if motor == "flat_ipm":
        x, y = polar(radius, theta)
        return x - across * math.sin(theta), y + across * math.cos(theta)
    return polar(radius, theta + across)


def _labels(text):
    materials = re.findall(r'<BlockName>\s*=\s*"([^"]+)"', text)
    block = text.split("[NumBlockLabels] = ")[1].splitlines()
    for line in block[1:1 + int(block[0])]:
        fields = line.split()
        yield materials[int(fields[2]) - 1], fields


def split_magnets(femm, model, motor, poles):
    """Make the two internal mesh edges without changing material, magnetization or mesh control."""
    femm.mi_saveas(str(model))
    text = model.read_text(encoding="latin-1")
    points = text.split("[NumPoints] = ")[1].splitlines()
    vertices = np.array([line.split()[:2] for line in points[1:1 + int(points[0])]], dtype=float)
    r0, r1, half = SHAPES[motor]
    mid = (r0 + r1) / 2
    magnets = set()
    for material, fields in _labels(text):
        if not (material.startswith("Magnet_") or material == "PermanentMagnet"):
            continue
        x, y = map(float, fields[:2])
        pole = round(math.atan2(y, x) * poles / math.tau) % poles
        theta = math.tau * pole / poles
        # Outer SPM uses a sector centroid, displaced inwards from the mid-radius.
        along = x * math.cos(theta) + y * math.sin(theta)
        across = y * math.cos(theta) - x * math.sin(theta)
        if pole in magnets or not r0 < along < r1 or abs(across) > 1e-6:
            raise ValueError(f"Unexpected magnet centre for {motor}: {(x, y)}")
        magnets.add(pole)
        for sign in (-1, 1):
            for radius in (r0, r1):
                corner = local_point(motor, theta, radius, sign * half)
                if np.linalg.norm(vertices - corner, axis=1).min() > 1e-6:
                    raise ValueError(f"Magnet corner not present in the original model: {corner}")
            a, b = (local_point(motor, theta, r, sign * half / 3) for r in (r0, r1))
            femm.mi_drawline(*a, *b)
        mesh = float(fields[3])
        for third in (-1, 0, 1):
            label = local_point(motor, theta, mid, third * 2 * half / 3) if third else (x, y)
            if third:
                femm.mi_addblocklabel(*label)
            femm.mi_selectlabel(*label)
            group = FIRST_GROUP + 3 * pole + third + 1
            femm.mi_setblockprop(material, int(mesh < 0), max(mesh, 0), "<None>", float(fields[5]), group, 1)
            femm.mi_clearselected()
    if len(magnets) != poles:
        raise ValueError(f"Expected {poles} magnets, found {len(magnets)}")


def audit_segments(corners, segment, motor, poles):
    """Check every vertex against the two cuts, as well as the area of every third."""
    r0, r1, half = SHAPES[motor]
    if not np.array_equal(np.unique(segment), np.arange(3 * poles)):
        raise ValueError("Missing magnet or segment")
    theta = (segment // 3)[:, None] * (math.tau / poles)
    x, y = corners[:, :, 0], corners[:, :, 1]
    local_x = x * np.cos(theta) + y * np.sin(theta)
    local_y = y * np.cos(theta) - x * np.sin(theta)
    width = local_y if motor == "flat_ipm" else np.arctan2(local_y, local_x)
    centre = ((segment % 3) - 1)[:, None] * 2 * half / 3
    if np.any(np.abs(width - centre) > half / 3 + 1e-7):
        raise ValueError("A magnet triangle crosses a segment boundary")
    areas = np.bincount(segment, weights=contract.areas(corners)) * 1e6
    target = (r1 - r0) * 2 * half / 3 if motor == "flat_ipm" else (r1**2 - r0**2) * half / 3
    if not np.allclose(areas, target, rtol=0.005, atol=0):
        raise ValueError(f"Magnet segment areas differ from the drawing: {areas}, expected {target}")
    return areas


def answer_fields(answer):
    """Read the pinned planar DC FEMM 4.2 format. Connectivity and label indices are zero based."""
    model, result = answer.read_text(encoding="latin-1").split("[Solution]")
    groups = np.array([int(fields[6]) for _, fields in _labels(model)])
    lines = result.strip().splitlines()
    n = int(lines[0])
    nodes = np.fromstring("\n".join(lines[1:n + 1]), sep=" ").reshape(n, 4)
    count = int(lines[n + 1])
    triangles = np.fromstring("\n".join(lines[n + 2:n + 2 + count]), sep=" ").reshape(count, 8)[:, :4]
    if not np.equal(triangles, np.floor(triangles)).all():
        raise ValueError("Invalid FEMM connectivity")
    triangles = triangles.astype(np.int64)
    if not np.isfinite(nodes).all() or np.any(triangles[:, :4] < 0):
        raise ValueError("Invalid FEMM mesh or potential")
    vertices = nodes[triangles[:, :3]]
    return vertices[:, :, :2], vertices[:, :, 2], groups[triangles[:, 3]]


def curl(corners, az):
    """Piecewise constant B = (dA/dy, -dA/dx), converting mm to m."""
    u = (corners[:, 1] - corners[:, 0]) * 1e-3
    v = (corners[:, 2] - corners[:, 0]) * 1e-3
    det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    if np.any(det == 0):
        raise ValueError("Degenerate FEMM element")
    a, b = az[:, 1] - az[:, 0], az[:, 2] - az[:, 0]
    return np.column_stack((u[:, 0] * b - v[:, 0] * a, u[:, 1] * b - v[:, 1] * a)) / det[:, None]


def export(femm, answer, motor, poles, coils, geometry_path, first):
    corners, az, group = answer_fields(answer)
    rotor = group == contract.ROTOR_GROUP
    magnet = group >= FIRST_GROUP
    slots = [coil["group"] for coil in coils]
    slot = np.isin(group, slots)
    if not rotor.any() or set(group[slot]) != set(slots):
        raise ValueError("Missing rotor or winding group")
    segment = group[magnet] - FIRST_GROUP
    fields = curl(corners, az)
    femm.mo_smooth("off")
    # Independently check the parser, dimensions and signs against the postprocessor on every pose.
    for mask in (rotor, slot, magnet):
        indices = np.flatnonzero(mask)
        i = indices[contract.areas(corners[mask]).argmax()]
        actual = femm.mo_getpointvalues(*corners[i].mean(axis=0))[:3]
        if not np.allclose(actual, [az[i].mean(), *fields[i]], rtol=1e-6, atol=1e-9):
            raise ValueError("Nodal solution disagrees with FEMM centroid A or B")
    probes = np.array([femm.mo_getpointvalues(*polar(r, math.radians(deg)))[1:3] for r, deg in PROBES[motor]])
    if probes.shape != (len(PROBE_NAMES), 2) or not np.isfinite(probes).all() or not np.isfinite(fields).all():
        raise ValueError("Missing or invalid C2 field")
    geometry = dict(rotor_corners=corners[rotor], slot_corners=corners[slot], slot_group=group[slot],
                    magnet_corners=corners[magnet], magnet_segment=segment)
    if first:
        audit_segments(corners[magnet], segment, motor, poles)
        contract.write_npz(geometry_path, **geometry)
    else:
        with np.load(geometry_path) as saved:
            if any(not np.array_equal(value, saved[key]) for key, value in geometry.items()):
                raise ValueError("C2 element order or assignment changed")
    contract.write_npz(answer.parent / "fields.npz", rotor=fields[rotor], slot=fields[slot],
                       magnet_A=az[magnet], probe_B=probes)
    return geometry["rotor_corners"]
