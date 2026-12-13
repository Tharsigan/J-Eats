"""Background jobs for orders and stock (roadmap Phase 2, #11).

Every minute (BACKGROUND_POLL_SECONDS):

* auto-cancel   orders still `placed` after accept_timeout_minutes (20) are
                cancelled and refunded. Pre-orders get until their slot time.
                Cash delivery orders whose counter payment isn't verified by
                DIRECT_PAY_LEAD_MINUTES (30) before the slot are cancelled then:
                stock goes back, the payment is closed as expired, the wallet's
                rider-fee hold ends, customer and cafeteria are told. Each cancel
                re-reads the locked order, so a repeated pass changes nothing.
* reopen jobs   a rider who accepted a job but didn't collect it within
                job_abandon_minutes (15) of the food being ready (or of
                accepting, whichever is later) loses it; the job goes back to
                the other riders. Never while the kitchen is still preparing,
                nor while the rider's tracking shows them at the counter.
* offers        a delivery request offered to one rider (automatic assignment,
                dispatch.py) and not answered within dispatch_offer_seconds goes
                to the next nearest rider, or to the job board. Rider locations
                older than an hour are forgotten.
* no rider      a ready delivery order still without a rider after
                no_rider_alert_minutes (10): the canteen and admins hear once.
* retention     raw GPS points older than location_retention_days (7) are
                deleted; chat bodies older than chat_retention_days (30) wiped.
* reminders     preorder_reminder_minutes (30) before a pre-order's slot,
                the customer and the cafeteria get a reminder.
* opening stock items with a daily opening stock are reset to it once a day
                (campus time).
* extra jobs    jobs other packages add with register_job(), e.g. Joe's
                retention cleanup (app.py registers it, so this module never
                imports assistant/).

The timings live in platform_settings (admin settings). The jobs run:

* inside the Flask process: a background thread, only with `python app.py`
  (development; BACKGROUND_JOBS=true, default)
* or on their own:  python background.py          (keeps running; this is how
                                                    production runs it, see Procfile)
                    python background.py --once   (one pass, e.g. from cron)

A database lock (GET_LOCK) stops two processes running the same pass at once.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, time, timedelta, timezone

from common import local_now, log_event, notify, notify_vendor, rs, settings, utcnow
from db import get_db, query, query_one, transaction
from inventory import move_stock
import dispatch
import heartbeat
import settlement
from order_flow import DEFAULT_SLOT, SYSTEM, FlowError, change_status, due_at  # noqa: F401 (due_at is used by tests too)

log = logging.getLogger("jeats.jobs")
LOCK_NAME = "jeats_background_jobs"
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()
EXTRA_JOBS: dict = {}  # name -> fn(now) returning a list, added with register_job()


def register_job(name: str, fn) -> None:
    """Run fn(now) in every pass, under the same lock. Registering a name again replaces it."""
    EXTRA_JOBS[name] = fn


def _local_tz():
    return local_now().tzinfo


# ---------------------------------------------------------------- jobs
def cancel_unaccepted(now: datetime) -> list[str]:
    cfg = settings()
    limit = int(cfg["accept_timeout_minutes"])
    rows = query("SELECT * FROM orders WHERE status = 'placed' ORDER BY created_at")
    cancelled = []
    for row in rows:
        due = due_at(row)
        direct = (settlement.ready() and settlement.is_direct(row) and settlement.scheduled_at(row) is not None
                  and query_one("SELECT 1 FROM payments WHERE ref = %s AND provider = 'cafeteria'", (row["payment_ref"],)))
        pay_by = settlement.verify_by(row) if direct and settlement.awaiting_direct_pay(query_one, row) else None
        if direct and pay_by is None:
            # Paid at the counter: the kitchen has until the delivery slot, like a pre-order.
            due = settlement.scheduled_at(row)
        if pay_by is not None:
            # A cash delivery order waits for the counter payment, not for the kitchen.
            late = pay_by <= now
            reason = (f"The food wasn't paid and verified at the cafeteria counter "
                      f"{settlement.DIRECT_PAY_LEAD_MINUTES} minutes before the delivery time")
        elif due is None:
            late = row["created_at"] <= now - timedelta(minutes=limit)
            reason = f"Not accepted by the kitchen within {limit} minutes"
        else:
            late = due <= now
            reason = "Not accepted by the kitchen before its pickup time"
        if not late:
            continue
        with transaction() as tx:
            order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (row["id"],))
            if not order or order["status"] != "placed":
                continue  # the kitchen got to it first
            if pay_by is not None and not settlement.awaiting_direct_pay(tx.query_one, order):
                continue  # the cafeteria confirmed the payment meanwhile
            try:
                updated = change_status(tx, order, "cancelled", SYSTEM, reason=reason, note=f"Automatic: {reason}")
            except FlowError:
                continue
            notify(tx, user_id=order["customer_id"], title=f"Order {order['id']} cancelled",
                   body=f"{reason}. {settlement.customer_note(tx, order)} Sorry about that.", href="/customer/orders", type="order_cancelled")
            notify_vendor(tx, order["vendor_id"], f"Order {order['id']} cancelled automatically",
                          f"{reason}.", "/cafeteria/orders", type="kitchen_order_cancelled")
            log_event(tx, "warn", f"Order {order['id']} cancelled automatically: {reason}")
        cancelled.append(row["id"])
    return cancelled


def reopen_abandoned_jobs(now: datetime) -> list[str]:
    """Accepted jobs not collected job_abandon_minutes after the food could be collected (dispatch.py)."""
    limit = int(settings()["job_abandon_minutes"])
    rows = query(
        "SELECT id FROM courier_jobs WHERE status = 'accepted' AND accepted_at IS NOT NULL AND accepted_at <= %s",
        (now - timedelta(minutes=limit),),
    )
    reopened = []
    for row in rows:
        with transaction() as tx:
            # Order first, then the job: the lock order every cancel and rider action uses.
            peek = tx.query_one("SELECT order_id FROM courier_jobs WHERE id = %s", (row["id"],))
            order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (peek["order_id"],)) if peek else None
            job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s FOR UPDATE", (row["id"],))
            if not job or job["status"] != "accepted" or not order:
                continue
            deadline = dispatch.pickup_deadline(tx, order, job, limit)
            if not deadline or deadline > now:
                continue
            dispatch.release(tx, order, job, now, by_rider=False, minutes=limit)
        reopened.append(row["id"])
    return reopened


def no_rider_alerts(now: datetime) -> list[str]:
    cfg = settings()
    return dispatch.no_rider_alerts(transaction, now, int(cfg.get("no_rider_alert_minutes") or 10))


def tracking_retention(now: datetime) -> dict:
    """Delete raw GPS points after location_retention_days and wipe chat bodies after chat_retention_days.

    Also ends customer location shares that ran out. Small batches so a big backlog never holds long locks.
    """
    from common import has_column
    if not has_column("tracking_points", "session_id"):
        return {}
    cfg = settings()
    out = {"points": 0, "messages": 0}
    keep_pts = int(cfg.get("location_retention_days") or 7)
    keep_chat = int(cfg.get("chat_retention_days") or 30)
    with transaction() as tx:
        with tx.conn.cursor() as cur:
            out["points"] = cur.execute("DELETE FROM tracking_points WHERE received_at < %s LIMIT 5000",
                                        (now - timedelta(days=keep_pts),))
            out["messages"] = cur.execute("""UPDATE order_messages SET body = NULL, purged_at = %s
                                             WHERE purged_at IS NULL AND created_at < %s LIMIT 5000""",
                                          (now, now - timedelta(days=keep_chat)))
            cur.execute("""UPDATE tracking_sessions SET cust_lat = NULL, cust_lng = NULL, cust_accuracy_m = NULL,
                                  cust_received_at = NULL, cust_shared_until = NULL
                           WHERE cust_shared_until IS NOT NULL AND cust_shared_until < %s""", (now,))
    return out


def preorder_reminders(now: datetime) -> list[str]:
    lead = timedelta(minutes=int(settings()["preorder_reminder_minutes"]))
    rows = query(
        """SELECT * FROM orders WHERE pre_order = TRUE AND reminder_sent_at IS NULL
           AND status IN ('placed', 'accepted', 'preparing', 'ready')"""
    )
    reminded = []
    for row in rows:
        due = due_at(row)
        if not due or not (due - lead <= now < due):
            continue
        with transaction() as tx:
            order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (row["id"],))
            if not order or order["reminder_sent_at"]:
                continue
            slot = order["slot"] or DEFAULT_SLOT
            vendor = tx.query_one("SELECT name FROM vendors WHERE id = %s", (order["vendor_id"],))
            how = "pickup at " + vendor["name"] if order["fulfillment"] == "pickup" else "delivery"
            notify(tx, user_id=order["customer_id"], title=f"Pre-order {order['id']} at {slot}",
                   body=f"Your {how} is due at {slot}.", href=f"/customer/track?id={order['id']}", type="preorder_reminder")
            notify_vendor(tx, order["vendor_id"], f"Pre-order {order['id']} due at {slot}",
                          "Start preparing it now." if order["status"] in ("placed", "accepted") else "It's due soon.",
                          "/cafeteria/orders", type="kitchen_preorder_due")
            tx.execute("UPDATE orders SET reminder_sent_at = %s WHERE id = %s", (now, order["id"]))
        reminded.append(row["id"])
    return reminded


def apply_opening_stock(today) -> list[str]:
    rows = query(
        """SELECT id FROM menu_items WHERE daily_opening_stock IS NOT NULL
           AND (opening_stock_date IS NULL OR opening_stock_date < %s)""",
        (today,),
    )
    done = []
    for row in rows:
        with transaction() as tx:
            item = tx.query_one("SELECT * FROM menu_items WHERE id = %s FOR UPDATE", (row["id"],))
            if item["daily_opening_stock"] is None or (item["opening_stock_date"] and item["opening_stock_date"] >= today):
                continue
            change = int(item["daily_opening_stock"]) - int(item["stock"])
            move_stock(tx, item["id"], change, "opening", note=f"Daily opening stock {item['daily_opening_stock']}")
            tx.execute("UPDATE menu_items SET opening_stock_date = %s WHERE id = %s", (today, item["id"]))
        done.append(row["id"])
    if done:
        with transaction() as tx:
            log_event(tx, "info", f"Daily opening stock applied to {len(done)} item(s)")
    return done


# ---------------------------------------------------------------- runner
def run_once(now: datetime | None = None, today=None) -> dict:
    """One pass of every job. Needs an app context. Returns what each job did.

    Skips (returns {"skipped": True}) when another process holds the lock.
    """
    now = now or utcnow()
    today = today or now.replace(tzinfo=timezone.utc).astimezone(_local_tz()).date()
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("SELECT GET_LOCK(%s, 0) AS got", (LOCK_NAME,))
        if not cur.fetchone()["got"]:
            return {"skipped": True}
    try:
        out = {}
        for name, job in (("cancelled", lambda: cancel_unaccepted(now)),
                          ("reopened", lambda: reopen_abandoned_jobs(now)),
                          ("reminded", lambda: preorder_reminders(now)),
                          ("noRider", lambda: no_rider_alerts(now)),
                          ("offersExpired", lambda: dispatch.expire_offers(transaction, now)),
                          ("presenceCleaned", lambda: dispatch.clean_presence(transaction, now)),
                          ("trackingRetention", lambda: tracking_retention(now)),
                          ("openingStock", lambda: apply_opening_stock(today)),
                          *((n, (lambda f=f: f(now))) for n, f in list(EXTRA_JOBS.items()))):
            try:
                out[name] = job()
            except Exception:  # noqa: BLE001 - one failing job must not stop the others
                log.exception("Background job %s failed", name)
                out[name] = []
        return out
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT RELEASE_LOCK(%s)", (LOCK_NAME,))


def _run(app, stop: threading.Event | None = None) -> None:
    while not (stop and stop.is_set()):
        try:
            with app.app_context():
                result = run_once()
                if not result.get("skipped"):
                    heartbeat.beat("background")  # shown by GET /api/health/live
                if any(result.get(k) for k in ("cancelled", "reopened", "reminded", "openingStock")):
                    log.info("Background jobs: %s", {k: len(v) for k, v in result.items() if isinstance(v, list)})
        except Exception:  # noqa: BLE001 - the worker must survive a database hiccup
            log.exception("Background jobs: pass failed")
        (stop or threading.Event()).wait(app.config["BACKGROUND_POLL_SECONDS"])


def start_worker(app) -> None:
    global _worker
    with _worker_lock:
        if _worker and _worker.is_alive():
            return
        _worker = threading.Thread(target=_run, args=(app,), name="jeats-background-jobs", daemon=True)
        _worker.start()
    log.info("Background jobs started (every %ss)", app.config["BACKGROUND_POLL_SECONDS"])


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Run the J Eats order and stock background jobs.")
    parser.add_argument("--once", action="store_true", help="run one pass, then exit")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    from app import create_app
    from config import Config

    class CliConfig(Config):
        EMAIL_WORKER = False
        BACKGROUND_JOBS = False  # this process is the runner

    app = create_app(CliConfig)
    if args.once:
        with app.app_context():
            result = run_once()
        print({k: (len(v) if isinstance(v, list) else v) for k, v in result.items()})
        return 0
    _run(app)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
