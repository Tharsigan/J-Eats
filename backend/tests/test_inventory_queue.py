"""Phase 2: stock movements, sold out and low-stock alerts, daily opening stock, live queue."""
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
def rich(sql):
    sql("UPDATE wallets SET balance = 20000 WHERE user_id = 'u_cus'")


def place(client, h, item="m_kottu", qty=1, **kw):
    body = {"lines": [{"itemId": item, "quantity": qty}], "fulfillment": "pickup", "payment": "wallet",
            "destination": "", "slot": "12:30", "notes": "", **kw}
    return client.post("/api/orders", json=body, headers=h)


def moves(sql, item="m_kottu"):
    return sql("SELECT reason, change_qty, stock_after, order_id, actor_id FROM inventory_movements WHERE item_id=%s ORDER BY id",
               (item,))


def item(sql, item_id="m_kottu"):
    return sql("SELECT stock, available, auto_hidden FROM menu_items WHERE id=%s", (item_id,))[0]


def kitchen_notes(sql, title):
    return sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_caf' AND title=%s", (title,))[0]["n"]


# ---------------------------------------------------------------- movements
def test_every_stock_change_is_recorded(client, customer_headers, caf, sql, rich):
    o = place(client, customer_headers, qty=2).get_json()["orders"][0]
    client.post(f"/api/orders/{o['id']}/cancel", json={}, headers=customer_headers)
    client.patch("/api/cafeteria/inventory/m_kottu", json={"stock": 20}, headers=caf)
    client.patch("/api/cafeteria/inventory/m_kottu", json={"stock": 18}, headers=caf)
    assert moves(sql) == [
        {"reason": "sale", "change_qty": -2, "stock_after": 10, "order_id": o["id"], "actor_id": "u_cus"},
        {"reason": "cancel", "change_qty": 2, "stock_after": 12, "order_id": o["id"], "actor_id": "u_cus"},
        {"reason": "restock", "change_qty": 8, "stock_after": 20, "order_id": None, "actor_id": "u_caf"},
        {"reason": "adjustment", "change_qty": -2, "stock_after": 18, "order_id": None, "actor_id": "u_caf"},
    ]
    # Saving the same number again is not a movement.
    client.patch("/api/cafeteria/inventory/m_kottu", json={"stock": 18, "price": 1200}, headers=caf)
    assert len(moves(sql)) == 4


def test_two_lines_of_one_item_are_one_sale(client, customer_headers, sql, rich):
    body = {"lines": [{"itemId": "m_kottu", "quantity": 1, "spice": "mild"}, {"itemId": "m_kottu", "quantity": 2, "spice": "hot"}],
            "fulfillment": "pickup", "payment": "wallet", "destination": "", "slot": "12:30", "notes": ""}
    assert client.post("/api/orders", json=body, headers=customer_headers).status_code == 201
    assert [(m["reason"], m["change_qty"], m["stock_after"]) for m in moves(sql)] == [("sale", -3, 9)]


def test_new_item_opening_stock_is_recorded(client, caf, sql):
    res = client.post("/api/cafeteria/menu", json={"name": "Fish bun", "price": 120, "stock": 25, "maxPerOrder": 4,
                                                   "prepMin": 2, "prepMax": 4}, headers=caf)
    assert res.status_code == 201 and res.get_json()["stock"] == 25
    assert [(m["reason"], m["change_qty"], m["stock_after"]) for m in moves(sql, res.get_json()["id"])] == [("restock", 25, 25)]


def test_history_endpoint(client, customer_headers, caf, sql, rich):
    place(client, customer_headers)
    place(client, customer_headers, item="m_rice_curry")
    place(client, customer_headers, item="m_rolls")  # another cafeteria's item
    rows = client.get("/api/cafeteria/inventory/history", headers=caf).get_json()
    assert [(r["itemId"], r["reason"], r["change"]) for r in rows] == [("m_rice_curry", "sale", -1), ("m_kottu", "sale", -1)]
    assert rows[0]["itemName"] == "Campus Chicken Rice & Curry" and rows[0]["actorName"] == "Mira Sen" and rows[0]["at"]
    only = client.get("/api/cafeteria/inventory/history?itemId=m_kottu&limit=5", headers=caf).get_json()
    assert [r["itemId"] for r in only] == ["m_kottu"]
    assert client.get("/api/cafeteria/inventory/history?itemId=m_rolls", headers=caf).get_json() == []


# ---------------------------------------------------------------- sold out and low stock
def test_selling_out_hides_the_item_and_restock_shows_it(client, customer_headers, caf, sql, rich):
    sql("UPDATE menu_items SET stock = 2 WHERE id='m_kottu'")
    assert place(client, customer_headers, qty=2).status_code == 201
    assert item(sql) == {"stock": 0, "available": 0, "auto_hidden": 1}
    assert kitchen_notes(sql, "Sold out · Cheesy Chicken Kottu") == 1
    res = place(client, customer_headers)
    assert res.status_code == 409 and res.get_json()["error"] == "Cheesy Chicken Kottu is sold out."
    inv = {r["id"]: r for r in client.get("/api/cafeteria/inventory", headers=caf).get_json()}
    assert inv["m_kottu"]["autoHidden"] is True and inv["m_kottu"]["available"] is False

    client.patch("/api/cafeteria/inventory/m_kottu", json={"stock": 6}, headers=caf)
    assert item(sql) == {"stock": 6, "available": 1, "auto_hidden": 0}
    assert place(client, customer_headers).status_code == 201


def test_cancel_brings_a_sold_out_item_back(client, customer_headers, sql, rich):
    sql("UPDATE menu_items SET stock = 1 WHERE id='m_kottu'")
    o = place(client, customer_headers).get_json()["orders"][0]
    assert item(sql)["available"] == 0
    client.post(f"/api/orders/{o['id']}/cancel", json={}, headers=customer_headers)
    assert item(sql) == {"stock": 1, "available": 1, "auto_hidden": 0}


def test_a_hand_hidden_item_stays_hidden_on_restock(client, caf, sql):
    client.patch("/api/cafeteria/inventory/m_kottu", json={"available": False}, headers=caf)
    client.patch("/api/cafeteria/inventory/m_kottu", json={"stock": 0}, headers=caf)
    client.patch("/api/cafeteria/inventory/m_kottu", json={"stock": 30}, headers=caf)
    assert item(sql) == {"stock": 30, "available": 0, "auto_hidden": 0}
    # Showing and setting stock in one save: the explicit choice wins.
    client.patch("/api/cafeteria/inventory/m_kottu", json={"stock": 0, "available": True}, headers=caf)
    assert item(sql) == {"stock": 0, "available": 1, "auto_hidden": 0}


def test_low_stock_alert_uses_the_items_threshold(client, customer_headers, caf, sql, rich):
    res = client.patch("/api/cafeteria/inventory/m_kottu", json={"lowStockThreshold": 10}, headers=caf)
    assert res.get_json()["lowStockThreshold"] == 10
    assert place(client, customer_headers).status_code == 201   # 12 -> 11: still above
    assert kitchen_notes(sql, "Low stock · Cheesy Chicken Kottu") == 0
    assert place(client, customer_headers).status_code == 201   # 11 -> 10: crosses it
    assert kitchen_notes(sql, "Low stock · Cheesy Chicken Kottu") == 1
    assert place(client, customer_headers).status_code == 201   # 10 -> 9: already low, no repeat
    assert kitchen_notes(sql, "Low stock · Cheesy Chicken Kottu") == 1
    assert sql("SELECT COUNT(*) n FROM system_logs WHERE message='Stock low: Cheesy Chicken Kottu (10)'")[0]["n"] == 1
    assert client.patch("/api/cafeteria/inventory/m_kottu", json={"lowStockThreshold": "lots"}, headers=caf).status_code == 400


def test_daily_opening_stock(app, client, caf, sql):
    import background
    from common import local_now

    # Keep the auto-cancel job away from the seeded kottu pre-order, so only opening stock moves.
    sql("UPDATE orders SET status='accepted' WHERE id='JE-1043'")
    res = client.patch("/api/cafeteria/inventory/m_kottu", json={"dailyOpeningStock": 40}, headers=caf)
    assert res.status_code == 200 and res.get_json()["dailyOpeningStock"] == 40
    assert item(sql)["stock"] == 12  # today is left alone
    with app.app_context():
        today = local_now().date()
        assert background.run_once(today=today)["openingStock"] == []
        assert background.run_once(today=today + timedelta(days=1))["openingStock"] == ["m_kottu"]
        assert background.run_once(today=today + timedelta(days=1))["openingStock"] == []  # once a day
    assert item(sql)["stock"] == 40
    assert [(m["reason"], m["change_qty"], m["stock_after"], m["actor_id"]) for m in moves(sql)] == [("opening", 28, 40, None)]
    # Clearing it stops the reset.
    client.patch("/api/cafeteria/inventory/m_kottu", json={"dailyOpeningStock": None}, headers=caf)
    with app.app_context():
        assert background.run_once(today=today + timedelta(days=2))["openingStock"] == []


# ---------------------------------------------------------------- queue
def test_queue_counts_orders_in_the_kitchen(client, customer_headers, caf, sql, rich):
    start = client.get("/api/vendors/v_cc/queue").get_json()
    # The seeded JE-1042 is being prepared; JE-1043 is placed (not accepted) and doesn't count.
    assert start["walkIn"] == 14 and start["activeOrders"] == 1 and start["queueLength"] == 15
    assert start["waitMinutes"] >= 21  # 14 people at 1.5 minutes each, plus the kitchen

    o = place(client, customer_headers).get_json()["orders"][0]
    assert client.get("/api/vendors/v_cc/queue").get_json()["activeOrders"] == 1
    client.post(f"/api/cafeteria/orders/{o['id']}/status", json={}, headers=caf)  # accepted
    after = client.get("/api/vendors/v_cc/queue").get_json()
    assert after["activeOrders"] == 2 and after["waitMinutes"] > start["waitMinutes"]
    vendors = {v["id"]: v for v in client.get("/api/vendors").get_json()}
    assert vendors["v_cc"]["queue"] == 16 and vendors["v_cc"]["waitMinutes"] == after["waitMinutes"]

    # Its owner sees where it is in the line; nobody else does.
    mine = client.get(f"/api/vendors/v_cc/queue?orderId={o['id']}", headers=customer_headers).get_json()
    assert mine["ordersAhead"] == 1 and mine["orderWaitMinutes"] > 0
    assert "ordersAhead" not in client.get(f"/api/vendors/v_cc/queue?orderId={o['id']}").get_json()
    assert "ordersAhead" not in client.get(f"/api/vendors/v_cc/queue?orderId={o['id']}", headers=caf).get_json()

    # Ready at the counter still counts for pickup; collected doesn't.
    for _ in range(2):
        client.post(f"/api/cafeteria/orders/{o['id']}/status", json={}, headers=caf)
    ready = client.get(f"/api/vendors/v_cc/queue?orderId={o['id']}", headers=customer_headers).get_json()
    assert ready["activeOrders"] == 2 and ready["orderWaitMinutes"] == 0
    client.post(f"/api/cafeteria/orders/{o['id']}/status", json={}, headers=caf)
    assert client.get("/api/vendors/v_cc/queue").get_json()["activeOrders"] == 1
    assert client.get("/api/vendors/nope/queue").status_code == 404


def test_wait_estimate_formula(app, sql):
    import kitchen_queue
    from common import utcnow
    from db import query

    sql("UPDATE vendors SET queue_length = 4 WHERE id='v_cc'")
    with app.app_context():
        q = kitchen_queue.live_queue(query, {"id": "v_cc", "queue_length": 4}, now=utcnow())
    # Walk-ins 4 x 1.5 = 6 minutes; JE-1042 has been "preparing" for days, so it adds its last minute / 3.
    assert q == {"vendorId": "v_cc", "walkIn": 4, "activeOrders": 1, "queueLength": 5, "waitMinutes": 7}


def test_slider_still_sets_the_walk_in_line(client, caf):
    assert client.post("/api/cafeteria/queue", json={"n": 3}, headers=caf).get_json() == {"queueLength": 3}
    q = client.get("/api/cafeteria/queue", headers=caf).get_json()
    assert q["queueLength"] == 3 and q["walkIn"] == 3 and q["liveQueueLength"] == 4
