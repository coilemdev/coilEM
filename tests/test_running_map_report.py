"""The running-temperature efficiency map in Python rows, the CSV and the PDF."""

import copy
import csv
import io

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table

import coilem
from backend.models import DriveLimits
from backend.running_map_report import best_running_efficiency, running_map_csv_rows, running_map_rows, running_map_story
from backend.thermal_rating import thermal_rating
from backend.thermal_reporting import thermal_csv_rows, thermal_story
from tests.test_settled_point import design, solved
from tests.test_thermal_rating import cooling

FAILED = 1  # The speed whose direct solve is made to fail.


@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    return solved(tmp_path_factory.mktemp("maps"), design())


def curve(maps, h, torques=13):
    limits = DriveLimits(dc_bus_V=60, peak_current_A=20, continuous_current_A=16, max_speed_rpm=4500)
    rating = thermal_rating(maps, cooling(housing_h_W_m2K=h, end_space_h_W_m2K=h, airgap_h_W_m2K=h), limits,
                            speed_samples=4, current_samples=5, angle_samples=4, running_torque_points=torques)
    return rating.model_dump(mode="json")


@pytest.fixture(scope="module")
def mixed(maps):
    """Settled points, overheating points and one speed that its direct solve does not confirm."""

    record = curve(maps, 150)
    column = record["running_map"]["columns"][FAILED]
    column["direct_check"] = "FAIL"
    for cell in column["cells"]:
        cell["efficiency_pct"], cell["reason"] = None, cell["reason"] + " The direct check failed."
    states = {cell["state"] for column in record["running_map"]["columns"] for cell in column["cells"]}
    assert {"settled", "overheats"} <= states and any(cell["state"] == "settled" for cell in column["cells"])
    return record


def words(story):
    """Every paragraph of a story, tables and kept-together blocks included."""

    for item in story:
        if isinstance(item, Paragraph):
            yield item.getPlainText()
        elif isinstance(item, Table):
            yield from words(cell for row in item._cellvalues for cell in row)
        elif hasattr(item, "_content"):
            yield from words(item._content)


def build(story):
    SimpleDocTemplate(io.BytesIO(), pagesize=A4, leftMargin=42.52, rightMargin=42.52).build(story)


def test_a_row_has_an_efficiency_only_where_the_motor_can_hold_the_point(mixed):
    running = mixed["running_map"]
    rows = running_map_rows(running)
    assert len(rows) == len(running["columns"]) * len(running["torque_Nm"])
    cells = [(column, cell) for column in running["columns"] for cell in column["cells"]]
    for row, (column, cell) in zip(rows, cells, strict=True):
        assert (row["speed_rpm"], row["state"], row["direct_solve"]) == (column["speed_rpm"], cell["state"], column["direct_check"])
        assert (row["winding_C"], row["magnets_C"]) == (cell["winding_temperature_C"], cell["magnet_temperature_C"])
        if cell["state"] == "settled" and column["direct_check"] != "FAIL":
            assert row["efficiency_pct"] == cell["efficiency_pct"] and row["total_loss_W"] == cell["loss_table"]["total_loss_W"]
        else:
            # Input and shaft power would give the efficiency back, so they are left out with it.
            assert {row[key] for key in ("efficiency_pct", "shaft_power_W", "input_power_W", "total_loss_W")} == {None}
        assert (row["reason"] is None) == (row["efficiency_pct"] is not None)
        assert row["reason"] in (None, cell["reason"])
    best = best_running_efficiency(rows)
    assert best["efficiency_pct"] == max(cell["efficiency_pct"] for _, cell in cells if cell["efficiency_pct"] is not None)


def test_the_python_curve_gives_the_best_point_and_the_rows(mixed, tmp_path):
    result = coilem.ThermalCurve(mixed)
    rows = result.efficiency_rows()
    assert rows == running_map_rows(mixed["running_map"])
    best, numbers = best_running_efficiency(rows), result.metrics()
    assert (numbers["best_efficiency_pct"], numbers["best_efficiency_speed_rpm"], numbers["best_efficiency_torque_Nm"]) == (
        best["efficiency_pct"], best["speed_rpm"], best["torque_Nm"])
    assert f"best efficiency at running temperature {best['efficiency_pct']:.1f} %" in result.summary_text()
    with result.efficiency_to_csv(tmp_path / "map.csv").open(newline="", encoding="utf-8") as handle:
        written = list(csv.DictReader(handle))
    assert [row["reason"] for row in written] == [row["reason"] or "" for row in rows]
    assert [row["efficiency_pct"] for row in written] == ["" if row["efficiency_pct"] is None else str(row["efficiency_pct"]) for row in rows]


def test_the_csv_numbers_each_point_once_and_never_flattens_the_record(mixed):
    running = mixed["running_map"]
    rows = list(thermal_csv_rows({"result": mixed}, "thermal"))
    assert all(len(row) == 5 for row in rows) and not any("running_map" in str(row[1]) for row in rows)
    points = [row for row in rows if row[0] == "running_efficiency_map"]
    assert points == list(running_map_csv_rows(running))
    read = {}
    for _, field, _, value, index in points:
        if field not in ("status", "note"):
            assert field not in read.setdefault(index, {}), "one value of each kind per point"
            read[index][field] = value
    assert len(read) == len(running["columns"]) * len(running["torque_Nm"])
    for row, point in zip(running_map_rows(running), read.values(), strict=True):
        assert (point["speed"], point["torque"], point["state"]) == (row["speed_rpm"], row["torque_Nm"], row["state"])
        assert point.get("efficiency") == row["efficiency_pct"] and point.get("reason") == row["reason"]
        parts = [value for field, value in point.items() if field.endswith("_loss") and field != "total_loss"]
        assert sum(parts) == pytest.approx(row["total_loss_W"]) if row["total_loss_W"] is not None else not parts


def test_the_pdf_names_the_best_point_the_failed_speed_and_the_reasons(mixed):
    text = list(words(running_map_story(mixed)))
    best = best_running_efficiency(running_map_rows(mixed["running_map"]))
    assert any(line.startswith(f"Best efficiency {best['efficiency_pct']:.1f}% at") for line in text)
    assert "Differs" in text and "Not confirmed" in text and "Short-time only" in text
    assert sum("Their estimated temperature is" in line for line in text) <= 1, "reasons that differ only in a temperature are one line"
    counts = [int(line) for line, label in zip(text, text[1:]) if label in ("Short-time only", "Not confirmed", "Settled", "No operating point")
              and line.isdigit()]
    assert sum(counts) <= sum(row["efficiency_pct"] is None for row in running_map_rows(mixed["running_map"]))
    build(thermal_story(copy.deepcopy(mixed), rating=True))


def test_a_motor_that_holds_no_speed_still_has_a_page(maps):
    record = curve(maps, 5)
    assert all(row["efficiency_pct"] is None for row in running_map_rows(record["running_map"]))
    assert "No point of this map has an efficiency." in list(words(running_map_story(record)))
    build(thermal_story(record, rating=True))


def test_a_curve_saved_without_the_map_exports_as_before(maps):
    record = curve(maps, 150, torques=0)
    assert record["running_map"] is None and running_map_rows(None) == [] and running_map_story(record) == []
    older = {key: value for key, value in record.items() if key != "running_map"}
    assert not any(row[0] == "running_efficiency_map" for row in thermal_csv_rows(older))
    assert list(words(thermal_story(older, rating=True))) == list(words(thermal_story(record, rating=True)))
