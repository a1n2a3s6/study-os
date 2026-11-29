# STUDY OS — نظام التشغيل الدراسي الشخصي الذكي
> **«كل يوم محسوب. كل خطوة بتقربك.»**

منصة متكاملة لإدارة الدراسة والحياة اليومية لطلاب الثانوية العامة (مجهزة مسبقًا ببيانات طالب الصف الثالث الثانوي — علمي رياضة: 8 مواد، 49 محاضرة متراكمة بأسمائها الكاملة، 13 حصة أسبوعية ثابتة، وقاعدة يوم الجمعة 07:00–11:00).

---

## 1. البنية المعمارية (Architecture) ومبررات الـ Stack

| الطبقة | التقنية المختارة | المبرر العملي |
| :--- | :--- | :--- |
| **Backend & API** | Python 3.11 + FastAPI + Uvicorn | سريع جدًا، آمن بالأنواع عبر Pydantic، يعمل فورًا على أي جهاز متوسط دون استهلاك ذاكرة عالٍ. |
| **Database** | SQLite (WAL + Foreign Keys) + ترحيلات Supabase PostgreSQL & RLS | يعمل محليًا فورًا دون تعقيد، مع ملف `supabase/migrations/0001_initial_schema.sql` جاهز للنشر السحابي بـ 23 جدولًا وسياسات Row Level Security. |
| **Frontend UI** | RTL Arabic SPA (HTML5 + CSS Design System + Vanilla ES Modules) | خفيف جدًا، سريع الاستجابة على الكمبيوتر والهاتف، يدعم الوضع الفاتح والليلي والتلقائي و`Reduce Motion` والعمل غير المتصل (Offline Queue). |
| **Desktop Companion** | Tauri v2 (Rust + Win32 `HWND_TOPMOST`) | مؤقت عائم حقيقي 280×90 بكسل فوق جميع النوافذ ووضع Full Screen على Windows باستهلاك موارد ضئيل، مع اختصار `Ctrl+Shift+T` وبناء تلقائي عبر GitHub Actions. |
| **Prayer Times** | محرك فلكي حقيقي (NOAA/PrayTimes) + مزامنة اختيارية مع AlAdhan API | لا توجد مواقيت ثابتة داخل الكود؛ يحسب المواقيت بدقة حسب الإحداثيات والتاريخ وطريقة الحساب (الكويت افتراضيًا `Asia/Kuwait`). |
| **AI Companion** | طبقة مزوّد مستقلة + 14 أداة داخلية محمية + مدرب محلي باللهجة المصرية | يعمل فورًا بدون مفتاح API، ويتصل بأي مزود خارجي (OpenAI / Gemini / Anthropic / Ollama) عبر `.env` على الخادم فقط. |
| **PDF Export** | WeasyPrint (HTML RTL → PDF) | تصدير جداول PDF باللغة العربية بتشكيل وتنسيق ممتاز. |

---

## 2. هيكل المشروع

```text
study-os/
├── run.py                                  # تشغيل مباشر بأمر واحد
├── requirements.txt                        # اعتماديات Python
├── .env.example                            # نموذج متغيرات البيئة الآمنة
├── backend/
│   ├── config.py                           # تحميل الإعدادات من .env
│   ├── database.py                         # مخطط قاعدة البيانات (23 جدولًا)
│   ├── auth.py                             # PBKDF2 + HS256 JWT + Cookies
│   ├── seed.py                             # بيانات الطالب الحقيقية (8 مواد، 49 محاضرة، 13 حصة)
│   ├── main.py                             # واجهة REST API الكاملة لجميع الأقسام الـ 18
│   └── services/
│       ├── scheduler.py                    # محرك الجدولة الذكي + منع التعارض + التراجع
│       ├── prayer_times.py                 # محرك مواقيت الصلاة الفلكي الحقيقي
│       ├── spiritual_data.py               # آيات قرآنية موثقة + أذكار + رسائل هادئة
│       ├── analytics.py                    # التحليلات الفعلية + الإنجازات + التقرير الأسبوعي
│       ├── ai_companion.py                 # المساعد الذكي + 14 أداة آمنة + تأكيد العمليات
│       └── exporter.py                     # تصدير PDF عربي + CSV + JSON نسخ احتياطي واستعادة
├── frontend/
│   ├── index.html                          # الهيكل الرئيسي RTL + لوحة المساعد العائمة
│   ├── styles.css                          # نظام التصميم الهادئ (فاتح/ليلي/متجاوب)
│   ├── app.js                              # التحكم بالمؤقت + Offline Queue + المصادقة
│   └── pages.js                            # الصفحات الـ 18 الكاملة
├── supabase/
│   └── migrations/0001_initial_schema.sql  # ترحيل PostgreSQL/Supabase مع RLS
├── desktop-tauri/                          # تطبيق Windows المرافق للمؤقت العائم
│   ├── src-tauri/Cargo.toml
│   ├── src-tauri/tauri.conf.json
│   ├── src-tauri/build.rs
│   ├── src-tauri/src/main.rs
│   └── ui/index.html
├── .github/workflows/build-windows.yml     # بناء تلقائي لملف Windows (.msi/.exe)
└── tests/
    └── test_study_os.py                    # اختبارات شاملة آلية عبر Pytest
```

---

## 3. طريقة التشغيل السريع

```bash
# 1. تثبيت الاعتماديات
pip install -r requirements.txt

# 2. (اختياري) نسخ ملف الإعدادات
cp .env.example .env

# 3. تشغيل المنصة
python run.py
```

افتح المتصفح على: `http://127.0.0.1:8000`
- **الحساب المحلي المجهز مسبقًا:** `student@studyos.local` / كلمة المرور: `studyos2026` (مع زر دخول سريع).

---

## 4. إعداد قاعدة البيانات (محليًا أو عبر Supabase)
- **محليًا:** يتم إنشاء قاعدة البيانات `data/study_os.db` وتعبئتها بالبيانات الحقيقية تلقائيًا عند أول تشغيل لـ `python run.py`.
- **سحابيًا (Supabase):** افتح **SQL Editor** في مشروع Supabase الخاص بك، والصق محتوى `supabase/migrations/0001_initial_schema.sql` وشغّله لإنشاء الجداول الـ 23 مع تفعيل Row Level Security.

---

## 5. ربط الذكاء الاصطناعي الخارجي (اختياري)
يعمل المساعد الدراسي الذكي فورًا بدون أي مفتاح خارجي عبر المدرب المحلي المدمج باللهجة المصرية. لربطه بموديل خارجي، عدّل ملف `.env`:
```env
AI_PROVIDER=openai        # أو gemini أو openai_compatible
AI_API_KEY=your-real-key
AI_MODEL=gpt-4o-mini
```
*لا يتم إرسال أي مفتاح API إلى الواجهة الأمامية إطلاقًا.*

---

## 6. بناء وتشغيل المؤقت العائم على Windows (Tauri v2)
- **محليًا على Windows:** بعد تثبيت [Rust](https://rustup.rs/) وWebView2:
  ```bash
  cd desktop-tauri/src-tauri
  cargo install tauri-cli --version "^2"
  cargo tauri build
  ```
- **تلقائيًا عبر GitHub Actions (بدون تثبيت Rust محليًا):** ارفع المشروع إلى GitHub وشغّل Workflow باسم **Build STUDY OS Windows Floating Timer (Tauri v2)** من تبويب Actions لتحميل ملف التثبيت `.msi` و`.exe` جاهزًا.
- **الاستخدام:** شغّل تطبيق `STUDY OS Timer` أثناء تشغيل الخادم المحلي؛ استخدم `Ctrl+Shift+T` لإخفاء المؤقت وإظهاره من فوق أي فيديو أو تطبيق.
