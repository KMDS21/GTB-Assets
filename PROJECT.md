# GTB Steel — Asset Management System

**Project guide: idea, features, feature relationships, data model and architecture.**

| | |
|---|---|
| Application | GTB Steel Asset Management (`GTB Steel · Asset Management`) |
| Current version | 2.6.3 |
| Type | Self-hosted web application (Flask + SQLite) |
| Users | One shared administrator account (v2 scope) |
| Sites | Head Office — Colombo · Factory — Pannala |
| Runtime | Python 3.11+ · Waitress · SQLite (WAL) · no internet access needed |
| Public demo | Render free tier, branch `demo` (`render.yaml`) |

---

## 1. The project idea

GTB Steel keeps physical equipment at two sites: the **Head Office in Colombo** and
the **Factory in Pannala**. Before this system, the register lived in a spreadsheet,
which made it hard to answer everyday questions:

- Where is this laptop / machine right now?
- Who is responsible for it?
- When did it move between the office and the factory, and why?
- Which warranties are about to expire?
- What was changed, by whom and when?
- Can we print a durable tag that a phone or scanner can read?

**The idea:** one small, offline-capable web application that owns the whole life
of an asset — from registration and a permanent tag, through moves and repairs,
to disposal — and leaves an audit trail behind every action. Every asset gets a
permanent identity (`GTB-HO-IT-0042`) that never changes, even when the asset
moves. A QR code and barcode on a printed label connect the physical item back to
its digital record.

**Design principles**

1. **One source of truth** — a single SQLite file on one always-on server.
2. **Tags are permanent** — moving an asset never changes its tag.
3. **Everything is auditable** — create, edit, transfer, import, delete.
4. **Works without the internet** — CSS, JS, fonts and images are all local.
5. **Fast on a factory LAN** — server-rendered pages, no SPA, no build step.
6. **Safe by default** — CSRF protection, login throttling, typed confirmation
   for deletion, automatic backups.
7. **Demo without risk** — the public preview runs the same code with sample data,
   and never touches the office database.

---

## 2. Feature catalogue

### 2.1 Asset register (core)

| Feature | Where | What it does |
|---|---|---|
| Register an asset | **Register Asset** / `Add asset` | Form with validation; tag prefix chosen from site + category; sequence number assigned on save |
| Automatic permanent tags | on create | `GTB-{site}-{category}-{0001}` — e.g. `GTB-FCTY-IT-0007` |
| Inventory list | **All Assets** | Paginated table (25/page), status chips, warranty warnings |
| Search | inventory | Free text across tag, description, brand, model, serial, assignee, department, notes |
| Filters | inventory | Location, category, status, warranty state (expiring / expired) |
| Sorting | inventory | Newest, oldest, tag, description, location, warranty |
| Auto-apply filters | inventory | Dropdown filters submit on change (JS enhancement) |
| Asset detail | asset page | Full record, QR code, warranty countdown, duplicate-serial warning, transfer history, activity |
| Edit asset | asset page | Field-level validation; changed fields are diffed into the audit log |
| Duplicate serial detection | detail page | Warns when another asset shares the same serial number (case-insensitive) |
| Safe delete | detail page | Requires typing the exact asset tag; removes transfers; keeps an audit entry |

### 2.2 Movement and lifecycle

| Feature | Where | What it does |
|---|---|---|
| Location transfer | **Edit / transfer** | Changing **Current location** writes a `transfers` row + audit entry automatically |
| Transfer remarks | transfer form | Optional reason recorded with the move (max 300 chars) |
| Transfer history | asset page | Every move: date, from, to, remarks |
| Status tracking | register/edit | `In Use`, `In Store`, `Under Repair`, `Disposed`, `Lost` (colour-coded) |
| Warranty tracking | register/edit | Purchase date + warranty expiry; expiry cannot precede purchase |
| Warranty watch | dashboard + sidebar | Assets expiring within **90 days**, plus expired count |
| Unassigned count | dashboard | Assets with no assignee, excluding disposed/lost |

### 2.3 Labels and physical identity

| Feature | Where | What it does |
|---|---|---|
| Single label | asset page / list row | 90 × 50 mm PDF with QR + Code 128 barcode |
| Bulk labels | inventory | Tick assets → **Print selected** |
| Filtered labels | inventory | **Print filtered** — one label per asset in the current filter |
| QR image | asset page | PNG QR encoding the asset tag |
| QR lookup | `/lookup?tag=…` | Redirects a scanned tag to the asset record; falls back to search |
| Asset record PDF | asset page | A4 portrait sheet: details, QR, notes, transfer history |

### 2.4 Reporting and export

| Feature | Where | What it does |
|---|---|---|
| Excel export | inventory / sidebar | `.xlsx` with **Asset Register**, **Transfers** and **Summary** sheets, styled headers, status colours, freeze panes, auto-filter |
| CSV export | inventory | UTF-8 (BOM) CSV of the current filter; formula-injection safe |
| PDF register | inventory | A4 landscape, print-ready table of the current filter |
| Dashboard KPIs | dashboard | Total, in use, warranty watch, under repair; location/category breakdown bars |
| Recent activity | dashboard | Latest assets, transfers and audit entries |
| Activity log | **Activity Log** | Paginated, searchable audit trail (`created`, `updated`, `transfer`, `imported`, `deleted`) |

### 2.5 Bulk import

| Feature | Where | What it does |
|---|---|---|
| CSV import | **Import Data** | Upload `.csv`, per-row validation, all-or-nothing save |
| Template download | Import page | Header + two example rows |
| Header aliases | importer | Accepts `serial`, `serial_no`, `service_tag`, `location`, `site`, `make`, etc. |
| Smart normalisation | importer | Case/punctuation-insensitive site, category and status (`ho`, `pannala`, `repair`, `missing`, …) |
| Duplicate protection | importer | Existing / in-file duplicate tags are errors; duplicate serials are warnings |
| Row limits | importer | Max 5,000 rows, 8 MB upload; first 300 errors/warnings shown |
| Encoding tolerance | importer | UTF-8 (with BOM), CP1252, Latin-1; delimiter sniffing (`,` `;` tab) |
| Audit per row | importer | Each imported asset logs `imported` with file name and row number |

### 2.6 Administration and assurance

| Feature | Where | What it does |
|---|---|---|
| Email + password sign-in | `/login` | Single administrator; generic failure message |
| Login throttling | auth | 5 failed attempts → 15-minute lockout per IP |
| CSRF protection | all POSTs | Per-session token, checked on every mutating request |
| Session control | cookies | HttpOnly, SameSite=Lax, 12 h default (`GTB_SESSION_HOURS`), secure option |
| Password change | **Settings** | Current-password check, 10-char minimum, confirmation, removes bootstrap file |
| First-run password | startup | Console banner + `data\initial-admin-password.txt` when none is configured |
| Automatic backups | startup | One consistent SQLite backup per day, last 14 kept |
| Download backup | **Settings** | On-demand `.db` copy |
| Health endpoint | `/healthz` | JSON: status, database, asset count, version |
| Security headers | every response | CSP, `X-Frame-Options`, `nosniff`, referrer policy, permissions policy, HSTS behind HTTPS |
| Error pages | 400/403/404/413/500 | Friendly page with request ID for support |
| Theme | all pages | Light/dark switch, remembered in cookie + localStorage |

### 2.7 Demo build

| Feature | Where | What it does |
|---|---|---|
| Sample data | `gtb/demo.py` | 26 assets across both sites, 3 transfers, 2 status updates — seeded only into an empty DB |
| Demo banner | signed-in pages | "Demo build — sample data resets when the service restarts." |
| Demo account on login | login page | `demo@asset.com` / `admin123`, with a **Fill demo credentials** button |
| Demo settings card | Settings | Shows the fixed credentials; password change disabled |
| Demo-by-default on Render | `config.py` | `RENDER`/`RENDER_SERVICE_ID`/`RENDER_EXTERNAL_HOSTNAME` turns seeding on automatically |
| Switch off | env | `GTB_DEMO_LOGIN=false`, `GTB_DEMO_SEED=false` |

---

## 3. How the features relate

The system is built around **one central record** — the asset — and every other
feature either feeds it, reads it, or records what happened to it.

```mermaid
flowchart LR
    subgraph Input
        A[Register asset form]
        B[CSV import]
        C[Edit / transfer]
        D[Delete with tag confirmation]
    end

    subgraph Core["Asset record (assets)"]
        E[Permanent tag<br/>site + category + sequence]
        F[Current location<br/>status + assignee]
        G[Warranty dates<br/>purchase + expiry]
    end

    subgraph History
        H[transfers<br/>from → to + remarks]
        I[audit_log<br/>created / updated / transfer / imported / deleted]
    end

    subgraph Output
        J[Inventory list + filters]
        K[Dashboard KPIs + warranty watch]
        L[Labels: QR + barcode]
        M[PDF record sheet]
        N[Excel / CSV / PDF export]
        O[QR tag lookup]
    end

    subgraph Admin
        P[Settings: password + backups]
        Q[Health endpoint]
    end

    A --> E --> L
    A --> F
    A --> I
    B --> E
    B --> I
    C --> F
    C --> H --> I
    D --> I
    F --> J --> N
    F --> K
    G --> K
    E --> J
    E --> O --> E
    L --> O
    H --> M
    I --> J
    I --> K
    P -.backup.-> Core
    Q -.reads.-> Core
```

**Key relationships in words**

- A **tag** is derived from the *tag location* and *category* at creation time and
  never recalculated. Editing an asset keeps its original `tag_location` and
  `category` prefix — only the current location changes.
- A **transfer** only exists because an asset moved. Changing **Current location**
  is the single trigger; direct transfer rows are never created by hand.
- The **audit log** is append-only and stores the tag as text as well as the ID, so
  deleted assets still leave a readable trail (`asset_id` becomes `NULL`).
- **Labels, exports and the dashboard all read the same filtered query**
  (`gtb/queries.py`), so what you see on screen is exactly what you print or export.
- **Import and manual registration share the same tag allocator** (`next_asset_tag`
  / `TagGenerator`), which is why explicit tags in a CSV never collide with
  generated ones.
- **Warranty watch** is a filter over `warranty_expiry` with a fixed 90-day window;
  the dashboard, the inventory filter, the PDF and the Excel summary all use that
  same constant (`WARRANTY_WINDOW_DAYS`).
- **Demo mode** is a wrapper around the same app: it only seeds an empty database
  and swaps the sign-in check / banner. No business logic is duplicated.

### Feature dependency table

| Feature | Depends on | Feeds into |
|---|---|---|
| Registration | tag generator, validation | labels, inventory, dashboard, audit |
| Transfer | existing asset, current location | transfer history, audit, dashboard |
| Delete | exact tag confirmation | audit (orphan entry), transfers cleanup |
| Search / filter / sort | `query_assets()` | inventory, labels, exports, PDF |
| Warranty watch | `warranty_expiry`, 90-day window | dashboard, inventory filter, exports |
| Labels | asset fields, QR/barcode libs | printed physical tags |
| QR lookup | `assets.asset_tag` lookup | asset detail / search fallback |
| Export | same filtered query | Excel/CSV/PDF files |
| Import | tag generator, normalisers, validation | assets, audit, inventory |
| Dashboard | assets + transfers + audit | KPIs, recent lists |
| Activity log | `audit_log` | compliance / troubleshooting |
| Settings | password hash, DB path, backups | login, backup files |
| Demo | seed data, demo credentials | public preview only |

---

## 4. Data model

SQLite file: `data/gtb_assets.db` (WAL mode, foreign keys on).

```mermaid
erDiagram
    assets ||--o{ transfers : "has moves"
    assets ||--o{ audit_log : "has history"

    assets {
        INTEGER id PK
        TEXT asset_tag UK "GTB-HO-IT-0001"
        TEXT tag_location "site at registration"
        TEXT category "IT Hardware | General Asset"
        TEXT description
        TEXT brand
        TEXT model
        TEXT serial_number
        TEXT current_location "site now"
        TEXT department
        TEXT assigned_to
        TEXT purchase_date "ISO date"
        TEXT warranty_expiry "ISO date"
        TEXT status "In Use | In Store | Under Repair | Disposed | Lost"
        TEXT notes
        TEXT created_at
        TEXT updated_at
    }

    transfers {
        INTEGER id PK
        INTEGER asset_id FK "assets.id ON DELETE CASCADE"
        TEXT from_location
        TEXT to_location
        TEXT transfer_date
        TEXT remarks
    }

    audit_log {
        INTEGER id PK
        INTEGER asset_id "nullable after delete"
        TEXT asset_tag "kept as text"
        TEXT action "created|updated|transfer|imported|deleted"
        TEXT details
        TEXT created_at
    }

    settings {
        TEXT key PK "schema_version, admin_password_hash"
        TEXT value
    }
```

### Table notes

| Table | Purpose | Deletion behaviour |
|---|---|---|
| `assets` | The register itself. Every field is a plain text column; dates are ISO `YYYY-MM-DD`. | Deleting requires typing the tag; transfers are removed explicitly. |
| `transfers` | Immutable movement history. Written by edits that change `current_location`. | Removed with the asset (and by explicit `DELETE` in the delete route). |
| `audit_log` | Append-only trail of every action, including deletes. | Never deleted by the app. |
| `settings` | Key/value store: `schema_version`, `admin_password_hash`. | Survives restarts. |

### Indexes

`current_location`, `category`, `status`, `serial_number`, `assigned_to`,
`warranty_expiry`, plus `transfers(asset_id, transfer_date)` and
`audit_log(asset_id, created_at)` — chosen for the dashboard, filters and history
queries that run most often.

### Tag scheme

```
GTB - {site}     - {category} - {sequence}
      HO  | FCTY   IT | GEN      0001, 0002, …
```

| Dimension | Values | Code |
|---|---|---|
| Tag location | Head Office - Colombo | `HO` |
| Tag location | Factory - Pannala | `FCTY` |
| Category | IT Hardware | `IT` |
| Category | General Asset | `GEN` |

- The next number is the highest existing number for that `site + category`
  prefix plus one, zero-padded to four digits.
- `TagGenerator` keeps counters in memory during bulk imports and reserves explicit
  tags first, so a 5,000-row file needs no per-row `MAX()` query.
- Because the prefix depends on fixed lists, locations and categories are
  constants in `gtb/config.py`, not user-editable data.

---

## 5. Main user journeys

### 5.1 Register and tag an asset

1. **Register Asset** → choose tag location + category (the tag preview updates).
2. Fill description, brand/model, serial, location, department, assignee, dates.
3. Save → tag is allocated, asset row + `created` audit entry written.
4. Open the asset → **Print label** → stick the 90 × 50 mm label on the item.
5. Scan the QR later → `/lookup?tag=…` → asset record.

### 5.2 Move an asset between sites

1. Open the asset → **Edit / transfer**.
2. Change **Current location**, add a remark.
3. Save → `transfers` row + `transfer` audit entry; tag stays the same.
4. The move appears in the asset's transfer history and the dashboard feed.

### 5.3 Inventory review and reporting

1. **All Assets** → search/filter (e.g. *Factory* + *Under Repair*).
2. Print labels for the filtered set, or export the same set to Excel/CSV/PDF.
3. **Activity Log** → search by tag or action to see every change.

### 5.4 Bulk load an existing spreadsheet

1. **Import Data** → download the CSV template.
2. Fill it in (required: `tag_location`, `category`, `description`,
   `current_location`); leave `asset_tag` blank to auto-generate.
3. Upload → every row is validated; bad rows are listed and skipped; valid rows are
   saved in a single transaction with an audit entry each.

### 5.5 Warranty follow-up

1. Dashboard shows assets expiring within 90 days and the expired total.
2. Click through to the filtered inventory; export or print as needed.

---

## 6. Architecture

```
Browser (LAN)
   │  HTTP
   ▼
Waitress (4 threads)  ← app.py
   │
   ▼
Flask app factory (gtb/__init__.py)
   ├── blueprints: auth · main · assets · exports · imports · settings
   ├── before_request: CSRF + request ID
   ├── after_request: security headers + no-store caching
   ├── error handlers: 400/403/404/413/500
   └── Jinja templates + local static assets
   │
   ▼
SQLite (WAL)  data/gtb_assets.db
   ├── backups/  daily copies (14 retained)
   ├── logs/     rotating app.log
   └── secret_key (if no GTB_SECRET_KEY)
```

### Technology choices

| Layer | Choice | Why |
|---|---|---|
| Web framework | Flask 3 | Small, predictable, easy to audit |
| Server | Waitress | Pure-Python production WSGI server for Windows |
| Database | SQLite (WAL) | Single-file, backup-friendly, no DB service |
| Templates | Jinja2 | Server-rendered, no JS build step |
| Styling | Hand-written CSS + tokens | Offline, light/dark themes |
| JS | ~300 lines, progressive enhancement | Works without JS; CSP-safe |
| Labels | reportlab + qrcode + python-barcode | Print-ready PDFs |
| Spreadsheets | openpyxl | Styled `.xlsx` export |
| Tests | pytest | Route-level and data-level checks |

### Request lifecycle

1. `before_request` assigns a request ID and creates the CSRF token.
2. `auth.protect` checks the CSRF token on `POST`/`PUT`/`PATCH`/`DELETE`.
3. Route (`login_required`) reads/writes through `get_db()`.
4. Audited writes happen inside `write_db()` (`BEGIN IMMEDIATE` → commit/rollback).
5. Template renders with fixed lists and helpers injected as globals.
6. `after_request` adds security headers, `no-store` for HTML/static, request ID.

### Module map

| File | Responsibility |
|---|---|
| `app.py` | Entry point; Waitress with Flask fallback |
| `gtb/__init__.py` | App factory, config wiring, logging, headers, error pages, template globals |
| `gtb/config.py` | `.env` loading, env vars, fixed lists, tag codes, version |
| `gtb/db.py` | Connections, schema, indexes, write transactions, settings, backups |
| `gtb/auth.py` | Login, demo/admin checks, CSRF, throttling, password bootstrap |
| `gtb/utils.py` | Dates, tag generation (`TagGenerator`), normalisers, audit, pagination, safe redirects |
| `gtb/queries.py` | Shared filters, sorting, pagination, asset/transfer/audit reads |
| `gtb/assets.py` | List, detail, create, edit/transfer, delete, labels, QR, record sheet |
| `gtb/dashboard.py` | Dashboard, activity log, tag lookup, `/healthz` |
| `gtb/exports.py` | Excel (register + transfers + summary), CSV, PDF, import template |
| `gtb/imports.py` | CSV import: decoding, header aliases, validation, transactional insert |
| `gtb/labels.py` | 90 × 50 mm label PDF (QR + Code 128 + fields) |
| `gtb/pdf.py` | A4 register and single-asset record PDFs |
| `gtb/settings.py` | Password change, backup listing/download, system info |
| `gtb/demo.py` | 26-asset sample register for the public demo |
| `templates/` | Base shell, dashboard, assets list/form/detail, activity, import, settings, login, errors |
| `static/` | `style.css`, `app.js`, `favicon.svg` |
| `tests/` | `conftest.py`, `test_app.py` (32 tests) |

### Route catalogue

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/login` | Sign in (email + password) |
| POST | `/logout` | Sign out |
| GET | `/` | Dashboard |
| GET | `/assets` | Inventory with filters, sort, pagination |
| GET | `/assets/<id>` | Asset detail |
| GET/POST | `/assets/new` | Register asset |
| GET/POST | `/assets/<id>/edit` | Edit / transfer |
| POST | `/assets/<id>/delete` | Delete with tag confirmation |
| GET | `/assets/<id>/label` | Single label PDF |
| GET | `/assets/<id>/sheet.pdf` | Asset record PDF |
| GET | `/assets/labels` | Bulk labels (selected or filtered) |
| GET | `/assets/<id>/qr.png` | QR image |
| GET | `/activity` | Audit log with search + filter |
| GET | `/lookup` | Tag → asset redirect |
| GET | `/healthz` | JSON health check |
| GET | `/export.xlsx` | Excel workbook |
| GET | `/export.csv` | CSV |
| GET | `/export.pdf` | PDF register |
| GET | `/export/template.csv` | Import template |
| GET/POST | `/import` | CSV import |
| GET | `/settings` | System info, password, backups |
| POST | `/settings/password` | Change password |
| GET | `/settings/backup` | Download backup |

---

## 7. Security model

| Control | Implementation |
|---|---|
| Authentication | Single administrator; email + password hash (Werkzeug PBKDF2) |
| Demo login | Optional fixed credentials, constant-time compare |
| Throttling | 5 failures / 15 min per client IP, in-process |
| CSRF | Per-session token required on every mutating request |
| Session cookie | HttpOnly, SameSite=Lax, optional Secure, 12 h default |
| Password storage | Salted hash in `settings`, never plain text |
| First-run password | Generated, printed once, stored in a local file the admin deletes |
| Headers | CSP (`script-src 'self'`), frame deny, nosniff, referrer, permissions, HSTS |
| Redirect safety | `safe_next()` allows same-site relative paths only |
| SQL safety | Parameterised queries; `LIKE` escaping |
| Spreadsheet safety | Formula-injection guard on CSV/Excel cells |
| Deletion safety | Type the exact tag; transfers removed; audit entry kept |
| Backups | Daily consistent copy, 14 kept; manual download |
| Demo isolation | Separate ephemeral database; never the office file |

**Known scope limits (by design):** one shared administrator account, no per-user
roles, no TLS termination inside the app (use a reverse proxy), and the login
throttle is per-process memory (fine for a single server).

---

## 8. Demo build and Render

- `render.yaml` describes a free web service: `python app.py`, health check
  `/healthz`, branch `demo`.
- Render sets `RENDER=1`, so `DEMO_SEED` defaults to on there; an empty database is
  filled with 26 sample assets, 3 transfers and 2 status updates on every boot.
- The login page shows the demo account and a **Fill demo credentials** button.
- The office install is unaffected: demo seeding only runs on an empty database and
  is off unless requested (or running on Render).
- Free tier: no persistent disk, sleeps after ~15 idle minutes, 30–60 s cold start.
  Sample data resets on restart — **never enter real data in the demo**.

---

## 9. Configuration reference

| Variable | Default | Purpose |
|---|---|---|
| `GTB_DATA_DIR` | `<project>\data` | Database, backups, logs, password/secret files |
| `GTB_DB_PATH` | `<data>\gtb_assets.db` | SQLite file |
| `GTB_SECRET_KEY` | auto-generated | Session signing |
| `GTB_ADMIN_EMAIL` | `admin@gtb.com` | Administrator sign-in email |
| `GTB_ADMIN_PASSWORD` | auto-generated | First-run password bootstrap |
| `GTB_DEMO_LOGIN` | `true` | Offer the fixed demo sign-in |
| `GTB_DEMO_EMAIL` | `demo@asset.com` | Demo email shown on the login page |
| `GTB_DEMO_PASSWORD` | `admin123` | Demo password shown on the login page |
| `GTB_DEMO_SEED` | Render: on · otherwise off | Seed sample data into an empty DB |
| `GTB_HOST` / `PORT` | `0.0.0.0` / `5000` | Bind address |
| `GTB_SESSION_HOURS` | `12` | Session lifetime |
| `GTB_COOKIE_SECURE` | `false` | HTTPS-only cookies |
| `GTB_PREFER_HTTPS` | `false` | Send HSTS |
| `GTB_PROXY_FIX` | `false` | Trust `X-Forwarded-*` |

---

## 10. Testing

`pytest` covers 32 scenarios:

- authentication, wrong email/password, demo login, throttling reset, CSRF
- open-redirect blocking, login-required redirects
- tag sequences (per site + category) and collision handling
- registration validation, edit diffs, transfer creation, audit entries
- filters, search, pagination, warranty filters, sorting
- label/QR/record-sheet endpoints, export files, import template
- CSV import success, validation errors, duplicate protection
- safe delete confirmation, password change rules, tag lookup (case-insensitive)
- health endpoint payload, security headers, theme cookie, demo strip presence

Run:

```bat
.venv\Scripts\python.exe -m pytest -q
```

---

## 11. Limitations and possible next steps

| Area | Current state | Suggested next phase |
|---|---|---|
| Users | One shared administrator | Individual accounts + roles (viewer / store keeper / admin) |
| Audit | Actions and field diffs | Before/after values per field stored as structured JSON |
| Attachments | None | Photos, invoices and warranty PDFs per asset |
| Scanning | QR → browser URL | In-app camera scanner / PWA install |
| Alerts | Dashboard only | Email or Teams notification for warranty and repairs |
| Depreciation | Not tracked | Purchase cost, depreciation schedule, disposal value |
| Reporting | Fixed summaries | Custom report builder and scheduled exports |
| Hosting | LAN server | Optional cloud deployment with persistent storage |

---

## 12. Glossary

| Term | Meaning |
|---|---|
| **Tag location** | The site used in the asset tag prefix at registration; never changes |
| **Current location** | Where the asset is now; changing it creates a transfer |
| **Transfer** | A recorded move between sites, with date and remarks |
| **Audit entry** | A row describing an action on an asset |
| **Warranty watch** | Assets whose warranty expires within 90 days |
| **Demo mode** | Public preview build with seeded sample data and fixed credentials |
| **Bootstrap password** | The first-run password written to `initial-admin-password.txt` |
