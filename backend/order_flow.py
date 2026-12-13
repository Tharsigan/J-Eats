"""The one place an order's status changes.

`TRANSITIONS` lists every allowed change and who may make it. `change_status`
checks that list, then updates the order, its payment status and its courier
job together, moves stock back on a cancel, refunds a paid order, pays the
rider on delivery, credits the cafeteria (less commission) on delivery, and
writes `order_status_history` with who did it. Money goes through finance.py,
so every step lands in the ledger.

Routes keep their own notifications and log lines; this module only does
what has to stay consistent in the database.

Actors are dicts with id, role and name. `SYSTEM` is the background jobs.
"""
import secrets
from datetime import datetime, time, timedelta, timezone

import finance
import rider_fee
import notifier
import settlement
from common import has_column, local_now, new_id, notify, rs, settings, utcnow
from config import PREP_LEAD_MINUTES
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


DEFAULT_SLOT = "12:00"  # a pre-order saved without a slot is treated as due at noon
# PREP_LEAD_MINUTES (config.py): a scheduled order can go into the kitchen this long before its slot.
KITCHEN_STEPS = ("accepted", "preparing", "ready", "out_for_delivery", "delivered")  # behind the payment gate


def due_at(order: dict) -> datetime | None:
    """A pre-order's slot as naive UTC (scheduled_for + slot, campus time). None for a normal order."""
    if not order["pre_order"]:
        return None
    tz = local_now().tzinfo
    day = order["scheduled_for"] or order["created_at"].replace(tzinfo=timezone.utc).astimezone(tz).date()
    hh, mm = (int(x) for x in (order["slot"] or DEFAULT_SLOT).split(":"))
    local = datetime.combine(day, time(hh, mm), tzinfo=tz)
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def prep_from(order: dict) -> datetime | None:
    """Earliest time (naive UTC) the kitchen may start a pre-order or a cash delivery order (whose slot
    is booked like a pre-order's). None for a normal order."""
    direct = settlement.is_direct(order) and order.get("money_model") == "v2"
    due = due_at(order) or (settlement.scheduled_at(order) if direct else None)
    return due - timedelta(minutes=PREP_LEAD_MINUTES) if due else None


def campus_time_label(at_utc: datetime) -> str:
    """A naive UTC time as campus time, e.g. '11:00 AM on 10 Dec'."""
    local = at_utc.replace(tzinfo=timezone.utc).astimezone(local_now().tzinfo)
    return f"{local.strftime('%I:%M %p').lstrip('0')} on {local.day} {local.strftime('%b')}"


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


DEFAULT_FAULT = {"customer": "customer", "cafeteria": "cafeteria", "system": "system"}


def change_status(tx, order: dict, target: str, actor: dict, *, note: str | None = None,
                  reason: str | None = None, denied: str | None = None, fault: str | None = None) -> dict:
    """Move a locked order row to `target`. Returns the updated order row.

    `reason` is the cancel reason. `denied` is the message for a change that
    isn't allowed (409). The caller must hold `SELECT ... FOR UPDATE` on the order.
    `fault` (cancels) is who caused it: customer, cafeteria or system; it decides who pays a
    rider who had already accepted the job (settlement.py). The food is always refunded in full. Customers, cafeterias and the
    system default to themselves; an admin must say.
    """
    if target not in STATUSES:
        raise FlowError(400, "Unknown order status.")
    if not allowed(order, target, actor["role"]):
        raise FlowError(409, denied or f"An order that is {order['status'].replace('_', ' ')} can't move to "
                                       f"{target.replace('_', ' ')}.")
    if (target == "accepted" and order["payment_method"] == "card" and order["payment_status"] == "pending"):
        raise FlowError(409, "This order is waiting for its card payment. It can be accepted once it is paid.")
    if target in KITCHEN_STEPS and settlement.ready():
        # Payment gate (every role, every step): cash delivery food is paid and verified at the counter first.
        blocked = settlement.food_payment_block(tx.query_one, order)
        if blocked:
            raise FlowError(409, blocked)
    if target == "cancelled":
        fault = fault or DEFAULT_FAULT.get(actor["role"])
        if fault not in settlement.FAULTS:
            raise FlowError(400, "Say who caused the cancellation: customer (full food refund, the rider is paid from "
                                 "the customer's wallet), cafeteria (full food refund, the cafeteria pays the rider) or "
                                 "system (full food refund, nobody pays the rider).")
    if target == "preparing" and actor["role"] != "admin":
        start = prep_from(order)
        if start and utcnow() < start:
            raise FlowError(409, f"This is a pre-order for {order['slot'] or DEFAULT_SLOT}. "
                                 f"You can start preparing it from {campus_time_label(start)}.")
    job = tx.query_one("SELECT * FROM courier_jobs WHERE order_id = %s FOR UPDATE", (order["id"],))
    if target == "out_for_delivery" and not (job and job["courier_id"] and job["status"] in ("accepted", "picked")):
        raise FlowError(409, "A rider has to accept this delivery before it can go out.")

    now = utcnow()
    payment_status = order["payment_status"]
    cancel_reason = order["cancel_reason"]

    if target == "cancelled":
        cancel_reason = (reason or "Cancelled")[:255]
        payment_status = _release(tx, order, actor, job, fault)
        if settlement.ready():
            settlement.close_direct_payment(tx, order, actor)
        if job and job["status"] != "delivered":
            tx.execute("UPDATE courier_jobs SET status = 'cancelled' WHERE id = %s", (job["id"],))
            if job["courier_id"] and job["status"] in ("accepted", "picked"):
                # The rider who took the job hears about it straight away.
                notify(tx, user_id=job["courier_id"], title=f"Delivery cancelled · {order['id']}",
                       body=f"{order['id']} was cancelled: {cancel_reason}. You don't need to collect or deliver it.",
                       href="/courier/jobs", type="job_cancelled")
    elif target in ("preparing", "ready") and order["fulfillment"] == "delivery" and not job:
        # Early dispatch: riders see the job while the food is being prepared (job_open_status
        # 'preparing', the default) so one is on the way when it's ready. 'ready' keeps the old timing.
        if target == "ready" or settings(tx).get("job_open_status", "ready") == "preparing":
            _open_job(tx, order, now)
    elif target == "out_for_delivery":
        tx.execute("UPDATE courier_jobs SET status = 'picked', picked_at = %s WHERE id = %s", (now, job["id"]))
    elif target == "delivered":
        if order["payment_method"] == "cash":
            payment_status = "paid"
            notifier.email_receipt(tx, {**order, "status": target, "payment_status": "paid"})
        if job and job["status"] != "delivered":
            _finish_job(tx, order, job, now)
        finance.order_delivered(tx, order)
        if finance.is_v2(order) and order["fulfillment"] == "delivery":
            # The wallet keeps guaranteeing the rider's cash fee for the complaint window.
            tx.execute("UPDATE orders SET rider_fee_hold_until = %s WHERE id = %s",
                       (now + rider_fee.CLAIM_WINDOW, order["id"]))

    if target in ("cancelled", "delivered") and has_column("delivery_problems", "reason"):
        # An open rider problem report ends with the order: answered by the cancel or by the delivery.
        tx.execute("""UPDATE delivery_problems SET status = %s, resolved_by = %s, resolved_at = %s,
                        resolve_note = COALESCE(resolve_note, %s)
                      WHERE order_id = %s AND status = 'open'""",
                   ("cancelled" if target == "cancelled" else "resolved",
                    actor["id"] if actor.get("role") == "admin" else None, now,
                    f"Order {target}" + (f": {cancel_reason}" if target == "cancelled" else ""), order["id"]))
    tx.execute(
        "UPDATE orders SET status = %s, payment_status = %s, cancel_reason = %s WHERE id = %s",
        (target, payment_status, cancel_reason, order["id"]),
    )
    tx.execute(
        """INSERT INTO order_status_history (order_id, status, note, actor_id, actor_role, at)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (order["id"], target, (note or None) and note[:255], actor["id"], actor["role"], now),
    )
    updated = tx.query_one("SELECT * FROM orders WHERE id = %s", (order["id"],))
    if order["fulfillment"] == "delivery":
        import tracking  # late import: tracking imports this module's neighbours
        tracking.on_order_status(tx, updated, target)  # ends or re-routes live tracking; never touches money
    return updated


def route_distance_m(tx, order: dict) -> int | None:
    """Metres along campus paths from the canteen's entrance to the order's drop-off point.

    None when either end has no verified coordinates (never a made-up number).
    """
    import campus_geo
    try:
        start = campus_geo.point_of(campus_geo.vendor_location(tx.query_one, order["vendor_id"]))
        end = campus_geo.order_dropoff(order)
        if not start or not end:
            return None
        r = campus_geo.campus().route(start, end, "walk")
        return int(round(r["distanceM"])) if r else None
    except Exception:  # noqa: BLE001 - a missing table or map file must never block an order
        return None


def _release(tx, order: dict, actor: dict, job: dict | None = None, fault: str = "system") -> str:
    """Put stock back and settle the money (refund, cafeteria share, rider fee). Returns the new payment status."""
    qty: dict[str, int] = {}
    for line in tx.query("SELECT item_id, qty FROM order_lines WHERE order_id = %s ORDER BY id", (order["id"],)):
        qty[line["item_id"]] = qty.get(line["item_id"], 0) + line["qty"]
    for item_id, n in qty.items():
        move_stock(tx, item_id, n, "cancel", order_id=order["id"], actor_id=actor["id"])
    if finance.is_v2(order) and settlement.ready():
        return settlement.settle(tx, order, job, actor, fault)
    if order["payment_status"] != "paid":
        return order["payment_status"]
    finance.refund_order(tx, order)  # orders placed before 11 Dec 2026: full refund, as then
    return "refunded"


def _open_job(tx, order: dict, now) -> None:
    cfg = settings(tx)
    vendor = tx.query_one("SELECT name FROM vendors WHERE id = %s", (order["vendor_id"],))
    items = tx.query_one("SELECT COALESCE(SUM(qty), 0) AS n FROM order_lines WHERE order_id = %s", (order["id"],))["n"]
    drop = order["destination"] or "Campus pickup zone"
    # v2: the rider's pay is the customer's cash fee; v1 (older orders): the flat payout from J Eats.
    v2 = finance.is_v2(order)
    payout = order["delivery_fee"] if v2 else cfg["rider_payout"]
    earn = f"collect {rs(payout)} cash from the customer" if v2 else f"earn {rs(payout)}"
    # distance_m: the real path length when both ends have verified coordinates, else 0 ("not known").
    distance = route_distance_m(tx, order)
    tx.execute(
        """INSERT INTO courier_jobs (id, order_id, pickup_from, drop_to, payout, distance_m, items, status, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, 'open', %s)""",
        (new_id("job"), order["id"], vendor["name"], drop, payout, distance or 0, int(items), now),
    )
    if distance and has_column("courier_jobs", "route_distance_m"):
        tx.execute("UPDATE courier_jobs SET route_distance_m = %s WHERE order_id = %s", (distance, order["id"]))
    import dispatch
    job = tx.query_one("SELECT * FROM courier_jobs WHERE order_id = %s AND status = 'open' ORDER BY created_at DESC LIMIT 1",
                       (order["id"],))
    # Automatic assignment: the nearest eligible rider gets it first (dispatch.py). Nobody near with a
    # fresh location: every online rider sees it on the job board, as before.
    if job and dispatch.offer_next(tx, order, job, now):
        return
    notify(tx, role="courier", title="New delivery job",
           body=f"{vendor['name']} → {drop} · {earn}", href="/courier/jobs", type="job_new")


def _finish_job(tx, order: dict, job: dict, now) -> None:
    if not job["courier_id"]:
        # Delivered without a rider (an admin override): nothing to pay.
        tx.execute("UPDATE courier_jobs SET status = 'cancelled' WHERE id = %s", (job["id"],))
        return
    tx.execute("UPDATE courier_jobs SET status = 'delivered', completed_at = %s WHERE id = %s", (now, job["id"]))
    if finance.is_v2(order):
        # J Eats pays riders nothing: the customer pays the fee in cash at the door.
        fee = finance.dec(order["delivery_fee"])
        if fee > 0:
            notify(tx, user_id=job["courier_id"], title="Collect your fee in cash",
                   body=f"{order['id']}: the customer pays you {rs(fee)} in cash. If they didn't, report it "
                        "from the job within 24 hours.", href="/courier/jobs", type="delivery_earning")
        return
    payout = float(job["payout"])
    finance.pay_rider(tx, order, job["courier_id"], payout)
    notify(tx, user_id=job["courier_id"], title="Payout credited", body=f"{rs(payout)} for {order['id']}.",
           href="/courier/earnings", type="delivery_earning")
