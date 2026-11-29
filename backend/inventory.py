"""Stock changes for menu items. Every change goes through `move_stock`.

It writes one `inventory_movements` row per change, hides an item when its
stock reaches 0 (and shows it again on restock, unless the cafeteria hid it
by hand), and tells the cafeteria when stock drops to its low-stock threshold.

Reasons: sale (order placed), cancel (order cancelled or rejected, stock goes
back), restock / adjustment (the cafeteria edited the number), opening (the
daily opening stock was applied by the background job), waste (the cafeteria
threw food away; counted apart from corrections in the analytics).
"""
from common import log_event, notify_vendor, utcnow

REASONS = ("sale", "cancel", "restock", "adjustment", "opening", "waste")


def move_stock(tx, item_id: str, change: int, reason: str, *, order_id: str | None = None,
               actor_id: str | None = None, note: str | None = None) -> dict:
    """Add `change` (negative to take away) to an item's stock. Returns the updated item row.

    Locks the item row. Stock never goes below 0: the caller checks first, and
    the CHECK constraint on menu_items.stock is the last line of defence.
    """
    if reason not in REASONS:
        raise ValueError(f"unknown stock reason {reason!r}")
    item = tx.query_one("SELECT * FROM menu_items WHERE id = %s FOR UPDATE", (item_id,))
    if item is None:
        raise LookupError(item_id)
    before = int(item["stock"])
    after = before + int(change)
    available, auto_hidden = bool(item["available"]), bool(item["auto_hidden"])
    if after <= 0 and available:
        available, auto_hidden = False, True
    elif after > 0 and auto_hidden:
        available, auto_hidden = True, False
    tx.execute(
        "UPDATE menu_items SET stock = %s, available = %s, auto_hidden = %s WHERE id = %s",
        (after, available, auto_hidden, item_id),
    )
    if change:
        tx.execute(
            """INSERT INTO inventory_movements (item_id, vendor_id, reason, change_qty, stock_after, order_id,
                                                actor_id, note, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (item_id, item["vendor_id"], reason, int(change), after, order_id, actor_id, (note or None) and note[:255], utcnow()),
        )
    _alerts(tx, item, before, after, available, auto_hidden)
    return {**item, "stock": after, "available": available, "auto_hidden": auto_hidden}


def _alerts(tx, item: dict, before: int, after: int, available: bool, auto_hidden: bool) -> None:
    name, threshold = item["name"], int(item["low_stock_threshold"])
    if after <= 0 < before and auto_hidden:
        notify_vendor(tx, item["vendor_id"], f"Sold out · {name}",
                      f"{name} is out of stock and hidden from the menu. Add stock to show it again.", "/cafeteria/menu", type="sold_out")
        log_event(tx, "warn", f"Sold out: {name} (hidden from the menu)")
    elif 0 < after <= threshold < before:
        notify_vendor(tx, item["vendor_id"], f"Low stock · {name}", f"Only {after} left.", "/cafeteria/menu", type="low_stock")
        log_event(tx, "warn", f"Stock low: {name} ({after})")
    elif before <= 0 < after and available and item["auto_hidden"]:
        log_event(tx, "info", f"{name} restocked ({after}) and back on the menu")


def set_stock(tx, item_id: str, new_stock: int, *, actor_id: str | None, reason: str | None = None,
              note: str | None = None) -> dict:
    """Set stock to an exact number, recorded as restock (up) or adjustment (down)."""
    item = tx.query_one("SELECT stock FROM menu_items WHERE id = %s FOR UPDATE", (item_id,))
    change = int(new_stock) - int(item["stock"])
    return move_stock(tx, item_id, change, reason or ("restock" if change > 0 else "adjustment"),
                      actor_id=actor_id, note=note)


def movement_json(row: dict) -> dict:
    from serializers import iso

    out = {
        "id": row["id"],
        "itemId": row["item_id"],
        "itemName": row.get("item_name"),
        "reason": row["reason"],
        "change": row["change_qty"],
        "stockAfter": row["stock_after"],
        "orderId": row["order_id"],
        "actorId": row["actor_id"],
        "actorName": row.get("actor_name"),
        "note": row["note"],
        "at": iso(row["created_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}
