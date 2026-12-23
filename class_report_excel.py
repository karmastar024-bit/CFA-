import json
from io import BytesIO
from assessment_data import display_status, measures_text
from curriculum_ui import report_title
from textwrap import wrap

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def class_topic_workbook(year, grade, section, term, topic, learners):
    """Export the full roster, including students without an entry for this topic."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Class topic report"
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "C5"
    observation_only = topic["subject"] == "Health and Physical Education"
    objectives = [] if observation_only else topic["objectives"]
    headers = ["Roll number", "Student", "Assessment status", *(o["text"] for o in objectives)]
    widths = [14, 27, 21] + [32] * len(objectives)
    if observation_only:
        headers.extend(["Checklist scores", "Strength", "Area for improvement", "Way forward"])
        widths.extend([65, 36, 36, 36])

    for row, text in enumerate([
        "Class topic report · " + report_title(topic),
        f"{year}   /   Class {grade}   /   Section {section}   /   Term {term}   /   {topic['subject']}",
    ], start=1):
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(headers))
        cell = sheet.cell(row, 1, text)
        cell.font = Font(size=14 if row == 1 else 11, bold=row == 1, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="183D52")
        sheet.row_dimensions[row].height = 26
    for col, (header, width) in enumerate(zip(headers, widths), start=1):
        sheet.column_dimensions[get_column_letter(col)].width = width
        cell = sheet.cell(4, col, header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="285A57")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.row_dimensions[4].height = min(409, 17 * max(len(wrap(h, w-4)) for h, w in zip(headers, widths)) + 9)

    for row, (learner, entry) in enumerate(learners, start=5):
        status = display_status(entry, topic)
        ratings = json.loads(entry["ratings"]) if entry else {}
        values = [learner["roll"], learner["name"] + (" (left class)" if learner["archived"] else ""), status]
        if observation_only:
            values.append(measures_text(topic, json.loads(entry["measures"] or "{}")) if entry else "")
            values.extend((entry[field] or "") if entry else "" for field in ("strength","weakness","next_step"))
        else:
            values.extend(ratings.get(o["source"], "") for o in objectives)
        for col, value in enumerate(values, start=1):
            cell = sheet.cell(row, col, value)
            cell.data_type = "s"
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if row % 2:
                cell.fill = PatternFill("solid", fgColor="EFF5F4")
    sheet.auto_filter.ref = f"A4:{get_column_letter(len(headers))}{sheet.max_row}"
    sheet.print_title_rows = "1:4"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()
