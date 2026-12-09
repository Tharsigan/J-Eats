"""Is Joe on? Three switches, any one of which turns it off.

1. GEMINI_API_KEY empty, or AI_ENABLED=false in backend/.env (needs a restart)
2. the admin switch, ai_settings.enabled (PATCH /api/admin/ai/settings, no restart)
3. the google-genai SDK cannot be imported

Plus a short pause per worker after repeated Gemini failures (circuit breaker),
so an outage at Google is not hammered with retries.
"""
import threading
import time

from flask import current_app

from db import query_one

from . import gemini_client

_FAIL_WINDOW_S = 60
_FAIL_THRESHOLD = 5
_PAUSE_S = 60
_lock = threading.Lock()
_failures: list[float] = []
_paused_until = 0.0


def configured() -> bool:
    cfg = current_app.config
    return bool(cfg.get("AI_ENABLED")) and bool(cfg.get("GEMINI_API_KEY"))


def admin_enabled() -> bool:
    row = query_one("SELECT enabled FROM ai_settings WHERE id = 1")
    return True if row is None else bool(row["enabled"])


def enabled() -> bool:
    """True when Joe may answer right now."""
    if not configured() or not gemini_client.sdk_available():
        return False
    try:
        return admin_enabled()
    except Exception:  # noqa: BLE001 - migration 010 not applied yet: Joe is off
        return False


def paused() -> bool:
    return time.monotonic() < _paused_until


def record_failure() -> None:
    global _paused_until
    now = time.monotonic()
    with _lock:
        _failures[:] = [t for t in _failures if now - t < _FAIL_WINDOW_S] + [now]
        if len(_failures) >= _FAIL_THRESHOLD:
            _paused_until = now + _PAUSE_S
            _failures.clear()
            current_app.logger.warning("Joe paused for %ss after repeated Gemini failures", _PAUSE_S)


def record_success() -> None:
    with _lock:
        _failures.clear()


def reset() -> None:
    """Forget failures and any pause (tests)."""
    global _paused_until
    with _lock:
        _failures.clear()
        _paused_until = 0.0
