"""The live queue at a cafeteria, worked out from real orders.

queue length = walk-in line (the number the cafeteria sets with its slider)
             + online orders in the kitchen: accepted, preparing, and pickup
               orders that are ready but not yet collected

wait minutes = walk-in line x WALK_IN_MINUTES
             + the kitchen's remaining prep time / KITCHEN_PARALLEL

Each order's prep time is its slowest item (the middle of prep_min and
prep_max). An order being prepared counts only the minutes it has left. An
order that is ready, or still waiting to be accepted, adds no prep time.
"""
import math

from common import utcnow

WALK_IN_MINUTES = 1.5   # same figure the cafeteria queue page shows next to the slider
KITCHEN_PARALLEL = 3    # orders a kitchen cooks at the same time


def _orders(q, vendor_ids: tuple):
    marks = ", ".join(["%s"] * len(vendor_ids))
    return q(
        f"""SELECT o.id, o.vendor_id, o.status, o.fulfillment, o.created_at,
                   MAX((m.prep_min + m.prep_max) / 2) AS prep,
                   (SELECT MAX(h.at) FROM order_status_history h WHERE h.order_id = o.id AND h.status = o.status) AS since
            FROM orders o
            JOIN order_lines l ON l.order_id = o.id
            JOIN menu_items m ON m.id = l.item_id
            WHERE o.vendor_id IN ({marks}) AND o.status IN ('accepted', 'preparing', 'ready')
            GROUP BY o.id, o.vendor_id, o.status, o.fulfillment, o.created_at
            ORDER BY o.created_at, o.id""",
        vendor_ids,
    )


def _remaining(o: dict, now) -> float:
    prep = float(o["prep"] or 0)
    if o["status"] == "accepted":
        return prep
    if o["status"] == "preparing":
        elapsed = (now - (o["since"] or o["created_at"])).total_seconds() / 60
        return max(1.0, prep - elapsed)
    return 0.0


def _counts(o: dict) -> bool:
    return o["status"] in ("accepted", "preparing") or (o["status"] == "ready" and o["fulfillment"] == "pickup")


def live_queues(q, vendors: list[dict], now=None) -> dict[str, dict]:
    """vendor id -> queue summary, for vendor rows that have id and queue_length."""
    if not vendors:
        return {}
    now = now or utcnow()
    by_vendor: dict[str, list[dict]] = {v["id"]: [] for v in vendors}
    for o in _orders(q, tuple(by_vendor)):
        by_vendor[o["vendor_id"]].append(o)
    out = {}
    for v in vendors:
        orders = by_vendor[v["id"]]
        walk_in = int(v["queue_length"] or 0)
        active = sum(1 for o in orders if _counts(o))
        kitchen = sum(_remaining(o, now) for o in orders)
        out[v["id"]] = {
            "vendorId": v["id"],
            "walkIn": walk_in,
            "activeOrders": active,
            "queueLength": walk_in + active,
            "waitMinutes": math.ceil(walk_in * WALK_IN_MINUTES + kitchen / KITCHEN_PARALLEL),
        }
    return out


def live_queue(q, vendor: dict, order_id: str | None = None, now=None) -> dict:
    """One vendor's queue. With `order_id`, also where that order is in it."""
    now = now or utcnow()
    out = live_queues(q, [vendor], now)[vendor["id"]]
    if order_id:
        orders = _orders(q, (vendor["id"],))
        ids = [o["id"] for o in orders]
        if order_id in ids:
            mine = orders[ids.index(order_id)]
            ahead = [o for o in orders[: ids.index(order_id)] if o["status"] in ("accepted", "preparing")]
            own = _remaining(mine, now)
            out["ordersAhead"] = len(ahead)
            out["orderWaitMinutes"] = 0 if not own else math.ceil(own + sum(_remaining(o, now) for o in ahead) / KITCHEN_PARALLEL)
    return out
