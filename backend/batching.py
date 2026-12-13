"""Several deliveries at once for one rider: capacity, batches, compatibility and the route plan.

Every order keeps its own courier_jobs row and its own lifecycle (accept, pickup with its own
check, delivery with its own handover code, its own payout). This module never changes an order,
a job or any money: it only reads them and works out

* capacity(cfg)          how many deliveries a rider may hold at once: the admin's
                         max_active_jobs_per_rider, never more than HARD_MAX_ACTIVE (10);
* fit(...)               whether a new job belongs with what a rider already holds (automatic
                         assignment uses it: unrelated orders are never pushed into one batch);
* plan(...)              the recommended order of stops (pickups and drop-offs) with an ETA each,
                         kept stable unless a new order is clearly better (rider_route_plans).

Rules (rule-based, no learning):
- Pickups first come from the same canteen; a canteen within BATCH_PICKUP_RADIUS_M of a canteen
  already in the batch counts as "nearby" and is allowed; anything further is not batched.
- The new drop-off may add at most BATCH_MAX_DETOUR_S of travel to the rider's current plan.
- The new order's food must be ready within BATCH_READY_GAP_MIN of the batch's food, so nothing
  waits at the counter or goes cold in the bag.
- A rider already carrying collected food gets no new automatic offers until it is delivered
  (the existing "carrying_order" rule in dispatch.py, kept for food safety).

Distances in the plan are straight lines times DETOUR_FACTOR (campus paths aren't straight), so
the plan and its times are marked approximate. The customer sees only the number of stops before
theirs, never another customer's place.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta

HARD_MAX_ACTIVE = 10
BATCH_PICKUP_RADIUS_M = 350
BATCH_MAX_DETOUR_S = 6 * 60
BATCH_READY_GAP_MIN = 15
SAME_CANTEEN_BONUS_M = 600       # dispatch ranking: a rider already collecting here beats an idle rider
                                  # unless the idle one is over 100 m closer (WORKLOAD_PENALTY_M is 500)
DETOUR_FACTOR = 1.3
COUNTER_S = 60                    # collecting at a counter
HANDOVER_S = 90                   # handing over at the door
CARRYING_DETOUR_PENALTY_S = 600   # plan: don't fetch a far canteen's food while carrying someone's meal
URGENT_SLACK_S = 5 * 60           # plan: a drop-off due within this goes first
KEEP_PLAN_TOLERANCE = 1.15        # keep the earlier order of stops unless the new one is >15% faster
PREP_FALLBACK_MIN = 12
ACCEPT_MIN = 3

ACTIVE = ("accepted", "picked")


def capacity(cfg: dict) -> int:
    """Deliveries one rider may hold at once."""
    try:
        n = int(cfg.get("max_active_jobs_per_rider") or 1)
    except (TypeError, ValueError):
        n = 1
    return max(1, min(HARD_MAX_ACTIVE, n))


def _haversine(a: tuple[float, float], b: tuple[float, float]) -> float:
    from geo import haversine_m
    return haversine_m(a[0], a[1], b[0], b[1])


def _speed(mode: str | None) -> float:
    import campus_geo
    return campus_geo.MODE_SPEED.get(mode or "walk", 1.3)


def _travel_s(a, b, mode) -> float:
    if a is None or b is None:
        return 0.0
    return _haversine(a, b) * DETOUR_FACTOR / _speed(mode)


# ------------------------------------------------------------------ reading
def active_jobs(q, rider_id: str) -> list[dict]:
    """The rider's live jobs, each joined with its order (oldest first)."""
    return q(
        """SELECT j.*, o.vendor_id, o.status AS order_status, o.created_at AS order_created_at, o.slot, o.pre_order,
                  o.scheduled_for, o.drop_location_id, o.drop_lat, o.drop_lng, o.customer_id, o.pickup_token
           FROM courier_jobs j JOIN orders o ON o.id = j.order_id
           WHERE j.courier_id = %s AND j.status IN ('accepted', 'picked')
           ORDER BY j.accepted_at, j.created_at, j.id""",
        (rider_id,),
    )


def _one(q):
    def run(sql, params=()):
        rows = q(sql, params)
        return rows[0] if rows else None
    return run


def pickup_point(q1, vendor_id: str):
    import dispatch
    return dispatch.pickup_point(q1, vendor_id)


def drop_point(order: dict):
    import campus_geo
    try:
        return campus_geo.order_dropoff(order)
    except Exception:  # noqa: BLE001 - a missing map file must never break the rider's screen
        return None


def _prep_mid(q, order_id: str) -> float:
    row = q("""SELECT MAX((m.prep_min + m.prep_max) / 2) AS prep FROM order_lines l
               JOIN menu_items m ON m.id = l.item_id WHERE l.order_id = %s""", (order_id,))
    return float((row[0]["prep"] if row and row[0]["prep"] is not None else PREP_FALLBACK_MIN))


def expected_ready(q, order_id: str, status: str, now: datetime) -> datetime:
    """When the kitchen should have this order ready (now if it already is)."""
    if status in ("ready", "out_for_delivery", "delivered"):
        return now
    prep = _prep_mid(q, order_id)
    if status == "preparing":
        row = q("SELECT MAX(at) AS at FROM order_status_history WHERE order_id = %s AND status = 'preparing'", (order_id,))
        started = row[0]["at"] if row and row[0]["at"] else now
        return max(now, started + timedelta(minutes=prep))
    return now + timedelta(minutes=ACCEPT_MIN + prep)


def deadline(order: dict, target_minutes: int) -> datetime:
    """When the customer expects the food: the slot, else order time + the delivery target."""
    import settlement
    at = None
    try:
        at = settlement.scheduled_at(order)
    except Exception:  # noqa: BLE001
        at = None
    base = order.get("order_created_at") or order.get("created_at")
    return at or (base + timedelta(minutes=int(target_minutes or 30)))


# ------------------------------------------------------------------ the plan
def _stops(q, jobs: list[dict], now: datetime, target_minutes: int) -> tuple[dict, dict]:
    """{key: stop} for every pickup (one per canteen) and drop-off still to do, and {job_id: info}."""
    q1 = _one(q)
    stops: dict[str, dict] = {}
    info: dict[str, dict] = {}
    for j in jobs:
        order = {"id": j["order_id"], "drop_location_id": j.get("drop_location_id"), "drop_lat": j.get("drop_lat"),
                 "drop_lng": j.get("drop_lng"), "slot": j.get("slot"), "pre_order": j.get("pre_order"),
                 "scheduled_for": j.get("scheduled_for"), "created_at": j.get("order_created_at")}
        ready = expected_ready(q, j["order_id"], j["order_status"], now)
        due = deadline(order, target_minutes)
        info[j["id"]] = {"ready": ready, "due": due}
        if j["status"] == "accepted":
            key = f"pickup:{j['vendor_id']}"
            st = stops.setdefault(key, {"key": key, "kind": "pickup", "vendorId": j["vendor_id"], "name": j["pickup_from"],
                                        "point": pickup_point(q1, j["vendor_id"]), "jobIds": [], "orderIds": [],
                                        "readyAt": ready})
            st["jobIds"].append(j["id"])
            st["orderIds"].append(j["order_id"])
            st["readyAt"] = max(st["readyAt"], ready)
        stops[f"drop:{j['id']}"] = {"key": f"drop:{j['id']}", "kind": "dropoff", "jobId": j["id"], "orderId": j["order_id"],
                                    "name": j["drop_to"], "point": drop_point(order), "vendorId": j["vendor_id"],
                                    "picked": j["status"] == "picked", "due": due}
    return stops, info


def _simulate(order_keys: list[str], stops: dict, start, mode, now: datetime) -> tuple[float, list[dict]] | None:
    """Walk the stops in this order. None if a drop-off comes before its pickup."""
    t, pos, cost = now, start, 0.0
    collected = {k for k, s in stops.items() if s["kind"] == "dropoff" and s["picked"]}
    carrying = bool(collected)
    out = []
    for k in order_keys:
        s = stops[k]
        if s["kind"] == "dropoff" and s["key"] not in collected:
            return None
        travel = _travel_s(pos, s["point"], mode)
        arrive = t + timedelta(seconds=travel)
        if s["kind"] == "pickup":
            if carrying and pos is not None and s["point"] is not None and _haversine(pos, s["point"]) > BATCH_PICKUP_RADIUS_M:
                cost += CARRYING_DETOUR_PENALTY_S
            leave = max(arrive, s["readyAt"]) + timedelta(seconds=COUNTER_S)
            for jid in s["jobIds"]:
                collected.add(f"drop:{jid}")
            carrying = True
        else:
            leave = arrive + timedelta(seconds=HANDOVER_S)
            late = (arrive - s["due"]).total_seconds()
            if late > 0:
                cost += late * 2  # being late counts double
        cost += (leave - t).total_seconds()
        out.append({**s, "arriveAt": arrive, "leaveAt": leave})
        t, pos = leave, (s["point"] or pos)
    return cost, out


def _greedy(stops: dict, start, mode, now: datetime) -> list[str]:
    """Nearest sensible next stop: urgent drop-offs first, food that's ready before food that isn't."""
    left = dict(stops)
    collected = {k for k, s in stops.items() if s["kind"] == "dropoff" and s["picked"]}
    order, t, pos = [], now, start
    while left:
        best, best_score = None, None
        for k, s in left.items():
            if s["kind"] == "dropoff" and k not in collected:
                continue
            arrive = t + timedelta(seconds=_travel_s(pos, s["point"], mode))
            if s["kind"] == "pickup":
                leave = max(arrive, s["readyAt"]) + timedelta(seconds=COUNTER_S)
                score = (leave - t).total_seconds()
                if collected & set(left) and pos is not None and s["point"] is not None \
                        and _haversine(pos, s["point"]) > BATCH_PICKUP_RADIUS_M:
                    score += CARRYING_DETOUR_PENALTY_S
            else:
                leave = arrive + timedelta(seconds=HANDOVER_S)
                score = (leave - t).total_seconds()
                if (s["due"] - arrive).total_seconds() < URGENT_SLACK_S:
                    score -= 3600  # due very soon: go now
            if best_score is None or score < best_score or (score == best_score and k < best):
                best, best_score = k, score
        if best is None:  # only drop-offs whose food isn't collected: can't happen with pickups left
            break
        s = left.pop(best)
        order.append(best)
        if s["kind"] == "pickup":
            collected.update(f"drop:{jid}" for jid in s["jobIds"])
            t = max(t + timedelta(seconds=_travel_s(pos, s["point"], mode)), s["readyAt"]) + timedelta(seconds=COUNTER_S)
        else:
            t = t + timedelta(seconds=_travel_s(pos, s["point"], mode) + HANDOVER_S)
        pos = s["point"] or pos
    return order


def rider_start(q, rider_id: str, jobs: list[dict]):
    """Where the rider is: the freshest live tracking fix, else their shared location, else None."""
    q1 = _one(q)
    from common import has_column
    if has_column("tracking_sessions", "last_lat") and jobs:
        marks = ", ".join(["%s"] * len(jobs))
        row = q1(f"""SELECT last_lat, last_lng FROM tracking_sessions WHERE courier_id = %s AND status = 'active'
                     AND last_lat IS NOT NULL AND order_id IN ({marks}) ORDER BY last_received_at DESC LIMIT 1""",
                 (rider_id, *[j["order_id"] for j in jobs]))
        if row:
            return float(row["last_lat"]), float(row["last_lng"])
    if has_column("rider_presence", "lat"):
        row = q1("SELECT lat, lng FROM rider_presence WHERE courier_id = %s", (rider_id,))
        if row and row["lat"] is not None:
            return float(row["lat"]), float(row["lng"])
    return None


def plan(q, rider_id: str, now: datetime, *, jobs: list[dict] | None = None, mode: str | None = None,
         start=None, target_minutes: int = 30, previous: list[str] | None = None) -> dict:
    """The recommended order of stops for the rider's live deliveries.

    previous: the order of stop keys shown last time. It is kept (new stops added where they fit
    best) unless the fresh order is more than 15% faster, so the route doesn't jump around."""
    jobs = active_jobs(q, rider_id) if jobs is None else jobs
    if not jobs:
        return {"stops": [], "changed": False, "approximate": True, "keys": []}
    stops, info = _stops(q, jobs, now, target_minutes)
    fresh = _greedy(stops, start, mode, now)
    best_keys = fresh
    fresh_sim = _simulate(fresh, stops, start, mode, now)
    changed = True
    if previous:
        kept = [k for k in previous if k in stops]
        for k in [k for k in fresh if k not in kept]:  # insert each new stop where it costs least
            options = []
            for i in range(len(kept) + 1):
                trial = kept[:i] + [k] + kept[i:]
                sim = _simulate(trial, stops, start, mode, now)
                if sim:
                    options.append((sim[0], i, trial))
            kept = min(options)[2] if options else kept + [k]
        kept_sim = _simulate(kept, stops, start, mode, now)
        if kept_sim and fresh_sim and kept_sim[0] <= fresh_sim[0] * KEEP_PLAN_TOLERANCE:
            best_keys, fresh_sim, changed = kept, kept_sim, kept != previous
    sim = fresh_sim or (0.0, [stops[k] for k in best_keys])
    out = []
    for i, s in enumerate(sim[1]):
        item = {"seq": i + 1, "key": s["key"], "kind": s["kind"], "name": s["name"], "vendorId": s.get("vendorId"),
                "lat": s["point"][0] if s.get("point") else None, "lng": s["point"][1] if s.get("point") else None,
                "arriveAt": s.get("arriveAt"), "leaveAt": s.get("leaveAt")}
        if s["kind"] == "pickup":
            item.update(jobIds=s["jobIds"], orderIds=s["orderIds"], readyAt=s["readyAt"])
        else:
            item.update(jobId=s["jobId"], orderId=s["orderId"], dueAt=s["due"],
                        late=bool(s.get("arriveAt") and s["arriveAt"] > s["due"]))
        out.append(item)
    return {"stops": out, "keys": best_keys, "changed": changed, "approximate": True, "info": info}


def stored_plan(tx, rider_id: str) -> list[str] | None:
    from common import has_column
    if not has_column("rider_route_plans", "stop_keys"):
        return None
    row = tx.query_one("SELECT stop_keys FROM rider_route_plans WHERE courier_id = %s", (rider_id,))
    try:
        return json.loads(row["stop_keys"]) if row else None
    except (TypeError, ValueError):
        return None


def save_plan(tx, rider_id: str, keys: list[str], now: datetime) -> None:
    from common import has_column
    if not has_column("rider_route_plans", "stop_keys"):
        return
    if keys:
        tx.execute("""INSERT INTO rider_route_plans (courier_id, stop_keys, computed_at) VALUES (%s, %s, %s)
                      ON DUPLICATE KEY UPDATE stop_keys = VALUES(stop_keys), computed_at = VALUES(computed_at)""",
                   (rider_id, json.dumps(keys), now))
    else:
        tx.execute("DELETE FROM rider_route_plans WHERE courier_id = %s", (rider_id,))


# ------------------------------------------------------------------ batches
def batches(q, jobs: list[dict]) -> list[dict]:
    """Group the rider's live jobs: one batch per canteen, nearby canteens (within
    BATCH_PICKUP_RADIUS_M) together. Each batch lists its job ids, canteens and order ids."""
    q1 = _one(q)
    groups: list[dict] = []
    for j in jobs:
        p = pickup_point(q1, j["vendor_id"])
        home = None
        for g in groups:
            if j["vendor_id"] in g["vendorIds"] or (p and any(
                    pt and _haversine(p, pt) <= BATCH_PICKUP_RADIUS_M for pt in g["_points"])):
                home = g
                break
        if home is None:
            home = {"id": f"b_{j['id']}", "vendorIds": [], "pickups": [], "jobIds": [], "orderIds": [], "_points": []}
            groups.append(home)
        if j["vendor_id"] not in home["vendorIds"]:
            home["vendorIds"].append(j["vendor_id"])
            home["pickups"].append(j["pickup_from"])
            home["_points"].append(p)
        home["jobIds"].append(j["id"])
        home["orderIds"].append(j["order_id"])
    for g in groups:
        g.pop("_points")
    return groups


def fit(q, rider_jobs: list[dict], new_vendor_id: str, new_order: dict, now: datetime, mode: str | None,
        target_minutes: int = 30) -> dict:
    """Does a new job belong with the rider's live jobs? -> {ok, reason, sameCanteen, detourS}.

    reason when not ok: 'far_pickup' (canteen not the same or nearby), 'detour' (the drop-off adds
    too much travel) or 'not_ready_together' (the food is ready too far apart)."""
    if not rider_jobs:
        return {"ok": True, "reason": None, "sameCanteen": False, "detourS": 0}
    q1 = _one(q)
    same = any(j["vendor_id"] == new_vendor_id for j in rider_jobs if j["status"] == "accepted")
    p_new = pickup_point(q1, new_vendor_id)
    if not same:
        pts = [pickup_point(q1, j["vendor_id"]) for j in rider_jobs if j["status"] == "accepted"]
        if not pts or p_new is None or not any(pt and _haversine(p_new, pt) <= BATCH_PICKUP_RADIUS_M for pt in pts):
            return {"ok": False, "reason": "far_pickup", "sameCanteen": False, "detourS": None}
    ready_new = expected_ready(q, new_order["id"], new_order["status"], now)
    readies = [expected_ready(q, j["order_id"], j["order_status"], now) for j in rider_jobs if j["status"] == "accepted"]
    if readies and min(abs((ready_new - r).total_seconds()) for r in readies) > BATCH_READY_GAP_MIN * 60:
        return {"ok": False, "reason": "not_ready_together", "sameCanteen": same, "detourS": None}
    # Detour: plan cost with the new job minus without it.
    start = p_new
    base = plan(q, "", now, jobs=rider_jobs, mode=mode, start=start, target_minutes=target_minutes)
    pseudo = {"id": "__new__", "order_id": new_order["id"], "vendor_id": new_vendor_id, "status": "accepted",
              "order_status": new_order["status"], "pickup_from": "", "drop_to": "", "accepted_at": now,
              "created_at": now, "order_created_at": new_order.get("created_at") or now, "slot": new_order.get("slot"),
              "pre_order": new_order.get("pre_order"), "scheduled_for": new_order.get("scheduled_for"),
              "drop_location_id": new_order.get("drop_location_id"), "drop_lat": new_order.get("drop_lat"),
              "drop_lng": new_order.get("drop_lng")}
    more = plan(q, "", now, jobs=[*rider_jobs, pseudo], mode=mode, start=start, target_minutes=target_minutes)

    def total(p):
        st = p["stops"]
        return (st[-1]["leaveAt"] - now).total_seconds() if st and st[-1].get("leaveAt") else 0.0

    detour = max(0.0, total(more) - total(base) - HANDOVER_S - (0 if same else COUNTER_S))
    if detour > BATCH_MAX_DETOUR_S:
        return {"ok": False, "reason": "detour", "sameCanteen": same, "detourS": int(detour)}
    return {"ok": True, "reason": None, "sameCanteen": same, "detourS": int(detour)}


def iso_plan(p: dict) -> list[dict]:
    """Plan stops with ISO times, for JSON."""
    from serializers import iso
    out = []
    for s in p["stops"]:
        out.append({k: (iso(v) if isinstance(v, datetime) else v) for k, v in s.items()})
    return out


def customer_batch_view(q, order_id: str, rider_id: str, now: datetime, target_minutes: int = 30) -> dict | None:
    """For the customer of `order_id`: how many stops the rider makes before theirs and when the rider
    should reach them. None when the rider holds only this order. Never another customer's details."""
    jobs = active_jobs(q, rider_id)
    if len(jobs) < 2 or not any(j["order_id"] == order_id for j in jobs):
        return None
    mode = (_one(q)("SELECT vehicle_mode FROM users WHERE id = %s", (rider_id,)) or {}).get("vehicle_mode")
    from db import query_one
    previous = None
    try:
        from common import has_column
        if has_column("rider_route_plans", "stop_keys"):
            row = query_one("SELECT stop_keys FROM rider_route_plans WHERE courier_id = %s", (rider_id,))
            previous = json.loads(row["stop_keys"]) if row else None
    except Exception:  # noqa: BLE001
        previous = None
    p = plan(q, rider_id, now, jobs=jobs, mode=mode, start=rider_start(q, rider_id, jobs),
             target_minutes=target_minutes, previous=previous)
    mine = next((s for s in p["stops"] if s["kind"] == "dropoff" and s["orderId"] == order_id), None)
    if not mine:
        return None
    before = [s for s in p["stops"] if s["seq"] < mine["seq"]]
    others_drops = sum(1 for s in before if s["kind"] == "dropoff")
    next_stop = p["stops"][0] if p["stops"] else None
    return {
        "stopsBefore": len(before),
        "deliveriesBefore": others_drops,
        "nextIsYours": bool(next_stop and next_stop["key"] == mine["key"]),
        # The rider's next stop is another customer's door: their place must not be inferred from the map.
        "busyElsewhere": bool(next_stop and next_stop["kind"] == "dropoff" and next_stop["key"] != mine["key"]),
        "arriveAt": mine.get("arriveAt"),
        "approximate": True,
    }


def ceil_minutes(at: datetime | None, now: datetime) -> int | None:
    return max(1, math.ceil((at - now).total_seconds() / 60)) if at else None
