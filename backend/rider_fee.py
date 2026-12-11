"""The rider fee on delivery orders (owner's decisions, 11 Dec 2026).

J Eats takes nothing and pays nothing. On a delivery order (money_model v2) the
customer pays the rider in cash at the door, even when the food was paid from the
wallet. The fee depends on the customer's category and on the weather switch the
J Eats admin sets:

    customer             normal   rainy     (starting rates; admins can change them, migration 017)
    student              Rs. 20   Rs. 30
    academic (lecturer)  Rs. 50   Rs. 60
    non-academic         Rs. 10   Rs. 30

The fee is snapshotted on the order (orders.delivery_fee) and never recalculated. Since migration
017 its parts are saved too: fee_category, fee_weather, fee_normal and fee_rain_surcharge
(delivery_fee = fee_normal + fee_rain_surcharge). Older orders keep only the total.

Wallet guarantee (owner's decision D4, 11 Dec 2026): only cash delivery orders (the food
paid at the cafeteria counter) need it; online- and wallet-paid deliveries don't. The wallet
must hold the fee when the order is placed. It stays reserved while the order is active and
for CLAIM_WINDOW after delivery, or while a rider's complaint is open. No money moves for the
reservation; it only lowers what the customer can spend. It is not a payment of the fee.
Decision D1: cash delivery stays off while wallet top-ups are unavailable, so nobody needs a
balance they can't top up (routes/orders.py).

Complaint: if the customer doesn't pay, the rider reports it within CLAIM_WINDOW.
A J Eats admin who approves it moves the fee from the customer's wallet to the
rider's earnings wallet in one balanced journal (rider-fee-claim:<order>).
"""
from datetime import timedelta
from decimal import Decimal

import finance
from common import rs

# Starting rates. Since migration 017 the live rates are in delivery_fee_rates, editable by admins
# (every change recorded in pricing_changes); these are used only before that migration runs.
DEFAULT_FEES = {
    "student": (Decimal("20.00"), Decimal("30.00")),
    "academic": (Decimal("50.00"), Decimal("60.00")),
    "non-academic": (Decimal("10.00"), Decimal("30.00")),
}
FEES = DEFAULT_FEES  # older name, kept for callers that only need the categories
CATEGORIES = tuple(DEFAULT_FEES)
CATEGORY_LABELS = {"student": "Student", "academic": "Lecturer / academic staff", "non-academic": "Non-academic staff"}
MAX_FEE = Decimal("100.00")  # highest rate an admin may set (017 checks the same in the database)
CLAIM_WINDOW = timedelta(hours=24)
WEATHER = ("normal", "rainy")


def ready() -> bool:
    """True once migration 017 (editable rates and the per-order fee breakdown) has run."""
    from common import has_column

    try:
        return has_column("orders", "fee_normal") and has_column("delivery_fee_rates", "rainy_fee")
    except RuntimeError:  # no Flask app (plain unit use): the starting rates apply
        return False


def rates(q=None) -> dict:
    """{category: (normal, rainy)} as set now. `q` is a query (list of rows); pass tx.query inside a
    transaction so the fee and the order are read and written together."""
    if not ready():
        return dict(DEFAULT_FEES)
    if q is None:
        from db import query as q
    out = dict(DEFAULT_FEES)
    for row in q("SELECT category, normal_fee, rainy_fee FROM delivery_fee_rates"):
        if row["category"] in out:
            out[row["category"]] = (finance.dec(row["normal_fee"]), finance.dec(row["rainy_fee"]))
    return out


def category(user: dict) -> str:
    """The customer's fee row. No category recorded counts as student."""
    role = user.get("customer_sub_role")
    return role if role in DEFAULT_FEES else "student"


def weather(cfg: dict | None) -> str:
    mode = (cfg or {}).get("weather_mode")
    return mode if mode in WEATHER else "normal"


def quote(user: dict, cfg: dict | None, table: dict | None = None) -> dict:
    """The fee for this customer now, with its parts: {category, weather, normal, surcharge, final}.
    The surcharge is the category's rainy rate minus its normal rate (0 in normal weather)."""
    table = table if table is not None else rates()
    cat = category(user)
    normal, rainy = table.get(cat, DEFAULT_FEES[cat])
    mode = weather(cfg)
    final = rainy if mode == "rainy" else normal
    return {"category": cat, "weather": mode, "normal": normal, "surcharge": final - normal, "final": final}


def fee_for(user: dict, cfg: dict | None, table: dict | None = None) -> Decimal:
    return quote(user, cfg, table)["final"]


def check_rate(normal, rainy) -> str | None:
    """Why a pair of rates can't be saved, or None. Whole rupees, 0 <= normal <= rainy <= MAX_FEE."""
    for v in (normal, rainy):
        if v != v.to_integral_value():
            return "Delivery fees must be whole rupees."
    if normal < 0:
        return "Delivery fees cannot be negative."
    if rainy < normal:
        return "The rainy fee can't be lower than the normal fee."
    if rainy > MAX_FEE:
        return f"Delivery fees can be up to {rs(MAX_FEE)}."
    return None


def table(fees: dict | None = None) -> list[dict]:
    fees = fees if fees is not None else rates()
    return [{"category": k, "label": CATEGORY_LABELS[k], "normal": float(n), "rainy": float(r)}
            for k, (n, r) in fees.items()]


def fee_json(order: dict) -> dict | None:
    """The fee breakdown saved on an order at checkout (migration 017); None for older orders."""
    from common import money

    if order.get("fee_normal") is None:
        return None
    return {"category": order["fee_category"], "weather": order["fee_weather"], "normal": money(order["fee_normal"]),
            "rainSurcharge": money(order["fee_rain_surcharge"]), "final": money(order["delivery_fee"])}


# Orders whose rider fee is still guaranteed by the customer's wallet.
_RESERVED_SQL = """
    SELECT COALESCE(SUM(o.delivery_fee), 0) AS n
      FROM orders o
     WHERE o.customer_id = %s AND o.money_model = 'v2' AND o.fulfillment = 'delivery' AND o.payment_method = 'cash'
       AND o.status <> 'cancelled' AND o.delivery_fee > 0
       AND NOT EXISTS (SELECT 1 FROM rider_fee_claims c WHERE c.order_id = o.id AND c.status <> 'open')
       AND (o.rider_fee_hold_until IS NULL OR o.rider_fee_hold_until > %s
            OR EXISTS (SELECT 1 FROM rider_fee_claims c WHERE c.order_id = o.id AND c.status = 'open'))
"""


def reserved(q, customer_id: str, now) -> Decimal:
    """Rider fees the wallet must keep for this customer's delivery orders. `q` is a query_one."""
    row = q(_RESERVED_SQL, (customer_id, now))
    return finance.dec(row["n"] if row else 0)


def guarantee_message(fees: Decimal, balance: Decimal, held: Decimal, food: Decimal) -> str:
    free = max(Decimal("0"), balance - held)
    parts = [f"keep {rs(fees)} in your wallet for the rider's fee"]
    if food:
        parts.insert(0, f"pay {rs(food)} for the food")
    held_note = f" ({rs(held)} is already set aside for other deliveries)" if held else ""
    return (f"Your wallet has {rs(free)} free{held_note}. To order this you need to "
            f"{' and '.join(parts)}. You pay the rider in cash; the wallet only guarantees it. Top up first.")
