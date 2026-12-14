---
id: rider-dashboard
title: The rider workspace
roles: courier, admin
source_files: app/courier/page.tsx, app/courier/jobs/page.tsx, app/courier/navigate/page.tsx, app/courier/earnings/page.tsx, backend/routes/courier.py
last_verified: 2026-12-14
---

## Pages
- Dashboard (/courier): the Online switch, today's deliveries and earnings, offers made to you.
- Delivery Jobs (/courier/jobs): open jobs you can take, jobs offered to you, your accepted jobs and history.
- Active Delivery (/courier/navigate): pickup, route on the campus map, location sharing, "I've arrived", handover code entry, problem report.
- Campus map (/courier/map), Earnings (/courier/earnings) and Profile (/courier/profile, including your mobile number).

## Picking up and completing
At the counter, mark the job picked up. When you carry two or more orders from the same counter, enter the counter number written on the bag so the right bag goes with the right order. At the drop-off, ask the customer for their 4-digit handover code and enter it. Five wrong codes lock the handover and alert admins.

## If you can't finish a delivery
Use "Report a problem" on Active Delivery (customer not answering, address problem, refused, other). It moves no money: a J-Eats admin tells you to retry or cancels the order. If you accepted a job but can't do it before pickup, hand it back so another rider can take it. If a cafeteria cancels an order after you accepted its delivery, the cafeteria pays you 100% of that order's delivery fee into your wallet (shown as pending if its balance is short, until an admin settles it); a customer's own cancel pays nothing.

## What Joe can do for riders
Show jobs you can take, your live deliveries and earnings, and prepare accepting, declining, handing back or marking a job picked up for you to confirm. Completing a delivery always happens on Active Delivery with the customer's code.
