/* STUDY OS — Upgrade Pages: Saturday Release Center, Weekly Plan Preview & AI Provider Settings */
window.StudyOSUpgradePages = (() => {
  const INTAKE_STATUS_AR = {
    received: "مستلمة",
    needs_review: "تحتاج مراجعة",
    ready: "جاهزة للجدولة",
    scheduled: "تمت جدولتها",
    completed: "تم إنجازها",
    unscheduled: "غير مجدولة",
  };

  // ==================== 1. SATURDAY RELEASE CENTER + WEEKLY PLAN PREVIEW ====================
  async function renderSaturdayCenter(root) {
    const [data, subjects] = await Promise.all([
      StudyOS.api("/api/intake/saturday"),
      StudyOS.api("/api/subjects"),
    ]);
    window._cachedSubjects = subjects;
    const e = StudyOS.esc;
    const b = data.batch;
    const st = data.stats;
    const run = data.latest_scheduling_run;

    root.innerHTML = `
      <div class="stack-lg">
        <div class="card">
          <div class="row-between">
            <div>
              <div class="muted-xs">الأسبوع رقم ${b.week_number} • تاريخ دفعة السبت: ${e(b.release_date)} • حالة التخطيط: <strong>${e(b.status)}</strong></div>
              <h2 style="margin:4px 0 4px;font-size:20px;">مركز استقبال محاضرات السبت (Saturday Release Center)</h2>
              <p class="muted" style="margin:0;">أضف دفعة الأسبوع الجديد هنا وسيوزعها المحرك بذكاء على أيام الأسبوع دون المساس بالمحاضرات الـ 49 القديمة.</p>
            </div>
            <div class="row">
              <button class="btn btn-primary" onclick="StudyOSUpgradePages.openQuickAddModal('${e(b.id)}')">+ إضافة سريعة</button>
              <button class="btn" onclick="StudyOSUpgradePages.previewWeek('${e(b.id)}')">▦ معاينة جدول الأسبوع</button>
              <button class="btn" onclick="StudyOSUpgradePages.replanRemaining()">↻ إعادة ترتيب باقي الأسبوع</button>
              <button class="btn" onclick="StudyOSPages.undoSchedule()">↶ تراجع</button>
            </div>
          </div>
        </div>

        <div class="grid-4">
          <div class="card"><div class="kpi-value">${st.received_count}</div><div class="kpi-label">محاضرات مستلمة هذا الأسبوع (${st.subjects_released.length} مواد)</div></div>
          <div class="card"><div class="kpi-value">${(st.total_watch_minutes / 60).toFixed(1)} س</div><div class="kpi-label">إجمالي وقت المشاهدة (1.5x)</div></div>
          <div class="card"><div class="kpi-value">${(st.total_homework_minutes / 60).toFixed(1)} س</div><div class="kpi-label">إجمالي وقت الواجبات المقدّر</div></div>
          <div class="card"><div class="kpi-value">${(st.total_required_minutes / 60).toFixed(1)} س</div><div class="kpi-label">إجمالي الوقت المطلوب للدفعة</div></div>
        </div>

        <div class="grid-2">
          <div class="card stack-md">
            <div class="row-between">
              <h3 class="card-title">الاستيراد الذكي (نص / قائمة / روابط)</h3>
              <span class="pill pill-accent">استخراج تلقائي للمادة والمدة</span>
            </div>
            <textarea id="smart-import-text" rows="4" placeholder="مثال:
محاضرات السبت:
فيزياء: المحاضرة الجديدة مدتها 3 ساعات.
كيمياء: المحاضرة الجديدة مدتها 3 ساعات ونصف.
تفاضل: المحاضرة الجديدة مدتها 4 ساعات."></textarea>
            <div class="row">
              <button class="btn btn-primary btn-sm" onclick="StudyOSUpgradePages.submitSmartText('${e(b.id)}')">استيراد وتحليل النص</button>
              <label class="btn btn-sm" style="cursor:pointer;">
                استيراد CSV
                <input type="file" accept=".csv" class="hidden" onchange="StudyOSUpgradePages.uploadCsv(event,'${e(b.id)}')" />
              </label>
              <label class="btn btn-sm" style="cursor:pointer;">
                استيراد صورة إعلان
                <input type="file" accept="image/*" class="hidden" onchange="StudyOSUpgradePages.uploadImage(event,'${e(b.id)}')" />
              </label>
            </div>
          </div>

          <div class="card stack-md">
            <div class="row-between">
              <h3 class="card-title">موصلات المنصات الرسمية (Connectors)</h3>
              <button class="btn btn-sm" onclick="StudyOSUpgradePages.openAddConnectorModal()">+ إضافة موصّل</button>
            </div>
            <p class="muted-xs" style="margin:0;">يدعم النظام ربط أي منصة توفر API رسمي أو Webhook بشكل آمن دون كشط غير مصرح به.</p>
            <div class="stack-sm">
              ${
                data.connectors.length
                  ? data.connectors.map((c) => `<div class="row-between card-soft" style="padding:8px 12px;border-radius:9px;"><span><strong>${e(c.name)}</strong> (${e(c.connector_type)})</span><span class="pill">${c.is_enabled ? "مفعّل" : "متوقف"}</span></div>`).join("")
                  : `<div class="muted-xs">لا توجد منصات خارجية مربوطة بعد — استخدم الاستيراد الذكي أو الإضافة السريعة.</div>`
              }
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">جدول محاضرات الدفعة الأسبوعية (${data.lectures.length})</h3>
            ${st.needs_review_count > 0 ? `<span class="pill pill-warn">${st.needs_review_count} تحتاج مراجعة بيانات ناقصة</span>` : `<span class="pill pill-ok">جاهزة للجدولة</span>`}
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>المادة</th>
                  <th>المحاضرة</th>
                  <th>المدة الأصلية</th>
                  <th>سرعة التشغيل</th>
                  <th>وقت المشاهدة</th>
                  <th>وقت الحل</th>
                  <th>الحالة</th>
                  <th>إجراءات</th>
                </tr>
              </thead>
              <tbody>
                ${
                  data.lectures.length
                    ? data.lectures
                        .map(
                          (l) => `<tr>
                          <td><strong>${e(l.subject_name)}</strong></td>
                          <td>${e(l.full_title)} ${l.lesson_name ? `<div class="muted-xs">${e(l.lesson_name)}</div>` : ""}</td>
                          <td>${l.raw_duration_minutes} د (${(l.raw_duration_minutes / 60).toFixed(1)} س)</td>
                          <td>${l.watch_speed}x</td>
                          <td><strong>${l.expected_watch_minutes} د</strong></td>
                          <td>${l.expected_homework_minutes} د</td>
                          <td><span class="pill ${l.scheduling_status === "needs_review" ? "pill-warn" : l.scheduling_status === "scheduled" ? "pill-ok" : "pill-accent"}">${e(INTAKE_STATUS_AR[l.scheduling_status] || l.scheduling_status)}</span></td>
                          <td>
                            <div class="row">
                              <button class="btn btn-sm" onclick="StudyOSPages.openEditLectureModal('${e(l.id)}','${e(l.lesson_name)}',${l.problems_solved},'${e(l.review_problems)}')">تعديل</button>
                              <button class="btn btn-danger btn-sm" onclick="StudyOSUpgradePages.deleteBatchLecture('${e(l.id)}')">حذف</button>
                            </div>
                          </td>
                        </tr>`
                        )
                        .join("")
                    : `<tr><td colspan="8" class="empty-state">لم تُضف محاضرات في دفعة هذا السبت بعد. استخدم الاستيراد الذكي أو الإضافة السريعة بالأعلى.</td></tr>`
                }
              </tbody>
            </table>
          </div>
        </div>

        <div id="weekly-preview-section">
          ${run ? renderPreviewCardHtml(run) : ""}
        </div>
      </div>
    `;
  }

  function renderPreviewCardHtml(run) {
    const e = StudyOS.esc;
    const plan = run.plan || { days: run.days || [], unscheduled_overflow: run.unscheduled_overflow || [] };
    const days = plan.days || [];
    const overflow = plan.unscheduled_overflow || [];
    const watchH = (run.total_watch_minutes / 60).toFixed(1);
    const hwH = (run.total_homework_minutes / 60).toFixed(1);
    const mathH = (run.math_minutes / 60).toFixed(1);
    const otherH = (run.other_minutes / 60).toFixed(1);
    const availH = (run.available_week_minutes / 60).toFixed(1);

    return `
      <div class="card stack-md">
        <div class="row-between">
          <div>
            <h3 class="card-title">معاينة خطة الأسبوع قبل الاعتماد (${e(run.week_start_date)})</h3>
            <div class="muted-xs">مشاهدة: ${watchH} س • واجبات: ${hwH} س • رياضيات: ${mathH} س • مواد أخرى: ${otherH} س • المتاح بالأسبوع: ${availH} س</div>
          </div>
          <div class="row">
            <span class="pill ${run.deficit_minutes > 0 ? "pill-danger" : "pill-ok"}">ضغط الأسبوع: ${e(run.pressure_level)} ${run.deficit_minutes > 0 ? `(عجز ${run.deficit_minutes} د)` : ""}</span>
            ${
              run.status !== "published"
                ? `<button class="btn btn-primary" onclick="StudyOSUpgradePages.confirmPublishWeek('${e(run.id)}')">✓ اعتماد جدول الأسبوع</button>`
                : `<span class="pill pill-ok">تم اعتماد الجدول ✓</span>`
            }
          </div>
        </div>

        ${
          overflow.length
            ? `<div class="card card-soft" style="border-right:4px solid var(--danger);">
                <strong>مهام فائضة عن سعة الأسبوع (${overflow.length}):</strong>
                ${overflow.map((o) => `<div class="muted-xs">• ${e(o.title)} (${o.minutes} د) — ${e(o.suggestion)}</div>`).join("")}
              </div>`
            : ""
        }

        <div class="grid-3">
          ${days
            .map(
              (d) => `<div class="card card-soft stack-sm">
                <div class="row-between">
                  <strong>${e(d.day_name_ar)} (${e(d.date.slice(5))})</strong>
                  <span class="muted-xs">${d.planned_minutes}/${d.usable_minutes} د</span>
                </div>
                ${
                  d.items.length
                    ? d.items
                        .map(
                          (it) => `<div style="background:var(--surface);padding:9px 10px;border-radius:9px;border-right:3px solid ${e(it.subject_color || "#2E5A78")};">
                            <div style="font-size:13px;font-weight:600;">${e(it.title)}</div>
                            <div class="muted-xs">${e(it.start_time)}–${e(it.end_time)} • ${it.expected_minutes} د • ${it.is_new ? "جديدة" : "قديمة"}</div>
                            <div class="muted-xs">${e(it.reason)}</div>
                          </div>`
                        )
                        .join("")
                    : `<div class="muted-xs">يوم خفيف / راحة.</div>`
                }
              </div>`
            )
            .join("")}
        </div>
      </div>
    `;
  }

  // ==================== 2. AI PROVIDER & MODEL SETTINGS ====================
  async function renderAIProviders(root) {
    const data = await StudyOS.api("/api/ai-providers");
    const e = StudyOS.esc;
    const activeProv = data.providers.find((p) => p.is_active) || data.providers[0];

    root.innerHTML = `
      <div class="stack-lg">
        <div class="card">
          <div class="row-between">
            <div>
              <h2 style="margin:0 0 4px;font-size:20px;">إعدادات مزودي الذكاء الاصطناعي والموديلات</h2>
              <p class="muted" style="margin:0;">تُحفظ جميع مفاتيح API مشفرة على الخادم فقط ولا تظهر أبدًا في المتصفح أو السجلات.</p>
            </div>
            <div class="row">
              <button class="btn btn-primary" onclick="StudyOSUpgradePages.openAddProviderModal()">+ إضافة مزود جديد</button>
              <button class="btn btn-secondary" onclick="StudyOSUpgradePages.autoSelectFree()">✦ اختر أفضل موديل مجاني تلقائيًا</button>
            </div>
          </div>
        </div>

        <div class="grid-3">
          ${
            data.providers.length
              ? data.providers
                  .map(
                    (p) => `<div class="card stack-sm" style="${p.is_active ? "border-color:var(--primary);" : ""}">
                      <div class="row-between">
                        <strong>${e(p.display_name)}</strong>
                        <span class="pill ${p.connection_status === "connected" ? "pill-ok" : "pill-warn"}">${e(p.connection_status)}</span>
                      </div>
                      <div class="muted-xs">الموديل الحالي: <strong>${e(p.selected_model || "غير محدد")}</strong></div>
                      <div class="muted-xs">مفتاح API: <code>${e(p.api_key_masked || "غير مضاف")}</code></div>
                      <div class="muted-xs">${p.is_free_tier_available ? "✓ يوفر باقة مجانية" : "⚠️ خدمة API مدفوعة"} — ${e(p.pricing_note)}</div>
                      <div class="row" style="margin-top:6px;">
                        <button class="btn btn-primary btn-sm" onclick="StudyOSUpgradePages.fetchModels('${e(p.provider_key)}')">اختبار وجلب الموديلات</button>
                        <button class="btn btn-danger btn-sm" onclick="StudyOSUpgradePages.deleteProvider('${e(p.provider_key)}')">حذف</button>
                      </div>
                    </div>`
                  )
                  .join("")
              : `<div class="card" style="grid-column:1/-1;"><div class="empty-state">لم تُضف مزود ذكاء اصطناعي خارجي بعد (المساعد يعمل بالمدرب المحلي المدمج). اضغط «إضافة مزود جديد» لإضافة OpenRouter أو Gemini أو Groq أو OpenAI.</div></div>`
          }
        </div>

        <div class="card stack-md">
          <div class="row-between">
            <h3 class="card-title">توزيع الموديلات حسب الدور ونظام الـ Fallback</h3>
            <span class="pill pill-accent">يمنع التحويل لمدفوع عند تفعيل المجاني فقط</span>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>الدور</th><th>المزود والموديل الأساسي</th><th>الموديل الاحتياطي (Backup)</th><th>Fallback تلقائي</th><th>المجاني فقط</th></tr></thead>
              <tbody>
                ${data.role_assignments
                  .map(
                    (r) => `<tr>
                      <td><strong>${e(data.role_labels[r.role_key] || r.role_key)}</strong></td>
                      <td>${e(r.primary_provider)} / <code>${e(r.primary_model)}</code></td>
                      <td>${r.backup_model ? `${e(r.backup_provider)} / <code>${e(r.backup_model)}</code>` : "غير محدد"}</td>
                      <td><input type="checkbox" style="width:auto;" ${r.auto_fallback ? "checked" : ""} onchange="StudyOSUpgradePages.toggleRole('${e(r.role_key)}',{auto_fallback:this.checked})" /></td>
                      <td><input type="checkbox" style="width:auto;" ${r.free_only_mode ? "checked" : ""} onchange="StudyOSUpgradePages.toggleRole('${e(r.role_key)}',{free_only_mode:this.checked})" /></td>
                    </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>

        ${
          data.models.length
            ? `<div class="card stack-md">
                <div class="row-between">
                  <h3 class="card-title">الموديلات المتاحة (${data.models.length})</h3>
                  <span class="muted-xs">مع التحقق من دعم Function Calling والسعر الحقيقي</span>
                </div>
                <div class="grid-3">
                  ${data.models
                    .slice(0, 18)
                    .map(
                      (m) => `<div class="card card-soft stack-sm">
                        <div class="row-between">
                          <strong style="font-size:13px;">${e(m.model_name)}</strong>
                          <span class="pill ${m.is_free ? "pill-ok" : "pill-warn"}">${m.is_free ? "مجاني" : "مدفوع"}</span>
                        </div>
                        <div class="muted-xs"><code>${e(m.model_id)}</code></div>
                        <div class="row">
                          <span class="pill ${m.supports_tools ? "pill-accent" : ""}">${m.supports_tools ? "يدعم الأدوات ✓" : "بدون أدوات"}</span>
                          ${m.context_length ? `<span class="pill">سياق ${Math.round(m.context_length / 1000)}K</span>` : ""}
                        </div>
                        <button class="btn btn-sm" onclick="StudyOSUpgradePages.selectModelForRole('daily_assistant','${e(m.provider_key)}','${e(m.model_id)}')">اعتماد للمساعد اليومي</button>
                      </div>`
                    )
                    .join("")}
                </div>
              </div>`
            : ""
        }
      </div>
    `;
    window._aiProviderSpecs = data.supported_specs;
  }

  // -------------------- Interactive Handlers --------------------
  async function submitSmartText(batchId) {
    const raw = document.getElementById("smart-import-text").value;
    if (!raw.trim()) return StudyOS.toast("يرجى كتابة أو لصق قائمة المحاضرات أولاً.");
    const res = await StudyOS.api("/api/intake/import-text", {
      method: "POST",
      body: JSON.stringify({ raw_text: raw, batch_id: batchId, source_type: "text" }),
    });
    StudyOS.toast(`تم استيراد ${res.imported_count} محاضرة (وتجاهل ${res.skipped_duplicates} مكررة).`);
    StudyOS.navigate("saturday-center");
  }

  async function uploadCsv(ev, batchId) {
    const f = ev.target.files[0];
    if (!f) return;
    const txt = await f.text();
    const res = await StudyOS.api("/api/intake/import-csv", {
      method: "POST",
      body: JSON.stringify({ raw_text: txt, batch_id: batchId }),
    });
    StudyOS.toast(`تم استيراد ${res.imported_count} محاضرة من ملف CSV.`);
    StudyOS.navigate("saturday-center");
  }

  async function uploadImage(ev, batchId) {
    const f = ev.target.files[0];
    if (!f) return;
    const reader = new FileReader();
    reader.onload = async () => {
      const b64 = String(reader.result).split(",")[1] || "";
      const res = await StudyOS.api("/api/intake/import-image", {
        method: "POST",
        body: JSON.stringify({ image_base64: b64, mime_type: f.type || "image/png", batch_id: batchId }),
      });
      StudyOS.toast(res.message);
    };
    reader.readAsDataURL(f);
  }

  function openQuickAddModal(batchId) {
    const subjs = window._cachedSubjects || [];
    StudyOS.openModal(
      "إضافة سريعة لمحاضرة جديدة",
      `<form id="qa-form" class="stack-md">
        <label class="field"><span>المادة</span><select id="qa-subj">${subjs.map((s) => `<option value="${s.id}">${StudyOS.esc(s.name)}</option>`).join("")}</select></label>
        <label class="field"><span>اسم الدرس (اختياري)</span><input type="text" id="qa-lesson" placeholder="مثال: الحث الكهرومغناطيسي" /></label>
        <div class="grid-2">
          <label class="field"><span>مدة الفيديو الأصلية (دقيقة)</span><input type="number" id="qa-dur" value="210" min="30" required /></label>
          <label class="field"><span>مدة الواجب (دقيقة)</span><input type="number" id="qa-hw" value="60" min="15" /></label>
        </div>
        <label class="field"><span>رابط المحاضرة (اختياري)</span><input type="url" id="qa-url" placeholder="https://..." /></label>
        <button type="submit" class="btn btn-primary">إضافة للدفعة الأسبوعية</button>
      </form>`
    );
    document.getElementById("qa-form").onsubmit = async (ev) => {
      ev.preventDefault();
      await StudyOS.api("/api/intake/quick-add", {
        method: "POST",
        body: JSON.stringify({
          subject_id: document.getElementById("qa-subj").value,
          lesson_name: document.getElementById("qa-lesson").value,
          raw_duration_minutes: Number(document.getElementById("qa-dur").value),
          expected_homework_minutes: Number(document.getElementById("qa-hw").value),
          lecture_url: document.getElementById("qa-url").value,
          batch_id: batchId,
        }),
      });
      StudyOS.closeModal();
      StudyOS.toast("تمت إضافة المحاضرة للدفعة الأسبوعية.");
      StudyOS.navigate("saturday-center");
    };
  }

  function openAddConnectorModal() {
    StudyOS.openModal(
      "إضافة موصّل منصة رسمي",
      `<form id="conn-form" class="stack-md">
        <label class="field"><span>اسم المنصة</span><input type="text" id="cn-name" required placeholder="مثال: منصة الفيزياء الرسمية" /></label>
        <label class="field"><span>نوع التكامل</span><select id="cn-type"><option value="official_api">Official API</option><option value="rss_feed">RSS Feed</option><option value="webhook">Webhook</option></select></label>
        <label class="field"><span>رابط API الرسمي</span><input type="url" id="cn-url" placeholder="https://api.example.com/lectures" /></label>
        <button type="submit" class="btn btn-primary">حفظ الموصّل</button>
      </form>`
    );
    document.getElementById("conn-form").onsubmit = async (ev) => {
      ev.preventDefault();
      await StudyOS.api("/api/intake/connectors", {
        method: "POST",
        body: JSON.stringify({
          name: document.getElementById("cn-name").value,
          connector_type: document.getElementById("cn-type").value,
          base_url: document.getElementById("cn-url").value,
          is_enabled: true,
        }),
      });
      StudyOS.closeModal();
      StudyOS.toast("تم حفظ إعدادات الموصّل.");
      StudyOS.navigate("saturday-center");
    };
  }

  async function deleteBatchLecture(lecId) {
    await StudyOS.api(`/api/intake/lectures/${lecId}`, { method: "DELETE" });
    StudyOS.toast("تم حذف المحاضرة من دفعة السبت.");
    StudyOS.navigate("saturday-center");
  }

  async function previewWeek(batchId) {
    const res = await StudyOS.api("/api/intake/preview-week", {
      method: "POST",
      body: JSON.stringify({ batch_id: batchId }),
    });
    const sec = document.getElementById("weekly-preview-section");
    if (sec) {
      sec.innerHTML = renderPreviewCardHtml({
        id: res.run_id,
        week_start_date: res.week_start_date,
        status: "preview",
        total_watch_minutes: Math.round(res.summary.watch_hours * 60),
        total_homework_minutes: Math.round(res.summary.homework_hours * 60),
        math_minutes: Math.round(res.summary.math_hours * 60),
        other_minutes: Math.round(res.summary.other_hours * 60),
        available_week_minutes: Math.round(res.summary.available_week_hours * 60),
        deficit_minutes: res.summary.deficit_minutes,
        pressure_level: res.summary.pressure_level,
        plan: { days: res.days, unscheduled_overflow: res.unscheduled_overflow },
      });
    }
    StudyOS.toast("تم توليد معاينة جدول الأسبوع — راجعه ثم اضغط اعتماد.");
  }

  function confirmPublishWeek(runId) {
    StudyOS.openModal(
      "تأكيد اعتماد جدول الأسبوع",
      `<div class="stack-md">
        <p class="muted">هل تريد اعتماد هذه الخطة ونشرها في جدولك الفعلي للأسبوع؟ سيتم حفظ نسخة احتياطية تتيح لك التراجع بضغطة زر.</p>
        <div class="row">
          <button class="btn btn-primary" onclick="StudyOSUpgradePages.publishWeek('${StudyOS.esc(runId)}')">نعم، اعتمد الجدول</button>
          <button class="btn" onclick="StudyOS.closeModal()">إلغاء</button>
        </div>
      </div>`
    );
  }

  async function publishWeek(runId) {
    const res = await StudyOS.api("/api/intake/publish-week", {
      method: "POST",
      body: JSON.stringify({ run_id: runId }),
    });
    StudyOS.closeModal();
    StudyOS.toast(`تم اعتماد جدول الأسبوع بنجاح (${res.created_tasks} مهمة)!`);
    StudyOS.navigate("saturday-center");
  }

  async function replanRemaining() {
    const res = await StudyOS.api("/api/intake/replan-remaining-week", { method: "POST" });
    StudyOS.toast(`تمت إعادة ترتيب ${res.days_replanned} أيام متبقية من الأسبوع مع حفظ نسخة للتراجع.`);
    StudyOS.navigate("schedule");
  }

  function openAddProviderModal() {
    const specs = window._aiProviderSpecs || {};
    StudyOS.openModal(
      "إضافة / تحديث مزود ذكاء اصطناعي",
      `<form id="prov-form" class="stack-md">
        <label class="field">
          <span>اختر المزود</span>
          <select id="pv-key" onchange="const s=window._aiProviderSpecs[this.value];if(s){document.getElementById('pv-url').value=s.base_url;document.getElementById('pv-model').value=s.default_model;document.getElementById('pv-note').textContent=s.pricing_note;}">
            ${Object.entries(specs).map(([k, v]) => `<option value="${k}">${StudyOS.esc(v.display_name)}</option>`).join("")}
          </select>
        </label>
        <p id="pv-note" class="muted-xs" style="margin:0;">${StudyOS.esc(specs.openrouter?.pricing_note || "")}</p>
        <label class="field"><span>API Base URL</span><input type="url" id="pv-url" value="${StudyOS.esc(specs.openrouter?.base_url || "")}" required /></label>
        <label class="field">
          <span>مفتاح API (يُحفظ مشفرًا على الخادم فقط)</span>
          <div class="row">
            <input type="password" id="pv-api" placeholder="sk-..." style="flex:1;" />
            <button type="button" class="btn btn-sm" onclick="const i=document.getElementById('pv-api');i.type=i.type==='password'?'text':'password';">إظهار</button>
          </div>
        </label>
        <label class="field"><span>الموديل الافتراضي</span><input type="text" id="pv-model" value="${StudyOS.esc(specs.openrouter?.default_model || "")}" /></label>
        <button type="submit" class="btn btn-primary">حفظ المزود بأمان</button>
      </form>`
    );
    document.getElementById("prov-form").onsubmit = async (ev) => {
      ev.preventDefault();
      await StudyOS.api("/api/ai-providers", {
        method: "POST",
        body: JSON.stringify({
          provider_key: document.getElementById("pv-key").value,
          base_url: document.getElementById("pv-url").value,
          api_key: document.getElementById("pv-api").value,
          selected_model: document.getElementById("pv-model").value,
          is_active: true,
        }),
      });
      StudyOS.closeModal();
      StudyOS.toast("تم حفظ المزود وتشفير مفتاح API على الخادم.");
      StudyOS.navigate("ai-providers");
    };
  }

  async function fetchModels(providerKey) {
    StudyOS.toast("جاري اختبار الاتصال وجلب الموديلات...");
    const res = await StudyOS.api(`/api/ai-providers/${providerKey}/fetch-models`, { method: "POST" });
    StudyOS.toast(res.ok ? `تم الاتصال بنجاح وجلب ${res.total_models} موديل (${res.free_models} مجاني).` : res.message);
    StudyOS.navigate("ai-providers");
  }

  async function deleteProvider(providerKey) {
    await StudyOS.api(`/api/ai-providers/${providerKey}`, { method: "DELETE" });
    StudyOS.toast("تم حذف إعدادات المزود.");
    StudyOS.navigate("ai-providers");
  }

  async function autoSelectFree() {
    StudyOS.toast("جاري تقييم الموديلات المجانية وفق معايير STUDY OS...");
    const res = await StudyOS.api("/api/ai-providers/auto-select-free", {
      method: "POST",
      body: JSON.stringify({ free_only: true, role_key: "daily_assistant" }),
    });
    StudyOS.toast(res.reason || "تم التقييم.");
    StudyOS.navigate("ai-providers");
  }

  async function toggleRole(roleKey, patch) {
    await StudyOS.api(`/api/ai-providers/roles/${roleKey}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    });
    StudyOS.toast("تم تحديث إعدادات الدور.");
  }

  async function selectModelForRole(roleKey, providerKey, modelId) {
    await StudyOS.api(`/api/ai-providers/roles/${roleKey}`, {
      method: "PATCH",
      body: JSON.stringify({ primary_provider: providerKey, primary_model: modelId }),
    });
    StudyOS.toast(`تم اعتماد ${modelId} بنجاح.`);
    StudyOS.navigate("ai-providers");
  }

  return {
    renderSaturdayCenter,
    renderAIProviders,
    submitSmartText,
    uploadCsv,
    uploadImage,
    openQuickAddModal,
    openAddConnectorModal,
    deleteBatchLecture,
    previewWeek,
    confirmPublishWeek,
    publishWeek,
    replanRemaining,
    openAddProviderModal,
    fetchModels,
    deleteProvider,
    autoSelectFree,
    toggleRole,
    selectModelForRole,
  };
})();
