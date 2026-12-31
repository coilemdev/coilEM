"""Skin and proximity loss of a round-wire winding, inside the stack.

Current that alternates crowds towards the surface of each strand (skin
effect), and the slot field that alternates drives eddy currents through it
(proximity effect). Both come on top of the DC copper loss.

One strand is a round wire in a uniform field, which has an exact solution, so
no fitted factor is used. Its two losses add, because one current is even
across the wire and the other is odd. The field at a strand is the slot field
of the solve, where the coil side carries its current evenly: the strand's own
even current adds nothing at its centre.

Assumed: strands spread evenly over the coil side, all with the same current.
Not included: the end turns, and current that circulates between parallel
strands. Both can only add loss.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from backend.iron_loss import StatorFieldSample, StatorFluxHistory, _is_full_uniform_cycle, _is_uniform_half_cycle, stator_flux_history
from backend.loss_breakdown import phase_current_rms_a
from backend.models import MotorConfig, WindingResistance
from backend.models.slot_field import WindingStrands
from backend.models.winding_ac import SlotFieldHarmonics, WindingAcLoss
from backend.reference_models import reference_model
from backend.steel_flux_metrics import _field_frame_from_artifact_ref
from backend.winding_resistance import CONDUCTORS, REFERENCE_TEMPERATURE_C

MU0 = 4e-7 * math.pi
# A strand's own eddy currents weaken the field its neighbours see, which the slot field of the
# solve leaves out. The effect grows with the strand's size over the skin depth.
MAX_STRAND_SKIN_DEPTHS = 1.5
# The highest orders of the slot field are left out while they hold at most this share of the proximity
# loss together. They are partly the mesh's noise, which would otherwise decide whether there is a
# result. The size limit holds at the highest order that is used.
NEGLIGIBLE_SHARE = 0.01

STATUS_REASON = (
    "Skin and proximity loss of round wire inside the stack, from the slot field of the solve. Strands are spread evenly "
    "over the slot and carry the same current. The end turns have DC loss only."
)
CIRCULATING_NOTE = "Current that circulates between parallel strands or paths is not included, so the real loss can be higher."
NO_WIRE_REASON = "Set the wire: AC loss depends on the strand diameter."
NO_CYCLE_REASON = "AC winding loss needs the loaded sweep to cover one full electrical cycle, or half of one, in equal steps."
NO_FIELD_REASON = "The field in the slots of this run could not be read."
NOT_SINUSOIDAL_REASON = "AC winding loss is calculated for sinusoidal current only."
_SERIES_TERMS = 30


def skin_depth_m(resistivity_ohm_m: float, frequency_hz: np.ndarray | float) -> np.ndarray:
    return np.sqrt(resistivity_ohm_m / (math.pi * MU0 * np.asarray(frequency_hz, dtype=float)))


def _bessel_j0_j1(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """J0 and J1 for a complex argument, by their power series (exact to rounding far beyond the size limit)."""

    quarter = -((x / 2.0) ** 2)
    term0, term1 = np.ones_like(x), x / 2.0
    j0, j1 = term0.copy(), term1.copy()
    for order in range(1, _SERIES_TERMS):
        term0 = term0 * quarter / (order * order)
        term1 = term1 * quarter / (order * (order + 1))
        j0 += term0
        j1 += term1
    return j0, j1


def skin_resistance_ratio(diameter_m: float, resistivity_ohm_m: float, frequency_hz: np.ndarray | float) -> np.ndarray:
    """AC over DC resistance of one isolated round wire."""

    k = (1.0 - 1.0j) / skin_depth_m(resistivity_ohm_m, frequency_hz)
    x = np.asarray(k * diameter_m / 2.0, dtype=complex)
    j0, j1 = _bessel_j0_j1(x)
    return (x * j0 / (2.0 * j1)).real


def proximity_w_per_m_t2(diameter_m: float, resistivity_ohm_m: float, frequency_hz: np.ndarray | float) -> np.ndarray:
    """Eddy loss of one round wire, in W per metre and per square tesla of the peak field across it."""

    frequency = np.asarray(frequency_hz, dtype=float)
    radius = diameter_m / 2.0
    k = np.asarray((1.0 - 1.0j) / skin_depth_m(resistivity_ohm_m, frequency), dtype=complex)
    j0, j1 = _bessel_j0_j1(k * radius)
    integral = radius * (np.conj(k) * j1 * np.conj(j0)).imag / (k * k).imag
    return 0.5 * (2.0 * math.pi * frequency) ** 2 / resistivity_ohm_m * np.abs(2.0 / (k * j0)) ** 2 * math.pi * integral


def field_harmonics(history: StatorFluxHistory, *, half_wave: bool) -> tuple[np.ndarray, np.ndarray]:
    """Electrical orders, and the area mean of the squared peak field at each, in T^2.

    ``half_wave``: the positions cover half a cycle and the other half repeats
    them with the opposite sign. The constant part drives no eddy current.
    """

    bx, by = history.bx_t, history.by_t
    if half_wave:
        bx, by = np.concatenate([bx, -bx]), np.concatenate([by, -by])
    count = len(bx)
    orders = np.arange(1, (count - 1) // 2 + 1)
    weight = history.area_m2 / history.area_m2.sum()
    squared = np.zeros(len(orders))
    for values in (bx, by):
        squared += (np.abs(2.0 * np.fft.rfft(values, axis=0)[orders] / count) ** 2) @ weight
    return orders, squared


@dataclass(frozen=True)
class StrandSet:
    """The strands of the whole winding that lie in the stack, and the current each carries."""

    diameter_m: float
    resistivity_ohm_m: float  # at the winding temperature
    count: int  # over all slots
    length_m: float  # of one strand inside the stack, per slot
    current_peak_a: float  # of one strand

    @property
    def dc_loss_w(self) -> float:
        area = math.pi * self.diameter_m**2 / 4.0
        return 0.5 * self.current_peak_a**2 * self.resistivity_ohm_m * self.length_m / area * self.count


@dataclass(frozen=True)
class WindingAcEstimate:
    skin_w: float  # on top of the DC loss
    proximity_w: float  # up to ``highest_order``
    orders: np.ndarray
    proximity_by_order_w: np.ndarray  # of every order, those left out as well
    highest_order: int = 1

    @property
    def total_w(self) -> float:
        return self.skin_w + self.proximity_w


def winding_strands(config: MotorConfig, winding: WindingResistance) -> WindingStrands:
    """The strands of a design's winding, for its AC loss at any temperature and current."""

    return WindingStrands(
        wire_source=winding.wire_source, strand_diameter_mm=winding.strand_diameter_mm,
        count=config.stator.slot_count * winding.conductors_per_slot * winding.strands_in_hand,
        length_mm=winding.stack_length_mm, sharing_current=winding.parallel_paths * winding.strands_in_hand,
        resistivity_20C_ohm_m=CONDUCTORS[winding.conductor].resistivity_20c_ohm_m,
        temperature_coefficient_per_K=winding.temperature_coefficient_per_K)


def strands_at(strands: WindingStrands, winding_temperature_C: float, phase_current_peak_A: float) -> StrandSet:
    return StrandSet(
        diameter_m=strands.strand_diameter_mm * 1e-3,
        resistivity_ohm_m=strands.resistivity_20C_ohm_m * (
            1.0 + strands.temperature_coefficient_per_K * (winding_temperature_C - REFERENCE_TEMPERATURE_C)),
        count=strands.count,
        length_m=strands.length_mm * 1e-3,
        current_peak_a=phase_current_peak_A / strands.sharing_current,
    )


@dataclass(frozen=True)
class WindingAcGrid:
    """The AC loss at many operating points of one speed. ``holds`` is false where a strand is too thick for the method."""

    total_w: np.ndarray
    holds: np.ndarray


def winding_ac_grid(
    strands: WindingStrands, orders: np.ndarray, field_squared_t2: np.ndarray, phase_current_peak_a: np.ndarray, *,
    electrical_frequency_hz: float, winding_temperature_C: float,
) -> WindingAcGrid:
    """``winding_ac_loss`` for many points at once: ``field_squared_t2`` has the orders on its last axis."""

    current = np.asarray(phase_current_peak_a, dtype=float)
    if electrical_frequency_hz <= 0:
        return WindingAcGrid(np.zeros(current.shape), np.ones(current.shape, dtype=bool))
    one = strands_at(strands, winding_temperature_C, 1.0)
    frequencies = orders * electrical_frequency_hz
    ratio = float(skin_resistance_ratio(one.diameter_m, one.resistivity_ohm_m, electrical_frequency_hz))
    per_order = (proximity_w_per_m_t2(one.diameter_m, one.resistivity_ohm_m, frequencies) * one.count * one.length_m) * field_squared_t2
    from_here_up = np.cumsum(per_order[..., ::-1], axis=-1)[..., ::-1]
    counts = from_here_up > NEGLIGIBLE_SHARE * from_here_up[..., :1]
    highest = np.maximum(1, np.where(counts, orders, 1).max(axis=-1))
    proximity = np.where(orders <= highest[..., None], per_order, 0.0).sum(axis=-1)
    size = one.diameter_m / skin_depth_m(one.resistivity_ohm_m, highest * electrical_frequency_hz)
    return WindingAcGrid(max(0.0, ratio - 1.0) * one.dc_loss_w * current**2 + proximity, size <= MAX_STRAND_SKIN_DEPTHS)


def winding_ac_loss(strands: StrandSet, orders: np.ndarray, field_squared_t2: np.ndarray, electrical_frequency_hz: float) -> WindingAcEstimate:
    """Skin loss of a sinusoidal current and proximity loss of the slot field's harmonics.

    ``field_squared_t2`` is the mean over the coil sides of the squared peak field per order.
    """

    if electrical_frequency_hz <= 0:
        return WindingAcEstimate(0.0, 0.0, orders, np.zeros(len(orders)))
    ratio = float(skin_resistance_ratio(strands.diameter_m, strands.resistivity_ohm_m, electrical_frequency_hz))
    per_order = (proximity_w_per_m_t2(strands.diameter_m, strands.resistivity_ohm_m, orders * electrical_frequency_hz)
                 * field_squared_t2 * strands.count * strands.length_m)
    highest = highest_order(orders, per_order)
    return WindingAcEstimate(max(0.0, ratio - 1.0) * strands.dc_loss_w, float(per_order[orders <= highest].sum()), orders, per_order, highest)


def highest_order(orders: np.ndarray, proximity_by_order_w: np.ndarray) -> int:
    """The highest order that is used: those above it hold at most ``NEGLIGIBLE_SHARE`` of the proximity loss together.

    Never below 1, the order of the current, which has its skin loss without any slot field.
    """

    from_here_up = np.cumsum(proximity_by_order_w[::-1])[::-1]
    counts = from_here_up > NEGLIGIBLE_SHARE * from_here_up[0]
    return max(1, int(orders[counts].max(initial=1)))


def slot_field_sample(payload: Any) -> StatorFieldSample | None:
    """The coil sides of one position's field frame, loading its artifact when needed."""

    frame = payload if isinstance(payload, dict) else None
    if frame is None or not isinstance(frame.get("triangles"), list):
        frame = _field_frame_from_artifact_ref(payload)
    if frame is None:
        return None
    try:
        index = np.asarray([i for i, region in enumerate(frame["regions"]) if str(region).startswith("slot_winding")], dtype=int)
        if not len(index) or len(frame["regions"]) != len(frame["triangles"]):
            return None
        corners = np.asarray(frame["nodes_mm"], dtype=float)[np.asarray(frame["triangles"], dtype=int)[index]]
        bx, by = (np.asarray(frame[name], dtype=float)[index] for name in ("element_bx_t", "element_by_t"))
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    signature = hashlib.sha1((np.round(corners, 3) + 0.0).tobytes()).hexdigest()
    return StatorFieldSample(corners_mm=corners, bx_t=bx, by_t=by, signature=signature)


def covers_electrical_cycle(angles_elec_deg: Sequence[float]) -> bool:
    """One full electrical cycle, or half of one, in equal steps."""

    return _is_full_uniform_cycle(angles_elec_deg) or _is_uniform_half_cycle(angles_elec_deg)


def slot_field_harmonics(samples: Sequence[StatorFieldSample | None], angles_elec_deg: Sequence[float]) -> SlotFieldHarmonics | None:
    """The alternating slot field of a sweep over one electrical cycle or half of one, or None without such a sweep."""

    full = _is_full_uniform_cycle(angles_elec_deg)
    if not covers_electrical_cycle(angles_elec_deg):
        return None
    if len(samples) != len(angles_elec_deg) or any(sample is None for sample in samples):
        return None
    orders, squared = field_harmonics(stator_flux_history(samples), half_wave=not full)
    return SlotFieldHarmonics(orders=orders.tolist(), mean_squared_peak_T2=squared.tolist(), positions=len(samples) * (1 if full else 2))


def winding_ac_loss_record(
    config: MotorConfig,
    winding: WindingResistance | None,
    slot_field: SlotFieldHarmonics | None,
    *,
    whole_cycle: bool = False,
) -> WindingAcLoss:
    """The AC loss at the operating point and winding temperature of ``config``, or why there is none.

    ``whole_cycle``: the sweep covered a cycle, so a missing ``slot_field`` has another cause.
    """

    def unavailable(reason: str, **values: Any) -> WindingAcLoss:
        return WindingAcLoss(status="unavailable", status_reason=reason, slot_field=slot_field, **values)

    solve_params = config.solve_params
    if winding is None or solve_params is None:
        return unavailable("AC winding loss needs the winding's phase resistance.")
    if winding.wire_source != "specified":
        return unavailable(NO_WIRE_REASON)
    model = reference_model(config)
    if solve_params.excitation_mode != "sinusoidal" or (model and model.fixed_phase_currents_a and model.fixed_phase_currents_a(config)):
        return unavailable(NOT_SINUSOIDAL_REASON)
    if slot_field is None:
        return unavailable(NO_FIELD_REASON if whole_cycle else NO_CYCLE_REASON)

    temperature = winding.winding_temperature_C
    strands = strands_at(winding_strands(config, winding), temperature, math.sqrt(2.0) * phase_current_rms_a(config))
    resistivity = strands.resistivity_ohm_m
    frequency = float(solve_params.rated_speed_rpm) * (config.rotor.pole_count // 2) / 60.0
    orders = np.asarray(slot_field.orders)
    estimate = winding_ac_loss(strands, orders, np.asarray(slot_field.mean_squared_peak_T2), frequency)
    described = dict(
        electrical_frequency_Hz=frequency, winding_temperature_C=temperature,
        strand_diameter_mm=winding.strand_diameter_mm, strands_in_hand=winding.strands_in_hand,
        notes=[CIRCULATING_NOTE] if winding.strands_in_hand > 1 or winding.parallel_paths > 1 else [],
    )
    if frequency > 0:
        highest = estimate.highest_order
        size = strands.diameter_m / float(skin_depth_m(resistivity, highest * frequency))
        described |= dict(highest_order=highest, strand_skin_depths=size)
        if size > MAX_STRAND_SKIN_DEPTHS:
            return unavailable(
                f"The {winding.strand_diameter_mm:g} mm strand is {size:.2f} skin depths thick at {highest * frequency:.0f} Hz, "
                f"the highest harmonic used (order {highest}). "
                f"The method holds up to {MAX_STRAND_SKIN_DEPTHS:g}: use thinner strands or a lower speed.", **described)
    return WindingAcLoss(
        status="experimental", status_reason=STATUS_REASON, slot_field=slot_field, winding_ac_loss_W=estimate.total_w,
        winding_skin_loss_W=estimate.skin_w, winding_proximity_loss_W=estimate.proximity_w, **described)
