import json
from html import escape
import streamlit as st
import assessment_data as data
from curriculum_ui import report_title, clean_title
from assessment_outline import topics_for_term
from learner_picker import choose_learner
from progress_print import STRANDS
from report_excel import learner_workbook


def show_individual(db, scope, subject, term, records, students):
    if not students:
        st.info('Add students in Students to view their results.')
        return
    year, grade, section = scope
    topics = topics_for_term(records, subject, term)
    names = {s['id']: f"{s['roll']} · {s['name']}" for s in students}
    with st.container(border=True):
        sid = choose_learner(students, scope)
    strand_levels = {r["strand"]: r["level"] for r in db.execute(
        "SELECT strand,level FROM judgment WHERE student_id=? AND subject=? AND period=?", (sid, subject, term))}
    st.subheader("Strand ratings")
    st.caption("Saved draft teacher judgments for the selected term.")
    st.dataframe([{"Strand": strand, "Rating": strand_levels.get(strand, "Not rated")}
                  for strand in STRANDS[subject]], hide_index=True, width="stretch")
    st.subheader("Assessment evidence")
    if db.execute("SELECT 1 FROM assessment_draft WHERE student_id=? AND subject=? AND term=?", (sid, subject, term)).fetchone():
        st.info("This student has draft changes. Results below show saved assessments only.")
    entries = db.execute("SELECT * FROM evidence WHERE student_id=? AND subject=? AND term=?", (sid, subject, term)).fetchall()
    order = {t["source"]: i for i, t in enumerate(topics)}
    entries.sort(key=lambda entry: order.get(entry["source"], len(order)))
    labels = {t["source"]: {o["source"]: o["text"] for o in t["objectives"]} for t in topics}
    report = []
    for e in entries:
        groups = {}
        for ref, level in (json.loads(e["ratings"]) or {"": ""}).items():
            objective = labels.get(e["source"], {}).get(ref, "Learning objective")
            if ref and objective:
                groups.setdefault(level or "Unassessed", []).append(objective)
        record_topic = next((t for t in records if t["source"] == e["source"] and t["subject"] == subject), None)
        status = data.display_status(e, record_topic) if record_topic else e["status"]
        scores = data.measures_text(record_topic, json.loads(e["measures"] or "{}")) if record_topic else ""
        title = report_title(record_topic) if record_topic else clean_title(e["topic"])
        report.append((title, groups, e["strength"], e["weakness"], e["next_step"], status, scores))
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
        st.html(f'<article class="learner-topic"><h3>{escape(title)}</h3>{"".join(blocks)}</article>')
    if report:
        workbook = learner_workbook(names[sid], year, grade, section, term, subject, report)
        st.download_button("Download individual Excel report", workbook, "student-report.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    else:
        st.info("Saved assessments for this student, subject and term appear here.")

    st.caption("For all students and class topic downloads, choose Class results above.")
