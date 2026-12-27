"""Benchmark 2.0 as a PDF: each motor's values with its back-EMF, cogging torque and torque curves.

One page per motor: a picture of the motor, the tables of the Markdown report
and, under them, what the solves computed along the rotor sweep. The values and
curves are a run's own, so the pages hold what those hold: coilEM's own results,
with no reference value and no verdict. The picture is the motor's fixture as
coilEM draws it for the mesher.
"""

from __future__ import annotations

import io
import math

from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import FILL_EVEN_ODD, Drawing, Group, Line, Path, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.benchmark_suite import grid

PAGE = landscape(A4)
MARGIN = 12 * mm
WIDTH = PAGE[0] - 2 * MARGIN
INK = colors.HexColor("#191919")
MUTED = colors.HexColor("#666666")
RULE = colors.HexColor("#e2e2e2")
AXIS = colors.HexColor("#b8b8b8")
HEAD = colors.HexColor("#f4f4f4")
# One fixed colour per series, in an order that keeps neighbours apart for colour-blind readers.
SERIES = tuple(colors.HexColor(code) for code in
               ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"))
# A loaded operating point keeps its colour on every page: (legend label, colour).
POINT_SERIES = {
    "rated": ("Rated", SERIES[0]),
    "angle_30": ("30° current angle", SERIES[1]),
    "angle_60": ("60° current angle", SERIES[2]),
    "double_current": ("Twice the current", SERIES[3]),
    "magnet_100C": ("Magnets at 100 °C", SERIES[4]),
    "six_step": ("Six-step", SERIES[5]),
}
PHASES = (("phase_a_V", "Phase A"), ("phase_b_V", "Phase B"), ("phase_c_V", "Phase C"))
# The parts of a motor's picture: (key, name in the legend, colour). A coil side has the colour of its phase's back-EMF.
PARTS = (
    ("stator", "Stator steel", colors.HexColor("#c6cbd2")),
    ("rotor", "Rotor steel", colors.HexColor("#9ea5af")),
    ("phase_a", "Phase A", SERIES[0]),
    ("phase_b", "Phase B", SERIES[1]),
    ("phase_c", "Phase C", SERIES[2]),
    ("north", "Magnet, north", SERIES[7]),
    ("south", "Magnet, south", SERIES[6]),
)
PICTURE = 31 * mm
ANGLE_STEPS = (1, 2, 2.5, 5, 7.5, 10, 15, 30, 45, 60, 90, 180)
CHART_HEIGHT = 84 * mm

TITLE = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=INK, spaceAfter=7)
MOTOR = ParagraphStyle("motor", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=INK, spaceAfter=1)
HEADING = ParagraphStyle("heading", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=INK, spaceBefore=9, spaceAfter=3)
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12.5, textColor=INK, spaceAfter=4)
SMALL = ParagraphStyle("small", fontName="Helvetica", fontSize=7, leading=9, textColor=MUTED, spaceAfter=4)
FACTS = ParagraphStyle("facts", fontName="Helvetica", fontSize=8, leading=10.5, textColor=INK, spaceBefore=3, spaceAfter=3)
CELL = ParagraphStyle("cell", fontName="Helvetica", fontSize=6.6, leading=8, textColor=INK)
CELL_HEAD = ParagraphStyle("cell_head", parent=CELL, fontName="Helvetica-Bold")
CELL_NUMBER = ParagraphStyle("cell_number", parent=CELL, alignment=2)
CELL_HEAD_NUMBER = ParagraphStyle("cell_head_number", parent=CELL_HEAD, alignment=2)


def _text(value):
    """Text the built-in PDF fonts can draw, with the characters a paragraph reads as markup escaped."""

    plain = str(value).replace("→", "to").encode("cp1252", "replace").decode("cp1252")
    return plain.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _angle_end(angles):
    """Where the angle axis ends: the sweep's full window when it stops one step short of a multiple of 30°."""

    if len(angles) < 2:
        return angles[-1] if angles else 0.0
    after = angles[-1] + (angles[-1] - angles[-2])
    return round(after) if abs(after - 30 * round(after / 30)) < 1e-6 and after > 0 else angles[-1]


def _angle_ticks(end):
    step = next((candidate for candidate in ANGLE_STEPS if end / candidate <= 6 + 1e-9), end / 6)
    return [round(index * step, 6) for index in range(int(end / step + 1e-9) + 1)]


def _legend(drawing, x, y, width, series):
    """Line keys with their names in the text colour; wraps within the chart. Returns the height used."""

    row, left = 0, x
    for name, _, color in series:
        need = 6 * mm + stringWidth(name, "Helvetica", 6.5) + 4 * mm
        if left > x and left + need > x + width:
            row, left = row + 1, x
        top = y - row * 3.6 * mm
        drawing.add(Line(left, top + 0.8 * mm, left + 5 * mm, top + 0.8 * mm, strokeColor=color, strokeWidth=1.5, strokeLineCap=1))
        drawing.add(String(left + 6 * mm, top, name, fontName="Helvetica", fontSize=6.5, fillColor=MUTED))
        left += need
    return (row + 1) * 3.6 * mm


def _chart(drawing, x, width, title, series):
    """One line chart in ``drawing`` from ``x``: ``series`` is ``[(name, [(angle, value), ...], colour)]``."""

    top = CHART_HEIGHT - 4 * mm
    drawing.add(String(x, top, title, fontName="Helvetica-Bold", fontSize=8, fillColor=INK))
    used = _legend(drawing, x, top - 4.4 * mm, width, series) if len(series) > 1 else 0
    plot = LinePlot()
    plot.x, plot.y = x + 13 * mm, 10 * mm
    plot.width, plot.height = width - 17 * mm, top - 5 * mm - used - plot.y
    plot.data = [points for _, points, _ in series]
    plot.joinedLines = 1
    plot.strokeColor = None
    end = max(_angle_end([angle for angle, _ in points]) for _, points, _ in series)
    plot.xValueAxis.valueMin, plot.xValueAxis.valueMax = 0, end
    plot.xValueAxis.valueSteps = _angle_ticks(end)
    plot.xValueAxis.labelTextFormat = lambda value: f"{value:g}"
    values = [value for _, points, _ in series for _, value in points]
    low, high = min(values), max(values)
    pad = 0.08 * (high - low) if high - low > 1e-12 * max(1.0, abs(high)) else max(0.05 * abs(high), 1e-9)
    plot.yValueAxis.valueMin, plot.yValueAxis.valueMax = low - pad, high + pad
    plot.yValueAxis.labelTextFormat = lambda value: f"{value:.4g}"
    plot.yValueAxis.visibleGrid = 1
    plot.yValueAxis.gridStrokeColor = RULE
    plot.yValueAxis.gridStrokeWidth = 0.4
    for axis in (plot.xValueAxis, plot.yValueAxis):
        axis.strokeColor = AXIS
        axis.strokeWidth = 0.5
        axis.labels.fontName = "Helvetica"
        axis.labels.fontSize = 6
        axis.labels.fillColor = MUTED
    plot.yValueAxis.visibleAxis = 0
    plot.yValueAxis.visibleTicks = 0
    plot.xValueAxis.tickDown = 2
    for index, (_, _, color) in enumerate(series):
        plot.lines[index].strokeColor = color
        plot.lines[index].strokeWidth = 1.5
    drawing.add(plot)
    drawing.add(String(plot.x + plot.width / 2, 1.5 * mm, "Electrical angle (°)", fontName="Helvetica", fontSize=6.5,
                       fillColor=MUTED, textAnchor="middle"))


def enlarged(picture):
    """The part of a motor's picture that is drawn enlarged: ``(radius of its centre, side)`` in millimetres.

    It is a square on the axis of the first pole, wide enough for a pole and for a
    slot with its two teeth, around the air gap.
    """

    radius, gap = picture["radius_mm"], picture["gap_radius_mm"]
    pole, slot = (2 * gap * math.sin(math.pi / count) for count in (picture["pole_count"], picture["slot_count"]))
    side = min(0.8 * radius, max(0.3 * radius, 1.3 * pole, 1.6 * slot))
    return min(gap, 1.02 * radius - side / 2), side


def motor_view(picture, size, window=None):
    """One view of a motor's picture, its first pole up: the whole cross-section, or the ``window`` of ``enlarged``."""

    whole = 2.04 * picture["radius_mm"]
    centre, side = (0.0, whole) if window is None else window
    turn = math.radians(90.0 - picture["pole_axis_deg"])
    cos, sin, scale = math.cos(turn), math.sin(turn), size / side

    def at(x, y):
        return size / 2 + scale * (x * cos - y * sin), size / 2 + scale * (x * sin + y * cos - centre)

    frame = Path(isClipPath=1, strokeColor=None, fillColor=None)
    for index, corner in enumerate(((0, 0), (size, 0), (size, size), (0, size))):
        (frame.lineTo if index else frame.moveTo)(*corner)
    frame.closePath()
    group = Group(frame)
    colour = {key: value for key, _, value in PARTS}
    for shape in picture["shapes"]:
        # An outline is sealed with a hairline of its own colour, so that neighbours of one colour show no seam.
        path = Path(fillColor=colour[shape["part"]], strokeColor=colour[shape["part"]], strokeWidth=0.2, fillMode=FILL_EVEN_ODD)
        for loop in shape["loops"]:
            points = [at(x, y) for x, y in loop]
            if max(x for x, _ in points) < 0 or min(x for x, _ in points) > size \
                    or max(y for _, y in points) < 0 or min(y for _, y in points) > size:
                continue  # wholly outside the view: nothing of it would show
            path.moveTo(*points[0])
            for point in points[1:]:
                path.lineTo(*point)
            path.closePath()
        if path.points:
            group.add(path)
    drawing = Drawing(size, size)
    drawing.add(group)
    if window is None:
        # Where the enlarged view is, on the whole one.
        centre, side = enlarged(picture)
        mark = side * scale
        drawing.add(Rect(size / 2 - mark / 2, size / 2 + scale * centre - mark / 2, mark, mark, fillColor=None, strokeColor=INK, strokeWidth=0.5))
    else:
        drawing.add(Rect(0.25, 0.25, size - 0.5, size - 0.5, fillColor=None, strokeColor=INK, strokeWidth=0.5))
    return drawing


def _part_key(picture, width):
    """A filled key for each part the picture has, with its name in the text colour."""

    used = {shape["part"] for shape in picture["shapes"]}
    drawing, left = Drawing(width, 3.4 * mm), 0.0
    for key, name, colour in PARTS:
        if key in used:
            drawing.add(Rect(left, 0.4 * mm, 2.4 * mm, 2.4 * mm, fillColor=colour, strokeColor=None))
            drawing.add(String(left + 3.4 * mm, 0.7 * mm, name, fontName="Helvetica", fontSize=6.5, fillColor=MUTED))
            left += 3.4 * mm + stringWidth(name, "Helvetica", 6.5) + 4 * mm
    return drawing


def motor_head(motor, fixtures, picture, size=PICTURE):
    """How a motor's page opens: its name and fixture and, when its picture is given, the motor itself, ``size`` high."""

    text = [Paragraph(_text(motor), MOTOR),
            Paragraph(_text("Fixture: " + ", ".join(fixtures)), SMALL) if fixtures else Spacer(1, 3)]
    if picture is None:
        return text
    window = enlarged(picture)
    gap = 4 * mm
    width = WIDTH - 2 * (size + gap)
    text += [
        Paragraph(_text(" · ".join(picture["facts"])), FACTS),
        _part_key(picture, width),
        Spacer(1, 2),
        Paragraph(_text("The cross-section the cells are solved on, with the first pole up, and the outlined part of it "
                        f"enlarged {2.04 * picture['radius_mm'] / window[1]:.2g} times."), SMALL),
    ]
    head = Table([[motor_view(picture, size), motor_view(picture, size, window), text]], colWidths=[size + gap, size + gap, width])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                              ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return [head, Spacer(1, 6)]


def _points(curve, name):
    return list(zip(curve[grid.ANGLE], curve[name]))


def charts(rows):
    """The charts of one motor's solved cells: ``[(title, series)]``, left to right."""

    found = []
    solved = [row for row in rows if row.get("curves")]
    no_current = sorted((row for row in solved if row["point"] in grid.NO_CURRENT), key=lambda row: grid.NO_CURRENT.index(row["point"]))
    if no_current:
        if "back_emf" in no_current[0]["curves"]:
            emf = no_current[0]["curves"]["back_emf"]
            found.append(("Phase back-EMF (V)", [(label, _points(emf, key), SERIES[index])
                                                for index, (key, label) in enumerate(PHASES)]))
        # A second cogging solve adds its curve to the chart of the first.
        labels = ("Normal mesh", "Very fine mesh") if len(no_current) > 1 else ("Cogging torque",)
        found.append(("Cogging torque (N·m)", [(label, _points(row["curves"]["cogging_torque"], "torque_Nm"), SERIES[index])
                                               for index, (row, label) in enumerate(zip(no_current, labels))]))
    # Loaded cells share a chart when they sweep the same window; six-step sweeps the whole cycle.
    windows = {}
    for row in solved:
        if row["point"] not in grid.NO_CURRENT:
            curve = row["curves"]["torque"]
            windows.setdefault(_angle_end(curve[grid.ANGLE]), []).append(
                (POINT_SERIES[row["point"]][0], _points(curve, "torque_Nm"), POINT_SERIES[row["point"]][1]))
    for series in windows.values():
        only_six_step = len(windows) > 1 and [name for name, _, _ in series] == [POINT_SERIES["six_step"][0]]
        found.append(("Torque, six-step (N·m)" if only_six_step else "Torque (N·m)", series))
    return found


def _chart_row(rows):
    found = charts(rows)
    if not found:
        return None
    drawing = Drawing(WIDTH, CHART_HEIGHT)
    gap = 5 * mm
    each = (WIDTH - gap * (len(found) - 1)) / len(found)
    for index, (title, series) in enumerate(found):
        _chart(drawing, index * (each + gap), each, title, series)
    return drawing


def _table(rows, first):
    """The values of these cells, as in the Markdown report; a loaded row carries its chart colour on its left edge."""

    used = [column for column in grid.OUTPUTS if any(column[0] in row.get("values", {}) for row in rows)]
    header = [Paragraph(_text(first), CELL_HEAD)]
    header += [Paragraph(_text(f"{title} ({unit})"), CELL_HEAD_NUMBER) for _, title, unit in used]
    header += [Paragraph("Mesh elements", CELL_HEAD_NUMBER), Paragraph("Time (s)", CELL_HEAD_NUMBER)]
    data = [header]
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), HEAD),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]
    for row in rows:
        name = Paragraph(_text(grid.row_text(row)), CELL)
        if row.get("status", "COMPLETE") != "COMPLETE":
            data.append([name, Paragraph(_text(f"{row['status']}: {row.get('error', '')}"), CELL)] + [""] * (len(used) + 1))
            style.append(("SPAN", (1, len(data) - 1), (-1, len(data) - 1)))
            continue
        data.append([name, *(Paragraph(grid.number(row["values"].get(key)), CELL_NUMBER) for key, _, _ in used),
                     Paragraph(f"{row['mesh_elements']:,}", CELL_NUMBER), Paragraph(f"{row['runtime_s']:g}", CELL_NUMBER)])
        if row["point"] in POINT_SERIES and row.get("curves"):
            style.append(("LINEBEFORE", (0, len(data) - 1), (0, len(data) - 1), 2.5, POINT_SERIES[row["point"]][1]))
    name_width = 58 * mm
    widths = [name_width] + [(WIDTH - name_width) / (len(used) + 2)] * (len(used) + 2)
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle(style))
    return table


def _summary_table(rows, first=None, padding=2.5):
    """Rows of text under a header row; ``first`` is the first column's share of the width."""

    data = [[Paragraph(_text(cell), CELL_HEAD if index == 0 else CELL) for cell in row] for index, row in enumerate(rows)]
    count = len(rows[0])
    widths = [WIDTH / count] * count if first is None else [WIDTH * first] + [WIDTH * (1 - first) / (count - 1)] * (count - 1)
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HEAD), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), padding), ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
    ]))
    return table


def _overview(motors):
    """Keep the original and Very fine cogging solves separate, even in a partial run."""

    columns = [("back_emf_fundamental_V", "open_circuit"), ("cogging_peak_to_peak_Nm", "open_circuit")]
    if any(row["point"] == grid.FOLLOW_UP for cells in motors.values() for row in cells):
        columns.append(("cogging_peak_to_peak_Nm", grid.FOLLOW_UP))
    columns.extend([("torque_mean_Nm", "loaded"), ("torque_ripple_pct", "loaded")])
    titles = {key: f"{title} ({unit})" for key, title, unit in grid.OUTPUTS}
    headers = ["Very fine cogging, peak to peak (N·m)" if kind == grid.FOLLOW_UP else titles[key] for key, kind in columns]
    table = [["Motor", *headers, "First loaded operating point", "Cells"]]
    for motor, cells in motors.items():
        solved = [row for row in cells if row.get("values")]
        at = {row["point"]: row for row in solved if row["point"] in grid.NO_CURRENT}
        at["loaded"] = next((row for row in solved if row["point"] not in grid.NO_CURRENT), None)
        table.append([motor, *(grid.number(at[kind]["values"].get(key)) if at.get(kind) else "" for key, kind in columns),
                      grid.point_text(at["loaded"]["operating_point"]) if at["loaded"] else "", str(len(cells))])
    return table


def render(title, notes, rows, *, sections=(), footer="", marker=None, pictures=None):
    """The PDF of a run's cells, as bytes; the same input gives the same bytes.

    ``rows`` are a run's cells: motor, point, operating point and, when solved,
    values, curves, mesh size and time. ``notes`` open the first page;
    ``sections`` follow them, each ``{"heading", "paragraphs", "table", "after"}``
    with the table as rows of text under a header row and ``after`` the
    paragraphs below it. ``marker`` is stored as the
    document's subject, where a check can read which data the pages were drawn from.
    ``pictures`` are ``{motor: picture}`` of ``grid_picture``: a motor that has
    one opens its page with it.
    """

    rows = list(rows)
    points = list(grid.POINTS)
    motors = {}
    for row in rows:
        motors.setdefault(row["motor"], []).append(row)
    story = [Paragraph(_text(title), TITLE)] + [Paragraph(_text(note), BODY) for note in notes]
    story.append(Paragraph(
        "Each motor has a page: " + ("a picture of the motor, " if pictures else "")
        + "its values at no current and at each operating point and, under them, the phase back-EMF "
        "and the cogging torque of the no-current solve and the torque of each loaded solve, against the electrical angle "
        "of the rotor sweep. A loaded row's coloured edge is the colour of its torque curve.", BODY))
    for section in sections:
        story.append(Paragraph(_text(section["heading"]), HEADING))
        story += [Paragraph(_text(paragraph), BODY) for paragraph in section.get("paragraphs", ())]
        if section.get("table"):
            story.append(_summary_table(section["table"], first=0.3))
        if section.get("after"):
            story += [Spacer(1, 4), *(Paragraph(_text(paragraph), BODY) for paragraph in section["after"])]
    motors = {motor: sorted(cells, key=lambda row: points.index(row["point"])) for motor, cells in motors.items()}
    # The list of motors stays in one piece: under the notes when it fits there, else on a page of its own.
    story.append(KeepTogether([Paragraph("Motors", HEADING), _summary_table(_overview(motors), first=0.24, padding=1.5)]))
    for motor, cells in motors.items():
        fixtures = sorted({row["fixture"] for row in cells if row.get("fixture")})
        story += [PageBreak(), *motor_head(motor, fixtures, (pictures or {}).get(motor))]
        for first, part in (("No current", [row for row in cells if row["point"] in grid.NO_CURRENT]),
                            ("Operating point", [row for row in cells if row["point"] not in grid.NO_CURRENT])):
            if part:
                story += [_table(part, first), Spacer(1, 5)]
        drawing = _chart_row(cells)
        if drawing is not None:
            story += [Spacer(1, 4), drawing]

    def page(canvas, document):
        # Paper under everything, for viewers that would otherwise show the page as transparent.
        canvas.setFillColor(colors.white)
        canvas.rect(0, 0, PAGE[0], PAGE[1], stroke=0, fill=1)
        canvas.setFont("Helvetica", 6.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(MARGIN, 7 * mm, footer.encode("cp1252", "replace").decode("cp1252"))
        canvas.drawRightString(PAGE[0] - MARGIN, 7 * mm, f"Page {document.page}")

    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=PAGE, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN,
                                 bottomMargin=MARGIN, title=title, author="coilEM", subject=marker or "", invariant=1)
    document.build(story, onFirstPage=page, onLaterPages=page)
    return buffer.getvalue()
