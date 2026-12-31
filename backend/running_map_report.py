"""The running-temperature efficiency map for scripts, the CSV and the PDF, as the app's chart shows it.

A point has an efficiency only when its temperatures settled within every
limit and the direct solve of its speed did not fail. Every other point says
why it has none. The app's chart is RunningEfficiencyChart.tsx.
"""

from __future__ import annotations

import re
from typing import Any, Iterator, Mapping
from xml.sax.saxutils import escape

from backend.export_safety import literal_csv_cell
from backend.thermal_reporting import RUNNING_LOSS_ROWS, check_label, number, rating_row_held, report_styles, report_table, speed

MAP_COLUMNS: tuple[str, ...] = ("speed_rpm", "torque_Nm", "state", "efficiency_pct", "winding_C", "magnets_C", "current_peak_A",
                                "current_angle_deg", "shaft_power_W", "input_power_W", "total_loss_W", "direct_solve", "reason")
CSV_SECTION = "running_efficiency_map"
_CSV_FIELDS = (("speed_rpm", "speed", "rpm"), ("torque_Nm", "torque", "N m"), ("state", "state", ""), ("efficiency_pct", "efficiency", "%"),
               ("winding_C", "winding_temperature", "C"), ("magnets_C", "magnet_temperature", "C"), ("current_peak_A", "current_peak", "A peak"),
               ("current_angle_deg", "current_angle", "deg"), ("shaft_power_W", "shaft_power", "W"), ("input_power_W", "input_power", "W"),
               ("total_loss_W", "total_loss", "W"), ("direct_solve", "direct_solve", ""), ("reason", "reason", ""))
SHORT_TIME = ("overheats", "above_continuous_current")
STATE_LABELS = {"settled": "Settled", "overheats": "Short-time only", "above_continuous_current": "Short-time only",
                "not_converged": "Not settled", "outside_maps": "Outside the solved maps", "unavailable": "No operating point"}
_REASONS_SHOWN = 8


def _missing_reasons(rows: list[dict[str, Any]]) -> list[tuple[int, str, str]]:
    """``(points, what they are, reason)`` for the points without an efficiency, the most common first.

    Reasons that differ only in their numbers are one line, without the sentences whose numbers differ.
    """

    groups: dict[tuple[str, str], list[list[str]]] = {}
    for row in rows:
        if row["efficiency_pct"] is None:
            label = ("Not confirmed" if row["direct_solve"] == "FAIL" and row["state"] == "settled"
                     else STATE_LABELS.get(row["state"], str(row["state"])))
            sentences = re.split(r"(?<=\.)\s+(?=[A-Z])", row["reason"])
            groups.setdefault((label, re.sub(r"\d+(\.\d+)?", "#", row["reason"])), []).append(sentences)
    lines = [(len(members), label, " ".join(same[0] for same in zip(*members) if len(set(same)) == 1) or " ".join(members[0]))
             for (label, _), members in groups.items()]
    return sorted(lines, key=lambda line: -line[0])


def _confirmed(cell: Mapping[str, Any], column: Mapping[str, Any]) -> bool:
    return cell.get("state") == "settled" and column.get("direct_check") != "FAIL"


def _cells(running_map: Mapping[str, Any]) -> Iterator[tuple[Mapping[str, Any], float, Mapping[str, Any]]]:
    torques = running_map.get("torque_Nm") or []
    for column in running_map.get("columns") or []:
        for torque, cell in zip(torques, column.get("cells") or []):
            yield column, torque, cell


def running_map_rows(running_map: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """One flat row for each speed and torque of the map, with the reason where there is no efficiency.

    ``torque_Nm`` is the electromagnetic torque the point was asked for. The
    powers and losses are given only where they hold: at a short-time point
    they would change as the motor heats, and a failed direct solve does not
    confirm them.
    """

    rows = []
    for column, torque, cell in _cells(running_map or {}):
        confirmed = _confirmed(cell, column)
        efficiency = cell.get("efficiency_pct") if confirmed else None
        rows.append({
            "speed_rpm": column.get("speed_rpm"), "torque_Nm": torque, "state": cell.get("state"), "efficiency_pct": efficiency,
            "winding_C": cell.get("winding_temperature_C"), "magnets_C": cell.get("magnet_temperature_C"),
            "current_peak_A": cell.get("current_peak_A"), "current_angle_deg": cell.get("gamma_deg"),
            "shaft_power_W": cell.get("shaft_power_W") if confirmed else None,
            "input_power_W": cell.get("input_power_W") if confirmed else None,
            "total_loss_W": (cell.get("loss_table") or {}).get("total_loss_W") if confirmed else None,
            "direct_solve": column.get("direct_check"),
            "reason": None if efficiency is not None else str(cell.get("reason") or ""),
        })
    return rows


def best_running_efficiency(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The row with the highest efficiency, or None when no point has one."""

    return max((row for row in rows if row["efficiency_pct"] is not None), key=lambda row: row["efficiency_pct"], default=None)


def running_map_csv_rows(running_map: Mapping[str, Any]) -> Iterator[list[Any]]:
    """The map in the CSV: every value of one point has the same sample index, as in the as-solved efficiency map."""

    def row(field, unit, value, index=""):
        return [CSV_SECTION, field, unit, literal_csv_cell(value), index]

    yield row("status", "", running_map.get("status"))
    for index, (values, (column, _, cell)) in enumerate(zip(running_map_rows(running_map), _cells(running_map), strict=True)):
        for key, field, unit in _CSV_FIELDS:
            if values[key] not in (None, ""):
                yield row(field, unit, values[key], index)
        if _confirmed(cell, column):
            losses = {part.get("key"): part.get("loss_W") for part in (cell.get("loss_table") or {}).get("parts") or []}
            for key, *_ in RUNNING_LOSS_ROWS:
                if losses.get(key) is not None:
                    yield row(f"{key}_loss", "W", losses[key], index)
    for index, note in enumerate(running_map.get("notes") or []):
        yield row("note", "", note, index)


def running_map_figure(rating: Mapping[str, Any]):
    """The map with the continuous torque over it, in the colours of the report's as-solved efficiency map."""

    from reportlab.graphics.shapes import Line, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    from backend.performance_report import _NAVY, _SLATE, _band_color, _Chart, efficiency_bands

    class MapChart(_Chart):
        WIDTH, HEIGHT, TOP = 173 * mm, 82 * mm, 18 * mm  # As wide as the thermal tables.

    running_map = rating["running_map"]
    rows = running_map_rows(running_map)
    speeds = [column["speed_rpm"] for column in running_map["columns"]]
    torques = running_map["torque_Nm"]
    held = [(row["speed_rpm"], row["point"]["torque_Nm"]) if rating_row_held(row) else None for row in rating.get("points") or []]
    step_rpm = speeds[1] - speeds[0] if len(speeds) > 1 else speeds[0]
    step_Nm = torques[1] - torques[0] if len(torques) > 1 else torques[0]
    chart = MapChart("Over speed and torque", str(running_map.get("status") or ""), "Speed (rpm)", "Electromagnetic torque (N m)",
                     (0.0, speeds[-1] + step_rpm / 2), (0.0, max([torques[-1] + step_Nm / 2, *(point[1] for point in held if point)])))
    width, height = chart.x(step_rpm) - chart.x(0.0), chart.y(step_Nm) - chart.y(0.0)
    bands = efficiency_bands([row["efficiency_pct"] for row in rows if row["efficiency_pct"] is not None])
    fill, hatch, none = colors.HexColor("#FFE5B6"), colors.HexColor("#AD620C"), colors.HexColor("#E2E8F0")

    def cell(x, y, w, h, row):
        short = row["state"] in SHORT_TIME
        color = fill if short else none if row["efficiency_pct"] is None else _band_color(row["efficiency_pct"], bands)
        chart.drawing.add(Rect(x, y, w, h, fillColor=color, strokeColor=colors.white, strokeWidth=0.3))
        if short:
            chart.drawing.add(Line(x, y, x + w, y + h, strokeColor=hatch, strokeWidth=0.5))

    for row in rows:
        cell(chart.x(row["speed_rpm"]) - width / 2, chart.y(row["torque_Nm"]) - height / 2, width, height, row)
    # A speed that holds no torque breaks the line, as in the app.
    part: list[tuple[float, float]] = []
    for point in [*held, None]:
        if point is not None:
            part.append(point)
            continue
        xs, ys = [x for x, _ in part], [y for _, y in part]
        chart.line(xs, ys, _NAVY, width=2.6)
        chart.line(xs, ys, colors.white, width=1.1)
        part = []

    def legend_text(x, y, value):
        chart.drawing.add(String(x, y, value, fontName="Helvetica", fontSize=6, fillColor=_SLATE))

    floor, top, step = bands
    y = chart.HEIGHT - 10.5 * mm
    x = 0.0
    if any(row["efficiency_pct"] is not None for row in rows):
        for index in range(int(round((top - floor) / step))):
            start = floor + index * step
            chart.drawing.add(Rect(x, y, 5.5 * mm, 2.4 * mm, fillColor=_band_color(start, bands), strokeColor=None))
            if index % 2 == 0:
                legend_text(x, y + 3 * mm, f"{start:g}")
            x += 5.5 * mm
        legend_text(x + mm, y + 0.3 * mm, f"{top:g}%")
        x += 11 * mm
    for label, row in (("Short-time only", {"state": "overheats", "efficiency_pct": None}), ("No efficiency", {"state": "", "efficiency_pct": None})):
        cell(x, y, 5.5 * mm, 2.4 * mm, row)
        legend_text(x + 6.5 * mm, y + 0.3 * mm, label)
        x += 27 * mm
    for color, thick in ((_NAVY, 2.6), (colors.white, 1.1)):
        chart.drawing.add(Line(x, y + 1.2 * mm, x + 5.5 * mm, y + 1.2 * mm, strokeColor=color, strokeWidth=thick))
    legend_text(x + 6.5 * mm, y + 0.3 * mm, "Continuous torque")
    return chart.drawing


def running_map_story(rating: Mapping[str, Any]) -> list[Any]:
    """The map's page: the chart, the best point of each speed, and why other points have no efficiency."""

    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, Spacer

    running_map = rating.get("running_map") or {}
    rows = running_map_rows(running_map)
    if not rows:
        return []
    styles = report_styles()

    def text(value):
        return Paragraph(escape(str(value)), styles["BodyText"])

    def degrees(value):
        return "-" if value is None else f"{value:.1f}"

    def table(headers, body, widths):
        return report_table([text(value) for value in headers], [[text(value) for value in line] for line in body], widths)

    best = best_running_efficiency(rows)
    lead = ("No point of this map has an efficiency." if best is None else
            f"Best efficiency {best['efficiency_pct']:.1f}% at {number(best['torque_Nm'])} N m and {speed(best['speed_rpm'])} rpm, "
            f"with the winding at {degrees(best['winding_C'])} C and the magnets at {degrees(best['magnets_C'])} C.")
    story: list[Any] = [KeepTogether([Paragraph("Efficiency at running temperature", styles["Heading3"]), running_map_figure(rating), text(lead)])]
    by_speed = []
    for column in running_map["columns"]:
        top = best_running_efficiency([row for row in rows if row["speed_rpm"] == column["speed_rpm"]])
        by_speed.append([speed(column["speed_rpm"]), "-" if column.get("continuous_torque_Nm") is None else number(column["continuous_torque_Nm"]),
                         *((f"{top['efficiency_pct']:.1f}", number(top["torque_Nm"]), degrees(top["winding_C"]), degrees(top["magnets_C"]))
                           if top else ("-",) * 4), check_label(column.get("direct_check"))])
    story += [Spacer(1, 2 * mm), table(
        ["Speed (rpm)", "Continuous torque (N m)", "Highest efficiency (%)", "At torque (N m)", "Winding (C)", "Magnets (C)", "Direct solve"],
        by_speed, [20 * mm, 29 * mm, 28 * mm, 24 * mm, 22 * mm, 23 * mm, 27 * mm])]
    missing = _missing_reasons(rows)
    if missing:
        story += [Spacer(1, 4 * mm), table(["Points", "Without an efficiency", "Reason"], missing[:_REASONS_SHOWN], [16 * mm, 37 * mm, 120 * mm])]
        rest = sum(count for count, *_ in missing[_REASONS_SHOWN:])
        story.append(text((f"{rest} more points have other reasons. " if rest else "")
                          + "The CSV lists every point with its values or its reason."))
    story.extend(text(note) for note in running_map.get("notes") or [])
    return story
