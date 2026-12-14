"""Campus Shield phase C: two-step verification (TOTP, email codes, SMS behind a provider, recovery codes)."""
import re
import time

import jwt as pyjwt
import pytest

import mfa
import sms
from conftest import login

MIRA = "mira.demo@example.edu"
ADMIN = "admin@jeats.lk"
CANTEEN = "canteen@sjp.ac.lk"


@pytest.fixture()
def mfa_on(app):
    """The production policy: admin and cafeteria accounts must use a second step."""
    app.config["MFA_REQUIRED_ROLES"] = ("admin", "cafeteria")


def password_step(client, role="customer", ident=MIRA, **extra):
    if role == "customer":
        extra.setdefault("customerSubRole", "student")
    res = login(client, role, ident, **extra)
    assert res.status_code == 200, res.get_json()
    return res.get_json()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def emailed_code(sql, to):
    [row] = sql("SELECT body_text FROM email_outbox WHERE to_email=%s AND kind='mfa_code' ORDER BY id DESC LIMIT 1", (to,))
    return re.search(r"\b(\d{6})\b", row["body_text"]).group(1)


def enroll_totp_signed_in(client, headers):
    """Turn on the authenticator app from Profile > Security. Returns (secret, recovery codes)."""
    start = client.post("/api/auth/mfa/totp/start", headers=headers).get_json()
    res = client.post("/api/auth/mfa/totp/confirm", json={"setupId": start["setupId"], "code": mfa.totp_now(start["secret"])},
                      headers=headers)
    assert res.status_code == 200, res.get_json()
    return start["secret"], res.get_json().get("recoveryCodes")


def next_step_code(secret):
    """A code for the next 30-second step, so it is not a replay of the one just used."""
    return mfa.totp_now(secret, time.time() + 30)


@pytest.fixture()
def mira_with_totp(client):
    h = bearer(password_step(client)["token"])
    secret, codes = enroll_totp_signed_in(client, h)
    return secret, codes


# ---------------------------------------------------------------- the challenge is not a session
def test_required_role_gets_a_challenge_and_no_session(client, sql, mfa_on):
    body = password_step(client, "admin", ADMIN)
    assert body["mfaRequired"] and body["enrollRequired"] and "token" not in body
    assert sql("SELECT COUNT(*) n FROM user_sessions WHERE user_id='u_adm'")[0]["n"] == 0
    # The challenge token can't be used as a session token anywhere.
    assert client.get("/api/auth/me", headers=bearer(body["challengeToken"])).status_code == 401
    assert client.get("/api/admin/users", headers=bearer(body["challengeToken"])).status_code == 401
    claims = pyjwt.decode(body["challengeToken"], options={"verify_signature": False})
    assert "role" not in claims and claims["aud"] == "jeats:mfa"


def test_a_session_token_is_not_a_challenge_token(client):
    token = password_step(client)["token"]
    res = client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": token, "method": "totp", "code": "123456"})
    assert res.status_code == 401 and res.get_json()["code"] == "mfa_challenge_expired"


def test_customers_without_mfa_sign_in_as_before(client):
    assert "token" in password_step(client)


def test_required_role_sets_up_the_app_at_sign_in(client, sql, mfa_on):
    ch = password_step(client, "cafeteria", CANTEEN)["challengeToken"]
    setup = client.post("/api/auth/mfa/challenge/enroll/totp", json={"challengeToken": ch}).get_json()
    assert setup["otpauthUri"].startswith("otpauth://totp/") and setup["qrSvg"].startswith("data:image/svg+xml")
    bad = client.post("/api/auth/mfa/challenge/enroll/confirm", json={"challengeToken": ch, "method": "totp", "code": "000000"})
    assert bad.status_code == 400 and bad.get_json()["code"] == "mfa_code_wrong"
    res = client.post("/api/auth/mfa/challenge/enroll/confirm",
                      json={"challengeToken": ch, "method": "totp", "code": mfa.totp_now(setup["secret"])})
    assert res.status_code == 200, res.get_json()
    out = res.get_json()
    assert len(out["recoveryCodes"]) == 10 and client.get("/api/auth/me", headers=bearer(out["token"])).status_code == 200
    # The secret is stored encrypted, the recovery codes only as hashes.
    [row] = sql("SELECT totp_secret_enc FROM user_mfa WHERE user_id='u_caf'")
    assert row["totp_secret_enc"].startswith("v1.") and setup["secret"] not in row["totp_secret_enc"]
    stored = {r["code_hash"] for r in sql("SELECT code_hash FROM mfa_recovery_codes WHERE user_id='u_caf'")}
    assert not stored & set(out["recoveryCodes"])
    # The challenge is spent.
    again = client.post("/api/auth/mfa/challenge/enroll/confirm",
                        json={"challengeToken": ch, "method": "totp", "code": next_step_code(setup["secret"])})
    assert again.status_code == 401


def test_required_role_can_set_up_email_codes_at_sign_in(client, sql, mfa_on):
    ch = password_step(client, "admin", ADMIN)["challengeToken"]
    assert client.post("/api/auth/mfa/challenge/enroll/email", json={"challengeToken": ch}).status_code == 200
    code = emailed_code(sql, ADMIN)
    # Stored as an HMAC, never in clear.
    assert code not in str(sql("SELECT code_hash FROM mfa_challenges WHERE user_id='u_adm'"))
    res = client.post("/api/auth/mfa/challenge/enroll/confirm", json={"challengeToken": ch, "method": "email", "code": code})
    assert res.status_code == 200 and res.get_json()["token"]


# ---------------------------------------------------------------- signing in with a second step
def test_totp_sign_in_and_replay_refused(client, sql, mira_with_totp):
    secret, _codes = mira_with_totp
    body = password_step(client)
    assert body["mfaRequired"] and not body["enrollRequired"] and body["methods"] == ["totp"]
    code = next_step_code(secret)
    res = client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": body["challengeToken"], "method": "totp", "code": code})
    assert res.status_code == 200 and client.get("/api/auth/me", headers=bearer(res.get_json()["token"])).status_code == 200
    [s] = sql("SELECT mfa_at FROM user_sessions WHERE user_id='u_cus' ORDER BY created_at DESC LIMIT 1")
    assert s["mfa_at"] is not None
    # The same code can't sign in again, even on a fresh challenge.
    again = password_step(client)
    res = client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": again["challengeToken"], "method": "totp", "code": code})
    assert res.status_code == 400


def test_wrong_codes_lock_the_challenge(client, mira_with_totp):
    ch = password_step(client)["challengeToken"]
    for _ in range(mfa.MAX_ATTEMPTS - 1):
        r = client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": ch, "method": "totp", "code": "000000"})
        assert r.status_code == 400
    r = client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": ch, "method": "totp", "code": "000000"})
    assert r.status_code == 429
    secret, _ = mira_with_totp
    r = client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": ch, "method": "totp", "code": next_step_code(secret)})
    assert r.status_code == 429 and r.get_json()["code"] == "mfa_locked"


def test_expired_email_code_is_refused(client, sql, mfa_on):
    ch = password_step(client, "admin", ADMIN)["challengeToken"]
    client.post("/api/auth/mfa/challenge/enroll/email", json={"challengeToken": ch})
    code = emailed_code(sql, ADMIN)
    sql("UPDATE mfa_challenges SET code_expires_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 MINUTE) WHERE user_id='u_adm'")
    r = client.post("/api/auth/mfa/challenge/enroll/confirm", json={"challengeToken": ch, "method": "email", "code": code})
    assert r.status_code == 400


def test_expired_challenge_is_refused(client, sql, mira_with_totp):
    ch = password_step(client)["challengeToken"]
    sql("UPDATE mfa_challenges SET expires_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 MINUTE) WHERE user_id='u_cus'")
    r = client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": ch, "method": "totp", "code": next_step_code(mira_with_totp[0])})
    assert r.status_code == 401


def test_recovery_code_works_once_and_alerts(client, sql, mira_with_totp):
    _secret, codes = mira_with_totp
    ch = password_step(client)["challengeToken"]
    r = client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": ch, "method": "recovery", "code": codes[0].upper()})
    assert r.status_code == 200
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND type='security_recovery_used'")[0]["n"] == 1
    ch = password_step(client)["challengeToken"]
    r = client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": ch, "method": "recovery", "code": codes[0]})
    assert r.status_code == 400
    status = client.get("/api/auth/mfa", headers=bearer(
        client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": ch, "method": "recovery", "code": codes[1]}).get_json()["token"]
    )).get_json()
    assert status["recoveryCodesLeft"] == 8


def test_verify_attempts_are_rate_limited_per_account(client, mira_with_totp):
    for _ in range(3):
        ch = password_step(client)["challengeToken"]
        for _ in range(4):
            client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": ch, "method": "totp", "code": "000000"})
    ch = password_step(client)["challengeToken"]
    r = client.post("/api/auth/mfa/challenge/verify", json={"challengeToken": ch, "method": "totp", "code": next_step_code(mira_with_totp[0])})
    assert r.status_code == 429 and r.get_json()["code"] == "mfa_rate_limited"


# ---------------------------------------------------------------- changing it needs the password again
def test_turning_mfa_off_needs_reauth_and_a_code(client, sql, app, mira_with_totp):
    app.config["REAUTH_ENABLED"] = True
    secret, codes = mira_with_totp
    ch = password_step(client)["challengeToken"]
    h = bearer(client.post("/api/auth/mfa/challenge/verify",
                           json={"challengeToken": ch, "method": "totp", "code": next_step_code(secret)}).get_json()["token"])
    # Signing in with MFA counts as recent; age it out.
    sql("UPDATE user_sessions SET reauth_at = NULL, mfa_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 HOUR)")
    r = client.delete("/api/auth/mfa/totp", headers=h)
    assert r.status_code == 401 and r.get_json()["code"] == "reauth_required"
    r = client.post("/api/auth/reauth", json={"password": "demo123"}, headers=h)
    assert r.status_code == 400 and r.get_json()["code"] == "mfa_code_required"
    # The app code just used can't be replayed; a recovery code works too.
    r = client.post("/api/auth/reauth", json={"password": "demo123", "code": next_step_code(secret)}, headers=h)
    assert r.status_code == 400
    r = client.post("/api/auth/reauth", json={"password": "demo123", "code": codes[0]}, headers=h)
    assert r.status_code == 200
    r = client.delete("/api/auth/mfa/totp", headers=h)
    assert r.status_code == 200 and r.get_json()["enabled"] is False
    assert sql("SELECT COUNT(*) n FROM mfa_recovery_codes WHERE user_id='u_cus'")[0]["n"] == 0
    assert sql("SELECT COUNT(*) n FROM notifications WHERE user_id='u_cus' AND type='security_mfa_changed'")[0]["n"] >= 2


def test_required_roles_cannot_turn_off_their_last_method(client, mfa_on):
    ch = password_step(client, "admin", ADMIN)["challengeToken"]
    setup = client.post("/api/auth/mfa/challenge/enroll/totp", json={"challengeToken": ch}).get_json()
    token = client.post("/api/auth/mfa/challenge/enroll/confirm",
                        json={"challengeToken": ch, "method": "totp", "code": mfa.totp_now(setup["secret"])}).get_json()["token"]
    r = client.delete("/api/auth/mfa/totp", headers=bearer(token))
    assert r.status_code == 409


def test_new_recovery_codes_replace_the_old(client, sql, mira_with_totp):
    _s, old = mira_with_totp
    ch = password_step(client)["challengeToken"]
    h = bearer(client.post("/api/auth/mfa/challenge/verify",
                           json={"challengeToken": ch, "method": "recovery", "code": old[0]}).get_json()["token"])
    new = client.post("/api/auth/mfa/recovery-codes", headers=h).get_json()["recoveryCodes"]
    assert len(new) == 10 and not set(new) & set(old)
    ch = password_step(client)["challengeToken"]
    assert client.post("/api/auth/mfa/challenge/verify",
                       json={"challengeToken": ch, "method": "recovery", "code": old[1]}).status_code == 400


# ---------------------------------------------------------------- admin reset
def test_admin_reset_clears_mfa_and_ends_sessions(client, sql, admin_headers, mira_with_totp):
    before = sql("SELECT COUNT(*) n FROM user_sessions WHERE user_id='u_cus' AND revoked_at IS NULL")[0]["n"]
    assert before >= 1
    assert client.post("/api/admin/users/u_cus/mfa/reset", headers=admin_headers).status_code == 200
    assert sql("SELECT COUNT(*) n FROM user_mfa WHERE user_id='u_cus'")[0]["n"] == 0
    assert sql("SELECT COUNT(*) n FROM user_sessions WHERE user_id='u_cus' AND revoked_at IS NULL")[0]["n"] == 0
    assert "token" in password_step(client)


def test_admin_cannot_reset_their_own_mfa(client, admin_headers):
    assert client.post("/api/admin/users/u_adm/mfa/reset", headers=admin_headers).status_code == 403


def test_only_admins_reset_mfa(client, customer_headers):
    assert client.post("/api/admin/users/u_cou/mfa/reset", headers=customer_headers).status_code == 403


# ---------------------------------------------------------------- SMS stays optional
def test_sms_is_off_by_default_and_never_the_only_way(client, mfa_on):
    body = password_step(client, "admin", ADMIN)
    assert body["smsAvailable"] is False
    h = bearer(password_step(client)["token"])
    assert client.post("/api/auth/mfa/sms/start", json={"phone": "0771234567"}, headers=h).status_code == 503


def test_sms_codes_through_the_console_driver(client, app, sql):
    app.config["SMS_PROVIDER"] = "console"
    sms.SENT.clear()
    h = bearer(password_step(client)["token"])
    start = client.post("/api/auth/mfa/sms/start", json={"phone": "0771234567"}, headers=h).get_json()
    phone, text = sms.SENT[-1]
    code = re.search(r"\b(\d{6})\b", text).group(1)
    r = client.post("/api/auth/mfa/sms/confirm", json={"setupId": start["setupId"], "code": code}, headers=h)
    assert r.status_code == 200 and r.get_json()["status"]["methods"]["sms"] is True and r.get_json()["recoveryCodes"]
    assert code not in str(sql("SELECT * FROM mfa_challenges"))


def test_status_masks_contact_details(client, mira_with_totp):
    ch = password_step(client)
    assert "@" in ch["email"] and ch["email"] != MIRA and "•" in ch["email"]


# ---------------------------------------------------------------- the TOTP maths (RFC 6238 test vector)
def test_totp_matches_rfc_6238():
    import base64

    secret = base64.b32encode(b"12345678901234567890").decode()
    assert mfa._hotp(secret, 59 // 30)[-6:] == "287082"
    assert mfa._hotp(secret, 1111111109 // 30) == "081804"
    assert mfa.totp_match(secret, "081804", None, at=1111111109) == 1111111109 // 30
    assert mfa.totp_match(secret, "081804", 1111111109 // 30, at=1111111109) is None  # replay


# ---------------------------------------------------------------- re-auth with email codes only (handover fix)
def test_reauth_with_email_codes_only_needs_a_sent_code(client, sql, app):
    h = bearer(password_step(client)["token"])
    start = client.post("/api/auth/mfa/email/start", headers=h).get_json()
    r = client.post("/api/auth/mfa/email/confirm", json={"setupId": start["setupId"], "code": emailed_code(sql, MIRA)}, headers=h)
    assert r.status_code == 200 and r.get_json()["status"]["methods"]["email"] is True
    app.config["REAUTH_ENABLED"] = True
    # Password alone is not enough: a code is emailed, and only after the password is right.
    before = sql("SELECT COUNT(*) n FROM email_outbox WHERE kind='mfa_code'")[0]["n"]
    assert client.post("/api/auth/reauth", json={"password": "wrong-one"}, headers=h).status_code == 400
    assert sql("SELECT COUNT(*) n FROM email_outbox WHERE kind='mfa_code'")[0]["n"] == before
    r = client.post("/api/auth/reauth", json={"password": "demo123"}, headers=h)
    assert r.status_code == 400 and r.get_json()["code"] == "mfa_code_required" and r.get_json()["sentTo"] == "email"
    code = emailed_code(sql, MIRA)
    assert code not in str(sql("SELECT code_hash FROM mfa_challenges WHERE purpose='reauth'"))
    wrong = "000000" if code != "000000" else "111111"
    assert client.post("/api/auth/reauth", json={"password": "demo123", "code": wrong}, headers=h).status_code == 400
    assert client.post("/api/auth/reauth", json={"password": "demo123", "code": code}, headers=h).status_code == 200
    # The code is spent.
    assert client.post("/api/auth/reauth", json={"password": "demo123", "code": code}, headers=h).status_code == 400


def test_reauth_email_code_locks_after_too_many_wrong_tries(client, sql, app):
    h = bearer(password_step(client)["token"])
    start = client.post("/api/auth/mfa/email/start", headers=h).get_json()
    client.post("/api/auth/mfa/email/confirm", json={"setupId": start["setupId"], "code": emailed_code(sql, MIRA)}, headers=h)
    client.post("/api/auth/reauth", json={"password": "demo123"}, headers=h)
    code = emailed_code(sql, MIRA)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(mfa.MAX_ATTEMPTS):
        client.post("/api/auth/reauth", json={"password": "demo123", "code": wrong}, headers=h)
    assert client.post("/api/auth/reauth", json={"password": "demo123", "code": code}, headers=h).status_code == 429
