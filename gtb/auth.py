"""Authentication, CSRF protection and login throttling."""
from __future__ import annotations

import secrets
import time
from functools import wraps
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db, write_db
from .utils import generate_password, safe_next

bp = Blueprint("auth", __name__)

# Simple in-process throttle.  Good enough for a single-server internal tool.
MAX_ATTEMPTS = 5
WINDOW_SECONDS = 15 * 60
_attempts: dict[str, list[float]] = {}


def _client_key() -> str:
    return request.remote_addr or "unknown"


def _recent_attempts(key: str) -> list[float]:
    now = time.monotonic()
    recent = [stamp for stamp in _attempts.get(key, []) if now - stamp < WINDOW_SECONDS]
    _attempts[key] = recent
    return recent


def lockout_remaining(key: str) -> int:
    recent = _recent_attempts(key)
    if len(recent) < MAX_ATTEMPTS:
        return 0
    return max(1, int(WINDOW_SECONDS - (time.monotonic() - recent[0])) + 1)


def register_failure(key: str) -> None:
    _recent_attempts(key).append(time.monotonic())


def reset_attempts(key: str | None = None) -> None:
    if key is None:
        _attempts.clear()
    else:
        _attempts.pop(key, None)


def admin_password_hash() -> str | None:
    row = get_db().execute(
        "SELECT value FROM settings WHERE key='admin_password_hash'"
    ).fetchone()
    return row["value"] if row else None


def verify_admin_password(password: str) -> bool:
    stored = admin_password_hash()
    if not stored or not password:
        return False
    try:
        return check_password_hash(stored, password)
    except ValueError:
        return False


def _demo_login_ok(email: str, password: str) -> bool:
    """Fixed, publicly shown credentials for the demo build (DEMO_MODE only)."""
    expected_email = str(current_app.config.get("DEMO_EMAIL", "")).strip()
    expected_password = str(current_app.config.get("DEMO_PASSWORD", ""))
    if not expected_email or not expected_password:
        return False
    return bool(
        email.strip().lower() == expected_email.lower()
        and secrets.compare_digest(password, expected_password)
    )


def _admin_login_ok(email: str, password: str) -> bool:
    """Administrator email plus the stored password hash."""
    expected_email = str(current_app.config.get("ADMIN_EMAIL", "")).strip()
    if not expected_email:
        return False
    return bool(
        email.strip().lower() == expected_email.lower()
        and verify_admin_password(password)
    )


def set_admin_password(password: str) -> None:
    with write_db() as con:
        con.execute(
            "INSERT INTO settings(key, value) VALUES('admin_password_hash', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (generate_password_hash(password),),
        )


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("logged_in"):
            target = request.path
            if request.query_string:
                target = f"{target}?{request.query_string.decode('utf-8', 'ignore')}"
            return redirect(url_for("auth.login", next=target))
        return fn(*args, **kwargs)

    return wrapped


def init_app(app) -> None:
    @app.before_request
    def protect():
        # Per-session CSRF token.
        if "_csrf" not in session:
            session["_csrf"] = secrets.token_urlsafe(32)
        if session.get("logged_in"):
            session.permanent = True

        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not app.config.get("CSRF_ENABLED", True):
                return
            sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token", "")
            expected = session.get("_csrf", "")
            if not sent or not expected or not secrets.compare_digest(sent, expected):
                app.logger.warning(
                    "CSRF failure path=%s ip=%s", request.path, request.remote_addr
                )
                abort(
                    400,
                    description="Your security token expired. Reload the page and try again.",
                )

    @app.context_processor
    def inject_csrf():
        return {"csrf_token": lambda: session.get("_csrf", "")}


@bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("logged_in"):
        return redirect(url_for("main.dashboard"))

    next_url = safe_next(request.args.get("next") or request.form.get("next"))
    key = _client_key()

    if request.method == "POST":
        remaining = lockout_remaining(key)
        if remaining:
            minutes = max(1, remaining // 60)
            flash(f"Too many failed attempts. Try again in {minutes} minute(s).", "error")
        else:
            email = request.form.get("email", "")
            password = request.form.get("password", "")
            if current_app.config.get("DEMO_MODE"):
                authenticated = _demo_login_ok(email, password)
            else:
                authenticated = _admin_login_ok(email, password)
            if authenticated:
                session.clear()
                session["logged_in"] = True
                session["_csrf"] = secrets.token_urlsafe(32)
                session.permanent = True
                reset_attempts(key)
                current_app.logger.info("Successful sign-in from %s", request.remote_addr)
                return redirect(next_url or url_for("main.dashboard"))
            register_failure(key)
            current_app.logger.warning("Failed sign-in from %s", request.remote_addr)
            flash("Incorrect email or password.", "error")

    initial_hint = (
        Path(current_app.config["INITIAL_PASSWORD_FILE"]).exists()
        and not current_app.config.get("DEMO_MODE")
    )
    return render_template("login.html", next=next_url or "", initial_hint=initial_hint)


@bp.post("/logout")
@login_required
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))


def ensure_admin_password(app) -> None:
    """Create a password hash on first run if one does not exist yet."""
    with app.app_context():
        if admin_password_hash():
            return

        configured = (app.config.get("ADMIN_PASSWORD") or "").strip()
        generated = not configured
        password = configured or generate_password()
        set_admin_password(password)

        if generated:
            path = Path(app.config["INITIAL_PASSWORD_FILE"])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "GTB Steel Asset Management - initial administrator password\n"
                f"{password}\n\n"
                "Sign in, open Settings and change this password.\n"
                "Delete this file after you have saved the new password.\n",
                encoding="utf-8",
            )
            banner = (
                "\n" + "=" * 66 + "\n"
                " FIRST RUN - ADMINISTRATOR PASSWORD\n"
                f" {password}\n"
                f" Also written to: {path}\n"
                " Sign in, then change it under Settings > Password.\n"
                + "=" * 66 + "\n"
            )
            print(banner, flush=True)
            app.logger.warning("Generated initial administrator password")
