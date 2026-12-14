"use client";

import { OrderStatusBadge } from "@/components/orders/OrderStatusBadge";
import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { EmptyState, Panel, PillTabs } from "@/components/ui/Panel";
import { ArrowRight, Bike, CalendarClock, CalendarRange, CircleX, Download, FileText, Receipt, RotateCcw, ShoppingBag, Store } from "lucide-react";
import { listSlots } from "@/lib/api/menu";
import { ACTIVE_STATUSES, getReceipt, listMyOrders, rescheduleOrder } from "@/lib/api/orders";
import { CancelOrderDialog } from "@/components/orders/CancelOrderDialog";
import { COMPLAINT_TONE, ComplaintDialog } from "@/components/orders/ComplaintDialog";
import { ReorderDialog } from "@/components/orders/ReorderDialog";
import { canReorder } from "@/lib/api/reorder";
import { listMyComplaints } from "@/lib/api/complaints";
import { PREP_STARTED_MESSAGE, canCancel, cancelSummary, preparationStarted } from "@/lib/cancel";
import { cancelQuoteText } from "@/components/orders/MoneyNotes";
import { useAction, useApi } from "@/lib/hooks/useApi";
import type { Order } from "@/lib/types";
import { downloadText, formatRs, formatWhen } from "@/lib/utils";
import Link from "next/link";
import { useMemo, useState } from "react";

const FILTERS = ["All orders", "Active", "Pre-Orders", "Completed", "Cancelled"] as const;
type Filter = (typeof FILTERS)[number];

function matches(o: Order, f: Filter) {
  if (f === "Active") return ACTIVE_STATUSES.includes(o.status);
  if (f === "Pre-Orders") return Boolean(o.preOrder);
  if (f === "Completed") return o.status === "delivered";
  if (f === "Cancelled") return o.status === "cancelled";
  return true;
}

export default function OrdersPage() {
  const { data, loading, reload } = useApi(listMyOrders);
  const [cancelling, setCancelling] = useState<Order | null>(null);
  const [reporting, setReporting] = useState<Order | null>(null);
  const [reordering, setReordering] = useState<Order | null>(null);
  const { data: complaints, reload: reloadComplaints } = useApi(listMyComplaints);
  const [cancelledMsg, setCancelledMsg] = useState("");
  const [filter, setFilter] = useState<Filter>("All orders");
  const [last30, setLast30] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newSlot, setNewSlot] = useState<string | null>(null);
  const [now] = useState(() => Date.now());
  const { busy, error, message, run } = useAction();

  const orders = useMemo(() => data ?? [], [data]);
  const rows = useMemo(() => {
    const from = now - 30 * 86_400_000;
    return orders.filter((o) => matches(o, filter) && (!last30 || new Date(o.createdAt ?? 0).getTime() >= from));
  }, [orders, filter, last30, now]);

  const upcoming = orders.filter((o) => o.status === "placed" || o.status === "accepted");
  const selected = upcoming.find((o) => o.id === selectedId) ?? upcoming.find((o) => o.preOrder) ?? upcoming[0];
  const { data: slots } = useApi(() => listSlots(selected?.scheduledFor), [selected?.scheduledFor]);

  async function downloadReceipts() {
    const paid = rows.filter((o) => o.status !== "cancelled");
    if (!paid.length) return;
    const texts = await Promise.all(paid.map((o) => getReceipt(o.id)));
    downloadText(`jeats-receipts-${new Date().toISOString().slice(0, 10)}.txt`, texts.join("\n\n"));
  }

  return (
    <div className="space-y-6">
      <PageIntro
        crumb="Customer / My Orders & Pre-Orders"
        title="Every bite, accounted for."
        subtitle="Your order history and upcoming campus meals."
      />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PillTabs
          label="Order filters"
          value={filter}
          onChange={setFilter}
          options={FILTERS.map((f) => ({ value: f, label: f, count: orders.filter((o) => matches(o, f)).length }))}
        />
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" aria-pressed={last30} onClick={() => setLast30((v) => !v)}>
            <CalendarRange aria-hidden className="h-4 w-4" />
            {last30 ? "Last 30 days" : "All time"}
          </Button>
          <Button size="sm" variant="outline" onClick={() => void downloadReceipts()} disabled={!rows.length}>
            <Download aria-hidden className="h-4 w-4" />
            Download receipts
          </Button>
        </div>
      </div>
      <Panel title="Order history" description={`${rows.length} order${rows.length === 1 ? "" : "s"}`} icon={Receipt} flush>
        {loading && !data && (
          <div className="space-y-2 p-5">
            {Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="skeleton h-16 rounded-xl" />
            ))}
          </div>
        )}
        {!loading && rows.length === 0 && (
          <EmptyState
            icon={ShoppingBag}
            title="No orders match this filter"
            action={
              <Link href="/customer/explore" className={buttonClass({ size: "sm" })}>
                Order something <ArrowRight aria-hidden className="h-4 w-4" />
              </Link>
            }
          />
        )}
        <ul className="divide-y divide-border">
          {rows.map((o) => (
            <li key={o.id} className="grid gap-3 px-5 py-4 transition-colors hover:bg-[color-mix(in_srgb,var(--surface-2)_45%,transparent)] md:grid-cols-[minmax(0,1.6fr)_minmax(0,0.9fr)_auto_minmax(0,1fr)] md:items-center">
              <div className="flex min-w-0 items-start gap-3">
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-surface-2 text-muted">
                  {o.fulfillment === "delivery" ? <Bike aria-hidden className="h-[18px] w-[18px]" /> : <Store aria-hidden className="h-[18px] w-[18px]" />}
                </span>
                <div className="min-w-0">
                  <p className="text-sm">
                    <Link href={`/customer/track?id=${o.id}`} className="font-display font-bold hover:text-brand">
                      {o.id}
                    </Link>
                    <span className="text-muted"> · {formatWhen(o.createdAt, o.placedAt)}</span>
                  </p>
                  <p className="mt-0.5 line-clamp-2 text-sm text-muted">{o.items.map((i) => `${i.qty}× ${i.name}`).join(", ")}</p>
                </div>
              </div>
              <p className="text-sm capitalize text-muted md:text-text">
                {o.fulfillment}
                {o.slot ? ` · ${o.slot}` : ""}
                {o.preOrder ? " · pre-order" : ""}
              </p>
              <div className="flex items-center gap-3 md:block">
                <OrderStatusBadge status={o.status} />
                {o.status === "cancelled" && <p className="mt-1 text-xs text-danger md:max-w-[14rem]">{cancelSummary(o)}</p>}
                {canCancel(o, "customer") && (
                  <button
                    type="button"
                    className="mt-1 inline-flex items-center gap-1 rounded-full border border-danger/40 px-2.5 py-0.5 text-xs font-semibold text-danger hover:bg-danger-soft"
                    onClick={() => setCancelling(o)}
                  >
                    <CircleX aria-hidden className="h-3.5 w-3.5" /> Cancel
                  </button>
                )}
                {preparationStarted(o) && (
                  <p className="mt-1 text-xs text-muted md:max-w-[14rem]" title={PREP_STARTED_MESSAGE}>
                    Preparation started · can&apos;t be cancelled
                  </p>
                )}
                {(() => {
                  const c = (complaints ?? []).find((x) => x.orderId === o.id);
                  if (c) {
                    return (
                      <button type="button" className="mt-1 block text-left" onClick={() => setReporting(o)}>
                        <Badge tone={COMPLAINT_TONE[c.status]} dot className="capitalize">
                          Report {c.status}
                        </Badge>
                      </button>
                    );
                  }
                  return o.status !== "placed" && !canCancel(o, "customer") ? (
                    <button type="button" className="mt-1 block text-xs font-semibold text-muted hover:text-text hover:underline" onClick={() => setReporting(o)}>
                      Report a problem
                    </button>
                  ) : null;
                })()}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 md:flex-col md:items-end md:gap-0.5">
                <p className="num font-display text-base font-bold">{formatRs(o.total)}</p>
                {canReorder(o) && (
                  <button
                    type="button"
                    className="inline-flex items-center gap-1 rounded-full border border-brand/40 px-2.5 py-0.5 text-xs font-semibold text-brand hover:bg-brand-soft"
                    onClick={() => setReordering(o)}
                    aria-label={`Reorder ${o.id}`}
                  >
                    <RotateCcw aria-hidden className="h-3.5 w-3.5" /> Reorder
                  </button>
                )}
                {o.status === "cancelled" ? (
                  <span className="text-xs text-muted">
                    {({ refunded: "Refunded", part_refunded: "Part refunded", refund_pending: "Refund pending", paid: "Not refunded" } as Record<string, string>)[
                      o.paymentStatus ?? ""
                    ] ?? "No charge"}
                    {o.paymentStatus && o.paymentStatus !== "pending" && (
                      <>
                        {" · "}
                        <Link href={`/customer/receipt?id=${o.id}`} className="font-semibold text-brand hover:underline">
                          Receipt
                        </Link>
                      </>
                    )}
                  </span>
                ) : o.payment === "card" && o.paymentStatus === "pending" ? (
                  <span className="text-xs text-muted">Awaiting card payment</span>
                ) : (
                  <Link
                    href={`/customer/receipt?id=${o.id}`}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline"
                    aria-label={`Receipt for ${o.id}`}
                  >
                    {o.paymentStatus === "pending"
                      ? o.counterPayment ? "Pay at the cafeteria counter" : "Pay on pickup"
                      : "Paid"} · RC-{o.id.slice(3)}
                    <FileText aria-hidden className="h-3 w-3" />
                  </Link>
                )}
              </div>
            </li>
          ))}
        </ul>
      </Panel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel
          title={selected ? `Upcoming · ${selected.id}` : "Upcoming"}
          icon={CalendarClock}
          actions={
            selected && upcoming.length > 1 ? (
                  <select
                    aria-label="Choose an upcoming order"
                    className="field !min-h-9 !w-auto !py-1 text-sm"
                    value={selected.id}
                    onChange={(e) => {
                      setSelectedId(e.target.value);
                      setNewSlot(null);
                    }}
                  >
                    {upcoming.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.id}
                      </option>
                    ))}
                  </select>
            ) : undefined
          }
        >
          {selected ? (
            <>
              <Badge tone="soft" dot className="capitalize">
                {selected.preOrder ? "Scheduled" : selected.status} · {selected.fulfillment}
              </Badge>
              <p className="mt-3 font-semibold">
                {selected.scheduledFor ?? "Today"} · {selected.slot ?? "ASAP"}
              </p>
              <p className="text-sm text-muted">
                {selected.vendorName} · {selected.items.map((i) => `${i.qty} ${i.name}`).join(", ")}
              </p>
              {selected.status === "placed" ? (
                <>
                  <p className="mt-4 text-sm font-semibold">Reschedule to</p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {(slots ?? []).map((s) => (
                      <Button
                        key={s.id}
                        size="sm"
                        variant={(newSlot ?? selected.slot) === s.id ? "primary" : "outline"}
                        disabled={!s.available}
                        onClick={() => setNewSlot(s.id)}
                      >
                        {s.label}
                        {s.available ? "" : ` · ${s.hint}`}
                      </Button>
                    ))}
                  </div>
                  <Button
                    size="sm"
                    className="mt-3"
                    disabled={!newSlot || newSlot === selected.slot || busy === "reschedule"}
                    onClick={() =>
                      void run("reschedule", () => rescheduleOrder(selected.id, newSlot!), `Rescheduled ${selected.id} to ${newSlot}.`).then(() =>
                        setNewSlot(null),
                      )
                    }
                  >
                    Confirm reschedule
                  </Button>
                </>
              ) : (
                <p className="mt-4 text-sm text-muted">The kitchen accepted this order, so the time slot is locked.</p>
              )}
            </>
          ) : (
            <EmptyState
              icon={CalendarClock}
              title="No upcoming orders"
              action={<Link href="/customer/explore" className={buttonClass({ size: "sm" })}>Explore food</Link>}
            >
              Schedule tomorrow&apos;s lunch from checkout with Pre-order.
            </EmptyState>
          )}
        </Panel>
        <Panel title={`Cancel ${selected?.preOrder ? "pre-order" : "order"}`} icon={CircleX}>
          {selected ? (
            <>
              <p className="text-sm">
                Cancel {selected.id} scheduled for {selected.scheduledFor ?? "today"} {selected.slot ?? ""}?
              </p>
              <p className="note-warn mt-3 rounded-xl px-3 py-2 text-sm">
                {cancelQuoteText(selected)}
              </p>
              <Button variant="outline" className="mt-4 !border-danger/40 !text-danger hover:!bg-danger-soft" onClick={() => setCancelling(selected)}>
                <CircleX aria-hidden className="h-4 w-4" /> Cancel {selected.preOrder ? "pre-order" : "order"}
              </Button>
            </>
          ) : (
            <p className="text-sm text-muted">Orders can be cancelled until the kitchen starts preparing them.</p>
          )}
          {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
          {(cancelledMsg || message) && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{cancelledMsg || message}</p>}
        </Panel>
      </div>
      {reordering && <ReorderDialog order={reordering} onClose={() => setReordering(null)} />}
      {reporting && (
        <ComplaintDialog
          order={reporting}
          existing={(complaints ?? []).find((x) => x.orderId === reporting.id)}
          onClose={() => setReporting(null)}
          onChanged={() => void reloadComplaints()}
        />
      )}
      {cancelling && (
        <CancelOrderDialog
          order={cancelling}
          role="customer"
          onClose={() => setCancelling(null)}
          onCancelled={(o) => {
            setCancelledMsg(`${o.id} cancelled.${o.settlement?.customerRefund ? ` ${formatRs(o.settlement.customerRefund)} refund ${o.paymentStatus === "refund_pending" ? "on its way" : "completed"}.` : ""}`);
            void reload();
          }}
        />
      )}
    </div>
  );
}
