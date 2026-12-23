import streamlit as st
from workflow_navigation import guard_widget, navigate, remember


def choose_learner(students, scope, statuses=None):
    key = f'active_learner_{scope}'
    if statuses is not None:
        left, right = st.columns([2, 1])
        query = left.text_input('Find a student', key='student_search', placeholder='Name or roll number',
                                on_change=guard_widget, args=('student_search',)).strip().casefold()
        filtering = right.selectbox('Assessment status', ['All', 'Not started', 'Draft', 'Completed', 'Absent', 'Deferred'],
                                    key='student_filter', on_change=guard_widget, args=('student_filter',))
        remember('student_search', st.session_state['student_search'])
        remember('student_filter', filtering)
        visible = [s for s in students if (not query or query in s['name'].casefold() or query in s['roll'].casefold())
                   and (filtering == 'All' or statuses[s['id']] == filtering)]
    else:
        visible = students
    if not visible:
        st.info('No students match. Change the search or assessment status filter.')
        return None
    ids = [s['id'] for s in visible]
    if st.session_state.get(key) not in ids:
        st.session_state[key] = ids[0]
    names = {s['id']: f"{s['roll']} · {s['name']}" + (f" — {statuses[s['id']]}" if statuses else '') for s in visible}
    sid = st.selectbox('Student', ids, format_func=names.get, key=key, on_change=guard_widget, args=(key,))
    remember(key, sid)
    pos = ids.index(sid)
    a, b, c = st.columns([1, 2, 1])
    a.button('Previous student', disabled=pos == 0, on_click=navigate, args=({key: ids[max(0, pos-1)]},))
    b.caption(f'Student {pos+1} of {len(ids)}' + (' matching this filter' if statuses else ''))
    c.button('Next student', disabled=pos == len(ids)-1, on_click=navigate, args=({key: ids[min(len(ids)-1, pos+1)]},))
    return sid
