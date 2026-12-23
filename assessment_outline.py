from collections import Counter, defaultdict
import streamlit as st
from assessment_data import display_status
from workflow_navigation import navigate

STATUS_LABELS = ('Completed', 'Draft', 'Not started', 'Absent', 'Deferred')


def topics_for_term(records, subject, term):
    available = {}
    for topic in records:
        if topic['subject'] != subject:
            continue
        title = topic.get('name', topic['title']).replace('2.1b Balloon Juggling', '2.1 Balloon Juggling')
        key = (topic['unit'], ' '.join(title.casefold().split()))
        if key not in available or topic['term'] == term:
            available[key] = topic
    return list(available.values())


def planned_sources(db, context):
    return {r[0] for r in db.execute('SELECT source FROM term_plan WHERE year=? AND grade=? AND section=? AND subject=? AND term=?', context)}


def topic_statuses(db, students, subject, term, topics):
    result = {}
    for student in students:
        entries = {r['source']: r for r in db.execute('SELECT * FROM evidence WHERE student_id=? AND subject=? AND term=?', (student['id'], subject, term))}
        drafts = {r[0] for r in db.execute('SELECT source FROM assessment_draft WHERE student_id=? AND subject=? AND term=?', (student['id'], subject, term))}
        for topic in topics:
            result[(student['id'], topic['source'])] = display_status(entries.get(topic['source']), topic, topic['source'] in drafts)
    return result


def show_counts(counts, total):
    st.progress(counts['Completed'] / total if total else 0,
                text=f"{counts['Completed']} of {total} planned assessments completed")
    st.caption(' · '.join(f'{counts[label]} {label.lower()}' for label in STATUS_LABELS))


def show_plan(db, topics, context):
    planned = planned_sources(db, context)
    labels = {t['source']: f"{t['unit']} · {t['title']}" for t in topics}
    with st.expander('Choose topics for this term', expanded=not planned):
        st.caption('Select the topics you intend to assess. Only these topics count towards term progress.')
        with st.form(f'plan_{context}'):
            selected = st.multiselect('Topics for this term', list(labels), default=[s for s in labels if s in planned], format_func=labels.get)
            if st.form_submit_button('Save term plan', type='primary'):
                with db:
                    db.execute('DELETE FROM term_plan WHERE year=? AND grade=? AND section=? AND subject=? AND term=?', context)
                    db.executemany('INSERT INTO term_plan VALUES(?,?,?,?,?,?)', [(*context, s) for s in selected])
                st.success('Term plan saved.')
                planned = set(selected)
    return planned


def back_to_topics():
    st.button('Back to topics', icon=':material/arrow_back:', on_click=navigate, args=({'opened_assessment_topic': None},))


def select_topic(db, topics, students, context):
    selected = st.session_state.get('opened_assessment_topic')
    current = next((t for t in topics if selected == (context, t['source'])), None)
    if current:
        return current
    planned = show_plan(db, topics, context)
    statuses = topic_statuses(db, students, context[-2], context[-1], topics)
    view = st.radio('Show topics', ['This term', 'All topics'], index=0 if planned else 1, horizontal=True)
    query = st.text_input('Find a topic', placeholder='Search by topic or unit').strip().casefold()
    groups = defaultdict(list)
    for topic in topics:
        if view == 'This term' and topic['source'] not in planned:
            continue
        if query and query not in (topic['title'] + ' ' + topic['unit']).casefold():
            continue
        groups[topic['unit']].append(topic)
    if not groups:
        st.info('Choose topics for this term above, or select All topics.' if not planned else 'No topics match this selection.')
    for unit, members in groups.items():
        with st.expander(f'{unit} · {len(members)} {"topic" if len(members) == 1 else "topics"}', expanded=bool(planned or query)):
            sources = [t['source'] for t in topics if t['unit'] == unit and t['source'] in planned]
            counts = Counter(statuses[(s['id'], src)] for s in students for src in sources)
            if sources and students:
                show_counts(counts, len(sources) * len(students))
            for topic in members:
                left, right = st.columns([3, 2], vertical_alignment='center')
                left.button(topic['title'], key=f"open_{context}_{topic['source']}", width='stretch',
                            on_click=navigate, args=({'opened_assessment_topic': (context, topic['source'])},))
                count = Counter(statuses[(s['id'], topic['source'])] for s in students)
                summary = f"{count['Completed']}/{len(students)} completed" if students else 'No students yet'
                right.caption(summary + (' · Outside term plan' if topic['source'] not in planned else ''))
    return None


def show_overview(db, scope, subject, term, records, students):
    topics = topics_for_term(records, subject, term)
    context = (*scope, subject, term)
    planned = planned_sources(db, context)
    statuses = topic_statuses(db, students, subject, term, topics)
    a, b = st.columns(2)
    a.metric('Students', len(students))
    b.metric('Topics planned', len(planned))
    if not students:
        st.info('Start by adding your students. Then choose the topics you will teach this term.')
        st.button('Add students', on_click=navigate, args=({'page': 'Students'},), type='primary')
        return
    # Work started through All topics must remain reachable even without a term plan.
    outside = [(t, s) for t in topics if t['source'] not in planned for s in students
               if statuses[(s['id'], t['source'])] == 'Draft']
    if outside:
        with st.expander(f'Drafts outside the term plan ({len(outside)})', expanded=not planned):
            for t, s in outside:
                st.button(f"Resume {t['unit']} · {t['title']} · {s['name']} (roll {s['roll']})",
                          key=f"resume_{s['id']}_{t['source']}", on_click=navigate,
                          args=({'page': 'Assessments', 'opened_assessment_topic': (context, t['source']),
                                 f'active_learner_{scope}': s['id'], 'student_filter': 'All', 'student_search': ''},))
    if not planned:
        st.info('Choose the topics for this term to track class progress.')
        st.button('Plan assessments', on_click=navigate, args=({'page': 'Assessments', 'opened_assessment_topic': None},), type='primary')
        return
    chosen = [t for t in topics if t['source'] in planned]
    counts = Counter(statuses[(s['id'], t['source'])] for s in students for t in chosen)
    show_counts(counts, len(students) * len(chosen))
    resume = next(((t, s) for status in ('Draft', 'Not started') for t in chosen for s in students
                   if statuses[(s['id'], t['source'])] == status), None)
    if resume:
        topic, student = resume
        st.button('Continue assessing', type='primary', on_click=navigate,
                  args=({'page': 'Assessments', 'opened_assessment_topic': (context, topic['source']),
                         f'active_learner_{scope}': student['id'], 'student_filter': 'All', 'student_search': ''},))
        st.caption(f"{topic['unit']} · {topic['title']} · {student['name']}")
    elif counts['Absent'] or counts['Deferred']:
        st.info('All other planned assessments are complete. Follow up on absent and deferred students.')
    else:
        st.success('All planned assessments are complete. Review the strand ratings next.')
    rows = []
    for t in chosen:
        count = Counter(statuses[(s['id'], t['source'])] for s in students)
        rows.append({'Unit': t['unit'], 'Topic': t['title'], **{label: count[label] for label in STATUS_LABELS}})
    st.dataframe(rows, hide_index=True, width='stretch')
    st.button('Open assessments', on_click=navigate, args=({'page': 'Assessments', 'opened_assessment_topic': None},))
