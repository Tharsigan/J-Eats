---
id: delivery
title: Peer-to-peer delivery
roles: all
source_files: backend/routes/courier.py, backend/order_flow.py, backend/background.py, docs/technical-document.md
last_verified: 2026-12-09
---

## How delivery works
1. You choose Delivery at checkout and a campus location.
2. The cafeteria accepts and prepares the order and marks it ready.
3. The job appears on the job board of every online, approved rider. The first rider to accept gets it.
4. The rider collects the food (status out for delivery) and brings it to you.
5. You tell the rider your 4-digit handover code; the rider enters it and the order is delivered.
6. The rider is paid the rider fee, and you can rate the delivery.

## Delivery fee
A delivery fee set by J-Eats is added for each cafeteria in a delivery order. The current amount is shown at checkout.

## Delivery areas
Deliveries go to campus locations (faculties, halls, the library and similar). Customers can save campus delivery addresses on their Profile page or at checkout.

## If no rider takes the order
The job stays on the board until a rider accepts it. If a rider accepts but does not collect it within 15 minutes (setting), the job goes back to the board for other riders.

## Handover code problems
If the rider enters a wrong code five times, the handover locks and administrators are alerted. Check the code on Track Order.

## Location tracking
There is no live rider location or GPS map in J-Eats.
