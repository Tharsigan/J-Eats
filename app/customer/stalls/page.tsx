"use client";

import { EventCard } from "@/components/events/EventCard";
import { FundraisingCauses } from "@/components/events/FundraisingCauses";
import { RegisterEventMenu } from "@/components/events/RegisterEventMenu";
import { anyLive } from "@/lib/api/client";
import { listEvents, type CampusEvent, type EventType, type OrganizerType } from "@/lib/api/events";
import { useApi } from "@/lib/hooks/useApi";
import { cn } from "@/lib/utils";
import { CalendarDays, Clapperboard, ClipboardList, MapPin, Search, Sparkles, Store } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

const TABS: { value: EventType; label: string; icon: typeof Store }[] = [
  { value: "stall", label: "Stalls", icon: Store },
  { value: "movie", label: "Movies", icon: Clapperboard },
];

/** Campus Events: approved student stalls and movie screenings for today and the next seven days. */
export default function CampusEventsPage() {
  const [tab, setTab] = useState<EventType>("stall");
  const [q, setQ] = useState("");
  const [location, setLocation] = useState("");
  const [organizer, setOrganizer] = useState<OrganizerType | "">("");
  const [filters, setFilters] = useState({ q: "", location: "", organizer: "" as OrganizerType | "" });
  const [nowMs, setNowMs] = useState(() => Date.now());

  // Debounce typing into the search boxes.
  useEffect(() => {
    const t = window.setTimeout(() => setFilters({ q, location, organizer }), 300);
    return () => window.clearTimeout(t);
  }, [q, location, organizer]);

  // Keep countdowns fresh.
  useEffect(() => {
    const t = window.setInterval(() => setNowMs(Date.now()), 60_000);
    return () => window.clearInterval(t);
  }, []);

  const { data, loading, error, reload } = useApi(
    () => listEvents({ type: tab, ...filters, organizer: tab === "stall" ? filters.organizer : "" }),
    [tab, filters],
    anyLive() ? 30_000 : 15_000,
  );

  const noun = tab === "movie" ? "Movies" : "Stalls";
  const filtered = !!(filters.q || filters.location || (tab === "stall" && filters.organizer));

  return (
    <div className="space-y-8">
      <section className="events-hero relative overflow-hidden rounded-[1.8rem] px-6 py-8 shadow-[0_24px_60px_rgba(11,27,58,0.28)] sm:px-10 sm:py-10">
        <div className="pointer-events-none absolute -right-10 -top-16 h-56 w-56 rounded-full bg-sky-400/20 blur-3xl" />
        <div className="relative flex flex-col gap-6 md:flex-row md:items-end md:justify-between">
          <div>
            <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.18em] text-sky-200/90">
              <Sparkles className="h-3.5 w-3.5" /> J Eats · Campus life
            </p>
            <h1 className="mt-2 text-3xl font-extrabold tracking-tight sm:text-4xl">Campus Events</h1>
            <p className="mt-2 max-w-md text-sm text-blue-100/85 sm:text-base">Discover what&apos;s happening around your campus.</p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Link href="/customer/my-events"
              className="inline-flex h-12 items-center gap-2 rounded-full border border-white/25 px-5 text-sm font-semibold text-white transition hover:bg-white/10">
              <ClipboardList className="h-4 w-4" /> My registrations
            </Link>
            <RegisterEventMenu />
          </div>
        </div>

        <div className="relative mt-8 inline-flex rounded-full bg-white/10 p-1 backdrop-blur" role="tablist" aria-label="Event type">
          {TABS.map(({ value, label, icon: Icon }) => (
            <button
              key={value}
              role="tab"
              type="button"
              data-kind={value}
              aria-selected={tab === value}
              onClick={() => setTab(value)}
              className="events-tab inline-flex h-11 items-center gap-2 rounded-full px-6 text-sm font-bold uppercase tracking-wider text-blue-100 transition hover:text-white"
            >
              <Icon className="h-4 w-4" /> {label}
            </button>
          ))}
        </div>
      </section>

      <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto]">
        <label className="relative block">
          <span className="sr-only">Search by event name</span>
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
          <input className="field" style={{ paddingLeft: "2.5rem" }} value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search ${noun.toLowerCase()} by name`} />
        </label>
        <label className="relative block">
          <span className="sr-only">Search by location</span>
          <MapPin className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
          <input className="field" style={{ paddingLeft: "2.5rem" }} value={location} onChange={(e) => setLocation(e.target.value)} placeholder="Search by location" />
        </label>
        {tab === "stall" && (
          <select className="field sm:w-52" value={organizer} onChange={(e) => setOrganizer(e.target.value as OrganizerType | "")}
            aria-label="Filter by organisation">
            <option value="">All organisers</option>
            <option value="club">Clubs and societies</option>
            <option value="individual">Individual students</option>
          </select>
        )}
      </div>

      {error ? (
        <div className="note-danger flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-3 text-sm">
          <span>Couldn&apos;t load campus events: {error}</span>
          <button type="button" className="font-semibold underline" onClick={() => void reload()}>Try again</button>
        </div>
      ) : (
        <>
          <EventSection title={`Today's ${noun}`} events={data?.today} loading={loading && !data} nowMs={nowMs} kind={tab}
            empty={filtered ? `No ${noun.toLowerCase()} today match your search.` : `No ${noun.toLowerCase()} today. Check the upcoming ones below.`} />
          <EventSection title={`Upcoming ${noun}`} subtitle="The next seven days" events={data?.upcoming} loading={loading && !data}
            nowMs={nowMs} kind={tab}
            empty={filtered ? `No upcoming ${noun.toLowerCase()} match your search.` : `Nothing scheduled for the next seven days yet. Why not register one?`} />
        </>
      )}

      {tab === "stall" && <FundraisingCauses />}
    </div>
  );
}

function EventSection({ title, subtitle, events, loading, empty, nowMs, kind }: {
  title: string;
  subtitle?: string;
  events?: CampusEvent[];
  loading: boolean;
  empty: string;
  nowMs: number;
  kind: EventType;
}) {
  return (
    <section aria-labelledby={title} className="space-y-4">
      <div className="flex items-end justify-between gap-3">
        <div>
          <h2 id={title} className="text-xl font-bold tracking-tight">{title}</h2>
          {subtitle && <p className="text-sm text-muted">{subtitle}</p>}
        </div>
        {!!events?.length && <span className="rounded-full bg-surface-2 px-3 py-1 text-xs font-semibold text-muted">{events.length}</span>}
      </div>
      {loading ? (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="animate-pulse rounded-[1.4rem] bg-surface p-3">
              <div className="aspect-[3/4] rounded-2xl bg-surface-2" />
              <div className="mt-3 h-4 w-3/4 rounded bg-surface-2" />
              <div className="mt-2 h-3 w-1/2 rounded bg-surface-2" />
            </div>
          ))}
        </div>
      ) : events?.length ? (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4">
          {events.map((e) => <EventCard key={e.id} event={e} nowMs={nowMs} />)}
        </div>
      ) : (
        <div className={cn("flex items-center gap-3 rounded-2xl border border-dashed border-border px-5 py-6 text-sm text-muted")}>
          <CalendarDays className={cn("h-6 w-6 shrink-0", kind === "movie" ? "text-indigo-500" : "text-blue-500")} />
          {empty}
        </div>
      )}
    </section>
  );
}
