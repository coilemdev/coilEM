"""Torque–speed envelope and efficiency map from a flux-linkage map (#140, #141).

Every number here is read off the map by Catmull-Rom (cubic) interpolation
over its (|I|, γ) grid; nothing is extrapolated from a single operating point
or beyond the map's currents and angles. The
map's FEM torque gives the torque; its loaded λd and λq give the voltage:

    v_d = R·i_d − ω_e·λ_q,    v_q = R·i_q + ω_e·λ_d,    |v| ≤ m·V_dc / 2

with amplitude-invariant peak quantities, so |v| is the peak phase voltage.
The steady state is sinusoidal current; inverter drops, dead time and the
voltage of the iron-loss resistance are ignored.

At each speed the envelope is the largest torque over current angles, with the
current at its limit unless the voltage limit stops it lower. Along a ray of
fixed γ inside (−90°, 90°) the torque rises with the current, so the best
point on each ray is its largest feasible current, found to the voltage
boundary by interpolation. The torques are electromagnetic, as the solve
reports them; the losses follow backend/loss_breakdown.py:

    P_in = T·ω + P_copper + P_ac,    P_shaft = T·ω − P_iron − P_magnet − P_mech

with copper loss 1.5·R·I² for a peak current I, and iron loss scaled from the
map's reference speed with hysteresis ∝ f and eddy current ∝ f². The AC loss of
the winding P_ac comes from the slot field of the map's points, worked out at
each speed (backend/winding_ac_loss.py).
"""

from __future__ import annotations

import bisect
import functools
import math
from dataclasses import dataclass, field

import numpy as np

from backend.mechanical_loss import mechanical_loss_at_speed, mechanical_loss_note
from backend.models.performance import (
    DriveControl,
    DriveLimits,
    EfficiencyMap,
    FluxLinkageMap,
    TorqueSpeedCurve,
    TorqueSpeedEnvelope,
)
from backend.models.slot_field import SlotFieldHarmonics, WindingStrands
from backend.winding_ac_loss import MAX_STRAND_SKIN_DEPTHS, NO_FIELD_REASON, NO_WIRE_REASON, WindingAcGrid, winding_ac_grid
from backend.winding_ac_loss import STATUS_REASON as WINDING_AC_STATUS_REASON

_ANGLE_STEP_DEG = 0.1
_CURRENT_SAMPLES = 401
_MAP_ANGLE_STEP_DEG = 0.1
_MAP_CURRENT_SAMPLES = 201
_BOUNDARY = 1.0 - 1e-6
# From here up the map says up to how much too high its magnet loss reads. The single solve uses the same limit.
_OWN_FIELD_WORTH_SAYING_PCT = 5.0
NO_SLOT_FIELD_REASON = "This map has no slot field, which the AC winding loss needs. Maps saved before 0.8.0 have none: solve the map again."


@dataclass(frozen=True)
class MapModel:
    """The map's points as matrices over (current, angle), with cubic lookup."""

    pole_pairs: int
    currents_A: np.ndarray
    gammas_deg: np.ndarray
    torque_Nm: np.ndarray
    lambda_d_Wb: np.ndarray
    lambda_q_Wb: np.ndarray
    iron_hysteresis_W: np.ndarray
    iron_eddy_W: np.ndarray
    iron_loss_available: bool
    reference_frequency_Hz: float
    rotor_hysteresis_W: np.ndarray
    rotor_eddy_W: np.ndarray
    # Stator iron on its own: iron_hysteresis_W and iron_eddy_W also hold the rotor's when it was requested.
    stator_hysteresis_W: np.ndarray
    stator_eddy_W: np.ndarray
    rotor_loss_requested: bool
    rotor_loss_available: bool
    # Eddy-current loss of the magnets at the reference speed. It has a record on maps that also have the rotor's iron loss.
    magnet_W: np.ndarray
    magnet_loss_recorded: bool
    magnet_loss_available: bool
    # Up to how much too high the magnet loss reads at the reference speed without the eddy currents' own field. An estimate,
    # the largest of the solved points. None when no point carries one.
    magnet_own_field_pct: float | None = None
    # The field in the coil sides, squared, over (current, angle, order): None on a map without it at every point.
    winding_strands: WindingStrands | None = None
    slot_orders: np.ndarray | None = None
    slot_field_squared_t2: np.ndarray | None = None
    slot_positions: int = 0
    # The grids with their ghost nodes, kept because the speed searches look a map up hundreds of thousands of times.
    _padded_grids: dict[str, np.ndarray] = field(default_factory=dict, init=False, repr=False, compare=False)

    @classmethod
    def from_map(cls, flux_map: FluxLinkageMap) -> "MapModel":
        currents = np.asarray(flux_map.current_peak_A, dtype=float)
        gammas = np.asarray(flux_map.gamma_deg, dtype=float)
        if currents.size < 2 or gammas.size < 2:
            raise ValueError("the map needs at least two currents and two current angles")
        shape = (currents.size, gammas.size)
        grids = {name: np.full(shape, np.nan) for name in ("torque", "ld", "lq", "fh", "fe", "rh", "re", "magnet")}
        magnets_recorded = False
        own_field: list[float] = []
        slot_fields: dict[tuple[int, int], SlotFieldHarmonics] = {}
        row = {value: index for index, value in enumerate(flux_map.current_peak_A)}
        column = {value: index for index, value in enumerate(flux_map.gamma_deg)}
        for point in flux_map.points:
            if point.status != "ok":
                continue
            at = (row[point.current_peak_A], column[point.gamma_deg])
            grids["torque"][at] = point.avg_torque_Nm
            grids["ld"][at] = point.lambda_d_Wb
            grids["lq"][at] = point.lambda_q_Wb
            if point.iron_hysteresis_loss_W is not None and point.iron_eddy_loss_W is not None:
                grids["fh"][at] = point.iron_hysteresis_loss_W
                grids["fe"][at] = point.iron_eddy_loss_W
            rotor = point.rotor_iron_loss
            if rotor is not None and rotor.status != "unavailable":
                if not math.isclose(rotor.speed_rpm, flux_map.reference_speed_rpm, rel_tol=1e-9):
                    raise ValueError("Rotor-loss map record has a different reference speed")
                grids["rh"][at] = rotor.rotor_hysteresis_loss_W
                grids["re"][at] = rotor.rotor_lamination_eddy_loss_W
            between = point.rotor_loss_interpolated
            if between is not None:
                if not math.isclose(between.speed_rpm, flux_map.reference_speed_rpm, rel_tol=1e-9):
                    raise ValueError("Rotor-loss map record has a different reference speed")
                grids["rh"][at] = between.rotor_hysteresis_loss_W
                grids["re"][at] = between.rotor_lamination_eddy_loss_W
                magnets_recorded = magnets_recorded or between.magnet_loss_status is not None
                magnet = between.magnet_loss_W
            else:
                magnets = rotor.magnets if rotor is not None else None
                magnets_recorded = magnets_recorded or magnets is not None
                magnet = magnets.magnet_loss_W if magnets is not None else None
            if rotor is not None and rotor.magnets is not None and rotor.magnets.ignored_field_error_pct is not None:
                own_field.append(rotor.magnets.ignored_field_error_pct)
            if magnet is not None:
                grids["magnet"][at] = magnet
            if point.slot_field is not None:
                slot_fields[at] = point.slot_field
        missing = int(np.isnan(grids["torque"]).sum())
        if missing:
            raise ValueError(f"{missing} of {grids['torque'].size} map points have no solved result")
        iron_available = not np.isnan(grids["fh"]).any()
        if not iron_available:
            grids["fh"][:] = 0.0
            grids["fe"][:] = 0.0
        rotor_available = not (np.isnan(grids["rh"]).any() or np.isnan(grids["re"]).any())
        if not flux_map.rotor_iron_loss_requested or not rotor_available:
            grids["rh"][:] = 0.0
            grids["re"][:] = 0.0
        magnets_recorded = magnets_recorded and flux_map.rotor_iron_loss_requested
        magnets_available = magnets_recorded and not np.isnan(grids["magnet"]).any()
        if not magnets_available:
            grids["magnet"][:] = 0.0
        stator_h, stator_e = grids["fh"].copy(), grids["fe"].copy()
        if flux_map.rotor_iron_loss_requested and rotor_available:
            grids["fh"] += grids["rh"]
            grids["fe"] += grids["re"]
        slot_orders = slot_squared = None
        # Every point of a map sweeps the same positions, so they share one set of orders.
        if len(slot_fields) == grids["torque"].size and len({tuple(point.orders) for point in slot_fields.values()}) == 1:
            slot_orders = np.asarray(slot_fields[(0, 0)].orders)
            slot_squared = np.empty((*shape, slot_orders.size))
            for at, point in slot_fields.items():
                slot_squared[at] = point.mean_squared_peak_T2
        return cls(
            pole_pairs=flux_map.pole_pairs,
            currents_A=currents,
            gammas_deg=gammas,
            torque_Nm=grids["torque"],
            lambda_d_Wb=grids["ld"],
            lambda_q_Wb=grids["lq"],
            iron_hysteresis_W=grids["fh"],
            iron_eddy_W=grids["fe"],
            iron_loss_available=iron_available,
            reference_frequency_Hz=flux_map.reference_speed_rpm * flux_map.pole_pairs / 60.0,
            rotor_hysteresis_W=grids["rh"], rotor_eddy_W=grids["re"],
            stator_hysteresis_W=stator_h, stator_eddy_W=stator_e,
            rotor_loss_requested=flux_map.rotor_iron_loss_requested, rotor_loss_available=rotor_available,
            magnet_W=grids["magnet"], magnet_loss_recorded=magnets_recorded, magnet_loss_available=magnets_available,
            magnet_own_field_pct=max(own_field, default=None),
            winding_strands=flux_map.winding_strands, slot_orders=slot_orders, slot_field_squared_t2=slot_squared,
            slot_positions=slot_fields[(0, 0)].positions if slot_orders is not None else 0,
        )

    @property
    def winding_ac_missing(self) -> str | None:
        """Why the map has no AC winding loss, or None when it has one."""

        if self.winding_strands is None:
            return NO_SLOT_FIELD_REASON
        if self.winding_strands.wire_source != "specified":
            return NO_WIRE_REASON
        return NO_FIELD_REASON if self.slot_field_squared_t2 is None else None

    def slot_field_at(self, currents_A: np.ndarray, gammas_deg: np.ndarray) -> np.ndarray:
        """The squared slot field at paired (current, angle) points, with the orders on a last axis of its own."""

        currents, gammas = np.asarray(currents_A, dtype=float), np.asarray(gammas_deg, dtype=float)
        # The curve through the points can dip below zero beside a point with almost no field.
        nodes = _nodes(self.currents_A, self.gammas_deg, currents, gammas)
        return np.stack([
            np.maximum(0.0, _interpolate(self._padded(f"slot_{index}", self.slot_field_squared_t2[..., index], squares=True), nodes))
            for index in range(self.slot_orders.size)], axis=-1)

    def _padded(self, name: str, grid: np.ndarray, *, squares: bool = False) -> np.ndarray:
        if name not in self._padded_grids:
            self._padded_grids[name] = _padded(grid, squares=squares)
        return self._padded_grids[name]

    def slot_field_record(self, current_peak_A: float, gamma_deg: float) -> SlotFieldHarmonics | None:
        """The slot field at one operating point, as ``winding_ac_loss_record`` takes it. None on a map without it."""

        if self.slot_field_squared_t2 is None:
            return None
        squared = self.slot_field_at(np.asarray(current_peak_A), np.asarray(gamma_deg))
        return SlotFieldHarmonics(orders=self.slot_orders.tolist(), mean_squared_peak_T2=squared.tolist(), positions=self.slot_positions)

    def winding_ac(self, currents_A: np.ndarray, slot_field_squared_t2: np.ndarray, *, speed_rpm: float,
                   winding_temperature_C: float) -> WindingAcGrid:
        """AC winding loss at points whose slot field ``slot_field_at`` gave."""

        return winding_ac_grid(self.winding_strands, self.slot_orders, slot_field_squared_t2, currents_A,
                               electrical_frequency_hz=speed_rpm * self.pole_pairs / 60, winding_temperature_C=winding_temperature_C)

    def sample(self, currents_A: np.ndarray, gammas_deg: np.ndarray, *, only: tuple[str, ...] | None = None) -> dict[str, np.ndarray]:
        """Interpolated values on the outer grid currents × angles, clamped to the map. ``only`` names the values to look up."""

        currents, gammas = np.asarray(currents_A, dtype=float), np.asarray(gammas_deg, dtype=float)
        return self._values(_grid_nodes(self.currents_A, self.gammas_deg, currents, gammas), only)

    def sample_points(self, currents_A: np.ndarray, gammas_deg: np.ndarray, *, only: tuple[str, ...] | None = None) -> dict[str, np.ndarray]:
        """Interpolated values at paired (current, angle) points of any matching shape. ``only`` names the values to look up."""

        currents, gammas = np.asarray(currents_A, dtype=float), np.asarray(gammas_deg, dtype=float)
        return self._values(_nodes(self.currents_A, self.gammas_deg, currents, gammas), only)

    @functools.cached_property
    def _as_lists(self) -> tuple[list, ...]:
        """Both axes, then the padded torque and flux grids, for ``torque_and_flux``."""

        grids = {"torque": self.torque_Nm, "lambda_d": self.lambda_d_Wb, "lambda_q": self.lambda_q_Wb}
        return self.currents_A.tolist(), self.gammas_deg.tolist(), *(self._padded(name, grid).tolist() for name, grid in grids.items())

    def torque_and_flux(self, current_A: float, gamma_deg: float) -> tuple[float, float, float]:
        """Torque and both flux linkages at one point: the numbers of ``sample_points``, without arrays.

        A torque-speed curve asks for thousands of single points, one after the other.
        """

        currents, gammas, *padded = self._as_lists
        row, row_weights = _point_weights(currents, current_A)
        column, column_weights = _point_weights(gammas, gamma_deg)
        nodes = [(row + a, column + b, row_weights[a] * column_weights[b]) for a in range(4) for b in range(4)]
        torque, lambda_d, lambda_q = (_point_value(grid, nodes) for grid in padded)
        return torque, lambda_d, lambda_q

    def _values(self, nodes: list[tuple[np.ndarray, np.ndarray, np.ndarray]], only: tuple[str, ...] | None) -> dict[str, np.ndarray]:
        grids = {
            "torque": self.torque_Nm, "lambda_d": self.lambda_d_Wb, "lambda_q": self.lambda_q_Wb,
            "iron_h": self.iron_hysteresis_W, "iron_e": self.iron_eddy_W,
        }
        if self.rotor_loss_requested:
            grids.update(rotor_h=self.rotor_hysteresis_W, rotor_e=self.rotor_eddy_W, stator_h=self.stator_hysteresis_W, stator_e=self.stator_eddy_W)
        if self.magnet_loss_recorded:
            grids["magnet"] = self.magnet_W
        out = {name: _interpolate(self._padded(name, grids[name]), nodes) for name in only or grids}
        if "magnet" in out:
            # The curve through the points can dip below zero beside a point with almost no loss.
            out["magnet"] = np.maximum(0.0, out["magnet"])
        if only is None:
            # iron_h and iron_e include the rotor's loss when it was requested. A caller that adds the
            # rotor itself takes stator_h and stator_e, so that the rotor is not counted twice.
            out.setdefault("stator_h", out["iron_h"])
            out.setdefault("stator_e", out["iron_e"])
        return out


def _cubic_weights(axis: np.ndarray, values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Four node indices into the padded axis and Catmull-Rom weights per value.

    Treats the axis steps as even, which the map runner's grids are. Unlike
    linear interpolation, the result has a continuous slope, so a maximum
    over the current angle can fall between the map's angles.
    """

    clipped = np.clip(values, axis[0], axis[-1])
    base = np.clip(np.searchsorted(axis, clipped, side="right") - 1, 0, axis.size - 2)
    t = (clipped - axis[base]) / (axis[base + 1] - axis[base])
    t2, t3 = t * t, t * t * t
    weights = np.stack([(-t3 + 2 * t2 - t) / 2, (3 * t3 - 5 * t2 + 2) / 2, (-3 * t3 + 4 * t2 + t) / 2, (t3 - t2) / 2])
    # Padded indices: node k of the axis is k + 1 in the padded grid.
    return np.stack([base, base + 1, base + 2, base + 3]), weights


def _point_weights(axis: list[float], value: float) -> tuple[int, tuple[float, float, float, float]]:
    """``_cubic_weights`` for one value: the first of the four node indices, and the weights."""

    clipped = min(max(value, axis[0]), axis[-1])
    base = min(max(bisect.bisect_right(axis, clipped) - 1, 0), len(axis) - 2)
    t = (clipped - axis[base]) / (axis[base + 1] - axis[base])
    t2, t3 = t * t, t * t * t
    return base, ((-t3 + 2 * t2 - t) / 2, (3 * t3 - 5 * t2 + 2) / 2, (-3 * t3 + 4 * t2 + t) / 2, (t3 - t2) / 2)


def _point_value(padded: list[list[float]], nodes: list[tuple[int, int, float]]) -> float:
    value = 0.0
    for row, column, weight in nodes:
        value += weight * padded[row][column]
    return value


def _padded(grid: np.ndarray, *, squares: bool = False) -> np.ndarray:
    """The grid with an extrapolated ghost node on each side, so straight lines stay exact at the edges.

    With ``squares`` parabolas do too. A squared field grows with the current squared, and a straight
    ghost node would add to it below the map's lowest current, where the rest of the loss is small.
    """

    if squares and min(grid.shape) > 2:
        rows = np.vstack([3 * grid[:1] - 3 * grid[1:2] + grid[2:3], grid, 3 * grid[-1:] - 3 * grid[-2:-1] + grid[-3:-2]])
        return np.hstack([3 * rows[:, :1] - 3 * rows[:, 1:2] + rows[:, 2:3], rows, 3 * rows[:, -1:] - 3 * rows[:, -2:-1] + rows[:, -3:-2]])
    rows = np.vstack([2 * grid[:1] - grid[1:2], grid, 2 * grid[-1:] - grid[-2:-1]])
    return np.hstack([2 * rows[:, :1] - rows[:, 1:2], rows, 2 * rows[:, -1:] - rows[:, -2:-1]])


def _nodes(x_axis: np.ndarray, y_axis: np.ndarray, x: np.ndarray, y: np.ndarray) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """The 16 padded nodes around each point, each with its weight. Every quantity of one map shares them."""

    xi, xw = _cubic_weights(x_axis, x)
    yi, yw = _cubic_weights(y_axis, y)
    return [(xi[a], yi[b], xw[a] * yw[b]) for a in range(4) for b in range(4)]


def _grid_nodes(x_axis: np.ndarray, y_axis: np.ndarray, x: np.ndarray, y: np.ndarray) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """``_nodes`` for every x with every y. The weights of a row or a column are worked out once."""

    xi, xw = _cubic_weights(x_axis, x)
    yi, yw = _cubic_weights(y_axis, y)
    return [(xi[a][:, None], yi[b][None, :], xw[a][:, None] * yw[b][None, :]) for a in range(4) for b in range(4)]


def _interpolate(padded: np.ndarray, nodes: list[tuple[np.ndarray, np.ndarray, np.ndarray]]) -> np.ndarray:
    out = np.zeros(np.shape(nodes[0][2]))
    for row, column, weight in nodes:
        out += weight * padded[row, column]
    return out


@dataclass(frozen=True)
class _Plane:
    """Map values over a fine (current, angle) grid; rows are currents, columns angles."""

    currents: np.ndarray
    gammas: np.ndarray
    i_d: np.ndarray
    i_q: np.ndarray
    values: dict[str, np.ndarray]


def _plane(model: MapModel, current_limit_A: float, angle_step_deg: float, current_samples: int, only: tuple[str, ...]) -> _Plane:
    # Rays beyond ±90° only lose torque; keep the map's angles inside them.
    low = max(float(model.gammas_deg[0]), -90.0)
    high = min(float(model.gammas_deg[-1]), 90.0)
    gammas = np.linspace(low, high, max(2, int(round((high - low) / angle_step_deg)) + 1))
    currents = np.linspace(0.0, current_limit_A, current_samples)
    radians = np.radians(gammas)[None, :]
    return _Plane(
        currents=currents,
        gammas=gammas,
        i_d=-currents[:, None] * np.sin(radians),
        i_q=currents[:, None] * np.cos(radians),
        values=model.sample(currents, gammas, only=only),
    )


def _voltage(plane: _Plane, resistance_ohm: float, omega_e: float) -> np.ndarray:
    v_d = resistance_ohm * plane.i_d - omega_e * plane.values["lambda_q"]
    v_q = resistance_ohm * plane.i_q + omega_e * plane.values["lambda_d"]
    return np.hypot(v_d, v_q)


def _iron_loss(model: MapModel, iron_h: np.ndarray, iron_e: np.ndarray, frequency_Hz: float) -> np.ndarray:
    ratio = frequency_Hz / model.reference_frequency_Hz
    return iron_h * ratio + iron_e * ratio * ratio


@dataclass(frozen=True)
class _EnvelopePoint:
    torque: float
    current: float
    gamma: float
    i_d: float
    i_q: float
    voltage: float
    region: str


def _best_point(model: MapModel, plane: _Plane, resistance_ohm: float, rpm: float, v_max: float) -> _EnvelopePoint | None:
    """The largest torque at this speed, each ray taken to its voltage boundary.

    The point stays on the current-limit circle (MTPA or field weakening)
    unless a smaller current gives measurably more torque: that is MTPV.
    """

    omega_e = rpm * 2 * math.pi / 60 * model.pole_pairs
    voltage = _voltage(plane, resistance_ohm, omega_e)
    feasible = voltage <= v_max
    if not feasible.any():
        return None
    rows = plane.currents.size
    columns = np.arange(plane.gammas.size)
    torque_grid = plane.values["torque"]
    # On the current-limit circle.
    circle = np.where(feasible[-1], torque_grid[-1], -np.inf)
    # Inside it: the largest feasible current on each ray, then the boundary between it and the next.
    last = rows - 1 - np.argmax(feasible[::-1, :], axis=0)
    has_any = feasible.any(axis=0)
    nxt = np.minimum(last + 1, rows - 1)
    v_low, v_high = voltage[last, columns], voltage[nxt, columns]
    rising = (nxt > last) & (v_high > v_low)
    fraction = np.where(rising, np.clip((v_max - v_low) / np.where(rising, v_high - v_low, 1.0), 0.0, 1.0), 0.0)
    current = plane.currents[last] + fraction * (plane.currents[nxt] - plane.currents[last])
    inside = np.where(has_any, torque_grid[last, columns] + fraction * (torque_grid[nxt, columns] - torque_grid[last, columns]), -np.inf)
    best_circle, best_inside = int(np.argmax(circle)), int(np.argmax(inside))
    amps_limit = float(plane.currents[-1])

    def at(amps: float, gamma: float) -> tuple[float, float]:
        torque, lambda_d, lambda_q = model.torque_and_flux(amps, gamma)
        i_d, i_q = -amps * math.sin(math.radians(gamma)), amps * math.cos(math.radians(gamma))
        return torque, math.hypot(resistance_ohm * i_d - omega_e * lambda_q, resistance_ohm * i_q + omega_e * lambda_d)

    circle_torque = -math.inf
    if math.isfinite(circle[best_circle]):
        gamma = float(plane.gammas[best_circle])
        region = "mtpa" if feasible[-1, int(np.argmax(torque_grid[-1]))] else "field_weakening"
        if region == "field_weakening":
            # Walk the circle from the best feasible column to the voltage boundary beside it.
            for neighbour in (best_circle - 1, best_circle + 1):
                if 0 <= neighbour < plane.gammas.size and not feasible[-1, neighbour] and torque_grid[-1, neighbour] > torque_grid[-1, best_circle]:
                    low, high = gamma, float(plane.gammas[neighbour])
                    for _ in range(30):
                        middle = 0.5 * (low + high)
                        low, high = (middle, high) if at(amps_limit, middle)[1] <= v_max else (low, middle)
                    gamma = low
                    break
        circle_point = (amps_limit, gamma, region)
        circle_torque = at(amps_limit, gamma)[0]
    # MTPV only when a smaller current gives measurably more torque than the circle.
    if math.isfinite(inside[best_inside]) and inside[best_inside] > circle_torque * (1 + 1e-3) + 1e-12:
        amps, gamma, region = float(current[best_inside]), float(plane.gammas[best_inside]), "mtpv"
    elif math.isfinite(circle_torque):
        amps, gamma, region = circle_point
    else:
        return None
    torque, volts = at(amps, gamma)
    if not math.isfinite(torque) or torque <= 0:
        return None
    i_d, i_q = -amps * math.sin(math.radians(gamma)), amps * math.cos(math.radians(gamma))
    return _EnvelopePoint(torque, amps, gamma, i_d, i_q, volts, region)


def _boundary_speed(predicate, low: float, high: float, iterations: int = 40) -> float:
    """Largest speed in [low, high] where predicate still holds, by bisection (predicate(low) holds)."""

    for _ in range(iterations):
        middle = 0.5 * (low + high)
        if predicate(middle):
            low = middle
        else:
            high = middle
    return low


def _curve(model: MapModel, limits: DriveLimits, resistance_ohm: float, current_limit_A: float, label: str, samples: int) -> TorqueSpeedCurve:
    plane = _plane(model, current_limit_A, _ANGLE_STEP_DEG, _CURRENT_SAMPLES, ("torque", "lambda_d", "lambda_q"))
    v_max = limits.winding_voltage_limit_peak_V
    top = limits.max_speed_rpm

    def best(rpm: float) -> _EnvelopePoint | None:
        return _best_point(model, plane, resistance_ohm, rpm, v_max)

    standstill = best(0.0)
    if standstill is None:
        raise ValueError("the map gives no positive torque within the current limit")
    # Base speed: where the standstill (MTPA) point first meets the voltage limit.
    def mtpa_holds(rpm: float) -> bool:
        point = best(rpm)
        return point is not None and point.region == "mtpa"

    base = top if mtpa_holds(top) else _boundary_speed(mtpa_holds, 0.0, top)
    def reachable(rpm: float) -> bool:
        return best(rpm) is not None

    end = top if reachable(top) else _boundary_speed(reachable, base, top)
    speeds = sorted({*np.linspace(0.0, end, samples).tolist(), base})
    speeds = [speed for index, speed in enumerate(speeds) if index == 0 or speed - speeds[index - 1] > end * 1e-6]
    points = [(speed, best(speed)) for speed in speeds]
    points = [(speed, point) for speed, point in points if point is not None]
    omega = [speed * 2 * math.pi / 60 for speed, _ in points]
    power = [point.torque * w for (_, point), w in zip(points, omega)]
    return TorqueSpeedCurve(
        limit=label,
        speed_rpm=[speed for speed, _ in points],
        torque_Nm=[point.torque for _, point in points],
        power_W=power,
        i_d_A=[point.i_d for _, point in points],
        i_q_A=[point.i_q for _, point in points],
        phase_voltage_peak_V=[point.voltage for _, point in points],
        region=[point.region for _, point in points],
        base_speed_rpm=base,
        max_speed_rpm=points[-1][0],
        peak_power_W=max(0.0, max(power)),
    )


def _status(model: MapModel, current_limit_A: float) -> tuple[str, str]:
    notes = [
        "Not yet compared with measured torque-speed data. "
        "Interpolated from the flux-linkage map with sinusoidal current; inverter drops and dead time are ignored."
    ]
    if current_limit_A > model.currents_A[-1] * (1 + 1e-9):
        notes.append(f"The current limit is clamped to the map's largest current, {model.currents_A[-1]:g} A.")
    return "experimental", " ".join(notes)


def torque_speed_envelope(
    flux_map: FluxLinkageMap,
    limits: DriveLimits,
    *,
    phase_resistance_ohm: float,
    winding_temperature_C: float,
    speed_samples: int = 61,
) -> TorqueSpeedEnvelope:
    """Peak (and, when set, continuous) torque–speed curves under the drive limits."""

    model = MapModel.from_map(flux_map)
    peak = min(limits.peak_winding_current_A, float(model.currents_A[-1]))
    curves = [_curve(model, limits, phase_resistance_ohm, peak, "peak", speed_samples)]
    if limits.continuous_winding_current_A is not None:
        continuous = min(limits.continuous_winding_current_A, float(model.currents_A[-1]))
        curves.append(_curve(model, limits, phase_resistance_ohm, continuous, "continuous", speed_samples))
    status, reason = _status(model, limits.peak_winding_current_A)
    return TorqueSpeedEnvelope(
        map_scope_key=flux_map.scope_key,
        limits=limits,
        phase_resistance_ohm=phase_resistance_ohm,
        winding_temperature_C=winding_temperature_C,
        curves=curves,
        status=status,
        status_reason=reason,
    )


def _first_crossing(currents: np.ndarray, torque: np.ndarray, targets: np.ndarray) -> np.ndarray:
    """Current at which a ray first reaches each target torque; NaN where it never does."""

    rising = np.maximum.accumulate(torque)
    out = np.full(targets.shape, np.nan)
    reachable = targets <= rising[-1]
    if reachable.any():
        index = np.searchsorted(rising, targets[reachable], side="left").clip(1, currents.size - 1)
        low, high = rising[index - 1], rising[index]
        fraction = np.where(high > low, (targets[reachable] - low) / np.where(high > low, high - low, 1), 0.0)
        out[reachable] = currents[index - 1] + fraction * (currents[index] - currents[index - 1])
    return out


def _with_winding_ac(loss: np.ndarray, ac: WindingAcGrid) -> np.ndarray:
    """The losses a least-loss drive compares at each torque (rows) over its candidates (columns), inf for one it cannot use.

    A candidate whose strand is too thick for the method has no AC loss, and leaving a loss out must not make it look better.
    So the AC loss counts only at a torque where the best candidate that has one still beats the others without theirs.
    Elsewhere no candidate counts it.
    """

    known = np.where(ac.holds, loss + ac.total_w, np.inf)
    unknown = np.where(ac.holds, np.inf, loss)
    counts = known.min(axis=1, keepdims=True) <= unknown.min(axis=1, keepdims=True)
    return np.where(counts, known, loss)


def efficiency_map(
    flux_map: FluxLinkageMap,
    limits: DriveLimits,
    *,
    phase_resistance_ohm: float,
    winding_temperature_C: float,
    mechanical_loss_W: float = 0.0,
    mechanical_reference_speed_rpm: float | None = None,
    mechanical_air_drag_share: float | None = None,
    copper_active_fraction: float | None = None,
    speed_points: int = 41,
    torque_points: int = 41,
    envelope: TorqueSpeedEnvelope | None = None,
    control: DriveControl = "mtpa",
) -> EfficiencyMap:
    """Efficiency over the torque–speed plane inside the peak envelope.

    At each (speed, torque) every current angle is tried at the current that
    gives the torque, and among those inside the voltage limit one is kept:
    with "mtpa" the smallest current (MTPA below base speed, then field
    weakening and MTPV, as production drives run), with "least_loss" the
    least copper plus iron loss (an efficiency-optimised drive).
    """

    model = MapModel.from_map(flux_map)
    current_limit = min(limits.peak_winding_current_A, float(model.currents_A[-1]))
    envelope = envelope or torque_speed_envelope(
        flux_map, limits, phase_resistance_ohm=phase_resistance_ohm, winding_temperature_C=winding_temperature_C
    )
    peak = next(curve for curve in envelope.curves if curve.limit == "peak")
    top_speed = peak.max_speed_rpm
    top_torque = max(peak.torque_Nm)
    if top_speed <= 0 or top_torque <= 0:
        raise ValueError("the envelope has no motoring region to map")
    speeds = np.linspace(top_speed / speed_points, top_speed, speed_points)
    torques = np.linspace(top_torque / torque_points, top_torque, torque_points)
    plane = _plane(model, current_limit, _MAP_ANGLE_STEP_DEG, _MAP_CURRENT_SAMPLES, ("torque",))
    v_max = limits.winding_voltage_limit_peak_V
    shape = (torques.size, speeds.size)
    efficiency = np.full(shape, np.nan)
    copper = np.full(shape, np.nan)
    iron = np.full(shape, np.nan)
    rotor_iron = np.full(shape, np.nan)
    magnet = np.full(shape, np.nan)
    winding_ac = np.full(shape, np.nan)
    thick_from_rpm: float | None = None
    stator_iron = np.full(shape, np.nan)
    mechanical = np.array([
        mechanical_loss_at_speed(float(mechanical_loss_W), float(speed), mechanical_reference_speed_rpm, mechanical_air_drag_share)
        for speed in speeds
    ])
    current_rms = np.full(shape, np.nan)
    current_angle = np.full(shape, np.nan)
    # Per-ray current at each target torque does not depend on speed.
    crossings = np.stack(
        [_first_crossing(plane.currents, plane.values["torque"][:, column], torques) for column in range(plane.gammas.size)],
        axis=1,
    )  # (torques, angles)
    valid = ~np.isnan(crossings)
    amps = np.where(valid, crossings, 0.0)
    gammas = np.broadcast_to(plane.gammas[None, :], amps.shape)
    # Near the top speed only a sliver of the current-limit circle reaches a torque, narrower
    # than the ray spacing, so the circle's own point at each torque is a candidate too: the
    # angle past the circle's peak where its torque falls to the target.
    circle = model.sample_points(np.full(plane.gammas.shape, current_limit), plane.gammas, only=("torque",))["torque"]
    peak = int(np.argmax(circle))
    falling = np.minimum.accumulate(circle[peak:])
    circle_gamma = np.interp(-torques, -falling, plane.gammas[peak:], left=np.nan, right=np.nan)
    circle_ok = (torques <= circle[peak]) & (torques >= falling[-1]) & ~np.isnan(circle_gamma)
    amps = np.hstack([amps, np.where(circle_ok, current_limit, 0.0)[:, None]])
    gammas = np.hstack([gammas, np.where(circle_ok, circle_gamma, 0.0)[:, None]])
    valid = np.hstack([valid, circle_ok[:, None]])
    radians = np.radians(gammas)
    looked = model.sample_points(amps, gammas)
    lambda_d, lambda_q, iron_h, iron_e = (looked[name] for name in ("lambda_d", "lambda_q", "iron_h", "iron_e"))
    i_d, i_q = -amps * np.sin(radians), amps * np.cos(radians)
    copper_all = 1.5 * phase_resistance_ohm * amps * amps
    ac_missing = model.winding_ac_missing
    slot_field = model.slot_field_at(amps, gammas) if ac_missing is None else None
    for column, rpm in enumerate(speeds):
        omega_m = rpm * 2 * math.pi / 60
        omega_e = omega_m * model.pole_pairs
        volts = np.hypot(phase_resistance_ohm * i_d - omega_e * lambda_q, phase_resistance_ohm * i_q + omega_e * lambda_d)
        iron_all = _iron_loss(model, iron_h, iron_e, rpm * model.pole_pairs / 60)
        # The currents in the magnets follow the changing field, so their loss grows with the speed squared.
        magnet_all = looked["magnet"] * (rpm / flux_map.reference_speed_rpm) ** 2 if model.magnet_loss_available else np.zeros_like(iron_all)
        # Copper loss grows with the current squared, so the least copper loss is the smallest current.
        objective = copper_all if control == "mtpa" else copper_all + iron_all + magnet_all
        loss = np.where(valid & (volts <= v_max * _BOUNDARY), objective, np.inf)
        if control != "mtpa" and slot_field is not None:
            loss = _with_winding_ac(loss, model.winding_ac(amps, slot_field, speed_rpm=rpm, winding_temperature_C=winding_temperature_C))
        choice = np.argmin(loss, axis=1)
        rows = np.arange(torques.size)
        ok = np.isfinite(loss[rows, choice])
        cu, fe, pm = copper_all[rows, choice], iron_all[rows, choice], magnet_all[rows, choice]
        ac = np.zeros(torques.size)
        if slot_field is not None:
            found = model.winding_ac(amps[rows, choice], slot_field[rows, choice], speed_rpm=rpm, winding_temperature_C=winding_temperature_C)
            ac = np.where(found.holds, found.total_w, 0.0)
            winding_ac[ok & found.holds, column] = found.total_w[ok & found.holds]
            if thick_from_rpm is None and (ok & ~found.holds).any():
                thick_from_rpm = float(rpm)
        electromagnetic = torques * omega_m
        shaft = electromagnetic - fe - pm - mechanical[column]
        # Paid on the supply side, with the copper loss.
        eta = np.clip(100.0 * shaft / (electromagnetic + cu + ac), 0.0, 100.0)
        efficiency[ok, column] = eta[ok]
        copper[ok, column] = cu[ok]
        iron[ok, column] = fe[ok]
        if model.magnet_loss_available:
            magnet[ok, column] = pm[ok]
        if model.rotor_loss_requested and model.rotor_loss_available:
            ratio = rpm / flux_map.reference_speed_rpm
            rotor_all = np.maximum(0, looked["rotor_h"] * ratio + looked["rotor_e"] * ratio**2)
            rotor_iron[ok, column] = rotor_all[rows, choice][ok]
            stator_all = _iron_loss(model, looked["stator_h"], looked["stator_e"], rpm * model.pole_pairs / 60)
            stator_iron[ok, column] = stator_all[rows, choice][ok]
        else:
            stator_iron[ok, column] = fe[ok]
        current_rms[ok, column] = amps[rows, choice][ok] / math.sqrt(2)
        current_angle[ok, column] = gammas[rows, choice][ok]

    def matrix(values: np.ndarray) -> list[list[float | None]]:
        return [[None if math.isnan(value) else float(value) for value in row] for row in values]

    notes = [
        "Not yet compared with measured efficiency data.",
        (
            "MTPA control: the smallest current for each torque within the voltage limit"
            if control == "mtpa" else "Least-loss control: the current with the least copper, AC winding, iron and magnet loss at each point"
            if model.magnet_loss_available and ac_missing is None
            else "Least-loss control: the current with the least copper, AC winding and iron loss at each point" if ac_missing is None
            else "Least-loss control: the current with the least copper, iron and magnet loss at each point"
            if model.magnet_loss_available else "Least-loss control: the current with the least copper plus iron loss at each point"
        ) + ", interpolated from the flux-linkage map; torque is electromagnetic.",
        "Copper loss at the winding temperature; iron loss scaled from the map's reference speed, "
        "hysteresis with frequency and eddy current with its square."
        if model.iron_loss_available else "Iron loss is not included: the map has no iron loss.",
    ]
    ac_known = bool(np.isfinite(winding_ac).any())
    ac_reason = ac_missing or WINDING_AC_STATUS_REASON
    if thick_from_rpm is not None:
        thick = (f"The {model.winding_strands.strand_diameter_mm:g} mm strand is thicker than {MAX_STRAND_SKIN_DEPTHS:g} skin depths "
                 f"at the highest harmonic used, which the method does not cover: from about {thick_from_rpm:.0f} rpm up.")
        ac_reason = f"{ac_reason} {thick}" if ac_known else f"{thick} Use thinner strands or a lower speed."
    if ac_known:
        notes.append("AC winding loss is included inside the stack, at the winding temperature.")
        if thick_from_rpm is not None:
            notes.append(f"It is left out at points from about {thick_from_rpm:.0f} rpm up, where the strand is too thick for the method, "
                         "so the efficiency there reads too high.")
    else:
        notes.append(f"AC winding loss is not included. {ac_reason}")
    if mechanical_loss_W:
        notes.append(mechanical_loss_note(mechanical_reference_speed_rpm, mechanical_air_drag_share))
    missing_rotor = model.rotor_loss_requested and not model.rotor_loss_available
    missing_requested_loss = model.rotor_loss_requested and (missing_rotor or not model.iron_loss_available)
    if missing_requested_loss:
        efficiency[:] = np.nan
        iron[:] = np.nan
        notes.append("Requested rotor iron loss is unavailable at one or more map points; efficiency is unavailable."
                     if missing_rotor else "Stator iron loss is unavailable; combined loss and efficiency are unavailable.")
    elif model.rotor_loss_requested:
        notes.append("Iron loss includes stator and rotor iron loss, with each included once.")
    how = flux_map.rotor_loss_sampling
    if how is not None and how.estimated_points and not missing_rotor:
        notes.append(f"The rotor's losses are solved at {len(how.solved_points)} map points and estimated at the others.")
    if model.magnet_loss_available:
        notes.append("Magnet loss is included, scaled with the speed squared. That leaves out the eddy currents' own field, so it "
                     "reads high at high speed. No speed range has been checked yet.")
        # The part that is left out also grows with the speed squared.
        too_high = (model.magnet_own_field_pct or 0.0) * (top_speed / flux_map.reference_speed_rpm) ** 2
        if too_high >= _OWN_FIELD_WORTH_SAYING_PCT:
            notes.append(f"An estimate puts it up to about {too_high:.0f}% high at the map's top speed, {top_speed:.0f} rpm.")
    elif model.magnet_loss_recorded:
        efficiency[:] = np.nan
        missing_requested_loss = True
        notes.append("Magnet loss is unavailable at one or more map points; efficiency is unavailable.")
    return EfficiencyMap(
        map_scope_key=flux_map.scope_key,
        speed_rpm=speeds.tolist(),
        torque_Nm=torques.tolist(),
        efficiency_pct=matrix(efficiency),
        copper_loss_W=matrix(copper),
        iron_loss_W=matrix(iron),
        stator_iron_loss_W=matrix(stator_iron) if model.iron_loss_available else None,
        copper_active_fraction=copper_active_fraction,
        loss_scope="stator_and_rotor" if model.rotor_loss_requested else "stator_only",
        rotor_iron_loss_W=matrix(rotor_iron) if model.rotor_loss_requested else None,
        rotor_iron_loss_status=("unavailable" if missing_rotor else "experimental") if model.rotor_loss_requested else None,
        magnet_loss_W=matrix(magnet) if model.magnet_loss_recorded else None,
        magnet_loss_status=("experimental" if model.magnet_loss_available else "unavailable") if model.magnet_loss_recorded else None,
        winding_ac_loss_W=matrix(winding_ac) if model.winding_strands is not None else None,
        winding_ac_loss_status=("experimental" if ac_known else "unavailable") if model.winding_strands is not None else None,
        winding_ac_loss_status_reason=ac_reason if model.winding_strands is not None else None,
        phase_current_rms_A=matrix(current_rms),
        current_angle_deg=matrix(current_angle),
        mechanical_loss_W=mechanical_loss_W,
        mechanical_reference_speed_rpm=mechanical_reference_speed_rpm,
        mechanical_air_drag_share=mechanical_air_drag_share,
        mechanical_loss_by_speed_W=mechanical.tolist(),
        winding_temperature_C=winding_temperature_C,
        control=control,
        status="unavailable" if missing_requested_loss else "experimental",
        status_reason=" ".join(notes),
    )
