"""Local Tamkeen IQA review. Run: python iqa_app.py"""
import io
import json
import re
import sqlite3
import zipfile
import webbrowser
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "iqa.sqlite3"

def connect_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("""CREATE TABLE IF NOT EXISTS activity_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
        event TEXT NOT NULL,
        file_count INTEGER NOT NULL DEFAULT 0,
        match_count INTEGER NOT NULL DEFAULT 0,
        review_count INTEGER NOT NULL DEFAULT 0
    )""")
    return connection

def log_activity(event, files=0, matches=0, reviews=0):
    connection = connect_db()
    try:
        with connection:
            connection.execute("INSERT INTO activity_log(event,file_count,match_count,review_count) VALUES(?,?,?,?)",
                               (event, files, matches, reviews))
    finally:
        connection.close()

def activity_history():
    connection = connect_db()
    try:
        return [dict(row) for row in connection.execute(
            "SELECT * FROM activity_log ORDER BY id DESC LIMIT 200")]
    finally:
        connection.close()
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
RULES = [
    ("Trainer MOL approval", r"(trainer.*(mol|mlsd|approval)|(mol|mlsd).*trainer|mlsd approval)"),
    ("Awarding body approval", r"(cisco|awarding body).*approval|approval.*(cisco|awarding body)"),
    ("Certification MOL approval", r"(mol.*approval|approval.*mol|program approval)"),
    ("Institution MOL approval", r"(institution|provider|procloud).*approval|ترخيص بروكلاود"),
    ("Course plan", r"course[ _-]*plan"),
    ("Session plan", r"(session|lesson)[ _-]*plan"),
    ("Induction", r"induction"),
    ("Trainer CV", r"(trainer.*cv|\bcv\b|curriculum vitae)"),
    ("Training material", r"(training material|chapter|learning material)"),
    ("Pre-test", r"pre[ _-]*test"),
    ("Quiz 1", r"quiz[ _-]*1"),
    ("Quiz 2", r"quiz[ _-]*2"),
    ("Post-test", r"post[ _-]*test"),
    ("Manual attendance", r"manual.*attendance|attendance.*manual"),
    ("Detailed attendance", r"detail.*attendance|attendance.*detail"),
    ("Attendance analysis", r"attendance.*(analysis|summary)"),
    ("Notification form", r"(notification|human capital monitoring).*\.xlsx$"),
]
REQUIRED = [name for name, _ in RULES]

def classify(path):
    # Prefer filename evidence over broad folder names.
    name = path.rsplit("/", 1)[-1].lower()
    folder = path.rsplit("/", 1)[0].lower() if "/" in path else ""
    if "ترخيص بروكلاود" in name:
        return "Institution MOL approval"
    if name.endswith("cv.pdf") and ("trainer" in folder or name == "cv.pdf"):
        return "Trainer CV"
    if re.search(r"(notification|human capital monitoring).*\.xlsx$", name):
        return "Notification form"
    if "approval" in name:
        for label, pattern in RULES[:4]:
            if re.search(pattern, name):
                return label
        return "Approval — review category"
    for label, pattern in RULES[4:]:
        if re.search(pattern, name):
            return label
    for label, pattern in RULES[4:-1]:
        if re.search(pattern, folder):
            return label
    return "Unclassified"

def workbook_cells(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        def xml(name):
            info = z.getinfo(name)
            if info.file_size > 20_000_000:
                raise ValueError("Workbook XML too large")
            return ET.fromstring(z.read(name))
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            strings = ["".join(e.itertext()) for e in xml("xl/sharedStrings.xml").findall("m:si", NS)]
        sheet = xml("xl/worksheets/sheet1.xml")
        cells = {}
        for c in sheet.findall(".//m:c", NS):
            v = c.find("m:v", NS)
            value = v.text or "" if v is not None else ""
            if c.get("t") == "s" and value:
                value = strings[int(value)]
            inline = c.find("m:is", NS)
            if inline is not None:
                value = "".join(inline.itertext())
            if value:
                cells[c.get("r")] = value
        return cells

def parse_notification(data):
    cells = workbook_cells(data)
    def labeled(cell):
        return re.sub(r"^[^:\n]+:\s*", "", cells.get(cell, ""), count=1).strip()
    lines = cells.get("A5", "").splitlines()
    def line_value(fragment):
        return next((x.split(":", 1)[-1].strip() for x in lines if fragment in x.lower()), "")
    roster = []
    for address, value in cells.items():
        match = re.fullmatch(r"B(\d+)", address)
        if match and int(match[1]) >= 23 and cells.get("A" + match[1], "").isdigit():
            row = match[1]
            roster.append({"name": value.strip(), "status": cells.get("D" + row, ""), "row": int(row)})
    return {"provider": labeled("A4"), "program": line_value("program name"),
            "awarding_body": line_value("awarding body"), "certificate": line_value("type of certificate"),
            "batch_start": labeled("A9"), "batch_end": labeled("D9"),
            "session_start": labeled("A10"), "session_end": labeled("D10"),
            "classroom": "", "trainer": cells.get("B18", ""),
            "roster": roster}

def inventory(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        if len(entries) > 10000 or sum(e.file_size for e in entries) > 1_000_000_000:
            raise ValueError("Archive exceeds review limits")
        files = [{"path": e.filename, "category": classify(e.filename), "size": e.file_size}
                 for e in entries if not e.is_dir()]
        counts = {name: sum(f["category"] == name for f in files) for name in REQUIRED}
        forms = [e for e in entries if not e.is_dir() and classify(e.filename) == "Notification form"]
        form, error = {}, ""
        if len(forms) == 1:
            try:
                if forms[0].file_size > 25_000_000:
                    raise ValueError("Workbook exceeds size limit")
                form = parse_notification(z.read(forms[0]))
            except Exception as exc:
                error = "Notification form could not be read: " + str(exc)
        elif len(forms) > 1:
            error = "Multiple notification forms found. Select the correct version for review."
        return {"files": files, "counts": counts, "notification": form, "error": error}

def validate(payload):
    form = payload.get("notification", {})
    ref = payload.get("course", {})
    checks = []
    def add(label, status, detail):
        checks.append({"label": label, "status": status, "detail": detail})
    counts = payload.get("counts", {})
    for name in REQUIRED:
        count = counts.get(name, 0)
        add(name, "Found" if count else "Review", f"{count} file(s) identified" if count else "No matching filename identified")
    for field in ["program", "awarding_body", "batch_start", "batch_end", "session_start", "session_end", "classroom", "trainer"]:
        a, b = form.get(field, ""), ref.get(field, "")
        def norm(x):
            value = " ".join(str(x).lower().split())
            if field in ("batch_start", "batch_end"):
                for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
                    try:
                        return datetime.strptime(value, fmt).date().isoformat()
                    except ValueError:
                        pass
            if field in ("session_start", "session_end"):
                for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M"):
                    try:
                        return datetime.strptime(value.upper(), fmt).strftime("%H:%M")
                    except ValueError:
                        pass
            return value
        if not a or not b:
            add(field.replace("_", " ").title(), "Review", "Reference or notification value missing")
        elif norm(a) == norm(b):
            add(field.replace("_", " ").title(), "Match", "Values match")
        else:
            add(field.replace("_", " ").title(), "Review", f"Form: {a} | Course: {b}")
    for field, expected in [("provider", "ProCloud"), ("certificate", "Tamkeen")]:
        value = form.get(field, "")
        # The sample uses the spelling Tamakkan.
        accepted = ["tamkeen", "tamakkan"] if field == "certificate" else ["procloud"]
        ok = any(x in value.lower() for x in accepted)
        add(field.title(), "Match" if ok else "Review", value or f"Expected {expected}")
    roster = form.get("roster", [])
    add("Trainee roster", "Review", f"{len(roster)} rows imported. Confirm approved roster and compare each assessment and attendance record.")
    def normname(value):
        return " ".join(str(value).casefold().split())
    confirmed = bool(payload.get("roster_confirmed"))
    selected = set(payload.get("selected_rows", [])) if confirmed else set()
    approved = [r for r in roster if r.get("row") in selected]
    names = {normname(r["name"]) for r in approved}
    add("Confirmed roster", "Match" if confirmed and names and len(names) == len(approved) else "Review",
        f"{len(approved)} selected rows; {len(roster)-len(approved)} excluded. Confirm the expected trainees and check duplicates.")
    schedule = payload.get("schedule", [])
    samples = payload.get("samples", [])
    if not schedule or not samples:
        add("Session plans", "Review", "Enter course schedule and sample session details.")
    else:
        for sample in samples:
            date = sample.get("date", "")
            candidates = [s for s in schedule if date and s.get("date") == date]
            fields = ["day", "start", "end", "minutes", "room"]
            match = any(all(normname(s.get(k, "")) == normname(sample.get(k, ""))
                            and str(s.get(k, "")).strip() for k in fields) for s in candidates)
            try:
                dt = datetime.strptime(date, "%Y-%m-%d")
                if dt.strftime("%A").lower() != normname(sample.get("day")):
                    match = False
                start = datetime.strptime(sample.get("start", ""), "%H:%M")
                end = datetime.strptime(sample.get("end", ""), "%H:%M")
                if (end - start).total_seconds() / 60 != float(sample.get("minutes", "")):
                    match = False
            except (ValueError, TypeError):
                match = False
            add("Session " + date, "Match" if match else "Review",
                "Matches course schedule" if match else "Date or lesson details differ from course schedule")
            try:
                total = sum(float(x) for x in str(sample.get("timeline", "")).split("+"))
                expected = float(sample.get("minutes", ""))
                add("Timeline " + date, "Match" if total == expected else "Review",
                    f"{total:g} minutes; expected {expected:g}")
            except ValueError:
                add("Timeline " + date, "Review", "Enter numeric timeline minutes separated by +")
        if len(samples) != 6:
            add("Session sample count", "Review", f"{len(samples)} samples entered; typical sample is 6. Confirm requirement.")
    assessments = payload.get("assessments", [])
    dates = payload.get("assessment_dates", {})
    for kind in ["Pre-test", "Quiz 1", "Quiz 2", "Post-test"]:
        rows = [r for r in assessments if normname(r.get("assessment")) == normname(kind)]
        found = {normname(r.get("name")) for r in rows}
        missing, extra = names - found, found - names
        ok = bool(names) and not missing and not extra and len(rows) == len(names)
        add(kind + " roster", "Match" if ok else "Review",
            f"{len(rows)} submissions; {len(missing)} missing, {len(extra)} extra. Check duplicates.")
        for row in rows:
            expected = dates.get(kind, "")
            if not expected or not row.get("date") or row.get("date") != expected:
                add(kind + " date", "Review",
                    f'{row.get("name", "")}: submitted {row.get("date", "") or "unknown"}; scheduled {expected or "not specified"}. Check absence if applicable.')
    attendance = payload.get("attendance", [])
    try:
        hours = float(payload.get("course_hours", ""))
        if hours <= 0:
            raise ValueError()
    except (ValueError, TypeError):
        hours = 0
    present = set()
    for row in attendance:
        name = normname(row.get("name"))
        present.add(name)
        try:
            manual, detailed, analysis = (float(row.get(k, "")) for k in ["manual_hours", "detailed_pct", "analysis_pct"])
            if not hours or manual < 0 or manual > hours or not 0 <= detailed <= 100 or not 0 <= analysis <= 100:
                raise ValueError()
            pct = manual / hours * 100
            ok = abs(pct-detailed) < 0.01 and abs(pct-analysis) < 0.01 and pct >= 70
            add("Attendance: " + row.get("name", ""), "Match" if ok else "Review",
                f"Manual {pct:.2f}%, detailed {detailed:g}%, analysis {analysis:g}%. Minimum 70%.")
        except (ValueError, TypeError):
            add("Attendance: " + row.get("name", ""), "Review", "Valid course hours and all three attendance values required.")
    if not names or present != names or len(attendance) != len(present):
        add("Attendance roster", "Review", "Attendance entries missing, extra or duplicated, or approved roster unavailable.")
    add("Manual attendance signatures", "Review", "Verify dates, time in/out and signatures against the original manual attendance.")
    return checks

class Handler(BaseHTTPRequestHandler):
    def respond(self, code, body, content_type="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            self.respond(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/styles.css":
            self.respond(200, (ROOT / "styles.css").read_bytes(), "text/css; charset=utf-8")
        elif path == "/history":
            self.respond(200, activity_history())
        else:
            self.respond(404, {"error": "Not found"})
    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 200_000_000:
                raise ValueError("Upload limit is 200 MB")
            data = self.rfile.read(length)
            if self.path == "/inventory":
                result = inventory(data)
                log_activity("ZIP imported", files=len(result["files"]))
                self.respond(200, result)
            elif self.path == "/validate":
                result = validate(json.loads(data))
                log_activity("Review run", matches=sum(c["status"] == "Match" for c in result),
                             reviews=sum(c["status"] == "Review" for c in result))
                self.respond(200, result)
            else:
                self.respond(404, {"error": "Not found"})
        except Exception as exc:
            self.respond(400, {"error": str(exc)})
    def log_message(self, *args):
        pass

if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8501), Handler)
    print("IQA review: http://127.0.0.1:8501  (Ctrl+C to stop)")
    webbrowser.open("http://127.0.0.1:8501")
    server.serve_forever()
