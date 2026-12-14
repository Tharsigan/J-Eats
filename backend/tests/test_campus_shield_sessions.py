"""Campus Shield phase B: device sessions, sign-out per device, idle timeout, new-device alerts, re-authentication."""
import jwt as pyjwt
import pytest

from conftest import login

MIRA = "mira.demo@example.edu"
CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
FIREFOX_WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0"


def sign_in(client, ua=CHROME_ANDROID, ip="203.0.113.7", role="customer", ident=MIRA, **extra):
    if role == "customer":
        extra.setdefault("customerSubRole", "student")
    res = client.post("/api/auth/login", json={"role": role, "identifier": ident, "password": "demo123", **extra},
                      headers={"User-Agent": ua}, environ_base={"REMOTE_ADDR": ip})
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}", "User-Agent": ua}


def sid_of(h):
    return pyjwt.decode(h["Authorization"].split()[1], options={"verify_signature": False})["sid"]


# ---------------------------------------------------------------- sessions exist and are private
def test_sign_in_creates_a_session_and_the_token_names_it(client, sql):
    h = sign_in(client)
    [row] = sql("SELECT * FROM user_sessions WHERE id=%s", (sid_of(h),))
    assert row["user_id"] == "u_cus" and row["device_label"] == "Chrome on Android"
    assert row["ip_prefix"] == "203.0.113.x" and row["idle_minutes"] == 120
    # the token itself is never stored
    assert h["Authorization"].split()[1] not in str(row)


def test_staff_sessions_get_the_short_idle_limit(client, sql):
    h = sign_in(client, role="admin", ident="admin@jeats.lk")
    assert sql("SELECT idle_minutes FROM user_sessions WHERE id=%s", (sid_of(h),))[0]["idle_minutes"] == 30


def test_list_my_sessions_shows_devices_not_tokens(client):
    a = sign_in(client)
    sign_in(client, ua=FIREFOX_WINDOWS, ip="198.51.100.20")
    res = client.get("/api/auth/sessions", headers=a)
    assert res.status_code == 200
    body = res.get_json()
    assert sorted(s["device"] for s in body) == ["Chrome on Android", "Firefox on Windows"]
    assert [s["current"] for s in body if s["device"] == "Chrome on Android"] == [True]
    assert all("token" not in s and s["network"].endswith(".x") for s in body)


def test_sessions_are_listed_only_for_their_owner(client, admin_headers):
    mira = sign_in(client)
    for s in client.get("/api/auth/sessions", headers=admin_headers).get_json():
        assert s["id"] != sid_of(mira)
    # and no one can end someone else's session
    assert client.delete(f"/api/auth/sessions/{sid_of(mira)}", headers=admin_headers).status_code == 404
    assert client.get("/api/auth/me", headers=mira).status_code == 200


# ---------------------------------------------------------------- signing out
def test_logout_ends_only_this_device(client):
    phone = sign_in(client)
    laptop = sign_in(client, ua=FIREFOX_WINDOWS)
    assert client.post("/api/auth/logout", headers=phone).status_code == 200
    assert client.get("/api/auth/me", headers=phone).status_code == 401
    assert client.get("/api/auth/me", headers=laptop).status_code == 200


def test_sign_out_another_device(client):
    phone = sign_in(client)
    laptop = sign_in(client, ua=FIREFOX_WINDOWS)
    assert client.delete(f"/api/auth/sessions/{sid_of(phone)}", headers=laptop).status_code == 200
    assert client.get("/api/auth/me", headers=phone).status_code == 401
    assert client.get("/api/auth/me", headers=laptop).status_code == 200
    assert client.delete(f"/api/auth/sessions/{sid_of(phone)}", headers=laptop).status_code == 404


def test_sign_out_all_other_devices(client):
    phone, laptop, tablet = sign_in(client), sign_in(client, ua=FIREFOX_WINDOWS), sign_in(client, ip="192.0.2.9")
    res = client.post("/api/auth/sessions/revoke-others", headers=laptop)
    assert [s["current"] for s in res.get_json()] == [True]
    assert client.get("/api/auth/me", headers=phone).status_code == 401
    assert client.get("/api/auth/me", headers=tablet).status_code == 401
    assert client.get("/api/auth/me", headers=laptop).status_code == 200


def test_logout_all_ends_every_device(client, sql):
    phone, laptop = sign_in(client), sign_in(client, ua=FIREFOX_WINDOWS)
    assert client.post("/api/auth/logout-all", headers=phone).status_code == 200
    assert client.get("/api/auth/me", headers=phone).status_code == 401
    assert client.get("/api/auth/me", headers=laptop).status_code == 401
    assert sql("SELECT COUNT(*) n FROM user_sessions WHERE user_id='u_cus' AND revoked_at IS NULL")[0]["n"] == 0


def test_password_change_keeps_this_device_and_ends_the_others(client, sql):
    phone, laptop = sign_in(client), sign_in(client, ua=FIREFOX_WINDOWS)
    res = client.post("/api/auth/change-password", json={"currentPassword": "demo123", "newPassword": "a quiet blue kettle"},
                      headers=phone)
    assert res.status_code == 200
    fresh = {"Authorization": f"Bearer {res.get_json()['token']}", "User-Agent": CHROME_ANDROID}
    assert client.get("/api/auth/me", headers=fresh).status_code == 200
    assert client.get("/api/auth/me", headers=phone).status_code == 401
    assert client.get("/api/auth/me", headers=laptop).status_code == 401
    reasons = {r["revoke_reason"] for r in sql("SELECT revoke_reason FROM user_sessions WHERE user_id='u_cus' AND revoked_at IS NOT NULL")}
    assert reasons == {"password_changed"}


def test_suspension_ends_sessions(client, admin_headers, sql):
    h = sign_in(client, role="courier", ident="ari@sjp.ac.lk")
    client.post("/api/admin/users/u_cou/status", json={"status": "suspended"}, headers=admin_headers)
    assert sql("SELECT revoke_reason FROM user_sessions WHERE id=%s", (sid_of(h),))[0]["revoke_reason"] == "suspended"
    client.post("/api/admin/users/u_cou/status", json={"status": "active"}, headers=admin_headers)
    assert client.get("/api/auth/me", headers=h).status_code == 401


# ---------------------------------------------------------------- idle and expiry
def test_an_idle_session_ends(client, sql):
    h = sign_in(client)
    sql("UPDATE user_sessions SET last_seen_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 121 MINUTE) WHERE id=%s", (sid_of(h),))
    res = client.get("/api/auth/me", headers=h)
    assert res.status_code == 401 and "without activity" in res.get_json()["error"]
    assert sql("SELECT revoke_reason FROM user_sessions WHERE id=%s", (sid_of(h),))[0]["revoke_reason"] == "idle"


def test_activity_keeps_a_session_alive(client, sql):
    h = sign_in(client)
    sql("UPDATE user_sessions SET last_seen_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 100 MINUTE) WHERE id=%s", (sid_of(h),))
    assert client.get("/api/auth/me", headers=h).status_code == 200
    [row] = sql("SELECT TIMESTAMPDIFF(MINUTE, last_seen_at, UTC_TIMESTAMP()) AS m FROM user_sessions WHERE id=%s", (sid_of(h),))
    assert row["m"] <= 1


def test_a_session_past_its_end_is_refused(client, sql):
    h = sign_in(client)
    sql("UPDATE user_sessions SET expires_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 MINUTE) WHERE id=%s", (sid_of(h),))
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_a_token_naming_another_users_session_is_refused(client, app):
    mira = sign_in(client)
    import datetime as dt

    now = dt.datetime.now(dt.timezone.utc)
    forged = pyjwt.encode({"sub": "u_adm", "role": "admin", "ver": 0, "sid": sid_of(mira), "iat": now,
                           "exp": now + dt.timedelta(minutes=5)}, app.config["JWT_SECRET"], algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


# ---------------------------------------------------------------- new-device alert
def test_first_sign_in_sends_no_alert_and_a_new_device_does(client, sql):
    sign_in(client)
    sign_in(client)  # the same phone again
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND type='security_new_sign_in'")[0]["n"] == 0
    sign_in(client, ua=FIREFOX_WINDOWS, ip="198.51.100.20")
    [note] = sql("SELECT title, body FROM notifications WHERE user_id='u_cus' AND type='security_new_sign_in'")
    assert "Firefox on Windows" in note["body"] and "198.51.100.x" in note["body"]
    [mail] = sql("SELECT subject, body_text FROM email_outbox WHERE to_email=%s AND kind='security_new_sign_in'", (MIRA,))
    assert mail["subject"] == "New sign-in to your J Eats account" and "198.51.100.20" not in mail["body_text"]


def test_security_alerts_cannot_be_switched_off(client, customer_headers):
    prefs = client.get("/api/notifications/preferences", headers=customer_headers).get_json()
    [sec] = [p for p in prefs if p["category"] == "security"]
    assert sec["locked"] is True


# ---------------------------------------------------------------- streams follow the session
def test_a_signed_out_device_cannot_open_streams(client):
    h = sign_in(client)
    ticket = client.post("/api/notifications/stream-ticket", headers=h).get_json()["ticket"]
    client.post("/api/auth/logout", headers=h)
    assert client.get(f"/api/notifications/stream?ticket={ticket}").status_code == 401


# ---------------------------------------------------------------- re-authentication
@pytest.fixture()
def reauth_on(app):
    app.config["REAUTH_ENABLED"] = True


def test_sensitive_admin_action_asks_for_the_password_again(client, reauth_on):
    admin = sign_in(client, role="admin", ident="admin@jeats.lk")
    res = client.post("/api/admin/users/u_cou/status", json={"status": "suspended"}, headers=admin)
    assert res.status_code == 401 and res.get_json()["code"] == "reauth_required"
    # The session is still fine: only this action waits.
    assert client.get("/api/auth/me", headers=admin).status_code == 200
    assert client.post("/api/auth/reauth", json={"password": "wrong-one"}, headers=admin).status_code == 400
    assert client.post("/api/auth/reauth", json={"password": "demo123"}, headers=admin).status_code == 200
    assert client.post("/api/admin/users/u_cou/status", json={"status": "suspended"}, headers=admin).status_code == 200


def test_reauth_lasts_only_a_few_minutes_and_only_on_that_device(client, sql, reauth_on):
    a = sign_in(client, role="admin", ident="admin@jeats.lk")
    b = sign_in(client, role="admin", ident="admin@jeats.lk", ua=FIREFOX_WINDOWS)
    client.post("/api/auth/reauth", json={"password": "demo123"}, headers=a)
    assert client.post("/api/admin/users/u_cou/status", json={"status": "active"}, headers=b).get_json()["code"] == "reauth_required"
    sql("UPDATE user_sessions SET reauth_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 11 MINUTE) WHERE id=%s", (sid_of(a),))
    assert client.post("/api/admin/users/u_cou/status", json={"status": "active"}, headers=a).status_code == 401


@pytest.mark.parametrize("method, path, body", [
    ("post", "/api/admin/payouts/po_x/approve", {}),
    ("post", "/api/admin/payouts/po_x/reject", {"reason": "test"}),
    ("post", "/api/admin/refunds/rf_x/sent", {}),
    ("post", "/api/admin/refunds/rf_x/failed", {"reason": "test"}),
    ("patch", "/api/admin/vendors/v_central/commission", {}),
    ("post", "/api/admin/vendors/v_central/settlements", {}),
    ("put", "/api/admin/settings", {}),
    ("post", "/api/admin/complaints/c_x/resolve", {}),
    ("post", "/api/admin/rider-fee-claims/rfc_x/approve", {}),
    ("post", "/api/admin/rider-fee-claims/rfc_x/confirm", {}),
    ("post", "/api/admin/rider-fee-claims/rfc_x/reject", {"note": "test"}),
    ("post", "/api/admin/orders/JE-1/cancel", {"reason": "test", "fault": "system"}),
    ("post", "/api/admin/orders/JE-1/status", {"status": "preparing"}),
])
def test_money_and_settings_actions_need_reauth(client, reauth_on, method, path, body):
    admin = sign_in(client, role="admin", ident="admin@jeats.lk")
    res = getattr(client, method)(path, json=body, headers=admin)
    assert res.status_code == 401 and res.get_json()["code"] == "reauth_required"


def test_rider_withdrawal_needs_reauth(client, reauth_on):
    rider = sign_in(client, role="courier", ident="ari@sjp.ac.lk")
    res = client.post("/api/courier/withdraw", json={"amount": 100}, headers=rider)
    assert res.status_code == 401 and res.get_json()["code"] == "reauth_required"


def test_reauth_attempts_are_limited(client):
    h = sign_in(client)
    for _ in range(10):
        client.post("/api/auth/reauth", json={"password": "nope-nope"}, headers=h)
    assert client.post("/api/auth/reauth", json={"password": "demo123"}, headers=h).status_code == 429


# ---------------------------------------------------------------- housekeeping
def test_device_labels_and_networks():
    import sessions

    assert sessions.device_label(FIREFOX_WINDOWS) == "Firefox on Windows"
    assert sessions.device_label("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit Version/17.0 Mobile Safari/604.1") == "Safari on iPhone"
    assert sessions.device_label(None) == "Browser"
    assert sessions.ip_prefix("203.0.113.77") == "203.0.113.x"
    assert sessions.ip_prefix("2001:db8:1:2::5") == "2001:db8:1::/48"
    assert sessions.ip_prefix("not an ip") is None
