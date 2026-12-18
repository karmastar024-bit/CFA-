from io import BytesIO
from textwrap import wrap

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def learner_workbook(learner, year, grade, section, term, subject, report):
    book = Workbook()
    sheet = book.active
    sheet.title = "Learner report"
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "B5"
    for row, text in enumerate([
        "Learner report · " + learner,
        f"{year}   /   Class {grade}   /   Section {section}   /   Term {term}   /   {subject}",
    ], start=1):
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
        cell = sheet.cell(row, 1, text)
        cell.font = Font(name="Calibri", size=16 if row == 1 else 11, bold=row == 1, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="183D52")
        cell.alignment = Alignment(vertical="center", indent=1)
        sheet.row_dimensions[row].height = 30 if row == 1 else 24

    widths = [30, 25, 72, 32, 32, 32]
    headers = ["Topic", "Objective measures", "Objectives by rating", "Strength", "Area for improvement", "Way forward"]
    for col, (width, heading) in enumerate(zip(widths, headers), start=1):
        sheet.column_dimensions[get_column_letter(col)].width = width
        cell = sheet.cell(4, col, heading)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="285A57")
    sheet.row_dimensions[4].height = 24

    for row, (topic, groups, strength, weakness, next_step, status, scores) in enumerate(report, start=5):
        total = sum(len(items) for items in groups.values())
        rated = total - len(groups.get("Unassessed", []))
        counts = [f"{level} · {len(items)}" for level, items in groups.items()]
        summary = "\n".join([f"{rated} of {total} rated", *counts]) if total else status
        details = "\n\n".join(
            level + "\n" + "\n".join("• " + item for item in items)
            for level, items in groups.items()
        )
        if total:
            summary = status + "\n" + summary
        if scores:
            details = scores
        height = 1
        for col, value in enumerate([topic, summary, details, strength, weakness, next_step], start=1):
            cell = sheet.cell(row, col, value or "")
            cell.data_type = "s"
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.font = Font(name="Calibri", size=11, bold=col == 1, color="193746")
            if row % 2:
                cell.fill = PatternFill("solid", fgColor="EFF5F4")
            lines = sum(max(1, len(wrap(line, widths[col-1] - 4))) for line in (value or "").split("\n"))
            height = max(height, lines)
        sheet.row_dimensions[row].height = min(409, 17 * height + 9)
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_title_rows = "1:4"
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()
