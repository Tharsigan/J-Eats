"""Admin controls for Joe.

GET   /api/admin/ai/usage      ?range=today|week|month|all or ?from=&to= : messages, users,
                               status and error counts, tokens, cost estimate, p50/p95 latency,
                               tools used, feedback, today's caps. No message text.
PATCH /api/admin/ai/settings   {enabled} : the kill switch. Takes effect on the next message,
                               with no restart; logged in system_logs.

Admins cannot read anyone's conversations: there is no endpoint for it.
"""
from flask import Blueprint, jsonify, request

from assistant import stats
from auth import current_user, require_role
from common import error, log_event, utcnow
from db import query_one, transaction
from listing import period

bp = Blueprint("admin_ai", __name__)


@bp.get("/admin/ai/usage")
@require_role("admin")
def usage():
    return jsonify(stats.report(period("today")))


@bp.patch("/admin/ai/settings")
@require_role("admin")
def settings():
    body = request.get_json(silent=True) or {}
    if not isinstance(body.get("enabled"), bool):
        return error(400, "enabled must be true or false.")
    admin = current_user()
    with transaction() as tx:
        tx.execute(
            "INSERT INTO ai_settings (id, enabled, updated_by, updated_at) VALUES (1, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE enabled = VALUES(enabled), updated_by = VALUES(updated_by), "
            "updated_at = VALUES(updated_at)",
            (body["enabled"], admin["id"], utcnow()),
        )
        log_event(tx, "info", f"Joe {'switched on' if body['enabled'] else 'switched off'} by {admin['name']}")
    row = query_one("SELECT enabled, updated_at FROM ai_settings WHERE id = 1")
    return jsonify(enabled=bool(row["enabled"]),
                   updatedAt=row["updated_at"].strftime("%Y-%m-%dT%H:%M:%S.000Z") if row["updated_at"] else None)
