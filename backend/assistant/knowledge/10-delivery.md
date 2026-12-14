---
id: delivery
title: Peer-to-peer delivery
roles: all
source_files: backend/routes/courier.py, backend/order_flow.py, backend/background.py, docs/technical-document.md
last_verified: 2026-12-14
---

## How delivery works
1. You choose Delivery at checkout and a campus location.
2. The cafeteria accepts and prepares the order and marks it ready.
3. The job appears on the job board of every online, approved rider. The first rider to accept gets it.
4. The rider collects the food (status out for delivery) and brings it to you.
5. You tell the rider your 4-digit handover code; the rider enters it and the order is delivered.
6. You pay the rider the rider fee in cash, and you can rate the delivery.

## Delivery fee
Delivery has a rider fee that you pay the rider in cash at the door, never online, even if the food was paid from your wallet. J-Eats takes nothing from it. It is Student Rs. 20 (rainy season Rs. 30), lecturer or academic staff Rs. 50 (rainy Rs. 60), non-academic staff Rs. 10 (rainy Rs. 30). A J-Eats administrator switches between normal and rainy-season rates. Several items from one cafeteria pay one fee; items from two cafeterias at the same time are two orders and two fees. Nothing is held in your wallet for it. If you don't pay the rider, the rider can report it within 24 hours; an administrator reviews it and may record it as a charge you owe, collected in cash or from money already in your wallet.

## Delivery areas
Deliveries go to campus locations (faculties, halls, the library and similar). Customers can save campus delivery addresses on their Profile page or at checkout.

## If no rider takes the order
The job stays on the board until a rider accepts it. If a rider accepts but does not collect it within 15 minutes (setting), the job goes back to the board for other riders.

## Handover code problems
If the rider enters a wrong code five times, the handover locks and administrators are alerted. Check the code on Track Order.

## Location tracking
During a delivery the customer sees the rider on the campus map on Track Order (their own order only, while the rider shares location on campus). Riders share their location only while they hold a job. Drop-off points are verified campus places; a customer can also drop a pin, which J-Eats moves to the nearest drop-off point or campus path within 60 metres.
