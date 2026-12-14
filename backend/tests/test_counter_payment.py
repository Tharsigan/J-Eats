"""Cash delivery paid at the cafeteria counter (owner's revised architecture, 11 Dec 2026).

The rider never carries food money. A cash delivery order is paid in full at the cafeteria
counter; staff record it (receipt, amount, who, when) at least 30 minutes
(config.DIRECT_PAY_LEAD_MINUTES) before the delivery slot, or the order is cancelled. The rider collects only the delivery fee. Refunds name their
source, and a counter-paid refund is the cafeteria's to hand back in cash.
"""
from datetime import timedelta

from test_finance import advance, assert_reconciled, bal, caf, deliver_by_rider, headers, rider  # noqa: F401
from test_rider_cash_fee import body, set_wallet, tomorrow_cash


def place(client, h, **kw):
    res = client.post("/api/orders", json=tomorrow_cash(**kw), headers=h)
    assert res.status_code == 201, res.get_json()
    return res.get_json()


def verify(client, caf, oid, receipt="R-2001", amount=1100):
    return client.post(f"/api/cafeteria/orders/{oid}/direct-payment", json={"receipt": receipt, "amount": amount},
                       headers=caf)


def due_today(sql, oid):
    """Move a verified pre-order to today, its slot already open, so the kitchen can work on it now."""
    sql("UPDATE orders SET pre_order = 0, scheduled_for = NULL, slot = '00:00' WHERE id = %s", (oid,))


def test_cash_delivery_needs_a_slot_an_hour_away_and_one_cafeteria(client, customer_headers, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    res = client.post("/api/orders", json=body(payment="cash", slot=None), headers=customer_headers)
    assert res.status_code == 400 and "at least 60 minutes away" in res.get_json()["error"]
    two = tomorrow_cash()
    two["lines"] = [{"itemId": "m_kottu", "quantity": 1}, {"itemId": "m_rolls", "quantity": 1}]  # v_cc and v_fc
    res = client.post("/api/orders", json=two, headers=customer_headers)
    assert res.status_code == 400 and "one canteen" in res.get_json()["error"]


def test_order_waits_for_the_counter_payment(client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    out = place(client, customer_headers)
    o = out["orders"][0]
    assert out["payAtCafeteriaBy"] and o["paymentStatus"] == "pending"
    assert o["counterPayment"]["status"] == "awaiting" and o["counterPayment"]["amount"] == 1100
    assert sql("SELECT provider, status, vendor_id, amount FROM payments WHERE ref=%s", (o["paymentRef"],)) == [
        {"provider": "cafeteria", "status": "pending", "vendor_id": "v_cc", "amount": 1100}]
    assert sql("SELECT COUNT(*) n FROM journal_entries WHERE order_id=%s", (o["id"],))[0]["n"] == 0
    # The kitchen can't start it, and it shows on the cafeteria's list of payments to take.
    res = client.post(f"/api/cafeteria/orders/{o['id']}/status", json={}, headers=caf)
    assert res.status_code == 409 and "Confirm the payment" in res.get_json()["error"]
    waiting = client.get("/api/cafeteria/direct-payments", headers=caf).get_json()
    assert [w["id"] for w in waiting] == [o["id"]]


def test_only_the_own_cafeteria_verifies_once_for_the_full_amount(client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = place(client, customer_headers)["orders"][0]
    other = headers(client, "cafeteria", "burgerlab@sjp.ac.lk")
    assert verify(client, other, o["id"]).status_code == 404
    assert client.post(f"/api/cafeteria/orders/{o['id']}/direct-payment", json={"receipt": "R-1", "amount": 1100},
                       headers=customer_headers).status_code == 403
    assert verify(client, caf, o["id"], receipt="R").status_code == 400
    res = verify(client, caf, o["id"], amount=1000)
    assert res.status_code == 400 and "Enter exactly" in res.get_json()["error"]
    # Exact amount only (revision 4, A1): more than the bill is refused too, and nothing is written.
    for wrong in (1100.01, 1099.99, 5000):
        res = verify(client, caf, o["id"], amount=wrong)
        assert res.status_code == 400 and "Enter exactly" in res.get_json()["error"], wrong
    assert sql("SELECT status FROM payments WHERE ref=%s", (o["paymentRef"],)) == [{"status": "pending"}]
    assert not sql("SELECT 1 FROM journal_entries WHERE order_id=%s", (o["id"],))
    res = verify(client, caf, o["id"])
    assert res.status_code == 200
    body_ = res.get_json()
    assert body_["paymentStatus"] == "paid" and body_["counterPayment"]["status"] == "verified"
    assert body_["counterPayment"]["receipt"] == "R-2001"
    pay = sql("SELECT status, amount, receipt_ref, verified_by, verified_at FROM payments WHERE ref=%s", (o["paymentRef"],))[0]
    assert pay["status"] == "paid" and pay["receipt_ref"] == "R-2001" and pay["verified_by"] and pay["verified_at"]
    assert pay["amount"] == 1100  # the payment row, the journal and the order agree
    assert verify(client, caf, o["id"]).status_code == 409  # never twice
    keys = [r["idempotency_key"] for r in sql("SELECT idempotency_key FROM journal_entries WHERE order_id=%s", (o["id"],))]
    assert keys == [f"direct-pay:{o['id']}"]
    # The same receipt can't be used for another order.
    o2 = place(client, customer_headers, item="m_rice_curry")["orders"][0]
    res = verify(client, caf, o2["id"], amount=o2["total"])
    assert res.status_code == 409 and "already used" in res.get_json()["error"]
    assert_reconciled(client, admin_headers)


def test_rider_collects_only_the_fee_and_sees_the_food_is_paid(client, customer_headers, caf, rider, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    p0, v0 = bal(sql, "platform"), bal(sql, "vendor:v_cc")
    o = place(client, customer_headers)["orders"][0]
    assert verify(client, caf, o["id"]).status_code == 200
    due_today(sql, o["id"])
    advance(client, caf, o["id"], 3)
    jobs = client.get("/api/courier/jobs", headers=rider).get_json()
    job = next(j for j in jobs if j["orderId"] == o["id"])
    assert job["foodPaid"] is True and job["foodAmount"] == 1100 and job["cashFee"] is True
    deliver_by_rider(client, rider, sql, o)
    # No second cash sale at delivery: the counter payment was booked when it was verified.
    kinds = [r["kind"] for r in sql("SELECT kind FROM financial_transactions WHERE order_id=%s AND kind='cash_sale'",
                                     (o["id"],))]
    assert kinds == ["cash_sale", "cash_sale"]
    assert bal(sql, "platform") == p0 and bal(sql, "vendor:v_cc") == v0 and bal(sql, "u_cou") == 0
    assert bal(sql, "u_cus") == 100  # the wallet only guaranteed the fee
    assert_reconciled(client, admin_headers)


def test_staff_reject_cancels_and_nothing_is_charged(client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = place(client, customer_headers)["orders"][0]
    res = client.post(f"/api/cafeteria/orders/{o['id']}/direct-payment/reject", json={"reason": "Customer never came"},
                      headers=caf)
    assert res.status_code == 200 and res.get_json()["status"] == "cancelled"
    assert res.get_json()["counterPayment"]["status"] == "rejected"
    assert sql("SELECT status FROM payments WHERE ref=%s", (o["paymentRef"],)) == [{"status": "failed"}]
    assert sql("SELECT COUNT(*) n FROM refunds WHERE order_id=%s", (o["id"],))[0]["n"] == 0
    assert verify(client, caf, o["id"]).status_code == 409
    assert_reconciled(client, admin_headers)


def test_unverified_order_is_cancelled_30_minutes_before_the_slot(app, client, customer_headers, caf, admin_headers, sql):
    import background
    import settlement

    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = place(client, customer_headers)["orders"][0]
    o2 = place(client, customer_headers, item="m_rice_curry")["orders"][0]
    assert verify(client, caf, o2["id"], receipt="R-3001", amount=o2["total"]).status_code == 200
    row = sql("SELECT * FROM orders WHERE id=%s", (o["id"],))[0]
    with app.app_context():
        pay_by = settlement.verify_by(row)
        assert o["id"] not in background.cancel_unaccepted(pay_by - timedelta(minutes=1))
        gone = background.cancel_unaccepted(pay_by + timedelta(minutes=1))
        assert o["id"] in gone and o2["id"] not in gone  # the paid one waits for the kitchen
    assert sql("SELECT status FROM orders WHERE id=%s", (o["id"],)) == [{"status": "cancelled"}]
    # Too late for staff to confirm it now.
    o3 = place(client, customer_headers, item="m_rice_curry")["orders"][0]
    sql("UPDATE orders SET slot = %s, pre_order = 0, scheduled_for = NULL WHERE id = %s", ("00:00", o3["id"]))
    res = verify(client, caf, o3["id"], receipt="R-3002", amount=o3["total"])
    assert res.status_code == 409 and "Too late" in res.get_json()["error"]


def test_customer_cancel_after_acceptance_gets_the_whole_cash_refund_from_the_cafeteria(
        client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = place(client, customer_headers)["orders"][0]
    assert verify(client, caf, o["id"]).status_code == 200
    due_today(sql, o["id"])
    advance(client, caf, o["id"], 1)  # accepted
    res = client.post(f"/api/orders/{o['id']}/cancel", json={"reason": "Plans changed"}, headers=customer_headers)
    assert res.status_code == 200
    out = res.get_json()
    # 100% of the food (Rs. 1,100); the rider fee is never part of it (the 50% rule is gone, 13 Dec 2026).
    assert out["settlement"]["cafeteriaKept"] == 0 and out["settlement"]["customerRefund"] == 1100
    assert out["paymentStatus"] == "refund_pending"
    [refund] = out["refunds"]
    assert refund["source"] == "cafeteria_direct" and refund["destination"] == "cash" and refund["status"] == "pending"
    assert bal(sql, "u_cus") == 100  # never refunded into the wallet or as a card refund
    # Admins send card refunds only.
    res = client.post(f"/api/admin/refunds/{refund['id']}/sent", json={"reference": "PH-1"}, headers=admin_headers)
    assert res.status_code == 409
    assert_reconciled(client, admin_headers)
    res = client.post(f"/api/cafeteria/refunds/{refund['id']}/returned", json={"note": "Handed back"}, headers=caf)
    assert res.status_code == 200 and res.get_json()["paymentStatus"] == "refunded"
    assert res.get_json()["refunds"][0]["status"] == "completed"
    assert client.post(f"/api/cafeteria/refunds/{refund['id']}/returned", json={}, headers=caf).status_code == 409
    keys = {r["idempotency_key"] for r in sql("SELECT idempotency_key FROM journal_entries WHERE order_id=%s", (o["id"],))}
    # No cancel journal: the whole refund is cash the cafeteria hands back (its own journal), nothing is kept.
    assert keys == {f"direct-pay:{o['id']}", f"direct-refund:{refund['id']}"}
    assert_reconciled(client, admin_headers)


def test_cod_works_with_an_empty_wallet_while_top_ups_are_unavailable(app, client, customer_headers, admin_headers, sql,
                                                                    monkeypatch):
    """Decision D1 (COD off while wallet top-ups were unavailable) is gone with the wallet guarantee."""
    set_wallet(client, admin_headers, sql, "u_cus", 0)
    monkeypatch.setitem(app.config, "PAYMENT_GATEWAY", "unavailable")
    res = client.post("/api/orders", json=tomorrow_cash(), headers=customer_headers)
    assert res.status_code == 201, res.get_json()
    assert bal(sql, "u_cus") == 0
