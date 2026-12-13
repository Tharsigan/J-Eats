"""Phase 1: reorder a previous order (routes/reorder.py)."""
from conftest import login


def headers(client, role, ident, **extra):
    res = login(client, role, ident, **extra)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


def mira(client):
    return headers(client, "customer", "mira.demo@example.edu", customerSubRole="student")


def anika(client):
    return headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")


def delivered_order(sql, order_id="JE-1042"):
    """JE-1042 (seed): Mira's Central Canteen order of 1 rice & curry, made finished."""
    sql("UPDATE orders SET status = 'delivered' WHERE id = %s", (order_id,))
    return order_id


def test_customer_gets_current_prices_and_menu(client, sql):
    oid = delivered_order(sql)
    sql("UPDATE menu_items SET price = 900 WHERE id = 'm_rice_curry'")
    res = client.get(f"/api/orders/{oid}/reorder", headers=mira(client))
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body["vendorId"] == "v_cc" and body["vendorName"] == "Central Canteen"
    [line] = body["lines"]
    assert line["itemId"] == "m_rice_curry" and line["qty"] == 1
    assert line["unitPrice"] == 900.0 and line["previousUnitPrice"] == 850.0
    assert line["status"] == "available" and line["maxQty"] >= 1
    # Only this cafeteria's food, and only what can be ordered now.
    assert body["menu"] and {m["vendorId"] for m in body["menu"]} == {"v_cc"}


def test_another_customer_cannot_see_or_reorder(client, sql):
    oid = delivered_order(sql)
    h = anika(client)
    assert client.get(f"/api/orders/{oid}/reorder", headers=h).status_code == 404
    res = client.post(f"/api/orders/{oid}/reorder", json={"lines": [{"itemId": "m_rice_curry", "quantity": 1}]}, headers=h)
    assert res.status_code == 404
    assert client.get("/api/orders/JE-9999/reorder", headers=h).status_code == 404


def test_active_orders_are_not_reorderable(client):
    # JE-1042 is still being prepared in the seed.
    res = client.get("/api/orders/JE-1042/reorder", headers=mira(client))
    assert res.status_code == 409


def test_edit_quantities_remove_and_add_items_uses_database_prices(client, sql):
    oid = delivered_order(sql)
    lines = [
        {"itemId": "m_rice_curry", "quantity": 3, "spice": "hot", "notes": "extra dhal", "unitPrice": 1},
        {"itemId": "m_kottu", "quantity": 1, "unitPrice": 1},  # added from the same cafeteria
    ]
    res = client.post(f"/api/orders/{oid}/reorder", json={"lines": lines}, headers=mira(client))
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    prices = {r["id"]: float(r["price"]) for r in sql("SELECT id, price FROM menu_items WHERE id IN ('m_rice_curry', 'm_kottu')")}
    got = {l["itemId"]: l for l in body["lines"]}
    assert got["m_rice_curry"]["unitPrice"] == prices["m_rice_curry"] and got["m_rice_curry"]["quantity"] == 3
    assert got["m_rice_curry"]["spice"] == "hot" and got["m_rice_curry"]["notes"] == "extra dhal"
    assert got["m_kottu"]["unitPrice"] == prices["m_kottu"]
    assert body["subtotal"] == prices["m_rice_curry"] * 3 + prices["m_kottu"]
    # Removing the original item and keeping only the added one is allowed too.
    res = client.post(f"/api/orders/{oid}/reorder", json={"lines": [{"itemId": "m_kottu", "quantity": 2}]}, headers=mira(client))
    assert res.status_code == 200 and res.get_json()["subtotal"] == prices["m_kottu"] * 2


def test_other_cafeterias_food_and_bad_quantities_are_refused(client, sql):
    oid = delivered_order(sql)
    h = mira(client)
    res = client.post(f"/api/orders/{oid}/reorder", json={"lines": [{"itemId": "m_burger", "quantity": 1}]}, headers=h)
    assert res.status_code == 409 and res.get_json()["problems"][0]["reason"] == "not_this_cafeteria"
    for bad in (0, -1, 1.5, "2", True, 100):
        res = client.post(f"/api/orders/{oid}/reorder", json={"lines": [{"itemId": "m_rice_curry", "quantity": bad}]}, headers=h)
        assert res.status_code == 400, bad
    assert client.post(f"/api/orders/{oid}/reorder", json={"lines": []}, headers=h).status_code == 400


def test_unavailable_sold_out_and_limits(client, sql):
    oid = delivered_order(sql)
    h = mira(client)
    sql("UPDATE menu_items SET available = FALSE WHERE id = 'm_rice_curry'")
    line = client.get(f"/api/orders/{oid}/reorder", headers=h).get_json()["lines"][0]
    assert line["status"] == "unavailable" and line["maxQty"] == 0
    assert "m_rice_curry" not in {m["id"] for m in client.get(f"/api/orders/{oid}/reorder", headers=h).get_json()["menu"]}
    res = client.post(f"/api/orders/{oid}/reorder", json={"lines": [{"itemId": "m_rice_curry", "quantity": 1}]}, headers=h)
    assert res.status_code == 409 and res.get_json()["problems"][0]["reason"] == "unavailable"

    sql("UPDATE menu_items SET available = TRUE, stock = 0 WHERE id = 'm_rice_curry'")
    line = client.get(f"/api/orders/{oid}/reorder", headers=h).get_json()["lines"][0]
    assert line["status"] == "out_of_stock"

    sql("UPDATE menu_items SET stock = 2, max_per_order = 5 WHERE id = 'm_rice_curry'")
    res = client.post(f"/api/orders/{oid}/reorder", json={"lines": [{"itemId": "m_rice_curry", "quantity": 3}]}, headers=h)
    assert res.status_code == 409 and res.get_json()["problems"][0] == {
        "itemId": "m_rice_curry", "reason": "stock", "max": 2, "message": res.get_json()["problems"][0]["message"]}
    sql("UPDATE menu_items SET stock = 50, max_per_order = 2 WHERE id = 'm_rice_curry'")
    res = client.post(f"/api/orders/{oid}/reorder", json={"lines": [{"itemId": "m_rice_curry", "quantity": 3}]}, headers=h)
    assert res.status_code == 409 and res.get_json()["problems"][0]["reason"] == "limit"


def test_retired_cafeteria_is_discontinued(client, sql):
    oid = delivered_order(sql)
    sql("UPDATE vendors SET archived_at = NOW() WHERE id = 'v_cc'")
    body = client.get(f"/api/orders/{oid}/reorder", headers=mira(client)).get_json()
    assert body["vendorRetired"] and body["menu"] == [] and body["lines"][0]["status"] == "discontinued"
    res = client.post(f"/api/orders/{oid}/reorder", json={"lines": [{"itemId": "m_rice_curry", "quantity": 1}]}, headers=mira(client))
    assert res.status_code == 409


def test_reordered_lines_check_out_through_the_normal_checkout(client, sql):
    """The checked lines go through POST /api/orders unchanged; the order is priced from the database."""
    oid = delivered_order(sql)
    sql("UPDATE orders SET status = 'delivered' WHERE id = 'JE-1043'")  # no other live orders
    h = mira(client)
    before = sql("SELECT COUNT(*) AS n FROM orders")[0]["n"]
    checked = client.post(f"/api/orders/{oid}/reorder", json={"lines": [{"itemId": "m_rice_curry", "quantity": 2}]}, headers=h).get_json()
    # Reordering alone never places an order.
    assert before == sql("SELECT COUNT(*) AS n FROM orders")[0]["n"]
    cart = [{**l, "unitPrice": 1} for l in checked["lines"]]  # a tampered browser price is ignored
    res = client.post("/api/orders", json={"lines": cart, "fulfillment": "pickup", "payment": "wallet",
                                           "destination": "", "notes": ""}, headers=h)
    assert res.status_code in (200, 201), res.get_json()
    placed = res.get_json()["orders"][0]
    assert placed["total"] == checked["subtotal"]
