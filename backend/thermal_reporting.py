"""Shared thermal rows for immutable run supplements and performance exports."""

from __future__ import annotations

import json
import math
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

from backend.export_safety import literal_csv_cell
from backend.winding_ac_loss import NO_WIRE_REASON

CALIBRATION_WARNING = "One multiplier cannot identify several uncertain heat paths; fitting does not grant qualification."
# A speed with no result keeps its map point for the record, but these values
# are what a held speed reports, so the exports leave them out.
WITHHELD_POINT_VALUES = ("torque_Nm", "winding_temperature_C", "magnet_temperature_C")
NOT_REPORTED = "Not reported: this speed has no result; its status_reason says why."
# Every saved version starts the verification_reason of a direct solve that ran
# to the comparison with these words, whether it passed or missed a band. A FAIL
# without them is a direct solve that raised. The status_reason sentence added
# for that case changed between versions, so it is not used.
DIRECT_COMPARISON = "Direct limiting-point comparison"
READ_AS_UNAVAILABLE = ("Read as unavailable: an earlier coilEM build saved this speed as a result "
                       "although its direct solve could not run. Saved value: ")


def thermal_run_losses(config, summary, iron):
    """Use the point's recorded loss breakdown when available, including older saved runs."""
    from backend.loss_breakdown import operating_point_losses
    from backend.models import LossTable
    from backend.models.winding_ac import WindingAcLoss
    from backend.winding_resistance import winding_resistance

    table = LossTable.from_summary(summary)
    if table is not None:
        return winding_resistance(config), table

    ac = summary.get("winding_ac_loss")
    return operating_point_losses(
        config, float(summary["avg_torque_Nm"]), iron, rotor_iron_loss=run_rotor_iron_loss(summary),
        winding_ac=WindingAcLoss.model_validate(ac) if ac is not None else None,
    )


def run_rotor_iron_loss(summary: dict):
    """The rotor iron loss an electromagnetic run calculated, or None when it has none to give.

    A run without the rotor-loss analysis, or one whose rotor loss is
    unavailable, heats the rotor only by heat transfer, as before.
    """
    from backend.models import RotorIronLoss

    rotor = summary.get("rotor_iron_loss")
    if not isinstance(rotor, dict):
        return None
    try:
        record = RotorIronLoss.model_validate(rotor)
    except ValueError:
        return None
    return record if record.status != "unavailable" and record.rotor_iron_loss_W is not None else None


def rotor_loss_scope_note(summary: dict) -> str | None:
    """Explain the heat balance when the electromagnetic run reports rotor iron loss."""
    record = run_rotor_iron_loss(summary)
    if record is None:
        reported = summary.get("rotor_iron_loss")
        watts = reported.get("rotor_iron_loss_W") if isinstance(reported, dict) else None
        if type(watts) in (int, float) and math.isfinite(watts):
            # A number is there but its record is incomplete (an older or hand-made result): say it was left out.
            return (f"The electromagnetic run reports {watts:.4g} W of rotor iron loss, but its record is incomplete, "
                    "so it is not included as heat. Enter it as added rotor heat to include it.")
        return None
    return (f"The electromagnetic run calculated {record.rotor_iron_loss_W:.4g} W of rotor iron loss. "
            "It is included as heat in the rotor steel.")


def direct_solve_failed(point) -> bool:
    """Whether the direct solve of this limiting point raised instead of reaching its comparison."""

    return (isinstance(point, dict) and point.get("verification_status") == "FAIL"
            and not str(point.get("verification_reason") or "").startswith(DIRECT_COMPARISON))


def read_rating_row(row):
    """A torque-curve speed as this version records it.

    Earlier builds left a speed whose direct solve raised ``experimental``,
    so it counted as held. Such a row is read as a new run saves it:
    unavailable, with the reason new runs give. Any other row is returned as is,
    including a completed direct solve that only missed a comparison band.
    """

    point = row.get("point") or {}
    if not direct_solve_failed(point) or "unavailable" in (row.get("status"), point.get("status")):
        return row
    detail = str(point.get("verification_reason") or "").strip() or "no reason was saved"
    reason = f"A direct solve at this point could not run ({detail}), so the value read from the maps is not reported."
    return {**row, "status": "unavailable", "status_reason": reason,
            "point": {**point, "status": "unavailable", "status_reason": reason,
                      "verification_reason": "Direct limiting-point solve failed: " + detail}}


def rating_row_held(row) -> bool:
    """A speed holds a torque only when neither the search nor its direct solve rejected it."""

    row = read_rating_row(row)
    point = row.get("point") or {}
    return row.get("status") != "unavailable" and point.get("status") != "unavailable" and point.get("torque_Nm") is not None


_AS_SAVED = object()  # A value the export reads as it was saved.


def _is_rating_row(value) -> bool:
    return isinstance(value, dict) and {"speed_rpm", "limiting_constraint", "point"} <= value.keys()


def thermal_csv_rows(record, prefix="thermal"):
    """Flatten every value, including node reasons, convergence and calibration."""

    # A compound unit comes before the shorter one its name ends with: rotor_to_bearing_K_W is in K/W, not W.
    units = (("_m2K_W", "m2 K/W"), ("_W_m2K", "W/(m2 K)"), ("_W_mK", "W/(m K)"), ("_K_W", "K/W"),
             ("_rms_A", "A rms"), ("_per_K", "1/K"), ("_ohm", "ohm"), ("_mm", "mm"), ("_pct", "%"), ("_Hz", "Hz"),
             ("_C", "C"), ("_K", "K"), ("_W", "W"), ("_A", "A peak"),
             ("_rpm", "rpm"), ("_Nm", "N m"), ("_V", "V peak"))

    def unit_of(path):
        return next((unit for suffix, unit in units if path.endswith(suffix)), "")

    def walk(value, path, withheld=(), saved=_AS_SAVED):
        """``withheld`` names this dict's values that are left out of the export.

        ``saved`` is the saved counterpart of a value read differently (see
        :func:`read_rating_row`); a cell that differs from it keeps the saved value as its reason.
        """
        if isinstance(value, dict):
            if _is_rating_row(value) and (read := read_rating_row(value)) is not value:
                value, saved = read, value
            rejected = _is_rating_row(value) and not rating_row_held(value)
            for key, child in sorted(value.items()):
                child_path = f"{path}.{key}" if path else key
                if key == "running_map" and child:
                    # One numbered sample per point, as the as-solved efficiency map has them.
                    from backend.running_map_report import running_map_csv_rows

                    yield from running_map_csv_rows(child)
                    continue
                if key in withheld and not isinstance(child, (dict, list)):
                    yield [prefix, literal_csv_cell(child_path), unit_of(child_path), "", NOT_REPORTED]
                else:
                    yield from walk(child, child_path, WITHHELD_POINT_VALUES if rejected and key == "point" else (),
                                    saved.get(key, _AS_SAVED) if isinstance(saved, dict) else _AS_SAVED)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                yield from walk(child, f"{path}[{index}]")
        else:
            reason = CALIBRATION_WARNING if path.endswith(".calibration_multiplier") else ""
            if saved is not _AS_SAVED and saved != value:
                reason = literal_csv_cell(READ_AS_UNAVAILABLE + str(saved))
            yield [prefix, literal_csv_cell(path), unit_of(path), literal_csv_cell("" if value is None else value), reason]
    yield from walk(record, "")


# The rows of the app's card (frontend/src/public/runningPoint.ts), so the PDF, the CSV and the app read the same.
RUNNING_LOSS_ROWS = (
    ("copper_stack", "Copper, stack", "copper loss in the stack"),
    ("copper_end_turns", "Copper, end turns", "copper loss in the end turns"),
    ("winding_ac", "Winding, AC loss", "AC loss of the winding"),
    ("stator_iron", "Stator iron", "stator iron loss"),
    ("rotor_iron", "Rotor iron", "rotor iron loss"),
    ("magnets", "Magnets, eddy current", "magnet loss"),
    ("mechanical", "Mechanical", "mechanical loss"),
)
RUNNING_POINT_TITLE = "Efficiency at running temperature"


def report_styles():
    """The body text and the heading blue of the run report, for the thermal pages in it."""

    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    body.fontSize = 8
    body.leading = 11
    body.spaceBefore = 3
    styles["Heading3"].keepWithNext = True
    for name in ("Heading2", "Heading3"):
        styles[name].textColor = colors.HexColor("#1E40AF")
    styles["Heading3"].fontName = "Helvetica-Bold"
    styles["Heading3"].fontSize = 10.5
    return styles


def report_table(headers, rows, widths):
    """A table of paragraphs in the run report's colours."""

    result = Table([headers, *rows], colWidths=widths, repeatRows=1)
    result.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#CFDCEE")),
                                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#1E40AF")),
                                ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return result


def _loss_W(point, key):
    return next((part.get("loss_W") for part in ((point or {}).get("loss_table") or {}).get("parts", []) if part.get("key") == key), None)


def loss_sum_label(*tables, whole="Total loss"):
    """What the sum of the losses is called, for one loss table or for several side by side.

    It is only what is known as soon as a loss that belongs to the run has no number in one of them. A loss
    nobody asked for is not missing, and nobody asked for the AC loss of a winding without a wire.
    The app has the same rule (missingLosses in frontend/src/public/lossTable.ts).
    """

    missing = any(part.get("status") == "unavailable" and not (part.get("key") == "winding_ac" and part.get("status_reason") == NO_WIRE_REASON)
                  for table in tables if table for part in table["parts"])
    return "Known loss subtotal" if missing else whole


def _no_efficiency_reason(point):
    """Why this column has no efficiency, as recorded with its losses."""

    return ((point or {}).get("loss_table") or {}).get("efficiency_status_reason") or ""


def running_point_no_efficiency_reason(record):
    """Why there is no efficiency at running temperature, or None when there is one."""

    running = record.get("running")
    if running and running.get("efficiency_pct") is not None:
        return None
    return _no_efficiency_reason(running) or record["status_reason"]


def running_point_rows(record):
    """``(field, label, unit, as solved, running)`` for one run at its own temperatures.

    The loss that neither column has is left out here and named by :func:`running_point_left_out`.
    """

    entered, running = record["entered"], record.get("running") or {}
    rows = [("winding_temperature_C", "Winding temperature", "C"), ("magnet_temperature_C", "Magnet temperature", "C"),
            ("shaft_torque_Nm", "Shaft torque", "N m"), ("shaft_power_W", "Shaft power", "W")]
    values = [(field, label, unit, entered.get(field), running.get(field)) for field, label, unit in rows]
    for key, label, _ in RUNNING_LOSS_ROWS:
        pair = _loss_W(entered, key), _loss_W(running, key)
        if pair != (None, None):
            values.append((f"{key}_loss_W", label, "W", *pair))
    tables = entered["loss_table"], running.get("loss_table") or {}
    values.append(("total_loss_W", loss_sum_label(*tables, whole="Total losses"), "W", *(table.get("total_loss_W") for table in tables)))
    return [*values, ("input_power_W", "Input power", "W", entered.get("input_power_W"), running.get("input_power_W")),
            ("efficiency_pct", "Efficiency", "%", entered.get("efficiency_pct"), running.get("efficiency_pct"))]


def running_point_left_out(record) -> list[str]:
    """The losses neither column counts, in words. A blank mechanical loss is the user's own zero and is not one of them."""

    return [name for key, _, name in RUNNING_LOSS_ROWS
            if key != "mechanical" and _loss_W(record["entered"], key) is None and _loss_W(record.get("running"), key) is None]


def running_point_columns(record) -> tuple[str, str]:
    """The two columns' names. A run solved warmer than it runs, or than its surroundings, is not called cold."""

    entered, running = record["entered"], record.get("running")
    fields = ("winding_temperature_C", "magnet_temperature_C")
    if running:
        cold = all(running[field] > entered[field] for field in fields)
    else:
        ambient = (record.get("inputs") or {}).get("ambient_C")
        cold = ambient is not None and all(entered[field] <= ambient for field in fields)
    return ("As solved (cold)", "Running (warmed up)") if cold else ("As solved", "Running")


def _change(unit, solved, running):
    """Running against as solved: in points for the efficiency, in percent for the rest, and nothing for a temperature."""

    if unit == "C" or solved is None or running is None:
        return ""
    if unit == "%":
        return f"{running - solved:+.1f} points"
    if not solved:
        return ""
    percent = (running / solved - 1) * 100
    return "0%" if abs(percent) < 0.05 else f"{percent:+.1f}%"


def running_point_story(record, *, heading=None):
    """The run as solved and at its own temperatures, side by side, as the app's card has them."""

    styles = report_styles()

    def text(value):
        return Paragraph(escape(str(value)), styles["BodyText"])

    def cell(unit, value):
        if value is None:
            return "-"
        return f"{value:.1f}" if unit in ("C", "%") else number(value)

    without = running_point_no_efficiency_reason(record)
    opening = [heading(RUNNING_POINT_TITLE) if heading else Paragraph(RUNNING_POINT_TITLE, styles["Heading2"]),
               text(f"Experimental: {record['status_reason']}" if without is None else f"No efficiency at running temperature: {without}")]
    # Without any value at running temperature there is one column, not a column of dashes.
    columns = 4 if record.get("running") else 2
    rows = [[text(f"{label} ({unit})"), *(text(cell(unit, value)) for value in (solved, running)),
             text(_change(unit, solved, running))][:columns] for _, label, unit, solved, running in running_point_rows(record)]
    headers = [text(value) for value in ("Same current and speed", *running_point_columns(record), "Change")][:columns]
    widths = [68 * mm, 35 * mm, 35 * mm, 35 * mm] if columns == 4 else [68 * mm, 105 * mm]
    left_out = running_point_left_out(record)
    mesher = [text(record["mesher_note"])] if record.get("mesher_note") else []
    return [Spacer(1, 4 * mm), KeepTogether([*opening, report_table(headers, rows, widths), *mesher]),
            text((f"Left out{' of both columns' if columns == 4 else ''}: {', '.join(left_out)}. " if left_out else "")
                 + "The running temperatures come from the entered cooling. They have not been compared with a measured motor."),
            *(text(note) for note in record.get("notes", []))]


def running_point_csv_rows(record, section="running_temperature"):
    """The columns of :func:`running_point_rows` as ``as_solved.*`` and ``running.*``, with the reason for an empty value."""

    def row(field, unit, value, reason=""):
        return [section, field, unit, literal_csv_cell("" if value is None else value), literal_csv_cell(reason)]

    yield row("state", "", record["state"])
    yield row("status", "", record["status"])
    yield row("status_reason", "", record["status_reason"])
    yield row("speed_rpm", "rpm", record["speed_rpm"])
    yield row("phase_current_rms_A", "A rms", record["phase_current_rms_A"])
    yield row("field_solves", "", record.get("field_solves"))
    for column, index, point, otherwise in (("as_solved", 3, record["entered"], ""), ("running", 4, record.get("running"), record["status_reason"])):
        for values in running_point_rows(record):
            own = _no_efficiency_reason(point) if values[0] == "efficiency_pct" else ""
            yield row(f"{column}.{values[0]}", values[2], values[index], (own or otherwise) if values[index] is None else "")
    if record.get("mesher_note"):
        yield row("mesher_note", "", record["mesher_note"])
    for name in running_point_left_out(record):
        yield row("left_out", "", name)
    for key, value in sorted((record.get("inputs") or {}).items()):
        yield from thermal_csv_rows({"input": {key: value}}, section)
    for note in record.get("notes", []):
        yield row("note", "", note)


DRIVE_LIMIT_ROWS = (("dc_bus_V", "DC bus", "V"), ("modulation_index_max", "Highest modulation index", ""),
                    ("peak_current_A", "Peak current limit", "A peak"), ("continuous_current_A", "Continuous current limit", "A peak"),
                    ("max_speed_rpm", "Highest speed", "rpm"))


def number(value):
    """A recorded number for a reader: four significant figures, whole above 10,000, no exponent."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "Unavailable" if value is None else str(value)
    return f"{value:.0f}" if 1e4 <= abs(value) < 1e15 else f"{value:.4g}"


def speed(value):
    return f"{value:.0f}" if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)


def missing_speed_label(reason: str) -> str:
    """Why a speed has no torque, in a few words: the app's table uses the same (ThermalPanel.tsx missingSpeedLabel)."""
    first = reason.split("; ")[0]
    for pattern, label in (("A direct solve at this point", "Not confirmed by the direct solve"),
                           ("below the cold map", "Magnets colder than the cold map"),
                           ("above the hot map", "Magnets hotter than the hot map"),
                           ("outside the two solved maps", "Magnets outside the solved maps"),
                           ("outside -50 to 250", "Too hot with this cooling"),
                           ("No stable thermal equilibrium", "No stable temperature"),
                           ("AC loss of the winding is unknown", "AC loss of the winding unknown"),
                           ("missing temperature limit", "A part has no temperature limit"),
                           ("temperature: ", "Past a temperature limit at any current"),
                           ("No positive feasible torque", "No torque within the limits"),
                           ("voltage", "Past the voltage limit at any current"),
                           ("cancel", "Cancelled")):
        if pattern.lower() in first.lower():
            return label
    # A reason without a short label is given in its own words: "No result" alone explains nothing.
    return first.strip().rstrip(".") or "No result"


def limit_label(constraint) -> str:
    """'current: drive continuous' as 'Current (drive continuous)', 'temperature: end_winding' as 'Temperature (end winding)'."""
    kind, _, detail = str(constraint or "").partition(": ")
    return f"{kind.capitalize()} ({detail.replace('_', ' ')})" if detail else kind.capitalize() or "-"


def check_label(status) -> str:
    return {"PASS": "Agrees", "FAIL": "Differs", "NOT_COMPARED": "Not compared"}.get(status, str(status))


def coupling_rows(record):
    """The temperature iteration in two rows: its settings, and how many steps the held speeds took."""
    coupling = record.get("coupling") or {}
    rows = []
    if coupling:
        rows.append(["Temperature iteration", f"to {number(coupling.get('tolerance_K'))} K, at most {number(coupling.get('max_iterations'))} "
                                              f"steps, relaxation {number(coupling.get('relaxation'))}"])
    steps = [(row.get("point") or {}).get("iterations") for row in record.get("points", []) if rating_row_held(row)]
    steps = [value for value in steps if isinstance(value, int) and not isinstance(value, bool)]
    if steps:
        rows.append(["Steps taken by the held speeds", str(steps[0]) if min(steps) == max(steps) else f"{min(steps)} to {max(steps)}"])
    return rows


def thermal_story(record, *, rating=False, figure=None, heading=None, show_inputs=True):
    """The thermal pages of a report.

    ``figure`` is drawn under the status line (the run report's part heat map).
    ``heading`` builds a section heading from its title, so the pages take the
    headings of the report they are part of. ``show_inputs=False`` leaves the
    inputs table out, for a second thermal section that used the same inputs.
    """
    styles = report_styles()
    body = styles["BodyText"]

    def text(value):
        if isinstance(value, float):
            # Four significant figures, and never an exponent for a size people read as a
            # whole number: 12,000 rpm is 12000, not 1.2e+04.
            value = f"{value:.0f}" if 1e4 <= abs(value) < 1e15 else f"{value:.4g}"
        if isinstance(value, str):
            value = value.replace("NOT_COMPARED", "Not compared")
        return Paragraph(escape(str(value if value is not None else "Unavailable")), body)

    def table(headers, rows, widths):
        return report_table([text(cell) for cell in headers], [[text(cell) for cell in row] for row in rows], widths)

    title = "Thermally limited torque" if rating else "Steady-state thermal estimate"
    opening = [heading(title) if heading else Paragraph(title, styles["Heading2"]),
               text(record.get("status", "unavailable") + ": " + record.get("status_reason", "No record"))]
    if figure is not None and not rating:
        opening += [figure, text("Each part is drawn in the colour of its estimated temperature. Parts outside this cross-section "
                                 "(end winding, housing or mount, bearings) are in the table below.")]
    # The heading stays with what it introduces.
    story = [Spacer(1, 4 * mm), KeepTogether(opening)]
    if rating:
        # Read each speed as this version records it, so an older record says what a new one would.
        points = [read_rating_row(row) for row in record.get("points", [])]
        held = [rating_row_held(row) for row in points]
        # The curve ends at the first speed with no result: that speed is shown with its reason, and the
        # speeds above it are counted, not listed. The CSV has every speed.
        last_held = max((index for index, value in enumerate(held) if value), default=-1)
        shown, beyond = points[:last_held + 2], points[last_held + 2:]
        rows = []
        for row, is_held in zip(shown, held):
            point = row.get("point") or {}
            # A rejected speed does not show the numbers it was rejected for.
            values = [point.get(name) for name in WITHHELD_POINT_VALUES] if is_held else ["-"] * 3
            rows.append([speed(row["speed_rpm"]), *values,
                         limit_label(row.get("limiting_constraint")) if is_held else missing_speed_label(str(row.get("status_reason") or "")),
                         check_label(point.get("verification_status", "NOT_COMPARED")) if is_held else "-"])
        story.append(table(["Speed (rpm)", "Torque (N m)", "Winding (C)", "Magnets (C)", "Limited by", "Direct solve"], rows,
                           [22*mm, 24*mm, 24*mm, 24*mm, 52*mm, 27*mm]))
        if beyond:
            story.append(text(f"The {len(beyond)} speeds above it, {speed(beyond[0]['speed_rpm'])} to {speed(beyond[-1]['speed_rpm'])} rpm, "
                              "have no result either. The CSV lists every speed with its reason."))
        elif shown:
            story.append(text("The CSV lists the detailed checks for each speed."))
        for row in shown:
            if row.get("user_magnet_case"):
                case = row["user_magnet_case"]
                story.append(text(f"{speed(row['speed_rpm'])} rpm with magnets at {number(case.get('magnet_temperature_C'))} C: "
                                  f"{number(case.get('torque_Nm'))} N m; {case.get('status')}: {case.get('status_reason')}"))
        if record.get("running_map"):
            from backend.running_map_report import running_map_story

            story.extend(running_map_story(record))
    else:
        rotor = record.get("rotor_heating")
        if rotor:
            story.append(Paragraph("Rotor and magnet heating scope", styles["Heading3"]))
            story.append(text({"heat_transfer_only": "Heat transfer only at rotor/magnets.",
                               "heat_transfer_plus_magnet_loss": "Includes the run's magnet eddy-current loss.",
                               "heat_transfer_plus_rotor_iron_loss":
                                   "Heat transfer plus the run's calculated rotor iron loss and any supplied heat."}
                              .get(rotor["basis"], "Heat transfer plus supplied heat at rotor/magnets.")))
            story.append(text(rotor["status_reason"]))
            if rotor.get("internal_loss_status") == "not_modelled":
                story.append(text("Rotor and magnet internal losses are omitted, not known to be zero."))
            calculated = rotor.get("rotor_iron_loss_W") or 0
            story.append(text((f"Calculated rotor iron loss: {calculated:.4g} W; " if calculated else "")
                              + f"Additional rotor/magnet heat: {rotor['additional_heat_W']:.4g} W; "
                              f"mechanical heat assigned to rotor: {rotor['mechanical_heat_to_rotor_W']:.4g} W. "
                              "Margins apply only to this scenario."))
        feedback = record.get("copper_feedback")
        if feedback:
            story.append(Paragraph("Copper-temperature feedback", styles["Heading3"]))
            story.append(text(f"{feedback['status']}: {feedback['status_reason']}"))
            story.append(text("These thermal losses are separate from the original EM-run loss and efficiency summary."))
            story.append(table(["Quantity", "Recorded value"], [
                ["Copper loss at 20 C (W)", feedback["reference_copper_loss_W"]],
                ["Equilibrium copper loss (W)", feedback["copper_loss_W"]],
                ["Active / end winding loss (W)", f"{feedback['copper_active_loss_W']:.4g} / {feedback['copper_end_winding_loss_W']:.4g}"],
                ["Phase current (A rms)", feedback["phase_current_rms_A"]],
                ["Effective phase resistance (ohm)", feedback["phase_resistance_ohm"]],
                ["Wire source", feedback["wire_source"]],
                ["Method", feedback["method"]],
                ["Temperature consistency residual (K)", feedback["temperature_residual_K"]],
            ], [80*mm, 93*mm]))
        elif record.get("status") == "experimental" and record.get("nodes"):
            story.append(text("Saved estimate uses fixed copper losses; recompute to include temperature feedback."))
        rows = [[name, node.get("temperature_C"), node.get("margin_K"), node.get("status"), node.get("status_reason")]
                for name, node in record.get("nodes", {}).items()]
        story.append(table(["Node", "Temp C", "Margin K", "Status", "Reason"], rows,
                           [28*mm, 20*mm, 20*mm, 25*mm, 80*mm]))
        story.append(text("Hottest material node: " + str(record.get("hottest_node"))))
        story.append(text("Zero-extra-rotor-heat sensitivity: " + json.dumps(record.get("baseline_without_extra_rotor_C"))))
    if rating:
        limits = record.get("limits") or {}
        story.append(Paragraph("Drive limits and search", styles["Heading3"]))
        story.append(table(["Setting", "Recorded value"], [
            *[[label, f"{number(limits[key])} {unit}".strip()] for key, label, unit in DRIVE_LIMIT_ROWS if limits.get(key) is not None],
            ["Control", {"mtpa": "Maximum torque per ampere", "least_loss": "Least loss"}.get(record.get("control"), record.get("control"))],
            *coupling_rows(record),
        ], [68*mm, 105*mm]))
    if not show_inputs:
        for note in record.get("notes", []):
            story.append(text(note))
        return story
    story.append(Paragraph("Cooling, limits and calibration inputs", styles["Heading3"]))
    story.append(table(["Input", "Recorded value"], [[key, (f"{value}. {CALIBRATION_WARNING}" if key == "calibration_multiplier"
        else json.dumps(value) if isinstance(value, (dict, list)) else value)]
        for key, value in record.get("inputs", {}).items()], [68*mm, 105*mm]))
    for note in record.get("notes", []):
        story.append(text(note))
    return story
