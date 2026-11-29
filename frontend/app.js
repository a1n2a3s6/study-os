/* STUDY OS — Core Client Controller, Auth, Offline Queue, Focus Timer & AI Context Drawer */
window.StudyOS = (() => {
  const state = {
    token: localStorage.getItem("study_os_token") || "",
    user: null,
    currentPage: "today",
    selectedSubjectId: null,
    conversationId: null,
    aiMessages: [],
    timer: {
      sessionId: null,
      taskId: null,
      taskTitle: "",
      mode: "countdown", // countdown | stopwatch | pomodoro | custom
      timerType: "focus",
      plannedSeconds: 25 * 60,
      remainingSeconds: 25 * 60,
      elapsedSeconds: 0,
      running: false,
      interval: null,
      startedAt: null,
    },
  };

  const QUICK_AI_PROMPTS = [
    "رتب يومي",
    "عندي تراكمات",
    "أنا متأخر",
    "إيه أهم حاجة أعملها دلوقتي؟",
    "حلل أدائي الأسبوع ده",
    "شجعني",
    "عايز أريح شوية",
    "اعمل خطة إنقاذ",
  ];

  const PAGE_META = {
    today: ["مهام اليوم", "تركيز هادئ على أهم خطواتك اليوم"],
    dashboard: ["الصفحة الرئيسية", "نظرة شاملة على وضعك الدراسي واليومي"],
    schedule: ["الجدول الذكي", "جدولة واقعية بدون تعارض مع الحصص والصلاة والنوم"],
    calendar: ["التقويم والحصص", "الحصص الأكاديمية الثابتة وخطط الأسبوع"],
    subjects: ["المواد الدراسية", "متابعة جميع المواد الـ 8 ونسب الإنجاز"],
    "subject-detail": ["تفاصيل المادة", "المحاضرات والمشاهدة والواجبات والمسائل"],
    "saturday-center": ["مركز محاضرات السبت", "استقبال دفعة الأسبوع الجديد وتوزيعها بذكاء"],
    "ai-providers": ["إعدادات الذكاء الاصطناعي", "إدارة المزودين والموديلات المجانية والـ Fallback بأمان"],
    lectures: ["المحاضرات", "إدارة المحاضرات الجديدة والقديمة ومراحلها"],
    backlog: ["التراكمات", "خطة هادئة لتصفية التراكمات دون ضغط"],
    focus: ["غرفة التركيز", "جلسات تركيز فعلية ومؤقت مرن مرتبط بمهامك"],
    ai: ["المساعد الذكي", "مدربك الدراسي الشخصي باللهجة المصرية"],
    analytics: ["التحليلات", "أرقام فعلية لساعات المذاكرة والالتزام"],
    "weekly-review": ["التقرير الأسبوعي", "مراجعة أسبوعية صريحة لأدائك"],
    spiritual: ["القرآن والأذكار", "طمأنينة القلب والورد اليومي دون ضغط"],
    prayers: ["مواقيت الصلاة", "حساب فلكي دقيق قابل للتخصيص"],
    notifications: ["الإشعارات", "سجل التنبيهات والمواعيد المهمة"],
    achievements: ["الإنجازات", "سلسلة الالتزام والشارات دون عقاب"],
    settings: ["الإعدادات", "تخصيص النوم والجدول والمظهر والمؤقت"],
    data: ["النسخ الاحتياطي", "تصدير PDF وCSV والنسخ الاحتياطي والاستعادة"],
  };

  function toast(msg) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), 3200);
  }

  function esc(str) {
    return String(str ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  async function api(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (state.token) headers["Authorization"] = `Bearer ${state.token}`;
    const res = await fetch(path, { ...options, headers });
    if (res.status === 401) {
      showAuth();
      throw new Error("غير مصرح");
    }
    if (!res.ok) {
      let detail = "حدث خطأ غير متوقع";
      try { detail = (await res.json()).detail || detail; } catch {}
      throw new Error(detail);
    }
    const ct = res.headers.get("content-type") || "";
    if (ct.includes("application/json")) return res.json();
    return res;
  }

  function applyTheme(theme) {
    let resolved = theme || localStorage.getItem("study_os_theme") || "system";
    localStorage.setItem("study_os_theme", resolved);
    if (resolved === "system") {
      resolved = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
    document.documentElement.setAttribute("data-theme", resolved);
  }

  function showAuth() {
    document.getElementById("auth-overlay").classList.remove("hidden");
  }
  function hideAuth() {
    document.getElementById("auth-overlay").classList.add("hidden");
  }

  function openModal(title, bodyHtml) {
    document.getElementById("modal-title").textContent = title;
    document.getElementById("modal-body").innerHTML = bodyHtml;
    document.getElementById("modal-backdrop").classList.remove("hidden");
  }
  function closeModal() {
    document.getElementById("modal-backdrop").classList.add("hidden");
  }

  function formatMMSS(totalSec) {
    const s = Math.max(0, Math.floor(totalSec));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  // Offline Focus Queue & Sync
  function queueOfflineSession(session) {
    const q = JSON.parse(localStorage.getItem("study_os_offline_focus") || "[]");
    q.push(session);
    localStorage.setItem("study_os_offline_focus", JSON.stringify(q));
  }

  async function flushOfflineQueue() {
    const q = JSON.parse(localStorage.getItem("study_os_offline_focus") || "[]");
    if (!q.length || !navigator.onLine) return;
    try {
      const res = await api("/api/focus/sync-offline", {
        method: "POST",
        body: JSON.stringify({ sessions: q }),
      });
      localStorage.setItem("study_os_offline_focus", "[]");
      if (res.synced_count > 0) toast(`تمت مزامنة ${res.synced_count} جلسة تركيز محفوظة محليًا.`);
    } catch {}
  }

  async function startFocusTimer({ taskId = null, taskTitle = "", minutes = 25, mode = "countdown", timerType = "focus" } = {}) {
    stopTimerInterval();
    const t = state.timer;
    t.taskId = taskId;
    t.taskTitle = taskTitle || "جلسة تركيز حرة";
    t.mode = mode;
    t.timerType = timerType;
    t.plannedSeconds = minutes * 60;
    t.remainingSeconds = minutes * 60;
    t.elapsedSeconds = 0;
    t.startedAt = new Date().toISOString();
    t.running = true;

    try {
      const res = await api("/api/focus/start", {
        method: "POST",
        body: JSON.stringify({
          task_id: taskId,
          timer_type: timerType,
          mode,
          planned_seconds: t.plannedSeconds,
          source: "web",
        }),
      });
      t.sessionId = res.id;
    } catch {
      t.sessionId = null;
    }

    document.getElementById("mini-timer-pill").classList.remove("hidden");
    t.interval = setInterval(() => {
      if (!t.running) return;
      t.elapsedSeconds += 1;
      if (t.mode !== "stopwatch") {
        t.remainingSeconds = Math.max(0, t.remainingSeconds - 1);
      }
      updateTimerDom();
      if (t.mode !== "stopwatch" && t.remainingSeconds <= 0) {
        finishFocusTimer(false);
        toast("انتهت جلسة التركيز! يمكنك إكمال المهمة أو أخذ استراحة قصيرة.");
      }
    }, 1000);
    updateTimerDom();
    if (state.currentPage !== "focus") navigate("focus");
  }

  function togglePauseTimer() {
    state.timer.running = !state.timer.running;
    updateTimerDom();
  }

  function stopTimerInterval() {
    if (state.timer.interval) {
      clearInterval(state.timer.interval);
      state.timer.interval = null;
    }
    state.timer.running = false;
  }

  async function finishFocusTimer(completeTask = false) {
    stopTimerInterval();
    const t = state.timer;
    const elapsed = t.elapsedSeconds;
    document.getElementById("mini-timer-pill").classList.add("hidden");
    if (elapsed >= 5) {
      if (t.sessionId && navigator.onLine) {
        try {
          await api(`/api/focus/${t.sessionId}/finish`, {
            method: "POST",
            body: JSON.stringify({ actual_seconds: elapsed, status: "completed", complete_task: completeTask }),
          });
          toast(`تم حفظ جلسة التركيز (${Math.max(1, Math.round(elapsed / 60))} دقيقة).`);
        } catch {
          queueOfflineSession({
            task_id: t.taskId,
            timer_type: t.timerType,
            mode: t.mode,
            planned_seconds: t.plannedSeconds,
            actual_seconds: elapsed,
            started_at: t.startedAt,
            ended_at: new Date().toISOString(),
          });
          toast("تم حفظ الجلسة محليًا وستُزامن تلقائيًا عند عودة الاتصال.");
        }
      } else {
        queueOfflineSession({
          task_id: t.taskId,
          timer_type: t.timerType,
          mode: t.mode,
          planned_seconds: t.plannedSeconds,
          actual_seconds: elapsed,
          started_at: t.startedAt,
          ended_at: new Date().toISOString(),
        });
        toast("تم حفظ الجلسة محليًا للمزامنة لاحقًا.");
      }
    }
    t.sessionId = null;
    t.elapsedSeconds = 0;
    if (state.currentPage === "focus" || state.currentPage === "today") {
      navigate(state.currentPage);
    }
  }

  function updateTimerDom() {
    const t = state.timer;
    const txt = t.mode === "stopwatch" ? formatMMSS(t.elapsedSeconds) : formatMMSS(t.remainingSeconds);
    const pill = document.getElementById("mini-timer-text");
    if (pill) pill.textContent = txt;
    const big = document.getElementById("focus-timer-clock");
    if (big) big.textContent = txt;
    const pbtn = document.getElementById("focus-pause-btn");
    if (pbtn) pbtn.textContent = t.running ? "إيقاف مؤقت" : "استئناف";
  }

  // AI Drawer & Chat
  function renderAiMessages(containerId) {
    const box = document.getElementById(containerId);
    if (!box) return;
    if (!state.aiMessages.length) {
      box.innerHTML = `<div class="ai-msg assistant">أهلًا بيك! أنا مساعدك الدراسي في STUDY OS. اسألني أو اختار اقتراح سريع من فوق وهظبط لك يومك فورًا.</div>`;
      return;
    }
    box.innerHTML = state.aiMessages
      .map((m, idx) => {
        let extra = "";
        if (m.pending_action) {
          extra = `<div class="row" style="margin-top:8px;">
            <button class="btn btn-primary btn-sm" onclick="StudyOS.confirmAiAction(${idx})">تأكيد التنفيذ</button>
          </div>`;
        }
        if (m.tool_calls && m.tool_calls.length) {
          extra += `<div class="muted-xs" style="margin-top:6px;">✓ تم تنفيذ: ${m.tool_calls.map((c) => esc(c.tool)).join("، ")}</div>`;
        }
        return `<div class="ai-msg ${m.role}">${esc(m.content)}${extra}</div>`;
      })
      .join("");
    box.scrollTop = box.scrollHeight;
  }

  async function sendAiMessage(text) {
    if (!text.trim()) return;
    state.aiMessages.push({ role: "user", content: text });
    renderAiMessages("ai-drawer-messages");
    renderAiMessages("ai-page-messages");
    try {
      const res = await api("/api/ai/chat", {
        method: "POST",
        body: JSON.stringify({
          message: text,
          conversation_id: state.conversationId,
          current_page: state.currentPage,
        }),
      });
      state.conversationId = res.conversation_id;
      state.aiMessages.push({
        role: "assistant",
        content: res.reply,
        tool_calls: res.tool_calls || [],
        pending_action: res.pending_action || null,
      });
      renderAiMessages("ai-drawer-messages");
      renderAiMessages("ai-page-messages");
      if (res.tool_calls && res.tool_calls.length && state.currentPage !== "ai") {
        navigate(state.currentPage);
      }
    } catch (e) {
      toast(e.message);
    }
  }

  async function confirmAiAction(msgIndex) {
    const msg = state.aiMessages[msgIndex];
    if (!msg || !msg.pending_action) return;
    try {
      await api("/api/ai/confirm-action", {
        method: "POST",
        body: JSON.stringify({ tool: msg.pending_action.tool, args: msg.pending_action.args }),
      });
      msg.pending_action = null;
      state.aiMessages.push({ role: "assistant", content: "تم تأكيد وتنفيذ التعديل بنجاح وتحديث جدولك." });
      renderAiMessages("ai-drawer-messages");
      renderAiMessages("ai-page-messages");
      toast("تم تنفيذ التعديل بنجاح.");
      navigate(state.currentPage);
    } catch (e) {
      toast(e.message);
    }
  }

  async function navigate(page, opts = {}) {
    state.currentPage = page;
    if (opts.subjectId) state.selectedSubjectId = opts.subjectId;
    document.querySelectorAll(".nav-item").forEach((b) => {
      b.classList.toggle("active", b.dataset.page === page || (page === "subject-detail" && b.dataset.page === "subjects"));
    });
    const meta = PAGE_META[page] || ["STUDY OS", ""];
    document.getElementById("page-title").textContent = meta[0];
    document.getElementById("page-subtitle").textContent = meta[1];
    document.getElementById("ai-context-badge").textContent = `متصل بسياق: ${meta[0]}`;
    document.getElementById("sidebar").classList.remove("mobile-open");

    const root = document.getElementById("page-root");
    root.innerHTML = `<div class="loading-state">جاري التحميل...</div>`;
    try {
      await window.StudyOSPages.render(page, root);
    } catch (e) {
      root.innerHTML = `<div class="card"><p class="error-text">${esc(e.message)}</p></div>`;
    }
  }

  async function init() {
    applyTheme(localStorage.getItem("study_os_theme") || "system");

    // Populate AI drawer quick chips
    const chipsEl = document.getElementById("ai-drawer-chips");
    chipsEl.innerHTML = QUICK_AI_PROMPTS.map(
      (q) => `<button class="btn btn-sm" onclick="StudyOS.sendAiMessage('${q}')">${q}</button>`
    ).join("");

    // Bind navigation
    document.getElementById("nav-links").addEventListener("click", (e) => {
      const btn = e.target.closest(".nav-item");
      if (btn) navigate(btn.dataset.page);
    });
    document.getElementById("collapse-sidebar-btn").onclick = () =>
      document.getElementById("sidebar").classList.toggle("collapsed");
    document.getElementById("mobile-menu-btn").onclick = () =>
      document.getElementById("sidebar").classList.toggle("mobile-open");
    document.getElementById("mini-timer-pill").onclick = () => navigate("focus");
    document.getElementById("theme-toggle-btn").onclick = () => {
      const cur = document.documentElement.getAttribute("data-theme");
      applyTheme(cur === "dark" ? "light" : "dark");
    };
    document.getElementById("open-ai-drawer-btn").onclick = () => {
      document.getElementById("ai-drawer").classList.remove("hidden");
      renderAiMessages("ai-drawer-messages");
    };
    document.getElementById("close-ai-drawer-btn").onclick = () =>
      document.getElementById("ai-drawer").classList.add("hidden");
    document.getElementById("ai-drawer-form").onsubmit = (e) => {
      e.preventDefault();
      const inp = document.getElementById("ai-drawer-input");
      const val = inp.value;
      inp.value = "";
      sendAiMessage(val);
    };
    document.getElementById("modal-close").onclick = closeModal;
    document.getElementById("modal-backdrop").onclick = (e) => {
      if (e.target.id === "modal-backdrop") closeModal();
    };
    document.getElementById("logout-btn").onclick = async () => {
      await fetch("/api/auth/logout", { method: "POST" });
      state.token = "";
      localStorage.removeItem("study_os_token");
      showAuth();
    };

    // Auth forms
    document.getElementById("login-form").onsubmit = async (e) => {
      e.preventDefault();
      const err = document.getElementById("auth-error");
      err.classList.add("hidden");
      try {
        const res = await fetch("/api/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email: document.getElementById("login-email").value,
            password: document.getElementById("login-password").value,
          }),
        });
        if (!res.ok) throw new Error((await res.json()).detail || "فشل تسجيل الدخول");
        const data = await res.json();
        state.token = data.token;
        state.user = data.user;
        localStorage.setItem("study_os_token", data.token);
        hideAuth();
        navigate("today");
      } catch (ex) {
        err.textContent = ex.message;
        err.classList.remove("hidden");
      }
    };

    document.getElementById("demo-login-btn").onclick = async () => {
      const res = await fetch("/api/auth/demo-login", { method: "POST" });
      const data = await res.json();
      state.token = data.token;
      state.user = data.user;
      localStorage.setItem("study_os_token", data.token);
      hideAuth();
      navigate("today");
    };

    // Offline listeners
    const syncOfflineUi = () => {
      document.getElementById("offline-pill").classList.toggle("hidden", navigator.onLine);
      if (navigator.onLine) flushOfflineQueue();
    };
    window.addEventListener("online", syncOfflineUi);
    window.addEventListener("offline", syncOfflineUi);
    syncOfflineUi();

    // Auto-authenticate local student session if first visit
    try {
      state.user = await api("/api/auth/me");
      hideAuth();
      navigate("today");
    } catch {
      const res = await fetch("/api/auth/demo-login", { method: "POST" });
      if (res.ok) {
        const data = await res.json();
        state.token = data.token;
        state.user = data.user;
        localStorage.setItem("study_os_token", data.token);
        hideAuth();
        navigate("today");
      } else {
        showAuth();
      }
    }
  }

  document.addEventListener("DOMContentLoaded", init);

  return {
    state,
    api,
    esc,
    toast,
    navigate,
    openModal,
    closeModal,
    applyTheme,
    formatMMSS,
    startFocusTimer,
    togglePauseTimer,
    finishFocusTimer,
    sendAiMessage,
    confirmAiAction,
    renderAiMessages,
    QUICK_AI_PROMPTS,
  };
})();
