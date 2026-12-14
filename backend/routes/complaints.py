"""Customer complaints, J Eats support's answers and complaint refunds (complaints.py).

Customers (their own orders only):
POST /api/orders/<id>/complaints          {category, description, requestedAmount?}  -> 201 complaint
GET  /api/complaints/mine                 my complaints, newest first
GET  /api/complaints/<id>                 one complaint with its history and evidence (mine, or any for admins)
POST /api/complaints/<id>/messages        {body}  add to the conversation (admins: {body, internal?})
POST /api/complaints/<id>/evidence        multipart `file` (PDF, JPG, PNG or WebP; up to 3 per complaint)
GET  /api/complaints/<id>/evidence/<n>    the file (the customer who sent it, or an admin)
GET  /api/me/refunds                      every refund on my orders (cancellations and complaints)

Admins:
GET  /api/admin/complaints?status=&category=   + date filters, paging and ?format=csv (listing.py)
POST /api/admin/complaints/<id>/investigate    {note?}
POST /api/admin/complaints/<id>/resolve        {response, fault, refundAmount?}  fault: cafeteria|rider|customer|none.
                                               A refund needs fault=cafeteria and a delivered order; at most the
                                               food paid less earlier refunds; to the customer's wallet, from the
                                               cafeteria's J Eats balance.
POST /api/admin/complaints/<id>/reject         {response}  the reason is required and shown to the customer

Cafeterias:
GET  /api/cafeteria/complaints            complaints about my orders (no customer contact details)
"""
from flask import Blueprint, jsonify, request, send_file

import complaints as c
import finance
import uploads
from auth import current_user, require_auth, require_role
from sessions import require_recent_auth
from common import error, log_event, notify, short_name, utcnow
from db import query, query_one, transaction
from listing import limit_sql, list_response, paging, period

bp = Blueprint("complaints", __name__)

_SQL = """SELECT c.*, u.name AS customer_name, v.name AS vendor_name FROM complaints c
          JOIN users u ON u.id = c.customer_id JOIN vendors v ON v.id = c.vendor_id"""


def _err(exc: c.ComplaintError):
    return error(exc.status, str(exc))


def _text(body: dict, key: str, low: int, high: int, what: str) -> tuple[str | None, object]:
    value = str(body.get(key) or "").strip()
    if len(value) < low:
        return None, error(400, f"{what} needs at least {low} characters.")
    if len(value) > high:
        return None, error(400, f"{what} can be up to {high:,} characters.")
    return value, None


def _detail(q, row: dict, *, for_admin: bool) -> dict:
    events = q("SELECT * FROM complaint_events WHERE complaint_id = %s ORDER BY id", (row["id"],))
    evidence = q("SELECT id, file_name, created_at FROM complaint_evidence WHERE complaint_id = %s ORDER BY id", (row["id"],))
    cap = None
    if for_admin:
        order = query_one("SELECT * FROM orders WHERE id = %s", (row["order_id"],))
        cap = c.refundable(query_one, order) if order and row["status"] in c.OPEN else None
    return c.json_of(row, events=events, evidence=evidence, for_admin=for_admin, order_cap=cap)


def _mine_or_admin(complaint_id: str):
    user = current_user()
    row = query_one(_SQL + " WHERE c.id = %s", (complaint_id,))
    if not row or (user["role"] != "admin" and row["customer_id"] != user["id"]):
        return None, user
    return row, user


# ---------------------------------------------------------------- customers
@bp.post("/orders/<order_id>/complaints")
@require_role("customer")
def open_complaint(order_id: str):
    user = current_user()
    import security
    blocked = security.consume(
        ("complaint_user", user["id"]),
        message="Too many complaints in a short time. Please wait and try again.",
        actor_id=user["id"], actor_role="customer", target_type="order", target_id=order_id,
    )
    if blocked:
        return blocked
    body = request.get_json(silent=True) or {}
    description, bad = _text(body, "description", 10, 2000, "The description")
    if bad:
        return bad
    requested = None
    if body.get("requestedAmount") not in (None, "", 0):
        requested = finance.parse_amount(body.get("requestedAmount"))
        if requested is None or requested <= 0:
            return error(400, "The refund you ask for must be a positive amount in rupees.")
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s AND customer_id = %s FOR UPDATE", (order_id, user["id"]))
        if not order:
            return error(404, "Order not found.")
        try:
            cid = c.create(tx, order, user, str(body.get("category") or ""), description, requested)
        except c.ComplaintError as exc:
            return _err(exc)
        log_event(tx, "info", f"{short_name(user['name'])} opened complaint {cid} on {order_id}")
        row = tx.query_one(_SQL + " WHERE c.id = %s", (cid,))
        out = c.json_of(row, events=tx.query("SELECT * FROM complaint_events WHERE complaint_id = %s ORDER BY id", (cid,)),
                        evidence=[])
    return jsonify(out), 201


@bp.get("/complaints/mine")
@require_role("customer")
def my_complaints():
    rows = query(_SQL + " WHERE c.customer_id = %s ORDER BY c.seq DESC LIMIT 200", (current_user()["id"],))
    return jsonify([c.json_of(r) for r in rows])


@bp.get("/complaints/<complaint_id>")
@require_role("customer", "admin")
def get_complaint(complaint_id: str):
    row, user = _mine_or_admin(complaint_id)
    if not row:
        return error(404, "Complaint not found.")
    return jsonify(_detail(query, row, for_admin=user["role"] == "admin"))


@bp.post("/complaints/<complaint_id>/messages")
@require_role("customer", "admin")
def add_message(complaint_id: str):
    user = current_user()
    body = request.get_json(silent=True) or {}
    text, bad = _text(body, "body", 1, 2000, "The message")
    if bad:
        return bad
    internal = user["role"] == "admin" and bool(body.get("internal"))
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM complaints WHERE id = %s FOR UPDATE", (complaint_id,))
        if not row or (user["role"] != "admin" and row["customer_id"] != user["id"]):
            return error(404, "Complaint not found.")
        if row["status"] not in c.OPEN:
            return error(409, "This complaint is closed. Open a new one if something else went wrong.")
        c.event(tx, complaint_id, user, "message", body=text, internal=internal)
        tx.execute("UPDATE complaints SET updated_at = %s WHERE id = %s", (utcnow(), complaint_id))
        if user["role"] == "admin" and not internal:
            notify(tx, user_id=row["customer_id"], title=f"Reply from J Eats support · {row['order_id']}",
                   body=text[:200], href="/customer/orders", type="complaint_update")
        elif user["role"] != "admin":
            notify(tx, role="admin", title=f"Customer replied · {row['order_id']}", body=text[:200],
                   href="/admin/complaints", type="complaint_message")
        full = tx.query_one(_SQL + " WHERE c.id = %s", (complaint_id,))
        out = _detail(tx.query, full, for_admin=user["role"] == "admin")
    return jsonify(out)


@bp.post("/complaints/<complaint_id>/evidence")
@require_role("customer")
def add_evidence(complaint_id: str):
    user = current_user()
    import security
    blocked = security.consume(
        ("upload_user", user["id"]),
        message="Too many file uploads. Please wait a moment.",
        actor_id=user["id"], actor_role="customer", target_type="complaint", target_id=complaint_id,
    )
    if blocked:
        return blocked
    try:
        upload = uploads.read_upload(request.files.get("file"), "complaint evidence")
    except uploads.UploadError as exc:
        return error(400, str(exc))
    if not upload:
        return error(400, "Attach a photo or PDF.")
    saved = None
    try:
        with transaction() as tx:
            row = tx.query_one("SELECT * FROM complaints WHERE id = %s AND customer_id = %s FOR UPDATE",
                               (complaint_id, user["id"]))
            if not row:
                return error(404, "Complaint not found.")
            if row["status"] not in c.OPEN:
                return error(409, "This complaint is closed.")
            n = tx.query_one("SELECT COUNT(*) AS n FROM complaint_evidence WHERE complaint_id = %s", (complaint_id,))["n"]
            if n >= c.MAX_EVIDENCE:
                return error(409, f"A complaint can have up to {c.MAX_EVIDENCE} files.")
            saved = uploads.save(upload)
            tx.execute("""INSERT INTO complaint_evidence (complaint_id, uploaded_by, file_path, file_name, created_at)
                          VALUES (%s, %s, %s, %s, %s)""", (complaint_id, user["id"], saved, upload.display_name, utcnow()))
            c.event(tx, complaint_id, user, "evidence", body=upload.display_name)
            tx.execute("UPDATE complaints SET updated_at = %s WHERE id = %s", (utcnow(), complaint_id))
            full = tx.query_one(_SQL + " WHERE c.id = %s", (complaint_id,))
            out = _detail(tx.query, full, for_admin=False)
    except Exception:
        if saved:
            uploads.remove([saved])  # the row was not saved: don't leave the file behind
        raise
    return jsonify(out), 201


@bp.get("/complaints/<complaint_id>/evidence/<int:evidence_id>")
@require_role("customer", "admin")
def get_evidence(complaint_id: str, evidence_id: int):
    row, _user = _mine_or_admin(complaint_id)
    if not row:
        return error(404, "Complaint not found.")
    ev = query_one("SELECT * FROM complaint_evidence WHERE id = %s AND complaint_id = %s", (evidence_id, complaint_id))
    if not ev:
        return error(404, "File not found.")
    try:
        path = uploads.resolve(ev["file_path"])
    except uploads.UploadError:
        return error(404, "File not found.")
    if not path.is_file():
        return error(404, "The file is missing on the server.")
    # Campus Shield E4: PDFs always download (never inline); images may display with nosniff.
    ctype = uploads.content_type(ev["file_path"])
    as_attachment = not ctype.startswith("image/")
    resp = send_file(path, mimetype=ctype, as_attachment=as_attachment,
                     download_name=ev["file_name"], max_age=0)
    resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    resp.headers["Content-Disposition"] = resp.headers.get("Content-Disposition") or (
        f'{"attachment" if as_attachment else "inline"}; filename="{ev["file_name"]}"'
    )
    return resp


@bp.get("/me/refunds")
@require_role("customer")
def my_refunds():
    from settlement import refund_json

    rows = query("SELECT * FROM refunds WHERE customer_id = %s ORDER BY seq DESC LIMIT 200", (current_user()["id"],))
    out = []
    for r in rows:
        item = {**refund_json(r), "orderId": r["order_id"], "kind": r.get("kind", "cancellation")}
        if r.get("complaint_id"):
            item["complaintId"] = r["complaint_id"]
        out.append(item)
    return jsonify(out)


# ---------------------------------------------------------------- admins
COLUMNS = [("id", "Complaint"), ("orderId", "Order"), ("createdAt", "Opened"), ("customerName", "Customer"),
           ("vendorName", "Cafeteria"), ("categoryLabel", "Category"), ("status", "Status"), ("fault", "Fault"),
           ("refundAmount", "Refund (Rs)"), ("resolvedAt", "Closed"), ("response", "Response")]


@bp.get("/admin/complaints")
@require_role("admin")
def admin_list():
    args = request.args
    cond, params = period("all").where("c.created_at")
    params = list(params)
    if args.get("status") in c.STATUSES:
        cond += " AND c.status = %s"
        params.append(args["status"])
    elif args.get("status") == "active":
        cond += " AND c.status IN ('open', 'investigating')"
    if args.get("category") in c.CATEGORIES:
        cond += " AND c.category = %s"
        params.append(args["category"])
    limit, offset = paging()
    total = query_one(f"SELECT COUNT(*) AS n FROM complaints c WHERE {cond}", tuple(params))["n"] if limit or offset else None
    page, page_params = limit_sql(limit, offset)
    rows = query(_SQL + f" WHERE {cond} ORDER BY c.status IN ('open', 'investigating') DESC, c.seq DESC{page}",
                 (*params, *page_params))
    items = [c.json_of(r, for_admin=True) for r in rows]
    return list_response(items, total, limit, offset, columns=COLUMNS, filename="complaints")


def _admin_action(complaint_id: str, fn):
    admin = current_user()
    with transaction() as tx:
        peek = tx.query_one("SELECT order_id FROM complaints WHERE id = %s", (complaint_id,))
        if not peek:
            return error(404, "Complaint not found.")
        # Order first, then the complaint: the lock order every money change on an order uses.
        order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (peek["order_id"],))
        row = tx.query_one("SELECT * FROM complaints WHERE id = %s FOR UPDATE", (complaint_id,))
        try:
            fn(tx, row, order, admin)
        except c.ComplaintError as exc:
            return _err(exc)
        full = tx.query_one(_SQL + " WHERE c.id = %s", (complaint_id,))
        out = _detail(tx.query, full, for_admin=True)
    return jsonify(out)


@bp.post("/admin/complaints/<complaint_id>/investigate")
@require_role("admin")
def investigate(complaint_id: str):
    note = str((request.get_json(silent=True) or {}).get("note") or "").strip()[:500] or None

    def run(tx, row, order, admin):
        c.set_status(tx, row, admin, "investigating", note)
        log_event(tx, "info", f"Admin {admin['name']} is investigating complaint {row['id']}")
    return _admin_action(complaint_id, run)


@bp.post("/admin/complaints/<complaint_id>/resolve")
@require_role("admin")
@require_recent_auth  # Campus Shield: password again for this sensitive action
def resolve(complaint_id: str):
    body = request.get_json(silent=True) or {}
    response, bad = _text(body, "response", 5, 2000, "The reply to the customer")
    if bad:
        return bad
    amount = finance.parse_amount(body.get("refundAmount") if body.get("refundAmount") not in (None, "") else 0)
    if amount is None or amount < 0:
        return error(400, "The refund must be an amount in rupees (0 for none).")

    def run(tx, row, order, admin):
        refund_id = c.resolve(tx, row, order, admin, response, str(body.get("fault") or ""), amount)
        log_event(tx, "info", f"Admin {admin['name']} resolved complaint {row['id']} on {order['id']}"
                  + (f" with a refund of {amount}" if refund_id else ""))
    return _admin_action(complaint_id, run)


@bp.post("/admin/complaints/<complaint_id>/reject")
@require_role("admin")
def reject(complaint_id: str):
    response, bad = _text(request.get_json(silent=True) or {}, "response", 5, 2000, "The reason")
    if bad:
        return bad

    def run(tx, row, order, admin):
        c.reject(tx, row, admin, response)
        log_event(tx, "info", f"Admin {admin['name']} rejected complaint {row['id']} on {order['id']}")
    return _admin_action(complaint_id, run)


# ---------------------------------------------------------------- cafeterias
@bp.get("/cafeteria/complaints")
@require_role("cafeteria")
def cafeteria_list():
    vid = current_user()["vendor_id"]
    if not vid:
        return error(404, "No cafeteria is linked to this account yet.")
    rows = query(_SQL + " WHERE c.vendor_id = %s ORDER BY c.seq DESC LIMIT 200", (vid,))
    out = []
    for r in rows:
        item = c.json_of(r)
        item["customerName"] = short_name(r["customer_name"])
        out.append(item)
    return jsonify(out)
