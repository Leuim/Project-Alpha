import io
import unittest
import zipfile
import tempfile
from pathlib import Path
from unittest.mock import patch
import iqa_app as app


class ReviewTests(unittest.TestCase):
    def test_activity_log(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(app, "DB_PATH", Path(directory) / "test.sqlite3"):
                app.log_activity("ZIP imported", files=12)
                app.log_activity("Review run", matches=4, reviews=2)
                history = app.activity_history()
                self.assertEqual(history[0]["match_count"], 4)
                self.assertEqual(history[1]["file_count"], 12)

    def test_categories(self):
        self.assertEqual(app.classify("2 Training/Trainer/AhmedCV.pdf"), "Trainer CV")
        self.assertEqual(app.classify("Lesson_Plan_Topic_1.1.pdf"), "Session plan")
        self.assertEqual(app.classify("Cisco Approval letter.pdf"), "Awarding body approval")
        self.assertEqual(app.classify("CCST IT Support MOL Approval.pdf"), "Certification MOL approval")

    def test_inventory(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("Group/Course Plan.pdf", "example")
        result = app.inventory(data.getvalue())
        self.assertEqual(result["counts"]["Course plan"], 1)

    def test_review(self):
        payload = {
            "notification": {"roster": [{"name": "Student A", "status": "Approved", "row": 23}]},
            "roster_confirmed": True, "selected_rows": [23],
            "schedule": [{"date": "2026-08-16", "day": "Sunday", "start": "14:00",
                          "end": "18:00", "minutes": "240", "room": "1"}],
            "samples": [{"date": "2026-08-16", "day": "Sunday", "start": "14:00",
                         "end": "18:00", "minutes": "240", "room": "1", "timeline": "60+180"}],
            "course_hours": 100,
            "attendance": [{"name": "Student A", "manual_hours": 69,
                            "detailed_pct": 69, "analysis_pct": 69}]
        }
        checks = {c["label"]: c["status"] for c in app.validate(payload)}
        self.assertEqual(checks["Timeline 2026-08-16"], "Match")
        self.assertEqual(checks["Attendance: Student A"], "Review")


if __name__ == "__main__":
    unittest.main()
