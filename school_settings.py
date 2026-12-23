import json
import streamlit as st

FIELDS = {'school': 'School name', 'class_teacher': 'Class teacher', 'subject_teacher': 'Subject teacher'}


def defaults(db, scope, subject):
    school = db.execute("SELECT value FROM app_setting WHERE key='school'").fetchone()
    row = db.execute('SELECT data FROM teaching_setting WHERE year=? AND grade=? AND section=? AND subject=?', (*scope, subject)).fetchone()
    values = json.loads(row[0]) if row else {}
    teacher = db.execute("SELECT data FROM teaching_setting WHERE year=? AND grade=? AND section=? AND subject=''", scope).fetchone()
    if teacher:
        values['class_teacher'] = json.loads(teacher[0])['class_teacher']
    return {'school': school[0] if school else '', **values}


def show_settings(db, scope, subject):
    saved = defaults(db, scope, subject)
    st.caption('The school name applies to all classes. The class teacher applies to this year, class and section. Each subject can have its own teacher.')
    with st.form(f'school_settings_{scope}_{subject}'):
        values = {key: st.text_input(label, value=saved.get(key, '')) for key, label in FIELDS.items()}
        if st.form_submit_button('Save settings', type='primary'):
            with db:
                db.execute("INSERT INTO app_setting VALUES('school',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (values.pop('school').strip(),))
                db.executemany('INSERT INTO teaching_setting VALUES(?,?,?,?,?) ON CONFLICT(year,grade,section,subject) DO UPDATE SET data=excluded.data', [
                    (*scope, '', json.dumps({'class_teacher': values['class_teacher'].strip()})),
                    (*scope, subject, json.dumps({'subject_teacher': values['subject_teacher'].strip()}))])
            st.success('School and teacher details saved.')
