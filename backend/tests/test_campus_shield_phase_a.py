"""Campus Shield phase A: the confirmed findings C3, C4, C6, C7 and the ticket and email fixes (W3, W4, W1)."""
import io
from datetime import datetime, timedelta, timezone

import jwt as pyjwt
import pytest

from conftest import PDF, confirm_email, emailed_token, login
from test_courier import headers, ready_order, rider  # noqa: F401  (fixtures)


# ---------------------------------------------------------------- C3 rider order access
def test_a_rider_cannot_read_the_full_order_of_an_open_job(client, rider, ready_order):
    oid = ready_order["id"]
    [job] = client.get("/api/courier/jobs", headers=rider).get_json()
    assert job["status"] == "open"
    assert client.get(f"/api/orders/{oid}", headers=rider).status_code == 404
    assert client.get(f"/api/orders/{oid}/receipt", headers=rider).status_code == 404


def test_the_rider_who_holds_the_job_still_reads_the_order(client, rider, ready_order):
    client.post(f"/api/courier/jobs/{ready_order['jobId']}/accept", headers=rider)
    res = client.get(f"/api/orders/{ready_order['id']}", headers=rider)
    assert res.status_code == 200 and res.get_json()["customerName"]
    assert res.get_json().get("handoverCode") is None  # the PIN stays with the customer


def test_another_rider_cannot_read_an_accepted_job(client, rider, ready_order):
    client.post(f"/api/courier/jobs/{ready_order['jobId']}/accept", headers=rider)
    other = headers(client, "courier", "dilan.rider@sjp.ac.lk")
    assert client.get(f"/api/orders/{ready_order['id']}", headers=other).status_code == 404


# ---------------------------------------------------------------- C4 re-registration
def _customer_form(email, password="long-enough-pass", name="Re Applicant"):
    return {"role": "customer", "name": name, "email": email, "password": password, "idNumber": "REAPPLY01",
            "customerSubRole": "academic", "verificationDoc": (io.BytesIO(PDF), "id.pdf"),
            "verificationDocKind": "Staff ID"}


def test_reapplying_with_a_rejected_confirmed_email_must_confirm_it_again(client, sql, admin_headers):
    email = "reapply.someone@sjp.ac.lk"
    assert client.post("/api/auth/register", data=_customer_form(email), content_type="multipart/form-data").status_code == 201
    confirm_email(client, sql, email)
    [app_row] = sql("SELECT a.id FROM verification_applications a JOIN users u ON u.id = a.user_id WHERE u.email=%s", (email,))
    client.post(f"/api/admin/approvals/{app_row['id']}", json={"status": "rejected"}, headers=admin_headers)
    sql("DELETE FROM notifications WHERE role='admin' AND type='application_new'")

    res = client.post("/api/auth/register", data=_customer_form(email, name="Someone Else"),
                      content_type="multipart/form-data")
    assert res.status_code == 201
    [user] = sql("SELECT email_verified_at FROM users WHERE email=%s", (email,))
    assert user["email_verified_at"] is None
    # Admins hear nothing until the new registrant proves the inbox ...
    assert sql("SELECT COUNT(*) n FROM notifications WHERE role='admin' AND type='application_new'")[0]["n"] == 0
    # ... which takes the newly emailed link.
    assert emailed_token(sql, email, "verify_email")


# ---------------------------------------------------------------- C6 health endpoint
def test_health_db_says_only_ok_to_the_public(client, customer_headers):
    for h in ({}, customer_headers):
        res = client.get("/api/health/db", headers=h)
        assert res.status_code == 200 and res.get_json() == {"status": "ok"}


def test_health_db_details_are_for_admins(client, admin_headers):
    body = client.get("/api/health/db", headers=admin_headers).get_json()
    assert body["status"] == "ok" and "mysql_version" in body and "users" in body["row_counts"]


def test_health_db_never_shows_the_database_error(client, monkeypatch):
    import routes.health as health

    def boom(*_a, **_k):
        raise RuntimeError("Access denied for user 'root'@'localhost'")

    monkeypatch.setattr(health, "query_one", boom)
    res = client.get("/api/health/db")
    assert res.status_code == 503 and "root" not in res.get_data(as_text=True)


# ---------------------------------------------------------------- C7 password policy
@pytest.mark.parametrize("bad, why", [
    ("abc123", "8 to 128"),
    ("1234567", "8 to 128"),
    ("password1", "too common"),
    ("Pass Word 1", "too common"),
    ("aaaaaaaaaa", "too common"),
    ("strong.rider01", "email"),
])
def test_new_passwords_follow_the_policy(client, bad, why):
    form = _customer_form("strong.rider@sjp.ac.lk", password=bad)
    res = client.post("/api/auth/register", data=form, content_type="multipart/form-data")
    assert res.status_code == 400 and why in res.get_json()["error"]


def test_policy_also_applies_to_change_and_reset(client, sql):
    h = {"Authorization": "Bearer " + login(client, "customer", "mira.demo@example.edu",
                                              customerSubRole="student").get_json()["token"]}
    res = client.post("/api/auth/change-password", json={"currentPassword": "demo123", "newPassword": "12345678"},
                      headers=h)
    assert res.status_code == 400 and "too common" in res.get_json()["error"]
    client.post("/api/auth/forgot-password", json={"email": "mira.demo@example.edu"})
    token = emailed_token(sql, "mira.demo@example.edu", "password_reset")
    res = client.post("/api/auth/reset-password", json={"token": token, "password": "Mira Sen 1"})
    assert res.status_code == 400 and "name" in res.get_json()["error"]
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "a quiet blue kettle"}).status_code == 200


def test_existing_short_passwords_still_sign_in(client):
    # demo123 is 7 characters: the policy only applies when a password is set.
    assert login(client, "customer", "mira.demo@example.edu", customerSubRole="student").status_code == 200


# ---------------------------------------------------------------- W4 / W1 single-use tickets
def test_notification_stream_ticket_works_once(client, customer_headers, app):
    app.config.update(NOTIFY_STREAM_SECONDS=0.2, NOTIFY_STREAM_POLL_SECONDS=0.05)
    t = client.post("/api/notifications/stream-ticket", headers=customer_headers).get_json()["ticket"]
    first = client.get(f"/api/notifications/stream?ticket={t}")
    assert first.status_code == 200
    first.close()
    assert client.get(f"/api/notifications/stream?ticket={t}").status_code == 401


def test_a_ticket_without_an_id_is_refused(client, app):
    now = datetime.now(timezone.utc)
    t = pyjwt.encode({"sub": "u_cus", "ver": 0, "aud": "jeats:notification-stream", "typ": "notification-stream",
                      "iat": now, "exp": now + timedelta(seconds=60)}, app.config["JWT_SECRET"], algorithm="HS256")
    assert client.get(f"/api/notifications/stream?ticket={t}").status_code == 401


def test_used_ticket_ids_are_shared_through_the_database(app, sql):
    import security

    with app.app_context():
        exp = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=60)
        assert security.claim_ticket("jti-shared-1", exp) is True
        assert security.claim_ticket("jti-shared-1", exp) is False
    assert sql("SELECT COUNT(*) n FROM used_tickets WHERE jti='jti-shared-1'")[0]["n"] == 1


def test_expired_ticket_ids_are_cleaned_up(app, sql):
    import security_jobs

    sql("INSERT INTO used_tickets (jti, expires_at) VALUES ('old-jti', '2020-01-01 00:00:00')")
    with app.app_context():
        security_jobs.cleanup(datetime.now(timezone.utc))
    assert sql("SELECT COUNT(*) n FROM used_tickets WHERE jti='old-jti'")[0]["n"] == 0


# ---------------------------------------------------------------- W3 email bodies with secrets
def test_a_reset_email_that_fails_for_good_loses_its_link(app, client, sql):
    import mailer

    client.post("/api/auth/forgot-password", json={"email": "mira.demo@example.edu"})
    sql("UPDATE email_outbox SET attempts = %s WHERE kind='password_reset'", (app.config["EMAIL_MAX_ATTEMPTS"] - 1,))

    def fail(*_a, **_k):
        raise OSError("smtp down")

    with app.app_context():
        mailer.deliver_due(app.config, send=fail)
    [row] = sql("SELECT status, body_text, body_html FROM email_outbox WHERE kind='password_reset'")
    assert row["status"] == "failed" and row["body_text"] is None and row["body_html"] is None
