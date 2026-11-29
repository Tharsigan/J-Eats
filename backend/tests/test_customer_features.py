"""Phase 4: dietary preferences, saved addresses, service ratings, fundraising stall admin."""
import pytest

from conftest import login


def headers(client, role, ident, **extra):
    res = login(client, role, ident, **extra)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


def line(item, qty=1):
    return {"itemId": item, "quantity": qty, "unitPrice": 1, "name": "x", "spice": "mild"}


def place(client, h, lines, **kw):
    body = {"lines": lines, "fulfillment": "pickup", "payment": "wallet", "destination": "", "slot": "12:30", "notes": "", **kw}
    return client.post("/api/orders", json=body, headers=h)


# ---------------------------------------------------------------- dietary labels
def test_dietary_tags_and_menu_labels(client):
    tags = client.get("/api/dietary-tags").get_json()
    assert [t["id"] for t in tags][:3] == ["vegetarian", "vegan", "halal"] and all(t["label"] for t in tags)
    menu = {m["id"]: m for m in client.get("/api/menu").get_json()}
    assert "vegan" in menu["m_garden"]["dietTags"] and "nut_free" not in menu["m_garden"]["dietTags"]
    assert "vegetarian" not in menu["m_kottu"]["dietTags"]
    assert client.get("/api/menu/m_pizza").get_json()["dietTags"] == ["vegetarian", "no_beef", "no_pork", "nut_free", "egg_free"]


def test_menu_diet_filter_needs_every_label(client):
    veg = {m["id"] for m in client.get("/api/menu?diet=vegetarian").get_json()}
    assert veg == {"m_choco", "m_stringhop", "m_pizza", "m_garden"}
    both = {m["id"] for m in client.get("/api/menu?diet=vegetarian,nut_free").get_json()}
    assert both == {"m_choco", "m_stringhop", "m_pizza"}
    assert client.get("/api/menu?diet=vegan,nut_free").get_json() == []
    res = client.get("/api/menu?diet=keto")
    assert res.status_code == 400 and "keto" in res.get_json()["error"]


def test_preferences_save_replace_and_validate(client, customer_headers, sql):
    start = client.get("/api/me/preferences", headers=customer_headers).get_json()
    assert start["dietTags"] == [] and len(start["options"]) == 9
    res = client.put("/api/me/preferences", json={"dietTags": ["nut_free", "Vegetarian", "nut_free"]}, headers=customer_headers)
    assert res.status_code == 200 and res.get_json()["dietTags"] == ["vegetarian", "nut_free"]
    assert sql("SELECT tag_id FROM customer_preferences WHERE user_id='u_cus' ORDER BY tag_id") == [
        {"tag_id": "nut_free"}, {"tag_id": "vegetarian"}]
    res = client.put("/api/me/preferences", json={"dietTags": ["halal"]}, headers=customer_headers)
    assert res.get_json()["dietTags"] == ["halal"]
    bad = client.put("/api/me/preferences", json={"dietTags": ["paleo"]}, headers=customer_headers)
    assert bad.status_code == 400
    assert client.get("/api/me/preferences", headers=customer_headers).get_json()["dietTags"] == ["halal"]
    assert client.put("/api/me/preferences", json={"dietTags": []}, headers=customer_headers).get_json()["dietTags"] == []


def test_checkout_warns_about_clashing_meals(client, customer_headers):
    client.put("/api/me/preferences", json={"dietTags": ["vegetarian", "nut_free"]}, headers=customer_headers)
    check = client.post("/api/me/preferences/check", json={"itemIds": ["m_kottu", "m_choco", "m_garden"]},
                        headers=customer_headers).get_json()["warnings"]
    by_id = {w["itemId"]: w for w in check}
    assert set(by_id) == {"m_kottu", "m_garden"}
    assert by_id["m_kottu"]["missing"] == ["Vegetarian"] and by_id["m_garden"]["missing"] == ["Nut free"]
    # The order still goes through; the answer carries the same warning.
    res = place(client, customer_headers, [line("m_kottu")])
    assert res.status_code == 201, res.get_json()
    assert res.get_json()["dietWarnings"] == [{"itemId": "m_kottu", "name": "Cheesy Chicken Kottu", "missing": ["Vegetarian"]}]
    ok = place(client, customer_headers, [line("m_choco")])
    assert ok.get_json()["dietWarnings"] == []


def test_cafeteria_sets_dietary_labels(client, sql):
    caf = headers(client, "cafeteria", "canteen@sjp.ac.lk")
    res = client.patch("/api/cafeteria/inventory/m_kottu", json={"dietTags": ["halal", "no_pork"]}, headers=caf)
    assert res.status_code == 200 and "dietTags" not in res.get_json()  # inventory rows keep their shape
    assert client.get("/api/menu/m_kottu").get_json()["dietTags"] == ["halal", "no_pork"]
    assert client.patch("/api/cafeteria/inventory/m_kottu", json={"dietTags": ["x"]}, headers=caf).status_code == 400
    made = client.post("/api/cafeteria/menu", json={"name": "Dhal Curry Bowl", "price": 400, "dietTags": ["vegan"]}, headers=caf)
    assert made.status_code == 201 and made.get_json()["dietTags"] == ["vegan"]
    # Another cafeteria's item can't be relabelled.
    assert client.patch("/api/cafeteria/inventory/m_rolls", json={"dietTags": []}, headers=caf).status_code == 404
    assert sql("SELECT COUNT(*) n FROM menu_item_tags WHERE item_id='m_rolls'")[0]["n"] == 4


# ---------------------------------------------------------------- saved addresses
def test_saved_addresses_crud_and_one_default(client, customer_headers, sql):
    h = customer_headers
    assert client.get("/api/me/addresses", headers=h).get_json() == []
    first = client.post("/api/me/addresses", json={"label": "Library", "locationId": "p4"}, headers=h)
    assert first.status_code == 201, first.get_json()
    a = first.get_json()
    assert a["destination"] == "Library steps" and a["isDefault"] is True and a["locationId"] == "p4"
    b = client.post("/api/me/addresses", json={"label": "Hostel", "destination": "Hostel Block C, room 214",
                                                "note": "Ring twice"}, headers=h).get_json()
    assert b["isDefault"] is False and b["note"] == "Ring twice"
    moved = client.patch(f"/api/me/addresses/{b['id']}", json={"isDefault": True}, headers=h).get_json()
    assert moved["isDefault"] is True
    listed = client.get("/api/me/addresses", headers=h).get_json()
    assert [x["id"] for x in listed] == [b["id"], a["id"]] and [x["isDefault"] for x in listed] == [True, False]
    # The default can't simply be switched off; there is always one.
    assert client.patch(f"/api/me/addresses/{b['id']}", json={"isDefault": False}, headers=h).get_json()["isDefault"] is True
    # Moving the pin without typing a place follows the pin's name.
    assert client.patch(f"/api/me/addresses/{a['id']}", json={"locationId": "p3"}, headers=h).get_json()["destination"] == "Gate 2 pickup"
    left = client.delete(f"/api/me/addresses/{b['id']}", headers=h).get_json()
    assert [x["id"] for x in left] == [a["id"]] and left[0]["isDefault"] is True
    assert sql("SELECT COUNT(*) n FROM saved_addresses WHERE user_id='u_cus' AND is_default")[0]["n"] == 1


def test_saved_address_validation_and_ownership(client, customer_headers):
    h = customer_headers
    assert client.post("/api/me/addresses", json={"label": ""}, headers=h).status_code == 400
    assert client.post("/api/me/addresses", json={"label": "Lab"}, headers=h).status_code == 400
    assert client.post("/api/me/addresses", json={"label": "Lab", "locationId": "nope"}, headers=h).status_code == 400
    mine = client.post("/api/me/addresses", json={"label": "Lab", "destination": "Physics lab 3"}, headers=h).get_json()
    other = headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    assert client.get("/api/me/addresses", headers=other).get_json() == []
    assert client.patch(f"/api/me/addresses/{mine['id']}", json={"label": "x"}, headers=other).status_code == 404
    assert client.delete(f"/api/me/addresses/{mine['id']}", headers=other).status_code == 404
    for i in range(9):
        assert client.post("/api/me/addresses", json={"label": f"Spot {i}", "destination": "Gate 2"}, headers=h).status_code == 201
    full = client.post("/api/me/addresses", json={"label": "One more", "destination": "Gate 2"}, headers=h)
    assert full.status_code == 400 and "10" in full.get_json()["error"]


def test_checkout_uses_a_saved_address(client, customer_headers, sql):
    h = customer_headers
    addr = client.post("/api/me/addresses", json={"label": "Hostel", "locationId": "p5", "note": "Room 214"}, headers=h).get_json()
    res = place(client, h, [line("m_kottu")], fulfillment="delivery", destination="", addressId=addr["id"])
    assert res.status_code == 201, res.get_json()
    [o] = res.get_json()["orders"]
    assert o["destination"] == "Hostel Block C · Room 214"
    # Someone else's (or a made-up) address is refused, not silently ignored.
    bad = place(client, h, [line("m_kottu")], fulfillment="delivery", destination="Library", addressId="addr_nope")
    assert bad.status_code == 400
    # Pickup orders ignore it.
    pick = place(client, h, [line("m_choco")], addressId=addr["id"])
    assert pick.get_json()["orders"][0]["destination"] == "Faculty Café"


# ---------------------------------------------------------------- service ratings
def _delivered(client, h, sql, fulfillment="delivery"):
    res = place(client, h, [line("m_kottu")], fulfillment=fulfillment, destination="Library steps")
    assert res.status_code == 201, res.get_json()
    oid = res.get_json()["orders"][0]["id"]
    sql("UPDATE orders SET status='delivered', courier_id=%s WHERE id=%s",
        ("u_cou" if fulfillment == "delivery" else None, oid))
    return oid


def test_rate_a_delivered_order_once(client, customer_headers, sql):
    h = customer_headers
    oid = _delivered(client, h, sql)
    res = client.post(f"/api/orders/{oid}/rating", json={"deliveryRating": 4, "cleanlinessRating": 5, "comment": "Hot and tidy"},
                      headers=h)
    assert res.status_code == 201, res.get_json()
    assert res.get_json()["deliveryRating"] == 4 and res.get_json()["cleanlinessRating"] == 5
    [row] = sql("SELECT * FROM service_ratings WHERE order_id=%s", (oid,))
    assert row["vendor_id"] == "v_cc" and row["courier_id"] == "u_cou" and row["customer_id"] == "u_cus"
    again = client.post(f"/api/orders/{oid}/rating", json={"cleanlinessRating": 1}, headers=h)
    assert again.status_code == 409
    order = client.get(f"/api/orders/{oid}", headers=h).get_json()
    assert order["serviceRating"]["deliveryRating"] == 4 and order["serviceRating"]["comment"] == "Hot and tidy"
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cou' AND title='Delivery rated 4★'")[0]["n"] == 1
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title='Cleanliness rated 5★'")[0]["n"] >= 1


def test_rating_rules(client, customer_headers, sql):
    h = customer_headers
    active = place(client, h, [line("m_kottu")]).get_json()["orders"][0]["id"]
    assert client.post(f"/api/orders/{active}/rating", json={"cleanlinessRating": 4}, headers=h).status_code == 409
    pickup = _delivered(client, h, sql, fulfillment="pickup")
    assert client.post(f"/api/orders/{pickup}/rating", json={"deliveryRating": 4}, headers=h).status_code == 400
    assert client.post(f"/api/orders/{pickup}/rating", json={}, headers=h).status_code == 400
    assert client.post(f"/api/orders/{pickup}/rating", json={"cleanlinessRating": 9}, headers=h).status_code == 400
    other = headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    assert client.post(f"/api/orders/{pickup}/rating", json={"cleanlinessRating": 4}, headers=other).status_code == 404
    assert client.post(f"/api/orders/{pickup}/rating", json={"cleanlinessRating": 3}, headers=h).status_code == 201


def test_vendor_and_rider_averages(client, customer_headers, sql):
    h = customer_headers
    for d, c in ((5, 4), (3, 2)):
        oid = _delivered(client, h, sql)
        assert client.post(f"/api/orders/{oid}/rating", json={"deliveryRating": d, "cleanlinessRating": c}, headers=h).status_code == 201
    vendors = {v["id"]: v for v in client.get("/api/vendors").get_json()}
    assert vendors["v_cc"]["cleanlinessRating"] == 3.0 and vendors["v_cc"]["cleanlinessCount"] == 2
    assert vendors["v_fc"]["cleanlinessCount"] == 0 and vendors["v_fc"].get("cleanlinessRating") is None
    assert client.get("/api/vendors/v_cc").get_json()["cleanlinessRating"] == 3.0
    rider = headers(client, "courier", "ari@sjp.ac.lk")
    stats = client.get("/api/courier/stats", headers=rider).get_json()
    assert stats["deliveryRating"] == 4.0 and stats["deliveryRatingCount"] == 2
    caf = headers(client, "cafeteria", "canteen@sjp.ac.lk")
    assert client.get("/api/cafeteria/stats?range=week", headers=caf).get_json()["cleanlinessRating"] == 3.0


def test_one_review_per_meal_per_order(client, customer_headers, sql):
    h = customer_headers
    oid = _delivered(client, h, sql)
    first = client.post("/api/menu/m_kottu/reviews", json={"rating": 5, "body": "Great", "orderId": oid}, headers=h)
    assert first.status_code == 201
    again = client.post("/api/menu/m_kottu/reviews", json={"rating": 1, "body": "Changed my mind", "orderId": oid}, headers=h)
    assert again.status_code == 409
    # A review that names an order without that meal is kept, but not linked to the order.
    other = client.post("/api/menu/m_choco/reviews", json={"rating": 4, "body": "Nice", "orderId": oid}, headers=h)
    assert other.status_code == 201
    assert sql("SELECT order_id FROM reviews WHERE item_id='m_choco' AND user_id='u_cus'") == [{"order_id": None}]
    assert sql("SELECT COUNT(*) n FROM reviews WHERE order_id=%s", (oid,))[0]["n"] == 1


# ---------------------------------------------------------------- fundraising stall admin
def test_admin_runs_stalls(client, admin_headers, customer_headers, sql):
    a = admin_headers
    listed = {s["id"]: s for s in client.get("/api/admin/stalls", headers=a).get_json()}
    assert listed["st1"]["open"] is True and listed["st1"]["raised"] == 42000
    made = client.post("/api/admin/stalls", json={"name": "Arts Society Book Fair", "faculty": "Humanities",
                                                   "cause": "Library fund", "goal": 25000, "endsOn": "2099-01-31"}, headers=a)
    assert made.status_code == 201, made.get_json()
    st = made.get_json()
    assert st["raised"] == 0 and st["open"] is True and st["endsOn"] == "2099-01-31"
    assert st["id"] in [s["id"] for s in client.get("/api/stalls").get_json()]
    # A donation shows in the stall's donation list.
    assert client.post(f"/api/stalls/{st['id']}/support", json={"amount": 300}, headers=customer_headers).status_code == 200
    [don] = client.get(f"/api/admin/stalls/{st['id']}/donations", headers=a).get_json()
    assert don["amount"] == 300 and don["userId"] == "u_cus"
    after = {s["id"]: s for s in client.get("/api/admin/stalls", headers=a).get_json()}[st["id"]]
    assert after["donationCount"] == 1 and after["donorCount"] == 1 and after["raised"] == 300
    # Closing it hides it from customers and stops contributions.
    closed = client.patch(f"/api/admin/stalls/{st['id']}", json={"active": False}, headers=a).get_json()
    assert closed["open"] is False
    assert st["id"] not in [s["id"] for s in client.get("/api/stalls").get_json()]
    res = client.post(f"/api/stalls/{st['id']}/support", json={"amount": 100}, headers=customer_headers)
    assert res.status_code == 409
    # It has money in the ledger, so it can't be deleted.
    assert client.delete(f"/api/admin/stalls/{st['id']}", headers=a).status_code == 409
    rec = client.get("/api/admin/finance/reconcile", headers=a).get_json()
    assert rec["ok"] is True, rec


def test_stall_dates_validation_and_delete(client, admin_headers, customer_headers):
    a = admin_headers
    assert client.post("/api/admin/stalls", json={"name": "X", "faculty": "Y", "cause": "Z", "goal": 0}, headers=a).status_code == 400
    assert client.post("/api/admin/stalls", json={"name": "", "faculty": "Y", "cause": "Z", "goal": 10}, headers=a).status_code == 400
    assert client.patch("/api/admin/stalls/st1", json={"endsOn": "soon"}, headers=a).status_code == 400
    assert client.patch("/api/admin/stalls/nope", json={"active": False}, headers=a).status_code == 404
    # A closing date in the past closes it.
    ended = client.patch("/api/admin/stalls/st2", json={"endsOn": "2020-01-01"}, headers=a).get_json()
    assert ended["open"] is False and ended["active"] is True
    assert client.post("/api/stalls/st2/support", json={"amount": 100}, headers=customer_headers).status_code == 409
    assert client.patch("/api/admin/stalls/st2", json={"endsOn": None}, headers=a).get_json()["open"] is True
    fresh = client.post("/api/admin/stalls", json={"name": "Typo", "faculty": "Y", "cause": "Z", "goal": 10}, headers=a).get_json()
    assert client.delete(f"/api/admin/stalls/{fresh['id']}", headers=a).get_json() == {"ok": True}
    assert fresh["id"] not in [s["id"] for s in client.get("/api/admin/stalls", headers=a).get_json()]


@pytest.mark.parametrize("path", ["/api/me/preferences", "/api/me/addresses"])
def test_customer_only(client, path):
    rider = headers(client, "courier", "ari@sjp.ac.lk")
    assert client.get(path, headers=rider).status_code == 403
