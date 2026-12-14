"""One chat request, start to finish (POST /api/ai/conversations/<id>/messages).

 1. the route's @require_auth has loaded the user
 2. Joe on? (key, AI_ENABLED, admin switch, SDK)            else 503
 3. privacy notice accepted at the current version          else 428 privacy_notice_required
 4. conversation is mine                                    else 404
 5. body valid; a known clientMessageId returns the saved answer (no Gemini call)
 6. redact personal details from the message
 7. reserve usage (user 10 min, user day, platform day)     else 429 + Retry-After
 8. take the per-user lease                                 else 409
 9. system instructions + context line + history window + the message
10. tool loop, automatic calling off: at most AI_MAX_TOOL_CALLS tool calls,
    then only `answer`; AI_TIMEOUT_SECONDS overall
11. the answer contract (answer.py)
12. save both messages, count tokens, write ai_requests, release the lease

Logs never hold message text: only ids, role, tool names, counts, latency,
status and error codes.
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from functools import lru_cache
from pathlib import Path

from flask import current_app, g

import order_flow
from common import local_now, utcnow
from db import query, query_one

from . import answer, cache, context, control, conversations, gemini_client, quota, redact, router, tools, transcribe, usage
from . import settings as joe_settings
from .errors import AssistantBusy, AssistantError, AssistantNotFound, AssistantUnavailable

log = logging.getLogger("jeats.assistant")

LANGUAGES = ["en", "ta", "si"]
BETA_LANGUAGES = ["si"]
TROUBLE = "Joe is having trouble right now. Your orders and wallet are not affected. Please try again in a moment."
OFF = "Joe is not available right now."
BLOCKED_REPLY = ("Sorry, I can't help with that. I can help you find food, check your orders, wallet and payments, "
                 "or explain how J-Eats works.")
PAGE = re.compile(r"^/[A-Za-z0-9/_\-\[\]]{0,99}$")
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@lru_cache(maxsize=1)
def system_prompt() -> str:
    return (Path(__file__).parent / "prompts" / "system.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------- notice and status
def notice_accepted(user: dict) -> bool:
    row = query_one("SELECT notice_version FROM ai_user_state WHERE user_id = %s", (user["id"],))
    return bool(row and row["notice_version"] == current_app.config["AI_NOTICE_VERSION"])


def accept_notice(user: dict, version) -> None:
    if version != current_app.config["AI_NOTICE_VERSION"]:
        raise AssistantError("Please read the latest privacy notice first.", code="notice_version")
    usage._exec(
        "INSERT INTO ai_user_state (user_id, notice_version, notice_accepted_at) VALUES (%s, %s, %s) "
        "ON DUPLICATE KEY UPDATE notice_version = VALUES(notice_version), notice_accepted_at = VALUES(notice_accepted_at)",
        (user["id"], version, utcnow()),
    )


def require_notice(user: dict) -> None:
    if not notice_accepted(user):
        raise AssistantError("Please read and accept Joe's privacy notice first.",
                             code="privacy_notice_required", status=428)


def status(user: dict | None) -> dict:
    cfg = current_app.config
    out = {"enabled": control.enabled(), "languages": LANGUAGES, "betaLanguages": BETA_LANGUAGES,
           "noticeVersion": cfg["AI_NOTICE_VERSION"], "maxMessageChars": cfg["AI_MAX_MESSAGE_CHARS"],
           "voice": transcribe.status()}
    if user:
        try:
            out["noticeAccepted"] = notice_accepted(user)
        except Exception:  # noqa: BLE001 - migration 010 not applied: Joe is off anyway
            out["noticeAccepted"] = False
    return out


def require_on() -> None:
    if not control.enabled():
        raise AssistantUnavailable(OFF, code="disabled")


# ---------------------------------------------------------------- input
def validate_body(body) -> tuple[str, str, str | None]:
    if not isinstance(body, dict):
        raise AssistantError("Please type a question (up to 1,000 characters).", code="invalid_message")
    limit = int(current_app.config["AI_MAX_MESSAGE_CHARS"])
    text = body.get("message")
    if not isinstance(text, str):
        raise AssistantError(f"Please type a question (up to {limit:,} characters).", code="invalid_message")
    text = CONTROL_CHARS.sub("", text).strip()
    if not text or len(text) > limit:
        raise AssistantError(f"Please type a question (up to {limit:,} characters).", code="invalid_message")
    client_id = body.get("clientMessageId")
    try:
        client_id = str(uuid.UUID(str(client_id)))
    except (ValueError, TypeError, AttributeError):
        raise AssistantError("clientMessageId must be a UUID.", code="invalid_client_id") from None
    page = body.get("page")
    page = page if isinstance(page, str) and PAGE.match(page) else None
    ctx = body.get("context") if isinstance(body.get("context"), dict) else {}
    g.joe_cart = context.clean_cart(ctx.get("cart"))  # ids and quantities only (get_cart prices them)
    return text, client_id, page


def _context(user: dict, page: str | None, summary: str = "") -> str:
    now = local_now()
    lines = [
        "## Context (from J-Eats, not from the user)",
        f"- Signed-in role: {user['role']}" + (f" ({user['customer_sub_role']})" if user.get("customer_sub_role") else ""),
        f"- Local time in Sri Lanka: {now.strftime('%A %d %B %Y, %H:%M')}",
    ]
    if page:
        lines.append(f"- Page the user has open: {page} ({context.page_kind(page, user['role'])})")
    cart = getattr(g, "joe_cart", None) or []
    if user["role"] == "customer" and cart:
        lines.append(f"- The user's cart has {sum(l['quantity'] for l in cart)} item(s) (use get_cart for details)")
    lines.append("- Tools available to this user: " + ", ".join(tools.tools_for(user["role"])))
    if summary:
        lines.append("- " + summary)
    return system_prompt() + "\n\n" + "\n".join(lines)


# ---------------------------------------------------------------- replies as JSON
def _reply_json(conversation_id: str, msg: dict, user: dict) -> dict:
    data = conversations.payload(msg)
    return {
        "messageId": msg["id"], "conversationId": conversation_id, "reply": msg["content"],
        "status": msg["status"], "language": data.get("language", "en"),
        "cards": answer.cards_for(user, data.get("refs") or []),
        "actions": data.get("actions") or [], "suggestions": data.get("suggestions") or [],
        "sources": data.get("sources") or [], "redacted": bool(data.get("redacted")),
        "mode": data.get("mode", "gemini"), "createdAt": conversations._iso(msg["created_at"]),
    }


def conversation_json(user: dict, conv: dict) -> dict:
    rows = conversations.messages(conv["id"])
    rated = {r["message_id"]: r["rating"] for r in query(
        "SELECT f.message_id, f.rating FROM ai_feedback f JOIN ai_messages m ON m.id = f.message_id "
        "WHERE m.conversation_id = %s AND f.user_id = %s", (conv["id"], user["id"]))}
    out = []
    for m in rows:
        if m["role"] == "user":
            out.append({"id": m["id"], "role": "user", "text": m["content"], "status": m["status"],
                        "clientMessageId": m["client_message_id"], "createdAt": conversations._iso(m["created_at"])})
        else:
            j = _reply_json(conv["id"], m, user)
            out.append({"id": m["id"], "role": "model", "text": j["reply"], "status": m["status"],
                        "replyTo": m["reply_to"], "language": j["language"], "cards": j["cards"],
                        "actions": j["actions"], "suggestions": j["suggestions"], "sources": j["sources"],
                        "redacted": j["redacted"], "feedback": rated.get(m["id"]), "createdAt": j["createdAt"]})
    return {"id": conv["id"], "title": conv["title"] or "New chat", "messages": out,
            "lastMessageAt": conversations._iso(conv["last_message_at"])}


# ---------------------------------------------------------------- the request
def send_message(user: dict, conversation_id: str, body) -> dict:
    require_on()
    require_notice(user)
    conv = conversations.get_owned(user, conversation_id)
    text, client_id, page = validate_body(body)

    existing, saved = conversations.find_by_client_id(conv["id"], client_id)
    if saved:  # a retry of a message already answered: no second Gemini call, nothing counted
        return _reply_json(conv["id"], saved, user)
    if existing and existing["status"] == "pending":
        raise AssistantBusy("Joe is still answering that message. Please wait a moment.")

    clean, redacted = redact.redact_text(text)
    if control.paused():
        raise AssistantUnavailable(TROUBLE, code="paused")
    reservation = usage.reserve(user["id"])
    try:
        lease = usage.acquire_lease(user["id"])
    except AssistantBusy:
        reservation.give_back()
        raise
    try:
        if existing:  # an earlier attempt failed: try the same message again
            conversations.retry_user_message(existing["id"])
            user_msg = existing
        else:
            user_msg = conversations.add_user_message(conv["id"], clean, client_id)
            if user_msg is None:  # the same clientMessageId arrived at the same moment
                reservation.give_back()
                raise AssistantBusy("Joe is still answering that message. Please wait a moment.")
        return _run(user, conv, user_msg, clean, redacted, page, reservation)
    finally:
        usage.release_lease(user["id"], lease)


class _Metered:
    """A Gemini session whose every call is counted by the free-tier meter first (quota.py)."""

    def __init__(self, session):
        self.session = session
        self.calls = 0

    def send_user(self, text, allowed):
        quota.claim_call()
        self.calls += 1
        return self.session.send_user(text, allowed)

    def send_tool_results(self, results, allowed):
        quota.claim_call()
        self.calls += 1
        return self.session.send_tool_results(results, allowed)


class _Collected:
    """What this request's tools returned that the answer contract needs."""

    def __init__(self, allowed):
        self.allowed: set[tuple[str, str]] = allowed
        self.tools_used: list[str] = []
        self.sources: list[dict] = []
        self.facts: dict[str, str] = {}
        self.snapshots: dict[tuple[str, str], dict] = {}
        self.actions: list[str] = []

    def run(self, user, name, args) -> dict:
        self.tools_used.append(name)
        result, refs = tools.run(user, name, args)
        result = dict(result)
        self.allowed |= set(refs)
        card = result.pop("_card", None)
        if isinstance(card, dict) and card.get("kind") in answer.SNAPSHOT_KINDS:
            key = (card["kind"], card["id"])
            self.snapshots[key] = card
            self.allowed.add(key)
        for k, v in (result.get("facts") or {}).items():
            self.facts[k] = v
        self.actions += [i for kind, i in refs if kind == "action"]
        if name == "search_help":
            for h in result.get("results", []):
                if h["id"] not in {s["id"] for s in self.sources}:
                    self.sources.append({"id": h["id"], "title": h["title"], "section": h["section"]})
        return result


def _router_on() -> bool:
    return bool(joe_settings.get("AI_ROUTER_ENABLED"))


def _run(user, conv, user_msg, text, redacted, page, reservation) -> dict:
    cfg = current_app.config
    started = time.monotonic()
    deadline = started + float(cfg["AI_TIMEOUT_SECONDS"])
    max_calls = int(cfg["AI_MAX_TOOL_CALLS"])
    names = tools.tools_for(user["role"])
    g.joe_conversation_id = conv["id"]
    history, history_refs, summary = conversations.history_and_summary(conv["id"], exclude_message_id=user_msg["id"])
    col = _Collected({(r["kind"], r["id"]) for r in history_refs if r.get("kind") and r.get("id")})
    tokens_in = tokens_out = 0
    mode = "gemini"

    def record(status_, code=None, language=None):
        usage.record_request(user=user, conversation_id=conv["id"], status=status_, error_code=code,
                             input_tokens=tokens_in, output_tokens=tokens_out, tools=col.tools_used,
                             latency_ms=int((time.monotonic() - started) * 1000), language=language)

    # 1. The deterministic router: no Gemini call for a clear, common request.
    if _router_on():
        plan = router.route(user, text)
        if plan:
            return _finish_plan(user, conv, user_msg, text, redacted, page, plan, col, record, mode="router")
        # 2. A help-only answer someone with the same role already got (first message only).
        if not history:
            hit = cache.get(user["role"], text)
            if hit:
                col.sources = hit.get("sources") or []
                return _finish_answer(user, conv, user_msg, text, redacted, hit["args"], col, record, mode="cache")

    turn = None
    final = None
    metered = None
    try:
        session = gemini_client.start_session(system=_context(user, page, summary), history=history,
                                              tools=tools.declarations_for(user["role"]))
        metered = _Metered(session)
        turn = metered.send_user(text, [*names, "answer"])
        for _ in range(max_calls + 2):
            tokens_in += turn.input_tokens
            tokens_out += turn.output_tokens
            if turn.blocked:
                break
            final = next((c for c in turn.calls if c.name == "answer"), None)
            if final or not turn.calls:
                break
            results = []
            for call in turn.calls:
                if len(col.tools_used) >= max_calls:
                    results.append({"id": call.id, "name": call.name,
                                    "result": {"error": "Tool limit reached. Call answer now with what you have."}})
                    continue
                results.append({"id": call.id, "name": call.name, "result": col.run(user, call.name, call.args)})
            if time.monotonic() > deadline:
                raise gemini_client.GeminiError("timeout")
            turn = metered.send_tool_results(
                results, ["answer"] if len(col.tools_used) >= max_calls else [*names, "answer"])
    except quota.QuotaExhausted as exc:
        log.info("Joe Gemini budget %s: conversation %s (fallback)", exc.reason, conv["id"])
        if not _router_on():
            return _fail(user, conv, user_msg, reservation, record, "quota_" + exc.reason)
        return _fallback(user, conv, user_msg, text, redacted, page, col, record, reservation, "quota_" + exc.reason)
    except gemini_client.GeminiError as exc:
        if _router_on():
            if exc.code == "rate_limited":
                quota.start_cooldown()
            control.record_failure()
            return _fallback(user, conv, user_msg, text, redacted, page, col, record, reservation, exc.code)
        return _fail(user, conv, user_msg, reservation, record, exc.code)
    except AssistantError:
        raise
    except Exception as exc:  # noqa: BLE001 - logged by type only: str(exc) could echo the prompt
        log.error("Joe request failed: %s (conversation %s, user %s)", type(exc).__name__, conv["id"], user["id"])
        return _fail(user, conv, user_msg, reservation, record, "internal")

    usage.add_tokens(tokens_in + tokens_out)
    control.record_success()

    if final is None and not turn.blocked and not turn.text.strip():
        if _router_on():
            return _fallback(user, conv, user_msg, text, redacted, page, col, record, reservation, "no_answer")
        return _fail(user, conv, user_msg, reservation, record, "no_answer")
    if turn.blocked:
        msg = conversations.finish(conv, user_msg, reply=BLOCKED_REPLY, refs=[], status="blocked",
                                   extra={"language": "en", "redacted": redacted})
        record("blocked", "blocked")
        log.info("Joe blocked: conversation %s user %s", conv["id"], user["id"])
        _alerts()
        return _reply_json(conv["id"], msg, user)

    args = final.args if final else {"reply": turn.text, "language": "en"}
    out = _finish_answer(user, conv, user_msg, text, redacted, args, col, record, mode=mode,
                         tokens=(tokens_in, tokens_out))
    # Cache help-only answers (no personal data, no cards, first message of a chat).
    if _router_on() and not history and not redacted and col.tools_used and set(col.tools_used) <= {"search_help"} \
            and not out["cards"]:
        cache.put(user["role"], text, {"args": {"reply": out["reply"], "language": out["language"],
                                                "follow_ups": out["suggestions"]}, "sources": out["sources"]})
    return out


def _finish_plan(user, conv, user_msg, text, redacted, page, plan, col, record, *, mode, note=None):
    results = [col.run(user, name, args) for name, args in plan.tools]
    args = router.render(plan, user, results, page)
    return _finish_answer(user, conv, user_msg, text, redacted, args, col, record, mode=mode, note=note)


def _fallback(user, conv, user_msg, text, redacted, page, col, record, reservation, code):
    """Gemini can't answer now: answer what the router can, or say what Joe can still do. Never a 503."""
    reservation.give_back()
    plan = router.route(user, text, fallback=True)
    lang = router.language_of(text)
    if plan:
        return _finish_plan(user, conv, user_msg, text, redacted, page, plan, col, record, mode="fallback",
                            note=code)
    args = router.basic_mode_reply(user, page, lang)
    return _finish_answer(user, conv, user_msg, text, redacted, args, col, record, mode="basic", note=code)


def _finish_answer(user, conv, user_msg, text, redacted, args, col, record, *, mode, note=None, tokens=(0, 0)):
    result = answer.build(user, args, allowed=col.allowed, user_text=text, tools_used=col.tools_used,
                          sources=col.sources, facts=col.facts, snapshots=col.snapshots, created_actions=col.actions)
    msg = conversations.finish(conv, user_msg, reply=result.reply, refs=result.refs, status="ok",
                               language=result.language,
                               extra={"language": result.language, "actions": result.actions,
                                      "suggestions": result.suggestions, "sources": result.sources,
                                      "redacted": redacted, "mode": mode})
    record("ok", code=None if mode == "gemini" else f"{mode}:{note}" if note else mode, language=result.language)
    if result.events:
        log.warning("Joe answer checks: %s (conversation %s)", ",".join(sorted(set(result.events))), conv["id"])
    log.info("Joe ok (%s): conversation %s user %s role %s tools %s tokens %s/%s %sms", mode, conv["id"], user["id"],
             user["role"], ",".join(col.tools_used), tokens[0], tokens[1], 0)
    _alerts()
    return {
        "messageId": msg["id"], "conversationId": conv["id"], "reply": result.reply, "status": "ok",
        "language": result.language, "cards": result.cards, "actions": result.actions,
        "suggestions": result.suggestions, "sources": result.sources, "redacted": redacted, "mode": mode,
        "createdAt": conversations._iso(msg["created_at"]),
    }


def _fail(user, conv, user_msg, reservation, record, code: str):
    reservation.give_back()  # Gemini's failure, not the user's: don't use up their limit
    control.record_failure()
    conversations.finish(conv, user_msg, reply=None, refs=None, status="error")
    record("error", code)
    log.warning("Joe Gemini error %s: conversation %s user %s", code, conv["id"], user["id"])
    _alerts()
    raise AssistantUnavailable(TROUBLE, code="gemini_" + code)


def _alerts() -> None:
    try:
        usage.check_alerts()
    except Exception as exc:  # noqa: BLE001 - alerts must never break a chat
        log.error("Joe alert check failed: %s", type(exc).__name__)


# ---------------------------------------------------------------- suggestions and feedback
STARTERS = {
    "customer": ["What food is available today?", "Recommend something under Rs. 500", "Track my latest order",
                 "Help me place an order", "How does J-Eats delivery work?", "Help me with a payment issue"],
    "courier": ["Show available jobs", "My live deliveries", "How much have I earned this week?",
                "How do payouts work?", "What do I do if a customer isn't there?"],
    "cafeteria": ["Summarise today's orders", "Show incoming orders", "Today's sales", "Which items are low on stock?",
                  "How do refunds work when I reject an order?"],
    "admin": ["How many orders were placed today?", "What needs attention?", "Most popular food this week",
              "Delivery stats this week", "How do approvals work?"],
}


def page_hint(user: dict, page: str | None, cart) -> dict:
    """GET /api/ai/hint: the widget's page-aware greeting and chips. No Gemini call."""
    g.joe_cart = context.clean_cart(cart)
    page = page if isinstance(page, str) and PAGE.match(page) else None
    return context.hint(user, page, "en")


def suggestions(user: dict) -> list[str]:
    out = list(STARTERS.get(user["role"], STARTERS["customer"]))
    if user["role"] == "customer":
        ph = ", ".join(["%s"] * len(order_flow.ACTIVE))
        row = query_one(f"SELECT id FROM orders WHERE customer_id = %s AND status IN ({ph}) "
                        "ORDER BY created_at DESC LIMIT 1", (user["id"], *order_flow.ACTIVE))
        if row:
            out = [f"Track order {row['id']}"] + [s for s in out if s != "Track my latest order"]
    return out[:6]


def feedback(user: dict, message_id: str, body) -> None:
    body = body if isinstance(body, dict) else {}
    rating = body.get("rating")
    if rating not in ("up", "down"):
        raise AssistantError("rating must be up or down.", code="invalid_rating")
    comment = body.get("comment")
    if comment is not None and not isinstance(comment, str):
        raise AssistantError("comment must be text.", code="invalid_comment")
    comment = redact.redact_text(CONTROL_CHARS.sub("", comment).strip()[:500])[0] if comment else None
    row = query_one(
        "SELECT m.id FROM ai_messages m JOIN ai_conversations c ON c.id = m.conversation_id "
        "WHERE m.id = %s AND m.role = 'model' AND c.user_id = %s", (str(message_id)[:40], user["id"]))
    if not row:
        raise AssistantNotFound("Message not found.")
    usage._exec(
        "INSERT INTO ai_feedback (message_id, user_id, rating, comment, created_at) VALUES (%s, %s, %s, %s, %s) "
        "ON DUPLICATE KEY UPDATE rating = VALUES(rating), comment = VALUES(comment), created_at = VALUES(created_at)",
        (row["id"], user["id"], rating, comment, utcnow()),
    )
