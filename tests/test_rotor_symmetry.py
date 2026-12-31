"""How often a turn repeats for the rotor, from the winding alone."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from backend.excitation import resolve_phase_current_sample
from backend.models import MotorConfig
from backend.rotor_symmetry import equal_magnet_span_deg, parts_per_turn, slot_current_phasors

FIXTURES = Path(__file__).resolve().parents[1] / "benchmarks/g-v2.0/fixtures"


def motor(name="inner_spm", **winding) -> MotorConfig:
    raw = json.loads((FIXTURES / f"loss_{name}_loaded_3000rpm.json").read_text(encoding="utf-8"))
    raw = raw.get("config", raw)
    raw["winding"].update(winding)
    return MotorConfig.model_validate(raw)


# The parts found in the harmonics of solved full turns: only multiples of these orders carry loss.
@pytest.mark.parametrize("name, parts", [("inner_spm", 6), ("flat_ipm", 6), ("outer_spm", 6), ("distributed_spm", 24)])
def test_the_winding_gives_the_parts_seen_in_solved_turns(name, parts):
    assert parts_per_turn(motor(name)) == parts


@pytest.mark.parametrize("name", ["inner_spm", "flat_ipm", "outer_spm", "distributed_spm"])
def test_one_part_brings_the_same_currents_to_the_same_places(name):
    """Checked with the currents themselves: turn the rotor by one part and compare every slot with the one it moved to."""

    config = motor(name)
    slots, pairs = config.stator.slot_count, config.rotor.pole_count // 2
    shift = slots // parts_per_turn(config)
    layers = slot_current_phasors(config)

    def ampere_turns(layer, slot, electrical_deg):
        return (layer[slot % slots] * complex(math.cos(math.radians(electrical_deg)), math.sin(math.radians(electrical_deg)))).real

    advance = 360.0 * pairs * shift / slots
    matches = [max(abs(ampere_turns(layer, slot + shift, angle + sign * advance) - ampere_turns(layer, slot, angle))
                   for layer in layers for slot in range(slots) for angle in (0.0, 17.0, 71.0)) for sign in (1, -1)]
    assert min(matches) < 1e-9


def test_a_drive_that_is_not_a_sine_repeats_nothing():
    config = motor()
    config.solve_params.excitation_mode = "ideal_six_step_120"
    assert parts_per_turn(config) == 1


@pytest.mark.parametrize("drive", ["sinusoidal", "ideal_six_step_120"])
@pytest.mark.parametrize("name", ["inner_spm", "flat_ipm", "outer_spm", "distributed_spm"])
def test_equal_magnets_need_sixty_degrees_together(name, drive):
    config = motor(name)
    config.solve_params.excitation_mode = drive
    assert equal_magnet_span_deg(config) == pytest.approx(60.0)
    assert equal_magnet_span_deg(config.model_copy(update={"geometry_reference": "drawing"})) is None


def test_a_winding_that_never_repeats_needs_half_a_cycle(monkeypatch):
    monkeypatch.setattr("backend.rotor_symmetry._winding_parts", lambda config: 1)
    assert equal_magnet_span_deg(motor()) == pytest.approx(180.0)


@pytest.mark.parametrize("drive, convention", [("sinusoidal", "peak"), ("ideal_six_step_120", "plateau")])
def test_both_drives_repeat_after_a_third_of_a_cycle_in_the_next_phase_and_reverse_after_half(drive, convention):
    """What the span rests on, at the switching angles of six-step current too."""

    config = motor()
    config.solve_params.excitation_mode, config.solve_params.current_amplitude_convention = drive, convention

    def currents(angle_deg):
        return resolve_phase_current_sample(config, angle_deg).phase_current_a

    for angle in [*range(0, 360, 15), 7.3]:
        now, third, half = currents(angle), currents(angle + 120.0), currents(angle + 180.0)
        assert [-value for value in half] == pytest.approx(now, abs=1e-9)
        assert any([third[(index + turn) % 3] for index in range(3)] == pytest.approx(now, abs=1e-9) for turn in (1, 2))
