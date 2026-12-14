"""Customer receipts, built only from stored records (orders, order_lines, payments, refunds).

GET /api/orders/<id>/receipt-data (routes/orders.py) serves build() to the order's own customer
(or an admin). Nothing the browser sends is used except the order id, and a receipt never changes
a payment: it reads the payment records, which stay the source of truth.

Which receipt an order gets:

    payment    money was received and recorded: a wallet debit at checkout, a card payment the
               gateway confirmed (payments.status paid/refunded, never on the return page alone),
               cash the cafeteria verified at its counter (payments row, provider 'cafeteria'),
               or cash on pickup once the order was collected. Refunds are listed on it.
    order      a cash order that has not been paid yet: an order confirmation that says plainly
               the payment is still due. It is never shown as paid.
    (none)     a card payment still pending or failed, or an order cancelled before anything was
               paid: ReceiptUnavailable with a code, so the payment-complete page knows to wait.

The receipt number is derived from the order id (JE-1045 -> RC-1045), the same number the order
history has always shown, so every download and print of one order carries the same number and
two orders can never share one.
"""
from __future__ import annotations

from datetime import datetime

from common import money
from serializers import iso

PAID_STATES = ("paid", "refunded", "part_refunded", "refund_pending")
STATUS_LABELS = {
    "paid": "Paid",
    "refunded": "Refunded",
    "part_refunded": "Partly refunded",
    "refund_pending": "Paid · refund pending",
}


class ReceiptUnavailable(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def receipt_number(order_id: str) -> str:
    return f"RC-{order_id[3:] if order_id.startswith('JE-') else order_id}"


def mask_email(email: str | None) -> str | None:
    """ka•••@sjp.ac.lk: enough for the customer to recognise, not a full address on a printout."""
    if not email or "@" not in email:
        return None
    local, domain = email.split("@", 1)
    return f"{local[:2]}{'•' * 3}@{domain}"


def _history_at(q, order_id: str, status: str) -> datetime | None:
    row = q("SELECT at FROM order_status_history WHERE order_id = %s AND status = %s ORDER BY at DESC, id DESC LIMIT 1",
            (order_id, status))
    return row[0]["at"] if row else None


def _payment_row(q, ref: str | None) -> dict | None:
    if not ref:
        return None
    rows = q("SELECT * FROM payments WHERE ref = %s", (ref,))
    return rows[0] if rows else None


def _method_label(order: dict, pay: dict | None) -> str:
    method = order["payment_method"]
    if method == "wallet":
        return "J-Eats wallet"
    if method == "card":
        if pay and pay["provider"] == "payhere":
            return "Online payment · PayHere"
        return "Card · test payment (no money charged)"
    if order["fulfillment"] == "delivery":
        return "Cash on delivery · paid at the cafeteria counter"
    return "Cash · paid at the cafeteria on pickup"


def build(q, order: dict) -> dict:
    """The receipt for one order row. Raises ReceiptUnavailable when there is nothing to show yet."""
    method = order["payment_method"]
    pay = _payment_row(q, order.get("payment_ref"))
    status = order["payment_status"]
    paid_at = None
    gateway_ref = None
    counter_receipt = None
    kind = "payment"

    if method == "card":
        # The gateway's confirmation (stored by the notify call) decides, not the order row alone.
        if not pay or pay["status"] not in ("paid", "refunded") or status not in PAID_STATES:
            if pay and pay["status"] in ("failed", "cancelled"):
                raise ReceiptUnavailable("payment_failed", "This card payment did not go through, so there is no receipt.")
            if order["status"] == "cancelled":
                raise ReceiptUnavailable("not_charged", "This order was cancelled before it was paid. Nothing was charged.")
            raise ReceiptUnavailable("payment_pending", "We're still waiting for the payment gateway to confirm this payment.")
        paid_at = pay["paid_at"] or pay["created_at"]
        gateway_ref = pay.get("provider_payment_id")
    elif method == "wallet":
        if status not in PAID_STATES:
            raise ReceiptUnavailable("not_charged", "This order has not been paid.")
        paid_at = order["created_at"]  # the wallet is debited in the checkout transaction
    else:  # cash
        counter = pay if pay and pay["provider"] == "cafeteria" else None
        if counter and counter["status"] == "paid" and counter.get("verified_at"):
            paid_at = counter["verified_at"]
            counter_receipt = counter.get("receipt_ref")
        elif status in PAID_STATES and not counter:
            paid_at = _history_at(q, order["id"], "delivered") or order["created_at"]  # cash on pickup: at collection
        elif order["status"] == "cancelled":
            raise ReceiptUnavailable("not_charged", "This order was cancelled before it was paid. Nothing was charged.")
        else:
            kind = "order"

    lines = q(
        """SELECT l.qty, l.unit_price, l.spice, m.name FROM order_lines l JOIN menu_items m ON m.id = l.item_id
           WHERE l.order_id = %s ORDER BY l.id""",
        (order["id"],),
    )
    customer = (q("SELECT name, email FROM users WHERE id = %s", (order["customer_id"],)) or [{}])[0]
    vendor = (q("SELECT name, location FROM vendors WHERE id = %s", (order["vendor_id"],)) or [{}])[0]
    refunds = q("SELECT * FROM refunds WHERE order_id = %s ORDER BY seq", (order["id"],)) if _has_refunds(q) else []

    items = [{"name": l["name"], "qty": int(l["qty"]), "unitPrice": money(l["unit_price"]),
              "amount": money(l["unit_price"] * l["qty"])} for l in lines]
    subtotal = sum((l["unit_price"] * l["qty"] for l in lines), 0)
    # From 11 Dec 2026 (money_model v2) a delivery's rider fee is paid to the rider in cash and is
    # not part of the order total; older orders included it.
    rider_cash = order.get("money_model") == "v2" and order["fulfillment"] == "delivery"
    fee = order["delivery_fee"] or 0
    shared = None
    if pay and pay["purpose"] == "order":
        siblings = q("SELECT id FROM orders WHERE payment_ref = %s ORDER BY id", (pay["ref"],))
        if len(siblings) > 1:
            shared = {"amount": money(pay["amount"]), "orders": [s["id"] for s in siblings]}

    if kind == "order":
        status_label = "Awaiting counter payment" if order["fulfillment"] == "delivery" else "Payment due on pickup"
    else:
        status_label = STATUS_LABELS.get(status, "Paid")
    # A paid cash order may still read 'pending' on the order row for a moment; the counter record decides.
    if kind == "payment" and status == "pending":
        status_label = "Paid"

    out = {
        "receiptNumber": receipt_number(order["id"]),
        "kind": kind,
        "orderId": order["id"],
        "orderStatus": order["status"],
        "placedAt": iso(order["created_at"]),
        "paidAt": iso(paid_at),
        "currency": "LKR",
        "customer": {"name": customer.get("name") or "Customer", "email": mask_email(customer.get("email"))},
        "cafeteria": {"name": vendor.get("name") or "Campus cafeteria", "location": vendor.get("location")},
        "fulfillment": order["fulfillment"],
        "destination": order["destination"] if order["fulfillment"] == "delivery" else None,
        "slot": order["slot"],
        "scheduledFor": iso(order["scheduled_for"]),
        "items": items,
        "subtotal": money(subtotal),
        "deliveryFee": money(fee) or None,
        "deliveryFeeInTotal": not rider_cash,
        "discount": money(order["discount"]) or None,
        "promoCode": order["promo_code"] if order["discount"] else None,
        "total": money(order["total"]),
        "amountPaid": money(order["total"]) if kind == "payment" else 0,
        "payment": {
            "method": method,
            "methodLabel": _method_label(order, pay),
            "provider": pay["provider"] if pay else method,
            "status": status if kind == "payment" else "pending",
            "statusLabel": status_label,
            "reference": order["payment_ref"],
            "gatewayReference": gateway_ref,
            "counterReceipt": counter_receipt,
            "test": bool(pay and pay["provider"] == "simulated"),
            "shared": shared,
        },
        "refunds": [{"amount": money(r["amount"]), "destination": r["destination"], "status": r["status"],
                     "at": iso(r.get("resolved_at") or r["created_at"])} for r in refunds] or None,
    }
    out["payment"] = {k: v for k, v in out["payment"].items() if v is not None}
    return {k: v for k, v in out.items() if v is not None}


def _has_refunds(q) -> bool:
    import settlement

    return settlement.ready()
