"""Menu items and cafeterias as the frontend sees them (lib/types.ts MenuItem, Vendor).

Shared by the menu, cafeteria and order routes and by Joe (assistant/). This
module never imports from routes/ or assistant/ (tests/test_import_layers.py).
"""
from common import money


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


def vendor_json(row: dict, with_queue: bool = False) -> dict:
    out = {
        "id": row["id"],
        "name": row["name"],
        "location": row["location"],
        "distanceKm": float(row["distance_km"]),
        "openNow": bool(row["open_now"]),
        "closesAt": row["closes_at"],
    }
    if with_queue:
        out["queue"] = row["queue_length"]
    return out
