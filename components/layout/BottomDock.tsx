"use client";

import { listVendors } from "@/lib/api/menu";
import { listLiveOrders, type LiveOrder } from "@/lib/api/orders";
import { minutesText, stageText, windowText } from "@/lib/eta";
import { useApi } from "@/lib/hooks/useApi";
import { useMounted } from "@/lib/hooks/useMounted";
import { useAuthStore } from "@/lib/stores/auth";
import { cartCount, cartTotal, useCartStore } from "@/lib/stores/cart";
import { cartVendor } from "@/lib/orderRules";
import { cn, formatRs } from "@/lib/utils";
import { Bike, ChevronRight, ChevronUp, Clock, ShoppingBag, Store, X } from "lucide-react";
import { cartKey, dockView, useDockStore } from "@/lib/stores/dock";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { NOTIFICATIONS_EVENT } from "./NotificationPopups";

const CART_PATH = "/customer/pre-orders";
const LIVE_POLL_MS = 30_000;

/**
 * The bottom of every customer page (and the public food pages):
 *  - one bar per live order: "Arriving 12:30 – 12:42", what's happening now, tap to track;
 *  - "View cart · 2 items" once the cart has food, until sign-out; tap to open the cart.
 * Every bar has an X that hides it on all pages (lib/stores/dock.ts); "Show hidden bars" brings them back.
 * Sits above the phone tab bar. It is sticky at the end of <main>, so it never covers the footer
 * and adds no blank space after it.
 */
export function BottomDock({ aboveTabBar = false }: { aboveTabBar?: boolean }) {
  const mounted = useMounted();
  const pathname = usePathname();
  const role = useAuthStore((s) => s.user?.role);
  const lines = useCartStore((s) => s.lines);
  const addedAt = useCartStore((s) => s.addedAt);
  const customer = mounted && role === "customer";
  const live = useLiveOrders(customer);
  const count = mounted ? cartCount(lines) : 0;
  const hiddenOrders = useDockStore((s) => s.hiddenOrders);
  const hiddenCart = useDockStore((s) => s.hiddenCart);
  const hideOrder = useDockStore((s) => s.hideOrder);
  const hideCart = useDockStore((s) => s.hideCart);
  const showAll = useDockStore((s) => s.showAll);
  const key = cartKey(lines);
  const view = dockView(
    customer ? live : [],
    mounted ? hiddenOrders : [],
    { show: count > 0 && pathname !== CART_PATH && (!role || role === "customer"), key },
    mounted ? hiddenCart : null,
  );
  const { orders, showCart, hidden } = view;
  const dockRem = (showCart ? 4.25 : 0) + orders.length * 4.25 + (hidden && !showCart && !orders.length ? 2.5 : 0);
  // Floating buttons (Ask Joe) sit above the bars: they read --dock-h.
  useEffect(() => {
    document.documentElement.style.setProperty("--dock-h", `${dockRem}rem`);
    return () => {
      document.documentElement.style.removeProperty("--dock-h");
    };
  }, [dockRem]);
  if (!showCart && orders.length === 0 && !hidden) return null;

  return (
    <>
      {/* Sticky, not fixed: it floats at the bottom of the screen while you scroll, then rests at the end
          of the page content, so it never covers the footer and leaves no empty space under it. */}
      <div
        className={cn(
          "pointer-events-none sticky z-30 mt-4 flex flex-col items-center gap-2",
          aboveTabBar ? "bottom-[calc(4.75rem+env(safe-area-inset-bottom))] md:bottom-4" : "bottom-0 px-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]",
        )}
      >
        {hidden > 0 && (
          <button
            type="button"
            onClick={showAll}
            className="pointer-events-auto inline-flex items-center gap-1.5 self-end rounded-full bg-surface px-3 py-1.5 text-xs font-semibold text-text shadow-[var(--shadow-raised)] ring-1 ring-border hover:bg-surface-2 sm:self-center"
          >
            <ChevronUp aria-hidden className="h-3.5 w-3.5" />
            Show {hidden === 1 ? "hidden bar" : `${hidden} hidden bars`}
          </button>
        )}
        {orders.map((o) => (
          <Dismissable key={o.orderId} label={`Hide ${o.orderId} status bar`} onHide={() => hideOrder(o.orderId)}>
            <LiveOrderBar order={o} />
          </Dismissable>
        ))}
        {showCart && (
          <Dismissable label="Hide the cart bar" onHide={() => hideCart(key)}>
            <CartBar count={count} total={cartTotal(lines)} pulseKey={addedAt} lines={lines} signedIn={Boolean(role)} />
          </Dismissable>
        )}
      </div>
    </>
  );
}

/** A bar with a small X on its right edge: hides it on every page until "Show" is tapped. */
function Dismissable({ label, onHide, children }: { label: string; onHide: () => void; children: React.ReactNode }) {
  return (
    <div className="relative w-full max-w-xl pr-0">
      {children}
      <button
        type="button"
        aria-label={label}
        title="Hide"
        onClick={onHide}
        className="pointer-events-auto absolute -right-1.5 -top-1.5 grid h-6 w-6 place-items-center rounded-full bg-surface text-muted shadow-md ring-1 ring-border hover:text-text"
      >
        <X aria-hidden className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

function useLiveOrders(enabled: boolean): LiveOrder[] {
  const { data, reload } = useApi(() => (enabled ? listLiveOrders() : Promise.resolve(null)), [enabled], LIVE_POLL_MS);
  // Re-draw "in 12–20 min" every half minute, and refetch the moment a notification arrives.
  const [, tick] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    const t = window.setInterval(() => tick((n) => n + 1), 30_000);
    const onNote = () => void reload();
    window.addEventListener(NOTIFICATIONS_EVENT, onNote);
    return () => {
      window.clearInterval(t);
      window.removeEventListener(NOTIFICATIONS_EVENT, onNote);
    };
  }, [enabled, reload]);
  return data?.orders ?? [];
}

function LiveOrderBar({ order: o }: { order: LiveOrder }) {
  const delivery = o.fulfillment === "delivery";
  const readyNow = o.eta.readyNow;
  const headline = readyNow
    ? `Ready to collect${o.pickupToken ? ` · token ${o.pickupToken}` : ""}`
    : `${delivery ? "Arriving" : "Ready"} ${windowText(o.eta)}`;
  const Icon = delivery ? Bike : Store;
  return (
    <Link
      href={`/customer/track?id=${encodeURIComponent(o.orderId)}`}
      className="rise-in pointer-events-auto flex w-full max-w-xl items-center gap-3 rounded-2xl bg-navy px-4 py-2.5 text-on-navy shadow-[var(--shadow-raised)] ring-1 ring-white/10 transition hover:brightness-110 dark:bg-surface-3 dark:text-text"
      aria-label={`${o.orderId}: ${headline}. ${stageText(o.status, o.fulfillment, o.vendorName, o.ordersAhead)}. Track order`}
    >
      <span className="relative grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white/10">
        <Icon aria-hidden className="h-[18px] w-[18px]" />
        <span aria-hidden className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 animate-pulse rounded-full bg-[#45c46c] ring-2 ring-navy dark:ring-surface-3" />
      </span>
      <span className="min-w-0 flex-1 leading-tight">
        <span className="num block truncate font-display text-[15px] font-bold">{headline}</span>
        <span className="block truncate text-xs opacity-75">
          {stageText(o.status, o.fulfillment, o.vendorName, o.ordersAhead)}
          {o.eta.late ? " · running late" : ""}
        </span>
      </span>
      {!readyNow && (
        <span className="num hidden shrink-0 items-center gap-1 rounded-full bg-white/10 px-2.5 py-1 text-xs font-semibold sm:inline-flex">
          <Clock aria-hidden className="h-3.5 w-3.5" />
          {minutesText(o.eta)}
        </span>
      )}
      <ChevronRight aria-hidden className="h-4 w-4 shrink-0 opacity-70" />
    </Link>
  );
}

function CartBar({
  count,
  total,
  pulseKey,
  lines,
  signedIn,
}: {
  count: number;
  total: number;
  pulseKey: number;
  lines: Parameters<typeof cartVendor>[0];
  signedIn: boolean;
}) {
  const { data: vendors } = useApi(listVendors, [], 300_000);
  const v = cartVendor(lines);
  const vendorName = v ? (vendors?.find((x) => x.id === v.id)?.name ?? v.name) : undefined;
  const [pulsing, setPulsing] = useState(false);
  const [lastPulse, setLastPulse] = useState(pulseKey);
  if (pulseKey !== lastPulse) {
    setLastPulse(pulseKey);
    setPulsing(true);
  }
  useEffect(() => {
    if (!pulsing) return;
    const t = window.setTimeout(() => setPulsing(false), 450);
    return () => window.clearTimeout(t);
  }, [pulsing]);

  return (
    <Link
      href={signedIn ? CART_PATH : "/login"}
      aria-label={`View cart: ${count} ${count === 1 ? "item" : "items"}, ${formatRs(total)}`}
      className={cn(
        "rise-in pointer-events-auto flex w-full max-w-xl items-center gap-3 rounded-2xl bg-brand px-4 py-3 text-on-brand shadow-[var(--shadow-raised)] transition-transform hover:bg-brand-hover",
        pulsing && "scale-[1.03]",
      )}
    >
      <span className="relative grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white/15">
        <ShoppingBag aria-hidden className="h-[18px] w-[18px]" />
        <span className="num absolute -right-1 -top-1 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-white px-1 text-[10px] font-bold text-brand">
          {count}
        </span>
      </span>
      <span className="min-w-0 flex-1 leading-tight">
        <span className="block font-display text-[15px] font-bold">View cart</span>
        <span className="block truncate text-xs opacity-85">
          {count} {count === 1 ? "item" : "items"} added{vendorName ? ` · ${vendorName}` : ""}
        </span>
      </span>
      <span className="num shrink-0 font-display text-[15px] font-bold">{formatRs(total)}</span>
      <ChevronRight aria-hidden className="h-4 w-4 shrink-0" />
    </Link>
  );
}
