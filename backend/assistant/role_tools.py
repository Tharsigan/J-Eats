"""Joe 2.0 read tools for riders, cafeterias and admins, plus the customer's cart, delivery options
and complaints. All read-only.

Two ways of reading, both as the signed-in user:

* bridge.call() runs an existing route with the user's own token (jobs board, kitchen orders,
  slots, my fee, complaints), so the route's own role checks and filters apply;
* analytics.py functions for numbers (SQL GROUP BY / SUM / AVG), with the cafeteria's own
  vendor_id from the user row. Gemini never writes SQL.

A tool may add to its result:
  "facts": {key: "formatted value"}  values Gemini may cite only as {{stat:key}} placeholders
  "_card": a ready card (stats, jobs, kitchen orders) built here from the same data; the
           service takes it out before the result goes to Gemini.
"""
from __future__ import annotations

from flask import g

import analytics
import catalog
import order_flow
from common import local_now, money, rs
from db import query, query_one
from listing import period
from order_views import orders_json

from . import bridge, redact

RANGES = ("today", "week", "month")
RANGE_LABEL = {"today": "Today", "week": "Last 7 days", "month": "Last 30 days"}


class ToolRefusal(Exception):
    """A reason the tool can't answer, returned to Gemini as {"error": ...}."""


def _range(a: dict, default: str = "today") -> str:
    r = a.get("range") or default
    return r if r in RANGES else default


def _period(rng: str):
    return period(args={"range": rng})


def _pct(v) -> str | None:
    return None if v is None else f"{round(float(v) * 100)}%"


def stats_card(title: str, rng: str | None, tiles: list[tuple[str, str]], lists: dict | None = None) -> dict:
    return {"kind": "stats", "id": title, "title": title, "range": RANGE_LABEL.get(rng or "", rng),
            "asOf": local_now().strftime("%d %b %H:%M"),
            "tiles": [{"label": label, "value": value} for label, value in tiles if value is not None],
            "lists": lists or {}}


# ---------------------------------------------------------------- customer
def get_cart(user, a):
    """The browser cart the widget sent with the message (ids and quantities only), priced from the database."""
    lines = getattr(g, "joe_cart", None) or []
    if not lines:
        return {"cart": [], "note": "The cart is empty."}, []
    ids = [l["itemId"] for l in lines]
    rows = {r["id"]: r for r in catalog.find_items(query, item_ids=ids, available_only=False, limit=20)}
    out, refs, subtotal = [], [], 0.0
    for l in lines:
        r = rows.get(l["itemId"])
        if not r:
            out.append({"itemId": l["itemId"], "problem": "No longer on the menu."})
            continue
        orderable = bool(r["available"]) and r["stock"] > 0 and bool(r.get("vendor_open", True))
        line_total = float(r["price"]) * l["quantity"]
        subtotal += line_total if orderable else 0
        entry = {"itemId": r["id"], "name": r["name"], "vendorName": r.get("vendor_name"), "qty": l["quantity"],
                 "unitPrice": money(r["price"]), "lineTotal": money(line_total), "orderableNow": orderable}
        if r["stock"] < l["quantity"]:
            entry["problem"] = f"Only {max(0, r['stock'])} left."
        out.append(entry)
        refs.append(("item", r["id"]))
    facts = {"cart_subtotal": rs(subtotal)}
    return {"cart": out, "subtotal": money(subtotal), "currency": "LKR", "facts": facts,
            "note": "Subtotal of food only. The rider fee (delivery) and any promo are worked out at checkout."}, \
        refs + [("stat", "cart_subtotal")]


def get_delivery_options(user, a):
    day = a.get("date")
    res = bridge.call("GET", "/api/slots", query={"date": day} if day else None)
    if not res.ok:
        raise ToolRefusal(res.error)
    st = bridge.call("GET", "/api/admin/settings")
    s = st.data if st.ok and isinstance(st.data, dict) else {}
    fee = s.get("myRiderFee")
    out = {
        "date": day or local_now().date().isoformat(),
        "slots": [{"id": x["id"], "label": x["label"], "available": x["available"], "hint": x["hint"]} for x in res.data],
        "orderingOpen": s.get("orderingOpen"),
        "cashCutoffHour": s.get("cashCutoffHour"),
        "paymentMethods": ["wallet", "cash"] + (["card"] if s.get("paymentGateway") in ("payhere", "simulated") else []),
        "myDeliveryFee": fee, "weather": s.get("weatherMode"), "currency": "LKR",
        "rules": ["Same-day orders at least 30 minutes before the slot; pre-orders and pay-at-the-cafeteria "
                  "deliveries at least 60 minutes.", "The delivery fee is paid to the rider in cash at the door.",
                  "Cash pickup closes at the cash cutoff hour for same-day orders."],
    }
    facts = {"my_delivery_fee": rs(fee)} if fee is not None else {}
    out["facts"] = facts
    return out, [("stat", k) for k in facts]


def get_my_complaints(user, a):
    res = bridge.call("GET", "/api/complaints/mine")
    if not res.ok:
        raise ToolRefusal(res.error)
    rows = res.data if isinstance(res.data, list) else res.data.get("complaints", []) if isinstance(res.data, dict) else []
    keep = ("id", "orderId", "category", "status", "createdAt", "updatedAt", "refundAmount", "response")
    return {"complaints": [{k: c.get(k) for k in keep if c.get(k) is not None} for c in rows[:5]]}, \
        [("order", c["orderId"]) for c in rows[:5] if c.get("orderId")]


# ---------------------------------------------------------------- rider
def _job_view(j: dict, me: str) -> dict:
    out = redact.trim_job(j)
    if j.get("offeredTo") == me:
        out["offeredToMe"] = True
        out["offerExpiresAt"] = j.get("offerExpiresAt")
    if j.get("cashFee") is not None:
        out["cashFee"] = j["cashFee"]
    if j.get("fit"):
        out["fit"] = j["fit"]
    return out


def _job_card(title: str, jobs: list[dict]) -> dict:
    return {"kind": "jobs", "id": title, "title": title, "href": "/courier/jobs",
            "jobs": [{"id": j["id"], "orderId": j.get("orderId"), "from": j.get("from"), "to": j.get("to"),
                      "status": j.get("status"), "distanceM": j.get("distanceM"), "cashFee": j.get("cashFee"),
                      "items": j.get("items"), "offeredToMe": j.get("offeredToMe", False)} for j in jobs[:5]]}


def get_available_jobs(user, a):
    res = bridge.call("GET", "/api/courier/jobs")
    if not res.ok:
        raise ToolRefusal(res.error)
    online = query_one("SELECT is_online FROM users WHERE id = %s", (user["id"],))
    jobs = [_job_view(j, user["id"]) for j in res.data if j.get("status") == "open"]
    out = {"online": bool(online and online.get("is_online", True)), "openJobs": jobs[:8], "count": len(jobs)}
    if not out["online"]:
        out["note"] = "The rider is Offline: open jobs show only while Online (switch on the rider Dashboard)."
    out["_card"] = _job_card("Jobs you can take", jobs)
    return out, [("job", j["id"]) for j in jobs[:8]]


def get_my_deliveries(user, a):
    res = bridge.call("GET", "/api/courier/jobs")
    if not res.ok:
        raise ToolRefusal(res.error)
    mine = [_job_view(j, user["id"]) for j in res.data
            if j.get("courierId") == user["id"] and j.get("status") in ("accepted", "picked")]
    out = {"activeDeliveries": mine, "count": len(mine)}
    plan = bridge.call("GET", "/api/courier/deliveries")
    if plan.ok and isinstance(plan.data, dict):
        out["capacity"] = plan.data.get("capacity")
    out["_card"] = _job_card("Your live deliveries", mine)
    return out, [("job", j["id"]) for j in mine]


def get_delivery_history(user, a):
    rows = query("""SELECT * FROM courier_jobs WHERE courier_id = %s AND status = 'delivered'
                    ORDER BY completed_at DESC LIMIT %s""", (user["id"], max(1, min(10, int(a.get("limit") or 5)))))
    from courier_views import jobs_json
    jobs = [redact.trim_job(j) for j in jobs_json(rows)]
    return {"delivered": jobs, "currency": "LKR"}, []


# ---------------------------------------------------------------- cafeteria
def _vendor_id(user) -> str:
    vid = user.get("vendor_id")
    if not vid:
        raise ToolRefusal("This cafeteria account is not linked to a cafeteria yet.")
    return vid


def _kitchen_order(o: dict) -> dict:
    return {"id": o["id"], "status": o["status"], "fulfillment": o.get("fulfillment"), "slot": o.get("slot"),
            "preOrder": o.get("preOrder"), "scheduledFor": o.get("scheduledFor"), "placedAt": o.get("placedAt"),
            "paymentStatus": o.get("paymentStatus"), "payment": o.get("payment"), "total": o.get("total"),
            "items": [{"name": l["name"], "qty": l["qty"], "spice": l.get("spice")} for l in o.get("lines", [])],
            "nextSteps": [], "pickupToken": o.get("pickupToken")}


def get_incoming_orders(user, a):
    vid = _vendor_id(user)
    status = a.get("status") or "active"
    statuses = order_flow.ACTIVE if status == "active" else (status,)
    ph = ", ".join(["%s"] * len(statuses))
    rows = query(f"""SELECT * FROM orders WHERE vendor_id = %s AND status IN ({ph})
                     ORDER BY FIELD(status, 'placed', 'accepted', 'preparing', 'ready', 'out_for_delivery'),
                              created_at LIMIT 12""", (vid, *statuses))
    orders = []
    for row, o in zip(rows, orders_json(rows)):
        k = _kitchen_order(o)
        k["nextSteps"] = order_flow.next_steps(row, "cafeteria")
        orders.append(k)
    card = {"kind": "kitchen", "id": "incoming", "title": "Orders in your kitchen", "href": "/cafeteria/orders",
            "orders": [{"id": o["id"], "status": o["status"], "fulfillment": o["fulfillment"], "slot": o["slot"],
                        "items": ", ".join(f"{i['qty']}× {i['name']}" for i in o["items"])[:120]} for o in orders[:6]]}
    return {"orders": orders, "count": len(orders), "_card": card}, [("kitchen_order", o["id"]) for o in orders]


def get_kitchen_order(user, a):
    vid = _vendor_id(user)
    row = query_one("SELECT * FROM orders WHERE id = %s AND vendor_id = %s", (a["order_id"].strip().upper(), vid))
    if not row:
        raise ToolRefusal("No order with that id was found at this cafeteria.")
    o = orders_json([row])[0]
    k = _kitchen_order(o)
    k["timeline"] = [{"status": t["status"], "at": t["at"]} for t in o.get("timeline", [])]
    k["notes"] = (row.get("notes") or "")[:200]
    k["nextSteps"] = order_flow.next_steps(row, "cafeteria")
    return k, [("kitchen_order", row["id"])]


def get_sales_summary(user, a):
    vid = _vendor_id(user)
    rng = _range(a)
    p = _period(rng)
    t = analytics.totals(query, p, vid)
    top = analytics.top_items(query, p, vid, limit=5)
    busy = analytics.busiest(query, p, vid)
    kitchen = analytics.kitchen_times(query, p, vid)
    facts = {"sales": rs(t["foodSales"]), "revenue": rs(t["revenue"]), "average_order": rs(t["averageOrder"])}
    out = {"range": rng, "orders": t["orders"], "delivered": t["delivered"], "cancelled": t["cancelled"],
           "active": t["active"], "foodSales": t["foodSales"], "averageOrder": t["averageOrder"],
           "cancellationRate": t["cancellationRate"],
           "topItems": [{"name": i["name"], "qty": i["qty"], "orders": i["orders"]} for i in top],
           "busiest": busy, "kitchenMinutes": kitchen, "facts": facts}
    out["_card"] = stats_card("Your sales", rng, [
        ("Orders", str(t["orders"])), ("Delivered", str(t["delivered"])), ("Food sales", facts["sales"]),
        ("Average order", facts["average_order"]), ("Cancelled", str(t["cancelled"]))],
        {"Top items": [f"{i['name']} · {i['qty']} sold" for i in top]})
    return out, [("stat", k) for k in facts]


def get_menu_status(user, a):
    vid = _vendor_id(user)
    rows = query("""SELECT id, name, category, price, stock, available, auto_hidden, low_stock_threshold
                    FROM menu_items WHERE vendor_id = %s ORDER BY category, name LIMIT 60""", (vid,))
    items = [{"id": r["id"], "name": r["name"], "category": r["category"], "price": money(r["price"]),
              "stock": int(r["stock"]), "onMenu": bool(r["available"]) and not r["auto_hidden"],
              "low": int(r["stock"]) <= int(r["low_stock_threshold"] or 0)} for r in rows]
    return {"items": items, "soldOut": [i["name"] for i in items if i["stock"] <= 0],
            "low": [i["name"] for i in items if i["low"] and i["stock"] > 0]}, [("item", i["id"]) for i in items[:20]]


# ---------------------------------------------------------------- admin
def get_platform_stats(user, a):
    rng = _range(a)
    p = _period(rng)
    t = analytics.totals(query, p)
    top = analytics.top_items(query, p, limit=5)
    cats = analytics.top_categories(query, p)[:5]
    vendors = analytics.by_vendor(query, p)
    cust = analytics.customers(query, p)
    facts = {"revenue": rs(t["revenue"]), "food_sales": rs(t["foodSales"]), "average_order": rs(t["averageOrder"]),
             "delivery_fees": rs(t["deliveryFees"]), "discounts": rs(t["discounts"])}
    out = {"range": rng, **{k: t[k] for k in ("orders", "delivered", "cancelled", "active", "cancellationRate")},
           "topItems": [{"name": i["name"], "vendor": i["vendorName"], "qty": i["qty"], "orders": i["orders"]} for i in top],
           "topCategories": [{"category": c["category"], "qty": c["qty"]} for c in cats],
           "byCafeteria": [{k: v for k, v in r.items() if k in ("name", "orders", "delivered", "cancelled")} for r in vendors],
           "customers": cust, "facts": facts}
    out["_card"] = stats_card("Platform activity", rng, [
        ("Orders", str(t["orders"])), ("Delivered", str(t["delivered"])), ("Active now", str(t["active"])),
        ("Cancelled", str(t["cancelled"])), ("Revenue", facts["revenue"]), ("Average order", facts["average_order"])],
        {"Most popular": [f"{i['name']} ({i['vendorName']}) · {i['qty']} sold" for i in top]})
    return out, [("stat", k) for k in facts]


def get_operations_now(user, a):
    ops = analytics.operations_now(query)
    out = {**ops}
    out["_card"] = stats_card("Right now", None, [
        ("Waiting to be accepted", str(ops["placed"])), ("Accepted", str(ops["accepted"])),
        ("Cooking", str(ops["preparing"])), ("Ready", str(ops["ready"])), ("On the way", str(ops["onTheWay"])),
        ("Ready without a rider", str(ops["readyWithoutRider"]))])
    return out, []


def get_delivery_stats(user, a):
    rng = _range(a, "week")
    p = _period(rng)
    d = analytics.delivery_times(query, p)
    riders = analytics.riders_overview(query, p)
    t = analytics.totals(query, p)
    out = {"range": rng, "deliveryTimes": d, "riders": riders, "deliveredOrders": t["delivered"]}
    tiles = [("Delivered orders", str(t["delivered"]))]
    for key, label in (("avgDeliveryMinutes", "Avg delivery (min)"), ("onTimeRate", "On time")):
        v = d.get(key) if isinstance(d, dict) else None
        if v is not None:
            tiles.append((label, _pct(v) if key == "onTimeRate" else str(v)))
    for key, label in (("activeInPeriod", "Active riders"), ("onlineNow", "Online now")):
        if isinstance(riders, dict) and riders.get(key) is not None:
            tiles.append((label, str(riders[key])))
    out["_card"] = stats_card("Deliveries", rng, tiles)
    return out, []


def get_operational_issues(user, a):
    from datetime import timedelta

    from common import utcnow
    now = utcnow()
    count = lambda sql, params=(): int((query_one(sql, params) or {}).get("n") or 0)  # noqa: E731
    issues = {
        "openComplaints": count("SELECT COUNT(*) AS n FROM complaints WHERE status IN ('open', 'investigating')"),
        "openDeliveryProblems": count("SELECT COUNT(*) AS n FROM delivery_problems WHERE status = 'open'"),
        "pendingFeeClaims": count("SELECT COUNT(*) AS n FROM rider_fee_claims WHERE status = 'open'"),
        "ordersWaitingOver15Min": count("SELECT COUNT(*) AS n FROM orders WHERE status = 'placed' AND created_at < %s",
                                        (now - timedelta(minutes=15),)),
        "readyWithoutRider": analytics.operations_now(query)["readyWithoutRider"],
        "soldOutItems": count("SELECT COUNT(*) AS n FROM menu_items WHERE stock <= 0 AND available = TRUE"),
        "pendingPayouts": count("SELECT COUNT(*) AS n FROM payout_requests WHERE status = 'pending'"),
        "pendingApprovals": count("""SELECT COUNT(*) AS n FROM verification_applications a JOIN users u ON u.id = a.user_id
                                     WHERE u.verification_status = 'pending' AND u.email_verified_at IS NOT NULL"""),
    }
    complaints = query("""SELECT category, COUNT(*) AS n FROM complaints WHERE created_at >= %s
                          GROUP BY category ORDER BY n DESC LIMIT 5""", (now - timedelta(days=30),))
    reasons = analytics.cancellations(query, _period("month"))["reasons"][:5]
    out = {"issues": issues, "complaintCategories30d": [{"category": r["category"], "count": int(r["n"])} for r in complaints],
           "cancelReasons30d": reasons}
    labels = {"openComplaints": "Open complaints", "openDeliveryProblems": "Delivery problems",
              "pendingFeeClaims": "Rider fee claims", "ordersWaitingOver15Min": "Orders waiting > 15 min",
              "readyWithoutRider": "Ready without a rider", "soldOutItems": "Sold-out items",
              "pendingPayouts": "Payouts to approve", "pendingApprovals": "Accounts to approve"}
    out["_card"] = stats_card("Things that need attention", None, [(labels[k], str(v)) for k, v in issues.items()],
                             {"Common complaints (30 days)": [f"{r['category'].replace('_', ' ')} · {r['n']}" for r in complaints],
                              "Cancel reasons (30 days)": [f"{r['reason']} · {r['count']}" for r in reasons]})
    return out, []


def get_user_activity(user, a):
    rng = _range(a, "week")
    p = _period(rng)
    reg = analytics.registrations(query, p)
    cust = analytics.customers(query, p)
    people = query_one("""SELECT SUM(role = 'customer' AND verification_status = 'approved') AS customers,
                                 SUM(role = 'courier' AND verification_status = 'approved') AS riders,
                                 SUM(role = 'cafeteria' AND verification_status = 'approved') AS cafeterias,
                                 SUM(verification_status = 'pending') AS pending FROM users""")
    people = {k: int(v or 0) for k, v in people.items()}
    out = {"range": rng, "registrations": reg, "customers": cust, "accounts": people}
    tiles = [("Customers", str(people["customers"])), ("Riders", str(people["riders"])),
             ("Cafeterias", str(people["cafeterias"])), ("Pending approval", str(people["pending"]))]
    for key, label in (("active", "Ordering customers"), ("new", "New customers"), ("returning", "Returning")):
        if isinstance(cust, dict) and cust.get(key) is not None:
            tiles.append((label, str(cust[key])))
    out["_card"] = stats_card("Users", rng, tiles)
    return out, []
