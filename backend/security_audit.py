"""Structured security audit events (Campus Shield Phase D).

Operational chatter stays in `system_logs` / `log_event`. Security-relevant
actions write append-only rows to `security_audit_events` (migration 036).

Call `record(tx, ...)` inside the caller's transaction when the main change
must stay atomic with the audit row. Call `record_standalone(...)` when the
main work is about to fail or roll back (failed login, denied reauth, wrong
handover) so the event is still kept.

Never put secrets, emails, phones, OTPs, PINs, JWTs or card data in `meta`.

Append-only: this module only INSERTs. There is no update/delete helper, and no
admin HTTP route mutates rows. Database TRIGGERs are not used (migrate.py does
not support DELIMITER/trigger migrations); optionally REVOKE UPDATE/DELETE on
`security_audit_events` from the app DB user in production.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

from flask import g, has_request_context, request

from common import has_column, new_id, utcnow

ACTOR_TYPES = frozenset({"user", "system", "anonymous"})
OUTCOMES = frozenset({"success", "failure", "denied", "rate_limited"})
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{8,64}$")

# Actions written by Phase D (extend in later phases; keep names stable).
ACTIONS = frozenset({
    "auth.login_success", "auth.login_failed", "auth.logout", "auth.logout_all",
    "auth.session_revoked", "auth.admin_session_revoked", "auth.admin_sessions_revoked_all",
    "mfa.enabled", "mfa.disabled", "mfa.verify_failed", "mfa.admin_reset",
    "mfa.recovery_codes_regenerated",
    "order.status_override", "order.admin_cancel",
    "refund.sent", "refund.failed", "payout.approved", "payout.rejected",
    "vendor.settlement_created", "rider_fee_claim.approved", "rider_fee_claim.rejected",
    "rider_fee_claim.confirmed", "wallet.topup_credited",
    "handover.failed", "handover.locked",
    "settings.changed",
    # Campus Shield Phase E / F
    "api.rate_limited", "api.unauthorized",
    "stream.ticket_denied", "ai.rate_limited",
    "security.alert_raised", "security.alert_acknowledged",
})


def ready() -> bool:
    return has_column("security_audit_events", "action")


def current_request_id() -> str | None:
    if not has_request_context():
        return None
    return getattr(g, "request_id", None)


def current_session_id() -> str | None:
    if not has_request_context():
        return None
    try:
        import sessions
        row = sessions.current()
        return row["id"] if row else None
    except Exception:  # noqa: BLE001 - audit must never break the request
        return None


def _safe_meta(meta: dict | None) -> str | None:
    if not meta:
        return None
    # Drop anything that looks like a secret key name; keep only JSON-safe scalars/lists.
    banned = ("password", "otp", "token", "secret", "pin", "code", "email", "phone",
              "jwt", "recovery", "card", "cvv", "pan", "handover")
    clean: dict[str, Any] = {}
    for key, value in meta.items():
        k = str(key).lower()
        if any(b in k for b in banned):
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            if isinstance(value, str) and len(value) > 200:
                value = value[:200]
            clean[str(key)[:40]] = value
        elif isinstance(value, (list, tuple)) and all(isinstance(x, (str, int, float, bool)) for x in value[:20]):
            clean[str(key)[:40]] = list(value)[:20]
    return json.dumps(clean, separators=(",", ":"), ensure_ascii=True) if clean else None


def record(tx, *, action: str, outcome: str, actor_type: str = "anonymous",
           actor_id: str | None = None, actor_role: str | None = None,
           target_type: str | None = None, target_id: str | None = None,
           reason_code: str | None = None, meta: dict | None = None,
           request_id: str | None = None, session_id: str | None = None,
           ip_address: str | None = None) -> str | None:
    """Insert one security audit row on `tx`. Returns the new id, or None if the table is absent."""
    if not ready():
        return None
    if action not in ACTIONS:
        raise ValueError(f"unknown security audit action {action!r}")
    if outcome not in OUTCOMES:
        raise ValueError(f"unknown security audit outcome {outcome!r}")
    if actor_type not in ACTOR_TYPES:
        raise ValueError(f"unknown actor_type {actor_type!r}")
    eid = new_id("sae")
    tx.execute(
        """INSERT INTO security_audit_events
             (id, occurred_at, actor_type, actor_id, actor_role, action, target_type, target_id,
              outcome, reason_code, request_id, session_id, ip_address, meta_json)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (eid, utcnow(), actor_type, actor_id, (actor_role or None) and str(actor_role)[:32],
         action, (target_type or None) and str(target_type)[:32],
         (target_id or None) and str(target_id)[:64],
         outcome, (reason_code or None) and str(reason_code)[:64],
         request_id or current_request_id(),
         session_id if session_id is not None else current_session_id(),
         (ip_address or None) and str(ip_address)[:45],
         _safe_meta(meta)),
    )
    try:
        import security_alerts
        security_alerts.on_audit_event(
            tx, action=action, actor_id=actor_id, target_type=target_type,
            target_id=target_id, audit_event_id=eid, outcome=outcome,
        )
    except Exception:  # noqa: BLE001
        pass
    return eid


def record_standalone(**kwargs) -> str | None:
    """Write an audit event in its own short transaction (for failures that roll back)."""
    if not ready():
        return None
    from db import transaction

    with transaction() as tx:
        return record(tx, **kwargs)


def validate_client_request_id(raw: str | None) -> str | None:
    """Accept a client X-Request-Id only when it matches a strict shape; else None."""
    if not raw:
        return None
    value = raw.strip()
    return value if _REQUEST_ID_RE.fullmatch(value) else None


def ensure_request_id() -> str:
    """Assign g.request_id once per request (validated client id or a new UUID)."""
    if getattr(g, "request_id", None):
        return g.request_id
    incoming = validate_client_request_id(request.headers.get("X-Request-Id"))
    g.request_id = incoming or str(uuid.uuid4())
    return g.request_id


def event_json(row: dict) -> dict:
    from serializers import iso

    out = {
        "id": row["id"],
        "occurredAt": iso(row["occurred_at"]),
        "actorType": row["actor_type"],
        "actorId": row["actor_id"],
        "actorRole": row["actor_role"],
        "action": row["action"],
        "targetType": row["target_type"],
        "targetId": row["target_id"],
        "outcome": row["outcome"],
        "reasonCode": row["reason_code"],
        "requestId": row["request_id"],
        "sessionId": row["session_id"],
        "ipAddress": row.get("ip_address"),
        "meta": json.loads(row["meta_json"]) if row.get("meta_json") else None,
    }
    return {k: v for k, v in out.items() if v is not None}
