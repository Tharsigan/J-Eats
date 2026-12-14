"""Campus Shield verification: fail-closed production, MFA key, challenge cleanup, reauth paths."""
from __future__ import annotations

import base64
import logging
import re
from datetime import timedelta

import pytest

import campus_shield
import mfa
import security_jobs
import sessions
import sms
from conftest import login

MIRA = "mira.demo@example.edu"
ADMIN = "admin@jeats.lk"


def _clear_column_cache(app):
    app.extensions.pop("jeats_columns", None)


def _production_config(tmp_path, **extra):
    from config import Config
    from conftest import SERVER, TEST_DB

    class ProdLike(Config):
        TESTING = False
        DEBUG = False
        DB_HOST = SERVER["host"]
        DB_PORT = SERVER["port"]
        DB_USER = SERVER["user"]
        DB_PASSWORD = SERVER["password"]
        DB_NAME = TEST_DB
        JWT_SECRET = "prod-secret-" + "x" * 40
        MFA_ENCRYPTION_KEY = base64.urlsafe_b64encode(b"p" * 32).decode()
        UPLOAD_FOLDER = str(tmp_path / "uploads")
        LIVE_HUB_ENABLED = False
        PAYMENT_GATEWAY = "unavailable"
        EMAIL_WORKER = False
        BACKGROUND_JOBS = False

    for k, v in extra.items():
        setattr(ProdLike, k, v)
    return ProdLike


# ---------------------------------------------------------------- fail-closed startup
def test_production_refuses_to_start_without_session_tables(fresh_db, tmp_path, sql, monkeypatch):
    from app import create_app

    sql("DROP TABLE user_sessions")
    with pytest.raises(RuntimeError, match="034_device_sessions"):
        create_app(_production_config(tmp_path))


def test_production_refuses_to_start_without_mfa_tables(fresh_db, tmp_path, sql):
    from app import create_app

    sql("DROP TABLE mfa_challenges")
    sql("DROP TABLE mfa_recovery_codes")
    sql("DROP TABLE user_mfa")
    with pytest.raises(RuntimeError, match="035_mfa"):
        create_app(_production_config(tmp_path))


def test_production_refuses_to_start_without_mfa_encryption_key(fresh_db, tmp_path):
    from app import create_app

    with pytest.raises(RuntimeError, match="MFA_ENCRYPTION_KEY"):
        create_app(_production_config(tmp_path, MFA_ENCRYPTION_KEY=""))


def test_production_refuses_weak_mfa_encryption_key(fresh_db, tmp_path):
    from app import create_app

    with pytest.raises(RuntimeError, match="MFA_ENCRYPTION_KEY"):
        create_app(_production_config(tmp_path, MFA_ENCRYPTION_KEY="too-short"))


def test_testing_may_start_without_mfa_key_using_jwt_derivation(app):
    """TESTING processes may omit MFA_ENCRYPTION_KEY; they must not use that path in production."""
    app.config["MFA_ENCRYPTION_KEY"] = ""
    assert campus_shield.is_relaxed(app) is True
    mfa.validate_encryption_key(app, required=False)
    with app.app_context():
        key = mfa._key_material()
    assert len(key) == 32


def test_production_key_material_never_falls_back_to_jwt(app, monkeypatch):
    app.config["TESTING"] = False
    app.config["DEBUG"] = False
    app.config["MFA_ENCRYPTION_KEY"] = ""
    monkeypatch.setattr(campus_shield, "is_relaxed", lambda _app=None: False)
    with app.app_context():
        with pytest.raises(RuntimeError, match="never derives"):
            mfa._key_material()


# ---------------------------------------------------------------- runtime fail-closed
def test_login_returns_503_when_mfa_required_but_tables_missing(client, app, sql, monkeypatch):
    app.config["MFA_REQUIRED_ROLES"] = ("admin", "cafeteria")
    sql("DROP TABLE mfa_challenges")
    sql("DROP TABLE mfa_recovery_codes")
    sql("DROP TABLE user_mfa")
    _clear_column_cache(app)
    monkeypatch.setattr(mfa, "ready", lambda: False)
    res = login(client, "admin", ADMIN)
    assert res.status_code == 503 and res.get_json()["code"] == "security_unavailable"


def test_require_recent_auth_returns_503_when_sessions_missing_in_production(app, client, monkeypatch):
    app.config["REAUTH_ENABLED"] = True
    h = {"Authorization": f"Bearer {login(client, 'admin', ADMIN).get_json()['token']}"}
    app.config["TESTING"] = False
    app.config["DEBUG"] = False
    monkeypatch.setattr(sessions, "ready", lambda: False)
    monkeypatch.setattr(campus_shield, "is_relaxed", lambda _app=None: False)
    res = client.post("/api/admin/users/u_cou/status", json={"status": "active"}, headers=h)
    assert res.status_code == 503 and res.get_json()["code"] == "security_unavailable"


# ---------------------------------------------------------------- cleanup
def test_security_cleanup_removes_expired_and_consumed_mfa_challenges_only(app, sql):
    from common import utcnow

    now = utcnow()
    with app.app_context():
        from db import execute

        execute(
            """INSERT INTO mfa_challenges (id, user_id, purpose, created_at, expires_at, consumed_at)
               VALUES ('mfc_active', 'u_cus', 'reauth', %s, %s, NULL),
                      ('mfc_expired', 'u_cus', 'reauth', %s, %s, NULL),
                      ('mfc_spent', 'u_cus', 'reauth', %s, %s, %s)""",
            (now, now + timedelta(minutes=5),
             now - timedelta(minutes=20), now - timedelta(minutes=1),
             now - timedelta(minutes=2), now + timedelta(minutes=5), now - timedelta(minutes=1)),
        )
        security_jobs.cleanup(now)
    left = {r["id"] for r in sql("SELECT id FROM mfa_challenges WHERE id LIKE 'mfc_%'")}
    assert left == {"mfc_active"}


# ---------------------------------------------------------------- reauth: SMS-only, expiry, no code on wrong password
def emailed_code(sql, to):
    [row] = sql("SELECT body_text FROM email_outbox WHERE to_email=%s AND kind='mfa_code' ORDER BY id DESC LIMIT 1", (to,))
    return re.search(r"\b(\d{6})\b", row["body_text"]).group(1)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_reauth_sms_only_needs_a_sent_code_and_wrong_password_sends_nothing(client, app, sql):
    app.config["SMS_PROVIDER"] = "console"
    app.config["REAUTH_ENABLED"] = True
    sms.SENT.clear()
    h = bearer(login(client, "customer", MIRA, customerSubRole="student").get_json()["token"])
    start = client.post("/api/auth/mfa/sms/start", json={"phone": "0771234567"}, headers=h).get_json()
    _phone, text = sms.SENT[-1]
    enroll_code = re.search(r"\b(\d{6})\b", text).group(1)
    assert client.post("/api/auth/mfa/sms/confirm", json={"setupId": start["setupId"], "code": enroll_code},
                       headers=h).status_code == 200
    sms.SENT.clear()
    before = len(sms.SENT)
    assert client.post("/api/auth/reauth", json={"password": "wrong-one"}, headers=h).status_code == 400
    assert len(sms.SENT) == before  # wrong password never triggers delivery
    r = client.post("/api/auth/reauth", json={"password": "demo123"}, headers=h)
    assert r.status_code == 400 and r.get_json()["code"] == "mfa_code_required" and r.get_json()["sentTo"] == "sms"
    assert len(sms.SENT) == before + 1
    code = re.search(r"\b(\d{6})\b", sms.SENT[-1][1]).group(1)
    assert client.post("/api/auth/reauth", json={"password": "demo123", "code": code}, headers=h).status_code == 200
    # single-use
    assert client.post("/api/auth/reauth", json={"password": "demo123", "code": code}, headers=h).status_code == 400


def test_reauth_email_code_expires(client, sql, app):
    app.config["REAUTH_ENABLED"] = True
    h = bearer(login(client, "customer", MIRA, customerSubRole="student").get_json()["token"])
    start = client.post("/api/auth/mfa/email/start", headers=h).get_json()
    client.post("/api/auth/mfa/email/confirm", json={"setupId": start["setupId"], "code": emailed_code(sql, MIRA)},
                headers=h)
    client.post("/api/auth/reauth", json={"password": "demo123"}, headers=h)
    code = emailed_code(sql, MIRA)
    sql("UPDATE mfa_challenges SET code_expires_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 MINUTE) WHERE purpose='reauth'")
    assert client.post("/api/auth/reauth", json={"password": "demo123", "code": code}, headers=h).status_code == 400


def test_reauth_totp_and_recovery_for_sensitive_action(client, app, sql):
    import time

    app.config["REAUTH_ENABLED"] = True
    h = bearer(login(client, "customer", MIRA, customerSubRole="student").get_json()["token"])
    start = client.post("/api/auth/mfa/totp/start", headers=h).get_json()
    conf = client.post("/api/auth/mfa/totp/confirm",
                       json={"setupId": start["setupId"], "code": mfa.totp_now(start["secret"])}, headers=h)
    codes = conf.get_json()["recoveryCodes"]
    sql("UPDATE user_sessions SET reauth_at = NULL")
    assert client.delete("/api/auth/mfa/totp", headers=h).status_code == 401
    # Wrong password: no success, and no challenge spend.
    assert client.post("/api/auth/reauth", json={"password": "nope", "code": codes[0]}, headers=h).status_code == 400
    assert sql("SELECT COUNT(*) n FROM mfa_recovery_codes WHERE user_id='u_cus' AND used_at IS NULL")[0]["n"] == 10
    # Authenticator (next step so it is not a replay of enroll).
    step = mfa.totp_now(start["secret"], time.time() + 30)
    assert client.post("/api/auth/reauth", json={"password": "demo123", "code": step}, headers=h).status_code == 200
    sql("UPDATE user_sessions SET reauth_at = NULL")
    assert client.post("/api/auth/reauth", json={"password": "demo123", "code": codes[0]}, headers=h).status_code == 200
    assert sql("SELECT COUNT(*) n FROM mfa_recovery_codes WHERE user_id='u_cus' AND used_at IS NULL")[0]["n"] == 9


def test_sms_console_driver_does_not_log_verification_codes(client, app, caplog):
    app.config["SMS_PROVIDER"] = "console"
    sms.SENT.clear()
    h = bearer(login(client, "customer", MIRA, customerSubRole="student").get_json()["token"])
    with caplog.at_level(logging.WARNING):
        client.post("/api/auth/mfa/sms/start", json={"phone": "0771234567"}, headers=h)
    _phone, text = sms.SENT[-1]
    code = re.search(r"\b(\d{6})\b", text).group(1)
    joined = " ".join(r.getMessage() for r in caplog.records)
    assert code not in joined
    assert "characters" in joined
