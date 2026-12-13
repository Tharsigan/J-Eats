# J Eats: Smart Campus Cafeteria System with Peer-to-Peer Delivery

## Project report

**University of Sri Jayewardenepura**
**Date:** November 2026

| Name | Role |
| --- | --- |
| G. Tharsigan | Project Manager |
| T. Sangeethan | Analyst |
| I. A. H. Madushan | Designer |
| K. C. Gamage | Backend Developer |
| M. W. G. D. Chamudinie | Backend Developer |
| M. U. Achintha | Front-end Developer |
| W. A. K. A. Panchala | Tester / QA |
| R. G. D. I. Karunarathna | Database Administrator |

(Registration and index numbers are in the project proposal.)

---

## Contents

1. Introduction
2. Problem statement
3. Objectives
4. Scope
5. Methodology
6. Requirements
7. System design
8. Implementation
9. Testing
10. Results against the objectives
11. Limitations
12. Future work
13. Conclusion
14. References and appendices

---

## 1. Introduction

J Eats (Japura Eats) is a web application that modernises dining at the
University of Sri Jayewardenepura. Students and staff can see what food is
available right now, check how long the queue is at each cafeteria, order
in advance for a time slot, pay from a wallet, by card or in cash, and
either collect the order or have it delivered on campus by another student.

The delivery side is peer to peer: instead of commercial couriers, students
register as riders and pick up delivery jobs between lectures, earning
money that they can withdraw. Cafeteria staff manage their menu, stock and
incoming orders, and platform administrators approve accounts, oversee
orders and money, and read analytics.

This report describes the problem, the objectives and scope agreed in the
proposal, how the system was designed and built, how it was tested, and how
far the result meets the objectives.

## 2. Problem statement

The university's cafeterias face four connected problems:

1. **Long queues at peak times.** Students wait in line while food is
   prepared, sometimes arriving late to lectures after lunch or skipping
   meals.
2. **No information before arriving.** Students can't tell whether a meal is
   still available or how busy a cafeteria is until they get there.
3. **Unpredictable demand for cafeterias.** Without advance orders,
   cafeterias can't plan; unpaid cash orders that are never collected waste
   food and money.
4. **Limited earning opportunities for students** that fit around a
   timetable.

Students also lack an honest, food-specific source of feedback before they
order.

## 3. Objectives

From the proposal, the system should let students:

- O1. pre-order meals;
- O2. see real-time food availability;
- O3. locate cafeterias using integrated navigation;
- O4. give feedback through a rating system;

and should:

- O5. provide peer-to-peer delivery so students can earn by delivering;
- O6. handle payments securely (cash before 11 AM, card and wallet);
- O7. give cafeterias real-time menu, stock, order and queue management;
- O8. give administrators analytics on sales, popular items and peak hours;
- O9. provide role-based access with separate interfaces per role.

## 4. Scope

**In scope (from the proposal):** user management (roles, registration,
login, email verification, password recovery); student profile, dietary
preferences, saved addresses; cashless and cash payments; ratings for food,
delivery and cleanliness; campus navigation; fundraising stall page; menu
and inventory control; order operations; queue broadcasting; delivery
logistics for riders; notifications; analytics; AI assistant; live map.

**Out of scope (proposal's future enhancements):** desktop application;
loyalty points; outside restaurants; a marketplace for meal credits.

Section 10 shows which in-scope items were completed.

## 5. Methodology

The project followed an **iterative, phase-based approach** on top of the
proposal's waterfall timeline (planning, requirements, design, frontend,
backend, integration, advanced features, testing, deployment,
documentation, review).

1. **Frontend first, against a mock database.** The complete user interface
   for all four roles was built first (November, pull requests #1 to #5),
   backed by a browser `localStorage` database. This allowed the team to
   demonstrate and refine every workflow before the backend existed.
2. **Database design.** The MySQL/MariaDB schema and seed data were derived
   from the frontend's TypeScript types (PR #6), so the data the UI needs
   maps directly to tables.
3. **Backend and integration, feature by feature.** The Flask API was
   added (PR #7) and each feature was switched from the mock to the real
   database one at a time with the `NEXT_PUBLIC_LIVE_FEATURES` switch (PRs
   #8 to #10). This kept the app working throughout.
4. **Hardening in phases 0 to 6** (PRs #11 to #17), each one a separate pull
   request with its own migration and tests: foundation (migrations, CI,
   contract tests), account security, order flow, money, customer
   features, notifications, analytics. PR #18 finished the remaining
   frontend screens.
5. **Version control and review.** All work went through GitHub pull
   requests into `main`. From Phase 0 on, GitHub Actions ran the full test
   suite against MariaDB on every pull request.
6. **Testing throughout.** Each phase added automated tests alongside the
   code (section 9).

## 6. Requirements

### 6.1 Functional requirements (summary)

| Area | Requirements |
| --- | --- |
| Accounts | Register by role with identity documents; confirm email; admin approval; sign in; reset and change password; suspend |
| Customer | Browse and filter menu; see stock and queues; cart; pickup or delivery; time slots; pre-orders; wallet, card or cash; promo codes; track order; cancel, reschedule; receipts; rate meals, delivery and cleanliness; favourites; dietary preferences; saved addresses; campus map; support fundraising stalls |
| Cafeteria | Open/close; menu items with photos, prices, dietary labels; stock and low-stock alerts; accept, prepare, ready, reject orders; queue slider; earnings; analytics |
| Rider | Online switch; job board; accept/decline; pickup; complete with handover code; earnings; payout requests; performance |
| Admin | Approvals; users; orders and overrides; ledger; finance (settlements, payouts, commission, promo codes); reports and CSV; settings; stalls |
| System | Notifications (in-app, live, email); background timeouts; audit logs |

### 6.2 Non-functional requirements

- **Security:** hashed passwords, signed tokens, role checks on every route,
  rate limits, parameterised SQL.
- **Consistency:** every multi-step change in one database transaction;
  every money movement in a ledger that reconciles.
- **Usability:** responsive layout for phones, light and dark themes, clear
  error messages.
- **Maintainability:** typed frontend, one module per business rule,
  numbered migrations, automated tests and CI.

### 6.3 Hardware and software

Development used laptops of the class described in the proposal (Core i5 /
Ryzen 5 or better, 8 to 16 GB RAM, SSD). Software: VS Code, GitHub, XAMPP
(MariaDB and phpMyAdmin), Python 3.10+, Node.js, and Postman/curl for API
checks.

## 7. System design

### 7.1 Architecture

![Architecture](images/architecture.png)

A three-tier design: a Next.js (React) frontend, a Flask REST API, and a
MariaDB database, with optional PayHere and SMTP integrations. Full details
are in the [technical document](technical-document.md) and
[architecture page](architecture.md).

### 7.2 Database

40 tables in eight areas: accounts, menu and kitchen, orders, delivery,
money, customer, notifications, platform. Key relationships: a vendor has
menu items and staff users; a customer places orders, each for one vendor,
with order lines; a delivery order has a courier job taken by a rider;
every money movement is a `financial_transactions` row. See the ER diagram
in the [technical document, section 4](technical-document.md#4-database-design).

### 7.3 Order lifecycle

`placed → accepted → preparing → ready → delivered` for pickup, with
`ready → out_for_delivery → delivered` for delivery, and `cancelled`
reachable from any active state by the roles allowed. One module
(`order_flow.py`) enforces these transitions and the side effects (refund,
restock, rider pay, cafeteria credit, history).

### 7.4 User interface

Each role has its own workspace with a fixed sidebar. Screenshots (demo
mode):

| | |
| --- | --- |
| ![Track order](images/customer-track.png) Customer: track order | ![Campus map](images/customer-map.png) Customer: campus map |
| ![Kitchen tickets](images/cafeteria-orders.png) Cafeteria: incoming orders | ![Rider jobs](images/courier-jobs.png) Rider: job board |
| ![Admin overview](images/admin-overview.png) Admin: overview | ![Admin reports](images/admin-analytics.png) Admin: reports |

## 8. Implementation

### 8.1 Technologies

Next.js 16, React 19, TypeScript, Tailwind CSS 4 and zustand on the
frontend; Python Flask 3.1 with PyMySQL and PyJWT on the backend; MariaDB
10.11; PayHere for card payments; SMTP for email; pytest and GitHub Actions
for testing.

### 8.2 Notable implementation decisions

- **Prices and stock always come from the database.** The browser sends
  item ids and quantities; the server ignores any price it sends.
- **One order per cafeteria.** A mixed cart is split so each kitchen gets
  its own ticket and its own money flow.
- **Cash before 11 AM (pickup).** The proposal's cash rule is an admin setting
  (`cash_cutoff_hour`, default 11); cash pre-orders for later days remain
  possible. For delivery the rider never carries food money: the food is paid
  online, from the wallet, or at the cafeteria counter, where staff confirm it
  at least 30 minutes before the slot (orders are placed at least 60 minutes ahead); the rider collects only the delivery fee.
- **Handover code.** A delivery is only completed when the rider enters a
  4-digit code that only the customer sees, which protects both sides.
- **A ledger, not just balances.** Each wallet, cafeteria, the platform and
  each stall has a running balance backed by ledger rows, and admins can
  reconcile at any time.
- **Background jobs** cancel unaccepted orders after 20 minutes, release
  jobs a rider doesn't collect in 15 minutes and send pre-order reminders.
- **Live updates** use Server-Sent Events for the notification bell, with
  15-second polling as a fallback.
- **Migrations** let the database evolve safely; each phase added one.
- **Mock mode** keeps a no-server demo available for presentations.

### 8.3 Size of the system

| Part | Approximate size |
| --- | --- |
| Frontend (TypeScript/TSX in `app`, `components`, `lib`) | 13,600 lines, 42 pages/routes |
| Backend (Python, excluding tests) | 8,500 lines, 123 API routes |
| Backend tests | 5,500 lines, 490 tests |
| Database | 40 tables, 9 migrations |

## 9. Testing

Testing is reported in full in the [testing documentation](testing/README.md)
(test plan, 183 test cases, execution report, bug report and requirement
traceability matrix) and the earlier [test report](test-report.md). Summary:

- **490 automated backend tests, all passing** against MariaDB 10.11
  (re-run on 9 Dec 2026 at commit `0d34a92`),
  covering login and accounts, ordering, delivery, payments (including
  PayHere signatures), ledger, inventory, queue, notifications, email and
  analytics.
- **Contract tests** check that the frontend and backend agree on every
  endpoint and response field, and that every protected route rejects
  missing tokens and wrong roles.
- **Migrations** are tested and apply cleanly to a fresh database; a second
  run does nothing.
- **Frontend** passes TypeScript, ESLint and a production build.
- **Continuous integration** runs all of this on every pull request.

## 10. Results against the objectives

| Objective | Status | Evidence |
| --- | --- | --- |
| O1 Pre-order meals | Met | time slots, pre-orders for later dates, reminders, reschedule |
| O2 Real-time availability | Met | live stock, sold-out hiding, low-stock alerts, queue and wait time |
| O3 Integrated navigation | Partly met | schematic campus map with cafeterias and pickup points from the database; no real map or GPS |
| O4 Rating system | Met | meal reviews, delivery and cleanliness ratings with averages |
| O5 Peer-to-peer delivery | Met (availability-based) | job board, accept, pickup, handover code, rider pay and payouts; matching ignores location |
| O6 Payments | Met; card payments off until PayHere is configured | wallet; cash pickup with 11 AM cutoff; cash delivery paid at the cafeteria counter (off until top-ups work); card via PayHere (simulated in tests); 50% cancellation rule and refund records; ledger and reconciliation |
| O7 Cafeteria management | Met | menu, photos, prices, stock, dietary labels, order handling, queue broadcast, earnings |
| O8 Analytics | Met | sales, commission, top items, peak hours, prep and delivery times, rider leaderboard, CSV |
| O9 Role-based access | Met | four roles, approvals, route guard and per-route role checks |
| Email verification and password recovery | Met (needs SMTP to send) | confirmation and reset links, rate limits |
| AI assistant (Gemini) | Met (read-only) | Joe: food search and recommendations, own orders, wallet and payments, help questions; English and Tamil, Sinhala in beta |
| Live web application | Not met | not deployed yet |

## 11. Limitations

- Joe, the AI assistant, only reads: it cannot place, change or cancel
  orders. Sinhala answers are in beta until native speakers review them.
- No real map, GPS or live rider tracking; the map is schematic.
- Rider matching does not consider location.
- Card payments are simulated by default; PayHere is implemented and tested
  with simulated notifications but not with a real sandbox payment.
- Emails are only delivered when an SMTP server is configured.
- The system is not deployed; it runs on a developer machine.
- No installable mobile app or PWA; the site is responsive.
- No automated browser (UI) tests; the frontend relies on type checks, lint,
  build and the backend contract tests.
- Seeded demo accounts share the password `demo123`.

## 12. Future work

1. **Deployment:** frontend on Vercel, API on Render or AWS with a threaded
   WSGI server, managed MySQL/MariaDB, HTTPS, real secrets, SMTP account,
   PayHere sandbox then live.
2. **Actions through Joe** (for example "reorder my usual") with a
   confirmation step, and Gemini embeddings for help search if the
   evaluation shows missed answers.
3. **Real campus map** (for example Leaflet with OpenStreetMap or Google
   Maps) with walking routes and live rider location.
4. **Location-based rider matching:** offer jobs first to online riders
   nearest the cafeteria.
5. **Progressive Web App:** installable app with push notifications.
6. **Browser end-to-end tests** with Playwright for the main flows.
7. Proposal enhancements: loyalty points, outside vendors, meal-credit
   marketplace.

## 13. Conclusion

J Eats delivers a working campus food ordering platform covering the core
of the proposal: pre-ordering, live availability and queues, ratings,
peer-to-peer delivery, wallet/card/cash payments with a reconciled ledger,
cafeteria management, analytics and role-based access. It is backed by a
real database, 490 passing automated tests and continuous integration. The
remaining work is mainly deployment and the advanced features (AI
assistant, real map and location-based matching), which are documented as
future work. The system is ready to be deployed and piloted with one
cafeteria once those deployment steps are done.

## 14. References and appendices

- Project proposal: *Smart Cafeteria System* (J Eats), July 2026.
- [Technical document](technical-document.md)
- [Architecture](architecture.md)
- [Test report](test-report.md)
- [Change log](../CHANGELOG.md), including changes from the proposal
- [Presentation slides](slides/J-Eats-presentation.pptx)
- Source code: [github.com/Tharsigan/J-Eats](https://github.com/Tharsigan/J-Eats)
- [Backend README](../backend/README.md): setup, endpoints, migrations
