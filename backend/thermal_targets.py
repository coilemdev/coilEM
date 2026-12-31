"""Find a requested electromagnetic torque on fixed-current thermal samples."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Iterable, Literal

import numpy as np

from backend.models import DriveLimits, LossTable
from backend.models.thermal import ThermalModel

if TYPE_CHECKING:
    from backend.thermal_rating import BracketFields, CoupledPoint


@dataclass(frozen=True)
class Crossing:
    low: CoupledPoint
    high: CoupledPoint
    fraction: float

    def estimate(self, a: float, b: float) -> float:
        return a + self.fraction * (b - a)


def _usable(point: CoupledPoint) -> bool:
    return (point.status == "experimental" and point.torque_Nm is not None
            and point.phase_voltage_peak_V is not None and point.thermal is not None
            and point.verification_status != "FAIL" and point.state in ("settled", "overheats"))


def _crossings(samples: Iterable[CoupledPoint], target: float) -> Iterable[Crossing]:
    # A failed sample breaks a ray. Never draw a chord through a gap in a
    # thermal solution or combine two angles to fabricate a current.
    rays = defaultdict(list)
    for point in samples:
        rays[point.gamma_deg].append(point)
    for ray in rays.values():
        last = None
        for point in sorted(ray, key=lambda p: p.current_peak_A):
            if not _usable(point):
                last = None
                continue
            if point.torque_Nm == target:
                yield Crossing(point, point, 0.)
            elif last is not None and min(last.torque_Nm, point.torque_Nm) < target < max(last.torque_Nm, point.torque_Nm):
                yield Crossing(last, point, (target - last.torque_Nm) / (point.torque_Nm - last.torque_Nm))
            last = point


def _refine(crossing: Crossing, target: float, evaluate: Callable[[float, float], CoupledPoint]):
    low, high = crossing.low, crossing.high
    if low is high:
        return low
    for step in range(10):
        fraction = (target - low.torque_Nm) / (high.torque_Nm - low.torque_Nm)
        # Safeguard the secant on a nearly flat or highly curved interval.
        if step >= 2 and not 0.05 <= fraction <= 0.95:
            fraction = 0.5
        current = low.current_peak_A + fraction * (high.current_peak_A - low.current_peak_A)
        point = evaluate(current, low.gamma_deg)
        if not _usable(point):
            return point
        if math.isclose(target, point.torque_Nm, rel_tol=0.001, abs_tol=1e-7):
            return point
        if (low.torque_Nm < target) == (point.torque_Nm < target):
            low = point
        else:
            high = point
    return None


def target_point(samples: Iterable[CoupledPoint], target: float, voltage_limit: float,
                 control: Literal["mtpa", "least_loss"], evaluate: Callable[[float, float], CoupledPoint],
                 continuous_A: float | None = None):
    """Rank ray crossings by estimated current or heat, then solve the actual point.

    The approximation ranks starting guesses only. Every returned point has
    its own converged torque and voltage, including short-time points.
    """
    def priority(crossing):
        lo, hi = crossing.low, crossing.high
        voltage = crossing.estimate(lo.phase_voltage_peak_V, hi.phase_voltage_peak_V)
        cost = (crossing.estimate(lo.current_peak_A, hi.current_peak_A) if control == "mtpa"
                else crossing.estimate(lo.thermal.total_heat_W, hi.thermal.total_heat_W))
        current = crossing.estimate(lo.current_peak_A, hi.current_peak_A)
        return voltage > voltage_limit, continuous_A is not None and current > continuous_A, cost

    held = hot = None
    for crossing in sorted(_crossings(samples, target), key=priority):
        point = _refine(crossing, target, evaluate)
        if point is None:
            continue
        if not _usable(point):
            held = held or point
            continue
        if point.phase_voltage_peak_V <= voltage_limit:
            if point.state == "settled" and (continuous_A is None or point.current_peak_A <= continuous_A):
                return point, None
            hot = hot or point
    return hot, held


class RunningCell(ThermalModel):
    state: Literal["settled", "overheats", "not_converged", "outside_maps", "unavailable", "above_continuous_current"]
    reason: str
    torque_Nm: float | None = None
    current_peak_A: float | None = None
    gamma_deg: float | None = None
    phase_voltage_peak_V: float | None = None
    winding_temperature_C: float | None = None
    magnet_temperature_C: float | None = None
    efficiency_pct: float | None = None
    input_power_W: float | None = None
    shaft_power_W: float | None = None
    loss_table: LossTable | None = None


class RunningColumn(ThermalModel):
    speed_rpm: float
    continuous_torque_Nm: float | None
    direct_check: Literal["PASS", "FAIL", "NOT_COMPARED"] = "NOT_COMPARED"
    cells: list[RunningCell]


class RunningMap(ThermalModel):
    torque_Nm: list[float]
    columns: list[RunningColumn]
    status: Literal["experimental"] = "experimental"
    notes: list[str]


def _cell(point: CoupledPoint, limits: DriveLimits, low_C: float, high_C: float) -> RunningCell:
    if point.magnet_temperature_C is None or not low_C <= point.magnet_temperature_C <= high_C:
        return RunningCell(state="outside_maps", reason="The magnet temperature is outside the solved maps.")
    state, reason = point.state, point.status_reason
    continuous = limits.continuous_winding_current_A
    if state == "settled" and continuous is not None and point.current_peak_A > continuous:
        state, reason = "above_continuous_current", "This point needs more than the continuous drive current."
    table = point.loss_table
    if state == "settled" and point.efficiency_pct is None and table is not None and table.efficiency_status_reason:
        reason += " " + table.efficiency_status_reason
    if state != "settled" and table is not None:
        table = table.model_copy(update=dict(efficiency_pct=None, efficiency_status="unavailable", efficiency_status_reason=reason))
    return RunningCell(state=state, reason=reason, torque_Nm=point.torque_Nm, current_peak_A=point.current_peak_A,
                       gamma_deg=point.gamma_deg, phase_voltage_peak_V=point.phase_voltage_peak_V,
                       winding_temperature_C=point.winding_temperature_C, magnet_temperature_C=point.magnet_temperature_C,
                       input_power_W=point.input_power_W, shaft_power_W=point.shaft_power_W,
                       efficiency_pct=point.efficiency_pct if state == "settled" else None, loss_table=table)


def _cold_heat_limits(samples, fields: BracketFields, rpm: float, voltage_limit: float) -> list[tuple[float, str]]:
    """Explain missing crossings without reporting cold values as running results."""
    hot = [p for p in samples if p.state == "overheats" and p.verification_status != "FAIL"]
    if not hot:
        return []
    amps = np.array([p.current_peak_A for p in hot])
    angles = np.array([p.gamma_deg for p in hot])
    cold = fields.cold.sample_points(amps, angles)
    # Use the design winding resistance, as for the as-solved drive map.
    resistance = fields.winding.phase_resistance_ohm
    omega = rpm * math.pi / 30 * fields.cold.pole_pairs
    radians = np.radians(angles)
    volts = np.hypot(-resistance * amps * np.sin(radians) - omega * cold["lambda_q"],
                     resistance * amps * np.cos(radians) + omega * cold["lambda_d"])
    return sorted((torque, p.status_reason) for torque, voltage, p in zip(cold["torque"], volts, hot, strict=True)
                  if voltage <= voltage_limit)


def running_column(targets, samples, limits, control, evaluate, row, low_C, high_C, should_stop, fields: BracketFields):
    """Use the thermal search's own points without changing the rated curve."""
    continuous = (row.point.torque_Nm if row.point and row.status == "experimental"
                  and row.point.status != "unavailable" else None)
    check = row.point.verification_status if row.point else "NOT_COMPARED"
    voltage_limit = limits.winding_voltage_limit_peak_V
    heat_limits = _cold_heat_limits(samples, fields, row.speed_rpm, voltage_limit)
    # An incomplete loss estimate can explain a gap, but cannot supply a running value.
    unavailable = sorted((p.torque_Nm, p.status_reason) for p in samples
                         if p.status == "experimental" and p.state == "unavailable" and p.torque_Nm is not None
                         and p.phase_voltage_peak_V is not None and p.phase_voltage_peak_V <= voltage_limit)
    cells = []
    for target in targets:
        if should_stop():
            return None
        point, held = target_point(samples, target, voltage_limit, control, evaluate,
                                   limits.continuous_winding_current_A)
        if point is not None:
            cell = _cell(point, limits, low_C, high_C)
        elif held is not None and held.state != "overheats":
            cell = RunningCell(state=held.state, reason=held.status_reason)
        elif reason := next((why for torque, why in heat_limits if torque >= target), None):
            cell = RunningCell(state="overheats", reason="The cold map reaches this torque within the voltage limit. " + reason)
        elif reason := next((why for torque, why in unavailable if torque >= target), None):
            cell = RunningCell(state="unavailable", reason=reason)
        else:
            cell = RunningCell(state="unavailable", reason="The search found no operating point at this torque within the drive and map limits.")
        if check == "FAIL":
            reason = "No efficiency at this speed. The direct check failed. " + row.point.verification_reason
            cell.reason += " " + reason
            cell.efficiency_pct = None
            if cell.loss_table is not None:
                cell.loss_table = cell.loss_table.model_copy(update=dict(
                    efficiency_pct=None, efficiency_status="unavailable", efficiency_status_reason=reason))
        cells.append(cell)
    return RunningColumn(speed_rpm=row.speed_rpm, continuous_torque_Nm=continuous, direct_check=check, cells=cells)
