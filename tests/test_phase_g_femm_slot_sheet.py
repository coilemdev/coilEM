"""Six signed C1 sheet probes, with the field floor in tesla."""

import pytest

from tools.phase_g_femm.slot_sheet import PROBES_MM, compare


def test_each_signed_component_uses_local_reference_norm_and_absolute_floor():
    refs = [{"xy_mm": xy, "B_T": [0.0, -0.05]} for xy in PROBES_MM]
    refs[1]["B_T"] = [0, 0.002]
    other = [dict(p) for p in refs]
    other[0]["B_T"] = [0.00149, -0.05149]
    other[1]["B_T"] = [0.00101, 0.002]
    other[3]["B_T"] = [0, 0.05]
    checks = compare(refs, other)
    assert checks[0]["limit_T"] == pytest.approx(0.0015)
    assert checks[0]["vector_error_T"] > checks[0]["limit_T"]
    assert checks[1]["limit_T"] == 0.001
    assert [c["pass"] for c in checks] == [True, False, True, False, True, True]


def test_reject_missing_reordered_or_nonfinite_probes():
    refs = [{"xy_mm": xy, "B_T": [0.0, -0.05]} for xy in PROBES_MM]
    with pytest.raises(ValueError):
        compare(refs, refs[:-1])
    with pytest.raises(ValueError, match="coordinates"):
        compare(refs, refs[::-1])
    with pytest.raises(ValueError, match="Non-finite"):
        compare(refs, [*refs[:-1], {**refs[-1], "B_T": [float("nan"), 0]}])
