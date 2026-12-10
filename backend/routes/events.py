"""Campus Events: stalls and movie screenings that students register and admins approve.

Students (Customer -> Student accounts)
    GET  /api/events                     approved events: {today: [...], upcoming: [...]} (next 7 days)
                                         ?type=stall|movie &q=name &location=text &organizer=individual|club
    GET  /api/events/rules               server clock and the earliest start allowed (24-hour rule)
    GET  /api/events/conflicts           ?location=&date=&startTime=&endTime= -> overlapping events there
    POST /api/events                     multipart form: type, title, date, startTime, endTime, location,
                                         purpose, description?, faculty, organizerType, clubName?,
                                         declaration=true, image? (3:4 JPG/PNG/WebP, max 5 MB)
    GET  /api/events/mine                the student's own registrations, every status
    POST /api/events/<id>/cancel         {reason?} pending -> cancelled; approved -> cancellation request
    GET  /api/events/<id>/image          the image: public once approved, otherwise owner or admin only

Admins
    GET  /api/admin/events               ?status=&type=&q= every registration with the student's details
    GET  /api/admin/events/history       the latest decisions across all events (audit trail)
    GET  /api/admin/events/<id>          one registration, its history and location conflicts
    POST /api/admin/events/<id>/approve
    POST /api/admin/events/<id>/reject   {reason} (required)
    POST /api/admin/events/<id>/cancel   {reason} cancel an approved event (e.g. a student's request)
    POST /api/admin/events/<id>/keep     {note?} decline a student's cancellation request

The student is always the signed-in account: name, student ID and email are
never read from the request. The 24-hour rule is checked here with the
server's clock, so the API cannot be used to skip it.
"""
from datetime import timedelta

from flask import Blueprint, jsonify, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge

import campus_events as ce
import email_templates as tpl
import uploads
from auth import current_user, optional_user, require_role
from common import error, log_event, new_id, notify, utcnow
from db import query, query_one, transaction
from faculties import faculty_label
from serializers import iso

bp = Blueprint("events", __name__)


def _fail(exc: ce.EventError):
    body = {"error": str(exc)}
    if exc.field:
        body["field"] = exc.field
    return jsonify(body), exc.status


def _url(path: str) -> str:
    from flask import current_app

    return f"{current_app.config['FRONTEND_URL']}{path}"


def _is_student(user: dict) -> bool:
    return user["role"] == "customer" and user.get("customer_sub_role") == "student"


# ---------------------------------------------------------------- public listing
@bp.get("/events")
def list_events():
    now = ce.campus_now()
    today = now.date()
    with transaction() as tx:
        ce.complete_past(tx, now)
    where = ["status = 'approved'", "ends_at > %s", "starts_at < %s"]
    params: list = [now, today + timedelta(days=ce.UPCOMING_DAYS + 1)]
    kind = (request.args.get("type") or "").strip().lower()
    if kind:
        if kind not in ce.TYPES:
            return error(400, "type must be stall or movie.")
        where.append("event_type = %s")
        params.append(kind)
    organizer = (request.args.get("organizer") or "").strip().lower()
    if organizer:
        if organizer not in ce.ORGANIZER_TYPES:
            return error(400, "organizer must be individual or club.")
        where.append("organizer_type = %s")
        params.append(organizer)
    for arg, col in (("q", "title"), ("location", "location")):
        text = (request.args.get(arg) or "").strip()[:80]
        if text:
            where.append(f"{col} LIKE %s")
            params.append("%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    rows = query(f"SELECT * FROM campus_events WHERE {' AND '.join(where)} ORDER BY starts_at, title", tuple(params))
    items = [ce.public_json(r, today) for r in rows]
    return jsonify(
        today=[e for e in items if e["daysAway"] == 0],
        upcoming=[e for e in items if 1 <= e["daysAway"] <= ce.UPCOMING_DAYS],
        timezone=_tz_name(),
        now=_now_iso(now),
    )


def _tz_name() -> str:
    from flask import current_app

    return current_app.config["TIMEZONE"]


def _now_iso(now) -> str:
    return ce._iso_local(now.replace(microsecond=0))


@bp.get("/events/rules")
def rules():
    now = ce.campus_now()
    return jsonify(
        now=_now_iso(now),
        earliestStart=ce._iso_local(ce.earliest_start(now)),
        timezone=_tz_name(),
        advanceHours=24,
        maxAheadDays=ce.MAX_AHEAD_DAYS,
        upcomingDays=ce.UPCOMING_DAYS,
        image={"ratio": "3:4", "recommended": [1080, 1440], "minimum": list(uploads.EVENT_MIN_SIZE),
               "maxBytes": uploads.EVENT_IMAGE_MAX_BYTES, "formats": ["jpg", "jpeg", "png", "webp"]},
        message=ce.ADVANCE_MESSAGE,
    )


@bp.get("/events/conflicts")
@require_role("customer", "admin")
def check_conflicts():
    location = (request.args.get("location") or "").strip()
    if not location:
        return jsonify([])
    try:
        day = ce._parse_date(request.args.get("date"))
        start = ce._parse_time(request.args.get("startTime"), "startTime", "start time")
        end = ce._parse_time(request.args.get("endTime"), "endTime", "end time")
    except ce.EventError:
        return jsonify([])
    from datetime import datetime

    s, e = datetime.combine(day, start), datetime.combine(day, end)
    if e <= s:
        return jsonify([])
    return jsonify(ce.conflicts(query, location=location, starts_at=s, ends_at=e))


# ---------------------------------------------------------------- register
@bp.post("/events")
@require_role("customer")
def register_event():
    user = current_user()
    if not _is_student(user):
        return error(403, "Only student accounts can register campus events.")
    try:
        form = request.form if request.form else (request.get_json(silent=True) or {})
        now = ce.campus_now()
        cols = ce.parse_registration(form, now)
        image = uploads.read_event_image(request.files.get("image"))
    except ce.EventError as exc:
        return _fail(exc)
    except uploads.UploadError as exc:
        return jsonify(error=str(exc), field="image"), 400
    except RequestEntityTooLarge:
        return jsonify(error="The image must be 5 MB or smaller.", field="image"), 413

    saved = uploads.save_event_image(*image) if image else None
    event_id = new_id("ev")
    try:
        with transaction() as tx:
            tx.query_one("SELECT id FROM users WHERE id = %s FOR UPDATE", (user["id"],))  # one submission at a time
            dup = tx.query_one(
                """SELECT reference FROM campus_events WHERE user_id = %s AND status IN ('pending','approved')
                   AND event_type = %s AND title = %s AND starts_at = %s""",
                (user["id"], cols["event_type"], cols["title"], cols["starts_at"]),
            )
            if dup:
                raise ce.EventError(f"You already registered this event ({dup['reference']}).", status=409)
            ref = ce.new_reference(tx, cols["event_type"])
            now_utc = utcnow()
            row = {**cols, "id": event_id, "reference": ref, "user_id": user["id"], "image_path": saved,
                   "status": "pending", "declared_at": now_utc, "created_at": now_utc, "updated_at": now_utc}
            tx.execute(
                f"INSERT INTO campus_events ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",
                tuple(row.values()),
            )
            if not user.get("faculty"):  # first time we learn the student's faculty
                tx.execute("UPDATE users SET faculty = %s WHERE id = %s AND faculty IS NULL", (cols["faculty"], user["id"]))
            ce.record(tx, event_id, "submitted", None, "pending", user)
            row = tx.query_one("SELECT * FROM campus_events WHERE id = %s", (event_id,))
            label = ce.TYPE_LABEL[row["event_type"]].lower()
            log_event(tx, "info", f"{user['name']} registered the {label} {row['title']} ({ref}) for approval")

            facts = ce.email_facts(row)
            ce.send_email(tx, row, "event_received", tpl.event_received(user["name"], facts, _url("/customer/my-events")), user)
            notify(tx, user_id=user["id"], title=f"Registration received · {ref}",
                   body=f"{row['title']} is waiting for admin approval.", href="/customer/my-events", type="event_received")
            if ce.claim_notice(tx, event_id, "admin_new"):
                notify(tx, role="admin", title=f"New {label} to review", href="/admin/events",
                       body=f"{user['name']} registered {row['title']} ({ref}).", type="event_submitted")
                _email_admins(tx, user, facts)
            warn = ce.conflicts(tx.query, location=row["location"], starts_at=row["starts_at"],
                                ends_at=row["ends_at"], exclude_id=event_id)
    except ce.EventError as exc:
        if saved:
            uploads.event_image_path(saved).unlink(missing_ok=True)
        return _fail(exc)
    except Exception:
        if saved:
            uploads.event_image_path(saved).unlink(missing_ok=True)
        raise
    return jsonify(event=ce.owner_json(row, ce.campus_now().date()), conflicts=warn), 201


def _email_admins(tx, student: dict, facts: dict) -> None:
    import mailer

    admins = tx.query("SELECT id, name, email FROM users WHERE role = 'admin' AND status = 'active'")
    for a in admins:
        subject, text, html = tpl.event_admin_new(a["name"], student["name"], facts, _url("/admin/events"))
        mailer.queue_email(tx, to=a["email"], to_name=a["name"], subject=subject, text=text, html=html,
                           kind="event_submitted", user_id=a["id"])
    if admins:
        tx.after_commit(mailer.wake)


# ---------------------------------------------------------------- the student's own
@bp.get("/events/mine")
@require_role("customer")
def my_events():
    user = current_user()
    with transaction() as tx:
        ce.complete_past(tx)
    rows = query("SELECT * FROM campus_events WHERE user_id = %s ORDER BY starts_at DESC", (user["id"],))
    today = ce.campus_now().date()
    return jsonify([ce.owner_json(r, today) for r in rows])


@bp.post("/events/<event_id>/cancel")
@require_role("customer")
def cancel_mine(event_id: str):
    user = current_user()
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()[:500]
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM campus_events WHERE id = %s FOR UPDATE", (event_id,))
        # Someone else's registration looks exactly like a missing one.
        if not row or row["user_id"] != user["id"]:
            return error(404, "Registration not found.")
        now = utcnow()
        if row["status"] == "pending":
            tx.execute(
                """UPDATE campus_events SET status = 'cancelled', cancelled_by = %s, cancelled_at = %s,
                          cancel_reason = %s, updated_at = %s WHERE id = %s""",
                (user["id"], now, reason or None, now, event_id),
            )
            ce.record(tx, event_id, "cancelled", "pending", "cancelled", user, reason or "Cancelled by the student.")
            log_event(tx, "info", f"{user['name']} cancelled their registration {row['reference']}")
        elif row["status"] == "approved":
            if row["cancel_requested_at"]:
                return error(409, "You already asked to cancel this event. An administrator will confirm it.")
            if len(reason) < 5:
                return jsonify(error="Tell the administrators why you need to cancel this approved event.",
                               field="reason"), 400
            tx.execute(
                "UPDATE campus_events SET cancel_requested_at = %s, cancel_reason = %s, updated_at = %s WHERE id = %s",
                (now, reason, now, event_id),
            )
            ce.record(tx, event_id, "cancel_requested", "approved", "approved", user, reason)
            notify(tx, role="admin", title=f"Cancellation requested · {row['reference']}", href="/admin/events",
                   body=f"{user['name']} asked to cancel {row['title']}: {reason}", type="event_cancel_requested")
            log_event(tx, "info", f"{user['name']} asked to cancel the approved event {row['reference']}")
        else:
            return error(409, f"This registration is {row['status']} and can't be cancelled.")
        row = tx.query_one("SELECT * FROM campus_events WHERE id = %s", (event_id,))
    return jsonify(ce.owner_json(row, ce.campus_now().date()))


@bp.get("/events/<event_id>/image")
def event_image(event_id: str):
    row = query_one("SELECT user_id, status, image_path FROM campus_events WHERE id = %s", (event_id,))
    if not row or not row["image_path"]:
        return error(404, "Image not found.")
    public = row["status"] in ("approved", "completed")
    if not public:
        viewer = optional_user()
        if not viewer or (viewer["role"] != "admin" and viewer["id"] != row["user_id"]):
            return error(404, "Image not found.")
    try:
        path = uploads.event_image_path(row["image_path"])
    except uploads.UploadError:
        return error(404, "Image not found.")
    if not path.is_file():
        return error(404, "Image not found.")
    ext = row["image_path"].rsplit(".", 1)[-1]
    resp = send_file(path, mimetype=uploads.ALLOWED[ext][0], max_age=3600 if public else 0)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "public, max-age=3600" if public else "private, no-store"
    return resp


# ---------------------------------------------------------------- admin
def _admin_json(row: dict, today) -> dict:
    out = ce.owner_json(row, today)
    out["student"] = {
        "id": row["user_id"],
        "name": row["student_name"],
        "studentId": row.get("student_campus_id") or row.get("student_id_number") or "",
        "email": row["student_email"],
    }
    out["facultyCode"] = row["faculty"]
    out["reviewedBy"] = row.get("reviewer_name")
    out["cancelledAt"] = iso(row["cancelled_at"])
    out["completedAt"] = iso(row["completed_at"])
    return {k: v for k, v in out.items() if v is not None}


ADMIN_SELECT = """
    SELECT e.*, u.name AS student_name, u.email AS student_email, u.campus_id AS student_campus_id,
           u.id_number AS student_id_number, r.name AS reviewer_name
    FROM campus_events e
    JOIN users u ON u.id = e.user_id
    LEFT JOIN users r ON r.id = e.reviewed_by
"""


@bp.get("/admin/events")
@require_role("admin")
def admin_list():
    with transaction() as tx:
        ce.complete_past(tx)
    where, params = [], []
    status = (request.args.get("status") or "").strip().lower()
    if status and status != "all":
        if status not in ce.STATUSES and status != "cancel_requested":
            return error(400, "Unknown status.")
        if status == "cancel_requested":
            where.append("e.status = 'approved' AND e.cancel_requested_at IS NOT NULL")
        else:
            where.append("e.status = %s")
            params.append(status)
    kind = (request.args.get("type") or "").strip().lower()
    if kind:
        if kind not in ce.TYPES:
            return error(400, "type must be stall or movie.")
        where.append("e.event_type = %s")
        params.append(kind)
    text = (request.args.get("q") or "").strip()[:80]
    if text:
        like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(e.title LIKE %s OR e.reference LIKE %s OR e.location LIKE %s OR e.club_name LIKE %s "
                     "OR u.name LIKE %s OR u.campus_id LIKE %s)")
        params += [like] * 6
    sql = ADMIN_SELECT + (f" WHERE {' AND '.join(where)}" if where else "")
    sql += " ORDER BY (e.status = 'pending') DESC, e.starts_at ASC LIMIT 500"
    rows = query(sql, tuple(params))
    today = ce.campus_now().date()
    counts = {r["status"]: int(r["n"]) for r in query("SELECT status, COUNT(*) AS n FROM campus_events GROUP BY status")}
    counts["cancel_requested"] = int((query_one(
        "SELECT COUNT(*) AS n FROM campus_events WHERE status = 'approved' AND cancel_requested_at IS NOT NULL"
    ) or {}).get("n") or 0)
    items = []
    for r in rows:
        item = _admin_json(r, today)
        if r["status"] in ("pending", "approved"):
            item["conflicts"] = ce.conflicts(query, location=r["location"], starts_at=r["starts_at"],
                                             ends_at=r["ends_at"], exclude_id=r["id"])
        items.append(item)
    return jsonify(items=items, counts=counts)


def _history(q, event_id: str | None = None, limit: int = 100) -> list[dict]:
    rows = q(
        """SELECT h.*, u.name AS actor_name, e.reference, e.title, e.event_type
           FROM campus_event_history h
           JOIN campus_events e ON e.id = h.event_id
           LEFT JOIN users u ON u.id = h.actor_id
           """ + ("WHERE h.event_id = %s " if event_id else "") + "ORDER BY h.id DESC LIMIT %s",
        ((event_id, limit) if event_id else (limit,)),
    )
    return [
        {"id": str(r["id"]), "eventId": r["event_id"], "reference": r["reference"], "title": r["title"],
         "type": r["event_type"], "action": r["action"], "fromStatus": r["from_status"], "toStatus": r["to_status"],
         "actor": r["actor_name"] or ("J Eats" if r["actor_role"] == "system" else "Unknown"),
         "actorRole": r["actor_role"], "note": r["note"], "at": iso(r["created_at"])}
        for r in rows
    ]


@bp.get("/admin/events/history")
@require_role("admin")
def admin_history():
    try:
        limit = max(1, min(500, int(request.args.get("limit", 100))))
    except ValueError:
        limit = 100
    return jsonify(_history(query, limit=limit))


@bp.get("/admin/events/<event_id>")
@require_role("admin")
def admin_detail(event_id: str):
    row = query_one(ADMIN_SELECT + " WHERE e.id = %s", (event_id,))
    if not row:
        return error(404, "Registration not found.")
    out = _admin_json(row, ce.campus_now().date())
    out["history"] = _history(query, event_id)
    out["conflicts"] = ce.conflicts(query, location=row["location"], starts_at=row["starts_at"],
                                    ends_at=row["ends_at"], exclude_id=row["id"])
    out["facultyName"] = faculty_label(row["faculty"]) or row["faculty"]
    return jsonify(out)


def _locked(tx, event_id: str):
    return tx.query_one("SELECT * FROM campus_events WHERE id = %s FOR UPDATE", (event_id,))


def _student(tx, row: dict) -> dict:
    return tx.query_one("SELECT id, name, email, role FROM users WHERE id = %s", (row["user_id"],))


def _done(event_id: str):
    row = query_one(ADMIN_SELECT + " WHERE e.id = %s", (event_id,))
    out = _admin_json(row, ce.campus_now().date())
    out["history"] = _history(query, event_id)
    return jsonify(out)


@bp.post("/admin/events/<event_id>/approve")
@require_role("admin")
def approve(event_id: str):
    admin = current_user()
    with transaction() as tx:
        row = _locked(tx, event_id)
        if not row:
            return error(404, "Registration not found.")
        if row["status"] != "pending":
            return error(409, f"This registration is already {row['status']}.")
        if row["starts_at"] <= ce.campus_now():
            return error(409, "This event's start time has passed, so it can't be approved. Reject it instead.")
        now = utcnow()
        tx.execute(
            """UPDATE campus_events SET status = 'approved', reviewed_by = %s, reviewed_at = %s,
                      rejection_reason = NULL, updated_at = %s WHERE id = %s""",
            (admin["id"], now, now, event_id),
        )
        ce.record(tx, event_id, "approved", "pending", "approved", admin)
        log_event(tx, "ok", f"{admin['name']} approved the event {row['title']} ({row['reference']})")
        student = _student(tx, row)
        ce.send_email(tx, row, "event_approved",
                      tpl.event_approved(student["name"], ce.email_facts(row), _url("/customer/stalls")), student)
        notify(tx, user_id=row["user_id"], title=f"Approved · {row['title']}",
               body="Your event is now listed on Campus Events.", href="/customer/my-events", type="event_approved")
    return _done(event_id)


@bp.post("/admin/events/<event_id>/reject")
@require_role("admin")
def reject(event_id: str):
    admin = current_user()
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()
    if len(reason) < 5:
        return jsonify(error="Give the student a reason for the rejection (at least 5 characters).", field="reason"), 400
    reason = reason[:500]
    with transaction() as tx:
        row = _locked(tx, event_id)
        if not row:
            return error(404, "Registration not found.")
        if row["status"] != "pending":
            return error(409, f"This registration is already {row['status']}.")
        now = utcnow()
        tx.execute(
            """UPDATE campus_events SET status = 'rejected', reviewed_by = %s, reviewed_at = %s,
                      rejection_reason = %s, updated_at = %s WHERE id = %s""",
            (admin["id"], now, reason, now, event_id),
        )
        ce.record(tx, event_id, "rejected", "pending", "rejected", admin, reason)
        log_event(tx, "info", f"{admin['name']} rejected the event {row['title']} ({row['reference']}): {reason}")
        student = _student(tx, row)
        ce.send_email(tx, row, "event_rejected",
                      tpl.event_rejected(student["name"], ce.email_facts(row), reason, _url("/customer/my-events")),
                      student)
        notify(tx, user_id=row["user_id"], title=f"Not approved · {row['title']}", body=reason,
               href="/customer/my-events", type="event_rejected")
    return _done(event_id)


@bp.post("/admin/events/<event_id>/cancel")
@require_role("admin")
def admin_cancel(event_id: str):
    admin = current_user()
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()
    with transaction() as tx:
        row = _locked(tx, event_id)
        if not row:
            return error(404, "Registration not found.")
        if row["status"] != "approved":
            return error(409, f"Only approved events can be cancelled here (this one is {row['status']}).")
        reason = (reason or row["cancel_reason"] or "").strip()[:500]
        if len(reason) < 5:
            return jsonify(error="Give a reason for cancelling this event.", field="reason"), 400
        now = utcnow()
        tx.execute(
            """UPDATE campus_events SET status = 'cancelled', cancelled_by = %s, cancelled_at = %s,
                      cancel_reason = %s, updated_at = %s WHERE id = %s""",
            (admin["id"], now, reason, now, event_id),
        )
        ce.record(tx, event_id, "cancelled", "approved", "cancelled", admin, reason)
        log_event(tx, "info", f"{admin['name']} cancelled the approved event {row['title']} ({row['reference']})")
        student = _student(tx, row)
        ce.send_email(tx, row, "event_cancelled",
                      tpl.event_cancelled(student["name"], ce.email_facts(row), reason, _url("/customer/my-events")),
                      student)
        notify(tx, user_id=row["user_id"], title=f"Cancelled · {row['title']}", body=reason,
               href="/customer/my-events", type="event_cancelled")
    return _done(event_id)


@bp.post("/admin/events/<event_id>/keep")
@require_role("admin")
def keep(event_id: str):
    admin = current_user()
    note = str((request.get_json(silent=True) or {}).get("note") or "").strip()[:500]
    with transaction() as tx:
        row = _locked(tx, event_id)
        if not row:
            return error(404, "Registration not found.")
        if row["status"] != "approved" or not row["cancel_requested_at"]:
            return error(409, "There is no cancellation request to decline.")
        now = utcnow()
        tx.execute(
            "UPDATE campus_events SET cancel_requested_at = NULL, cancel_reason = NULL, updated_at = %s WHERE id = %s",
            (now, event_id),
        )
        ce.record(tx, event_id, "cancel_declined", "approved", "approved", admin, note or None)
        notify(tx, user_id=row["user_id"], title=f"Cancellation declined · {row['title']}",
               body=note or "An administrator kept your event on the schedule.", href="/customer/my-events",
               type="event_approved")
    return _done(event_id)
