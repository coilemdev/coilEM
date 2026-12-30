"""AC loss of round wire: the strand formulas against exact and independent solutions."""

import math

import numpy as np
import pytest

from backend.iron_loss import StatorFluxHistory
from backend.loss_breakdown import AC_LEFT_OUT_REASON, operating_point_losses
from backend.models import LossTable
from backend.models.winding_ac import SlotFieldHarmonics
from backend.winding_ac_loss import (
    CIRCULATING_NOTE,
    MAX_STRAND_SKIN_DEPTHS,
    MU0,
    NEGLIGIBLE_SHARE,
    NO_CYCLE_REASON,
    NO_FIELD_REASON,
    NO_WIRE_REASON,
    NOT_SINUSOIDAL_REASON,
    StrandSet,
    field_harmonics,
    highest_order,
    proximity_w_per_m_t2,
    skin_depth_m,
    skin_resistance_ratio,
    slot_field_harmonics,
    slot_field_sample,
    winding_ac_loss,
    winding_ac_loss_record,
)
from backend.winding_resistance import CONDUCTORS, winding_resistance
from tests.test_rotor_loss_accounting import config, stator

COPPER = 1.724e-8


def frequency(diameter, skin_depths, resistivity=COPPER):
    """The frequency at which this wire is so many skin depths thick."""

    return resistivity / (math.pi * MU0) * (skin_depths / diameter) ** 2


def radial_solution(order, k_squared, radius, cells=3000):
    """u'' + u'/r - m^2 u/r^2 + k^2 u = 0 in a round wire, by finite volumes: no Bessel function involved.

    Order 0 is driven by a unit slope at the surface (a current), order 1 by a uniform field of 1 T.
    """

    h = radius / cells
    r = (np.arange(cells) + 0.5) * h
    lower, upper = np.arange(cells) * h / (r * h * h), (np.arange(cells) + 1) * h / (r * h * h)
    diagonal = (-(lower + upper) - order**2 / r**2 + k_squared).astype(complex)
    right = np.zeros(cells, dtype=complex)
    if order == 0:
        diagonal[-1] += upper[-1]
        right[-1] = -upper[-1] * h
    else:
        diagonal[-1] += upper[-1] * (cells - 0.5) / (cells + 0.5)
        right[-1] = -upper[-1] * 2.0 * radius / (cells + 0.5)
    for i in range(1, cells):
        factor = lower[i] / diagonal[i - 1]
        diagonal[i] -= factor * upper[i - 1]
        right[i] -= factor * right[i - 1]
    u = np.zeros(cells, dtype=complex)
    u[-1] = right[-1] / diagonal[-1]
    for i in range(cells - 2, -1, -1):
        u[i] = (right[i] - upper[i] * u[i + 1]) / diagonal[i]
    return r, h, u


@pytest.mark.parametrize("skin_depths", [0.5, 1.5, 3.0])
def test_one_wire_matches_an_independent_solution(skin_depths):
    diameter = 0.8e-3
    f = frequency(diameter, skin_depths)
    omega = 2.0 * math.pi * f
    k_squared = -1j * omega * MU0 / COPPER
    r, h, u = radial_solution(0, k_squared, diameter / 2)
    current, loss = 2 * math.pi * h * np.sum(u * r), 2 * math.pi * h * np.sum(np.abs(u) ** 2 * r)
    assert skin_resistance_ratio(diameter, COPPER, f) == pytest.approx(loss * math.pi * diameter**2 / 4 / abs(current) ** 2, rel=1e-4)
    r, h, u = radial_solution(1, k_squared, diameter / 2)
    loss = 0.5 * omega**2 / COPPER * math.pi * h * np.sum(np.abs(u) ** 2 * r)
    assert proximity_w_per_m_t2(diameter, COPPER, f) == pytest.approx(loss, rel=1e-4)


def test_a_thin_wire_follows_the_textbook_limits():
    diameter = 0.5e-3
    f = frequency(diameter, 0.2)
    simple = math.pi * (2 * math.pi * f) ** 2 * diameter**4 / (128 * COPPER)
    assert proximity_w_per_m_t2(diameter, COPPER, f) == pytest.approx(simple, rel=1e-4)
    # Rac/Rdc = 1 + (d / skin depth)^4 / 768 for a thin wire.
    assert skin_resistance_ratio(diameter, COPPER, f) - 1 == pytest.approx(0.2**4 / 768, rel=1e-3)
    assert skin_depth_m(COPPER, 50.0) == pytest.approx(9.35e-3, rel=1e-3)


def test_the_loss_vanishes_with_the_speed_and_never_turns_negative():
    strands = StrandSet(diameter_m=0.8e-3, resistivity_ohm_m=COPPER, count=1000, length_m=0.05, current_peak_a=5.0)
    orders, squared = np.arange(1, 4), np.array([1e-3, 1e-5, 1e-6])
    stopped = winding_ac_loss(strands, orders, squared, 0.0)
    assert (stopped.skin_w, stopped.proximity_w) == (0.0, 0.0)
    slow, fast = (winding_ac_loss(strands, orders, squared, f) for f in (1e-3, 1.0))
    assert 0 <= slow.skin_w and 0 < slow.proximity_w
    assert fast.proximity_w == pytest.approx(1e6 * slow.proximity_w, rel=1e-6)


@pytest.mark.parametrize("half_wave", [False, True])
def test_field_harmonics_keep_each_order_and_drop_the_constant_part(half_wave):
    positions = np.arange(24 if half_wave else 48) * 2 * math.pi / 48
    constant = 0.0 if half_wave else 0.7
    bx = np.stack([0.3 * np.cos(positions) + constant, 0.1 * np.cos(3 * positions + 0.4)], axis=1)
    by = np.stack([0.2 * np.sin(positions), np.zeros_like(positions)], axis=1)
    history = StatorFluxHistory(bx_t=bx, by_t=by, area_m2=np.array([3.0, 1.0]), distinct_meshes=1)
    orders, squared = field_harmonics(history, half_wave=half_wave)
    found = dict(zip(orders.tolist(), squared.tolist()))
    assert found[1] == pytest.approx(0.75 * (0.3**2 + 0.2**2)) and found[3] == pytest.approx(0.25 * 0.1**2)
    assert sum(found.values()) == pytest.approx(found[1] + found[3])


def test_the_dc_loss_of_the_strands_is_the_usual_one():
    strands = StrandSet(diameter_m=1e-3, resistivity_ohm_m=COPPER, count=6, length_m=0.1, current_peak_a=math.sqrt(2) * 10)
    assert strands.dc_loss_w == pytest.approx(6 * 10**2 * COPPER * 0.1 / (math.pi * 0.25e-6))


FIELD = SlotFieldHarmonics(orders=[1, 2, 3], mean_squared_peak_T2=[8e-3, 0.0, 1e-5], positions=48)


def design(*, wire=True, **solve_params):
    """The inner-rotor motor of the rotor-loss tests: 2 strands of 0.8 mm, 5 W of mechanical loss, 3000 rpm."""

    motor = config()
    if not wire:
        motor = motor.model_copy(update={"winding": motor.winding.model_copy(update={"wire": None})})
    return motor.model_copy(update={"solve_params": motor.solve_params.model_copy(update=solve_params)})


def record(motor, field=FIELD):
    return winding_ac_loss_record(motor, winding_resistance(motor), field)


def test_the_strands_carry_the_copper_loss_of_the_loss_breakdown():
    motor = design(winding_temperature_C=90.0)
    winding, losses = operating_point_losses(motor, 2.0, stator())
    skin = record(motor, SlotFieldHarmonics(orders=[1], mean_squared_peak_T2=[0.0], positions=48))
    resistivity = CONDUCTORS["copper"].resistivity_20c_ohm_m * (1 + winding.temperature_coefficient_per_K * 70)
    ratio = float(skin_resistance_ratio(winding.strand_diameter_mm * 1e-3, resistivity, skin.electrical_frequency_Hz))
    assert skin.winding_proximity_loss_W == 0.0
    assert skin.winding_skin_loss_W == pytest.approx((ratio - 1) * losses.copper_active_loss_W, rel=1e-9)


@pytest.mark.parametrize("motor, field, reason", [
    (design(wire=False), FIELD, NO_WIRE_REASON),
    (design(excitation_mode="ideal_six_step_120"), FIELD, NOT_SINUSOIDAL_REASON),
    (design(), None, NO_CYCLE_REASON),
])
def test_a_loss_that_cannot_be_known_says_why(motor, field, reason):
    result = record(motor, field)
    assert (result.status, result.status_reason, result.winding_ac_loss_W) == ("unavailable", reason, None)


def test_a_whole_sweep_without_a_field_does_not_blame_the_sweep():
    motor = design()
    assert winding_ac_loss_record(motor, winding_resistance(motor), None, whole_cycle=True).status_reason == NO_FIELD_REASON


def test_strands_are_refused_just_above_the_size_limit():
    motor = design()
    winding = winding_resistance(motor)
    limit_hz = frequency(winding.strand_diameter_mm * 1e-3, MAX_STRAND_SKIN_DEPTHS, CONDUCTORS["copper"].resistivity_20c_ohm_m)
    speed = 60 * limit_hz / (motor.rotor.pole_count // 2)
    one_order = SlotFieldHarmonics(orders=[1], mean_squared_peak_T2=[1e-3], positions=48)
    below, above = (record(design(winding_temperature_C=20.0, rated_speed_rpm=speed * factor), one_order) for factor in (0.9999, 1.001))
    assert below.status == "experimental" and below.strand_skin_depths == pytest.approx(MAX_STRAND_SKIN_DEPTHS, rel=1e-3)
    assert above.status == "unavailable" and above.winding_ac_loss_W is None and "skin depths thick" in above.status_reason


def spectrum(**by_order):
    """8e-3 T^2 at order 1 and these at others, in a sweep of 48 positions."""

    orders = list(range(1, 24))
    return SlotFieldHarmonics(orders=orders, positions=48, mean_squared_peak_T2=[8e-3 if n == 1 else by_order.get(f"n{n}", 0.0) for n in orders])


def test_the_size_limit_holds_at_the_highest_order_used():
    """The wire is thin for the first order. The eleventh, with over 1% of the loss, is past the limit."""

    motor, mixed = design(winding_temperature_C=20.0, rated_speed_rpm=25000), spectrum(n11=1e-6)
    refused = record(motor, mixed)
    assert (refused.status, refused.winding_ac_loss_W, refused.highest_order) == ("unavailable", None, 11)
    assert refused.strand_skin_depths == pytest.approx(1.639, abs=1e-3) and "(order 11)" in refused.status_reason
    assert record(motor, spectrum()).strand_skin_depths == pytest.approx(0.494, abs=1e-3)
    # A lower speed brings the eleventh order inside the limit too, and both count.
    slower = record(design(winding_temperature_C=20.0, rated_speed_rpm=20000), mixed)
    assert (slower.status, slower.highest_order) == ("experimental", 11) and slower.strand_skin_depths < MAX_STRAND_SKIN_DEPTHS


def test_an_order_that_is_left_out_changes_no_watt():
    motor = design(winding_temperature_C=20.0, rated_speed_rpm=25000)
    clean, noisy = record(motor, spectrum()), record(motor, spectrum(n11=5e-7))
    # Order 11 is past the size limit here, with 0.7% of the loss.
    assert (noisy.status, noisy.highest_order) == ("experimental", 1)
    for name in ("winding_ac_loss_W", "winding_proximity_loss_W", "winding_skin_loss_W"):
        assert getattr(noisy, name) == getattr(clean, name)
    # It is dropped inside the limit too, and never takes more than 1% with it.
    strands = StrandSet(diameter_m=0.8e-3, resistivity_ohm_m=COPPER, count=1000, length_m=0.05, current_peak_a=5.0)
    slow = winding_ac_loss(strands, np.array([1, 11]), np.array([8e-3, 5e-7]), 200.0)
    assert slow.highest_order == 1 and slow.proximity_w == slow.proximity_by_order_w[0]
    assert slow.proximity_by_order_w.sum() * (1 - NEGLIGIBLE_SHARE) <= slow.proximity_w
    # Weak orders are judged together: each of these is under 1%, both are over it.
    assert record(motor, spectrum(n13=4e-7)).highest_order == 1
    both = record(motor, spectrum(n11=4e-7, n13=4e-7))
    assert (both.status, both.highest_order) == ("unavailable", 11)


@pytest.mark.parametrize("losses, highest", [([1.0, 0.0, 0.005, 0.004], 1), ([1.0, 0.0, 0.007, 0.004], 3), ([0.0, 0.0, 2.0], 3), ([0.0, 0.0], 1)])
def test_the_highest_order_that_counts(losses, highest):
    assert highest_order(np.arange(1, len(losses) + 1), np.array(losses)) == highest


def test_a_stopped_motor_has_no_ac_loss():
    result = record(design(rated_speed_rpm=0))
    assert result.status == "experimental" and result.winding_ac_loss_W == 0.0


def test_parallel_strands_carry_a_warning():
    motor = design()
    ac = record(motor)
    assert ac.notes == [CIRCULATING_NOTE]
    _, losses = operating_point_losses(motor, 2.0, stator(), winding_ac=ac)
    assert losses.winding_ac_loss_status_reason.endswith(CIRCULATING_NOTE), "the app and the reports show the warning"


def test_hot_copper_has_less_proximity_loss():
    cold, hot = (record(design(winding_temperature_C=t)).winding_proximity_loss_W for t in (20.0, 120.0))
    assert cold / hot == pytest.approx(1 + 0.00393 * 100, rel=2e-3)


def test_the_loss_is_added_once_and_comes_from_the_supply():
    motor = design()
    _, without = operating_point_losses(motor, 2.0, stator())
    ac = record(motor)
    _, losses = operating_point_losses(motor, 2.0, stator(), winding_ac=ac)
    assert ac.winding_ac_loss_W > 0
    assert losses.total_loss_W == pytest.approx(without.total_loss_W + ac.winding_ac_loss_W, rel=1e-12)
    assert losses.input_power_W == pytest.approx(without.input_power_W + ac.winding_ac_loss_W, rel=1e-12)
    for name in ("shaft_power_W", "shaft_torque_Nm", "copper_loss_W"):
        assert getattr(losses, name) == getattr(without, name)
    assert losses.efficiency_pct < without.efficiency_pct and "AC winding loss" in losses.efficiency_status_reason
    part = LossTable.from_breakdown(losses, stator()).part("winding_ac")
    assert (part.loss_W, part.status) == (ac.winding_ac_loss_W, "experimental")
    assert part.components_W == {"skin": ac.winding_skin_loss_W, "proximity": ac.winding_proximity_loss_W}


def test_a_refused_loss_leaves_every_other_number_alone():
    motor = design(wire=False)
    _, without = operating_point_losses(motor, 2.0, stator())
    _, losses = operating_point_losses(motor, 2.0, stator(), winding_ac=record(motor))
    changed = {name for name, value in losses.model_dump().items() if value != without.model_dump()[name]}
    assert changed == {"winding_ac_loss_status", "winding_ac_loss_status_reason"}
    part = LossTable.from_breakdown(losses, stator()).part("winding_ac")
    assert (part.loss_W, part.status, part.status_reason) == (None, "unavailable", NO_WIRE_REASON)


def test_an_efficiency_without_the_ac_loss_of_an_entered_wire_says_so():
    """The eleventh order is past the strand limit: the number stays, and says that it reads too high."""

    motor = design(winding_temperature_C=20.0, rated_speed_rpm=25000)
    _, without = operating_point_losses(motor, 2.0, stator())
    _, losses = operating_point_losses(motor, 2.0, stator(), winding_ac=record(motor, spectrum(n11=1e-6)))
    assert (losses.winding_ac_loss_W, losses.winding_ac_loss_status) == (None, "unavailable")
    assert (losses.efficiency_pct, losses.total_loss_W) == (without.efficiency_pct, without.total_loss_W)
    assert losses.efficiency_status_reason == f"{without.efficiency_status_reason} {AC_LEFT_OUT_REASON}"
    assert LossTable.from_breakdown(losses, stator()).efficiency_status_reason == losses.efficiency_status_reason


def test_an_efficiency_that_counts_the_ac_loss_or_has_no_wire_gets_no_such_note():
    for motor in (design(), design(wire=False)):
        _, losses = operating_point_losses(motor, 2.0, stator(), winding_ac=record(motor))
        assert losses.efficiency_pct is not None and AC_LEFT_OUT_REASON not in losses.efficiency_status_reason


def slot_frame(bx):
    """A tooth and two coil-side triangles; the tooth's field must never be read."""

    return {"nodes_mm": [[0, 0], [1, 0], [1, 1], [0, 1], [2, 0]], "triangles": [[0, 1, 2], [0, 2, 3], [1, 4, 2]],
            "regions": ["slot_winding", "slot_winding", "stator_teeth"], "element_bx_t": [bx, bx, 9.0], "element_by_t": [0.0, 0.0, 9.0]}


def test_only_the_coil_sides_of_a_whole_cycle_are_read():
    angles = [index * 7.5 for index in range(48)]
    samples = [slot_field_sample(slot_frame(0.05 * math.cos(math.radians(angle)))) for angle in angles]
    found = slot_field_harmonics(samples, angles)
    assert found.positions == 48 and found.mean_squared_peak_T2[0] == pytest.approx(0.05**2)
    assert sum(found.mean_squared_peak_T2[1:]) == pytest.approx(0, abs=1e-20)
    assert slot_field_harmonics(samples[:24], angles[:24]).mean_squared_peak_T2[0] == pytest.approx(0.05**2)
    assert slot_field_harmonics(samples[:20], angles[:20]) is None
    assert slot_field_harmonics([None, *samples[1:]], angles) is None
    assert slot_field_sample({**slot_frame(0.0), "regions": ["stator_teeth"] * 3}) is None
