/**
 * Checkout rules (same as backend/order_rules.py, same words):
 *  - a cart holds food from one canteen;
 *  - a customer has at most MAX_ACTIVE_ORDERS live orders. A pre-order for a later
 *    day doesn't count until its day, and placing one isn't capped.
 *  - SAME_CANTEEN_LIVE_ORDERS_OK: the two live orders may come from the same canteen.
 */
import type { CartLine, Order, OrderStatus } from "./types";

export const MAX_ACTIVE_ORDERS = 2;
export const SAME_CANTEEN_LIVE_ORDERS_OK = true;
const LIVE: OrderStatus[] = ["placed", "accepted", "preparing", "ready", "out_for_delivery"];

function isoToday(now: Date) {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

export function countsAsLive(o: Pick<Order, "status" | "preOrder" | "scheduledFor">, now: Date = new Date()): boolean {
  if (!LIVE.includes(o.status)) return false;
  return !(o.preOrder && o.scheduledFor && o.scheduledFor.slice(0, 10) > isoToday(now));
}

/** The canteen a cart belongs to: the first line that knows its vendor. */
export function cartVendor(lines: CartLine[]): { id: string; name?: string } | null {
  const l = lines.find((x) => x.vendorId);
  return l?.vendorId ? { id: l.vendorId, name: l.vendorName } : null;
}

/** Why `vendorId`'s food can't join this cart, or null. */
export function cartConflict(lines: CartLine[], vendorId: string | undefined): { id: string; name?: string } | null {
  if (!vendorId) return null;
  const current = cartVendor(lines);
  return current && current.id !== vendorId ? current : null;
}

export function mixedCartMessage(a: string, b: string) {
  return `Your cart has food from ${a} and ${b}. A cart can hold one canteen: order from one, then start a new cart for the other.`;
}

export function liveCapMessage(n: number) {
  return `You already have ${n} live orders. You can order again once one is delivered, collected or cancelled.`;
}

export function sameCanteenMessage(name: string) {
  return `You already have a live order from ${name}. Wait for it to be delivered or collected, or order from another canteen.`;
}

/** The message that blocks checkout, or null. `orders`: the customer's orders. */
export function liveOrderBlock(
  orders: Pick<Order, "status" | "preOrder" | "scheduledFor" | "vendorId">[],
  cartVendorId: string | undefined,
  cartVendorName: string,
  forToday = true,
  now: Date = new Date(),
): string | null {
  if (!forToday) return null;
  const live = orders.filter((o) => countsAsLive(o, now));
  if (live.length >= MAX_ACTIVE_ORDERS) return liveCapMessage(live.length);
  if (!SAME_CANTEEN_LIVE_ORDERS_OK && cartVendorId && live.some((o) => o.vendorId === cartVendorId)) {
    return sameCanteenMessage(cartVendorName);
  }
  return null;
}
