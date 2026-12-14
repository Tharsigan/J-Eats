"""Two-step verification (MFA), Campus Shield phase C. Tables: migration 035.

Methods
    totp   an authenticator app (Google Authenticator, Microsoft Authenticator or any
           RFC 6238 app): 6 digits, 30-second steps, SHA-1, one step of clock drift.
           A step is accepted once only (user_mfa.totp_last_step).
    email  a 6-digit code emailed for this sign-in.
    sms    a 6-digit code texted to a verified Sri Lankan mobile (sms.py; off until an
           SMS gateway is configured). Never the only way back in: recovery codes and
           email stay available.
    recovery  ten one-time codes shown once when MFA is first turned on.

Rules
    * Codes come from `secrets`. Emailed and texted codes, and recovery codes, are stored as
      HMAC-SHA256 under a server key, never in clear. The authenticator secret is encrypted
      with AES-GCM under MFA_ENCRYPTION_KEY (required in production). DEBUG/TESTING may
      derive a key from JWT_SECRET when MFA_ENCRYPTION_KEY is unset — never in production.
    * Emailed and texted codes last OTP_MINUTES, a challenge allows MAX_ATTEMPTS wrong codes
      and MAX_SENDS sends, and per-account limits (security.py buckets) apply on top.
    * Admin and cafeteria accounts must use MFA (MFA_REQUIRED_ROLES); customers and riders
      may. Without it set up, those accounts are asked to set it up before they get a session.
    * After the password, the login answers with a short-lived *challenge token* (its own
      audience, no role), never a session token; only a correct second step creates a session.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import jwt
from flask import current_app

METHODS = ("totp", "email", "sms")
TOTP_DIGITS = 6
TOTP_PERIOD = 30
TOTP_DRIFT_STEPS = 1
OTP_MINUTES = 10
CHALLENGE_MINUTES = 10
MAX_ATTEMPTS = 5
MAX_SENDS = 3
RECOVERY_CODES = 10
CHALLENGE_AUDIENCE = "jeats:mfa"
ISSUER = "J Eats"
_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i


class MfaError(Exception):
    def __init__(self, status: int, message: str, code: str | None = None):
        super().__init__(message)
        self.status, self.message, self.code = status, message, code


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def ready() -> bool:
    from common import has_column

    return has_column("user_mfa", "totp_secret_enc")


def require_ready():
    """None when MFA tables are available; otherwise a 503 in production."""
    if ready():
        return None
    from campus_shield import is_relaxed, unavailable

    if is_relaxed():
        return None
    return unavailable("Two-step verification is unavailable. An administrator must run database migrations.")


_KEY_HELP = (
    "MFA_ENCRYPTION_KEY must be 32 random bytes, base64url-encoded. Generate one with: "
    'python -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"'
)


def parse_encryption_key(raw: str) -> bytes | None:
    """Decode MFA_ENCRYPTION_KEY; None if empty; raise RuntimeError if present but invalid."""
    value = (raw or "").strip()
    if not value:
        return None
    try:
        key = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (ValueError, TypeError) as exc:
        raise RuntimeError(_KEY_HELP) from exc
    if len(key) != 32:
        raise RuntimeError(_KEY_HELP)
    return key


def validate_encryption_key(app, *, required: bool) -> None:
    """Require a strong independent MFA_ENCRYPTION_KEY when `required` (production)."""
    raw = (app.config.get("MFA_ENCRYPTION_KEY") or "").strip()
    key = parse_encryption_key(raw)
    if key is not None:
        app.config["MFA_ENCRYPTION_KEY"] = raw  # keep the canonical trimmed form
        return
    if required:
        raise RuntimeError(
            "MFA_ENCRYPTION_KEY is required in production and must not be derived from JWT_SECRET. "
            + _KEY_HELP
        )


# ---------------------------------------------------------------- keys and encryption
def _key_material() -> bytes:
    raw = (current_app.config.get("MFA_ENCRYPTION_KEY") or "").strip()
    key = parse_encryption_key(raw)
    if key is not None:
        return key
    from campus_shield import is_relaxed

    if not is_relaxed():
        raise RuntimeError(
            "MFA_ENCRYPTION_KEY is missing. Production never derives the MFA key from JWT_SECRET. "
            + _KEY_HELP
        )
    # DEBUG/TESTING only: derived from JWT_SECRET so local runs work without an extra secret.
    secret = current_app.config.get("JWT_SECRET") or ""
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET is too short to derive a development MFA key.")
    return hashlib.sha256(b"jeats-mfa-key-v1|" + secret.encode()).digest()


def _subkey(label: bytes) -> bytes:
    return hmac.new(_key_material(), label, hashlib.sha256).digest()


def encrypt(plain: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(12)
    sealed = AESGCM(_subkey(b"encrypt")).encrypt(nonce, plain.encode(), b"jeats-totp")
    return "v1." + base64.urlsafe_b64encode(nonce + sealed).decode().rstrip("=")


def decrypt(token: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not token or not token.startswith("v1."):
        raise ValueError("unknown secret format")
    data = base64.urlsafe_b64decode(token[3:] + "=" * (-len(token[3:]) % 4))
    return AESGCM(_subkey(b"encrypt")).decrypt(data[:12], data[12:], b"jeats-totp").decode()


def code_hash(purpose: str, value: str) -> str:
    """Keyed hash for emailed/texted codes and recovery codes (never stored in clear)."""
    return hmac.new(_subkey(b"codes"), f"{purpose}|{value}".encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- TOTP (RFC 6238)
def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _hotp(secret_b32: str, counter: int) -> str:
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{number % 10 ** TOTP_DIGITS:0{TOTP_DIGITS}d}"


def totp_now(secret_b32: str, at: float | None = None) -> str:
    return _hotp(secret_b32, int((time.time() if at is None else at) // TOTP_PERIOD))


def totp_match(secret_b32: str, code: str, last_step: int | None, at: float | None = None) -> int | None:
    """The step the code belongs to (within one step of drift), or None. Steps at or before
    `last_step` are refused, so each code works once."""
    code = clean_code(code)
    if len(code) != TOTP_DIGITS or not code.isdigit():
        return None
    now_step = int((time.time() if at is None else at) // TOTP_PERIOD)
    for step in range(now_step - TOTP_DRIFT_STEPS, now_step + TOTP_DRIFT_STEPS + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(_hotp(secret_b32, step), code):
            return step
    return None


def otpauth_uri(secret_b32: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}")
    return (f"otpauth://totp/{label}?secret={secret_b32}&issuer={quote(ISSUER)}"
            f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_PERIOD}")


def qr_svg_data_uri(text: str) -> str:
    import segno

    return segno.make(text, error="m").svg_data_uri(scale=5, border=2, dark="#0f1d3a")


# ---------------------------------------------------------------- codes
def clean_code(code) -> str:
    return "".join(str(code or "").split()).replace("-", "").lower()


def new_otp() -> str:
    return f"{secrets.randbelow(10 ** 6):06d}"


def new_recovery_codes() -> list[str]:
    def one() -> str:
        s = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
        return f"{s[:5]}-{s[5:]}"

    return [one() for _ in range(RECOVERY_CODES)]


# ---------------------------------------------------------------- account state
def row_for(q, user_id: str) -> dict | None:
    return q("SELECT * FROM user_mfa WHERE user_id = %s", (user_id,))


def enabled_methods(row: dict | None) -> list[str]:
    if not row:
        return []
    return [m for m in METHODS if row.get(f"{m}_enabled_at")]


def required_for(role: str) -> bool:
    return role in current_app.config.get("MFA_REQUIRED_ROLES", ("admin", "cafeteria"))


def recovery_left(q, user_id: str) -> int:
    row = q("SELECT COUNT(*) AS n FROM mfa_recovery_codes WHERE user_id = %s AND used_at IS NULL", (user_id,))
    return int(row["n"]) if row else 0


def status_json(q, user: dict) -> dict:
    import sms

    row = row_for(q, user["id"])
    methods = enabled_methods(row)
    phone = (row or {}).get("sms_phone") or user.get("phone")
    return {
        "enabled": bool(methods),
        "required": required_for(user["role"]),
        "methods": {m: m in methods for m in METHODS},
        "preferred": (row or {}).get("preferred") if methods else None,
        "recoveryCodesLeft": recovery_left(q, user["id"]) if methods else 0,
        "smsAvailable": sms.available(),
        "smsPhone": _mask_phone(phone) if phone else None,
        "email": _mask_email(user["email"]),
    }


def _mask_phone(p: str) -> str:
    digits = "".join(c for c in p if c.isdigit())
    return f"•••• {digits[-3:]}" if len(digits) >= 3 else "••••"


def _mask_email(e: str) -> str:
    local, _, domain = (e or "").partition("@")
    return f"{local[:2]}{'•' * max(1, len(local) - 2)}@{domain}" if domain else e


def upsert(tx, user_id: str, **cols) -> None:
    now = utcnow()
    tx.execute("INSERT IGNORE INTO user_mfa (user_id, updated_at) VALUES (%s, %s)", (user_id, now))
    if cols:
        sets = ", ".join(f"{c} = %s" for c in cols)
        tx.execute(f"UPDATE user_mfa SET {sets}, updated_at = %s WHERE user_id = %s", (*cols.values(), now, user_id))


def store_recovery_codes(tx, user_id: str) -> list[str]:
    codes = new_recovery_codes()
    now = utcnow()
    tx.execute("DELETE FROM mfa_recovery_codes WHERE user_id = %s", (user_id,))
    tx.executemany("INSERT INTO mfa_recovery_codes (user_id, code_hash, created_at) VALUES (%s, %s, %s)",
                   [(user_id, code_hash("recovery", clean_code(c)), now) for c in codes])
    return codes


def use_recovery_code(tx, user_id: str, code: str) -> bool:
    h = code_hash("recovery", clean_code(code))
    row = tx.query_one("SELECT id FROM mfa_recovery_codes WHERE user_id = %s AND code_hash = %s AND used_at IS NULL FOR UPDATE",
                       (user_id, h))
    if not row:
        return False
    tx.execute("UPDATE mfa_recovery_codes SET used_at = %s WHERE id = %s", (utcnow(), row["id"]))
    return True


def check_totp(tx, user_id: str, code: str) -> bool:
    """Check an authenticator code against the enrolled secret; record its step (no replay)."""
    row = tx.query_one("SELECT * FROM user_mfa WHERE user_id = %s FOR UPDATE", (user_id,))
    if not row or not row.get("totp_enabled_at") or not row.get("totp_secret_enc"):
        return False
    step = totp_match(decrypt(row["totp_secret_enc"]), code, row.get("totp_last_step"))
    if step is None:
        return False
    tx.execute("UPDATE user_mfa SET totp_last_step = %s WHERE user_id = %s", (step, user_id))
    return True


# ---------------------------------------------------------------- challenges
def new_challenge(tx, user_id: str, purpose: str, *, method: str | None = None, pending_secret: str | None = None) -> dict:
    now = utcnow()
    cid = f"mfc_{uuid.uuid4().hex}"
    tx.execute("""INSERT INTO mfa_challenges (id, user_id, purpose, method, pending_secret_enc, created_at, expires_at)
                  VALUES (%s, %s, %s, %s, %s, %s, %s)""",
               (cid, user_id, purpose, method, encrypt(pending_secret) if pending_secret else None, now,
                now + timedelta(minutes=CHALLENGE_MINUTES)))
    return tx.query_one("SELECT * FROM mfa_challenges WHERE id = %s", (cid,))


def challenge_token(user: dict, challenge: dict, *, enroll: bool) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": user["id"], "cid": challenge["id"], "aud": CHALLENGE_AUDIENCE, "typ": "mfa",
                       "enroll": bool(enroll), "iat": now, "exp": now + timedelta(minutes=CHALLENGE_MINUTES)},
                      current_app.config["JWT_SECRET"], algorithm="HS256")


def read_challenge_token(raw: str) -> dict:
    try:
        claims = jwt.decode(str(raw or ""), current_app.config["JWT_SECRET"], algorithms=["HS256"],
                            audience=CHALLENGE_AUDIENCE, options={"require": ["sub", "cid", "exp", "aud", "typ"]},
                            leeway=5)
    except jwt.InvalidTokenError:
        raise MfaError(401, "This sign-in step has expired. Sign in again.", "mfa_challenge_expired")
    if claims.get("typ") != "mfa":
        raise MfaError(401, "This sign-in step has expired. Sign in again.", "mfa_challenge_expired")
    return claims


def lock_challenge(tx, cid: str, user_id: str, purpose: str | tuple[str, ...]) -> dict:
    purposes = (purpose,) if isinstance(purpose, str) else purpose
    row = tx.query_one("SELECT * FROM mfa_challenges WHERE id = %s AND user_id = %s FOR UPDATE", (cid, user_id))
    if not row or row["purpose"] not in purposes or row["consumed_at"] is not None or row["expires_at"] <= utcnow():
        raise MfaError(401, "This sign-in step has expired. Sign in again.", "mfa_challenge_expired")
    if row["attempts"] >= MAX_ATTEMPTS:
        raise MfaError(429, "Too many wrong codes. Sign in again to get a new code.", "mfa_locked")
    return row


def wrong_code(tx, challenge: dict) -> MfaError:
    """Count a wrong code on the challenge and say how many tries are left."""
    tx.execute("UPDATE mfa_challenges SET attempts = attempts + 1 WHERE id = %s", (challenge["id"],))
    left = MAX_ATTEMPTS - challenge["attempts"] - 1
    if left <= 0:
        return MfaError(429, "Too many wrong codes. Sign in again to get a new code.", "mfa_locked")
    return MfaError(400, f"That code isn't right. {left} {'try' if left == 1 else 'tries'} left.", "mfa_code_wrong")


def send_code(tx, user: dict, challenge: dict, method: str, phone: str | None = None) -> None:
    """Email or text a fresh 6-digit code for this challenge (the old one stops working)."""
    import email_templates
    import mailer
    import sms

    if challenge["sends"] >= MAX_SENDS:
        raise MfaError(429, "We've sent the most codes we can for this step. Sign in again for a new one.", "mfa_send_limit")
    code = new_otp()
    tx.execute("""UPDATE mfa_challenges SET method = %s, code_hash = %s, code_expires_at = %s, sends = sends + 1
                  WHERE id = %s""",
               (method, code_hash(f"otp:{challenge['id']}", code), utcnow() + timedelta(minutes=OTP_MINUTES),
                challenge["id"]))
    if method == "email":
        subject, text, html = email_templates.mfa_code(user["name"], code, OTP_MINUTES)
        mailer.queue_email(tx, to=user["email"], to_name=user["name"], subject=subject, text=text, html=html,
                           kind="mfa_code", user_id=user["id"], sensitive=True)
    elif method == "sms":
        if not phone:
            raise MfaError(400, "Add a mobile number first.", "mfa_no_phone")
        tx.after_commit(lambda: sms.send(phone, f"J Eats code: {code}. It expires in {OTP_MINUTES} minutes. "
                                                "J Eats will never ask you for it."))
    else:
        raise MfaError(400, "Choose email or SMS.")


def check_sent_code(challenge: dict, method: str, code: str) -> bool:
    if challenge.get("method") != method or not challenge.get("code_hash") or not challenge.get("code_expires_at"):
        return False
    if challenge["code_expires_at"] <= utcnow():
        return False
    return hmac.compare_digest(challenge["code_hash"], code_hash(f"otp:{challenge['id']}", clean_code(code)))


def security_notice(tx, user: dict, what: str, type_: str = "security_mfa_changed") -> None:
    """In-app notice and email for a change to the account's second step (always sent)."""
    import email_templates
    import mailer
    from common import notify
    from sessions import _security_href

    front = current_app.config["FRONTEND_URL"]
    notify(tx, user_id=user["id"], type=type_, title=what, body="If this wasn't you, reset your password now.",
           href=_security_href(user["role"]))
    subject, text, html = email_templates.security_change(user["name"], what, f"{front}{_security_href(user['role'])}",
                                                          f"{front}/forgot-password")
    mailer.queue_email(tx, to=user["email"], to_name=user["name"], subject=subject, text=text, html=html,
                       kind=type_, user_id=user["id"])
