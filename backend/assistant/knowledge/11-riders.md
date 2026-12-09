---
id: riders
title: Rider operations
roles: courier, admin, customer
source_files: backend/routes/courier.py, backend/courier_views.py, app/courier/page.tsx, app/register/rider/page.tsx
last_verified: 2026-12-09
---

## Becoming a rider
Register at /register/rider with your NIC or student ID and a driving licence or vehicle proof, confirm your email, and wait for an administrator to approve the application.

## Going online
On the rider Dashboard (/courier), switch Online to see and accept jobs. Switch Offline when you stop.

## Accepting jobs
Delivery Jobs (/courier/jobs) lists open jobs with the pickup cafeteria, the drop location, distance, number of items and the payout. Accept or decline. A rider can have one active delivery at a time (setting). If another rider accepted first, you are told the job was taken.

## Making the delivery
1. Go to the cafeteria and pick up the order; mark it picked up in Active Delivery (/courier/navigate).
2. Take it to the drop location.
3. Ask the customer for their 4-digit handover code and enter it to complete the delivery.
If you accept a job but do not collect it within 15 minutes, it goes back to the board.

## Earnings and payouts
Each delivery pays the rider fee set by J-Eats into your wallet when it is delivered. Earnings (/courier/earnings) shows today's and this week's earnings, your rating and history. Ask for a payout of up to your balance; an administrator approves it and pays by bank transfer.
