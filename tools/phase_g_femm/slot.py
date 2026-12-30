"""C1 input only. Run python -m tools.phase_g_femm.slot to print the slot and all eight cases.

The two single-frequency conductor layouts are variants of the loaded flat IPM
slot. Neither changes the motor fixture or calls the application's loss code.
"""

from __future__ import annotations

import json
import math

from .contract import canonical, load_request, request_path, sha

INPUTS_SHA256 = "9b1fb484dc8d4d6e5ffdfa8e999a78d55290ee417b16209d6a84d31e37236c28"
HISTORY = "flat_ipm_loaded"
REQUEST_SHA256 = "27c8a2d7b445d4cf935d8a01531710883ed5164c68b9c56667caca190980aaa3"
# Slot 0 is centred on +x. Its other straight wall is the reflection in y=0.
UPPER_WALL_MM = ((47.852032019, 3.766036595), (59.935938894, 10.213874334))
RADII_MM = (48.0, 60.8)
LAYOUTS = (
    (2, 1.8, (3, 3, 5, 5)),
    (10, 0.8, (6, 7, 8, 9, 11, 12, 13, 14)),
)


def _centres(rows: tuple[int, ...]) -> list[list[float]]:
    """Midpoints of equal angular cells in each radial band, bore first, then CCW."""
    (x0, y0), (x1, y1) = UPPER_WALL_MM
    slope_angle = math.atan2(y1 - y0, x1 - x0)
    # The wall normal gives r sin(slope_angle - theta) = offset.
    offset = x0 * math.sin(slope_angle) - y0 * math.cos(slope_angle)
    bore, back = RADII_MM
    centres = []
    for row, count in enumerate(rows):
        radius = bore + (back - bore) * (row + 0.5) / len(rows)
        half_width = slope_angle - math.asin(offset / radius)
        for column in range(count):
            angle = half_width * ((2 * column + 1) / count - 1)
            centres.append([round(radius * math.cos(angle), 9), round(radius * math.sin(angle), 9)])
    return centres


def slot_request() -> dict:
    """Return a reproducible SI excitation and millimetre geometry for independent review."""
    if sha(request_path(HISTORY)) != REQUEST_SHA256:
        raise ValueError("C1 requires the registered flat IPM request")
    request = load_request(HISTORY)
    config = request["requested_config"]
    side = request["native_windings"][0]
    turns = config["winding"]["turns_per_coil"]
    layouts = []
    cases = []
    for strands, diameter, rows in LAYOUTS:
        centres = _centres(rows)
        if len(centres) != strands * turns:
            raise ValueError("C1 needs one circle per physical strand in every turn")
        layouts.append({
            "strands_per_turn": strands,
            "bare_diameter_mm": diameter,
            "row_counts": list(rows),
            "centres_mm": centres,
            # Phase B = 50 sin(wt - 60 deg). Phase G signs 'out' as minus B.
            # Each circle is a separate imposed net current, never a parallel FEMM circuit.
            "strand_current_peak_A": config["solve_params"]["current_amplitude_A"] / strands,
            "strand_phase_deg": 30,
        })
        for hz in (400, 1000):
            for temperature in (20, 120):
                cases.append({
                    "id": f"c1-{strands}s-{hz}hz-{temperature}c",
                    "strands_per_turn": strands,
                    "frequency_Hz": hz,
                    "temperature_C": temperature,
                    "copper_resistivity_ohm_m": (1e-6 / 58) * (1 + 0.00393 * (temperature - 20)),
                })
    return {
        "schema": "coilem.c1_slot/v1",
        "history": HISTORY,
        "request_sha256": REQUEST_SHA256,
        "region": side["region"],
        "phase": side["phase"],
        "direction": side["direction"],
        "series_turns": turns,
        "depth_mm": config["stator"]["stack_length_mm"],
        "bore_and_back_radii_mm": list(RADII_MM),
        "upper_wall_mm": [list(p) for p in UPPER_WALL_MM],
        "lower_wall": "reflect upper wall across y=0",
        "boundary": {"bore": "Az=0", "walls_and_back": "Ht=0"},
        "relative_permeability": 1.0,
        "phasors": "Re{I_peak exp(+i omega t)}, degrees, signed FEMM current",
        "connection": "prescribed net current per circle, equal sharing, no circulating current",
        "power": "cycle-average W for one active slot side, no end turns",
        "layouts": layouts,
        "cases": cases,
    }


if __name__ == "__main__":
    inputs = slot_request()
    print(json.dumps({"inputs_sha256": canonical(inputs), "inputs": inputs}, indent=2, allow_nan=False))
