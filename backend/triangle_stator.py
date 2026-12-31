"""Experimental Triangle stator for full-circle surface-PM machines.

The rotor and the material contract still come from Gmsh. Only geometry IR
and the selected density are used to triangulate the stationary regions.
"""

from __future__ import annotations

import math

import numpy as np

from backend.rotor_motion_mesh import annular_strip


def _point(p):
    return complex(p.x_mm, p.y_mm)


def _label(region):
    """Pick an interior point on a scan line, accounting for holes in the yoke."""
    edges = []
    for loop in region.loops:
        for seg in loop.segments:
            a, b = _point(seg.start), _point(seg.end)
            if seg.kind == "arc":
                c = _point(seg.center)
                steps = math.ceil(abs(seg.sweep_deg))
                for i in range(1, steps):
                    v = c + (_point(seg.start) - c) * np.exp(1j * math.radians(seg.sweep_deg) * i / steps)
                    edges.append((a, v))
                    a = v
            edges.append((a, b))
    lo, hi = min(p.imag for p, _ in edges), max(p.imag for p, _ in edges)
    for fraction in (0.5, 0.25, 0.75):
        y = lo + (hi - lo) * fraction
        cuts = sorted(a.real + (b.real - a.real) * (y - a.imag) / (b.imag - a.imag) for a, b in edges if (a.imag > y) != (b.imag > y))
        if cuts and len(cuts) % 2 == 0:
            left, right = max(zip(cuts[::2], cuts[1::2]), key=lambda pair: pair[1] - pair[0])
            if right - left > 1e-6:
                return (left + right) / 2, y
    raise ValueError(f"Triangle cannot place an interior label in {region.region_id}")


def _curves(ir):
    # Adjacent regions traverse their common boundary in opposite directions.
    curves = {}
    for region in ir.regions:
        for loop in region.loops:
            for seg in loop.segments:
                a, b = _point(seg.start), _point(seg.end)
                sweep = seg.sweep_deg or 0.0
                if sweep < 0:
                    a, b, sweep = b, a, -sweep
                key = (a, b, _point(seg.center)) if sweep else tuple(sorted((a, b), key=lambda z: (z.real, z.imag)))
                curves[key] = (a, b, sweep)
    return list(curves.values())


def _straight_divisions(start, end, size):
    """Use midpoint bisection on tooth-shoe chords, ordinary sizing on flanks."""
    required = max(1, math.ceil(abs(end - start) / size))
    if abs(abs(start) - abs(end)) < 1e-6:
        # Preserve shoulder midpoints across refinements without shortening
        # the graded intervals at the bore or refining the full slot wall.
        return 1 << (required - 1).bit_length()
    return required


def _graded_boundary(ir, split, size, angular, tip, *, bulk_angle=1.0):
    """Grade straight flanks and adjacent arcs from each slot mouth.

    Leave one ungraded interval between opposing runs, even for thin shoes
    or a winding split that ends on the bore.
    """
    gap = ir.airgap_spec
    radius = round(gap.r_stator_mm, 8)
    curves = _curves(ir)

    def stationary(a):
        return (abs(a) < split) if gap.rotor_layout == "outer" else (abs(a) > split)

    def on(a):
        return abs(abs(a) - radius) < 1e-6

    nodes = dict.fromkeys(p for a, b, _ in curves if stationary(a) for p in (a, b))
    points = list(nodes)

    def add(p):
        points.append(p)
        return len(points) - 1

    ids = {p: i for i, p in enumerate(nodes)}
    lines = []
    arcs = []
    for a, b, sweep in curves:
        if not stationary(a):
            continue
        if sweep:
            arcs.append((ids[a], ids[b], sweep))
        else:
            lines.append((ids[a], ids[b]))
    shortest = min(math.radians(s) * radius for a, b, s in arcs if on(points[a]) and on(points[b]))
    flank = min(abs(points[a] - points[b]) for a, b in lines if on(points[a]) or on(points[b]))
    tip = min(tip, shortest / 4, flank / 4)
    lengths = [tip]
    step = tip
    while step < math.radians(0.25) * radius and 2 * sum(lengths) + 3 * step < shortest and sum(lengths) + step + tip < flank:
        lengths.append(step)
        step *= 1.3
    distances = np.cumsum(lengths).tolist()
    starts = {}
    for a, b in lines:
        if on(points[b]):
            a, b = b, a
        if on(points[a]):
            z, v = points[a], points[b]
            starts[a, b] = add(z + tip * (v - z) / abs(v - z))
    pieces = []
    for a, b, sweep in arcs:
        u, v = points[a], points[b]
        if not (on(u) and on(v)):
            pieces.append((a, b, sweep, None))
            continue
        right = []
        for length, d in zip(lengths, distances):
            z = complex(math.cos(d / radius), math.sin(d / radius))
            i, j = add(u * z), add(v * z.conjugate())
            angle = math.degrees(length / radius)
            pieces.append((a, i, angle, angular))
            right.append((j, b, angle, angular))
            a, b = i, j
        pieces.append((a, b, sweep - 2 * math.degrees(distances[-1] / radius), angular))
        pieces.extend(reversed(right))
    intervals = []
    for a, b in lines:
        reverse = (b, a) in starts
        if reverse:
            a, b = b, a
        if (a, b) in starts:
            z, v = points[a], points[b]
            i = starts[a, b]
            intervals.append((i, a) if reverse else (a, i))
            for d in distances[1:]:
                j = add(z + d * (v - z) / abs(v - z))
                intervals.append((j, i) if reverse else (i, j))
                i = j
            a = i
        intervals.append((b, a) if reverse else (a, b))
    ring = len(points)
    points.extend([complex(split), split * 1j, complex(-split), -split * 1j])
    for j in range(4):
        pieces.append((ring + j, ring + (j + 1) % 4, 90.0, angular))
    edges = []
    for a, b in intervals:
        z = points[a]
        delta = points[b] - z
        n = _straight_divisions(z, points[b], size)
        for j in range(1, n):
            i = add(z + delta * j / n)
            edges.append((a, i))
            a = i
        edges.append((a, b))
    for a, b, angle, limit in pieces:
        sweep = math.radians(angle)
        z, v = points[a], points[b]
        center = (z + v) / 2 + 0.5j * (v - z) / math.tan(sweep / 2)
        if limit is None:
            # Only relax concentric yoke arcs. Slot fillets keep their curvature.
            limit = bulk_angle if abs(center) < 1e-6 else 1.0
        n = max(math.ceil(angle / limit), math.ceil(abs(z - center) * sweep / size))
        for j in range(1, n):
            i = add(center + (z - center) * np.exp(1j * sweep * j / n))
            edges.append((a, i))
            a = i
        edges.append((a, b))
    return [[p.real, p.imag] for p in points], edges


def split_radius(gap):
    return gap.r_inner_mm + (gap.r_outer_mm - gap.r_inner_mm) * (1 if gap.rotor_layout == "outer" else 2) / 3


def require_triangle():
    try:
        import triangle
    except (ImportError, OSError) as exc:
        raise ValueError("Triangle stator meshing requires the optional triangle package. Install triangle==20250106 or select MagnetoMesh.") from exc
    return triangle


# Bulk lengths at 50 and 200 mm stator OD. These control steel and winding
# area limits independently of the tip spacing, air gap and sliding rings.
_BULK_SIZE_MM = {
    "normal": (0.25, 2.5),
    "fine": (0.1875, 1.4),
    "very_fine": (0.125, 0.48),
}


def mesh_sizes_mm(ir, density, *, refine, tooth_shoes):
    """Return the stator bulk and rotor magnet edge targets as a pair."""
    if density not in _BULK_SIZE_MM:
        return None, None
    diameter = float(ir.metadata["stator_od_mm"])
    if diameter <= 50.0:
        return None, None
    small, large = _BULK_SIZE_MM[density]
    edge = None
    if density == "fine":
        edge = max(100.0, diameter) / 500
    elif density == "very_fine":
        # For plain teeth the existing Very Fine rotor profile gave better
        # cogging convergence. Only move bulk cells to the rotor for shoes.
        if tooth_shoes:
            edge = max(100.0, diameter) / 1000
            large = 0.62 if refine else 0.68
        elif not refine:
            large = 0.54
    return small + (large - small) / 150.0 * (diameter - 50.0), edge


def stator_mesh(ir, density, refine, *, bulk_size=None):
    triangle = require_triangle()
    gap = ir.airgap_spec
    inner, outer = gap.r_inner_mm, gap.r_outer_mm
    split = split_radius(gap)
    scale = {"coarse": 1.5, "normal": 1.0, "fine": 0.75, "very_fine": 0.5}[density]
    # Scale bulk cells on large machines while keeping the local tip resolution.
    diameter = max(abs(_point(s.start)) for r in ir.regions if r.kind == "StatorYoke" for loop in r.loops for s in loop.segments) * 2
    size = 0.25 * scale * max(1.0, diameter / 100)
    tip = 0.02 * scale * (0.5 if refine else 1.0)
    angular = 0.25 * scale
    gap_size = (outer - inner) * scale / 4
    coarse = density == "coarse"
    if bulk_size is None:
        bulk_size, _ = mesh_sizes_mm(ir, density, refine=refine, tooth_shoes=False)
    min_angle = 30
    if coarse:
        # Use a diameter-scaled bulk target for previews. Keep the first
        # tooth-tip intervals and let cells grow faster away from the mouth.
        size = max(size, diameter * 0.02)
        angular *= 2
        gap_size *= 2
        min_angle = 22
    elif bulk_size is not None:
        size = bulk_size
        if density == "normal":
            min_angle = 26
    vertices, segments = _graded_boundary(ir, split, size, angular, tip, bulk_angle=2.0 if coarse else 1.0)
    # Guard the native triangulator against coincident constraint vertices,
    # including legacy unsnapped geometry passed directly to this function.
    if len(np.unique(np.round(vertices, 9), axis=0)) != len(vertices):
        raise ValueError("Triangle stator has overlapping boundary points. Check slot and shoe dimensions.")
    regions = []
    labels = []
    for region in ir.regions:
        if region.motion_group == "stationary":
            labels.append(region.region_id)
            regions.append([*_label(region), len(labels), math.pi * size**2 / 4])
    air = next(r for r in ir.regions if r.kind == "Airgap")
    labels.append(air.region_id)
    regions.append([(gap.r_stator_mm + split) / 2, 0.0, len(labels), math.pi * gap_size**2 / 4])
    # Triangle may bisect a chord. Mark the interface segments so any added
    # vertices are projected back onto the exact circle before band assembly.
    on_ring = np.abs(np.linalg.norm(vertices, axis=1) - split) < 1e-7
    markers = 1 + on_ring[np.asarray(segments)].all(axis=1).astype(np.int32)
    data = dict(vertices=vertices, segments=segments, segment_markers=markers, holes=[[0.0, 0.0]], regions=regions)
    # A lower minimum angle avoids propagating fine tip cells into the bulk.
    mesh = triangle.triangulate(data, f"pq{min_angle}aAQ")
    ring = np.unique(mesh["segments"][mesh["segment_markers"].ravel() == 2])
    new = ring[ring >= len(vertices)]
    xy = mesh["vertices"]
    xy[new] *= split / np.linalg.norm(xy[new], axis=1, keepdims=True)
    indices = mesh["triangle_attributes"].ravel().astype(int) - 1
    if set(indices) != set(range(len(labels))):
        raise ValueError("Triangle could not assign every stator and stationary air region.")
    return mesh["vertices"], mesh["triangles"], np.asarray(labels, dtype=object)[indices], split


def replace_stator(nodes_mm, triangles, element_region_ids, ir, density, refine, *, bulk_size):
    """Keep the rotating surfaces and connect the two meshes for sliding setup."""
    sx, st, si, split = stator_mesh(ir, density, refine, bulk_size=bulk_size)
    rotating = [r.region_id for r in ir.regions if r.motion_group == "rotor"]
    ids = np.asarray(element_region_ids)
    keep = np.isin(ids, rotating)
    used, inverse = np.unique(np.asarray(triangles)[keep].ravel(), return_inverse=True)
    rx = np.asarray(nodes_mm)[used]
    nodes = np.vstack((rx, sx))
    rotor = np.flatnonzero(abs(np.linalg.norm(rx, axis=1) - ir.airgap_spec.r_rotor_mm) < 1e-7)
    stator = len(rx) + np.flatnonzero(abs(np.linalg.norm(sx, axis=1) - split) < 1e-7)
    if ir.airgap_spec.rotor_layout == "outer":
        rotor, stator = stator, rotor
    # These temporary faces are replaced by the sliding band before solving.
    band = annular_strip(nodes, rotor, stator)
    tri = np.vstack((inverse.reshape(-1, 3), st + len(rx), band))
    gap_id = next(r.region_id for r in ir.regions if r.kind == "Airgap")
    names = np.concatenate((ids[keep], si, np.full(len(band), gap_id)))
    if set(names) != set(ids):
        raise ValueError("Triangle stator changed the material region set.")
    edges = np.sort(np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    keys, count = np.unique(edges[:, 0].astype(np.int64) * len(nodes) + edges[:, 1], return_counts=True)
    boundary = np.unique(np.column_stack(np.divmod(keys[count == 1], len(nodes))))
    return nodes.tolist(), tri.tolist(), names.tolist(), boundary.tolist()
