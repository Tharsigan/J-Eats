"""Per-process hub that tells live streams when tracking or chat changed.

One thread per API process reads, once a second (LIVE_HUB_POLL_SECONDS):

    SELECT order_id, seq FROM tracking_sessions WHERE ... recently changed
    SELECT order_id, MAX(id) FROM order_messages WHERE id > <last seen> GROUP BY order_id

and wakes the waiting streams. Changes made in this same process wake them at
once through `poke()` (called after commit). A stream then compares the hub's
in-memory numbers for its own orders and only touches the database for orders
that really changed. So 300 open tabs cost one small query a second per
process, not 300 queries, and no stream holds a database connection.
"""
from __future__ import annotations

import logging
import threading
import time

import pymysql
import pymysql.cursors

log = logging.getLogger("jeats.live_hub")


class Hub:
    def __init__(self):
        self.cond = threading.Condition()
        self.version = 0
        self.seq: dict[str, int] = {}        # order_id -> tracking seq
        self.msg: dict[str, int] = {}        # order_id -> latest message id
        self.max_msg = 0
        self._thread: threading.Thread | None = None
        self._cfg: dict | None = None
        self._stop = threading.Event()
        self._kick = threading.Event()

    # -------------------------------------------------------------- waking
    def poke(self) -> None:
        """Something changed in this process: re-read now (streams compare the fresh numbers)."""
        if self._thread and self._thread.is_alive():
            self._kick.set()
            return
        with self.cond:
            self.version += 1
            self.cond.notify_all()

    def wait(self, seen: int, timeout: float) -> int:
        with self.cond:
            if self.version == seen:
                self.cond.wait(timeout)
            return self.version

    # -------------------------------------------------------------- polling
    def ensure_started(self, app) -> None:
        if self._thread and self._thread.is_alive():
            return
        with self.cond:
            if self._thread and self._thread.is_alive():
                return
            c = app.config
            self._cfg = dict(host=c["DB_HOST"], port=c["DB_PORT"], user=c["DB_USER"], password=c["DB_PASSWORD"],
                             database=c["DB_NAME"], charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor,
                             autocommit=True, connect_timeout=5)
            self._every = float(c.get("LIVE_HUB_POLL_SECONDS", 1.0))
            self._thread = threading.Thread(target=self._run, name="jeats-live-hub", daemon=True)
            self._thread.start()

    def refresh(self, conn) -> bool:
        """One poll. True when anything changed."""
        changed = False
        with conn.cursor() as cur:
            # Summed per order: a reassigned order has an ended session and a new one.
            cur.execute("""SELECT order_id, SUM(seq) + COUNT(*) AS seq FROM tracking_sessions
                           WHERE status <> 'ended' OR ended_at > UTC_TIMESTAMP() - INTERVAL 10 MINUTE
                           GROUP BY order_id""")
            fresh = {r["order_id"]: int(r["seq"]) for r in cur.fetchall()}
            cur.execute("SELECT order_id, MAX(id) AS m FROM order_messages WHERE id > %s GROUP BY order_id", (self.max_msg,))
            msgs = {r["order_id"]: int(r["m"]) for r in cur.fetchall()}
        with self.cond:
            for k, v in fresh.items():
                if self.seq.get(k, -1) != v:
                    self.seq[k] = v
                    changed = True
            for k, v in msgs.items():
                if self.msg.get(k, 0) < v:
                    self.msg[k] = v
                    self.max_msg = max(self.max_msg, v)
                    changed = True
            if changed:
                self.version += 1
                self.cond.notify_all()
        return changed

    def _run(self) -> None:
        conn = None
        while not self._stop.is_set():
            try:
                if conn is None:
                    conn = pymysql.connect(**self._cfg)
                    with conn.cursor() as cur:
                        cur.execute("SELECT COALESCE(MAX(id), 0) AS m FROM order_messages")
                        self.max_msg = max(self.max_msg, int(cur.fetchone()["m"]))
                self.refresh(conn)
            except pymysql.err.ProgrammingError:
                pass  # tables not migrated yet
            except Exception:  # noqa: BLE001 - reconnect next time
                log.exception("Live hub poll failed")
                try:
                    conn and conn.close()
                except Exception:  # noqa: BLE001
                    pass
                conn = None
            self._kick.wait(self._every)
            self._kick.clear()


hub = Hub()


def poke() -> None:
    """After a commit in this process: wake this process's streams now."""
    hub.poke()
