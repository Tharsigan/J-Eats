"""Phase 2: several deliveries per rider (batching.py, routes/courier.py, migration 029).

Each order keeps its own job, pickup check, handover code, timestamps and money; a rider may hold
up to 10 at once (the admin's setting, never more); automatic assignment batches only orders that
belong together; the customer sees how many stops come first, never another customer's place.
"""
import json
import threading
import time
from datetime import datetime, timedelta

import pytest

from conftest import login

LIBRARY = (6.85255, 79.90528)
CHEMISTRY = (6.85510, 79.90519)


def headers(client, role, ident, **extra):
    res = login(client, role, ident, **extra)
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


def make_ready(sql, n, vendor="v_cc", start=5000, customer="u_cus", drop=None):
    """n ready, paid delivery orders with an open job each. Returns [(order_id, job_id, token, code)]."""
    out = []
    for i in range(n):
        oid, jid = f"JE-{start + i}", f"job_t{start + i}"
        token, code = 10 + i, f"{1000 + start % 1000 + i:04d}"[-4:]
        sql("""INSERT INTO orders (id, customer_id, vendor_id, status, fulfillment, payment_method, payment_status,
                                   total, delivery_fee, destination, pickup_token, handover_code, drop_lat, drop_lng,
                                   created_at)
               VALUES (%s, %s, %s, 'ready', 'delivery', 'wallet', 'paid', 1100, 0, 'Library', %s, %s, %s, %s, UTC_TIMESTAMP())""",
            (oid, customer, vendor, token, code, *(drop or (None, None))))
        sql("INSERT INTO order_lines (order_id, item_id, qty, unit_price) VALUES (%s, 'm_kottu', 1, 1100)", (oid,))
        sql("INSERT INTO order_status_history (order_id, status, at) VALUES (%s, 'ready', UTC_TIMESTAMP())", (oid,))
        sql("""INSERT INTO courier_jobs (id, order_id, pickup_from, drop_to, payout, status)
               VALUES (%s, %s, 'Central Canteen', 'Library', 20, 'open')""", (jid, oid))
        out.append((oid, jid, token, code))
    return out


def test_capacity_defaults_to_ten_and_is_enforced(client, rider, sql):
    assert sql("SELECT max_active_jobs_per_rider n FROM platform_settings")[0]["n"] == 10
    jobs = make_ready(sql, 11)
    for _, jid, _, _ in jobs[:10]:
        res = client.post(f"/api/courier/jobs/{jid}/accept", headers=rider)
        assert res.status_code == 200, res.get_json()
    res = client.post(f"/api/courier/jobs/{jobs[10][1]}/accept", headers=rider)
    assert res.status_code == 409 and res.get_json()["code"] == "capacity_full"
    assert "10 of 10" in res.get_json()["error"]
    d = client.get("/api/courier/deliveries", headers=rider).get_json()
    assert d["active"] == 10 and d["capacity"] == 10 and d["remaining"] == 0
    # Finishing one frees a place.
    oid, jid, token, code = jobs[0]
    assert client.post(f"/api/courier/jobs/{jid}/pickup", json={"pickupToken": str(token)}, headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": code}, headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jobs[10][1]}/accept", headers=rider).status_code == 200


def test_admin_setting_is_respected_but_never_above_ten(client, rider, sql):
    sql("UPDATE platform_settings SET max_active_jobs_per_rider = 3")
    jobs = make_ready(sql, 4)
    for _, jid, _, _ in jobs[:3]:
        assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jobs[3][1]}/accept", headers=rider).status_code == 409
    sql("UPDATE platform_settings SET max_active_jobs_per_rider = 50")  # set behind the API's back
    more = make_ready(sql, 8, start=6000)
    accepted = sum(client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200 for _, jid, _, _ in more)
    assert accepted == 7 and client.get("/api/courier/deliveries", headers=rider).get_json()["capacity"] == 10


def test_concurrent_accepts_never_pass_the_limit(app, rider, sql):
    jobs = make_ready(sql, 9)
    sql("UPDATE platform_settings SET max_active_jobs_per_rider = 8")
    c0 = app.test_client()
    for _, jid, _, _ in jobs[:7]:
        assert c0.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    results = []

    def take(jid):
        results.append(app.test_client().post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code)

    threads = [threading.Thread(target=take, args=(jid,)) for _, jid, _, _ in jobs[7:]]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [200, 409]
    assert sql("SELECT COUNT(*) n FROM courier_jobs WHERE courier_id='u_cou' AND status='accepted'")[0]["n"] == 8


def test_two_riders_racing_for_one_job_only_one_wins(app, rider, rider2, sql):
    [(oid, jid, _, _)] = make_ready(sql, 1)
    results = []

    def take(h):
        results.append(app.test_client().post(f"/api/courier/jobs/{jid}/accept", headers=h).status_code)

    threads = [threading.Thread(target=take, args=(h,)) for h in (rider, rider2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [200, 409]
    assert sql("SELECT COUNT(*) n FROM job_offers WHERE job_id=%s AND response='accepted'", (jid,))[0]["n"] == 1


def test_each_order_has_its_own_pickup_check_and_handover(client, rider, sql):
    (o1, j1, t1, c1), (o2, j2, t2, c2) = make_ready(sql, 2)
    for jid in (j1, j2):
        assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    # Two bags from one counter: the counter number must be typed, and must be this order's.
    res = client.post(f"/api/courier/jobs/{j1}/pickup", json={}, headers=rider)
    assert res.status_code == 400 and res.get_json()["code"] == "pickup_token_required"
    res = client.post(f"/api/courier/jobs/{j1}/pickup", json={"pickupToken": str(t2)}, headers=rider)
    assert res.status_code == 400 and res.get_json()["code"] == "pickup_token_wrong"
    assert sql("SELECT status FROM orders WHERE id IN (%s, %s) ORDER BY id", (o1, o2)) == [{"status": "ready"}] * 2
    assert client.post(f"/api/courier/jobs/{j1}/pickup", json={"pickupToken": f"#{t1}"}, headers=rider).status_code == 200
    assert sql("SELECT status FROM orders WHERE id=%s", (o1,)) == [{"status": "out_for_delivery"}]
    assert sql("SELECT status FROM orders WHERE id=%s", (o2,)) == [{"status": "ready"}]
    # Now only one bag is left at this counter: no number needed (same as a single delivery).
    assert client.post(f"/api/courier/jobs/{j2}/pickup", json={}, headers=rider).status_code == 200

    # A wrong code on one order counts only against that order.
    assert client.post(f"/api/courier/jobs/{j2}/complete", json={"code": c1}, headers=rider).status_code == 400
    attempts = {r["id"]: r["handover_attempts"] for r in sql("SELECT id, handover_attempts FROM courier_jobs WHERE id IN (%s, %s)", (j1, j2))}
    assert attempts == {j1: 0, j2: 1}
    # Completing one leaves the other on the way.
    assert client.post(f"/api/courier/jobs/{j1}/complete", json={"code": c1}, headers=rider).status_code == 200
    rows = {r["id"]: r for r in sql("SELECT id, status, completed_at, picked_at FROM courier_jobs WHERE id IN (%s, %s)", (j1, j2))}
    assert rows[j1]["status"] == "delivered" and rows[j1]["completed_at"] and rows[j1]["picked_at"]
    assert rows[j2]["status"] == "picked" and rows[j2]["completed_at"] is None
    assert sql("SELECT status FROM orders WHERE id=%s", (o2,)) == [{"status": "out_for_delivery"}]
    d = client.get("/api/courier/deliveries", headers=rider).get_json()
    assert [x["orderId"] for x in d["deliveries"]] == [o2] and d["active"] == 1


def test_cancelling_one_order_in_a_batch_leaves_the_other(client, rider, caf, sql):
    (o1, j1, _, _), (o2, j2, _, _) = make_ready(sql, 2)
    for jid in (j1, j2):
        client.post(f"/api/courier/jobs/{jid}/accept", headers=rider)
    res = client.post(f"/api/cafeteria/orders/{o1}/reject", json={"reason": "Out of cheese"}, headers=caf)
    assert res.status_code == 200, res.get_json()
    rows = {r["id"]: r["status"] for r in sql("SELECT id, status FROM courier_jobs WHERE id IN (%s, %s)", (j1, j2))}
    assert rows == {j1: "cancelled", j2: "accepted"}
    assert sql("SELECT status FROM orders WHERE id=%s", (o2,)) == [{"status": "ready"}]
    d = client.get("/api/courier/deliveries", headers=rider).get_json()
    assert [x["orderId"] for x in d["deliveries"]] == [o2]


def test_route_plan_collects_before_delivering_and_works_without_gps(client, rider, sql):
    jobs = make_ready(sql, 3, drop=CHEMISTRY)
    for _, jid, _, _ in jobs:
        client.post(f"/api/courier/jobs/{jid}/accept", headers=rider)
    d = client.get("/api/courier/deliveries", headers=rider).get_json()
    kinds = [s["kind"] for s in d["route"]]
    assert kinds[0] == "pickup" and kinds.count("pickup") == 1 and kinds.count("dropoff") == 3
    assert d["route"][0]["orderIds"] == [o for o, _, _, _ in jobs] or sorted(d["route"][0]["orderIds"]) == sorted(o for o, _, _, _ in jobs)
    assert all(s["arriveAt"] for s in d["route"]) and d["routeApproximate"] is True
    assert len(d["batches"]) == 1 and len(d["batches"][0]["jobIds"]) == 3
    assert all(x["pickupCheck"] for x in d["deliveries"])
    # The order of stops is kept on the next read (no jumping around).
    again = client.get("/api/courier/deliveries", headers=rider).get_json()
    assert [s["key"] for s in again["route"]] == [s["key"] for s in d["route"]] and again["routeChanged"] is False


def test_batch_fit_rules(app, monkeypatch):
    """Same canteen fits; a nearby canteen fits; a far one, food ready far apart or a big detour doesn't."""
    import batching
    from db import query
    points = {"v_cc": LIBRARY, "v_fc": (6.85270, 79.90540), "v_bl": (6.86400, 79.90528)}  # v_bl ~1.3 km away
    monkeypatch.setattr(batching, "pickup_point", lambda _q, v: points.get(v))
    now = datetime(2026, 12, 13, 8, 0)
    held = [{"id": "j1", "order_id": "JE-1042", "vendor_id": "v_cc", "status": "accepted", "order_status": "ready",
             "pickup_from": "Central Canteen", "drop_to": "Library", "accepted_at": now, "created_at": now,
             "order_created_at": now, "slot": None, "pre_order": 0, "scheduled_for": None, "drop_location_id": None,
             "drop_lat": CHEMISTRY[0], "drop_lng": CHEMISTRY[1]}]
    new = {"id": "JE-1043", "status": "ready", "created_at": now, "drop_lat": CHEMISTRY[0], "drop_lng": CHEMISTRY[1]}
    with app.app_context():
        assert batching.fit(query, [], "v_bl", new, now, "walk")["ok"]
        same = batching.fit(query, held, "v_cc", new, now, "walk")
        assert same["ok"] and same["sameCanteen"]
        near = batching.fit(query, held, "v_fc", new, now, "walk")
        assert near["ok"] and not near["sameCanteen"]
        assert batching.fit(query, held, "v_bl", new, now, "walk")["reason"] == "far_pickup"
        later = {**new, "status": "placed"}  # not even accepted: ready ~20 min after the batch's food
        assert batching.fit(query, held, "v_cc", later, now, "walk")["reason"] == "not_ready_together"
        far_drop = {**new, "drop_lat": 6.8700, "drop_lng": 79.9200}
        res = batching.fit(query, held, "v_cc", far_drop, now, "walk")
        assert res["reason"] == "detour" and res["detourS"] > batching.BATCH_MAX_DETOUR_S


def test_automatic_assignment_batches_only_compatible_orders(client, customer_headers, caf, rider, rider2, sql, admin_headers):
    sql("UPDATE campus_locations SET lat=%s, lng=%s, geo_source='osm' WHERE id='p1'", LIBRARY)
    sql("UPDATE campus_locations SET lat=%s, lng=%s, is_dropoff=TRUE, geo_source='osm' WHERE id='p4'", CHEMISTRY)
    [(o1, j1, _, _)] = make_ready(sql, 1, drop=CHEMISTRY)
    # Ari's order is still cooking, so the new one (also cooking) is ready about the same time.
    sql("UPDATE orders SET status='preparing' WHERE id=%s", (o1,))
    sql("INSERT INTO order_status_history (order_id, status, at) VALUES (%s, 'preparing', UTC_TIMESTAMP())", (o1,))
    assert client.post(f"/api/courier/jobs/{j1}/accept", headers=rider).status_code == 200
    # Both riders are near; Ari already collects at this counter, so the new Central Canteen job goes to Ari.
    client.post("/api/courier/presence", json={"lat": LIBRARY[0], "lng": LIBRARY[1], "accuracy": 10}, headers=rider)
    client.post("/api/courier/presence", json={"lat": 6.85265, "lng": 79.90530, "accuracy": 10}, headers=rider2)
    res = client.post("/api/orders", json={"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "delivery",
                                           "payment": "wallet", "destination": "Chemistry", "notes": "",
                                           "dropLocationId": "p4"}, headers=customer_headers)
    oid = res.get_json()["orders"][0]["id"]
    for _ in range(2):
        order = client.post(f"/api/cafeteria/orders/{oid}/status", json={}, headers=caf).get_json()
    jid = order["jobId"]
    assert sql("SELECT offered_to FROM courier_jobs WHERE id=%s", (jid,))[0]["offered_to"] == "u_cou"
    cand = {c["courierId"]: c for c in client.get(f"/api/admin/jobs/{jid}/candidates", headers=admin_headers).get_json()}
    assert cand["u_cou"]["reason"] == "offered_now" and cand["u_cou_2"]["eligible"] is True
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    d = client.get("/api/courier/deliveries", headers=rider).get_json()
    assert d["active"] == 2 and len(d["batches"]) == 1


def test_customer_sees_stops_before_theirs_but_nothing_about_other_customers(client, rider, customer_headers, sql):
    anika = headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    (o1, j1, t1, _), = make_ready(sql, 1, drop=CHEMISTRY, start=7000, customer="u_cus")
    (o2, j2, t2, _), = make_ready(sql, 1, drop=(6.85300, 79.90600), start=7100, customer="u_cus_ac")
    sql("UPDATE orders SET destination='Secret Hostel Room 12' WHERE id=%s", (o2,))
    for jid in (j1, j2):
        client.post(f"/api/courier/jobs/{jid}/accept", headers=rider)
    for jid, tok in ((j1, t1), (j2, t2)):
        assert client.post(f"/api/courier/jobs/{jid}/pickup", json={"pickupToken": str(tok)}, headers=rider).status_code == 200
    views = {}
    for oid, h in ((o1, customer_headers), (o2, anika)):
        res = client.get(f"/api/orders/{oid}/tracking", headers=h)
        assert res.status_code == 200, res.get_json()
        views[oid] = res.get_json()
    b1, b2 = views[o1]["batch"], views[o2]["batch"]
    assert b1 and b2 and sorted([b1["stopsBefore"], b2["stopsBefore"]]) == [0, 1]
    first, second = (o1, o2) if b1["stopsBefore"] == 0 else (o2, o1)
    assert views[first]["batch"]["nextIsYours"] is True
    # The customer whose rider is at another door first sees no live position or route.
    assert views[second]["riderPosition"] is None and views[second]["route"] is None
    text = json.dumps(views[o1])
    assert o2 not in text and "Secret Hostel" not in text and "Anika" not in text
    # Another customer's order can't be tracked at all.
    assert client.get(f"/api/orders/{o2}/tracking", headers=customer_headers).status_code == 404


def test_gps_from_one_delivery_moves_the_others_and_respects_a_stop(client, rider, sql):
    (o1, j1, _, _), (o2, j2, _, _), (o3, j3, _, _) = make_ready(sql, 3, drop=CHEMISTRY)
    for jid in (j1, j2, j3):
        client.post(f"/api/courier/jobs/{jid}/accept", headers=rider)
    v = sql("SELECT tracking_consent_version v FROM platform_settings")[0]["v"]
    for jid in (j1, j3):
        assert client.post(f"/api/courier/jobs/{jid}/tracking/start", json={"consentVersion": v}, headers=rider).status_code == 200
    assert client.patch(f"/api/courier/jobs/{j3}/tracking", json={"state": "stopped"}, headers=rider).status_code == 200
    fix = {"lat": LIBRARY[0], "lng": LIBRARY[1], "accuracy": 10, "t": int(time.time() * 1000)}
    res = client.post(f"/api/courier/jobs/{j1}/tracking/locations", json={"fixes": [fix]}, headers=rider)
    assert res.status_code == 200, res.get_json()
    sessions = {r["order_id"]: r for r in sql("SELECT order_id, status, last_lat FROM tracking_sessions WHERE status <> 'ended'")}
    assert o1 in sessions and o2 in sessions and sessions[o2]["last_lat"] is not None
    assert o3 not in sessions  # the rider stopped sharing for this one: not restarted
    # A GPS gap (no fixes at all) still gives a route from the canteen.
    sql("DELETE FROM tracking_sessions")
    d = client.get("/api/courier/deliveries", headers=rider).get_json()
    assert d["active"] == 3 and d["route"][0]["kind"] == "pickup"


def test_each_delivery_keeps_its_own_money(client, rider, sql):
    jobs = make_ready(sql, 2)
    sql("UPDATE orders SET delivery_fee = 20, money_model = 'v2' WHERE id IN (%s, %s)", (jobs[0][0], jobs[1][0]))
    before_ledger = sql("SELECT COUNT(*) n FROM financial_transactions")[0]["n"]
    for _, jid, _, _ in jobs:
        client.post(f"/api/courier/jobs/{jid}/accept", headers=rider)
    for _, jid, tok, code in jobs:
        assert client.post(f"/api/courier/jobs/{jid}/pickup", json={"pickupToken": str(tok)}, headers=rider).status_code in (200,)
        assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": code}, headers=rider).status_code == 200
        # Completing twice is refused: no second payout.
        assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": code}, headers=rider).status_code == 409
    stats = client.get("/api/courier/stats", headers=rider).get_json()
    assert stats["todayCount"] == 2
    payouts = sql("SELECT order_id, payout FROM courier_jobs WHERE id IN (%s, %s)", (jobs[0][1], jobs[1][1]))
    assert len(payouts) == 2 and all(float(p["payout"]) == 20 for p in payouts)
    # Delivering never moves money twice: ledger rows per order are at most one set each.
    per_order = sql("""SELECT ref, COUNT(*) n FROM financial_transactions WHERE ref IN (%s, %s) GROUP BY ref""",
                    (jobs[0][0], jobs[1][0]))
    assert len({r["n"] for r in per_order}) <= 1
    assert sql("SELECT COUNT(*) n FROM financial_transactions")[0]["n"] - before_ledger == sum(r["n"] for r in per_order)

