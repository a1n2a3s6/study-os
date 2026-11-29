-- STUDY OS — Migration 0002: Weekly Lecture Intake, Scheduling Runs & AI Provider Management
-- Safe additive migration: preserves all existing data and 49 backlog lectures.

CREATE TABLE IF NOT EXISTS public.lecture_release_batches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    week_key TEXT NOT NULL,
    week_number INTEGER NOT NULL,
    release_date DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'reviewing', 'published', 'completed')),
    auto_publish BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT NOT NULL DEFAULT '',
    published_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, week_key)
);

ALTER TABLE public.lectures
    ADD COLUMN IF NOT EXISTS lecture_source TEXT NOT NULL DEFAULT 'backlog_seed',
    ADD COLUMN IF NOT EXISTS release_batch_id UUID REFERENCES public.lecture_release_batches(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS release_date DATE,
    ADD COLUMN IF NOT EXISTS lecture_url TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS scheduling_status TEXT NOT NULL DEFAULT 'unscheduled';

CREATE TABLE IF NOT EXISTS public.lecture_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    connector_type TEXT NOT NULL DEFAULT 'official_api',
    base_url TEXT NOT NULL DEFAULT '',
    config_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    last_synced_at TIMESTAMPTZ,
    last_status TEXT NOT NULL DEFAULT 'idle',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.provider_configs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    provider_key TEXT NOT NULL,
    display_name TEXT NOT NULL,
    base_url TEXT NOT NULL,
    api_key_encrypted TEXT NOT NULL DEFAULT '',
    api_key_masked TEXT NOT NULL DEFAULT '',
    selected_model TEXT NOT NULL DEFAULT '',
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    is_free_tier_available BOOLEAN NOT NULL DEFAULT FALSE,
    pricing_note TEXT NOT NULL DEFAULT '',
    connection_status TEXT NOT NULL DEFAULT 'untested',
    rate_limit_info TEXT NOT NULL DEFAULT '',
    last_tested_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, provider_key)
);

CREATE TABLE IF NOT EXISTS public.available_ai_models (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    provider_key TEXT NOT NULL,
    model_id TEXT NOT NULL,
    model_name TEXT NOT NULL,
    is_free BOOLEAN NOT NULL DEFAULT FALSE,
    prompt_price_per_1m DOUBLE PRECISION,
    completion_price_per_1m DOUBLE PRECISION,
    context_length INTEGER NOT NULL DEFAULT 0,
    supports_tools BOOLEAN NOT NULL DEFAULT FALSE,
    supports_structured_output BOOLEAN NOT NULL DEFAULT FALSE,
    supports_vision BOOLEAN NOT NULL DEFAULT FALSE,
    pricing_verified BOOLEAN NOT NULL DEFAULT FALSE,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, provider_key, model_id)
);

CREATE TABLE IF NOT EXISTS public.ai_model_evaluations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    provider_key TEXT NOT NULL,
    model_id TEXT NOT NULL,
    tool_calling_score DOUBLE PRECISION,
    planning_score DOUBLE PRECISION,
    arabic_score DOUBLE PRECISION,
    structured_output_score DOUBLE PRECISION,
    speed_score DOUBLE PRECISION,
    reliability_score DOUBLE PRECISION,
    weighted_total DOUBLE PRECISION,
    latency_ms INTEGER,
    is_complete BOOLEAN NOT NULL DEFAULT FALSE,
    selection_reason TEXT NOT NULL DEFAULT '',
    evaluated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.ai_model_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    role_key TEXT NOT NULL,
    primary_provider TEXT NOT NULL DEFAULT 'openrouter',
    primary_model TEXT NOT NULL DEFAULT 'openrouter/free',
    backup_provider TEXT NOT NULL DEFAULT '',
    backup_model TEXT NOT NULL DEFAULT '',
    auto_fallback BOOLEAN NOT NULL DEFAULT TRUE,
    free_only_mode BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, role_key)
);

CREATE TABLE IF NOT EXISTS public.scheduling_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    batch_id UUID REFERENCES public.lecture_release_batches(id) ON DELETE SET NULL,
    week_start_date DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'preview',
    total_watch_minutes INTEGER NOT NULL DEFAULT 0,
    total_homework_minutes INTEGER NOT NULL DEFAULT 0,
    math_minutes INTEGER NOT NULL DEFAULT 0,
    other_minutes INTEGER NOT NULL DEFAULT 0,
    available_week_minutes INTEGER NOT NULL DEFAULT 0,
    deficit_minutes INTEGER NOT NULL DEFAULT 0,
    pressure_level TEXT NOT NULL DEFAULT 'balanced',
    plan_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    comparison_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS public.import_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    batch_id UUID REFERENCES public.lecture_release_batches(id) ON DELETE SET NULL,
    source_type TEXT NOT NULL,
    raw_summary TEXT NOT NULL DEFAULT '',
    imported_count INTEGER NOT NULL DEFAULT 0,
    skipped_duplicates INTEGER NOT NULL DEFAULT 0,
    missing_fields_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    status TEXT NOT NULL DEFAULT 'completed',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Enable RLS on all new tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOR tbl IN
        SELECT unnest(ARRAY[
            'lecture_release_batches','lecture_sources','provider_configs',
            'available_ai_models','ai_model_evaluations','ai_model_assignments',
            'scheduling_runs','import_jobs'
        ])
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format(
            'CREATE POLICY %I ON public.%I FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);',
            'rls_own_' || tbl, tbl
        );
    END LOOP;
END $$;
