"""Record the school's documented policy and the reference for a review done outside the app."""
import hashlib
import json

import streamlit as st


def setup(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS school_rule(
            year INTEGER,grade TEXT,subject TEXT,reference TEXT,evidence TEXT,annual TEXT,reviewer TEXT,
            PRIMARY KEY(year,grade,subject));
        CREATE TABLE IF NOT EXISTS judgment_review(
            student_id INTEGER REFERENCES student(id), subject TEXT, period TEXT, strand TEXT, proposed TEXT,
            reviewer TEXT, reference TEXT, fingerprint TEXT, PRIMARY KEY(student_id,subject,period,strand));
    """)


def school_rules(db,scope,subject):
    key=(scope[0],scope[1],subject)
    row=db.execute("SELECT * FROM school_rule WHERE year=? AND grade=? AND subject=?",key).fetchone()
    with st.expander("School grading and sign-off rules"):
        st.caption("Transcribe the approved rules for this grade, subject and academic year. Keep the reference with the decision.")
        with st.form(f"school_rules_{key}"):
            values=[st.text_input(label,value=row[field] if row else "") for field,label in (
                ("reference","Approved policy reference"),("evidence","Minimum evidence and weighting"),
                ("annual","How the two terms contribute to the annual judgment"),("reviewer","Authorized approver or role"))]
            if st.form_submit_button("Save school rules"):
                if not all(v.strip() for v in values):
                    st.warning("Enter the policy reference, evidence rule, annual rule and approver.")
                else:
                    with db:
                        db.execute("""INSERT INTO school_rule VALUES(?,?,?,?,?,?,?) ON CONFLICT(year,grade,subject)
                            DO UPDATE SET reference=excluded.reference,evidence=excluded.evidence,annual=excluded.annual,
                            reviewer=excluded.reviewer""",(*key,*[v.strip() for v in values]))
                    st.rerun()
    return row


def review_fingerprint(db,scope,key,rule):
    sid,subject,period,strand=key
    periods=("I","II") if period=="Annual" else (period,period)
    evidence=db.execute("""SELECT * FROM evidence WHERE student_id=? AND subject=? AND term IN (?,?)
                         ORDER BY term,source""",(sid,subject,*periods))
    plan=db.execute("""SELECT term,source FROM term_plan WHERE year=? AND grade=? AND section=?
                     AND subject=? AND term IN (?,?) ORDER BY term,source""",(*scope,subject,*periods))
    decisions=db.execute("""SELECT period,strand,level,teacher,reason FROM judgment WHERE student_id=?
        AND subject=? AND strand=? AND (period=? OR (?='Annual' AND period IN ('I','II'))) ORDER BY period""",
        (sid,subject,strand,period,period))
    payload=[list(map(tuple,rows)) for rows in (evidence,plan,decisions)]+[tuple(rule) if rule else None]
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False).encode()).hexdigest()


def external_review(db,scope,key,rule,saved):
    if not saved:
        return
    row=db.execute("""SELECT * FROM judgment_review WHERE student_id=? AND subject=? AND period=? AND strand=?""",key).fetchone()
    token=review_fingerprint(db,scope,key,rule)
    if row and row["reference"]:
        if row["fingerprint"]==token:
            st.success(f"External sign-off recorded by {row['reviewer']} · {row['reference']}")
        else:
            st.warning("Evidence, planning, policy or the teacher judgment changed after sign-off. Review again.")
    with st.expander("Record external sign-off"):
        if not rule:
            st.caption("Enter the school’s approved policy and approver above before recording a sign-off.")
            return
        st.caption(f"Apply {rule['reference']}. Authorized approver or role: {rule['reviewer']}.")
        with st.form(f"signoff_{key}"):
            name=st.text_input("Name on the signed decision")
            ref=st.text_input("Signed decision reference")
            checked=st.checkbox("I checked this decision against the school’s evidence and term-weighting rules.")
            if st.form_submit_button("Record signed decision"):
                if not name.strip() or not ref.strip() or not checked:
                    st.warning("Enter the signatory, signed decision reference and policy check.")
                else:
                    with db:
                        db.execute("BEGIN IMMEDIATE")
                        current_rule=db.execute("SELECT * FROM school_rule WHERE year=? AND grade=? AND subject=?",
                                                (scope[0],scope[1],key[1])).fetchone()
                        if review_fingerprint(db,scope,key,current_rule)!=token:
                            st.error("The evidence or policy changed. Reopen this review.")
                            return
                        db.execute("""INSERT INTO judgment_review(student_id,subject,period,strand,reviewer,reference,fingerprint)
                            VALUES(?,?,?,?,?,?,?) ON CONFLICT(student_id,subject,period,strand) DO UPDATE SET
                            reviewer=excluded.reviewer,reference=excluded.reference,fingerprint=excluded.fingerprint""",
                            (*key,name.strip(),ref.strip(),token))
                    st.rerun()

