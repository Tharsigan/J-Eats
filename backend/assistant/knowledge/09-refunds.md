---
id: refunds
title: Refunds
roles: customer, admin
source_files: backend/order_flow.py, backend/finance.py, backend/routes/wallet.py, backend/settlement.py, backend/complaints.py
last_verified: 2026-12-14
---

## When you get a refund
Refunds for cancelled orders are automatic and follow who caused the cancellation. Before the cafeteria accepts an order, everything paid for the food is refunded. After it accepts: if the cafeteria or J-Eats is at fault, you get a full refund; if you cancel, the cafeteria keeps 50% of the food price (never the rider fee) and the rest is refunded. Orders no one accepts in time are cancelled and refunded in full. Wallet refunds arrive in the wallet at once; Wallet > Refunds lists every refund on your orders. A card payment that arrives after the order was cancelled is also refunded. These rules may change: the app's cancel dialog always shows the exact amount before you confirm.

## Cash orders
A cancelled cash order had no charge, so there is nothing to refund.

## Refunds for problems with a delivered order
Report the problem from My Orders ("Report a problem"), or ask Joe to prepare the report for you. A J-Eats administrator investigates. If the cafeteria was at fault, the admin may refund up to what you paid for the food (less any earlier refund), once per order, to your J-Eats wallet. Joe cannot approve or make refunds.
