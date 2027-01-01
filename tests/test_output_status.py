"""Every 0.5.0 output says whether it is qualified or experimental, with the reason (public issue 143).

The d/q card, losses and efficiency, the iron-loss map, the torque-speed
envelope, the efficiency map, the magnet temperature derating and the phase
resistance each carry a status in the UI, the run PDF and CSV, and the
performance PDF and CSV.
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

import pytest

from backend import qualification
from backend.loss_breakdown import operating_point_losses
from backend.magnet_temperature import magnet_temperature_record
from backend.models import MotorConfig
from backend.models.performance import (
    COGGING_TORQUE_QUALIFIED_REASON,
    COGGING_TORQUE_STATUS_REASON,
    DQ_FLUX_LINKAGE_QUALIFIED_REASON,
    DQ_FLUX_LINKAGE_STATUS_REASON,
    DQ_INDUCTANCE_STATUS_REASON,
    FLUX_LINKAGE_MAP_STATUS_REASON,
    MAGNET_TEMPERATURE_QUALIFIED_REASON,
    MAGNET_TEMPERATURE_STATUS_REASON,
    PHASE_RESISTANCE_DERIVED_WIRE_STATUS_REASON,
    PHASE_RESISTANCE_STATUS_REASON,
    PHASE_RESISTANCE_UNRECORDED_STATUS_REASON,
    DqFluxLinkage,
)
from backend.models.result import SolveMetadata
from backend.performance_report import ReportContext, StatedStatus, build_performance_csv, build_performance_pdf, performance_data
from backend.public_report import build_public_run_csv, build_public_run_pdf
from backend.qualification import magnet_temperature_status
from backend.solve_workspace import apply_output_statuses
from tests.test_drive_performance import LIMITS, _map
from tests.test_loss_breakdown import RAW, _config, _iron, _stored_result
from tests.test_magnet_temperature import _config as _magnet_config
from tests.test_rotor_layout import INNER, outer_config

pypdf = pytest.importorskip("pypdf")

# The reasons the app mirrors, for records stored without a status and for the Solve page before a run.
MIRRORED = {
    "COGGING_TORQUE_QUALIFIED_REASON": COGGING_TORQUE_QUALIFIED_REASON,
    "COGGING_TORQUE_STATUS_REASON": COGGING_TORQUE_STATUS_REASON,
    "DQ_FLUX_LINKAGE_STATUS_REASON": DQ_FLUX_LINKAGE_STATUS_REASON,
    "DQ_INDUCTANCE_STATUS_REASON": DQ_INDUCTANCE_STATUS_REASON,
    "FLUX_LINKAGE_MAP_STATUS_REASON": FLUX_LINKAGE_MAP_STATUS_REASON,
    "MAGNET_TEMPERATURE_QUALIFIED_REASON": MAGNET_TEMPERATURE_QUALIFIED_REASON,
    "PHASE_RESISTANCE_STATUS_REASON": PHASE_RESISTANCE_STATUS_REASON,
    "PHASE_RESISTANCE_UNRECORDED_STATUS_REASON": PHASE_RESISTANCE_UNRECORDED_STATUS_REASON,
    "MAGNET_TEMPERATURE_STATUS_REASON": MAGNET_TEMPERATURE_STATUS_REASON,
}
REASONS = {
    **MIRRORED,
    "PHASE_RESISTANCE_DERIVED_WIRE_STATUS_REASON": PHASE_RESISTANCE_DERIVED_WIRE_STATUS_REASON,
    "DQ_FLUX_LINKAGE_QUALIFIED_REASON": DQ_FLUX_LINKAGE_QUALIFIED_REASON,
}


def _pdf_text(pdf: bytes) -> str:
    return " ".join(" ".join(page.extract_text() or "" for page in pypdf.PdfReader(io.BytesIO(pdf)).pages).split())


def _status_rows(content: bytes) -> dict[str, str]:
    rows = csv.reader(io.StringIO(content.decode("utf-8")))
    return {row[1]: row[3] for row in rows if len(row) >= 4 and row[0] == "status"}


@pytest.mark.parametrize("reason", REASONS.values())
def test_reasons_print_in_a_report_and_stay_inside_the_public_boundary(reason: str) -> None:
    assert reason.isascii(), "the PDF's standard fonts have no Greek letters"
    assert "femm" not in reason.lower() and "thermal" not in reason.lower()


@pytest.mark.parametrize("measured", [True, False], ids=["measured-physics", "qualification-pending"])
def test_each_record_says_whether_a_benchmark_gate_covers_it(monkeypatch, measured: bool) -> None:
    monkeypatch.setattr(qualification, "evidence_matches_runtime", lambda: measured)
    monkeypatch.setattr(qualification, "record_mesher", lambda: "magnetomesh")
    config = _config(current_amplitude_A=10.0, rated_speed_rpm=3000)
    winding, _ = operating_point_losses(config, 2.0, _iron())
    assert (winding.status, winding.status_reason) == ("qualified", PHASE_RESISTANCE_STATUS_REASON)
    derived, _ = operating_point_losses(config.model_copy(update={"winding": config.winding.model_copy(update={"wire": None})}), 2.0, _iron())
    assert (derived.status, derived.status_reason) == ("experimental", PHASE_RESISTANCE_DERIVED_WIRE_STATUS_REASON)
    # The solver's d/q record starts experimental; the stored run qualifies it
    # inside its gates (tests/test_qualification.py). Ld and Lq never are.
    dq = DqFluxLinkage(i_d_A=0.0, i_q_A=10.0, lambda_d_Wb=0.01, lambda_q_Wb=0.001, torque_dq_Nm=0.3)
    assert (dq.status, dq.status_reason) == ("experimental", DQ_FLUX_LINKAGE_STATUS_REASON)
    assert (dq.inductance_status, dq.inductance_status_reason) == ("experimental", DQ_INDUCTANCE_STATUS_REASON)

    # The solver records the derating as experimental; the stored run qualifies
    # it for a qualified design inside the temperature gates, and only there.
    record = magnet_temperature_record(_magnet_config(100.0))
    assert (record["magnet_temperature_status"], record["magnet_temperature_status_reason"]) == ("experimental", MAGNET_TEMPERATURE_STATUS_REASON)
    for temperature, expected in (
        (100.0, ("qualified", MAGNET_TEMPERATURE_QUALIFIED_REASON) if measured else ("experimental", MAGNET_TEMPERATURE_STATUS_REASON)),
        (110.0, ("experimental", MAGNET_TEMPERATURE_STATUS_REASON)),
    ):
        stored = {"solve_metadata": magnet_temperature_record(_magnet_config(temperature))}
        apply_output_statuses(stored, _magnet_config(temperature).model_dump(mode="json"))
        assert (stored["solve_metadata"]["magnet_temperature_status"], stored["solve_metadata"]["magnet_temperature_status_reason"]) == expected
    metadata = SolveMetadata(solver_name="magneto2d", mesh_element_count=100, rotor_positions=2, timestamp="2026-10-22T00:00:00Z", **record)
    assert metadata.magnet_temperature_status == "experimental"


def _derated_result(*, with_statuses: bool) -> dict:
    result = _stored_result()
    record = magnet_temperature_record(_magnet_config(100.0))
    if not with_statuses:
        record = {key: value for key, value in record.items() if "status" not in key}
        for key in ("status", "status_reason"):
            result["summary"]["winding_resistance"].pop(key)
    result["solve_metadata"].update(record)
    if with_statuses:
        # As the stored run records it (backend/solve_workspace.py).
        status, reason = magnet_temperature_status(_magnet_config(100.0))
        result["solve_metadata"].update(magnet_temperature_status=status, magnet_temperature_status_reason=reason)
        result["summary"]["dq_flux_linkage"].update(status="experimental", status_reason=DQ_FLUX_LINKAGE_STATUS_REASON)
    return result


@pytest.mark.parametrize("with_statuses", [True, False], ids=["recorded", "stored-before-statuses"])
@pytest.mark.parametrize("measured", [True, False], ids=["measured-physics", "qualification-pending"])
def test_the_run_pdf_and_csv_give_each_output_its_status_and_reason(monkeypatch, with_statuses: bool, measured: bool) -> None:
    monkeypatch.setattr(qualification, "evidence_matches_runtime", lambda: measured)
    monkeypatch.setattr(qualification, "record_mesher", lambda: "magnetomesh")
    result = _derated_result(with_statuses=with_statuses)
    arguments = {"project": RAW, "request": {"resolved_config": RAW}, "result": result, "material": {}, "manifest": {}}

    status = _status_rows(build_public_run_csv(**arguments))
    loss = result["summary"]["loss_breakdown"]
    # A winding stored before it carried a status predates the phase-resistance gate.
    resistance, resistance_reason = (
        ("qualified", PHASE_RESISTANCE_STATUS_REASON) if with_statuses else ("experimental", PHASE_RESISTANCE_UNRECORDED_STATUS_REASON)
    )
    # Derated magnets recorded without a status were experimental.
    magnets, magnets_reason = (
        ("qualified", MAGNET_TEMPERATURE_QUALIFIED_REASON) if with_statuses and measured else ("experimental", MAGNET_TEMPERATURE_STATUS_REASON)
    )
    assert status == {
        "dq_flux_linkage": "experimental", "dq_flux_linkage_reason": DQ_FLUX_LINKAGE_STATUS_REASON,
        "dq_inductance": "experimental", "dq_inductance_reason": DQ_INDUCTANCE_STATUS_REASON,
        "phase_resistance": resistance, "phase_resistance_reason": resistance_reason,
        "iron_loss": "experimental", "iron_loss_reason": "Grade limits.",
        "efficiency": "experimental", "efficiency_reason": loss["efficiency_status_reason"],
        "magnet_temperature": magnets, "magnet_temperature_reason": magnets_reason,
    }

    text = _pdf_text(build_public_run_pdf(**arguments))
    assert "Status of the performance outputs" in text
    for output in (
        "d/q flux linkage: experimental.",
        "Ld, Lq, saliency and characteristic current: experimental.",
        f"Phase resistance and copper loss: {resistance}.",
        "Stator iron loss and its density map: experimental.",
        "Efficiency: experimental.",
    ):
        assert output in text, output
    assert f"100 C, {magnets} derating" in text
    for reason in (DQ_FLUX_LINKAGE_STATUS_REASON, DQ_INDUCTANCE_STATUS_REASON, resistance_reason, magnets_reason):
        assert reason in text


def test_a_run_at_the_catalogue_20C_has_no_derating_status() -> None:
    # A 20 °C run records its magnet values but derates nothing, as the Solve page shows.
    result = _stored_result()
    result["solve_metadata"].update(magnet_temperature_record(_magnet_config(20.0)))
    arguments = {"project": RAW, "request": {"resolved_config": RAW}, "result": result, "material": {}, "manifest": {}}

    assert "magnet_temperature" not in _status_rows(build_public_run_csv(**arguments))
    text = _pdf_text(build_public_run_pdf(**arguments))
    assert "20 C, catalogue values" in text
    assert "Magnet temperature derating" not in text

def test_a_run_without_performance_outputs_has_no_status_section() -> None:
    result = _stored_result()
    for key in ("dq_flux_linkage", "winding_resistance", "loss_breakdown", "iron_loss"):
        result["summary"].pop(key)
    arguments = {"project": RAW, "request": {"resolved_config": RAW}, "result": result, "material": {}, "manifest": {}}
    assert _status_rows(build_public_run_csv(**arguments)) == {}
    assert "Status of the performance outputs" not in _pdf_text(build_public_run_pdf(**arguments))


@pytest.mark.parametrize("derated", [True, False])
def test_the_performance_report_lists_every_output_with_its_status(derated: bool) -> None:
    data = performance_data(_map(0.0004, 0.0008), LIMITS, phase_resistance_ohm=0.05, winding_temperature_C=80.0, mechanical_loss_W=0.0)
    context = ReportContext(design_name="IPM", magnet_temperature_derated=derated)

    status = _status_rows(build_performance_csv(data, context))
    expected = {
        "torque_speed": data.envelope.status, "torque_speed_reason": data.envelope.status_reason,
        "efficiency_map": data.efficiency.status, "efficiency_map_reason": data.efficiency.status_reason,
        "dq_flux_linkage": "experimental", "dq_flux_linkage_reason": FLUX_LINKAGE_MAP_STATUS_REASON,
        "phase_resistance": "experimental", "phase_resistance_reason": PHASE_RESISTANCE_UNRECORDED_STATUS_REASON,
    }
    if derated:
        expected.update(magnet_temperature="experimental", magnet_temperature_reason=MAGNET_TEMPERATURE_STATUS_REASON)
    assert status == expected

    text = _pdf_text(build_performance_pdf(data, context))
    for output in (
        "Torque-speed envelope", "Efficiency map", "Map flux linkage, MTPA trajectory and inductances", "Phase resistance and copper loss",
    ):
        assert output in text, output
    assert ("Magnet temperature derating" in text) is derated
    assert f"Experimental: {FLUX_LINKAGE_MAP_STATUS_REASON}" in text
    assert "0.05 ohm at 80 degC, experimental" in text, "a request without the winding's status"


def test_the_performance_report_shows_the_winding_records_status() -> None:
    # The Torque-speed tab sends the status it shows, so the tab, the PDF and the CSV agree (PerformancePanel.tsx).
    data = performance_data(_map(0.0004, 0.0008), LIMITS, phase_resistance_ohm=0.05, winding_temperature_C=80.0, mechanical_loss_W=0.0)
    context = ReportContext(design_name="IPM", phase_resistance=StatedStatus(status="qualified", reason=PHASE_RESISTANCE_STATUS_REASON))

    status = _status_rows(build_performance_csv(data, context))
    assert (status["phase_resistance"], status["phase_resistance_reason"]) == ("qualified", PHASE_RESISTANCE_STATUS_REASON)
    text = _pdf_text(build_performance_pdf(data, context))
    assert "0.05 ohm at 80 degC, qualified" in text
    assert f"Qualified: {PHASE_RESISTANCE_STATUS_REASON}" in text

    derived = ReportContext(phase_resistance=StatedStatus(status="experimental", reason=PHASE_RESISTANCE_DERIVED_WIRE_STATUS_REASON))
    assert _status_rows(build_performance_csv(data, derived))["phase_resistance_reason"] == PHASE_RESISTANCE_DERIVED_WIRE_STATUS_REASON


def test_the_app_mirrors_the_status_reasons() -> None:
    source = Path("frontend/src/public/outputStatus.ts").read_text(encoding="utf-8")
    for name, reason in MIRRORED.items():
        match = re.search(rf"export const {name} = ((?:\s*\+?\s*(?:'[^']*'|\"[^\"]*\"))+);", source)
        assert match, name
        parts = re.findall(r"'([^']*)'|\"([^\"]*)\"", match.group(1))
        assert "".join(single or double for single, double in parts) == reason, name


def test_cogging_is_qualified_for_a_qualified_inner_rotor_design_only(monkeypatch) -> None:
    monkeypatch.setattr(qualification, "evidence_matches_runtime", lambda: True)
    monkeypatch.setattr(qualification, "record_mesher", lambda: "magnetomesh")
    inner = MotorConfig.model_validate(INNER)
    outer = MotorConfig.model_validate(outer_config())
    assert qualification.classify_qualification(outer)["status"] == "qualified"

    assert qualification.cogging_torque_status(inner) == ("qualified", COGGING_TORQUE_QUALIFIED_REASON)
    # Phase E has no outer-rotor cogging case.
    assert qualification.cogging_torque_status(outer) == ("experimental", COGGING_TORQUE_STATUS_REASON)

    stored = {"summary": {"cogging": {"status": "experimental", "status_reason": COGGING_TORQUE_STATUS_REASON}}}
    apply_output_statuses(stored, INNER)
    assert stored["summary"]["cogging"]["status"] == "qualified"
    assert stored["summary"]["cogging"]["status_reason"] == COGGING_TORQUE_QUALIFIED_REASON


@pytest.mark.parametrize("fixture", sorted(Path("benchmarks/cogging-refined-v1/fixtures").glob("*.json")), ids=lambda path: path.stem)
@pytest.mark.parametrize("density", [None, "coarse", "normal", "fine", "very_fine"])
@pytest.mark.parametrize("measured", [True, False], ids=["measured-physics", "qualification-pending"])
def test_distributed_cogging_requires_the_registered_mesh_and_matching_evidence(monkeypatch, fixture, density, measured) -> None:
    # #253: the three Phase E distributed cases passed only in the very-fine cohort.
    monkeypatch.setattr(qualification, "evidence_matches_runtime", lambda: measured)
    monkeypatch.setattr(qualification, "record_mesher", lambda: "magnetomesh")
    config = MotorConfig.model_validate_json(fixture.read_text(encoding="utf-8"))
    if density is None:
        config.solve_params = None
    else:
        config.solve_params.mesh_density = density
    assert qualification.classify_qualification(config)["status"] == ("qualified" if measured else "experimental")
    expected = (
        ("qualified", COGGING_TORQUE_QUALIFIED_REASON)
        if measured and density == "very_fine" else ("experimental", COGGING_TORQUE_STATUS_REASON)
    )
    assert qualification.cogging_torque_status(config) == expected

    stored = {"summary": {"cogging": {"status": "qualified", "status_reason": "Old claim"}}}
    apply_output_statuses(stored, config.model_dump(mode="json"))
    assert stored["summary"]["cogging"] == {"status": expected[0], "status_reason": expected[1]}


@pytest.mark.parametrize("layers", [1, 2])
@pytest.mark.parametrize(("angle", "temperature"), [(0.0, 60.0), (30.0, 100.0), (60.0, 20.0)])
@pytest.mark.parametrize("measured", [True, False], ids=["measured-physics", "qualification-pending"])
def test_outer_rotor_design_rating_does_not_qualify_dq_or_temperature(monkeypatch, layers, angle, temperature, measured) -> None:
    # #254: Phase F measured torque and Back-EMF, without extending the protocol 1.6.0 output gates.
    monkeypatch.setattr(qualification, "evidence_matches_runtime", lambda: measured)
    monkeypatch.setattr(qualification, "record_mesher", lambda: "magnetomesh")
    config = MotorConfig.model_validate(outer_config())
    config.winding.layers = layers
    config.solve_params.current_angle_deg = angle
    config.solve_params.magnet_temperature_C = temperature
    assert qualification.classify_qualification(config)["status"] == ("qualified" if measured else "experimental")
    assert qualification.dq_flux_linkage_status(config) == ("experimental", DQ_FLUX_LINKAGE_STATUS_REASON)
    assert qualification.magnet_temperature_status(config) == ("experimental", MAGNET_TEMPERATURE_STATUS_REASON)

    stored = {
        "summary": {"dq_flux_linkage": {"status": "qualified", "status_reason": "Old claim"}},
        "solve_metadata": {"magnet_temperature_status": "qualified", "magnet_temperature_status_reason": "Old claim"},
    }
    apply_output_statuses(stored, config.model_dump(mode="json"))
    assert stored["summary"]["dq_flux_linkage"] == {"status": "experimental", "status_reason": DQ_FLUX_LINKAGE_STATUS_REASON}
    assert stored["solve_metadata"] == {
        "magnet_temperature_status": "experimental", "magnet_temperature_status_reason": MAGNET_TEMPERATURE_STATUS_REASON,
    }
