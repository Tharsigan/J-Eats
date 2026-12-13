# J Eats (Japura Eats)

Smart campus cafeteria ordering with peer-to-peer delivery for the
University of Sri Jayewardenepura.

Students and staff see live stock and queue lengths, pre-order for a time
slot, pay by wallet, card or cash, and collect their food or have another
student deliver it. Cafeterias manage menus, stock and incoming orders.
Student riders earn money delivering on campus. Administrators approve
accounts, run the money side and read analytics.

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (React 19, TypeScript, Tailwind CSS 4) |
| Backend | Python Flask 3.1 REST API (`backend/`) |
| Database | MariaDB 10.5+ / MySQL (XAMPP works), 40 tables |
| Payments | Wallet and cafeteria-counter cash; PayHere pending deployment (not operational) |
| Tests | 490 pytest tests on MariaDB, GitHub Actions CI ([testing docs](docs/testing/README.md)) |

![Architecture](docs/images/architecture.png)

## Documentation

| Document | What it covers |
| --- | --- |
| [Architecture](docs/architecture.md) | System diagram and request flows |
| [Technical document](docs/technical-document.md) | Stack, database, API, workflows, security, limitations |
| [Test report](docs/test-report.md) | Test approach, results and key test cases |
| [System audit, Dec 2026](docs/system-audit-2026-12.md) | Feature audit, what was added, test results, limits and configuration |
| [Project report](docs/project-report.md) | Academic report: problem, objectives, method, design, results |
| [Slides](docs/slides/J-Eats-presentation.pptx) | Final presentation |
| [Joe, the AI assistant](docs/joe-assistant.md) | Setup, how answers are checked, privacy, limits, API, testing |
| [Change log](CHANGELOG.md) | Every release, and every change from the proposal |
| [Backend README](backend/README.md) | API setup, full endpoint list, migrations, PayHere, email |
| [Database README](database/README.md) | Schema, seed data and migrations |

## Project status

**Built:** role-based accounts with email confirmation and admin approval;
menu with live stock, dietary labels and queue times; cart, pickup or
delivery, time slots and pre-orders; wallet and card payments, cash at the
counter for pickup (before the 11 AM cutoff), and cash delivery where the
food is paid at the cafeteria counter and verified at least 30 minutes before
the slot, so the rider collects only the delivery fee (off until wallet
top-ups are switched on); cancellation rules (50% of the food to the
cafeteria after it accepts, when the customer cancels) and refund records; order tracking with handover codes; peer-to-peer
delivery jobs, rider earnings and payouts; ratings for meals, delivery and
cleanliness; cafeteria kitchen, menu, stock and earnings; admin approvals,
users, orders, finance ledger, promo codes, reports with CSV export and
settings; in-app, live and email notifications; fundraising stalls; Campus
Events (students register stalls and movie screenings at least 24 hours
ahead with a 3:4 image, admins approve or reject them, approved ones are
listed for today and the next seven days); Joe,
an AI assistant (Gemini) that answers questions about food, orders, wallet
and how J-Eats works in English and Tamil (Sinhala in beta).

**Needs configuration:** real email (an SMTP server); without it emails are
printed in the API terminal.

**Pending deployment: PayHere online payment.** The PayHere code is in the
repository but is **not ready and not operational**: it needs a public HTTPS
deployment, a PayHere merchant account and sandbox testing first. Until then
online payments stay switched off; customers pay from their wallet or in cash
at the cafeteria payment counter. Riders never collect the food payment (only
their own delivery fee, under the existing rule). The browser demo (mock mode)
shows its own labelled demo payments.

**Added in the December 2026 audit:** automatic rider assignment (nearest
online rider with a fresh GPS fix gets a timed offer, then the next, then the
open board; admin manual assignment), customer complaints with admin
investigation and cafeteria-funded complaint refunds to the wallet, verified
meal reviews with admin moderation, an ETA that follows the rider's live
position, and analytics against the previous period. See
[docs/system-audit-2026-12.md](docs/system-audit-2026-12.md).

**Not built yet:** actions through Joe (it only reads), an installable mobile
app / PWA, PayHere in production, and a live deployment. In the browser demo,
automatic assignment and live tracking use a clearly labelled **simulated GPS**
(riders walk campus paths from the order's times); complaints work there too.
See
[future work](docs/project-report.md#12-future-work).

## Getting started

You need Node.js 20.9+, Python 3.11+ (for Joe's Gemini SDK) and MariaDB or MySQL (XAMPP is fine).

### Option A: quick demo, no server

The frontend can run on its own against a demo database kept in the
browser (`localStorage`):

```bash
npm install
npm run dev
```

Open http://localhost:3000, go to `/login` and use the **Quick demo
sign-in** buttons. Admin -> System Settings -> *Reset demo data* restores
the demo.

### Option B: full system on MariaDB

1. **Database.** Start MySQL in XAMPP. In phpMyAdmin import
   `database/schema.sql`, then select the `j_eats` database and import
   `database/seed.sql`. (Command line: see `database/README.md`.)
2. **API.**
   ```bash
   cd backend
   python -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   cp .env.example .env             # Windows: copy .env.example .env
   # edit .env: DB_PORT / DB_PASSWORD if needed, and a JWT_SECRET of 32+ characters
   python migrate.py                # applies database/migrations/
   python app.py                    # http://localhost:5000/api/health
   ```
   http://localhost:5000/api/health/db should show `"status": "ok"` and
   `"table_count": 40`.
3. **Frontend.** In the project root create `.env.local`:
   ```
   NEXT_PUBLIC_API_URL=http://localhost:5000/api
   NEXT_PUBLIC_USE_MOCKS=false
   NEXT_PUBLIC_SHOW_DEMO_LOGINS=true
   ```
   then run `npm install` and `npm run dev`.

`NEXT_PUBLIC_SHOW_DEMO_LOGINS=true` keeps the quick sign-in buttons for
local testing; leave it out anywhere public. Full backend options (email,
PayHere, background jobs, rate limits) are in
[backend/README.md](backend/README.md).

## Demo accounts

Against the API every seeded account uses the password **`demo123`**. In
the browser demo any password of 6+ characters works.

| Role | Login page | Email |
| --- | --- | --- |
| Customer (student) | `/login/customer` -> Student | `mira.demo@example.edu` |
| Customer (academic staff) | `/login/customer` -> Academic Staff | `anika.staff@sjp.ac.lk` |
| Customer (non-academic staff) | `/login/customer` -> Non-Academic Staff | `ruwan.ops@sjp.ac.lk` |
| Rider | `/login/rider` | `ari@sjp.ac.lk`, `dilan.rider@sjp.ac.lk` |
| Cafeteria | `/login/cafeteria` | After `python demo_canteens.py`, sign in with the username: **`opencanteen`** (Open Canteen), `raahulacanteen`, `aluthkalekade`, `gymcanteen`, `skycanteen`, `wallacanteen`, `suziko`, `greencafe`, `grindcafe`, `helabojuna` (all `demo123`). Before it: `canteen@sjp.ac.lk` (Central Canteen) and the other old demo cafeterias. |
| Admin | `/login/admin` | `admin@jeats.lk` |
| Pending approval (sign-in blocked) | | `nimal.pending@sjp.ac.lk`, `kasun.rider@sjp.ac.lk`, `lawn.stall@sjp.ac.lk` |

Change every seeded password before any real use.

### The ten demo canteens

`seed.sql` still loads the original five demo cafeterias (the automated tests
use them). To switch the demo to the ten campus canteens, run once after
`python migrate.py`, from `backend/`:

```bash
python demo_canteens.py          # safe to run again; --check only reports
```

It adds Open Canteen, Raahula Canteen, Aluth Kalekade Canteen, Gym Canteen,
Sky Canteen, Walla Canteen, Suziko, Green Cafe Canteen, StartupHub Grind Cafe
and Hela Bojuna Canteen with their accounts,
menus and food photos (`public/images/menu/`, credits in
`public/images/menu/CREDITS.md`), and retires the old demo cafeterias from
`seed.sql` (and leftover "E2E Cafe" test cafeterias): hidden from customers,
its account suspended, its orders and money history kept. Cafeterias an admin
approves are never hidden: they appear in Explore Food straight away and
customers can order once the cafeteria adds menu items.

## Demo walkthrough

1. **Customer** (`mira.demo@example.edu`): Explore Food -> add *Campus
   Chicken Rice & Curry* -> checkout (Delivery, Wallet). Track Order shows
   *Placed* and the handover code. Try a promo code a cafeteria created
   (Home lists them), pre-orders, reschedule and cancel (wallet refund).
2. **Cafeteria** (`canteen@sjp.ac.lk`): Orders -> *Accept* -> *Start
   preparing* -> *Mark ready*. A delivery job opens for riders. Manage
   stock, prices, dietary labels and photos; set the walk-in queue.
3. **Rider** (`ari@sjp.ac.lk`): accept the job -> *Picked up* -> enter the
   customer's handover code -> *Delivered*. The fee lands in Earnings;
   request a payout.
4. **Customer**: rate the meal, the delivery and cafeteria cleanliness.
5. **Register** a new rider, cafeteria or customer -> confirm the email
   link (printed in the API terminal without SMTP) -> **Admin** approves
   under *Pending Approvals* -> the account can sign in.
6. **Admin** (`admin@jeats.lk`): Users, Transactions, Finance (payouts,
   cafeteria payments, commission, promo codes, ledger check), Reports
   (CSV), System Settings (rain switch and the delivery fee for each customer
   category with its change history, cash cutoff, pausing orders, timings),
   Refunds, Unpaid Rider Fees and Delivery Problems.

Use two browser windows (for example customer and cafeteria) to watch
changes arrive live.

## Tests

```bash
cd backend
pip install -r requirements.txt -r requirements-dev.txt
TEST_DB_PORT=3307 TEST_DB_USER=root TEST_DB_PASSWORD= pytest
```

The suite builds and drops its own `j_eats_test` database and never touches
`j_eats`. GitHub Actions runs it on every pull request and push to `main`.
Frontend checks: `npx tsc --noEmit`, `npm run lint`, `npm run build`.
Results are in the [testing documentation](docs/testing/README.md) (test plan,
test cases, execution report, bug report, traceability matrix) and the
earlier [test report](docs/test-report.md).

## Repository layout

```
app/                 Next.js pages: public pages and /customer, /courier, /cafeteria, /admin workspaces
components/          UI components (ui, layout, food, orders, auth, admin, customer)
lib/api/             service layer: every call to the API (or the mock database)
lib/mock-db/         browser demo database (localStorage)
lib/types.ts         shared data types
proxy.ts             route guard: keeps each role in its own workspace
backend/             Flask API, business rules, background jobs, tests
database/            schema.sql, seed.sql, migrations/
docs/                architecture, technical document, test report, project report, slides
.github/workflows/   CI
my-react-app/        unused Vite starter, not part of the app
```

## Campus Events (stalls and movies)

`/customer/stalls` is the Campus Events page: Stalls and Movies tabs, each
with Today and Upcoming (next seven days), search by name or location, and
"+ Register Event". Students see their own registrations at
`/customer/my-events`; admins review them at `/admin/events` (Events Approval).

* **24-hour rule.** An event's start (date and time together) must be at
  least 24 hours after the moment of registration, in Asia/Colombo time. The
  form greys out and marks red the days and start times that break it; the
  API (`backend/campus_events.py`) checks it again with the server clock, so a
  direct API call can't skip it. There is no student bypass.
* **Images.** Stall images and movie posters are both 3:4 portrait. The form
  crops in the browser to 1080 × 1440; the API checks the real file type
  (JPG, PNG or WebP), at most 5 MB, at least 300 × 400 and the 3:4 ratio.
  Images are stored under `UPLOAD_FOLDER/events/` and served only through
  `/api/events/<id>/image` (public once approved, otherwise the student and
  admins only).
* **Emails** (through the outbox, each sent at most once per event):
  registration received, approved, rejected (with the reason), cancelled, and
  a notice to every admin for each new registration.
* Students cancel a pending registration themselves; cancelling an approved
  one sends a request that an admin confirms or declines.
* Approved events whose end time has passed become `completed` (background
  job, and on every listing). All records stay in the database.
* In the browser demo (no Flask) the same rules run against the mock
  database; add `events` to `NEXT_PUBLIC_LIVE_FEATURES` to use the API.

## Joe, the AI assistant

Joe answers questions in every signed-in workspace (the green button,
bottom-right): food available now, recommendations within a budget or diet,
the user's own orders, payments and wallet, and how J-Eats works. It uses
Google's Gemini API, only from the Flask server.

1. Get a key at [Google AI Studio](https://aistudio.google.com/) and put it in
   `backend/.env` as `GEMINI_API_KEY=...`. Never commit it or put it in the
   frontend; production should use a paid key (free-tier prompts may be used
   by Google to improve its products).
2. `pip install -r backend/requirements.txt` and `python backend/migrate.py`
   (migration 010).
3. Run the frontend against the API (`NEXT_PUBLIC_USE_MOCKS=false`, or add
   `assistant` to `NEXT_PUBLIC_LIVE_FEATURES`).

Joe only reads data, through fixed tools that run as the signed-in user;
every price, status and balance it shows is read from MariaDB, not written by
the model. Admins can switch it off under Admin > Reports. Full details:
[docs/joe-assistant.md](docs/joe-assistant.md). When you change a feature,
update its help file in `backend/assistant/knowledge/` in the same pull
request.

## Notes for developers

- `lib/api/*` is the only data layer the UI uses. `NEXT_PUBLIC_USE_MOCKS=false`
  sends everything to Flask; `NEXT_PUBLIC_LIVE_FEATURES` can switch single
  features (`auth,registration,approvals,users,menu,cafeteria,wallet,orders,courier,notifications,admin`).
  In live mode nothing falls back to mock data.
- Database changes go in numbered files in `database/migrations/` and are
  applied with `python migrate.py` (`--status` lists what is pending). Back
  up first, and never edit an applied migration.
- Always use `%s` placeholders in SQL.
