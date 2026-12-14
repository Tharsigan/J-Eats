"""Admin: review customer, rider and cafeteria applications.

GET  /api/admin/approvals              -> every application, pending first; emailVerified says whether
                                          the applicant confirmed their email (approval needs it)
POST /api/admin/approvals/<id>         {status: "approved" | "rejected"}
POST /api/admin/approvals/bulk         {ids: [...]} -> approves the eligible ones, skips the rest
POST /api/admin/approvals/<id>/resend-verification -> a new confirmation email to an unverified applicant
GET  /api/admin/documents/<doc_id>     -> the uploaded file (admins only)
GET  /api/admin/users                  -> every account (no password hashes)
POST /api/admin/users/<id>/status      {status: "active" | "suspended"}
"""
import uuid
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request, send_file

import mailer
import notifier
import uploads
from auth import current_user, require_role, revoke_tokens
from sessions import require_recent_auth
from common import notify
from db import query, query_one, transaction
from email_links import send_verification
from faculties import FACULTIES
from listing import limit_sql, list_response, local_text, paging, period
from serializers import iso, user_json

bp = Blueprint("admin", __name__)


def _error(status: int, message: str):
    return jsonify(error=message), status


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:24]}"


APPLICATION_SQL = """
    SELECT a.id, a.user_id, a.role, a.extra, a.verification_status, a.submitted_at,
           u.name, u.email, u.customer_sub_role, u.faculty, u.id_number, u.email_verified_at
    FROM verification_applications a
    JOIN users u ON u.id = a.user_id
"""
# Admins see every application, but can approve one only once the applicant has confirmed their email.
NOT_VERIFIED = "This applicant has not confirmed their email yet. Resend the confirmation email, then approve once they confirm."
BULK_MAX = 200
RESEND_GAP = timedelta(minutes=2)


def _documents(app_ids: list[str]) -> dict[str, list[dict]]:
    by_app: dict[str, list[dict]] = {i: [] for i in app_ids}
    if not app_ids:
        return by_app
    marks = ", ".join(["%s"] * len(app_ids))
    rows = query(
        f"SELECT id, application_id, name, kind, file_url FROM verification_documents "
        f"WHERE application_id IN ({marks}) ORDER BY id",
        tuple(app_ids),
    )
    for d in rows:
        stored = bool(d["file_url"]) and bool(uploads.STORED_NAME.match(d["file_url"] or ""))
        by_app[d["application_id"]].append(
            {
                "name": d["name"],
                "kind": d["kind"],
                # A path on this API, fetched with the admin's token (not a public link).
                "url": f"/admin/documents/{d['id']}" if stored else "",
                **({"contentType": uploads.content_type(d["file_url"])} if stored else {}),
            }
        )
    return by_app


def _application_json(row: dict, docs: list[dict]) -> dict:
    out = {
        "id": row["id"],
        "userId": row["user_id"],
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
        "customerSubRole": row["customer_sub_role"],
        "faculty": row.get("faculty"),
        "idNumber": row["id_number"],
        "emailVerified": row.get("email_verified_at") is not None,
        "extra": row["extra"],
        "documents": docs,
        "verificationStatus": row["verification_status"],
        "submittedAt": iso(row["submitted_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}


@bp.get("/admin/approvals")
@require_role("admin")
def list_approvals():
    rows = query(
        APPLICATION_SQL
        + " ORDER BY (a.verification_status = 'pending') DESC, a.submitted_at DESC, a.id"
    )
    docs = _documents([r["id"] for r in rows])
    return jsonify([_application_json(r, docs[r["id"]]) for r in rows])


class _Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _decide(tx, row: dict, status: str, admin: dict, now: datetime, via: str = "") -> None:
    """Approve or reject one locked application row. Raises _Refused when it can't be done."""
    if row["verification_status"] != "pending":
        raise _Refused(409, f"This application was already {row['verification_status']}.")
    if status == "approved" and row["email_verified_at"] is None:
        raise _Refused(409, NOT_VERIFIED)
    user = tx.query_one("SELECT * FROM users WHERE id = %s FOR UPDATE", (row["user_id"],))
    if user["role"] != row["role"]:
        raise _Refused(409, "This application no longer matches the account's role.")

    tx.execute("UPDATE verification_applications SET verification_status = %s WHERE id = %s", (status, row["id"]))
    tx.execute("UPDATE users SET verification_status = %s WHERE id = %s", (status, user["id"]))

    if status == "approved":
        if user["role"] in ("customer", "courier"):
            # Same as the demo: approved customers and riders get an empty wallet.
            tx.execute("INSERT IGNORE INTO wallets (user_id, balance) VALUES (%s, 0)", (user["id"],))
        if user["role"] == "cafeteria" and not user["vendor_id"]:
            # An approved cafeteria gets its own vendor listing.
            vendor_id = _id("v")
            extra = row["extra"] or ""
            location = "" if extra.startswith("Owner:") else extra
            tx.execute(
                """INSERT INTO vendors (id, name, location, distance_km, open_now, opens_at, closes_at, queue_length)
                   VALUES (%s, %s, %s, 0.50, TRUE, '6:00 AM', '8:00 PM', 0)""",
                (vendor_id, user["name"][:120], (location or "University campus")[:160]),
            )
            tx.execute("UPDATE users SET vendor_id = %s WHERE id = %s", (vendor_id, user["id"]))

    approved = status == "approved"
    notify(
        tx, user_id=user["id"], type="account_approved" if approved else "account_rejected",
        title="Account approved" if approved else "Verification rejected",
        body="Welcome to J Eats! You can now sign in." if approved else "Your documents could not be verified.",
    )
    notifier.email_account_decision(tx, user, approved)
    label = "rider" if row["role"] == "courier" else row["role"]
    _log(tx, "ok" if approved else "warn",
         f"Admin {status} {label} application: {row['name']} (by {admin['email']}{via})", now)
    row["verification_status"] = status


def _log(tx, level: str, message: str, now: datetime) -> None:
    tx.execute(
        "INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, %s, %s, %s)",
        (_id("log"), level, message[:1000], now),
    )


@bp.post("/admin/approvals/bulk")
@require_role("admin")
def bulk_approve():
    """Approve many applications at once. Only pending ones from confirmed emails are approved;
    every other id is listed in `skipped` with the reason. One audit log line records the action."""
    ids = (request.get_json(silent=True) or {}).get("ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
        return _error(400, "Send the application ids to approve.")
    ids = list(dict.fromkeys(ids))
    if len(ids) > BULK_MAX:
        return _error(400, f"Approve at most {BULK_MAX} applications at a time.")
    admin = current_user()
    now = _utcnow()
    approved: list[dict] = []
    skipped: list[dict] = []
    with transaction() as tx:
        marks = ", ".join(["%s"] * len(ids))
        rows = {r["id"]: r for r in tx.query(APPLICATION_SQL + f" WHERE a.id IN ({marks}) ORDER BY a.id FOR UPDATE", tuple(ids))}
        for app_id in ids:
            row = rows.get(app_id)
            if not row:
                skipped.append({"id": app_id, "reason": "Application not found."})
                continue
            try:
                _decide(tx, row, "approved", admin, now, via=", bulk")
                approved.append(row)
            except _Refused as exc:
                skipped.append({"id": app_id, "name": row["name"], "reason": exc.message})
        if approved:
            names = ", ".join(r["name"] for r in approved[:20]) + (f" and {len(approved) - 20} more" if len(approved) > 20 else "")
            _log(tx, "ok", f"Admin bulk-approved {len(approved)} of {len(ids)} applications (by {admin['email']}): {names}", now)
    mailer.wake()
    docs = _documents([r["id"] for r in approved])
    return jsonify(
        approved=[_application_json(r, docs[r["id"]]) for r in approved],
        skipped=skipped,
    )


@bp.post("/admin/approvals/<app_id>")
@require_role("admin")
def review_application(app_id: str):
    status = (request.get_json(silent=True) or {}).get("status")
    if status not in ("approved", "rejected"):
        return _error(400, 'Status must be "approved" or "rejected".')
    admin = current_user()
    now = _utcnow()

    # Everything below runs on one connection and commits once, or not at all.
    with transaction() as tx:
        row = tx.query_one(APPLICATION_SQL + " WHERE a.id = %s FOR UPDATE", (app_id,))
        if not row:
            return _error(404, "Application not found.")
        try:
            _decide(tx, row, status, admin, now)
        except _Refused as exc:
            return _error(exc.status, exc.message)

    docs = _documents([app_id])
    return jsonify(_application_json(row, docs[app_id]))


@bp.post("/admin/approvals/<app_id>/resend-verification")
@require_role("admin")
def resend_applicant_verification(app_id: str):
    admin = current_user()
    now = _utcnow()
    with transaction() as tx:
        row = tx.query_one(APPLICATION_SQL + " WHERE a.id = %s", (app_id,))
        if not row:
            return _error(404, "Application not found.")
        user = tx.query_one("SELECT * FROM users WHERE id = %s FOR UPDATE", (row["user_id"],))
        if user["email_verified_at"] is not None:
            return _error(409, "This applicant has already confirmed their email.")
        if row["verification_status"] != "pending" or user["verification_status"] != "pending":
            return _error(409, f"This application was already {row['verification_status']}.")
        if user["status"] != "active":
            return _error(409, "This account is suspended.")
        last = tx.query_one("SELECT MAX(created_at) AS at FROM email_verifications WHERE user_id = %s", (user["id"],))
        if last and last["at"] and now - last["at"] < RESEND_GAP:
            return _error(429, "A confirmation email was sent a moment ago. Please wait a couple of minutes.")
        send_verification(tx, user["id"], user["name"], user["email"], now)
        _log(tx, "info", f"Admin resent the confirmation email to {user['email']} (by {admin['email']})", now)
    mailer.wake()
    return jsonify(ok=True, email=user["email"])


@bp.get("/admin/documents/<int:doc_id>")
@require_role("admin")
def download_document(doc_id: int):
    doc = query_one("SELECT name, file_url FROM verification_documents WHERE id = %s", (doc_id,))
    if not doc or not doc["file_url"]:
        return _error(404, "Document not found.")
    try:
        path = uploads.resolve(doc["file_url"])
    except uploads.UploadError:
        return _error(404, "Document not found.")
    if not path.is_file():
        return _error(404, "The document file is missing on the server.")
    # Campus Shield E4: verification docs are private; PDF always as attachment.
    ctype = uploads.content_type(doc["file_url"])
    as_attachment = not ctype.startswith("image/")
    resp = send_file(
        path,
        mimetype=ctype,
        as_attachment=as_attachment,
        download_name=doc["name"],
        max_age=0,
    )
    resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    return resp


# ---------------------------------------------------------------- users
@bp.get("/admin/users")
@require_role("admin")
def list_users():
    """Every account, oldest first. Filters: role, status, verification, customerSubRole,
    faculty (a code, or "none" for students without one), date joined; paging; ?format=csv."""
    args = request.args
    cond, params = period("all").where("created_at")
    for name, col, allowed in (("role", "role", ("customer", "courier", "cafeteria", "admin")),
                               ("status", "status", ("active", "suspended")),
                               ("verification", "verification_status", ("pending", "approved", "rejected"))):
        if args.get(name) in allowed:
            cond += f" AND {col} = %s"
            params += (args[name],)
    if args.get("customerSubRole") in ("student", "academic", "non-academic"):
        cond += " AND customer_sub_role = %s"
        params += (args["customerSubRole"],)
    faculty = args.get("faculty")
    if faculty == "none":
        cond += " AND role = 'customer' AND customer_sub_role = 'student' AND faculty IS NULL"
    elif faculty in FACULTIES:
        cond += " AND faculty = %s"
        params += (faculty,)
    limit, offset = paging()
    total = query_one(f"SELECT COUNT(*) AS n FROM users WHERE {cond}", params)["n"]
    page, page_params = limit_sql(limit, offset)
    rows = query(f"SELECT * FROM users WHERE {cond} ORDER BY created_at, id{page}", (*params, *page_params))
    return list_response([_admin_user_json(r) for r in rows], total, limit, offset, filename="users", columns=USER_CSV,
                         csv_rows=[{**r, "joined": local_text(r["created_at"]),
                                   "faculty": FACULTIES.get(r.get("faculty") or "", r.get("faculty"))} for r in rows])


def _admin_user_json(row: dict) -> dict:
    """user_json plus what only admins need: whether the email was confirmed."""
    return {**user_json(row), "emailVerified": row.get("email_verified_at") is not None}


USER_CSV = [("id", "Id"), ("name", "Name"), ("email", "Email"), ("phone", "Phone"), ("role", "Role"),
            ("customer_sub_role", "Customer type"), ("faculty", "Faculty"), ("campus_id", "Campus id"), ("verification_status", "Verification"),
            ("status", "Account"), ("vendor_id", "Cafeteria"), ("joined", "Joined (campus time)")]


@bp.post("/admin/users/<user_id>/status")
@require_role("admin")
@require_recent_auth  # Campus Shield: password again for this sensitive action
def set_user_status(user_id: str):
    status = (request.get_json(silent=True) or {}).get("status")
    if status not in ("active", "suspended"):
        return _error(400, 'Status must be "active" or "suspended".')
    admin = current_user()
    with transaction() as tx:
        user = tx.query_one("SELECT * FROM users WHERE id = %s FOR UPDATE", (user_id,))
        if not user:
            return _error(404, "User not found.")
        if user["role"] == "admin":
            return _error(403, "Administrator accounts cannot be suspended here.")
        if user["status"] != status:
            tx.execute("UPDATE users SET status = %s WHERE id = %s", (status, user_id))
            if status == "suspended":
                revoke_tokens(tx, user_id, reason="suspended")  # their open sessions end now, and stay ended if reactivated
            verb = "suspended" if status == "suspended" else "reactivated"
            tx.execute(
                "INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, %s, %s, %s)",
                (
                    _id("log"),
                    "warn" if status == "suspended" else "ok",
                    f"Admin {verb} {user['name']} ({user['role']}) (by {admin['email']})",
                    _utcnow(),
                ),
            )
        user = tx.query_one("SELECT * FROM users WHERE id = %s", (user_id,))
    return jsonify(user_json(user))
