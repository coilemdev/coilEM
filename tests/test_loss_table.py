"""One loss table by part: the recorded numbers, unchanged, and no zero for an unknown loss."""

import re

import pytest
from pydantic import ValidationError

from backend.drive_performance import MapModel, efficiency_map
from backend.loss_breakdown import operating_point_losses
from backend.models import (
    LOSS_PART_KEYS,
    EfficiencyMap,
    FluxLinkageMapPoint,
    IronLoss,
    LossBreakdown,
    LossPart,
    LossTable,
    RotorIronLoss,
    SolveSummary,
)
from backend.models.magnet_eddy import MagnetEddyLoss
from backend.models.performance import (
    PHASE_RESISTANCE_DERIVED_WIRE_STATUS_REASON,
    PHASE_RESISTANCE_STATUS_REASON,
    PHASE_RESISTANCE_UNRECORDED_STATUS_REASON,
)
from backend.models.winding_ac import WindingAcLoss
from tests.test_drive_performance import LIMITS, _map
from tests.test_rotor_loss_accounting import config, rotor, stator
from tests.test_rotor_loss_integration import rotor_map

SUMMARY = dict(avg_torque_Nm=2.0, torque_ripple_pct=1.0, back_emf_fundamental_V=10.0, back_emf_thd_pct=0.0, peak_flux_density_teeth_T=1.5,
               peak_flux_density_yoke_T=1.2, solve_time_s=1.0)


def breakdown(iron=None, rotor_loss=None, **changes):
    return operating_point_losses(config(), 2.0, iron or stator(), rotor_iron_loss=rotor_loss)[1].model_copy(update=changes)


def test_every_part_is_the_recorded_number_and_they_add_up_to_the_recorded_total():
    iron = stator().model_copy(update={"iron_teeth_loss_W": 25.0, "iron_yoke_loss_W": 15.0})
    losses = breakdown(iron, rotor())
    table = LossTable.from_breakdown(losses, iron, rotor())
    assert [part.key for part in table.parts] == list(LOSS_PART_KEYS)
    assert table.part("copper_stack").loss_W == losses.copper_active_loss_W
    assert table.part("copper_end_turns").loss_W == losses.copper_end_winding_loss_W
    assert table.part("stator_iron").components_W == {"hysteresis": 30.0, "lamination_eddy": 10.0}
    assert table.part("stator_iron").locations_W == {"teeth": 25.0, "yoke": 15.0}
    assert table.part("rotor_iron").components_W == {"hysteresis": 2.0, "lamination_eddy": 3.0}
    assert table.part("rotor_iron").method == "rotor_material_harmonic/v1"
    assert table.part("mechanical").loss_W == 5.0 and table.part("mechanical").status == "entered"
    assert (table.total_loss_W, table.efficiency_pct) == (losses.total_loss_W, losses.efficiency_pct)
    assert sum(part.loss_W or 0.0 for part in table.parts) == pytest.approx(losses.total_loss_W, rel=1e-12)
    assert table.left_out == ("winding_ac", "magnets")


def test_a_loss_that_was_not_calculated_has_a_reason_and_no_zero():
    table = LossTable.from_breakdown(breakdown())
    for key in ("winding_ac", "rotor_iron", "magnets"):
        part = table.part(key)
        assert part.loss_W is None and part.status == "not_calculated" and part.status_reason
    missing = RotorIronLoss(status="unavailable", steel="M350-50A", status_reason="Sector rotor loss is deferred.")
    part = LossTable.from_breakdown(breakdown(rotor_loss=missing), rotor=missing).part("rotor_iron")
    assert (part.loss_W, part.status, part.status_reason) == (None, "unavailable", "Sector rotor loss is deferred.")


def test_a_calculated_zero_stays_a_zero():
    part = LossTable.from_breakdown(breakdown(rotor_loss=rotor(0, 0)), rotor=rotor(0, 0)).part("rotor_iron")
    assert part.loss_W == 0.0 and part.status == "experimental" and part.components_W == {"hysteresis": 0.0, "lamination_eddy": 0.0}


def test_only_a_loss_without_a_number_is_called_unavailable():
    """A recorded reason is kept as it is. Without one, a calculated loss gives none, also when it is 0 W."""

    def reasons(iron, rotor_loss, why=None):
        losses = breakdown(iron, rotor_loss, iron_loss_status_reason=why, rotor_iron_loss_status_reason=why)
        table = LossTable.from_breakdown(losses)
        return [(part.loss_W, part.status_reason) for part in (table.part("stator_iron"), table.part("rotor_iron"))]

    zero = stator().model_copy(update={"iron_loss_W": 0.0, "iron_hysteresis_loss_W": 0.0, "iron_eddy_loss_W": 0.0})
    none = IronLoss(status="unavailable", steel="M350-50A", status_reason="No sweep.",
                    validated_max_frequency_Hz=1000.0, validated_max_flux_density_T=1.8)
    missing = RotorIronLoss(status="unavailable", steel="M350-50A", status_reason="No turn.")
    assert reasons(stator(), rotor(1, 2)) == [(40.0, None), (3.0, None)]
    assert reasons(zero, rotor(0, 0)) == [(0.0, None), (0.0, None)]
    assert reasons(none, missing) == [(None, "Stator iron loss is unavailable for this run."), (None, "Rotor iron loss is unavailable for this run.")]
    assert reasons(stator(), rotor(1, 2), "Estimate.") == [(40.0, "Estimate."), (3.0, "Estimate.")]
    assert reasons(none, missing, "No sweep.") == [(None, "No sweep."), (None, "No sweep.")]


def test_no_entered_mechanical_loss_is_not_a_calculated_zero():
    losses = breakdown()
    losses = losses.model_copy(update={"mechanical_loss_W": 0.0, "total_loss_W": losses.total_loss_W - 5.0})
    assert LossTable.from_breakdown(losses).part("mechanical").status == "not_entered"


def test_the_summary_makes_its_table_and_keeps_one_it_was_given():
    losses = breakdown()
    summary = SolveSummary(**SUMMARY, loss_breakdown=losses, iron_loss=stator())
    assert summary.loss_table == LossTable.from_breakdown(losses, stator())
    assert SolveSummary.model_validate_json(summary.model_dump_json()) == summary
    assert SolveSummary(**SUMMARY).loss_table is None


def test_a_run_saved_before_the_table_opens_with_one():
    saved = SolveSummary(**SUMMARY, loss_breakdown=breakdown(), iron_loss=stator()).model_dump(mode="json")
    expected = saved.pop("loss_table")
    assert SolveSummary.model_validate(saved).model_dump(mode="json")["loss_table"] == expected
    assert LossTable.from_summary(saved).model_dump(mode="json") == expected
    assert LossTable.from_summary({}) is None


def test_a_saved_run_with_an_incomplete_loss_record_still_opens_without_a_table():
    assert LossTable.from_summary({"loss_breakdown": {"efficiency_pct": 95.2, "copper_loss_W": 40.0}}) is None


@pytest.mark.parametrize("wire, status, reason", [
    (True, "qualified", PHASE_RESISTANCE_STATUS_REASON),
    (False, "experimental", PHASE_RESISTANCE_DERIVED_WIRE_STATUS_REASON),
])
def test_copper_loss_is_only_as_good_as_its_phase_resistance(wire, status, reason):
    design = config()
    if not wire:
        design = design.model_copy(update={"winding": design.winding.model_copy(update={"wire": None})})
    winding, losses = operating_point_losses(design, 2.0, stator())
    assert winding.status == status
    summary = SolveSummary(**SUMMARY, loss_breakdown=losses, iron_loss=stator(), winding_resistance=winding)
    saved = summary.model_dump(mode="json")
    saved.pop("loss_table")
    result = efficiency_map(_map(0.0005, 0.0005), LIMITS, copper_active_fraction=winding.active_fraction, **KWARGS)
    for table in (summary.loss_table, LossTable.from_summary(saved), LossTable.from_map(result, 0, 0, winding)):
        for key in ("copper_stack", "copper_end_turns"):
            assert (table.part(key).status, table.part(key).status_reason) == (status, reason)


def test_copper_loss_without_a_recorded_status_is_not_called_qualified():
    winding, losses = operating_point_losses(config(), 2.0, stator())
    saved = SolveSummary(**SUMMARY, loss_breakdown=losses, iron_loss=stator(), winding_resistance=winding).model_dump(mode="json")
    saved.pop("loss_table")
    for name in ("status", "status_reason"):
        saved["winding_resistance"].pop(name)
    without_record = {name: value for name, value in saved.items() if name != "winding_resistance"}
    for table in (LossTable.from_summary(saved), SolveSummary.model_validate(saved).loss_table, LossTable.from_summary(without_record)):
        part = table.part("copper_stack")
        assert (part.status, part.status_reason) == ("experimental", PHASE_RESISTANCE_UNRECORDED_STATUS_REASON)


def test_a_saved_teeth_and_yoke_split_that_does_not_add_up_is_left_out_instead_of_refusing_the_run():
    iron = stator().model_copy(update={"iron_teeth_loss_W": 25.0, "iron_yoke_loss_W": 25.0})
    assert LossTable.from_breakdown(breakdown(), iron).part("stator_iron").locations_W == {}


@pytest.mark.parametrize("change", [
    {"status": "unavailable", "status_reason": "Why"},
    {"status": "not_calculated", "status_reason": "Why"},
    {"loss_W": None},
    {"loss_W": None, "status": "unavailable"},
    {"components_W": {"dc": 3.0}},
    {"components_W": {"dc": float("nan")}},
])
def test_a_part_cannot_contradict_itself(change):
    with pytest.raises(ValidationError):
        LossPart(**({"key": "copper_stack", "loss_W": 5.0, "status": "qualified"} | change))


def test_a_table_needs_every_part_and_the_right_total():
    values = LossTable.from_breakdown(breakdown()).model_dump()
    with pytest.raises(ValidationError, match="every part once"):
        LossTable.model_validate({**values, "parts": values["parts"][:-1]})
    with pytest.raises(ValidationError, match="total_loss_W"):
        LossTable.model_validate({**values, "total_loss_W": values["total_loss_W"] + 1})


# Every watt field of a loss in the public records, and the part it is recorded under. A new loss
# belongs in the table: a field that is not listed here fails the test below.
KNOWN_LOSS_FIELDS = {
    "copper_loss_W": "copper", "copper_active_loss_W": "copper_stack", "copper_end_winding_loss_W": "copper_end_turns",
    "iron_loss_W": "stator_iron", "iron_hysteresis_loss_W": "stator_iron", "iron_eddy_loss_W": "stator_iron",
    "iron_teeth_loss_W": "stator_iron", "iron_yoke_loss_W": "stator_iron", "stator_iron_loss_W": "stator_iron",
    "rotor_iron_loss_W": "rotor_iron", "rotor_hysteresis_loss_W": "rotor_iron", "rotor_lamination_eddy_loss_W": "rotor_iron",
    "mechanical_loss_W": "mechanical", "mechanical_loss_by_speed_W": "mechanical", "total_loss_W": "total",
    "magnet_loss_W": "magnets", "magnet_loss_2d_W": "magnets", "loss_by_magnet_W": "magnets",
    "winding_ac_loss_W": "winding_ac", "winding_skin_loss_W": "winding_ac", "winding_proximity_loss_W": "winding_ac",
}


@pytest.mark.parametrize("model", [
    SolveSummary, LossBreakdown, IronLoss, RotorIronLoss, WindingAcLoss, MagnetEddyLoss, EfficiencyMap, FluxLinkageMapPoint])
def test_no_loss_is_reported_outside_the_table(model):
    losses = {name for name in model.model_fields if re.search(r"loss\w*_W$", name)}
    assert losses <= KNOWN_LOSS_FIELDS.keys(), "record a new loss as a part of LossTable"


def test_every_part_with_a_value_is_drawn_in_the_report():
    from backend.public_report import _LOSS_SEGMENTS

    assert {segment[2] for segment in _LOSS_SEGMENTS} == set(LOSS_PART_KEYS)


KWARGS = dict(phase_resistance_ohm=0.05, winding_temperature_C=80, mechanical_loss_W=4.0, speed_points=4, torque_points=4)


@pytest.mark.parametrize("flux_map", [_map(0.0005, 0.0005), rotor_map()], ids=["stator only", "with rotor"])
def test_a_map_point_has_the_same_table(flux_map):
    result = efficiency_map(flux_map, LIMITS, copper_active_fraction=0.6, **KWARGS)
    assert result.mechanical_loss_by_speed_W == [4.0] * 4
    checked = 0
    for row in range(4):
        for column in range(4):
            table = LossTable.from_map(result, row, column)
            if result.efficiency_pct[row][column] is None:
                assert table is None
                continue
            copper = result.copper_loss_W[row][column]
            assert table.part("copper_stack").loss_W + table.part("copper_end_turns").loss_W == pytest.approx(copper, rel=1e-12)
            rotor_loss = table.part("rotor_iron").loss_W or 0.0
            assert table.part("stator_iron").loss_W + rotor_loss == pytest.approx(result.iron_loss_W[row][column], rel=1e-12)
            assert table.total_loss_W == pytest.approx(copper + result.iron_loss_W[row][column] + 4.0, rel=1e-12)
            checked += 1
    assert checked


def test_a_map_point_with_a_number_is_never_called_missing():
    result = efficiency_map(rotor_map(), LIMITS, copper_active_fraction=0.6, **KWARGS).model_copy(update={"status_reason": None})
    table = LossTable.from_map(result, 0, 0)
    assert all(table.part(key).loss_W > 0 and table.part(key).status_reason is None for key in ("stator_iron", "rotor_iron"))
    without = result.model_copy(update={"stator_iron_loss_W": None, "rotor_iron_loss_status": "unavailable"})
    table = LossTable.from_map(without, 0, 0)
    assert table.part("stator_iron").status_reason == "The map has no stator iron loss."
    assert table.part("rotor_iron").status_reason == "The map has no rotor iron loss."


def test_a_map_saved_before_the_split_still_opens():
    result = efficiency_map(_map(0.0005, 0.0005), LIMITS, **KWARGS)
    saved = result.model_dump(mode="json")
    for name in ("stator_iron_loss_W", "copper_active_fraction", "mechanical_loss_by_speed_W"):
        saved.pop(name)
    opened = EfficiencyMap.model_validate(saved)
    assert opened.mechanical_loss_at(3) == 4.0
    assert LossTable.from_map(opened, 0, 0) is None


def test_the_map_model_keeps_stator_iron_apart_from_the_rotors():
    model = MapModel.from_map(rotor_map())
    values = model.sample_points([20.0], [30.0])
    assert values["stator_h"][0] == pytest.approx(20) and values["rotor_h"][0] == pytest.approx(2)
    assert values["stator_h"][0] + values["rotor_h"][0] == pytest.approx(values["iron_h"][0], rel=1e-12)
    alone = MapModel.from_map(_map(0.0005, 0.0005)).sample_points([20.0], [30.0])
    assert alone["stator_h"][0] == alone["iron_h"][0] and alone["stator_e"][0] == alone["iron_e"][0]


def test_the_python_client_reads_the_table():
    from backend.client import Result

    losses = breakdown()
    result = Result({"summary": {"loss_breakdown": losses.model_dump(mode="json")}, "solve_metadata": {}})
    assert result.losses.part("stator_iron").loss_W == losses.iron_loss_W
    assert result.losses.part("magnets").loss_W is None
    assert Result({"summary": {}, "solve_metadata": {}}).losses is None
