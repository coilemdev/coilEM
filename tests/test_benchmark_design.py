"""The benchmark's factors, coverage and run order (backend.benchmark_suite.design)."""

from __future__ import annotations

import math

import pytest

from backend.benchmark_suite import design
from backend.benchmark_suite.contract import SPEC
from backend.benchmark_suite.record import load_records
from backend.benchmark_suite.references import load_suite
from tools import benchmark_design


@pytest.fixture(scope="module")
def plan():
    return design.plan(load_suite(SPEC), load_records())


def cell(name, **levels):
    return {"id": name, "phase": "A", "geometry": name, "request": name, "levels": levels}


def test_every_case_has_a_level_of_every_factor(plan) -> None:
    keys = [key for key, _, _, _ in design.FACTORS]
    for case in plan["cells"]:
        assert list(case["levels"]) == keys
        missing = [key for key, level in case["levels"].items() if level is None]
        # Only the current angle can be without a level, and only off sinusoidal excitation.
        assert missing == ([] if case["levels"]["excitation"] == "sinusoidal" else ["current_angle"])


def test_levels_are_read_from_the_fixture(plan) -> None:
    cells = {case["id"]: case for case in plan["cells"]}
    assert cells["spm_8p48s_chorded_5_6"]["levels"]["winding"] == "distributed, short pitch"
    assert cells["spm_8p48s_distributed_femm_validation"]["levels"]["winding"] == "distributed, full pitch"
    assert cells["spm_8p48s_chorded_5_6"]["levels"]["slots_per_pole_per_phase"] == "over 1"
    assert cells["ipm_flat_12s10p_fscw_contract"]["levels"]["slots_per_pole_per_phase"] == "under 0.5"
    assert cells["spm_outer_30p27s_hub__baseline"]["levels"]["rotor"] == "surface magnets, outer rotor"
    assert cells["spm_outer_30p27s_hub__baseline"]["levels"]["poles"] == "over 16"
    assert cells["ipm_vshape_8p12s_baseline_contract"]["levels"]["rotor"] == "interior magnets, V"
    assert cells["spm_4p12s_simple_noload__baseline"]["levels"]["excitation"] == "zero current"
    assert cells["spm_4p12s_simple_noload__baseline"]["levels"]["load"] == "none"
    assert cells["spm_4p12s_small"]["levels"]["excitation"] == "six-step"
    assert cells["spm_8p12s_concentrated__dq_I20_g30"]["levels"]["current_angle"] == "30°"
    assert cells["spm_8p12s_concentrated__dq_I20_g30"]["levels"]["quantity"] == "d/q flux linkage"
    assert cells["spm_8p12s_concentrated__magnet_100C"]["levels"]["magnet_temperature"] == "100 °C"
    assert cells["spm_8p24s_distributed_femm_validation__cogging"]["levels"]["mesh"] == "very fine, corners refined"
    assert cells["spm_8p24s_distributed_femm_validation__cogging"]["levels"]["quantity"] == "cogging torque"
    # Cases of one motor share its geometry id; a changed air gap is another motor.
    assert cells["spm_8p12s_concentrated__baseline"]["geometry"] == cells["spm_8p12s_concentrated__high_current"]["geometry"]
    assert cells["spm_8p12s_concentrated__baseline"]["geometry"] != cells["spm_8p12s_concentrated__tight_airgap"]["geometry"]


def test_electric_loading_is_rms_ampere_conductors_per_metre_of_air_gap() -> None:
    config = {
        "stator": {"slot_count": 12, "ID_mm": 100.0, "OD_mm": 160.0},
        "winding": {"turns_per_coil": 10, "parallel_paths": 1},
        "solve_params": {"current_amplitude_A": 10.0, "current_amplitude_convention": "rms"},
    }
    assert design.electric_loading_kA_per_m(config) == pytest.approx(12 * 10 * 10 / (math.pi * 0.1) / 1000)
    config["solve_params"]["current_amplitude_convention"] = "peak"
    config["winding"]["parallel_paths"] = 2
    assert design.electric_loading_kA_per_m(config) == pytest.approx(12 * 10 * 10 / math.sqrt(2) / 2 / (math.pi * 0.1) / 1000)
    # An outer rotor's air gap is at the stator's outer diameter.
    assert design.electric_loading_kA_per_m({**config, "rotor_layout": "outer"}) == pytest.approx(
        12 * 10 * 10 / math.sqrt(2) / 2 / (math.pi * 0.16) / 1000)


def test_coverage_counts_level_combinations_and_skips_factors_that_do_not_apply() -> None:
    assert design.tuples({"a": "x", "b": "y", "c": None}) == {(("a", "x"), ("b", "y"))}
    assert len(design.tuples({"a": "x", "b": "y", "c": "z"})) == 3
    assert len(design.tuples({"a": "x", "b": "y", "c": "z"}, 3)) == 1
    cells = [cell("one", a="x", b="y"), cell("two", a="x", b="z"), cell("three", a="x", b="y")]
    assert len(design.covered(cells)) == 2 and design.covered([]) == frozenset()


def test_the_next_case_adds_the_most_new_coverage_per_unit_of_time() -> None:
    cells = [
        cell("same_but_slow", a="1", b="1", c="1"),
        cell("narrow", a="1", b="1", c=None),
        cell("new_level", a="2", b="1", c="1"),
        cell("cheap", a="1", b="1", c="1"),
        cell("unsupported", a="3", b="3", c="3"),
    ]
    cost = {"same_but_slow": 9.0, "narrow": 1.0, "new_level": 2.0, "cheap": 1.0, "unsupported": None}
    # cheap covers 3 pairs per unit of cost; new_level then adds 2 pairs for 2. The other two add nothing new and run
    # cheapest first. The unsupported case is last however much it would cover.
    assert design.run_order(cells, cost) == ["cheap", "new_level", "narrow", "same_but_slow", "unsupported"]
    # Equal gain per cost: the cheaper case first, then by name.
    twins = [cell("b", a="1"), cell("a", a="1"), cell("c", a="2")]
    assert design.run_order(twins, {"a": 1.0, "b": 1.0, "c": 1.0}) == ["a", "b", "c"]


def test_reference_cost_is_the_mean_share_of_the_records() -> None:
    records = {
        "fast": {"cases": {"x": {"status": "PASS"}, "u": {"status": "UNSUPPORTED"}}, "case_runtime_s": {"x": 10.0, "y": 30.0}},
        "slow": {"cases": {"x": {"status": "PASS"}, "u": {"status": "UNSUPPORTED"}}, "case_runtime_s": {"x": 50.0, "y": 50.0}},
    }
    cost = design.reference_cost(records, ["x", "y", "new", "u"])
    assert cost["x"] == pytest.approx((0.25 + 0.5) / 2) and cost["y"] == pytest.approx((0.75 + 0.5) / 2)
    # A case no record timed gets the median share; an unsupported one solves nothing.
    assert cost["new"] == pytest.approx(0.5) and cost["u"] is None
    assert design.reference_cost({}, ["x", "y"]) == {"x": 0.5, "y": 0.5}


def test_run_order_solves_every_case_once_with_the_unsupported_case_last(plan) -> None:
    order, cost = plan["order"], plan["cost"]
    assert sorted(order) == sorted(case["id"] for case in plan["cells"])
    assert order == design.plan(load_suite(SPEC), load_records())["order"]
    unsolved = [case_id for case_id in order if cost[case_id] is None]
    assert unsolved == ["ornl_prius_2004_ipm"] and order[-1:] == unsolved
    # Every pair the suite solves is covered before the first case that adds no pair.
    reached = plan["progress"]
    complete = next(index for index, case_id in enumerate(order) if reached[case_id]["pair_share"] == 1.0)
    assert all(reached[a]["pair_share"] < reached[b]["pair_share"] for a, b in zip(order[:complete], order[1:complete + 1]))


def test_tiers_are_nested_and_fit_their_share_of_the_run_time(plan) -> None:
    order, cost, tiers = plan["order"], plan["cost"], plan["tiers"]
    assert list(tiers) == ["smoke", "quick"]
    assert tiers["smoke"] == order[:len(tiers["smoke"])] and tiers["quick"] == order[:len(tiers["quick"])]
    for name, share in design.TIERS.items():
        spent = sum(cost[case_id] for case_id in tiers[name])
        assert spent <= share < spent + cost[order[len(tiers[name])]]
    assert design.within_budget(order, {case_id: 60.0 for case_id in order}, 150.0) == order[:2]
    assert design.within_budget(order, {case_id: 60.0 for case_id in order}, 1.0) == order[:1]
    assert design.within_budget(order, {}, 600.0) == []


def test_the_run_order_covers_more_than_the_suite_order_in_the_same_time(plan) -> None:
    cells, cost, order = plan["cells"], plan["cost"], plan["order"]
    suite_order = [case["id"] for case in cells]
    by_run, by_suite = plan["progress"], design.progress(cells, suite_order, cost)

    def pairs_within(reached, sequence, share):
        done = [reached[case_id]["pair_share"] for case_id in sequence if case_id in reached and reached[case_id]["time_share"] <= share]
        return done[-1] if done else 0.0

    for share in (*design.TIERS.values(), 0.5):
        assert pairs_within(by_run, order, share) > pairs_within(by_suite, suite_order, share)
    # The smoke tier reaches every rotor family the suite solves more than six cases of, and a cogging case.
    smoke = {case["id"]: case["levels"] for case in cells if case["id"] in plan["tiers"]["smoke"]}
    assert {levels["rotor"] for levels in smoke.values()} >= {
        "surface magnets, inner rotor", "surface magnets, outer rotor", "interior magnets, flat"}
    assert "cogging torque" in {levels["quantity"] for levels in smoke.values()}
    assert pairs_within(by_run, order, design.TIERS["smoke"]) > 0.5 and pairs_within(by_run, order, design.TIERS["quick"]) > 0.9


def test_the_design_document_is_generated_and_current(tmp_path) -> None:
    assert benchmark_design.check() == []
    text = benchmark_design.current()
    assert "Historical" in text and "coilem benchmark --" not in text
    assert "| 69 | `ornl_prius_2004_ipm` | C | | not supported | |" in text
    (tmp_path / "docs").mkdir()
    assert "missing" in benchmark_design.check(tmp_path)[0]
    (tmp_path / benchmark_design.DOCUMENT).write_text(text + "edited\n", encoding="utf-8")
    assert "out of date" in benchmark_design.check(tmp_path)[0]
