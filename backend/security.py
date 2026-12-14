"""One-time email tokens and rate limits for the sign-in, sign-up and email routes.

Tokens: the raw token only ever goes into the emailed link. The database keeps
its SHA-256 hash, so someone who can read the database cannot use a link.

Rate limits: each attempt adds a row to `auth_rate_limits` (bucket + hashed key).
`retry_after()` says how many seconds a caller must wait once a bucket is full.
Limits are in Config.RATE_LIMITS as (attempts, window seconds).
"""
import hashlib
import secrets
from datetime import timedelta

from flask import current_app, jsonify, request

from common import utcnow
from db import execute, query_one


# ---------------------------------------------------------------- tokens
def new_token() -> tuple[str, str]:
    """(raw token for the link, hash to store)."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def valid_token_shape(raw: str) -> bool:
    return 20 <= len(raw) <= 128 and all(c.isalnum() or c in "-_" for c in raw)


# ---------------------------------------------------------------- rate limits
def client_ip() -> str:
    # The socket address, or behind the hosting provider's proxy the address
    # ProxyFix took from X-Forwarded-For (set PROXY_FIX_HOPS, see app.py).
    return request.remote_addr or "unknown"


def _key(value: str) -> str:
    return hashlib.sha256(str(value).strip().lower().encode("utf-8")).hexdigest()


def _limit(bucket: str) -> tuple[int, int]:
    return current_app.config["RATE_LIMITS"][bucket]


def retry_after(bucket: str, key: str) -> int:
    """Seconds until another attempt is allowed (0 = allowed now)."""
    if not current_app.config.get("RATE_LIMITS_ENABLED", True):
        return 0
    limit, window = _limit(bucket)
    since = utcnow() - timedelta(seconds=window)
    row = query_one(
        """SELECT COUNT(*) AS n, MIN(created_at) AS oldest FROM (
               SELECT created_at FROM auth_rate_limits
               WHERE bucket = %s AND key_hash = %s AND created_at > %s
               ORDER BY created_at DESC LIMIT %s
           ) recent""",
        (bucket, _key(key), since, limit),
    )
    if not row or row["n"] < limit:
        return 0
    wait = (row["oldest"] + timedelta(seconds=window) - utcnow()).total_seconds()
    return max(1, int(wait) + 1)


def hit(bucket: str, key: str) -> None:
    """Record one attempt, and forget this key's attempts that are too old to matter."""
    if not current_app.config.get("RATE_LIMITS_ENABLED", True):
        return
    _, window = _limit(bucket)
    now = utcnow()
    k = _key(key)
    execute(
        "DELETE FROM auth_rate_limits WHERE bucket = %s AND key_hash = %s AND created_at <= %s",
        (bucket, k, now - timedelta(seconds=window)),
    )
    execute("INSERT INTO auth_rate_limits (bucket, key_hash, created_at) VALUES (%s, %s, %s)", (bucket, k, now))


def clear(bucket: str, key: str) -> None:
    if current_app.config.get("RATE_LIMITS_ENABLED", True):
        execute("DELETE FROM auth_rate_limits WHERE bucket = %s AND key_hash = %s", (bucket, _key(key)))


def first_blocked(*checks: tuple[str, str]) -> int:
    """The longest wait among (bucket, key) pairs, or 0 if none is full."""
    return max((retry_after(b, k) for b, k in checks), default=0)


def too_many(seconds: int, message: str | None = None):
    minutes = max(1, (seconds + 59) // 60)
    text = message or f"Too many attempts. Please wait {minutes} minute{'s' if minutes != 1 else ''} and try again."
    res = jsonify(error=text, code="rate_limited")
    res.status_code = 429
    res.headers["Retry-After"] = str(seconds)
    return res


def _audit_rate_limited(bucket: str, *, actor_id: str | None = None, actor_role: str | None = None,
                        target_type: str | None = None, target_id: str | None = None) -> None:
    """Record a structured rate-limit event (Campus Shield E1 / F5). Never raises."""
    try:
        import security_audit
        import security_alerts

        security_audit.record_standalone(
            action="api.rate_limited", outcome="rate_limited",
            actor_type="user" if actor_id else "anonymous",
            actor_id=actor_id, actor_role=actor_role,
            target_type=target_type or "rate_limit", target_id=bucket,
            reason_code="rate_limited", meta={"bucket": bucket},
        )
        security_alerts.note_rate_limit(bucket=bucket, actor_id=actor_id)
    except Exception:  # noqa: BLE001
        pass


def consume(*checks: tuple[str, str], message: str | None = None,
            actor_id: str | None = None, actor_role: str | None = None,
            target_type: str | None = None, target_id: str | None = None):
    """Campus Shield E1: if any (bucket, key) is full, return a 429 response; else count a hit.

    Database-backed via auth_rate_limits (shared across workers). Soft throttle only —
    never a permanent lockout. Returns None when the caller may proceed.
    """
    wait = first_blocked(*checks)
    if wait:
        bucket = checks[0][0] if checks else "unknown"
        _audit_rate_limited(bucket, actor_id=actor_id, actor_role=actor_role,
                            target_type=target_type, target_id=target_id)
        return too_many(wait, message)
    for bucket, key in checks:
        hit(bucket, key)
    return None


# ---------------------------------------------------------------- single-use stream tickets
def claim_ticket(jti: str, expires_at) -> bool:
    """True the first time a stream ticket id is used, False on every later try (any worker).

    Stored in used_tickets (migration 033). If that migration has not run yet, falls back to
    this process's memory, which is what the live stream did before (Campus Shield W1, W4).
    """
    import threading
    import time

    import pymysql

    try:
        execute("INSERT INTO used_tickets (jti, expires_at) VALUES (%s, %s)", (jti[:64], expires_at))
        return True
    except pymysql.err.IntegrityError:
        return False
    except pymysql.err.ProgrammingError:
        store = current_app.extensions.setdefault("jeats_used_tickets", ({}, threading.Lock()))
        used, lock = store
        now = time.time()
        with lock:
            for k in [k for k, v in used.items() if v < now]:
                del used[k]
            if jti in used:
                return False
            used[jti] = now + 120
            return True


def forget_used_tickets(now) -> None:
    """Delete ticket ids whose tickets have expired (background job)."""
    import pymysql

    try:
        execute("DELETE FROM used_tickets WHERE expires_at < %s LIMIT 5000", (now,))
    except pymysql.err.ProgrammingError:
        pass
