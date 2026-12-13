"""Orders as the frontend sees them (lib/types.ts Order), plus service ratings.

Shared by the order, customer, courier and admin routes and by Joe. Read only:
status changes stay in order_flow.py. Never imports from routes/ or assistant/.
"""
from catalog import DEFAULT_IMAGE
from common import money
from db import query
from order_flow import prep_from
import rider_fee
import settlement
from serializers import iso


def service_rating_json(row: dict) -> dict:
    out = {
        "deliveryRating": row["delivery_rating"],
        "cleanlinessRating": row["cleanliness_rating"],
        "comment": row["comment"] or "",
        "createdAt": iso(row["created_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}


def courier_rating(q, courier_id: str) -> dict:
    row = q("""SELECT AVG(delivery_rating) AS avg, COUNT(delivery_rating) AS n FROM service_ratings
               WHERE courier_id = %s AND delivery_rating IS NOT NULL""", (courier_id,))[0]
    return {"deliveryRating": round(float(row["avg"]), 1) if row["n"] else None, "deliveryRatingCount": int(row["n"])}


def orders_json(rows: list[dict], q=query, show_code: bool = False) -> list[dict]:
    """Order rows -> the frontend Order type (lines, timeline, names, job).

    `show_code` adds the delivery handover code: only for the customer and admins.
    """
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    marks = ", ".join(["%s"] * len(ids))
    lines = q(
        f"""SELECT l.*, m.name, m.image_url FROM order_lines l JOIN menu_items m ON m.id = l.item_id
            WHERE l.order_id IN ({marks}) ORDER BY l.id""",
        tuple(ids),
    )
    history = q(f"SELECT * FROM order_status_history WHERE order_id IN ({marks}) ORDER BY at, id", tuple(ids))
    jobs = q(f"SELECT id, order_id, courier_id, status FROM courier_jobs WHERE order_id IN ({marks})", tuple(ids))
    settled, counter, refunds = {}, {}, {}
    if settlement.ready():
        settled = {r["order_id"]: r for r in q(f"SELECT * FROM cancellation_settlements WHERE order_id IN ({marks})",
                                                tuple(ids))}
        refs = sorted({r["payment_ref"] for r in rows if r.get("payment_ref") and r["payment_method"] == "cash"})
        if refs:
            rmarks = ", ".join(["%s"] * len(refs))
            counter = {p["ref"]: p for p in q(f"SELECT * FROM payments WHERE provider = 'cafeteria' AND ref IN ({rmarks})",
                                               tuple(refs))}
        for f in q(f"SELECT * FROM refunds WHERE order_id IN ({marks}) ORDER BY seq", tuple(ids)):
            refunds.setdefault(f["order_id"], []).append(f)
    rated = {s["order_id"]: s for s in q(f"SELECT * FROM service_ratings WHERE order_id IN ({marks})", tuple(ids))}
    people = {r["customer_id"] for r in rows} | {r["courier_id"] for r in rows if r["courier_id"]}
    pmarks = ", ".join(["%s"] * len(people))
    names = {u["id"]: u["name"] for u in q(f"SELECT id, name FROM users WHERE id IN ({pmarks})", tuple(people))}
    vendor_rows = {v["id"]: v for v in q("SELECT id, name, location FROM vendors")}
    vendors = {vid: v["name"] for vid, v in vendor_rows.items()}
    by_order: dict[str, dict] = {i: {"lines": [], "timeline": [], "job": None} for i in ids}
    for l in lines:
        by_order[l["order_id"]]["lines"].append(l)
    for h in history:
        by_order[h["order_id"]]["timeline"].append(h)
    for j in jobs:
        by_order[j["order_id"]]["job"] = j["id"]
        by_order[j["order_id"]]["job_row"] = j

    out = []
    for r in rows:
        extra = by_order[r["id"]]
        olines = [
            {
                "itemId": l["item_id"],
                "name": l["name"],
                "qty": l["qty"],
                "unitPrice": money(l["unit_price"]),
                "spice": l["spice"],
                "notes": l["notes"] or "",
                "image": l["image_url"] or DEFAULT_IMAGE,
            }
            for l in extra["lines"]
        ]
        vendor_name = vendors.get(r["vendor_id"])
        o = {
            "id": r["id"],
            "customerId": r["customer_id"],
            "customerName": names.get(r["customer_id"], "Customer"),
            "vendorId": r["vendor_id"],
            "vendorName": vendor_name,
            # Where the cafeteria is: cash delivery customers go there to pay for the food.
            "vendorLocation": (vendor_rows.get(r["vendor_id"]) or {}).get("location"),
            "items": [{"name": l["name"], "qty": l["qty"], "price": money(l["unitPrice"] * l["qty"])} for l in olines],
            "lines": olines,
            "total": money(r["total"]),
            "deliveryFee": money(r["delivery_fee"]),
            # Its parts as saved at checkout (migration 017); null for older orders.
            "feeBreakdown": rider_fee.fee_json(r),
            # v2 (from 11 Dec 2026): the delivery fee is the rider's, paid in cash at the door, not in total.
            "riderFeeCash": r.get("money_model") == "v2" and r["fulfillment"] == "delivery",
            "discount": money(r["discount"]) or None,
            "promoCode": r["promo_code"],
            "status": r["status"],
            "fulfillment": r["fulfillment"],
            "payment": r["payment_method"],
            "paymentStatus": r["payment_status"],
            "paymentRef": r["payment_ref"],
            "placedAt": iso(r["created_at"]),
            "createdAt": iso(r["created_at"]),
            "pickupPoint": vendor_name if r["fulfillment"] == "pickup" else r["destination"],
            "destination": r["destination"],
        # Live tracking: the verified drop-off point chosen at checkout (or changed before pickup).
        "dropoff": ({"locationId": r["drop_location_id"], "lat": float(r["drop_lat"]), "lng": float(r["drop_lng"]),
                     "note": r.get("drop_note")} if r.get("drop_lat") is not None else None),
            "slot": r["slot"],
            "scheduledFor": iso(r["scheduled_for"]),
            "preOrder": bool(r["pre_order"]),
            # When the kitchen may start a pre-order or a cash delivery order (UTC). Before then
            # "Start preparing" is refused.
            "prepFrom": iso(prep_from(r)),
            "notes": r["notes"],
            "cancelReason": r["cancel_reason"],
            # Who cancelled: customer, cafeteria, admin or system (the last cancel in the history).
            "cancelledBy": next((h["actor_role"] for h in reversed(extra["timeline"]) if h["status"] == "cancelled"), None)
            if r["status"] == "cancelled" else None,
            "reviewed": bool(r["reviewed"]),
            "courierId": r["courier_id"],
            "courierName": names.get(r["courier_id"]) if r["courier_id"] else None,
            "jobId": extra["job"],
            "pickupToken": r["pickup_token"],
            "serviceRating": service_rating_json(rated[r["id"]]) if r["id"] in rated else None,
            "handoverCode": r["handover_code"] if show_code else None,
            # Cash delivery: the food is paid at the cafeteria counter and verified there before delivery.
            "counterPayment": settlement.counter_json(counter.get(r.get("payment_ref")), r),
            "refunds": [settlement.refund_json(f) for f in refunds.get(r["id"], [])] or None,
            # What a cancel did with the money; and, while the customer may still cancel, what it would do.
            "settlement": settlement.settlement_json(settled.get(r["id"])),
            "cancelQuote": (settlement.quote_json(settlement.quote(r, extra.get("job_row"), "customer"))
                            if settlement.ready() and r.get("money_model") == "v2" and r["status"] in ("placed", "accepted")
                            else None),
            "timeline": [
                {k: v for k, v in {"status": h["status"], "at": iso(h["at"]), "note": h["note"],
                                   "by": h["actor_role"]}.items() if v is not None}
                for h in extra["timeline"]
            ],
        }
        out.append({k: v for k, v in o.items() if v is not None})
    return out


def one_order(order_id: str, q=query, show_code: bool = False) -> dict:
    rows = q("SELECT * FROM orders WHERE id = %s", (order_id,))
    return orders_json(rows, q, show_code)[0]
