"use client";

import { OrderStatusBadge } from "@/components/orders/OrderStatusBadge";
import { PageIntro } from "@/components/layout/PageIntro";
import { RidersArriving } from "@/components/tracking/RidersArriving";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import {
  advanceOrder,
  cashRefundReturned,
  incomingOrders,
  rejectCounterPayment,
  rejectOrder,
  verifyCounterPayment,
} from "@/lib/api/cafeteria";
import { useAction, useApi } from "@/lib/hooks/useApi";
import type { Order, OrderStatus } from "@/lib/types";
import { slotLabel } from "@/lib/api/menu";
import { formatRs, formatWhen, timeAgo } from "@/lib/utils";
import { useState } from "react";

const TABS: { id: string; label: string; statuses: OrderStatus[]; preOrder?: boolean }[] = [
  { id: "new", label: "New", statuses: ["placed"] },
  { id: "kitchen", label: "In kitchen", statuses: ["accepted", "preparing"] },
  { id: "ready", label: "Ready / out", statuses: ["ready", "out_for_delivery"] },
  { id: "later", label: "Pre-orders", statuses: ["placed", "accepted", "preparing", "ready"], preOrder: true },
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

function inTab(o: Order, t: (typeof TABS)[number]) {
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
  if (!cp || cp.status !== "awaiting" || o.status !== "placed") return null;
  const late = cp.payBy ? Date.parse(cp.payBy) < new Date().getTime() : false;
  return (
    <div className="rounded-xl border border-line p-3 text-sm">
      <p className="font-semibold">Waiting for the food payment at your counter: {formatRs(cp.amount)}</p>
      <p className="text-muted">
        Take the full amount in cash and record the receipt {cp.payBy ? `by ${clock(cp.payBy)}` : ""}. The rider will collect only
        the delivery fee. Unconfirmed orders are cancelled an hour before the slot.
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
      {late && <p className="mt-1 text-danger">Too late to confirm: the hour before the slot has started.</p>}
    </div>
  );
}

export default function CafeteriaOrdersPage() {
  const { data, loading } = useApi(incomingOrders);
  const [tab, setTab] = useState("new");
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [reason, setReason] = useState("Item sold out");
  const [q, setQ] = useState("");
  const { busy, error, message, run } = useAction();

  const orders = data ?? [];
  const current = TABS.find((t) => t.id === tab)!;
  const needle = q.trim().toLowerCase();
  const rows = orders.filter((o) => inTab(o, current) && matches(o, needle));

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Cafeteria / Orders & Pre-Orders"
        title="Tickets coming into the kitchen."
        subtitle="Accept, prepare and hand over orders. Customers and riders are notified at each step."
      />
      <RidersArriving />
      <input
        className="field max-w-sm"
        type="search"
        placeholder="Find an order: number, pickup #, customer or food"
        aria-label="Find an order"
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => {
          const n = orders.filter((o) => inTab(o, t)).length;
          return (
            <Button key={t.id} size="sm" variant={tab === t.id ? "soft" : "outline"} onClick={() => setTab(t.id)}>
              {t.label} · {n}
            </Button>
          );
        })}
      </div>
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {loading && !data && <Card className="text-sm text-muted">Loading tickets…</Card>}
      {!loading && rows.length === 0 && (
        <Card className="text-sm text-muted">{needle ? "No orders match your search in this lane." : "No orders in this lane."}</Card>
      )}
      {rows.map((o) => {
        const action = primaryAction(o);
        const waitUntil = prepWaitLabel(o);
        return (
          <Card key={o.id} className="space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="font-semibold">
                  {o.pickupToken ? `#${o.pickupToken} · ` : ""}
                  {o.id} · {o.customerName}
                  {o.preOrder && <span className="ml-2 text-xs font-normal text-brand">Pre-order</span>}
                </p>
                <p className="text-sm text-muted">
                  {o.items.map((i) => `${i.qty}× ${i.name}`).join(", ")} · {o.payment}
                  {o.counterPayment?.status === "verified"
                    ? ` (paid at your counter, receipt ${o.counterPayment.receipt})`
                    : o.counterPayment
                      ? ""
                      : o.paymentStatus === "pending" ? " (collect cash)" : ""}
                </p>
                <p className="text-xs text-muted">
                  {o.fulfillment === "delivery" ? `Delivery → ${o.destination}` : "Pickup at your counter"} ·{" "}
                  {o.preOrder ? `pre-order for ${o.scheduledFor}, ` : ""}
                  slot {slotText(o.slot)} · placed {formatWhen(o.createdAt, o.placedAt)} ({timeAgo(o.createdAt).toLowerCase()})
                </p>
                {lineNotes(o).length > 0 && <p className="text-xs font-semibold text-warn">{lineNotes(o).join(" | ")}</p>}
                {o.notes && <p className="text-xs font-semibold">Note: {o.notes}</p>}
                {o.cancelReason && <p className="text-xs text-danger">Cancelled: {o.cancelReason}</p>}
                {(o.settlement?.cafeteriaKept ?? 0) > 0 && (
                  <p className="text-xs text-muted">You keep {formatRs(o.settlement!.cafeteriaKept)} (50% of the food): the customer cancelled after you accepted.</p>
                )}
              </div>
              <div className="text-right">
                <OrderStatusBadge status={o.status} />
                <p className="mt-2 font-semibold">{formatRs(o.total)}</p>
              </div>
            </div>
            <CounterPayment o={o} busy={busy} run={run} />
            {o.refunds
              ?.filter((r) => r.source === "cafeteria_direct" && r.status === "pending")
              .map((r) => (
                <div key={r.id} className="flex flex-wrap items-center gap-2 rounded-xl border border-line p-3 text-sm">
                  <span>
                    Give the customer <strong>{formatRs(r.amount)}</strong> back in cash (they paid at your counter).
                  </span>
                  <Button size="sm" disabled={busy === r.id}
                    onClick={() => void run(r.id, () => cashRefundReturned(r.id), `${o.id}: cash refund recorded.`)}>
                    Cash handed back
                  </Button>
                </div>
              ))}
            <div className="flex flex-wrap items-center gap-2">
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
              {["placed", "accepted", "preparing"].includes(o.status) &&
                (rejecting === o.id ? (
                  <span className="flex flex-wrap items-center gap-2">
                    <input
                      className="field h-9 w-56"
                      value={reason}
                      aria-label={`Reason for rejecting ${o.id}`}
                      onChange={(e) => setReason(e.target.value)}
                    />
                    <Button
                      size="sm"
                      variant="danger"
                      disabled={busy === `r${o.id}`}
                      onClick={() =>
                        void run(`r${o.id}`, () => rejectOrder(o.id, reason), `${o.id} rejected. Any payment is refunded in full.`).then(() => setRejecting(null))
                      }
                    >
                      Confirm reject
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setRejecting(null)}>
                      Keep
                    </Button>
                  </span>
                ) : (
                  <Button size="sm" variant="outline" onClick={() => setRejecting(o.id)}>
                    Reject
                  </Button>
                ))}
            </div>
          </Card>
        );
      })}
    </div>
  );
}
