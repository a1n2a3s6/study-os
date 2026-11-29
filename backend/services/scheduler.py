"""STUDY OS — Deterministic Smart Scheduling Engine.

Enforces all real-world study & life constraints:
- Sleep window (default 23:00-07:00), never auto-overwritten.
- 13 Fixed weekly academic classes — ZERO overlap permitted.
- Friday rule: study strictly 07:00-11:00 only; rest of day is off/rest.
- Real astronomical Prayer Times (15 min block per fard prayer during awake hours).
- Meals & mandatory breaks + daily delay buffer margin.
- Accurate lecture duration math: actual_watch = round(raw_duration / watch_speed).
- Separate watch & homework tasks (NEVER marks lecture completed on watch alone).
- Math realistic session floor (minimum 60 min for homework/practice) & full homework even for old lectures.
- Daily French 60-minute habit (preserved and rescheduled if missed).
- Capacity Awareness: explicit deficit calculation, deferrable candidates, alternative plan.
- Incremental Daily Replanning & Revision Snapshots for one-click Undo.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, timedelta
from typing import Any

from backend.database import utc_now_iso
from backend.services.prayer_times import get_prayer_times


def hhmm_to_min(hhmm: str) -> int:
    h, m = hhmm.strip().split(":")
    return int(h) * 60 + int(m)


def min_to_hhmm(total_minutes: int) -> str:
    total_minutes = max(0, min(23 * 60 + 59, total_minutes))
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def intervals_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def compute_lecture_watch_minutes(raw_duration_minutes: int, watch_speed: float) -> int:
    if watch_speed <= 0:
        watch_speed = 1.0
    return max(15, int(round(raw_duration_minutes / watch_speed)))


def save_schedule_revision(conn, user_id: str, reason: str, actor: str = "user") -> str:
    """Snapshot current active tasks so the user can undo the last schedule change."""
    rows = conn.execute(
        "SELECT * FROM tasks WHERE user_id = ?",
        (user_id,),
    ).fetchall()
    snapshot = [dict(r) for r in rows]
    rev_id = f"rev_{uuid.uuid4().hex[:12]}"
    conn.execute(
        """
        INSERT INTO schedule_revisions (id, user_id, reason, actor, snapshot_json, is_reverted, created_at)
        VALUES (?, ?, ?, ?, ?, 0, ?)
        """,
        (rev_id, user_id, reason, actor, json.dumps(snapshot, ensure_ascii=False), utc_now_iso()),
    )
    return rev_id


def undo_last_revision(conn, user_id: str) -> dict[str, Any]:
    rev = conn.execute(
        """
        SELECT * FROM schedule_revisions
        WHERE user_id = ? AND is_reverted = 0
        ORDER BY created_at DESC LIMIT 1
        """,
        (user_id,),
    ).fetchone()
    if not rev:
        return {"reverted": False, "message": "لا يوجد تعديل سابق يمكن التراجع عنه."}

    snapshot = json.loads(rev["snapshot_json"])
    snapshot_ids = {t["id"] for t in snapshot}
    # Insert parents before split children to satisfy self-referencing FK
    ordered = sorted(snapshot, key=lambda x: 0 if not x.get("parent_task_id") else 1)
    conn.execute("DELETE FROM tasks WHERE user_id = ?", (user_id,))
    for t in ordered:
        if t.get("parent_task_id") and t["parent_task_id"] not in snapshot_ids:
            t["parent_task_id"] = None
        cols = list(t.keys())
        placeholders = ",".join(["?"] * len(cols))
        conn.execute(
            f"INSERT INTO tasks ({','.join(cols)}) VALUES ({placeholders})",
            tuple(t[c] for c in cols),
        )
    conn.execute(
        "UPDATE schedule_revisions SET is_reverted = 1 WHERE id = ?", (rev["id"],)
    )
    return {
        "reverted": True,
        "revision_id": rev["id"],
        "reason": rev["reason"],
        "restored_tasks": len(snapshot),
    }


def get_blocked_intervals(conn, user_id: str, target_date: date) -> tuple[list[dict[str, Any]], int, int]:
    """Return all fixed non-negotiable blocks for a date plus (day_start_min, day_end_min)."""
    prefs = dict(
        conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()
    )
    is_friday = target_date.weekday() == 4
    if is_friday:
        day_start = hhmm_to_min(prefs["friday_study_start"])
        day_end = hhmm_to_min(prefs["friday_study_end"])
    else:
        day_start = hhmm_to_min(prefs["sleep_end"])
        day_end = hhmm_to_min(prefs["sleep_start"])

    blocked: list[dict[str, Any]] = []

    # 1. Fixed academic classes (never on Friday unless explicitly added)
    classes = conn.execute(
        """
        SELECT id, subject_name, start_time, end_time
        FROM academic_classes
        WHERE user_id = ? AND day_of_week = ? AND is_active = 1
        """,
        (user_id, target_date.weekday()),
    ).fetchall()
    for c in classes:
        s, e = hhmm_to_min(c["start_time"]), hhmm_to_min(c["end_time"])
        blocked.append(
            {"start": s, "end": e, "type": "academic_class", "title": f"حصة {c['subject_name']}", "id": c["id"]}
        )

    # 2. Real astronomical prayer times (15-min window per fard prayer)
    pset = conn.execute("SELECT * FROM prayer_settings WHERE user_id = ?", (user_id,)).fetchone()
    if pset:
        ptimes = get_prayer_times(
            target_date=target_date,
            latitude=pset["latitude"],
            longitude=pset["longitude"],
            timezone_name=pset["timezone"],
            method=pset["calculation_method"],
            asr_method=pset["asr_method"],
        )
        for p in ptimes["prayers"]:
            if not p["is_fard"]:
                continue
            ps = hhmm_to_min(p["time"])
            pe = ps + 15
            if intervals_overlap(ps, pe, day_start, day_end):
                blocked.append(
                    {"start": ps, "end": pe, "type": "prayer", "title": f"صلاة {p['name_ar']}"}
                )

    # 3. Recurring daily life anchors (meals, quran, wind-down)
    recs = conn.execute(
        "SELECT * FROM recurring_events WHERE user_id = ? AND is_active = 1",
        (user_id,),
    ).fetchall()
    dow_str = str(target_date.weekday())
    for r in recs:
        days = [d.strip() for d in r["days_of_week"].split(",") if d.strip()]
        if dow_str in days:
            rs, re = hhmm_to_min(r["start_time"]), hhmm_to_min(r["end_time"])
            if intervals_overlap(rs, re, day_start, day_end):
                blocked.append(
                    {"start": rs, "end": re, "type": r["event_type"], "title": r["title"]}
                )

    # 4. Existing completed or pinned tasks on that day
    pinned = conn.execute(
        """
        SELECT id, title, start_time, end_time FROM tasks
        WHERE user_id = ? AND scheduled_date = ?
          AND start_time IS NOT NULL AND end_time IS NOT NULL
          AND (status = 'completed' OR is_pinned = 1)
        """,
        (user_id, target_date.isoformat()),
    ).fetchall()
    for pt in pinned:
        blocked.append(
            {
                "start": hhmm_to_min(pt["start_time"]),
                "end": hhmm_to_min(pt["end_time"]),
                "type": "pinned_task",
                "title": pt["title"],
                "id": pt["id"],
            }
        )

    blocked.sort(key=lambda b: (b["start"], b["end"]))
    return blocked, day_start, day_end


def compute_free_slots(
    blocked: list[dict[str, Any]], day_start: int, day_end: int
) -> list[tuple[int, int]]:
    """Subtract blocked intervals from [day_start, day_end] to get sorted free windows."""
    if day_end <= day_start:
        return []
    merged: list[list[int]] = []
    for b in sorted(blocked, key=lambda x: x["start"]):
        s = max(day_start, b["start"])
        e = min(day_end, b["end"])
        if e <= s:
            continue
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])

    free: list[tuple[int, int]] = []
    cursor = day_start
    for s, e in merged:
        if s > cursor:
            free.append((cursor, s))
        cursor = max(cursor, e)
    if cursor < day_end:
        free.append((cursor, day_end))
    return free


def check_time_conflict(
    conn,
    user_id: str,
    target_date: date,
    start_time: str,
    end_time: str,
    exclude_task_id: str | None = None,
) -> dict[str, Any]:
    """Validate that a proposed [start_time, end_time] does not violate sleep, Friday, classes, or tasks."""
    s = hhmm_to_min(start_time)
    e = hhmm_to_min(end_time)
    if e <= s:
        return {"conflict": True, "reason": "وقت النهاية يجب أن يكون بعد وقت البداية."}

    prefs = dict(
        conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()
    )
    if target_date.weekday() == 4:
        fs = hhmm_to_min(prefs["friday_study_start"])
        fe = hhmm_to_min(prefs["friday_study_end"])
        if s < fs or e > fe:
            return {
                "conflict": True,
                "reason": f"يوم الجمعة مخصص للمذاكرة من {prefs['friday_study_start']} إلى {prefs['friday_study_end']} فقط، وبقية اليوم راحة.",
            }
    else:
        wake = hhmm_to_min(prefs["sleep_end"])
        sleep = hhmm_to_min(prefs["sleep_start"])
        if s < wake or e > sleep:
            return {
                "conflict": True,
                "reason": f"لا يمكن جدولة مهام داخل وقت النوم ({prefs['sleep_start']} - {prefs['sleep_end']}).",
            }

    # Check fixed academic classes
    classes = conn.execute(
        "SELECT subject_name, start_time, end_time FROM academic_classes WHERE user_id = ? AND day_of_week = ? AND is_active = 1",
        (user_id, target_date.weekday()),
    ).fetchall()
    for c in classes:
        cs, ce = hhmm_to_min(c["start_time"]), hhmm_to_min(c["end_time"])
        if intervals_overlap(s, e, cs, ce):
            return {
                "conflict": True,
                "reason": f"تعارض مع الحصة الثابتة: {c['subject_name']} ({c['start_time']} - {c['end_time']}).",
            }

    # Check existing non-cancelled tasks on the same date
    query = """
        SELECT id, title, start_time, end_time FROM tasks
        WHERE user_id = ? AND scheduled_date = ?
          AND start_time IS NOT NULL AND end_time IS NOT NULL
          AND status IN ('pending', 'in_progress', 'completed')
    """
    params: list[Any] = [user_id, target_date.isoformat()]
    if exclude_task_id:
        query += " AND id != ?"
        params.append(exclude_task_id)

    existing = conn.execute(query, tuple(params)).fetchall()
    for t in existing:
        ts, te = hhmm_to_min(t["start_time"]), hhmm_to_min(t["end_time"])
        if intervals_overlap(s, e, ts, te):
            return {
                "conflict": True,
                "reason": f"تعارض مع المهمة المجدولة: {t['title']} ({t['start_time']} - {t['end_time']}).",
            }

    return {"conflict": False, "reason": ""}


def analyze_day_capacity(conn, user_id: str, target_date: date) -> dict[str, Any]:
    """Compute true available study minutes, planned minutes, buffer, and deficit."""
    prefs = dict(
        conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()
    )
    blocked, day_start, day_end = get_blocked_intervals(conn, user_id, target_date)
    free_slots = compute_free_slots(blocked, day_start, day_end)
    raw_free = sum(e - s for s, e in free_slots)
    buffer_min = 0 if target_date.weekday() == 4 else int(prefs["buffer_minutes_per_day"])
    usable_free = max(0, raw_free - buffer_min)

    tasks = conn.execute(
        """
        SELECT id, title, expected_minutes, priority, status, task_type
        FROM tasks
        WHERE user_id = ? AND scheduled_date = ? AND status IN ('pending', 'in_progress', 'overdue')
        """,
        (user_id, target_date.isoformat()),
    ).fetchall()
    planned_minutes = sum(int(t["expected_minutes"]) for t in tasks)
    deficit = max(0, planned_minutes - usable_free)

    deferrable = []
    if deficit > 0:
        acc = 0
        for t in sorted(tasks, key=lambda r: (r["priority"], -r["expected_minutes"])):
            if acc >= deficit:
                break
            deferrable.append(
                {
                    "id": t["id"],
                    "title": t["title"],
                    "expected_minutes": t["expected_minutes"],
                    "impact": "تأجيل هذه المهمة ليوم الغد يخفف الضغط ويحافظ على وقت الراحة والنوم.",
                }
            )
            acc += int(t["expected_minutes"])

    return {
        "date": target_date.isoformat(),
        "is_friday": target_date.weekday() == 4,
        "free_slots": [{"start": min_to_hhmm(s), "end": min_to_hhmm(e), "minutes": e - s} for s, e in free_slots],
        "raw_free_minutes": raw_free,
        "buffer_minutes": buffer_min,
        "usable_study_minutes": usable_free,
        "planned_minutes": planned_minutes,
        "deficit_minutes": deficit,
        "is_feasible": deficit == 0,
        "deferrable_candidates": deferrable,
    }


def _place_in_free_slots(
    free_slots: list[list[int]], duration: int, break_min: int
) -> tuple[int, int] | None:
    """Find earliest free window large enough for `duration` without compressing it."""
    for idx, slot in enumerate(free_slots):
        s, e = slot
        if e - s >= duration:
            start = s
            end = s + duration
            next_start = end + break_min
            if next_start < e:
                free_slots[idx] = [next_start, e]
            else:
                free_slots.pop(idx)
            return start, end
    return None


def generate_smart_schedule(
    conn,
    user_id: str,
    target_date: date,
    plan_type: str = "daily",
    focus_subject_id: str | None = None,
    actor: str = "scheduler",
) -> dict[str, Any]:
    """Build or replan a realistic, conflict-free schedule for `target_date`."""
    save_schedule_revision(conn, user_id, f"إعادة جدولة {target_date.isoformat()} ({plan_type})", actor=actor)

    prefs = dict(
        conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()
    )
    break_min = int(prefs["break_between_sessions_minutes"])
    is_friday = target_date.weekday() == 4
    buffer_min = 0 if is_friday else int(prefs["buffer_minutes_per_day"])

    # Clear ONLY uncompleted, unpinned pending tasks on target_date (preserve completed & pinned)
    conn.execute(
        """
        DELETE FROM tasks
        WHERE user_id = ? AND scheduled_date = ?
          AND status = 'pending' AND is_pinned = 0
        """,
        (user_id, target_date.isoformat()),
    )

    blocked, day_start, day_end = get_blocked_intervals(conn, user_id, target_date)
    raw_slots = [[s, e] for s, e in compute_free_slots(blocked, day_start, day_end)]
    total_free = sum(e - s for s, e in raw_slots)
    budget = max(0, total_free - buffer_min)

    # Build candidate queue following priority & study rules
    candidates: list[dict[str, Any]] = []

    # 1. Daily French habit (60 min) unless already completed today or Friday short window overflow
    french_subj = conn.execute(
        "SELECT id, name FROM subjects WHERE user_id = ? AND is_daily_habit = 1 LIMIT 1",
        (user_id,),
    ).fetchone()
    if french_subj:
        already_french = conn.execute(
            """
            SELECT 1 FROM tasks WHERE user_id = ? AND scheduled_date = ?
              AND task_type = 'daily_french' AND status IN ('completed', 'in_progress')
            """,
            (user_id, target_date.isoformat()),
        ).fetchone()
        if not already_french:
            candidates.append(
                {
                    "subject_id": french_subj["id"],
                    "lecture_id": None,
                    "title": "اللغة الفرنسية — الجلسة اليومية الثابتة",
                    "lesson_name": "مراجعة وحفظ وتدريب يومي",
                    "task_type": "daily_french",
                    "expected_minutes": 60,
                    "priority": 5,
                    "priority_reason": "عادة يومية ثابتة للغة الفرنسية (ساعة يوميًا).",
                }
            )

    # 2. Overdue tasks from previous days
    overdue = conn.execute(
        """
        SELECT t.*, s.name AS subject_name
        FROM tasks t LEFT JOIN subjects s ON t.subject_id = s.id
        WHERE t.user_id = ? AND t.scheduled_date < ? AND t.status IN ('pending', 'overdue', 'postponed')
        ORDER BY t.priority DESC, t.scheduled_date ASC
        LIMIT 3
        """,
        (user_id, target_date.isoformat()),
    ).fetchall()
    for ot in overdue:
        candidates.append(
            {
                "subject_id": ot["subject_id"],
                "lecture_id": ot["lecture_id"],
                "title": ot["title"],
                "lesson_name": ot["lesson_name"],
                "task_type": ot["task_type"],
                "expected_minutes": int(ot["expected_minutes"]),
                "priority": 5,
                "priority_reason": f"مهمة متأخرة من يوم {ot['scheduled_date']} تحتاج تعويضًا هادئًا.",
            }
        )

    # 3. Lectures needing watch or homework (prioritize focus_subject, rescue/backlog, high weight)
    order_clause = (
        "CASE WHEN l.subject_id = ? THEN 0 ELSE 1 END, "
        if focus_subject_id
        else ""
    )
    sql = f"""
        SELECT l.*, s.name AS subject_name, s.is_math, s.priority_weight
        FROM lectures l
        JOIN subjects s ON l.subject_id = s.id
        WHERE l.user_id = ? AND l.status != 'completed'
        ORDER BY {order_clause}
            CASE WHEN l.status = 'watched' THEN 0
                 WHEN l.status = 'solving_homework' THEN 1
                 WHEN l.lecture_type = 'new' THEN 2
                 ELSE 3 END,
            s.priority_weight DESC, l.lecture_number ASC
        LIMIT 8
    """
    qparams = (user_id, focus_subject_id) if focus_subject_id else (user_id,)
    lectures = conn.execute(sql, qparams).fetchall()

    for lec in lectures:
        if lec["status"] in ("not_started", "watching"):
            watch_min = compute_lecture_watch_minutes(
                int(lec["raw_duration_minutes"]), float(lec["watch_speed"])
            )
            # Never compress a long lecture; split into realistic parts if > 110 min
            if watch_min > 110:
                part1 = watch_min // 2
                part2 = watch_min - part1
                candidates.append(
                    {
                        "subject_id": lec["subject_id"],
                        "lecture_id": lec["id"],
                        "title": f"مشاهدة {lec['full_title']} (الجزء 1 من 2)",
                        "lesson_name": lec["lesson_name"],
                        "task_type": "watch_new_lecture" if lec["lecture_type"] == "new" else "watch_old_lecture",
                        "expected_minutes": part1,
                        "priority": 4 if lec["is_math"] or plan_type == "rescue" else 3,
                        "priority_reason": f"محاضرة {lec['subject_name']} بسرعة {lec['watch_speed']}x — مقسمة لجزأين لحماية التركيز.",
                        "part_index": 1,
                        "part_total": 2,
                    }
                )
                candidates.append(
                    {
                        "subject_id": lec["subject_id"],
                        "lecture_id": lec["id"],
                        "title": f"مشاهدة {lec['full_title']} (الجزء 2 من 2)",
                        "lesson_name": lec["lesson_name"],
                        "task_type": "watch_new_lecture" if lec["lecture_type"] == "new" else "watch_old_lecture",
                        "expected_minutes": part2,
                        "priority": 3,
                        "priority_reason": f"استكمال مشاهدة {lec['full_title']} قبل حل الواجب.",
                        "part_index": 2,
                        "part_total": 2,
                    }
                )
            else:
                candidates.append(
                    {
                        "subject_id": lec["subject_id"],
                        "lecture_id": lec["id"],
                        "title": f"مشاهدة {lec['full_title']}",
                        "lesson_name": lec["lesson_name"],
                        "task_type": "watch_new_lecture" if lec["lecture_type"] == "new" else "watch_old_lecture",
                        "expected_minutes": watch_min,
                        "priority": 4 if lec["is_math"] or plan_type == "rescue" else 3,
                        "priority_reason": f"تخفيف تراكم {lec['subject_name']} بسرعة {lec['watch_speed']}x.",
                    }
                )
        elif lec["status"] in ("watched", "solving_homework"):
            hw_min = int(lec["expected_homework_minutes"])
            if lec["is_math"]:
                hw_min = max(60, hw_min)  # Math solving never compressed below 60 min
            candidates.append(
                {
                    "subject_id": lec["subject_id"],
                    "lecture_id": lec["id"],
                    "title": f"حل واجب {lec['full_title']}",
                    "lesson_name": lec["lesson_name"],
                    "task_type": "solve_homework",
                    "expected_minutes": hw_min,
                    "priority": 5 if lec["is_math"] else 4,
                    "priority_reason": "المحاضرة تمت مشاهدتها؛ حل الواجب لإتمامها بالكامل.",
                }
            )

    # Create schedule header FIRST to satisfy foreign key constraint on tasks.schedule_id
    sched_id = f"sch_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO schedules (
            id, user_id, schedule_date, plan_type, available_minutes,
            planned_minutes, deficit_minutes, summary, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 0, 0, '', ?, ?)
        """,
        (sched_id, user_id, target_date.isoformat(), plan_type, budget, now, now),
    )
    scheduled_tasks: list[dict[str, Any]] = []
    deferred_tasks: list[dict[str, Any]] = []
    used_minutes = 0

    for cand in candidates:
        dur = cand["expected_minutes"]
        if used_minutes + dur > budget:
            deferred_tasks.append(cand)
            continue
        placed = _place_in_free_slots(raw_slots, dur, break_min)
        if not placed:
            deferred_tasks.append(cand)
            continue
        start_m, end_m = placed
        tid = f"tsk_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO tasks (
                id, user_id, schedule_id, subject_id, lecture_id, title, lesson_name,
                task_type, scheduled_date, start_time, end_time, expected_minutes,
                actual_minutes, priority, priority_reason, status, part_index, part_total,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 'pending', ?, ?, ?, ?)
            """,
            (
                tid,
                user_id,
                sched_id,
                cand["subject_id"],
                cand["lecture_id"],
                cand["title"],
                cand.get("lesson_name", ""),
                cand["task_type"],
                target_date.isoformat(),
                min_to_hhmm(start_m),
                min_to_hhmm(end_m),
                dur,
                cand["priority"],
                cand["priority_reason"],
                cand.get("part_index", 0),
                cand.get("part_total", 0),
                now,
                now,
            ),
        )
        used_minutes += dur
        scheduled_tasks.append(
            {
                "id": tid,
                "title": cand["title"],
                "start_time": min_to_hhmm(start_m),
                "end_time": min_to_hhmm(end_m),
                "expected_minutes": dur,
                "task_type": cand["task_type"],
                "priority_reason": cand["priority_reason"],
            }
        )

    deficit = max(0, sum(c["expected_minutes"] for c in candidates[:5]) - budget)
    summary = (
        f"تم جدولة {len(scheduled_tasks)} مهام بإجمالي {used_minutes} دقيقة من أصل {budget} دقيقة متاحة (بعد احتساب الحصص والصلاة والراحة والهامش الاحتياطي)."
    )
    conn.execute(
        """
        UPDATE schedules
        SET planned_minutes = ?, deficit_minutes = ?, summary = ?, updated_at = ?
        WHERE id = ?
        """,
        (used_minutes, deficit, summary, now, sched_id),
    )

    return {
        "schedule_id": sched_id,
        "date": target_date.isoformat(),
        "plan_type": plan_type,
        "available_minutes": budget,
        "planned_minutes": used_minutes,
        "buffer_minutes": buffer_min,
        "deficit_minutes": deficit,
        "scheduled_tasks": scheduled_tasks,
        "deferred_count": len(deferred_tasks),
        "deferred_preview": [d["title"] for d in deferred_tasks[:4]],
        "summary": summary,
    }


def generate_week_schedule(
    conn, user_id: str, start_date: date, focus_subject_id: str | None = None, plan_type: str = "weekly"
) -> dict[str, Any]:
    days = []
    for offset in range(7):
        d = start_date + timedelta(days=offset)
        days.append(
            generate_smart_schedule(
                conn, user_id, d, plan_type=plan_type, focus_subject_id=focus_subject_id
            )
        )
    return {
        "start_date": start_date.isoformat(),
        "end_date": (start_date + timedelta(days=6)).isoformat(),
        "plan_type": plan_type,
        "days": days,
    }
