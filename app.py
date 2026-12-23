import json
import sys
from importlib import invalidate_caches, reload
from pathlib import Path
import streamlit as st

ROOT = Path(__file__).resolve().parent


def refresh_legacy_workspace():
    """Recover from a live Cloud update that retained the pre-Overview modules."""
    outline = sys.modules.get('assessment_outline')
    data_module = sys.modules.get('assessment_data')
    if not (hasattr(outline, 'graded_learners') and not hasattr(outline, 'show_overview')
            or hasattr(data_module, 'store_evidence') and not hasattr(data_module, 'display_status')):
        return

    # Reload dependencies before callers that imported their functions by name.
    invalidate_caches()
    for name in ('assessment_data', 'assessment_outline', 'emis_exchange', 'learner_picker',
                 'rubric_view', 'class_report_excel', 'report_excel', 'roster_excel',
                 'consolidated_results', 'term_review'):
        module = sys.modules.get(name)
        if module is not None and Path(module.__file__).resolve() == ROOT / f'{name}.py':
            reload(module)


refresh_legacy_workspace()

import emis_exchange
import assessment_data as data
from database import connect
from branding import show_branding
from curriculum_ui import prepare_curriculum
from workflow_navigation import navigate, apply_navigation, guard_widget, remember, show_navigation_guard, browser_leave_guard
from assessment_outline import topics_for_term, select_topic, show_overview
from assessment_editor import show_editor
from students_page import show_students
from individual_results import show_individual
from consolidated_results import show_consolidated
from term_review import show_review, render_print
from learner_picker import choose_learner
from school_settings import show_settings

st.set_page_config(page_title='CFA Teacher Workspace', page_icon='📚', layout='wide')


@st.cache_data
def curriculum(source_modified, labels_modified):
    # Refresh cached titles when the workbook data or its display rules change.
    return prepare_curriculum(json.loads((ROOT / 'curriculum.json').read_text()))


if updates := st.session_state.pop('navigate_after_save', None):
    apply_navigation(updates)
db = connect()
st.html((ROOT / 'workspace.css').read_text())
show_branding()
st.sidebar.html('<div class="masthead"><strong>CFA workspace</strong><span>Assess · Review · Report</span></div>')
pages = {'Overview': 'dashboard', 'Students': 'groups', 'Assessments': 'edit_note',
         'Strand ratings': 'fact_check', 'Reports': 'summarize', 'Settings & help': 'settings'}
page = st.session_state.setdefault('page', 'Overview')
for label, icon in pages.items():
    st.sidebar.button(label, icon=f':material/{icon}:', key='nav_' + label, width='stretch',
                      type='primary' if page == label else 'tertiary', on_click=navigate, args=({'page': label},))
st.sidebar.caption('Your class and term selections stay the same as you move between pages.')
with st.container(key='context_bar', border=True):
    a, b, c, d, e = st.columns([1, 1, 1, 2, 1])
    year = a.number_input('Year', 2020, 2100, 2026, key='year', on_change=guard_widget, args=('year',))
    grade = b.selectbox('Class', ['PP', 'I', 'II', 'III', 'IV', 'V', 'VI'], key='grade', on_change=guard_widget, args=('grade',))
    section = c.text_input('Section', 'A', key='section', on_change=guard_widget, args=('section',)).strip().upper()
    topics = curriculum((ROOT / 'curriculum.json').stat().st_mtime_ns, (ROOT / 'curriculum_ui.py').stat().st_mtime_ns)
    records = [x for x in topics if x['grade'] == grade]
    subjects = sorted({x['subject'] for x in records})
    if st.session_state.get('subject') not in subjects:
        st.session_state['subject'] = subjects[0]
    subject = d.selectbox('Subject', subjects, key='subject', on_change=guard_widget, args=('subject',))
    term = e.selectbox('Term', ['I', 'II'], key='term', on_change=guard_widget, args=('term',))
    for widget_key in ('year', 'grade', 'section', 'subject', 'term'):
        remember(widget_key, st.session_state[widget_key])

st.title(page)
if not section:
    st.info('Enter a section to open its students and assessments.')
else:
    scope = (year, grade, section)
    students = data.report_roster(db, scope, term)
    if page == 'Overview':
        show_overview(db, scope, subject, term, records, students)
    elif page == 'Students':
        show_students(db, scope, term, emis_exchange.roster(db, scope))
    elif page == 'Assessments':
        topics = topics_for_term(records, subject, term)
        topic = select_topic(db, topics, students, (*scope, subject, term))
        if topic:
            st.session_state['last_assessed_topic'] = topic['source']
            show_editor(db, connect, scope, subject, term, topic, students)
    elif page == 'Strand ratings':
        show_review(db, scope, subject, term, records, students)
    elif page == 'Reports':
        report = st.radio('Report', ['Student results', 'Class results', 'Progress reports'], horizontal=True, key='report_view')
        if report == 'Student results':
            show_individual(db, scope, subject, term, records, students)
        elif report == 'Class results':
            show_consolidated(db, scope, subject, term, records, students)
        elif not students:
            st.info('Add students in Students to prepare progress reports.')
        else:
            sid = choose_learner(students, scope)
            if sid is not None:
                render_print(db, sid, next(s for s in students if s['id'] == sid), scope, term, subject)
    elif page == 'Settings & help':
        setting = st.radio('Settings', ['School & teachers', 'EMIS exchange', 'Help', 'Curriculum references'], horizontal=True)
        if setting == 'School & teachers':
            show_settings(db, scope, subject)
        elif setting == 'EMIS exchange':
            emis_exchange.render(db, connect, scope, subject, term, records)
        elif setting == 'Curriculum references':
            st.markdown((ROOT / 'DECISIONS.md').read_text())
        else:
            st.markdown('''1. **Students:** add or import your class roster.
2. **Assessments:** choose topics for this term, open a topic, then choose a student.
3. Enter ratings using the guidance beside each objective and add feedback.
4. **Save draft** keeps unfinished work. **Save** completes the assessment and stays on the same student. **Save & next student** moves to the next student in roll order.
5. **Strand ratings:** review the saved evidence and enter your term or annual judgment.
6. **Reports:** view student and class results or prepare progress reports.

**Completed** means all required observations and feedback are saved. **Draft** means work needs completion. **Not started** means there is no entry. **Absent** and **Deferred** record participation separately from achievement.

Drafts are excluded from results. If you edit a completed assessment and save a draft, its previously saved result remains visible until you complete the changes. Progress counts only topics selected in your term plan.

Save a draft before closing or refreshing the browser. When moving within the app, an unsaved assessment prompts you to save a draft, discard changes, or keep assessing.

Removing a student permanently deletes their records across all subjects and terms.''')
browser_leave_guard()
show_navigation_guard(connect)
