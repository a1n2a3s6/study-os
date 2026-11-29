"""STUDY OS — Saturday Weekly Batch Distribution & Mid-Week Replanning Engine."""
from __future__ import annotations

import json
import uuid
from datetime import date, timedelta
from typing import Any

from backend.database import utc_now_iso
from backend.services.intake import get_or_create_saturday_batch
from backend.services.scheduler import (
    _place_in_free_slots,
    compute_free_slots,
    compute_lecture_watch_minutes,
    get_blocked_intervals,
    min_to_hhmm,
    save_schedule_revision,
)

ARABIC_DAY_NAMES = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


def preview_weekly_batch_schedule(
    conn,
    user_id: str,
    batch_id: str | None = None,
    include_backlog_fill: bool = True,
    excluded_lecture_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Generate a realistic, non-overlapping Sat–Fri weekly plan preview without publishing yet."""
    batch = (
        dict(conn.execute("SELECT * FROM lecture_release_batches WHERE id = ? AND user_id = ?", (batch_id, user_id)).fetchone())
        if batch_id
        else get_or_create_saturday_batch(conn, user_id)
    )
    sat_date = date.fromisoformat(batch["release_date"])
    excluded = set(excluded_lecture_ids or [])

    prefs = dict(conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone())
    break_min = int(prefs["break_between_sessions_minutes"])

    # Fetch ready new lectures in this Saturday batch
    batch_lectures = [
        dict(r)
        for r in conn.execute(
            """
            SELECT l.*, s.name AS subject_name, s.color AS subject_color, s.is_math, s.priority_weight
            FROM lectures l JOIN subjects s ON l.subject_id = s.id
            WHERE l.user_id = ? AND l.release_batch_id = ? AND l.status != 'completed'
            ORDER BY s.is_math DESC, s.priority_weight DESC, l.lecture_number ASC
            """,
            (user_id, batch["id"]),
        ).fetchall()
        if r["id"] not in excluded
    ]

    # Build 7-day slot pool (Sat..Fri)
    day_pools: list[dict[str, Any]] = []
    total_week_available = 0
    for offset in range(7):
        d = sat_date + timedelta(days=offset)
        blocked, ds, de = get_blocked_intervals(conn, user_id, d)
        raw_slots = [[s, e] for s, e in compute_free_slots(blocked, ds, de)]
        raw_free = sum(e - s for s, e in raw_slots)
        buf = 0 if d.weekday() == 4 else int(prefs["buffer_minutes_per_day"])
        usable = max(0, raw_free - buf)
        total_week_available += usable
        day_pools.append(
            {
                "date": d.isoformat(),
                "day_name_ar": ARABIC_DAY_NAMES[d.weekday()],
                "is_friday": d.weekday() == 4,
                "slots": raw_slots,
                "usable_minutes": usable,
                "used_minutes": 0,
                "subjects_placed": set(),
                "math_blocks": 0,
                "items": [],
            }
        )

    # 1. Place daily French 60-minute habit across days (except Friday if tight)
    french = conn.execute(
        "SELECT id, name, color FROM subjects WHERE user_id = ? AND is_daily_habit = 1 LIMIT 1",
        (user_id,),
    ).fetchone()
    if french:
        for dp in day_pools:
            if dp["used_minutes"] + 60 <= dp["usable_minutes"]:
                placed = _place_in_free_slots(dp["slots"], 60, break_min)
                if placed:
                    dp["used_minutes"] += 60
                    dp["items"].append(
                        {
                            "subject_id": french["id"],
                            "subject_name": french["name"],
                            "subject_color": french["color"],
                            "lecture_id": None,
                            "title": "اللغة الفرنسية — الجلسة اليومية الثابتة",
                            "lesson_name": "عادة يومية ثابتة",
                            "task_type": "daily_french",
                            "is_new": True,
                            "start_time": min_to_hhmm(placed[0]),
                            "end_time": min_to_hhmm(placed[1]),
                            "expected_minutes": 60,
                            "priority": 5,
                            "reason": "الحفاظ على ساعة اللغة الفرنسية اليومية الثابتة.",
                        }
                    )

    # 2. Build atomic work units for every Saturday batch lecture (Watch + separate Homework)
    work_units: list[dict[str, Any]] = []
    total_watch_req = 0
    total_hw_req = 0
    math_req = 0
    other_req = 0

    for lec in batch_lectures:
        watch_min = compute_lecture_watch_minutes(int(lec["raw_duration_minutes"]), float(lec["watch_speed"]))
        hw_min = int(lec["expected_homework_minutes"])
        if lec["is_math"]:
            hw_min = max(90, hw_min)  # Never compress Math solving
            math_req += watch_min + hw_min
        else:
            other_req += watch_min + hw_min
        total_watch_req += watch_min
        total_hw_req += hw_min

        # Split long watch sessions (> 110 min) into two focused parts without compressing
        if watch_min > 110:
            p1 = watch_min // 2
            p2 = watch_min - p1
            work_units.append(
                {
                    "lecture": lec,
                    "phase": "watch",
                    "part_index": 1,
                    "part_total": 2,
                    "title": f"مشاهدة {lec['full_title']} (الجزء 1 من 2)",
                    "task_type": "watch_new_lecture",
                    "minutes": p1,
                    "priority": 5 if lec["is_math"] else 4,
                    "reason": f"محاضرة جديدة ({lec['raw_duration_minutes']} د ÷ {lec['watch_speed']}x = {watch_min} د) مقسمة لجزأين للحفاظ على التركيز.",
                }
            )
            work_units.append(
                {
                    "lecture": lec,
                    "phase": "watch",
                    "part_index": 2,
                    "part_total": 2,
                    "title": f"مشاهدة {lec['full_title']} (الجزء 2 من 2)",
                    "task_type": "watch_new_lecture",
                    "minutes": p2,
                    "priority": 5 if lec["is_math"] else 4,
                    "reason": f"استكمال مشاهدة {lec['full_title']} قبل حل الواجب.",
                }
            )
        else:
            work_units.append(
                {
                    "lecture": lec,
                    "phase": "watch",
                    "part_index": 0,
                    "part_total": 0,
                    "title": f"مشاهدة {lec['full_title']}",
                    "task_type": "watch_new_lecture",
                    "minutes": watch_min,
                    "priority": 5 if lec["is_math"] else 4,
                    "reason": f"مشاهدة محاضرة جديدة بسرعة {lec['watch_speed']}x.",
                }
            )

        work_units.append(
            {
                "lecture": lec,
                "phase": "homework",
                "part_index": 0,
                "part_total": 0,
                "title": f"حل واجب {lec['full_title']}",
                "task_type": "solve_homework",
                "minutes": hw_min,
                "priority": 5 if lec["is_math"] else 4,
                "reason": "حل الواجب كاملًا قريبًا من موعد المشاهدة لضمان التثبيت.",
            }
        )

    # 3. Distribute work units across Sat..Fri balancing daily load, avoiding same-subject pileups & back-to-back math
    unscheduled_overflow: list[dict[str, Any]] = []
    lecture_last_day_idx: dict[str, int] = {}

    for unit in work_units:
        lec = unit["lecture"]
        min_day = lecture_last_day_idx.get(lec["id"], 0) if unit["phase"] == "homework" else 0
        # Score candidate days: prefer lower utilization, avoid repeating same subject on same day (except HW right after watch), space out Math
        best_idx = None
        best_score = 10**9
        for idx in range(min_day, 7):
            dp = day_pools[idx]
            if dp["used_minutes"] + unit["minutes"] > dp["usable_minutes"]:
                continue
            # Check if an actual contiguous slot exists
            if not any(e - s >= unit["minutes"] for s, e in dp["slots"]):
                continue
            score = dp["used_minutes"]
            if lec["subject_id"] in dp["subjects_placed"] and unit["phase"] == "watch":
                score += 180  # Spread same subject across different days
            if lec["is_math"] and dp["math_blocks"] >= 1:
                score += 140  # Avoid consecutive heavy Math blocks
            if dp["is_friday"]:
                score += 90  # Keep Friday light
            if unit["phase"] == "homework" and idx in (min_day, min_day + 1):
                score -= 100  # Keep homework close to watch session
            if score < best_score:
                best_score = score
                best_idx = idx

        if best_idx is None:
            unscheduled_overflow.append(
                {
                    "lecture_id": lec["id"],
                    "subject_name": lec["subject_name"],
                    "title": unit["title"],
                    "minutes": unit["minutes"],
                    "suggestion": "تُرحّل لبداية الأسبوع القادم لعدم توفر سعة كافية دون الإضرار بالنوم أو الحصص.",
                }
            )
            continue

        dp = day_pools[best_idx]
        placed = _place_in_free_slots(dp["slots"], unit["minutes"], break_min)
        if not placed:
            unscheduled_overflow.append(
                {
                    "lecture_id": lec["id"],
                    "subject_name": lec["subject_name"],
                    "title": unit["title"],
                    "minutes": unit["minutes"],
                    "suggestion": "تُرحّل لبداية الأسبوع القادم.",
                }
            )
            continue

        dp["used_minutes"] += unit["minutes"]
        dp["subjects_placed"].add(lec["subject_id"])
        if lec["is_math"]:
            dp["math_blocks"] += 1
        lecture_last_day_idx[lec["id"]] = best_idx
        dp["items"].append(
            {
                "subject_id": lec["subject_id"],
                "subject_name": lec["subject_name"],
                "subject_color": lec["subject_color"],
                "lecture_id": lec["id"],
                "title": unit["title"],
                "lesson_name": lec["lesson_name"],
                "task_type": unit["task_type"],
                "is_new": True,
                "start_time": min_to_hhmm(placed[0]),
                "end_time": min_to_hhmm(placed[1]),
                "expected_minutes": unit["minutes"],
                "priority": unit["priority"],
                "part_index": unit["part_index"],
                "part_total": unit["part_total"],
                "reason": unit["reason"],
            }
        )

    # Sort each day's items chronologically and strip internal sets
    days_clean = []
    total_scheduled_items = 0
    for dp in day_pools:
        dp["items"].sort(key=lambda x: x["start_time"])
        total_scheduled_items += len(dp["items"])
        days_clean.append(
            {
                "date": dp["date"],
                "day_name_ar": dp["day_name_ar"],
                "is_friday": dp["is_friday"],
                "usable_minutes": dp["usable_minutes"],
                "planned_minutes": dp["used_minutes"],
                "items": dp["items"],
            }
        )

    overflow_min = sum(x["minutes"] for x in unscheduled_overflow)
    total_required = total_watch_req + total_hw_req
    deficit = max(overflow_min, max(0, total_required - total_week_available))
    ratio = (total_required / total_week_available) if total_week_available > 0 else 1.5
    pressure = "عجز وقت" if deficit > 0 else ("مرتفع" if ratio > 0.85 else ("متوازن" if ratio > 0.5 else "مريح"))

    # Compare against previous published run for this week if any
    prev = conn.execute(
        "SELECT * FROM scheduling_runs WHERE user_id = ? AND batch_id = ? AND status = 'published' ORDER BY created_at DESC LIMIT 1",
        (user_id, batch["id"]),
    ).fetchone()
    comparison = {
        "has_previous": bool(prev),
        "previous_watch_minutes": prev["total_watch_minutes"] if prev else 0,
        "delta_watch_minutes": total_watch_req - (prev["total_watch_minutes"] if prev else 0),
        "delta_homework_minutes": total_hw_req - (prev["total_homework_minutes"] if prev else 0),
    }

    run_id = f"run_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    plan_payload = {
        "days": days_clean,
        "unscheduled_overflow": unscheduled_overflow,
        "total_new_tasks": total_scheduled_items,
    }
    conn.execute(
        """
        INSERT INTO scheduling_runs (
            id, user_id, batch_id, week_start_date, status,
            total_watch_minutes, total_homework_minutes, math_minutes, other_minutes,
            available_week_minutes, deficit_minutes, pressure_level,
            plan_json, comparison_json, created_at
        ) VALUES (?, ?, ?, ?, 'preview', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id, user_id, batch["id"], sat_date.isoformat(),
            total_watch_req, total_hw_req, math_req, other_req,
            total_week_available, deficit, pressure,
            json.dumps(plan_payload, ensure_ascii=False),
            json.dumps(comparison, ensure_ascii=False),
            now,
        ),
    )

    return {
        "run_id": run_id,
        "batch_id": batch["id"],
        "week_start_date": sat_date.isoformat(),
        "status": "preview",
        "summary": {
            "new_tasks_count": total_scheduled_items,
            "watch_hours": round(total_watch_req / 60.0, 2),
            "homework_hours": round(total_hw_req / 60.0, 2),
            "math_hours": round(math_req / 60.0, 2),
            "other_hours": round(other_req / 60.0, 2),
            "available_week_hours": round(total_week_available / 60.0, 2),
            "deficit_minutes": deficit,
            "pressure_level": pressure,
            "overflow_count": len(unscheduled_overflow),
        },
        "days": days_clean,
        "unscheduled_overflow": unscheduled_overflow,
        "comparison": comparison,
    }


def publish_weekly_batch_schedule(conn, user_id: str, run_id: str) -> dict[str, Any]:
    """Approve and publish a previewed Saturday weekly plan into live tasks (with Undo snapshot)."""
    run = conn.execute(
        "SELECT * FROM scheduling_runs WHERE id = ? AND user_id = ?", (run_id, user_id)
    ).fetchone()
    if not run:
        raise ValueError("خطة المعاينة غير موجودة.")

    save_schedule_revision(conn, user_id, f"اعتماد جدول أسبوع {run['week_start_date']}", actor="user")
    plan = json.loads(run["plan_json"] or "{}")
    now = utc_now_iso()
    created_count = 0
    scheduled_lec_ids: set[str] = set()

    for day in plan.get("days", []):
        d_str = day["date"]
        # Remove only unpinned pending tasks on that day so completed/pinned tasks remain untouched
        conn.execute(
            "DELETE FROM tasks WHERE user_id = ? AND scheduled_date = ? AND status = 'pending' AND is_pinned = 0",
            (user_id, d_str),
        )
        for item in day.get("items", []):
            tid = f"tsk_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO tasks (
                    id, user_id, subject_id, lecture_id, title, lesson_name,
                    task_type, scheduled_date, start_time, end_time, expected_minutes,
                    actual_minutes, priority, priority_reason, status, part_index, part_total,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 'pending', ?, ?, ?, ?)
                """,
                (
                    tid, user_id, item.get("subject_id"), item.get("lecture_id"),
                    item["title"], item.get("lesson_name", ""), item["task_type"],
                    d_str, item["start_time"], item["end_time"], int(item["expected_minutes"]),
                    int(item.get("priority", 4)), item.get("reason", ""),
                    int(item.get("part_index", 0)), int(item.get("part_total", 0)),
                    now, now,
                ),
            )
            created_count += 1
            if item.get("lecture_id"):
                scheduled_lec_ids.add(item["lecture_id"])

    for lid in scheduled_lec_ids:
        conn.execute(
            "UPDATE lectures SET scheduling_status = 'scheduled', updated_at = ? WHERE id = ? AND user_id = ?",
            (now, lid, user_id),
        )

    conn.execute(
        "UPDATE scheduling_runs SET status = 'published', published_at = ? WHERE id = ?",
        (now, run_id),
    )
    if run["batch_id"]:
        conn.execute(
            "UPDATE lecture_release_batches SET status = 'published', published_at = ?, updated_at = ? WHERE id = ?",
            (now, now, run["batch_id"]),
        )

    return {
        "published": True,
        "run_id": run_id,
        "created_tasks": created_count,
        "scheduled_lectures": len(scheduled_lec_ids),
    }


def replan_remaining_week(conn, user_id: str, from_date: date | None = None) -> dict[str, Any]:
    """Mid-week automatic rescheduling: preserves completed/pinned tasks and rebalances remaining days."""
    from backend.services.scheduler import generate_smart_schedule

    start = from_date or date.today()
    # Replan from start until upcoming Friday (end of Egyptian school week)
    days_to_friday = (4 - start.weekday()) % 7
    results = []
    for offset in range(days_to_friday + 1):
        d = start + timedelta(days=offset)
        results.append(generate_smart_schedule(conn, user_id, d, plan_type="catchup", actor="scheduler"))
    return {
        "replanned_from": start.isoformat(),
        "days_replanned": len(results),
        "days": results,
    }
