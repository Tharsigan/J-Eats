"""One live stream per tab: notifications, order tracking and chat together.

POST /api/live/ticket            {orderIds?: [...]} -> {ticket, expiresIn, orderIds}
                                 a 60-second, single-use pass for the stream. orderIds are
                                 checked now (only orders I may follow, at most 10).
GET  /api/live?ticket=...&since=<chat id>
                                 Server-Sent Events:
  hello              {userId, orderIds}
  notifications      {unread, latestId}           (same shape as /notifications/stream)
  tracking.snapshot  the order's tracking view, already filtered for my role
  tracking.ended     {orderId}
  chat.message       {orderId, messages: [...]}   only messages I may read; `id:` is the newest id
  chat.read          {orderId, otherLastReadId}
  bye                {reason}                     the page asks for a new ticket and reconnects

Why SSE and not WebSockets: everything here flows server -> browser; the browser's
few writes (GPS fixes, chat sends) are ordinary POSTs. SSE runs through the
existing Flask + gunicorn gthread workers and proxies with no new infrastructure.
Access is re-checked on every change: a rider who loses the job stops receiving
at once. No stream holds a database connection while it waits.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from flask import Blueprint, Response, current_app, jsonify, request, stream_with_context

import chat
import notifier
import tracking
from auth import current_user, require_auth
from common import error
from db import close_db, query, query_one
from live_hub import hub
from order_access import access
from routes.notifications import _active_user, _session_claim, unread_state

bp = Blueprint("live", __name__)
AUDIENCE = "jeats:live"
TICKET_SECONDS = 60
MAX_ORDERS = 10
MAX_STREAMS_PER_USER = 5
REFRESH_S = 10

_open_lock = threading.Lock()
_open: dict[str, int] = {}            # user id -> open streams in this process


def _claim_jti(jti: str, exp: float) -> bool:
    """Single use across every API worker (used_tickets, migration 033)."""
    import security

    expires = datetime.fromtimestamp(exp, timezone.utc).replace(tzinfo=None) + timedelta(seconds=10)
    return security.claim_ticket(jti, expires)


def _followable(user: dict, order_ids) -> list[str]:
    out = []
    for oid in order_ids or []:
        if not isinstance(oid, str) or len(oid) > 12 or oid in out:
            continue
        order = query_one("SELECT * FROM orders WHERE id = %s", (oid,))
        if access(user, order):
            out.append(oid)
        if len(out) >= MAX_ORDERS:
            break
    return out


@bp.post("/live/ticket")
@require_auth
def live_ticket():
    user = current_user()
    body = request.get_json(silent=True) or {}
    ids = body.get("orderIds") or []
    if not isinstance(ids, list):
        return error(400, "orderIds must be a list.")
    oids = _followable(user, ids)
    now = datetime.now(timezone.utc)
    ticket = jwt.encode(
        {"sub": user["id"], "ver": int(user.get("token_version") or 0), **_session_claim(), "aud": AUDIENCE, "typ": "live",
         "oids": oids, "jti": uuid.uuid4().hex, "iat": now, "exp": now + timedelta(seconds=TICKET_SECONDS)},
        current_app.config["JWT_SECRET"], algorithm="HS256")
    return jsonify(ticket=ticket, expiresIn=TICKET_SECONDS, orderIds=oids)


def _event(name: str, data: dict, eid: int | None = None) -> str:
    head = f"id: {eid}\n" if eid is not None else ""
    return f"{head}event: {name}\ndata: {json.dumps(data, default=str)}\n\n"


def _order_state(user: dict, oid: str, since_msg: int):
    """(role, tracking view or None, chat dict or None) for one order, or (None, None, None)."""
    order = query_one("SELECT * FROM orders WHERE id = %s", (oid,))
    role = access(user, order)
    if not role:
        return None, None, None
    view = tracking.view(query_one, order, role)
    convo = None
    part = chat.participant(query_one, user, order) if role in ("customer", "rider") else None
    if part:
        convo = chat.list_messages(query_one, query, order, user, part, after=since_msg)
    return role, view, convo


@bp.get("/live")
def live():
    """Public route: the ticket in the query string is the sign-in."""
    try:
        claims = jwt.decode(request.args.get("ticket") or "", current_app.config["JWT_SECRET"], algorithms=["HS256"],
                            audience=AUDIENCE, options={"require": ["sub", "exp", "aud", "typ", "jti"]}, leeway=5)
    except jwt.InvalidTokenError:
        return error(401, "This stream link has expired. Ask for a new ticket.")
    if claims.get("typ") != "live" or not _claim_jti(claims["jti"], float(claims["exp"])):
        return error(401, "This stream link has expired. Ask for a new ticket.")
    user = _active_user(claims["sub"], claims)
    if not user:
        return error(401, "This stream link has expired. Ask for a new ticket.")
    with _open_lock:
        if _open.get(user["id"], 0) >= MAX_STREAMS_PER_USER:
            return error(429, "Too many open live connections. Close a tab and try again.")
        _open[user["id"]] = _open.get(user["id"], 0) + 1
    try:
        since = max(0, int(request.args.get("since") or request.headers.get("Last-Event-ID") or 0))
    except ValueError:
        since = 0
    oids = [o for o in claims.get("oids") or [] if isinstance(o, str)][:MAX_ORDERS]
    cfg = current_app.config
    lifetime = float(cfg.get("NOTIFY_STREAM_SECONDS", 300))
    keepalive = float(cfg.get("NOTIFY_STREAM_KEEPALIVE_SECONDS", 15))
    notify_poll = float(cfg.get("NOTIFY_STREAM_POLL_SECONDS", 3))
    if oids and cfg.get("LIVE_HUB_ENABLED", True):
        hub.ensure_started(current_app._get_current_object())
    ver = {"ver": int(user.get("token_version") or 0), **({"sid": claims["sid"]} if claims.get("sid") else {})}

    def release():
        with _open_lock:
            _open[user["id"]] = max(0, _open.get(user["id"], 1) - 1)

    @stream_with_context
    def events():
        try:
            close_db()
            yield "retry: 3000\n\n"
            yield _event("hello", {"userId": user["id"], "orderIds": oids})
            note = unread_state(query, user)
            yield _event("notifications", {k: note[k] for k in ("unread", "latestId")})
            last_seq: dict[str, int] = {}
            last_msg: dict[str, int] = {o: since for o in oids}
            last_read: dict[str, int] = {}
            last_gps: dict[str, str] = {}
            live_orders = list(oids)

            def push(oid: str):
                role, view, convo = _order_state(user, oid, last_msg.get(oid, 0))
                if not role:
                    live_orders.remove(oid)
                    yield _event("tracking.ended", {"orderId": oid, "reason": "no_access"})
                    return
                if view["seq"] != last_seq.get(oid, -1) or view["gpsState"] != last_gps.get(oid):
                    last_gps[oid] = view["gpsState"]
                    last_seq[oid] = view["seq"]
                    yield _event("tracking.snapshot", view)
                if convo:
                    if convo["messages"]:
                        top = convo["messages"][-1]["id"]
                        last_msg[oid] = top
                        yield _event("chat.message", {"orderId": oid, "messages": convo["messages"]}, eid=top)
                    if convo["otherLastReadId"] != last_read.get(oid):
                        last_read[oid] = convo["otherLastReadId"]
                        yield _event("chat.read", {"orderId": oid, "otherLastReadId": convo["otherLastReadId"]})
                if view["stage"] == "ended" or view["orderStatus"] in ("delivered", "cancelled"):
                    live_orders.remove(oid)
                    yield _event("tracking.ended", {"orderId": oid, "reason": view["orderStatus"]})

            for oid in list(live_orders):
                yield from push(oid)
            close_db()

            hub_seen, note_seen = hub.version, notifier.signal.seq
            acted = {o: (hub.seq.get(o), hub.msg.get(o)) for o in live_orders}
            pushed = {o: time.monotonic() for o in live_orders}
            started = last_sent = last_note_check = time.monotonic()
            while time.monotonic() - started < lifetime:
                remaining = lifetime - (time.monotonic() - started)
                hub_seen = hub.wait(hub_seen, min(1.0, max(remaining, 0)))
                now = time.monotonic()
                sent = False
                try:
                    if notifier.signal.seq != note_seen or now - last_note_check >= notify_poll:
                        note_seen, last_note_check = notifier.signal.seq, now
                        if not _active_user(user["id"], ver):
                            yield _event("bye", {"reason": "signed-out"})
                            return
                        fresh = unread_state(query, user)
                        if fresh != note:
                            note = fresh
                            sent = True
                            yield _event("notifications", {k: note[k] for k in ("unread", "latestId")})
                    for oid in list(live_orders):
                        mark = (hub.seq.get(oid), hub.msg.get(oid))
                        # Time alone moves GPS from live to delayed to lost, and status
                        # changes may come from another process: refresh every 10 s too.
                        if mark != acted.get(oid) or now - pushed.get(oid, 0) >= REFRESH_S:
                            acted[oid], pushed[oid] = mark, now
                            for chunk in push(oid):
                                sent = True
                                yield chunk
                finally:
                    close_db()
                if sent:
                    last_sent = time.monotonic()
                elif time.monotonic() - last_sent >= keepalive:
                    last_sent = time.monotonic()
                    yield ": keep-alive\n\n"
            yield _event("bye", {"reason": "reconnect"})
        finally:
            release()

    return Response(events(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
