"""Food recommendations: Python decides, Gemini only explains.

1. Hard filters: available now (in stock, shown, cafeteria open), ordering open,
   the customer's saved dietary labels (unless they turned them off for this
   question), any dietary labels asked for.
2. Budget: price, plus the delivery fee when the user wants delivery.
3. Category / text: categories come from menu_items.category. Words like
   "spicy" can only match descriptions, and the result says so.
4. Ranking: the fixed WEIGHTS below.
5. Nothing found: relax one constraint at a time (category, cafeteria, budget
   +20%), never a dietary label, and report what was relaxed.
"""
from __future__ import annotations

import catalog
import diet
from common import money, settings
from db import query
from kitchen_queue import live_queues

WEIGHTS = {
    "rating": 1.0,          # per star
    "featured": 0.6,
    "within_budget": 0.5,   # under 80% of the budget: good value
    "short_wait": 0.8,      # wait under 10 minutes; scaled down to 0 at 40 minutes
    "ordered_before": 0.7,  # the customer has had it before (customers only, if allowed)
}
SPICY_WORDS = ("spicy", "chilli", "chili", "devilled", "deviled", "hot", "pepper", "miris")


def _history_counts(user_id: str) -> dict[str, int]:
    rows = query(
        """SELECT l.item_id, SUM(l.qty) AS n FROM order_lines l JOIN orders o ON o.id = l.order_id
           WHERE o.customer_id = %s AND o.status = 'delivered' GROUP BY l.item_id""",
        (user_id,),
    )
    return {r["item_id"]: int(r["n"]) for r in rows}


def _wait_by_vendor() -> dict[str, int]:
    vendors = query("SELECT id, queue_length FROM vendors")
    return {vid: q["waitMinutes"] for vid, q in live_queues(query, vendors).items()}


def recommend(user: dict, *, budget_max: float | None = None, diet_tags: list[str] | None = None,
              categories: list[str] | None = None, vendor_id: str | None = None, fulfillment: str | None = None,
              text: str | None = None, use_saved_preferences: bool = True, use_my_history: bool = True,
              limit: int = 5) -> dict:
    cfg = settings()
    out: dict = {"orderingOpen": bool(cfg["ordering_open"]), "applied": {}, "relaxed": [], "items": []}
    if not cfg["ordering_open"]:
        out["note"] = "Ordering is paused by the J-Eats administrator right now."
        return out

    wanted = diet.clean(query, diet_tags or [])
    if user["role"] == "customer" and use_saved_preferences:
        saved = diet.preferences(query, user["id"])
        if saved:
            out["applied"]["savedPreferences"] = saved
            wanted = list(dict.fromkeys([*wanted, *saved]))
    if wanted:
        out["applied"]["dietTags"] = wanted
    fee = float(cfg["delivery_fee"]) if fulfillment == "delivery" else 0.0
    if budget_max is not None:
        out["applied"]["budgetMax"] = money(budget_max)
        if fee:
            out["applied"]["deliveryFeeIncluded"] = money(fee)

    spicy = bool(text) and any(w in str(text).lower() for w in ("spicy", "spice", "hot"))
    search_text = None if spicy else text
    cats = [c for c in (categories or []) if c]

    def fetch(cat_list, vendor, budget):
        price_cap = None if budget is None else budget - fee
        if price_cap is not None and price_cap <= 0:
            return []
        rows = catalog.find_items(query, text=search_text, max_price=price_cap, diet_tags=wanted,
                                  vendor_id=vendor, limit=200)
        if cat_list:
            low = {c.lower() for c in cat_list}
            rows = [r for r in rows if r["category"].lower() in low]
        if spicy:
            rows = [r for r in rows if any(w in (r["description"] or "").lower() for w in SPICY_WORDS)]
        return rows

    rows = fetch(cats, vendor_id, budget_max)
    for step in ("category", "cafeteria", "budget"):
        if rows:
            break
        if step == "category" and cats:
            cats = []
        elif step == "cafeteria" and vendor_id:
            vendor_id = None
        elif step == "budget" and budget_max is not None:
            budget_max = round(budget_max * 1.2, 2)
        else:
            continue
        out["relaxed"].append(step)
        rows = fetch(cats, vendor_id, budget_max)

    history = _history_counts(user["id"]) if user["role"] == "customer" and use_my_history else {}
    waits = _wait_by_vendor()
    scored = []
    for r in rows:
        reasons = []
        score = float(r["rating"]) * WEIGHTS["rating"]
        if r.get("featured"):
            score += WEIGHTS["featured"]
            reasons.append("campus favourite")
        price = float(r["price"]) + fee
        if budget_max is not None and price <= 0.8 * budget_max:
            score += WEIGHTS["within_budget"]
            reasons.append("well within budget")
        wait = waits.get(r["vendor_id"], 0)
        if wait < 10:
            score += WEIGHTS["short_wait"]
            reasons.append("short queue")
        elif wait < 40:
            score += WEIGHTS["short_wait"] * (40 - wait) / 30
        if history.get(r["id"]):
            score += WEIGHTS["ordered_before"]
            reasons.append("you've ordered it before")
        if spicy:
            reasons.append("described as spicy")
        scored.append((score, r, reasons, wait))
    scored.sort(key=lambda s: (-s[0], float(s[1]["price"]), s[1]["name"]))
    for score, r, reasons, wait in scored[: max(1, min(limit, 8))]:
        out["items"].append({
            "id": r["id"], "name": r["name"], "vendorId": r["vendor_id"], "vendorName": r["vendor_name"],
            "category": r["category"], "price": money(r["price"]), "dietTags": r["diet_tags"],
            "rating": float(r["rating"]), "queueWaitMinutes": wait, "reasons": reasons,
            "matchedOn": "description" if spicy else None,
        })
    if not out["items"]:
        out["note"] = "Nothing available matches, even after relaxing the filters."
    return out
