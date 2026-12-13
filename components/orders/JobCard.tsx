"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { isLive } from "@/lib/api/client";
import { jobDistanceText } from "@/lib/api/tracking";
import type { JobView } from "@/lib/api/courier";
import { formatRs, timeAgo } from "@/lib/utils";
import { useEffect, useState } from "react";

/** Seconds left on a delivery request offered to this rider (automatic assignment), ticking. */
function useSecondsLeft(until?: string) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!until) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [until]);
  return until ? Math.max(0, Math.ceil((Date.parse(until) - now) / 1000)) : undefined;
}

export function JobCard({
  job,
  busy,
  blocked,
  onAccept,
  onDecline,
}: {
  job: JobView;
  busy?: boolean;
  blocked?: boolean;
  onAccept: () => void;
  onDecline: () => void;
}) {
  const ready = job.order?.status === "ready";
  const offerLeft = useSecondsLeft(job.offeredTo ? job.offerExpiresAt : undefined);
  return (
    <article className="flex flex-col overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow)] transition-shadow hover:shadow-[var(--shadow-raised)]">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border bg-[color-mix(in_srgb,var(--surface-2)_45%,transparent)] px-5 py-4">
        <div className="min-w-0">
          <h2 className="text-base font-bold">
            {job.orderId ?? job.id} · {ready ? "Ready for Pickup" : "Being prepared"}
          </h2>
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            <Badge tone={ready ? "soft" : "info"} dot>
              Eligible · {timeAgo(job.createdAt)}
            </Badge>
            {job.batchHint === "same_pickup" && <Badge tone="brand">Same counter as your deliveries</Badge>}
            {job.batchHint === "nearby_pickup" && <Badge tone="soft">Near your pickup</Badge>}
            {offerLeft !== undefined && offerLeft > 0 && (
              <Badge tone="warn" dot>
                Offered to you · {offerLeft}s left
              </Badge>
            )}
          </div>
        </div>
        <div className="text-right">
          <p className="text-xs font-medium text-muted">You earn</p>
          <p className="num font-display text-2xl font-bold text-brand">
            <span className="sr-only">Earn </span>
            {formatRs(job.payout)}
          </p>
        </div>
      </div>
      <div className="flex flex-1 flex-col px-5 py-4">
        <ol className="relative space-y-3 pl-5 before:absolute before:bottom-2 before:left-[5px] before:top-2 before:w-px before:bg-border-strong">
          <li className="relative">
            <span aria-hidden className="absolute -left-5 top-1.5 h-[11px] w-[11px] rounded-full border-2 border-brand bg-surface" />
            <span className="block text-[11px] font-semibold uppercase tracking-[0.08em] text-subtle">Pickup</span>
            <span className="block font-semibold">{job.from}</span>
          </li>
          <li className="relative">
            <span aria-hidden className="absolute -left-5 top-1.5 h-[11px] w-[11px] rounded-full bg-blue" />
            <span className="block text-[11px] font-semibold uppercase tracking-[0.08em] text-subtle">Drop-off</span>
            <span className="block font-semibold">{job.to}</span>
          </li>
        </ol>
        <p className="mt-3 text-sm text-muted">
          {jobDistanceText(job.distanceM, isLive("courier"))} ·{" "}
          {job.items} item(s){job.customerName ? ` · for ${job.customerName}` : ""}
        </p>
        <div className="mt-auto flex flex-wrap gap-2 pt-4">
          <Button className="flex-1" onClick={onAccept} disabled={busy || blocked} title={blocked ? "You're at your delivery limit" : ""}>
            {busy ? "Accepting…" : "Accept job"}
          </Button>
          <Button variant="outline" onClick={onDecline} disabled={busy}>
            Decline
          </Button>
        </div>
        {blocked && <p className="mt-2 text-xs text-muted">You&apos;re at your delivery limit. Finish a delivery before accepting another job.</p>}
      </div>
    </article>
  );
}
