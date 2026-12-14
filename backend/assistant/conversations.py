"""Joe's conversations and messages, always scoped to their owner.

Every query here filters by the signed-in user's id: a conversation that
belongs to someone else is handled exactly like one that does not exist
(AssistantNotFound, 404), so ids cannot be probed.

History sent to Gemini (`history_window`):
  * complete exchanges only: a user message plus Joe's ok reply to it
    (failed, blocked or still-pending exchanges are skipped);
  * the newest AI_HISTORY_EXCHANGES of them, then the oldest whole
    exchanges dropped until the text fits AI_HISTORY_MAX_CHARS;
  * tool results are never stored or replayed. A Joe message keeps only
    the ids it showed (refs_json), sent back as a short note without
    prices, so Gemini must call a tool again for current values.
"""
from __future__ import annotations

import json

import pymysql
from flask import current_app

from common import new_id, utcnow
from db import query, query_one, transaction

from .errors import AssistantNotFound

TITLE_CHARS = 60
LIST_LIMIT = 20


def _iso(dt) -> str | None:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z") if dt else None


# ---------------------------------------------------------------- conversations
def create(user: dict) -> dict:
    cid = new_id("conv")
    now = utcnow()
    with transaction() as tx:
        tx.execute(
            "INSERT INTO ai_conversations (id, user_id, title, created_at, last_message_at) VALUES (%s, %s, '', %s, %s)",
            (cid, user["id"], now, now),
        )
    return {"id": cid, "title": "", "lastMessageAt": _iso(now)}


def list_for(user: dict) -> list[dict]:
    rows = query(
        "SELECT id, title, language, last_message_at FROM ai_conversations WHERE user_id = %s "
        "ORDER BY last_message_at DESC, id DESC LIMIT %s",
        (user["id"], LIST_LIMIT),
    )
    return [{"id": r["id"], "title": r["title"] or "New chat", "language": r["language"],
             "lastMessageAt": _iso(r["last_message_at"])} for r in rows]


def get_owned(user: dict, conversation_id: str) -> dict:
    row = query_one("SELECT * FROM ai_conversations WHERE id = %s AND user_id = %s",
                    (str(conversation_id)[:40], user["id"]))
    if not row:
        raise AssistantNotFound("Conversation not found.")
    return row


def _rowcount(tx, sql: str, params) -> int:
    with tx.conn.cursor() as cur:
        return cur.execute(sql, params)


def delete(user: dict, conversation_id: str) -> None:
    """Hard delete: messages and feedback go with it (ON DELETE CASCADE)."""
    with transaction() as tx:
        n = _rowcount(tx, "DELETE FROM ai_conversations WHERE id = %s AND user_id = %s",
                       (str(conversation_id)[:40], user["id"]))
    if not n:
        raise AssistantNotFound("Conversation not found.")


def delete_all(user: dict) -> int:
    with transaction() as tx:
        return _rowcount(tx, "DELETE FROM ai_conversations WHERE user_id = %s", (user["id"],))


# ---------------------------------------------------------------- messages
def messages(conversation_id: str, limit: int = 200) -> list[dict]:
    """Messages oldest first (the caller has already checked ownership)."""
    rows = query(
        "SELECT * FROM (SELECT * FROM ai_messages WHERE conversation_id = %s ORDER BY seq DESC LIMIT %s) t "
        "ORDER BY seq",
        (conversation_id, limit),
    )
    return rows


def find_by_client_id(conversation_id: str, client_message_id: str) -> tuple[dict | None, dict | None]:
    """(the user message with that client id, Joe's reply to it) or (None, None)."""
    user_msg = query_one(
        "SELECT * FROM ai_messages WHERE conversation_id = %s AND client_message_id = %s",
        (conversation_id, client_message_id),
    )
    if not user_msg:
        return None, None
    reply = query_one("SELECT * FROM ai_messages WHERE conversation_id = %s AND reply_to = %s ORDER BY seq DESC LIMIT 1",
                      (conversation_id, user_msg["id"]))
    return user_msg, reply


def add_user_message(conversation_id: str, text: str, client_message_id: str) -> dict | None:
    """Save the user's (redacted) message as pending. None if that client id is already saved."""
    mid = new_id("msg")
    try:
        with transaction() as tx:
            tx.execute(
                "INSERT INTO ai_messages (id, conversation_id, role, content, client_message_id, status, created_at) "
                "VALUES (%s, %s, 'user', %s, %s, 'pending', %s)",
                (mid, conversation_id, text, client_message_id, utcnow()),
            )
    except pymysql.err.IntegrityError:
        return None
    return query_one("SELECT * FROM ai_messages WHERE id = %s", (mid,))


def retry_user_message(message_id: str) -> None:
    """A failed message is being sent again with the same client id: mark it pending once more."""
    with transaction() as tx:
        tx.execute("UPDATE ai_messages SET status = 'pending' WHERE id = %s", (message_id,))


def finish(conversation: dict, user_msg: dict, *, reply: str | None, refs: list[dict] | None, status: str,
           language: str | None = None, extra: dict | None = None) -> dict | None:
    """Close an exchange: mark the user message, save Joe's reply (if any), touch the conversation.

    status is ok, blocked or error. On error no reply is saved, so the user can retry.
    """
    now = utcnow()
    reply_row = None
    with transaction() as tx:
        tx.execute("UPDATE ai_messages SET status = %s WHERE id = %s", (status, user_msg["id"]))
        if reply is not None:
            rid = new_id("msg")
            payload = {"refs": refs or [], **(extra or {})}
            tx.execute(
                "INSERT INTO ai_messages (id, conversation_id, role, content, refs_json, reply_to, status, created_at) "
                "VALUES (%s, %s, 'model', %s, %s, %s, %s, %s)",
                (rid, conversation["id"], reply, json.dumps(payload, ensure_ascii=False), user_msg["id"], status, now),
            )
            reply_row = {"id": rid}
        sets, params = ["last_message_at = %s"], [now]
        if not conversation["title"]:
            sets.append("title = %s")
            params.append(_title(user_msg["content"]))
        if language and status == "ok":
            sets.append("language = %s")
            params.append(language)
        tx.execute(f"UPDATE ai_conversations SET {', '.join(sets)} WHERE id = %s", (*params, conversation["id"]))
    if reply_row:
        return query_one("SELECT * FROM ai_messages WHERE id = %s", (reply_row["id"],))
    return None


def _title(text: str) -> str:
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= TITLE_CHARS else one_line[: TITLE_CHARS - 1].rstrip() + "…"


def payload(row: dict) -> dict:
    try:
        return json.loads(row.get("refs_json") or "{}") or {}
    except ValueError:
        return {}


# ---------------------------------------------------------------- history for Gemini
def history_window(conversation_id: str, exclude_message_id: str | None = None) -> tuple[list[tuple[str, str]], list[dict]]:
    history, refs, _summary = history_and_summary(conversation_id, exclude_message_id)
    return history, refs


def history_and_summary(conversation_id: str, exclude_message_id: str | None = None):
    """([(role, text), ...] oldest first, refs shown in those exchanges)."""
    cfg = current_app.config
    max_exchanges = int(cfg["AI_HISTORY_EXCHANGES"])
    max_chars = int(cfg["AI_HISTORY_MAX_CHARS"])
    rows = query(
        "SELECT * FROM ai_messages WHERE conversation_id = %s ORDER BY seq DESC LIMIT %s",
        (conversation_id, (max_exchanges + 8) * 4 + 10),
    )
    replies = {r["reply_to"]: r for r in rows if r["role"] == "model" and r["status"] == "ok" and r["reply_to"]}
    exchanges = []  # newest first
    for r in rows:
        if r["role"] != "user" or r["id"] == exclude_message_id or r["status"] != "ok":
            continue
        reply = replies.get(r["id"])
        if not reply:
            continue
        exchanges.append((r, reply))
        if len(exchanges) == max_exchanges + 8:
            break
    exchanges.reverse()
    older, exchanges = exchanges[:-max_exchanges] if len(exchanges) > max_exchanges else [], exchanges[-max_exchanges:]

    def text_of(reply):
        refs = payload(reply).get("refs") or []
        note = refs_note(refs)
        return reply["content"] + (f"\n\n[{note}]" if note else "")

    turns = [(u["content"], text_of(m), m) for u, m in exchanges]
    dropped = list(older)
    while turns and sum(len(a) + len(b) for a, b, _ in turns) > max_chars:
        dropped.append(exchanges[len(exchanges) - len(turns)])
        turns.pop(0)
    from .context import summarize_older
    summary = summarize_older(dropped, payload)
    history, refs = [], []
    for user_text, model_text, reply in turns:
        history += [("user", user_text), ("model", model_text)]
        refs += payload(reply).get("refs") or []
    return history, refs, summary


def add_exchange(conversation: dict, user_text: str, reply: str, *, refs: list[dict], language: str = "en") -> None:
    """A complete exchange added by J-Eats itself (a confirmed action's verified outcome), so the chat
    and Gemini's history show what really happened."""
    now = utcnow()
    uid, rid = new_id("msg"), new_id("msg")
    with transaction() as tx:
        tx.execute("INSERT INTO ai_messages (id, conversation_id, role, content, status, created_at) "
                   "VALUES (%s, %s, 'user', %s, 'ok', %s)", (uid, conversation["id"], user_text[:200], now))
        tx.execute("INSERT INTO ai_messages (id, conversation_id, role, content, refs_json, reply_to, status, created_at) "
                   "VALUES (%s, %s, 'model', %s, %s, %s, 'ok', %s)",
                   (rid, conversation["id"], reply, json.dumps({"refs": refs, "language": language, "system": True},
                                                               ensure_ascii=False), uid, now))
        tx.execute("UPDATE ai_conversations SET last_message_at = %s WHERE id = %s", (now, conversation["id"]))


def refs_note(refs: list[dict]) -> str:
    """'shown: item m_garden Garden Rice & Curry, order JE-1045' (no prices or statuses)."""
    if not refs:
        return ""
    return "shown: " + ", ".join(
        f"{r['kind']} {r['id']}" + (f" {r['name']}" if r.get("name") else "") for r in refs[:12]
    )
