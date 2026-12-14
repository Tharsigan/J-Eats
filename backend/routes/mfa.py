"""Two-step verification routes (Campus Shield, phase C). The rules live in mfa.py.

Sign-in (no session yet; the challenge token from POST /auth/login is the only pass)
POST /api/auth/mfa/challenge/send        {challengeToken, method: email|sms}      a code for this sign-in
POST /api/auth/mfa/challenge/verify      {challengeToken, method: totp|email|sms|recovery, code} -> {user, token}
Setting it up at sign-in (admin and cafeteria accounts without it)
POST /api/auth/mfa/challenge/enroll/totp     {challengeToken} -> {secret, otpauthUri, qrSvg}
POST /api/auth/mfa/challenge/enroll/email    {challengeToken} -> {sent: true}
POST /api/auth/mfa/challenge/enroll/confirm  {challengeToken, method: totp|email, code} -> {user, token, recoveryCodes}

Signed in (Profile > Security)
GET    /api/auth/mfa                      my status (methods, preferred, recovery codes left; masked email/phone)
POST   /api/auth/mfa/totp/start           -> {setupId, secret, otpauthUri, qrSvg}   (re-auth when replacing an app)
POST   /api/auth/mfa/totp/confirm         {setupId, code} -> {status, recoveryCodes?}
POST   /api/auth/mfa/email/start          -> {setupId}           a code to the account's email
POST   /api/auth/mfa/email/confirm        {setupId, code} -> {status, recoveryCodes?}
POST   /api/auth/mfa/sms/start            {phone?} -> {setupId}  (only when an SMS gateway is set up)
POST   /api/auth/mfa/sms/confirm          {setupId, code} -> {status, recoveryCodes?}
DELETE /api/auth/mfa/<method>             turn one method off (re-auth; not the last one where MFA is required)
POST   /api/auth/mfa/recovery-codes       a new set of ten (re-auth); the old set stops working
PUT    /api/auth/mfa/preferred            {method}
Admin
POST   /api/admin/users/<id>/mfa/reset    clear another account's MFA after checking who they are (re-auth;
                                          never your own: an admin's reset needs a second admin)
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request

import mfa
import phone as phones
import security
import sessions
from auth import current_user, require_auth, require_role
from common import error, log_event
from db import query_one, transaction
from mfa import MfaError
from sessions import require_recent_auth

bp = Blueprint("mfa", __name__)


@bp.errorhandler(MfaError)
def _mfa_error(exc: MfaError):
    res = jsonify(error=exc.message, **({"code": exc.code} if exc.code else {}))
    res.status_code = exc.status
    return res


def _body() -> dict:
    return request.get_json(silent=True) or {}


def _limit(bucket: str, user_id: str) -> None:
    wait = security.retry_after(bucket, user_id)
    if wait:
        raise MfaError(429, f"Too many attempts. Please wait {max(1, (wait + 59) // 60)} minute(s) and try again.",
                       "mfa_rate_limited")


# ======================================================================= sign-in
def after_password(user: dict):
    """Called by /auth/login once the password is right. None = no second step (sign in now);
    otherwise the challenge answer. Never a session token."""
    from campus_shield import is_relaxed, unavailable

    if not mfa.ready():
        # Production never reaches here (campus_shield.init_app). In DEBUG/TESTING, still
        # refuse to sign in a role that must use MFA when the tables are missing.
        if not is_relaxed() or mfa.required_for(user["role"]):
            return unavailable(
                "Two-step verification is unavailable. An administrator must run database migrations."
            )
        return None
    row = mfa.row_for(query_one, user["id"])
    methods = mfa.enabled_methods(row)
    required = mfa.required_for(user["role"])
    if not methods and not required:
        return None

    import mailer

    preferred = (row or {}).get("preferred") if methods else None
    if preferred not in methods:
        preferred = next((m for m in ("totp", "email", "sms") if m in methods), None)
    sent = None
    with transaction() as tx:
        ch = mfa.new_challenge(tx, user["id"], "login" if methods else "enroll")
        if preferred in ("email", "sms") and "totp" not in methods:
            try:
                _limit("mfa_send_user", user["id"])
                mfa.send_code(tx, user, ch, preferred, phone=(row or {}).get("sms_phone"))
                security.hit("mfa_send_user", user["id"])
                sent = preferred
            except MfaError:
                sent = None
        token = mfa.challenge_token(user, ch, enroll=not methods)
    mailer.wake()
    import sms

    status = mfa.status_json(query_one, user)
    return jsonify(
        mfaRequired=True,
        enrollRequired=not methods,
        challengeToken=token,
        methods=methods,
        preferred=preferred,
        codeSentTo=sent,
        recoveryAvailable=bool(methods) and status["recoveryCodesLeft"] > 0,
        smsAvailable=sms.available(),
        email=status["email"],
        smsPhone=status["smsPhone"] if "sms" in methods else None,
        user={"name": user["name"], "role": user["role"]},
    )


def _challenge_user(purpose):
    body = _body()
    claims = mfa.read_challenge_token(body.get("challengeToken"))
    user = query_one("SELECT * FROM users WHERE id = %s", (claims["sub"],))
    if not user or user["status"] != "active" or (user["role"] != "admin" and user["verification_status"] != "approved"):
        raise MfaError(401, "This sign-in step has expired. Sign in again.", "mfa_challenge_expired")
    return body, claims, user


@bp.post("/auth/mfa/challenge/send")
def challenge_send():
    import mailer

    body, claims, user = _challenge_user("login")
    method = str(body.get("method") or "")
    if method not in ("email", "sms"):
        raise MfaError(400, "Choose email or SMS.")
    _limit("mfa_send_user", user["id"])
    with transaction() as tx:
        ch = mfa.lock_challenge(tx, claims["cid"], user["id"], "login")
        row = tx.query_one("SELECT * FROM user_mfa WHERE user_id = %s", (user["id"],))
        if method not in mfa.enabled_methods(row):
            raise MfaError(400, "That method isn't set up on this account.")
        mfa.send_code(tx, user, ch, method, phone=(row or {}).get("sms_phone"))
    security.hit("mfa_send_user", user["id"])
    mailer.wake()
    return jsonify(ok=True, sentTo=method)


@bp.post("/auth/mfa/challenge/verify")
def challenge_verify():
    from routes.auth import _signed_in

    body, claims, user = _challenge_user("login")
    method = str(body.get("method") or "")
    code = str(body.get("code") or "")[:40]
    _limit("mfa_verify_user", user["id"])
    used_recovery = False
    with transaction() as tx:
        ch = mfa.lock_challenge(tx, claims["cid"], user["id"], "login")
        row = tx.query_one("SELECT * FROM user_mfa WHERE user_id = %s", (user["id"],))
        methods = mfa.enabled_methods(row)
        if method == "totp" and "totp" in methods:
            ok = mfa.check_totp(tx, user["id"], code)
        elif method in ("email", "sms") and method in methods:
            ok = mfa.check_sent_code(ch, method, code)
        elif method == "recovery" and methods:
            ok = used_recovery = mfa.use_recovery_code(tx, user["id"], code)
        else:
            raise MfaError(400, "Choose one of your verification methods.")
        if not ok:
            failure = mfa.wrong_code(tx, ch)
            # Campus Shield D-02: never put the email (or the code) in logs; use the account id.
            log_event(tx, "warn", f"Wrong verification code for user {user['id']} ({method})")
            import security_audit
            security_audit.record(tx, action="mfa.verify_failed", outcome="failure", actor_type="user",
                                  actor_id=user["id"], actor_role=user.get("role"),
                                  target_type="user", target_id=user["id"],
                                  reason_code="mfa_wrong_code", meta={"method": method})
        else:
            failure = None
            tx.execute("UPDATE mfa_challenges SET consumed_at = %s WHERE id = %s", (mfa.utcnow(), ch["id"]))
            if used_recovery:
                left = tx.query_one("SELECT COUNT(*) AS n FROM mfa_recovery_codes WHERE user_id = %s AND used_at IS NULL",
                                    (user["id"],))["n"]
                mfa.security_notice(tx, user, f"A recovery code was used to sign in ({left} left)",
                                    "security_recovery_used")
    if failure:
        security.hit("mfa_verify_user", user["id"])
        raise failure
    security.clear("mfa_verify_user", user["id"])
    return _signed_in(user, mfa=True)


# --------------------------------------------------------------- set up at sign-in (required roles)
@bp.post("/auth/mfa/challenge/enroll/totp")
def challenge_enroll_totp():
    _body_, claims, user = _challenge_user("enroll")
    secret = mfa.new_totp_secret()
    with transaction() as tx:
        mfa.lock_challenge(tx, claims["cid"], user["id"], "enroll")
        tx.execute("UPDATE mfa_challenges SET method = 'totp', pending_secret_enc = %s WHERE id = %s",
                   (mfa.encrypt(secret), claims["cid"]))
    return jsonify(_totp_setup_json(secret, user))


@bp.post("/auth/mfa/challenge/enroll/email")
def challenge_enroll_email():
    import mailer

    _body_, claims, user = _challenge_user("enroll")
    _limit("mfa_send_user", user["id"])
    with transaction() as tx:
        ch = mfa.lock_challenge(tx, claims["cid"], user["id"], "enroll")
        mfa.send_code(tx, user, ch, "email")
    security.hit("mfa_send_user", user["id"])
    mailer.wake()
    return jsonify(ok=True, sentTo="email", email=mfa.status_json(query_one, user)["email"])


@bp.post("/auth/mfa/challenge/enroll/confirm")
def challenge_enroll_confirm():
    from routes.auth import _signed_in

    body, claims, user = _challenge_user("enroll")
    method = str(body.get("method") or "")
    code = str(body.get("code") or "")[:40]
    if method not in ("totp", "email"):
        raise MfaError(400, "Set up the authenticator app or email codes.")
    _limit("mfa_verify_user", user["id"])
    with transaction() as tx:
        ch = mfa.lock_challenge(tx, claims["cid"], user["id"], "enroll")
        failure, codes = _confirm_setup(tx, user, ch, method, code)
        if not failure:
            tx.execute("UPDATE mfa_challenges SET consumed_at = %s WHERE id = %s", (mfa.utcnow(), ch["id"]))
    if failure:
        security.hit("mfa_verify_user", user["id"])
        raise failure
    res = _signed_in(user, mfa=True)
    data = res.get_json()
    return jsonify(**data, recoveryCodes=codes)


# ======================================================================= signed in
def _totp_setup_json(secret: str, user: dict) -> dict:
    uri = mfa.otpauth_uri(secret, user["email"])
    return {"secret": secret, "otpauthUri": uri, "qrSvg": mfa.qr_svg_data_uri(uri)}


def _reauth_needed():
    """For changes to an account that already has MFA: the same check as require_recent_auth."""
    probe = require_recent_auth(lambda: None)()
    return probe


def _confirm_setup(tx, user: dict, ch: dict, method: str, code: str):
    """Check the first code of a method being set up and turn it on. Returns (error or None, recovery codes or None)."""
    row = tx.query_one("SELECT * FROM user_mfa WHERE user_id = %s FOR UPDATE", (user["id"],))
    before = mfa.enabled_methods(row)
    now = mfa.utcnow()
    if method == "totp":
        if ch.get("method") != "totp" or not ch.get("pending_secret_enc"):
            return MfaError(409, "Start the authenticator set-up again."), None
        secret = mfa.decrypt(ch["pending_secret_enc"])
        step = mfa.totp_match(secret, code, None)
        if step is None:
            return mfa.wrong_code(tx, ch), None
        mfa.upsert(tx, user["id"], totp_secret_enc=mfa.encrypt(secret), totp_enabled_at=now, totp_last_step=step,
                   preferred="totp")
        what = "Authenticator app set up for two-step verification"
    elif method in ("email", "sms"):
        if not mfa.check_sent_code(ch, method, code):
            return mfa.wrong_code(tx, ch), None
        if method == "email":
            mfa.upsert(tx, user["id"], email_enabled_at=now)
            what = "Email codes turned on for two-step verification"
        else:
            phone = tx.query_one("SELECT phone FROM users WHERE id = %s", (user["id"],))["phone"]
            mfa.upsert(tx, user["id"], sms_enabled_at=now, sms_phone=(row or {}).get("sms_phone") or phone)
            what = "SMS codes turned on for two-step verification"
        if not before:
            mfa.upsert(tx, user["id"], preferred=method)
    else:
        return MfaError(400, "Unknown method."), None
    codes = mfa.store_recovery_codes(tx, user["id"]) if not before else None
    mfa.security_notice(tx, user, what)
    log_event(tx, "ok", f"{user['name']} turned on two-step verification ({method})")
    import security_audit
    security_audit.record(tx, action="mfa.enabled", outcome="success", actor_type="user",
                          actor_id=user["id"], actor_role=user.get("role"),
                          target_type="user", target_id=user["id"], meta={"method": method})
    return None, codes


@bp.get("/auth/mfa")
@require_auth
def mfa_status():
    blocked = mfa.require_ready()
    if blocked is not None:
        return blocked
    if not mfa.ready():
        return error(503, "Two-step verification needs database migration 035.")
    return jsonify(mfa.status_json(query_one, current_user()))


def _setup_challenge(tx, user: dict, setup_id: str, method: str) -> dict:
    ch = mfa.lock_challenge(tx, str(setup_id or "")[:40], user["id"], "setup")
    if ch.get("method") != method:
        raise MfaError(409, "Start the set-up again.")
    return ch


@bp.post("/auth/mfa/totp/start")
@require_auth
def totp_start():
    user = current_user()
    row = mfa.row_for(query_one, user["id"])
    if row and row.get("totp_enabled_at"):
        blocked = _reauth_needed()  # replacing the app on an account that has one
        if blocked:
            return blocked
    secret = mfa.new_totp_secret()
    with transaction() as tx:
        ch = mfa.new_challenge(tx, user["id"], "setup", method="totp", pending_secret=secret)
    return jsonify(setupId=ch["id"], **_totp_setup_json(secret, user))


@bp.post("/auth/mfa/<method>/confirm")
@require_auth
def setup_confirm(method: str):
    import mailer

    if method not in mfa.METHODS:
        return error(404, "Not found")
    user = current_user()
    body = _body()
    _limit("mfa_verify_user", user["id"])
    with transaction() as tx:
        ch = _setup_challenge(tx, user, body.get("setupId"), method)
        failure, codes = _confirm_setup(tx, user, ch, method, str(body.get("code") or "")[:40])
        if not failure:
            tx.execute("UPDATE mfa_challenges SET consumed_at = %s WHERE id = %s", (mfa.utcnow(), ch["id"]))
            row = sessions.current()
            if row:
                sessions.mark_reauth(tx, row["id"], mfa=True)
    if failure:
        security.hit("mfa_verify_user", user["id"])
        raise failure
    mailer.wake()
    fresh = query_one("SELECT * FROM users WHERE id = %s", (user["id"],))
    return jsonify(status=mfa.status_json(query_one, fresh), **({"recoveryCodes": codes} if codes else {}))


@bp.post("/auth/mfa/email/start")
@require_auth
def email_start():
    import mailer

    user = current_user()
    _limit("mfa_send_user", user["id"])
    with transaction() as tx:
        ch = mfa.new_challenge(tx, user["id"], "setup", method="email")
        mfa.send_code(tx, user, ch, "email")
    security.hit("mfa_send_user", user["id"])
    mailer.wake()
    return jsonify(setupId=ch["id"], sentTo="email")


@bp.post("/auth/mfa/sms/start")
@require_auth
def sms_start():
    import sms

    user = current_user()
    if not sms.available():
        return error(503, "SMS codes aren't available yet. Use the authenticator app or email codes.")
    row = mfa.row_for(query_one, user["id"])
    if mfa.required_for(user["role"]) and not mfa.enabled_methods(row):
        return error(400, "Set up the authenticator app or email codes first. SMS can be added after.")
    phone = phones.normalize(str(_body().get("phone") or user.get("phone") or ""))
    if not phone:
        return error(400, "Enter a Sri Lankan mobile number, like 077 123 4567.")
    _limit("mfa_send_user", user["id"])
    with transaction() as tx:
        ch = mfa.new_challenge(tx, user["id"], "setup", method="sms")
        mfa.send_code(tx, user, ch, "sms", phone=phone)
        tx.execute("UPDATE users SET phone = COALESCE(phone, %s) WHERE id = %s", (phone, user["id"]))
        mfa.upsert(tx, user["id"], sms_phone=phone)
    security.hit("mfa_send_user", user["id"])
    return jsonify(setupId=ch["id"], sentTo="sms")


@bp.delete("/auth/mfa/<method>")
@require_auth
@require_recent_auth
def turn_off(method: str):
    import mailer

    if method not in mfa.METHODS:
        return error(404, "Not found")
    user = current_user()
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM user_mfa WHERE user_id = %s FOR UPDATE", (user["id"],))
        methods = mfa.enabled_methods(row)
        if method not in methods:
            return error(404, "That method isn't on.")
        left = [m for m in methods if m != method]
        if mfa.required_for(user["role"]) and not [m for m in left if m != "sms"]:
            return error(409, "Your account must keep the authenticator app or email codes. Set up another one first.")
        cols = {f"{method}_enabled_at": None}
        if method == "totp":
            cols.update(totp_secret_enc=None, totp_last_step=None)
        if row.get("preferred") == method:
            cols["preferred"] = left[0] if left else None
        mfa.upsert(tx, user["id"], **cols)
        if not left:
            tx.execute("DELETE FROM mfa_recovery_codes WHERE user_id = %s", (user["id"],))
        label = {"totp": "Authenticator app", "email": "Email codes", "sms": "SMS codes"}[method]
        mfa.security_notice(tx, user, f"{label} turned off for two-step verification"
                            + ("" if left else ". Two-step verification is now off"))
        log_event(tx, "warn", f"{user['name']} turned off two-step verification method {method}")
        import security_audit
        security_audit.record(tx, action="mfa.disabled", outcome="success", actor_type="user",
                              actor_id=user["id"], actor_role=user.get("role"),
                              target_type="user", target_id=user["id"], meta={"method": method})
    mailer.wake()
    return jsonify(mfa.status_json(query_one, current_user()))


@bp.post("/auth/mfa/recovery-codes")
@require_auth
@require_recent_auth
def new_recovery_codes():
    import mailer

    user = current_user()
    with transaction() as tx:
        if not mfa.enabled_methods(tx.query_one("SELECT * FROM user_mfa WHERE user_id = %s", (user["id"],))):
            return error(409, "Turn on two-step verification first.")
        codes = mfa.store_recovery_codes(tx, user["id"])
        mfa.security_notice(tx, user, "New recovery codes were made; the old ones no longer work")
        import security_audit
        security_audit.record(tx, action="mfa.recovery_codes_regenerated", outcome="success",
                              actor_type="user", actor_id=user["id"], actor_role=user.get("role"),
                              target_type="user", target_id=user["id"])
    mailer.wake()
    return jsonify(recoveryCodes=codes)


@bp.put("/auth/mfa/preferred")
@require_auth
def set_preferred():
    user = current_user()
    method = str(_body().get("method") or "")
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM user_mfa WHERE user_id = %s FOR UPDATE", (user["id"],))
        if method not in mfa.enabled_methods(row):
            return error(400, "Turn that method on first.")
        mfa.upsert(tx, user["id"], preferred=method)
    return jsonify(mfa.status_json(query_one, user))


# ======================================================================= admin
@bp.post("/admin/users/<user_id>/mfa/reset")
@require_role("admin")
@require_recent_auth
def admin_reset(user_id: str):
    """Clear an account's two-step verification after checking who they are (by phone or in person).
    The person signs in with their password and sets it up again (required roles are asked to).
    An admin can't reset their own: another admin has to."""
    import mailer

    admin = current_user()
    if user_id == admin["id"]:
        return error(403, "Ask another administrator to reset your two-step verification.")
    with transaction() as tx:
        target = tx.query_one("SELECT * FROM users WHERE id = %s FOR UPDATE", (user_id,))
        if not target:
            return error(404, "User not found.")
        tx.execute("DELETE FROM user_mfa WHERE user_id = %s", (user_id,))
        tx.execute("DELETE FROM mfa_recovery_codes WHERE user_id = %s", (user_id,))
        from auth import revoke_tokens

        revoke_tokens(tx, user_id, reason="mfa_reset")
        mfa.security_notice(tx, target, f"Two-step verification was reset by J Eats support ({admin['name']})")
        log_event(tx, "warn", f"Admin {admin['name']} reset two-step verification for {target['name']} ({target['role']})")
        import security_audit
        security_audit.record(tx, action="mfa.admin_reset", outcome="success", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="user",
                              target_id=target["id"], meta={"targetRole": target["role"]})
    mailer.wake()
    return jsonify(ok=True)
