"""Business reports as Word files, and the numbers as Excel files."""

import io
from typing import Any

from app.extraction import _clean as clean
from app.models import Better, How, InsightKind, ResearchPeriod

KINDS = {
    InsightKind.CHANGE: "Important changes",
    InsightKind.OPPORTUNITY: "Opportunities",
    InsightKind.RISK: "Risks",
    InsightKind.COMPETITOR: "Competitors",
    InsightKind.EVENT: "Market events",
    InsightKind.CUSTOMER: "Customers",
    InsightKind.RECOMMENDATION: "Recommendations",
}
NOTHING_FOUND = "Nothing found in the information that MarketMind has."
PERIODS = {
    ResearchPeriod.WEEK: "Weekly",
    ResearchPeriod.MONTH: "Monthly",
    ResearchPeriod.QUARTER: "Quarterly",
}
EVIDENCE = {
    "profile": "Business profile",
    "document": "Document",
    "finding": "Market research",
    "competitor": "Competitor",
    "numbers": "Your numbers",
}


def shown(value: float | None) -> str:
    if value is None:
        return "No data"
    return f"{value:,.2f}".rstrip("0").rstrip(".") if value % 1 else f"{value:,.0f}"


def percent(value: float | None) -> str:
    return "" if value is None else f"{value:+.1f}%"


def _name(metric: dict[str, Any]) -> str:
    return clean(metric["name"]) + (
        " (average)" if metric["how"] == How.AVERAGE else ""
    )


def report_file(company: str, report: dict[str, Any]) -> bytes:
    """report: BusinessReportDetails as a dictionary."""
    from docx import Document

    file = Document()
    file.add_heading(f"{PERIODS[report['period']]} business report", 0)
    file.add_paragraph(
        f"{clean(company)}, {report['finished_at']:%d %B %Y}. Written by AI from your"
        " information; check it before you decide something."
    )
    if report["is_sample"]:
        file.add_paragraph().add_run(
            "SAMPLE: the texts in this report are not real. Only the numbers are."
        ).bold = True
    file.add_heading("Summary", 1)
    file.add_paragraph(clean(report["summary"] or ""))

    file.add_heading("Your numbers", 1)
    compared = [metric for metric in report["numbers"] if metric["current"]]
    if compared:
        table = file.add_table(rows=1, cols=5, style="Light Grid Accent 1")
        names = ("Number", "Period", "Value", "Before", "Change")
        for cell, name in zip(table.rows[0].cells, names, strict=True):
            cell.text = name
        for metric in compared:
            values = (
                _name(metric),
                metric["current"]["name"],
                shown(metric["current"]["value"]),
                shown(metric["previous"]),
                percent(metric["percent"]),
            )
            for cell, value in zip(table.add_row().cells, values, strict=True):
                cell.text = value
    else:
        file.add_paragraph("There were no numbers of a complete period.")
    for metric in report["numbers"]:
        for note in metric["notes"]:
            file.add_paragraph(f"{_name(metric)}: {note}", style="List Bullet")

    for kind, title in KINDS.items():
        file.add_heading(title, 1)
        insights = [one for one in report["insights"] if one["kind"] == kind]
        if not insights:
            file.add_paragraph(NOTHING_FOUND)
        for insight in insights:
            file.add_heading(clean(insight["title"]), 2)
            file.add_paragraph(clean(insight["text"]))
            if insight["action"]:
                paragraph = file.add_paragraph()
                paragraph.add_run("What to do: ").bold = True
                paragraph.add_run(clean(insight["action"]))
            sources = "; ".join(
                f"{EVIDENCE.get(one['kind'], one['kind'])}: {clean(one['label'])}"
                for one in insight["evidence"]
            )
            file.add_paragraph().add_run(f"Based on: {sources}").italic = True
    return _saved(file)


def numbers_file(period: ResearchPeriod, metrics: list[dict[str, Any]]) -> bytes:
    """An overview, and a sheet with a chart for each number."""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Font

    book = Workbook()

    def add(sheet, *values) -> None:
        sheet.append(values)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # never a formula, whatever it begins with

    def finish(sheet, *widths) -> None:
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for letter, width in zip("ABCDEFG", widths, strict=False):
            sheet.column_dimensions[letter].width = width

    overview = book.active
    overview.title = "Overview"
    add(overview, "Number", "Period", "Value", "Before", "Change in %", "Good news", "Notes")
    for metric in metrics:
        good = {True: "Yes", False: "No", None: ""}[metric["is_good"]]
        current = metric["current"] or {"name": "No complete period", "value": None}
        add(
            overview,
            _name(metric),
            current["name"],
            current["value"],
            metric["previous"],
            metric["percent"],
            good if metric["better"] != Better.NEITHER else "",
            " ".join(metric["notes"]),
        )
    finish(overview, 30, 24, 14, 14, 14, 12, 80)
    for number, metric in enumerate(metrics, 1):
        if not metric["points"]:
            continue
        sheet = book.create_sheet(f"Number {number}")
        add(sheet, period.value.capitalize(), _name(metric), "Complete")
        for point in metric["points"]:
            complete = "Yes" if point["is_complete"] else "Not complete"
            add(sheet, point["name"], point["value"], complete)
        finish(sheet, 28, 24, 14)
        chart = BarChart()
        chart.title, chart.legend = _name(metric), None
        last = sheet.max_row
        chart.add_data(Reference(sheet, 2, 1, max_row=last), titles_from_data=True)
        chart.set_categories(Reference(sheet, 1, 2, max_row=last))
        chart.x_axis.delete = chart.y_axis.delete = False
        sheet.add_chart(chart, "E2")
    return _saved(book)


def _saved(file) -> bytes:
    data = io.BytesIO()
    file.save(data)
    return data.getvalue()
