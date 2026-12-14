"""Settings: password change, backups and system information."""
from __future__ import annotations

import io
import os
import tempfile
from datetime import datetime
from pathlib import Path

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from .auth import (
    login_required,
    set_admin_password,
    verify_admin_password,
)
from .config import (
    CATEGORIES,
    LOCATIONS,
    PAGE_SIZE,
    STATUSES,
    WARRANTY_WINDOW_DAYS,
)
from .db import get_db, get_setting, sqlite_backup
from .utils import human_size

bp = Blueprint("settings", __name__, url_prefix="/settings")


@bp.get("")
@login_required
def index():
    con = get_db()
    counts = {
        "assets": con.execute("SELECT COUNT(*) AS n FROM assets").fetchone()["n"],
        "transfers": con.execute("SELECT COUNT(*) AS n FROM transfers").fetchone()["n"],
        "activity": con.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"],
    }
    db_path = Path(current_app.config["DB_PATH"])
    db_size = 0
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db_path) + suffix)
        if candidate.exists():
            db_size += candidate.stat().st_size

    backup_dir = Path(current_app.config["DATA_DIR"]) / "backups"
    backups = []
    if backup_dir.exists():
        for path in sorted(backup_dir.glob("gtb_assets-*.db"), reverse=True):
            backups.append(
                {
                    "name": path.name,
                    "size": human_size(path.stat().st_size),
                    "modified": datetime.fromtimestamp(path.stat().st_mtime).strftime(
                        "%d %b %Y, %H:%M"
                    ),
                }
            )

    initial_password = Path(current_app.config["INITIAL_PASSWORD_FILE"])
    lifetime = current_app.config.get("PERMANENT_SESSION_LIFETIME")
    session_hours = int(lifetime.total_seconds() // 3600) if lifetime else 12
    return render_template(
        "settings.html",
        counts=counts,
        db_path=str(db_path),
        db_size=human_size(db_size),
        backups=backups[:7],
        backup_dir=str(backup_dir),
        initial_password_exists=initial_password.exists(),
        initial_password_path=str(initial_password),
        session_hours=session_hours,
        schema_version=get_setting("schema_version", "—"),
        locations=LOCATIONS,
        categories=CATEGORIES,
        statuses=STATUSES,
        warranty_window=WARRANTY_WINDOW_DAYS,
        page_size=PAGE_SIZE,
        secret_key_from_env=bool(os.environ.get("GTB_SECRET_KEY")),
    )


@bp.post("/password")
@login_required
def password():
    if current_app.config.get("DEMO_MODE"):
        flash("The demo build uses a fixed sign-in; password changes are disabled.", "info")
        return redirect(url_for("settings.index"))

    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")

    problem = ""
    if not verify_admin_password(current):
        problem = "The current password is incorrect."
    elif len(new) < 10:
        problem = "The new password must be at least 10 characters long."
    elif new != confirm:
        problem = "The new password and confirmation do not match."
    elif new == current:
        problem = "Choose a password that is different from the current one."

    if problem:
        flash(problem, "error")
        return redirect(url_for("settings.index"))

    set_admin_password(new)
    for path in (Path(current_app.config["INITIAL_PASSWORD_FILE"]),):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    current_app.logger.info("Administrator password changed")
    flash("Password updated. Keep it somewhere safe.", "success")
    return redirect(url_for("settings.index"))


@bp.get("/backup")
@login_required
def backup():
    db_path = Path(current_app.config["DB_PATH"])
    fd, temp_name = tempfile.mkstemp(prefix="gtb-backup-", suffix=".db")
    os.close(fd)
    try:
        sqlite_backup(db_path, temp_name)
        with open(temp_name, "rb") as handle:
            data = io.BytesIO(handle.read())
    finally:
        try:
            os.remove(temp_name)
        except OSError:
            pass
    data.seek(0)
    filename = f"gtb-assets-{datetime.now():%Y-%m-%d-%H%M}.db"
    current_app.logger.info("Database backup downloaded")
    return send_file(
        data,
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name=filename,
    )
