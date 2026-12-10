"""J Eats Flask API - entry point.

Run it with:  python app.py   (then open http://localhost:5000/api/health)
"""
from flask import Flask, jsonify
from flask_cors import CORS

import auth
import campus_events
import background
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
        expose_headers=["X-Next-Before", "X-Total-Count", "X-Next-Offset", "Content-Disposition", "Retry-After"],  # paging and CSV downloads
    )

    auth.init_app(app)
    db.init_app(app)
    register_routes(app)
    background.register_job("assistant", retention.cleanup)  # Joe's retention, inside the locked pass
    background.register_job("campus_events", campus_events.background_job)  # approved events -> completed

    # Joe (assistant/): a friendly message and a short code, never Gemini's own error text.
    @app.errorhandler(AssistantError)
    def assistant_error(exc: AssistantError):
        res = jsonify(error=exc.message, code=exc.code)
        res.status_code = exc.status
        if exc.retry_after:
            res.headers["Retry-After"] = str(int(exc.retry_after))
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


app = create_app()

if __name__ == "__main__":
    import os

    import mailer

    # The email sender runs beside the dev server. With the debug reloader,
    # only start it in the process that actually serves requests.
    if app.config["EMAIL_WORKER"] and (not app.config["DEBUG"] or os.environ.get("WERKZEUG_RUN_MAIN") == "true"):
        mailer.start_worker(app)
    if app.config["BACKGROUND_JOBS"] and (not app.config["DEBUG"] or os.environ.get("WERKZEUG_RUN_MAIN") == "true"):
        background.start_worker(app)
    app.run(host="127.0.0.1", port=app.config["PORT"], debug=app.config["DEBUG"])
