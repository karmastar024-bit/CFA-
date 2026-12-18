from collections import defaultdict
import json

import streamlit as st


from assessment_data import evidence_status


def topics_for_term(records, subject, term):
    """Prefer the selected term's rubric while offering the whole grade curriculum."""
    available = {}
    for topic in records:
        if topic["subject"] != subject:
            continue
        title = topic["title"]
        # The two PP HPE workbooks spell the same Balloon Juggling activity differently.
        if subject == "Health and Physical Education" and topic["grade"] == "PP":
            title = title.replace("2.1b Balloon Juggling", "2.1 Balloon Juggling")
        key = (topic["unit"], title)
        if key not in available or topic["term"] == term:
            available[key] = topic
    return list(available.values())


def graded_learners(db, scope, subject, term, topics):
    by_source = {topic["source"]: topic for topic in topics}
    graded = defaultdict(set)
    entries = db.execute("""SELECT e.* FROM evidence e JOIN student s ON s.id=e.student_id
        WHERE s.year=? AND s.grade=? AND s.section=? AND s.roll IS NOT NULL
        AND e.subject=? AND e.term=?""", (*scope, subject, term))
    for entry in entries:
        topic = by_source.get(entry["source"])
        if not topic:
            continue
        if evidence_status(entry, topic) == "Assessed":
            graded[entry["source"]].add(entry["student_id"])
    return graded


def back_to_topics():
    st.button("Back to units and topics", icon=":material/arrow_back:",
              on_click=st.session_state.pop, args=("opened_assessment_topic", None))


def select_topic(topics, graded, class_size, context):
    groups = defaultdict(list)
    for topic in topics:
        groups[topic["unit"]].append(topic)
    selection = "opened_assessment_topic"
    current = next((t for t in topics if st.session_state.get(selection) == (context, t["source"])), None)
    if current:
        st.caption(current["unit"])
        st.header(current["title"])
        return current
    st.session_state.pop(selection, None)
    st.subheader("Units and topics")
    st.caption("Choose any topic taught this term. A unit can span both terms.")
    for unit, members in groups.items():
        count = sum(len(graded[t["source"]]) for t in members)
        with st.expander(f"{unit} · {len(members)} topics", expanded=False):
            if class_size:
                total = class_size * len(members)
                st.progress(count / total, text=f"{count} of {total} learner assessments recorded this term across all topics")
            for topic in members:
                source = topic["source"]
                title, status = st.columns([4, 1], vertical_alignment="center")
                title.button(topic["title"], key=f"open_{context}_{source}", width="stretch",
                             type="tertiary",
                             on_click=st.session_state.update, args=({selection: (context, source)},))
                status.caption(f"{len(graded[source])}/{class_size} assessed")
    return None


def after_save(students, assessed, sid, scope, learner, pending_status):
    st.success(f"Assessment saved for {learner}.")
    ids = [s["id"] for s in students]
    position = ids.index(sid)
    remaining = [s for s in students if s["id"] not in assessed]
    if not remaining:
        st.success("Every active learner has been assessed for this topic.")
        return
    following = next((s for s in students[position+1:] if s["id"] not in assessed), None)
    if following is None:
        names = ", ".join(f"{s['name']} (roll {s['roll']})" for s in remaining)
        st.warning(f"You reached the end of the roster. Still to assess: {names}.")
        following = remaining[0]
    needs_first_entry = [s for s in remaining if s["id"] not in pending_status]
    if needs_first_entry:
        following = next((s for s in needs_first_entry if ids.index(s["id"]) > position), needs_first_entry[0])
    elif all(s["id"] in pending_status for s in remaining):
        if position < len(ids)-1:
            st.info("Follow up with " + ", ".join(f"{s['name']} ({pending_status[s['id']]})" for s in remaining))
        return
    st.session_state[f"active_learner_{scope}"] = following["id"]
