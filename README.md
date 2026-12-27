# Tamkeen IQA Review

Run locally in PowerShell from this folder.

    python iqa_app.py

The browser opens at http://127.0.0.1:8501. Press Ctrl+C in PowerShell to stop.
Python 3 is the only runtime dependency. No BlueDomain connection is required.
The compiled Tailwind stylesheet is included. For styling changes, run `npm install`
and `npm run build:css`. Use `npm run watch:css` during development.

## Local activity log

SQLite stores import and review events in `data/iqa.sqlite3`. The Activity log
shows the latest 200 events with UTC timestamps and aggregate counts. Names,
IDs, document contents and filenames are excluded. The database is created on
first use and is excluded from version control. Back it up according to your
institution's retention policy.

## Review a submission

1. Import the Tamkeen ZIP, including its notification form XLSX.
2. Check the document inventory and imported notification fields and roster.
3. Enter the Course Plan reference fields. Use the same date and time formatting as the notification form for the text comparisons.
4. Enter schedule, session samples, assessment and attendance rows using the formats shown on the page. Use ISO dates, 24-hour times, minutes for lesson duration and percentage values from 0 to 100.
5. Run checks and export the review CSV.

The importer supports the layout of the supplied notification form (first worksheet). It preserves text values such as IDs. The approved roster is used for trainee comparisons. Confirm any non-approved rows and spelling differences manually.

## Limitations

Filename classification is approximate. A found file still needs content and validity review. PDF text extraction, OCR, automatic attendance calculation from daily time-in/out, signature verification, automatic assessment extraction and submission ZIP export are not implemented. Course and trainee evidence values are entered manually. Date discrepancies are flagged for review, including possible absences. Venue is excluded from validation.

The application processes uploads in memory on the local machine and does not save them to a database. Exported CSVs can contain trainee information. Handle them according to institutional requirements. The app is intended for one local reviewer.

## Tests

    python -m unittest -v
