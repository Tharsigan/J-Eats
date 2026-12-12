# J-Eats live tracking: security and privacy

Companion to `LIVE_TRACKING_FINAL_SPEC.md`, `LIVE_TRACKING_API_DESIGN.md` and `LIVE_TRACKING_DATABASE_DESIGN.md`. Labels: [CONFIRMED] = checked in the repository at `a4e8013`; [PROPOSED] = new; [DECISION] = needs your answer (final spec §12).

---

## 1. Principles

1. **Least data, shortest time.** Collect a rider's position only during an active delivery session and only while they choose to share; keep raw points 7 days; keep chat bodies 30 days.
2. **Show nothing off campus.** Off-campus rider coordinates never leave the server except to the rider themselves (INV-7).
3. **Need to know per role.** Customer sees their own rider; rider sees their own customer's drop-off after accepting; cafeteria sees riders approaching its counter before pickup only.
4. **GPS is never proof.** Position data has no effect on payment, delivery completion, refunds or settlement (INV-1). The handover code remains the only proof of delivery (INV-2).
5. **One authorization path.** Every new endpoint and stream decides access through one helper, `order_access(user, order)`, that returns `customer`, `rider`, `cafeteria`, `admin` or `None` (API §1). `None` always answers **404**, never 403, so order ids can't be probed.

## 2. Privacy matrix (who sees what)

| Data | Customer (own order) | Assigned rider | Other riders | Cafeteria (own canteen) | Admin | Public |
|---|---|---|---|---|---|---|
| Rider live position, on campus | Yes, from session start to end | Own | No | **Before pickup only**, within ~600 m map | Only via reported problem, audited | No |
| Rider position off campus | No (`approaching_campus`, ETA only) | Own | No | No | No (not stored) | No |
| Rider route to canteen | Remaining route | Yes | No | Last segment inside its map only | Reported problem | No |
| Route canteen → drop-off | Yes | Yes | No | **No** | Reported problem | No |
| Drop-off place name | Yes | Yes | Yes (open job board) | Yes | Yes | No |
| Drop-off coordinates and note | Yes | **After accept** (N3) | No | **No** | Reported problem | No |
| Customer shared live position | Own | Only while sharing window is active | No | **No** | No | No |
| Rider phone | Yes, active assignment only | Own | No | No by default [D-8] | Yes | No |
| Customer phone | Own | Only if customer opts in for that order [D-4] | No | No | Yes | No |
| Chat messages | Own order | Own assignment's messages only | No | No | Only via report [D-3] | No |
| Handover code | Yes (existing) | **Never** (entered by rider, compared server-side, existing) | No | No | No (existing) | No |
| Tracking summary (stages, times, distance) | Yes | Yes | No | Pickup times | Yes | No |
| Raw tracking points (on campus) | No | No | No | No | Only via reported problem, ≤ 7 days | No |

Third-party "follow my order" links: **postponed** [D-12]. If approved later, they would show status and ETA only, never rider coordinates, with tokens in the URL fragment, hashed at rest, single order, expiring ≤ 60 minutes (B5, B6).

## 3. Threat model

| # | Threat | Scenario | Mitigation | Before launch? |
|---|---|---|---|---|
| T1 | **IDOR on tracking** | Logged-in user changes order id in `/orders/<id>/tracking` | `order_access()` on every request; 404 on `None`; parameterized authorization-matrix test over all new endpoints × roles × order states | Yes |
| T2 | **Old rider keeps access after reassignment** | Rider released or timed out still polls tracking/chat | Access requires current `courier_jobs.courier_id = me AND status IN ('accepted','picked')`; session ended `job_lost`; stream re-checks on every wake; chat filtered by `assignment_no` | Yes |
| T3 | **Cafeteria leakage** | Cafeteria reads drop-off coordinates or customer position | Separate cafeteria view model with no such fields; server-side filtering of SSE events; tests assert absence in JSON and DOM | Yes |
| T4 | **Rider tracked off duty / home location exposure** | Rider starts from home off campus | Off-campus fixes clipped server-side; points not stored off campus; session only between accept and end; pause anytime | Yes |
| T5 | **Spoofed GPS** | Rider fakes position to look closer | Accepted: GPS is informational. Plausibility checks (speed > 15 m/s, accuracy, jumps) flag and drop fixes; manual-arrival flag recorded; **no money or completion depends on GPS** | Yes (checks), INV-1 always |
| T6 | **Injected fixes by another user** | Attacker posts locations to someone else's session | Session bound to `courier_id` and active job; conditional UPDATE includes `courier_id`; rate limit | Yes |
| T7 | **Stream ticket leakage** | Ticket in URL logged by proxy or browser history | 60 s expiry, `aud` `jeats:live`, single-use `jti` per process, order list inside the ticket; strip query strings from access logs (N13) | Yes |
| T8 | **Stream exhaustion (DoS)** | Many tabs or scripts open streams | One stream per tab; per-user cap of 5 concurrent streams (oldest gets `bye`); ticket rate limit; no DB connection held while idle; worker thread budget monitored | Yes |
| T9 | **Chat abuse / harassment** | Rider or customer sends abusive messages | Rate limits; report button with transcript; admin action (suspend) via existing admin tools; chat closes 30 min after end | Yes |
| T10 | **Sensitive data in chat** | Customer types handover code, card number, password | Server-side guard refuses (FR-CHAT-8); client warning; plain-text only | Yes |
| T11 | **XSS via chat or place names** | Message contains HTML/JS | React text rendering only; no `dangerouslySetInnerHTML` [CONFIRMED none today]; no auto-linking; CSP (section 6) | Yes |
| T12 | **Token theft via XSS** | Script reads JWT from localStorage/cookie | CSP now; `Secure` cookie now; HttpOnly migration (section 7) | CSP + Secure: yes. HttpOnly: Phase 7 |
| T13 | **Forged client IP bypasses rate limits** | Behind a proxy all users share one IP, or `X-Forwarded-For` is forged | `ProxyFix` with the exact hop count of the chosen host [D-9]; test that a forged header from outside is ignored (B7) | Yes |
| T14 | **Per-worker JWT secret** | Without `JWT_SECRET`, each gunicorn worker generates its own; tokens fail randomly or debug mode leaks | `DEBUG` default false; production refuses to start without a valid secret; cross-worker smoke test (B2) | Yes |
| T15 | **Phone number harvesting** | Customer scrapes rider phones by placing many orders | Phone shown only for active assignment; `rider_contact_user` 10/hour; access logged; reveal stops at delivery | Yes |
| T16 | **Location history misuse** | Admin or attacker browses riders' routes | No admin UI for raw points; access only through a reported problem, audited; 7-day deletion; points only on campus | Yes |
| T17 | **Database dumps on a laptop** | Untracked `backend/*.sql` dumps in the local repo folder could be committed or synced (N1) | Move them out of the repo folder today; add `*.sql` dumps pattern to `.gitignore` (excluding `database/migrations/`); treat as personal data | **Today** |
| T18 | **Mock data in production** | Dev trace player or mocks shipped | Production build check; `NEXT_PUBLIC_USE_MOCKS` assertion; ingestion only from authenticated rider (INV-6, UI spec §10.4) | Yes |
| T19 | **Background jobs not running** | Under gunicorn, `background.py`/`mailer.py` never start (B1), so abandoned jobs, cancellations and retention don't run | Separate processes; `/api/health/live` shows last pass; alert if > 5 min | Yes |

## 4. Authorization rules

`order_access(user, order)` [PROPOSED, `backend/order_access.py`]:

| Role | Returns that role when |
|---|---|
| customer | `orders.customer_id = user.id` |
| rider | a `courier_jobs` row for the order has `courier_id = user.id` and `status IN ('accepted','picked')` (current assignment). For **open-job previews** a separate function returns a reduced view (place name only), never via `order_access`. |
| cafeteria | `orders.vendor_id` = the user's vendor and the request is for a cafeteria view |
| admin | `role = admin` **and** the endpoint explicitly allows admin (tracking raw points and chat bodies don't, except via reported problem endpoints) |

The existing `_can_see` in `routes/orders.py:472-482` [CONFIRMED] lets any rider see any open-job order in full. The spec narrows the rider payload for open jobs (N3) without changing the existing role checks for customers and cafeterias.

The authorization matrix test (AT-AUTH-1) enumerates every new endpoint × {customer own, customer other, assigned rider, previous rider, other rider, own cafeteria, other cafeteria, admin, anonymous} × {before accept, accepted, picked, delivered, cancelled} and asserts status codes and the absence of forbidden fields.

## 5. Live stream protections

- Ticket JWT: `aud jeats:live`, `typ live-stream`, `sub`, `ver`, `oids`, `jti`, `exp` 60 s; signed with the main secret (consistent across workers after B2 fix).
- Stream re-validates user status, token version and per-order access on each wake; lost access ends that order's events.
- Per-user stream cap 5; per-process cap set from thread budget (e.g. 250 of 300 threads), above which new streams get `503` with `Retry-After`.
- No DB connection held while waiting (B3); each check borrows and returns a connection.
- Events are filtered per viewer role before serialization; tested.
- Access logs strip query strings on `/api/live` and `/api/notifications/stream`.

## 6. Transport, proxy and headers

- **HTTPS only** in production; HSTS `max-age=31536000; includeSubDomains` once the domain is stable.
- **ProxyFix** `x_for=N, x_proto=1, x_host=0` where N is the chosen host's real hop count [D-9]; `security.client_ip` then uses the corrected `remote_addr` [CONFIRMED today uses `remote_addr` without ProxyFix, `security.py:36-39`].
- **CORS:** exact frontend origin(s); no wildcard; credentials only when the HttpOnly migration starts.
- **Security headers** (Next.js `headers()` for pages, Flask `after_request` for the API):
  - `Content-Security-Policy` (draft, frontend):
    `default-src 'self'; script-src 'self' 'nonce-<n>'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' https://<api-host> https://<tiles-host>; worker-src 'self' blob:; child-src blob:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'`
    MapLibre needs `worker-src blob:` and `child-src blob:` [standard MapLibre CSP guidance; verify against the version used]. Start with `Content-Security-Policy-Report-Only` for one week, then enforce.
  - API: `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` (JSON only; the existing admin page CSP at `admin.py:272` [CONFIRMED] stays).
  - `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: geolocation=(self), camera=(), microphone=()`, `X-Frame-Options: DENY`.
- **Cookies now (Phase 0):** the JS-written `jeats-token` cookie gets `Secure; SameSite=Lax` in production (`lib/stores/auth.ts:15-20` currently sets `const secure = ""` [CONFIRMED]).

## 7. HttpOnly cookie migration plan (Phase 7)

Today the JWT lives in localStorage (`jeats-auth` persist) and a JS cookie, and API calls send `Authorization: Bearer` (`lib/api/client.ts`) [CONFIRMED]. Any XSS can read it. Plan:

1. **Same-site hosting:** serve the API on a subdomain of the frontend's registrable domain (e.g. `app.example` + `api.app.example`) so `SameSite=Lax` cookies work. If the hosts can't share a domain, use a Next.js rewrite proxy `/api/*` → backend so the cookie is first-party. [Depends on D-9]
2. **Backend issues the cookie:** login/refresh responses set `jeats_session` `HttpOnly; Secure; SameSite=Lax; Path=/api; Max-Age` = token lifetime. The JSON response keeps the token for one release (dual mode).
3. **Backend accepts both:** `require_auth` reads the `Authorization` header first, else the cookie. Token versioning and suspension checks unchanged.
4. **CSRF protection** for cookie-authenticated state-changing requests: double-submit token (`jeats_csrf` readable cookie + `X-CSRF-Token` header), plus `Origin` check against the allowed origin list. GET endpoints stay side-effect free.
5. **Frontend switch:** stop persisting the token in localStorage; `fetch` with `credentials: "include"`; keep a **non-sensitive** role/expiry cookie for Next middleware routing (N12) that contains no token.
6. **Stream:** ticket endpoint authenticates via cookie; the ticket stays in the query string (EventSource can't send headers) with the same short-lived protections.
7. **Logout** clears both cookies server-side and bumps token version where the existing logic does.
8. **Remove dual mode** after one release: the backend stops returning the token in JSON and stops reading `Authorization` from browsers (mobile/other clients, if any, keep Bearer).
9. **Tests:** XSS simulation can't read the token; CSRF without header refused; cross-origin `Origin` refused; existing auth tests pass in both modes.

## 8. Rate limits and abuse controls

Limits per API §9 (location posts 1/2 s burst 3; customer location 1/10 s; chat 10/min and 150/day; rider contact 10/hour; tickets 60/10 min; drop-off resolve 30/10 min; reports 5/hour). In-memory buckets are per process (acceptable for high-frequency location posts; worst case doubles with 2 workers); DB buckets for everything with abuse value. All limits configurable in `config.RATE_LIMITS` [CONFIRMED structure exists, `config.py:90-104`].

## 9. Consent and notices

- **Rider consent:** pre-start explanation (UI spec §8.2); acceptance stored with `consent_version` on the session and `tracking_consent_version` setting (DB 023). Version bump → riders see it again (`stale_consent` error until accepted).
- **Customer location sharing:** explicit per order, with duration; explanation text "Only your rider sees this, and only during this delivery."
- **Privacy notice update:** what is collected (rider position on campus during deliveries, customer shared position, chat, phone), purposes, who sees it, retention (section 10), how to request deletion, contact. Check Sri Lanka's Personal Data Protection Act No. 9 of 2022 obligations with the university [cannot be verified here].
- **Rider choice** [D-1]: recommended optional per delivery; the customer sees "live location unavailable" rather than a fake.

## 10. Retention and deletion

| Data | Retention | Mechanism |
|---|---|---|
| Live position fields on the session | Until session end | Set NULL at end |
| Customer shared position | Until window ends or session ends | Set NULL |
| `tracking_points` (on campus only) | 7 days after session end [D-10] | Batched delete by `background.py` |
| Chat bodies | 30 days after delivery/cancel [D-10] | Body NULL + `purged_at` |
| Reported conversation transcript | Kept with the delivery problem until resolved + 90 days | Problem record |
| Tracking summary (no coordinates) | With the order | Kept |
| Access logs | ≤ 14 days, query strings stripped | Hosting |
| Backups | ≤ 14 days | Hosting setting |

**Account deletion:** existing account deletion flow (if any) extends to: delete chat bodies authored by the user, null phone, end active sessions; tracking summaries keep anonymized ids for finance integrity (money records are never deleted, INV-4).

Retention jobs depend on B1 being fixed (background process running); `/api/health/live` exposes the last retention run.

## 11. Logging and audit

- `log_event` [existing pattern] for: rider contact reveal, tracking start/stop/pause, release, report, admin access to points or chat via a problem.
- Never log coordinates at INFO; never log chat bodies, phone numbers in full (mask to last 3 digits), tickets or tokens.
- Admin access to reported chats/points writes an audit row (who, when, which order, reason).

## 12. Incident response

1. **Detect:** health alerts (background last pass, stream errors, rejected-fix spikes), user reports.
2. **Contain:** feature flags `TRACKING_ENABLED`, `CHAT_ENABLED`, `LIVE_STREAM_ENABLED` (server-side settings) turn features off without a deploy; ordering, payment and delivery keep working because they don't depend on tracking (INV-1).
3. **Revoke:** bump token version for affected users; rotate `JWT_SECRET` (logs everyone out) if keys are suspected.
4. **Purge:** run retention immediately for affected data.
5. **Notify:** affected users and the university contact as required by law.

## 13. Pre-launch security checklist

- [ ] N1 dumps moved out of the repo folder; `.gitignore` updated.
- [ ] `DEBUG` false; startup refuses missing/weak secret; cross-worker token test passes.
- [ ] ProxyFix configured for the host; forged-header test passes.
- [ ] Secure cookie flag in production; CSP report-only then enforced; headers present.
- [ ] Authorization matrix test (AT-AUTH-1) green.
- [ ] Cafeteria payloads checked for forbidden fields (AT-SEC-3).
- [ ] Off-campus clipping test (AT-GPS-6) green.
- [ ] Chat sensitive-content tests green.
- [ ] Access logs strip query strings.
- [ ] Retention job verified on staging.
- [ ] Feature flags tested (turn off tracking during an active delivery; delivery completes normally).
- [ ] Privacy notice updated and rider consent text approved.
