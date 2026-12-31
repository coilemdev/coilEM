"""Performance report (#142): the Torque-speed tab's results as a PDF, the performance CSV and the id/iq table."""

from __future__ import annotations

import csv
import io
import math

import pytest
from fastapi.testclient import TestClient

from backend.drive_performance import efficiency_map, torque_speed_envelope
from backend.performance_report import (
    IDIQ_STEPS,
    ReportContext,
    SolvedPoint,
    build_idiq_table_csv,
    build_performance_csv,
    build_performance_pdf,
    performance_data,
)
from backend.public_main import app
from tests.test_drive_performance import LAMBDA_PM, LIMITS, POLE_PAIRS, _map

L_D, L_Q = 0.0004, 0.0008  # an IPM: reluctance torque pulls MTPA toward negative i_d
INPUTS = {"phase_resistance_ohm": 0.05, "winding_temperature_C": 80.0, "mechanical_loss_W": 5.0}
CONTEXT = ReportContext(
    design_name="IPM <test> & co", current_unit="A rms", dc_bus_source="estimated", map_preset="preview",
    solved_point=SolvedPoint(speed_rpm=3000.0, torque_Nm=10.0, current_angle_deg=20.0),
)


@pytest.fixture(scope="module")
def data():
    return performance_data(_map(L_D, L_Q), LIMITS, **INPUTS)


def _csv_rows(content: bytes) -> list[list[str]]:
    lines = content.decode("utf-8").splitlines()
    assert lines[0] == "report_schema,coilem.performance_report.v1"
    return list(csv.reader(lines[1:]))[1:]


def _value(rows: list[list[str]], section: str, field: str) -> float:
    return float(next(row[3] for row in rows if row[0] == section and row[1] == field))


def test_report_preserves_the_mechanical_loss_inputs_and_each_speed():
    data = performance_data(_map(L_D, L_Q), LIMITS, mechanical_reference_speed_rpm=3000, mechanical_air_drag_share=.25, **INPUTS)
    rows = _csv_rows(build_performance_csv(data, CONTEXT))
    assert _value(rows, "input", "mechanical_reference_speed") == 3000
    assert _value(rows, "input", "mechanical_air_drag_share") == .25
    recorded = [float(row[3]) for row in rows if row[1] == "mechanical_loss_by_speed"]
    assert recorded == pytest.approx(data.efficiency.mechanical_loss_by_speed_W)


def test_the_report_carries_the_tabs_envelope_and_efficiency_map(data):
    flux_map = _map(L_D, L_Q)
    envelope = torque_speed_envelope(flux_map, LIMITS, phase_resistance_ohm=0.05, winding_temperature_C=80.0)
    efficiency = efficiency_map(
        flux_map, LIMITS, phase_resistance_ohm=0.05, winding_temperature_C=80.0, mechanical_loss_W=5.0, envelope=envelope
    )
    assert data.envelope == envelope
    assert data.efficiency == efficiency


def test_the_csv_holds_the_same_numbers(data):
    rows = _csv_rows(build_performance_csv(data, CONTEXT))
    peak = data.curve("peak")
    assert _value(rows, "result", "peak_torque") == pytest.approx(peak.torque_Nm[0], rel=1e-11)
    assert _value(rows, "result", "base_speed") == pytest.approx(peak.base_speed_rpm, rel=1e-11)
    assert _value(rows, "result", "best_efficiency") == pytest.approx(data.best_efficiency_pct, rel=1e-11)
    speeds = [float(row[3]) for row in rows if row[0] == "torque_speed_peak" and row[1] == "speed"]
    assert speeds == pytest.approx(peak.speed_rpm, rel=1e-11)
    cells = sum(value is not None for line in data.efficiency.efficiency_pct for value in line)
    assert sum(row[0] == "efficiency_map" and row[1] == "efficiency" for row in rows) == cells
    assert _value(rows, "input", "peak_current_rms") == pytest.approx(LIMITS.peak_current_A / math.sqrt(2))
    assert _value(rows, "map", "loaded_sweep_positions_per_point") == data.flux_map.rotor_positions
    assert all(row[1] != "rotor_iron_loss_sampling" for row in rows)
    assert next(row[3] for row in rows if row[1] == "dc_bus_source") == "estimated"
    assert sum(row[0] == "map_point" and row[1] == "status" for row in rows) == len(data.flux_map.points)


def test_csv_column_names_identify_numbers_and_units(data):
    # Consumers use the header, rather than knowing the columns' positions.
    # A swapped header silently interpreted "N m" as the torque's value.
    body = build_performance_csv(data, CONTEXT).decode("utf-8").split("\n", 1)[1]
    reader = csv.DictReader(io.StringIO(body))
    assert reader.fieldnames == ["section", "field", "unit", "value", "sample_index"]
    rows = list(reader)
    torque = next(row for row in rows if row["section"] == "result" and row["field"] == "peak_torque")
    assert torque["unit"] == "N m"
    assert float(torque["value"]) == pytest.approx(data.curve("peak").torque_Nm[0], rel=1e-11)
    sample = next(row for row in rows if row["section"] == "torque_speed_peak" and row["field"] == "speed")
    assert sample["unit"] == "rpm"
    assert float(sample["value"]) == data.curve("peak").speed_rpm[int(sample["sample_index"])]


def test_mtpa_follows_the_analytic_trajectory(data):
    saliency = L_Q - L_D

    def torque(current, gamma):
        i_d, i_q = -current * math.sin(math.radians(gamma)), current * math.cos(math.radians(gamma))
        return 1.5 * POLE_PAIRS * (LAMBDA_PM * i_q + (L_D - L_Q) * i_d * i_q)

    for row in data.mtpa[1:]:
        current = row.current_peak_A
        i_d = (LAMBDA_PM - math.sqrt(LAMBDA_PM**2 + 8 * saliency**2 * current**2)) / (4 * saliency)
        best = math.degrees(math.asin(-i_d / current))
        # Within 0.1% of the most torque everywhere; below the first map current the
        # torque is too flat in angle to pin the angle, above it the angle is exact.
        assert torque(current, row.gamma_deg) == pytest.approx(torque(current, best), rel=1e-3)
        if current >= data.flux_map.current_peak_A[1]:
            assert row.gamma_deg == pytest.approx(best, abs=0.1)
    assert data.mtpa[-1].current_peak_A == LIMITS.peak_current_A
    # A surface-magnet motor has no reluctance torque: MTPA stays on the q-axis.
    spm = performance_data(_map(0.0005, 0.0005), LIMITS, **INPUTS)
    assert max(abs(row.gamma_deg) for row in spm.mtpa) < 0.15


def test_inductance_rows_are_the_tabs_secant_values(data):
    assert [row.current_peak_A for row in data.inductance] == data.flux_map.current_peak_A[1:]
    for row in data.inductance:
        assert row.l_d_H == pytest.approx(L_D)
        assert row.l_q_H == pytest.approx(L_Q)


def test_the_idiq_table_covers_the_map_and_is_exact_at_its_points(data):
    largest = data.flux_map.current_peak_A[-1]
    assert all(math.hypot(row.i_d_A, row.i_q_A) <= largest * (1 + 1e-9) and row.i_d_A <= 0 <= row.i_q_A for row in data.idiq)
    # A quarter disk of the 21 x 21 grid: about pi/4 of it, each axis end included.
    assert 0.75 * IDIQ_STEPS**2 < len(data.idiq) < 0.82 * IDIQ_STEPS**2
    points = {(point.current_peak_A, point.gamma_deg): point for point in data.flux_map.points}
    on_node = [row for row in data.idiq if row.i_q_A == 0.0 and -row.i_d_A in data.flux_map.current_peak_A and row.i_d_A < 0]
    assert on_node
    for row in on_node:
        point = points[(-row.i_d_A, 90)]
        assert (row.lambda_d_Wb, row.lambda_q_Wb, row.torque_Nm) == pytest.approx(
            (point.lambda_d_Wb, point.lambda_q_Wb, point.avg_torque_Nm), abs=1e-12
        )
    lines = build_idiq_table_csv(data, CONTEXT).decode("utf-8").splitlines()
    header = next(index for index, line in enumerate(lines) if not line.startswith("#"))
    assert lines[header] == "i_d_A,i_q_A,current_peak_A,current_rms_A,gamma_deg,lambda_d_Wb,lambda_q_Wb,torque_Nm"
    assert len(lines) - header - 1 == len(data.idiq)
    assert "experimental" in "\n".join(lines[:header])


def test_the_pdf_shows_the_results_with_their_status(data):
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(io.BytesIO(build_performance_pdf(data, CONTEXT)))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    peak = data.curve("peak")
    assert f"{peak.torque_Nm[0]:.3f}".rstrip("0").rstrip(".") + " N m" in text
    assert f"{data.best_efficiency_pct:.3f}".rstrip("0").rstrip(".") + "%" in text
    assert "IPM <test> & co" in text and "estimated from the back EMF" in text
    assert text.count("Experimental") >= 5  # every chart carries its status
    assert "Solved point" in text and "e+0" not in text
    assert "Edit the limits in Solve > Analysis > Torque–speed map" in " ".join(text.split())


def test_reports_distinguish_rotor_history_from_the_loaded_sweep():
    from tests.test_rotor_loss_integration import rotor_map

    flux_map = rotor_map(missing=True)
    data = performance_data(flux_map, LIMITS, **INPUTS)
    rows = _csv_rows(build_performance_csv(data, CONTEXT))
    sampling = next(row[3] for row in rows if row[:2] == ["map", "rotor_iron_loss_sampling"])
    assert "384 samples per mechanical turn + 1 closure position" in sampling
    assert f"{len(flux_map.points) - 1} of {len(flux_map.points)} grid rows" in sampling
    counts = [row[3] for row in rows if row[:2] == ["map_point", "rotor_history_positions_including_closure"]]
    assert counts == ["", *(["385"] * (len(flux_map.points) - 1))]

    # A motor that repeats six times a turn is solved over one of those parts.
    points = [point if point.rotor_iron_loss is None or point.rotor_iron_loss.status == "unavailable" else point.model_copy(
        update={"rotor_iron_loss": point.rotor_iron_loss.model_copy(update={"repeats_per_turn": 6})}) for point in flux_map.points]
    data = performance_data(flux_map.model_copy(update={"points": points}), LIMITS, **INPUTS)
    rows = _csv_rows(build_performance_csv(data, CONTEXT))
    sampling = next(row[3] for row in rows if row[:2] == ["map", "rotor_iron_loss_sampling"])
    assert "384 samples per mechanical turn, solved over 1/6 of it, which repeats, + 1 closure position" in sampling
    counts = [row[3] for row in rows if row[:2] == ["map_point", "rotor_history_positions_including_closure"]]
    assert counts == ["", *(["65"] * (len(flux_map.points) - 1))]
    pdf = pytest.importorskip("pypdf").PdfReader(io.BytesIO(build_performance_pdf(data, CONTEXT)))
    text = " ".join(" ".join(page.extract_text() for page in pdf.pages).split())
    assert f"{flux_map.rotor_positions} loaded sweep positions per point" in text
    assert sampling in text


@pytest.fixture
def client():
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def _body(**context):
    return {
        "map": _map(L_D, L_Q).model_dump(mode="json"),
        "limits": LIMITS.model_dump(mode="json"),
        **INPUTS,
        "context": {"design_name": "My motor / v2", **context},
    }


@pytest.mark.parametrize(
    ("kind", "media", "filename"),
    [
        ("pdf", "application/pdf", "My-motor-v2-performance.pdf"),
        ("csv", "text/csv", "My-motor-v2-performance.csv"),
        ("idiq", "text/csv", "My-motor-v2-idiq-table.csv"),
    ],
)
def test_the_route_returns_each_download(client, kind, media, filename):
    response = client.post(f"/performance/report/{kind}", json=_body())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media)
    assert response.headers["content-disposition"] == f'attachment; filename="{filename}"'


def test_the_route_refuses_bad_requests(client):
    assert client.post("/performance/report/xlsx", json=_body()).status_code == 422
    body = _body()
    body["limits"]["dc_bus_V"] = -5
    assert client.post("/performance/report/pdf", json=body).status_code == 422
    body = _body(current_unit="mA")
    assert client.post("/performance/report/pdf", json=body).status_code == 422
    body = _body(phase_resistance={"status": "verified", "reason": ""})
    assert client.post("/performance/report/pdf", json=body).status_code == 422


def test_the_route_carries_the_tabs_resistance_status(client):
    # The shape PerformancePanel.tsx sends: recordStatus() of the winding record.
    body = _body(phase_resistance={"status": "qualified", "reason": "Passes the gate."})
    rows = list(csv.reader(io.StringIO(client.post("/performance/report/csv", json=body).text)))
    status = {row[1]: row[3] for row in rows if len(row) >= 4 and row[0] == "status"}
    assert (status["phase_resistance"], status["phase_resistance_reason"]) == ("qualified", "Passes the gate.")


def test_thermal_supplement_keeps_status_inputs_and_limit_in_both_reports(data):
    from pypdf import PdfReader

    record = dict(status="experimental", status_reason="Uncalibrated estimate under stated cooling assumptions",
        inputs=dict(cooling="still_air", hotspot_allowance_K=15, calibration_source=None),
        points=[dict(speed_rpm=1000, limiting_constraint="winding_temperature", status="experimental",
                     status_reason="Missing rotor heat", point=dict(torque_Nm=1.234567, winding_temperature_C=139.5,
                     magnet_temperature_C=65, verification_status="NOT_COMPARED"))])
    context = CONTEXT.model_copy(update={"thermal_rating": record})
    rows = _csv_rows(build_performance_csv(data, context))
    assert any(row[0] == "thermal_rating" and row[1] == "inputs.hotspot_allowance_K" and row[3] == "15" for row in rows)
    assert any(row[0] == "thermal_rating" and row[1] == "points[0].limiting_constraint" and row[3] == "winding_temperature" for row in rows)
    assert any(row[0] == "thermal_rating" and row[1] == "points[0].status_reason" and row[3] == "Missing rotor heat" for row in rows)
    text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(build_performance_pdf(data, context))).pages)
    assert "Thermally limited torque" in text
    assert "experimental: Uncalibrated estimate" in text
    assert "Missing rotor heat" not in text
    assert "The CSV lists the detailed checks for each speed." in text
    assert "1.235" in text
