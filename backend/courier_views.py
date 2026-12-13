"""Rider jobs, payouts and earnings as the frontend sees them (lib/types.ts CourierJob).

Shared by the courier and finance routes and by Joe. Read only. Never imports
from routes/ or assistant/.
"""
from datetime import datetime, time, timedelta, timezone

from common import has_column, local_now, money
from db import query, query_one
from order_views import orders_json
from serializers import iso


def jobs_json(rows: list[dict], q=query) -> list[dict]:
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    marks = ", ".join(["%s"] * len(ids))
    declined: dict[str, list[str]] = {}
    for d in q(f"SELECT job_id, courier_id FROM job_declines WHERE job_id IN ({marks})", tuple(ids)):
        declined.setdefault(d["job_id"], []).append(d["courier_id"])
    order_ids = tuple({r["order_id"] for r in rows})
    omarks = ", ".join(["%s"] * len(order_ids))
    orders = {o["id"]: o for o in orders_json(q(f"SELECT * FROM orders WHERE id IN ({omarks})", order_ids), q)}
    claims = {c["order_id"]: c["status"] for c in
              q(f"SELECT order_id, status FROM rider_fee_claims WHERE order_id IN ({omarks})", order_ids)}
    problems: dict[str, dict] = {}
    if has_column("delivery_problems", "reason"):
        jmarks = ", ".join(["%s"] * len(ids))
        for p in q(f"""SELECT job_id, reason, note, status, resolve_note FROM delivery_problems
                       WHERE job_id IN ({jmarks}) ORDER BY created_at""", tuple(ids)):
            problems[p["job_id"]] = {"reason": p["reason"], "note": p["note"], "status": p["status"],
                                     "answer": p["resolve_note"]}  # the latest report per job
    out = []
    for r in rows:
        order = orders.get(r["order_id"])
        job = {
            "id": r["id"],
            "from": r["pickup_from"],
            "to": r["drop_to"],
            "payout": money(r["payout"]),
            "distanceM": r["distance_m"],
            "items": r["items"],
            "status": r["status"],
            "orderId": r["order_id"],
            "courierId": r["courier_id"],
            "declinedBy": declined.get(r["id"], []),
            "createdAt": iso(r["created_at"]),
            "completedAt": iso(r["completed_at"]),
            "customerName": order["customerName"] if order else None,
            # The customer pays this job's fee to the rider in cash (orders from 11 Dec 2026).
            "cashFee": bool(order and order.get("riderFeeCash")),
            "feeClaim": claims.get(r["order_id"]),
            # The rider's latest delivery-problem report on this job and the admin's answer (or null).
            "problem": problems.get(r["id"]),
            # The rider never collects food money: the food is paid online, from the wallet or at the
            # cafeteria counter before delivery. These say so on the job card.
            "foodAmount": order["total"] if order else None,
            "foodPaid": (order.get("paymentStatus") == "paid") if order else None,
            # Paid to this rider because the order was cancelled after they accepted it.
            "compensation": ((order.get("settlement") or {}).get("riderPaid") or None)
            if order and r["status"] == "cancelled" and r["courier_id"] else None,
            # Automatic assignment: the rider this open job is offered to right now, and until when.
            "offeredTo": r.get("offered_to") if r["status"] == "open" else None,
            "offerExpiresAt": iso(r.get("offer_expires_at")) if r["status"] == "open" and r.get("offered_to") else None,
            "order": order,
        }
        out.append({k: v for k, v in job.items() if v is not None})
    return out


def payout_json(row: dict) -> dict:
    out = {
        "id": row["id"],
        "courierId": row["courier_id"],
        "courierName": row.get("courier_name"),
        "amount": money(row["amount"]),
        "status": row["status"],
        "bankReference": row["bank_reference"],
        "rejectReason": row["reject_reason"],
        "requestedAt": iso(row["requested_at"]),
        "decidedAt": iso(row["decided_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}


def local_midnight_utc(days_back: int = 0) -> datetime:
    now = local_now()
    start = datetime.combine(now.date(), time.min, tzinfo=now.tzinfo) - timedelta(days=days_back)
    return start.astimezone(timezone.utc).replace(tzinfo=None)


def courier_stats(user_id: str) -> dict:
    """Today's and this week's delivered jobs and pay, wallet balance and pending payout (local days)."""
    today_start, week_start = local_midnight_utc(), local_midnight_utc(6)
    done = query_one(
        """SELECT COALESCE(SUM(CASE WHEN completed_at >= %s THEN payout END), 0) AS today,
                  COUNT(CASE WHEN completed_at >= %s THEN 1 END) AS today_n,
                  COALESCE(SUM(payout), 0) AS week, COUNT(*) AS week_n
           FROM courier_jobs WHERE courier_id = %s AND status = 'delivered' AND completed_at >= %s""",
        (today_start, today_start, user_id, week_start),
    )
    wallet = query_one("SELECT balance FROM wallets WHERE user_id = %s", (user_id,))
    pending = query_one("SELECT COALESCE(SUM(amount), 0) AS n FROM payout_requests WHERE courier_id = %s AND status = 'pending'",
                        (user_id,))["n"]
    return {
        "today": money(done["today"]),
        "todayCount": int(done["today_n"]),
        "week": money(done["week"]),
        "weekCount": int(done["week_n"]),
        "balance": money(wallet["balance"]) if wallet else 0,
        "pendingPayout": money(pending),
    }
