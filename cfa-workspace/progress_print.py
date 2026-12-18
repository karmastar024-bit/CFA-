"""Populate the supplied two-sided print form, keeping embedded drawings and page layout."""
from io import BytesIO
from pathlib import Path
from xml.dom import minidom
from zipfile import ZipFile

from openpyxl.utils.cell import column_index_from_string, coordinate_from_string

TEMPLATE = Path(__file__).with_name("progress_template.xlsx")
STRANDS = {
    "Arts Education": ("Drawing", "Painting", "Craft"),
    "Science and Technology": ("Scientific and Technological Knowledge", "Scientific and Technological Practices",
                               "Values and Attitudes in Science and Technology"),
    "Health and Physical Education": ("Movement and Physical Activity", "Personal and Interpersonal Development",
                                      "Health and Healthy Lifestyle"),
}
QUALITIES = ("Leadership Quality", "Punctuality", "Honesty and Integrity", "Willingness to adapt to rules",
             "Social Etiquettes (Driglam Namzha)", "Civic Sense", "General Appearance",
             "Participation in Cultural Activities", "Participation in Games and Sports",
             "Participation in Literary Activities")
CHARACTER = ("Outstanding", "Very Good", "Good", "Satisfactory")


def fill_cells(xml, values):
    doc = minidom.parseString(xml)
    ns = doc.documentElement.namespaceURI
    rows = {r.getAttribute("r"): r for r in doc.getElementsByTagName("row")}
    cells = {c.getAttribute("r"): c for c in doc.getElementsByTagName("c")}
    for address, value in values.items():
        if value is None or value == "":
            continue
        col, n = coordinate_from_string(address)
        row = rows[str(n)]
        cell = cells.get(address)
        if cell is None:
            cell = doc.createElementNS(ns, "c")
            cell.setAttribute("r", address)
            next_cell = next((c for c in row.getElementsByTagName("c") if column_index_from_string(
                coordinate_from_string(c.getAttribute("r"))[0]) > column_index_from_string(col)), None)
            row.insertBefore(cell, next_cell) if next_cell else row.appendChild(cell)
        for child in list(cell.childNodes):
            cell.removeChild(child)
        cell.setAttribute("t","inlineStr")
        inline, text = doc.createElementNS(ns,"is"), doc.createElementNS(ns,"t")
        text.appendChild(doc.createTextNode(str(value)))
        inline.appendChild(text)
        cell.appendChild(inline)
    return doc.toxml(encoding="utf-8")


def draft_report(learner, scope, period, student_code, details, judgments):
    year, grade, section = scope
    current = details.get(period, {})
    front = {"K6":"STUDENT PROGRESS REPORT — DRAFT","K8":f"Year   {year}","K16":"Name of the student   "+learner,
             "K18":f"Class   {grade}     Section   {section}", "K20":"Student code   "+(student_code or ""),
             "K12":"Name of the school   "+current.get("school",""),"H28":current.get("subject_teacher",""),
             "H29":current.get("class_teacher","")}
    back = {"B7":"Draft for school review"}
    for term, col in (("I","H"),("II","I")):
        d = details.get(term,{})
        for i, label in enumerate(QUALITIES,8):
            front[col+str(i)] = d.get(label,"")
        front["D22" if term=="I" else "D25"] = d.get("comments","")
        if d.get("attendance_source") and d.get("present") is not None and d.get("possible") is not None:
            back["F21" if term=="I" else "G21"]=f'{d["present"]}/{d["possible"]}'
    for row in judgments:
        subject, p, strand, level = row["subject"], row["period"], row["strand"], row["level"]
        if strand not in STRANDS.get(subject,()):
            continue
        if subject == "Science and Technology":
            col = {"I":"P","II":"Q","Annual":"R"}[p]
        else:
            if p != "Annual":
                continue
            col = "V" if subject=="Arts Education" else "Y"
        back[col+str(9+STRANDS[subject].index(strand))]=level
    output=BytesIO()
    with ZipFile(TEMPLATE) as source, ZipFile(output,"w") as dest:
        for info in source.infolist():
            raw=source.read(info)
            if info.filename == "xl/worksheets/sheet1.xml":
                raw=fill_cells(raw,front)
            if info.filename == "xl/worksheets/sheet2.xml":
                raw=fill_cells(raw,back)
            dest.writestr(info,raw)
    return output.getvalue()

