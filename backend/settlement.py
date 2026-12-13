"""Cancellation settlement, cafeteria-verified cash payments and refunds (owner's decisions, 11 Dec 2026:
"spec rules" and the revised delivery payment architecture; cancellation rules revised 13 Dec 2026).

Food (orders.total, after any discount): every cancel refunds 100% of what was paid for the food,
whoever cancels and whoever is at fault. The rider fee is never part of it.

    order stage        customer may cancel?                      refund
    placed             yes                                       100%
    accepted           yes, while preparation has not started    100%
    preparing          no                                        (cafeteria/admin cancel: 100%)
    ready              no                                        (cafeteria/admin cancel: 100%)
    out for delivery   no                                        (admin cancel: 100%)

Acceptance alone does not stop a customer cancel: only the kitchen's "Start preparing" step
(status preparing) does. order_flow.TRANSITIONS enforces it under the order's row lock, so a cancel
and a "Start preparing" on the same order run one after the other and only one can win.

Until 13 Dec 2026 a customer who cancelled after the kitchen accepted got 50% back and the cafeteria
kept the other 50% (journal rows kind cancel_retention, cancellation_settlements.cafeteria_kept). That
rule is gone for new cancels. Cancels already settled under it keep their rows, and the readers below
(settlement_json, customer_note, refund_returned) still show them as they were.

What was paid for the food ("food_paid"):
    wallet or card order    the order total, once paid
    cash delivery order     the order total, once cafeteria staff verified it was paid at their counter
    cash pickup order       nothing until collection (it can't be cancelled after that)

Cash delivery (the rider never carries food money): the customer pays the whole food bill at the
cafeteria counter; staff record it with the receipt number at least DIRECT_PAY_LEAD (30 minutes,
config.DIRECT_PAY_LEAD_MINUTES) before the delivery slot, or the order is cancelled automatically. The
kitchen can't accept, start, finish or hand over the order until that payment is verified
(food_payment_block). The rider collects only the delivery fee.

Rider ("committed" = a rider has accepted the job: courier_jobs accepted or picked): 100% of the order's
saved delivery fee (charges.py, config.CAFETERIA_CANCELLATION_RIDER_COMPENSATION_PERCENTAGE):
    cafeteria at fault      the cafeteria pays it from its J Eats balance into the rider's wallet, in the
                            cancel journal; if its balance is short, nothing moves and an outstanding
                            liability is recorded for an admin to settle (charges.py)
    customer at fault       (admin cancels only) a cancellation charge on the customer, never taken from
                            the wallet; the rider is paid once J Eats collects it (charges.collect)
    J Eats/system           nobody pays (system cancels happen before any rider exists)
A customer's own cancel never owes a rider anything: it is allowed only before preparation.
J Eats itself never takes or pays anything: every journal moves money between customer, cafeteria and rider.

Example: food Rs. 120, fee Rs. 20, paid from the wallet.
    customer cancels at placed or accepted       customer +120, cafeteria 0,   rider 0
    admin cancel, customer at fault, rider owed  customer +120, cafeteria 0,   rider 20 (from the customer's wallet)
    cafeteria cancels after a rider accepted     customer +120, cafeteria -20, rider 20

Every cancel writes one balanced journal `cancel:<order>`, one cancellation_settlements row and
one refunds row per refund, naming its source (online, wallet, cafeteria_direct). Card refunds stay
`pending` until staff record that they sent them; a counter-paid refund is the cafeteria's to hand
back in cash and stays `pending` until the cafeteria records it (journal `direct-refund:<refund>`).
"""
from __future__ import annotations

import contextlib
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

import finance
from config import DIRECT_PAY_LEAD_MINUTES
from common import has_column, local_now, new_id, notify, rs, utcnow

CUSTOMER_CANCEL_STAGES = ("placed", "accepted")  # before the kitchen starts preparing
PREP_STARTED_MESSAGE = ("Your cafeteria has started preparing your food. Orders cannot be cancelled once food "
                        "preparation has started.")
DIRECT_PAY_LEAD = timedelta(minutes=DIRECT_PAY_LEAD_MINUTES)  # counter payment verified this long before the slot
DEFAULT_SLOT = "12:00"
FAULTS = ("customer", "cafeteria", "system")
ZERO = Decimal("0.00")


def ready() -> bool:
    return has_column("payments", "receipt_ref")


def is_direct(order: dict) -> bool:
    """A cash delivery order: the food is paid at the cafeteria counter before delivery."""
    return order["payment_method"] == "cash" and order["fulfillment"] == "delivery"


def scheduled_at(order: dict) -> datetime | None:
    """The order's delivery slot as naive UTC (its day, or the day it was placed, plus its slot)."""
    if not order.get("slot") and not order.get("pre_order"):
        return None
    tz = local_now().tzinfo
    day = order.get("scheduled_for") or order["created_at"].replace(tzinfo=timezone.utc).astimezone(tz).date()
    hh, mm = (int(x) for x in (order.get("slot") or DEFAULT_SLOT).split(":"))
    return datetime.combine(day, time(hh, mm), tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)


def verify_by(order: dict) -> datetime | None:
    """The last moment cafeteria staff may verify a counter payment for this order."""
    at = scheduled_at(order)
    return at - DIRECT_PAY_LEAD if at else None


def awaiting_direct_pay(query_one, order: dict) -> bool:
    """True while a cash delivery order waits for its counter payment. Cash delivery orders placed
    before the counter-payment rule have no such payment and are not held up."""
    if not (is_direct(order) and order["payment_status"] == "pending" and order.get("payment_ref")):
        return False
    return bool(query_one("SELECT 1 FROM payments WHERE ref = %s AND provider = 'cafeteria' AND status = 'pending'",
                          (order["payment_ref"],)))


def food_payment_block(query_one, order: dict) -> str | None:
    """Why the kitchen may not move this order forward yet, or None.

    The payment gate for cash delivery: the food must have been paid at the cafeteria counter and
    verified by its staff. Checked on every kitchen step (accept, start preparing, ready, out for
    delivery, delivered) for every role, so no API call can get round it. Orders with no counter
    payment row (wallet, card, pickup, or cash delivery placed before the rule) are not held up."""
    if not (is_direct(order) and order.get("payment_ref")):
        return None
    pay = query_one("SELECT status FROM payments WHERE ref = %s AND provider = 'cafeteria' AND vendor_id = %s",
                    (order["payment_ref"], order["vendor_id"]))
    if not pay:
        return None
    if pay["status"] == "paid" and order["payment_status"] != "pending":
        return None
    if pay["status"] == "pending":
        return (f"The customer pays {rs(order['total'])} for this food at your counter. Confirm the payment before "
                "accepting or preparing the order.")
    if pay["status"] == "failed":
        return "The counter payment for this order was rejected, so it can't be prepared."
    return "The counter payment for this order was never verified, so it can't be prepared."


def close_direct_payment(tx, order: dict, actor: dict) -> None:
    """A cash delivery order is cancelled before its counter payment was taken: close that payment so
    it can't be verified later. `expired` when the system cancelled it at the deadline. Idempotent."""
    if not (is_direct(order) and order.get("payment_ref")):
        return
    note = ("Expired: not verified before the deadline" if actor.get("role") == "system"
            else "Order cancelled before payment")
    tx.execute("""UPDATE payments SET status = 'cancelled', status_message = %s
                  WHERE ref = %s AND provider = 'cafeteria' AND status = 'pending'""", (note, order["payment_ref"]))


def food_paid(order: dict) -> Decimal:
    """What was paid for this order's food so far."""
    if order["payment_method"] in ("wallet", "card") or is_direct(order):
        return finance.dec(order["total"]) if order["payment_status"] == "paid" else ZERO
    return ZERO


def refund_source(order: dict) -> str:
    return {"card": "online", "wallet": "wallet"}.get(order["payment_method"], "cafeteria_direct")


def committed(job: dict | None) -> bool:
    return bool(job and job.get("courier_id") and job.get("status") in ("accepted", "picked"))


def quote(order: dict, job: dict | None, fault: str) -> dict:
    """What a cancel would do now. Pure: moves nothing.

    The food refund and the rider's compensation are two separate decisions: the food is always
    refunded in full; a rider who had accepted the delivery is owed the whole saved delivery fee
    (charges.compensation), paid by whoever was responsible (customer or cafeteria; nobody for system)."""
    import charges

    paid = food_paid(order)
    kept = ZERO  # the cafeteria keeps nothing: every cancel refunds all the food paid (13 Dec 2026)
    fee = finance.dec(order["delivery_fee"]) if (finance.is_v2(order) and order["fulfillment"] == "delivery") else ZERO
    owed = charges.compensation(fee) if committed(job) and fault in ("customer", "cafeteria") else ZERO
    return {
        "stage": order["status"], "fault": fault, "foodTotal": finance.dec(order["total"]), "foodPaid": paid,
        "cafeteriaKept": kept, "customerRefund": paid - kept, "riderCommitted": committed(job),
        "riderId": job["courier_id"] if committed(job) else None,
        "riderFee": owed, "riderPayer": fault if owed > 0 else "none",
    }


def quote_json(q: dict) -> dict:
    from common import money

    return {"stage": q["stage"], "fault": q["fault"], "foodTotal": money(q["foodTotal"]), "foodPaid": money(q["foodPaid"]),
            "cafeteriaKept": money(q["cafeteriaKept"]), "customerRefund": money(q["customerRefund"]),
            "riderCommitted": q["riderCommitted"], "riderFee": money(q["riderFee"]), "riderPayer": q["riderPayer"]}


def _refund_row(tx, order: dict, source: str, destination: str, amount: Decimal, status: str) -> str:
    rid = new_id("rf")
    now = utcnow()
    tx.execute(
        """INSERT INTO refunds (id, order_id, customer_id, source, destination, amount, status, payment_ref,
                                created_at, resolved_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (rid, order["id"], order["customer_id"], source, destination, amount, status, order["payment_ref"], now,
         now if status == "completed" else None),
    )
    return rid


def settle(tx, order: dict, job: dict | None, actor: dict, fault: str) -> str:
    """Settle a cancel: the 100% food refund and any rider compensation, in one journal.

    The caller holds the order (and job) locks and has checked the transition. Returns the
    order's new payment_status."""
    if fault not in FAULTS:
        raise ValueError(f"unknown fault {fault!r}")
    import charges

    q = quote(order, job, fault)
    names = finance._names(tx, order["customer_id"], q["riderId"])
    cust = names.get(order["customer_id"], "Customer")
    oid, vid, method = order["id"], order["vendor_id"], order["payment_method"]
    vacct = finance.vendor_account(vid)
    link = dict(vendor_id=vid, order_id=oid, ref=oid)
    refund, fee = q["customerRefund"], q["riderFee"]
    cafeteria_pays = fee > 0 and q["riderPayer"] == "cafeteria"
    if cafeteria_pays:
        # Lock the rider's wallet, then the cafeteria's balance (finance.py lock order), and pay only from
        # money the cafeteria has: if it is short, nothing moves and the liability is recorded below.
        from common import lock_wallet
        lock_wallet(tx, q["riderId"])
        cafeteria_pays = charges.cafeteria_balance(tx, vid) >= fee
    is_card = method == "card"
    is_cash = method == "cash"  # paid at the counter: the cafeteria hands the cash back (refund_returned)
    live_card = False
    rider_paid = ZERO
    moves = (refund > 0 and not is_cash) or cafeteria_pays
    # Nothing paid and no rider to pay: no journal (an empty one would only be noise).
    book = (finance.journal(tx, f"cancel:{oid}", "cancel", order_id=oid, created_by=actor.get("id")) if moves
            else contextlib.nullcontext())
    with book:
        # Lock order: wallets (customer, then rider) -> platform -> cafeteria, as in finance.py.
        if refund > 0 and method == "wallet":
            finance.wallet(tx, order["customer_id"], "credit", refund, label=f"Refund · {oid}", kind="refund",
                           user_id=order["customer_id"], method="wallet", party=cust, **link)
        # Customer at fault: never taken from the wallet (the wallet is optional, 13 Dec 2026). It becomes a
        # cancellation charge the customer owes (charges.open_charge, below); the rider is paid when it is collected.
        if cafeteria_pays:
            finance.wallet(tx, q["riderId"], "credit", fee, label=f"Cancelled delivery · {oid}",
                           kind="rider_compensation", wallet_kind="compensation", user_id=q["riderId"],
                           method="internal", ledger_type="payout", party="Cafeteria", **link)
            rider_paid = fee
        if refund > 0 and not is_cash:
            finance.move(tx, "platform", finance.PLATFORM, "debit", refund, kind="refund", external=is_card,
                         method=method if is_card else "wallet", user_id=order["customer_id"], ledger_type="refund",
                         party=cust, label=f"Refund · {oid}", **link)
        if cafeteria_pays:
            finance.move(tx, "vendor", vacct, "debit", fee, kind="rider_compensation", method="internal",
                         label=f"Rider compensation (100% of the delivery fee) · {oid}", **link)

    if refund > 0:
        if is_card:
            import payments

            live_card = payments.refund_requested(tx, order["payment_ref"], refund, oid)
            _refund_row(tx, order, "online", "card", refund, "pending" if live_card else "completed")
        elif is_cash:
            _refund_row(tx, order, "cafeteria_direct", "cash", refund, "pending")
        else:
            _refund_row(tx, order, "wallet", "wallet", refund, "completed")

    tx.execute(
        """INSERT INTO cancellation_settlements (order_id, stage, rider_committed, fault, cancelled_by, cancelled_role,
               food_total, food_paid, cafeteria_kept, customer_refund, rider_id, rider_fee, rider_paid, rider_payer,
               created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (oid, q["stage"], q["riderCommitted"], fault, actor.get("id"), actor["role"], q["foodTotal"], q["foodPaid"],
         ZERO, refund, q["riderId"], fee, rider_paid, q["riderPayer"], utcnow()),
    )
    tx.execute("UPDATE orders SET settled_at = %s WHERE id = %s", (utcnow(), oid))
    _tell(tx, order, q, rider_paid, live_card)
    if fee > 0 and rider_paid < fee:
        payer = q["riderPayer"]
        charges.open_charge(tx, order, q["riderId"], fee, origin="cancellation", payer=payer,
                            note=(f"Cafeteria cancelled after the rider accepted; its J Eats balance couldn't cover "
                                  f"{fee}." if payer == "cafeteria" else
                                  f"Cancelled after the rider accepted; the customer was responsible. {fee} owed."))
        if has_column("cancellation_settlements", "rider_status"):
            tx.execute("UPDATE cancellation_settlements SET rider_status = 'claim' WHERE order_id = %s", (oid,))
        notify(tx, user_id=q["riderId"], title=f"Compensation pending · {oid}",
               body=f"{oid} was cancelled after you accepted it. You are owed {rs(fee)}; J Eats settles it and pays it "
                    "into your wallet. You don't need to collect anything.",
               href="/courier/earnings", type="delivery_earning")
        if payer == "customer":
            notify(tx, user_id=order["customer_id"], title=f"Cancellation charge · {oid}",
                   body=f"{oid} was cancelled after your rider had accepted it. A cancellation charge of {rs(fee)} for "
                        "the rider is due. Nothing was taken from your wallet; J Eats will contact you to settle it.",
                   href="/customer/orders", type="rider_fee_claim")
        else:
            from common import notify_vendor
            notify_vendor(tx, vid, f"Rider compensation owed · {oid}",
                          f"You cancelled {oid} after a rider accepted it. You owe the rider {rs(fee)} (the delivery fee), "
                          "but your J Eats balance can't cover it. J Eats will settle it with you.",
                          "/cafeteria/earnings", type="kitchen_order_cancelled")
        notify(tx, role="admin", title=f"Rider compensation to settle · {oid}",
               body=f"{oid}: the {'cafeteria' if payer == 'cafeteria' else 'customer'} owes the rider {rs(fee)}"
                    f"{' (its balance was too low)' if payer == 'cafeteria' else ''}.",
               href="/admin/rider-fees", type="rider_fee_claim")
    elif fee > 0 and has_column("cancellation_settlements", "rider_status"):
        tx.execute("UPDATE cancellation_settlements SET rider_status = 'paid' WHERE order_id = %s", (oid,))
    if refund > 0 and not is_cash:
        import notifier

        notifier.email_refund(tx, order, refund)

    if order["payment_status"] == "paid" and (method in ("wallet", "card") or is_direct(order)):
        if live_card or (is_cash and refund > 0):
            return "refund_pending"
        return "refunded"
    return order["payment_status"]


def _tell(tx, order: dict, q: dict, rider_paid: Decimal, live_card: bool) -> None:
    oid = order["id"]
    if q["riderId"] and rider_paid > 0:
        notify(tx, user_id=q["riderId"], title=f"Paid for cancelled {oid}",
               body=f"{oid} was cancelled after you accepted it. {rs(rider_paid)} is in your earnings.",
               href="/courier/earnings", type="delivery_earning")
    if q["riderPayer"] == "cafeteria" and rider_paid > 0:
        from common import notify_vendor

        notify_vendor(tx, order["vendor_id"], f"Rider fee charged · {oid}",
                      f"{oid} was cancelled on your side after a rider accepted it: {rs(rider_paid)} goes to the rider "
                      "from your J Eats balance.", "/cafeteria/earnings", type="kitchen_order_cancelled")
    if q["customerRefund"] > 0 and order["payment_method"] == "cash":
        from common import notify_vendor

        notify_vendor(tx, order["vendor_id"], f"Cash refund to hand back · {oid}",
                      f"{oid} was cancelled. Give the customer {rs(q['customerRefund'])} back in cash (they paid at your "
                      "counter), then mark it returned on the order.", "/cafeteria/orders", type="kitchen_order_cancelled")
    if live_card:
        notify(tx, role="admin", title=f"Card refund to send · {oid}",
               body=f"Refund {rs(q['customerRefund'])} for {oid} on card payment {order['payment_ref']} in the PayHere "
                    "merchant portal, then mark it sent on the Refunds page.",
               href="/admin/refunds", type="refund_to_send")


# ------------------------------------------------ cafeteria counter payments
def create_direct_payment(tx, *, ref: str, user_id: str, vendor_id: str, amount) -> None:
    """The counter payment a cash delivery order waits for (one cafeteria per checkout)."""
    tx.execute(
        """INSERT INTO payments (id, ref, purpose, user_id, vendor_id, amount, provider, status, created_at)
           VALUES (%s, %s, 'order', %s, %s, %s, 'cafeteria', 'pending', %s)""",
        (new_id("pay"), ref, user_id, vendor_id, finance.dec(amount), utcnow()),
    )


def verify_direct_payment(tx, order: dict, pay: dict, staff: dict, receipt_ref: str, amount) -> None:
    """Cafeteria staff confirm the customer paid the whole food bill at their counter. The cafeteria
    keeps the cash, so it is booked like a cash sale now (it used to be at delivery): J Eats records the
    sale and the cafeteria's balance goes down by the cash it already holds.

    `amount` is what staff entered. It must equal the food total and the pending payment exactly, so
    the payment row, the journal and the order always agree (plan revision 4, A1)."""
    amount = finance.dec(amount)
    if amount != finance.dec(order["total"]) or amount != finance.dec(pay["amount"]):
        raise ValueError(f"counter payment {amount} does not match the food total {order['total']}")
    now = utcnow()
    tx.execute("""UPDATE payments SET status = 'paid', receipt_ref = %s, verified_by = %s, verified_at = %s, paid_at = %s,
                  status_message = 'Paid at the cafeteria counter' WHERE id = %s""",
               (receipt_ref, staff["id"], now, now, pay["id"]))
    link = dict(user_id=order["customer_id"], vendor_id=order["vendor_id"], order_id=order["id"], ref=order["id"])
    with finance.journal(tx, f"direct-pay:{order['id']}", "direct_payment", order_id=order["id"], created_by=staff["id"]):
        finance.move(tx, "platform", finance.PLATFORM, "credit", order["total"], kind="cash_sale", method="cash",
                     ledger_type="sale", label=f"Paid at the cafeteria counter · {order['id']} · {receipt_ref}", **link)
        finance.move(tx, "vendor", finance.vendor_account(order["vendor_id"]), "debit", order["total"], kind="cash_sale",
                     method="cash", label=f"Cash taken at the counter · {order['id']} · {receipt_ref}", **link)
    tx.execute("UPDATE orders SET payment_status = 'paid' WHERE id = %s", (order["id"],))


def reject_direct_payment(tx, pay: dict, reason: str) -> None:
    tx.execute("UPDATE payments SET status = 'failed', status_message = %s WHERE id = %s", (reason[:255], pay["id"]))


def cash_refund_reference(refund: dict, note: str | None) -> str:
    """The reference recorded with a cash refund handover: what staff typed (e.g. a receipt number), or
    one made from the refund's id so every handover has one."""
    return (note or f"CASH-{refund['id'].split('_', 1)[-1].upper()}")[:80]


def refund_returned(tx, refund: dict, by: dict, note: str | None) -> str:
    """The cafeteria handed a counter-paid refund back in cash. Books it and returns the order's
    new payment status."""
    order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (refund["order_id"],))
    link = dict(user_id=order["customer_id"], vendor_id=order["vendor_id"], order_id=order["id"], ref=order["id"])
    amount = finance.dec(refund["amount"])
    with finance.journal(tx, f"direct-refund:{refund['id']}", "refund", order_id=order["id"], created_by=by["id"]):
        finance.move(tx, "platform", finance.PLATFORM, "debit", amount, kind="refund", method="cash", ledger_type="refund",
                     label=f"Cash refund at the counter · {order['id']}", **link)
        finance.move(tx, "vendor", finance.vendor_account(order["vendor_id"]), "credit", amount, kind="refund",
                     method="cash", label=f"Cash handed back · {order['id']}", **link)
    tx.execute("""UPDATE refunds SET status = 'completed', reference = %s, resolved_at = %s, resolved_by = %s
                  WHERE id = %s""", (note, utcnow(), by["id"], refund["id"]))
    kept = tx.query_one("SELECT cafeteria_kept FROM cancellation_settlements WHERE order_id = %s", (order["id"],))
    status = "part_refunded" if kept and finance.dec(kept["cafeteria_kept"]) > 0 else "refunded"
    tx.execute("UPDATE orders SET payment_status = %s WHERE id = %s", (status, order["id"]))
    return status


def counter_json(pay: dict | None, order: dict) -> dict | None:
    if not pay:
        return None
    from common import money
    from serializers import iso

    status = {"pending": "awaiting", "paid": "verified", "failed": "rejected"}.get(pay["status"])
    if status is None:  # cancelled: expired at the deadline, or the order was cancelled first
        status = "expired" if (pay.get("status_message") or "").startswith("Expired") else "cancelled"
    out = {"status": status,
           "amount": money(pay["amount"]), "payBy": iso(verify_by(order)), "receipt": pay.get("receipt_ref"),
           "verifiedAt": iso(pay.get("verified_at")),
           "verifyMinutes": DIRECT_PAY_LEAD_MINUTES,
           "note": pay.get("status_message") if pay["status"] not in ("pending", "paid") else None}
    return {k: v for k, v in out.items() if v is not None}


def refund_json(r: dict) -> dict:
    from common import money
    from serializers import iso

    out = {"id": r["id"], "source": r["source"], "destination": r["destination"], "amount": money(r["amount"]),
           "status": r["status"], "reference": r.get("reference"), "createdAt": iso(r["created_at"]),
           "resolvedAt": iso(r.get("resolved_at"))}
    return {k: v for k, v in out.items() if v is not None}


def settlement_json(row: dict | None) -> dict | None:
    if not row:
        return None
    from common import money

    return {"stage": row["stage"], "fault": row["fault"], "riderCommitted": bool(row["rider_committed"]),
            "foodTotal": money(row["food_total"]), "foodPaid": money(row["food_paid"]),
            "cafeteriaKept": money(row["cafeteria_kept"]), "customerRefund": money(row["customer_refund"]),
            "riderFee": money(row["rider_fee"]), "riderPaid": money(row["rider_paid"]), "riderPayer": row["rider_payer"],
            "cancelledBy": row["cancelled_role"]}


def customer_note(tx, order: dict) -> str:
    """One sentence for the customer on what a cancel did with their money."""
    row = tx.query_one("SELECT * FROM cancellation_settlements WHERE order_id = %s", (order["id"],))
    if not row:  # older orders
        fresh = tx.query_one("SELECT payment_status FROM orders WHERE id = %s", (order["id"],))
        return (f"{rs(order['total'])} refunded to your {order['payment_method']}." if fresh["payment_status"] == "refunded"
                else "No charge was made.")
    refund, kept, paid = finance.dec(row["customer_refund"]), finance.dec(row["cafeteria_kept"]), finance.dec(row["rider_paid"])
    parts = []
    if refund > 0:
        pending = tx.query_one("SELECT 1 FROM refunds WHERE order_id = %s AND status = 'pending'", (order["id"],))
        if order["payment_method"] == "cash":
            parts.append(f"{rs(refund)} {'is yours to collect in cash at the cafeteria counter' if pending else 'was handed back to you in cash'}")
        elif order["payment_method"] == "card":
            parts.append(f"{rs(refund)} {'will be refunded to your card (staff send card refunds; it can take a few days)' if pending else 'refunded to your card'}")
        else:
            parts.append(f"{rs(refund)} refunded to your wallet")
    if kept > 0:  # only cancels settled under the old 50% rule (before 13 Dec 2026)
        parts.append(f"the cafeteria kept {rs(kept)} (50% of the food) under the cancellation rule in force then")
    if paid > 0 and row["rider_payer"] == "customer":  # cancels settled before 13 Dec 2026
        parts.append(f"{rs(paid)} went from your wallet to the rider who had accepted the delivery")
    elif finance.dec(row["rider_fee"]) > 0 and row["rider_payer"] == "customer":
        parts.append(f"a cancellation charge of {rs(row['rider_fee'])} for your rider is due (nothing was taken "
                     "from your wallet)")
    if not parts:
        return "No charge was made."
    text = "; ".join(parts)
    return text[0].upper() + text[1:] + "."
