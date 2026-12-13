"""Pre-order timing and pay-at-the-cafeteria delivery (owner's rules, 13 Dec 2026).

* A pre-order, or a cash delivery order (the food is paid at the cafeteria counter), must be placed
  at least SLOT_LEAD_MINUTES (60) before its slot: a 12:00 slot can be ordered until 11:00.
  Other orders keep the 30-minute lead.
* The cafeteria verifies the counter payment (receipt, exact amount, its own orders only, once) at
  least DIRECT_PAY_LEAD_MINUTES (30) before the slot, or the background job cancels the order:
  stock back once, the payment closed as expired, the wallet's rider-fee hold released, customer
  and cafeteria told. A verified order is never cancelled for it.
* No kitchen step (accept, start preparing, ready, out for delivery, delivered) for an order whose
  counter payment isn't verified, whoever calls the API.

The timing tests fix the campus clock (and the UTC clock the payment deadline is checked against)
instead of depending on when the suite runs.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from test_finance import assert_reconciled, bal, caf, headers, no_cutoff  # noqa: F401 (fixtures)
from test_rider_cash_fee import body, set_wallet, tomorrow_cash

TZ = ZoneInfo("Asia/Colombo")




@pytest.fixture()
def clock(monkeypatch, real_slot_lead):
    """Fix campus time to today at hour:minute, for the slot rules and for the payment deadline."""
    import routes.orders as orders_routes

    def set_(hour: int, minute: int = 0):
        fixed = real_slot_lead(hour, minute)
        utc = fixed.astimezone(timezone.utc).replace(tzinfo=None)
        monkeypatch.setattr(orders_routes, "utcnow", lambda: utc)
        return fixed

    return set_


def place(client, h, **kw):
    res = client.post("/api/orders", json=tomorrow_cash(**kw), headers=h)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["orders"][0]


def verify(client, caf, oid, receipt="R-5001", amount=1100):
    return client.post(f"/api/cafeteria/orders/{oid}/direct-payment", json={"receipt": receipt, "amount": amount},
                       headers=caf)


def step(client, caf, oid, status=None):
    return client.post(f"/api/cafeteria/orders/{oid}/status", json={"status": status} if status else {}, headers=caf)


def stock(sql, item="m_kottu"):
    return sql("SELECT stock FROM menu_items WHERE id=%s", (item,))[0]["stock"]


def reserved(app, user="u_cus"):
    import rider_fee
    from common import utcnow
    from db import query_one

    with app.app_context():
        return rider_fee.reserved(query_one, user, utcnow())


# ---------------------------------------------------------------- 1, 2: the 60-minute ordering rule
def test_pre_order_and_cash_delivery_need_60_minutes(client, customer_headers, admin_headers, sql, clock):
    set_wallet(client, admin_headers, sql, "u_cus", 2000)
    now = clock(11, 1)  # 59 minutes before 12:00
    today = now.date().isoformat()
    pre = {**body(fulfillment="pickup", slot="12:00"), "preOrder": True, "scheduledFor": today}
    before = sql("SELECT COUNT(*) n FROM orders")[0]["n"]
    res = client.post("/api/orders", json=pre, headers=customer_headers)
    assert res.status_code == 400 and "Pre-orders must be placed at least 60 minutes" in res.get_json()["error"]
    cod = body(payment="cash", slot="12:00", scheduledFor=today)
    res = client.post("/api/orders", json=cod, headers=customer_headers)
    assert res.status_code == 400 and "at least 60 minutes" in res.get_json()["error"]
    assert sql("SELECT COUNT(*) n FROM orders")[0]["n"] == before  # nothing saved, no stock taken

    clock(11, 0)  # exactly 60 minutes: allowed
    res = client.post("/api/orders", json=pre, headers=customer_headers)
    assert res.status_code == 201, res.get_json()
    res = client.post("/api/orders", json=cod, headers=customer_headers)
    assert res.status_code == 201, res.get_json()
    out = res.get_json()
    pay_by = datetime.fromisoformat(out["payAtCafeteriaBy"].replace("Z", "+00:00")).astimezone(TZ)
    assert (pay_by.hour, pay_by.minute) == (11, 30)  # verification deadline: 30 minutes before the slot


def test_normal_orders_keep_the_30_minute_lead(client, customer_headers, admin_headers, sql, clock):
    set_wallet(client, admin_headers, sql, "u_cus", 2000)
    clock(11, 30)
    res = client.post("/api/orders", json=body(slot="12:00"), headers=customer_headers)  # wallet delivery, today
    assert res.status_code == 201, res.get_json()
    clock(11, 31)
    res = client.post("/api/orders", json=body(slot="12:00"), headers=customer_headers)
    assert res.status_code == 400 and "30 minutes before" in res.get_json()["error"]


def test_impossible_scheduling_is_refused(client, customer_headers, admin_headers, sql, clock):
    set_wallet(client, admin_headers, sql, "u_cus", 2000)
    now = clock(9, 0)
    yesterday = (now.date() - timedelta(days=1)).isoformat()
    tomorrow = (now.date() + timedelta(days=1)).isoformat()
    for wrong, words in (
        ({"preOrder": True, "scheduledFor": yesterday}, "already passed"),
        ({"scheduledFor": tomorrow}, "choose Pre-order"),            # a later day, not a pre-order
        ({"preOrder": True, "scheduledFor": tomorrow, "slot": None}, "time slot"),
        ({"slot": "08:30", "preOrder": True, "scheduledFor": now.date().isoformat()}, "at least 60 minutes"),  # past slot
        ({"slot": "25:00"}, "listed time slots"),
    ):
        res = client.post("/api/orders", json=body(**wrong), headers=customer_headers)
        assert res.status_code == 400 and words in res.get_json()["error"], (wrong, res.get_json())


# ---------------------------------------------------------------- 3-6: verification
def test_cod_order_waits_for_the_counter_and_only_its_cafeteria_verifies_once(
        client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = place(client, customer_headers)
    assert o["paymentStatus"] == "pending" and o["counterPayment"]["status"] == "awaiting"
    assert o["counterPayment"]["verifyMinutes"] == 30
    assert o.get("vendorLocation")  # the customer is told where to pay
    assert bal(sql, "u_cus") == 100  # nothing taken from the wallet: it only guarantees the rider fee
    # Wrong amounts, another cafeteria, other roles: refused, nothing written.
    for wrong in (1000, 1100.5, 0, -1100):
        assert verify(client, caf, o["id"], amount=wrong).status_code == 400
    other = headers(client, "cafeteria", "burgerlab@sjp.ac.lk")
    assert verify(client, other, o["id"]).status_code == 404
    assert verify(client, customer_headers, o["id"]).status_code == 403
    assert verify(client, admin_headers, o["id"]).status_code == 403
    assert sql("SELECT status, verified_by FROM payments WHERE ref=%s", (o["paymentRef"],)) == [
        {"status": "pending", "verified_by": None}]
    seen = sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND type='payment_received'")[0]["n"]
    res = verify(client, caf, o["id"])
    assert res.status_code == 200 and res.get_json()["counterPayment"]["status"] == "verified"
    pay = sql("SELECT status, verified_by, verified_at, receipt_ref FROM payments WHERE ref=%s", (o["paymentRef"],))[0]
    caf_user = sql("SELECT id FROM users WHERE email='canteen@sjp.ac.lk'")[0]["id"]
    assert pay["status"] == "paid" and pay["verified_by"] == caf_user and pay["verified_at"] and pay["receipt_ref"] == "R-5001"
    assert sql("SELECT payment_status FROM orders WHERE id=%s", (o["id"],)) == [{"payment_status": "paid"}]
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND type='payment_received'")[0]["n"] == seen + 1
    res = verify(client, caf, o["id"], receipt="R-5002")
    assert res.status_code == 409 and "already confirmed" in res.get_json()["error"]
    assert sql("SELECT COUNT(*) n FROM journal_entries WHERE order_id=%s", (o["id"],))[0]["n"] == 1  # booked once
    assert_reconciled(client, admin_headers)


# ---------------------------------------------------------------- 7, 8, 11: the payment gate
def test_unpaid_food_never_reaches_the_kitchen_whoever_asks(client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = place(client, customer_headers)
    res = step(client, caf, o["id"])
    assert res.status_code == 409 and "Confirm the payment" in res.get_json()["error"]
    # Even if the order were already accepted (e.g. by an old client or a bug), it can't go further.
    sql("UPDATE orders SET status='accepted' WHERE id=%s", (o["id"],))
    for target in ("preparing", "ready"):
        res = step(client, caf, o["id"], target)
        assert res.status_code == 409, target
    res = client.post(f"/api/admin/orders/{o['id']}/status", json={"status": "preparing"}, headers=admin_headers)
    assert res.status_code == 409 and "Confirm the payment" in res.get_json()["error"]
    # A rejected payment is never good enough either.
    sql("UPDATE payments SET status='failed' WHERE ref=%s", (o["paymentRef"],))
    res = step(client, caf, o["id"], "preparing")
    assert res.status_code == 409 and "rejected" in res.get_json()["error"]
    assert sql("SELECT status FROM orders WHERE id=%s", (o["id"],)) == [{"status": "accepted"}]


def test_verified_order_is_prepared_when_its_window_opens(client, customer_headers, caf, admin_headers, sql,
                                                          monkeypatch):
    import order_flow

    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = place(client, customer_headers)
    assert verify(client, caf, o["id"]).status_code == 200
    res = step(client, caf, o["id"])
    assert res.status_code == 200 and res.get_json()["status"] == "accepted"
    row = sql("SELECT * FROM orders WHERE id=%s", (o["id"],))[0]
    with client.application.app_context():
        opens = order_flow.prep_from(row)
        assert opens == order_flow.due_at(row) - timedelta(minutes=60)
    monkeypatch.setattr(order_flow, "utcnow", lambda: opens - timedelta(minutes=1))
    res = step(client, caf, o["id"])
    assert res.status_code == 409 and "start preparing it from" in res.get_json()["error"]
    monkeypatch.setattr(order_flow, "utcnow", lambda: opens)
    res = step(client, caf, o["id"])
    assert res.status_code == 200 and res.get_json()["status"] == "preparing"


# ---------------------------------------------------------------- 9-13: automatic cancellation
def test_unverified_order_is_cancelled_at_the_deadline_once(app, client, customer_headers, caf, admin_headers, sql):
    import background
    import settlement

    set_wallet(client, admin_headers, sql, "u_cus", 100)
    s0 = stock(sql)
    o = place(client, customer_headers)
    paid = place(client, customer_headers, item="m_rice_curry")
    assert verify(client, caf, paid["id"], receipt="R-6001", amount=paid["total"]).status_code == 200
    assert stock(sql) == s0 - 1
    fee = sql("SELECT delivery_fee FROM orders WHERE id=%s", (o["id"],))[0]["delivery_fee"]
    assert reserved(app) == 2 * fee  # each delivery's rider fee is held in the wallet, never charged
    row = sql("SELECT * FROM orders WHERE id=%s", (o["id"],))[0]
    with app.app_context():
        pay_by = settlement.verify_by(row)
        assert pay_by == settlement.scheduled_at(row) - timedelta(minutes=30)
        assert o["id"] not in background.cancel_unaccepted(pay_by - timedelta(minutes=1))
        gone = background.cancel_unaccepted(pay_by + timedelta(minutes=1))
        assert o["id"] in gone and paid["id"] not in gone  # verified: not cancelled for payment
        assert background.cancel_unaccepted(pay_by + timedelta(minutes=2)) == []  # a second pass does nothing
    out = client.get(f"/api/orders/{o['id']}", headers=customer_headers).get_json()
    assert out["status"] == "cancelled" and "verified at the cafeteria counter" in out["cancelReason"]
    assert out["counterPayment"]["status"] == "expired"
    assert sql("SELECT status FROM payments WHERE ref=%s", (o["paymentRef"],)) == [{"status": "cancelled"}]
    # Stock back exactly once, no refund (nothing was paid), no money moved, the fee hold released.
    # (Other demo orders may be cancelled by the same pass, so count this order's own movements.)
    assert sql("SELECT SUM(change_qty) n FROM inventory_movements WHERE order_id=%s", (o["id"],))[0]["n"] == 0
    assert sql("SELECT COUNT(*) n FROM inventory_movements WHERE order_id=%s AND reason='cancel'", (o["id"],))[0]["n"] == 1
    assert sql("SELECT COUNT(*) n FROM refunds WHERE order_id=%s", (o["id"],))[0]["n"] == 0
    assert sql("SELECT COUNT(*) n FROM journal_entries WHERE order_id=%s", (o["id"],))[0]["n"] == 0
    assert reserved(app) == fee  # only the verified order still holds its fee; no journal moved money above
    # Customer and cafeteria were told.
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND type='order_cancelled' "
               "AND title LIKE %s", (f"%{o['id']}%",))[0]["n"] == 1
    assert sql("""SELECT COUNT(*) n FROM notifications n JOIN users u ON u.id = n.user_id
                  WHERE u.vendor_id='v_cc' AND n.type='kitchen_order_cancelled' AND n.title LIKE %s""",
               (f"%{o['id']}%",))[0]["n"] == 1
    # Cancelled: never verified or prepared afterwards.
    assert verify(client, caf, o["id"], receipt="R-6002").status_code == 409
    assert step(client, caf, o["id"], "accepted").status_code == 409
    assert step(client, caf, o["id"], "preparing").status_code == 409
    assert_reconciled(client, admin_headers)


def test_customer_cancel_closes_the_counter_payment(client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = place(client, customer_headers)
    res = client.post(f"/api/orders/{o['id']}/cancel", json={"reason": "Plans changed"}, headers=customer_headers)
    assert res.status_code == 200 and res.get_json()["counterPayment"]["status"] == "cancelled"
    assert verify(client, caf, o["id"]).status_code == 409


# ---------------------------------------------------------------- 14, 15: other payments unaffected
def test_wallet_and_card_orders_need_no_counter_payment(client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 2000)
    for payment in ("wallet", "card"):
        res = client.post("/api/orders", json=body(payment=payment), headers=customer_headers)
        assert res.status_code == 201, res.get_json()
        o = res.get_json()["orders"][0]
        assert "counterPayment" not in o and o["paymentStatus"] == "paid", payment
        assert step(client, caf, o["id"]).get_json()["status"] == "accepted"
        assert step(client, caf, o["id"]).get_json()["status"] == "preparing"
    assert_reconciled(client, admin_headers)


def test_cash_pickup_is_unaffected(client, customer_headers, caf, sql, no_cutoff):
    res = client.post("/api/orders", json=body(fulfillment="pickup", payment="cash", destination=""),
                      headers=customer_headers)
    assert res.status_code == 201, res.get_json()
    o = res.get_json()["orders"][0]
    assert "counterPayment" not in o
    for want in ("accepted", "preparing", "ready", "delivered"):
        res = step(client, caf, o["id"])
        assert res.status_code == 200 and res.get_json()["status"] == want, res.get_json()
