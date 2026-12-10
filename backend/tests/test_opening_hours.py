"""Closing times and pre-order timing.

* A cafeteria past its closing time (vendors.closes_at, campus time) shows as
  closed and takes no orders for today. Pre-orders for a later day still work.
* The kitchen can accept a pre-order at once, but can only start preparing it
  from PREP_LEAD_MINUTES before its slot. Admins can override.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

import catalog
from conftest import login
from test_order_flow import advance, place, run_jobs

TZ = ZoneInfo("Asia/Colombo")


@pytest.fixture()
def caf(client):
    res = login(client, "cafeteria", "canteen@sjp.ac.lk")
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


def at(hour, minute=0):
    return datetime(2026, 12, 9, hour, minute, tzinfo=TZ)


# ---------------------------------------------------------------- closing time
@pytest.mark.parametrize("text, expected", [
    ("7:00 PM", time(19, 0)), ("7 PM", time(19, 0)), ("6:30 pm", time(18, 30)),
    ("19:00", time(19, 0)), ("9:00 A.M.", time(9, 0)), ("", None), ("late", None),
])
def test_closing_time_is_read_in_common_formats(text, expected):
    assert catalog.closing_time(text) == expected


def test_closed_for_today_after_the_closing_time(real_closing_hours):
    row = {"open_now": True, "closes_at": "7:00 PM"}
    assert not catalog.closed_for_today(row, at(18, 59))
    assert catalog.closed_for_today(row, at(19, 0))
    assert catalog.closed_for_today(row, at(22, 0))
    assert catalog.is_open(row, at(12, 0)) and not catalog.is_open(row, at(22, 0))
    assert not catalog.is_open({**row, "open_now": False}, at(12, 0))
    # A closing time we can't read never closes the cafeteria by itself.
    assert not catalog.closed_for_today({"open_now": True, "closes_at": "late"}, at(23, 0))


def test_vendor_shows_closed_after_hours_but_still_takes_pre_orders(client, real_closing_hours):
    real_closing_hours(22, 0)
    v = next(v for v in client.get("/api/vendors").get_json() if v["id"] == "v_cc")
    assert v["openNow"] is False and v["acceptingOrders"] is True and v["closedForToday"] is True

    real_closing_hours(12, 0)
    v = next(v for v in client.get("/api/vendors").get_json() if v["id"] == "v_cc")
    assert v["openNow"] is True and v["closedForToday"] is False


def test_no_same_day_order_after_closing_time(client, customer_headers, sql, real_closing_hours):
    now = real_closing_hours(22, 0)
    body = {"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "pickup", "payment": "wallet", "slot": "12:30"}
    res = client.post("/api/orders", json=body, headers=customer_headers)
    assert res.status_code == 409 and "closed at 7:00 PM today" in res.get_json()["error"]
    # A pre-order for today is still an order for today.
    res = client.post("/api/orders", json={**body, "preOrder": True, "scheduledFor": now.date().isoformat()},
                      headers=customer_headers)
    assert res.status_code == 409

    tomorrow = (now + timedelta(days=1)).date().isoformat()
    res = client.post("/api/orders", json={**body, "preOrder": True, "scheduledFor": tomorrow}, headers=customer_headers)
    assert res.status_code == 201, res.get_json()


def test_same_day_order_before_closing_time(client, customer_headers, real_closing_hours):
    real_closing_hours(11, 0)
    body = {"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "pickup", "payment": "wallet", "slot": "12:30"}
    assert client.post("/api/orders", json=body, headers=customer_headers).status_code == 201


# ---------------------------------------------------------------- pre-order prep window
def test_pre_order_waits_for_its_prep_window(app, client, customer_headers, caf, admin_headers, sql):
    import order_flow
    from common import local_now

    with app.app_context():
        tomorrow = (local_now() + timedelta(days=1)).date()
    o = place(client, customer_headers, preOrder=True, scheduledFor=tomorrow.isoformat(), slot="12:30")
    assert o["prepFrom"]

    advance(client, caf, o["id"])  # accepting early is fine
    res = client.post(f"/api/cafeteria/orders/{o['id']}/status", json={}, headers=caf)
    assert res.status_code == 409
    assert "You can start preparing it from 11:30 AM" in res.get_json()["error"]
    assert sql("SELECT status FROM orders WHERE id=%s", (o["id"],)) == [{"status": "accepted"}]

    [row] = sql("SELECT * FROM orders WHERE id=%s", (o["id"],))
    with app.app_context():
        assert order_flow.prep_from(row) == order_flow.due_at(row) - timedelta(minutes=order_flow.PREP_LEAD_MINUTES)


def test_pre_order_can_be_prepared_inside_the_window(app, client, customer_headers, caf, sql, monkeypatch):
    import order_flow
    from common import local_now

    with app.app_context():
        tomorrow = (local_now() + timedelta(days=1)).date()
    o = place(client, customer_headers, preOrder=True, scheduledFor=tomorrow.isoformat(), slot="12:30")
    [row] = sql("SELECT * FROM orders WHERE id=%s", (o["id"],))
    with app.app_context():
        due = order_flow.due_at(row)
    monkeypatch.setattr(order_flow, "utcnow", lambda: due - timedelta(minutes=30))
    assert advance(client, caf, o["id"], 3)["status"] == "ready"


def test_admin_can_start_a_pre_order_early(app, client, customer_headers, admin_headers):
    from common import local_now

    with app.app_context():
        tomorrow = (local_now() + timedelta(days=1)).date()
    o = place(client, customer_headers, preOrder=True, scheduledFor=tomorrow.isoformat(), slot="12:30")
    for target in ("accepted", "preparing"):
        res = client.post(f"/api/admin/orders/{o['id']}/status", json={"status": target}, headers=admin_headers)
        assert res.status_code == 200, res.get_json()


def test_normal_orders_have_no_prep_window(client, customer_headers, caf):
    o = place(client, customer_headers)
    assert "prepFrom" not in o
    assert advance(client, caf, o["id"], 2)["status"] == "preparing"


def test_background_jobs_still_see_due_at(app, client, customer_headers):
    import background
    import order_flow

    assert background.due_at is order_flow.due_at
    run_jobs(app)
