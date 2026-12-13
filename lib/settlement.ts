/**
 * Cancellation rules and cash delivery (owner's decisions, 11 Dec 2026). Mirrors backend/settlement.py.
 *
 * Food (the order total; the rider fee is never part of it):
 *   cancelled before the kitchen accepts          the customer gets back everything paid
 *   after acceptance, customer at fault            the cafeteria keeps 50%, the customer gets the rest
 *   cafeteria or J Eats at fault                   full refund
 * Rider, once they accepted the job: paid from the customer's wallet (customer at fault) or by the
 * cafeteria (cafeteria at fault).
 *
 * Cash delivery: the rider never carries food money. The food is paid in full at the cafeteria
 * counter and verified by its staff at least DIRECT_PAY_LEAD_MINUTES (30) before the delivery slot, or
 * the order is cancelled. The kitchen can't start it before that. The rider collects only the delivery fee.
 */
import { DIRECT_PAY_LEAD_MINUTES } from "./orderTiming";
import type { CancelQuote, Order } from "./types";

export { DIRECT_PAY_LEAD_MINUTES };

export const half = (n: number) => Math.round(n * 50) / 100;

/** A cash delivery order: the food is paid at the cafeteria counter. */
export const isCounterPaid = (o: Pick<Order, "payment" | "fulfillment">) => o.payment === "cash" && o.fulfillment === "delivery";

/** What was paid for the food so far. */
export function foodPaid(o: Order): number {
  if (o.payment === "wallet" || o.payment === "card" || isCounterPaid(o)) return o.paymentStatus === "paid" ? o.total : 0;
  return 0;
}

/** The split a customer's cancel would make now (the server's cancelQuote when it sends one). */
export function cancelPreview(o: Order): CancelQuote {
  if (o.cancelQuote) return o.cancelQuote;
  const paid = foodPaid(o);
  const kept = o.status === "placed" ? 0 : Math.min(paid, half(o.total));
  return {
    stage: o.status, fault: "customer", foodTotal: o.total, foodPaid: paid, cafeteriaKept: kept,
    customerRefund: paid - kept, riderCommitted: false, riderFee: 0, riderPayer: "none",
  };
}

/** The slot as a Date (local campus time), or undefined for an as-soon-as-possible order. */
export function scheduledAt(o: Pick<Order, "slot" | "scheduledFor" | "preOrder" | "createdAt">): Date | undefined {
  if (!o.slot && !o.preOrder) return undefined;
  const day = o.scheduledFor ?? (o.createdAt ?? new Date().toISOString()).slice(0, 10);
  const [hh, mm] = (o.slot || "12:00").split(":").map(Number);
  const at = new Date(`${day}T00:00:00`);
  at.setHours(hh, mm, 0, 0);
  return at;
}

/** The last moment the cafeteria may confirm a counter payment. */
export function payBy(o: Pick<Order, "slot" | "scheduledFor" | "preOrder" | "createdAt">): Date | undefined {
  const at = scheduledAt(o);
  return at ? new Date(at.getTime() - DIRECT_PAY_LEAD_MINUTES * 60_000) : undefined;
}

export const REFUND_SOURCE: Record<string, string> = {
  online: "card payment",
  wallet: "wallet payment",
  cafeteria_direct: "cash paid at the cafeteria",
};
