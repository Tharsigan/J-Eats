"use client";

import { create } from "zustand";
import { uid } from "../utils";

/**
 * Activity popups: a new notification (order update, a chat message, a rider or
 * customer action) shown wherever the user is. Tapping one opens its page.
 * Short "Added to cart" style toasts stay in ./notifications.ts.
 */
export type Popup = { id: string; title: string; body: string; href?: string; kind: PopupKind };
export type PopupKind = "order" | "chat" | "rider" | "info";

export const POPUP_MS = 8_000;
export const MAX_POPUPS = 3;

type PopupState = {
  items: Popup[];
  show: (p: Omit<Popup, "id">) => string;
  dismiss: (id: string) => void;
};

export const usePopupStore = create<PopupState>((set) => ({
  items: [],
  show: (p) => {
    const id = uid("pop");
    set((s) => ({ items: [{ ...p, id }, ...s.items].slice(0, MAX_POPUPS) }));
    setTimeout(() => set((s) => ({ items: s.items.filter((x) => x.id !== id) })), POPUP_MS);
    return id;
  },
  dismiss: (id) => set((s) => ({ items: s.items.filter((x) => x.id !== id) })),
}));

/** Which popup style a notification gets, from its link and title. */
export function popupKind(n: { title: string; href?: string }): PopupKind {
  const t = n.title.toLowerCase();
  if (t.includes("message")) return "chat";
  if (/rider|on the way|delivered|arrived|delivery|job|drop-off/.test(t)) return "rider";
  if (/order|pre-order|ready|accepted|preparing|cancel|declined/.test(t) || n.href?.includes("track")) return "order";
  return "info";
}
