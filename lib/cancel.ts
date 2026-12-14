import type { CancelRole, Order, OrderStatus } from "./types";

/**
 * Who may cancel an order, and when. Mirrors TRANSITIONS in backend/order_flow.py:
 *  - customers until the kitchen starts preparing (placed, accepted);
 *  - the cafeteria until the food leaves with a rider (placed .. ready), always with a reason;
 *  - J Eats support (admin) any active order, with a reason and who caused it.
 * The money follows lib/settlement.ts: every cancel refunds 100% of the food paid. Customers can
 * cancel only before the kitchen starts preparing; accepting alone does not stop a cancel.
 */
export const CANCELLABLE: Record<CancelRole, OrderStatus[]> = {
  customer: ["placed", "accepted"],
  cafeteria: ["placed", "accepted", "preparing", "ready"],
  admin: ["placed", "accepted", "preparing", "ready", "out_for_delivery"],
};

/** Shown to the customer once the kitchen has started (the API refuses the cancel with the same words). */
export const PREP_STARTED_MESSAGE =
  "Your cafeteria has started preparing your food. Orders cannot be cancelled once food preparation has started.";

/** The kitchen has started this order, so the customer can no longer cancel it. */
export function preparationStarted(order: Pick<Order, "status">): boolean {
  return ["preparing", "ready", "out_for_delivery"].includes(order.status);
}

export function canCancel(order: Pick<Order, "status">, role: CancelRole): boolean {
  return CANCELLABLE[role].includes(order.status);
}

/** Ready-made reasons; "Other" lets people write their own. */
export const CANCEL_REASONS: Record<CancelRole, string[]> = {
  customer: ["Ordered by mistake", "My plans changed", "It is taking too long", "I want to change my order"],
  cafeteria: ["An item is sold out", "Kitchen is too busy right now", "Kitchen equipment problem", "We are closing early", "We can't deliver to this spot"],
  admin: ["Customer asked support to cancel", "Cafeteria can't fulfil it", "Payment problem", "Delivery can't be completed"],
};

/** Cafeterias and support must say why: the customer sees it and could complain otherwise. */
export function reasonRequired(role: CancelRole): boolean {
  return role !== "customer";
}

export const MIN_REASON = 3;

/** The reason to send, or an error message when one is required and missing. */
export function cancelReason(role: CancelRole, reason: string): { reason: string } | { error: string } {
  const r = reason.trim();
  if (r.length >= MIN_REASON) return { reason: r.slice(0, 200) };
  if (!reasonRequired(role) && !r) return { reason: "Cancelled by customer" };
  return { error: role === "cafeteria" ? "Tell the customer why you are cancelling this order." : "Give a reason for cancelling the order." };
}

/** Who cancelled, in words for the person reading: "You cancelled", "Central Canteen cancelled" ... */
export function cancelledByText(order: Pick<Order, "cancelledBy" | "vendorName" | "settlement">, viewer: CancelRole = "customer"): string {
  const by = order.cancelledBy ?? order.settlement?.cancelledBy;
  if (by === "customer") return viewer === "customer" ? "You cancelled" : "The customer cancelled";
  if (by === "cafeteria") return viewer === "cafeteria" ? "You cancelled" : `${order.vendorName ?? "The cafeteria"} cancelled`;
  if (by === "admin") return "J Eats support cancelled";
  if (by === "system") return "Cancelled automatically";
  return "Cancelled";
}

/** "Central Canteen cancelled: An item is sold out" */
export function cancelSummary(order: Pick<Order, "cancelledBy" | "vendorName" | "settlement" | "cancelReason">, viewer: CancelRole = "customer"): string {
  const who = cancelledByText(order, viewer);
  return order.cancelReason ? `${who}: ${order.cancelReason}` : who;
}
