---
id: cafeterias
title: Cafeterias, queues and opening times
roles: all
source_files: backend/routes/menu.py, backend/kitchen_queue.py, backend/routes/cafeteria.py, app/cafeteria/page.tsx
last_verified: 2026-12-09
---

## Cafeteria information
Each cafeteria shows its name, campus location, whether it is open now and its opening hours. The cafeteria staff switch "open" on and off themselves.

Opening hours: every cafeteria opens at 6:00 AM and closes at 8:00 PM unless its cafeteria admin changes the times on the cafeteria dashboard. Admins can set any opening time and an earlier closing time, but no cafeteria can stay open after 8:00 PM; that limit is strict. Customers can only book time slots inside a cafeteria's opening hours, so the latest slot is 7:00 PM. Before its opening time a cafeteria shows "Opens at ...", and orders for later slots that day still work.

## Live queue and waiting time
Explore shows each cafeteria's live queue: the walk-in line (set by the cafeteria) plus online orders being prepared. The wait estimate is about 1.5 minutes per person in the walk-in line plus the remaining preparation time of orders in the kitchen, shared across about 3 orders cooked at once. On Track Order, customers also see how many orders are ahead of theirs.

## Cleanliness rating
Customers can rate a cafeteria's cleanliness after an order. The average shows on the cafeteria.

## For cafeteria staff: running the kitchen
Cafeteria staff see new orders on Kitchen Orders (/cafeteria/orders). Each order moves: accept, then start preparing, then mark ready. Pickup orders are marked collected at the counter; delivery orders are handed to a rider. Staff can reject an order with a reason, which cancels and refunds it.

## For cafeteria staff: menu and stock
On Menu (/cafeteria/menu) staff add and edit items, prices, photos, dietary labels and allergens, set stock, hide items, set a low-stock alert level (default 3) and an optional daily opening stock. Every stock change is recorded.

## For cafeteria staff: earnings
Cafeteria earnings (/cafeteria/earnings) show sales and commission. J-Eats charges cafeterias no commission: a cafeteria is paid the full food price of every order. Orders placed before this change keep the rate they were placed with. J-Eats pays cafeterias by bank transfer (settlements).

## Registering a cafeteria
A cafeteria registers at /register/cafeteria with its tender approval letter and food handling or business registration certificate. An administrator approves it and links the account to the cafeteria.
