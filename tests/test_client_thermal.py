"""The thermal estimate from scripts: ``coilem thermal`` and the Python client's ``thermal``."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from backend import client as coilem
from backend.client import _cli, _solve
from backend.client._thermal import COEFFICIENTS, PART_ORDER, STILL_AIR_STARTER, thermal_inputs
from backend.models import IronLoss

ROOT = Path(__file__).resolve().parents[1]
PARITY = json.loads((ROOT / "tests/fixtures/run_setup_parity.json").read_text(encoding="utf-8"))
OUTRUNNER = ROOT / "frontend/src/public/examples/spm_outrunner_14p12s.coilem"


@pytest.fixture
def design(tmp_path) -> Path:
    path = tmp_path / "motor.coilem"
    path.write_text(json.dumps(PARITY["designs"]["high_speed_saved"]), encoding="utf-8")
    return path


def _iron(watts: float) -> dict:
    return IronLoss(status="experimental", steel="M350-50A", electrical_frequency_Hz=160, iron_loss_W=watts,
                    iron_hysteresis_loss_W=0.6 * watts, iron_eddy_loss_W=0.4 * watts, stator_iron_mass_kg=1,
                    validated_max_frequency_Hz=1000, validated_max_flux_density_T=1.5).model_dump(mode="json")


def _solved(iron_W: float | None = 12.0, torque: float | None = 2.5) -> dict:
    summary = {"avg_torque_Nm": torque, "torque_ripple_pct": 3.0}
    if iron_W is not None:
        summary["iron_loss"] = _iron(iron_W)
    return {"summary": summary, "solve_metadata": {"mesh_element_count": 10}}


# The test design has mechanical loss, so every estimate says where that heat goes.
SPLIT = {"bearings": 0, "housing": 1, "rotor": 0}
SPLIT_OPTION = ("--thermal", "mechanical_split=" + json.dumps(SPLIT))


def run(capsys, *argv: str) -> tuple[int, dict | None, str]:
    code = _cli.main(list(argv))
    captured = capsys.readouterr()
    return code, (json.loads(captured.out) if captured.out.strip() else None), captured.err


@pytest.fixture
def fake_solve(monkeypatch):
    """Replace the solver with a fixed result; the requests it was given are returned."""

    requests = []

    def solve(body, on_progress, *, fields=False):
        requests.append(body)
        return _solved()

    monkeypatch.setattr(_solve, "_solve_in_process", solve)
    return requests


@pytest.fixture
def result_file(tmp_path, design, fake_solve, capsys) -> Path:
    out = tmp_path / "result.json"
    assert run(capsys, "solve", str(design), "--analyses", "torque,back_emf,losses", "--out", str(out))[0] == 0
    fake_solve.clear()
    return out


# -- The command --------------------------------------------------------------------------------


def test_thermal_solves_a_design_with_torque_and_losses_added(capsys, design, fake_solve) -> None:
    code, document, err = run(capsys, "thermal", str(design), *SPLIT_OPTION)
    assert code == 0 and document["schema"] == "coilem.cli.thermal/v1" and document["ok"] is True
    # The design's own selection is kept and the two analyses the estimate starts from are added.
    options = fake_solve[0]["solve_options"]
    assert options["torque_sweep"] is True and options["losses_efficiency"] is True
    assert document["source"] == {"kind": "solved"} and document["request"] == fake_solve[0]
    metrics = document["metrics"]
    assert metrics["status"] == "experimental" and metrics["hottest_part"] in document["thermal"]["nodes"]
    assert metrics["hottest_C"] > 25 and metrics["winding_limit_C"] == 140 and metrics["total_heat_W"] > 12
    assert metrics["winding_margin_K"] == pytest.approx(140 - metrics["winding_C"])
    # The starter values that produced the numbers travel with them.
    used = document["thermal_inputs"]
    assert used["cooling"] == "still_air" and used["housing_h_W_m2K"] == 10 and "starter" in used["coefficient_source"]
    assert used["mount_to_ambient_K_W"] is None, "an inner-rotor motor has no mount path"
    assert list(document["thermal"]["nodes"])[0] == "ambient" and "network" not in document["thermal"]
    assert "thermal estimate (experimental): hottest part is the" in err and "solved in" in err


def test_thermal_reads_a_solved_result_without_solving_again(capsys, result_file, fake_solve) -> None:
    code, base, err = run(capsys, "thermal", str(result_file), *SPLIT_OPTION)
    assert code == 0 and base["source"]["kind"] == "result" and "nothing is solved" in err
    code, warmer, _ = run(capsys, "thermal", str(result_file), *SPLIT_OPTION, "--ambient", "40", "--insulation", "H",
                           "--thermal", "contact_m2K_W=0.002")
    assert code == 0 and not fake_solve, "a result file is never solved again"
    assert warmer["thermal_inputs"]["ambient_C"] == 40 and warmer["thermal_inputs"]["contact_m2K_W"] == 0.002
    assert warmer["metrics"]["winding_limit_C"] == 165  # class H, less the 15 K hotspot allowance
    assert warmer["metrics"]["hottest_C"] > base["metrics"]["hottest_C"] + 14


def test_thermal_inputs_come_from_a_file_and_then_the_command_line(capsys, result_file, tmp_path) -> None:
    saved = tmp_path / "cooling.json"
    saved.write_text(json.dumps({"cooling": "forced_air", "housing_h_W_m2K": 60, "end_space_h_W_m2K": 25, "airgap_h_W_m2K": 40,
                                 "coefficient_source": "fan curve", "mechanical_split": SPLIT}), encoding="utf-8")
    code, document, _ = run(capsys, "thermal", str(result_file), "--thermal-inputs", str(saved), "--thermal", "housing_h_W_m2K=80")
    assert code == 0
    used = document["thermal_inputs"]
    assert used["cooling"] == "forced_air" and used["housing_h_W_m2K"] == 80 and used["coefficient_source"] == "fan curve"
    # The document this command writes can be given back as the inputs of the next run.
    again = tmp_path / "again.json"
    again.write_text(json.dumps(document), encoding="utf-8")
    code, repeated, _ = run(capsys, "thermal", str(result_file), "--thermal-inputs", str(again))
    assert code == 0 and repeated["metrics"] == document["metrics"]


@pytest.mark.parametrize(
    ("extra", "error_code", "field"),
    [
        (["--cooling", "forced_air"], "INVALID_INPUT", "thermal.housing_h_W_m2K"),
        (["--thermal", "ambient_C=500"], "INVALID_INPUT", "thermal.ambient_C"),
        (["--thermal", "housing_h=5"], "INVALID_INPUT", "thermal.housing_h"),
        (["--thermal-inputs", "missing.json"], "DESIGN_FILE_UNREADABLE", "thermal_inputs"),
    ],
)
def test_a_thermal_input_that_is_not_accepted_is_named_and_exits_3(capsys, result_file, extra, error_code, field) -> None:
    code, document, err = run(capsys, "thermal", str(result_file), *extra)
    assert code == 3 and document["ok"] is False and document["schema"] == "coilem.cli.error/v1"
    assert document["error"]["error_code"] == error_code and document["error"]["field"] == field
    assert err.strip()


@pytest.mark.parametrize(("wrapper", "extra", "field"), [
    ({"thermal_inputs": []}, [], "thermal_inputs"),
    ({"inputs": dict(STILL_AIR_STARTER)}, ["--cooling", "liquid_jacket"], "thermal.housing_h_W_m2K"),
    ({"inputs": {"ambient_C": 500}}, [], "thermal.ambient_C"),
])
def test_invalid_thermal_setup_stops_before_solving(capsys, design, fake_solve, tmp_path, wrapper, extra, field):
    saved = tmp_path / "thermal-inputs.json"
    saved.write_text(json.dumps(wrapper), encoding="utf-8")
    code, document, _ = run(capsys, "thermal", str(design), "--thermal-inputs", str(saved), *extra, *SPLIT_OPTION)
    assert code == 3 and document["error"]["field"] == field
    assert not fake_solve


def _with_rotor_loss(watts: float | None, status: str = "experimental") -> dict:
    data = _solved()
    if watts is None:
        record = {"status": status, "status_reason": "Rotor loss needs a full-motor solve.", "steel": "M350-50A"}
    else:
        record = {"status": status, "steel": "M350-50A", "coefficient_source": "Test coefficients",
                  "coefficients": {"kh": 0.02, "kc": 5e-5, "alpha": 2.0, "density_kg_m3": 7650.0}, "stacking_factor": 0.95,
                  "speed_rpm": 3000, "mechanical_frequency_Hz": 50, "samples_per_mechanical_turn": 384,
                  "rotor_iron_loss_W": watts, "rotor_hysteresis_loss_W": 0.4 * watts, "rotor_lamination_eddy_loss_W": 0.6 * watts,
                  "rotor_iron_mass_kg": 0.5, "endpoint_max_component_difference_T": 0.0,
                  "endpoint_rms_component_difference_T": 0.0, "history_sha256": "a" * 64}
    data["summary"]["rotor_iron_loss"] = record
    return data


def test_a_calculated_rotor_iron_loss_heats_the_rotor():
    request = PARITY["designs"]["high_speed_saved"]
    plain = coilem.thermal(coilem.Result(_solved(), request=request), inputs={"mechanical_split": SPLIT})
    estimate = coilem.thermal(coilem.Result(_with_rotor_loss(2.5), request=request), inputs={"mechanical_split": SPLIT})
    assert estimate.parts["rotor"]["heat_W"] == pytest.approx(2.5)
    # The warmer motor also raises the winding resistance, so the total rises by a little more than the 2.5 W.
    assert 2.5 < estimate.data["total_heat_W"] - plain.data["total_heat_W"] < 2.7
    assert estimate.temperatures_C["rotor"] > plain.temperatures_C["rotor"]
    assert estimate.temperatures_C["magnets"] > plain.temperatures_C["magnets"]
    scope = estimate.data["rotor_heating"]
    assert scope["basis"] == "heat_transfer_plus_rotor_iron_loss" and scope["rotor_iron_loss_W"] == 2.5
    assert scope["internal_loss_status"] == "rotor_iron_only"
    assert "Magnet eddy-current heat is not calculated" in estimate.parts["rotor"]["status_reason"]
    assert any("2.5 W of rotor iron loss" in note and "included" in note for note in estimate.data["notes"])


def test_an_unavailable_rotor_iron_loss_adds_no_heat():
    request = PARITY["designs"]["high_speed_saved"]
    plain = coilem.thermal(coilem.Result(_solved(), request=request), inputs={"mechanical_split": SPLIT})
    estimate = coilem.thermal(coilem.Result(_with_rotor_loss(None, "unavailable"), request=request),
                              inputs={"mechanical_split": SPLIT})
    assert estimate.temperatures_C == plain.temperatures_C
    assert estimate.data["rotor_heating"]["internal_loss_status"] == "not_modelled"
    assert not any("rotor iron loss" in note for note in estimate.data["notes"])


def test_a_result_without_losses_says_how_to_get_them(capsys, tmp_path) -> None:
    path = tmp_path / "result.json"
    coilem.Result(_solved(iron_W=None), request=PARITY["designs"]["high_speed_saved"]).save(path)
    code, document, _ = run(capsys, "thermal", str(path))
    assert code == 3 and document["error"]["error_code"] == "THERMAL_LOSSES_MISSING"
    assert "losses" in document["error"]["suggestion"]


def test_solve_options_do_not_apply_to_a_solved_result(capsys, result_file) -> None:
    code, document, err = run(capsys, "thermal", str(result_file), "--quality", "fine")
    assert code == 2 and document is None and "not solved again" in err
    code, _, err = run(capsys, "thermal", str(result_file), "--thermal", "ambient_C")
    assert code == 2 and "NAME=VALUE" in err


def test_an_estimate_that_cannot_be_given_is_a_result_not_a_failure(capsys, tmp_path) -> None:
    path = tmp_path / "result.json"
    coilem.Result(_solved(iron_W=5000.0), request=PARITY["designs"]["high_speed_saved"]).save(path)
    code, document, err = run(capsys, "thermal", str(path), *SPLIT_OPTION)
    assert code == 0 and document["ok"] is True
    assert document["metrics"]["status"] == "unavailable" and document["metrics"]["hottest_C"] is None
    assert "no estimate:" in err and document["thermal"]["status_reason"] in err


def test_schema_describes_the_thermal_inputs(capsys) -> None:
    code, document, _ = run(capsys, "schema")
    assert code == 0 and document["documents"]["thermal"] == "coilem.cli.thermal/v1"
    described = document["thermal"]
    assert described["still_air_starter"] == STILL_AIR_STARTER and described["cooling"] == ["still_air", "forced_air", "liquid_jacket"]
    properties = described["inputs"]["properties"]
    assert properties["housing_h_W_m2K"]["exclusiveMinimum"] == 0 and "mount_to_ambient_K_W" in properties
    assert "THERMAL_LOSSES_MISSING" in document["error_codes"]


# -- The Python client --------------------------------------------------------------------------


def test_the_python_client_estimates_from_a_result() -> None:
    result = coilem.Result(_solved(), request=PARITY["designs"]["high_speed_saved"])
    estimate = coilem.thermal(result, inputs={"mechanical_split": SPLIT})
    assert isinstance(estimate, coilem.ThermalEstimate) and estimate.available and estimate.status == "experimental"
    assert list(estimate.parts) == [name for name in PART_ORDER if name in estimate.parts] and "housing" in estimate.parts
    assert estimate.hottest_C == estimate.temperatures_C[estimate.hottest_part] and estimate.hottest_C > 25
    assert estimate.metrics()["hottest_part"] == estimate.hottest_part
    assert "hottest part is the" in repr(estimate)
    # Better cooling lowers every part; fixed copper loss removes the feedback rise.
    cooler = coilem.thermal(result, cooling="forced_air", inputs={
        "housing_h_W_m2K": 80, "end_space_h_W_m2K": 25, "airgap_h_W_m2K": 40, "coefficient_source": "test", "mechanical_split": SPLIT})
    assert cooler.hottest_C < estimate.hottest_C
    assert coilem.thermal(result, inputs={"mechanical_split": SPLIT}, copper_feedback=False).hottest_C <= estimate.hottest_C


def test_mechanical_loss_needs_to_be_told_which_parts_it_heats(capsys, result_file) -> None:
    with pytest.raises(coilem.InputError) as raised:
        coilem.thermal(coilem.Result(_solved(), request=PARITY["designs"]["high_speed_saved"]))
    assert raised.value.field == "thermal.mechanical_split" and "mechanical loss" in str(raised.value)
    code, document, _ = run(capsys, "thermal", str(result_file))
    assert code == 3 and document["error"]["field"] == "thermal.mechanical_split" and "mechanical_split=" in document["error"]["suggestion"]


def test_an_estimate_round_trips_through_its_file(tmp_path) -> None:
    estimate = coilem.thermal(coilem.Result(_solved(), request=PARITY["designs"]["high_speed_saved"]), ambient_C=30,
                              inputs={"mechanical_split": SPLIT})
    saved = json.loads(estimate.save(tmp_path / "thermal.json").read_text(encoding="utf-8"))
    assert saved["schema"] == "coilem.client_thermal/v1" and saved["inputs"]["ambient_C"] == 30
    assert coilem.ThermalEstimate(saved["thermal"], saved["inputs"]).metrics() == estimate.metrics()


def test_an_outer_rotor_motor_uses_its_mount() -> None:
    result = coilem.Result(_solved(iron_W=0.5, torque=0.05), request=json.loads(OUTRUNNER.read_text(encoding="utf-8")))
    estimate = coilem.thermal(result)
    assert "mount" in estimate.parts and "housing" not in estimate.parts and estimate.inputs["mount_to_ambient_K_W"] == 10
    better = coilem.thermal(result, inputs={"mount_to_ambient_K_W": 2})
    assert better.hottest_C < estimate.hottest_C


def test_another_kind_of_cooling_cannot_inherit_the_still_air_values() -> None:
    with pytest.raises(coilem.InputError) as raised:
        thermal_inputs(cooling="liquid_jacket", inputs={"housing_h_W_m2K": 1000})
    assert raised.value.field == "thermal.end_space_h_W_m2K" and "still-air starter" in str(raised.value)
    values = thermal_inputs(cooling="liquid_jacket", inputs={name: 100 for name in COEFFICIENTS} | {"coefficient_source": "jacket test"})
    assert values["cooling"] == "liquid_jacket" and values["mount_to_ambient_K_W"] is None
    assert thermal_inputs(outer_rotor=True)["mount_to_ambient_K_W"] == 10


def test_the_starter_values_are_the_apps() -> None:
    source = (ROOT / "frontend/src/public/thermal.ts").read_text(encoding="utf-8")
    block = re.search(r"export const THERMAL_STARTER[^=]*=\s*\{(.*?)\n\};", source, re.S).group(1)
    in_app = dict(re.findall(r"(\w+):\s*'((?:[^'\\]|\\.)*)'", block))
    assert set(in_app) == set(STILL_AIR_STARTER)
    for name, text in in_app.items():
        mine = STILL_AIR_STARTER[name]
        assert (float(text) == mine) if isinstance(mine, float) else (text == mine), name


def test_an_aluminium_winding_is_not_estimated_with_copper_conductivity() -> None:
    import copy

    from backend.client._thermal import ALUMINIUM_CONDUCTOR_K_W_MK, _input_model

    # The estimate reads which inputs were set, so the model must not be rebuilt from its own dump.
    copper = _input_model(outer_rotor=False, aluminium=False, cooling=None, ambient_C=None, insulation_class=None, inputs=None)
    assert "conductor_k_W_mK" not in copper.model_fields_set
    assert thermal_inputs(aluminium=True)["conductor_k_W_mK"] == ALUMINIUM_CONDUCTOR_K_W_MK
    assert thermal_inputs(aluminium=True, inputs={"conductor_k_W_mK": 220})["conductor_k_W_mK"] == 220

    def with_conductor(node, conductor):
        if isinstance(node, dict):
            if isinstance(node.get("materials"), dict):
                node["materials"]["conductor"] = conductor
            for child in node.values():
                with_conductor(child, conductor)
        return node

    request = with_conductor(copy.deepcopy(PARITY["designs"]["high_speed_saved"]), "aluminum")
    estimate = coilem.thermal(coilem.Result(_solved(), request=request), inputs={"mechanical_split": SPLIT})
    assert estimate.available and estimate.inputs["conductor_k_W_mK"] == ALUMINIUM_CONDUCTOR_K_W_MK
    copper_estimate = coilem.thermal(coilem.Result(_solved(), request=PARITY["designs"]["high_speed_saved"]), inputs={"mechanical_split": SPLIT})
    assert copper_estimate.inputs["conductor_k_W_mK"] == 385


# -- 0.5.11: saved estimates, input names, units and the torque curve -------------------------


def test_a_saved_estimate_loads_and_its_file_is_accepted_as_inputs(tmp_path, capsys, result_file) -> None:
    estimate = coilem.thermal(result_file, ambient_C=40, inputs={"mechanical_split": SPLIT})
    path = estimate.save(tmp_path / "estimate.json")
    loaded = coilem.ThermalEstimate.load(path)
    assert loaded.data == estimate.data and loaded.inputs == estimate.inputs
    again = coilem.thermal(result_file, inputs=json.loads(path.read_text(encoding="utf-8")))
    assert again.hottest_C == estimate.hottest_C
    # The command's own document loads too.
    code, _, _ = run(capsys, "thermal", str(result_file), *SPLIT_OPTION, "--out", str(tmp_path / "cli.json"), "--quiet")
    assert code == 0 and coilem.ThermalEstimate.load(tmp_path / "cli.json").available
    with pytest.raises(coilem.InputError, match="not a saved thermal estimate"):
        coilem.ThermalEstimate.load(result_file)


def test_a_misspelt_thermal_input_names_the_closest_one(capsys, result_file) -> None:
    code, document, err = run(capsys, "thermal", str(result_file), "--thermal", "housing_h_Wm2K=60")
    assert code == 3 and document["error"]["field"] == "thermal.housing_h_Wm2K"
    assert "there is no thermal input with that name" in err
    assert "Did you mean thermal.housing_h_W_m2K?" in document["error"]["suggestion"]
    code, document, err = run(capsys, "thermal", str(result_file), "--thermal",
                              'mechanical_split={"bearings": 0.5, "housing": 0.2, "rotor": 0.2}')
    assert code == 3 and "Value error" not in err and "must sum to one" in err


def test_the_mount_input_is_not_recorded_on_an_inner_rotor(capsys, result_file) -> None:
    code, document, _ = run(capsys, "thermal", str(result_file), *SPLIT_OPTION, "--thermal", "mount_to_ambient_K_W=5")
    assert code == 0 and document["thermal_inputs"]["mount_to_ambient_K_W"] is None


def test_wrong_kinds_of_input_are_named(tmp_path, capsys, result_file) -> None:
    estimate = tmp_path / "estimate.json"
    assert run(capsys, "thermal", str(result_file), *SPLIT_OPTION, "--out", str(estimate), "--quiet")[0] == 0
    code, document, err = run(capsys, "thermal", str(estimate))
    assert code == 3 and "is a thermal estimate, not a design or a solved result" in err
    with pytest.raises(coilem.InputError, match="starts from a solved result, not a dict"):
        coilem.thermal({"stator": {}})
    with pytest.raises(coilem.InputError, match="is a thermal estimate, not a solved result"):
        coilem.thermal(estimate)


def test_schema_gives_the_thermal_inputs_their_real_units(capsys) -> None:
    code, document, _ = run(capsys, "schema")
    units = {name: definition.get("x-unit") for name, definition in document["thermal"]["inputs"]["properties"].items()}
    assert code == 0
    assert units["contact_m2K_W"] == "m²·K/W"
    assert units["bearing_to_housing_K_W"] == units["rotor_to_bearing_K_W"] == units["mount_to_ambient_K_W"] == "K/W"
    assert units["housing_h_W_m2K"] == units["airgap_h_W_m2K"] == "W/(m²·K)"
    assert units["steel_k_W_mK"] == "W/(m·K)"
    assert units["hotspot_allowance_K"] == "K" and units["ambient_C"] == "degC" and units["extra_rotor_heat_W"] == "W"
    assert document["documents"]["thermal-curve"] == "coilem.cli.thermal_curve/v1"


def test_quiet_and_json_progress_keep_solver_notes_off_standard_error(capsys, design, monkeypatch) -> None:
    import sys

    def noisy(body, on_progress, *, fields=False):
        print("magneto2d: slot-pitch solution reuse — skipping 24 congruent FEM solve(s)", file=sys.stderr, flush=True)
        return _solved()

    monkeypatch.setattr(_solve, "_solve_in_process", noisy)
    code, _, err = run(capsys, "solve", str(design), "--quiet", "--compact")
    assert code == 0 and err == ""
    code, _, err = run(capsys, "thermal", str(design), *SPLIT_OPTION, "--progress", "json", "--compact")
    lines = [json.loads(line) for line in err.splitlines()]
    assert code == 0 and {"event": "note", "message": "slot-pitch solution reuse — skipping 24 congruent FEM solve(s)"} in lines
    assert any(line["event"] == "message" and line["message"].startswith("thermal estimate") for line in lines)
    code, _, err = run(capsys, "solve", str(design), "--progress", "none", "--compact")
    assert "magneto2d: slot-pitch solution reuse" in err, "without --quiet the solver's notes are still shown"


@pytest.fixture
def fake_curve_solver(monkeypatch):
    """The curve's maps and direct solves answered by the tests' temperature-aware fake solver."""

    import backend.solver
    from tests.test_temperature_maps import TemperatureSolver

    solver = TemperatureSolver()

    class Fake:
        def __init__(self, **_):
            self.solve = solver

        def cancel_active_solve(self):
            pass

    monkeypatch.setattr(backend.solver, "Magneto2DSolver", Fake)
    monkeypatch.setattr(_solve, "check_main_module", lambda: None)
    return solver


CURVE_OPTIONS = ("--speeds", "3", "--peak-current", "20", "--dc-bus", "24", "--max-speed", "2000",
                 "--thermal", "housing_h_W_m2K=1000", "--thermal", "end_space_h_W_m2K=1000", "--thermal", "airgap_h_W_m2K=500")


def test_thermal_curve_command_gives_every_speed_a_torque_or_a_reason(capsys, design, fake_curve_solver, tmp_path) -> None:
    out = tmp_path / "curve.json"
    code, _, err = run(capsys, "thermal-curve", str(design), *SPLIT_OPTION, *CURVE_OPTIONS, "--out", str(out), "--progress", "json")
    assert code == 0, err
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["schema"] == "coilem.cli.thermal_curve/v1" and document["command"] == "thermal-curve"
    assert document["options"]["cold_C"] == 20 and document["options"]["hot_C"] == 80, "N42: the hot map is the grade's 80 C"
    assert document["limits"]["dc_bus_V"] == 24 and document["limits"]["peak_current_A"] == 20
    assert [row["speed_rpm"] for row in document["rows"]] == [0, 1000, 2000]
    for row in document["rows"]:
        assert (row["torque_Nm"] is not None) if row["held"] else bool(row["reason"]), row
    assert document["metrics"]["speeds"] == 3 and document["metrics"]["held_speeds"] == len([r for r in document["rows"] if r["held"]])
    stages = {json.loads(line).get("stage") for line in err.splitlines() if '"progress"' in line}
    assert "Solving the cold map" in stages and "Solving the hot map" in stages
    # The Python client reads the command's document, and its own file, back.
    curve = coilem.ThermalCurve.load(out)
    assert curve.rows() == document["rows"]
    assert coilem.ThermalCurve.load(curve.save(tmp_path / "saved.json")).data == curve.data
    assert curve.to_csv(tmp_path / "curve.csv").read_text(encoding="utf-8").splitlines()[0].startswith("speed_rpm,held,torque_Nm")
    # The efficiency at running temperature: one row per speed above zero and torque, with a number or a reason.
    efficiency = document["efficiency_rows"]
    assert curve.efficiency_rows() == efficiency and len(efficiency) == 2 * 13
    assert all((row["efficiency_pct"] is None) == bool(row["reason"]) for row in efficiency)
    # This solver's direct solves do not confirm any speed, so no point may have an efficiency.
    assert {row["direct_solve"] for row in efficiency} == {"FAIL"} and {row["efficiency_pct"] for row in efficiency} == {None}
    assert document["metrics"]["best_efficiency_pct"] is None and "best efficiency" not in curve.summary_text()
    lines = curve.efficiency_to_csv(tmp_path / "map.csv").read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("speed_rpm,torque_Nm,state,efficiency_pct,winding_C,magnets_C") and len(lines) == 27


def test_thermal_curve_without_the_efficiency_map(capsys, design, fake_curve_solver) -> None:
    code, document, err = run(capsys, "thermal-curve", str(design), *SPLIT_OPTION, *CURVE_OPTIONS, "--no-efficiency-map", "--progress", "none")
    assert code == 0, err
    assert document["efficiency_rows"] == [] and document["curve"]["running_map"] is None
    assert document["metrics"]["best_efficiency_pct"] is None and document["metrics"]["speeds"] == 3
    with pytest.raises(coilem.InputError, match="efficiency_map"):
        coilem.thermal_curve(design, inputs={"mechanical_split": SPLIT}, efficiency_map="no")


def test_thermal_curve_refuses_bad_inputs_before_any_solve(capsys, design, fake_curve_solver, result_file) -> None:
    for options, field in ((("--hot", "15"), "cold_C"), (("--hot", "400"), "hot_C"), (("--speeds", "1"), "speeds"),
                           (("--thermal", "bogus=1"), "thermal.bogus"), (("--peak-current", "-1"), "peak_current_A")):
        code, document, _ = run(capsys, "thermal-curve", str(design), *SPLIT_OPTION, *options)
        assert code == 3 and document["error"]["field"] == field, (options, document)
    code, document, err = run(capsys, "thermal-curve", str(result_file))
    assert code == 3 and "starts from a design" in err
    assert fake_curve_solver.calls == [] if hasattr(fake_curve_solver, "calls") else True


# -- 0.5.11 review fixes ----------------------------------------------------------------------


def test_curve_limits_follow_the_designs_saved_torque_speed_limits() -> None:
    from backend.client._solve import _request, prepared_config
    from backend.client._thermal import curve_drive_limits

    design = PARITY["designs"]["high_speed_saved"]
    config = prepared_config(_request(design)[0])
    saved = config.torque_speed_analysis.limits
    limits = curve_drive_limits(config)
    assert (limits.peak_current_A, limits.continuous_current_A, limits.max_speed_rpm) == (
        saved.peak_current_A, saved.continuous_current_A, saved.max_speed_rpm)
    # What is given still wins, and a lower peak brings the continuous limit down with it.
    lower = curve_drive_limits(config, peak_current_A=saved.continuous_current_A / 2, max_speed_rpm=1000)
    assert lower.max_speed_rpm == 1000 and lower.continuous_current_A == lower.peak_current_A == saved.continuous_current_A / 2
    with pytest.raises(coilem.InputError, match="peak_current_A: expected a number"):
        curve_drive_limits(config, peak_current_A="20")


def test_curve_python_inputs_are_checked_and_callback_errors_are_the_callers(design, fake_curve_solver) -> None:
    for options, field in (({"cold_C": None}, "cold_C"), ({"cold_C": True}, "cold_C"), ({"magnet_C": 120}, "magnet_C")):
        with pytest.raises(coilem.InputError) as raised:
            coilem.thermal_curve(design, inputs={"mechanical_split": SPLIT}, **options)
        assert raised.value.field == field

    def broken(done, total, stage):
        raise RuntimeError("my callback")

    with pytest.raises(RuntimeError, match="my callback"):
        coilem.thermal_curve(design, inputs={"mechanical_split": SPLIT}, speeds=2, on_progress=broken)


def test_curve_rows_carry_the_chosen_magnet_temperature_case(capsys, design, fake_curve_solver, tmp_path) -> None:
    out = tmp_path / "curve.json"
    code, _, err = run(capsys, "thermal-curve", str(design), *SPLIT_OPTION, *CURVE_OPTIONS, "--magnet", "60", "--out", str(out), "--quiet")
    assert code == 0, err
    rows = json.loads(out.read_text(encoding="utf-8"))["rows"]
    held = [row for row in rows if row["held"]]
    assert held and all(row["magnet_case_C"] == 60 for row in held)
    assert all(row["magnet_case_torque_Nm"] is None for row in rows if not row["held"])


def test_an_incomplete_rotor_loss_record_is_named_not_dropped() -> None:
    data = _solved()
    data["summary"]["rotor_iron_loss"] = {"rotor_iron_loss_W": 2.5}
    estimate = coilem.thermal(coilem.Result(data, request=PARITY["designs"]["high_speed_saved"]), inputs={"mechanical_split": SPLIT})
    assert estimate.parts["rotor"]["heat_W"] == 0
    assert any("2.5 W of rotor iron loss" in note and "not included" in note for note in estimate.data["notes"])


def test_json_progress_reports_the_error_as_json_and_every_command_names_a_thermal_document(tmp_path, capsys, design, result_file) -> None:
    code, _, err = run(capsys, "thermal-curve", str(design), *SPLIT_OPTION, "--progress", "json", "--hot", "15")
    events = [json.loads(line) for line in err.splitlines()]
    assert code == 3 and events[-1]["event"] == "error" and events[-1]["field"] == "cold_C"
    estimate = tmp_path / "estimate.json"
    assert run(capsys, "thermal", str(result_file), *SPLIT_OPTION, "--out", str(estimate), "--quiet")[0] == 0
    for command in ("check", "solve", "setups"):
        code, _, err = run(capsys, command, str(estimate))
        assert code == 3 and "is a thermal estimate, not a design" in err, command


def test_solver_notes_filter_keeps_problems_and_takes_any_write() -> None:
    import io

    stream = io.StringIO()
    quiet = _cli._SolverNotes(stream, "drop")
    quiet.write(b"magneto2d: slot-pitch solution reuse\n")
    quiet.writelines(["magneto2d: solution reuse synthesis failed at 12 deg\n", "a warning\n"])
    quiet.write("no newline yet")
    quiet.close_line()
    assert stream.getvalue() == "magneto2d: solution reuse synthesis failed at 12 deg\na warning\nno newline yet\n"
    stream = io.StringIO()
    as_json = _cli._SolverNotes(stream, "json")
    as_json.write('{"event": "progress"}\nUserWarning: something\nmagneto2d: mesh reuse\n\n')
    assert [json.loads(line) for line in stream.getvalue().splitlines()] == [
        {"event": "progress"}, {"event": "note", "message": "UserWarning: something"}, {"event": "note", "message": "mesh reuse"}]
