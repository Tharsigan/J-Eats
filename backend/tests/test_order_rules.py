"""One canteen per cart, at most two live orders, and the live-orders ETA endpoint."""
from datetime import date, datetime, timedelta

import pytest

import order_eta
import order_rules


def line(item, qty=1):
    return {"itemId": item, "quantity": qty, "spice": "medium"}


def place(client, h, lines, **kw):
    body = {"lines": lines, "fulfillment": "pickup", "payment": "wallet", "destination": "", "slot": "12:30",
            "notes": "", **kw}
    return client.post("/api/orders", json=body, headers=h)


def finish_seeded_orders(sql):
    """Mira (u_cus) starts with two live orders in the seed data; deliver them."""
    sql("UPDATE orders SET status = 'delivered' WHERE customer_id = 'u_cus' AND status <> 'cancelled'")


@pytest.fixture()
def rich(sql):
    sql("UPDATE wallets SET balance = 50000 WHERE user_id = 'u_cus'")


# ---------------------------------------------------------------- one canteen per cart
def test_cart_from_two_canteens_is_refused(client, customer_headers, sql, rich):
    res = place(client, customer_headers, [line("m_kottu"), line("m_rolls")])
    assert res.status_code == 400
    msg = res.get_json()["error"]
    assert "Central Canteen" in msg and "Faculty Café" in msg and "one canteen" in msg
    assert sql("SELECT stock FROM menu_items WHERE id = 'm_kottu'") == [{"stock": 12}]  # nothing changed


def test_cart_from_one_canteen_still_places_one_order(client, customer_headers, rich):
    res = place(client, customer_headers, [line("m_kottu"), line("m_rice_curry")])
    assert res.status_code == 201, res.get_json()
    assert len(res.get_json()["orders"]) == 1


# ---------------------------------------------------------------- two live orders
def test_third_live_order_is_refused(client, customer_headers, sql, rich, live_order_cap):
    # The seed already gives Mira two live orders (one preparing, one old pre-order still placed).
    res = place(client, customer_headers, [line("m_rolls")])
    assert res.status_code == 409
    assert "2 live orders" in res.get_json()["error"]


def test_two_live_orders_from_the_same_canteen_are_allowed(client, customer_headers, sql, rich, live_order_cap):
    finish_seeded_orders(sql)
    assert place(client, customer_headers, [line("m_kottu")]).status_code == 201
    assert place(client, customer_headers, [line("m_rice_curry")]).status_code == 201
    third = place(client, customer_headers, [line("m_rolls")])
    assert third.status_code == 409


def test_same_canteen_switch_off_refuses_a_second_order_there(client, customer_headers, sql, rich, live_order_cap):
    live_order_cap(False)
    finish_seeded_orders(sql)
    assert place(client, customer_headers, [line("m_kottu")]).status_code == 201
    again = place(client, customer_headers, [line("m_rice_curry")])
    assert again.status_code == 409 and "Central Canteen" in again.get_json()["error"]
    assert place(client, customer_headers, [line("m_rolls")]).status_code == 201


def test_delivered_or_cancelled_orders_free_a_place(client, customer_headers, sql, rich, live_order_cap):
    sql("UPDATE orders SET status = 'cancelled' WHERE id = 'JE-1043'")
    assert place(client, customer_headers, [line("m_rolls")]).status_code == 201


def test_a_later_day_pre_order_neither_counts_nor_is_capped(client, customer_headers, sql, rich, live_order_cap):
    tomorrow = (date.today() + timedelta(days=2)).isoformat()
    sql("UPDATE orders SET scheduled_for = %s WHERE id = 'JE-1043'", (tomorrow,))
    # Only one live order counts now (JE-1042), so a second one is fine...
    assert place(client, customer_headers, [line("m_rolls")]).status_code == 201
    # ...the cap is reached for today, but another later-day pre-order is still allowed.
    assert place(client, customer_headers, [line("m_burger")]).status_code == 409
    pre = place(client, customer_headers, [line("m_burger")], preOrder=True, scheduledFor=tomorrow)
    assert pre.status_code == 201, pre.get_json()


def test_check_cart_rules_directly(live_order_cap):
    vendors = {"a": {"name": "A"}, "b": {"name": "B"}}
    today = date(2026, 12, 13)
    assert order_rules.check_cart(["a", "a"], vendors, [], today) is None
    status, msg = order_rules.check_cart(["a", "b"], vendors, [], today)
    assert status == 400 and "A and B" in msg
    live = [{"vendor_id": "a", "pre_order": False, "scheduled_for": None}] * 2
    assert order_rules.check_cart(["b"], vendors, live, today)[0] == 409
    assert order_rules.check_cart(["b"], vendors, live, today, for_today=False) is None
    later = {"vendor_id": "a", "pre_order": True, "scheduled_for": date(2026, 12, 20)}
    assert not order_rules.counts_as_live(later, today)
    assert order_rules.counts_as_live({**later, "scheduled_for": "2026-12-13"}, today)


# ---------------------------------------------------------------- ETA windows
NOW = datetime(2026, 12, 13, 6, 0)  # 11:30 AM campus time, as naive UTC


def mins(w):
    return (w["from"] - NOW).total_seconds() / 60, (w["to"] - NOW).total_seconds() / 60


def test_placed_delivery_adds_accept_queue_prep_pickup_and_walk():
    w = order_eta.window(now=NOW, status="placed", fulfillment="delivery", slot_at=None, prep_minutes=20,
                         queue_minutes=10, walk_minutes=6)
    # 3 accept + 10 queue + 20 prep + 5 rider pickup + 6 walk = 44
    assert mins(w) == (41, 54) and w["basis"] == "kitchen" and w["kind"] == "delivery"


def test_slot_later_than_the_kitchen_holds_the_window_at_the_slot():
    slot = NOW + timedelta(minutes=90)
    w = order_eta.window(now=NOW, status="accepted", fulfillment="delivery", slot_at=slot, prep_minutes=0,
                         queue_minutes=15, walk_minutes=6)
    assert w["basis"] == "slot" and mins(w) == (88, 98) and not w["late"]


def test_kitchen_past_the_slot_is_flagged_late():
    slot = NOW + timedelta(minutes=10)
    w = order_eta.window(now=NOW, status="preparing", fulfillment="pickup", slot_at=slot, prep_minutes=25)
    assert w["late"] and w["basis"] == "kitchen" and mins(w) == (23, 33)


def test_window_narrows_as_the_order_moves_on():
    widths = []
    for status in ("placed", "accepted", "preparing", "ready", "out_for_delivery"):
        a, b = mins(order_eta.window(now=NOW, status=status, fulfillment="delivery", slot_at=None,
                                     prep_minutes=10, walk_minutes=8))
        widths.append(b - a)
    assert widths == sorted(widths, reverse=True) and widths[-1] <= 6


def test_on_the_way_follows_live_tracking_and_ignores_the_slot():
    live = NOW + timedelta(minutes=7, seconds=30)
    w = order_eta.window(now=NOW, status="out_for_delivery", fulfillment="delivery",
                         slot_at=NOW + timedelta(minutes=60), prep_minutes=0, live_eta=live)
    assert w["basis"] == "live" and mins(w) == (6, 12)


def test_ready_pickup_is_ready_now_and_finished_orders_have_no_window():
    w = order_eta.window(now=NOW, status="ready", fulfillment="pickup", slot_at=None, prep_minutes=0)
    assert w["readyNow"]
    for status in ("delivered", "cancelled"):
        assert order_eta.window(now=NOW, status=status, fulfillment="pickup", slot_at=None, prep_minutes=0) is None


def test_window_never_starts_in_the_past():
    w = order_eta.window(now=NOW, status="out_for_delivery", fulfillment="delivery", slot_at=None,
                         prep_minutes=0, walk_minutes=1)
    assert w["from"] > NOW


def test_live_orders_endpoint(client, customer_headers, sql, rich, app, monkeypatch):
    finish_seeded_orders(sql)
    placed = place(client, customer_headers, [line("m_kottu")], fulfillment="delivery",
                   destination="Library", slot="19:00")
    assert placed.status_code == 201, placed.get_json()
    oid = placed.get_json()["orders"][0]["id"]
    import settlement
    with app.app_context():
        slot_at = settlement.scheduled_at(sql("SELECT * FROM orders WHERE id = %s", (oid,))[0])
    import common
    monkeypatch.setattr(common, "utcnow", lambda: slot_at - timedelta(hours=1))
    res = client.get("/api/orders/live", headers=customer_headers)
    assert res.status_code == 200
    body = res.get_json()
    assert body["maxActive"] == order_rules.MAX_ACTIVE_ORDERS and body["sameCanteenOk"] is True
    [o] = body["orders"]
    assert o["orderId"] == oid and o["status"] == "placed" and o["vendorName"] == "Central Canteen"
    assert o["eta"]["from"] < o["eta"]["to"] and o["eta"]["from"].endswith("Z")
    # Delivered orders drop out; other roles can't call it.
    sql("UPDATE orders SET status = 'delivered' WHERE id = %s", (oid,))
    assert client.get("/api/orders/live", headers=customer_headers).get_json()["orders"] == []


def test_live_orders_skips_later_day_pre_orders(client, customer_headers, sql):
    later = (date.today() + timedelta(days=3)).isoformat()
    sql("UPDATE orders SET scheduled_for = %s WHERE id = 'JE-1043'", (later,))
    ids = [o["orderId"] for o in client.get("/api/orders/live", headers=customer_headers).get_json()["orders"]]
    assert "JE-1043" not in ids and "JE-1042" in ids


def test_live_orders_is_customer_only(client, admin_headers):
    assert client.get("/api/orders/live", headers=admin_headers).status_code == 403


def test_rider_travels_while_the_kitchen_cooks():
    """With the assigned rider's live position, pickup is the later of kitchen-done and rider-at-counter."""
    cooking = order_eta.window(now=NOW, status="preparing", fulfillment="delivery", slot_at=None, prep_minutes=10,
                               walk_minutes=6, rider_arrival_minutes=4)
    assert cooking["basis"] == "kitchen"
    assert cooking["readyAt"] == NOW + timedelta(minutes=10) and cooking["pickupAt"] == NOW + timedelta(minutes=10)
    assert cooking["target"] == NOW + timedelta(minutes=16)  # not 10 + 4 + 6
    far = order_eta.window(now=NOW, status="ready", fulfillment="delivery", slot_at=None, prep_minutes=0,
                           walk_minutes=6, rider_arrival_minutes=9)
    assert far["basis"] == "live" and far["pickupAt"] == NOW + timedelta(minutes=9)
    assert far["target"] == NOW + timedelta(minutes=15)
    # No rider position: the usual pickup allowance, and the window says when the route is a guess.
    guess = order_eta.window(now=NOW, status="ready", fulfillment="delivery", slot_at=None, prep_minutes=0)
    assert guess["pickupAt"] == NOW + timedelta(minutes=order_eta.RIDER_PICKUP_MINUTES) and guess["approximate"] is True
    known = order_eta.window(now=NOW, status="ready", fulfillment="delivery", slot_at=None, prep_minutes=0, walk_minutes=6)
    assert known["approximate"] is False
