/**
 * Campus Events (student stalls and movie screenings): registration, discovery and admin approval.
 *
 * Live (NEXT_PUBLIC_LIVE_FEATURES includes "events", or USE_MOCKS=false): the Flask routes in
 * backend/routes/events.py, which enforce every rule with the server clock.
 * Demo: the browser mock database, applying the same rules from lib/events/rules.ts.
 */
import { readDb, writeDb, type MockDb } from "../mock-db/db";
import { logEvent, notify } from "../mock-db/events";
import { facultyLabel, isFacultyCode } from "../faculties";
import {
  ADVANCE_MESSAGE,
  campusMs,
  campusParts,
  checkSchedule,
  daysBetween,
  earliestStart,
  MAX_AHEAD_DAYS,
  splitTodayUpcoming,
  UPCOMING_DAYS,
} from "../events/rules";
import { delay, uid } from "../utils";
import { API_BASE, ApiError, apiFetch, apiFetchBlob, isLive, requireSession } from "./client";

export type EventType = "stall" | "movie";
export type EventStatus = "pending" | "approved" | "rejected" | "cancelled" | "completed";
export type OrganizerType = "individual" | "club";

export type CampusEvent = {
  id: string;
  reference: string;
  type: EventType;
  title: string;
  description: string;
  location: string;
  date: string;
  startTime: string;
  endTime: string;
  startsAt: string;
  endsAt: string;
  organizerType: OrganizerType;
  organizer: string;
  faculty: string;
  hasImage: boolean;
  daysAway: number;
  /** Demo only: the image itself (live images come from /events/<id>/image). */
  imageData?: string;
};

export type MyEvent = CampusEvent & {
  status: EventStatus;
  purpose: string;
  facultyCode: string;
  clubName?: string;
  rejectionReason?: string;
  cancelRequested?: boolean;
  cancelReason?: string;
  createdAt?: string;
  reviewedAt?: string;
};

export type EventConflict = {
  id: string;
  reference: string;
  type: EventType;
  title: string;
  location: string;
  status: EventStatus;
  startTime: string;
  endTime: string;
};

export type EventHistoryEntry = {
  id: string;
  eventId: string;
  reference: string;
  title: string;
  type: EventType;
  action: "submitted" | "approved" | "rejected" | "cancelled" | "cancel_requested" | "cancel_declined" | "completed";
  fromStatus?: string | null;
  toStatus: string;
  actor: string;
  actorRole: string;
  note?: string | null;
  at: string;
};

export type AdminEvent = MyEvent & {
  student: { id: string; name: string; studentId: string; email: string };
  reviewedBy?: string;
  cancelledAt?: string;
  completedAt?: string;
  conflicts?: EventConflict[];
  history?: EventHistoryEntry[];
};

export type EventFilters = { type?: EventType; q?: string; location?: string; organizer?: OrganizerType | "" };
export type EventListing = { today: CampusEvent[]; upcoming: CampusEvent[]; now?: string };

export type EventRules = { now: string; earliestStart: string; timezone: string; message: string };

export type RegistrationInput = {
  type: EventType;
  title: string;
  date: string;
  startTime: string;
  endTime: string;
  location: string;
  purpose: string;
  description: string;
  faculty: string;
  organizerType: OrganizerType;
  clubName: string;
  declaration: boolean;
  /** The 3:4 crop (JPEG) made in the browser, if the student added an image. */
  image?: Blob | null;
};

/** An API refusal that names the form field to highlight. */
export class EventFieldError extends ApiError {
  constructor(status: number, message: string, field?: string) {
    super(status, message, undefined, undefined, field);
  }
}

// ------------------------------------------------------------ demo database
type MockEvent = AdminEvent & { userId: string; history: EventHistoryEntry[] };

function events(db: MockDb): MockEvent[] {
  const holder = db as MockDb & { campusEvents?: MockEvent[] };
  holder.campusEvents ??= [];
  return holder.campusEvents;
}

const NOW = () => Date.now();

function withDays<T extends CampusEvent>(e: T): T {
  return { ...e, daysAway: daysBetween(campusParts(NOW()).date, e.date) };
}

/** Mark ended approved events completed. Writes (and so refreshes every view) only when one has ended. */
function completeEnded() {
  const due = events(readDb()).some((e) => e.status === "approved" && new Date(e.endsAt).getTime() <= NOW());
  if (due) writeDb(mockComplete);
  return readDb();
}

function mockComplete(db: MockDb) {
  for (const e of events(db)) {
    if (e.status === "approved" && new Date(e.endsAt).getTime() <= NOW()) {
      e.status = "completed";
      e.completedAt = new Date().toISOString();
      history(e, "completed", "approved", "completed", "J Eats", "system", "Event time has passed.");
    }
  }
}

function history(e: MockEvent, action: EventHistoryEntry["action"], from: string | null, to: string, actor: string,
  actorRole: string, note?: string) {
  e.history.unshift({ id: uid("h"), eventId: e.id, reference: e.reference, title: e.title, type: e.type, action,
    fromStatus: from, toStatus: to, actor, actorRole, note: note ?? null, at: new Date().toISOString() });
}

const locKey = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

function mockConflicts(db: MockDb, location: string, startsAt: string, endsAt: string, excludeId?: string): EventConflict[] {
  const s = new Date(startsAt).getTime();
  const e = new Date(endsAt).getTime();
  return events(db)
    .filter((x) => x.id !== excludeId && (x.status === "pending" || x.status === "approved"))
    .filter((x) => locKey(x.location) === locKey(location))
    .filter((x) => new Date(x.startsAt).getTime() < e && new Date(x.endsAt).getTime() > s)
    .map((x) => ({ id: x.id, reference: x.reference, type: x.type, title: x.title, location: x.location,
      status: x.status, startTime: x.startTime, endTime: x.endTime }));
}

function toPublic(e: MockEvent): CampusEvent {
  const { id, reference, type, title, description, location, date, startTime, endTime, startsAt, endsAt,
    organizerType, organizer, faculty, hasImage, imageData } = e;
  return withDays({ id, reference, type, title, description, location, date, startTime, endTime, startsAt, endsAt,
    organizerType, organizer, faculty, hasImage, daysAway: 0, imageData });
}

function toMine(e: MockEvent): MyEvent {
  return { ...toPublic(e), status: e.status, purpose: e.purpose, facultyCode: e.facultyCode, clubName: e.clubName,
    rejectionReason: e.rejectionReason, cancelRequested: e.status === "approved" && !!e.cancelRequested,
    cancelReason: e.cancelReason, createdAt: e.createdAt, reviewedAt: e.reviewedAt };
}

function iso(date: string, time: string) {
  return `${date}T${time}:00+05:30`;
}

function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("Could not read the image."));
    reader.readAsDataURL(blob);
  });
}

function fieldError(message: string, field?: string, status = 400): never {
  throw new EventFieldError(status, message, field);
}

function validate(input: RegistrationInput, nowMs: number) {
  const noun = input.type === "movie" ? "Movie" : "Stall";
  if (input.type !== "stall" && input.type !== "movie") fieldError("Choose Stall or Movie.", "type");
  const title = input.title.replace(/\s+/g, " ").trim();
  if (!title) fieldError(`${noun} name is required.`, "title");
  if (title.length > 120) fieldError(`${noun} name can be at most 120 characters.`, "title");
  const location = input.location.replace(/\s+/g, " ").trim();
  if (!location) fieldError("Event location is required.", "location");
  if (location.length > 160) fieldError("Event location can be at most 160 characters.", "location");
  const purpose = input.purpose.trim();
  if (!purpose) fieldError(input.type === "stall" ? "Fundraising purpose is required." : "Event purpose is required.", "purpose");
  if (purpose.length > 500) fieldError("The purpose can be at most 500 characters.", "purpose");
  if (input.description.trim().length > 1000) fieldError("The description can be at most 1000 characters.", "description");
  if (!isFacultyCode(input.faculty)) fieldError("Choose your faculty.", "faculty");
  if (input.organizerType !== "individual" && input.organizerType !== "club") {
    fieldError("Choose Individual / Personal or Club / Society.", "organizerType");
  }
  const club = input.clubName.replace(/\s+/g, " ").trim();
  if (input.organizerType === "club" && !club) fieldError("Club / Society name is required.", "clubName");
  if (!input.declaration) fieldError("Please confirm the student declaration.", "declaration");
  const schedule = checkSchedule(input, nowMs);
  if (schedule) fieldError(schedule.message, schedule.field);
  return { title, location, purpose, club };
}

// ------------------------------------------------------------ public
export async function getEventRules(): Promise<EventRules> {
  if (!isLive("events")) {
    const now = NOW();
    const e = earliestStart(now);
    const p = campusParts(now);
    return { now: iso(p.date, p.time), earliestStart: iso(e.date, e.time), timezone: "Asia/Colombo", message: ADVANCE_MESSAGE };
  }
  return apiFetch("/events/rules");
}

export async function listEvents(filters: EventFilters = {}): Promise<EventListing> {
  if (!isLive("events")) {
    await delay(80);
    const db = readDb();
    const q = (filters.q ?? "").trim().toLowerCase();
    const loc = (filters.location ?? "").trim().toLowerCase();
    const list = events(db)
      .filter((e) => !filters.type || e.type === filters.type)
      .filter((e) => !filters.organizer || e.organizerType === filters.organizer)
      .filter((e) => !q || e.title.toLowerCase().includes(q))
      .filter((e) => !loc || e.location.toLowerCase().includes(loc))
      .sort((a, b) => a.startsAt.localeCompare(b.startsAt));
    const split = splitTodayUpcoming(list, NOW());
    return { today: split.today.map(toPublic), upcoming: split.upcoming.map(toPublic) };
  }
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(filters)) if (v) p.set(k, String(v));
  return apiFetch(`/events${p.size ? `?${p}` : ""}`);
}

export async function checkEventConflicts(s: { location: string; date: string; startTime: string; endTime: string }): Promise<EventConflict[]> {
  if (!s.location.trim() || !s.date || !s.startTime || !s.endTime || s.endTime <= s.startTime) return [];
  if (!isLive("events")) {
    return mockConflicts(readDb(), s.location, iso(s.date, s.startTime), iso(s.date, s.endTime));
  }
  const p = new URLSearchParams(s);
  return apiFetch(`/events/conflicts?${p}`);
}

/** Where an approved event's image can be loaded from without signing in. */
export function publicImageSrc(e: CampusEvent): string | undefined {
  if (!e.hasImage) return undefined;
  if (e.imageData) return e.imageData;
  return isLive("events") ? `${API_BASE}/events/${encodeURIComponent(e.id)}/image` : undefined;
}

/** A pending or rejected event's image, which only its student and admins may load (needs the sign-in token). */
export async function privateImageUrl(e: CampusEvent): Promise<string | undefined> {
  if (!e.hasImage) return undefined;
  if (e.imageData) return e.imageData;
  if (!isLive("events")) return undefined;
  const blob = await apiFetchBlob(`/events/${encodeURIComponent(e.id)}/image`);
  return URL.createObjectURL(blob);
}

// ------------------------------------------------------------ students
export async function registerEvent(input: RegistrationInput): Promise<{ event: MyEvent; conflicts: EventConflict[] }> {
  if (!isLive("events")) {
    await delay(300);
    const nowMs = NOW();
    const clean = validate(input, nowMs);
    const imageData = input.image ? await blobToDataUrl(input.image) : undefined;
    const { userId } = requireSession();
    return writeDb((db) => {
      const user = db.users.find((u) => u.id === userId);
      if (!user || user.role !== "customer" || user.customerSubRole !== "student") {
        fieldError("Only student accounts can register campus events.", undefined, 403);
      }
      const startsAt = iso(input.date, input.startTime);
      if (events(db).some((e) => e.userId === userId && e.type === input.type && e.title === clean.title &&
        e.startsAt === startsAt && (e.status === "pending" || e.status === "approved"))) {
        fieldError("You already registered this event.", undefined, 409);
      }
      const ref = `${input.type === "stall" ? "STL" : "MOV"}-${Math.random().toString(16).slice(2, 8).toUpperCase()}`;
      const at = new Date().toISOString();
      const ev: MockEvent = {
        id: uid("ev"), reference: ref, type: input.type, title: clean.title,
        description: input.description.trim(), location: clean.location, date: input.date,
        startTime: input.startTime, endTime: input.endTime, startsAt, endsAt: iso(input.date, input.endTime),
        organizerType: input.organizerType, organizer: input.organizerType === "club" ? clean.club : "Individual / Personal",
        faculty: facultyLabel(input.faculty) ?? input.faculty, facultyCode: input.faculty,
        clubName: input.organizerType === "club" ? clean.club : undefined,
        hasImage: !!imageData, imageData, daysAway: 0, status: "pending", purpose: clean.purpose, createdAt: at,
        userId, student: { id: userId, name: user.name, studentId: user.campusId, email: user.email }, history: [],
      };
      history(ev, "submitted", null, "pending", user.name, "customer");
      const conflicts = mockConflicts(db, ev.location, ev.startsAt, ev.endsAt);
      events(db).unshift(ev);
      notify(db, { userId }, `Registration received · ${ref}`, `${ev.title} is waiting for admin approval.`, "/customer/my-events");
      notify(db, { role: "admin" }, `New ${ev.type} to review`, `${user.name} registered ${ev.title} (${ref}).`, "/admin/events");
      logEvent(db, "info", `${user.name} registered the ${ev.type} ${ev.title} (${ref}) for approval`);
      return { event: toMine(ev), conflicts };
    });
  }
  const body = new FormData();
  for (const [k, v] of Object.entries(input)) {
    if (k === "image") continue;
    body.set(k, typeof v === "boolean" ? String(v) : String(v ?? ""));
  }
  if (input.image) body.set("image", input.image, "event-image.jpg");
  try {
    return await apiFetch("/events", { method: "POST", body });
  } catch (err) {
    throw await withField(err);
  }
}

async function withField(err: unknown) {
  return err instanceof ApiError ? new EventFieldError(err.status, err.message, err.field) : err;
}

export async function listMyEvents(): Promise<MyEvent[]> {
  if (!isLive("events")) {
    await delay(80);
    const { userId } = requireSession();
    const db = completeEnded();
    return events(db).filter((e) => e.userId === userId).sort((a, b) => b.startsAt.localeCompare(a.startsAt)).map(toMine);
  }
  return apiFetch("/events/mine");
}

/** Pending: cancelled at once. Approved: asks the admins to cancel it (reason required). */
export async function cancelMyEvent(id: string, reason = ""): Promise<MyEvent> {
  if (!isLive("events")) {
    await delay(200);
    const { userId } = requireSession();
    return writeDb((db) => {
      const e = events(db).find((x) => x.id === id && x.userId === userId);
      if (!e) throw new ApiError(404, "Registration not found.");
      if (e.status === "pending") {
        e.status = "cancelled";
        e.cancelledAt = new Date().toISOString();
        e.cancelReason = reason || undefined;
        history(e, "cancelled", "pending", "cancelled", e.student.name, "customer", reason || "Cancelled by the student.");
      } else if (e.status === "approved") {
        if (e.cancelRequested) throw new ApiError(409, "You already asked to cancel this event. An administrator will confirm it.");
        if (reason.trim().length < 5) fieldError("Tell the administrators why you need to cancel this approved event.", "reason");
        e.cancelRequested = true;
        e.cancelReason = reason.trim();
        history(e, "cancel_requested", "approved", "approved", e.student.name, "customer", reason.trim());
        notify(db, { role: "admin" }, `Cancellation requested · ${e.reference}`, `${e.student.name} asked to cancel ${e.title}.`, "/admin/events");
      } else {
        throw new ApiError(409, `This registration is ${e.status} and can't be cancelled.`);
      }
      return toMine(e);
    });
  }
  return apiFetch(`/events/${encodeURIComponent(id)}/cancel`, { method: "POST", body: JSON.stringify({ reason }) });
}

// ------------------------------------------------------------ admins
export type AdminEventFilters = { status?: EventStatus | "cancel_requested" | "all"; type?: EventType | ""; q?: string };
export type AdminEventList = { items: AdminEvent[]; counts: Partial<Record<EventStatus | "cancel_requested", number>> };

function mockAdmin(db: MockDb, e: MockEvent): AdminEvent {
  return { ...toMine(e), student: e.student, reviewedBy: e.reviewedBy, cancelledAt: e.cancelledAt,
    completedAt: e.completedAt, history: [...e.history],
    conflicts: e.status === "pending" || e.status === "approved" ? mockConflicts(db, e.location, e.startsAt, e.endsAt, e.id) : undefined };
}

export async function listAdminEvents(f: AdminEventFilters = {}): Promise<AdminEventList> {
  if (!isLive("events")) {
    await delay(100);
    {
      const db = completeEnded();
      const all = events(db);
      const q = (f.q ?? "").trim().toLowerCase();
      const items = all
        .filter((e) => !f.status || f.status === "all" ||
          (f.status === "cancel_requested" ? e.status === "approved" && e.cancelRequested : e.status === f.status))
        .filter((e) => !f.type || e.type === f.type)
        .filter((e) => !q || [e.title, e.reference, e.location, e.clubName ?? "", e.student.name, e.student.studentId]
          .some((v) => v.toLowerCase().includes(q)))
        .sort((a, b) => Number(b.status === "pending") - Number(a.status === "pending") || a.startsAt.localeCompare(b.startsAt))
        .map((e) => mockAdmin(db, e));
      const counts: AdminEventList["counts"] = {};
      for (const e of all) counts[e.status] = (counts[e.status] ?? 0) + 1;
      counts.cancel_requested = all.filter((e) => e.status === "approved" && e.cancelRequested).length;
      return { items, counts };
    }
  }
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v) p.set(k, String(v));
  return apiFetch(`/admin/events${p.size ? `?${p}` : ""}`);
}

export async function getAdminEvent(id: string): Promise<AdminEvent> {
  if (!isLive("events")) {
    await delay(60);
    const db = readDb();
    const e = events(db).find((x) => x.id === id);
    if (!e) throw new ApiError(404, "Registration not found.");
    return mockAdmin(db, e);
  }
  return apiFetch(`/admin/events/${encodeURIComponent(id)}`);
}

export async function listEventHistory(limit = 50): Promise<EventHistoryEntry[]> {
  if (!isLive("events")) {
    await delay(60);
    return events(readDb()).flatMap((e) => e.history).sort((a, b) => b.at.localeCompare(a.at)).slice(0, limit);
  }
  return apiFetch(`/admin/events/history?limit=${limit}`);
}

function adminName(db: MockDb) {
  const { userId } = requireSession();
  return db.users.find((u) => u.id === userId)?.name ?? "Admin";
}

type Decision = "approve" | "reject" | "cancel" | "keep";

export async function decideEvent(id: string, action: Decision, reason = ""): Promise<AdminEvent> {
  if (!isLive("events")) {
    await delay(220);
    return writeDb((db) => {
      const e = events(db).find((x) => x.id === id);
      if (!e) throw new ApiError(404, "Registration not found.");
      const admin = adminName(db);
      const at = new Date().toISOString();
      if (action === "approve" || action === "reject") {
        if (e.status !== "pending") throw new ApiError(409, `This registration is already ${e.status}.`);
        if (action === "approve") {
          if (new Date(e.startsAt).getTime() <= NOW()) throw new ApiError(409, "This event's start time has passed, so it can't be approved. Reject it instead.");
          Object.assign(e, { status: "approved", reviewedBy: admin, reviewedAt: at, rejectionReason: undefined });
          history(e, "approved", "pending", "approved", admin, "admin");
          notify(db, { userId: e.userId }, `Approved · ${e.title}`, "Your event is now listed on Campus Events.", "/customer/my-events");
        } else {
          if (reason.trim().length < 5) fieldError("Give the student a reason for the rejection (at least 5 characters).", "reason");
          Object.assign(e, { status: "rejected", reviewedBy: admin, reviewedAt: at, rejectionReason: reason.trim() });
          history(e, "rejected", "pending", "rejected", admin, "admin", reason.trim());
          notify(db, { userId: e.userId }, `Not approved · ${e.title}`, reason.trim(), "/customer/my-events");
        }
      } else if (action === "cancel") {
        if (e.status !== "approved") throw new ApiError(409, `Only approved events can be cancelled here (this one is ${e.status}).`);
        const why = (reason.trim() || e.cancelReason || "").trim();
        if (why.length < 5) fieldError("Give a reason for cancelling this event.", "reason");
        Object.assign(e, { status: "cancelled", cancelledAt: at, cancelReason: why });
        history(e, "cancelled", "approved", "cancelled", admin, "admin", why);
        notify(db, { userId: e.userId }, `Cancelled · ${e.title}`, why, "/customer/my-events");
      } else {
        if (e.status !== "approved" || !e.cancelRequested) throw new ApiError(409, "There is no cancellation request to decline.");
        Object.assign(e, { cancelRequested: false, cancelReason: undefined });
        history(e, "cancel_declined", "approved", "approved", admin, "admin", reason.trim() || undefined);
        notify(db, { userId: e.userId }, `Cancellation declined · ${e.title}`, reason.trim() || "An administrator kept your event on the schedule.", "/customer/my-events");
      }
      const verb = { approve: "approved", reject: "rejected", cancel: "cancelled", keep: "kept" }[action];
      logEvent(db, "info", `${admin} ${verb} the event ${e.title} (${e.reference})`);
      return mockAdmin(db, e);
    });
  }
  const eid = encodeURIComponent(id);
  try {
    switch (action) {
      case "approve":
        return await apiFetch(`/admin/events/${eid}/approve`, { method: "POST", body: "{}" });
      case "reject":
        return await apiFetch(`/admin/events/${eid}/reject`, { method: "POST", body: JSON.stringify({ reason }) });
      case "cancel":
        return await apiFetch(`/admin/events/${eid}/cancel`, { method: "POST", body: JSON.stringify({ reason }) });
      default:
        return await apiFetch(`/admin/events/${eid}/keep`, { method: "POST", body: JSON.stringify({ note: reason }) });
    }
  } catch (err) {
    throw await withField(err);
  }
}

export { MAX_AHEAD_DAYS, UPCOMING_DAYS, campusMs };
