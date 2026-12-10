"use client";

import {
  ADVANCE_MESSAGE,
  addDays,
  campusParts,
  clock12,
  dayState,
  earliestStart,
  endSlots,
  longDate,
  timeSlots,
} from "@/lib/events/rules";
import { cn } from "@/lib/utils";
import { CalendarClock, ChevronLeft, ChevronRight, CircleAlert } from "lucide-react";
import { useMemo, useState } from "react";

export type Schedule = { date: string; startTime: string; endTime: string };

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const pad = (n: number) => String(n).padStart(2, "0");

/**
 * Event date and times with the 24-hour rule built in.
 * Days that cannot meet the rule, and start times before the earliest allowed moment, are shown in
 * red and refused with a message. The time options change with the chosen day.
 */
export function ScheduleField({
  value,
  onChange,
  nowMs,
  errors,
}: {
  value: Schedule;
  onChange: (s: Schedule) => void;
  nowMs: number;
  errors: Partial<Record<keyof Schedule, string>>;
}) {
  const earliest = earliestStart(nowMs);
  const today = campusParts(nowMs).date;
  const [month, setMonth] = useState((value.date || earliest.date).slice(0, 7));
  const [notice, setNotice] = useState("");
  const [allHours, setAllHours] = useState(false);

  const cells = useMemo(() => {
    const [y, m] = month.split("-").map(Number);
    const first = new Date(Date.UTC(y, m - 1, 1));
    const lead = (first.getUTCDay() + 6) % 7; // Monday first
    const days = new Date(Date.UTC(y, m, 0)).getUTCDate();
    const out: (string | null)[] = Array(lead).fill(null);
    for (let d = 1; d <= days; d++) out.push(`${month}-${pad(d)}`);
    while (out.length % 7) out.push(null);
    return out;
  }, [month]);

  const slots = value.date ? timeSlots(value.date, nowMs) : [];
  const visible = allHours ? slots : slots.filter((s) => s.time >= "06:00");
  const ends = value.startTime ? endSlots(value.startTime) : [];

  function shiftMonth(by: number) {
    const [y, m] = month.split("-").map(Number);
    const d = new Date(Date.UTC(y, m - 1 + by, 1));
    setMonth(`${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}`);
  }

  function pickDay(date: string) {
    if (dayState(date, nowMs) === "blocked") {
      setNotice(date < earliest.date ? ADVANCE_MESSAGE : "That date is too far ahead. Events can be registered up to 180 days in advance.");
      return;
    }
    setNotice("");
    const keep = value.startTime && timeSlots(date, nowMs).some((s) => s.time === value.startTime && s.allowed);
    if (value.startTime && !keep) setNotice(`${clock12(value.startTime)} is not available on that day. ${ADVANCE_MESSAGE}`);
    onChange({ date, startTime: keep ? value.startTime : "", endTime: keep ? value.endTime : "" });
  }

  function pickStart(time: string, allowed: boolean) {
    if (!allowed) {
      setNotice(ADVANCE_MESSAGE);
      return;
    }
    setNotice("");
    const endOk = value.endTime && value.endTime > time;
    onChange({ ...value, startTime: time, endTime: endOk ? value.endTime : "" });
  }

  const monthLabel = new Date(`${month}-15T12:00:00Z`).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
  const canGoBack = month > today.slice(0, 7);
  const canGoOn = month < addDays(today, 180).slice(0, 7);
  const message = notice || errors.date || errors.startTime;

  return (
    <fieldset className="space-y-4">
      <legend className="text-sm font-semibold">Event date and time *</legend>
      <p className="flex items-start gap-2 rounded-xl bg-blue-50 px-3 py-2 text-xs text-blue-900 dark:bg-blue-500/10 dark:text-blue-100">
        <CalendarClock className="mt-0.5 h-4 w-4 shrink-0" />
        <span>
          Register at least 24 hours before the start. The earliest you can choose right now is{" "}
          <strong>
            {longDate(earliest.date)}, {clock12(earliest.time)}
          </strong>{" "}
          (Sri Lanka time).
        </span>
      </p>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,19rem)_1fr]">
        <div className="rounded-2xl border border-border p-3">
          <div className="mb-2 flex items-center justify-between">
            <button type="button" onClick={() => shiftMonth(-1)} disabled={!canGoBack} aria-label="Previous month"
              className="rounded-full p-1.5 hover:bg-surface-2 disabled:opacity-30">
              <ChevronLeft className="h-4 w-4" />
            </button>
            <span className="text-sm font-semibold">{monthLabel}</span>
            <button type="button" onClick={() => shiftMonth(1)} disabled={!canGoOn} aria-label="Next month"
              className="rounded-full p-1.5 hover:bg-surface-2 disabled:opacity-30">
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
          <div className="grid grid-cols-7 gap-1 text-center text-[11px] font-semibold text-muted">
            {WEEKDAYS.map((d) => <span key={d}>{d}</span>)}
          </div>
          <div className="mt-1 grid grid-cols-7 gap-1" role="grid" aria-label="Choose the event date">
            {cells.map((date, i) => {
              if (!date) return <span key={`x${i}`} />;
              const state = dayState(date, nowMs);
              const picked = value.date === date;
              return (
                <button
                  key={date}
                  type="button"
                  onClick={() => pickDay(date)}
                  aria-disabled={state === "blocked"}
                  aria-pressed={picked}
                  aria-label={`${longDate(date)}${state === "blocked" ? ", not available" : state === "partial" ? ", some times available" : ""}`}
                  className={cn(
                    "relative h-9 rounded-lg border text-sm font-medium transition",
                    state === "blocked" && "slot-blocked border-transparent",
                    state !== "blocked" && !picked && "slot-open border-border",
                    picked && "slot-picked",
                    date === today && !picked && "ring-1 ring-blue-400",
                  )}
                >
                  {Number(date.slice(8))}
                  {state === "partial" && !picked && (
                    <span className="absolute bottom-1 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full bg-red-500" />
                  )}
                </button>
              );
            })}
          </div>
          <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted">
            <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-red-200 dark:bg-red-400/40" />Unavailable</span>
            <span><span className="mr-1 inline-block h-1.5 w-1.5 rounded-full bg-red-500" />Some times unavailable</span>
          </p>
        </div>

        <div className="space-y-3">
          {!value.date ? (
            <p className="rounded-2xl border border-dashed border-border p-4 text-sm text-muted">
              Choose a date to see the start times you can pick.
            </p>
          ) : (
            <>
              <div className="flex items-center justify-between">
                <p className="text-sm font-semibold">Start time · {longDate(value.date)}</p>
                <button type="button" className="text-xs font-semibold text-blue-700 hover:underline dark:text-blue-300"
                  onClick={() => setAllHours((v) => !v)}>
                  {allHours ? "Hide early hours" : "Show early hours"}
                </button>
              </div>
              <div className="grid max-h-56 grid-cols-4 gap-1.5 overflow-y-auto pr-1 sm:grid-cols-6" role="listbox" aria-label="Start time">
                {visible.map((s) => (
                  <button
                    key={s.time}
                    type="button"
                    role="option"
                    aria-selected={value.startTime === s.time}
                    aria-disabled={!s.allowed}
                    onClick={() => pickStart(s.time, s.allowed)}
                    className={cn(
                      "h-9 rounded-lg border text-xs font-semibold transition",
                      !s.allowed && "slot-blocked border-transparent",
                      s.allowed && value.startTime !== s.time && "slot-open border-border",
                      value.startTime === s.time && "slot-picked",
                    )}
                  >
                    {clock12(s.time)}
                  </button>
                ))}
              </div>
              <label className="block text-sm font-semibold">
                End time *
                <select
                  className="field mt-1"
                  value={value.endTime}
                  disabled={!value.startTime}
                  aria-invalid={errors.endTime ? true : undefined}
                  onChange={(e) => onChange({ ...value, endTime: e.target.value })}
                >
                  <option value="">{value.startTime ? "Choose the end time" : "Choose a start time first"}</option>
                  {ends.map((t) => (
                    <option key={t} value={t}>{clock12(t)}</option>
                  ))}
                </select>
                {errors.endTime && <span role="alert" className="field-error mt-1 block text-xs">{errors.endTime}</span>}
              </label>
            </>
          )}
        </div>
      </div>

      {message && (
        <p role="alert" className="note-danger flex items-start gap-2 rounded-xl px-3 py-2 text-sm">
          <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" /> {message}
        </p>
      )}
    </fieldset>
  );
}
