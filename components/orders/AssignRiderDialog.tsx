"use client";

import { Button } from "@/components/ui/Button";
import { assignJob, listDispatchCandidates, type DispatchCandidate } from "@/lib/api/admin";
import type { Order } from "@/lib/types";
import { Bike } from "lucide-react";
import { useEffect, useId, useState } from "react";

const WHY_NOT: Record<string, string> = {
  busy: "at full delivery capacity",
  carrying_order: "carrying an order",
  declined: "passed on this job",
  no_phone: "no mobile number",
  has_offer: "has another request",
  no_location: "no location shared",
  stale_location: "location out of date",
  off_campus: "outside campus",
  no_pickup_point: "canteen not on the map",
  already_offered: "was offered it already",
  offered_now: "is being offered it now",
  too_far: "too far away",
  batch_mismatch: "delivering elsewhere (doesn't fit their batch)",
};

/**
 * Admin fallback for automatic rider assignment: pick a rider for an order nobody has taken.
 * Same look as the cancel dialog. Riders are listed nearest first (from their shared location).
 */
export function AssignRiderDialog({ order, onClose, onAssigned }: { order: Order; onClose: () => void; onAssigned?: (name: string) => void }) {
  const titleId = useId();
  const [riders, setRiders] = useState<DispatchCandidate[] | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!order.jobId) return;
    listDispatchCandidates(order.jobId).then(setRiders).catch((e) => setError(e instanceof Error ? e.message : "Could not load riders."));
  }, [order.jobId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  async function pick(r: DispatchCandidate) {
    if (!order.jobId) return;
    setBusy(r.courierId);
    setError("");
    try {
      await assignJob(order.jobId, r.courierId);
      onAssigned?.(r.name);
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The rider could not be assigned.");
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center p-3 sm:items-center" role="dialog" aria-modal="true" aria-labelledby={titleId}>
      <button type="button" aria-label="Close" className="absolute inset-0 bg-[#07101f]/50" onClick={() => !busy && onClose()} />
      <div className="rise-in relative max-h-[90vh] w-full max-w-md overflow-y-auto rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-raised)]">
        <span className="grid h-10 w-10 place-items-center rounded-full bg-brand-soft text-brand">
          <Bike aria-hidden className="h-5 w-5" />
        </span>
        <h2 id={titleId} className="mt-3 font-display text-lg font-bold">
          Assign a rider to {order.id}
        </h2>
        <p className="mt-1 text-sm text-muted">
          {order.vendorName} → {order.destination ?? "drop-off"} · online riders, nearest first
        </p>
        <ul className="mt-4 divide-y divide-border rounded-xl border border-border">
          {riders === null && !error && <li className="px-4 py-3 text-sm text-muted">Loading riders…</li>}
          {riders?.length === 0 && <li className="px-4 py-3 text-sm text-muted">No rider is online right now.</li>}
          {riders?.map((r) => {
            const blocked = ["busy", "carrying_order", "no_phone"].includes(r.reason ?? "");
            return (
              <li key={r.courierId} className="flex items-center gap-3 px-4 py-3 text-sm">
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold">{r.name}</span>
                  <span className="block text-xs text-muted">
                    {r.distanceM != null ? `${r.distanceM} m from the counter` : "Distance unknown"}
                    {r.activeJobs > 0 ? ` · ${r.activeJobs} active` : ""}
                    {r.reason ? ` · ${WHY_NOT[r.reason] ?? r.reason}` : ""}
                  </span>
                </span>
                <Button size="sm" variant="outline" disabled={Boolean(busy) || blocked} onClick={() => void pick(r)}>
                  {busy === r.courierId ? "Assigning…" : "Assign"}
                </Button>
              </li>
            );
          })}
        </ul>
        {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
        <div className="mt-5 flex justify-end">
          <Button variant="outline" onClick={onClose} disabled={Boolean(busy)}>
            Close
          </Button>
        </div>
      </div>
    </div>
  );
}
