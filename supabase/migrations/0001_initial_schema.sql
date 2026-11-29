-- STUDY OS — Supabase / PostgreSQL Migration (23 Tables + Row Level Security)
-- Run via Supabase SQL Editor or `supabase db push`

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. profiles
CREATE TABLE IF NOT EXISTS public.profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    email TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL DEFAULT 'طالب الثانوية العامة',
    grade TEXT NOT NULL DEFAULT 'الصف الثالث الثانوي',
    education_system TEXT NOT NULL DEFAULT 'الثانوية العامة المصرية',
    track TEXT NOT NULL DEFAULT 'علمي رياضة',
    timezone TEXT NOT NULL DEFAULT 'Asia/Kuwait',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. subjects
CREATE TABLE IF NOT EXISTS public.subjects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'general',
    is_math BOOLEAN NOT NULL DEFAULT FALSE,
    is_daily_habit BOOLEAN NOT NULL DEFAULT FALSE,
    daily_habit_minutes INTEGER NOT NULL DEFAULT 0,
    color TEXT NOT NULL DEFAULT '#3B6E8C',
    priority_weight INTEGER NOT NULL DEFAULT 5 CHECK (priority_weight BETWEEN 1 AND 10),
    default_old_speed NUMERIC(3,1) NOT NULL DEFAULT 2.0,
    default_new_speed NUMERIC(3,1) NOT NULL DEFAULT 1.5,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_pg_subjects_user ON public.subjects(user_id);

-- 3. lectures
CREATE TABLE IF NOT EXISTS public.lectures (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    subject_id UUID NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    lecture_number INTEGER NOT NULL,
    full_title TEXT NOT NULL,
    lesson_name TEXT NOT NULL DEFAULT '',
    lecture_type TEXT NOT NULL CHECK (lecture_type IN ('old', 'new')),
    raw_duration_minutes INTEGER NOT NULL DEFAULT 180 CHECK (raw_duration_minutes > 0),
    watch_speed NUMERIC(3,1) NOT NULL DEFAULT 2.0 CHECK (watch_speed > 0),
    expected_watch_minutes INTEGER NOT NULL DEFAULT 90,
    actual_watch_minutes INTEGER NOT NULL DEFAULT 0,
    homework_required BOOLEAN NOT NULL DEFAULT TRUE,
    homework_mode TEXT NOT NULL DEFAULT 'half' CHECK (homework_mode IN ('none', 'half', 'full')),
    expected_homework_minutes INTEGER NOT NULL DEFAULT 60,
    actual_homework_minutes INTEGER NOT NULL DEFAULT 0,
    homework_completion_pct INTEGER NOT NULL DEFAULT 0 CHECK (homework_completion_pct BETWEEN 0 AND 100),
    problems_solved INTEGER NOT NULL DEFAULT 0,
    review_problems TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'not_started' CHECK (
        status IN ('not_started', 'watching', 'watched', 'solving_homework', 'completed', 'needs_review')
    ),
    added_date DATE NOT NULL DEFAULT CURRENT_DATE,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_pg_lectures_user_subj ON public.lectures(user_id, subject_id);

-- 4. lecture_sessions
CREATE TABLE IF NOT EXISTS public.lecture_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    lecture_id UUID NOT NULL REFERENCES public.lectures(id) ON DELETE CASCADE,
    phase TEXT NOT NULL CHECK (phase IN ('watch', 'homework', 'review')),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes >= 0),
    problems_count INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    started_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. assignments
CREATE TABLE IF NOT EXISTS public.assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    subject_id UUID NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    lecture_id UUID REFERENCES public.lectures(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'full' CHECK (mode IN ('half', 'full', 'exam')),
    expected_minutes INTEGER NOT NULL DEFAULT 60,
    actual_minutes INTEGER NOT NULL DEFAULT 0,
    completion_pct INTEGER NOT NULL DEFAULT 0 CHECK (completion_pct BETWEEN 0 AND 100),
    problems_total INTEGER NOT NULL DEFAULT 0,
    problems_solved INTEGER NOT NULL DEFAULT 0,
    due_date DATE,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'in_progress', 'completed', 'overdue')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. schedules
CREATE TABLE IF NOT EXISTS public.schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    schedule_date DATE NOT NULL,
    plan_type TEXT NOT NULL DEFAULT 'daily' CHECK (
        plan_type IN ('daily', 'weekly', 'monthly', 'rescue', 'catchup', 'exam_review')
    ),
    available_minutes INTEGER NOT NULL DEFAULT 0,
    planned_minutes INTEGER NOT NULL DEFAULT 0,
    deficit_minutes INTEGER NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. tasks
CREATE TABLE IF NOT EXISTS public.tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    schedule_id UUID REFERENCES public.schedules(id) ON DELETE SET NULL,
    subject_id UUID REFERENCES public.subjects(id) ON DELETE SET NULL,
    lecture_id UUID REFERENCES public.lectures(id) ON DELETE SET NULL,
    assignment_id UUID REFERENCES public.assignments(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    lesson_name TEXT NOT NULL DEFAULT '',
    task_type TEXT NOT NULL,
    scheduled_date DATE NOT NULL,
    start_time TEXT,
    end_time TEXT,
    expected_minutes INTEGER NOT NULL DEFAULT 45 CHECK (expected_minutes > 0),
    actual_minutes INTEGER NOT NULL DEFAULT 0,
    priority INTEGER NOT NULL DEFAULT 3 CHECK (priority BETWEEN 1 AND 5),
    priority_reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    postpone_reason TEXT NOT NULL DEFAULT '',
    postpone_count INTEGER NOT NULL DEFAULT 0,
    is_pinned BOOLEAN NOT NULL DEFAULT FALSE,
    is_recurring BOOLEAN NOT NULL DEFAULT FALSE,
    recurrence_rule TEXT NOT NULL DEFAULT '',
    parent_task_id UUID REFERENCES public.tasks(id) ON DELETE SET NULL,
    part_index INTEGER NOT NULL DEFAULT 0,
    part_total INTEGER NOT NULL DEFAULT 0,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_pg_tasks_user_date ON public.tasks(user_id, scheduled_date);

-- 8-23: Remaining normalized tables
CREATE TABLE IF NOT EXISTS public.recurring_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    event_type TEXT NOT NULL,
    days_of_week TEXT NOT NULL DEFAULT '0,1,2,3,4,5,6',
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL DEFAULT 30,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.academic_classes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    subject_id UUID REFERENCES public.subjects(id) ON DELETE SET NULL,
    subject_name TEXT NOT NULL,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.focus_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    task_id UUID REFERENCES public.tasks(id) ON DELETE SET NULL,
    subject_id UUID REFERENCES public.subjects(id) ON DELETE SET NULL,
    lecture_id UUID REFERENCES public.lectures(id) ON DELETE SET NULL,
    timer_type TEXT NOT NULL DEFAULT 'focus',
    mode TEXT NOT NULL DEFAULT 'countdown',
    planned_seconds INTEGER NOT NULL DEFAULT 1500,
    actual_seconds INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'running',
    source TEXT NOT NULL DEFAULT 'web',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ,
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.daily_goals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    goal_date DATE NOT NULL,
    target_study_minutes INTEGER NOT NULL DEFAULT 300,
    target_tasks_count INTEGER NOT NULL DEFAULT 5,
    actual_study_minutes INTEGER NOT NULL DEFAULT 0,
    completed_tasks_count INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, goal_date)
);

CREATE TABLE IF NOT EXISTS public.weekly_goals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    week_start_date DATE NOT NULL,
    target_study_hours NUMERIC(5,2) NOT NULL DEFAULT 30.0,
    target_lectures_count INTEGER NOT NULL DEFAULT 7,
    target_french_days INTEGER NOT NULL DEFAULT 6,
    focus_subject_id UUID REFERENCES public.subjects(id) ON DELETE SET NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, week_start_date)
);

CREATE TABLE IF NOT EXISTS public.achievements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    code TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'consistency',
    target_value INTEGER NOT NULL DEFAULT 1,
    current_value INTEGER NOT NULL DEFAULT 0,
    unlocked BOOLEAN NOT NULL DEFAULT FALSE,
    unlocked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, code)
);

CREATE TABLE IF NOT EXISTS public.user_preferences (
    user_id UUID PRIMARY KEY REFERENCES public.profiles(id) ON DELETE CASCADE,
    sleep_start TEXT NOT NULL DEFAULT '23:00',
    sleep_end TEXT NOT NULL DEFAULT '07:00',
    friday_study_start TEXT NOT NULL DEFAULT '07:00',
    friday_study_end TEXT NOT NULL DEFAULT '11:00',
    buffer_minutes_per_day INTEGER NOT NULL DEFAULT 45,
    break_between_sessions_minutes INTEGER NOT NULL DEFAULT 15,
    default_pomodoro_minutes INTEGER NOT NULL DEFAULT 25,
    default_math_session_minutes INTEGER NOT NULL DEFAULT 60,
    short_break_minutes INTEGER NOT NULL DEFAULT 5,
    long_break_minutes INTEGER NOT NULL DEFAULT 15,
    theme TEXT NOT NULL DEFAULT 'system',
    reduce_motion BOOLEAN NOT NULL DEFAULT FALSE,
    quran_daily_pages_goal INTEGER NOT NULL DEFAULT 4,
    timer_opacity NUMERIC(3,2) NOT NULL DEFAULT 0.92,
    timer_x INTEGER NOT NULL DEFAULT 40,
    timer_y INTEGER NOT NULL DEFAULT 40,
    timer_width INTEGER NOT NULL DEFAULT 280,
    timer_height INTEGER NOT NULL DEFAULT 90,
    notifications_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.prayer_settings (
    user_id UUID PRIMARY KEY REFERENCES public.profiles(id) ON DELETE CASCADE,
    country TEXT NOT NULL DEFAULT 'Kuwait',
    city TEXT NOT NULL DEFAULT 'Kuwait City',
    latitude DOUBLE PRECISION NOT NULL DEFAULT 29.3759,
    longitude DOUBLE PRECISION NOT NULL DEFAULT 47.9774,
    timezone TEXT NOT NULL DEFAULT 'Asia/Kuwait',
    calculation_method TEXT NOT NULL DEFAULT 'Kuwait',
    asr_method TEXT NOT NULL DEFAULT 'Standard',
    pre_alert_minutes INTEGER NOT NULL DEFAULT 10,
    alert_fajr BOOLEAN NOT NULL DEFAULT TRUE,
    alert_dhuhr BOOLEAN NOT NULL DEFAULT TRUE,
    alert_asr BOOLEAN NOT NULL DEFAULT TRUE,
    alert_maghrib BOOLEAN NOT NULL DEFAULT TRUE,
    alert_isha BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.prayer_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    prayer_date DATE NOT NULL,
    prayer_name TEXT NOT NULL,
    scheduled_time TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    logged_at TIMESTAMPTZ,
    UNIQUE(user_id, prayer_date, prayer_name)
);

CREATE TABLE IF NOT EXISTS public.quran_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    log_date DATE NOT NULL,
    pages_read INTEGER NOT NULL DEFAULT 0,
    surah_name TEXT NOT NULL DEFAULT '',
    from_ayah INTEGER NOT NULL DEFAULT 0,
    to_ayah INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.azkar_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    log_date DATE NOT NULL,
    category TEXT NOT NULL,
    zekr_key TEXT NOT NULL,
    count_done INTEGER NOT NULL DEFAULT 0,
    target_count INTEGER NOT NULL DEFAULT 1,
    completed BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, log_date, category, zekr_key)
);

CREATE TABLE IF NOT EXISTS public.notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    notif_type TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    scheduled_for TIMESTAMPTZ NOT NULL,
    is_important BOOLEAN NOT NULL DEFAULT FALSE,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    is_dismissed BOOLEAN NOT NULL DEFAULT FALSE,
    linked_task_id UUID REFERENCES public.tasks(id) ON DELETE SET NULL,
    linked_route TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.ai_conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'محادثة جديدة',
    context_page TEXT NOT NULL DEFAULT 'today',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.ai_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES public.ai_conversations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    tool_calls_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    pending_action_json JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.activity_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    actor TEXT NOT NULL DEFAULT 'user',
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL DEFAULT '',
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.schedule_revisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'user',
    snapshot_json JSONB NOT NULL,
    is_reverted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Enable Row Level Security on every user-owned table
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOR tbl IN
        SELECT unnest(ARRAY[
            'profiles','subjects','lectures','lecture_sessions','assignments',
            'schedules','tasks','recurring_events','academic_classes','focus_sessions',
            'daily_goals','weekly_goals','achievements','user_preferences',
            'prayer_settings','prayer_logs','quran_logs','azkar_logs','notifications',
            'ai_conversations','ai_messages','activity_logs','schedule_revisions'
        ])
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
        IF tbl = 'profiles' THEN
            EXECUTE format(
                'CREATE POLICY %I ON public.profiles FOR ALL USING (auth.uid() = id) WITH CHECK (auth.uid() = id);',
                'rls_own_' || tbl
            );
        ELSE
            EXECUTE format(
                'CREATE POLICY %I ON public.%I FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);',
                'rls_own_' || tbl, tbl
            );
        END IF;
    END LOOP;
END $$;
