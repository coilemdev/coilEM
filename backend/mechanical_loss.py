"""Mechanical loss entered by the user, evaluated at a point or a map speed."""
from __future__ import annotations

import math


def mechanical_loss_at_speed(entered_W: float, speed_rpm: float, reference_rpm: float | None = None,
                             air_drag_share: float | None = None) -> float:
    """At the reference speed a share is air drag and the remainder is bearing friction."""
    if not math.isfinite(entered_W) or entered_W < 0 or not math.isfinite(speed_rpm):
        raise ValueError("Mechanical loss must be finite and nonnegative and speed must be finite.")
    if reference_rpm is None and air_drag_share is None:
        return entered_W
    if reference_rpm is None or air_drag_share is None or not 0 < reference_rpm <= 1e5 or not 0 <= air_drag_share <= 1:
        raise ValueError("Provide both a positive reference speed up to 100000 rpm and an air-drag share from 0 to 1.")
    speed = abs(speed_rpm)
    if speed == reference_rpm or entered_W == 0:
        return entered_W
    ratio = speed / reference_rpm
    loss = entered_W * (1 - air_drag_share) * ratio
    if air_drag_share:
        loss += entered_W * air_drag_share * ratio * ratio * ratio
    if not math.isfinite(loss):
        raise ValueError("The mechanical loss at this speed exceeds the numeric range.")
    return loss


def mechanical_loss_note(reference_rpm: float | None, air_drag_share: float | None) -> str:
    if reference_rpm is None or air_drag_share is None:
        return "Mechanical loss stays constant at every speed."
    return (f"At {reference_rpm:g} rpm, {100 * air_drag_share:g}% of mechanical loss is air drag. "
            "Bearing loss scales with speed and air drag with speed cubed.")
