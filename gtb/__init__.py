"""GTB Steel Asset Management application factory."""
from __future__ import annotations

import logging
import logging.handlers
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, g, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import (
    ADMIN_EMAIL,
    ADMIN_PASSWORD,
    APP_NAME,
    APP_VERSION,
    BASE_DIR,
    CATEGORIES,
    DATA_DIR,
    DB_PATH,
    DEMO_EMAIL,
    DEMO_LOGIN,
    DEMO_PASSWORD,
    DEMO_SEED,
    HOST,
    LOCATIONS,
    MAX_UPLOAD_BYTES,
    PAGE_SIZE,
    PORT,
    SECRET_KEY,
    STATUS_TONES,
    STATUSES,
    WARRANTY_WINDOW_DAYS,
    env_bool,
    env_int,
)

__all__ = ["create_app"]


def _secret_key(data_dir: Path) -> str:
    if SECRET_KEY:
        return SECRET_KEY
    path = data_dir / "secret_key"
    if path.exists():
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return value
    value = secrets.token_hex(32)
    data_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(value + "\n", encoding="utf-8")
    return value


def _configure_logging(app: Flask) -> None:
    level = getattr(logging, app.config.get("LOG_LEVEL", "INFO").upper(), logging.INFO)
    app.logger.setLevel(level)
    app.logger.propagate = False
    if not app.config.get("LOG_TO_FILE", True):
        return
    logs = Path(app.config["DATA_DIR"]) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_file = logs / "app.log"
    for handler in app.logger.handlers:
        if isinstance(handler, logging.FileHandler) and getattr(handler, "_gtb", False):
            return
    handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    )
    handler._gtb = True
    app.logger.addHandler(handler)


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
    )

    data_dir = DATA_DIR
    db_path = DB_PATH
    if test_config:
        data_dir = Path(test_config.get("DATA_DIR", data_dir))
        db_path = Path(test_config.get("DB_PATH", db_path))

    app.config.from_mapping(
        APP_NAME=APP_NAME,
        APP_VERSION=APP_VERSION,
        SECRET_KEY=SECRET_KEY,
        ADMIN_PASSWORD=ADMIN_PASSWORD,
        ADMIN_EMAIL=ADMIN_EMAIL,
        DATA_DIR=str(data_dir),
        DB_PATH=str(db_path),
        INITIAL_PASSWORD_FILE=str(data_dir / "initial-admin-password.txt"),
        MAX_CONTENT_LENGTH=MAX_UPLOAD_BYTES,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=env_bool("GTB_COOKIE_SECURE", False),
        PERMANENT_SESSION_LIFETIME=timedelta(hours=env_int("GTB_SESSION_HOURS", 12)),
        PAGE_SIZE=PAGE_SIZE,
        WARRANTY_WINDOW_DAYS=WARRANTY_WINDOW_DAYS,
        CSRF_ENABLED=True,
        AUTO_BACKUP=True,
        LOG_TO_FILE=True,
        LOG_LEVEL="INFO",
        PREFER_HTTPS=env_bool("GTB_PREFER_HTTPS", False),
        DEMO_MODE=DEMO_SEED,
        DEMO_LOGIN=DEMO_LOGIN,
        DEMO_EMAIL=DEMO_EMAIL,
        DEMO_PASSWORD=DEMO_PASSWORD,
        TESTING=False,
    )
    if test_config:
        app.config.update(test_config)
        if "DATA_DIR" in test_config and "INITIAL_PASSWORD_FILE" not in test_config:
            app.config["INITIAL_PASSWORD_FILE"] = str(
                Path(test_config["DATA_DIR"]) / "initial-admin-password.txt"
            )

    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = _secret_key(Path(app.config["DATA_DIR"]))

    app.config["HOST"] = HOST
    app.config["PORT"] = PORT

    if env_bool("GTB_PROXY_FIX", False):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    _configure_logging(app)

    from . import assets, auth, dashboard, exports, imports, settings
    from .db import auto_backup, close_db, init_db

    init_db(app.config["DB_PATH"])
    app.teardown_appcontext(close_db)

    if app.config.get("DEMO_MODE"):
        from .demo import seed_demo_data

        try:
            added = seed_demo_data(app.config["DB_PATH"])
            if added:
                app.logger.info("Demo mode: seeded %s sample assets", added)
        except Exception:  # pragma: no cover - demo data must never block boot
            app.logger.exception("Demo mode: sample data seeding failed")

    app.register_blueprint(auth.bp)
    app.register_blueprint(dashboard.bp)
    app.register_blueprint(assets.bp)
    app.register_blueprint(exports.bp)
    app.register_blueprint(imports.bp)
    app.register_blueprint(settings.bp)

    @app.before_request
    def assign_request_id():
        g.request_id = secrets.token_hex(4)

    auth.init_app(app)
    auth.ensure_admin_password(app)
    with app.app_context():
        try:
            auto_backup(app)
        except Exception:  # pragma: no cover
            app.logger.exception("Startup backup check failed")

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; "
            "frame-ancestors 'none'; form-action 'self'",
        )
        if request.is_secure or app.config.get("PREFER_HTTPS"):
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        if response.mimetype == "text/html":
            response.headers.setdefault("Cache-Control", "no-store")
        # Internal deployment: never let a browser or proxy keep an old
        # stylesheet/script after the app is updated.
        if request.endpoint == "static":
            response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["X-Request-ID"] = g.get("request_id", "")
        return response

    @app.errorhandler(400)
    def bad_request(error):
        return (
            render_template(
                "error.html",
                code=400,
                title="Bad request",
                message=getattr(error, "description", "The request could not be processed."),
            ),
            400,
        )

    @app.errorhandler(403)
    def forbidden(_error):
        return (
            render_template(
                "error.html",
                code=403,
                title="Not allowed",
                message="You do not have permission to open this page.",
            ),
            403,
        )

    @app.errorhandler(404)
    def not_found(error):
        return (
            render_template(
                "error.html",
                code=404,
                title="Page not found",
                message=getattr(error, "description", "The page or asset you requested does not exist."),
            ),
            404,
        )

    @app.errorhandler(413)
    def too_large(_error):
        limit = app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
        return (
            render_template(
                "error.html",
                code=413,
                title="File too large",
                message=f"The upload is larger than the {limit} MB limit.",
            ),
            413,
        )

    @app.errorhandler(500)
    def server_error(error):
        app.logger.exception("Unhandled error: %s", error)
        return (
            render_template(
                "error.html",
                code=500,
                title="Something went wrong",
                message="An unexpected error occurred. Quote the request ID below when contacting IT.",
            ),
            500,
        )

    from .utils import days_until, format_date, format_datetime

    app.add_template_filter(format_date, "datefmt")
    app.add_template_filter(format_datetime, "datetimefmt")
    app.jinja_env.globals.update(
        days_until=days_until,
        LOCATIONS=LOCATIONS,
        CATEGORIES=CATEGORIES,
        STATUSES=STATUSES,
        STATUS_TONES=STATUS_TONES,
        APP_NAME=APP_NAME,
        APP_VERSION=APP_VERSION,
        DEMO_MODE=app.config.get("DEMO_MODE", False),
        DEMO_LOGIN=app.config.get("DEMO_LOGIN", False),
        ADMIN_EMAIL=app.config.get("ADMIN_EMAIL", ""),
        DEMO_EMAIL=app.config.get("DEMO_EMAIL", ""),
        DEMO_PASSWORD=app.config.get("DEMO_PASSWORD", ""),
        WARRANTY_WINDOW_DAYS=WARRANTY_WINDOW_DAYS,
    )

    return app
