"""Internal full-machine rotor motion with fixed material meshes (#306).

The rotor (including magnets and shaft) moves rigidly, the stator stays fixed,
and only the circular air-gap annulus is triangulated again. The rotor may be
inside the gap or, for an outer-rotor machine, outside it. Every interface
node is shared with the original material cells: there are no penalty ties,
field interpolation, or changes to the loss kernel. Used by the rotor-loss stage and full-circle bread-loaf solves.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math

import numpy as np

from backend.geometry_drawer import compute_3phase_slot_ampere_turns_for_rotor_elec
from backend.gmsh_mesh_rotation import rebake_solve_mesh_artifact_currents
from backend.topology_provenance import SLIDING_AIRGAP, build_topology_provenance

METHOD = "fixed_material_conforming_airgap/v1"


def annular_strip(nodes, inner, outer):
    """A conforming, CCW zipper between two complete, concentric polygon rings.

    Advance the next angular vertex on either ring. Each boundary edge is used
    once and the closing radial edge twice. Coincident angles choose the same
    diagonal to roundoff; angular rounding only orders nodes, never moves them.
    """
    xy = np.asarray(nodes)
    rings = []
    angles = []
    for indices in (inner, outer):
        indices = np.asarray(indices, dtype=int)
        a = np.mod(np.arctan2(xy[indices, 1], xy[indices, 0]), 2*math.pi)
        a[np.abs(a-2*math.pi) < 1e-12] = 0.0
        a = np.round(a, 12)
        order = np.argsort(a)
        a, indices = a[order], indices[order]
        if len(a) < 3 or np.any(np.diff(a) <= 0):
            raise ValueError("air-gap rings need distinct angular vertices")
        rings.append(np.r_[indices[-1], indices])
        angles.append(np.r_[a[-1]-2*math.pi, a])
    a, b = rings
    aa, ab = angles
    i = j = 0
    triangles = []
    while i < len(a)-1 or j < len(b)-1:
        if i < len(a)-1 and (j == len(b)-1 or aa[i+1] <= ab[j+1]):
            triangles.append((a[i], b[j], a[i+1]))
            i += 1
        else:
            triangles.append((a[i], b[j], b[j+1]))
            j += 1
    return np.asarray(triangles, dtype=int)


def triangle_metrics(nodes, triangles):
    corners = np.asarray(nodes)[np.asarray(triangles)]
    u, v = corners[:, 1]-corners[:, 0], corners[:, 2]-corners[:, 0]
    area2 = u[:, 0]*v[:, 1]-u[:, 1]*v[:, 0]
    edge_sq = np.sum(u*u, axis=1)+np.sum(v*v, axis=1)+np.sum((u-v)**2, axis=1)
    return area2/2, 2*math.sqrt(3)*area2/edge_sq


def euler_characteristic(node_count, triangles):
    """Nodes - edges + faces: 1 for a filled disk, 0 for a ring with one hole."""
    triangles = np.asarray(triangles)
    edges = np.unique(np.sort(np.concatenate((triangles[:, :2], triangles[:, 1:], triangles[:, [2, 0]])), axis=1), axis=0)
    return int(node_count)-len(edges)+len(triangles)


def validate_conforming_disk(nodes, triangles, boundary_nodes, *, holes=0):
    """All faces positive, all internal edges shared, one region with no orphans.

    ``holes`` is the number of unmeshed openings inside the region: none for a
    filled disk, one for an outer-rotor mesh whose stator bore is left open.
    """
    triangles = np.asarray(triangles)
    if not np.array_equal(np.unique(triangles), np.arange(len(nodes))):
        raise ValueError("motion mesh has orphan or invalid nodes")
    area, quality = triangle_metrics(nodes, triangles)
    if not np.isfinite(area).all() or np.min(area) <= 0 or np.min(quality) < 0.01:
        raise ValueError("motion mesh has inverted, degenerate or poor-quality cells")
    edges = np.sort(np.concatenate((triangles[:, :2], triangles[:, 1:], triangles[:, [2, 0]])), axis=1).astype(np.int64)
    # One integer key per edge: a 1-D unique is far faster than unique(axis=0) on pairs.
    keys, counts = np.unique(edges[:, 0]*len(nodes)+edges[:, 1], return_counts=True)
    edges = np.column_stack(np.divmod(keys, len(nodes)))
    if np.max(counts) > 2 or set(np.unique(edges[counts == 1])) != set(boundary_nodes):
        raise ValueError("motion mesh has a nonconforming edge or an internal crack")
    if len(nodes)-len(edges)+len(triangles) != 1-holes:
        raise ValueError("motion mesh is not a single filled disk" if not holes
                         else "motion mesh is not a single ring around its opening")
    return {"minimum_quality": float(np.min(quality)), "area_mm2": float(np.sum(area)),
            "boundary_edges": int(np.sum(counts == 1))}


class FixedMaterialRotorMesh:
    """Reusable geometry template; every pose still requires a fresh field solve.

    Full-circle inner-rotor SPM or IPM, or outer-rotor SPM, with one circular
    sliding gap. Unsupported geometry fails explicitly. The default mesher path
    is unchanged.
    """

    def __init__(self, artifact, *, angular_divisions=1536, radial_layers=4, stator_air_radius_mm=None):
        if (isinstance(angular_divisions, bool) or not isinstance(angular_divisions, int) or angular_divisions < 32
                or isinstance(radial_layers, bool) or not isinstance(radial_layers, int) or radial_layers < 2):
            raise ValueError("air-gap motion needs at least 32 angular divisions and two radial layers")
        self.base = copy.deepcopy(artifact)
        self.geometry = self.base["topology_provenance"]["geometry"]
        mesh = self.base["mesh"]
        info = mesh["info"]
        contract = self.base["physics_contract"]
        layout = info.get("rotor_layout", "inner")
        if (mesh["length_units"] != "mm" or info["total_span_deg"] != 360 or mesh.get("sector_edge_pairs")
                or info.get("sector") or layout not in {"inner", "outer"}
                or contract["topology_hint"] not in ({"SPM"} if layout == "outer" else {"SPM", "IPM"})):
            raise ValueError("fixed material motion currently requires a full-circle inner PM or outer SPM mesh")
        # The rotor is the material inside the gap, or outside it for an outer rotor.
        self.outer_rotor = layout == "outer"
        self.base_angle = float(self.base["rotor_angle_mech_deg"])
        self.ri, self.ro = info["airgap_inner_radius_mm"], info["airgap_outer_radius_mm"]
        if not math.isfinite(self.base_angle) or not 0 < self.ri < self.ro:
            raise ValueError("invalid circular air-gap geometry or reference pose")
        if (contract["motion"].get("rotor_state") != "baked_in_mesh"
                or contract["motion"].get("rotor_angle_mech_deg") != self.base_angle):
            raise ValueError("motion template has stale or missing baked rotor state")
        entries = {r["id"]: r for r in contract["regions"]}
        gaps = [r["id"] for r in entries.values() if r["motion_group"] == "sliding_airgap"]
        if len(gaps) != 1 or entries[gaps[0]]["kind"] != "Airgap":
            raise ValueError("fixed material motion requires exactly one circular air-gap region")
        self.gap_id = gaps[0]
        ids = np.asarray(self.base["element_region_ids"])
        source_nodes, source_triangles = np.asarray(mesh["nodes"]), np.asarray(mesh["triangles"], dtype=int)
        removed = ids == self.gap_id
        self.stator_air_radius_mm = stator_air_radius_mm
        if stator_air_radius_mm is not None:
            # Keep the mesher's air cells between the stator and this circle. They stay
            # fixed with the stator, and the rebuilt strip ends on the circle instead.
            if not self.ri < stator_air_radius_mm < self.ro or len(ids) != len(source_triangles):
                raise ValueError("the stator air layer must end inside the circular gap")
            centroid = np.hypot(*source_nodes[source_triangles].mean(axis=1).T)
            removed &= centroid > stator_air_radius_mm if self.outer_rotor else centroid < stator_air_radius_mm
            if self.outer_rotor:
                self.ri = stator_air_radius_mm
            else:
                self.ro = stator_air_radius_mm
        self.keep = np.flatnonzero(~removed)
        if len(ids) != len(source_triangles) or not len(self.keep) or len(self.keep) == len(ids):
            raise ValueError("motion template has missing element regions or air-gap cells")
        moving = np.array([entries[r]["motion_group"] == "rotor" for r in ids[self.keep]])
        moving_nodes = np.unique(source_triangles[self.keep[moving]])
        fixed_nodes = np.unique(source_triangles[self.keep[~moving]])
        if len(np.intersect1d(moving_nodes, fixed_nodes)):
            raise ValueError("rotor and stator material meshes intersect across the air gap")
        radius = np.hypot(source_nodes[:, 0], source_nodes[:, 1])
        inside, outside = (fixed_nodes, moving_nodes) if self.outer_rotor else (moving_nodes, fixed_nodes)
        if (np.max(radius[inside]) > self.ri+1e-7 or np.min(radius[outside]) < self.ro-1e-7):
            raise ValueError("material regions do not bound the declared circular gap")
        # An inner-rotor mesh is a filled disk. An outer-rotor mesh may leave the stator bore open.
        self.holes = 1-euler_characteristic(len(np.unique(source_triangles)), source_triangles)
        if self.holes not in ((0, 1) if self.outer_rotor else (0,)):
            raise ValueError("motion template is not a filled disk or a single ring around the stator bore")
        used = np.union1d(moving_nodes, fixed_nodes)
        remap = np.full(len(source_nodes), -1, dtype=int)
        remap[used] = np.arange(len(used))
        self.nodes = source_nodes[used].copy()
        self.triangles = remap[source_triangles[self.keep]]
        self.moving_nodes = remap[moving_nodes]
        self.boundary_nodes = remap[np.asarray(mesh["boundary_nodes"], dtype=int)].tolist()
        if min(self.boundary_nodes) < 0:
            raise ValueError("outer boundary intersects the removed air gap")
        self.inner = remap[inside[np.abs(radius[inside]-self.ri) < 1e-7]]
        self.outer = remap[outside[np.abs(radius[outside]-self.ro) < 1e-7]]
        self.angular_divisions, self.radial_layers = angular_divisions, radial_layers
        self.template_sha256 = hashlib.sha256(json.dumps(artifact, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        # Interface ring edges must be complete material boundaries, rather
        # than merely a set of nearby nodes that would leave hanging nodes.
        edges = np.sort(np.concatenate((self.triangles[:, :2], self.triangles[:, 1:], self.triangles[:, [2, 0]])), axis=1)
        edges, counts = np.unique(edges, axis=0, return_counts=True)
        boundary = {tuple(e) for e in edges[counts == 1]}
        for ring in (self.inner, self.outer):
            angles = np.arctan2(self.nodes[ring, 1], self.nodes[ring, 0])
            ring = ring[np.argsort(angles)]
            if len(ring) < 3 or any(tuple(sorted((a, b))) not in boundary for a, b in zip(ring, np.roll(ring, -1))):
                raise ValueError("air-gap material interface is not a complete polygon ring")

    method = METHOD

    def _pose(self, delta):
        c, s = math.cos(delta), math.sin(delta)
        rotation = np.array([[c, -s], [s, c]])
        nodes = self.nodes.copy()
        nodes[self.moving_nodes] = nodes[self.moving_nodes] @ rotation.T
        rings = [self.inner]
        chunks = [nodes]
        offset = len(nodes)
        angles = 2*math.pi*np.arange(self.angular_divisions)/self.angular_divisions
        for layer in range(1, self.radial_layers):
            radius = self.ri+(self.ro-self.ri)*layer/self.radial_layers
            # The band layers on the rotor's side of the gap turn with it.
            with_rotor = 2*layer >= self.radial_layers if self.outer_rotor else 2*layer <= self.radial_layers
            a = angles+(delta if with_rotor else 0.0)
            chunks.append(radius*np.column_stack((np.cos(a), np.sin(a))))
            rings.append(np.arange(offset, offset+self.angular_divisions))
            offset += self.angular_divisions
        rings.append(self.outer)
        nodes = np.concatenate(chunks)
        band = np.concatenate([annular_strip(nodes, inner, outer) for inner, outer in zip(rings, rings[1:])])
        return nodes, band

    def at_angle(self, config, mechanical_angle_deg):
        if not math.isfinite(mechanical_angle_deg):
            raise ValueError("motion needs a finite unwrapped mechanical angle")
        if (build_topology_provenance(config)["geometry"] != self.geometry
                or getattr(config.solve_params, "symmetry", "full") != "full"):
            raise ValueError("motion template geometry or full-machine request differs")
        delta = math.radians(math.remainder(mechanical_angle_deg-self.base_angle, 360))
        nodes, band = self._pose(delta)
        triangles = np.concatenate((self.triangles, band))
        qa = validate_conforming_disk(nodes, triangles, self.boundary_nodes, holes=self.holes)
        # Copy only the containers this pose changes; the large lists are replaced below. The
        # current rebake at the end returns an independent deep copy, so no caller ever shares
        # the template. A full deep copy here took 1.5 s of every 1.8 s pose.
        base, base_contract = self.base, self.base["physics_contract"]
        result = dict(base)
        mesh = result["mesh"] = dict(base["mesh"])
        mesh["info"] = copy.deepcopy(base["mesh"]["info"])
        contract = result["physics_contract"] = dict(base_contract)
        contract["motion"] = dict(base_contract["motion"])
        contract["regions"] = [dict(entry) for entry in base_contract["regions"]]
        contract["provenance"] = dict(base_contract["provenance"])
        mesh.update(nodes=nodes.tolist(), triangles=triangles.tolist(), boundary_nodes=self.boundary_nodes.copy())
        mesh["regions"] = [mesh["regions"][i] for i in self.keep]+["Airgap"]*len(band)
        for name, fill in (("element_region_ids", self.gap_id), ("element_magnetization", None),
                           ("element_current_density_a_per_m2", None)):
            result[name] = [result[name][i] for i in self.keep]+[fill]*len(band)
        result["element_magnetization"] = [None if a is None else (a+math.degrees(delta)) % 360
                                           for a in result["element_magnetization"]]
        result["rotor_angle_mech_deg"] = mechanical_angle_deg
        contract["motion"]["rotor_angle_mech_deg"] = mechanical_angle_deg
        for entry in contract["regions"]:
            if entry.get("magnetization_angle_deg") is not None:
                entry["magnetization_angle_deg"] = (entry["magnetization_angle_deg"]+math.degrees(delta)) % 360
        provenance = contract["provenance"]
        for name, values in list(provenance.items()):
            if name.startswith("element_") and isinstance(values, list):
                fill = {"element_region_sources": "conforming_airgap_band",
                        "element_material_sources": "geometry_ir"}.get(name, "none")
                provenance[name] = [values[i] for i in self.keep]+[fill]*len(band)
        motion = {"method": self.method, "template_sha256": self.template_sha256,
                  "stator_air_radius_mm": self.stator_air_radius_mm,
                  "angular_divisions": self.angular_divisions, "radial_layers": self.radial_layers,
                  "fixed_material_cells": len(self.keep), "airgap_cells": len(band), "qa": qa}
        provenance["material_motion_mesh"] = motion
        mesh["info"].update(num_nodes=len(nodes), num_triangles=len(triangles), material_motion_mesh=motion)
        return rebake_solve_mesh_artifact_currents(
            result, phase_ampere_turns=lambda elec: compute_3phase_slot_ampere_turns_for_rotor_elec(config, elec),
            current_angle_elec_deg_for_mech=lambda mech: mech*config.rotor.pole_count/2,
        )


def _radial_strip(xy, inner, outer):
    """Join two concentric polygons by merging their edge normal angles.

    For each directed chord choose the vertex on the opposite ring
    closest to its normal. Advancing by vertex angle instead biases the
    diagonals when one side is finer. Resolve simultaneous events inner
    first, including at the wrap, so each radial edge has two neighbours.
    """
    def ordered(ring):
        a = np.arctan2(xy[ring, 1], xy[ring, 0])
        order = np.argsort(a)
        a = a[order]
        normals = 0.5 * (a + np.r_[a[1:], a[0] + math.tau])
        # Compare on a common cyclic grid without rounding coordinates.
        ticks = np.rint(normals * (10**12 / math.tau)).astype(np.int64) % 10**12
        index = np.argsort(ticks)
        return ring[order[index]], ticks[index]

    def opposite(vertices, normals, target, side):
        pos = np.searchsorted(normals, target, side=side)
        return vertices[pos % len(vertices)]

    i, ai = ordered(inner)
    o, ao = ordered(outer)
    return np.vstack([
        np.column_stack((i, opposite(o, ao, ai, "left"), np.roll(i, -1))),
        np.column_stack((opposite(i, ai, ao, "right"), o, np.roll(o, -1))),
    ])


def _ring_sizes(density, slots, poles):
    # Each side repeats at its own physical pitch. Different node counts
    # distribute diagonal changes around the circumference. Limit coincident
    # nodes, which otherwise flip at once and produce a spurious torque pulse.
    target = {"gmsh_coarse": 1152, "gmsh_normal": 2304, "gmsh_fine": 3456,
              "gmsh_very_fine": 4608}[density]
    stator = math.ceil(target / slots) * slots
    rotor = max(1, round(0.87 * target / poles)) * poles
    return stator, min(
        (rotor + k * poles for k in range(-3, 4) if 0 < rotor + k * poles != stator),
        key=lambda n: (math.gcd(n, stator), abs(n - rotor)),
    )


class SlidingAirgapMesh(FixedMaterialRotorMesh):
    """Two rigid submeshes joined by a single conforming triangular strip.

    Only the strip between the two central rings changes connectivity.
    Even the transitions to nonuniform material edges remain fixed as
    rotor vertices cross the angular origin.
    """

    method = SLIDING_AIRGAP

    def __init__(self, artifact, *, slots, poles, stator_air_radius_mm=None):
        info = artifact["mesh"]["info"]
        ns, nr = _ring_sizes(info["mesh_density"], slots, poles)
        ri, ro = info["airgap_inner_radius_mm"], info["airgap_outer_radius_mm"]
        if stator_air_radius_mm is not None:
            # The strip covers only the rotor's side of the split.
            ri, ro = (stator_air_radius_mm, ro) if info.get("rotor_layout", "inner") == "outer" else (ri, stator_air_radius_mm)
        width = ro - ri
        pitch = math.tau * ro / ns
        # A coarse Triangle preview needs one fixed strip per side plus the
        # moving seam. Keep both ring pitches and add rows for wider gaps.
        coarse_triangle = info.get("mesh_source_detail") == "triangle_stator_gmsh_rotor" and info["mesh_density"] == "gmsh_coarse"
        layers = max(3 if coarse_triangle else 5, min(11, 2 * round(width / (3 * pitch)) + 1))
        super().__init__(artifact, angular_divisions=ns, radial_layers=layers, stator_air_radius_mm=stator_air_radius_mm)
        mid = layers // 2
        chunks, rings = [self.nodes], [self.inner]
        offset = len(self.nodes)
        for j in range(1, layers):
            with_rotor = (j > mid) == self.outer_rotor
            n = nr if with_rotor else ns
            radius = self.ri + width * j / layers
            # Stagger successive rows by half a pitch to avoid a common
            # diagonal around entire annuli of right triangles.
            a = math.tau * (np.arange(n) + 0.5 * (j % 2)) / n
            chunks.append(radius * np.column_stack((np.cos(a), np.sin(a))))
            rings.append(np.arange(offset, offset + n))
            offset += n
        rings.append(self.outer)
        self.nodes = np.concatenate(chunks)
        rotating = rings[mid + 1:-1] if self.outer_rotor else rings[1:mid + 1]
        self.moving_nodes = np.concatenate([self.moving_nodes, *rotating])
        self.fixed_strips = np.concatenate([
            _radial_strip(self.nodes, rings[i], rings[i + 1]) for i in range(layers) if i != mid
        ])
        self.sliding_rings = rings[mid], rings[mid + 1]
        self.rotor_divisions = nr

    def _pose(self, delta):
        c, s = math.cos(delta), math.sin(delta)
        nodes = self.nodes.copy()
        nodes[self.moving_nodes] = nodes[self.moving_nodes] @ np.array([[c, s], [-s, c]])
        seam = _radial_strip(nodes, *self.sliding_rings)
        return nodes, np.concatenate((self.fixed_strips, seam))

    def at_angle(self, config, mechanical_angle_deg):
        artifact = super().at_angle(config, mechanical_angle_deg)
        for record in (artifact["mesh"]["info"], artifact["physics_contract"]["provenance"]):
            record["material_motion_mesh"].update(
                rotor_divisions=self.rotor_divisions, stator_divisions=self.angular_divisions,
                sliding_cells=self.rotor_divisions + self.angular_divisions,
            )
        return artifact
