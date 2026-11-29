"""STUDY OS — Real Student Profile, 8 Subjects, 49 Backlog Lectures & 13 Fixed Classes Seed."""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from pathlib import Path

from backend.auth import hash_password
from backend.database import db_session, utc_now_iso

DEFAULT_USER_EMAIL = "student@studyos.local"
DEFAULT_USER_PASSWORD = "studyos2026"

ARABIC_ORDINALS = {
    1: "الأولى",
    2: "الثانية",
    3: "الثالثة",
    4: "الرابعة",
    5: "الخامسة",
    6: "السادسة",
    7: "السابعة",
    8: "الثامنة",
    9: "التاسعة",
    10: "العاشرة",
    11: "الحادية عشرة",
    12: "الثانية عشرة",
    13: "الثالثة عشرة",
    14: "الرابعة عشرة",
    15: "الخامسة عشرة",
    16: "السادسة عشرة",
    17: "السابعة عشرة",
    18: "الثامنة عشرة",
    19: "التاسعة عشرة",
    20: "العشرون",
}


def arabic_lecture_ordinal(num: int) -> str:
    return ARABIC_ORDINALS.get(num, f"رقم {num}")


SUBJECTS_SPEC = [
    {
        "key": "solid_geometry",
        "name": "الرياضيات — الهندسة الفراغية",
        "lecture_prefix": "الهندسة الفراغية",
        "category": "math",
        "is_math": 1,
        "is_daily_habit": 0,
        "daily_habit_minutes": 0,
        "color": "#2E5A78",
        "priority_weight": 9,
        "backlog_count": 5,
        "old_raw_minutes": 180,
        "old_hw_minutes": 90,
        "sort_order": 1,
    },
    {
        "key": "calculus",
        "name": "الرياضيات — التفاضل",
        "lecture_prefix": "التفاضل",
        "category": "math",
        "is_math": 1,
        "is_daily_habit": 0,
        "daily_habit_minutes": 0,
        "color": "#3B6E8C",
        "priority_weight": 9,
        "backlog_count": 5,
        "old_raw_minutes": 180,
        "old_hw_minutes": 90,
        "sort_order": 2,
    },
    {
        "key": "statics",
        "name": "الرياضيات — الاستاتيكا",
        "lecture_prefix": "الاستاتيكا",
        "category": "math",
        "is_math": 1,
        "is_daily_habit": 0,
        "daily_habit_minutes": 0,
        "color": "#4A7C9B",
        "priority_weight": 9,
        "backlog_count": 5,
        "old_raw_minutes": 180,
        "old_hw_minutes": 90,
        "sort_order": 3,
    },
    {
        "key": "physics",
        "name": "الفيزياء",
        "lecture_prefix": "الفيزياء",
        "category": "science",
        "is_math": 0,
        "is_daily_habit": 0,
        "daily_habit_minutes": 0,
        "color": "#5C6B9C",
        "priority_weight": 8,
        "backlog_count": 2,
        "old_raw_minutes": 180,
        "old_hw_minutes": 50,
        "sort_order": 4,
    },
    {
        "key": "chemistry",
        "name": "الكيمياء",
        "lecture_prefix": "الكيمياء",
        "category": "science",
        "is_math": 0,
        "is_daily_habit": 0,
        "daily_habit_minutes": 0,
        "color": "#3D7A6E",
        "priority_weight": 8,
        "backlog_count": 5,
        "old_raw_minutes": 180,
        "old_hw_minutes": 50,
        "sort_order": 5,
    },
    {
        "key": "arabic",
        "name": "اللغة العربية",
        "lecture_prefix": "اللغة العربية",
        "category": "language",
        "is_math": 0,
        "is_daily_habit": 0,
        "daily_habit_minutes": 0,
        "color": "#8C6D46",
        "priority_weight": 7,
        "backlog_count": 11,
        "old_raw_minutes": 180,
        "old_hw_minutes": 45,
        "sort_order": 6,
    },
    {
        "key": "english",
        "name": "اللغة الإنجليزية",
        "lecture_prefix": "اللغة الإنجليزية",
        "category": "language",
        "is_math": 0,
        "is_daily_habit": 0,
        "daily_habit_minutes": 0,
        "color": "#735D78",
        "priority_weight": 7,
        "backlog_count": 16,
        "old_raw_minutes": 150,
        "old_hw_minutes": 45,
        "sort_order": 7,
    },
    {
        "key": "french",
        "name": "اللغة الفرنسية",
        "lecture_prefix": "اللغة الفرنسية",
        "category": "language",
        "is_math": 0,
        "is_daily_habit": 1,
        "daily_habit_minutes": 60,
        "color": "#5E7C60",
        "priority_weight": 6,
        "backlog_count": 0,
        "old_raw_minutes": 120,
        "old_hw_minutes": 30,
        "sort_order": 8,
    },
]

# Python weekday(): 0=Monday, 1=Tuesday, 2=Wednesday, 3=Thursday, 4=Friday, 5=Saturday, 6=Sunday
FIXED_CLASSES_SPEC = [
    # Saturday (5)
    (5, "physics", "الفيزياء", "11:00", "12:00"),
    (5, "chemistry", "الكيمياء", "12:00", "13:00"),
    (5, "english", "اللغة الإنجليزية", "17:00", "18:30"),
    # Sunday (6)
    (6, "french", "اللغة الفرنسية", "09:00", "10:30"),
    (6, "chemistry", "الكيمياء", "11:00", "12:00"),
    # Monday (0)
    (0, "calculus", "الرياضيات", "12:00", "13:30"),
    (0, "arabic", "اللغة العربية", "20:00", "21:30"),
    # Tuesday (1)
    (1, "physics", "الفيزياء", "11:00", "12:00"),
    (1, "english", "اللغة الإنجليزية", "17:00", "18:30"),
    # Wednesday (2)
    (2, "french", "اللغة الفرنسية", "09:00", "10:30"),
    (2, "chemistry", "الكيمياء", "12:00", "13:00"),
    # Thursday (3)
    (3, "solid_geometry", "الرياضيات", "12:00", "13:30"),
    (3, "arabic", "اللغة العربية", "20:30", "22:00"),
    # Friday (4): No fixed academic classes (study 07:00 - 11:00 only, rest of day off)
]

ACHIEVEMENTS_SPEC = [
    ("first_focus", "أول جلسة تركيز", "أكملت أول جلسة تركيز فعلية مسجلة في النظام.", "focus", 1),
    ("first_5_lectures", "أول 5 محاضرات مكتملة", "أتممت مشاهدة وحل واجب 5 محاضرات كاملة.", "lectures", 5),
    ("week_streak", "أسبوع من الالتزام", "حافظت على وتيرة مذاكرة منتظمة لمدة 7 أيام.", "consistency", 7),
    ("clear_subject_backlog", "إنهاء تراكم مادة", "أنهيت جميع المحاضرات المتراكمة في مادة كاملة.", "backlog", 1),
    ("focus_10_hours", "10 ساعات تركيز فعلية", "سجّلت 10 ساعات من وقت التركيز الحقيقي.", "focus", 600),
    ("weekly_goal_met", "إتمام هدف أسبوعي", "حققت هدف الساعات والمحاضرات المحدد للأسبوع.", "goals", 1),
    ("french_habit_7", "التزام اللغة الفرنسية", "أتممت ساعة اللغة الفرنسية اليومية 7 مرات.", "habits", 7),
    ("math_50_problems", "50 مسألة رياضيات", "حللت 50 مسألة في فروع الرياضيات الثلاثة.", "math", 50),
]


def seed_user_data(conn, user_id: str) -> dict[str, str]:
    now = utc_now_iso()
    today_str = date.today().isoformat()
    subject_ids: dict[str, str] = {}

    for spec in SUBJECTS_SPEC:
        sid = f"subj_{uuid.uuid4().hex[:12]}"
        subject_ids[spec["key"]] = sid
        conn.execute(
            """
            INSERT INTO subjects (
                id, user_id, name, category, is_math, is_daily_habit,
                daily_habit_minutes, color, priority_weight,
                default_old_speed, default_new_speed, sort_order, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                user_id,
                spec["name"],
                spec["category"],
                spec["is_math"],
                spec["is_daily_habit"],
                spec["daily_habit_minutes"],
                spec["color"],
                spec["priority_weight"],
                2.0,
                1.5,
                spec["sort_order"],
                now,
                now,
            ),
        )

        # Seed backlog lectures (49 total across all subjects)
        for idx in range(1, spec["backlog_count"] + 1):
            lid = f"lec_{uuid.uuid4().hex[:12]}"
            ordinal = arabic_lecture_ordinal(idx)
            full_title = f"{spec['lecture_prefix']} — المحاضرة {ordinal}"
            raw_min = spec["old_raw_minutes"]
            speed = 2.0
            expected_watch = round(raw_min / speed)
            hw_mode = "full" if spec["is_math"] else "half"
            conn.execute(
                """
                INSERT INTO lectures (
                    id, user_id, subject_id, lecture_number, full_title, lesson_name,
                    lecture_type, raw_duration_minutes, watch_speed, expected_watch_minutes,
                    actual_watch_minutes, homework_required, homework_mode,
                    expected_homework_minutes, actual_homework_minutes,
                    homework_completion_pct, problems_solved, review_problems,
                    notes, status, added_date, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, '', 'old', ?, ?, ?, 0, 1, ?, ?, 0, 0, 0, '', '', 'not_started', ?, ?, ?)
                """,
                (
                    lid,
                    user_id,
                    sid,
                    idx,
                    full_title,
                    raw_min,
                    speed,
                    expected_watch,
                    hw_mode,
                    spec["old_hw_minutes"],
                    today_str,
                    now,
                    now,
                ),
            )

    # Seed 13 fixed weekly academic classes
    for day_of_week, subj_key, subj_label, start_t, end_t in FIXED_CLASSES_SPEC:
        cid = f"cls_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO academic_classes (
                id, user_id, subject_id, subject_name, day_of_week,
                start_time, end_time, location, notes, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '', 'حصة أكاديمية ثابتة', 1, ?, ?)
            """,
            (cid, user_id, subject_ids[subj_key], subj_label, day_of_week, start_t, end_t, now, now),
        )

    # Seed user preferences
    conn.execute(
        """
        INSERT INTO user_preferences (
            user_id, sleep_start, sleep_end, friday_study_start, friday_study_end,
            buffer_minutes_per_day, break_between_sessions_minutes,
            default_pomodoro_minutes, default_math_session_minutes,
            short_break_minutes, long_break_minutes, theme, reduce_motion,
            quran_daily_pages_goal, timer_opacity, timer_x, timer_y,
            timer_width, timer_height, notifications_enabled, updated_at
        ) VALUES (?, '23:00', '07:00', '07:00', '11:00', 45, 15, 25, 60, 5, 15, 'system', 0, 4, 0.92, 40, 40, 280, 90, 1, ?)
        """,
        (user_id, now),
    )

    # Seed prayer settings (Asia/Kuwait default, configurable)
    conn.execute(
        """
        INSERT INTO prayer_settings (
            user_id, country, city, latitude, longitude, timezone,
            calculation_method, asr_method, pre_alert_minutes,
            alert_fajr, alert_dhuhr, alert_asr, alert_maghrib, alert_isha, updated_at
        ) VALUES (?, 'Kuwait', 'Kuwait City', 29.3759, 47.9774, 'Asia/Kuwait', 'Kuwait', 'Standard', 10, 1, 1, 1, 1, 1, ?)
        """,
        (user_id, now),
    )

    # Seed recurring daily life anchors (meals, quran, azkar, wind-down)
    recurring = [
        ("وجبة الإفطار", "meal", "0,1,2,3,4,5,6", "07:15", "07:45", 30),
        ("وجبة الغداء وراحة قصيرة", "meal", "0,1,2,3,5,6", "14:00", "14:45", 45),
        ("وجبة العشاء", "meal", "0,1,2,3,5,6", "19:15", "19:45", 30),
        ("ورد القرآن والأذكار", "quran", "0,1,2,3,4,5,6", "07:45", "08:05", 20),
        ("الاستعداد للنوم وأذكار النوم", "azkar", "0,1,2,3,4,5,6", "22:30", "23:00", 30),
    ]
    for title, etype, days, st, et, dur in recurring:
        conn.execute(
            """
            INSERT INTO recurring_events (
                id, user_id, title, event_type, days_of_week,
                start_time, end_time, duration_minutes, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (f"rec_{uuid.uuid4().hex[:12]}", user_id, title, etype, days, st, et, dur, now, now),
        )

    # Seed achievements
    for code, title, desc, cat, target in ACHIEVEMENTS_SPEC:
        conn.execute(
            """
            INSERT INTO achievements (
                id, user_id, code, title, description, category,
                target_value, current_value, unlocked, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
            """,
            (f"ach_{uuid.uuid4().hex[:12]}", user_id, code, title, desc, cat, target, now),
        )

    # Seed current daily goal & weekly goal
    week_start = (date.today() - timedelta(days=(date.today().weekday() + 2) % 7)).isoformat()
    conn.execute(
        """
        INSERT INTO daily_goals (
            id, user_id, goal_date, target_study_minutes, target_tasks_count,
            actual_study_minutes, completed_tasks_count, notes, created_at, updated_at
        ) VALUES (?, ?, ?, 300, 5, 0, 0, '', ?, ?)
        """,
        (f"dg_{uuid.uuid4().hex[:12]}", user_id, today_str, now, now),
    )
    conn.execute(
        """
        INSERT INTO weekly_goals (
            id, user_id, week_start_date, target_study_hours, target_lectures_count,
            target_french_days, notes, created_at, updated_at
        ) VALUES (?, ?, ?, 30.0, 7, 6, 'التركيز على تقليل التراكمات بهدوء مع الحفاظ على الفرنساوي اليومي', ?, ?)
        """,
        (f"wg_{uuid.uuid4().hex[:12]}", user_id, week_start, now, now),
    )

    # Seed initial welcome notification
    conn.execute(
        """
        INSERT INTO notifications (
            id, user_id, notif_type, title, body, scheduled_for,
            is_important, is_read, is_dismissed, linked_route, created_at
        ) VALUES (?, ?, 'system', 'مرحبًا بك في STUDY OS', 'تم إعداد موادك الـ 8، و49 محاضرة متراكمة، و13 حصة أسبوعية ثابتة. يمكنك البدء بجدول اليوم مباشرة.', ?, 1, 0, 0, 'today', ?)
        """,
        (f"ntf_{uuid.uuid4().hex[:12]}", user_id, now, now),
    )

    return subject_ids


def ensure_default_account(db_path: Path | None = None) -> str:
    """Create the pre-populated local student account if not yet present."""
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT id FROM profiles WHERE email = ?", (DEFAULT_USER_EMAIL,)
        ).fetchone()
        if row:
            return row["id"]

        user_id = "usr_student_primary"
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO profiles (
                id, email, password_hash, full_name, grade,
                education_system, track, timezone, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                DEFAULT_USER_EMAIL,
                hash_password(DEFAULT_USER_PASSWORD),
                "طالب الثانوية العامة",
                "الصف الثالث الثانوي",
                "الثانوية العامة المصرية",
                "علمي رياضة",
                "Asia/Kuwait",
                now,
                now,
            ),
        )
        seed_user_data(conn, user_id)
        return user_id
