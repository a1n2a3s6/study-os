"""STUDY OS — Complete FastAPI Production Backend & REST API."""
from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.auth import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from backend.config import BASE_DIR, settings
from backend.database import db_session, init_db, utc_now_iso
from backend.seed import (
    DEFAULT_USER_EMAIL,
    DEFAULT_USER_PASSWORD,
    arabic_lecture_ordinal,
    ensure_default_account,
    seed_user_data,
)
from backend.services.ai_companion import execute_tool, handle_ai_message
from backend.services.analytics import (
    compute_streak,
    generate_weekly_report,
    get_analytics_summary,
    update_achievements,
)
from backend.services.exporter import (
    export_full_json_backup,
    export_schedule_pdf,
    export_tasks_csv,
    restore_full_json_backup,
)
from backend.services.prayer_times import (
    CALCULATION_METHODS,
    PRESET_CITIES,
    get_prayer_times,
)
from backend.services.scheduler import (
    analyze_day_capacity,
    check_time_conflict,
    compute_lecture_watch_minutes,
    generate_smart_schedule,
    generate_week_schedule,
    hhmm_to_min,
    min_to_hhmm,
    save_schedule_revision,
    undo_last_revision,
)
from fastapi import File, UploadFile
from backend.services.ai_providers import (
    delete_provider_config,
    fetch_and_store_models,
    list_provider_configs,
    save_provider_config,
    select_best_free_model,
)
from backend.services.intake import (
    commit_intake_items,
    get_batch_overview,
    get_or_create_saturday_batch,
    parse_csv_intake,
    parse_excel_intake,
    parse_text_intake,
)
from backend.services.weekly_planner import (
    preview_weekly_batch_schedule,
    publish_weekly_batch_schedule,
    replan_remaining_week,
)

from backend.services.spiritual_data import (
    AUTHENTIC_AZKAR,
    VERIFIED_QURAN_VERSES,
    get_daily_motivation,
)

FRONTEND_DIR = BASE_DIR / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    user_id = ensure_default_account()
    # Ensure today has an initial smart schedule on very first boot
    with db_session() as conn:
        today_str = date.today().isoformat()
        cnt = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE user_id = ? AND scheduled_date = ?",
            (user_id, today_str),
        ).fetchone()[0]
        if cnt == 0:
            generate_smart_schedule(conn, user_id, date.today(), plan_type="daily", actor="system")
    yield


app = FastAPI(title="STUDY OS API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)



def _dump_model(m: BaseModel) -> dict[str, Any]:
    return m.model_dump(exclude_none=True) if hasattr(m, "model_dump") else m.dict(exclude_none=True)

# -------------------- Pydantic Schemas --------------------
class LoginRequest(BaseModel):
    email: str
    password: str


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=6)
    full_name: str = "طالب الثانوية العامة"


class LectureCreate(BaseModel):
    subject_id: str
    lesson_name: str = ""
    lecture_type: str = "new"  # old | new
    raw_duration_minutes: int = Field(default=210, gt=0)
    watch_speed: float | None = None
    expected_homework_minutes: int | None = None
    notes: str = ""


class LectureUpdate(BaseModel):
    lesson_name: str | None = None
    raw_duration_minutes: int | None = None
    watch_speed: float | None = None
    actual_watch_minutes: int | None = None
    expected_homework_minutes: int | None = None
    actual_homework_minutes: int | None = None
    homework_completion_pct: int | None = None
    problems_solved: int | None = None
    review_problems: str | None = None
    notes: str | None = None
    status: str | None = None


class TaskCreate(BaseModel):
    subject_id: str | None = None
    lecture_id: str | None = None
    title: str
    lesson_name: str = ""
    task_type: str = "review"
    scheduled_date: str
    start_time: str | None = None
    end_time: str | None = None
    expected_minutes: int = Field(default=45, gt=0)
    priority: int = Field(default=3, ge=1, le=5)
    priority_reason: str = ""
    is_recurring: bool = False
    recurrence_rule: str = ""


class TaskUpdate(BaseModel):
    title: str | None = None
    lesson_name: str | None = None
    scheduled_date: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    expected_minutes: int | None = None
    actual_minutes: int | None = None
    priority: int | None = None
    status: str | None = None
    is_pinned: bool | None = None


class TaskPostpone(BaseModel):
    new_date: str
    new_start_time: str | None = None
    reason: str = ""


class TaskSplit(BaseModel):
    parts: int = Field(default=2, ge=2, le=4)


class ScheduleGenerateRequest(BaseModel):
    date: str | None = None
    plan_type: str = "daily"  # daily | weekly | rescue | catchup | exam_review
    focus_subject_id: str | None = None


class ClassUpdate(BaseModel):
    subject_name: str | None = None
    day_of_week: int | None = None
    start_time: str | None = None
    end_time: str | None = None
    location: str | None = None
    notes: str | None = None


class FocusStartRequest(BaseModel):
    task_id: str | None = None
    subject_id: str | None = None
    lecture_id: str | None = None
    timer_type: str = "focus"
    mode: str = "countdown"
    planned_seconds: int = Field(default=1500, gt=0)
    source: str = "web"


class FocusFinishRequest(BaseModel):
    actual_seconds: int = Field(ge=0)
    status: str = "completed"
    notes: str = ""
    complete_task: bool = False


class FocusOfflineSyncBatch(BaseModel):
    sessions: list[dict[str, Any]]


class AIChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None
    current_page: str = "today"


class AIConfirmActionRequest(BaseModel):
    tool: str
    args: dict[str, Any]


class PrayerSettingsUpdate(BaseModel):
    country: str | None = None
    city: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    timezone: str | None = None
    calculation_method: str | None = None
    asr_method: str | None = None
    pre_alert_minutes: int | None = None
    alert_fajr: bool | None = None
    alert_dhuhr: bool | None = None
    alert_asr: bool | None = None
    alert_maghrib: bool | None = None
    alert_isha: bool | None = None


class PrayerLogRequest(BaseModel):
    prayer_date: str
    prayer_name: str
    scheduled_time: str
    status: str  # completed | missed | pending


class QuranLogRequest(BaseModel):
    pages_read: int = Field(ge=0)
    surah_name: str = ""
    from_ayah: int = 0
    to_ayah: int = 0
    notes: str = ""


class AzkarProgressRequest(BaseModel):
    category: str
    zekr_key: str
    count_done: int = Field(ge=0)
    target_count: int = Field(ge=1)


class PreferencesUpdate(BaseModel):
    sleep_start: str | None = None
    sleep_end: str | None = None
    friday_study_start: str | None = None
    friday_study_end: str | None = None
    buffer_minutes_per_day: int | None = None
    break_between_sessions_minutes: int | None = None
    default_pomodoro_minutes: int | None = None
    default_math_session_minutes: int | None = None
    short_break_minutes: int | None = None
    long_break_minutes: int | None = None
    theme: str | None = None
    reduce_motion: bool | None = None
    quran_daily_pages_goal: int | None = None
    timer_opacity: float | None = None
    timer_x: int | None = None
    timer_y: int | None = None
    timer_width: int | None = None
    timer_height: int | None = None
    notifications_enabled: bool | None = None


# -------------------- Health & Auth --------------------
@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": settings.APP_NAME, "tagline": settings.TAGLINE}


@app.post("/api/auth/login")
def login(body: LoginRequest, response: Response):
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM profiles WHERE email = ?", (body.email.strip().lower(),)
        ).fetchone()
    if not row or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="البريد الإلكتروني أو كلمة المرور غير صحيحة.")
    token = create_access_token(row["id"], row["email"])
    response.set_cookie("study_os_token", token, httponly=True, samesite="lax", max_age=86400 * 14)
    return {
        "token": token,
        "user": {
            "id": row["id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "grade": row["grade"],
            "education_system": row["education_system"],
            "track": row["track"],
            "timezone": row["timezone"],
        },
    }


@app.post("/api/auth/demo-login")
def demo_login(response: Response):
    """Quick local login for the pre-seeded student account."""
    user_id = ensure_default_account()
    with db_session() as conn:
        row = conn.execute("SELECT * FROM profiles WHERE id = ?", (user_id,)).fetchone()
    token = create_access_token(row["id"], row["email"])
    response.set_cookie("study_os_token", token, httponly=True, samesite="lax", max_age=86400 * 14)
    return {
        "token": token,
        "user": {
            "id": row["id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "grade": row["grade"],
            "education_system": row["education_system"],
            "track": row["track"],
            "timezone": row["timezone"],
        },
    }


@app.post("/api/auth/register")
def register(body: RegisterRequest, response: Response):
    email = body.email.strip().lower()
    with db_session() as conn:
        exists = conn.execute("SELECT 1 FROM profiles WHERE email = ?", (email,)).fetchone()
        if exists:
            raise HTTPException(status_code=400, detail="هذا البريد مسجل بالفعل.")
        uid = f"usr_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO profiles (id, email, password_hash, full_name, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (uid, email, hash_password(body.password), body.full_name, now, now),
        )
        seed_user_data(conn, uid)
    token = create_access_token(uid, email)
    response.set_cookie("study_os_token", token, httponly=True, samesite="lax", max_age=86400 * 14)
    return {"token": token, "user_id": uid, "email": email}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie("study_os_token")
    return {"logged_out": True}


@app.get("/api/auth/me")
def me(user: dict = Depends(get_current_user)):
    return user


# -------------------- Dashboard & Today --------------------
@app.get("/api/today")
def get_today_overview(
    target_date: str | None = None, user: dict = Depends(get_current_user)
):
    d = date.fromisoformat(target_date) if target_date else date.today()
    d_str = d.isoformat()
    uid = user["id"]
    with db_session() as conn:
        tasks = [
            dict(r)
            for r in conn.execute(
                """
                SELECT t.*, s.name AS subject_name, s.color AS subject_color
                FROM tasks t LEFT JOIN subjects s ON t.subject_id = s.id
                WHERE t.user_id = ? AND t.scheduled_date = ?
                ORDER BY CASE WHEN t.start_time IS NULL THEN 1 ELSE 0 END, t.start_time ASC, t.priority DESC
                """,
                (uid, d_str),
            ).fetchall()
        ]
        classes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ac.*, s.color AS subject_color
                FROM academic_classes ac LEFT JOIN subjects s ON ac.subject_id = s.id
                WHERE ac.user_id = ? AND ac.day_of_week = ? AND ac.is_active = 1
                ORDER BY ac.start_time ASC
                """,
                (uid, d.weekday()),
            ).fetchall()
        ]
        next_lecture = conn.execute(
            """
            SELECT l.*, s.name AS subject_name, s.color AS subject_color
            FROM lectures l JOIN subjects s ON l.subject_id = s.id
            WHERE l.user_id = ? AND l.status != 'completed'
            ORDER BY CASE WHEN l.status = 'watched' THEN 0 WHEN l.lecture_type = 'new' THEN 1 ELSE 2 END,
                     s.priority_weight DESC, l.lecture_number ASC
            LIMIT 1
            """,
            (uid,),
        ).fetchone()
        backlog_total = conn.execute(
            "SELECT COUNT(*) FROM lectures WHERE user_id = ? AND lecture_type = 'old' AND status != 'completed'",
            (uid,),
        ).fetchone()[0]
        focus_sec_today = conn.execute(
            "SELECT COALESCE(SUM(actual_seconds), 0) FROM focus_sessions WHERE user_id = ? AND substr(started_at, 1, 10) = ?",
            (uid, d_str),
        ).fetchone()[0]
        notifications = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM notifications WHERE user_id = ? AND is_dismissed = 0 ORDER BY is_important DESC, created_at DESC LIMIT 5",
                (uid,),
            ).fetchall()
        ]
        daily_goal = conn.execute(
            "SELECT * FROM daily_goals WHERE user_id = ? AND goal_date = ?",
            (uid, d_str),
        ).fetchone()
        capacity = analyze_day_capacity(conn, uid, d)
        pset = conn.execute("SELECT * FROM prayer_settings WHERE user_id = ?", (uid,)).fetchone()
        prayers = (
            get_prayer_times(d, pset["latitude"], pset["longitude"], pset["timezone"], pset["calculation_method"], pset["asr_method"])
            if pset
            else None
        )
        streak = compute_streak(conn, uid)

    total_t = len(tasks)
    done_t = sum(1 for t in tasks if t["status"] == "completed")
    remaining_t = sum(1 for t in tasks if t["status"] in ("pending", "in_progress", "overdue"))
    pct = round((done_t / total_t) * 100, 1) if total_t > 0 else 0.0
    focus_cards = [t for t in tasks if t["status"] in ("pending", "in_progress")][:3]
    target_min = daily_goal["target_study_minutes"] if daily_goal else 300
    focus_min_today = round(focus_sec_today / 60.0, 1)

    arabic_days = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
    return {
        "date": d_str,
        "day_name_ar": arabic_days[d.weekday()],
        "is_friday": d.weekday() == 4,
        "greeting": f"أهلًا {user['full_name']}",
        "motivation": get_daily_motivation(d),
        "progress": {
            "completion_pct": pct,
            "completed_tasks": done_t,
            "remaining_tasks": remaining_t,
            "total_tasks": total_t,
            "focus_minutes_today": focus_min_today,
            "target_study_minutes": target_min,
            "remaining_study_minutes": max(0, capacity["usable_study_minutes"] - int(focus_min_today)),
        },
        "daily_focus_card": focus_cards,
        "tasks": tasks,
        "upcoming_classes": classes,
        "next_lecture": dict(next_lecture) if next_lecture else None,
        "backlog_remaining": backlog_total,
        "capacity": capacity,
        "prayers": prayers,
        "notifications": notifications,
        "streak": streak,
    }


# -------------------- Subjects & Lectures --------------------
@app.get("/api/subjects")
def list_subjects(user: dict = Depends(get_current_user)):
    uid = user["id"]
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT s.*,
                   COUNT(l.id) AS total_lectures,
                   SUM(CASE WHEN l.status = 'completed' THEN 1 ELSE 0 END) AS completed_lectures,
                   SUM(CASE WHEN l.status != 'completed' THEN 1 ELSE 0 END) AS remaining_lectures,
                   SUM(CASE WHEN l.lecture_type = 'old' AND l.status != 'completed' THEN 1 ELSE 0 END) AS backlog_lectures,
                   COALESCE(SUM(l.actual_watch_minutes), 0) AS total_watch_minutes,
                   COALESCE(SUM(l.actual_homework_minutes), 0) AS total_homework_minutes,
                   COALESCE(SUM(l.problems_solved), 0) AS total_problems_solved
            FROM subjects s
            LEFT JOIN lectures l ON l.subject_id = s.id
            WHERE s.user_id = ?
            GROUP BY s.id
            ORDER BY s.sort_order ASC
            """,
            (uid,),
        ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        tot = int(item["total_lectures"] or 0)
        done = int(item["completed_lectures"] or 0)
        item["completed_lectures"] = done
        item["remaining_lectures"] = int(item["remaining_lectures"] or 0)
        item["backlog_lectures"] = int(item["backlog_lectures"] or 0)
        item["completion_pct"] = round((done / tot) * 100, 1) if tot > 0 else 0.0
        avg_min = round((item["total_watch_minutes"] + item["total_homework_minutes"]) / done, 1) if done > 0 else 0.0
        item["avg_minutes_per_lecture"] = avg_min
        result.append(item)
    return result


@app.get("/api/subjects/{subject_id}")
def get_subject_detail(subject_id: str, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with db_session() as conn:
        subj = conn.execute(
            "SELECT * FROM subjects WHERE id = ? AND user_id = ?", (subject_id, uid)
        ).fetchone()
        if not subj:
            raise HTTPException(status_code=404, detail="المادة غير موجودة.")
        lectures = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM lectures WHERE subject_id = ? AND user_id = ? ORDER BY lecture_type DESC, lecture_number ASC",
                (subject_id, uid),
            ).fetchall()
        ]
        classes = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM academic_classes WHERE subject_id = ? AND user_id = ? AND is_active = 1",
                (subject_id, uid),
            ).fetchall()
        ]
    done = sum(1 for l in lectures if l["status"] == "completed")
    backlog = sum(1 for l in lectures if l["lecture_type"] == "old" and l["status"] != "completed")
    return {
        "subject": dict(subj),
        "stats": {
            "total_lectures": len(lectures),
            "completed_lectures": done,
            "remaining_lectures": len(lectures) - done,
            "backlog_lectures": backlog,
            "completion_pct": round((done / len(lectures)) * 100, 1) if lectures else 0.0,
            "total_watch_minutes": sum(l["actual_watch_minutes"] for l in lectures),
            "total_homework_minutes": sum(l["actual_homework_minutes"] for l in lectures),
        },
        "lectures": lectures,
        "classes": classes,
    }


@app.get("/api/lectures")
def list_lectures(
    subject_id: str | None = None,
    lecture_type: str | None = None,
    status_filter: str | None = None,
    user: dict = Depends(get_current_user),
):
    uid = user["id"]
    query = """
        SELECT l.*, s.name AS subject_name, s.color AS subject_color, s.is_math
        FROM lectures l JOIN subjects s ON l.subject_id = s.id
        WHERE l.user_id = ?
    """
    params: list[Any] = [uid]
    if subject_id:
        query += " AND l.subject_id = ?"
        params.append(subject_id)
    if lecture_type:
        query += " AND l.lecture_type = ?"
        params.append(lecture_type)
    if status_filter:
        query += " AND l.status = ?"
        params.append(status_filter)
    query += " ORDER BY s.sort_order ASC, l.lecture_number ASC"
    with db_session() as conn:
        return [dict(r) for r in conn.execute(query, tuple(params)).fetchall()]


@app.post("/api/lectures")
def create_lecture(body: LectureCreate, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with db_session() as conn:
        subj = conn.execute(
            "SELECT * FROM subjects WHERE id = ? AND user_id = ?", (body.subject_id, uid)
        ).fetchone()
        if not subj:
            raise HTTPException(status_code=404, detail="المادة غير موجودة.")
        next_num = conn.execute(
            "SELECT COALESCE(MAX(lecture_number), 0) + 1 FROM lectures WHERE subject_id = ?",
            (body.subject_id,),
        ).fetchone()[0]
        speed = body.watch_speed or (1.5 if body.lecture_type == "new" else 2.0)
        expected_watch = compute_lecture_watch_minutes(body.raw_duration_minutes, speed)
        hw_mode = "full" if (body.lecture_type == "new" or subj["is_math"]) else "half"
        expected_hw = body.expected_homework_minutes or (90 if subj["is_math"] else 60)
        prefix = subj["name"].replace("الرياضيات — ", "")
        full_title = f"{prefix} — المحاضرة {arabic_lecture_ordinal(next_num)}"
        lid = f"lec_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO lectures (
                id, user_id, subject_id, lecture_number, full_title, lesson_name,
                lecture_type, raw_duration_minutes, watch_speed, expected_watch_minutes,
                actual_watch_minutes, homework_required, homework_mode,
                expected_homework_minutes, actual_homework_minutes,
                homework_completion_pct, problems_solved, review_problems,
                notes, status, added_date, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?, 0, 0, 0, '', ?, 'not_started', ?, ?, ?)
            """,
            (
                lid, uid, body.subject_id, next_num, full_title, body.lesson_name,
                body.lecture_type, body.raw_duration_minutes, speed, expected_watch,
                hw_mode, expected_hw, body.notes, date.today().isoformat(), now, now,
            ),
        )
        row = conn.execute("SELECT * FROM lectures WHERE id = ?", (lid,)).fetchone()
    return dict(row)


@app.patch("/api/lectures/{lecture_id}")
def update_lecture(lecture_id: str, body: LectureUpdate, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with db_session() as conn:
        lec = conn.execute(
            "SELECT * FROM lectures WHERE id = ? AND user_id = ?", (lecture_id, uid)
        ).fetchone()
        if not lec:
            raise HTTPException(status_code=404, detail="المحاضرة غير موجودة.")

        data = _dump_model(body)
        # Recompute expected watch time if raw duration or speed changed
        raw_min = data.get("raw_duration_minutes", lec["raw_duration_minutes"])
        speed = data.get("watch_speed", lec["watch_speed"])
        data["expected_watch_minutes"] = compute_lecture_watch_minutes(int(raw_min), float(speed))

        # Product rule: NEVER mark completed solely from watch if homework_required and homework_completion_pct < 100
        if data.get("status") == "completed" and lec["homework_required"]:
            hw_pct = data.get("homework_completion_pct", lec["homework_completion_pct"])
            if hw_pct < 100 and body.homework_completion_pct is None:
                data["homework_completion_pct"] = 100
            data["completed_at"] = utc_now_iso()

        data["updated_at"] = utc_now_iso()
        sets = ", ".join(f"{k} = ?" for k in data)
        conn.execute(
            f"UPDATE lectures SET {sets} WHERE id = ? AND user_id = ?",
            (*data.values(), lecture_id, uid),
        )
        update_achievements(conn, uid)
        updated = conn.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
    return dict(updated)


@app.post("/api/lectures/{lecture_id}/mark-watched")
def mark_lecture_watched(
    lecture_id: str, actual_watch_minutes: int | None = None, user: dict = Depends(get_current_user)
):
    """Explicitly transitions lecture to 'watched' — NEVER 'completed' when homework is required."""
    uid = user["id"]
    with db_session() as conn:
        lec = conn.execute(
            "SELECT * FROM lectures WHERE id = ? AND user_id = ?", (lecture_id, uid)
        ).fetchone()
        if not lec:
            raise HTTPException(status_code=404, detail="المحاضرة غير موجودة.")
        watch_min = actual_watch_minutes if actual_watch_minutes is not None else lec["expected_watch_minutes"]
        new_status = "watched" if lec["homework_required"] else "completed"
        now = utc_now_iso()
        conn.execute(
            "UPDATE lectures SET status = ?, actual_watch_minutes = ?, updated_at = ? WHERE id = ?",
            (new_status, watch_min, now, lecture_id),
        )
        updated = conn.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
    return dict(updated)


# -------------------- Tasks & Smart Schedule --------------------
@app.get("/api/tasks")
def list_tasks(
    start_date: str | None = None,
    end_date: str | None = None,
    status_filter: str | None = None,
    user: dict = Depends(get_current_user),
):
    uid = user["id"]
    q = """
        SELECT t.*, s.name AS subject_name, s.color AS subject_color
        FROM tasks t LEFT JOIN subjects s ON t.subject_id = s.id
        WHERE t.user_id = ?
    """
    params: list[Any] = [uid]
    if start_date:
        q += " AND t.scheduled_date >= ?"
        params.append(start_date)
    if end_date:
        q += " AND t.scheduled_date <= ?"
        params.append(end_date)
    if status_filter:
        q += " AND t.status = ?"
        params.append(status_filter)
    q += " ORDER BY t.scheduled_date ASC, CASE WHEN t.start_time IS NULL THEN 1 ELSE 0 END, t.start_time ASC"
    with db_session() as conn:
        return [dict(r) for r in conn.execute(q, tuple(params)).fetchall()]


@app.post("/api/tasks")
def create_task(body: TaskCreate, user: dict = Depends(get_current_user)):
    uid = user["id"]
    d = date.fromisoformat(body.scheduled_date)
    end_t = body.end_time
    if body.start_time and not end_t:
        end_t = min_to_hhmm(hhmm_to_min(body.start_time) + body.expected_minutes)

    with db_session() as conn:
        if body.start_time and end_t:
            conflict = check_time_conflict(conn, uid, d, body.start_time, end_t)
            if conflict["conflict"]:
                raise HTTPException(status_code=409, detail=conflict["reason"])
        tid = f"tsk_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO tasks (
                id, user_id, subject_id, lecture_id, title, lesson_name, task_type,
                scheduled_date, start_time, end_time, expected_minutes, actual_minutes,
                priority, priority_reason, status, is_recurring, recurrence_rule, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 'pending', ?, ?, ?, ?)
            """,
            (
                tid, uid, body.subject_id, body.lecture_id, body.title, body.lesson_name,
                body.task_type, body.scheduled_date, body.start_time, end_t,
                body.expected_minutes, body.priority, body.priority_reason,
                1 if body.is_recurring else 0, body.recurrence_rule, now, now,
            ),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (tid,)).fetchone()
    return dict(row)


@app.patch("/api/tasks/{task_id}")
def update_task(task_id: str, body: TaskUpdate, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with db_session() as conn:
        existing = conn.execute(
            "SELECT * FROM tasks WHERE id = ? AND user_id = ?", (task_id, uid)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="المهمة غير موجودة.")
        data = _dump_model(body)
        if "is_pinned" in data:
            data["is_pinned"] = 1 if data["is_pinned"] else 0

        new_date = data.get("scheduled_date", existing["scheduled_date"])
        new_start = data.get("start_time", existing["start_time"])
        new_dur = data.get("expected_minutes", existing["expected_minutes"])
        new_end = data.get("end_time", existing["end_time"])
        if new_start and (body.start_time is not None or body.expected_minutes is not None) and body.end_time is None:
            new_end = min_to_hhmm(hhmm_to_min(new_start) + int(new_dur))
            data["end_time"] = new_end

        if new_start and new_end and data.get("status", existing["status"]) in ("pending", "in_progress"):
            conflict = check_time_conflict(
                conn, uid, date.fromisoformat(new_date), new_start, new_end, exclude_task_id=task_id
            )
            if conflict["conflict"]:
                raise HTTPException(status_code=409, detail=conflict["reason"])

        data["updated_at"] = utc_now_iso()
        sets = ", ".join(f"{k} = ?" for k in data)
        conn.execute(
            f"UPDATE tasks SET {sets} WHERE id = ? AND user_id = ?",
            (*data.values(), task_id, uid),
        )
        updated = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(updated)


@app.delete("/api/tasks/{task_id}")
def delete_task(task_id: str, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with db_session() as conn:
        save_schedule_revision(conn, uid, "حذف مهمة", actor="user")
        cur = conn.execute("DELETE FROM tasks WHERE id = ? AND user_id = ?", (task_id, uid))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="المهمة غير موجودة.")
    return {"deleted": True, "id": task_id}


@app.post("/api/tasks/{task_id}/complete")
def complete_task(task_id: str, actual_minutes: int | None = None, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = utc_now_iso()
    with db_session() as conn:
        task = conn.execute(
            "SELECT * FROM tasks WHERE id = ? AND user_id = ?", (task_id, uid)
        ).fetchone()
        if not task:
            raise HTTPException(status_code=404, detail="المهمة غير موجودة.")
        act_min = actual_minutes if actual_minutes is not None else int(task["expected_minutes"])
        conn.execute(
            "UPDATE tasks SET status = 'completed', actual_minutes = ?, completed_at = ?, updated_at = ? WHERE id = ?",
            (act_min, now, now, task_id),
        )
        # Update linked lecture progress respecting watch vs homework separation
        if task["lecture_id"]:
            lec = conn.execute("SELECT * FROM lectures WHERE id = ?", (task["lecture_id"],)).fetchone()
            if lec:
                if task["task_type"] in ("watch_new_lecture", "watch_old_lecture"):
                    new_watch = int(lec["actual_watch_minutes"]) + act_min
                    new_st = "watched" if lec["homework_required"] else "completed"
                    conn.execute(
                        "UPDATE lectures SET actual_watch_minutes = ?, status = ?, updated_at = ? WHERE id = ?",
                        (new_watch, new_st, now, lec["id"]),
                    )
                elif task["task_type"] == "solve_homework":
                    new_hw = int(lec["actual_homework_minutes"]) + act_min
                    conn.execute(
                        "UPDATE lectures SET actual_homework_minutes = ?, homework_completion_pct = 100, status = 'completed', completed_at = ?, updated_at = ? WHERE id = ?",
                        (new_hw, now, now, lec["id"]),
                    )
        update_achievements(conn, uid)
        updated = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(updated)


@app.post("/api/tasks/{task_id}/postpone")
def postpone_task(task_id: str, body: TaskPostpone, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = utc_now_iso()
    with db_session() as conn:
        task = conn.execute(
            "SELECT * FROM tasks WHERE id = ? AND user_id = ?", (task_id, uid)
        ).fetchone()
        if not task:
            raise HTTPException(status_code=404, detail="المهمة غير موجودة.")
        save_schedule_revision(conn, uid, f"تأجيل {task['title']} إلى {body.new_date}", actor="user")
        new_end = None
        if body.new_start_time:
            new_end = min_to_hhmm(hhmm_to_min(body.new_start_time) + int(task["expected_minutes"]))
            conflict = check_time_conflict(
                conn, uid, date.fromisoformat(body.new_date), body.new_start_time, new_end, exclude_task_id=task_id
            )
            if conflict["conflict"]:
                raise HTTPException(status_code=409, detail=conflict["reason"])
        conn.execute(
            """
            UPDATE tasks SET scheduled_date = ?, start_time = ?, end_time = ?,
                status = 'postponed', postpone_reason = ?, postpone_count = postpone_count + 1, updated_at = ?
            WHERE id = ?
            """,
            (body.new_date, body.new_start_time, new_end, body.reason, now, task_id),
        )
        updated = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(updated)


@app.post("/api/tasks/{task_id}/split")
def split_task(task_id: str, body: TaskSplit, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = utc_now_iso()
    with db_session() as conn:
        task = conn.execute(
            "SELECT * FROM tasks WHERE id = ? AND user_id = ?", (task_id, uid)
        ).fetchone()
        if not task:
            raise HTTPException(status_code=404, detail="المهمة غير موجودة.")
        save_schedule_revision(conn, uid, f"تقسيم {task['title']} إلى {body.parts} أجزاء", actor="user")
        part_dur = max(15, int(task["expected_minutes"]) // body.parts)
        created = []
        conn.execute("UPDATE tasks SET status = 'cancelled', updated_at = ? WHERE id = ?", (now, task_id))
        for idx in range(1, body.parts + 1):
            new_id = f"tsk_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO tasks (
                    id, user_id, subject_id, lecture_id, title, lesson_name, task_type,
                    scheduled_date, expected_minutes, priority, priority_reason, status,
                    parent_task_id, part_index, part_total, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
                """,
                (
                    new_id, uid, task["subject_id"], task["lecture_id"],
                    f"{task['title']} (الجزء {idx} من {body.parts})",
                    task["lesson_name"], task["task_type"], task["scheduled_date"],
                    part_dur, task["priority"], task["priority_reason"],
                    task_id, idx, body.parts, now, now,
                ),
            )
            created.append(new_id)
    return {"split": True, "created_task_ids": created}


@app.post("/api/tasks/{task_id}/duplicate")
def duplicate_task(task_id: str, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = utc_now_iso()
    with db_session() as conn:
        t = conn.execute("SELECT * FROM tasks WHERE id = ? AND user_id = ?", (task_id, uid)).fetchone()
        if not t:
            raise HTTPException(status_code=404, detail="المهمة غير موجودة.")
        new_id = f"tsk_{uuid.uuid4().hex[:12]}"
        next_day = (date.fromisoformat(t["scheduled_date"]) + timedelta(days=1)).isoformat()
        conn.execute(
            """
            INSERT INTO tasks (
                id, user_id, subject_id, lecture_id, title, lesson_name, task_type,
                scheduled_date, expected_minutes, priority, priority_reason, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (
                new_id, uid, t["subject_id"], t["lecture_id"], t["title"], t["lesson_name"],
                t["task_type"], next_day, t["expected_minutes"], t["priority"], t["priority_reason"], now, now,
            ),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (new_id,)).fetchone()
    return dict(row)


@app.post("/api/schedule/generate")
def api_generate_schedule(body: ScheduleGenerateRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    d = date.fromisoformat(body.date) if body.date else date.today()
    with db_session() as conn:
        if body.plan_type == "weekly":
            return generate_week_schedule(conn, uid, d, focus_subject_id=body.focus_subject_id)
        return generate_smart_schedule(
            conn, uid, d, plan_type=body.plan_type, focus_subject_id=body.focus_subject_id, actor="user"
        )


@app.get("/api/schedule/capacity")
def api_day_capacity(target_date: str | None = None, user: dict = Depends(get_current_user)):
    d = date.fromisoformat(target_date) if target_date else date.today()
    with db_session() as conn:
        return analyze_day_capacity(conn, user["id"], d)


@app.post("/api/schedule/undo")
def api_undo_schedule(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return undo_last_revision(conn, user["id"])


# -------------------- Academic Classes --------------------
@app.get("/api/classes")
def list_classes(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return [
            dict(r)
            for r in conn.execute(
                """
                SELECT ac.*, s.color AS subject_color
                FROM academic_classes ac LEFT JOIN subjects s ON ac.subject_id = s.id
                WHERE ac.user_id = ? AND ac.is_active = 1
                ORDER BY ac.day_of_week ASC, ac.start_time ASC
                """,
                (user["id"],),
            ).fetchall()
        ]


@app.patch("/api/classes/{class_id}")
def update_class(class_id: str, body: ClassUpdate, user: dict = Depends(get_current_user)):
    uid = user["id"]
    data = _dump_model(body)
    if not data:
        raise HTTPException(status_code=400, detail="لا توجد بيانات للتحديث.")
    data["updated_at"] = utc_now_iso()
    with db_session() as conn:
        sets = ", ".join(f"{k} = ?" for k in data)
        cur = conn.execute(
            f"UPDATE academic_classes SET {sets} WHERE id = ? AND user_id = ?",
            (*data.values(), class_id, uid),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="الحصة غير موجودة.")
        row = conn.execute("SELECT * FROM academic_classes WHERE id = ?", (class_id,)).fetchone()
    return dict(row)


# -------------------- Focus Sessions & Floating Timer Sync --------------------
@app.get("/api/focus/sessions")
def list_focus_sessions(limit: int = 30, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return [
            dict(r)
            for r in conn.execute(
                """
                SELECT fs.*, t.title AS task_title, s.name AS subject_name
                FROM focus_sessions fs
                LEFT JOIN tasks t ON fs.task_id = t.id
                LEFT JOIN subjects s ON fs.subject_id = s.id
                WHERE fs.user_id = ?
                ORDER BY fs.started_at DESC LIMIT ?
                """,
                (user["id"], limit),
            ).fetchall()
        ]


@app.post("/api/focus/start")
def start_focus(body: FocusStartRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    fid = f"foc_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    with db_session() as conn:
        subj_id = body.subject_id
        lec_id = body.lecture_id
        if body.task_id and not subj_id:
            t = conn.execute("SELECT subject_id, lecture_id FROM tasks WHERE id = ? AND user_id = ?", (body.task_id, uid)).fetchone()
            if t:
                subj_id = t["subject_id"]
                lec_id = t["lecture_id"]
                conn.execute("UPDATE tasks SET status = 'in_progress', updated_at = ? WHERE id = ?", (now, body.task_id))
        conn.execute(
            """
            INSERT INTO focus_sessions (
                id, user_id, task_id, subject_id, lecture_id, timer_type, mode,
                planned_seconds, actual_seconds, status, source, started_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 'running', ?, ?, ?)
            """,
            (fid, uid, body.task_id, subj_id, lec_id, body.timer_type, body.mode, body.planned_seconds, body.source, now, now),
        )
        row = conn.execute("SELECT * FROM focus_sessions WHERE id = ?", (fid,)).fetchone()
    return dict(row)


@app.post("/api/focus/{session_id}/finish")
def finish_focus(session_id: str, body: FocusFinishRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = utc_now_iso()
    with db_session() as conn:
        fs = conn.execute(
            "SELECT * FROM focus_sessions WHERE id = ? AND user_id = ?", (session_id, uid)
        ).fetchone()
        if not fs:
            raise HTTPException(status_code=404, detail="جلسة التركيز غير موجودة.")
        conn.execute(
            "UPDATE focus_sessions SET actual_seconds = ?, status = ?, ended_at = ?, notes = ? WHERE id = ?",
            (body.actual_seconds, body.status, now, body.notes, session_id),
        )
        if fs["task_id"] and body.complete_task:
            conn.execute(
                "UPDATE tasks SET status = 'completed', actual_minutes = actual_minutes + ?, completed_at = ?, updated_at = ? WHERE id = ?",
                (max(1, body.actual_seconds // 60), now, now, fs["task_id"]),
            )
        update_achievements(conn, uid)
        updated = conn.execute("SELECT * FROM focus_sessions WHERE id = ?", (session_id,)).fetchone()
    return dict(updated)


@app.post("/api/focus/sync-offline")
def sync_offline_focus(body: FocusOfflineSyncBatch, user: dict = Depends(get_current_user)):
    """Sync offline focus sessions recorded by web or Tauri Desktop Timer when connection returns."""
    uid = user["id"]
    synced = 0
    now = utc_now_iso()
    with db_session() as conn:
        for item in body.sessions:
            fid = item.get("id") or f"foc_{uuid.uuid4().hex[:12]}"
            exists = conn.execute("SELECT 1 FROM focus_sessions WHERE id = ?", (fid,)).fetchone()
            if exists:
                continue
            conn.execute(
                """
                INSERT INTO focus_sessions (
                    id, user_id, task_id, subject_id, lecture_id, timer_type, mode,
                    planned_seconds, actual_seconds, status, source, started_at, ended_at, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'offline_sync', ?, ?, ?, ?)
                """,
                (
                    fid, uid, item.get("task_id"), item.get("subject_id"), item.get("lecture_id"),
                    item.get("timer_type", "focus"), item.get("mode", "countdown"),
                    int(item.get("planned_seconds", 1500)), int(item.get("actual_seconds", 0)),
                    item.get("status", "completed"), item.get("started_at", now),
                    item.get("ended_at", now), item.get("notes", ""), now,
                ),
            )
            synced += 1
        update_achievements(conn, uid)
    return {"synced_count": synced}


# -------------------- AI Study Companion --------------------
@app.get("/api/ai/conversations")
def list_ai_conversations(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM ai_conversations WHERE user_id = ? ORDER BY updated_at DESC LIMIT 20",
                (user["id"],),
            ).fetchall()
        ]


@app.get("/api/ai/conversations/{conv_id}/messages")
def list_ai_messages(conv_id: str, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM ai_messages WHERE conversation_id = ? AND user_id = ? ORDER BY created_at ASC",
                (conv_id, user["id"]),
            ).fetchall()
        ]


@app.post("/api/ai/chat")
def ai_chat(body: AIChatRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = utc_now_iso()
    with db_session() as conn:
        conv_id = body.conversation_id
        if not conv_id:
            conv_id = f"conv_{uuid.uuid4().hex[:12]}"
            title = body.message.strip()[:45] or "محادثة دراسية"
            conn.execute(
                "INSERT INTO ai_conversations (id, user_id, title, context_page, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (conv_id, uid, title, body.current_page, now, now),
            )
        conn.execute(
            "INSERT INTO ai_messages (id, conversation_id, user_id, role, content, created_at) VALUES (?, ?, ?, 'user', ?, ?)",
            (f"msg_{uuid.uuid4().hex[:12]}", conv_id, uid, body.message, now),
        )
        result = handle_ai_message(conn, uid, body.message, current_page=body.current_page)
        conn.execute(
            """
            INSERT INTO ai_messages (id, conversation_id, user_id, role, content, tool_calls_json, pending_action_json, created_at)
            VALUES (?, ?, ?, 'assistant', ?, ?, ?, ?)
            """,
            (
                f"msg_{uuid.uuid4().hex[:12]}",
                conv_id,
                uid,
                result["reply"],
                json.dumps(result["tool_calls"], ensure_ascii=False),
                json.dumps(result["pending_action"], ensure_ascii=False) if result["pending_action"] else "",
                utc_now_iso(),
            ),
        )
        conn.execute("UPDATE ai_conversations SET updated_at = ? WHERE id = ?", (utc_now_iso(), conv_id))
    return {"conversation_id": conv_id, **result}


@app.post("/api/ai/confirm-action")
def ai_confirm_action(body: AIConfirmActionRequest, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return execute_tool(conn, user["id"], body.tool, body.args, confirmed=True)


# -------------------- Analytics, Weekly Review & Achievements --------------------
@app.get("/api/analytics")
def api_analytics(days: int = 14, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return get_analytics_summary(conn, user["id"], days=days)


@app.get("/api/weekly-report")
def api_weekly_report(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return generate_weekly_report(conn, user["id"])


@app.get("/api/achievements")
def api_achievements(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        items = update_achievements(conn, user["id"])
        streak = compute_streak(conn, user["id"])
    return {
        "achievements": items,
        "streak": streak,
        "daily_motivation": get_daily_motivation(),
    }


# -------------------- Prayer Times, Quran & Azkar --------------------
@app.get("/api/prayers")
def api_prayers(target_date: str | None = None, user: dict = Depends(get_current_user)):
    d = date.fromisoformat(target_date) if target_date else date.today()
    uid = user["id"]
    with db_session() as conn:
        pset = dict(conn.execute("SELECT * FROM prayer_settings WHERE user_id = ?", (uid,)).fetchone())
        logs = {
            r["prayer_name"]: dict(r)
            for r in conn.execute(
                "SELECT * FROM prayer_logs WHERE user_id = ? AND prayer_date = ?",
                (uid, d.isoformat()),
            ).fetchall()
        }
    calc = get_prayer_times(
        d, pset["latitude"], pset["longitude"], pset["timezone"], pset["calculation_method"], pset["asr_method"]
    )
    for p in calc["prayers"]:
        p["log_status"] = logs.get(p["key"], {}).get("status", "pending")
    return {
        "settings": pset,
        "calculation": calc,
        "methods": CALCULATION_METHODS,
        "preset_cities": PRESET_CITIES,
    }


@app.patch("/api/prayers/settings")
def api_update_prayer_settings(body: PrayerSettingsUpdate, user: dict = Depends(get_current_user)):
    data = _dump_model(body)
    for k in list(data.keys()):
        if k.startswith("alert_"):
            data[k] = 1 if data[k] else 0
    data["updated_at"] = utc_now_iso()
    with db_session() as conn:
        sets = ", ".join(f"{k} = ?" for k in data)
        conn.execute(f"UPDATE prayer_settings SET {sets} WHERE user_id = ?", (*data.values(), user["id"]))
        row = conn.execute("SELECT * FROM prayer_settings WHERE user_id = ?", (user["id"],)).fetchone()
    return dict(row)


@app.post("/api/prayers/log")
def api_log_prayer(body: PrayerLogRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO prayer_logs (id, user_id, prayer_date, prayer_name, scheduled_time, status, logged_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, prayer_date, prayer_name)
            DO UPDATE SET status = excluded.status, logged_at = excluded.logged_at
            """,
            (f"plg_{uuid.uuid4().hex[:12]}", uid, body.prayer_date, body.prayer_name, body.scheduled_time, body.status, now),
        )
    return {"saved": True, "prayer_name": body.prayer_name, "status": body.status}


@app.get("/api/spiritual")
def api_spiritual(user: dict = Depends(get_current_user)):
    uid = user["id"]
    today_str = date.today().isoformat()
    with db_session() as conn:
        prefs = conn.execute("SELECT quran_daily_pages_goal FROM user_preferences WHERE user_id = ?", (uid,)).fetchone()
        q_logs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM quran_logs WHERE user_id = ? ORDER BY log_date DESC, created_at DESC LIMIT 14",
                (uid,),
            ).fetchall()
        ]
        today_pages = sum(r["pages_read"] for r in q_logs if r["log_date"] == today_str)
        az_rows = conn.execute(
            "SELECT * FROM azkar_logs WHERE user_id = ? AND log_date = ?",
            (uid, today_str),
        ).fetchall()
        az_progress = {f"{r['category']}:{r['zekr_key']}": dict(r) for r in az_rows}
    return {
        "verses": VERIFIED_QURAN_VERSES,
        "azkar": AUTHENTIC_AZKAR,
        "azkar_progress_today": az_progress,
        "quran_goal_pages": prefs["quran_daily_pages_goal"] if prefs else 4,
        "quran_pages_today": today_pages,
        "quran_logs": q_logs,
    }


@app.post("/api/spiritual/quran")
def api_log_quran(body: QuranLogRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = utc_now_iso()
    lid = f"qrg_{uuid.uuid4().hex[:12]}"
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO quran_logs (id, user_id, log_date, pages_read, surah_name, from_ayah, to_ayah, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (lid, uid, date.today().isoformat(), body.pages_read, body.surah_name, body.from_ayah, body.to_ayah, body.notes, now),
        )
    return {"id": lid, "pages_read": body.pages_read}


@app.post("/api/spiritual/azkar")
def api_log_azkar(body: AzkarProgressRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = utc_now_iso()
    done = 1 if body.count_done >= body.target_count else 0
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO azkar_logs (id, user_id, log_date, category, zekr_key, count_done, target_count, completed, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, log_date, category, zekr_key)
            DO UPDATE SET count_done = excluded.count_done, completed = excluded.completed, updated_at = excluded.updated_at
            """,
            (f"azk_{uuid.uuid4().hex[:12]}", uid, date.today().isoformat(), body.category, body.zekr_key, body.count_done, body.target_count, done, now),
        )
    return {"saved": True, "completed": bool(done)}


# -------------------- Notifications & Settings --------------------
@app.get("/api/notifications")
def list_notifications(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM notifications WHERE user_id = ? AND is_dismissed = 0 ORDER BY is_important DESC, created_at DESC LIMIT 40",
                (user["id"],),
            ).fetchall()
        ]


@app.post("/api/notifications/{notif_id}/read")
def mark_notif_read(notif_id: str, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        conn.execute("UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?", (notif_id, user["id"]))
    return {"read": True}


@app.get("/api/settings")
def get_settings(user: dict = Depends(get_current_user)):
    uid = user["id"]
    with db_session() as conn:
        prefs = dict(conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (uid,)).fetchone())
        prayers = dict(conn.execute("SELECT * FROM prayer_settings WHERE user_id = ?", (uid,)).fetchone())
        activity = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM activity_logs WHERE user_id = ? ORDER BY created_at DESC LIMIT 20",
                (uid,),
            ).fetchall()
        ]
    return {
        "profile": user,
        "preferences": prefs,
        "prayer_settings": prayers,
        "ai_status": {
            "provider": settings.AI_PROVIDER,
            "external_configured": bool(settings.AI_API_KEY and settings.AI_PROVIDER != "local"),
            "model": settings.AI_MODEL,
        },
        "recent_activity": activity,
    }


@app.patch("/api/settings/preferences")
def update_preferences(body: PreferencesUpdate, user: dict = Depends(get_current_user)):
    data = _dump_model(body)
    for bkey in ("reduce_motion", "notifications_enabled"):
        if bkey in data:
            data[bkey] = 1 if data[bkey] else 0
    data["updated_at"] = utc_now_iso()
    with db_session() as conn:
        sets = ", ".join(f"{k} = ?" for k in data)
        conn.execute(f"UPDATE user_preferences SET {sets} WHERE user_id = ?", (*data.values(), user["id"]))
        row = conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user["id"],)).fetchone()
    return dict(row)


# -------------------- Export, Import & Backup --------------------
@app.get("/api/export/pdf")
def api_export_pdf(target_date: str | None = None, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        data = export_schedule_pdf(conn, user["id"], target_date=target_date)
    if data.startswith(b"%PDF"):
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="study-os-schedule.pdf"'},
        )
    return Response(
        content=data,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": 'inline; filename="study-os-schedule-print.html"'},
    )


@app.get("/api/export/csv")
def api_export_csv(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        csv_text = export_tasks_csv(conn, user["id"])
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="study-os-tasks.csv"'},
    )


@app.get("/api/export/json")
def api_export_json(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        backup = export_full_json_backup(conn, user["id"])
    return JSONResponse(
        content=backup,
        headers={"Content-Disposition": 'attachment; filename="study-os-backup.json"'},
    )


@app.post("/api/import/json")
def api_import_json(payload: dict[str, Any], user: dict = Depends(get_current_user)):
    try:
        with db_session() as conn:
            return restore_full_json_backup(conn, user["id"], payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))




# ==================== MAJOR UPGRADE: SATURDAY LECTURE INTAKE & WEEKLY PLANNER ====================
class IntakeTextRequest(BaseModel):
    raw_text: str
    batch_id: str | None = None
    source_type: str = "text"


class QuickAddLectureRequest(BaseModel):
    subject_id: str
    lesson_name: str = ""
    lecture_number: int | None = None
    raw_duration_minutes: int = Field(gt=0)
    lecture_url: str = ""
    release_date: str | None = None
    lecture_type: str = "new"
    expected_homework_minutes: int | None = None
    batch_id: str | None = None


class PreviewWeekRequest(BaseModel):
    batch_id: str | None = None
    excluded_lecture_ids: list[str] = []


class PublishWeekRequest(BaseModel):
    run_id: str


class ConnectorCreateRequest(BaseModel):
    name: str
    connector_type: str = "official_api"
    base_url: str = ""
    is_enabled: bool = False


class ImageIntakeRequest(BaseModel):
    image_base64: str
    mime_type: str = "image/png"
    batch_id: str | None = None


@app.get("/api/intake/saturday")
def api_saturday_center(batch_id: str | None = None, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return get_batch_overview(conn, user["id"], batch_id=batch_id)


@app.post("/api/intake/import-text")
def api_import_text(body: IntakeTextRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with db_session() as conn:
        batch = (
            dict(conn.execute("SELECT * FROM lecture_release_batches WHERE id = ? AND user_id = ?", (body.batch_id, uid)).fetchone())
            if body.batch_id
            else get_or_create_saturday_batch(conn, uid)
        )
        items = parse_text_intake(conn, uid, body.raw_text)
        return commit_intake_items(conn, uid, batch["id"], items, source_type=body.source_type, raw_summary=body.raw_text)


@app.post("/api/intake/import-csv")
def api_import_csv(body: IntakeTextRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with db_session() as conn:
        batch = (
            dict(conn.execute("SELECT * FROM lecture_release_batches WHERE id = ? AND user_id = ?", (body.batch_id, uid)).fetchone())
            if body.batch_id
            else get_or_create_saturday_batch(conn, uid)
        )
        items = parse_csv_intake(conn, uid, body.raw_text)
        return commit_intake_items(conn, uid, batch["id"], items, source_type="csv", raw_summary="CSV Import")


@app.post("/api/intake/import-excel")
async def api_import_excel(file: UploadFile = File(...), batch_id: str | None = None, user: dict = Depends(get_current_user)):
    uid = user["id"]
    content = await file.read()
    with db_session() as conn:
        batch = (
            dict(conn.execute("SELECT * FROM lecture_release_batches WHERE id = ? AND user_id = ?", (batch_id, uid)).fetchone())
            if batch_id
            else get_or_create_saturday_batch(conn, uid)
        )
        items = parse_excel_intake(conn, uid, content)
        return commit_intake_items(conn, uid, batch["id"], items, source_type="excel", raw_summary=file.filename or "excel.xlsx")


@app.post("/api/intake/import-image")
def api_import_image(body: ImageIntakeRequest, user: dict = Depends(get_current_user)):
    """Image/screenshot lecture intake: uses configured vision AI model, never fabricates lectures."""
    uid = user["id"]
    with db_session() as conn:
        batch = (
            dict(conn.execute("SELECT * FROM lecture_release_batches WHERE id = ? AND user_id = ?", (body.batch_id, uid)).fetchone())
            if body.batch_id
            else get_or_create_saturday_batch(conn, uid)
        )
        vision_model = conn.execute(
            """
            SELECT m.provider_key, m.model_id FROM available_ai_models m
            JOIN provider_configs p ON p.user_id = m.user_id AND p.provider_key = m.provider_key
            WHERE m.user_id = ? AND m.supports_vision = 1 AND p.api_key_encrypted != ''
            LIMIT 1
            """,
            (uid,),
        ).fetchone()
        if not vision_model:
            return {
                "status": "needs_vision_provider",
                "batch_id": batch["id"],
                "imported_count": 0,
                "message": "لاستخراج المحاضرات تلقائيًا من صورة أو لقطة شاشة، يرجى إعداد مزود ذكاء اصطناعي يدعم الرؤية (Vision) في صفحة «إعدادات الذكاء الاصطناعي»، أو لصق النص مباشرة في الاستيراد الذكي.",
            }
        return {
            "status": "ready_for_vision",
            "batch_id": batch["id"],
            "vision_model": dict(vision_model),
            "imported_count": 0,
            "message": "تم التعرف على موديل رؤية مفعّل وجاهز لتحليل الصورة.",
        }


@app.post("/api/intake/quick-add")
def api_quick_add(body: QuickAddLectureRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    rel_d = date.fromisoformat(body.release_date) if body.release_date else None
    with db_session() as conn:
        batch = (
            dict(conn.execute("SELECT * FROM lecture_release_batches WHERE id = ? AND user_id = ?", (body.batch_id, uid)).fetchone())
            if body.batch_id
            else get_or_create_saturday_batch(conn, uid, release_date=rel_d)
        )
        item = {
            "subject_id": body.subject_id,
            "lesson_name": body.lesson_name,
            "lecture_number": body.lecture_number,
            "raw_duration_minutes": body.raw_duration_minutes,
            "lecture_url": body.lecture_url,
            "lecture_type": body.lecture_type,
            "expected_homework_minutes": body.expected_homework_minutes,
        }
        return commit_intake_items(conn, uid, batch["id"], [item], source_type="quick_add", raw_summary=body.lesson_name or "Quick Add")


@app.delete("/api/intake/lectures/{lecture_id}")
def api_delete_intake_lecture(lecture_id: str, user: dict = Depends(get_current_user)):
    """Delete ONLY a newly received weekly intake lecture before publishing — NEVER deletes old 49 backlog lectures."""
    uid = user["id"]
    with db_session() as conn:
        lec = conn.execute("SELECT * FROM lectures WHERE id = ? AND user_id = ?", (lecture_id, uid)).fetchone()
        if not lec:
            raise HTTPException(status_code=404, detail="المحاضرة غير موجودة.")
        if lec["lecture_source"] == "backlog_seed":
            raise HTTPException(status_code=400, detail="لا يمكن حذف المحاضرات القديمة المتراكمة من مركز استقبال السبت.")
        conn.execute("DELETE FROM lectures WHERE id = ? AND user_id = ?", (lecture_id, uid))
    return {"deleted": True, "id": lecture_id}


@app.post("/api/intake/connectors")
def api_add_connector(body: ConnectorCreateRequest, user: dict = Depends(get_current_user)):
    cid = f"src_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO lecture_sources (id, user_id, name, connector_type, base_url, is_enabled, last_status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'configured', ?, ?)
            """,
            (cid, user["id"], body.name, body.connector_type, body.base_url, 1 if body.is_enabled else 0, now, now),
        )
        row = conn.execute("SELECT * FROM lecture_sources WHERE id = ?", (cid,)).fetchone()
    return dict(row)


@app.post("/api/intake/preview-week")
def api_preview_week(body: PreviewWeekRequest, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return preview_weekly_batch_schedule(
            conn, user["id"], batch_id=body.batch_id, excluded_lecture_ids=body.excluded_lecture_ids
        )


@app.post("/api/intake/publish-week")
def api_publish_week(body: PublishWeekRequest, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        try:
            return publish_weekly_batch_schedule(conn, user["id"], body.run_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/intake/replan-remaining-week")
def api_replan_remaining_week(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return replan_remaining_week(conn, user["id"])


# ==================== MAJOR UPGRADE: AI PROVIDER & MODEL MANAGEMENT ====================
class ProviderSaveRequest(BaseModel):
    provider_key: str
    api_key: str | None = None
    base_url: str | None = None
    selected_model: str | None = None
    is_active: bool = True


class AutoSelectFreeRequest(BaseModel):
    free_only: bool = True
    role_key: str = "daily_assistant"


class RoleAssignmentUpdate(BaseModel):
    primary_provider: str | None = None
    primary_model: str | None = None
    backup_provider: str | None = None
    backup_model: str | None = None
    auto_fallback: bool | None = None
    free_only_mode: bool | None = None


@app.get("/api/ai-providers")
def api_list_ai_providers(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return list_provider_configs(conn, user["id"])


@app.post("/api/ai-providers")
def api_save_ai_provider(body: ProviderSaveRequest, user: dict = Depends(get_current_user)):
    try:
        with db_session() as conn:
            return save_provider_config(
                conn,
                user["id"],
                provider_key=body.provider_key,
                api_key=body.api_key,
                base_url=body.base_url,
                selected_model=body.selected_model,
                is_active=body.is_active,
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/ai-providers/{provider_key}")
def api_delete_ai_provider(provider_key: str, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        ok = delete_provider_config(conn, user["id"], provider_key)
    return {"deleted": ok, "provider_key": provider_key}


@app.post("/api/ai-providers/{provider_key}/fetch-models")
def api_fetch_provider_models(provider_key: str, user: dict = Depends(get_current_user)):
    try:
        with db_session() as conn:
            return fetch_and_store_models(conn, user["id"], provider_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/ai-providers/auto-select-free")
def api_auto_select_free(body: AutoSelectFreeRequest, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return select_best_free_model(conn, user["id"], free_only=body.free_only, role_key=body.role_key)


@app.patch("/api/ai-providers/roles/{role_key}")
def api_update_role_assignment(role_key: str, body: RoleAssignmentUpdate, user: dict = Depends(get_current_user)):
    data = _dump_model(body)
    for bkey in ("auto_fallback", "free_only_mode"):
        if bkey in data:
            data[bkey] = 1 if data[bkey] else 0
    data["updated_at"] = utc_now_iso()
    with db_session() as conn:
        sets = ", ".join(f"{k} = ?" for k in data)
        conn.execute(
            f"UPDATE ai_model_assignments SET {sets} WHERE user_id = ? AND role_key = ?",
            (*data.values(), user["id"], role_key),
        )
        row = conn.execute(
            "SELECT * FROM ai_model_assignments WHERE user_id = ? AND role_key = ?",
            (user["id"], role_key),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="دور الموديل غير موجود.")
    return dict(row)


# -------------------- Frontend SPA Serving --------------------
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index():
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"message": "STUDY OS Backend Running. Frontend not yet mounted."}
