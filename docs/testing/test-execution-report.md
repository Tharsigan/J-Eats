# J-Eats test execution report

**System:** J-Eats (Japura Eats), Smart Campus Cafeteria System with Peer-to-Peer Delivery
**Software version:** `main` at commit `0d34a92` (`0d34a92093df36eb8db155e53c3832f803ac5dfb`, merge of pull request #20, Joe AI assistant), package version `0.1.0`
**Testing date:** 9 December 2026
**Prepared by:** QA audit (Claude Code, on request of the project owner)
**Related:** [test plan](test-plan.md), [test cases](test-cases.md), [bug report](bug-report.md), [traceability matrix](requirement-traceability-matrix.md), [evidence](test-evidence/README.md)

> Only results that were actually executed in this cycle are reported as
> PASS. Earlier results (29 November 2026 manual checks, the 9 December Joe
> real-model evaluation) are quoted as history and marked as such.

---

## 1. Testing environment

| Item | Value |
| --- | --- |
| Operating system | Linux (Ubuntu 24.04 container) |
| Database | MariaDB 10.11.14 on 127.0.0.1:3307 (same major version as CI) |
| Python | 3.13.18, packages pinned in `backend/requirements.txt` and `requirements-dev.txt` (Flask 3.1.1, PyMySQL 1.1.1, PyJWT 2.10.1, pytest 8.4.1, aiosmtpd 1.4.6, google-genai 3.8.0) |
| Node.js | 22.23.5; frontend dependencies installed with `npm ci` from `package-lock.json` (Next.js 16.4.6, React 19, TypeScript 5.9) |
| Test database | `j_eats_test`, built and dropped by the pytest fixtures |
| External services | None called. Gemini faked; SMTP local (aiosmtpd); PayHere simulated |
| CI cross-check | GitHub Actions workflow `Backend tests` on push to `main` at `0d34a92`: **success** (9 Dec 2026, 12:18 UTC) |

## 2. What was executed

| # | Check | Command | Result | Evidence |
| --- | --- | --- | --- | --- |
| 1 | Backend automated tests | `python -m pytest -q -rs --junitxml=pytest-report.xml` (in `backend/`) | **490 passed, 0 failed, 0 errors, 0 skipped**, 202.8 s | `test-evidence/2026-12-09/pytest-report.xml`, `pytest-output.log` |
| 2 | TypeScript type check | `npx tsc --noEmit` | **Pass** (exit 0, no errors) | `test-evidence/2026-12-09/frontend-checks.log` |
| 3 | ESLint | `npm run lint` | **Pass** (exit 0, no problems) | same |
| 4 | Production build | `npm run build` | **Pass** (exit 0); 42 routes compiled, 41 static pages generated | same |

Database migrations are exercised inside check 1: every test builds the
database from `schema.sql`, `seed.sql` and all 10 migrations, and
`test_migrate.py` (17 cases) checks the runner, including that re-running the
repository's migrations does nothing.

**Not executed in this cycle:**

| Check | Reason |
| --- | --- |
| Manual API checks M1 to M16 | Not re-run; last recorded run 29 Nov 2026 at `866d8a8`, all 16 as expected (`docs/test-report.md` §6) |
| Manual UI smoke run (TC-189) | Not re-run; last recorded 29 Nov 2026 |
| Joe real-model evaluation (TC-158) | Needs a real Gemini API key. Last reported run 9 Dec 2026 (`docs/test-report.md` §4.2) |
| Shopping cart, usability, compatibility, performance, dependency scanning | No tests exist yet; cases designed as NOT TESTED |

## 3. Backend results by test file

| Test file | Tests | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: | ---: |
| `test_contract.py` | 159 | 159 | 0 | 0 |
| `test_accounts_email.py` | 30 | 30 | 0 | 0 |
| `test_notifications_phase5.py` | 30 | 30 | 0 | 0 |
| `test_assistant_chat.py` | 28 | 28 | 0 | 0 |
| `test_assistant_data.py` | 24 | 24 | 0 | 0 |
| `test_assistant_access.py` | 21 | 21 | 0 | 0 |
| `test_finance.py` | 19 | 19 | 0 | 0 |
| `test_migrate.py` | 17 | 17 | 0 | 0 |
| `test_orders.py` | 17 | 17 | 0 | 0 |
| `test_customer_features.py` | 16 | 16 | 0 | 0 |
| `test_order_flow.py` | 16 | 16 | 0 | 0 |
| `test_auth.py` | 13 | 13 | 0 | 0 |
| `test_inventory_queue.py` | 12 | 12 | 0 | 0 |
| `test_menu.py` | 12 | 12 | 0 | 0 |
| `test_admin_approvals.py` | 11 | 11 | 0 | 0 |
| `test_analytics_phase6.py` | 11 | 11 | 0 | 0 |
| `test_cafeteria.py` | 10 | 10 | 0 | 0 |
| `test_courier.py` | 9 | 9 | 0 | 0 |
| `test_register.py` | 7 | 7 | 0 | 0 |
| `test_admin_ops.py` | 6 | 6 | 0 | 0 |
| `test_admin_users.py` | 6 | 6 | 0 | 0 |
| `test_wallet.py` | 6 | 6 | 0 | 0 |
| `test_locations.py` | 4 | 4 | 0 | 0 |
| `test_notifications.py` | 3 | 3 | 0 | 0 |
| `test_import_layers.py` | 3 | 3 | 0 | 0 |
| **Total** | **490** | **490** | **0** | **0** |

These counts match the per-file counts published in `docs/test-report.md`
§4.1, so that table is confirmed for this commit.

## 4. Test case results

Counted from [test-cases.md](test-cases.md). A case is PASS only when every
automated check that backs it passed in this run.

| Module | Total | PASS | FAIL | BLOCKED | NOT TESTED |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1. User Registration | 7 | 7 | 0 | 0 | 0 |
| 2. Authentication and Authorization | 18 | 15 | 0 | 0 | 3 |
| 3. Customer Management | 7 | 7 | 0 | 0 | 0 |
| 4. Cafeteria Management | 7 | 7 | 0 | 0 | 0 |
| 5. Menu Management | 10 | 10 | 0 | 0 | 0 |
| 6. Shopping Cart | 4 | 0 | 0 | 0 | 4 |
| 7. Order Management | 22 | 18 | 0 | 0 | 4 |
| 8. Payment and Wallet | 21 | 16 | 0 | 0 | 5 |
| 9. Courier Management | 7 | 7 | 0 | 0 | 0 |
| 10. Peer-to-Peer Delivery | 8 | 7 | 0 | 0 | 1 |
| 11. Notifications | 8 | 8 | 0 | 0 | 0 |
| 12. AI Assistant (Joe) | 27 | 25 | 0 | 0 | 2 |
| 13. Admin Dashboard | 9 | 9 | 0 | 0 | 0 |
| 14. Reports and Analytics | 6 | 6 | 0 | 0 | 0 |
| 15. Security and Access Control | 8 | 5 | 0 | 0 | 3 |
| 16. Platform, Build and Non-Functional | 14 | 7 | 0 | 0 | 7 |
| **Total** | **183** | **154** | **0** | **0** | **29** |

Of the 29 NOT TESTED cases: 16 are the manual API checks M1 to M16 (passed on
29 Nov, not repeated), 1 is the manual UI smoke run, 1 is the Joe real-model
evaluation, and 11 have no test yet (shopping cart ×4, Tamil/Sinhala review,
location matching, dependency scan, responsive layout, themes,
cross-browser, performance).

## 5. Requirement coverage

From the [traceability matrix](requirement-traceability-matrix.md), 69
proposed requirement IDs: 51 tested, 13 partly tested, 4 not tested
(shopping cart, responsive layout, themes, performance) and 1 with no
coverage (parameterised SQL).

## 6. Defect summary

No test failed in this cycle, so no new product defect was found by testing.
The [bug report](bug-report.md) lists five verified issues:

| ID | Title | Severity | Status |
| --- | --- | --- | --- |
| BUG-01 | `docs/test-report.md` gives contradictory results (401 vs 490 tests, 9 vs 10 migrations) | Low | Fixed in this change |
| BUG-02 | `README.md` and `docs/project-report.md` still report 401 tests | Low | Fixed in this change |
| BUG-03 | `docs/README.md` index does not list `joe-assistant.md` | Low | Fixed in this change |
| BUG-04 | Joe p95 latency 15.7 s against an 8 s release threshold | Medium | Open (reported, not re-verified) |
| BUG-05 | `docs/project-report.md` size table and conclusion predate the Joe update | Low | Open (test counts fixed) |

## 7. Dependencies that affect test results

| Dependency | Effect if missing |
| --- | --- |
| MariaDB/MySQL server (`TEST_DB_*`, default 127.0.0.1:3307, root, empty password) | `conftest.py` **skips the whole suite**. Locally that looks like a green run with 490 skipped. CI fails the build on any skip, so CI is safe |
| `aiosmtpd` | `test_smtp_delivery_to_a_local_mail_server` is skipped |
| `SMTP_HOST` set in the environment | `test_without_smtp_settings_emails_go_to_the_log` is skipped |
| Gemini API | Not needed: Joe tests use a scripted fake and block real calls. The evaluation script needs a real key |
| Frontend source (`lib/api/*.ts`, `lib/types.ts`) | Read by `test_contract.py`; a frontend type change can fail backend tests |
| Python 3.11 or newer | Required by `google-genai` |

## 8. Overall assessment

The backend is in a **good, verified state** at commit `0d34a92`: all 490
automated tests pass against MariaDB 10.11, the 10 migrations apply and
re-run cleanly, and the frontend type-checks, lints and builds. The result
matches the CI run on the same commit.

The remaining risk is in what the automated suite does not reach:

1. **Frontend behaviour** (cart, pages, role journeys) has no automated
   tests, and the frontend checks are not run in CI.
2. **Real integrations** (PayHere sandbox, real SMTP, the real Gemini model)
   are simulated in tests; the Joe latency target was missed in the last
   real-model run.
3. **Non-functional qualities** (performance, cross-browser, responsive
   layout, accessibility) have not been tested.

**Recommendation:** suitable for demonstration and academic assessment.
Before any real use, close the gaps in section 4 of the
[test plan](test-plan.md) exit criteria, starting with frontend CI checks and
end-to-end tests of the four role journeys.

---

## 13 December 2026 run (system audit branch)

**Software version:** branch `claude/project-thread-0saqf9`, from `main` at `24ff0ad`.
**Environment:** Linux container, MariaDB 10.11.14 on 127.0.0.1:3307, Python 3.13.18, Node.js 22.23.5.
Only results that were actually run are listed.

| Check | Command | Result |
| --- | --- | --- |
| Baseline backend suite at `24ff0ad` | `cd backend && python -m pytest -q` | 839 passed, 0 failed |
| Full backend suite on the branch | `cd backend && python -m pytest -q` | 880 passed, 1 failed (10 min 13 s) |
| The one failure | `test_contract.py::test_every_frontend_call_has_a_flask_route` | A frontend URL written as a template with a ternary could not be parsed by the contract test. The call was rewritten as two plain strings (no behaviour change) |
| Rerun of the failing file | `python -m pytest -q tests/test_contract.py` | 238 passed |
| Lint | `npm run lint` | exit 0 |
| Frontend unit tests | `npm test` | exit 0 |
| Production build | `npm run build` | exit 0 |
| Type check (after the build, as in CI) | `npx tsc --noEmit` | exit 0 |

New tests: `test_dispatch.py` (13: nearest rider, decline and expiry hand-over, max offers, stale/offline/busy/far
riders, one live offer per rider, release, manual assignment, settings, privacy, acceptance rate),
`test_complaints.py` (6: ownership, refund once with a balanced ledger and reconcile, reject, no complaint refund on
cancelled orders, messages/notes/evidence, filters and CSV), ETA tests in `test_order_rules.py` and
`test_live_tracking.py`, the review rules and moderation in `test_menu.py`, and
`test_advanced_admin_analytics_are_database_backed` in `test_analytics_phase6.py`. Existing tests were changed
only where a rule became stricter on purpose (a meal review now needs a delivered order); none were removed or
skipped.

### Follow-up: rider location, simulated demo GPS and demo complaints (13 Dec 2026)

| Mode | Check | How | Result |
| --- | --- | --- | --- |
| Live API | Server refuses simulated positions (presence, trip fixes) | `pytest tests/test_dispatch.py::test_simulated_positions_are_refused` | pass |
| Live API | Dispatch and live tracking files | `pytest tests/test_dispatch.py tests/test_live_tracking.py` | 49 passed |
| Live API, real browser | Rider allows location: the fix is stored and the note says "Location on (±10 m)"; a cooking delivery order is offered to that rider ("Offered to you · 60s left"); another rider gets 409 on it; the offered rider accepts it from the card | Playwright (Chromium, granted geolocation) against Flask + MariaDB and a live-mode build | pass |
| Live API, real browser | Rider without permission: "Turn on location", then "Location is blocked…" after the browser refuses | same | pass |
| Live API | A rider without a verified phone is not offered jobs (`no_phone`), as required by the existing setting | admin candidates API | pass (expected refusal) |
| Demo | Automatic assignment, decline hand-over, expiry to the board, manual assignment, simulated walk to the canteen and drop-off along campus paths, ETA counting down, customer-only tracking, complaints end to end, rider location states, and no network calls | `node --import tsx --test tests/frontend/demo-gps-dispatch-complaints.test.ts` | 6 passed |
| Demo, real browser | Customer tracking shows the simulated rider and route with "Simulated GPS (browser demo)"; rider sees "453 m to the counter · about 6 min walking"; customer reports a problem; admin sets investigating and rejects; the customer's order shows "Rejected" | Playwright against the mock-mode build | pass, no page errors |
| Both | `npm test` (86), `npm run lint`, `npx tsc --noEmit`, `npm run build` | | all pass |
