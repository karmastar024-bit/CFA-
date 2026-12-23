"""Local, teacher-reviewed exchange. No network access or official EMIS schema assumed."""
import json
import sqlite3
from io import BytesIO
from assessment_data import measures_text, display_status
from curriculum_ui import report_title, clean_title
from zipfile import ZipFile

import streamlit as st
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

HEAD = ("School code", "Year", "Class", "Section", "Roll", "Student", "EMIS student code")
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS emis_link (
        student_id INTEGER PRIMARY KEY REFERENCES student(id),
        school TEXT NOT NULL, code TEXT NOT NULL)""")


def roster(db, scope):
    return db.execute("""SELECT s.id,s.roll,s.name,l.code FROM student s
        LEFT JOIN emis_link l ON l.student_id=s.id
        WHERE s.year=? AND s.grade=? AND s.section=? AND s.roll IS NOT NULL
        ORDER BY length(s.roll),s.roll""", scope).fetchall()


def workbook(title, headings, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = title
    sheet.freeze_panes = "F2"
    for i, values in enumerate([headings, *rows], 1):
        for j, value in enumerate(values, 1):
            cell = sheet.cell(i, j, str(value if value is not None else ""))
            cell.data_type = "s"
            cell.number_format = "@"
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            if i == 1:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="16465D")
            elif j == 7:
                cell.fill = PatternFill("solid", fgColor="FFF0C6")
    for j, heading in enumerate(headings, 1):
        width = 52 if heading.startswith("Objective") else 32 if j in (6, 9, 10, 13, 14, 15) else 22
        sheet.column_dimensions[get_column_letter(j)].width = width
    sheet.auto_filter.ref = sheet.dimensions
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def read_file(data):
    if len(data) > 3_000_000:
        raise ValueError("Use a roster workbook under 3 MB.")
    try:
        with ZipFile(BytesIO(data)) as z:
            if sum(f.file_size for f in z.infolist()) > 15_000_000:
                raise ValueError
        book = load_workbook(BytesIO(data), read_only=True, data_only=False)
        try:
            sheet = book["Roster"]
            rows = sheet.iter_rows(max_col=7)
            if tuple(c.value for c in next(rows)) not in (HEAD, (*HEAD[:5], "Learner", HEAD[6])):
                raise ValueError
            result = []
            for n, row in enumerate(rows, 2):
                if n > 2001 or any(c.data_type in ("f", "e") for c in row):
                    raise ValueError
                if row[6].value is None:
                    continue
                if any(not isinstance(row[j].value, str) for j in (0, 4, 6)):
                    raise ValueError
                result.append(tuple(str(c.value or "").strip() for c in row))
            return result
        finally:
            book.close()
    except Exception as exc:
        raise ValueError("Use the downloaded Roster sheet with up to 2,000 students. Keep school codes, rolls and student codes as text. Remove formulas.") from exc


def preview(db, scope, school, rows):
    if not school or len(school) > 80:
        raise ValueError("Enter a school code of up to 80 characters.")
    current = {s["roll"]: s for s in roster(db, scope)}
    known = {}
    for link in db.execute("""SELECT l.*,s.year,s.name FROM emis_link l
                               JOIN student s ON s.id=l.student_id"""):
        if link["school"] != school:
            raise ValueError("This database is already linked to a different school.")
        known.setdefault(link["code"].casefold(), []).append(link)
    seen, codes, changes = set(), set(), []
    for sch, year, grade, section, roll, name, code in rows:
        if (sch, year, grade, section) != (school, *map(str, scope)):
            raise ValueError(f"Roll {roll} belongs to a different school, year, class or section.")
        s = current.get(roll)
        if not s or s["name"].strip() != name:
            raise ValueError(f"Check roll {roll} and student name against the active class roster.")
        key = code.casefold()
        if not code or len(code) > 80 or not code.isprintable():
            raise ValueError(f"Invalid student code at roll {roll}.")
        if roll in seen or key in codes:
            raise ValueError(f"Duplicate roll or student code at roll {roll}.")
        seen.add(roll)
        codes.add(key)
        if s["code"] and s["code"] != code:
            raise ValueError(f"Roll {roll} already has a different code. Review the existing link first.")
        for other in known.get(key, []):
            if other["student_id"] != s["id"] and (
                other["year"] == scope[0] or other["name"].strip().casefold() != name.casefold()
            ):
                raise ValueError(f"Code at roll {roll} conflicts with another student.")
        if not s["code"]:
            changes.append((s["id"], school, code, roll, name))
    return changes


def save(db, scope, school, rows, expected):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if preview(db, scope, school, rows) != expected:
            raise ValueError("Roster changed. Review the preview again.")
        db.executemany("INSERT INTO emis_link(student_id,school,code) VALUES(?,?,?)",
                       [item[:3] for item in expected])


def assessment_rows(db, scope, subject, term, records):
    topics = {t["source"]: t for t in records if t["subject"] == subject}
    labels = {t["source"]: {o["source"]: o["text"] for o in t["objectives"]}
              for t in records if t["subject"] == subject}
    rows = []
    for e in db.execute("""SELECT e.*,l.school,l.code,s.name,s.roll FROM evidence e
            JOIN student s ON s.id=e.student_id JOIN emis_link l ON l.student_id=s.id
            WHERE s.year=? AND s.grade=? AND s.section=? AND s.roll IS NOT NULL
            AND e.subject=? AND e.term=? ORDER BY length(s.roll),s.roll,s.id,e.topic""",
            (*scope, subject, term)):
        ratings = json.loads(e["ratings"])
        if any(ref not in labels.get(e["source"], {}) for ref in ratings):
            raise ValueError("An assessment has an unknown objective. Review the curriculum before exporting.")
        pairs = [(labels[e["source"]][k], v) for k, v in ratings.items()]
        rows.append((e["school"], *scope, e["roll"], e["name"], e["code"], term,
                     subject, report_title(topics[e["source"]]) if e["source"] in topics and "unit" in topics[e["source"]] else clean_title(e["topic"]), e["strength"], e["weakness"], e["next_step"], display_status(e,topics[e["source"]]) if e["source"] in topics else e["status"],
                     measures_text(topics.get(e["source"],{}), json.loads(e["measures"] or "{}")),
                     *[item for pair in pairs for item in pair]))
    return rows


def discard():
    st.session_state.pop("pending_emis", None)


@st.dialog("Confirm EMIS links", on_dismiss=discard)
def confirm(connect, scope, school, rows, changes):
    st.write(f"Link {len(changes)} students to school {school} in this local database?")
    st.caption("Existing assessments stay with each student. Nothing will be sent to EMIS.")
    if st.button("Confirm links", type="primary"):
        try:
            connection = connect()
            try:
                save(connection, scope, school, rows, changes)
            finally:
                connection.close()
        except (ValueError, sqlite3.Error) as exc:
            st.error(str(exc))
            return
        discard()
        st.session_state["emis_saved"] = len(changes)
        st.rerun()
    if st.button("Cancel"):
        discard()
        st.rerun()


def render(db, connect, scope, subject, term, records):
    st.info("Local Excel exchange only. No live connection to EMIS. Files use the CFA workspace format.")
    if count := st.session_state.pop("emis_saved", None):
        st.success(f"Linked {count} students. Existing assessments are preserved.")
    people = roster(db, scope)
    if not people:
        st.info("Add students under Students to link more codes.")
        render_export(db, scope, subject, term, records)
        return
    linked = sum(bool(s["code"]) for s in people)
    school_row = db.execute("SELECT school FROM emis_link LIMIT 1").fetchone()
    a, b, c = st.columns(3)
    a.metric("Active students", len(people))
    b.metric("Linked to student codes", linked)
    c.metric("Awaiting codes", len(people)-linked)
    school = st.text_input("School code", value=school_row[0] if school_row else "",
                           disabled=bool(school_row), help="Use one database per school. The first confirmed link sets the school code.").strip()
    if not school:
        st.info("Enter your school code to prepare the roster.")
        return
    with st.container(border=True):
        st.subheader("1 · Match students")
        st.caption("Use the student codes from your school records. Blank codes are skipped. Existing links cannot be overwritten.")
        base = [(school, *map(str, scope), s["roll"], s["name"], s["code"] or "") for s in people]
        mode = st.radio("Enter codes", ["In the workspace", "With Excel"], horizontal=True)
        rows = []
        if mode == "In the workspace":
            grid = st.data_editor([dict(zip(HEAD[4:], r[4:])) for r in base],
                                  disabled=list(HEAD[4:6]), hide_index=True,
                                  key=f"codes_{scope}_{linked}_{school}_{tuple(s['id'] for s in people)}")
            rows = [(*r[:6], item[HEAD[6]].strip()) for r, item in zip(base, grid) if item[HEAD[6]] and item[HEAD[6]].strip()]
        else:
            st.download_button("Download prefilled roster", workbook("Roster", HEAD, base), "CFA_EMIS_roster.xlsx", MIME)
            st.caption("Fill the highlighted column only. Keep leading zeros and save as Excel.")
            upload = st.file_uploader("Upload completed roster", type=["xlsx"], key=f"emis_{scope}_{school}")
            if upload:
                try:
                    rows = read_file(upload.getvalue())
                except ValueError as exc:
                    st.error(str(exc))
        if rows:
            try:
                changes = preview(db, scope, school, rows)
                if changes:
                    st.markdown("**Review new links**")
                    st.dataframe([dict(zip(HEAD[4:], (r, n, code))) for _, _, code, r, n in changes], hide_index=True)
                    if st.button(f"Save {len(changes)} new links", type="primary"):
                        st.session_state["pending_emis"] = (scope, school, rows, changes)
                    pending = st.session_state.get("pending_emis")
                    if pending == (scope, school, rows, changes):
                        confirm(connect, *pending)
                    else:
                        discard()
                else:
                    st.caption("No new codes to save.")
            except ValueError as exc:
                st.error(str(exc))
    render_export(db, scope, subject, term, records)


def render_export(db, scope, subject, term, records):
    with st.container(border=True):
        st.subheader("Export saved assessments")
        try:
            results = assessment_rows(db, scope, subject, term, records)
        except ValueError as exc:
            st.error(str(exc))
            return
        if results:
            headings = HEAD + ("Term", "Subject", "Topic", "Strength", "Area for improvement", "Next step", "Status", "Checklist scores")
            for i in range((max(map(len, results))-len(headings))//2):
                headings += (f"Objective {i+1}", f"Rating {i+1}")
            st.write(f"{len(set(x[6] for x in results))} students · {len(results)} topic records")
            st.download_button("Download assessment review workbook", workbook("Assessments", headings, results),
                               f"CFA_{scope[0]}_{scope[1]}_{scope[2]}_{subject}_{term}.xlsx", MIME)
        else:
            st.info("No saved assessments for linked students in this selection.")
