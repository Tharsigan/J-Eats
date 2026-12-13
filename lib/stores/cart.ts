"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";
import { cartConflict } from "../orderRules";
import type { CartLine, Fulfillment, SpiceLevel } from "../types";
import { uid } from "../utils";

export type AddResult = "added" | "conflict";

/** A line that couldn't join the cart because the cart holds another canteen's food. */
export type CartConflict = { line: Omit<CartLine, "id">; current: { id: string; name?: string } };

type CartState = {
  lines: CartLine[];
  /** Bumped on every add, so the View cart bar can pulse. Not saved. */
  addedAt: number;
  conflict: CartConflict | null;
  /** Adds the line, or (food from another canteen) leaves the cart alone and opens the conflict dialog. */
  add: (line: Omit<CartLine, "id">) => AddResult;
  /** "Start a new cart": empty the cart and add the line that was refused. */
  replaceWithConflict: () => void;
  dismissConflict: () => void;
  remove: (id: string) => void;
  setQty: (id: string, quantity: number) => void;
  clear: () => void;
};

function merge(lines: CartLine[], line: Omit<CartLine, "id">): CartLine[] {
  const existing = lines.find(
    (l) =>
      l.itemId === line.itemId &&
      l.spice === line.spice &&
      l.notes === line.notes &&
      l.fulfillment === line.fulfillment &&
      l.slotId === line.slotId,
  );
  if (existing) {
    return lines.map((l) => (l.id === existing.id ? { ...l, quantity: l.quantity + line.quantity } : l));
  }
  return [...lines, { ...line, id: uid("cart") }];
}

export const useCartStore = create<CartState>()(
  persist(
    (set, get) => ({
      lines: [],
      addedAt: 0,
      conflict: null,
      add: (line) => {
        const current = cartConflict(get().lines, line.vendorId);
        if (current) {
          set({ conflict: { line, current } });
          return "conflict";
        }
        set((s) => ({ lines: merge(s.lines, line), addedAt: Date.now() }));
        return "added";
      },
      replaceWithConflict: () =>
        set((s) => (s.conflict ? { lines: merge([], s.conflict.line), conflict: null, addedAt: Date.now() } : s)),
      dismissConflict: () => set({ conflict: null }),
      remove: (id) => set((s) => ({ lines: s.lines.filter((l) => l.id !== id) })),
      setQty: (id, quantity) =>
        set((s) => ({
          lines: s.lines.map((l) => (l.id === id ? { ...l, quantity } : l)),
        })),
      clear: () => set({ lines: [], conflict: null }),
    }),
    // Only the lines are saved: the cart lasts across pages and reloads until sign-out.
    { name: "jeats-cart", partialize: (s) => ({ lines: s.lines }) },
  ),
);

export const cartCount = (lines: CartLine[]) => lines.reduce((n, l) => n + l.quantity, 0);
export const cartTotal = (lines: CartLine[]) =>
  lines.reduce((n, l) => n + l.unitPrice * l.quantity, 0);

export type AddPayload = {
  spice: SpiceLevel;
  fulfillment: Fulfillment;
};
