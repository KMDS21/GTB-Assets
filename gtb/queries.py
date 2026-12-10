"""Read-side queries shared by the UI and exporters."""
from __future__ import annotations

import math
from typing import Any

from .config import (
    CATEGORIES,
    LOCATIONS,
    MAX_PAGE_SIZE,
    PAGE_SIZE,
    STATUSES,
    WARRANTY_WINDOW_DAYS,
)
from .db import get_db
from .utils import escape_like, pagination

SORTS = {
    "newest": "id DESC",
    "oldest": "id ASC",
    "tag": "asset_tag ASC",
    "description": "description COLLATE NOCASE ASC",
    "location": "current_location ASC, description COLLATE NOCASE ASC",
    "warranty": "CASE WHEN warranty_expiry='' THEN 1 ELSE 0 END, warranty_expiry ASC",
}

FILTER_KEYS = ("q", "location", "category", "status", "warranty", "sort")


def parse_filters(args) -> dict[str, str]:
    q = (args.get("q") or "").strip()[:100]
    location = args.get("location") or ""
    category = args.get("category") or ""
    status = args.get("status") or ""
    warranty = args.get("warranty") or ""
    sort = args.get("sort") or "newest"
    return {
        "q": q,
        "location": location if location in LOCATIONS else "",
        "category": category if category in CATEGORIES else "",
        "status": status if status in STATUSES else "",
        "warranty": warranty if warranty in ("expiring", "expired") else "",
        "sort": sort if sort in SORTS else "newest",
    }


def filter_args(filters: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in filters.items() if v and not (k == "sort" and v == "newest")}


def _where(filters: dict[str, str]) -> tuple[str, list[Any]]:
    clauses = ["1=1"]
    params: list[Any] = []

    q = filters.get("q", "")
    if q:
        like = f"%{escape_like(q)}%"
        clauses.append(
            "("
            "asset_tag LIKE ? ESCAPE '\\' OR "
            "description LIKE ? ESCAPE '\\' OR "
            "brand LIKE ? ESCAPE '\\' OR "
            "model LIKE ? ESCAPE '\\' OR "
            "serial_number LIKE ? ESCAPE '\\' OR "
            "assigned_to LIKE ? ESCAPE '\\' OR "
            "department LIKE ? ESCAPE '\\' OR "
            "notes LIKE ? ESCAPE '\\'"
            ")"
        )
        params.extend([like] * 8)

    for key, column in (
        ("location", "current_location"),
        ("category", "category"),
        ("status", "status"),
    ):
        if filters.get(key):
            clauses.append(f"{column}=?")
            params.append(filters[key])

    if filters.get("warranty") == "expiring":
        clauses.append(
            "warranty_expiry <> '' AND warranty_expiry BETWEEN "
            "date('now','localtime') AND date('now','localtime', ?)"
        )
        params.append(f"+{WARRANTY_WINDOW_DAYS} day")
    elif filters.get("warranty") == "expired":
        clauses.append(
            "warranty_expiry <> '' AND warranty_expiry < date('now','localtime')"
        )

    return " AND ".join(clauses), params


def query_assets(
    filters: dict[str, str],
    page: int | None = 1,
    per_page: int = PAGE_SIZE,
) -> tuple[list, int]:
    where, params = _where(filters)
    con = get_db()
    total = con.execute(f"SELECT COUNT(*) AS n FROM assets WHERE {where}", params).fetchone()["n"]

    sql = f"SELECT * FROM assets WHERE {where} ORDER BY {SORTS[filters.get('sort', 'newest')]}"
    if page is not None:
        per_page = min(max(1, per_page), MAX_PAGE_SIZE)
        page = max(1, page)
        pages = max(1, math.ceil(total / per_page))
        page = min(page, pages)
        sql += " LIMIT ? OFFSET ?"
        params = params + [per_page, (page - 1) * per_page]
    return con.execute(sql, params).fetchall(), total


def get_asset(asset_id: int):
    return get_db().execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()


def get_transfers(asset_id: int):
    return get_db().execute(
        "SELECT * FROM transfers WHERE asset_id=? ORDER BY transfer_date DESC, id DESC",
        (asset_id,),
    ).fetchall()


def get_audit(asset_id: int, limit: int = 50):
    return get_db().execute(
        "SELECT * FROM audit_log WHERE asset_id=? ORDER BY id DESC LIMIT ?",
        (asset_id, limit),
    ).fetchall()


def query_activity(q: str = "", action: str = "", page: int = 1, per_page: int = PAGE_SIZE):
    con = get_db()
    clauses = ["1=1"]
    params: list[Any] = []
    if q:
        like = f"%{escape_like(q)}%"
        clauses.append(
            "(asset_tag LIKE ? ESCAPE '\\' OR details LIKE ? ESCAPE '\\' OR action LIKE ? ESCAPE '\\')"
        )
        params.extend([like] * 3)
    if action:
        clauses.append("action=?")
        params.append(action)
    where = " AND ".join(clauses)
    total = con.execute(f"SELECT COUNT(*) AS n FROM audit_log WHERE {where}", params).fetchone()["n"]
    per_page = min(max(1, per_page), MAX_PAGE_SIZE)
    page = max(1, page)
    pages = max(1, math.ceil(total / per_page))
    page = min(page, pages)
    rows = con.execute(
        f"SELECT * FROM audit_log WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page],
    ).fetchall()
    return rows, total


def activity_actions() -> list[str]:
    return [
        row["action"]
        for row in get_db().execute(
            "SELECT DISTINCT action FROM audit_log ORDER BY action"
        ).fetchall()
    ]


def build_pagination(total: int, page: int, per_page: int, endpoint: str, args) -> dict:
    return pagination(total, page, per_page, endpoint, args.items())
