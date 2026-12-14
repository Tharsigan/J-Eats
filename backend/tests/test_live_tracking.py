"""Live delivery tracking, drop-off points, rider contact, chat and the live stream.

Coordinates below are test fixtures: two campus_locations rows are given positions
taken from backend/data/campus_places.geojson (verified OSM buildings) so the
router and geofences have something real to work with.
"""
import json
import time
from datetime import timedelta

import pytest

import phone
from conftest import login

LIBRARY = (6.85255, 79.90528)     # Main Library (verified)
CHEMISTRY = (6.85510, 79.90519)   # Department of Chemistry (verified)
FAR_AWAY = (6.9271, 79.8612)      # Colombo Fort: not on campus


def headers(client, role, ident):
    res = login(client, role, ident)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


@pytest.fixture()
def rider(client):
    return headers(client, "courier", "ari@sjp.ac.lk")


@pytest.fixture()
def rider2(client):
    return headers(client, "courier", "dilan.rider@sjp.ac.lk")


@pytest.fixture()
def caf(client):
    return headers(client, "cafeteria", "canteen@sjp.ac.lk")


@pytest.fixture()
def geo(sql):
    """Central Canteen at the library, 'Library steps' turned into a drop-off point at Chemistry."""
    sql("UPDATE campus_locations SET lat=%s, lng=%s, geo_source='osm' WHERE id='p1'", LIBRARY)
    sql("UPDATE campus_locations SET lat=%s, lng=%s, is_dropoff=TRUE, geo_source='osm' WHERE id='p4'", CHEMISTRY)


def place(client, customer_headers, **extra):
    body = {"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "delivery", "payment": "wallet",
            "destination": "Library", "slot": "12:30", "notes": "ring twice", **extra}
    res = client.post("/api/orders", json=body, headers=customer_headers)
    assert res.status_code in (200, 201), res.get_json()
    return res.get_json()["orders"][0]


def step(client, caf, oid, times=1):
    order = None
    for _ in range(times):
        order = client.post(f"/api/cafeteria/orders/{oid}/status", json={}, headers=caf).get_json()
    return order


def fix(lat, lng, acc=10, t=None, **kw):
    return {"lat": lat, "lng": lng, "accuracy": acc, "t": t or int(time.time() * 1000), **kw}


def consent(sql):
    return sql("SELECT tracking_consent_version v FROM platform_settings WHERE id=1")[0]["v"]


@pytest.fixture()
def accepted(client, customer_headers, caf, rider, geo):
    order = place(client, customer_headers, dropLocationId="p4", dropNote="by the steps")
    order = step(client, caf, order["id"], 2)  # accepted -> preparing: the job opens (early dispatch)
    assert order["status"] == "preparing" and order["jobId"]
    res = client.post(f"/api/courier/jobs/{order['jobId']}/accept", headers=rider)
    assert res.status_code == 200, res.get_json()
    return order


# ------------------------------------------------------------------ units
def test_phone_numbers_are_sri_lankan_mobiles_in_e164():
    for raw in ("0771234567", "771234567", "94771234567", "+94 77 123 4567", "(077) 123-4567", "0094771234567"):
        assert phone.normalize(raw) == "+94771234567"
    for raw in ("", None, "0112345678", "+447700900123", "07712345", "abc"):
        assert phone.normalize(raw) is None
    assert phone.masked("+94771234567").endswith("67") and "1234" not in phone.masked("+94771234567")


def test_router_follows_campus_paths(app):
    import campus_geo
    with app.app_context():
        c = campus_geo.campus()
        r = c.route(LIBRARY, CHEMISTRY, "walk")
        assert r and r["distanceM"] > 250  # longer than the straight line (~280 m) is fine; never shorter
        assert r["distanceM"] < 1500
        assert c.on_campus(*LIBRARY) and not c.on_campus(*FAR_AWAY)


# ------------------------------------------------------------------ campus data
def test_campus_geo_is_public_and_only_verified(client, geo):
    res = client.get("/api/campus/geo")
    assert res.status_code == 200
    body = json.dumps(res.get_json())
    assert "Library steps" in body
    for secret in ("phone", "customer", "email"):
        assert secret not in body.lower()


def test_pin_resolves_to_the_nearest_dropoff_or_is_refused(client, customer_headers, geo):
    ok = client.post("/api/campus/dropoff/resolve", json={"lat": CHEMISTRY[0] + 0.0001, "lng": CHEMISTRY[1]},
                     headers=customer_headers)
    assert ok.status_code == 200 and ok.get_json()["locationId"] == "p4" and ok.get_json()["kind"] == "dropoff"
    far = client.post("/api/campus/dropoff/resolve", json={"lat": FAR_AWAY[0], "lng": FAR_AWAY[1]}, headers=customer_headers)
    assert far.status_code == 422 and far.get_json()["code"] == "outside_campus"


def test_a_pin_away_from_dropoff_points_lands_on_the_nearest_path(client, customer_headers, geo):
    """Current location or a spot set on the map: moved onto a campus path a rider can use."""
    res = client.post("/api/campus/dropoff/resolve", json={"lat": LIBRARY[0] + 0.0002, "lng": LIBRARY[1]},
                      headers=customer_headers)
    body = res.get_json()
    assert res.status_code == 200 and body["kind"] == "pin" and body["locationId"] is None
    assert body["movedM"] <= 60 and body["name"]


def test_order_with_a_pin_stores_the_resolved_point_not_the_raw_one(client, customer_headers, sql, geo):
    raw = {"lat": LIBRARY[0] + 0.0002, "lng": LIBRARY[1]}
    order = place(client, customer_headers, dropPin=raw, dropNote="blue door")
    row = sql("SELECT drop_location_id, drop_lat, drop_lng, drop_note FROM orders WHERE id=%s", (order["id"],))[0]
    resolved = client.post("/api/campus/dropoff/resolve", json=raw, headers=customer_headers).get_json()
    assert row["drop_location_id"] is None and row["drop_note"] == "blue door"
    assert float(row["drop_lat"]) == pytest.approx(resolved["lat"]) and float(row["drop_lng"]) == pytest.approx(resolved["lng"])
    off = client.post("/api/orders", json={"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "delivery",
                                           "payment": "wallet", "destination": "Home", "slot": "12:30",
                                           "dropPin": {"lat": FAR_AWAY[0], "lng": FAR_AWAY[1]}}, headers=customer_headers)
    assert off.status_code == 422 and off.get_json()["code"] == "outside_campus"


# ------------------------------------------------------------------ dispatch
def test_order_keeps_the_dropoff_and_the_job_gets_a_real_distance(client, customer_headers, caf, sql, geo):
    order = place(client, customer_headers, dropLocationId="p4")
    assert order["dropoff"]["locationId"] == "p4"
    step(client, caf, order["id"], 2)
    job = sql("SELECT distance_m, route_distance_m FROM courier_jobs WHERE order_id=%s", (order["id"],))[0]
    assert job["distance_m"] > 250 and job["distance_m"] == job["route_distance_m"]


def test_without_verified_coordinates_the_distance_is_unknown_not_invented(client, customer_headers, caf, sql):
    order = place(client, customer_headers)
    step(client, caf, order["id"], 2)
    assert sql("SELECT distance_m FROM courier_jobs WHERE order_id=%s", (order["id"],)) == [{"distance_m": 0}]


def test_unknown_dropoff_is_refused(client, customer_headers, geo):
    res = client.post("/api/orders", json={"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "delivery",
                                           "payment": "wallet", "destination": "Library", "slot": "12:30",
                                           "dropLocationId": "p5"}, headers=customer_headers)
    assert res.status_code == 400


def test_job_opens_while_preparing_but_pickup_waits_for_ready(client, rider, caf, accepted):
    res = client.post(f"/api/courier/jobs/{accepted['jobId']}/pickup", headers=rider)
    assert res.status_code == 409 and "ready" in res.get_json()["error"]
    step(client, caf, accepted["id"])
    assert client.post(f"/api/courier/jobs/{accepted['jobId']}/pickup", headers=rider).status_code == 200


def test_job_open_status_ready_keeps_the_old_timing(client, customer_headers, caf, sql):
    sql("UPDATE platform_settings SET job_open_status='ready' WHERE id=1")
    order = place(client, customer_headers)
    step(client, caf, order["id"], 2)
    assert sql("SELECT COUNT(*) n FROM courier_jobs WHERE order_id=%s", (order["id"],))[0]["n"] == 0
    step(client, caf, order["id"])
    assert sql("SELECT COUNT(*) n FROM courier_jobs WHERE order_id=%s", (order["id"],))[0]["n"] == 1


def test_rider_needs_a_phone_number_to_accept(client, customer_headers, caf, rider, sql):
    sql("UPDATE users SET phone=NULL WHERE id='u_cou'")
    order = step(client, caf, place(client, customer_headers)["id"], 2)
    res = client.post(f"/api/courier/jobs/{order['jobId']}/accept", headers=rider)
    assert res.status_code == 409 and res.get_json()["code"] == "phone_required"
    # Riders can't remove their number either.
    assert client.patch("/api/auth/me", json={"phone": ""}, headers=rider).status_code == 400
    assert client.patch("/api/auth/me", json={"phone": "077 765 4321"}, headers=rider).get_json()["phone"] == "+94777654321"
    assert client.post(f"/api/courier/jobs/{order['jobId']}/accept", headers=rider).status_code == 200


def test_rider_can_release_before_pickup_and_loses_access(client, rider, rider2, sql, accepted):
    jid, oid = accepted["jobId"], accepted["id"]
    assert client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)},
                       headers=rider).status_code == 200
    client.post(f"/api/orders/{oid}/messages", json={"body": "On my way"}, headers=rider)
    assert client.post(f"/api/courier/jobs/{jid}/release", headers=rider).get_json() == {"ok": True}
    assert sql("SELECT status, courier_id FROM courier_jobs WHERE id=%s", (jid,)) == [{"status": "open", "courier_id": None}]
    assert sql("SELECT status, end_reason FROM tracking_sessions WHERE order_id=%s", (oid,))[0]["status"] == "ended"
    assert client.get(f"/api/courier/jobs/{jid}/tracking", headers=rider).status_code == 404
    assert client.get(f"/api/orders/{oid}/messages", headers=rider).status_code == 404
    # The next rider starts a fresh conversation (only the neutral system line).
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider2).status_code == 200
    msgs = client.get(f"/api/orders/{oid}/messages", headers=rider2).get_json()["messages"]
    assert [m["senderRole"] for m in msgs] == ["system"]


def test_release_after_pickup_is_refused(client, rider, caf, accepted):
    step(client, caf, accepted["id"])
    client.post(f"/api/courier/jobs/{accepted['jobId']}/pickup", headers=rider)
    assert client.post(f"/api/courier/jobs/{accepted['jobId']}/release", headers=rider).status_code == 409


# ------------------------------------------------------------------ tracking
def test_tracking_needs_consent_and_only_the_current_rider(client, rider, rider2, customer_headers, sql, accepted):
    jid = accepted["jobId"]
    bad = client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": "old"}, headers=rider)
    assert bad.status_code == 409 and bad.get_json()["code"] == "stale_consent"
    assert client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)},
                       headers=rider2).status_code == 404
    ok = client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)}, headers=rider)
    assert ok.status_code == 200 and ok.get_json()["stage"] == "to_pickup"
    again = client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)}, headers=rider)
    assert again.get_json()["sessionId"] == ok.get_json()["sessionId"]  # idempotent


def test_positions_reach_the_customer_only_when_on_campus_and_fresh(client, rider, customer_headers, caf, sql, accepted):
    jid, oid = accepted["jobId"], accepted["id"]
    client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)}, headers=rider)
    res = client.post(f"/api/courier/jobs/{jid}/tracking/locations", json={"fixes": [fix(*LIBRARY)]}, headers=rider)
    assert res.status_code == 200 and res.get_json()["accepted"] == 1
    view = client.get(f"/api/orders/{oid}/tracking", headers=customer_headers).get_json()
    assert view["riderPosition"]["lat"] == pytest.approx(LIBRARY[0]) and view["gpsState"] == "live"
    # Off campus: the marker disappears instead of showing where the rider is.
    later = int(time.time() * 1000) + 5000
    client.post(f"/api/courier/jobs/{jid}/tracking/locations", json={"fixes": [fix(*FAR_AWAY, t=later)]}, headers=rider)
    assert client.get(f"/api/orders/{oid}/tracking", headers=customer_headers).get_json()["riderPosition"] is None
    # A fix two minutes stale (by the server's clock) never moves the marker.
    old = later - 10 * 60 * 1000
    out = client.post(f"/api/courier/jobs/{jid}/tracking/locations", json={"fixes": [fix(*LIBRARY, t=old)]},
                      headers=rider).get_json()
    assert out["accepted"] == 0
    # Somebody else's order: 404, never 403.
    other = headers(client, "customer", "kavi.demo@example.edu") if sql(
        "SELECT 1 FROM users WHERE email='kavi.demo@example.edu'") else None
    if other:
        assert client.get(f"/api/orders/{oid}/tracking", headers=other).status_code == 404


def test_bad_batches_are_refused(client, rider, sql, accepted):
    jid = accepted["jobId"]
    client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)}, headers=rider)
    url = f"/api/courier/jobs/{jid}/tracking/locations"
    assert client.post(url, json={"fixes": []}, headers=rider).status_code == 400
    assert client.post(url, json={"fixes": [fix(*LIBRARY)] * 11}, headers=rider).status_code == 400
    assert client.post(url, json={"fixes": [{"lat": 200, "lng": 0, "accuracy": 5, "t": 1}]}, headers=rider).status_code == 400


def test_cafeteria_sees_arrivals_but_never_the_destination(client, rider, caf, sql, accepted):
    jid = accepted["jobId"]
    client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)}, headers=rider)
    client.post(f"/api/courier/jobs/{jid}/tracking/locations", json={"fixes": [fix(*LIBRARY)]}, headers=rider)
    res = client.get("/api/cafeteria/riders/approaching", headers=caf)
    assert res.status_code == 200
    text = json.dumps(res.get_json())
    assert accepted["id"] in text
    assert "dropoff" not in text.lower() and "by the steps" not in text and str(CHEMISTRY[0]) not in text


def test_gps_never_completes_or_pays(client, rider, customer_headers, caf, sql, accepted):
    """INV-1: arriving (by GPS or by the button) changes nothing about the order or money."""
    jid, oid = accepted["jobId"], accepted["id"]
    step(client, caf, oid)
    client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider)
    client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)}, headers=rider)
    money_before = sql("SELECT user_id, balance FROM wallets ORDER BY user_id")
    t0 = int(time.time() * 1000)
    for i in range(4):
        client.post(f"/api/courier/jobs/{jid}/tracking/locations",
                    json={"fixes": [fix(*CHEMISTRY, t=t0 + i * 3000)]}, headers=rider)
    client.post(f"/api/courier/jobs/{jid}/tracking/arrived", json={"lat": CHEMISTRY[0], "lng": CHEMISTRY[1], "accuracy": 8},
                headers=rider)
    order = sql("SELECT status, payment_status FROM orders WHERE id=%s", (oid,))[0]
    assert order["status"] == "out_for_delivery"
    assert sql("SELECT user_id, balance FROM wallets ORDER BY user_id") == money_before
    # Only the handover code completes it.
    assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": "0000x"}, headers=rider).status_code != 200
    code = sql("SELECT handover_code FROM orders WHERE id=%s", (oid,))[0]["handover_code"]
    assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": code}, headers=rider).status_code == 200
    assert sql("SELECT status FROM tracking_sessions WHERE order_id=%s", (oid,))[0]["status"] == "ended"
    assert sql("SELECT last_lat FROM tracking_sessions WHERE order_id=%s", (oid,)) == [{"last_lat": None}]


def test_rider_contact_is_the_current_riders_number_and_logged(client, customer_headers, sql, accepted):
    res = client.get(f"/api/orders/{accepted['id']}/rider-contact", headers=customer_headers)
    assert res.status_code == 200 and res.get_json()["phone"] == "+94770000001"
    assert sql("SELECT COUNT(*) n FROM system_logs WHERE message LIKE %s", (f"%rider phone for {accepted['id']}%",))[0]["n"] == 1
    assert "+94770000001" not in sql("SELECT message FROM system_logs WHERE message LIKE %s",
                                     (f"%rider phone for {accepted['id']}%",))[0]["message"]


def test_customer_can_change_the_dropoff_before_pickup(client, customer_headers, sql, geo, accepted):
    sql("INSERT INTO campus_locations (id, name, kind, x, y, lat, lng, is_dropoff) VALUES "
        "('dz_lib', 'Library entrance', 'pickup', 0, 0, %s, %s, TRUE)", LIBRARY)
    res = client.put(f"/api/orders/{accepted['id']}/dropoff", json={"dropLocationId": "dz_lib"}, headers=customer_headers)
    assert res.status_code == 200
    row = sql("SELECT drop_location_id, destination FROM orders WHERE id=%s", (accepted["id"],))[0]
    assert row == {"drop_location_id": "dz_lib", "destination": "Library entrance"}


# ------------------------------------------------------------------ chat
def test_chat_between_customer_and_current_rider(client, customer_headers, rider, rider2, sql, accepted):
    oid = accepted["id"]
    url = f"/api/orders/{oid}/messages"
    sent = client.post(url, json={"body": "I'm at the gate", "clientId": "abc12345", "kind": "quick"}, headers=customer_headers)
    assert sent.status_code == 201 and sent.get_json()["kind"] == "quick"
    again = client.post(url, json={"body": "I'm at the gate", "clientId": "abc12345"}, headers=customer_headers)
    assert again.status_code == 200 and again.get_json()["id"] == sent.get_json()["id"]  # retried send, one message
    seen = client.get(url, headers=rider).get_json()
    assert [m["body"] for m in seen["messages"]] == ["I'm at the gate"] and seen["unread"] == 1
    client.post(f"{url}/read", json={"lastReadId": sent.get_json()["id"]}, headers=rider)
    assert client.get(url, headers=customer_headers).get_json()["otherLastReadId"] == sent.get_json()["id"]
    assert client.get(url, headers=rider2).status_code == 404


def test_chat_refuses_handover_codes_cards_and_passwords(client, customer_headers, sql, accepted):
    code = sql("SELECT handover_code FROM orders WHERE id=%s", (accepted["id"],))[0]["handover_code"]
    url = f"/api/orders/{accepted['id']}/messages"
    for body in (f"the code is {code}", "card 4111 1111 1111 1111", "my password is hunter22"):
        res = client.post(url, json={"body": body}, headers=customer_headers)
        assert res.status_code == 422 and res.get_json()["code"] == "sensitive_content", body
    assert client.post(url, json={"body": "x" * 501}, headers=customer_headers).status_code == 400


def test_chat_closed_until_a_rider_accepts(client, customer_headers, caf, geo):
    order = place(client, customer_headers)
    res = client.post(f"/api/orders/{order['id']}/messages", json={"body": "hello"}, headers=customer_headers)
    assert res.status_code == 409 and res.get_json()["code"] == "conversation_closed"


# ------------------------------------------------------------------ live stream
def _read_stream(res, limit=40):
    events, buf = [], ""
    for chunk in res.response:
        buf += chunk.decode() if isinstance(chunk, bytes) else chunk
        while "\n\n" in buf:
            block, buf = buf.split("\n\n", 1)
            name = next((l[7:] for l in block.splitlines() if l.startswith("event: ")), None)
            data = next((l[6:] for l in block.splitlines() if l.startswith("data: ")), None)
            if name:
                events.append((name, json.loads(data) if data else None))
                if name == "bye" or len(events) >= limit:
                    return events
    return events


def test_live_stream_sends_my_order_and_tickets_are_single_use(app, client, customer_headers, rider, sql, accepted):
    app.config["NOTIFY_STREAM_SECONDS"] = 1
    oid = accepted["id"]
    t = client.post("/api/live/ticket", json={"orderIds": [oid, "JE-NOPE"]}, headers=customer_headers).get_json()
    assert t["orderIds"] == [oid]
    res = client.get(f"/api/live?ticket={t['ticket']}")
    assert res.status_code == 200 and res.mimetype == "text/event-stream"
    events = _read_stream(res)
    names = [n for n, _ in events]
    assert names[0] == "hello" and "notifications" in names and names[-1] == "bye"
    snap = next(d for n, d in events if n == "tracking.snapshot")
    assert snap["orderId"] == oid and "sessionId" not in {k for k, v in snap.items() if v}
    assert client.get(f"/api/live?ticket={t['ticket']}").status_code == 401  # used once already
    assert client.get("/api/live?ticket=nonsense").status_code == 401


def test_live_ticket_drops_orders_that_arent_mine(client, rider2, accepted):
    t = client.post("/api/live/ticket", json={"orderIds": [accepted["id"]]}, headers=rider2).get_json()
    assert t["orderIds"] == []


# ------------------------------------------------------------------ background
def test_no_rider_alert_once_after_ten_minutes(app, client, customer_headers, caf, sql):
    import background
    from common import utcnow
    order = step(client, caf, place(client, customer_headers)["id"], 3)
    assert order["status"] == "ready"
    with app.app_context():
        assert background.run_once(utcnow() + timedelta(minutes=5))["noRider"] == []
        assert background.run_once(utcnow() + timedelta(minutes=11))["noRider"] == [order["jobId"]]
        assert background.run_once(utcnow() + timedelta(minutes=12))["noRider"] == []
    assert sql("SELECT COUNT(*) n FROM notifications WHERE type='no_rider_alert'")[0]["n"] == 1


def test_rider_waiting_for_the_kitchen_is_not_released(app, sql, accepted):
    import background
    from common import utcnow
    with app.app_context():
        assert background.run_once(utcnow() + timedelta(minutes=40))["reopened"] == []
    assert sql("SELECT status FROM courier_jobs WHERE id=%s", (accepted["jobId"],)) == [{"status": "accepted"}]


def test_retention_deletes_old_points(app, client, rider, sql, accepted):
    import background
    from common import utcnow
    jid = accepted["jobId"]
    client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)}, headers=rider)
    client.post(f"/api/courier/jobs/{jid}/tracking/locations", json={"fixes": [fix(*LIBRARY)]}, headers=rider)
    assert sql("SELECT COUNT(*) n FROM tracking_points")[0]["n"] >= 1
    with app.app_context():
        out = background.run_once(utcnow() + timedelta(days=8))["trackingRetention"]
    assert out["points"] >= 1 and sql("SELECT COUNT(*) n FROM tracking_points")[0]["n"] == 0


def test_a_searched_building_resolves_to_the_path_beside_it(client, customer_headers, geo):
    botany = {"lat": 6.85455, "lng": 79.90436}  # building centre (verified), away from mapped paths
    res = client.post("/api/campus/dropoff/resolve", json={**botany, "place": True}, headers=customer_headers)
    assert res.status_code == 200 and res.get_json()["kind"] == "pin" and res.get_json()["movedM"] <= 150


def test_static_campus_map_for_the_demo_is_up_to_date():
    """public/campus-geo.json (the browser demo's campus map) is exactly what the export writes,
    and holds only verified places: re-run `python campus_geo.py --export-public ../public/campus-geo.json`."""
    from pathlib import Path

    import campus_geo

    path = Path(__file__).resolve().parents[2] / "public" / "campus-geo.json"
    assert json.loads(path.read_text(encoding="utf-8")) == json.loads(json.dumps(campus_geo.static_geo()))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["dropoffs"] == []
    assert all(loc["verified"] and loc["entrance"] for loc in data["locations"])
    names = {loc["name"] for loc in data["locations"]}
    assert not names & set(data["unverifiedPlaces"])


# ------------------------------------------------------------------ the map everyone sees
def test_every_campus_map_place_has_a_label_including_torch_and_hostels(client):
    labels = {l["name"]: l for l in client.get("/api/campus/geo").get_json()["labels"]}
    for name in ("Torch", "Piyarathana Hostel", "Soratha Girls Hostel", "Darmapala Girls Hostel", "Open Canteen", "Main Library"):
        assert name in labels, name
    assert labels["Main Library"]["source"] == "osm"
    assert labels["Torch"]["source"] == "campus_map"        # its spot on the university's campus map
    assert labels["Open Canteen"]["vendorId"] == "v_open"
    assert len(labels) == 41


def test_a_canteen_without_a_database_point_uses_its_campus_map_spot():
    import tracking

    t = tracking.targets(lambda *a, **k: None, {"vendor_id": "v_open", "drop_lat": CHEMISTRY[0], "drop_lng": CHEMISTRY[1]})
    assert t["pickupFromMap"] is True
    assert t["pickupPoint"] == t["pickupShown"] == pytest.approx((6.853385, 79.904241))
    leg = tracking.next_leg(t, "walk")
    assert leg and leg["distanceM"] > 100


def test_before_pickup_customer_and_rider_see_the_whole_trip(client, rider, customer_headers, caf, sql, accepted):
    jid, oid = accepted["jobId"], accepted["id"]
    cust = client.get(f"/api/orders/{oid}/tracking", headers=customer_headers).get_json()
    assert cust["pickup"]["lat"] == pytest.approx(LIBRARY[0])
    assert cust["nextRoute"] and cust["nextRoute"]["coordinates"][-1] == pytest.approx([CHEMISTRY[1], CHEMISTRY[0]], abs=1e-5)
    mine = client.get(f"/api/courier/jobs/{jid}/tracking", headers=rider).get_json()
    assert mine["nextRoute"] and mine["pickup"]["name"]
    # The canteen sees the rider coming while they head to its counter.
    client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)}, headers=rider)
    client.post(f"/api/courier/jobs/{jid}/tracking/locations", json={"fixes": [fix(*CHEMISTRY)]}, headers=rider)
    arriving = client.get("/api/cafeteria/riders/approaching", headers=caf).get_json()
    me = next(v for v in arriving if v["orderId"] == oid)
    assert me["riderPosition"]["lat"] == pytest.approx(CHEMISTRY[0]) and me["pickup"]["lat"] == pytest.approx(LIBRARY[0])
    assert "nextRoute" not in me and "route" not in me


def test_eta_uses_the_riders_live_position_and_milestones(client, rider, customer_headers, sql, accepted):
    """Phase 6: once the assigned rider shares a fresh position on the way to the canteen, the
    customer's ETA uses it (rider travels while the kitchen cooks) and lists each milestone."""
    jid, oid = accepted["jobId"], accepted["id"]
    before = [o for o in client.get("/api/orders/live", headers=customer_headers).get_json()["orders"] if o["orderId"] == oid][0]
    assert before["eta"]["riderAssigned"] is True and before["eta"]["readyAt"] and before["eta"]["pickupAt"]
    assert client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": consent(sql)},
                       headers=rider).status_code == 200
    res = client.post(f"/api/courier/jobs/{jid}/tracking/locations", json={"fixes": [fix(*CHEMISTRY)]}, headers=rider)
    assert res.status_code == 200, res.get_json()
    s = sql("SELECT stage, remaining_m FROM tracking_sessions WHERE order_id=%s", (oid,))[0]
    eta = [o for o in client.get("/api/orders/live", headers=customer_headers).get_json()["orders"] if o["orderId"] == oid][0]["eta"]
    assert eta["arriveAt"] >= eta["pickupAt"] >= eta["readyAt"]
    if s["stage"] == "to_pickup" and s["remaining_m"]:
        # The pickup can't be earlier than the rider's own trip to the counter.
        from datetime import datetime
        pick = datetime.fromisoformat(eta["pickupAt"].rstrip("Z"))
        assert (pick - datetime.utcnow()).total_seconds() >= (s["remaining_m"] / 78) * 60 - 90


def test_place_names_count_places_from_the_campus_map_too():
    """A spot beside the New FMSC Building is named after it, not after Bandaranayake Hall 150 m away
    (the only verified place nearby). Places placed from the campus map count for names."""
    import campus_geo
    assert campus_geo.nearest_place_name(6.85296, 79.90343) == "New FMSC Building"
    assert campus_geo.nearest_place_name(6.85253, 79.90197) == "Bandaranayake Hall (BASHA)"
