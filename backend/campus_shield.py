"""Campus Shield startup and fail-closed helpers (phases B and C).

In production (DEBUG and TESTING both off), the API refuses to start without
migrations 034 (device sessions) and 035 (MFA), and without an independent
MFA_ENCRYPTION_KEY. Development and the test suite may skip those checks so
local work and older fixtures keep running; they must never be used as a
silent production fallback.
"""
from __future__ import annotations

import logging

from flask import Flask, jsonify

log = logging.getLogger(__name__)


def is_relaxed(app: Flask | None = None) -> bool:
    """True only in development or the test suite — never in a real deployment."""
    from flask import current_app

    cfg = (app or current_app).config
    return bool(cfg.get("TESTING") or cfg.get("DEBUG"))


def unavailable(message: str = "Account security is temporarily unavailable. Please try again shortly."):
    """503 when a required Campus Shield table or key is missing at request time."""
    res = jsonify(error=message, code="security_unavailable")
    res.status_code = 503
    return res


def init_app(app: Flask) -> None:
    """Fail closed in production if sessions/MFA tables or the MFA key are missing."""
    import mfa
    import sessions

    with app.app_context():
        sessions_ok = sessions.ready()
        mfa_ok = mfa.ready()
        if is_relaxed(app):
            if not sessions_ok:
                log.warning(
                    "Campus Shield: migration 034 (user_sessions) is not applied; "
                    "device sessions and re-authentication are skipped in this DEBUG/TESTING process only."
                )
            if not mfa_ok:
                log.warning(
                    "Campus Shield: migration 035 (user_mfa) is not applied; "
                    "two-step verification is skipped in this DEBUG/TESTING process only."
                )
            mfa.validate_encryption_key(app, required=False)
            return

        missing = []
        if not sessions_ok:
            missing.append("034_device_sessions.sql (user_sessions)")
        if not mfa_ok:
            missing.append("035_mfa.sql (user_mfa)")
        if missing:
            raise RuntimeError(
                "Campus Shield security tables are missing. Run `python migrate.py` from backend/ "
                f"before starting production. Pending: {', '.join(missing)}."
            )
        mfa.validate_encryption_key(app, required=True)
