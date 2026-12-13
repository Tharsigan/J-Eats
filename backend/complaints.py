"""Customer complaints and complaint refunds (migration 028).

A customer reports a problem with one of their own orders (missing or wrong item, food quality,
late delivery, rider conduct, a refund or payment problem). A J Eats admin investigates, replies,
and resolves it or rejects it with a reason. Every step is a complaint_events row, so the customer
and the admin see the same history.

Refund rule (owner's decision, 13 Dec 2026): when the admin finds the CAFETERIA at fault on a
DELIVERED order, they may refund up to what was paid for the food less every earlier refund on
the order. The money goes to the customer's J Eats wallet and comes off the cafeteria's J Eats
balance, in one balanced journal `complaint-refund:<complaint>`. J Eats itself never pays. A
cancelled order is never refunded here: its money follows the cancellation rules (settlement.py).
A rider's cash fee is never part of a complaint refund.

Never refunded twice: one complaint refund per order (UNIQUE refunds (order_id, source, kind)),
one per complaint (UNIQUE refunds.complaint_id), an idempotent journal key, and the order row is
locked while the cap is worked out.
"""
from __future__ import annotations

from decimal import Decimal

import finance
from common import new_id, notify, notify_vendor, rs, utcnow

CATEGORIES = ("missing_item", "wrong_item", "food_quality", "late_delivery", "rider_conduct",
              "refund_issue", "payment_issue", "other")
STATUSES = ("open", "investigating", "resolved", "rejected")
OPEN = ("open", "investigating")
FAULTS = ("cafeteria", "rider", "customer", "none")
MAX_EVIDENCE = 3
LABELS = {
    "missing_item": "Missing item", "wrong_item": "Wrong item", "food_quality": "Food quality",
    "late_delivery": "Late delivery", "rider_conduct": "Rider conduct", "refund_issue": "Refund problem",
    "payment_issue": "Payment problem", "other": "Other",
}
ZERO = Decimal("0.00")


class ComplaintError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def food_total(order: dict) -> Decimal:
    """What the food cost after any discount (the rider's fee is never in it)."""
    if finance.is_v2(order):
        return finance.dec(order["total"])
    return max(ZERO, finance.dec(order["total"]) - finance.dec(order["delivery_fee"]))


def refundable(q, order: dict) -> Decimal:
    """The most a complaint may still refund on this order (0 when none is allowed)."""
    if order["status"] != "delivered" or order["payment_status"] not in ("paid", "part_refunded"):
        return ZERO
    if q("SELECT 1 FROM refunds WHERE order_id = %s AND kind = 'complaint' AND status <> 'failed' LIMIT 1",
         (order["id"],)):
        return ZERO
    done = q("""SELECT COALESCE(SUM(amount), 0) AS n FROM refunds
                WHERE order_id = %s AND status IN ('pending', 'completed')""", (order["id"],))["n"]
    return max(ZERO, food_total(order) - finance.dec(done))


def event(tx, complaint_id: str, actor: dict | None, kind: str, *, status: str | None = None,
          body: str | None = None, internal: bool = False) -> None:
    tx.execute(
        """INSERT INTO complaint_events (complaint_id, actor_id, actor_role, kind, status, body, internal, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
        (complaint_id, (actor or {}).get("id"), (actor or {}).get("role", "system"), kind, status, body, internal,
         utcnow()),
    )


def create(tx, order: dict, customer: dict, category: str, description: str, requested) -> str:
    """Open a complaint. Caller holds the order lock and has checked the order is the customer's."""
    if category not in CATEGORIES:
        raise ComplaintError(400, "Choose what went wrong.")
    if order["status"] in ("placed",):
        raise ComplaintError(409, "The cafeteria hasn't accepted this order yet. You can cancel it instead.")
    if category == "rider_conduct" and not order.get("courier_id"):
        raise ComplaintError(400, "No rider delivered this order.")
    if category == "late_delivery" and order["fulfillment"] != "delivery":
        raise ComplaintError(400, "This was a pickup order.")
    if tx.query_one("SELECT 1 FROM complaints WHERE open_order_id = %s", (order["id"],)):
        raise ComplaintError(409, "You already have an open complaint about this order. Add to it instead.")
    if requested is not None:
        cap = food_total(order)
        if requested > cap:
            raise ComplaintError(400, f"You can ask for at most {rs(cap)}, what the food cost.")
    cid = new_id("cmp")
    now = utcnow()
    tx.execute(
        """INSERT INTO complaints (id, order_id, customer_id, vendor_id, courier_id, category, description, status,
                                   requested_amount, created_at, updated_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, 'open', %s, %s, %s)""",
        (cid, order["id"], customer["id"], order["vendor_id"], order.get("courier_id"), category, description,
         requested, now, now),
    )
    event(tx, cid, customer, "created", status="open", body=description)
    notify(tx, role="admin", title=f"New complaint · {order['id']}",
           body=f"{LABELS[category]}: {description[:120]}", href="/admin/complaints", type="complaint_new")
    notify(tx, user_id=customer["id"], title=f"Complaint received · {order['id']}",
           body="J Eats support will look into it and reply here.", href="/customer/orders", type="complaint_update")
    return cid


def set_status(tx, complaint: dict, admin: dict, status: str, note: str | None = None) -> None:
    if complaint["status"] not in OPEN:
        raise ComplaintError(409, "This complaint is already closed.")
    if status != "investigating":
        raise ComplaintError(400, "Use resolve or reject to close a complaint.")
    tx.execute("UPDATE complaints SET status = %s, assigned_to = %s, updated_at = %s WHERE id = %s",
               (status, admin["id"], utcnow(), complaint["id"]))
    event(tx, complaint["id"], admin, "status", status=status, body=note)
    notify(tx, user_id=complaint["customer_id"], title=f"We're looking into it · {complaint['order_id']}",
           body=note or "J Eats support is investigating your complaint.", href="/customer/orders",
           type="complaint_update")


def _refund(tx, complaint: dict, order: dict, amount: Decimal, admin: dict) -> str:
    """Wallet credit for the customer, debit for the cafeteria, one balanced journal, one refunds row."""
    import settlement

    oid, vid = order["id"], order["vendor_id"]
    party = finance._names(tx, order["customer_id"]).get(order["customer_id"], "Customer")
    rid = new_id("rf")
    now = utcnow()
    with finance.journal(tx, f"complaint-refund:{complaint['id']}", "refund", order_id=oid, created_by=admin["id"]):
        # Lock order: wallet -> cafeteria, as everywhere in finance.py.
        finance.wallet(tx, order["customer_id"], "credit", amount, label=f"Complaint refund · {oid}",
                       kind="complaint_refund", wallet_kind="refund", ref=oid, user_id=order["customer_id"],
                       vendor_id=vid, order_id=oid, method="wallet", ledger_type="refund", party=party,
                       created_by=admin["id"])
        finance.move(tx, "vendor", finance.vendor_account(vid), "debit", amount, kind="complaint_refund",
                     method="internal", order_id=oid, ref=oid, user_id=order["customer_id"],
                     label=f"Complaint refund to the customer · {oid}", created_by=admin["id"])
    tx.execute(
        """INSERT INTO refunds (id, order_id, customer_id, source, destination, amount, status, payment_ref, reference,
                                created_at, resolved_at, resolved_by, kind, complaint_id)
           VALUES (%s, %s, %s, %s, 'wallet', %s, 'completed', %s, %s, %s, %s, %s, 'complaint', %s)""",
        (rid, oid, order["customer_id"], settlement.refund_source(order), amount, order["payment_ref"],
         f"Complaint {complaint['id']}", now, now, admin["id"], complaint["id"]),
    )
    status = "refunded" if amount >= food_total(order) else "part_refunded"
    tx.execute("UPDATE orders SET payment_status = %s WHERE id = %s", (status, oid))
    return rid


def resolve(tx, complaint: dict, order: dict, admin: dict, response: str, fault: str, amount: Decimal) -> str | None:
    """Close a complaint as resolved, with an optional refund. Caller holds the order and complaint locks."""
    if complaint["status"] not in OPEN:
        raise ComplaintError(409, "This complaint is already closed.")
    if fault not in FAULTS:
        raise ComplaintError(400, "Say who was at fault: cafeteria, rider, customer or none.")
    refund_id = None
    if amount > 0:
        if fault != "cafeteria":
            raise ComplaintError(409, "A complaint refund comes from the cafeteria, so it needs the cafeteria at fault.")
        if order["status"] != "delivered":
            raise ComplaintError(409, "Only delivered orders are refunded here. Cancelled orders follow the cancellation rules.")
        cap = refundable(tx.query_one, order)
        if amount > cap:
            raise ComplaintError(409, f"At most {rs(cap)} can be refunded on this order." if cap > 0 else
                                 "Nothing more can be refunded on this order.")
        refund_id = _refund(tx, complaint, order, amount, admin)
    now = utcnow()
    tx.execute(
        """UPDATE complaints SET status = 'resolved', fault = %s, admin_response = %s, refund_id = %s,
                  refund_amount = %s, resolved_at = %s, resolved_by = %s, updated_at = %s WHERE id = %s""",
        (fault, response, refund_id, amount, now, admin["id"], now, complaint["id"]),
    )
    event(tx, complaint["id"], admin, "status", status="resolved", body=response)
    if refund_id:
        event(tx, complaint["id"], admin, "refund", body=f"{rs(amount)} refunded to the customer's wallet.")
        notify_vendor(tx, order["vendor_id"], f"Complaint refund charged · {order['id']}",
                      f"J Eats found a problem with {order['id']} ({LABELS[complaint['category']]}) and refunded "
                      f"{rs(amount)} to the customer from your J Eats balance.", "/cafeteria/earnings",
                      type="complaint_refund")
    notify(tx, user_id=complaint["customer_id"], title=f"Complaint resolved · {order['id']}",
           body=(f"{rs(amount)} is back in your J Eats wallet. " if refund_id else "") + response[:200],
           href="/customer/orders", type="complaint_update")
    if refund_id:
        import notifier
        notifier.email_refund(tx, {**order, "payment_method": "wallet"}, amount)  # always to the wallet
    return refund_id


def reject(tx, complaint: dict, admin: dict, reason: str) -> None:
    if complaint["status"] not in OPEN:
        raise ComplaintError(409, "This complaint is already closed.")
    now = utcnow()
    tx.execute("""UPDATE complaints SET status = 'rejected', admin_response = %s, fault = COALESCE(fault, 'none'),
                         resolved_at = %s, resolved_by = %s, updated_at = %s WHERE id = %s""",
               (reason, now, admin["id"], now, complaint["id"]))
    event(tx, complaint["id"], admin, "status", status="rejected", body=reason)
    notify(tx, user_id=complaint["customer_id"], title=f"Complaint closed · {complaint['order_id']}",
           body=reason[:200], href="/customer/orders", type="complaint_update")


def json_of(row: dict, *, events: list[dict] | None = None, evidence: list[dict] | None = None,
            for_admin: bool = False, order_cap: Decimal | None = None) -> dict:
    from common import money
    from serializers import iso

    out = {
        "id": row["id"], "orderId": row["order_id"], "category": row["category"], "categoryLabel": LABELS[row["category"]],
        "description": row["description"], "status": row["status"],
        "requestedAmount": money(row["requested_amount"]) if row.get("requested_amount") is not None else None,
        "fault": row.get("fault"), "response": row.get("admin_response"),
        "refundAmount": money(row["refund_amount"]) if row.get("refund_amount") else None,
        "refundId": row.get("refund_id"), "createdAt": iso(row["created_at"]), "updatedAt": iso(row["updated_at"]),
        "resolvedAt": iso(row.get("resolved_at")), "vendorName": row.get("vendor_name"),
    }
    if for_admin:
        out.update(customerId=row["customer_id"], customerName=row.get("customer_name"), vendorId=row["vendor_id"],
                   courierId=row.get("courier_id"))
        if order_cap is not None:
            out["refundable"] = money(order_cap)
    if events is not None:
        out["events"] = [{"kind": e["kind"], "status": e["status"], "body": e["body"], "by": e["actor_role"],
                          "internal": bool(e["internal"]) or None, "at": iso(e["created_at"])}
                         for e in events if for_admin or not e["internal"]]
        out["events"] = [{k: v for k, v in e.items() if v is not None} for e in out["events"]]
    if evidence is not None:
        out["evidence"] = [{"id": e["id"], "name": e["file_name"], "at": iso(e["created_at"])} for e in evidence]
    return {k: v for k, v in out.items() if v is not None}
