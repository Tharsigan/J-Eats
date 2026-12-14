"""Customer receipts (receipts.py, GET /api/orders/<id>/receipt-data): built from stored records only,
visible to the order's own customer (or an admin), never marking anything paid, and stable across
repeated requests."""
from test_counter_payment import place as place_cash, verify
from test_finance import advance, caf, headers, no_cutoff, notify, payhere, place, rider  # noqa: F401
from test_rider_cash_fee import set_wallet


def get(client, h, oid):
    return client.get(f"/api/orders/{oid}/receipt-data", headers=h)


def test_wallet_order_gets_a_payment_receipt_from_stored_records(client, customer_headers, sql):
    body = place(client, customer_headers, qty=2, notes="no onions")
    oid = body["orders"][0]["id"]
    res = get(client, customer_headers, oid)
    assert res.status_code == 200, res.get_json()
    r = res.get_json()
    line = sql("SELECT unit_price, qty FROM order_lines WHERE order_id=%s", (oid,))[0]
    order = sql("SELECT total, payment_ref FROM orders WHERE id=%s", (oid,))[0]
    assert r["kind"] == "payment" and r["receiptNumber"] == f"RC-{oid[3:]}" and r["orderId"] == oid
    assert r["currency"] == "LKR"
    name = sql("SELECT name FROM menu_items WHERE id='m_kottu'")[0]["name"]
    assert r["items"] == [{"name": name, "qty": 2, "unitPrice": float(line["unit_price"]),
                           "amount": float(line["unit_price"]) * 2}]
    assert r["total"] == float(order["total"]) == r["amountPaid"]
    assert r["subtotal"] == float(line["unit_price"]) * line["qty"]
    assert r["payment"]["reference"] == order["payment_ref"]
    assert r["payment"]["method"] == "wallet" and r["payment"]["statusLabel"] == "Paid"
    assert r["paidAt"] and r["placedAt"]
    assert r["customer"]["name"] == "Mira Sen"
    assert r["customer"]["email"] == "mi•••@example.edu"  # masked, never the full address
    assert "phone" not in str(r) and "handover" not in str(r).lower() and "no onions" not in str(r)
    # The same receipt every time: no new number per download.
    assert get(client, customer_headers, oid).get_json() == r


def test_only_the_own_customer_or_an_admin_can_read_a_receipt(client, customer_headers, admin_headers, caf, rider):
    oid = place(client, customer_headers)["orders"][0]["id"]
    other = headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    res = get(client, other, oid)
    assert res.status_code == 404 and "Mira" not in res.get_data(as_text=True)
    assert get(client, caf, oid).status_code == 404  # the cafeteria and riders don't get payment details
    assert get(client, rider, oid).status_code == 404
    assert get(client, {}, oid).status_code == 401
    assert get(client, admin_headers, oid).status_code == 200
    # A made-up order looks exactly like someone else's.
    assert get(client, customer_headers, "JE-99999").status_code == 404
    assert get(client, customer_headers, "JE-1' OR 1=1").status_code == 404


def test_receipt_never_marks_a_card_order_paid_before_the_gateway_confirms(client, payhere, customer_headers, sql):
    body = place(client, customer_headers, payment="card")
    oid, ref = body["orders"][0]["id"], body["paymentRef"]
    res = get(client, customer_headers, oid)
    assert res.status_code == 409 and res.get_json()["code"] == "payment_pending"
    assert sql("SELECT payment_status FROM orders WHERE id=%s", (oid,)) == [{"payment_status": "pending"}]
    assert sql("SELECT status FROM payments WHERE ref=%s", (ref,)) == [{"status": "pending"}]
    # PayHere's verified notification is what makes it paid.
    assert notify(client, ref, 1100).status_code == 200
    r = get(client, customer_headers, oid).get_json()
    assert r["kind"] == "payment" and r["payment"]["statusLabel"] == "Paid"
    assert r["payment"]["reference"] == ref and r["payment"]["gatewayReference"] == "320025071278"
    assert r["payment"]["methodLabel"] == "Online payment · PayHere" and r["amountPaid"] == 1100
    assert r["payment"]["test"] is False
    paid_at = sql("SELECT paid_at FROM payments WHERE ref=%s", (ref,))[0]["paid_at"]
    assert r["paidAt"].startswith(paid_at.strftime("%Y-%m-%dT%H:%M"))


def test_failed_card_payment_has_no_receipt(client, payhere, customer_headers):
    body = place(client, customer_headers, payment="card")
    assert notify(client, body["paymentRef"], 1100, status="-2").status_code == 200
    res = get(client, customer_headers, body["orders"][0]["id"])
    assert res.status_code == 409 and res.get_json()["code"] == "payment_failed"


def test_cod_order_is_an_order_receipt_until_the_counter_records_the_payment(client, customer_headers, caf,
                                                                             admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = place_cash(client, customer_headers)["orders"][0]
    r = get(client, customer_headers, o["id"]).get_json()
    assert r["kind"] == "order" and r["amountPaid"] == 0
    assert r["payment"]["status"] == "pending" and r["payment"]["statusLabel"] == "Awaiting counter payment"
    assert "paidAt" not in r and r["deliveryFeeInTotal"] is False
    assert verify(client, caf, o["id"], receipt="R-7781").status_code == 200
    r2 = get(client, customer_headers, o["id"]).get_json()
    assert r2["kind"] == "payment" and r2["payment"]["statusLabel"] == "Paid" and r2["amountPaid"] == 1100
    assert r2["payment"]["counterReceipt"] == "R-7781" and r2["paidAt"]
    assert r2["receiptNumber"] == r["receiptNumber"]  # one number for the order, before and after payment


def test_cash_pickup_is_paid_only_once_collected(client, customer_headers, caf, no_cutoff):
    oid = place(client, customer_headers, payment="cash")["orders"][0]["id"]
    r = get(client, customer_headers, oid).get_json()
    assert r["kind"] == "order" and r["payment"]["statusLabel"] == "Payment due on pickup"
    advance(client, caf, oid, 4)  # accepted, preparing, ready, collected
    r = get(client, customer_headers, oid).get_json()
    assert r["kind"] == "payment" and r["payment"]["statusLabel"] == "Paid" and r["paidAt"]


def test_cancelled_unpaid_order_has_no_receipt_and_refunds_are_listed(client, customer_headers, no_cutoff):
    oid = place(client, customer_headers, payment="cash")["orders"][0]["id"]
    client.post(f"/api/orders/{oid}/cancel", json={"reason": "Changed my mind"}, headers=customer_headers)
    res = get(client, customer_headers, oid)
    assert res.status_code == 409 and res.get_json()["code"] == "not_charged"
    paid = place(client, customer_headers)["orders"][0]["id"]
    client.post(f"/api/orders/{paid}/cancel", json={"reason": "Changed my mind"}, headers=customer_headers)
    r = get(client, customer_headers, paid).get_json()
    assert r["kind"] == "payment" and r["payment"]["statusLabel"] == "Refunded"
    assert r["refunds"][0]["amount"] == r["total"] and r["refunds"][0]["destination"] == "wallet"
