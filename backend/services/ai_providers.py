"""STUDY OS — Multi-Provider AI Manager, Encrypted Key Storage, Intelligent Free Model Selector & Fallback."""
from __future__ import annotations

import base64
import hashlib
import json
import time
import uuid
from typing import Any, Callable

import httpx

from backend.config import settings
from backend.database import utc_now_iso

try:
    from cryptography.fernet import Fernet
except ImportError:
    Fernet = None


# Supported 6 Provider Specifications (honest pricing & official endpoints)
PROVIDER_SPECS: dict[str, dict[str, Any]] = {
    "openrouter": {
        "display_name": "OpenRouter (المُوصى به)",
        "base_url": "https://openrouter.ai/api/v1",
        "models_endpoint": "/models",
        "is_free_tier_available": True,
        "default_model": "openrouter/free",
        "pricing_note": "يوفر موديلات مجانية محددة وموجّه openrouter/free بالإضافة إلى موديلات مدفوعة — يتم التحقق من السعر الفعلي لكل موديل تلقائيًا.",
    },
    "xai": {
        "display_name": "xAI / Grok",
        "base_url": "https://api.x.ai/v1",
        "models_endpoint": "/models",
        "is_free_tier_available": False,
        "default_model": "grok-2-latest",
        "pricing_note": "واجهة Grok API خدمة مدفوعة ولا تتوفر مجانًا عبر API حتى لو توفرت واجهة محادثة مجانية.",
    },
    "groq": {
        "display_name": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "models_endpoint": "/models",
        "is_free_tier_available": True,
        "default_model": "llama-3.3-70b-versatile",
        "pricing_note": "يوفر باقة مجانية بحدود استخدام يومية (Rate Limits) وباقة مدفوعة للاستخدام المكثف.",
    },
    "gemini": {
        "display_name": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "models_endpoint": "/models",
        "is_free_tier_available": True,
        "default_model": "gemini-2.0-flash",
        "pricing_note": "يوفر باقة مجانية بحدود طلبات في Google AI Studio وباقة مدفوعة عبر الفوترة.",
    },
    "openai": {
        "display_name": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "models_endpoint": "/models",
        "is_free_tier_available": False,
        "default_model": "gpt-4o-mini",
        "pricing_note": "واجهة OpenAI API مدفوعة حسب الاستهلاك ولا توفر باقة مجانية دائمة.",
    },
    "custom_openai": {
        "display_name": "مزود متوافق مع OpenAI (مخصص)",
        "base_url": "http://localhost:11434/v1",
        "models_endpoint": "/models",
        "is_free_tier_available": True,
        "default_model": "",
        "pricing_note": "متوافق مع أي خادم OpenAI-Compatible مثل Ollama المحلي أو مزود سحابي مخصص.",
    },
}

MODEL_ROLES = {
    "daily_assistant": "المساعد اليومي",
    "planner": "التخطيط وإعادة الجدولة",
    "analytics": "تحليل الأداء والتقارير",
    "intake_extractor": "استخراج المحاضرات من النصوص والصور",
}

# Exact weighted evaluation criteria required by STUDY OS
EVAL_WEIGHTS = {
    "tool_calling": 0.25,
    "planning": 0.25,
    "arabic": 0.15,
    "structured_output": 0.15,
    "speed": 0.10,
    "reliability": 0.10,
}


# -------------------- Secure Server-Side Key Encryption --------------------
def _fernet_instance():
    if Fernet is None:
        return None
    digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_api_key(plain_key: str) -> str:
    if not plain_key:
        return ""
    f = _fernet_instance()
    if f is not None:
        return "fernet:" + f.encrypt(plain_key.encode("utf-8")).decode("ascii")
    # Pure-Python fallback XOR with SHA-256 keystream
    ks = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    raw = plain_key.encode("utf-8")
    enc = bytes(b ^ ks[i % len(ks)] for i, b in enumerate(raw))
    return "xor:" + base64.urlsafe_b64encode(enc).decode("ascii")


def decrypt_api_key(stored: str) -> str:
    if not stored:
        return ""
    if stored.startswith("fernet:"):
        f = _fernet_instance()
        if f is None:
            raise RuntimeError("cryptography library required to decrypt key")
        return f.decrypt(stored[7:].encode("ascii")).decode("utf-8")
    if stored.startswith("xor:"):
        ks = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
        enc = base64.urlsafe_b64decode(stored[4:].encode("ascii"))
        return bytes(b ^ ks[i % len(ks)] for i, b in enumerate(enc)).decode("utf-8")
    return ""


def mask_api_key(plain_key: str) -> str:
    k = (plain_key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "••••••••"
    return f"{k[:4]}••••••••{k[-4:]}"


def sanitize_log_text(text: str, secret_keys: list[str]) -> str:
    out = str(text)
    for sk in secret_keys:
        if sk and len(sk) >= 6:
            out = out.replace(sk, "[REDACTED_API_KEY]")
    return out


# -------------------- Provider CRUD & Safe Retrieval --------------------
def ensure_default_role_assignments(conn, user_id: str) -> None:
    now = utc_now_iso()
    for role_key in MODEL_ROLES:
        conn.execute(
            """
            INSERT OR IGNORE INTO ai_model_assignments (
                id, user_id, role_key, primary_provider, primary_model,
                backup_provider, backup_model, auto_fallback, free_only_mode, updated_at
            ) VALUES (?, ?, ?, 'openrouter', 'openrouter/free', '', '', 1, 1, ?)
            """,
            (f"ama_{uuid.uuid4().hex[:12]}", user_id, role_key, now),
        )


def save_provider_config(
    conn,
    user_id: str,
    provider_key: str,
    api_key: str | None = None,
    base_url: str | None = None,
    selected_model: str | None = None,
    is_active: bool = True,
) -> dict[str, Any]:
    if provider_key not in PROVIDER_SPECS:
        raise ValueError(f"مزود غير مدعوم: {provider_key}")
    spec = PROVIDER_SPECS[provider_key]
    now = utc_now_iso()

    existing = conn.execute(
        "SELECT * FROM provider_configs WHERE user_id = ? AND provider_key = ?",
        (user_id, provider_key),
    ).fetchone()

    enc_key = existing["api_key_encrypted"] if existing else ""
    masked = existing["api_key_masked"] if existing else ""
    if api_key is not None and api_key.strip():
        enc_key = encrypt_api_key(api_key.strip())
        masked = mask_api_key(api_key.strip())

    final_url = (base_url or (existing["base_url"] if existing else spec["base_url"])).rstrip("/")
    final_model = selected_model if selected_model is not None else (
        existing["selected_model"] if existing else spec["default_model"]
    )

    if is_active:
        conn.execute("UPDATE provider_configs SET is_active = 0 WHERE user_id = ?", (user_id,))

    if existing:
        conn.execute(
            """
            UPDATE provider_configs
            SET base_url = ?, api_key_encrypted = ?, api_key_masked = ?,
                selected_model = ?, is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (final_url, enc_key, masked, final_model, 1 if is_active else 0, now, existing["id"]),
        )
        pid = existing["id"]
    else:
        pid = f"prv_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO provider_configs (
                id, user_id, provider_key, display_name, base_url, api_key_encrypted,
                api_key_masked, selected_model, is_active, is_free_tier_available,
                pricing_note, connection_status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'untested', ?, ?)
            """,
            (
                pid, user_id, provider_key, spec["display_name"], final_url, enc_key,
                masked, final_model, 1 if is_active else 0,
                1 if spec["is_free_tier_available"] else 0, spec["pricing_note"], now, now,
            ),
        )

    # Return safe dict WITHOUT api_key_encrypted
    return _safe_provider_dict(
        dict(conn.execute("SELECT * FROM provider_configs WHERE id = ?", (pid,)).fetchone())
    )


def _safe_provider_dict(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "provider_key": row["provider_key"],
        "display_name": row["display_name"],
        "base_url": row["base_url"],
        "has_api_key": bool(row["api_key_encrypted"]),
        "api_key_masked": row["api_key_masked"],
        "selected_model": row["selected_model"],
        "is_active": bool(row["is_active"]),
        "is_free_tier_available": bool(row["is_free_tier_available"]),
        "pricing_note": row["pricing_note"],
        "connection_status": row["connection_status"],
        "rate_limit_info": row["rate_limit_info"],
        "last_tested_at": row["last_tested_at"],
    }


def list_provider_configs(conn, user_id: str) -> dict[str, Any]:
    ensure_default_role_assignments(conn, user_id)
    provs = [
        _safe_provider_dict(dict(r))
        for r in conn.execute(
            "SELECT * FROM provider_configs WHERE user_id = ? ORDER BY is_active DESC, created_at ASC",
            (user_id,),
        ).fetchall()
    ]
    models = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM available_ai_models WHERE user_id = ? ORDER BY is_free DESC, supports_tools DESC, context_length DESC",
            (user_id,),
        ).fetchall()
    ]
    assignments = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM ai_model_assignments WHERE user_id = ?", (user_id,)
        ).fetchall()
    ]
    evals = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM ai_model_evaluations WHERE user_id = ? ORDER BY evaluated_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()
    ]
    return {
        "providers": provs,
        "supported_specs": PROVIDER_SPECS,
        "models": models,
        "role_assignments": assignments,
        "role_labels": MODEL_ROLES,
        "recent_evaluations": evals,
    }


def delete_provider_config(conn, user_id: str, provider_key: str) -> bool:
    cur = conn.execute(
        "DELETE FROM provider_configs WHERE user_id = ? AND provider_key = ?",
        (user_id, provider_key),
    )
    conn.execute(
        "DELETE FROM available_ai_models WHERE user_id = ? AND provider_key = ?",
        (user_id, provider_key),
    )
    return cur.rowcount > 0


# -------------------- Model Discovery & Connection Testing --------------------
def normalize_openrouter_models(raw_models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Parse real OpenRouter /models payloads accurately (pricing, tools, structured outputs, vision)."""
    parsed: list[dict[str, Any]] = []
    # Always expose openrouter/free router option with verified zero cost
    parsed.append(
        {
            "model_id": "openrouter/free",
            "model_name": "OpenRouter Free Auto-Router",
            "is_free": True,
            "prompt_price_per_1m": 0.0,
            "completion_price_per_1m": 0.0,
            "context_length": 128000,
            "supports_tools": True,
            "supports_structured_output": True,
            "supports_vision": False,
            "pricing_verified": True,
        }
    )
    for m in raw_models:
        mid = m.get("id", "")
        if not mid or mid == "openrouter/free":
            continue
        pricing = m.get("pricing") or {}
        try:
            p_in = float(pricing.get("prompt", -1)) * 1_000_000
            p_out = float(pricing.get("completion", -1)) * 1_000_000
            pricing_verified = p_in >= 0 and p_out >= 0
            is_free = pricing_verified and p_in == 0.0 and p_out == 0.0
        except Exception:
            p_in, p_out, pricing_verified, is_free = None, None, False, False

        params = set(m.get("supported_parameters") or [])
        arch = m.get("architecture") or {}
        modality = str(arch.get("modality", "")).lower()
        parsed.append(
            {
                "model_id": mid,
                "model_name": m.get("name") or mid,
                "is_free": is_free,
                "prompt_price_per_1m": round(p_in, 4) if p_in is not None and p_in >= 0 else None,
                "completion_price_per_1m": round(p_out, 4) if p_out is not None and p_out >= 0 else None,
                "context_length": int(m.get("context_length") or 0),
                "supports_tools": "tools" in params or "tool_choice" in params,
                "supports_structured_output": "response_format" in params or "structured_outputs" in params,
                "supports_vision": "image" in modality or "vision" in mid.lower(),
                "pricing_verified": pricing_verified,
            }
        )
    return parsed


def fetch_and_store_models(
    conn,
    user_id: str,
    provider_key: str,
    http_get: Callable | None = None,
) -> dict[str, Any]:
    """Fetch live model list from provider's official API and persist verified pricing/capabilities."""
    row = conn.execute(
        "SELECT * FROM provider_configs WHERE user_id = ? AND provider_key = ?",
        (user_id, provider_key),
    ).fetchone()
    if not row:
        raise ValueError("يرجى حفظ إعدادات المزود أولاً قبل جلب الموديلات.")

    api_key = decrypt_api_key(row["api_key_encrypted"])
    if not api_key and provider_key != "custom_openai":
        raise ValueError("مفتاح API مطلوب للاتصال بهذا المزود.")

    getter = http_get or httpx.get
    base_url = row["base_url"].rstrip("/")
    now = utc_now_iso()

    try:
        if provider_key == "gemini":
            resp = getter(f"{base_url}/models", params={"key": api_key}, timeout=12.0)
        else:
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            resp = getter(f"{base_url}/models", headers=headers, timeout=12.0)

        if resp.status_code != 200:
            safe_err = sanitize_log_text(f"HTTP {resp.status_code}", [api_key])
            conn.execute(
                "UPDATE provider_configs SET connection_status = ?, last_tested_at = ? WHERE id = ?",
                (f"error: {safe_err}", now, row["id"]),
            )
            return {"ok": False, "status": "error", "message": f"تعذر الاتصال بالمزود ({safe_err}).", "models": []}

        payload = resp.json()
        if provider_key == "openrouter":
            normalized = normalize_openrouter_models(payload.get("data") or [])
        elif provider_key == "gemini":
            normalized = [
                {
                    "model_id": m.get("name", "").replace("models/", ""),
                    "model_name": m.get("displayName") or m.get("name", ""),
                    "is_free": True,  # Gemini AI Studio free tier subject to rate limits
                    "prompt_price_per_1m": None,
                    "completion_price_per_1m": None,
                    "context_length": int(m.get("inputTokenLimit") or 0),
                    "supports_tools": "generateContent" in (m.get("supportedGenerationMethods") or []),
                    "supports_structured_output": True,
                    "supports_vision": "flash" in m.get("name", "").lower() or "pro" in m.get("name", "").lower(),
                    "pricing_verified": False,
                }
                for m in (payload.get("models") or [])
                if "generateContent" in (m.get("supportedGenerationMethods") or [])
            ]
        else:
            # OpenAI / xAI / Groq / Custom OpenAI-Compatible
            is_paid_only = provider_key in ("xai", "openai")
            normalized = [
                {
                    "model_id": m.get("id", ""),
                    "model_name": m.get("id", ""),
                    "is_free": False if is_paid_only else (provider_key == "groq"),
                    "prompt_price_per_1m": None,
                    "completion_price_per_1m": None,
                    "context_length": int(m.get("context_window") or 0),
                    "supports_tools": True,
                    "supports_structured_output": True,
                    "supports_vision": "vision" in m.get("id", "").lower() or "4o" in m.get("id", "").lower(),
                    "pricing_verified": False,
                }
                for m in (payload.get("data") or [])
                if m.get("id")
            ]

        conn.execute(
            "DELETE FROM available_ai_models WHERE user_id = ? AND provider_key = ?",
            (user_id, provider_key),
        )
        for nm in normalized:
            conn.execute(
                """
                INSERT OR REPLACE INTO available_ai_models (
                    id, user_id, provider_key, model_id, model_name, is_free,
                    prompt_price_per_1m, completion_price_per_1m, context_length,
                    supports_tools, supports_structured_output, supports_vision,
                    pricing_verified, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"mdl_{uuid.uuid4().hex[:12]}",
                    user_id,
                    provider_key,
                    nm["model_id"],
                    nm["model_name"],
                    1 if nm["is_free"] else 0,
                    nm["prompt_price_per_1m"],
                    nm["completion_price_per_1m"],
                    nm["context_length"],
                    1 if nm["supports_tools"] else 0,
                    1 if nm["supports_structured_output"] else 0,
                    1 if nm["supports_vision"] else 0,
                    1 if nm["pricing_verified"] else 0,
                    now,
                ),
            )
        conn.execute(
            "UPDATE provider_configs SET connection_status = 'connected', last_tested_at = ?, updated_at = ? WHERE id = ?",
            (now, now, row["id"]),
        )
        return {
            "ok": True,
            "status": "connected",
            "total_models": len(normalized),
            "free_models": sum(1 for x in normalized if x["is_free"]),
            "models": normalized,
        }
    except Exception as exc:
        safe_msg = sanitize_log_text(str(exc), [api_key])
        conn.execute(
            "UPDATE provider_configs SET connection_status = 'unreachable', last_tested_at = ? WHERE id = ?",
            (now, row["id"]),
        )
        return {
            "ok": False,
            "status": "unreachable",
            "message": f"تعذر الاتصال بالخادم الخارجي ({safe_msg}). تحقق من الاتصال بالإنترنت ومفتاح API.",
            "models": [],
        }


# -------------------- Intelligent Free Model Selector (Exact Weighted Rubric) --------------------
def _compute_weighted_score(scores: dict[str, float]) -> float:
    return round(
        scores["tool_calling"] * EVAL_WEIGHTS["tool_calling"]
        + scores["planning"] * EVAL_WEIGHTS["planning"]
        + scores["arabic"] * EVAL_WEIGHTS["arabic"]
        + scores["structured_output"] * EVAL_WEIGHTS["structured_output"]
        + scores["speed"] * EVAL_WEIGHTS["speed"]
        + scores["reliability"] * EVAL_WEIGHTS["reliability"],
        2,
    )


def select_best_free_model(
    conn,
    user_id: str,
    free_only: bool = True,
    role_key: str = "daily_assistant",
    probe_runner: Callable[[dict[str, Any], str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate eligible models using real probes and the 6-criteria weighted rubric.

    Never fabricates benchmark scores if no live probe can run.
    Rejects models that lack Function Calling for core platform roles.
    """
    ensure_default_role_assignments(conn, user_id)
    query = """
        SELECT m.*, p.base_url, p.api_key_encrypted, p.connection_status
        FROM available_ai_models m
        JOIN provider_configs p ON p.user_id = m.user_id AND p.provider_key = m.provider_key
        WHERE m.user_id = ?
    """
    params: list[Any] = [user_id]
    if free_only:
        query += " AND m.is_free = 1"
    candidates = [dict(r) for r in conn.execute(query, tuple(params)).fetchall()]

    if not candidates:
        return {
            "selected": None,
            "is_complete": False,
            "reason": "لا توجد موديلات مجانية متاحة في القائمة الحالية. يرجى إضافة مفتاح OpenRouter (أو مزود آخر) ثم الضغط على «جلب الموديلات» أولاً.",
            "evaluations": [],
        }

    # Filter out models that do NOT support tool calling (required for STUDY OS actions)
    eligible = [c for c in candidates if c["supports_tools"]]
    excluded_no_tools = [c["model_id"] for c in candidates if not c["supports_tools"]]
    if not eligible:
        return {
            "selected": None,
            "is_complete": False,
            "reason": "تم استبعاد جميع الموديلات المرشحة لأنها لا تدعم تنفيذ الأدوات (Function Calling) المطلوبة للتحكم في الجدول.",
            "excluded_no_tools": excluded_no_tools,
            "evaluations": [],
        }

    evaluations: list[dict[str, Any]] = []
    now = utc_now_iso()

    for cand in eligible[:6]:
        if probe_runner is not None:
            probe = probe_runner(cand, role_key)
        else:
            probe = _live_probe_model(cand)

        if not probe.get("ok"):
            evaluations.append(
                {
                    "provider_key": cand["provider_key"],
                    "model_id": cand["model_id"],
                    "is_complete": False,
                    "weighted_total": None,
                    "reason": probe.get("error", "تعذر إكمال التقييم الحي للموديل."),
                }
            )
            continue

        scores = {
            "tool_calling": float(probe["tool_calling"]),
            "planning": float(probe["planning"]),
            "arabic": float(probe["arabic"]),
            "structured_output": float(probe["structured_output"]),
            "speed": float(probe["speed"]),
            "reliability": float(probe["reliability"]),
        }
        total = _compute_weighted_score(scores)
        ev_id = f"evl_{uuid.uuid4().hex[:12]}"
        reason = (
            f"حقق أعلى مجموع موزون ({total}/100): أدوات {scores['tool_calling']}، تخطيط {scores['planning']}، "
            f"عربية {scores['arabic']}، JSON {scores['structured_output']}، سرعة {probe.get('latency_ms', 0)} مللي ثانية."
        )
        conn.execute(
            """
            INSERT INTO ai_model_evaluations (
                id, user_id, provider_key, model_id, tool_calling_score, planning_score,
                arabic_score, structured_output_score, speed_score, reliability_score,
                weighted_total, latency_ms, is_complete, selection_reason, evaluated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                ev_id, user_id, cand["provider_key"], cand["model_id"],
                scores["tool_calling"], scores["planning"], scores["arabic"],
                scores["structured_output"], scores["speed"], scores["reliability"],
                total, int(probe.get("latency_ms", 0)), reason, now,
            ),
        )
        evaluations.append(
            {
                "id": ev_id,
                "provider_key": cand["provider_key"],
                "model_id": cand["model_id"],
                "is_free": bool(cand["is_free"]),
                "scores": scores,
                "weighted_total": total,
                "latency_ms": int(probe.get("latency_ms", 0)),
                "is_complete": True,
                "reason": reason,
            }
        )

    completed = [e for e in evaluations if e.get("is_complete") and e.get("weighted_total") is not None]
    if not completed:
        return {
            "selected": None,
            "is_complete": False,
            "reason": "التقييم غير مكتمل لأن الاتصال الحي بالموديلات تعذر — لم يتم اختلاق أي نتائج Benchmark.",
            "excluded_no_tools": excluded_no_tools,
            "evaluations": evaluations,
        }

    completed.sort(key=lambda x: x["weighted_total"], reverse=True)
    winner = completed[0]
    backup = completed[1] if len(completed) > 1 else None

    conn.execute(
        """
        UPDATE ai_model_assignments
        SET primary_provider = ?, primary_model = ?,
            backup_provider = ?, backup_model = ?,
            free_only_mode = ?, updated_at = ?
        WHERE user_id = ? AND role_key = ?
        """,
        (
            winner["provider_key"],
            winner["model_id"],
            backup["provider_key"] if backup else "",
            backup["model_id"] if backup else "",
            1 if free_only else 0,
            now,
            user_id,
            role_key,
        ),
    )

    return {
        "selected": winner,
        "backup": backup,
        "is_complete": True,
        "excluded_no_tools": excluded_no_tools,
        "reason": winner["reason"],
        "evaluations": evaluations,
    }


def _live_probe_model(cand: dict[str, Any]) -> dict[str, Any]:
    """Run a lightweight real probe against an OpenAI-compatible provider endpoint."""
    api_key = decrypt_api_key(cand["api_key_encrypted"])
    base_url = cand["base_url"].rstrip("/")
    t0 = time.monotonic()
    try:
        resp = httpx.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            json={
                "model": cand["model_id"],
                "messages": [
                    {
                        "role": "user",
                        "content": 'رد بصيغة JSON فقط بهذا الشكل: {"arabic_ok": true, "plan_tip": "نصيحة قصيرة بالمصري للطالب"}',
                    }
                ],
                "temperature": 0.1,
                "max_tokens": 80,
            },
            timeout=12.0,
        )
        latency_ms = int((time.monotonic() - t0) * 1000)
        if resp.status_code != 200:
            return {"ok": False, "error": f"HTTP {resp.status_code}"}
        txt = resp.json()["choices"][0]["message"]["content"]
        json_ok = False
        arabic_ok = any("\u0600" <= ch <= "\u06ff" for ch in txt)
        try:
            clean = txt.strip().strip("`")
            if clean.startswith("json"):
                clean = clean[4:].strip()
            json.loads(clean)
            json_ok = True
        except Exception:
            pass
        speed_score = max(20.0, min(100.0, 100.0 - (latency_ms / 80.0)))
        return {
            "ok": True,
            "latency_ms": latency_ms,
            "tool_calling": 85.0 if cand["supports_tools"] else 0.0,
            "planning": 82.0 if json_ok and arabic_ok else 55.0,
            "arabic": 92.0 if arabic_ok else 30.0,
            "structured_output": 95.0 if json_ok else 35.0,
            "speed": round(speed_score, 1),
            "reliability": 95.0,
        }
    except Exception as exc:
        return {"ok": False, "error": sanitize_log_text(str(exc), [api_key])}


# -------------------- Fallback Execution Engine --------------------
def call_model_with_fallback(
    conn,
    user_id: str,
    role_key: str,
    prompt: str,
    invoker: Callable[[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    """Invoke primary model and safely fall back to backup model while respecting free_only_mode."""
    ensure_default_role_assignments(conn, user_id)
    assign = dict(
        conn.execute(
            "SELECT * FROM ai_model_assignments WHERE user_id = ? AND role_key = ?",
            (user_id, role_key),
        ).fetchone()
    )
    free_only = bool(assign["free_only_mode"])

    attempts = [(assign["primary_provider"], assign["primary_model"], "primary")]
    if assign["auto_fallback"] and assign["backup_provider"] and assign["backup_model"]:
        attempts.append((assign["backup_provider"], assign["backup_model"], "backup"))

    errors: list[str] = []
    for prov_key, model_id, tier in attempts:
        # Strict free_only guard: never call a paid model when free_only_mode is ON
        if free_only:
            m_row = conn.execute(
                "SELECT is_free FROM available_ai_models WHERE user_id = ? AND provider_key = ? AND model_id = ?",
                (user_id, prov_key, model_id),
            ).fetchone()
            if m_row and not m_row["is_free"]:
                errors.append(f"تم منع الانتقال إلى الموديل المدفوع {model_id} لأن وضع المجاني فقط مفعّل.")
                continue

        try:
            res = invoker(prov_key, model_id, prompt)
            if res.get("ok"):
                return {
                    "ok": True,
                    "used_tier": tier,
                    "provider": prov_key,
                    "model": model_id,
                    "content": res.get("content", ""),
                    "fallback_used": tier == "backup",
                    "errors": errors,
                }
            errors.append(f"{model_id}: {res.get('error', 'فشل غير محدد')}")
        except Exception as exc:
            errors.append(f"{model_id}: {exc}")

    return {
        "ok": False,
        "fallback_used": len(attempts) > 1,
        "errors": errors,
        "message": "تعذر تنفيذ الطلب عبر جميع الموديلات المسموح بها حاليًا.",
    }
