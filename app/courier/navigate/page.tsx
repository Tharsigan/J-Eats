"use client";

import { DeliveryPlacesMap } from "@/components/map/DeliveryPlacesMap";
import { PageIntro } from "@/components/layout/PageIntro";
import { RiderLiveSharing } from "@/components/tracking/RiderLiveSharing";
import { trackingAvailable } from "@/lib/api/tracking";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { PROBLEM_REASONS, completeJob, getActiveJob, pickUpJob, reportDeliveryProblem } from "@/lib/api/courier";
import type { CourierJob, DeliveryProblemReason } from "@/lib/types";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatRs } from "@/lib/utils";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

export default function NavigatePage() {
  const router = useRouter();
  const { data: job, loading, reload } = useApi(getActiveJob);
  const { busy, error, run } = useAction();
  const [code, setCode] = useState("");

  if (loading && job === undefined) return <Card className="text-sm text-muted">Loading active delivery…</Card>;

  if (!job) {
    return (
      <div className="space-y-6">
        <PageIntro crumb="Rider / Active Delivery" title="No active delivery." subtitle="Accept a job to see your route here." />
        <Card className="space-y-3">
          <p className="text-sm text-muted">Open jobs appear while a kitchen prepares a delivery order, so you can head over before it&apos;s ready.</p>
          <div className="flex gap-2">
            <Link href="/courier/jobs" className={buttonClass()}>Find delivery jobs</Link>
            <Link href="/courier/earnings" className={buttonClass({ variant: "soft" })}>View earnings</Link>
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
        subtitle={
          trackingAvailable()
            ? "Share your live location so the customer can follow you, and chat with them here."
            : "Your pickup and drop-off on the campus map, and the steps to finish this delivery."
        }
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
          <li className={picked ? "font-semibold" : "text-muted"}>2. Take the food to {job.to}{trackingAvailable() ? " (the live map below shows the route when one is known)" : " (see it on the campus map below)"}.</li>
          <li className={picked ? "font-semibold" : "text-muted"}>3. Ask the customer for their 4-digit handover code, enter it here and hand over.</li>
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
      {picked && <ProblemReport jobId={job.id} problem={job.problem ?? null} onDone={() => void reload()} />}
      {trackingAvailable() && job.orderId ? (
        <Card>
          <h2 className="mb-3 font-bold">Live tracking</h2>
          <RiderLiveSharing jobId={job.id} orderId={job.orderId} picked={picked} onReleased={() => router.push("/courier/jobs")} />
        </Card>
      ) : (
        <Card className="note-warn text-sm">
          <p className="font-semibold">Live GPS sharing and chat aren&apos;t available here.</p>
          <p className="mt-1">
            They need the J Eats server: the browser demo never shows made-up positions. Deliver with the campus map below and the handover code.
          </p>
        </Card>
      )}
      <Card>
        <DeliveryPlacesMap from={job.from} to={job.to} vendorId={order?.vendorId} picked={picked} />
      </Card>
      <Link href="/courier/earnings" className="text-sm font-semibold text-brand">
        View earnings after drop-off →
      </Link>
    </div>
  );
}

/** "I can't complete this delivery": tells J Eats support and the customer. No money moves. */
function ProblemReport({ jobId, problem, onDone }: { jobId: string; problem: NonNullable<CourierJob["problem"]> | null; onDone: () => void }) {
  const { busy, error, run } = useAction();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<DeliveryProblemReason>("no_answer");
  const [note, setNote] = useState("");
  if (problem?.status === "open") {
    return (
      <Card className="note-warn text-sm">
        <p className="font-semibold">Problem reported: {PROBLEM_REASONS[problem.reason]}.</p>
        <p className="mt-1">J Eats support and the customer have been told. Keep the food and wait for support&apos;s answer here.</p>
      </Card>
    );
  }
  return (
    <Card className="text-sm">
      {problem?.status === "resolved" && problem.answer && (
        <p className="note-ok mb-2 rounded-xl px-3 py-2">J Eats support: {problem.answer}</p>
      )}
      {!open ? (
        <Button size="sm" variant="outline" onClick={() => setOpen(true)}>
          Can&apos;t complete this delivery?
        </Button>
      ) : (
        <div className="space-y-2">
          <p className="font-semibold">What went wrong?</p>
          <div className="flex flex-wrap gap-2">
            {(Object.keys(PROBLEM_REASONS) as DeliveryProblemReason[]).map((r) => (
              <Button key={r} type="button" size="sm" variant={reason === r ? "primary" : "outline"} onClick={() => setReason(r)}>
                {{ no_answer: "No answer", address: "Address problem", refused: "Refused", other: "Other" }[r]}
              </Button>
            ))}
          </div>
          <input
            className="field w-full"
            maxLength={200}
            placeholder={reason === "other" ? "Say briefly what went wrong" : "Note for support (optional)"}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            aria-label="Note for support"
          />
          <p className="text-xs text-muted">Nothing is charged by reporting. Support tells you to try again, or cancels the order.</p>
          <div className="flex gap-2">
            <Button
              size="sm"
              disabled={busy === "problem" || (reason === "other" && !note.trim())}
              onClick={() =>
                void run("problem", () => reportDeliveryProblem(jobId, reason, note), "Reported. J Eats support will answer here.").then((r) => {
                  if (r) {
                    setOpen(false);
                    onDone();
                  }
                })
              }
            >
              {busy === "problem" ? "Sending…" : "Report to J Eats support"}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
      {error && <p className="note-danger mt-2 rounded-xl px-3 py-2">{error}</p>}
    </Card>
  );
}
