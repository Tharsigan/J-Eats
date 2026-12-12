"""Who may see an order's live tracking, chat and rider contact.

One helper decides it for every new endpoint and the live stream:

    role = access(user, order)     # 'customer' | 'rider' | 'cafeteria' | 'admin' | None

None means "not yours": callers answer 404 (never 403) so order ids can't be probed.
A rider counts only while they hold the job now (accepted or picked); a rider who
was released or replaced loses access at once. Open-job previews on the job board
are NOT access: they use the job board's reduced payload.
"""
from __future__ import annotations

from db import query_one

ACTIVE_JOB = ("accepted", "picked")


def current_job(order_id: str, q=query_one) -> dict | None:
    return q("SELECT * FROM courier_jobs WHERE order_id = %s", (order_id,))


def access(user: dict | None, order: dict | None, q=query_one, *, admin: bool = False) -> str | None:
    if not user or not order:
        return None
    role = user.get("role")
    if role == "customer":
        return "customer" if order["customer_id"] == user["id"] else None
    if role == "courier":
        job = current_job(order["id"], q)
        if job and job["courier_id"] == user["id"] and job["status"] in ACTIVE_JOB:
            return "rider"
        return None
    if role == "cafeteria":
        return "cafeteria" if user.get("vendor_id") and order["vendor_id"] == user["vendor_id"] else None
    if role == "admin" and admin:
        return "admin"
    return None
