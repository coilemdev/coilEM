"""Units primer: the straight coil in air."""

from __future__ import annotations

import math
import os
import shutil

import pytest

from backend import tutorial_coil_field as coil


def test_field_lines_sit_a_fixed_flux_apart_and_off_the_axis() -> None:
    step = coil.COIL_FIELD_LINE_STEP_WB_PER_M
    levels = coil.coil_field_line_levels(-3.1 * step, 3.1 * step)
    assert levels == pytest.approx([(index + 0.5) * step for index in range(-3, 3)])
    assert 0.0 not in levels
    # Twice the range draws twice the lines.
    assert len(coil.coil_field_line_levels(-6.1 * step, 6.1 * step)) == 2 * len(levels)


def test_winding_strips_carry_opposite_currents() -> None:
    assert coil._coil_region(0.0, 7.0) == "tooth_coil_out"
    assert coil._coil_region(0.0, -7.0) == "tooth_coil_in"
    assert coil._coil_region(0.0, 0.0) == "air"
    assert coil._coil_region(19.0, 7.0) == "air"


def test_ampere_turns_out_of_range_are_refused() -> None:
    with pytest.raises(ValueError):
        coil.run_coil_field_fixture(ampere_turns=0.0)
    with pytest.raises(ValueError):
        coil.run_coil_field_fixture(ampere_turns=coil.COIL_MAX_AMPERE_TURNS + 1)


_SOLVER = os.environ.get("COILEM_MAGNETO2D_BINARY") or shutil.which("magneto2d")


@pytest.mark.skipif(not _SOLVER, reason="needs a Magneto2D binary")
def test_solved_centre_field_matches_two_current_sheets_and_scales_with_ampere_turns() -> None:
    low = coil.run_coil_field_fixture(ampere_turns=40.0)
    high = coil.run_coil_field_fixture(ampere_turns=80.0)
    # Two sheets of length L, a height h apart, in open space: B = (2 mu0 K / pi) atan(L / h).
    height_mm = coil.COIL_OPENING_MM + coil.COIL_WINDING_THICKNESS_MM
    sheet_t = (2 * 4e-7 * math.pi * (40.0 / (coil.COIL_LENGTH_MM * 1e-3)) / math.pi) * math.atan(coil.COIL_LENGTH_MM / height_mm)
    # The solve's outer boundary holds the flux in a little, so it reads a few percent low.
    assert low["centre_b_t"] == pytest.approx(sheet_t, rel=0.10)
    assert high["centre_b_t"] == pytest.approx(2 * low["centre_b_t"], rel=1e-6)
    assert len(high["contour_levels"]) == 2 * len(low["contour_levels"])
    assert set(low["regions"]) == {"air", "tooth_coil_out", "tooth_coil_in"}
    assert len(low["az_nodal"]) == len(low["nodes_mm"])
