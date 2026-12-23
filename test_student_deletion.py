import os
import sqlite3
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import assessment_data as data
import emis_exchange
import moderation
from consolidated_results import result_rows


class StudentDeletionTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = patch.dict(os.environ, CFA_DATABASE=self.folder.name + "/test.sqlite")
        self.env.start()
        self.addCleanup(self.env.stop)
        self.app = AppTest.from_file("app.py").run(timeout=15)
        self.assertFalse(self.app.exception)
        self.db = sqlite3.connect(os.environ["CFA_DATABASE"])
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.addCleanup(self.db.close)
        moderation.setup(self.db)
        self.scope = (2026, "PP", "A")
        with self.db:
            self.keep = data.add_learner(self.db, self.scope, "01", "Keep Student", "I", date(2026, 1, 1))
            self.remove = data.add_learner(self.db, self.scope, "02", "Delete Student", "I", date(2026, 1, 1))
            for sid in (self.keep, self.remove):
                for subject in ("Arts Education", "Science and Technology"):
                    for term in ("I", "II"):
                        self.db.execute("INSERT INTO entry VALUES(?,?,?,?,?,?,?,?,?)",
                                        (sid, subject, term, "source", "Topic", "{}", "strength", "weakness", "next"))
                        self.db.execute("INSERT INTO activity_record VALUES(?,?,?,?,?,?)",
                                        (sid, subject, term, "source", "Assessed", "{}"))
                    for period in ("I", "II", "Annual"):
                        self.db.execute("INSERT INTO judgment VALUES(?,?,?,?,?,?,?,?)",
                                        (sid, subject, period, "Drawing", "Meeting", "Teacher", "Evidence", "2026-01-01"))
                        self.db.execute("INSERT INTO judgment_review VALUES(?,?,?,?,?,?,?,?)",
                                        (sid, subject, period, "Drawing", "Meeting", "Reviewer", "ref", "fingerprint"))
                self.db.execute("INSERT INTO report_details VALUES(?,?,?)", (sid, "I", '{"school":"School"}'))
                self.db.execute("INSERT INTO emis_link VALUES(?,?,?)", (sid, "school", str(sid)))
                self.db.execute("INSERT INTO roster_departure(student_id,original_roll) VALUES(?,?)", (sid, str(sid)))
            self.db.execute("INSERT INTO term_plan VALUES(?,?,?,?,?,?)", (*self.scope, "Arts Education", "I", "source"))
        self.child_tables = ("entry", "activity_record", "judgment", "judgment_review", "report_details",
                             "emis_link", "membership", "roster_departure")

    def counts(self, sid):
        return {t: self.db.execute(f'SELECT count(*) FROM "{t}" WHERE student_id=?', (sid,)).fetchone()[0]
                for t in self.child_tables}

    def test_delete_every_subject_and_term_without_affecting_other_students(self):
        kept = self.counts(self.keep)
        data.remove_learner(self.db, self.scope, self.remove, "02")
        self.assertFalse(self.db.execute("SELECT 1 FROM student WHERE id=?", (self.remove,)).fetchone())
        self.assertTrue(all(n == 0 for n in self.counts(self.remove).values()))
        self.assertEqual(self.counts(self.keep), kept)
        self.assertEqual(self.db.execute("SELECT count(*) FROM term_plan").fetchone()[0], 1)
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
        for term in ("I", "II"):
            students = data.report_roster(self.db, self.scope, term)
            self.assertEqual([s["id"] for s in students], [self.keep])
            rows = result_rows(self.db, students, "Arts Education", term, [])
            self.assertEqual([r["Student"] for r in rows], ["Keep Student"])
            exports = emis_exchange.assessment_rows(self.db, self.scope, "Arts Education", term, [])
            self.assertEqual([r[5] for r in exports], ["Keep Student"])
        with self.db:
            replacement = data.add_learner(self.db, self.scope, "02", "Delete Student", "I", date(2026, 1, 1))
        self.assertGreater(replacement, self.remove)
        self.assertEqual(self.counts(replacement)["entry"], 0)

    def test_wrong_scope_and_failed_delete_leave_all_records_intact(self):
        previous = self.counts(self.remove)
        with self.assertRaises(ValueError):
            data.remove_learner(self.db, (2026, "I", "A"), self.remove, "02")
        self.assertEqual(self.counts(self.remove), previous)
        self.db.execute("CREATE TRIGGER fail_delete BEFORE DELETE ON judgment BEGIN SELECT RAISE(ABORT, 'test failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            data.remove_learner(self.db, self.scope, self.remove, "02")
        self.assertEqual(self.counts(self.remove), previous)
        self.assertTrue(self.db.execute("SELECT 1 FROM student WHERE id=?", (self.remove,)).fetchone())

    def test_roster_confirmation_and_all_report_pages(self):
        menu = lambda page: self.app.button(key="nav_" + page).click().run()
        menu("Students")
        self.app.button(key=f"remove_{self.remove}").click().run()
        self.assertTrue(any("permanently deletes" in w.value for w in self.app.warning))
        self.assertFalse(any(w.label == "Last day in class" for w in self.app.date_input))
        next(b for b in self.app.button if b.label == "Cancel").click().run()
        self.assertTrue(self.db.execute("SELECT 1 FROM student WHERE id=?", (self.remove,)).fetchone())
        self.app.button(key=f"remove_{self.remove}").click().run()
        next(b for b in self.app.button if b.label == "Confirm removal").click().run()
        self.assertFalse(self.app.exception)
        self.assertTrue(all(n == 0 for n in self.counts(self.remove).values()))
        for page in ("Student results", "Class results", "Progress reports", "Strand ratings"):
            menu("Strand ratings" if page == "Strand ratings" else "Reports")
            if page != "Strand ratings":
                next(w for w in self.app.radio if w.label == "Report").set_value(page).run()
            self.assertFalse(self.app.exception, page)
            self.assertFalse(any("Delete Student" in b.label for b in self.app.button), page)
            if page == "Class results":
                self.assertEqual(list(self.app.dataframe[0].value["Student"]), ["Keep Student"])


if __name__ == "__main__":
    unittest.main()
