"use client";

import { OrderStatusBadge } from "./OrderStatusBadge";
import { PageIntro } from "@/components/layout/PageIntro";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { EmptyState, Panel } from "@/components/ui/Panel";
import { SafeImage } from "@/components/ui/SafeImage";
import { Bike, Check, FileText, KeyRound, MapPin, Radio, Receipt } from "lucide-react";
import { getVendorQueue } from "@/lib/api/menu";
import { listMyOrders, ACTIVE_STATUSES } from "@/lib/api/orders";
import { CancelOrderDialog } from "@/components/orders/CancelOrderDialog";
import { PREP_STARTED_MESSAGE, canCancel, cancelSummary, preparationStarted } from "@/lib/cancel";
import { CampusOrderMap } from "@/components/tracking/CampusOrderMap";
import { CustomerLiveTracking } from "@/components/tracking/CustomerLiveTracking";
import { liveMapAvailable } from "@/lib/api/tracking";
import { CounterPaymentNote, RefundNotes } from "@/components/orders/MoneyNotes";
import { useApi } from "@/lib/hooks/useApi";
import type { Order, OrderStatus } from "@/lib/types";
import { formatRs, formatWhen, paymentLabel } from "@/lib/utils";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

const DELIVERY_STEPS: { status: OrderStatus; label: string }[] = [
  { status: "placed", label: "Placed" },
  { status: "accepted", label: "Accepted" },
  { status: "preparing", label: "Preparing" },
  { status: "ready", label: "Ready" },
  { status: "out_for_delivery", label: "Out for delivery" },
  { status: "delivered", label: "Delivered" },
];
const PICKUP_STEPS = DELIVERY_STEPS.filter((s) => s.status !== "out_for_delivery").map((s) =>
  s.status === "ready" ? { ...s, label: "Ready for pickup" } : s.status === "delivered" ? { ...s, label: "Collected" } : s,
);

function preOrderWhen(order: Order) {
  const day = order.scheduledFor
    ? new Date(`${order.scheduledFor.slice(0, 10)}T00:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })
    : "its day";
  return `${order.slot ?? "12:00"} on ${day}`;
}

function eta(order: Order) {
  if (order.preOrder && (order.status === "placed" || order.status === "accepted")) {
    const started = order.prepFrom ? new Date(order.prepFrom).getTime() <= Date.now() : false;
    if (order.status === "placed") return `Pre-order for ${preOrderWhen(order)} · the kitchen will accept it before then`;
    if (!started) return `Kitchen accepted · cooking starts about an hour before ${preOrderWhen(order)}`;
  }
  const map: Partial<Record<OrderStatus, string>> = {
    placed: "Waiting for the kitchen to accept · about 20 min",
    accepted: "Kitchen accepted · about 15 min",
    preparing: "Being prepared · about 10 min",
    ready: order.fulfillment === "pickup" ? "Ready at the counter — show your order number" : order.courierName ? `${order.courierName} is heading to the counter` : "Waiting for a rider to accept",
    out_for_delivery: liveMapAvailable() ? "On the way · the live map shows where your rider is" : "On the way · about 8 min walking",
    delivered: "Delivered. Enjoy your meal!",
    cancelled: cancelSummary(order),
  };
  return map[order.status] ?? "";
}

export function TrackOrderView() {
  const router = useRouter();
  const params = useSearchParams();
  const requested = params.get("id");
  const { data: orders, loading, reload } = useApi(listMyOrders);
  const [cancelling, setCancelling] = useState(false);
  const [cancelled, setCancelled] = useState("");

  const list = orders ?? [];
  const active = list.filter((o) => ACTIVE_STATUSES.includes(o.status));
  const order = (requested && list.find((o) => o.id === requested)) || active[0] || list[0];
  const inKitchen = Boolean(order && ["accepted", "preparing"].includes(order.status) && order.vendorId);
  const { data: queue } = useApi(
    () => (inKitchen && order?.vendorId ? getVendorQueue(order.vendorId, order.id) : Promise.resolve(undefined)),
    [inKitchen ? order.id : "", order?.status],
  );

  if (loading && !orders) return <Card className="text-sm text-muted">Loading your orders…</Card>;

  if (!order) {
    return (
      <div className="space-y-6">
        <PageIntro crumb="Customer / Track Order" title="Follow every bite to your door." subtitle="You have no orders yet." />
        <div className="panel">
          <EmptyState icon={MapPin} title="Nothing to track yet" action={<Link href="/customer/explore" className={buttonClass()}>Explore food</Link>}>
            Place an order and it will appear here with live status updates.
          </EmptyState>
        </div>
      </div>
    );
  }

  const steps = order.fulfillment === "pickup" ? PICKUP_STEPS : DELIVERY_STEPS;
  const reached = new Map((order.timeline ?? []).map((t) => [t.status, t.at]));
  const currentIdx = steps.findIndex((s) => s.status === order.status);
  const first = order.lines?.[0];

  return (
    <div className="space-y-6">
      <PageIntro
        crumb="Customer / Track Order"
        title="Follow every bite to your door."
        subtitle="Status updates live as the kitchen and rider progress your order."
      />
      {list.length > 1 && (
        <label className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-semibold">Order</span>
          <select className="field max-w-xs" value={order.id} onChange={(e) => router.replace(`/customer/track?id=${e.target.value}`)}>
            {list.slice(0, 20).map((o) => (
              <option key={o.id} value={o.id}>
                {o.id} · {o.status.replaceAll("_", " ")} · {formatWhen(o.createdAt)}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
        <Panel title={order.id} icon={Receipt} actions={<OrderStatusBadge status={order.status} />}>
          <div className="flex gap-4">
            {first?.image && (
              <div className="relative h-20 w-20 shrink-0 overflow-hidden rounded-xl bg-surface-2">
                <SafeImage src={first.image} alt="" fill sizes="80px" className="object-cover" />
              </div>
            )}
            <div className="min-w-0">
              <p className="font-display font-bold">{order.items.map((i) => `${i.qty}× ${i.name}`).join(", ")}</p>
              <p className="text-sm text-muted capitalize">
                {order.fulfillment} · {order.vendorName} {order.destination && order.fulfillment === "delivery" ? `→ ${order.destination}` : ""} ·{" "}
                {formatRs(order.total)}
              </p>
              <p className="text-xs text-muted">
                {order.preOrder && order.scheduledFor ? `Pre-order for ${order.scheduledFor} · ` : ""}
                {order.slot ? `Slot ${order.slot} · ` : ""}
                Paid by {order.payment} · {paymentLabel(order)}
              </p>
              {order.riderFeeCash && !!order.deliveryFee && (
                <p className="mt-1 text-sm font-semibold">
                  Pay your rider {formatRs(order.deliveryFee)} in cash at the door
                  {order.feeBreakdown && order.feeBreakdown.rainSurcharge > 0
                    ? ` (${formatRs(order.feeBreakdown.normal)} + ${formatRs(order.feeBreakdown.rainSurcharge)} rain)`
                    : ""}
                  .
                </p>
              )}
              <CounterPaymentNote order={order} />
            </div>
          </div>
          {order.status === "cancelled" ? (
            <>
              <p className="note-danger mt-6 rounded-xl px-3 py-2 text-sm">{eta(order)}</p>
              <RefundNotes order={order} />
            </>
          ) : (
            <ol className="mt-6 rounded-xl border border-border bg-bg-elevated p-4">
              {steps.map((s, i) => {
                const done = i <= currentIdx;
                const now = i === currentIdx && order.status !== "delivered";
                return (
                  <li key={s.status} className="relative flex items-center gap-3 pb-4 text-sm last:pb-0">
                    {i < steps.length - 1 && (
                      <span aria-hidden className={`absolute left-[11px] top-6 h-[calc(100%-1rem)] w-0.5 rounded-full ${i < currentIdx ? "bg-brand" : "bg-border-strong"}`} />
                    )}
                    <span
                      className={`relative grid h-6 w-6 shrink-0 place-items-center rounded-full ${done ? "bg-brand text-on-brand" : "border-2 border-border-strong bg-surface"} ${now ? "ring-4 ring-brand/20" : ""}`}
                    >
                      {done && <Check aria-hidden className="h-3.5 w-3.5" />}
                    </span>
                    <span className={done ? "font-semibold" : "text-muted"}>{s.label}</span>
                    {now && <span className="rounded-full bg-brand-soft px-2 py-0.5 text-[11px] font-semibold text-brand">Now</span>}
                    {reached.get(s.status) && <span className="num ml-auto text-xs text-muted">{formatWhen(reached.get(s.status))}</span>}
                  </li>
                );
              })}
            </ol>
          )}
          {order.status !== "cancelled" && (
            <p className="note-ok mt-4 rounded-xl px-3 py-2 text-sm">
              {inKitchen && queue?.orderWaitMinutes !== undefined
                ? `${order.status === "accepted" ? "Kitchen accepted" : "Being prepared"} · ready in about ${Math.max(1, queue.orderWaitMinutes)} min · ${
                    queue.ordersAhead ?? 0
                  } ${queue.ordersAhead === 1 ? "order" : "orders"} ahead of yours`
                : eta(order)}
            </p>
          )}
          {order.status !== "cancelled" && order.status !== "delivered" && (order.pickupToken || order.handoverCode) && (
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {order.pickupToken && (
                <div className="rounded-xl border border-border bg-surface-2 p-4">
                  <p className="text-xs font-semibold uppercase tracking-[0.08em] text-muted">Pickup token</p>
                  <p className="num mt-1 font-display text-3xl font-extrabold text-navy dark:text-text">#{order.pickupToken}</p>
                </div>
              )}
              {order.fulfillment === "delivery" && order.handoverCode && (
                <div className="rounded-xl bg-navy p-4 text-on-navy">
                  <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.08em] text-white/70">
                    <KeyRound aria-hidden className="h-3.5 w-3.5 text-[#8fe3a8]" /> Handover code
                  </p>
                  <p className="num mt-1 font-display text-3xl font-extrabold tracking-[0.3em] text-white">{order.handoverCode}</p>
                  <p className="mt-1 text-xs text-white/65">Tell it to your rider at drop-off, not before.</p>
                </div>
              )}
            </div>
          )}
          {order.courierName && order.fulfillment === "delivery" && (
            <p className="mt-3 flex items-center gap-2 text-sm">
              <Bike aria-hidden className="h-4 w-4 text-brand" /> Rider · <span className="font-semibold">{order.courierName}</span>
            </p>
          )}
          <div className="mt-4 flex flex-wrap gap-2">
            {canCancel(order, "customer") && (
              <Button variant="outline" size="sm" className="!border-danger/40 !text-danger hover:!bg-danger-soft" onClick={() => setCancelling(true)}>
                Cancel order
              </Button>
            )}
            {order.status === "delivered" && !order.reviewed && (
              <Link href={`/customer/profile?order=${order.id}`} className={buttonClass({ size: "sm" })}>Rate this meal</Link>
            )}
            {(order.payment !== "card" || order.paymentStatus !== "pending") && (order.status !== "cancelled" || (order.paymentStatus && order.paymentStatus !== "pending")) && (
              <Link href={`/customer/receipt?id=${order.id}`} className={buttonClass({ variant: "outline", size: "sm" })}>
                <FileText aria-hidden className="h-4 w-4" />
                {order.paymentStatus === "pending" ? "Order receipt" : "Receipt"} · RC-{order.id.slice(3)}
              </Link>
            )}
            <Link href="/customer/orders" className={buttonClass({ variant: "outline", size: "sm" })}>All orders</Link>
          </div>
          {preparationStarted(order) && (
            <p className="mt-2 text-xs text-muted">
              {PREP_STARTED_MESSAGE} Contact {order.vendorName ?? "the cafeteria"} or J Eats support if something is wrong.
            </p>
          )}
          {cancelled && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{cancelled}</p>}
          {cancelling && (
            <CancelOrderDialog
              order={order}
              role="customer"
              onClose={() => setCancelling(false)}
              onCancelled={(o) => {
                setCancelled(`${o.id} cancelled.${o.settlement?.customerRefund ? ` ${formatRs(o.settlement.customerRefund)} refund ${o.paymentStatus === "refund_pending" ? "on its way" : "completed"}.` : ""}`);
                void reload();
              }}
            />
          )}
        </Panel>
        {order.fulfillment === "delivery" && liveMapAvailable() ? (
          <Panel title="Live delivery" description={order.destination} icon={Radio}>
            <CustomerLiveTracking order={order} />
          </Panel>
        ) : (
          <Panel
            title={order.fulfillment === "delivery" ? "Campus drop-off" : "Campus pickup"}
            description={order.fulfillment === "delivery" ? order.destination : `${order.vendorName} counter`}
            icon={MapPin}
          >
            <CampusOrderMap order={order} />
          </Panel>
        )}
      </div>
    </div>
  );
}
