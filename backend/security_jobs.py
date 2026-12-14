"""Campus Shield housekeeping, run in every background pass (app.py registers it).

* used stream-ticket ids are deleted once their tickets have expired;
* device sessions are deleted 90 days after they ended (they are kept that long so a
  sign-in from a known device doesn't raise a new-device alert);
* MFA challenges are deleted once they have expired or been consumed (active
  challenges — unused and still within their expiry — are left alone).
"""
from __future__ import annotations

from datetime import datetime, timedelta

import security


def cleanup(now: datetime) -> list[str]:
    now = now.replace(tzinfo=None)
    security.forget_used_tickets(now)
    import mfa
    import sessions
    from db import execute

    if sessions.ready():
        execute("DELETE FROM user_sessions WHERE expires_at < %s LIMIT 5000",
                (now - timedelta(days=sessions.NEW_DEVICE_LOOKBACK_DAYS),))
    if mfa.ready():
        # Spent or past-expiry rows only. Active: consumed_at IS NULL AND expires_at > now.
        execute(
            """DELETE FROM mfa_challenges
               WHERE consumed_at IS NOT NULL OR expires_at < %s
               LIMIT 5000""",
            (now,),
        )
    return []
