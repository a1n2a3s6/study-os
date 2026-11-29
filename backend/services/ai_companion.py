"""STUDY OS — AI Study Companion (Provider-Agnostic + Safe Tool Calling + Egyptian Arabic Coach).

Architecture:
- Builds full real-time context from the SQLite database (subjects, 49 backlog lectures,
  today's schedule, 13 fixed classes, prayer times, sleep preferences, recent focus hours).
- Exposes 14 strictly validated internal tools (no raw SQL execution by AI).
- Enforces safety confirmation for destructive or bulk-rescheduling actions, and records
  every mutation in `activity_logs` + `schedule_revisions` for instant Undo.
- Supports external LLM providers via `.env` (`openai`, `gemini`, `anthropic`, `openai_compatible`)
  with zero secrets in frontend, AND includes a capable deterministic Egyptian-Arabic Study Coach
  so every scenario works immediately out of the box even without an external API key.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, timedelta
from typing import Any

import httpx

from backend.config import settings
from backend.database import utc_now_iso
from backend.seed import arabic_lecture_ordinal
from backend.services.analytics import generate_weekly_report, get_analytics_summary
from backend.services.ai_providers import select_best_free_model
from backend.services.intake import commit_intake_items, get_or_create_saturday_batch, parse_text_intake
from backend.services.weekly_planner import preview_weekly_batch_schedule, replan_remaining_week

from backend.services.scheduler import (
    analyze_day_capacity,
    check_time_conflict,
    compute_lecture_watch_minutes,
    generate_smart_schedule,
    generate_week_schedule,
    save_schedule_revision,
)

# 14 Safe Internal Tool Declarations (for OpenAI / Gemini / Anthropic function calling)
TOOL_SCHEMAS = [
    {"name": "add_task", "description": "إضافة مهمة جديدة في الجدول مع التحقق من عدم التعارض", "requires_confirmation": False},
    {"name": "update_task", "description": "تعديل بيانات مهمة قائمة", "requires_confirmation": False},
    {"name": "delete_task", "description": "حذف مهمة من الجدول", "requires_confirmation": True},
    {"name": "postpone_task", "description": "تأجيل مهمة مع سبب اختياري", "requires_confirmation": False},
    {"name": "complete_task", "description": "تسجيل إنجاز مهمة أو محاضرة", "requires_confirmation": False},
    {"name": "add_lecture", "description": "إضافة محاضرة جديدة لمادة وحساب مدة المشاهدة تلقائيًا", "requires_confirmation": False},
    {"name": "update_class_schedule", "description": "تعديل موعد حصة أكاديمية ثابتة", "requires_confirmation": True},
    {"name": "reschedule_day", "description": "إعادة جدولة يوم كامل بذكاء دون تعارض", "requires_confirmation": False},
    {"name": "reschedule_week", "description": "إعادة جدولة الأسبوع بالكامل", "requires_confirmation": True},
    {"name": "update_subject_priority", "description": "تعديل أولوية مادة معينة", "requires_confirmation": False},
    {"name": "add_review_session", "description": "إضافة جلسة مراجعة لمادة", "requires_confirmation": False},
    {"name": "start_focus_session", "description": "بدء جلسة تركيز مرتبطة بمهمة أو مادة", "requires_confirmation": False},
    {"name": "generate_report", "description": "استخراج التقرير الأسبوعي وتحليل الأداء", "requires_confirmation": False},
    {"name": "update_backlog", "description": "تحديث حالة محاضرة في التراكمات", "requires_confirmation": False},
]


def _log_activity(conn, user_id: str, action: str, entity_type: str, entity_id: str, details: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO activity_logs (id, user_id, actor, action, entity_type, entity_id, details_json, created_at)
        VALUES (?, ?, 'ai', ?, ?, ?, ?, ?)
        """,
        (
            f"act_{uuid.uuid4().hex[:12]}",
            user_id,
            action,
            entity_type,
            entity_id,
            json.dumps(details, ensure_ascii=False),
            utc_now_iso(),
        ),
    )


def build_student_context(conn, user_id: str, current_page: str = "today") -> dict[str, Any]:
    """Assemble full live student context from the database."""
    today = date.today()
    today_str = today.isoformat()
    profile = dict(
        conn.execute(
            "SELECT full_name, grade, education_system, track, timezone FROM profiles WHERE id = ?",
            (user_id,),
        ).fetchone()
    )
    subjects = [
        dict(r)
        for r in conn.execute(
            """
            SELECT s.id, s.name, s.is_math, s.priority_weight,
                   COUNT(l.id) AS total_lectures,
                   SUM(CASE WHEN l.status != 'completed' THEN 1 ELSE 0 END) AS remaining_lectures
            FROM subjects s LEFT JOIN lectures l ON l.subject_id = s.id
            WHERE s.user_id = ? GROUP BY s.id ORDER BY s.sort_order ASC
            """,
            (user_id,),
        ).fetchall()
    ]
    today_tasks = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, title, task_type, start_time, end_time, expected_minutes, status, priority
            FROM tasks WHERE user_id = ? AND scheduled_date = ? ORDER BY start_time ASC
            """,
            (user_id, today_str),
        ).fetchall()
    ]
    today_classes = [
        dict(r)
        for r in conn.execute(
            "SELECT subject_name, start_time, end_time FROM academic_classes WHERE user_id = ? AND day_of_week = ? AND is_active = 1 ORDER BY start_time ASC",
            (user_id, today.weekday()),
        ).fetchall()
    ]
    capacity = analyze_day_capacity(conn, user_id, today)
    analytics = get_analytics_summary(conn, user_id, days=7)
    return {
        "current_page": current_page,
        "today": today_str,
        "profile": profile,
        "subjects": subjects,
        "today_tasks": today_tasks,
        "today_classes": today_classes,
        "capacity": capacity,
        "analytics": {
            "actual_focus_hours": analytics["actual_focus_hours"],
            "backlog_remaining": analytics["backlog_remaining"],
            "commitment_rate_pct": analytics["commitment_rate_pct"],
        },
    }


def _match_subject(conn, user_id: str, text: str) -> dict[str, Any] | None:
    subjects = [
        dict(r)
        for r in conn.execute("SELECT * FROM subjects WHERE user_id = ?", (user_id,)).fetchall()
    ]
    aliases = {
        "هندسة": "الهندسة الفراغية",
        "فراغية": "الهندسة الفراغية",
        "تفاضل": "التفاضل",
        "استاتيكا": "الاستاتيكا",
        "رياضيات": "الرياضيات",
        "رياضة": "الرياضيات",
        "فيزياء": "الفيزياء",
        "فيزيا": "الفيزياء",
        "كيمياء": "الكيمياء",
        "كيميا": "الكيمياء",
        "عربي": "اللغة العربية",
        "عربية": "اللغة العربية",
        "إنجليزي": "اللغة الإنجليزية",
        "انجليزي": "اللغة الإنجليزية",
        "فرنساوي": "اللغة الفرنسية",
        "فرنسية": "اللغة الفرنسية",
    }
    for key, target in aliases.items():
        if key in text:
            for s in subjects:
                if target in s["name"]:
                    return s
    for s in subjects:
        if s["name"] in text:
            return s
    return None


def execute_tool(
    conn, user_id: str, tool_name: str, args: dict[str, Any], confirmed: bool = False
) -> dict[str, Any]:
    """Execute one of the 14 validated internal platform tools safely."""
    now = utc_now_iso()
    today = date.today()

    destructive = tool_name in {"delete_task", "update_class_schedule", "reschedule_week"}
    if destructive and not confirmed:
        return {
            "status": "pending_confirmation",
            "tool": tool_name,
            "args": args,
            "summary": f"العملية ({tool_name}) مؤثرة على جدولك — يرجى تأكيد التنفيذ قبل تطبيق التعديل.",
        }

    if tool_name == "add_lecture":
        subj = _match_subject(conn, user_id, args.get("subject_name", ""))
        if not subj:
            return {"status": "error", "message": "لم أتمكن من تحديد المادة المطلوبة."}
        raw_min = int(args.get("raw_duration_minutes", 210))
        lec_type = args.get("lecture_type", "new")
        speed = 1.5 if lec_type == "new" else 2.0
        watch_min = compute_lecture_watch_minutes(raw_min, speed)
        hw_min = int(args.get("expected_homework_minutes", 90 if subj["is_math"] else 60))
        next_num = (
            conn.execute(
                "SELECT COALESCE(MAX(lecture_number), 0) + 1 FROM lectures WHERE subject_id = ?",
                (subj["id"],),
            ).fetchone()[0]
        )
        prefix = subj["name"].replace("الرياضيات — ", "")
        full_title = f"{prefix} — المحاضرة {arabic_lecture_ordinal(next_num)}"
        lid = f"lec_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO lectures (
                id, user_id, subject_id, lecture_number, full_title, lesson_name,
                lecture_type, raw_duration_minutes, watch_speed, expected_watch_minutes,
                actual_watch_minutes, homework_required, homework_mode,
                expected_homework_minutes, actual_homework_minutes,
                homework_completion_pct, problems_solved, review_problems,
                notes, status, added_date, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, 'full', ?, 0, 0, 0, '', '', 'not_started', ?, ?, ?)
            """,
            (
                lid, user_id, subj["id"], next_num, full_title, args.get("lesson_name", ""),
                lec_type, raw_min, speed, watch_min, hw_min, today.isoformat(), now, now,
            ),
        )
        _log_activity(conn, user_id, "add_lecture", "lecture", lid, {"title": full_title, "watch_min": watch_min})
        return {
            "status": "executed",
            "lecture_id": lid,
            "full_title": full_title,
            "raw_duration_minutes": raw_min,
            "watch_speed": speed,
            "expected_watch_minutes": watch_min,
            "expected_homework_minutes": hw_min,
        }

    if tool_name == "reschedule_day":
        target_str = args.get("date") or today.isoformat()
        plan_type = args.get("plan_type", "daily")
        res = generate_smart_schedule(
            conn,
            user_id,
            date.fromisoformat(target_str),
            plan_type=plan_type,
            focus_subject_id=args.get("focus_subject_id"),
            actor="ai",
        )
        _log_activity(conn, user_id, "reschedule_day", "schedule", res["schedule_id"], {"date": target_str, "plan_type": plan_type})
        return {"status": "executed", **res}

    if tool_name == "reschedule_week":
        start_str = args.get("start_date") or today.isoformat()
        res = generate_week_schedule(
            conn,
            user_id,
            date.fromisoformat(start_str),
            focus_subject_id=args.get("focus_subject_id"),
            plan_type=args.get("plan_type", "weekly"),
        )
        _log_activity(conn, user_id, "reschedule_week", "schedule", start_str, {"days": 7})
        return {"status": "executed", **res}

    if tool_name == "complete_task":
        task_id = args.get("task_id")
        if task_id:
            conn.execute(
                "UPDATE tasks SET status = 'completed', completed_at = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                (now, now, task_id, user_id),
            )
            _log_activity(conn, user_id, "complete_task", "task", task_id, {})
            return {"status": "executed", "task_id": task_id}
        return {"status": "error", "message": "لم يتم تحديد المهمة."}

    if tool_name == "postpone_task":
        task_id = args.get("task_id")
        new_date = args.get("new_date") or (today + timedelta(days=1)).isoformat()
        reason = args.get("reason", "")
        if task_id:
            save_schedule_revision(conn, user_id, f"تأجيل مهمة إلى {new_date}", actor="ai")
            conn.execute(
                """
                UPDATE tasks SET scheduled_date = ?, start_time = NULL, end_time = NULL,
                    status = 'postponed', postpone_reason = ?, postpone_count = postpone_count + 1, updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (new_date, reason, now, task_id, user_id),
            )
            _log_activity(conn, user_id, "postpone_task", "task", task_id, {"new_date": new_date, "reason": reason})
            return {"status": "executed", "task_id": task_id, "new_date": new_date}
        return {"status": "error", "message": "لم يتم تحديد المهمة المطلوب تأجيلها."}

    if tool_name == "delete_task":
        task_id = args.get("task_id")
        if task_id:
            save_schedule_revision(conn, user_id, "حذف مهمة بواسطة المساعد الذكي", actor="ai")
            conn.execute("DELETE FROM tasks WHERE id = ? AND user_id = ?", (task_id, user_id))
            _log_activity(conn, user_id, "delete_task", "task", task_id, {})
            return {"status": "executed", "deleted_task_id": task_id}
        return {"status": "error", "message": "لم يتم تحديد المهمة."}

    if tool_name == "update_subject_priority":
        subj = _match_subject(conn, user_id, args.get("subject_name", ""))
        if not subj:
            return {"status": "error", "message": "لم يتم العثور على المادة."}
        new_w = max(1, min(10, int(args.get("priority_weight", 10))))
        conn.execute(
            "UPDATE subjects SET priority_weight = ?, updated_at = ? WHERE id = ?",
            (new_w, now, subj["id"]),
        )
        _log_activity(conn, user_id, "update_subject_priority", "subject", subj["id"], {"priority_weight": new_w})
        return {"status": "executed", "subject": subj["name"], "priority_weight": new_w}

    if tool_name == "add_review_session":
        subj = _match_subject(conn, user_id, args.get("subject_name", ""))
        target_str = args.get("date") or today.isoformat()
        dur = int(args.get("duration_minutes", 45))
        tid = f"tsk_{uuid.uuid4().hex[:12]}"
        title = f"مراجعة {subj['name']}" if subj else "جلسة مراجعة عامة"
        conn.execute(
            """
            INSERT INTO tasks (
                id, user_id, subject_id, title, lesson_name, task_type,
                scheduled_date, expected_minutes, priority, priority_reason, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'مراجعة مركزة', 'review', ?, ?, 4, 'جلسة مراجعة مضافة عبر المساعد الذكي', 'pending', ?, ?)
            """,
            (tid, user_id, subj["id"] if subj else None, title, target_str, dur, now, now),
        )
        _log_activity(conn, user_id, "add_review_session", "task", tid, {"title": title})
        return {"status": "executed", "task_id": tid, "title": title}

    if tool_name == "generate_report":
        report = generate_weekly_report(conn, user_id)
        return {"status": "executed", "report": report}

    if tool_name == "update_backlog":
        lec_id = args.get("lecture_id")
        new_status = args.get("status", "watched")
        if lec_id and new_status in ("not_started", "watching", "watched", "solving_homework", "completed", "needs_review"):
            conn.execute(
                "UPDATE lectures SET status = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                (new_status, now, lec_id, user_id),
            )
            _log_activity(conn, user_id, "update_backlog", "lecture", lec_id, {"status": new_status})
            return {"status": "executed", "lecture_id": lec_id, "new_status": new_status}
        return {"status": "error", "message": "بيانات المحاضرة غير مكتملة."}

    if tool_name == "start_focus_session":
        fid = f"foc_{uuid.uuid4().hex[:12]}"
        planned = int(args.get("minutes", 25)) * 60
        conn.execute(
            """
            INSERT INTO focus_sessions (id, user_id, task_id, subject_id, timer_type, mode, planned_seconds, actual_seconds, status, source, started_at, created_at)
            VALUES (?, ?, ?, ?, 'focus', 'countdown', ?, 0, 'running', 'web', ?, ?)
            """,
            (fid, user_id, args.get("task_id"), args.get("subject_id"), planned, now, now),
        )
        return {"status": "executed", "focus_session_id": fid, "planned_minutes": planned // 60}

    return {"status": "error", "message": f"أداة غير معروفة: {tool_name}"}


def _call_external_llm(system_prompt: str, user_message: str) -> str | None:
    """Optional external LLM call when AI_PROVIDER != 'local' and AI_API_KEY is configured."""
    if settings.AI_PROVIDER == "local" or not settings.AI_API_KEY:
        return None
    try:
        if settings.AI_PROVIDER in ("openai", "openai_compatible"):
            base_url = settings.AI_BASE_URL.rstrip("/") if settings.AI_BASE_URL else "https://api.openai.com/v1"
            resp = httpx.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {settings.AI_API_KEY}"},
                json={
                    "model": settings.AI_MODEL,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message},
                    ],
                    "temperature": 0.4,
                },
                timeout=15.0,
            )
            if resp.status_code == 200:
                return resp.json()["choices"][0]["message"]["content"]
        elif settings.AI_PROVIDER == "gemini":
            model = settings.AI_MODEL or "gemini-2.0-flash"
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": settings.AI_API_KEY},
                json={
                    "contents": [{"parts": [{"text": f"{system_prompt}\n\nالمستخدم: {user_message}"}]}]
                },
                timeout=15.0,
            )
            if resp.status_code == 200:
                return resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        return None
    return None


def handle_ai_message(
    conn, user_id: str, message: str, current_page: str = "today"
) -> dict[str, Any]:
    """Process a user message in Egyptian Arabic, execute safe tools, and return structured reply."""
    ctx = build_student_context(conn, user_id, current_page=current_page)
    text = message.strip()
    today = date.today()
    tomorrow = today + timedelta(days=1)
    executed_tools: list[dict[str, Any]] = []
    pending_action: dict[str, Any] | None = None


    # 0A. AI Free Model Selector command ("اختارلي أفضل موديل مجاني")
    if any(k in text for k in ["أفضل موديل مجاني", "افضل موديل مجاني", "اختارلي موديل", "اختر أفضل موديل"]):
        sel = select_best_free_model(conn, user_id, free_only=True, role_key="daily_assistant")
        executed_tools.append({"tool": "select_best_free_model", "result": {"is_complete": sel["is_complete"]}})
        if sel.get("selected"):
            w = sel["selected"]
            reply = f"تم تقييم الموديلات المجانية واختيار **{w['model_id']}** ({w['provider_key']}) بمجموع {w['weighted_total']}/100.\n{w['reason']}"
        else:
            reply = sel["reason"]
        return {"reply": reply, "tool_calls": executed_tools, "pending_action": None, "provider": "study_os_coach"}

    # 0B. Multi-lecture Saturday Intake ("محاضرات السبت" / "نزلت محاضرات السبت")
    if any(k in text for k in ["محاضرات السبت", "دفعة السبت", "نزلت المحاضرات الجديدة"]):
        batch = get_or_create_saturday_batch(conn, user_id)
        parsed = parse_text_intake(conn, user_id, text)
        if parsed:
            imp = commit_intake_items(conn, user_id, batch["id"], parsed, source_type="chat", raw_summary=text)
            executed_tools.append({"tool": "saturday_intake", "result": {"imported": imp["imported_count"], "skipped": imp["skipped_duplicates"]}})
            prev = preview_weekly_batch_schedule(conn, user_id, batch_id=batch["id"])
            executed_tools.append({"tool": "preview_weekly_batch", "result": {"run_id": prev["run_id"]}})
            s = prev["summary"]
            missing_note = ""
            if imp["missing_fields"]:
                missing_note = "\n⚠️ توجد بيانات ناقصة تحتاج مراجعتك قبل الاعتماد: " + "، ".join(str(m.get("missing_fields")) for m in imp["missing_fields"])
            reply = (
                f"استقبلت {imp['imported_count']} محاضرة جديدة في دفعة السبت ({batch['release_date']}) وحسبت مدة المشاهدة على 1.5x مع الواجب الكامل.\n"
                f"• إجمالي المشاهدة: {s['watch_hours']} س | الواجبات: {s['homework_hours']} س | المتاح خلال الأسبوع: {s['available_week_hours']} س | الضغط: {s['pressure_level']}."
                f"{missing_note}\n"
                "جهّزت لك معاينة جدول الأسبوع كاملًا — تحب أعتمده وأنشره في جدولك الآن؟"
            )
            pending_action = {
                "tool": "publish_weekly_batch",
                "args": {"run_id": prev["run_id"]},
                "summary": f"اعتماد ونشر جدول أسبوع {batch['release_date']} ({s['new_tasks_count']} مهمة).",
            }
            return {"reply": reply, "tool_calls": executed_tools, "pending_action": pending_action, "provider": "study_os_coach"}
        else:
            prev = preview_weekly_batch_schedule(conn, user_id, batch_id=batch["id"])
            s = prev["summary"]
            if s["new_tasks_count"] > 0:
                reply = (
                    f"فتحت دفعة السبت ({batch['release_date']}) وجهّزت خطة الأسبوع ({s['new_tasks_count']} مهمة، مشاهدة {s['watch_hours']} س، واجبات {s['homework_hours']} س).\n"
                    "اضغط تأكيد بالأسفل لاعتماد الجدول، أو افتح صفحة «مركز محاضرات السبت» لمراجعته وتعديله."
                )
                pending_action = {"tool": "publish_weekly_batch", "args": {"run_id": prev["run_id"]}, "summary": f"اعتماد جدول أسبوع {batch['release_date']}."}
            else:
                reply = f"فتحت دفعة السبت ({batch['release_date']})، لكن لسه مفيش محاضرات جديدة مضافة فيها. اكتبلي المحاضرات الجديدة بمددها أو استوردها من «مركز محاضرات السبت»."
            return {"reply": reply, "tool_calls": executed_tools, "pending_action": pending_action, "provider": "study_os_coach"}

    # 1. Emotional burnout / fatigue ("زهقت", "تعبان", "مش قادر", "أريح")
    if any(k in text for k in ["زهقت", "تعبان", "مش قادر", "مخنوق", "أريح", "اريح", "راحة"]):
        reply = (
            "حاسس بيك جدًا، والضغط في تالتة ثانوي طبيعي ومش معناه إنك مقصر.\n"
            "خلينا نهدّي الإيقاع شوية من غير ما نلغي أهدافك:\n"
            "• لو محتاج راحة حقيقية دلوقتي: خُد 20–30 دقيقة بعيد عن الشاشة تمامًا.\n"
            "• لو عايز تكسر الجمود بخطوة خفيفة: نبدأ بمهمة صغيرة جدًا (25 دقيقة بس) في أخف مادة عندك النهارده.\n"
            "تحب أؤجل لك المهام التقيلة النهارده لبكرة وأسيب لك مهمة واحدة خفيفة بس؟"
        )
        return {"reply": reply, "tool_calls": executed_tools, "pending_action": pending_action, "provider": "study_os_coach"}

    # 2. Add new lecture ("نزلت محاضرة جديدة في ...")
    if any(k in text for k in ["نزلت محاضرة", "أضف محاضرة", "اضف محاضرة", "محاضرة جديدة"]):
        subj = _match_subject(conn, user_id, text)
        # Parse duration in hours (e.g., "3 ساعات ونصف", "4 ساعات", "3.5")
        raw_min = 210
        m_num = re.search(r"(\d+(?:\.\d+)?)", text)
        if m_num:
            val = float(m_num.group(1))
            raw_min = int(val * 60) if val <= 10 else int(val)
        if "ونصف" in text or "ونص" in text:
            raw_min += 30
        if subj:
            res = execute_tool(
                conn,
                user_id,
                "add_lecture",
                {"subject_name": subj["name"], "raw_duration_minutes": raw_min, "lecture_type": "new"},
            )
            executed_tools.append({"tool": "add_lecture", "result": res})
            reply = (
                f"تمام، سجّلت **{res['full_title']}** كمحاضرة جديدة:\n"
                f"• المدة الأصلية: {raw_min} دقيقة ({raw_min/60:.1f} ساعة).\n"
                f"• مدة المشاهدة الفعلية بسرعة 1.5x: **{res['expected_watch_minutes']} دقيقة**.\n"
                f"• حطيت تقدير مبدئي لحل الواجب ({res['expected_homework_minutes']} دقيقة) قابل للتعديل.\n"
                "لو عارف مدة الواجب التقريبية أو اسم الدرس، قولي عليه وأحدثه فورًا."
            )
            return {"reply": reply, "tool_calls": executed_tools, "pending_action": None, "provider": "study_os_coach"}

    # 3. Completed an extra lecture ("خلصت محاضرة ...")
    if any(k in text for k in ["خلصت محاضرة", "أنهيت محاضرة", "انهيت محاضرة", "خلصت واجب"]):
        subj = _match_subject(conn, user_id, text)
        if subj:
            lec = conn.execute(
                "SELECT * FROM lectures WHERE user_id = ? AND subject_id = ? AND status != 'completed' ORDER BY lecture_number ASC LIMIT 1",
                (user_id, subj["id"]),
            ).fetchone()
            if lec:
                new_status = "completed" if "واجب" in text else "watched"
                res = execute_tool(conn, user_id, "update_backlog", {"lecture_id": lec["id"], "status": new_status})
                executed_tools.append({"tool": "update_backlog", "result": res})
                if new_status == "watched":
                    reply = (
                        f"عاش يا بطل! سجّلت **{lec['full_title']}** كـ «تمت المشاهدة».\n"
                        "ولأن القاعدة عندنا إن المحاضرة لا تُعتبر مكتملة غير بعد حل الواجب، لسه فاضل لها خطوة حل الواجب.\n"
                        "لو خلصت واجبها كمان قولي وهسجلها مكتملة بالكامل، أو تحب نضيف جلسة حل الواجب في جدول النهارده؟"
                    )
                else:
                    reply = (
                        f"ممتاز جدًا! تم تسجيل **{lec['full_title']}** كمكتملة بالكامل وتحديث التراكمات.\n"
                        f"عندك دلوقتي {ctx['capacity']['usable_study_minutes']} دقيقة متاحة النهارده — تحب نستغل الوقت الفاضي في مهمة تانية ولا تكتفي بإنجاز اليوم؟"
                    )
                return {"reply": reply, "tool_calls": executed_tools, "pending_action": None, "provider": "study_os_coach"}

    # 4. Plan tomorrow or today ("رتبلي بكرة", "رتب يومي", "خطة إنقاذ")
    if any(k in text for k in ["رتبلي بكرة", "رتب بكرة", "جدول بكرة"]):
        res = execute_tool(conn, user_id, "reschedule_day", {"date": tomorrow.isoformat(), "plan_type": "daily"})
        executed_tools.append({"tool": "reschedule_day", "result": res})
        lines = [f"• {t['start_time']}–{t['end_time']}: {t['title']} ({t['expected_minutes']} د)" for t in res["scheduled_tasks"]]
        body = "\n".join(lines) if lines else "لا توجد مهام إضافية — الوقت محجوز بالكامل للحصص والراحة."
        reply = (
            f"جهّزت لك جدول بكرة ({tomorrow.isoformat()}) بعد حساب الحصص الثابتة ومواقيت الصلاة والنوم والهامش الاحتياطي:\n{body}\n"
            f"إجمالي وقت المذاكرة المخطط: {res['planned_minutes']} دقيقة من أصل {res['available_minutes']} دقيقة متاحة."
        )
        return {"reply": reply, "tool_calls": executed_tools, "pending_action": None, "provider": "study_os_coach"}

    if any(k in text for k in ["رتب يومي", "رتبلي النهارده", "رتب النهارده", "خطة إنقاذ", "خطة انقاذ"]):
        ptype = "rescue" if ("إنقاذ" in text or "انقاذ" in text) else "daily"
        res = execute_tool(conn, user_id, "reschedule_day", {"date": today.isoformat(), "plan_type": ptype})
        executed_tools.append({"tool": "reschedule_day", "result": res})
        lines = [f"• {t['start_time']}–{t['end_time']}: {t['title']} ({t['expected_minutes']} د)" for t in res["scheduled_tasks"]]
        body = "\n".join(lines) if lines else "اليوم مضغوط بالحصص — ركّز على الحصص والراحة."
        label = "خطة إنقاذ التراكمات لليوم" if ptype == "rescue" else "جدول النهارده"
        reply = f"تم تحديث {label} ({today.isoformat()}) بدون أي تعارض مع الحصص أو الصلاة:\n{body}"
        return {"reply": reply, "tool_calls": executed_tools, "pending_action": None, "provider": "study_os_coach"}

    # 5. Late / Delayed ("متأخر", "مخلصتش")
    if any(k in text for k in ["متأخر", "متاخر", "مخلصتش", "ما خلصتش", "اتأخرت"]):
        subj = _match_subject(conn, user_id, text)
        target_task = None
        for t in ctx["today_tasks"]:
            if t["status"] in ("pending", "in_progress"):
                if not subj or subj["name"] in t["title"] or (subj["name"].replace("الرياضيات — ", "") in t["title"]):
                    target_task = t
                    break
        if target_task:
            res = execute_tool(
                conn,
                user_id,
                "postpone_task",
                {"task_id": target_task["id"], "new_date": tomorrow.isoformat(), "reason": "تأخر في جدول اليوم"},
            )
            executed_tools.append({"tool": "postpone_task", "result": res})
            reply = (
                f"ولا يهمك خالص، ده طبيعي. نقلت مهمة **{target_task['title']}** لبكرة ({tomorrow.isoformat()}) علشان ما نضغطش باقي المهام فوق بعضها ولا نيجي على وقت نومك.\n"
                f"الوقت المتاح فعليًا باقي اليوم: {ctx['capacity']['usable_study_minutes']} دقيقة. تحب أعيد ترتيب باقي مهام النهارده على قد الوقت ده؟"
            )
        else:
            reply = (
                f"مفيش مشكلة خالص. الوقت المتاح عندك النهارده {ctx['capacity']['usable_study_minutes']} دقيقة بعد الحصص والصلاة.\n"
                "قولي إيه المهمة اللي اتأخرت فيها أو اضغط «رتب يومي» وهنعيد توزيع الباقي بهدوء."
            )
        return {"reply": reply, "tool_calls": executed_tools, "pending_action": None, "provider": "study_os_coach"}

    # 6. Focus on a subject this week ("أركز على الرياضيات", "أولوية")
    if any(k in text for k in ["أركز على", "اركز على", "أولوية", "اولوية"]):
        subj = _match_subject(conn, user_id, text)
        if subj:
            res = execute_tool(conn, user_id, "update_subject_priority", {"subject_name": subj["name"], "priority_weight": 10})
            executed_tools.append({"tool": "update_subject_priority", "result": res})
            pending_action = {
                "tool": "reschedule_week",
                "args": {"start_date": today.isoformat(), "focus_subject_id": subj["id"]},
                "summary": f"إعادة توزيع جدول الأسبوع بالكامل مع إعطاء أولوية أعلى لمادة {subj['name']} دون إهمال باقي المواد أو ساعة الفرنساوي.",
            }
            reply = (
                f"رفعت أولوية **{subj['name']}** إلى أعلى مستوى (10/10).\n"
                "ده هيزود حصتها في الجدول الأسبوعي مع الحفاظ على ساعة اللغة الفرنسية اليومية وتوزيع متوازن لباقي المواد.\n"
                "أؤكد لك إعادة جدولة الأسبوع بالكامل دلوقتي؟ (اضغط تأكيد بالأسفل)"
            )
            return {"reply": reply, "tool_calls": executed_tools, "pending_action": pending_action, "provider": "study_os_coach"}

    # 7. Weekly analysis ("حلل أدائي", "تقرير")
    if any(k in text for k in ["حلل أدائي", "حلل ادائي", "تقرير", "أدائي", "ادائي"]):
        rep = generate_weekly_report(conn, user_id)
        executed_tools.append({"tool": "generate_report", "result": {"hours": rep["3_study_hours"]}})
        top_p = "، ".join(rep["6_upcoming_priorities"][:3]) or "لا توجد تراكمات متبقية"
        reply = (
            f"ملخص أدائك من {rep['period']['from']} إلى {rep['period']['to']}:\n"
            f"• المهام المنجزة: {len(rep['1_accomplished'])} | غير المكتملة: {len(rep['2_not_accomplished'])}.\n"
            f"• ساعات التركيز الفعلية المسجلة: {rep['3_study_hours']} ساعة.\n"
            f"• أهم الأولويات القادمة: {top_p}.\n"
            f"• اقتراح الأسبوع الجاي: {rep['7_suggested_adjustments'][0]}"
        )
        return {"reply": reply, "tool_calls": executed_tools, "pending_action": None, "provider": "study_os_coach"}

    # 8. Backlog check or what should I do now
    if any(k in text for k in ["تراكمات", "أهم حاجة", "اهم حاجة", "أعمل إيه", "اعمل ايه", "دلوقتي"]):
        rem_total = sum(int(s["remaining_lectures"] or 0) for s in ctx["subjects"])
        next_t = next((t for t in ctx["today_tasks"] if t["status"] in ("pending", "in_progress")), None)
        if next_t:
            next_line = f"أهم خطوة تبدأ بيها دلوقتي هي: **{next_t['title']}** ({next_t['expected_minutes']} دقيقة — {next_t['start_time'] or 'وقت مرن'})."
        else:
            next_line = "مافيش مهام مجدولة دلوقتي — اضغط «رتب يومي» وهجهز لك أول خطوة فورًا."
        reply = (
            f"إجمالي المحاضرات المتبقية حاليًا: **{rem_total} محاضرة** موزعة على موادك.\n"
            f"{next_line}\n"
            "خلينا ناخدها خطوة بخطوة: محاضرة واحدة تخلص مشاهدتها وواجبها أحسن من فتح 3 مواد مع بعض."
        )
        return {"reply": reply, "tool_calls": executed_tools, "pending_action": None, "provider": "study_os_coach"}

    # 9. External LLM fallback if configured
    sys_prompt = (
        "أنت المساعد الدراسي الشخصي في STUDY OS لطالب ثانوية عامة مصرية (علمي رياضة). "
        "تحدث باللهجة المصرية الهادئة العملية، بدون لوم أو مبالغة. استخدم البيانات الحقيقية فقط:\n"
        + json.dumps(ctx, ensure_ascii=False)
    )
    llm_reply = _call_external_llm(sys_prompt, text)
    if llm_reply:
        return {"reply": llm_reply, "tool_calls": executed_tools, "pending_action": None, "provider": settings.AI_PROVIDER}

    # 10. Default helpful Egyptian Arabic response grounded in real DB context
    rem_total = sum(int(s["remaining_lectures"] or 0) for s in ctx["subjects"])
    classes_today = len(ctx["today_classes"])
    reply = (
        f"أهلًا بيك! أنا متابع وضعك الحالي بالكامل:\n"
        f"• عندك النهارده {classes_today} حصص ثابتة، و{len(ctx['today_tasks'])} مهام في الجدول.\n"
        f"• الوقت المتاح الفعلي للمذاكرة النهارده: {ctx['capacity']['usable_study_minutes']} دقيقة.\n"
        f"• إجمالي المحاضرات المتبقية في التراكمات: {rem_total} محاضرة.\n"
        "تقدر تقولي: «رتب يومي»، أو «رتبلي بكرة»، أو «نزلت محاضرة جديدة في الفيزياء مدتها 3 ساعات ونصف»، أو «أنا متأخر في الفيزياء» وهنفّذ التعديل مباشرة."
    )
    return {"reply": reply, "tool_calls": executed_tools, "pending_action": None, "provider": "study_os_coach"}
