---
id: troubleshooting
title: Troubleshooting common problems
roles: all
source_files: backend/routes/orders.py, backend/routes/auth.py, lib/api/client.ts
last_verified: 2026-12-14
---

## "Your account is under review"
An administrator has not approved your registration yet. Make sure you clicked the email confirmation link; the application only reaches administrators after that.

## I didn't get the confirmation or reset email
Check spam. You can ask for the confirmation email again from the "check your email" screen shown after registering or when signing in to an unconfirmed account. Reset links expire after 30 minutes and only the newest one works.

## "Cash orders close at 11:00"
Same-day cash orders close at the daily cash cutoff (11:00 by default). After it, pay with your wallet (card only where online payments are switched on), or make it a pre-order for a later day and pay cash then. The checkout shows this reason under the payment buttons. Cash delivery has its own rule instead: pay the food at the cafeteria counter before the slot (see Ordering).

## "Wallet balance is too low"
Top up on the Wallet page (when online top-ups are switched on), or pay cash at the counter. Part of the balance may be set aside as a rider-fee guarantee for a recent delivery.

## "Item is sold out" or "Only N left"
Stock changed while you were checking out. Lower the quantity or choose another item.

## "The cafeteria is closed right now"
That cafeteria has switched itself closed. Choose another cafeteria or pre-order.

## "Ordering is temporarily paused"
An administrator paused ordering. Try again later.

## "This order can no longer be cancelled"
The kitchen has started preparing it. Contact the cafeteria.

## The app says it cannot reach the server
The J-Eats server may be down or your connection dropped. Refresh and try again later.
