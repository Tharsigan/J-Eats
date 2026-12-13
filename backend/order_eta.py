"""When a customer's order should arrive (or be ready to collect), as a window.

Shown in the customer's bottom bar ("Arriving 12:30 - 12:42"), like a ride or
food app. One rule set, mirrored in lib/eta.ts for the browser demo:

    ready  = now + accept wait + kitchen queue + own prep        (by stage)
    target = max(slot, ready + rider pickup + walk to the drop)  (delivery)
           = max(slot, ready)                                    (pickup)

* placed     the cafeteria hasn't accepted yet: ACCEPT_MINUTES, the kitchen's
             current wait, then the order's own prep time
* accepted   its place in the kitchen queue (kitchen_queue.orderWaitMinutes)
* preparing  the prep minutes it has left
* ready      nothing left in the kitchen
* out_for_delivery  the live tracking estimate when there is one, else the walk

Once the rider has the food the slot no longer holds the order back: the window
follows the rider. The window is target - (spread // 3) to target + spread, and
narrows as the order moves on (SPREAD). It never starts in the past.

Read only: nothing here changes an order.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

ACCEPT_MINUTES = 3        # a cafeteria usually accepts within this
RIDER_PICKUP_MINUTES = 5  # a delivery that's ready but has no rider at the counter yet
DEFAULT_WALK_MINUTES = 8  # canteen -> drop-off when the route isn't known
WALK_M_PER_MIN = 78       # 1.3 m/s, the walking speed tracking uses
SPREAD = {"placed": 10, "accepted": 8, "preparing": 8, "ready": 6, "out_for_delivery": 4}
LATE_AFTER_MINUTES = 5    # the kitchen estimate passes the slot by more than this: "running late"


def window(*, now: datetime, status: str, fulfillment: str, slot_at: datetime | None,
           prep_minutes: float, queue_minutes: float = 0, walk_minutes: float | None = None,
           rider_at_counter: bool = False, live_eta: datetime | None = None,
           rider_arrival_minutes: float | None = None) -> dict | None:
    """The arrival (delivery) or ready (pickup) window for one order, or None when it's finished.

    prep_minutes: the order's own prep left (its slowest item's middle prep time, less time spent
    preparing). queue_minutes: kitchen time ahead of it (placed: the cafeteria's wait; accepted:
    the order's place in the queue, own prep included, so pass prep_minutes=0 with it).
    rider_arrival_minutes: when the assigned rider's live position is known, how long until they
    reach the counter. The rider travels while the kitchen cooks, so pickup is at the later of the
    two (not their sum).

    Also returns the milestones: readyAt (kitchen done), pickupAt (food leaves the counter) and the
    target arrival, so the customer sees each step, not one fixed estimate.
    """
    if status not in SPREAD:
        return None
    walk = DEFAULT_WALK_MINUTES if walk_minutes is None else max(1.0, walk_minutes)
    ready_at = pickup_at = None
    if status == "placed":
        kitchen = ACCEPT_MINUTES + queue_minutes + prep_minutes
    elif status == "accepted":
        kitchen = queue_minutes + prep_minutes
    elif status == "preparing":
        kitchen = max(1.0, prep_minutes)
    else:
        kitchen = 0.0
    basis = "kitchen"
    if fulfillment == "delivery":
        if status == "out_for_delivery":
            if live_eta and live_eta > now:
                asap, basis = live_eta, "live"
            else:
                asap = now + timedelta(minutes=walk)
        else:
            if rider_arrival_minutes is not None:
                pickup_in = max(kitchen, max(0.0, rider_arrival_minutes))
                if rider_arrival_minutes > kitchen:
                    basis = "live"  # the rider, not the kitchen, decides when the food leaves
            else:
                pickup_in = kitchen + (0 if rider_at_counter else RIDER_PICKUP_MINUTES)
            ready_at, pickup_at = now + timedelta(minutes=kitchen), now + timedelta(minutes=pickup_in)
            asap = now + timedelta(minutes=pickup_in + walk)
    else:
        if status == "ready":
            return {"kind": "pickup", "from": now, "to": now, "readyNow": True, "basis": "kitchen", "late": False}
        asap = now + timedelta(minutes=kitchen)
        ready_at = asap
    target = asap
    held_by_slot = slot_at is not None and status != "out_for_delivery"
    late = False
    if held_by_slot:
        if slot_at > asap:
            target, basis = slot_at, "slot"
        else:
            late = (asap - slot_at) > timedelta(minutes=LATE_AFTER_MINUTES)
    spread = SPREAD[status]
    earliest = max(now + timedelta(minutes=1), target - timedelta(minutes=spread // 3))
    latest = max(earliest + timedelta(minutes=3), target + timedelta(minutes=spread))
    return {"kind": fulfillment if fulfillment == "pickup" else "delivery", "from": _floor(earliest),
            "to": _ceil(latest), "readyNow": False, "basis": basis, "late": late,
            "readyAt": ready_at, "pickupAt": pickup_at, "target": target,
            # True when the canteen-to-drop-off route isn't known and DEFAULT_WALK_MINUTES stood in.
            "approximate": fulfillment == "delivery" and walk_minutes is None and status != "out_for_delivery"
                           or (status == "out_for_delivery" and basis != "live" and walk_minutes is None)}


def _floor(t: datetime) -> datetime:
    return t.replace(second=0, microsecond=0)


def _ceil(t: datetime) -> datetime:
    base = t.replace(second=0, microsecond=0)
    return base if base == t else base + timedelta(minutes=1)


# ---------------------------------------------------------------- reading the database
def _order_prep(q, order_ids: tuple) -> dict[str, float]:
    if not order_ids:
        return {}
    marks = ", ".join(["%s"] * len(order_ids))
    rows = q(f"""SELECT l.order_id, MAX((m.prep_min + m.prep_max) / 2) AS prep
                 FROM order_lines l JOIN menu_items m ON m.id = l.item_id
                 WHERE l.order_id IN ({marks}) GROUP BY l.order_id""", order_ids)
    return {r["order_id"]: float(r["prep"] or 0) for r in rows}


def live_orders(q, customer_id: str, now: datetime | None = None) -> list[dict]:
    """The customer's live orders due today (or already moving), each with its window. Oldest first."""
    from common import has_column, utcnow
    from kitchen_queue import live_queue
    import settlement
    import tracking

    now = now or utcnow()
    rows = q("""SELECT * FROM orders WHERE customer_id = %s
                AND status IN ('placed', 'accepted', 'preparing', 'ready', 'out_for_delivery')
                ORDER BY created_at, id""", (customer_id,))
    if not rows:
        return []
    vendors = {v["id"]: v for v in q("SELECT * FROM vendors")}
    prep = _order_prep(q, tuple(r["id"] for r in rows))
    jobs = {}
    marks = ", ".join(["%s"] * len(rows))
    for j in q(f"SELECT * FROM courier_jobs WHERE order_id IN ({marks})", tuple(r["id"] for r in rows)):
        jobs[j["order_id"]] = j
    out = []
    for r in rows:
        slot_at = settlement.scheduled_at(r)
        # A pre-order for a later day isn't "live" yet: it shows up on its day.
        if r["status"] == "placed" and slot_at and slot_at - now > timedelta(hours=12):
            continue
        vendor = vendors.get(r["vendor_id"]) or {"id": r["vendor_id"], "name": "Campus vendor", "queue_length": 0}
        queue_minutes, own = 0.0, prep.get(r["id"], 0.0)
        ahead = None
        if r["status"] in ("placed", "accepted", "preparing"):
            qinfo = live_queue(q, vendor, r["id"] if r["status"] != "placed" else None, now)
            if r["status"] == "placed":
                queue_minutes = float(qinfo["waitMinutes"])
            elif r["status"] == "accepted":
                queue_minutes, own = float(qinfo.get("orderWaitMinutes", own)), 0.0
                ahead = qinfo.get("ordersAhead")
            else:
                own = float(qinfo.get("orderWaitMinutes", own))
                ahead = qinfo.get("ordersAhead")
        job = jobs.get(r["id"])
        rider_id = job.get("courier_id") if job and job.get("status") in ("accepted", "picked") else None
        # Metres a minute: the assigned rider's vehicle (walk, bicycle, motorbike), else walking.
        per_min = WALK_M_PER_MIN
        if rider_id and has_column("users", "vehicle_mode"):
            mode = (_one(q)("SELECT vehicle_mode FROM users WHERE id = %s", (rider_id,)) or {}).get("vehicle_mode")
            per_min = tracking.campus_geo.MODE_SPEED.get(mode or "walk", 1.3) * 60
        walk = None
        if job and job.get("route_distance_m"):
            walk = math.ceil(int(job["route_distance_m"]) / per_min)
        live_eta, arrival, at_counter = None, None, False
        if rider_id and has_column("tracking_sessions", "eta_at"):
            try:
                s = tracking.active_session(_one(q), r["id"])
            except Exception:  # noqa: BLE001 - tracking tables missing: fall back to the walk
                s = None
            if s and r["status"] == "out_for_delivery":
                live_eta = s.get("eta_at")
            elif s and s.get("stage") == "at_pickup":
                at_counter, arrival = True, 0.0
            elif (s and s.get("stage") == "to_pickup" and s.get("remaining_m") is not None
                  and s.get("last_received_at") and now - s["last_received_at"] <= timedelta(minutes=2)):
                # A fresh position on the way to the canteen: how long until they're at the counter.
                arrival = int(s["remaining_m"]) / per_min + 1
        w = window(now=now, status=r["status"], fulfillment=r["fulfillment"], slot_at=slot_at, prep_minutes=own,
                   queue_minutes=queue_minutes, walk_minutes=walk,
                   rider_at_counter=at_counter, live_eta=live_eta, rider_arrival_minutes=arrival)
        if not w:
            continue
        out.append({
            "orderId": r["id"], "status": r["status"], "fulfillment": r["fulfillment"],
            "vendorId": r["vendor_id"], "vendorName": vendor["name"], "pickupToken": r["pickup_token"],
            "preOrder": bool(r["pre_order"]), "slot": r["slot"], "ordersAhead": ahead,
            "eta": {k: v for k, v in {
                "from": _iso(w["from"]), "to": _iso(w["to"]), "readyNow": w["readyNow"],
                "basis": w["basis"], "late": w["late"],
                # Milestones (delivery): kitchen done, food leaves the counter, expected arrival.
                "readyAt": _iso(w["readyAt"]) if w.get("readyAt") else None,
                "pickupAt": _iso(w["pickupAt"]) if w.get("pickupAt") else None,
                "arriveAt": _iso(w["target"]) if w.get("target") else None,
                "approximate": w.get("approximate") or None,
                "riderAssigned": bool(rider_id) or None}.items() if v is not None},
        })
    return out


def _one(q):
    """tracking.active_session wants a one-row reader; `q` here returns lists."""
    def query_one(sql, params=()):
        rows = q(sql, params)
        return rows[0] if rows else None
    return query_one


def _iso(t: datetime) -> str:
    return t.replace(microsecond=0).isoformat() + "Z"
