"""Plain-words reasons for a thermal estimate the copper heat makes impossible.

``thermal_estimate`` reports a winding that never settles, or settles above
250 C, in one short sentence. This module rewrites those two reasons for the
person reading the Results card: how much copper loss the run has, how hot the
winding would get, and what they can change. It recomputes the same network,
so it changes no thermal number and no thermal computation identity.
"""

from __future__ import annotations

import math

from backend.models import IronLoss, LossBreakdown, LossTable, MotorConfig, WindingResistance
from backend.models.thermal import ThermalInputs, ThermalNetwork, ThermalResult
from backend.thermal_network import INSULATION_LIMIT_C, ThermalLoads, build_network, solve_copper_feedback, solve_network

NO_EQUILIBRIUM = "No stable thermal equilibrium"
TOO_HOT = "outside -50 to 250"
COPPER_NODES = ("winding", "end_winding")
COOLING_NAMES = {"still_air": "still air", "forced_air": "forced air", "liquid_jacket": "the liquid jacket"}


def _copper_reference(config, inputs, winding, losses, iron) -> ThermalNetwork:
    """The network ``thermal_estimate`` solves, with copper loss at its 20 C value."""
    reference = build_network(config, inputs, winding, losses, iron)
    copper = 3 * losses.phase_current_rms_A**2 * winding.phase_resistance_20C_ohm
    active = copper * winding.active_fraction
    return reference.model_copy(update={"heat_W": {**reference.heat_W, "winding": active + (losses.winding_ac_loss_W or 0),
                                                     "end_winding": copper - active}})


def _scaled(reference: ThermalNetwork, share: float) -> ThermalNetwork:
    return reference.model_copy(update={"heat_W": {
        **reference.heat_W, **{node: reference.heat_W[node] * share for node in COPPER_NODES}}})


def _settles_within(reference: ThermalNetwork, share: float, alpha: float, limit_C: float) -> bool:
    try:
        _, temperatures, *_ = solve_copper_feedback(_scaled(reference, share), alpha, COPPER_NODES)
    except ValueError:
        return False
    return max(temperatures[node] for node in COPPER_NODES) <= limit_C


def _current_share(reference: ThermalNetwork, alpha: float, limit_C: float) -> float | None:
    """Largest share of the copper loss that settles within the insulation limit.

    Copper loss goes with current squared, so the current scales with its root.
    Iron loss is held at the run's value; a lower current changes it a little.
    """
    if not _settles_within(reference, 1e-6, alpha, limit_C):
        return None  # Too hot even without copper loss: current is not the lever.
    low, high = 1e-6, 1.0
    for _ in range(50):
        middle = (low + high) / 2
        low, high = (middle, high) if _settles_within(reference, middle, alpha, limit_C) else (low, middle)
    return low


def _current(value: float, *, down: bool = False) -> str:
    """Three significant figures; a suggested current is rounded down so it errs cool."""
    if down and value > 0:
        step = 10 ** (math.floor(math.log10(value)) - 2)
        value = math.floor(value / step) * step
    return f"{value:.3g}"


def explain_unavailable(
    result: ThermalResult, config: MotorConfig, inputs: ThermalInputs, winding: WindingResistance,
    losses: LossBreakdown | LossTable | ThermalLoads, iron: IronLoss,
) -> ThermalResult:
    """Return ``result`` with a reason that says why and what to change, when copper heat is the cause."""
    reason = result.status_reason or ""
    if result.status != "unavailable" or not (NO_EQUILIBRIUM in reason or TOO_HOT in reason):
        return result
    try:
        if isinstance(losses, LossTable):
            losses = ThermalLoads.from_table(config, losses)
        reference = _copper_reference(config, inputs, winding, losses, iron)
        fixed, _, _ = solve_network(reference)
    except ValueError:
        return result
    copper = sum(reference.heat_W[node] for node in COPPER_NODES)
    hottest = max(fixed[node] for node in COPPER_NODES)
    cooling = COOLING_NAMES.get(inputs.cooling, "this cooling")
    if NO_EQUILIBRIUM in reason:
        text = [f"No stable thermal equilibrium at this current: the {copper:.0f} W of copper loss heats the winding "
                f"faster than {cooling} can carry it away. Even before the copper warms and its resistance rises, "
                f"the winding would reach about {hottest:.0f} °C, and warmer copper loses more."]
    else:
        text = [f"With {cooling} the winding would settle above 250 °C, past the -50 to 250 °C this estimate "
                f"supports. The {copper:.0f} W of copper loss would take it to about {hottest:.0f} °C even "
                f"before the copper warms and its resistance rises."]

    limit = INSULATION_LIMIT_C[inputs.insulation_class]
    # The fixed-temperature explanation includes AC heat. A different current
    # would need its own slot field, so offer a DC-only target only without AC.
    share = None if losses.winding_ac_loss_W else _current_share(
        reference, winding.temperature_coefficient_per_K, limit - inputs.hotspot_allowance_K)
    params = config.solve_params
    unit = "A" if params.excitation_mode != "sinusoidal" else f"A {params.current_amplitude_convention}"
    if share is not None and params.current_amplitude_A > 0:
        target = params.current_amplitude_A * math.sqrt(share)
        text.append(f"To get an estimate, lower the phase current: copper loss grows with its square, and about "
                    f"{_current(target, down=True)} {unit} instead of {_current(params.current_amplitude_A)} keeps the winding "
                    f"within class {inputs.insulation_class} ({limit:.0f} °C) with this cooling.")
    else:
        text.append("To get an estimate, lower the phase current: copper loss grows with its square.")
    if inputs.cooling == "still_air":
        text.append("Or, if the motor has a fan, prop wash or coolant, choose Forced air or Liquid jacket under "
                    "Solve → Thermal.")
    else:
        text.append("Or raise the heat-transfer values under Solve → Thermal, if your airflow or coolant supports them.")
    end_share = reference.heat_W["end_winding"] / copper if copper else 0
    if end_share > 0.5:
        text.append(f"Or cut the copper loss in the design: {end_share:.0%} of it is in the end turns, outside "
                    "the stack, so a shorter coil span or a longer stack helps.")
    else:
        text.append("Or cut the copper loss in the design: more copper in each slot, from a higher fill or "
                    "larger slots, lowers the winding resistance.")
    return result.model_copy(update={"status_reason": " ".join(text)})
