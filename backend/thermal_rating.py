"""Steady-state EM/thermal coupling and constrained torque search (#22)."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from pydantic import Field

from backend.benchmark_suite.temperature_metrics import InterpolationAcceptance, pass_band
from backend.drive_performance import MapModel
from backend.flux_linkage_map import point_config
from backend.loss_breakdown import MapMagnetLoss, MapRotorLoss, operating_point_losses
from backend.magnet_temperature import GRADE_TEMPERATURE
from backend.models import DriveLimits, IronLoss, LossTable, MotorConfig, RotorIronLoss, WindingResistance
from backend.models.slot_field import SlotFieldHarmonics
from backend.models.thermal import ThermalInputs, ThermalModel, ThermalResult
from backend.part_temperatures import PartTemperatures
from backend.solver_contract import SolveCancelledError
from backend.temperature_maps import (
    TemperatureMapBracket,
    at_temperature,
    hot_map_weight,
    interpolate_temperature_map,
    interpolated_slot_field,
)
from backend.thermal_curve_losses import add_rotor_heat
from backend.thermal_guidance import NO_EQUILIBRIUM, TOO_HOT
from backend.thermal_network import ThermalPathCache, thermal_estimate
from backend.thermal_targets import RunningMap, running_column
from backend.winding_ac_loss import NO_WIRE_REASON, winding_ac_loss_record
from backend.winding_resistance import winding_at_temperature, winding_resistance

# Whether an operating point has an efficiency at its running temperature. Only "settled" has one.
#   settled        temperatures and losses agree, and every part is within its temperature limit
#   overheats      no balance exists, or a part would settle above its limit: the point holds for a short time only
#   not_converged  the repetition reached its limit first
#   outside_maps   the current, current angle or magnet temperature is outside the solved maps
#   unavailable    an input or a loss is missing
SettledState = Literal["settled", "overheats", "not_converged", "outside_maps", "unavailable"]


def hot_map_default_C(magnet_grade: str) -> float:
    """The hot map's temperature when none is given: the grade's highest operating temperature.

    A hot map below the grade's limit ends the curve at the map instead of at
    the magnets' own limit; one above it solves temperatures the magnets may
    not reach. 80 C for a grade without a recorded limit.
    """
    grade = GRADE_TEMPERATURE.get(magnet_grade)
    return float(grade.max_operating_C) if grade else 80.0


class CouplingSettings(ThermalModel):
    tolerance_K: float = Field(default=0.1, gt=0, le=5)
    max_iterations: int = Field(default=50, ge=1, le=500)
    relaxation: float = Field(default=0.5, gt=0, le=1)


class CoupledPoint(ThermalModel):
    status: Literal["experimental", "unavailable"]
    status_reason: str
    # None on a record saved before 0.8.0.
    state: SettledState | None = None
    speed_rpm: float
    current_peak_A: float
    gamma_deg: float
    torque_Nm: float | None = None
    phase_voltage_peak_V: float | None = None
    winding_temperature_C: float | None = None
    magnet_temperature_C: float | None = None
    thermal: ThermalResult | None = None
    iterations: int = 0
    temperature_residual_K: float | None = None
    relaxation: float
    temperature_history: list[dict] = Field(default_factory=list)
    copper_loss_W: float | None = None
    iron_loss_W: float | None = None
    # Every loss at the settled temperatures. It has an efficiency only when the state is "settled".
    loss_table: LossTable | None = None
    input_power_W: float | None = None
    shaft_power_W: float | None = None
    efficiency_pct: float | None = None
    verification_status: Literal["PASS", "FAIL", "NOT_COMPARED"] = "NOT_COMPARED"
    verification_reason: str = "Final operating point has not been re-solved directly."
    verification_metrics: dict[str, float] = Field(default_factory=dict)


class ThermalRatingPoint(ThermalModel):
    speed_rpm: float
    status: Literal["experimental", "unavailable"]
    status_reason: str
    limiting_constraint: str
    point: CoupledPoint | None = None
    user_magnet_case: CoupledPoint | None = None


class ThermalRating(ThermalModel):
    kind: Literal["thermally_limited_rating"] = "thermally_limited_rating"
    status: Literal["experimental"] = "experimental"
    status_reason: str
    inputs: ThermalInputs
    limits: DriveLimits
    coupling: CouplingSettings
    control: Literal["mtpa", "least_loss"]
    source_scope_keys: tuple[str, str]
    points: list[ThermalRatingPoint]
    running_map: RunningMap | None = None
    acceptance_status: str = "NOT_COMPARED"
    cancelled: bool = False
    notes: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class PointFields:
    """What the two solved maps say at one current and current angle, at the maps' own speed."""

    maps: BracketFields
    cold: dict[str, float]
    hot: dict[str, float]
    cold_slot: SlotFieldHarmonics | None
    hot_slot: SlotFieldHarmonics | None

    def at(self, weight: float) -> tuple[dict[str, float], SlotFieldHarmonics | None]:
        """Between the maps, at the hot map's share. The lookup is linear in the map's values, so this is the lookup in the map between them."""

        return ({name: (1 - weight) * value + weight * self.hot[name] for name, value in self.cold.items() if name in self.hot},
                interpolated_slot_field(self.cold_slot, self.hot_slot, weight))


@dataclass(frozen=True)
class BracketFields:
    """The two solved maps as lookups, and the design's winding. One serves every point of a search."""

    cold: MapModel
    hot: MapModel
    winding: WindingResistance
    paths: ThermalPathCache = field(default_factory=ThermalPathCache, compare=False, repr=False)

    @classmethod
    def of(cls, bracket: TemperatureMapBracket) -> BracketFields:
        try:
            winding = winding_resistance(bracket.design)
        except (ValueError, KeyError) as exc:
            raise ValueError(f"The winding resistance of this design cannot be formed: {exc}") from exc
        return cls(MapModel.from_map(bracket.low), MapModel.from_map(bracket.high), winding)

    def point(self, current_peak_A: float, gamma_deg: float) -> PointFields:
        at = np.array(current_peak_A), np.array(gamma_deg)
        cold, hot = ({name: float(value) for name, value in model.sample_points(*at).items()} for model in (self.cold, self.hot))
        return PointFields(self, cold, hot, *(model.slot_field_record(current_peak_A, gamma_deg) for model in (self.cold, self.hot)))

    def rotor_loss(self, values: dict[str, float], ratio: float) -> MapRotorLoss | None:
        """The rotor iron and magnet loss at ``ratio`` times the maps' speed. None when the design does not ask for them.

        Hysteresis grows with the speed, and eddy currents in the steel and in the magnets with its square.
        """

        both = (self.cold, self.hot)
        if not any(model.rotor_loss_requested for model in both):
            return None
        if not all(model.rotor_loss_available for model in both):
            raise ValueError("The requested rotor iron loss is missing at one or more map points, so its heat is unknown.")
        magnets = None
        if any(model.magnet_loss_recorded for model in both):
            if not all(model.magnet_loss_available for model in both):
                raise ValueError("The magnet loss is missing at one or more map points, so its heat is unknown.")
            magnets = MapMagnetLoss("experimental", "Read from the two solved maps and scaled with the speed squared.", values["magnet"] * ratio**2)
        # The curve through the points can dip below zero beside a point with almost no loss.
        return MapRotorLoss("Read from the two solved maps and scaled to this speed.",
                            max(0.0, values["rotor_h"]) * ratio, max(0.0, values["rotor_e"]) * ratio**2, magnets)


class PointStop(ValueError):
    """The field gives no answer at this point. ``state`` says of which kind."""

    def __init__(self, state: SettledState, reason: str) -> None:
        super().__init__(reason)
        self.state = state


@dataclass(frozen=True)
class FieldAtPoint:
    """What the field of a motor gives at one magnet temperature: from two maps, or from a solve at that temperature."""

    # The design at this current, current angle, speed and magnet temperature.
    config: MotorConfig
    torque_Nm: float
    iron: IronLoss
    rotor: RotorIronLoss | MapRotorLoss | None = None
    slot_field: SlotFieldHarmonics | None = None
    whole_cycle: bool = True
    # The d and q flux linkage, for the phase voltage.
    flux_linkage_dq_Wb: tuple[float, float] | None = None


def coupled_point(
    bracket: TemperatureMapBracket, inputs: ThermalInputs, *, speed_rpm: float,
    current_peak_A: float, gamma_deg: float, settings: CouplingSettings | None = None,
    fixed_magnet_C: float | None = None, should_stop=lambda: False, fields: BracketFields | None = None,
) -> CoupledPoint:
    """One current, current angle and speed, with losses and temperatures that agree.

    Each pass reads the field at the magnet temperature, works out every loss at
    the winding temperature, and estimates new temperatures from them. The
    current is held, so the torque follows the magnets. There is no field solve
    in the loop, and no value outside the two maps. A search over many points
    gives ``fields``, which is the same for all of them.
    """

    settings = settings or CouplingSettings()
    at = dict(speed_rpm=speed_rpm, current_peak_A=current_peak_A, gamma_deg=gamma_deg)
    low_C, high_C = bracket.low.magnet_temperature_C, bracket.high.magnet_temperature_C
    if (not all(math.isfinite(value) for value in (speed_rpm, current_peak_A, gamma_deg))
            or speed_rpm < 0 or not 0 <= current_peak_A <= bracket.low.current_peak_A[-1]
            or not bracket.low.gamma_deg[0] <= gamma_deg <= bracket.low.gamma_deg[-1]):
        return _no_point(at, settings, "outside_maps", "Operating point outside the speed/current/angle domain.")
    try:
        fields = fields or BracketFields.of(bracket)
        point_fields = fields.point(current_peak_A, gamma_deg)
    except ValueError as exc:
        return _no_point(at, settings, "unavailable", str(exc))
    model = fields.cold
    ratio = speed_rpm / model.reference_frequency_Hz * model.pole_pairs / 60

    def weight_at(magnet_T: float) -> float:
        try:
            return hot_map_weight(bracket, magnet_T)
        except ValueError as exc:
            # Above both the hot map and the magnets' own limit the magnets overheat. Otherwise only the maps end here.
            grade = GRADE_TEMPERATURE.get(bracket.design.materials.magnet_grade)
            too_hot = fixed_magnet_C is None and grade is not None and magnet_T > max(high_C, grade.max_operating_C)
            raise PointStop("overheats" if too_hot else "outside_maps", str(exc)) from exc

    def field_at(magnet_T: float) -> FieldAtPoint:
        values, slot_field = point_fields.at(weight_at(magnet_T))
        if not (fields.cold.iron_loss_available and fields.hot.iron_loss_available) or min(values["stator_h"], values["stator_e"]) < 0:
            raise PointStop("unavailable", "Stator iron-loss data unavailable or interpolated loss is negative.")
        # Stator iron on its own: the rotor's loss heats another part.
        iron_h, iron_e = values["stator_h"] * ratio, values["stator_e"] * ratio**2
        config = at_temperature(bracket.design, magnet_T)
        config = config.model_copy(update={"solve_params": config.solve_params.model_copy(update={
            "rated_speed_rpm": int(round(speed_rpm)), "current_amplitude_A": current_peak_A,
            "current_amplitude_convention": "peak", "current_angle_deg": gamma_deg,
        })})
        # Ephemeral adapter for the existing loss allocator: maps retain
        # watt totals, not mass/material validation provenance. The required
        # placeholder mass/caps are never copied into CoupledPoint/ThermalResult.
        iron = IronLoss(status="experimental", steel=config.materials.stator_steel,
            electrical_frequency_Hz=model.reference_frequency_Hz, iron_loss_W=iron_h + iron_e,
            iron_hysteresis_loss_W=iron_h, iron_eddy_loss_W=iron_e, stator_iron_mass_kg=1,
            validated_max_frequency_Hz=1000, validated_max_flux_density_T=1.5)
        return FieldAtPoint(config, values["torque"], iron, fields.rotor_loss(values, ratio), slot_field,
                            flux_linkage_dq_Wb=(values["lambda_d"], values["lambda_q"]))

    return settle_point(
        field_at, inputs, fields.winding, path_cache=fields.paths, settings=settings, fixed_magnet_C=fixed_magnet_C,
        should_stop=should_stop, check_magnet_C=weight_at,
        magnet_T=fixed_magnet_C if fixed_magnet_C is not None else min(max(inputs.ambient_C, low_C), high_C), **at)


def _no_point(at: dict[str, float], settings: CouplingSettings, state: SettledState, reason: str, history=(), thermal=None) -> CoupledPoint:
    return CoupledPoint(**at, relaxation=settings.relaxation, status="unavailable", status_reason=reason, state=state,
        thermal=thermal, iterations=len(history), temperature_history=list(history),
        temperature_residual_K=history[-1]["residual_K"] if history else None)


def settle_point(
    field_at: Callable[[float], FieldAtPoint], inputs: ThermalInputs, winding_record: WindingResistance, *, speed_rpm: float,
    current_peak_A: float, gamma_deg: float, magnet_T: float, settings: CouplingSettings | None = None,
    fixed_magnet_C: float | None = None, should_stop=lambda: False, check_magnet_C: Callable[[float], object] = lambda magnet_T: None,
    path_cache: ThermalPathCache | None = None,
) -> CoupledPoint:
    """The loop between losses and temperatures, for a field that ``field_at`` gives at any magnet temperature.

    ``fixed_magnet_C`` holds the magnets there. The estimate then still says where they would settle.
    ``check_magnet_C`` raises ``PointStop`` where there is no field. The loop ends up to its tolerance
    away from the last field, so the temperature it ends at is checked too.
    """

    settings = settings or CouplingSettings()
    history: list[dict] = []
    at = dict(speed_rpm=speed_rpm, current_peak_A=current_peak_A, gamma_deg=gamma_deg)

    def none(state: SettledState, reason, thermal=None):
        return _no_point(at, settings, state, reason, history, thermal)

    winding_T = inputs.ambient_C
    last_residual = math.inf
    growing = 0
    thermal = None
    for iteration in range(1, settings.max_iterations + 1):
        if should_stop():
            return none("unavailable", "Thermal calculation cancelled.")
        try:
            field = field_at(magnet_T)
            config = PartTemperatures(winding_C=winding_T, basis="running").apply_to(field.config)
            winding = winding_at_temperature(winding_record, winding_T)
            winding_ac = winding_ac_loss_record(config, winding, field.slot_field, whole_cycle=field.whole_cycle)
            parts = dict(winding=winding, rotor_iron_loss=field.rotor, winding_ac=winding_ac)
            _, losses = operating_point_losses(config, field.torque_Nm, field.iron, **parts)
            if losses is None:
                return none("unavailable", "Winding resistance or loss inputs are unavailable.")
            thermal = thermal_estimate(config, inputs, winding, LossTable.from_breakdown(losses, field.iron, winding=winding),
                                       with_copper_feedback=True, path_cache=path_cache)
            if thermal.status == "unavailable":
                hot = any(sign in (thermal.status_reason or "") for sign in (NO_EQUILIBRIUM, TOO_HOT))
                return none("overheats" if hot else "unavailable", thermal.status_reason, thermal)
            new_winding = thermal.nodes["winding"].temperature_C
            new_magnet = thermal.nodes["magnets"].temperature_C
            if new_magnet is None and fixed_magnet_C is None:
                return none("unavailable", thermal.nodes["magnets"].status_reason, thermal)
            target_magnet = fixed_magnet_C if fixed_magnet_C is not None else new_magnet
            residual = max(abs(new_winding - winding_T), abs(target_magnet - magnet_T))
            history.append(dict(iteration=iteration, winding_C=new_winding, magnet_C=new_magnet, residual_K=residual))
            if max(new_winding, target_magnet) > 1000 or (iteration > 6 and residual > last_residual * 1.2):
                growing += 1
            else:
                growing = 0
            if growing >= 3 or max(new_winding, target_magnet) > 1000:
                return none("overheats", "No stable thermal equilibrium: temperature growth/runaway through R(T).", thermal)
            if residual <= settings.tolerance_K:
                check_magnet_C(target_magnet)
                voltage = None
                if field.flux_linkage_dq_Wb is not None:
                    lambda_d, lambda_q = field.flux_linkage_dq_Wb
                    angle = math.radians(gamma_deg)
                    i_d, i_q = -current_peak_A * math.sin(angle), current_peak_A * math.cos(angle)
                    omega = speed_rpm * 2 * math.pi / 60 * (config.rotor.pole_count // 2)
                    resistance = thermal.copper_feedback.phase_resistance_ohm
                    voltage = math.hypot(resistance * i_d - omega * lambda_q, resistance * i_q + omega * lambda_d)
                # The copper of the slots and the end turns, each at its own temperature.
                _, losses = operating_point_losses(config, field.torque_Nm, field.iron, settled_copper=thermal.copper_feedback, **parts)
                point = CoupledPoint(**at, relaxation=settings.relaxation, status="experimental", state="settled",
                    status_reason=_settled_reason(thermal), torque_Nm=field.torque_Nm, phase_voltage_peak_V=voltage,
                    winding_temperature_C=new_winding, magnet_temperature_C=target_magnet,
                    thermal=thermal, iterations=iteration, temperature_residual_K=residual,
                    temperature_history=history, copper_loss_W=losses.copper_loss_W, iron_loss_W=field.iron.iron_loss_W,
                    input_power_W=losses.input_power_W, shaft_power_W=losses.shaft_power_W)
                hot, why = _parts_over_limit(point), None
                if hot:
                    point.state = "overheats"
                    why = f"The {' and '.join(hot)} would settle above the temperature limit, so the motor holds this point for a short time only."
                elif winding_ac.winding_ac_loss_W is None and winding_ac.status_reason != NO_WIRE_REASON:
                    # Without a wire the loss is left out and named, as in a run. With one, its heat has to be known.
                    point.state = "unavailable"
                    why = f"The AC loss of the winding is unknown here, so its heat is missing too. {winding_ac.status_reason}"
                if why:
                    point.status_reason += " " + why
                    losses = losses.model_copy(update=dict(efficiency_pct=None, efficiency_status="unavailable", efficiency_status_reason=why))
                point.loss_table = LossTable.from_breakdown(
                    losses.model_copy(update=dict(winding_temperature_C=new_winding)), field.iron, winding=winding)
                point.efficiency_pct = point.loss_table.efficiency_pct
                return point
            winding_T += settings.relaxation * (new_winding - winding_T)
            magnet_T += settings.relaxation * (target_magnet - magnet_T)
            last_residual = residual
        except PointStop as stop:
            return none(stop.state, str(stop), thermal)
        except (ValueError, KeyError) as exc:
            return none("unavailable", str(exc), thermal)
    return none("not_converged", "Thermal iteration failed to converge within its iteration limit.", thermal)


def _settled_reason(thermal: ThermalResult) -> str:
    """What the estimate rests on, and which losses are not in it."""

    names = dict(winding_ac="the AC loss of the winding", rotor_iron="the rotor's iron loss", magnets="the eddy-current loss of the magnets")
    left_out = [names[key] for key in thermal.omitted_losses if key in names]
    return "Coupled experimental estimate under entered heat assumptions." + (
        f" It leaves out {', '.join(left_out[:-1])}{' and ' if left_out[:-1] else ''}{left_out[-1]}, so the parts run hotter than it says."
        if left_out else "")


def _margin_K(point: CoupledPoint, name: str) -> float | None:
    """How far a part is below its temperature limit. None when it has no limit."""

    node = point.thermal.nodes[name]
    # The magnets' temperature can be one the user holds, which their node does not have.
    return node.limit_C - point.magnet_temperature_C if name == "magnets" and node.limit_C is not None else node.margin_K


def _parts_over_limit(point: CoupledPoint) -> list[str]:
    names = dict(winding="winding", end_winding="end turns", magnets="magnets")
    return [text for name, text in names.items() if (margin := _margin_K(point, name)) is not None and margin < 0]


def _constraints(point: CoupledPoint, limits: DriveLimits):
    if point.status == "unavailable":
        return [point.status_reason]
    violated = []
    if point.phase_voltage_peak_V > limits.winding_voltage_limit_peak_V:
        violated.append("voltage")
    for name in ("winding", "end_winding", "magnets"):
        margin = _margin_K(point, name)
        if margin is None:
            violated.append("missing temperature limit: " + name)
        elif margin < 0:
            violated.append("temperature: " + name)
    return violated


def thermal_rating(
    bracket: TemperatureMapBracket, inputs: ThermalInputs, limits: DriveLimits, *,
    coupling: CouplingSettings | None = None, control: Literal["mtpa", "least_loss"] = "mtpa",
    speed_samples: int = 13, current_samples: int = 9, angle_samples: int = 10,
    user_magnet_C: float | None = None, acceptance: InterpolationAcceptance | None = None,
    direct_solve=None, should_stop=lambda: False, progress=None, running_torque_points: int = 0,
) -> ThermalRating:
    """Greatest feasible sampled torque, with three local grid refinements.

    This is a bounded numerical search, not a proof of a global optimum. At a
    torque tie, MTPA selects lower current; least-loss selects lower losses.
    Every final point can be re-solved directly, outside the coupling loop.
    """

    if control not in ("mtpa", "least_loss") or min(speed_samples, current_samples, angle_samples) < 2:
        raise ValueError("Invalid control strategy or search grid")
    coupling = coupling or CouplingSettings()
    current_caps = {"drive peak": limits.peak_winding_current_A, "map domain": bracket.low.current_peak_A[-1]}
    if limits.continuous_winding_current_A is not None:
        current_caps["drive continuous"] = limits.continuous_winding_current_A
    cap = min(current_caps.values())
    current_limit = "current: " + " + ".join(name for name, value in current_caps.items() if value == cap)
    rows = []
    cancelled = False
    fields = BracketFields.of(bracket)
    running = None
    if running_torque_points:
        if not 2 <= running_torque_points <= 41:
            raise ValueError("A running map needs 2 to 41 torque targets.")
        peak = min(limits.peak_winding_current_A, bracket.low.current_peak_A[-1])
        # A lower drive current than the solved map should still get a usable torque axis.
        currents, angles = np.meshgrid(np.linspace(0, peak, current_samples),
                                       np.linspace(bracket.low.gamma_deg[0], bracket.low.gamma_deg[-1], angle_samples))
        top = max(float(np.max(model.sample_points(currents, angles)["torque"])) for model in (fields.cold, fields.hot))
        if top > 0:
            running = RunningMap(
                torque_Nm=np.linspace(0, top, running_torque_points + 1)[1:].tolist(), columns=[],
                notes=["Each cell targets electromagnetic torque after the winding and magnets settle.",
                       "The search ranks current angles by estimated current or heat, then checks the actual point.",
                       "A short-time point has no running efficiency. No duration is inferred."])
    # The native motor contract uses integer rpm. Search and report the same
    # bounded integer speeds that final direct verification will solve.
    speeds = [float(min(math.floor(limits.max_speed_rpm), round(speed)))
              for speed in np.linspace(0, limits.max_speed_rpm, speed_samples)]
    for index, rpm in enumerate(speeds):
        if should_stop():
            cancelled = True
            rows.extend(ThermalRatingPoint(speed_rpm=float(speed), status="unavailable",
                status_reason="Thermal rating cancelled.", limiting_constraint="cancelled")
                for speed in speeds[index:])
            break
        feasible, failures = [], []
        unknown_heat = None
        cache = {}

        def evaluate(current, gamma):
            nonlocal unknown_heat
            key = (round(float(current), 8), round(float(gamma), 8))
            if key in cache:
                return cache[key]
            point = coupled_point(bracket, inputs, speed_rpm=float(rpm), current_peak_A=key[0], gamma_deg=key[1],
                                  settings=coupling, should_stop=should_stop, fields=fields)
            cache[key] = point
            problems = _constraints(point, limits)
            if problems:
                failures.extend(problems)
            elif point.torque_Nm > 1e-9 and point.state == "unavailable":
                # Its temperatures lack a heat the design has, so they do not show that the limits hold.
                # The first reason stands for all: the strand's size in skin depths differs from point to point.
                unknown_heat = unknown_heat or point.loss_table.efficiency_status_reason
            elif point.torque_Nm > 1e-9:
                feasible.append(point)
            return point

        for current in np.linspace(0, cap, current_samples):
            for gamma in np.linspace(bracket.low.gamma_deg[0], bracket.low.gamma_deg[-1], angle_samples):
                evaluate(current, gamma)
        dc, da = cap / (current_samples - 1), (bracket.low.gamma_deg[-1] - bracket.low.gamma_deg[0]) / (angle_samples - 1)

        def score(point):
            # Additional user heat is the same for every candidate. The network also
            # accounts for the separate equilibrium resistances of both winding nodes.
            tie = -point.thermal.total_heat_W if control == "least_loss" else -point.current_peak_A
            return (round(point.torque_Nm, 6), tie)

        for _ in range(3):
            if not feasible:
                break
            best = max(feasible, key=score)
            for current in np.linspace(max(0, best.current_peak_A - dc), min(cap, best.current_peak_A + dc), 5):
                for gamma in np.linspace(max(bracket.low.gamma_deg[0], best.gamma_deg - da), min(bracket.low.gamma_deg[-1], best.gamma_deg + da), 5):
                    evaluate(current, gamma)
            dc /= 2
            da /= 2
        if not feasible:
            if unknown_heat:
                failures.insert(0, unknown_heat)
            reason = "; ".join(dict.fromkeys(failures)) or "No positive feasible torque in the sampled domain."
            rows.append(ThermalRatingPoint(speed_rpm=float(rpm), status="unavailable", status_reason=reason, limiting_constraint=reason))
        else:
            best = max(feasible, key=score)
            # Name the closest active constraint in normalized headroom units.
            margins = {current_limit: (cap - best.current_peak_A) / max(cap, 1e-9),
                       "voltage": 1 - best.phase_voltage_peak_V / (limits.winding_voltage_limit_peak_V)}
            for name in ("winding", "end_winding", "magnets"):
                node = best.thermal.nodes[name]
                margins["temperature: " + name] = node.margin_K / max(abs(node.limit_C - inputs.ambient_C), 1)
            limiting = min(margins, key=margins.get)
            if direct_solve is not None:
                try:
                    verify_limiting_point(bracket, inputs, limits, best, direct_solve)
                except SolveCancelledError:
                    # A cancel during the direct check ends the rating as a cancel between speeds does.
                    cancelled = True
                    rows.extend(ThermalRatingPoint(speed_rpm=float(speed), status="unavailable",
                        status_reason="Thermal rating cancelled.", limiting_constraint="cancelled")
                        for speed in speeds[index:])
                    break
            sensitivity = None if user_magnet_C is None else coupled_point(bracket, inputs, speed_rpm=float(rpm),
                current_peak_A=best.current_peak_A, gamma_deg=best.gamma_deg, settings=coupling, fixed_magnet_C=user_magnet_C)
            rows.append(ThermalRatingPoint(speed_rpm=float(rpm), status=best.status, status_reason=best.status_reason,
                                           limiting_constraint=limiting, point=best, user_magnet_case=sensitivity))
        if running is not None and rpm > 0:
            # The rating uses the continuous drive current. Add the rest of
            # the drive range only after choosing and checking the curve.
            samples = dict(cache)

            def at_current(current, angle):
                key = (round(float(current), 8), round(float(angle), 8))
                if key not in samples:
                    samples[key] = coupled_point(bracket, inputs, speed_rpm=rpm, current_peak_A=key[0],
                        gamma_deg=key[1], settings=coupling, should_stop=should_stop, fields=fields)
                return samples[key]

            if peak > cap:
                for current in np.linspace(cap, peak, 5)[1:]:
                    for angle in np.linspace(bracket.low.gamma_deg[0], bracket.low.gamma_deg[-1], angle_samples):
                        at_current(current, angle)
            column = running_column(running.torque_Nm, tuple(samples.values()), limits, control, at_current, rows[-1],
                                    bracket.low.magnet_temperature_C, bracket.high.magnet_temperature_C, should_stop, fields)
            if column is None or should_stop():
                cancelled = True
                running = None
            else:
                running.columns.append(column)
        if progress:
            progress(index + 1, speed_samples)
    acceptance_status = acceptance.status if acceptance else "NOT_COMPARED"
    acceptance_reason = acceptance.status_reason if acceptance else "Native interpolation evidence has not been collected for this bracket."
    failed_bands = sorted({str(metric.get("name")) for metric in acceptance.metrics if metric.get("status") == "FAIL"}) if acceptance else []
    if failed_bands:
        acceptance_reason += " Failed bands: " + ", ".join(failed_bands) + "."
    scope = ("Rotor steel and magnet heat use losses interpolated between the two temperature maps. "
             "The magnet estimate omits the field of its own eddy currents. Its high-speed range is unverified."
             if bracket.low.rotor_iron_loss_requested else
             "Rotor and magnet losses were not requested. Their omitted heat may lower the attainable torque.")
    heat_notes = []
    if inputs.extra_rotor_heat_W and bracket.low.rotor_iron_loss_requested:
        heat_notes.append("Check whether added rotor heat overlaps with calculated losses. Both are included in full.")
    if any(row.point and row.point.thermal and "winding_ac" in row.point.thermal.omitted_losses for row in rows):
        heat_notes.append("AC winding heat was unavailable at one or more points. See each point for omitted losses.")
    return ThermalRating(inputs=inputs, limits=limits, coupling=coupling, control=control,
        source_scope_keys=(bracket.low.scope_key, bracket.high.scope_key), points=rows,
        acceptance_status=acceptance_status, cancelled=cancelled, running_map=None if cancelled else running,
        status_reason=(f"Experimental: weakest thermal/magnet inputs are unqualified; native interpolation acceptance: {acceptance_status}. "
                       + acceptance_reason + " " + scope),
        notes=["Search grid with local refinement; global optimality is not certified.",
               "Continuous means thermally limited under the stated cooling, not a measured motor rating.",
               scope, *heat_notes,
               "Temperature outside brackets is unsupported; no FEM is performed inside the coupling loop.",
               "Final direct verification is NOT_COMPARED unless a native solver was supplied."])


def withhold_efficiency(point: CoupledPoint, state: SettledState, reason: str) -> None:
    """Keep the values of a point on record without an efficiency: its direct solve does not confirm it, or a part gets too hot."""

    point.status, point.state, point.status_reason = "unavailable", state, reason
    _remove_efficiency(point, reason)


def _remove_efficiency(point: CoupledPoint, reason: str) -> None:
    point.efficiency_pct = None
    if point.loss_table is not None:
        point.loss_table = point.loss_table.model_copy(update=dict(
            efficiency_pct=None, efficiency_status="unavailable", efficiency_status_reason=reason))


def verify_limiting_point(bracket, inputs, limits, point, solve):
    """Direct FEM at the converged temperatures, with fixed pre-registered bands."""

    try:
        config = at_temperature(bracket.design, point.magnet_temperature_C)
        config = config.model_copy(update={"solve_params": config.solve_params.model_copy(update={
            "rated_speed_rpm": int(round(point.speed_rpm)),
        })})
        config = PartTemperatures(winding_C=point.winding_temperature_C, basis="running").apply_to(config)
        config = point_config(config, point.current_peak_A, point.gamma_deg, bracket.preset)
        result = solve(config)
        summary = result.summary
        direct_iron = summary.iron_loss
        if point.speed_rpm == 0:
            direct_iron = IronLoss(status="experimental", steel=config.materials.stator_steel,
                electrical_frequency_Hz=bracket.low.reference_speed_rpm * bracket.low.pole_pairs / 60,
                iron_loss_W=0, iron_hysteresis_loss_W=0, iron_eddy_loss_W=0, stator_iron_mass_kg=1,
                validated_max_frequency_Hz=1000, validated_max_flux_density_T=1.5)
        requested = bracket.low.rotor_iron_loss_requested
        rotor = getattr(summary, "rotor_iron_loss", None) if requested and point.speed_rpm else None
        if requested and point.speed_rpm:
            if rotor is None or rotor.status == "unavailable" or rotor.rotor_iron_loss_W is None:
                raise ValueError("Direct solve has no requested rotor iron loss.")
            if rotor.magnets is None or rotor.magnets.magnet_loss_W is None:
                raise ValueError("Direct solve has no requested magnet loss.")
        ac = getattr(summary, "winding_ac_loss", None)
        if point.thermal.winding_ac_loss_W is not None and (ac is None or ac.winding_ac_loss_W is None) and point.speed_rpm:
            raise ValueError("Direct solve has no AC winding loss for comparison.")
        winding, losses = operating_point_losses(config, summary.avg_torque_Nm, direct_iron,
                                                 rotor_iron_loss=rotor, winding_ac=ac if point.speed_rpm else None)
        if winding is None or losses is None:
            raise ValueError("Direct solve has no usable winding/loss record")
        table = LossTable.from_breakdown(losses, direct_iron, rotor, winding)
        if requested and not point.speed_rpm:
            # There is no time-varying excitation at standstill. The native
            # rotor history solver requires positive rpm and cannot run here.
            table = add_rotor_heat(table, 0, 0, 0, "No alternating field at standstill.")
        thermal = thermal_estimate(config, inputs, winding, table, with_copper_feedback=True)
        if thermal.status == "unavailable":
            raise ValueError(thermal.status_reason)
        failures = []
        dq = summary.dq_flux_linkage
        if dq is None:
            raise ValueError("Direct solve has no d/q flux linkage")
        predicted = MapModel.from_map(interpolate_temperature_map(bracket, point.magnet_temperature_C).map).sample_points(
            np.array(point.current_peak_A), np.array(point.gamma_deg))
        flux_scale = math.hypot(dq.lambda_d_Wb, dq.lambda_q_Wb)
        for name in ("lambda_d", "lambda_q"):
            if abs(float(predicted[name]) - getattr(dq, name + "_Wb")) > pass_band(name, getattr(dq, name + "_Wb"), scale=flux_scale):
                failures.append(name)
        omega = point.speed_rpm * 2 * math.pi / 60 * bracket.low.pole_pairs
        resistance = thermal.copper_feedback.phase_resistance_ohm
        voltage = math.hypot(resistance * dq.i_d_A - omega * dq.lambda_q_Wb,
                             resistance * dq.i_q_A + omega * dq.lambda_d_Wb)
        if abs(voltage - point.phase_voltage_peak_V) > pass_band("voltage", voltage):
            failures.append("voltage")
        violations = []
        if voltage > limits.winding_voltage_limit_peak_V:
            violations.append("voltage limit")
        for name in ("winding", "end_winding", "magnets"):
            node = thermal.nodes[name]
            if node.margin_K is None or node.margin_K < 0:
                violations.append("temperature limit: " + name)
        point.verification_metrics = dict(torque_Nm=summary.avg_torque_Nm, phase_voltage_peak_V=voltage,
                                           iron_loss_W=losses.iron_loss_W, winding_temperature_C=thermal.nodes["winding"].temperature_C)
        for key in ("rotor_iron", "magnets", "winding_ac"):
            watts = table.part(key).loss_W
            if watts is not None:
                point.verification_metrics["magnet_loss_W" if key == "magnets" else key + "_loss_W"] = watts
        if violations:
            # Each limit in its own words: a voltage is needed, a part's temperature is passed.
            hot = " and ".join(name.removeprefix("temperature limit: ").replace("_", " ")
                               for name in violations if name != "voltage limit")
            crossed = [*(["needs more voltage than the drive limit allows"] if "voltage limit" in violations else []),
                       *([f"puts the {hot} past the temperature limit"] if hot else [])]
            withhold_efficiency(point, "overheats" if hot else "unavailable",
                      f"A direct solve at this point {' and '.join(crossed)}, so the value read from the maps is not reported.")
            failures.extend(violations)
        if abs(summary.avg_torque_Nm - point.torque_Nm) > pass_band("torque", summary.avg_torque_Nm):
            failures.append("torque")
        if abs(losses.iron_loss_W - point.iron_loss_W) > pass_band("iron_loss", losses.iron_loss_W):
            failures.append("iron loss")
        compared = ("winding", "end_winding", "teeth", "yoke", "housing", "mount")
        if requested:
            compared += ("rotor", "magnets")
        for name in compared:
            if name not in thermal.nodes:
                continue  # housing for an inner rotor, mount for an outer one
            error = abs(thermal.nodes[name].temperature_C - point.thermal.nodes[name].temperature_C)
            if error > pass_band("temperature", thermal.nodes[name].temperature_C):
                failures.append("temperature: " + name)
        point.verification_status = "FAIL" if failures else "PASS"
        point.verification_reason = "Direct limiting-point comparison: " + (", ".join(failures) if failures else "within registered bands")
        differing = [name for name in failures if name not in violations]
        if differing:
            reason = "The direct solve differs from the maps beyond the registered band in: " + ", ".join(differing) + "."
            point.status_reason += " " + reason
            if not violations:
                # The point stays on the curve, with the miss on record. Its efficiency is not confirmed.
                _remove_efficiency(point, reason)
    except SolveCancelledError:
        raise  # A cancel stops the rating; it is not a failed check of this speed.
    except (ValueError, KeyError, RuntimeError) as exc:
        # A speed whose direct check cannot run is not confirmed, so it is not a
        # result: it leaves the curve with the exception as its reason.
        detail = str(exc).strip() or type(exc).__name__
        withhold_efficiency(point, "unavailable",
                            f"A direct solve at this point could not run ({detail}), so the value read from the maps is not reported.")
        point.verification_status = "FAIL"
        point.verification_reason = "Direct limiting-point solve failed: " + detail
