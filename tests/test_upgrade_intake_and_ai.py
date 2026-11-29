"""STUDY OS — Major Upgrade Automated Test Suite (Weekly Intake, Distribution Scheduler & AI Providers)."""
from __future__ import annotations

import io
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

from backend.config import settings
from backend.database import db_session, init_db
from backend.main import app
from backend.seed import DEFAULT_USER_EMAIL, DEFAULT_USER_PASSWORD, ensure_default_account
from backend.services.ai_providers import (
    call_model_with_fallback,
    decrypt_api_key,
    fetch_and_store_models,
    sanitize_log_text,
    select_best_free_model,
)


class _FakeHTTPResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class StudyOSUpgradeTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="studyos_upgrade_")
        cls.db_file = Path(cls._tmpdir.name) / "upgrade_study_os.db"
        settings.DB_PATH = cls.db_file
        init_db(cls.db_file)
        cls.user_id = ensure_default_account(cls.db_file)
        cls._cm = TestClient(app)
        cls.client = cls._cm.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._cm.__exit__(None, None, None)
        cls._tmpdir.cleanup()

    def _headers(self) -> dict[str, str]:
        r = self.client.post(
            "/api/auth/login",
            json={"email": DEFAULT_USER_EMAIL, "password": DEFAULT_USER_PASSWORD},
        )
        self.assertEqual(r.status_code, 200)
        return {"Authorization": f"Bearer {r.json()['token']}"}

    def test_01_preserve_all_49_old_backlog_lectures_after_migration(self):
        h = self._headers()
        old = self.client.get("/api/lectures?lecture_type=old", headers=h).json()
        self.assertEqual(len(old), 49)
        self.assertTrue(all(l["lecture_source"] == "backlog_seed" for l in old))
        self.assertTrue(all(l["status"] == "not_started" for l in old))

        # Guard: Saturday intake delete endpoint MUST refuse deleting original 49 backlog lectures
        r_del = self.client.delete(f"/api/intake/lectures/{old[0]['id']}", headers=h)
        self.assertEqual(r_del.status_code, 400)

    def test_02_saturday_text_import_duration_math_dedup_and_missing_fields(self):
        h = self._headers()
        raw_text = """محاضرات السبت:
فيزياء: المحاضرة الجديدة مدتها 3 ساعات.
كيمياء: المحاضرة الجديدة مدتها 3 ساعات ونصف.
تفاضل: المحاضرة الجديدة مدتها 4 ساعات."""
        res = self.client.post("/api/intake/import-text", headers=h, json={"raw_text": raw_text}).json()
        self.assertEqual(res["imported_count"], 3)
        self.assertEqual(res["skipped_duplicates"], 0)

        # Verify exact 1.5x duration math: 3h=120m, 3.5h=140m, 4h=160m
        watch_mins = sorted(l["expected_watch_minutes"] for l in res["imported_lectures"])
        self.assertEqual(watch_mins, [120, 140, 160])

        # Math (التفاضل) gets full homework >= 90 min
        calc_lec = next(l for l in res["imported_lectures"] if "التفاضل" in l["full_title"])
        self.assertEqual(calc_lec["homework_mode"], "full")
        self.assertGreaterEqual(calc_lec["expected_homework_minutes"], 90)

        # Re-importing the exact same Saturday text MUST deduplicate (0 new, 3 skipped)
        dup = self.client.post("/api/intake/import-text", headers=h, json={"raw_text": raw_text}).json()
        self.assertEqual(dup["imported_count"], 0)
        self.assertEqual(dup["skipped_duplicates"], 3)

        # Missing duration detection -> flagged needs_review, never silently ignored
        miss = self.client.post(
            "/api/intake/import-text",
            headers=h,
            json={"raw_text": "اللغة العربية: درس النحو الجديد بدون تحديد وقت"},
        ).json()
        self.assertGreaterEqual(len(miss["missing_fields"]), 1)
        self.assertEqual(miss["imported_lectures"][0]["scheduling_status"], "needs_review")

        # Confirm 49 old backlog lectures are STILL untouched
        old_after = self.client.get("/api/lectures?lecture_type=old", headers=h).json()
        self.assertEqual(len(old_after), 49)

    def test_03_csv_excel_quick_add_and_image_intake(self):
        h = self._headers()
        # CSV import
        csv_data = "المادة,الدرس,المدة,مدة الواجب\nالاستاتيكا,الاتزان العام,180,90\n"
        r_csv = self.client.post("/api/intake/import-csv", headers=h, json={"raw_text": csv_data}).json()
        self.assertEqual(r_csv["imported_count"], 1)
        self.assertEqual(r_csv["imported_lectures"][0]["expected_watch_minutes"], 120)

        # Excel (.xlsx) import
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["المادة", "الدرس", "المدة", "مدة الواجب"])
        ws.append(["اللغة الإنجليزية", "Unit 5 Grammar", 180, 60])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        r_xlsx = self.client.post(
            "/api/intake/import-excel",
            headers=h,
            files={"file": ("saturday.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r_xlsx.status_code, 200)
        self.assertEqual(r_xlsx.json()["imported_count"], 1)

        # Image intake without vision provider honestly asks for Vision AI instead of fabricating
        r_img = self.client.post(
            "/api/intake/import-image",
            headers=h,
            json={"image_base64": "iVBORw0KGgo=", "mime_type": "image/png"},
        ).json()
        self.assertEqual(r_img["status"], "needs_vision_provider")
        self.assertEqual(r_img["imported_count"], 0)

    def test_04_weekly_plan_preview_publish_and_midweek_replan(self):
        h = self._headers()
        prev = self.client.post("/api/intake/preview-week", headers=h, json={}).json()
        self.assertEqual(len(prev["days"]), 7)
        self.assertGreater(prev["summary"]["new_tasks_count"], 0)
        self.assertGreater(prev["summary"]["watch_hours"], 0)
        self.assertGreater(prev["summary"]["homework_hours"], 0)

        # Verify distributed across multiple days (not crammed only on Saturday)
        active_days = sum(1 for d in prev["days"] if len(d["items"]) > 0)
        self.assertGreaterEqual(active_days, 3)

        # Verify Friday respects 07:00-11:00 study window strictly
        fri = next(d for d in prev["days"] if d["is_friday"])
        for it in fri["items"]:
            self.assertGreaterEqual(it["start_time"], "07:00")
            self.assertLessEqual(it["end_time"], "11:00")

        # Publish approved plan & verify live tasks created
        pub = self.client.post("/api/intake/publish-week", headers=h, json={"run_id": prev["run_id"]}).json()
        self.assertTrue(pub["published"])
        self.assertGreater(pub["created_tasks"], 0)

        # Mid-week replan remaining days
        rep = self.client.post("/api/intake/replan-remaining-week", headers=h).json()
        self.assertGreaterEqual(rep["days_replanned"], 1)

    def test_05_ai_providers_encryption_openrouter_models_selector_and_fallback(self):
        h = self._headers()
        secret_key = "sk-or-v1-supersecretkey1234567890"

        # Save OpenRouter provider -> API key MUST be masked, never returned raw
        saved = self.client.post(
            "/api/ai-providers",
            headers=h,
            json={"provider_key": "openrouter", "api_key": secret_key, "is_active": True},
        ).json()
        self.assertTrue(saved["has_api_key"])
        self.assertNotIn(secret_key, str(saved))
        self.assertIn("••••", saved["api_key_masked"])

        # Verify Grok is honestly marked paid
        provs_list = self.client.get("/api/ai-providers", headers=h).json()
        self.assertFalse(provs_list["supported_specs"]["xai"]["is_free_tier_available"])

        # Verify log sanitizer strips secret keys
        sanitized = sanitize_log_text(f"Error calling OpenRouter with {secret_key}", [secret_key])
        self.assertNotIn(secret_key, sanitized)
        self.assertIn("[REDACTED_API_KEY]", sanitized)

        # Verify server-side encrypted storage decrypts cleanly
        with db_session() as conn:
            row = conn.execute(
                "SELECT api_key_encrypted FROM provider_configs WHERE user_id = ? AND provider_key = 'openrouter'",
                (self.user_id,),
            ).fetchone()
            self.assertNotEqual(row["api_key_encrypted"], secret_key)
            self.assertEqual(decrypt_api_key(row["api_key_encrypted"]), secret_key)

            # Fetch realistic OpenRouter models (free with tools, free without tools, paid with tools)
            fake_openrouter_payload = {
                "data": [
                    {
                        "id": "meta-llama/llama-3.3-70b-instruct:free",
                        "name": "Llama 3.3 70B Free",
                        "pricing": {"prompt": "0", "completion": "0"},
                        "context_length": 131072,
                        "supported_parameters": ["tools", "tool_choice", "response_format"],
                        "architecture": {"modality": "text->text"},
                    },
                    {
                        "id": "tiny/no-tools-model:free",
                        "name": "Tiny No-Tools Free",
                        "pricing": {"prompt": "0", "completion": "0"},
                        "context_length": 8192,
                        "supported_parameters": ["temperature"],
                        "architecture": {"modality": "text->text"},
                    },
                    {
                        "id": "openai/gpt-4o",
                        "name": "GPT-4o Paid",
                        "pricing": {"prompt": "0.0000025", "completion": "0.00001"},
                        "context_length": 128000,
                        "supported_parameters": ["tools", "response_format"],
                        "architecture": {"modality": "text+image->text"},
                    },
                ]
            }
            fetched = fetch_and_store_models(
                conn,
                self.user_id,
                "openrouter",
                http_get=lambda *a, **kw: _FakeHTTPResponse(200, fake_openrouter_payload),
            )
            self.assertTrue(fetched["ok"])
            self.assertEqual(fetched["free_models"], 3)  # openrouter/free + llama free + tiny free

            # Intelligent Free Model Selector MUST exclude paid & no-tools models and pick highest weighted free model
            def fake_probe(cand, _role):
                if cand["model_id"] == "meta-llama/llama-3.3-70b-instruct:free":
                    return {"ok": True, "tool_calling": 92, "planning": 90, "arabic": 88, "structured_output": 91, "speed": 85, "reliability": 95, "latency_ms": 420}
                return {"ok": True, "tool_calling": 80, "planning": 78, "arabic": 75, "structured_output": 80, "speed": 80, "reliability": 85, "latency_ms": 650}

            sel = select_best_free_model(conn, self.user_id, free_only=True, role_key="daily_assistant", probe_runner=fake_probe)
            self.assertTrue(sel["is_complete"])
            self.assertIn("tiny/no-tools-model:free", sel["excluded_no_tools"])
            self.assertEqual(sel["selected"]["model_id"], "meta-llama/llama-3.3-70b-instruct:free")
            self.assertTrue(sel["selected"]["is_free"])

            # Test automatic fallback when primary fails -> succeeds on free backup
            fb = call_model_with_fallback(
                conn,
                self.user_id,
                "daily_assistant",
                "رتب يومي",
                invoker=lambda prov, mid, prompt: {"ok": False, "error": "rate_limit"}
                if mid == "meta-llama/llama-3.3-70b-instruct:free"
                else {"ok": True, "content": "تم التنفيذ عبر البديل المجاني"},
            )
            self.assertTrue(fb["ok"])
            self.assertTrue(fb["fallback_used"])
            self.assertEqual(fb["model"], "openrouter/free")

            # Test free_only_mode blocks fallback to a paid model
            conn.execute(
                "UPDATE ai_model_assignments SET backup_model = 'openai/gpt-4o', free_only_mode = 1 WHERE user_id = ? AND role_key = 'daily_assistant'",
                (self.user_id,),
            )
            fb_blocked = call_model_with_fallback(
                conn,
                self.user_id,
                "daily_assistant",
                "رتب يومي",
                invoker=lambda prov, mid, prompt: {"ok": False, "error": "primary_down"},
            )
            self.assertFalse(fb_blocked["ok"])
            self.assertTrue(any("المدفوع" in e for e in fb_blocked["errors"]))

    def test_06_ai_companion_natural_saturday_intake_command(self):
        h = self._headers()
        r = self.client.post(
            "/api/ai/chat",
            headers=h,
            json={
                "message": "نزلت محاضرات السبت، ضيف محاضرة هندسة فراغية 3 ساعات ومحاضرة فيزياء 4 ساعات",
                "current_page": "saturday-center",
            },
        ).json()
        self.assertTrue(any(tc["tool"] == "saturday_intake" for tc in r["tool_calls"]))
        self.assertIsNotNone(r["pending_action"])
        self.assertEqual(r["pending_action"]["tool"], "publish_weekly_batch")


if __name__ == "__main__":
    unittest.main(verbosity=2)
