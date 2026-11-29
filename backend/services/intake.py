"""STUDY OS — Weekly Saturday Lecture Intake Engine & Modular Platform Connectors.

Preserves all 49 existing backlog lectures completely untouched.
Handles:
- Unique Saturday release batch per week (idempotent, zero duplicate batches).
- Smart Import: Arabic/Egyptian text, CSV, Excel (.xlsx), URL, pasted list, and image (via vision AI).
- Missing-field detection (flags `needs_review` instead of inventing subject/duration/lesson).
- Strict deduplication within a batch.
- Modular Official Platform Connector architecture (no unauthorized scraping).
"""
from __future__ import annotations

import csv
import io
import json
import re
import uuid
from datetime import date, timedelta
from typing import Any

from backend.database import utc_now_iso
from backend.seed import arabic_lecture_ordinal
from backend.services.scheduler import compute_lecture_watch_minutes

try:
    import openpyxl
except ImportError:
    openpyxl = None


SUBJECT_ALIASES: list[tuple[str, str]] = [
    ("هندسة فراغية", "الهندسة الفراغية"),
    ("فراغية", "الهندسة الفراغية"),
    ("هندسة", "الهندسة الفراغية"),
    ("تفاضل", "التفاضل"),
    ("استاتيكا", "الاستاتيكا"),
    ("إستاتيكا", "الاستاتيكا"),
    ("فيزياء", "الفيزياء"),
    ("فيزيا", "الفيزياء"),
    ("physics", "الفيزياء"),
    ("كيمياء", "الكيمياء"),
    ("كيميا", "الكيمياء"),
    ("chemistry", "الكيمياء"),
    ("لغة عربية", "اللغة العربية"),
    ("عربي", "اللغة العربية"),
    ("عربية", "اللغة العربية"),
    ("arabic", "اللغة العربية"),
    ("لغة إنجليزية", "اللغة الإنجليزية"),
    ("إنجليزي", "اللغة الإنجليزية"),
    ("انجليزي", "اللغة الإنجليزية"),
    ("english", "اللغة الإنجليزية"),
    ("لغة فرنسية", "اللغة الفرنسية"),
    ("فرنساوي", "اللغة الفرنسية"),
    ("فرنسي", "اللغة الفرنسية"),
    ("فرنسية", "اللغة الفرنسية"),
    ("french", "اللغة الفرنسية"),
]


def get_saturday_anchor(ref_date: date | None = None) -> tuple[date, str, int]:
    """Return (saturday_date, week_key, week_number) for the Sat–Fri school week."""
    d = ref_date or date.today()
    # Python weekday(): Mon=0..Fri=4, Sat=5, Sun=6 -> offset since last Saturday
    days_since_sat = (d.weekday() - 5) % 7
    sat = d - timedelta(days=days_since_sat)
    week_num = sat.isocalendar().week
    week_key = f"{sat.year}-W{week_num:02d}-{sat.isoformat()}"
    return sat, week_key, week_num


def get_or_create_saturday_batch(
    conn, user_id: str, release_date: date | None = None
) -> dict[str, Any]:
    """Idempotently retrieve or create the unique Saturday release batch for that week."""
    sat, week_key, week_num = get_saturday_anchor(release_date)
    existing = conn.execute(
        "SELECT * FROM lecture_release_batches WHERE user_id = ? AND week_key = ?",
        (user_id, week_key),
    ).fetchone()
    if existing:
        return dict(existing)

    bid = f"bat_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO lecture_release_batches (
            id, user_id, week_key, week_number, release_date, status, auto_publish, notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'open', 0, '', ?, ?)
        """,
        (bid, user_id, week_key, week_num, sat.isoformat(), now, now),
    )
    return dict(
        conn.execute("SELECT * FROM lecture_release_batches WHERE id = ?", (bid,)).fetchone()
    )


def resolve_subject(conn, user_id: str, text: str) -> dict[str, Any] | None:
    low = text.lower()
    subjects = [
        dict(r) for r in conn.execute("SELECT * FROM subjects WHERE user_id = ?", (user_id,)).fetchall()
    ]
    for alias, canonical in SUBJECT_ALIASES:
        if alias in low or alias in text:
            for s in subjects:
                if canonical in s["name"]:
                    return s
    for s in subjects:
        if s["name"] in text:
            return s
    return None


def _extract_duration_minutes(segment: str) -> int | None:
    """Extract duration in minutes from Arabic/English phrases without inventing if absent."""
    # Match explicit minutes (e.g. "210 دقيقة" or "180 min")
    m_min = re.search(r"(\d+)\s*(?:دقيقة|دقائق|د|min|mins|minutes)", segment, re.IGNORECASE)
    if m_min and not re.search(r"ساع", segment):
        val = int(m_min.group(1))
        return val if val >= 15 else None

    # Match hours + optional half/minutes (e.g., "3 ساعات ونصف", "3.5 ساعات", "4 ساعات", "ساعتين ونص")
    if "ساعتين" in segment or "ساعتان" in segment:
        mins = 120
        if "ونصف" in segment or "ونص" in segment:
            mins += 30
        elif "وربع" in segment:
            mins += 15
        return mins

    m_hr = re.search(r"(\d+(?:\.\d+)?)\s*(?:ساعات|ساعة|ساعه|hours|hour|hr|h\b)", segment, re.IGNORECASE)
    if m_hr:
        hours = float(m_hr.group(1))
        mins = int(round(hours * 60))
        if ("ونصف" in segment or "ونص" in segment) and hours == int(hours):
            mins += 30
        elif ("وربع" in segment) and hours == int(hours):
            mins += 15
        elif ("وثلث" in segment) and hours == int(hours):
            mins += 20
        return mins

    # Match HH:MM format (e.g. "03:30")
    m_hm = re.search(r"\b(\d{1,2}):(\d{2})\b", segment)
    if m_hm:
        h, m = int(m_hm.group(1)), int(m_hm.group(2))
        if 1 <= h <= 8 and m < 60:
            return h * 60 + m

    return None


def _extract_url(segment: str) -> str:
    m = re.search(r"(https?://\S+)", segment)
    return m.group(1).rstrip(".,;)") if m else ""


def _extract_lecture_number(segment: str) -> int | None:
    m = re.search(r"(?:محاضرة|المحاضرة|lecture|lec)\s*(?:رقم|#)?\s*(\d+)", segment, re.IGNORECASE)
    return int(m.group(1)) if m else None


def parse_text_intake(conn, user_id: str, raw_text: str) -> list[dict[str, Any]]:
    """Parse pasted text or natural Egyptian Arabic chat message into structured lecture candidates."""
    cleaned = raw_text.strip()
    if not cleaned:
        return []

    # Split by newlines first; if single line contains multiple "ومحاضرة", split on that too
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    segments: list[str] = []
    for ln in lines:
        if ln.startswith("محاضرات السبت") and ":" in ln and len(ln.split(":", 1)[1].strip()) < 3:
            continue
        # Split conversational multi-lecture sentences: "ضيف محاضرة فيزياء 3 ساعات ومحاضرة كيمياء 3 ساعات ونص"
        parts = re.split(r"(?:\s+و\s*محاضرة\s+|\s*،\s*محاضرة\s+)", ln)
        for p in parts:
            p = p.strip(" -•*\t")
            if p:
                segments.append(p)

    parsed: list[dict[str, Any]] = []
    for seg in segments:
        subj = resolve_subject(conn, user_id, seg)
        dur = _extract_duration_minutes(seg)
        url = _extract_url(seg)
        lec_num = _extract_lecture_number(seg)

        # Skip pure header/chatter segments that contain neither subject nor duration nor URL
        if not subj and dur is None and not url:
            continue

        missing = []
        if not subj:
            missing.append("المادة")
        if dur is None:
            missing.append("مدة الفيديو الأصلية")

        # Extract optional lesson name if after "بعنوان" or "-" or ":"
        lesson_name = ""
        m_title = re.search(r"(?:بعنوان|درس)\s+([^،.\n]+)", seg)
        if m_title:
            lesson_name = m_title.group(1).strip()

        parsed.append(
            {
                "subject_id": subj["id"] if subj else None,
                "subject_name": subj["name"] if subj else "",
                "is_math": bool(subj["is_math"]) if subj else False,
                "lesson_name": lesson_name,
                "lecture_number": lec_num,
                "lecture_type": "new",
                "raw_duration_minutes": dur,
                "watch_speed": 1.5,
                "expected_watch_minutes": compute_lecture_watch_minutes(dur, 1.5) if dur else None,
                "expected_homework_minutes": (90 if (subj and subj["is_math"]) else 60) if subj else None,
                "lecture_url": url,
                "missing_fields": missing,
                "raw_segment": seg,
            }
        )
    return parsed


def parse_csv_intake(conn, user_id: str, csv_text: str) -> list[dict[str, Any]]:
    """Parse CSV text with Arabic or English headers into structured lecture candidates."""
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    items: list[dict[str, Any]] = []
    for row in reader:
        norm = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
        subj_txt = norm.get("subject") or norm.get("المادة") or ""
        lesson = norm.get("lesson") or norm.get("lesson_name") or norm.get("الدرس") or norm.get("اسم المحاضرة") or ""
        dur_raw = norm.get("duration") or norm.get("raw_duration_minutes") or norm.get("المدة") or ""
        hw_raw = norm.get("homework_minutes") or norm.get("مدة الواجب") or ""
        url = norm.get("url") or norm.get("lecture_url") or norm.get("الرابط") or ""

        subj = resolve_subject(conn, user_id, subj_txt)
        dur = None
        if dur_raw.isdigit():
            dur = int(dur_raw)
        elif dur_raw:
            dur = _extract_duration_minutes(dur_raw)

        missing = []
        if not subj:
            missing.append("المادة")
        if dur is None:
            missing.append("مدة الفيديو الأصلية")

        hw_min = int(hw_raw) if hw_raw.isdigit() else (90 if (subj and subj["is_math"]) else 60)
        items.append(
            {
                "subject_id": subj["id"] if subj else None,
                "subject_name": subj["name"] if subj else subj_txt,
                "is_math": bool(subj["is_math"]) if subj else False,
                "lesson_name": lesson,
                "lecture_number": None,
                "lecture_type": "new",
                "raw_duration_minutes": dur,
                "watch_speed": 1.5,
                "expected_watch_minutes": compute_lecture_watch_minutes(dur, 1.5) if dur else None,
                "expected_homework_minutes": hw_min,
                "lecture_url": url,
                "missing_fields": missing,
            }
        )
    return items


def parse_excel_intake(conn, user_id: str, xlsx_bytes: bytes) -> list[dict[str, Any]]:
    """Parse an uploaded .xlsx workbook into lecture candidates using openpyxl."""
    if openpyxl is None:
        raise RuntimeError("مكتبة openpyxl غير مثبتة لقراءة ملفات Excel.")
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(c or "").strip() for c in rows[0]]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for r in rows[1:]:
        if any(v is not None and str(v).strip() for v in r):
            writer.writerow(["" if v is None else str(v).strip() for v in r])
    return parse_csv_intake(conn, user_id, buf.getvalue())


def commit_intake_items(
    conn,
    user_id: str,
    batch_id: str,
    items: list[dict[str, Any]],
    source_type: str = "text",
    raw_summary: str = "",
) -> dict[str, Any]:
    """Persist parsed weekly intake items safely, preventing duplicates and preserving old 49 lectures."""
    batch = conn.execute(
        "SELECT * FROM lecture_release_batches WHERE id = ? AND user_id = ?", (batch_id, user_id)
    ).fetchone()
    if not batch:
        raise ValueError("دفعة الأسبوع غير موجودة.")

    now = utc_now_iso()
    imported: list[dict[str, Any]] = []
    skipped_duplicates = 0
    missing_report: list[dict[str, Any]] = []

    for item in items:
        subj_id = item.get("subject_id")
        if not subj_id and item.get("subject_name"):
            subj = resolve_subject(conn, user_id, item["subject_name"])
            if subj:
                subj_id = subj["id"]

        if not subj_id:
            missing_report.append(
                {
                    "segment": item.get("raw_segment") or item.get("lesson_name") or "محاضرة غير محددة",
                    "missing_fields": item.get("missing_fields") or ["المادة"],
                }
            )
            continue

        subj = dict(conn.execute("SELECT * FROM subjects WHERE id = ? AND user_id = ?", (subj_id, user_id)).fetchone())
        raw_dur = item.get("raw_duration_minutes")
        needs_review = raw_dur is None or int(raw_dur) <= 0
        if needs_review:
            missing_report.append(
                {
                    "subject_name": subj["name"],
                    "lesson_name": item.get("lesson_name", ""),
                    "missing_fields": ["مدة الفيديو الأصلية"],
                }
            )
            # Store as needs_review with explicit flag rather than silently fabricating duration
            effective_raw = 180
            sched_status = "needs_review"
        else:
            effective_raw = int(raw_dur)
            sched_status = "ready"

        lesson = (item.get("lesson_name") or "").strip()
        lec_url = (item.get("lecture_url") or "").strip()

        # Deduplication guard within the same Saturday release batch
        dup = conn.execute(
            """
            SELECT id FROM lectures
            WHERE user_id = ? AND subject_id = ? AND release_batch_id = ?
              AND (
                  (? != '' AND lecture_url = ?)
                  OR (? != '' AND lesson_name = ?)
                  OR (? = '' AND lesson_name = '' AND raw_duration_minutes = ?)
              )
            LIMIT 1
            """,
            (user_id, subj_id, batch_id, lec_url, lec_url, lesson, lesson, lesson, effective_raw),
        ).fetchone()
        if dup:
            skipped_duplicates += 1
            continue

        lec_type = item.get("lecture_type") or "new"
        speed = float(item.get("watch_speed") or (1.5 if lec_type == "new" else 2.0))
        expected_watch = compute_lecture_watch_minutes(effective_raw, speed)
        hw_mode = "full" if (lec_type == "new" or subj["is_math"]) else "half"
        expected_hw = int(item.get("expected_homework_minutes") or (90 if subj["is_math"] else 60))

        # Keep numbering strictly incremental AFTER existing lectures (never renumber the 49 old ones!)
        next_num = item.get("lecture_number") or (
            conn.execute(
                "SELECT COALESCE(MAX(lecture_number), 0) + 1 FROM lectures WHERE subject_id = ? AND user_id = ?",
                (subj_id, user_id),
            ).fetchone()[0]
        )
        prefix = subj["name"].replace("الرياضيات — ", "")
        full_title = f"{prefix} — المحاضرة {arabic_lecture_ordinal(int(next_num))}"

        lid = f"lec_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO lectures (
                id, user_id, subject_id, lecture_number, full_title, lesson_name,
                lecture_type, raw_duration_minutes, watch_speed, expected_watch_minutes,
                actual_watch_minutes, homework_required, homework_mode,
                expected_homework_minutes, actual_homework_minutes,
                homework_completion_pct, problems_solved, review_problems,
                notes, status, added_date, created_at, updated_at,
                lecture_source, release_batch_id, release_date, lecture_url, scheduling_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?, 0, 0, 0, '', '', 'not_started', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lid, user_id, subj_id, int(next_num), full_title, lesson,
                lec_type, effective_raw, speed, expected_watch,
                hw_mode, expected_hw, batch["release_date"], now, now,
                source_type, batch_id, batch["release_date"], lec_url, sched_status,
            ),
        )
        imported.append(
            dict(conn.execute("SELECT * FROM lectures WHERE id = ?", (lid,)).fetchone())
        )

    job_id = f"imp_{uuid.uuid4().hex[:12]}"
    conn.execute(
        """
        INSERT INTO import_jobs (
            id, user_id, batch_id, source_type, raw_summary, imported_count,
            skipped_duplicates, missing_fields_json, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            job_id,
            user_id,
            batch_id,
            source_type,
            raw_summary[:240],
            len(imported),
            skipped_duplicates,
            json.dumps(missing_report, ensure_ascii=False),
            "needs_review" if missing_report else "completed",
            now,
        ),
    )

    return {
        "import_job_id": job_id,
        "batch_id": batch_id,
        "imported_count": len(imported),
        "skipped_duplicates": skipped_duplicates,
        "missing_fields": missing_report,
        "imported_lectures": imported,
    }


def get_batch_overview(conn, user_id: str, batch_id: str | None = None) -> dict[str, Any]:
    """Return full Saturday Release Center metrics, lecture table, and weekly capacity summary."""
    if batch_id:
        batch = conn.execute(
            "SELECT * FROM lecture_release_batches WHERE id = ? AND user_id = ?", (batch_id, user_id)
        ).fetchone()
        if not batch:
            raise ValueError("دفعة الأسبوع غير موجودة.")
        batch_dict = dict(batch)
    else:
        batch_dict = get_or_create_saturday_batch(conn, user_id)

    lectures = [
        dict(r)
        for r in conn.execute(
            """
            SELECT l.*, s.name AS subject_name, s.color AS subject_color, s.is_math
            FROM lectures l JOIN subjects s ON l.subject_id = s.id
            WHERE l.user_id = ? AND l.release_batch_id = ?
            ORDER BY s.sort_order ASC, l.lecture_number ASC
            """,
            (user_id, batch_dict["id"]),
        ).fetchall()
    ]

    total_watch = sum(int(l["expected_watch_minutes"]) for l in lectures)
    total_hw = sum(int(l["expected_homework_minutes"]) for l in lectures)
    math_min = sum(
        int(l["expected_watch_minutes"]) + int(l["expected_homework_minutes"])
        for l in lectures
        if l["is_math"]
    )
    other_min = (total_watch + total_hw) - math_min

    latest_run = conn.execute(
        "SELECT * FROM scheduling_runs WHERE user_id = ? AND batch_id = ? ORDER BY created_at DESC LIMIT 1",
        (user_id, batch_dict["id"]),
    ).fetchone()

    sources = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM lecture_sources WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
        ).fetchall()
    ]

    return {
        "batch": batch_dict,
        "lectures": lectures,
        "stats": {
            "received_count": len(lectures),
            "subjects_released": sorted({l["subject_name"] for l in lectures}),
            "total_watch_minutes": total_watch,
            "total_homework_minutes": total_hw,
            "total_required_minutes": total_watch + total_hw,
            "math_minutes": math_min,
            "other_minutes": other_min,
            "needs_review_count": sum(1 for l in lectures if l["scheduling_status"] == "needs_review"),
        },
        "latest_scheduling_run": (
            {
                **dict(latest_run),
                "plan": json.loads(latest_run["plan_json"] or "{}"),
                "comparison": json.loads(latest_run["comparison_json"] or "{}"),
            }
            if latest_run
            else None
        ),
        "connectors": sources,
    }
