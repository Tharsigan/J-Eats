"""Email for J Eats: an outbox table plus a background sender.

Routes never talk to the mail server. They call `queue_email(tx, ...)` inside
their own transaction, so the email exists only if the rest of the change was
saved. A sender then delivers what is due:

* inside the Flask process: a background thread, only with `python app.py`
  (development; EMAIL_WORKER=true, the default)
* or as its own process:     python mailer.py           (keeps running; this is
                                                         how production runs it, see Procfile)
                             python mailer.py --once    (send what is due, then exit)

With SMTP_HOST empty in .env, emails are written to the log (the terminal
running Flask) instead of being sent, including the links in them.

Failed sends are retried with a growing delay (1, 2, 4, 8 ... minutes) up to
EMAIL_MAX_ATTEMPTS, then marked `failed`. Bodies of emails that hold a
one-time link are wiped once sent.
"""
from __future__ import annotations

import logging
from pathlib import Path
import smtplib
import ssl
import threading
import uuid
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from common import utcnow
from email_templates import LOGO_CID
from db import transaction
import heartbeat

log = logging.getLogger("jeats.mail")

STALE_CLAIM = timedelta(minutes=10)  # a "sending" row older than this was abandoned (crash) and is retried
BATCH = 20
_wake = threading.Event()
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()


# ---------------------------------------------------------------- queueing
def queue_email(tx, *, to: str, subject: str, text: str, html: str | None = None, kind: str,
                user_id: str | None = None, to_name: str | None = None, sensitive: bool = False) -> int:
    """Add an email to the outbox inside the caller's transaction. Call `wake()` after it commits."""
    return tx.execute(
        """INSERT INTO email_outbox (to_email, to_name, subject, body_text, body_html, kind, user_id,
                                     has_secret, status, next_attempt_at, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending', %s, %s)""",
        (to, to_name, subject[:255], text, html, kind, user_id, sensitive, utcnow(), utcnow()),
    )


def wake() -> None:
    """Ask the background sender to look at the outbox now instead of at its next poll."""
    _wake.set()


LOGO_PATH = Path(__file__).with_name("data") / "email-logo.png"
_logo_bytes: bytes | None = None


def _logo() -> bytes | None:
    """The logo shown in the email header, or None if the file is missing."""
    global _logo_bytes
    if _logo_bytes is None:
        try:
            _logo_bytes = LOGO_PATH.read_bytes()
        except OSError:
            log.warning("Email logo not found at %s; emails go out without it", LOGO_PATH)
            _logo_bytes = b""
    return _logo_bytes or None


# ---------------------------------------------------------------- transports
class SendError(Exception):
    pass


def _message(cfg, row) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((cfg["MAIL_FROM_NAME"], cfg["MAIL_FROM"]))
    msg["To"] = formataddr((row["to_name"] or "", row["to_email"]))
    msg["Subject"] = row["subject"]
    msg["Message-ID"] = make_msgid(domain=cfg["MAIL_FROM"].split("@")[-1] or "jeats.local")
    msg.set_content(row["body_text"] or "")
    if row["body_html"]:
        msg.add_alternative(row["body_html"], subtype="html")
        logo = _logo() if f"cid:{LOGO_CID}" in row["body_html"] else None
        if logo:
            html_part = msg.get_payload()[-1]
            html_part.add_related(logo, maintype="image", subtype="png", cid=f"<{LOGO_CID}>",
                                  disposition="inline", filename="j-eats-logo.png")
    return msg


def _tls_context() -> ssl.SSLContext:
    """A TLS context that can verify the mail server's certificate.

    Some Python installs (e.g. python.org's macOS builds before running
    "Install Certificates.command") ship with no root certificates, so every
    send would fail with CERTIFICATE_VERIFY_FAILED. Use certifi's bundle when
    it is installed so sending works whichever Python runs the app.
    """
    try:
        import certifi
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


def send_smtp(cfg, msg: EmailMessage) -> None:
    security = cfg["SMTP_SECURITY"]
    host, port, timeout = cfg["SMTP_HOST"], cfg["SMTP_PORT"], cfg["SMTP_TIMEOUT"]
    try:
        if security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=timeout, context=_tls_context())
        else:
            server = smtplib.SMTP(host, port, timeout=timeout)
        with server:
            if security == "starttls":
                server.starttls(context=_tls_context())
            if cfg["SMTP_USER"]:
                server.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise SendError(f"{type(exc).__name__}: {exc}") from exc


def send_console(_cfg, msg: EmailMessage) -> None:
    body = msg.get_body(("plain",))
    log.warning(
        "EMAIL (not sent: SMTP_HOST is empty)\nTo: %s\nSubject: %s\n\n%s",
        msg["To"], msg["Subject"], body.get_content() if body else "",
    )


def transport(cfg):
    return send_smtp if cfg.get("SMTP_HOST") else send_console


# ---------------------------------------------------------------- delivery
def deliver_due(cfg, limit: int = BATCH, send=None) -> dict:
    """Send every email that is due (up to `limit`). Needs an app context. Returns counts."""
    send = send or transport(cfg)
    now = utcnow()
    claim = uuid.uuid4().hex
    with transaction() as tx:
        tx.execute(
            """UPDATE email_outbox
               SET status = 'sending', claim_token = %s, claimed_at = %s, attempts = attempts + 1
               WHERE (status = 'pending' AND next_attempt_at <= %s)
                  OR (status = 'sending' AND claimed_at < %s)
               ORDER BY id LIMIT %s""",
            (claim, now, now, now - STALE_CLAIM, limit),
        )
        rows = tx.query("SELECT * FROM email_outbox WHERE claim_token = %s ORDER BY id", (claim,))

    counts = {"sent": 0, "retry": 0, "failed": 0}
    for row in rows:
        try:
            send(cfg, _message(cfg, row))
        except Exception as exc:  # noqa: BLE001 - any failure is recorded and retried
            error = str(exc)[:500] or type(exc).__name__
            final = row["attempts"] >= cfg["EMAIL_MAX_ATTEMPTS"]
            delay = timedelta(minutes=2 ** (row["attempts"] - 1))
            with transaction() as tx:
                tx.execute(
                    f"""UPDATE email_outbox SET status = %s, last_error = %s, next_attempt_at = %s,
                              claim_token = NULL, claimed_at = NULL
                              {", body_text = NULL, body_html = NULL" if final and row["has_secret"] else ""}
                       WHERE id = %s AND claim_token = %s""",
                    ("failed" if final else "pending", error, utcnow() + delay, row["id"], claim),
                )
            counts["failed" if final else "retry"] += 1
            log.warning("Email %s to %s %s: %s", row["id"], row["to_email"],
                        "failed for good" if final else "will be retried", error)
            continue
        with transaction() as tx:
            tx.execute(
                f"""UPDATE email_outbox SET status = 'sent', sent_at = %s, last_error = NULL,
                           claim_token = NULL, claimed_at = NULL
                           {", body_text = NULL, body_html = NULL" if row["has_secret"] else ""}
                    WHERE id = %s AND claim_token = %s""",
                (utcnow(), row["id"], claim),
            )
        counts["sent"] += 1
    return counts


def _run(app, stop: threading.Event | None = None) -> None:
    cfg = app.config
    while not (stop and stop.is_set()):
        try:
            with app.app_context():
                while sum(deliver_due(cfg).values()) >= BATCH:  # a full batch: more may be waiting
                    pass
                heartbeat.beat("mailer")  # shown by GET /api/health/live
        except Exception:  # noqa: BLE001 - the sender must survive a database hiccup
            log.exception("Email sender: could not process the outbox")
        _wake.wait(cfg["EMAIL_POLL_SECONDS"])
        _wake.clear()


def start_worker(app) -> None:
    """Start the background sender thread once per process."""
    global _worker
    with _worker_lock:
        if _worker and _worker.is_alive():
            return
        _worker = threading.Thread(target=_run, args=(app,), name="jeats-email-sender", daemon=True)
        _worker.start()
    log.info("Email sender started (%s)", "SMTP " + app.config["SMTP_HOST"] if app.config["SMTP_HOST"] else "console only")


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Send the emails waiting in email_outbox.")
    parser.add_argument("--once", action="store_true", help="send what is due, then exit")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    import os

    os.environ["EMAIL_WORKER"] = "false"  # this process is the sender; no extra thread
    from app import create_app
    from config import Config

    class CliConfig(Config):
        EMAIL_WORKER = False  # this process is the sender

    app = create_app(CliConfig)
    if args.once:
        with app.app_context():
            total = {"sent": 0, "retry": 0, "failed": 0}
            while True:
                c = deliver_due(app.config)
                for k in total:
                    total[k] += c[k]
                if sum(c.values()) < BATCH:
                    break
        print(f"sent {total['sent']}, will retry {total['retry']}, failed {total['failed']}")
        return 0
    _run(app)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
