---
id: payments
title: Payments, PayHere and payment problems
roles: customer, courier, admin
source_files: backend/payments.py, backend/routes/wallet.py, backend/routes/orders.py, docs/technical-document.md
last_verified: 2026-12-09
---

## Ways to pay
- J-Eats wallet: paid at once from your balance. If the balance is too low, top up first.
- Card: through PayHere, Sri Lanka's payment gateway, in rupees. J-Eats never sees or stores your card number.
- Cash: pay at the counter or to the rider. Cash orders close at the daily cash cutoff hour (11:00 by default), except pre-orders.

## Payment status
Each order shows a payment status: paid, pending (cash not yet paid, or a card payment still being confirmed) or refunded.

## How card payments work
When you pay by card, you are sent to PayHere's page to pay. PayHere tells J-Eats when the payment succeeds; only then is the cafeteria told about the order. If the card payment fails, the order is cancelled and its stock released. A test mode ("simulated") marks payments as paid without charging anything; this is used in development.

## If a payment failed or seems stuck
1. Check the order's payment status on My Orders.
2. If it failed, the order was cancelled and nothing was charged; you can order again with another method.
3. If money left your bank but the order shows cancelled, J-Eats refunds payments that arrive after a cancel. Contact hello@jeats.lk with the order number if it does not appear.

## Card payments not available
If card payments are not set up on the server, checkout says card payments are not available right now. Pay with your wallet or cash.
