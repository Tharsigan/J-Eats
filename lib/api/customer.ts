import { readDb, writeDb } from "../mock-db/db";
import type { DietaryTag, DietPreferences, MenuItem, Order, SavedAddress, ServiceRating } from "../types";
import { delay, uid } from "../utils";
import { ApiError, apiFetch, isLive, requireSession } from "./client";

/** Same labels as database/migrations/007 (used by the browser demo). */
export const DIETARY_TAGS: DietaryTag[] = [
  { id: "vegetarian", label: "Vegetarian", description: "No meat or fish." },
  { id: "vegan", label: "Vegan", description: "No meat, fish, egg, dairy or honey." },
  { id: "halal", label: "Halal", description: "Prepared to halal requirements." },
  { id: "no_beef", label: "No beef", description: "Contains no beef." },
  { id: "no_pork", label: "No pork", description: "Contains no pork." },
  { id: "nut_free", label: "Nut free", description: "No nuts and no known traces of nuts." },
  { id: "dairy_free", label: "Dairy free", description: "No milk, cheese, butter or cream." },
  { id: "gluten_free", label: "Gluten free", description: "No wheat, barley or rye." },
  { id: "egg_free", label: "Egg free", description: "Contains no egg." },
];

/**
 * Preferences a meal does not meet, as labels. Items without dietary labels (the browser
 * demo menu) are never flagged, because nothing is known about them.
 */
export function dietClashes(item: Pick<MenuItem, "dietTags"> | undefined, prefs: string[], options = DIETARY_TAGS) {
  if (!item?.dietTags || !prefs.length) return [];
  return prefs.filter((p) => !item.dietTags!.includes(p)).map((p) => options.find((o) => o.id === p)?.label ?? p);
}

// ---------------------------------------------------------------- dietary preferences
/** Every dietary label a menu item can carry (GET /dietary-tags; the browser demo uses the same list). */
export async function listDietaryTags(): Promise<DietaryTag[]> {
  if (!isLive("menu")) return DIETARY_TAGS;
  return apiFetch("/dietary-tags");
}

export async function getPreferences(): Promise<DietPreferences> {
  if (!isLive("orders")) {
    await delay(40);
    const { userId } = requireSession();
    return { dietTags: readDb().preferences?.[userId] ?? [], options: DIETARY_TAGS };
  }
  return apiFetch("/me/preferences");
}

export async function savePreferences(dietTags: string[]): Promise<DietPreferences> {
  if (!isLive("orders")) {
    await delay(150);
    const { userId } = requireSession();
    return writeDb((db) => {
      const clean = DIETARY_TAGS.map((t) => t.id).filter((id) => dietTags.includes(id));
      db.preferences = { ...(db.preferences ?? {}), [userId]: clean };
      return { dietTags: clean, options: DIETARY_TAGS };
    });
  }
  return apiFetch("/me/preferences", { method: "PUT", body: JSON.stringify({ dietTags }) });
}

// ---------------------------------------------------------------- saved addresses
export type AddressInput = { label: string; locationId?: string; destination?: string; note?: string; isDefault?: boolean };

const sortAddresses = (list: SavedAddress[]) =>
  [...list].sort((a, b) => Number(b.isDefault) - Number(a.isDefault) || (b.createdAt ?? "").localeCompare(a.createdAt ?? ""));

export async function listAddresses(): Promise<SavedAddress[]> {
  if (!isLive("orders")) {
    await delay(40);
    const { userId } = requireSession();
    return sortAddresses(readDb().addresses?.[userId] ?? []);
  }
  return apiFetch("/me/addresses");
}

export async function addAddress(input: AddressInput): Promise<SavedAddress> {
  if (!isLive("orders")) {
    await delay(150);
    const { userId } = requireSession();
    return writeDb((db) => {
      const list = db.addresses?.[userId] ?? [];
      if (!input.label.trim()) throw new ApiError(400, "Give the address a name, like Hostel or Lab.");
      if (!input.destination?.trim()) throw new ApiError(400, "Choose a campus location or type where the rider should come.");
      if (list.length >= 10) throw new ApiError(400, "You can save up to 10 addresses. Delete one first.");
      const isDefault = Boolean(input.isDefault) || list.length === 0;
      const address: SavedAddress = {
        id: uid("addr"),
        label: input.label.trim(),
        locationId: input.locationId,
        destination: input.destination.trim(),
        note: input.note?.trim() ?? "",
        isDefault,
        createdAt: new Date().toISOString(),
      };
      db.addresses = { ...(db.addresses ?? {}), [userId]: [...list.map((a) => ({ ...a, isDefault: isDefault ? false : a.isDefault })), address] };
      return address;
    });
  }
  return apiFetch("/me/addresses", { method: "POST", body: JSON.stringify(input) });
}

export async function updateAddress(id: string, patch: Partial<AddressInput>): Promise<SavedAddress> {
  if (!isLive("orders")) {
    await delay(120);
    const { userId } = requireSession();
    return writeDb((db) => {
      const list = db.addresses?.[userId] ?? [];
      const found = list.find((a) => a.id === id);
      if (!found) throw new ApiError(404, "Saved address not found.");
      const next = list.map((a) => {
        if (a.id === id) return { ...a, ...patch, isDefault: patch.isDefault ? true : a.isDefault } as SavedAddress;
        return patch.isDefault ? { ...a, isDefault: false } : a;
      });
      db.addresses = { ...(db.addresses ?? {}), [userId]: next };
      return next.find((a) => a.id === id)!;
    });
  }
  return apiFetch(`/me/addresses/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(patch) });
}

export async function deleteAddress(id: string): Promise<SavedAddress[]> {
  if (!isLive("orders")) {
    await delay(120);
    const { userId } = requireSession();
    return writeDb((db) => {
      const list = db.addresses?.[userId] ?? [];
      const gone = list.find((a) => a.id === id);
      if (!gone) throw new ApiError(404, "Saved address not found.");
      let rest = sortAddresses(list.filter((a) => a.id !== id));
      if (gone.isDefault && rest.length) rest = rest.map((a, i) => ({ ...a, isDefault: i === 0 }));
      db.addresses = { ...(db.addresses ?? {}), [userId]: rest };
      return rest;
    });
  }
  return apiFetch(`/me/addresses/${encodeURIComponent(id)}`, { method: "DELETE" });
}

// ---------------------------------------------------------------- service ratings
export type ServiceRatingInput = { deliveryRating?: number; cleanlinessRating?: number; comment?: string };

/** Rate the delivery (rider) and the cafeteria's cleanliness for one delivered order. Once per order. */
export async function rateOrder(orderId: string, input: ServiceRatingInput): Promise<ServiceRating> {
  if (!isLive("orders")) {
    await delay(150);
    const { userId } = requireSession();
    return writeDb((db) => {
      const order: Order | undefined = db.orders.find((o) => o.id === orderId && o.customerId === userId);
      if (!order) throw new ApiError(404, "Order not found.");
      if (order.status !== "delivered") throw new ApiError(409, "You can rate an order once it has been delivered or collected.");
      if (order.serviceRating) throw new ApiError(409, `You have already rated order ${orderId}.`);
      if (!input.deliveryRating && !input.cleanlinessRating) throw new ApiError(400, "Choose at least one star rating.");
      order.serviceRating = {
        deliveryRating: order.fulfillment === "delivery" ? input.deliveryRating || undefined : undefined,
        cleanlinessRating: input.cleanlinessRating || undefined,
        comment: input.comment ?? "",
        createdAt: new Date().toISOString(),
      };
      return order.serviceRating;
    });
  }
  return apiFetch(`/orders/${encodeURIComponent(orderId)}/rating`, { method: "POST", body: JSON.stringify(input) });
}
