"""Rotor iron and magnet loss over a torque-speed map from a few solved points.

Both losses need many more rotor positions than the torque, so a map solves
them at nine of its points: seven that the estimate is made from, and two
between those that only check it. The estimate of each part of the loss is a
smooth function of id and iq (``_terms``). Where it misses either check point
by more than ``CHECK_SHARE``, the map solves every point instead.

A point that was solved keeps its own record. Every other one gets an
``InterpolatedRotorLoss``, which says that it is an estimate.
"""

from __future__ import annotations

import math
from typing import Mapping, Sequence

import numpy as np

from backend.models.performance import FluxLinkageMapPoint, InterpolatedRotorLoss, RotorLossSampling

Key = tuple[float, float]

# Shares of the largest current, and current angles in degrees.
_FIT = ((0.0, 0.0), (0.5, 0.0), (0.5, 45.0), (0.5, 90.0), (1.0, 0.0), (1.0, 45.0), (1.0, 90.0))
_CHECK = ((0.75, 30.0), (0.75, 75.0))
# Largest miss at a check point: a share of the solved loss, or of all iron and magnet loss at that point
# where the loss itself is next to nothing.
CHECK_SHARE = 0.03
CHECK_FLOOR_SHARE = 0.0005
_PARTS = ("hysteresis", "lamination_eddy", "magnets")


def sample_keys(currents: Sequence[float], gammas: Sequence[float]) -> tuple[list[Key], list[Key]]:
    """The grid points to solve both losses at: those the estimate is made from, and those that check it."""

    def nearest(share: float, angle: float) -> Key:
        current = min(currents, key=lambda value: abs(value - share * currents[-1]))
        return current, gammas[0] if current == 0 else min(gammas, key=lambda value: abs(value - angle))

    fit = list(dict.fromkeys(nearest(*at) for at in _FIT))
    return fit, [key for key in dict.fromkeys(nearest(*at) for at in _CHECK) if key not in fit]


def _terms(i_d: float, i_q: float) -> list[float]:
    """Even in iq: turning the other way with -iq is the same motor seen in a mirror, with the same loss.

    The loss follows the square of the changing field, so it is quadratic in the currents while the steel
    is linear. The two cubic terms take up its saturation.
    """

    return [1.0, i_d, i_d * i_d, i_q * i_q, i_d**3, i_d * i_q * i_q]


def _losses(point: FluxLinkageMapPoint) -> dict[str, float | None] | None:
    rotor = point.rotor_iron_loss
    if point.status != "ok" or rotor is None or rotor.status == "unavailable":
        return None
    return {"hysteresis": rotor.rotor_hysteresis_loss_W, "lamination_eddy": rotor.rotor_lamination_eddy_loss_W,
            "magnets": rotor.magnets.magnet_loss_W if rotor.magnets is not None else None}


class LossEstimate:
    """The estimate made from the solved points of one map, and how it did at the check points."""

    def __init__(self, solved: Mapping[Key, FluxLinkageMapPoint], fit: Sequence[Key], check: Sequence[Key]) -> None:
        self.keys, self.check = [*fit, *check], list(check)
        found = {key: _losses(solved[key]) for key in self.keys}
        self.available = all(value is not None for value in found.values())
        self.accepted = False
        self.difference_pct: dict[str, float] = {}
        if not self.available:
            return
        records = [solved[key].rotor_iron_loss for key in self.keys]
        self.speed_rpm = records[0].speed_rpm
        self.magnets_recorded = any(record.magnets is not None for record in records)
        self.parts = _PARTS if all(value["magnets"] is not None for value in found.values()) else _PARTS[:2]
        self.scale = max(key[0] for key in self.keys)
        first = self._solve(solved, found, fit)
        self.accepted = True
        for name, parts in (("rotor_iron", _PARTS[:2]), ("magnets", _PARTS[2:])):
            if not set(parts) <= set(self.parts):
                continue
            worst = 0.0
            for key in check:
                true = sum(found[key][part] for part in parts)
                miss = abs(sum(self._at(first, solved[key])[part] for part in parts) - true)
                everything = (solved[key].iron_loss_W or 0.0) + sum(value for value in found[key].values() if value is not None)
                self.accepted = self.accepted and miss <= max(CHECK_SHARE * true, CHECK_FLOOR_SHARE * everything)
                worst = max(worst, 100.0 * miss / true if true > 0 else 0.0)
            self.difference_pct[name] = worst
        # The check points are solved as well, so the estimate that is used takes them in.
        self.fitted = self._solve(solved, found, self.keys)

    def _solve(self, solved, found, keys) -> dict[str, np.ndarray]:
        left = np.array([self._row(solved[key]) for key in keys])
        return {part: np.linalg.lstsq(left, np.array([found[key][part] for key in keys]), rcond=None)[0] for part in self.parts}

    def _row(self, point: FluxLinkageMapPoint) -> list[float]:
        return _terms(point.i_d_A / self.scale, point.i_q_A / self.scale)

    def _at(self, fitted: Mapping[str, np.ndarray], point: FluxLinkageMapPoint) -> dict[str, float]:
        row = self._row(point)
        return {part: max(0.0, math.fsum(a * b for a, b in zip(row, fitted[part]))) for part in self.parts}

    def at(self, point: FluxLinkageMapPoint) -> InterpolatedRotorLoss:
        """Both losses at a point whose rotor was not solved."""

        value = self._at(self.fitted, point)
        return InterpolatedRotorLoss(
            method="between_currents/v1", speed_rpm=self.speed_rpm,
            rotor_hysteresis_loss_W=value["hysteresis"], rotor_lamination_eddy_loss_W=value["lamination_eddy"],
            magnet_loss_status="experimental" if "magnets" in value else "unavailable" if self.magnets_recorded else None,
            magnet_loss_W=value.get("magnets"))

    def record(self, *, estimated: int) -> RotorLossSampling:
        return RotorLossSampling(
            solved_points=[list(key) for key in self.keys], check_points=[list(key) for key in self.check],
            check_limit_pct=100.0 * CHECK_SHARE, rotor_iron_difference_pct=self.difference_pct.get("rotor_iron"),
            magnet_difference_pct=self.difference_pct.get("magnets"), accepted=self.accepted, estimated_points=estimated)
