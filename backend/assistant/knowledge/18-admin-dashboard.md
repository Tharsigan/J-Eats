---
id: admin-dashboard
title: The admin workspace
roles: admin
source_files: app/admin/page.tsx, app/admin/analytics/page.tsx, backend/routes/admin.py, backend/routes/admin_ops.py, backend/routes/analytics.py, backend/routes/finance.py
last_verified: 2026-12-14
---

## Pages
- Overview (/admin): today's numbers, live orders (change status, cancel with a fault, assign a rider), settings (fees and rain mode, cash cutoff, ordering on or off, timings, rider capacity).
- Approvals (/admin/approvals) and Users (/admin/users): new accounts with their documents; suspend or restore accounts.
- Reports (/admin/analytics): revenue, trend, top items and categories, cafeterias, kitchen and delivery times, riders, retention, finance, complaints, CSV export, and Joe's usage with the on/off switch.
- Finance, Ledger, Refunds: balances, reconciliation, settlements to cafeterias, rider payouts, refunds to send.
- Complaints, Delivery problems, Rider fees (fee claims), Events, Ads, Logs.

## What Joe can do for admins
Report orders, sales, popular food, deliveries and user activity for today, the week or the month; show what is happening right now; and list what needs attention (open complaints, delivery problems, fee claims, orders waiting too long, ready orders without a rider, sold-out items, payouts and approvals waiting). Joe makes no changes for admins.
