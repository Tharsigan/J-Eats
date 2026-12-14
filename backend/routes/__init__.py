"""All route groups (blueprints) live in this package.

Every route is served under /api to match NEXT_PUBLIC_API_URL in the frontend
(http://localhost:5000/api). Add new groups here as features move off the mock.
"""
from flask import Flask

from .admin import bp as admin_bp
from .admin_ai import bp as admin_ai_bp
from .admin_ops import bp as admin_ops_bp
from .admin_security import bp as admin_security_bp
from .analytics import bp as analytics_bp
from .assistant import bp as assistant_bp
from .auth import bp as auth_bp
from .cafeteria import bp as cafeteria_bp
from .chat import bp as chat_bp
from .complaints import bp as complaints_bp
from .courier import bp as courier_bp
from .customer import bp as customer_bp
from .dispatch_admin import bp as dispatch_admin_bp
from .events import bp as events_bp
from .finance import bp as finance_bp
from .health import bp as health_bp
from .stalls_admin import bp as stalls_admin_bp
from .tracking import bp as tracking_bp
from .live import bp as live_bp
from .locations import bp as locations_bp
from .menu import bp as menu_bp
from .mfa import bp as mfa_bp
from .notifications import bp as notifications_bp
from .orders import bp as orders_bp
from .reorder import bp as reorder_bp
from .promotions import bp as promotions_bp
from .wallet import bp as wallet_bp


def register_routes(app: Flask) -> None:
    app.register_blueprint(health_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/api")
    app.register_blueprint(mfa_bp, url_prefix="/api")
    app.register_blueprint(admin_bp, url_prefix="/api")
    app.register_blueprint(menu_bp, url_prefix="/api")
    app.register_blueprint(cafeteria_bp, url_prefix="/api")
    app.register_blueprint(wallet_bp, url_prefix="/api")
    app.register_blueprint(orders_bp, url_prefix="/api")
    app.register_blueprint(courier_bp, url_prefix="/api")
    app.register_blueprint(notifications_bp, url_prefix="/api")
    app.register_blueprint(admin_ops_bp, url_prefix="/api")
    app.register_blueprint(admin_security_bp, url_prefix="/api")
    app.register_blueprint(locations_bp, url_prefix="/api")
    app.register_blueprint(finance_bp, url_prefix="/api")
    app.register_blueprint(customer_bp, url_prefix="/api")
    app.register_blueprint(stalls_admin_bp, url_prefix="/api")
    app.register_blueprint(events_bp, url_prefix="/api")
    app.register_blueprint(analytics_bp, url_prefix="/api")
    app.register_blueprint(assistant_bp, url_prefix="/api")
    app.register_blueprint(admin_ai_bp, url_prefix="/api")
    app.register_blueprint(tracking_bp, url_prefix="/api")
    app.register_blueprint(chat_bp, url_prefix="/api")
    app.register_blueprint(live_bp, url_prefix="/api")
    app.register_blueprint(dispatch_admin_bp, url_prefix="/api")
    app.register_blueprint(complaints_bp, url_prefix="/api")
    app.register_blueprint(reorder_bp, url_prefix="/api")
    app.register_blueprint(promotions_bp, url_prefix="/api")
