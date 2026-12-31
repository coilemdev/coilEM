"""Halbach arrays with the default N42 magnet against fixed fields from a much finer mesh of another mesher.

The closed-form checks need a permeability of 1. These cover the permeability that the app uses. The fields
come from the last version that meshed with Gmsh: density fine, 12 elements across the magnet, the outer
edge of the Standard quality, 74,000 to 96,000 triangles.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from backend.halbach.linear_models import LinearHalbachArrayConfig
from backend.halbach.linear_solver import solve_linear_halbach
from backend.halbach.models import HalbachArrayConfig
from backend.halbach.solver import solve_halbach
from backend.magneto2d_adapter import MAGNETO2D_BINARY

EXAMPLES = Path(__file__).parents[1] / "schemas" / "v1" / "examples"
pytestmark = pytest.mark.skipif(
    not (Path(MAGNETO2D_BINARY).exists() or shutil.which("cargo")),
    reason="A Magneto2D binary or Cargo is required",
)


def reverse_field_ka_per_m(report: dict) -> float:
    """99 % of the magnets' area sees less than this. The fixed values come from MagnetoMesh meshes ten times as fine."""
    return report["magnet"]["demagnetization_screening"]["reverse_field_p99_a_per_m"] / 1000.0


@pytest.mark.parametrize(
    ("gap_deg", "bore_t", "outside_t", "reverse_ka_per_m"), [(0.0, 0.85721, 0.0023602, 948), (1.0, 0.82088, 0.0019726, 906)]
)
def test_round_array_field(gap_deg: float, bore_t: float, outside_t: float, reverse_ka_per_m: float) -> None:
    payload = json.loads((EXAMPLES / "halbach_array_16_segment.json").read_text(encoding="utf-8"))
    payload["geometry"]["segment_gap_angle"] = gap_deg
    report = solve_halbach(HalbachArrayConfig.model_validate(payload)).halbach_report
    assert report["bore_field"]["b_parallel_t"]["mean"] == pytest.approx(bore_t, rel=0.002)
    assert report["external_leakage"]["rms_b_t"] == pytest.approx(outside_t, rel=0.01)
    assert reverse_field_ka_per_m(report) == pytest.approx(reverse_ka_per_m, rel=0.02)


@pytest.mark.parametrize(
    ("gap_mm", "strong_t", "weak_t", "reverse_ka_per_m"), [(0.0, 0.41015, 0.035435, 919), (0.2, 0.40779, 0.038856, 901)]
)
def test_linear_array_field(gap_mm: float, strong_t: float, weak_t: float, reverse_ka_per_m: float) -> None:
    payload = json.loads((EXAMPLES / "linear_halbach_array_4_period.json").read_text(encoding="utf-8"))
    payload["geometry"]["block_gap"] = gap_mm
    report = solve_linear_halbach(LinearHalbachArrayConfig.model_validate(payload)).linear_halbach_report
    assert report["working_field"]["b_magnitude_t"]["rms"] == pytest.approx(strong_t, rel=0.003)
    assert report["leakage_field"]["b_magnitude_t"]["rms"] == pytest.approx(weak_t, rel=0.04)
    assert reverse_field_ka_per_m(report) == pytest.approx(reverse_ka_per_m, rel=0.02)
