"""Public, single-run report exports built only from immutable stored inputs.

This module is intentionally independent from the private application report
surface. Callers provide plain mappings captured by the durable solve workspace;
no solver, geometry, or live application state is read.
"""

from __future__ import annotations

import csv
import io
import json
import math
import shutil
import zipfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image as PILImage
from PIL import ImageDraw
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Flowable,
    HRFlowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from backend import solve_profile
from backend.cogging import COGGING_METHOD_LABELS
from backend.convergence_reporting import accuracy_plan, convergence_report
from backend.export_safety import literal_csv_cell
from backend.local_file_safety import require_contained_path
from backend.magnet_temperature import is_derated_run
from backend.models import LossTable
from backend.models.performance import (
    COGGING_TORQUE_STATUS_REASON,
    DQ_FLUX_LINKAGE_STATUS_REASON,
    DQ_INDUCTANCE_STATUS_REASON,
    MAGNET_TEMPERATURE_STATUS_REASON,
    PHASE_RESISTANCE_UNRECORDED_STATUS_REASON,
)
from backend.qualification import BENCHMARKS_URL, is_about_the_build
from backend.reference_models import reference_model
from backend.report_numbers import format_report_number
from backend.thermal_reporting import RUNNING_LOSS_ROWS, loss_sum_label, running_point_csv_rows, running_point_story, thermal_csv_rows, thermal_story
from backend.winding_connection import TERMINAL_VALUE_UNITS, line_current_per_winding, run_connection, terminal_values

PUBLIC_REPORT_SCHEMA = "coilem.single_run_report.v1"
PUBLIC_REPORT_LIMITATIONS = (
    "Electromagnetic analysis only; temperature prediction is not included.",
    "M350-50A uses an open reference B-H curve. Supplier-specific loss data is not included.",
    "Results describe the stored mesh, operating point, and solver build. Manufacturing tolerances require separate validation.",
)
SIX_STEP_REPORT_LIMITATION = (
    "Ideal six-step is an ideal current excitation only; PWM, switching ripple, "
    "Hall timing, dead time, ESC dynamics, switching loss, and startup behavior are not modeled."
)

_NAVY = colors.HexColor("#0B172A")
_BLUE = colors.HexColor("#2563EB")
_GREEN = colors.HexColor("#059669")
_RED = colors.HexColor("#DC2626")
_SLATE = colors.HexColor("#475569")
_LIGHT = colors.HexColor("#E2EAF4")
# The report's two accents: section headings and key values in a deep blue, rules and markers in amber.
_HEADING = colors.HexColor("#1E40AF")
_ACCENT = colors.HexColor("#D97706")
_BORDER = colors.HexColor("#CBD5E1")
_WHITE = colors.white

# Match the public field viewer's discrete flux-density palette.
_HEAT_COLORS = (
    "#142a61", "#1855a7", "#1b8eb7", "#2ab673",
    "#a7c83a", "#f1c232", "#f58b24", "#dc3d3d",
)
# Records in the summary that get their own CSV section and PDF table (#136, #138, #185).
_SUMMARY_RECORD_SECTIONS = {
    "cogging": "cogging",
    "dq_flux_linkage": "dq",
    "winding_resistance": "winding",
    "sizing": "sizing",
    "loss_breakdown": "losses",
    "iron_loss": "iron_loss",
    "rotor_iron_loss": "rotor_iron_loss",
    "winding_ac_loss": "winding_ac_loss",
    "magnet_reverse_field": "magnet_reverse_field",
}
_RECORD_UNIT_SUFFIXES = (
    ("_kA_per_m", "kA/m"),
    ("_Nm_per_kg", "N m/kg"), ("_kPa", "kPa"), ("_per_K", "1/K"), ("_mm2", "mm2"), ("_mm", "mm"), ("_ohm", "Ohm"), ("_Nm", "N m"),
    ("_rpm", "rpm"), ("_pct", "%"), ("_kg", "kg"), ("_Hz", "Hz"), ("_Wb", "Wb"), ("_W", "W"),
    ("_A", "A"), ("_C", "C"), ("_T", "T"), ("_H", "H"), ("_deg", "deg"),
)
# Copper losses in copper shades, iron losses in steel shades, mechanical in green: palette-checked on white.
# Each bar segment is also named in the legend.
# Iron-loss map on paper: pale steel (little loss) to dark slate (most), one hue, palette-checked on white.
_STEEL_RAMP = ("#9eb8cc", "#7695ad", "#56728a", "#385169", "#203244")
_NOT_MODELLED_FILL = "#eee7d9"
_COIL_SIDE_FILL = "#eceef1"


def _record_unit(name: str) -> str:
    for suffix, unit in _RECORD_UNIT_SUFFIXES:
        if name.endswith(suffix):
            return unit
    return ""


_REGION_COLORS = {
    "stator": ("Stator steel", "#8A9BAD"),
    "rotor": ("Rotor steel", "#4A5568"),
    "winding": ("Windings", "#F0A030"),
    "magnet": ("Magnets", "#E53E3E"),
    "shaft": ("Shaft", "#D6D3D1"),
    "air": ("Air / pockets", "#F1F5F9"),
    "other": ("Other region", "#D6D3D1"),
}

_SUMMARY_UNITS = {
    "avg_torque_Nm": "N m",
    "torque_ripple_pct": "%",
    "back_emf_fundamental_V": "V",
    "back_emf_thd_pct": "%",
    "back_emf_thd_h6_pct": "%",
    "back_emf_thd_h12_pct": "%",
    "back_emf_thd_h24_pct": "%",
    "back_emf_line_thd_h12_pct": "%",
    "back_emf_line_thd_h24_pct": "%",
    # Stored per peak phase ampere (backend/machine_constants.py); the app's Results show it per rms ampere (#153).
    "cogging_torque_Nm": "N m",
    "Kt_Nm_per_A": "N m/A peak",
    "Ke_Vs_per_rad_mech": "V s/rad (phase peak per mech rad/s)",
    "lambda_pm_Wb": "Wb peak",
    "peak_flux_density_teeth_T": "T",
    "peak_flux_density_yoke_T": "T",
    "solve_time_s": "s",
}
_SUMMARY_LABELS = {
    "avg_torque_Nm": "Average torque",
    "torque_ripple_pct": "Torque ripple",
    "back_emf_fundamental_V": "Back EMF fundamental",
    "back_emf_thd_pct": "Back EMF THD headline",
    "back_emf_thd_h6_pct": "Back EMF phase THD H6 (legacy band)",
    "back_emf_thd_h12_pct": "Back EMF phase THD H12",
    "back_emf_thd_h24_pct": "Back EMF phase THD H24",
    "back_emf_line_thd_h12_pct": "Back EMF line AB THD H12",
    "back_emf_line_thd_h24_pct": "Back EMF line AB THD H24",
    "Kt_Nm_per_A": "Torque constant",
    "peak_flux_density_teeth_T": "Peak tooth flux density",
    "peak_flux_density_yoke_T": "Peak yoke flux density",
    "solve_time_s": "Solve time",
}
_SUMMARY_ORDER = tuple(_SUMMARY_LABELS)
# A drawing with teeth and yoke in one part has no tooth value, and its yoke value covers the whole stator.
_WHOLE_STATOR_LABEL = "Peak stator flux density"
_KT_RMS_FIELD, _KT_RMS_UNIT, _KT_LABEL = "Kt_Nm_per_A_rms", "N m/A rms", "Torque constant"
# A delta's leads do not carry its winding current or show a line-to-neutral voltage, so its tiles say
# what each headline is per. They fit one line of a tile: the first page has no room for another (#61).
_DELTA_LABELS = {
    "Kt_Nm_per_A": "Torque constant, per line ampere",
    "back_emf_fundamental_V": "Back EMF fundamental, line to line",
}


def _kt_rms(summary: Mapping[str, Any]) -> float | None:
    """Kt per rms phase ampere, as Results shows it: I_rms = I_peak / sqrt(2), so Kt_rms = sqrt(2) Kt_peak."""

    kt = summary.get("Kt_Nm_per_A")
    if isinstance(kt, bool) or not isinstance(kt, (int, float)) or not math.isfinite(kt):
        return None
    return kt * math.sqrt(2)


def _stored_reference(geometry_reference: Any) -> Any:
    """The published motor a saved run names, or None when this version does not include it: its report still opens."""
    try:
        return reference_model(geometry_reference)
    except ValueError:
        return None


def _current_angle_label(geometry_reference: Any) -> str:
    reference = _stored_reference(geometry_reference)
    return reference.current_angle_label if reference is not None else "Current angle"


def _plain(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        return format(value, ".12g")
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )
    return str(value)


def _flatten(value: Any, *, prefix: str = "") -> Iterable[tuple[str, Any]]:
    if isinstance(value, Mapping):
        for key in sorted(value, key=str):
            child = f"{prefix}.{key}" if prefix else str(key)
            yield from _flatten(value[key], prefix=child)
    elif isinstance(value, (list, tuple)):
        if not value:
            yield prefix, []
        else:
            for index, child_value in enumerate(value):
                yield from _flatten(child_value, prefix=f"{prefix}[{index}]")
    else:
        yield prefix, value


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


# Text width of the identity table's value column: 130 mm less 2.5 mm padding each side.
_IDENTITY_VALUE_WIDTH = 125 * mm


def _run_setup_row(result: Mapping[str, Any]) -> list[tuple[str, Any]]:
    """The saved run setup the run was solved with, as the Results page names it."""

    setup = _mapping(_mapping(result.get("solve_metadata")).get("run_setup"))
    name = setup.get("name")
    if not isinstance(name, str) or not name.strip():
        return []
    name, version = name.strip(), setup.get("version")
    suffix = f" · version {version}" if isinstance(version, int) else ""
    # One line, so the provenance table still fits on the first page: a long
    # name is shortened here and kept in full in the CSV (run_setup.name).
    room = _IDENTITY_VALUE_WIDTH - stringWidth(suffix, "Helvetica", 8.5)
    if stringWidth(name, "Helvetica", 8.5) > room:
        while name and stringWidth(name + "…", "Helvetica", 8.5) > room:
            name = name[:-1]
        name = name.rstrip() + "…"
    return [("Run setup", name + suffix)]


def _qualification_row(manifest: Mapping[str, Any]) -> list[tuple[str, Any]]:
    """The run's qualification status (backend/qualification.py) for the
    report header; runs stored before it was recorded have none."""

    qualification = _mapping(_mapping(manifest.get("provenance")).get("qualification"))
    status = _plain(qualification.get("status"))
    if not status:
        return []
    if is_about_the_build(qualification.get("reason")):
        return [("Benchmarks", BENCHMARKS_URL)]
    return [("Qualification", f"{status.capitalize()}: {_plain(qualification.get('reason'))} ({_plain(qualification.get('basis'))})")]


def _qualification_limitations(manifest: Mapping[str, Any]) -> list[str]:
    qualification = _mapping(_mapping(manifest.get("provenance")).get("qualification"))
    limitations: list[str] = []
    if is_about_the_build(qualification.get("reason")):
        return limitations
    if qualification.get("status") == "experimental":
        limitations.append(f"Experimental combination: {_plain(qualification.get('reason'))}")
    limitations.extend(_plain(caveat) for caveat in _sequence(qualification.get("caveats")))
    return limitations


def _sequence(value: Any) -> Sequence[Any]:
    return value if isinstance(value, (list, tuple)) else ()


def _status_text(status: str, reason: str) -> str:
    return f"{status.capitalize()}: {reason}" if reason else status.capitalize()


def _output_statuses(result: Mapping[str, Any]) -> list[tuple[str, str, str, str]]:
    """(key, output, status, reason) of each 0.5.0 output the run recorded (public issue 143).

    d/q records stored before they carried a status, and derated magnets
    recorded without one, were experimental for the reasons the current records
    give. Winding records stored without one predate the phase-resistance gate,
    so they are experimental too, and say so.
    """

    summary = _mapping(result.get("summary"))
    metadata = _mapping(result.get("solve_metadata"))
    statuses: list[tuple[str, str, str, str]] = []

    def recorded(key: str, output: str, record: Mapping[str, Any], fallback: str, prefix: str = "") -> None:
        status = _plain(record.get(f"{prefix}status"))
        reason = _plain(record.get(f"{prefix}status_reason"))
        statuses.append((key, output, status or "experimental", reason if status else reason or fallback))

    if summary.get("cogging"):
        recorded("cogging_torque", "Cogging torque", _mapping(summary["cogging"]), COGGING_TORQUE_STATUS_REASON)
    analysis = _mapping(result.get("torque_speed_analysis"))
    if analysis:
        if analysis.get("status") == "partial":
            statuses.append(("torque_speed_map", "Torque–speed map", "unavailable", _plain(analysis.get("status_reason"))))
        else:
            recorded("torque_speed_map", "Torque–speed envelope", _mapping(analysis.get("envelope")), "Interpolated from solved map points.")
            recorded("map_efficiency", "Efficiency map", _mapping(analysis.get("efficiency_map")), "Interpolated from solved map points.")
    if summary.get("dq_flux_linkage"):
        dq = _mapping(summary["dq_flux_linkage"])
        recorded("dq_flux_linkage", "d/q flux linkage", dq, DQ_FLUX_LINKAGE_STATUS_REASON)
        # Ld and Lq stay experimental even where the flux linkage is qualified.
        if dq.get("apparent_L_d_H") is not None or dq.get("apparent_L_q_H") is not None:
            recorded("dq_inductance", "Ld, Lq, saliency and characteristic current", dq, DQ_INDUCTANCE_STATUS_REASON, "inductance_")
    if summary.get("winding_resistance"):
        winding = _mapping(summary["winding_resistance"])
        recorded("phase_resistance", "Phase resistance and copper loss", winding, PHASE_RESISTANCE_UNRECORDED_STATUS_REASON)
    iron = _mapping(summary.get("iron_loss"))
    if iron.get("status") in ("qualified", "experimental"):
        statuses.append(("iron_loss", "Stator iron loss and its density map", iron["status"], _plain(iron.get("status_reason"))))
    losses = _mapping(summary.get("loss_breakdown"))
    if losses.get("winding_ac_loss_status") in ("qualified", "experimental"):
        statuses.append(("winding_ac_loss", "Winding AC loss", losses["winding_ac_loss_status"],
                         _plain(losses.get("winding_ac_loss_status_reason"))))
    rotor = _mapping(summary.get("rotor_iron_loss"))
    if rotor.get("status") in ("qualified", "experimental"):
        statuses.append(("rotor_iron_loss", "Rotor iron loss", rotor["status"], _plain(rotor.get("status_reason"))))
    if losses.get("magnet_loss_status") in ("qualified", "experimental"):
        statuses.append(("magnet_loss", "Magnet loss", losses["magnet_loss_status"], _plain(losses.get("magnet_loss_status_reason"))))
    reverse_field = _mapping(summary.get("magnet_reverse_field"))
    if reverse_field.get("status") in ("qualified", "experimental"):
        statuses.append(("magnet_reverse_field", "Magnet reverse field", reverse_field["status"], _plain(reverse_field.get("status_reason"))))
    if losses.get("efficiency_status") in ("qualified", "experimental"):
        statuses.append(("efficiency", "Efficiency", losses["efficiency_status"], _plain(losses.get("efficiency_status_reason"))))
    if is_derated_run(metadata):
        recorded("magnet_temperature", "Magnet temperature derating", metadata, MAGNET_TEMPERATURE_STATUS_REASON, "magnet_temperature_")
    return statuses


def _warnings(result: Mapping[str, Any]) -> tuple[str, ...]:
    raw = result.get("warnings")
    if isinstance(raw, str) and raw.strip():
        return (raw.strip(),)
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        found = tuple(str(item).strip() for item in raw if str(item).strip())
        if found:
            return found
    raw = _mapping(result.get("solve_metadata")).get("warnings")
    if isinstance(raw, str) and raw.strip():
        return (raw.strip(),)
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        return tuple(str(item).strip() for item in raw if str(item).strip())
    return ()


def _pdf_text(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return format_report_number(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_pdf_text(item) for item in value) + "]"
    return _plain(value)


def _safe_paragraph(value: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(_pdf_text(value)), style)


def _metric_value(value: Any, unit: str) -> str:
    text = _pdf_text(value)
    return f"{text} {unit}".strip() if text else "Not recorded"


def build_public_run_csv(
    *,
    project: Mapping[str, Any],
    request: Mapping[str, Any],
    result: Mapping[str, Any],
    material: Mapping[str, Any],
    manifest: Mapping[str, Any],
) -> bytes:
    """Return the canonical, long-form CSV for one stored solve run."""

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(["report_schema", PUBLIC_REPORT_SCHEMA])
    writer.writerow(["section", "field", "unit", "value", "sample_index"])

    def row(
        section: str,
        field: str,
        value: Any,
        unit: str = "",
        sample_index: int | str = "",
    ) -> None:
        writer.writerow([_plain(literal_csv_cell(item)) for item in (section, field, unit, value, sample_index)])

    row("identity", "project_name", manifest.get("project_name"))
    row("identity", "project_slug", manifest.get("project_slug"))
    row("identity", "run_id", manifest.get("run_id"))
    row("identity", "started_at", manifest.get("started_at"))
    row("identity", "completed_at", manifest.get("completed_at"))
    row("identity", "project_schema", project.get("openem_schema_version"))
    row("identity", "request_schema", request.get("schema_version"))

    provenance = _mapping(manifest.get("provenance"))
    about_the_build = is_about_the_build(_mapping(provenance.get("qualification")).get("reason"))
    for field, value in _flatten(provenance):
        if not (about_the_build and field.startswith("qualification.")):
            row("provenance", field, value)
    if about_the_build:
        row("provenance", "benchmarks", BENCHMARKS_URL)
    for field, value in _flatten(_mapping(manifest.get("bindings"))):
        row("binding", field, value)
    for index, record in enumerate(_sequence(material.get("records"))):
        for field, value in _flatten(record):
            row("material", field, value, sample_index=index)

    resolved_config = _mapping(request.get("resolved_config"))
    for field, value in _flatten(resolved_config):
        row("setting", field, value)
    # A preset plan sets its own sweep and does not read the stored step and range above.
    # These rows give the sweep that was solved, from the result's own angles (#348).
    for name, waveform in (("loaded", "torque_waveform"), ("no_load", "back_emf_waveform")):
        angles = [angle for angle in _sequence(_mapping(result.get(waveform)).get("electrical_angle_deg"))
                  if isinstance(angle, (int, float)) and not isinstance(angle, bool)]
        if len(angles) >= 2:
            row("solved_sweep", f"{name}.positions", len(angles))
            row("solved_sweep", f"{name}.step_deg", round(angles[1] - angles[0], 9), "deg electrical")
            row("solved_sweep", f"{name}.range_deg", round(angles[-1] - angles[0], 9), "deg electrical")

    summary = _mapping(result.get("summary"))
    known = set(_SUMMARY_ORDER)
    # The summary is per winding, as solved. For a wye that is also per line ampere; a delta's rows say so.
    per_winding = " winding" if run_connection(result) == "delta" else ""
    for field in (*_SUMMARY_ORDER, *sorted(set(summary) - known)):
        if field in summary and field not in _SUMMARY_RECORD_SECTIONS:
            unit = _SUMMARY_UNITS.get(field, "")
            row("summary", field, summary[field], unit + per_winding if field == "Kt_Nm_per_A" else unit)
            if field == "Kt_Nm_per_A" and _kt_rms(summary) is not None:
                row("summary", _KT_RMS_FIELD, _kt_rms(summary), _KT_RMS_UNIT + per_winding)
    # The same run at the motor's leads, as Results and a datasheet quote it (backend/winding_connection.py).
    for field, value in terminal_values(result).items():
        if value is not None:
            row("terminal", field, value, TERMINAL_VALUE_UNITS[field])
    for field, section in _SUMMARY_RECORD_SECTIONS.items():
        record = _mapping(summary.get(field))
        if field == "dq_flux_linkage":
            # A 0 deg request has no d-axis current: rounding noise is written as 0, as in the PDF (#348).
            current = math.hypot(record.get("i_d_A") or 0.0, record.get("i_q_A") or 0.0) if all(
                isinstance(record.get(key), (int, float)) for key in ("i_d_A", "i_q_A")) else None
            record = {**record, "i_d_A": _without_noise(record.get("i_d_A"), current),
                      "current_angle_deg": _without_noise(record.get("current_angle_deg"), 1.0)}
        for name, value in _flatten(record):
            row(section, name, value, _record_unit(name))
    losses = LossTable.from_summary(dict(summary))
    if losses is not None:
        # A loss without a value has no row above, so it is named here. A blank mechanical loss is the user's own zero.
        for key, _, name in RUNNING_LOSS_ROWS:
            if key in losses.left_out and key != "mechanical":
                row("losses", "left_out", name)
    for key, _output, status, reason in _output_statuses(result):
        row("status", key, status)
        row("status", f"{key}_reason", reason)
    for field, value in _flatten(_mapping(result.get("solve_metadata"))):
        row("solve_metadata", field, value)
    for field, value in _flatten(_mapping(result.get("torque_speed_analysis"))):
        row("torque_speed_analysis", field, value)

    convergence = convergence_report(result)
    row("convergence", "schema_version", convergence["schema_version"])
    row("convergence", "status", convergence["status"])
    row("convergence", "status_label", convergence["status_label"])
    for entry in convergence["summary"]:
        row("convergence", entry["key"], entry["value"])
    for method in convergence["methods"]:
        for entry in (*method["summary"], *method["details"]):
            row("convergence", f"{method['method']}.{entry['key']}", entry["value"])
    for index, warning in enumerate(convergence["warnings"]):
        row("convergence_warning", "message", warning, sample_index=index)
    for index, note in enumerate(convergence["notes"]):
        row("convergence_policy", "note", note, sample_index=index)
    for position in convergence["positions"]:
        section = f"convergence_{position['sweep']}"
        index = position["index"]
        row(section, "recorded", position["record"] is not None, sample_index=index)
        if position["electrical_angle_deg"] is not None:
            row(section, "electrical_angle_deg", position["electrical_angle_deg"], "deg", index)
        for field, value in _flatten(position["record"] or {}):
            row(section, field, value, sample_index=index)
        row(section, "stopping_ratio", position["stopping_ratio"], sample_index=index)
        row(section, "iteration_fraction", position["iteration_fraction"], sample_index=index)
        row(section, "review", position["review"], sample_index=index)

    torque = _mapping(result.get("torque_waveform"))
    torque_angles = _sequence(torque.get("electrical_angle_deg"))
    torque_values = _sequence(torque.get("torque_Nm"))
    for index in range(max(len(torque_angles), len(torque_values))):
        if index < len(torque_angles):
            row("torque_waveform", "electrical_angle_deg", torque_angles[index], "deg", index)
        if index < len(torque_values):
            row("torque_waveform", "torque_Nm", torque_values[index], "N m", index)

    phase_current = _mapping(result.get("phase_current_waveform"))
    phase_current_fields = (
        ("electrical_angle_deg", "deg"),
        ("phase_a_A", "A"),
        ("phase_b_A", "A"),
        ("phase_c_A", "A"),
    )
    current_sample_count = max(
        (len(_sequence(phase_current.get(field))) for field, _unit in phase_current_fields),
        default=0,
    )
    for index in range(current_sample_count):
        for field, unit in phase_current_fields:
            values = _sequence(phase_current.get(field))
            if index < len(values):
                row("phase_current_waveform", field, values[index], unit, index)

    back_emf = _mapping(result.get("back_emf_waveform"))
    back_emf_fields = (
        ("electrical_angle_deg", "deg"),
        ("phase_a_V", "V"),
        ("phase_b_V", "V"),
        ("phase_c_V", "V"),
        ("line_ab_V", "V"),
        ("line_bc_V", "V"),
        ("line_ca_V", "V"),
    )
    sample_count = max(
        (len(_sequence(back_emf.get(field))) for field, _unit in back_emf_fields),
        default=0,
    )
    for index in range(sample_count):
        for field, unit in back_emf_fields:
            values = _sequence(back_emf.get(field))
            if index < len(values):
                row("back_emf_waveform", field, values[index], unit, index)

    cogging = _mapping(result.get("cogging_torque_waveform"))
    cogging_angles = _sequence(cogging.get("electrical_angle_deg"))
    cogging_values = _sequence(cogging.get("torque_Nm"))
    pole_pairs = _pole_pairs(resolved_config)
    for index in range(max(len(cogging_angles), len(cogging_values))):
        if index < len(cogging_angles):
            row("cogging_waveform", "electrical_angle_deg", cogging_angles[index], "deg", index)
            if pole_pairs and isinstance(cogging_angles[index], (int, float)):
                row("cogging_waveform", "mechanical_angle_deg", cogging_angles[index] / pole_pairs, "deg", index)
        if index < len(cogging_values):
            row("cogging_waveform", "torque_Nm", cogging_values[index], "N m", index)

    for index, warning in enumerate(_warnings(result)):
        row("warning", "message", warning, sample_index=index)
    thermal = _mapping(summary.get("thermal"))
    if thermal:
        writer.writerows(thermal_csv_rows(thermal))
    running_point = _mapping(result.get("running_point"))
    if running_point:
        writer.writerows(running_point_csv_rows(running_point))
    thermal_curve = _mapping(result.get("thermal_torque_curve"))
    if thermal_curve:
        writer.writerows(thermal_csv_rows(thermal_curve, "thermal_torque_curve"))
    for index, limitation in enumerate(PUBLIC_REPORT_LIMITATIONS[1:] if thermal else PUBLIC_REPORT_LIMITATIONS):
        row("known_limitation", "message", limitation, sample_index=index)
    limitation_index = len(PUBLIC_REPORT_LIMITATIONS)
    if _mapping(resolved_config.get("solve_params")).get("excitation_mode") == "ideal_six_step_120":
        row(
            "known_limitation",
            "message",
            SIX_STEP_REPORT_LIMITATION,
            sample_index=limitation_index,
        )
        limitation_index += 1
    for index, limitation in enumerate(_qualification_limitations(manifest), start=limitation_index):
        row("known_limitation", "message", limitation, sample_index=index)
    return output.getvalue().encode("utf-8")


def _report_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "ReportTitle",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=24,
            leading=29,
            textColor=_NAVY,
            spaceAfter=4 * mm,
            alignment=TA_LEFT,
        ),
        "subtitle": ParagraphStyle(
            "ReportSubtitle",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=10,
            leading=14,
            textColor=_SLATE,
            spaceAfter=6 * mm,
        ),
        "heading": ParagraphStyle(
            "ReportHeading",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            textColor=_HEADING,
            spaceBefore=0,
            spaceAfter=0,
        ),
        "body": ParagraphStyle(
            "ReportBody",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            textColor=_NAVY,
        ),
        "small": ParagraphStyle(
            "ReportSmall",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=7.2,
            leading=9.5,
            textColor=_SLATE,
        ),
        "metric_label": ParagraphStyle(
            "MetricLabel",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=7,
            leading=9,
            textColor=_SLATE,
        ),
        "metric_value": ParagraphStyle(
            "MetricValue",
            parent=base["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=_HEADING,
        ),
        "group": ParagraphStyle(
            "SettingsGroup",
            parent=base["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            textColor=_NAVY,
            spaceBefore=2.5 * mm,
            spaceAfter=1.2 * mm,
        ),
    }


def _section(title: str, styles: Mapping[str, ParagraphStyle]) -> Table:
    """A section heading: an amber marker, the title, and a rule under both."""
    heading = Table([["", Paragraph(escape(title), styles["heading"])]], colWidths=[1.6 * mm, 178.4 * mm], hAlign="LEFT")
    heading.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), _ACCENT),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, _HEADING),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (0, 0), (0, 0), 0),
        ("LEFTPADDING", (1, 0), (1, 0), 2 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 0.8 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2 * mm),
    ]))
    heading.spaceBefore, heading.spaceAfter = 4 * mm, 2 * mm
    return heading


_THERMAL_REGION_NODE = {"winding": "winding", "magnet": "magnets", "rotor": "rotor", "shaft": "rotor"}


def _thermal_heatmap_figure(plot: Mapping[str, Any], project: Mapping[str, Any], thermal: Mapping[str, Any]) -> _MotorMeshFigure | None:
    """The motor's cross-section with each part in the colour of its estimated temperature.

    One colour per part, as the app's Thermal tab draws it: the estimate is a
    temperature per part, not a field. The stator is split into teeth and yoke
    at the yoke's radius. Parts outside this section (end winding, housing or
    mount, bearings) are in the table that follows.
    """
    mesh = _saved_motor_mesh(plot)
    nodes_C = {name: _mapping(node).get("temperature_C") for name, node in _mapping(thermal.get("nodes")).items()}
    nodes_C = {name: float(value) for name, value in nodes_C.items()
               if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)}
    if mesh is None or not nodes_C:
        return None
    nodes, triangles, groups = mesh
    stator = _mapping(project.get("stator"))
    try:
        outer_r, inner_r, yoke = float(stator["OD_mm"]) / 2, float(stator["ID_mm"]) / 2, float(stator["yoke_thickness_mm"])
    except (KeyError, TypeError, ValueError):
        return None
    outer_rotor = project.get("rotor_layout") == "outer"
    raw_regions = [str(region) for region in _sequence(plot.get("regions"))]

    def part(index: int) -> str | None:
        group = groups[index]
        if group == "stator":
            a, b, c = (nodes[i] for i in triangles[index])
            radius = math.hypot((a[0] + b[0] + c[0]) / 3, (a[1] + b[1] + c[1]) / 3)
            in_yoke = radius < inner_r + yoke if outer_rotor else radius > outer_r - yoke
            return "yoke" if in_yoke else "teeth"
        if group == "air":
            return "airgap" if raw_regions[index] == "airgap" else None
        return _THERMAL_REGION_NODE.get(group)

    parts = [part(index) for index in range(len(triangles))]
    shown = sorted({nodes_C[name] for name in parts if name in nodes_C})
    if not shown:
        return None
    ambient = _mapping(thermal.get("inputs")).get("ambient_C")
    low = float(ambient) if isinstance(ambient, (int, float)) and not isinstance(ambient, bool) and ambient < shown[0] else shown[0]
    high = max(nodes_C.values())
    used = {index for triangle in triangles for index in triangle}
    min_x, max_x = min(nodes[i][0] for i in used), max(nodes[i][0] for i in used)
    min_y, max_y = min(nodes[i][1] for i in used), max(nodes[i][1] for i in used)
    span = max(max_x - min_x, max_y - min_y)
    if span <= 0:
        return None
    size = 1200
    scale = size * 0.94 / span
    center_x, center_y = (min_x + max_x) / 2, (min_y + max_y) / 2
    pixels = [(size / 2 + (x - center_x) * scale, size / 2 - (y - center_y) * scale) for x, y in nodes]
    image = PILImage.new("RGB", (size, size), "white")
    draw = ImageDraw.Draw(image)
    edges: dict[tuple[int, int], list[str | None]] = {}
    for triangle, name in zip(triangles, parts):
        if name in nodes_C:
            bucket = min(7, int((nodes_C[name] - low) / (high - low) * 8)) if high > low else 7
            draw.polygon([pixels[i] for i in triangle], fill=_HEAT_COLORS[bucket])
        for a, b in ((triangle[0], triangle[1]), (triangle[1], triangle[2]), (triangle[2], triangle[0])):
            edges.setdefault((min(a, b), max(a, b)), []).append(name)
    for (a, b), adjacent in edges.items():
        if len(adjacent) == 1 or len(set(adjacent)) > 1:
            draw.line([pixels[a], pixels[b]], fill="#334155", width=2)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return _MotorMeshFigure(
        buffer.getvalue(), field_range=(low, high), legend_title="Part temperature (C)",
        legend_note="One colour per part,\nnot a temperature field",
        value_format=lambda value: format_report_number(value, decimal_places=1),
    )


def _build_rows(build: Mapping[str, Any]) -> list[tuple[str, Any]]:
    """Installed-package identity; runs from a source checkout have none."""

    if build.get("installation") != "package":
        return []
    return [
        ("Magneto2D build", f"{build.get('magneto2d_version')} for {build.get('magneto2d_target')}"),
        ("Magneto2D binary SHA-256", build.get("magneto2d_sha256")),
        ("UI bundle SHA-256", build.get("ui_bundle_sha256")),
    ]


def _key_value_table(
    rows: Sequence[tuple[str, Any]],
    styles: Mapping[str, ParagraphStyle],
    *,
    widths: tuple[float, float] = (50 * mm, 130 * mm),
) -> Table:
    data = [[_safe_paragraph(label, styles["small"]), _safe_paragraph(value, styles["body"])] for label, value in rows]
    table = Table(data, colWidths=list(widths), hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), _LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.4, _BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2.5 * mm),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2.5 * mm),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5 * mm),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5 * mm),
            ]
        )
    )
    return table


# The PDF lists the settings that define the run's design (#52). The CSV
# ``setting`` rows and request.json keep every stored value.
_SETTING_UNIT_SUFFIXES = (
    ("_mm", "mm"),
    ("_deg", "deg"),
    ("_rpm", "rpm"),
    ("_A", "A"),
    ("_V", "V"),
    ("_C", "degC"),
)
_SETTING_LABELS = {
    "OD_mm": "Outer diameter",
    "ID_mm": "Inner diameter",
    "magnet_embrace": "Magnet coverage",
    "ipm_topology": "IPM rotor type",
    "current_amplitude_A": "Requested phase current",
    "motor_input_dc_bus_V": "DC bus voltage",
    "linear_steel_mu_rel": "Linear steel relative permeability",
    "mesher": "Mesher",
    "mesh_build": "Mesh build",
    "symmetry": "Solved region",
    "back_emf": "Back EMF",
    "thd_analysis": "THD analysis",
}
_STATOR_SETTINGS = (
    "OD_mm",
    "ID_mm",
    "slot_count",
    "stack_length_mm",
    "slot_shape", "slot_shape_status", "slot_width_mm", "slot_bottom_radius_mm",
    "slot_opening_mm",
    "tooth_width_mm",
    "yoke_thickness_mm",
    "tooth_shoe_enabled",
    "tooth_shoe_height_mm",
    "tooth_shoe_overhang_mm",
)
_TOOTH_SHOE_SETTINGS = frozenset({"tooth_shoe_height_mm", "tooth_shoe_overhang_mm"})
_ROTOR_SETTINGS = ("pole_count", "OD_mm", "ID_mm", "magnet_shape", "magnet_seat", "magnet_mounting", "magnetization",
                   "magnet_thickness_mm",
                   "magnet_edge_thickness_mm", "magnet_width_mm", "magnet_embrace")
# Pocket settings each IPM rotor type builds its geometry from (backend/geometry_drawer.py).
_IPM_ROTOR_SETTINGS = {
    "flat_buried": (
        "flat_buried_magnet_shape",
        "bridge_thickness_mm",
        "side_bridge_thickness_mm",
        "pocket_clearance_mm",
        "magnet_angle_deg",
    ),
    "v_shape": (
        "v_angle_deg",
        "v_depth_mm",
        "inner_web_thickness_mm",
        "outer_bridge_thickness_mm",
        "pocket_clearance_mm",
        "magnet_angle_deg",
    ),
    "pyleecan_holem50": (
        *(f"holem50_w{index}_mm" for index in range(5)),
        *(f"holem50_h{index}_mm" for index in range(5)),
        "magnet_angle_deg",
    ),
}
_ROTOR_TYPE_SETTINGS = frozenset(
    {"ipm_topology", *(name for names in _IPM_ROTOR_SETTINGS.values() for name in names)}
)
_WINDING_SETTINGS = ("type", "connection", "layers", "turns_per_coil", "parallel_paths", "coil_span")
_MATERIAL_SETTINGS = ("stator_steel", "rotor_steel", "magnet_grade", "conductor")
_OPERATING_POINT_SETTINGS = (
    "excitation_mode",
    "current_amplitude_A",
    "current_angle_deg",
    "commutation_advance_deg",
    "phase_connection",
    "rated_speed_rpm",
    "magnet_temperature_C",
    "motor_input_dc_bus_V",
)
_SINUSOIDAL_ONLY_SETTINGS = frozenset({"current_angle_deg"})
_SIX_STEP_ONLY_SETTINGS = frozenset({"commutation_advance_deg", "phase_connection"})
_SOLVE_PLAN_SETTINGS = (
    "solve_quality",
    "rotor_step_deg",
    "rotor_sweep_range_deg",
    "mesh_density",
    "mesher",
    "mesh_source",
    "corner_refinement",
    "mesh_build",
    "symmetry",
    "slot_sidewall_refinement",
    "rotor_rotation_model",
    "torque_method",
    "nonlinear_solver",
    "max_nonlinear_iterations",
    "linear_solver_preconditioner",
    "linear_steel_mu_rel",
    "field_composition_source",
)
# The plans that read these stored values (SolveParams.effective_step_deg and
# effective_native_loaded_sweep_range_deg). Every preset sets its own step;
# Preview caps the stored sweep range at 60 deg, so it uses that range too.
_PLANS_USING_SETTING = {
    "rotor_step_deg": frozenset({"custom"}),
    "rotor_sweep_range_deg": frozenset({"custom", "quick"}),
}
# Execution settings that do not change the solved numbers.
_RUNTIME_ONLY_SETTINGS = frozenset({"magneto2d_workers", "stream_noload_field_lines"})


def _platform_text(value: Any) -> str:
    if isinstance(value, Mapping):
        return ", ".join(f"{key}: {item}" for key, item in value.items())
    return _plain(value)


def _setting_is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float):
        return not math.isfinite(value)
    return isinstance(value, (str, list, tuple, Mapping)) and len(value) == 0


def _setting_entry(name: str, value: Any) -> tuple[str, str]:
    label = _SETTING_LABELS.get(name)
    unit = ""
    base = name
    for suffix, suffix_unit in _SETTING_UNIT_SUFFIXES:
        if name.endswith(suffix):
            base, unit = name[: -len(suffix)], suffix_unit
            break
    if label is None:
        if base.startswith("holem50_"):
            label = f"HoleM50 {base.removeprefix('holem50_').upper()}"
        else:
            words = base.replace("_", " ")
            label = words[:1].upper() + words[1:]
    if isinstance(value, bool):
        value = "Yes" if value else "No"
    elif name == "magnet_embrace" and isinstance(value, (int, float)):
        value, unit = f"{value * 100:.1f}", "% (saved input)"
    else:
        display_names = {
            "solve_quality": {"quick": "Preview", "standard": "Standard", "fine": "High accuracy", "custom": "Custom"},
            # The names Solve gives the mesh densities.
            "mesh_density": {"coarse": "Coarse", "normal": "Medium", "fine": "Fine", "very_fine": "Very fine"},
            "torque_method": {"weighted_stress": "Weighted stress"},
            "rotor_rotation_model": {"remesh_per_step": "Remesh each position", "fixed_mesh": "Fixed mesh"},
            "ipm_topology": {"flat_buried": "Flat buried", "v_shape": "V-shape"},
            "magnet_mounting": {"inset": "Inset (rotor steel between magnets)"},
            "magnetization": {"radial": "Radial (along the rotor radius)"},
        }
        value = display_names.get(name, {}).get(str(value), value)
    return label, f"{_pdf_text(value)} {unit}".strip()


def _setting_group(
    section: Mapping[str, Any],
    order: Sequence[str],
    *,
    omit: Iterable[str] = (),
    others: bool = True,
) -> list[tuple[str, str]]:
    """Entries for the settings in ``order``, then, with ``others``, the rest.

    Settings this report does not know yet are kept, so a new field is never
    hidden. Nested mappings stay in the CSV and request.json.
    """

    omitted = set(omit)
    names = [name for name in order if name in section]
    if others:
        names += sorted(name for name in section if name not in order)
    entries = []
    for name in names:
        value = section[name]
        if name in omitted or _setting_is_empty(value) or isinstance(value, Mapping):
            continue
        if name == "current_amplitude_A":
            label, text = _setting_entry(name, value)
            convention = section.get("current_amplitude_convention")
            entries.append((label, f"{text} {_plain(convention)}".strip()))
            continue
        entries.append(_setting_entry(name, value))
    return entries


def _has_separate_teeth(summary: Mapping[str, Any]) -> bool:
    """Whether the run's drawing had teeth of their own. Runs solved before 0.6.2 stored 0 when it had none."""

    teeth, yoke = summary.get("peak_flux_density_teeth_T"), summary.get("peak_flux_density_yoke_T")
    return bool(teeth) or not yoke


def _design_setting_groups(
    config: Mapping[str, Any], result: Mapping[str, Any] | None = None
) -> list[tuple[str, list[tuple[str, str]]]]:
    """The resolved settings that apply to this run's topology, by section.

    Settings of other rotor types or the other excitation, settings the solve
    plan and mesher do not use, empty values and runtime-only switches are left
    out. ``result`` gives the accuracy plan the name the rest of the report uses.
    """

    stator = _mapping(config.get("stator"))
    rotor = _mapping(config.get("rotor"))
    solve_params = _mapping(config.get("solve_params"))

    stator_omit = set() if stator.get("tooth_shoe_enabled") else set(_TOOTH_SHOE_SETTINGS)
    if stator.get("slot_shape") in {"constant_width_tooth", "parallel_slot", "round_bottom"}:
        from backend.geometry_shapes import SHAPES

        stator = dict(stator)
        stator["slot_shape_status"] = SHAPES[stator["slot_shape"]].status
        if stator["slot_shape"] == "round_bottom" and stator.get("slot_bottom_radius_mm") is None:
            stator["slot_bottom_radius_mm"] = "Full round"
    rotor_order: list[str] = list(_ROTOR_SETTINGS)
    if rotor.get("magnet_shape") in {"bread_loaf", "rectangular"}:
        from backend.geometry_shapes import SHAPES

        rotor = dict(rotor)
        rotor["magnet_seat"] = rotor.get("magnet_seat") or ("round" if config.get("rotor_layout") == "outer" else "flat")
        rotor["magnet_shape_status"] = SHAPES[rotor["magnet_shape"]].status
        rotor_order.insert(rotor_order.index("magnet_shape")+1, "magnet_shape_status")
    if rotor.get("magnet_mounting") == "inset":
        from backend.geometry_shapes import SHAPES

        rotor = dict(rotor)
        rotor["magnet_mounting_status"] = SHAPES["inset_arc"].status
        rotor_order.insert(rotor_order.index("magnet_mounting")+1, "magnet_mounting_status")
    if rotor.get("magnetization") == "radial":
        rotor = dict(rotor)
        rotor["magnetization_status"] = "experimental"
        rotor_order.insert(rotor_order.index("magnetization")+1, "magnetization_status")
    rotor_type = rotor.get("ipm_topology")
    if config.get("topology") == "IPM":
        rotor_order.append("ipm_topology")
        rotor_order.extend(_IPM_ROTOR_SETTINGS.get(str(rotor_type), sorted(_ROTOR_TYPE_SETTINGS - {"ipm_topology"})))
    rotor_omit = _ROTOR_TYPE_SETTINGS - set(rotor_order)
    six_step = solve_params.get("excitation_mode") == "ideal_six_step_120"
    excitation_omit = _SINUSOIDAL_ONLY_SETTINGS if six_step else _SIX_STEP_ONLY_SETTINGS
    plan = solve_params.get("solve_quality")
    plan_omit = {name for name, plans in _PLANS_USING_SETTING.items() if plan not in plans}
    mesher = _mapping((result or {}).get("solve_metadata")).get("mesher") or solve_params.get("mesher")
    if mesher == "magnetomesh":
        plan_omit.add("mesh_build")
    plan_name = accuracy_plan(result, plan) if result is not None else None
    materials = _mapping(config.get("materials"))
    custom_steels = _mapping(materials.get("custom_steels"))

    groups = [
        ("Stator", _setting_group(stator, _STATOR_SETTINGS, omit=stator_omit)),
        ("Rotor", _setting_group(rotor, rotor_order, omit=rotor_omit)),
        ("Winding", _setting_group(_mapping(config.get("winding")), _WINDING_SETTINGS)),
        (
            "Materials",
            _setting_group(materials, _MATERIAL_SETTINGS)
            + ([("Custom steels", ", ".join(sorted(map(str, custom_steels))))] if custom_steels else []),
        ),
        (
            "Operating point",
            _setting_group(solve_params, _OPERATING_POINT_SETTINGS, omit=excitation_omit, others=False),
        ),
        (
            "Solve plan",
            _setting_group(
                solve_params,
                _SOLVE_PLAN_SETTINGS,
                omit={*_OPERATING_POINT_SETTINGS, *_RUNTIME_ONLY_SETTINGS, *plan_omit, "current_amplitude_convention"},
            ),
        ),
        ("Analyses", _setting_group(_mapping(config.get("solve_options")), ())),
    ]
    if plan_name is not None:
        plan_label = _setting_entry("solve_quality", plan)[0]
        groups = [
            (title, [(label, plan_name if title == "Solve plan" and label == plan_label else value) for label, value in entries])
            for title, entries in groups
        ]
    reference = _stored_reference(config.get("geometry_reference"))
    if reference is not None and reference.report_settings is not None:
        groups.insert(0, ("Published software reference", reference.report_settings(config, solve_params)))
    return [(title, entries) for title, entries in groups if entries]


def _settings_grid(
    entries: Sequence[tuple[str, Any]],
    styles: Mapping[str, ParagraphStyle],
    *,
    columns: int = 3,
    cell_widths: tuple[float, float] = (27 * mm, 33 * mm),
) -> Table:
    data = []
    for offset in range(0, len(entries), columns):
        row: list[Any] = []
        for label, value in entries[offset : offset + columns]:
            row.extend([_safe_paragraph(label, styles["small"]), _safe_paragraph(value, styles["body"])])
        row.extend([""] * (2 * columns - len(row)))
        data.append(row)
    table = Table(data, colWidths=list(cell_widths) * columns, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                *(("BACKGROUND", (column, 0), (column, -1), _LIGHT) for column in range(0, 2 * columns, 2)),
                ("BOX", (0, 0), (-1, -1), 0.4, _BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2 * mm),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2 * mm),
                ("TOPPADDING", (0, 0), (-1, -1), 1.2 * mm),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2 * mm),
            ]
        )
    )
    return table


def _torque_ripple_metric(result: Mapping[str, Any]) -> tuple[str, str, str | None]:
    """Present the cogging swing when normalizing by mean torque is meaningless."""
    summary = _mapping(result.get("summary"))
    samples = _mapping(result.get("torque_waveform")).get("torque_Nm") or []
    finite = [float(value) for value in samples if isinstance(value, (int, float)) and math.isfinite(value)]
    swing = max(finite) - min(finite) if len(finite) >= 2 else None
    current = _mapping(result.get("solve_metadata")).get("current_amplitude_A")
    no_current = isinstance(current, (int, float)) and abs(current) <= _OPEN_CIRCUIT_CURRENT_A
    mean = summary.get("avg_torque_Nm")
    near_zero = swing is not None and swing > 0 and isinstance(mean, (int, float)) and abs(mean) < 0.01 * swing
    cogging = _mapping(summary.get("cogging"))
    if no_current and isinstance(cogging.get("peak_to_peak_Nm"), (int, float)):
        # The cogging sweep's own number, so the report never shows two (#185).
        note = (
            f"From the cogging sweep: one cogging period at {_plain(cogging.get('positions_per_period'))} positions, "
            "under Cogging torque."
        )
        return "Cogging torque p-p", _metric_value(cogging["peak_to_peak_Nm"], "N m"), note
    if no_current or near_zero:
        label = "Cogging torque p-p" if no_current else "Torque p-p"
        note = "Ripple percentage is unavailable at zero current or near-zero mean torque; the peak-to-peak swing is shown."
        if no_current:
            note += " These positions are not sized to the cogging period; solve with Cogging torque on for a cogging sweep."
        return label, _metric_value(swing, "N m"), note
    return "Torque ripple", _metric_value(summary.get("torque_ripple_pct"), "%"), None


def _metric_table(
    summary: Mapping[str, Any],
    styles: Mapping[str, ParagraphStyle],
    *,
    result: Mapping[str, Any] | None = None,
) -> Table:
    # One tile per metric, its label over its value, four to a row.
    cells: list[list[Any]] = []
    metrics = [field for field in _SUMMARY_ORDER if field in summary]
    metadata = _mapping((result or {}).get("solve_metadata"))
    connection = run_connection(result or {})
    if metadata.get("torque_sweep_computed") is False:
        metrics = [field for field in metrics if field not in {"avg_torque_Nm", "torque_ripple_pct", "Kt_Nm_per_A"}]
    if metadata.get("back_emf_computed") is False:
        metrics = [field for field in metrics if not field.startswith("back_emf_") and field not in {"Ke_Vs_per_rad_mech", "lambda_pm_Wb"}]
    labels = dict(_SUMMARY_LABELS)
    if not _has_separate_teeth(summary):
        metrics = [field for field in metrics if field != "peak_flux_density_teeth_T"]
        labels["peak_flux_density_yoke_T"] = _WHOLE_STATOR_LABEL
    for offset in range(0, len(metrics), 4):
        tiles: list[Any] = []
        for field in metrics[offset : offset + 4]:
            value = _metric_value(summary[field], _SUMMARY_UNITS[field])
            if field == "torque_ripple_pct" and result is not None:
                label, ripple_value, note = _torque_ripple_metric(result)
                tiles.append([
                    _safe_paragraph(label, styles["metric_label"]),
                    _safe_paragraph(ripple_value, styles["metric_value"]),
                    *([_safe_paragraph(note, styles["metric_label"])] if note else []),
                ])
            elif field == "Kt_Nm_per_A" and _kt_rms(summary) is not None:
                # Per rms ampere first, as Results shows it, over the stored per-peak value (#153).
                # Results quotes a delta per rms line ampere, which is √3 times the winding's.
                delta = connection == "delta"
                shown = _kt_rms(summary) / line_current_per_winding(connection)
                tiles.append([
                    _safe_paragraph(_DELTA_LABELS[field] if delta else _KT_LABEL, styles["metric_label"]),
                    _safe_paragraph(_metric_value(shown, _KT_RMS_UNIT), styles["metric_value"]),
                    _safe_paragraph(f"{value} winding" if delta else value, styles["metric_label"]),
                ])
            elif field == "back_emf_fundamental_V" and connection == "delta":
                # One winding's rms fundamental, which is what a delta shows between two leads.
                tiles.append([
                    _safe_paragraph(_DELTA_LABELS[field], styles["metric_label"]),
                    _safe_paragraph(value, styles["metric_value"]),
                ])
            else:
                tiles.append([
                    _safe_paragraph(labels[field], styles["metric_label"]),
                    _safe_paragraph(value, styles["metric_value"]),
                ])
        while len(tiles) < 4:
            tiles.append("")
        cells.append(tiles)
    table = Table(cells or [["No primary metrics recorded"]], colWidths=[45 * mm] * 4, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.5, _BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm),
                ("TOPPADDING", (0, 0), (-1, -1), 2 * mm),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2 * mm),
            ]
        )
    )
    return table


def _numeric_points(x_values: Any, y_values: Any) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for x_value, y_value in zip(_sequence(x_values), _sequence(y_values)):
        try:
            x = float(x_value)
            y = float(y_value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(x) and math.isfinite(y):
            points.append((x, y))
    return points


# Same steps as the app's charts (frontend/src/public/chartAxis.ts).
_ELECTRICAL_ANGLE_TICK_STEPS_DEG = (1, 2, 2.5, 3.75, 5, 7.5, 10, 15, 22.5, 30, 45, 60, 90, 180)


def _electrical_angle_ticks(min_deg: float, max_deg: float, max_intervals: int = 8) -> list[float]:
    """Multiples of the smallest step leaving at most ``max_intervals`` intervals."""

    span = max_deg - min_deg
    if not math.isfinite(span) or span <= 0:
        return [min_deg] if math.isfinite(min_deg) else []
    step = next(
        (candidate for candidate in _ELECTRICAL_ANGLE_TICK_STEPS_DEG if span / candidate <= max_intervals + 1e-9),
        span / max_intervals,
    )
    ticks = []
    index = math.ceil(min_deg / step - 1e-9)
    while index * step <= max_deg + 1e-9:
        ticks.append(round(index * step, 6))
        index += 1
    return ticks


def _angle_axis_end(angles: Sequence[float]) -> float:
    """360 for a full cycle sampled from 0, as the app's charts show it; else the last angle."""

    ordered = sorted(set(angles))
    if len(ordered) < 2:
        return ordered[-1] if ordered else 0.0
    step = ordered[-1] - ordered[-2]
    tolerance = max(abs(step) * 0.05, 0.01)
    if abs(ordered[0]) <= tolerance and abs(ordered[-1] + step - 360) <= tolerance:
        return 360.0
    return ordered[-1]


def _line_plot(
    *,
    title: str,
    x_label: str,
    y_label: str,
    series: Sequence[tuple[str, Sequence[tuple[float, float]], colors.Color]],
) -> Drawing | None:
    valid = [(name, points, color) for name, points, color in series if points]
    if not valid:
        return None
    drawing = Drawing(180 * mm, 66 * mm)
    drawing.add(String(0, 61 * mm, title, fontName="Helvetica-Bold", fontSize=9, fillColor=_NAVY))
    plot = LinePlot()
    plot.x = 16 * mm
    plot.y = 11 * mm
    plot.width = 155 * mm
    plot.height = 43 * mm
    plot.data = [points for _name, points, _color in valid]
    plot.joinedLines = 1
    plot.strokeColor = _BORDER
    angles = [point[0] for _n, points, _c in valid for point in points]
    plot.xValueAxis.valueMin = min(angles)
    plot.xValueAxis.valueMax = max(max(angles), _angle_axis_end(angles))
    plot.xValueAxis.valueSteps = _electrical_angle_ticks(plot.xValueAxis.valueMin, plot.xValueAxis.valueMax)
    plot.xValueAxis.labelTextFormat = format_report_number
    plot.yValueAxis.labelTextFormat = format_report_number
    y_values = [point[1] for _n, points, _c in valid for point in points]
    y_min, y_max = min(y_values), max(y_values)
    if math.isclose(y_min, y_max):
        margin = max(abs(y_min) * 0.05, 1.0)
        y_min -= margin
        y_max += margin
    plot.yValueAxis.valueMin = y_min
    plot.yValueAxis.valueMax = y_max
    plot.xValueAxis.labels.fontName = "Helvetica"
    plot.xValueAxis.labels.fontSize = 6
    plot.yValueAxis.labels.fontName = "Helvetica"
    plot.yValueAxis.labels.fontSize = 6
    plot.xValueAxis.strokeColor = _SLATE
    plot.yValueAxis.strokeColor = _SLATE
    for index, (_name, _points, color) in enumerate(valid):
        plot.lines[index].strokeColor = color
        plot.lines[index].strokeWidth = 1.4
    drawing.add(plot)
    drawing.add(String(88 * mm, 2 * mm, x_label, fontName="Helvetica", fontSize=6.5, fillColor=_SLATE, textAnchor="middle"))
    drawing.add(String(1 * mm, 33 * mm, y_label, fontName="Helvetica", fontSize=6.5, fillColor=_SLATE))
    legend_x = 18 * mm
    for name, _points, color in valid:
        drawing.add(String(legend_x, 57.5 * mm, name, fontName="Helvetica", fontSize=6.5, fillColor=color))
        legend_x += stringWidth(name, "Helvetica", 6.5) + 8 * mm
    return drawing


class _InvariantCanvas(canvas.Canvas):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs["invariant"] = 1
        super().__init__(*args, **kwargs)


def _region_group(region: str) -> str:
    if region in {"magnet_pocket_air", "airgap", "air", "exterior_air", "flux_barrier"}:
        return "air"
    if region == "shaft":
        return "shaft"
    if region.startswith("stator"):
        return "stator"
    if region.startswith("rotor"):
        return "rotor"
    if region.startswith("slot") or region == "winding":
        return "winding"
    if region.startswith("magnet"):
        return "magnet"
    return "other"


def _saved_motor_mesh(plot: Mapping[str, Any]) -> tuple[
    list[tuple[float, float]], list[tuple[int, int, int]], list[str],
] | None:
    """Reject incomplete meshes rather than presenting a partial motor."""
    raw_nodes = _sequence(plot.get("nodes_mm"))
    raw_triangles = _sequence(plot.get("triangles"))
    raw_regions = _sequence(plot.get("regions"))
    if not raw_nodes or not raw_triangles or len(raw_triangles) != len(raw_regions):
        return None
    nodes: list[tuple[float, float]] = []
    for raw in raw_nodes:
        point = _sequence(raw)
        if len(point) != 2:
            return None
        try:
            x, y = float(point[0]), float(point[1])
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(x) or not math.isfinite(y):
            return None
        nodes.append((x, y))
    triangles: list[tuple[int, int, int]] = []
    for raw in raw_triangles:
        indices = _sequence(raw)
        if len(indices) != 3 or any(
            not isinstance(index, int) or isinstance(index, bool)
            or index < 0 or index >= len(nodes) for index in indices
        ) or len(set(indices)) != 3:
            return None
        triangles.append((indices[0], indices[1], indices[2]))
    return nodes, triangles, [_region_group(str(region)) for region in raw_regions]


class _MotorMeshFigure(Flowable):
    """A sharp stored-mesh raster with a searchable PDF legend."""

    def __init__(
        self, png: bytes, *, groups: Sequence[str] = (),
        field_range: tuple[float, float] | None = None,
        legend_title: str = "Flux density |B| (T)",
        legend_note: str | None = None,
        value_format: Callable[[float], str] = format_report_number,
        legend_colors: Sequence[str] = _HEAT_COLORS,
    ) -> None:
        super().__init__()
        self.width = 180 * mm
        self.height = 103 * mm
        self.png = png
        self.groups = groups
        self.field_range = field_range
        self.legend_title = legend_title
        self.legend_note = legend_note
        self.value_format = value_format
        self.legend_colors = tuple(legend_colors)

    def draw(self) -> None:
        pdf = self.canv
        pdf.drawImage(ImageReader(io.BytesIO(self.png)), 17 * mm, 2 * mm,
                      width=100 * mm, height=100 * mm)
        pdf.setFont("Helvetica", 8)
        if self.field_range is not None:
            low, high = self.field_range
            pdf.setFillColor(_NAVY)
            pdf.drawString(132 * mm, 92 * mm, self.legend_title)
            step = 72 / len(self.legend_colors)
            for index, color in enumerate(self.legend_colors):
                pdf.setFillColor(colors.HexColor(color))
                pdf.rect(133 * mm, (13 + index * step) * mm, 6 * mm, step * mm,
                         fill=1, stroke=0)
            pdf.setFillColor(_SLATE)
            for fraction in (0.0, 0.5, 1.0):
                value = low + fraction * (high - low)
                # A minimum that is a sliver of the range is 0 on this scale, not 1.2e-5 (#348).
                pdf.drawString(143 * mm, (13 + fraction * 72) * mm - 2,
                               self.value_format(0.0 if abs(value) < 1e-3 * abs(high - low) else value))
            if self.legend_note:
                pdf.setFont("Helvetica", 7)
                for line_index, line in enumerate(self.legend_note.split("\n")):
                    pdf.drawString(132 * mm, (6 - 3.2 * line_index) * mm, line)
        else:
            pdf.setFillColor(_NAVY)
            pdf.drawString(132 * mm, 92 * mm, "Material regions")
            for index, group in enumerate(self.groups):
                label, color = _REGION_COLORS[group]
                y = (80 - index * 11) * mm
                pdf.setFillColor(colors.HexColor(color))
                pdf.setStrokeColor(_BORDER)
                pdf.rect(133 * mm, y, 5 * mm, 5 * mm, fill=1, stroke=1)
                pdf.setFillColor(_SLATE)
                pdf.drawString(141 * mm, y + 3, label)


def _motor_mesh_figures(
    plot: Mapping[str, Any],
) -> tuple[_MotorMeshFigure | None, _MotorMeshFigure | None]:
    mesh = _saved_motor_mesh(plot)
    if mesh is None:
        return None, None
    nodes, triangles, groups = mesh
    used = {index for triangle in triangles for index in triangle}
    min_x, max_x = min(nodes[i][0] for i in used), max(nodes[i][0] for i in used)
    min_y, max_y = min(nodes[i][1] for i in used), max(nodes[i][1] for i in used)
    span = max(max_x - min_x, max_y - min_y)
    if span <= 0:
        return None, None
    size = 1200
    scale = size * 0.94 / span
    center_x, center_y = (min_x + max_x) / 2, (min_y + max_y) / 2

    def point(x: float, y: float) -> tuple[float, float]:
        # Saved coordinates have +Y upward, image pixels have +Y downward.
        return size / 2 + (x - center_x) * scale, size / 2 - (y - center_y) * scale

    pixels = [point(x, y) for x, y in nodes]
    geometry = PILImage.new("RGB", (size, size), "white")
    geometry_draw = ImageDraw.Draw(geometry)
    edges: dict[tuple[int, int], list[str]] = {}
    for triangle, group in zip(triangles, groups):
        geometry_draw.polygon([pixels[i] for i in triangle], fill=_REGION_COLORS[group][1])
        for a, b in ((triangle[0], triangle[1]), (triangle[1], triangle[2]), (triangle[2], triangle[0])):
            edges.setdefault((min(a, b), max(a, b)), []).append(group)
    for (a, b), adjacent in edges.items():
        if len(adjacent) == 1 or len(set(adjacent)) > 1:
            geometry_draw.line([pixels[a], pixels[b]], fill="#475569", width=2)

    def png(image: PILImage.Image) -> bytes:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    geometry_figure = _MotorMeshFigure(
        png(geometry), groups=[group for group in _REGION_COLORS if group in groups],
    )
    raw_values = _sequence(plot.get("element_b_mag_t"))
    if len(raw_values) != len(triangles):
        return geometry_figure, None
    try:
        values = [float(value) for value in raw_values]
    except (TypeError, ValueError, OverflowError):
        return geometry_figure, None
    if any(not math.isfinite(value) or value < 0 for value in values):
        return geometry_figure, None
    low, high = min(values), max(values)
    heatmap = PILImage.new("RGB", (size, size), "white")
    heat_draw = ImageDraw.Draw(heatmap)
    for triangle, value in zip(triangles, values):
        bucket = min(7, int((value - low) / (high - low) * 8)) if high > low else 0
        heat_draw.polygon([pixels[i] for i in triangle], fill=_HEAT_COLORS[bucket])
    # The arrows along B that the app draws, from the same code as its playback images (#348). The view
    # box is this image's own mapping: width size/scale, centred, with the image's y running down.
    from backend.public_field_playback import field_arrow_layer

    view = size / scale
    arrows = field_arrow_layer(dict(plot), (center_x - view / 2, -center_y - view / 2, view, view), size)
    note = "White arrows: direction of B,\nfainter where |B| is weak"
    if arrows.getbbox() is None:
        note = None
    heatmap = PILImage.alpha_composite(heatmap.convert("RGBA"), arrows).convert("RGB")
    return geometry_figure, _MotorMeshFigure(png(heatmap), field_range=(low, high), legend_note=note)


def _number(value: Any, digits: int = 3) -> str:
    return format_report_number(value, decimal_places=digits)


def _without_noise(value: Any, scale: Any) -> Any:
    """A value that is rounding noise beside its scale reads 0, not 1e-15: a 0 deg request has no d-axis current."""
    if (isinstance(value, (int, float)) and not isinstance(value, bool) and isinstance(scale, (int, float))
            and math.isfinite(value) and math.isfinite(scale) and abs(value) <= 1e-9 * abs(scale)):
        return 0.0
    return value


def _percent(fraction: Any, digits: int = 3) -> str:
    if isinstance(fraction, bool) or not isinstance(fraction, (int, float)) or not math.isfinite(fraction):
        return "Not recorded"
    return f"{_number(100 * fraction, digits)}%"


def _resistance_text(ohm: Any) -> str:
    if isinstance(ohm, bool) or not isinstance(ohm, (int, float)) or not math.isfinite(ohm):
        return "Not recorded"
    return f"{_number(ohm * 1000)} mOhm" if abs(ohm) < 1 else f"{_number(ohm)} Ohm"


def _status_paragraphs(result: Mapping[str, Any], keys: Sequence[str], styles: Mapping[str, ParagraphStyle]) -> list[Paragraph]:
    """Each named output's status and reason, as a line under its section."""

    return [
        Paragraph(f"<b>{escape(output)}: {escape(status)}.</b> {escape(reason)}", styles["small"])
        for key, output, status, reason in _output_statuses(result)
        if key in keys
    ]


# Below this phase current (A peak) a run is open-circuit, as backend/dq_flux_linkage.py treats it.
_OPEN_CIRCUIT_CURRENT_A = 1e-6


def _dq_story(result: Mapping[str, Any], styles: Mapping[str, ParagraphStyle]) -> list[Any]:
    summary = _mapping(result.get("summary"))
    dq = _mapping(summary.get("dq_flux_linkage"))
    if not dq:
        return []

    def milli(value: Any, unit: str) -> str:
        return f"{_number(value * 1000)} {unit}" if isinstance(value, (int, float)) and math.isfinite(value) else "Not recorded"

    i_d, i_q = dq.get("i_d_A"), dq.get("i_q_A")
    if isinstance(i_d, (int, float)) and isinstance(i_q, (int, float)) and math.hypot(i_d, i_q) <= _OPEN_CIRCUIT_CURRENT_A:
        # A back-EMF (no-load) run: no current, so no current angle, inductance or torque check.
        return [
            _section("d/q operating point", styles),
            _settings_grid(
                [
                    ("Magnet flux linkage", milli(dq.get("lambda_pm_Wb"), "mWb")),
                    ("Positions averaged", _number(dq.get("positions"))),
                    ("d-axis flux linkage", milli(dq.get("lambda_d_Wb"), "mWb")),
                    ("q-axis flux linkage", milli(dq.get("lambda_q_Wb"), "mWb")),
                ],
                styles,
                columns=2,
                cell_widths=(40 * mm, 50 * mm),
            ),
            Paragraph(
                "Open-circuit run: no current flows, so there is no current angle, inductance or torque check. lambda_d is the "
                "magnet flux linkage lambda_pm and lambda_q is about zero.",
                styles["small"],
            ),
            *_status_paragraphs(result, ("dq_flux_linkage",), styles),
        ]
    agreement = dq.get("torque_agreement_pct")
    l_d, l_q, lambda_pm = dq.get("apparent_L_d_H"), dq.get("apparent_L_q_H"), dq.get("lambda_pm_Wb")
    numbers = all(isinstance(value, (int, float)) and math.isfinite(value) for value in (l_d, l_q, lambda_pm))
    saliency = f"{_number(l_q / l_d)}" if numbers and l_d > 0 else "Needs d-axis current"
    characteristic = (
        f"{_number(lambda_pm / l_d)} A peak ({_number(lambda_pm / l_d / math.sqrt(2))} A rms)" if numbers and l_d > 0 else "Needs d-axis current"
    )
    return [
        _section("d/q operating point", styles),
        _settings_grid(
            [
                ("Current angle", f"{_number(_without_noise(dq.get('current_angle_deg'), 1.0))} deg"),
                ("Positions averaged", _number(dq.get("positions"))),
                ("d-axis current", f"{_number(_without_noise(i_d, math.hypot(i_d, i_q)))} A peak"),
                ("q-axis current", f"{_number(dq.get('i_q_A'))} A peak"),
                ("d-axis flux linkage", milli(dq.get("lambda_d_Wb"), "mWb")),
                ("q-axis flux linkage", milli(dq.get("lambda_q_Wb"), "mWb")),
                ("Magnet flux linkage", milli(dq.get("lambda_pm_Wb"), "mWb")),
                ("d/q torque", f"{_number(dq.get('torque_dq_Nm'), 4)} N m"),
                ("Apparent Ld", milli(dq.get("apparent_L_d_H"), "mH") if dq.get("apparent_L_d_H") is not None else "No d-axis current"),
                ("Apparent Lq", milli(dq.get("apparent_L_q_H"), "mH") if dq.get("apparent_L_q_H") is not None else "No q-axis current"),
                ("Saliency Lq/Ld", saliency),
                ("Characteristic current", characteristic),
                ("Torque agreement", f"{_number(agreement, 4)}%" if agreement is not None else "Not recorded"),
            ],
            styles,
            columns=2,
            cell_widths=(40 * mm, 50 * mm),
        ),
        Paragraph(
            "Amplitude-invariant Park transform of the loaded phase flux linkages and the applied phase currents, averaged over the "
            "loaded rotor positions; the d-axis is placed from the no-load flux linkage. d/q torque is "
            "1.5 x pole pairs x (lambda_d i_q - lambda_q i_d); "
            "torque agreement is the solved average torque as a percentage of it. Apparent inductances are secant values at this "
            "operating point, (lambda_d - lambda_pm) / i_d and lambda_q / i_q, and include saturation and cross-coupling. "
            "Saliency near 1 means magnet torque only; well above 1 the rotor adds reluctance torque. The characteristic "
            "current lambda_pm / Ld cancels the magnet flux: a drive whose peak current reaches it can field-weaken to very high speed.",
            styles["small"],
        ),
        *_status_paragraphs(result, ("dq_flux_linkage", "dq_inductance"), styles),
    ]


def _pole_pairs(config: Mapping[str, Any]) -> int | None:
    poles = _mapping(config.get("rotor")).get("pole_count")
    return poles // 2 if isinstance(poles, int) and not isinstance(poles, bool) and poles >= 2 else None


# Harmonics the cogging section lists: the fundamental and its next multiples, as Results draws them.
_COGGING_HARMONIC_ROWS = 8


def _cogging_story(result: Mapping[str, Any], request: Mapping[str, Any], styles: Mapping[str, ParagraphStyle]) -> list[Any]:
    """The cogging sweep (#185): its values, one period of waveform and its harmonics."""

    cogging = _mapping(_mapping(result.get("summary")).get("cogging"))
    if not cogging:
        return []
    waveform = _mapping(result.get("cogging_torque_waveform"))
    pole_pairs = _pole_pairs(_mapping(request.get("resolved_config")))
    ratio = cogging.get("peak_to_peak_of_loaded_pct")
    method = _plain(cogging.get("method"))
    plot = _line_plot(
        title="Cogging torque over one cogging period",
        x_label=(
            f"Electrical angle (deg); {_number(cogging.get('period_elec_deg'))} deg electrical = "
            f"{_number(cogging.get('period_mech_deg'))} deg mechanical"
        ),
        y_label="Torque (N m)",
        series=(("Cogging torque", _numeric_points(waveform.get("electrical_angle_deg"), waveform.get("torque_Nm")), _BLUE),),
    )
    harmonics = [_mapping(item) for item in _sequence(cogging.get("harmonics"))[:_COGGING_HARMONIC_ROWS]]
    return [
        _section("Cogging torque", styles),
        _settings_grid(
            [
                ("Peak to peak", f"{_number(cogging.get('peak_to_peak_Nm'))} N m"),
                ("Peak", f"{_number(cogging.get('peak_Nm'))} N m"),
                ("Fundamental order", f"{_plain(cogging.get('fundamental_order'))} per mechanical revolution"),
                ("Fundamental amplitude", f"{_number(cogging.get('first_harmonic_Nm'))} N m"),
                (
                    "Of loaded torque",
                    f"{_number(ratio)}% of {_number(cogging.get('loaded_mean_torque_Nm'))} N m"
                    if isinstance(ratio, (int, float))
                    else cogging.get("loaded_comparison_reason") or "Loaded torque comparison unavailable",
                ),
                ("Method", COGGING_METHOD_LABELS.get(method, method) or "Not recorded"),
                ("Positions per period", f"{_plain(cogging.get('positions_per_period'))}, plus the repeated end"),
                (
                    "Cogging period",
                    f"{_number(cogging.get('period_elec_deg'))} deg elec, {_number(cogging.get('period_mech_deg'))} deg mech"
                    + (f" ({pole_pairs} pole pairs)" if pole_pairs else ""),
                ),
                ("Mean over the period", f"{_number(cogging.get('mean_Nm'))} N m"),
                (
                    "End mismatch",
                    f"{_number(cogging['endpoint_mismatch_Nm'])} N m"
                    if isinstance(cogging.get("endpoint_mismatch_Nm"), (int, float))
                    else "Unavailable (endpoints not independently meshed)",
                ),
            ],
            styles,
            columns=2,
            cell_widths=(40 * mm, 50 * mm),
        ),
        *([Spacer(1, 2 * mm), plot] if plot is not None else []),
        *(
            [
                Spacer(1, 2 * mm),
                _key_value_table(
                    [
                        (
                            f"{_plain(item.get('order'))} per rev ({_plain(item.get('multiple'))} x fundamental)",
                            f"{_number(item.get('amplitude_Nm'))} N m",
                        )
                        for item in harmonics
                    ],
                    styles,
                ),
            ]
            if harmonics
            else []
        ),
        Paragraph(
            "One cogging period solved with no current, both ends included. Harmonics are peak amplitudes in cycles per "
            "mechanical revolution, from the period without its repeated end. An exact solve averages to zero over the "
            "period and repeats at its end. The mean measures numerical bias; the end mismatch measures remesh noise only "
            "when both endpoints were independently meshed and solved. It is unavailable when a closing endpoint is missing, "
            "its independence was not recorded, or the endpoints share a mesh or solution.",
            styles["small"],
        ),
        *_status_paragraphs(result, ("cogging_torque",), styles),
    ]


def _torque_speed_story(result: Mapping[str, Any], styles: Mapping[str, ParagraphStyle]) -> list[Any]:
    analysis = _mapping(result.get("torque_speed_analysis"))
    if not analysis:
        return []
    settings = _mapping(analysis.get("settings"))
    limits = _mapping(settings.get("limits"))
    # A delta winding's drive limits are line currents; wye line and phase currents are the same.
    current_name = "line current" if limits.get("phase_connection") == "delta" else "phase current"
    story: list[Any] = [_section("Torque-speed map", styles), _key_value_table([
        ("Map grid", settings.get("preset")), ("Drive control", settings.get("control")),
        ("DC bus (V)", limits.get("dc_bus_V")),
        (f"Peak {current_name} (A peak)", limits.get("peak_current_A")),
        (f"Continuous {current_name} (A peak)", limits.get("continuous_current_A")),
        ("Top speed (rpm)", limits.get("max_speed_rpm")),
    ], styles)]
    story.extend(_status_paragraphs(result, ("torque_speed_map", "map_efficiency"), styles))
    if analysis.get("status") == "partial":
        points = [_mapping(point) for point in _sequence(_mapping(analysis.get("map")).get("points"))]
        story.append(Paragraph(
            "<b>Incomplete map.</b> Completed analyses and map points are retained. "
            "Curves are unavailable until all points succeed.", styles["body"],
        ))
        story.append(_key_value_table([
            (f"{_number(point.get('current_peak_A'))} A peak, {_number(point.get('gamma_deg'))} deg", point.get("error") or point.get("status"))
            for point in points if point.get("status") != "ok"
        ], styles))
    curves = _sequence(_mapping(analysis.get("envelope")).get("curves"))
    for field, title, unit in (("torque_Nm", "Torque-speed envelope", "Torque (N m)"), ("power_W", "Power-speed envelope", "Power (W)")):
        plot = _line_plot(title=title, x_label="Speed (rpm)", y_label=unit, series=tuple(
            (_plain(_mapping(curve).get("limit")), _numeric_points(_mapping(curve).get("speed_rpm"), _mapping(curve).get(field)), color)
            for curve, color in zip(curves, (_BLUE, _GREEN))
        ))
        if plot is not None:
            story.extend([plot, Spacer(1, 3 * mm)])
    return story


def _sizing_story(result: Mapping[str, Any], styles: Mapping[str, ParagraphStyle]) -> list[Any]:
    """Air-gap shear stress, active mass and torque per mass (backend/motor_sizing.py)."""

    sizing = _mapping(_mapping(result.get("summary")).get("sizing"))
    if not sizing:
        return []
    note = "Active mass is the steel, solid over the stack, with the magnets and winding: no shaft, housing or bearings."
    if sizing.get("steel_density_assumed"):
        note += " A custom steel gives no density, so 7650 kg/m3 is used."

    def value(field: str, unit: str) -> str:
        number = sizing.get(field)
        return f"{_number(number)} {unit}" if isinstance(number, (int, float)) else "Not recorded"

    return [
        _section("Size and mass", styles),
        _settings_grid(
            [
                ("Air-gap shear stress", value("airgap_shear_stress_kPa", "kPa")),
                ("Active mass", value("active_mass_kg", "kg")),
                ("Torque per active mass", value("torque_per_active_mass_Nm_per_kg", "N m/kg")),
                ("Air-gap radius", value("airgap_radius_mm", "mm")),
                ("Stator steel", value("stator_steel_mass_kg", "kg")),
                ("Rotor steel", value("rotor_steel_mass_kg", "kg")),
                ("Magnets", value("magnet_mass_kg", "kg")),
                ("Winding", value("winding_mass_kg", "kg")),
            ],
            styles,
            columns=2,
        ),
        _safe_paragraph(note, styles["small"]),
    ]


def _reverse_field_story(result: Mapping[str, Any], styles: Mapping[str, ParagraphStyle]) -> list[Any]:
    """How hard the run pushes its magnets backwards (backend/demag_screening.py)."""

    record = _mapping(_mapping(result.get("summary")).get("magnet_reverse_field"))
    if not record:
        return []
    heading = _section("Magnet reverse field", styles)
    if record.get("status") == "unavailable":
        return [heading, _safe_paragraph(f"Unavailable: {record.get('status_reason')}", styles["small"])]
    temperature = _number(record.get("magnet_temperature_C"))
    coercivity = record.get("intrinsic_coercivity_kA_per_m")

    def share_text(percent: Any) -> str:
        # As on the card: 0 and 100 only where they are exact, so that a small stressed corner does not read as none.
        if isinstance(percent, (int, float)) and (0 < percent < 0.1 or 99.9 < percent < 100):
            return "<0.1%" if percent < 0.1 else ">99.9%"
        return f"{format_report_number(percent, decimal_places=1)}%"

    return [
        heading,
        _settings_grid(
            [
                *((f"Magnet volume above {_number(share.get('threshold_kA_per_m'), 0)} kA/m", share_text(share.get("share_pct")))
                  for share in map(_mapping, _sequence(record.get("volume_share_above")))),
                ("99% of the volume stays at or below", f"{_number(record.get('reverse_field_p99_kA_per_m'), 0)} kA/m"),
                ("Highest single element", f"{_number(record.get('reverse_field_max_kA_per_m'), 0)} kA/m"),
                (f"{record.get('magnet_grade')} Br at {temperature} C", f"{_number(record.get('remanence_T'))} T"),
                (f"{record.get('magnet_grade')} minimum HcJ at {temperature} C",
                 f"{_number(coercivity, 0)} kA/m" if coercivity is not None else _plain(record.get("intrinsic_coercivity_reason"))),
            ],
            styles,
            columns=2,
            cell_widths=(58 * mm, 32 * mm),
        ),
        _safe_paragraph(
            f"Each part of the magnets counts at its highest value over {record.get('positions')} rotor positions"
            f"{' and all equal magnets' if record.get('equal_magnets_combined') else ''}. "
            "The highest single element sits at a sharp corner and changes with the mesh. "
            "HcJ comes from the Arnold Magnetic Technologies grade table. It is context, not a limit.", styles["small"]),
        *[_safe_paragraph(str(note), styles["small"]) for note in _sequence(record.get("notes"))],
        *_status_paragraphs(result, ("magnet_reverse_field",), styles),
    ]


def _winding_and_loss_story(result: Mapping[str, Any], styles: Mapping[str, ParagraphStyle]) -> list[Any]:
    summary = _mapping(result.get("summary"))
    winding = _mapping(summary.get("winding_resistance"))
    losses = _mapping(summary.get("loss_breakdown"))
    iron = _mapping(summary.get("iron_loss"))
    story: list[Any] = [*_dq_story(result, styles), *_reverse_field_story(result, styles), *_sizing_story(result, styles)]
    if winding:
        wire = (
            f"{winding.get('strands_in_hand')} x {_number(winding.get('strand_diameter_mm'))} mm"
            + (" (derived from the slot)" if winding.get("wire_source") == "derived" else "")
        )
        km = terminal_values(result).get("Km_Nm_per_sqrt_W")
        story.extend([
            _section("Winding", styles),
            _settings_grid(
                [
                    ("Wire", wire),
                    ("Conductor", winding.get("conductor")),
                    ("Series turns per phase", _number(winding.get("series_turns_per_phase"), 4)),
                    ("Parallel paths", winding.get("parallel_paths")),
                    ("Mean turn length", f"{_number(winding.get('mean_turn_length_mm'))} mm"),
                    ("End turn, each end", f"{_number(winding.get('end_turn_length_mm'))} mm"),
                    ("Copper slot fill", f"{_percent(winding.get('copper_fill'))} of {_number(winding.get('slot_area_mm2'))} mm2"),
                    ("Fill limit", _percent(winding.get("copper_fill_limit"))),
                    *([("Phase resistance, 20 C", _resistance_text(winding.get("phase_resistance_20C_ohm")))]
                      if winding.get("winding_temperature_C") != 20 else []),
                    (f"Phase resistance, {_number(winding.get('winding_temperature_C'))} C", _resistance_text(winding.get("phase_resistance_ohm"))),
                    *([("Motor constant (Km)", f"{_number(km)} N m/sqrt(W)")] if km is not None else []),
                ],
                styles,
                columns=2,
                cell_widths=(40 * mm, 50 * mm),
            ),
            *[Paragraph(escape(str(note)), styles["small"]) for note in _sequence(winding.get("notes"))],
            *_status_paragraphs(result, ("phase_resistance",), styles),
        ])
    if losses:
        table = LossTable.from_summary(summary)
        # Records that make no table are incomplete, so their sum is not called a total either.
        sum_label = loss_sum_label(table.model_dump()) if table is not None else "Known loss subtotal"
        efficiency = losses.get("efficiency_pct")
        efficiency_text = (
            f"{_number(efficiency, 4)}% ({losses.get('efficiency_status')})"
            if isinstance(efficiency, (int, float)) else f"Unavailable: {losses.get('efficiency_status_reason') or 'not recorded'}"
        )
        story.extend([
            _section("Losses and efficiency", styles),
            _settings_grid(
                [
                    ("Speed", f"{_number(losses.get('speed_rpm'), 5)} rpm"),
                    ("Phase current", f"{_number(losses.get('phase_current_rms_A'))} A rms"),
                    ("Solved torque", f"{_number(losses.get('electromagnetic_torque_Nm'), 4)} N m"),
                    ("Shaft torque", f"{_number(losses.get('shaft_torque_Nm'), 4)} N m"),
                    ("Copper loss", f"{_number(losses.get('copper_loss_W'))} W"),
                    *([("Winding AC loss", f"{_number(losses.get('winding_ac_loss_W'))} W"
                        if losses.get("winding_ac_loss_W") is not None else "Unavailable")]
                      if losses.get("winding_ac_loss_status") is not None else []),
                    ("Stator iron loss", f"{_number(losses.get('iron_loss_W'))} W" if losses.get("iron_loss_W") is not None else "Unavailable"),
                    *(([("Rotor iron loss", f"{_number(losses.get('rotor_iron_loss_W'))} W"
                          if losses.get("rotor_iron_loss_W") is not None else "Unavailable")])
                      if losses.get("rotor_iron_loss_status") is not None else []),
                    *([("Magnet loss", f"{_number(losses.get('magnet_loss_W'))} W" if losses.get("magnet_loss_W") is not None else "Unavailable")]
                      if losses.get("magnet_loss_status") is not None else []),
                    ("Mechanical loss", f"{_number(losses.get('mechanical_loss_W'))} W"),
                    *([("Mechanical loss model", losses["mechanical_loss_status_reason"])]
                      if losses.get("mechanical_loss_status_reason") else []),
                    (sum_label, f"{_number(losses.get('total_loss_W'))} W"),
                    ("Input power", f"{_number(losses.get('input_power_W'), 4)} W"),
                    ("Shaft power", f"{_number(losses.get('shaft_power_W'), 4)} W"),
                    ("Efficiency", efficiency_text),
                    ("Winding temperature", f"{_number(losses.get('winding_temperature_C'))} C"),
                ],
                styles,
                columns=2,
                cell_widths=(40 * mm, 50 * mm),
            ),
        ])
        bar = _loss_breakdown_drawing(table) if table is not None else None
        if bar is not None:
            story.extend([Spacer(1, 2 * mm), bar])
        status = []
        if iron.get("status") == "experimental":
            above_frequency = _percent(iron.get("share_above_validated_frequency"), 2)
            above_flux = _percent(iron.get("share_above_validated_flux_density"), 2)
            status.append(
                f"Stator iron loss is experimental: {escape(str(iron.get('status_reason') or ''))} "
                f"{above_frequency} of it comes from harmonics above {_number(iron.get('validated_max_frequency_Hz'))} Hz "
                f"and {above_flux} from flux densities above {_number(iron.get('validated_max_flux_density_T'))} T, "
                "outside the range the model was checked over."
            )
        elif iron.get("status_reason"):
            status.append(f"Iron loss unavailable: {escape(str(iron.get('status_reason')))}")
        status.append(
            ("Shaft torque is the solved torque less the iron and mechanical loss torque; the solved torque is unchanged. "
             if losses.get("magnet_loss_W") is None else
             "Shaft torque is the solved torque less the iron, magnet and mechanical loss torque; the solved torque is unchanged. ") +
            "Copper loss uses the phase resistance at the winding temperature. "
            "Not modelled: " + _listed([*(name for key, name in _LOSSES_LEFT_OUT if table is None or table.part(key).loss_W is None),
                                        "inverter loss"]) + "."
        )
        if losses.get("winding_ac_loss_status_reason"):
            status.append("Winding AC loss: " + escape(str(losses["winding_ac_loss_status_reason"])))
        rotor = _mapping(summary.get("rotor_iron_loss"))
        if rotor.get("status_reason"):
            status.append("Rotor iron loss: " + escape(str(rotor["status_reason"])))
        if losses.get("magnet_loss_status_reason"):
            status.append("Magnet loss: " + escape(str(losses["magnet_loss_status_reason"])))
        if rotor.get("status") in ("experimental", "qualified"):
            status.append(f"Rotor method: {escape(str(rotor.get('method')))}; {escape(str(rotor.get('steel')))}; "
                          f"{_number(rotor.get('samples_per_mechanical_turn'))} samples per mechanical turn"
                          + (f", solved over 1/{rotor['repeats_per_turn']} of it, which repeats. "
                             if (rotor.get("repeats_per_turn") or 1) > 1 else ". ")
                          + escape(str(rotor.get("coefficient_source") or "")))
            above = rotor.get("share_above_validated_frequency")
            if isinstance(above, (int, float)) and above > 0:
                status.append(f"Rotor frequency coverage: {_number(100*above)}% of estimated loss comes from harmonics "
                              f"above {_number(rotor.get('validated_max_frequency_Hz'))} Hz, outside the material model's range.")
        story.extend(Paragraph(line, styles["small"]) for line in status)
        story.extend(_status_paragraphs(result, ("efficiency",), styles))
    density = _iron_loss_density_figure(result)
    if density is not None:
        peak = _mapping(result.get("iron_loss_density")).get("max_w_per_kg")
        story.extend([
            _section("Where the stator iron loss is", styles),
            density,
            Paragraph(
                "Iron-loss density: iron loss per kilogram of each stator element (hysteresis and eddy current together) "
                "over one electrical period, on the first stored rotor position's mesh. Darker is more loss. "
                f"The color scale stops at the 98th percentile; the peak is {_number(peak)} W/kg. "
                "Rotor and magnets are not coloured on this density map. Copper loss is not mapped: the model carries the same "
                "current density in every coil side.",
                styles["small"],
            ),
            *_status_paragraphs(result, ("iron_loss",), styles),
        ])
    return story


def _round_shares(values: Sequence[float], total: int) -> list[int]:
    """Whole percents adding up to ``total`` (largest remainder), as the app's Losses card rounds them."""

    whole = sum(values)
    if whole <= 0:
        return [0] * len(values)
    exact = [value / whole * total for value in values]
    rounded = [math.floor(value) for value in exact]
    order = sorted(range(len(values)), key=lambda index: (-(exact[index] - rounded[index]), index))
    for index in order[: total - sum(rounded)]:
        rounded[index] += 1
    return rounded


def _loss_share_texts(parts: Sequence[tuple[str, float]]) -> list[str]:
    """Each part's share of the total: groups add up to 100 %, and each group's parts to the group (#333)."""

    groups = list(dict.fromkeys(group for group, _ in parts))
    group_percents = dict(zip(groups, _round_shares([sum(v for g, v in parts if g == group) for group in groups], 100)))
    total = sum(value for _, value in parts)
    texts = [""] * len(parts)
    for group in groups:
        members = [index for index, (g, _) in enumerate(parts) if g == group]
        for index, percent in zip(members, _round_shares([parts[i][1] for i in members], group_percents[group])):
            texts[index] = "<1%" if percent == 0 and parts[index][1] > 0 else f"{percent}%"
    return texts if total > 0 else ["0%"] * len(parts)


def _listed(names: Sequence[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""

    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


_LOSSES_LEFT_OUT = (
    ("rotor_iron", "rotor iron loss"), ("magnets", "magnet/component eddy-current loss"),
    ("winding_ac", "AC copper loss (skin and proximity effects)"),
)
# Every part of the loss table, with the component it is split by and its color. A part without a value draws nothing.
_LOSS_SEGMENTS = (
    ("copper", "Copper, stack", "copper_stack", None, "#943b12"),
    ("copper", "Copper, end turns", "copper_end_turns", None, "#c07525"),
    ("winding_ac", "Winding, AC loss", "winding_ac", None, "#d9a441"),
    ("stator", "Stator iron, hysteresis", "stator_iron", "hysteresis", "#14598b"),
    ("stator", "Stator iron, lamination eddy", "stator_iron", "lamination_eddy", "#3b8cba"),
    ("rotor", "Rotor iron, hysteresis", "rotor_iron", "hysteresis", "#69508e"),
    ("rotor", "Rotor iron, lamination eddy", "rotor_iron", "lamination_eddy", "#9777ba"),
    ("magnets", "Magnets, eddy current", "magnets", None, "#a84c66"),
    ("mechanical", "Mechanical", "mechanical", None, "#2f8f4e"),
)


def _loss_breakdown_drawing(table: LossTable) -> Drawing | None:
    """One stacked bar of the loss components, each named with its value."""

    def watts(key: str, component: str | None) -> float | None:
        part = table.part(key)
        return part.loss_W if component is None else part.components_W.get(component)

    segments = [(group, label, watts(key, component), color) for group, label, key, component, color in _LOSS_SEGMENTS]
    present = [
        (group, label, float(value), color)
        for group, label, value, color in segments
        if isinstance(value, (int, float)) and math.isfinite(value) and value > 0
    ]
    shares = _loss_share_texts([(group, value) for group, _, value, _ in present])
    segments = [(label, value, color) for _, label, value, color in present]
    total = sum(value for _, value, _ in segments)
    if total <= 0:
        return None
    width, bar_height = 170 * mm, 7 * mm
    extra = max(0, math.ceil(len(segments)/3)-2)*6*mm
    drawing = Drawing(width, 26 * mm+extra)
    x = 0.0
    for label, value, color in segments:
        span = width * value / total
        drawing.add(Rect(x, 17 * mm+extra, max(span - 0.7, 0.5), bar_height, fillColor=colors.HexColor(color), strokeColor=None))
        x += span
    drawing.add(String(0, 25.2 * mm+extra, f"Loss breakdown, {_number(total)} W total", fontName="Helvetica-Bold", fontSize=8, fillColor=_NAVY))
    for index, (label, value, color) in enumerate(segments):
        column, line = index % 3, index // 3
        lx, ly = column * 58 * mm, (11 - line * 6) * mm+extra
        drawing.add(Rect(lx, ly, 3 * mm, 3 * mm, fillColor=colors.HexColor(color), strokeColor=None))
        drawing.add(String(lx + 4.5 * mm, ly + 0.6 * mm, f"{label}: {_number(value)} W ({shares[index]})",
                           fontName="Helvetica", fontSize=7.5, fillColor=_SLATE))
    return drawing


def _density_scale_max(values: Sequence[float]) -> float:
    """98th percentile: a few tooth-tip elements would otherwise flatten the rest of the map."""

    ordered = sorted(values)
    return ordered[int(0.98 * (len(ordered) - 1))]


def _iron_loss_density_figure(result: Mapping[str, Any]) -> _MotorMeshFigure | None:
    density = _mapping(result.get("iron_loss_density"))
    values = _sequence(density.get("element_w_per_kg"))
    plot = _mapping(result.get("field_line_plot"))
    mesh = _saved_motor_mesh(plot)
    if mesh is None or not values:
        return None
    nodes, triangles, groups = mesh
    if len(values) != len(triangles):
        return None
    numbers = [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]
    if not numbers:
        return None
    high = _density_scale_max(numbers)
    used = {index for triangle in triangles for index in triangle}
    min_x, max_x = min(nodes[i][0] for i in used), max(nodes[i][0] for i in used)
    min_y, max_y = min(nodes[i][1] for i in used), max(nodes[i][1] for i in used)
    span = max(max_x - min_x, max_y - min_y)
    if span <= 0 or high <= 0:
        return None
    size = 1200
    scale = size * 0.94 / span
    center_x, center_y = (min_x + max_x) / 2, (min_y + max_y) / 2
    pixels = [(size / 2 + (x - center_x) * scale, size / 2 - (y - center_y) * scale) for x, y in nodes]
    image = PILImage.new("RGB", (size, size), "white")
    draw = ImageDraw.Draw(image)
    for triangle, group, value in zip(triangles, groups, values):
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            fill = _ramp_color(_STEEL_RAMP, min(value, high) / high)
        elif group == "air":
            fill = "#FFFFFF"
        elif group == "winding":
            fill = _COIL_SIDE_FILL
        else:
            fill = _NOT_MODELLED_FILL
        draw.polygon([pixels[i] for i in triangle], fill=fill)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return _MotorMeshFigure(
        buffer.getvalue(), field_range=(0.0, high), legend_title="Iron loss (W/kg)",
        legend_note="Cream: not mapped (rotor, magnets)\nLight grey: coil sides (copper loss is uniform)",
        legend_colors=_STEEL_RAMP,
    )


def _ramp_color(stops: Sequence[str], fraction: float) -> str:
    """Hex colour at a fraction of a ramp listed from its low end, interpolated between steps."""

    rgb = [tuple(int(stop[i:i + 2], 16) for i in (1, 3, 5)) for stop in stops]
    t = min(1.0, max(0.0, fraction)) * (len(rgb) - 1)
    index = min(len(rgb) - 2, int(t))
    local = t - index
    low, high = rgb[index], rgb[index + 1]
    return "#" + "".join(f"{round(a + (b - a) * local):02x}" for a, b in zip(low, high))


def _motor_figure_story(
    result: Mapping[str, Any], request: Mapping[str, Any],
    styles: Mapping[str, ParagraphStyle],
) -> list[Any]:
    geometry, heatmap = _motor_mesh_figures(_mapping(result.get("field_line_plot")))
    frames = _sequence(result.get("field_line_frames"))
    angle = _mapping(frames[0]).get("angle_deg") if frames else None
    try:
        pole_count = _mapping(_mapping(request.get("resolved_config")).get("rotor")).get("pole_count")
        if angle is None or pole_count is None:
            raise ValueError("Stored rotor position is incomplete")
        angle = float(angle)
        poles = float(pole_count)
        position = (
            f"{angle:g} deg electrical / {angle * 2 / poles:g} deg mechanical"
            if math.isfinite(angle) and math.isfinite(poles) and poles > 0
            else "angle not recorded"
        )
    except (TypeError, ValueError, OverflowError):
        position = "angle not recorded"
    story: list[Any] = [PageBreak(), _section("2D motor cross-section", styles)]
    if geometry is None:
        story.append(Paragraph("Motor figure unavailable: no complete saved motor mesh and material regions were recorded.", styles["body"]))
    else:
        story.extend([geometry, Paragraph(
            f"Material-colored cross-section of the saved mesh. First loaded position: {escape(position)}. "
            "Mesh edges are hidden; material boundaries are outlined.",
            styles["small"],
        )])
    story.append(_section("Solved flux-density heatmap", styles))
    if heatmap is None:
        story.append(Paragraph("Heatmap unavailable: complete finite flux-density values for the saved mesh were not recorded.", styles["body"]))
    else:
        story.extend([heatmap, Paragraph(
            f"Stored loaded field at {escape(position)}. Colors show per-element flux-density magnitude in tesla "
            "at this position, not the maximum over the sweep. Arrows show the direction of B from the same stored solution.",
            styles["small"],
        )])
    return story


def build_public_run_pdf(
    *,
    project: Mapping[str, Any],
    request: Mapping[str, Any],
    result: Mapping[str, Any],
    material: Mapping[str, Any],
    manifest: Mapping[str, Any],
) -> bytes:
    """Return a deterministic PDF for one immutable stored solve run."""

    styles = _report_styles()
    buffer = io.BytesIO()
    run_id = _plain(manifest.get("run_id"))
    # The report is named after its design: "Example SPM 8p/12s Solve Report".
    report_title = f"{_plain(manifest.get('project_name')) or 'Motor'} Solve Report"
    # A long design name takes a smaller title, so page 1 still holds the whole provenance table.
    title_size = 24 if len(report_title) <= 36 else 17 if len(report_title) <= 60 else 13
    title_style = ParagraphStyle("ReportTitleSized", parent=styles["title"], fontSize=title_size, leading=title_size * 1.2,
                                 spaceAfter=2.5 * mm)
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=18 * mm,
        bottomMargin=16 * mm,
        title=f"{report_title} - {run_id}",
        author="coilEM",
        subject="Immutable local electromagnetic solve record",
    )

    def page_chrome(pdf: canvas.Canvas, doc: SimpleDocTemplate) -> None:
        pdf.saveState()
        pdf.setStrokeColor(_ACCENT)
        pdf.setLineWidth(1.1)
        pdf.line(15 * mm, A4[1] - 12 * mm, A4[0] - 15 * mm, A4[1] - 12 * mm)
        pdf.setStrokeColor(_BORDER)
        pdf.setLineWidth(0.4)
        pdf.setFont("Helvetica-Bold", 7.5)
        pdf.setFillColor(_HEADING)
        pdf.drawString(15 * mm, A4[1] - 9 * mm, "coilEM")
        pdf.setFont("Helvetica", 6.5)
        pdf.setFillColor(_SLATE)
        pdf.drawRightString(A4[0] - 15 * mm, A4[1] - 9 * mm, f"Immutable run {run_id}")
        pdf.line(15 * mm, 11 * mm, A4[0] - 15 * mm, 11 * mm)
        pdf.drawString(15 * mm, 7 * mm, _plain(manifest.get("completed_at")) or "Completion time not recorded")
        pdf.drawRightString(A4[0] - 15 * mm, 7 * mm, f"Page {doc.page}")
        pdf.restoreState()

    story: list[Any] = [
        Paragraph(escape(report_title), title_style),
        HRFlowable(width=34 * mm, thickness=2.2, color=_ACCENT, hAlign="LEFT", spaceBefore=0, spaceAfter=2.5 * mm),
        Paragraph(
            "A replayable, immutable record generated from the stored project, resolved request, material contract, result, and solve provenance.",
            styles["subtitle"],
        ),
        _key_value_table(
            [
                ("Project", manifest.get("project_name")),
                ("Run ID", manifest.get("run_id")),
                ("Completed (UTC)", manifest.get("completed_at")),
                ("Topology", project.get("topology")),
                *_run_setup_row(result),
                *_qualification_row(manifest),
            ],
            styles,
        ),
    ]

    summary = _mapping(result.get("summary"))
    story.extend([_section("Primary metrics", styles), _metric_table(summary, styles, result=result)])
    solve_params = _mapping(_mapping(request.get("resolved_config")).get("solve_params"))
    solve_metadata = _mapping(result.get("solve_metadata"))
    # Metadata stores the actual field current in peak A (plateau for six-step).
    # The requested operating point remains intact in the replayable request.
    field_current = solve_metadata.get("current_amplitude_A")
    current_convention = solve_params.get("current_amplitude_convention")
    if isinstance(field_current, (int, float)):
        if current_convention == "rms" and solve_metadata.get("current_amplitude_convention") != "rms":
            field_current /= math.sqrt(2)
    else:
        field_current = solve_params.get("current_amplitude_A")
    provenance = _mapping(manifest.get("provenance"))
    six_step = solve_params.get("excitation_mode") == "ideal_six_step_120"
    # The current solved is one winding's. A delta's leads carry √3 times it, so its report gives both:
    # the line current shares the connection's cell, which keeps the first page the height it was (#61).
    delta = run_connection(result) == "delta"
    current_unit = f" A {_plain(solve_params.get('current_amplitude_convention'))}".rstrip()
    connection_text = str(solve_params.get("phase_connection") or "Not recorded").capitalize()
    if delta:
        connection_text = "Delta"
        if isinstance(field_current, (int, float)):
            connection_text += f", line current {_pdf_text(field_current * line_current_per_winding('delta'))}{current_unit}"
    output_statuses = _output_statuses(result)
    magnet_status = next((status for key, _, status, _ in output_statuses if key == "magnet_temperature"), None)
    story.extend(
        [
            _section("Operating point and mesh", styles),
            # A compact grid, so the provenance below fits on the first page.
            _settings_grid(
                [
                    (
                        "Conducting phase current" if six_step else "Winding current" if delta else "Phase current",
                        f"{_pdf_text(field_current)}{current_unit}".strip(),
                    ),
                    (
                        "Commutation advance" if six_step else (
                            _current_angle_label(_mapping(request.get("resolved_config")).get("geometry_reference"))
                        ),
                        f"{_pdf_text(solve_params.get('commutation_advance_deg') if six_step else solve_params.get('current_angle_deg'))} deg",
                    ),
                    ("Excitation", "Ideal six-step (120 deg)" if six_step else "Sinusoidal"),
                    # Line quantities assume the recorded connection whatever the drive (#348). solve_params holds
                    # the six-step terminal convention only; a delta winding is on the design and the result.
                    ("Phase connection", connection_text),
                    ("Rated speed", f"{_pdf_text(solve_params.get('rated_speed_rpm'))} rpm"),
                    *(
                        [
                            (
                                "Magnet temperature",
                                f"{_number(solve_metadata.get('magnet_temperature_C'))} C, "
                                + (f"{magnet_status} derating" if magnet_status else "catalogue values"),
                            ),
                            ("Magnet Br at temperature", f"{_number(solve_metadata.get('magnet_remanence_T'), 4)} T"),
                            ("Magnet HcJ at temperature", f"{_number(solve_metadata.get('magnet_intrinsic_coercivity_kA_m'))} kA/m"),
                        ]
                        if solve_metadata.get("magnet_remanence_T") is not None
                        else []
                    ),
                    ("Accuracy plan", accuracy_plan(result, solve_params.get("solve_quality"))
                     or _setting_entry("solve_quality", solve_params.get("solve_quality"))[1]),
                    ("Mesh density", _setting_entry(
                        "mesh_density", solve_metadata.get("mesh_density") or solve_params.get("mesh_density") or "Not recorded")[1]),
                    # Each rotor position is meshed again; the recorded count is the first solved position's (#348).
                    ("Mesh elements, first position", solve_metadata.get("mesh_element_count")),
                    ("Rotor positions", solve_metadata.get("rotor_positions")),
                    ("Torque method used", _setting_entry("torque_method", solve_metadata.get("torque_method") or "Not recorded")[1]),
                    ("Torque method requested", _setting_entry("torque_method", solve_params.get("torque_method"))[1]),
                ],
                styles,
                columns=2,
                cell_widths=(40 * mm, 50 * mm),
            ),
            KeepTogether(
                [
                    _section("Solver and build provenance", styles),
                    _key_value_table(
                        [
                            ("Solver", solve_metadata.get("solver_name") or provenance.get("solver_name")),
                            ("Application version", provenance.get("application_version")),
                            ("Application commit", provenance.get("application_commit")),
                            *_build_rows(_mapping(provenance.get("build"))),
                            ("Platform", _platform_text(provenance.get("platform"))),
                            ("Result SHA-256", _mapping(manifest.get("bindings")).get("result_sha256")),
                            ("Resolved request SHA-256", _mapping(manifest.get("bindings")).get("resolved_request_sha256")),
                        ],
                        styles,
                    ),
                ]
            ),
        ]
    )

    story.extend(_motor_figure_story(result, request, styles))

    material_records = _sequence(material.get("records"))
    story.extend([PageBreak(), _section("Electrical steel material contract", styles)])
    if material_records:
        for index, record_value in enumerate(material_records):
            record = _mapping(record_value)
            story.extend(
                [
                    Paragraph(f"Material record {index + 1}", styles["body"]),
                    _key_value_table(
                        [
                            ("Material", record.get("material_name") or record.get("material_key")),
                            ("Material ID", record.get("material_key")),
                            (
                                "Roles",
                                ", ".join(map(str, _sequence(record.get("roles")))),
                            ),
                            ("B-H curve", record.get("curve_path")),
                            ("Curve SHA-256", record.get("curve_sha256")),
                            ("Curve points", record.get("point_count")),
                            ("B range", f"{_pdf_text(record.get('b_range_T'))} T"),
                            (
                                "Source",
                                _mapping(record.get("source")).get("description")
                                or _mapping(record.get("source")).get("model_url"),
                            ),
                            (
                                "License",
                                _mapping(record.get("source")).get("license"),
                            ),
                        ],
                        styles,
                    ),
                ]
            )
    else:
        story.append(Paragraph("No material contract was recorded.", styles["body"]))

    torque = _mapping(result.get("torque_waveform"))
    torque_plot = _line_plot(
        title="Torque waveform",
        x_label="Electrical angle (deg)",
        y_label="Torque (N m)",
        series=(("Torque", _numeric_points(torque.get("electrical_angle_deg"), torque.get("torque_Nm")), _BLUE),),
    )
    back_emf = _mapping(result.get("back_emf_waveform"))
    back_emf_plot = _line_plot(
        title="Three-phase back EMF",
        x_label="Electrical angle (deg)",
        y_label="Voltage (V)",
        series=tuple(
            (label, _numeric_points(back_emf.get("electrical_angle_deg"), back_emf.get(field)), color)
            for label, field, color in (
                ("Phase A", "phase_a_V", _RED),
                ("Phase B", "phase_b_V", _GREEN),
                ("Phase C", "phase_c_V", _BLUE),
            )
        ),
    )
    story.extend(_winding_and_loss_story(result, styles))
    running_point = _mapping(result.get("running_point"))
    if running_point:
        story.extend(running_point_story(running_point, heading=lambda title: _section(title, styles)))
    story.extend(_cogging_story(result, request, styles))
    story.extend(_torque_speed_story(result, styles))
    thermal = _mapping(summary.get("thermal"))
    if thermal:
        story.extend(thermal_story(
            thermal, figure=_thermal_heatmap_figure(_mapping(result.get("field_line_plot")), project, thermal),
            heading=lambda title: _section(title, styles)))
    thermal_curve = _mapping(result.get("thermal_torque_curve"))
    if thermal_curve:
        # The inputs are printed once when the estimate above used the same ones.
        story.extend(thermal_story(thermal_curve, rating=True, heading=lambda title: _section(title, styles),
                                   show_inputs=thermal_curve.get("inputs") != thermal.get("inputs")))
    if torque_plot is not None or back_emf_plot is not None:
        plots = [plot for plot in (torque_plot, back_emf_plot) if plot is not None]
        # The heading stays with the first plot.
        story.extend([KeepTogether([_section("Stored result plots", styles), plots[0]]), Spacer(1, 3 * mm), *plots[1:]])

    convergence = convergence_report(result)
    story.extend([
        KeepTogether([
            _section("Solver convergence", styles),
            _safe_paragraph(convergence["status_label"], styles["body"]),
            Spacer(1, 2 * mm),
            _key_value_table([(r["label"], r["value"]) for r in convergence["summary"]], styles),
        ]),
    ])
    for method in convergence["methods"]:
        story.extend([
            KeepTogether([
                Paragraph(method["label"], styles["group"]),
                _key_value_table([(r["label"], r["value"]) for r in (*method["summary"], *method["details"])], styles),
            ]),
        ])
    for warning in convergence["warnings"]:
        story.append(_safe_paragraph(f"Review: {warning}", styles["body"]))
    for note in (*convergence["notes"], "Per-position convergence records are included in the CSV."):
        story.append(_safe_paragraph(note, styles["small"]))

    time_summary, time_steps = solve_profile.report_rows(_mapping(result.get("solve_metadata")).get("time_breakdown"))
    if time_summary:
        story.extend([
            KeepTogether([
                _section("Solve time", styles),
                _key_value_table(time_summary, styles),
            ]),
            _safe_paragraph(
                "Meshing, field solve and packaging add up to the elapsed time. The stage times below add up every "
                "occurrence of a stage across the workers that ran in parallel, so they exceed it.",
                styles["small"],
            ),
        ])
        for label, rows in time_steps:
            story.extend([KeepTogether([Paragraph(label, styles["group"]), _key_value_table(rows, styles)])])

    setting_groups = _design_setting_groups(_mapping(request.get("resolved_config")), result)
    if setting_groups:
        topology = _plain(_mapping(request.get("resolved_config")).get("topology")) or "this"
        setting_blocks = [
            [Paragraph(escape(title), styles["group"]), _settings_grid(entries, styles)]
            for title, entries in setting_groups
        ]
        # The section starts a page, which it fits on for the bundled designs;
        # each group stays in one piece if a longer design needs a second page.
        story.append(PageBreak())
        story.append(
            KeepTogether(
                [
                    _section("Resolved settings for this design", styles),
                    Paragraph(
                        escape(
                            f"The stored settings that define this {topology} design and its solve. Settings "
                            "of other rotor types or the other excitation, settings the solve plan does "
                            "not use, empty values and runtime-only switches are left out."
                        ),
                        styles["small"],
                    ),
                    *setting_blocks[0],
                ]
            )
        )
        story.extend(KeepTogether(block) for block in setting_blocks[1:])
        story.extend(
            [
                Spacer(1, 2 * mm),
                Paragraph(
                    escape(
                        "Every stored setting, including those left out here, is in the setting rows of "
                        "report.csv and in request.json, both in the run folder and in run-package.zip. "
                        "The resolved request SHA-256, of request.json as canonical JSON, is "
                        f"{_plain(_mapping(manifest.get('bindings')).get('resolved_request_sha256')) or 'not recorded'}."
                    ),
                    styles["small"],
                ),
            ]
        )

    if output_statuses:
        story.append(
            KeepTogether(
                [
                    _section("Status of the performance outputs", styles),
                    Paragraph(
                        "Qualified outputs pass a benchmark gate against a reference; experimental outputs have none yet. "
                        "A design's qualification covers its torque and back EMF, not these outputs.",
                        styles["small"],
                    ),
                    Spacer(1, 1.5 * mm),
                    _key_value_table([(output, _status_text(status, reason)) for _, output, status, reason in output_statuses], styles),
                ]
            )
        )

    input_notes = result.get("input_notes")
    if isinstance(input_notes, list) and input_notes:
        note_lines = [_safe_paragraph(note, styles["body"]) for note in input_notes if isinstance(note, str)]
        if note_lines:
            story.extend([KeepTogether([_section("Notes on this run's inputs", styles), note_lines[0]]), *note_lines[1:]])

    # Keep each closing heading on the page of its first line.
    warnings = _warnings(result)
    warning_lines = [Paragraph(f"- {escape(warning)}", styles["body"]) for warning in warnings] or [
        Paragraph("No solver warnings were recorded.", styles["body"])
    ]
    story.extend([KeepTogether([_section("Warnings", styles), warning_lines[0]]), *warning_lines[1:]])
    limitations = [
        *(PUBLIC_REPORT_LIMITATIONS[1:] if thermal else PUBLIC_REPORT_LIMITATIONS),
        *((SIX_STEP_REPORT_LIMITATION,) if six_step else ()),
        *_qualification_limitations(manifest),
    ]
    limitation_lines = [Paragraph(f"- {escape(limitation)}", styles["body"]) for limitation in limitations]
    story.extend([KeepTogether([_section("Known limitations", styles), limitation_lines[0]]), *limitation_lines[1:]])

    document.build(
        story,
        onFirstPage=page_chrome,
        onLaterPages=page_chrome,
        canvasmaker=_InvariantCanvas,
    )
    return buffer.getvalue()


# Playback layers and field frames are already compressed. Deflating them
# again at level 9 took ~4.7 s per IPM run and shrank ~300 MB by ~1%.
_ALREADY_COMPRESSED_SUFFIXES = frozenset({".gz", ".png", ".webp", ".xz", ".zip"})


def write_replayable_run_package(
    run_directory: Path,
    target: Path,
    *,
    completed_at: str,
) -> None:
    """Write a stable ZIP containing the complete replay/evidence record."""

    try:
        parsed = datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
        zip_time = (
            max(1980, parsed.year),
            parsed.month,
            parsed.day,
            parsed.hour,
            parsed.minute,
            parsed.second,
        )
    except (TypeError, ValueError):
        zip_time = (1980, 1, 1, 0, 0, 0)

    require_contained_path(run_directory, run_directory)
    sources = sorted(run_directory.rglob("*"), key=lambda path: path.relative_to(run_directory).as_posix())
    # Validate directories too: rglob deliberately does not descend through
    # directory symlinks, so filtering to regular files first would miss them.
    for source in sources:
        require_contained_path(run_directory, source)
    if target.is_symlink():
        raise ValueError("replay package target must not be a symbolic link")
    if target.absolute().is_relative_to(run_directory.absolute()):
        require_contained_path(run_directory, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for source in sources:
            if not source.is_file() or source.resolve() == target.resolve():
                continue
            relative = source.relative_to(run_directory).as_posix()
            info = zipfile.ZipInfo(relative, zip_time)
            info.compress_type = (
                zipfile.ZIP_STORED
                if source.suffix.lower() in _ALREADY_COMPRESSED_SUFFIXES
                else zipfile.ZIP_DEFLATED
            )
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.flag_bits = 0x800
            with (
                source.open("rb") as input_file,
                archive.open(
                    info,
                    "w",
                    force_zip64=True,
                ) as package_file,
            ):
                shutil.copyfileobj(input_file, package_file, length=1024 * 1024)
