"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { isLive } from "@/lib/api/client";
import { jobDistanceText } from "@/lib/api/tracking";
import type { JobView } from "@/lib/api/courier";
import { formatRs, timeAgo } from "@/lib/utils";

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
  return (
    <article className="overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow)]">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4">
        <div className="min-w-0">
          <h2 className="text-base font-bold">
            {job.orderId ?? job.id} · {ready ? "Ready for Pickup" : "Being prepared"}
          </h2>
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            <Badge tone={ready ? "soft" : "info"} dot>
              Eligible · {timeAgo(job.createdAt)}
            </Badge>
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
      <div className="px-5 py-4">
        <ol className="relative space-y-3 pl-5 before:absolute before:bottom-2 before:left-[5px] before:top-2 before:w-px before:bg-border-strong">
          <li className="relative font-semibold">
            <span aria-hidden className="absolute -left-5 top-1.5 h-[11px] w-[11px] rounded-full border-2 border-brand bg-surface" />
            <span className="sr-only">From </span>
            {job.from}
          </li>
          <li className="relative font-semibold">
            <span aria-hidden className="absolute -left-5 top-1.5 h-[11px] w-[11px] rounded-full bg-blue" />
            <span className="sr-only">To </span>
            {job.to}
          </li>
        </ol>
        <p className="mt-3 text-sm text-muted">
          {jobDistanceText(job.distanceM, isLive("courier"))} ·{" "}
          {job.items} item(s){job.customerName ? ` · for ${job.customerName}` : ""}
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button onClick={onAccept} disabled={busy || blocked} title={blocked ? "Finish your active delivery first" : ""}>
            {busy ? "Accepting…" : "Accept job"}
          </Button>
          <Button variant="outline" onClick={onDecline} disabled={busy}>
            Decline
          </Button>
        </div>
        {blocked && <p className="mt-2 text-xs text-muted">Finish your active delivery before accepting another job.</p>}
      </div>
    </article>
  );
}
