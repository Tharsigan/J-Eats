"""Joe's limits, the one-request-at-a-time lease, and usage records.

Limits are counters in ai_usage_counters, claimed with one conditional UPDATE:

    UPDATE ai_usage_counters SET requests = requests + 1
    WHERE scope = %s AND window_start = %s AND requests < %s

One row changed = the request is counted; none = the limit is full. InnoDB's
row lock makes this exact across threads, Gunicorn workers and servers, unlike
a "count, then insert" check that two simultaneous requests can both pass.

The lease (ai_user_state.busy_until / busy_token) lets one Joe request run per
user at a time, in any tab or device. It expires on its own if a worker dies.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from flask import current_app

from common import local_now, notify, utcnow
from db import get_db, query, query_one, transaction

from .errors import AssistantBusy, AssistantLimited


def _exec(sql: str, params=()) -> int:
    """Run one write and commit at once. Returns the number of rows changed."""
    conn = get_db()
    with conn.cursor() as cur:
        n = cur.execute(sql, params)
    conn.commit()
    return n


def _limits_on() -> bool:
    return bool(current_app.config.get("RATE_LIMITS_ENABLED", True))


# ---------------------------------------------------------------- windows
def _ten_minute_window(now: datetime) -> datetime:
    return now.replace(minute=now.minute - now.minute % 10, second=0, microsecond=0)


def _local_day() -> tuple[datetime, int]:
    """(campus day as a naive DATETIME key, seconds until campus midnight)."""
    now = local_now()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    left = int((start + timedelta(days=1) - now).total_seconds()) + 1
    return start.replace(tzinfo=None), left


def _claim(scope: str, window: datetime, limit: int) -> bool:
    _exec(
        "INSERT IGNORE INTO ai_usage_counters (scope, window_start, requests, tokens, updated_at) VALUES (%s, %s, 0, 0, %s)",
        (scope, window, utcnow()),
    )
    return _exec(
        "UPDATE ai_usage_counters SET requests = requests + 1, updated_at = %s "
        "WHERE scope = %s AND window_start = %s AND requests < %s",
        (utcnow(), scope, window, limit),
    ) == 1


def _unclaim(scope: str, window: datetime) -> None:
    _exec(
        "UPDATE ai_usage_counters SET requests = GREATEST(requests - 1, 0) WHERE scope = %s AND window_start = %s",
        (scope, window),
    )


@dataclass
class Reservation:
    claimed: list[tuple[str, datetime]] = field(default_factory=list)

    def give_back(self) -> None:
        """Return the message to every counter (Gemini failed, not the user)."""
        for scope, window in self.claimed:
            _unclaim(scope, window)
        self.claimed.clear()


def reserve(user_id: str) -> Reservation:
    """Count one message against every limit, or raise AssistantLimited (nothing counted)."""
    res = Reservation()
    if not _limits_on():
        return res
    cfg = current_app.config
    now = utcnow()
    ten = _ten_minute_window(now)
    ten_left = int((ten + timedelta(minutes=10) - now).total_seconds()) + 1
    day, day_left = _local_day()
    platform_day_full = "Joe has reached today's limit for everyone. Please try again tomorrow."
    checks = [
        (f"user10m:{user_id}", ten, cfg["AI_USER_MESSAGES_PER_10MIN"], ten_left,
         "You're sending messages to Joe quickly. Please try again in {m} minute{s}."),
        (f"userday:{user_id}", day, cfg["AI_USER_MESSAGES_PER_DAY"], day_left,
         "You've reached today's limit for Joe. It resets at midnight."),
        ("platform", day, cfg["AI_DAILY_MESSAGE_CAP"], day_left, platform_day_full),
    ]
    tokens = query_one("SELECT tokens FROM ai_usage_counters WHERE scope = 'platform' AND window_start = %s", (day,))
    if tokens and int(tokens["tokens"]) >= cfg["AI_DAILY_TOKEN_CAP"]:
        raise AssistantLimited(platform_day_full, code="platform_cap", retry_after=day_left)
    for scope, window, limit, left, message in checks:
        if not _claim(scope, window, int(limit)):
            res.give_back()
            minutes = max(1, (left + 59) // 60)
            raise AssistantLimited(message.format(m=minutes, s="" if minutes == 1 else "s"),
                                   code="platform_cap" if scope == "platform" else "user_limit", retry_after=left)
        res.claimed.append((scope, window))
    return res


def add_tokens(n: int) -> None:
    if n <= 0:
        return
    day, _ = _local_day()
    _exec(
        "INSERT INTO ai_usage_counters (scope, window_start, requests, tokens, updated_at) VALUES ('platform', %s, 0, %s, %s) "
        "ON DUPLICATE KEY UPDATE tokens = tokens + VALUES(tokens), updated_at = VALUES(updated_at)",
        (day, int(n), utcnow()),
    )


def today_usage() -> dict:
    day, _ = _local_day()
    row = query_one("SELECT requests, tokens FROM ai_usage_counters WHERE scope = 'platform' AND window_start = %s", (day,))
    cfg = current_app.config
    return {
        "messages": int(row["requests"]) if row else 0,
        "tokens": int(row["tokens"]) if row else 0,
        "messageCap": cfg["AI_DAILY_MESSAGE_CAP"],
        "tokenCap": cfg["AI_DAILY_TOKEN_CAP"],
    }


# ---------------------------------------------------------------- lease
def acquire_lease(user_id: str) -> str:
    """Take the user's lease for one Joe request, or raise AssistantBusy."""
    token = secrets.token_hex(8)
    now = utcnow()
    # A request may make several Gemini calls within AI_TIMEOUT_SECONDS overall, and the
    # last call can itself take up to AI_TIMEOUT_SECONDS: so twice that, plus a margin.
    until = now + timedelta(seconds=2 * float(current_app.config["AI_TIMEOUT_SECONDS"]) + 5)
    _exec("INSERT IGNORE INTO ai_user_state (user_id) VALUES (%s)", (user_id,))
    got = _exec(
        "UPDATE ai_user_state SET busy_until = %s, busy_token = %s "
        "WHERE user_id = %s AND (busy_until IS NULL OR busy_until < %s)",
        (until, token, user_id, now),
    )
    if got != 1:
        raise AssistantBusy("Joe is still answering in another window. Please wait a moment.")
    return token


def release_lease(user_id: str, token: str) -> None:
    _exec("UPDATE ai_user_state SET busy_until = NULL, busy_token = NULL WHERE user_id = %s AND busy_token = %s",
          (user_id, token))


# ---------------------------------------------------------------- records
def record_request(*, user: dict, conversation_id: str | None, status: str, error_code: str | None = None,
                   input_tokens: int = 0, output_tokens: int = 0, tools: list[str] | None = None,
                   latency_ms: int = 0, language: str | None = None) -> None:
    """One ai_requests row: counts and timings only, never message text."""
    tools = tools or []
    _exec(
        """INSERT INTO ai_requests (user_id, role, conversation_id, model, status, error_code, input_tokens,
                                    output_tokens, tool_calls, tools_used, latency_ms, language, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (user["id"], user["role"], conversation_id, current_app.config["GEMINI_MODEL"], status, error_code,
         int(input_tokens), int(output_tokens), len(tools), ",".join(tools)[:255] or None, int(latency_ms),
         language, utcnow()),
    )


def _first_time(marker: str, window: datetime) -> bool:
    """True once per (marker, window): used so each alert is sent once."""
    return _exec(
        "INSERT IGNORE INTO ai_usage_counters (scope, window_start, requests, tokens, updated_at) VALUES (%s, %s, 1, 0, %s)",
        (marker, window, utcnow()),
    ) == 1


def check_alerts() -> None:
    """Tell admins (in-app, and email if they chose it) when caps fill up or Gemini keeps failing."""
    use = today_usage()
    day, _ = _local_day()
    alerts = []
    for pct in (100, 80):
        if (use["messages"] >= use["messageCap"] * pct / 100 or use["tokens"] >= use["tokenCap"] * pct / 100):
            if _first_time(f"alert:cap{pct}", day):
                alerts.append((f"Joe has used {pct}% of today's limit",
                               f"{use['messages']} of {use['messageCap']} messages, {use['tokens']:,} of "
                               f"{use['tokenCap']:,} tokens."))
            break
    recent = query("SELECT status FROM ai_requests ORDER BY id DESC LIMIT 50")
    if len(recent) >= 20:
        failed = sum(1 for r in recent if r["status"] == "error")
        if failed / len(recent) > 0.2:
            hour = utcnow().replace(minute=0, second=0)
            if _first_time("alert:errors", hour):
                alerts.append(("Joe is failing often", f"{failed} of the last {len(recent)} Joe requests failed. "
                               "Check the Gemini key, quota and the API log."))
    if alerts:
        with transaction() as tx:
            for title, body in alerts:
                notify(tx, role="admin", title=title, body=body, href="/admin/analytics", type="assistant_alert")


def cleanup_counters(now: datetime | None = None) -> int:
    now = (now or utcnow()).replace(tzinfo=None)
    return _exec("DELETE FROM ai_usage_counters WHERE window_start < %s LIMIT 5000", (now - timedelta(days=2),))
