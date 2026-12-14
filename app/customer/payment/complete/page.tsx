"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { ReceiptDocument } from "@/components/receipt/ReceiptDocument";
import { ReceiptActions, useOrderReceipt } from "@/components/receipt/ReceiptView";
import { buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { formatLKR, formatReceiptDate } from "@/lib/receipt";
import { CircleCheck, CircleX, Clock3, Loader2, MapPin } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

/**
 * Where PayHere sends the customer back (return_url) and where a wallet checkout lands. The page never
 * decides that a payment succeeded: it asks the API, which only reports it paid once the gateway's
 * signed notification (or the wallet debit) is stored. Until then it waits and asks again.
 */
function PaymentComplete() {
  const id = useSearchParams().get("id");
  const state = useOrderReceipt(id, true);
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const t = window.setTimeout(() => setSlow(true), 90_000);
    return () => window.clearTimeout(t);
  }, []);

  if (state.status === "loading" || (state.status === "unavailable" && state.code === "payment_pending")) {
    return (
      <Card className="mx-auto max-w-xl text-center">
        {slow ? <Clock3 aria-hidden className="mx-auto h-10 w-10 text-warn" /> : <Loader2 aria-hidden className="mx-auto h-10 w-10 animate-spin text-brand" />}
        <h2 className="mt-4 font-display text-xl font-bold">{slow ? "Still waiting for the payment confirmation" : "Confirming your payment…"}</h2>
        <p className="mt-2 text-sm text-muted" role="status">
          {slow
            ? "PayHere hasn't confirmed this payment yet. You don't need to pay again: we'll notify you as soon as it's confirmed, and your receipt will be in My Orders."
            : "We're waiting for the payment gateway to confirm your payment. This usually takes a few seconds."}
        </p>
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          <Link href={id ? `/customer/track?id=${id}` : "/customer/orders"} className={buttonClass({ variant: "outline", size: "sm" })}>
            View order
          </Link>
        </div>
      </Card>
    );
  }

  if (state.status !== "ready") {
    const failed = state.status === "unavailable";
    return (
      <Card className="mx-auto max-w-xl text-center">
        <CircleX aria-hidden className="mx-auto h-10 w-10 text-danger" />
        <h2 className="mt-4 font-display text-xl font-bold">{failed ? "Payment not completed" : "We couldn't load this payment"}</h2>
        <p className="mt-2 text-sm text-muted">
          {failed ? `${state.message} You can place the order again whenever you're ready.` : state.message}
        </p>
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          <Link href="/customer/explore" className={buttonClass({ size: "sm" })}>Order again</Link>
          <Link href="/customer/orders" className={buttonClass({ variant: "outline", size: "sm" })}>My orders</Link>
        </div>
      </Card>
    );
  }

  const r = state.receipt;
  const paid = r.kind === "payment";
  return (
    <div className="space-y-6">
      <section className="panel no-print mx-auto max-w-[794px] p-6 sm:p-8">
        <div className="flex flex-wrap items-start gap-4">
          <span className={`grid h-14 w-14 shrink-0 place-items-center rounded-full ${paid ? "bg-brand-soft text-brand" : "bg-warn-soft text-warn"}`}>
            {paid ? <CircleCheck aria-hidden className="h-8 w-8" /> : <Clock3 aria-hidden className="h-8 w-8" />}
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="font-display text-2xl font-extrabold">{paid ? "Payment successful" : "Order confirmed"}</h2>
            <p className="mt-1 text-sm text-muted">
              {paid
                ? `${formatLKR(r.amountPaid)} paid${r.paidAt ? ` on ${formatReceiptDate(r.paidAt)}` : ""} · ${r.payment.methodLabel}`
                : `${formatLKR(r.total)} still to pay · ${r.payment.statusLabel}`}
            </p>
          </div>
        </div>
        <dl className="mt-6 grid gap-3 rounded-2xl border border-border bg-bg-elevated p-4 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-xs font-semibold uppercase tracking-[0.08em] text-muted">Order</dt>
            <dd className="mt-0.5 font-display text-lg font-bold">{r.orderId}</dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-[0.08em] text-muted">Receipt</dt>
            <dd className="mt-0.5 font-display text-lg font-bold">{r.receiptNumber}</dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-[0.08em] text-muted">Cafeteria</dt>
            <dd className="mt-0.5 font-semibold">{r.cafeteria.name}</dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-[0.08em] text-muted">Payment reference</dt>
            <dd className="mt-0.5 font-semibold">{r.payment.gatewayReference ?? r.payment.reference ?? "-"}</dd>
          </div>
          <div className="sm:col-span-2">
            <dt className="text-xs font-semibold uppercase tracking-[0.08em] text-muted">Your order</dt>
            <dd className="mt-0.5">
              {r.items.map((i) => `${i.qty}× ${i.name}`).join(", ")} · <span className="capitalize">{r.fulfillment}</span>
              {r.slot ? ` · ${r.slot}` : ""}
            </dd>
          </div>
        </dl>
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
          <ReceiptActions receipt={r} />
          <Link href={`/customer/track?id=${r.orderId}`} className={buttonClass({ variant: "navy" })}>
            <MapPin aria-hidden className="h-4 w-4" /> Track order
          </Link>
        </div>
      </section>
      <ReceiptDocument receipt={r} />
    </div>
  );
}

export default function Page() {
  return (
    <div className="space-y-6">
      <PageIntro crumb="Customer / Checkout / Payment" title="Thank you for your order" />
      <Suspense fallback={<Card className="text-sm text-muted">Loading…</Card>}>
        <PaymentComplete />
      </Suspense>
    </div>
  );
}
