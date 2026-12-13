"""Menu items and cafeterias as the frontend sees them (lib/types.ts MenuItem, Vendor).

Shared by the menu, cafeteria and order routes and by Joe (assistant/). This
module never imports from routes/ or assistant/ (tests/test_import_layers.py).
"""
from datetime import datetime, time

from common import local_now, money
from config import SAME_DAY_SLOT_LEAD_MINUTES, SLOT_LEAD_MINUTES


DEFAULT_IMAGE = "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=900&q=80"


def menu_item_json(row: dict, delivery_fee) -> dict:
    tag = row.get("tag")
    return {
        "id": row["id"],
        "name": row["name"],
        "slug": row["slug"],
        "category": row["category"],
        "description": row["description"] or "",
        "price": money(row["price"]),
        "currency": "LKR",
        "image": row["image_url"] or DEFAULT_IMAGE,
        "rating": float(row["rating"]),
        "reviewCount": row["review_count"],
        "prepMinutes": [row["prep_min"], row["prep_max"]],
        "deliveryFrom": money(delivery_fee),
        "stock": row["stock"],
        "maxPerOrder": row["max_per_order"],
        # "Campus favourite" badge (menu_items.featured, added by the optional migration).
        "favourite": bool(row.get("featured", False)),
        "tags": [tag] if tag else [],
        "vendorId": row["vendor_id"],
        "allergens": row["allergens"] or "",
        "available": bool(row["available"]),
        # Dietary labels the item meets (menu_item_tags); attach with diet.attach().
        "dietTags": list(row.get("diet_tags") or []),
    }


def service_averages(q, vendor_ids: list[str]) -> dict[str, dict]:
    """Average cleanliness rating per vendor from service_ratings."""
    out = {v: {"cleanlinessRating": None, "cleanlinessCount": 0} for v in vendor_ids}
    if not vendor_ids:
        return out
    marks = ", ".join(["%s"] * len(vendor_ids))
    for r in q(
        f"""SELECT vendor_id, AVG(cleanliness_rating) AS avg, COUNT(cleanliness_rating) AS n FROM service_ratings
            WHERE vendor_id IN ({marks}) AND cleanliness_rating IS NOT NULL GROUP BY vendor_id""",
        tuple(vendor_ids),
    ):
        out[r["vendor_id"]] = {"cleanlinessRating": round(float(r["avg"]), 1), "cleanlinessCount": int(r["n"])}
    return out


def closing_time(text) -> time | None:
    """vendors.closes_at ("7:00 PM", "7 PM" or "19:00") as a time, or None if it can't be read."""
    raw = " ".join(str(text or "").upper().replace(".", "").split())
    for fmt in ("%I:%M %p", "%I %p", "%I:%M%p", "%I%p", "%H:%M"):
        try:
            return datetime.strptime(raw, fmt).time()
        except ValueError:
            continue
    return None


# Opening hours (owner's decision, 11 Dec 2026): every cafeteria opens at 6:00 AM
# and closes at 8:00 PM unless its cafeteria admin changes the times, and no
# cafeteria may be open after 8:00 PM. A stored closing time later than that
# (or one we can't read) counts as 8:00 PM.
DEFAULT_OPENS_AT = time(6, 0)
LATEST_CLOSE = time(20, 0)


def hours_text(t: time) -> str:
    """time(18, 30) -> "6:30 PM", the format vendors.opens_at / closes_at use."""
    return f"{(t.hour % 12) or 12}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"


def opens_at(row: dict) -> time:
    """When the cafeteria opens today; 6:00 AM if not set or unreadable."""
    return closing_time(row.get("opens_at")) or DEFAULT_OPENS_AT


def closes_at(row: dict) -> time:
    """When the cafeteria closes today, never later than 8:00 PM."""
    closes = closing_time(row.get("closes_at"))
    return LATEST_CLOSE if closes is None or closes > LATEST_CLOSE else closes


def check_hours(opens: time | None, closes: time | None) -> str | None:
    """Why these opening hours can't be saved, or None if they can."""
    if opens is None or closes is None:
        return "Enter times like 6:00 AM or 18:30."
    if closes > LATEST_CLOSE:
        return "Cafeterias must close by 8:00 PM. Choose 8:00 PM or earlier."
    if opens >= closes:
        return "The opening time must be before the closing time."
    return None


def closed_for_today(row: dict, now: datetime | None = None) -> bool:
    """True once campus time has passed the cafeteria's closing time today (8:00 PM at the latest)."""
    return (now or local_now()).time() >= closes_at(row)


def not_open_yet(row: dict, now: datetime | None = None) -> bool:
    """True before the cafeteria's opening time today."""
    return (now or local_now()).time() < opens_at(row)


def slot_outside_hours(row: dict, slot: str) -> bool:
    """True when a pickup/delivery slot ("HH:MM") is before opening or at/after closing."""
    h, m = (int(x) for x in slot.split(":"))
    return not (opens_at(row) <= time(h, m) < closes_at(row))


# Orders must be placed at least this long before their pickup or delivery slot, so the kitchen has time
# to prepare (owner's decision, 10 Dec 2026). Pre-orders and pay-at-the-cafeteria delivery need the
# longer lead, so the customer can still pay at the counter before the verification deadline
# (12 Dec 2026). Both numbers live in config.py.


def slot_lead_minutes(pre_order: bool = False, counter_paid: bool = False) -> int:
    """How far ahead an order with these terms must be placed."""
    return SLOT_LEAD_MINUTES if (pre_order or counter_paid) else SAME_DAY_SLOT_LEAD_MINUTES


def slot_too_soon(slot: str, day, now: datetime | None = None, lead: int | None = None) -> bool:
    """True when `slot` ("HH:MM") on `day` starts less than `lead` minutes from now
    (default SAME_DAY_SLOT_LEAD_MINUTES). Exactly `lead` minutes ahead is allowed.

    Slots on later days are never too soon. A day in the past always is."""
    now = now or local_now()
    lead = SAME_DAY_SLOT_LEAD_MINUTES if lead is None else lead
    if day is None or day == now.date():
        h, m = (int(x) for x in slot.split(":"))
        return (h * 60 + m) - (now.hour * 60 + now.minute) < lead
    if day < now.date():
        return True
    # A later day: only too soon when the lead reaches back past midnight (e.g. a 00:30 slot).
    h, m = (int(x) for x in slot.split(":"))
    days = (day - now.date()).days
    return days * 24 * 60 + (h * 60 + m) - (now.hour * 60 + now.minute) < lead


def is_open(row: dict, now: datetime | None = None) -> bool:
    """Open right now: the switch is on and campus time is inside today's opening hours."""
    return bool(row["open_now"]) and not not_open_yet(row, now) and not closed_for_today(row, now)


def vendor_json(row: dict, with_queue: bool = False) -> dict:
    out = {
        "id": row["id"],
        "name": row["name"],
        "location": row["location"],
        "distanceKm": float(row["distance_km"]),
        # openNow: taking orders for today. acceptingOrders: the cafeteria's own
        # open/closed switch, which still allows pre-orders after closing time.
        "openNow": is_open(row),
        "acceptingOrders": bool(row["open_now"]),
        "closedForToday": bool(row["open_now"]) and closed_for_today(row),
        # Switch is on but it is before today's opening time: orders for later slots still work.
        "notOpenYet": bool(row["open_now"]) and not_open_yet(row),
        "opensAt": hours_text(opens_at(row)),
        "closesAt": hours_text(closes_at(row)),
    }
    if with_queue:
        out["queue"] = row["queue_length"]
    return out


# ---------------------------------------------------------------- finding food
SORTS = {
    "price_asc": "m.price ASC, m.rating DESC, m.name",
    "price_desc": "m.price DESC, m.name",
    "rating": "m.rating DESC, m.review_count DESC, m.name",
    "name": "m.name",
}


def find_items(q, *, text: str | None = None, category: str | None = None, max_price: float | None = None,
               diet_tags: list[str] | None = None, vendor_id: str | None = None, item_ids: list[str] | None = None,
               available_only: bool = True, sort: str = "rating", limit: int = 50) -> list[dict]:
    """menu_items rows (plus vendor_name, vendor_open, diet_tags) matching every filter given.

    "Available" means what a customer can order now: the item is shown
    (available), in stock, and its cafeteria is open. `diet_tags` must already
    be valid ids (diet.clean). `text` matches name, category or description.
    """
    import diet

    where, params = [], []
    if available_only:
        where.append("m.available = TRUE AND m.stock > 0 AND v.open_now = TRUE AND v.archived_at IS NULL")
    if text:
        words = [w for w in str(text).lower().split() if w][:6]
        for w in words:
            like = f"%{w}%"
            where.append("(LOWER(m.name) LIKE %s OR LOWER(m.category) LIKE %s OR LOWER(COALESCE(m.description, '')) LIKE %s)")
            params += [like, like, like]
    if category:
        where.append("LOWER(m.category) = LOWER(%s)")
        params.append(category)
    if max_price is not None:
        where.append("m.price <= %s")
        params.append(max_price)
    if vendor_id:
        where.append("m.vendor_id = %s")
        params.append(vendor_id)
    if item_ids is not None:
        if not item_ids:
            return []
        where.append(f"m.id IN ({', '.join(['%s'] * len(item_ids))})")
        params += list(item_ids)
    if diet_tags:
        marks = ", ".join(["%s"] * len(diet_tags))
        where.append(f"""m.id IN (SELECT item_id FROM menu_item_tags WHERE tag_id IN ({marks})
                                  GROUP BY item_id HAVING COUNT(DISTINCT tag_id) = %s)""")
        params += [*diet_tags, len(diet_tags)]
    sql = ("SELECT m.*, v.name AS vendor_name, v.open_now AS vendor_open FROM menu_items m "
           "JOIN vendors v ON v.id = m.vendor_id"
           + (" WHERE " + " AND ".join(where) if where else "")
           + f" ORDER BY {SORTS.get(sort, SORTS['rating'])} LIMIT %s")
    params.append(max(1, min(int(limit), 200)))
    return diet.attach(q, q(sql, tuple(params)))
