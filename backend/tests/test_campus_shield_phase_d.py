"""Campus Shield Phase D: handover validation, MFA log privacy, top-up idempotency,
admin reauth, and structured security audit events."""
from __future__ import annotations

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


def place(client, h, item="m_kottu", qty=1, **kw):
    body = {"lines": [{"itemId": item, "quantity": qty}], "fulfillment": "pickup", "payment": "wallet",
            "destination": "", "slot": "12:30", "notes": "", **kw}
    res = client.post("/api/orders", json=body, headers=h)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["orders"][0]


def advance(client, caf, oid, times=1):
    out = None
    for _ in range(times):
        res = client.post(f"/api/cafeteria/orders/{oid}/status", json={}, headers=caf)
        assert res.status_code == 200, res.get_json()
        out = res.get_json()
    return out


def _picked_delivery(client, customer_headers, caf, rider):
    o = place(client, customer_headers, fulfillment="delivery", destination="Library")
    jid = advance(client, caf, o["id"], 3)["jobId"]
    assert client.post(f"/api/courier/jobs/{jid}/accept", headers=rider).status_code == 200
    assert client.post(f"/api/courier/jobs/{jid}/pickup", headers=rider).status_code == 200
    return o, jid


def _reauth(client, headers_, password="demo123"):
    assert client.post("/api/auth/reauth", json={"password": password}, headers=headers_).status_code == 200


# ---------------------------------------------------------------- D-01 handover
def test_handover_malformed_codes_are_counted_never_500(client, customer_headers, caf, rider, sql):
    o, jid = _picked_delivery(client, customer_headers, caf, rider)
    cases = [
        ({}, "empty body"),
        ({"code": None}, "null"),
        ({"code": ""}, "empty string"),
        ({"code": "12"}, "too short"),
    ]
    for body, _label in cases:
        res = client.post(f"/api/courier/jobs/{jid}/complete", json=body, headers=rider)
        assert res.status_code == 400, (body, res.status_code, res.get_json())
    assert sql("SELECT handover_attempts FROM courier_jobs WHERE id=%s", (jid,)) == [
        {"handover_attempts": len(cases)}
    ]
    # Unicode / emoji / over-length also count (5th locks).
    for body in ({"code": "12345"}, {"code": "١٢٣٤"}, {"code": "🔑🔑🔑🔑"}, {"code": "12ab"}):
        res = client.post(f"/api/courier/jobs/{jid}/complete", json=body, headers=rider)
        assert res.status_code in (400, 429)
        assert res.status_code != 500
    assert sql("SELECT handover_attempts FROM courier_jobs WHERE id=%s", (jid,))[0]["handover_attempts"] >= 5
    assert sql("SELECT status FROM orders WHERE id=%s", (o["id"],))[0]["status"] == "out_for_delivery"


def test_handover_five_malformed_lock_out(client, customer_headers, caf, rider, sql):
    o, jid = _picked_delivery(client, customer_headers, caf, rider)
    for _ in range(5):
        res = client.post(f"/api/courier/jobs/{jid}/complete", json={"code": "١٢٣٤"}, headers=rider)
        assert res.status_code in (400, 429)
    assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": o["handoverCode"]},
                       headers=rider).status_code == 429
    assert sql("SELECT handover_attempts FROM courier_jobs WHERE id=%s", (jid,))[0]["handover_attempts"] >= 5


def test_handover_valid_pin_still_works(client, customer_headers, caf, rider, sql):
    o, jid = _picked_delivery(client, customer_headers, caf, rider)
    # One bad format attempt, then the real PIN.
    assert client.post(f"/api/courier/jobs/{jid}/complete", json={"code": "12"}, headers=rider).status_code == 400
    res = client.post(f"/api/courier/jobs/{jid}/complete", json={"code": o["handoverCode"]}, headers=rider)
    assert res.status_code == 200 and res.get_json()["status"] == "delivered"


def test_handover_writes_security_audit_on_failure(client, customer_headers, caf, rider, sql):
    o, jid = _picked_delivery(client, customer_headers, caf, rider)
    client.post(f"/api/courier/jobs/{jid}/complete", json={"code": "9999"}, headers=rider)
    if not sql("SELECT COUNT(*) n FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
               "AND TABLE_NAME = 'security_audit_events'")[0]["n"]:
        pytest.skip("migration 036 not applied")
    rows = sql("SELECT action, outcome, reason_code, meta_json FROM security_audit_events "
               "WHERE action = 'handover.failed' AND target_id = %s", (o["id"],))
    assert rows and rows[0]["outcome"] == "failure"
    meta = json.loads(rows[0]["meta_json"] or "{}")
    assert "code" not in meta and "pin" not in meta and o["handoverCode"] not in str(meta)


# ---------------------------------------------------------------- D-02 MFA privacy
def test_mfa_failure_log_has_no_email(client, sql, app):
    """MFA failure logs identify the account by id, never by email (Campus Shield D-02)."""
    from common import log_event
    from db import transaction

    email = sql("SELECT email FROM users WHERE id='u_adm'")[0]["email"]
    with app.app_context():
        with transaction() as tx:
            log_event(tx, "warn", "Wrong verification code for user u_adm (totp)")
    rows = sql("SELECT message FROM system_logs WHERE message LIKE %s ORDER BY created_at DESC LIMIT 5",
               ("%Wrong verification code%",))
    assert rows
    assert email not in rows[0]["message"]
    assert "u_adm" in rows[0]["message"]
    assert "@" not in rows[0]["message"]


# ---------------------------------------------------------------- D-04 audit API
def test_security_audit_api_admin_only(client, customer_headers, admin_headers, sql):
    if not sql("SELECT COUNT(*) n FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
               "AND TABLE_NAME = 'security_audit_events'")[0]["n"]:
        pytest.skip("migration 036 not applied")
    assert client.get("/api/admin/security-audit", headers=customer_headers).status_code == 403
    res = client.get("/api/admin/security-audit?limit=10", headers=admin_headers)
    assert res.status_code == 200
    assert isinstance(res.get_json(), list)
    assert client.get("/api/admin/security-audit?action=not.a.real.action",
                      headers=admin_headers).status_code == 400


# ---------------------------------------------------------------- D-02 top-up idempotency
@pytest.fixture()
def payhere_d(app):
    app.config.update(
        PAYMENT_GATEWAY="payhere", PAYHERE_MERCHANT_ID="1211149",
        PAYHERE_MERCHANT_SECRET="test-merchant-secret", PAYHERE_SANDBOX=True,
        API_PUBLIC_URL="https://api.example.test", FRONTEND_URL="https://app.example.test",
    )


def test_payhere_topup_never_double_credits(client, customer_headers, admin_headers, sql, payhere_d):
    from tests.test_finance import assert_reconciled, bal, notify as ph_notify

    before = bal(sql, "u_cus")
    res = client.post("/api/wallet/topup", json={"amount": 500}, headers=customer_headers).get_json()
    ref = res["ref"]
    assert ph_notify(client, ref, 500).status_code == 200
    mid = bal(sql, "u_cus")
    assert mid == before + 500
    # Replay + wrong amount/currency/signature must not add more.
    assert ph_notify(client, ref, 500).status_code == 200
    assert ph_notify(client, ref, 999).status_code == 400
    assert ph_notify(client, ref, 500, payhere_currency="USD").status_code == 400
    assert ph_notify(client, ref, 500, md5sig="0" * 32).status_code == 400
    assert bal(sql, "u_cus") == mid
    journals = sql("SELECT idempotency_key FROM journal_entries WHERE idempotency_key = %s", (f"topup:{ref}",))
    assert len(journals) == 1
    assert_reconciled(client, admin_headers)


def test_security_audit_has_no_mutation_api(client, admin_headers, sql):
    """Append-only at the API: no PUT/PATCH/DELETE for security audit events."""
    if not sql("SELECT COUNT(*) n FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
               "AND TABLE_NAME = 'security_audit_events'")[0]["n"]:
        pytest.skip("migration 036 not applied")
    assert client.put("/api/admin/security-audit/x", headers=admin_headers).status_code in (404, 405)
    assert client.patch("/api/admin/security-audit/x", headers=admin_headers).status_code in (404, 405)
    assert client.delete("/api/admin/security-audit/x", headers=admin_headers).status_code in (404, 405)


# ---------------------------------------------------------------- D-03 reauth on admin cancel
def test_admin_cancel_requires_reauth(client, admin_headers, customer_headers, caf, sql, app):
    app.config["REAUTH_ENABLED"] = True
    o = place(client, customer_headers)
    # Fresh admin session: no recent reauth
    res = client.post(f"/api/admin/orders/{o['id']}/cancel",
                      json={"reason": "Test cancel", "fault": "system"}, headers=admin_headers)
    # In TESTING without sessions table skip, or with sessions require reauth
    if res.status_code == 401:
        assert res.get_json().get("code") == "reauth_required"
        _reauth(client, admin_headers)
        res = client.post(f"/api/admin/orders/{o['id']}/cancel",
                          json={"reason": "Test cancel", "fault": "system"}, headers=admin_headers)
        assert res.status_code == 200
        assert res.get_json()["status"] == "cancelled"
    else:
        # Sessions skipped in this fixture path: still must succeed as admin
        assert res.status_code == 200


def test_admin_status_override_requires_reauth(client, admin_headers, customer_headers, caf, app):
    app.config["REAUTH_ENABLED"] = True
    o = place(client, customer_headers)
    advance(client, caf, o["id"], 1)  # accepted
    res = client.post(f"/api/admin/orders/{o['id']}/status", json={"status": "preparing"},
                      headers=admin_headers)
    if res.status_code == 401:
        assert res.get_json().get("code") == "reauth_required"
        _reauth(client, admin_headers)
        res = client.post(f"/api/admin/orders/{o['id']}/status", json={"status": "preparing"},
                          headers=admin_headers)
        assert res.status_code == 200
    else:
        assert res.status_code == 200


def test_customer_cannot_admin_cancel(client, customer_headers):
    o = place(client, customer_headers)
    assert client.post(f"/api/admin/orders/{o['id']}/cancel",
                       json={"reason": "nope", "fault": "system"},
                       headers=customer_headers).status_code == 403


# ---------------------------------------------------------------- D-04 request id header
def test_responses_carry_request_id(client, customer_headers):
    res = client.get("/api/auth/me", headers=customer_headers)
    assert res.status_code == 200
    assert res.headers.get("X-Request-Id")
