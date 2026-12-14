"""Phase 5: notification types and categories, preferences, paging, delete, event emails and the live stream."""
import json

import pytest

from conftest import login


def headers(client, role, ident, **extra):
    res = login(client, role, ident, **extra)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


@pytest.fixture()
def caf(client):
    return headers(client, "cafeteria", "canteen@sjp.ac.lk")


@pytest.fixture()
def rider(client):
    return headers(client, "courier", "ari@sjp.ac.lk")


@pytest.fixture()
def no_cutoff(app, monkeypatch):
    import routes.orders as orders
    from common import local_now

    with app.app_context():
        now = local_now()
    monkeypatch.setattr(orders, "local_now", lambda: now.replace(hour=10))


def place(client, h, item="m_kottu", qty=1, **kw):
    body = {"lines": [{"itemId": item, "quantity": qty}], "fulfillment": "pickup", "payment": "wallet",
            "destination": "", "slot": "12:30", "notes": "", **kw}
    res = client.post("/api/orders", json=body, headers=h)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["orders"][0]


def advance(client, caf, oid, times):
    for _ in range(times):
        res = client.post(f"/api/cafeteria/orders/{oid}/status", json={}, headers=caf)
        assert res.status_code == 200, res.get_json()


def emails(sql, kind=None, to=None):
    q, p = "SELECT * FROM email_outbox WHERE 1=1", []
    if kind:
        q += " AND kind=%s"
        p.append(kind)
    if to:
        q += " AND to_email=%s"
        p.append(to)
    return sql(q + " ORDER BY id", tuple(p))


def add(sql, nid, user_id=None, role=None, at="2026-11-20 10:00:00", category="orders", read=False):
    sql("""INSERT INTO notifications (id, user_id, role, type, category, title, body, is_read, created_at)
           VALUES (%s, %s, %s, NULL, %s, %s, 'x', %s, %s)""", (nid, user_id, role, category, f"T {nid}", read, at))


def unread(client, h):
    res = client.get("/api/notifications/unread-count", headers=h)
    assert res.status_code == 200
    return res.get_json()["unread"]


# ------------------------------------------------------------ migration and types
def test_migration_gives_old_rows_a_category(fresh_db, sql):
    assert {r["id"]: r["category"] for r in sql("SELECT id, category FROM notifications")} == {
        "n1": "orders", "n4": "admin"}
    assert sql("SELECT COUNT(*) n FROM notification_preferences")[0]["n"] == 0


def test_new_notifications_carry_type_and_category(client, customer_headers, sql):
    o = place(client, customer_headers)
    mine = sql("SELECT type, category FROM notifications WHERE user_id='u_cus' AND type IS NOT NULL")
    assert mine == [{"type": "order_confirmed", "category": "orders"}]
    kitchen = sql("SELECT type, category FROM notifications WHERE user_id='u_caf'")
    assert kitchen == [{"type": "kitchen_order", "category": "kitchen"}]
    listed = client.get("/api/notifications", headers=customer_headers).get_json()
    assert listed[0]["type"] == "order_confirmed" and listed[0]["category"] == "orders" and o["id"] in listed[0]["body"]


def test_every_notify_call_uses_a_known_type(app):
    """notify() refuses a type that isn't in notifier.TYPES, so a typo fails loudly here and not in production."""
    import notifier

    assert set(notifier.TYPES.values()) <= set(notifier.CATEGORIES)
    with pytest.raises(ValueError):
        notifier.category_for("no_such_type")
    assert notifier.category_for(None) == "general"


# ------------------------------------------------------------ unread count, paging
def test_unread_count_counts_own_and_role_broadcasts(client, customer_headers, admin_headers, sql):
    assert client.get("/api/notifications/unread-count").status_code == 401
    assert unread(client, customer_headers) == 1 and unread(client, admin_headers) == 1
    add(sql, "nb", role="customer", category="announcements")
    add(sql, "nr", user_id="u_cus", read=True)
    assert unread(client, customer_headers) == 2
    client.post("/api/notifications/nb/read", headers=customer_headers)
    assert unread(client, customer_headers) == 1
    client.post("/api/notifications/read-all", headers=customer_headers)
    assert unread(client, customer_headers) == 0


def test_paging_with_before_cursor_and_filters(client, customer_headers, sql):
    for i in range(5):
        add(sql, f"p{i}", user_id="u_cus", at=f"2026-11-20 10:0{i}:00", read=i % 2 == 0)
    add(sql, "same_a", user_id="u_cus", at="2026-11-20 10:04:00", category="payments")  # same time as p4

    first = client.get("/api/notifications?limit=3", headers=customer_headers)
    assert [n["id"] for n in first.get_json()] == ["same_a", "p4", "p3"]
    cursor = first.headers["X-Next-Before"]
    assert cursor == "p3"
    second = client.get(f"/api/notifications?limit=3&before={cursor}", headers=customer_headers)
    assert [n["id"] for n in second.get_json()] == ["p2", "p1", "p0"]
    third = client.get(f"/api/notifications?limit=3&before={second.headers['X-Next-Before']}", headers=customer_headers)
    assert [n["id"] for n in third.get_json()] == ["n1"] and "X-Next-Before" not in third.headers

    only_unread = client.get("/api/notifications?unread=true&limit=100", headers=customer_headers).get_json()
    assert [n["id"] for n in only_unread] == ["same_a", "p3", "p1", "n1"]
    payments = client.get("/api/notifications?category=payments", headers=customer_headers).get_json()
    assert [n["id"] for n in payments] == ["same_a"]
    assert client.get("/api/notifications?before=nope", headers=customer_headers).status_code == 400
    assert client.get("/api/notifications?limit=abc", headers=customer_headers).status_code == 400
    assert len(client.get("/api/notifications?limit=0", headers=customer_headers).get_json()) == 1
    # The default page is still the newest 40, as the bell expects.
    for i in range(45):
        add(sql, f"bulk{i:02d}", user_id="u_cus", at="2026-11-21 09:00:00")
    assert len(client.get("/api/notifications", headers=customer_headers).get_json()) == 40


# ------------------------------------------------------------ delete
def test_delete_own_removes_the_row(client, customer_headers, admin_headers, sql):
    assert client.delete("/api/notifications/n1", headers=admin_headers).status_code == 404  # not theirs
    assert client.delete("/api/notifications/n1", headers=customer_headers).get_json() == {"ok": True}
    assert sql("SELECT COUNT(*) n FROM notifications WHERE id='n1'")[0]["n"] == 0
    assert client.get("/api/notifications", headers=customer_headers).get_json() == []
    assert client.delete("/api/notifications/n1", headers=customer_headers).status_code == 404


def test_delete_broadcast_only_hides_it_for_me(client, customer_headers, sql):
    add(sql, "nb", role="customer", category="announcements")
    assert client.delete("/api/notifications/nb", headers=customer_headers).status_code == 200
    assert sql("SELECT COUNT(*) n FROM notifications WHERE id='nb'")[0]["n"] == 1
    assert sql("SELECT user_id, dismissed_at IS NOT NULL AS gone FROM notification_reads WHERE notification_id='nb'") == [
        {"user_id": "u_cus", "gone": 1}]
    assert "nb" not in {n["id"] for n in client.get("/api/notifications", headers=customer_headers).get_json()}
    assert client.post("/api/notifications/nb/read", headers=customer_headers).status_code == 404
    other = headers(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic")
    assert "nb" in {n["id"] for n in client.get("/api/notifications", headers=other).get_json()}
    assert unread(client, other) == 1


def test_clear_read_keeps_unread(client, customer_headers, sql):
    add(sql, "r1", user_id="u_cus", read=True)
    add(sql, "nb", role="customer", category="announcements")
    client.post("/api/notifications/nb/read", headers=customer_headers)
    res = client.delete("/api/notifications?read=true", headers=customer_headers).get_json()
    assert res == {"ok": True, "removed": 2}
    assert [n["id"] for n in client.get("/api/notifications", headers=customer_headers).get_json()] == ["n1"]
    assert client.delete("/api/notifications", headers=customer_headers).get_json()["removed"] == 1
    assert client.get("/api/notifications", headers=customer_headers).get_json() == []


# ------------------------------------------------------------ preferences
def test_preferences_list_the_role_categories_with_defaults(client, customer_headers, rider, caf, admin_headers):
    prefs = client.get("/api/notifications/preferences", headers=customer_headers).get_json()
    assert [p["category"] for p in prefs] == [
        "account", "orders", "payments", "announcements", "events", "security"]
    by = {p["category"]: p for p in prefs}
    assert by["account"] == {"category": "account", "label": "Account", "description": by["account"]["description"],
                             "inApp": True, "email": True, "emailAvailable": True, "locked": True}
    assert by["security"]["locked"] is True and by["security"]["email"] is True
    assert by["payments"]["email"] is True and by["orders"]["email"] is False and by["orders"]["emailAvailable"] is False
    assert [p["category"] for p in client.get("/api/notifications/preferences", headers=rider).get_json()] == [
        "account", "deliveries", "reviews", "payouts", "security"]
    assert [p["category"] for p in client.get("/api/notifications/preferences", headers=caf).get_json()] == [
        "account", "kitchen", "reviews", "payouts", "security"]
    assert [p["category"] for p in client.get("/api/notifications/preferences", headers=admin_headers).get_json()] == [
        "security", "admin"]


def test_switching_a_category_off_hides_it_and_back_on_shows_it(client, customer_headers, sql):
    res = client.put("/api/notifications/preferences", json={"preferences": [{"category": "orders", "inApp": False}]},
                     headers=customer_headers)
    assert res.status_code == 200
    assert next(p for p in res.get_json() if p["category"] == "orders")["inApp"] is False
    assert sql("SELECT category, channel, enabled FROM notification_preferences WHERE user_id='u_cus'") == [
        {"category": "orders", "channel": "in_app", "enabled": 0}]
    assert client.get("/api/notifications", headers=customer_headers).get_json() == []
    assert unread(client, customer_headers) == 0
    assert client.post("/api/notifications/n1/read", headers=customer_headers).status_code == 404
    # Still saved: switching back on shows it again.
    client.put("/api/notifications/preferences", json={"preferences": [{"category": "orders", "inApp": True}]},
               headers=customer_headers)
    assert [n["id"] for n in client.get("/api/notifications", headers=customer_headers).get_json()] == ["n1"]
    # Survives a fresh read.
    prefs = client.get("/api/notifications/preferences", headers=customer_headers).get_json()
    assert next(p for p in prefs if p["category"] == "orders")["inApp"] is True


@pytest.mark.parametrize("body,message", [
    ({}, "preferences"),
    ({"preferences": [{"category": "account", "email": False}]}, "can't be turned off"),
    ({"preferences": [{"category": "orders", "email": True}]}, "no emails"),
    ({"preferences": [{"category": "deliveries", "inApp": False}]}, "Unknown"),
    ({"preferences": [{"category": "orders", "inApp": "no"}]}, "true or false"),
    ({"preferences": ["orders"]}, "object"),
])
def test_bad_preferences_are_refused_and_nothing_is_saved(client, customer_headers, sql, body, message):
    res = client.put("/api/notifications/preferences", json=body, headers=customer_headers)
    assert res.status_code == 400 and message in res.get_json()["error"]
    assert sql("SELECT COUNT(*) n FROM notification_preferences")[0]["n"] == 0


def test_a_bad_change_rolls_back_the_good_ones(client, customer_headers, sql):
    res = client.put("/api/notifications/preferences", json={"preferences": [
        {"category": "orders", "inApp": False}, {"category": "account", "inApp": False}]}, headers=customer_headers)
    assert res.status_code == 400
    assert sql("SELECT COUNT(*) n FROM notification_preferences")[0]["n"] == 0


# ------------------------------------------------------------ event emails
def test_approval_and_rejection_are_emailed(client, admin_headers, sql):
    client.post("/api/admin/approvals/app_rid_1", json={"status": "approved"}, headers=admin_headers)
    [mail] = emails(sql, "account_approved")
    assert mail["to_email"] == "kasun.rider@sjp.ac.lk" and mail["user_id"] == "u_cou_pending"
    assert "approved your J Eats rider account" in mail["body_text"] and "/login" in mail["body_text"]
    assert sql("SELECT type, category FROM notifications WHERE user_id='u_cou_pending'") == [
        {"type": "account_approved", "category": "account"}]

    client.post("/api/admin/approvals/app_cus_pending", json={"status": "rejected"}, headers=admin_headers)
    [mail] = emails(sql, "account_rejected")
    assert mail["to_email"] == "nimal.pending@sjp.ac.lk" and "/register" in mail["body_text"]


def test_wallet_order_receipt_and_refund_emails(client, customer_headers, sql):
    o = place(client, customer_headers, qty=2)
    [receipt] = emails(sql, "receipt")
    assert receipt["to_email"] == "mira.demo@example.edu" and receipt["subject"] == f"Your J Eats receipt for {o['id']}"
    assert "2 × Cheesy Chicken Kottu" in receipt["body_text"] and "Rs. 2,200" in receipt["body_text"]
    assert "J Eats wallet" in receipt["body_text"] and receipt["status"] == "pending" and receipt["has_secret"] == 0

    client.post(f"/api/orders/{o['id']}/cancel", json={"reason": "Changed my mind"}, headers=customer_headers)
    [refund] = emails(sql, "refund")
    assert refund["subject"] == f"Refund of Rs. 2,200 for {o['id']}" and "back in your J Eats wallet" in refund["body_text"]


def test_cash_order_receipt_is_sent_on_delivery(client, customer_headers, caf, sql, no_cutoff):
    o = place(client, customer_headers, payment="cash")
    assert emails(sql, "receipt") == []  # nothing paid yet
    advance(client, caf, o["id"], 4)
    [receipt] = emails(sql, "receipt")
    assert o["id"] in receipt["subject"] and "Paid by  cash" in receipt["body_text"]


def test_switching_payment_emails_off_stops_receipts(client, customer_headers, sql):
    client.put("/api/notifications/preferences", json={"preferences": [{"category": "payments", "email": False}]},
               headers=customer_headers)
    o = place(client, customer_headers)
    client.post(f"/api/orders/{o['id']}/cancel", json={"reason": "x"}, headers=customer_headers)
    assert emails(sql, "receipt") == [] and emails(sql, "refund") == []
    # The in-app notifications still arrive.
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND type='order_cancelled'")[0]["n"] == 1


def test_payout_decisions_and_settlements_are_emailed(client, customer_headers, caf, rider, admin_headers, sql):
    sql("UPDATE wallets SET balance = 300 WHERE user_id='u_cou'")
    req = client.post("/api/courier/withdraw", json={"amount": 100}, headers=rider).get_json()
    client.post(f"/api/admin/payouts/{req['id']}/reject", json={"reason": "Bank details missing"}, headers=admin_headers)
    [rej] = emails(sql, "payout_rejected")
    assert rej["to_email"] == "ari@sjp.ac.lk" and "Bank details missing" in rej["body_text"]

    req = client.post("/api/courier/withdraw", json={"amount": 120}, headers=rider).get_json()
    client.post(f"/api/admin/payouts/{req['id']}/approve", json={"reference": "SAMPATH-9"}, headers=admin_headers)
    [ok] = emails(sql, "payout_approved")
    assert ok["subject"] == "Payout of Rs. 120 approved" and "SAMPATH-9" in ok["body_text"]

    o = place(client, customer_headers)
    advance(client, caf, o["id"], 4)
    client.post("/api/admin/vendors/v_cc/settlements", json={"amount": 500, "reference": "BOC-1"}, headers=admin_headers)
    [paid] = emails(sql, "settlement_paid")
    assert paid["to_email"] == "canteen@sjp.ac.lk" and "Rs. 500" in paid["subject"] and "BOC-1" in paid["body_text"]


def test_rider_can_switch_payout_emails_off(client, rider, admin_headers, sql):
    client.put("/api/notifications/preferences", json={"preferences": [{"category": "payouts", "email": False}]},
               headers=rider)
    sql("UPDATE wallets SET balance = 300 WHERE user_id='u_cou'")
    req = client.post("/api/courier/withdraw", json={"amount": 100}, headers=rider).get_json()
    client.post(f"/api/admin/payouts/{req['id']}/reject", json={"reason": "No"}, headers=admin_headers)
    assert emails(sql, "payout_rejected") == []


def test_suspended_users_get_no_event_email(client, customer_headers, sql, app):
    import notifier
    from db import transaction

    sql("UPDATE users SET status='suspended' WHERE id='u_cus'")
    with app.test_request_context():
        with transaction() as tx:
            assert notifier.email_user(tx, "u_cus", "receipt", ("s", "t", "<p>h</p>")) is False
            assert notifier.email_user(tx, None, "receipt", ("s", "t", "<p>h</p>")) is False
    assert emails(sql) == []


def test_emails_and_wakeups_happen_only_after_commit(app, sql):
    import notifier
    from common import notify
    from db import transaction

    with app.test_request_context():
        before = notifier.signal.seq
        with pytest.raises(RuntimeError):
            with transaction() as tx:
                notify(tx, user_id="u_cus", title="x", body="y", type="topup")
                notifier.email_user(tx, "u_cus", "receipt", ("s", "t", "<p>h</p>"))
                raise RuntimeError("boom")
        assert notifier.signal.seq == before
        with transaction() as tx:
            notify(tx, user_id="u_cus", title="x", body="y", type="topup")
            notify(tx, role="customer", title="x", body="y", type="queue_update")
            assert notifier.signal.seq == before  # not yet: still inside the transaction
        assert notifier.signal.seq == before + 1  # once, after the commit
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title='x'")[0]["n"] == 2
    assert emails(sql) == []


# ------------------------------------------------------------ live stream
def _events(res, n):
    """Read the first `n` SSE messages (event + data) from a streamed response."""
    out, buf = [], ""
    it = iter(res.response)
    while len(out) < n:
        chunk = next(it)
        buf += chunk.decode() if isinstance(chunk, bytes) else chunk
        while "\n\n" in buf and len(out) < n:
            block, buf = buf.split("\n\n", 1)
            fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line and not line.startswith(":"))
            if "event" in fields:
                out.append((fields["event"], json.loads(fields["data"])))
    return out, it


@pytest.fixture()
def quick_stream(app):
    app.config.update(NOTIFY_STREAM_SECONDS=5, NOTIFY_STREAM_POLL_SECONDS=0.05, NOTIFY_STREAM_KEEPALIVE_SECONDS=60)


def ticket(client, h):
    res = client.post("/api/notifications/stream-ticket", headers=h)
    assert res.status_code == 200
    body = res.get_json()
    assert body["expiresIn"] == 60
    return body["ticket"]


def test_stream_needs_a_ticket_and_tickets_are_not_login_tokens(client, customer_headers):
    assert client.post("/api/notifications/stream-ticket").status_code == 401
    assert client.get("/api/notifications/stream").status_code == 401
    assert client.get("/api/notifications/stream?ticket=forged").status_code == 401
    # A login token can't open the stream ...
    token = customer_headers["Authorization"].split()[1]
    assert client.get(f"/api/notifications/stream?ticket={token}").status_code == 401
    # ... and a ticket can't be used as a login token.
    t = ticket(client, customer_headers)
    assert client.get("/api/notifications", headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_stream_ticket_expires(client, customer_headers, app):
    import jwt as pyjwt
    from datetime import datetime, timedelta, timezone

    old = pyjwt.encode({"sub": "u_cus", "ver": 0, "aud": "jeats:notification-stream", "typ": "notification-stream",
                        "iat": datetime.now(timezone.utc) - timedelta(minutes=5),
                        "exp": datetime.now(timezone.utc) - timedelta(minutes=4)},
                       app.config["JWT_SECRET"], algorithm="HS256")
    assert client.get(f"/api/notifications/stream?ticket={old}").status_code == 401


def test_stream_sends_the_count_then_each_change(client, customer_headers, sql, quick_stream):
    res = client.get(f"/api/notifications/stream?ticket={ticket(client, customer_headers)}")
    assert res.status_code == 200 and res.mimetype == "text/event-stream"
    assert res.headers["Cache-Control"].startswith("no-cache")
    [(name, data)], it = _events(res, 1)
    assert name == "notifications" and data == {"unread": 1, "latestId": "n1"}

    add(sql, "live1", user_id="u_cus", at="2026-11-25 10:00:00")  # written by "another process"
    buf = ""
    while "live1" not in buf:
        chunk = next(it)
        buf += chunk.decode() if isinstance(chunk, bytes) else chunk
    assert '"unread": 2' in buf
    res.close()


def test_stream_ends_when_the_user_is_signed_out(client, customer_headers, sql, quick_stream):
    res = client.get(f"/api/notifications/stream?ticket={ticket(client, customer_headers)}")
    _, it = _events(res, 1)
    client.post("/api/auth/logout", headers=customer_headers)
    sql("UPDATE users SET token_version = token_version + 1 WHERE id='u_cus'")  # in case logout needs no token
    rest = "".join(c.decode() if isinstance(c, bytes) else c for c in it)
    assert "event: bye" in rest and "signed-out" in rest


def test_stream_closes_after_its_lifetime(client, customer_headers, app):
    app.config.update(NOTIFY_STREAM_SECONDS=0.2, NOTIFY_STREAM_POLL_SECONDS=0.05, NOTIFY_STREAM_KEEPALIVE_SECONDS=0.05)
    res = client.get(f"/api/notifications/stream?ticket={ticket(client, customer_headers)}")
    body = res.get_data(as_text=True)
    assert body.startswith("retry: 5000") and ": keep-alive" in body and body.rstrip().endswith('{"reason": "reconnect"}')
