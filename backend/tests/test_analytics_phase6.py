"""Phase 6: analytics in SQL, paging / date filters / CSV on admin lists, courier performance."""
import csv
import io
from datetime import timedelta

import pytest

from conftest import REPO, login


def headers(client, role, ident, **extra):
    res = login(client, role, ident, **extra)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


@pytest.fixture(autouse=True)
def funded(fresh_db, sql):
    """Enough in the demo customers' wallets for the orders below (the ledger isn't checked here)."""
    sql("UPDATE wallets SET balance = 50000 WHERE user_id IN ('u_cus', 'u_cus_ac')")


@pytest.fixture()
def caf(client):
    return headers(client, "cafeteria", "canteen@sjp.ac.lk")


@pytest.fixture()
def rider(client):
    return headers(client, "courier", "ari@sjp.ac.lk")


@pytest.fixture()
def rider2(client):
    return headers(client, "courier", "dilan.rider@sjp.ac.lk")


def place(client, h, item="m_kottu", qty=1, **kw):
    body = {"lines": [{"itemId": item, "quantity": qty}], "fulfillment": "pickup", "payment": "wallet",
            "destination": "", "slot": "12:30", "notes": "", **kw}
    res = client.post("/api/orders", json=body, headers=h)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["orders"][0]


def advance(client, caf, oid, times=1):
    for _ in range(times):
        res = client.post(f"/api/cafeteria/orders/{oid}/status", json={}, headers=caf)
        assert res.status_code == 200, res.get_json()
    return res.get_json()


def set_times(sql, oid, **minutes_after_placed):
    """Move an order's history rows to `placed + n minutes` for each status given."""
    for status, minutes in minutes_after_placed.items():
        sql("""UPDATE order_status_history h JOIN orders o ON o.id = h.order_id
               SET h.at = o.created_at + INTERVAL %s MINUTE WHERE h.order_id = %s AND h.status = %s""",
            (minutes, oid, status))


def delivered_by_rider(client, customer_headers, caf, rider, sql, minutes=20):
    """A delivery order taken by `rider` and delivered `minutes` after the rider accepted it."""
    o = place(client, customer_headers, fulfillment="delivery", destination="Library steps")
    ready = advance(client, caf, o["id"], 3)
    jid = ready["jobId"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider).status_code == 200
    code = sql("SELECT handover_code FROM orders WHERE id=%s", (o["id"],))[0]["handover_code"]
    assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": code}, headers=rider).status_code == 200
    sql("""UPDATE courier_jobs SET accepted_at = completed_at - INTERVAL %s MINUTE,
                                   picked_at = completed_at - INTERVAL %s MINUTE WHERE id = %s""",
        (minutes, minutes // 2, jid))
    return o["id"], jid


def csv_rows(res):
    assert res.status_code == 200, res.data[:300]
    assert res.mimetype == "text/csv"
    assert "attachment" in res.headers["Content-Disposition"] and ".csv" in res.headers["Content-Disposition"]
    return list(csv.reader(io.StringIO(res.get_data(as_text=True).lstrip("﻿"))))


# ---------------------------------------------------------------- admin analytics
def test_admin_analytics_totals_items_cancellations_and_times(client, admin_headers, customer_headers, caf, sql):
    a = place(client, customer_headers, "m_kottu", 2)
    advance(client, caf, a["id"], 4)  # accepted, preparing, ready, collected
    set_times(sql, a["id"], accepted=2, ready=12, delivered=15)
    b = place(client, customer_headers, "m_rice_curry", 1)
    res = client.post(f"/api/orders/{b['id']}/cancel", json={"reason": "Ordered by mistake"}, headers=customer_headers)
    assert res.status_code == 200, res.get_json()

    s = client.get("/api/admin/analytics?range=today", headers=admin_headers).get_json()
    t = s["totals"]
    assert (t["orders"], t["delivered"], t["cancelled"], t["active"]) == (2, 1, 1, 0)
    assert t["revenue"] == 2200 and t["foodSales"] == 2200 and t["averageOrder"] == 2200
    assert t["commission"] == 0  # J Eats charges no commission
    assert t["cancellationRate"] == 0.5
    assert s["period"]["from"] == s["period"]["to"] and len(s["trend"]) == 1
    assert s["trend"][0] == {"date": s["period"]["to"], "orders": 2, "delivered": 1, "cancelled": 1, "revenue": 2200}
    assert s["topItems"][0] == {"itemId": "m_kottu", "name": "Cheesy Chicken Kottu", "category": "Student pick",
                                "vendorName": "Central Canteen", "qty": 2, "orders": 1, "revenue": 2200}
    assert [c["category"] for c in s["topCategories"]] == ["Student pick"]  # the cancelled meal doesn't count
    assert s["cancellations"] == {"total": 1, "reasons": [{"reason": "Ordered by mistake", "count": 1}],
                                  "byWho": [{"role": "customer", "count": 1}]}
    k = s["kitchen"]
    assert (k["avgAcceptMinutes"], k["avgPrepMinutes"], k["avgPlacedToDeliveredMinutes"]) == (2.0, 10.0, 15.0)
    assert k["avgQuotedPrepMinutes"] == 25 and k["withinQuotedRate"] == 1.0 and k["ordersTimed"] == 1
    canteen = next(v for v in s["ratingsByVendor"] if v["vendorId"] == "v_cc")
    assert canteen["orders"] == 2 and canteen["cleanlinessRating"] is None
    assert s["byVendor"][0] == {"name": "Central Canteen", "revenue": 2200, "orders": 1}
    # Mira ordered before (the seeded orders), so today she is a returning customer.
    assert s["customers"] == {"active": 1, "new": 0, "returning": 1, "returningRate": 1.0}
    assert len(s["busiest"]["byHour"]) == 24 and len(s["busiest"]["byWeekday"]) == 7 and s["busiest"]["peakDay"]


def test_new_and_returning_customers(client, admin_headers, customer_headers):
    place(client, customer_headers)
    anika = headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    place(client, anika, "m_rice_curry")
    today = client.get("/api/admin/analytics?range=today", headers=admin_headers).get_json()["customers"]
    assert today == {"active": 2, "new": 1, "returning": 1, "returningRate": 0.5}
    # Over all time nobody ordered before the period, so everyone is new.
    everything = client.get("/api/admin/analytics?range=all", headers=admin_headers).get_json()
    assert everything["customers"]["returning"] == 0 and everything["customers"]["new"] == 2
    assert everything["period"]["from"] is None and everything["totals"]["orders"] == 4  # + the two seeded orders
    assert everything["trend"][0]["date"] == "2026-11-16"


def test_date_filters_and_csv_trend(client, admin_headers, customer_headers):
    place(client, customer_headers)
    seeded = client.get("/api/admin/analytics?from=2026-11-16&to=2026-11-16", headers=admin_headers).get_json()
    assert seeded["period"] == {"from": "2026-11-16", "to": "2026-11-16"} and seeded["totals"]["orders"] == 2
    week = client.get("/api/admin/analytics?from=2026-11-10&to=2026-11-16", headers=admin_headers).get_json()
    assert len(week["trend"]) == 7 and sum(d["orders"] for d in week["trend"]) == 2
    empty = client.get("/api/admin/analytics?from=2020-01-01&to=2020-01-02", headers=admin_headers).get_json()
    assert empty["totals"]["orders"] == 0 and empty["totals"]["averageOrder"] == 0 and empty["kitchen"]["avgPrepMinutes"] is None
    for bad in ("from=yesterday", "from=2026-11-20&to=2026-11-10"):
        res = client.get(f"/api/admin/analytics?{bad}", headers=admin_headers)
        assert res.status_code == 400 and res.is_json and res.get_json()["error"]
    rows = csv_rows(client.get("/api/admin/analytics?from=2026-11-15&to=2026-11-16&format=csv", headers=admin_headers))
    assert rows[0] == ["Date", "Orders", "Delivered", "Cancelled", "Revenue (Rs)"]
    assert rows[1:] == [["2026-11-15", "0", "0", "0", "0"], ["2026-11-16", "2", "0", "0", "1950"]]


def test_stats_endpoints_keep_their_shape(client, admin_headers, customer_headers, caf):
    o = place(client, customer_headers, "m_kottu", 2)
    advance(client, caf, o["id"], 4)
    s = client.get("/api/admin/stats?range=today", headers=admin_headers).get_json()
    assert s["orders"] == {"total": 1, "completed": 1, "active": 2, "cancelled": 0}  # active counts every day
    assert s["volume"] == 2200 and sum(h["value"] for h in s["byHour"]) <= 1
    assert {"status": "delivered", "count": 1} in s["byStatus"] and len(s["byStatus"]) == 7
    assert s["customers"]["total"] >= 1 and s["riders"]["approved"] == 2 and s["riders"]["pending"] == 1
    assert len(client.get("/api/admin/analytics/peak?range=week", headers=admin_headers).get_json()) == 10
    v = client.get("/api/cafeteria/stats?range=today", headers=caf).get_json()
    assert (v["sales"], v["completed"], v["total"], v["cancelled"]) == (2200, 1, 1, 0)
    assert v["bestsellers"][0]["itemId"] == "m_kottu" and v["bestsellers"][0]["qty"] == 2 and v["bestsellers"][0]["image"]
    assert len(v["byDay"]) == 7 and v["byDay"][-1]["v"] == 2200


# ---------------------------------------------------------------- cafeteria analytics
def test_cafeteria_analytics_waste_turnover_and_ratings(client, caf, customer_headers, sql):
    o = place(client, customer_headers, "m_kottu", 3)
    advance(client, caf, o["id"], 4)
    set_times(sql, o["id"], accepted=1, ready=31)  # 30 min prep, slower than the menu's 25
    res = client.patch("/api/cafeteria/inventory/m_kottu", json={"stock": 7, "stockReason": "waste"}, headers=caf)
    assert res.status_code == 200 and res.get_json()["stock"] == 7
    assert sql("SELECT reason, change_qty FROM inventory_movements WHERE item_id='m_kottu' ORDER BY id DESC LIMIT 1") == [
        {"reason": "waste", "change_qty": -2}]
    assert client.patch("/api/cafeteria/inventory/m_kottu", json={"stock": 9, "stockReason": "waste"}, headers=caf).status_code == 400
    assert client.patch("/api/cafeteria/inventory/m_kottu", json={"stock": 6, "stockReason": "eaten"}, headers=caf).status_code == 400
    client.post(f"/api/orders/{o['id']}/rating", json={"cleanlinessRating": 4}, headers=customer_headers)
    client.post("/api/menu/m_kottu/reviews", json={"rating": 5, "body": "Great", "orderId": o["id"]}, headers=customer_headers)

    s = client.get("/api/cafeteria/analytics?range=today", headers=caf).get_json()
    assert s["totals"]["orders"] == 1 and s["totals"]["revenue"] == 3300
    assert s["kitchen"]["avgPrepMinutes"] == 30.0 and s["kitchen"]["withinQuotedRate"] == 0.0
    kottu = next(i for i in s["stock"]["items"] if i["itemId"] == "m_kottu")
    # Started the day with 12, sold 3, threw away 2, 7 left.
    assert (kottu["sold"], kottu["wasted"], kottu["stock"], kottu["restocked"]) == (3, 2, 7, 0)
    assert kottu["sellThrough"] == 0.25 and kottu["daysOfStockLeft"] == 2.3
    assert s["stock"]["sold"] == 3 and s["stock"]["wasted"] == 2 and s["stock"]["wasteRate"] == 0.4
    assert {i["itemId"] for i in s["stock"]["items"]} == {"m_kottu", "m_rice_curry", "m_stringhop"}  # my menu only
    assert s["ratings"]["cleanliness"] == {"average": 4.0, "count": 1, "stars": [0, 0, 0, 1, 0]}
    assert s["ratings"]["food"]["count"] == 1 and s["ratings"]["food"]["stars"][4] == 1
    assert s["busiest"]["peakHour"] is not None and sum(h["value"] for h in s["busiest"]["byHour"]) == 1
    assert s["topItems"][0]["itemId"] == "m_kottu"
    # Another cafeteria sees none of it.
    other = client.get("/api/cafeteria/analytics?range=today", headers=headers(client, "cafeteria", "burgerlab@sjp.ac.lk")).get_json()
    assert other["totals"]["orders"] == 0 and other["stock"]["wasted"] == 0


# ---------------------------------------------------------------- courier performance
def test_job_offers_are_logged_and_rates_follow(client, app, customer_headers, caf, rider, rider2, sql):
    oid, jid = delivered_by_rider(client, customer_headers, caf, rider, sql, minutes=20)
    # Dilan declines the next job (twice counts once), Ari takes it late.
    o2 = place(client, customer_headers, fulfillment="delivery", destination="Gym")
    j2 = advance(client, caf, o2["id"], 3)["jobId"]
    assert client.post(f"/api/courier/jobs/{j2}/decline", headers=rider2).status_code == 200
    assert client.post(f"/api/courier/jobs/{j2}/decline", headers=rider2).status_code == 200
    assert sql("SELECT courier_id, response FROM job_offers WHERE job_id=%s ORDER BY id", (j2,)) == [
        {"courier_id": "u_cou_2", "response": "declined"}]
    assert client.post(f"/api/courier/jobs/{j2}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{j2}/pickup", headers=rider).status_code == 200
    code = sql("SELECT handover_code FROM orders WHERE id=%s", (o2["id"],))[0]["handover_code"]
    client.post(f"/api/courier/jobs/{j2}/complete", json={"code": code}, headers=rider)
    sql("UPDATE courier_jobs SET accepted_at = completed_at - INTERVAL 45 MINUTE, picked_at = completed_at - INTERVAL 15 MINUTE "
        "WHERE id=%s", (j2,))
    client.post(f"/api/orders/{oid}/rating", json={"deliveryRating": 5}, headers=customer_headers)
    client.post(f"/api/orders/{o2['id']}/rating", json={"deliveryRating": 3}, headers=customer_headers)

    me = client.get("/api/courier/performance?range=today", headers=rider).get_json()
    assert me["courierId"] == "u_cou" and me["deliveries"] == 2 and me["earnings"] == 40  # two Rs. 20 cash fees
    assert me["avgDeliveryMinutes"] == 32.5 and me["avgTripMinutes"] == 12.5
    assert me["onTimeRate"] == 0.5 and me["targetMinutes"] == 30
    assert (me["accepted"], me["declined"], me["released"], me["acceptanceRate"]) == (2, 0, 0, 1.0)
    assert me["deliveryRating"] == 4.0 and me["ratings"]["stars"] == [0, 0, 1, 0, 1]
    dilan = client.get("/api/courier/performance?range=today", headers=rider2).get_json()
    assert dilan["deliveries"] == 0 and dilan["acceptanceRate"] == 0.0 and dilan["onTimeRate"] is None

    # A stricter target makes both deliveries late; a looser one, both on time.
    adm = headers(client, "admin", "admin@jeats.lk")
    cfg = client.get("/api/admin/settings", headers=adm).get_json()
    assert cfg["deliveryTargetMinutes"] == 30
    assert client.put("/api/admin/settings", json={**cfg, "deliveryTargetMinutes": 60}, headers=adm).get_json()[
        "deliveryTargetMinutes"] == 60
    assert client.get("/api/courier/performance?range=today", headers=rider).get_json()["onTimeRate"] == 1.0
    assert client.put("/api/admin/settings", json={**cfg, "deliveryTargetMinutes": 2}, headers=adm).status_code == 400


def test_released_job_is_counted(client, app, customer_headers, caf, rider, sql):
    import background
    from common import utcnow

    o = place(client, customer_headers, fulfillment="delivery", destination="Library steps")
    jid = advance(client, caf, o["id"], 3)["jobId"]
    client.post(f"/api/courier/jobs/{jid}/accept", headers=rider)
    with app.app_context():
        background.run_once(utcnow() + timedelta(minutes=16))
    assert sql("SELECT response FROM job_offers WHERE job_id=%s ORDER BY id", (jid,)) == [
        {"response": "accepted"}, {"response": "released"}]
    me = client.get("/api/courier/performance?range=today", headers=rider).get_json()
    assert (me["accepted"], me["released"], me["deliveries"]) == (1, 1, 0)


def test_admin_leaderboard_sorts_and_exports(client, admin_headers, customer_headers, caf, rider, rider2, sql):
    delivered_by_rider(client, customer_headers, caf, rider, sql, minutes=40)
    delivered_by_rider(client, customer_headers, caf, rider2, sql, minutes=10)
    delivered_by_rider(client, customer_headers, caf, rider2, sql, minutes=12)
    board = client.get("/api/admin/couriers/performance?range=today", headers=admin_headers).get_json()
    assert [(r["rank"], r["name"], r["deliveries"]) for r in board] == [(1, "Dilan Wick", 2), (2, "Ari Perera", 1)]
    assert all(r["status"] == "active" for r in board)  # approved riders only: not the pending applicant
    by_speed = client.get("/api/admin/couriers/performance?range=today&sort=speed", headers=admin_headers).get_json()
    assert by_speed[0]["name"] == "Dilan Wick" and by_speed[0]["avgDeliveryMinutes"] == 11.0
    late_first = client.get("/api/admin/couriers/performance?range=today&sort=onTime", headers=admin_headers).get_json()
    assert [r["onTimeRate"] for r in late_first] == [1.0, 0.0]
    rows = csv_rows(client.get("/api/admin/couriers/performance?range=today&format=csv", headers=admin_headers))
    assert rows[0][:3] == ["Rank", "Rider", "Deliveries"] and rows[1][:3] == ["1", "Dilan Wick", "2"]
    past = client.get("/api/admin/couriers/performance?from=2020-01-01&to=2020-01-31", headers=admin_headers).get_json()
    assert {r["deliveries"] for r in past} == {0}


# ---------------------------------------------------------------- admin lists
def test_admin_orders_paging_filters_and_csv(client, admin_headers, customer_headers, caf, sql):
    for _ in range(3):
        place(client, customer_headers)
    full = client.get("/api/admin/orders", headers=admin_headers)
    assert len(full.get_json()) == 5 and "X-Next-Offset" not in full.headers  # unchanged without paging
    page = client.get("/api/admin/orders?limit=2", headers=admin_headers)
    assert len(page.get_json()) == 2 and page.headers["X-Total-Count"] == "5" and page.headers["X-Next-Offset"] == "2"
    last = client.get("/api/admin/orders?limit=2&offset=4", headers=admin_headers)
    assert len(last.get_json()) == 1 and "X-Next-Offset" not in last.headers
    assert [o["id"] for o in page.get_json()] == [o["id"] for o in full.get_json()[:2]]
    assert {o["status"] for o in client.get("/api/admin/orders?status=placed", headers=admin_headers).get_json()} == {"placed"}
    assert [o["id"] for o in client.get("/api/admin/orders?from=2026-11-16&to=2026-11-16", headers=admin_headers).get_json()] == [
        "JE-1042", "JE-1043"]
    assert client.get("/api/admin/orders?limit=abc", headers=admin_headers).status_code == 400

    # A name that looks like a spreadsheet formula is written as plain text.
    sql("UPDATE users SET name='=HYPERLINK(\"x\")' WHERE id='u_cus'")
    rows = csv_rows(client.get("/api/admin/orders?format=csv&limit=1", headers=admin_headers))
    assert rows[0][:4] == ["Order", "Placed (campus time)", "Status", "Customer"]
    assert len(rows) == 6  # every order, not just one page
    assert {r[3] for r in rows[1:]} == {"'=HYPERLINK(\"x\")"}
    seeded = next(r for r in rows if r[0] == "JE-1042")
    assert seeded[1] == "2026-11-16 17:38" and seeded[12] == "850"  # campus time (UTC+5:30), total


def test_other_admin_lists_filter_page_and_export(client, admin_headers, rider, sql):
    users = client.get("/api/admin/users?role=courier", headers=admin_headers)
    assert {u["role"] for u in users.get_json()} == {"courier"} and users.headers["X-Total-Count"] == "3"
    assert [u["id"] for u in client.get("/api/admin/users?role=courier&verification=pending", headers=admin_headers).get_json()] == [
        "u_cou_pending"]
    rows = csv_rows(client.get("/api/admin/users?format=csv&role=admin", headers=admin_headers))
    assert rows[0][:3] == ["Id", "Name", "Email"] and len(rows) == 2 and "password" not in ",".join(rows[0]).lower()

    logs = client.get("/api/admin/logs?limit=2", headers=admin_headers)
    assert len(logs.get_json()) == 2 and int(logs.headers["X-Total-Count"]) >= 2
    assert {l["level"] for l in client.get("/api/admin/logs?level=warn", headers=admin_headers).get_json()} <= {"warn"}
    assert csv_rows(client.get("/api/admin/logs?format=csv", headers=admin_headers))[0] == ["Time (campus)", "Level", "Message"]

    ledger = client.get("/api/admin/ledger?type=topup&limit=1", headers=admin_headers)
    assert len(ledger.get_json()) <= 1 and ledger.headers["X-Total-Count"].isdigit()
    assert csv_rows(client.get("/api/admin/ledger?format=csv", headers=admin_headers))[0][0] == "Time (campus)"

    client.post("/api/courier/withdraw", json={}, headers=rider)
    payouts = csv_rows(client.get("/api/admin/payouts?format=csv", headers=admin_headers))
    assert payouts[0][:3] == ["Request", "Requested (campus time)", "Rider"]
    assert client.get("/api/admin/payouts?status=pending", headers=admin_headers).headers["X-Total-Count"] == str(len(payouts) - 1)
    assert client.get("/api/admin/payouts?from=2020-01-01&to=2020-01-02", headers=admin_headers).get_json() == []
    assert csv_rows(client.get("/api/admin/settlements?format=csv", headers=admin_headers))[0][1] == "Cafeteria"

    txns = csv_rows(client.get("/api/admin/finance/transactions?format=csv&accountType=wallet", headers=admin_headers))
    assert txns[0][:3] == ["Id", "Time (campus)", "Account type"] and {r[2] for r in txns[1:]} == {"wallet"}
    assert client.get("/api/admin/finance/transactions?from=2020-01-01&to=2020-01-01", headers=admin_headers).get_json()[
        "transactions"] == []


# ---------------------------------------------------------------- migration
def test_migration_copies_older_job_answers_once(fresh_db, sql):
    import migrate

    sql("INSERT INTO courier_jobs (id, order_id, courier_id, pickup_from, drop_to, payout, status, accepted_at) "
        "VALUES ('j_old', 'JE-1042', 'u_cou', 'Central Canteen', 'Library', 150, 'accepted', '2026-11-16 12:20:00')")
    sql("INSERT INTO job_declines (job_id, courier_id) VALUES ('j_old', 'u_cou_2')")
    script = (REPO / "database" / "migrations" / "009_analytics_courier_performance.sql").read_text(encoding="utf-8")
    for _ in range(2):  # running it again adds nothing
        for statement in migrate.split_statements(script):
            sql(statement)
    assert sql("SELECT courier_id, response, created_at FROM job_offers WHERE job_id='j_old' ORDER BY response") == [
        {"courier_id": "u_cou", "response": "accepted", "created_at": sql("SELECT accepted_at FROM courier_jobs WHERE id='j_old'")[0]["accepted_at"]},
        {"courier_id": "u_cou_2", "response": "declined", "created_at": sql("SELECT created_at FROM courier_jobs WHERE id='j_old'")[0]["created_at"]},
    ]
    assert "waste" in sql("SHOW COLUMNS FROM inventory_movements LIKE 'reason'")[0]["Type"]


# ---------------------------------------------------------------- Phase 10 additions
def test_advanced_admin_analytics_are_database_backed(client, admin_headers, customer_headers, caf, sql):
    week = client.get("/api/admin/analytics?range=week", headers=admin_headers).get_json()
    for key in ("compare", "registrations", "retention", "riders", "finance", "complaints", "operations"):
        assert key in week, key
    # The previous period is the 7 days before, and the numbers match the database.
    assert week["compare"]["period"]["to"] < week["period"]["from"]
    customers = sql("SELECT COUNT(*) n FROM users WHERE role='customer'")[0]["n"]
    assert week["registrations"]["customer"]["total"] == customers
    approved = sql("""SELECT COUNT(*) n FROM users WHERE role='courier' AND verification_status='approved'
                      AND status='active'""")[0]["n"]
    assert week["riders"]["approved"] == approved
    pending = sql("SELECT COUNT(*) n FROM refunds WHERE status='pending'")[0]["n"]
    assert week["finance"]["pendingRefunds"]["count"] == pending
    placed = sql("SELECT COUNT(*) n FROM orders WHERE status='placed'")[0]["n"]
    assert week["operations"]["placed"] == placed
    # "All time" has nothing to compare with.
    assert client.get("/api/admin/analytics?range=all", headers=admin_headers).get_json()["compare"] is None
    # A new order in the period moves the numbers and the change.
    before = week["totals"]["orders"]
    client.post("/api/orders", json={"lines": [{"itemId": "m_kottu", "quantity": 1}], "fulfillment": "pickup",
                                     "payment": "wallet", "slot": "12:30", "notes": ""}, headers=customer_headers)
    after = client.get("/api/admin/analytics?range=week", headers=admin_headers).get_json()
    assert after["totals"]["orders"] == before + 1 and after["operations"]["placed"] == placed + 1
    # CSV reports, admin only.
    summary = csv_rows(client.get("/api/admin/analytics?range=week&format=csv&report=summary", headers=admin_headers))
    assert summary[0] == ["Metric", "Value", "Previous period", "Change"]
    assert ["Orders", str(before + 1)] == summary[1][:2]
    riders = csv_rows(client.get("/api/admin/analytics?range=week&format=csv&report=riders", headers=admin_headers))
    assert riders[0][:2] == ["Rank", "Rider"]
    assert client.get("/api/admin/analytics?format=csv&report=summary", headers=caf).status_code == 403
    # The cafeteria's own analytics compare with its previous period, and only its own orders.
    mine = client.get("/api/cafeteria/analytics?range=week", headers=caf).get_json()
    assert mine["compare"]["totals"].keys() >= {"orders", "revenue"} and "activeCustomers" not in mine["compare"]
