"""J Eats Flask API - entry point.

Development:  python app.py   (then open http://localhost:5000/api/health)
              Starts the email sender and background jobs as threads too.
Production:   gunicorn -c gunicorn.conf.py wsgi:app, plus `python background.py`
              and `python mailer.py` as their own processes (see Procfile and
              docs/deployment.md). gunicorn never starts the worker threads.
"""
from flask import Flask, jsonify
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix

import auth
import campus_events
import background
import security_jobs
import db
from assistant import retention
from assistant.errors import AssistantError
from config import Config
from listing import BadFilter
from order_flow import FlowError
from payments import GatewayNotConfigured, PaymentsUnavailable
from routes import register_routes


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Let the Next.js frontend (localhost:3000) call /api/* from the browser.
    CORS(
        app,
        resources={r"/api/*": {"origins": app.config["FRONTEND_ORIGINS"]}},
        allow_headers=["Content-Type", "Authorization"],
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        expose_headers=["X-Next-Before", "X-Total-Count", "X-Next-Offset", "Content-Disposition",
                        "Retry-After", "X-Request-Id"],  # paging, CSV downloads, audit correlation
    )

    # Behind the hosting provider's proxy, take the client address and scheme
    # from exactly PROXY_FIX_HOPS trusted X-Forwarded-* headers (0 = no proxy).
    hops = int(app.config.get("PROXY_FIX_HOPS") or 0)
    if hops > 0:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=0, x_port=0, x_prefix=0)

    @app.before_request
    def bind_request_id():
        """Campus Shield D-4: one request id for security audit correlation (X-Request-Id)."""
        import security_audit
        security_audit.ensure_request_id()

    @app.after_request
    def security_headers(resp):
        """Headers every API response carries. A route that sets its own keeps it."""
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("X-Frame-Options", "DENY")
        if resp.mimetype in ("application/json", "text/event-stream"):
            h.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if app.config.get("HSTS_ENABLED"):
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        # Echo the bound request id so clients and support can correlate with audit rows.
        from flask import g
        rid = getattr(g, "request_id", None)
        if rid:
            h.setdefault("X-Request-Id", rid)
        return resp

    auth.init_app(app)
    db.init_app(app)
    import campus_shield

    campus_shield.init_app(app)  # sessions + MFA tables and MFA_ENCRYPTION_KEY (fail closed in production)
    register_routes(app)
    background.register_job("assistant", retention.cleanup)  # Joe's retention, inside the locked pass
    background.register_job("campus_events", campus_events.background_job)  # approved events -> completed
    background.register_job("security", security_jobs.cleanup)  # Campus Shield: expired tickets, sessions, codes

    # Joe (assistant/): a friendly message and a short code, never Gemini's own error text.
    @app.errorhandler(AssistantError)
    def assistant_error(exc: AssistantError):
        res = jsonify(error=exc.message, code=exc.code)
        res.status_code = exc.status
        if exc.retry_after:
            res.headers["Retry-After"] = str(int(exc.retry_after))
        # Campus Shield E7: structured audit when Joe usage limits trip (no message text).
        if exc.status == 429 or exc.code in ("rate_limited", "platform_cap", "voice_limit", "voice_quota"):
            try:
                import security_audit
                from auth import current_user
                user = None
                try:
                    user = current_user()
                except Exception:  # noqa: BLE001
                    user = None
                security_audit.record_standalone(
                    action="ai.rate_limited", outcome="rate_limited",
                    actor_type="user" if user else "anonymous",
                    actor_id=user["id"] if user else None,
                    actor_role=user.get("role") if user else None,
                    target_type="assistant", reason_code=exc.code or "rate_limited",
                    meta={"status": exc.status},
                )
            except Exception:  # noqa: BLE001
                pass
        return res

    # A status change that order_flow.TRANSITIONS doesn't allow (the transaction rolls back).
    @app.errorhandler(FlowError)
    def flow_error(exc: FlowError):
        return jsonify(error=str(exc)), exc.status

    # A date filter, page size or other list option the caller got wrong (listing.py).
    @app.errorhandler(BadFilter)
    def bad_filter(exc: BadFilter):
        return jsonify(error=str(exc)), 400

    # PAYMENT_GATEWAY=payhere without its settings: refuse card payments clearly (nothing is saved).
    @app.errorhandler(GatewayNotConfigured)
    def gateway_missing(exc: GatewayNotConfigured):
        app.logger.error(str(exc))
        return jsonify(error="Card payments are not available right now. Pay with your wallet or cash."), 503

    # PAYMENT_GATEWAY=unavailable (the default): card orders and online top-ups are refused (nothing is saved).
    @app.errorhandler(PaymentsUnavailable)
    def payments_unavailable(exc: PaymentsUnavailable):
        return jsonify(error=str(exc), code="payments_unavailable"), 503

    # Return JSON (not HTML) for unknown routes and server errors.
    @app.errorhandler(404)
    def not_found(_e):
        return jsonify(error="Not found"), 404

    @app.errorhandler(405)
    def method_not_allowed(_e):
        return jsonify(error="Method not allowed"), 405

    @app.errorhandler(413)
    def too_large(_e):
        return jsonify(error=f"Upload too large. Each document must be {app.config['MAX_DOCUMENT_MB']} MB or smaller."), 413

    @app.errorhandler(500)
    def server_error(_e):
        return jsonify(error="Internal server error"), 500

    return app


if __name__ == "__main__":
    import os

    import mailer

    app = create_app()

    # The email sender runs beside the dev server. With the debug reloader,
    # only start it in the process that actually serves requests.
    if app.config["EMAIL_WORKER"] and (not app.config["DEBUG"] or os.environ.get("WERKZEUG_RUN_MAIN") == "true"):
        mailer.start_worker(app)
    if app.config["BACKGROUND_JOBS"] and (not app.config["DEBUG"] or os.environ.get("WERKZEUG_RUN_MAIN") == "true"):
        background.start_worker(app)
    app.run(host="127.0.0.1", port=app.config["PORT"], debug=app.config["DEBUG"])
