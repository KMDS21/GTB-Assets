"""Excel / CSV exports and the CSV import template."""
from __future__ import annotations

import csv
import io
from datetime import datetime

from flask import Blueprint, request, send_file
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .auth import login_required
from .config import CATEGORIES, LOCATIONS, STATUSES, WARRANTY_WINDOW_DAYS
from .db import get_db
from .pdf import build_register_pdf
from .queries import _where, filter_args, parse_filters, query_assets
from .utils import format_datetime, safe_spreadsheet_cell

bp = Blueprint("exports", __name__)

ASSET_COLUMNS = [
    ("Asset Tag", "asset_tag"),
    ("Tag Location", "tag_location"),
    ("Category", "category"),
    ("Description", "description"),
    ("Brand", "brand"),
    ("Model", "model"),
    ("Serial Number", "serial_number"),
    ("Current Location", "current_location"),
    ("Department", "department"),
    ("Assigned To", "assigned_to"),
    ("Purchase Date", "purchase_date"),
    ("Warranty Expiry", "warranty_expiry"),
    ("Status", "status"),
    ("Notes", "notes"),
    ("Created At", "created_at"),
    ("Updated At", "updated_at"),
]

STATUS_FILLS = {
    "In Use": "E3F2E8",
    "In Store": "E4EFF8",
    "Under Repair": "FCF0D8",
    "Disposed": "ECEFF2",
    "Lost": "F9E3E1",
}


def _filter_summary(filters: dict[str, str]) -> str:
    parts = []
    if filters.get("q"):
        parts.append(f"search “{filters['q']}”")
    if filters.get("location"):
        parts.append(filters["location"])
    if filters.get("category"):
        parts.append(filters["category"])
    if filters.get("status"):
        parts.append(filters["status"])
    if filters.get("warranty") == "expiring":
        parts.append(f"warranty within {WARRANTY_WINDOW_DAYS} days")
    elif filters.get("warranty") == "expired":
        parts.append("warranty expired")
    return ", ".join(parts) if parts else "All assets"


def _style_header(ws, row=1, color="12293F") -> None:
    for cell in ws[row]:
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = PatternFill("solid", fgColor=color)
        cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[row].height = 20


def _autosize(ws, minimum=10, maximum=42) -> None:
    for column in ws.columns:
        letter = get_column_letter(column[0].column)
        longest = max(len(str(cell.value or "")) for cell in column)
        ws.column_dimensions[letter].width = max(minimum, min(maximum, longest + 2))


def _put(ws, row: int, column: int, value):
    cell = ws.cell(row=row, column=column)
    value = safe_spreadsheet_cell(value)
    cell.value = value
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        cell.data_type = "s"
    return cell


@bp.get("/export.xlsx")
@login_required
def xlsx():
    filters = parse_filters(request.args)
    rows, total = query_assets(filters, page=None)

    wb = Workbook()
    ws = wb.active
    ws.title = "Asset Register"
    ws.append([label for label, _key in ASSET_COLUMNS])
    _style_header(ws)

    tone_map = {status: STATUS_FILLS.get(status, "FFFFFF") for status in STATUSES}
    for row_index, row in enumerate(rows, start=2):
        for column_index, (_label, key) in enumerate(ASSET_COLUMNS, start=1):
            _put(ws, row_index, column_index, row[key])
        status_cell = ws.cell(row=row_index, column=13)
        fill = tone_map.get(row["status"], "FFFFFF")
        if fill != "FFFFFF":
            status_cell.fill = PatternFill("solid", fgColor=fill)
        ws.cell(row=row_index, column=1).font = Font(bold=True, size=10)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    _autosize(ws)

    # Transfers for the exported asset set.
    where, params = _where(filters)
    transfers = get_db().execute(
        f"""
        SELECT t.transfer_date, t.from_location, t.to_location, t.remarks,
               a.asset_tag, a.description
        FROM transfers t
        JOIN assets a ON a.id = t.asset_id
        WHERE a.id IN (SELECT id FROM assets WHERE {where})
        ORDER BY t.transfer_date DESC, t.id DESC
        """,
        params,
    ).fetchall()
    wt = wb.create_sheet("Transfers")
    wt.append(["Date", "Asset Tag", "Description", "From", "To", "Remarks"])
    _style_header(wt, color="1F6FA8")
    for row_index, transfer in enumerate(transfers, start=2):
        values = [
            transfer["transfer_date"],
            transfer["asset_tag"],
            transfer["description"],
            transfer["from_location"],
            transfer["to_location"],
            transfer["remarks"],
        ]
        for column_index, value in enumerate(values, start=1):
            _put(wt, row_index, column_index, value)
    wt.freeze_panes = "A2"
    wt.auto_filter.ref = wt.dimensions
    _autosize(wt)
    wt.column_dimensions["C"].width = 38
    wt.column_dimensions["F"].width = 38

    # Summary sheet.
    summary = wb.create_sheet("Summary")
    summary["A1"] = "GTB Steel Asset Register"
    summary["A1"].font = Font(bold=True, size=15, color="12293F")
    summary["A2"] = "Generated"
    summary["B2"] = format_datetime(datetime.now().isoformat(timespec="seconds"))
    summary["A3"] = "Filters"
    summary["B3"] = _filter_summary(filters)
    summary["A4"] = "Assets exported"
    summary["B4"] = total

    status_counts = {status: 0 for status in STATUSES}
    for row in get_db().execute(
        f"SELECT status, COUNT(*) AS n FROM assets WHERE {where} GROUP BY status", params
    ):
        status_counts[row["status"]] = row["n"]

    summary["A6"] = "Status"
    summary["B6"] = "Count"
    _style_header(summary, row=6, color="1F6FA8")
    for index, status in enumerate(STATUSES, start=7):
        summary.cell(row=index, column=1, value=status)
        summary.cell(row=index, column=2, value=status_counts[status])

    start = len(STATUSES) + 9
    summary.cell(row=start, column=1, value="Location")
    summary.cell(row=start, column=2, value="Count")
    _style_header(summary, row=start, color="1F6FA8")
    for index, location in enumerate(LOCATIONS, start=start + 1):
        count = get_db().execute(
            f"SELECT COUNT(*) AS n FROM assets WHERE {where} AND current_location=?",
            params + [location],
        ).fetchone()["n"]
        summary.cell(row=index, column=1, value=location)
        summary.cell(row=index, column=2, value=count)

    start = start + len(LOCATIONS) + 2
    summary.cell(row=start, column=1, value="Category")
    summary.cell(row=start, column=2, value="Count")
    _style_header(summary, row=start, color="1F6FA8")
    for index, category in enumerate(CATEGORIES, start=start + 1):
        count = get_db().execute(
            f"SELECT COUNT(*) AS n FROM assets WHERE {where} AND category=?",
            params + [category],
        ).fetchone()["n"]
        summary.cell(row=index, column=1, value=category)
        summary.cell(row=index, column=2, value=count)

    start = start + len(CATEGORIES) + 2
    summary.cell(row=start, column=1, value="Warranty")
    summary.cell(row=start, column=2, value="Count")
    _style_header(summary, row=start, color="1F6FA8")
    warranty_rows = [
        (
            f"Expiring within {WARRANTY_WINDOW_DAYS} days",
            "warranty_expiry <> '' AND warranty_expiry BETWEEN date('now','localtime') "
            "AND date('now','localtime', ?)",
            [f"+{WARRANTY_WINDOW_DAYS} day"],
        ),
        (
            "Expired",
            "warranty_expiry <> '' AND warranty_expiry < date('now','localtime')",
            [],
        ),
    ]
    for index, (label, condition, extra) in enumerate(warranty_rows, start=start + 1):
        count = get_db().execute(
            f"SELECT COUNT(*) AS n FROM assets WHERE {where} AND {condition}",
            params + extra,
        ).fetchone()["n"]
        summary.cell(row=index, column=1, value=label)
        summary.cell(row=index, column=2, value=count)

    summary.column_dimensions["A"].width = 30
    summary.column_dimensions["B"].width = 46
    summary.sheet_view.showGridLines = False

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    filename = f"GTB_Asset_Register_{datetime.now():%Y-%m-%d}.xlsx"
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )


@bp.get("/export.csv", endpoint="csv")
@login_required
def csv_export():
    filters = parse_filters(request.args)
    rows, _total = query_assets(filters, page=None)
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow([label for label, _key in ASSET_COLUMNS])
    for row in rows:
        writer.writerow([safe_spreadsheet_cell(row[key], prefix=True) for _label, key in ASSET_COLUMNS])
    data = io.BytesIO(text.getvalue().encode("utf-8-sig"))
    filename = f"GTB_Asset_Register_{datetime.now():%Y-%m-%d}.csv"
    return send_file(
        data,
        mimetype="text/csv; charset=utf-8",
        as_attachment=True,
        download_name=filename,
    )


@bp.get("/export.pdf", endpoint="pdf")
@login_required
def pdf_export():
    filters = parse_filters(request.args)
    rows, total = query_assets(filters, page=None)
    document = build_register_pdf(rows, filters, total)
    filename = f"GTB_Asset_Register_{datetime.now():%Y-%m-%d}.pdf"
    return send_file(
        document,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
        max_age=0,
    )


@bp.get("/export/template.csv")
@login_required
def template():
    headers = [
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
        "asset_tag",
    ]
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(headers)
    writer.writerow(
        [
            "Head Office - Colombo",
            "IT Hardware",
            "Dell Latitude 5440 laptop",
            "Dell",
            "Latitude 5440",
            "SN-EXAMPLE-001",
            "Head Office - Colombo",
            "IT",
            "A. Perera",
            "2026-01-15",
            "2029-01-15",
            "In Use",
            "Example row — delete before importing",
            "",
        ]
    )
    writer.writerow(
        [
            "Factory - Pannala",
            "General Asset",
            "Steel coil weighing scale",
            "Avery",
            "CUB-500",
            "",
            "Factory - Pannala",
            "Stores",
            "",
            "2025-11-02",
            "2028-11-02",
            "In Use",
            "",
            "",
        ]
    )
    data = io.BytesIO(text.getvalue().encode("utf-8-sig"))
    return send_file(
        data,
        mimetype="text/csv; charset=utf-8",
        as_attachment=True,
        download_name="GTB-asset-import-template.csv",
    )
