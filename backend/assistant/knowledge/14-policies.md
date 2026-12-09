---
id: policies
title: Policies and rules
roles: all
source_files: backend/order_flow.py, backend/common.py, backend/routes/orders.py, backend/finance.py
last_verified: 2026-12-09
---

## Settings that J-Eats administrators control
The delivery fee, the rider fee per delivery, the cash cutoff hour, whether ordering is open, how many active jobs a rider may have, how long before unaccepted orders are cancelled, how long a rider has to collect a job, when pre-order reminders are sent, and the on-time delivery target. Current values are shown in the app.

## Cancellation policy
Customers may cancel while an order is placed or accepted. After preparation starts, only the cafeteria or an administrator can cancel. Paid orders are refunded in full on cancellation.

## Commission
J-Eats keeps a commission on each cafeteria's food sales (10% by default). Promo discounts are paid by J-Eats, not by the cafeteria.

## Reviews
One review per meal per order, from the customer who ordered it, after delivery.

## Privacy
Passwords are stored only as secure hashes. Verification documents are seen only by administrators. Joe's conversations are kept for 30 days and can be deleted at any time; Joe never receives your name, email, phone number or ID numbers.
