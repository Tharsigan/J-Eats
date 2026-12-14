# What Joe 2.0 can and cannot do

Every capability below is backed by a tool that reads the database or calls an
existing J-Eats API route as the signed-in user. "Action" means Joe prepares
it and the user must press **Confirm** on the card; Joe never acts on its own.

## Everyone

| Capability | Tool | Gemini needed? |
| --- | --- | --- |
| Explain how J-Eats works, rules, policies, troubleshooting | `search_help` | yes (cached per role and language) |
| Search food by name, category, price, dietary label | `search_menu` | router for simple searches |
| Ranked recommendations by budget, diet, category, history | `recommend_food` | router for "under Rs. N" |
| Current details of items shown earlier | `get_menu_items` | yes |
| Cafeterias open now, queue and wait | `list_cafeterias` | router |
| Fees and settings | `get_platform_info` | yes |
| Greetings and "what can you do" | router | no |

## Customer

| Capability | Tool | Kind |
| --- | --- | --- |
| Order status, timeline, queue position | `get_my_order`, `get_my_orders` | read (router: "track my order") |
| Order history | `get_my_orders` | read |
| Can I cancel? (rules only; the Cancel button does it) | `check_cancellation` | read |
| Wallet balance and history | `get_my_wallet` | read (router) |
| Payment status of an order or top-up | `get_payment_status` | read |
| Saved dietary preferences | `get_my_preferences` | read |
| What is in my cart, re-priced from the database | `get_cart` | read (router on the cart page) |
| Slots for a day, my delivery fee, payment methods, cash cutoff | `get_delivery_options` | read |
| My complaints and their status | `get_my_complaints` | read |
| Add food to the cart | `prepare_add_to_cart` | **action** (browser cart) |
| Place an order (pickup, delivery or pre-order) | `prepare_order` | **action** → `POST /api/orders` |
| Report a problem with an order | `prepare_complaint` | **action** → `POST /api/orders/<id>/complaints` |

The order card is editable (quantity, pickup or delivery, slot, payment method,
saved address or campus drop-off point) with no Gemini call per change. The
order is placed only after Confirm, by the same route checkout uses, and Joe
reports the real order id and status read back from the database.

## Rider

| Capability | Tool | Kind |
| --- | --- | --- |
| Jobs I can take now (respects Online, offers, declines) | `get_available_jobs` → `GET /api/courier/jobs` | read (router) |
| My live deliveries and route plan | `get_my_deliveries` → `GET /api/courier/deliveries` | read (router) |
| Current job | `get_my_active_job` | read |
| Earnings today and this week, balance, pending payout | `get_my_earnings` | read (router) |
| Delivery history | `get_delivery_history` | read |
| Accept, decline, release or mark picked up | `prepare_job_action` | **action** → `/api/courier/jobs/<id>/...` |

Not available: completing a delivery (needs the customer's handover code,
which should not pass through a chat), switching Online, payouts.

## Cafeteria

| Capability | Tool | Kind |
| --- | --- | --- |
| Today's orders by status, queue, low stock | `get_my_kitchen_summary` | read (router) |
| Incoming and active orders | `get_incoming_orders` → `GET /api/cafeteria/orders` | read |
| One order's lines and timeline (my cafeteria only) | `get_kitchen_order` | read |
| Sales, top items, busiest hours for today, week or month | `get_sales_summary` → `GET /api/cafeteria/analytics` | read |
| Menu with stock and availability | `get_menu_status` | read |
| Move an order to its next kitchen step | `prepare_order_step` | **action** → `POST /api/cafeteria/orders/<id>/status` |

Not available: rejecting orders, editing the menu or stock, confirming
counter payments (money and judgement steps stay on the dashboard).

## Admin

| Capability | Tool | Kind |
| --- | --- | --- |
| Orders, revenue, cancellations, customers for a period | `get_platform_stats` → `GET /api/admin/analytics` | read (router: "how many orders today") |
| Live operations: pending, cooking, unassigned jobs, riders online | `get_operations_now` | read |
| Popular items and categories | `get_platform_stats` | read |
| Delivery statistics (times, on-time rate, riders) | `get_delivery_stats` | read |
| Operational issues: open complaints, delivery problems, fee claims, stale orders, low stock | `get_operational_issues` | read |
| User activity: registrations, approvals waiting, riders online | `get_user_activity` | read |

Admins get no write actions through Joe.

## What Joe never does

- Read or change another user's orders, wallet, jobs or kitchen.
- Write SQL, run code, or call a route that isn't on its allow-list.
- Cancel orders, refund, move money, top up, change settings or approve
  anyone.
- Say an action happened before the server confirmed it.
- Make up prices, stock, ratings, nutrition, fees or wait times: values in the
  reply and on cards come from the database.

## Languages

English and Tamil (router templates and Gemini replies); Sinhala replies from
Gemini stay beta, as in Joe 1.
