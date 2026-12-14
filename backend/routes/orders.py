"""Orders: customers place, track, cancel and reschedule; cafeterias run the kitchen.

POST /api/promos/check                 {code, subtotal, deliveryFees} -> {discount, code?, description}
POST /api/orders                       place an order (one per vendor) -> {orders, total, paymentRef, checkout?, dietWarnings}
                                       addressId? (a saved address) fills the delivery destination
                                       dropLocationId? or dropPin? {lat, lng} (+ dropNote?): where the rider
                                       goes, for live tracking (dropoffs.py resolves and checks it)
GET  /api/orders/mine                  the signed-in customer's orders
GET  /api/orders                       every order (admins)
GET  /api/orders/latest                the customer's latest active order
GET  /api/orders/<id>                  one order (its customer, vendor, rider or an admin)
POST /api/orders/<id>/cancel           {reason}
POST /api/orders/<id>/reschedule       {slot, scheduledFor?}
GET  /api/orders/<id>/receipt          plain-text receipt (JSON string)
GET  /api/orders/<id>/receipt-data     the customer's receipt from stored records (receipts.py): its own
                                       customer or an admin only; 409 {code} while there is no receipt yet

GET  /api/cafeteria/orders             orders for my vendor
POST /api/cafeteria/orders/<id>/status {status?}  next kitchen step
POST /api/cafeteria/orders/<id>/reject {reason}  cancel (placed..ready); reason required, shown to the customer
GET  /api/cafeteria/stats?range=today|week|month

Every status change goes through order_flow.change_status.
"""
import contextlib
import random
import re
from decimal import ROUND_HALF_UP, Decimal
from datetime import date, datetime, time, timedelta, timezone

from flask import Blueprint, jsonify, request

from auth import current_user, require_auth, require_role
import analytics
import charges
import dropoffs
import catalog
import diet
import finance
import rider_fee
import payments
import order_rules
import settlement
from common import (
    InsufficientFunds,
    error,
    has_column,
    local_now,
    log_event,
    money,
    notify,
    notify_vendor,
    rs,
    settings,
    utcnow,
)
from db import query, query_one, transaction
from inventory import move_stock
from listing import Period, period
from order_flow import ACTIVE, allowed as flow_allowed, campus_time_label, change_status, new_handover_code
from serializers import iso

from catalog import DEFAULT_IMAGE, service_averages
from order_views import one_order as _one, orders_json

from .customer import address_for_checkout
from .menu import SLOT_TIMES

bp = Blueprint("orders", __name__)

SPICES = ("mild", "medium", "hot")


class OrderError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@bp.errorhandler(OrderError)
def _order_error(exc: OrderError):
    return error(exc.status, str(exc))


# ---------------------------------------------------------------- JSON
def actor_of(user: dict) -> dict:
    return {"id": user["id"], "role": user["role"], "name": user["name"]}


# ---------------------------------------------------------------- promos
def promo_discount(tx, user_id: str, code, vendor_subtotals: dict) -> tuple[dict, str | None]:
    """The discount a cafeteria's promo code gives this checkout: {vendor_id: discount}.

    J Eats runs no promo codes (11 Dec 2026): only a code with promo_codes.vendor_id works,
    on that cafeteria's food only, and the cafeteria pays for it. Raises OrderError with a
    message for the customer when the code does not apply. One checkout counts as one use.
    """
    c = str(code or "").strip().upper()
    if not c:
        return {}, None
    promo = tx.query_one("SELECT * FROM promo_codes WHERE code = %s", (c[:20],))
    now = utcnow()
    if (not promo or not promo["active"] or not promo.get("vendor_id") or promo["kind"] == "free_delivery"
            or (promo["starts_at"] and now < promo["starts_at"]) or (promo["ends_at"] and now >= promo["ends_at"])):
        raise OrderError(400, f"Promo code “{c}” is not valid. Discounts come from cafeterias: use a code your cafeteria gave you.")
    vid = promo["vendor_id"]
    vendor = tx.query_one("SELECT name FROM vendors WHERE id = %s", (vid,)) or {"name": "its cafeteria"}
    subtotal = finance.dec(vendor_subtotals.get(vid) or 0)
    if not subtotal:
        raise OrderError(400, f"{c} is a {vendor['name']} code. Add something from {vendor['name']} to use it.")
    if promo["first_order_only"] and tx.query_one(
        "SELECT 1 FROM orders WHERE customer_id = %s AND vendor_id = %s AND status <> 'cancelled' LIMIT 1", (user_id, vid)
    ):
        raise OrderError(400, f"{c} is only valid on your first order from {vendor['name']}.")
    if subtotal < finance.dec(promo["min_subtotal"]):
        raise OrderError(400, f"{c} needs {rs(promo['min_subtotal'])} or more of {vendor['name']} food.")
    used_sql = "SELECT COUNT(DISTINCT payment_ref) AS n FROM orders WHERE promo_code = %s AND status <> 'cancelled'"
    if promo["max_uses"] is not None and tx.query_one(used_sql, (c,))["n"] >= promo["max_uses"]:
        raise OrderError(400, f"{c} has been fully used.")
    if promo["per_user_limit"] is not None and (
        tx.query_one(used_sql + " AND customer_id = %s", (c, user_id))["n"] >= promo["per_user_limit"]
    ):
        raise OrderError(400, f"You have already used {c}.")
    value = finance.dec(promo["value"])
    if promo["kind"] == "percent":
        discount = (subtotal * value / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)  # whole rupees
    else:
        discount = value
    if promo["max_discount"] is not None:
        discount = min(discount, finance.dec(promo["max_discount"]))
    return {vid: finance.dec(min(discount, subtotal))}, c


def hours_message(vendor: dict) -> str:
    """Why a slot outside a cafeteria's opening hours can't be booked."""
    return (f"{vendor['name']} is open {catalog.hours_text(catalog.opens_at(vendor))} to "
            f"{catalog.hours_text(catalog.closes_at(vendor))}. Choose a slot inside those hours.")


def payment_label(o: dict) -> str:
    """paymentStatus for people: a cancelled order that was never paid reads "not charged", not "pending"."""
    status = o.get("paymentStatus", "paid")
    return "not charged" if status == "pending" and o.get("status") == "cancelled" else status


class _Reader:
    """Lets promo_discount() run outside a transaction."""

    query_one = staticmethod(query_one)


@bp.post("/promos/check")
@require_role("customer")
def check_promo():
    body = request.get_json(silent=True) or {}
    # Prices come from the database: the cart's lines decide each cafeteria's food subtotal.
    per_vendor: dict[str, Decimal] = {}
    for l in body.get("lines") or []:
        try:
            item_id, qty = str(l.get("itemId") or ""), int(l.get("quantity"))
        except (TypeError, ValueError, AttributeError):
            return error(400, "Check the cart and try again.")
        item = query_one("SELECT vendor_id, price FROM menu_items WHERE id = %s", (item_id,))
        if item and qty > 0:
            per_vendor[item["vendor_id"]] = per_vendor.get(item["vendor_id"], Decimal("0")) + finance.dec(item["price"]) * qty
    discounts, code = promo_discount(_Reader, current_user()["id"], body.get("code"), per_vendor)
    discount = sum(discounts.values(), Decimal("0"))
    out = {"discount": money(discount), "description": ""}
    if code:
        out["code"] = code
        out["description"] = query_one("SELECT description FROM promo_codes WHERE code = %s", (code,))["description"]
    return jsonify(out)


# ---------------------------------------------------------------- place
def _next_order_number(tx) -> int:
    rows = tx.query("SELECT id FROM orders WHERE id LIKE 'JE-%%'")
    nums = [int(m.group(1)) for r in rows if (m := re.fullmatch(r"JE-(\d+)", r["id"]))]
    return max(nums, default=1044) + 1


def _next_pickup_token(tx, vendor_id: str, day) -> int:
    row = tx.query_one(
        "SELECT COALESCE(MAX(pickup_token), 0) AS n FROM orders WHERE vendor_id = %s AND token_date = %s", (vendor_id, day)
    )
    return int(row["n"]) + 1


def _payment_ref(tx, prefix: str) -> str:
    """A payment ref no order or payment uses yet (PAY-2417, CASH-2051 ...)."""
    row = tx.query_one(
        "SELECT COUNT(*) AS n FROM orders WHERE payment_ref LIKE %s", (f"{prefix}-%",)
    )
    base = 2000 + row["n"]
    for spread in (999, 9_999, 99_999, 999_999):
        ref = f"{prefix}-{base + random.randint(1, spread)}"
        if not (tx.query_one("SELECT 1 FROM orders WHERE payment_ref = %s LIMIT 1", (ref,))
                or tx.query_one("SELECT 1 FROM payments WHERE ref = %s", (ref,))):
            return ref
    raise OrderError(503, "Could not start the payment. Try again.")


@bp.post("/orders")
@require_role("customer")
def place_order():
    body = request.get_json(silent=True) or {}
    user = current_user()
    import security
    blocked = security.consume(
        ("order_create_user", user["id"]),
        message="You're placing orders too quickly. Please wait a moment and try again.",
        actor_id=user["id"], actor_role="customer", target_type="orders",
    )
    if blocked:
        return blocked
    lines = body.get("lines") or []
    fulfillment = body.get("fulfillment")
    payment = body.get("payment")
    destination = str(body.get("destination") or "").strip()[:160]
    slot = str(body.get("slot") or "").strip() or None
    notes = str(body.get("notes") or "").strip()[:2000] or None
    pre_order = bool(body.get("preOrder"))
    scheduled_for = body.get("scheduledFor") or None

    if not isinstance(lines, list) or not lines:
        return error(400, "Your cart is empty.")
    if fulfillment not in ("pickup", "delivery"):
        return error(400, "Choose pickup or delivery.")
    if payment not in ("cash", "card", "wallet"):
        return error(400, "Choose cash, card or wallet.")
    address_id = body.get("addressId") or None
    if fulfillment == "delivery" and address_id:
        saved = address_for_checkout(_Reader, user["id"], address_id)
        if not saved:
            return error(400, "That saved address was not found. Choose another or type a destination.")
        destination = saved["destination"]
        if saved["note"]:
            destination = f"{destination} · {saved['note']}"
        destination = destination[:160]
    # Live tracking (optional): where the rider goes, as a verified drop-off point or a pin
    # (current location / set on map / search), checked again here. The text destination stays.
    drop = None
    drop_note = str(body.get("dropNote") or "").strip()[:120] or None
    if fulfillment == "delivery" and has_column("orders", "drop_location_id"):
        try:
            drop = dropoffs.from_body(body)
        except dropoffs.DropoffError as exc:
            return jsonify(error=str(exc), code=exc.code), (400 if exc.code in ("bad_position", "unknown_dropoff") else 422)
        if drop and not destination:
            destination = drop["name"][:160]
    if fulfillment == "delivery" and not destination:
        return error(400, "Enter a campus delivery destination.")
    if slot and slot not in SLOT_TIMES:
        return error(400, "Choose one of the listed time slots.")
    if scheduled_for:
        try:
            scheduled_for = datetime.strptime(str(scheduled_for)[:10], "%Y-%m-%d").date()
        except ValueError:
            return error(400, "Choose a valid date for the pre-order.")
    # Scheduling that can't make sense: a date already gone, a later day without Pre-order, or a
    # pre-order (or pay-at-the-cafeteria delivery) without a time slot to count the deadlines from.
    campus_today = local_now().date()
    if scheduled_for and scheduled_for < campus_today:
        return error(400, "That date has already passed. Choose today or a later day.")
    if scheduled_for and scheduled_for > campus_today and not pre_order:
        return error(400, "To order for a later day, choose Pre-order.")
    if pre_order and not slot:
        return error(400, "Choose a time slot for the pre-order.")
    if payment == "cash" and fulfillment == "delivery" and not slot:
        return error(400, f"To pay at the cafeteria for a delivery, choose a delivery slot at least "
                          f"{catalog.SLOT_LEAD_MINUTES} minutes away.")

    wanted: dict[str, int] = {}
    clean_lines = []
    for l in lines:
        try:
            qty = int(l.get("quantity"))
        except (TypeError, ValueError, AttributeError):
            return error(400, "Each cart line needs a quantity.")
        if qty < 1:
            return error(400, "Quantities must be at least 1.")
        item_id = str(l.get("itemId") or "")
        spice = l.get("spice") if l.get("spice") in SPICES else "medium"
        clean_lines.append({"itemId": item_id, "qty": qty, "spice": spice, "notes": str(l.get("notes") or "").strip()[:255] or None})
        wanted[item_id] = wanted.get(item_id, 0) + qty

    try:
        with transaction() as tx:
            # Locking the settings row makes order placement one-at-a-time, so order
            # numbers and stock checks can't race.
            cfg = tx.query_one("SELECT * FROM platform_settings WHERE id = 1 FOR UPDATE") or settings(tx)
            if not cfg["ordering_open"]:
                raise OrderError(423, "Ordering is temporarily paused by the campus administrator.")
            direct = payment == "cash" and fulfillment == "delivery" and settlement.ready()
            if payment == "cash" and not direct and not pre_order and local_now().hour >= cfg["cash_cutoff_hour"]:
                raise OrderError(
                    400,
                    f"Cash orders close at {cfg['cash_cutoff_hour']}:00 for same-day orders. Pay with "
                    f"{'your wallet' if payments.gateway() == 'unavailable' else 'card or your wallet'}"
                    ", or pre-order to pay cash for a later day.",
                )

            marks = ", ".join(["%s"] * len(wanted))
            items = {
                m["id"]: m
                for m in tx.query(f"SELECT * FROM menu_items WHERE id IN ({marks}) FOR UPDATE", tuple(wanted))
            }
            vendors = {v["id"]: v for v in tx.query("SELECT * FROM vendors")}
            campus_now = local_now()
            # Pre-orders and pay-at-the-cafeteria delivery: at least SLOT_LEAD_MINUTES (60) before the slot,
            # so a 12:00 slot can be ordered until 11:00. Other orders: SAME_DAY_SLOT_LEAD_MINUTES (30).
            lead = catalog.slot_lead_minutes(pre_order, direct)
            if slot and catalog.slot_too_soon(slot, scheduled_for, campus_now, lead=lead):
                what = ("Pre-orders" if pre_order else "Pay-at-the-cafeteria deliveries") if lead == catalog.SLOT_LEAD_MINUTES \
                    else "Orders"
                raise OrderError(400, f"{what} must be placed at least {lead} minutes before their time slot. "
                                      "Choose a later slot.")
            # A pre-order for a later day may be placed after closing time; anything for today may not.
            for_today = not pre_order or not scheduled_for or scheduled_for <= campus_now.date()
            cart_rule = order_rules.check_cart(
                [items[i]["vendor_id"] for i in wanted if i in items], vendors,
                tx.query(f"""SELECT vendor_id, pre_order, scheduled_for FROM orders WHERE customer_id = %s
                             AND status IN ({", ".join(["%s"] * len(ACTIVE))})""", (user["id"], *ACTIVE)),
                campus_now.date(), for_today,
            )
            if cart_rule:
                raise OrderError(*cart_rule)
            for item_id, qty in wanted.items():
                item = items.get(item_id)
                if item and item["auto_hidden"]:
                    raise OrderError(409, f"{item['name']} is sold out.")
                if not item or not item["available"]:
                    raise OrderError(409, f"{item['name'] if item else 'An item'} is no longer on the menu.")
                if item["stock"] < qty:
                    raise OrderError(409, f"Only {item['stock']} × {item['name']} left. Update the quantity to continue.")
                vendor = vendors.get(item["vendor_id"])
                if vendor and not vendor["open_now"]:
                    raise OrderError(409, f"{vendor['name']} is closed right now.")
                if vendor and for_today and catalog.closed_for_today(vendor, campus_now):
                    raise OrderError(409, f"{vendor['name']} closed at {catalog.hours_text(catalog.closes_at(vendor))} today. "
                                          "Choose Pre-order to schedule it for another day.")
                if vendor and slot and catalog.slot_outside_hours(vendor, slot):
                    raise OrderError(409, hours_message(vendor))

            # One order per vendor, so each kitchen only sees its own ticket. Prices come
            # from the database, never from the browser.
            by_vendor: dict[str, list[dict]] = {}
            for l in clean_lines:
                item = items[l["itemId"]]
                by_vendor.setdefault(item["vendor_id"], []).append({**l, "unitPrice": finance.dec(item["price"]), "name": item["name"]})
            # Money is Decimal from here on (exact cents), so the checkout's journal balances to the cent.
            # The rider fee (one per cafeteria) is paid to the rider in cash, so it is not part of
            # what the wallet or card pays; the wallet must still hold it as a guarantee.
            # The rates are read inside this transaction, which holds the settings lock, and an admin
            # changing a rate takes the same lock: the fee and its parts can't come from two versions.
            fee_parts = rider_fee.quote(user, cfg, rider_fee.rates(tx.query)) if fulfillment == "delivery" else None
            fee = fee_parts["final"] if fee_parts else Decimal("0.00")
            expected = body.get("expectedFee")
            if fee_parts and expected is not None:
                try:
                    expected = finance.dec(expected)
                except Exception:  # noqa: BLE001 - unreadable: treat as changed
                    expected = None
                if expected != fee:
                    raise OrderError(409, f"The delivery fee is now {rs(fee)}"
                                          f"{' (rain rates are on)' if fee_parts['weather'] == 'rainy' else ''}. "
                                          "Check your order and place it again.")
            vendor_subtotals = {vid: sum((l["unitPrice"] * l["qty"] for l in ls), Decimal("0")) for vid, ls in by_vendor.items()}
            discounts, promo = promo_discount(tx, user["id"], body.get("promoCode"), vendor_subtotals)
            grand_total = finance.dec(sum(vendor_subtotals.values(), Decimal("0")) - sum(discounts.values(), Decimal("0")))
            direct_by = None
            if direct:
                # Cash on delivery: the rider never carries food money. The whole food bill is paid at
                # the cafeteria counter and verified by its staff DIRECT_PAY_LEAD (30 min) before the slot.
                # (Decision D1, which kept this off while wallet top-ups were unavailable, is gone with the wallet
                # guarantee: COD needs no wallet balance, 13 Dec 2026.)
                if len(by_vendor) > 1:
                    raise OrderError(400, "Pay-at-the-cafeteria delivery works for one cafeteria at a time. Order from "
                                          "each cafeteria separately, or pay online.")
                due = settlement.scheduled_at({"slot": slot, "pre_order": pre_order, "scheduled_for": scheduled_for,
                                               "created_at": utcnow()})
                direct_by = due - settlement.DIRECT_PAY_LEAD if due else None
                if not direct_by or direct_by <= utcnow():
                    raise OrderError(400, f"To pay at the cafeteria for a delivery, choose a delivery slot at least "
                                          f"{catalog.SLOT_LEAD_MINUTES} minutes away: the cafeteria must confirm your "
                                          f"payment {settlement.DIRECT_PAY_LEAD_MINUTES} minutes before it. Or pay online now.")
            # The wallet is optional (13 Dec 2026): no minimum balance and nothing reserved, for any payment
            # method, COD included. Only a wallet-paid order needs the wallet, and only for its food.
            if payment == "wallet":
                wallet_row = tx.query_one("SELECT balance FROM wallets WHERE user_id = %s FOR UPDATE", (user["id"],))
                balance = finance.dec(wallet_row["balance"] if wallet_row else 0)
                if balance < grand_total:
                    raise OrderError(402, f"Wallet balance {rs(balance)} is too low for {rs(grand_total)}. Top up, or "
                                          "choose another way to pay.")
            # A confirmed unpaid cancellation or rider charge pauses new orders until it is settled (charges.py).
            blocked = charges.ordering_block(tx.query_one, user["id"])
            if blocked:
                raise OrderError(409, blocked)

            prefix = "CASH" if payment == "cash" else "PAY"
            payment_ref = _payment_ref(tx, prefix)
            card = None
            if payment == "card" and grand_total > 0:
                card = payments.create(tx, ref=payment_ref, purpose="order", user_id=user["id"], amount=grand_total)
            awaiting_card = bool(card and card["status"] == "pending")
            pay_status = "pending" if payment == "cash" or awaiting_card else "paid"
            now = utcnow()
            token_day = local_now().date()
            number = _next_order_number(tx)
            created_ids = []
            for vendor_id, vlines in by_vendor.items():
                vendor = vendors.get(vendor_id) or {"name": "Campus vendor"}
                order_id = f"JE-{number}"
                number += 1
                subtotal = vendor_subtotals[vendor_id]
                discount = discounts.get(vendor_id, Decimal("0"))
                total = finance.dec(subtotal - discount)
                dest = vendor["name"] if fulfillment == "pickup" else destination
                tx.execute(
                    """INSERT INTO orders (id, customer_id, vendor_id, status, fulfillment, payment_method, payment_status,
                                           payment_ref, pickup_token, token_date, handover_code, total, delivery_fee,
                                           discount, promo_code, commission_rate, destination, slot, scheduled_for,
                                           pre_order, notes, money_model, created_at)
                       VALUES (%s, %s, %s, 'placed', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'v2', %s)""",
                    (order_id, user["id"], vendor_id, fulfillment, payment, pay_status,
                     payment_ref, _next_pickup_token(tx, vendor_id, token_day), token_day,
                     new_handover_code() if fulfillment == "delivery" else None, total, fee, discount,
                     promo if discount else None, finance.new_order_rate(cfg, vendor), dest, slot, scheduled_for,
                     pre_order, notes, now),
                )
                if drop:
                    tx.execute("""UPDATE orders SET drop_location_id = %s, drop_lat = %s, drop_lng = %s, drop_note = %s
                                  WHERE id = %s""", (drop["locationId"], drop["lat"], drop["lng"], drop_note, order_id))
                if fee_parts and rider_fee.ready():
                    # The fee's parts, frozen with the order and never recalculated (migration 017).
                    tx.execute("""UPDATE orders SET fee_category = %s, fee_weather = %s, fee_normal = %s,
                                  fee_rain_surcharge = %s WHERE id = %s""",
                               (fee_parts["category"], fee_parts["weather"], fee_parts["normal"],
                                fee_parts["surcharge"], order_id))
                if direct and total > 0:
                    settlement.create_direct_payment(tx, ref=payment_ref, user_id=user["id"], vendor_id=vendor_id,
                                                     amount=total)
                tx.executemany(
                    "INSERT INTO order_lines (order_id, item_id, qty, unit_price, spice, notes) VALUES (%s, %s, %s, %s, %s, %s)",
                    [(order_id, l["itemId"], l["qty"], l["unitPrice"], l["spice"], l["notes"]) for l in vlines],
                )
                sold: dict[str, int] = {}
                for l in vlines:
                    sold[l["itemId"]] = sold.get(l["itemId"], 0) + l["qty"]
                for item_id, n in sold.items():
                    move_stock(tx, item_id, -n, "sale", order_id=order_id, actor_id=user["id"])
                tx.execute(
                    """INSERT INTO order_status_history (order_id, status, actor_id, actor_role, at)
                       VALUES (%s, 'placed', %s, 'customer', %s)""",
                    (order_id, user["id"], now),
                )
                summary = ", ".join(f"{l['qty']}× {l['name']}" for l in vlines)
                if not awaiting_card:  # a card order waiting for PayHere reaches the kitchen once paid
                    notify_vendor(
                        tx, vendor_id, f"New {'pre-order' if pre_order else 'order'} {order_id}",
                        f"{user['name']} · {summary} · {fulfillment}", "/cafeteria/orders", type="kitchen_order"
                    )
                log_event(tx, "info", f"Order {order_id} placed by {user['name']} at {vendor['name']} ({rs(total)})")
                created_ids.append(order_id)

            marks = ", ".join(["%s"] * len(created_ids))
            # One journal for the checkout: the wallet debit and every order's sale row balance out.
            # A cash order moves no money until delivery (its delivery journal), so it gets none here.
            checkout_journal = (contextlib.nullcontext() if pay_status != "paid" else
                                finance.journal(tx, f"checkout:{payment_ref}", "checkout", order_id=created_ids[0],
                                                created_by=user["id"]))
            with checkout_journal:
                if payment == "wallet" and grand_total > 0:
                    try:
                        finance.wallet(tx, user["id"], "debit", grand_total, label=f"Order {', '.join(created_ids)}",
                                       kind="payment", ref=payment_ref, method="wallet")
                    except InsufficientFunds:
                        bal = tx.query_one("SELECT balance FROM wallets WHERE user_id = %s", (user["id"],))
                        raise OrderError(402, f"Wallet balance {rs(bal['balance'] if bal else 0)} is too low for {rs(grand_total)}. Top up first.")
                rows = tx.query(f"SELECT * FROM orders WHERE id IN ({marks}) ORDER BY id", tuple(created_ids))
                if pay_status == "paid":
                    for row in rows:
                        finance.order_paid(tx, row, party=user["name"])
            if awaiting_card:
                notify(tx, user_id=user["id"], title="Finish paying by card",
                       body=f"{', '.join(created_ids)} · {rs(grand_total)} · complete the card payment to confirm.",
                       href=f"/customer/track?id={created_ids[0]}", type="payment_pending")
            else:
                method = "card (simulated)" if payment == "card" else payment
                cash_fee = f" · pay the rider {rs(fee)} in cash per delivery" if fee else ""
                if direct_by:
                    cash_fee = (f" · pay {rs(grand_total)} for the food at {vendors[rows[0]['vendor_id']]['name']}'s counter "
                                f"by {campus_time_label(direct_by)}, or the order is cancelled{cash_fee}")
                notify(tx, user_id=user["id"], title="Order confirmed",
                       body=f"{', '.join(created_ids)} · {rs(grand_total)} · {method}{cash_fee}", href=f"/customer/track?id={created_ids[0]}", type="order_confirmed")
            created = orders_json(rows, tx.query, show_code=True)
            warnings = diet.clashes(tx.query, user["id"], list(items.values()))
            checkout = payments.checkout(card, user, items=f"J Eats {', '.join(created_ids)}",
                                         return_path=f"/customer/payment/complete?id={created_ids[0]}") if awaiting_card else None
    except OrderError as exc:
        return error(exc.status, str(exc))
    out = dict(orders=created, total=money(grand_total), paymentRef=payment_ref, dietWarnings=warnings,
               riderFeeCash=money(fee * len(created)) if fee else 0)
    if direct_by:
        out["payAtCafeteriaBy"] = iso(direct_by)
    if checkout:
        out["checkout"] = checkout
    return jsonify(out), 201


# ---------------------------------------------------------------- read
@bp.get("/orders/mine")
@require_role("customer")
def my_orders():
    rows = query("SELECT * FROM orders WHERE customer_id = %s ORDER BY created_at DESC, id DESC", (current_user()["id"],))
    return jsonify(orders_json(rows, show_code=True))


@bp.get("/orders")
@require_role("admin")
def all_orders():
    return jsonify(orders_json(query("SELECT * FROM orders ORDER BY created_at DESC, id DESC"), show_code=True))


def _can_see(user: dict, order: dict) -> bool:
    if user["role"] == "admin":
        return True
    if user["role"] == "customer":
        return order["customer_id"] == user["id"]
    if user["role"] == "cafeteria":
        return order["vendor_id"] == user["vendor_id"]
    if user["role"] == "courier":
        # Only the rider who holds (or held) the job. An open job is a preview on the job board
        # (courier_views.jobs_json): its full order, with who ordered it, stays hidden (Campus Shield C3).
        job = query_one("SELECT status, courier_id FROM courier_jobs WHERE order_id = %s", (order["id"],))
        return bool(job) and job["courier_id"] == user["id"]
    return False


@bp.get("/orders/latest")
@require_role("customer")
def latest_order():
    rows = query("SELECT * FROM orders WHERE customer_id = %s ORDER BY created_at DESC, id DESC", (current_user()["id"],))
    active = [r for r in rows if r["status"] in ACTIVE]
    pick = (active or rows)[:1]
    if not pick:
        return error(404, "No orders yet.")
    return jsonify(orders_json(pick, show_code=True)[0])


@bp.get("/orders/live")
@require_role("customer")
def live_orders():
    """My live orders due today, each with an arrival (or ready) window: the customer's bottom bar."""
    import order_eta

    return jsonify(orders=order_eta.live_orders(query, current_user()["id"]),
                   maxActive=order_rules.MAX_ACTIVE_ORDERS, sameCanteenOk=order_rules.SAME_CANTEEN_LIVE_ORDERS_OK)


@bp.get("/orders/<order_id>")
@require_auth
def get_order(order_id: str):
    row = query_one("SELECT * FROM orders WHERE id = %s", (order_id,))
    user = current_user()
    if not row or not _can_see(user, row):
        return error(404, "Order not found.")
    return jsonify(orders_json([row], show_code=user["role"] in ("customer", "admin"))[0])


# ---------------------------------------------------------------- cancel
@bp.post("/orders/<order_id>/cancel")
@require_role("customer")
def cancel_order(order_id: str):
    """The customer cancels before the kitchen starts preparing (placed or accepted): 100% of the food paid is
    refunded. Checked here on the server under the order's row lock, whatever the page shows: a "Start preparing"
    and a cancel on the same order run one after the other, and the second one is refused. A repeated cancel is
    refused too (409), so it can never refund twice."""
    user = current_user()
    import security
    blocked = security.consume(
        ("order_cancel_user", user["id"]),
        message="Too many cancellation attempts. Please wait a moment.",
        actor_id=user["id"], actor_role="customer", target_type="order", target_id=order_id,
    )
    if blocked:
        return blocked
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()[:200] or "Cancelled by customer"
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s AND customer_id = %s FOR UPDATE", (order_id, user["id"]))
        if not order:
            return error(404, "Order not found.")
        if order["status"] not in settlement.CUSTOMER_CANCEL_STAGES:
            return error(409, "This order is already cancelled." if order["status"] == "cancelled"
                         else "This order has been delivered and can't be cancelled." if order["status"] == "delivered"
                         else settlement.PREP_STARTED_MESSAGE)
        updated = change_status(tx, order, "cancelled", actor_of(user), reason=reason, note=f"Customer: {reason}",
                                denied=settlement.PREP_STARTED_MESSAGE)
        notify_vendor(tx, order["vendor_id"], f"Order {order_id} cancelled", f"{user['name']}: {reason}", "/cafeteria/orders", type="kitchen_order_cancelled")
        notify(
            tx, user_id=user["id"], title=f"Order {order_id} cancelled",
            body=settlement.customer_note(tx, order),
            href="/customer/orders", type="order_cancelled"
        )
        log_event(tx, "info", f"Order {order_id} cancelled by customer")
        out = _one(order_id, tx.query, show_code=True)
    return jsonify(out)


@bp.post("/orders/<order_id>/reschedule")
@require_role("customer")
def reschedule_order(order_id: str):
    user = current_user()
    body = request.get_json(silent=True) or {}
    slot = str(body.get("slot") or "")
    if slot not in SLOT_TIMES:
        return error(400, "Choose one of the listed time slots.")
    scheduled_for = body.get("scheduledFor") or None
    if scheduled_for:
        try:
            scheduled_for = datetime.strptime(str(scheduled_for)[:10], "%Y-%m-%d").date()
        except ValueError:
            return error(400, "Choose a valid date.")
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s AND customer_id = %s FOR UPDATE", (order_id, user["id"]))
        if not order:
            return error(404, "Order not found.")
        if order["status"] != "placed":
            return error(409, "Only orders the kitchen has not accepted can be rescheduled.")
        lead = catalog.slot_lead_minutes(bool(order["pre_order"]), settlement.is_direct(order))
        if catalog.slot_too_soon(slot, scheduled_for or order["scheduled_for"], local_now(), lead=lead):
            return error(400, f"Choose a slot at least {lead} minutes from now.")
        vendor = tx.query_one("SELECT * FROM vendors WHERE id = %s", (order["vendor_id"],))
        if vendor and catalog.slot_outside_hours(vendor, slot):
            return error(409, hours_message(vendor))
        tx.execute(
            "UPDATE orders SET slot = %s, scheduled_for = COALESCE(%s, scheduled_for) WHERE id = %s",
            (slot, scheduled_for, order_id),
        )
        notify_vendor(tx, order["vendor_id"], f"Order {order_id} rescheduled", f"{user['name']} moved pickup to {slot}.", "/cafeteria/orders", type="kitchen_order_updated")
        log_event(tx, "info", f"Order {order_id} rescheduled to {slot}")
        out = _one(order_id, tx.query, show_code=True)
    return jsonify(out)


@bp.get("/orders/<order_id>/receipt")
@require_auth
def receipt(order_id: str):
    row = query_one("SELECT * FROM orders WHERE id = %s", (order_id,))
    if not row or not _can_see(current_user(), row):
        return error(404, "Order not found.")
    o = orders_json([row])[0]
    placed = row["created_at"].replace(tzinfo=timezone.utc).astimezone(local_now().tzinfo)
    promo = o.get("promoCode") or ""
    text = "\n".join(
        [
            "J EATS · UNIVERSITY OF SRI JAYEWARDENEPURA",
            "Demo receipt — no real payment was processed",
            "-" * 52,
            f"Order      {o['id']}",
            f"Receipt    RC-{o['id'][3:]}",
            f"Payment    {o.get('paymentRef', '-')} · {o['payment']} · {payment_label(o)}",
            f"Vendor     {o.get('vendorName', '-')}",
            f"Customer   {o['customerName']}",
            f"Placed     {placed.strftime('%d/%m/%Y, %H:%M:%S')}",
            f"Fulfilment {o['fulfillment']}{' · ' + o['destination'] if o.get('destination') else ''}{' · ' + o['slot'] if o.get('slot') else ''}",
            f"Status     {o['status'].replace('_', ' ')}",
            "-" * 52,
            *[f"  {l['qty']} × {l['name']:<32} {rs(l['unitPrice'] * l['qty'])}" for l in o["lines"]],
            *([f"  Rider fee, paid to the rider in cash  {rs(o.get('deliveryFee', 0))}"]
              + ([f"    ({rs(o['feeBreakdown']['normal'])} + {rs(o['feeBreakdown']['rainSurcharge'])} rain)"]
                 if (o.get("feeBreakdown") or {}).get("rainSurcharge") else [])
              if o.get("riderFeeCash")
              else [f"  Delivery fee{'':<29} {rs(o.get('deliveryFee', 0))}"]),
            *([f"  Promo {promo}{'':<{max(1, 35 - len(promo))}}-{rs(o['discount'])}"] if o.get("discount") else []),
            "-" * 52,
            f"  TOTAL{'':<36} {rs(o['total'])}",
            "",
        ]
    )
    return jsonify(text)


@bp.get("/orders/<order_id>/receipt-data")
@require_auth
def receipt_data(order_id: str):
    """The structured receipt behind the receipt page, PDF and print. Only the order's own customer (or an
    admin) gets it: everyone else, the cafeteria and riders included, gets 404, the same as a made-up id."""
    import receipts

    user = current_user()
    row = query_one("SELECT * FROM orders WHERE id = %s", (str(order_id)[:12],))
    if not row or not (user["role"] == "admin" or (user["role"] == "customer" and row["customer_id"] == user["id"])):
        return error(404, "Order not found.")
    try:
        return jsonify(receipts.build(query, row))
    except receipts.ReceiptUnavailable as exc:
        return jsonify(error=str(exc), code=exc.code), 409


# ---------------------------------------------------------------- cafeteria side
# The kitchen's "next step" button. Which changes are allowed lives in order_flow.TRANSITIONS.
NEXT_STEP = {"placed": "accepted", "accepted": "preparing", "preparing": "ready"}
CUSTOMER_COPY = {
    "accepted": "accepted your order",
    "preparing": "started preparing your order",
    "ready": "has your order ready",
    "delivered": "marked your order as collected",
}


def _vendor_or_404():
    vid = current_user()["vendor_id"]
    if not vid:
        raise OrderError(404, "No cafeteria is linked to this account yet.")
    return vid


@bp.get("/cafeteria/orders")
@require_role("cafeteria")
def vendor_orders():
    vid = _vendor_or_404()
    return jsonify(orders_json(query("SELECT * FROM orders WHERE vendor_id = %s ORDER BY created_at DESC, id DESC", (vid,))))


@bp.post("/cafeteria/orders/<order_id>/status")
@require_role("cafeteria")
def advance_order(order_id: str):
    vid = _vendor_or_404()
    wanted = (request.get_json(silent=True) or {}).get("status") or None
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s AND vendor_id = %s FOR UPDATE", (order_id, vid))
        if not order:
            return error(404, "Order not found.")
        target = wanted or NEXT_STEP.get(order["status"])
        if order["status"] == "ready" and order["fulfillment"] == "pickup":
            target = "delivered"
        if target == "delivered" and order["fulfillment"] == "delivery":
            return error(409, "Delivery orders are completed by the rider.")
        if target not in NEXT_STEP.values() and target != "delivered":
            return error(409, "This order has no further kitchen step.")
        change_status(tx, order, target, actor_of(current_user()), denied="This order has no further kitchen step.")
        vendor = tx.query_one("SELECT name FROM vendors WHERE id = %s", (vid,))
        copy = CUSTOMER_COPY.get(target)
        if copy:
            extra = " A rider is being assigned." if target == "ready" and order["fulfillment"] == "delivery" else ""
            notify(tx, user_id=order["customer_id"], title=f"Order {order_id}", body=f"{vendor['name']} {copy}.{extra}",
                   href=f"/customer/track?id={order_id}", type="order_update")
        log_event(tx, "ok" if target == "delivered" else "info", f"{vendor['name']}: {order_id} → {target.replace('_', ' ')}")
        out = _one(order_id, tx.query)
    return jsonify(out)


def _direct_payment(tx, order: dict):
    """The pending counter payment of a cash delivery order, locked."""
    return tx.query_one("SELECT * FROM payments WHERE ref = %s AND provider = 'cafeteria' FOR UPDATE",
                        (order["payment_ref"],))


@bp.get("/cafeteria/direct-payments")
@require_role("cafeteria")
def awaiting_direct_payments():
    """Cash delivery orders whose food the customer still has to pay at this counter."""
    vid = _vendor_or_404()
    rows = query("""SELECT o.* FROM orders o JOIN payments p ON p.ref = o.payment_ref AND p.provider = 'cafeteria'
                    WHERE o.vendor_id = %s AND o.status = 'placed' AND p.status = 'pending'
                    ORDER BY o.created_at""", (vid,))
    return jsonify(orders_json(rows))


@bp.post("/cafeteria/orders/<order_id>/direct-payment")
@require_role("cafeteria")
def verify_direct_payment(order_id: str):
    """Staff confirm the customer paid the whole food bill at this counter. {receipt, amount}: the
    counter receipt number (unique per cafeteria, so one payment can't count for two orders) and the
    amount taken, which must equal the food total exactly."""
    vid = _vendor_or_404()
    body = request.get_json(silent=True) or {}
    receipt = re.sub(r"\s+", " ", str(body.get("receipt") or "")).strip()[:40]
    if len(receipt) < 3:
        return error(400, "Enter the receipt number from your counter (at least 3 characters).")
    try:
        amount = finance.dec(body.get("amount"))
    except Exception:  # noqa: BLE001 - any unreadable amount
        return error(400, "Enter the amount the customer paid.")
    staff = current_user()
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s AND vendor_id = %s FOR UPDATE", (order_id, vid))
        if not order:
            return error(404, "Order not found.")
        pay = _direct_payment(tx, order) if settlement.is_direct(order) else None
        if not pay:
            return error(409, "This order is not paid at your counter.")
        if pay["status"] == "paid":
            return error(409, "This payment was already confirmed.")
        if pay["status"] != "pending" or order["status"] != "placed":
            return error(409, "Only orders still waiting for the kitchen can have their payment confirmed.")
        due = settlement.verify_by(order)
        if due and utcnow() > due:
            return error(409, f"Too late: counter payments must be confirmed by {campus_time_label(due)}, "
                              f"{settlement.DIRECT_PAY_LEAD_MINUTES} minutes before the delivery slot. The order is "
                              "cancelled automatically.")
        if amount != finance.dec(order["total"]):
            # Exact amount only (plan revision 4, A1): J Eats records the food bill, not the cash tendered;
            # any change comes from the cafeteria's till as usual.
            return error(400, f"The food comes to {rs(order['total'])}. Enter exactly {rs(order['total'])} "
                              "(give any change from your till as usual).")
        if tx.query_one("SELECT 1 FROM payments WHERE vendor_id = %s AND receipt_ref = %s", (vid, receipt)):
            return error(409, f"Receipt {receipt} is already used for another order.")
        settlement.verify_direct_payment(tx, order, pay, staff, receipt, amount)
        notify(tx, user_id=order["customer_id"], title=f"Payment received · {order_id}",
               body=f"The cafeteria confirmed your {rs(order['total'])} food payment (receipt {receipt}). Pay the rider "
                    "only the delivery fee.", href=f"/customer/track?id={order_id}", type="payment_received")
        log_event(tx, "ok", f"{staff['name']} confirmed the {rs(order['total'])} counter payment for {order_id} "
                            f"(receipt {receipt})")
        out = _one(order_id, tx.query)
    return jsonify(out)


@bp.post("/cafeteria/orders/<order_id>/direct-payment/reject")
@require_role("cafeteria")
def reject_direct_payment(order_id: str):
    """The customer didn't pay (or paid the wrong amount) at the counter: cancel the order. Nothing was paid."""
    vid = _vendor_or_404()
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()[:200] or "Food not paid at the counter"
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s AND vendor_id = %s FOR UPDATE", (order_id, vid))
        if not order:
            return error(404, "Order not found.")
        pay = _direct_payment(tx, order) if settlement.is_direct(order) else None
        if not pay or pay["status"] != "pending":
            return error(409, "Only an unconfirmed counter payment can be rejected.")
        settlement.reject_direct_payment(tx, pay, reason)
        change_status(tx, order, "cancelled", actor_of(current_user()), reason=reason, note=f"Counter payment: {reason}",
                      denied="This order can no longer be cancelled.", fault="customer")
        notify(tx, user_id=order["customer_id"], title=f"Order {order_id} cancelled",
               body=f"The cafeteria couldn't confirm your food payment: {reason}. Nothing was charged.",
               href="/customer/orders", type="order_cancelled")
        log_event(tx, "warn", f"Counter payment for {order_id} rejected: {reason}")
        out = _one(order_id, tx.query)
    return jsonify(out)


@bp.post("/cafeteria/refunds/<refund_id>/returned")
@require_role("cafeteria")
def cash_refund_returned(refund_id: str):
    """The cafeteria handed a counter-paid refund back to the customer in cash. {note?}"""
    vid = _vendor_or_404()
    note = str((request.get_json(silent=True) or {}).get("note") or "").strip()[:80] or None
    staff = current_user()
    # The refund is completed only here, when staff confirm they handed the cash over: never automatically,
    # and never as a wallet credit. Who (resolved_by), when (resolved_at), how much (amount) and a reference
    # are recorded on the refund row; the journal key direct-refund:<refund> makes a second booking impossible.
    with transaction() as tx:
        row = tx.query_one("""SELECT r.* FROM refunds r JOIN orders o ON o.id = r.order_id
                              WHERE r.id = %s AND o.vendor_id = %s FOR UPDATE""", (refund_id, vid))
        if not row or row["source"] != "cafeteria_direct":
            return error(404, "Refund not found.")
        if row["status"] == "completed":
            return error(409, "This refund is already recorded as handed back.")
        if row["status"] != "pending":
            return error(409, "Only a pending cash refund can be recorded as handed back.")
        reference = settlement.cash_refund_reference(row, note)
        settlement.refund_returned(tx, row, staff, reference)
        notify(tx, user_id=row["customer_id"], title=f"Cash refund given · {row['order_id']}",
               body=f"The cafeteria recorded that it gave you {rs(row['amount'])} back in cash (reference {reference}).",
               href="/customer/orders", type="refund")
        log_event(tx, "ok", f"{staff['name']} handed back the {rs(row['amount'])} cash refund for {row['order_id']}")
        out = _one(row["order_id"], tx.query)
    return jsonify(out)


@bp.post("/cafeteria/orders/<order_id>/reject")
@require_role("cafeteria")
def reject_order(order_id: str):
    vid = _vendor_or_404()
    # The customer sees this reason, so a cafeteria can't cancel without one.
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()[:200]
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s AND vendor_id = %s FOR UPDATE", (order_id, vid))
        if not order:
            return error(404, "Order not found.")
        if not flow_allowed(order, "cancelled", "cafeteria"):
            return error(409, "This order can no longer be cancelled.")
        if len(reason) < 3:
            return error(400, "Tell the customer why you are cancelling this order.")
        vendor = tx.query_one("SELECT name FROM vendors WHERE id = %s", (vid,))
        updated = change_status(tx, order, "cancelled", actor_of(current_user()), reason=reason,
                                note=f"{vendor['name']}: {reason}", denied="This order can no longer be rejected.")
        word = "declined" if order["status"] == "placed" else "cancelled"
        notify(tx, user_id=order["customer_id"], title=f"Order {order_id} {word} by {vendor['name']}",
               body=f"Reason: {reason}. {settlement.customer_note(tx, order)}", href=f"/customer/track?id={order_id}",
               type="order_declined")
        log_event(tx, "warn", f"{vendor['name']} cancelled {order_id} ({order['status']}): {reason}")
        out = _one(order_id, tx.query)
    return jsonify(out)


# ---------------------------------------------------------------- stats
def range_start_utc(rng: str) -> datetime:
    """Local midnight today (minus 6 or 29 days), as naive UTC for comparing with created_at."""
    now = local_now()
    start = datetime.combine(now.date(), time.min, tzinfo=now.tzinfo)
    if rng == "week":
        start -= timedelta(days=6)
    elif rng == "month":
        start -= timedelta(days=29)
    return start.astimezone(timezone.utc).replace(tzinfo=None)


@bp.get("/cafeteria/stats")
@require_role("cafeteria")
def vendor_stats():
    """The cafeteria Dashboard cards. Counted in MariaDB (Phase 6); same shape as before.

    /cafeteria/analytics (routes/analytics.py) has prep times, stock turnover, waste and ratings.
    """
    vid = _vendor_or_404()
    p = period("today")
    t = analytics.totals(query, p, vid)
    active = query_one("SELECT COUNT(*) AS n FROM orders WHERE vendor_id = %s AND status IN (%s, %s, %s, %s, %s)",
                       (vid, *ACTIVE))["n"]
    best = analytics.top_items(query, p, vid, limit=3)
    menu = {m["id"]: m for m in query(
        "SELECT id, image_url, price, stock FROM menu_items WHERE id IN (" + ", ".join(["%s"] * len(best)) + ")",
        tuple(b["itemId"] for b in best))} if best else {}
    reviews = query_one("""SELECT AVG(r.rating) AS avg, COUNT(*) AS n FROM reviews r JOIN menu_items m ON m.id = r.item_id
                           WHERE m.vendor_id = %s""", (vid,))
    week = analytics.trend(query, Period(None, None, local_now().date() - timedelta(days=6), local_now().date()), vid)
    return jsonify(
        sales=t["revenue"],
        completed=t["delivered"],
        active=active,
        cancelled=t["cancelled"],
        total=t["orders"],
        rating=float(reviews["avg"]) if reviews["n"] else 0,
        reviewCount=int(reviews["n"]),
        **service_averages(query, [vid])[vid],
        bestsellers=[
            {
                "itemId": b["itemId"],
                "name": b["name"],
                "qty": b["qty"],
                "image": (menu.get(b["itemId"], {}).get("image_url")) or DEFAULT_IMAGE,
                "price": money(menu[b["itemId"]]["price"]) if b["itemId"] in menu else 0,
                "stock": menu[b["itemId"]]["stock"] if b["itemId"] in menu else 0,
            }
            for b in best
        ],
        byHour=analytics.by_hour(query, p, vid, hours=analytics.CAFETERIA_HOURS),
        byDay=[{"d": date.fromisoformat(d["date"]).strftime("%a"), "v": d["revenue"]} for d in week],
    )
