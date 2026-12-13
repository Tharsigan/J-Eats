"""Dashboard numbers, added up in MariaDB (GROUP BY, AVG, SUM) rather than row by row in Python.

Every function takes `q` (db.query or tx.query) and a listing.Period, and
returns plain dicts ready for JSON. Definitions used throughout:

    revenue          order totals of orders that weren't cancelled (food + delivery fee - discount)
    food sales       revenue less delivery fees, plus discounts (what cafeterias sold)
    commission       the platform_fee rows the ledger wrote for orders in the period
    accept time      placed -> accepted            (order_status_history)
    prep time        accepted -> ready             (order_status_history)
    delivery time    rider accepts -> delivered    (courier_jobs.accepted_at -> completed_at)
    trip time        rider collects -> delivered   (courier_jobs.picked_at -> completed_at)
    on time          delivered within platform_settings.delivery_target_minutes of accepting
    acceptance rate  accepted / (accepted + declined + expired) answers in job_offers
    new customer     their first order ever falls in the period; returning: ordered before too
    waste            stock the cafeteria recorded as thrown away (inventory reason 'waste')
    sell-through     units sold / (stock at the start of the period + stock added in it)

Times are minutes, rounded to one decimal; None when there is nothing to measure.
Orders count in the period they were placed (orders.created_at).
"""
from datetime import timedelta

from common import money
from listing import Period, local_sql, tz_offset

HOURS = [f"{h:02d}" for h in range(8, 18)]  # the 08:00-17:00 chart the dashboards already draw
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TREND_MAX_DAYS = 366


def _minutes(value) -> float | None:
    return None if value is None else round(float(value) / 60, 1)


def _avg(value, places: int = 1) -> float | None:
    return None if value is None else round(float(value), places)


def _rate(part, whole) -> float | None:
    return round(float(part) / float(whole), 3) if whole else None


def _orders_where(p: Period, alias: str = "o", vendor_id: str | None = None) -> tuple[str, tuple]:
    where, params = p.where(f"{alias}.created_at")
    if vendor_id:
        where += f" AND {alias}.vendor_id = %s"
        params += (vendor_id,)
    return where, params


# ---------------------------------------------------------------- shared pieces
def totals(q, p: Period, vendor_id: str | None = None) -> dict:
    where, params = _orders_where(p, vendor_id=vendor_id)
    r = q(f"""SELECT COUNT(*) AS orders,
                     SUM(o.status = 'delivered') AS delivered,
                     SUM(o.status = 'cancelled') AS cancelled,
                     SUM(o.status NOT IN ('delivered', 'cancelled')) AS active,
                     COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total END), 0) AS revenue,
                     COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total - o.delivery_fee + o.discount END), 0) AS food,
                     COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.delivery_fee END), 0) AS fees,
                     COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.discount END), 0) AS discounts
              FROM orders o WHERE {where}""", params)[0]
    fee_where, fee_params = _orders_where(p, vendor_id=vendor_id)
    commission = q(f"""SELECT COALESCE(SUM(t.amount), 0) AS n FROM financial_transactions t JOIN orders o ON o.id = t.order_id
                       WHERE t.account_type = 'platform' AND t.kind = 'platform_fee' AND {fee_where}""", fee_params)[0]["n"]
    orders, cancelled = int(r["orders"] or 0), int(r["cancelled"] or 0)
    kept = orders - cancelled
    return {
        "orders": orders,
        "delivered": int(r["delivered"] or 0),
        "cancelled": cancelled,
        "active": int(r["active"] or 0),
        "revenue": money(r["revenue"]),
        "foodSales": money(r["food"]),
        "deliveryFees": money(r["fees"]),
        "discounts": money(r["discounts"]),
        "commission": money(commission),
        "averageOrder": money(float(r["revenue"]) / kept) if kept else 0,
        "cancellationRate": _rate(cancelled, orders),
    }


def trend(q, p: Period, vendor_id: str | None = None) -> list[dict]:
    """One row per campus day in the period: orders, delivered, cancelled, revenue."""
    where, params = _orders_where(p, vendor_id=vendor_id)
    day = f"DATE({local_sql('o.created_at')})"
    rows = q(f"""SELECT {day} AS d, COUNT(*) AS orders, SUM(o.status = 'delivered') AS delivered,
                        SUM(o.status = 'cancelled') AS cancelled,
                        COALESCE(SUM(CASE WHEN o.status <> 'cancelled' THEN o.total END), 0) AS revenue
                 FROM orders o WHERE {where} GROUP BY d ORDER BY d""", (tz_offset(), *params))
    by_day = {r["d"]: r for r in rows}
    first = p.first_day or (min(by_day) if by_day else p.last_day)
    first = max(first, p.last_day - timedelta(days=TREND_MAX_DAYS - 1))
    out, d = [], first
    while d <= p.last_day:
        r = by_day.get(d) or {}
        out.append({"date": d.isoformat(), "orders": int(r.get("orders") or 0), "delivered": int(r.get("delivered") or 0),
                    "cancelled": int(r.get("cancelled") or 0), "revenue": money(r.get("revenue") or 0)})
        d += timedelta(days=1)
    return out


# A cafeteria's own chart covers its whole possible day: it may open from 6:00 AM and must close by 8:00 PM.
CAFETERIA_HOURS = [f"{h:02d}" for h in range(6, 20)]


def by_hour(q, p: Period, vendor_id: str | None = None, hours: list[str] | None = None) -> list[dict]:
    """Orders per campus hour, 08 to 17 by default (the chart shape used since Phase 0)."""
    where, params = _orders_where(p, vendor_id=vendor_id)
    rows = q(f"""SELECT HOUR({local_sql('o.created_at')}) AS h, COUNT(*) AS n FROM orders o WHERE {where} GROUP BY h""",
             (tz_offset(), *params))
    counts = {f"{int(r['h']):02d}": int(r["n"]) for r in rows}
    return [{"hour": h, "value": counts.get(h, 0)} for h in (hours or HOURS)]


def busiest(q, p: Period, vendor_id: str | None = None) -> dict:
    """Orders by weekday and by every hour of the day, and the busiest of each."""
    where, params = _orders_where(p, vendor_id=vendor_id)
    local = local_sql("o.created_at")
    hours = q(f"SELECT HOUR({local}) AS h, COUNT(*) AS n FROM orders o WHERE {where} GROUP BY h ORDER BY h",
              (tz_offset(), *params))
    days = q(f"SELECT WEEKDAY({local}) AS d, COUNT(*) AS n FROM orders o WHERE {where} GROUP BY d ORDER BY d",
             (tz_offset(), *params))
    hour_counts = {int(r["h"]): int(r["n"]) for r in hours}
    day_counts = {int(r["d"]): int(r["n"]) for r in days}
    peak_hour = max(hour_counts, key=lambda h: (hour_counts[h], -h)) if hour_counts else None
    peak_day = max(day_counts, key=lambda d: (day_counts[d], -d)) if day_counts else None
    return {
        "byHour": [{"hour": f"{h:02d}", "value": hour_counts.get(h, 0)} for h in range(24)],
        "byWeekday": [{"day": WEEKDAYS[d], "value": day_counts.get(d, 0)} for d in range(7)],
        "peakHour": f"{peak_hour:02d}" if peak_hour is not None else None,
        "peakDay": WEEKDAYS[peak_day] if peak_day is not None else None,
    }


def kitchen_times(q, p: Period, vendor_id: str | None = None) -> dict:
    """Average accept, prep and total (placed -> delivered) times, plus prep against the menu's estimate."""
    where, params = _orders_where(p, vendor_id=vendor_id)
    r = q(f"""SELECT AVG(TIMESTAMPDIFF(SECOND, o.created_at, h.accepted)) AS accept_s,
                     COUNT(h.accepted) AS accepted_n,
                     AVG(TIMESTAMPDIFF(SECOND, h.accepted, h.ready)) AS prep_s,
                     COUNT(CASE WHEN h.accepted IS NOT NULL AND h.ready IS NOT NULL THEN 1 END) AS prep_n,
                     AVG(CASE WHEN h.accepted IS NOT NULL AND h.ready IS NOT NULL THEN quoted.mins END) AS quoted_m,
                     SUM(CASE WHEN h.accepted IS NOT NULL AND h.ready IS NOT NULL
                              AND TIMESTAMPDIFF(SECOND, h.accepted, h.ready) <= quoted.mins * 60 THEN 1 ELSE 0 END) AS on_quote,
                     AVG(TIMESTAMPDIFF(SECOND, o.created_at, h.delivered)) AS total_s
              FROM orders o
              JOIN (SELECT order_id,
                           MIN(CASE WHEN status = 'accepted' THEN at END) AS accepted,
                           MIN(CASE WHEN status = 'ready' THEN at END) AS ready,
                           MIN(CASE WHEN status = 'delivered' THEN at END) AS delivered
                    FROM order_status_history GROUP BY order_id) h ON h.order_id = o.id
              LEFT JOIN (SELECT l.order_id, MAX(m.prep_max) AS mins FROM order_lines l
                         JOIN menu_items m ON m.id = l.item_id GROUP BY l.order_id) quoted ON quoted.order_id = o.id
              WHERE {where}""", params)[0]
    prep_n = int(r["prep_n"] or 0)
    return {
        "avgAcceptMinutes": _minutes(r["accept_s"]),
        "avgPrepMinutes": _minutes(r["prep_s"]),
        "avgQuotedPrepMinutes": _avg(r["quoted_m"]),
        "withinQuotedRate": _rate(r["on_quote"] or 0, prep_n),
        "avgPlacedToDeliveredMinutes": _minutes(r["total_s"]),
        "ordersTimed": prep_n,
    }


def delivery_times(q, p: Period, vendor_id: str | None = None, courier_id: str | None = None) -> dict:
    """Rider times on delivered jobs whose order is in the period."""
    target = delivery_target(q)
    where, params = _orders_where(p, vendor_id=vendor_id)
    if courier_id:
        where += " AND j.courier_id = %s"
        params += (courier_id,)
    r = q(f"""SELECT COUNT(*) AS n,
                     AVG(TIMESTAMPDIFF(SECOND, j.accepted_at, j.completed_at)) AS deliver_s,
                     AVG(TIMESTAMPDIFF(SECOND, j.picked_at, j.completed_at)) AS trip_s,
                     SUM(TIMESTAMPDIFF(SECOND, j.accepted_at, j.completed_at) <= %s * 60) AS on_time,
                     COUNT(j.accepted_at) AS timed
              FROM courier_jobs j JOIN orders o ON o.id = j.order_id
              WHERE j.status = 'delivered' AND {where}""", (target, *params))[0]
    return {
        "deliveries": int(r["n"] or 0),
        "avgDeliveryMinutes": _minutes(r["deliver_s"]),
        "avgTripMinutes": _minutes(r["trip_s"]),
        "onTimeRate": _rate(r["on_time"] or 0, int(r["timed"] or 0)),
        "targetMinutes": target,
    }


def delivery_target(q) -> int:
    row = q("SELECT * FROM platform_settings WHERE id = 1")
    return int((row[0] if row else {}).get("delivery_target_minutes") or 30)


def _distribution(q, sql: str, params: tuple) -> dict:
    rows = q(sql, params)
    counts = {int(r["stars"]): int(r["n"]) for r in rows if r["stars"] is not None}
    n = sum(counts.values())
    avg = sum(s * c for s, c in counts.items()) / n if n else None
    return {"average": _avg(avg), "count": n, "stars": [counts.get(s, 0) for s in (1, 2, 3, 4, 5)]}


def ratings(q, p: Period, vendor_id: str | None = None, courier_id: str | None = None) -> dict:
    """Food (reviews), cleanliness and delivery ratings given in the period, with 1-5 star counts."""
    rw, rp = p.where("r.created_at")
    sw, sp = p.where("s.created_at")
    if vendor_id:
        rw += " AND m.vendor_id = %s"
        rp += (vendor_id,)
        sw += " AND s.vendor_id = %s"
        sp += (vendor_id,)
    if courier_id:
        sw += " AND s.courier_id = %s"
        sp += (courier_id,)
    out = {
        "cleanliness": _distribution(q, f"SELECT s.cleanliness_rating AS stars, COUNT(*) AS n FROM service_ratings s "
                                        f"WHERE s.cleanliness_rating IS NOT NULL AND {sw} GROUP BY stars", sp),
        "delivery": _distribution(q, f"SELECT s.delivery_rating AS stars, COUNT(*) AS n FROM service_ratings s "
                                     f"WHERE s.delivery_rating IS NOT NULL AND {sw} GROUP BY stars", sp),
    }
    if not courier_id:
        out["food"] = _distribution(q, f"SELECT r.rating AS stars, COUNT(*) AS n FROM reviews r JOIN menu_items m ON m.id = r.item_id "
                                       f"WHERE {rw} GROUP BY stars", rp)
    return out


def top_items(q, p: Period, vendor_id: str | None = None, limit: int = 10) -> list[dict]:
    where, params = _orders_where(p, vendor_id=vendor_id)
    rows = q(f"""SELECT l.item_id, m.name, m.category, v.name AS vendor_name, SUM(l.qty) AS qty,
                        SUM(l.qty * l.unit_price) AS revenue, COUNT(DISTINCT o.id) AS orders
                 FROM order_lines l JOIN orders o ON o.id = l.order_id
                 JOIN menu_items m ON m.id = l.item_id JOIN vendors v ON v.id = m.vendor_id
                 WHERE o.status <> 'cancelled' AND {where}
                 GROUP BY l.item_id, m.name, m.category, v.name
                 ORDER BY qty DESC, revenue DESC, l.item_id LIMIT %s""", (*params, limit))
    return [{"itemId": r["item_id"], "name": r["name"], "category": r["category"], "vendorName": r["vendor_name"],
             "qty": int(r["qty"]), "orders": int(r["orders"]), "revenue": money(r["revenue"])} for r in rows]


def top_categories(q, p: Period, vendor_id: str | None = None) -> list[dict]:
    where, params = _orders_where(p, vendor_id=vendor_id)
    rows = q(f"""SELECT m.category, SUM(l.qty) AS qty, SUM(l.qty * l.unit_price) AS revenue, COUNT(DISTINCT o.id) AS orders
                 FROM order_lines l JOIN orders o ON o.id = l.order_id JOIN menu_items m ON m.id = l.item_id
                 WHERE o.status <> 'cancelled' AND {where}
                 GROUP BY m.category ORDER BY revenue DESC, qty DESC, m.category""", params)
    return [{"category": r["category"], "qty": int(r["qty"]), "orders": int(r["orders"]), "revenue": money(r["revenue"])}
            for r in rows]


def cancellations(q, p: Period, vendor_id: str | None = None) -> dict:
    """Cancelled orders by reason (as written, most common first) and by who cancelled."""
    where, params = _orders_where(p, vendor_id=vendor_id)
    reasons = q(f"""SELECT COALESCE(NULLIF(TRIM(o.cancel_reason), ''), 'No reason given') AS reason, COUNT(*) AS n
                    FROM orders o WHERE o.status = 'cancelled' AND {where}
                    GROUP BY reason ORDER BY n DESC, reason LIMIT 10""", params)
    who = q(f"""SELECT COALESCE(h.actor_role, 'unknown') AS role, COUNT(*) AS n FROM orders o
                JOIN order_status_history h ON h.order_id = o.id AND h.status = 'cancelled'
                WHERE o.status = 'cancelled' AND {where} GROUP BY role ORDER BY n DESC, role""", params)
    total = q(f"SELECT COUNT(*) AS n FROM orders o WHERE o.status = 'cancelled' AND {where}", params)[0]["n"]
    return {"total": int(total), "reasons": [{"reason": r["reason"], "count": int(r["n"])} for r in reasons],
            "byWho": [{"role": r["role"], "count": int(r["n"])} for r in who]}


def customers(q, p: Period) -> dict:
    """Customers who ordered in the period, split into first-time and returning."""
    where, params = _orders_where(p)
    before = "first.first_at < %s" if p.start is not None else "FALSE"
    r = q(f"""SELECT COUNT(*) AS active, SUM({before}) AS returning_n
              FROM (SELECT DISTINCT o.customer_id FROM orders o WHERE {where}) a
              JOIN (SELECT customer_id, MIN(created_at) AS first_at FROM orders GROUP BY customer_id) first
                ON first.customer_id = a.customer_id""", (*((p.start,) if p.start is not None else ()), *params))[0]
    active = int(r["active"] or 0)
    returning = int(r["returning_n"] or 0)
    return {"active": active, "new": active - returning, "returning": returning,
            "returningRate": _rate(returning, active)}


def ratings_by_vendor(q, p: Period) -> list[dict]:
    rw, rp = p.where("r.created_at")
    sw, sp = p.where("s.created_at")
    ow, op = _orders_where(p)
    rows = q(f"""SELECT v.id, v.name,
                        f.avg AS food, COALESCE(f.n, 0) AS food_n,
                        s.clean AS clean, COALESCE(s.clean_n, 0) AS clean_n,
                        s.deliv AS deliv, COALESCE(s.deliv_n, 0) AS deliv_n,
                        COALESCE(o.n, 0) AS orders
                 FROM vendors v
                 LEFT JOIN (SELECT m.vendor_id, AVG(r.rating) AS avg, COUNT(*) AS n FROM reviews r
                            JOIN menu_items m ON m.id = r.item_id WHERE {rw} GROUP BY m.vendor_id) f ON f.vendor_id = v.id
                 LEFT JOIN (SELECT s.vendor_id, AVG(s.cleanliness_rating) AS clean, COUNT(s.cleanliness_rating) AS clean_n,
                                   AVG(s.delivery_rating) AS deliv, COUNT(s.delivery_rating) AS deliv_n
                            FROM service_ratings s WHERE {sw} GROUP BY s.vendor_id) s ON s.vendor_id = v.id
                 LEFT JOIN (SELECT o.vendor_id, COUNT(*) AS n FROM orders o WHERE {ow} GROUP BY o.vendor_id) o
                        ON o.vendor_id = v.id
                 ORDER BY v.name""", (*rp, *sp, *op))
    return [{"vendorId": r["id"], "name": r["name"], "orders": int(r["orders"]),
             "foodRating": _avg(r["food"]), "foodCount": int(r["food_n"]),
             "cleanlinessRating": _avg(r["clean"]), "cleanlinessCount": int(r["clean_n"]),
             "deliveryRating": _avg(r["deliv"]), "deliveryCount": int(r["deliv_n"])} for r in rows]


def by_vendor(q, p: Period) -> list[dict]:
    """Revenue and order count per cafeteria (orders that weren't cancelled), highest first."""
    where, params = _orders_where(p)
    rows = q(f"""SELECT v.id, v.name, COUNT(o.id) AS n, COALESCE(SUM(o.total), 0) AS revenue
                 FROM vendors v LEFT JOIN orders o ON o.vendor_id = v.id AND o.status <> 'cancelled' AND {where}
                 GROUP BY v.id, v.name ORDER BY revenue DESC, v.name""", params)
    return [{"name": r["name"], "revenue": money(r["revenue"]), "orders": int(r["n"])} for r in rows]


# ---------------------------------------------------------------- cafeteria stock
def stock(q, p: Period, vendor_id: str) -> dict:
    """Per item: sold, returned by cancels, restocked, wasted, sell-through and days of stock left."""
    mw, mp = p.where("mv.created_at")
    rows = q(f"""SELECT m.id, m.name, m.stock,
                        COALESCE(SUM(CASE WHEN mv.reason = 'sale' THEN -mv.change_qty END), 0) AS sold,
                        COALESCE(SUM(CASE WHEN mv.reason = 'cancel' THEN mv.change_qty END), 0) AS returned,
                        COALESCE(SUM(CASE WHEN mv.reason IN ('restock', 'adjustment', 'opening') AND mv.change_qty > 0
                                          THEN mv.change_qty END), 0) AS added,
                        COALESCE(SUM(CASE WHEN mv.reason = 'waste' THEN -mv.change_qty END), 0) AS wasted,
                        COALESCE(SUM(CASE WHEN mv.reason IN ('adjustment', 'opening') AND mv.change_qty < 0
                                          THEN -mv.change_qty END), 0) AS taken_off,
                        COALESCE(SUM(mv.change_qty), 0) AS net
                 FROM menu_items m LEFT JOIN inventory_movements mv ON mv.item_id = m.id AND {mw}
                 WHERE m.vendor_id = %s GROUP BY m.id, m.name, m.stock ORDER BY m.name""", (*mp, vendor_id))
    days = max(1, (p.last_day - p.first_day).days + 1) if p.first_day else None
    items, sold_all, wasted_all = [], 0, 0
    for r in rows:
        sold = max(0, int(r["sold"]) - int(r["returned"]))
        start_stock = int(r["stock"]) - int(r["net"])
        on_hand = start_stock + int(r["added"])
        per_day = sold / days if days else None
        items.append({
            "itemId": r["id"], "name": r["name"], "stock": int(r["stock"]), "sold": sold, "restocked": int(r["added"]),
            "wasted": int(r["wasted"]), "adjustedDown": int(r["taken_off"]),
            "sellThrough": _rate(sold, on_hand) if on_hand > 0 else None,
            "daysOfStockLeft": round(int(r["stock"]) / per_day, 1) if per_day else None,
        })
        sold_all += sold
        wasted_all += int(r["wasted"])
    items.sort(key=lambda i: (-i["sold"], i["name"]))
    return {"items": items, "sold": sold_all, "wasted": wasted_all, "wasteRate": _rate(wasted_all, sold_all + wasted_all)}


# ---------------------------------------------------------------- riders
def courier_rows(q, p: Period, courier_id: str | None = None) -> list[dict]:
    """Performance per approved rider (or one rider), for the rider's own page and the admin leaderboard."""
    target = delivery_target(q)
    jw, jp = p.where("j.completed_at")
    ow, op = p.where("x.created_at")
    sw, sp = p.where("s.created_at")
    who = "AND u.id = %s" if courier_id else "AND u.verification_status = 'approved'"
    rows = q(f"""SELECT u.id, u.name, u.is_online, u.status,
                        COALESCE(d.n, 0) AS deliveries, COALESCE(d.earned, 0) AS earned,
                        d.deliver_s, d.trip_s, COALESCE(d.on_time, 0) AS on_time, COALESCE(d.timed, 0) AS timed,
                        COALESCE(x.accepted, 0) AS accepted, COALESCE(x.declined, 0) AS declined,
                        COALESCE(x.released, 0) AS released, COALESCE(x.expired, 0) AS expired,
                        s.avg AS rating, COALESCE(s.n, 0) AS rating_n
                 FROM users u
                 LEFT JOIN (SELECT j.courier_id, COUNT(*) AS n, SUM(j.payout) AS earned,
                                   AVG(TIMESTAMPDIFF(SECOND, j.accepted_at, j.completed_at)) AS deliver_s,
                                   AVG(TIMESTAMPDIFF(SECOND, j.picked_at, j.completed_at)) AS trip_s,
                                   SUM(TIMESTAMPDIFF(SECOND, j.accepted_at, j.completed_at) <= %s * 60) AS on_time,
                                   COUNT(j.accepted_at) AS timed
                            FROM courier_jobs j WHERE j.status = 'delivered' AND {jw} GROUP BY j.courier_id) d
                        ON d.courier_id = u.id
                 LEFT JOIN (SELECT x.courier_id, SUM(x.response = 'accepted') AS accepted,
                                   SUM(x.response = 'declined') AS declined, SUM(x.response = 'released') AS released,
                                   SUM(x.response = 'expired') AS expired
                            FROM job_offers x WHERE {ow} GROUP BY x.courier_id) x ON x.courier_id = u.id
                 LEFT JOIN (SELECT s.courier_id, AVG(s.delivery_rating) AS avg, COUNT(s.delivery_rating) AS n
                            FROM service_ratings s WHERE s.delivery_rating IS NOT NULL AND {sw} GROUP BY s.courier_id) s
                        ON s.courier_id = u.id
                 WHERE u.role = 'courier' {who}
                 ORDER BY u.name""", (target, *jp, *op, *sp, *((courier_id,) if courier_id else ())))
    out = []
    for r in rows:
        # A delivery request left unanswered until it expired counts like a decline.
        answered = int(r["accepted"]) + int(r["declined"]) + int(r["expired"])
        out.append({
            "courierId": r["id"], "name": r["name"], "online": bool(r["is_online"]), "status": r["status"],
            "deliveries": int(r["deliveries"]), "earnings": money(r["earned"]),
            "avgDeliveryMinutes": _minutes(r["deliver_s"]), "avgTripMinutes": _minutes(r["trip_s"]),
            "onTimeRate": _rate(r["on_time"], int(r["timed"])), "targetMinutes": target,
            "accepted": int(r["accepted"]), "declined": int(r["declined"]), "released": int(r["released"]),
            "expired": int(r["expired"]),
            "acceptanceRate": _rate(r["accepted"], answered),
            "deliveryRating": _avg(r["rating"]), "deliveryRatingCount": int(r["rating_n"]),
        })
    return out


def rank_couriers(rows: list[dict], sort: str = "deliveries") -> list[dict]:
    keys = {
        "deliveries": lambda r: (-r["deliveries"], -(r["onTimeRate"] or 0), r["name"]),
        "onTime": lambda r: (-(r["onTimeRate"] if r["onTimeRate"] is not None else -1), -r["deliveries"], r["name"]),
        "rating": lambda r: (-(r["deliveryRating"] or 0), -r["deliveryRatingCount"], r["name"]),
        "speed": lambda r: (r["avgDeliveryMinutes"] if r["avgDeliveryMinutes"] is not None else 1e9, -r["deliveries"], r["name"]),
        "acceptance": lambda r: (-(r["acceptanceRate"] if r["acceptanceRate"] is not None else -1), -r["deliveries"], r["name"]),
        "earnings": lambda r: (-r["earnings"], r["name"]),
    }
    ranked = sorted(rows, key=keys.get(sort, keys["deliveries"]))
    return [{**r, "rank": i + 1} for i, r in enumerate(ranked)]


# ---------------------------------------------------------------- advanced (Phase 10)
def previous(p: Period) -> Period | None:
    """The period of the same length just before `p` (None for "all time")."""
    if p.first_day is None:
        return None
    from listing import _utc

    days = (p.last_day - p.first_day).days + 1
    first = p.first_day - timedelta(days=days)
    last = p.first_day - timedelta(days=1)
    return Period(_utc(first), _utc(p.first_day), first, last)


def change(now_value, before_value) -> float | None:
    """Relative change from the previous period (0.25 = +25%); None when there is no base."""
    if before_value in (None, 0) or now_value is None:
        return None
    return round((float(now_value) - float(before_value)) / float(before_value), 3)


def compare(q, p: Period, vendor_id: str | None = None) -> dict | None:
    """Headline numbers for the previous period of the same length, and the change."""
    prev = previous(p)
    if prev is None:
        return None
    now_t, then_t = totals(q, p, vendor_id), totals(q, prev, vendor_id)
    keys = ("orders", "delivered", "cancelled", "revenue", "foodSales", "averageOrder")
    out = {"period": prev.json(), "totals": {k: then_t[k] for k in keys},
           "change": {k: change(now_t[k], then_t[k]) for k in keys}}
    if vendor_id is None:
        now_c, then_c = customers(q, p), customers(q, prev)
        out["activeCustomers"] = then_c["active"]
        out["change"]["activeCustomers"] = change(now_c["active"], then_c["active"])
    return out


def registrations(q, p: Period) -> dict:
    """Accounts: everyone registered, and new sign-ups in the period, by role."""
    where, params = p.where("u.created_at")
    rows = q(f"""SELECT u.role, COUNT(*) AS total, SUM({where}) AS new_n,
                        SUM(u.verification_status = 'approved' AND u.status = 'active') AS active_n
                 FROM users u WHERE u.role <> 'admin' GROUP BY u.role""", params)
    by = {r["role"]: r for r in rows}
    return {role: {"total": int((by.get(role) or {}).get("total") or 0), "new": int((by.get(role) or {}).get("new_n") or 0),
                   "approved": int((by.get(role) or {}).get("active_n") or 0)}
            for role in ("customer", "courier", "cafeteria")}


def retention(q, p: Period) -> dict:
    """Repeat ordering in the period, and how many of the previous period's customers came back."""
    where, params = _orders_where(p)
    r = q(f"""SELECT COUNT(*) AS customers, SUM(n >= 2) AS repeaters, COALESCE(SUM(n), 0) AS orders
              FROM (SELECT o.customer_id, COUNT(*) AS n FROM orders o WHERE o.status <> 'cancelled' AND {where}
                    GROUP BY o.customer_id) x""", params)[0]
    out = {"customers": int(r["customers"] or 0), "repeatCustomers": int(r["repeaters"] or 0),
           "repeatRate": _rate(r["repeaters"] or 0, int(r["customers"] or 0)),
           "ordersPerCustomer": _avg(float(r["orders"]) / int(r["customers"]), 2) if r["customers"] else None,
           "retained": None, "retentionRate": None}
    prev = previous(p)
    if prev is not None:
        pw, pp = _orders_where(prev, "a")
        cw, cp = _orders_where(p, "b")
        row = q(f"""SELECT COUNT(DISTINCT a.customer_id) AS before_n,
                           COUNT(DISTINCT IF(EXISTS (SELECT 1 FROM orders b WHERE b.customer_id = a.customer_id
                                                      AND b.status <> 'cancelled' AND {cw}), a.customer_id, NULL)) AS kept
                    FROM orders a WHERE a.status <> 'cancelled' AND {pw}""", (*cp, *pp))[0]
        out["retained"] = int(row["kept"] or 0)
        out["retentionRate"] = _rate(row["kept"] or 0, int(row["before_n"] or 0))
    return out


def riders_overview(q, p: Period) -> dict:
    """Riders now (online, free, sharing a fresh location) and in the period (active, pickup and trip times,
    completion rate)."""
    from common import has_column, utcnow

    now = q("""SELECT COUNT(*) AS approved, SUM(u.is_online) AS online,
                      SUM(u.is_online AND NOT EXISTS (SELECT 1 FROM courier_jobs j WHERE j.courier_id = u.id
                                                       AND j.status IN ('accepted', 'picked'))) AS available
               FROM users u WHERE u.role = 'courier' AND u.verification_status = 'approved' AND u.status = 'active'""")[0]
    located = 0
    if has_column("courier_jobs", "offered_to"):
        located = q("""SELECT COUNT(*) AS n FROM rider_presence p JOIN users u ON u.id = p.courier_id
                       WHERE u.is_online AND p.received_at >= %s""", (utcnow() - timedelta(minutes=2),))[0]["n"]
    jw, jp = p.where("j.accepted_at")
    r = q(f"""SELECT COUNT(DISTINCT IF(j.status = 'delivered', j.courier_id, NULL)) AS active,
                     SUM(j.status = 'delivered') AS completed,
                     COUNT(*) AS taken,
                     AVG(IF(j.picked_at IS NOT NULL, TIMESTAMPDIFF(SECOND, j.accepted_at, j.picked_at), NULL)) AS pickup_s,
                     AVG(IF(j.status = 'delivered', TIMESTAMPDIFF(SECOND, j.picked_at, j.completed_at), NULL)) AS trip_s
              FROM courier_jobs j WHERE j.accepted_at IS NOT NULL AND j.courier_id IS NOT NULL AND {jw}""", jp)[0]
    ow, op = p.where("x.created_at")
    o = q(f"""SELECT SUM(x.response = 'offered') AS offered, SUM(x.response = 'accepted') AS accepted,
                     SUM(x.response = 'assigned') AS assigned, SUM(x.response = 'expired') AS expired,
                     SUM(x.response = 'declined') AS declined, SUM(x.response = 'released') AS released
              FROM job_offers x WHERE {ow}""", op)[0]
    answered = int(o["accepted"] or 0) + int(o["declined"] or 0) + int(o["expired"] or 0)
    return {
        "approved": int(now["approved"] or 0), "onlineNow": int(now["online"] or 0),
        "availableNow": int(now["available"] or 0), "sharingLocationNow": int(located),
        "activeInPeriod": int(r["active"] or 0), "completed": int(r["completed"] or 0),
        "completionRate": _rate(r["completed"] or 0, int(r["taken"] or 0)),
        "avgPickupMinutes": _minutes(r["pickup_s"]), "avgTripMinutes": _minutes(r["trip_s"]),
        "acceptanceRate": _rate(o["accepted"] or 0, answered),
        "offers": {k: int(o[k] or 0) for k in ("offered", "accepted", "assigned", "expired", "declined", "released")},
    }


def finance_overview(q, p: Period) -> dict:
    """Money in the period from the ledger and refund records, plus balances outstanding now."""
    from common import has_column

    tw, tp = p.where("t.created_at")
    led = q(f"""SELECT
                  COALESCE(SUM(IF(t.account_type = 'wallet' AND t.kind = 'topup' AND t.direction = 'credit', t.amount, 0)), 0) AS topups,
                  COALESCE(SUM(IF(t.account_type = 'wallet' AND t.kind = 'payment' AND t.direction = 'debit', t.amount, 0)), 0) AS wallet_spend,
                  COALESCE(SUM(IF(t.account_type = 'vendor' AND t.kind = 'vendor_earning', t.amount, 0)), 0) AS cafe_earned,
                  COALESCE(SUM(IF(t.account_type = 'wallet' AND t.kind IN ('rider_earning', 'rider_compensation')
                                  AND t.direction = 'credit', t.amount, 0)), 0) AS rider_wallet,
                  COALESCE(SUM(IF(t.account_type = 'vendor' AND t.kind = 'settlement', t.amount, 0)), 0) AS settled,
                  COUNT(*) AS rows_n, COALESCE(SUM(t.amount), 0) AS volume
                FROM financial_transactions t WHERE {tw}""", tp)[0]
    rw, rp = p.where("r.created_at")
    kind = "r.kind" if has_column("refunds", "kind") else "'cancellation'"
    ref = q(f"""SELECT COALESCE(SUM(IF(r.status = 'completed', r.amount, 0)), 0) AS done,
                       COALESCE(SUM(IF(r.status = 'completed' AND {kind} = 'complaint', r.amount, 0)), 0) AS complaint,
                       SUM(r.status = 'failed') AS failed_n
                FROM refunds r WHERE {rw}""", rp)[0]
    pending = q("SELECT COUNT(*) AS n, COALESCE(SUM(amount), 0) AS amt FROM refunds WHERE status = 'pending'")[0]
    bal = q("""SELECT COALESCE(SUM(IF(balance > 0, balance, 0)), 0) AS owed_to, COALESCE(SUM(IF(balance < 0, -balance, 0)), 0) AS owed_by
               FROM finance_accounts WHERE kind = 'vendor'""")[0]
    wallets = q("SELECT COALESCE(SUM(balance), 0) AS n FROM wallets")[0]["n"]
    ow, op = _orders_where(p)
    fees = q(f"""SELECT COALESCE(SUM(o.delivery_fee), 0) AS n FROM orders o
                 WHERE o.status = 'delivered' AND o.fulfillment = 'delivery' AND o.money_model = 'v2' AND {ow}""", op)[0]["n"] \
        if has_column("orders", "money_model") else 0
    payouts = q("SELECT COUNT(*) AS n, COALESCE(SUM(amount), 0) AS amt FROM payout_requests WHERE status = 'pending'")[0]
    return {
        "transactionVolume": money(led["volume"]), "ledgerRows": int(led["rows_n"] or 0),
        "walletTopups": money(led["topups"]), "walletSpend": money(led["wallet_spend"]),
        "cafeteriaEarnings": money(led["cafe_earned"]), "riderWalletEarnings": money(led["rider_wallet"]),
        "riderCashFees": money(fees), "settlementsPaid": money(led["settled"]),
        "refundsCompleted": money(ref["done"]), "complaintRefunds": money(ref["complaint"]),
        "refundsFailed": int(ref["failed_n"] or 0),
        "pendingRefunds": {"count": int(pending["n"] or 0), "amount": money(pending["amt"])},
        "pendingPayouts": {"count": int(payouts["n"] or 0), "amount": money(payouts["amt"])},
        "owedToCafeterias": money(bal["owed_to"]), "owedByCafeterias": money(bal["owed_by"]),
        "walletBalances": money(wallets),
    }


def complaints_overview(q, p: Period) -> dict | None:
    from common import has_column

    if not has_column("complaints", "category"):
        return None
    cw, cp = p.where("c.created_at")
    rows = q(f"SELECT c.status, c.category, COUNT(*) AS n FROM complaints c WHERE {cw} GROUP BY c.status, c.category", cp)
    by_status: dict[str, int] = {}
    by_cat: dict[str, int] = {}
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + int(r["n"])
        by_cat[r["category"]] = by_cat.get(r["category"], 0) + int(r["n"])
    t = q(f"""SELECT AVG(TIMESTAMPDIFF(SECOND, c.created_at, c.resolved_at)) AS s FROM complaints c
              WHERE c.resolved_at IS NOT NULL AND {cw}""", cp)[0]["s"]
    return {"total": sum(by_status.values()), "byStatus": by_status,
            "byCategory": sorted(({"category": k, "count": v} for k, v in by_cat.items()), key=lambda x: -x["count"]),
            "avgResolutionHours": None if t is None else round(float(t) / 3600, 1)}


def operations_now(q) -> dict:
    """Right now: orders waiting at each stage and delivery bottlenecks."""
    r = q("""SELECT SUM(status = 'placed') AS placed, SUM(status = 'accepted') AS accepted,
                    SUM(status = 'preparing') AS preparing, SUM(status = 'ready') AS ready,
                    SUM(status = 'out_for_delivery') AS on_the_way
             FROM orders WHERE status IN ('placed', 'accepted', 'preparing', 'ready', 'out_for_delivery')""")[0]
    waiting = q("""SELECT COUNT(*) AS n FROM courier_jobs j JOIN orders o ON o.id = j.order_id
                   WHERE j.status = 'open' AND o.status = 'ready'""")[0]["n"]
    open_jobs = q("SELECT COUNT(*) AS n FROM courier_jobs WHERE status = 'open'")[0]["n"]
    return {"placed": int(r["placed"] or 0), "accepted": int(r["accepted"] or 0), "preparing": int(r["preparing"] or 0),
            "ready": int(r["ready"] or 0), "onTheWay": int(r["on_the_way"] or 0),
            "openJobs": int(open_jobs), "readyWithoutRider": int(waiting)}


def summary_rows(data: dict) -> list[dict]:
    """The headline metrics as CSV rows: metric, value, previous, change."""
    t, prev = data["totals"], (data.get("compare") or {})
    rows = []
    for key, label in (("orders", "Orders"), ("delivered", "Delivered"), ("cancelled", "Cancelled"),
                       ("revenue", "Revenue (Rs)"), ("foodSales", "Food sales (Rs)"), ("averageOrder", "Average order (Rs)")):
        rows.append({"metric": label, "value": t[key], "previous": (prev.get("totals") or {}).get(key),
                     "change": (prev.get("change") or {}).get(key)})
    rows.append({"metric": "Active customers", "value": data["customers"]["active"],
                 "previous": prev.get("activeCustomers"), "change": (prev.get("change") or {}).get("activeCustomers")})
    for k, label in (("repeatRate", "Repeat customer rate"), ("retentionRate", "Retention from previous period")):
        rows.append({"metric": label, "value": data["retention"][k]})
    for k, label in (("onlineNow", "Riders online now"), ("availableNow", "Riders available now"),
                     ("completed", "Deliveries completed"), ("avgPickupMinutes", "Average pickup (min)"),
                     ("avgTripMinutes", "Average trip (min)"), ("acceptanceRate", "Rider acceptance rate"),
                     ("completionRate", "Delivery completion rate")):
        rows.append({"metric": label, "value": data["riders"][k]})
    f = data["finance"]
    for k, label in (("transactionVolume", "Ledger volume (Rs)"), ("walletTopups", "Wallet top-ups (Rs)"),
                     ("cafeteriaEarnings", "Cafeteria earnings (Rs)"), ("riderCashFees", "Rider cash fees (Rs)"),
                     ("refundsCompleted", "Refunds completed (Rs)"), ("complaintRefunds", "Complaint refunds (Rs)"),
                     ("owedToCafeterias", "Owed to cafeterias now (Rs)"), ("owedByCafeterias", "Owed by cafeterias now (Rs)")):
        rows.append({"metric": label, "value": f[k]})
    rows.append({"metric": "Pending refunds (Rs)", "value": f["pendingRefunds"]["amount"]})
    return rows
