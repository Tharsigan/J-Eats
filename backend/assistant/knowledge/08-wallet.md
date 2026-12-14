---
id: wallet
title: The J-Eats wallet
roles: customer, courier
source_files: backend/routes/wallet.py, backend/wallet_views.py, app/customer/wallet/page.tsx, backend/routes/courier.py
last_verified: 2026-12-14
---

## What the wallet is
Every account has a J-Eats wallet in rupees. Customers use it to pay for orders. For delivery orders the wallet must keep the rider fee free as a guarantee until 24 hours after delivery; the Wallet page shows how much is set aside. Riders are paid their fee in cash; their wallet receives a fee only when an administrator approves an unpaid-fee report.

## Topping up
Open Wallet (/customer/wallet), enter an amount between Rs. 100 and Rs. 50,000 and pay by card. The balance updates when the payment succeeds. Online card top-ups are switched off until J-Eats turns on its payment gateway; the Wallet page says so when they are unavailable.

## Wallet history
The wallet page lists every transaction (top-ups, payments, refunds, donations, earnings and withdrawals) with filters for Top-ups, Payments and Refunds.

## Low balance
The wallet is optional: no order needs a wallet balance, and nothing is held in it for the rider's fee. A wallet-paid order needs only the food total in the balance; otherwise pay cash at the counter.

## For riders: getting your earnings
Riders see earnings on Earnings (/courier/earnings) and can ask for a payout of up to their wallet balance. An administrator approves it and sends the money by bank transfer. Only one payout request can wait at a time.
