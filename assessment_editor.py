import json
import sqlite3
from html import escape

import streamlit as st
import assessment_data as data
from assessment_outline import back_to_topics, topic_statuses
from learner_picker import choose_learner
from rubric_view import show_rubric, objective_guidance
from workflow_navigation import clear_editor
from curriculum_ui import clean_title


def mark_dirty():
    st.session_state['assessment_dirty'] = True


def save_buffer(connect, *, draft=False):
    buffer = st.session_state.get('assessment_buffer')
    if not buffer:
        return False
    db = connect()
    try:
        data.save_work(db, buffer['key'], buffer['topic'], buffer['payload'], st.session_state['assessment_baseline'], draft=draft)
        st.session_state['assessment_baseline'] = data.record_snapshot(db, buffer['key'])
        st.session_state['editor_initial'] = buffer['payload']
        st.session_state['assessment_dirty'] = False
        st.session_state.pop('assessment_errors', None)
        return True
    except (ValueError, sqlite3.Error) as exc:
        st.session_state['save_error'] = str(exc)
        return False
    finally:
        db.close()


def finish_save(connect, mode, students, sid, scope):
    if not save_buffer(connect, draft=mode == 'draft'):
        return
    st.session_state['assessment_notice'] = 'Draft saved. Complete it later from Overview or Assessments.' if mode == 'draft' else 'Assessment saved.'
    st.session_state.pop('overwrite_request', None)
    # A status filter must not silently move to another student after Save.
    st.session_state['navigate_after_save'] = {f'active_learner_{scope}': sid, 'student_filter': 'All', 'student_search': ''}
    if mode == 'next':
        ids = [s['id'] for s in students]
        index = ids.index(sid)
        if index + 1 < len(ids):
            st.session_state['assessment_notice'] = f"Assessment saved for {students[index]['name']} (roll {students[index]['roll']})."
            st.session_state['scroll_to_assessment'] = True
            st.session_state['navigate_after_save'] = {f'active_learner_{scope}': ids[index + 1], 'student_filter': 'All', 'student_search': ''}
        else:
            st.session_state['assessment_notice'] += ' You have reached the last student.'


def show_editor(db, connect, scope, subject, term, topic, students):
    back_to_topics()
    st.subheader(f"{topic['unit']} · {topic['title']}")
    if not students:
        st.info('Add students in Students before entering assessments.')
        with st.expander('View full rubric'):
            show_rubric(topic)
        with st.expander('Curriculum reference'):
            st.text(topic['source'])
            st.text(topic['tool'])
        return
    status_map = topic_statuses(db, students, subject, term, [topic])
    statuses = {s['id']: status_map[(s['id'], topic['source'])] for s in students}
    sid = choose_learner(students, scope, statuses)
    if sid is None:
        return
    student = next(s for s in students if s['id'] == sid)
    key = (sid, subject, term, topic['source'])
    if st.session_state.get('editor_key') != key:
        clear_editor()
        old, draft = data.record_snapshot(db, key)
        raw = json.loads(draft) if draft else {
            'status': old['status'] if old else 'Assessed',
            'ratings': json.loads(old['ratings']) if old else {},
            'measures': json.loads(old['measures'] or '{}') if old else {},
            'notes': {f: (old[f] or '') if old else '' for f in data.FEEDBACK}}
        st.session_state['editor_key'] = key
        st.session_state['assessment_baseline'] = (old, draft)
        st.session_state['edit_status'] = raw['status']
        for obj in topic['objectives']:
            level = raw['ratings'].get(obj['source'])
            st.session_state['edit_rating_' + obj['source']] = level if level in data.LEVELS[1:] else None
        for col, _, _, _ in data.criteria(topic):
            st.session_state['edit_measure_' + col] = raw['measures'].get(col)
        for field in data.FEEDBACK:
            st.session_state['edit_' + field] = raw['notes'].get(field, '')
        st.session_state['editor_initial'] = None
    with st.container(key='assessment_identity'):
        st.html(f'<div class="assessment-identity"><strong>{escape(student["name"])} · Roll {escape(student["roll"])}</strong>'
                f'<span>{escape(topic["unit"])} · {escape(topic["title"])}</span>'
                f'<small>Class {escape(scope[1])} {escape(scope[2])} · {scope[0]} · Term {term} · {escape(subject)}</small></div>')
    if note := st.session_state.pop('assessment_notice', None):
        st.success(note)
    if st.session_state.pop('scroll_to_assessment', False):
        # Bring the next student's participation and first rating back into view.
        st.html("""<span id="next-student-start"></span><script>
            requestAnimationFrame(() => document.getElementById('next-student-start')
                ?.scrollIntoView({block: 'start'}));
        </script>""", unsafe_allow_javascript=True)
    if error := st.session_state.pop('save_error', None):
        st.error(error)
    if st.session_state['assessment_baseline'][1]:
        st.info('Draft loaded. Draft changes are excluded from reports until you save a completed assessment.')
    if term == 'II' and not st.session_state['assessment_baseline'][0]:
        deferred = db.execute("""SELECT topic,source FROM evidence WHERE student_id=? AND subject=?
                               AND term='I' AND status='Deferred'""", (sid, subject))
        if any(row['source'] == topic['source'] or clean_title(row['topic']) == topic['name'] for row in deferred):
            st.info('This assessment was deferred in Term I.')
    status = st.radio('Participation', data.STATUSES, horizontal=True, key='edit_status',
                      format_func=lambda s: 'Assess now' if s == 'Assessed' else s,
                      on_change=mark_dirty)
    errors = st.session_state.get('assessment_errors', False)
    ratings, measures, notes = {}, {}, {}
    if status == 'Assessed':
        st.subheader('Ratings')
        if subject == data.HPE:
            if topic['objectives']:
                with st.expander('Learning objectives'):
                    for i, obj in enumerate(topic['objectives'], 1):
                        st.write(f"{i}. {obj['text']}")
            for number, (column, group, label, maximum) in enumerate(data.criteria(topic), 1):
                with st.container(border=True):
                    st.caption(group)
                    choices = [0, 1] if maximum == 1 else list(range(1, 6))
                    measures[column] = st.radio(f'{number}. {label}', choices, index=None, horizontal=True,
                        key='edit_measure_' + column, on_change=mark_dirty,
                        format_func=(lambda n: ('No (0)', 'Yes (1)')[n]) if maximum == 1 else str)
                    source = next((c for g in topic.get('groups', []) for c in g['criteria'] if c['column'] == column), None)
                    if source:
                        st.caption('\n\n'.join(line for line in source['lines'] if line.strip() != label))
                    if errors and measures[column] is None:
                        st.error('Choose an observation for this criterion.')
        else:
            for i, objective in enumerate(topic['objectives'], 1):
                with st.container(border=True):
                    st.markdown(f"**{i}. {objective['text']}**")
                    if objective.get('note'):
                        st.caption(objective['note'])
                    guides = objective_guidance(topic, objective)
                    if guides:
                        with st.expander('Rating guidance'):
                            for level in data.LEVELS[1:]:
                                if level in guides:
                                    st.markdown(f'**{level}:** {guides[level]}')
                    else:
                        with st.expander('Rating guidance — topic rubric'):
                            st.caption('Use the original rubric below to select this objective’s rating.')
                            show_rubric(topic)
                    ratings[objective['source']] = st.radio(f'Rating for objective {i}', data.LEVELS[1:], index=None,
                        horizontal=True, key='edit_rating_' + objective['source'], on_change=mark_dirty)
                    if ratings[objective['source']] in guides:
                        st.caption(guides[ratings[objective['source']]])
                    if errors and not ratings[objective['source']]:
                        st.error('Choose a rating for this objective.')
        st.subheader('Feedback')
        for field, label in data.FEEDBACK.items():
            notes[field] = st.text_area(label, key='edit_' + field, on_change=mark_dirty).strip()
            if errors and not notes[field]:
                st.error(f'Enter {label.lower()} to complete this assessment, or save a draft.')
    else:
        st.info(f'Saving {status} records participation only and clears scores and feedback for this topic.')
        # Keep unsaved observations in a draft if the participation status changes.
        ratings = {o['source']: st.session_state.get('edit_rating_' + o['source']) for o in topic['objectives']}
        measures = {c: st.session_state.get('edit_measure_' + c) for c, _, _, _ in data.criteria(topic)}
        notes = {f: st.session_state.get('edit_' + f, '') for f in data.FEEDBACK}
        for widget_key in list(st.session_state):
            if widget_key.startswith('edit_') and widget_key != 'edit_status':
                st.session_state[widget_key] = st.session_state[widget_key]
    payload = {'status': status, 'ratings': ratings, 'notes': notes, 'measures': measures}
    if st.session_state.get('editor_initial') is None:
        st.session_state['editor_initial'] = payload
    st.session_state['assessment_dirty'] = payload != st.session_state['editor_initial']
    st.session_state['assessment_buffer'] = {'key': key, 'topic': topic, 'payload': payload}
    st.caption('Unsaved changes' if st.session_state['assessment_dirty'] else 'No unsaved changes')
    if errors and data.missing_entries(topic, ratings, notes, measures, status):
        st.error('Complete the highlighted fields above or save a draft.')
    def submit(mode):
        current = {
            'status': st.session_state['edit_status'],
            'ratings': {o['source']: st.session_state.get('edit_rating_' + o['source']) for o in topic['objectives']} if subject != data.HPE else {},
            'measures': {col: st.session_state.get('edit_measure_' + col) for col, _, _, _ in data.criteria(topic)},
            'notes': {f: st.session_state.get('edit_' + f, '').strip() for f in data.FEEDBACK}}
        st.session_state['assessment_buffer']['payload'] = current
        missing = data.missing_entries(topic, current['ratings'], current['notes'], current['measures'], current['status'])
        if mode != 'draft' and missing:
            st.session_state['assessment_errors'] = True
            return
        old = st.session_state['assessment_baseline'][0]
        has_scores = (old and (json.loads(old['ratings']) or json.loads(old['measures'] or '{}') or any(old[f] for f in data.FEEDBACK))) or (
            any(current['ratings'].values()) or any(v is not None for v in current['measures'].values()) or any(current['notes'].values()))
        if mode != 'draft' and current['status'] != 'Assessed' and has_scores:
            st.session_state['overwrite_request'] = mode
        else:
            finish_save(connect, mode, students, sid, scope)
    a, b, c = st.columns(3)
    a.button('Save draft', width='stretch', on_click=submit, args=('draft',))
    b.button('Save', width='stretch', on_click=submit, args=('save',))
    c.button('Save & next student', type='primary', width='stretch', on_click=submit, args=('next',))
    if st.session_state.get('overwrite_request'):
        @st.dialog('Replace saved assessment', on_dismiss=lambda: st.session_state.pop('overwrite_request', None))
        def confirm():
            st.warning(f'Saving {status} removes scores, feedback and any draft for {student["name"]} in this topic.')
            if st.button('Replace scores', type='primary', on_click=finish_save,
                         args=(connect, st.session_state['overwrite_request'], students, sid, scope)):
                st.rerun()
            if st.button('Keep editing', on_click=lambda: st.session_state.pop('overwrite_request', None)):
                st.rerun()
        confirm()
    with st.expander('View full rubric'):
        show_rubric(topic)
    with st.expander('Curriculum reference'):
        st.text(topic['source'])
        st.text(topic['tool'])
