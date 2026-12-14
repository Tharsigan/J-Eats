"""Phase 2: one order flow, admin override, handover code, pickup tokens and background jobs."""
from datetime import timedelta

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
def rider2(client):
    return headers(client, "courier", "dilan.rider@sjp.ac.lk")


def place(client, h, item="m_kottu", qty=1, **kw):
    body = {"lines": [{"itemId": item, "quantity": qty}], "fulfillment": "pickup", "payment": "wallet",
            "destination": "", "slot": "12:30", "notes": "", **kw}
    res = client.post("/api/orders", json=body, headers=h)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["orders"][0]


def advance(client, caf, oid, times=1):
    for _ in range(times):
        res = client.post(f"/api/cafeteria/orders/{oid}/status", json={}, headers=caf)
        assert res.status_code == 200, res.get_json()
    return res.get_json()


def balance(sql, user="u_cus"):
    return float(sql("SELECT balance FROM wallets WHERE user_id=%s", (user,))[0]["balance"])


def history(sql, oid):
    return sql("SELECT status, actor_id, actor_role, note FROM order_status_history WHERE order_id=%s ORDER BY id", (oid,))


def run_jobs(app, now=None, today=None):
    import background
    from common import utcnow

    with app.app_context():
        return background.run_once(now or utcnow(), today)


def later(minutes):
    from common import utcnow

    return utcnow() + timedelta(minutes=minutes)


# ---------------------------------------------------------------- transitions table
def test_transitions_table():
    from order_flow import allowed, next_steps

    pickup = {"status": "ready", "fulfillment": "pickup"}
    delivery = {"status": "ready", "fulfillment": "delivery"}
    assert allowed({"status": "placed", "fulfillment": "pickup"}, "cancelled", "customer")
    assert not allowed({"status": "preparing", "fulfillment": "pickup"}, "cancelled", "customer")
    assert allowed(pickup, "delivered", "cafeteria") and not allowed(delivery, "delivered", "cafeteria")
    assert allowed(delivery, "out_for_delivery", "courier") and not allowed(pickup, "out_for_delivery", "courier")
    assert not allowed({"status": "placed", "fulfillment": "pickup"}, "ready", "admin")  # one step at a time
    assert not allowed({"status": "delivered", "fulfillment": "pickup"}, "cancelled", "admin")
    assert next_steps({"status": "out_for_delivery", "fulfillment": "delivery"}, "admin") == ["delivered", "cancelled"]


def test_history_records_who_made_each_change(client, customer_headers, caf, sql):
    o = place(client, customer_headers)
    advance(client, caf, o["id"], 4)  # accepted, preparing, ready, collected
    rows = history(sql, o["id"])
    assert [(r["status"], r["actor_id"], r["actor_role"]) for r in rows] == [
        ("placed", "u_cus", "customer"), ("accepted", "u_caf", "cafeteria"), ("preparing", "u_caf", "cafeteria"),
        ("ready", "u_caf", "cafeteria"), ("delivered", "u_caf", "cafeteria")]
    timeline = client.get(f"/api/orders/{o['id']}", headers=customer_headers).get_json()["timeline"]
    assert [t["by"] for t in timeline] == ["customer", "cafeteria", "cafeteria", "cafeteria", "cafeteria"]


def test_customer_cancel_goes_through_the_flow(client, customer_headers, caf, sql):
    o = place(client, customer_headers)
    advance(client, caf, o["id"], 2)  # preparing
    res = client.post(f"/api/orders/{o['id']}/cancel", json={}, headers=customer_headers)
    assert res.status_code == 409 and "started preparing your food" in res.get_json()["error"]
    # Nothing changed: still preparing, still paid, no refund.
    assert sql("SELECT status, payment_status FROM orders WHERE id=%s", (o["id"],)) == [
        {"status": "preparing", "payment_status": "paid"}]
    assert balance(sql) == 1400


# ---------------------------------------------------------------- admin override
def test_admin_moves_an_order_one_step(client, customer_headers, admin_headers, sql):
    o = place(client, customer_headers)
    res = client.post(f"/api/admin/orders/{o['id']}/status", json={"status": "accepted", "note": "Kitchen phoned it in"},
                      headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "accepted"
    assert history(sql, o["id"])[-1] == {"status": "accepted", "actor_id": "u_adm", "actor_role": "admin",
                                         "note": "Admin: Kitchen phoned it in"}
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND body LIKE '%%updated by J Eats support%%'")[0]["n"] == 1
    # Skipping steps, going backwards and unknown statuses are refused, and change nothing.
    for bad, code in (("ready", 409), ("placed", 409), ("eaten", 400), ("cancelled", 400)):
        assert client.post(f"/api/admin/orders/{o['id']}/status", json={"status": bad}, headers=admin_headers).status_code == code
    assert sql("SELECT status FROM orders WHERE id=%s", (o["id"],)) == [{"status": "accepted"}]
    assert client.post("/api/admin/orders/JE-1/status", json={"status": "accepted"}, headers=admin_headers).status_code == 404


def test_admin_cancel_refunds_and_restocks(client, customer_headers, caf, admin_headers, sql):
    o = place(client, customer_headers, qty=2)
    advance(client, caf, o["id"], 3)  # ready: too late for the customer or (for delivery) the rider flow
    assert balance(sql) == 300
    assert client.post(f"/api/admin/orders/{o['id']}/cancel", json={}, headers=admin_headers).status_code == 400
    assert client.post(f"/api/admin/orders/{o['id']}/cancel", json={"reason": "x"}, headers=admin_headers).status_code == 400
    res = client.post(f"/api/admin/orders/{o['id']}/cancel", json={"reason": "Customer fell ill", "fault": "system"},
                      headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "cancelled"
    assert res.get_json()["paymentStatus"] == "refunded" and res.get_json()["cancelReason"] == "Customer fell ill"
    assert res.get_json()["cancelledBy"] == "admin"
    assert balance(sql) == 2500
    assert sql("SELECT stock FROM menu_items WHERE id='m_kottu'") == [{"stock": 12}]
    assert sorted(r["type"] for r in sql("SELECT ledger_type AS type FROM financial_transactions WHERE ledger_type IS NOT NULL AND ref=%s", (o["id"],))) == ["refund", "sale"]
    assert history(sql, o["id"])[-1]["actor_role"] == "admin"
    # A finished order can't be cancelled.
    assert client.post(f"/api/admin/orders/{o['id']}/cancel", json={"reason": "again"}, headers=admin_headers).status_code == 409
    assert client.post(f"/api/admin/orders/{o['id']}/cancel", json={"reason": "x"}, headers=caf).status_code == 403


def test_admin_can_finish_a_delivery_and_the_rider_collects_cash(client, customer_headers, caf, rider, admin_headers, sql):
    o = place(client, customer_headers, fulfillment="delivery", destination="Library")
    jid = advance(client, caf, o["id"], 3)["jobId"]
    # Out for delivery needs a rider first.
    res = client.post(f"/api/admin/orders/{o['id']}/status", json={"status": "out_for_delivery"}, headers=admin_headers)
    assert res.status_code == 409 and "rider" in res.get_json()["error"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider).status_code == 200
    res = client.post(f"/api/admin/orders/{o['id']}/status", json={"status": "delivered"}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "delivered"
    assert sql("SELECT status FROM courier_jobs WHERE id=%s", (jid,)) == [{"status": "delivered"}]
    assert balance(sql, "u_cou") == 0  # the rider's Rs. 20 is cash from the customer, not from J Eats


# ---------------------------------------------------------------- handover code and pickup token
def test_handover_code_only_the_customer_sees_it(client, customer_headers, caf, rider, sql):
    o = place(client, customer_headers, fulfillment="delivery", destination="Library")
    code = o["handoverCode"]
    assert len(code) == 4 and code.isdigit()
    assert sql("SELECT handover_code FROM orders WHERE id=%s", (o["id"],)) == [{"handover_code": code}]
    mine = {x["id"]: x for x in client.get("/api/orders/mine", headers=customer_headers).get_json()}
    assert mine[o["id"]]["handoverCode"] == code
    assert client.get(f"/api/orders/{o['id']}", headers=customer_headers).get_json()["handoverCode"] == code
    advance(client, caf, o["id"], 3)
    kitchen = {x["id"]: x for x in client.get("/api/cafeteria/orders", headers=caf).get_json()}
    assert "handoverCode" not in kitchen[o["id"]]
    [job] = client.get("/api/courier/jobs", headers=rider).get_json()
    assert "handoverCode" not in job["order"]
    assert "handoverCode" not in client.get(f"/api/orders/{o['id']}", headers=rider).get_json()
    # Pickup orders have no code.
    assert "handoverCode" not in place(client, customer_headers)


def test_rider_needs_the_right_code(client, customer_headers, caf, rider, sql):
    o = place(client, customer_headers, fulfillment="delivery", destination="Library")
    jid = advance(client, caf, o["id"], 3)["jobId"]
    client.post(f"/api/courier/jobs/{jid}/accept", headers=rider)
    client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider)
    wrong = "0000" if o["handoverCode"] != "0000" else "1111"

    res = client.post(f"/api/courier/jobs/{jid}/complete", json={}, headers=rider)
    assert res.status_code == 400 and "4-digit" in res.get_json()["error"]
    # Campus Shield D-01: empty/malformed codes count toward the lockout.
    assert sql("SELECT handover_attempts FROM courier_jobs WHERE id=%s", (jid,)) == [{"handover_attempts": 1}]
    res = client.post(f"/api/courier/jobs/{jid}/complete", json={"code": wrong}, headers=rider)
    assert res.status_code == 400 and "3 tries left" in res.get_json()["error"]
    assert sql("SELECT handover_attempts FROM courier_jobs WHERE id=%s", (jid,)) == [{"handover_attempts": 2}]
    assert sql("SELECT status FROM orders WHERE id=%s", (o["id"],)) == [{"status": "out_for_delivery"}]
    assert balance(sql, "u_cou") == 0

    res = client.post(f"/api/courier/jobs/{jid}/complete", json={"code": o["handoverCode"]}, headers=rider)
    assert res.status_code == 200 and res.get_json()["status"] == "delivered"
    assert res.get_json()["cashFee"] is True and balance(sql, "u_cou") == 0
    assert history(sql, o["id"])[-1]["actor_role"] == "courier"


def test_five_wrong_codes_lock_the_handover(client, customer_headers, caf, rider, sql):
    o = place(client, customer_headers, fulfillment="delivery", destination="Library")
    jid = advance(client, caf, o["id"], 3)["jobId"]
    client.post(f"/api/courier/jobs/{jid}/accept", headers=rider)
    client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider)
    wrong = "0000" if o["handoverCode"] != "0000" else "1111"
    codes = [client.post(f"/api/courier/jobs/{jid}/complete", json={"code": wrong}, headers=rider).status_code for _ in range(5)]
    assert codes == [400, 400, 400, 400, 429]
    # Even the right code is refused now; an admin has to finish it.
    assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": o["handoverCode"]}, headers=rider).status_code == 429
    assert sql("SELECT COUNT(*) n FROM notifications WHERE role='admin' AND title=%s", (f"Handover locked · {o['id']}",))[0]["n"] == 1


def test_pickup_tokens_count_up_per_cafeteria_per_day(client, customer_headers, caf, sql):
    sql("UPDATE wallets SET balance = 10000 WHERE user_id = 'u_cus'")
    a = place(client, customer_headers)
    b = place(client, customer_headers, item="m_rice_curry")
    c = place(client, customer_headers, item="m_rolls")  # Food Court
    assert (a["pickupToken"], b["pickupToken"], c["pickupToken"]) == (1, 2, 1)
    kitchen = {x["id"]: x for x in client.get("/api/cafeteria/orders", headers=caf).get_json()}
    assert kitchen[b["id"]]["pickupToken"] == 2
    # Tomorrow starts again at 1.
    sql("UPDATE orders SET token_date = token_date - INTERVAL 1 DAY")
    assert place(client, customer_headers)["pickupToken"] == 1


# ---------------------------------------------------------------- background jobs
def test_unaccepted_orders_are_cancelled_and_refunded(app, client, customer_headers, caf, sql):
    o = place(client, customer_headers)
    kept = place(client, customer_headers, item="m_rice_curry")
    advance(client, caf, kept["id"])  # accepted in time
    assert balance(sql) == 2500 - 1100 - 850

    first = run_jobs(app, later(19))["cancelled"]
    # Only the seeded pre-order for 17 November, which the kitchen never accepted.
    assert first == ["JE-1043"]
    done = run_jobs(app, later(21))
    assert done["cancelled"] == [o["id"]]
    [row] = sql("SELECT status, payment_status, cancel_reason FROM orders WHERE id=%s", (o["id"],))
    assert row == {"status": "cancelled", "payment_status": "refunded",
                   "cancel_reason": "Not accepted by the kitchen within 20 minutes"}
    assert history(sql, o["id"])[-1]["actor_role"] == "system" and history(sql, o["id"])[-1]["actor_id"] is None
    # Refunded: this order, and the seeded unaccepted pre-order JE-1043 (Rs. 1,100) below.
    assert balance(sql) == 2500 - 850 + 1100
    assert sql("SELECT stock FROM menu_items WHERE id='m_kottu'") == [{"stock": 13}]
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND title=%s", (f"Order {o['id']} cancelled",))[0]["n"] == 1
    # A second pass has nothing left to do.
    assert run_jobs(app, later(22))["cancelled"] == []


def test_timeout_follows_the_admin_setting(app, client, customer_headers, sql):
    sql("UPDATE platform_settings SET accept_timeout_minutes = 45")
    o = place(client, customer_headers)
    assert o["id"] not in run_jobs(app, later(30))["cancelled"]
    assert o["id"] in run_jobs(app, later(46))["cancelled"]


def test_pre_orders_wait_for_their_slot_and_get_a_reminder(app, client, customer_headers, sql):
    import background
    from common import local_now

    with app.app_context():
        tomorrow = (local_now() + timedelta(days=1)).date()
    o = place(client, customer_headers, preOrder=True, scheduledFor=tomorrow.isoformat(), slot="12:30")
    [row] = sql("SELECT * FROM orders WHERE id=%s", (o["id"],))
    with app.app_context():
        due = background.due_at(row)

    early = run_jobs(app, due - timedelta(minutes=45))
    assert o["id"] not in early["cancelled"] and o["id"] not in early["reminded"]
    soon = run_jobs(app, due - timedelta(minutes=20))
    assert o["id"] in soon["reminded"] and o["id"] not in soon["cancelled"]
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND title=%s", (f"Pre-order {o['id']} at 12:30",))[0]["n"] == 1
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_caf' AND title=%s", (f"Pre-order {o['id']} due at 12:30",))[0]["n"] == 1
    assert o["id"] not in run_jobs(app, due - timedelta(minutes=10))["reminded"]  # only once
    assert o["id"] in run_jobs(app, due + timedelta(minutes=1))["cancelled"]


def test_abandoned_rider_jobs_are_reopened(app, client, customer_headers, caf, rider, rider2, sql):
    o = place(client, customer_headers, fulfillment="delivery", destination="Library")
    jid = advance(client, caf, o["id"], 3)["jobId"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert run_jobs(app, later(14))["reopened"] == []
    assert run_jobs(app, later(16))["reopened"] == [jid]
    assert sql("SELECT status, courier_id FROM courier_jobs WHERE id=%s", (jid,)) == [{"status": "open", "courier_id": None}]
    assert sql("SELECT courier_id, status FROM orders WHERE id=%s", (o["id"],)) == [{"courier_id": None, "status": "ready"}]
    # It goes to the other riders, not back to the one who let it go.
    assert client.get("/api/courier/jobs", headers=rider).get_json() == []
    assert [j["id"] for j in client.get("/api/courier/jobs", headers=rider2).get_json()] == [jid]
    assert client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider).status_code == 409
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cou' AND title=%s", (f"Job released · {o['id']}",))[0]["n"] == 1
    # A collected job is never taken away.
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider2).status_code == 200
    assert client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider2).status_code == 200
    assert run_jobs(app, later(60))["reopened"] == []


def test_only_one_process_runs_the_jobs_at_a_time(app, sql):
    import pymysql

    from conftest import SERVER, TEST_DB

    other = pymysql.connect(**SERVER, database=TEST_DB, autocommit=True)
    try:
        with other.cursor() as cur:
            cur.execute("SELECT GET_LOCK('jeats_background_jobs', 0)")
        assert run_jobs(app) == {"skipped": True}
    finally:
        other.close()
    assert "cancelled" in run_jobs(app)


def test_timings_in_admin_settings(client, admin_headers, sql):
    base = {"deliveryFee": 100, "riderPayout": 150, "cashCutoffHour": 11, "orderingOpen": True, "maxActiveJobsPerRider": 10}
    res = client.put("/api/admin/settings", json={**base, "acceptTimeoutMinutes": 30, "jobAbandonMinutes": 10},
                     headers=admin_headers)
    assert res.status_code == 200
    assert res.get_json()["acceptTimeoutMinutes"] == 30 and res.get_json()["jobAbandonMinutes"] == 10
    assert res.get_json()["preorderReminderMinutes"] == 30
    for bad in (1, 500, "soon"):
        assert client.put("/api/admin/settings", json={**base, "acceptTimeoutMinutes": bad}, headers=admin_headers).status_code == 400
    assert sql("SELECT accept_timeout_minutes FROM platform_settings") == [{"accept_timeout_minutes": 30}]
