import json
import os
import tempfile
import unittest
from datetime import date
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest
import assessment_data as data
from assessment_outline import topics_for_term, topic_statuses
from class_report_excel import class_topic_workbook
from curriculum_ui import prepare_curriculum, report_title
from database import connect
from report_excel import learner_workbook
from rubric_view import objective_guidance
from school_settings import defaults


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = patch.dict(os.environ, CFA_DATABASE=self.tmp.name + '/test.sqlite')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.db = connect()
        self.addCleanup(self.db.close)
        self.scope = (2026, 'PP', 'A')
        with self.db:
            self.ids = [data.add_learner(self.db, self.scope, str(i), name, 'I', date(2026, 1, 1))
                        for i, name in ((1, 'Pema'), (2, 'Karma'))]
        self.records = prepare_curriculum(json.loads(Path('curriculum.json').read_text()))
        self.topic = next(t for t in self.records if t['grade'] == 'PP' and t['subject'] == 'Arts Education')
        with self.db:
            self.db.execute('INSERT INTO term_plan VALUES(?,?,?,?,?,?)', (*self.scope, 'Arts Education', 'I', self.topic['source']))
        self.app = AppTest.from_file('app.py').run(timeout=15)
        self.assertFalse(self.app.exception)

    def click(self, label):
        next(b for b in self.app.button if b.label == label).click().run()
        self.assertFalse(self.app.exception)

    def open_topic(self):
        self.app.button(key='nav_Assessments').click().run()
        self.click(self.topic['title'])
        self.assertFalse(self.app.exception)

    def complete_fields(self):
        for widget in self.app.radio:
            if widget.key and widget.key.startswith('edit_rating_'):
                widget.set_value('Meeting')
            elif widget.key and widget.key.startswith('edit_measure_'):
                widget.set_value(1)
        for widget in self.app.text_area:
            widget.set_value('Observed evidence')
        self.app.run()
        self.assertFalse(self.app.exception)

    def test_draft_recovers_and_save_stays_then_next_advances(self):
        self.open_topic()
        self.click('Save')
        self.assertTrue(self.app.error)
        self.assertEqual(self.db.execute('SELECT count(*) FROM entry').fetchone()[0], 0)
        self.app.text_area(key='edit_strength').set_value('Good control').run()
        self.click('Save draft')
        self.assertEqual(self.db.execute('SELECT count(*) FROM assessment_draft').fetchone()[0], 1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM entry').fetchone()[0], 0)
        self.app = AppTest.from_file('app.py').run()
        self.open_topic()
        self.assertEqual(self.app.text_area(key='edit_strength').value, 'Good control')
        self.complete_fields()
        self.click('Save')
        self.assertEqual(self.app.selectbox(key=f'active_learner_{self.scope}').value, self.ids[0])
        self.assertEqual(self.db.execute('SELECT count(*) FROM assessment_draft').fetchone()[0], 0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM entry').fetchone()[0], 1)
        self.click('Save & next student')
        self.assertEqual(self.app.selectbox(key=f'active_learner_{self.scope}').value, self.ids[1])

    def test_navigation_guard_student_context_and_menu(self):
        self.open_topic()
        self.app.text_area(key='edit_strength').set_value('Keep this note').run()
        self.click('Next student')
        self.assertTrue(self.app.session_state['pending_navigation'])
        self.assertEqual(self.app.selectbox(key=f'active_learner_{self.scope}').value, self.ids[0])
        self.click('Keep assessing')
        self.assertEqual(self.app.text_area(key='edit_strength').value, 'Keep this note')
        self.app.selectbox(key='term').set_value('II').run()
        self.assertEqual(self.app.selectbox(key='term').value, 'I')
        self.click('Keep assessing')
        self.app.button(key='nav_Reports').click().run()
        self.assertEqual(self.app.session_state['page'], 'Assessments')
        self.click('Save draft & leave')
        self.assertEqual(self.app.session_state['page'], 'Reports')
        self.assertEqual(self.db.execute('SELECT count(*) FROM assessment_draft').fetchone()[0], 1)
        self.assertFalse(self.app.exception)

    def test_discard_preserves_saved_draft(self):
        self.open_topic()
        self.app.text_area(key='edit_strength').set_value('Saved note').run()
        self.click('Save draft')
        self.app.text_area(key='edit_strength').set_value('Discard this change').run()
        self.click('Back to topics')
        self.click('Discard changes')
        self.click(self.topic['title'])
        self.assertEqual(self.app.text_area(key='edit_strength').value, 'Saved note')

    def test_destructive_status_requires_confirmation(self):
        self.open_topic()
        self.complete_fields()
        self.click('Save')
        self.app.radio(key='edit_status').set_value('Absent').run()
        self.click('Save')
        row = self.db.execute('SELECT status FROM activity_record').fetchone()
        self.assertEqual(row[0], 'Assessed')
        self.click('Keep editing')
        self.click('Save')
        self.click('Replace scores')
        row = self.db.execute('SELECT * FROM evidence').fetchone()
        self.assertEqual(row['status'], 'Absent')
        self.assertEqual(json.loads(row['ratings']), {})
        self.assertFalse(row['strength'])

    def test_settings_and_clean_topic_labels(self):
        self.app.button(key='nav_Settings & help').click().run()
        for label, value in (('School name', 'Test School'), ('Class teacher', 'Class Teacher'), ('Subject teacher', 'Arts Teacher')):
            next(w for w in self.app.text_input if w.label == label).set_value(value)
        self.click('Save settings')
        self.assertEqual(defaults(self.db, self.scope, 'Science and Technology'),
                         {'school': 'Test School', 'class_teacher': 'Class Teacher'})
        self.app.button(key='nav_Strand ratings').click().run()
        self.assertEqual(next(w for w in self.app.text_input if w.label == 'Teacher name').value, 'Arts Teacher')
        self.app.button(key='nav_Reports').click().run()
        self.app.radio(key='report_view').set_value('Progress reports').run()
        self.assertFalse(self.app.exception)
        self.assertEqual(next(w for w in self.app.text_input if w.label == 'School').value, 'Test School')
        for topic in self.records:
            self.assertTrue(topic['name'])
            self.assertRegex(topic['title'], r'^\d+\. ')
            self.assertNotRegex(topic['name'], r'^(?:[DPC]\d+\s*[.·-]|\d+\.|Activity\s+\d+)')
        for grade in {t['grade'] for t in self.records}:
            grade_records = [t for t in self.records if t['grade'] == grade]
            for subject in {t['subject'] for t in grade_records}:
                labels = [[(t['unit'], t['title']) for t in topics_for_term(grade_records, subject, term)] for term in ('I','II')]
                self.assertEqual(labels[0], labels[1])
        drawing = [t for t in self.records if t['grade'] == 'I' and t['subject'] == 'Arts Education' and t['unit'] == 'Drawing']
        self.assertEqual(drawing[0]['title'], '1. Small Arm Movement')
        self.assertIn('Meeting', objective_guidance(drawing[0], drawing[0]['objectives'][0]))

    def test_subject_switch_and_completion_without_plan(self):
        self.app.button(key='nav_Assessments').click().run()
        for subject in ('Health and Physical Education', 'Science and Technology'):
            self.app.selectbox(key='subject').set_value(subject).run()
            topic = next(t for t in self.records if t['grade'] == 'PP' and t['subject'] == subject)
            self.click(topic['title'])
            self.complete_fields()
            self.click('Save')
            self.assertFalse(self.app.error)
            entry = self.db.execute('SELECT * FROM evidence WHERE subject=?', (subject,)).fetchone()
            self.assertEqual(entry['status'], 'Assessed')
            self.assertTrue(json.loads(entry['measures' if subject == data.HPE else 'ratings']))

    def test_report_download_labels(self):
        student = data.report_roster(self.db, self.scope, 'I')[0]
        class_book = class_topic_workbook(*self.scope, 'I', self.topic, [(student, None)])
        report = [(report_title(self.topic), {'Meeting': ['Draw']}, 'Good', '', '', 'Completed', '')]
        student_book = learner_workbook('1 · Pema', *self.scope, 'I', 'Arts Education', report)
        label = 'Drawing · 1. Big Arm Movement'
        self.assertEqual(load_workbook(BytesIO(class_book)).active['A1'].value, 'Class topic report · ' + label)
        self.assertEqual(load_workbook(BytesIO(student_book)).active['A5'].value, label)

    def test_draft_progress_stale_save_and_student_deletion(self):
        key = (self.ids[0], 'Arts Education', 'I', self.topic['source'])
        payload = {'status': 'Assessed', 'ratings': {}, 'measures': {}, 'notes': {'strength': 'Draft'}}
        baseline = data.record_snapshot(self.db, key)
        data.save_work(self.db, key, self.topic, payload, baseline, draft=True)
        with self.assertRaises(ValueError):
            data.save_work(self.db, key, self.topic, payload, baseline, draft=True)
        students = data.report_roster(self.db, self.scope, 'I')
        states = topic_statuses(self.db, students, 'Arts Education', 'I', [self.topic])
        self.assertEqual(states[(self.ids[0], self.topic['source'])], 'Draft')
        self.assertEqual(states[(self.ids[1], self.topic['source'])], 'Not started')
        data.remove_learner(self.db, self.scope, self.ids[0], '1')
        self.assertEqual(self.db.execute('SELECT count(*) FROM assessment_draft').fetchone()[0], 0)
        self.assertFalse(self.db.execute('PRAGMA foreign_key_check').fetchall())


if __name__ == '__main__':
    unittest.main()
