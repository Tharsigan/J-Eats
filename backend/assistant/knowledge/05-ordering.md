---
id: ordering
title: Placing, changing and cancelling orders
roles: customer, admin
source_files: backend/routes/orders.py, backend/order_flow.py, app/customer/pre-orders/page.tsx, app/customer/orders/page.tsx, components/orders/TrackOrderView.tsx
last_verified: 2026-12-14
---

## How to order food
1. Open Explore Food (/customer/explore) and open a meal.
2. Choose the quantity and spice level, add a note if you like, and add it to the cart.
3. Open the cart (the bag icon, /customer/pre-orders) to check out.
4. Choose Delivery, Pickup or Pre-order, a time slot, and for delivery a campus location (or a saved address).
5. Optionally enter a promo code.
6. Choose to pay with your J-Eats wallet, card or cash, and place the order.
A cart with items from several cafeterias becomes one order per cafeteria. Prices and stock are checked again when you place the order.

## Pickup, delivery and pre-orders
- Pickup: collect the food at the cafeteria counter. You get a pickup token number for the day.
- Delivery: a student rider brings it to the campus location you chose. You pay the rider a rider fee in cash at the door (one per cafeteria; see Delivery), and your wallet must keep that amount free as a guarantee. You get a 4-digit handover code that you tell the rider when they arrive.
- Pre-order: order now for a time slot on another day (pickup or delivery). You get a reminder before the slot.

## Time slots
Orders use time slots through the day (for example 12:00 or 12:30). Checkout shows how busy each slot is ("2 left", "Fully booked"). An order must be placed at least 30 minutes before its slot (60 minutes for pre-orders and pay-at-the-cafeteria deliveries), so the kitchen has time to prepare it; slots closer than that are not offered. If today's slots are full or too soon, choose a later slot or Pre-order for another day.

## One cafeteria per cart, two live orders
A cart holds food from one cafeteria; to order from another, place this order and start a new cart. You can have at most 2 live orders (placed, being prepared, ready or on the way); pre-orders for a later day don't count until their day.

## Cash orders
Cash is paid only at the cafeteria's payment counter, never to the rider. Cash pickup orders close at the cash cutoff hour set by J-Eats each day (11:00 by default) for same-day orders; pre-orders can still use cash. Cash delivery works for one cafeteria at a time: choose a slot at least an hour away and pay the food at that cafeteria's counter, where staff confirm it at least 30 minutes before the slot, or the order is cancelled. The rider only collects their own cash fee, and your wallet must keep that fee free as a guarantee. Cash delivery needs wallet top-ups to be switched on.

## Ordering paused
An administrator can pause all ordering, for example during a campus event. Then new orders are refused until it reopens.

## Changing an order
You cannot change the items in an order after placing it. While the order is still "placed" (the cafeteria has not accepted it), you can change its time slot (reschedule) on My Orders (/customer/orders), to a slot at least 30 minutes away. Otherwise cancel it, if still allowed, and order again.

## Cancelling an order
Customers can cancel while the order is "placed" or "accepted". Once the cafeteria starts preparing it, only the cafeteria or an administrator can cancel it. Cancel from My Orders (/customer/orders) or Track Order (/customer/track); the dialog shows exactly what will be refunded (see Refunds). The cafeteria can also reject an order with a reason, which cancels and refunds it.

## Orders nobody accepts
If the cafeteria does not accept an order within 20 minutes (setting), J-Eats cancels and refunds it automatically. Pre-orders get until their slot time.

## Promo codes
J-Eats offers no promo codes. Cafeterias create their own codes on their Promos page: a percentage or a fixed amount off that cafeteria's food, with conditions such as a minimum subtotal, first order only, or a use limit. The cafeteria pays the discount. A code works only on that cafeteria's items. Older J-Eats codes such as FIRSTBITE and CAMPUSCREW no longer work.

## Previous orders
My Orders (/customer/orders) lists all your orders with filters (Active, Pre-Orders, Completed, Cancelled). Open one to see its items, timeline, receipt, and to rate it after delivery.
