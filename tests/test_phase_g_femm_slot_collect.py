"""C1 power accounting and mesh diagnostics, with synthetic data only."""

from pathlib import Path

import pytest

from tools.phase_g_femm.slot_collect import _mesh_counts, components


def test_peak_current_is_converted_once_and_isolated_ac_is_subtracted_in_full():
    # Two 1 mm2 conductors of length 0.1 m and resistivity 2e-8 ohm m.
    # Each carries 10 A peak, so the pair dissipates 0.2 W at DC.
    case = {"copper_resistivity_ohm_m": 2e-8}
    layout = {"centres_mm": [[0, 0], [0, 2]], "strand_current_peak_A": 10, "bare_diameter_mm": 1.13}
    isolated = {"copper_area_mm2": 1, "cycle_average_W": 0.101}
    loaded = {"copper_area_mm2": 2, "cycle_average_W": 0.25}
    result = components(case, layout, 100, isolated, loaded)
    assert result["mesh_dc_W"] == pytest.approx(0.2)
    assert result["isolated_ac_sum_W"] == pytest.approx(0.202)
    assert result["skin_W"] == pytest.approx(0.002)
    assert result["proximity_W"] == pytest.approx(0.048)
    loaded["copper_area_mm2"] = 2.1
    with pytest.raises(ValueError, match="same area"):
        components(case, layout, 100, isolated, loaded)


def test_crossings_exclude_the_air_label(tmp_path: Path):
    answer = tmp_path / "synthetic.ans"
    answer.write_text("[Solution]\n5\n-1 -1\n1 -1\n1 1\n-1 1\n2 0\n3\n0 1 2 0 0\n0 2 3 0 0\n1 4 2 1 0\n")
    assert _mesh_counts(answer, [[0, 0]]) == {"triangles": 3, "diameter_crossings": [2]}
