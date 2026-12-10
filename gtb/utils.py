"""Shared helpers: dates, tags, formatting, audit logging."""
from __future__ import annotations

import math
import re
import secrets
import sqlite3
from datetime import date, datetime
from typing import Iterable, Sequence
from urllib.parse import urlsplit

from flask import request, url_for

from .config import (
    CATEGORIES,
    CATEGORY_CODES,
    DEFAULT_STATUS,
    LOCATIONS,
    LOCATION_CODES,
    STATUSES,
)

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y")
TAG_RE = re.compile(r"^GTB-(HO|FCTY)-(IT|GEN)-(\d{4,})$")
PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def today_iso() -> str:
    return date.today().isoformat()


def parse_date(value) -> str:
    """Return an ISO date string or '' for blank input. Raises ValueError."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return ""
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"'{text}' is not a valid date (use YYYY-MM-DD).")


def format_date(value, fmt: str = "%d %b %Y") -> str:
    if not value:
        return ""
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime(fmt)
    except ValueError:
        return str(value)


def format_datetime(value, fmt: str = "%d %b %Y, %H:%M") -> str:
    if not value:
        return ""
    try:
        return datetime.fromisoformat(str(value)).strftime(fmt)
    except ValueError:
        return str(value)


def days_until(value) -> int | None:
    """Days from today until an ISO date. Negative when in the past."""
    if not value:
        return None
    try:
        target = datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return (target - date.today()).days


def generate_password(groups: int = 4, group_len: int = 4) -> str:
    chunks = [
        "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(group_len))
        for _ in range(groups)
    ]
    return "-".join(chunks)


def safe_next(target: str | None) -> str | None:
    """Only allow same-site relative redirect targets."""
    if not target:
        return None
    target = target.replace("\\", "/").strip()
    if not target.startswith("/") or target.startswith("//"):
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc:
        return None
    return target


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def normalize_choice(value: str, choices: Sequence[str], aliases: dict[str, str] | None = None) -> str | None:
    """Case/punctuation-insensitive match against a fixed list of choices."""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    for choice in choices:
        if raw.lower() == choice.lower():
            return choice
    key = re.sub(r"[^a-z0-9]", "", raw.lower())
    if aliases:
        mapped = aliases.get(key)
        if mapped in choices:
            return mapped
    for choice in choices:
        if re.sub(r"[^a-z0-9]", "", choice.lower()) == key:
            return choice
    return None


LOCATION_ALIASES = {
    "ho": "Head Office - Colombo",
    "headoffice": "Head Office - Colombo",
    "headofficecolombo": "Head Office - Colombo",
    "colombo": "Head Office - Colombo",
    "hocolombo": "Head Office - Colombo",
    "fcty": "Factory - Pannala",
    "factory": "Factory - Pannala",
    "factorypannala": "Factory - Pannala",
    "pannala": "Factory - Pannala",
}
CATEGORY_ALIASES = {
    "it": "IT Hardware",
    "ithardware": "IT Hardware",
    "hardware": "IT Hardware",
    "computer": "IT Hardware",
    "gen": "General Asset",
    "general": "General Asset",
    "generalasset": "General Asset",
    "asset": "General Asset",
}
STATUS_ALIASES = {
    "inuse": "In Use",
    "instore": "In Store",
    "store": "In Store",
    "underrepair": "Under Repair",
    "repair": "Under Repair",
    "disposed": "Disposed",
    "dispose": "Disposed",
    "lost": "Lost",
    "missing": "Lost",
}


def normalize_location(value: str) -> str | None:
    return normalize_choice(value, LOCATIONS, LOCATION_ALIASES)


def normalize_category(value: str) -> str | None:
    return normalize_choice(value, CATEGORIES, CATEGORY_ALIASES)


def normalize_status(value: str) -> str | None:
    return normalize_choice(value, STATUSES, STATUS_ALIASES)


def next_asset_tag(con: sqlite3.Connection, tag_location: str, category: str) -> str:
    prefix = f"GTB-{LOCATION_CODES[tag_location]}-{CATEGORY_CODES[category]}-"
    max_number = 0
    for row in con.execute("SELECT asset_tag FROM assets WHERE asset_tag LIKE ?", (prefix + "%",)):
        suffix = row["asset_tag"][len(prefix):]
        if suffix.isdigit():
            max_number = max(max_number, int(suffix))
    return f"{prefix}{max_number + 1:04d}"


class TagGenerator:
    """Sequential tag allocation for bulk imports.

    Counters are pre-loaded so importing thousands of rows does not run one
    MAX() query per row.  ``reserve`` keeps explicit tags from colliding with
    generated ones.
    """

    def __init__(self, con: sqlite3.Connection):
        self.counters: dict[tuple[str, str], int] = {}
        self.used: set[str] = set()
        for location in LOCATIONS:
            for category in CATEGORIES:
                prefix = f"GTB-{LOCATION_CODES[location]}-{CATEGORY_CODES[category]}-"
                highest = 0
                for row in con.execute(
                    "SELECT asset_tag FROM assets WHERE asset_tag LIKE ?", (prefix + "%",)
                ):
                    suffix = row["asset_tag"][len(prefix):]
                    if suffix.isdigit():
                        highest = max(highest, int(suffix))
                self.counters[(location, category)] = highest

    def reserve(self, tag: str) -> None:
        tag = tag.strip().upper()
        self.used.add(tag)
        match = TAG_RE.match(tag)
        if not match:
            return
        location = next(
            loc for loc, code in LOCATION_CODES.items() if code == match.group(1)
        )
        category = next(
            cat for cat, code in CATEGORY_CODES.items() if code == match.group(2)
        )
        number = int(match.group(3))
        key = (location, category)
        self.counters[key] = max(self.counters.get(key, 0), number)

    def next(self, tag_location: str, category: str) -> str:
        key = (tag_location, category)
        prefix = f"GTB-{LOCATION_CODES[tag_location]}-{CATEGORY_CODES[category]}-"
        number = self.counters.get(key, 0)
        while True:
            number += 1
            tag = f"{prefix}{number:04d}"
            if tag.upper() not in self.used:
                break
        self.counters[key] = number
        self.used.add(tag.upper())
        return tag


def audit(
    con: sqlite3.Connection,
    asset_id: int | None,
    asset_tag: str,
    action: str,
    details: str = "",
) -> None:
    con.execute(
        "INSERT INTO audit_log(asset_id, asset_tag, action, details, created_at) "
        "VALUES(?,?,?,?,?)",
        (asset_id, asset_tag, action, details[:2000], now_iso()),
    )


def safe_spreadsheet_cell(value, prefix: bool = False):
    """Prevent CSV/Excel formula injection while keeping values readable."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return ("'" + value) if prefix else value
    return value


def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def pagination(total: int, page: int, per_page: int, endpoint: str, args: Iterable[tuple[str, str]] | None = None) -> dict:
    pages = max(1, math.ceil(total / per_page))
    page = min(max(1, page), pages)
    base_args = dict(args or [])

    def url(number: int) -> str:
        values = dict(base_args)
        values["page"] = number
        return url_for(endpoint, **values)

    return {
        "total": total,
        "page": page,
        "pages": pages,
        "per_page": per_page,
        "first": 1 if total else 0,
        "last": min(page * per_page, total),
        "has_prev": page > 1,
        "has_next": page < pages,
        "prev_url": url(page - 1) if page > 1 else None,
        "next_url": url(page + 1) if page < pages else None,
        "url": url,
    }
