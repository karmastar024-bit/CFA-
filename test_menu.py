import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


class MenuTest(unittest.TestCase):
    def test_navigation_and_strand_rating_results(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, CFA_DATABASE=folder + "/test.sqlite"):
            app = AppTest.from_file("app.py").run(timeout=15)
            self.assertFalse(app.exception)
            menu = lambda page: app.button(key="nav_" + page).click().run()
            for page in ("Overview", "Students", "Assessments", "Strand ratings", "Reports", "Settings & help"):
                menu(page)
                self.assertFalse(app.exception, page)
            db = sqlite3.connect(os.environ["CFA_DATABASE"])
            with db:
                db.executemany("INSERT INTO student VALUES (?,?,?,?,?,?)", [
                    (1, 2026, "PP", "A", "01", "Pema"),
                    (2, 2026, "PP", "A", "02", "Karma"),
                    (3, 2026, "I", "A", "01", "Other class")])
            menu("Strand ratings")
            next(w for w in app.radio if w.label == "Report strand").set_value("Drawing").run()
            next(w for w in app.selectbox if w.label == "Teacher’s level").set_value("Meeting")
            next(w for w in app.text_input if w.label == "Teacher name").set_value("Teacher")
            next(w for w in app.text_area if w.label == "Evidence and reason").set_value("Observed drawing evidence")
            next(b for b in app.button if b.label == "Save strand rating").click().run()
            self.assertFalse(app.exception)
            saved = db.execute("SELECT level FROM judgment WHERE student_id=1 AND strand='Drawing'").fetchone()
            self.assertEqual(saved, ("Meeting",))
            menu("Reports")
            next(w for w in app.radio if w.label == "Report").set_value("Student results").run()
            self.assertFalse(app.exception)
            self.assertEqual(app.dataframe[0].value.iloc[0]["Rating"], "Meeting")
            menu("Reports")
            next(w for w in app.radio if w.label == "Report").set_value("Class results").run()
            self.assertFalse(app.exception)
            rows = app.dataframe[0].value
            self.assertEqual(list(rows["Student"]), ["Pema", "Karma"])
            self.assertEqual(list(rows["Drawing"]), ["Meeting", "Not rated"])
            next(w for w in app.selectbox if w.label == "Term").set_value("II").run()
            self.assertTrue(all(app.dataframe[0].value["Drawing"] == "Not rated"))
            for subject in ("Science and Technology", "Health and Physical Education"):
                next(w for w in app.selectbox if w.label == "Subject").set_value(subject).run()
                self.assertFalse(app.exception)
                self.assertNotIn("Drawing", app.dataframe[0].value.columns)
                menu("Strand ratings")
                self.assertFalse(app.exception)
                menu("Reports")
                next(w for w in app.radio if w.label == "Report").set_value("Class results").run()
            db.close()


if __name__ == "__main__":
    unittest.main()
