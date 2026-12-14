"""Sign in, register and the signed-in user's profile.

POST  /api/auth/login      {role, identifier, password, customerSubRole?} -> {user, token}
POST  /api/auth/register   multipart form (see register()) -> {status: "pending"}
GET   /api/auth/me         -> the signed-in user
PATCH /api/auth/me         {name?, phone?} -> the updated user
PUT   /api/auth/me/avatar  {image: "data:image/...;base64,..."} -> the updated user (any role)
DELETE /api/auth/me/avatar -> the updated user, back to initials
GET   /api/media/avatars/<file> -> a saved profile picture (public, random file name)
POST  /api/auth/logout     -> {ok: true}   (signs this account out everywhere)

Phase 1 (accounts and email):
POST  /api/auth/verify-email          {token} -> {ok, email, alreadyVerified}
POST  /api/auth/resend-verification   {email} -> {ok}   (same answer whether or not the account exists)
POST  /api/auth/forgot-password       {email} -> {ok}   (same answer whether or not the account exists)
POST  /api/auth/reset-password        {token, password} -> {ok}
POST  /api/auth/change-password       {currentPassword, newPassword} -> {ok, user, token}
"""
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pymysql
from flask import Blueprint, current_app, jsonify, request, send_file

import email_templates
import mailer
import security
import sessions
import password_policy
import phone as phones
import uploads
from auth import (
    _bearer_token,
    burn_password_check,
    current_user,
    decode_token,
    hash_password,
    issue_token,
    require_auth,
    revoke_tokens,
    token_is_current,
    verify_password,
)
from common import notify
from email_links import send_verification
from faculties import FACULTIES
from db import query, query_one, transaction
from serializers import user_json

log = logging.getLogger(__name__)
bp = Blueprint("auth", __name__)

ROLE_LABEL = {"customer": "a customer", "courier": "a rider", "cafeteria": "a cafeteria", "admin": "an administrator"}
SUB_ROLE_LABEL = {"student": "Student", "academic": "Academic Staff", "non-academic": "Non-Academic Staff"}
REGISTER_ROLES = ("customer", "courier", "cafeteria")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_PASSWORD = 128  # longest password checked at sign-in; new ones follow password_policy.py


def _error(status: int, message: str):
    return jsonify(error=message), status


def _utcnow() -> datetime:
    """Naive UTC datetime for DATETIME columns (the seed data is stored in UTC)."""
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:24]}"


# ---------------------------------------------------------------- login
@bp.post("/auth/login")
def login():
    body = request.get_json(silent=True) or {}
    role = str(body.get("role") or "")
    identifier = str(body.get("identifier") or "").strip()
    password = str(body.get("password") or "")
    sub_role = body.get("customerSubRole") or None

    if role not in ROLE_LABEL:
        return _error(400, "Choose which kind of account you are signing in to.")
    if not identifier:
        return _error(400, "Enter your email or campus ID.")
    if not password:
        return _error(400, "Enter your password.")
    if len(password) > MAX_PASSWORD:
        return _error(401, "Incorrect email/ID or password.")

    ip = security.client_ip()
    wait = security.first_blocked(("login_identifier", identifier), ("login_ip", ip))
    if wait:
        return security.too_many(wait, f"Too many failed sign-in attempts. Please wait {max(1, (wait + 59) // 60)} "
                                       "minute(s), or reset your password.")

    candidates = query(
        "SELECT * FROM users WHERE email = %s OR id_number = %s OR campus_id = %s",
        (identifier, identifier, identifier),
    )
    # Only accounts whose password matches count, so these messages never reveal
    # whether an email is registered to someone who doesn't know the password.
    matching = [u for u in candidates if verify_password(u["password_hash"], password)]
    if not candidates:
        burn_password_check(password)
    if not matching:
        security.hit("login_identifier", identifier)
        security.hit("login_ip", ip)

    user = next(
        (
            u
            for u in matching
            if u["role"] == role and (role != "customer" or not sub_role or u["customer_sub_role"] == sub_role)
        ),
        None,
    )
    if not user:
        other = matching[0] if matching else None
        import security_audit
        # Standalone: no main transaction; never log the identifier (may be an email).
        security_audit.record_standalone(
            action="auth.login_failed", outcome="failure", actor_type="anonymous",
            reason_code="invalid_credentials", meta={"role": role})
        if other and other["role"] != role:
            return _error(401, f"This account is registered as {ROLE_LABEL[other['role']]}. Use that login instead.")
        if other and other["customer_sub_role"]:
            label = SUB_ROLE_LABEL.get(other["customer_sub_role"], other["customer_sub_role"])
            return _error(401, f"This account is registered as {label}. Switch to the {label} tab above.")
        return _error(401, "Incorrect email/ID or password.")

    if user["status"] == "suspended":
        import security_audit
        security_audit.record_standalone(
            action="auth.login_failed", outcome="denied", actor_type="user", actor_id=user["id"],
            actor_role=user["role"], reason_code="account_suspended")
        return _error(403, "This account has been suspended by an administrator. Contact J Eats support.")
    status = "approved" if user["role"] == "admin" else user["verification_status"]
    if status == "rejected":
        return _error(403, "Your verification documents were rejected. Please register again with clearer documents.")
    if status != "approved" and user["email_verified_at"] is None:
        return _error(
            403,
            "Please confirm your email address first. Open the link we emailed you when you registered, "
            "or ask for a new one from the Forgot password page.",
        )
    if status != "approved":
        return _error(
            403,
            "Your documents are still under review. You can sign in after an administrator approves your account.",
        )

    security.clear("login_identifier", identifier)
    # Two-step verification (Campus Shield phase C): a correct password alone never gives a
    # session when MFA is on, or required for the role. The answer is then a challenge.
    from routes.mfa import after_password

    challenge = after_password(user)
    if challenge is not None:
        return challenge
    return _signed_in(user)


def _signed_in(user: dict, *, mfa: bool = False):
    """Start a device session for a fully verified sign-in and answer {user, token}."""
    blocked = sessions.require_ready()
    if blocked is not None:
        return blocked
    with transaction() as tx:
        # Production always has sessions (campus_shield.init_app). DEBUG/TESTING may skip.
        sid = sessions.create(tx, user, mfa=mfa) if sessions.ready() else None
        try:
            tx.execute(
                "INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, 'info', %s, %s)",
                (new_id("log"), f"{user['name']} signed in ({user['role']})", _utcnow()),
            )
        except pymysql.MySQLError:  # logging must never block a valid sign-in
            log.exception("Could not write the sign-in log entry")
        try:
            import security_audit
            security_audit.record(tx, action="auth.login_success", outcome="success", actor_type="user",
                                  actor_id=user["id"], actor_role=user["role"], session_id=sid,
                                  meta={"mfa": bool(mfa)})
        except Exception:  # noqa: BLE001 - audit must never block a valid sign-in
            log.exception("Could not write the sign-in security audit event")
    mailer.wake()
    return jsonify(user=user_json(user), token=issue_token(user, sid))


# ---------------------------------------------------------------- profile
@bp.get("/auth/me")
@require_auth
def me():
    return jsonify(user_json(current_user()))


@bp.patch("/auth/me")
@require_auth
def update_me():
    body = request.get_json(silent=True) or {}
    user = current_user()
    name, phone = user["name"], user["phone"]
    if "name" in body:
        name = str(body.get("name") or "").strip()
        if not name:
            return _error(400, "Name cannot be empty.")
        if len(name) > 120:
            return _error(400, "Name must be 120 characters or fewer.")
    if "phone" in body:
        phone = str(body.get("phone") or "").strip() or None
        if phone and len(phone) > 20:
            return _error(400, "Phone number must be 20 characters or fewer.")
        if user["role"] == "courier":
            # Riders are called by customers and J Eats during a delivery: a real mobile number, kept.
            if not phone:
                return _error(400, "Riders need a mobile number. Enter a new one instead of removing it.")
            phone = phones.normalize(phone)
            if not phone:
                return _error(400, "Enter a Sri Lankan mobile number, like 077 123 4567.")
    with transaction() as tx:
        tx.execute("UPDATE users SET name = %s, phone = %s WHERE id = %s", (name, phone, user["id"]))
        updated = tx.query_one("SELECT * FROM users WHERE id = %s", (user["id"],))
    return jsonify(user_json(updated))


@bp.put("/auth/me/avatar")
@require_auth
def set_avatar():
    body = request.get_json(silent=True) or {}
    user = current_user()
    blocked = security.consume(
        ("upload_user", user["id"]),
        message="Too many photo uploads. Please wait a moment.",
        actor_id=user["id"], actor_role=user.get("role"), target_type="avatar",
    )
    if blocked:
        return blocked
    try:
        url = uploads.save_avatar(body.get("image"))
    except uploads.UploadError as exc:
        return _error(400, str(exc))
    with transaction() as tx:
        tx.execute("UPDATE users SET avatar_url = %s WHERE id = %s", (url, user["id"]))
        updated = tx.query_one("SELECT * FROM users WHERE id = %s", (user["id"],))
    uploads.remove_avatar(user.get("avatar_url"))
    return jsonify(user_json(updated))


@bp.delete("/auth/me/avatar")
@require_auth
def delete_avatar():
    user = current_user()
    with transaction() as tx:
        tx.execute("UPDATE users SET avatar_url = NULL WHERE id = %s", (user["id"],))
        updated = tx.query_one("SELECT * FROM users WHERE id = %s", (user["id"],))
    uploads.remove_avatar(user.get("avatar_url"))
    return jsonify(user_json(updated))


@bp.get("/media/avatars/<name>")
def avatar_photo(name: str):
    try:
        path = uploads.avatar_path(name)
    except uploads.UploadError:
        return _error(404, "Photo not found.")
    if not path.is_file():
        return _error(404, "Photo not found.")
    resp = send_file(path, mimetype=uploads.ALLOWED[name.rsplit(".", 1)[-1]][0], max_age=86400)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


def _token_owner():
    """(claims, user) for a valid, current bearer token, else (None, None). Used by sign-out,
    which must work even when the session has already ended."""
    token = _bearer_token()
    if not token:
        return None, None
    try:
        claims = decode_token(token)
    except jwt.InvalidTokenError:
        return None, None
    user = query_one("SELECT id, role, token_version FROM users WHERE id = %s", (claims["sub"],))
    if user and user["role"] == claims["role"] and token_is_current(claims, user):
        return claims, user
    return None, None


@bp.post("/auth/logout")
def logout():
    """Sign out THIS device: its session ends, so a copied token stops working at once.
    Other devices stay signed in (Profile > Security, or /auth/logout-all, signs them out).
    The page removes this browser's phone-alert subscription itself before calling this."""
    claims, user = _token_owner()
    if user:
        with transaction() as tx:
            if claims.get("sid") and sessions.ready():
                sessions.revoke(tx, user["id"], reason="signed_out", session_id=claims["sid"])
            else:  # a token from before device sessions: the old rule, every device
                revoke_tokens(tx, user["id"])
            import security_audit
            security_audit.record(tx, action="auth.logout", outcome="success", actor_type="user",
                                  actor_id=user["id"], actor_role=user["role"],
                                  session_id=claims.get("sid") if claims else None)
    return jsonify(ok=True)


@bp.post("/auth/logout-all")
@require_auth
def logout_all():
    """Sign out every device, this one included, and stop phone alerts everywhere."""
    user = current_user()
    with transaction() as tx:
        revoke_tokens(tx, user["id"], reason="signed_out_everywhere")
        import push

        if push.table_ready():
            push.delete_subscription(tx, user["id"], None)
        tx.execute("INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, 'info', %s, %s)",
                   (new_id("log"), f"{user['name']} signed out on every device", _utcnow()))
        import security_audit
        security_audit.record(tx, action="auth.logout_all", outcome="success", actor_type="user",
                              actor_id=user["id"], actor_role=user["role"])
    return jsonify(ok=True)


# ---------------------------------------------------------------- device sessions
@bp.get("/auth/sessions")
@require_auth
def list_sessions():
    """My signed-in devices: device, coarse network, first and last activity. Never a token."""
    row = sessions.current()
    return jsonify(sessions.list_json(current_user()["id"], row["id"] if row else None))


@bp.delete("/auth/sessions/<session_id>")
@require_auth
def end_session(session_id: str):
    user = current_user()
    with transaction() as tx:
        found = tx.query_one("SELECT id FROM user_sessions WHERE id = %s AND user_id = %s AND revoked_at IS NULL",
                             (str(session_id)[:40], user["id"]))
        if not found:
            return _error(404, "That session has already ended.")
        sessions.revoke(tx, user["id"], reason="signed_out_remotely", session_id=found["id"])
        import security_audit
        security_audit.record(tx, action="auth.session_revoked", outcome="success", actor_type="user",
                              actor_id=user["id"], actor_role=user["role"], target_type="session",
                              target_id=found["id"])
    return jsonify(ok=True)


@bp.post("/auth/sessions/revoke-others")
@require_auth
def end_other_sessions():
    user = current_user()
    row = sessions.current()
    with transaction() as tx:
        sessions.revoke(tx, user["id"], reason="signed_out_remotely", keep=row["id"] if row else None)
    return jsonify(sessions.list_json(user["id"], row["id"] if row else None))


@bp.post("/auth/reauth")
@require_auth
def reauthenticate():
    """Confirm it's you before a sensitive action: the password again (and, from phase C, the MFA code)."""
    body = request.get_json(silent=True) or {}
    password = str(body.get("password") or "")
    user = current_user()
    blocked = security.consume(
        ("reauth_user", user["id"]),
        message="Too many re-authentication attempts. Please wait a moment.",
        actor_id=user["id"], actor_role=user.get("role"), target_type="session",
    )
    if blocked:
        return blocked
    wait = security.retry_after("change_password_user", user["id"])
    if wait:
        return security.too_many(wait)
    if not password or len(password) > MAX_PASSWORD or not verify_password(user["password_hash"], password):
        security.hit("change_password_user", user["id"])
        return _error(400, "That password is not correct.")
    # With two-step verification on, a code is needed too: the authenticator app, a recovery code, or
    # (accounts with only email or SMS codes) a code sent now, once the password is right.
    import mfa

    with_code = False
    if mfa.ready():
        row_mfa = mfa.row_for(query_one, user["id"])
        methods = mfa.enabled_methods(row_mfa)
        if methods:
            sent_method = next((m for m in ((row_mfa or {}).get("preferred"), "email", "sms")
                                if m in methods and m in ("email", "sms")), None)
            code = str(body.get("code") or "")[:40]
            if not code:
                if "totp" in methods or not sent_method:
                    return jsonify(error="Enter the code from your authenticator app.", code="mfa_code_required"), 400
                wait = security.retry_after("mfa_send_user", user["id"])
                if wait:
                    return security.too_many(wait)
                with transaction() as tx:
                    ch = mfa.new_challenge(tx, user["id"], "reauth")
                    mfa.send_code(tx, user, ch, sent_method, phone=(row_mfa or {}).get("sms_phone"))
                security.hit("mfa_send_user", user["id"])
                mailer.wake()
                where = "email" if sent_method == "email" else "phone"
                return jsonify(error=f"We sent a code to your {where}. Enter it to continue.",
                               code="mfa_code_required", sentTo=sent_method), 400
            wait = security.retry_after("mfa_verify_user", user["id"])
            if wait:
                return security.too_many(wait)
            failure = None
            with transaction() as tx:
                ok = ("totp" in methods and mfa.check_totp(tx, user["id"], code)) or mfa.use_recovery_code(tx, user["id"], code)
                if not ok and sent_method:
                    latest = tx.query_one(
                        """SELECT id FROM mfa_challenges WHERE user_id = %s AND purpose = 'reauth' AND consumed_at IS NULL
                           ORDER BY created_at DESC, id DESC LIMIT 1""", (user["id"],))
                    if latest:
                        try:
                            ch = mfa.lock_challenge(tx, latest["id"], user["id"], "reauth")
                        except mfa.MfaError as exc:
                            failure = exc
                        else:
                            ok = mfa.check_sent_code(ch, ch.get("method") or "", code)
                            if ok:
                                tx.execute("UPDATE mfa_challenges SET consumed_at = %s WHERE id = %s", (mfa.utcnow(), ch["id"]))
                            else:
                                failure = mfa.wrong_code(tx, ch)
            if not ok:
                security.hit("mfa_verify_user", user["id"])
                message = failure.message if failure else "That code isn't right."
                return jsonify(error=message, code="mfa_code_required"), 400 if not failure or failure.status == 400 else failure.status
            with_code = True
    row = sessions.current()
    if row:
        with transaction() as tx:
            sessions.mark_reauth(tx, row["id"], mfa=with_code)
    security.clear("change_password_user", user["id"])
    return jsonify(ok=True, validMinutes=int(current_app.config["REAUTH_MINUTES"]))


# ---------------------------------------------------------------- email links
def _link(path: str, token: str) -> str:
    return f"{current_app.config['FRONTEND_URL']}{path}?token={token}"


def _notify_admins_of_application(tx, user_id: str, now: datetime) -> None:
    """The 'New ... application' notice admins get once an applicant's email is confirmed."""
    row = tx.query_one(
        """SELECT u.name, u.email, a.role, a.id AS app_id,
                  (SELECT COUNT(*) FROM verification_documents d WHERE d.application_id = a.id) AS docs
           FROM verification_applications a JOIN users u ON u.id = a.user_id
           WHERE a.user_id = %s AND a.verification_status = 'pending'
           ORDER BY a.submitted_at DESC, a.id DESC LIMIT 1""",
        (user_id,),
    )
    if not row:
        return
    label = "rider" if row["role"] == "courier" else row["role"]
    notify(tx, role="admin", type="application_new", title=f"New {label} application",
           body=f"{row['name']} · {row['email']} submitted {row['docs']} document(s).", href="/admin/approvals")


def _mark_email_verified(tx, user: dict, now: datetime) -> None:
    tx.execute("UPDATE users SET email_verified_at = %s WHERE id = %s AND email_verified_at IS NULL", (now, user["id"]))
    tx.execute("UPDATE email_verifications SET used_at = %s WHERE user_id = %s AND used_at IS NULL", (now, user["id"]))
    if user["verification_status"] == "pending" and user["role"] != "admin":
        _notify_admins_of_application(tx, user["id"], now)
    tx.execute(
        "INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, 'info', %s, %s)",
        (new_id("log"), f"Email confirmed: {user['email']}", now),
    )


def _email_from_body() -> str:
    return str((request.get_json(silent=True) or {}).get("email") or "").strip().lower()[:190]


def _token_from_body() -> str:
    return str((request.get_json(silent=True) or {}).get("token") or "").strip()


def _email_request_limit(purpose: str, email: str):
    """Shared limit for 'send me an email' routes: per address and per IP. None when allowed."""
    ip = security.client_ip()
    checks = (("email_address", f"{purpose}:{email}"), ("email_ip", ip))
    wait = security.first_blocked(*checks)
    if wait:
        return security.too_many(wait, "Too many emails requested. Please wait a while before asking again.")
    for bucket, key in checks:
        security.hit(bucket, key)
    return None


def _bad_link(message: str):
    security.hit("token_ip", security.client_ip())
    return _error(400, message)


@bp.post("/auth/verify-email")
def verify_email():
    raw = _token_from_body()
    wait = security.retry_after("token_ip", security.client_ip())
    if wait:
        return security.too_many(wait)
    invalid = "This confirmation link is not valid or has expired. Ask for a new one below."
    if not security.valid_token_shape(raw):
        return _bad_link(invalid)
    now = _utcnow()
    with transaction() as tx:
        row = tx.query_one(
            "SELECT * FROM email_verifications WHERE token_hash = %s FOR UPDATE", (security.hash_token(raw),)
        )
        user = row and tx.query_one("SELECT * FROM users WHERE id = %s FOR UPDATE", (row["user_id"],))
        if not row or not user or row["email"].lower() != user["email"].lower():
            return _bad_link(invalid)
        if row["used_at"] is not None or user["email_verified_at"] is not None:
            # Clicked twice (or a mail app opened it first): already done, nothing to change.
            if user["email_verified_at"] is not None:
                return jsonify(ok=True, email=user["email"], alreadyVerified=True)
            return _bad_link(invalid)
        if row["expires_at"] <= now:
            return _bad_link("This confirmation link has expired. Ask for a new one below.")
        _mark_email_verified(tx, user, now)
    return jsonify(ok=True, email=user["email"], alreadyVerified=False)


@bp.post("/auth/resend-verification")
def resend_verification():
    email = _email_from_body()
    if not EMAIL_RE.match(email):
        return _error(400, "Enter the email address you registered with.")
    limited = _email_request_limit("verify", email)
    if limited:
        return limited
    now = _utcnow()
    with transaction() as tx:
        user = tx.query_one(
            """SELECT * FROM users WHERE LOWER(email) = %s AND email_verified_at IS NULL
                      AND verification_status = 'pending' AND status = 'active' FOR UPDATE""",
            (email,),
        )
        if user:
            send_verification(tx, user["id"], user["name"], user["email"], now)
    mailer.wake()
    # Same answer either way, so this can't be used to find out who has an account.
    return jsonify(ok=True)


@bp.post("/auth/forgot-password")
def forgot_password():
    """Email a one-time reset link. Answers the same whether or not the account exists."""
    email = _email_from_body()
    if not EMAIL_RE.match(email):
        return _error(400, "Enter the email address you registered with.")
    limited = _email_request_limit("reset", email)
    if limited:
        return limited
    now = _utcnow()
    minutes = current_app.config["PASSWORD_RESET_MINUTES"]
    with transaction() as tx:
        user = tx.query_one("SELECT * FROM users WHERE LOWER(email) = %s AND status = 'active' FOR UPDATE", (email,))
        if user:
            tx.execute(
                "UPDATE password_resets SET expires_at = %s WHERE user_id = %s AND used_at IS NULL AND expires_at > %s",
                (now, user["id"], now),
            )
            raw, token_hash = security.new_token()
            tx.execute(
                "INSERT INTO password_resets (user_id, token_hash, expires_at, created_at) VALUES (%s, %s, %s, %s)",
                (user["id"], token_hash, now + timedelta(minutes=minutes), now),
            )
            subject, text, html = email_templates.password_reset(user["name"], _link("/reset-password", raw), minutes)
            mailer.queue_email(tx, to=user["email"], to_name=user["name"], subject=subject, text=text, html=html,
                               kind="password_reset", user_id=user["id"], sensitive=True)
            tx.execute(
                "INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, 'info', %s, %s)",
                (new_id("log"), f"Password reset requested for {user['email']}", now),
            )
    mailer.wake()
    return jsonify(ok=True)


def _password_problem(password: str, user: dict | None = None) -> str | None:
    return password_policy.problem(password, email=(user or {}).get("email"), name=(user or {}).get("name"))


def _queue_password_changed(tx, user: dict) -> None:
    subject, text, html = email_templates.password_changed(
        user["name"], f"{current_app.config['FRONTEND_URL']}/forgot-password"
    )
    mailer.queue_email(tx, to=user["email"], to_name=user["name"], subject=subject, text=text, html=html,
                       kind="password_changed", user_id=user["id"])


@bp.post("/auth/reset-password")
def reset_password():
    body = request.get_json(silent=True) or {}
    raw = str(body.get("token") or "").strip()
    password = str(body.get("password") or "")
    wait = security.retry_after("token_ip", security.client_ip())
    if wait:
        return security.too_many(wait)
    invalid = "This reset link is not valid, was already used or has expired. Ask for a new one."
    if not security.valid_token_shape(raw):
        return _bad_link(invalid)
    problem = _password_problem(password)
    if problem:
        return _error(400, problem)
    now = _utcnow()
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM password_resets WHERE token_hash = %s FOR UPDATE", (security.hash_token(raw),))
        if not row or row["used_at"] is not None or row["expires_at"] <= now:
            return _bad_link(invalid)
        user = tx.query_one("SELECT * FROM users WHERE id = %s FOR UPDATE", (row["user_id"],))
        if not user or user["status"] != "active":
            return _bad_link(invalid)
        problem = _password_problem(password, user)
        if problem:
            return _error(400, problem)
        tx.execute("UPDATE users SET password_hash = %s WHERE id = %s", (hash_password(password), user["id"]))
        revoke_tokens(tx, user["id"], reason="password_reset")  # signed out everywhere
        tx.execute("UPDATE password_resets SET used_at = %s WHERE user_id = %s AND used_at IS NULL", (now, user["id"]))
        if user["email_verified_at"] is None:
            _mark_email_verified(tx, user, now)  # they just proved they read this inbox
        _queue_password_changed(tx, user)
        tx.execute(
            "INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, 'info', %s, %s)",
            (new_id("log"), f"Password reset completed for {user['email']}", now),
        )
    security.clear("login_identifier", user["email"])
    mailer.wake()
    return jsonify(ok=True)


@bp.post("/auth/change-password")
@require_auth
def change_password():
    body = request.get_json(silent=True) or {}
    current = str(body.get("currentPassword") or "")
    new = str(body.get("newPassword") or "")
    user = current_user()
    wait = security.retry_after("change_password_user", user["id"])
    if wait:
        return security.too_many(wait)
    if not current or len(current) > MAX_PASSWORD or not verify_password(user["password_hash"], current):
        security.hit("change_password_user", user["id"])
        return _error(400, "Your current password is not correct.")
    problem = _password_problem(new, user)
    if problem:
        return _error(400, problem)
    if new == current:
        return _error(400, "Choose a password that is different from your current one.")
    now = _utcnow()
    with transaction() as tx:
        tx.execute("UPDATE users SET password_hash = %s WHERE id = %s", (hash_password(new), user["id"]))
        revoke_tokens(tx, user["id"], reason="password_changed")  # other devices are signed out ...
        updated = tx.query_one("SELECT * FROM users WHERE id = %s", (user["id"],))
        # ... and this device continues in a new session (the old one was ended with the rest).
        old_session = sessions.current()
        sid = sessions.create(tx, updated, mfa=bool(old_session and old_session.get("mfa_at"))) if sessions.ready() else None
        _queue_password_changed(tx, updated)
        tx.execute(
            "INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, 'info', %s, %s)",
            (new_id("log"), f"{user['name']} changed their password", now),
        )
    security.clear("change_password_user", user["id"])
    mailer.wake()
    # ... and this one gets a fresh token so it stays signed in.
    return jsonify(ok=True, user=user_json(updated), token=issue_token(updated, sid))


# ---------------------------------------------------------------- register
# Which documents each role must upload (matches the three registration forms).
REQUIRED_DOCS = {"customer": 1, "courier": 2, "cafeteria": 2}
# Students prove enrolment with their university student ID card only (record books are not
# accepted). The server sets this label, so a client cannot file the upload as anything else.
STUDENT_DOC_KIND = "University Student ID Card"


@bp.post("/auth/register")
def register():
    """Create a pending account + verification application from the registration forms.

    Form fields: role, name, email, password, idNumber (customer & rider), phone (required for riders:
    a Sri Lankan mobile, stored as +94...),
    customerSubRole (customer), faculty (customer students only, a code from faculties.py),
    extra, verificationDoc + verificationDocKind,
    verificationDoc2 + verificationDocKind2.
    """
    form = request.form
    role = form.get("role", "")
    name = form.get("name", "").strip()
    email = form.get("email", "").strip()
    password = form.get("password", "")
    id_number = (form.get("idNumber") or form.get("campusId") or "").strip() or None
    sub_role = form.get("customerSubRole") or None
    extra = form.get("extra", "").strip() or None
    faculty = (form.get("faculty") or "").strip() or None
    phone_raw = (form.get("phone") or "").strip()
    phone = phones.normalize(phone_raw) if phone_raw else None

    if role not in REGISTER_ROLES:
        return _error(400, "Choose customer, rider or cafeteria.")
    if not name or len(name) > 120:
        return _error(400, "Enter a name of up to 120 characters.")
    if not EMAIL_RE.match(email) or len(email) > 160:
        return _error(400, "Enter a valid email address.")
    problem = password_policy.problem(password, email=email, name=name)
    if problem:
        return _error(400, problem)
    if role in ("customer", "courier") and not id_number:
        return _error(400, "Enter your ID number.")
    if role == "courier" and not phone:
        return _error(400, "Enter your mobile number (a Sri Lankan mobile, like 077 123 4567). Customers and "
                           "J Eats use it to reach you during a delivery.")
    if phone_raw and not phone and role != "courier":
        phone = phone_raw[:20]
    if id_number and len(id_number) > 40:
        return _error(400, "ID number must be 40 characters or fewer.")
    if role == "customer":
        if sub_role not in SUB_ROLE_LABEL:
            return _error(400, "Choose Student, Academic Staff or Non-Academic Staff.")
    else:
        sub_role = None
    if sub_role == "student":
        if not faculty:
            return _error(400, "Choose your faculty.")
        if faculty not in FACULTIES:
            return _error(400, "Choose a faculty from the list.")
    else:
        faculty = None  # only Customer -> Student accounts have a faculty
    if extra and len(extra) > 500:
        return _error(400, "Extra details must be 500 characters or fewer.")
    ip = security.client_ip()
    wait = security.retry_after("register_ip", ip)
    if wait:
        return security.too_many(wait, "Too many new accounts from this network. Please try again later.")

    # Check uploads before touching the database or the disk.
    try:
        docs = []
        for file_key, kind_key in (("verificationDoc", "verificationDocKind"), ("verificationDoc2", "verificationDocKind2")):
            doc = uploads.read_upload(request.files.get(file_key), form.get(kind_key, ""))
            if doc:
                docs.append(doc)
    except uploads.UploadError as exc:
        return _error(400, str(exc))
    if len(docs) < REQUIRED_DOCS[role]:
        return _error(400, "Attach every required verification document.")
    if sub_role == "student":
        claimed = (form.get("verificationDocKind") or "").lower()
        if "record book" in claimed:
            return _error(400, "Upload your university student ID card. Record books are not accepted.")
        for doc in docs:
            doc.kind = STUDENT_DOC_KIND

    saved_paths: list[str] = []
    try:
        for doc in docs:
            saved_paths.append(uploads.save(doc))

        now = _utcnow()
        app_id = new_id("app")
        with transaction() as tx:
            # Lock any account using this email / ID so two sign-ups can't race.
            taken = tx.query(
                "SELECT id, verification_status FROM users WHERE email = %s OR (%s IS NOT NULL AND id_number = %s) FOR UPDATE",
                (email, id_number, id_number),
            )
            if any(t["verification_status"] != "rejected" for t in taken) or len(taken) > 1:
                raise _Conflict()
            password_hash = hash_password(password)
            if taken:
                # A rejected applicant re-applies: reuse their row instead of deleting it.
                user_id = taken[0]["id"]
                # Whoever registers again must prove the inbox again, even with the same address:
                # otherwise anyone could re-apply under a rejected applicant's confirmed email (Campus Shield C4).
                tx.execute("UPDATE users SET email_verified_at = NULL WHERE id = %s", (user_id,))
                tx.execute(
                    """UPDATE users SET name = %s, email = %s, password_hash = %s, role = %s,
                              customer_sub_role = %s, faculty = %s, campus_id = %s, id_number = %s,
                              phone = COALESCE(%s, phone), verification_status = 'pending'
                       WHERE id = %s""",
                    (name, email, password_hash, role, sub_role, faculty, id_number, id_number, phone, user_id),
                )
            else:
                user_id = new_id("u")
                tx.execute(
                    """INSERT INTO users (id, name, email, password_hash, role, customer_sub_role, faculty, campus_id,
                                          id_number, phone, verification_status, status, created_at)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', 'active', %s)""",
                    (user_id, name, email, password_hash, role, sub_role, faculty, id_number, id_number, phone, now),
                )
            tx.execute(
                """INSERT INTO verification_applications (id, user_id, role, extra, verification_status, submitted_at)
                   VALUES (%s, %s, %s, %s, 'pending', %s)""",
                (app_id, user_id, role, extra, now),
            )
            tx.executemany(
                "INSERT INTO verification_documents (application_id, name, kind, file_url) VALUES (%s, %s, %s, %s)",
                [(app_id, d.display_name, d.kind, path) for d, path in zip(docs, saved_paths)],
            )
            label = "rider" if role == "courier" else role
            # Admins see the application once the email is confirmed.
            send_verification(tx, user_id, name, email, now)
            tx.execute(
                "INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, 'info', %s, %s)",
                (new_id("log"), f"{label.capitalize()} application submitted: {name}", now),
            )
    except _Conflict:
        uploads.remove(saved_paths)
        security.hit("register_ip", ip)
        return _error(409, "An account with this email or ID already exists. Try logging in instead.")
    except pymysql.err.IntegrityError:
        uploads.remove(saved_paths)
        return _error(409, "An account with this email or ID already exists. Try logging in instead.")
    except Exception:
        uploads.remove(saved_paths)
        raise

    security.hit("register_ip", ip)
    mailer.wake()
    return jsonify(status="pending"), 201


class _Conflict(Exception):
    pass
