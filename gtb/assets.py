"""Asset register: list, detail, create, edit, transfer, labels, delete."""
from __future__ import annotations

import io
import sqlite3

import qrcode
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from .auth import login_required
from .config import (
    CATEGORIES,
    DEFAULT_STATUS,
    LOCATIONS,
    MAX_LABELS,
    PAGE_SIZE,
    STATUSES,
)
from .db import get_db, write_db
from .labels import build_labels_pdf
from .pdf import build_asset_sheet
from .queries import (
    build_pagination,
    filter_args,
    get_asset,
    get_audit,
    get_transfers,
    parse_filters,
    query_assets,
)
from .utils import (
    audit,
    days_until,
    next_asset_tag,
    now_iso,
    parse_date,
)

bp = Blueprint("assets", __name__, url_prefix="/assets")

FORM_FIELDS = (
    "tag_location",
    "category",
    "description",
    "brand",
    "model",
    "serial_number",
    "current_location",
    "department",
    "assigned_to",
    "purchase_date",
    "warranty_expiry",
    "status",
    "notes",
    "transfer_remarks",
)

FIELD_LABELS = {
    "description": "Description",
    "brand": "Brand",
    "model": "Model",
    "serial_number": "Serial number",
    "current_location": "Current location",
    "department": "Department",
    "assigned_to": "Assigned employee",
    "purchase_date": "Purchase date",
    "warranty_expiry": "Warranty expiry",
    "status": "Status",
    "notes": "Notes",
}


def _defaults() -> dict[str, str]:
    return {
        "tag_location": LOCATIONS[0],
        "category": CATEGORIES[0],
        "description": "",
        "brand": "",
        "model": "",
        "serial_number": "",
        "current_location": LOCATIONS[0],
        "department": "",
        "assigned_to": "",
        "purchase_date": "",
        "warranty_expiry": "",
        "status": DEFAULT_STATUS,
        "notes": "",
        "transfer_remarks": "",
    }


def _collect(form) -> dict[str, str]:
    data = _defaults()
    for key in FORM_FIELDS:
        data[key] = (form.get(key) or "").strip()
    return data


def _validate(data: dict[str, str], creating: bool) -> dict[str, str]:
    errors: dict[str, str] = {}

    if creating:
        if data["tag_location"] not in LOCATIONS:
            errors["tag_location"] = "Choose a valid tag location."
        if data["category"] not in CATEGORIES:
            errors["category"] = "Choose a valid category."
    if data["current_location"] not in LOCATIONS:
        errors["current_location"] = "Choose a valid current location."
    if data["status"] not in STATUSES:
        errors["status"] = "Choose a valid status."

    if not data["description"]:
        errors["description"] = "Description is required."
    elif len(data["description"]) > 200:
        errors["description"] = "Keep the description under 200 characters."

    limits = {
        "brand": 80,
        "model": 80,
        "serial_number": 100,
        "department": 100,
        "assigned_to": 100,
        "notes": 2000,
        "transfer_remarks": 300,
    }
    for field, limit in limits.items():
        if len(data.get(field, "")) > limit:
            errors[field] = f"Keep this under {limit} characters."

    for field in ("purchase_date", "warranty_expiry"):
        try:
            data[field] = parse_date(data.get(field, ""))
        except ValueError as exc:
            errors[field] = str(exc)

    purchase = data.get("purchase_date", "")
    warranty = data.get("warranty_expiry", "")
    if purchase and warranty and warranty < purchase:
        errors["warranty_expiry"] = "Warranty expiry cannot be earlier than the purchase date."

    return errors


def _departments() -> list[str]:
    return [
        row["department"]
        for row in get_db().execute(
            "SELECT DISTINCT department FROM assets WHERE department <> '' ORDER BY department"
        ).fetchall()
    ]


def _brands() -> list[str]:
    return [
        row["brand"]
        for row in get_db().execute(
            "SELECT DISTINCT brand FROM assets WHERE brand <> '' ORDER BY brand"
        ).fetchall()
    ]


@bp.get("")
@login_required
def index():
    filters = parse_filters(request.args)
    try:
        page = int(request.args.get("page", 1))
    except ValueError:
        page = 1

    rows, total = query_assets(filters, page=page, per_page=current_app.config.get("PAGE_SIZE", PAGE_SIZE))
    pager = build_pagination(total, page, current_app.config.get("PAGE_SIZE", PAGE_SIZE), "assets.index", request.args)
    extra = filter_args(filters)

    return render_template(
        "assets/list.html",
        rows=rows,
        filters=filters,
        filter_args=extra,
        pager=pager,
        total=total,
    )


@bp.get("/<int:asset_id>")
@login_required
def detail(asset_id: int):
    asset = get_asset(asset_id)
    if not asset:
        abort(404)
    transfers = get_transfers(asset_id)
    activity = get_audit(asset_id)
    duplicates = []
    if asset["serial_number"]:
        duplicates = get_db().execute(
            "SELECT id, asset_tag, description FROM assets "
            "WHERE id<>? AND serial_number<>'' AND lower(serial_number)=lower(?)",
            (asset_id, asset["serial_number"]),
        ).fetchall()
    return render_template(
        "assets/detail.html",
        asset=asset,
        transfers=transfers,
        activity=activity,
        duplicates=duplicates,
        warranty_days=days_until(asset["warranty_expiry"]),
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    data = _defaults()
    requested = request.args.get("location", "")
    if requested in LOCATIONS:
        data["tag_location"] = requested
        data["current_location"] = requested

    if request.method == "POST":
        data = _collect(request.form)
        errors = _validate(data, creating=True)
        if not errors:
            try:
                with write_db() as con:
                    tag = next_asset_tag(con, data["tag_location"], data["category"])
                    cursor = con.execute(
                        """
                        INSERT INTO assets(
                            asset_tag, tag_location, category, description, brand, model,
                            serial_number, current_location, department, assigned_to,
                            purchase_date, warranty_expiry, status, notes, created_at, updated_at
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            tag,
                            data["tag_location"],
                            data["category"],
                            data["description"],
                            data["brand"],
                            data["model"],
                            data["serial_number"],
                            data["current_location"],
                            data["department"],
                            data["assigned_to"],
                            data["purchase_date"],
                            data["warranty_expiry"],
                            data["status"],
                            data["notes"],
                            now_iso(),
                            now_iso(),
                        ),
                    )
                    audit(
                        con,
                        cursor.lastrowid,
                        tag,
                        "created",
                        f"Registered at {data['current_location']}",
                    )
            except sqlite3.IntegrityError:
                current_app.logger.exception("Asset tag collision during create")
                errors["description"] = "A tag collision occurred. Please try saving again."
                return (
                    render_template(
                        "assets/form.html",
                        heading="Register new asset",
                        data=data,
                        asset=None,
                        errors=errors,
                        departments=_departments(),
                        brands=_brands(),
                    ),
                    409,
                )
            flash(f"Asset {tag} registered successfully.", "success")
            return redirect(url_for("assets.detail", asset_id=cursor.lastrowid))

        return (
            render_template(
                "assets/form.html",
                heading="Register new asset",
                data=data,
                asset=None,
                errors=errors,
                departments=_departments(),
                brands=_brands(),
            ),
            400,
        )

    return render_template(
        "assets/form.html",
        heading="Register new asset",
        data=data,
        asset=None,
        errors={},
        departments=_departments(),
        brands=_brands(),
    )


@bp.route("/<int:asset_id>/edit", methods=["GET", "POST"])
@login_required
def edit(asset_id: int):
    asset = get_asset(asset_id)
    if not asset:
        abort(404)

    if request.method == "GET":
        data = {key: asset[key] if key in asset.keys() else "" for key in FORM_FIELDS}
        data["transfer_remarks"] = ""
    else:
        data = _collect(request.form)
        data["tag_location"] = asset["tag_location"]
        data["category"] = asset["category"]
        errors = _validate(data, creating=False)
        if errors:
            return (
                render_template(
                    "assets/form.html",
                    heading="Edit asset",
                    data=data,
                    asset=asset,
                    errors=errors,
                    departments=_departments(),
                    brands=_brands(),
                ),
                400,
            )

        location_changed = False
        with write_db() as con:
            fresh = con.execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()
            if not fresh:
                abort(404)
            location_changed = fresh["current_location"] != data["current_location"]
            timestamp = now_iso()

            changes = []
            for field, label in FIELD_LABELS.items():
                old_value = (fresh[field] or "").strip()
                new_value = (data.get(field) or "").strip()
                if old_value != new_value:
                    changes.append((field, label, old_value, new_value))

            if location_changed:
                remarks = data.get("transfer_remarks") or "Location updated via asset edit"
                con.execute(
                    "INSERT INTO transfers(asset_id, from_location, to_location, transfer_date, remarks) "
                    "VALUES(?,?,?,?,?)",
                    (
                        asset_id,
                        fresh["current_location"],
                        data["current_location"],
                        timestamp,
                        remarks,
                    ),
                )
                audit(
                    con,
                    asset_id,
                    fresh["asset_tag"],
                    "transfer",
                    f"{fresh['current_location']} → {data['current_location']} — {remarks}",
                )

            if changes:
                con.execute(
                    """
                    UPDATE assets SET
                        description=?, brand=?, model=?, serial_number=?,
                        current_location=?, department=?, assigned_to=?,
                        purchase_date=?, warranty_expiry=?, status=?, notes=?,
                        updated_at=?
                    WHERE id=?
                    """,
                    (
                        data["description"],
                        data["brand"],
                        data["model"],
                        data["serial_number"],
                        data["current_location"],
                        data["department"],
                        data["assigned_to"],
                        data["purchase_date"],
                        data["warranty_expiry"],
                        data["status"],
                        data["notes"],
                        timestamp,
                        asset_id,
                    ),
                )
                logged = (
                    [change for change in changes if change[0] != "current_location"]
                    if location_changed
                    else changes
                )
                if logged:
                    details = "; ".join(
                        f"{label}: {old or '—'} → {new or '—'}"
                        for _field, label, old, new in logged
                    )
                    audit(con, asset_id, fresh["asset_tag"], "updated", details)

        if not changes:
            flash("No changes were made.", "info")
        else:
            flash(
                "Asset updated."
                + (" Location transfer recorded." if location_changed else ""),
                "success",
            )
        return redirect(url_for("assets.detail", asset_id=asset_id))

    return render_template(
        "assets/form.html",
        heading="Edit asset",
        data=data,
        asset=asset,
        errors={},
        departments=_departments(),
        brands=_brands(),
    )


@bp.post("/<int:asset_id>/delete")
@login_required
def delete(asset_id: int):
    asset = get_asset(asset_id)
    if not asset:
        abort(404)
    confirmation = (request.form.get("confirm_tag") or "").strip()
    if confirmation.upper() != asset["asset_tag"].upper():
        flash("Deletion cancelled — the asset tag you typed did not match.", "error")
        return redirect(url_for("assets.detail", asset_id=asset_id))

    with write_db() as con:
        con.execute("DELETE FROM transfers WHERE asset_id=?", (asset_id,))
        con.execute("DELETE FROM assets WHERE id=?", (asset_id,))
        audit(
            con,
            None,
            asset["asset_tag"],
            "deleted",
            f"Deleted asset {asset['asset_tag']} — {asset['description']}",
        )
    flash(f"Asset {asset['asset_tag']} deleted.", "success")
    return redirect(url_for("assets.index"))


def _rows_for_ids(ids: list[int]) -> list:
    if not ids:
        return []
    ids = ids[:MAX_LABELS]
    placeholders = ",".join("?" for _ in ids)
    return get_db().execute(
        f"SELECT * FROM assets WHERE id IN ({placeholders}) ORDER BY asset_tag",
        ids,
    ).fetchall()


@bp.get("/<int:asset_id>/label")
@login_required
def label(asset_id: int):
    asset = get_asset(asset_id)
    if not asset:
        abort(404)
    pdf = build_labels_pdf([asset])
    return send_file(
        pdf,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=f"{asset['asset_tag']}-label.pdf",
        max_age=0,
    )


@bp.get("/<int:asset_id>/sheet.pdf")
@login_required
def sheet(asset_id: int):
    asset = get_asset(asset_id)
    if not asset:
        abort(404)
    document = build_asset_sheet(asset, get_transfers(asset_id))
    return send_file(
        document,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{asset['asset_tag']}-asset-record.pdf",
        max_age=0,
    )


@bp.get("/labels")
@login_required
def labels():
    ids = []
    for raw in request.args.getlist("ids"):
        try:
            ids.append(int(raw))
        except ValueError:
            continue
    ids = list(dict.fromkeys(ids))[:MAX_LABELS]

    if ids:
        rows = _rows_for_ids(ids)
        if not rows:
            abort(404, description="None of the selected assets were found.")
        name = f"GTB-labels-{len(rows)}.pdf"
    else:
        filters = parse_filters(request.args)
        rows, _total = query_assets(filters, page=None)
        if not rows:
            abort(404, description="No assets matched the current filters.")
        rows = rows[:MAX_LABELS]
        name = "GTB-labels-filtered.pdf"

    pdf = build_labels_pdf(rows)
    return send_file(
        pdf,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=name,
        max_age=0,
    )


@bp.get("/<int:asset_id>/qr.png")
@login_required
def qr(asset_id: int):
    asset = get_asset(asset_id)
    if not asset:
        abort(404)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=12, border=2)
    qr.add_data(asset["asset_tag"])
    qr.make(fit=True)
    image = qr.make_image(fill_color="#12293f", back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)
    return send_file(buffer, mimetype="image/png", max_age=300)
