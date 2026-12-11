"use client";

import { CampusRoute } from "@/components/orders/CampusRoute";
import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { completeJob, getActiveJob, pickUpJob } from "@/lib/api/courier";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatRs } from "@/lib/utils";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

export default function NavigatePage() {
  const router = useRouter();
  const { data: job, loading } = useApi(getActiveJob);
  const { busy, error, run } = useAction();
  const [code, setCode] = useState("");

  if (loading && job === undefined) return <Card className="text-sm text-muted">Loading active delivery…</Card>;

  if (!job) {
    return (
      <div className="space-y-6">
        <PageIntro crumb="Rider / Active Delivery" title="No active delivery." subtitle="Accept a job to see your route here." />
        <Card className="space-y-3">
          <p className="text-sm text-muted">Open jobs appear as soon as a kitchen marks a delivery order ready.</p>
          <div className="flex gap-2">
            <Link href="/courier/jobs">
              <Button>Find delivery jobs</Button>
            </Link>
            <Link href="/courier/earnings">
              <Button variant="soft">View earnings</Button>
            </Link>
          </div>
        </Card>
      </div>
    );
  }

  const picked = job.status === "picked";
  const order = job.order;

  async function deliver() {
    const done = await run("deliver", () => completeJob(job!.id, code));
    if (done) router.push("/courier/earnings?delivered=1");
  }

  return (
    <div className="space-y-6">
      <PageIntro
        crumb="Rider / Active Delivery"
        title={`${job.orderId ?? job.id} is in your hands.`}
        subtitle="Schematic campus walk — live GPS is not connected in this demo."
      />
      <Card>
        <Badge tone="soft">{picked ? "Out for Delivery" : "Head to the counter"}</Badge>
        <p className="mt-3 font-semibold">
          Active: {job.from} → {job.to}
        </p>
        {order && (
          <p className="mt-1 text-sm text-muted">
            For {order.customerName} · {order.items.map((i) => `${i.qty}× ${i.name}`).join(", ")}
            {` · food ${formatRs(order.total)} ${order.paymentStatus === "paid" ? "already paid: don't collect it" : "not paid yet"}`}
            {order.riderFeeCash && order.deliveryFee ? ` · collect only your ${formatRs(order.deliveryFee)} fee` : ""}
          </p>
        )}
        {order?.notes && <p className="mt-1 text-sm font-semibold">Note: {order.notes}</p>}
        <ol className="mt-4 space-y-2 text-sm">
          <li className={picked ? "text-muted line-through" : "font-semibold"}>1. Collect {job.orderId} from the {job.from} counter.</li>
          <li className={picked ? "font-semibold" : "text-muted"}>2. Walk the inner ring road past the admin block.</li>
          <li className={picked ? "font-semibold" : "text-muted"}>3. Drop at the {job.to} pickup pin, ask for the 4-digit code and hand over.</li>
        </ol>
        <div className="mt-4 flex flex-wrap gap-2">
          {!picked ? (
            <Button
              onClick={() => void run("pick", () => pickUpJob(job.id))}
              disabled={busy === "pick" || order?.status !== "ready"}
              title={order?.status !== "ready" ? "Wait for the kitchen to mark it ready" : ""}
            >
              {busy === "pick" ? "Updating…" : order?.status === "ready" ? "Picked up from counter" : "Waiting for kitchen…"}
            </Button>
          ) : (
            <>
              <label className="flex items-center gap-2 text-sm">
                <span className="font-semibold">Customer&apos;s code</span>
                <input
                  className="field w-24 tracking-widest"
                  inputMode="numeric"
                  maxLength={4}
                  placeholder="0000"
                  value={code}
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 4))}
                />
              </label>
              <Button onClick={() => void deliver()} disabled={busy === "deliver" || code.length !== 4}>
                {busy === "deliver" ? "Confirming…" : `Mark delivered · earn ${formatRs(job.payout)}`}
              </Button>
            </>
          )}
        </div>
        {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
      </Card>
      <Card className="h-72 p-0">
        <CampusRoute from={job.from} to={job.to} progress={picked ? 0.5 : 0} />
      </Card>
      <Link href="/courier/earnings" className="text-sm font-semibold text-brand">
        View earnings after drop-off →
      </Link>
    </div>
  );
}
