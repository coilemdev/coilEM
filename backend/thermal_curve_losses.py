"""Allocate sampled map losses for a thermal step without fabricating a field history."""

from __future__ import annotations

import math

from backend.models.losses import LossPart, LossTable


def add_rotor_heat(table: LossTable, hysteresis: float, lamination: float, magnet: float, reason: str) -> LossTable:
    """Replace both rotor parts once. The input table's efficiency predates these losses."""
    if not all(math.isfinite(v) and v >= 0 for v in (hysteresis, lamination, magnet)):
        raise ValueError("Rotor and magnet heating require finite nonnegative losses.")
    replacements = {
        "rotor_iron": LossPart(key="rotor_iron", status="experimental", status_reason=reason,
                               loss_W=hysteresis + lamination, components_W=dict(hysteresis=hysteresis, lamination_eddy=lamination)),
        "magnets": LossPart(key="magnets", status="experimental", status_reason=reason, loss_W=magnet),
    }
    return _heat_table(table, replacements)


def _heat_table(table, replacements):
    parts = [replacements.get(p.key, p) for p in table.parts]
    return LossTable(speed_rpm=table.speed_rpm, winding_temperature_C=table.winding_temperature_C,
                     parts=parts, total_loss_W=sum(p.loss_W for p in parts if p.loss_W is not None),
                     efficiency_status_reason="Thermal inputs only. Efficiency requires the settled operating point.")
