import os
import sqlite3
from pathlib import Path
import assessment_data as data
import emis_exchange

ROOT = Path(__file__).resolve().parent


def connect():
    path = Path(os.getenv('CFA_DATABASE', ROOT / 'data' / 'classroom.sqlite'))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript('''
        CREATE TABLE IF NOT EXISTS student (
            id INTEGER PRIMARY KEY AUTOINCREMENT, year INTEGER, grade TEXT, section TEXT,
            roll TEXT, name TEXT, UNIQUE(year, grade, section, roll));
        CREATE TABLE IF NOT EXISTS roster_departure (
            student_id INTEGER PRIMARY KEY REFERENCES student(id),
            original_roll TEXT NOT NULL, removed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS entry (
            student_id INTEGER REFERENCES student(id), subject TEXT, term TEXT,
            source TEXT, topic TEXT, ratings TEXT, strength TEXT, weakness TEXT,
            next_step TEXT, PRIMARY KEY(student_id,subject,term,source));
    ''')
    data.setup(db)
    emis_exchange.setup(db)
    return db
