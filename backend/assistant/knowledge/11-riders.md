---
id: riders
title: Rider operations
roles: courier, admin, customer
source_files: backend/routes/courier.py, backend/courier_views.py, app/courier/page.tsx, app/register/rider/page.tsx, backend/dispatch.py, backend/batching.py
last_verified: 2026-12-14
---

## Becoming a rider
Register at /register/rider with your NIC or student ID and a driving licence or vehicle proof, confirm your email, and wait for an administrator to approve the application.

## Going online
On the rider Dashboard (/courier), switch Online to see and accept jobs. Switch Offline when you stop.

## Accepting jobs
Delivery Jobs (/courier/jobs) lists open jobs with the pickup cafeteria, the drop location, distance, number of items and the cash fee. Accept or decline. J-Eats may also offer a job straight to you (the nearest free rider with a recent location): it shows "Offered to you" with a countdown; if you don't answer, it moves to another rider and then to the open board. You need a saved mobile number to accept. A rider can hold several deliveries at once, up to the limit an administrator sets (never more than 10); J-Eats only groups orders from the same or a nearby cafeteria whose food is ready at about the same time, and Active Delivery shows the recommended order of stops. If another rider accepted first, you are told the job was taken.

## Making the delivery
1. Go to the cafeteria and pick up the order; mark it picked up in Active Delivery (/courier/navigate).
2. Take it to the drop location.
3. Ask the customer for their 4-digit handover code and enter it to complete the delivery.
If you accept a job but do not collect it within 15 minutes, it goes back to the board.

## Earnings and payouts
The customer pays you the rider fee in cash at the door, for every delivery, even when the food was paid from the wallet. J-Eats pays riders nothing and takes nothing from the fee. The fee is Student Rs. 20 (rainy season Rs. 30), lecturer or academic staff Rs. 50 (rainy Rs. 60), non-academic staff Rs. 10 (rainy Rs. 30); a job shows how much to collect. If the customer does not pay, open the delivered job on Delivery Jobs within 24 hours and tap "Customer didn't pay the fee". A J-Eats administrator reviews it; if approved, the fee is moved from the customer's wallet to your wallet. Earnings (/courier/earnings) shows your wallet, rating and history. Ask for a payout of up to your wallet balance; an administrator approves it and pays by bank transfer.
