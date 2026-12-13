"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { campusDateTime, fromCampusInput, toCampusInput } from "@/components/promotions/time";
import { useAdImage } from "@/components/promotions/useAdImage";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState, PillTabs } from "@/components/ui/Panel";
import { approveAd, listAdminAds, rejectAd, type ExploreAd } from "@/lib/api/promotions";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { Loader2, Megaphone } from "lucide-react";
import { useState } from "react";

type Tab = "pending" | "decided";

/** Explore Ads: approve or reject cafeterias' Explore Foods banners. Separate from every other admin page. */
export default function AdminAdsPage() {
  const [tab, setTab] = useState<Tab>("pending");
  const { data, loading, error, reload, setData } = useApi(listAdminAds);
  const pending = (data ?? []).filter((a) => a.status === "pending");
  const decided = (data ?? []).filter((a) => a.status !== "pending");
  const shown = tab === "pending" ? pending : decided;

  return (
    <div className="space-y-5">
      <PageIntro
        crumb="Admin / Explore Ads"
        title="Explore Ads"
        subtitle="Cafeterias' 24-hour banners for Explore Foods. Nothing shows until you approve it; an approved ad runs 24 hours from its start and then ends by itself."
      />
      <PillTabs label="Status" value={tab} onChange={setTab}
        options={[{ value: "pending", label: "Waiting", count: pending.length }, { value: "decided", label: "Decided", count: decided.length }]} />
      {error && <p role="alert" className="note-danger rounded-xl px-3 py-2 text-sm">{error} <button type="button" className="underline" onClick={() => void reload()}>Retry</button></p>}
      {loading && !data ? (
        <p className="flex items-center gap-2 text-sm text-muted"><Loader2 className="h-4 w-4 animate-spin" /> Loading requests…</p>
      ) : !shown.length ? (
        <EmptyState icon={Megaphone} title={tab === "pending" ? "No ads are waiting for approval." : "No decisions yet."} />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {shown.map((a) => (
            <AdCard key={a.id} ad={a} onChange={(next) => setData((data ?? []).map((x) => (x.id === next.id ? next : x)))} />
          ))}
        </div>
      )}
    </div>
  );
}

function AdCard({ ad, onChange }: { ad: ExploreAd; onChange: (a: ExploreAd) => void }) {
  const src = useAdImage(ad);
  const act = useAction();
  const [openedAt] = useState(() => Date.now());
  const requestedPassed = new Date(ad.requestedStart).getTime() < openedAt;
  const [start, setStart] = useState(() => toCampusInput(requestedPassed ? openedAt + 3_600_000 : ad.requestedStart));
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const startIso = fromCampusInput(start);
  const startChanged = startIso && Math.abs(new Date(startIso).getTime() - new Date(ad.requestedStart).getTime()) >= 60_000;

  return (
    <article className="flex flex-col overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow)]">
      <div className="relative bg-surface-2" style={{ aspectRatio: "16 / 9" }}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {src ? <img src={src} alt={`Ad image: ${ad.title}`} className="h-full w-full object-cover" /> : <Loader2 className="absolute left-1/2 top-1/2 h-5 w-5 -translate-x-1/2 -translate-y-1/2 animate-spin text-muted" />}
      </div>
      <div className="flex flex-1 flex-col gap-2 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={ad.status === "pending" ? "warn" : ad.status === "approved" ? "soft" : "muted"}>
            {ad.status === "approved" ? (ad.displayStatus === "live" ? "Live" : ad.displayStatus === "expired" ? "Finished" : "Approved") : ad.status === "pending" ? "Waiting" : ad.status === "rejected" ? "Rejected" : "Withdrawn"}
          </Badge>
          <span className="text-xs font-semibold text-muted">{ad.vendorName}</span>
        </div>
        <h2 className="font-display font-bold leading-snug">{ad.title}</h2>
        <p className="text-sm text-muted">{ad.description}</p>
        <p className="text-xs text-muted">
          {ad.approvedStart ? `Runs ${campusDateTime(ad.approvedStart)} to ${campusDateTime(ad.approvedEnd)}` : `Asked to start ${campusDateTime(ad.requestedStart)}`}
        </p>
        {ad.rejectReason && <p className="rounded-lg bg-danger-soft px-2 py-1 text-xs text-danger">Reason: {ad.rejectReason}</p>}

        {ad.status === "pending" && (
          <div className="mt-auto space-y-2 border-t border-border pt-3">
            {act.error && <p role="alert" className="note-danger rounded-xl px-3 py-2 text-xs">{act.error}</p>}
            {rejecting ? (
              <>
                <label className="block text-xs font-semibold">
                  Reason for the cafeteria
                  <textarea className="field mt-1 min-h-16 text-sm" maxLength={255} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. The image has too much text." />
                </label>
                <div className="flex gap-2">
                  <Button size="sm" variant="ghost" onClick={() => setRejecting(false)}>Back</Button>
                  <Button size="sm" variant="danger" disabled={reason.trim().length < 3 || !!act.busy} onClick={async () => {
                    const r = await act.run("reject", () => rejectAd(ad.id, reason));
                    if (r) onChange(r);
                  }}>{act.busy ? "Rejecting…" : "Reject"}</Button>
                </div>
              </>
            ) : (
              <>
                <label className="block text-xs font-semibold">
                  Start (campus time)
                  <input type="datetime-local" step={900} className="field mt-1 text-sm" value={start} onChange={(e) => setStart(e.target.value)} />
                </label>
                {requestedPassed && <p className="text-xs text-warn">The requested start has passed. Confirm a new start.</p>}
                {startChanged && !requestedPassed && <p className="text-xs text-muted">This changes the cafeteria&apos;s requested start.</p>}
                <div className="flex gap-2">
                  <Button size="sm" disabled={!startIso || !!act.busy} onClick={async () => {
                    const r = await act.run("approve", () => approveAd(ad.id, startChanged ? startIso : undefined));
                    if (r) onChange(r);
                  }}>{act.busy ? "Approving…" : "Approve for 24 h"}</Button>
                  <Button size="sm" variant="outline" onClick={() => setRejecting(true)}>Reject…</Button>
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </article>
  );
}
