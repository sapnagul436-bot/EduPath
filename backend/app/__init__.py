"""EduPath Flask application factory."""
import logging
import os

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from .config import CONFIGS, ProductionConfig
from .extensions import cors, csrf, db, limiter, login_manager, migrate


def create_app(config_name: str | None = None) -> Flask:
    config_name = config_name or os.environ.get("FLASK_ENV", "development")
    cfg = CONFIGS.get(config_name, CONFIGS["development"])
    if cfg is ProductionConfig:
        ProductionConfig.validate()

    app = Flask(__name__)
    app.config.from_object(cfg)
    hops = int(app.config.get("TRUSTED_PROXY_HOPS", 0) or 0)
    if hops > 0:  # behind nginx/a load balancer: trust exactly this many proxies for client IP and scheme (rate limits, secure cookies)
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)
    logging.basicConfig(level=logging.INFO)

    db.init_app(app)
    migrate.init_app(app, db, directory=os.path.join(os.path.dirname(__file__), "..", "migrations"))
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)
    if (app.config.get("RATELIMIT_ENABLED") and not app.config.get("TESTING") and not app.debug
            and str(app.config.get("RATELIMIT_STORAGE_URI", "")).startswith("memory://")
            and os.environ.get("FLASK_ENV", "development") == "production"):
        app.logger.warning("RATELIMIT_STORAGE_URI is memory://: every Gunicorn worker keeps its own counters, so "
                           "limits are multiplied by the worker count. Set it to a shared store such as "
                           "redis://redis:6379/0 in production.")
    cors.init_app(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
                  supports_credentials=True)

    from . import models  # noqa: F401  (register metadata)

    @login_manager.unauthorized_handler
    def _unauth():
        return jsonify(success=False, error={"code": "unauthenticated", "message": "Authentication required."}), 401

    from .auth import bp as auth_bp
    from .opportunities import bp as opportunities_bp
    from .organizations import bp as organizations_bp
    from .recommendations import bp as recommendations_bp
    from .tracking import applications_bp, saved_bp
    from .notifications import bp as notifications_bp
    from .assistant import assistant_bp
    from .analytics import analytics_bp
    from .categories import categories_bp
    from .audit import audit_bp
    from .reports import reports_bp
    from .web import bp as web_bp
    from .students import bp as students_bp
    from .universities import bp as academic_bp
    for bp in (auth_bp, academic_bp, students_bp, opportunities_bp, organizations_bp, recommendations_bp,
               saved_bp, applications_bp, notifications_bp, assistant_bp, analytics_bp, categories_bp, audit_bp, reports_bp, web_bp):
        app.register_blueprint(bp)

    @app.get("/api/v1/health")
    @app.get("/api/health")  # alias for the retired FastAPI prototype's path
    @csrf.exempt
    def health():
        db.session.execute(db.text("SELECT 1"))
        return jsonify(success=True, data={"status": "ok"})

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    def _err(code, message, status):
        return jsonify(success=False, error={"code": code, "message": message}), status

    @app.errorhandler(HTTPException)
    def _http(e):
        if e.code == 429:
            return _err("rate_limited", "Too many requests. Please slow down.", 429)
        return _err(f"http_{e.code}", e.description if e.code < 500 else "Server error.", e.code)

    @app.errorhandler(Exception)
    def _unhandled(e):
        app.logger.exception("Unhandled error")
        db.session.rollback()
        return _err("server_error", "An unexpected error occurred.", 500)  # never leak internals

    from .openapi import register_openapi
    register_openapi(app)
    from .cli import register_cli
    register_cli(app)
    return app
