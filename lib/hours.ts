/**
 * Cafeteria opening hours (owner's decision, 11 Dec 2026). Mirrors backend/catalog.py:
 * every cafeteria opens at 6:00 AM and closes at 8:00 PM unless its cafeteria admin
 * changes the times, and none may close later than 8:00 PM.
 */
export const DEFAULT_OPENS_AT = "6:00 AM";
export const LATEST_CLOSE = "8:00 PM";
const LATEST_CLOSE_MIN = 20 * 60;

/** "6:30 PM", "6 pm" or "18:30" → minutes after midnight, or null if unreadable. */
export function toMinutes(text: string | undefined | null): number | null {
  const raw = String(text ?? "").trim().toUpperCase().replace(/\./g, "").replace(/\s+/g, " ");
  let m = raw.match(/^(\d{1,2})(?::(\d{2}))? ?(AM|PM)$/);
  if (m) {
    const h = Number(m[1]);
    const min = Number(m[2] ?? 0);
    if (h < 1 || h > 12 || min > 59) return null;
    return ((h % 12) + (m[3] === "PM" ? 12 : 0)) * 60 + min;
  }
  m = raw.match(/^(\d{1,2}):(\d{2})$/);
  if (m && Number(m[1]) < 24 && Number(m[2]) < 60) return Number(m[1]) * 60 + Number(m[2]);
  return null;
}

/** 1110 → "6:30 PM". */
export function hoursText(minutes: number): string {
  const h = Math.floor(minutes / 60);
  return `${h % 12 || 12}:${String(minutes % 60).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
}

/** 1110 → "18:30", the value an <input type="time"> takes. */
export function to24h(minutes: number): string {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

export function opensAtMinutes(opensAt?: string): number {
  return toMinutes(opensAt) ?? toMinutes(DEFAULT_OPENS_AT)!;
}

/** Closing time in minutes, never later than 8:00 PM. */
export function closesAtMinutes(closesAt?: string): number {
  const c = toMinutes(closesAt);
  return c === null || c > LATEST_CLOSE_MIN ? LATEST_CLOSE_MIN : c;
}

/** Why these hours can't be saved, or null if they can. */
export function checkHours(opensAt: string, closesAt: string): string | null {
  const o = toMinutes(opensAt);
  const c = toMinutes(closesAt);
  if (o === null || c === null) return "Enter times like 6:00 AM or 18:30.";
  if (c > LATEST_CLOSE_MIN) return "Cafeterias must close by 8:00 PM. Choose 8:00 PM or earlier.";
  if (o >= c) return "The opening time must be before the closing time.";
  return null;
}

/** True when a slot ("HH:MM") is before opening or at/after closing. */
export function slotOutsideHours(vendor: { opensAt?: string; closesAt?: string }, slot: string): boolean {
  const s = toMinutes(slot) ?? 0;
  return s < opensAtMinutes(vendor.opensAt) || s >= closesAtMinutes(vendor.closesAt);
}
