"""Editable delivery fee rates, their history, the fee breakdown on each order and riders'
delivery-problem reports (plan revision 4, migration 017).

Starting rates (normal / rainy): student 20 / 30, academic 50 / 60, non-academic 10 / 30.
Admins may change them (whole rupees, 0 <= normal <= rainy <= 100); every change and every
weather switch is recorded with the admin, the old and the new value. Each new delivery order
saves its fee's parts; orders already placed never change.
"""
from test_counter_payment import due_today, verify
from test_finance import advance, assert_reconciled, bal, caf, headers, rider  # noqa: F401
from test_rider_cash_fee import body, set_wallet, tomorrow_cash


def base_settings(client, admin_headers):
    s = client.get("/api/admin/settings", headers=admin_headers).get_json()
    return {k: s[k] for k in ("deliveryFee", "riderPayout", "cashCutoffHour", "orderingOpen", "maxActiveJobsPerRider")}


def rates(**over):
    table = {"student": (20, 30), "academic": (50, 60), "non-academic": (10, 30), **over}
    return [{"category": c, "normal": n, "rainy": r} for c, (n, r) in table.items()]


def put(client, admin_headers, **extra):
    return client.put("/api/admin/settings", json={**base_settings(client, admin_headers), **extra}, headers=admin_headers)


# ------------------------------------------------------------ rates and history
def test_starting_rates_and_history(client, admin_headers, sql):
    s = client.get("/api/admin/settings", headers=admin_headers).get_json()
    assert {r["category"]: (r["normal"], r["rainy"]) for r in s["riderFees"]} == {
        "student": (20, 30), "academic": (50, 60), "non-academic": (10, 30)}
    hist = client.get("/api/admin/pricing-changes", headers=admin_headers).get_json()
    assert len(hist) == 6 and all(h["note"] == "Starting rates" and h["changedBy"] is None for h in hist)


def test_admin_changes_a_rate_and_it_is_recorded(client, admin_headers, customer_headers, sql):
    res = put(client, admin_headers, riderFees=rates(student=(20, 35)))
    assert res.status_code == 200, res.get_json()
    assert next(r for r in res.get_json()["riderFees"] if r["category"] == "student")["rainy"] == 35
    rows = sql("SELECT changed_by, field, category, rate_column, old_value, new_value FROM pricing_changes "
               "WHERE changed_by IS NOT NULL")
    assert rows == [{"changed_by": "u_adm", "field": "rate", "category": "student", "rate_column": "rainy",
                     "old_value": "30.00", "new_value": "35.00"}]
    # Saving the same rates again records nothing.
    assert put(client, admin_headers, riderFees=rates(student=(20, 35))).status_code == 200
    assert len(sql("SELECT 1 FROM pricing_changes WHERE changed_by IS NOT NULL")) == 1
    assert sql("SELECT updated_by FROM delivery_fee_rates WHERE category='student'")[0]["updated_by"] == "u_adm"
    # Only admins edit, and only admins read the history.
    assert client.put("/api/admin/settings", json={**base_settings(client, admin_headers), "riderFees": rates()},
                      headers=customer_headers).status_code == 403
    assert client.get("/api/admin/pricing-changes", headers=customer_headers).status_code == 403
    log = sql("SELECT message FROM system_logs WHERE message LIKE '%%changed delivery fees%%'")
    assert len(log) == 1 and all("changed delivery fees" in r["message"] and "Student rainy" in r["message"] for r in log)


def test_rate_rules(client, admin_headers, sql):
    for bad, why in [((40, 30), "lower than the normal"), ((-5, 30), "negative"), ((20, 101), "up to"),
                     ((20.5, 30), "whole rupees")]:
        res = put(client, admin_headers, riderFees=rates(student=bad))
        assert res.status_code == 400 and why in res.get_json()["error"], (bad, res.get_json())
    assert put(client, admin_headers, riderFees=[{"category": "staff", "normal": 1, "rainy": 2}]).status_code == 400
    assert put(client, admin_headers, riderFees=rates() + rates()[:1]).status_code == 400
    assert not sql("SELECT 1 FROM pricing_changes WHERE changed_by IS NOT NULL")
    assert sql("SELECT normal_fee, rainy_fee FROM delivery_fee_rates WHERE category='student'") == [
        {"normal_fee": 20, "rainy_fee": 30}]


def test_weather_switch_is_recorded_with_the_admin(client, admin_headers, sql):
    assert put(client, admin_headers, weatherMode="rainy").status_code == 200
    assert put(client, admin_headers, weatherMode="rainy").status_code == 200  # no change, no row
    assert put(client, admin_headers, weatherMode="normal").status_code == 200
    rows = sql("SELECT changed_by, old_value, new_value FROM pricing_changes WHERE field='weather_mode' ORDER BY id")
    assert rows == [{"changed_by": "u_adm", "old_value": "normal", "new_value": "rainy"},
                    {"changed_by": "u_adm", "old_value": "rainy", "new_value": "normal"}]
    log = [r["message"] for r in sql("SELECT message FROM system_logs WHERE message LIKE '%%switched delivery fees%%'")]
    assert len(log) == 2 and all(m.startswith("J Eats Admin switched") for m in log)


# ------------------------------------------------------------ fee breakdown on orders
def test_order_saves_its_fee_parts(client, admin_headers, sql):
    h = headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    set_wallet(client, admin_headers, sql, "u_cus_ac", 5000)
    sql("UPDATE platform_settings SET weather_mode='rainy'")
    o = client.post("/api/orders", json=body(), headers=h).get_json()["orders"][0]
    assert o["deliveryFee"] == 60
    assert o["feeBreakdown"] == {"category": "academic", "weather": "rainy", "normal": 50, "rainSurcharge": 10, "final": 60}
    row = sql("SELECT fee_category, fee_weather, fee_normal, fee_rain_surcharge, delivery_fee FROM orders WHERE id=%s",
              (o["id"],))[0]
    assert row == {"fee_category": "academic", "fee_weather": "rainy", "fee_normal": 50, "fee_rain_surcharge": 10,
                   "delivery_fee": 60}
    receipt = client.get(f"/api/orders/{o['id']}/receipt", headers=h).get_json()
    assert "(Rs. 50 + Rs. 10 rain)" in str(receipt)


def test_non_academic_rainy_is_ten_plus_twenty(client, admin_headers, sql):
    sql("UPDATE users SET customer_sub_role='non-academic' WHERE id='u_cus'")
    h = headers(client, "customer", "mira.demo@example.edu", customerSubRole="non-academic")
    set_wallet(client, admin_headers, sql, "u_cus", 5000)
    sql("UPDATE platform_settings SET weather_mode='rainy'")
    o = client.post("/api/orders", json=body(), headers=h).get_json()["orders"][0]
    assert o["feeBreakdown"] == {"category": "non-academic", "weather": "rainy", "normal": 10, "rainSurcharge": 20,
                                 "final": 30}


def test_rate_changes_never_touch_placed_orders(client, admin_headers, customer_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 5000)
    o = client.post("/api/orders", json=body(), headers=customer_headers).get_json()["orders"][0]
    assert o["feeBreakdown"]["final"] == 20
    assert put(client, admin_headers, riderFees=rates(student=(25, 40)), weatherMode="rainy").status_code == 200
    again = client.get(f"/api/orders/{o['id']}", headers=customer_headers).get_json()
    assert again["deliveryFee"] == 20 and again["feeBreakdown"] == o["feeBreakdown"]
    o2 = client.post("/api/orders", json=body(item="m_rice_curry"), headers=customer_headers).get_json()["orders"][0]
    assert o2["feeBreakdown"] == {"category": "student", "weather": "rainy", "normal": 25, "rainSurcharge": 15,
                                  "final": 40}
    assert client.get("/api/admin/settings", headers=customer_headers).get_json()["myRiderFee"] == 40


def test_older_orders_show_no_breakdown(client, admin_headers, customer_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 5000)
    o = client.post("/api/orders", json=body(), headers=customer_headers).get_json()["orders"][0]
    sql("UPDATE orders SET fee_category=NULL, fee_weather=NULL, fee_normal=NULL, fee_rain_surcharge=NULL WHERE id=%s",
        (o["id"],))
    again = client.get(f"/api/orders/{o['id']}", headers=customer_headers).get_json()
    assert again.get("feeBreakdown") is None and again["deliveryFee"] == 20  # null fields are left out


def test_pickup_has_no_fee_parts(client, admin_headers, customer_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 5000)
    o = client.post("/api/orders", json=body(fulfillment="pickup", destination=""), headers=customer_headers)
    o = o.get_json()["orders"][0]
    assert o["deliveryFee"] == 0 and o.get("feeBreakdown") is None


def test_checkout_refuses_a_fee_that_changed(client, admin_headers, customer_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 5000)
    sql("UPDATE platform_settings SET weather_mode='rainy'")
    count = sql("SELECT COUNT(*) AS n FROM orders")[0]["n"]
    res = client.post("/api/orders", json=body(expectedFee=20), headers=customer_headers)
    assert res.status_code == 409 and "now Rs. 30" in res.get_json()["error"]
    assert sql("SELECT COUNT(*) AS n FROM orders")[0]["n"] == count
    assert client.post("/api/orders", json=body(expectedFee=30), headers=customer_headers).status_code == 201


def test_saved_fee_is_kept_and_nothing_is_held(client, admin_headers, customer_headers, sql):
    """A delivery order keeps the fee it was placed with, whatever the rates become; no wallet hold (13 Dec 2026)."""
    set_wallet(client, admin_headers, sql, "u_cus", 0)
    sql("UPDATE platform_settings SET weather_mode='rainy'")
    o = client.post("/api/orders", json=tomorrow_cash(), headers=customer_headers).get_json()["orders"][0]
    assert o["deliveryFee"] == 30
    assert put(client, admin_headers, riderFees=rates(student=(10, 15))).status_code == 200
    assert sql("SELECT delivery_fee FROM orders WHERE id=%s", (o["id"],))[0]["delivery_fee"] == 30
    assert client.get("/api/wallet", headers=customer_headers).get_json()["riderFeeHeld"] == 0


def test_rainy_fee_above_sixty_can_be_paid_on_a_cancel(client, admin_headers, customer_headers, caf, rider, sql):
    """Migration 017 widens the 016 rider-fee check to Rs. 100."""
    assert put(client, admin_headers, riderFees=rates(academic=(50, 80)), weatherMode="rainy").status_code == 200
    h = headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    set_wallet(client, admin_headers, sql, "u_cus_ac", 500)
    o = client.post("/api/orders", json=tomorrow_cash(), headers=h).get_json()["orders"][0]
    assert o["deliveryFee"] == 80
    assert verify(client, caf, o["id"], amount=o["total"]).status_code == 200
    due_today(sql, o["id"])
    advance(client, caf, o["id"], 3)
    jid = sql("SELECT id FROM courier_jobs WHERE order_id=%s", (o["id"],))[0]["id"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider).status_code == 200  # food collected: 100%
    res = client.post(f"/api/admin/orders/{o['id']}/cancel", json={"reason": "Customer gone", "fault": "customer"},
                      headers=admin_headers)
    assert res.status_code == 200, res.get_json()
    # The charge is recorded, not taken from the wallet; the rider is paid once it is collected.
    assert sql("SELECT rider_fee, rider_paid FROM cancellation_settlements WHERE order_id=%s", (o["id"],)) == [
        {"rider_fee": 80, "rider_paid": 0}]
    assert bal(sql, "u_cus_ac") == 500
    [c] = client.get("/api/admin/rider-fee-claims?status=open", headers=admin_headers).get_json()
    assert c["amount"] == 80 and c["origin"] == "cancellation" and c["riderStage"] == "picked"
    res = client.post(f"/api/admin/rider-fee-claims/{c['id']}/approve", json={"via": "wallet"}, headers=admin_headers)
    assert res.status_code == 200, res.get_json()
    assert bal(sql, "u_cou") == 80 and bal(sql, "u_cus_ac") == 420
    assert_reconciled(client, admin_headers)


# ------------------------------------------------------------ delivery problems
def picked(client, admin_headers, customer_headers, caf, rider, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 5000)
    o = client.post("/api/orders", json=body(), headers=customer_headers).get_json()["orders"][0]
    advance(client, caf, o["id"], 3)
    jid = sql("SELECT id FROM courier_jobs WHERE order_id=%s", (o["id"],))[0]["id"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider).status_code == 200
    return o, jid


def test_rider_reports_a_problem_and_no_money_moves(client, admin_headers, customer_headers, caf, rider, sql):
    o, jid = picked(client, admin_headers, customer_headers, caf, rider, sql)
    before = sql("SELECT COUNT(*) AS n FROM financial_transactions")[0]["n"]
    url = f"/api/courier/jobs/{jid}/problem"
    assert client.post(url, json={"reason": "lost"}, headers=rider).status_code == 400
    assert client.post(url, json={"reason": "other"}, headers=rider).status_code == 400  # needs a note
    other = headers(client, "courier", "dilan.rider@sjp.ac.lk")
    assert client.post(url, json={"reason": "no_answer"}, headers=other).status_code == 409
    res = client.post(url, json={"reason": "no_answer", "note": "Called twice"}, headers=rider)
    assert res.status_code == 201 and res.get_json()["problem"] == {
        "reason": "no_answer", "note": "Called twice", "status": "open", "answer": None}
    assert client.post(url, json={"reason": "no_answer"}, headers=rider).status_code == 409  # one open report
    assert sql("SELECT COUNT(*) AS n FROM financial_transactions")[0]["n"] == before
    assert sql("SELECT status FROM courier_jobs WHERE id=%s", (jid,))[0]["status"] == "picked"
    types = {r["type"] for r in sql("SELECT type FROM notifications WHERE type LIKE 'delivery_problem%%'")}
    assert types == {"delivery_problem", "delivery_problem_report"}
    listed = client.get("/api/admin/delivery-problems", headers=admin_headers).get_json()
    assert [p["orderId"] for p in listed] == [o["id"]] and listed[0]["courierName"]


def test_admin_tells_the_rider_to_retry(client, admin_headers, customer_headers, caf, rider, sql):
    o, jid = picked(client, admin_headers, customer_headers, caf, rider, sql)
    client.post(f"/api/courier/jobs/{jid}/problem", json={"reason": "address"}, headers=rider)
    pid = sql("SELECT id FROM delivery_problems")[0]["id"]
    assert client.post(f"/api/admin/delivery-problems/{pid}/retry", json={}, headers=admin_headers).status_code == 400
    res = client.post(f"/api/admin/delivery-problems/{pid}/retry", json={"note": "Block C, room 12"},
                      headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "resolved"
    assert client.post(f"/api/admin/delivery-problems/{pid}/retry", json={"note": "x"},
                       headers=admin_headers).status_code == 409
    job = next(j for j in client.get("/api/courier/jobs", headers=rider).get_json() if j["id"] == jid)
    assert job["problem"]["status"] == "resolved" and job["problem"]["answer"] == "Block C, room 12"
    # The rider can deliver normally afterwards.
    code = sql("SELECT handover_code FROM orders WHERE id=%s", (o["id"],))[0]["handover_code"]
    assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": code}, headers=rider).status_code == 200


def test_admin_cancel_closes_the_report_with_the_usual_settlement(client, admin_headers, customer_headers, caf, rider,
                                                                   sql):
    o, jid = picked(client, admin_headers, customer_headers, caf, rider, sql)
    client.post(f"/api/courier/jobs/{jid}/problem", json={"reason": "refused"}, headers=rider)
    res = client.post(f"/api/admin/orders/{o['id']}/cancel", json={"reason": "Customer refused", "fault": "customer"},
                      headers=admin_headers)
    assert res.status_code == 200, res.get_json()
    p = sql("SELECT status, resolved_by FROM delivery_problems")[0]
    assert p == {"status": "cancelled", "resolved_by": "u_adm"}
    s = sql("SELECT cafeteria_kept, customer_refund, rider_paid FROM cancellation_settlements WHERE order_id=%s",
            (o["id"],))[0]
    # Full food refund; the rider's compensation (food collected: 100% of the fee) is a charge on the customer.
    assert s == {"cafeteria_kept": 0, "customer_refund": 1100, "rider_paid": 0}
    assert sql("SELECT amount, status, rider_stage FROM rider_fee_claims WHERE order_id=%s", (o["id"],)) == [
        {"amount": 20, "status": "open", "rider_stage": "picked"}]
    assert client.get("/api/admin/delivery-problems", headers=admin_headers).get_json() == []
    assert_reconciled(client, admin_headers)
