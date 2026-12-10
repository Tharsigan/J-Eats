"""One-time email confirmation links, shared by sign-up and the admin approvals page."""
from datetime import datetime, timedelta

from flask import current_app

import email_templates
import mailer
import security


def send_verification(tx, user_id: str, name: str, email: str, now: datetime) -> None:
    """Create a fresh confirmation link (older unused ones stop working) and queue its email."""
    hours = current_app.config["EMAIL_VERIFY_HOURS"]
    tx.execute(
        "UPDATE email_verifications SET expires_at = %s WHERE user_id = %s AND used_at IS NULL AND expires_at > %s",
        (now, user_id, now),
    )
    raw, token_hash = security.new_token()
    tx.execute(
        "INSERT INTO email_verifications (user_id, email, token_hash, expires_at, created_at) VALUES (%s, %s, %s, %s, %s)",
        (user_id, email, token_hash, now + timedelta(hours=hours), now),
    )
    link = f"{current_app.config['FRONTEND_URL']}/verify-email?token={raw}"
    subject, text, html = email_templates.verify_email(name, link, hours)
    mailer.queue_email(tx, to=email, to_name=name, subject=subject, text=text, html=html,
                       kind="verify_email", user_id=user_id, sensitive=True)
