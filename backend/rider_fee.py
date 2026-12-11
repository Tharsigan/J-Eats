"""The rider fee on delivery orders (owner's decisions, 11 Dec 2026).

J Eats takes nothing and pays nothing. On a delivery order (money_model v2) the
customer pays the rider in cash at the door, even when the food was paid from the
wallet. The fee depends on the customer's category and on the weather switch the
J Eats admin sets:

    customer             normal   rainy
    student              Rs. 20   Rs. 30
    academic (lecturer)  Rs. 50   Rs. 60
    non-academic         Rs. 10   Rs. 30

The fee is snapshotted on the order (orders.delivery_fee) and never recalculated.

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

FEES = {
    "student": (Decimal("20.00"), Decimal("30.00")),
    "academic": (Decimal("50.00"), Decimal("60.00")),
    "non-academic": (Decimal("10.00"), Decimal("30.00")),
}
MAX_FEE = Decimal("60.00")
CLAIM_WINDOW = timedelta(hours=24)
WEATHER = ("normal", "rainy")


def category(user: dict) -> str:
    """The customer's fee row. No category recorded counts as student."""
    role = user.get("customer_sub_role")
    return role if role in FEES else "student"


def weather(cfg: dict | None) -> str:
    mode = (cfg or {}).get("weather_mode")
    return mode if mode in WEATHER else "normal"


def fee_for(user: dict, cfg: dict | None) -> Decimal:
    normal, rainy = FEES[category(user)]
    return rainy if weather(cfg) == "rainy" else normal


def table() -> list[dict]:
    return [{"category": k, "normal": float(n), "rainy": float(r)} for k, (n, r) in FEES.items()]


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
