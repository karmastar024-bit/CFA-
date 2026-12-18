import json
import os
import sqlite3
from datetime import date
from html import escape
from pathlib import Path

import streamlit as st
import emis_exchange
import assessment_data as data
from assessment_data import FEEDBACK, LEVELS, missing_entries
from term_review import show_review
from assessment_outline import after_save, back_to_topics, graded_learners, select_topic, topics_for_term

from learner_picker import choose_learner
from branding import show_branding
from consolidated_results import show_consolidated
from progress_print import STRANDS
from report_excel import learner_workbook
from rubric_view import show_rubric
from roster_excel import read_roster, template_bytes

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="CFA Teacher Workspace", page_icon="📚", layout="wide")


@st.cache_data
def curriculum():
    return json.loads((ROOT / "curriculum.json").read_text())


def connect():
    path = Path(os.getenv("CFA_DATABASE", ROOT / "data" / "classroom.sqlite"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS student (
            id INTEGER PRIMARY KEY AUTOINCREMENT, year INTEGER, grade TEXT, section TEXT,
            roll TEXT, name TEXT, UNIQUE(year, grade, section, roll));
        CREATE TABLE IF NOT EXISTS roster_departure (
            student_id INTEGER PRIMARY KEY REFERENCES student(id),
            original_roll TEXT NOT NULL, removed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS entry (
            student_id INTEGER REFERENCES student(id), subject TEXT, term TEXT,
            source TEXT, topic TEXT, ratings TEXT, strength TEXT, weakness TEXT,
            next_step TEXT, PRIMARY KEY(student_id,subject,term,source));
    """)
    data.setup(db)
    emis_exchange.setup(db)
    return db


def discard_save_request():
    st.session_state.pop("pending_assessment", None)


@st.dialog("Complete the assessment", on_dismiss=discard_save_request)
def warn_missing(entries):
    st.warning("Complete the following entries to save this assessment.", icon="⚠️")
    for entry in entries:
        st.text("• " + entry)
    if st.button("Return to assessment", type="primary"):
        discard_save_request()
        st.rerun()


@st.dialog("Confirm assessment save", on_dismiss=discard_save_request)
def confirm_assessment(key, topic, learner, ratings, notes, measures, status, previous):
    _, subject, term, _ = key
    st.text(f"Save the assessment for {learner}?")
    st.caption(f"{topic['title']} · {subject} · Term {term} · {status}")
    if previous and status != "Assessed" and previous[0] == "Assessed":
        st.warning("Confirming replaces the saved scores and feedback with this status.")
    with st.container(horizontal=True):
        if st.button("Cancel"):
            discard_save_request()
            st.rerun()
        if st.button("Confirm save", type="primary"):
            connection = connect()
            try:
                with connection:
                    connection.execute("BEGIN IMMEDIATE")
                    current = connection.execute("SELECT status,ratings,strength,weakness,next_step,measures FROM evidence WHERE " + data.MATCH, key).fetchone()
                    if (tuple(current) if current else None) != previous:
                        raise ValueError("This record changed after you opened it. Cancel and reopen the learner.")
                    data.store_evidence(connection, key, topic, status, ratings, notes, measures)
            except (ValueError, sqlite3.Error) as exc:
                st.error(str(exc))
                return
            finally:
                connection.close()
            discard_save_request()
            st.session_state["saved_assessment"] = key
            st.rerun()


def close_roster_dialog():
    st.session_state.pop("roster_change", None)


@st.dialog("Confirm roster change", on_dismiss=close_roster_dialog)
def confirm_roster_change(action, scope, roll, name, student_id, term):
    year, grade, section = scope
    adding = action == "Add"
    direction = "to" if adding else "from"
    st.text(f"{action} {name} (roll {roll}) {direction} Class {grade}, Section {section} for {year}?")
    if adding:
        term = st.radio("First term in this class", ["I", "II"],
                        index=("I", "II").index(term), horizontal=True, key=f"effective_term_{action}_{student_id}")
        effective = roster_date("Joined on", year, f"roster_date_{action}_{student_id}")
        st.caption(f"Enrolled from Term {term}.")
    else:
        st.warning("This permanently deletes this student and all their assessments, feedback, strand ratings, "
                   "report details and EMIS links across every subject and term. They will disappear from "
                   "individual and class reports. This cannot be undone.")
    with st.container(horizontal=True):
        if st.button("Cancel"):
            close_roster_dialog()
            st.rerun()
        if st.button("Confirm addition" if adding else "Confirm removal", type="primary"):
            connection = connect()
            try:
                with connection:
                    if adding:
                        data.add_learner(connection, scope, roll, name, term, effective)
                    else:
                        data.remove_learner(connection, scope, student_id, roll)
            except (ValueError, sqlite3.Error) as exc:
                st.error(str(exc))
                return
            finally:
                connection.close()
            verb = "added to" if adding else "removed from"
            st.session_state["roster_import_message"] = f"{name} was {verb} Class {grade}, Section {section}."
            if not adding:
                discard_save_request()
                st.session_state.pop("saved_assessment", None)
                st.session_state.pop("pending_emis", None)
                st.session_state.pop(f"active_learner_{scope}", None)
                st.session_state["roster_import_message"] = f"{name} and all their saved records were permanently deleted."
            close_roster_dialog()
            st.rerun()


def roster_date(label, year, key):
    start, end = date(year, 1, 1), date(year, 12, 31)
    return st.date_input(label, min(max(date.today(), start), end), min_value=start, max_value=end, key=f"{key}_{year}")


db = connect()
st.html((ROOT / "workspace.css").read_text())
show_branding()
st.sidebar.html('<div class="masthead"><strong>CFA workspace</strong><span>Continuous Formative Assessment · Bhutan</span></div>')
page = st.sidebar.radio("Workspace", ["Enter assessment", "View individual results", "View consolidated results",
                                       "Provide strand rating", "Class roster", "Term review and print",
                                       "EMIS exchange", "Workbook decisions"])
st.sidebar.divider()
year = st.sidebar.number_input("Academic year", 2020, 2100, 2026)
grade = st.sidebar.selectbox("Class", ["PP", "I", "II", "III", "IV", "V", "VI"])
section = st.sidebar.text_input("Section", "A").strip().upper()
if not section:
    st.info("Enter a section to open its roster.")
    st.stop()
scope = (year, grade, section)
records = [x for x in curriculum() if x["grade"] == grade]
subject = st.sidebar.selectbox("Subject", sorted({x["subject"] for x in records}))
term = st.sidebar.radio("Term", ["I", "II"], horizontal=True)
st.caption("Curriculum source · Ministry of Education and Skills Development, Bhutan")
st.caption(f"{year}  /  Class {grade}  /  Section {section}  /  Term {term}  /  {subject}")
st.title(page)
students = emis_exchange.roster(db, scope)
if page in ("View individual results", "View consolidated results", "Provide strand rating", "Term review and print"):
    students = data.report_roster(db, scope, term)
elif page == "Enter assessment":
    students = [s for s in data.report_roster(db, scope, term) if not s["archived"]]

if page != "Enter assessment":
    st.session_state.pop("opened_assessment_topic", None)

if page == "Class roster":
    if message := st.session_state.pop("roster_import_message", None):
        st.success(message)
    with st.expander("Upload a class roster from Excel", expanded=not students):
        st.download_button("Download Excel template", template_bytes(), "Class_Roster_Template.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        st.caption("Enter one learner per row on the Roster sheet. Use text for roll numbers with leading zeros.")
        upload = st.file_uploader("Upload completed template", type=["xlsx"], key=f"roster_upload_{scope}")
        if upload:
            try:
                learners = read_roster(upload.getvalue())
                existing = {s["roll"]: s["name"] for s in students}
                new_rows = []
                preview = []
                conflict = False
                for roll, name in learners.items():
                    if roll not in existing:
                        status = "Add"
                        new_rows.append((*scope, roll, name))
                    elif existing[roll] == name:
                        status = "Already on roster"
                    else:
                        status = f"Roll assigned to {existing[roll]}"
                        conflict = True
                    preview.append({"Roll": roll, "Learner": name, "Status": status})
                st.write(f"Preview for Class {grade} {section} · {year}")
                st.dataframe(preview, hide_index=True)
                join_day = roster_date("Roster enrolment date", year, f"import_day_{scope}")
                if conflict:
                    st.error("Correct the conflicting roll numbers in Excel and upload again.")
                elif not new_rows:
                    st.info("No new learners to import.")
                elif st.button(f"Import {len(new_rows)} learners", type="primary"):
                    try:
                        with db:
                            for _, _, _, roll, name in new_rows:
                                data.add_learner(db, scope, roll, name, term, join_day)
                        st.session_state["roster_import_message"] = f"Added {len(new_rows)} learners to Class {grade} {section} for {year}."
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("The roster changed during import. Refresh to review the updated preview.")
            except ValueError as exc:
                st.error(str(exc))
    with st.form("roster", clear_on_submit=True):
        left, right = st.columns([1, 3])
        roll = left.text_input("Roll number").strip()
        name = right.text_input("Student name").strip()
        if st.form_submit_button("Add learner", type="primary"):
            if not roll or not name:
                st.error("Enter a roll number and name.")
            else:
                st.session_state["roster_change"] = ("Add", scope, roll, name, None, term)
    if students:
        with st.container(border=True, key="roster_table"):
            roll_col, name_col, action_col = st.columns([1, 3, 1])
            for column, heading in zip((roll_col, name_col, action_col), ("Roll", "Learner", "Action")):
                column.markdown(f"**{heading}**")
            for learner in students:
                roll_col, name_col, action_col = st.columns([1, 3, 1], vertical_alignment="center")
                roll_col.text(learner["roll"])
                name_col.text(learner["name"])
                if learner["code"]:
                    name_col.caption("EMIS linked")
                if action_col.button("Remove", key=f'remove_{learner["id"]}', help=f'Remove {learner["name"]}'):
                    st.session_state["roster_change"] = ("Remove", scope, learner["roll"], learner["name"], learner["id"], term)
    else:
        st.info("Add the first learner above.")
    change = st.session_state.get("roster_change")
    if change and change[1] == scope and change[-1] == term:
        confirm_roster_change(*change)
    else:
        close_roster_dialog()
elif page == "View consolidated results":
    show_consolidated(db, scope, subject, term, records, students)
elif page == "Provide strand rating":
    show_review(db, scope, subject, term, records, students, strand_rating=True)
elif page == "Term review and print":
    show_review(db, scope, subject, term, records, students)
elif page == "EMIS exchange":
    emis_exchange.render(db, connect, scope, subject, term, records)
elif page == "Workbook decisions":
    st.markdown((ROOT / "DECISIONS.md").read_text())
else:
    topics = topics_for_term(records, subject, term)
    if page == "Enter assessment":
        if not topics:
            st.info("No topics are available for this subject and term.")
            st.stop()
        graded = graded_learners(db, scope, subject, term, topics)
        topic = select_topic(topics, graded, len(students), (*scope, subject, term))
        if topic is None:
            st.stop()
        st.session_state["last_assessed_topic"] = topic["source"]
        st.subheader("Learning objectives")
        if topic["objectives"]:
            items = []
            for objective in topic["objectives"]:
                note = escape(objective["note"].strip())
                detail = f"<small>{note}</small>" if note else ""
                items.append(f'<li><strong>{escape(objective["text"])}</strong>{detail}</li>')
            st.html('<ol class="objective-list">' + "".join(items) + "</ol>")
        else:
            st.caption("This activity has no linked learning objectives. Its assessment criteria are listed in the rubric.")
        show_rubric(topic)
    if not students:
        st.info("Choose Class roster to add a learner for this class, section and year.")
        if page == "Enter assessment":
            back_to_topics()
        st.stop()
    names = {s["id"]: f'{s["roll"]} · {s["name"]}' for s in students}
    if page == "Enter assessment":
        with st.container(border=True, key="assessment_panel"):
            st.subheader("Record assessment")
            confirmed = st.session_state.pop("saved_assessment", None)
            if confirmed and confirmed[1:] == (subject, term, topic["source"]) and confirmed[0] in names:
                statuses = {e["student_id"]: e["status"] for e in db.execute(
                    "SELECT student_id,status FROM activity_record WHERE subject=? AND term=? AND source=? AND status IN ('Absent','Deferred')",
                    (subject,term,topic["source"]))}
                after_save(students, graded[topic["source"]], confirmed[0], scope, names[confirmed[0]], statuses)
            sid = choose_learner(students, scope)
            key = (sid, subject, term, topic["source"])
            old = db.execute("SELECT * FROM evidence WHERE " + data.MATCH, key).fetchone()
            saved = json.loads(old["ratings"]) if old else {}
            observed = json.loads(old["measures"] or "{}") if old else {}
            if term == "II":
                previous_topics = topics_for_term(records, subject, "I")
                equivalent_title = topic["title"].replace("2.1b Balloon Juggling", "2.1 Balloon Juggling")
                prior = next((t for t in previous_topics if t["unit"] == topic["unit"] and
                              t["title"].replace("2.1b Balloon Juggling", "2.1 Balloon Juggling") == equivalent_title), None)
                if prior and not old and db.execute("SELECT 1 FROM activity_record WHERE " + data.MATCH +
                        " AND status='Deferred'", (sid,subject,"I",prior["source"])).fetchone():
                    st.info("This learner’s activity was deferred in Term I.")
            status = st.radio("Activity status", data.STATUSES, horizontal=True,
                              index=data.STATUSES.index(old["status"]) if old else 0, key=str((*key,"status")))
            with st.form(str(key), border=False):
                ratings, notes, measures = {}, {}, {}
                if status == "Assessed":
                    st.caption("Complete each rating and all three feedback fields.")
                    if subject == data.HPE:
                        if old and old["measures"] is None:
                            st.info("Earlier narrative evidence is shown below. Add the observed checklist scores when available.")
                        group_label = None
                        for column, group, label, maximum in data.criteria(topic):
                            if group != group_label:
                                st.markdown(f"**{group}**")
                                group_label = group
                            choices = [0,1] if maximum == 1 else list(range(1,6))
                            measures[column] = st.radio(label, choices, horizontal=True,
                                index=choices.index(observed[column]) if observed.get(column) in choices else None,
                                format_func=(lambda n: ("No (0)", "Yes (1)")[n]) if maximum == 1 else str,
                                key=str((*key,"measure",column)))
                    else:
                        for obj in topic["objectives"]:
                            ref = obj["source"]
                            ratings[ref] = st.radio(obj["text"], LEVELS, horizontal=True, index=LEVELS.index(saved.get(ref, LEVELS[0])), key=str((*key, ref)))
                    for col, (field,label) in zip(st.columns(3), FEEDBACK.items()):
                        notes[field] = col.text_area(label, value=(old[field] or "") if old else "",key=str((*key,field))).strip()
                else:
                    st.caption("Save this status for follow-up. Scores and feedback will be blank.")
                if st.form_submit_button("Save assessment", type="primary"):
                    previous = tuple(old[f] for f in ("status","ratings","strength","weakness","next_step","measures")) if old else None
                    st.session_state["pending_assessment"] = (key,topic,names[sid],ratings,notes,measures,status,previous)
            pending = st.session_state.get("pending_assessment")
            if pending and pending[0] == key:
                missing = missing_entries(topic, *pending[3:7])
                if missing:
                    warn_missing(missing)
                else:
                    confirm_assessment(*pending)
            else:
                discard_save_request()
            back_to_topics()
    else:
        with st.container(border=True):
            sid = choose_learner(students, scope)
        strand_levels = {r["strand"]: r["level"] for r in db.execute(
            "SELECT strand,level FROM judgment WHERE student_id=? AND subject=? AND period=?", (sid, subject, term))}
        st.subheader("Strand ratings")
        st.caption("Saved draft teacher judgments for the selected term.")
        st.dataframe([{"Strand": strand, "Rating": strand_levels.get(strand, "Not rated")}
                      for strand in STRANDS[subject]], hide_index=True, width="stretch")
        st.subheader("Assessment evidence")
        entries = db.execute("SELECT * FROM evidence WHERE student_id=? AND subject=? AND term=? ORDER BY topic", (sid, subject, term)).fetchall()
        labels = {t["source"]: {o["source"]: o["text"] for o in t["objectives"]} for t in topics}
        report = []
        for e in entries:
            groups = {}
            for ref, level in (json.loads(e["ratings"]) or {"": ""}).items():
                objective = labels.get(e["source"], {}).get(ref, ref)
                if objective:
                    groups.setdefault(level or "Unassessed", []).append(objective)
            record_topic = next((t for t in records if t["source"] == e["source"] and t["subject"] == subject), None)
            status = data.evidence_status(e, record_topic) if record_topic else e["status"]
            scores = data.measures_text(record_topic, json.loads(e["measures"] or "{}")) if record_topic else ""
            report.append((e["topic"], groups, e["strength"], e["weakness"], e["next_step"], status, scores))
            blocks = [f"<p>{escape(status)}</p>"]
            if scores:
                blocks.append("<ul>" + "".join(f"<li>{escape(line)}</li>" for line in scores.splitlines()) + "</ul>")
            for level, objectives in groups.items():
                items = "".join(f"<li>{escape(text)}</li>" for text in objectives)
                blocks.append(f'<section><h4>{escape(level)}</h4><ul>{items}</ul></section>')
            feedback = []
            for label, field in (("Strength", "strength"), ("Area for improvement", "weakness"), ("Way forward", "next_step")):
                if e[field] and e[field].strip():
                    feedback.append(f"<div><dt>{label}</dt><dd>{escape(e[field])}</dd></div>")
            if feedback:
                blocks.append("<dl>" + "".join(feedback) + "</dl>")
            if not blocks:
                blocks.append("<p>No observations recorded.</p>")
            st.html(f'<article class="learner-topic"><h3>{escape(e["topic"])}</h3>{"".join(blocks)}</article>')
        if report:
            workbook = learner_workbook(names[sid], year, grade, section, term, subject, report)
            st.download_button("Download individual Excel report", workbook, "learner-report.xlsx",
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        else:
            st.info("Saved assessments for this learner, subject and term appear here.")

        st.caption("For all learners and class topic downloads, open View consolidated results in the menu.")
