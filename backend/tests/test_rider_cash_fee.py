"""Rider fee paid in cash, the wallet guarantee and unpaid-fee reports (owner's decisions, 11 Dec 2026).

J Eats takes nothing and pays nothing. The customer pays the rider in cash at the door:
student Rs. 20 / 30, academic Rs. 50 / 60, non-academic Rs. 10 / 30 (normal / rainy).
The wallet must hold that fee while the order is active and for 24 hours after delivery.
If the customer doesn't pay, the rider reports it and an admin can move the fee from the
customer's wallet to the rider's.
"""
from datetime import timedelta

import pytest

from test_finance import advance, assert_reconciled, bal, caf, deliver_by_rider, headers, place, rider  # noqa: F401


def body(item="m_kottu", **kw):
    return {"lines": [{"itemId": item, "quantity": 1}], "fulfillment": "delivery", "payment": "wallet",
            "destination": "Library", "slot": "12:30", "notes": "", **kw}


def tomorrow_cash(**kw):
    """A cash delivery order for tomorrow's 12:30 slot: the food is paid at the cafeteria counter, which
    must confirm it by 11:30 tomorrow (owner's revised architecture, 11 Dec 2026)."""
    from datetime import date
    return body(payment="cash", preOrder=True, scheduledFor=(date.today() + timedelta(days=2)).isoformat(), **kw)


def counter_paid(client, caf, h, sql, item="m_kottu"):
    """A cash delivery order whose food the cafeteria confirmed at its counter, due today."""
    res = client.post("/api/orders", json=tomorrow_cash(item=item), headers=h)
    assert res.status_code == 201, res.get_json()
    o = res.get_json()["orders"][0]
    res = client.post(f"/api/cafeteria/orders/{o['id']}/direct-payment",
                      json={"receipt": f"R-{o['id']}", "amount": o["total"]}, headers=caf)
    assert res.status_code == 200, res.get_json()
    # Due today at 00:00, so the kitchen may start it whatever the time of day.
    sql("UPDATE orders SET pre_order = 0, scheduled_for = NULL, slot = '00:00' WHERE id = %s", (o["id"],))
    return o


def set_wallet(client, admin_headers, sql, user, amount):
    """Give a test customer a balance through the ledger (a balanced journal), so reconcile stays clean."""
    current = bal(sql, user)
    if amount == current:
        return
    import finance
    from db import transaction
    with client.application.app_context(), transaction() as tx:
        with finance.journal(tx, f"test-adjust:{user}:{amount}", "test"):
            direction = "credit" if amount > current else "debit"
            finance.wallet(tx, user, direction, abs(amount - current), label="Test adjustment", kind="topup",
                           method="internal")
            finance.move(tx, "platform", finance.PLATFORM, "debit" if direction == "credit" else "credit",
                         abs(amount - current), kind="topup", method="internal", label="Test adjustment")


@pytest.mark.parametrize("who, sub, normal, rainy", [
    ("mira.demo@example.edu", "student", 20, 30),
    ("anika.staff@sjp.ac.lk", "academic", 50, 60),
])
def test_fee_by_category_and_weather(client, admin_headers, sql, who, sub, normal, rainy):
    h = headers(client, "customer", who, customerSubRole=sub)
    set_wallet(client, admin_headers, sql, "u_cus" if sub == "student" else "u_cus_ac", 5000)
    o = client.post("/api/orders", json=body(), headers=h).get_json()["orders"][0]
    assert o["deliveryFee"] == normal and o["riderFeeCash"] is True and o["total"] == 1100
    sql("UPDATE platform_settings SET weather_mode='rainy'")
    o = client.post("/api/orders", json=body(item="m_rice_curry"), headers=h).get_json()["orders"][0]
    assert o["deliveryFee"] == rainy
    assert client.get("/api/admin/settings", headers=h).get_json()["myRiderFee"] == rainy
    # The fee is a snapshot: switching back doesn't change orders already placed.
    sql("UPDATE platform_settings SET weather_mode='normal'")
    assert sql("SELECT delivery_fee FROM orders WHERE id=%s", (o["id"],))[0]["delivery_fee"] == rainy


def test_non_academic_fee_and_the_fee_ceiling():
    import rider_fee
    assert rider_fee.fee_for({"customer_sub_role": "non-academic"}, {"weather_mode": "normal"}) == 10
    assert rider_fee.fee_for({"customer_sub_role": "non-academic"}, {"weather_mode": "rainy"}) == 30
    assert rider_fee.fee_for({"customer_sub_role": None}, {}) == 20  # no category recorded: student row
    assert max(r for pair in rider_fee.FEES.values() for r in pair) == 60  # starting rates
    assert rider_fee.MAX_FEE == 100  # the most an admin may set (migration 017)


def test_admin_switches_the_weather(client, admin_headers, customer_headers):
    s = client.get("/api/admin/settings", headers=admin_headers).get_json()
    assert s["weatherMode"] == "normal" and {r["category"] for r in s["riderFees"]} == {"student", "academic", "non-academic"}
    put = {k: s[k] for k in ("deliveryFee", "riderPayout", "cashCutoffHour", "orderingOpen", "maxActiveJobsPerRider")}
    assert client.put("/api/admin/settings", json={**put, "weatherMode": "stormy"}, headers=admin_headers).status_code == 400
    res = client.put("/api/admin/settings", json={**put, "weatherMode": "rainy"}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["weatherMode"] == "rainy"
    assert client.put("/api/admin/settings", json={**put, "weatherMode": "rainy"}, headers=customer_headers).status_code == 403


def test_pickup_has_no_rider_fee(client, customer_headers):
    o = client.post("/api/orders", json=body(fulfillment="pickup", destination=""), headers=customer_headers).get_json()["orders"][0]
    assert o["deliveryFee"] == 0 and o["riderFeeCash"] is False


def test_only_cafeteria_prepaid_delivery_needs_the_guarantee(client, customer_headers, admin_headers, sql):
    """Owner's decision D4 (11 Dec 2026): online- and wallet-paid deliveries need no fee in the wallet."""
    set_wallet(client, admin_headers, sql, "u_cus", 1100)  # exactly the food, nothing for the fee
    o = client.post("/api/orders", json=body(), headers=customer_headers)
    assert o.status_code == 201 and o.get_json()["orders"][0]["riderFeeCash"] is True
    w = client.get("/api/wallet", headers=customer_headers).get_json()
    assert w["balance"] == 0 and w["riderFeeHeld"] == 0
    res = client.post("/api/orders", json=tomorrow_cash(), headers=customer_headers)
    assert res.status_code == 402 and "keep Rs. 20 in your wallet for the rider's fee" in res.get_json()["error"]


def test_reserved_fee_cant_back_a_second_order_or_a_donation(client, customer_headers, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 40)
    assert client.post("/api/orders", json=tomorrow_cash(), headers=customer_headers).status_code == 201
    assert client.post("/api/orders", json=tomorrow_cash(item="m_rice_curry"), headers=customer_headers).status_code == 201
    w = client.get("/api/wallet", headers=customer_headers).get_json()
    assert w["balance"] == 40 and w["riderFeeHeld"] == 40 and w["available"] == 0
    res = client.post("/api/orders", json=tomorrow_cash(item="m_rolls"), headers=customer_headers)
    assert res.status_code == 402 and "Rs. 40 is already set aside" in res.get_json()["error"], res.get_json()
    stall = sql("SELECT id FROM stalls LIMIT 1")
    if stall:
        res = client.post(f"/api/stalls/{stall[0]['id']}/support", json={"amount": 50}, headers=customer_headers)
        assert res.status_code in (402, 409)


def test_cancelling_frees_the_guarantee(client, customer_headers, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = client.post("/api/orders", json=tomorrow_cash(), headers=customer_headers).get_json()["orders"][0]
    assert client.get("/api/wallet", headers=customer_headers).get_json()["riderFeeHeld"] == 20
    client.post(f"/api/orders/{o['id']}/cancel", json={}, headers=customer_headers)
    w = client.get("/api/wallet", headers=customer_headers).get_json()
    assert w["riderFeeHeld"] == 0 and w["balance"] == 100  # the fee was only set aside, never charged


def test_guarantee_lasts_24_hours_after_delivery(client, customer_headers, caf, rider, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = counter_paid(client, caf, customer_headers, sql)
    advance(client, caf, o["id"], 3)
    deliver_by_rider(client, rider, sql, o)
    assert client.get("/api/wallet", headers=customer_headers).get_json()["riderFeeHeld"] == 20
    sql("UPDATE orders SET rider_fee_hold_until = UTC_TIMESTAMP() - INTERVAL 1 MINUTE WHERE id=%s", (o["id"],))
    assert client.get("/api/wallet", headers=customer_headers).get_json()["riderFeeHeld"] == 0


def test_unpaid_fee_report_approved_moves_the_fee_wallet_to_wallet(client, customer_headers, caf, rider, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = counter_paid(client, caf, customer_headers, sql)
    advance(client, caf, o["id"], 3)
    jid = sql("SELECT id FROM courier_jobs WHERE order_id=%s", (o["id"],))[0]["id"]
    # Not before delivery.
    assert client.post(f"/api/courier/jobs/{jid}/fee-claim", json={}, headers=rider).status_code == 409
    deliver_by_rider(client, rider, sql, o)
    p0, c0 = bal(sql, "platform"), bal(sql, "u_cus")
    res = client.post(f"/api/courier/jobs/{jid}/fee-claim", json={"note": "Customer had no change"}, headers=rider)
    assert res.status_code == 201 and res.get_json()["feeClaim"] == "open"
    assert client.post(f"/api/courier/jobs/{jid}/fee-claim", json={}, headers=rider).status_code == 409  # once only
    # The fee stays guaranteed while the report is open, even after the 24 hours.
    sql("UPDATE orders SET rider_fee_hold_until = UTC_TIMESTAMP() - INTERVAL 1 MINUTE WHERE id=%s", (o["id"],))
    assert client.get("/api/wallet", headers=customer_headers).get_json()["riderFeeHeld"] == 20
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND type='rider_fee_claim'")[0]["n"] == 1

    [c] = client.get("/api/admin/rider-fee-claims?status=open", headers=admin_headers).get_json()
    assert c["orderId"] == o["id"] and c["amount"] == 20 and c["courierName"] == "Ari Perera"
    assert client.get("/api/admin/rider-fee-claims", headers=customer_headers).status_code == 403
    res = client.post(f"/api/admin/rider-fee-claims/{c['id']}/approve", json={}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "approved"
    assert bal(sql, "u_cus") == c0 - 20 and bal(sql, "u_cou") == 20 and bal(sql, "platform") == p0  # J Eats untouched
    assert client.post(f"/api/admin/rider-fee-claims/{c['id']}/approve", json={}, headers=admin_headers).status_code == 409
    [j] = sql("SELECT * FROM journal_entries WHERE idempotency_key=%s", (f"rider-fee-claim:{o['id']}",))
    assert j["created_by"] == "u_adm"
    assert client.get("/api/wallet", headers=customer_headers).get_json()["riderFeeHeld"] == 0
    assert_reconciled(client, admin_headers)


def test_unpaid_fee_report_rejected_moves_nothing(client, customer_headers, caf, rider, admin_headers, sql):
    o = client.post("/api/orders", json=body(), headers=customer_headers).get_json()["orders"][0]
    advance(client, caf, o["id"], 3)
    deliver_by_rider(client, rider, sql, o)
    jid = sql("SELECT id FROM courier_jobs WHERE order_id=%s", (o["id"],))[0]["id"]
    client.post(f"/api/courier/jobs/{jid}/fee-claim", json={}, headers=rider)
    [c] = client.get("/api/admin/rider-fee-claims", headers=admin_headers).get_json()
    assert client.post(f"/api/admin/rider-fee-claims/{c['id']}/reject", json={}, headers=admin_headers).status_code == 400
    c0 = bal(sql, "u_cus")
    res = client.post(f"/api/admin/rider-fee-claims/{c['id']}/reject", json={"note": "Customer showed a receipt"},
                      headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "rejected"
    assert bal(sql, "u_cus") == c0 and bal(sql, "u_cou") == 0
    assert client.get("/api/wallet", headers=customer_headers).get_json()["riderFeeHeld"] == 0


def test_report_window_is_24_hours(client, customer_headers, caf, rider, sql):
    o = client.post("/api/orders", json=body(), headers=customer_headers).get_json()["orders"][0]
    advance(client, caf, o["id"], 3)
    deliver_by_rider(client, rider, sql, o)
    sql("UPDATE courier_jobs SET completed_at = UTC_TIMESTAMP() - INTERVAL 25 HOUR WHERE order_id=%s", (o["id"],))
    jid = sql("SELECT id FROM courier_jobs WHERE order_id=%s", (o["id"],))[0]["id"]
    res = client.post(f"/api/courier/jobs/{jid}/fee-claim", json={}, headers=rider)
    assert res.status_code == 409 and "24 hours" in res.get_json()["error"]


def test_cash_food_delivery_leaves_j_eats_at_zero(client, customer_headers, caf, rider, admin_headers, sql, monkeypatch, app):
    import routes.orders as orders
    from common import local_now
    with app.app_context():
        now = local_now()
    monkeypatch.setattr(orders, "local_now", lambda: now.replace(hour=10))
    p0, v0 = bal(sql, "platform"), bal(sql, "vendor:v_cc")
    o = client.post("/api/orders", json=tomorrow_cash(), headers=customer_headers).get_json()["orders"][0]
    res = client.post(f"/api/cafeteria/orders/{o['id']}/direct-payment", json={"receipt": "R-1001", "amount": 1100},
                      headers=caf)
    assert res.status_code == 200, res.get_json()
    sql("UPDATE orders SET pre_order = 0, scheduled_for = NULL, slot = '00:00' WHERE id = %s", (o["id"],))  # due now
    advance(client, caf, o["id"], 3)
    deliver_by_rider(client, rider, sql, o)
    # The food was paid at the counter and the rider took only the fee: J Eats and the cafeteria end level.
    assert bal(sql, "platform") == p0 and bal(sql, "vendor:v_cc") == v0 and bal(sql, "u_cou") == 0
    assert_reconciled(client, admin_headers)


def test_one_fee_per_cafeteria(client, customer_headers):
    two_items = body()
    two_items["lines"] = [{"itemId": "m_kottu", "quantity": 1}, {"itemId": "m_rice_curry", "quantity": 1}]
    res = client.post("/api/orders", json=two_items, headers=customer_headers).get_json()
    assert len(res["orders"]) == 1 and res["orders"][0]["deliveryFee"] == 20 and res["riderFeeCash"] == 20
