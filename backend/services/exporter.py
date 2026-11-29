"""STUDY OS — Arabic RTL PDF Schedule Export (WeasyPrint), CSV Export & Full JSON Backup/Restore."""
from __future__ import annotations

import csv
import io
import json
from datetime import date
from typing import Any

try:
    import weasyprint
except ImportError:
    weasyprint = None

EXPORT_TABLES = [
    "subjects",
    "lectures",
    "lecture_sessions",
    "assignments",
    "schedules",
    "tasks",
    "recurring_events",
    "academic_classes",
    "focus_sessions",
    "daily_goals",
    "weekly_goals",
    "achievements",
    "user_preferences",
    "prayer_settings",
    "prayer_logs",
    "quran_logs",
    "azkar_logs",
    "notifications",
]

TASK_TYPE_LABELS = {
    "watch_new_lecture": "مشاهدة محاضرة جديدة",
    "watch_old_lecture": "مشاهدة محاضرة قديمة",
    "solve_homework": "حل واجب",
    "review": "مراجعة",
    "solve_exam": "حل امتحان",
    "study_class": "مذاكرة حصة",
    "problem_practice": "تدريب على مسائل",
    "daily_french": "فرنساوي يومي",
    "quran": "قرآن",
    "azkar": "أذكار",
    "prayer": "صلاة",
    "break": "راحة",
    "meal": "وجبة",
}

STATUS_LABELS = {
    "pending": "قيد الانتظار",
    "in_progress": "قيد التنفيذ",
    "completed": "مكتملة",
    "postponed": "مؤجلة",
    "overdue": "متأخرة",
    "cancelled": "ملغاة",
}


def export_tasks_csv(conn, user_id: str) -> str:
    rows = conn.execute(
        """
        SELECT t.scheduled_date, t.start_time, t.end_time, COALESCE(s.name, 'عام') AS subject_name,
               t.title, t.lesson_name, t.task_type, t.expected_minutes, t.actual_minutes,
               t.priority, t.status, t.postpone_reason
        FROM tasks t LEFT JOIN subjects s ON t.subject_id = s.id
        WHERE t.user_id = ?
        ORDER BY t.scheduled_date ASC, t.start_time ASC
        """,
        (user_id,),
    ).fetchall()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "التاريخ",
            "وقت البداية",
            "وقت النهاية",
            "المادة",
            "المهمة",
            "اسم الدرس",
            "النوع",
            "المدة المتوقعة (دقيقة)",
            "المدة الفعلية (دقيقة)",
            "الأولوية",
            "الحالة",
            "سبب التأجيل",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r["scheduled_date"],
                r["start_time"] or "",
                r["end_time"] or "",
                r["subject_name"],
                r["title"],
                r["lesson_name"],
                TASK_TYPE_LABELS.get(r["task_type"], r["task_type"]),
                r["expected_minutes"],
                r["actual_minutes"],
                r["priority"],
                STATUS_LABELS.get(r["status"], r["status"]),
                r["postpone_reason"],
            ]
        )
    return "\ufeff" + buf.getvalue()  # UTF-8 BOM for clean Excel Arabic rendering


def export_schedule_pdf(conn, user_id: str, target_date: str | None = None) -> bytes:
    """Render a clean, calm RTL Arabic PDF schedule using WeasyPrint."""
    profile = dict(
        conn.execute(
            "SELECT full_name, grade, education_system, track FROM profiles WHERE id = ?",
            (user_id,),
        ).fetchone()
    )
    where = "WHERE t.user_id = ?"
    params: list[Any] = [user_id]
    if target_date:
        where += " AND t.scheduled_date = ?"
        params.append(target_date)
    tasks = conn.execute(
        f"""
        SELECT t.*, COALESCE(s.name, 'عام') AS subject_name
        FROM tasks t LEFT JOIN subjects s ON t.subject_id = s.id
        {where}
        ORDER BY t.scheduled_date ASC, t.start_time ASC
        LIMIT 80
        """,
        tuple(params),
    ).fetchall()

    rows_html = []
    for t in tasks:
        rows_html.append(
            f"""
            <tr>
              <td>{t['scheduled_date']}</td>
              <td>{t['start_time'] or '—'} – {t['end_time'] or '—'}</td>
              <td>{t['subject_name']}</td>
              <td><strong>{t['title']}</strong><br><span class="muted">{t['lesson_name'] or ''}</span></td>
              <td>{TASK_TYPE_LABELS.get(t['task_type'], t['task_type'])}</td>
              <td>{t['expected_minutes']} د</td>
              <td>{STATUS_LABELS.get(t['status'], t['status'])}</td>
            </tr>
            """
        )

    table_body = (
        "\n".join(rows_html)
        if rows_html
        else '<tr><td colspan="7" style="text-align:center;color:#64748b;">لا توجد مهام مجدولة في هذا النطاق.</td></tr>'
    )

    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<style>
  @page {{ size: A4; margin: 18mm 14mm; }}
  body {{
    font-family: "Noto Sans Arabic", "DejaVu Sans", sans-serif;
    color: #1e293b;
    font-size: 10.5pt;
    line-height: 1.5;
    direction: rtl;
  }}
  .header {{
    border-bottom: 2px solid #2e5a78;
    padding-bottom: 10px;
    margin-bottom: 16px;
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
  }}
  .brand {{ font-size: 18pt; font-weight: 700; color: #2e5a78; margin: 0; }}
  .tagline {{ font-size: 9.5pt; color: #64748b; margin: 2px 0 0 0; }}
  .meta {{ font-size: 9pt; color: #475569; text-align: left; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 10px; }}
  th {{
    background: #f1f5f9;
    color: #1e293b;
    padding: 8px 6px;
    border-bottom: 1.5px solid #cbd5e1;
    font-size: 9.5pt;
    text-align: right;
  }}
  td {{
    padding: 7px 6px;
    border-bottom: 1px solid #e2e8f0;
    font-size: 9pt;
    vertical-align: top;
  }}
  .muted {{ color: #64748b; font-size: 8pt; }}
  .footer {{
    margin-top: 18px;
    font-size: 8.5pt;
    color: #64748b;
    border-top: 1px solid #e2e8f0;
    padding-top: 8px;
    text-align: center;
  }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <p class="brand">STUDY OS — جدول المذاكرة</p>
      <p class="tagline">كل يوم محسوب. كل خطوة بتقربك.</p>
    </div>
    <div class="meta">
      <div>{profile['full_name']} — {profile['grade']} ({profile['track']})</div>
      <div>تاريخ التصدير: {date.today().isoformat()}</div>
    </div>
  </div>
  <table>
    <thead>
      <tr>
        <th>التاريخ</th>
        <th>الوقت</th>
        <th>المادة</th>
        <th>المهمة</th>
        <th>النوع</th>
        <th>المدة</th>
        <th>الحالة</th>
      </tr>
    </thead>
    <tbody>
      {table_body}
    </tbody>
  </table>
  <div class="footer">تم إنشاء هذا الجدول تلقائيًا من STUDY OS بناءً على بياناتك الفعلية وحصصك الثابتة.</div>
</body>
</html>
"""
    if weasyprint is None:
        return html.encode("utf-8")
    return weasyprint.HTML(string=html).write_pdf()


def export_full_json_backup(conn, user_id: str) -> dict[str, Any]:
    backup: dict[str, Any] = {
        "schema_version": "1.0",
        "app": "STUDY OS",
        "exported_at": date.today().isoformat(),
        "tables": {},
    }
    for tbl in EXPORT_TABLES:
        rows = conn.execute(f"SELECT * FROM {tbl} WHERE user_id = ?", (user_id,)).fetchall()
        backup["tables"][tbl] = [dict(r) for r in rows]
    return backup


def restore_full_json_backup(conn, user_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    tables = payload.get("tables")
    if not isinstance(tables, dict):
        raise ValueError("ملف النسخة الاحتياطية غير صالح (حقل tables مفقود).")

    # Delete in reverse FK order, insert in forward FK order
    for tbl in reversed(EXPORT_TABLES):
        if tbl in tables:
            conn.execute(f"DELETE FROM {tbl} WHERE user_id = ?", (user_id,))

    restored_counts: dict[str, int] = {}
    for tbl in EXPORT_TABLES:
        rows = tables.get(tbl, [])
        if not isinstance(rows, list):
            continue
        count = 0
        for row in rows:
            row = dict(row)
            row["user_id"] = user_id  # Enforce user isolation
            cols = list(row.keys())
            placeholders = ",".join(["?"] * len(cols))
            conn.execute(
                f"INSERT OR REPLACE INTO {tbl} ({','.join(cols)}) VALUES ({placeholders})",
                tuple(row[c] for c in cols),
            )
            count += 1
        restored_counts[tbl] = count
    return {"restored": True, "counts": restored_counts}
