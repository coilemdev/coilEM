"""How often a full turn repeats itself for a point fixed to the rotor.

A balanced winding looks the same again after a few slots, with its currents a
fixed electrical angle later. When the rotor has moved by exactly those slots,
the currents have advanced by that angle, so the whole machine is the same
picture, turned. The rotor carries its steel and magnets along, so each of its
points then sees the field it saw before. A full turn is that short part over
and over, and rotor iron loss and magnet loss need only one part.

This needs what a solve already assumes: equal slots, equal poles that alternate,
and sinusoidal phase currents that turn with the rotor.
"""

from __future__ import annotations

import cmath
import math

from backend.geometry_ir import slot_layer_assignments
from backend.models import MotorConfig

_PHASE_ANGLE_DEG = {"A": 0.0, "B": -120.0, "C": 120.0}
_SAME = 1e-9


def slot_current_phasors(config: MotorConfig) -> list[list[complex]]:
    """Each layer's coil sides, slot by slot: share of the slot's turns and phase of the current as one number."""

    slots = config.stator.slot_count
    layers: dict[int, list[complex]] = {}
    for slot in range(slots):
        for side in slot_layer_assignments(config, slot):
            sign = 1.0 if side.direction == "in" else -1.0
            layers.setdefault(side.layer, [0j] * slots)[slot] = (
                sign * side.turn_fraction * cmath.exp(1j * math.radians(_PHASE_ANGLE_DEG[side.phase])))
    return [layers[layer] for layer in sorted(layers)]


def parts_per_turn(config: MotorConfig) -> int:
    """The equal parts of a full turn that are alike for the rotor: 1 when nothing repeats."""

    slots, step = config.stator.slot_count, 1j * math.pi * config.rotor.pole_count / config.stator.slot_count
    if config.solve_params is None or config.solve_params.excitation_mode != "sinusoidal" or config.geometry_reference is not None:
        return 1
    layers = slot_current_phasors(config)

    def turning(sign: int) -> float:
        return abs(sum(value * cmath.exp(-sign * step * slot) for layer in layers for slot, value in enumerate(layer)))

    # The phase order says which way the winding's field turns. The rotor turns with it.
    sign = 1 if turning(1) >= turning(-1) else -1
    for shift in range(1, slots + 1):
        advance = cmath.exp(sign * step * shift)
        if slots % shift == 0 and all(
            abs(layer[(slot + shift) % slots] - layer[slot] * advance) < _SAME for layer in layers for slot in range(slots)
        ):
            return slots // shift
    return 1
