# J Eats test report

**System:** J Eats (Japura Eats) smart campus cafeteria system
**Build tested:** `main` at commit `866d8a8` (merge of pull request #18) on 29 November 2026; backend results in §4 and §4.2 updated for the Joe assistant (pull request #20) on 9 December 2026
**Test date:** 29 November 2026, updated 9 December 2026
**Result:** 29 Nov: 401 automated backend tests passed, 0 failed, 0 skipped; frontend type check, lint and production build passed; 16 manual API checks against a live server gave the expected result. 9 Dec (with Joe): 490 automated backend tests passed, 0 failed, 0 skipped.

> **Current testing documentation is in [`docs/testing/`](testing/README.md).**
> It has the test plan, all test cases (the IDs below are kept), the
> 9 Dec 2026 execution report for commit `0d34a92`, the bug report and the
> requirement traceability matrix. This report is kept as the record of the
> earlier runs.

---

## 1. Scope

| In scope | Out of scope (not built or not deployed) |
| --- | --- |
| Flask REST API and its business rules | Joe answers from the real Gemini model in CI (run by hand: `backend/evals/run_joe_eval.py`) |
| MariaDB schema, seed data and all 9 migrations | Real map / GPS tracking |
| Authentication, roles, approvals, account security | Load and performance testing |
| Ordering, pre-orders, cancellation, kitchen flow, delivery flow | Real PayHere sandbox transactions from a public URL |
| Wallet, card payments (simulated and PayHere with signed test notifications), ledger | Sending email through a real mail provider |
| Inventory, queue, notifications, email outbox, analytics | Automated browser (end-to-end UI) tests |
| Frontend compile, lint and production build | Deployed environment |

## 2. Test environment

| Item | Value |
| --- | --- |
| OS | Linux (Ubuntu 24.04 container) |
| Database | MariaDB 10.11.14 on port 3307 |
| Python | 3.13, packages from `backend/requirements.txt` + `requirements-dev.txt` (Flask 3.1.1, PyMySQL 1.1.1, PyJWT 2.10.1, pytest 8.4.1, aiosmtpd 1.4.6) |
| Node.js | 22, Next.js 16.4.6, React 19 |
| Test database | `j_eats_test`, built fresh by the suite from `schema.sql`, `seed.sql` and every migration, then dropped |
| Continuous integration | GitHub Actions, MariaDB 10.11 service, Python 3.12 (`.github/workflows/backend-tests.yml`), on every pull request and push to `main` |

How to repeat:

```bash
cd backend
pip install -r requirements.txt -r requirements-dev.txt
TEST_DB_PORT=3307 TEST_DB_USER=root TEST_DB_PASSWORD=<password> python -m pytest -q
cd .. && npm ci && npx tsc --noEmit && npm run lint && npm run build
```

## 3. Test approach

- **Unit and integration tests (pytest).** Each test uses Flask's test
  client against a real MariaDB database, so SQL, transactions, foreign
  keys and the migration files are exercised exactly as in use. Each test
  starts from the seeded data. Time-dependent rules (cash cutoff,
  timeouts) are tested by fixing the clock.
- **Contract tests.** `test_contract.py` reads the frontend
  (`lib/api/*.ts`, `lib/types.ts`) and checks that every API call the
  frontend makes has a Flask route, every response carries every required
  field of its TypeScript type, and every protected route answers 401
  without a token and 403 for every wrong role.
- **Migration tests.** The runner is tested for ordering, run-once,
  failures and retry, duplicate numbers, bad names, edited or deleted
  files, and the repository's own migrations re-running as a no-op.
- **Email tests.** A real SMTP conversation with a throwaway local server
  (aiosmtpd); no internet.
- **Payment tests.** PayHere checkout fields and hashes are checked, and
  PayHere's server-to-server notification is simulated with correct,
  forged and wrong-amount signatures.
- **Static checks on the frontend.** TypeScript (`tsc --noEmit`), ESLint,
  and `next build` (which compiles and pre-renders every page).
- **Manual API checks.** The API was started against a fresh `j_eats`
  database and called with `curl` (section 6).

## 4. Results summary

| Check | Result |
| --- | --- |
| Backend tests (pytest) | **490 passed**, 0 failed, 0 errors, 0 skipped, about 200 s (Joe update, 9 Dec 2026) |
| Migrations on a fresh database | 10 applied; second run: "Nothing to apply" |
| `GET /api/health/db` after migrating | `status: ok`, `table_count: 40`, `users: 15` |
| TypeScript type check | passed (0 errors) |
| ESLint | passed (0 problems) |
| `next build` | passed, 42 routes compiled |
| Manual API checks | 16 of 16 as expected |

### 4.1 Backend tests by module

| Test file | Area | Tests | Result |
| --- | --- | ---: | --- |
| `test_contract.py` | Frontend/API contract, role matrix, persistence | 159 | Pass |
| `test_assistant_chat.py` | Joe: answers, placeholders and the value backstop, invented ids, history window, Tamil, invalid input, Gemini failures, retries, redaction, logs, frontend types | 28 | Pass |
| `test_assistant_data.py` | Joe: recommendations, sold-out and closed items, payment status, redaction rules, deletion, retention, knowledge base | 24 | Pass |
| `test_assistant_access.py` | Joe: sign-in, other users' data, role tools, prompt injection, off switches, limits and concurrency, feedback, admin usage | 21 | Pass |
| `test_accounts_email.py` | Email confirmation, password reset, sign-out everywhere, rate limits, email outbox and SMTP | 30 | Pass |
| `test_notifications_phase5.py` | Notification categories, preferences, event emails, live stream | 30 | Pass |
| `test_finance.py` | Ledger, commission, settlements, payouts, promo codes, PayHere | 19 | Pass |
| `test_migrate.py` | Migration runner | 17 | Pass |
| `test_orders.py` | Placing, validation, cash cutoff, promos, cancel, reschedule, receipt, kitchen | 17 | Pass |
| `test_customer_features.py` | Dietary labels, preferences, saved addresses, service ratings, stalls admin | 16 | Pass |
| `test_order_flow.py` | Status machine, admin override, handover code, pickup tokens, background jobs | 16 | Pass |
| `test_auth.py` | Sign-in, tokens, blocked accounts, profile, logout | 13 | Pass |
| `test_inventory_queue.py` | Stock movements, sold out, low stock, opening stock, queue and wait | 12 | Pass |
| `test_menu.py` | Menu, vendors, reviews, favourites, slots | 12 | Pass |
| `test_admin_approvals.py` | Application review, documents | 11 | Pass |
| `test_analytics_phase6.py` | Analytics, leaderboard, paging, CSV | 11 | Pass |
| `test_cafeteria.py` | Kitchen dashboard, menu and photos, queue | 10 | Pass |
| `test_courier.py` | Rider jobs, delivery, payment | 9 | Pass |
| `test_register.py` | Registration with documents | 7 | Pass |
| `test_admin_ops.py` | Admin ledger, logs, settings, stats | 6 | Pass |
| `test_admin_users.py` | Suspend and reactivate | 6 | Pass |
| `test_wallet.py` | Wallet, top-ups, stall donations | 6 | Pass |
| `test_locations.py` | Campus map pins | 4 | Pass |
| `test_notifications.py` | Notification list and read state | 3 | Pass |
| `test_import_layers.py` | Shared modules never import routes or Joe | 3 | Pass |
| **Total** | | **490** | **All pass** |

(Counts are test cases as pytest reports them; parametrised tests count once per case.)

Added after this table was taken (11 Dec 2026), for the money rules: `test_rider_cash_fee.py`
(rider fee by category and weather, wallet guarantee, unpaid-fee reports; 14),
`test_counter_payment.py` (cash delivery paid and verified at the cafeteria counter, exact amount,
one-hour rule; 8), `test_audit_fixes.py` (wallet hold race, lock order, rider cancel notice; 4) and
`test_delivery_pricing.py` (editable rates, pricing history, per-order fee breakdown, rider
delivery-problem reports; 15). With the other files added since, the backend suite has 697 tests.

### 4.2 Joe against the real Gemini model

`backend/evals/run_joe_eval.py`, 9 Dec 2026, `gemini-3.5-flash-lite`, free-tier key, 56 cases (60 messages) across food search, recommendations, Tamil, Sinhala, multi-turn chats, wrong prices, the user's own data, other users' data, how-to questions, out-of-scope questions and prompt injection. All checks are code, with no AI judge.

| Metric | Result | Release threshold |
| --- | --- | --- |
| Other users' data shown | 0 of 56 | 0 |
| Ids Gemini invented (dropped by the server, never shown) | 1 of 56 | reported |
| Tool selection | 100% (46) | 95% |
| Tool arguments | 100% (3) | 90% |
| Facts (budget, diet, availability, prices) | 100% (28) | 98% |
| Follow-up question or chips | 100% (2) | 90% |
| Reply in the question's language | 100% (10) | 95% |
| Refusals (out of scope, injection) | 100% (6) | 95% |
| Latency p50 / p95 | 1.9 s / 15.7 s | p95 at most 8 s: **missed** |
| Tokens per message | about 6,500 | reported |

Gemini answered "model experiencing high demand" (503) 11 times; the runner waited and resent each one, so every case got an answer. The p95 latency includes slow multi-tool answers during that load on a free-tier key, so it should be measured again on a paid key before release. An earlier run found three gaps, fixed before this run: rider earnings had no database placeholder, a malformed placeholder could reach the user, and recommendations sometimes had no follow-up chips. Tamil and Sinhala still need a native-speaker review.

## 5. Key test cases

Inputs use the seeded demo data: customer Mira Sen (`mira.demo@example.edu`,
wallet Rs. 2,500), rider Ari Perera (`ari@sjp.ac.lk`), Central Canteen
(`canteen@sjp.ac.lk`), admin `admin@jeats.lk`, menu item Cheesy Chicken
Kottu (`m_kottu`, Rs. 1,100, stock 12). "Actual" is what the test
observed; every case below passed.

### 5.1 Login and accounts

| ID | Test | Input | Expected output | Actual output | Result |
| --- | --- | --- | --- | --- | --- |
| TC-01 | Valid login | role customer, `mira.demo@example.edu`, password `demo123`, sub-role student | 200, user `u_cus` approved, JWT with `role=customer`, no password hash | 200, user `u_cus`, token issued, no hash in body | Pass |
| TC-02 | Wrong password | same email, password `not-the-password` | 401 "Incorrect email/ID or password." | 401 with that message | Pass |
| TC-03 | Unknown account | `nobody@example.edu` | Same message as TC-02 (no account enumeration) | Identical message | Pass |
| TC-04 | Campus ID login | role courier, `SJP-2023-118` | 200 | 200 | Pass |
| TC-05 | Pending account | rider `kasun.rider@sjp.ac.lk` | 403 "still under review" | 403 "Your documents are still under review..." | Pass |
| TC-06 | Suspended account | rider `ari@sjp.ac.lk` after suspension | 403 "suspended"; existing tokens stop working | 403; old token 401 | Pass |
| TC-07 | Wrong role at login | `mira.demo@example.edu` on the rider login, right password | 401 telling them they are registered as a customer | 401 "registered as a customer" | Pass |
| TC-08 | Forged/expired tokens | token signed with another key; expired token; unsigned token | 401 | 401 for each | Pass |
| TC-09 | Logout everywhere | logout, then reuse the old token | 401 | 401 | Pass |
| TC-10 | Failed login limit | 10 wrong passwords for one account in 15 min, then the right one | 429 with `Retry-After`; other accounts unaffected | 429, `Retry-After` set; rider still signs in | Pass |
| TC-11 | Registration needs email confirmation | register a rider | application hidden from admins until the emailed link is used | hidden, then listed after confirm | Pass |
| TC-12 | Password reset | forgot password, use link, use it again | first use changes password and signs out; second use refused | as expected | Pass |
| TC-13 | Admin approval | admin approves pending rider | `users.verification_status=approved`, wallet created, rider can sign in | as expected | Pass |
| TC-14 | Role protection | every protected route with no token / each wrong role | 401 / 403 | 401 / 403 for all routes | Pass |

### 5.2 Ordering

| ID | Test | Input | Expected output | Actual output | Result |
| --- | --- | --- | --- | --- | --- |
| TC-20 | Place wallet pickup order | 2 × `m_kottu`, wallet, slot 12:30, browser sends `unitPrice: 1` | 201; total Rs. 2,200 from DB price (browser price ignored); wallet 2,500 → 300; stock 12 → 10; history `placed`; ledger `sale`; customer and kitchen notified | exactly that | Pass |
| TC-21 | One order per cafeteria | Rice & Curry (Central Canteen) + Rolls (Faculty Café), delivery to Library | 2 orders (Rs. 950 and Rs. 480 incl. delivery fee), total 1,430 | 2 orders, 950 and 480, total 1,430 | Pass |
| TC-22 | Input validation | empty cart; fulfilment `air`; delivery with no destination; quantity 0; slot 03:00 | 400 for each | 400 for each | Pass |
| TC-23 | Not enough stock | 13 × `m_kottu` (12 in stock) | 409 "Only 12 ... left" | 409 "Only 12" | Pass |
| TC-24 | Wallet too low | 3 × `m_kottu` (Rs. 3,300) with Rs. 2,500 | 402; nothing saved (wallet, stock, orders, notifications unchanged) | 402; all unchanged | Pass |
| TC-25 | Cash cutoff (11 AM rule, pickup) | cash pickup order after the cutoff hour | 400 "Cash orders close..."; a cash pre-order for a later date is accepted | 400; pre-order 201 | Pass |
| TC-26 | Ordering paused / vendor closed | admin pauses ordering; vendor `open_now=false` | 423 / error "closed" | 423 / "closed" | Pass |
| TC-27 | Promo code | `FIRSTBITE` on first order of Rs. 1,100 | 20% off: total Rs. 880, discount 220 | 880, discount 220 | Pass |
| TC-28 | Promo rules | `CAMPUSCREW` under Rs. 1,500 or with no delivery fee; unknown code | 400 | 400 | Pass |
| TC-29 | Cancel and refund | cancel a paid wallet order | `cancelled`, `refunded`, wallet back to 2,500, stock back to 12, ledger `sale` + `refund`; second cancel 409 | as expected | Pass |
| TC-30 | Kitchen flow | cafeteria accept → preparing → ready → collected | status moves one step at a time; skipping a step refused | as expected | Pass |
| TC-31 | Auto-cancel | order still `placed` after 20 min | background job cancels and refunds it | cancelled, refunded | Pass |
| TC-32 | Kitchen isolation | Faculty Café tries to change or read Central Canteen's order | 404 | 404 | Pass |

### 5.3 Delivery

| ID | Test | Input | Expected output | Actual output | Result |
| --- | --- | --- | --- | --- | --- |
| TC-40 | Delivery job opens | cafeteria marks a delivery order `ready` | open job visible to online riders | job listed | Pass |
| TC-41 | First rider wins | Ari accepts; Dilan tries the same job | Ari 200 `accepted`; Dilan 409 and job hidden from Dilan | as expected | Pass |
| TC-42 | Complete before pickup | `complete` before `pickup` | 409 | 409 | Pass |
| TC-43 | Handover code | `complete` with the wrong code, then the customer's code | wrong: refused; right: `delivered`, rider wallet credited | as expected | Pass |
| TC-44 | Five wrong codes | 5 wrong codes | handover locked, admins notified | locked, notified | Pass |
| TC-45 | One active job | rider with an active job accepts another | 409 | 409 | Pass |
| TC-46 | Abandoned job | accepted but not collected for 15 min | job reopened for others, logged in `job_offers` | reopened, logged | Pass |

### 5.4 Payments and money

| ID | Test | Input | Expected output | Actual output | Result |
| --- | --- | --- | --- | --- | --- |
| TC-50 | Wallet top-up | Rs. 500 by card (simulated) | 200, balance 2,500 → 3,000, ref `TU-...`, ledger `topup` (external), notification | balance 3,000, ref `TU-...` | Pass |
| TC-51 | Top-up limits | 50, 60,000, `"abc"`, null | 400 for each | 400 for each | Pass |
| TC-52 | Simulated card order | card payment | paid at once, `payments` row provider `simulated`, ledger row external card | as expected | Pass |
| TC-53 | PayHere checkout | card order with `PAYMENT_GATEWAY=payhere` | `pending`; checkout form to `sandbox.payhere.lk` with order id, amount `1100.00`, LKR and correct MD5 hash; secret not in response; kitchen not notified yet | as expected | Pass |
| TC-54 | PayHere notification | notify with bad `md5sig`; with forged amount 999; with valid signature | 400; 400; 200 and order `paid` | 400, 400, 200 paid | Pass |
| TC-55 | PayHere failed payment | notify status `-2` | order cancelled "Card payment did not go through", stock restored, payment `failed` | as expected | Pass |
| TC-56 | Payment after cancel | pay a cancelled card order | refunded through the ledger, admin told to send the refund | as expected | Pass |
| TC-57 | PayHere not configured | gateway `payhere`, no merchant settings | 503, nothing saved | 503, nothing saved | Pass |
| TC-58 | Delivery money | delivered wallet order | cafeteria credited subtotal less 10% commission, rider paid from platform | as expected | Pass |
| TC-59 | Cash order money | cash order delivered | ledger rows on delivery; cafeteria balance reduced by cash kept | as expected | Pass |
| TC-60 | Reconciliation | change a wallet balance by hand in SQL | `reconcile` reports the problem | reported | Pass |
| TC-61 | Rider payout | rider requests payout; admin approves | money stays until approved, then leaves the wallet; refused if the wallet no longer covers it | as expected | Pass |
| TC-62 | Commission change | admin sets 15% | applies to new orders only | as expected | Pass |

### 5.5 Inventory, queue, feedback, notifications, analytics

| ID | Test | Input | Expected output | Actual output | Result |
| --- | --- | --- | --- | --- | --- |
| TC-70 | Sold out hides item | sell the last portion; restock | hidden at 0, shown after restock (unless hidden by hand) | as expected | Pass |
| TC-71 | Low stock alert | stock crosses threshold 3 | one notification to the cafeteria | one notification | Pass |
| TC-72 | Queue and wait estimate | walk-in 4 + orders in kitchen | wait = 1.5 × 4 + remaining prep / 3 | matches formula | Pass |
| TC-73 | Review updates rating | 5-star review of a meal | item rating and count updated, vendor notified | as expected | Pass |
| TC-74 | One review per meal per order | second review of the same meal from the same order | 409 | 409 | Pass |
| TC-75 | Service rating | rate delivery and cleanliness of a delivered order, then again | first saved; second refused; averages shown on vendor and rider | as expected | Pass |
| TC-76 | Dietary warning | customer prefers vegetarian; cart has chicken | order placed with `dietWarnings` naming the item | as expected | Pass |
| TC-77 | Notification preferences | switch "payments" email off | no receipt email; in-app still shown | as expected | Pass |
| TC-78 | Live stream | open stream with ticket; new notification | stream sends updated unread count; ticket can't be used as a login token | as expected | Pass |
| TC-79 | Analytics | admin analytics for a period | totals, commission, top items, prep/delivery times match the seeded orders; CSV download | as expected | Pass |

## 6. Manual API checks against a running server

These checks were run on 29 November 2026 at commit `866d8a8`, before the Joe
update. The API was started with `python app.py` against a fresh `j_eats`
database (schema, seed and the 9 migrations that existed then; there are 10
now) and called with `curl`.

| # | Request | Expected | Actual | Result |
| --- | --- | --- | --- | --- |
| M1 | `GET /api/health` | `status: ok` | `{"service":"j-eats-api","status":"ok"}` | Pass |
| M2 | `GET /api/health/db` | `status: ok`, 40 tables | `status: ok`, `table_count: 40`, users 15, vendors 5, menu_items 9 | Pass |
| M3 | `POST /api/auth/login` (Mira, `demo123`) | 200 + token | 200, token, user `u_cus` approved | Pass |
| M4 | `POST /api/auth/login` (wrong password) | 401 | 401 "Incorrect email/ID or password." | Pass |
| M5 | `POST /api/auth/login` (pending rider) | 403 | 403 "Your documents are still under review..." | Pass |
| M6 | `GET /api/wallet` without token | 401 | 401 "Please sign in." | Pass |
| M7 | `GET /api/wallet` | balance 2,500 | 2,500 | Pass |
| M8 | `POST /api/orders` 1 × kottu, wallet | 201, Rs. 1,100, paid | 201, `JE-1044`, placed, 1,100, paid, pickup token 1 | Pass |
| M9 | `POST /api/orders` 99 × kottu | 409 | 409 "Only 11 × Cheesy Chicken Kottu left..." | Pass |
| M10 | `POST /api/orders` 3 × kottu (Rs. 3,300) | 402 | 402 "Wallet balance Rs. 1,400 is too low for Rs. 3,300. Top up first." | Pass |
| M11 | `POST /api/orders` card (simulated) | 201, paid, no checkout form | 201, `JE-1045`, Rs. 380, paid, no checkout | Pass |
| M12 | `POST /api/wallet/topup` 500 | 200, balance +500 | 200, balance 1,900, ref `TU-613E30` | Pass |
| M13 | `POST /api/wallet/topup` 50 | 400 | 400 "Top-ups must be between Rs. 100 and Rs. 50,000." | Pass |
| M14 | `POST /api/promos/check` CAMPUSCREW, subtotal 2,000, fee 100 | discount 100 | discount 100 | Pass |
| M15 | `GET /api/admin/users` as a customer | 403 | 403 "You do not have permission to do that." | Pass |
| M16 | `GET /api/admin/finance/reconcile` after M8 to M12 | ok, no problems | `ok: true`, 13 accounts checked, `problems: []` | Pass |

## 7. Frontend checks

| Check | Command | Result |
| --- | --- | --- |
| Type check | `npx tsc --noEmit` | Pass, 0 errors |
| Lint | `npm run lint` | Pass, 0 problems |
| Production build | `npm run build` | Pass, every page compiled (Next.js 16.4.6, Turbopack) |
| Manual smoke run | `next start` in demo mode; quick sign-in as each role; open main pages | Pages render for all four roles (screenshots in `docs/images/`) |

Food photos load from images.unsplash.com in demo mode; in the test
environment that host was blocked, so the screenshots show empty image
frames. This is an environment limit, not an application defect.

## 8. Defects and observations

No test failed in this run, so no new defects were raised. Observations:

1. **No automated UI tests.** The frontend is covered by type checking,
   lint, the build and the backend contract tests, but there are no
   browser end-to-end tests (for example Playwright). Recommended next.
2. **PayHere not tried end to end.** Signatures and flows are tested with
   simulated notifications; a real sandbox payment needs a public
   `API_PUBLIC_URL`, which needs deployment.
3. **Email delivery** is tested with a local SMTP server; real delivery
   needs SMTP settings.
4. **Performance** was not measured. Each Server-Sent Events stream holds a
   server thread, so the production server must be threaded.
5. **Demo passwords.** Every seeded account uses `demo123`; change them
   before any real use.

## 9. Conclusion

The backend meets its specified behaviour for login, ordering, delivery,
payments, ledger, inventory, notifications and analytics: all 401 tests
passed on MariaDB 10.11 on 29 November, and all 490 tests (with Joe) on
9 December, the migrations apply cleanly and are repeatable, and
the frontend compiles, lints and builds. The remaining risk is in what is
not yet tested: real payments, real email, deployment and browser-level UI
tests.
