"""Health checks: is the API running, and can it reach MySQL?"""
from flask import Blueprint, current_app, jsonify

from db import query, query_one

bp = Blueprint("health", __name__)


@bp.get("/health")
def health():
    """GET /api/health -> the API is up (does not touch the database)."""
    return jsonify(status="ok", service="j-eats-api")


@bp.get("/health/db")
def health_db():
    """GET /api/health/db -> can the API reach MySQL?

    Anyone gets only {status}. Signed-in admins also get the database name, server
    version and row counts; nobody gets the raw database error (Campus Shield C6).
    """
    from auth import optional_user

    try:
        version = query_one("SELECT VERSION() AS version")["version"]
        tables = [list(row.values())[0] for row in query("SHOW TABLES")]
    except Exception:  # noqa: BLE001 - say it is down, never why
        current_app.logger.exception("Database health check failed")
        return jsonify(status="error", message="Database unavailable"), 503
    try:
        viewer = optional_user()
    except Exception:  # noqa: BLE001
        viewer = None
    if not viewer or viewer["role"] != "admin":
        return jsonify(status="ok")
    counts = {}
    for table in ("users", "vendors", "menu_items", "orders"):
        if table in tables:
            counts[table] = query_one(f"SELECT COUNT(*) AS n FROM `{table}`")["n"]
    return jsonify(
        status="ok",
        database=current_app.config["DB_NAME"],
        mysql_version=version,
        table_count=len(tables),
        row_counts=counts,
    )


@bp.get("/health/live")
def health_live():
    """GET /api/health/live -> are the background workers running?

    In production they are separate processes (`python background.py`,
    `python mailer.py`); gunicorn does not start them. Each records a
    heartbeat after every pass. 503 when one has not run within
    WORKER_STALE_SECONDS, so an uptime monitor can alert. Shows only times.
    """
    import heartbeat

    try:
        workers = heartbeat.report()
    except Exception:  # noqa: BLE001 - database down: say so without details
        return jsonify(status="error", message="Database unavailable"), 503
    ok = all(w["ok"] for w in workers.values())
    return jsonify(status="ok" if ok else "degraded", workers=workers), (200 if ok else 503)
