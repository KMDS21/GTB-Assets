"""Application configuration and business constants.

Environment variables are read once at import time.  A local ``.env`` file is
also supported so the app can be configured on Windows without touching system
environment variables.
"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def load_env_file(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE, # comments). Does not override real env."""
    if not path.exists():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_env_file(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


DATA_DIR = Path(os.environ.get("GTB_DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.environ.get("GTB_DB_PATH", DATA_DIR / "gtb_assets.db"))
SECRET_KEY = os.environ.get("GTB_SECRET_KEY", "")
ADMIN_PASSWORD = os.environ.get("GTB_ADMIN_PASSWORD", "")
# Sign-in email paired with the administrator password.
ADMIN_EMAIL = os.environ.get("GTB_ADMIN_EMAIL", "admin@gtb.com")
HOST = os.environ.get("GTB_HOST", "0.0.0.0")
PORT = env_int("PORT", 5000)
# Public demo builds keep no data; seed sample records on every boot.
# Render sets RENDER=true, so a deploy there is a demo build by default.
_ON_RENDER = any(
    os.environ.get(name)
    for name in ("RENDER", "RENDER_SERVICE_ID", "RENDER_EXTERNAL_HOSTNAME")
)
DEMO_SEED = env_bool("GTB_DEMO_SEED", _ON_RENDER)
# The fixed demo sign-in is offered on every install until explicitly disabled.
DEMO_LOGIN = env_bool("GTB_DEMO_LOGIN", True)
# Fixed demo sign-in shown on the login page and accepted on every install.
DEMO_EMAIL = os.environ.get("GTB_DEMO_EMAIL", "demo@asset.com")
DEMO_PASSWORD = os.environ.get("GTB_DEMO_PASSWORD", "admin123")

APP_NAME = "GTB Steel Asset Management"
APP_VERSION = "2.6.3"

# Core lists.  The tag scheme depends on these two dimensions, so they are kept
# fixed in code rather than editable at runtime.
LOCATIONS = ("Head Office - Colombo", "Factory - Pannala")
LOCATION_CODES = {
    "Head Office - Colombo": "HO",
    "Factory - Pannala": "FCTY",
}

CATEGORIES = ("IT Hardware", "General Asset")
CATEGORY_CODES = {
    "IT Hardware": "IT",
    "General Asset": "GEN",
}

STATUSES = ("In Use", "In Store", "Under Repair", "Disposed", "Lost")
STATUS_TONES = {
    "In Use": "ok",
    "In Store": "info",
    "Under Repair": "warn",
    "Disposed": "muted",
    "Lost": "danger",
}
DEFAULT_STATUS = "In Use"

PAGE_SIZE = 25
MAX_PAGE_SIZE = 100
WARRANTY_WINDOW_DAYS = 90
MAX_IMPORT_ROWS = 5000
MAX_LABELS = 500
MAX_UPLOAD_BYTES = 8 * 1024 * 1024

TAG_PREFIX = "GTB"
