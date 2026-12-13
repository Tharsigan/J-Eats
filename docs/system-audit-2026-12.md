# J Eats system audit and development, December 2026

**Branch:** `claude/project-thread-0saqf9`, started from `main` at `24ff0ad` (merge of pull request #67).
**Date:** 13 December 2026.

This document records the audit of every feature, what was fixed or added, the tests that were run and their real
results, and what still needs outside configuration. The existing user interface was kept as it is: no layout,
navigation, colour, font, spacing or dashboard was redesigned. New features use the existing components (badges,
pills, dialogs, stat cards, tables) and add only the controls they need.

## 1. Feature audit

| Area | Status at `24ff0ad` | After this work |
| --- | --- | --- |
| Accounts, approvals, roles, email confirmation, password reset | COMPLETE | Unchanged |
| Menu, stock, dietary labels, queue, slots, pre-orders | COMPLETE | Unchanged |
| Cart, at most 2 live orders, coupons (PR 61, 63) | COMPLETE | Unchanged |
| Wallet, counter top-ups, ledger, reconciliation | COMPLETE | Unchanged; complaint refunds use the same ledger |
| Cash at the cafeteria counter, cash delivery with counter prepayment, COD limits, deadlines | COMPLETE | Unchanged |
| Cancellation (full refund before accept, 50% after, reasons, admin cancel; PR 67) | COMPLETE | Unchanged |
| PayHere online payment | NEEDS CONFIGURATION / pending deployment | Unchanged and still switched off (see §6) |
| Rider assignment | PARTIAL: broadcast board only; location not used | COMPLETE: automatic nearest-rider offers, timeout, hand-over, board fallback, admin manual assignment |
| GPS live tracking (PR 64, 66) | COMPLETE: own order only, stops at delivery, no simulated GPS in the app | Unchanged; rider idle location kept separately and never shown to customers |
| Route navigation | COMPLETE: campus router with route distance per job | Reused for dispatch distance |
| ETA | PARTIAL: an assigned rider was treated as already at the counter; walking speed for every rider | COMPLETE: rider travel overlaps cooking, live position or vehicle speed, ready/pickup/arrival times |
| Meal ratings | BROKEN: anyone could review a meal they never ordered; no moderation | COMPLETE: delivered order required, one per order and item, verified, admin removal |
| Delivery and cleanliness ratings | COMPLETE | Unchanged |
| Customer complaints | MISSING (only rider problem reports and fee claims existed) | COMPLETE: customer, admin and cafeteria views, evidence, events, notifications, CSV |
| Refund management | PARTIAL: cancellation refunds complete; no path for complaint refunds; no customer refund history | COMPLETE: complaint refunds under the approved rule, refund history for customers |
| Analytics | PARTIAL: one period only | COMPLETE: previous-period comparison, retention, riders, finance, complaints, operations, CSV |
| Notifications, push alerts, email (PR 60, 61, 62) | COMPLETE | New notification types for offers, assignments and complaints |

## 2. What was added

**Automatic rider assignment** (`backend/dispatch.py`, `backend/routes/courier.py`, `backend/routes/dispatch_admin.py`,
migration `027_auto_dispatch.sql`). See [technical document §6.9](technical-document.md#69-automatic-rider-assignment).
Rider app: `components/courier/RiderPresence.tsx` sends the rider's position every 30 s while Online (nothing on
screen); `JobCard` shows "Offered to you · Ns left". Admin: "Assign rider" on Live orders opens
`AssignRiderDialog`, built like the existing cancel dialog.

**Complaints and complaint refunds** (`backend/complaints.py`, `backend/routes/complaints.py`, migration
`028_complaints_refunds.sql`). See [technical document §6.10](technical-document.md#610-complaints-and-complaint-refunds).
Customer: "Report a problem" link on My Orders and `ComplaintDialog`. Admin: a Complaints page in the existing
sidebar, styled like the delivery-problems page.

**Ratings, ETA, analytics.** See [technical document §6.11](technical-document.md#611-ratings-eta-and-analytics-additions).
Analytics adds one row of four existing `StatCard`s and one CSV option to the admin analytics page.

## 3. Business rules kept

- Cash is paid only at the cafeteria payment counter. Riders never collect the food payment; the rider's own
  cash delivery fee rule is unchanged. No conventional cash on delivery was added.
- Cancellation refunds, the 50% retention, rider compensation and settlements are unchanged.
- Complaint refunds follow the rule chosen on 13 Dec 2026: cafeteria at fault, delivered order, at most the food
  paid minus earlier refunds, once per order, to the wallet, from the cafeteria's balance. Wallet balances change
  only through `wallet_transactions` plus a balanced ledger journal with an idempotency key.
- No new fee, percentage or compensation policy was introduced.

## 4. Database migrations

| File | What it does |
| --- | --- |
| `027_auto_dispatch.sql` | `rider_presence`; offer columns and a one-live-offer-per-rider unique key on `courier_jobs`; new `job_offers` responses; five dispatch settings |
| `028_complaints_refunds.sql` | `complaints`, `complaint_events`, `complaint_evidence`; `refunds.kind` and `refunds.complaint_id` with unique keys; ledger kind `complaint_refund` |

No applied migration was edited.

## 5. Security and financial integrity

- Every new route has a role check and is listed in the contract test's role matrix; customers reach only their
  own complaints and evidence (404 otherwise), cafeterias only their own.
- Rider presence is rate limited, validated (accuracy, campus bounds, Online) and deleted on Offline or after an
  hour; it is never returned to customers or cafeterias.
- Lock order is kept (orders, then jobs, then users; wallet, then platform, then vendor). Concurrency limits are
  enforced by unique keys: one open complaint per order, one refund per complaint, one live offer per rider.
- A complaint refund can't exceed the eligible amount, can't repeat, and leaves `/api/admin/finance/reconcile`
  balanced (tested).
- No secrets were added to the repository.

## 6. Still needs outside configuration

- **PayHere: pending deployment, not operational.** It needs a public HTTPS deployment, a merchant account,
  sandbox testing and then live credentials. Nothing in this work enables it.
- **Email:** an SMTP server (`SMTP_*`).
- **Phone alerts:** VAPID keys for Web Push (PR 61).
- **Automatic assignment needs riders' location permission** in the browser; riders who refuse still get jobs
  from the open board.

## 7. Known limits

- The browser demo (mock mode) runs automatic assignment, live tracking and the ETA on a simulated GPS (labelled on
  screen) and complaints on demo data. Demo complaint photos are limited to 300 KB because they stay in the browser.
- Rider ranking uses straight-line or campus-route distance, not road traffic.
- Complaint evidence is limited to 3 photos per complaint.

## 8. Tests

See [docs/testing/test-execution-report.md](testing/test-execution-report.md), section "13 December 2026 run".
