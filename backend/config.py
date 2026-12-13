"""Settings for the J Eats API, read from the .env file in this folder."""
import os
from pathlib import Path

from dotenv import load_dotenv

# Load backend/.env (if it exists) into environment variables.
load_dotenv(Path(__file__).with_name(".env"))


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


# ---------------------------------------------------------------- order timing
# The one place the scheduling rules live (all in minutes, campus time). Every module reads them
# from here; lib/orderTiming.ts mirrors them for the browser.
#
# Example, 12:00 delivery paid at the cafeteria counter:
#   11:00  last moment to place it (SLOT_LEAD_MINUTES)
#   11:00  the kitchen may start it from here once the food is paid (PREP_LEAD_MINUTES)
#   11:30  the cafeteria must have verified the counter payment (DIRECT_PAY_LEAD_MINUTES),
#          or the order is cancelled automatically
#   12:00  delivery
SLOT_LEAD_MINUTES = 60          # pre-orders and pay-at-cafeteria delivery: placed at least this long before the slot
SAME_DAY_SLOT_LEAD_MINUTES = 30  # any other order with a slot (owner's decision, 10 Dec 2026; unchanged)
DIRECT_PAY_LEAD_MINUTES = 30     # a counter payment must be verified at least this long before the slot
PREP_LEAD_MINUTES = 60           # a scheduled order may go into the kitchen this long before its slot
# The customer needs time at the counter between placing the order and the verification deadline.
assert DIRECT_PAY_LEAD_MINUTES < SLOT_LEAD_MINUTES, "counter payments need a window before their deadline"

# ------------------------------------------------- rider cancellation compensation
# When an order is cancelled after a rider was given the job, the rider is paid a share of that
# order's own delivery fee (the rate the admin set for the customer's category and the weather),
# by how far they had got. The fee is what J Eats already pays a rider for the whole trip, so the
# share grows with the part of the trip done; no new amounts are invented. Proposed defaults
# (13 Dec 2026), for the owner to confirm; per cent of the fee:
RIDER_CANCEL_COMPENSATION_PCT = {
    "none": 0,        # no rider yet
    "assigned": 0,    # offered to a rider who hasn't accepted: no effort spent yet
    "accepted": 25,   # accepted, not moving yet: turned other jobs down
    "to_pickup": 50,  # walking to the cafeteria (live tracking shows them moving)
    "at_pickup": 75,  # at the cafeteria counter: the first leg is done
    "picked": 100,    # food collected, on the way to the customer: they also take the food back
    "at_dropoff": 100,
}
RIDER_STAGES = tuple(RIDER_CANCEL_COMPENSATION_PCT)
assert all(0 <= v <= 100 for v in RIDER_CANCEL_COMPENSATION_PCT.values())


class Config:
    # Flask. Debug is OFF unless FLASK_DEBUG=true (set it in backend/.env for
    # development). With debug off the API refuses to start without JWT_SECRET.
    DEBUG = _bool(os.getenv("FLASK_DEBUG"), default=False)
    PORT = int(os.getenv("PORT", "5000"))

    # Reverse proxies in front of the API (the hosting provider's load balancer,
    # nginx, ...). 0 = none: the socket address is the client (development).
    # Set it to the exact number of proxies that add X-Forwarded-For, or rate
    # limits see the proxy's address (or a forged header) instead of the client.
    PROXY_FIX_HOPS = int(os.getenv("PROXY_FIX_HOPS", "0"))

    # Security headers on every API response (see app.py). HSTS only when the
    # API is served over HTTPS (production).
    HSTS_ENABLED = _bool(os.getenv("HSTS_ENABLED"), default=False)

    # MySQL (XAMPP defaults)
    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "j_eats")

    # Campus time zone: "today", time slots and stats use this.
    TIMEZONE = os.getenv("TIMEZONE", "Asia/Colombo")

    # Which websites may call this API from the browser (the Next.js app)
    FRONTEND_ORIGINS = [
        o.strip()
        for o in os.getenv("FRONTEND_ORIGINS", "http://localhost:3000").split(",")
        if o.strip()
    ]

    # Login tokens (JWT). Set JWT_SECRET in .env to a long random string, e.g.
    #   python -c "import secrets; print(secrets.token_urlsafe(48))"
    JWT_SECRET = os.getenv("JWT_SECRET", "")
    JWT_EXPIRES_MINUTES = int(os.getenv("JWT_EXPIRES_MINUTES", "480"))  # 8 hours

    # Verification documents uploaded at registration. Stored outside the
    # web root and only served to signed-in admins.
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", str(Path(__file__).with_name("uploads")))
    MAX_DOCUMENT_MB = int(os.getenv("MAX_DOCUMENT_MB", "5"))
    # Flask rejects any request body larger than this (two documents + form fields).
    MAX_CONTENT_LENGTH = (2 * MAX_DOCUMENT_MB + 1) * 1024 * 1024

    # Links in emails point here (the Next.js site), e.g. FRONTEND_URL/verify-email?token=...
    FRONTEND_URL = os.getenv("FRONTEND_URL", "").rstrip("/") or FRONTEND_ORIGINS[0].rstrip("/")

    # Email. With SMTP_HOST empty, emails are written to the Flask console
    # (log) instead of being sent, so development works without a mail account.
    #   Gmail: SMTP_HOST=smtp.gmail.com SMTP_PORT=587 SMTP_USER=you@gmail.com
    #          SMTP_PASSWORD=<16-character App Password>  (not your normal password)
    SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "").strip()
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_SECURITY = os.getenv("SMTP_SECURITY", "starttls").strip().lower()  # starttls | ssl | none
    SMTP_TIMEOUT = int(os.getenv("SMTP_TIMEOUT", "20"))
    MAIL_FROM = os.getenv("MAIL_FROM", "").strip() or SMTP_USER or "no-reply@jeats.local"
    MAIL_FROM_NAME = os.getenv("MAIL_FROM_NAME", "J Eats")
    # Background sender thread, started only by `python app.py` (development).
    # In production (gunicorn) run `python mailer.py` as its own process
    # (see Procfile); this setting does nothing under gunicorn.
    EMAIL_WORKER = _bool(os.getenv("EMAIL_WORKER"), default=True)
    EMAIL_POLL_SECONDS = int(os.getenv("EMAIL_POLL_SECONDS", "15"))
    EMAIL_MAX_ATTEMPTS = int(os.getenv("EMAIL_MAX_ATTEMPTS", "5"))

    # Order and stock background jobs (auto-cancel, reopen rider jobs, pre-order
    # reminders, daily opening stock). The thread is started only by
    # `python app.py` (development). In production (gunicorn) run
    # `python background.py` as its own process (see Procfile).
    # Their timings are in the admin settings.
    BACKGROUND_JOBS = _bool(os.getenv("BACKGROUND_JOBS"), default=True)
    BACKGROUND_POLL_SECONDS = int(os.getenv("BACKGROUND_POLL_SECONDS", "60"))
    # /api/health/live reports a worker as late when its last pass is older than this.
    WORKER_STALE_SECONDS = int(os.getenv("WORKER_STALE_SECONDS", "300"))

    # Live notifications (Server-Sent Events, GET /api/notifications/stream).
    # Each open stream holds one server thread (not a database connection: it
    # borrows one for each check), closes after NOTIFY_STREAM_SECONDS (the page
    # reconnects), and checks the database every NOTIFY_STREAM_POLL_SECONDS
    # (changes made in this same process arrive at once).
    NOTIFY_STREAM_SECONDS = int(os.getenv("NOTIFY_STREAM_SECONDS", "300"))
    NOTIFY_STREAM_POLL_SECONDS = float(os.getenv("NOTIFY_STREAM_POLL_SECONDS", "3"))
    NOTIFY_STREAM_KEEPALIVE_SECONDS = float(os.getenv("NOTIFY_STREAM_KEEPALIVE_SECONDS", "15"))

    # Phone notifications (Web Push, push.py). Off until both VAPID keys are set. Make a key pair once:
    #   python push.py --keys     (prints VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY lines for .env)
    # VAPID_SUBJECT is a contact for the push services: mailto:you@example.com or your site's URL.
    VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "").strip()
    VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "").strip()
    VAPID_SUBJECT = os.getenv("VAPID_SUBJECT", "").strip() or "mailto:hello@jeats.lk"
    # Tests only: send pushes in the request thread instead of a background thread.
    PUSH_SYNC = _bool(os.getenv("PUSH_SYNC"), default=False)

    # Live tracking and chat (GET /api/live, live_hub.py). One thread per API process polls
    # tracking_sessions / order_messages every LIVE_HUB_POLL_SECONDS and wakes the streams.
    LIVE_HUB_ENABLED = _bool(os.getenv("LIVE_HUB_ENABLED"), default=True)
    LIVE_HUB_POLL_SECONDS = float(os.getenv("LIVE_HUB_POLL_SECONDS", "1"))
    # Folder with campus_paths.geojson, campus_boundary.geojson ... (campus_geo.py). Default: backend/data.
    CAMPUS_DATA_DIR = os.getenv("CAMPUS_DATA_DIR", "")

    # How long the links in emails stay valid.
    EMAIL_VERIFY_HOURS = int(os.getenv("EMAIL_VERIFY_HOURS", "24"))
    PASSWORD_RESET_MINUTES = int(os.getenv("PASSWORD_RESET_MINUTES", "30"))

    # Rate limits: (attempts, window in seconds). Campus Wi-Fi puts many
    # students behind one IP address, so the per-IP limits are generous and the
    # per-account limits do most of the work.
    RATE_LIMITS_ENABLED = _bool(os.getenv("RATE_LIMITS_ENABLED"), default=True)
    RATE_LIMITS = {
        "login_identifier": (10, 15 * 60),   # failed sign-ins for one email/ID
        "login_ip": (100, 15 * 60),          # failed sign-ins from one IP
        "register_ip": (20, 60 * 60),        # new accounts from one IP
        "email_address": (3, 60 * 60),       # reset / confirmation emails to one address
        "email_ip": (20, 60 * 60),           # reset / confirmation emails asked for by one IP
        "token_ip": (30, 15 * 60),           # wrong or expired email links from one IP
        "change_password_user": (10, 15 * 60),  # wrong current password for one account
    }

    # Card payments and online wallet top-ups (see payments.py).
    #   unavailable  online payments are off (default): wallet and cash only
    #   simulated    TESTS ONLY: nothing is charged, payments succeed at once. Refused
    #                (treated as unavailable) anywhere but the test suite.
    #   payhere      real payments through PayHere (https://www.payhere.lk). Needs the
    #              merchant ID and secret from the PayHere dashboard, and API_PUBLIC_URL:
    #              the address PayHere can reach this API on, for its payment notifications.
    PAYMENT_GATEWAY = os.getenv("PAYMENT_GATEWAY", "unavailable").strip().lower()
    PAYHERE_MERCHANT_ID = os.getenv("PAYHERE_MERCHANT_ID", "").strip()
    PAYHERE_MERCHANT_SECRET = os.getenv("PAYHERE_MERCHANT_SECRET", "")
    PAYHERE_SANDBOX = _bool(os.getenv("PAYHERE_SANDBOX"), default=True)
    API_PUBLIC_URL = os.getenv("API_PUBLIC_URL", "").strip().rstrip("/")

    # Joe, the AI assistant (backend/assistant/, docs/joe-assistant.md).
    # Joe is off unless GEMINI_API_KEY is set. The key stays on the server: it
    # is never sent to the browser. Admins can also switch Joe off at runtime.
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    AI_ENABLED = _bool(os.getenv("AI_ENABLED"), default=True)
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    AI_TIMEOUT_SECONDS = float(os.getenv("AI_TIMEOUT_SECONDS", "20"))
    AI_MAX_MESSAGE_CHARS = int(os.getenv("AI_MAX_MESSAGE_CHARS", "1000"))
    # History sent with each message: complete exchanges (one user message plus
    # Joe's reply), and at most this many characters in total.
    AI_HISTORY_EXCHANGES = int(os.getenv("AI_HISTORY_EXCHANGES", "6"))
    AI_HISTORY_MAX_CHARS = int(os.getenv("AI_HISTORY_MAX_CHARS", "8000"))
    AI_MAX_TOOL_CALLS = int(os.getenv("AI_MAX_TOOL_CALLS", "5"))
    AI_MAX_OUTPUT_TOKENS = int(os.getenv("AI_MAX_OUTPUT_TOKENS", "800"))
    # Limits (atomic counters in ai_usage_counters; RATE_LIMITS_ENABLED=false turns them off).
    AI_USER_MESSAGES_PER_10MIN = int(os.getenv("AI_USER_MESSAGES_PER_10MIN", "20"))
    AI_USER_MESSAGES_PER_DAY = int(os.getenv("AI_USER_MESSAGES_PER_DAY", "150"))
    AI_DAILY_MESSAGE_CAP = int(os.getenv("AI_DAILY_MESSAGE_CAP", "3000"))
    AI_DAILY_TOKEN_CAP = int(os.getenv("AI_DAILY_TOKEN_CAP", "30000000"))
    # Retention: conversations (with their text) and metrics (no text).
    AI_RETENTION_DAYS = int(os.getenv("AI_RETENTION_DAYS", "30"))
    AI_METRICS_RETENTION_DAYS = int(os.getenv("AI_METRICS_RETENTION_DAYS", "90"))
    # Bump when the privacy notice text changes: everyone sees it again.
    AI_NOTICE_VERSION = int(os.getenv("AI_NOTICE_VERSION", "1"))
    # USD per million tokens for the chosen model, only for the admin cost estimate.
    AI_PRICE_INPUT_PER_M = float(os.getenv("AI_PRICE_INPUT_PER_M", "0") or 0)
    AI_PRICE_OUTPUT_PER_M = float(os.getenv("AI_PRICE_OUTPUT_PER_M", "0") or 0)
