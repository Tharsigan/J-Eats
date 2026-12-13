"""The Gemini call meter: Joe's free-tier guard.

Joe 1 counts *messages* (usage.reserve). One message can make several Gemini
calls (a tool turn, then the answer), and the free tier limits *calls*: a few
requests per minute and a daily cap per project that resets at midnight
Pacific time. This module meters each call before it is made:

    gemini:min   one row per UTC minute    limit AI_GEMINI_RPM
    gemini:day   one row per Pacific day   limit AI_GEMINI_RPD

claimed with the same conditional UPDATE as usage.py, so the count is exact
across threads, workers and servers. When Google answers 429 anyway, the
platform cools down for AI_GEMINI_COOLDOWN_SECONDS (a counter row holds the
time, so every worker sees it). A refused call is not an error for the user:
service.py answers with the deterministic router instead.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from common import utcnow
from db import query_one

from . import settings
from .usage import _claim, _exec, _limits_on

PACIFIC = ZoneInfo("America/Los_Angeles")


class QuotaExhausted(Exception):
    def __init__(self, reason: str, retry_after: int):
        super().__init__(reason)
        self.reason = reason
        self.retry_after = retry_after


def _minute(now: datetime) -> datetime:
    return now.replace(second=0, microsecond=0, tzinfo=None)


def _pacific_day(now: datetime) -> tuple[datetime, int]:
    aware = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now
    local = aware.astimezone(PACIFIC)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    left = int((start + timedelta(days=1) - local).total_seconds()) + 1
    return start.replace(tzinfo=None), left


def cooling_down(now: datetime | None = None) -> int:
    """Seconds left of a 429 cooldown, 0 when none."""
    row = query_one("SELECT updated_at FROM ai_usage_counters WHERE scope = 'gemini:cool' "
                    "AND window_start = '2000-01-01 00:00:00'")
    if not row or not row["updated_at"]:
        return 0
    now = (now or utcnow()).replace(tzinfo=None)
    left = int((row["updated_at"] - now).total_seconds())
    return max(0, left)


def start_cooldown(seconds: int | None = None) -> None:
    until = utcnow().replace(tzinfo=None) + timedelta(seconds=seconds or settings.get("AI_GEMINI_COOLDOWN_SECONDS"))
    _exec("INSERT INTO ai_usage_counters (scope, window_start, requests, tokens, updated_at) "
          "VALUES ('gemini:cool', '2000-01-01 00:00:00', 0, 0, %s) "
          "ON DUPLICATE KEY UPDATE updated_at = VALUES(updated_at)", (until,))


def clear_cooldown() -> None:
    _exec("DELETE FROM ai_usage_counters WHERE scope = 'gemini:cool'")


def claim_call() -> None:
    """Count one Gemini call, or raise QuotaExhausted (nothing counted)."""
    if not _limits_on():
        return
    left = cooling_down()
    if left:
        raise QuotaExhausted("cooldown", left)
    now = utcnow()
    minute = _minute(now)
    if not _claim("gemini:min", minute, int(settings.get("AI_GEMINI_RPM"))):
        raise QuotaExhausted("per_minute", 60 - now.second)
    day, day_left = _pacific_day(now)
    if not _claim("gemini:day", day, int(settings.get("AI_GEMINI_RPD"))):
        _exec("UPDATE ai_usage_counters SET requests = GREATEST(requests - 1, 0) "
              "WHERE scope = 'gemini:min' AND window_start = %s", (minute,))
        raise QuotaExhausted("per_day", day_left)


def today() -> dict:
    """Gemini calls this Pacific day and this minute, for the admin usage card."""
    now = utcnow()
    day, _ = _pacific_day(now)
    d = query_one("SELECT requests FROM ai_usage_counters WHERE scope = 'gemini:day' AND window_start = %s", (day,))
    m = query_one("SELECT requests FROM ai_usage_counters WHERE scope = 'gemini:min' AND window_start = %s",
                  (_minute(now),))
    return {"callsToday": int(d["requests"]) if d else 0, "callsThisMinute": int(m["requests"]) if m else 0,
            "callsPerDayLimit": int(settings.get("AI_GEMINI_RPD")),
            "callsPerMinuteLimit": int(settings.get("AI_GEMINI_RPM")), "coolingDownSeconds": cooling_down()}
