"""How often a full turn repeats itself for a point fixed to the rotor.

A balanced winding looks the same again after a few slots, with its currents a
fixed electrical angle later. When the rotor has moved by exactly those slots,
the currents have advanced by that angle, so the whole machine is the same
picture, turned. The rotor carries its steel and magnets along, so each of its
points then sees the field it saw before. A full turn is that short part over
and over, and rotor iron loss and magnet loss need only one part.

This needs what a solve already assumes: equal slots, equal poles that alternate,
and sinusoidal phase currents that turn with the rotor.

Equal magnets need less than one part. What one magnet sees now, another one sees
a little later, so a short sweep of all magnets together shows what a single one
meets in a full turn (``equal_magnet_span_deg``).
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

    if config.solve_params is None or config.solve_params.excitation_mode != "sinusoidal" or config.geometry_reference is not None:
        return 1
    return _winding_parts(config)


def equal_magnet_span_deg(config: MotorConfig) -> float | None:
    """Electrical degrees after which all magnets together have met every state one of them meets in a full turn.

    A pole pitch turns every magnet into its neighbour with all fields reversed, half a cycle later. One part of the
    turn (``parts_per_turn``) turns the winding into itself. Together they leave 60 degrees for most windings and never
    more than 180. Ideal six-step current repeats like a sine here: it is the same after a third of a cycle in the next
    phase, and reversed after half a cycle. None for an imported drawing, whose poles need not be equal.
    """

    if config.solve_params is None or config.geometry_reference is not None:
        return None
    parts = _winding_parts(config)
    return 180.0 * math.gcd(parts, config.rotor.pole_count) / parts


def _winding_parts(config: MotorConfig) -> int:
    slots, step = config.stator.slot_count, 1j * math.pi * config.rotor.pole_count / config.stator.slot_count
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
