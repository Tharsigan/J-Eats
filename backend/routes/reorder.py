"""Reorder a previous order: the customer edits it in a dialog, then it goes to the cart.

GET  /api/orders/<id>/reorder   the order's lines at today's names, photos, prices and availability,
                                plus the same cafeteria's food that can be added now (ReorderQuote)
POST /api/orders/<id>/reorder   {lines: [{itemId, quantity, spice?, notes?}]} check the edited lines
                                -> {vendorId, vendorName, lines (current prices), subtotal}

Nothing is ordered here and no money moves: the checked lines go into the browser cart and the
customer places the order through the normal checkout (POST /api/orders), which prices every line
from the database again and applies the usual fees, stock checks and cart rules.

Only the order's own customer may reorder it (anyone else gets 404, so order ids can't be probed).
Only finished orders (delivered or cancelled) can be reordered. Every line must be food of the
same cafeteria that is on the menu, in stock and within its per-order limit.
"""
from flask import Blueprint, jsonify, request

from auth import current_user, require_role
from catalog import DEFAULT_IMAGE, is_open, menu_item_json, closed_for_today
from common import error, money, settings
from db import query, query_one
import diet

bp = Blueprint("reorder", __name__)

REORDERABLE = ("delivered", "cancelled")
SPICES = ("mild", "medium", "hot")
MAX_LINES = 30


def _status(item: dict | None, vendor: dict | None) -> tuple[str, str | None]:
    """(status, reason) of one menu item for a reorder, at this moment."""
    if item is None or vendor is None or vendor.get("archived_at"):
        return "discontinued", "No longer sold on J Eats."
    if not item["available"] and not item.get("auto_hidden"):
        return "unavailable", "The cafeteria has taken this off the menu."
    if item.get("auto_hidden") or item["stock"] <= 0:
        return "out_of_stock", "Sold out right now."
    return "available", None


def _own_order(order_id: str) -> dict | None:
    """The order if it is the signed-in customer's own, else None (404 either way)."""
    return query_one("SELECT * FROM orders WHERE id = %s AND customer_id = %s", (order_id, current_user()["id"]))


def _not_reorderable(order: dict | None):
    if not order:
        return error(404, "Order not found.")
    if order["status"] not in REORDERABLE:
        return error(409, "You can reorder an order once it has been delivered or cancelled.")
    return None


def _vendor(vendor_id: str) -> dict | None:
    return query_one("SELECT * FROM vendors WHERE id = %s", (vendor_id,))


@bp.get("/orders/<order_id>/reorder")
@require_role("customer")
def reorder_quote(order_id: str):
    order = _own_order(order_id)
    refusal = _not_reorderable(order)
    if refusal:
        return refusal
    vendor = _vendor(order["vendor_id"])
    lines = query(
        """SELECT l.item_id, l.qty, l.unit_price, l.spice, l.notes, m.* FROM order_lines l
           LEFT JOIN menu_items m ON m.id = l.item_id WHERE l.order_id = %s ORDER BY l.id""",
        (order_id,),
    )
    fee = settings()["delivery_fee"]
    out_lines, seen = [], set()
    for row in lines:
        item = row if row.get("id") else None
        status, reason = _status(item, vendor)
        limit = min(item["stock"], item["max_per_order"]) if item and status == "available" else 0
        key = (row["item_id"], row["spice"], row["notes"] or "")
        if key in seen:
            continue
        seen.add(key)
        out_lines.append({
            "itemId": row["item_id"],
            "name": item["name"] if item else "Item no longer sold",
            "image": (item["image_url"] if item else None) or DEFAULT_IMAGE,
            "unitPrice": money(item["price"]) if item else 0.0,
            "previousUnitPrice": money(row["unit_price"]),
            "qty": int(row["qty"]),
            "maxQty": int(limit),
            "spice": row["spice"] if row["spice"] in SPICES else "medium",
            "notes": row["notes"] or "",
            "status": status,
            "reason": reason,
        })
    menu = []
    if vendor and not vendor.get("archived_at"):
        rows = query(
            """SELECT * FROM menu_items WHERE vendor_id = %s AND available = TRUE AND stock > 0
               AND NOT COALESCE(auto_hidden, FALSE) ORDER BY category, name""",
            (vendor["id"],),
        )
        menu = [menu_item_json(r, fee) for r in diet.attach(query, rows)]
    return jsonify(
        orderId=order_id,
        vendorId=order["vendor_id"],
        vendorName=vendor["name"] if vendor else "",
        vendorOpen=bool(vendor and not vendor.get("archived_at") and is_open(vendor)),
        vendorAccepting=bool(vendor and not vendor.get("archived_at") and vendor["open_now"]),
        vendorClosedForToday=bool(vendor and vendor["open_now"] and closed_for_today(vendor)),
        vendorRetired=bool(not vendor or vendor.get("archived_at")),
        lines=out_lines,
        menu=menu,
    )


@bp.post("/orders/<order_id>/reorder")
@require_role("customer")
def reorder_check(order_id: str):
    order = _own_order(order_id)
    refusal = _not_reorderable(order)
    if refusal:
        return refusal
    vendor = _vendor(order["vendor_id"])
    if not vendor or vendor.get("archived_at"):
        return error(409, "This cafeteria is no longer on J Eats, so the order can't be repeated.")
    raw = (request.get_json(silent=True) or {}).get("lines")
    if not isinstance(raw, list) or not raw:
        return error(400, "Choose at least one item to reorder.")
    if len(raw) > MAX_LINES:
        return error(400, f"A reorder can hold at most {MAX_LINES} lines.")

    wanted: dict[str, int] = {}
    clean = []
    for entry in raw:
        if not isinstance(entry, dict):
            return error(400, "Each line needs an item and a quantity.")
        item_id = str(entry.get("itemId") or "").strip()
        qty = entry.get("quantity")
        # bool is an int in Python: refuse true/false as quantities.
        if not item_id or isinstance(qty, bool) or not isinstance(qty, int) or not 1 <= qty <= 99:
            return error(400, "Each quantity must be a whole number from 1.")
        spice = entry.get("spice") if entry.get("spice") in SPICES else "medium"
        notes = str(entry.get("notes") or "").strip()[:255]
        clean.append({"itemId": item_id, "quantity": qty, "spice": spice, "notes": notes})
        wanted[item_id] = wanted.get(item_id, 0) + qty

    marks = ", ".join(["%s"] * len(wanted))
    items = {m["id"]: m for m in query(f"SELECT * FROM menu_items WHERE id IN ({marks})", tuple(wanted))}
    problems = []
    for item_id, qty in wanted.items():
        item = items.get(item_id)
        if not item or item["vendor_id"] != vendor["id"]:
            # Food of another cafeteria (or a made-up id) can't join this order: one cafeteria per cart.
            problems.append({"itemId": item_id, "reason": "not_this_cafeteria",
                             "message": "This item isn't sold by this cafeteria."})
            continue
        status, reason = _status(item, vendor)
        if status != "available":
            problems.append({"itemId": item_id, "reason": status, "message": f"{item['name']}: {reason}"})
        elif qty > item["stock"]:
            problems.append({"itemId": item_id, "reason": "stock", "max": int(item["stock"]),
                             "message": f"Only {item['stock']} × {item['name']} left."})
        elif qty > item["max_per_order"]:
            problems.append({"itemId": item_id, "reason": "limit", "max": int(item["max_per_order"]),
                             "message": f"At most {item['max_per_order']} × {item['name']} per order."})
    if problems:
        return jsonify(error=problems[0]["message"] if len(problems) == 1 else
                       "Some items can't be reordered. Check the highlighted lines.", problems=problems), 409

    lines = []
    for l in clean:
        item = items[l["itemId"]]
        # Today's price from the database; whatever the browser sent is ignored.
        lines.append({**l, "name": item["name"], "image": item["image_url"] or DEFAULT_IMAGE,
                      "unitPrice": money(item["price"])})
    subtotal = money(sum(item_price * l["quantity"] for l in lines for item_price in [items[l["itemId"]]["price"]]))
    return jsonify(vendorId=vendor["id"], vendorName=vendor["name"], lines=lines, subtotal=subtotal)
