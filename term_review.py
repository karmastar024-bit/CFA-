import json
from datetime import datetime, timezone

import streamlit as st

from assessment_data import LEVELS, evidence_status, display_status
from assessment_outline import topics_for_term
from learner_picker import choose_learner
from school_settings import defaults
from progress_print import CHARACTER, QUALITIES, STRANDS, draft_report


def topic_suggestion(topic, entry):
    if not entry or not topic.get("objective_mean") or evidence_status(entry, topic) != "Assessed":
        return ""
    ratings = json.loads(entry["ratings"])
    values = [LEVELS.index(ratings[o["source"]]) for o in topic["objectives"]]
    # Workbook cutoffs are inclusive at 1.5, 2.5, 3.5 and 4.5.
    return LEVELS[(2 * sum(values) + len(values)) // (2 * len(values))]


def show_review(db, scope, subject, term, records, students):
    if not students:
        st.info("This term has no students in its roster or saved evidence.")
        return
    topics = topics_for_term(records,subject,term)
    context = (*scope,subject,term)
    planned = {r[0] for r in db.execute("""SELECT source FROM term_plan
                    WHERE year=? AND grade=? AND section=? AND subject=? AND term=?""",context)}
    sid = choose_learner(students, scope)
    if sid is None:
        return
    drafts = {r[0] for r in db.execute("SELECT source FROM assessment_draft WHERE student_id=? AND subject=? AND term=?",
                                       (sid, subject, term))}
    entries = {r["source"]:r for r in db.execute("SELECT * FROM evidence WHERE student_id=? AND subject=? AND term=?",
                                                 (sid,subject,term))}
    rows, count = [], 0
    for t in topics:
        src = t["source"]
        if src not in planned and src not in entries and src not in drafts:
            continue
        entry = entries.get(src)
        status = display_status(entry, t, src in drafts)
        count += int(src in planned and status == "Completed")
        rows.append({"Unit": t["unit"], "Topic":t["title"],"Planned":src in planned,"Status":status,
                     "Suggested topic level":topic_suggestion(t,entry) if status == "Completed" else ""})
    st.subheader("Evidence for this student")
    if planned:
        st.progress(count/len(planned),text=f"{count} of {len(planned)} planned topics assessed")
        if count < len(planned):
            st.caption("Outstanding topics are listed below. Set the minimum evidence for a proficiency decision with your assessment lead.")
    else:
        st.info("Choose topics in Assessments to track coverage against your term plan.")
    if rows:
        st.dataframe(rows,hide_index=True)
    st.subheader("Strand rating")
    st.caption("Review evidence before entering a draft level. Record the basis for your decision, including any departure from the topic suggestions.")
    previous = list(db.execute("""SELECT * FROM judgment WHERE student_id=? AND subject=?
                               ORDER BY CASE period WHEN 'I' THEN 1 WHEN 'II' THEN 2 ELSE 3 END,strand""",(sid,subject)))
    if previous:
        st.dataframe([{"Period":r["period"],"Strand":r["strand"],"Strand rating":r["level"],
                       "Teacher":r["teacher"],"Reason":r["reason"]} for r in previous],hide_index=True)
    period = st.radio("Rating period",(term, "Annual"),horizontal=True,key=f"period_{sid}_{subject}_{term}",
                      format_func=lambda value: "Annual" if value == "Annual" else f"Term {value}")
    strand = st.radio("Report strand", STRANDS[subject], horizontal=True, key=f"strand_{sid}_{subject}")
    jkey = (sid,subject,period,strand)
    saved = next((r for r in previous if r["period"]==period and r["strand"]==strand),None)
    if st.session_state.pop("rating_saved", None) == jkey:
        st.success(f"{strand} rating saved.")
    with st.form(f"judgment_{jkey}"):
        level=st.selectbox("Teacher’s level",LEVELS[1:],index=LEVELS[1:].index(saved["level"]) if saved else None)
        teacher=st.text_input("Teacher name",value=saved["teacher"] if saved else defaults(db, scope, subject).get("subject_teacher", ""))
        reason=st.text_area("Evidence and reason",value=saved["reason"] if saved else "")
        if st.form_submit_button("Save strand rating"):
            if not level or not teacher.strip() or not reason.strip():
                st.warning("Enter a level, teacher name and the evidence used.")
            else:
                with db:
                    db.execute("""INSERT INTO judgment VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(student_id,subject,period,strand)
                        DO UPDATE SET level=excluded.level,teacher=excluded.teacher,reason=excluded.reason,updated=excluded.updated""",
                        (*jkey,level,teacher.strip(),reason.strip(),datetime.now(timezone.utc).isoformat(timespec="seconds")))
                st.session_state["rating_saved"] = jkey
                st.rerun()


def render_print(db,sid,member,scope,term,subject):
    st.subheader("Two-sided progress report")
    st.caption("School and teacher details are prefilled from Settings & help. Prepare the school’s Front and Back form for review. Use the attendance register for days present. Subject and parent signatures are collected on paper.")
    details={r["term"]:json.loads(r["data"]) for r in db.execute("SELECT * FROM report_details WHERE student_id=?",(sid,))}
    shared = defaults(db, scope, subject)
    for period in ("I", "II"):
        saved = details.get(period, {})
        details[period] = {**shared, **saved}
        if 'subject_teachers' in saved:
            details[period]['subject_teacher'] = saved['subject_teachers'].get(subject, shared.get('subject_teacher', ''))
    d = details[term]
    with st.expander("Attendance, character and report details"):
        with st.form(f"print_fields_{sid}_{term}_{subject}"):
            fields={}
            for key,label in (("school","School"),("class_teacher","Class teacher"),("subject_teacher","Subject teacher"),
                              ("attendance_source","Attendance register or reference")):
                fields[key]=st.text_input(label,value=d.get(key,"")).strip()
            for key,label in (("present","Days present"),("possible","School days")):
                fields[key]=st.number_input(label,min_value=0,value=d.get(key),step=1)
            for label in QUALITIES:
                old=d.get(label)
                fields[label]=st.selectbox(label,CHARACTER,index=CHARACTER.index(old) if old in CHARACTER else None)
            fields["comments"]=st.text_area("General comments for this term",value=d.get("comments",""))
            if st.form_submit_button("Save report details"):
                entered=fields["present"] is not None or fields["possible"] is not None
                if entered and (not fields["attendance_source"] or fields["possible"] is None or fields["present"] is None
                                or fields["present"]>fields["possible"]):
                    st.error("Provide the register reference and both day counts. Days present must be within school days.")
                else:
                    fields['subject_teachers'] = {**d.get('subject_teachers', {}), subject: fields['subject_teacher']}
                    with db:
                        db.execute("""INSERT INTO report_details VALUES(?,?,?) ON CONFLICT(student_id,term)
                            DO UPDATE SET data=excluded.data""",(sid,term,json.dumps(fields)))
                    details[term]=fields
                    st.success("Report details saved.")
    j=list(db.execute("SELECT * FROM judgment WHERE student_id=?",(sid,)))
    code=db.execute("SELECT code FROM emis_link WHERE student_id=?",(sid,)).fetchone()
    draft=draft_report(member["name"],scope,term,code[0] if code else "",details,j)
    st.download_button("Download draft progress report",draft,f"Progress_{scope[0]}_{member['roll']}_draft.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

