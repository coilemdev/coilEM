"""Review the C1 input contract without running FEMM or evaluating any loss."""

import math
from itertools import combinations, product

import pytest

from backend.geometry_ir_motor import build_geometry_ir
from backend.models import MotorConfig
from tools.phase_g_femm import contract, slot


def test_c1_frozen_request_and_case_matrix():
    inputs = slot.slot_request()
    assert contract.canonical(inputs) == "9b1fb484dc8d4d6e5ffdfa8e999a78d55290ee417b16209d6a84d31e37236c28"
    cases = inputs["cases"]
    assert len(cases) == len({case["id"] for case in cases}) == 8
    assert {(c["strands_per_turn"], c["frequency_Hz"], c["temperature_C"]) for c in cases} == set(
        product((2, 10), (400, 1000), (20, 120))
    )
    for case in cases:
        factor = 1 if case["temperature_C"] == 20 else 1.393
        assert case["copper_resistivity_ohm_m"] == pytest.approx(factor / 58e6, abs=1e-20)


def test_c1_matches_the_motor_slot_and_circles_are_disjoint():
    inputs = slot.slot_request()
    config = MotorConfig.model_validate(contract.load_request(slot.HISTORY)["native_config"])
    region = next(r for r in build_geometry_ir(config).regions if r.region_id == inputs["region"])
    assert region.source_group == "winding:B:out:slot0"
    assert inputs["depth_mm"] == 100
    mouth, upper, back, lower = region.loops[0].segments
    assert [mouth.radius_mm, back.radius_mm] == inputs["bore_and_back_radii_mm"]
    assert [(p.x_mm, p.y_mm) for p in (upper.start, upper.end)] == list(slot.UPPER_WALL_MM)
    assert [(p.x_mm, -p.y_mm) for p in (lower.end, lower.start)] == list(slot.UPPER_WALL_MM)
    for layout in inputs["layouts"]:
        points = layout["centres_mm"]
        diameter = layout["bare_diameter_mm"]
        assert len(points) == layout["strands_per_turn"] * 8
        assert min(math.dist(a, b) for a, b in combinations(points, 2)) > diameter
        for x, y in points:
            assert x > 0
            assert mouth.radius_mm + diameter / 2 < math.hypot(x, y) < back.radius_mm - diameter / 2
            dx, dy = upper.end.x_mm - upper.start.x_mm, upper.end.y_mm - upper.start.y_mm
            clearance = ((x - upper.start.x_mm) * dy - (abs(y) - upper.start.y_mm) * dx) / math.hypot(dx, dy)
            assert clearance > diameter / 2


def test_c1_signed_peak_current_matches_phase_g_at_every_quadrant():
    config = contract.load_request(slot.HISTORY)["requested_config"]
    inputs = slot.slot_request()
    assert (inputs["phase"], inputs["direction"]) == ("B", "out")
    for layout in inputs["layouts"]:
        peak = len(layout["centres_mm"]) * layout["strand_current_peak_A"]
        assert peak == 400
        for angle in (0, 90, 180, 270):
            mechanical_deg = angle / (config["rotor"]["pole_count"] / 2)
            expected = -contract.phase_ampere_turns(config, mechanical_deg)["B"]
            assert peak * math.cos(math.radians(angle + layout["strand_phase_deg"])) == pytest.approx(expected)


def test_c1_refuses_changed_motor_request(tmp_path, monkeypatch):
    changed = tmp_path / "changed.json"
    changed.write_bytes(contract.request_path(slot.HISTORY).read_bytes() + b" ")
    monkeypatch.setattr(slot, "request_path", lambda _: changed)
    with pytest.raises(ValueError, match="registered flat IPM"):
        slot.slot_request()
