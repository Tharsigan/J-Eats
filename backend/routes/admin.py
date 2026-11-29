"""Admin: review customer, rider and cafeteria applications.

GET  /api/admin/approvals              -> every application whose applicant confirmed their email, pending first
POST /api/admin/approvals/<id>         {status: "approved" | "rejected"}
GET  /api/admin/documents/<doc_id>     -> the uploaded file (admins only)
GET  /api/admin/users                  -> every account (no password hashes)
POST /api/admin/users/<id>/status      {status: "active" | "suspended"}
"""
import uuid
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request, send_file

import notifier
import uploads
from auth import current_user, require_role, revoke_tokens
from common import notify
from db import query, query_one, transaction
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
           u.name, u.email, u.customer_sub_role, u.id_number
    FROM verification_applications a
    JOIN users u ON u.id = a.user_id
"""
# Applications only reach admins once the applicant has confirmed their email.
VERIFIED_EMAIL = " u.email_verified_at IS NOT NULL "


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
        "idNumber": row["id_number"],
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
        + " WHERE" + VERIFIED_EMAIL
        + " ORDER BY (a.verification_status = 'pending') DESC, a.submitted_at DESC, a.id"
    )
    docs = _documents([r["id"] for r in rows])
    return jsonify([_application_json(r, docs[r["id"]]) for r in rows])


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
        row = tx.query_one(
            APPLICATION_SQL + " WHERE a.id = %s AND" + VERIFIED_EMAIL + "FOR UPDATE",
            (app_id,),
        )
        if not row:
            return _error(404, "Application not found.")
        if row["verification_status"] != "pending":
            return _error(409, f"This application was already {row['verification_status']}.")
        user = tx.query_one("SELECT * FROM users WHERE id = %s FOR UPDATE", (row["user_id"],))
        if user["role"] != row["role"]:
            return _error(409, "This application no longer matches the account's role.")

        tx.execute(
            "UPDATE verification_applications SET verification_status = %s WHERE id = %s",
            (status, app_id),
        )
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
                    """INSERT INTO vendors (id, name, location, distance_km, open_now, closes_at, queue_length)
                       VALUES (%s, %s, %s, 0.50, TRUE, '6:00 PM', 0)""",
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
        tx.execute(
            "INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, %s, %s, %s)",
            (
                _id("log"),
                "ok" if status == "approved" else "warn",
                f"Admin {status} {label} application: {row['name']} (by {admin['email']})",
                now,
            ),
        )
        row["verification_status"] = status

    docs = _documents([app_id])
    return jsonify(_application_json(row, docs[app_id]))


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
    resp = send_file(
        path,
        mimetype=uploads.content_type(doc["file_url"]),
        as_attachment=False,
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
    """Every account, oldest first. Filters: role, status, verification, date joined; paging; ?format=csv."""
    args = request.args
    cond, params = period("all").where("created_at")
    for name, col, allowed in (("role", "role", ("customer", "courier", "cafeteria", "admin")),
                               ("status", "status", ("active", "suspended")),
                               ("verification", "verification_status", ("pending", "approved", "rejected"))):
        if args.get(name) in allowed:
            cond += f" AND {col} = %s"
            params += (args[name],)
    limit, offset = paging()
    total = query_one(f"SELECT COUNT(*) AS n FROM users WHERE {cond}", params)["n"]
    page, page_params = limit_sql(limit, offset)
    rows = query(f"SELECT * FROM users WHERE {cond} ORDER BY created_at, id{page}", (*params, *page_params))
    return list_response([user_json(r) for r in rows], total, limit, offset, filename="users", columns=USER_CSV,
                         csv_rows=[{**r, "joined": local_text(r["created_at"])} for r in rows])


USER_CSV = [("id", "Id"), ("name", "Name"), ("email", "Email"), ("phone", "Phone"), ("role", "Role"),
            ("customer_sub_role", "Customer type"), ("campus_id", "Campus id"), ("verification_status", "Verification"),
            ("status", "Account"), ("vendor_id", "Cafeteria"), ("joined", "Joined (campus time)")]


@bp.post("/admin/users/<user_id>/status")
@require_role("admin")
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
                revoke_tokens(tx, user_id)  # their open sessions end now, and stay ended if reactivated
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
