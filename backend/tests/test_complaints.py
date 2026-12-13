"""Customer complaints and complaint refunds (complaints.py, migration 028).

Owner's rule (13 Dec 2026): an admin may refund a delivered order's food to the customer's wallet,
taken from the cafeteria's J Eats balance, only with the cafeteria at fault, never more than the food
paid less earlier refunds, and never twice.
"""
import io
from decimal import Decimal

import pytest

from conftest import PNG, login


def headers(client, role, ident):
    res = login(client, role, ident)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


@pytest.fixture()
def caf(client):
    return headers(client, "cafeteria", "canteen@sjp.ac.lk")


@pytest.fixture()
def rider(client):
    return headers(client, "courier", "ari@sjp.ac.lk")


def place(client, customer_headers, fulfillment="delivery", payment="wallet"):
    res = client.post("/api/orders", json={
        "lines": [{"itemId": "m_kottu", "quantity": 2}], "fulfillment": fulfillment, "payment": payment,
        "destination": "Library", "slot": "12:30", "notes": ""}, headers=customer_headers)
    assert res.status_code in (200, 201), res.get_json()
    return res.get_json()["orders"][0]


@pytest.fixture()
def delivered(client, customer_headers, caf, rider, sql):
    order = place(client, customer_headers)
    for _ in range(3):
        order = client.post(f"/api/cafeteria/orders/{order['id']}/status", json={}, headers=caf).get_json()
    jid = order["jobId"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider).status_code == 200
    code = sql("SELECT handover_code FROM orders WHERE id=%s", (order["id"],))[0]["handover_code"]
    assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": code}, headers=rider).status_code == 200
    return sql("SELECT * FROM orders WHERE id=%s", (order["id"],))[0]


def wallet(sql, user="u_cus"):
    return Decimal(str(sql("SELECT balance FROM wallets WHERE user_id=%s", (user,))[0]["balance"]))


def vendor_balance(sql, vid):
    rows = sql("SELECT balance FROM finance_accounts WHERE id=%s", (f"vendor:{vid}",))
    return Decimal(str(rows[0]["balance"])) if rows else Decimal("0")


def complain(client, h, oid, **body):
    return client.post(f"/api/orders/{oid}/complaints",
                       json={"category": "missing_item", "description": "One kottu was missing from the bag.", **body},
                       headers=h)


def test_customer_opens_a_complaint_on_their_own_order_only(client, customer_headers, delivered, admin_headers, sql, caf):
    oid = delivered["id"]
    res = complain(client, customer_headers, oid, requestedAmount=100)
    assert res.status_code == 201, res.get_json()
    body = res.get_json()
    assert body["status"] == "open" and body["category"] == "missing_item" and body["requestedAmount"] == 100
    assert [e["kind"] for e in body["events"]] == ["created"]
    # One open complaint per order.
    assert complain(client, customer_headers, oid).status_code == 409
    # Validation.
    assert client.post(f"/api/orders/{oid}/complaints", json={"category": "nope", "description": "x" * 20},
                       headers=customer_headers).status_code in (400, 409)
    assert client.post(f"/api/orders/{oid}/complaints", json={"category": "other", "description": "short"},
                       headers=customer_headers).status_code == 400
    # Someone else's order, or another role: refused.
    other = headers(client, "customer", "ruwan.ops@sjp.ac.lk")
    assert complain(client, other, oid).status_code == 404
    cid = mine_id = client.get("/api/complaints/mine", headers=customer_headers).get_json()[0]["id"]
    assert client.get(f"/api/complaints/{mine_id}", headers=other).status_code == 404
    assert client.post(f"/api/complaints/{cid}/messages", json={"body": "hello"}, headers=other).status_code == 404
    assert client.get("/api/complaints/mine", headers=other).get_json() == []
    assert complain(client, caf, oid).status_code == 403
    assert sql("SELECT COUNT(*) n FROM notifications WHERE role='admin' AND type='complaint_new'")[0]["n"] == 1
    mine = client.get("/api/complaints/mine", headers=customer_headers).get_json()
    assert [m["orderId"] for m in mine] == [oid]
    # The cafeteria sees complaints about its orders, without contact details.
    [seen] = client.get("/api/cafeteria/complaints", headers=caf).get_json()
    assert seen["orderId"] == oid and "customerId" not in seen


def test_resolve_with_refund_moves_money_once_and_balances(client, customer_headers, delivered, admin_headers, sql):
    oid, vid = delivered["id"], delivered["vendor_id"]
    cid = complain(client, customer_headers, oid).get_json()["id"]
    detail = client.get(f"/api/complaints/{cid}", headers=admin_headers).get_json()
    food = Decimal(str(delivered["total"]))
    assert Decimal(str(detail["refundable"])) == food
    assert client.post(f"/api/admin/complaints/{cid}/investigate", json={"note": "Checking with the canteen."},
                       headers=admin_headers).get_json()["status"] == "investigating"
    w0, v0 = wallet(sql), vendor_balance(sql, vid)
    # Refund needs the cafeteria at fault, and can't exceed the food paid.
    assert client.post(f"/api/admin/complaints/{cid}/resolve", json={"response": "Sorry about that.", "fault": "rider",
                       "refundAmount": 50}, headers=admin_headers).status_code == 409
    assert client.post(f"/api/admin/complaints/{cid}/resolve", json={"response": "Sorry about that.", "fault": "cafeteria",
                       "refundAmount": float(food) + 1}, headers=admin_headers).status_code == 409
    assert client.post(f"/api/admin/complaints/{cid}/resolve", json={"response": "Sorry about that.", "fault": "cafeteria",
                       "refundAmount": "12.345"}, headers=admin_headers).status_code == 400
    res = client.post(f"/api/admin/complaints/{cid}/resolve", json={"response": "The canteen confirmed it. Sorry!",
                      "fault": "cafeteria", "refundAmount": 100}, headers=admin_headers)
    assert res.status_code == 200, res.get_json()
    out = res.get_json()
    assert out["status"] == "resolved" and out["refundAmount"] == 100 and out["fault"] == "cafeteria"
    assert wallet(sql) == w0 + 100 and vendor_balance(sql, vid) == v0 - 100
    [refund] = sql("SELECT * FROM refunds WHERE order_id=%s", (oid,))
    assert refund["kind"] == "complaint" and refund["complaint_id"] == cid and refund["status"] == "completed"
    assert refund["destination"] == "wallet" and Decimal(str(refund["amount"])) == 100
    assert sql("SELECT payment_status FROM orders WHERE id=%s", (oid,))[0]["payment_status"] == "part_refunded"
    # One balanced journal with a wallet row and a cafeteria row.
    j = sql("SELECT id FROM journal_entries WHERE idempotency_key=%s", (f"complaint-refund:{cid}",))
    assert len(j) == 1
    rows = sql("SELECT account_type, direction, amount, kind FROM financial_transactions WHERE journal_id=%s ORDER BY id",
               (j[0]["id"],))
    assert [(r["account_type"], r["direction"], r["kind"]) for r in rows] == [
        ("wallet", "credit", "complaint_refund"), ("vendor", "debit", "complaint_refund")]
    assert sql("SELECT kind, type, amount FROM wallet_transactions WHERE user_id='u_cus' AND label LIKE 'Complaint refund%%'") == [
        {"kind": "refund", "type": "credit", "amount": Decimal("100.00")}]
    # Closed: no second refund, no new messages; a later complaint on the order can't refund again.
    assert client.post(f"/api/admin/complaints/{cid}/resolve", json={"response": "Again please", "fault": "cafeteria",
                       "refundAmount": 10}, headers=admin_headers).status_code == 409
    assert client.post(f"/api/complaints/{cid}/messages", json={"body": "thanks"}, headers=customer_headers).status_code == 409
    cid2 = complain(client, customer_headers, oid, category="food_quality").get_json()["id"]
    assert client.get(f"/api/complaints/{cid2}", headers=admin_headers).get_json()["refundable"] == 0
    assert client.post(f"/api/admin/complaints/{cid2}/resolve", json={"response": "Refund once only.", "fault": "cafeteria",
                       "refundAmount": 10}, headers=admin_headers).status_code == 409
    # The ledger still reconciles.
    rec = client.get("/api/admin/finance/reconcile", headers=admin_headers).get_json()
    assert rec["ok"] is True, rec
    # Customer and cafeteria were told; the customer's refund history lists it.
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND title=%s", (f"Complaint resolved · {oid}",))[0]["n"] == 1
    assert sql("SELECT COUNT(*) n FROM notifications WHERE type='complaint_refund'")[0]["n"] >= 1
    hist = client.get("/api/me/refunds", headers=customer_headers).get_json()
    assert hist[0]["kind"] == "complaint" and hist[0]["complaintId"] == cid and hist[0]["orderId"] == oid
    admin_refunds = client.get("/api/admin/refunds", headers=admin_headers).get_json()
    assert any(r.get("complaintId") == cid for r in admin_refunds)


def test_reject_needs_a_reason_and_moves_nothing(client, customer_headers, delivered, admin_headers, sql):
    cid = complain(client, customer_headers, delivered["id"]).get_json()["id"]
    w0 = wallet(sql)
    assert client.post(f"/api/admin/complaints/{cid}/reject", json={}, headers=admin_headers).status_code == 400
    out = client.post(f"/api/admin/complaints/{cid}/reject", json={"response": "The order photo shows both items."},
                      headers=admin_headers).get_json()
    assert out["status"] == "rejected" and out["response"].startswith("The order photo")
    assert wallet(sql) == w0 and sql("SELECT COUNT(*) n FROM refunds")[0]["n"] == 0
    # A rejected complaint frees the order for a new one.
    assert complain(client, customer_headers, delivered["id"]).status_code == 201


def test_no_complaint_refund_on_cancelled_orders(client, customer_headers, caf, admin_headers, sql):
    order = place(client, customer_headers)
    client.post(f"/api/cafeteria/orders/{order['id']}/status", json={}, headers=caf)  # accepted
    assert client.post(f"/api/orders/{order['id']}/cancel", json={"reason": "Changed my mind"},
                       headers=customer_headers).status_code == 200
    cid = complain(client, customer_headers, order["id"], category="refund_issue",
                   description="I did not get my refund back yet.").get_json()["id"]
    res = client.post(f"/api/admin/complaints/{cid}/resolve", json={"response": "Refunding", "fault": "cafeteria",
                      "refundAmount": 10}, headers=admin_headers)
    assert res.status_code == 409 and "cancellation rules" in res.get_json()["error"]
    assert client.post(f"/api/admin/complaints/{cid}/resolve", json={"response": "Your 50% refund is in your wallet.",
                       "fault": "none"}, headers=admin_headers).get_json()["status"] == "resolved"


def test_messages_internal_notes_and_evidence(client, customer_headers, delivered, admin_headers, sql):
    cid = complain(client, customer_headers, delivered["id"]).get_json()["id"]
    client.post(f"/api/complaints/{cid}/messages", json={"body": "Canteen says it was packed.", "internal": True},
                headers=admin_headers)
    client.post(f"/api/complaints/{cid}/messages", json={"body": "Could you send a photo of the bag?"}, headers=admin_headers)
    mine = client.get(f"/api/complaints/{cid}", headers=customer_headers).get_json()
    bodies = [e.get("body") for e in mine["events"]]
    assert "Canteen says it was packed." not in bodies and "Could you send a photo of the bag?" in bodies
    admin_view = client.get(f"/api/complaints/{cid}", headers=admin_headers).get_json()
    assert "Canteen says it was packed." in [e.get("body") for e in admin_view["events"]]
    # Evidence: a real image, at most 3, readable by the owner and admins only.
    up = lambda name="bag.png", data=PNG: client.post(  # noqa: E731
        f"/api/complaints/{cid}/evidence", data={"file": (io.BytesIO(data), name)},
        headers=customer_headers, content_type="multipart/form-data")
    assert up(data=b"not an image").status_code == 400
    res = up()
    assert res.status_code == 201
    eid = res.get_json()["evidence"][0]["id"]
    assert client.get(f"/api/complaints/{cid}/evidence/{eid}", headers=customer_headers).status_code == 200
    assert client.get(f"/api/complaints/{cid}/evidence/{eid}", headers=admin_headers).status_code == 200
    up(), up()
    assert up().status_code == 409
    caf = headers(client, "cafeteria", "canteen@sjp.ac.lk")
    assert client.get(f"/api/complaints/{cid}/evidence/{eid}", headers=caf).status_code == 403
    assert client.get(f"/api/complaints/{cid}", headers=caf).status_code == 403


def test_admin_list_filters_and_csv(client, customer_headers, delivered, admin_headers):
    complain(client, customer_headers, delivered["id"])
    assert len(client.get("/api/admin/complaints?status=open", headers=admin_headers).get_json()) == 1
    assert client.get("/api/admin/complaints?status=resolved", headers=admin_headers).get_json() == []
    assert len(client.get("/api/admin/complaints?category=missing_item", headers=admin_headers).get_json()) == 1
    csv = client.get("/api/admin/complaints?format=csv", headers=admin_headers)
    assert csv.status_code == 200 and b"Complaint,Order" in csv.data
