# GTB Steel Asset Management - Version 2.0

A self-hosted browser application for tracking GTB Steel equipment at the
Head Office (Colombo) and the Factory (Pannala). It runs on one Windows PC or
server and is used by other computers through the company network.

Version 2 is a full rebuild of version 1. It keeps the existing SQLite data
file (`data\gtb_assets.db`) and the same `assets` / `transfers` tables, so the
old register is upgraded in place the first time v2 starts - no data migration
step is required.

For the full picture - the project idea, every feature, how the features relate
to each other, the data model, user journeys and the module map - see
**[PROJECT.md](PROJECT.md)**.

---

## 1. What the system does

- Permanent asset tags generated automatically:
  - `GTB-HO-IT-0001`   Head Office, IT Hardware
  - `GTB-HO-GEN-0001`  Head Office, General Asset
  - `GTB-FCTY-IT-0001` Factory, IT Hardware
  - `GTB-FCTY-GEN-0001` Factory, General Asset
- Register, search, filter, sort and edit assets
- Location transfers with a permanent transfer history; the asset tag never changes
- Printable 90 x 50 mm PDF labels with QR code and Code 128 barcode
- Bulk label printing for selected assets or the current filter
- Excel (`.xlsx`), CSV and PDF export, including a transfers sheet and summary
- Per-asset PDF record sheet with QR code, details and transfer history
- CSV bulk import with row-level validation and duplicate-tag protection
- Warranty reminders on the dashboard (90-day window)
- Full audit trail of every create, edit, transfer, import and delete
- Safe delete that requires typing the exact asset tag
- Daily automatic database backups plus on-demand backup download
- Email and password administrator sign-in with CSRF protection and throttling
- Light/dark theme switch and dismissible notifications
- Health endpoint (`/healthz`) for monitoring

---

## 2. Quick start on Windows

1. Install Python 3.11 or newer from https://www.python.org/downloads/
   and tick **Add Python to PATH** during installation.
2. Copy this folder to the server PC, for example `C:\GTBAssetSystem`.
3. Double-click **`START-WINDOWS.bat`**.
   - It creates `.venv`, installs the requirements and starts the server.
4. On the server, open http://127.0.0.1:5000
5. On other company computers, open `http://SERVER-IP:5000`
   (find the IP with `ipconfig`).

### First sign-in

Sign in with the administrator email (`admin@gtb.com` by default, change it with
`GTB_ADMIN_EMAIL`) and the password below. The fixed demo sign-in
(`demo@asset.com` / `admin123`) is also shown on the page and works on every
install until you set `GTB_DEMO_LOGIN=false`.

- If you set `GTB_ADMIN_PASSWORD` (in `.env` or as an environment variable),
  use that password.
- Otherwise the app generates a password on first run, prints it in the console
  and saves it to `data\initial-admin-password.txt`.
- Sign in, open **Settings -> Change password**, set your own password, then
  delete `data\initial-admin-password.txt`.

### Manual start (alternative)

```bat
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

The server uses **Waitress** (a production WSGI server). If Waitress is missing
the app falls back to the Flask development server, which is only suitable for
testing.

---

## 3. Configuration

Settings can come from a `.env` file (copy `.env.example` to `.env`) or from
real environment variables. Real environment variables win.

| Variable | Default | Purpose |
| --- | --- | --- |
| `GTB_DATA_DIR` | `<project>\data` | Database, backups, logs and password file |
| `GTB_DB_PATH` | `<data>\gtb_assets.db` | SQLite database file |
| `GTB_SECRET_KEY` | auto-generated | Signs session cookies |
| `GTB_ADMIN_PASSWORD` | auto-generated | Only used to bootstrap the very first password |
| `GTB_ADMIN_EMAIL` | `admin@gtb.com` | Email required on the sign-in form |
| `GTB_DEMO_LOGIN` | `true` | Offer the fixed demo sign-in on every install |
| `GTB_HOST` | `0.0.0.0` | Network interface to bind |
| `PORT` | `5000` | TCP port |
| `GTB_SESSION_HOURS` | `12` | Session lifetime |
| `GTB_COOKIE_SECURE` | `false` | Send cookies only over HTTPS |
| `GTB_PREFER_HTTPS` | `false` | Emit HSTS headers |
| `GTB_PROXY_FIX` | `false` | Trust X-Forwarded-* from a reverse proxy |
| `GTB_DEMO_SEED` | `false` | Demo builds only: seed sample assets into an empty database |
| `GTB_DEMO_EMAIL` | `demo@asset.com` | Demo sign-in email shown on the login page |
| `GTB_DEMO_PASSWORD` | `admin123` | Demo sign-in password shown on the login page |

The locations, categories, statuses, warranty window and page size are fixed in
`gtb\config.py` because the tag scheme depends on them. Changing them after
data exists would break tags, so edit that file only with care.

---

## 4. Daily use

### Interface
The navigation is fixed to the left of the page on desktop, so it is always
visible while you work. Use the chevron on the panel's right edge to collapse
it; a matching tab, centred on the left edge, brings it back. On phones and
narrow windows the panel becomes a slide-in drawer opened from the menu button
and closed with the X, the Esc key, or the dimmed page behind it. The top bar shows the sun/moon theme switch and the
project name. The switch works on every page (including sign-in); the active
mode is highlighted and your choice is remembered until you switch back.
Notifications can be dismissed with the close button; success and info
messages also clear automatically.

Search and filtering live on the **All Assets** page.

### Register an asset
Use **Add asset**. Choose the tag location and category to set the permanent
tag prefix; the number is assigned when you save.

### Move an asset
Open the asset, click **Edit / transfer**, change **Current location**, add an
optional remark and save. A transfer row and an audit entry are created
automatically.

### Print labels
- One asset: open the asset and click **Print label**.
- Several assets: tick them in the inventory and click **Print selected**.
- A whole filtered set: click **Print filtered**.
Print the PDF at actual size (90 x 50 mm) and disable "fit to page".

### Import
Open **Import**, download the CSV template, fill it in and upload it. Required
columns are `tag_location`, `category`, `description` and `current_location`.
Each row is validated before anything is saved; bad rows are listed with the
reason and skipped. Leave `asset_tag` blank to generate tags automatically.

### Export
Use the **Excel**, **CSV** or **PDF** buttons on the inventory page. The Excel
workbook contains the asset register, the matching transfers and a summary
sheet; the PDF is a print-ready A4 register of the current filter. Open an asset
and choose **Download PDF** for a single-asset record sheet with its QR code and
transfer history.

### Backups
A consistent SQLite backup is written once per day to `data\backups` and the
last 14 are kept. Use **Settings -> Download backup now** for an immediate copy.
Restore by stopping the app and replacing `data\gtb_assets.db` with a backup of
the same name.

---

## 5. Deployment and security notes

- Run the app on **one always-on server/PC**. Other offices use a browser; never
  open the SQLite file from a shared network drive.
- Keep port 5000 on the private company network only. Do not expose it directly
  to the public internet.
- For access from another site, use the company VPN or a reverse proxy with
  HTTPS. If a proxy is used, set `GTB_PROXY_FIX=true`.
- Allow inbound TCP 5000 only from trusted addresses in Windows Firewall.
- Copy backups to another machine or cloud storage regularly; backups on the
  same disk do not protect against disk failure.
- The system uses a single shared administrator password (as in v1). Individual
  user accounts and roles are a suggested next phase.

### Free online demo (Render)

The `demo` branch can publish a public preview on Render's free tier without
touching the office database. `render.yaml` describes the service: on Render,
choose **New -> Blueprint**, point it at this repository and apply.

- The login page shows the demo account: `demo@asset.com` / `admin123`.
  `GTB_DEMO_EMAIL` and `GTB_DEMO_PASSWORD` override those values.
- `GTB_DEMO_SEED=1` fills an empty database with 26 sample assets and their
  history on every boot, so the demo never looks empty.
- `GTB_PROXY_FIX`, `GTB_COOKIE_SECURE` and `GTB_PREFER_HTTPS` are already set
  for Render's HTTPS proxy.
- The free tier has no persistent disk. The demo database is rebuilt when the
  service restarts, and the service sleeps after about 15 idle minutes, so the
  next visit can take 30-60 seconds to wake up.
- Uploads and backups are discarded on restart. Never enter real asset data
  into the demo link.
- On Render, choose **New -> Blueprint** and select the `demo` branch; Render
  reads `render.yaml` from whichever branch you pick. Merge `demo` into `main`
  once the preview is approved.

Demo mode is off by default and the seeding only ever runs on an empty
database, so the office installation keeps using `data\gtb_assets.db`
unchanged.

---

## 6. Project layout

```
app.py                 Waitress entry point (python app.py)
PROJECT.md             Project idea, feature map, data model and architecture
START-WINDOWS.bat      One-click Windows launcher
requirements.txt       Runtime dependencies
requirements-dev.txt   Test dependencies (pytest)
.env.example           Configuration template
render.yaml            Free Render demo blueprint (optional)
gtb\
  __init__.py          App factory, logging, security headers, error pages
  config.py            Environment handling and fixed business lists
  db.py                SQLite connections, schema, transactions, backups
  demo.py              Sample data for the public demo build
  auth.py              Login, CSRF, throttling, password bootstrap
  utils.py             Tags, dates, audit logging, pagination helpers
  queries.py           Shared list/filter/sort/activity queries
  assets.py            CRUD, transfers, labels, QR, delete
  dashboard.py         Dashboard, activity log, lookup, health
  exports.py           XLSX/CSV/PDF export and import template
  imports.py           CSV import and validation
  labels.py            90 x 50 mm PDF label renderer
  pdf.py               A4 register and asset record PDFs
  settings.py          Password change and backups
templates\             Jinja pages
static\                Offline CSS, JS and SVG favicon
tests\                 pytest suite
data\                  Created at runtime (database, backups, logs, secret)
```

---

## 7. Tests

```bat
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

The suite covers authentication, CSRF, open-redirect blocking, tag sequences,
validation, transfers and audit logging, filters/pagination, warranty filters,
labels/QR/backup, exports, CSV import, delete confirmation, password change,
lookup, health checks and security headers.

---

## 8. Troubleshooting

- **"Address already in use"** - another copy is running, or change `PORT`.
- **Other computers cannot connect** - check Windows Firewall inbound rule for
  the chosen port and that both PCs are on the same network/VPN.
- **Forgot the password** - stop the app, delete the
  `admin_password_hash` row from the `settings` table (or restore a backup) and
  set `GTB_ADMIN_PASSWORD` before starting again.
- **Label prints too large/small** - print at 100% / actual size, not "fit".
- **Database looks locked** - ensure only the web app opens the file and that
  it is not on a network share.

---

## 9. Upgrading from version 1

1. Back up `data\gtb_assets.db`.
2. Replace the v1 program files with this folder, keeping `data\gtb_assets.db`.
3. Start with `START-WINDOWS.bat`.
4. v2 adds the `audit_log` and `settings` tables and indexes automatically.
   Existing assets and transfers are preserved and immediately searchable.
5. Sign in, change the password and print a test label.
