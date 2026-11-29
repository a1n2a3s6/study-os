"""STUDY OS — Real Analytics, Non-Punishing Streaks, Achievements & Weekly Report."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from backend.database import utc_now_iso


def update_achievements(conn, user_id: str) -> list[dict[str, Any]]:
    """Recalculate all achievement progress from real database records."""
    now = utc_now_iso()

    focus_count = conn.execute(
        "SELECT COUNT(*) FROM focus_sessions WHERE user_id = ? AND status = 'completed' AND actual_seconds >= 60",
        (user_id,),
    ).fetchone()[0]

    total_focus_min = (
        conn.execute(
            "SELECT COALESCE(SUM(actual_seconds), 0) FROM focus_sessions WHERE user_id = ?",
            (user_id,),
        ).fetchone()[0]
        // 60
    )

    completed_lectures = conn.execute(
        "SELECT COUNT(*) FROM lectures WHERE user_id = ? AND status = 'completed'",
        (user_id,),
    ).fetchone()[0]

    math_problems = conn.execute(
        """
        SELECT COALESCE(SUM(l.problems_solved), 0)
        FROM lectures l JOIN subjects s ON l.subject_id = s.id
        WHERE l.user_id = ? AND s.is_math = 1
        """,
        (user_id,),
    ).fetchone()[0]

    french_days = conn.execute(
        """
        SELECT COUNT(DISTINCT scheduled_date) FROM tasks
        WHERE user_id = ? AND task_type = 'daily_french' AND status = 'completed'
        """,
        (user_id,),
    ).fetchone()[0]

    # Cleared subject backlog count (subjects that had old lectures and now have 0 uncompleted old lectures)
    cleared_subjects = conn.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT subject_id
            FROM lectures
            WHERE user_id = ? AND lecture_type = 'old'
            GROUP BY subject_id
            HAVING SUM(CASE WHEN status != 'completed' THEN 1 ELSE 0 END) = 0
        )
        """,
        (user_id,),
    ).fetchone()[0]

    streak_info = compute_streak(conn, user_id)

    progress_map = {
        "first_focus": focus_count,
        "first_5_lectures": completed_lectures,
        "week_streak": streak_info["current_streak"],
        "clear_subject_backlog": cleared_subjects,
        "focus_10_hours": total_focus_min,
        "french_habit_7": french_days,
        "math_50_problems": math_problems,
        "weekly_goal_met": 1 if total_focus_min >= 1800 else 0,
    }

    rows = conn.execute(
        "SELECT * FROM achievements WHERE user_id = ?", (user_id,)
    ).fetchall()
    updated = []
    for r in rows:
        val = int(progress_map.get(r["code"], r["current_value"]))
        unlocked = 1 if val >= int(r["target_value"]) else int(r["unlocked"])
        unlocked_at = r["unlocked_at"] or (now if unlocked else None)
        conn.execute(
            "UPDATE achievements SET current_value = ?, unlocked = ?, unlocked_at = ? WHERE id = ?",
            (val, unlocked, unlocked_at, r["id"]),
        )
        item = dict(r)
        item["current_value"] = val
        item["unlocked"] = bool(unlocked)
        item["unlocked_at"] = unlocked_at
        updated.append(item)
    return updated


def compute_streak(conn, user_id: str) -> dict[str, Any]:
    """Compute gentle, non-punishing consistency metrics."""
    rows = conn.execute(
        """
        SELECT DISTINCT substr(completed_at, 1, 10) AS d FROM tasks
        WHERE user_id = ? AND status = 'completed' AND completed_at IS NOT NULL
        UNION
        SELECT DISTINCT substr(started_at, 1, 10) AS d FROM focus_sessions
        WHERE user_id = ? AND actual_seconds >= 300
        ORDER BY d DESC
        """,
        (user_id, user_id),
    ).fetchall()

    active_dates = sorted({r["d"] for r in rows if r["d"]}, reverse=True)
    today = date.today()
    streak = 0
    cursor = today
    if active_dates and active_dates[0] == (today - timedelta(days=1)).isoformat():
        cursor = today - timedelta(days=1)

    date_set = set(active_dates)
    while cursor.isoformat() in date_set:
        streak += 1
        cursor -= timedelta(days=1)

    missed_yesterday = bool(active_dates) and (today.isoformat() not in date_set) and (
        (today - timedelta(days=1)).isoformat() not in date_set
    )

    return {
        "current_streak": streak,
        "total_active_days": len(active_dates),
        "missed_recently": missed_yesterday,
        "gentle_return_message": (
            "فوت يوم مش معناه إنك خسرت مجهودك — ابدأ النهارده بجلسة 25 دقيقة وهترجع للانتظام بسهولة."
            if missed_yesterday
            else "الاستمرارية الهادئة يوم بيوم هي اللي بتصنع الفارق الحقيقي."
        ),
    }


def get_analytics_summary(conn, user_id: str, days: int = 14) -> dict[str, Any]:
    """Compute real database-backed performance analytics."""
    today = date.today()
    start_d = (today - timedelta(days=days - 1)).isoformat()

    total_focus_seconds = conn.execute(
        "SELECT COALESCE(SUM(actual_seconds), 0) FROM focus_sessions WHERE user_id = ?",
        (user_id,),
    ).fetchone()[0]

    total_task_minutes = conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN actual_minutes > 0 THEN actual_minutes ELSE expected_minutes END), 0) FROM tasks WHERE user_id = ? AND status = 'completed'",
        (user_id,),
    ).fetchone()[0]

    completed_lectures = conn.execute(
        "SELECT COUNT(*) FROM lectures WHERE user_id = ? AND status = 'completed'",
        (user_id,),
    ).fetchone()[0]

    backlog_remaining = conn.execute(
        "SELECT COUNT(*) FROM lectures WHERE user_id = ? AND lecture_type = 'old' AND status != 'completed'",
        (user_id,),
    ).fetchone()[0]

    backlog_cleared = conn.execute(
        "SELECT COUNT(*) FROM lectures WHERE user_id = ? AND lecture_type = 'old' AND status = 'completed'",
        (user_id,),
    ).fetchone()[0]

    completed_homeworks = conn.execute(
        "SELECT COUNT(*) FROM lectures WHERE user_id = ? AND homework_completion_pct >= 100",
        (user_id,),
    ).fetchone()[0]

    tasks_total = conn.execute(
        "SELECT COUNT(*) FROM tasks WHERE user_id = ? AND scheduled_date >= ?",
        (user_id, start_d),
    ).fetchone()[0]
    tasks_done = conn.execute(
        "SELECT COUNT(*) FROM tasks WHERE user_id = ? AND scheduled_date >= ? AND status = 'completed'",
        (user_id, start_d),
    ).fetchone()[0]
    tasks_postponed = conn.execute(
        "SELECT COUNT(*) FROM tasks WHERE user_id = ? AND postpone_count > 0",
        (user_id,),
    ).fetchone()[0]

    commitment_rate = round((tasks_done / tasks_total) * 100, 1) if tasks_total > 0 else 0.0

    # Hours per subject
    subj_rows = conn.execute(
        """
        SELECT s.id, s.name, s.color,
               COALESCE(SUM(l.actual_watch_minutes + l.actual_homework_minutes), 0) AS lec_min,
               (SELECT COALESCE(SUM(fs.actual_seconds), 0) / 60 FROM focus_sessions fs WHERE fs.subject_id = s.id AND fs.user_id = s.user_id) AS focus_min,
               COUNT(l.id) AS total_lectures,
               SUM(CASE WHEN l.status = 'completed' THEN 1 ELSE 0 END) AS done_lectures
        FROM subjects s
        LEFT JOIN lectures l ON l.subject_id = s.id
        WHERE s.user_id = ?
        GROUP BY s.id
        ORDER BY s.sort_order ASC
        """,
        (user_id,),
    ).fetchall()

    hours_by_subject = [
        {
            "subject_id": r["id"],
            "name": r["name"],
            "color": r["color"],
            "hours": round((int(r["lec_min"]) + int(r["focus_min"])) / 60.0, 2),
            "total_lectures": int(r["total_lectures"]),
            "completed_lectures": int(r["done_lectures"] or 0),
        }
        for r in subj_rows
    ]

    # Daily trend over last 7 days
    daily_trend = []
    for offset in range(6, -1, -1):
        d_str = (today - timedelta(days=offset)).isoformat()
        f_sec = conn.execute(
            "SELECT COALESCE(SUM(actual_seconds), 0) FROM focus_sessions WHERE user_id = ? AND substr(started_at, 1, 10) = ?",
            (user_id, d_str),
        ).fetchone()[0]
        t_done = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE user_id = ? AND scheduled_date = ? AND status = 'completed'",
            (user_id, d_str),
        ).fetchone()[0]
        daily_trend.append(
            {
                "date": d_str,
                "focus_minutes": round(f_sec / 60.0, 1),
                "completed_tasks": int(t_done),
            }
        )

    # Productive hours histogram (0-23)
    hour_rows = conn.execute(
        """
        SELECT CAST(substr(started_at, 12, 2) AS INTEGER) AS hr, SUM(actual_seconds) AS secs
        FROM focus_sessions
        WHERE user_id = ? AND actual_seconds > 0
        GROUP BY hr ORDER BY secs DESC LIMIT 3
        """,
        (user_id,),
    ).fetchall()
    top_hours = [
        {"hour": f"{int(r['hr']):02d}:00", "minutes": round(int(r["secs"]) / 60.0, 1)}
        for r in hour_rows
        if r["hr"] is not None
    ]

    streak = compute_streak(conn, user_id)

    return {
        "total_study_hours": round((total_focus_seconds / 3600.0) + (total_task_minutes / 60.0), 2),
        "actual_focus_hours": round(total_focus_seconds / 3600.0, 2),
        "actual_focus_minutes": round(total_focus_seconds / 60.0, 1),
        "completed_lectures": completed_lectures,
        "completed_homeworks": completed_homeworks,
        "backlog_remaining": backlog_remaining,
        "backlog_cleared": backlog_cleared,
        "commitment_rate_pct": commitment_rate,
        "postponed_tasks": tasks_postponed,
        "hours_by_subject": hours_by_subject,
        "daily_trend": daily_trend,
        "most_productive_hours": top_hours,
        "streak": streak,
    }


def generate_weekly_report(conn, user_id: str) -> dict[str, Any]:
    """Generate the 7-part Weekly Report strictly from real data (never invents delay reasons)."""
    today = date.today()
    week_start = today - timedelta(days=6)
    ws_str = week_start.isoformat()
    today_str = today.isoformat()

    done_tasks = [
        dict(r)
        for r in conn.execute(
            """
            SELECT t.title, t.scheduled_date, t.expected_minutes, t.actual_minutes, s.name AS subject_name
            FROM tasks t LEFT JOIN subjects s ON t.subject_id = s.id
            WHERE t.user_id = ? AND t.scheduled_date BETWEEN ? AND ? AND t.status = 'completed'
            ORDER BY t.scheduled_date ASC
            """,
            (user_id, ws_str, today_str),
        ).fetchall()
    ]

    incomplete_tasks = [
        dict(r)
        for r in conn.execute(
            """
            SELECT t.title, t.scheduled_date, t.status, t.postpone_reason, s.name AS subject_name
            FROM tasks t LEFT JOIN subjects s ON t.subject_id = s.id
            WHERE t.user_id = ? AND t.scheduled_date BETWEEN ? AND ? AND t.status IN ('pending', 'overdue', 'postponed')
            ORDER BY t.scheduled_date ASC
            """,
            (user_id, ws_str, today_str),
        ).fetchall()
    ]

    focus_sec = conn.execute(
        "SELECT COALESCE(SUM(actual_seconds), 0) FROM focus_sessions WHERE user_id = ? AND substr(started_at, 1, 10) BETWEEN ? AND ?",
        (user_id, ws_str, today_str),
    ).fetchone()[0]
    study_hours = round(focus_sec / 3600.0, 2)

    # Top subjects by time
    subj_time = conn.execute(
        """
        SELECT s.name, COALESCE(SUM(fs.actual_seconds), 0) / 60.0 AS mins
        FROM subjects s
        LEFT JOIN focus_sessions fs ON fs.subject_id = s.id AND substr(fs.started_at, 1, 10) BETWEEN ? AND ?
        WHERE s.user_id = ?
        GROUP BY s.id
        HAVING mins > 0
        ORDER BY mins DESC
        """,
        (ws_str, today_str, user_id),
    ).fetchall()
    top_subjects = [{"name": r["name"], "minutes": round(float(r["mins"]), 1)} for r in subj_time]

    # Recorded postponement reasons — NEVER invent reasons
    delay_reasons = []
    for it in incomplete_tasks:
        if it["status"] == "postponed" or it["postpone_reason"]:
            reason = (it["postpone_reason"] or "").strip() or "غير محدد"
            delay_reasons.append({"task": it["title"], "reason": reason})

    # Upcoming priorities (subjects with highest remaining backlog)
    backlog_top = conn.execute(
        """
        SELECT s.name, COUNT(l.id) AS remaining
        FROM subjects s
        JOIN lectures l ON l.subject_id = s.id
        WHERE s.user_id = ? AND l.status != 'completed'
        GROUP BY s.id
        ORDER BY s.priority_weight DESC, remaining DESC
        LIMIT 4
        """,
        (user_id,),
    ).fetchall()
    next_priorities = [
        f"{r['name']} ({r['remaining']} محاضرات متبقية)" for r in backlog_top
    ]

    adjustments = []
    if len(incomplete_tasks) > len(done_tasks) and incomplete_tasks:
        adjustments.append("تقليل عدد المهام اليومية بمقدار مهمة واحدة لتجنب التراكم الجديد والحفاظ على وقت الراحة.")
    if study_hours < 10:
        adjustments.append("البدء بجلسات تركيز أقصر (25–40 دقيقة) في بداية اليوم لبناء زخم هادئ.")
    adjustments.append("الحفاظ على ساعة اللغة الفرنسية اليومية وتخصيص جلسات لا تقل عن 60 دقيقة لحل مسائل الرياضيات.")

    return {
        "period": {"from": ws_str, "to": today_str},
        "1_accomplished": done_tasks,
        "2_not_accomplished": incomplete_tasks,
        "3_study_hours": study_hours,
        "4_top_subjects": top_subjects,
        "5_recorded_delay_reasons": delay_reasons if delay_reasons else [{"task": "—", "reason": "غير محدد (لا توجد أسباب تأخير مسجلة هذا الأسبوع)"}],
        "6_upcoming_priorities": next_priorities,
        "7_suggested_adjustments": adjustments,
    }
