---
id: tracking
title: Order statuses and tracking
roles: all
source_files: backend/order_flow.py, components/orders/TrackOrderView.tsx, backend/kitchen_queue.py, backend/routes/tracking.py, backend/order_eta.py, backend/routes/chat.py
statuses: placed, accepted, preparing, ready, out_for_delivery, delivered, cancelled
last_verified: 2026-12-14
---

## Order statuses
- placed: the order was sent to the cafeteria and is waiting to be accepted.
- accepted: the cafeteria accepted it.
- preparing: the kitchen is making it.
- ready: the food is ready. Pickup orders can be collected; delivery orders wait for a rider.
- out_for_delivery: a rider has picked it up and is bringing it.
- delivered: collected at the counter (pickup) or handed over to you (delivery).
- cancelled: cancelled by you, the cafeteria, an administrator, or automatically. The reason is shown.

## Tracking an order
Track Order (/customer/track) shows your latest active order: its status, timeline with times, the cafeteria, the rider's name once a rider accepts a delivery, your pickup token or handover code, and how many orders are ahead in the kitchen with an estimated wait. Notifications tell you when the status changes.

## Live rider location
While your delivery is out for delivery, Track Order shows the rider on the campus map, but only for your own order, only while the rider shares their location on campus and the position is recent, and it stops when the order is delivered. Arrival times are estimates. You can call the rider from Track Order once one has accepted, share your own location with your rider for 5, 15 or 30 minutes, and change the drop-off point before the rider picks up the food.

## Order chat
Each order has a chat between you, the rider and the cafeteria on Track Order. Messages can be reported if they are inappropriate.

## When the rider arrives
Tell the rider your 4-digit handover code (shown on Track Order). The rider enters it to complete the delivery. Never share the code before the rider is with you.
