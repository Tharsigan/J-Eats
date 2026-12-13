/**
 * When an order should arrive (delivery) or be ready (pickup), as a window: the
 * customer's bottom bar ("Arriving 12:30 – 12:42"). Same rules as
 * backend/order_eta.py, which the live API uses; the browser demo uses this copy.
 *
 *   ready  = now + accept wait + kitchen queue + own prep        (by stage)
 *   target = max(slot, ready + rider pickup + walk to the drop)  (delivery)
 *          = max(slot, ready)                                    (pickup)
 *
 * Once the rider has the food, the slot no longer holds it back. The window is
 * target − ⌊spread/3⌋ to target + spread, narrowing as the order moves on.
 */
import type { OrderStatus } from "./types";

export const ACCEPT_MINUTES = 3;
export const RIDER_PICKUP_MINUTES = 5;
export const DEFAULT_WALK_MINUTES = 8;
export const LATE_AFTER_MINUTES = 5;
export const SPREAD: Partial<Record<OrderStatus, number>> = {
  placed: 10,
  accepted: 8,
  preparing: 8,
  ready: 6,
  out_for_delivery: 4,
};

export type EtaWindow = {
  /** ISO times. */
  from: string;
  to: string;
  readyNow: boolean;
  basis: "kitchen" | "slot" | "live";
  late: boolean;
  /** Live API only: when the kitchen should finish, when the food leaves the counter, expected arrival. */
  readyAt?: string;
  pickupAt?: string;
  arriveAt?: string;
  /** The canteen-to-drop-off route isn't known, so a default walk stands in. */
  approximate?: boolean;
  riderAssigned?: boolean;
};

export type EtaInput = {
  now: Date;
  status: OrderStatus;
  fulfillment: "pickup" | "delivery";
  slotAt: Date | null;
  /** The order's own prep left (minutes). */
  prepMinutes: number;
  /** Kitchen time ahead of it (placed: the cafeteria's wait; accepted: its place in the queue). */
  queueMinutes?: number;
  walkMinutes?: number | null;
  riderAtCounter?: boolean;
  /** Minutes until the assigned rider reaches the counter (from their position); overrides riderAtCounter. */
  riderArrivalMinutes?: number | null;
  liveEta?: Date | null;
};

const MIN = 60_000;

export function etaWindow(i: EtaInput): EtaWindow | null {
  const spread = SPREAD[i.status];
  if (spread === undefined) return null;
  const now = i.now.getTime();
  const walk = i.walkMinutes == null ? DEFAULT_WALK_MINUTES : Math.max(1, i.walkMinutes);
  const queue = i.queueMinutes ?? 0;
  let kitchen = 0;
  if (i.status === "placed") kitchen = ACCEPT_MINUTES + queue + i.prepMinutes;
  else if (i.status === "accepted") kitchen = queue + i.prepMinutes;
  else if (i.status === "preparing") kitchen = Math.max(1, i.prepMinutes);

  let basis: EtaWindow["basis"] = "kitchen";
  let asap: number;
  if (i.fulfillment === "delivery") {
    if (i.status === "out_for_delivery") {
      if (i.liveEta && i.liveEta.getTime() > now) {
        asap = i.liveEta.getTime();
        basis = "live";
      } else asap = now + walk * MIN;
    } else if (i.riderArrivalMinutes != null) {
      // The rider walks to the counter while the kitchen cooks: the later of the two sets pickup.
      const arrive = Math.max(0, i.riderArrivalMinutes);
      if (arrive > kitchen) basis = "live";
      asap = now + (Math.max(kitchen, arrive) + walk) * MIN;
    } else {
      asap = now + (kitchen + (i.riderAtCounter ? 0 : RIDER_PICKUP_MINUTES) + walk) * MIN;
    }
  } else {
    if (i.status === "ready") {
      const at = new Date(now).toISOString();
      return { from: at, to: at, readyNow: true, basis: "kitchen", late: false };
    }
    asap = now + kitchen * MIN;
  }
  let target = asap;
  let late = false;
  if (i.slotAt && i.status !== "out_for_delivery") {
    const slot = i.slotAt.getTime();
    if (slot > asap) {
      target = slot;
      basis = "slot";
    } else late = asap - slot > LATE_AFTER_MINUTES * MIN;
  }
  const earliest = Math.max(now + MIN, target - Math.floor(spread / 3) * MIN);
  const latest = Math.max(earliest + 3 * MIN, target + spread * MIN);
  return {
    from: new Date(Math.floor(earliest / MIN) * MIN).toISOString(),
    to: new Date(Math.ceil(latest / MIN) * MIN).toISOString(),
    readyNow: false,
    basis,
    late,
  };
}

/** "12:30 – 12:42" in the device's clock format. */
export function windowText(w: Pick<EtaWindow, "from" | "to">, locale?: string): string {
  const fmt = (iso: string) => new Date(iso).toLocaleTimeString(locale ?? [], { hour: "numeric", minute: "2-digit" });
  return `${fmt(w.from)} – ${fmt(w.to)}`;
}

/** Minutes from now to each end, e.g. "25–37 min". */
export function minutesText(w: Pick<EtaWindow, "from" | "to">, now: Date = new Date()): string {
  const a = Math.max(1, Math.round((new Date(w.from).getTime() - now.getTime()) / MIN));
  const b = Math.max(a + 1, Math.round((new Date(w.to).getTime() - now.getTime()) / MIN));
  return `${a}–${b} min`;
}

/** The order's slot ("12:30") on its day (yyyy-mm-dd, or the day it was placed), in the device's time zone. */
export function slotDate(slot: string | undefined, day: string | undefined, placedAt: string | undefined): Date | null {
  if (!slot) return null;
  const base = day ? new Date(`${day.slice(0, 10)}T00:00:00`) : placedAt ? new Date(placedAt) : new Date();
  const [h, m] = slot.split(":").map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  const d = new Date(base);
  d.setHours(h, m, 0, 0);
  return d;
}

/** One line for the bar: what's happening now. */
export function stageText(status: OrderStatus, fulfillment: "pickup" | "delivery", vendor: string, ahead?: number | null): string {
  switch (status) {
    case "placed":
      return `Waiting for ${vendor} to accept`;
    case "accepted":
      return ahead ? `${vendor} accepted · ${ahead} ${ahead === 1 ? "order" : "orders"} ahead` : `${vendor} accepted your order`;
    case "preparing":
      return `Being prepared at ${vendor}`;
    case "ready":
      return fulfillment === "pickup" ? `Ready at ${vendor}` : "Ready · your rider is collecting it";
    case "out_for_delivery":
      return "On the way to you";
    default:
      return vendor;
  }
}
