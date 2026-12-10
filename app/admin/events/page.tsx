"use client";

import { EventImage } from "@/components/events/EventImage";
import { EventStatusBadge } from "@/components/events/EventStatusBadge";
import { ImageLightbox, Modal } from "@/components/events/Modal";
import { Button } from "@/components/ui/Button";
import {
  decideEvent,
  getAdminEvent,
  listAdminEvents,
  listEventHistory,
  type AdminEvent,
  type AdminEventFilters,
  type EventHistoryEntry,
  type EventType,
} from "@/lib/api/events";
import { clock12, longDate } from "@/lib/events/rules";
import { useApi } from "@/lib/hooks/useApi";
import { useNotifyStore } from "@/lib/stores/notifications";
import { cn } from "@/lib/utils";
import { CalendarCheck, Clapperboard, History, Loader2, MapPin, Search, Store, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";

type StatusTab = NonNullable<AdminEventFilters["status"]>;
const TABS: { value: StatusTab; label: string }[] = [
  { value: "pending", label: "Pending" },
  { value: "cancel_requested", label: "Cancellation requests" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "cancelled", label: "Cancelled" },
  { value: "completed", label: "Completed" },
  { value: "all", label: "All" },
];

const ACTION_LABEL: Record<EventHistoryEntry["action"], string> = {
  submitted: "submitted",
  approved: "approved",
  rejected: "rejected",
  cancelled: "cancelled",
  cancel_requested: "asked to cancel",
  cancel_declined: "declined the cancellation of",
  completed: "marked completed",
};

/** Events Approval: review student stall and movie registrations. */
export default function AdminEventsPage() {
  const [status, setStatus] = useState<StatusTab>("pending");
  const [type, setType] = useState<EventType | "">("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => setQuery(q), 300);
    return () => window.clearTimeout(t);
  }, [q]);

  const { data, loading, error, reload } = useApi(() => listAdminEvents({ status, type, q: query }), [status, type, query]);
  const { data: history } = useApi(() => listEventHistory(25));

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs text-muted">Admin / Events Approval</p>
        <h1 className="mt-1 text-3xl font-bold tracking-tight">Events Approval</h1>
        <p className="mt-1 text-sm text-muted">
          Student stall and movie registrations. Approved events appear on Campus Events; the student is emailed every decision.
        </p>
      </div>

      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Status">
        {TABS.map((t) => {
          const n = t.value === "all" ? undefined : data?.counts[t.value];
          return (
            <button key={t.value} type="button" role="tab" aria-selected={status === t.value} onClick={() => setStatus(t.value)}
              className={cn("rounded-full border px-3.5 py-1.5 text-xs font-semibold transition",
                status === t.value ? "border-blue-800 bg-blue-800 text-white" : "border-border text-muted hover:text-text")}>
              {t.label}
              {!!n && <span className={cn("ml-1.5 rounded-full px-1.5 py-0.5 text-[10px]",
                status === t.value ? "bg-white/20" : t.value === "pending" || t.value === "cancel_requested" ? "bg-amber-100 text-amber-800" : "bg-surface-2")}>{n}</span>}
            </button>
          );
        })}
      </div>

      <div className="grid gap-3 sm:grid-cols-[1fr_auto]">
        <label className="relative block">
          <span className="sr-only">Search registrations</span>
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
          <input className="field" style={{ paddingLeft: "2.5rem" }} value={q} onChange={(e) => setQ(e.target.value)}
            placeholder="Search by name, reference, location, club, student or student ID" />
        </label>
        <select className="field sm:w-44" value={type} onChange={(e) => setType(e.target.value as EventType | "")} aria-label="Event type">
          <option value="">Stalls and movies</option>
          <option value="stall">Stalls only</option>
          <option value="movie">Movies only</option>
        </select>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1fr_20rem]">
        <div className="space-y-3">
          {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error} <button type="button" className="underline" onClick={() => void reload()}>Retry</button></p>}
          {loading && !data ? (
            <p className="flex items-center gap-2 text-sm text-muted"><Loader2 className="h-4 w-4 animate-spin" /> Loading registrations…</p>
          ) : !data?.items.length ? (
            <div className="rounded-2xl border border-dashed border-border px-6 py-10 text-center text-sm text-muted">
              <CalendarCheck className="mx-auto mb-2 h-7 w-7 text-blue-500" />
              {status === "pending" ? "No registrations are waiting for approval." : "Nothing here."}
            </div>
          ) : (
            data.items.map((e) => <Row key={e.id} event={e} onOpen={() => setOpenId(e.id)} />)
          )}
        </div>
        <aside className="h-fit rounded-[1.4rem] border border-border bg-surface p-4 shadow-[var(--shadow)]">
          <h2 className="flex items-center gap-2 text-sm font-bold"><History className="h-4 w-4" /> Approval history</h2>
          <ol className="mt-3 space-y-3">
            {(history ?? []).map((h) => (
              <li key={h.id} className="text-xs">
                <p><strong>{h.actor}</strong> {ACTION_LABEL[h.action]} <button type="button" className="font-semibold text-blue-700 hover:underline dark:text-blue-300" onClick={() => setOpenId(h.eventId)}>{h.title}</button></p>
                <p className="text-muted">{h.reference} · {new Date(h.at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Colombo" })}</p>
                {h.note && <p className="mt-0.5 line-clamp-2 text-muted">“{h.note}”</p>}
              </li>
            ))}
            {!history?.length && <li className="text-xs text-muted">No decisions yet.</li>}
          </ol>
        </aside>
      </div>

      {openId && <Detail id={openId} onClose={() => setOpenId(null)} />}
    </div>
  );
}

function Row({ event: e, onOpen }: { event: AdminEvent; onOpen: () => void }) {
  const Icon = e.type === "movie" ? Clapperboard : Store;
  return (
    <button type="button" onClick={onOpen}
      className="flex w-full gap-4 rounded-[1.4rem] border border-border bg-surface p-3 text-left shadow-[var(--shadow)] transition hover:border-blue-400">
      <EventImage event={e} restricted className="w-20 shrink-0 sm:w-24" rounded="rounded-xl" />
      <div className="min-w-0 flex-1 py-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <EventStatusBadge status={e.status} />
          <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-muted">
            <Icon className="h-3.5 w-3.5" /> {e.type === "movie" ? "Movie" : "Stall"} · {e.reference}
          </span>
          {e.cancelRequested && <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-bold text-amber-800">Cancellation requested</span>}
          {!!e.conflicts?.length && (
            <span className="inline-flex items-center gap-1 rounded-full bg-orange-100 px-2 py-0.5 text-[11px] font-bold text-orange-800">
              <TriangleAlert className="h-3 w-3" /> Location conflict
            </span>
          )}
        </div>
        <p className="mt-1 truncate font-bold">{e.title}</p>
        <p className="text-xs text-muted">
          {e.student.name} · {e.student.studentId} · {e.faculty}{e.clubName ? ` · ${e.clubName}` : ""}
        </p>
        <p className="mt-1 text-xs">
          {longDate(e.date)}, {clock12(e.startTime)} – {clock12(e.endTime)} · <MapPin className="inline h-3 w-3" /> {e.location}
        </p>
      </div>
    </button>
  );
}

function Detail({ id, onClose }: { id: string; onClose: () => void }) {
  const toast = useNotifyStore((s) => s.push);
  const [event, setEvent] = useState<AdminEvent | null>(null);
  const [loadError, setLoadError] = useState("");
  const [mode, setMode] = useState<"" | "reject" | "cancel" | "keep">("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [zoom, setZoom] = useState<string | null>(null);

  useEffect(() => {
    getAdminEvent(id).then(setEvent).catch((e) => setLoadError(e instanceof Error ? e.message : "Could not load."));
  }, [id]);

  async function act(action: "approve" | "reject" | "cancel" | "keep") {
    if ((action === "reject" || (action === "cancel" && !event?.cancelReason)) && reason.trim().length < 5) {
      setError(action === "reject" ? "Give the student a reason for the rejection (at least 5 characters)." : "Give a reason for cancelling this event.");
      return;
    }
    setBusy(action);
    setError("");
    try {
      const updated = await decideEvent(id, action, reason.trim());
      setEvent(updated);
      setMode("");
      setReason("");
      const words = { approve: "Approved", reject: "Rejected", cancel: "Cancelled", keep: "Cancellation declined" }[action];
      toast(`${words} · ${updated.reference}`, action === "keep" ? "The event stays on the schedule." : "The student has been emailed.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy("");
    }
  }

  const e = event;
  return (
    <Modal onClose={onClose} wide labelledBy="event-detail-title">
      {!e ? (
        <div className="p-8 text-sm text-muted">{loadError || <span className="flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" /> Loading…</span>}</div>
      ) : (
        <div className="grid gap-6 p-5 sm:p-7 md:grid-cols-[15rem_1fr]">
          <div className="space-y-2">
            <EventImage event={e} restricted onOpen={setZoom} />
            <p className="text-center text-[11px] text-muted">{e.hasImage ? "Click the image to enlarge" : "No image uploaded"}</p>
          </div>
          <div className="min-w-0 space-y-5">
            <div className="pr-10">
              <div className="flex flex-wrap items-center gap-2">
                <EventStatusBadge status={e.status} />
                <span className="text-xs font-semibold uppercase tracking-wide text-muted">{e.type === "movie" ? "Movie" : "Stall"} · {e.reference}</span>
              </div>
              <h2 id="event-detail-title" className="mt-1.5 text-2xl font-bold">{e.title}</h2>
            </div>

            <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
              <Fact label="Student name" value={e.student.name} />
              <Fact label="Student ID" value={e.student.studentId} />
              <Fact label="Registered email" value={e.student.email} />
              <Fact label="Faculty" value={e.faculty} />
              <Fact label="Organisation" value={e.organizerType === "club" ? `Club / Society: ${e.clubName}` : "Individual / Personal"} />
              <Fact label="Date" value={longDate(e.date)} />
              <Fact label="Time" value={`${clock12(e.startTime)} – ${clock12(e.endTime)}`} />
              <Fact label="Location" value={e.location} />
              <Fact label={e.type === "stall" ? "Fundraising purpose" : "Event purpose"} value={e.purpose} wide />
              {e.description && <Fact label="Description" value={e.description} wide />}
              {e.rejectionReason && <Fact label="Rejection reason" value={e.rejectionReason} wide />}
              {e.cancelReason && <Fact label={e.status === "cancelled" ? "Cancellation reason" : "Student's cancellation request"} value={e.cancelReason} wide />}
              {e.reviewedBy && <Fact label="Reviewed by" value={`${e.reviewedBy}${e.reviewedAt ? ` · ${new Date(e.reviewedAt).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Colombo" })}` : ""}`} wide />}
            </dl>

            {!!e.conflicts?.length && (
              <div className="note-warn rounded-xl px-4 py-3 text-sm">
                <p className="flex items-center gap-2 font-semibold"><TriangleAlert className="h-4 w-4" /> Same place, overlapping time</p>
                <ul className="mt-1 list-disc pl-5 text-xs">
                  {e.conflicts.map((c) => <li key={c.id}>{c.title} ({c.reference}, {c.status}) {clock12(c.startTime)} – {clock12(c.endTime)}</li>)}
                </ul>
              </div>
            )}

            {(e.status === "pending" || e.status === "approved") && (
              <div className="space-y-3 rounded-2xl border border-border bg-surface-2/50 p-4">
                {mode && (
                  <label className="block text-sm font-semibold">
                    {mode === "reject" ? "Rejection reason (sent to the student) *" : mode === "cancel" ? "Cancellation reason (sent to the student)" : "Note to the student (optional)"}
                    <textarea className="field mt-1 min-h-20" value={reason} maxLength={500} onChange={(ev) => setReason(ev.target.value)}
                      placeholder={mode === "cancel" && e.cancelReason ? `Leave empty to use the student's reason: “${e.cancelReason}”` : ""} autoFocus />
                  </label>
                )}
                {error && <p role="alert" className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
                <div className="flex flex-wrap gap-2">
                  {e.status === "pending" && !mode && (
                    <>
                      <Button disabled={!!busy} onClick={() => void act("approve")} className="bg-emerald-600 hover:bg-emerald-700">
                        {busy === "approve" && <Loader2 className="h-4 w-4 animate-spin" />} Approve
                      </Button>
                      <Button variant="outline" onClick={() => { setMode("reject"); setError(""); }}>Reject…</Button>
                    </>
                  )}
                  {e.status === "approved" && !mode && (
                    <>
                      <Button variant="outline" onClick={() => { setMode("cancel"); setError(""); }}>Cancel event…</Button>
                      {e.cancelRequested && <Button variant="ghost" onClick={() => { setMode("keep"); setError(""); }}>Decline cancellation request…</Button>}
                    </>
                  )}
                  {mode && (
                    <>
                      <Button variant={mode === "keep" ? "primary" : "danger"} disabled={!!busy} onClick={() => void act(mode)}>
                        {busy && <Loader2 className="h-4 w-4 animate-spin" />}
                        {mode === "reject" ? "Reject registration" : mode === "cancel" ? "Cancel event" : "Keep the event"}
                      </Button>
                      <Button variant="ghost" onClick={() => { setMode(""); setReason(""); setError(""); }}>Back</Button>
                    </>
                  )}
                </div>
              </div>
            )}

            <div>
              <h3 className="flex items-center gap-2 text-sm font-bold"><History className="h-4 w-4" /> History</h3>
              <ol className="mt-2 space-y-2 border-l border-border pl-4">
                {(e.history ?? []).map((h) => (
                  <li key={h.id} className="text-xs">
                    <p><strong>{h.actor}</strong> {ACTION_LABEL[h.action]} this registration{h.toStatus !== h.fromStatus && h.fromStatus ? ` (${h.fromStatus} → ${h.toStatus})` : ""}</p>
                    <p className="text-muted">{new Date(h.at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Colombo" })}</p>
                    {h.note && <p className="text-muted">“{h.note}”</p>}
                  </li>
                ))}
              </ol>
            </div>
          </div>
        </div>
      )}
      {zoom && e && <ImageLightbox src={zoom} alt={`Image for ${e.title}`} onClose={() => setZoom(null)} />}
    </Modal>
  );
}

function Fact({ label, value, wide }: { label: string; value: string; wide?: boolean }) {
  return (
    <div className={wide ? "sm:col-span-2" : undefined}>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="whitespace-pre-line break-words font-medium">{value || "—"}</dd>
    </div>
  );
}
