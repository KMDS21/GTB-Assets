from __future__ import annotations

import io
import re
from datetime import date, timedelta

import openpyxl

from gtb import create_app
from gtb.db import get_db
from gtb.demo import seed_demo_data

PASSWORD = "test-password-123"
ADMIN_EMAIL = "admin@gtb.com"
DEMO_EMAIL = "demo@asset.com"
DEMO_PASSWORD = "admin123"

ASSET = {
    "tag_location": "Head Office - Colombo",
    "category": "IT Hardware",
    "description": "Dell Latitude 5440 laptop",
    "brand": "Dell",
    "model": "Latitude 5440",
    "serial_number": "SN-001",
    "current_location": "Head Office - Colombo",
    "department": "IT",
    "assigned_to": "A. Perera",
    "purchase_date": "2026-01-15",
    "warranty_expiry": "2029-01-15",
    "status": "In Use",
    "notes": "",
}


def token(client) -> str:
    with client.session_transaction() as session:
        return session.get("_csrf", "")


def sign_in(client, password: str = PASSWORD, email: str = ADMIN_EMAIL):
    client.get("/login")
    return client.post(
        "/login",
        data={"email": email, "password": password, "_csrf": token(client)},
        follow_redirects=False,
    )


def demo_sign_in(client, email: str = DEMO_EMAIL, password: str = DEMO_PASSWORD):
    client.get("/login")
    return client.post(
        "/login",
        data={"email": email, "password": password, "_csrf": token(client)},
        follow_redirects=False,
    )


def create_asset(client, **overrides):
    client.get("/assets/new")
    payload = dict(ASSET)
    payload.update(overrides)
    payload["_csrf"] = token(client)
    return client.post("/assets/new", data=payload, follow_redirects=False)


def edit_asset(client, asset_id: int, **overrides):
    client.get(f"/assets/{asset_id}/edit")
    payload = dict(ASSET)
    payload.update(overrides)
    payload["_csrf"] = token(client)
    return client.post(f"/assets/{asset_id}/edit", data=payload, follow_redirects=False)


def asset_id_from(response) -> int:
    return int(response.headers["Location"].rsplit("/", 1)[-1])


def test_login_required(client):
    for path in ("/", "/assets", "/activity", "/settings"):
        response = client.get(path)
        assert response.status_code == 302
        assert response.headers["Location"].startswith("/login")


def test_login_and_open_redirect_is_blocked(client):
    response = sign_in(client, "wrong-password")
    assert response.status_code == 200
    assert b"Incorrect email or password" in response.data
    # Notifications are shown above the sign-in card, at the top of the page.
    assert b"flashes" in response.data
    assert response.data.index(b"flashes") < response.data.index(b"auth-shell")

    client.get("/login")
    response = client.post(
        "/login?next=https://evil.example/phish",
        data={"email": ADMIN_EMAIL, "password": PASSWORD, "_csrf": token(client)},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/"

    client.get("/login")
    response = client.post(
        "/login?next=//evil.example/phish",
        data={"email": ADMIN_EMAIL, "password": PASSWORD, "_csrf": token(client)},
        follow_redirects=False,
    )
    assert response.headers["Location"] == "/"


def test_csrf_is_required(client):
    response = client.post("/login", data={"password": PASSWORD})
    assert response.status_code == 400
    assert b"security token" in response.data.lower()


def test_create_asset_and_tag_sequences(client, app):
    assert sign_in(client).status_code == 302

    first = create_asset(client, serial_number="SN-001")
    second = create_asset(client, serial_number="SN-002", description="Second laptop")
    factory_general = create_asset(
        client,
        tag_location="Factory - Pannala",
        current_location="Factory - Pannala",
        category="General Asset",
        description="Weighing scale",
        serial_number="",
    )

    assert first.headers["Location"] == "/assets/1"
    assert second.headers["Location"] == "/assets/2"
    assert factory_general.headers["Location"] == "/assets/3"

    detail = client.get("/assets/1")
    assert b"GTB-HO-IT-0001" in detail.data
    detail = client.get("/assets/2")
    assert b"GTB-HO-IT-0002" in detail.data
    detail = client.get("/assets/3")
    assert b"GTB-FCTY-GEN-0001" in detail.data


def test_validation_rejects_missing_fields_and_bad_dates(client):
    sign_in(client)
    response = create_asset(client, description="")
    assert response.status_code == 400
    assert b"Description is required" in response.data

    response = create_asset(
        client,
        description="Bad warranty",
        purchase_date="2026-01-15",
        warranty_expiry="2020-01-15",
    )
    assert response.status_code == 400
    assert b"Warranty expiry cannot be earlier" in response.data

    response = create_asset(client, purchase_date="15/13/2026")
    assert response.status_code == 400
    assert b"not a valid date" in response.data


def test_edit_transfer_records_history_and_keeps_tag(client, app):
    sign_in(client)
    created = create_asset(client, serial_number="SN-010")
    asset_id = asset_id_from(created)
    tag = "GTB-HO-IT-0001"

    response = edit_asset(
        client,
        asset_id,
        current_location="Factory - Pannala",
        assigned_to="B. Silva",
        transfer_remarks="Moved for factory commissioning",
    )
    assert response.status_code == 302

    detail = client.get(f"/assets/{asset_id}")
    assert tag.encode() in detail.data
    assert b"Factory - Pannala" in detail.data
    assert b"Moved for factory commissioning" in detail.data
    assert b"Transfer history" in detail.data
    assert b"B. Silva" in detail.data

    with app.app_context():
        from gtb.db import get_db

        asset = get_db().execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()
        transfer = get_db().execute("SELECT * FROM transfers WHERE asset_id=?", (asset_id,)).fetchone()
        audit = get_db().execute(
            "SELECT * FROM audit_log WHERE asset_id=? AND action='transfer'", (asset_id,)
        ).fetchone()
    assert asset["asset_tag"] == tag
    assert asset["current_location"] == "Factory - Pannala"
    assert transfer["from_location"] == "Head Office - Colombo"
    assert transfer["to_location"] == "Factory - Pannala"
    assert audit is not None


def test_search_filters_and_pagination(client, app):
    sign_in(client)
    create_asset(client, description="Alpha laptop", serial_number="A1")
    create_asset(client, description="Beta monitor", serial_number="B1", category="General Asset")
    create_asset(client, description="Gamma printer", serial_number="C1", category="General Asset")

    response = client.get("/assets?q=Alpha")
    assert b"GTB-HO-IT-0001" in response.data
    assert b"Beta monitor" not in response.data

    response = client.get("/assets?category=General+Asset")
    assert b"Beta monitor" in response.data
    assert b"Alpha laptop" not in response.data

    app.config["PAGE_SIZE"] = 2
    response = client.get("/assets?page=2")
    assert b"Page 2 of 2" in response.data
    assert b"GTB-HO-IT-0001" in response.data
    assert b"GTB-HO-IT-0003" not in response.data


def test_warranty_filter(client):
    sign_in(client)
    soon = (date.today() + timedelta(days=30)).isoformat()
    far = (date.today() + timedelta(days=500)).isoformat()
    create_asset(client, description="Soon expiry", serial_number="W1", warranty_expiry=soon)
    create_asset(client, description="Far expiry", serial_number="W2", warranty_expiry=far)

    response = client.get("/assets?warranty=expiring")
    assert b"Soon expiry" in response.data
    assert b"Far expiry" not in response.data


def test_labels_qr_and_backup(client):
    sign_in(client)
    create_asset(client, serial_number="L1")
    create_asset(client, serial_number="L2", description="Second asset")

    single = client.get("/assets/1/label")
    assert single.status_code == 200
    assert single.mimetype == "application/pdf"
    assert single.data.startswith(b"%PDF")

    sheet = client.get("/assets/1/sheet.pdf")
    assert sheet.status_code == 200
    assert sheet.mimetype == "application/pdf"
    assert sheet.data.startswith(b"%PDF")
    assert "attachment" in sheet.headers["Content-Disposition"]

    bulk = client.get("/assets/labels?ids=1&ids=2")
    assert bulk.status_code == 200
    assert bulk.data.startswith(b"%PDF")
    assert bulk.data.count(b"/Type /Page") == single.data.count(b"/Type /Page") + 1
    assert b"/Count 2" in bulk.data

    qr = client.get("/assets/1/qr.png")
    assert qr.status_code == 200
    assert qr.data.startswith(b"\x89PNG")

    backup = client.get("/settings/backup")
    assert backup.status_code == 200
    assert backup.data.startswith(b"SQLite format 3")


def test_exports(client):
    sign_in(client)
    create_asset(client, serial_number="X1", description="=HYPERLINK(evil)")

    response = client.get("/export.xlsx")
    assert response.status_code == 200
    workbook = openpyxl.load_workbook(io.BytesIO(response.data))
    assert {"Asset Register", "Transfers", "Summary"} <= set(workbook.sheetnames)
    assert workbook["Asset Register"]["A1"].value == "Asset Tag"
    assert workbook["Asset Register"]["A2"].value == "GTB-HO-IT-0001"

    response = client.get("/export.csv")
    assert response.status_code == 200
    text = response.data.decode("utf-8-sig")
    assert "GTB-HO-IT-0001" in text
    assert "'=HYPERLINK(evil)" in text

    response = client.get("/export.pdf")
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data.startswith(b"%PDF")
    assert "attachment" in response.headers["Content-Disposition"]

    filtered = client.get("/export.pdf?q=no-such-asset")
    assert filtered.status_code == 200
    assert filtered.data.startswith(b"%PDF")

    template = client.get("/export/template.csv")
    assert template.status_code == 200
    assert b"tag_location,category,description" in template.data


def test_import_csv_with_validation(client):
    sign_in(client)
    csv_text = "\n".join(
        [
            "tag_location,category,description,brand,model,serial_number,current_location,department,assigned_to,purchase_date,warranty_expiry,status,notes,asset_tag",
            "Head Office,IT,Laptop import,Dell,5440,IMP-1,Colombo,IT,A. Perera,15/01/2026,15/01/2029,In Use,,IMP-TAG-1",
            "Factory - Pannala,Unknown category,Broken row,,,,Factory - Pannala,,,,,,,",
        ]
    )
    response = client.post(
        "/import",
        data={
            "_csrf": token(client),
            "file": (io.BytesIO(csv_text.encode("utf-8")), "assets.csv"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert b"1 asset imported" in response.data
    assert b"category must be" in response.data
    assert b"Rows that need attention" in response.data

    listing = client.get("/assets")
    assert b"Laptop import" in listing.data

    activity = client.get("/activity")
    assert b"Imported" in activity.data

    # Re-importing the same file must not create a duplicate tag.
    response = client.post(
        "/import",
        data={
            "_csrf": token(client),
            "file": (io.BytesIO(csv_text.encode("utf-8")), "assets.csv"),
        },
        content_type="multipart/form-data",
    )
    assert b"No rows were imported" in response.data or b"0 assets imported" in response.data


def test_import_rejects_missing_headers(client):
    sign_in(client)
    response = client.post(
        "/import",
        data={
            "_csrf": token(client),
            "file": (io.BytesIO(b"description,foo\nLaptop,bar\n"), "bad.csv"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert b"Missing required column" in response.data


def test_delete_requires_exact_tag(client, app):
    sign_in(client)
    created = create_asset(client, serial_number="DEL-1")
    asset_id = asset_id_from(created)
    client.get(f"/assets/{asset_id}")

    response = client.post(
        f"/assets/{asset_id}/delete",
        data={"_csrf": token(client), "confirm_tag": "WRONG"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert client.get(f"/assets/{asset_id}").status_code == 200

    response = client.post(
        f"/assets/{asset_id}/delete",
        data={"_csrf": token(client), "confirm_tag": "GTB-HO-IT-0001"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert client.get(f"/assets/{asset_id}").status_code == 404

    with app.app_context():
        from gtb.db import get_db

        assert get_db().execute("SELECT COUNT(*) n FROM assets").fetchone()["n"] == 0
        assert (
            get_db().execute("SELECT COUNT(*) n FROM audit_log WHERE action='deleted'").fetchone()["n"]
            == 1
        )


def test_change_password(client):
    sign_in(client)
    client.get("/settings")
    response = client.post(
        "/settings/password",
        data={
            "_csrf": token(client),
            "current_password": PASSWORD,
            "new_password": "a-new-long-password",
            "confirm_password": "a-new-long-password",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Password updated" in response.data

    client.post("/logout", data={"_csrf": token(client)})
    assert sign_in(client, PASSWORD).status_code == 200
    assert sign_in(client, "a-new-long-password").status_code == 302


def test_password_change_rejects_short_password(client):
    sign_in(client)
    client.get("/settings")
    response = client.post(
        "/settings/password",
        data={
            "_csrf": token(client),
            "current_password": PASSWORD,
            "new_password": "short",
            "confirm_password": "short",
        },
        follow_redirects=True,
    )
    assert b"at least 10 characters" in response.data


def test_lookup_and_health(client):
    sign_in(client)
    created = create_asset(client, serial_number="LOOK-1")
    asset_id = asset_id_from(created)

    response = client.get("/lookup?tag=gtb-ho-it-0001")
    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/assets/{asset_id}")

    missing = client.get("/lookup?tag=NOPE")
    assert missing.status_code == 302
    assert "/assets?q=NOPE" in missing.headers["Location"]

    client.post("/logout", data={"_csrf": token(client)})
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.get_json()["status"] == "ok"


def test_security_headers(client):
    response = client.get("/login")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"]


def test_static_assets_are_not_cached(client):
    # A stale style.css/app.js in a browser cache makes the drawer look broken.
    for path in ("/static/style.css", "/static/app.js"):
        response = client.get(path)
        assert response.status_code == 200
        assert "no-store" in response.headers["Cache-Control"]


def test_settings_page_renders(client):
    sign_in(client)
    response = client.get("/settings")
    assert response.status_code == 200
    assert b"Change password" in response.data
    assert b"Download backup now" in response.data
    assert b"Fixed lists" in response.data


def test_sidebar_navigation_is_present(client):
    sign_in(client)
    page = client.get("/")
    assert b'class="sidebar"' in page.data
    assert b"side-nav" in page.data
    assert b"Dashboard" in page.data
    assert b"Settings" in page.data
    # The sidebar is a drawer on phones and a docked, collapsible panel on desktop.
    assert b"data-sidebar-toggle" in page.data
    assert b'aria-expanded="false"' in page.data
    assert b"data-sidebar-close" in page.data
    assert b"sidebar-scrim" in page.data
    assert b"data-nav-collapse" in page.data
    assert b"data-nav-open" in page.data
    assert b"nav-reopen" in page.data
    assert b"gtb_nav" in page.data


def test_theme_and_password_controls(client):
    # The login page exposes theme + password visibility controls before sign-in.
    page = client.get("/login")
    assert b"data-theme-toggle" in page.data
    assert b"data-password-toggle" in page.data
    assert b"theme-opt-light" in page.data
    assert b"theme-opt-dark" in page.data

    sign_in(client)
    page = client.get("/")
    assert b"data-theme-toggle" in page.data
    assert b"theme-opt-light" in page.data
    assert b"theme-opt-dark" in page.data
    assert b"appbar-brand-text" in page.data
    # The old top search bar is gone; the space shows the project name.
    assert b"data-global-search" not in page.data
    assert b"topsearch-kbd" not in page.data
    assert b'class="topsearch"' not in page.data


def test_theme_choice_applies_to_every_page(client):
    # The theme is a cookie, so every page is rendered in the same mode.
    client.set_cookie("gtb_theme", "dark")
    login_page = client.get("/login")
    assert b'<html lang="en" data-theme="dark">' in login_page.data

    sign_in(client)
    for path in ("/", "/assets", "/settings", "/activity"):
        assert b'<html lang="en" data-theme="dark">' in client.get(path).data

    client.set_cookie("gtb_theme", "light")
    assert b'<html lang="en">' in client.get("/").data


def test_inventory_and_form_ux_hooks(client):
    sign_in(client)
    listing = client.get("/assets")
    assert b"data-auto-filter" in listing.data

    form = client.get("/assets/new")
    assert b"data-tag-preview" in form.data
    assert b"Tag preview" in form.data


def test_flashes_are_dismissible(client):
    sign_in(client)
    create_asset(client, serial_number="FLASH-1")
    page = client.get("/")
    assert b"data-flash" in page.data
    assert b"data-flash-close" in page.data


def make_demo_app(tmp_path, **overrides):
    config = {
        "TESTING": True,
        "DB_PATH": str(tmp_path / "gtb_demo.db"),
        "DATA_DIR": str(tmp_path),
        "SECRET_KEY": "demo-secret-key",
        "ADMIN_PASSWORD": PASSWORD,
        "ADMIN_EMAIL": ADMIN_EMAIL,
        "CSRF_ENABLED": True,
        "LOG_TO_FILE": False,
        "LOG_LEVEL": "WARNING",
        "AUTO_BACKUP": False,
        "DEMO_MODE": True,
        "DEMO_LOGIN": True,
        "DEMO_EMAIL": DEMO_EMAIL,
        "DEMO_PASSWORD": DEMO_PASSWORD,
    }
    config.update(overrides)
    return create_app(config)


def test_demo_mode_is_off_by_default(app, client):
    assert app.config["DEMO_MODE"] is False
    sign_in(client)
    page = client.get("/")
    assert b'class="demo-strip"' not in page.data
    assert b"Demo build" not in page.data


def test_demo_strip_is_shown_only_when_signed_in(tmp_path):
    app = make_demo_app(tmp_path)
    client = app.test_client()

    login_page = client.get("/login")
    assert b'class="demo-strip"' not in login_page.data

    assert demo_sign_in(client).status_code == 302
    for path in ("/", "/assets", "/activity"):
        page = client.get(path)
        assert b'class="demo-strip"' in page.data
        assert b"Demo build" in page.data


def test_demo_login_page_shows_credentials_and_checks_them(tmp_path):
    app = make_demo_app(tmp_path, ADMIN_PASSWORD="")
    client = app.test_client()

    page = client.get("/login")
    assert b'name="email"' in page.data
    assert DEMO_EMAIL.encode() in page.data
    assert DEMO_PASSWORD.encode() in page.data
    assert b"Fill demo credentials" in page.data
    # The generated-password hint is irrelevant on a demo build.
    assert b"initial-admin-password.txt" not in page.data

    wrong_email = demo_sign_in(client, email="someone@example.com")
    assert wrong_email.status_code == 200
    assert b"Incorrect email or password." in wrong_email.data

    wrong_password = demo_sign_in(client, password="not-the-password")
    assert wrong_password.status_code == 200
    assert b"Incorrect email or password." in wrong_password.data

    signed_in = demo_sign_in(client)
    assert signed_in.status_code == 302
    assert signed_in.headers["Location"] == "/"


def test_login_requires_email_in_normal_mode(client):
    page = client.get("/login")
    assert b'name="email"' in page.data
    assert b'name="password"' in page.data
    assert b"Demo account" in page.data

    wrong_email = sign_in(client, email="someone@example.com")
    assert wrong_email.status_code == 200
    assert b"Incorrect email or password." in wrong_email.data

    assert sign_in(client).status_code == 302


def test_demo_login_works_without_demo_mode(app):
    page = app.test_client().get("/login")
    assert b"Demo account" in page.data
    assert DEMO_EMAIL.encode() in page.data
    assert DEMO_PASSWORD.encode() in page.data

    assert sign_in(app.test_client()).status_code == 302
    assert demo_sign_in(app.test_client()).status_code == 302


def test_demo_login_can_be_disabled(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "DB_PATH": str(tmp_path / "no_demo.db"),
            "DATA_DIR": str(tmp_path),
            "SECRET_KEY": "no-demo-secret",
            "ADMIN_PASSWORD": PASSWORD,
            "ADMIN_EMAIL": ADMIN_EMAIL,
            "DEMO_LOGIN": False,
            "LOG_TO_FILE": False,
            "LOG_LEVEL": "WARNING",
            "AUTO_BACKUP": False,
        }
    )
    client = app.test_client()
    page = client.get("/login")
    assert b"Demo account" not in page.data
    assert demo_sign_in(client).status_code == 200
    assert sign_in(client).status_code == 302


def test_demo_mode_seeds_sample_assets_once(tmp_path):
    app = make_demo_app(tmp_path)

    with app.app_context():
        con = get_db()
        assert con.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 26
        statuses = {
            row[0] for row in con.execute("SELECT DISTINCT status FROM assets")
        }
        assert statuses == {"In Use", "In Store", "Under Repair", "Disposed", "Lost"}
        assert con.execute("SELECT COUNT(*) FROM transfers").fetchone()[0] == 3
        assert con.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] >= 29
        tags = [row[0] for row in con.execute("SELECT asset_tag FROM assets")]
        assert all(re.match(r"^GTB-(HO|FCTY)-(IT|GEN)-\d{4}$", tag) for tag in tags)

    # Seeding is idempotent, including across a restart against the same file.
    assert seed_demo_data(app.config["DB_PATH"]) == 0
    make_demo_app(tmp_path)
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 26


def test_demo_seed_does_not_touch_a_populated_database(tmp_path):
    db_path = tmp_path / "existing.db"
    app = create_app(
        {
            "TESTING": True,
            "DB_PATH": str(db_path),
            "DATA_DIR": str(tmp_path),
            "SECRET_KEY": "existing-secret-key",
            "ADMIN_PASSWORD": PASSWORD,
            "LOG_TO_FILE": False,
            "LOG_LEVEL": "WARNING",
            "AUTO_BACKUP": False,
        }
    )
    client = app.test_client()
    sign_in(client)
    create_asset(client, serial_number="REAL-001")

    assert seed_demo_data(db_path) == 0
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 1

