---
id: cafeteria-dashboard
title: The cafeteria workspace
roles: cafeteria, admin
source_files: app/cafeteria/page.tsx, app/cafeteria/orders/page.tsx, app/cafeteria/menu/page.tsx, backend/routes/cafeteria.py, backend/routes/orders.py, backend/routes/promotions.py
last_verified: 2026-12-14
---

## Pages
- Dashboard (/cafeteria): today's orders, queue and sales at a glance.
- Orders (/cafeteria/orders) and Queue (/cafeteria/queue): tickets by status; move each order one step (accept, start preparing, ready, collected); reject with a reason the customer sees; confirm counter payments and counter top-ups; the walk-in queue slider.
- Menu (/cafeteria/menu): items, prices, stock, low-stock threshold, daily opening stock, hide or show items. Sold-out items hide automatically and come back on restock.
- Earnings (/cafeteria/earnings): sales, analytics, settlements.
- Reviews, Promos (promo codes), Promotions (Explore ads that an admin approves, and featured foods), Profile (hours).

## Kitchen steps
placed → accepted → preparing → ready → collected (pickup) or out for delivery (a rider picks it up). Orders not accepted within 20 minutes are cancelled and refunded automatically. Rejecting an order needs a reason and refunds the customer.

## What Joe can do for cafeterias
Summarise today's orders and queue, list incoming orders, show an order's items and timeline, report sales, popular items and busy hours for today, the week or the month, check stock, and prepare the next kitchen step on an order for you to confirm. Rejecting orders, menu edits and payment confirmations stay on the dashboard.
