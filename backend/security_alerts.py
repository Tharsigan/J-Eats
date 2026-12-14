"""Security alerts for the Admin Security Centre (Campus Shield Phase F).

Raised from structured audit signals with soft thresholds and fingerprint
deduplication so ordinary failed logins do not flood the dashboard.

Wording stays cautious: "suspicious activity detected" — never claims compromise.
"""
from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any

from common import has_column, new_id, utcnow
from db import execute, query, query_one, transaction

SEVERITIES = frozenset({"info", "warning", "critical"})
STATUSES = frozenset({"open", "acknowledged", "closed"})
CATEGORIES = frozenset({
    "login_failures", "mfa_failures", "handover_failures", "rate_limits",
    "session_activity", "account_security", "admin_action", "unauthorized",
})

# Soft thresholds: signal -> (count in window, window minutes, severity, category, title)
THRESHOLDS = {
    "auth.login_failed": (8, 30, "warning", "login_failures",
                          "Repeated failed sign-in attempts"),
    "mfa.verify_failed": (6, 30, "warning", "mfa_failures",
                          "Repeated MFA verification failures"),
    "handover.failed": (5, 60, "warning", "handover_failures",
                        "Repeated handover code failures"),
    "handover.locked": (1, 60, "critical", "handover_failures",
                        "Handover locked after too many wrong codes"),
    "api.rate_limited": (15, 30, "warning", "rate_limits",
                         "Elevated rate limiting"),
    "mfa.admin_reset": (1, 1440, "info", "admin_action",
                        "Administrator reset two-step verification"),
    "auth.admin_session_revoked": (1, 1440, "info", "admin_action",
                                   "Administrator revoked a device session"),
    "auth.admin_sessions_revoked_all": (1, 1440, "warning", "admin_action",
                                        "Administrator revoked all sessions for an account"),
}


def ready() -> bool:
    return has_column("security_alerts", "fingerprint")


def _fp(*parts: str) -> str:
    raw = "|".join(str(p or "") for p in parts)
    return hashlib.sha256(raw.encode()).hexdigest()[:64]


def note_rate_limit(*, bucket: str, actor_id: str | None) -> None:
    if not ready():
        return
    _bump_or_create(
        None,
        action="api.rate_limited",
        actor_id=actor_id,
        target_type="rate_limit",
        target_id=bucket,
        body=f"Suspicious activity detected: many requests hit the '{bucket}' limit.",
    )


def on_audit_event(tx=None, *, action: str, actor_id: str | None, target_type: str | None,
                   target_id: str | None, audit_event_id: str | None,
                   outcome: str | None = None) -> None:
    """Called after a security audit row is written. Raises alerts only for listed actions."""
    if not ready() or action not in THRESHOLDS:
        return
    need, window_m, severity, category, title = THRESHOLDS[action]
    since = utcnow() - timedelta(minutes=window_m)
    key_col = "actor_id" if actor_id else "target_id"
    key_val = actor_id or target_id
    if not key_val:
        return
    q = tx.query_one if tx is not None else query_one
    n = q(
        f"SELECT COUNT(*) AS n FROM security_audit_events "
        f"WHERE action = %s AND {key_col} = %s AND occurred_at >= %s",
        (action, key_val, since),
    )
    if not n or int(n["n"]) < need:
        return
    body = (f"Suspicious activity detected: {title.lower()} "
            f"({int(n['n'])} events in {window_m} minutes).")
    _bump_or_create(
        tx, action=action, actor_id=actor_id, target_type=target_type, target_id=target_id,
        audit_event_id=audit_event_id, severity=severity, category=category, title=title,
        body=body, fingerprint=_fp(action, key_col, key_val, "open"),
    )


def _bump_or_create(tx, *, action: str, actor_id: str | None, target_type: str | None,
                    target_id: str | None, body: str, audit_event_id: str | None = None,
                    severity: str | None = None, category: str | None = None,
                    title: str | None = None, fingerprint: str | None = None) -> None:
    if action in THRESHOLDS and not severity:
        _, _, severity, category, title = THRESHOLDS[action]
    severity = severity or "warning"
    category = category or "rate_limits"
    title = title or "Suspicious activity detected"
    fp = fingerprint or _fp(action, actor_id or "", target_type or "", target_id or "", "open")
    now = utcnow()

    def _write(db):
        row = db.query_one(
            "SELECT id, count FROM security_alerts WHERE fingerprint = %s AND status = 'open' FOR UPDATE",
            (fp,),
        )
        if row:
            db.execute(
                "UPDATE security_alerts SET count = count + 1, last_seen_at = %s, "
                "audit_event_id = COALESCE(%s, audit_event_id) WHERE id = %s",
                (now, audit_event_id, row["id"]),
            )
            return
        db.execute(
            """INSERT INTO security_alerts
               (id, created_at, severity, category, title, body, actor_id, target_type,
                target_id, audit_event_id, status, fingerprint, count, last_seen_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'open',%s,1,%s)""",
            (new_id(), now, severity, category, title[:200], body[:500],
             actor_id, target_type, target_id, audit_event_id, fp, now),
        )

    try:
        if tx is not None:
            _write(tx)
        else:
            with transaction() as own:
                _write(own)
    except Exception:  # noqa: BLE001 - alerts must never break the request
        pass


def alert_json(row: dict) -> dict[str, Any]:
    return {
        "id": row["id"],
        "createdAt": row["created_at"].isoformat() + "Z" if hasattr(row["created_at"], "isoformat") else row["created_at"],
        "lastSeenAt": row["last_seen_at"].isoformat() + "Z" if hasattr(row["last_seen_at"], "isoformat") else row["last_seen_at"],
        "severity": row["severity"],
        "category": row["category"],
        "title": row["title"],
        "body": row["body"],
        "actorId": row.get("actor_id"),
        "targetType": row.get("target_type"),
        "targetId": row.get("target_id"),
        "auditEventId": row.get("audit_event_id"),
        "status": row["status"],
        "count": int(row.get("count") or 1),
    }


def acknowledge(tx, alert_id: str, admin_id: str) -> dict | None:
    row = tx.query_one("SELECT * FROM security_alerts WHERE id = %s FOR UPDATE", (alert_id,))
    if not row:
        return None
    if row["status"] == "open":
        now = utcnow()
        tx.execute(
            "UPDATE security_alerts SET status = 'acknowledged', acknowledged_at = %s, "
            "acknowledged_by = %s WHERE id = %s",
            (now, admin_id, alert_id),
        )
        row = {**row, "status": "acknowledged", "acknowledged_at": now, "acknowledged_by": admin_id}
    return row
