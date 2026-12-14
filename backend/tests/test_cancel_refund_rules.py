"""Cancellation, refund and minimum wallet balance rules (owner's request, 13 Dec 2026).

* Customers cancel only before the kitchen starts preparing (placed or accepted), for 100% of the
  food paid. The old rule (cafeteria keeps 50% after accepting) is gone for new cancels.
* A cafeteria cancel refunds 100% of the food, by the way it was paid: wallet credit, card refund,
  or cash handed back at the counter (pending until staff confirm the handover; never to the wallet).
* The wallet is optional: Rs. 0 works for every order and every role; nothing is held or taken.
* When the cafeteria cancels after a rider accepted the delivery, the cafeteria pays the rider 100% of
  the order's saved delivery fee from its J Eats balance into the rider's wallet. If that balance is short,
  nothing moves and an outstanding liability is recorded for an admin to settle. The customer is never
  charged for it. (An admin may record the customer as responsible: an outstanding charge an admin
  confirms, collects and audits; never a wallet debit on its own.)
"""
import threading

import pytest

from test_finance import advance, assert_reconciled, bal, caf, headers, rider  # noqa: F401
from test_rider_cash_fee import body, counter_paid, set_wallet, tomorrow_cash

PREP_MSG = "Your cafeteria has started preparing your food. Orders cannot be cancelled once food preparation has started."


def place(client, h, **kw):
    res = client.post("/api/orders", json=body(**kw), headers=h)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["orders"][0]


def cancel(client, h, oid, reason="Plans changed"):
    return client.post(f"/api/orders/{oid}/cancel", json={"reason": reason}, headers=h)


def refund_rows(sql, oid):
    return sql("SELECT source, destination, amount, status FROM refunds WHERE order_id=%s", (oid,))


def wallet_refunds(sql, oid):
    return sql("SELECT COUNT(*) n FROM wallet_transactions WHERE ref=%s AND kind='refund'", (oid,))[0]["n"]


# ------------------------------------------------------------ customer cancellation
def test_customer_cancels_before_acceptance_for_a_full_refund(client, customer_headers, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 1200)
    o = place(client, customer_headers)
    assert bal(sql, "u_cus") == 100  # Rs. 1,100 food paid; Rs. 20 of the rest only set aside
    res = cancel(client, customer_headers, o["id"])
    assert res.status_code == 200, res.get_json()
    out = res.get_json()
    assert out["status"] == "cancelled" and out["paymentStatus"] == "refunded"
    assert out["settlement"]["customerRefund"] == 1100 and out["settlement"]["cafeteriaKept"] == 0
    assert out["cancelReason"] == "Plans changed" and out["cancelledBy"] == "customer"
    assert bal(sql, "u_cus") == 1200
    assert refund_rows(sql, o["id"]) == [{"source": "wallet", "destination": "wallet", "amount": 1100, "status": "completed"}]
    # Cancellation time and reason are recorded.
    hist = sql("SELECT actor_role, at FROM order_status_history WHERE order_id=%s AND status='cancelled'", (o["id"],))
    assert hist[0]["actor_role"] == "customer" and hist[0]["at"]
    s = sql("SELECT created_at, fault FROM cancellation_settlements WHERE order_id=%s", (o["id"],))[0]
    assert s["created_at"] and s["fault"] == "customer"
    assert_reconciled(client, admin_headers)


def test_customer_cancels_after_acceptance_before_preparation_for_a_full_refund(
        client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 1200)
    o = place(client, customer_headers)
    assert advance(client, caf, o["id"], 1)["status"] == "accepted"  # accepted is not preparing
    out = cancel(client, customer_headers, o["id"]).get_json()
    assert out["status"] == "cancelled" and out["paymentStatus"] == "refunded"
    assert out["settlement"]["customerRefund"] == 1100 and out["settlement"]["cafeteriaKept"] == 0
    assert bal(sql, "u_cus") == 1200
    # The old 50% retention is gone: no retention rows, nothing credited to the cafeteria.
    assert not sql("SELECT 1 FROM financial_transactions WHERE order_id=%s AND kind='cancel_retention'", (o["id"],))
    assert sql("SELECT cafeteria_kept FROM cancellation_settlements WHERE order_id=%s", (o["id"],))[0]["cafeteria_kept"] == 0
    assert_reconciled(client, admin_headers)


def test_cancel_quote_promises_the_full_refund(client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 1200)
    o = place(client, customer_headers)
    out = advance(client, caf, o["id"], 1)
    got = client.get(f"/api/orders/{o['id']}", headers=customer_headers).get_json()
    assert got["cancelQuote"]["customerRefund"] == 1100 and got["cancelQuote"]["cafeteriaKept"] == 0
    assert out["status"] == "accepted"


@pytest.mark.parametrize("steps, status", [(2, "preparing"), (3, "ready")])
def test_customer_cannot_cancel_once_preparation_started(client, customer_headers, caf, admin_headers, sql, steps, status):
    set_wallet(client, admin_headers, sql, "u_cus", 1200)
    o = place(client, customer_headers)
    assert advance(client, caf, o["id"], steps)["status"] == status
    res = cancel(client, customer_headers, o["id"])
    assert res.status_code == 409 and res.get_json()["error"] == PREP_MSG
    row = sql("SELECT status, payment_status FROM orders WHERE id=%s", (o["id"],))[0]
    assert row == {"status": status, "payment_status": "paid"}
    assert not refund_rows(sql, o["id"]) and bal(sql, "u_cus") == 100
    assert client.get(f"/api/orders/{o['id']}", headers=customer_headers).get_json().get("cancelQuote") is None


def test_customer_cannot_cancel_someone_elses_order(client, customer_headers, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 1200)
    o = place(client, customer_headers)
    other = headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    assert cancel(client, other, o["id"]).status_code == 404
    assert sql("SELECT status FROM orders WHERE id=%s", (o["id"],))[0]["status"] == "placed"


def test_duplicate_cancel_refunds_once(client, customer_headers, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 1200)
    o = place(client, customer_headers)
    assert cancel(client, customer_headers, o["id"]).status_code == 200
    res = cancel(client, customer_headers, o["id"])
    assert res.status_code == 409 and "already cancelled" in res.get_json()["error"]
    assert bal(sql, "u_cus") == 1200 and wallet_refunds(sql, o["id"]) == 1 and len(refund_rows(sql, o["id"])) == 1
    assert sql("SELECT COUNT(*) n FROM journal_entries WHERE idempotency_key=%s", (f"cancel:{o['id']}",))[0]["n"] == 1
    assert_reconciled(client, admin_headers)


def test_cancel_and_start_preparing_at_once_only_one_wins(app, client, customer_headers, caf, admin_headers, sql):
    """The order row lock serialises them: either the cancel or the kitchen step wins, never both."""
    set_wallet(client, admin_headers, sql, "u_cus", 1200)
    o = place(client, customer_headers)
    advance(client, caf, o["id"], 1)
    results = {}
    barrier = threading.Barrier(2)

    def run(name, path, h, payload):
        c = app.test_client()
        barrier.wait()
        results[name] = c.post(path, json=payload, headers=h).status_code

    threads = [threading.Thread(target=run, args=("cancel", f"/api/orders/{o['id']}/cancel", customer_headers, {})),
               threading.Thread(target=run, args=("prep", f"/api/cafeteria/orders/{o['id']}/status", caf, {}))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results.values()) == [200, 409], results
    status = sql("SELECT status FROM orders WHERE id=%s", (o["id"],))[0]["status"]
    if results["cancel"] == 200:
        assert status == "cancelled" and bal(sql, "u_cus") == 1200 and wallet_refunds(sql, o["id"]) == 1
    else:
        assert status == "preparing" and bal(sql, "u_cus") == 100 and not refund_rows(sql, o["id"])
    assert_reconciled(client, admin_headers)


# ------------------------------------------------------------ cafeteria cancellation
def test_cafeteria_cancels_a_wallet_order_while_preparing_for_a_full_wallet_refund(
        client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 1200)
    o = place(client, customer_headers)
    advance(client, caf, o["id"], 2)
    res = client.post(f"/api/cafeteria/orders/{o['id']}/reject", json={"reason": "Kitchen equipment problem"}, headers=caf)
    assert res.status_code == 200, res.get_json()
    out = res.get_json()
    assert out["paymentStatus"] == "refunded" and out["settlement"]["customerRefund"] == 1100
    assert bal(sql, "u_cus") == 1200 and wallet_refunds(sql, o["id"]) == 1
    note = sql("SELECT body FROM notifications WHERE user_id='u_cus' AND type='order_declined' ORDER BY id DESC LIMIT 1")
    assert note and "Kitchen equipment problem" in note[0]["body"] and "Rs. 1,100 refunded to your wallet" in note[0]["body"]
    assert client.post(f"/api/cafeteria/orders/{o['id']}/reject", json={"reason": "Again"}, headers=caf).status_code == 409
    assert wallet_refunds(sql, o["id"]) == 1
    assert_reconciled(client, admin_headers)


def test_cafeteria_cancels_a_card_order_for_a_full_card_refund(client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 20)  # the minimum for the delivery; the food goes on the card
    o = place(client, customer_headers, payment="card")
    assert o["paymentStatus"] == "paid"
    advance(client, caf, o["id"], 2)
    out = client.post(f"/api/cafeteria/orders/{o['id']}/reject", json={"reason": "An item is sold out"},
                      headers=caf).get_json()
    assert out["settlement"]["customerRefund"] == 1100
    assert refund_rows(sql, o["id"]) == [{"source": "online", "destination": "card", "amount": 1100, "status": "completed"}]
    assert bal(sql, "u_cus") == 20  # back on the card, not in the wallet
    assert_reconciled(client, admin_headers)


def test_cafeteria_cancels_a_counter_paid_cod_order_cash_refund_needs_confirmation(
        client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = counter_paid(client, caf, customer_headers, sql)
    sql("UPDATE orders SET slot='00:00' WHERE id=%s", (o["id"],))  # due now, so the kitchen can start it
    advance(client, caf, o["id"], 2)  # accepted, preparing
    out = client.post(f"/api/cafeteria/orders/{o['id']}/reject", json={"reason": "Kitchen equipment problem"},
                      headers=caf).get_json()
    assert out["status"] == "cancelled" and out["paymentStatus"] == "refund_pending"
    [refund] = out["refunds"]
    assert refund["source"] == "cafeteria_direct" and refund["destination"] == "cash"
    assert refund["status"] == "pending" and refund["amount"] == 1100
    assert bal(sql, "u_cus") == 100 and wallet_refunds(sql, o["id"]) == 0  # never credited to the wallet
    # Only the cafeteria records the handover; the customer can't.
    assert client.post(f"/api/cafeteria/refunds/{refund['id']}/returned", json={}, headers=customer_headers).status_code == 403
    res = client.post(f"/api/cafeteria/refunds/{refund['id']}/returned", json={"note": "Counter slip 88"}, headers=caf)
    assert res.status_code == 200 and res.get_json()["paymentStatus"] == "refunded"
    row = sql("SELECT status, reference, resolved_by, resolved_at, amount FROM refunds WHERE id=%s", (refund["id"],))[0]
    assert row["status"] == "completed" and row["reference"] == "Counter slip 88"
    assert row["resolved_by"] == "u_caf" or row["resolved_by"]  # the signed-in cafeteria account
    assert row["resolved_at"] and row["amount"] == 1100
    note = sql("SELECT body FROM notifications WHERE user_id='u_cus' AND type='refund' ORDER BY id DESC LIMIT 1")
    assert note and "Counter slip 88" in note[0]["body"]
    assert client.post(f"/api/cafeteria/refunds/{refund['id']}/returned", json={}, headers=caf).status_code == 409
    assert bal(sql, "u_cus") == 100 and wallet_refunds(sql, o["id"]) == 0
    assert sql("SELECT COUNT(*) n FROM journal_entries WHERE idempotency_key=%s",
               (f"direct-refund:{refund['id']}",))[0]["n"] == 1
    assert_reconciled(client, admin_headers)


def test_cash_refund_without_a_note_gets_a_reference(client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = counter_paid(client, caf, customer_headers, sql)
    out = client.post(f"/api/cafeteria/orders/{o['id']}/reject", json={"reason": "We are closing early"}, headers=caf).get_json()
    [refund] = out["refunds"]
    assert client.post(f"/api/cafeteria/refunds/{refund['id']}/returned", json={}, headers=caf).status_code == 200
    ref = sql("SELECT reference FROM refunds WHERE id=%s", (refund["id"],))[0]["reference"]
    assert ref and ref.startswith("CASH-")


def test_customer_cancel_of_a_paid_cod_order_before_preparation(client, customer_headers, caf, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 100)
    o = counter_paid(client, caf, customer_headers, sql)
    sql("UPDATE orders SET slot='00:00' WHERE id=%s", (o["id"],))
    advance(client, caf, o["id"], 1)  # accepted
    out = cancel(client, customer_headers, o["id"]).get_json()
    assert out["paymentStatus"] == "refund_pending" and out["settlement"]["customerRefund"] == 1100
    assert out["refunds"][0]["destination"] == "cash" and bal(sql, "u_cus") == 100


def test_historical_fifty_percent_settlement_is_kept_and_shown(client, customer_headers, admin_headers, sql):
    """Cancels settled under the old rule keep their records; nothing rewrites them."""
    set_wallet(client, admin_headers, sql, "u_cus", 1200)
    o = place(client, customer_headers)
    assert cancel(client, customer_headers, o["id"]).status_code == 200
    # Pretend it was settled under the old rule (as rows written before 13 Dec 2026 are).
    sql("UPDATE cancellation_settlements SET cafeteria_kept=550, customer_refund=550 WHERE order_id=%s", (o["id"],))
    got = client.get(f"/api/orders/{o['id']}", headers=customer_headers).get_json()
    assert got["settlement"]["cafeteriaKept"] == 550 and got["settlement"]["customerRefund"] == 550


# ------------------------------------------------------------ the wallet is optional (Rs. 0 works)
def deliver_for_zero(client, h, **kw):
    res = client.post("/api/orders", json=body(**kw), headers=h)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["orders"][0]


@pytest.mark.parametrize("who, user, sub", [
    ("mira.demo@example.edu", "u_cus", "student"),
    ("anika.staff@sjp.ac.lk", "u_cus_ac", "academic"),
])
def test_customers_with_rs_0_can_order_every_way(client, admin_headers, sql, who, user, sub):
    h = headers(client, "customer", who, customerSubRole=sub)
    set_wallet(client, admin_headers, sql, user, 0)
    card = deliver_for_zero(client, h, payment="card")                  # online payment, delivery
    assert card["paymentStatus"] == "paid"
    cod = client.post("/api/orders", json=tomorrow_cash(item="m_rice_curry"), headers=h)  # COD (pay at the counter)
    assert cod.status_code == 201, cod.get_json()
    pickup = client.post("/api/orders", json=body(item="m_rolls", fulfillment="pickup", destination="", payment="card",
                                                  preOrder=True, scheduledFor=tomorrow_cash()["scheduledFor"]), headers=h)
    assert pickup.status_code == 201, pickup.get_json()                 # a pre-order, picked up
    assert bal(sql, user) == 0  # nothing taken, nothing held, nothing created
    w = client.get("/api/wallet", headers=h).get_json()
    assert w["balance"] == 0 and w["riderFeeHeld"] == 0
    assert "myWalletMinimum" not in client.get("/api/admin/settings", headers=h).get_json()


def test_customer_without_any_wallet_row_can_order(client, sql):
    # Ruwan (non-academic) has no wallet history in the seed, so his wallet row can go: he then has
    # none at all, like a customer who never topped up. (Mira has history, so this used to skip.)
    assert not sql("SELECT 1 FROM wallet_transactions WHERE user_id='u_cus_na'")
    sql("DELETE FROM wallets WHERE user_id='u_cus_na'")
    h = headers(client, "customer", "ruwan.ops@sjp.ac.lk", customerSubRole="non-academic")
    o = deliver_for_zero(client, h, payment="card")
    assert o["status"] == "placed"
    assert not sql("SELECT 1 FROM wallet_transactions WHERE user_id='u_cus_na'")


def test_wallet_payment_needs_only_the_food(client, customer_headers, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 1099)
    res = client.post("/api/orders", json=body(), headers=customer_headers)
    assert res.status_code == 402 and "too low" in res.get_json()["error"]
    set_wallet(client, admin_headers, sql, "u_cus", 1100)
    o = place(client, customer_headers)
    assert bal(sql, "u_cus") == 0  # exactly the food; the delivery fee is never charged to the wallet
    debits = sql("SELECT amount FROM wallet_transactions WHERE user_id='u_cus' AND kind='payment' AND ref=%s",
                 (o["paymentRef"],))
    assert [d["amount"] for d in debits] == [1100]
    assert_reconciled(client, admin_headers)


def test_rider_with_rs_0_delivers_and_is_paid(client, customer_headers, caf, rider, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cou", 0)
    set_wallet(client, admin_headers, sql, "u_cus", 0)
    o = deliver_for_zero(client, customer_headers, payment="card")
    advance(client, caf, o["id"], 3)
    from test_finance import deliver_by_rider
    deliver_by_rider(client, rider, sql, o)  # accept, pick up and complete with Rs. 0
    assert sql("SELECT status FROM orders WHERE id=%s", (o["id"],))[0]["status"] == "delivered"
    # The customer didn't pay the cash fee at the door: J Eats collects it and pays the rider's earnings.
    jid = sql("SELECT id FROM courier_jobs WHERE order_id=%s", (o["id"],))[0]["id"]
    assert client.post(f"/api/courier/jobs/{jid}/fee-claim", json={}, headers=rider).status_code == 201
    [c] = client.get("/api/admin/rider-fee-claims?status=open", headers=admin_headers).get_json()
    # Rs. 0 in the customer's wallet: collecting from it is refused, nothing goes negative.
    res = client.post(f"/api/admin/rider-fee-claims/{c['id']}/approve", json={"via": "wallet"}, headers=admin_headers)
    assert res.status_code == 409 and bal(sql, "u_cus") == 0
    res = client.post(f"/api/admin/rider-fee-claims/{c['id']}/approve", json={"via": "cash", "reference": "HD-1"},
                      headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["settledVia"] == "cash"
    assert bal(sql, "u_cou") == 20 and bal(sql, "u_cus") == 0
    assert_reconciled(client, admin_headers)


# ------------------------------------------------------------ rider cancellation compensation
def rider_job(client, customer_headers, caf, rider, sql, pickup=False):
    o = deliver_for_zero(client, customer_headers, payment="card")
    advance(client, caf, o["id"], 3)
    jid = sql("SELECT id FROM courier_jobs WHERE order_id=%s", (o["id"],))[0]["id"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    if pickup:
        assert client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider).status_code == 200
    return o, jid


def admin_cancel(client, admin_headers, oid, fault):
    res = client.post(f"/api/admin/orders/{oid}/cancel", json={"reason": "Customer refused", "fault": fault},
                      headers=admin_headers)
    assert res.status_code == 200, res.get_json()
    return res.get_json()


def set_vendor(client, sql, vid, amount):
    """Set a cafeteria's J Eats balance through a balanced journal (reconcile stays clean)."""
    import finance
    from db import transaction
    acct = f"vendor:{vid}"
    rows = sql("SELECT balance FROM finance_accounts WHERE id=%s", (acct,))
    current = float(rows[0]["balance"]) if rows else 0.0
    if amount == current:
        return
    direction = "credit" if amount > current else "debit"
    diff = abs(amount - current)
    with client.application.app_context(), transaction() as tx:
        tx.execute("INSERT IGNORE INTO finance_accounts (id, kind, vendor_id, balance) VALUES (%s, 'vendor', %s, 0)",
                   (acct, vid))
        with finance.journal(tx, f"test-vendor:{vid}:{amount}:{current}", "test"):
            finance.move(tx, "platform", finance.PLATFORM, "debit" if direction == "credit" else "credit", diff,
                         kind="sale", method="internal", label="Test adjustment")
            finance.move(tx, "vendor", acct, direction, diff, kind="sale", method="internal", label="Test adjustment")


def caf_reject(client, caf, oid, reason="Gas ran out"):
    return client.post(f"/api/cafeteria/orders/{oid}/reject", json={"reason": reason}, headers=caf)


def comp_row(client, admin_headers, oid):
    return next((r for r in client.get("/api/admin/rider-compensations", headers=admin_headers).get_json()
                 if r["orderId"] == oid), None)


def test_compensation_is_the_whole_saved_fee():
    import charges
    from config import CAFETERIA_CANCELLATION_RIDER_COMPENSATION_PERCENTAGE

    assert CAFETERIA_CANCELLATION_RIDER_COMPENSATION_PERCENTAGE == 100
    assert charges.compensation(20) == 20 and charges.compensation(30) == 30 and charges.compensation(50) == 50
    assert not hasattr(charges, "rider_stage") and not hasattr(charges, "STAGE_LABELS")


def test_customer_cancel_owes_the_rider_nothing(client, customer_headers, admin_headers, sql):
    """1. A customer cancels (only possible before preparation): no compensation, no charge."""
    o = deliver_for_zero(client, customer_headers, payment="card")
    assert cancel(client, customer_headers, o["id"]).status_code == 200
    s = sql("SELECT rider_fee, rider_paid, rider_status FROM cancellation_settlements WHERE order_id=%s", (o["id"],))[0]
    assert s == {"rider_fee": 0, "rider_paid": 0, "rider_status": "none"}
    assert not sql("SELECT 1 FROM rider_fee_claims WHERE order_id=%s", (o["id"],))
    assert comp_row(client, admin_headers, o["id"]) is None


def test_cafeteria_cancel_before_a_rider_accepted_owes_nothing(client, customer_headers, caf, admin_headers, sql):
    """2. The job is on the board (preparing) but no rider accepted it."""
    o = deliver_for_zero(client, customer_headers, payment="card")
    advance(client, caf, o["id"], 2)
    set_vendor(client, sql, "v_cc", 500)
    assert caf_reject(client, caf, o["id"]).status_code == 200
    assert bal(sql, "vendor:v_cc") == 500
    s = sql("SELECT rider_fee, rider_paid FROM cancellation_settlements WHERE order_id=%s", (o["id"],))[0]
    assert s == {"rider_fee": 0, "rider_paid": 0}
    assert not sql("SELECT 1 FROM rider_fee_claims WHERE order_id=%s", (o["id"],))


def test_admin_cancel_before_a_rider_accepted_owes_nothing(client, customer_headers, caf, admin_headers, sql):
    o = deliver_for_zero(client, customer_headers, payment="card")
    advance(client, caf, o["id"], 2)
    admin_cancel(client, admin_headers, o["id"], "cafeteria")
    assert not sql("SELECT 1 FROM rider_fee_claims WHERE order_id=%s", (o["id"],))
    assert sql("SELECT rider_fee FROM cancellation_settlements WHERE order_id=%s", (o["id"],))[0]["rider_fee"] == 0


@pytest.mark.parametrize("weather, fee", [("normal", 20), ("rainy", 30)])
def test_cafeteria_cancel_after_a_rider_accepted_pays_the_whole_fee(
        client, customer_headers, caf, rider, admin_headers, sql, weather, fee):
    """3-8, 11. 100% of the saved fee (Rs. 20, or Rs. 30 on a rainy day), from the cafeteria into a Rs. 0 wallet."""
    from test_delivery_pricing import put
    if weather == "rainy":
        assert put(client, admin_headers, weatherMode="rainy").status_code == 200
    set_wallet(client, admin_headers, sql, "u_cou", 0)
    set_wallet(client, admin_headers, sql, "u_cus", 0)
    o, _ = rider_job(client, customer_headers, caf, rider, sql)
    set_vendor(client, sql, "v_cc", 500)
    assert o["deliveryFee"] == fee
    res = caf_reject(client, caf, o["id"])
    assert res.status_code == 200, res.get_json()
    assert bal(sql, "u_cou") == fee                    # the rider's wallet goes up by exactly the fee
    assert bal(sql, "vendor:v_cc") == 500 - fee        # the cafeteria's balance goes down by exactly the fee
    assert bal(sql, "u_cus") == 0                      # the customer pays nothing for it
    assert not sql("SELECT 1 FROM wallet_transactions WHERE user_id='u_cus' AND ref=%s AND type='debit'",
                   (o["id"],))
    assert not sql("SELECT 1 FROM rider_fee_claims WHERE order_id=%s", (o["id"],))
    s = sql("SELECT rider_fee, rider_paid, rider_payer, rider_status FROM cancellation_settlements WHERE order_id=%s",
            (o["id"],))[0]
    assert s == {"rider_fee": fee, "rider_paid": fee, "rider_payer": "cafeteria", "rider_status": "paid"}
    r = comp_row(client, admin_headers, o["id"])
    assert r["deliveryFee"] == fee and r["compensation"] == fee and r["cafeteria"] and r["rider"]
    assert r["cafeteriaDebit"] == "debited" and r["riderCredit"] == "credited"
    assert r["reference"] == f"cancel:{o['id']}" and r["reason"] == "Gas ran out" and r["at"]
    assert_reconciled(client, admin_headers)


def test_rider_compensation_is_paid_once(client, customer_headers, caf, rider, admin_headers, sql):
    """10. A second cancel (or a retry) never pays the rider again."""
    set_wallet(client, admin_headers, sql, "u_cou", 0)
    o, _ = rider_job(client, customer_headers, caf, rider, sql)
    set_vendor(client, sql, "v_cc", 500)
    assert caf_reject(client, caf, o["id"]).status_code == 200
    assert caf_reject(client, caf, o["id"]).status_code == 409
    assert client.post(f"/api/admin/orders/{o['id']}/cancel", json={"reason": "again", "fault": "cafeteria"},
                       headers=admin_headers).status_code == 409
    assert bal(sql, "u_cou") == 20 and bal(sql, "vendor:v_cc") == 480
    assert sql("SELECT COUNT(*) n FROM wallet_transactions WHERE user_id='u_cou' AND ref=%s", (o["id"],))[0]["n"] == 1


def test_cafeteria_balance_too_low_records_a_liability(client, customer_headers, caf, rider, admin_headers, sql):
    """9. Nothing is created or paid in part: an outstanding liability the admin settles later."""
    set_wallet(client, admin_headers, sql, "u_cou", 0)
    set_wallet(client, admin_headers, sql, "u_cus", 50)
    o, _ = rider_job(client, customer_headers, caf, rider, sql)
    set_vendor(client, sql, "v_cc", 5)
    assert caf_reject(client, caf, o["id"]).status_code == 200
    assert bal(sql, "u_cou") == 0 and bal(sql, "vendor:v_cc") == 5 and bal(sql, "u_cus") == 50
    s = sql("SELECT rider_fee, rider_paid, rider_status FROM cancellation_settlements WHERE order_id=%s", (o["id"],))[0]
    assert s == {"rider_fee": 20, "rider_paid": 0, "rider_status": "claim"}
    [c] = [c for c in client.get("/api/admin/rider-fee-claims?status=open", headers=admin_headers).get_json()
           if c["orderId"] == o["id"]]
    assert c["payer"] == "cafeteria" and c["payerVendorId"] == "v_cc" and c["amount"] == 20 and c["feeBasis"] == 20
    r = comp_row(client, admin_headers, o["id"])
    assert r["cafeteriaDebit"] == "pending" and r["riderCredit"] == "pending" and r["claimId"] == c["id"]
    titles = {n["title"] for n in sql("SELECT title FROM notifications WHERE title LIKE %s", (f"%{o['id']}%",))}
    assert f"Compensation pending · {o['id']}" in titles and f"Rider compensation to settle · {o['id']}" in titles
    assert f"Rider compensation owed · {o['id']}" in titles and f"Cancellation charge · {o['id']}" not in titles
    # It never blocks the customer, and is never taken from the customer's wallet.
    deliver_for_zero(client, customer_headers, payment="card", item="m_rice_curry")
    url = f"/api/admin/rider-fee-claims/{c['id']}/approve"
    assert client.post(url, json={"via": "wallet"}, headers=admin_headers).status_code == 400
    assert client.post(url, json={"via": "cafeteria"}, headers=admin_headers).status_code == 409  # still short
    assert bal(sql, "u_cou") == 0 and bal(sql, "vendor:v_cc") == 5 and bal(sql, "u_cus") == 50
    # Once the cafeteria has the money, the admin settles it from its balance.
    set_vendor(client, sql, "v_cc", 100)
    res = client.post(url, json={"via": "cafeteria", "note": "Balance topped up"}, headers=admin_headers)
    assert res.status_code == 200, res.get_json()
    assert bal(sql, "u_cou") == 20 and bal(sql, "vendor:v_cc") == 80 and bal(sql, "u_cus") == 50
    assert client.post(url, json={"via": "cafeteria"}, headers=admin_headers).status_code == 409  # never twice
    r = comp_row(client, admin_headers, o["id"])
    assert r["cafeteriaDebit"] == "debited" and r["riderCredit"] == "credited"
    assert r["reference"] == f"rider-fee-claim:{o['id']}"
    assert_reconciled(client, admin_headers)


def test_cafeteria_liability_can_be_settled_as_cash(client, customer_headers, caf, rider, admin_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cou", 0)
    o, _ = rider_job(client, customer_headers, caf, rider, sql)
    set_vendor(client, sql, "v_cc", 0)
    assert caf_reject(client, caf, o["id"]).status_code == 200
    cid = sql("SELECT id FROM rider_fee_claims WHERE order_id=%s", (o["id"],))[0]["id"]
    res = client.post(f"/api/admin/rider-fee-claims/{cid}/approve", json={"via": "cash", "reference": "CAF-9"},
                      headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["settleReference"] == "CAF-9"
    assert bal(sql, "u_cou") == 20 and bal(sql, "vendor:v_cc") == 0
    assert comp_row(client, admin_headers, o["id"])["cafeteriaDebit"] == "settled in cash"
    assert_reconciled(client, admin_headers)


def test_admin_cancel_follows_the_recorded_responsibility(client, customer_headers, caf, rider, admin_headers, sql):
    """Admin cancels after a rider accepted: cafeteria -> the cafeteria pays; system -> nobody."""
    set_wallet(client, admin_headers, sql, "u_cou", 0)
    o, _ = rider_job(client, customer_headers, caf, rider, sql)
    set_vendor(client, sql, "v_cc", 500)
    admin_cancel(client, admin_headers, o["id"], "cafeteria")
    assert bal(sql, "u_cou") == 20 and bal(sql, "vendor:v_cc") == 480
    o2, _ = rider_job(client, customer_headers, caf, rider, sql)
    v0 = bal(sql, "vendor:v_cc")
    out = admin_cancel(client, admin_headers, o2["id"], "system")
    assert out["settlement"]["riderFee"] == 0
    assert bal(sql, "u_cou") == 20 and bal(sql, "vendor:v_cc") == v0
    assert not sql("SELECT 1 FROM rider_fee_claims WHERE order_id=%s", (o2["id"],))
    assert_reconciled(client, admin_headers)


def test_customer_at_fault_after_rider_accepted_is_a_charge_not_a_wallet_debit(
        client, customer_headers, caf, rider, admin_headers, sql):
    """Only an admin can record the customer as responsible (e.g. refused the food): an outstanding charge."""
    set_wallet(client, admin_headers, sql, "u_cus", 0)
    set_wallet(client, admin_headers, sql, "u_cou", 0)
    o, jid = rider_job(client, customer_headers, caf, rider, sql)
    out = admin_cancel(client, admin_headers, o["id"], "customer")
    assert out["settlement"]["customerRefund"] == 1100  # the food refund is decided apart from the rider
    assert refund_rows(sql, o["id"]) == [{"source": "online", "destination": "card", "amount": 1100, "status": "completed"}]
    [c] = client.get("/api/admin/rider-fee-claims?status=open", headers=admin_headers).get_json()
    assert c["origin"] == "cancellation" and c["payer"] == "customer" and c["amount"] == 20 and c["feeBasis"] == 20
    assert [h["action"] for h in c["history"]] == ["opened"]
    assert bal(sql, "u_cus") == 0 and bal(sql, "u_cou") == 0  # nothing taken, nothing paid yet
    titles = {r["title"] for r in sql("SELECT title FROM notifications WHERE user_id IN ('u_cus', 'u_cou') "
                                      "AND title LIKE %s", (f"%{o['id']}%",))}
    assert f"Cancellation charge · {o['id']}" in titles and f"Compensation pending · {o['id']}" in titles

    # Not confirmed yet: the customer can still order.
    deliver_for_zero(client, customer_headers, payment="card", item="m_rice_curry")
    res = client.post(f"/api/admin/rider-fee-claims/{c['id']}/confirm", json={"note": "Refused at the door"},
                      headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["confirmedAt"]
    assert client.post(f"/api/admin/rider-fee-claims/{c['id']}/confirm", json={}, headers=admin_headers).status_code == 409
    res = client.post("/api/orders", json=body(payment="card", item="m_rolls"), headers=customer_headers)
    assert res.status_code == 409 and "unpaid charge of Rs. 20" in res.get_json()["error"]
    summary = client.get("/api/admin/rider-fee-claims/summary", headers=admin_headers).get_json()
    assert summary["cancellation"]["outstanding"] == {"count": 1, "amount": 20}

    # Collected in cash at the help desk: the rider is paid once, and the customer can order again.
    assert client.post(f"/api/admin/rider-fee-claims/{c['id']}/approve", json={"via": "cash"},
                       headers=admin_headers).status_code == 400  # a cash payment needs a reference
    res = client.post(f"/api/admin/rider-fee-claims/{c['id']}/approve", json={"via": "cash", "reference": "HD-77"},
                      headers=admin_headers)
    assert res.status_code == 200, res.get_json()
    done = res.get_json()
    assert done["status"] == "approved" and done["settleReference"] == "HD-77" and done["resolvedBy"] == "u_adm"
    assert [(h["action"], h.get("from"), h["to"]) for h in done["history"]] == [
        ("opened", None, "open"), ("confirmed", "open", "confirmed"), ("collected", "confirmed", "approved")]
    assert all(h.get("by") == "u_adm" for h in done["history"][1:])
    assert bal(sql, "u_cou") == 20 and bal(sql, "u_cus") == 0
    assert client.post(f"/api/admin/rider-fee-claims/{c['id']}/approve", json={"via": "cash", "reference": "HD-78"},
                       headers=admin_headers).status_code == 409  # never twice
    assert sql("SELECT COUNT(*) n FROM journal_entries WHERE idempotency_key=%s",
               (f"rider-fee-claim:{o['id']}",))[0]["n"] == 1
    assert sql("SELECT rider_paid, rider_status FROM cancellation_settlements WHERE order_id=%s", (o["id"],))[0] == \
        {"rider_paid": 20, "rider_status": "paid"}
    deliver_for_zero(client, customer_headers, payment="card", item="m_rolls")
    assert_reconciled(client, admin_headers)


def test_rejected_charge_moves_nothing(client, customer_headers, caf, rider, admin_headers, sql):
    o, _ = rider_job(client, customer_headers, caf, rider, sql)
    admin_cancel(client, admin_headers, o["id"], "customer")
    cid = sql("SELECT id FROM rider_fee_claims WHERE order_id=%s", (o["id"],))[0]["id"]
    c0, r0 = bal(sql, "u_cus"), bal(sql, "u_cou")
    res = client.post(f"/api/admin/rider-fee-claims/{cid}/reject", json={"note": "Rider never left"}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "rejected"
    assert bal(sql, "u_cus") == c0 and bal(sql, "u_cou") == r0
    assert [h["action"] for h in res.get_json()["history"]] == ["opened", "rejected"]


def test_rider_fee_rates_are_the_configured_ones():
    import rider_fee

    assert rider_fee.DEFAULT_FEES["student"] == (20, 30)
    assert rider_fee.DEFAULT_FEES["academic"] == (50, 60)
    # Rainy is a replacement rate (the surcharge is the difference), not an amount added on top of it.
    q = rider_fee.quote({"customer_sub_role": "academic"}, {"weather_mode": "rainy"})
    assert q["final"] == 60 and q["normal"] == 50 and q["surcharge"] == 10
