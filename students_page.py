import sqlite3
from datetime import date
import streamlit as st
import assessment_data as data
from database import connect
from roster_excel import read_roster, template_bytes
from workflow_navigation import clear_editor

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
                clear_editor()
                st.session_state.pop("saved_assessment", None)
                st.session_state.pop("pending_emis", None)
                st.session_state.pop(f"active_learner_{scope}", None)
                st.session_state["roster_import_message"] = f"{name} and all their saved records were permanently deleted."
            close_roster_dialog()
            st.rerun()


def roster_date(label, year, key):
    start, end = date(year, 1, 1), date(year, 12, 31)
    return st.date_input(label, min(max(date.today(), start), end), min_value=start, max_value=end, key=f"{key}_{year}")



def show_students(db, scope, term, students):
    year, grade, section = scope
    if message := st.session_state.pop("roster_import_message", None):
        st.success(message)
    with st.expander("Upload a class roster from Excel", expanded=not students):
        st.download_button("Download Excel template", template_bytes(), "Class_Roster_Template.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        st.caption("Enter one student per row on the Roster sheet. Use text for roll numbers with leading zeros.")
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
                    preview.append({"Roll": roll, "Student": name, "Status": status})
                st.write(f"Preview for Class {grade} {section} · {year}")
                st.dataframe(preview, hide_index=True)
                join_day = roster_date("Roster enrolment date", year, f"import_day_{scope}")
                if conflict:
                    st.error("Correct the conflicting roll numbers in Excel and upload again.")
                elif not new_rows:
                    st.info("No new students to import.")
                elif st.button(f"Import {len(new_rows)} students", type="primary"):
                    try:
                        with db:
                            for _, _, _, roll, name in new_rows:
                                data.add_learner(db, scope, roll, name, term, join_day)
                        st.session_state["roster_import_message"] = f"Added {len(new_rows)} students to Class {grade} {section} for {year}."
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("The roster changed during import. Refresh to review the updated preview.")
            except ValueError as exc:
                st.error(str(exc))
    with st.form("roster", clear_on_submit=True):
        left, right = st.columns([1, 3])
        roll = left.text_input("Roll number").strip()
        name = right.text_input("Student name").strip()
        if st.form_submit_button("Add student", type="primary"):
            if not roll or not name:
                st.error("Enter a roll number and name.")
            else:
                st.session_state["roster_change"] = ("Add", scope, roll, name, None, term)
    if students:
        with st.container(border=True, key="roster_table"):
            roll_col, name_col, action_col = st.columns([1, 3, 1])
            for column, heading in zip((roll_col, name_col, action_col), ("Roll", "Student", "Action")):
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
        st.info("Add the first student above.")
    change = st.session_state.get("roster_change")
    if change and change[1] == scope and change[-1] == term:
        confirm_roster_change(*change)
    else:
        close_roster_dialog()
