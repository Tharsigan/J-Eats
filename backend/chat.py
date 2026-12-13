"""Customer-rider chat for one order.

* Only the order's customer and the rider who holds the job now take part. Each
  message records the rider assignment it belongs to; a rider sees only their
  own assignment's messages (plus system lines), so after a reassignment the old
  rider sees nothing and the new rider doesn't read the old conversation.
* The chat opens when a rider accepts and turns read-only 30 minutes after the
  order is delivered or cancelled.
* Plain text, 1-500 characters. The server refuses handover codes, card numbers,
  login tokens and passwords/OTPs (they must never travel through chat).
* `clientId` (from the sender's device) makes a retried send idempotent; the
  message id doubles as the live stream's event id, so a reconnecting device
  catches up with `after=<last id>`.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from common import notify, utcnow
from order_access import current_job
import tracking

MAX_LEN = 500
CLOSE_AFTER = timedelta(minutes=30)
NOTIFY_EVERY = timedelta(seconds=30)  # each burst of messages pops up, without one alert per line
QUICK_REPLIES = {
    "customer": ["I'm at the gate", "Coming down now", "Please call me", "I'm on my way"],
    "courier": ["On my way", "At the counter", "I'm at the drop-off point", "Running a few minutes late"],
}


class ChatError(Exception):
    def __init__(self, status: int, message: str, code: str | None = None):
        super().__init__(message)
        self.status, self.code = status, code


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_SECRET_WORD = re.compile(r"\b(password|passcode|pass\s*word|pwd|otp|one[-\s]?time\s*(?:code|password)|pin)\b\s*(?:is|:|=|-)?\s*\S+",
                          re.IGNORECASE)


def sensitive_reason(body: str, handover_code: str | None) -> str | None:
    """Why a message must not be sent, or None."""
    if handover_code:
        squeezed = re.sub(r"[\s\-.]", "", body)
        if re.search(rf"(?<!\d){re.escape(handover_code)}(?!\d)", squeezed):
            return "Don't share your handover code in chat. Show it to the rider in person."
    for run in re.findall(r"(?:\d[ \-]?){13,19}", body):
        digits = re.sub(r"\D", "", run)
        if 13 <= len(digits) <= 19 and _luhn(digits):
            return "Card numbers can't be sent in chat."
    if _JWT.search(body):
        return "Login tokens can't be sent in chat."
    if _SECRET_WORD.search(body):
        return "Passwords and one-time codes can't be sent in chat."
    return None


def participant(q, user: dict, order: dict) -> dict | None:
    """{'role', 'assignment', 'courier_id'} for the customer or the current rider, else None."""
    job = current_job(order["id"], q)
    if user["role"] == "customer" and order["customer_id"] == user["id"]:
        role = "customer"
    elif user["role"] == "courier" and job and job["courier_id"] == user["id"] and job["status"] in ("accepted", "picked"):
        role = "courier"
    else:
        return None
    assignment = tracking.assignment_no(q, job["id"]) if job and job.get("courier_id") else 0
    return {"role": role, "assignment": assignment, "courier_id": job["courier_id"] if job else None, "job": job}


def is_open(q, order: dict, part: dict) -> bool:
    if not part["courier_id"]:
        return False
    if order["status"] in ("delivered", "cancelled"):
        ended = q("SELECT MAX(at) AS at FROM order_status_history WHERE order_id = %s AND status = %s",
                  (order["id"], order["status"]))
        at = ended and ended["at"]
        return bool(at and utcnow() - at < CLOSE_AFTER)
    return True


def _visible_sql(part: dict) -> tuple[str, tuple]:
    if part["role"] == "courier":
        return "(sender_role = 'system' OR (courier_id = %s AND assignment_no = %s))", (part["courier_id"], part["assignment"])
    return "1=1", ()


def message_json(r: dict, me: str) -> dict:
    return {"id": int(r["id"]), "orderId": r["order_id"], "senderRole": r["sender_role"], "kind": r["kind"],
            "body": r["body"] if r["purged_at"] is None else None, "mine": r["sender_id"] == me,
            "clientId": r["client_id"] if r["sender_id"] == me else None,
            "createdAt": r["created_at"].isoformat(timespec="milliseconds") + "Z"}


def list_messages(q, qa, order: dict, user: dict, part: dict, after: int = 0, limit: int = 200) -> dict:
    where, params = _visible_sql(part)
    rows = qa(f"SELECT * FROM order_messages WHERE order_id = %s AND id > %s AND {where} ORDER BY id LIMIT %s",
              (order["id"], int(after), *params, int(limit)))
    other = q(
        """SELECT r.last_read_id FROM order_message_reads r JOIN users u ON u.id = r.user_id
           WHERE r.order_id = %s AND r.user_id <> %s AND u.role = %s""",
        (order["id"], user["id"], "courier" if part["role"] == "customer" else "customer"))
    mine = q("SELECT last_read_id FROM order_message_reads WHERE order_id = %s AND user_id = %s", (order["id"], user["id"]))
    unread = q(f"""SELECT COUNT(*) AS n FROM order_messages WHERE order_id = %s AND {where}
                   AND id > %s AND (sender_id IS NULL OR sender_id <> %s)""",
               (order["id"], *params, int(mine["last_read_id"]) if mine else 0, user["id"]))["n"]
    return {"messages": [message_json(r, user["id"]) for r in rows],
            "otherLastReadId": int(other["last_read_id"]) if other else 0,
            "myLastReadId": int(mine["last_read_id"]) if mine else 0,
            "unread": int(unread), "open": is_open(q, order, part),
            "quickReplies": QUICK_REPLIES[part["role"]]}


def send(tx, order: dict, user: dict, part: dict, body, client_id, kind: str = "text") -> tuple[dict, bool]:
    """Store a message. Returns (message row, created). Raises ChatError."""
    if not is_open(tx.query_one, order, part):
        raise ChatError(409, "This conversation is closed.", "conversation_closed")
    text = re.sub(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]", "", str(body or "")).strip()
    if not 1 <= len(text) <= MAX_LEN:
        raise ChatError(400, f"Messages are 1 to {MAX_LEN} characters.")
    cid = str(client_id or "").strip()[:36] or None
    if cid and not re.fullmatch(r"[A-Za-z0-9_\-]{8,36}", cid):
        raise ChatError(400, "clientId must be 8-36 letters, digits, - or _.")
    if cid:
        dup = tx.query_one("SELECT * FROM order_messages WHERE sender_id = %s AND client_id = %s", (user["id"], cid))
        if dup:
            return dup, False
    reason = sensitive_reason(text, order.get("handover_code"))
    if reason:
        raise ChatError(422, reason, "sensitive_content")
    kind = "quick" if kind == "quick" and text in QUICK_REPLIES[part["role"]] else "text"
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    mid = tx.execute(
        """INSERT INTO order_messages (order_id, courier_id, assignment_no, sender_id, sender_role, kind, body, client_id, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (order["id"], part["courier_id"], part["assignment"], user["id"], part["role"], kind, text, cid, now))
    tx.execute("""INSERT INTO order_message_reads (order_id, user_id, last_read_id, read_at) VALUES (%s, %s, %s, %s)
                  ON DUPLICATE KEY UPDATE last_read_id = GREATEST(last_read_id, VALUES(last_read_id)), read_at = VALUES(read_at)""",
               (order["id"], user["id"], mid, now))
    _notify_other(tx, order, part, user)
    tracking._bump_after_commit(tx)
    return tx.query_one("SELECT * FROM order_messages WHERE id = %s", (mid,)), True


def _notify_other(tx, order: dict, part: dict, sender: dict) -> None:
    """'New message from your rider' (no body), at most once per 30 seconds per conversation."""
    if part["role"] == "customer":
        to, title, href, typ = part["courier_id"], f"New message from the customer · {order['id']}", "/courier/navigate", "chat_message_rider"
    else:
        to, title, href, typ = order["customer_id"], f"New message from your rider · {order['id']}", f"/customer/track?id={order['id']}", "chat_message"
    if not to:
        return
    recent = tx.query_one("SELECT 1 FROM notifications WHERE user_id = %s AND type = %s AND title = %s AND created_at > %s LIMIT 1",
                          (to, typ, title, utcnow() - NOTIFY_EVERY))
    if not recent:
        notify(tx, user_id=to, title=title, body="Open the chat to read it.", href=href, type=typ)


def mark_read(tx, order: dict, user: dict, part: dict, last_id) -> int:
    try:
        last = max(0, int(last_id))
    except (TypeError, ValueError):
        raise ChatError(400, "lastReadId must be a message id.")
    where, params = _visible_sql(part)
    top = tx.query_one(f"SELECT COALESCE(MAX(id), 0) AS m FROM order_messages WHERE order_id = %s AND {where}", (order["id"], *params))["m"]
    last = min(last, int(top))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    tx.execute("""INSERT INTO order_message_reads (order_id, user_id, last_read_id, read_at) VALUES (%s, %s, %s, %s)
                  ON DUPLICATE KEY UPDATE last_read_id = GREATEST(last_read_id, VALUES(last_read_id)), read_at = VALUES(read_at)""",
               (order["id"], user["id"], last, now))
    # Wake the other side's stream so "Seen" appears (the hub watches session seq).
    tx.execute("UPDATE tracking_sessions SET seq = seq + 1 WHERE order_id = %s AND status <> 'ended'", (order["id"],))
    tracking._bump_after_commit(tx)
    row = tx.query_one("SELECT last_read_id FROM order_message_reads WHERE order_id = %s AND user_id = %s", (order["id"], user["id"]))
    return int(row["last_read_id"])


def system_line(tx, order_id: str, text: str) -> None:
    """A neutral line both sides see (e.g. 'Your rider changed')."""
    tx.execute("""INSERT INTO order_messages (order_id, sender_role, kind, body, created_at)
                  VALUES (%s, 'system', 'system', %s, %s)""",
               (order_id, text[:MAX_LEN], datetime.now(timezone.utc).replace(tzinfo=None)))
