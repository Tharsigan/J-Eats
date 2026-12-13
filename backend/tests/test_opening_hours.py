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
    # A closing time we can't read counts as the 8:00 PM limit.
    assert not catalog.closed_for_today({"open_now": True, "closes_at": "late"}, at(19, 59))
    assert catalog.closed_for_today({"open_now": True, "closes_at": "late"}, at(20, 0))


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


# ---------------------------------------------------------------- 30-minute slot lead
def test_slot_lead_rule_on_its_own():
    now = datetime(2026, 12, 10, 12, 0, tzinfo=TZ)
    assert catalog.SAME_DAY_SLOT_LEAD_MINUTES == 30 and catalog.SLOT_LEAD_MINUTES == 60  # 60: pre-orders, counter-paid
    real = __import__("conftest").REAL_SLOT_TOO_SOON
    assert real("12:30", None, now) is False            # exactly 30 minutes ahead is fine
    assert real("12:29", now.date(), now) is True       # 29 minutes is too soon
    assert real("08:30", now.date() + timedelta(days=1), now) is False  # a later day is never too soon
    assert real("20:00", now.date() - timedelta(days=1), now) is True   # a past day always is


def test_an_order_must_be_placed_30_minutes_before_its_slot(client, customer_headers, sql, real_slot_lead):
    real_slot_lead(12, 10)
    body = {"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "pickup", "payment": "wallet", "slot": "12:30"}
    before = sql("SELECT COUNT(*) n FROM orders")[0]["n"]
    res = client.post("/api/orders", json=body, headers=customer_headers)
    assert res.status_code == 400 and "30 minutes before" in res.get_json()["error"]
    assert sql("SELECT COUNT(*) n FROM orders")[0]["n"] == before
    assert client.post("/api/orders", json={**body, "slot": "13:00"}, headers=customer_headers).status_code == 201
    # A pre-order for tomorrow may use any slot.
    tomorrow = (datetime.now(TZ) + timedelta(days=1)).date().isoformat()
    res = client.post("/api/orders", json={**body, "slot": "08:30", "preOrder": True, "scheduledFor": tomorrow},
                      headers=customer_headers)
    assert res.status_code == 201, res.get_json()


def test_slots_closer_than_30_minutes_are_not_offered(client, real_slot_lead):
    real_slot_lead(12, 10)
    slots = {s["id"]: s for s in client.get("/api/slots").get_json()}
    assert slots["12:00"]["hint"] == "Past" and not slots["12:00"]["available"]
    assert slots["12:30"]["hint"] == "Order 30 min ahead" and not slots["12:30"]["available"]
    assert slots["13:00"]["available"]


def test_the_11_oclock_cash_cutoff_still_applies(client, customer_headers, real_slot_lead):
    real_slot_lead(11, 15)
    body = {"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "pickup", "payment": "cash", "slot": "13:00"}
    res = client.post("/api/orders", json=body, headers=customer_headers)
    assert res.status_code == 400 and "Cash orders close at 11:00" in res.get_json()["error"]


def test_reschedule_respects_the_30_minute_lead(client, customer_headers, real_slot_lead):
    real_slot_lead(11, 5)
    body = {"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "pickup", "payment": "wallet", "slot": "13:00"}
    oid = client.post("/api/orders", json=body, headers=customer_headers).get_json()["orders"][0]["id"]
    res = client.post(f"/api/orders/{oid}/reschedule", json={"slot": "11:30"}, headers=customer_headers)
    assert res.status_code == 400 and "30 minutes" in res.get_json()["error"]
    assert client.post(f"/api/orders/{oid}/reschedule", json={"slot": "12:00"}, headers=customer_headers).status_code == 200


# ---------------------------------------------------------------- 6 AM / 8 PM hours (owner's decision, 11 Dec 2026)
def test_default_hours_and_the_8pm_limit():
    assert catalog.opens_at({}) == time(6, 0) and catalog.closes_at({}) == time(20, 0)
    # A stored closing time after 8 PM (older rows, phpMyAdmin) counts as 8 PM.
    assert catalog.closes_at({"closes_at": "9:00 PM"}) == time(20, 0)
    assert catalog.closes_at({"closes_at": "6:30 PM"}) == time(18, 30)
    assert catalog.hours_text(time(6, 0)) == "6:00 AM" and catalog.hours_text(time(20, 0)) == "8:00 PM"
    assert catalog.hours_text(time(12, 15)) == "12:15 PM" and catalog.hours_text(time(0, 5)) == "12:05 AM"


def test_hours_check():
    assert catalog.check_hours(time(6, 0), time(20, 0)) is None
    assert catalog.check_hours(time(7, 30), time(18, 0)) is None
    assert "8:00 PM" in catalog.check_hours(time(6, 0), time(20, 1))
    assert "before the closing time" in catalog.check_hours(time(18, 0), time(9, 0))
    assert catalog.check_hours(None, time(18, 0))


def test_open_only_inside_hours(real_closing_hours):
    row = {"open_now": True, "opens_at": "6:00 AM", "closes_at": "9:00 PM"}   # stored past the limit
    assert not catalog.is_open(row, at(5, 59)) and catalog.not_open_yet(row, at(5, 59))
    assert catalog.is_open(row, at(6, 0)) and catalog.is_open(row, at(19, 59))
    assert not catalog.is_open(row, at(20, 0)) and catalog.closed_for_today(row, at(20, 30))


def test_slots_must_be_inside_hours(real_closing_hours):
    row = {"opens_at": "7:00 AM", "closes_at": "6:00 PM"}
    assert catalog.slot_outside_hours(row, "06:30")
    assert not catalog.slot_outside_hours(row, "07:00") and not catalog.slot_outside_hours(row, "17:00")
    assert catalog.slot_outside_hours(row, "18:00")
    # No slot at or after 8 PM is offered at all.
    from routes.menu import SLOT_TIMES
    assert all(t < "20:00" for t in SLOT_TIMES)


def test_vendor_shows_not_open_yet_before_its_opening_time(client, sql, real_closing_hours):
    sql("UPDATE vendors SET opens_at='7:00 AM' WHERE id='v_cc'")
    real_closing_hours(6, 30)
    v = client.get("/api/vendors/v_cc").get_json()
    assert v["opensAt"] == "7:00 AM" and v["openNow"] is False and v["notOpenYet"] is True
    real_closing_hours(7, 0)
    v = client.get("/api/vendors/v_cc").get_json()
    assert v["openNow"] is True and v["notOpenYet"] is False


def test_cafeteria_admin_sets_hours_but_never_past_8pm(client, caf, sql):
    res = client.patch("/api/cafeteria/vendor", json={"opensAt": "7:30 AM", "closesAt": "19:00"}, headers=caf)
    assert res.status_code == 200
    assert res.get_json()["opensAt"] == "7:30 AM" and res.get_json()["closesAt"] == "7:00 PM"
    assert sql("SELECT opens_at, closes_at FROM vendors WHERE id='v_cc'") == [{"opens_at": "7:30 AM", "closes_at": "7:00 PM"}]

    for body, words in [({"closesAt": "8:30 PM"}, "close by 8:00 PM"), ({"closesAt": "22:00"}, "close by 8:00 PM"),
                        ({"opensAt": "8:00 PM"}, "before the closing time"), ({"opensAt": "soon"}, "Enter times")]:
        res = client.patch("/api/cafeteria/vendor", json=body, headers=caf)
        assert res.status_code == 400 and words in res.get_json()["error"]
    # Nothing changed by the refused attempts.
    assert sql("SELECT opens_at, closes_at FROM vendors WHERE id='v_cc'") == [{"opens_at": "7:30 AM", "closes_at": "7:00 PM"}]

    res = client.patch("/api/cafeteria/vendor", json={"closesAt": "8:00 PM"}, headers=caf)
    assert res.status_code == 200 and res.get_json()["closesAt"] == "8:00 PM"


def test_no_order_or_reschedule_for_a_slot_outside_hours(client, customer_headers, sql, real_closing_hours):
    real_closing_hours(9, 0)
    sql("UPDATE vendors SET closes_at='5:00 PM' WHERE id='v_cc'")
    body = {"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "pickup", "payment": "wallet",
            "destination": "", "slot": "18:00", "notes": ""}
    res = client.post("/api/orders", json=body, headers=customer_headers)
    assert res.status_code == 409 and "open 6:00 AM to 5:00 PM" in res.get_json()["error"]

    oid = place(client, customer_headers, slot="13:00")["id"]
    res = client.post(f"/api/orders/{oid}/reschedule", json={"slot": "17:00"}, headers=customer_headers)
    assert res.status_code == 409 and "Choose a slot inside those hours" in res.get_json()["error"]
    assert client.post(f"/api/orders/{oid}/reschedule", json={"slot": "16:00"}, headers=customer_headers).status_code == 200
