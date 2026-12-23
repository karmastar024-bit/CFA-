"""Membership history, evidence validation and local teacher review."""
import json
import re

HPE = "Health and Physical Education"
LEVELS = ["Unassessed", "Beginning", "Approaching", "Meeting", "Advancing", "Exceeding"]
FEEDBACK = {"strength": "Strength", "weakness": "Area for improvement", "next_step": "Way forward"}
STATUSES = ("Assessed", "Absent", "Deferred")
MATCH = "student_id=? AND subject=? AND term=? AND source=?"


def setup(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS membership (
            student_id INTEGER PRIMARY KEY REFERENCES student(id), joined_term TEXT, joined_on TEXT,
            left_term TEXT, left_on TEXT);
        CREATE TABLE IF NOT EXISTS activity_record (
            student_id INTEGER, subject TEXT, term TEXT, source TEXT,
            status TEXT NOT NULL CHECK(status IN ('Assessed','Absent','Deferred')), measures TEXT NOT NULL,
            PRIMARY KEY(student_id,subject,term,source),
            FOREIGN KEY(student_id,subject,term,source) REFERENCES entry(student_id,subject,term,source));
        CREATE VIEW IF NOT EXISTS evidence AS SELECT e.*, COALESCE(a.status,'Assessed') status,a.measures
            FROM entry e LEFT JOIN activity_record a USING(student_id,subject,term,source);
        CREATE TABLE IF NOT EXISTS term_plan (
            year INTEGER,grade TEXT,section TEXT,subject TEXT,term TEXT,source TEXT,
            PRIMARY KEY(year,grade,section,subject,term,source));
        CREATE TABLE IF NOT EXISTS judgment (
            student_id INTEGER REFERENCES student(id),subject TEXT,period TEXT,strand TEXT,
            level TEXT NOT NULL,teacher TEXT NOT NULL,reason TEXT NOT NULL,updated TEXT NOT NULL,
            PRIMARY KEY(student_id,subject,period,strand));
        CREATE TABLE IF NOT EXISTS report_details (
            student_id INTEGER REFERENCES student(id),term TEXT,data TEXT NOT NULL,PRIMARY KEY(student_id,term));
        CREATE TABLE IF NOT EXISTS assessment_draft (
            student_id INTEGER REFERENCES student(id),subject TEXT,term TEXT,source TEXT,
            payload TEXT NOT NULL, PRIMARY KEY(student_id,subject,term,source));
        CREATE TABLE IF NOT EXISTS app_setting (key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS teaching_setting (
            year INTEGER,grade TEXT,section TEXT,subject TEXT,data TEXT NOT NULL,
            PRIMARY KEY(year,grade,section,subject));
    """)


def criteria(topic):
    result = []
    for group in topic.get("groups", []):
        for item in group["criteria"]:
            lines = item["lines"]
            text = " ".join(lines)
            binary = r"1\s*=\s*yes|0\s*=\s*no|yes\s*=\s*1"
            if re.search(binary, text, re.I):
                maximum = 1
                label = next((v.strip() for v in reversed(lines) if not re.search(binary, v, re.I)), group["title"])
            elif all(re.search(r"(?<!\w)" + str(i) + r"\s*[-–—=.:)]", text) for i in range(1, 6)):
                maximum = 5
                label = lines[0] if len(lines) > 1 and "unavailable" not in lines[0].lower() else group["title"]
            elif topic["grade"] == "V" and "touch down" in topic["title"].lower() and item["column"] in tuple("CDEFGJKLMN"):
                maximum, label = 1, lines[-1].strip()
            else:
                continue  # computed total/level columns in the original checklist
            result.append((item["column"], group["title"], label, maximum))
    return result


def missing_entries(topic, ratings, notes, measures=None, status="Assessed"):
    if status not in STATUSES:
        return ["Choose an activity status."]
    if status != "Assessed":
        return []
    missing = []
    if topic["subject"] == HPE:
        for col, group, label, maximum in criteria(topic):
            value = (measures or {}).get(col)
            if type(value) is not int or not (0 if maximum == 1 else 1) <= value <= maximum:
                missing.append(f"Record {group} — {label}")
    else:
        for obj in topic["objectives"]:
            if ratings.get(obj["source"]) not in LEVELS[1:]:
                missing.append("Rate the objective — " + obj["text"])
    for field, label in FEEDBACK.items():
        if not (notes.get(field) or "").strip():
            missing.append("Enter feedback for " + label)
    return missing


def evidence_status(entry, topic):
    if entry is None:
        return "No entry"
    if entry["status"] != "Assessed":
        return entry["status"]
    if topic["subject"] == HPE and entry["measures"] is None:
        return "Narrative only"
    problems = missing_entries(topic, json.loads(entry["ratings"]), dict(entry), json.loads(entry["measures"] or "{}"))
    return "Incomplete" if problems else "Assessed"


def measures_text(topic, measures):
    return "\n".join(f"{group} · {label}: {measures[col]}/{maximum}"
                     for col, group, label, maximum in criteria(topic) if col in measures)


def report_roster(db, scope, term):
    return db.execute("""SELECT s.id,s.name,s.roll,0 archived,
            m.joined_term,m.joined_on,m.left_term,m.left_on
        FROM student s LEFT JOIN membership m ON m.student_id=s.id
        WHERE s.year=? AND s.grade=? AND s.section=? AND s.roll IS NOT NULL AND (
           (m.joined_term IS NULL OR m.joined_term<=?)
           OR EXISTS(SELECT 1 FROM entry e WHERE e.student_id=s.id AND e.term=?))
        ORDER BY length(s.roll),s.roll,s.id""",
        (*scope,term,term)).fetchall()


def add_learner(db, scope, roll, name, term, day):
    sid = db.execute("INSERT INTO student(year,grade,section,roll,name) VALUES(?,?,?,?,?)",
                     (*scope,roll,name)).lastrowid
    db.execute("INSERT INTO membership(student_id,joined_term,joined_on) VALUES(?,?,?)",(sid,term,day.isoformat()))
    return sid


def remove_learner(db, scope, sid, roll):
    """Permanently delete one student and all their records, across subjects and terms."""
    db.execute("SAVEPOINT remove_learner")
    try:
        member = db.execute("""SELECT id FROM student
            WHERE id=? AND year=? AND grade=? AND section=? AND roll=?""", (sid, *scope, roll)).fetchone()
        if not member:
            raise ValueError("The roster changed. Reopen the student before removing them.")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        # Children first, including optional moderation records and legacy departures.
        for table in ("assessment_draft", "activity_record", "entry", "judgment_review", "judgment", "report_details",
                      "emis_link", "membership", "roster_departure"):
            if table in tables:
                db.execute(f'DELETE FROM "{table}" WHERE student_id=?', (sid,))
        db.execute("DELETE FROM student WHERE id=?", (sid,))
    except Exception:
        db.execute("ROLLBACK TO remove_learner")
        db.execute("RELEASE remove_learner")
        raise
    db.execute("RELEASE remove_learner")


def store_evidence(db, key, topic, status, ratings, notes, measures):
    problems = missing_entries(topic,ratings,notes,measures,status)
    if problems:
        raise ValueError("\n".join(problems))
    member = db.execute("""SELECT s.roll,m.joined_term FROM student s LEFT JOIN membership m
        ON m.student_id=s.id WHERE s.id=?""",(key[0],)).fetchone()
    if not member or member["roll"] is None or (member["joined_term"] or "") > key[2]:
        raise ValueError("The student is no longer active for this term. Reopen the roster.")
    if status != "Assessed":
        ratings, measures, notes = {}, {}, {}
    db.execute("""INSERT INTO entry VALUES(?,?,?,?,?,?,?,?,?)
        ON CONFLICT(student_id,subject,term,source) DO UPDATE SET topic=excluded.topic,ratings=excluded.ratings,
        strength=excluded.strength,weakness=excluded.weakness,next_step=excluded.next_step""",
        (*key,topic["title"],json.dumps(ratings),*(notes.get(f,"") for f in FEEDBACK)))
    db.execute("""INSERT INTO activity_record VALUES(?,?,?,?,?,?)
        ON CONFLICT(student_id,subject,term,source) DO UPDATE SET status=excluded.status,measures=excluded.measures""",
        (*key,status,json.dumps(measures)))



def record_snapshot(db, key):
    record = db.execute('SELECT * FROM evidence WHERE ' + MATCH, key).fetchone()
    draft = db.execute('SELECT payload FROM assessment_draft WHERE ' + MATCH, key).fetchone()
    return (dict(record) if record else None, draft[0] if draft else None)


def save_work(db, key, topic, payload, baseline, *, draft=False):
    """Save atomically, rejecting stale screens and removed students."""
    with db:
        db.execute('BEGIN IMMEDIATE')
        if record_snapshot(db, key) != baseline:
            raise ValueError('This assessment changed in another session. Reopen it before saving.')
        member = db.execute('SELECT s.roll,m.joined_term FROM student s LEFT JOIN membership m ON m.student_id=s.id WHERE s.id=?', (key[0],)).fetchone()
        if not member or member[0] is None or (member[1] or '') > key[2]:
            raise ValueError('This student was removed. Reopen Students to choose an active student.')
        if draft:
            db.execute('''INSERT INTO assessment_draft VALUES(?,?,?,?,?)
                ON CONFLICT(student_id,subject,term,source) DO UPDATE SET payload=excluded.payload''',
                (*key, json.dumps(payload)))
        else:
            store_evidence(db, key, topic, payload['status'], payload['ratings'], payload['notes'], payload['measures'])
            db.execute('DELETE FROM assessment_draft WHERE ' + MATCH, key)


def display_status(entry, topic, has_draft=False):
    if has_draft:
        return 'Draft'
    status = evidence_status(entry, topic)
    return {'No entry': 'Not started', 'Assessed': 'Completed', 'Incomplete': 'Draft',
            'Narrative only': 'Draft'}.get(status, status)
