"use client";

import { DeliveryPlacesMap } from "@/components/map/DeliveryPlacesMap";
import { PageIntro } from "@/components/layout/PageIntro";
import { RiderLiveSharing } from "@/components/tracking/RiderLiveSharing";
import { SimulatedRiderMap } from "@/components/tracking/SimulatedRiderMap";
import { simulatedGps, trackingAvailable } from "@/lib/api/tracking";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { EmptyState, Panel } from "@/components/ui/Panel";
import { ArrowRight, Check, KeyRound, Layers, Map as MapIcon, MapPin, Navigation, Radio, Route as RouteIcon, Store, TriangleAlert } from "lucide-react";
import { PROBLEM_REASONS, completeJob, getDeliveries, pickUpJob, reportDeliveryProblem } from "@/lib/api/courier";
import { ActiveDeliveries, RoutePlan, clockTime, deliveryStage } from "@/components/courier/ActiveDeliveries";
import type { CourierJob, DeliveryProblemReason } from "@/lib/types";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatRs } from "@/lib/utils";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

export default function NavigatePage() {
  return (
    <Suspense fallback={<Card className="text-sm text-muted">Loading active delivery…</Card>}>
      <NavigateView />
    </Suspense>
  );
}

function NavigateView() {
  const router = useRouter();
  const params = useSearchParams();
  const { data, loading, error: loadError, reload } = useApi(getDeliveries);
  const wanted = params.get("job");
  const job = data ? (data.deliveries.find((d) => d.id === wanted) ?? data.deliveries[0] ?? null) : undefined;
  const { busy, error, message, run } = useAction();
  const [code, setCode] = useState("");
  const [token, setToken] = useState("");
  const [shownJob, setShownJob] = useState<string | undefined>(undefined);
  if (job && job.id !== shownJob) {
    // Another delivery picked: its own code and counter number start empty.
    setShownJob(job.id);
    setCode("");
    setToken("");
  }

  if (loading && data === undefined) return <Card className="text-sm text-muted">Loading active delivery…</Card>;
  if (loadError && data === undefined) {
    return (
      <Card className="note-danger text-sm">
        {loadError}{" "}
        <button type="button" className="font-semibold underline" onClick={() => void reload()}>Try again</button>
      </Card>
    );
  }

  if (!job) {
    return (
      <div className="space-y-6">
        <PageIntro crumb="Rider / Active Delivery" title="No active delivery." subtitle="Accept a job to see your route here." />
        <div className="panel">
          <EmptyState
            icon={Navigation}
            title="Nothing in your hands right now"
            action={
              <div className="flex flex-wrap justify-center gap-2">
                <Link href="/courier/jobs" className={buttonClass()}>Find delivery jobs</Link>
                <Link href="/courier/earnings" className={buttonClass({ variant: "outline" })}>View earnings</Link>
              </div>
            }
          >
            Open jobs appear while a kitchen prepares a delivery order, so you can head over before it&apos;s ready.
          </EmptyState>
        </div>
      </div>
    );
  }

  const picked = job.status === "picked";
  const order = job.order;

  const many = (data?.deliveries.length ?? 0) > 1;

  async function deliver() {
    const done = await run("deliver", () => completeJob(job!.id, code), `${job!.orderId ?? job!.id} delivered.`);
    if (!done) return;
    // Only this order is finished; the others in the batch carry on.
    if (many) {
      router.replace("/courier/navigate");
      void reload();
    } else router.push("/courier/earnings?delivered=1");
  }

  return (
    <div className="space-y-6">
      <PageIntro
        crumb="Rider / Active Delivery"
        title={many ? `${data!.deliveries.length} deliveries in your hands.` : `${job.orderId ?? job.id} is in your hands.`}
        subtitle={
          trackingAvailable()
            ? "Share your live location so the customer can follow you, and chat with them here."
            : "Your pickup and drop-off on the campus map, and the steps to finish this delivery."
        }
      />
      {many && data && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <Panel title="Recommended route" description="Pickups first, ready food first, urgent drop-offs first" icon={RouteIcon}>
            <RoutePlan data={data} selected={job.id} />
          </Panel>
          <Panel title="Your deliveries" description="Tap one to open it. Each order is collected and handed over on its own." icon={Layers}>
            <ActiveDeliveries data={data} />
          </Panel>
        </div>
      )}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      <section className="panel overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-[color-mix(in_srgb,var(--surface-2)_45%,transparent)] px-5 py-4">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm font-semibold">
            <span className="inline-flex items-center gap-1.5"><Store aria-hidden className="h-4 w-4 text-brand" />{job.from}</span>
            <ArrowRight aria-hidden className="h-3.5 w-3.5 text-subtle" />
            <span className="inline-flex items-center gap-1.5"><MapPin aria-hidden className="h-4 w-4 text-blue" />{job.to}</span>
          </div>
          <Badge tone={picked ? "info" : "soft"} dot>
            {many ? `${job.orderId} · ${deliveryStage(job).label}` : picked ? "Out for Delivery" : "Head to the counter"}
          </Badge>
        </div>
        <div className="p-5">
        {order && (
          <p className="mt-1 text-sm text-muted">
            For {order.customerName} · {order.items.map((i) => `${i.qty}× ${i.name}`).join(", ")}
            {` · food ${formatRs(order.total)} ${order.paymentStatus === "paid" ? "already paid: don't collect it" : "not paid yet"}`}
            {order.riderFeeCash && order.deliveryFee ? ` · collect only your ${formatRs(order.deliveryFee)} fee` : ""}
          </p>
        )}
        {order?.notes && <p className="mt-1 text-sm font-semibold">Note: {order.notes}</p>}
        {(job.pickupEta || job.dropoffEta) && (
          <p className="mt-1 text-xs text-muted">
            {!picked && job.pickupEta ? `At the counter ~${clockTime(job.pickupEta)}` : ""}
            {!picked && job.readyAt ? ` · food ready ~${clockTime(job.readyAt)}` : ""}
            {job.dropoffEta ? `${!picked ? " · " : ""}drop-off ~${clockTime(job.dropoffEta)}` : ""}
            {job.dueAt ? ` · due ${clockTime(job.dueAt)}` : ""}
          </p>
        )}
        <ol className="mt-5 grid gap-3 text-sm md:grid-cols-3">
          {[
            { done: picked, now: !picked, text: <>Collect {job.orderId} from the {job.from} counter.</> },
            { done: false, now: picked, text: <>Take the food to {job.to}{trackingAvailable() ? " (the live map below shows the route when one is known)" : " (see it on the campus map below)"}.</> },
            { done: false, now: picked, text: <>Ask the customer for their 4-digit handover code, enter it here and hand over.</> },
          ].map((st, i) => (
            <li
              key={i}
              className={`flex gap-3 rounded-xl border p-3 ${st.now ? "border-brand/40 bg-brand-soft/60" : "border-border bg-surface"}`}
            >
              <span
                className={`grid h-7 w-7 shrink-0 place-items-center rounded-full text-xs font-bold ${st.done ? "bg-brand text-on-brand" : st.now ? "bg-navy text-on-navy" : "bg-surface-2 text-muted"}`}
              >
                {st.done ? <Check aria-hidden className="h-4 w-4" /> : i + 1}
              </span>
              <span className={st.done ? "text-muted line-through" : st.now ? "font-semibold" : "text-muted"}>{st.text}</span>
            </li>
          ))}
        </ol>
        <div className="mt-4 flex flex-wrap gap-2">
          {!picked ? (
            <>
              {job.pickupCheck && (
                <label className="flex items-center gap-2 text-sm">
                  <span className="inline-flex items-center gap-1.5 font-semibold"><Store aria-hidden className="h-4 w-4 text-brand" />Counter no. on the bag</span>
                  <input
                    className="field w-24 text-center font-display text-lg font-bold"
                    inputMode="numeric"
                    maxLength={5}
                    placeholder="#"
                    aria-describedby="pickup-check-note"
                    value={token}
                    onChange={(e) => setToken(e.target.value.replace(/[^\d#]/g, "").slice(0, 5))}
                  />
                </label>
              )}
              <Button
                onClick={() => void run("pick", () => pickUpJob(job.id, token || undefined), `${job.orderId} collected.`).then((r) => r && reload())}
                disabled={busy === "pick" || order?.status !== "ready" || (job.pickupCheck && !token)}
                title={order?.status !== "ready" ? "Wait for the kitchen to mark it ready" : ""}
              >
                {busy === "pick" ? "Updating…" : order?.status === "ready" ? `Picked up ${many ? job.orderId : "from counter"}` : "Waiting for kitchen…"}
              </Button>
              {job.pickupCheck && (
                <p id="pickup-check-note" className="w-full text-xs text-muted">
                  You&apos;re collecting several orders at this counter. Type the number printed on this order&apos;s bag so each bag goes to the right customer.
                </p>
              )}
            </>
          ) : (
            <>
              <label className="flex items-center gap-2 text-sm">
                <span className="inline-flex items-center gap-1.5 font-semibold"><KeyRound aria-hidden className="h-4 w-4 text-brand" />Customer&apos;s code</span>
                <input
                  className="field w-28 text-center font-display text-lg font-bold tracking-[0.4em]"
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
        </div>
      </section>
      {picked && <ProblemReport jobId={job.id} problem={job.problem ?? null} onDone={() => void reload()} />}
      {trackingAvailable() && job.orderId ? (
        <Panel title="Live tracking" icon={Radio}>
          <RiderLiveSharing jobId={job.id} orderId={job.orderId} picked={picked} vendorId={order?.vendorId} onReleased={() => router.push("/courier/jobs")} />
        </Panel>
      ) : simulatedGps() && job.orderId ? (
        <Panel title="Live tracking (simulated)" icon={Radio}>
          <SimulatedRiderMap jobId={job.id} orderId={job.orderId} vendorId={order?.vendorId} />
        </Panel>
      ) : (
        <Card className="note-warn text-sm">
          <p className="font-semibold">Live GPS sharing and chat aren&apos;t available here.</p>
          <p className="mt-1">
            They need the J Eats server: the browser demo never shows made-up positions. Deliver with the campus map below and the handover code.
          </p>
        </Card>
      )}
      <Panel title="Pickup and drop-off" description="Schematic campus map, not live GPS" icon={MapIcon}>
        <DeliveryPlacesMap from={job.from} to={job.to} vendorId={order?.vendorId} picked={picked} />
      </Panel>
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
        <p className="flex items-center gap-2 font-semibold"><TriangleAlert aria-hidden className="h-4 w-4" />Problem reported: {PROBLEM_REASONS[problem.reason]}.</p>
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
          <TriangleAlert aria-hidden className="h-4 w-4 text-warn" /> Can&apos;t complete this delivery?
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
