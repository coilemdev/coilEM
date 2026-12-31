"""One solved run at its own temperatures: the same current, with every loss and the efficiency where the parts settle.

A run uses the winding and magnet temperatures the user entered. Warm magnets
are weaker and warm copper has more resistance, so the motor at work gives less
torque and has another efficiency. This module starts from a run, estimates its
part temperatures, solves the field again with the magnets at theirs, and
repeats until the magnets stay within ``MAGNET_TOLERANCE_K`` of the temperature
their field was solved at. The last field is therefore a direct solve at the
settled temperature and not a value between two maps.

The winding needs no new solve: its temperature changes resistance and AC loss,
which ``settle_point`` works out for each field.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import Any, Literal

from pydantic import Field

from backend.loss_breakdown import operating_point_losses
from backend.magnet_temperature import GRADE_TEMPERATURE, magnet_temperature_unavailable_reason
from backend.models import IronLoss, LossBreakdown, LossTable, MotorConfig, RotorIronLoss
from backend.models.config import SolveOptionsConfig
from backend.models.thermal import ThermalInputs, ThermalModel, ThermalResult
from backend.models.winding_ac import WindingAcLoss
from backend.part_temperatures import PartTemperatures
from backend.solver_contract import SolveCancelledError
from backend.sweep_planning import loaded_sweep_plan
from backend.temperature_maps import at_temperature
from backend.thermal_rating import CoupledPoint, CouplingSettings, FieldAtPoint, SettledState, settle_point, withhold_efficiency
from backend.winding_resistance import winding_resistance

# Half a kelvin of the magnets is 0.06 % of the remanence of a neodymium grade.
MAGNET_TOLERANCE_K = 0.5
# Two or three are usual. The run itself is not counted: it is solved already.
MAX_FIELD_SOLVES = 6


class PointAtTemperature(ThermalModel):
    """The operating point with the parts at one set of temperatures."""

    winding_temperature_C: float
    magnet_temperature_C: float
    # Of the field, before the drag of iron, magnet and mechanical loss.
    torque_Nm: float
    shaft_torque_Nm: float
    input_power_W: float
    shaft_power_W: float
    efficiency_pct: float | None = None
    loss_table: LossTable


class RunningPoint(ThermalModel):
    kind: Literal["running_point"] = "running_point"
    schema_version: Literal[1] = 1
    status: Literal["experimental", "unavailable"]
    # Only "settled" has an efficiency at the running temperatures.
    state: SettledState
    status_reason: str
    inputs: ThermalInputs
    speed_rpm: float
    phase_current_rms_A: float
    # The run as it was solved: no value is recalculated.
    entered: PointAtTemperature
    running: PointAtTemperature | None = None
    thermal: ThermalResult | None = None
    # Fields solved after the run's own.
    field_solves: int = 0
    # The magnet temperature of each field, and where the magnets settle with it.
    magnet_steps_C: list[tuple[float, float]] = Field(default_factory=list)
    # Shown beside the two columns when their fields come from different meshers.
    mesher_note: str | None = None
    notes: list[str] = Field(default_factory=list)


def field_from_summary(config: MotorConfig, summary: Mapping[str, Any]) -> FieldAtPoint:
    """The field of a solved run, as the loop between losses and temperatures reads it."""

    torque, iron = summary.get("avg_torque_Nm"), summary.get("iron_loss")
    if isinstance(torque, bool) or not isinstance(torque, (int, float)) or not math.isfinite(torque):
        raise ValueError("The run has no torque.")
    if not iron or IronLoss.model_validate(iron).iron_loss_W is None:
        raise ValueError("The run has no stator iron loss. " + (dict(iron or {}).get("status_reason") or ""))
    rotor = None
    if config.solve_options is not None and config.solve_options.rotor_iron_loss:
        record = summary.get("rotor_iron_loss")
        rotor = RotorIronLoss.model_validate(record) if record else None
        if rotor is None or rotor.status == "unavailable" or rotor.rotor_iron_loss_W is None:
            raise ValueError("The requested rotor iron loss is missing, so its heat is unknown. " + ((rotor and rotor.status_reason) or ""))
        if rotor.magnets is not None and rotor.magnets.magnet_loss_W is None:
            raise ValueError("The magnet loss is missing, so its heat is unknown. " + (rotor.magnets.status_reason or ""))
    ac = summary.get("winding_ac_loss")
    return FieldAtPoint(config, float(torque), IronLoss.model_validate(iron), rotor,
                        WindingAcLoss.model_validate(ac).slot_field if ac else None)


def mesher_note(point: RunningPoint, result: Mapping[str, Any]) -> str | None:
    """What stands beside the two columns when an earlier mesher made the run as solved: its later fields are MagnetoMesh's."""

    metadata = result.get("solve_metadata")
    earlier = {"gmsh": "Gmsh", "triangle": "Triangle"}.get(metadata.get("mesher")) if isinstance(metadata, Mapping) else None
    if earlier is None or point.running is None or not point.field_solves:
        return None
    return (f"{earlier} meshed the run as solved, and MagnetoMesh its fields at the running temperatures. "
            "Part of each change can come from the mesh.")


def run_losses(config: MotorConfig, summary: Mapping[str, Any]) -> tuple[LossBreakdown, LossTable]:
    """The run's own losses and powers. Only a run saved without them has them worked out from its records."""

    recorded = summary.get("loss_breakdown")
    if recorded:
        losses = LossBreakdown.model_validate(recorded)
        table = LossTable.from_summary(dict(summary))
    else:
        field = field_from_summary(config, summary)
        ac = summary.get("winding_ac_loss")
        _, losses = operating_point_losses(config, field.torque_Nm, field.iron, rotor_iron_loss=field.rotor,
                                           winding_ac=WindingAcLoss.model_validate(ac) if ac else None)
        table = losses and LossTable.from_breakdown(losses, field.iron, field.rotor)
    if losses is None or table is None:
        raise ValueError("The run has no losses. Solve this operating point with Losses & efficiency first.")
    return losses, table


def running_solve_config(config: MotorConfig, magnet_C: float) -> MotorConfig:
    """The run again with the magnets at another temperature, and only the analyses its losses need.

    It keeps the run's rotor positions. Back-EMF and THD widen a Standard sweep to the full
    electrical cycle that the iron loss needs, so without them the plan has to ask for it.
    """

    options = (config.solve_options or SolveOptionsConfig()).model_copy(update=dict(
        torque_sweep=True, losses_efficiency=True, back_emf=False, cogging_torque=False, thd_analysis=False, torque_speed_envelope=False))
    design = at_temperature(config, magnet_C).model_copy(update={"solve_options": options})
    count, span_deg = loaded_sweep_plan(config)
    if loaded_sweep_plan(design) != (count, span_deg):
        sweep = dict(solve_quality="custom", rotor_sweep_range_deg=span_deg, rotor_step_deg=span_deg / count)
        design = design.model_copy(update={"solve_params": design.solve_params.model_copy(update=sweep)})
    return design


def _point(losses: LossBreakdown | CoupledPoint, table: LossTable, *, winding_C: float, magnet_C: float) -> PointAtTemperature:
    torque = losses.torque_Nm if isinstance(losses, CoupledPoint) else losses.electromagnetic_torque_Nm
    omega = table.speed_rpm * math.pi / 30
    return PointAtTemperature(
        winding_temperature_C=winding_C, magnet_temperature_C=magnet_C, torque_Nm=torque,
        shaft_torque_Nm=losses.shaft_power_W / omega if omega > 0 else torque, input_power_W=losses.input_power_W,
        shaft_power_W=losses.shaft_power_W, efficiency_pct=table.efficiency_pct, loss_table=table)


def _next_magnet_C(steps: list[tuple[float, float]]) -> float:
    """Where the magnets would settle on their own, from the last two fields when there are two."""

    solved, settles = steps[-1]
    if len(steps) > 1:
        before, settled_before = steps[-2]
        slope = (settles - settled_before) / (solved - before)
        # Warm magnets lose less in the iron, so the slope is small. A steep one comes from noise and is not used.
        if abs(slope) < 0.8:
            return solved + (settles - solved) / (1 - slope)
    return settles


def settle_running_point(
    config: MotorConfig, summary: Mapping[str, Any], inputs: ThermalInputs, *,
    solve: Callable[[MotorConfig], Any], settings: CouplingSettings | None = None,
    should_stop: Callable[[], bool] = lambda: False, progress: Callable[[str, int], None] = lambda stage, solves: None,
) -> RunningPoint:
    """The run at the temperatures its own losses give. The current, its angle and the speed are held.

    ``summary`` is the run's own. ``solve`` gives a solved run for a design.
    """

    losses, table = run_losses(config, summary)
    used = PartTemperatures.from_config(config)
    magnet_C, grade = used.used_C("magnets"), config.materials.magnet_grade
    result = RunningPoint(
        status="unavailable", state="unavailable", status_reason="Not calculated.", inputs=inputs, speed_rpm=losses.speed_rpm,
        phase_current_rms_A=losses.phase_current_rms_A,
        entered=_point(losses, table, winding_C=used.used_C("winding"), magnet_C=magnet_C))

    def stopped(state: SettledState, reason: str) -> RunningPoint:
        result.status, result.state, result.status_reason = "unavailable", state, reason
        return result

    if grade not in GRADE_TEMPERATURE:
        return stopped("unavailable", f"The strength of {grade} magnets at other temperatures is not known here. "
                                      f"It is for {', '.join(GRADE_TEMPERATURE)}.")
    try:
        field, winding = field_from_summary(config, summary), winding_resistance(config)
    except (ValueError, KeyError) as exc:
        return stopped("unavailable", str(exc))
    limit_C = GRADE_TEMPERATURE[grade].max_operating_C

    def too_hot(settles_C: float) -> str:  # noqa: N803 - the unit is part of the name
        return (f"The magnets would settle near {settles_C:.1f} C, above the {limit_C:g} C limit of {grade}, "
                "so the motor holds this point for a short time only.")

    at = dict(speed_rpm=losses.speed_rpm, current_peak_A=math.sqrt(2) * losses.phase_current_rms_A,
              gamma_deg=float(config.solve_params.current_angle_deg))
    while True:
        progress("Settling the temperatures", result.field_solves)
        point = settle_point(lambda _: field, inputs, winding, magnet_T=magnet_C, fixed_magnet_C=magnet_C,  # noqa: B023 - used at once
                             settings=settings, should_stop=should_stop, **at)
        if should_stop():
            raise SolveCancelledError("The calculation at running temperature was cancelled.")
        result.thermal = point.thermal
        if point.status == "unavailable":
            return stopped(point.state, point.status_reason)
        settles_C = point.thermal.nodes["magnets"].temperature_C
        if settles_C is None:
            return stopped("unavailable", point.thermal.nodes["magnets"].status_reason or "The magnets have no temperature estimate.")
        result.magnet_steps_C.append((magnet_C, settles_C))
        if abs(settles_C - magnet_C) <= MAGNET_TOLERANCE_K:
            if settles_C > limit_C and point.state == "settled":
                # The last field was solved within the limit, and the magnets end just above it.
                withhold_efficiency(point, "overheats", too_hot(settles_C))
            result.status, result.state, result.status_reason = "experimental", point.state, point.status_reason
            result.running = _point(point, point.loss_table, winding_C=point.winding_temperature_C, magnet_C=magnet_C)
            return result
        if result.field_solves == MAX_FIELD_SOLVES:
            return stopped("not_converged", f"The magnet temperature still moved by {abs(settles_C - magnet_C):.1f} K "
                                            f"after {MAX_FIELD_SOLVES} solves.")
        magnet_C = _next_magnet_C(result.magnet_steps_C)
        if reason := magnet_temperature_unavailable_reason(grade, magnet_C):
            return stopped("overheats", too_hot(magnet_C)) if magnet_C > limit_C else stopped("unavailable", reason)
        progress(f"Solving with the magnets at {magnet_C:.1f} C", result.field_solves + 1)
        design = running_solve_config(config, magnet_C)
        solved = solve(design).summary
        result.field_solves += 1
        try:
            field = field_from_summary(design, solved if isinstance(solved, Mapping) else solved.model_dump(mode="json"))
        except ValueError as exc:
            return stopped("unavailable", f"The solve with the magnets at {magnet_C:.1f} C cannot be used. {exc}")
