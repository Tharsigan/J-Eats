"""Checkout rules: one canteen per cart, and a cap on live orders.

* A cart holds food from one canteen. A second canteen's food is refused (400):
  the customer places one order, then starts a new cart for the other canteen.
* A customer has at most MAX_ACTIVE_ORDERS live orders (placed, accepted,
  preparing, ready, on the way). A pre-order for a later day doesn't count
  until its day, and placing one isn't capped (it isn't live yet).
* SAME_CANTEEN_LIVE_ORDERS_OK: whether the two live orders may come from the
  same canteen. When False, a second live order from that canteen is refused.

Mirrored in lib/orderRules.ts for the browser demo (same words).
"""
from __future__ import annotations

from datetime import date

MAX_ACTIVE_ORDERS = 2
SAME_CANTEEN_LIVE_ORDERS_OK = True


def counts_as_live(order: dict, today: date) -> bool:
    """A live order, unless it's a pre-order for a later day."""
    day = order.get("scheduled_for")
    if isinstance(day, str):
        day = date.fromisoformat(day[:10])
    return not (order.get("pre_order") and day and day > today)


def check_cart(cart_vendor_ids: list[str], vendors: dict, active: list[dict], today: date,
               for_today: bool = True) -> tuple[int, str] | None:
    """(status, message) when this cart can't be ordered now, else None.

    cart_vendor_ids: the vendor of each cart item. vendors: id -> row with a name.
    active: the customer's orders in a live status (vendor_id, pre_order, scheduled_for).
    for_today: False for a pre-order for a later day (the live-order cap doesn't apply).
    """
    name = lambda vid: (vendors.get(vid) or {}).get("name") or "another canteen"  # noqa: E731
    unique = list(dict.fromkeys(cart_vendor_ids))
    if len(unique) > 1:
        return 400, (f"Your cart has food from {name(unique[0])} and {name(unique[1])}. A cart can hold one canteen: "
                     "order from one, then start a new cart for the other.")
    if not for_today:
        return None
    live = [o for o in active if counts_as_live(o, today)]
    if len(live) >= MAX_ACTIVE_ORDERS:
        return 409, (f"You already have {len(live)} live orders. You can order again once one is delivered, "
                     "collected or cancelled.")
    if unique and not SAME_CANTEEN_LIVE_ORDERS_OK and any(o["vendor_id"] == unique[0] for o in live):
        return 409, (f"You already have a live order from {name(unique[0])}. Wait for it to be delivered or "
                     "collected, or order from another canteen.")
    return None
