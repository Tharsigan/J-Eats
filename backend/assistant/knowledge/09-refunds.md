---
id: refunds
title: Refunds
roles: customer, admin
source_files: backend/order_flow.py, backend/finance.py, backend/routes/wallet.py
last_verified: 2026-12-09
---

## When you get a refund
Refunds are automatic. A paid order (wallet or card) is refunded in full when it is cancelled: by you, by the cafeteria (rejected), by an administrator, or automatically when no one accepts it in time. Wallet payments go back to the wallet at once and show as a refund in the wallet history. A card payment that arrives after the order was cancelled is also refunded.

## Cash orders
A cancelled cash order had no charge, so there is nothing to refund.

## Asking for a refund in other cases
J-Eats has no refund request form. For a problem with a delivered order (wrong or missing food), contact the cafeteria or J-Eats support at hello@jeats.lk with your order number. Only administrators can make manual refunds; Joe cannot approve or make refunds.
