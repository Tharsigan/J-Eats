"""The one place an order's status changes.

`TRANSITIONS` lists every allowed change and who may make it. `change_status`
checks that list, then updates the order, its payment status and its courier
job together, moves stock back on a cancel, refunds a paid order, pays the
rider on delivery, and writes `order_status_history` with who did it.

Routes keep their own notifications and log lines; this module only does
what has to stay consistent in the database.

Actors are dicts with id, role and name. `SYSTEM` is the background jobs.
"""
import random
import secrets

from common import add_ledger, new_id, notify, rs, settings, utcnow, wallet_txn
from inventory import move_stock

SYSTEM = {"id": None, "role": "system", "name": "J Eats"}

STATUSES = ("placed", "accepted", "preparing", "ready", "out_for_delivery", "delivered", "cancelled")
ACTIVE = ("placed", "accepted", "preparing", "ready", "out_for_delivery")

# from status -> {to status: roles allowed to make that change}
TRANSITIONS: dict[str, dict[str, frozenset[str]]] = {
    "placed": {
        "accepted": frozenset({"cafeteria", "admin"}),
        "cancelled": frozenset({"customer", "cafeteria", "admin", "system"}),
    },
    "accepted": {
        "preparing": frozenset({"cafeteria", "admin"}),
        "cancelled": frozenset({"customer", "cafeteria", "admin", "system"}),
    },
    "preparing": {
        "ready": frozenset({"cafeteria", "admin"}),
        "cancelled": frozenset({"cafeteria", "admin"}),
    },
    "ready": {
        "out_for_delivery": frozenset({"courier", "admin"}),  # delivery orders, once a rider has it
        "delivered": frozenset({"cafeteria", "admin"}),       # pickup orders: collected at the counter
        "cancelled": frozenset({"cafeteria", "admin"}),
    },
    "out_for_delivery": {
        "delivered": frozenset({"courier", "admin"}),
        "cancelled": frozenset({"admin"}),
    },
}


class FlowError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def allowed(order: dict, target: str, role: str) -> bool:
    """True when `role` may move `order` to `target` right now."""
    roles = TRANSITIONS.get(order["status"], {}).get(target)
    if not roles or role not in roles:
        return False
    if target == "out_for_delivery" and order["fulfillment"] != "delivery":
        return False
    if order["status"] == "ready" and target == "delivered" and order["fulfillment"] != "pickup":
        return False
    return True


def next_steps(order: dict, role: str) -> list[str]:
    return [t for t in TRANSITIONS.get(order["status"], {}) if allowed(order, t, role)]


def new_handover_code() -> str:
    return f"{secrets.randbelow(10_000):04d}"


def change_status(tx, order: dict, target: str, actor: dict, *, note: str | None = None,
                  reason: str | None = None, denied: str | None = None) -> dict:
    """Move a locked order row to `target`. Returns the updated order row.

    `reason` is the cancel reason. `denied` is the message for a change that
    isn't allowed (409). The caller must hold `SELECT ... FOR UPDATE` on the order.
    """
    if target not in STATUSES:
        raise FlowError(400, "Unknown order status.")
    if not allowed(order, target, actor["role"]):
        raise FlowError(409, denied or f"An order that is {order['status'].replace('_', ' ')} can't move to "
                                       f"{target.replace('_', ' ')}.")
    job = tx.query_one("SELECT * FROM courier_jobs WHERE order_id = %s FOR UPDATE", (order["id"],))
    if target == "out_for_delivery" and not (job and job["courier_id"] and job["status"] in ("accepted", "picked")):
        raise FlowError(409, "A rider has to accept this delivery before it can go out.")

    now = utcnow()
    payment_status = order["payment_status"]
    cancel_reason = order["cancel_reason"]

    if target == "cancelled":
        cancel_reason = (reason or "Cancelled")[:255]
        payment_status = _release(tx, order, actor)
        if job and job["status"] != "delivered":
            tx.execute("UPDATE courier_jobs SET status = 'cancelled' WHERE id = %s", (job["id"],))
    elif target == "ready" and order["fulfillment"] == "delivery" and not job:
        _open_job(tx, order, now)
    elif target == "out_for_delivery":
        tx.execute("UPDATE courier_jobs SET status = 'picked', picked_at = %s WHERE id = %s", (now, job["id"]))
    elif target == "delivered":
        if order["payment_method"] == "cash":
            payment_status = "paid"
        if job and job["status"] != "delivered":
            _finish_job(tx, order, job, now)

    tx.execute(
        "UPDATE orders SET status = %s, payment_status = %s, cancel_reason = %s WHERE id = %s",
        (target, payment_status, cancel_reason, order["id"]),
    )
    tx.execute(
        """INSERT INTO order_status_history (order_id, status, note, actor_id, actor_role, at)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (order["id"], target, (note or None) and note[:255], actor["id"], actor["role"], now),
    )
    return tx.query_one("SELECT * FROM orders WHERE id = %s", (order["id"],))


def _release(tx, order: dict, actor: dict) -> str:
    """Put stock back and refund a paid order. Returns the new payment status."""
    qty: dict[str, int] = {}
    for line in tx.query("SELECT item_id, qty FROM order_lines WHERE order_id = %s ORDER BY id", (order["id"],)):
        qty[line["item_id"]] = qty.get(line["item_id"], 0) + line["qty"]
    for item_id, n in qty.items():
        move_stock(tx, item_id, n, "cancel", order_id=order["id"], actor_id=actor["id"])
    if order["payment_status"] != "paid":
        return order["payment_status"]
    if order["payment_method"] == "wallet":
        wallet_txn(tx, order["customer_id"], label=f"Refund · {order['id']}", amount=order["total"],
                   type="credit", kind="refund", ref=order["id"])
    customer = tx.query_one("SELECT name FROM users WHERE id = %s", (order["customer_id"],))
    add_ledger(tx, ref=order["id"], party=customer["name"] if customer else "Customer", amount=order["total"], type="refund")
    return "refunded"


def _open_job(tx, order: dict, now) -> None:
    cfg = settings(tx)
    vendor = tx.query_one("SELECT name FROM vendors WHERE id = %s", (order["vendor_id"],))
    items = tx.query_one("SELECT COALESCE(SUM(qty), 0) AS n FROM order_lines WHERE order_id = %s", (order["id"],))["n"]
    drop = order["destination"] or "Campus pickup zone"
    tx.execute(
        """INSERT INTO courier_jobs (id, order_id, pickup_from, drop_to, payout, distance_m, items, status, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, 'open', %s)""",
        (new_id("job"), order["id"], vendor["name"], drop, cfg["rider_payout"], random.randint(350, 1049), int(items), now),
    )
    notify(tx, role="courier", title="New delivery job",
           body=f"{vendor['name']} → {drop} · earn {rs(cfg['rider_payout'])}", href="/courier/jobs")


def _finish_job(tx, order: dict, job: dict, now) -> None:
    if not job["courier_id"]:
        # Delivered without a rider (an admin override): nothing to pay.
        tx.execute("UPDATE courier_jobs SET status = 'cancelled' WHERE id = %s", (job["id"],))
        return
    tx.execute("UPDATE courier_jobs SET status = 'delivered', completed_at = %s WHERE id = %s", (now, job["id"]))
    payout = float(job["payout"])
    rider = tx.query_one("SELECT name FROM users WHERE id = %s", (job["courier_id"],))
    wallet_txn(tx, job["courier_id"], label=f"Delivery payout · {order['id']}", amount=payout, type="credit",
               kind="earning", ref=order["id"])
    add_ledger(tx, ref=order["id"], party=rider["name"] if rider else "Rider", amount=payout, type="payout")
    notify(tx, user_id=job["courier_id"], title="Payout credited", body=f"{rs(payout)} for {order['id']}.",
           href="/courier/earnings")
