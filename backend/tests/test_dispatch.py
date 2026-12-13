"""Automatic rider assignment (dispatch.py, migration 027).

Riders share their location while online (POST /api/courier/presence). When the kitchen starts a
delivery order, the nearest eligible rider gets it as a personal offer; a decline, a timeout or going
offline passes it on; with nobody eligible the job is on the open board as before. Admins can assign
by hand.
"""
from datetime import timedelta

import pymysql
import pytest

from conftest import login

LIBRARY = (6.85255, 79.90528)      # Main Library (verified): the canteen's entrance in these tests
NEAR_LIBRARY = (6.85270, 79.90535)
CHEMISTRY = (6.85510, 79.90519)    # about 280 m north
FAR_AWAY = (6.9271, 79.8612)       # Colombo Fort: not on campus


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


@pytest.fixture(autouse=True)
def geo(fresh_db, sql):
    sql("UPDATE campus_locations SET lat=%s, lng=%s, geo_source='osm' WHERE id='p1'", LIBRARY)
    sql("UPDATE campus_locations SET lat=%s, lng=%s, is_dropoff=TRUE, geo_source='osm' WHERE id='p4'", CHEMISTRY)


def here(client, who, point, acc=10):
    return client.post("/api/courier/presence", json={"lat": point[0], "lng": point[1], "accuracy": acc}, headers=who)


def preparing_order(client, customer_headers, caf):
    res = client.post("/api/orders", json={
        "lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "delivery", "payment": "wallet",
        "destination": "Library", "slot": "12:30", "notes": "", "dropLocationId": "p4"}, headers=customer_headers)
    assert res.status_code in (200, 201), res.get_json()
    order = res.get_json()["orders"][0]
    for _ in range(2):  # accepted -> preparing: the job opens (early dispatch)
        order = client.post(f"/api/cafeteria/orders/{order['id']}/status", json={}, headers=caf).get_json()
    assert order["status"] == "preparing" and order["jobId"]
    return order


def job_row(sql, jid):
    return sql("SELECT * FROM courier_jobs WHERE id=%s", (jid,))[0]


def visible(client, who):
    return [j["id"] for j in client.get("/api/courier/jobs", headers=who).get_json() if j["status"] == "open"]


def test_without_locations_the_job_goes_to_the_board_as_before(client, customer_headers, caf, rider, rider2, sql):
    before = sql("SELECT COUNT(*) n FROM notifications WHERE role='courier' AND type='job_new'")[0]["n"]
    order = preparing_order(client, customer_headers, caf)
    row = job_row(sql, order["jobId"])
    assert row["offered_to"] is None and row["offer_count"] == 0
    assert visible(client, rider) == [order["jobId"]] and visible(client, rider2) == [order["jobId"]]
    assert sql("SELECT COUNT(*) n FROM notifications WHERE role='courier' AND type='job_new'")[0]["n"] == before + 1


def test_nearest_rider_gets_the_offer_and_only_they_see_it(client, customer_headers, caf, rider, rider2, sql):
    assert here(client, rider, CHEMISTRY).get_json() == {"used": True}
    assert here(client, rider2, NEAR_LIBRARY).get_json() == {"used": True}
    before = sql("SELECT COUNT(*) n FROM notifications WHERE role='courier' AND type='job_new'")[0]["n"]
    order = preparing_order(client, customer_headers, caf)
    jid = order["jobId"]
    row = job_row(sql, jid)
    assert row["offered_to"] == "u_cou_2" and row["offer_count"] == 1 and row["offer_expires_at"]
    # Only the offered rider sees it, with the deadline; nobody is told on the broadcast channel.
    [mine] = [j for j in client.get("/api/courier/jobs", headers=rider2).get_json() if j["id"] == jid]
    assert mine["offeredTo"] == "u_cou_2" and mine["offerExpiresAt"]
    assert visible(client, rider) == []
    assert sql("SELECT COUNT(*) n FROM notifications WHERE role='courier' AND type='job_new'")[0]["n"] == before
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cou_2' AND type='job_offer'")[0]["n"] == 1
    # The other rider can't take it while the offer runs.
    res = client.post(f"/api/courier/jobs/{jid}/accept", headers=rider)
    assert res.status_code == 409 and "offered to another rider" in res.get_json()["error"]
    # The offered rider accepts: assigned, offer cleared, customer and cafeteria told.
    res = client.post(f"/api/courier/jobs/{jid}/accept", headers=rider2)
    assert res.status_code == 200 and res.get_json()["courierId"] == "u_cou_2"
    row = job_row(sql, jid)
    assert row["status"] == "accepted" and row["offered_to"] is None and row["live_offer_courier"] is None
    assert sql("SELECT response FROM job_offers WHERE job_id=%s ORDER BY id", (jid,)) == [
        {"response": "offered"}, {"response": "accepted"}]
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND type='rider_assigned'")[0]["n"] == 1


def test_decline_passes_the_offer_to_the_next_rider_then_the_board(client, customer_headers, caf, rider, rider2, sql):
    here(client, rider, CHEMISTRY)
    here(client, rider2, NEAR_LIBRARY)
    jid = preparing_order(client, customer_headers, caf)["jobId"]
    assert client.post(f"/api/courier/jobs/{jid}/decline", headers=rider2).status_code == 200
    assert job_row(sql, jid)["offered_to"] == "u_cou" and visible(client, rider) == [jid]
    assert client.post(f"/api/courier/jobs/{jid}/decline", headers=rider).status_code == 200
    row = job_row(sql, jid)
    assert row["offered_to"] is None and row["offer_count"] == 2
    # Nobody left: it's announced on the board (and neither rider who declined sees it again).
    assert sql("SELECT COUNT(*) n FROM notifications WHERE role='courier' AND type='job_available' AND body LIKE '%%Library%%'")[0]["n"] >= 1
    assert visible(client, rider) == [] and visible(client, rider2) == []
    assert [r["response"] for r in sql("SELECT response FROM job_offers WHERE job_id=%s ORDER BY id", (jid,))] == [
        "offered", "declined", "offered", "declined"]


def test_an_unanswered_offer_expires_and_moves_on(app, client, customer_headers, caf, rider, rider2, sql):
    here(client, rider, CHEMISTRY)
    here(client, rider2, NEAR_LIBRARY)
    jid = preparing_order(client, customer_headers, caf)["jobId"]
    sql("UPDATE courier_jobs SET offer_expires_at = UTC_TIMESTAMP() - INTERVAL 1 SECOND WHERE id=%s", (jid,))
    with app.app_context():
        import background
        out = background.run_once()
    assert out["offersExpired"] == [jid]
    assert job_row(sql, jid)["offered_to"] == "u_cou"
    assert [r["response"] for r in sql("SELECT response FROM job_offers WHERE job_id=%s ORDER BY id", (jid,))] == [
        "offered", "expired", "offered"]
    # The rider who let it expire may still take it from the board later, but isn't offered it again.
    sql("UPDATE courier_jobs SET offer_expires_at = UTC_TIMESTAMP() - INTERVAL 1 SECOND WHERE id=%s", (jid,))
    assert visible(client, rider2) == [jid]  # a read sweeps the expired offer: on the board now
    assert job_row(sql, jid)["offered_to"] is None


def test_max_offers_then_board(client, customer_headers, caf, rider, rider2, sql, admin_headers):
    assert client.put("/api/admin/dispatch/settings", json={"maxOffers": 1}, headers=admin_headers).status_code == 200
    here(client, rider, CHEMISTRY)
    here(client, rider2, NEAR_LIBRARY)
    jid = preparing_order(client, customer_headers, caf)["jobId"]
    client.post(f"/api/courier/jobs/{jid}/decline", headers=rider2)
    assert job_row(sql, jid)["offered_to"] is None and visible(client, rider) == [jid]


def test_stale_offline_busy_and_far_riders_are_skipped(client, customer_headers, caf, rider, rider2, sql, admin_headers):
    # "busy" = at the admin's delivery limit; one at a time here (riders may hold up to 10 by default).
    sql("UPDATE platform_settings SET max_active_jobs_per_rider = 1")
    here(client, rider, NEAR_LIBRARY)
    here(client, rider2, CHEMISTRY)
    sql("UPDATE rider_presence SET received_at = UTC_TIMESTAMP() - INTERVAL 10 MINUTE WHERE courier_id='u_cou'")
    jid = preparing_order(client, customer_headers, caf)["jobId"]
    assert job_row(sql, jid)["offered_to"] == "u_cou_2"  # the nearer rider's location is stale
    cand = {c["courierId"]: c for c in client.get(f"/api/admin/jobs/{jid}/candidates", headers=admin_headers).get_json()}
    assert cand["u_cou"]["reason"] == "stale_location" and cand["u_cou"]["eligible"] is False
    assert cand["u_cou_2"]["reason"] == "offered_now" and cand["u_cou_2"]["distanceM"] > 0
    # Radius: a tiny radius leaves nobody, so the next job goes to the board.
    client.post(f"/api/courier/jobs/{jid}/accept", headers=rider2)  # rider2 is now busy
    here(client, rider, NEAR_LIBRARY)
    assert client.put("/api/admin/dispatch/settings", json={"radiusM": 100}, headers=admin_headers).status_code == 200
    sql("UPDATE rider_presence SET lat=%s, lng=%s WHERE courier_id='u_cou'", CHEMISTRY)
    jid2 = preparing_order(client, customer_headers, caf)["jobId"]
    assert job_row(sql, jid2)["offered_to"] is None
    cand = {c["courierId"]: c for c in client.get(f"/api/admin/jobs/{jid2}/candidates", headers=admin_headers).get_json()}
    assert cand["u_cou"]["reason"] == "too_far" and cand["u_cou_2"]["reason"] == "busy"


def test_going_offline_forgets_the_location_and_passes_the_offer_on(client, customer_headers, caf, rider, rider2, sql):
    here(client, rider, CHEMISTRY)
    here(client, rider2, NEAR_LIBRARY)
    jid = preparing_order(client, customer_headers, caf)["jobId"]
    assert client.post("/api/courier/status", json={"online": False}, headers=rider2).status_code == 200
    assert sql("SELECT courier_id FROM rider_presence") == [{"courier_id": "u_cou"}]
    assert job_row(sql, jid)["offered_to"] == "u_cou"
    # Offline riders can't report a location.
    assert here(client, rider2, NEAR_LIBRARY).get_json() == {"used": False, "reason": "offline"}
    assert sql("SELECT COUNT(*) n FROM rider_presence WHERE courier_id='u_cou_2'")[0]["n"] == 0


def test_presence_validation_and_privacy(client, rider, customer_headers, caf, sql):
    assert here(client, rider, FAR_AWAY).get_json() == {"used": False, "reason": "outside_campus"}
    assert here(client, rider, NEAR_LIBRARY, acc=900).get_json() == {"used": False, "reason": "low_accuracy"}
    assert sql("SELECT COUNT(*) n FROM rider_presence")[0]["n"] == 0
    for bad in ({"lat": 200, "lng": 0, "accuracy": 5}, {"lat": "x", "lng": 1, "accuracy": 5},
                {"lat": NEAR_LIBRARY[0], "lng": NEAR_LIBRARY[1]}, {"lat": NEAR_LIBRARY[0], "lng": NEAR_LIBRARY[1], "accuracy": -1}):
        assert client.post("/api/courier/presence", json=bad, headers=rider).status_code == 400
    # Only riders post or clear a location.
    assert client.post("/api/courier/presence", json={"lat": 6.85, "lng": 79.9, "accuracy": 5},
                       headers=customer_headers).status_code == 403
    assert client.post("/api/courier/presence", json={}).status_code == 401
    assert client.delete("/api/courier/presence", headers=caf).status_code == 403
    here(client, rider, NEAR_LIBRARY)
    assert client.delete("/api/courier/presence", headers=rider).status_code == 200
    assert sql("SELECT COUNT(*) n FROM rider_presence")[0]["n"] == 0


def test_one_live_offer_per_rider(client, customer_headers, caf, rider, rider2, sql):
    """Two jobs at once: the nearest rider gets one, the next job goes to the next rider; the database
    itself refuses a second live offer to the same rider (UNIQUE on live_offer_courier)."""
    here(client, rider, NEAR_LIBRARY)
    here(client, rider2, CHEMISTRY)
    j1 = preparing_order(client, customer_headers, caf)["jobId"]
    j2 = preparing_order(client, customer_headers, caf)["jobId"]
    assert job_row(sql, j1)["offered_to"] == "u_cou" and job_row(sql, j2)["offered_to"] == "u_cou_2"
    with pytest.raises(pymysql.err.IntegrityError):
        sql("UPDATE courier_jobs SET offered_to='u_cou' WHERE id=%s", (j2,))


def test_release_offers_the_job_to_the_next_nearest_rider(client, customer_headers, caf, rider, rider2, sql):
    here(client, rider, NEAR_LIBRARY)
    here(client, rider2, CHEMISTRY)
    jid = preparing_order(client, customer_headers, caf)["jobId"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jid}/release", headers=rider).status_code == 200
    row = job_row(sql, jid)
    assert row["status"] == "open" and row["offered_to"] == "u_cou_2"


def test_admin_manual_assignment(client, customer_headers, caf, rider, rider2, sql, admin_headers):
    jid = preparing_order(client, customer_headers, caf)["jobId"]
    assert client.post(f"/api/admin/jobs/{jid}/assign", json={"courierId": "u_cou"}, headers=rider).status_code == 403
    assert client.get("/api/admin/dispatch", headers=rider).status_code == 403
    assert client.post(f"/api/admin/jobs/{jid}/assign", json={}, headers=admin_headers).status_code == 400
    assert client.post(f"/api/admin/jobs/{jid}/assign", json={"courierId": "u_cus"}, headers=admin_headers).status_code == 404
    sql("UPDATE users SET is_online = FALSE WHERE id='u_cou_2'")
    assert client.post(f"/api/admin/jobs/{jid}/assign", json={"courierId": "u_cou_2"}, headers=admin_headers).status_code == 409
    overview = client.get("/api/admin/dispatch", headers=admin_headers).get_json()
    assert overview["settings"]["autoDispatch"] is True and [j["id"] for j in overview["jobs"]] == [jid]
    res = client.post(f"/api/admin/jobs/{jid}/assign", json={"courierId": "u_cou"}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["courierId"] == "u_cou" and res.get_json()["status"] == "accepted"
    assert sql("SELECT courier_id FROM orders WHERE id=(SELECT order_id FROM courier_jobs WHERE id=%s)", (jid,)) == [
        {"courier_id": "u_cou"}]
    assert sql("SELECT response FROM job_offers WHERE job_id=%s", (jid,)) == [{"response": "assigned"}]
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cou' AND type='job_assigned'")[0]["n"] == 1
    # Taken: can't be assigned again; the rider can now go through the normal pickup.
    assert client.post(f"/api/admin/jobs/{jid}/assign", json={"courierId": "u_cou"}, headers=admin_headers).status_code == 409
    assert client.get("/api/courier/jobs/active", headers=rider).get_json()["id"] == jid


def test_auto_dispatch_switch_and_settings_validation(client, customer_headers, caf, rider, sql, admin_headers):
    for bad in ({"offerSeconds": 5}, {"maxOffers": "x"}, {"autoDispatch": "yes"}, {}):
        assert client.put("/api/admin/dispatch/settings", json=bad, headers=admin_headers).status_code == 400
    res = client.put("/api/admin/dispatch/settings", json={"autoDispatch": False, "offerSeconds": 90}, headers=admin_headers)
    assert res.get_json() == {"autoDispatch": False, "offerSeconds": 90, "maxOffers": 3, "presenceFreshSeconds": 120,
                              "radiusM": 3000}
    here(client, rider, NEAR_LIBRARY)
    jid = preparing_order(client, customer_headers, caf)["jobId"]
    assert job_row(sql, jid)["offered_to"] is None  # switched off: the board only


def test_acceptance_rate_counts_expired_offers(app, client, customer_headers, caf, rider, sql, admin_headers):
    here(client, rider, NEAR_LIBRARY)
    jid = preparing_order(client, customer_headers, caf)["jobId"]
    sql("UPDATE courier_jobs SET offer_expires_at = UTC_TIMESTAMP() - INTERVAL 1 SECOND WHERE id=%s", (jid,))
    with app.app_context():
        import background
        background.run_once()
    perf = client.get("/api/courier/performance?range=all", headers=rider).get_json()
    assert perf["expired"] == 1 and perf["acceptanceRate"] == 0


def test_simulated_positions_are_refused(client, rider, sql):
    """The browser demo's simulated GPS must never reach the database (presence or trip fixes)."""
    lat, lng = NEAR_LIBRARY
    for body in ({"lat": lat, "lng": lng, "accuracy": 5, "simulated": True},
                 {"lat": lat, "lng": lng, "accuracy": 5, "source": "simulated"}):
        res = client.post("/api/courier/presence", json=body, headers=rider)
        assert res.status_code == 400 and "Simulated" in res.get_json()["error"]
    assert sql("SELECT COUNT(*) n FROM rider_presence")[0]["n"] == 0
    fixes = [{"lat": lat, "lng": lng, "accuracy": 5, "t": 0, "simulated": True}]
    res = client.post("/api/courier/jobs/job_1/tracking/locations", json={"fixes": fixes}, headers=rider)
    assert res.status_code == 400
    assert sql("SELECT COUNT(*) n FROM tracking_points")[0]["n"] == 0
