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
# Owner's final rule (13 Dec 2026): when an order is cancelled after a rider accepted the delivery, and
# the cafeteria is responsible, the cafeteria pays the rider this share of the order's own delivery fee
# (orders.delivery_fee, never recalculated), from its J Eats balance into the rider's wallet. One rule, no
# reduction by the rider's progress. backend/charges.py and settlement.py apply it.
CAFETERIA_CANCELLATION_RIDER_COMPENSATION_PERCENTAGE = 100
assert 0 <= CAFETERIA_CANCELLATION_RIDER_COMPENSATION_PERCENTAGE <= 100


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
    # Device sessions (sessions.py, Campus Shield phase B): a session also ends after this many
    # minutes without a request. Admin and cafeteria accounts get the shorter STAFF limit.
    SESSION_IDLE_MINUTES = int(os.getenv("SESSION_IDLE_MINUTES", "120"))
    SESSION_IDLE_MINUTES_STAFF = int(os.getenv("SESSION_IDLE_MINUTES_STAFF", "30"))
    # Sensitive actions (payouts, refunds, suspensions, settings, MFA changes, rider withdrawals)
    # ask for the password again if it was last entered on this session longer ago than this.
    REAUTH_ENABLED = _bool(os.getenv("REAUTH_ENABLED"), default=True)
    REAUTH_MINUTES = int(os.getenv("REAUTH_MINUTES", "10"))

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
        "mfa_verify_user": (10, 15 * 60),    # wrong second-step codes for one account (all challenges)
        "mfa_send_user": (6, 15 * 60),       # emailed or texted codes for one account
        # Campus Shield Phase E: shared DB-backed limits (auth_rate_limits). Per-account
        # first; campus Wi-Fi shares IPs so IP buckets stay generous where used.
        "order_create_user": (40, 10 * 60),     # place orders (lunch rush)
        "order_cancel_user": (20, 15 * 60),     # cancel storms
        "job_accept_user": (60, 10 * 60),       # riders sampling open jobs
        "wallet_topup_user": (12, 60 * 60),     # top-up attempts (card / simulated)
        "complaint_user": (10, 60 * 60),        # open complaints
        "stream_ticket_user": (40, 5 * 60),     # SSE ticket minting
        "upload_user": (30, 15 * 60),           # avatars, evidence, menu photos
        "reauth_user": (15, 15 * 60),           # password / MFA reauth attempts
        "ai_message_burst_user": (30, 10 * 60), # Joe chat burst (quota still applies)
    }

    # Two-step verification (mfa.py, Campus Shield phase C).
    # Roles that must use it: they are asked to set it up at their next sign-in.
    MFA_REQUIRED_ROLES = tuple(
        r.strip() for r in os.getenv("MFA_REQUIRED_ROLES", "admin,cafeteria").split(",") if r.strip()
    )
    # 32 random bytes, base64url, used to encrypt authenticator secrets. REQUIRED in production
    # (the API refuses to start without it when FLASK_DEBUG and TESTING are both off). Make one:
    #   python -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
    # Keep it out of the database and the repository. Never reuse JWT_SECRET. In DEBUG/TESTING
    # only, an unset key falls back to a value derived from JWT_SECRET.
    MFA_ENCRYPTION_KEY = os.getenv("MFA_ENCRYPTION_KEY", "").strip()
    # SMS codes (sms.py): off (default) or console (DEBUG/TESTING only). No SMS gateway is set up yet.
    SMS_PROVIDER = os.getenv("SMS_PROVIDER", "off").strip().lower()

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
