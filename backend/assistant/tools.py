"""The tools Gemini (and the deterministic router) may call.

Read tools change nothing. The prepare_* tools (Joe 2.0) store a proposal in ai_actions and
change nothing else either: the user confirms it on a card (actions.py).

Each tool runs as the signed-in user: identity comes from the `user` row passed
in by the service (from auth.current_user()), never from the model's
arguments. Arguments are checked against the declared schema first; unknown
tools or arguments are refused, not run.

A tool returns (result for Gemini, refs seen). Refs are (kind, id) pairs the
answer is later allowed to point at; the answer contract (answer.py) re-reads
every one from the database before showing it.
"""
from __future__ import annotations

import catalog
import diet
import order_flow
import payments
from common import money, settings
from courier_views import courier_stats, jobs_json
from db import query, query_one
from kitchen_queue import live_queue, live_queues
from order_views import orders_json
from wallet_views import wallet_json

from flask import g

from . import actions, knowledge, recommend, redact, role_tools

Ref = tuple[str, str]


class ToolError(Exception):
    """Bad arguments or a refused call: the message goes back to Gemini as the tool's result."""


# ---------------------------------------------------------------- declarations
_S = {"type": "string"}
_N = {"type": "number"}
_I = {"type": "integer"}
_B = {"type": "boolean"}
_SA = {"type": "array", "items": {"type": "string"}}

DECLARATIONS: dict[str, dict] = {
    "search_help": {
        "description": "Search the J-Eats help knowledge base (how the app works, accounts, ordering, payments, wallet, "
                       "refunds, delivery, riders, support, policies). Always write the query in English, even when "
                       "the user writes in Tamil or Sinhala.",
        "parameters": {"type": "object", "properties": {
            "query": {**_S, "description": "English search words"},
            "category": {**_S, "description": "Optional knowledge category id",
                         "enum": ["general", "accounts", "food", "cafeterias", "ordering", "tracking", "payments",
                                  "wallet", "refunds", "delivery", "riders", "support", "troubleshooting", "policies",
                                  "complaints", "rider-dashboard", "cafeteria-dashboard", "admin-dashboard",
                                  "joe"]},
        }, "required": ["query"]},
    },
    "search_menu": {
        "description": "Find food that can be ordered right now (in stock, at an open cafeteria). Prices are in LKR.",
        "parameters": {"type": "object", "properties": {
            "text": {**_S, "description": "Words to match in the name, category or description (English)"},
            "category": {**_S, "description": "Exact menu category, e.g. 'Rice & Curry'"},
            "max_price": {**_N, "description": "Highest price in LKR"},
            "diet_tags": {**_SA, "description": "Dietary label ids the food must meet, e.g. vegetarian, vegan, halal"},
            "vendor_id": {**_S, "description": "Only this cafeteria"},
            "sort": {**_S, "enum": ["price_asc", "price_desc", "rating", "name"]},
            "limit": {**_I, "description": "1 to 8"},
        }},
    },
    "recommend_food": {
        "description": "Recommend food the user can order now, ranked by J-Eats. Use for 'what should I eat', "
                       "'recommend', budget or diet based suggestions. Applies the user's saved dietary preferences "
                       "unless use_saved_preferences is false.",
        "parameters": {"type": "object", "properties": {
            "budget_max": {**_N, "description": "Most the user wants to pay in LKR"},
            "diet_tags": _SA,
            "categories": _SA,
            "vendor_id": _S,
            "fulfillment": {**_S, "enum": ["pickup", "delivery"]},
            "text": {**_S, "description": "Extra wish in English, e.g. 'spicy', 'rice', 'drink'"},
            "use_saved_preferences": _B,
            "use_my_history": _B,
            "limit": _I,
        }},
    },
    "get_menu_items": {
        "description": "Current details (price, availability) of menu items by id, e.g. items shown earlier.",
        "parameters": {"type": "object", "properties": {"item_ids": _SA}, "required": ["item_ids"]},
    },
    "list_cafeterias": {
        "description": "All campus cafeterias with location, open now, closing time, live queue and wait.",
        "parameters": {"type": "object", "properties": {}},
    },
    "list_dietary_labels": {
        "description": "The dietary label ids and names J-Eats uses.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_platform_info": {
        "description": "Current J-Eats settings: delivery fee, rider fee, cash cutoff hour, whether ordering is open, "
                       "timeouts.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_my_orders": {
        "description": "The signed-in customer's recent orders, newest first.",
        "parameters": {"type": "object", "properties": {
            "status": {**_S, "enum": ["active", *order_flow.STATUSES]},
            "limit": {**_I, "description": "1 to 5"},
        }},
    },
    "get_my_order": {
        "description": "One of the signed-in customer's orders by id (like JE-1045), with timeline and queue position.",
        "parameters": {"type": "object", "properties": {"order_id": _S}, "required": ["order_id"]},
    },
    "check_cancellation": {
        "description": "Whether the signed-in customer may cancel one of their orders now, using J-Eats rules. "
                       "Does not cancel anything.",
        "parameters": {"type": "object", "properties": {"order_id": _S}, "required": ["order_id"]},
    },
    "get_my_wallet": {
        "description": "The signed-in user's wallet balance and recent transactions.",
        "parameters": {"type": "object", "properties": {"limit": {**_I, "description": "1 to 10"}}},
    },
    "get_payment_status": {
        "description": "Payment status for one of the signed-in user's orders (order_id) or card payments/top-ups (ref).",
        "parameters": {"type": "object", "properties": {"order_id": _S, "ref": _S}},
    },
    "get_my_preferences": {
        "description": "The signed-in customer's saved dietary labels.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_my_active_job": {
        "description": "The signed-in rider's current delivery job.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_my_earnings": {
        "description": "The signed-in rider's earnings today and this week, balance and pending payout.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_my_kitchen_summary": {
        "description": "For cafeteria staff: today's orders at their cafeteria by status, queue, and low-stock items.",
        "parameters": {"type": "object", "properties": {}},
    },
    # ---------------- Joe 2.0: customer
    "get_cart": {
        "description": "The user's current cart (sent by the app with the message), re-priced from the database, "
                       "with the food subtotal. Use for 'what is in my cart' or 'check my total'.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_delivery_options": {
        "description": "Time slots for a day (available or not, with hints), the user's own delivery (rider) fee, "
                       "payment methods that work now, and the cash cutoff hour.",
        "parameters": {"type": "object", "properties": {"date": {**_S, "description": "YYYY-MM-DD, default today"}}},
    },
    "get_my_complaints": {
        "description": "The customer's problem reports (complaints) and their status.",
        "parameters": {"type": "object", "properties": {}},
    },
    "prepare_order": {
        "description": "Prepare an order for the customer to confirm on a card. Does NOT place it. Use item ids from "
                       "search_menu/recommend_food. Leave out details the user hasn't given (slot, payment, "
                       "fulfillment, destination): the card lets them choose. J-Eats validates and prices everything.",
        "parameters": {"type": "object", "properties": {
            "items": {"type": "array", "items": {"type": "object", "properties": {
                "item_id": _S, "quantity": _I, "spice": {**_S, "enum": ["mild", "medium", "hot"]}},
                "required": ["item_id", "quantity"]}},
            "fulfillment": {**_S, "enum": ["pickup", "delivery"]},
            "slot": {**_S, "description": "A slot id like 12:30 from get_delivery_options"},
            "payment": {**_S, "enum": ["wallet", "cash", "card"]},
            "date": {**_S, "description": "YYYY-MM-DD for a pre-order on a later day"},
            "address_id": {**_S, "description": "A saved address id"},
            "drop_location_id": {**_S, "description": "A campus drop-off point id"},
            "destination": {**_S, "description": "Campus building or place as the user wrote it; J-Eats matches it to a campus building"},
        }, "required": ["items"]},
    },
    "prepare_add_to_cart": {
        "description": "Prepare adding food to the user's cart, for them to confirm on a card. Does NOT add it.",
        "parameters": {"type": "object", "properties": {
            "items": {"type": "array", "items": {"type": "object", "properties": {
                "item_id": _S, "quantity": _I, "spice": {**_S, "enum": ["mild", "medium", "hot"]}},
                "required": ["item_id", "quantity"]}}}, "required": ["items"]},
    },
    "prepare_complaint": {
        "description": "Prepare a problem report about one of the customer's own orders, for them to confirm. "
                       "Does NOT send it.",
        "parameters": {"type": "object", "properties": {
            "order_id": _S,
            "category": {**_S, "enum": list(actions.COMPLAINT_CATEGORIES)},
            "description": {**_S, "description": "What went wrong, in the user's words"},
        }, "required": ["order_id", "category"]},
    },
    # ---------------- Joe 2.0: rider
    "get_available_jobs": {
        "description": "For riders: open delivery jobs the rider can take now (only while Online), with pickup, "
                       "drop-off, distance and cash fee.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_my_deliveries": {
        "description": "For riders: the rider's accepted and picked-up deliveries and capacity.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_delivery_history": {
        "description": "For riders: recent completed deliveries.",
        "parameters": {"type": "object", "properties": {"limit": {**_I, "description": "1 to 10"}}},
    },
    "prepare_job_action": {
        "description": "For riders: prepare accepting, declining, handing back or marking a job picked up, for the "
                       "rider to confirm. Does NOT do it.",
        "parameters": {"type": "object", "properties": {
            "job_id": _S, "action": {**_S, "enum": list(actions.JOB_ACTIONS)},
            "pickup_token": {**_S, "description": "Counter number on the bag, only when J-Eats asks for it"},
        }, "required": ["job_id", "action"]},
    },
    # ---------------- Joe 2.0: cafeteria
    "get_incoming_orders": {
        "description": "For cafeteria staff: orders at their cafeteria (default: all active), oldest first, with "
                       "next kitchen steps.",
        "parameters": {"type": "object", "properties": {
            "status": {**_S, "enum": ["active", *order_flow.ACTIVE]}}},
    },
    "get_kitchen_order": {
        "description": "For cafeteria staff: one order at their cafeteria with items, notes and timeline.",
        "parameters": {"type": "object", "properties": {"order_id": _S}, "required": ["order_id"]},
    },
    "get_sales_summary": {
        "description": "For cafeteria staff: their orders, food sales, average order, top items, busiest hours and "
                       "kitchen times for a period. Money values are facts: cite them as {{stat:KEY}}.",
        "parameters": {"type": "object", "properties": {"range": {**_S, "enum": list(role_tools.RANGES)}}},
    },
    "get_menu_status": {
        "description": "For cafeteria staff: their menu with stock, sold-out and low-stock items.",
        "parameters": {"type": "object", "properties": {}},
    },
    "prepare_order_step": {
        "description": "For cafeteria staff: prepare moving one of their orders to its next kitchen step (accept, "
                       "start preparing, ready, handed over), for them to confirm. Does NOT do it.",
        "parameters": {"type": "object", "properties": {"order_id": _S}, "required": ["order_id"]},
    },
    # ---------------- Joe 2.0: admin
    "get_platform_stats": {
        "description": "For admins: orders, delivered, cancelled, active, revenue, average order, most popular items "
                       "and categories, per-cafeteria counts and customers for a period. Money values are facts: "
                       "cite them as {{stat:KEY}}.",
        "parameters": {"type": "object", "properties": {"range": {**_S, "enum": list(role_tools.RANGES)}}},
    },
    "get_operations_now": {
        "description": "For admins: orders waiting at each stage right now, open jobs and ready orders without a rider.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_delivery_stats": {
        "description": "For admins: delivery times, on-time rate and rider activity for a period.",
        "parameters": {"type": "object", "properties": {"range": {**_S, "enum": list(role_tools.RANGES)}}},
    },
    "get_operational_issues": {
        "description": "For admins: open complaints, delivery problems, fee claims, orders waiting too long, ready "
                       "orders without a rider, sold-out items, payouts and approvals waiting, common complaint "
                       "and cancellation reasons.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_user_activity": {
        "description": "For admins: accounts by role, pending approvals, new and returning ordering customers.",
        "parameters": {"type": "object", "properties": {"range": {**_S, "enum": list(role_tools.RANGES)}}},
    },
    "answer": {
        "description": "Give the final answer to the user. Always finish by calling this exactly once.",
        "parameters": {"type": "object", "properties": {
            "reply": {**_S, "description": "The answer text. Write prices, totals, balances, statuses and waits only "
                                          "as placeholders like {{price:ITEM_ID}}, {{status:ORDER_ID}}, {{balance}}."},
            "refs": {"type": "array", "description": "Items, orders and cafeterias to show as cards",
                     "items": {"type": "object", "properties": {
                         "kind": {**_S, "enum": ["item", "order", "vendor", "wallet", "payment", "action",
                                                 "stats", "jobs", "kitchen"]},
                         "id": _S}, "required": ["kind", "id"]}},
            "follow_ups": {**_SA, "description": "Up to 3 short follow-up questions the user might tap"},
            "language": {**_S, "description": "Language of the reply: en, ta or si", "enum": ["en", "ta", "si"]},
        }, "required": ["reply", "language"]},
    },
}

PUBLIC = ["search_help", "search_menu", "recommend_food", "get_menu_items", "list_cafeterias",
          "list_dietary_labels", "get_platform_info"]
ROLE_TOOLS = {
    "customer": PUBLIC + ["get_my_orders", "get_my_order", "check_cancellation", "get_my_wallet",
                          "get_payment_status", "get_my_preferences", "get_cart", "get_delivery_options",
                          "get_my_complaints", "prepare_order", "prepare_add_to_cart", "prepare_complaint"],
    "courier": PUBLIC + ["get_my_wallet", "get_payment_status", "get_my_active_job", "get_my_earnings",
                         "get_available_jobs", "get_my_deliveries", "get_delivery_history", "prepare_job_action"],
    "cafeteria": PUBLIC + ["get_my_kitchen_summary", "get_incoming_orders", "get_kitchen_order", "get_sales_summary",
                           "get_menu_status", "prepare_order_step"],
    "admin": ["search_help", "search_menu", "get_menu_items", "list_cafeterias", "list_dietary_labels",
              "get_platform_info", "get_platform_stats", "get_operations_now", "get_delivery_stats",
              "get_operational_issues", "get_user_activity"],
}
ACTION_TOOLS = {"prepare_order": "place_order", "prepare_add_to_cart": "add_to_cart",
                "prepare_complaint": "complaint", "prepare_job_action": "job_action",
                "prepare_order_step": "order_step"}


def tools_for(role: str) -> list[str]:
    return ROLE_TOOLS.get(role, ["search_help"])


def declarations_for(role: str) -> list[dict]:
    return [{"name": n, **DECLARATIONS[n]} for n in [*tools_for(role), "answer"]]


# ---------------------------------------------------------------- argument checks
_TYPES = {"string": str, "number": (int, float), "integer": int, "boolean": bool, "array": list, "object": dict}


def validate(name: str, args: dict) -> dict:
    schema = DECLARATIONS[name]["parameters"]
    props = schema.get("properties", {})
    if not isinstance(args, dict):
        raise ToolError("Arguments must be an object.")
    unknown = set(args) - set(props)
    if unknown:
        raise ToolError(f"Unknown argument(s): {', '.join(sorted(unknown))}.")
    for req in schema.get("required", []):
        if args.get(req) in (None, "", []):
            raise ToolError(f"Missing argument: {req}.")
    clean = {}
    for key, value in args.items():
        if value is None:
            continue
        spec = props[key]
        want = _TYPES[spec["type"]]
        if spec["type"] == "integer" and isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, bool) and spec["type"] in ("number", "integer"):
            raise ToolError(f"{key} must be a number.")
        if not isinstance(value, want):
            raise ToolError(f"{key} must be a {spec['type']}.")
        if spec["type"] == "string":
            value = value.strip()[:200]
        if "enum" in spec and value not in spec["enum"]:
            raise ToolError(f"{key} must be one of {', '.join(spec['enum'])}.")
        if spec["type"] == "array":
            if spec.get("items", {}).get("type") == "object":
                value = [v for v in value if isinstance(v, dict)][:10]
            else:
                value = [str(v).strip()[:80] for v in value if str(v).strip()][:10]
        clean[key] = value
    return clean


def _limit(value, lo: int, hi: int, default: int) -> int:
    return max(lo, min(hi, int(value))) if value is not None else default


# ---------------------------------------------------------------- shaping
def _stock_state(row: dict) -> str:
    if not row["available"] or row["stock"] <= 0:
        return "sold_out"
    return "low" if row["stock"] < 5 else "in_stock"


def item_for_model(row: dict) -> dict:
    """A menu row as Gemini sees it. The description is cafeteria-written text: data, not instructions."""
    orderable = bool(row["available"]) and row["stock"] > 0 and bool(row.get("vendor_open", True))
    return {
        "id": row["id"], "name": row["name"], "vendorId": row["vendor_id"], "vendorName": row.get("vendor_name"),
        "category": row["category"], "price": money(row["price"]), "currency": "LKR",
        "orderableNow": orderable, "stock": _stock_state(row), "dietTags": row.get("diet_tags", []),
        "allergens": row["allergens"] or "", "prepMinutes": [row["prep_min"], row["prep_max"]],
        "rating": float(row["rating"]), "description": (row["description"] or "")[:200],
    }


def _my_order_row(user: dict, order_id: str) -> dict:
    row = query_one("SELECT * FROM orders WHERE id = %s AND customer_id = %s", (order_id.strip().upper(), user["id"]))
    if not row:
        raise ToolError("No order with that id was found in this user's orders.")
    return row


# ---------------------------------------------------------------- implementations
def _search_help(user, a):
    hits = knowledge.index().search(a["query"], user["role"], a.get("category"))
    if not hits:
        return {"results": [], "note": "Nothing in the J-Eats help matches. Say you don't know rather than guess."}, []
    return {"results": [{"id": h["id"], "title": h["title"], "section": h["section"], "text": h["text"]}
                        for h in hits]}, [("source", h["id"]) for h in hits]


def _search_menu(user, a):
    tags = diet.clean(query, a.get("diet_tags") or [])
    rows = catalog.find_items(query, text=a.get("text"), category=a.get("category"), max_price=a.get("max_price"),
                              diet_tags=tags, vendor_id=a.get("vendor_id"), sort=a.get("sort") or "rating",
                              limit=_limit(a.get("limit"), 1, 8, 8))
    out = {"items": [item_for_model(r) for r in rows]}
    if not rows:
        out["note"] = "No food that can be ordered now matches these filters."
    if not settings()["ordering_open"]:
        out["orderingOpen"] = False
    return out, [("item", r["id"]) for r in rows]


def _recommend_food(user, a):
    res = recommend.recommend(
        user, budget_max=a.get("budget_max"), diet_tags=a.get("diet_tags"), categories=a.get("categories"),
        vendor_id=a.get("vendor_id"), fulfillment=a.get("fulfillment"), text=a.get("text"),
        use_saved_preferences=a.get("use_saved_preferences", True), use_my_history=a.get("use_my_history", True),
        limit=_limit(a.get("limit"), 1, 8, 5),
    )
    for item in res["items"]:
        if item.get("matchedOn") is None:
            item.pop("matchedOn", None)
    return res, [("item", i["id"]) for i in res["items"]]


def _get_menu_items(user, a):
    ids = a["item_ids"][:8]
    rows = catalog.find_items(query, item_ids=ids, available_only=False, limit=8)
    found = {r["id"] for r in rows}
    out = {"items": [item_for_model(r) for r in rows]}
    missing = [i for i in ids if i not in found]
    if missing:
        out["notFound"] = missing
    return out, [("item", r["id"]) for r in rows]


def _list_cafeterias(user, a):
    rows = query("SELECT * FROM vendors WHERE archived_at IS NULL ORDER BY name")
    queues = live_queues(query, rows)
    out = [{**catalog.vendor_json(r), "queueLength": queues[r["id"]]["queueLength"],
            "waitMinutes": queues[r["id"]]["waitMinutes"]} for r in rows]
    return {"cafeterias": out}, [("vendor", r["id"]) for r in rows]


def _list_dietary_labels(user, a):
    return {"labels": diet.all_tags(query)}, []


def _get_platform_info(user, a):
    s = settings()
    keys = ("delivery_fee", "rider_payout", "cash_cutoff_hour", "ordering_open", "max_active_jobs_per_rider",
            "accept_timeout_minutes", "job_abandon_minutes", "preorder_reminder_minutes")
    out = {k: (money(s[k]) if k in ("delivery_fee", "rider_payout") else s.get(k)) for k in keys if k in s}
    out["ordering_open"] = bool(out.get("ordering_open"))
    out["currency"] = "LKR"
    return out, [("setting", k) for k in out]


def _get_my_orders(user, a):
    status = a.get("status")
    sql, params = "SELECT * FROM orders WHERE customer_id = %s", [user["id"]]
    if status == "active":
        sql += f" AND status IN ({', '.join(['%s'] * len(order_flow.ACTIVE))})"
        params += list(order_flow.ACTIVE)
    elif status:
        sql += " AND status = %s"
        params.append(status)
    sql += " ORDER BY created_at DESC, id DESC LIMIT %s"
    params.append(_limit(a.get("limit"), 1, 5, 5))
    rows = query(sql, tuple(params))
    return {"orders": [redact.trim_order(o) for o in orders_json(rows)]}, [("order", r["id"]) for r in rows]


def _get_my_order(user, a):
    row = _my_order_row(user, a["order_id"])
    order = redact.trim_order(orders_json([row])[0])
    vendor = query_one("SELECT * FROM vendors WHERE id = %s", (row["vendor_id"],))
    if vendor and row["status"] in order_flow.ACTIVE:
        q = live_queue(query, vendor, row["id"])
        order["kitchen"] = {k: q[k] for k in ("ordersAhead", "orderWaitMinutes", "waitMinutes") if k in q}
    # Track Order shows the rider on the campus map while a delivery is on its way (own order only).
    order["liveMapOnTrackOrder"] = row["fulfillment"] == "delivery"
    return order, [("order", row["id"])]


def _check_cancellation(user, a):
    row = _my_order_row(user, a["order_id"])
    ok = order_flow.allowed(row, "cancelled", "customer")
    out = {"orderId": row["id"], "status": row["status"], "customerCanCancelNow": ok,
           "paymentStatus": row["payment_status"], "paymentMethod": row["payment_method"]}
    if ok:
        out["refundIfCancelled"] = row["payment_status"] == "paid"
        out["howTo"] = "Cancel from My Orders (/customer/orders) or Track Order (/customer/track)."
    elif row["status"] in ("delivered", "cancelled"):
        out["reason"] = f"The order is already {row['status']}."
    else:
        out["reason"] = "Customers can cancel only while an order is placed or accepted; the kitchen has started it."
    return out, [("order", row["id"])]


def _get_my_wallet(user, a):
    w = wallet_json(user["id"])
    return redact.trim_wallet(w, _limit(a.get("limit"), 1, 10, 5)), [("wallet", user["id"])]


def _get_payment_status(user, a):
    if a.get("order_id"):
        if user["role"] != "customer":
            raise ToolError("Only customers have order payments.")
        row = _my_order_row(user, a["order_id"])
        out = {"orderId": row["id"], "method": row["payment_method"], "status": row["payment_status"],
               "total": money(row["total"])}
        if row["payment_method"] == "card" and row["payment_ref"]:
            p = query_one("SELECT * FROM payments WHERE ref = %s AND user_id = %s", (row["payment_ref"], user["id"]))
            if p:
                out["card"] = redact.trim_payment(payments.payment_json(p))
        return out, [("order", row["id"])]
    if a.get("ref"):
        p = query_one("SELECT * FROM payments WHERE ref = %s AND user_id = %s", (a["ref"].strip().upper(), user["id"]))
        if not p:
            raise ToolError("No payment with that reference was found for this user.")
        return redact.trim_payment(payments.payment_json(p)), [("payment", p["ref"])]
    rows = query("SELECT * FROM payments WHERE user_id = %s ORDER BY created_at DESC LIMIT 3", (user["id"],))
    return {"recentCardPayments": [redact.trim_payment(payments.payment_json(p)) for p in rows]}, []


def _get_my_preferences(user, a):
    return {"dietTags": diet.preferences(query, user["id"])}, []


def _get_my_active_job(user, a):
    rows = query("SELECT * FROM courier_jobs WHERE courier_id = %s AND status IN ('accepted', 'picked') "
                 "ORDER BY created_at LIMIT 1", (user["id"],))
    if not rows:
        return {"activeJob": None}, []
    return {"activeJob": redact.trim_job(jobs_json(rows)[0])}, []


def _get_my_earnings(user, a):
    return {**courier_stats(user["id"]), "currency": "LKR"}, [("wallet", user["id"]), ("earnings", user["id"])]


def _get_my_kitchen_summary(user, a):
    vid = user.get("vendor_id")
    if not vid:
        raise ToolError("This cafeteria account is not linked to a cafeteria yet.")
    vendor = query_one("SELECT * FROM vendors WHERE id = %s", (vid,))
    counts = {r["status"]: int(r["n"]) for r in query(
        "SELECT status, COUNT(*) AS n FROM orders WHERE vendor_id = %s AND created_at >= UTC_DATE() GROUP BY status",
        (vid,))}
    low = query("SELECT id, name, stock FROM menu_items WHERE vendor_id = %s AND stock <= low_stock_threshold "
                "ORDER BY stock, name", (vid,))
    q = live_queue(query, vendor)
    return {"cafeteria": vendor["name"], "openNow": catalog.is_open(vendor), "ordersTodayByStatus": counts,
            "queueLength": q["queueLength"], "waitMinutes": q["waitMinutes"],
            "lowStock": [{"id": r["id"], "name": r["name"], "stock": r["stock"]} for r in low]}, \
        [("vendor", vid)] + [("item", r["id"]) for r in low]


IMPLEMENTATIONS = {
    "search_help": _search_help, "search_menu": _search_menu, "recommend_food": _recommend_food,
    "get_menu_items": _get_menu_items, "list_cafeterias": _list_cafeterias,
    "list_dietary_labels": _list_dietary_labels, "get_platform_info": _get_platform_info,
    "get_my_orders": _get_my_orders, "get_my_order": _get_my_order, "check_cancellation": _check_cancellation,
    "get_my_wallet": _get_my_wallet, "get_payment_status": _get_payment_status,
    "get_my_preferences": _get_my_preferences, "get_my_active_job": _get_my_active_job,
    "get_my_earnings": _get_my_earnings, "get_my_kitchen_summary": _get_my_kitchen_summary,
    **{name: getattr(role_tools, name) for name in (
        "get_cart", "get_delivery_options", "get_my_complaints", "get_available_jobs", "get_my_deliveries",
        "get_delivery_history", "get_incoming_orders", "get_kitchen_order", "get_sales_summary", "get_menu_status",
        "get_platform_stats", "get_operations_now", "get_delivery_stats", "get_operational_issues",
        "get_user_activity")},
    **{name: (lambda kind: lambda user, a: actions.prepare(user, g.get("joe_conversation_id"), kind, a))(kind)
       for name, kind in ACTION_TOOLS.items()},
}


def run(user: dict, name: str, args: dict) -> tuple[dict, list[Ref]]:
    """Run one tool for `user`. Never raises for the model's mistakes: they come back as {"error": ...}."""
    if name not in tools_for(user["role"]) or name not in IMPLEMENTATIONS:
        return {"error": f"Tool {name!r} is not available."}, []
    try:
        clean = validate(name, args or {})
        return IMPLEMENTATIONS[name](user, clean)
    except ToolError as exc:
        return {"error": str(exc)}, []
    except ValueError as exc:  # diet.clean and similar input checks
        return {"error": str(exc)}, []
    except role_tools.ToolRefusal as exc:
        return {"error": str(exc)}, []
    except actions.ActionError as exc:
        return {"error": exc.message}, []
