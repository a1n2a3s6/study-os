/* STUDY OS — All 18 Complete, Data-Backed Interactive Pages */
window.StudyOSPages = (() => {
  const DAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"];
  const STATUS_AR = {
    not_started: "لم تبدأ",
    watching: "قيد المشاهدة",
    watched: "تمت المشاهدة",
    solving_homework: "قيد حل الواجب",
    completed: "مكتملة",
    needs_review: "تحتاج مراجعة",
    pending: "قيد الانتظار",
    in_progress: "قيد التنفيذ",
    postponed: "مؤجلة",
    overdue: "متأخرة",
  };
  const TASK_TYPE_AR = {
    watch_new_lecture: "مشاهدة محاضرة جديدة",
    watch_old_lecture: "مشاهدة محاضرة قديمة",
    solve_homework: "حل واجب",
    review: "مراجعة",
    solve_exam: "حل امتحان",
    study_class: "مذاكرة حصة",
    problem_practice: "تدريب مسائل",
    daily_french: "فرنساوي يومي",
    quran: "قرآن",
    azkar: "أذكار",
    prayer: "صلاة",
    break: "راحة",
    meal: "وجبة",
  };

  function statusPill(st) {
    const cls = st === "completed" ? "pill-ok" : st === "postponed" || st === "overdue" ? "pill-warn" : st === "watched" ? "pill-accent" : "";
    return `<span class="pill ${cls}">${STATUS_AR[st] || st}</span>`;
  }

  // ---------- 1. TODAY (Primary Page) ----------
  async function renderToday(root) {
    const d = await StudyOS.api("/api/today");
    const e = StudyOS.esc;
    const p = d.progress;
    const nextClass = d.upcoming_classes[0];

    root.innerHTML = `
      <div class="stack-lg">
        <div class="card">
          <div class="row-between">
            <div>
              <div class="muted-xs">${e(d.day_name_ar)} — ${e(d.date)} ${d.is_friday ? "• يوم الجمعة (مذاكرة 07:00–11:00 والباقي راحة)" : ""}</div>
              <h2 style="margin:4px 0 6px;font-size:21px;">${e(d.greeting)}</h2>
              <p class="muted" style="margin:0;">${e(d.motivation.message)}</p>
            </div>
            <div class="row">
              <button class="btn btn-primary" onclick="StudyOS.startFocusTimer({minutes:25})">◎ بدء جلسة تركيز</button>
              <button class="btn" onclick="document.getElementById('open-ai-drawer-btn').click()">✦ تحدث مع المساعد</button>
              <button class="btn" onclick="StudyOSPages.replanDay('${e(d.date)}')">↻ إعادة ترتيب اليوم</button>
            </div>
          </div>
        </div>

        <div class="grid-4">
          <div class="card">
            <div class="kpi-value">${p.completion_pct}%</div>
            <div class="kpi-label">نسبة الإنجاز اليومية (${p.completed_tasks}/${p.total_tasks})</div>
            <div class="progress-track" style="margin-top:10px;"><div class="progress-fill" style="width:${p.completion_pct}%"></div></div>
          </div>
          <div class="card">
            <div class="kpi-value">${p.focus_minutes_today} د</div>
            <div class="kpi-label">وقت التركيز الفعلي / المستهدف ${p.target_study_minutes} د</div>
            <div class="progress-track" style="margin-top:10px;"><div class="progress-fill secondary" style="width:${Math.min(100, (p.focus_minutes_today / Math.max(1, p.target_study_minutes)) * 100)}%"></div></div>
          </div>
          <div class="card">
            <div class="kpi-value">${p.remaining_study_minutes} د</div>
            <div class="kpi-label">الوقت المتبقي المتاح للمذاكرة</div>
          </div>
          <div class="card">
            <div class="kpi-value">${d.backlog_remaining}</div>
            <div class="kpi-label">محاضرات التراكمات المتبقية</div>
          </div>
        </div>

        <div class="grid-main-side">
          <div class="stack-md">
            <div class="card">
              <div class="card-header">
                <h3 class="card-title">بطاقة التركيز اليومية — أهم 3 مهام الآن</h3>
                <button class="btn btn-sm" onclick="StudyOS.navigate('schedule')">عرض الجدول الكامل</button>
              </div>
              <div class="stack-sm">
                ${
                  d.daily_focus_card.length
                    ? d.daily_focus_card
                        .map(
                          (t) => `
                  <div class="task-item">
                    <div class="row" style="align-items:flex-start;">
                      <span class="task-color-dot" style="background:${e(t.subject_color || "#2E5A78")}"></span>
                      <div>
                        <strong>${e(t.title)}</strong>
                        <div class="muted-xs">${e(t.subject_name || "عام")} • ${e(t.start_time || "مرن")}–${e(t.end_time || "")} • ${t.expected_minutes} دقيقة</div>
                        <div class="muted-xs" style="margin-top:3px;">سبب الأولوية: ${e(t.priority_reason || "مهمة مجدولة ضمن خطة اليوم")}</div>
                      </div>
                    </div>
                    <div class="row">
                      <button class="btn btn-primary btn-sm" onclick="StudyOS.startFocusTimer({taskId:'${e(t.id)}', taskTitle:'${e(t.title)}', minutes:${t.expected_minutes}})">ابدأ</button>
                      <button class="btn btn-secondary btn-sm" onclick="StudyOSPages.completeTask('${e(t.id)}')">مكتملة</button>
                      <button class="btn btn-sm" onclick="StudyOSPages.openPostponeModal('${e(t.id)}')">تأجيل</button>
                    </div>
                  </div>`
                        )
                        .join("")
                    : `<div class="empty-state">لا توجد مهام معلقة الآن. يمكنك توليد جدول اليوم أو أخذ استراحة.</div>`
                }
              </div>
            </div>

            <div class="card">
              <div class="card-header">
                <h3 class="card-title">المحاضرة التالية المقترحة</h3>
                <button class="btn btn-sm" onclick="StudyOS.navigate('lectures')">كل المحاضرات</button>
              </div>
              ${
                d.next_lecture
                  ? `<div class="row-between">
                      <div>
                        <strong>${e(d.next_lecture.full_title)}</strong>
                        <div class="muted-xs">${e(d.next_lecture.subject_name)} • مشاهدة ${d.next_lecture.expected_watch_minutes} د (${d.next_lecture.watch_speed}x) • واجب ${d.next_lecture.expected_homework_minutes} د</div>
                      </div>
                      <div class="row">
                        ${statusPill(d.next_lecture.status)}
                        <button class="btn btn-sm btn-primary" onclick="StudyOS.navigate('subject-detail', {subjectId:'${e(d.next_lecture.subject_id)}'})">فتح المادة</button>
                      </div>
                    </div>`
                  : `<p class="muted">أنهيت جميع المحاضرات المسجلة حاليًا.</p>`
              }
            </div>
          </div>

          <div class="stack-md">
            <div class="card">
              <div class="card-header"><h3 class="card-title">الحصص الأكاديمية اليوم</h3></div>
              ${
                d.upcoming_classes.length
                  ? `<div class="stack-sm">${d.upcoming_classes
                      .map(
                        (c) => `<div class="row-between card-soft" style="padding:10px 12px;border-radius:10px;">
                          <strong>${e(c.subject_name)}</strong>
                          <span class="pill pill-accent">${e(c.start_time)} – ${e(c.end_time)}</span>
                        </div>`
                      )
                      .join("")}</div>`
                  : `<p class="muted">لا توجد حصص أكاديمية ثابتة اليوم.</p>`
              }
              <p class="muted-xs" style="margin-top:10px;">الحصص الثابتة محمية تلقائيًا ولا يضع محرك الجدولة أي مهمة فوقها.</p>
            </div>

            ${
              d.prayers
                ? `<div class="card">
                    <div class="card-header">
                      <h3 class="card-title">مواقيت الصلاة اليوم</h3>
                      <span class="muted-xs">${e(d.prayers.method_label_ar)}</span>
                    </div>
                    <div class="stack-sm">
                      ${d.prayers.prayers
                        .filter((x) => x.is_fard)
                        .map((x) => `<div class="row-between"><span>${e(x.name_ar)}</span><strong>${e(x.time)}</strong></div>`)
                        .join("")}
                    </div>
                  </div>`
                : ""
            }

            <div class="card">
              <div class="card-header"><h3 class="card-title">تنبيهات مهمة</h3></div>
              <div class="stack-sm">
                ${
                  d.notifications.length
                    ? d.notifications.map((n) => `<div class="muted-xs">• <strong>${e(n.title)}:</strong> ${e(n.body)}</div>`).join("")
                    : `<p class="muted-xs">لا توجد تنبيهات جديدة.</p>`
                }
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  // ---------- 2. DASHBOARD ----------
  async function renderDashboard(root) {
    const [today, analytics, subjects] = await Promise.all([
      StudyOS.api("/api/today"),
      StudyOS.api("/api/analytics"),
      StudyOS.api("/api/subjects"),
    ]);
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="stack-lg">
        <div class="grid-4">
          <div class="card"><div class="kpi-value">${analytics.actual_focus_hours} س</div><div class="kpi-label">إجمالي ساعات التركيز الفعلية</div></div>
          <div class="card"><div class="kpi-value">${analytics.completed_lectures}</div><div class="kpi-label">محاضرات مكتملة (مشاهدة + واجب)</div></div>
          <div class="card"><div class="kpi-value">${analytics.backlog_remaining}</div><div class="kpi-label">محاضرات التراكمات المتبقية</div></div>
          <div class="card"><div class="kpi-value">${analytics.streak.current_streak} يوم</div><div class="kpi-label">سلسلة الالتزام الحالية</div></div>
        </div>
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">ملخص المواد الدراسية الـ 8</h3>
            <button class="btn btn-sm" onclick="StudyOS.navigate('subjects')">إدارة المواد</button>
          </div>
          <div class="grid-4">
            ${subjects
              .map(
                (s) => `
              <div class="card card-soft" style="cursor:pointer;border-right:4px solid ${e(s.color)};" onclick="StudyOS.navigate('subject-detail',{subjectId:'${e(s.id)}'})">
                <strong>${e(s.name)}</strong>
                <div class="muted-xs" style="margin:6px 0;">متراكم: ${s.backlog_lectures} • مكتمل: ${s.completed_lectures}/${s.total_lectures}</div>
                <div class="progress-track"><div class="progress-fill" style="width:${s.completion_pct}%;background:${e(s.color)};"></div></div>
              </div>`
              )
              .join("")}
          </div>
        </div>
        <div class="card">
          <div class="card-header"><h3 class="card-title">اقتباس اليوم الهادئ</h3></div>
          <p style="margin:0 0 6px;font-size:16px;">«${e(today.motivation.quote)}»</p>
          <span class="muted-xs">المصدر: ${e(today.motivation.source)}</span>
        </div>
      </div>
    `;
  }

  // ---------- 3. SMART SCHEDULE ----------
  async function renderSchedule(root, viewMode = "day") {
    const todayStr = new Date().toISOString().slice(0, 10);
    const endDate = new Date(Date.now() + (viewMode === "month" ? 30 : viewMode === "week" ? 6 : 0) * 86400000).toISOString().slice(0, 10);
    const [tasks, cap, subjects] = await Promise.all([
      StudyOS.api(`/api/tasks?start_date=${todayStr}&end_date=${endDate}`),
      StudyOS.api(`/api/schedule/capacity?target_date=${todayStr}`),
      StudyOS.api("/api/subjects"),
    ]);
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="stack-lg">
        <div class="card">
          <div class="row-between">
            <div class="row">
              <button class="btn btn-sm ${viewMode === "day" ? "btn-primary" : ""}" onclick="StudyOSPages.renderScheduleView('day')">اليوم</button>
              <button class="btn btn-sm ${viewMode === "week" ? "btn-primary" : ""}" onclick="StudyOSPages.renderScheduleView('week')">الأسبوع</button>
              <button class="btn btn-sm ${viewMode === "month" ? "btn-primary" : ""}" onclick="StudyOSPages.renderScheduleView('month')">الشهر</button>
              <button class="btn btn-sm ${viewMode === "list" ? "btn-primary" : ""}" onclick="StudyOSPages.renderScheduleView('list')">قائمة</button>
            </div>
            <div class="row">
              <button class="btn btn-primary btn-sm" onclick="StudyOSPages.replanDay('${todayStr}','daily')">توليد جدول اليوم</button>
              <button class="btn btn-sm" onclick="StudyOSPages.replanDay('${todayStr}','weekly')">خطة الأسبوع</button>
              <button class="btn btn-sm" onclick="StudyOSPages.replanDay('${todayStr}','rescue')">خطة إنقاذ التراكمات</button>
              <button class="btn btn-sm" onclick="StudyOSPages.undoSchedule()">↶ تراجع عن آخر تعديل</button>
              <button class="btn btn-secondary btn-sm" onclick="StudyOSPages.openAddTaskModal()">+ إضافة مهمة</button>
            </div>
          </div>
          <div class="row-between" style="margin-top:14px;padding-top:12px;border-top:1px solid var(--border);">
            <span class="muted-xs">الوقت المتاح الفعلي اليوم: <strong>${cap.usable_study_minutes} د</strong> (بعد الحصص والصلاة والراحة والهامش ${cap.buffer_minutes} د) • المخطط: <strong>${cap.planned_minutes} د</strong></span>
            ${
              cap.deficit_minutes > 0
                ? `<span class="pill pill-danger">عجز وقت: ${cap.deficit_minutes} دقيقة — يُنصح بتأجيل مهمة لغدٍ</span>`
                : `<span class="pill pill-ok">السعة متوازنة وقابلة للتنفيذ</span>`
            }
          </div>
        </div>

        <div class="card">
          <div class="stack-sm">
            ${
              tasks.length
                ? tasks
                    .map(
                      (t) => `
              <div class="task-item ${t.status === "completed" ? "completed" : ""}" draggable="true">
                <div class="row" style="align-items:flex-start;">
                  <span class="task-color-dot" style="background:${e(t.subject_color || "#2E5A78")}"></span>
                  <div>
                    <strong>${e(t.title)}</strong>
                    <div class="muted-xs">
                      ${e(t.subject_name || "عام")} • ${e(TASK_TYPE_AR[t.task_type] || t.task_type)} • ${e(t.scheduled_date)}
                      ${t.start_time ? `• ${e(t.start_time)}–${e(t.end_time)}` : "• وقت مرن"} • ${t.expected_minutes} د
                    </div>
                  </div>
                </div>
                <div class="row">
                  ${statusPill(t.status)}
                  ${t.status !== "completed" ? `<button class="btn btn-primary btn-sm" onclick="StudyOS.startFocusTimer({taskId:'${e(t.id)}',taskTitle:'${e(t.title)}',minutes:${t.expected_minutes}})">ابدأ</button>` : ""}
                  ${t.status !== "completed" ? `<button class="btn btn-secondary btn-sm" onclick="StudyOSPages.completeTask('${e(t.id)}')">إنجاز</button>` : ""}
                  <button class="btn btn-sm" onclick="StudyOSPages.openPostponeModal('${e(t.id)}')">تأجيل</button>
                  <button class="btn btn-sm" onclick="StudyOSPages.splitTask('${e(t.id)}')">تقسيم</button>
                  <button class="btn btn-sm" onclick="StudyOSPages.duplicateTask('${e(t.id)}')">تكرار</button>
                  <button class="btn btn-danger btn-sm" onclick="StudyOSPages.deleteTask('${e(t.id)}')">حذف</button>
                </div>
              </div>`
                    )
                    .join("")
                : `<div class="empty-state">لا توجد مهام في هذا النطاق. اضغط «توليد جدول اليوم» أو «إضافة مهمة».</div>`
            }
          </div>
        </div>
      </div>
    `;
    window._cachedSubjects = subjects;
  }

  // ---------- 4. CALENDAR & FIXED CLASSES ----------
  async function renderCalendar(root) {
    const classes = await StudyOS.api("/api/classes");
    const e = StudyOS.esc;
    // Display week starting Saturday (5, 6, 0, 1, 2, 3, 4)
    const order = [5, 6, 0, 1, 2, 3, 4];
    root.innerHTML = `
      <div class="stack-lg">
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">الجدول الأسبوعي للحصص الأكاديمية الثابتة (13 حصة)</h3>
            <span class="pill pill-accent">محمية ضد التعارض تلقائيًا</span>
          </div>
          <div class="grid-3">
            ${order
              .map((dow) => {
                const dayClasses = classes.filter((c) => c.day_of_week === dow);
                return `
                  <div class="card card-soft">
                    <h4 style="margin:0 0 10px;">${DAYS_AR[dow]}</h4>
                    ${
                      dow === 4
                        ? `<p class="muted-xs">لا توجد حصص أكاديمية.<br><strong>المذاكرة: 07:00 – 11:00 صباحًا</strong><br>بقية اليوم إجازة وراحة.</p>`
                        : dayClasses.length
                        ? `<div class="stack-sm">${dayClasses
                            .map(
                              (c) => `<div class="row-between" style="background:var(--surface);padding:9px 11px;border-radius:9px;border-right:3px solid ${e(c.subject_color || "#2E5A78")};">
                                <span><strong>${e(c.subject_name)}</strong></span>
                                <span class="muted-xs">${e(c.start_time)} – ${e(c.end_time)}</span>
                              </div>`
                            )
                            .join("")}</div>`
                        : `<p class="muted-xs">لا توجد حصص مسجلة.</p>`
                    }
                  </div>`;
              })
              .join("")}
          </div>
        </div>
      </div>
    `;
  }

  // ---------- 5. SUBJECTS ----------
  async function renderSubjects(root) {
    const subjects = await StudyOS.api("/api/subjects");
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="grid-2">
        ${subjects
          .map(
            (s) => `
          <div class="card" style="border-right:5px solid ${e(s.color)};cursor:pointer;" onclick="StudyOS.navigate('subject-detail',{subjectId:'${e(s.id)}'})">
            <div class="row-between">
              <h3 class="card-title">${e(s.name)}</h3>
              <span class="pill">${s.completion_pct}%</span>
            </div>
            <div class="row" style="margin:10px 0;">
              <span class="pill pill-warn">متراكمة: ${s.backlog_lectures}</span>
              <span class="pill pill-ok">مكتملة: ${s.completed_lectures}</span>
              <span class="pill">متبقية: ${s.remaining_lectures}</span>
              ${s.is_daily_habit ? `<span class="pill pill-accent">عادة يومية: ${s.daily_habit_minutes} د</span>` : ""}
              ${s.is_math ? `<span class="pill pill-accent">مسائل محلولة: ${s.total_problems_solved}</span>` : ""}
            </div>
            <div class="progress-track"><div class="progress-fill" style="width:${s.completion_pct}%;background:${e(s.color)};"></div></div>
            <div class="muted-xs" style="margin-top:8px;">وقت المشاهدة الفعلي: ${s.total_watch_minutes} د • وقت الحل: ${s.total_homework_minutes} د</div>
          </div>`
          )
          .join("")}
      </div>
    `;
  }

  // ---------- 6. SUBJECT DETAIL ----------
  async function renderSubjectDetail(root) {
    const sid = StudyOS.state.selectedSubjectId;
    if (!sid) return StudyOS.navigate("subjects");
    const data = await StudyOS.api(`/api/subjects/${sid}`);
    const s = data.subject;
    const st = data.stats;
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="stack-lg">
        <div class="card">
          <div class="row-between">
            <div>
              <button class="btn btn-ghost btn-sm" onclick="StudyOS.navigate('subjects')">→ العودة للمواد</button>
              <h2 style="margin:6px 0 4px;">${e(s.name)}</h2>
              <div class="muted-xs">إجمالي المحاضرات: ${st.total_lectures} • المكتملة: ${st.completed_lectures} • المتراكمة: ${st.backlog_lectures} • نسبة الإنجاز: ${st.completion_pct}%</div>
            </div>
            <button class="btn btn-primary" onclick="StudyOSPages.openAddLectureModal('${e(s.id)}','${e(s.name)}')">+ إضافة محاضرة جديدة</button>
          </div>
        </div>
        <div class="card">
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>المحاضرة</th>
                  <th>اسم الدرس</th>
                  <th>النوع</th>
                  <th>المشاهدة</th>
                  <th>الواجب</th>
                  ${s.is_math ? "<th>مسائل محلولة</th>" : ""}
                  <th>الحالة</th>
                  <th>إجراءات</th>
                </tr>
              </thead>
              <tbody>
                ${
                  data.lectures.length
                    ? data.lectures
                        .map(
                          (l) => `
                  <tr>
                    <td><strong>${e(l.full_title)}</strong></td>
                    <td>${e(l.lesson_name || "— قابل للتعديل")}</td>
                    <td>${l.lecture_type === "new" ? "جديدة (1.5x)" : "قديمة (2x)"}</td>
                    <td>${l.actual_watch_minutes}/${l.expected_watch_minutes} د</td>
                    <td>${l.actual_homework_minutes}/${l.expected_homework_minutes} د (${l.homework_completion_pct}%)</td>
                    ${s.is_math ? `<td>${l.problems_solved}</td>` : ""}
                    <td>${statusPill(l.status)}</td>
                    <td>
                      <div class="row">
                        ${l.status === "not_started" || l.status === "watching" ? `<button class="btn btn-sm" onclick="StudyOSPages.markWatched('${e(l.id)}')">تمت المشاهدة</button>` : ""}
                        ${l.status !== "completed" ? `<button class="btn btn-secondary btn-sm" onclick="StudyOSPages.completeLectureHw('${e(l.id)}')">إتمام الواجب</button>` : ""}
                        <button class="btn btn-sm" onclick="StudyOSPages.openEditLectureModal('${e(l.id)}','${e(l.lesson_name)}',${l.problems_solved},'${e(l.review_problems)}')">تعديل</button>
                      </div>
                    </td>
                  </tr>`
                        )
                        .join("")
                    : `<tr><td colspan="8" class="empty-state">لا توجد محاضرات مسجلة لهذه المادة بعد.</td></tr>`
                }
              </tbody>
            </table>
          </div>
        </div>
      </div>
    `;
  }

  // ---------- 7. LECTURES ----------
  async function renderLectures(root) {
    const lectures = await StudyOS.api("/api/lectures");
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">جميع المحاضرات (${lectures.length})</h3>
          <span class="muted-xs">المشاهدة وحل الواجب مرحلتان منفصلتان</span>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>المحاضرة</th><th>المادة</th><th>النوع</th><th>المشاهدة المتوقعة</th><th>الواجب</th><th>الحالة</th><th>إجراء</th></tr></thead>
            <tbody>
              ${lectures
                .map(
                  (l) => `<tr>
                    <td><strong>${e(l.full_title)}</strong></td>
                    <td>${e(l.subject_name)}</td>
                    <td>${l.lecture_type === "new" ? "جديدة 1.5x" : "قديمة 2x"}</td>
                    <td>${l.expected_watch_minutes} د</td>
                    <td>${l.expected_homework_minutes} د (${l.homework_mode === "full" ? "كامل" : "نصف"})</td>
                    <td>${statusPill(l.status)}</td>
                    <td><button class="btn btn-sm" onclick="StudyOS.navigate('subject-detail',{subjectId:'${e(l.subject_id)}'})">إدارة</button></td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  // ---------- 8. BACKLOG ----------
  async function renderBacklog(root) {
    const [subjects, oldLectures] = await Promise.all([
      StudyOS.api("/api/subjects"),
      StudyOS.api("/api/lectures?lecture_type=old"),
    ]);
    const remaining = oldLectures.filter((l) => l.status !== "completed");
    const e = StudyOS.esc;
    const todayStr = new Date().toISOString().slice(0, 10);
    root.innerHTML = `
      <div class="stack-lg">
        <div class="card row-between">
          <div>
            <h2 style="margin:0 0 4px;">إجمالي التراكمات المتبقية: ${remaining.length} محاضرة</h2>
            <p class="muted" style="margin:0;">المحاضرات القديمة تُشاهد بسرعة 2x مع نصف الواجب (والرياضيات فهم وحل كامل).</p>
          </div>
          <button class="btn btn-primary" onclick="StudyOSPages.replanDay('${todayStr}','rescue')">توليد خطة إنقاذ التراكمات</button>
        </div>
        <div class="grid-4">
          ${subjects
            .filter((s) => s.backlog_lectures > 0)
            .map(
              (s) => `<div class="card" style="cursor:pointer;" onclick="StudyOS.navigate('subject-detail',{subjectId:'${e(s.id)}'})">
                <strong>${e(s.name)}</strong>
                <div class="kpi-value" style="margin-top:8px;color:${e(s.color)}">${s.backlog_lectures}</div>
                <div class="kpi-label">محاضرة قديمة متبقية</div>
              </div>`
            )
            .join("")}
        </div>
      </div>
    `;
  }

  // ---------- 9. FOCUS ROOM ----------
  async function renderFocus(root) {
    const [sessions, today] = await Promise.all([
      StudyOS.api("/api/focus/sessions?limit=15"),
      StudyOS.api("/api/today"),
    ]);
    const t = StudyOS.state.timer;
    const e = StudyOS.esc;
    const clockStr = t.mode === "stopwatch" ? StudyOS.formatMMSS(t.elapsedSeconds) : StudyOS.formatMMSS(t.remainingSeconds);

    root.innerHTML = `
      <div class="grid-main-side">
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">المؤقت الذكي — ${e(t.taskTitle || "اختر وضع الجلسة")}</h3>
            <span class="pill pill-accent">${t.running ? "يعمل الآن" : "جاهز"}</span>
          </div>
          <div id="focus-timer-clock" class="timer-display">${clockStr}</div>
          <div class="row" style="justify-content:center;margin-bottom:18px;">
            <button class="btn btn-sm" onclick="StudyOS.startFocusTimer({minutes:25,mode:'pomodoro',timerType:'focus',taskTitle:'بومودورو 25 دقيقة'})">بومودورو 25 د</button>
            <button class="btn btn-sm" onclick="StudyOS.startFocusTimer({minutes:60,mode:'custom',timerType:'homework',taskTitle:'جلسة رياضيات طويلة 60 د'})">رياضيات 60 د</button>
            <button class="btn btn-sm" onclick="StudyOS.startFocusTimer({minutes:90,mode:'custom',timerType:'lecture',taskTitle:'مشاهدة محاضرة 90 د'})">محاضرة 90 د</button>
            <button class="btn btn-sm" onclick="StudyOS.startFocusTimer({minutes:10,mode:'countdown',timerType:'break',taskTitle:'استراحة قصيرة'})">استراحة 10 د</button>
            <button class="btn btn-sm" onclick="StudyOS.startFocusTimer({minutes:60,mode:'stopwatch',timerType:'free',taskTitle:'مؤقت تصاعدي حر'})">مؤقت تصاعدي</button>
          </div>
          <div class="row" style="justify-content:center;">
            <button id="focus-pause-btn" class="btn btn-primary" onclick="StudyOS.togglePauseTimer()">${t.running ? "إيقاف مؤقت" : "استئناف"}</button>
            <button class="btn btn-secondary" onclick="StudyOS.finishFocusTimer(true)">حفظ وإنهاء وإكمال المهمة</button>
            <button class="btn" onclick="StudyOS.finishFocusTimer(false)">إيقاف وحفظ الوقت فقط</button>
          </div>
          <p class="muted-xs" style="text-align:center;margin-top:14px;">لإظهار المؤقت عائمًا فوق الفيديوهات في وضع Full Screen على Windows، شغّل تطبيق سطح المكتب المرفق (Tauri Floating Timer).</p>
        </div>

        <div class="card">
          <div class="card-header"><h3 class="card-title">سجل جلسات التركيز الفعلية</h3></div>
          <div class="stack-sm">
            ${
              sessions.length
                ? sessions
                    .map(
                      (s) => `<div class="row-between card-soft" style="padding:10px 12px;border-radius:10px;">
                        <div>
                          <strong>${e(s.task_title || s.subject_name || "جلسة تركيز")}</strong>
                          <div class="muted-xs">${e(s.started_at.slice(0, 16).replace("T", " "))} • ${e(s.source)}</div>
                        </div>
                        <span class="pill pill-ok">${Math.max(1, Math.round(s.actual_seconds / 60))} د</span>
                      </div>`
                    )
                    .join("")
                : `<p class="muted">لم تُسجّل جلسات تركيز بعد. ابدأ أول جلسة الآن!</p>`
            }
          </div>
        </div>
      </div>
    `;
  }

  // ---------- 10. AI COMPANION PAGE ----------
  async function renderAI(root) {
    root.innerHTML = `
      <div class="card stack-md" style="height:calc(100vh - 150px);">
        <div class="row-between">
          <div>
            <h3 class="card-title">المساعد الدراسي الذكي — مدربك الشخصي</h3>
            <span class="muted-xs">يفهم بياناتك الحقيقية من قاعدة البيانات وينفذ تعديلات الجدول والمحاضرات بأمان</span>
          </div>
          <button class="btn btn-sm" onclick="StudyOSPages.undoSchedule()">↶ تراجع عن آخر تعديل</button>
        </div>
        <div class="row">
          ${StudyOS.QUICK_AI_PROMPTS.map((q) => `<button class="btn btn-sm" onclick="StudyOS.sendAiMessage('${q}')">${q}</button>`).join("")}
        </div>
        <div id="ai-page-messages" class="ai-messages" style="border:1px solid var(--border);border-radius:12px;"></div>
        <form id="ai-page-form" class="ai-input-bar" style="padding:0;border:none;">
          <input type="text" id="ai-page-input" placeholder="مثال: نزلت محاضرة جديدة في الفيزياء مدتها 3 ساعات ونصف..." />
          <button type="submit" class="btn btn-primary">إرسال</button>
        </form>
      </div>
    `;
    StudyOS.renderAiMessages("ai-page-messages");
    document.getElementById("ai-page-form").onsubmit = (e) => {
      e.preventDefault();
      const inp = document.getElementById("ai-page-input");
      const val = inp.value;
      inp.value = "";
      StudyOS.sendAiMessage(val);
    };
  }

  // ---------- 11. ANALYTICS ----------
  async function renderAnalytics(root) {
    const a = await StudyOS.api("/api/analytics");
    const e = StudyOS.esc;
    const maxMin = Math.max(30, ...a.daily_trend.map((d) => d.focus_minutes));
    root.innerHTML = `
      <div class="stack-lg">
        <div class="grid-4">
          <div class="card"><div class="kpi-value">${a.total_study_hours} س</div><div class="kpi-label">إجمالي ساعات المذاكرة</div></div>
          <div class="card"><div class="kpi-value">${a.actual_focus_hours} س</div><div class="kpi-label">وقت التركيز الفعلي</div></div>
          <div class="card"><div class="kpi-value">${a.commitment_rate_pct}%</div><div class="kpi-label">معدل الالتزام</div></div>
          <div class="card"><div class="kpi-value">${a.backlog_cleared} / ${a.backlog_cleared + a.backlog_remaining}</div><div class="kpi-label">التراكمات المنجزة</div></div>
        </div>
        <div class="grid-2">
          <div class="card">
            <h3 class="card-title" style="margin-bottom:14px;">تطور التركيز خلال آخر 7 أيام (دقائق)</h3>
            <div style="display:flex;align-items:flex-end;gap:12px;height:180px;padding-top:16px;">
              ${a.daily_trend
                .map(
                  (d) => `<div style="flex:1;display:flex;flex-direction:column;align-items:center;gap:6px;height:100%;justify-content:flex-end;">
                    <span class="muted-xs">${d.focus_minutes}</span>
                    <div style="width:100%;max-width:36px;height:${Math.max(6, (d.focus_minutes / maxMin) * 120)}px;background:var(--primary);border-radius:8px 8px 3px 3px;"></div>
                    <span class="muted-xs">${d.date.slice(5)}</span>
                  </div>`
                )
                .join("")}
            </div>
          </div>
          <div class="card">
            <h3 class="card-title" style="margin-bottom:14px;">توزيع الساعات والمحاضرات حسب المادة</h3>
            <div class="stack-sm">
              ${a.hours_by_subject
                .map(
                  (s) => `<div class="row-between">
                    <span>${e(s.name)}</span>
                    <span class="muted-xs">${s.hours} س • ${s.completed_lectures}/${s.total_lectures} محاضرة</span>
                  </div>`
                )
                .join("")}
            </div>
          </div>
        </div>
      </div>
    `;
  }

  // ---------- 12. WEEKLY REVIEW ----------
  async function renderWeeklyReview(root) {
    const r = await StudyOS.api("/api/weekly-report");
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="stack-md">
        <div class="card">
          <h3 class="card-title">التقرير الأسبوعي (${e(r.period.from)} ← ${e(r.period.to)})</h3>
          <p class="muted">تقرير مبني حصريًا على سجلاتك الفعلية دون افتراض أو اختلاق أسباب.</p>
        </div>
        <div class="grid-2">
          <div class="card">
            <h4 style="margin-top:0;">1. ماذا أنجزت؟ (${r["1_accomplished"].length})</h4>
            ${r["1_accomplished"].length ? r["1_accomplished"].map((t) => `<div class="muted-xs">✓ ${e(t.title)} (${e(t.scheduled_date)})</div>`).join("") : `<p class="muted-xs">لم تُسجّل مهام مكتملة بعد هذا الأسبوع.</p>`}
          </div>
          <div class="card">
            <h4 style="margin-top:0;">2. ماذا لم تنجز؟ (${r["2_not_accomplished"].length})</h4>
            ${r["2_not_accomplished"].length ? r["2_not_accomplished"].map((t) => `<div class="muted-xs">• ${e(t.title)} (${e(t.scheduled_date)})</div>`).join("") : `<p class="muted-xs">لا توجد مهام متبقية.</p>`}
          </div>
          <div class="card">
            <h4 style="margin-top:0;">3. ساعات المذاكرة • 4. أكثر المواد وقتًا</h4>
            <p><strong>${r["3_study_hours"]} ساعة</strong> تركيز مسجلة.</p>
            ${r["4_top_subjects"].length ? r["4_top_subjects"].map((s) => `<div class="muted-xs">• ${e(s.name)}: ${s.minutes} دقيقة</div>`).join("") : `<p class="muted-xs">ابدأ جلسات التركيز لظهور التوزيع.</p>`}
          </div>
          <div class="card">
            <h4 style="margin-top:0;">5. أسباب التأخير المسجلة</h4>
            ${r["5_recorded_delay_reasons"].map((d) => `<div class="muted-xs">• ${e(d.task)}: ${e(d.reason)}</div>`).join("")}
          </div>
        </div>
        <div class="grid-2">
          <div class="card">
            <h4 style="margin-top:0;">6. الأولويات القادمة</h4>
            ${r["6_upcoming_priorities"].map((p) => `<div class="muted-xs">• ${e(p)}</div>`).join("")}
          </div>
          <div class="card">
            <h4 style="margin-top:0;">7. التعديلات المقترحة للأسبوع القادم</h4>
            ${r["7_suggested_adjustments"].map((a) => `<div class="muted-xs">• ${e(a)}</div>`).join("")}
          </div>
        </div>
      </div>
    `;
  }

  // ---------- 13. QURAN & AZKAR ----------
  async function renderSpiritual(root) {
    const s = await StudyOS.api("/api/spiritual");
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="stack-lg">
        <div class="grid-2">
          <div class="card stack-md">
            <div class="row-between">
              <h3 class="card-title">الورد القرآني اليومي</h3>
              <span class="pill pill-ok">${s.quran_pages_today} / ${s.quran_goal_pages} صفحات اليوم</span>
            </div>
            <div class="progress-track"><div class="progress-fill secondary" style="width:${Math.min(100, (s.quran_pages_today / Math.max(1, s.quran_goal_pages)) * 100)}%"></div></div>
            <form id="quran-log-form" class="row">
              <input type="number" id="quran-pages-inp" min="1" value="2" style="width:90px;" />
              <input type="text" id="quran-surah-inp" placeholder="اسم السورة (اختياري)" style="flex:1;" />
              <button type="submit" class="btn btn-secondary">تسجيل القراءة</button>
            </form>
          </div>
          <div class="card stack-sm">
            <h3 class="card-title">آيات للطمأنينة</h3>
            ${s.verses
              .slice(0, 4)
              .map(
                (v) => `<div>
                  <div class="quran-verse">${e(v.text)}</div>
                  <div class="muted-xs" style="margin-top:4px;text-align:left;">${e(v.surah)} — الآية ${v.ayah}</div>
                </div>`
              )
              .join("")}
          </div>
        </div>

        <div class="grid-2">
          ${Object.entries(s.azkar)
            .map(
              ([catKey, cat]) => `
            <div class="card stack-sm">
              <h3 class="card-title">${e(cat.title_ar)}</h3>
              ${cat.items
                .map((item) => {
                  const prog = s.azkar_progress_today[`${catKey}:${item.key}`];
                  const done = prog ? prog.count_done : 0;
                  return `<div class="card-soft" style="padding:12px;border-radius:10px;">
                    <div style="font-size:14.5px;margin-bottom:6px;">${e(item.text)}</div>
                    <div class="row-between">
                      <span class="muted-xs">${e(item.source)}</span>
                      <button class="btn btn-sm ${done >= item.count ? "btn-secondary" : ""}" onclick="StudyOSPages.incrementZekr('${catKey}','${item.key}',${done + 1},${item.count})">${done} / ${item.count}</button>
                    </div>
                  </div>`;
                })
                .join("")}
            </div>`
            )
            .join("")}
        </div>
      </div>
    `;
    document.getElementById("quran-log-form").onsubmit = async (ev) => {
      ev.preventDefault();
      await StudyOS.api("/api/spiritual/quran", {
        method: "POST",
        body: JSON.stringify({
          pages_read: Number(document.getElementById("quran-pages-inp").value),
          surah_name: document.getElementById("quran-surah-inp").value,
        }),
      });
      StudyOS.toast("تم تسجيل ورد القرآن بنجاح.");
      renderSpiritual(root);
    };
  }

  // ---------- 14. PRAYER TIMES ----------
  async function renderPrayers(root) {
    const p = await StudyOS.api("/api/prayers");
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="grid-main-side">
        <div class="card stack-md">
          <div class="row-between">
            <div>
              <h3 class="card-title">مواقيت الصلاة — ${e(p.settings.city)} (${e(p.settings.timezone)})</h3>
              <div class="muted-xs">المصدر: ${e(p.calculation.source)} • الطريقة: ${e(p.calculation.method_label_ar)}</div>
            </div>
            <span class="pill pill-accent">${e(p.calculation.date)}</span>
          </div>
          <div class="stack-sm">
            ${p.calculation.prayers
              .map(
                (pr) => `<div class="row-between task-item">
                  <div><strong>${e(pr.name_ar)}</strong> <span class="muted-xs">${pr.is_fard ? "فرض" : ""}</span></div>
                  <div class="row">
                    <strong style="font-size:17px;">${e(pr.time)}</strong>
                    ${
                      pr.is_fard
                        ? `<button class="btn btn-sm ${pr.log_status === "completed" ? "btn-secondary" : ""}" onclick="StudyOSPages.logPrayer('${e(p.calculation.date)}','${e(pr.key)}','${e(pr.time)}','completed')">تمت</button>`
                        : ""
                    }
                  </div>
                </div>`
              )
              .join("")}
          </div>
        </div>
        <div class="card stack-md">
          <h3 class="card-title">إعدادات الموقع وطريقة الحساب</h3>
          <label class="field">
            <span>اختر مدينة جاهزة</span>
            <select id="prayer-city-select">
              ${p.preset_cities.map((c, i) => `<option value="${i}" ${c.city === p.settings.city ? "selected" : ""}>${e(c.label_ar)}</option>`).join("")}
            </select>
          </label>
          <label class="field">
            <span>طريقة الحساب</span>
            <select id="prayer-method-select">
              ${Object.entries(p.methods).map(([k, v]) => `<option value="${k}" ${k === p.settings.calculation_method ? "selected" : ""}>${e(v.label_ar)}</option>`).join("")}
            </select>
          </label>
          <button class="btn btn-primary" id="save-prayer-settings-btn">حفظ وتحديث المواقيت</button>
        </div>
      </div>
    `;
    document.getElementById("save-prayer-settings-btn").onclick = async () => {
      const city = p.preset_cities[Number(document.getElementById("prayer-city-select").value)];
      const method = document.getElementById("prayer-method-select").value;
      await StudyOS.api("/api/prayers/settings", {
        method: "PATCH",
        body: JSON.stringify({
          country: city.country,
          city: city.city,
          latitude: city.lat,
          longitude: city.lng,
          timezone: city.tz,
          calculation_method: method,
        }),
      });
      StudyOS.toast("تم تحديث مواقيت الصلاة حسب موقعك.");
      renderPrayers(root);
    };
  }

  // ---------- 15. NOTIFICATIONS ----------
  async function renderNotifications(root) {
    const items = await StudyOS.api("/api/notifications");
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="card stack-sm">
        <h3 class="card-title">مركز الإشعارات</h3>
        ${
          items.length
            ? items
                .map(
                  (n) => `<div class="task-item">
                    <div>
                      <strong>${e(n.title)}</strong> ${n.is_important ? `<span class="pill pill-warn">مهم</span>` : ""}
                      <div class="muted-xs">${e(n.body)}</div>
                    </div>
                    <div class="row">
                      ${n.linked_route ? `<button class="btn btn-sm" onclick="StudyOS.navigate('${e(n.linked_route)}')">فتح</button>` : ""}
                      ${!n.is_read ? `<button class="btn btn-sm" onclick="StudyOSPages.readNotif('${e(n.id)}')">تمت القراءة</button>` : `<span class="muted-xs">مقروء</span>`}
                    </div>
                  </div>`
                )
                .join("")
            : `<div class="empty-state">لا توجد إشعارات حاليًا.</div>`
        }
      </div>
    `;
  }

  // ---------- 16. ACHIEVEMENTS ----------
  async function renderAchievements(root) {
    const data = await StudyOS.api("/api/achievements");
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="stack-lg">
        <div class="card row-between">
          <div>
            <h3 class="card-title">سلسلة الالتزام: ${data.streak.current_streak} يوم • إجمالي الأيام النشطة: ${data.streak.total_active_days}</h3>
            <p class="muted" style="margin:6px 0 0;">${e(data.streak.gentle_return_message)}</p>
          </div>
          <span class="pill pill-ok">بدون عقاب عند الانقطاع</span>
        </div>
        <div class="grid-3">
          ${data.achievements
            .map(
              (a) => `<div class="card ${a.unlocked ? "" : "card-soft"}">
                <div class="row-between">
                  <strong>${e(a.title)}</strong>
                  <span class="pill ${a.unlocked ? "pill-ok" : ""}">${a.unlocked ? "مفتوحة ✓" : `${a.current_value}/${a.target_value}`}</span>
                </div>
                <p class="muted-xs" style="margin:8px 0;">${e(a.description)}</p>
                <div class="progress-track"><div class="progress-fill secondary" style="width:${Math.min(100, (a.current_value / Math.max(1, a.target_value)) * 100)}%"></div></div>
              </div>`
            )
            .join("")}
        </div>
      </div>
    `;
  }

  // ---------- 17. SETTINGS ----------
  async function renderSettings(root) {
    const s = await StudyOS.api("/api/settings");
    const p = s.preferences;
    const e = StudyOS.esc;
    root.innerHTML = `
      <div class="grid-2">
        <form id="prefs-form" class="card stack-md">
          <h3 class="card-title">إعدادات النوم والجدول والمظهر</h3>
          <div class="grid-2">
            <label class="field"><span>بداية النوم</span><input type="time" id="p-sleep-start" value="${e(p.sleep_start)}" /></label>
            <label class="field"><span>الاستيقاظ</span><input type="time" id="p-sleep-end" value="${e(p.sleep_end)}" /></label>
            <label class="field"><span>بداية مذاكرة الجمعة</span><input type="time" id="p-fri-start" value="${e(p.friday_study_start)}" /></label>
            <label class="field"><span>نهاية مذاكرة الجمعة</span><input type="time" id="p-fri-end" value="${e(p.friday_study_end)}" /></label>
            <label class="field"><span>هامش التأخير اليومي (د)</span><input type="number" id="p-buffer" value="${p.buffer_minutes_per_day}" /></label>
            <label class="field"><span>الاستراحة بين الجلسات (د)</span><input type="number" id="p-break" value="${p.break_between_sessions_minutes}" /></label>
          </div>
          <label class="field">
            <span>المظهر</span>
            <select id="p-theme">
              <option value="system" ${p.theme === "system" ? "selected" : ""}>تلقائي حسب النظام</option>
              <option value="light" ${p.theme === "light" ? "selected" : ""}>الوضع الفاتح الهادئ</option>
              <option value="dark" ${p.theme === "dark" ? "selected" : ""}>الوضع الليلي العميق</option>
            </select>
          </label>
          <label class="row"><input type="checkbox" id="p-reduce-motion" style="width:auto;" ${p.reduce_motion ? "checked" : ""} /><span>تقليل الحركة (Reduce Motion)</span></label>
          <button type="submit" class="btn btn-primary">حفظ الإعدادات</button>
        </form>

        <div class="stack-md">
          <div class="card">
            <h3 class="card-title">حالة مزود الذكاء الاصطناعي</h3>
            <p class="muted-xs">المزود النشط: <strong>${e(s.ai_status.provider)}</strong> • ربط خارجي عبر الخادم: <strong>${s.ai_status.external_configured ? "مُفعّل" : "يعمل بالمدرب المحلي المدمج"}</strong></p>
            <p class="muted-xs">تُحفظ جميع مفاتيح API في ملف .env على الخادم فقط ولا تصل أبدًا للمتصفح.</p>
          </div>
          <div class="card">
            <h3 class="card-title">سجل النشاط الأخير</h3>
            <div class="stack-sm">
              ${s.recent_activity.length ? s.recent_activity.slice(0, 8).map((a) => `<div class="muted-xs">• [${e(a.actor)}] ${e(a.action)} — ${e(a.created_at.slice(0, 16).replace("T", " "))}</div>`).join("") : `<p class="muted-xs">لا توجد تعديلات مسجلة بعد.</p>`}
            </div>
          </div>
        </div>
      </div>
    `;
    document.getElementById("prefs-form").onsubmit = async (ev) => {
      ev.preventDefault();
      const theme = document.getElementById("p-theme").value;
      const reduceMotion = document.getElementById("p-reduce-motion").checked;
      await StudyOS.api("/api/settings/preferences", {
        method: "PATCH",
        body: JSON.stringify({
          sleep_start: document.getElementById("p-sleep-start").value,
          sleep_end: document.getElementById("p-sleep-end").value,
          friday_study_start: document.getElementById("p-fri-start").value,
          friday_study_end: document.getElementById("p-fri-end").value,
          buffer_minutes_per_day: Number(document.getElementById("p-buffer").value),
          break_between_sessions_minutes: Number(document.getElementById("p-break").value),
          theme,
          reduce_motion: reduceMotion,
        }),
      });
      StudyOS.applyTheme(theme);
      document.body.classList.toggle("reduce-motion", reduceMotion);
      StudyOS.toast("تم حفظ الإعدادات بنجاح.");
    };
  }

  // ---------- 18. DATA MANAGEMENT ----------
  async function renderData(root) {
    root.innerHTML = `
      <div class="grid-2">
        <div class="card stack-md">
          <h3 class="card-title">تصدير البيانات والنسخ الاحتياطي</h3>
          <p class="muted-xs">يمكنك تنزيل جدولك كملف PDF منسق باللغة العربية، أو المهام كـ CSV، أو نسخة احتياطية كاملة JSON.</p>
          <div class="stack-sm">
            <button class="btn btn-primary" onclick="StudyOSPages.downloadFile('/api/export/pdf','study-os-schedule.pdf')">تصدير الجدول PDF (عربي منسق)</button>
            <button class="btn" onclick="StudyOSPages.downloadFile('/api/export/csv','study-os-tasks.csv')">تصدير المهام CSV</button>
            <button class="btn" onclick="StudyOSPages.downloadFile('/api/export/json','study-os-backup.json')">تنزيل نسخة احتياطية كاملة JSON</button>
          </div>
        </div>
        <div class="card stack-md">
          <h3 class="card-title">استعادة نسخة احتياطية JSON</h3>
          <p class="muted-xs">اختر ملف النسخة الاحتياطية لاستعادة جميع المواد والمحاضرات والمهام والحصص.</p>
          <input type="file" id="restore-file-input" accept=".json" />
          <button class="btn btn-secondary" id="restore-btn">استعادة النسخة الاحتياطية</button>
        </div>
      </div>
    `;
    document.getElementById("restore-btn").onclick = async () => {
      const inp = document.getElementById("restore-file-input");
      if (!inp.files || !inp.files[0]) return StudyOS.toast("يرجى اختيار ملف JSON أولاً.");
      const text = await inp.files[0].text();
      await StudyOS.api("/api/import/json", { method: "POST", body: text });
      StudyOS.toast("تمت استعادة النسخة الاحتياطية بنجاح!");
      StudyOS.navigate("today");
    };
  }

  // ---------- Shared Interactive Actions ----------
  async function replanDay(d, planType = "daily") {
    const res = await StudyOS.api("/api/schedule/generate", {
      method: "POST",
      body: JSON.stringify({ date: d, plan_type: planType }),
    });
    StudyOS.toast(res.summary || "تم تحديث الجدول بنجاح.");
    StudyOS.navigate(StudyOS.state.currentPage);
  }

  async function undoSchedule() {
    const res = await StudyOS.api("/api/schedule/undo", { method: "POST" });
    StudyOS.toast(res.reverted ? `تم التراجع بنجاح (${res.reason}).` : res.message);
    StudyOS.navigate(StudyOS.state.currentPage);
  }

  async function completeTask(id) {
    await StudyOS.api(`/api/tasks/${id}/complete`, { method: "POST" });
    StudyOS.toast("تم تسجيل إنجاز المهمة وتحديث التقدم.");
    StudyOS.navigate(StudyOS.state.currentPage);
  }

  function openPostponeModal(taskId) {
    const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
    StudyOS.openModal(
      "تأجيل المهمة",
      `<form id="postpone-form" class="stack-md">
        <label class="field"><span>التاريخ الجديد</span><input type="date" id="pp-date" value="${tomorrow}" required /></label>
        <label class="field"><span>سبب التأجيل (اختياري)</span><input type="text" id="pp-reason" placeholder="مثال: الحصة أخذت وقتًا أطول" /></label>
        <button type="submit" class="btn btn-primary">تأكيد التأجيل</button>
      </form>`
    );
    document.getElementById("postpone-form").onsubmit = async (e) => {
      e.preventDefault();
      await StudyOS.api(`/api/tasks/${taskId}/postpone`, {
        method: "POST",
        body: JSON.stringify({
          new_date: document.getElementById("pp-date").value,
          reason: document.getElementById("pp-reason").value,
        }),
      });
      StudyOS.closeModal();
      StudyOS.toast("تم تأجيل المهمة وتحديث الجدول.");
      StudyOS.navigate(StudyOS.state.currentPage);
    };
  }

  async function splitTask(id) {
    await StudyOS.api(`/api/tasks/${id}/split`, { method: "POST", body: JSON.stringify({ parts: 2 }) });
    StudyOS.toast("تم تقسيم المهمة إلى جزأين.");
    StudyOS.navigate(StudyOS.state.currentPage);
  }

  async function duplicateTask(id) {
    await StudyOS.api(`/api/tasks/${id}/duplicate`, { method: "POST" });
    StudyOS.toast("تم تكرار المهمة ليوم الغد.");
    StudyOS.navigate(StudyOS.state.currentPage);
  }

  async function deleteTask(id) {
    await StudyOS.api(`/api/tasks/${id}`, { method: "DELETE" });
    StudyOS.toast("تم حذف المهمة.");
    StudyOS.navigate(StudyOS.state.currentPage);
  }

  function openAddTaskModal() {
    const todayStr = new Date().toISOString().slice(0, 10);
    const subjs = window._cachedSubjects || [];
    StudyOS.openModal(
      "إضافة مهمة جديدة",
      `<form id="add-task-form" class="stack-md">
        <label class="field"><span>اسم المهمة</span><input type="text" id="at-title" required placeholder="مثال: مراجعة الفصل الأول فيزياء" /></label>
        <label class="field"><span>المادة</span><select id="at-subj"><option value="">عام</option>${subjs.map((s) => `<option value="${s.id}">${StudyOS.esc(s.name)}</option>`).join("")}</select></label>
        <div class="grid-2">
          <label class="field"><span>التاريخ</span><input type="date" id="at-date" value="${todayStr}" required /></label>
          <label class="field"><span>المدة (دقيقة)</span><input type="number" id="at-min" value="45" min="15" required /></label>
        </div>
        <label class="field"><span>وقت البداية (اختياري)</span><input type="time" id="at-start" /></label>
        <button type="submit" class="btn btn-primary">حفظ المهمة</button>
      </form>`
    );
    document.getElementById("add-task-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await StudyOS.api("/api/tasks", {
          method: "POST",
          body: JSON.stringify({
            title: document.getElementById("at-title").value,
            subject_id: document.getElementById("at-subj").value || null,
            scheduled_date: document.getElementById("at-date").value,
            expected_minutes: Number(document.getElementById("at-min").value),
            start_time: document.getElementById("at-start").value || null,
          }),
        });
        StudyOS.closeModal();
        StudyOS.toast("تمت إضافة المهمة بدون تعارض.");
        StudyOS.navigate(StudyOS.state.currentPage);
      } catch (ex) {
        StudyOS.toast(ex.message);
      }
    };
  }

  function openAddLectureModal(subjectId, subjectName) {
    StudyOS.openModal(
      `إضافة محاضرة — ${subjectName}`,
      `<form id="add-lec-form" class="stack-md">
        <label class="field"><span>اسم الدرس</span><input type="text" id="al-lesson" placeholder="مثال: تطبيقات على القيم العظمى والصغرى" /></label>
        <div class="grid-2">
          <label class="field"><span>نوع المحاضرة</span><select id="al-type"><option value="new">جديدة (1.5x + واجب كامل)</option><option value="old">قديمة (2x)</option></select></label>
          <label class="field"><span>المدة الأصلية للفيديو (دقيقة)</span><input type="number" id="al-raw" value="210" min="30" required /></label>
        </div>
        <label class="field"><span>مدة الواجب المقدرة (دقيقة)</span><input type="number" id="al-hw" value="60" min="15" required /></label>
        <button type="submit" class="btn btn-primary">إضافة المحاضرة</button>
      </form>`
    );
    document.getElementById("add-lec-form").onsubmit = async (e) => {
      e.preventDefault();
      await StudyOS.api("/api/lectures", {
        method: "POST",
        body: JSON.stringify({
          subject_id: subjectId,
          lesson_name: document.getElementById("al-lesson").value,
          lecture_type: document.getElementById("al-type").value,
          raw_duration_minutes: Number(document.getElementById("al-raw").value),
          expected_homework_minutes: Number(document.getElementById("al-hw").value),
        }),
      });
      StudyOS.closeModal();
      StudyOS.toast("تمت إضافة المحاضرة وحساب مدة المشاهدة تلقائيًا.");
      StudyOS.navigate("subject-detail", { subjectId });
    };
  }

  function openEditLectureModal(lecId, lessonName, problemsSolved, reviewProblems) {
    StudyOS.openModal(
      "تعديل تفاصيل المحاضرة",
      `<form id="edit-lec-form" class="stack-md">
        <label class="field"><span>اسم الدرس الفعلي</span><input type="text" id="el-lesson" value="${StudyOS.esc(lessonName)}" /></label>
        <label class="field"><span>عدد المسائل المحلولة</span><input type="number" id="el-prob" value="${problemsSolved}" min="0" /></label>
        <label class="field"><span>مسائل تحتاج لمراجعة لاحقًا</span><textarea id="el-rev" rows="3">${StudyOS.esc(reviewProblems)}</textarea></label>
        <button type="submit" class="btn btn-primary">حفظ التعديلات</button>
      </form>`
    );
    document.getElementById("edit-lec-form").onsubmit = async (e) => {
      e.preventDefault();
      await StudyOS.api(`/api/lectures/${lecId}`, {
        method: "PATCH",
        body: JSON.stringify({
          lesson_name: document.getElementById("el-lesson").value,
          problems_solved: Number(document.getElementById("el-prob").value),
          review_problems: document.getElementById("el-rev").value,
        }),
      });
      StudyOS.closeModal();
      StudyOS.toast("تم تحديث بيانات المحاضرة.");
      StudyOS.navigate("subject-detail");
    };
  }

  async function markWatched(lecId) {
    await StudyOS.api(`/api/lectures/${lecId}/mark-watched`, { method: "POST" });
    StudyOS.toast("تم تسجيل المشاهدة — يتبقى حل الواجب لإتمام المحاضرة.");
    StudyOS.navigate(StudyOS.state.currentPage);
  }

  async function completeLectureHw(lecId) {
    await StudyOS.api(`/api/lectures/${lecId}`, {
      method: "PATCH",
      body: JSON.stringify({ homework_completion_pct: 100, status: "completed" }),
    });
    StudyOS.toast("تم إتمام الواجب واكتمال المحاضرة بالكامل!");
    StudyOS.navigate(StudyOS.state.currentPage);
  }

  async function incrementZekr(cat, key, countDone, target) {
    await StudyOS.api("/api/spiritual/azkar", {
      method: "POST",
      body: JSON.stringify({ category: cat, zekr_key: key, count_done: Math.min(countDone, target), target_count: target }),
    });
    StudyOS.navigate("spiritual");
  }

  async function logPrayer(d, name, time, status) {
    await StudyOS.api("/api/prayers/log", {
      method: "POST",
      body: JSON.stringify({ prayer_date: d, prayer_name: name, scheduled_time: time, status }),
    });
    StudyOS.toast("تم تسجيل الصلاة.");
    StudyOS.navigate("prayers");
  }

  async function readNotif(id) {
    await StudyOS.api(`/api/notifications/${id}/read`, { method: "POST" });
    StudyOS.navigate("notifications");
  }

  async function downloadFile(url, filename) {
    const res = await fetch(url, { headers: { Authorization: `Bearer ${StudyOS.state.token}` } });
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    StudyOS.toast(`تم تنزيل ${filename}`);
  }

  async function render(page, root) {
    const map = {
      today: renderToday,
      dashboard: renderDashboard,
      schedule: (r) => renderSchedule(r, "day"),
      calendar: renderCalendar,
      subjects: renderSubjects,
      "subject-detail": renderSubjectDetail,
      "saturday-center": window.StudyOSUpgradePages.renderSaturdayCenter,
      "ai-providers": window.StudyOSUpgradePages.renderAIProviders,
      lectures: renderLectures,
      backlog: renderBacklog,
      focus: renderFocus,
      ai: renderAI,
      analytics: renderAnalytics,
      "weekly-review": renderWeeklyReview,
      spiritual: renderSpiritual,
      prayers: renderPrayers,
      notifications: renderNotifications,
      achievements: renderAchievements,
      settings: renderSettings,
      data: renderData,
    };
    const fn = map[page] || renderToday;
    await fn(root);
  }

  return {
    render,
    renderScheduleView: (m) => renderSchedule(document.getElementById("page-root"), m),
    replanDay,
    undoSchedule,
    completeTask,
    openPostponeModal,
    splitTask,
    duplicateTask,
    deleteTask,
    openAddTaskModal,
    openAddLectureModal,
    openEditLectureModal,
    markWatched,
    completeLectureHw,
    incrementZekr,
    logPrayer,
    readNotif,
    downloadFile,
  };
})();
