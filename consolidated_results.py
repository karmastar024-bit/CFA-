"""Class results from saved evidence and teacher-entered strand ratings."""
import streamlit as st

from assessment_data import display_status
from assessment_outline import topics_for_term
from class_report_excel import class_topic_workbook
from emis_exchange import workbook
from progress_print import STRANDS
from curriculum_ui import report_title


def result_rows(db, students, subject, term, topics):
    rows = []
    for member in students:
        entries = {e["source"]: e for e in db.execute(
            "SELECT * FROM evidence WHERE student_id=? AND subject=? AND term=?",
            (member["id"], subject, term))}
        judgments = {j["strand"]: j["level"] for j in db.execute(
            "SELECT strand,level FROM judgment WHERE student_id=? AND subject=? AND period=?",
            (member["id"], subject, term))}
        statuses = [display_status(entries.get(t["source"]), t) for t in topics]
        rows.append({"Roll": member["roll"], "Student": member["name"],
                     **{s: judgments.get(s, "Not rated") for s in STRANDS[subject]},
                     "Completed topics": statuses.count("Completed"),
                     "Absent": statuses.count("Absent"), "Deferred": statuses.count("Deferred")})
    return rows


def show_consolidated(db, scope, subject, term, records, students):
    if not students:
        st.info("This term has no students in its roster or saved evidence. Add students in Students.")
        return
    topics = topics_for_term(records, subject, term)
    rows = result_rows(db, students, subject, term, topics)
    st.caption("Reports include saved assessments only. Unsaved work and drafts are excluded. Saved draft strand ratings for the selected class, subject and term. Enter or update levels in Strand ratings.")
    st.dataframe(rows, hide_index=True, width="stretch")
    st.download_button("Download consolidated results", workbook("Consolidated results", list(rows[0]),
                       [list(r.values()) for r in rows]),
                       f"Consolidated_{scope[0]}_{scope[1]}_{scope[2]}_{subject}_Term_{term}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if not topics:
        st.info("No assessment topics are available for this subject.")
        return
    st.subheader("Whole-class topic report")
    by_source = {t["source"]: t for t in topics}
    sources = list(by_source)
    last = st.session_state.get("last_assessed_topic")
    source = st.selectbox("Topic for class report", sources,
                          index=sources.index(last) if last in by_source else 0,
                          format_func=lambda ref: report_title(by_source[ref]))
    class_rows = [(member, db.execute(
        "SELECT * FROM evidence WHERE student_id=? AND subject=? AND term=? AND source=?",
        (member["id"], subject, term, source)).fetchone()) for member in students]
    class_book = class_topic_workbook(*scope, term, by_source[source], class_rows)
    st.download_button("Download class topic report", class_book, "class-topic-report.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
