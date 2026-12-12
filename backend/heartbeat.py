"""Heartbeats of the background workers, and the report GET /api/health/live shows.

Under gunicorn (production) the API never starts the worker threads that
`python app.py` starts, so the order jobs (`background.py`) and the email
sender (`mailer.py`) must run as their own processes. Each one calls
`beat(name)` after every pass; `report()` says how long ago each last ran.

    beat("background")     # inside an app context, after a pass
    report()               # {"background": {...}, "mailer": {...}}
"""
from __future__ import annotations

import logging
import os
import socket

import pymysql
from flask import current_app

from common import utcnow
from db import execute, query

log = logging.getLogger("jeats.heartbeat")
WORKERS = ("background", "mailer")
_warned = False


def beat(name: str) -> None:
    """Record that worker `name` finished a pass. Never raises (a worker must keep running)."""
    global _warned
    try:
        execute(
            """INSERT INTO worker_heartbeats (name, last_pass_at, pass_count, host, pid)
               VALUES (%s, %s, 1, %s, %s)
               ON DUPLICATE KEY UPDATE last_pass_at = VALUES(last_pass_at), pass_count = pass_count + 1,
                                       host = VALUES(host), pid = VALUES(pid)""",
            (name, utcnow(), socket.gethostname()[:120], os.getpid()),
        )
    except pymysql.err.ProgrammingError:  # table missing: migration 020 not applied yet
        if not _warned:
            _warned = True
            log.warning("worker_heartbeats table is missing; run `python migrate.py` (migration 020).")
    except Exception:  # noqa: BLE001 - a heartbeat must never stop a worker
        log.exception("Could not record the %s heartbeat", name)


def report() -> dict:
    """{name: {"lastPassAt", "ageSeconds", "ok"}} for every known worker. Needs an app context."""
    stale = int(current_app.config.get("WORKER_STALE_SECONDS", 300))
    try:
        rows = {r["name"]: r for r in query("SELECT name, last_pass_at FROM worker_heartbeats")}
    except pymysql.err.ProgrammingError:
        rows = {}
    now = utcnow()
    out = {}
    for name in WORKERS:
        row = rows.get(name)
        if not row:
            out[name] = {"lastPassAt": None, "ageSeconds": None, "ok": False}
            continue
        age = max(0, int((now - row["last_pass_at"]).total_seconds()))
        out[name] = {"lastPassAt": row["last_pass_at"].isoformat() + "Z", "ageSeconds": age, "ok": age <= stale}
    return out
