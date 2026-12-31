import pytest

from backend import thermal_network as tn
from tests.test_thermal_network import inputs, records


@pytest.mark.parametrize("feedback", [True, False])
def test_paths_reuse_geometry_but_recompute_heat_and_feedback(monkeypatch, feedback):
    config, winding, losses, iron = records(split=False)
    cooling = inputs(extra_rotor_heat_W=1)
    revised = losses.model_copy(update={"winding_ac_loss_W": 4.2, "rotor_iron_loss_W": 3.0,
                                        "magnet_loss_W": 2.5, "phase_current_rms_A": 2.0})

    def estimate(load, cache=None):
        return tn.thermal_estimate(config, cooling, winding, load, iron, with_copper_feedback=feedback,
                                   path_cache=cache)

    expected = estimate(revised)
    assert expected.status == "experimental"
    build = tn.build_geometry_ir
    calls = []

    def count(c):
        calls.append(c)
        return build(c)

    monkeypatch.setattr(tn, "build_geometry_ir", count)
    cache = tn.ThermalPathCache()
    if feedback:
        assert estimate(losses, cache).status == "unavailable"
    first = estimate(losses.model_copy(update={"phase_current_rms_A": 1.0}), cache)
    assert first.status == "experimental"
    first.network.links[0].resistance_K_W *= 2
    first.network.heat_W["winding"] = 999
    config.solve_params.magnet_temperature_C = 70
    assert estimate(revised, cache) == expected
    assert len(calls) == 1
    assert estimate(losses.model_copy(update={"mechanical_loss_W": 10}), cache).status == "unavailable"


def test_edited_inputs_and_geometry_invalidate_paths():
    config, winding, losses, iron = records()
    cooling = inputs()
    cache = tn.ThermalPathCache()

    def checked():
        expected = tn.thermal_estimate(config, cooling, winding, losses, iron)
        assert expected.status == "experimental"
        assert tn.thermal_estimate(config, cooling, winding, losses, iron, path_cache=cache) == expected
        return expected.network

    initial = checked()
    cooling.housing_h_W_m2K *= 2
    cooler = checked()
    assert cooler != initial
    winding.copper_fill *= 0.95
    fill = checked()
    assert fill != cooler
    config.stator.stack_length_mm *= 1.1
    assert checked() != fill
