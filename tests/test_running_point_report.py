"""The efficiency at running temperature in a run's PDF and CSV: the numbers of the app's card, for the run they belong to."""

import copy
import csv
import io
import re
from pathlib import Path

import pytest
from reportlab.platypus import SimpleDocTemplate

from backend import magnet_loss, thermal_reporting
from backend.loss_breakdown import operating_point_losses
from backend.models import IronLoss, RotorIronLoss
from backend.public_report import _listed, build_public_run_csv
from backend.running_point import run_losses, settle_running_point
from backend.thermal_reporting import RUNNING_LOSS_ROWS, loss_sum_label, running_point_csv_rows, running_point_left_out, running_point_rows
from backend.winding_ac_loss import NO_WIRE_REASON
from tests.test_performance_routes import _events
from tests.test_running_point import RunSolver, api, cooling, run  # noqa: F401 - api is a fixture
from tests.test_settled_point import design
from tests.test_thermal_reporting_legacy import pdf_text

APP_ROWS = (Path(__file__).resolve().parents[1] / "frontend/src/public/runningPoint.ts").read_text(encoding="utf-8")


def saved_run(api, speed_rpm=1500.0):  # noqa: F811
    """A run saved with its losses, and the request that asks for its running temperatures."""

    from backend.solve_workspace import SolveWorkspace
    from tests.test_solve_workspace import _result

    config, summary = run(speed_rpm=speed_rpm)
    losses, _ = run_losses(config, summary)
    result = _result()
    result["summary"] = result["summary"] | summary | {"loss_breakdown": losses.model_dump(mode="json")}
    request = {"config": config.model_dump(mode="json")}
    saved = SolveWorkspace().begin_run(project_name="Saved motor", config=request["config"], submitted_request=request).complete(result)
    return saved, dict(request=request, source={"summary": result["summary"]}, inputs=cooling().model_dump(mode="json"), design_name="Saved motor",
                       saved_run={"project_slug": saved.project_slug, "run_id": saved.run_id})


def calculate(api, body):  # noqa: F811
    events = _events(api.post("/performance/thermal/running/stream", json=body).text)
    assert events[-1][0] == "complete", events[-1]
    return events[-1][1]


def rows_of(response):
    assert response.status_code == 200, response.text
    return {row[1]: row for row in csv.reader(io.StringIO(response.text)) if row[0] == "running_temperature"}


def test_a_saved_runs_report_has_the_numbers_of_the_card(api):  # noqa: F811
    saved, body = saved_run(api)
    record = calculate(api, body)
    result, report = record["result"], f"/runs/{saved.project_slug}/{saved.run_id}/report"
    rows = rows_of(api.get(f"{report}.csv", params={"thermal_running": record["id"]}))
    assert rows["state"][3] == "settled"
    for column in ("entered", "running"):
        name = "as_solved" if column == "entered" else "running"
        assert float(rows[f"{name}.efficiency_pct"][3]) == result[column]["efficiency_pct"]
        assert float(rows[f"{name}.total_loss_W"][3]) == result[column]["loss_table"]["total_loss_W"]
        for part in result[column]["loss_table"]["parts"]:
            if part["loss_W"] is not None:
                assert float(rows[f"{name}.{part['key']}_loss_W"][3]) == part["loss_W"]
    text = " ".join(pdf_text(api.get(f"{report}.pdf", params={"thermal_running": record["id"]}).content).split())
    assert "Efficiency at running temperature" in text and f"{result['running']['efficiency_pct']:.1f}" in text
    assert "As solved (cold)" in text and "Running (warmed up)" in text and "not been compared with a measured motor" in text
    # The stored report is the one written with the run.
    assert "running_temperature" not in api.get(f"{report}.csv").text


def test_a_gmsh_runs_note_stands_beside_its_two_columns(api):  # noqa: F811
    from backend.public_policy import meshed_by_magnetomesh

    _, body = saved_run(api)
    body.pop("saved_run")
    body["source"]["solve_metadata"] = {"mesher": "gmsh"}
    record = calculate(api, body)
    note = record["result"]["mesher_note"]
    assert note.startswith("Gmsh meshed the run as solved") and note not in record["result"]["notes"]
    assert api.solver.points.designs and all(meshed_by_magnetomesh(each) is each for each in api.solver.points.designs)
    assert rows_of(api.get(f"/performance/thermal/report/{record['id']}/csv"))["mesher_note"][3] == note
    text = " ".join(pdf_text(api.get(f"/performance/thermal/report/{record['id']}/pdf").content).split())
    # Directly under the table, before what the table leaves out.
    assert text.index("Efficiency (%)") < text.index(note) < text.index("The running temperatures come from the entered cooling")


def test_a_loss_without_a_value_is_named_in_the_csv():
    from tests.test_solve_workspace import _result

    def left_out(config, summary):
        result = _result()
        result["summary"] |= summary | {"loss_breakdown": run_losses(config, summary)[0].model_dump(mode="json")}
        content = build_public_run_csv(project={}, request={"config": config.model_dump(mode="json")}, result=result, material={}, manifest={})
        return [row[3] for row in csv.reader(io.StringIO(content.decode("utf-8-sig"))) if row[:2] == ["losses", "left_out"]]

    config, summary = run()
    assert left_out(config, summary) == []
    config.solve_params.mechanical_loss_W = 0  # the user's own zero, so it is not named
    summary = {key: value for key, value in summary.items() if key != "winding_ac_loss"}
    summary["rotor_iron_loss"] = summary["rotor_iron_loss"] | {"magnets": None}
    assert left_out(config, summary) == ["AC loss of the winding", "magnet loss"]
    assert [_listed(names) for names in (["a"], ["a", "b"], ["a", "b", "c"])] == ["a", "a and b", "a, b and c"]


def test_the_thermal_inputs_have_their_units(api):  # noqa: F811
    saved, body = saved_run(api)
    rows = rows_of(api.get(f"/runs/{saved.project_slug}/{saved.run_id}/report.csv", params={"thermal_running": calculate(api, body)["id"]}))
    units = {name.removeprefix("input."): row[2] for name, row in rows.items() if name.startswith("input.")}
    assert {name: units[name] for name in ("rotor_to_bearing_K_W", "contact_m2K_W", "housing_h_W_m2K", "slot_k_W_mK", "extra_rotor_heat_W",
                                           "hotspot_allowance_K", "ambient_C", "housing_thickness_mm", "magnet_frequency_limit_Hz")} == {
        "rotor_to_bearing_K_W": "K/W", "contact_m2K_W": "m2 K/W", "housing_h_W_m2K": "W/(m2 K)", "slot_k_W_mK": "W/(m K)", "extra_rotor_heat_W": "W",
        "hotspot_allowance_K": "K", "ambient_C": "C", "housing_thickness_mm": "mm", "magnet_frequency_limit_Hz": "Hz"}


def test_a_result_of_another_run_is_refused(api):  # noqa: F811
    saved, body = saved_run(api)
    other, other_body = saved_run(api, speed_rpm=1200.0)
    record = calculate(api, body)
    other_report = f"/runs/{other.project_slug}/{other.run_id}/report.csv"
    assert api.get(other_report, params={"thermal_running": record["id"]}).status_code == 409
    # Not taken for an estimate or a torque curve either.
    own = f"/runs/{saved.project_slug}/{saved.run_id}/report.csv"
    assert api.get(own, params={"thermal": record["id"]}).status_code == 409
    # One without its run is refused, even with this run's losses: its current angle, for one, may differ.
    unlinked = {name: value for name, value in body.items() if name != "saved_run"}
    turned = copy.deepcopy(unlinked)
    turned["request"]["config"]["solve_params"]["current_angle_deg"] = 30
    # An estimate is not taken for it, with or without its run.
    estimates = [api.post("/performance/thermal/point", json=request) for request in (body, unlinked)]
    assert all(answer.status_code == 200 for answer in estimates)
    refused = [calculate(api, unlinked), calculate(api, turned), *(answer.json() for answer in estimates)]
    for record in refused:
        for kind in ("csv", "pdf"):
            assert api.get(own.replace("csv", kind), params={"thermal_running": record["id"]}).status_code == 409


def test_a_linked_calculation_uses_the_runs_own_operating_point(api):  # noqa: F811
    saved, body = saved_run(api)
    turned = copy.deepcopy(body)
    turned["request"]["config"]["solve_params"]["current_angle_deg"] = 30
    record = calculate(api, turned)
    assert record["config"]["solve_params"]["current_angle_deg"] == body["request"]["config"]["solve_params"]["current_angle_deg"]
    assert record["result"] == calculate(api, body)["result"]


def test_a_point_that_overheats_says_so_and_has_no_efficiency(api):  # noqa: F811
    _, body = saved_run(api)
    body["inputs"] = cooling(housing_h_W_m2K=1, end_space_h_W_m2K=1, airgap_h_W_m2K=1).model_dump(mode="json")
    record = calculate(api, body)
    assert record["result"]["state"] == "overheats"
    report = f"/performance/thermal/report/{record['id']}"
    rows = rows_of(api.get(f"{report}/csv"))
    assert rows["running.efficiency_pct"][3] == "" and rows["running.efficiency_pct"][4] == record["result"]["status_reason"]
    assert float(rows["as_solved.efficiency_pct"][3]) == record["result"]["entered"]["efficiency_pct"]
    text = " ".join(pdf_text(api.get(f"{report}/pdf").content).split())
    assert "No efficiency at running temperature" in text
    assert ("Running (warmed up)" in text) == bool(record["result"]["running"]), "no column of dashes"


def exports(config, summary):
    """One run at its own temperatures, with the text of its PDF part and its CSV rows by name."""

    inputs = cooling(mechanical_split=dict(bearings=0.5, housing=0.5, rotor=0))
    record = settle_running_point(config, summary, inputs, solve=RunSolver()).model_dump(mode="json")
    content = io.BytesIO()
    SimpleDocTemplate(content).build(thermal_reporting.running_point_story(record))
    return record, pdf_text(content.getvalue()), {row[1]: row for row in running_point_csv_rows(record)}


def test_a_sum_without_a_loss_of_the_run_is_not_called_a_total():
    # Every loss, and no wire: nobody asked for the AC loss then.
    for motor in (None, design(strand_mm=None)):
        record, text, _ = exports(*run(motor))
        assert record["state"] == "settled" and "Total losses (W)" in text and "Known loss subtotal" not in text
    # A wire outside the range of the method: both columns have the other losses.
    record, text, rows = exports(*run(design(strand_mm=2, turns=4), speed_rpm=24000))
    assert record["running"] and rows["running.total_loss_W"][3] and "Known loss subtotal (W)" in text and "Total losses" not in text
    assert "The 2 mm strand" in rows["running.efficiency_pct"][4]
    # A magnet loss that could not be calculated: there is only the run as solved.
    config, summary = run()
    summary["rotor_iron_loss"]["magnets"] = magnet_loss.unavailable("The field in the magnets could not be read.").model_dump(mode="json")
    iron, rotor = IronLoss.model_validate(summary["iron_loss"]), RotorIronLoss.model_validate(summary["rotor_iron_loss"])
    _, losses = operating_point_losses(config, summary["avg_torque_Nm"], iron, rotor_iron_loss=rotor)
    summary["loss_breakdown"] = losses.model_dump(mode="json")
    record, text, rows = exports(config, summary)
    assert record["running"] is None and "Known loss subtotal (W)" in text and "Total losses" not in text
    assert rows["as_solved.efficiency_pct"][4].startswith("Efficiency needs the magnet loss")
    assert rows["running.efficiency_pct"][4].startswith("The magnet loss is missing, so its heat is unknown.")


def test_one_incomplete_column_is_enough_for_a_subtotal():
    def table(**status):
        reasons = {"no_wire": ("unavailable", NO_WIRE_REASON)}
        found = {key: reasons.get(value, (value, "A reason.")) for key, value in status.items()}
        return {"parts": [dict(key=key, status=found.get(key, ("experimental",))[0], status_reason=found.get(key, (None, None))[1])
                          for key, _, _ in RUNNING_LOSS_ROWS]}

    whole = [table(), table(winding_ac="no_wire"), table(rotor_iron="not_calculated", magnets="not_calculated", mechanical="not_entered")]
    assert loss_sum_label(*whole, None, {}) == "Total loss" and loss_sum_label(*whole, whole="Total losses") == "Total losses"
    for key in ("stator_iron", "rotor_iron", "magnets", "winding_ac"):
        assert loss_sum_label(table(), table(**{key: "unavailable"})) == "Known loss subtotal", key


def test_settled_temperatures_without_shaft_output_say_why_there_is_no_efficiency():
    reason = "The losses exceed the electromagnetic power at this operating point."
    # Warm, the motor gives less: 28 W of friction leave a little shaft power as solved and none at running temperature.
    for mechanical_W, as_solved in ((28, ""), (30, reason)):
        record, text, rows = exports(*run(design(mechanical_loss_W=mechanical_W)))
        assert record["state"] == "settled" and record["running"]["shaft_power_W"] < 0
        assert rows["running.efficiency_pct"][3:] == ["", reason] and rows["as_solved.efficiency_pct"][4] == as_solved
        assert f"No efficiency at running temperature: {reason}" in text and "Experimental:" not in text


def test_only_a_run_that_warms_up_is_called_cold():
    def names(entered, running, **inputs):
        at = lambda pair: pair and dict(zip(("winding_temperature_C", "magnet_temperature_C"), pair))  # noqa: E731
        return thermal_reporting.running_point_columns({"entered": at(entered), "running": at(running), "inputs": inputs})

    words, plain = ("As solved (cold)", "Running (warmed up)"), ("As solved", "Running")
    assert names((20, 20), (48, 40)) == words
    assert names((100, 80), (48, 40)) == names((20, 80), (48, 40)) == plain
    # Without a running point, cold means no warmer than the surroundings.
    assert names((20, 20), None, ambient_C=25) == words
    assert names((100, 20), None, ambient_C=25) == names((20, 20), None) == plain


@pytest.mark.parametrize("kept", [True, False])
def test_what_is_left_out_is_named(kept):
    config, summary = run()
    record = settle_running_point(config, summary, cooling(), solve=RunSolver()).model_dump(mode="json")
    if not kept:
        for column in ("entered", "running"):
            next(part for part in record[column]["loss_table"]["parts"] if part["key"] == "magnets")["loss_W"] = None
    named = "magnet loss" in running_point_left_out(record)
    assert named is not kept and ("magnets_loss_W" in {row[0] for row in running_point_rows(record)}) is kept
    assert (["running_temperature", "left_out", "", "magnet loss", ""] in list(running_point_csv_rows(record))) is not kept


def test_the_app_and_the_reports_name_the_same_losses():
    listed = re.search(r"const RUNNING_LOSSES[^=]*= \[(.*?)\n\];", APP_ROWS, re.S).group(1)
    assert re.findall(r"\['(\w+)', '([^']+)'\]", listed) == [(key, label) for key, label, _ in RUNNING_LOSS_ROWS]
    names = re.search(r"const LEFT_OUT_NAMES[^=]*= \{(.*?)\n\};", APP_ROWS, re.S).group(1)
    assert dict(re.findall(r"(\w+): '([^']+)'", names)) == {key: name for key, _, name in RUNNING_LOSS_ROWS}
    app_table = (Path(__file__).resolve().parents[1] / "frontend/src/public/lossTable.ts").read_text(encoding="utf-8")
    assert f"NO_WIRE_REASON = '{NO_WIRE_REASON}'" in app_table and "'Known loss subtotal'" in app_table, "one rule for the sum on both sides"
    assert thermal_reporting.RUNNING_POINT_TITLE in (Path(__file__).resolve().parents[1] / "frontend/src/public/RunningPointCard.tsx").read_text(
        encoding="utf-8")
