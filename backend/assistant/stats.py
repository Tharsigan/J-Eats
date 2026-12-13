"""Numbers for the admin's Joe card (GET /api/admin/ai/usage). No message text."""
from __future__ import annotations

from collections import Counter

from flask import current_app

from db import query, query_one

from . import control, quota, usage


def _pct(values: list[int], p: float) -> int:
    if not values:
        return 0
    values = sorted(values)
    return values[min(len(values) - 1, int(round(p * (len(values) - 1))))]


def report(period) -> dict:
    cfg = current_app.config
    where, params = period.where("created_at")
    rows = query(f"SELECT status, error_code, input_tokens, output_tokens, latency_ms, tools_used, role, language, "
                 f"user_id FROM ai_requests WHERE {where}", params)
    ok = [r for r in rows if r["status"] == "ok"]
    tokens_in = sum(r["input_tokens"] for r in rows)
    tokens_out = sum(r["output_tokens"] for r in rows)
    tools = Counter(t for r in rows for t in (r["tools_used"] or "").split(",") if t)
    errors = Counter(r["error_code"] or "unknown" for r in rows if r["status"] == "error")
    fwhere, fparams = period.where("created_at")
    fb = query_one(f"SELECT SUM(rating = 'up') AS up, SUM(rating = 'down') AS down FROM ai_feedback WHERE {fwhere}",
                   fparams) or {}
    price_in, price_out = cfg["AI_PRICE_INPUT_PER_M"], cfg["AI_PRICE_OUTPUT_PER_M"]
    latencies = [r["latency_ms"] for r in ok]
    settings = query_one("SELECT enabled, updated_at FROM ai_settings WHERE id = 1") or {}
    return {
        "period": period.json(),
        "enabled": control.enabled(),
        "adminEnabled": bool(settings.get("enabled", True)),
        "configured": control.configured(),
        "model": cfg["GEMINI_MODEL"],
        "messages": len(rows),
        "users": len({r["user_id"] for r in rows}),
        "byStatus": dict(Counter(r["status"] for r in rows)),
        "errors": dict(errors),
        "byRole": dict(Counter(r["role"] for r in rows)),
        "byLanguage": dict(Counter(r["language"] or "unknown" for r in ok)),
        "tokens": {"input": tokens_in, "output": tokens_out},
        "costEstimate": {
            "usd": round(tokens_in / 1e6 * price_in + tokens_out / 1e6 * price_out, 4),
            "priced": bool(price_in or price_out),
        },
        "latencyMs": {"p50": _pct(latencies, 0.5), "p95": _pct(latencies, 0.95)},
        "tools": dict(tools.most_common(10)),
        "feedback": {"up": int(fb.get("up") or 0), "down": int(fb.get("down") or 0)},
        "today": usage.today_usage(),
        # Joe 2.0: how answers were made (no Gemini call for router and cache), the free-tier meter,
        # and confirmed actions.
        "byMode": dict(Counter(_mode(r) for r in ok)),
        "geminiCalls": quota.today(),
        "actions": _actions(period),
    }


def _mode(row) -> str:
    code = row["error_code"] or ""
    return code.split(":")[0] if code.split(":")[0] in ("router", "cache", "fallback", "basic") else "gemini"


def _actions(period) -> dict:
    where, params = period.where("created_at")
    try:
        rows = query(f"SELECT kind, status, COUNT(*) AS n FROM ai_actions WHERE {where} GROUP BY kind, status", params)
    except Exception:  # noqa: BLE001 - migration 032 not applied yet
        return {}
    out: dict = {}
    for r in rows:
        out.setdefault(r["kind"], {})[r["status"]] = int(r["n"])
    return out
