---
id: refunds
title: Refunds
roles: customer, admin
source_files: backend/order_flow.py, backend/finance.py, backend/routes/wallet.py, backend/settlement.py, backend/complaints.py
last_verified: 2026-12-14
---

## When you get a refund
Cancelled orders are refunded 100% of the food price. You can cancel while the order is placed or accepted; once the cafeteria starts preparing it, you can't. If the cafeteria cancels, the refund goes back the way you paid: wallet credit, card refund, or cash handed back at the counter (a cash refund shows Refund pending until the staff confirm the handover; it never goes to the wallet). Orders no one accepts in time are cancelled and refunded in full. Wallet refunds arrive in the wallet at once; Wallet > Refunds lists every refund on your orders. A card payment that arrives after the order was cancelled is also refunded. These rules may change: the app's cancel dialog always shows the exact amount before you confirm.

## Cash orders
A cancelled cash order had no charge, so there is nothing to refund.

## Refunds for problems with a delivered order
Report the problem from My Orders ("Report a problem"), or ask Joe to prepare the report for you. A J-Eats administrator investigates. If the cafeteria was at fault, the admin may refund up to what you paid for the food (less any earlier refund), once per order, to your J-Eats wallet. Joe cannot approve or make refunds.
