"""Customer features (roadmap Phase 4): dietary preferences, saved addresses, service ratings.

GET    /api/me/preferences          -> {dietTags: [...], options: [{id, label, description}]}
PUT    /api/me/preferences          {dietTags: [...]}  -> same shape
POST   /api/me/preferences/check    {itemIds: [...]}   -> {warnings: [{itemId, name, missing: [labels]}]}
GET    /api/me/addresses            -> saved delivery addresses, default first
POST   /api/me/addresses            {label, locationId?, destination?, note?, isDefault?}
PATCH  /api/me/addresses/<id>       any of the same fields
DELETE /api/me/addresses/<id>
POST   /api/orders/<id>/rating      {deliveryRating?, cleanlinessRating?, comment?}  one per delivered order

Dietary labels are in diet.py. A customer's first address becomes the default;
setting another as default moves it; deleting the default passes it to the
newest remaining address. Checkout (POST /api/orders) takes `addressId`.
"""
from flask import Blueprint, jsonify, request

import diet
from auth import current_user, require_role
from common import error, log_event, new_id, notify, notify_vendor, short_name, utcnow
from db import query, transaction
from serializers import iso

bp = Blueprint("customer", __name__)

MAX_ADDRESSES = 10


# ---------------------------------------------------------------- preferences
def _preferences_out(q, user_id: str) -> dict:
    return {"dietTags": diet.preferences(q, user_id), "options": diet.all_tags(q)}


@bp.get("/me/preferences")
@require_role("customer")
def get_preferences():
    return jsonify(_preferences_out(query, current_user()["id"]))


@bp.put("/me/preferences")
@require_role("customer")
def put_preferences():
    body = request.get_json(silent=True) or {}
    try:
        tags = diet.clean(query, body.get("dietTags"))
    except ValueError as exc:
        return error(400, str(exc))
    user = current_user()
    with transaction() as tx:
        tx.query_one("SELECT id FROM users WHERE id = %s FOR UPDATE", (user["id"],))  # one save at a time
        tx.execute("DELETE FROM customer_preferences WHERE user_id = %s", (user["id"],))
        if tags:
            tx.executemany("INSERT INTO customer_preferences (user_id, tag_id) VALUES (%s, %s)",
                           [(user["id"], t) for t in tags])
        out = _preferences_out(tx.query, user["id"])
    return jsonify(out)


@bp.post("/me/preferences/check")
@require_role("customer")
def check_preferences():
    ids = (request.get_json(silent=True) or {}).get("itemIds") or []
    if not isinstance(ids, list):
        return error(400, "itemIds must be a list.")
    ids = list(dict.fromkeys(str(i) for i in ids))[:100]
    if not ids:
        return jsonify(warnings=[])
    marks = ", ".join(["%s"] * len(ids))
    rows = query(f"SELECT id, name FROM menu_items WHERE id IN ({marks}) ORDER BY name", tuple(ids))
    return jsonify(warnings=diet.clashes(query, current_user()["id"], rows))


# ---------------------------------------------------------------- addresses
def address_json(row: dict) -> dict:
    out = {
        "id": row["id"],
        "label": row["label"],
        "locationId": row["campus_location_id"],
        "destination": row["destination"],
        "note": row["note"] or "",
        "isDefault": bool(row["is_default"]),
        "createdAt": iso(row["created_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}


def _my_addresses(q, user_id: str) -> list[dict]:
    return q("SELECT * FROM saved_addresses WHERE user_id = %s ORDER BY is_default DESC, created_at DESC, id", (user_id,))


def _address_fields(tx, body: dict, partial: bool) -> dict:
    """Validated column values from a request body. Raises ValueError with a message."""
    cols: dict[str, object] = {}
    if not partial or "label" in body:
        label = str(body.get("label") or "").strip()
        if not label or len(label) > 60:
            raise ValueError("Give the address a name of 1 to 60 characters, like Hostel or Lab.")
        cols["label"] = label
    if not partial or "locationId" in body:
        loc_id = str(body.get("locationId") or "").strip() or None
        if loc_id:
            loc = tx.query_one("SELECT id, name FROM campus_locations WHERE id = %s AND active = TRUE", (loc_id,))
            if not loc:
                raise ValueError("Choose a campus location from the list.")
            cols["_location_name"] = loc["name"]
        cols["campus_location_id"] = loc_id
    if not partial or "destination" in body:
        dest = str(body.get("destination") or "").strip()
        if len(dest) > 160:
            raise ValueError("Destinations can be up to 160 characters.")
        cols["destination"] = dest
    if not partial or "note" in body:
        note = str(body.get("note") or "").strip()
        if len(note) > 255:
            raise ValueError("Notes can be up to 255 characters.")
        cols["note"] = note or None
    if "isDefault" in body:
        cols["is_default"] = bool(body.get("isDefault"))
    # Without free text, the rider sees the campus location's name.
    if "destination" in cols and not cols["destination"]:
        cols["destination"] = cols.get("_location_name") or ""
    cols.pop("_location_name", None)
    return cols


@bp.get("/me/addresses")
@require_role("customer")
def list_addresses():
    return jsonify([address_json(r) for r in _my_addresses(query, current_user()["id"])])


@bp.post("/me/addresses")
@require_role("customer")
def add_address():
    body = request.get_json(silent=True) or {}
    user = current_user()
    with transaction() as tx:
        tx.query_one("SELECT id FROM users WHERE id = %s FOR UPDATE", (user["id"],))  # serialise per customer
        try:
            cols = _address_fields(tx, body, partial=False)
        except ValueError as exc:
            return error(400, str(exc))
        if not cols["destination"]:
            return error(400, "Choose a campus location or type where the rider should come.")
        existing = _my_addresses(tx.query, user["id"])
        if len(existing) >= MAX_ADDRESSES:
            return error(400, f"You can save up to {MAX_ADDRESSES} addresses. Delete one first.")
        make_default = cols.get("is_default", False) or not existing
        if make_default:
            tx.execute("UPDATE saved_addresses SET is_default = FALSE WHERE user_id = %s", (user["id"],))
        address_id = new_id("addr")
        tx.execute(
            """INSERT INTO saved_addresses (id, user_id, label, campus_location_id, destination, note, is_default, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (address_id, user["id"], cols["label"], cols["campus_location_id"], cols["destination"], cols["note"],
             make_default, utcnow()),
        )
        row = tx.query_one("SELECT * FROM saved_addresses WHERE id = %s", (address_id,))
    return jsonify(address_json(row)), 201


@bp.patch("/me/addresses/<address_id>")
@require_role("customer")
def update_address(address_id: str):
    body = request.get_json(silent=True) or {}
    user = current_user()
    with transaction() as tx:
        tx.query_one("SELECT id FROM users WHERE id = %s FOR UPDATE", (user["id"],))
        row = tx.query_one("SELECT * FROM saved_addresses WHERE id = %s AND user_id = %s", (address_id, user["id"]))
        if not row:
            return error(404, "Saved address not found.")
        try:
            cols = _address_fields(tx, body, partial=True)
        except ValueError as exc:
            return error(400, str(exc))
        if "campus_location_id" in cols and "destination" not in cols:
            # Moving the pin without typing a place: follow the new pin's name.
            loc = cols["campus_location_id"] and tx.query_one(
                "SELECT name FROM campus_locations WHERE id = %s", (cols["campus_location_id"],))
            if loc:
                cols["destination"] = loc["name"]
        if "destination" in cols and not cols["destination"]:
            return error(400, "Choose a campus location or type where the rider should come.")
        if cols.get("is_default") is False and row["is_default"]:
            cols.pop("is_default")  # there is always one default; pick another to move it
        if cols.get("is_default"):
            tx.execute("UPDATE saved_addresses SET is_default = FALSE WHERE user_id = %s", (user["id"],))
        if cols:
            sets = ", ".join(f"{c} = %s" for c in cols)
            tx.execute(f"UPDATE saved_addresses SET {sets} WHERE id = %s", (*cols.values(), address_id))
        row = tx.query_one("SELECT * FROM saved_addresses WHERE id = %s", (address_id,))
    return jsonify(address_json(row))


@bp.delete("/me/addresses/<address_id>")
@require_role("customer")
def delete_address(address_id: str):
    user = current_user()
    with transaction() as tx:
        tx.query_one("SELECT id FROM users WHERE id = %s FOR UPDATE", (user["id"],))
        row = tx.query_one("SELECT * FROM saved_addresses WHERE id = %s AND user_id = %s", (address_id, user["id"]))
        if not row:
            return error(404, "Saved address not found.")
        tx.execute("DELETE FROM saved_addresses WHERE id = %s", (address_id,))
        if row["is_default"]:
            nxt = tx.query_one(
                "SELECT id FROM saved_addresses WHERE user_id = %s ORDER BY created_at DESC, id LIMIT 1", (user["id"],))
            if nxt:
                tx.execute("UPDATE saved_addresses SET is_default = TRUE WHERE id = %s", (nxt["id"],))
        rows = _my_addresses(tx.query, user["id"])
    return jsonify([address_json(r) for r in rows])


def address_for_checkout(tx, user_id: str, address_id) -> dict | None:
    """The customer's saved address, or None when it isn't theirs."""
    return tx.query_one("SELECT * FROM saved_addresses WHERE id = %s AND user_id = %s",
                        (str(address_id or ""), user_id))


# ---------------------------------------------------------------- service ratings
def service_rating_json(row: dict) -> dict:
    out = {
        "deliveryRating": row["delivery_rating"],
        "cleanlinessRating": row["cleanliness_rating"],
        "comment": row["comment"] or "",
        "createdAt": iso(row["created_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}


def _stars(body: dict, key: str, label: str) -> int | None:
    value = body.get(key)
    if value in (None, "", 0):
        return None
    try:
        n = round(float(value))
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be 1 to 5 stars.")
    if not 1 <= n <= 5:
        raise ValueError(f"{label} must be 1 to 5 stars.")
    return n


@bp.post("/orders/<order_id>/rating")
@require_role("customer")
def rate_order(order_id: str):
    body = request.get_json(silent=True) or {}
    user = current_user()
    try:
        delivery = _stars(body, "deliveryRating", "Delivery rating")
        cleanliness = _stars(body, "cleanlinessRating", "Cleanliness rating")
    except ValueError as exc:
        return error(400, str(exc))
    comment = str(body.get("comment") or "").strip()
    if len(comment) > 1000:
        return error(400, "Comments can be up to 1,000 characters.")
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s AND customer_id = %s FOR UPDATE", (order_id, user["id"]))
        if not order:
            return error(404, "Order not found.")
        if order["status"] != "delivered":
            return error(409, "You can rate an order once it has been delivered or collected.")
        if tx.query_one("SELECT 1 FROM service_ratings WHERE order_id = %s", (order_id,)):
            return error(409, f"You have already rated order {order_id}.")
        if delivery is not None and (order["fulfillment"] != "delivery" or not order["courier_id"]):
            return error(400, "Only delivered orders brought by a rider get a delivery rating.")
        if delivery is None and cleanliness is None:
            return error(400, "Choose at least one star rating.")
        tx.execute(
            """INSERT INTO service_ratings (id, order_id, customer_id, vendor_id, courier_id, delivery_rating,
                                            cleanliness_rating, comment, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (new_id("sr"), order_id, user["id"], order["vendor_id"],
             order["courier_id"] if order["fulfillment"] == "delivery" else None,
             delivery, cleanliness, comment or None, utcnow()),
        )
        author = short_name(user["name"])
        if cleanliness is not None:
            notify_vendor(tx, order["vendor_id"], f"Cleanliness rated {cleanliness}★",
                          f"{author} on order {order_id}" + (f": “{comment[:60]}”" if comment else ""), "/cafeteria", type="cleanliness_rated")
        if delivery is not None:
            notify(tx, user_id=order["courier_id"], title=f"Delivery rated {delivery}★",
                   body=f"{author} rated your delivery of {order_id}.", href="/courier/earnings", type="delivery_rated")
        log_event(tx, "info", f"{author} rated order {order_id}"
                  + (f" · delivery {delivery}/5" if delivery else "") + (f" · cleanliness {cleanliness}/5" if cleanliness else ""))
        row = tx.query_one("SELECT * FROM service_ratings WHERE order_id = %s", (order_id,))
    return jsonify(service_rating_json(row)), 201


def courier_rating(q, courier_id: str) -> dict:
    row = q("""SELECT AVG(delivery_rating) AS avg, COUNT(delivery_rating) AS n FROM service_ratings
               WHERE courier_id = %s AND delivery_rating IS NOT NULL""", (courier_id,))[0]
    return {"deliveryRating": round(float(row["avg"]), 1) if row["n"] else None, "deliveryRatingCount": int(row["n"])}


__all__ = ["bp", "address_for_checkout", "address_json", "courier_rating", "service_rating_json"]
