import { nextOrderId, nextRef, readDb, writeDb, type MockDb } from "../mock-db/db";
import { addLedger, logEvent, notify, notifyVendor, walletFor, walletTxn } from "../mock-db/events";
import { closesAtMinutes, hoursText, opensAtMinutes, slotOutsideHours } from "../hours";
import { RIDER_FEES, riderFeeQuote } from "../riderFee";
import { cancelPreview, isCounterPaid, payBy } from "../settlement";
import type { CartLine, Fulfillment, Order, OrderStatus, PaymentMethod, Vendor } from "../types";
import { delay, formatRs, paymentLabel } from "../utils";
import { ApiError, apiFetch, apiFetchOptional, goToCheckout, isLive, requireSession, type GatewayCheckout } from "./client";
import { SAME_DAY_SLOT_LEAD_MINUTES, SLOT_LEAD_MINUTES, slotTooSoon } from "./menu";
import { DIRECT_PAY_LEAD_MINUTES } from "../orderTiming";
import { etaWindow, slotDate, type EtaWindow } from "../eta";
import { countsAsLive, liveOrderBlock, mixedCartMessage } from "../orderRules";
import { loadDemoGeo } from "../demo/geo";
import { simulatedTrip } from "../demo/gpsSim";

/** Why a slot outside a cafeteria's opening hours can't be booked (same words as the Flask API). */
function hoursMessage(vendor: Vendor): string {
  return `${vendor.name} is open ${hoursText(opensAtMinutes(vendor.opensAt))} to ${hoursText(closesAtMinutes(vendor.closesAt))}. Choose a slot inside those hours.`;
}

export const ACTIVE_STATUSES: OrderStatus[] = ["placed", "accepted", "preparing", "ready", "out_for_delivery"];

export type PlaceOrderPayload = {
  lines: CartLine[];
  fulfillment: Fulfillment;
  payment: PaymentMethod;
  destination: string;
  slot: string;
  notes: string;
  preOrder?: boolean;
  scheduledFor?: string;
  promoCode?: string;
  /** A saved address (live API): the server fills the delivery destination from it. */
  addressId?: string;
  /** Live tracking (real API only): a verified campus drop-off point, and a short note for the rider. */
  dropLocationId?: string;
  /** Or a spot (current location / set on map / search): the server moves it onto a reachable point. */
  dropPin?: { lat: number; lng: number; place?: boolean };
  dropNote?: string;
  /** The delivery fee checkout showed. If the rates or the rain switch changed since, the order is refused (409). */
  expectedFee?: number;
};

export type DietWarning = { itemId: string; name: string; missing: string[] };

export type PlaceOrderResult = {
  orders: Order[];
  total: number;
  paymentRef: string;
  checkout?: GatewayCheckout;
  /** Meals that miss one of the customer's dietary preferences (live API). */
  dietWarnings?: DietWarning[];
  /** Cash delivery: pay for the food at the cafeteria counter by this time (ISO). */
  payAtCafeteriaBy?: string;
};

/** J Eats offers no promo codes (11 Dec 2026): discounts come from cafeterias, on the live API. */
const NO_PLATFORM_PROMOS = "Discounts come from cafeterias: use a code your cafeteria gave you.";

/** Work out a promo discount in the browser demo. Throws a friendly error when the code does not apply. */
export function promoDiscount(code: string | undefined): { discount: number; code?: string } {
  const c = (code ?? "").trim().toUpperCase();
  if (!c) return { discount: 0 };
  // The demo has no cafeteria codes, and J Eats' own codes no longer exist.
  throw new ApiError(400, `Promo code “${c}” is not valid. ${NO_PLATFORM_PROMOS}`);
}

/** Rider fees this customer's wallet is guaranteeing in the demo: active cafeteria-prepaid deliveries (decision D4). */
export function riderFeeHeld(db: MockDb, userId: string): number {
  return db.orders
    .filter((o) => o.customerId === userId && o.riderFeeCash && o.counterPayment && !["delivered", "cancelled"].includes(o.status))
    .reduce((n, o) => n + (o.deliveryFee ?? 0), 0);
}

/** Preview a promo code at checkout without placing an order. */
export async function checkPromo(code: string, lines: { itemId: string; quantity: number }[]) {
  if (!isLive("orders")) {
    requireSession();
    return { ...promoDiscount(code), description: "" };
  }
  return apiFetch<{ discount: number; code?: string; description: string }>("/promos/check", {
    method: "POST",
    body: JSON.stringify({ code, lines: lines.map((l) => ({ itemId: l.itemId, quantity: l.quantity })) }),
  });
}

const sortNewest = (a: Order, b: Order) => (b.createdAt ?? "").localeCompare(a.createdAt ?? "");

/** Restore stock and settle the money for an order that will not be fulfilled (lib/settlement.ts rules).
 * `fault` is who caused it: the customer (cafeteria keeps 50% after accepting) or the cafeteria (full refund). */
export function releaseOrder(db: MockDb, order: Order, reason: string, by: string,
                             fault: "customer" | "cafeteria" | "system" = by === "Customer" ? "customer" : "cafeteria") {
  const q = { ...cancelPreview({ ...order, cancelQuote: undefined }), fault };
  if (fault !== "customer") {
    q.customerRefund = q.foodPaid;
    q.cafeteriaKept = 0;
  }
  order.lines?.forEach((l) => {
    const item = db.menu.find((m) => m.id === l.itemId);
    if (item) item.stock += l.qty;
  });
  const at = new Date().toISOString();
  order.status = "cancelled";
  order.cancelReason = reason;
  order.cancelledBy = by === "Customer" ? "customer" : by === "J Eats support" ? "admin" : by === "J Eats" ? "system" : "cafeteria";
  order.timeline = [...(order.timeline ?? []), { status: "cancelled", at, note: `${by}: ${reason}` }];
  if (order.jobId) {
    const job = db.jobs.find((j) => j.id === order.jobId);
    if (job && job.status !== "delivered") job.status = "cancelled";
  }
  // An open rider problem report ends with the cancel (as on the API).
  (db.deliveryProblems ?? []).forEach((p) => {
    if (p.orderId === order.id && p.status === "open") Object.assign(p, { status: "cancelled", resolvedAt: at, resolveNote: `Order cancelled: ${reason}` });
  });
  order.settlement = { ...q, stage: q.stage, riderPaid: 0, cancelledBy: order.cancelledBy };
  order.cancelQuote = undefined;
  if (order.paymentStatus !== "paid") return;
  const refund = q.customerRefund;
  const cash = order.payment === "cash";
  order.paymentStatus = refund <= 0 ? "paid" : cash ? "refund_pending" : q.cafeteriaKept > 0 ? "part_refunded" : "refunded";
  if (refund <= 0) return;
  order.refunds = [{
    id: `rf_${order.id}`,
    source: order.payment === "card" ? "online" : order.payment === "wallet" ? "wallet" : "cafeteria_direct",
    destination: order.payment === "card" ? "card" : order.payment === "wallet" ? "wallet" : "cash",
    amount: refund,
    // Cash paid at the counter is the cafeteria's to hand back; it records that it did.
    status: cash ? "pending" : "completed",
    createdAt: at,
  }];
  if (order.payment === "wallet" && order.customerId && db.wallets[order.customerId]) {
    walletTxn(db, order.customerId, {
      label: `Refund · ${order.id}`,
      amount: refund,
      type: "credit",
      kind: "refund",
      ref: order.id,
    });
  }
  if (!cash) addLedger(db, { ref: order.id, party: order.customerName, amount: refund, type: "refund" });
}

/** One sentence for the customer on what a cancel did with their money (same words as the API). */
export function cancelNote(order: Order): string {
  const s = order.settlement;
  if (!s) return order.paymentStatus === "refunded" ? `${formatRs(order.total)} refunded to your ${order.payment}.` : "No charge was made.";
  const parts: string[] = [];
  if (s.customerRefund > 0) {
    parts.push(order.payment === "cash"
      ? `${formatRs(s.customerRefund)} is yours to collect in cash at the cafeteria counter`
      : `${formatRs(s.customerRefund)} refunded to your ${order.payment}`);
  }
  if (s.cafeteriaKept > 0) parts.push(`the cafeteria keeps ${formatRs(s.cafeteriaKept)} (50% of the food) because it had already accepted the order`);
  if (!parts.length) return "No charge was made.";
  const text = parts.join("; ");
  return `${text[0].toUpperCase()}${text.slice(1)}.`;
}

export async function listOrders(): Promise<Order[]> {
  if (!isLive("orders")) {
    await delay(120);
    return [...readDb().orders].sort(sortNewest);
  }
  return apiFetch("/orders");
}

/** Orders for the signed-in customer. */
export async function listMyOrders(): Promise<Order[]> {
  if (!isLive("orders")) {
    await delay(120);
    const { userId } = requireSession();
    return readDb()
      .orders.filter((o) => o.customerId === userId)
      .sort(sortNewest);
  }
  return apiFetch("/orders/mine");
}

export async function getOrder(id: string): Promise<Order | undefined> {
  if (!isLive("orders")) {
    await delay(80);
    return readDb().orders.find((o) => o.id === id);
  }
  return apiFetchOptional<Order>(`/orders/${encodeURIComponent(id)}`);
}

/** Kept for compatibility: returns the requested order or the customer's latest active one. */
export async function trackOrder(id?: string): Promise<Order | undefined> {
  if (!isLive("orders")) {
    await delay(80);
    const db = readDb();
    if (id) {
      const found = db.orders.find((o) => o.id === id);
      if (found) return found;
    }
    const session = requireSession();
    const mine = db.orders.filter((o) => o.customerId === session.userId).sort(sortNewest);
    return mine.find((o) => ACTIVE_STATUSES.includes(o.status)) ?? mine[0];
  }
  if (id) {
    const found = await apiFetchOptional<Order>(`/orders/${encodeURIComponent(id)}`);
    if (found) return found;
  }
  return apiFetchOptional<Order>("/orders/latest");
}

export async function placeOrder(payload: PlaceOrderPayload): Promise<PlaceOrderResult> {
  if (!isLive("orders")) {
    await delay(450);
    const session = requireSession();
    return writeDb((db) => {
      const user = db.users.find((u) => u.id === session.userId);
      if (!user) throw new ApiError(401, "Please sign in again to place an order.");
      if (!db.settings.orderingOpen) {
        throw new ApiError(423, "Ordering is temporarily paused by the campus administrator.");
      }
      if (!payload.lines.length) throw new ApiError(400, "Your cart is empty.");
      if (payload.fulfillment === "delivery" && !payload.destination.trim()) {
        throw new ApiError(400, "Enter a campus delivery destination.");
      }
      const counter = isCounterPaid(payload);
      // Pre-orders and pay-at-the-cafeteria delivery: 60 minutes ahead; other orders: 30 (lib/orderTiming.ts).
      const lead = payload.preOrder || counter ? SLOT_LEAD_MINUTES : SAME_DAY_SLOT_LEAD_MINUTES;
      if (payload.slot && slotTooSoon(payload.slot, payload.scheduledFor, new Date(), lead)) {
        throw new ApiError(400, `Orders must be placed at least ${lead} minutes before their time slot. Choose a later slot.`);
      }
      if (payload.payment === "cash" && !counter && !payload.preOrder && new Date().getHours() >= db.settings.cashCutoffHour) {
        throw new ApiError(
          400,
          `Cash orders close at ${db.settings.cashCutoffHour}:00 for same-day orders. Pay with card or your wallet, or pre-order to pay cash for a later day.`,
        );
      }

      // Validate stock for every line before changing anything.
      const needed = new Map<string, number>();
      payload.lines.forEach((l) => needed.set(l.itemId, (needed.get(l.itemId) ?? 0) + l.quantity));
      for (const [itemId, qty] of needed) {
        const item = db.menu.find((m) => m.id === itemId);
        if (!item || !item.available) throw new ApiError(409, `${item?.name ?? "An item"} is no longer on the menu.`);
        if (item.stock < qty) {
          throw new ApiError(409, `Only ${item.stock} × ${item.name} left. Update the quantity to continue.`);
        }
        const vendor = db.vendors.find((v) => v.id === item.vendorId);
        if (vendor && !vendor.openNow) throw new ApiError(409, `${vendor.name} is closed right now.`);
        if (vendor && payload.slot && slotOutsideHours(vendor, payload.slot)) throw new ApiError(409, hoursMessage(vendor));
      }

      // One canteen per cart, and at most two live orders (lib/orderRules.ts, same as the Flask API).
      const cartVendors = [...new Set(payload.lines.map((l) => db.menu.find((m) => m.id === l.itemId)!.vendorId))];
      const vendorLabel = (id: string) => db.vendors.find((v) => v.id === id)?.name ?? "another canteen";
      if (cartVendors.length > 1) throw new ApiError(400, mixedCartMessage(vendorLabel(cartVendors[0]), vendorLabel(cartVendors[1])));
      const todayIso = new Date().toISOString().slice(0, 10);
      const forToday = !payload.preOrder || !payload.scheduledFor || payload.scheduledFor <= todayIso;
      const blocked = liveOrderBlock(
        db.orders.filter((o) => o.customerId === user.id),
        cartVendors[0],
        vendorLabel(cartVendors[0]),
        forToday,
      );
      if (blocked) throw new ApiError(409, blocked);

      // One order per vendor, so each kitchen only sees its own ticket.
      const byVendor = new Map<string, CartLine[]>();
      payload.lines.forEach((l) => {
        const vendorId = db.menu.find((m) => m.id === l.itemId)!.vendorId;
        byVendor.set(vendorId, [...(byVendor.get(vendorId) ?? []), l]);
      });
      // Cash delivery: the food is paid at the cafeteria counter, DIRECT_PAY_LEAD_MINUTES before the slot at the latest.
      const counterBy = counter ? payBy({ ...payload, createdAt: new Date().toISOString() }) : undefined;
      if (counter && byVendor.size > 1) {
        throw new ApiError(400, "Pay-at-the-cafeteria delivery works for one cafeteria at a time. Order from each cafeteria separately, or pay online.");
      }
      if (counter && (!counterBy || counterBy.getTime() <= Date.now())) {
        throw new ApiError(400, `To pay at the cafeteria for a delivery, choose a delivery slot at least ${SLOT_LEAD_MINUTES} minutes away: the cafeteria must confirm your payment ${DIRECT_PAY_LEAD_MINUTES} minutes before it. Or pay online now.`);
      }
      // The rider fee is paid to the rider in cash (one per cafeteria); the wallet only guarantees it.
      const feeParts =
        payload.fulfillment === "delivery"
          ? riderFeeQuote(user.customerSubRole, db.settings.weatherMode, { ...RIDER_FEES, ...(db.feeRates ?? {}) })
          : undefined;
      const fee = feeParts?.final ?? 0;
      if (feeParts && payload.expectedFee !== undefined && payload.expectedFee !== fee) {
        throw new ApiError(409, `The delivery fee is now ${formatRs(fee)}${feeParts.weather === "rainy" ? " (rain rates are on)" : ""}. Check your order and place it again.`);
      }
      const promo = promoDiscount(payload.promoCode);
      let discountLeft = promo.discount;
      const grandTotal =
        [...byVendor.values()].reduce((n, ls) => n + ls.reduce((m, l) => m + l.unitPrice * l.quantity, 0), 0) - promo.discount;
      const feesTotal = counter ? fee * byVendor.size : 0;
      if (feesTotal > 0 || payload.payment === "wallet") {
        const wallet = walletFor(db, user.id);
        const held = riderFeeHeld(db, user.id);
        const food = payload.payment === "wallet" ? grandTotal : 0;
        if (wallet.balance - held < food + feesTotal) {
          throw new ApiError(
            402,
            feesTotal
              ? `Your wallet has ${formatRs(Math.max(0, wallet.balance - held))} free. To order this you need to ${food ? `pay ${formatRs(food)} for the food and ` : ""}keep ${formatRs(feesTotal)} in your wallet for the rider's fee. You pay the rider in cash; the wallet only guarantees it. Top up first.`
              : `Wallet balance ${formatRs(wallet.balance - held)} is too low for ${formatRs(grandTotal)}. Top up first.`,
          );
        }
      }

      const paymentRef = nextRef(db, payload.payment === "cash" ? "CASH" : "PAY");
      const createdAt = new Date().toISOString();
      const created: Order[] = [];
      byVendor.forEach((ls, vendorId) => {
        const vendor = db.vendors.find((v) => v.id === vendorId);
        const lines = ls.map((l) => ({
          itemId: l.itemId,
          name: l.name,
          qty: l.quantity,
          unitPrice: l.unitPrice,
          spice: l.spice,
          notes: l.notes,
          image: l.image,
        }));
        lines.forEach((l) => {
          const item = db.menu.find((m) => m.id === l.itemId)!;
          item.stock -= l.qty;
        });
        const subtotal = lines.reduce((n, l) => n + l.unitPrice * l.qty, 0);
        const discount = Math.min(discountLeft, subtotal);
        discountLeft -= discount;
        const order: Order = {
          id: nextOrderId(db),
          customerId: user.id,
          customerName: user.name,
          vendorId,
          vendorName: vendor?.name,
          items: lines.map((l) => ({ name: l.name, qty: l.qty, price: l.unitPrice * l.qty })),
          lines,
          total: subtotal - discount,
          deliveryFee: fee,
          feeBreakdown: feeParts,
          riderFeeCash: payload.fulfillment === "delivery",
          discount: discount || undefined,
          promoCode: discount ? promo.code : undefined,
          status: "placed",
          fulfillment: payload.fulfillment,
          payment: payload.payment,
          placedAt: createdAt,
          createdAt,
          pickupPoint: payload.fulfillment === "pickup" ? vendor?.name : payload.destination,
          destination: payload.fulfillment === "pickup" ? vendor?.name : payload.destination.trim(),
          slot: payload.slot,
          preOrder: payload.preOrder,
          scheduledFor: payload.scheduledFor,
          notes: payload.notes.trim() || undefined,
          paymentRef,
          paymentStatus: payload.payment === "cash" ? "pending" : "paid",
          counterPayment: counterBy ? { status: "awaiting", amount: subtotal - discount, payBy: counterBy.toISOString() } : undefined,
          timeline: [{ status: "placed", at: createdAt }],
        };
        db.orders.unshift(order);
        created.push(order);

        if (payload.payment !== "cash") {
          addLedger(db, { ref: order.id, party: user.name, amount: order.total, type: "sale" });
        }
        notifyVendor(
          db,
          vendorId,
          `New ${order.preOrder ? "pre-order" : "order"} ${order.id}`,
          `${user.name} · ${order.items.map((i) => `${i.qty}× ${i.name}`).join(", ")} · ${order.fulfillment}`,
          "/cafeteria/orders",
        );
        logEvent(db, "info", `Order ${order.id} placed by ${user.name} at ${vendor?.name ?? vendorId} (${formatRs(order.total)})`);
        db.menu
          .filter((m) => lines.some((l) => l.itemId === m.id) && m.stock <= 3)
          .forEach((m) => logEvent(db, "warn", `Stock low: ${m.name} (${m.stock})`));
      });

      if (payload.payment === "wallet") {
        walletTxn(db, user.id, {
          label: `Order ${created.map((o) => o.id).join(", ")}`,
          amount: grandTotal,
          type: "debit",
          kind: "payment",
          ref: paymentRef,
        });
      }
      notify(
        db,
        { userId: user.id },
        "Order confirmed",
        `${created.map((o) => o.id).join(", ")} · ${formatRs(grandTotal)} · ${payload.payment === "card" ? "card (simulated)" : payload.payment}${
          counterBy ? ` · pay ${formatRs(grandTotal)} for the food at the cafeteria counter by ${counterBy.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}, or the order is cancelled` : ""}`,
        `/customer/track?id=${created[0].id}`,
      );
      return { orders: created, total: grandTotal, paymentRef, payAtCafeteriaBy: counterBy?.toISOString() };
    });
  }
  const placed = await apiFetch<PlaceOrderResult>("/orders", { method: "POST", body: JSON.stringify(payload) });
  // Live card payments (PayHere): finish paying on the gateway's page, which returns to Track Order.
  if (placed.checkout) return goToCheckout(placed.checkout);
  return placed;
}

/** A live order in the customer's bottom bar, with its arrival (or ready) window. GET /orders/live. */
export type LiveOrder = {
  orderId: string;
  status: OrderStatus;
  fulfillment: Fulfillment;
  vendorId?: string;
  vendorName: string;
  pickupToken?: number | null;
  preOrder: boolean;
  slot?: string | null;
  ordersAhead?: number | null;
  eta: EtaWindow;
};

export type LiveOrders = { orders: LiveOrder[]; maxActive: number; sameCanteenOk: boolean };

/** My live orders due today, oldest first, each with its window (the bottom bar). */
export async function listLiveOrders(): Promise<LiveOrders> {
  if (!isLive("orders")) {
    const session = requireSession();
    const geo = await loadDemoGeo();
    const db = readDb();
    const now = new Date();
    const mine = db.orders
      .filter((o) => o.customerId === session.userId && countsAsLive(o, now))
      .sort((a, b) => (a.createdAt ?? a.placedAt).localeCompare(b.createdAt ?? b.placedAt));
    const prepOf = (o: Order) =>
      Math.max(0, ...(o.lines ?? []).map((l) => {
        const m = db.menu.find((x) => x.id === l.itemId);
        return m ? (m.prepMinutes[0] + m.prepMinutes[1]) / 2 : 0;
      }));
    const orders: LiveOrder[] = [];
    for (const o of mine) {
      const slotAt = slotDate(o.slot, o.scheduledFor, o.createdAt ?? o.placedAt);
      if (o.status === "placed" && slotAt && slotAt.getTime() - now.getTime() > 12 * 3_600_000) continue;
      const vendor = db.vendors.find((v) => v.id === o.vendorId);
      // The demo has no kitchen queue: a preparing order counts the minutes since it started.
      const since = o.timeline?.filter((t) => t.status === o.status).at(-1)?.at;
      const spent = since ? (now.getTime() - new Date(since).getTime()) / 60_000 : 0;
      const prep = o.status === "preparing" ? Math.max(1, prepOf(o) - spent) : prepOf(o);
      // Delivery: the simulated rider's walk to the counter and the route to the drop-off (lib/demo/gpsSim.ts).
      const trip = o.fulfillment === "delivery" && geo ? simulatedTrip(db, o, geo, now.getTime()) : null;
      const eta = etaWindow({
        now,
        status: o.status,
        fulfillment: o.fulfillment,
        slotAt,
        prepMinutes: prep,
        queueMinutes: 0,
        riderAtCounter: Boolean(o.courierId),
        riderArrivalMinutes: trip?.riderArrivalMinutes,
        walkMinutes: trip ? trip.dropoffWalkMinutes : null,
        liveEta: trip?.view.etaAt && o.status === "out_for_delivery" ? new Date(trip.view.etaAt) : null,
      });
      if (!eta) continue;
      orders.push({
        orderId: o.id,
        status: o.status,
        fulfillment: o.fulfillment,
        vendorId: o.vendorId,
        vendorName: o.vendorName ?? vendor?.name ?? "Campus canteen",
        pickupToken: o.pickupToken,
        preOrder: Boolean(o.preOrder),
        slot: o.slot,
        eta,
      });
    }
    return { orders, maxActive: 2, sameCanteenOk: true };
  }
  return apiFetch("/orders/live");
}

export async function cancelOrder(id: string, reason: string): Promise<Order> {
  if (!isLive("orders")) {
    await delay(250);
    const session = requireSession();
    return writeDb((db) => {
      const order = db.orders.find((o) => o.id === id && o.customerId === session.userId);
      if (!order) throw new ApiError(404, "Order not found.");
      if (!["placed", "accepted"].includes(order.status)) {
        throw new ApiError(409, "This order is already being prepared and can no longer be cancelled.");
      }
      releaseOrder(db, order, reason.trim() || "Cancelled by customer", "Customer");
      notifyVendor(db, order.vendorId, `Order ${order.id} cancelled`, `${order.customerName}: ${order.cancelReason}`, "/cafeteria/orders");
      notify(
        db,
        { userId: order.customerId },
        `Order ${order.id} cancelled`,
        cancelNote(order),
        "/customer/orders",
      );
      logEvent(db, "info", `Order ${order.id} cancelled by customer`);
      return { ...order };
    });
  }
  return apiFetch(`/orders/${id}/cancel`, { method: "POST", body: JSON.stringify({ reason }) });
}

export async function rescheduleOrder(id: string, slot: string, scheduledFor?: string): Promise<Order> {
  if (!isLive("orders")) {
    await delay(200);
    const session = requireSession();
    return writeDb((db) => {
      const order = db.orders.find((o) => o.id === id && o.customerId === session.userId);
      if (!order) throw new ApiError(404, "Order not found.");
      if (order.status !== "placed") throw new ApiError(409, "Only orders the kitchen has not accepted can be rescheduled.");
      const vendor = db.vendors.find((v) => v.id === order.vendorId);
      if (vendor && slotOutsideHours(vendor, slot)) throw new ApiError(409, hoursMessage(vendor));
      order.slot = slot;
      if (scheduledFor) order.scheduledFor = scheduledFor;
      notifyVendor(db, order.vendorId, `Order ${order.id} rescheduled`, `${order.customerName} moved pickup to ${slot}.`, "/cafeteria/orders");
      logEvent(db, "info", `Order ${order.id} rescheduled to ${slot}`);
      return { ...order };
    });
  }
  return apiFetch(`/orders/${id}/reschedule`, { method: "POST", body: JSON.stringify({ slot, scheduledFor }) });
}

/** Plain-text receipt. The Flask API can return a PDF from the same route later. */
export async function getReceipt(id: string): Promise<string> {
  if (!isLive("orders")) {
    const order = readDb().orders.find((o) => o.id === id);
    if (!order) throw new ApiError(404, "Order not found.");
    const lines = (order.lines ?? []).map(
      (l) => `  ${l.qty} × ${l.name.padEnd(32)} ${formatRs(l.unitPrice * l.qty)}`,
    );
    return [
      "J EATS · UNIVERSITY OF SRI JAYEWARDENEPURA",
      "Demo receipt — no real payment was processed",
      "".padEnd(52, "-"),
      `Order      ${order.id}`,
      `Receipt    RC-${order.id.slice(3)}`,
      `Payment    ${order.paymentRef ?? "-"} · ${order.payment} · ${paymentLabel(order)}`,
      `Vendor     ${order.vendorName ?? "-"}`,
      `Customer   ${order.customerName}`,
      `Placed     ${new Date(order.createdAt ?? Date.now()).toLocaleString("en-GB")}`,
      `Fulfilment ${order.fulfillment}${order.destination ? ` · ${order.destination}` : ""}${order.slot ? ` · ${order.slot}` : ""}`,
      `Status     ${order.status.replaceAll("_", " ")}`,
      "".padEnd(52, "-"),
      ...lines,
      order.riderFeeCash
        ? `  Rider fee, paid to the rider in cash  ${formatRs(order.deliveryFee ?? 0)}`
        : `  Delivery fee${"".padEnd(29)} ${formatRs(order.deliveryFee ?? 0)}`,
      ...(order.discount ? [`  Promo ${order.promoCode ?? ""}${"".padEnd(Math.max(1, 35 - (order.promoCode ?? "").length))}-${formatRs(order.discount)}`] : []),
      "".padEnd(52, "-"),
      `  TOTAL${"".padEnd(36)} ${formatRs(order.total)}`,
      "",
    ].join("\n");
  }
  return apiFetch(`/orders/${id}/receipt`);
}
