# CFA Teacher Workspace

A local Streamlit app for classroom assessment. The sidebar contains Overview, Students, Assessments, Strand ratings, Reports, and Settings & help. Year, class, section, subject and term stay selected in the context bar above each page.

## Daily workflow

1. Add or import your class in **Students**.
2. In **Assessments**, choose the topics for this term. Unit progress and Overview count only planned topics. All topics remain available, with numbering fixed within each unit across filters and terms.
3. Open a topic and choose a student. Search by name or roll and filter by Not started, Draft, Completed, Absent or Deferred.
4. Record observations using the objective guidance. The student, topic and class context remain visible in the assessment header. The full source rubric and curriculum references remain available in expandable panels.
5. **Save draft** persists incomplete work. **Save** completes the assessment and stays on the same student. **Save & next student** moves to the next student in roll order. Saving resets the status filter to All so a change of status does not unexpectedly change students.
6. Review evidence and enter teacher judgments in **Strand ratings**. Ratings remain draft teacher judgments for school review; no new grading thresholds or automatic strand calculations are introduced.
7. **Reports** contains Student results, Class results, and Progress reports. Class results includes consolidated and topic Excel downloads. Progress reports contains attendance, character and print preparation, without duplicate strand entry.

Drafts live separately from completed evidence and never overwrite a saved result until completion. Editing an existing completed assessment into a draft leaves the last saved result visible in reports. Overview treats a pending draft as unfinished work. Missing required fields appear beside the affected controls. Routine saves have no confirmation; replacing scores with Absent or Deferred requires confirmation.

Navigation within the app offers Save draft & leave, Discard changes, or Keep assessing. A browser unload handler requests the browser’s native unsaved-work warning when applicable; browsers control whether this warning is displayed. Save a draft before closing the tab.

## Shared details and references

Save the school name and teacher names under **Settings & help → School & teachers**. The school name applies to all classes. Subjects in the same year, class and section share a class teacher, and each subject has its own subject teacher. These details prefill strand ratings and progress reports. Settings also contains EMIS exchange, workflow help and curriculum references. The app keeps the workbook IDs internally and shows numbered topic names in the app and reports.

Both workbook logos use transparent PNGs with proportional sizing. See [assets/README.md](assets/README.md).

## Run locally

```sh
/opt/anaconda3/bin/python -m streamlit run app.py --server.address 127.0.0.1
```

Or install `requirements.txt` in a virtual environment and use `python -m streamlit run app.py`.

The local SQLite database is `data/classroom.sqlite`. Set `CFA_DATABASE` to use another path. Schema additions preserve existing data. This prototype has no login or role management and is intended for local use. Back up the database with the app closed.

## Updating Streamlit Cloud

Keep student records out of GitHub. Use fictional data only in a public demo. Upload the application files and both logos together, including the blank `progress_template.xlsx`. Exclude `data/`, `__pycache__/`, secrets and local workbooks. Ignore rules do not remove previously uploaded files or their history.

The app checks for the older assessment menu still in memory when a running server receives the Overview update. If a deployment still fails, check the logs under **Manage app**. Back up any work saved only in Cloud before rebooting. [Streamlit Community Cloud does not guarantee local file persistence](https://docs.streamlit.io/develop/concepts/connections/connecting-to-data).

## Removing a student

Choose Remove in Students and confirm permanent deletion. It deletes the student, assessments, drafts, feedback, activity records, strand ratings, report details, EMIS links, optional moderation records, and membership history across all subjects and terms. Other students and shared class plans are unchanged. Re-adding the name and roll creates a new student with no previous evidence. Newly initialized databases do not reuse student IDs.

## EMIS exchange

Under Settings & help, select EMIS exchange. Enter the school code and verify each student code, either manually or using the downloaded roster template. Preview and confirm the links. The first saved links establish the school; existing links cannot be replaced through the UI. Downloads are local review workbooks, not submissions to EMIS. Legacy templates headed “Learner” are still accepted; new templates use “Student”.

## Verification

```sh
python -m unittest test_workflow test_menu test_student_deletion test_emis
```

Tests use temporary databases and cover draft recovery, completion and next-student behaviour, navigation guards, destructive status replacement, settings, stable topic names, stale saves, permanent deletion, report isolation and EMIS exchange.
