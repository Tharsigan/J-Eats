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

The wallet is optional (owner's decision, 13 Dec 2026, replacing decision D4, rule R1 and D1):
no order, COD included, needs any wallet balance, and nothing is reserved or held in a wallet for
the rider's fee. A customer with Rs. 0 can order, and a wallet-paid order needs only its food.

Complaint: if the customer doesn't pay, the rider reports it within CLAIM_WINDOW. It becomes an
outstanding charge on the customer (rider_fee_claims), the same as a cancellation charge
(settlement.py): never taken from the wallet automatically. A J Eats admin reviews it and records
how it was collected (charges.py).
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


def reserved(q, customer_id: str, now) -> Decimal:
    """Rider fees held in this customer's wallet: none. The wallet is optional (13 Dec 2026), so no order
    reserves anything in it. Kept so the wallet screens and the spending checks need no change."""
    return Decimal("0.00")
