"""Fixes from the refund, wallet and settlement audit (11 Dec 2026)."""
import threading
import time

from test_finance import advance, caf, no_cutoff, rider  # noqa: F401
from test_rider_cash_fee import set_wallet


def body(item="m_rice_curry", payment="cash", **kw):
    from datetime import date, timedelta
    # Cash delivery is paid at the cafeteria counter, so it needs a slot more than an hour away.
    return {"lines": [{"itemId": item, "quantity": 1}], "fulfillment": "delivery", "payment": payment,
            "destination": "Library", "slot": "12:30", "notes": "", "preOrder": True,
            "scheduledFor": (date.today() + timedelta(days=2)).isoformat(), **kw}


def test_donation_cannot_spend_a_rider_fee_held_by_a_racing_order(app, client, customer_headers, admin_headers, sql,
                                                                     no_cutoff, monkeypatch):
    """The donation used to read the held fee before locking the wallet, so an order placed in that
    gap was missed and the guaranteed fee was spent. Now the wallet lock comes first."""
    import rider_fee

    set_wallet(client, admin_headers, sql, "u_cus", 100)
    stall = sql("SELECT id FROM stalls LIMIT 1")[0]["id"]
    sql("UPDATE stalls SET ends_on = NULL WHERE id = %s", (stall,))
    real = rider_fee.reserved

    def slow(q, cid, now):
        held = real(q, cid, now)
        if threading.current_thread().name == "donation":
            time.sleep(1.5)  # widen the gap the order used to slip through
        return held

    monkeypatch.setattr(rider_fee, "reserved", slow)
    out = {}

    def donate():
        out["donation"] = app.test_client().post(f"/api/stalls/{stall}/support", json={"amount": 100},
                                                 headers=customer_headers).status_code

    def order():
        time.sleep(0.4)
        out["order"] = app.test_client().post("/api/orders", json=body(), headers=customer_headers).status_code

    threads = [threading.Thread(target=donate, name="donation"), threading.Thread(target=order, name="order")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    w = client.get("/api/wallet", headers=customer_headers).get_json()
    # Nothing is held for deliveries any more (the wallet is optional): both go through, and the wallet
    # never goes below zero.
    assert sorted(out.values()) == [200, 201], out
    assert w["balance"] == 0 and w["riderFeeHeld"] == 0


def test_rider_hears_when_an_accepted_job_is_cancelled(client, customer_headers, caf, rider, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 5000)
    o = client.post("/api/orders", json=body(item="m_kottu", payment="wallet", preOrder=False, scheduledFor=None), headers=customer_headers).get_json()["orders"][0]
    advance(client, caf, o["id"], 3)
    jid = sql("SELECT id FROM courier_jobs WHERE order_id=%s", (o["id"],))[0]["id"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/cafeteria/orders/{o['id']}/reject", json={"reason": "Gas ran out"}, headers=caf).status_code == 200
    [n] = sql("SELECT title, body, type FROM notifications WHERE user_id='u_cou' AND type='job_cancelled'")
    assert o["id"] in n["title"] and "Gas ran out" in n["body"]


def test_only_customers_top_up(client, rider):
    assert client.post("/api/wallet/topup", json={"amount": 500}, headers=rider).status_code == 403


def test_rider_actions_lock_the_order_before_the_job(app):
    """Every path locks orders before courier_jobs, the order a cancel uses."""
    import inspect

    import background
    from routes import courier

    for fn in (courier.accept_job, courier.pick_up, courier.complete):
        assert "_lock_job_and_order" in inspect.getsource(fn)
    src = inspect.getsource(background.reopen_abandoned_jobs)
    assert src.index("FROM orders WHERE id = %s FOR UPDATE") < src.index("FROM courier_jobs WHERE id = %s FOR UPDATE")
