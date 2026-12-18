# CFA Teacher Workspace
A local Streamlit pilot for a single teacher. Select year, class and section, add learners under **Class roster**, then select a topic, record evidence and open **View individual results** for a topic-level Excel report. Arts and Science support objective ratings and feedback. HPE currently supports narrative observations. Curriculum references identify the source workbook and worksheet. The curriculum snapshot includes linked Arts objective rows and workbook framework entries for Science and HPE. Selecting an activity immediately displays its source assessment tool. Arts and Science preserve the worksheet text and merged table headings. HPE groups the original checklist indicators and descriptors by domain and term.

## Run locally
From this repository, run:
```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1
```
On the project Mac, the installed Anaconda environment also runs the app directly:
```sh
/opt/anaconda3/bin/python -m streamlit run app.py --server.address 127.0.0.1
```

SQLite saves the local roster and assessments in data/classroom.sqlite. Set CFA_DATABASE to choose another location. The application starts with an empty roster. Back up the database when the app is closed. This prototype has no login or role management and is intended for local use. Git excludes databases, uploaded workbooks and secrets. See DECISIONS.md for scoring and reporting questions.

## EMIS exchange

Keep the existing data/classroom.sqlite or CFA_DATABASE path when updating. Back up the closed database first. Startup adds an empty emis_link table without changing existing assessments. Use one school per database.

1. Select the year, class and section. Use Class roster for additions and removals.
2. Open EMIS exchange. Enter the school code and type student codes or download the prefilled roster, fill its highlighted column as text, and upload it. This is a CFA template. Copy codes from verified school records, checking each learner individually.
3. Review and confirm. Blank codes are skipped. A mismatch blocks the batch. The first confirmed links set the school. Existing links cannot be replaced through the UI. Check codes carefully before confirming. Removing a learner permanently deletes their EMIS link and all their assessment and report records across every subject and term.
4. Select subject and term. Download the local review workbook for active linked learners with saved assessments. Each learner and topic has one row with objective and rating pairs. Narrative entries retain their feedback.

This workflow does not authenticate with EMIS or submit records. Direct sync needs an authorized interface and confirmed field mappings. Keep workbooks private. Run python -m unittest test_emis to test with a temporary database.

## Portfolio menu and branding
The menu includes **Enter assessment**, **View individual results**, **View consolidated results** and **Provide strand rating**. Arts strand choices are Drawing, Painting and Craft; other subjects show their own strands. Strand ratings use the existing saved teacher judgments and remain draft levels. Consolidated results show the selected class, subject and term, with an Excel download and individual topic report downloads. Individual results show saved strand ratings alongside assessment evidence.

Both logos appear in the header and sidebar with transparent backgrounds and automatic image heights to preserve proportions. See [assets/README.md](assets/README.md) for the original source and background-removal details. Run `python -m unittest test_menu test_emis` to verify navigation, rating persistence, result isolation and EMIS exchange using temporary databases.

## Removing a student
Choose **Remove** in Class roster and confirm the permanent deletion. This deletes the student, assessments, feedback, activity records, strand judgments, progress-report details, EMIS links, moderation records (when present), and membership history. The student disappears from individual results, consolidated results, class topic reports, term review, and exports. Other students and shared class plans are unchanged. Adding the same name and roll again creates a new student with no previous evidence; student IDs are not reused in newly initialized databases.
