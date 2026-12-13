"use client";

import { OrderStatusBadge } from "@/components/orders/OrderStatusBadge";
import { PageIntro } from "@/components/layout/PageIntro";
import { RidersArriving } from "@/components/tracking/RidersArriving";
import { Button } from "@/components/ui/Button";
import { Badge } from "@/components/ui/Badge";
import { EmptyState, PillTabs } from "@/components/ui/Panel";
import { Bike, ClipboardList, Search, Store } from "lucide-react";
import {
  advanceOrder,
  cashRefundReturned,
  incomingOrders,
  rejectCounterPayment,
  verifyCounterPayment,
} from "@/lib/api/cafeteria";
import { useAction, useApi } from "@/lib/hooks/useApi";
import type { Order, OrderStatus } from "@/lib/types";
import { slotLabel } from "@/lib/api/menu";
import { formatRs, formatWhen, timeAgo } from "@/lib/utils";
import { useState } from "react";
import { CancelOrderDialog } from "@/components/orders/CancelOrderDialog";
import { canCancel, cancelSummary } from "@/lib/cancel";
import { DIRECT_PAY_LEAD_MINUTES } from "@/lib/settlement";

const TABS: { id: string; label: string; statuses: OrderStatus[]; preOrder?: boolean; counter?: boolean }[] = [
  { id: "new", label: "New", statuses: ["placed"] },
  { id: "kitchen", label: "In kitchen", statuses: ["accepted", "preparing"] },
  { id: "ready", label: "Ready / out", statuses: ["ready", "out_for_delivery"] },
  { id: "later", label: "Pre-orders", statuses: ["placed", "accepted", "preparing", "ready"], preOrder: true },
  // Cash on Delivery: food paid at this counter. Split below into due, verified and expired.
  { id: "counter", label: "Counter payments", statuses: [], counter: true },
  { id: "done", label: "Completed", statuses: ["delivered"] },
  { id: "cancelled", label: "Cancelled", statuses: ["cancelled"] },
  { id: "all", label: "All", statuses: [] },
];

/** A pre-order that the kitchen can't start yet: the time (e.g. "11:30 AM, 10 Dec") it opens. */
function prepWaitLabel(o: Order): string | null {
  if (o.status !== "accepted" || !o.prepFrom) return null;
  const at = new Date(o.prepFrom);
  if (Number.isNaN(at.getTime()) || at.getTime() <= Date.now()) return null;
  const time = at.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return `${time}, ${at.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}`;
}

/** "12:30" → "12:30 PM"; anything else (e.g. "ASAP") as it is. */
function slotText(slot?: string | null) {
  return slot && /^\d{1,2}:\d{2}$/.test(slot) ? slotLabel(slot) : (slot ?? "ASAP");
}

/** Spice and notes the kitchen must act on: medium is the default, so it isn't repeated on every line. */
function lineNotes(o: Order) {
  return (o.lines ?? [])
    .filter((l) => (l.spice && l.spice !== "medium") || l.notes)
    .map((l) => `${l.name}: ${[l.spice && l.spice !== "medium" ? `${l.spice} spice` : "", l.notes ? `“${l.notes}”` : ""].filter(Boolean).join(" · ")}`);
}

const PAY_VIEWS = [
  { value: "due", label: "Awaiting payment" },
  { value: "verified", label: "Verified" },
  { value: "expired", label: "Expired / rejected" },
] as const;
type PayView = (typeof PAY_VIEWS)[number]["value"];

/** Where a counter payment belongs: still to take (before its deadline), verified, or past it / rejected. */
function payView(o: Order): PayView | null {
  const cp = o.counterPayment;
  if (!cp) return null;
  if (cp.status === "verified") return "verified";
  const late = cp.payBy ? Date.parse(cp.payBy) < new Date().getTime() : false;
  return cp.status === "awaiting" && o.status === "placed" && !late ? "due" : "expired";
}

function inTab(o: Order, t: (typeof TABS)[number]) {
  if (t.counter) return payView(o) === "due";
  if (t.preOrder) return Boolean(o.preOrder) && t.statuses.includes(o.status);
  return !t.statuses.length || t.statuses.includes(o.status);
}

function matches(o: Order, needle: string) {
  if (!needle) return true;
  const hay = [o.id, o.customerName, o.pickupToken ? `#${o.pickupToken}` : "", String(o.pickupToken ?? ""), ...o.items.map((i) => i.name)]
    .join(" ")
    .toLowerCase();
  return hay.includes(needle);
}

function primaryAction(o: Order): string | null {
  if (o.status === "placed" && o.counterPayment?.status === "awaiting") return null;
  if (o.status === "placed") return "Accept order";
  if (o.status === "accepted") return "Start preparing";
  if (o.status === "preparing") return "Mark ready";
  if (o.status === "ready" && o.fulfillment === "pickup") return "Mark collected";
  return null;
}

const clock = (iso?: string) =>
  iso ? new Date(iso).toLocaleString("en-GB", { hour: "numeric", minute: "2-digit", day: "numeric", month: "short" }) : "";

/** Cash delivery: the customer pays the whole food bill at this counter before the kitchen starts. */
function CounterPayment({ o, busy, run }: { o: Order; busy: string | null; run: ReturnType<typeof useAction>["run"] }) {
  const [receipt, setReceipt] = useState("");
  const [amount, setAmount] = useState(String(o.total));
  const [why, setWhy] = useState("Customer did not pay at the counter");
  const cp = o.counterPayment;
  if (!cp) return null;
  if (cp.status !== "awaiting" || o.status !== "placed") {
    if (cp.status === "verified") return null; // shown on the order line ("paid at your counter, receipt …")
    return (
      <p className="text-xs text-danger">
        Counter payment {cp.status === "rejected" ? "rejected" : cp.status === "expired" ? "expired: not verified in time" : "closed: order cancelled"}
        {cp.status === "rejected" && cp.note ? ` · ${cp.note}` : ""}
      </p>
    );
  }
  const late = cp.payBy ? Date.parse(cp.payBy) < new Date().getTime() : false;
  const minutes = cp.verifyMinutes ?? DIRECT_PAY_LEAD_MINUTES;
  return (
    <div className="rounded-xl border border-border p-3 text-sm">
      <p className="font-semibold">Cash on Delivery · waiting for the food payment at your counter: {formatRs(cp.amount)}</p>
      <p className="text-muted">
        {o.customerName} pays {o.id}
        {o.pickupToken ? ` (#${o.pickupToken})` : ""}. Payment deadline: {cp.payBy ? clock(cp.payBy) : "before the slot"}. Take the
        full amount in cash and record the receipt. Don&apos;t start preparing before the payment is confirmed. The rider collects
        only the delivery fee. Unconfirmed orders are cancelled {minutes} minutes before the slot.
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <input className="field h-9 w-40" placeholder="Receipt number" value={receipt} onChange={(e) => setReceipt(e.target.value)} aria-label="Receipt number" />
        <input className="field h-9 w-28" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} aria-label="Amount received" />
        <Button
          size="sm"
          disabled={busy === `p${o.id}` || late || receipt.trim().length < 3}
          onClick={() => void run(`p${o.id}`, () => verifyCounterPayment(o.id, receipt, Number(amount)), `${o.id}: payment confirmed. You can accept it now.`)}
        >
          Confirm payment
        </Button>
        <input className="field h-9 w-56" value={why} onChange={(e) => setWhy(e.target.value)} aria-label="Reason for rejecting" />
        <Button size="sm" variant="danger" disabled={busy === `x${o.id}`}
          onClick={() => void run(`x${o.id}`, () => rejectCounterPayment(o.id, why), `${o.id} cancelled: payment not received.`)}>
          Not paid
        </Button>
      </div>
      {late && <p className="mt-1 text-danger">Too late to confirm: the payment deadline has passed. The order is cancelled automatically.</p>}
    </div>
  );
}

export default function CafeteriaOrdersPage() {
  const { data, loading, reload } = useApi(incomingOrders);
  const [tab, setTab] = useState("new");
  const [payTab, setPayTab] = useState<PayView>("due");
  const [cancelling, setCancelling] = useState<Order | null>(null);
  const [cancelledMsg, setCancelledMsg] = useState("");
  const [q, setQ] = useState("");
  const { busy, error, message, run } = useAction();

  const orders = data ?? [];
  const current = TABS.find((t) => t.id === tab)!;
  const needle = q.trim().toLowerCase();
  const rows = orders.filter((o) => (current.counter ? payView(o) === payTab : inTab(o, current)) && matches(o, needle));

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Cafeteria / Orders & Pre-Orders"
        title="Tickets coming into the kitchen."
        subtitle="Accept, prepare and hand over orders. Customers and riders are notified at each step."
      />
      <RidersArriving />
      <div className="panel flex flex-wrap items-center gap-3 p-3">
        <label className="relative min-w-0 flex-1 basis-64">
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-subtle" />
          <input
            className="field !pl-9"
            type="search"
            placeholder="Find an order: number, pickup #, customer or food"
            aria-label="Find an order"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </label>
        <div className="max-w-full overflow-x-auto">
          <PillTabs
            label="Order lanes"
            className="w-max flex-nowrap"
            value={tab}
            onChange={setTab}
            options={TABS.map((t) => ({ value: t.id, label: t.label, count: orders.filter((o) => inTab(o, t)).length }))}
          />
        </div>
      </div>
      {current.counter && (
        <div className="max-w-full overflow-x-auto">
          <PillTabs
            label="Counter payments"
            className="w-max flex-nowrap"
            value={payTab}
            onChange={setPayTab}
            options={PAY_VIEWS.map((v) => ({ value: v.value, label: v.label, count: orders.filter((o) => payView(o) === v.value).length }))}
          />
        </div>
      )}
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      {(cancelledMsg || message) && <p className="note-ok rounded-xl px-3 py-2 text-sm">{cancelledMsg || message}</p>}
      {loading && !data && (
        <div className="grid gap-4 xl:grid-cols-2">
          {Array.from({ length: 2 }).map((_, i) => (
            <div key={i} className="skeleton h-44 rounded-2xl" />
          ))}
        </div>
      )}
      {!loading && rows.length === 0 && (
        <div className="panel">
          <EmptyState icon={ClipboardList} title={needle ? "No matching orders" : "This lane is clear"}>
            {needle ? "No orders match your search in this lane." : "No orders in this lane."}
          </EmptyState>
        </div>
      )}
      <div className="grid items-start gap-4 xl:grid-cols-2">
      {rows.map((o) => {
        const action = primaryAction(o);
        const waitUntil = prepWaitLabel(o);
        return (
          <article key={o.id} className="panel overflow-hidden">
            <div
              aria-hidden
              className={`h-1 ${o.status === "placed" ? "bg-warn" : o.status === "cancelled" ? "bg-danger" : o.status === "ready" ? "bg-brand" : o.status === "delivered" ? "bg-border-strong" : "bg-blue"}`}
            />
            <div className="space-y-3 p-4 sm:p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex min-w-0 gap-3">
                <span className="grid h-12 min-w-12 shrink-0 place-items-center rounded-xl bg-navy px-2 font-display text-lg font-extrabold text-on-navy dark:bg-surface-3">
                  {o.pickupToken ? `#${o.pickupToken}` : <ClipboardList aria-hidden className="h-5 w-5" />}
                </span>
                <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-2 font-display font-bold">
                  {o.id} · {o.customerName}
                  {o.preOrder && <Badge tone="info">Pre-order</Badge>}
                </p>
                <p className="mt-0.5 text-sm">
                  {o.items.map((i) => `${i.qty}× ${i.name}`).join(", ")} <span className="text-muted">· {o.payment}</span>
                  {o.counterPayment?.status === "verified"
                    ? ` (paid at your counter, receipt ${o.counterPayment.receipt})`
                    : o.counterPayment
                      ? ""
                      : o.paymentStatus === "pending" ? " (collect cash)" : ""}
                </p>
                <p className="mt-1 flex flex-wrap items-center gap-1 text-xs text-muted">
                  {o.fulfillment === "delivery" ? <Bike aria-hidden className="h-3.5 w-3.5" /> : <Store aria-hidden className="h-3.5 w-3.5" />}
                  {o.fulfillment === "delivery" ? `Delivery → ${o.destination}` : "Pickup at your counter"} ·{" "}
                  {o.preOrder ? `pre-order for ${o.scheduledFor}, ` : ""}
                  slot {slotText(o.slot)} · placed {formatWhen(o.createdAt, o.placedAt)} ({timeAgo(o.createdAt).toLowerCase()})
                </p>
                {lineNotes(o).length > 0 && <p className="text-xs font-semibold text-warn">{lineNotes(o).join(" | ")}</p>}
                {o.notes && <p className="text-xs font-semibold">Note: {o.notes}</p>}
                {o.status === "cancelled" && <p className="text-xs text-danger">{cancelSummary(o, "cafeteria")}</p>}
                {(o.settlement?.cafeteriaKept ?? 0) > 0 && (
                  <p className="text-xs text-muted">You keep {formatRs(o.settlement!.cafeteriaKept)} (50% of the food): the customer cancelled after you accepted.</p>
                )}
              </div>
              </div>
              <div className="text-right">
                <OrderStatusBadge status={o.status} />
                <p className="num mt-2 font-display text-lg font-bold">{formatRs(o.total)}</p>
              </div>
            </div>
            <CounterPayment o={o} busy={busy} run={run} />
            {o.refunds
              ?.filter((r) => r.source === "cafeteria_direct" && r.status === "pending")
              .map((r) => (
                <div key={r.id} className="flex flex-wrap items-center gap-2 rounded-xl border border-border p-3 text-sm">
                  <span>
                    Give the customer <strong>{formatRs(r.amount)}</strong> back in cash (they paid at your counter).
                  </span>
                  <Button size="sm" disabled={busy === r.id}
                    onClick={() => void run(r.id, () => cashRefundReturned(r.id), `${o.id}: cash refund recorded.`)}>
                    Cash handed back
                  </Button>
                </div>
              ))}
            <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
              {action && (
                <Button
                  size="sm"
                  disabled={busy === o.id || Boolean(waitUntil)}
                  onClick={() => void run(o.id, () => advanceOrder(o.id), (r) => `${r.id} → ${r.status === "delivered" ? "collected" : r.status.replaceAll("_", " ")}.`)}
                >
                  {busy === o.id ? "Updating…" : action}
                </Button>
              )}
              {waitUntil && <span className="text-sm text-muted">Pre-order · start preparing from {waitUntil}</span>}
              {o.status === "ready" && o.fulfillment === "pickup" && (
                <span className="text-sm text-muted">
                  {o.pickupToken ? `Hand it over when the customer shows pickup number #${o.pickupToken}.` : "Hand it over at the counter."}
                </span>
              )}
              {o.status === "ready" && o.fulfillment === "delivery" && (
                <span className="text-sm text-muted">{o.courierName ? `Rider ${o.courierName} is on the way` : "Waiting for a rider to accept…"}</span>
              )}
              {o.status === "out_for_delivery" && <span className="text-sm text-muted">Out with {o.courierName}</span>}
              {canCancel(o, "cafeteria") && (
                <Button
                  size="sm"
                  variant="outline"
                  className="ml-auto !border-danger/40 !text-danger hover:!bg-danger-soft"
                  onClick={() => setCancelling(o)}
                >
                  {o.status === "placed" ? "Decline order" : "Cancel order"}
                </Button>
              )}
            </div>
            </div>
          </article>
        );
      })}
      </div>
      {cancelling && (
        <CancelOrderDialog
          order={cancelling}
          role="cafeteria"
          onClose={() => setCancelling(null)}
          onCancelled={(o) => {
            setCancelledMsg(`${o.id} cancelled. The customer sees your reason${o.paymentStatus === "refunded" ? " and got a full refund" : ""}.`);
            void reload();
          }}
        />
      )}
    </div>
  );
}
