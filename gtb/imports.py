"""Bulk CSV import with row-level validation."""
from __future__ import annotations

import csv
import io
import re
import sqlite3

from flask import Blueprint, current_app, render_template, request

from .auth import login_required
from .config import (
    CATEGORIES,
    DEFAULT_STATUS,
    LOCATIONS,
    MAX_IMPORT_ROWS,
    STATUSES,
)
from .db import get_db, write_db
from .utils import (
    TagGenerator,
    audit,
    normalize_category,
    normalize_location,
    normalize_status,
    now_iso,
    parse_date,
)

bp = Blueprint("imports", __name__, url_prefix="/import")

CANONICAL = (
    "asset_tag",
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
)

REQUIRED = ("tag_location", "category", "description", "current_location")

HEADER_ALIASES = {
    "asset_tag": {"asset_tag", "asset_tag_no", "tag", "asset", "asset_id", "asset_number", "asset_no"},
    "tag_location": {"tag_location", "tag_site", "origin", "origin_location", "registered_location"},
    "category": {"category", "asset_category", "type"},
    "description": {"description", "item", "item_description", "asset_description", "name"},
    "brand": {"brand", "make", "manufacturer"},
    "model": {"model", "model_no", "model_number"},
    "serial_number": {"serial_number", "serial", "serial_no", "service_tag"},
    "current_location": {"current_location", "location", "site", "current_site"},
    "department": {"department", "dept", "section"},
    "assigned_to": {"assigned_to", "assigned", "employee", "user", "custodian"},
    "purchase_date": {"purchase_date", "purchased", "purchase", "date_purchased"},
    "warranty_expiry": {"warranty_expiry", "warranty", "warranty_end", "warranty_expiration"},
    "status": {"status", "condition", "state"},
    "notes": {"notes", "remarks", "comment", "comments"},
}

TAG_ALLOWED = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$")
MAX_LENGTHS = {
    "asset_tag": 40,
    "description": 200,
    "brand": 80,
    "model": 80,
    "serial_number": 100,
    "department": 100,
    "assigned_to": 100,
    "notes": 2000,
    "purchase_date": 10,
    "warranty_expiry": 10,
}


def _normalize_header(value: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")
    for canonical, aliases in HEADER_ALIASES.items():
        if key == canonical or key in aliases:
            return canonical
    return key


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _row_value(row: dict[str, str], key: str) -> str:
    return (row.get(key) or "").strip()


@bp.route("", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "GET":
        return render_template("import.html", result=None)

    upload = request.files.get("file")
    if not upload or not upload.filename:
        return render_template(
            "import.html",
            result={"fatal": "Choose a CSV file to import.", "errors": [], "warnings": []},
        ), 400
    if not upload.filename.lower().endswith(".csv"):
        return render_template(
            "import.html",
            result={"fatal": "Only .csv files are supported. Export your spreadsheet as CSV first.", "errors": [], "warnings": []},
        ), 400

    raw = upload.read()
    if not raw:
        return render_template(
            "import.html",
            result={"fatal": "The uploaded file is empty.", "errors": [], "warnings": []},
        ), 400

    text = _decode(raw)
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel

    reader = csv.reader(io.StringIO(text), dialect)
    try:
        raw_headers = next(reader)
    except StopIteration:
        return render_template(
            "import.html",
            result={"fatal": "The file has no header row.", "errors": [], "warnings": []},
        ), 400

    headers = [_normalize_header(h) for h in raw_headers]
    index_map = {}
    for position, header in enumerate(headers):
        if header in CANONICAL and header not in index_map:
            index_map[header] = position

    missing = [name for name in REQUIRED if name not in index_map]
    if missing:
        readable = ", ".join(name.replace("_", " ") for name in missing)
        return render_template(
            "import.html",
            result={
                "fatal": f"Missing required column(s): {readable}. Download the template for the expected format.",
                "errors": [],
                "warnings": [],
            },
        ), 400

    raw_rows = list(reader)
    if len(raw_rows) > MAX_IMPORT_ROWS:
        return render_template(
            "import.html",
            result={
                "fatal": f"The file contains {len(raw_rows):,} rows; the limit is {MAX_IMPORT_ROWS:,}. Split the file and import in batches.",
                "errors": [],
                "warnings": [],
            },
        ), 400

    con = get_db()
    existing_tags = {
        row["asset_tag"].upper()
        for row in con.execute("SELECT asset_tag FROM assets").fetchall()
    }
    existing_serials = {
        row["serial"].lower()
        for row in con.execute(
            "SELECT lower(serial_number) AS serial FROM assets WHERE serial_number <> ''"
        ).fetchall()
    }

    errors: list[dict] = []
    warnings: list[dict] = []
    valid: list[dict] = []
    seen_tags: set[str] = set()
    seen_serials: set[str] = set()

    for row_number, raw_row in enumerate(raw_rows, start=2):
        values = {
            name: (raw_row[position].strip() if position < len(raw_row) else "")
            for name, position in index_map.items()
        }
        if not any(values.values()):
            continue

        problems: list[str] = []
        tag_location = normalize_location(values.get("tag_location", ""))
        if not tag_location:
            problems.append(
                "tag location must be Head Office - Colombo or Factory - Pannala"
            )
        category = normalize_category(values.get("category", ""))
        if not category:
            problems.append("category must be IT Hardware or General Asset")
        current_location = normalize_location(values.get("current_location", ""))
        if not current_location:
            problems.append(
                "current location must be Head Office - Colombo or Factory - Pannala"
            )
        status = normalize_status(values.get("status", "")) if values.get("status") else DEFAULT_STATUS
        if not status:
            problems.append("status is not recognised")

        description = values.get("description", "")
        if not description:
            problems.append("description is required")

        for field, limit in MAX_LENGTHS.items():
            value = values.get(field, "")
            if len(value) > limit:
                problems.append(f"{field.replace('_', ' ')} is longer than {limit} characters")

        purchase_date = ""
        warranty_expiry = ""
        for field, target in (("purchase_date", "purchase"), ("warranty_expiry", "warranty")):
            try:
                parsed = parse_date(values.get(field, ""))
            except ValueError as exc:
                problems.append(str(exc))
                continue
            if target == "purchase":
                purchase_date = parsed
            else:
                warranty_expiry = parsed
        if purchase_date and warranty_expiry and warranty_expiry < purchase_date:
            problems.append("warranty expiry is before the purchase date")

        asset_tag = values.get("asset_tag", "").upper()
        if asset_tag:
            if not TAG_ALLOWED.match(asset_tag):
                problems.append("asset tag contains unsupported characters (use letters, numbers, - . _ /)")
            elif asset_tag in existing_tags:
                problems.append(f"asset tag {asset_tag} already exists")
            elif asset_tag in seen_tags:
                problems.append(f"asset tag {asset_tag} appears more than once in this file")

        serial = values.get("serial_number", "")
        if serial:
            serial_key = serial.lower()
            if serial_key in existing_serials:
                warnings.append(
                    {
                        "row": row_number,
                        "tag": asset_tag or "—",
                        "message": f"serial number “{serial}” already exists in the register",
                    }
                )
            elif serial_key in seen_serials:
                warnings.append(
                    {
                        "row": row_number,
                        "tag": asset_tag or "—",
                        "message": f"serial number “{serial}” appears more than once in this file",
                    }
                )
            seen_serials.add(serial_key)

        if problems:
            errors.append(
                {
                    "row": row_number,
                    "tag": asset_tag or "—",
                    "message": "; ".join(problems),
                }
            )
            continue

        if asset_tag:
            seen_tags.add(asset_tag)

        valid.append(
            {
                "row": row_number,
                "asset_tag": asset_tag,
                "tag_location": tag_location,
                "category": category,
                "description": description,
                "brand": values.get("brand", ""),
                "model": values.get("model", ""),
                "serial_number": serial,
                "current_location": current_location,
                "department": values.get("department", ""),
                "assigned_to": values.get("assigned_to", ""),
                "purchase_date": purchase_date,
                "warranty_expiry": warranty_expiry,
                "status": status,
                "notes": values.get("notes", ""),
            }
        )

    imported = 0
    fatal = ""
    if valid:
        timestamp = now_iso()
        try:
            with write_db() as con:
                generator = TagGenerator(con)
                for item in valid:
                    if item["asset_tag"]:
                        generator.reserve(item["asset_tag"])
                for item in valid:
                    tag = item["asset_tag"] or generator.next(
                        item["tag_location"], item["category"]
                    )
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
                            item["tag_location"],
                            item["category"],
                            item["description"],
                            item["brand"],
                            item["model"],
                            item["serial_number"],
                            item["current_location"],
                            item["department"],
                            item["assigned_to"],
                            item["purchase_date"],
                            item["warranty_expiry"],
                            item["status"],
                            item["notes"],
                            timestamp,
                            timestamp,
                        ),
                    )
                    audit(
                        con,
                        cursor.lastrowid,
                        tag,
                        "imported",
                        f"Imported from {upload.filename} (row {item['row']})",
                    )
                    imported += 1
        except sqlite3.IntegrityError:
            current_app.logger.exception("CSV import failed")
            fatal = "The import was rolled back because of a database conflict. No rows were saved."
            imported = 0
        except Exception:
            current_app.logger.exception("CSV import failed")
            fatal = "The import was rolled back because of an unexpected error. No rows were saved."
            imported = 0

    result = {
        "filename": upload.filename,
        "total_rows": sum(1 for row in raw_rows if any(cell.strip() for cell in row)),
        "imported": imported,
        "skipped": len(errors),
        "errors": errors[:300],
        "error_total": len(errors),
        "warnings": warnings[:300],
        "warning_total": len(warnings),
        "fatal": fatal,
    }
    return render_template("import.html", result=result)
