"""Deletes old Joe data. Runs in background.py's pass (registered by app.py),
which holds a MariaDB GET_LOCK, so with several workers or servers only one
process runs it at a time. Deletes in batches so no long lock blocks chats.
Safe to run again at any time.

* conversations (with their messages and feedback) AI_RETENTION_DAYS after
  their last message
* ai_requests metrics (no message text) after AI_METRICS_RETENTION_DAYS
* usage counter rows after 2 days
"""
from __future__ import annotations

from datetime import datetime, timedelta

from flask import current_app

from db import get_db

from . import usage

BATCH = 500
MAX_BATCHES = 40  # at most 20,000 rows per table per pass; the next pass carries on


def _delete_batches(sql: str, params) -> int:
    conn = get_db()
    total = 0
    for _ in range(MAX_BATCHES):
        with conn.cursor() as cur:
            n = cur.execute(sql + f" LIMIT {BATCH}", params)
        conn.commit()
        total += n
        if n < BATCH:
            break
    return total


def cleanup(now: datetime) -> list[str]:
    cfg = current_app.config
    now = now.replace(tzinfo=None)
    done = []
    n = _delete_batches("DELETE FROM ai_conversations WHERE last_message_at < %s",
                        (now - timedelta(days=int(cfg["AI_RETENTION_DAYS"])),))
    if n:
        done.append(f"conversations:{n}")
    n = _delete_batches("DELETE FROM ai_requests WHERE created_at < %s",
                        (now - timedelta(days=int(cfg["AI_METRICS_RETENTION_DAYS"])),))
    if n:
        done.append(f"requests:{n}")
    try:  # Joe 2.0 actions: kept as an audit trail as long as the usage metrics
        n = _delete_batches("DELETE FROM ai_actions WHERE created_at < %s",
                            (now - timedelta(days=int(cfg["AI_METRICS_RETENTION_DAYS"])),))
        if n:
            done.append(f"actions:{n}")
    except Exception:  # noqa: BLE001 - migration 032 not applied yet
        pass
    n = usage.cleanup_counters(now)
    if n:
        done.append(f"counters:{n}")
    return done
