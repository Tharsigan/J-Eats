import { readDb } from "../mock-db/db";
import type { MenuItem, SpiceLevel } from "../types";
import { delay } from "../utils";
import { ApiError, apiFetch, isLive, requireSession } from "./client";

/** A line of a previous order as it can be ordered today (backend/routes/reorder.py). */
export type ReorderLine = {
  itemId: string;
  name: string;
  image: string;
  /** Today's price. */
  unitPrice: number;
  /** What it cost on the original order (shown only when the price changed). */
  previousUnitPrice: number;
  qty: number;
  /** The most that can be ordered now (stock and per-order limit); 0 when it can't be ordered. */
  maxQty: number;
  spice: SpiceLevel;
  notes: string;
  status: "available" | "out_of_stock" | "unavailable" | "discontinued";
  reason: string | null;
};

export type ReorderQuote = {
  orderId: string;
  vendorId: string;
  vendorName: string;
  vendorOpen: boolean;
  vendorAccepting: boolean;
  vendorClosedForToday: boolean;
  vendorRetired: boolean;
  lines: ReorderLine[];
  /** The same cafeteria's food that can be ordered now, for "Add more". */
  menu: MenuItem[];
};

export type ReorderPick = { itemId: string; quantity: number; spice: SpiceLevel; notes: string };

export type ReorderChecked = {
  vendorId: string;
  vendorName: string;
  lines: (ReorderPick & { name: string; image: string; unitPrice: number })[];
  subtotal: number;
};

export const REORDERABLE = ["delivered", "cancelled"] as const;

/** Only finished orders can be repeated. */
export function canReorder(o: { status: string }) {
  return (REORDERABLE as readonly string[]).includes(o.status);
}

function demoStatus(item: MenuItem | undefined, retired: boolean): Pick<ReorderLine, "status" | "reason"> {
  if (!item || retired) return { status: "discontinued", reason: "No longer sold on J Eats." };
  if (!item.available && !item.autoHidden) return { status: "unavailable", reason: "The cafeteria has taken this off the menu." };
  if (item.autoHidden || item.stock <= 0) return { status: "out_of_stock", reason: "Sold out right now." };
  return { status: "available", reason: null };
}

function demoOwnOrder(orderId: string) {
  const { userId } = requireSession();
  const db = readDb();
  const order = db.orders.find((o) => o.id === orderId && o.customerId === userId);
  if (!order) throw new ApiError(404, "Order not found.");
  if (!canReorder(order)) throw new ApiError(409, "You can reorder an order once it has been delivered or cancelled.");
  const vendor = db.vendors.find((v) => v.id === order.vendorId);
  return { db, order, vendor };
}

/** The order's lines at today's prices and availability, and what else that cafeteria sells now. */
export async function getReorderQuote(orderId: string): Promise<ReorderQuote> {
  if (!isLive("orders")) {
    await delay(150);
    const { db, order, vendor } = demoOwnOrder(orderId);
    const retired = !vendor;
    const seen = new Set<string>();
    const lines: ReorderLine[] = [];
    for (const l of order.lines ?? []) {
      const key = `${l.itemId}|${l.spice ?? "medium"}|${l.notes ?? ""}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const item = db.menu.find((m) => m.id === l.itemId);
      const st = demoStatus(item, retired);
      lines.push({
        itemId: l.itemId,
        name: item?.name ?? l.name ?? "Item no longer sold",
        image: item?.image ?? l.image ?? "",
        unitPrice: item?.price ?? 0,
        previousUnitPrice: l.unitPrice,
        qty: l.qty,
        maxQty: item && st.status === "available" ? Math.min(item.stock, item.maxPerOrder) : 0,
        spice: l.spice ?? "medium",
        notes: l.notes ?? "",
        ...st,
      });
    }
    return {
      orderId,
      vendorId: order.vendorId ?? "",
      vendorName: vendor?.name ?? order.vendorName ?? "",
      vendorOpen: Boolean(vendor?.openNow),
      vendorAccepting: Boolean(vendor && (vendor.acceptingOrders ?? vendor.openNow)),
      vendorClosedForToday: Boolean(vendor?.closedForToday),
      vendorRetired: retired,
      lines,
      menu: retired
        ? []
        : db.menu
            .filter((m) => m.vendorId === order.vendorId && m.available && m.stock > 0 && !m.autoHidden)
            .sort((a, b) => a.category.localeCompare(b.category) || a.name.localeCompare(b.name)),
    };
  }
  return apiFetch(`/orders/${encodeURIComponent(orderId)}/reorder`);
}

/** Check the edited lines (ownership, same cafeteria, stock, limits) and get today's prices. Places nothing. */
export async function checkReorder(orderId: string, lines: ReorderPick[]): Promise<ReorderChecked> {
  if (!isLive("orders")) {
    await delay(150);
    const { db, vendor } = demoOwnOrder(orderId);
    if (!vendor) throw new ApiError(409, "This cafeteria is no longer on J Eats, so the order can't be repeated.");
    if (!lines.length) throw new ApiError(400, "Choose at least one item to reorder.");
    const wanted = new Map<string, number>();
    for (const l of lines) {
      if (!Number.isInteger(l.quantity) || l.quantity < 1 || l.quantity > 99) throw new ApiError(400, "Each quantity must be a whole number from 1.");
      wanted.set(l.itemId, (wanted.get(l.itemId) ?? 0) + l.quantity);
    }
    for (const [id, qty] of wanted) {
      const item = db.menu.find((m) => m.id === id);
      if (!item || item.vendorId !== vendor.id) throw new ApiError(409, "This item isn't sold by this cafeteria.");
      const st = demoStatus(item, false);
      if (st.status !== "available") throw new ApiError(409, `${item.name}: ${st.reason}`);
      if (qty > item.stock) throw new ApiError(409, `Only ${item.stock} × ${item.name} left.`);
      if (qty > item.maxPerOrder) throw new ApiError(409, `At most ${item.maxPerOrder} × ${item.name} per order.`);
    }
    const out = lines.map((l) => {
      const item = db.menu.find((m) => m.id === l.itemId)!;
      return { ...l, name: item.name, image: item.image, unitPrice: item.price };
    });
    return { vendorId: vendor.id, vendorName: vendor.name, lines: out, subtotal: out.reduce((n, l) => n + l.unitPrice * l.quantity, 0) };
  }
  return apiFetch(`/orders/${encodeURIComponent(orderId)}/reorder`, { method: "POST", body: JSON.stringify({ lines }) });
}
