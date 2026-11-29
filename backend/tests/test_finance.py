"""Phase 3: the money ledger, cafeteria earnings, settlements, payouts, promo codes and the gateway."""
import hashlib

import pytest

from conftest import login


def headers(client, role, ident, **extra):
    res = login(client, role, ident, **extra)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


@pytest.fixture()
def caf(client):
    return headers(client, "cafeteria", "canteen@sjp.ac.lk")


@pytest.fixture()
def rider(client):
    return headers(client, "courier", "ari@sjp.ac.lk")


@pytest.fixture()
def no_cutoff(app, monkeypatch):
    import routes.orders as orders
    from common import local_now

    with app.app_context():
        now = local_now()
    monkeypatch.setattr(orders, "local_now", lambda: now.replace(hour=10))


def place(client, h, item="m_kottu", qty=1, **kw):
    body = {"lines": [{"itemId": item, "quantity": qty}], "fulfillment": "pickup", "payment": "wallet",
            "destination": "", "slot": "12:30", "notes": "", **kw}
    res = client.post("/api/orders", json=body, headers=h)
    assert res.status_code == 201, res.get_json()
    return res.get_json()


def advance(client, caf, oid, times):
    for _ in range(times):
        res = client.post(f"/api/cafeteria/orders/{oid}/status", json={}, headers=caf)
        assert res.status_code == 200, res.get_json()
    return res.get_json()


def deliver_by_rider(client, rider, sql, order):
    jid = sql("SELECT id FROM courier_jobs WHERE order_id=%s", (order["id"],))[0]["id"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider).status_code == 200
    code = sql("SELECT handover_code FROM orders WHERE id=%s", (order["id"],))[0]["handover_code"]
    res = client.post(f"/api/courier/jobs/{jid}/complete", json={"code": code}, headers=rider)
    assert res.status_code == 200, res.get_json()


def bal(sql, account):
    if account == "platform" or account.startswith("vendor:"):
        return float(sql("SELECT balance FROM finance_accounts WHERE id=%s", (account,))[0]["balance"])
    return float(sql("SELECT balance FROM wallets WHERE user_id=%s", (account,))[0]["balance"])


def rows(sql, order_id):
    return sorted(
        (r["account_type"], r["kind"], r["direction"], float(r["amount"]))
        for r in sql("SELECT * FROM financial_transactions WHERE order_id=%s", (order_id,))
    )


def assert_reconciled(client, admin_headers):
    res = client.get("/api/admin/finance/reconcile", headers=admin_headers).get_json()
    assert res["ok"], res["problems"]
    return res


# ------------------------------------------------------------ migration
def test_migration_opens_every_balance_and_keeps_the_old_ledger(client, admin_headers, sql):
    opening = {r["account_id"]: float(r["amount"]) for r in
               sql("SELECT account_id, amount FROM financial_transactions WHERE kind='opening'")}
    assert opening == {"u_cus": 2500, "u_cus_ac": 1500, "u_cus_na": 1500, "st1": 42000, "st2": 18500}
    assert sorted(r["legacy_id"] for r in sql("SELECT legacy_id FROM financial_transactions WHERE kind='legacy'")) == [
        "l1", "l2", "l3", "l4"]
    assert {r["id"] for r in sql("SELECT id FROM finance_accounts")} == {
        "platform", "vendor:v_cc", "vendor:v_fc", "vendor:v_bl", "vendor:v_ss", "vendor:v_gb"}
    assert sql("SELECT code FROM promo_codes ORDER BY code") == [{"code": "CAMPUSCREW"}, {"code": "FIRSTBITE"}]
    assert float(sql("SELECT commission_rate FROM vendors WHERE id='v_cc'")[0]["commission_rate"]) == 10
    res = assert_reconciled(client, admin_headers)
    assert res["checked"] >= 5 + 6 + 2


# --------------------------------------------------------- order money
def test_wallet_pickup_order_credits_the_cafeteria_less_commission(client, customer_headers, caf, admin_headers, sql):
    o = place(client, customer_headers)["orders"][0]
    assert bal(sql, "platform") == 1100  # J Eats holds the money until delivery
    assert rows(sql, o["id"]) == [("platform", "sale", "credit", 1100.0)]
    assert sql("SELECT commission_rate FROM orders WHERE id=%s", (o["id"],))[0]["commission_rate"] == 10
    assert advance(client, caf, o["id"], 4)["status"] == "delivered"
    assert bal(sql, "vendor:v_cc") == 990 and bal(sql, "platform") == 110
    assert rows(sql, o["id"]) == [
        ("platform", "platform_fee", "credit", 110.0), ("platform", "sale", "credit", 1100.0),
        ("platform", "vendor_earning", "debit", 1100.0), ("vendor", "platform_fee", "debit", 110.0),
        ("vendor", "vendor_earning", "credit", 1100.0)]
    assert sql("SELECT settled_at IS NOT NULL AS s FROM orders WHERE id=%s", (o["id"],)) == [{"s": 1}]
    # The wallet payment row links the customer and the running balance.
    [pay] = sql("SELECT * FROM financial_transactions WHERE account_type='wallet' AND kind='payment'")
    assert pay["account_id"] == "u_cus" and float(pay["balance_after"]) == 1400 and pay["direction"] == "debit"
    assert_reconciled(client, admin_headers)


def test_delivery_order_pays_rider_from_the_platform(client, customer_headers, caf, rider, admin_headers, sql):
    o = place(client, customer_headers, fulfillment="delivery", destination="Library")["orders"][0]
    assert o["total"] == 1200
    advance(client, caf, o["id"], 3)
    deliver_by_rider(client, rider, sql, o)
    assert bal(sql, "u_cou") == 150 and bal(sql, "vendor:v_cc") == 990
    assert bal(sql, "platform") == 1200 - 1100 + 110 - 150  # commission + delivery fee - rider payout
    [earn] = sql("SELECT * FROM financial_transactions WHERE account_type='wallet' AND kind='rider_earning'")
    assert earn["ledger_type"] == "payout" and earn["party"] == "Ari Perera" and earn["order_id"] == o["id"]
    summary = client.get("/api/admin/finance/summary?range=today", headers=admin_headers).get_json()
    assert summary["sales"] == {"online": 1200, "cash": 0, "total": 1200, "deliveredOrders": 1}
    assert summary["commission"] == 110 and summary["riderEarnings"] == 150 and summary["deliveryFees"] == 100
    assert summary["platformRevenue"] == 60 and summary["balances"]["owedToCafeterias"] == 990
    assert summary["reconciliation"]["ok"] is True
    assert_reconciled(client, admin_headers)


def test_cash_order_reaches_the_ledger_on_delivery(client, customer_headers, caf, admin_headers, sql, no_cutoff):
    o = place(client, customer_headers, payment="cash")["orders"][0]
    assert rows(sql, o["id"]) == []  # nothing paid yet
    advance(client, caf, o["id"], 4)
    # The cafeteria kept Rs. 1,100 cash, so it owes J Eats the commission.
    assert bal(sql, "vendor:v_cc") == -110 and bal(sql, "platform") == 110
    ledger = client.get("/api/admin/ledger?type=sale", headers=admin_headers).get_json()
    assert ledger[0]["ref"] == o["id"] and ledger[0]["amount"] == 1100 and ledger[0]["party"] == "Mira Sen"
    assert set(ledger[0]) == {"id", "ref", "party", "amount", "type", "at", "createdAt"}
    summary = client.get("/api/admin/finance/summary?range=today", headers=admin_headers).get_json()
    assert summary["sales"]["cash"] == 1100 and summary["balances"]["owedByCafeterias"] == 110
    assert_reconciled(client, admin_headers)


def test_cancel_refunds_through_the_ledger(client, customer_headers, admin_headers, sql):
    o = place(client, customer_headers)["orders"][0]
    assert client.post(f"/api/orders/{o['id']}/cancel", json={"reason": "Changed my mind"},
                       headers=customer_headers).status_code == 200
    assert bal(sql, "u_cus") == 2500 and bal(sql, "platform") == 0
    assert rows(sql, o["id"]) == [("platform", "refund", "debit", 1100.0), ("platform", "sale", "credit", 1100.0),
                                  ("wallet", "refund", "credit", 1100.0)]
    assert_reconciled(client, admin_headers)


def test_simulated_card_payment_is_recorded(client, customer_headers, caf, admin_headers, sql):
    body = place(client, customer_headers, payment="card")
    o = body["orders"][0]
    assert "checkout" not in body and o["paymentStatus"] == "paid"
    [pay] = sql("SELECT * FROM payments WHERE ref=%s", (body["paymentRef"],))
    assert pay["provider"] == "simulated" and pay["status"] == "paid" and float(pay["amount"]) == 1100
    [sale] = sql("SELECT * FROM financial_transactions WHERE order_id=%s", (o["id"],))
    assert sale["external"] == 1 and sale["method"] == "card"
    assert client.get(f"/api/payments/{body['paymentRef']}", headers=customer_headers).get_json()["status"] == "paid"
    assert client.get(f"/api/payments/{body['paymentRef']}", headers=caf).status_code == 404
    client.post(f"/api/cafeteria/orders/{o['id']}/reject", json={"reason": "Out of gas"}, headers=caf)
    assert sql("SELECT status, refunded_amount FROM payments WHERE id=%s", (pay["id"],))[0]["status"] == "refunded"
    assert_reconciled(client, admin_headers)


def test_top_up_and_donation_are_ledgered(client, customer_headers, admin_headers, sql):
    top = client.post("/api/wallet/topup", json={"amount": 500}, headers=customer_headers).get_json()
    [row] = sql("SELECT * FROM financial_transactions WHERE ref=%s", (top["ref"],))
    assert row["external"] == 1 and float(row["balance_after"]) == 3000 and row["ledger_type"] == "topup"
    assert sql("SELECT status, provider FROM payments WHERE ref=%s", (top["ref"],)) == [
        {"status": "paid", "provider": "simulated"}]
    client.post("/api/stalls/st1/support", json={"amount": 200}, headers=customer_headers)
    stall = sql("SELECT * FROM financial_transactions WHERE account_type='stall' AND kind='donation'")[0]
    assert float(stall["balance_after"]) == 42200 and stall["user_id"] == "u_cus" and stall["ledger_type"] == "donation"
    assert_reconciled(client, admin_headers)


def test_reconcile_catches_a_balance_changed_outside_the_ledger(client, admin_headers, sql):
    sql("UPDATE wallets SET balance = balance + 5 WHERE user_id='u_cus'")
    res = client.get("/api/admin/finance/reconcile", headers=admin_headers).get_json()
    assert res["ok"] is False
    assert res["problems"] == [{"account": "wallet:u_cus", "name": "Mira Sen", "check": "balance_vs_ledger",
                                "balance": 2505.0, "ledger": 2500.0, "difference": 5.0}]
    summary = client.get("/api/admin/finance/summary", headers=admin_headers).get_json()
    assert summary["reconciliation"] == {"ok": False, "checked": res["checked"], "problems": 1}


def test_transactions_list_filters_and_pages(client, customer_headers, admin_headers):
    place(client, customer_headers)
    page = client.get("/api/admin/finance/transactions?accountType=wallet&accountId=u_cus&limit=1",
                      headers=admin_headers).get_json()
    assert [t["kind"] for t in page["transactions"]] == ["payment"] and page["nextBefore"]
    more = client.get(f"/api/admin/finance/transactions?accountType=wallet&accountId=u_cus&before={page['nextBefore']}",
                      headers=admin_headers).get_json()
    assert [t["kind"] for t in more["transactions"]] == ["opening"] and more["nextBefore"] is None


# ------------------------------------------------- commission, settlements
def test_commission_change_applies_to_new_orders_only(client, customer_headers, caf, admin_headers, sql):
    first = place(client, customer_headers)["orders"][0]
    res = client.patch("/api/admin/vendors/v_cc/commission", json={"rate": 20}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["commissionRate"] == 20
    assert client.patch("/api/admin/vendors/v_cc/commission", json={"rate": 80}, headers=admin_headers).status_code == 400
    second = place(client, customer_headers, item="m_rice_curry")["orders"][0]
    advance(client, caf, first["id"], 4)
    advance(client, caf, second["id"], 4)
    assert bal(sql, "vendor:v_cc") == (1100 - 110) + (850 - 170)


def test_settle_a_cafeteria(client, customer_headers, caf, admin_headers, sql):
    assert client.post("/api/admin/vendors/v_cc/settlements", json={}, headers=admin_headers).status_code == 409
    o = place(client, customer_headers)["orders"][0]
    advance(client, caf, o["id"], 4)
    assert client.post("/api/admin/vendors/v_cc/settlements", json={"amount": 5000},
                       headers=admin_headers).status_code == 400
    res = client.post("/api/admin/vendors/v_cc/settlements", json={"amount": 500, "reference": "BOC-7781"},
                      headers=admin_headers)
    assert res.status_code == 201 and res.get_json()["amount"] == 500
    assert bal(sql, "vendor:v_cc") == 490
    res = client.post("/api/admin/vendors/v_cc/settlements", json={"reference": "BOC-7782"}, headers=admin_headers)
    assert res.get_json()["amount"] == 490 and bal(sql, "vendor:v_cc") == 0
    mine = client.get("/api/cafeteria/finance", headers=caf).get_json()
    assert mine["balance"] == 0 and mine["earned"] == 1100 and mine["commission"] == 110 and mine["settled"] == 990
    assert [s["reference"] for s in mine["settlements"]] == ["BOC-7782", "BOC-7781"]
    assert mine["transactions"][0]["kind"] == "settlement"
    payouts = client.get("/api/admin/ledger?type=payout", headers=admin_headers).get_json()
    assert {p["party"] for p in payouts[:2]} == {"Central Canteen"}
    listed = client.get("/api/admin/vendors/finance", headers=admin_headers).get_json()
    assert next(v for v in listed if v["vendorId"] == "v_cc")["deliveredOrders"] == 1
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_caf' AND title='Payment sent'")[0]["n"] == 2
    assert_reconciled(client, admin_headers)


# ----------------------------------------------------------- payouts
def test_rider_payout_needs_admin_approval(client, customer_headers, caf, rider, admin_headers, sql):
    o = place(client, customer_headers, fulfillment="delivery", destination="Library")["orders"][0]
    advance(client, caf, o["id"], 3)
    deliver_by_rider(client, rider, sql, o)
    assert client.post("/api/courier/withdraw", json={"amount": 500}, headers=rider).status_code == 400
    req = client.post("/api/courier/withdraw", json={"amount": 100}, headers=rider).get_json()
    assert req["status"] == "pending" and req["amount"] == 100
    [listed] = client.get("/api/admin/payouts?status=pending", headers=admin_headers).get_json()
    assert listed["courierName"] == "Ari Perera" and listed["walletBalance"] == 150
    assert client.post(f"/api/admin/payouts/{req['id']}/reject", json={}, headers=admin_headers).status_code == 400
    rej = client.post(f"/api/admin/payouts/{req['id']}/reject", json={"reason": "Bank details missing"},
                      headers=admin_headers).get_json()
    assert rej["status"] == "rejected" and bal(sql, "u_cou") == 150

    req = client.post("/api/courier/withdraw", headers=rider).get_json()  # the whole balance
    assert req["amount"] == 150
    ok = client.post(f"/api/admin/payouts/{req['id']}/approve", json={"reference": "SAMPATH-1"}, headers=admin_headers)
    assert ok.status_code == 200 and ok.get_json()["bankReference"] == "SAMPATH-1"
    assert bal(sql, "u_cou") == 0
    assert client.post(f"/api/admin/payouts/{req['id']}/approve", json={}, headers=admin_headers).status_code == 409
    [w] = sql("SELECT * FROM financial_transactions WHERE kind='withdrawal'")
    assert w["external"] == 1 and w["method"] == "bank" and w["ledger_type"] == "payout" and w["created_by"] == "u_adm"
    assert [p["status"] for p in client.get("/api/courier/payouts", headers=rider).get_json()] == ["approved", "rejected"]
    assert client.get("/api/courier/stats", headers=rider).get_json()["pendingPayout"] == 0
    assert_reconciled(client, admin_headers)


def test_approval_refused_when_the_wallet_no_longer_covers_it(client, rider, admin_headers, sql):
    sql("INSERT INTO payout_requests (id, courier_id, amount, status) VALUES ('po_x', 'u_cou', 50, 'pending')")
    assert client.post("/api/admin/payouts/po_x/approve", json={}, headers=admin_headers).status_code == 409
    assert sql("SELECT status FROM payout_requests WHERE id='po_x'") == [{"status": "pending"}]


# ------------------------------------------------------------- promos
def test_promo_codes_come_from_the_database(client, admin_headers, sql):
    anika = headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    check = lambda code, sub=1000, fees=0: client.post(  # noqa: E731
        "/api/promos/check", json={"code": code, "subtotal": sub, "deliveryFees": fees}, headers=anika)
    first = check("firstbite", 2000).get_json()
    assert first == {"discount": 350, "code": "FIRSTBITE", "description": "20% off your first order, up to Rs. 350"}

    res = client.post("/api/admin/promos", json={"code": "exam50", "description": "Rs. 50 off during exams",
                                                 "kind": "fixed", "value": 50, "perUserLimit": 1}, headers=admin_headers)
    assert res.status_code == 201 and res.get_json()["code"] == "EXAM50"
    assert client.post("/api/admin/promos", json={"code": "EXAM50", "description": "x", "kind": "fixed", "value": 5},
                       headers=admin_headers).status_code == 409
    assert client.post("/api/admin/promos", json={"code": "BAD", "description": "x", "kind": "percent", "value": 150},
                       headers=admin_headers).status_code == 400
    assert check("EXAM50").get_json()["discount"] == 50

    body = place(client, anika, item="m_rice_curry", promoCode="EXAM50")
    assert body["total"] == 800 and body["orders"][0]["promoCode"] == "EXAM50"
    assert check("EXAM50").get_json()["error"] == "You have already used EXAM50."
    assert [p["uses"] for p in client.get("/api/admin/promos", headers=admin_headers).get_json() if p["code"] == "EXAM50"] == [1]

    assert client.patch("/api/admin/promos/exam50", json={"active": False, "perUserLimit": None},
                        headers=admin_headers).get_json()["active"] is False
    assert check("EXAM50").get_json()["error"] == "Promo code “EXAM50” is not valid."
    client.patch("/api/admin/promos/EXAM50", json={"active": True, "endsAt": "2020-01-01T00:00:00Z",
                                                   "startsAt": "2019-01-01T00:00:00Z"}, headers=admin_headers)
    assert check("EXAM50").status_code == 400  # expired
    client.patch("/api/admin/promos/EXAM50", json={"endsAt": None, "maxUses": 1}, headers=admin_headers)
    assert check("EXAM50").get_json()["error"] == "EXAM50 has been fully used."
    # The platform pays for the discount: the cafeteria is credited the full food subtotal.
    caf = headers(client, "cafeteria", "canteen@sjp.ac.lk")
    advance(client, caf, body["orders"][0]["id"], 4)
    assert bal(sql, "vendor:v_cc") == 850 - 85
    assert_reconciled(client, admin_headers)


# ------------------------------------------------------ PayHere gateway
MERCHANT, SECRET = "1211149", "test-merchant-secret"


@pytest.fixture()
def payhere(app):
    app.config.update(PAYMENT_GATEWAY="payhere", PAYHERE_MERCHANT_ID=MERCHANT, PAYHERE_MERCHANT_SECRET=SECRET,
                      PAYHERE_SANDBOX=True, API_PUBLIC_URL="https://api.example.test", FRONTEND_URL="https://app.example.test")


def md5u(text):
    return hashlib.md5(text.encode()).hexdigest().upper()


def notify(client, ref, amount, status="2", **override):
    amount = f"{amount:.2f}"
    form = {"merchant_id": MERCHANT, "order_id": ref, "payment_id": "320025071278", "payhere_amount": amount,
            "payhere_currency": "LKR", "status_code": status, "status_message": "Successfully completed",
            "md5sig": md5u(f"{MERCHANT}{ref}{amount}LKR{status}{md5u(SECRET)}"), **override}
    return client.post("/api/payments/payhere/notify", data=form)


def test_payhere_card_order_waits_for_the_gateway(client, payhere, customer_headers, caf, admin_headers, sql):
    body = place(client, customer_headers, payment="card")
    o, ref = body["orders"][0], body["paymentRef"]
    assert o["paymentStatus"] == "pending"
    co = body["checkout"]
    assert co["url"] == "https://sandbox.payhere.lk/pay/checkout" and co["method"] == "POST"
    f = co["fields"]
    assert f["order_id"] == ref and f["amount"] == "1100.00" and f["currency"] == "LKR" and f["merchant_id"] == MERCHANT
    assert f["hash"] == md5u(f"{MERCHANT}{ref}1100.00LKR{md5u(SECRET)}")
    assert f["notify_url"] == "https://api.example.test/api/payments/payhere/notify"
    assert f["return_url"] == f"https://app.example.test/customer/track?id={o['id']}"
    assert SECRET not in str(body)
    assert rows(sql, o["id"]) == []
    # The kitchen is not told yet and can't accept an unpaid card order.
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title=%s", (f"New order {o['id']}",))[0]["n"] == 0
    res = client.post(f"/api/cafeteria/orders/{o['id']}/status", json={}, headers=caf)
    assert res.status_code == 409 and "card payment" in res.get_json()["error"]

    assert notify(client, ref, 1100, md5sig="0" * 32).status_code == 400
    assert notify(client, ref, 999).status_code == 400  # a forged amount fails the signature too
    assert notify(client, ref, 1100).status_code == 200
    assert sql("SELECT payment_status FROM orders WHERE id=%s", (o["id"],)) == [{"payment_status": "paid"}]
    assert sql("SELECT status, provider_payment_id FROM payments WHERE ref=%s", (ref,)) == [
        {"status": "paid", "provider_payment_id": "320025071278"}]
    assert notify(client, ref, 1100).status_code == 200  # PayHere retries: nothing happens twice
    assert rows(sql, o["id"]) == [("platform", "sale", "credit", 1100.0)]
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title=%s", (f"New order {o['id']}",))[0]["n"] == 1
    assert advance(client, caf, o["id"], 1)["status"] == "accepted"
    assert_reconciled(client, admin_headers)


def test_payhere_failed_payment_cancels_and_restocks(client, payhere, customer_headers, sql):
    body = place(client, customer_headers, payment="card", qty=2)
    assert sql("SELECT stock FROM menu_items WHERE id='m_kottu'") == [{"stock": 10}]
    assert notify(client, body["paymentRef"], 2200, status="-2").status_code == 200
    o = sql("SELECT status, payment_status, cancel_reason FROM orders WHERE id=%s", (body["orders"][0]["id"],))[0]
    assert o == {"status": "cancelled", "payment_status": "pending", "cancel_reason": "Card payment did not go through"}
    assert sql("SELECT stock FROM menu_items WHERE id='m_kottu'") == [{"stock": 12}]
    assert sql("SELECT status FROM payments WHERE ref=%s", (body["paymentRef"],)) == [{"status": "failed"}]


def test_payhere_payment_after_cancel_is_refunded(client, payhere, customer_headers, admin_headers, sql):
    body = place(client, customer_headers, payment="card")
    oid = body["orders"][0]["id"]
    client.post(f"/api/orders/{oid}/cancel", json={"reason": "Too slow"}, headers=customer_headers)
    assert notify(client, body["paymentRef"], 1100).status_code == 200
    assert sql("SELECT payment_status FROM orders WHERE id=%s", (oid,)) == [{"payment_status": "refunded"}]
    assert rows(sql, oid) == [("platform", "refund", "debit", 1100.0), ("platform", "sale", "credit", 1100.0)]
    assert sql("SELECT status FROM payments WHERE ref=%s", (body["paymentRef"],)) == [{"status": "refunded"}]
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title=%s", (f"Card refund to send · {oid}",))[0]["n"] == 1
    assert_reconciled(client, admin_headers)


def test_payhere_top_up_credits_on_notify(client, payhere, customer_headers, admin_headers, sql):
    res = client.post("/api/wallet/topup", json={"amount": 1000}, headers=customer_headers).get_json()
    assert res["pending"] is True and res["balance"] == 2500 and res["checkout"]["fields"]["amount"] == "1000.00"
    assert bal(sql, "u_cus") == 2500
    assert notify(client, res["ref"], 1000).status_code == 200
    assert bal(sql, "u_cus") == 3500
    assert client.get(f"/api/payments/{res['ref']}", headers=customer_headers).get_json()["status"] == "paid"
    assert_reconciled(client, admin_headers)


def test_payhere_without_settings_refuses_card_and_saves_nothing(client, app, customer_headers, sql):
    app.config.update(PAYMENT_GATEWAY="payhere", PAYHERE_MERCHANT_ID="", PAYHERE_MERCHANT_SECRET="")
    res = client.post("/api/orders", json={"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "pickup",
                                           "payment": "card", "slot": "12:30"}, headers=customer_headers)
    assert res.status_code == 503 and res.is_json
    assert sql("SELECT COUNT(*) n FROM payments")[0]["n"] == 0
    assert sql("SELECT COUNT(*) n FROM orders")[0]["n"] == 2
    # Notifications from PayHere are refused outright when it isn't set up.
    assert notify(client, "PAY-1", 10).status_code == 400
