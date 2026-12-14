"""Rider cancellation compensation and outstanding rider charges (owner's final rule, 13 Dec 2026).

One rule: when an order is cancelled after a rider accepted the delivery and the cafeteria is responsible,
the cafeteria pays the rider 100% of that order's own delivery fee (orders.delivery_fee, saved at checkout,
never recalculated; config.CAFETERIA_CANCELLATION_RIDER_COMPENSATION_PERCENTAGE), from its J Eats balance
(finance_accounts vendor:<id>) straight into the rider's wallet. No share by the rider's progress.

    customer cancels (only before preparation)       nothing: no rider can have the delivery yet
    cafeteria cancels, no rider has accepted          nothing
    cafeteria cancels after a rider accepted          the cafeteria pays the whole fee to the rider
    admin cancels, no rider has accepted              nothing
    admin cancels after a rider accepted              by the responsibility the admin records:
                                                      cafeteria -> as above; customer -> an outstanding charge
                                                      on the customer (never from the wallet on its own);
                                                      system -> nothing

"A rider accepted" means the job has a rider and is accepted or picked up (settlement.committed). An
automatic offer the rider hasn't answered is not an assignment.

The cafeteria pays only from money it has: when its J Eats balance is below the fee, nothing moves (no
partial payment, no money created) and an outstanding liability is recorded instead (rider_fee_claims,
payer cafeteria). Admins are told, the rider sees it pending, and an admin settles it later: from the
cafeteria's balance once it is enough, or as cash the cafeteria paid J Eats (with a reference).

The same outstanding record carries a customer's cancellation charge and a rider's unpaid cash fee at
the door (origin unpaid_cash). An admin can confirm a customer's charge (their new orders pause until it
is settled), collect it (cash with a reference; the wallet only with money already there; or the
cafeteria) or reject it. The rider is paid once (journal rider-fee-claim:<order>). Every step writes
rider_fee_claim_actions: who, what, how much, why, and the status before and after.

Nothing here takes money from a wallet on its own, and no wallet or cafeteria balance is made to go below
what it holds.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import finance
from common import InsufficientFunds, has_column, new_id, notify, notify_vendor, rs, utcnow
from config import CAFETERIA_CANCELLATION_RIDER_COMPENSATION_PERCENTAGE

ZERO = Decimal("0.00")
VIA = ("cash", "wallet", "cafeteria")


def ready() -> bool:
    """True once migration 031 has run."""
    return has_column("rider_fee_claims", "fee_basis")


def compensation(fee) -> Decimal:
    """The rider's compensation for a cancel after they accepted: the whole saved delivery fee."""
    pct = Decimal(CAFETERIA_CANCELLATION_RIDER_COMPENSATION_PERCENTAGE)
    return (finance.dec(fee) * pct / Decimal(100)).quantize(finance.CENT, rounding=ROUND_HALF_UP)


def cafeteria_balance(tx, vendor_id: str) -> Decimal:
    """The cafeteria's J Eats balance, locked for the rest of the transaction (what J Eats owes it)."""
    acct = finance.vendor_account(vendor_id)
    tx.execute("INSERT IGNORE INTO finance_accounts (id, kind, vendor_id, balance) VALUES (%s, 'vendor', %s, 0)",
               (acct, vendor_id))
    row = tx.query_one("SELECT balance FROM finance_accounts WHERE id = %s FOR UPDATE", (acct,))
    return finance.dec(row["balance"])


def log_action(tx, claim: dict, action: str, actor_id: str | None, *, from_status: str | None, to_status: str,
               via: str | None = None, reason: str | None = None) -> None:
    if not ready():
        return
    tx.execute("""INSERT INTO rider_fee_claim_actions (claim_id, order_id, actor_id, action, amount, via, reason,
                                                     from_status, to_status, created_at)
                  VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
               (claim["id"], claim["order_id"], actor_id, action, claim["amount"], via, (reason or None) and reason[:300],
                from_status, to_status, utcnow()))


def open_charge(tx, order: dict, rider_id: str, amount: Decimal, *, origin: str, note: str,
                payer: str = "customer") -> str | None:
    """Record what the customer (or the cafeteria) owes the rider. One per order (unique key); returns its
    id, or None when one already exists. Moves no money."""
    if amount <= 0 or tx.query_one("SELECT 1 FROM rider_fee_claims WHERE order_id = %s", (order["id"],)):
        return None
    cid = new_id("rfc")
    now = utcnow()
    tx.execute(
        """INSERT INTO rider_fee_claims (id, order_id, courier_id, customer_id, amount, note, status, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, 'open', %s)""",
        (cid, order["id"], rider_id, order["customer_id"], amount, note[:300], now),
    )
    if has_column("rider_fee_claims", "origin"):
        tx.execute("UPDATE rider_fee_claims SET origin = %s, payer_type = %s, payer_vendor_id = %s WHERE id = %s",
                   (origin, payer, order["vendor_id"] if payer == "cafeteria" else None, cid))
    if ready():
        tx.execute("UPDATE rider_fee_claims SET fee_basis = %s WHERE id = %s", (finance.dec(order["delivery_fee"]), cid))
    claim = tx.query_one("SELECT * FROM rider_fee_claims WHERE id = %s", (cid,))
    log_action(tx, claim, "opened", None, from_status=None, to_status="open", reason=note)
    return cid


def outstanding(query_one, customer_id: str) -> dict | None:
    """The customer's oldest confirmed, unsettled charge, or None."""
    if not ready():
        return None
    return query_one("""SELECT * FROM rider_fee_claims WHERE customer_id = %s AND status = 'open'
                        AND confirmed_at IS NOT NULL AND payer_type = 'customer'
                        ORDER BY confirmed_at LIMIT 1""", (customer_id,))


def ordering_block(query_one, customer_id: str) -> str | None:
    """Why this customer can't place an order now, or None. Only a charge an admin confirmed blocks."""
    c = outstanding(query_one, customer_id)
    if not c:
        return None
    return (f"You have an unpaid charge of {rs(c['amount'])} for {c['order_id']} (the rider's compensation). "
            "Pay it at the J Eats help desk, then you can order again.")


def confirm(tx, claim: dict, admin: dict, note: str | None) -> None:
    tx.execute("UPDATE rider_fee_claims SET confirmed_at = %s, confirmed_by = %s WHERE id = %s",
               (utcnow(), admin["id"], claim["id"]))
    log_action(tx, claim, "confirmed", admin["id"], from_status="open", to_status="confirmed", reason=note)
    notify(tx, user_id=claim["customer_id"], title=f"Unpaid charge · {claim['order_id']}",
           body=f"J Eats confirmed you owe {rs(claim['amount'])} for {claim['order_id']} (the rider's compensation). "
                "Pay it at the J Eats help desk. New orders are paused until it is paid.",
           href="/customer/orders", type="rider_fee_claim")


def collect(tx, claim: dict, admin: dict, via: str, reference: str | None, note: str | None) -> None:
    """Pay the rider and close the charge, in one journal. Raises common.InsufficientFunds (nothing
    written) when `via` is wallet and the customer's wallet doesn't hold the amount."""
    amount, oid = finance.dec(claim["amount"]), claim["order_id"]
    order = tx.query_one("SELECT vendor_id, customer_id FROM orders WHERE id = %s", (oid,)) or {}
    names = finance._names(tx, claim["customer_id"], claim["courier_id"])
    cust, rider = names.get(claim["customer_id"], "Customer"), names.get(claim["courier_id"], "Rider")
    link = dict(vendor_id=order.get("vendor_id"), order_id=oid, ref=oid)
    cancellation = (claim.get("origin") or "unpaid_cash") == "cancellation"
    kind = "rider_compensation" if cancellation else "rider_earning"
    wallet_kind = "compensation" if cancellation else "earning"
    what = "Cancellation compensation" if cancellation else "Unpaid cash fee recovered"
    cafeteria_owes = claim.get("payer_type") == "cafeteria"
    if cafeteria_owes and via == "wallet":
        raise ValueError("a cafeteria's liability is never taken from the customer's wallet")
    if via == "cafeteria":
        # Only money the cafeteria has: never a partial payment, never a balance pushed below zero.
        from common import lock_wallet
        lock_wallet(tx, claim["courier_id"])  # wallets first, then the cafeteria (finance.py lock order)
        if cafeteria_balance(tx, order["vendor_id"]) < amount:
            raise InsufficientFunds()
    with finance.journal(tx, f"rider-fee-claim:{oid}", "rider_fee_claim", order_id=oid, created_by=admin["id"]):
        # Lock order: wallets (customer, then rider) -> platform -> cafeteria, as in finance.py.
        if via == "wallet":
            finance.wallet(tx, claim["customer_id"], "debit", amount, label=f"{what} for your rider · {oid}",
                           kind="payment", user_id=claim["customer_id"], method="internal", party=rider, **link)
        finance.wallet(tx, claim["courier_id"], "credit", amount, label=f"{what} · {oid}", kind=kind,
                       wallet_kind=wallet_kind, ledger_type="payout", user_id=claim["courier_id"], method="internal",
                       party="Cafeteria" if (via == "cafeteria" or cafeteria_owes) else cust, **link)
        if via == "cash":
            # Paid to J Eats in cash: J Eats now owes it to the rider (it sits in the rider's earnings).
            finance.move(tx, "platform", finance.PLATFORM, "debit", amount, kind="payment", method="cash",
                         user_id=None if cafeteria_owes else claim["customer_id"],
                         party="Cafeteria" if cafeteria_owes else cust,
                         label=f"{what} paid in cash · {oid}{f' · {reference}' if reference else ''}", **link)
        elif via == "cafeteria":
            finance.move(tx, "vendor", finance.vendor_account(order["vendor_id"]), "debit", amount,
                         kind="rider_compensation", method="internal", label=f"Rider compensation · {oid}", **link)
    extra = ""
    params = [utcnow(), admin["id"], note]
    if ready():
        extra = ", settled_via = %s, settle_reference = %s"
        params += [via, (reference or None) and reference[:80]]
    if via == "cafeteria" and has_column("rider_fee_claims", "payer_vendor_id"):
        extra += ", payer_type = 'cafeteria', payer_vendor_id = %s"
        params.append(order["vendor_id"])
    tx.execute(f"""UPDATE rider_fee_claims SET status = 'approved', resolved_at = %s, resolved_by = %s,
                   resolve_note = %s{extra} WHERE id = %s""", (*params, claim["id"]))
    if has_column("cancellation_settlements", "rider_status"):
        tx.execute("""UPDATE cancellation_settlements SET rider_paid = %s, rider_status = 'paid'
                      WHERE order_id = %s""", (amount, oid))
    before = "confirmed" if claim.get("confirmed_at") else "open"
    log_action(tx, claim, "collected", admin["id"], from_status=before, to_status="approved", via=via,
               reason=" · ".join(x for x in (reference, note) if x) or None)
    notify(tx, user_id=claim["courier_id"], title=f"{what} paid · {oid}",
           body=f"{rs(amount)} for {oid} is now in your earnings.", href="/courier/earnings", type="rider_fee_claim")
    if not cafeteria_owes:
        how = {"wallet": "from your wallet", "cash": "in cash", "cafeteria": "by the cafeteria"}[via]
        notify(tx, user_id=claim["customer_id"], title=f"Charge settled · {oid}",
               body=f"The {rs(amount)} charge for {oid} was settled {how}. Thank you.", href="/customer/orders",
               type="rider_fee_claim")
    if via == "cafeteria" or cafeteria_owes:
        how = "to your J Eats balance" if via == "cafeteria" else f"as paid in cash{f' ({reference})' if reference else ''}"
        notify_vendor(tx, order["vendor_id"], f"Rider compensation settled · {oid}",
                      f"The {rs(amount)} rider compensation for {oid} was recorded {how}.",
                      "/cafeteria/earnings", type="kitchen_order_cancelled")


def reject(tx, claim: dict, admin: dict, note: str) -> None:
    tx.execute("""UPDATE rider_fee_claims SET status = 'rejected', resolved_at = %s, resolved_by = %s,
                  resolve_note = %s WHERE id = %s""", (utcnow(), admin["id"], note, claim["id"]))
    if has_column("cancellation_settlements", "rider_status"):
        tx.execute("UPDATE cancellation_settlements SET rider_status = 'none' WHERE order_id = %s AND rider_paid = 0",
                   (claim["order_id"],))
    before = "confirmed" if claim.get("confirmed_at") else "open"
    log_action(tx, claim, "rejected", admin["id"], from_status=before, to_status="rejected", reason=note)


def actions_json(rows: list[dict]) -> list[dict]:
    from common import money
    from serializers import iso

    return [{k: v for k, v in {"action": r["action"], "by": r["actor_id"], "amount": money(r["amount"]), "via": r["via"],
                               "reason": r["reason"], "from": r["from_status"], "to": r["to_status"],
                               "at": iso(r["created_at"])}.items() if v is not None} for r in rows]
