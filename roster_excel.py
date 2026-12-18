from io import BytesIO
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException

HEADERS = ("Roll number", "Student name")


def template_bytes():
    book = Workbook()
    sheet = book.active
    sheet.title = "Roster"
    sheet.append(HEADERS)
    sheet.freeze_panes = "A2"
    sheet.column_dimensions["A"].width = 20
    sheet.column_dimensions["B"].width = 42
    sheet.column_dimensions["A"].number_format = "@"
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24574E")
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def read_roster(data):
    try:
        book = load_workbook(BytesIO(data), read_only=True, data_only=False)
    except (BadZipFile, InvalidFileException, KeyError, ValueError, OSError, ParseError) as exc:
        raise ValueError("Excel could not open this file. Upload a completed .xlsx template.") from exc
    try:
        if "Roster" not in book.sheetnames:
            raise ValueError("Use the Roster worksheet from the downloadable template.")
        rows = iter(book["Roster"].rows)
        headers = tuple(str(c.value or "").strip().casefold() for c in next(rows, ()))
        if headers[:2] != tuple(h.casefold() for h in HEADERS) or any(headers[2:]):
            raise ValueError("Keep the template headings Roll number and Student name in A1 and B1.")
        learners = {}
        for number, cells in enumerate(rows, 2):
            if all(c.value is None or str(c.value).strip() == "" for c in cells):
                continue
            roll, name = cells[:2]
            if any(c.value is not None for c in cells[2:]):
                raise ValueError(f"Row {number} contains data outside the two template columns.")
            if roll.data_type in ("f", "e", "b") or not isinstance(roll.value, (str, int)):
                raise ValueError(f"Row {number} needs a roll number entered as text or a whole number.")
            if name.data_type in ("f", "e") or not isinstance(name.value, str):
                raise ValueError(f"Row {number} needs a student name entered as text.")
            key, value = str(roll.value).strip(), name.value.strip()
            if not key or not value:
                raise ValueError(f"Complete both fields in row {number}.")
            if key in learners:
                raise ValueError(f"Row {number} repeats roll number {key}. Use one row per learner.")
            learners[key] = value
        if not learners:
            raise ValueError("Enter at least one learner below the headings.")
        return learners
    finally:
        book.close()
