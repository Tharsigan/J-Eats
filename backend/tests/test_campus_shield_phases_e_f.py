"""Campus Shield Phases E + F: rate limits, file disposition, security centre APIs."""
from __future__ import annotations

import pytest

from conftest import login


# ---------------------------------------------------------------- E1 rate limiting
def test_order_create_rate_limit_returns_429(client, customer_headers, app):
    app.config["RATE_LIMITS"] = {**app.config["RATE_LIMITS"], "order_create_user": (3, 600)}
    codes = []
    for _ in range(5):
        res = client.post(
            "/api/orders",
            json={"lines": [], "fulfillment": "pickup", "payment": "wallet"},
            headers=customer_headers,
        )
        codes.append(res.status_code)
    assert 429 in codes
    res = client.post(
        "/api/orders",
        json={"lines": [], "fulfillment": "pickup", "payment": "wallet"},
        headers=customer_headers,
    )
    assert res.status_code == 429
    assert res.headers.get("Retry-After")
    assert res.get_json().get("code") == "rate_limited"


def test_stream_ticket_rate_limit(client, customer_headers, app):
    app.config["RATE_LIMITS"] = {**app.config["RATE_LIMITS"], "stream_ticket_user": (2, 300)}
    assert client.post("/api/notifications/stream-ticket", headers=customer_headers).status_code == 200
    assert client.post("/api/notifications/stream-ticket", headers=customer_headers).status_code == 200
    res = client.post("/api/notifications/stream-ticket", headers=customer_headers)
    assert res.status_code == 429


# ---------------------------------------------------------------- F APIs authz
def test_security_centre_admin_only(client, customer_headers, admin_headers, sql):
    if not sql(
        "SELECT COUNT(*) AS n FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'security_audit_events'"
    )[0]["n"]:
        pytest.skip("migration 036 missing")
    assert client.get("/api/admin/security/summary", headers=customer_headers).status_code == 403
    res = client.get("/api/admin/security/summary", headers=admin_headers)
    assert res.status_code == 200
    body = res.get_json()
    assert "totalEvents" in body and "failedLogins" in body and "activeSessions" in body


def test_security_alerts_list_and_ack_need_reauth(client, admin_headers, sql):
    if not sql(
        "SELECT COUNT(*) AS n FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'security_alerts'"
    )[0]["n"]:
        pytest.skip("migration 037 missing")
    res = client.get("/api/admin/security/alerts?status=all&limit=5", headers=admin_headers)
    assert res.status_code == 200
    fake = "00000000-0000-0000-0000-000000000001"
    res = client.post(f"/api/admin/security/alerts/{fake}/acknowledge", headers=admin_headers)
    assert res.status_code in (401, 404)


def test_admin_mfa_status_hides_secrets(client, admin_headers, sql):
    rows = sql("SELECT id FROM users WHERE email = %s", ("mira.demo@example.edu",))
    if not rows:
        pytest.skip("demo customer missing")
    mira = rows[0]["id"]
    res = client.get(f"/api/admin/security/users/{mira}/mfa", headers=admin_headers)
    assert res.status_code == 200
    body = res.get_json()
    forbidden_keys = {"secret", "totpSecret", "otpauth", "recoveryCodes", "recoveryCode", "password"}
    assert forbidden_keys.isdisjoint(body.keys())
    assert "methods" in body and "enabled" in body
    assert isinstance(body["methods"], list)


def test_admin_sessions_require_user_id(client, admin_headers, customer_headers):
    assert client.get("/api/admin/security/sessions", headers=admin_headers).status_code == 400
    me = client.get("/api/auth/me", headers=customer_headers).get_json()
    res = client.get(f"/api/admin/security/sessions?userId={me['id']}", headers=admin_headers)
    assert res.status_code == 200
    assert "sessions" in res.get_json()
    for s in res.get_json()["sessions"]:
        assert "token" not in s and "jwt" not in str(s).lower()


def test_customer_cannot_revoke_via_security_api(client, customer_headers):
    assert client.delete("/api/admin/security/sessions/x", headers=customer_headers).status_code == 403
    assert client.post(
        "/api/admin/security/users/x/sessions/revoke-all",
        json={"confirm": True},
        headers=customer_headers,
    ).status_code == 403


def test_verification_document_download_has_nosniff(client, admin_headers, sql, app):
    docs = sql("SELECT id FROM verification_documents LIMIT 1")
    assert docs
    from uploads import Upload, save

    with app.app_context():
        file_url = save(Upload(data=b"%PDF-1.4\n%%EOF\n", ext="pdf", display_name="test.pdf", kind="test"))
    sql("UPDATE verification_documents SET file_url = %s WHERE id = %s", (file_url, docs[0]["id"]))
    res = client.get(f"/api/admin/documents/{docs[0]['id']}", headers=admin_headers)
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert "no-store" in (res.headers.get("Cache-Control") or "")


def test_contract_matrix_includes_security_centre(app):
    """Sanity: new admin security routes are registered."""
    paths = {r.rule for r in app.url_map.iter_rules()}
    assert any(p.endswith("/admin/security/summary") for p in paths)
    assert any(p.endswith("/admin/security/alerts") for p in paths)
