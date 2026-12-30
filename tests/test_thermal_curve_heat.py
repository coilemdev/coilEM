"""Temperature maps and direct verification must charge the same heat sources."""
import pytest

from backend.magnet_temperature import br_scale
from backend.models import DriveLimits
from backend.temperature_maps import solve_temperature_bracket
from backend.thermal_rating import coupled_point, verify_limiting_point
from tests.test_temperature_maps import RotorLossSolver, with_rotor_loss
from tests.test_thermal_rating import cooling


@pytest.fixture
def bracket(tmp_path):
    return solve_temperature_bracket(with_rotor_loss(), 20, 80, peak_current_A=20, solve=RotorLossSolver(), store_root=tmp_path)


def point_at(bracket, fraction=1.0):
    return coupled_point(bracket, cooling(), speed_rpm=bracket.low.reference_speed_rpm * fraction,
                         current_peak_A=10, gamma_deg=45)


@pytest.mark.parametrize("fraction", [0, 0.5, 1])
def test_sampled_heat_is_applied_to_the_correct_part_once(bracket, fraction):
    point = point_at(bracket, fraction)
    assert point.status == "experimental", point.status_reason
    t = point.thermal
    # The map interpolation at convergence uses the previous iterate, within 0.1 K of the result.
    scale = br_scale(bracket.design.materials.magnet_grade, point.magnet_temperature_C)
    stator = scale * (2 * fraction + fraction**2)
    rotor = scale * (2 * fraction + 3 * fraction**2)
    magnets = scale * 4 * fraction**2
    assert t.nodes["teeth"].heat_W + t.nodes["yoke"].heat_W == pytest.approx(stator, rel=0.00025)
    assert t.nodes["rotor"].heat_W == pytest.approx(rotor, rel=0.00025)
    assert t.nodes["magnets"].heat_W == pytest.approx(magnets, rel=0.00025)
    assert t.total_heat_W == pytest.approx(stator + rotor + magnets + t.copper_feedback.copper_loss_W, rel=0.00025)
    assert t.rejected_heat_W == pytest.approx(t.total_heat_W)
    assert t.omitted_losses == ["winding_ac"]


def test_direct_solve_includes_rotor_and_magnets_and_keeps_the_bands(bracket):
    limits = DriveLimits(dc_bus_V=600, peak_current_A=20, max_speed_rpm=10000)
    point = point_at(bracket)
    assert point.status == "experimental", point.status_reason
    verify_limiting_point(bracket, cooling(), limits, point, RotorLossSolver())
    assert point.verification_status == "PASS", point.verification_reason
    assert point.verification_metrics["rotor_iron_loss_W"] == pytest.approx(point.thermal.nodes["rotor"].heat_W, rel=0.00025)
    assert point.verification_metrics["magnet_loss_W"] == pytest.approx(point.thermal.nodes["magnets"].heat_W, rel=0.00025)
    point.thermal.nodes["magnets"].temperature_C += 50
    verify_limiting_point(bracket, cooling(), limits, point, RotorLossSolver())
    assert point.verification_status == "FAIL" and "temperature: magnets" in point.verification_reason


def test_missing_requested_heat_withholds_the_point(tmp_path):
    partial = solve_temperature_bracket(with_rotor_loss(), 20, 80, peak_current_A=20, store_root=tmp_path,
                                        solve=RotorLossSolver(without_magnets=[(20, 10.0, 45.0)]))
    point = point_at(partial)
    assert point.status == "unavailable" and "magnet loss" in point.status_reason


def test_direct_verification_cannot_silently_drop_the_magnet_loss(bracket):
    point = point_at(bracket)
    assert point.status == "experimental"
    solver = RotorLossSolver(without_magnets=[(point.magnet_temperature_C, 10.0, 45.0)])
    verify_limiting_point(bracket, cooling(), DriveLimits(dc_bus_V=600, peak_current_A=20, max_speed_rpm=10000), point, solver)
    assert point.status == "unavailable" and point.verification_status == "FAIL"
    assert "magnet loss" in point.verification_reason


def test_slot_heat_falls_as_the_winding_warms_and_is_counted_once(tmp_path, monkeypatch):
    from backend import thermal_rating
    from tests.test_winding_ac_loss import design, record

    class SlotSolver(RotorLossSolver):
        def __call__(self, config):
            result = super().__call__(config)
            # Keep the field constant to isolate the winding temperature effect.
            result.summary.winding_ac_loss = record(config)
            return result

    motor = with_rotor_loss()
    motor = motor.model_copy(update={"winding": motor.winding.model_copy(update={"wire": design().winding.wire})})
    maps = solve_temperature_bracket(motor, 20, 80, peak_current_A=20, solve=SlotSolver(), store_root=tmp_path)
    series = []
    calculate_ac = thermal_rating.winding_ac_loss_record

    def measured(config, winding, field, *, whole_cycle):
        ac = calculate_ac(config, winding, field, whole_cycle=whole_cycle)
        series.append((winding.winding_temperature_C, winding.phase_resistance_ohm, ac.winding_ac_loss_W))
        return ac

    monkeypatch.setattr(thermal_rating, "winding_ac_loss_record", measured)
    point = point_at(maps)
    assert point.status == "experimental", point.status_reason
    assert len(series) == point.iterations > 1
    cold, hot = series[0], series[-1]
    assert hot[0] > cold[0] and hot[1] > cold[1] and 0 < hot[2] < cold[2]
    heat = point.thermal
    assert heat.winding_ac_loss_W == hot[2]
    assert not heat.omitted_losses
    assert heat.nodes["winding"].heat_W + heat.nodes["end_winding"].heat_W == pytest.approx(
        heat.copper_feedback.copper_loss_W + hot[2])
    assert heat.total_heat_W == pytest.approx(heat.rejected_heat_W)
    limits = DriveLimits(dc_bus_V=600, peak_current_A=20, max_speed_rpm=10000)
    verify_limiting_point(maps, cooling(), limits, point, SlotSolver())
    assert point.verification_status == "PASS", point.verification_reason
    assert point.verification_metrics["winding_ac_loss_W"] == pytest.approx(hot[2], rel=5e-4)
    verify_limiting_point(maps, cooling(), limits, point, RotorLossSolver())
    assert point.verification_status == "FAIL" and "AC winding loss" in point.verification_reason


@pytest.mark.parametrize("control,h,heat", [
    ("mtpa", 180, "partly known"), ("least_loss", 300, "partly known"), ("mtpa", 300, "unknown"), ("mtpa", 300, "no wire"),
])
def test_curve_never_rewards_an_omitted_ac_loss(tmp_path, control, h, heat):
    from backend.models.config import SolveOptionsConfig, WireSpec
    from backend.models.slot_field import SlotFieldHarmonics
    from backend.thermal_rating import thermal_rating
    from backend.thermal_reporting import missing_speed_label
    from backend.winding_ac_loss import winding_ac_loss_record
    from backend.winding_resistance import winding_resistance
    from tests.test_flux_linkage_map import _config

    class SlotSolver(RotorLossSolver):
        def __call__(self, config):
            out = super().__call__(config)
            # Only a strong 11th harmonic makes this strand too thick at 21,000 rpm.
            strong = heat == "unknown" or config.solve_params.current_amplitude_A > 10
            field = SlotFieldHarmonics(orders=[1, 3, 5, 11], positions=48,
                                       mean_squared_peak_T2=[0.03, 0.008, 0.001, 0.003 if strong else 0.0])
            out.summary.winding_ac_loss = winding_ac_loss_record(
                config, winding_resistance(config), field, whole_cycle=True)
            return out

    c = _config()
    wire = None if heat == "no wire" else WireSpec(wire_bare_diameter_mm=1.35, strands_in_hand=1)
    winding = c.winding.model_copy(update=dict(turns_per_coil=10, wire=wire))
    motor = c.model_copy(update=dict(winding=winding, solve_options=SolveOptionsConfig(rotor_iron_loss=False)))
    solver = SlotSolver()
    maps = solve_temperature_bracket(motor, 20, 80, peak_current_A=20, solve=solver, store_root=tmp_path)
    inputs = cooling(housing_h_W_m2K=h, end_space_h_W_m2K=h, airgap_h_W_m2K=50, insulation_class="B")
    limits = DriveLimits(dc_bus_V=2000, peak_current_A=20, max_speed_rpm=21000)
    result = thermal_rating(maps, inputs, limits, speed_samples=2, current_samples=5, angle_samples=3,
                            control=control, direct_solve=solver)
    standstill, row = result.points
    # No field alternates at standstill, so the strand cannot be too thick there.
    assert standstill.status == "experimental", standstill.status_reason
    if heat == "unknown" or h == 180:
        # Points within the limits remain, but only because their AC heat is missing.
        # At h = 180 every point that has it is too hot.
        assert row.status == "unavailable" and row.point is None
        assert row.status_reason.startswith("The AC loss of the winding is unknown here")
        assert row.status_reason.count("skin depths") == 1  # one reason, not one per sampled point
        assert missing_speed_label(row.status_reason) == "AC loss of the winding unknown"
        return
    assert row.status == "experimental", row.status_reason
    assert row.point.thermal.omitted_losses.count("winding_ac") == (heat == "no wire")
    assert row.point.state == "settled"
    if heat != "no wire":
        assert row.point.thermal.winding_ac_loss_W > 0
