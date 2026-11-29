"""Fundraising stall admin (roadmap Phase 4, item #8).

GET    /api/admin/stalls                 -> every stall with donation totals and whether it is open
POST   /api/admin/stalls                 {name, faculty, cause, goal, endsOn?, active?}
PATCH  /api/admin/stalls/<id>            any of the same fields (active=false closes it)
GET    /api/admin/stalls/<id>/donations  -> donations to one stall, newest first (from financial_transactions)
DELETE /api/admin/stalls/<id>            only a stall that never received money; otherwise close it

A stall is open when `active` is on and `ends_on` (campus date) has not passed.
Customers only see and support open stalls (GET /api/stalls, POST /api/stalls/<id>/support).
The money raised is the stall's balance in the ledger (finance.py), so it is never edited here.
"""
from datetime import date

from flask import Blueprint, jsonify, request

from auth import current_user, require_role
from common import error, local_now, log_event, money, new_id, rs
from db import query, transaction
from serializers import iso

bp = Blueprint("stalls_admin", __name__)

GOAL_MAX = 10_000_000


def stall_open(row: dict, today: date) -> bool:
    return bool(row.get("active", True)) and (row.get("ends_on") is None or row["ends_on"] >= today)


def admin_stall_json(row: dict, stats: dict, today: date) -> dict:
    s = stats.get(row["id"], {})
    out = {
        "id": row["id"],
        "name": row["name"],
        "faculty": row["faculty"],
        "cause": row["cause"],
        "raised": money(row["raised"]),
        "goal": money(row["goal"]),
        "active": bool(row["active"]),
        "endsOn": row["ends_on"].isoformat() if row["ends_on"] else None,
        "open": stall_open(row, today),
        "donationCount": int(s.get("n", 0)),
        "donorCount": int(s.get("donors", 0)),
        "lastDonationAt": iso(s.get("last")),
        "createdAt": iso(row["created_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}


def _stats(q) -> dict:
    return {
        r["stall_id"]: r
        for r in q(
            """SELECT stall_id, COUNT(*) AS n, COUNT(DISTINCT user_id) AS donors, MAX(created_at) AS last
               FROM financial_transactions
               WHERE account_type = 'stall' AND kind = 'donation' AND direction = 'credit'
               GROUP BY stall_id"""
        )
    }


def _fields(body: dict, partial: bool) -> dict:
    cols: dict[str, object] = {}
    for key, col, limit in (("name", "name", 120), ("faculty", "faculty", 120), ("cause", "cause", 255)):
        if not partial or key in body:
            text = str(body.get(key) or "").strip()
            if not text or len(text) > limit:
                raise ValueError(f"{key.capitalize()} needs 1 to {limit} characters.")
            cols[col] = text
    if not partial or "goal" in body:
        try:
            goal = round(float(body.get("goal")), 2)
        except (TypeError, ValueError):
            raise ValueError("Goal must be an amount in rupees.")
        if not 0 < goal <= GOAL_MAX:
            raise ValueError(f"Goal must be more than Rs. 0 and at most {rs(GOAL_MAX)}.")
        cols["goal"] = goal
    if "endsOn" in body:
        raw = body.get("endsOn")
        if raw in (None, ""):
            cols["ends_on"] = None
        else:
            try:
                cols["ends_on"] = date.fromisoformat(str(raw)[:10])
            except ValueError:
                raise ValueError("Use a closing date like 2026-12-31.")
    if "active" in body:
        cols["active"] = bool(body.get("active"))
    return cols


@bp.get("/admin/stalls")
@require_role("admin")
def list_stalls():
    today = local_now().date()
    stats = _stats(query)
    rows = query("SELECT * FROM stalls ORDER BY active DESC, name")
    return jsonify([admin_stall_json(r, stats, today) for r in rows])


@bp.post("/admin/stalls")
@require_role("admin")
def create_stall():
    try:
        cols = _fields(request.get_json(silent=True) or {}, partial=False)
    except ValueError as exc:
        return error(400, str(exc))
    stall_id = new_id("st")
    cols = {"id": stall_id, "raised": 0, "active": True, **cols}
    with transaction() as tx:
        tx.execute(
            f"INSERT INTO stalls ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", tuple(cols.values())
        )
        log_event(tx, "ok", f"{current_user()['name']} opened the fundraising stall {cols['name']} (goal {rs(cols['goal'])})")
        row = tx.query_one("SELECT * FROM stalls WHERE id = %s", (stall_id,))
    return jsonify(admin_stall_json(row, {}, local_now().date())), 201


@bp.patch("/admin/stalls/<stall_id>")
@require_role("admin")
def update_stall(stall_id: str):
    try:
        cols = _fields(request.get_json(silent=True) or {}, partial=True)
    except ValueError as exc:
        return error(400, str(exc))
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM stalls WHERE id = %s FOR UPDATE", (stall_id,))
        if not row:
            return error(404, "Stall not found.")
        if cols:
            sets = ", ".join(f"{c} = %s" for c in cols)
            tx.execute(f"UPDATE stalls SET {sets} WHERE id = %s", (*cols.values(), stall_id))
        if "active" in cols and bool(cols["active"]) != bool(row["active"]):
            verb = "reopened" if cols["active"] else "closed"
            log_event(tx, "info", f"{current_user()['name']} {verb} the fundraising stall {row['name']}")
        row = tx.query_one("SELECT * FROM stalls WHERE id = %s", (stall_id,))
        stats = _stats(tx.query)
    return jsonify(admin_stall_json(row, stats, local_now().date()))


@bp.get("/admin/stalls/<stall_id>/donations")
@require_role("admin")
def stall_donations(stall_id: str):
    if not query("SELECT 1 FROM stalls WHERE id = %s", (stall_id,)):
        return error(404, "Stall not found.")
    rows = query(
        """SELECT f.id, f.amount, f.created_at, f.user_id, f.party, u.name
           FROM financial_transactions f LEFT JOIN users u ON u.id = f.user_id
           WHERE f.account_type = 'stall' AND f.account_id = %s AND f.kind = 'donation' AND f.direction = 'credit'
           ORDER BY f.id DESC LIMIT 500""",
        (stall_id,),
    )
    return jsonify([
        {"id": str(r["id"]), "amount": money(r["amount"]), "at": iso(r["created_at"]),
         "userId": r["user_id"], "donor": r["name"] or r["party"] or "Customer"}
        for r in rows
    ])


@bp.delete("/admin/stalls/<stall_id>")
@require_role("admin")
def delete_stall(stall_id: str):
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM stalls WHERE id = %s FOR UPDATE", (stall_id,))
        if not row:
            return error(404, "Stall not found.")
        used = tx.query_one(
            "SELECT 1 FROM financial_transactions WHERE (account_type = 'stall' AND account_id = %s) OR stall_id = %s LIMIT 1",
            (stall_id, stall_id),
        )
        if used or float(row["raised"]):
            return error(409, f"{row['name']} has received money, so it stays in the ledger. Close it instead.")
        tx.execute("DELETE FROM stalls WHERE id = %s", (stall_id,))
        log_event(tx, "info", f"{current_user()['name']} deleted the fundraising stall {row['name']}")
    return jsonify(ok=True)
