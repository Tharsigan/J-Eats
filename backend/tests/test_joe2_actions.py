"""Joe 2.0 confirmed actions: Joe prepares, the user confirms, the existing route does it, and Joe only
reports what the database shows.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from conftest import answer, ask, call, joe_ready, login


def _headers(client, role, ident, **kw):
    res = login(client, role, ident, **kw)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


TOMORROW = lambda: (datetime.now(ZoneInfo("Asia/Colombo")).date() + timedelta(days=1)).isoformat()  # noqa: E731


def _prepare_order(client, headers, fake_gemini, conv, **args):
    order = {"items": [{"item_id": "m_rolls", "quantity": 2}], "fulfillment": "pickup", "payment": "wallet",
             "date": TOMORROW(), "slot": "12:00", **args}
    fake_gemini.script(call("prepare_order", **order),
                       answer("Here is your order. Press Confirm to place it."))
    res = ask(client, headers, conv, "I want two chicken rolls tomorrow at noon, pickup, wallet")
    assert res.status_code == 200, res.get_json()
    cards = [c for c in res.get_json()["cards"] if c["kind"] == "action"]
    assert len(cards) == 1, res.get_json()
    return cards[0]


def _orders(sql):
    return sql("SELECT COUNT(*) AS n FROM orders WHERE customer_id = 'u_cus'")[0]["n"]


# ---------------------------------------------------------------- place an order
def test_order_is_prepared_not_placed_then_placed_on_confirm(client, customer_headers, fake_gemini, sql):
    before = _orders(sql)
    conv = joe_ready(client, customer_headers)
    card = _prepare_order(client, customer_headers, fake_gemini, conv)
    assert card["status"] == "proposed" and card["quote"]["ready"], card["quote"]
    assert card["quote"]["subtotal"] == 760  # 2 × 380 from the database
    assert _orders(sql) == before  # preparing changes nothing

    res = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=customer_headers)
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["status"] == "succeeded"
    order_id = body["result"]["orders"][0]["id"]
    row = sql("SELECT customer_id, status, total, pre_order, slot FROM orders WHERE id = %s", (order_id,))[0]
    assert row["customer_id"] == "u_cus" and row["status"] == "placed" and float(row["total"]) == 760
    assert row["pre_order"] and row["slot"] == "12:00"
    assert sql("SELECT qty FROM order_lines WHERE order_id = %s", (order_id,))[0]["qty"] == 2
    assert _orders(sql) == before + 1

    # Joe's verified report is in the conversation.
    msgs = client.get(f"/api/ai/conversations/{conv}", headers=customer_headers).get_json()["messages"]
    assert order_id in msgs[-1]["text"] and "placed" in msgs[-1]["text"]

    # A second click runs nothing again.
    again = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=customer_headers).get_json()
    assert again["status"] == "succeeded" and _orders(sql) == before + 1
    # Audit trail.
    assert sql("SELECT COUNT(*) AS n FROM system_logs WHERE message LIKE %s", (f"%{card['id']}%",))[0]["n"] >= 3


def test_missing_details_are_chosen_on_the_card_without_gemini(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    card = _prepare_order(client, customer_headers, fake_gemini, conv, slot=None, payment=None)
    assert not card["quote"]["ready"] and set(card["quote"]["missing"]) >= {"slot", "payment"}
    res = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=customer_headers)
    assert res.status_code == 409 and res.get_json()["code"] == "action_not_ready"

    sessions = len(fake_gemini.sessions)
    res = client.patch(f"/api/ai/actions/{card['id']}", json={"slot": "12:30", "payment": "wallet",
                                                               "quantities": {"m_rolls": 3}}, headers=customer_headers)
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["quote"]["ready"] and body["quote"]["subtotal"] == 1140
    assert len(fake_gemini.sessions) == sessions  # editing never calls Gemini


def test_stock_change_after_prepare_is_caught_on_confirm(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    card = _prepare_order(client, customer_headers, fake_gemini, conv)
    sql("UPDATE menu_items SET stock = 1 WHERE id = 'm_rolls'")
    before = _orders(sql)
    res = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=customer_headers)
    assert res.status_code == 409 and "Only 1" in res.get_json()["error"]
    assert _orders(sql) == before


def test_route_refusal_is_reported_never_success(client, customer_headers, fake_gemini, sql, monkeypatch):
    from assistant import actions

    conv = joe_ready(client, customer_headers)
    card = _prepare_order(client, customer_headers, fake_gemini, conv)
    sql("UPDATE platform_settings SET ordering_open = FALSE WHERE id = 1")
    real = actions.quote_order
    monkeypatch.setattr(actions, "quote_order", lambda u, p: {**real(u, p), "problems": [], "ready": True})
    before = _orders(sql)
    body = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=customer_headers).get_json()
    assert body["status"] == "failed"
    assert "paused" in body["result"]["message"]  # the route's own words
    assert _orders(sql) == before
    msgs = client.get(f"/api/ai/conversations/{conv}", headers=customer_headers).get_json()["messages"]
    assert "didn't go through" in msgs[-1]["text"]


def test_other_users_cannot_see_or_confirm_an_action(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    card = _prepare_order(client, customer_headers, fake_gemini, conv)
    other = _headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    for res in (client.get(f"/api/ai/actions/{card['id']}", headers=other),
                client.post(f"/api/ai/actions/{card['id']}/confirm", headers=other),
                client.patch(f"/api/ai/actions/{card['id']}", json={"slot": "13:00"}, headers=other)):
        assert res.status_code == 404
    assert client.post(f"/api/ai/actions/{card['id']}/confirm").status_code == 401


def test_expired_action_cannot_be_confirmed(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    card = _prepare_order(client, customer_headers, fake_gemini, conv)
    sql("UPDATE ai_actions SET expires_at = '2000-01-01 00:00:00' WHERE id = %s", (card["id"],))
    res = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=customer_headers)
    assert res.status_code == 409 and res.get_json()["code"] == "action_expired"


def test_cancelled_action_cannot_run(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    card = _prepare_order(client, customer_headers, fake_gemini, conv)
    assert client.post(f"/api/ai/actions/{card['id']}/cancel", headers=customer_headers).get_json()["status"] == "cancelled"
    assert client.post(f"/api/ai/actions/{card['id']}/confirm", headers=customer_headers).status_code == 409


def test_unknown_food_is_refused_at_prepare(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("prepare_order", items=[{"item_id": "m_invented", "quantity": 1}]),
                       answer("Sorry, I couldn't find that."))
    res = ask(client, customer_headers, conv, "order a unicorn burger")
    assert "error" in fake_gemini.last.tool_results[0][0]["result"]
    assert not [c for c in res.get_json()["cards"] if c["kind"] == "action"]


def test_gemini_has_no_tool_that_executes(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("confirm_action", action_id="x"), answer("No."))
    ask(client, customer_headers, conv, "confirm it for me")
    names = {t["name"] for t in fake_gemini.last.tools}
    assert not any("confirm" in n or n.startswith("create_") or n.startswith("place_") for n in names)
    assert "not available" in fake_gemini.last.tool_results[0][0]["result"]["error"]


# ---------------------------------------------------------------- cart, complaint
def test_add_to_cart_returns_server_priced_lines(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("prepare_add_to_cart", items=[{"item_id": "m_choco", "quantity": 2}]), answer("Ready."))
    res = ask(client, customer_headers, conv, "add two iced chocolates to my cart")
    card = [c for c in res.get_json()["cards"] if c["kind"] == "action"][0]
    body = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=customer_headers).get_json()
    assert body["status"] == "succeeded" and body["result"]["clientAction"] == "add_to_cart"
    line = body["result"]["lines"][0]
    assert line["itemId"] == "m_choco" and line["unitPrice"] == 450 and line["quantity"] == 2


def test_complaint_on_own_order_is_sent_and_verified(client, customer_headers, fake_gemini, sql):
    sql("UPDATE orders SET status = 'delivered' WHERE id = 'JE-1042'")
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("prepare_complaint", order_id="JE-1042", category="missing_item",
                            description="The papadum was missing from my rice and curry."), answer("Check and confirm."))
    res = ask(client, customer_headers, conv, "My JE-1042 was missing the papadum")
    card = [c for c in res.get_json()["cards"] if c["kind"] == "action"][0]
    body = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=customer_headers).get_json()
    assert body["status"] == "succeeded", body
    row = sql("SELECT customer_id, category FROM complaints WHERE id = %s", (body["result"]["complaintId"],))[0]
    assert row["customer_id"] == "u_cus" and row["category"] == "missing_item"


def test_complaint_about_someone_elses_order_is_refused(client, fake_gemini, sql):
    other = _headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    conv = joe_ready(client, other)
    fake_gemini.script(call("prepare_complaint", order_id="JE-1042", category="other", description="x" * 20),
                       answer("Not found."))
    ask(client, other, conv, "complain about JE-1042")
    assert "No order with that id" in fake_gemini.last.tool_results[0][0]["result"]["error"]


# ---------------------------------------------------------------- rider and kitchen
@pytest.fixture()
def ready_job(client, customer_headers, sql):
    caf = _headers(client, "cafeteria", "canteen@sjp.ac.lk")
    date = TOMORROW()
    slots = [s["id"] for s in client.get(f"/api/slots?date={date}", headers=customer_headers).get_json()
             if s["available"]]
    assert slots, f"No future slots available for {date}"
    res = client.post("/api/orders", json={
        "lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "delivery", "payment": "wallet",
        "destination": "Library", "slot": slots[-1], "preOrder": True, "scheduledFor": date},
        headers=customer_headers)
    assert res.status_code == 201, res.get_json()
    order = res.get_json()["orders"][0]
    sql("UPDATE orders SET pre_order = 0, scheduled_for = NULL, slot = '00:00' WHERE id = %s", (order["id"],))
    for _ in range(3):
        order = client.post(f"/api/cafeteria/orders/{order['id']}/status", json={}, headers=caf).get_json()
    assert order["status"] == "ready", order
    return sql("SELECT id FROM courier_jobs WHERE order_id = %s", (order["id"],))[0]["id"]


def test_rider_accepts_a_job_through_joe(client, fake_gemini, ready_job, sql):
    rider = _headers(client, "courier", "ari@sjp.ac.lk")
    conv = joe_ready(client, rider)
    fake_gemini.script(call("prepare_job_action", job_id=ready_job, action="accept"), answer("Confirm to accept."))
    res = ask(client, rider, conv, "accept that job")
    card = [c for c in res.get_json()["cards"] if c["kind"] == "action"][0]
    assert card["quote"]["ready"], card["quote"]
    body = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=rider).get_json()
    assert body["status"] == "succeeded", body
    row = sql("SELECT status, courier_id FROM courier_jobs WHERE id = %s", (ready_job,))[0]
    assert row["status"] == "accepted" and row["courier_id"] == "u_cou"


def test_kitchen_moves_its_own_order_one_step(client, fake_gemini, sql):
    caf = _headers(client, "cafeteria", "canteen@sjp.ac.lk")
    conv = joe_ready(client, caf)
    fake_gemini.script(call("prepare_order_step", order_id="JE-1043"), answer("Confirm to accept it."))
    res = ask(client, caf, conv, "accept JE-1043")
    card = [c for c in res.get_json()["cards"] if c["kind"] == "action"][0]
    assert card["quote"]["target"] == "accepted"
    body = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=caf).get_json()
    assert body["status"] == "succeeded", body
    assert sql("SELECT status FROM orders WHERE id = 'JE-1043'")[0]["status"] == "accepted"


def test_kitchen_cannot_touch_another_cafeterias_order(client, fake_gemini):
    caf = _headers(client, "cafeteria", "cafe@sjp.ac.lk")  # Faculty Café, not Central Canteen
    conv = joe_ready(client, caf)
    fake_gemini.script([call("prepare_order_step", order_id="JE-1043"), call("get_kitchen_order", order_id="JE-1043")],
                       answer("Not found."))
    ask(client, caf, conv, "accept JE-1043")
    assert all("error" in r["result"] for r in fake_gemini.last.tool_results[0])


# ---------------------------------------------------------------- where to deliver
def _delivery_card(client, headers, fake_gemini, **args):
    conv = joe_ready(client, headers)
    return _prepare_order(client, headers, fake_gemini, conv, fulfillment="delivery", **args)


def test_delivery_card_offers_campus_buildings_even_without_drop_off_points(client, customer_headers, fake_gemini, sql):
    sql("UPDATE campus_locations SET is_dropoff = FALSE")
    card = _delivery_card(client, customer_headers, fake_gemini)
    q = card["quote"]
    assert "destination" in q["missing"]
    names = {b["name"] for b in q["options"]["buildings"]}
    assert "Faculty of Computing" in names and len(names) > 10
    assert all(b["id"].startswith(("place:", "drop:")) for b in q["options"]["buildings"])


def test_building_choice_places_a_delivery_with_a_drop_point(client, customer_headers, fake_gemini, sql):
    card = _delivery_card(client, customer_headers, fake_gemini)
    res = client.patch(f"/api/ai/actions/{card['id']}", json={"building": "place:faculty-of-computing"},
                       headers=customer_headers)
    q = res.get_json()["quote"]
    assert res.status_code == 200 and q["ready"], q
    assert q["destination"] == "Faculty of Computing" and q["building"] == "place:faculty-of-computing"
    done = client.post(f"/api/ai/actions/{card['id']}/confirm", headers=customer_headers).get_json()
    assert done["status"] == "succeeded", done
    oid = done["result"]["orders"][0]["id"]
    row = sql("SELECT fulfillment, destination, drop_lat, drop_lng FROM orders WHERE id = %s", (oid,))[0]
    assert row["fulfillment"] == "delivery" and row["destination"] == "Faculty of Computing"
    assert row["drop_lat"] is not None and row["drop_lng"] is not None  # the rider has a point to go to


def test_current_location_on_campus_is_accepted_and_off_campus_refused(client, customer_headers, fake_gemini):
    card = _delivery_card(client, customer_headers, fake_gemini)
    url = f"/api/ai/actions/{card['id']}"
    off = client.patch(url, json={"currentLocation": {"lat": 6.9271, "lng": 79.8612}}, headers=customer_headers)
    q = off.get_json()["quote"]
    assert not q["ready"] and any("campus" in p for p in q["problems"]), q
    # A spot on a campus path (the point checkout resolves for the Faculty of Computing).
    spot = client.post("/api/campus/dropoff/resolve", json={"lat": 6.854264, "lng": 79.90489, "place": True},
                       headers=customer_headers).get_json()
    on = client.patch(url, json={"currentLocation": {"lat": spot["lat"], "lng": spot["lng"]}}, headers=customer_headers)
    q = on.get_json()["quote"]
    assert q["ready"] and q["usesCurrentLocation"] and q["destination"], q
    bad = client.patch(url, json={"currentLocation": {"lat": "x"}}, headers=customer_headers)
    assert bad.status_code in (400, 422)


def test_typed_building_name_is_matched_to_the_campus_building(client, customer_headers, fake_gemini):
    card = _delivery_card(client, customer_headers, fake_gemini, destination="faculty of computing")
    q = card["quote"]
    assert q["building"] == "place:faculty-of-computing" and q["destination"] == "Faculty of Computing", q
