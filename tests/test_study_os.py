"""STUDY OS — Comprehensive Automated Test Suite (unittest & pytest compatible)."""
from __future__ import annotations

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import settings
from backend.database import init_db
from backend.main import app
from backend.seed import DEFAULT_USER_EMAIL, DEFAULT_USER_PASSWORD, ensure_default_account


class StudyOSTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="studyos_test_")
        cls.db_file = Path(cls._tmpdir.name) / "test_study_os.db"
        settings.DB_PATH = cls.db_file
        init_db(cls.db_file)
        ensure_default_account(cls.db_file)
        cls._cm = TestClient(app)
        cls.client = cls._cm.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._cm.__exit__(None, None, None)
        cls._tmpdir.cleanup()

    def _auth_headers(self) -> dict[str, str]:
        r = self.client.post(
            "/api/auth/login",
            json={"email": DEFAULT_USER_EMAIL, "password": DEFAULT_USER_PASSWORD},
        )
        self.assertEqual(r.status_code, 200)
        return {"Authorization": f"Bearer {r.json()['token']}"}

    def test_01_seed_data_integrity(self):
        headers = self._auth_headers()
        subjects = self.client.get("/api/subjects", headers=headers).json()
        self.assertEqual(len(subjects), 8)

        lectures = self.client.get("/api/lectures", headers=headers).json()
        self.assertEqual(len(lectures), 49)
        for lec in lectures:
            self.assertIn("—", lec["full_title"])
            self.assertIn("المحاضرة", lec["full_title"])
            self.assertNotIn("هـ1", lec["full_title"])
            self.assertNotIn("E1", lec["full_title"])

        classes = self.client.get("/api/classes", headers=headers).json()
        self.assertEqual(len(classes), 13)
        self.assertTrue(all(c["day_of_week"] != 4 for c in classes))

    def test_02_auth_and_user_isolation(self):
        bad = self.client.post("/api/auth/login", json={"email": DEFAULT_USER_EMAIL, "password": "wrong"})
        self.assertEqual(bad.status_code, 401)

        self.client.cookies.clear()
        unauth = self.client.get("/api/subjects")
        self.assertEqual(unauth.status_code, 401)

        reg = self.client.post(
            "/api/auth/register",
            json={"email": "other@studyos.local", "password": "password123", "full_name": "طالب آخر"},
        )
        self.assertEqual(reg.status_code, 200)
        other_headers = {"Authorization": f"Bearer {reg.json()['token']}"}
        primary_headers = self._auth_headers()

        t = self.client.post(
            "/api/tasks",
            headers=primary_headers,
            json={"title": "مهمة خاصة بالطالب الأول", "scheduled_date": date.today().isoformat(), "expected_minutes": 30},
        ).json()
        r_del = self.client.delete(f"/api/tasks/{t['id']}", headers=other_headers)
        self.assertEqual(r_del.status_code, 404)

    def test_03_task_crud_split_duplicate_postpone_complete(self):
        headers = self._auth_headers()
        today = date.today()
        monday = (today + timedelta(days=(0 - today.weekday()) % 7 or 7)).isoformat()

        res = self.client.post(
            "/api/tasks",
            headers=headers,
            json={
                "title": "مراجعة الفصل الأول فيزياء",
                "scheduled_date": monday,
                "start_time": "08:30",
                "expected_minutes": 60,
                "task_type": "review",
            },
        )
        self.assertEqual(res.status_code, 200)
        task = res.json()
        self.assertEqual(task["end_time"], "09:30")

        upd = self.client.patch(f"/api/tasks/{task['id']}", headers=headers, json={"expected_minutes": 45})
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["end_time"], "09:15")

        dup = self.client.post(f"/api/tasks/{task['id']}/duplicate", headers=headers)
        self.assertEqual(dup.status_code, 200)

        sp = self.client.post(f"/api/tasks/{task['id']}/split", headers=headers, json={"parts": 2})
        self.assertEqual(sp.status_code, 200)
        part_id = sp.json()["created_task_ids"][0]

        pp = self.client.post(
            f"/api/tasks/{part_id}/postpone",
            headers=headers,
            json={"new_date": (date.fromisoformat(monday) + timedelta(days=1)).isoformat(), "reason": "تأخر الحصة"},
        )
        self.assertEqual(pp.status_code, 200)
        self.assertEqual(pp.json()["status"], "postponed")
        self.assertEqual(pp.json()["postpone_reason"], "تأخر الحصة")

        comp = self.client.post(f"/api/tasks/{part_id}/complete", headers=headers)
        self.assertEqual(comp.status_code, 200)
        self.assertEqual(comp.json()["status"], "completed")

        d = self.client.delete(f"/api/tasks/{dup.json()['id']}", headers=headers)
        self.assertEqual(d.status_code, 200)

    def test_04_conflict_prevention_classes_sleep_friday_overlap(self):
        headers = self._auth_headers()
        today = date.today()
        sat = today + timedelta(days=(5 - today.weekday()) % 7 or 7)
        r_cls = self.client.post(
            "/api/tasks",
            headers=headers,
            json={"title": "مهمة متعارضة", "scheduled_date": sat.isoformat(), "start_time": "11:15", "expected_minutes": 45},
        )
        self.assertEqual(r_cls.status_code, 409)

        r_sleep = self.client.post(
            "/api/tasks",
            headers=headers,
            json={"title": "مهمة وقت النوم", "scheduled_date": sat.isoformat(), "start_time": "23:15", "expected_minutes": 30},
        )
        self.assertEqual(r_sleep.status_code, 409)

        fri = today + timedelta(days=(4 - today.weekday()) % 7 or 7)
        r_fri = self.client.post(
            "/api/tasks",
            headers=headers,
            json={"title": "مهمة الجمعة مساءً", "scheduled_date": fri.isoformat(), "start_time": "15:00", "expected_minutes": 45},
        )
        self.assertEqual(r_fri.status_code, 409)

        r1 = self.client.post(
            "/api/tasks",
            headers=headers,
            json={"title": "مهمة أولى", "scheduled_date": sat.isoformat(), "start_time": "08:15", "expected_minutes": 60},
        )
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.post(
            "/api/tasks",
            headers=headers,
            json={"title": "مهمة متداخلة", "scheduled_date": sat.isoformat(), "start_time": "08:45", "expected_minutes": 45},
        )
        self.assertEqual(r2.status_code, 409)

    def test_05_lecture_duration_math_and_separate_watch_homework(self):
        headers = self._auth_headers()
        subjects = self.client.get("/api/subjects", headers=headers).json()
        physics = next(s for s in subjects if "الفيزياء" in s["name"])

        lec = self.client.post(
            "/api/lectures",
            headers=headers,
            json={
                "subject_id": physics["id"],
                "lesson_name": "التيار الكهربائي وقانون أوم",
                "lecture_type": "new",
                "raw_duration_minutes": 210,
                "expected_homework_minutes": 75,
            },
        ).json()
        self.assertEqual(lec["expected_watch_minutes"], 140)
        self.assertEqual(lec["homework_mode"], "full")

        w = self.client.post(f"/api/lectures/{lec['id']}/mark-watched", headers=headers).json()
        self.assertEqual(w["status"], "watched")

        c = self.client.patch(
            f"/api/lectures/{lec['id']}",
            headers=headers,
            json={"homework_completion_pct": 100, "status": "completed"},
        ).json()
        self.assertEqual(c["status"], "completed")

    def test_06_smart_scheduler_capacity_and_undo(self):
        headers = self._auth_headers()
        target = (date.today() + timedelta(days=2)).isoformat()
        gen = self.client.post("/api/schedule/generate", headers=headers, json={"date": target, "plan_type": "daily"})
        self.assertEqual(gen.status_code, 200)
        data = gen.json()
        self.assertLessEqual(data["planned_minutes"], data["available_minutes"])

        cap = self.client.get(f"/api/schedule/capacity?target_date={target}", headers=headers).json()
        self.assertTrue(cap["is_feasible"])

        undo = self.client.post("/api/schedule/undo", headers=headers).json()
        self.assertTrue(undo["reverted"])

    def test_07_focus_timer_and_offline_sync(self):
        headers = self._auth_headers()
        start = self.client.post(
            "/api/focus/start",
            headers=headers,
            json={"timer_type": "focus", "mode": "pomodoro", "planned_seconds": 1500, "source": "web"},
        )
        self.assertEqual(start.status_code, 200)
        sid = start.json()["id"]

        fin = self.client.post(
            f"/api/focus/{sid}/finish",
            headers=headers,
            json={"actual_seconds": 1500, "status": "completed"},
        )
        self.assertEqual(fin.status_code, 200)
        self.assertEqual(fin.json()["actual_seconds"], 1500)

        sync = self.client.post(
            "/api/focus/sync-offline",
            headers=headers,
            json={"sessions": [{"id": "foc_offline_test_1", "timer_type": "homework", "mode": "custom", "planned_seconds": 3600, "actual_seconds": 3550, "status": "completed"}]},
        )
        self.assertEqual(sync.status_code, 200)
        self.assertEqual(sync.json()["synced_count"], 1)

        sync2 = self.client.post(
            "/api/focus/sync-offline",
            headers=headers,
            json={"sessions": [{"id": "foc_offline_test_1", "actual_seconds": 3550}]},
        )
        self.assertEqual(sync2.json()["synced_count"], 0)

        ach = self.client.get("/api/achievements", headers=headers).json()
        first_focus = next(a for a in ach["achievements"] if a["code"] == "first_focus")
        self.assertTrue(first_focus["unlocked"])

    def test_08_ai_companion_tools_and_confirmation(self):
        headers = self._auth_headers()
        r1 = self.client.post(
            "/api/ai/chat",
            headers=headers,
            json={"message": "نزلت محاضرة جديدة في الفيزياء مدتها 3 ساعات ونصف", "current_page": "lectures"},
        ).json()
        self.assertTrue(any(tc["tool"] == "add_lecture" for tc in r1["tool_calls"]))
        self.assertIn("140", r1["reply"])

        r2 = self.client.post(
            "/api/ai/chat",
            headers=headers,
            json={"message": "أنا زهقت ومش قادر أكمل", "current_page": "today"},
        ).json()
        self.assertEqual(len(r2["tool_calls"]), 0)

        r3 = self.client.post(
            "/api/ai/chat",
            headers=headers,
            json={"message": "عايز أركز على الرياضيات الأسبوع ده", "current_page": "schedule"},
        ).json()
        self.assertIsNotNone(r3["pending_action"])
        self.assertEqual(r3["pending_action"]["tool"], "reschedule_week")

        conf = self.client.post(
            "/api/ai/confirm-action",
            headers=headers,
            json={"tool": r3["pending_action"]["tool"], "args": r3["pending_action"]["args"]},
        )
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.json()["status"], "executed")

    def test_09_prayer_times_astronomical_and_spiritual(self):
        headers = self._auth_headers()
        p = self.client.get("/api/prayers", headers=headers).json()
        t = p["calculation"]["times"]
        self.assertTrue(t["Fajr"] < t["Sunrise"] < t["Dhuhr"] < t["Asr"] < t["Maghrib"] < t["Isha"])

        sp = self.client.get("/api/spiritual", headers=headers).json()
        texts = [v["text"] for v in sp["verses"]]
        self.assertIn("أَلَا بِذِكْرِ اللَّهِ تَطْمَئِنُّ الْقُلُوبُ", texts)
        self.assertIn("فَإِنَّ مَعَ الْعُسْرِ يُسْرًا", texts)

    def test_10_export_pdf_csv_json_and_restore(self):
        headers = self._auth_headers()
        pdf = self.client.get("/api/export/pdf", headers=headers)
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertGreater(len(pdf.content), 5000)

        csv_r = self.client.get("/api/export/csv", headers=headers)
        self.assertEqual(csv_r.status_code, 200)
        self.assertIn("التاريخ", csv_r.text)

        bk = self.client.get("/api/export/json", headers=headers)
        self.assertEqual(bk.status_code, 200)
        payload = bk.json()
        self.assertEqual(len(payload["tables"]["subjects"]), 8)

        rest = self.client.post("/api/import/json", headers=headers, json=payload)
        self.assertEqual(rest.status_code, 200)
        self.assertTrue(rest.json()["restored"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
