# J-Eats test plan

**System:** J-Eats (Japura Eats), Smart Campus Cafeteria System with Peer-to-Peer Delivery
**Plan version:** 1.0, 9 December 2026, for `main` at commit `0d34a92`
**Related:** [test cases](test-cases.md), [execution report](test-execution-report.md), [bug report](bug-report.md), [traceability matrix](requirement-traceability-matrix.md), [evidence](test-evidence/README.md)

---

## 1. Project overview

J-Eats is a web system for the University of Sri Jayewardenepura's
cafeterias. Students and staff order food for pickup or delivery, pay by
wallet, card or cash, and track orders. Student riders deliver orders
peer to peer and earn per delivery. Cafeterias manage menus, stock, queues
and orders, and administrators approve accounts, manage money and read
analytics. Joe, an AI assistant built on Google Gemini, answers questions
about food, the user's own orders and how the system works.

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS, Zustand (`app/`, `components/`, `lib/`) |
| Backend | Python Flask REST API (`backend/`), background jobs, Server-Sent Events |
| Database | MariaDB / MySQL (`database/schema.sql`, `seed.sql`, 10 numbered migrations) |
| AI | Google Gemini through `google-genai` (`backend/assistant/`) |
| Payments | Simulated gateway by default; PayHere integration |
| CI | GitHub Actions `backend-tests.yml` |

Four roles: customer (student or staff), rider (courier), cafeteria and
admin. Full architecture: `docs/technical-document.md`.

## 2. Testing objectives

1. Show that every functional requirement in `docs/project-report.md` §6.1
   and the Joe behaviour in `docs/joe-assistant.md` works as specified.
2. Protect money: every payment, refund, commission, payout and settlement is
   correct, happens in one transaction and reconciles in the ledger.
3. Show that each role can only reach its own data and actions.
4. Keep the frontend and the API in agreement (contract tests).
5. Catch regressions on every pull request through CI.
6. Make every reported result traceable to a requirement and to evidence.

## 3. Testing scope

### 3.1 In scope

| Area | Modules (as numbered in [test-cases.md](test-cases.md)) |
| --- | --- |
| Accounts | 1 User Registration, 2 Authentication and Authorization, 3 Customer Management |
| Cafeteria side | 4 Cafeteria Management, 5 Menu Management |
| Ordering | 6 Shopping Cart, 7 Order Management, 8 Payment and Wallet |
| Delivery | 9 Courier Management, 10 Peer-to-Peer Delivery |
| Platform | 11 Notifications, 12 AI Assistant (Joe), 13 Admin Dashboard, 14 Reports and Analytics, 15 Security and Access Control, 16 Platform, Build and Non-Functional |

### 3.2 Out of scope (this cycle)

- Live deployment (nothing is deployed), real PayHere sandbox transactions,
  real email delivery through a provider.
- Features not built: native mobile app, real map tiles and GPS tracking,
  location-based rider matching, Joe write actions.
- `my-react-app/` (an unused starter, not part of the system).

## 4. Test levels and types

### 4.1 Functional testing

Every module is tested against its requirements through the Flask test
client against a real MariaDB database. Each test starts from the seeded
data, so inputs and expected outputs are exact (for example, 2 × Cheesy
Chicken Kottu at Rs. 1,100 leaves Mira's Rs. 2,500 wallet at Rs. 300).
Negative cases (bad input, wrong role, too little stock or money) are
tested alongside positive ones. Tools: pytest.

### 4.2 Integration testing

- **Backend to database:** real SQL, transactions, foreign keys and
  migrations, not mocks.
- **Frontend to backend:** `test_contract.py` reads `lib/api/*.ts` and
  `lib/types.ts` and checks that every frontend call has a route and every
  response carries every required field.
- **Backend to external services:** PayHere notifications simulated with
  real signature checks; email through a real local SMTP server
  (aiosmtpd); Gemini through a scripted fake that blocks real calls.
- **Background jobs:** auto-cancel, abandoned jobs, pre-order release and
  retention, with the clock fixed.

### 4.3 System testing

- Manual API checks against a running server (`python app.py`) with `curl`
  (M1 to M16).
- Manual smoke run of the built frontend for each role (TC-189).
- Joe real-model evaluation (`backend/evals/run_joe_eval.py`, TC-158).

### 4.4 Regression testing

The full pytest suite runs in GitHub Actions on every pull request and every
push to `main`, against MariaDB 10.11, and fails if any test is skipped.
Migrations are run twice in CI and the second run must apply nothing. Local
regression before a pull request: the commands in section 6.

### 4.5 Security testing

Covered by automated tests: password hashing and real password checks;
forged, expired and unsigned tokens; sign-out everywhere; suspension
cutting existing tokens; the 401/403 matrix over every protected route;
rate limits (login, email, links, registration); no account enumeration;
document download path traversal; secrets never in responses; Joe prompt
injection, other users' data and per-role tools; PayHere signature
forgery. **Not yet covered:** SQL-injection test or static check,
dependency vulnerability scanning, penetration testing.

### 4.6 Usability testing

Manual: responsive layout at phone width (TC-185), light and dark themes
(TC-186), clear error messages (TC-176 checks the API side). A short
task-based session with 3 to 5 students per role is recommended before
final submission (place an order, deliver an order, update the menu).

### 4.7 Compatibility testing

Manual: current Chrome, Firefox, Safari and a mobile browser (TC-187).
Server side: MariaDB 10.11 (tested), Python 3.11 or newer (3.12 in CI,
3.13 locally), Node.js 22.

### 4.8 Performance testing

Not done yet (TC-188). Proposed: a load test (for example with Locust or
k6) of order placement and live notification streams on a threaded
production server, with targets agreed first (for example p95 API response
under 1 s for 50 concurrent users). Joe's latency is measured by its
evaluation script (threshold p95 ≤ 8 s).

## 5. Testing tools and technologies

| Tool | Use |
| --- | --- |
| pytest 8.4.1 | Backend unit, integration and contract tests |
| Flask test client | API calls without a running server |
| MariaDB 10.11 | Test database (`j_eats_test`, built and dropped per run) |
| aiosmtpd 1.4.6 | Local SMTP server for email tests |
| Scripted fake Gemini (`tests/conftest.py`) | Deterministic Joe tests |
| `backend/evals/run_joe_eval.py` | Real-model evaluation of Joe |
| TypeScript (`tsc --noEmit`) | Frontend type checking |
| ESLint 9 with `eslint-config-next` | Frontend lint |
| `next build` | Compiles and pre-renders every page |
| curl | Manual API checks |
| GitHub Actions | CI (`.github/workflows/backend-tests.yml`) |

## 6. How to run the tests

```bash
# Backend (needs a MariaDB/MySQL server; the suite builds its own j_eats_test)
cd backend
pip install -r requirements.txt -r requirements-dev.txt
TEST_DB_PORT=3307 TEST_DB_USER=root TEST_DB_PASSWORD=<password> python -m pytest -q -rs

# Frontend
cd ..
npm ci
npx tsc --noEmit
npm run lint
npm run build
```

Check the pytest summary line: if it reports skipped tests, the database was
not reachable and nothing was really tested.

## 7. Roles and responsibilities

| Role | Responsibility |
| --- | --- |
| Project lead | Approves this plan, the requirement IDs and the release decision |
| Developers | Write automated tests with each change; keep CI green; fix defects |
| QA / test lead | Maintains this plan, the test cases and the traceability matrix; runs manual checks; writes the execution report |
| Reviewers | Check that each pull request adds or updates tests and test cases |
| Users (students, cafeteria staff) | Take part in usability sessions and acceptance checks |

The project has not recorded which team member holds each role; assign
names here when known.

## 8. Entry and exit criteria

### 8.1 Entry criteria

- The build is on a branch or commit that is identified in the report.
- Dependencies install from the lock files without error.
- A MariaDB/MySQL server is reachable for the backend suite.
- Seed data and all migrations load (the test fixtures enforce this).
- The test cases for the change exist in [test-cases.md](test-cases.md).

### 8.2 Exit criteria

| Criterion | Status on 9 Dec 2026 |
| --- | --- |
| 100% of automated backend tests pass, 0 skipped | Met (490/490) |
| TypeScript, ESLint and build pass | Met |
| CI green on the release commit | Met |
| No open Critical or High defects | Met (none) |
| Every High-priority test case executed | Not met: 11 High-priority cases NOT TESTED (manual checks not re-run, cart, Joe evaluation) |
| Every requirement has at least one executed test case | Not met: 5 requirements (see traceability matrix §5) |
| Medium defects have an agreed plan | BUG-04 open with a plan (re-measure on a paid key) |

## 9. Testing limitations

1. **No frontend behaviour tests.** The UI is checked only by types, lint,
   build and a manual smoke run; the cart lives entirely in the browser and
   has no test.
2. **Frontend checks are not in CI.** They were run locally for this report.
3. **Simulated integrations.** PayHere, email and Gemini are simulated or
   faked in the automated suite.
4. **No performance, cross-browser or accessibility testing.**
5. **No coverage measurement.** `pytest-cov` is not installed, so line or
   branch coverage is unknown; coverage is described by requirement instead.
6. **Requirement IDs are proposed**, not yet agreed by the team.
7. **Single environment.** Tested in a Linux container and in CI; not on
   the Windows/XAMPP setup described in the project report.
8. **Joe languages.** Tamil and Sinhala need native-speaker review;
   automated tests check only the round trip.
