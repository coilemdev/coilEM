"""Losses and efficiency at the solved operating point (#138).

The solved torque is the electromagnetic torque; nothing here changes it.
Iron, magnet and mechanical loss act as a drag on the rotor, so

    P_shaft = T_em · ω − P_iron − P_mech      T_shaft = T_em − (P_iron + P_mech) / ω
    P_in    = P_shaft + P_copper + P_iron + P_mech = T_em · ω + P_copper

The AC loss of the winding (backend/winding_ac_loss.py) adds to P_copper when it is known.
The part of it that the magnets' field drives would in truth brake the rotor instead. The
total loss is the same, and T_shaft leaves that drag out.

Copper loss is 3 · I_rms² · R at the winding temperature, split between the
stack and the end turns by the mean turn length. Efficiency needs the iron
loss, so it is experimental like the iron loss, and unavailable when the iron
loss is, at standstill, or when the motor is not motoring.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from backend.mechanical_loss import mechanical_loss_at_speed, mechanical_loss_note
from backend.models import IronLoss, LossBreakdown, MotorConfig, RotorIronLoss, WindingResistance
from backend.models.winding_ac import WindingAcLoss
from backend.reference_models import reference_model
from backend.winding_resistance import winding_resistance

if TYPE_CHECKING:
    from backend.models.thermal import CopperFeedback


def phase_current_rms_a(config: MotorConfig) -> float:
    """RMS phase current of the solved excitation."""

    solve_params = config.solve_params
    if solve_params is None:
        return 0.0
    model = reference_model(config)
    fixed = model.fixed_phase_currents_a(config) if model and model.fixed_phase_currents_a else None
    if fixed is not None:
        # A reference case that holds fixed phase currents ignores the settings
        # below. Its copper loss is R * sum(i**2): report the RMS with that power.
        return math.sqrt(sum(i * i for i in fixed) / 3.0)
    amplitude = float(solve_params.current_amplitude_A)
    convention = solve_params.current_amplitude_convention
    if convention == "rms":
        return amplitude
    if convention == "plateau":
        # Ideal 120° six-step: each phase conducts the plateau current for two thirds of the period.
        return amplitude * math.sqrt(2.0 / 3.0)
    return amplitude / math.sqrt(2.0)


# For a run whose wire is set. Without a wire nobody asked for this loss.
AC_LEFT_OUT_REASON = "The AC loss of the winding is unavailable and left out, so this efficiency reads too high."


@dataclass(frozen=True)
class MapMagnetLoss:
    """Magnet loss read from a map, at the operating point's speed."""

    status: str
    status_reason: str
    magnet_loss_W: float | None = None


@dataclass(frozen=True)
class MapRotorLoss:
    """Rotor iron loss read from a map, at the operating point's speed. A RotorIronLoss belongs to one solved field history."""

    status_reason: str
    rotor_hysteresis_loss_W: float
    rotor_lamination_eddy_loss_W: float
    magnets: MapMagnetLoss | None = None
    status: str = "experimental"

    @property
    def rotor_iron_loss_W(self) -> float:
        return self.rotor_hysteresis_loss_W + self.rotor_lamination_eddy_loss_W


def operating_point_losses(
    config: MotorConfig,
    electromagnetic_torque_nm: float,
    iron_loss: IronLoss | None,
    *,
    rotor_iron_loss: RotorIronLoss | MapRotorLoss | None = None,
    winding_ac: WindingAcLoss | None = None,
    winding: WindingResistance | None = None,
    settled_copper: CopperFeedback | None = None,
) -> tuple[WindingResistance | None, LossBreakdown | None]:
    """The winding's resistance record and the loss breakdown, or None where they cannot be formed.

    ``winding``: that record, from a caller that has it already.
    ``settled_copper``: the copper loss of a thermal estimate, where the slots and the end turns each have their own
    temperature. It replaces the loss at the single winding temperature of ``config``.
    """

    try:
        winding = winding or winding_resistance(config)
    except (ValueError, KeyError):
        return None, None
    solve_params = config.solve_params
    if solve_params is None or not math.isfinite(electromagnetic_torque_nm):
        return winding, None

    speed_rpm = float(solve_params.rated_speed_rpm)
    omega = 2.0 * math.pi * speed_rpm / 60.0
    current_rms = phase_current_rms_a(config)
    resistance = winding.phase_resistance_ohm
    copper = 3.0 * current_rms**2 * resistance
    copper_active = copper * winding.active_fraction
    if settled_copper is not None:
        resistance = settled_copper.phase_resistance_ohm
        copper, copper_active = settled_copper.copper_loss_W, settled_copper.copper_active_loss_W
    iron_available = iron_loss is not None and iron_loss.status != "unavailable" and iron_loss.iron_loss_W is not None
    iron = iron_loss.iron_loss_W if iron_available else None
    rotor_available = rotor_iron_loss is not None and rotor_iron_loss.status != "unavailable"
    rotor = rotor_iron_loss.rotor_iron_loss_W if rotor_available else None
    entered = float(solve_params.mechanical_loss_W or 0.0)
    reference = solve_params.mechanical_reference_speed_rpm
    share = solve_params.mechanical_air_drag_share
    mechanical = mechanical_loss_at_speed(entered, speed_rpm, reference, share)
    magnets = rotor_iron_loss.magnets if rotor_iron_loss is not None else None
    magnet = magnets.magnet_loss_W if magnets is not None else None
    drag = (iron or 0.0) + (rotor or 0.0) + (magnet or 0.0) + mechanical
    electromagnetic_power = electromagnetic_torque_nm * omega
    shaft_power = electromagnetic_power - drag
    # Counted with the copper loss, on the supply side (see the module's text).
    winding_ac_w = winding_ac.winding_ac_loss_W if winding_ac is not None else None
    total = copper + drag + (winding_ac_w or 0.0)
    input_power = shaft_power + total

    efficiency = None
    if speed_rpm <= 0:
        reason = "Efficiency needs a nonzero speed."
    elif electromagnetic_torque_nm <= 0:
        reason = "Efficiency is reported for motoring, with positive torque."
    elif not iron_available:
        reason = "Efficiency needs the iron loss. " + (iron_loss.status_reason if iron_loss and iron_loss.status_reason else "")
    elif rotor_iron_loss is not None and not rotor_available:
        reason = "Efficiency needs the requested rotor iron loss. " + (rotor_iron_loss.status_reason or "")
    elif magnets is not None and magnet is None:
        reason = "Efficiency needs the magnet loss that goes with the rotor iron loss. " + magnets.status_reason
    elif shaft_power <= 0 or input_power <= 0:
        reason = "The losses exceed the electromagnetic power at this operating point."
    else:
        efficiency = 100.0 * shaft_power / input_power
        others = [name for name, value in (("magnet loss", magnet), ("AC winding loss", winding_ac_w)) if value is not None]
        reason = ("Uses experimental stator and rotor iron loss" if rotor_available else "Uses the experimental iron loss") + "".join(
            f", {name}" for name in others[:-1]) + "".join(f" and {name}" for name in others[-1:]) + "."
        if winding.wire_source == "specified" and winding_ac is not None and winding_ac_w is None:
            reason += " " + AC_LEFT_OUT_REASON

    breakdown = LossBreakdown(
        speed_rpm=speed_rpm,
        phase_current_rms_A=current_rms,
        electromagnetic_torque_Nm=electromagnetic_torque_nm,
        shaft_torque_Nm=electromagnetic_torque_nm - drag / omega if omega > 0 else electromagnetic_torque_nm,
        electromagnetic_power_W=electromagnetic_power,
        phase_resistance_ohm=resistance,
        winding_temperature_C=winding.winding_temperature_C,
        copper_loss_W=copper,
        copper_active_loss_W=copper_active,
        copper_end_winding_loss_W=copper - copper_active,
        winding_ac_loss_W=winding_ac_w,
        winding_skin_loss_W=winding_ac.winding_skin_loss_W if winding_ac is not None else None,
        winding_proximity_loss_W=winding_ac.winding_proximity_loss_W if winding_ac is not None else None,
        winding_ac_loss_status=winding_ac.status if winding_ac is not None else None,
        winding_ac_loss_status_reason=" ".join([winding_ac.status_reason, *winding_ac.notes]) if winding_ac is not None else None,
        iron_loss_W=iron,
        iron_hysteresis_loss_W=iron_loss.iron_hysteresis_loss_W if iron_available else None,
        iron_eddy_loss_W=iron_loss.iron_eddy_loss_W if iron_available else None,
        iron_loss_status=iron_loss.status if iron_available else "unavailable",
        iron_loss_status_reason=iron_loss.status_reason if iron_loss is not None else "No iron-loss estimate for this run.",
        rotor_iron_loss_W=rotor,
        rotor_hysteresis_loss_W=rotor_iron_loss.rotor_hysteresis_loss_W if rotor_available else None,
        rotor_lamination_eddy_loss_W=rotor_iron_loss.rotor_lamination_eddy_loss_W if rotor_available else None,
        rotor_iron_loss_status=rotor_iron_loss.status if rotor_iron_loss is not None else None,
        rotor_iron_loss_status_reason=rotor_iron_loss.status_reason if rotor_iron_loss is not None else None,
        magnet_loss_W=magnet,
        magnet_loss_status=magnets.status if magnets is not None else None,
        magnet_loss_status_reason=magnets.status_reason if magnets is not None else None,
        loss_scope=("stator_and_rotor" if iron_available else "rotor_only") if rotor_available else "stator_only",
        mechanical_loss_W=mechanical,
        mechanical_loss_status_reason=mechanical_loss_note(reference, share) if entered and reference is not None else None,
        total_loss_W=total,
        shaft_power_W=shaft_power,
        input_power_W=input_power,
        efficiency_pct=efficiency,
        efficiency_status="experimental" if efficiency is not None else "unavailable",
        efficiency_status_reason=reason.strip(),
    )
    return winding, breakdown


def iron_loss_density_on_plot(
    density: dict | None,
    triangles: list,
    regions: list,
    key: str = "w_per_kg",
) -> tuple[list[float | None], float] | None:
    """Spread the reference frame's W/kg over the field_line_plot mesh, or None when they do not match.

    key picks the total ("w_per_kg"), "hysteresis_w_per_kg" or "eddy_w_per_kg".
    """

    if not isinstance(density, dict):
        return None
    indices, values = density.get("element_index"), density.get(key)
    if not isinstance(indices, list) or not isinstance(values, list) or len(indices) != len(values) or not indices:
        return None
    if len(regions) != len(triangles):
        return None
    element: list[float | None] = [None] * len(triangles)
    for index, value in zip(indices, values):
        if not isinstance(index, int) or not 0 <= index < len(triangles):
            return None
        if not str(regions[index]).startswith("stator"):
            return None
        element[index] = float(value)
    return element, max(values)
