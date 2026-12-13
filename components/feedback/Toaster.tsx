"use client";

import { usePopupStore, type PopupKind } from "@/lib/stores/popups";
import { useNotifyStore } from "@/lib/stores/notifications";
import { cn } from "@/lib/utils";
import { Bell, Bike, CheckCircle2, CircleAlert, MessageCircle, ShoppingBag, X } from "lucide-react";
import { useRouter } from "next/navigation";

const POPUP_ICON: Record<PopupKind, typeof Bell> = { order: ShoppingBag, chat: MessageCircle, rider: Bike, info: Bell };

/**
 * Toasts and activity popups, top-right under the header (the bottom of the screen
 * holds the live order and View cart bars). Popups open their page when tapped.
 */
export function Toaster() {
  const router = useRouter();
  const items = useNotifyStore((s) => s.items);
  const dismiss = useNotifyStore((s) => s.markRead);
  const popups = usePopupStore((s) => s.items);
  const dismissPopup = usePopupStore((s) => s.dismiss);
  if (!items.length && !popups.length) return null;
  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed inset-x-3 top-[4.5rem] z-[60] flex flex-col items-end gap-2 sm:left-auto sm:right-4 sm:w-[22rem]"
    >
      {popups.map((p) => {
        const Icon = POPUP_ICON[p.kind];
        return (
          <div
            key={p.id}
            role="status"
            className="rise-in pointer-events-auto flex w-full items-stretch overflow-hidden rounded-2xl border border-border bg-surface text-sm shadow-[var(--shadow-raised)]"
          >
            <button
              type="button"
              className="flex min-w-0 flex-1 items-start gap-3 px-4 py-3 text-left hover:bg-surface-2"
              onClick={() => {
                dismissPopup(p.id);
                if (p.href) router.push(p.href);
              }}
            >
              <span
                className={cn(
                  "grid h-9 w-9 shrink-0 place-items-center rounded-full",
                  p.kind === "chat" ? "bg-blue-soft text-blue" : "bg-brand-soft text-brand",
                )}
              >
                <Icon aria-hidden className="h-[18px] w-[18px]" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block font-semibold leading-snug">{p.title}</span>
                {p.body && <span className="mt-0.5 block text-xs text-muted">{p.body}</span>}
                {p.href && <span className="mt-1 block text-[11px] font-semibold text-brand">{p.kind === "chat" ? "Open chat" : "View"}</span>}
              </span>
            </button>
            <button type="button" aria-label="Dismiss" onClick={() => dismissPopup(p.id)} className="px-3 text-muted hover:text-text">
              <X className="h-4 w-4" />
            </button>
          </div>
        );
      })}
      {items.map((t) => {
        const error = t.at === "error";
        const Icon = error ? CircleAlert : CheckCircle2;
        return (
          <div
            key={t.id}
            role="status"
            className={cn(
              "rise-in pointer-events-auto flex w-full items-start gap-3 rounded-xl border border-border bg-surface px-4 py-3 text-sm shadow-[var(--shadow-raised)]",
              "border-l-[3px]",
              error ? "border-l-danger" : "border-l-brand",
            )}
          >
            <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", error ? "text-danger" : "text-brand")} />
            <div className="min-w-0 flex-1">
              <p className="font-semibold">{t.title}</p>
              {t.body && <p className="text-xs text-muted">{t.body}</p>}
            </div>
            <button type="button" aria-label="Dismiss" onClick={() => dismiss(t.id)} className="text-muted hover:text-text">
              <X className="h-4 w-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
