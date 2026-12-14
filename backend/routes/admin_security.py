"""Admin Security Centre APIs (Campus Shield Phase F).

GET  /api/admin/security/summary
GET  /api/admin/security/alerts
POST /api/admin/security/alerts/<id>/acknowledge
GET  /api/admin/security/sessions?userId=
DELETE /api/admin/security/sessions/<session_id>
POST /api/admin/security/users/<user_id>/sessions/revoke-all
GET  /api/admin/security/users/<user_id>/mfa

Sensitive mutations require recent authentication. Never expose tokens or secrets.
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request

import security_alerts
import security_audit
import security_centre
import sessions
from auth import current_user, require_role
from common import error, log_event, utcnow
from db import query, query_one, transaction
from listing import limit_sql, list_response, paging, period
from sessions import require_recent_auth

bp = Blueprint("admin_security", __name__)


@bp.get("/admin/security/summary")
@require_role("admin")
def security_summary():
    return jsonify(security_centre.summary())


@bp.get("/admin/security/alerts")
@require_role("admin")
def list_alerts():
    if not security_alerts.ready():
        return error(503, "Security alerts need database migration 037.")
    cond, params = period("all").where("created_at")
    status = (request.args.get("status") or "open").strip()
    if status != "all":
        if status not in security_alerts.STATUSES:
            return error(400, "Status must be open, acknowledged, closed or all.")
        cond += " AND status = %s"
        params += (status,)
    severity = (request.args.get("severity") or "").strip()
    if severity:
        if severity not in security_alerts.SEVERITIES:
            return error(400, "Severity must be info, warning or critical.")
        cond += " AND severity = %s"
        params += (severity,)
    category = (request.args.get("category") or "").strip()[:64]
    if category:
        if category not in security_alerts.CATEGORIES:
            return error(400, "Unknown alert category.")
        cond += " AND category = %s"
        params += (category,)
    limit, offset = paging(50)
    if limit is not None and limit > 100:
        return error(400, "Page size can be at most 100.")
    total = query_one(f"SELECT COUNT(*) AS n FROM security_alerts WHERE {cond}", params)["n"]
    page, page_params = limit_sql(limit, offset)
    rows = query(
        f"SELECT * FROM security_alerts WHERE {cond} ORDER BY last_seen_at DESC, id DESC{page}",
        (*params, *page_params),
    )
    return list_response([security_alerts.alert_json(r) for r in rows], total, limit, offset)


@bp.post("/admin/security/alerts/<alert_id>/acknowledge")
@require_role("admin")
@require_recent_auth
def acknowledge_alert(alert_id: str):
    if not security_alerts.ready():
        return error(503, "Security alerts need database migration 037.")
    admin = current_user()
    with transaction() as tx:
        row = security_alerts.acknowledge(tx, alert_id, admin["id"])
        if not row:
            return error(404, "Alert not found.")
        security_audit.record(
            tx, action="security.alert_acknowledged", outcome="success",
            actor_type="user", actor_id=admin["id"], actor_role="admin",
            target_type="security_alert", target_id=alert_id,
        )
        log_event(tx, "info", f"Admin {admin['name']} acknowledged security alert {alert_id}")
    return jsonify(security_alerts.alert_json(row))


@bp.get("/admin/security/sessions")
@require_role("admin")
def list_sessions():
    """Active sessions for one account (admin view). Never returns tokens."""
    if not sessions.ready():
        return error(503, "Device sessions need database migration 034.")
    user_id = (request.args.get("userId") or "").strip()[:36]
    if not user_id:
        return error(400, "Provide userId.")
    user = query_one("SELECT id, name, role, status FROM users WHERE id = %s", (user_id,))
    if not user:
        return error(404, "Account not found.")
    from serializers import iso
    now = utcnow()
    rows = query(
        """SELECT * FROM user_sessions WHERE user_id = %s AND revoked_at IS NULL AND expires_at > %s
           ORDER BY last_seen_at DESC LIMIT 50""",
        (user_id, now),
    )
    items = []
    for r in rows:
        if r["last_seen_at"] + __import__("datetime").timedelta(minutes=int(r["idle_minutes"])) <= now:
            continue
        items.append({
            "id": r["id"],
            "userId": user_id,
            "userName": user["name"],
            "userRole": user["role"],
            "device": r["device_label"],
            "network": r["ip_prefix"],
            "createdAt": iso(r["created_at"]),
            "lastSeenAt": iso(r["last_seen_at"]),
            "expiresAt": iso(r["expires_at"]),
            "idleMinutes": int(r["idle_minutes"]),
            "mfa": r["mfa_at"] is not None,
            "reauthAt": iso(r["reauth_at"]) if r.get("reauth_at") else None,
        })
    return jsonify({"userId": user_id, "sessions": items})


@bp.delete("/admin/security/sessions/<session_id>")
@require_role("admin")
@require_recent_auth
def revoke_session(session_id: str):
    admin = current_user()
    if not sessions.ready():
        return error(503, "Device sessions need database migration 034.")
    session_id = (session_id or "").strip()[:40]
    row = query_one("SELECT * FROM user_sessions WHERE id = %s", (session_id,))
    if not row or row.get("revoked_at"):
        return error(404, "Session not found.")
    # Prevent accidental self-lockout of the only live admin session without confirmation flag.
    confirm = bool((request.get_json(silent=True) or {}).get("confirm"))
    mine = sessions.current()
    if mine and mine["id"] == session_id and not confirm:
        return error(400, "Confirm revoke of your current session with {\"confirm\": true}.")
    with transaction() as tx:
        sessions.revoke(tx, row["user_id"], reason="admin_revoke", session_id=session_id)
        security_audit.record(
            tx, action="auth.admin_session_revoked", outcome="success",
            actor_type="user", actor_id=admin["id"], actor_role="admin",
            target_type="user", target_id=row["user_id"],
            meta={"sessionId": session_id},
        )
        log_event(tx, "warn", f"Admin {admin['name']} revoked session {session_id} for user {row['user_id']}")
    return jsonify(ok=True)


@bp.post("/admin/security/users/<user_id>/sessions/revoke-all")
@require_role("admin")
@require_recent_auth
def revoke_all_sessions(user_id: str):
    admin = current_user()
    if not sessions.ready():
        return error(503, "Device sessions need database migration 034.")
    user = query_one("SELECT id, name, role FROM users WHERE id = %s", (user_id,))
    if not user:
        return error(404, "Account not found.")
    body = request.get_json(silent=True) or {}
    if not body.get("confirm"):
        return error(400, "Confirm with {\"confirm\": true}.")
    keep_mine = None
    if user_id == admin["id"]:
        mine = sessions.current()
        keep_mine = mine["id"] if mine else None
    with transaction() as tx:
        sessions.revoke(tx, user_id, reason="admin_revoke_all", keep=keep_mine)
        security_audit.record(
            tx, action="auth.admin_sessions_revoked_all", outcome="success",
            actor_type="user", actor_id=admin["id"], actor_role="admin",
            target_type="user", target_id=user_id,
            meta={"keptCurrent": bool(keep_mine)},
        )
        log_event(tx, "warn", f"Admin {admin['name']} revoked all sessions for {user['name']} ({user_id})")
    return jsonify(ok=True, keptCurrent=bool(keep_mine))


@bp.get("/admin/security/users/<user_id>/mfa")
@require_role("admin")
def user_mfa_status(user_id: str):
    status = security_centre.mfa_status_for(user_id)
    if not status:
        return error(404, "Account not found.")
    return jsonify(status)
