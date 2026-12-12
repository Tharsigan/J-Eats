"""Cafeteria dashboard: the signed-in operator's vendor, menu, inventory and queue.

GET   /api/cafeteria/vendor               -> my vendor
PATCH /api/cafeteria/vendor               {openNow?, opensAt?, closesAt?, location?}  (closes by 8:00 PM)
GET   /api/cafeteria/menu                 -> my menu items
POST  /api/cafeteria/menu                 {name, category, description, price, stock, maxPerOrder, image?, prepMin, prepMax,
                                           dietTags?: ["vegetarian", ...]}
DELETE /api/cafeteria/menu/<id>
GET   /api/cafeteria/inventory            -> [{id, name, stock, price, available, lowStockThreshold, dailyOpeningStock, autoHidden}]
PATCH /api/cafeteria/inventory/<id>       {price?, stock?, available?, image?, lowStockThreshold?, dailyOpeningStock?,
                                           dietTags?, ...}; with {stock, stockReason: "waste"} the drop is
                                           recorded as food thrown away
GET   /api/cafeteria/inventory/history    ?itemId=&limit=  -> stock movements, newest first
GET   /api/cafeteria/queue                -> {queueLength (walk-in line), walkIn, activeOrders, liveQueueLength, waitMinutes}
POST  /api/cafeteria/queue                {n}  set the walk-in line
GET   /api/media/menu/<file>              -> an uploaded food photo (public)

Orders and stats for the cafeteria live in routes/orders.py.
"""
import re

from flask import Blueprint, jsonify, request, send_file

import catalog
import diet
import uploads
from auth import current_user, require_role
from common import error, has_column, local_now, log_event, new_id, notify, settings
from db import query, query_one, transaction
from inventory import move_stock, movement_json, set_stock
from kitchen_queue import live_queue
from catalog import menu_item_json, vendor_json

bp = Blueprint("cafeteria", __name__)


def my_vendor_id() -> str | None:
    return current_user()["vendor_id"]


def _no_vendor():
    return error(404, "No cafeteria is linked to this account yet.")


def _inventory_row(m: dict) -> dict:
    j = menu_item_json(m, 0)
    return {"id": j["id"], "name": j["name"], "stock": j["stock"], "price": j["price"], "available": j["available"],
            "lowStockThreshold": m["low_stock_threshold"], "dailyOpeningStock": m["daily_opening_stock"],
            "autoHidden": bool(m["auto_hidden"])}


def _int(value, name: str, minimum: int = 0) -> int:
    try:
        n = round(float(value))
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number.")
    return max(minimum, n)


# ---------------------------------------------------------------- vendor
@bp.get("/cafeteria/vendor")
@require_role("cafeteria")
def get_vendor():
    vid = my_vendor_id()
    row = query_one("SELECT * FROM vendors WHERE id = %s", (vid,)) if vid else None
    if not row:
        return _no_vendor()
    return jsonify(vendor_json(row))


@bp.patch("/cafeteria/vendor")
@require_role("cafeteria")
def update_vendor():
    vid = my_vendor_id()
    if not vid:
        return _no_vendor()
    body = request.get_json(silent=True) or {}
    with transaction() as tx:
        vendor = tx.query_one("SELECT * FROM vendors WHERE id = %s FOR UPDATE", (vid,))
        if not vendor:
            return _no_vendor()
        open_now, opens_at, closes_at, location = vendor["open_now"], vendor["opens_at"], vendor["closes_at"], vendor["location"]
        if "openNow" in body:
            open_now = bool(body["openNow"])
        if "opensAt" in body or "closesAt" in body:
            # Opening hours: any times the cafeteria likes, but closing no later than 8:00 PM.
            opens = catalog.closing_time(body["opensAt"]) if "opensAt" in body else catalog.opens_at(vendor)
            closes = catalog.closing_time(body["closesAt"]) if "closesAt" in body else catalog.closes_at(vendor)
            problem = catalog.check_hours(opens, closes)
            if problem:
                return error(400, problem)
            opens_at, closes_at = catalog.hours_text(opens), catalog.hours_text(closes)
        if "location" in body:
            location = str(body["location"] or "").strip()[:160] or location
        tx.execute(
            "UPDATE vendors SET open_now = %s, opens_at = %s, closes_at = %s, location = %s WHERE id = %s",
            (open_now, opens_at, closes_at, location, vid),
        )
        if (opens_at, closes_at) != (vendor["opens_at"], vendor["closes_at"]):
            log_event(tx, "info", f"{vendor['name']} hours set to {opens_at} - {closes_at}")
        if "openNow" in body and bool(open_now) != bool(vendor["open_now"]):
            log_event(tx, "info", f"{vendor['name']} is now {'open' if open_now else 'closed'}")
        row = tx.query_one("SELECT * FROM vendors WHERE id = %s", (vid,))
    return jsonify(vendor_json(row))


# ---------------------------------------------------------------- menu
@bp.get("/cafeteria/menu")
@require_role("cafeteria")
def my_menu():
    vid = my_vendor_id()
    if not vid:
        return _no_vendor()
    fee = settings()["delivery_fee"]
    rows = diet.attach(query, query("SELECT * FROM menu_items WHERE vendor_id = %s ORDER BY name", (vid,)))
    # The kitchen also sees its own stock settings (customers never do).
    return jsonify([{**menu_item_json(r, fee), "lowStockThreshold": r["low_stock_threshold"],
                     "dailyOpeningStock": r["daily_opening_stock"], "autoHidden": bool(r["auto_hidden"])} for r in rows])


@bp.get("/cafeteria/inventory")
@require_role("cafeteria")
def inventory():
    vid = my_vendor_id()
    if not vid:
        return _no_vendor()
    return jsonify([_inventory_row(r) for r in query("SELECT * FROM menu_items WHERE vendor_id = %s ORDER BY name", (vid,))])


def _slugify(name: str) -> str:
    return re.sub(r"(^-|-$)", "", re.sub(r"[^a-z0-9]+", "-", name.lower()))[:120] or "item"


@bp.post("/cafeteria/menu")
@require_role("cafeteria")
def create_item():
    vid = my_vendor_id()
    if not vid:
        return _no_vendor()
    body = request.get_json(silent=True) or {}
    name = str(body.get("name") or "").strip()
    if not name:
        return error(400, "Item name is required.")
    if len(name) > 120:
        return error(400, "Item names can be up to 120 characters.")
    try:
        price = float(body.get("price"))
    except (TypeError, ValueError):
        price = 0
    if not price > 0:
        return error(400, "Price must be greater than zero.")
    try:
        stock = _int(body.get("stock", 0), "Stock")
        max_per = _int(body.get("maxPerOrder", 5), "Max per order", 1)
        prep_min = _int(body.get("prepMin", 10), "Prep time", 1)
        prep_max = max(prep_min, _int(body.get("prepMax", prep_min), "Prep time", 1))
    except ValueError as exc:
        return error(400, str(exc))
    try:
        image_url = uploads.save_menu_photo(body.get("image"))
        tags = diet.clean(query, body.get("dietTags"))
    except (uploads.UploadError, ValueError) as exc:
        return error(400, str(exc))

    item_id = new_id("m")
    with transaction() as tx:
        vendor = tx.query_one("SELECT name FROM vendors WHERE id = %s", (vid,))
        slug = _slugify(name)
        if tx.query_one("SELECT 1 FROM menu_items WHERE slug = %s", (slug,)):
            slug = f"{slug[:110]}-{item_id[-6:]}"
        cols = ["id", "vendor_id", "name", "slug", "category", "description", "price", "image_url", "rating",
                "review_count", "prep_min", "prep_max", "stock", "max_per_order", "allergens", "available"]
        vals = [item_id, vid, name, slug, (str(body.get("category") or "").strip() or "Snacks")[:60],
                str(body.get("description") or "").strip() or "Freshly prepared on campus.", round(price), image_url,
                0, 0, prep_min, prep_max, 0, max_per, "Contact the vendor for specific dietary needs.", True]
        if has_column("menu_items", "tag"):
            cols.append("tag")
            vals.append("New")
        tx.execute(
            f"INSERT INTO menu_items ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
            tuple(vals),
        )
        if stock:
            move_stock(tx, item_id, stock, "restock", actor_id=current_user()["id"], note="Opening stock for a new item")
        diet.set_item_tags(tx, item_id, tags)
        log_event(tx, "ok", f"{vendor['name'] if vendor else 'Cafeteria'} added {name} (Rs. {round(price):,})")
        row = diet.attach(tx.query, [tx.query_one("SELECT * FROM menu_items WHERE id = %s", (item_id,))])[0]
    return jsonify(menu_item_json(row, settings()["delivery_fee"])), 201


EDITABLE = {"name", "category", "description", "price", "stock", "stockReason", "maxPerOrder", "available", "image", "allergens", "prepMinutes",
            "lowStockThreshold", "dailyOpeningStock", "dietTags"}


@bp.patch("/cafeteria/inventory/<item_id>")
@require_role("cafeteria")
def patch_item(item_id: str):
    vid = my_vendor_id()
    if not vid:
        return _no_vendor()
    body = {k: v for k, v in (request.get_json(silent=True) or {}).items() if k in EDITABLE}
    sets: dict[str, object] = {}
    try:
        if "price" in body:
            price = float(body["price"])
            if not price > 0:
                raise ValueError("Price must be greater than zero.")
            sets["price"] = round(price, 2)
        stock = _int(body["stock"], "Stock") if "stock" in body else None
        # stockReason "waste": the stock went down because food was thrown away (Phase 6 analytics).
        waste = body.get("stockReason") == "waste"
        if "stockReason" in body and body["stockReason"] not in (None, "", "waste"):
            raise ValueError('stockReason can only be "waste".')
        if "lowStockThreshold" in body:
            sets["low_stock_threshold"] = min(_int(body["lowStockThreshold"], "Low-stock alert"), 9999)
        if "dailyOpeningStock" in body:
            opening = body["dailyOpeningStock"]
            sets["daily_opening_stock"] = None if opening in (None, "") else min(_int(opening, "Daily opening stock"), 99999)
            # Applies from tomorrow; today's stock stays as it is.
            sets["opening_stock_date"] = local_now().date() if sets["daily_opening_stock"] is not None else None
        if "maxPerOrder" in body:
            sets["max_per_order"] = _int(body["maxPerOrder"], "Max per order", 1)
        if "available" in body:
            sets["available"] = bool(body["available"])
            sets["auto_hidden"] = False  # a choice made by hand
        if "name" in body:
            name = str(body["name"] or "").strip()
            if not name or len(name) > 120:
                raise ValueError("Item names need 1 to 120 characters.")
            sets["name"] = name
        if "category" in body:
            sets["category"] = (str(body["category"] or "").strip() or "Snacks")[:60]
        if "description" in body:
            sets["description"] = str(body["description"] or "").strip()
        if "allergens" in body:
            sets["allergens"] = str(body["allergens"] or "").strip()[:255]
        if "prepMinutes" in body:
            lo, hi = (_int(x, "Prep time", 1) for x in body["prepMinutes"])
            sets["prep_min"], sets["prep_max"] = lo, max(lo, hi)
        if "image" in body:
            sets["image_url"] = uploads.save_menu_photo(body["image"])
        tags = diet.clean(query, body["dietTags"]) if "dietTags" in body else None
    except (TypeError, ValueError, uploads.UploadError) as exc:
        return error(400, str(exc) if str(exc) else "Check the values and try again.")

    with transaction() as tx:
        item = tx.query_one("SELECT * FROM menu_items WHERE id = %s AND vendor_id = %s FOR UPDATE", (item_id, vid))
        if not item:
            return error(404, "Menu item not found.")
        if sets:
            assignments = ", ".join(f"{col} = %s" for col in sets)
            tx.execute(f"UPDATE menu_items SET {assignments} WHERE id = %s", (*sets.values(), item_id))
        if stock is not None and stock != item["stock"]:
            if waste and stock > item["stock"]:
                return error(400, "Waste can only lower the stock.")
            set_stock(tx, item_id, stock, actor_id=current_user()["id"], reason="waste" if waste else None)
            if "available" in sets:  # an explicit show/hide in the same edit wins over the automatic one
                tx.execute("UPDATE menu_items SET available = %s, auto_hidden = FALSE WHERE id = %s",
                           (sets["available"], item_id))
        if "available" in sets and bool(sets["available"]) != bool(item["available"]):
            log_event(tx, "info", f"{item['name']} {'shown on' if sets['available'] else 'hidden from'} the menu")
        if tags is not None:
            diet.set_item_tags(tx, item_id, tags)
        row = tx.query_one("SELECT * FROM menu_items WHERE id = %s", (item_id,))
    return jsonify(_inventory_row(row))


@bp.get("/cafeteria/inventory/history")
@require_role("cafeteria")
def inventory_history():
    vid = my_vendor_id()
    if not vid:
        return _no_vendor()
    try:
        limit = max(1, min(500, int(request.args.get("limit", 100))))
    except ValueError:
        limit = 100
    item_id = request.args.get("itemId")
    where, params = "mv.vendor_id = %s", [vid]
    if item_id:
        where += " AND mv.item_id = %s"
        params.append(item_id)
    rows = query(
        f"""SELECT mv.*, m.name AS item_name, u.name AS actor_name FROM inventory_movements mv
            JOIN menu_items m ON m.id = mv.item_id LEFT JOIN users u ON u.id = mv.actor_id
            WHERE {where} ORDER BY mv.created_at DESC, mv.id DESC LIMIT %s""",
        (*params, limit),
    )
    return jsonify([movement_json(r) for r in rows])


@bp.delete("/cafeteria/menu/<item_id>")
@require_role("cafeteria")
def delete_item(item_id: str):
    vid = my_vendor_id()
    if not vid:
        return _no_vendor()
    with transaction() as tx:
        item = tx.query_one("SELECT * FROM menu_items WHERE id = %s AND vendor_id = %s FOR UPDATE", (item_id, vid))
        if not item:
            return error(404, "Menu item not found.")
        # Past orders must keep pointing at the item, so ordered items can only be hidden.
        if tx.query_one("SELECT 1 FROM order_lines WHERE item_id = %s LIMIT 1", (item_id,)):
            return error(409, "This item is part of past orders, so it can't be deleted. Hide it from the menu instead.")
        tx.execute("DELETE FROM menu_items WHERE id = %s", (item_id,))
        log_event(tx, "info", f"{item['name']} removed from the menu")
    return jsonify(ok=True)


# ---------------------------------------------------------------- queue
@bp.get("/cafeteria/queue")
@require_role("cafeteria")
def get_queue():
    vid = my_vendor_id()
    if not vid:
        return _no_vendor()
    row = query_one("SELECT id, queue_length FROM vendors WHERE id = %s", (vid,))
    if not row:
        return jsonify(queueLength=0)
    live = live_queue(query, row)
    # queueLength stays the walk-in number the slider sets.
    return jsonify(queueLength=row["queue_length"], walkIn=live["walkIn"], activeOrders=live["activeOrders"],
                   liveQueueLength=live["queueLength"], waitMinutes=live["waitMinutes"])


@bp.post("/cafeteria/queue")
@require_role("cafeteria")
def broadcast_queue():
    vid = my_vendor_id()
    if not vid:
        return _no_vendor()
    try:
        n = _int((request.get_json(silent=True) or {}).get("n"), "Queue length")
    except ValueError as exc:
        return error(400, str(exc))
    n = min(n, 9999)
    with transaction() as tx:
        vendor = tx.query_one("SELECT name FROM vendors WHERE id = %s FOR UPDATE", (vid,))
        if not vendor:
            return _no_vendor()
        tx.execute("UPDATE vendors SET queue_length = %s WHERE id = %s", (n, vid))
        log_event(tx, "info", f"Queue broadcast {vendor['name']} → {n}")
        notify(tx, role="customer", title=f"{vendor['name']} queue update", body=f"{n} people waiting right now.", href="/customer/explore", type="queue_update")
    return jsonify(queueLength=n)


# ---------------------------------------------------------------- photos
@bp.get("/media/menu/<name>")
def menu_photo(name: str):
    try:
        path = uploads.menu_photo_path(name)
    except uploads.UploadError:
        return error(404, "Photo not found.")
    if not path.is_file():
        return error(404, "Photo not found.")
    resp = send_file(path, mimetype=uploads.ALLOWED[name.rsplit(".", 1)[-1]][0], max_age=86400)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp
