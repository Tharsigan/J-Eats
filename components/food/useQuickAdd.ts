"use client";

import { useCartStore } from "@/lib/stores/cart";
import { useNotifyStore } from "@/lib/stores/notifications";
import type { MenuItem } from "@/lib/types";

/** The food cards' "Add" button: one portion to the cart, within the item's stock and per-order limit. */
export function useQuickAdd() {
  const add = useCartStore((s) => s.add);
  const lines = useCartStore((s) => s.lines);
  const toast = useNotifyStore((s) => s.push);

  return (m: MenuItem) => {
    const inCart = lines.filter((l) => l.itemId === m.id).reduce((n, l) => n + l.quantity, 0);
    if (inCart + 1 > Math.min(m.stock, m.maxPerOrder)) {
      toast("Limit reached", `You already have the maximum ${m.name} in your cart.`, "error");
      return;
    }
    const result = add({
      itemId: m.id,
      vendorId: m.vendorId,
      name: m.name,
      image: m.image,
      unitPrice: m.price,
      quantity: 1,
      spice: "medium",
      notes: "",
      fulfillment: "pickup",
      slotId: null,
    });
    if (result === "added") toast("Added to cart", `1 × ${m.name}`);
  };
}
