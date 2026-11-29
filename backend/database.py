"""STUDY OS — SQLite Database Engine, Schema & Migrations (23 Normalized Tables)."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from backend.config import settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- 1. profiles (user accounts & academic profile)
CREATE TABLE IF NOT EXISTS profiles (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    grade TEXT NOT NULL DEFAULT 'الصف الثالث الثانوي',
    education_system TEXT NOT NULL DEFAULT 'الثانوية العامة المصرية',
    track TEXT NOT NULL DEFAULT 'علمي رياضة',
    timezone TEXT NOT NULL DEFAULT 'Asia/Kuwait',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 2. subjects
CREATE TABLE IF NOT EXISTS subjects (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'general',
    is_math INTEGER NOT NULL DEFAULT 0,
    is_daily_habit INTEGER NOT NULL DEFAULT 0,
    daily_habit_minutes INTEGER NOT NULL DEFAULT 0,
    color TEXT NOT NULL DEFAULT '#3B6E8C',
    priority_weight INTEGER NOT NULL DEFAULT 5 CHECK (priority_weight BETWEEN 1 AND 10),
    default_old_speed REAL NOT NULL DEFAULT 2.0,
    default_new_speed REAL NOT NULL DEFAULT 1.5,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_subjects_user ON subjects(user_id);

-- 3. lectures (individual recorded lectures with full Arabic names)
CREATE TABLE IF NOT EXISTS lectures (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    subject_id TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    lecture_number INTEGER NOT NULL,
    full_title TEXT NOT NULL,
    lesson_name TEXT NOT NULL DEFAULT '',
    lecture_type TEXT NOT NULL CHECK (lecture_type IN ('old', 'new')),
    raw_duration_minutes INTEGER NOT NULL DEFAULT 180 CHECK (raw_duration_minutes > 0),
    watch_speed REAL NOT NULL DEFAULT 2.0 CHECK (watch_speed > 0),
    expected_watch_minutes INTEGER NOT NULL DEFAULT 90,
    actual_watch_minutes INTEGER NOT NULL DEFAULT 0,
    homework_required INTEGER NOT NULL DEFAULT 1,
    homework_mode TEXT NOT NULL DEFAULT 'half' CHECK (homework_mode IN ('none', 'half', 'full')),
    expected_homework_minutes INTEGER NOT NULL DEFAULT 60,
    actual_homework_minutes INTEGER NOT NULL DEFAULT 0,
    homework_completion_pct INTEGER NOT NULL DEFAULT 0 CHECK (homework_completion_pct BETWEEN 0 AND 100),
    problems_solved INTEGER NOT NULL DEFAULT 0,
    review_problems TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'not_started' CHECK (
        status IN ('not_started', 'watching', 'watched', 'solving_homework', 'completed', 'needs_review')
    ),
    added_date TEXT NOT NULL,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lectures_user_subject ON lectures(user_id, subject_id);
CREATE INDEX IF NOT EXISTS idx_lectures_status ON lectures(user_id, status);

-- 4. lecture_sessions (granular watch / solve logs per lecture)
CREATE TABLE IF NOT EXISTS lecture_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    lecture_id TEXT NOT NULL REFERENCES lectures(id) ON DELETE CASCADE,
    phase TEXT NOT NULL CHECK (phase IN ('watch', 'homework', 'review')),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes >= 0),
    problems_count INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lecture_sessions_lecture ON lecture_sessions(lecture_id);

-- 5. assignments (standalone or lecture-linked homework & problem sets)
CREATE TABLE IF NOT EXISTS assignments (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    subject_id TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    lecture_id TEXT REFERENCES lectures(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'full' CHECK (mode IN ('half', 'full', 'exam')),
    expected_minutes INTEGER NOT NULL DEFAULT 60,
    actual_minutes INTEGER NOT NULL DEFAULT 0,
    completion_pct INTEGER NOT NULL DEFAULT 0 CHECK (completion_pct BETWEEN 0 AND 100),
    problems_total INTEGER NOT NULL DEFAULT 0,
    problems_solved INTEGER NOT NULL DEFAULT 0,
    due_date TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'in_progress', 'completed', 'overdue')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assignments_user ON assignments(user_id, status);

-- 6. schedules (daily/weekly/rescue/review schedule headers)
CREATE TABLE IF NOT EXISTS schedules (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    schedule_date TEXT NOT NULL,
    plan_type TEXT NOT NULL DEFAULT 'daily' CHECK (
        plan_type IN ('daily', 'weekly', 'monthly', 'rescue', 'catchup', 'exam_review')
    ),
    available_minutes INTEGER NOT NULL DEFAULT 0,
    planned_minutes INTEGER NOT NULL DEFAULT 0,
    deficit_minutes INTEGER NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_schedules_user_date ON schedules(user_id, schedule_date);

-- 7. tasks (scheduled & unscheduled actionable tasks)
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    schedule_id TEXT REFERENCES schedules(id) ON DELETE SET NULL,
    subject_id TEXT REFERENCES subjects(id) ON DELETE SET NULL,
    lecture_id TEXT REFERENCES lectures(id) ON DELETE SET NULL,
    assignment_id TEXT REFERENCES assignments(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    lesson_name TEXT NOT NULL DEFAULT '',
    task_type TEXT NOT NULL CHECK (
        task_type IN (
            'watch_new_lecture', 'watch_old_lecture', 'solve_homework',
            'review', 'solve_exam', 'study_class', 'problem_practice',
            'daily_french', 'quran', 'azkar', 'prayer', 'break', 'meal'
        )
    ),
    scheduled_date TEXT NOT NULL,
    start_time TEXT,
    end_time TEXT,
    expected_minutes INTEGER NOT NULL DEFAULT 45 CHECK (expected_minutes > 0),
    actual_minutes INTEGER NOT NULL DEFAULT 0,
    priority INTEGER NOT NULL DEFAULT 3 CHECK (priority BETWEEN 1 AND 5),
    priority_reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'in_progress', 'completed', 'postponed', 'overdue', 'cancelled')
    ),
    postpone_reason TEXT NOT NULL DEFAULT '',
    postpone_count INTEGER NOT NULL DEFAULT 0,
    is_pinned INTEGER NOT NULL DEFAULT 0,
    is_recurring INTEGER NOT NULL DEFAULT 0,
    recurrence_rule TEXT NOT NULL DEFAULT '',
    parent_task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    part_index INTEGER NOT NULL DEFAULT 0,
    part_total INTEGER NOT NULL DEFAULT 0,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_user_date ON tasks(user_id, scheduled_date);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(user_id, status);

-- 8. recurring_events (habits, meals, breaks, daily French, sleep buffer)
CREATE TABLE IF NOT EXISTS recurring_events (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    event_type TEXT NOT NULL,
    days_of_week TEXT NOT NULL DEFAULT '0,1,2,3,4,5,6',
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL DEFAULT 30,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 9. academic_classes (fixed weekly classes — NEVER overlap with tasks)
CREATE TABLE IF NOT EXISTS academic_classes (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    subject_id TEXT REFERENCES subjects(id) ON DELETE SET NULL,
    subject_name TEXT NOT NULL,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
    -- 0=Monday, 1=Tuesday, 2=Wednesday, 3=Thursday, 4=Friday, 5=Saturday, 6=Sunday (Python weekday)
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_academic_classes_user_day ON academic_classes(user_id, day_of_week);

-- 10. focus_sessions (actual recorded focus & timer sessions, web + Tauri desktop)
CREATE TABLE IF NOT EXISTS focus_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    subject_id TEXT REFERENCES subjects(id) ON DELETE SET NULL,
    lecture_id TEXT REFERENCES lectures(id) ON DELETE SET NULL,
    timer_type TEXT NOT NULL DEFAULT 'focus' CHECK (
        timer_type IN ('focus', 'break', 'lecture', 'homework', 'free')
    ),
    mode TEXT NOT NULL DEFAULT 'countdown' CHECK (mode IN ('pomodoro', 'custom', 'countdown', 'stopwatch')),
    planned_seconds INTEGER NOT NULL DEFAULT 1500,
    actual_seconds INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'paused', 'completed', 'interrupted')),
    source TEXT NOT NULL DEFAULT 'web' CHECK (source IN ('web', 'desktop_tauri', 'offline_sync')),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_focus_sessions_user ON focus_sessions(user_id, started_at);

-- 11. daily_goals
CREATE TABLE IF NOT EXISTS daily_goals (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    goal_date TEXT NOT NULL,
    target_study_minutes INTEGER NOT NULL DEFAULT 300,
    target_tasks_count INTEGER NOT NULL DEFAULT 5,
    actual_study_minutes INTEGER NOT NULL DEFAULT 0,
    completed_tasks_count INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, goal_date)
);

-- 12. weekly_goals
CREATE TABLE IF NOT EXISTS weekly_goals (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    week_start_date TEXT NOT NULL,
    target_study_hours REAL NOT NULL DEFAULT 30.0,
    target_lectures_count INTEGER NOT NULL DEFAULT 7,
    target_french_days INTEGER NOT NULL DEFAULT 6,
    focus_subject_id TEXT REFERENCES subjects(id) ON DELETE SET NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, week_start_date)
);

-- 13. achievements
CREATE TABLE IF NOT EXISTS achievements (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    code TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'consistency',
    target_value INTEGER NOT NULL DEFAULT 1,
    current_value INTEGER NOT NULL DEFAULT 0,
    unlocked INTEGER NOT NULL DEFAULT 0,
    unlocked_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(user_id, code)
);

-- 14. user_preferences
CREATE TABLE IF NOT EXISTS user_preferences (
    user_id TEXT PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
    sleep_start TEXT NOT NULL DEFAULT '23:00',
    sleep_end TEXT NOT NULL DEFAULT '07:00',
    friday_study_start TEXT NOT NULL DEFAULT '07:00',
    friday_study_end TEXT NOT NULL DEFAULT '11:00',
    buffer_minutes_per_day INTEGER NOT NULL DEFAULT 45,
    break_between_sessions_minutes INTEGER NOT NULL DEFAULT 15,
    default_pomodoro_minutes INTEGER NOT NULL DEFAULT 25,
    default_math_session_minutes INTEGER NOT NULL DEFAULT 60,
    short_break_minutes INTEGER NOT NULL DEFAULT 5,
    long_break_minutes INTEGER NOT NULL DEFAULT 15,
    theme TEXT NOT NULL DEFAULT 'system' CHECK (theme IN ('light', 'dark', 'system')),
    reduce_motion INTEGER NOT NULL DEFAULT 0,
    quran_daily_pages_goal INTEGER NOT NULL DEFAULT 4,
    timer_opacity REAL NOT NULL DEFAULT 0.92,
    timer_x INTEGER NOT NULL DEFAULT 40,
    timer_y INTEGER NOT NULL DEFAULT 40,
    timer_width INTEGER NOT NULL DEFAULT 280,
    timer_height INTEGER NOT NULL DEFAULT 90,
    notifications_enabled INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

-- 15. prayer_settings
CREATE TABLE IF NOT EXISTS prayer_settings (
    user_id TEXT PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
    country TEXT NOT NULL DEFAULT 'Kuwait',
    city TEXT NOT NULL DEFAULT 'Kuwait City',
    latitude REAL NOT NULL DEFAULT 29.3759,
    longitude REAL NOT NULL DEFAULT 47.9774,
    timezone TEXT NOT NULL DEFAULT 'Asia/Kuwait',
    calculation_method TEXT NOT NULL DEFAULT 'Kuwait',
    asr_method TEXT NOT NULL DEFAULT 'Standard',
    pre_alert_minutes INTEGER NOT NULL DEFAULT 10,
    alert_fajr INTEGER NOT NULL DEFAULT 1,
    alert_dhuhr INTEGER NOT NULL DEFAULT 1,
    alert_asr INTEGER NOT NULL DEFAULT 1,
    alert_maghrib INTEGER NOT NULL DEFAULT 1,
    alert_isha INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

-- 16. prayer_logs
CREATE TABLE IF NOT EXISTS prayer_logs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    prayer_date TEXT NOT NULL,
    prayer_name TEXT NOT NULL CHECK (prayer_name IN ('Fajr', 'Dhuhr', 'Asr', 'Maghrib', 'Isha')),
    scheduled_time TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'completed', 'missed')),
    logged_at TEXT,
    UNIQUE(user_id, prayer_date, prayer_name)
);

-- 17. quran_logs
CREATE TABLE IF NOT EXISTS quran_logs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    log_date TEXT NOT NULL,
    pages_read INTEGER NOT NULL DEFAULT 0 CHECK (pages_read >= 0),
    surah_name TEXT NOT NULL DEFAULT '',
    from_ayah INTEGER NOT NULL DEFAULT 0,
    to_ayah INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quran_logs_user_date ON quran_logs(user_id, log_date);

-- 18. azkar_logs
CREATE TABLE IF NOT EXISTS azkar_logs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    log_date TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('morning', 'evening', 'sleep', 'after_prayer')),
    zekr_key TEXT NOT NULL,
    count_done INTEGER NOT NULL DEFAULT 0,
    target_count INTEGER NOT NULL DEFAULT 1,
    completed INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, log_date, category, zekr_key)
);

-- 19. notifications
CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    notif_type TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    scheduled_for TEXT NOT NULL,
    is_important INTEGER NOT NULL DEFAULT 0,
    is_read INTEGER NOT NULL DEFAULT 0,
    is_dismissed INTEGER NOT NULL DEFAULT 0,
    linked_task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    linked_route TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, is_read, scheduled_for);

-- 20. ai_conversations
CREATE TABLE IF NOT EXISTS ai_conversations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'محادثة جديدة',
    context_page TEXT NOT NULL DEFAULT 'today',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 21. ai_messages
CREATE TABLE IF NOT EXISTS ai_messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
    content TEXT NOT NULL,
    tool_calls_json TEXT NOT NULL DEFAULT '[]',
    pending_action_json TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_messages_conv ON ai_messages(conversation_id, created_at);

-- 22. activity_logs (audit log for AI and user mutations)
CREATE TABLE IF NOT EXISTS activity_logs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    actor TEXT NOT NULL DEFAULT 'user' CHECK (actor IN ('user', 'ai', 'scheduler', 'system')),
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activity_logs_user ON activity_logs(user_id, created_at);

-- 23. schedule_revisions (undo / snapshot stack for safe rollback)
CREATE TABLE IF NOT EXISTS schedule_revisions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'user',
    snapshot_json TEXT NOT NULL,
    is_reverted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_schedule_revisions_user ON schedule_revisions(user_id, created_at);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path or settings.DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
