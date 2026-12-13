"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";

/**
 * What the person hid from the bottom dock (components/layout/BottomDock.tsx): the live order
 * bars ("Arriving 12:30 – 12:42") and the "View cart" bar. Saved in the browser, so a bar hidden
 * on one page stays hidden on every page, the live tracking page included, until "Show" is tapped.
 * An order bar stays hidden for that order; the cart bar comes back when the cart changes.
 */
type DockState = {
  hiddenOrders: string[];
  /** cartKey() of the cart when its bar was hidden. */
  hiddenCart: string | null;
  hideOrder: (orderId: string) => void;
  hideCart: (key: string) => void;
  showAll: () => void;
};

export const useDockStore = create<DockState>()(
  persist(
    (set) => ({
      hiddenOrders: [],
      hiddenCart: null,
      hideOrder: (orderId) => set((s) => ({ hiddenOrders: [...new Set([...s.hiddenOrders, orderId])].slice(-20) })),
      hideCart: (key) => set({ hiddenCart: key }),
      showAll: () => set({ hiddenOrders: [], hiddenCart: null }),
    }),
    { name: "jeats-dock" },
  ),
);

/** A cart's identity for hiding: any added item or changed quantity brings the bar back. */
export function cartKey(lines: { id: string; quantity: number }[]): string {
  return lines.map((l) => `${l.id}:${l.quantity}`).join(",");
}

/** Which bars to draw, and how many are hidden (for the small "Show" button). */
export function dockView<T extends { orderId: string }>(
  orders: T[],
  hiddenOrders: string[],
  cart: { show: boolean; key: string },
  hiddenCart: string | null,
): { orders: T[]; showCart: boolean; hidden: number } {
  const visible = orders.filter((o) => !hiddenOrders.includes(o.orderId));
  const cartHidden = cart.show && hiddenCart !== null && hiddenCart === cart.key;
  return {
    orders: visible,
    showCart: cart.show && !cartHidden,
    hidden: orders.length - visible.length + (cartHidden ? 1 : 0),
  };
}
