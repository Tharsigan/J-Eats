/** Campus time (Asia/Colombo, UTC+05:30 all year) for the ad scheduling fields. */
const OFFSET_MS = 330 * 60_000;

/** An ISO instant as a datetime-local value in campus time, e.g. "2026-12-15T09:00". */
export function toCampusInput(iso: string | number | Date) {
  const ms = new Date(iso).getTime() + OFFSET_MS;
  return new Date(ms).toISOString().slice(0, 16);
}

/** A datetime-local value read as campus time, back to an ISO instant ("" if it is not a time). */
export function fromCampusInput(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return "";
  const ms = Date.parse(`${value}:00+05:30`);
  return Number.isFinite(ms) ? new Date(ms).toISOString() : "";
}

/** "Mon 15 Dec, 9:00 am" in campus time. */
export function campusDateTime(iso: string | null | undefined) {
  if (!iso) return "";
  return new Date(iso).toLocaleString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
    timeZone: "Asia/Colombo",
  });
}

/** The first whole quarter hour at least `hours` from now, as a datetime-local value. */
export function earliestCampusInput(earliestIso: string) {
  const ms = new Date(earliestIso).getTime();
  const q = 15 * 60_000;
  return toCampusInput(Math.ceil(ms / q) * q);
}
