---
id: complaints
title: Reporting a problem with an order (complaints)
roles: customer, admin, cafeteria
source_files: backend/complaints.py, backend/routes/complaints.py, database/migrations/028_complaints_refunds.sql
last_verified: 2026-12-14
---

## How to report a problem
On My Orders (/customer/orders), open the order and tap "Report a problem". Choose what went wrong (missing item, wrong item, food quality, late delivery, rider conduct, refund problem, payment problem or other), describe it, and optionally attach up to 3 photos or PDFs. You can only report your own orders. Joe can prepare the report for you; you confirm it on the card.

## What happens next
A J-Eats administrator reads every report. It moves from open to investigating, then resolved or rejected, and the admin's answer (and the reason for a rejection) shows on the report. You can add messages and evidence while it is open. Cafeterias see reports about their own orders, without your contact details.

## Refunds from a report
Only when the cafeteria was at fault on a delivered order. The admin may refund up to what you paid for the food minus any earlier refund, once per order, to your J-Eats wallet; it comes off the cafeteria's J-Eats balance. A cancelled order's money follows the cancellation rules instead, and the rider's cash fee is never part of a complaint refund.
