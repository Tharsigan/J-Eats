/**
 * Campus Events scheduling rules, shared by the registration form, the event
 * cards and the browser demo. The Flask API applies the same rules with the
 * server's clock (backend/campus_events.py); this copy only drives the UI.
 *
 * All dates and times are campus time: Asia/Colombo, UTC+05:30 all year
 * (Sri Lanka has no daylight saving), written as "YYYY-MM-DD" and "HH:MM".
 */

export const CAMPUS_TZ = "Asia/Colombo";
const OFFSET_MS = (5 * 60 + 30) * 60_000;
const DAY_MS = 86_400_000;
export const ADVANCE_HOURS = 24;
export const MAX_AHEAD_DAYS = 180;
export const UPCOMING_DAYS = 7;
export const SLOT_MINUTES = 15;

export const ADVANCE_MESSAGE =
  "Advance registration is required. Please schedule your event at least 24 hours in advance to allow sufficient time for administrative approval.";

const pad = (n: number) => String(n).padStart(2, "0");

/** Campus wall-clock parts for a moment (ms since epoch). */
export function campusParts(ms: number) {
  const d = new Date(ms + OFFSET_MS);
  return {
    date: `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`,
    time: `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`,
  };
}

/** The moment (ms) of a campus date and time. */
export function campusMs(date: string, time = "00:00") {
  const [y, m, d] = date.split("-").map(Number);
  const [hh, mm] = time.split(":").map(Number);
  return Date.UTC(y, m - 1, d, hh, mm) - OFFSET_MS;
}

export function isValidDate(date: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return false;
  const [y, m, d] = date.split("-").map(Number);
  const probe = new Date(Date.UTC(y, m - 1, d));
  return probe.getUTCFullYear() === y && probe.getUTCMonth() === m - 1 && probe.getUTCDate() === d;
}

export function isValidTime(time: string) {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(time);
}

export function addDays(date: string, days: number) {
  return campusParts(campusMs(date) + days * DAY_MS).date;
}

/** Whole calendar days from `from` to `to` (both campus dates). */
export function daysBetween(from: string, to: string) {
  return Math.round((campusMs(to) - campusMs(from)) / DAY_MS);
}

/** Minimum allowed start = now + 24 hours, to the minute (seconds dropped), as campus date and time. */
export function earliestStart(nowMs: number) {
  const minute = Math.floor(nowMs / 60_000) * 60_000;
  return campusParts(minute + ADVANCE_HOURS * 3_600_000);
}

export function startAllowed(date: string, time: string, nowMs: number) {
  if (!isValidDate(date) || !isValidTime(time)) return false;
  const e = earliestStart(nowMs);
  return campusMs(date, time) >= campusMs(e.date, e.time);
}

export type DayState = "blocked" | "partial" | "open";

/** How a calendar day looks in the picker: every start blocked, some blocked (the earliest day), or open. */
export function dayState(date: string, nowMs: number): DayState {
  const e = earliestStart(nowMs);
  const today = campusParts(nowMs).date;
  if (date < e.date || date > addDays(today, MAX_AHEAD_DAYS)) return "blocked";
  if (date === e.date && e.time !== "00:00") return "partial";
  return "open";
}

/** Start-time options for a day, every SLOT_MINUTES, each marked allowed or not. */
export function timeSlots(date: string, nowMs: number, step = SLOT_MINUTES) {
  const out: { time: string; allowed: boolean }[] = [];
  for (let m = 0; m < 24 * 60; m += step) {
    const time = `${pad(Math.floor(m / 60))}:${pad(m % 60)}`;
    out.push({ time, allowed: dayState(date, nowMs) !== "blocked" && startAllowed(date, time, nowMs) });
  }
  return out;
}

/** End-time options: later than the start on the same day. */
export function endSlots(start: string, step = SLOT_MINUTES) {
  const out: string[] = [];
  if (!isValidTime(start)) return out;
  const [h, m] = start.split(":").map(Number);
  for (let t = h * 60 + m + step; t < 24 * 60; t += step) out.push(`${pad(Math.floor(t / 60))}:${pad(t % 60)}`);
  if (out[out.length - 1] !== "23:59" && h * 60 + m < 23 * 60 + 59) out.push("23:59");
  return out;
}

export type ScheduleError = { field: "date" | "startTime" | "endTime"; message: string };

/** The same checks the API makes, in the same order. */
export function checkSchedule(s: { date: string; startTime: string; endTime: string }, nowMs: number): ScheduleError | null {
  if (!isValidDate(s.date)) return { field: "date", message: "Choose a valid event date." };
  if (!isValidTime(s.startTime)) return { field: "startTime", message: "Choose a valid start time." };
  if (!isValidTime(s.endTime)) return { field: "endTime", message: "Choose a valid end time." };
  if (s.date < campusParts(nowMs).date) return { field: "date", message: "The event date has already passed." };
  if (!startAllowed(s.date, s.startTime, nowMs)) return { field: "startTime", message: ADVANCE_MESSAGE };
  if (s.date > addDays(campusParts(nowMs).date, MAX_AHEAD_DAYS)) {
    return { field: "date", message: `Events can be registered up to ${MAX_AHEAD_DAYS} days ahead.` };
  }
  if (s.endTime <= s.startTime) return { field: "endTime", message: "The end time must be after the start time." };
  return null;
}

// ------------------------------------------------------------ display
export function relativeDay(daysAway: number) {
  if (daysAway <= 0) return "Today";
  if (daysAway === 1) return "Tomorrow";
  return `In ${daysAway} days`;
}

/** "Starts in 2d 4h", "Starts in 35 min", "Happening now" or "Ended". */
export function countdown(startsAt: string, endsAt: string, nowMs: number) {
  const s = new Date(startsAt).getTime();
  const e = new Date(endsAt).getTime();
  if (nowMs >= e) return "Ended";
  if (nowMs >= s) return "Happening now";
  const mins = Math.ceil((s - nowMs) / 60_000);
  if (mins < 60) return `Starts in ${mins} min`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `Starts in ${hours}h ${mins % 60}m`;
  return `Starts in ${Math.floor(hours / 24)}d ${hours % 24}h`;
}

/** "14:05" -> "2:05 PM". */
export function clock12(time: string) {
  const [h, m] = time.split(":").map(Number);
  return `${h % 12 || 12}:${pad(m)} ${h < 12 ? "AM" : "PM"}`;
}

/** "2026-12-11" -> "Fri, 11 Dec". */
export function shortDate(date: string) {
  const d = new Date(campusMs(date, "12:00"));
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: CAMPUS_TZ });
}

export function longDate(date: string) {
  const d = new Date(campusMs(date, "12:00"));
  return d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: CAMPUS_TZ });
}

/** Approved events split into Today and the next seven days; ended ones and later ones are left out. */
export function splitTodayUpcoming<T extends { status?: string; date: string; endsAt: string }>(events: T[], nowMs: number) {
  const today = campusParts(nowMs).date;
  const live = events.filter((e) => (e.status ?? "approved") === "approved" && new Date(e.endsAt).getTime() > nowMs);
  return {
    today: live.filter((e) => e.date === today),
    upcoming: live.filter((e) => {
      const d = daysBetween(today, e.date);
      return d >= 1 && d <= UPCOMING_DAYS;
    }),
  };
}

// ------------------------------------------------------------ images
export const IMAGE_RATIO = 3 / 4;
export const IMAGE_SIZE = { width: 1080, height: 1440 };
export const IMAGE_MIN = { width: 300, height: 400 };
export const EVENT_IMAGE_MAX_BYTES = 5 * 1024 * 1024;
export const EVENT_IMAGE_ACCEPT = ".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp";

export function checkEventImageFile(file: { name: string; type: string; size: number }) {
  const ext = file.name.toLowerCase().slice(file.name.lastIndexOf("."));
  const okType = ["image/jpeg", "image/png", "image/webp"].includes(file.type);
  const okExt = [".jpg", ".jpeg", ".png", ".webp"].includes(ext);
  if (!okType || !okExt) return "The image must be a JPG, JPEG, PNG or WebP file.";
  if (file.size > EVENT_IMAGE_MAX_BYTES) return "The image must be 5 MB or smaller.";
  return "";
}

/** True when width:height is 3:4 within 1% (what the API accepts). */
export function isThreeByFour(width: number, height: number) {
  return width > 0 && height > 0 && Math.abs(width / height - IMAGE_RATIO) / IMAGE_RATIO <= 0.01;
}

/**
 * The source rectangle to draw for a 3:4 crop, given the image size, a zoom (1 = the largest 3:4
 * area that fits) and a focus point (0..1 on each axis). Always 3:4, always inside the image, so the
 * result is never stretched.
 */
export function cropRect(imgW: number, imgH: number, zoom: number, focusX: number, focusY: number, ratio = IMAGE_RATIO) {
  let w = imgW;
  let h = w / ratio;
  if (h > imgH) {
    h = imgH;
    w = h * ratio;
  }
  const z = Math.max(1, zoom);
  w /= z;
  h /= z;
  const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
  const x = clamp(focusX * imgW - w / 2, 0, imgW - w);
  const y = clamp(focusY * imgH - h / 2, 0, imgH - h);
  return { x, y, w, h };
}
