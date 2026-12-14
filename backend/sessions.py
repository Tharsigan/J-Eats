"""Device sessions (Campus Shield, phase B; table user_sessions, migration 034).

Every sign-in creates a session row; the login token carries its id as `sid`.
`auth.require_role` checks the row on each request, so:

* one device can be signed out on its own (Profile > Security), or all others, or all;
* a session ends after `idle_minutes` without a request (30 for admin and cafeteria
  accounts, 120 for customers and riders, see Config) and at the token's expiry;
* a password change or reset, a suspension or "sign out everywhere" revokes every row
  (together with users.token_version, which stays the global switch);
* sensitive actions ask for the password again (`require_recent_auth`), at most every
  REAUTH_MINUTES on one session;
* a sign-in from a browser and network not seen for this account in 90 days sends a
  "new sign-in" email and notification.

Never stores or shows the token. IP addresses are kept coarse (a /24 or /48 network).
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import current_app, g, jsonify, request

from db import query_one

STAFF_ROLES = ("admin", "cafeteria")
NEW_DEVICE_LOOKBACK_DAYS = 90


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def ready() -> bool:
    """False until migration 034 has run.

    Production refuses to start without this table (campus_shield.init_app). In
    DEBUG/TESTING only, callers may skip session controls when this is False.
    """
    from common import has_column

    return has_column("user_sessions", "device_hash")


def require_ready():
    """None when sessions are available; otherwise a 503 response in production."""
    if ready():
        return None
    from campus_shield import is_relaxed, unavailable

    if is_relaxed():
        return None
    return unavailable("Device sessions are unavailable. An administrator must run database migrations.")


# ---------------------------------------------------------------- device description
_BROWSERS = (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("Firefox/", "Firefox"),
             ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))
_SYSTEMS = (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"),
            ("Mac OS X", "macOS"), ("CrOS", "ChromeOS"), ("Linux", "Linux"))


def device_label(user_agent: str | None) -> str:
    ua = user_agent or ""
    browser = next((name for key, name in _BROWSERS if key in ua), "Browser")
    system = next((name for key, name in _SYSTEMS if key in ua), "")
    return f"{browser} on {system}" if system else browser


def ip_prefix(addr: str | None) -> str | None:
    """203.0.113.7 -> 203.0.113.x ; IPv6 -> its /48. Never the full address."""
    try:
        ip = ipaddress.ip_address((addr or "").strip())
    except ValueError:
        return None
    if ip.version == 4:
        return re.sub(r"\.\d+$", ".x", str(ip))
    return str(ipaddress.ip_network(f"{ip}/48", strict=False))


def _device_hash(user_id: str, label: str, prefix: str | None) -> str:
    return hashlib.sha256(f"{user_id}|{label}|{prefix or '-'}".encode()).hexdigest()


def idle_minutes_for(role: str) -> int:
    cfg = current_app.config
    return int(cfg["SESSION_IDLE_MINUTES_STAFF"] if role in STAFF_ROLES else cfg["SESSION_IDLE_MINUTES"])


# ---------------------------------------------------------------- create / check
def create(tx, user: dict, *, mfa: bool = False) -> str:
    """Start a session for this request's device. Returns its id (the token's `sid`).

    Queues the new-device email in the same transaction when this device is new for the account."""
    if not ready():
        from campus_shield import is_relaxed

        if not is_relaxed():
            raise RuntimeError("user_sessions is missing; refuse to issue a production login token without a device session.")
        raise RuntimeError("sessions.create called while migration 034 is missing")
    import security

    now = utcnow()
    label = device_label(request.headers.get("User-Agent"))
    prefix = ip_prefix(security.client_ip())
    dhash = _device_hash(user["id"], label, prefix)
    since = now - timedelta(days=NEW_DEVICE_LOOKBACK_DAYS)
    seen_before = tx.query_one(
        "SELECT 1 FROM user_sessions WHERE user_id = %s AND device_hash = %s AND created_at > %s LIMIT 1",
        (user["id"], dhash, since))
    has_history = tx.query_one("SELECT 1 FROM user_sessions WHERE user_id = %s LIMIT 1", (user["id"],))
    sid = f"ses_{uuid.uuid4().hex}"
    tx.execute(
        """INSERT INTO user_sessions (id, user_id, created_at, last_seen_at, expires_at, idle_minutes, device_label,
                                      ip_prefix, device_hash, mfa_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (sid, user["id"], now, now, now + timedelta(minutes=int(current_app.config["JWT_EXPIRES_MINUTES"])),
         idle_minutes_for(user["role"]), label, prefix, dhash, now if mfa else None))
    if has_history and not seen_before:
        _alert_new_device(tx, user, label, prefix, now)
    return sid


def _alert_new_device(tx, user: dict, label: str, prefix: str | None, now: datetime) -> None:
    import email_templates
    import mailer
    from common import notify

    front = current_app.config["FRONTEND_URL"]
    where = f" from network {prefix}" if prefix else ""
    notify(tx, user_id=user["id"], type="security_new_sign_in", title="New sign-in to your account",
           body=f"{label}{where}. If this wasn't you, sign that device out and change your password.",
           href=_security_href(user["role"]))
    subject, text, html = email_templates.new_sign_in(user["name"], label, prefix, f"{front}{_security_href(user['role'])}",
                                                      f"{front}/forgot-password")
    mailer.queue_email(tx, to=user["email"], to_name=user["name"], subject=subject, text=text, html=html,
                       kind="security_new_sign_in", user_id=user["id"])


def _security_href(role: str) -> str:
    return {"customer": "/customer/profile", "courier": "/courier/profile", "cafeteria": "/cafeteria/profile",
            "admin": "/admin/profile"}.get(role, "/") + "#security"


def check(claims: dict, user: dict) -> str | None:
    """None when the token's session is live, else why not ("missing", "revoked", "expired", "idle").

    Also records activity (at most once a minute) and keeps the row on `g` for the request."""
    if not ready():
        from campus_shield import is_relaxed

        # Production: never treat a missing sessions table as "no session checks".
        return None if is_relaxed() else "unavailable"
    sid = claims.get("sid")
    if not sid:
        return "missing"  # a token from before phase B: sign in again once
    row = query_one("SELECT * FROM user_sessions WHERE id = %s AND user_id = %s", (str(sid)[:40], user["id"]))
    if not row:
        return "missing"
    now = utcnow()
    if row["revoked_at"] is not None:
        return "revoked"
    if row["expires_at"] <= now:
        return "expired"
    if row["last_seen_at"] + timedelta(minutes=int(row["idle_minutes"])) <= now:
        from db import execute

        execute("UPDATE user_sessions SET revoked_at = %s, revoke_reason = 'idle' WHERE id = %s AND revoked_at IS NULL",
                (now, row["id"]))
        return "idle"
    if row["last_seen_at"] <= now - timedelta(seconds=60):
        from db import execute

        execute("UPDATE user_sessions SET last_seen_at = %s WHERE id = %s", (now, row["id"]))
    g.current_session = row
    return None


def current() -> dict | None:
    return g.get("current_session")


# ---------------------------------------------------------------- revoke
def revoke(tx, user_id: str, *, reason: str, session_id: str | None = None, keep: str | None = None) -> int:
    """Revoke one session (session_id), or all of the user's live sessions except `keep`."""
    if not ready():
        return 0
    now = utcnow()
    if session_id:
        tx.execute("""UPDATE user_sessions SET revoked_at = %s, revoke_reason = %s
                      WHERE id = %s AND user_id = %s AND revoked_at IS NULL""", (now, reason, session_id, user_id))
    else:
        tx.execute("""UPDATE user_sessions SET revoked_at = %s, revoke_reason = %s
                      WHERE user_id = %s AND revoked_at IS NULL AND id <> %s""", (now, reason, user_id, keep or ""))
    return 1


def mark_reauth(tx, session_id: str, *, mfa: bool = False) -> None:
    now = utcnow()
    tx.execute(f"UPDATE user_sessions SET reauth_at = %s{', mfa_at = %s' if mfa else ''} WHERE id = %s",
               (now, now, session_id) if mfa else (now, session_id))


# ---------------------------------------------------------------- listing
def list_json(user_id: str, current_sid: str | None) -> list[dict]:
    from db import query
    from serializers import iso

    now = utcnow()
    rows = query("""SELECT * FROM user_sessions WHERE user_id = %s AND revoked_at IS NULL AND expires_at > %s
                    ORDER BY last_seen_at DESC LIMIT 50""", (user_id, now))
    out = []
    for r in rows:
        if r["last_seen_at"] + timedelta(minutes=int(r["idle_minutes"])) <= now:
            continue
        out.append({"id": r["id"], "device": r["device_label"], "network": r["ip_prefix"],
                    "createdAt": iso(r["created_at"]), "lastSeenAt": iso(r["last_seen_at"]),
                    "expiresAt": iso(r["expires_at"]), "current": r["id"] == current_sid,
                    "mfa": r["mfa_at"] is not None})
    return out


# ---------------------------------------------------------------- re-authentication
def require_recent_auth(view):
    """For sensitive actions: the person must have re-entered their password (and MFA code, when on)
    on this session within REAUTH_MINUTES. Otherwise 401 with code "reauth_required"; the page asks
    for the password (POST /api/auth/reauth) and repeats the request. Use under @require_role."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        blocked = require_ready()
        if blocked is not None:
            return blocked
        if not ready():
            # DEBUG/TESTING without migration 034: skip (never production).
            return view(*args, **kwargs)
        if current_app.config.get("REAUTH_ENABLED", True):
            row = current()
            window = timedelta(minutes=int(current_app.config["REAUTH_MINUTES"]))
            if not row or not row.get("reauth_at") or row["reauth_at"] + window <= utcnow():
                res = jsonify(error="Please confirm it's you: enter your password again.", code="reauth_required")
                res.status_code = 401
                return res
        return view(*args, **kwargs)

    return wrapper
