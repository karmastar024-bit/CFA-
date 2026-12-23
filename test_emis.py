import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from io import BytesIO

from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest
import emis_exchange as ex


class ExchangeTest(unittest.TestCase):
    def test_exchange(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, CFA_DATABASE=folder+"/test.sqlite"):
            app = AppTest.from_file("app.py").run(timeout=15)
            self.assertFalse(app.exception)
            db = sqlite3.connect(os.environ["CFA_DATABASE"])
            db.row_factory = sqlite3.Row
            scope = (2026, "PP", "A")
            with db:
                db.executemany("INSERT INTO student VALUES (?,?,?,?,?,?)",
                               [(1,*scope,"01","A"), (2,*scope,"02","B")])
                db.execute("""INSERT INTO entry VALUES(1,'Arts Education','I','x','Topic','{"o":"Meeting"}','=1','b','c')""")
            rows = [("007","2026","PP","A","01","A","001"),("007","2026","PP","A","02","B","002")]
            data = ex.workbook("Roster", ex.HEAD, rows)
            self.assertEqual(ex.read_file(data), rows)
            changes = ex.preview(db,scope,"007",rows)
            for bad in [(*rows[1][:-1],"001"), (*rows[1][:-2],"Other","002"), ("008",*rows[1][1:])]:
                with self.assertRaises(ValueError):
                    ex.save(db,scope,"007",[rows[0],bad],changes)
                self.assertEqual(db.execute("SELECT count(*) FROM emis_link").fetchone()[0],0)
            app.button(key="nav_Settings & help").click().run()
            next(w for w in app.radio if w.label=="Settings").set_value("EMIS exchange").run()
            next(w for w in app.text_input if w.label=="School code").set_value("007").run()
            next(w for w in app.radio if w.label=="Enter codes").set_value("With Excel").run()
            app.file_uploader[0].upload("roster.xlsx",data).run()
            next(b for b in app.button if b.label.startswith("Save ")).click().run()
            self.assertEqual(db.execute("SELECT count(*) FROM emis_link").fetchone()[0],0)
            next(b for b in app.button if b.label=="Confirm links").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(ex.preview(db,scope,"007",rows),[])
            records = [dict(subject="Arts Education",term="Both",source="x",objectives=[dict(source="o",text="Read")])]
            result = ex.assessment_rows(db,scope,"Arts Education","I",records)
            self.assertEqual(result[0][-2:],("Read","Meeting"))
            sheet = load_workbook(BytesIO(ex.workbook("Assessments",ex.HEAD,result))).active
            self.assertEqual(sheet["G2"].value,"001")
            self.assertEqual(sheet["K2"].data_type,"s")
            db.execute("UPDATE student SET roll=NULL WHERE id=1")
            self.assertFalse(ex.assessment_rows(db,scope,"Arts Education","I",records))
            db.close()
