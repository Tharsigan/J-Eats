"""Notification types, categories, per-user preferences, event emails and the live-update signal.

Every in-app notification has a `type` (the exact event) and a `category`
(the group a user can switch on or off). `common.notify(tx, ..., type=...)`
writes the notification; the category comes from TYPES below.

Preferences live in `notification_preferences` (user, category, channel).
No row means the category's default. Turning a category off for `in_app`
hides it from the list, the unread count and the live stream (nothing is
deleted, so turning it back on shows it again). Turning off `email` stops
the event emails for that category.

Event emails (approval, rejection, receipt, refund, payout) go through the
email outbox, so a slow mail server never holds up a request.
Security emails (confirm email, password reset, password changed) are not
here: they are always sent and no preference can turn them off.

Live updates: `changed()` runs after a transaction that wrote a
notification commits. Streams in this process wake at once; streams in
other processes see the change at their next database check.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

import email_templates as tpl

CHANNELS = ("in_app", "email")


@dataclass(frozen=True)
class Category:
    id: str
    label: str
    description: str
    roles: tuple[str, ...]
    email: bool = False   # event emails exist for this category
    email_default: bool = False
    locked: bool = False  # always on (both channels); shown but can't be switched off


CATEGORIES: dict[str, Category] = {c.id: c for c in (
    Category("account", "Account", "Your account being approved or rejected.",
             ("customer", "courier", "cafeteria"), email=True, email_default=True, locked=True),
    Category("orders", "Order updates", "Your order being accepted, prepared, ready, on the way, delivered or cancelled.",
             ("customer",)),
    Category("payments", "Payments and receipts", "Receipts, refunds, top-ups and card payments.",
             ("customer",), email=True, email_default=True),
    Category("deliveries", "Delivery jobs", "New delivery jobs, jobs released and pickups.", ("courier",)),
    Category("kitchen", "Orders and stock", "New, cancelled and rescheduled orders, riders, low stock and sold out items.",
             ("cafeteria",)),
    Category("reviews", "Reviews and ratings", "New reviews of your food, and cleanliness or delivery ratings.",
             ("cafeteria", "courier")),
    Category("payouts", "Earnings and payouts", "Earnings (delivery fees or food sales), payout decisions and payments from J Eats.",
             ("courier", "cafeteria"), email=True, email_default=True),
    Category("announcements", "Announcements", "Queue updates and ordering opening or pausing.", ("customer",)),
    Category("events", "Campus events", "Your stall and movie registrations being received, approved, rejected or cancelled.",
             ("customer",), email=True, email_default=True, locked=True),
    Category("security", "Account security", "New sign-ins, and two-step verification turned on, off or changed.",
             ("customer", "courier", "cafeteria", "admin"), email=True, email_default=True, locked=True),
    Category("admin", "Admin alerts", "New applications, event registrations, payout requests, card refunds to send and locked handovers.",
             ("admin",)),
)}
GENERAL = "general"  # anything without a type: always shown, not listed in preferences

# type -> category
TYPES: dict[str, str] = {
    # account
    "account_approved": "account", "account_rejected": "account",
    # account security (Campus Shield): always on
    "security_new_sign_in": "security", "security_mfa_changed": "security", "security_recovery_used": "security",
    # customer orders
    "order_confirmed": "orders", "order_update": "orders", "order_cancelled": "orders", "order_declined": "orders",
    "rider_assigned": "orders", "order_on_the_way": "orders", "order_delivered": "orders",
    "delivery_problem": "orders",  # the rider can't complete the delivery (customer side of a report)
    "complaint_update": "orders",  # J Eats support's answers to the customer's complaint
    "finding_rider": "orders", "preorder_reminder": "orders",
    "rider_arrived": "orders", "chat_message": "orders",  # live tracking: rider at the drop-off, new chat message
    # customer money
    "payment_pending": "payments", "payment_received": "payments", "payment_failed": "payments",
    "topup": "payments", "topup_failed": "payments", "receipt": "payments", "refund": "payments",
    # riders
    "job_new": "deliveries", "job_offer": "deliveries", "job_assigned": "deliveries", "job_available": "deliveries", "job_released": "deliveries", "job_cancelled": "deliveries",
    "chat_message_rider": "deliveries",  # the customer wrote in the order chat
    "job_updated": "deliveries",  # the customer changed the drop-off before pickup
    # cafeterias
    "kitchen_order": "kitchen", "kitchen_order_cancelled": "kitchen", "kitchen_order_updated": "kitchen",
    "kitchen_rider": "kitchen", "kitchen_delivered": "kitchen", "kitchen_preorder_due": "kitchen",
    "low_stock": "kitchen", "sold_out": "kitchen",
    "kitchen_rider_arrived": "kitchen", "kitchen_no_rider": "kitchen",  # rider at the counter; no rider yet
    "ad_approved": "kitchen", "ad_rejected": "kitchen",  # the admin's answer to an Explore Foods ad request
    # feedback
    "review_new": "reviews", "cleanliness_rated": "reviews", "delivery_rated": "reviews",
    # earnings
    "delivery_earning": "payouts", "payout_approved": "payouts", "payout_rejected": "payouts",
    "rider_fee_claim": "payouts",  # a rider says a cash fee was not paid, and the admin's answer
    "settlement_paid": "payouts", "commission_updated": "payouts",
    "complaint_refund": "payouts",  # a complaint refund came off the cafeteria's balance
    # broadcasts
    "queue_update": "announcements", "ordering_status": "announcements",
    # admins
    "application_new": "admin", "payout_request": "admin", "refund_to_send": "admin", "handover_locked": "admin",
    "assistant_alert": "admin",
    "no_rider_alert": "admin",  # a ready order has waited too long for a rider
    "complaint_new": "admin", "complaint_message": "admin",  # customer complaints
    "delivery_problem_report": "admin",  # a rider reported a delivery problem
    "delivery_problem_resolved": "deliveries",  # the admin's answer to the rider
    "event_submitted": "admin",
    "ad_request": "admin",  # a cafeteria asked for an Explore Foods ad
    # campus events (stall and movie registrations)
    "event_received": "events", "event_approved": "events", "event_rejected": "events",
    "event_cancelled": "events", "event_cancel_requested": "admin",  # Joe: usage cap reached, many Gemini failures
}


def category_for(type_: str | None) -> str:
    if not type_:
        return GENERAL
    if type_ not in TYPES:
        raise ValueError(f"Unknown notification type {type_!r}: add it to notifier.TYPES")
    return TYPES[type_]


# ------------------------------------------------------------ preferences
def _default(cat: Category, channel: str) -> bool:
    if cat.locked:
        return True
    if channel == "email":
        return cat.email and cat.email_default
    return True


def _saved(run_query, user_id: str) -> dict[tuple[str, str], bool]:
    rows = run_query("SELECT category, channel, enabled FROM notification_preferences WHERE user_id = %s", (user_id,))
    return {(r["category"], r["channel"]): bool(r["enabled"]) for r in rows}


def preferences(run_query, user: dict) -> list[dict]:
    """The switches `user` can see, in display order, with their current values."""
    saved = _saved(run_query, user["id"])
    out = []
    for cat in CATEGORIES.values():
        if user["role"] not in cat.roles:
            continue

        def value(channel: str) -> bool:
            if cat.locked:
                return True
            if channel == "email" and not cat.email:
                return False
            return saved.get((cat.id, channel), _default(cat, channel))

        out.append({
            "category": cat.id,
            "label": cat.label,
            "description": cat.description,
            "inApp": value("in_app"),
            "email": value("email"),
            "emailAvailable": cat.email,
            "locked": cat.locked,
        })
    return out


class PreferenceError(ValueError):
    pass


def save_preferences(tx, user: dict, changes: list[dict]) -> None:
    """Apply [{category, inApp?, email?}, ...]. Refuses locked or unknown categories."""
    from common import utcnow

    rows = []
    for change in changes:
        if not isinstance(change, dict):
            raise PreferenceError("Each preference must be an object with a category.")
        cat = CATEGORIES.get(str(change.get("category") or ""))
        if not cat or user["role"] not in cat.roles:
            raise PreferenceError(f"Unknown notification category {change.get('category')!r}.")
        for key, channel in (("inApp", "in_app"), ("email", "email")):
            if key not in change:
                continue
            value = change[key]
            if not isinstance(value, bool):
                raise PreferenceError(f"{key} must be true or false.")
            if cat.locked and not value:
                raise PreferenceError(f"{cat.label} notifications can't be turned off.")
            if channel == "email" and not cat.email and value:
                raise PreferenceError(f"There are no emails for {cat.label.lower()}.")
            rows.append((user["id"], cat.id, channel, value, utcnow()))
    if rows:
        tx.executemany(
            """INSERT INTO notification_preferences (user_id, category, channel, enabled, updated_at)
               VALUES (%s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE enabled = VALUES(enabled), updated_at = VALUES(updated_at)""",
            rows,
        )


def wants(run_query, user_id: str, category: str, channel: str) -> bool:
    cat = CATEGORIES.get(category)
    if not cat:
        return channel == "in_app"
    if cat.locked:
        return True
    if channel == "email" and not cat.email:
        return False
    row = run_query(
        "SELECT enabled FROM notification_preferences WHERE user_id = %s AND category = %s AND channel = %s",
        (user_id, category, channel),
    )
    return bool(row[0]["enabled"]) if row else _default(cat, channel)


# ------------------------------------------------------------ event emails
def email_user(tx, user_id: str | None, type_: str, message: tuple[str, str, str]) -> bool:
    """Queue an event email to `user_id` if their preferences allow it. Returns True if queued."""
    import mailer

    if not user_id:
        return False
    user = tx.query_one("SELECT id, name, email, status FROM users WHERE id = %s", (user_id,))
    if not user or not user["email"] or user["status"] == "suspended":
        return False
    if not wants(tx.query, user_id, category_for(type_), "email"):
        return False
    subject, text, html = message
    mailer.queue_email(tx, to=user["email"], to_name=user["name"], subject=subject, text=text, html=html,
                       kind=type_, user_id=user_id)
    tx.after_commit(mailer.wake)
    return True


def _name(tx, user_id: str) -> str:
    row = tx.query_one("SELECT name FROM users WHERE id = %s", (user_id,))
    return (row or {}).get("name") or "there"


def _url(path: str) -> str:
    from flask import current_app

    return f"{current_app.config['FRONTEND_URL']}{path}"


def email_account_decision(tx, user: dict, approved: bool) -> bool:
    msg = (tpl.account_approved(user["name"], user["role"], _url("/login")) if approved
           else tpl.account_rejected(user["name"], _url("/register")))
    return email_user(tx, user["id"], "account_approved" if approved else "account_rejected", msg)


def email_receipt(tx, order: dict) -> bool:
    """Receipt for a paid order (online at payment, cash at delivery). Not for a cancelled order."""
    if order.get("status") == "cancelled":
        return False
    lines = tx.query(
        """SELECT l.qty, l.unit_price, m.name FROM order_lines l JOIN menu_items m ON m.id = l.item_id
           WHERE l.order_id = %s ORDER BY l.id""",
        (order["id"],),
    )
    vendor = tx.query_one("SELECT name FROM vendors WHERE id = %s", (order["vendor_id"],)) or {"name": "J Eats"}
    msg = tpl.receipt(_name(tx, order["customer_id"]), order, lines, vendor["name"],
                      _url(f"/customer/track?id={order['id']}"))
    return email_user(tx, order["customer_id"], "receipt", msg)


def email_refund(tx, order: dict, amount) -> bool:
    msg = tpl.refund(_name(tx, order["customer_id"]), order["id"], amount, order["payment_method"],
                     _url("/customer/wallet" if order["payment_method"] == "wallet" else "/customer/orders"))
    return email_user(tx, order["customer_id"], "refund", msg)


def email_payout(tx, courier_id: str, amount, *, approved: bool, reference: str | None = None,
                 reason: str | None = None) -> bool:
    name = _name(tx, courier_id)
    msg = (tpl.payout_approved(name, amount, reference, _url("/courier/earnings")) if approved
           else tpl.payout_rejected(name, amount, reason or "", _url("/courier/earnings")))
    return email_user(tx, courier_id, "payout_approved" if approved else "payout_rejected", msg)


def email_settlement(tx, vendor_id: str, amount, reference: str | None, method: str) -> int:
    vendor = tx.query_one("SELECT name FROM vendors WHERE id = %s", (vendor_id,)) or {"name": "your cafeteria"}
    sent = 0
    for u in tx.query("SELECT id, name FROM users WHERE role = 'cafeteria' AND vendor_id = %s", (vendor_id,)):
        msg = tpl.settlement_paid(u["name"], vendor["name"], amount, reference, method, _url("/cafeteria"))
        sent += email_user(tx, u["id"], "settlement_paid", msg)
    return sent


# ------------------------------------------------------------ live signal
class _Signal:
    """A counter that goes up whenever a notification is saved. Streams wait on it."""

    def __init__(self):
        self._cond = threading.Condition()
        self.seq = 0

    def changed(self) -> None:
        with self._cond:
            self.seq += 1
            self._cond.notify_all()

    def wait(self, seen: int, timeout: float) -> int:
        """Return as soon as seq moves past `seen`, or after `timeout` seconds."""
        with self._cond:
            if self.seq == seen:
                self._cond.wait(timeout)
            return self.seq


signal = _Signal()


def changed() -> None:
    signal.changed()
