"""Text messages for SMS verification codes (Campus Shield, phase C).

SMS_PROVIDER in .env picks the driver:

    off      (default) SMS codes are not offered. Email codes, the authenticator app and
             recovery codes still work, so nobody depends on SMS to get in.
    console  development and tests only: the message is written to the API log instead of
             being sent. Refused (treated as off) when DEBUG and TESTING are both off, so a
             real deployment never "sends" codes into a log file.

No real gateway is wired in yet: J Eats has no SMS account. Adding one (for example a
Sri Lankan bulk-SMS provider) means one more driver here that posts to its API with the
credentials from .env. Nothing else changes.
"""
from __future__ import annotations

import logging

from flask import current_app

log = logging.getLogger(__name__)
SENT: list[tuple[str, str]] = []  # console driver, tests only: (phone, text)


def provider() -> str:
    mode = (current_app.config.get("SMS_PROVIDER") or "off").strip().lower()
    if mode == "console" and not (current_app.debug or current_app.testing or current_app.config.get("DEBUG")):
        return "off"
    return mode if mode in ("off", "console") else "off"


def available() -> bool:
    return provider() != "off"


def send(phone: str, text: str) -> None:
    mode = provider()
    if mode == "console":
        if current_app.testing:
            SENT.append((phone, text))
        # Never log the verification code itself (Campus Shield).
        log.warning("SMS (console driver, not sent) to %s (%d characters)", phone, len(text or ""))
        return
    log.error("SMS requested but SMS_PROVIDER is off; nothing was sent.")
