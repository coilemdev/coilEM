"""Heat placement and the boundary between recorded AC and DC feedback."""
from copy import deepcopy

import pytest

from backend.models import LossTable
from backend.thermal_network import thermal_estimate
from backend.thermal_reporting import thermal_run_losses
from tests.test_client_thermal import _with_rotor_loss
from tests.test_thermal_network import inputs, records
from tests.test_thermal_routes import client, point_body  # noqa: F401


def summary_with_heat():
    summary = _with_rotor_loss(2.5)["summary"]
    summary["rotor_iron_loss"]["magnets"] = dict(
        status="experimental", status_reason="Test", magnet_loss_W=1.5, magnet_loss_2d_W=3.0, length_factor=0.5)
    summary["winding_ac_loss"] = dict(status="experimental", status_reason="Test", winding_ac_loss_W=2.0,
                                       winding_skin_loss_W=0.25, winding_proximity_loss_W=1.75)
    return summary


@pytest.mark.parametrize("feedback", [False, True])
def test_point_conserves_every_heat_source_and_preserves_extra_heat(feedback):
    config, _, _, iron = records(mechanical=4)
    config.solve_params.current_amplitude_A = 4
    summary = summary_with_heat()
    summary["iron_loss"] = iron.model_dump(mode="json")
    winding, losses = thermal_run_losses(config, summary, iron)
    table = LossTable.from_breakdown(losses, iron, winding=winding)
    summary.update(loss_table=table.model_dump(mode="json"), loss_breakdown=losses.model_dump(mode="json"))
    original = losses
    old = deepcopy(summary)
    settings = inputs(cooling="forced_air", housing_h_W_m2K=40,
                      mechanical_split=dict(bearings=0.25, housing=0.5, rotor=0.25),
                      extra_rotor_heat_W=5, extra_rotor_heat_to_magnets_fraction=0.4)
    winding, losses = thermal_run_losses(config, summary, iron)
    estimate = thermal_estimate(config, settings, winding, losses, iron, with_copper_feedback=feedback)
    assert estimate.status == "experimental", estimate.status_reason
    assert not estimate.omitted_losses
    assert estimate.rotor_heating.internal_loss_status == "rotor_iron_and_magnet"
    assert estimate.rotor_heating.additional_heat_W == 5
    assert estimate.winding_ac_loss_W == 2
    assert any("overlap" in note for note in estimate.notes)
    dc = estimate.copper_feedback if feedback else original
    expected = {"winding": dc.copper_active_loss_W + 2, "end_winding": dc.copper_end_winding_loss_W,
                "teeth": 3, "yoke": 7, "rotor": 2.5 + 3 + 1, "magnets": 1.5 + 2, "housing": 2, "bearings": 1}
    for key, node in estimate.nodes.items():
        assert node.heat_W == pytest.approx(expected.get(key, 0))
    original_dc = table.part("copper_stack").loss_W + table.part("copper_end_turns").loss_W
    total = table.total_loss_W + dc.copper_active_loss_W + dc.copper_end_winding_loss_W - original_dc + 5
    direct = thermal_estimate(config, settings, winding, table, with_copper_feedback=feedback)
    assert direct.model_dump() == estimate.model_dump()
    assert estimate.total_heat_W == pytest.approx(total)
    assert estimate.rejected_heat_W == pytest.approx(total)
    assert estimate.energy_balance_error_W == pytest.approx(0, abs=1e-8)
    base = thermal_estimate(config, settings.model_copy(update={"extra_rotor_heat_W": 0}),
                            winding, losses, iron, with_copper_feedback=feedback)
    for name, value in estimate.baseline_without_extra_rotor_C.items():
        assert value == pytest.approx(base.nodes[name].temperature_C)
    assert summary == old


def test_legacy_point_marks_unknown_heat_without_assigning_measured_zero():
    config, winding, losses, iron = records()
    result = thermal_estimate(config, inputs(), winding, losses, iron)
    assert result.omitted_losses == ["winding_ac", "rotor_iron", "magnets"]
    assert result.winding_ac_loss_W is None and result.rotor_heating.magnet_loss_W is None


def test_point_route_uses_corrected_magnet_watts_and_adds_ac_once(client):  # noqa: F811
    body = point_body()
    summary = summary_with_heat()
    summary["iron_loss"] = body["source"]["summary"]["iron_loss"]
    body["source"]["summary"] = summary
    response = client.post("/performance/thermal/point", json=body)
    assert response.status_code == 200, response.text
    point = response.json()["result"]
    assert point["nodes"]["magnets"]["heat_W"] == 1.5
    assert point["nodes"]["rotor"]["heat_W"] == 2.5
    assert point["nodes"]["winding"]["heat_W"] == pytest.approx(point["copper_feedback"]["copper_active_loss_W"] + 2)
    assert point["nodes"]["end_winding"]["heat_W"] == point["copper_feedback"]["copper_end_winding_loss_W"]


def test_python_client_routes_ac_and_magnet_heat_from_the_same_summary():
    from backend import client as coilem
    from tests.test_client_thermal import PARITY, SPLIT

    summary = summary_with_heat()
    request = PARITY["designs"]["high_speed_saved"]
    source = coilem.Result({"summary": summary}, request=request)
    point = coilem.thermal(source, inputs={"mechanical_split": SPLIT}, copper_feedback=False)
    assert point.data["winding_ac_loss_W"] == 2
    assert point.parts["magnets"]["heat_W"] == 1.5
    assert point.parts["rotor"]["heat_W"] == 2.5
    assert point.data["omitted_losses"] == []


def test_zero_measured_watts_are_kept_distinct_from_missing_watts():
    config, _, _, iron = records()
    summary = summary_with_heat()
    summary["winding_ac_loss"].update(winding_ac_loss_W=0, winding_skin_loss_W=0, winding_proximity_loss_W=0)
    summary["rotor_iron_loss"]["magnets"] = dict(status="unavailable", status_reason="Missing fields")
    winding, losses = thermal_run_losses(config, summary, iron)
    result = thermal_estimate(config, inputs(), winding, losses, iron)
    assert result.winding_ac_loss_W == 0
    assert result.omitted_losses == ["magnets"]


def test_missing_stator_iron_in_table_returns_an_unavailable_card(client):  # noqa: F811
    from backend.loss_breakdown import operating_point_losses
    from backend.models import IronLoss

    config, _, _, _ = records()
    iron = IronLoss(validated_max_frequency_Hz=1000, validated_max_flux_density_T=1.5,
                    status="unavailable", status_reason="No stator field", steel="M350-50A")
    winding, losses = operating_point_losses(config, 1, iron)
    table = LossTable.from_breakdown(losses, iron, winding=winding)
    body = point_body()
    body["source"]["summary"].update(iron_loss=iron.model_dump(mode="json"), loss_table=table.model_dump(mode="json"))
    response = client.post("/performance/thermal/point", json=body)
    assert response.status_code == 200, response.text
    point = response.json()["result"]
    assert point["status"] == "unavailable" and "stator iron loss" in point["status_reason"]
    assert "stator_iron" in point["omitted_losses"]


def test_hot_winding_keeps_cooling_advice_and_includes_ac_but_gives_no_current_target():
    from backend.thermal_guidance import explain_unavailable
    from backend.thermal_network import build_network, solve_network

    config, _, _, iron = records()
    config.solve_params.current_amplitude_A = 30
    config.solve_params.winding_temperature_C = 20
    winding, losses = thermal_run_losses(config, summary_with_heat(), iron)
    table = LossTable.from_breakdown(losses, iron, winding=winding)
    entered = inputs()
    fixed, _, _ = solve_network(build_network(config, entered, winding, losses, iron))
    hottest = max(fixed["winding"], fixed["end_winding"])
    for source in (table, losses):
        result = thermal_estimate(config, entered, winding, source, iron, with_copper_feedback=True)
        text = explain_unavailable(result, config, entered, winding, source, iron).status_reason
        assert "faster than still air can carry it away" in text
        assert f"would reach about {hottest:.0f}" in text
        assert "lower the phase current" in text and "instead of" not in text
