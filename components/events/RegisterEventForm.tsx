"use client";

import { Button } from "@/components/ui/Button";
import {
  checkEventConflicts,
  EventFieldError,
  getEventRules,
  registerEvent,
  type EventConflict,
  type EventType,
  type MyEvent,
  type OrganizerType,
} from "@/lib/api/events";
import { ApiError } from "@/lib/api/client";
import { checkSchedule, clock12, longDate } from "@/lib/events/rules";
import { FACULTIES, isFacultyCode } from "@/lib/faculties";
import { useAuthStore } from "@/lib/stores/auth";
import { useNotifyStore } from "@/lib/stores/notifications";
import { cn } from "@/lib/utils";
import { BadgeCheck, CircleAlert, Clapperboard, Loader2, ShieldCheck, Store, TriangleAlert, User, Users } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ImageCropField, type CroppedImage } from "./ImageCropField";
import { Modal } from "./Modal";
import { ScheduleField, type Schedule } from "./ScheduleField";

const LOCATION_IDEAS = [
  "University Canteen",
  "Faculty of Computing",
  "University Grounds",
  "Near the Main Library",
  "Faculty Premises",
  "Main Auditorium",
];

type Errors = Partial<Record<string, string>>;

const COPY: Record<EventType, { noun: string; titleLabel: string; purposeLabel: string; descLabel: string; imageLabel: string;
  titleHint: string; purposeHint: string }> = {
  stall: {
    noun: "Stall", titleLabel: "Stall name", purposeLabel: "Fundraising purpose / reason", descLabel: "Stall description",
    imageLabel: "Stall image", titleHint: "e.g. Computing Society Bake Sale",
    purposeHint: "What the money raised is for, e.g. our annual hackathon.",
  },
  movie: {
    noun: "Movie", titleLabel: "Movie name", purposeLabel: "Event purpose / reason", descLabel: "Movie description",
    imageLabel: "Movie poster", titleHint: "e.g. Interstellar – Film Society Night",
    purposeHint: "Why you are screening it, e.g. a club social or a fundraiser.",
  },
};

/** The registration form for a stall or a movie, in a dialog. */
export function RegisterEventForm({ type, onClose }: { type: EventType; onClose: () => void }) {
  const user = useAuthStore((s) => s.user);
  const toast = useNotifyStore((s) => s.push);
  const copy = COPY[type];
  const [skew, setSkew] = useState(0);
  const [tick, setTick] = useState(() => Date.now());
  const nowMs = tick + skew;

  const [organizerType, setOrganizerType] = useState<OrganizerType>("individual");
  const [clubName, setClubName] = useState("");
  const [faculty, setFaculty] = useState(isFacultyCode(user?.faculty) ? user!.faculty! : "");
  const [title, setTitle] = useState("");
  const [location, setLocation] = useState("");
  const [purpose, setPurpose] = useState("");
  const [description, setDescription] = useState("");
  const [schedule, setSchedule] = useState<Schedule>({ date: "", startTime: "", endTime: "" });
  const [image, setImage] = useState<CroppedImage | null>(null);
  const [declaration, setDeclaration] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflicts, setConflicts] = useState<EventConflict[]>([]);
  const [done, setDone] = useState<{ event: MyEvent; conflicts: EventConflict[] } | null>(null);

  // Use the server's clock for the 24-hour rule, and keep it ticking.
  useEffect(() => {
    getEventRules()
      .then((r) => setSkew(new Date(r.now).getTime() - Date.now()))
      .catch(() => setSkew(0));
    const t = window.setInterval(() => setTick(Date.now()), 30_000);
    return () => window.clearInterval(t);
  }, []);

  // Warn (without blocking) when another event is booked at the same place and time.
  useEffect(() => {
    const t = window.setTimeout(() => {
      checkEventConflicts({ location, ...schedule }).then(setConflicts).catch(() => setConflicts([]));
    }, 400);
    return () => window.clearTimeout(t);
  }, [location, schedule]);

  const isStudent = user?.role === "customer" && user.customerSubRole === "student";

  const scheduleErrors = useMemo(() => ({
    date: errors.date, startTime: errors.startTime, endTime: errors.endTime,
  }), [errors]);

  function validate(): Errors {
    const e: Errors = {};
    if (!title.trim()) e.title = `${copy.titleLabel} is required.`;
    if (!location.trim()) e.location = "Event location is required.";
    if (!purpose.trim()) e.purpose = `${copy.purposeLabel.split(" / ")[0]} is required.`;
    if (!faculty) e.faculty = "Choose your faculty.";
    if (organizerType === "club" && !clubName.trim()) e.clubName = "Enter your club or society name.";
    if (!declaration) e.declaration = "Please confirm the declaration.";
    if (!schedule.date) e.date = "Choose the event date.";
    else if (!schedule.startTime) e.startTime = "Choose a start time.";
    else if (!schedule.endTime) e.endTime = "Choose an end time.";
    else {
      const s = checkSchedule(schedule, nowMs);
      if (s) e[s.field] = s.message;
    }
    return e;
  }

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    setFormError("");
    const e = validate();
    setErrors(e);
    if (Object.keys(e).length) {
      const names: Record<string, string> = {
        faculty: "faculty", clubName: "club / society name", title: copy.titleLabel.toLowerCase(), location: "location",
        purpose: "purpose", date: "date", startTime: "start time", endTime: "end time", declaration: "declaration",
      };
      setFormError(`Please check: ${Object.keys(e).map((k) => names[k] ?? k).join(", ")}.`);
      window.setTimeout(() => document.querySelector<HTMLElement>("[role=dialog] [aria-invalid='true']")?.focus(), 0);
      return;
    }
    setBusy(true);
    try {
      const result = await registerEvent({
        type, title, location, purpose, description, faculty, organizerType, clubName, declaration,
        ...schedule, image: image?.blob ?? null,
      });
      setDone(result);
      toast("Registration received", `${result.event.reference} is waiting for admin approval.`);
    } catch (err) {
      if (err instanceof EventFieldError && err.field) setErrors({ [err.field]: err.message });
      if (err instanceof ApiError && err.field) setErrors({ [err.field]: err.message });
      setFormError(err instanceof Error ? err.message : "Could not register the event. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const Icon = type === "movie" ? Clapperboard : Store;
  const header = (
    <div className="flex items-start gap-3 pr-10">
      <span className={cn("flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl text-white",
        type === "movie" ? "event-placeholder-movie" : "event-placeholder-stall")}>
        <Icon className="h-5 w-5" />
      </span>
      <div>
        <h2 id="register-title" className="text-xl font-bold">Register a {copy.noun}</h2>
        <p className="text-sm text-muted">An administrator reviews every registration before it is listed.</p>
      </div>
    </div>
  );

  if (done) {
    const e = done.event;
    return (
      <Modal onClose={onClose} labelledBy="register-done">
        <div className="space-y-4 p-6 text-center sm:p-8">
          <BadgeCheck className="mx-auto h-12 w-12 text-blue-600" />
          <h2 id="register-done" className="text-2xl font-bold">Registration received</h2>
          <p className="text-sm text-muted">
            {e.title} is <strong>pending approval</strong>. We emailed a confirmation to {user?.email ?? "your registered email"}.
          </p>
          <div className="mx-auto max-w-sm rounded-2xl bg-surface-2 p-4 text-left text-sm">
            <p><span className="text-muted">Registration ID</span> <strong className="float-right">{e.reference}</strong></p>
            <p className="mt-1"><span className="text-muted">Date</span> <span className="float-right">{longDate(e.date)}</span></p>
            <p className="mt-1"><span className="text-muted">Time</span> <span className="float-right">{clock12(e.startTime)} – {clock12(e.endTime)}</span></p>
            <p className="mt-1"><span className="text-muted">Location</span> <span className="float-right max-w-[60%] truncate">{e.location}</span></p>
          </div>
          {done.conflicts.length > 0 && (
            <p className="note-warn mx-auto max-w-sm rounded-xl px-3 py-2 text-left text-xs">
              Heads up: {done.conflicts.length} other event{done.conflicts.length > 1 ? "s are" : " is"} booked at the same place and time.
              The admins will take this into account.
            </p>
          )}
          <div className="flex flex-wrap justify-center gap-2 pt-2">
            <Link href="/customer/my-events" className="events-primary inline-flex h-10 items-center rounded-full px-5 text-sm font-semibold">
              View my registrations
            </Link>
            <Button variant="outline" onClick={onClose}>Back to Campus Events</Button>
          </div>
        </div>
      </Modal>
    );
  }

  return (
    <Modal onClose={onClose} title={header} labelledBy="register-title" wide>
      {!isStudent ? (
        <div className="p-6 sm:p-7">
          <p className="note-warn rounded-xl px-4 py-3 text-sm">
            Only signed-in student accounts can register campus events. Staff accounts can browse events but not register them.
          </p>
        </div>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-6 p-5 sm:p-7">
          {/* Student information: from the signed-in account, not editable */}
          <section className="rounded-2xl border border-border bg-surface-2/50 p-4">
            <h3 className="flex items-center gap-2 text-sm font-bold"><ShieldCheck className="h-4 w-4 text-blue-600" /> Student information</h3>
            <p className="mt-0.5 text-xs text-muted">Taken from your J Eats account. To change these, update your profile.</p>
            <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-3">
              <div><dt className="text-xs text-muted">Student name</dt><dd className="font-semibold">{user.name}</dd></div>
              <div><dt className="text-xs text-muted">Student ID</dt><dd className="font-semibold">{user.campusId || user.idNumber}</dd></div>
              <div><dt className="text-xs text-muted">Registered email</dt><dd className="truncate font-semibold">{user.email}</dd></div>
            </dl>
            <label className="mt-3 block text-sm font-semibold">
              Faculty *
              <select className="field mt-1" value={faculty} onChange={(e) => setFaculty(e.target.value)}
                aria-invalid={errors.faculty ? true : undefined}>
                <option value="">Choose your faculty</option>
                {FACULTIES.map((f) => <option key={f.code} value={f.code}>{f.label}</option>)}
              </select>
              {errors.faculty && <span role="alert" className="field-error mt-1 block text-xs">{errors.faculty}</span>}
            </label>
          </section>

          {/* Organisation */}
          <section>
            <h3 className="text-sm font-semibold">Registering as *</h3>
            <div className="mt-2 grid grid-cols-2 gap-3" role="radiogroup">
              {([
                ["individual", "Individual / Personal", User],
                ["club", "Club / Society", Users],
              ] as const).map(([v, label, I]) => (
                <button key={v} type="button" role="radio" aria-checked={organizerType === v}
                  onClick={() => setOrganizerType(v)}
                  className={cn("flex items-center gap-2 rounded-2xl border px-4 py-3 text-left text-sm font-semibold transition",
                    organizerType === v ? "border-blue-600 bg-blue-600/10" : "border-border text-muted hover:text-text")}>
                  <I className="h-4 w-4" /> {label}
                </button>
              ))}
            </div>
            {organizerType === "club" && (
              <label className="mt-3 block text-sm font-semibold">
                Enter Club / Society Name *
                <input className="field mt-1" value={clubName} maxLength={120} onChange={(e) => setClubName(e.target.value)}
                  placeholder="Type your club or society's name" aria-invalid={errors.clubName ? true : undefined} />
                {errors.clubName && <span role="alert" className="field-error mt-1 block text-xs">{errors.clubName}</span>}
              </label>
            )}
          </section>

          {/* Event details */}
          <section className="grid gap-4 sm:grid-cols-2">
            <label className="block text-sm font-semibold sm:col-span-2">
              {copy.titleLabel} *
              <input className="field mt-1" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)}
                placeholder={copy.titleHint} aria-invalid={errors.title ? true : undefined} />
              {errors.title && <span role="alert" className="field-error mt-1 block text-xs">{errors.title}</span>}
            </label>
            <label className="block text-sm font-semibold sm:col-span-2">
              Event location *
              <input className="field mt-1" value={location} maxLength={160} list="event-location-ideas"
                onChange={(e) => setLocation(e.target.value)} aria-invalid={errors.location ? true : undefined}
                placeholder="Type the exact place, e.g. Near the Main Library steps" />
              <datalist id="event-location-ideas">
                {LOCATION_IDEAS.map((l) => <option key={l} value={l} />)}
              </datalist>
              <span className="mt-1 block text-xs font-normal text-muted">Type any place on campus. The suggestions are only shortcuts.</span>
              {errors.location && <span role="alert" className="field-error mt-1 block text-xs">{errors.location}</span>}
            </label>
            <label className="block text-sm font-semibold sm:col-span-2">
              {copy.purposeLabel} *
              <textarea className="field mt-1 min-h-20" value={purpose} maxLength={500} onChange={(e) => setPurpose(e.target.value)}
                placeholder={copy.purposeHint} aria-invalid={errors.purpose ? true : undefined} />
              {errors.purpose && <span role="alert" className="field-error mt-1 block text-xs">{errors.purpose}</span>}
            </label>
            <label className="block text-sm font-semibold sm:col-span-2">
              {copy.descLabel} <span className="font-normal text-muted">(optional)</span>
              <textarea className="field mt-1 min-h-20" value={description} maxLength={1000}
                onChange={(e) => setDescription(e.target.value)}
                placeholder={type === "movie" ? "Genre, language, runtime, ticket details…" : "What you'll sell or offer…"} />
              <span className="mt-1 block text-right text-[11px] font-normal text-muted">{description.length}/1000</span>
            </label>
          </section>

          <ScheduleField value={schedule} onChange={(s) => { setSchedule(s); setErrors((e) => ({ ...e, date: undefined, startTime: undefined, endTime: undefined })); }}
            nowMs={nowMs} errors={scheduleErrors} />

          {conflicts.length > 0 && (
            <div className="note-warn rounded-xl px-4 py-3 text-sm">
              <p className="flex items-center gap-2 font-semibold"><TriangleAlert className="h-4 w-4" /> Location conflict</p>
              <ul className="mt-1 list-disc pl-5 text-xs">
                {conflicts.map((c) => (
                  <li key={c.id}>{c.title} ({c.status}) is booked there {clock12(c.startTime)} – {clock12(c.endTime)}.</li>
                ))}
              </ul>
              <p className="mt-1 text-xs">You can still register; the admins will decide.</p>
            </div>
          )}

          <ImageCropField label={copy.imageLabel} value={image} onChange={setImage} error={errors.image} />

          <label className={cn("flex items-start gap-3 rounded-2xl border p-4 text-sm",
            errors.declaration ? "border-red-500" : "border-border")}>
            <input type="checkbox" className="mt-1 h-4 w-4 accent-blue-700" checked={declaration}
              onChange={(e) => setDeclaration(e.target.checked)} aria-invalid={errors.declaration ? true : undefined} />
            <span>
              <strong>Student declaration.</strong> I confirm that I am {user.name} ({user.campusId || user.idNumber}), that I am
              registering this event myself, and that the details above are true. I understand that false information may lead to the
              registration being rejected.
              {errors.declaration && <span role="alert" className="field-error mt-1 block text-xs">{errors.declaration}</span>}
            </span>
          </label>

          {formError && (
            <p role="alert" className="note-danger flex items-start gap-2 rounded-xl px-3 py-2 text-sm">
              <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" /> {formError}
            </p>
          )}

          <div className="flex flex-col-reverse gap-2 border-t border-border pt-4 sm:flex-row sm:justify-end">
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <button type="submit" disabled={busy}
              className="events-primary inline-flex h-11 items-center justify-center gap-2 rounded-full px-6 text-sm font-semibold disabled:opacity-60">
              {busy && <Loader2 className="h-4 w-4 animate-spin" />}
              {busy ? "Submitting…" : `Submit ${copy.noun.toLowerCase()} for approval`}
            </button>
          </div>
        </form>
      )}
    </Modal>
  );
}
