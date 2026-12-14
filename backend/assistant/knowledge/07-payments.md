---
id: payments
title: Payments, PayHere and payment problems
roles: customer, courier, admin
source_files: backend/payments.py, backend/routes/wallet.py, backend/routes/orders.py, docs/technical-document.md
last_verified: 2026-12-14
---

## Ways to pay
- J-Eats wallet: paid at once from your balance. If the balance is too low, top up first.
- Card: not available yet. Online card payments and online wallet top-ups are switched off for now; when they are turned on they will go through PayHere, Sri Lanka's payment gateway, in rupees. J-Eats never sees or stores your card number.
- Cash: paid only at the cafeteria counter, never to the rider (the rider collects only their own delivery fee). Cash pickup closes at the daily cash cutoff hour (11:00 by default) for same-day orders, except pre-orders; cash delivery is paid at the counter before the slot (see Ordering).

## Payment status
Each order shows a payment status: paid, pending (cash not yet paid, or a card payment still being confirmed) or refunded.

## How card payments work
When you pay by card, you are sent to PayHere's page to pay. PayHere tells J-Eats when the payment succeeds; only then is the cafeteria told about the order. If the card payment fails, the order is cancelled and its stock released. A test mode ("simulated") marks payments as paid without charging anything; it is only used by the automated tests and never on the real service.

## If a payment failed or seems stuck
1. Check the order's payment status on My Orders.
2. If it failed, the order was cancelled and nothing was charged; you can order again with another method.
3. If money left your bank but the order shows cancelled, J-Eats refunds payments that arrive after a cancel. Contact hello@jeats.lk with the order number if it does not appear.

## Card payments not available
Online payments are switched off for now, so checkout and the wallet say "Online payments aren't available yet. Pay with your wallet or cash."
