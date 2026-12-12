"""Phase 0 of the live tracking roadmap: production safety.

Debug off by default, no app built on import, client IP behind a proxy,
security headers, and worker heartbeats shown by /api/health/live.
"""
import importlib
from datetime import timedelta

import pytest


def test_debug_is_off_unless_asked_for(monkeypatch):
    import dotenv

    import config

    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: None)  # ignore a developer's backend/.env
    try:
        assert importlib.reload(config).Config.DEBUG is False
        monkeypatch.setenv("FLASK_DEBUG", "true")
        assert importlib.reload(config).Config.DEBUG is True
    finally:
        monkeypatch.undo()
        importlib.reload(config)


def test_importing_app_builds_no_app_with_default_settings():
    import app as app_module

    assert not hasattr(app_module, "app")  # production uses wsgi:app; tests and workers use create_app()


def test_security_headers_on_api_responses(client):
    res = client.get("/api/health")
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert res.headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert "Strict-Transport-Security" not in res.headers  # HSTS only when HSTS_ENABLED


def _ip_app(app):
    import security

    @app.get("/api/_test_ip")
    def _test_ip():
        return {"ip": security.client_ip()}

    return app.test_client()


def test_forwarded_header_is_ignored_without_a_proxy(app):
    client = _ip_app(app)
    res = client.get("/api/_test_ip", headers={"X-Forwarded-For": "203.0.113.9"},
                     environ_base={"REMOTE_ADDR": "198.51.100.1"})
    assert res.get_json()["ip"] == "198.51.100.1"


def test_proxy_fix_trusts_exactly_the_configured_hops(fresh_db, tmp_path):
    from app import create_app
    from config import Config

    class ProxyConfig(Config):
        TESTING = True
        DEBUG = False
        JWT_SECRET = "test-secret-" + "x" * 40
        UPLOAD_FOLDER = str(tmp_path / "uploads")
        PROXY_FIX_HOPS = 1

    client = _ip_app(create_app(ProxyConfig))
    # A client forging its own X-Forwarded-For: the proxy appends the real address; only that one is trusted.
    res = client.get("/api/_test_ip", headers={"X-Forwarded-For": "6.6.6.6, 203.0.113.9"},
                     environ_base={"REMOTE_ADDR": "10.0.0.2"})
    assert res.get_json()["ip"] == "203.0.113.9"


def test_health_live_reports_worker_heartbeats(app, client, sql):
    import heartbeat

    res = client.get("/api/health/live")
    assert res.status_code == 503 and res.get_json()["status"] == "degraded"
    assert res.get_json()["workers"]["background"] == {"lastPassAt": None, "ageSeconds": None, "ok": False}

    with app.app_context():
        heartbeat.beat("background")
        heartbeat.beat("background")
        heartbeat.beat("mailer")
    assert sql("SELECT pass_count FROM worker_heartbeats WHERE name='background'") == [{"pass_count": 2}]
    res = client.get("/api/health/live")
    assert res.status_code == 200 and res.get_json()["status"] == "ok"
    assert res.get_json()["workers"]["mailer"]["ok"] is True

    sql("UPDATE worker_heartbeats SET last_pass_at = last_pass_at - INTERVAL 10 MINUTE WHERE name='mailer'")
    res = client.get("/api/health/live")
    assert res.status_code == 503 and res.get_json()["workers"]["mailer"]["ok"] is False


def test_background_pass_records_a_heartbeat(app, sql, monkeypatch):
    import threading

    import background

    stop = threading.Event()
    monkeypatch.setattr(background, "run_once", lambda: (stop.set(), {"cancelled": []})[1])
    background._run(app, stop)
    assert sql("SELECT COUNT(*) n FROM worker_heartbeats WHERE name='background'")[0]["n"] == 1


def test_mailer_pass_records_a_heartbeat(app, sql, monkeypatch):
    import threading

    import mailer

    stop = threading.Event()
    monkeypatch.setattr(mailer, "deliver_due", lambda cfg: (stop.set(), {"sent": 0, "retry": 0, "failed": 0})[1])
    mailer._run(app, stop)
    assert sql("SELECT COUNT(*) n FROM worker_heartbeats WHERE name='mailer'")[0]["n"] == 1


def test_heartbeat_never_raises_without_its_table(app, sql):
    import heartbeat

    sql("DROP TABLE worker_heartbeats")
    with app.app_context():
        heartbeat.beat("background")  # logs a warning, keeps the worker alive
        assert heartbeat.report()["background"]["ok"] is False


def test_stream_holds_no_database_connection_while_waiting(app, client, customer_headers, monkeypatch):
    """B3: an idle stream borrows a connection for each check and closes it."""
    import notifier

    app.config.update(NOTIFY_STREAM_SECONDS=0.6, NOTIFY_STREAM_POLL_SECONDS=0.2, NOTIFY_STREAM_KEEPALIVE_SECONDS=60)
    ticket = client.post("/api/notifications/stream-ticket", headers=customer_headers).get_json()["ticket"]

    open_during_wait = []
    real_wait = notifier.signal.wait

    def watching_wait(seen, timeout):
        from flask import g

        open_during_wait.append("db" in g)
        return real_wait(seen, timeout)

    monkeypatch.setattr(notifier.signal, "wait", watching_wait)
    res = client.get(f"/api/notifications/stream?ticket={ticket}")
    body = res.get_data(as_text=True)
    assert "event: notifications" in body and "event: bye" in body
    assert open_during_wait and not any(open_during_wait)
