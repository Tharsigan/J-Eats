"""Card payments and online top-ups: off by default, simulated in tests, or PayHere.

PAYMENT_GATEWAY in .env picks the mode:

    unavailable (default)  online payments are switched off: a card order or online
                         top-up is refused with a clear message and nothing is saved.
                         Customers pay with their wallet or cash.
    simulated            TESTS ONLY. Nothing is charged; card orders and top-ups are
                         marked paid at once, with payments.provider = 'simulated' so
                         they are never mistaken for real money (finance reports keep
                         them apart). Outside the test suite this mode is refused and
                         treated as `unavailable`, so a fake payment can never be
                         recorded on a real database.
    payhere              opt-in, not set up yet. Card orders and top-ups start as `pending`. The API answers with
                         a `checkout` form that the browser posts to PayHere; PayHere calls
                         POST /api/payments/payhere/notify when the customer has paid (or
                         not), and only then is the order paid or the wallet credited.

Every card payment and top-up has a `payments` row either way, keyed by its
ref (orders.payment_ref, or the top-up ref).

PayHere's hash and notify check follow its Checkout API:
    hash   = UPPER(MD5(merchant_id + order_id + amount + currency + UPPER(MD5(secret))))
    md5sig = UPPER(MD5(merchant_id + order_id + payhere_amount + payhere_currency
                       + status_code + UPPER(MD5(secret))))
The merchant secret only ever lives in .env.
"""
from __future__ import annotations

import hashlib
import hmac

from flask import current_app

from common import new_id, utcnow
from finance import dec

PAYHERE_URLS = {
    True: "https://sandbox.payhere.lk/pay/checkout",
    False: "https://www.payhere.lk/pay/checkout",
}
# PayHere status_code -> our status
PAYHERE_STATUS = {"2": "paid", "0": "pending", "-1": "cancelled", "-2": "failed", "-3": "refunded"}


MODES = ("unavailable", "simulated", "payhere")
UNAVAILABLE_MESSAGE = "Online payments aren't available yet. Pay with your wallet or cash."


class GatewayNotConfigured(Exception):
    pass


class PaymentsUnavailable(Exception):
    """Online payments are switched off (PAYMENT_GATEWAY=unavailable). Nothing was saved."""


def gateway() -> str:
    """The payment mode in force: unavailable, simulated (tests only) or payhere."""
    mode = (current_app.config.get("PAYMENT_GATEWAY") or "unavailable").strip().lower()
    if mode not in MODES:
        current_app.logger.warning("PAYMENT_GATEWAY=%r is not a known mode; online payments are off.", mode)
        return "unavailable"
    if mode == "simulated" and not current_app.testing:
        current_app.logger.warning("PAYMENT_GATEWAY=simulated is only allowed in the test suite; "
                                   "online payments are off.")
        return "unavailable"
    return mode


def available() -> bool:
    return gateway() != "unavailable"


def is_live() -> bool:
    return gateway() == "payhere"


def create(tx, *, ref: str, purpose: str, user_id: str, amount) -> dict:
    """Record a new card payment or top-up. Paid at once in simulated mode (tests only).

    Raises PaymentsUnavailable when online payments are off, before anything is written."""
    if not available():
        raise PaymentsUnavailable(UNAVAILABLE_MESSAGE)
    paid = not is_live()
    now = utcnow()
    tx.execute(
        """INSERT INTO payments (id, ref, purpose, user_id, amount, currency, provider, status, created_at, paid_at)
           VALUES (%s, %s, %s, %s, %s, 'LKR', %s, %s, %s, %s)""",
        (new_id("pay"), ref, purpose, user_id, dec(amount), gateway(), "paid" if paid else "pending", now,
         now if paid else None),
    )
    return tx.query_one("SELECT * FROM payments WHERE ref = %s", (ref,))


def _apply_refund(tx, pay: dict, amount) -> None:
    done = min(dec(pay["refunded_amount"]) + dec(amount), dec(pay["amount"]))
    status = "refunded" if done >= dec(pay["amount"]) else pay["status"]
    tx.execute("UPDATE payments SET refunded_amount = %s, status = %s WHERE id = %s", (done, status, pay["id"]))


def refund_requested(tx, ref: str | None, amount, order_id: str) -> bool:
    """A card refund is owed. Returns True when staff still have to send it (PayHere): the payment is
    left as it is until they record it with refund_sent(). A simulated (test) payment is refunded at once."""
    if not ref:
        return False
    pay = tx.query_one("SELECT * FROM payments WHERE ref = %s FOR UPDATE", (ref,))
    if not pay:
        return False
    if pay["provider"] == "payhere":
        from common import log_event, rs

        log_event(tx, "warn", f"Card refund {rs(amount)} for {order_id} on {ref} waits for staff (PayHere merchant portal).")
        return True
    _apply_refund(tx, pay, amount)
    return False


def refund_sent(tx, ref: str | None, amount) -> None:
    """Staff sent a card refund from the gateway: record it on the payment."""
    pay = tx.query_one("SELECT * FROM payments WHERE ref = %s FOR UPDATE", (ref,)) if ref else None
    if pay:
        _apply_refund(tx, pay, amount)


# ----------------------------------------------------------- PayHere
def _md5_upper(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest().upper()


def _amount(value) -> str:
    return f"{dec(value):.2f}"


def _secret_hash() -> str:
    return _md5_upper(current_app.config["PAYHERE_MERCHANT_SECRET"])


def checkout_hash(order_id: str, amount, currency: str = "LKR") -> str:
    cfg = current_app.config
    return _md5_upper(f"{cfg['PAYHERE_MERCHANT_ID']}{order_id}{_amount(amount)}{currency}{_secret_hash()}")


def checkout(payment: dict, user: dict, *, items: str, return_path: str) -> dict | None:
    """The form the browser posts to PayHere. None in simulated mode."""
    if not is_live() or payment["status"] != "pending":
        return None
    cfg = current_app.config
    if not (cfg.get("PAYHERE_MERCHANT_ID") and cfg.get("PAYHERE_MERCHANT_SECRET") and cfg.get("API_PUBLIC_URL")):
        raise GatewayNotConfigured("PAYMENT_GATEWAY=payhere needs PAYHERE_MERCHANT_ID, PAYHERE_MERCHANT_SECRET and API_PUBLIC_URL.")
    parts = (user.get("name") or "J Eats customer").split()
    front = cfg["FRONTEND_URL"]
    fields = {
        "merchant_id": cfg["PAYHERE_MERCHANT_ID"],
        "return_url": f"{front}{return_path}",
        "cancel_url": f"{front}{return_path}",
        "notify_url": f"{cfg['API_PUBLIC_URL'].rstrip('/')}/api/payments/payhere/notify",
        "order_id": payment["ref"],
        "items": items[:250],
        "currency": payment["currency"],
        "amount": _amount(payment["amount"]),
        "first_name": parts[0],
        "last_name": " ".join(parts[1:]) or parts[0],
        "email": user.get("email") or "",
        "phone": user.get("phone") or "0000000000",
        "address": "University campus",
        "city": "Colombo",
        "country": "Sri Lanka",
        "hash": checkout_hash(payment["ref"], payment["amount"], payment["currency"]),
    }
    return {"provider": "payhere", "url": PAYHERE_URLS[bool(cfg.get("PAYHERE_SANDBOX", True))], "method": "POST",
            "fields": fields}


def verify_notify(form) -> bool:
    cfg = current_app.config
    if not cfg.get("PAYHERE_MERCHANT_SECRET") or form.get("merchant_id") != cfg.get("PAYHERE_MERCHANT_ID"):
        return False
    expected = _md5_upper(
        f"{form.get('merchant_id', '')}{form.get('order_id', '')}{form.get('payhere_amount', '')}"
        f"{form.get('payhere_currency', '')}{form.get('status_code', '')}{_secret_hash()}"
    )
    return hmac.compare_digest(expected, str(form.get("md5sig", "")).upper())


def payment_json(row: dict) -> dict:
    from common import money
    from serializers import iso

    out = {
        "ref": row["ref"],
        "purpose": row["purpose"],
        "amount": money(row["amount"]),
        "refunded": money(row["refunded_amount"]),
        "currency": row["currency"],
        "provider": row["provider"],
        "status": row["status"],
        "createdAt": iso(row["created_at"]),
        "paidAt": iso(row["paid_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}
