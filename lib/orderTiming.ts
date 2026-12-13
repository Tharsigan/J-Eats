/**
 * Order timing rules, in minutes of campus time. Mirrors backend/config.py (the API enforces them;
 * the pages only use them to explain and to grey out what the API would refuse).
 *
 * Example, 12:00 delivery paid at the cafeteria counter:
 *   11:00  last moment to place it            (SLOT_LEAD_MINUTES)
 *   11:30  the cafeteria must have verified the counter payment, or the order is cancelled
 *                                             (DIRECT_PAY_LEAD_MINUTES)
 *   12:00  delivery
 * The kitchen may start it from 11:00 (PREP_LEAD_MINUTES), once the payment is verified.
 */
export const SLOT_LEAD_MINUTES = 60; // pre-orders and pay-at-the-cafeteria delivery
export const SAME_DAY_SLOT_LEAD_MINUTES = 30; // any other order with a slot
export const DIRECT_PAY_LEAD_MINUTES = 30;
export const PREP_LEAD_MINUTES = 60;
