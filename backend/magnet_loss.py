"""Eddy-current loss in the magnets from their vector potential over one mechanical turn.

In the rotor's own axes a magnet stands still and the vector potential A in it changes as
the rotor passes the teeth. That drives a current along the stack,

    J = sigma * (C - dA/dt),

where C is one number per insulated piece and makes the piece's net current zero: a piece
has nothing to return its current through but itself. The loss is the integral of J^2/sigma.

A is linear over each mesh triangle, and the triangles are cut where the pieces meet, so the
integrals are exact for the solved field. Harmonics are taken over the whole turn.

What it leaves out: the field of the eddy currents themselves, which weakens the field that
drives them. The loss then reads high, more so for a field that is even across a wide piece
than for the narrow ripple of the slots. ``_own_field_share`` estimates by how much.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from backend.models import MotorConfig
from backend.models.magnet_eddy import MagnetEddyLoss
from backend.rotor_iron_loss import RotorSamplingPlan, _to_rotor

MU0 = 4e-7 * math.pi
# The eddy current runs along the stack, so across the magnetization. Arnold prints 150 along it and 130 across it for every grade.
_NDFEB_SOURCE = "Arnold Magnetic Technologies, Neodymium Iron Boron Magnet Catalog (2021), N42, Rev. 210607: 130 µΩ·cm across the magnetization"
_FERRITE_SOURCE = "Dexter Magnetic Technologies, Ceramic magnets (2010): above 10^10 µΩ·cm"
_ENTERED_SOURCE = "Entered in the design"
# How far the potential may be from its start after a full turn, as a share of its largest change.
_CLOSURE_SHARE = 1e-2
_WORTH_SAYING_PCT = 5.0
# Waves across a piece that the eddy currents' own field is worked out for. It hardly touches the narrower ones.
_WAVES = np.arange(1, 13)
STATUS_REASON = (
    "Eddy-current loss from the field of one full turn, with no net current in any magnet piece. The eddy currents' own field "
    "is left out, which reads high for wide magnets at high speed. Not yet compared with a reference."
)
_ODD = np.arange(1, 200, 2)


def plate_length_factor(width: float, length: float) -> float:
    """Loss of a flat piece of this width and length over that of the same piece in an endless magnet.

    The exact solution for a thin plate in an even alternating field: its currents turn around at the
    ends, so a short piece loses less. The usual shortcut l^2 / (l^2 + w^2) reads 19% high for a square.
    """

    if not (width > 0 and length > 0):
        raise ValueError("a magnet piece needs a width and a length")
    if length < width:
        # The same plate from its other side. The series would need ever more terms for a piece shorter than it is wide.
        return (length / width) ** 2 * plate_length_factor(length, width)
    series = np.sum(np.tanh(_ODD * math.pi * length / (2.0 * width)) / _ODD.astype(float) ** 5)
    return float(1.0 - 192.0 / math.pi**5 * (width / length) * series)


def skin_depth_m(resistivity_ohm_m: float, frequency_hz: float, relative_permeability: float = 1.05) -> float:
    return math.sqrt(resistivity_ohm_m / (math.pi * frequency_hz * MU0 * relative_permeability))


def _own_field_share(width_m: float, skin_depth: float) -> np.ndarray:
    """The share of its loss that each wave of A across a piece loses to the eddy currents' own field, an estimate.

    The currents' own flux crosses the magnet from iron to iron, so their own part of A follows A_own'' = 2i A / d^2,
    with d the skin depth. A wave k = n pi / w then keeps 1 / (1 + (2 / (d k)^2)^2) of its loss, and an even field
    gives the exact slab. That is the strongest case: an air gap in the way of that flux makes the effect smaller, so the
    result says "up to" and the loss is never divided by this share.
    """

    pull = (2.0 * (width_m / (skin_depth * math.pi * _WAVES)) ** 2) ** 2
    return pull / (1.0 + pull)


@dataclass(frozen=True)
class MagnetPieces:
    """Mesh triangles cut along the piece boundaries: small triangles that each lie in one piece."""

    triangle: np.ndarray  # (cells,) index of the mesh triangle each cell came from
    weights: np.ndarray  # (cells, 3, 3) share of each triangle corner at each cell corner
    area_m2: np.ndarray  # (cells,)
    piece: np.ndarray  # (cells,) 0 .. count - 1
    position: np.ndarray  # (cells,) middle of the cell across its piece, 0 .. 1
    width_m: float  # of one piece
    count: int


def _split(polygon: np.ndarray, side: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The two parts of a convex polygon on either side of a line, given its corners' signed distances."""

    parts: tuple[list[np.ndarray], list[np.ndarray]] = ([], [])
    for index in range(len(polygon)):
        here, there = side[index], side[(index + 1) % len(polygon)]
        if here <= 0:
            parts[0].append(polygon[index])
        if here >= 0:
            parts[1].append(polygon[index])
        if here * there < 0:
            crossing = polygon[index] + (polygon[(index + 1) % len(polygon)] - polygon[index]) * here / (here - there)
            parts[0].append(crossing)
            parts[1].append(crossing)
    return np.asarray(parts[0]), np.asarray(parts[1])


def cut_magnet(
    corners_mm: np.ndarray, *, segments: int, center_angle_rad: float, half_angle_rad: float | None = None,
    half_width_mm: float | None = None,
) -> MagnetPieces:
    """Cut one magnet into equal pieces across its width.

    An arc magnet (``half_angle_rad``) is cut along radii at equal angles; a flat one (``half_width_mm``) by planes
    at equal distances, square to its width. ``corners_mm`` is (triangles, 3, 2) about the shaft's centre.
    """

    corners = np.asarray(corners_mm, dtype=float)
    if corners.ndim != 3 or corners.shape[1:] != (3, 2) or not len(corners) or not np.isfinite(corners).all():
        raise ValueError("a magnet needs finite triangle corners")
    if segments < 1 or (half_angle_rad is None) == (half_width_mm is None):
        raise ValueError("a magnet is cut into at least one piece, by angle or by width")
    fractions = 2.0 * np.arange(1, segments) / segments - 1.0
    cosine, sine = math.cos(center_angle_rad), math.sin(center_angle_rad)
    along = corners[..., 0] * cosine + corners[..., 1] * sine
    across = corners[..., 1] * cosine - corners[..., 0] * sine
    if half_angle_rad is not None:
        # The distance to the radius at angle t from the magnet's middle, positive beyond it.
        distances = [across * math.cos(t) - along * math.sin(t) for t in fractions * half_angle_rad]
    else:
        distances = [across - position for position in fractions * float(half_width_mm)]

    whole = np.eye(3)
    sides = np.array(distances).reshape(len(distances), len(corners), 3)
    crossing = np.any((sides.min(axis=2) < -1e-9) & (sides.max(axis=2) > 1e-9), axis=0)
    # Most triangles lie in one piece: it is the number of cuts they are past.
    kept = np.flatnonzero(~crossing)
    triangle, weights = kept.tolist(), [whole] * len(kept)
    piece = np.sum(sides.mean(axis=2) > 0, axis=0)[kept].tolist()
    for index in np.flatnonzero(crossing):
        rest = whole
        for number, distance in enumerate(distances):
            side = rest @ distance[index]
            side[np.abs(side) < 1e-9] = 0.0
            if np.all(side >= 0) and np.any(side > 0):
                continue
            below, rest = (rest, np.empty((0, 3))) if np.all(side <= 0) else _split(rest, side)
            for corner in range(1, len(below) - 1):
                triangle.append(index)
                weights.append(below[[0, corner, corner + 1]])
                piece.append(number)
            if not len(rest):
                break
        for corner in range(1, len(rest) - 1):
            triangle.append(index)
            weights.append(rest[[0, corner, corner + 1]])
            piece.append(segments - 1)
    triangle, weights = np.asarray(triangle), np.asarray(weights)
    points = weights @ corners[triangle]
    u, v = points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]
    area = 0.5 * np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) * 1e-6
    piece = np.asarray(piece)
    middle = np.einsum("cij,cj->ci", weights, across[triangle]).mean(axis=1)
    if half_angle_rad is not None:
        reach = np.hypot(along, across)
        middle = np.arctan2(middle, np.einsum("cij,cj->ci", weights, along[triangle]).mean(axis=1)) / half_angle_rad
        width = half_angle_rad * (reach.max() + reach.min())
    else:
        middle, width = middle / float(half_width_mm), 2.0 * float(half_width_mm)
    position = np.clip((middle + 1.0) / 2.0 * segments - piece, 0.0, 1.0)
    return MagnetPieces(triangle=triangle, weights=weights, area_m2=area, piece=piece, position=position,
                        width_m=width / segments * 1e-3, count=segments)


@dataclass(frozen=True)
class MagnetLossEstimate:
    """Loss of each piece of one magnet, before the correction for its length."""

    loss_w: np.ndarray  # (pieces,)
    by_order_w: np.ndarray  # (orders,) of the mechanical turn, from 1
    own_field_ratio_by_order: np.ndarray  # (orders,) loss with the eddy currents' own field over this loss, an estimate
    net_current_share: float  # largest net current of a piece over the current that flows in it
    own_field_ratio: float  # the same for the whole loss

    @property
    def total_w(self) -> float:
        return float(self.loss_w.sum())


def magnet_eddy_loss(
    potential_wb_per_m: np.ndarray, triangles: np.ndarray, pieces: MagnetPieces, *, mechanical_frequency_hz: float,
    resistivity_ohm_m: float, length_m: float, highest_order: int | None = None,
) -> MagnetLossEstimate:
    """Loss of one magnet from A at the mesh nodes, (positions, nodes), at equal steps over one turn."""

    potential, triangles = np.asarray(potential_wb_per_m, dtype=float), np.asarray(triangles, dtype=int)
    if potential.ndim != 2 or len(potential) < 8 or not np.isfinite(potential).all():
        raise ValueError("a magnet's loss needs finite potentials at eight or more positions")
    if len(triangles) <= int(pieces.triangle.max()) or potential.shape[1] <= int(triangles.max()):
        raise ValueError("the potentials do not match the magnet's triangles")
    if mechanical_frequency_hz < 0 or not (resistivity_ohm_m > 0 and length_m > 0):
        raise ValueError("a magnet's loss needs a speed, a resistivity and a length")
    count = len(potential)
    orders = np.arange(1, (count - 1) // 2 + 1)
    if highest_order is not None:
        orders = orders[:highest_order]
    peaks = 2.0 * np.fft.rfft(potential, axis=0)[orders] / count
    area = pieces.area_m2
    piece_area = np.bincount(pieces.piece, weights=area, minlength=pieces.count)
    if np.any(piece_area <= 0):
        raise ValueError("a magnet piece holds no mesh")

    waves = [(cells := np.flatnonzero(pieces.piece == index), np.cos(math.pi * np.outer(_WAVES, pieces.position[cells])) * area[cells]
              * math.sqrt(2.0 / piece_area[index]))
             for index in range(pieces.count)]
    loss, by_order, own_field, worst = np.zeros(pieces.count), np.zeros(len(orders)), np.ones(len(orders)), 0.0
    for index, order in enumerate(orders):
        values = np.einsum("cij,cj->ci", pieces.weights, peaks[index][triangles[pieces.triangle]])
        cell_mean = values.mean(axis=1)
        mean = np.zeros(pieces.count, dtype=complex)
        np.add.at(mean, pieces.piece, cell_mean * area)
        values = values - (mean / piece_area)[pieces.piece][:, None]
        # The exact integral of |v|^2 over a triangle for v linear in it.
        squared = area / 12.0 * (np.sum(np.abs(values) ** 2, axis=1) + np.abs(values.sum(axis=1)) ** 2)
        omega = 2.0 * math.pi * mechanical_frequency_hz * order
        per_piece = np.bincount(pieces.piece, weights=squared, minlength=pieces.count) * omega**2 * length_m / (2.0 * resistivity_ohm_m)
        loss += per_piece
        by_order[index] = per_piece.sum()
        if by_order[index] > 0:
            power = sum(np.abs(cosines @ values[cells].mean(axis=1)) ** 2 for cells, cosines in waves)
            share = power @ _own_field_share(pieces.width_m, skin_depth_m(resistivity_ohm_m, omega / (2.0 * math.pi))) / squared.sum()
            own_field[index] = 1.0 - min(float(share), 1.0)
        net = np.zeros(pieces.count, dtype=complex)
        np.add.at(net, pieces.piece, values.mean(axis=1) * area)
        flowing = np.bincount(pieces.piece, weights=np.abs(values).mean(axis=1) * area, minlength=pieces.count)
        if np.any(flowing > 0):
            worst = max(worst, float(np.max(np.abs(net[flowing > 0]) / flowing[flowing > 0])))
    total = float(by_order.sum())
    return MagnetLossEstimate(loss_w=loss, by_order_w=by_order, own_field_ratio_by_order=own_field, net_current_share=worst,
                              own_field_ratio=float(by_order @ own_field) / total if total > 0 else 1.0)


@dataclass(frozen=True)
class MagnetMesh:
    """The magnets' part of a rotor-loss mesh, in the rotor's own axes. It is the same at every position."""

    names: tuple[str, ...]
    node_index: np.ndarray  # of the magnets' nodes in the whole mesh
    nodes_mm: np.ndarray
    triangles: np.ndarray  # (triangles, 3) into nodes_mm
    magnet: np.ndarray  # (triangles,) into names
    element_index: np.ndarray  # of these triangles in the whole mesh
    element_count: int

    @classmethod
    def from_artifact(cls, artifact: Mapping[str, Any], mechanical_angle_deg: float) -> "MagnetMesh":
        """The magnets of a solve mesh whose rotor stands at this angle."""

        kinds = {region["id"]: region["kind"] for region in artifact["physics_contract"]["regions"]}
        ids = artifact["element_region_ids"]
        names = sorted({name for name in ids if kinds[name] == "Magnet"}, key=lambda name: (len(name), name))
        if not names:
            raise ValueError("the mesh has no magnets")
        number = {name: index for index, name in enumerate(names)}
        element = np.array([index for index, name in enumerate(ids) if name in number], dtype=int)
        whole = np.asarray(artifact["mesh"]["triangles"], dtype=int)
        nodes, triangles = np.unique(whole[element], return_inverse=True)
        return cls(
            names=tuple(names), node_index=nodes, nodes_mm=_to_rotor(np.asarray(artifact["mesh"]["nodes"], dtype=float)[nodes], mechanical_angle_deg),
            triangles=triangles.reshape(-1, 3), magnet=np.array([number[ids[index]] for index in element]), element_index=element,
            element_count=len(whole))

    def potential(self, report: Mapping[str, Any], mechanical_angle_deg: float) -> np.ndarray:
        """A at the magnets' nodes in one solved position, refusing a field that is on another mesh."""

        plot = report["field_plot"]
        if len(plot["triangles"]) != self.element_count or len(plot["az_nodal"]) != len(plot["nodes_mm"]):
            raise ValueError("magnet loss needs the field on the mesh that was sent to the solver")
        tagged = np.flatnonzero(np.asarray(plot["regions"]) == "magnet")
        if not np.array_equal(tagged, self.element_index):
            raise ValueError("the solver's magnets are not the mesh's magnets")
        nodes = _to_rotor(np.asarray(plot["nodes_mm"], dtype=float)[self.node_index], mechanical_angle_deg)
        if not np.allclose(nodes, self.nodes_mm, atol=1e-6, rtol=0):
            raise ValueError("the magnets moved within the rotor between two positions")
        return np.asarray(plot["az_nodal"], dtype=float)[self.node_index]


class MagnetHistory:
    """Collects the magnets' potentials while a full turn is solved, from several threads.

    A problem here never fails the rotor iron loss, which uses the same turn: it makes the magnet loss unavailable.
    """

    def __init__(self, positions_with_closure: int = 0):
        self.potentials: list[np.ndarray | None] = [None] * positions_with_closure
        self.mesh: MagnetMesh | None = None
        self.problem: str | None = None
        self._lock = threading.Lock()

    def begin(self, positions_with_closure: int) -> None:
        """Start over with this many positions, on the same mesh."""

        self.potentials = [None] * positions_with_closure

    def add(self, index: int, artifact: Any, report: Mapping[str, Any], mechanical_angle_deg: float) -> None:
        try:
            with self._lock:
                if self.mesh is None and self.problem is None:
                    self.mesh = MagnetMesh.from_artifact(artifact, mechanical_angle_deg)
            if self.mesh is not None:
                self.potentials[index] = self.mesh.potential(report, mechanical_angle_deg)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            self.problem = self.problem or f"{type(exc).__name__}: {exc}"[:300]

    def _complete(self) -> bool:
        return self.problem is None and self.mesh is not None and all(potential is not None for potential in self.potentials)

    def _returns_to_start(self) -> bool:
        turn, closing = np.asarray(self.potentials[:-1]), self.potentials[-1]
        return float(np.abs(closing - turn[0]).max()) <= max(_CLOSURE_SHARE * float(np.ptp(turn, axis=0).max()), 1e-12)

    def needs_more_of_the_turn(self) -> bool:
        """Whether every position was read and the closing one does not bring back the first.

        A field that could not be read is no reason to solve more positions: they would have the same problem.
        """

        return self._complete() and not self._returns_to_start()

    def record(self, config: MotorConfig, plan: RotorSamplingPlan) -> MagnetEddyLoss:
        if not self._complete():
            return unavailable(f"The field in the magnets could not be read. {self.problem or 'A position is missing.'}")
        if not self._returns_to_start():
            return unavailable("The field in the magnets does not return to its start after the solved turn.")
        try:
            return magnet_eddy_record(config, plan, self.mesh, np.asarray(self.potentials[:-1]))
        except ValueError as exc:
            return unavailable(f"Magnet loss could not be calculated: {str(exc)[:300]}")


def magnet_resistivity(config: MotorConfig) -> tuple[float, str]:
    """Resistivity in ohm metres and where it comes from. Makers give no change with temperature, so none is applied."""

    entered = config.materials.magnet_resistivity_uohm_m
    if entered is not None:
        return entered * 1e-6, _ENTERED_SOURCE
    if config.materials.magnet_grade == "Ferrite_Y30":
        return 1e8 * 1e-6, _FERRITE_SOURCE
    return 1.3e-6, _NDFEB_SOURCE


def unavailable(reason: str) -> MagnetEddyLoss:
    return MagnetEddyLoss(status="unavailable", status_reason=reason)


def magnet_eddy_record(
    config: MotorConfig, plan: RotorSamplingPlan, mesh: MagnetMesh, potential_wb_per_m: Sequence[np.ndarray],
) -> MagnetEddyLoss:
    """The loss of every magnet from its potentials at the plan's positions, without the closing one."""

    potential = np.asarray(potential_wb_per_m)
    if len(potential) != plan.positions or potential.shape[1:] != (len(mesh.nodes_mm),):
        raise ValueError("magnet loss needs every planned position")
    across, along = config.rotor.magnet_segments_across_width or 1, config.rotor.magnet_segments_along_stack or 1
    resistivity, source = magnet_resistivity(config)
    stack_mm = config.stator.stack_length_mm
    # Arc magnets have radial sides, so their pieces are cut by angle. Every other shape is cut square to its width.
    by_angle = config.topology == "SPM" and config.rotor.magnet_shape == "arc"
    estimates, width = [], 0.0
    for index in range(len(mesh.names)):
        triangles = mesh.triangles[mesh.magnet == index]
        corners = mesh.nodes_mm[triangles]
        center = _middle_angle(corners)
        turned = _to_rotor(corners.reshape(-1, 2), math.degrees(center))
        if by_angle:
            half = float(np.ptp(np.arctan2(turned[:, 1], turned[:, 0]))) / 2
            pieces = cut_magnet(corners, segments=across, center_angle_rad=center, half_angle_rad=half)
        else:
            pieces = cut_magnet(corners, segments=across, center_angle_rad=center, half_width_mm=float(np.ptp(turned[:, 1])) / 2)
        width = max(width, pieces.width_m * 1e3)
        own, local = np.unique(triangles, return_inverse=True)  # the harmonics of this magnet's nodes only
        estimates.append(magnet_eddy_loss(potential[:, own], local.reshape(-1, 3), pieces, mechanical_frequency_hz=plan.base_frequency_hz,
                                          resistivity_ohm_m=resistivity, length_m=stack_mm * 1e-3))
    length = stack_mm / along
    factor = plate_length_factor(width, length)
    by_order = np.sum([estimate.by_order_w for estimate in estimates], axis=0)
    main = (int(np.argmax(by_order)) + 1) * plan.parts
    size = width * 1e-3 / skin_depth_m(resistivity, main * plan.mechanical_frequency_hz)
    flat = float(sum(estimate.total_w for estimate in estimates))
    with_own_field = sum(estimate.total_w * estimate.own_field_ratio for estimate in estimates)
    too_high = 100.0 * (flat / with_own_field - 1.0) if with_own_field > 0 else 0.0
    last = float(by_order[3 * len(by_order) // 4:].sum()) / flat if flat > 0 else 0.0
    reason = STATUS_REASON
    if too_high >= _WORTH_SAYING_PCT:
        reason += f" An estimate puts it up to about {too_high:.0f}% high here."
    if 100.0 * last >= _WORTH_SAYING_PCT:
        reason += f" The highest quarter of the harmonics still carries {100.0 * last:.0f}% of the loss, so it can also miss some."
    return MagnetEddyLoss(
        status="experimental", status_reason=reason, magnet_loss_W=flat * factor, magnet_loss_2d_W=flat, length_factor=factor,
        loss_by_magnet_W=[estimate.total_w * factor for estimate in estimates], resistivity_uohm_m=resistivity * 1e6, resistivity_source=source,
        segments_across_width=across, segments_along_stack=along, piece_width_mm=width, piece_length_mm=length, speed_rpm=plan.speed_rpm,
        samples_per_mechanical_turn=plan.positions_per_turn, main_order=main,
        main_frequency_Hz=main * plan.mechanical_frequency_hz, piece_skin_depths=size,
        ignored_field_error_pct=too_high, last_harmonics_share=last,
        net_current_share=max(estimate.net_current_share for estimate in estimates))


def _middle_angle(corners_mm: np.ndarray) -> float:
    """The direction of a magnet's middle, from its area, since the mesh nodes are not evenly spread."""

    u, v = corners_mm[:, 1] - corners_mm[:, 0], corners_mm[:, 2] - corners_mm[:, 0]
    middle = np.average(corners_mm.mean(axis=1), axis=0, weights=np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]))
    return math.atan2(middle[1], middle[0])
