---
id: tracking
title: Order statuses and tracking
roles: all
source_files: backend/order_flow.py, components/orders/TrackOrderView.tsx, backend/kitchen_queue.py
statuses: placed, accepted, preparing, ready, out_for_delivery, delivered, cancelled
last_verified: 2026-12-09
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

## What tracking cannot show
J-Eats has no live GPS. It cannot show where the rider is on a map or an exact arrival time. It shows the status (for example out for delivery) and the rider's name. The campus map only shows campus locations.

## When the rider arrives
Tell the rider your 4-digit handover code (shown on Track Order). The rider enters it to complete the delivery. Never share the code before the rider is with you.
