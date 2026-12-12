"""Taking a job away from a rider before pickup, and the no-rider alert.

Used by the rider's own "Release this job" button (routes/courier.py) and by the
background worker (background.py) when a rider doesn't collect in time. Moves no
money: before pickup the rider has not been paid and the customer's cash fee is
not due. Live tracking for that rider ends at once and the chat shows a neutral
"Your rider changed" line; the next rider starts a fresh conversation.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from common import has_column, log_event, notify, notify_vendor, rs


def release(tx, order: dict | None, job: dict, now: datetime, *, by_rider: bool, minutes: int | None = None) -> None:
    """Put an accepted (not picked) job back on the board. Caller holds the order and job locks."""
    rider_id = job["courier_id"]
    tx.execute("UPDATE courier_jobs SET status = 'open', courier_id = NULL, accepted_at = NULL WHERE id = %s", (job["id"],))
    # The rider who let it go is not offered the same job again.
    tx.execute("INSERT IGNORE INTO job_declines (job_id, courier_id) VALUES (%s, %s)", (job["id"], rider_id))
    if rider_id:
        tx.execute("INSERT INTO job_offers (job_id, courier_id, response, created_at) VALUES (%s, %s, 'released', %s)",
                   (job["id"], rider_id, now))
    if order:
        tx.execute("UPDATE orders SET courier_id = NULL WHERE id = %s", (order["id"],))
        notify(tx, user_id=order["customer_id"], title=f"Finding a new rider · {order['id']}",
               body=("Your rider had to drop this delivery, so it's been offered to other riders." if by_rider else
                     "Your rider couldn't collect the order, so it's been offered to other riders."),
               href=f"/customer/track?id={order['id']}", type="finding_rider")
        if has_column("tracking_sessions", "seq"):
            import chat
            import tracking
            tracking.end_for_order(tx, order["id"], "job_lost")
            if tx.query_one("SELECT 1 FROM order_messages WHERE order_id = %s LIMIT 1", (order["id"],)):
                chat.system_line(tx, order["id"], "Your rider changed. A new rider will pick up from here.")
        if has_column("courier_jobs", "no_rider_alerted_at"):
            tx.execute("UPDATE courier_jobs SET no_rider_alerted_at = NULL WHERE id = %s", (job["id"],))
    if rider_id and not by_rider:
        notify(tx, user_id=rider_id, title=f"Job released · {job['order_id']}",
               body=f"You didn't collect it within {minutes} minutes, so it went back to other riders.",
               href="/courier/jobs", type="job_released")
    notify(tx, role="courier", title="Delivery job available again",
           body=f"{job['pickup_from']} → {job['drop_to']} · earn {rs(job['payout'])}", href="/courier/jobs", type="job_available")
    log_event(tx, "warn" if not by_rider else "info",
              f"Job {job['id']} ({job['order_id']}) " + ("released by the rider" if by_rider else
                                                         f"reopened: not collected within {minutes} minutes"))


def ready_at(tx, order_id: str) -> datetime | None:
    row = tx.query_one("SELECT MAX(at) AS at FROM order_status_history WHERE order_id = %s AND status = 'ready'", (order_id,))
    return row["at"] if row else None


def pickup_deadline(tx, order: dict, job: dict, minutes: int) -> datetime | None:
    """When an accepted job is taken back: `minutes` after the food could be collected.

    The clock starts at the later of "accepted" and "ready". While the kitchen is still
    preparing (early dispatch) there is no deadline: the rider is waiting for the food.
    A rider standing at the counter (tracking says at_pickup) is never released.
    """
    if not job.get("accepted_at") or order["status"] != "ready":
        return None
    if has_column("tracking_sessions", "stage") and tx.query_one(
            "SELECT 1 FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' AND stage = 'at_pickup'", (order["id"],)):
        return None
    start = max(job["accepted_at"], ready_at(tx, order["id"]) or job["accepted_at"])
    return start + timedelta(minutes=minutes)


def no_rider_alerts(tx_factory, now: datetime, minutes: int) -> list[str]:
    """Ready delivery orders still without a rider after `minutes`: tell the canteen and the admins once."""
    from db import query
    if not has_column("courier_jobs", "no_rider_alerted_at"):
        return []
    rows = query("""SELECT j.id FROM courier_jobs j JOIN orders o ON o.id = j.order_id
                    WHERE j.status = 'open' AND j.no_rider_alerted_at IS NULL AND o.status = 'ready'""")
    out = []
    for r in rows:
        with tx_factory() as tx:
            job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s FOR UPDATE", (r["id"],))
            if not job or job["status"] != "open" or job["no_rider_alerted_at"]:
                continue
            order = tx.query_one("SELECT * FROM orders WHERE id = %s", (job["order_id"],))
            ready = ready_at(tx, order["id"])
            if order["status"] != "ready" or not ready or ready > now - timedelta(minutes=minutes):
                continue
            tx.execute("UPDATE courier_jobs SET no_rider_alerted_at = %s WHERE id = %s", (now, job["id"]))
            notify_vendor(tx, order["vendor_id"], f"No rider yet · {order['id']}",
                          f"Nobody has taken this delivery for {minutes} minutes. J Eats has been told.",
                          "/cafeteria/orders", type="kitchen_no_rider")
            notify(tx, role="admin", title=f"No rider for {order['id']}",
                   body=f"{job['pickup_from']} → {job['drop_to']} has been ready for {minutes}+ minutes without a rider.",
                   href="/admin", type="no_rider_alert")
            out.append(job["id"])
    return out
