"""Dashboard, activity log, tag lookup and health endpoint."""
from __future__ import annotations

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from .auth import login_required
from .config import (
    CATEGORIES,
    LOCATIONS,
    PAGE_SIZE,
    STATUSES,
    STATUS_TONES,
    WARRANTY_WINDOW_DAYS,
)
from .db import get_db
from .queries import (
    activity_actions,
    build_pagination,
    query_activity,
)

bp = Blueprint("main", __name__)


@bp.get("/")
@login_required
def dashboard():
    con = get_db()
    total = con.execute("SELECT COUNT(*) AS n FROM assets").fetchone()["n"]

    status_counts = {status: 0 for status in STATUSES}
    for row in con.execute("SELECT status, COUNT(*) AS n FROM assets GROUP BY status"):
        if row["status"] in status_counts:
            status_counts[row["status"]] = row["n"]

    location_counts = {location: 0 for location in LOCATIONS}
    for row in con.execute(
        "SELECT current_location, COUNT(*) AS n FROM assets GROUP BY current_location"
    ):
        if row["current_location"] in location_counts:
            location_counts[row["current_location"]] = row["n"]

    category_counts = {category: 0 for category in CATEGORIES}
    for row in con.execute(
        "SELECT category, COUNT(*) AS n FROM assets GROUP BY category"
    ):
        if row["category"] in category_counts:
            category_counts[row["category"]] = row["n"]

    expiring = con.execute(
        "SELECT * FROM assets WHERE warranty_expiry <> '' "
        "AND warranty_expiry BETWEEN date('now','localtime') AND date('now','localtime', ?) "
        "ORDER BY warranty_expiry ASC LIMIT 7",
        (f"+{WARRANTY_WINDOW_DAYS} day",),
    ).fetchall()
    expiring_total = con.execute(
        "SELECT COUNT(*) AS n FROM assets WHERE warranty_expiry <> '' "
        "AND warranty_expiry BETWEEN date('now','localtime') AND date('now','localtime', ?)",
        (f"+{WARRANTY_WINDOW_DAYS} day",),
    ).fetchone()["n"]
    expired_total = con.execute(
        "SELECT COUNT(*) AS n FROM assets WHERE warranty_expiry <> '' "
        "AND warranty_expiry < date('now','localtime')"
    ).fetchone()["n"]
    unassigned = con.execute(
        "SELECT COUNT(*) AS n FROM assets WHERE assigned_to='' "
        "AND status NOT IN ('Disposed','Lost')"
    ).fetchone()["n"]

    recent_assets = con.execute("SELECT * FROM assets ORDER BY id DESC LIMIT 6").fetchall()
    recent_transfers = con.execute(
        "SELECT t.*, a.asset_tag, a.description AS asset_description "
        "FROM transfers t JOIN assets a ON a.id=t.asset_id "
        "ORDER BY t.id DESC LIMIT 6"
    ).fetchall()
    recent_activity = con.execute(
        "SELECT * FROM audit_log ORDER BY id DESC LIMIT 6"
    ).fetchall()

    location_stats = [
        {
            "label": location,
            "count": location_counts[location],
            "pct": round(location_counts[location] * 100 / total) if total else 0,
        }
        for location in LOCATIONS
    ]
    status_stats = [
        {"status": status, "count": status_counts[status], "tone": STATUS_TONES.get(status, "muted")}
        for status in STATUSES
    ]
    category_stats = [
        {
            "label": category,
            "count": category_counts[category],
            "pct": round(category_counts[category] * 100 / total) if total else 0,
        }
        for category in CATEGORIES
    ]

    return render_template(
        "dashboard.html",
        total=total,
        status_counts=status_counts,
        status_stats=status_stats,
        location_stats=location_stats,
        category_stats=category_stats,
        expiring=expiring,
        expiring_total=expiring_total,
        expired_total=expired_total,
        unassigned=unassigned,
        recent_assets=recent_assets,
        recent_transfers=recent_transfers,
        recent_activity=recent_activity,
        warranty_window=WARRANTY_WINDOW_DAYS,
    )


@bp.get("/activity")
@login_required
def activity():
    q = (request.args.get("q") or "").strip()[:100]
    action = (request.args.get("action") or "").strip()
    try:
        page = int(request.args.get("page", 1))
    except ValueError:
        page = 1
    actions = activity_actions()
    if action not in actions:
        action = ""

    per_page = current_app.config.get("PAGE_SIZE", PAGE_SIZE)
    rows, total = query_activity(q=q, action=action, page=page, per_page=per_page)
    pager = build_pagination(total, page, per_page, "main.activity", request.args)
    return render_template(
        "activity.html",
        rows=rows,
        total=total,
        pager=pager,
        q=q,
        action=action,
        actions=actions,
    )


@bp.get("/lookup")
@login_required
def lookup():
    tag = (request.args.get("tag") or "").strip()
    if not tag:
        return redirect(url_for("assets.index"))
    row = get_db().execute(
        "SELECT id FROM assets WHERE asset_tag=? COLLATE NOCASE", (tag,)
    ).fetchone()
    if row:
        return redirect(url_for("assets.detail", asset_id=row["id"]))
    flash(f"No asset found for “{tag}”. Showing matching search results.", "warning")
    return redirect(url_for("assets.index", q=tag))


@bp.get("/healthz")
def health():
    try:
        count = get_db().execute("SELECT COUNT(*) AS n FROM assets").fetchone()["n"]
    except Exception:
        current_app.logger.exception("Health check failed")
        return jsonify({"status": "error", "database": "unavailable"}), 503
    return jsonify(
        {
            "status": "ok",
            "database": "ok",
            "assets": count,
            "version": current_app.config["APP_VERSION"],
        }
    )
