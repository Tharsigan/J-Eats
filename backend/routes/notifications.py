"""Notifications for the signed-in user: their own plus broadcasts to their role.

GET    /api/notifications                    newest first, each with `read` for this user
         ?limit=1..100 (default 40)  &before=<id> (the next page: older than that one)
         &unread=true  &category=<id>
         The response is the list; header X-Next-Before holds the id to pass as
         `before` for the next page (absent on the last page).
GET    /api/notifications/unread-count       {"unread": n}
POST   /api/notifications/<id>/read
POST   /api/notifications/read-all
DELETE /api/notifications/<id>               remove one from my list
DELETE /api/notifications?read=true          remove every read one from my list (without ?read=true: all)
GET    /api/notifications/preferences        my switches per category: in-app and email
PUT    /api/notifications/preferences        {"preferences": [{"category", "inApp"?, "email"?}, ...]}
POST   /api/notifications/stream-ticket      {"ticket", "expiresIn"}: a 60-second pass for the stream
GET    /api/notifications/push/config     {"enabled", "publicKey", "subscribed"?} (?endpoint=...)
POST   /api/notifications/push/subscription  {"subscription", "device"?}: phone alerts on for this browser
DELETE /api/notifications/push/subscription  {"endpoint"?}: off for this browser (or all my devices)
GET    /api/notifications/stream?ticket=...  Server-Sent Events: `notifications` events with
                                             {"unread", "latestId"} whenever my list changes

Removing a notification sent to me deletes it. Removing a role-wide
broadcast only hides it for me (notification_reads.dismissed_at).
Categories switched off for in-app (see notifier.py) are left out of the
list, the count and the stream.

The stream: browsers' EventSource can't send an Authorization header, so
the page first asks for a short-lived ticket (with its normal token) and
opens the stream with it. A ticket only opens the stream; it can't be used
as a login token, and a login token can't be used as a ticket. Each stream
closes after NOTIFY_STREAM_SECONDS; the page then gets a new ticket and
reconnects. The page keeps polling every 15 s as a fallback.
"""
import json
import uuid
import time
from datetime import datetime, timedelta, timezone

import jwt
from flask import Blueprint, Response, current_app, jsonify, request, stream_with_context

import notifier
from auth import current_user, require_auth, token_is_current
from common import error, utcnow
from db import close_db, query, query_one, transaction
from serializers import iso

bp = Blueprint("notifications", __name__)

# Visible to user (%s id, %s role, %s id for the in-app switch): mine or my role's,
# not dismissed by me, and not in a category I switched off for in-app.
JOIN = "LEFT JOIN notification_reads r ON r.notification_id = n.id AND r.user_id = %s"
VISIBLE = """(n.user_id = %s OR (n.user_id IS NULL AND n.role = %s))
             AND r.dismissed_at IS NULL
             AND NOT EXISTS (SELECT 1 FROM notification_preferences p
                             WHERE p.user_id = %s AND p.category = n.category
                               AND p.channel = 'in_app' AND p.enabled = FALSE)"""
READ_FLAG = "IF(n.user_id IS NULL, r.user_id IS NOT NULL, n.is_read)"
TICKET_AUDIENCE = "jeats:notification-stream"
TICKET_SECONDS = 60
MAX_PAGE = 100


def _vis_params(user: dict) -> tuple:
    return (user["id"], user["id"], user["role"], user["id"])


def notification_json(row: dict) -> dict:
    out = {
        "id": row["id"],
        "title": row["title"],
        "body": row["body"],
        "at": iso(row["created_at"]),
        "read": bool(row["read_flag"]),
        "userId": row["user_id"],
        "role": row["role"],
        "href": row["href"],
        "type": row.get("type"),
        "category": row.get("category"),
        "createdAt": iso(row["created_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes")


@bp.get("/notifications")
@require_auth
def list_notifications():
    user = current_user()
    try:
        limit = int(request.args.get("limit") or 40)
    except ValueError:
        return error(400, "limit must be a number.")
    limit = max(1, min(limit, MAX_PAGE))

    where, params = [VISIBLE], list(_vis_params(user))
    before = (request.args.get("before") or "").strip()
    if before:
        anchor = query_one("SELECT id, created_at FROM notifications WHERE id = %s", (before,))
        if not anchor:
            return error(400, "Unknown `before` notification.")
        where.append("(n.created_at < %s OR (n.created_at = %s AND n.id < %s))")
        params += [anchor["created_at"], anchor["created_at"], anchor["id"]]
    if _truthy(request.args.get("unread")):
        where.append(f"NOT {READ_FLAG}")
    category = (request.args.get("category") or "").strip()
    if category:
        where.append("n.category = %s")
        params.append(category)

    rows = query(
        f"""SELECT n.*, {READ_FLAG} AS read_flag FROM notifications n {JOIN}
            WHERE {' AND '.join(where)}
            ORDER BY n.created_at DESC, n.id DESC LIMIT %s""",
        (*params, limit + 1),
    )
    res = jsonify([notification_json(r) for r in rows[:limit]])
    if len(rows) > limit:
        res.headers["X-Next-Before"] = rows[limit - 1]["id"]
    return res


def unread_state(run_query, user: dict) -> dict:
    row = run_query(
        f"""SELECT COALESCE(SUM(NOT {READ_FLAG}), 0) AS unread, MAX(n.created_at) AS newest,
                   COUNT(*) AS total
            FROM notifications n {JOIN} WHERE {VISIBLE}""",
        _vis_params(user),
    )[0]
    latest = run_query(
        f"""SELECT n.id FROM notifications n {JOIN} WHERE {VISIBLE}
            ORDER BY n.created_at DESC, n.id DESC LIMIT 1""",
        _vis_params(user),
    )
    return {"unread": int(row["unread"]), "latestId": latest[0]["id"] if latest else None, "total": int(row["total"])}


@bp.get("/notifications/unread-count")
@require_auth
def unread_count():
    return jsonify(unread=unread_state(query, current_user())["unread"])


def _mark(tx, user: dict, rows: list[dict]) -> None:
    now = utcnow()
    own = [r["id"] for r in rows if r["user_id"]]
    shared = [r["id"] for r in rows if not r["user_id"]]
    if own:
        marks = ", ".join(["%s"] * len(own))
        tx.execute(f"UPDATE notifications SET is_read = TRUE WHERE id IN ({marks})", tuple(own))
    if shared:
        tx.executemany(
            "INSERT IGNORE INTO notification_reads (notification_id, user_id, read_at) VALUES (%s, %s, %s)",
            [(nid, user["id"], now) for nid in shared],
        )
    if rows:
        tx.after_commit(notifier.changed)


def _visible(tx, user: dict, extra: str = "", params: tuple = ()) -> list[dict]:
    return tx.query(
        f"""SELECT n.id, n.user_id, {READ_FLAG} AS read_flag FROM notifications n {JOIN}
            WHERE {VISIBLE} {extra}""",
        (*_vis_params(user), *params),
    )


@bp.post("/notifications/<notification_id>/read")
@require_auth
def mark_read(notification_id: str):
    user = current_user()
    with transaction() as tx:
        rows = _visible(tx, user, "AND n.id = %s", (notification_id,))
        if not rows:
            return error(404, "Notification not found.")
        _mark(tx, user, rows)
    return jsonify(ok=True)


@bp.post("/notifications/read-all")
@require_auth
def mark_all_read():
    user = current_user()
    with transaction() as tx:
        _mark(tx, user, [r for r in _visible(tx, user) if not r["read_flag"]])
    return jsonify(ok=True)


def _remove(tx, user: dict, rows: list[dict]) -> int:
    now = utcnow()
    own = [r["id"] for r in rows if r["user_id"]]
    shared = [r["id"] for r in rows if not r["user_id"]]
    if own:
        marks = ", ".join(["%s"] * len(own))
        tx.execute(f"DELETE FROM notifications WHERE id IN ({marks}) AND user_id = %s", (*own, user["id"]))
    if shared:
        tx.executemany(
            """INSERT INTO notification_reads (notification_id, user_id, read_at, dismissed_at) VALUES (%s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE dismissed_at = VALUES(dismissed_at)""",
            [(nid, user["id"], now, now) for nid in shared],
        )
    if rows:
        tx.after_commit(notifier.changed)
    return len(rows)


@bp.delete("/notifications/<notification_id>")
@require_auth
def delete_notification(notification_id: str):
    user = current_user()
    with transaction() as tx:
        rows = _visible(tx, user, "AND n.id = %s", (notification_id,))
        if not rows:
            return error(404, "Notification not found.")
        _remove(tx, user, rows)
    return jsonify(ok=True)


@bp.delete("/notifications")
@require_auth
def delete_notifications():
    user = current_user()
    only_read = _truthy(request.args.get("read"))
    with transaction() as tx:
        rows = _visible(tx, user)
        if only_read:
            rows = [r for r in rows if r["read_flag"]]
        removed = _remove(tx, user, rows)
    return jsonify(ok=True, removed=removed)


# ------------------------------------------------------------ preferences
@bp.get("/notifications/preferences")
@require_auth
def get_preferences():
    return jsonify(notifier.preferences(query, current_user()))


@bp.put("/notifications/preferences")
@require_auth
def put_preferences():
    user = current_user()
    body = request.get_json(silent=True) or {}
    changes = body.get("preferences")
    if not isinstance(changes, list):
        return error(400, 'Send {"preferences": [{"category": ..., "inApp": true/false, "email": true/false}]}.')
    try:
        with transaction() as tx:
            notifier.save_preferences(tx, user, changes)
            tx.after_commit(notifier.changed)  # the list may have changed for open streams
    except notifier.PreferenceError as exc:
        return error(400, str(exc))
    return jsonify(notifier.preferences(query, user))


# ------------------------------------------------------------ phone notifications (Web Push)
@bp.get("/notifications/push/config")
@require_auth
def push_config():
    """{"enabled", "publicKey", "subscribed"?}: whether phone alerts can be turned on, and the key browsers need."""
    import push

    if not push.enabled():
        return jsonify(enabled=False, publicKey=None)
    endpoint = request.args.get("endpoint") or ""
    subscribed = None
    if endpoint:
        subscribed = bool(query_one("SELECT 1 AS x FROM push_subscriptions WHERE user_id = %s AND endpoint_hash = %s",
                                    (current_user()["id"], push.endpoint_hash(endpoint))))
    return jsonify(enabled=True, publicKey=current_app.config["VAPID_PUBLIC_KEY"], subscribed=subscribed)


@bp.post("/notifications/push/subscription")
@require_auth
def push_subscribe():
    """Body: {"subscription": PushSubscription.toJSON(), "device"?: "Android Chrome"}. Turns alerts on for this browser."""
    import push

    if not push.enabled():
        return error(503, "Phone notifications aren't switched on for J Eats yet.")
    body = request.get_json(silent=True) or {}
    device = str(body.get("device") or "").strip()[:120] or None
    try:
        with transaction() as tx:
            push.save_subscription(tx, current_user()["id"], body.get("subscription"), device)
    except push.PushError as exc:
        return error(400, str(exc))
    return jsonify(ok=True), 201


@bp.delete("/notifications/push/subscription")
@require_auth
def push_unsubscribe():
    """Body: {"endpoint"}: turn alerts off for this browser (without an endpoint: for all my devices)."""
    import push

    if not push.table_ready():
        return jsonify(ok=True)
    endpoint = str((request.get_json(silent=True) or {}).get("endpoint") or "").strip() or None
    with transaction() as tx:
        push.delete_subscription(tx, current_user()["id"], endpoint)
    return jsonify(ok=True)


# ------------------------------------------------------------ live stream
@bp.post("/notifications/stream-ticket")
@require_auth
def stream_ticket():
    user = current_user()
    import security
    blocked = security.consume(
        ("stream_ticket_user", user["id"]),
        message="Too many live connections requested. Close a tab and try again shortly.",
        actor_id=user["id"], actor_role=user.get("role"), target_type="stream",
    )
    if blocked:
        return blocked
    now = datetime.now(timezone.utc)
    ticket = jwt.encode(
        {"sub": user["id"], "ver": int(user.get("token_version") or 0), **_session_claim(), "aud": TICKET_AUDIENCE,
         "typ": "notification-stream", "jti": uuid.uuid4().hex, "iat": now,
         "exp": now + timedelta(seconds=TICKET_SECONDS)},
        current_app.config["JWT_SECRET"], algorithm="HS256",
    )
    return jsonify(ticket=ticket, expiresIn=TICKET_SECONDS)


def _ticket_user(ticket: str) -> dict | None:
    try:
        claims = jwt.decode(ticket, current_app.config["JWT_SECRET"], algorithms=["HS256"], audience=TICKET_AUDIENCE,
                            options={"require": ["sub", "exp", "aud", "typ"]}, leeway=5)
    except jwt.InvalidTokenError:
        return None
    if claims.get("typ") != "notification-stream" or not claims.get("jti"):
        return None
    import security

    # Single use (Campus Shield W4): a copied stream link can't open a second stream.
    expires = datetime.fromtimestamp(float(claims["exp"]), timezone.utc).replace(tzinfo=None) + timedelta(seconds=10)
    if not security.claim_ticket(str(claims["jti"]), expires):
        return None
    user = _active_user(claims["sub"], claims)
    if user:
        user = {**user, "_stream_sid": claims.get("sid")}
    return user


def _session_claim() -> dict:
    """{"sid": ...} for a stream ticket: the stream ends when this device session does."""
    import sessions

    row = sessions.current()
    return {"sid": row["id"]} if row else {}


def _active_user(user_id: str, claims: dict) -> dict | None:
    import sessions

    user = query_one("SELECT * FROM users WHERE id = %s", (user_id,))
    if not user or user["status"] == "suspended" or not token_is_current(claims, user):
        return None
    if sessions.check(claims, user):  # this device was signed out, or its session ended
        return None
    if user["role"] != "admin" and user["verification_status"] != "approved":
        return None
    return user


def _event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


@bp.get("/notifications/stream")
def stream():
    """Public route: the ticket in the query string is the sign-in (see the module docstring)."""
    user = _ticket_user(request.args.get("ticket") or "")
    if not user:
        return error(401, "This stream link has expired. Ask for a new ticket.")
    cfg = current_app.config
    lifetime = float(cfg.get("NOTIFY_STREAM_SECONDS", 300))
    check_every = float(cfg.get("NOTIFY_STREAM_POLL_SECONDS", 3))
    keepalive = float(cfg.get("NOTIFY_STREAM_KEEPALIVE_SECONDS", 15))
    claims = {"ver": int(user.get("token_version") or 0), **({"sid": user["_stream_sid"]} if user.get("_stream_sid") else {})}

    @stream_with_context
    def events():
        # Never hold a database connection while waiting: an idle stream would
        # pin one for its whole lifetime (300 s), and a few hundred open tabs
        # would exhaust MariaDB's connections. Each check opens a fresh one
        # (which also sees the newest rows) and closes it again.
        close_db()
        state = unread_state(query, user)
        close_db()
        yield "retry: 5000\n\n"
        yield _event("notifications", {k: state[k] for k in ("unread", "latestId")})
        seen = notifier.signal.seq
        started = last_sent = time.monotonic()
        while time.monotonic() - started < lifetime:
            remaining = lifetime - (time.monotonic() - started)
            seen = notifier.signal.wait(seen, min(check_every, max(remaining, 0)))
            try:
                if not _active_user(user["id"], claims):  # signed out, suspended or password changed
                    yield _event("bye", {"reason": "signed-out"})
                    return
                fresh = unread_state(query, user)
            finally:
                close_db()
            if fresh != state:
                state = fresh
                last_sent = time.monotonic()
                yield _event("notifications", {k: state[k] for k in ("unread", "latestId")})
            elif time.monotonic() - last_sent >= keepalive:
                last_sent = time.monotonic()
                yield ": keep-alive\n\n"
        yield _event("bye", {"reason": "reconnect"})

    return Response(events(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no",  # tell nginx not to buffer the stream
    })
