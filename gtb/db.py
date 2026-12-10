"""SQLite helpers: connection lifecycle, schema and backups."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_tag TEXT UNIQUE NOT NULL,
    tag_location TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    brand TEXT DEFAULT '',
    model TEXT DEFAULT '',
    serial_number TEXT DEFAULT '',
    current_location TEXT NOT NULL,
    department TEXT DEFAULT '',
    assigned_to TEXT DEFAULT '',
    purchase_date TEXT DEFAULT '',
    warranty_expiry TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'In Use',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id INTEGER NOT NULL,
    from_location TEXT NOT NULL,
    to_location TEXT NOT NULL,
    transfer_date TEXT NOT NULL,
    remarks TEXT DEFAULT '',
    FOREIGN KEY(asset_id) REFERENCES assets(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id INTEGER,
    asset_tag TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_assets_location ON assets(current_location);
CREATE INDEX IF NOT EXISTS idx_assets_category ON assets(category);
CREATE INDEX IF NOT EXISTS idx_assets_status ON assets(status);
CREATE INDEX IF NOT EXISTS idx_assets_serial ON assets(serial_number);
CREATE INDEX IF NOT EXISTS idx_assets_assigned ON assets(assigned_to);
CREATE INDEX IF NOT EXISTS idx_assets_warranty ON assets(warranty_expiry);
CREATE INDEX IF NOT EXISTS idx_transfers_asset ON transfers(asset_id);
CREATE INDEX IF NOT EXISTS idx_transfers_date ON transfers(transfer_date);
CREATE INDEX IF NOT EXISTS idx_audit_asset ON audit_log(asset_id);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at);
"""


def connect_db(path: str | Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(path), timeout=20, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA busy_timeout=20000")
    return con


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect_db(current_app.config["DB_PATH"])
    return g.db


def close_db(_exc: BaseException | None = None) -> None:
    con = g.pop("db", None)
    if con is not None:
        con.close()


def init_db(path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = connect_db(path)
    try:
        con.executescript(SCHEMA)
        # Databases created by v1 have no settings table; the schema above adds
        # it.  This is a no-op for current databases.
        con.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES('schema_version', '2')"
        )
    finally:
        con.close()


@contextmanager
def write_db() -> Iterator[sqlite3.Connection]:
    """Explicit write transaction.  Commits on success, rolls back on error."""
    con = get_db()
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.rollback()
        raise
    else:
        con.commit()


def get_setting(key: str, default: str | None = None) -> str | None:
    row = get_db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with write_db() as con:
        con.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def sqlite_backup(db_path: str | Path, dest_path: str | Path) -> None:
    """Consistent online backup (includes WAL content)."""
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(dest_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def auto_backup(app) -> Path | None:
    """Create at most one backup per day; retain the most recent 14."""
    if not app.config.get("AUTO_BACKUP", True):
        return None
    db_path = Path(app.config["DB_PATH"])
    if not db_path.exists() or db_path.stat().st_size == 0:
        return None
    backup_dir = Path(app.config["DATA_DIR"]) / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / f"gtb_assets-{datetime.now():%Y-%m-%d}.db"
    if not dest.exists():
        try:
            sqlite_backup(db_path, dest)
            app.logger.info("Daily database backup written to %s", dest)
        except Exception:  # pragma: no cover - backup must never block startup
            app.logger.exception("Automatic database backup failed")
            return None
    backups = sorted(backup_dir.glob("gtb_assets-*.db"))
    for old in backups[:-14]:
        try:
            old.unlink()
        except OSError:
            pass
    return dest
