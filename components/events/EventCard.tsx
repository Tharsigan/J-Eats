"use client";

import type { CampusEvent } from "@/lib/api/events";
import { clock12, countdown, relativeDay, shortDate } from "@/lib/events/rules";
import { cn } from "@/lib/utils";
import { CalendarDays, Clock, MapPin, Users } from "lucide-react";
import { EventImage } from "./EventImage";

/** A discovery card: 3:4 image, name, date, time, place, organiser and a short description. */
export function EventCard({ event, nowMs }: { event: CampusEvent; nowMs: number }) {
  const movie = event.type === "movie";
  const status = countdown(event.startsAt, event.endsAt, nowMs);
  return (
    <article className={cn("event-card flex flex-col rounded-[1.4rem] p-3", movie ? "event-card-movie" : "event-card-stall")}>
      <div className="relative">
        <EventImage event={event} />
        <span
          className={cn(
            "absolute left-3 top-3 rounded-full px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide shadow",
            movie ? "bg-indigo-500/90 text-white" : "bg-white/90 text-blue-800",
          )}
        >
          {relativeDay(event.daysAway)}
        </span>
        <span
          className={cn(
            "absolute bottom-3 left-3 rounded-full px-2.5 py-1 text-[11px] font-semibold backdrop-blur",
            status === "Happening now" ? "bg-emerald-500/90 text-white" : "bg-black/55 text-white",
          )}
        >
          {status}
        </span>
      </div>
      <div className="flex flex-1 flex-col px-1.5 pb-1 pt-3">
        <h3 className="line-clamp-2 text-base font-bold leading-snug">{event.title}</h3>
        <dl className={cn("mt-2 space-y-1 text-[13px]", movie ? "text-indigo-100/85" : "text-slate-600 dark:text-blue-100/80")}>
          <div className="flex items-center gap-1.5">
            <CalendarDays className="h-3.5 w-3.5 shrink-0" />
            <dt className="sr-only">{movie ? "Screening date" : "Date"}</dt>
            <dd>{shortDate(event.date)}</dd>
          </div>
          <div className="flex items-center gap-1.5">
            <Clock className="h-3.5 w-3.5 shrink-0" />
            <dt className="sr-only">Time</dt>
            <dd>
              {clock12(event.startTime)} – {clock12(event.endTime)}
            </dd>
          </div>
          <div className="flex items-start gap-1.5">
            <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <dt className="sr-only">Location</dt>
            <dd className="line-clamp-1">{event.location}</dd>
          </div>
          {!movie && (
            <div className="flex items-start gap-1.5">
              <Users className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <dt className="sr-only">Organisation</dt>
              <dd className="line-clamp-1">{event.organizer}</dd>
            </div>
          )}
        </dl>
        {event.description && (
          <p className={cn("mt-2 line-clamp-2 text-[13px]", movie ? "text-indigo-100/70" : "text-slate-500 dark:text-blue-100/60")}>
            {event.description}
          </p>
        )}
      </div>
    </article>
  );
}
