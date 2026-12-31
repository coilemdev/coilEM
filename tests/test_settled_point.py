"""One current, current angle and speed whose losses and temperatures agree: states, energy check and efficiency."""

import math

import numpy as np
import pytest

from backend.drive_performance import MapModel
from backend.models import DriveLimits, LossTable
from backend.models.config import SolveOptionsConfig, WireSpec
from backend.models.slot_field import SlotFieldHarmonics
from backend.temperature_maps import hot_map_weight, interpolate_temperature_map, solve_temperature_bracket
from backend.thermal_rating import BracketFields, CoupledPoint, CouplingSettings, coupled_point, thermal_rating, verify_limiting_point
from backend.winding_ac_loss import winding_ac_loss_record
from backend.winding_resistance import winding_at_temperature, winding_resistance
from tests.test_flux_linkage_map import _config
from tests.test_temperature_maps import RotorLossSolver
from tests.test_thermal_network import inputs

AT = dict(speed_rpm=3000, current_peak_A=4, gamma_deg=20)
SLOT_FIELD = SlotFieldHarmonics(orders=[1, 3, 5], positions=24, mean_squared_peak_T2=[4e-3, 1e-3, 2e-4])


def cooling(**changes):
    """Strong cooling, with a place for the mechanical loss."""

    return inputs(**(dict(housing_h_W_m2K=1000, end_space_h_W_m2K=1000, airgap_h_W_m2K=500,
                          mechanical_split=dict(bearings=0.25, housing=0.25, rotor=0.5)) | changes))


class EveryLossSolver(RotorLossSolver):
    """Also gives the field in the slots, which every solve of a map keeps."""

    def __call__(self, config):
        result = super().__call__(config)
        result.summary.winding_ac_loss = winding_ac_loss_record(config, winding_resistance(config), SLOT_FIELD, whole_cycle=True)
        return result


def design(strand_mm: float | None = 0.4, rotor_loss: bool = True, turns: int | None = None, **solve_params):
    config = _config(**solve_params)
    winding = config.winding.model_copy(update={"turns_per_coil": turns or config.winding.turns_per_coil})
    if strand_mm is not None:
        winding = winding.model_copy(update={"wire": WireSpec(wire_bare_diameter_mm=strand_mm, strands_in_hand=1)})
    return config.model_copy(update={"winding": winding, "solve_options": SolveOptionsConfig(rotor_iron_loss=rotor_loss)})


def solved(tmp_path, config, high_C=80, **solver):
    return solve_temperature_bracket(config, 20, high_C, peak_current_A=20, solve=EveryLossSolver(**solver), store_root=tmp_path)


@pytest.fixture
def every_loss(tmp_path):
    return solved(tmp_path, design(mechanical_loss_W=3, mechanical_reference_speed_rpm=3000, mechanical_air_drag_share=0.5))


def test_a_settled_point_accounts_for_every_watt(every_loss):
    point = coupled_point(every_loss, cooling(extra_rotor_heat_W=2), **AT)
    assert (point.state, point.status) == ("settled", "experimental"), point.status_reason
    table = point.loss_table
    assert table.left_out == () and not point.thermal.omitted_losses and "leaves out" not in point.status_reason
    assert all(part.loss_W > 0 for part in table.parts)
    # Electrical power in = shaft power + every loss, and what turns the shaft is the field's torque less the drag.
    omega = 3000 * math.pi / 30
    drag = sum(table.part(key).loss_W for key in ("stator_iron", "rotor_iron", "magnets", "mechanical"))
    assert point.input_power_W == pytest.approx(point.shaft_power_W + table.total_loss_W)
    assert point.shaft_power_W == pytest.approx(point.torque_Nm * omega - drag)
    assert point.efficiency_pct == table.efficiency_pct == pytest.approx(100 * point.shaft_power_W / point.input_power_W)
    # Every loss is heat in the network, together with the heat the user added, and it all leaves.
    assert point.thermal.total_heat_W == pytest.approx(table.total_loss_W + 2)
    assert point.thermal.rejected_heat_W == pytest.approx(point.thermal.total_heat_W)
    heat = {name: node.heat_W for name, node in point.thermal.nodes.items()}
    assert heat["magnets"] + heat["rotor"] == pytest.approx(
        table.part("magnets").loss_W + table.part("rotor_iron").loss_W + 2 + 0.5 * table.part("mechanical").loss_W)
    assert heat["winding"] == pytest.approx(table.part("copper_stack").loss_W + table.part("winding_ac").loss_W)
    assert CoupledPoint.model_validate_json(point.model_dump_json()) == point


def test_the_losses_are_those_at_the_settled_temperatures(every_loss):
    point = coupled_point(every_loss, cooling(), settings=CouplingSettings(tolerance_K=1e-6), **AT)
    table, nodes = point.loss_table, point.thermal.nodes
    winding = winding_resistance(every_loss.design)
    for key, node, share in (("copper_stack", "winding", winding.active_fraction), ("copper_end_turns", "end_winding", 1 - winding.active_fraction)):
        ohm = winding_at_temperature(winding, nodes[node].temperature_C).phase_resistance_ohm
        assert table.part(key).loss_W == pytest.approx(1.5 * 4**2 * ohm * share)
    # The map's rotor losses are at its reference speed: hysteresis follows the speed, eddy currents its square.
    ratio = 3000 / every_loss.low.reference_speed_rpm
    magnets, rotor = table.part("magnets"), table.part("rotor_iron")
    scale = magnets.loss_W / (4 * ratio**2)
    assert 0.9 < scale < 1, "the magnets are warm, so their field and its losses are lower than at 20 C"
    assert rotor.components_W == pytest.approx(dict(hysteresis=2 * scale * ratio, lamination_eddy=3 * scale * ratio**2))
    config = every_loss.design.model_copy(update={"solve_params": every_loss.design.solve_params.model_copy(update=dict(
        rated_speed_rpm=3000, current_amplitude_A=4, current_amplitude_convention="peak", current_angle_deg=20))})
    direct = winding_ac_loss_record(config, winding_at_temperature(winding, nodes["winding"].temperature_C), SLOT_FIELD, whole_cycle=True)
    assert table.part("winding_ac").loss_W == pytest.approx(direct.winding_ac_loss_W, rel=1e-6)
    assert table.winding_temperature_C == point.winding_temperature_C == nodes["winding"].temperature_C


def test_a_warm_motor_is_less_efficient_and_has_less_torque_at_the_same_current(every_loss):
    cool, warm = (coupled_point(every_loss, cooling(housing_h_W_m2K=h), **AT) for h in (5000, 200))
    assert cool.state == warm.state == "settled"
    assert warm.winding_temperature_C > cool.winding_temperature_C and warm.magnet_temperature_C > cool.magnet_temperature_C
    assert warm.torque_Nm < cool.torque_Nm and warm.efficiency_pct < cool.efficiency_pct


def test_losses_nobody_asked_for_are_named_and_do_not_stop_the_point(tmp_path):
    point = coupled_point(solved(tmp_path, design(strand_mm=None, rotor_loss=False)), cooling(), **AT)
    assert point.state == "settled" and point.efficiency_pct is not None
    assert point.loss_table.left_out == ("winding_ac", "rotor_iron", "magnets", "mechanical")
    assert point.status_reason.endswith("It leaves out the AC loss of the winding, the rotor's iron loss and the eddy-current loss of the magnets, "
                                        "so the parts run hotter than it says.")


def test_a_loss_that_was_asked_for_and_is_missing_leaves_no_point(tmp_path):
    broken = solved(tmp_path / "rotor", design(), broken=[(80, 10.0, 45.0)])
    magnets = solved(tmp_path / "magnets", design(), without_magnets=[(80, 10.0, 45.0)])
    for bracket, reason in ((broken, "rotor iron loss is missing"), (magnets, "magnet loss is missing")):
        point = coupled_point(bracket, cooling(), **AT)
        assert (point.state, point.status) == ("unavailable", "unavailable") and reason in point.status_reason
        assert point.efficiency_pct is None and point.loss_table is None and point.torque_Nm is None


def test_a_strand_too_thick_for_the_method_leaves_the_point_without_an_efficiency(tmp_path):
    # The torque curve still shows the point and names the missing heat. An efficiency would read too high.
    point = coupled_point(solved(tmp_path, design(strand_mm=2, turns=4)), cooling(), fixed_magnet_C=60, **(AT | dict(speed_rpm=24000)))
    assert (point.state, point.status) == ("unavailable", "experimental") and point.thermal.omitted_losses == ["winding_ac"]
    assert point.efficiency_pct is None and point.loss_table.part("winding_ac").loss_W is None and point.loss_table.efficiency_pct is None
    assert "The AC loss of the winding is unknown here" in point.status_reason and "The 2 mm strand" in point.loss_table.efficiency_status_reason


@pytest.mark.parametrize("failure, state", [(RuntimeError("no mesh"), "unavailable"), (None, "overheats"), ("voltage", "unavailable")])
def test_a_point_its_direct_solve_does_not_confirm_loses_its_efficiency(every_loss, failure, state):
    point = coupled_point(every_loss, cooling(), **AT)
    assert point.efficiency_pct is not None

    def solve(config):
        if isinstance(failure, Exception):
            raise failure
        return EveryLossSolver()(config)

    # The direct check is made with weaker cooling than the point, so its parts come out too hot.
    checked = cooling() if failure else cooling(housing_h_W_m2K=100, insulation_class="B", hotspot_allowance_K=100)
    limits = DriveLimits(dc_bus_V=1 if failure == "voltage" else 600, peak_current_A=20, max_speed_rpm=10000)
    verify_limiting_point(every_loss, checked, limits, point, solve)
    assert (point.state, point.status) == (state, "unavailable") and point.torque_Nm is not None
    assert point.efficiency_pct is None and point.loss_table.efficiency_pct is None
    assert point.status_reason.startswith(point.loss_table.efficiency_status_reason) and "A direct solve at this point" in point.status_reason


@pytest.mark.parametrize("field, change, named", [("avg_torque_Nm", 0.5, "torque"), (None, 0, None)])
def test_a_point_that_differs_from_its_direct_solve_has_no_efficiency(every_loss, field, change, named):
    """No limit is passed, so the point stays on the curve with the miss on record."""

    point = coupled_point(every_loss, cooling(), **AT)
    efficiency = point.efficiency_pct

    def solve(config):
        result = EveryLossSolver()(config)
        if field:
            setattr(result.summary, field, getattr(result.summary, field) + change)
        return result

    verify_limiting_point(every_loss, cooling(), DriveLimits(dc_bus_V=600, peak_current_A=20, max_speed_rpm=10000), point, solve)
    assert (point.state, point.status) == ("settled", "experimental")
    if named is None:
        assert point.verification_status == "PASS" and point.efficiency_pct == point.loss_table.efficiency_pct == efficiency
        return
    assert point.verification_status == "FAIL" and named in point.verification_reason
    assert point.efficiency_pct is None and point.loss_table.efficiency_pct is None and point.loss_table.efficiency_status == "unavailable"
    assert named in point.loss_table.efficiency_status_reason and point.status_reason.endswith(point.loss_table.efficiency_status_reason)
    assert point.loss_table.total_loss_W > 0


@pytest.mark.parametrize("change, settings, state, reason", [
    (dict(housing_h_W_m2K=1, end_space_h_W_m2K=1), {}, "overheats", "No stable thermal equilibrium"),
    ({}, dict(max_iterations=1), "not_converged", "iteration limit"),
])
def test_no_balance_and_no_convergence_are_told_apart(every_loss, change, settings, state, reason):
    point = coupled_point(every_loss, cooling(**change), settings=CouplingSettings(**settings), **(AT | dict(current_peak_A=15)))
    assert (point.state, point.status) == (state, "unavailable") and reason in point.status_reason
    assert point.efficiency_pct is None and point.loss_table is None


def test_a_part_above_its_limit_has_temperatures_but_no_efficiency(every_loss):
    # The winding settles, above what its insulation stands. The magnets are held, so that only the winding is too hot.
    point = coupled_point(every_loss, cooling(housing_h_W_m2K=200, insulation_class="B"), fixed_magnet_C=60, **(AT | dict(current_peak_A=11)))
    assert (point.state, point.status) == ("overheats", "experimental"), point.status_reason
    assert point.thermal.nodes["winding"].margin_K < 0 and point.torque_Nm > 0 and point.loss_table.total_loss_W > 0
    assert point.efficiency_pct is None and point.loss_table.efficiency_status == "unavailable"
    reason = point.loss_table.efficiency_status_reason
    assert reason == "The winding would settle above the temperature limit, so the motor holds this point for a short time only."
    assert point.status_reason.endswith(reason)


def test_magnets_past_the_hot_map_overheat_only_past_their_own_limit(tmp_path, every_loss):
    # These magnets stand 80 C, where the hot map also ends.
    hot = coupled_point(every_loss, cooling(extra_rotor_heat_W=40), **AT)
    assert hot.state == "overheats" and "above the hot map" in hot.status_reason
    # A hot map at 40 C ends first, and says nothing about the magnets.
    low = solved(tmp_path / "low", design(), high_C=40)
    warm = coupled_point(low, cooling(housing_h_W_m2K=200), **AT)
    assert warm.state == "outside_maps" and "above the hot map" in warm.status_reason
    for change in (dict(current_peak_A=21), dict(gamma_deg=91), dict(fixed_magnet_C=81)):
        point = coupled_point(every_loss, cooling(), **(AT | change))
        assert (point.state, point.status, point.efficiency_pct) == ("outside_maps", "unavailable", None)


def test_a_point_that_ends_just_outside_the_maps_is_not_settled(tmp_path):
    """The loop stops within its tolerance of the last field, and the maps can end inside that tolerance."""

    config = design()
    inside = coupled_point(solved(tmp_path, config), cooling(), **AT)
    assert inside.state == "settled" and 0 < inside.temperature_residual_K <= CouplingSettings().tolerance_K
    settles = inside.magnet_temperature_C
    beyond = coupled_point(solved(tmp_path, config, high_C=settles - 0.01), cooling(), **AT)
    assert (beyond.state, beyond.status) == ("outside_maps", "unavailable") and "above the hot map" in beyond.status_reason
    assert beyond.efficiency_pct is None and beyond.loss_table is None and beyond.torque_Nm is None
    # The last estimate stays, so a search still sees which losses were known there.
    assert beyond.thermal.nodes["magnets"].temperature_C == pytest.approx(settles, abs=0.2)
    assert beyond.thermal.winding_ac_loss_W is not None
    assert coupled_point(solved(tmp_path, config, high_C=settles + 0.01), cooling(), **AT).state == "settled"


def test_one_lookup_in_both_maps_is_the_lookup_in_the_map_between_them(every_loss):
    fields = BracketFields.of(every_loss)
    for celsius in (20, 47, 80):
        between = MapModel.from_map(interpolate_temperature_map(every_loss, celsius).map)
        for current, gamma in ((0, 0), (3.3, 12), (17, 71)):
            values, slot = fields.point(current, gamma).at(hot_map_weight(every_loss, celsius))
            expected = between.sample_points(np.array(float(current)), np.array(float(gamma)))
            assert {"torque", "lambda_d", "lambda_q", "stator_h", "stator_e", "rotor_h", "rotor_e", "magnet"} <= set(values)
            assert values == pytest.approx({name: float(expected[name]) for name in values}, rel=1e-12, abs=1e-12)
            assert slot.mean_squared_peak_T2 == pytest.approx(between.slot_field_record(current, gamma).mean_squared_peak_T2, rel=1e-12)
    shared, own = (coupled_point(every_loss, cooling(), fields=given, **AT) for given in (fields, None))
    assert shared == own


def test_standstill_settles_without_an_efficiency(every_loss):
    point = coupled_point(every_loss, cooling(), **(AT | dict(speed_rpm=0)))
    assert point.state == "settled" and point.efficiency_pct is None
    assert point.loss_table.efficiency_status_reason == "Efficiency needs a nonzero speed."
    assert point.loss_table.part("magnets").loss_W == 0


def test_a_torque_curve_keeps_the_table_and_an_older_point_still_opens(every_loss):
    limits = DriveLimits(dc_bus_V=48, peak_current_A=6, max_speed_rpm=3000)
    rating = thermal_rating(every_loss, cooling(), limits, speed_samples=2, current_samples=3, angle_samples=2)
    found = [row.point for row in rating.points if row.status == "experimental"]
    assert found and all(point.state == "settled" and isinstance(point.loss_table, LossTable) for point in found)
    older = found[0].model_dump(mode="json", exclude={"state", "loss_table", "input_power_W", "shaft_power_W", "efficiency_pct"})
    assert CoupledPoint.model_validate(older).state is None
