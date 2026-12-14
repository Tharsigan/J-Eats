"""Phone notifications (Web Push): subscribe, unsubscribe, and what gets pushed."""
import pytest

import push

SUB = {"endpoint": "https://push.example.com/send/abc123", "keys": {"p256dh": "B" * 87, "auth": "A" * 22}}


@pytest.fixture()
def push_on(app, monkeypatch):
    """Push configured, sent in the request thread, and captured instead of sent."""
    app.config.update(VAPID_PUBLIC_KEY="BPUBLIC", VAPID_PRIVATE_KEY="private", PUSH_SYNC=True)
    class Sent(list):
        result = "ok"

    sent = Sent()

    def fake_send(_app, sub, payload):
        sent.append({"endpoint": sub["endpoint"], "user": sub["user_id"], **payload})
        return sent.result

    monkeypatch.setattr(push, "send_one", fake_send)
    return sent


def subscribe(client, h, sub=SUB):
    return client.post("/api/notifications/push/subscription", json={"subscription": sub, "device": "Test phone"},
                       headers=h)


def test_push_is_off_without_vapid_keys(client, customer_headers):
    assert client.get("/api/notifications/push/config", headers=customer_headers).get_json() == {
        "enabled": False, "publicKey": None}
    assert subscribe(client, customer_headers).status_code == 503


def test_subscribe_config_and_unsubscribe(client, customer_headers, sql, push_on):
    cfg = client.get("/api/notifications/push/config", headers=customer_headers,
                     query_string={"endpoint": SUB["endpoint"]}).get_json()
    assert cfg == {"enabled": True, "publicKey": "BPUBLIC", "subscribed": False}
    assert subscribe(client, customer_headers).status_code == 201
    assert subscribe(client, customer_headers).status_code == 201  # idempotent
    assert sql("SELECT user_id, device FROM push_subscriptions") == [{"user_id": "u_cus", "device": "Test phone"}]
    cfg = client.get("/api/notifications/push/config", headers=customer_headers,
                     query_string={"endpoint": SUB["endpoint"]}).get_json()
    assert cfg["subscribed"] is True
    res = client.delete("/api/notifications/push/subscription", json={"endpoint": SUB["endpoint"]},
                        headers=customer_headers)
    assert res.status_code == 200
    assert sql("SELECT COUNT(*) n FROM push_subscriptions")[0]["n"] == 0


def test_bad_subscriptions_are_refused(client, customer_headers, push_on):
    assert subscribe(client, customer_headers, {"endpoint": "http://insecure", "keys": SUB["keys"]}).status_code == 400
    assert subscribe(client, customer_headers, {"endpoint": SUB["endpoint"], "keys": {}}).status_code == 400
    assert subscribe(client, customer_headers, "nope").status_code == 400


def test_a_shared_browser_moves_to_the_last_account(client, customer_headers, sql, push_on):
    from conftest import login

    subscribe(client, customer_headers)
    other = login(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic").get_json()["token"]
    subscribe(client, {"Authorization": f"Bearer {other}"})
    assert sql("SELECT user_id FROM push_subscriptions") == [{"user_id": "u_cus_ac"}]


def test_order_status_change_is_pushed_to_the_customer(client, customer_headers, sql, push_on):
    from conftest import login

    subscribe(client, customer_headers)
    caf = login(client, "cafeteria", "canteen@sjp.ac.lk").get_json()["token"]
    res = client.post("/api/cafeteria/orders/JE-1043/status", json={"status": "accepted"},
                      headers={"Authorization": f"Bearer {caf}"})
    assert res.status_code == 200, res.get_json()
    mine = [p for p in push_on if p["user"] == "u_cus"]
    assert mine and "JE-1043" in mine[-1]["title"] + mine[-1]["body"]
    assert mine[-1]["href"].startswith("/customer/track")
    assert sql("SELECT last_used_at IS NOT NULL AS used FROM push_subscriptions")[0]["used"] == 1


def test_switched_off_category_is_not_pushed(client, customer_headers, sql, push_on):
    from common import notify
    from db import transaction

    subscribe(client, customer_headers)
    client.put("/api/notifications/preferences", json={"preferences": [{"category": "orders", "inApp": False}]},
               headers=customer_headers)
    with client.application.test_request_context():
        with transaction() as tx:
            notify(tx, user_id="u_cus", title="Order JE-1", body="Ready", href="/customer/track?id=JE-1",
                   type="order_update")
            notify(tx, user_id="u_cus", title="Refund", body="Rs 100", href="/customer/wallet", type="refund")
    assert [p["type"] for p in push_on] == ["refund"]


def test_broadcasts_push_only_new_jobs(client, sql, push_on):
    from common import notify
    from db import transaction

    sql("""INSERT INTO push_subscriptions (id, user_id, endpoint, endpoint_hash, p256dh, auth, created_at)
           SELECT 'push_r', id, 'https://push.example.com/r', SHA2('https://push.example.com/r', 256), %s, %s, NOW()
           FROM users WHERE role = 'courier' LIMIT 1""", ("B" * 87, "A" * 22))
    sql("""INSERT INTO push_subscriptions (id, user_id, endpoint, endpoint_hash, p256dh, auth, created_at)
           VALUES ('push_c', 'u_cus', 'https://push.example.com/c', SHA2('https://push.example.com/c', 256), %s, %s, NOW())""",
        ("B" * 87, "A" * 22))
    with client.application.test_request_context():
        with transaction() as tx:
            notify(tx, role="courier", title="New delivery job", body="Central Canteen → Library", href="/courier/jobs",
                   type="job_new")
            notify(tx, role="customer", title="Queue update", body="14 waiting", href="/customer/explore",
                   type="queue_update")
    assert [(p["type"], p["endpoint"]) for p in push_on] == [("job_new", "https://push.example.com/r")]


def test_gone_subscriptions_are_removed(client, customer_headers, sql, push_on):
    from common import notify
    from db import transaction

    subscribe(client, customer_headers)
    push_on.result = "gone"
    with client.application.test_request_context():
        with transaction() as tx:
            notify(tx, user_id="u_cus", title="Refund", body="Rs 100", type="refund")
    assert sql("SELECT COUNT(*) n FROM push_subscriptions")[0]["n"] == 0


def test_nothing_is_pushed_when_the_transaction_rolls_back(client, customer_headers, push_on):
    from common import notify
    from db import transaction

    subscribe(client, customer_headers)
    with client.application.test_request_context():
        with pytest.raises(RuntimeError):
            with transaction() as tx:
                notify(tx, user_id="u_cus", title="Refund", body="Rs 100", type="refund")
                raise RuntimeError("boom")
    assert push_on == []


def test_signing_out_everywhere_removes_every_device(client, customer_headers, sql, push_on):
    subscribe(client, customer_headers)
    assert client.post("/api/auth/logout-all", headers=customer_headers).status_code == 200
    assert sql("SELECT COUNT(*) n FROM push_subscriptions")[0]["n"] == 0


def test_signing_out_one_device_keeps_the_others_alerts(client, customer_headers, sql, push_on):
    # The page removes its own browser's subscription before signing out (lib/push.ts disablePush).
    subscribe(client, customer_headers)
    assert client.post("/api/auth/logout", headers=customer_headers).status_code == 200
    assert sql("SELECT COUNT(*) n FROM push_subscriptions")[0]["n"] == 1


def test_generated_vapid_keys_have_the_browser_shape():
    public, private = push.generate_keys()
    assert len(public) == 87 and public.startswith("B") and len(private) == 43
