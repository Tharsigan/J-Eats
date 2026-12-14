"""Phase 1: email verification, password reset and change, rate limits, token_version, email outbox."""
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from conftest import confirm_email, emailed_token, login
from test_register import post, rider_form

RIDER = "test.rider@sjp.ac.lk"
MIRA = "mira.demo@example.edu"


def bearer(res):
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


# ------------------------------------------------------------------ migration
def test_migration_keeps_existing_accounts_working(fresh_db, sql):
    assert sql("SELECT COUNT(*) n FROM users WHERE email_verified_at IS NULL")[0]["n"] == 0
    assert {r["token_version"] for r in sql("SELECT token_version FROM users")} == {0}
    for table in ("email_outbox", "email_verifications", "password_resets", "auth_rate_limits"):
        assert sql(f"SELECT COUNT(*) n FROM {table}") == [{"n": 0}]


def test_seeded_pending_applications_still_reach_admins(client, admin_headers):
    ids = {a["id"] for a in client.get("/api/admin/approvals", headers=admin_headers).get_json()}
    assert {"app_cus_pending", "app_rid_1", "app_caf_1", "app_cus_ac"} <= ids


# ------------------------------------------------------------------ verification
def test_registration_queues_a_confirmation_email_with_a_hashed_token(client, sql, app):
    assert post(client, rider_form()).status_code == 201
    [mail] = sql("SELECT * FROM email_outbox WHERE to_email=%s", (RIDER,))
    assert mail["kind"] == "verify_email" and mail["status"] == "pending" and mail["has_secret"]
    assert mail["subject"] == "Confirm your email for J Eats" and mail["to_name"] == "Test Rider"
    assert f"{app.config['FRONTEND_URL']}/verify-email?token=" in mail["body_text"]
    assert "Confirm my email" in mail["body_html"]
    token = emailed_token(sql, RIDER, "verify_email")
    [row] = sql("SELECT * FROM email_verifications")
    assert row["token_hash"] != token and len(row["token_hash"]) == 64 and token not in str(row)
    assert row["email"] == RIDER and row["used_at"] is None
    assert timedelta(hours=23) < row["expires_at"] - now() <= timedelta(hours=24)


def test_unconfirmed_applications_are_listed_but_cannot_be_approved(client, sql, admin_headers):
    assert post(client, rider_form()).status_code == 201
    [application] = sql("SELECT a.id FROM verification_applications a JOIN users u ON u.id=a.user_id WHERE u.email=%s", (RIDER,))
    listed = {a["id"]: a for a in client.get("/api/admin/approvals", headers=admin_headers).get_json()}
    assert listed[application["id"]]["emailVerified"] is False
    res = client.post(f"/api/admin/approvals/{application['id']}", json={"status": "approved"}, headers=admin_headers)
    assert res.status_code == 409 and "not confirmed their email" in res.get_json()["error"]
    assert sql("SELECT verification_status FROM users WHERE email=%s", (RIDER,)) == [{"verification_status": "pending"}]
    pending_before = client.get("/api/admin/stats", headers=admin_headers).get_json()

    res = confirm_email(client, sql, RIDER)
    assert res.get_json() == {"ok": True, "email": RIDER, "alreadyVerified": False}
    assert sql("SELECT email_verified_at IS NOT NULL v FROM users WHERE email=%s", (RIDER,)) == [{"v": 1}]
    listed = {a["id"]: a for a in client.get("/api/admin/approvals", headers=admin_headers).get_json()}
    assert listed[application["id"]]["emailVerified"] is True
    assert client.get("/api/admin/stats", headers=admin_headers).get_json() != pending_before  # pending count moved
    assert sql("SELECT COUNT(*) n FROM system_logs WHERE message=%s", (f"Email confirmed: {RIDER}",))[0]["n"] == 1


def test_confirmation_link_rules(client, sql):
    assert post(client, rider_form()).status_code == 201
    token = emailed_token(sql, RIDER, "verify_email")
    assert client.post("/api/auth/verify-email", json={"token": "x" * 43}).status_code == 400
    assert client.post("/api/auth/verify-email", json={"token": "short"}).status_code == 400
    assert client.post("/api/auth/verify-email", json={}).status_code == 400

    sql("UPDATE email_verifications SET expires_at = %s", (now() - timedelta(minutes=1),))
    res = client.post("/api/auth/verify-email", json={"token": token})
    assert res.status_code == 400 and "expired" in res.get_json()["error"]
    sql("UPDATE email_verifications SET expires_at = %s", (now() + timedelta(hours=1),))

    assert client.post("/api/auth/verify-email", json={"token": token}).get_json()["alreadyVerified"] is False
    # A second click (or a mail app opening the link first) is harmless.
    again = client.post("/api/auth/verify-email", json={"token": token})
    assert again.status_code == 200 and again.get_json()["alreadyVerified"] is True
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title='New rider application'")[0]["n"] == 1


def test_resend_replaces_the_old_link_and_never_reveals_accounts(client, sql):
    assert post(client, rider_form()).status_code == 201
    old = emailed_token(sql, RIDER, "verify_email")
    assert client.post("/api/auth/resend-verification", json={"email": "Test.Rider@sjp.ac.lk"}).get_json() == {"ok": True}
    new = emailed_token(sql, RIDER, "verify_email")
    assert new != old
    assert client.post("/api/auth/verify-email", json={"token": old}).status_code == 400
    assert client.post("/api/auth/verify-email", json={"token": new}).status_code == 200

    # Unknown, already confirmed or invalid: same answer, no email.
    count = sql("SELECT COUNT(*) n FROM email_outbox")[0]["n"]
    for email in ("nobody@example.edu", MIRA, RIDER):
        assert client.post("/api/auth/resend-verification", json={"email": email}).get_json() == {"ok": True}
    assert sql("SELECT COUNT(*) n FROM email_outbox")[0]["n"] == count
    assert client.post("/api/auth/resend-verification", json={"email": "nope"}).status_code == 400


def test_reapplying_with_a_new_email_needs_a_new_confirmation(client, sql, admin_headers):
    assert post(client, rider_form()).status_code == 201
    confirm_email(client, sql, RIDER)
    [application] = sql("SELECT id FROM verification_applications a WHERE user_id=(SELECT id FROM users WHERE email=%s)", (RIDER,))
    client.post(f"/api/admin/approvals/{application['id']}", json={"status": "rejected"}, headers=admin_headers)

    # Same email: the earlier confirmation no longer counts (Campus Shield C4). Admins hear about the new
    # application only once the address is confirmed again.
    assert post(client, rider_form(password="new-pass-2")).status_code == 201
    assert sql("SELECT email_verified_at FROM users WHERE email=%s", (RIDER,)) == [{"email_verified_at": None}]
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title='New rider application'")[0]["n"] == 1
    confirm_email(client, sql, RIDER)
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title='New rider application'")[0]["n"] == 2
    [second] = sql("SELECT id FROM verification_applications WHERE verification_status='pending' AND user_id=(SELECT id FROM users WHERE email=%s)", (RIDER,))
    client.post(f"/api/admin/approvals/{second['id']}", json={"status": "rejected"}, headers=admin_headers)

    # Same ID number, new email: must confirm the new address.
    assert post(client, rider_form(email="rider.new@sjp.ac.lk")).status_code == 201
    assert sql("SELECT email_verified_at FROM users WHERE email='rider.new@sjp.ac.lk'") == [{"email_verified_at": None}]
    res = login(client, "courier", "rider.new@sjp.ac.lk", "rider-pass-1")
    assert res.status_code == 403 and "confirm your email" in res.get_json()["error"]
    confirm_email(client, sql, "rider.new@sjp.ac.lk")


# ------------------------------------------------------------------ password reset
def test_password_reset_flow(client, sql):
    old_session = login(client, "customer", MIRA, customerSubRole="student")
    assert client.post("/api/auth/forgot-password", json={"email": MIRA}).get_json() == {"ok": True}
    token = emailed_token(sql, MIRA, "password_reset")
    [row] = sql("SELECT * FROM password_resets")
    assert row["token_hash"] != token and timedelta(minutes=29) < row["expires_at"] - now() <= timedelta(minutes=30)

    assert client.post("/api/auth/reset-password", json={"token": token, "password": "12345"}).status_code == 400
    res = client.post("/api/auth/reset-password", json={"token": token, "password": "brand-new-pass"})
    assert res.status_code == 200 and res.get_json() == {"ok": True}

    assert login(client, "customer", MIRA, "demo123", customerSubRole="student").status_code == 401
    assert login(client, "customer", MIRA, "brand-new-pass", customerSubRole="student").status_code == 200
    # Sessions from before the reset are signed out.
    assert client.get("/api/auth/me", headers=bearer(old_session)).status_code == 401
    # The link works once.
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "another-pass"}).status_code == 400
    [changed] = sql("SELECT * FROM email_outbox WHERE kind='password_changed'")
    assert changed["to_email"] == MIRA and not changed["has_secret"]
    assert sql("SELECT used_at IS NOT NULL u FROM password_resets") == [{"u": 1}]


def test_reset_links_expire_and_only_the_newest_works(client, sql):
    client.post("/api/auth/forgot-password", json={"email": MIRA})
    first = emailed_token(sql, MIRA, "password_reset")
    client.post("/api/auth/forgot-password", json={"email": MIRA})
    second = emailed_token(sql, MIRA, "password_reset")
    assert client.post("/api/auth/reset-password", json={"token": first, "password": "brand-new-pass"}).status_code == 400
    sql("UPDATE password_resets SET expires_at = %s", (now() - timedelta(seconds=1),))
    assert client.post("/api/auth/reset-password", json={"token": second, "password": "brand-new-pass"}).status_code == 400
    assert login(client, "customer", MIRA, customerSubRole="student").status_code == 200  # unchanged


def test_reset_is_refused_for_suspended_accounts(client, sql):
    sql("UPDATE users SET status='suspended' WHERE email=%s", (MIRA,))
    client.post("/api/auth/forgot-password", json={"email": MIRA})
    assert sql("SELECT COUNT(*) n FROM email_outbox")[0]["n"] == 0


def test_resetting_the_password_also_confirms_the_email(client, sql):
    assert post(client, rider_form()).status_code == 201
    client.post("/api/auth/forgot-password", json={"email": RIDER})
    token = emailed_token(sql, RIDER, "password_reset")
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "brand-new-pass"}).status_code == 200
    assert sql("SELECT email_verified_at IS NOT NULL v FROM users WHERE email=%s", (RIDER,)) == [{"v": 1}]
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title='New rider application'")[0]["n"] == 1


# ------------------------------------------------------------------ change password
def test_change_password(client, sql):
    first = login(client, "customer", MIRA, customerSubRole="student")
    other_device = login(client, "customer", MIRA, customerSubRole="student")
    h = bearer(first)
    url = "/api/auth/change-password"
    res = client.post(url, json={"currentPassword": "wrong-pass", "newPassword": "brand-new-pass"}, headers=h)
    assert res.status_code == 400 and "current password" in res.get_json()["error"]
    assert client.post(url, json={"currentPassword": "demo123", "newPassword": "123"}, headers=h).status_code == 400
    assert client.post(url, json={"currentPassword": "demo123", "newPassword": "demo123"}, headers=h).status_code == 400

    res = client.post(url, json={"currentPassword": "demo123", "newPassword": "brand-new-pass"}, headers=h)
    assert res.status_code == 200
    body = res.get_json()
    assert body["ok"] is True and body["user"]["email"] == MIRA and body["token"]
    # This browser keeps working with the new token; older tokens (other devices) stop.
    assert client.get("/api/auth/me", headers=bearer(res)).status_code == 200
    assert client.get("/api/auth/me", headers=h).status_code == 401
    assert client.get("/api/auth/me", headers=bearer(other_device)).status_code == 401
    assert login(client, "customer", MIRA, "brand-new-pass", customerSubRole="student").status_code == 200
    assert sql("SELECT COUNT(*) n FROM email_outbox WHERE kind='password_changed'")[0]["n"] == 1


def test_change_password_needs_sign_in(client):
    assert client.post("/api/auth/change-password", json={}).status_code == 401


# ------------------------------------------------------------------ token_version
def test_logout_ends_the_session_everywhere(client):
    res = login(client, "customer", MIRA, customerSubRole="student")
    h = bearer(res)
    assert client.get("/api/auth/me", headers=h).status_code == 200
    assert client.post("/api/auth/logout", headers=h).get_json() == {"ok": True}
    assert client.get("/api/auth/me", headers=h).status_code == 401
    # Logging out with a dead or missing token is still fine.
    assert client.post("/api/auth/logout", headers=h).get_json() == {"ok": True}
    assert client.post("/api/auth/logout").get_json() == {"ok": True}
    assert login(client, "customer", MIRA, customerSubRole="student").status_code == 200


def test_suspension_ends_sessions_even_after_reactivation(client, admin_headers):
    old = bearer(login(client, "courier", "ari@sjp.ac.lk"))
    client.post("/api/admin/users/u_cou/status", json={"status": "suspended"}, headers=admin_headers)
    assert client.get("/api/auth/me", headers=old).status_code == 403
    client.post("/api/admin/users/u_cou/status", json={"status": "active"}, headers=admin_headers)
    assert client.get("/api/auth/me", headers=old).status_code == 401
    assert client.get("/api/auth/me", headers=bearer(login(client, "courier", "ari@sjp.ac.lk"))).status_code == 200


def test_tokens_without_a_device_session_must_sign_in_again(client, app):
    # Campus Shield phase B: every token belongs to a device session (`sid`). Tokens from before
    # (Phase 1 ones had no "ver" either) are refused once, so everyone signs in again after the upgrade.
    claims = {"sub": "u_cus", "role": "customer", "iat": datetime.now(timezone.utc),
              "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}
    token = jwt.encode(claims, app.config["JWT_SECRET"], algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


# ------------------------------------------------------------------ rate limits
def test_failed_logins_are_limited_per_account(client, sql):
    for _ in range(10):
        assert login(client, "customer", MIRA, "wrong-pass", customerSubRole="student").status_code == 401
    res = login(client, "customer", MIRA, "demo123", customerSubRole="student")
    assert res.status_code == 429 and int(res.headers["Retry-After"]) > 0
    assert "reset your password" in res.get_json()["error"]
    # Other accounts on the same network are not affected.
    assert login(client, "courier", "ari@sjp.ac.lk").status_code == 200
    # Keys are stored hashed.
    assert MIRA not in str(sql("SELECT key_hash FROM auth_rate_limits"))
    # Once the window has passed, signing in works again.
    sql("UPDATE auth_rate_limits SET created_at = created_at - INTERVAL 16 MINUTE")
    assert login(client, "customer", MIRA, "demo123", customerSubRole="student").status_code == 200


def test_successful_login_clears_earlier_failures(client):
    for _ in range(9):
        login(client, "customer", MIRA, "wrong-pass", customerSubRole="student")
    assert login(client, "customer", MIRA, customerSubRole="student").status_code == 200
    for _ in range(9):
        login(client, "customer", MIRA, "wrong-pass", customerSubRole="student")
    assert login(client, "customer", MIRA, customerSubRole="student").status_code == 200


def test_email_requests_are_limited_per_address(client, sql):
    for _ in range(3):
        assert client.post("/api/auth/forgot-password", json={"email": MIRA}).status_code == 200
    res = client.post("/api/auth/forgot-password", json={"email": MIRA})
    assert res.status_code == 429 and res.headers["Retry-After"]
    assert sql("SELECT COUNT(*) n FROM email_outbox")[0]["n"] == 3
    # A different address is still fine.
    assert client.post("/api/auth/forgot-password", json={"email": "ari@sjp.ac.lk"}).status_code == 200


def test_wrong_links_are_limited_per_ip(client):
    for _ in range(30):
        assert client.post("/api/auth/reset-password", json={"token": "a" * 43, "password": "brand-new-pass"}).status_code == 400
    assert client.post("/api/auth/verify-email", json={"token": "a" * 43}).status_code == 429


def test_wrong_current_password_is_limited(client):
    h = bearer(login(client, "customer", MIRA, customerSubRole="student"))
    for _ in range(10):
        client.post("/api/auth/change-password", json={"currentPassword": "nope-nope", "newPassword": "brand-new-pass"}, headers=h)
    res = client.post("/api/auth/change-password", json={"currentPassword": "demo123", "newPassword": "brand-new-pass"}, headers=h)
    assert res.status_code == 429


def test_registrations_are_limited_per_ip(client, app):
    app.config["RATE_LIMITS"] = {**app.config["RATE_LIMITS"], "register_ip": (2, 3600)}
    assert post(client, rider_form()).status_code == 201
    assert post(client, rider_form(email="r2@sjp.ac.lk", idNumber="r2")).status_code == 201
    assert post(client, rider_form(email="r3@sjp.ac.lk", idNumber="r3")).status_code == 429


def test_rate_limits_can_be_switched_off(client, app):
    app.config["RATE_LIMITS_ENABLED"] = False
    for _ in range(12):
        login(client, "customer", MIRA, "wrong-pass", customerSubRole="student")
    assert login(client, "customer", MIRA, customerSubRole="student").status_code == 200


# ------------------------------------------------------------------ outbox / sender
def _deliver(app, send):
    import mailer

    with app.app_context():
        return mailer.deliver_due(app.config, send=send)


def test_sender_delivers_and_wipes_one_time_links(client, sql, app):
    assert post(client, rider_form()).status_code == 201
    client.post("/api/auth/forgot-password", json={"email": MIRA})
    h = bearer(login(client, "customer", MIRA, customerSubRole="student"))
    client.post("/api/auth/change-password", json={"currentPassword": "demo123", "newPassword": "brand-new-pass"}, headers=h)
    sent = []
    assert _deliver(app, lambda cfg, msg: sent.append(msg)) == {"sent": 3, "retry": 0, "failed": 0}
    assert sent[0]["To"] == f"Test Rider <{RIDER}>"
    assert [m["To"].split("<")[-1].rstrip(">") for m in sent] == [RIDER, MIRA, MIRA]
    assert "J Eats" in sent[0]["From"]
    assert sent[0].get_body(("html",)) is not None and "/verify-email?token=" in sent[0].get_body(("plain",)).get_content()
    rows = {r["kind"]: r for r in sql("SELECT * FROM email_outbox")}
    assert all(r["status"] == "sent" and r["sent_at"] for r in rows.values())
    assert rows["verify_email"]["body_text"] is None and rows["password_reset"]["body_html"] is None
    assert rows["password_changed"]["body_text"]  # no secret in it, kept for the record
    # Nothing is sent twice.
    assert _deliver(app, lambda cfg, msg: sent.append(msg)) == {"sent": 0, "retry": 0, "failed": 0}


def test_sender_retries_with_backoff_then_gives_up(client, sql, app):
    client.post("/api/auth/forgot-password", json={"email": MIRA})

    def broken(cfg, msg):
        raise OSError("connection refused")

    assert _deliver(app, broken) == {"sent": 0, "retry": 1, "failed": 0}
    [row] = sql("SELECT * FROM email_outbox")
    assert row["status"] == "pending" and row["attempts"] == 1 and "connection refused" in row["last_error"]
    assert row["next_attempt_at"] > now()
    assert _deliver(app, broken) == {"sent": 0, "retry": 0, "failed": 0}  # not due yet
    for _ in range(app.config["EMAIL_MAX_ATTEMPTS"] - 1):
        sql("UPDATE email_outbox SET next_attempt_at = %s", (now() - timedelta(seconds=1),))
        _deliver(app, broken)
    [row] = sql("SELECT * FROM email_outbox")
    assert row["status"] == "failed" and row["attempts"] == app.config["EMAIL_MAX_ATTEMPTS"]


def test_abandoned_sends_are_picked_up_again(client, sql, app):
    client.post("/api/auth/forgot-password", json={"email": MIRA})
    sql("UPDATE email_outbox SET status='sending', claim_token='x', claimed_at = %s", (now() - timedelta(minutes=11),))
    assert _deliver(app, lambda cfg, msg: None)["sent"] == 1


def test_without_smtp_settings_emails_go_to_the_log(client, app, caplog):
    import mailer

    assert app.config["SMTP_HOST"] == "" or pytest.skip("SMTP_HOST is set in this environment")
    assert mailer.transport(app.config) is mailer.send_console
    client.post("/api/auth/forgot-password", json={"email": MIRA})
    with caplog.at_level("WARNING", logger="jeats.mail"), app.app_context():
        assert mailer.deliver_due(app.config)["sent"] == 1
    assert "/reset-password?token=" in caplog.text and "Reset your J Eats password" in caplog.text


def test_smtp_delivery_to_a_local_mail_server(client, sql, app):
    """Real SMTP conversation with a throwaway local server (no internet needed)."""
    controller_mod = pytest.importorskip("aiosmtpd.controller")
    import mailer

    received = []

    class Handler:
        async def handle_DATA(self, server, session, envelope):
            received.append(envelope)
            return "250 OK"

    import socket

    with socket.socket() as probe:  # pick a free port
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    controller = controller_mod.Controller(Handler(), hostname="127.0.0.1", port=port)
    controller.start()
    try:
        app.config.update(SMTP_HOST="127.0.0.1", SMTP_PORT=port, SMTP_SECURITY="none", SMTP_USER="",
                          MAIL_FROM="jeats@example.test")
        assert mailer.transport(app.config) is mailer.send_smtp
        client.post("/api/auth/forgot-password", json={"email": MIRA})
        with app.app_context():
            assert mailer.deliver_due(app.config) == {"sent": 1, "retry": 0, "failed": 0}
    finally:
        controller.stop()
    [env] = received
    assert env.rcpt_tos == [MIRA] and env.mail_from == "jeats@example.test"
    assert b"Subject: Reset your J Eats password" in env.content and b"/reset-password?token=" in env.content


def test_smtp_failure_is_recorded_not_raised(client, sql, app):
    import mailer

    app.config.update(SMTP_HOST="127.0.0.1", SMTP_PORT=1, SMTP_SECURITY="none", SMTP_TIMEOUT=2)
    client.post("/api/auth/forgot-password", json={"email": MIRA})
    with app.app_context():
        assert mailer.deliver_due(app.config) == {"sent": 0, "retry": 1, "failed": 0}
    assert "SendError" not in sql("SELECT last_error FROM email_outbox")[0]["last_error"]


def test_an_email_is_only_queued_if_the_request_succeeds(client, sql, app, monkeypatch):
    """The outbox row is part of the same transaction as the change."""
    import db

    real = db.Tx.execute
    queued = []

    def failing_after_queue(self, statement, params=None):
        if "INSERT INTO email_outbox" in statement:
            queued.append(True)
        if statement.lstrip().startswith("INSERT INTO system_logs"):
            raise RuntimeError("simulated failure after the email was queued")
        return real(self, statement, params)

    monkeypatch.setattr(db.Tx, "execute", failing_after_queue)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    assert post(client, rider_form()).status_code == 500
    monkeypatch.setattr(db.Tx, "execute", real)
    assert queued and sql("SELECT COUNT(*) n FROM email_outbox")[0]["n"] == 0
