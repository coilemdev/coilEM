"""One set of part temperatures, and the inputs the 0.8.0 loss models read."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from backend.loss_breakdown import operating_point_losses
from backend.magnet_temperature import solve_magnet_br_scale, solve_magnet_remanence_t
from backend.models import IronLoss, MotorConfig
from backend.part_temperatures import PartTemperatures

DESIGN = {
    "topology": "SPM",
    "stator": {"OD_mm": 100, "ID_mm": 60, "stack_length_mm": 40, "slot_count": 12, "slot_depth_mm": 12, "slot_opening_mm": 3,
               "tooth_width_mm": 8, "yoke_thickness_mm": 8},
    "rotor": {"OD_mm": 52, "ID_mm": 20, "magnet_thickness_mm": 3, "magnet_width_mm": 16, "pole_count": 10},
    "winding": {"type": "concentrated", "layers": 2, "turns_per_coil": 40, "coil_span_slots": 1,
                "wire": {"wire_bare_diameter_mm": 0.8}},
    "materials": {"magnet_grade": "N42"},
    "solve_params": {"current_amplitude_A": 10, "rated_speed_rpm": 3000, "mechanical_loss_W": 5},
}
IRON = IronLoss(status="experimental", steel="M350-50A", electrical_frequency_Hz=250, iron_loss_W=12.0, iron_hysteresis_loss_W=8.0,
                iron_eddy_loss_W=4.0, stator_iron_mass_kg=1, validated_max_frequency_Hz=1000, validated_max_flux_density_T=1.5)


def design(**groups) -> MotorConfig:
    data = {**DESIGN, **{name: {**DESIGN[name], **values} for name, values in groups.items()}}
    return MotorConfig.model_validate(data)


def outputs(config: MotorConfig) -> dict:
    """Every result that could follow a temperature, without a field solve."""

    winding, losses = operating_point_losses(config, 5.0, IRON)
    return {"resistance": winding.phase_resistance_ohm, "copper": losses.copper_loss_W, "iron": losses.iron_loss_W,
            "mechanical": losses.mechanical_loss_W, "total": losses.total_loss_W, "efficiency": losses.efficiency_pct,
            "magnet strength": solve_magnet_br_scale(config), "remanence": solve_magnet_remanence_t(config)}


@pytest.mark.parametrize("part, moves", [
    ("winding", {"resistance", "copper", "total", "efficiency"}),
    ("magnets", {"magnet strength", "remanence"}),
    ("stator", set()),
    ("rotor", set()),
])
def test_each_temperature_moves_only_its_own_results(part, moves):
    config = design()
    before = outputs(config)
    after = outputs(PartTemperatures(**{f"{part}_C": 90.0}).apply_to(config))
    assert {name for name in before if after[name] != before[name]} == moves


def test_an_unset_temperature_leaves_the_design_as_it_is():
    config = design()
    assert PartTemperatures.from_config(config) == PartTemperatures()
    assert PartTemperatures().apply_to(config) is config
    assert PartTemperatures(stator_C=90, rotor_C=80).apply_to(config).model_dump_json() == config.model_dump_json()
    assert PartTemperatures().used_C("winding") == PartTemperatures().used_C("magnets") == 20.0
    # Setting one part keeps what the design says about the other.
    warm = design(solve_params={"magnet_temperature_C": 60})
    assert PartTemperatures(winding_C=110).apply_to(warm).solve_params.magnet_temperature_C == 60


def test_the_entered_set_makes_the_round_trip():
    config = design(solve_params={"winding_temperature_C": 95, "magnet_temperature_C": 60})
    entered = PartTemperatures.from_config(config)
    assert (entered.winding_C, entered.magnets_C, entered.basis) == (95, 60, "entered")
    assert entered.apply_to(design()).model_dump_json() == config.model_dump_json()


def test_the_running_set_comes_from_the_thermal_estimate():
    nodes = {name: SimpleNamespace(temperature_C=value) for name, value in
             {"winding": 101.0, "teeth": 88.0, "yoke": 81.0, "rotor": 70.0, "magnets": None, "housing": 60.0}.items()}
    running = PartTemperatures.from_thermal(nodes)
    assert running == PartTemperatures(winding_C=101, stator_C=88, rotor_C=70, magnets_C=None, basis="running")
    assert PartTemperatures.from_thermal({}) == PartTemperatures(basis="running")


NEW_FIELDS = {
    "rotor": {"magnet_segments_across_width": 4, "magnet_segments_along_stack": 10},
    "materials": {"magnet_resistivity_uohm_m": 1.5},
    "solve_params": {"mechanical_reference_speed_rpm": 3000.0, "mechanical_air_drag_share": 0.25},
}


def test_new_inputs_left_empty_are_not_in_the_saved_design():
    data = design().model_dump(mode="json")
    empty = design(**{group: dict.fromkeys(fields) for group, fields in NEW_FIELDS.items()})
    assert empty.model_dump(mode="json") == data
    for group, fields in NEW_FIELDS.items():
        assert not set(fields) & set(data[group])


def test_new_inputs_are_saved_and_change_nothing_yet():
    config = design(**NEW_FIELDS)
    data = config.model_dump(mode="json")
    for group, fields in NEW_FIELDS.items():
        assert {name: data[group][name] for name in fields} == fields
    assert MotorConfig.model_validate(data) == config
    assert outputs(config) == outputs(design())


@pytest.mark.parametrize("group, values", [
    ("rotor", {"magnet_segments_across_width": 0}),
    ("rotor", {"magnet_segments_along_stack": 0}),
    ("materials", {"magnet_resistivity_uohm_m": 0}),
    ("solve_params", {"mechanical_reference_speed_rpm": 0, "mechanical_air_drag_share": 0.5}),
    ("solve_params", {"mechanical_reference_speed_rpm": 3000, "mechanical_air_drag_share": 1.1}),
])
def test_new_inputs_refuse_values_without_a_meaning(group, values):
    design(**{group: NEW_FIELDS[group]})
    refused = next(name for name, value in values.items() if value in (0, 1.1))
    with pytest.raises(ValidationError) as error:
        design(**{group: values})
    assert [item["loc"][-1] for item in error.value.errors()] == [refused]


@pytest.mark.parametrize("values", [{"mechanical_reference_speed_rpm": 3000}, {"mechanical_air_drag_share": 0.0}])
def test_the_speed_law_needs_both_inputs(values):
    with pytest.raises(ValidationError, match="together, or leave both out"):
        design(solve_params=values)
