"""Customer-rider chat for one order (see chat.py for the rules).

GET  /api/orders/<id>/messages?after=<id>     the conversation I may see, oldest first
POST /api/orders/<id>/messages                {body, clientId?, kind?: text|quick}
POST /api/orders/<id>/messages/read           {lastReadId}
POST /api/orders/<id>/messages/<mid>/report   flag a message for an admin (logged, no body copied)

Only the order's customer and the rider who holds the job now. Anyone else: 404.
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request

import chat
from auth import current_user, require_role
from common import error, log_event
from db import query, query_one, transaction
from routes.tracking import _limited

bp = Blueprint("chat", __name__)


def _load(tx_q, order_id: str, user: dict):
    order = tx_q("SELECT * FROM orders WHERE id = %s", (order_id,))
    if not order:
        return None, None
    part = chat.participant(tx_q, user, order)
    return (order, part) if part else (None, None)


@bp.errorhandler(chat.ChatError)
def _chat_error(exc: chat.ChatError):
    out = {"error": str(exc)}
    if exc.code:
        out["code"] = exc.code
    return jsonify(out), exc.status


@bp.get("/orders/<order_id>/messages")
@require_role("customer", "courier")
def list_messages(order_id: str):
    user = current_user()
    order, part = _load(query_one, order_id, user)
    if not order:
        return error(404, "Order not found.")
    try:
        after = max(0, int(request.args.get("after") or 0))
    except ValueError:
        return error(400, "after must be a message id.")
    return jsonify(chat.list_messages(query_one, query, order, user, part, after=after))


@bp.post("/orders/<order_id>/messages")
@require_role("customer", "courier")
def send_message(order_id: str):
    user = current_user()
    limited = _limited(f"chat:{user['id']}", 20, 60)
    if limited:
        return limited
    body = request.get_json(silent=True) or {}
    with transaction() as tx:
        order, part = _load(tx.query_one, order_id, user)
        if not order:
            return error(404, "Order not found.")
        row, created = chat.send(tx, order, user, part, body.get("body"), body.get("clientId"), body.get("kind") or "text")
    return jsonify(chat.message_json(row, user["id"])), (201 if created else 200)


@bp.post("/orders/<order_id>/messages/read")
@require_role("customer", "courier")
def read_messages(order_id: str):
    user = current_user()
    body = request.get_json(silent=True) or {}
    with transaction() as tx:
        order, part = _load(tx.query_one, order_id, user)
        if not order:
            return error(404, "Order not found.")
        last = chat.mark_read(tx, order, user, part, body.get("lastReadId"))
    return jsonify(myLastReadId=last)


@bp.post("/orders/<order_id>/messages/<int:message_id>/report")
@require_role("customer", "courier")
def report_message(order_id: str, message_id: int):
    user = current_user()
    with transaction() as tx:
        order, part = _load(tx.query_one, order_id, user)
        if not order:
            return error(404, "Order not found.")
        msg = tx.query_one("SELECT id, sender_id, sender_role FROM order_messages WHERE id = %s AND order_id = %s",
                           (message_id, order_id))
        if not msg or msg["sender_id"] == user["id"] or msg["sender_role"] == "system":
            return error(404, "Message not found.")
        log_event(tx, "warn", f"Chat message {message_id} on order {order_id} reported by {user['role']} {user['id']}")
    return jsonify(ok=True)
