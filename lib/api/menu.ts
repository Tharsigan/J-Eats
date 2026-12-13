import { readDb, writeDb } from "../mock-db/db";
import { SAME_DAY_SLOT_LEAD_MINUTES, SLOT_LEAD_MINUTES } from "../orderTiming";
import { logEvent, notifyVendor } from "../mock-db/events";
import type { MenuItem, Review, TimeSlot, Vendor, VendorQueue } from "../types";
import { delay, uid } from "../utils";
import { ApiError, apiFetch, apiFetchOptional, currentSession, isLive, requireSession } from "./client";

/** Every listed menu item, or only one canteen's items when `vendorId` is given (GET /menu?vendor=). */
export async function listMenu(vendorId?: string): Promise<MenuItem[]> {
  if (!isLive("menu")) {
    await delay(120);
    const menu = readDb().menu;
    return vendorId ? menu.filter((m) => m.vendorId === vendorId) : [...menu];
  }
  return apiFetch(vendorId ? `/menu?vendor=${encodeURIComponent(vendorId)}` : "/menu");
}

export async function getMenuItem(id: string): Promise<MenuItem | undefined> {
  if (!isLive("menu")) {
    await delay(60);
    return readDb().menu.find((m) => m.id === id || m.slug === id);
  }
  return apiFetchOptional<MenuItem>(`/menu/${encodeURIComponent(id)}`);
}

export async function listVendors(): Promise<(Vendor & { queue: number })[]> {
  if (!isLive("menu")) {
    const db = readDb();
    return db.vendors.map((v) => ({ ...v, queue: db.queues[v.id] ?? 0 }));
  }
  return apiFetch("/vendors");
}

/** Live queue at a cafeteria. With `orderId` (your own order), also how many orders are ahead of it. */
export async function getVendorQueue(vendorId: string, orderId?: string): Promise<VendorQueue> {
  if (!isLive("menu")) {
    const db = readDb();
    const walkIn = db.queues[vendorId] ?? 0;
    const activeOrders = db.orders.filter(
      (o) => o.vendorId === vendorId && (["accepted", "preparing"].includes(o.status) || (o.status === "ready" && o.fulfillment === "pickup")),
    ).length;
    return { vendorId, walkIn, activeOrders, queueLength: walkIn + activeOrders, waitMinutes: Math.round(walkIn * 1.5) + activeOrders * 4 };
  }
  return apiFetch<VendorQueue>(`/vendors/${encodeURIComponent(vendorId)}/queue${orderId ? `?orderId=${encodeURIComponent(orderId)}` : ""}`);
}

export async function getVendor(id: string): Promise<Vendor | undefined> {
  if (!isLive("menu")) {
    return readDb().vendors.find((v) => v.id === id);
  }
  return apiFetchOptional<Vendor>(`/vendors/${encodeURIComponent(id)}`);
}

export async function listReviews(itemId?: string): Promise<Review[]> {
  if (!isLive("menu")) {
    await delay(60);
    const reviews = readDb().reviews.filter((r) => !itemId || r.itemId === itemId);
    return [...reviews].sort((a, b) => (b.createdAt ?? "").localeCompare(a.createdAt ?? ""));
  }
  return apiFetch(itemId ? `/menu/${itemId}/reviews` : "/reviews");
}

/** Orders must be placed at least this many minutes before their slot (same rule as the API);
 * pre-orders and pay-at-the-cafeteria delivery need SLOT_LEAD_MINUTES (lib/orderTiming.ts). */
export { SAME_DAY_SLOT_LEAD_MINUTES, SLOT_LEAD_MINUTES };

/** True when `slot` ("HH:MM") on `day` (yyyy-mm-dd, default today) starts less than `lead` minutes from now. */
export function slotTooSoon(slot: string, day?: string | null, now = new Date(), lead = SAME_DAY_SLOT_LEAD_MINUTES): boolean {
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const d = day || today;
  if (d !== today) return d < today;
  const [h, m] = slot.split(":").map(Number);
  return h * 60 + m - (now.getHours() * 60 + now.getMinutes()) < lead;
}

const SLOT_TIMES = ["08:30", "10:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00", "15:00", "16:00", "17:00", "18:00", "19:00"];

export function slotLabel(time: string) {
  const [h, m] = time.split(":").map(Number);
  const suffix = h >= 12 ? "PM" : "AM";
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${suffix}`;
}

/**
 * Pickup / delivery slots for a date (yyyy-mm-dd, default today). Past slots and slots
 * that already hold 6+ orders are unavailable.
 */
export async function listSlots(date?: string): Promise<TimeSlot[]> {
  if (!isLive("menu")) {
    await delay(40);
    const db = readDb();
    const now = new Date();
    const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const day = date ?? today;
    return SLOT_TIMES.map((t) => {
      const [h, m] = t.split(":").map(Number);
      const past = day === today && h * 60 + m <= now.getHours() * 60 + now.getMinutes() + 10;
      const booked = db.orders.filter(
        (o) => o.slot === t && (o.scheduledFor ?? today) === day && o.status !== "cancelled" && o.status !== "delivered",
      ).length;
      const full = booked >= 6;
      const tooSoon = !past && slotTooSoon(t, day, now);
      return {
        id: t,
        label: slotLabel(t),
        hint: past ? "Past" : tooSoon ? `Order ${SAME_DAY_SLOT_LEAD_MINUTES} min ahead` : full ? "Fully booked" : booked ? `${6 - booked} left` : "Available",
        available: !past && !tooSoon && !full,
      };
    });
  }
  return apiFetch(`/slots${date ? `?date=${date}` : ""}`);
}

export async function listRelated(itemId: string): Promise<MenuItem[]> {
  if (!isLive("menu")) {
    const menu = readDb().menu;
    const item = menu.find((m) => m.id === itemId);
    return menu
      .filter((m) => m.id !== itemId && m.available)
      .sort((a, b) => Number(b.vendorId === item?.vendorId) - Number(a.vendorId === item?.vendorId) || b.rating - a.rating)
      .slice(0, 3);
  }
  return apiFetch(`/menu/${itemId}/related`);
}

export async function addReview(input: {
  itemId: string;
  rating: number;
  body: string;
  orderId?: string;
}): Promise<Review> {
  if (!isLive("menu")) {
    await delay(200);
    const { userId } = requireSession();
    return writeDb((db) => {
      const user = db.users.find((u) => u.id === userId);
      const item = db.menu.find((m) => m.id === input.itemId);
      if (!user || !item) throw new ApiError(404, "Menu item not found.");
      const rating = Math.min(5, Math.max(1, Math.round(input.rating)));
      if (!input.body.trim()) throw new ApiError(400, "Tell other students a little about the meal.");
      const verified = db.orders.some(
        (o) => o.customerId === userId && o.status === "delivered" && o.lines?.some((l) => l.itemId === item.id),
      );
      if (!verified) throw new ApiError(403, `You can review ${item.name} after an order with it has been delivered or collected.`);
      const at = new Date().toISOString();
      const parts = user.name.split(" ");
      const review: Review = {
        id: uid("r"),
        itemId: item.id,
        author: parts.length > 1 ? `${parts[0]} ${parts[parts.length - 1][0]}.` : user.name,
        rating,
        body: input.body.trim(),
        daysAgo: 0,
        verified,
        userId,
        createdAt: at,
      };
      db.reviews.unshift(review);
      // Running average so the menu card rating reflects new feedback immediately.
      item.rating = Math.round(((item.rating * item.reviewCount + rating) / (item.reviewCount + 1)) * 10) / 10;
      item.reviewCount += 1;
      if (input.orderId) {
        const order = db.orders.find((o) => o.id === input.orderId && o.customerId === userId);
        if (order) order.reviewed = true;
      }
      notifyVendor(db, item.vendorId, `New ${rating}★ review`, `${review.author} on ${item.name}: “${review.body.slice(0, 60)}”`, "/cafeteria");
      logEvent(db, "info", `${review.author} rated ${item.name} ${rating}/5`);
      return review;
    });
  }
  return apiFetch(`/menu/${input.itemId}/reviews`, { method: "POST", body: JSON.stringify(input) });
}

export async function listFavourites(): Promise<string[]> {
  if (!isLive("menu")) {
    const session = currentSession();
    if (!session) return [];
    return readDb().favourites[session.userId] ?? [];
  }
  return apiFetch("/favourites");
}

export async function toggleFavourite(itemId: string): Promise<string[]> {
  if (!isLive("menu")) {
    const session = currentSession();
    if (!session) throw new ApiError(401, "Sign in to save favourites.");
    return writeDb((db) => {
      const list = db.favourites[session.userId] ?? [];
      db.favourites[session.userId] = list.includes(itemId) ? list.filter((x) => x !== itemId) : [...list, itemId];
      return db.favourites[session.userId];
    });
  }
  return apiFetch(`/favourites/${itemId}`, { method: "POST" });
}
