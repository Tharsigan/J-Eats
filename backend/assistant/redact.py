"""Remove personal details before anything is stored or sent to Gemini.

Messages: email addresses, Sri Lankan phone numbers, NIC numbers and card-like
numbers (13 to 19 digits that pass the Luhn check) become "[removed]".
J-Eats ids such as JE-1045, m_kottu or u_cus are left alone.

Tool results: `trim_order`, `trim_wallet` and friends keep only the fields
listed in docs/joe-assistant.md ("What Gemini receives").
"""
import re

REMOVED = "[removed]"

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# +94 7X XXX XXXX, 0094..., 07XXXXXXXX, 011 234 5678 (spaces or dashes allowed)
_PHONE = re.compile(r"(?<![\w-])(?:\+94|0094|0)[\s-]?\d{2}[\s-]?\d{3}[\s-]?\d{4}(?!\d)")
# Old NIC: 9 digits + V/X. New NIC: 12 digits.
_NIC = re.compile(r"(?<!\w)(?:\d{9}[VvXx]|\d{12})(?!\w)")
_CARDISH = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def _card(match: re.Match) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    return REMOVED if 13 <= len(digits) <= 19 and _luhn(digits) else match.group(0)


def redact_text(text: str) -> tuple[str, bool]:
    """(text with personal details removed, whether anything was removed)."""
    out = _EMAIL.sub(REMOVED, text)
    out = _CARDISH.sub(_card, out)
    out = _NIC.sub(REMOVED, out)
    out = _PHONE.sub(REMOVED, out)
    return out, out != text


# ---------------------------------------------------------------- tool results
def first_name(name: str | None) -> str | None:
    return (name or "").split()[0] if name else None


ORDER_FIELDS = ("id", "vendorId", "vendorName", "status", "fulfillment", "payment", "paymentStatus", "total",
                "deliveryFee", "discount", "placedAt", "slot", "scheduledFor", "preOrder", "cancelReason")


def trim_order(order: dict) -> dict:
    """An Order (order_views.orders_json) without anything personal: no handover code, pickup token,
    destination, notes, customer name or payment reference; only the rider's first name."""
    out = {k: order[k] for k in ORDER_FIELDS if order.get(k) is not None}
    out["items"] = [{"itemId": l["itemId"], "name": l["name"], "qty": l["qty"], "unitPrice": l["unitPrice"]}
                    for l in order.get("lines", [])]
    if order.get("courierName"):
        out["riderFirstName"] = first_name(order["courierName"])
    out["timeline"] = [{"status": t["status"], "at": t["at"]} for t in order.get("timeline", [])]
    return out


def trim_wallet(wallet: dict, limit: int) -> dict:
    return {
        "balance": wallet["balance"],
        "currency": "LKR",
        "recent": [
            {"label": t["label"], "amount": t["amount"], "type": t["type"], "kind": t.get("kind"), "at": t["at"]}
            for t in wallet["txns"][:limit]
        ],
    }


def trim_payment(p: dict) -> dict:
    keep = ("purpose", "amount", "refunded", "currency", "provider", "status", "createdAt", "paidAt")
    return {k: p[k] for k in keep if p.get(k) is not None}


def trim_job(job: dict) -> dict:
    keep = ("id", "from", "to", "payout", "distanceM", "items", "status", "orderId", "createdAt", "completedAt")
    out = {k: job[k] for k in keep if job.get(k) is not None}
    if job.get("order"):
        out["orderStatus"] = job["order"].get("status")
    return out
