# Deploying J Eats

How to run J Eats in production safely. This is Phase 0 of the live tracking
roadmap (`docs/live-tracking/LIVE_TRACKING_IMPLEMENTATION_ROADMAP.md`).

## The API is three processes

`python app.py` is for development only. It runs Flask's development server
**and** starts the email sender and the background jobs as threads. A
production server (gunicorn) does **not** start those threads, so without the
two extra processes below, unaccepted orders are never auto-cancelled,
abandoned rider jobs never reopen, pre-order reminders and emails are never
sent.

`backend/Procfile`:

| Process | Command | What it does |
|---|---|---|
| web | `gunicorn -c gunicorn.conf.py wsgi:app` | The API. 2 workers × 150 threads (`WEB_WORKERS`, `WEB_THREADS`), so live notification streams don't block other requests. |
| background | `python background.py` | Auto-cancel, reopen abandoned jobs, reminders, opening stock, retention. A database lock keeps two copies from running the same pass. |
| mailer | `python mailer.py` | Sends the email outbox. An atomic claim keeps two copies from sending the same email. |

Run exactly one `web` service (scale it with threads first) and one each of
`background` and `mailer`. Running a second background or mailer process is
safe but unnecessary.

## Required settings (`backend/.env` or the host's environment)

| Setting | Production value |
|---|---|
| `FLASK_DEBUG` | `false` (the default since Phase 0). Never `true` in production. |
| `JWT_SECRET` | A random string of 32+ characters, the **same** for every process. The API refuses to start without one when debug is off. |
| `MFA_ENCRYPTION_KEY` | **Required** in production. 32 random bytes, base64url-encoded, **independent of** `JWT_SECRET`. Encrypts authenticator secrets. Generate with `python -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`. The API refuses to start without it when debug is off, and never derives it from `JWT_SECRET` in production. |
| `MFA_REQUIRED_ROLES` | Roles that must use two-step verification (default `admin,cafeteria`). |
| `SMS_PROVIDER` | Leave `off` until a real SMS gateway is configured. `console` is refused outside DEBUG/TESTING. |
| `DB_*` | The production database. |

| `FRONTEND_ORIGINS`, `FRONTEND_URL` | The real site address (https). |
| `PROXY_FIX_HOPS` | The number of proxies in front of the API that add `X-Forwarded-For` (usually `1` on a managed host). `0` (default) trusts no forwarded header. Wrong values make rate limits see the proxy, or let clients forge their address. |
| `HSTS_ENABLED` | `true` once the API is only served over HTTPS. |
| `EMAIL_WORKER`, `BACKGROUND_JOBS` | Ignored under gunicorn (they only affect `python app.py`). |

## Frontend build settings

| Setting | Production value |
|---|---|
| `NEXT_PUBLIC_USE_MOCKS` | `false` |
| `NEXT_PUBLIC_API_URL` | `https://<api-host>/api` |
| `JEATS_REQUIRE_LIVE_API` | `true`: the build stops if mock mode would be on, so production can never show mock data. |

Pages carry security headers (`next.config.ts`). The Content-Security-Policy
is **report-only** for now: open the browser console on the live site and
look for CSP reports. After a week with none, rename the header to
`Content-Security-Policy` to enforce it. Over HTTPS the sign-in cookies are
`Secure`.

## Campus Shield (migrations 033–035)

Before the first production boot after enabling Campus Shield, apply migrations
from `backend/`:

```bash
python migrate.py
```

Production will **not** start if `034_device_sessions.sql` or `035_mfa.sql` are
missing, or if `MFA_ENCRYPTION_KEY` is unset/invalid. That is intentional: the
API must not silently skip device sessions or mandatory MFA.

## After every deployment

1. `GET /api/health` returns `ok`.
2. `GET /api/health/live` returns `200` with `background` and `mailer` both
   `ok` (each ran within `WORKER_STALE_SECONDS`, default 300). A `503` means a
   worker process isn't running: point an uptime monitor at this URL.
3. Sign in, then refresh a few times: you must stay signed in (the same
   `JWT_SECRET` in every worker).
4. Open the notification bell: the live stream connects and stays open
   (the host's proxy must not buffer or cut a 5-minute response).
5. Confirm `MFA_ENCRYPTION_KEY` is set identically on web, background and mailer.

## Database backups

Never keep database dumps inside the repository folder; they contain personal
data. `.gitignore` now ignores `*.sql` outside `database/`, but keep backups
in a separate folder such as `~/jeats-backups/`.
