"""The money ledger: every movement of money writes `financial_transactions`.

Accounts and where their balance lives:

    wallet    a customer's or rider's wallet       wallets.balance (never below 0)
    vendor    what J Eats owes a cafeteria         finance_accounts 'vendor:<id>' (below 0 = it owes J Eats)
    platform  J Eats' own money                    finance_accounts 'platform'
    stall     a fundraising stall                  stalls.raised

Every row moves one account and records its balance after. Rows marked
`external` are money entering or leaving J Eats (card, bank transfer). Every
other row has a matching opposite row on another account, so internal rows
always add up to zero. `reconcile()` checks both.

How an order's money flows (T = order total, S = food subtotal,
C = commission on S, P = rider payout):

    placed, wallet   wallet  -T (payment)     platform +T (sale)
    placed, card     platform +T (sale, external card)
    delivered, cash  platform +T (cash_sale)  vendor -T (cash kept at the counter)
    delivered        vendor +S (vendor_earning)  platform -S
                     vendor -C (platform_fee)    platform +C
                     rider wallet +P (rider_earning)  platform -P   (delivery orders)
    cancelled, paid  platform -T (refund)  then wallet +T, or the card (external)

So J Eats keeps C + delivery fee - discount - P per order, and a cafeteria's
balance is what it is owed for online orders less what it kept for cash ones.

Locks are always taken wallet -> platform -> cafeteria or stall, so two money
changes running at once wait for each other instead of deadlocking.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import notifier
from common import utcnow

CENT = Decimal("0.01")
PLATFORM = "platform"


def dec(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def vendor_account(vendor_id: str) -> str:
    return f"vendor:{vendor_id}"


# ------------------------------------------------------------------ rows
def record(tx, account_type: str, account_id: str | None, *, kind: str, direction: str, amount, balance_after,
           external: bool = False, method: str | None = None, user_id: str | None = None,
           vendor_id: str | None = None, order_id: str | None = None, stall_id: str | None = None,
           ledger_type: str | None = None, party: str | None = None, ref: str | None = None,
           label: str | None = None, created_by: str | None = None) -> None:
    """Insert one ledger row. The caller has already moved the balance."""
    tx.execute(
        """INSERT INTO financial_transactions
             (account_type, account_id, kind, direction, amount, balance_after, external, method, user_id,
              vendor_id, order_id, stall_id, ledger_type, party, ref, label, created_by, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (account_type, account_id, kind, direction, dec(amount), dec(balance_after), bool(external), method, user_id,
         vendor_id, order_id, stall_id, ledger_type, (party or None) and party[:120], (ref or None) and ref[:40],
         (label or None) and label[:160], created_by, utcnow()),
    )


def move(tx, account_type: str, account_id: str, direction: str, amount, **row) -> Decimal | None:
    """Move a vendor, platform or stall balance and record it. Returns the new balance.

    (Wallets move through common.wallet_txn, which also writes wallet_transactions.)
    Amounts of 0 write nothing.
    """
    amount = dec(amount)
    if amount <= 0:
        return None
    signed = amount if direction == "credit" else -amount
    if account_type == "stall":
        row_ = tx.query_one("SELECT raised FROM stalls WHERE id = %s FOR UPDATE", (account_id,))
        balance = dec(row_["raised"]) + signed
        tx.execute("UPDATE stalls SET raised = %s WHERE id = %s", (balance, account_id))
        row.setdefault("stall_id", account_id)
    else:
        if account_type == "vendor":
            vendor_id = account_id.removeprefix("vendor:")
            tx.execute("INSERT IGNORE INTO finance_accounts (id, kind, vendor_id, balance) VALUES (%s, 'vendor', %s, 0)",
                       (account_id, vendor_id))
            row.setdefault("vendor_id", vendor_id)
        else:
            tx.execute("INSERT IGNORE INTO finance_accounts (id, kind, balance) VALUES ('platform', 'platform', 0)")
        acct = tx.query_one("SELECT balance FROM finance_accounts WHERE id = %s FOR UPDATE", (account_id,))
        balance = dec(acct["balance"]) + signed
        tx.execute("UPDATE finance_accounts SET balance = %s WHERE id = %s", (balance, account_id))
    record(tx, account_type, account_id, direction=direction, amount=amount, balance_after=balance, **row)
    return balance


def wallet(tx, owner: str, direction: str, amount, *, label: str, kind: str, wallet_kind: str | None = None,
           ref: str | None = None, **row) -> float:
    """Credit or debit `owner`'s wallet: wallets, wallet_transactions and the ledger together."""
    from common import wallet_txn

    return wallet_txn(tx, owner, label=label, amount=amount, type=direction, kind=wallet_kind or kind, ref=ref,
                      ledger={"kind": kind, **row})


# ------------------------------------------------------------- orders
def _names(tx, *user_ids) -> dict[str, str]:
    ids = [u for u in user_ids if u]
    if not ids:
        return {}
    marks = ", ".join(["%s"] * len(ids))
    return {u["id"]: u["name"] for u in tx.query(f"SELECT id, name FROM users WHERE id IN ({marks})", tuple(ids))}


def order_paid(tx, order: dict, *, party: str | None = None) -> None:
    """The customer has paid an online (wallet or card) order: J Eats holds the money."""
    method = order["payment_method"]
    if party is None:
        party = _names(tx, order["customer_id"]).get(order["customer_id"], "Customer")
    move(tx, "platform", PLATFORM, "credit", order["total"], kind="sale", external=method == "card", method=method,
         user_id=order["customer_id"], vendor_id=order["vendor_id"], order_id=order["id"], ledger_type="sale",
         party=party, ref=order["id"], label=f"Order {order['id']} · {method}")
    notifier.email_receipt(tx, order)


def refund_order(tx, order: dict) -> None:
    """Give back a paid order's total: to the wallet, or to the card."""
    total = dec(order["total"])
    if total <= 0:
        return
    method = order["payment_method"]
    party = _names(tx, order["customer_id"]).get(order["customer_id"], "Customer")
    common = dict(user_id=order["customer_id"], vendor_id=order["vendor_id"], order_id=order["id"])
    if method == "wallet":
        wallet(tx, order["customer_id"], "credit", total, label=f"Refund · {order['id']}", kind="refund",
               ref=order["id"], method="wallet", **common)
    move(tx, "platform", PLATFORM, "debit", total, kind="refund", external=method == "card", method=method,
         ledger_type="refund", party=party, ref=order["id"], label=f"Refund · {order['id']}", **common)
    if method == "card":
        import payments

        payments.refunded(tx, order["payment_ref"], total, order["id"])
    notifier.email_refund(tx, order, total)


def subtotal(order: dict) -> Decimal:
    """Food subtotal: what the cafeteria sold, before the delivery fee and discount."""
    return dec(order["total"]) - dec(order["delivery_fee"]) + dec(order["discount"])


def commission(order: dict, rate=None) -> Decimal:
    rate = dec(order.get("commission_rate") if rate is None else rate)
    return (subtotal(order) * rate / 100).quantize(CENT, rounding=ROUND_HALF_UP)


def order_delivered(tx, order: dict) -> None:
    """Credit the cafeteria for a delivered order, less commission. Runs once per order."""
    fresh = tx.query_one("SELECT settled_at, commission_rate FROM orders WHERE id = %s FOR UPDATE", (order["id"],))
    if fresh["settled_at"]:
        return
    rate = fresh["commission_rate"]
    if rate is None:  # placed before Phase 3: use the cafeteria's current rate
        rate = (tx.query_one("SELECT commission_rate FROM vendors WHERE id = %s", (order["vendor_id"],)) or {}).get(
            "commission_rate", 0)
    vacct = vendor_account(order["vendor_id"])
    party = _names(tx, order["customer_id"]).get(order["customer_id"], "Customer")
    link = dict(user_id=order["customer_id"], vendor_id=order["vendor_id"], order_id=order["id"], ref=order["id"])
    cash = order["payment_method"] == "cash"
    food = subtotal(order)
    fee = commission(order, rate)
    # Platform rows first, then the cafeteria's: every money change locks
    # wallet -> platform -> cafeteria/stall in that order, so two can't deadlock.
    if cash:
        move(tx, "platform", PLATFORM, "credit", order["total"], kind="cash_sale", method="cash", ledger_type="sale",
             party=party, label=f"Cash order {order['id']} · kept by the cafeteria", **link)
    move(tx, "platform", PLATFORM, "debit", food, kind="vendor_earning", method="internal",
         label=f"Cafeteria share · {order['id']}", **link)
    move(tx, "platform", PLATFORM, "credit", fee, kind="platform_fee", method="internal",
         label=f"Commission {dec(rate)}% · {order['id']}", **link)
    if cash:
        move(tx, "vendor", vacct, "debit", order["total"], kind="cash_sale", method="cash",
             label=f"Cash collected · {order['id']}", **link)
    move(tx, "vendor", vacct, "credit", food, kind="vendor_earning", method="internal",
         label=f"Sales · {order['id']}", **link)
    move(tx, "vendor", vacct, "debit", fee, kind="platform_fee", method="internal",
         label=f"Commission {dec(rate)}% · {order['id']}", **link)
    tx.execute("UPDATE orders SET settled_at = %s, commission_rate = %s WHERE id = %s", (utcnow(), rate, order["id"]))


def pay_rider(tx, order: dict, courier_id: str, amount) -> None:
    if dec(amount) <= 0:
        return
    party = _names(tx, courier_id).get(courier_id, "Rider")
    link = dict(user_id=courier_id, vendor_id=order["vendor_id"], order_id=order["id"])
    wallet(tx, courier_id, "credit", amount, label=f"Delivery payout · {order['id']}", kind="rider_earning",
           wallet_kind="earning", ref=order["id"], method="internal", ledger_type="payout", party=party, **link)
    move(tx, "platform", PLATFORM, "debit", amount, kind="rider_earning", method="internal",
         label=f"Rider payout · {order['id']}", ref=order["id"], **link)


# ------------------------------------------------------- reconciliation
def _signed_sums(tx, account_type: str) -> dict[str, dict]:
    rows = tx.query(
        """SELECT account_id,
                  SUM(IF(direction = 'credit', amount, -amount)) AS total,
                  SUBSTRING_INDEX(GROUP_CONCAT(balance_after ORDER BY id DESC), ',', 1) AS last_balance,
                  COUNT(*) AS n
           FROM financial_transactions WHERE account_type = %s GROUP BY account_id""",
        (account_type,),
    )
    return {r["account_id"]: r for r in rows}


def reconcile(tx) -> dict:
    """Check that every balance equals its ledger rows. Returns {ok, checked, problems}."""
    problems: list[dict] = []
    checked = 0

    def check(account_type: str, account_id: str, name: str, balance) -> None:
        nonlocal checked
        checked += 1
        sums = ledger.get(account_type, {}).get(account_id)
        expected = dec(sums["total"]) if sums else Decimal("0.00")
        last = dec(sums["last_balance"]) if sums else Decimal("0.00")
        actual = dec(balance)
        if actual != expected:
            problems.append({"account": f"{account_type}:{account_id}", "name": name, "check": "balance_vs_ledger",
                             "balance": float(actual), "ledger": float(expected),
                             "difference": float(actual - expected)})
        elif sums and last != actual:
            problems.append({"account": f"{account_type}:{account_id}", "name": name, "check": "running_balance",
                             "balance": float(actual), "ledger": float(last), "difference": float(actual - last)})

    ledger = {t: _signed_sums(tx, t) for t in ("wallet", "vendor", "platform", "stall")}
    for w in tx.query("SELECT w.user_id, w.balance, u.name FROM wallets w JOIN users u ON u.id = w.user_id"):
        check("wallet", w["user_id"], w["name"], w["balance"])
    for a in tx.query("""SELECT f.id, f.kind, f.balance, v.name FROM finance_accounts f
                         LEFT JOIN vendors v ON v.id = f.vendor_id"""):
        check(a["kind"], a["id"], a["name"] or "J Eats", a["balance"])
    for s in tx.query("SELECT id, name, raised FROM stalls"):
        check("stall", s["id"], s["name"], s["raised"])
    # Rows for accounts that no longer have a balance holder.
    known = {("wallet", w["user_id"]) for w in tx.query("SELECT user_id FROM wallets")}
    known |= {(a["kind"], a["id"]) for a in tx.query("SELECT id, kind FROM finance_accounts")}
    known |= {("stall", s["id"]) for s in tx.query("SELECT id FROM stalls")}
    for account_type, rows in ledger.items():
        for account_id, sums in rows.items():
            if (account_type, account_id) not in known and dec(sums["total"]) != 0:
                problems.append({"account": f"{account_type}:{account_id}", "name": None, "check": "orphan_rows",
                                 "balance": 0, "ledger": float(dec(sums["total"])),
                                 "difference": float(-dec(sums["total"]))})

    internal = tx.query_one(
        """SELECT COALESCE(SUM(IF(direction = 'credit', amount, -amount)), 0) AS net FROM financial_transactions
           WHERE external = FALSE AND kind <> 'opening' AND account_type <> 'legacy'"""
    )
    if dec(internal["net"]) != 0:
        problems.append({"account": None, "name": None, "check": "internal_transfers",
                         "balance": 0, "ledger": float(dec(internal["net"])),
                         "difference": float(-dec(internal["net"]))})
    return {"ok": not problems, "checked": checked, "problems": problems}
