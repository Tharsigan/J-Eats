"""Admin Security Centre data (Campus Shield Phase F).

Aggregates security_audit_events, security_alerts and user_sessions for the
dashboard. Never returns secrets, OTPs, recovery codes or raw tokens.
"""
from __future__ import annotations

from datetime import timedelta

from common import has_column, utcnow
from db import query, query_one


def audit_ready() -> bool:
    return has_column("security_audit_events", "action")


def alerts_ready() -> bool:
    return has_column("security_alerts", "fingerprint")


def sessions_ready() -> bool:
    return has_column("user_sessions", "device_hash")


def summary() -> dict:
    """Overview counters for the Security Centre home."""
    now = utcnow()
    day = now - timedelta(hours=24)
    out = {
        "windowHours": 24,
        "totalEvents": 0,
        "failedLogins": 0,
        "mfaFailures": 0,
        "rateLimited": 0,
        "openAlerts": 0,
        "criticalAlerts": 0,
        "activeSessions": 0,
        "recentAdminActions": [],
        "recentAlerts": [],
    }
    if audit_ready():
        out["totalEvents"] = int(query_one(
            "SELECT COUNT(*) AS n FROM security_audit_events WHERE occurred_at >= %s", (day,),
        )["n"])
        out["failedLogins"] = int(query_one(
            "SELECT COUNT(*) AS n FROM security_audit_events "
            "WHERE action = 'auth.login_failed' AND occurred_at >= %s", (day,),
        )["n"])
        out["mfaFailures"] = int(query_one(
            "SELECT COUNT(*) AS n FROM security_audit_events "
            "WHERE action = 'mfa.verify_failed' AND occurred_at >= %s", (day,),
        )["n"])
        out["rateLimited"] = int(query_one(
            "SELECT COUNT(*) AS n FROM security_audit_events "
            "WHERE outcome = 'rate_limited' AND occurred_at >= %s", (day,),
        )["n"])
        import security_audit
        rows = query(
            "SELECT * FROM security_audit_events WHERE action IN "
            "('mfa.admin_reset','auth.admin_session_revoked','auth.admin_sessions_revoked_all',"
            "'settings.changed','order.admin_cancel') AND occurred_at >= %s "
            "ORDER BY occurred_at DESC LIMIT 10",
            (day,),
        )
        out["recentAdminActions"] = [security_audit.event_json(r) for r in rows]
    if alerts_ready():
        out["openAlerts"] = int(query_one(
            "SELECT COUNT(*) AS n FROM security_alerts WHERE status = 'open'",
        )["n"])
        out["criticalAlerts"] = int(query_one(
            "SELECT COUNT(*) AS n FROM security_alerts WHERE status = 'open' AND severity = 'critical'",
        )["n"])
        import security_alerts
        rows = query(
            "SELECT * FROM security_alerts ORDER BY last_seen_at DESC LIMIT 8",
        )
        out["recentAlerts"] = [security_alerts.alert_json(r) for r in rows]
    if sessions_ready():
        out["activeSessions"] = int(query_one(
            """SELECT COUNT(*) AS n FROM user_sessions
               WHERE revoked_at IS NULL AND expires_at > %s
                 AND last_seen_at > DATE_SUB(%s, INTERVAL idle_minutes MINUTE)""",
            (now, now),
        )["n"])
    return out


def mfa_status_for(user_id: str) -> dict | None:
    """Safe MFA visibility for admins: methods and flags only — never secrets or codes."""
    user = query_one("SELECT id, role, name, status FROM users WHERE id = %s", (user_id,))
    if not user:
        return None
    import mfa
    if not mfa.ready():
        return {
            "userId": user["id"], "role": user["role"], "name": user["name"],
            "status": user["status"], "mfaAvailable": False,
            "enabled": False, "methods": [], "required": False,
        }
    row = mfa.row_for(query_one, user_id)
    methods = mfa.enabled_methods(row)
    required_roles = ()
    try:
        from flask import current_app
        required_roles = tuple(current_app.config.get("MFA_REQUIRED_ROLES") or ())
    except RuntimeError:
        pass
    return {
        "userId": user["id"],
        "role": user["role"],
        "name": user["name"],
        "status": user["status"],
        "mfaAvailable": True,
        "enabled": bool(methods),
        "methods": methods,
        "preferred": (row or {}).get("preferred") if row else None,
        "recoveryCodesRemaining": mfa.recovery_left(query_one, user_id) if row else 0,
        "required": user["role"] in required_roles,
        # Never include secrets, otpauth URIs, or recovery code material.
    }
