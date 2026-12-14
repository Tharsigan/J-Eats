---
id: policies
title: Policies and rules
roles: all
source_files: backend/order_flow.py, backend/common.py, backend/routes/orders.py, backend/finance.py
last_verified: 2026-12-14
---

## Settings that J-Eats administrators control
The weather setting (normal or rainy season) that picks the rider fee, the cash cutoff hour, whether ordering is open, how many active jobs a rider may have, how long before unaccepted orders are cancelled, how long a rider has to collect a job, when pre-order reminders are sent, and the on-time delivery target. Current values are shown in the app.

## Cancellation policy
Customers may cancel while an order is placed or accepted. After preparation starts, only the cafeteria or an administrator can cancel. A cancelled order's food is refunded 100% (see Refunds); the cancel dialog shows the amount first. If a cafeteria cancels after a rider accepted the delivery, the cafeteria pays the rider 100% of the delivery fee.

## Commission
J-Eats charges cafeterias no commission (0%): a cafeteria is paid the full food price of every order. Orders placed before this change keep the rate they were placed with. J-Eats takes nothing and pays nothing: no commission, no delivery fee and no promo money. Promo discounts come from cafeterias and are paid by them. The rider fee goes from the customer to the rider in cash.

## Reviews
One review per meal per order, from the customer who ordered it, after delivery.

## Privacy
Passwords are stored only as secure hashes. Verification documents are seen only by administrators. Joe's conversations are kept for 30 days and can be deleted at any time; Joe never receives your name, email, phone number or ID numbers.
