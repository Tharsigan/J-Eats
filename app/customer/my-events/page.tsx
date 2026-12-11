"use client";

import { EventImage } from "@/components/events/EventImage";
import { EventStatusBadge } from "@/components/events/EventStatusBadge";
import { Modal } from "@/components/events/Modal";
import { RegisterEventMenu } from "@/components/events/RegisterEventMenu";
import { Button } from "@/components/ui/Button";
import { cancelMyEvent, listMyEvents, type EventStatus, type MyEvent } from "@/lib/api/events";
import { clock12, countdown, longDate } from "@/lib/events/rules";
import { useApi } from "@/lib/hooks/useApi";
import { useNotifyStore } from "@/lib/stores/notifications";
import { cn } from "@/lib/utils";
import { ArrowLeft, CalendarDays, Clock, Loader2, MapPin, Users } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

const FILTERS: (EventStatus | "all")[] = ["all", "pending", "approved", "rejected", "cancelled", "completed"];

/** The signed-in student's own stall and movie registrations, every status. */
export default function MyEventsPage() {
  const { data, loading, error, reload } = useApi(listMyEvents);
  const [filter, setFilter] = useState<EventStatus | "all">("all");
  const [cancelling, setCancelling] = useState<MyEvent | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNowMs(Date.now()), 60_000);
    return () => window.clearInterval(t);
  }, []);
  const items = (data ?? []).filter((e) => filter === "all" || e.status === filter);
  const count = (s: EventStatus | "all") => (data ?? []).filter((e) => s === "all" || e.status === s).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <Link href="/customer/stalls" className="inline-flex items-center gap-1 text-xs font-semibold text-muted hover:text-text">
            <ArrowLeft className="h-3.5 w-3.5" /> Campus Events
          </Link>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">My registrations</h1>
          <p className="mt-1 text-sm text-muted">Every stall and movie you have registered, and where each one stands.</p>
        </div>
        <div className="events-hero rounded-full p-1"><RegisterEventMenu /></div>
      </div>

      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Filter by status">
        {FILTERS.map((f) => (
          <button key={f} type="button" role="tab" aria-selected={filter === f} onClick={() => setFilter(f)}
            className={cn("rounded-full border px-3.5 py-1.5 text-xs font-semibold capitalize transition",
              filter === f ? "border-navy bg-navy text-on-navy dark:border-blue dark:bg-blue-soft dark:text-blue" : "border-border text-muted hover:text-text")}>
            {f} <span className="opacity-70">· {count(f)}</span>
          </button>
        ))}
      </div>

      {error && (
        <p className="note-danger rounded-xl px-3 py-2 text-sm">
          {error} <button type="button" className="font-semibold underline" onClick={() => void reload()}>Try again</button>
        </p>
      )}
      {loading && !data ? (
        <p className="flex items-center gap-2 text-sm text-muted"><Loader2 className="h-4 w-4 animate-spin" /> Loading your registrations…</p>
      ) : items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-border px-6 py-10 text-center text-sm text-muted">
          {filter === "all" ? "You haven't registered any events yet. Use “Register Event” to add a stall or a movie." : `No ${filter} registrations.`}
        </div>
      ) : (
        <ul className="grid gap-4 lg:grid-cols-2">
          {items.map((e) => (
            <li key={e.id} className={cn("flex gap-4 rounded-2xl p-3", e.type === "movie" ? "event-card-movie" : "event-card-stall")}>
              <EventImage event={e} restricted={e.status !== "approved" && e.status !== "completed"} className="w-28 shrink-0 sm:w-32" rounded="rounded-xl" />
              <div className="min-w-0 flex-1 py-1">
                <div className="flex flex-wrap items-center gap-2">
                  <EventStatusBadge status={e.status} />
                  <span className="text-[11px] font-semibold uppercase tracking-wide opacity-70">{e.type === "movie" ? "Movie" : "Stall"} · {e.reference}</span>
                </div>
                <h2 className="mt-1.5 line-clamp-2 font-bold">{e.title}</h2>
                <div className="mt-1.5 space-y-0.5 text-[13px] opacity-80">
                  <p className="flex items-center gap-1.5"><CalendarDays className="h-3.5 w-3.5" /> {longDate(e.date)}</p>
                  <p className="flex items-center gap-1.5"><Clock className="h-3.5 w-3.5" /> {clock12(e.startTime)} – {clock12(e.endTime)}
                    {e.status === "approved" && <span className="ml-1 opacity-80">· {countdown(e.startsAt, e.endsAt, nowMs)}</span>}</p>
                  <p className="flex items-center gap-1.5"><MapPin className="h-3.5 w-3.5" /> <span className="truncate">{e.location}</span></p>
                  <p className="flex items-center gap-1.5"><Users className="h-3.5 w-3.5" /> {e.organizer}</p>
                </div>
                {e.status === "rejected" && e.rejectionReason && (
                  <p className="note-danger mt-2 rounded-lg px-2.5 py-1.5 text-xs"><strong>Reason:</strong> {e.rejectionReason}</p>
                )}
                {e.cancelRequested && (
                  <p className="note-warn mt-2 rounded-lg px-2.5 py-1.5 text-xs">Cancellation requested. An administrator will confirm it.</p>
                )}
                {(e.status === "pending" || (e.status === "approved" && !e.cancelRequested)) && (
                  <button type="button" onClick={() => setCancelling(e)}
                    className="mt-2 rounded-lg border border-danger/40 px-3 py-1 text-xs font-semibold text-danger transition hover:bg-danger-soft">
                    {e.status === "pending" ? "Cancel registration" : "Request cancellation"}
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {cancelling && <CancelDialog event={cancelling} onClose={() => setCancelling(null)} />}
    </div>
  );
}

function CancelDialog({ event, onClose }: { event: MyEvent; onClose: () => void }) {
  const approved = event.status === "approved";
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useNotifyStore((s) => s.push);

  async function confirm() {
    if (approved && reason.trim().length < 5) {
      setError("Tell the administrators why you need to cancel (at least 5 characters).");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await cancelMyEvent(event.id, reason.trim());
      toast(approved ? "Cancellation requested" : "Registration cancelled", event.title);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not cancel. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal onClose={onClose} labelledBy="cancel-title">
      <div className="space-y-4 p-6">
        <h2 id="cancel-title" className="pr-10 text-lg font-bold">{approved ? "Request cancellation" : "Cancel this registration?"}</h2>
        <p className="text-sm text-muted">
          {approved
            ? `${event.title} is already approved and listed. An administrator will review your request before it is taken down.`
            : `${event.title} (${event.reference}) will be withdrawn. You can register it again later.`}
        </p>
        <label className="block text-sm font-semibold">
          Reason {approved ? "*" : <span className="font-normal text-muted">(optional)</span>}
          <textarea className="field mt-1 min-h-20" value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
        </label>
        {error && <p role="alert" className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>Keep it</Button>
          <Button variant="danger" disabled={busy} onClick={() => void confirm()}>
            {busy ? "Working…" : approved ? "Send request" : "Cancel registration"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
