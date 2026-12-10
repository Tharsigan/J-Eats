"""Campus Events: student-registered stalls and movie screenings.

The rules that both the routes and the background job use live here, so the
24-hour rule has exactly one implementation on the server.

Times: campus_events.starts_at / ends_at hold campus local time
(TIMEZONE, default Asia/Colombo) as naive DATETIMEs, because that is the
time students pick and read. Audit columns (created_at, reviewed_at ...)
are UTC like every other table.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from common import local_now, new_id, short_ref, utcnow
from faculties import FACULTIES, faculty_label

TYPES = ("stall", "movie")
STATUSES = ("pending", "approved", "rejected", "cancelled", "completed")
ORGANIZER_TYPES = ("individual", "club")
ADVANCE = timedelta(hours=24)
MAX_AHEAD_DAYS = 180
UPCOMING_DAYS = 7
REF_PREFIX = {"stall": "STL", "movie": "MOV"}
TYPE_LABEL = {"stall": "Stall", "movie": "Movie"}

ADVANCE_MESSAGE = (
    "Advance registration is required. Please schedule your event at least 24 hours in advance "
    "to allow sufficient time for administrative approval."
)

LIMITS = {"title": 120, "description": 1000, "purpose": 500, "location": 160, "clubName": 120}


class EventError(ValueError):
    """A registration the API refuses. `field` names the form field, for the form to highlight."""

    def __init__(self, message: str, field: str | None = None, status: int = 400):
        super().__init__(message)
        self.field = field
        self.status = status


# ---------------------------------------------------------------- time
def campus_now() -> datetime:
    """Campus local time as a naive datetime (how starts_at is stored)."""
    return local_now().replace(tzinfo=None)


def earliest_start(now: datetime) -> datetime:
    """Minimum allowed start = now + 24 hours (to the minute; seconds are dropped)."""
    return now.replace(second=0, microsecond=0) + ADVANCE


def check_advance(starts_at: datetime, now: datetime) -> None:
    if starts_at < earliest_start(now):
        raise EventError(ADVANCE_MESSAGE, "startTime")


def _parse_date(raw) -> date:
    try:
        return date.fromisoformat(str(raw or "").strip())
    except ValueError:
        raise EventError("Choose a valid event date.", "date")


_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _parse_time(raw, field: str, label: str) -> time:
    m = _HHMM.match(str(raw or "").strip())
    if not m:
        raise EventError(f"Choose a valid {label}.", field)
    return time(int(m.group(1)), int(m.group(2)))


def parse_schedule(form, now: datetime) -> tuple[datetime, datetime]:
    """(starts_at, ends_at) from date / startTime / endTime, with the 24-hour rule applied."""
    day = _parse_date(form.get("date"))
    start = datetime.combine(day, _parse_time(form.get("startTime"), "startTime", "start time"))
    end = datetime.combine(day, _parse_time(form.get("endTime"), "endTime", "end time"))
    if day < now.date():
        raise EventError("The event date has already passed.", "date")
    check_advance(start, now)
    if day > (now + timedelta(days=MAX_AHEAD_DAYS)).date():
        raise EventError(f"Events can be registered up to {MAX_AHEAD_DAYS} days ahead.", "date")
    if end <= start:
        raise EventError("The end time must be after the start time.", "endTime")
    return start, end


# ---------------------------------------------------------------- fields
def _text(form, key: str, label: str, required: bool) -> str | None:
    value = re.sub(r"\s+", " ", str(form.get(key) or "")).strip()
    if not value:
        if required:
            raise EventError(f"{label} is required.", key)
        return None
    if len(value) > LIMITS[key]:
        raise EventError(f"{label} can be at most {LIMITS[key]} characters.", key)
    return value


def _long_text(form, key: str, label: str, required: bool) -> str | None:
    value = str(form.get(key) or "").replace("\r\n", "\n").strip()
    if not value:
        if required:
            raise EventError(f"{label} is required.", key)
        return None
    if len(value) > LIMITS[key]:
        raise EventError(f"{label} can be at most {LIMITS[key]} characters.", key)
    return value


def parse_registration(form, now: datetime) -> dict:
    """Validate a registration form. Returns the columns to store (without who sent it)."""
    event_type = str(form.get("type") or "").strip().lower()
    if event_type not in TYPES:
        raise EventError("Choose Stall or Movie.", "type")
    noun = "Stall" if event_type == "stall" else "Movie"
    title = _text(form, "title", f"{noun} name", True)
    location = _text(form, "location", "Event location", True)
    purpose = _long_text(form, "purpose", "Fundraising purpose" if event_type == "stall" else "Event purpose", True)
    description = _long_text(form, "description", f"{noun} description", False)

    faculty = str(form.get("faculty") or "").strip()
    if faculty not in FACULTIES:
        raise EventError("Choose your faculty.", "faculty")

    organizer = str(form.get("organizerType") or "").strip().lower()
    if organizer not in ORGANIZER_TYPES:
        raise EventError("Choose Individual / Personal or Club / Society.", "organizerType")
    club = _text(form, "clubName", "Club / Society name", organizer == "club") if organizer == "club" else None

    if str(form.get("declaration") or "").strip().lower() not in ("true", "1", "yes", "on"):
        raise EventError("Please confirm the student declaration.", "declaration")

    starts_at, ends_at = parse_schedule(form, now)
    return {
        "event_type": event_type, "title": title, "location": location, "purpose": purpose,
        "description": description, "faculty": faculty, "organizer_type": organizer, "club_name": club,
        "starts_at": starts_at, "ends_at": ends_at,
    }


def new_reference(tx, event_type: str) -> str:
    for _ in range(10):
        ref = short_ref(REF_PREFIX[event_type])
        if not tx.query_one("SELECT 1 FROM campus_events WHERE reference = %s", (ref,)):
            return ref
    return f"{REF_PREFIX[event_type]}-{new_id('x')[2:10].upper()}"


def location_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def conflicts(q, *, location: str, starts_at: datetime, ends_at: datetime, exclude_id: str | None = None) -> list[dict]:
    """Pending or approved events at the same place whose times overlap (a warning, not a refusal)."""
    rows = q(
        """SELECT id, reference, event_type, title, location, starts_at, ends_at, status FROM campus_events
           WHERE status IN ('pending','approved') AND starts_at < %s AND ends_at > %s AND id <> %s""",
        (ends_at, starts_at, exclude_id or ""),
    )
    key = location_key(location)
    return [
        {"id": r["id"], "reference": r["reference"], "type": r["event_type"], "title": r["title"],
         "location": r["location"], "status": r["status"],
         "startTime": r["starts_at"].strftime("%H:%M"), "endTime": r["ends_at"].strftime("%H:%M")}
        for r in rows if location_key(r["location"]) == key
    ]


# ---------------------------------------------------------------- history and completion
def record(tx, event_id: str, action: str, from_status: str | None, to_status: str,
           actor: dict | None, note: str | None = None) -> None:
    tx.execute(
        """INSERT INTO campus_event_history (event_id, action, from_status, to_status, actor_id, actor_role, note, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
        (event_id, action, from_status, to_status, actor["id"] if actor else None,
         actor["role"] if actor else "system", (note or None) and note[:500], utcnow()),
    )


def complete_past(tx, now: datetime | None = None) -> list[str]:
    """Approved events whose end time has passed become `completed`. Returns their references."""
    now = now or campus_now()
    rows = tx.query(
        "SELECT id, reference FROM campus_events WHERE status = 'approved' AND ends_at <= %s FOR UPDATE", (now,)
    )
    for r in rows:
        tx.execute(
            "UPDATE campus_events SET status = 'completed', completed_at = %s, updated_at = %s WHERE id = %s",
            (utcnow(), utcnow(), r["id"]),
        )
        record(tx, r["id"], "completed", "approved", "completed", None, "Event time has passed.")
    return [r["reference"] for r in rows]


def background_job(_now) -> list[str]:
    """Registered with background.register_job: completes past events every pass."""
    from db import transaction

    with transaction() as tx:
        return complete_past(tx)


# ---------------------------------------------------------------- notifications (sent once each)
def claim_notice(tx, event_id: str, kind: str) -> bool:
    """True the first time (event, kind) is claimed; False if that email was already queued."""
    if tx.query_one("SELECT 1 FROM campus_event_notifications WHERE event_id = %s AND kind = %s", (event_id, kind)):
        return False
    tx.execute("INSERT INTO campus_event_notifications (event_id, kind, created_at) VALUES (%s, %s, %s)",
               (event_id, kind, utcnow()))
    return True


def clock(dt: datetime) -> str:
    """14:05 -> '2:05 PM'."""
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def email_facts(row: dict) -> dict:
    s, e = row["starts_at"], row["ends_at"]
    return {
        "reference": row["reference"], "type": row["event_type"], "title": row["title"],
        "date": f"{s:%A}, {s.day} {s:%B %Y}", "time": f"{clock(s)} – {clock(e)}",
        "location": row["location"],
    }


def send_email(tx, row: dict, kind: str, message: tuple[str, str, str], user: dict) -> bool:
    """Queue one email to the event's student, at most once per (event, kind)."""
    import mailer

    if not user or not user.get("email") or not claim_notice(tx, row["id"], kind):
        return False
    subject, text, html = message
    mailer.queue_email(tx, to=user["email"], to_name=user["name"], subject=subject, text=text, html=html,
                       kind=kind, user_id=user["id"])
    tx.after_commit(mailer.wake)
    return True


# ---------------------------------------------------------------- JSON
def _iso_local(dt: datetime) -> str:
    """Campus time with its offset, e.g. 2026-12-11T10:00:00+05:30."""
    return dt.replace(tzinfo=local_now().tzinfo).isoformat(timespec="seconds")


def organizer_label(row: dict) -> str:
    return row["club_name"] if row["organizer_type"] == "club" and row.get("club_name") else "Individual / Personal"


def public_json(row: dict, today: date) -> dict:
    s, e = row["starts_at"], row["ends_at"]
    return {
        "id": row["id"],
        "reference": row["reference"],
        "type": row["event_type"],
        "title": row["title"],
        "description": row["description"] or "",
        "location": row["location"],
        "date": s.date().isoformat(),
        "startTime": s.strftime("%H:%M"),
        "endTime": e.strftime("%H:%M"),
        "startsAt": _iso_local(s),
        "endsAt": _iso_local(e),
        "organizerType": row["organizer_type"],
        "organizer": organizer_label(row),
        "faculty": faculty_label(row["faculty"]) or row["faculty"],
        "hasImage": bool(row["image_path"]),
        "daysAway": (s.date() - today).days,
    }


def owner_json(row: dict, today: date) -> dict:
    out = public_json(row, today)
    out.update({
        "status": row["status"],
        "purpose": row["purpose"],
        "facultyCode": row["faculty"],
        "clubName": row["club_name"],
        "rejectionReason": row["rejection_reason"],
        "cancelRequested": bool(row["cancel_requested_at"]) and row["status"] == "approved",
        "cancelReason": row["cancel_reason"],
        "createdAt": _utc_iso(row["created_at"]),
        "reviewedAt": _utc_iso(row["reviewed_at"]),
    })
    return {k: v for k, v in out.items() if v is not None}


def _utc_iso(value):
    from serializers import iso

    return iso(value)
