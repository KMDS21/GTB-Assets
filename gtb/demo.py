"""Sample data for the public demo build.

The Render demo runs on an ephemeral filesystem, so the database is recreated
whenever the service restarts.  Seeding on boot keeps the demo populated with
realistic records instead of an empty register.

Seeding is opt-in through ``GTB_DEMO_SEED`` and only ever touches an empty
``assets`` table, so the office installation is never affected.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import CATEGORY_CODES, LOCATION_CODES
from .db import connect_db

# tag location, category, description, brand, model, serial, current location,
# department, assigned to, purchase age (days ago), warranty offset
# (negative = expires in the future, None = no warranty), status, notes
_ROWS = [
    ("Head Office - Colombo", "IT Hardware", "Dell Latitude 5540 laptop", "Dell", "Latitude 5540", "SN-HO-IT-1042", "Head Office - Colombo", "Finance", "Nimal Perera", 420, -45, "In Use", "Assigned to the finance manager"),
    ("Head Office - Colombo", "IT Hardware", "HP EliteBook 840 G9 laptop", "HP", "EliteBook 840 G9", "SN-HO-IT-1038", "Head Office - Colombo", "Human Resources", "Sanduni Fernando", 830, 35, "In Use", "Warranty expired, replacement due"),
    ("Head Office - Colombo", "IT Hardware", "Cisco Catalyst 1000 switch (24-port)", "Cisco", "C1000-24T-4G", "SN-HO-IT-0991", "Head Office - Colombo", "IT", "", 710, -320, "In Use", "Core switch for the head office floor"),
    ("Head Office - Colombo", "IT Hardware", "APC Smart-UPS 1500VA", "APC", "SMT1500I", "SN-HO-IT-1015", "Head Office - Colombo", "IT", "", 545, -18, "In Use", "Battery pack replaced last quarter"),
    ("Head Office - Colombo", "IT Hardware", "Canon imageRUNNER 2630i copier", "Canon", "imageRUNNER 2630i", "SN-HO-IT-0873", "Head Office - Colombo", "Administration", "", 1110, 210, "Under Repair", "Fuser unit on order"),
    ("Head Office - Colombo", "IT Hardware", "Lenovo ThinkCentre M70q desktop", "Lenovo", "ThinkCentre M70q", "SN-HO-IT-1059", "Head Office - Colombo", "IT", "", 65, -355, "In Store", "Spare workstation for new joiners"),
    ("Head Office - Colombo", "IT Hardware", "Epson EB-L200F projector", "Epson", "EB-L200F", "SN-HO-IT-0964", "Head Office - Colombo", "Administration", "", 365, -75, "In Use", "Board room ceiling mount"),
    ("Head Office - Colombo", "IT Hardware", "Dell UltraSharp U2723QE monitor", "Dell", "UltraSharp U2723QE", "SN-HO-IT-1021", "Head Office - Colombo", "Marketing", "Ishara Silva", 305, 12, "In Use", ""),
    ("Head Office - Colombo", "General Asset", "Steel filing cabinet (4-drawer)", "Steelline", "4 Drawer", "", "Head Office - Colombo", "Administration", "", 1610, None, "In Use", "Fire-rated document cabinet"),
    ("Head Office - Colombo", "General Asset", "Ergonomic office chair", "Slimline", "Ergo Pro", "", "Head Office - Colombo", "Human Resources", "", 505, None, "In Store", "Reserved for the new HR executive"),
    ("Head Office - Colombo", "General Asset", "Air conditioner 2.5 HP (board room)", "LG", "Dual Inverter", "", "Head Office - Colombo", "Facilities", "", 905, -55, "Under Repair", "Gas top-up scheduled"),
    ("Head Office - Colombo", "General Asset", "Water dispenser (hot & cold)", "Atlantis", "H&C", "", "Head Office - Colombo", "Pantry", "", 705, -400, "In Use", ""),
    ("Head Office - Colombo", "General Asset", "Fire extinguisher - CO2 5kg", "Kidde", "CO2 5kg", "", "Head Office - Colombo", "Facilities", "", 1205, -25, "In Use", "Annual inspection due"),
    ("Head Office - Colombo", "General Asset", "Reception sofa set (3+2)", "Furniture House", "Leather", "", "Head Office - Colombo", "Administration", "", 955, None, "In Use", ""),
    ("Factory - Pannala", "IT Hardware", "Zebra ZT230 label printer", "Zebra", "ZT230", "SN-FCTY-IT-0221", "Factory - Pannala", "Stores", "", 425, -120, "In Use", "Prints the asset and QR labels"),
    ("Factory - Pannala", "IT Hardware", "Honeywell 1450g barcode scanner", "Honeywell", "1450g", "SN-FCTY-IT-0228", "Factory - Pannala", "Dispatch", "Ruwan Jayasinghe", 385, 18, "In Use", ""),
    ("Factory - Pannala", "IT Hardware", "Dell PowerEdge T350 server", "Dell", "PowerEdge T350", "SN-FCTY-IT-0176", "Factory - Pannala", "IT", "", 615, -500, "In Use", "Runs the factory file share"),
    ("Factory - Pannala", "IT Hardware", "Yealink T31P IP phone", "Yealink", "T31P", "SN-FCTY-IT-0240", "Factory - Pannala", "Administration", "", 205, -95, "In Store", ""),
    ("Factory - Pannala", "IT Hardware", "TP-Link Omada access point", "TP-Link", "EAP225", "SN-FCTY-IT-0233", "Factory - Pannala", "IT", "", 265, -12, "In Use", "Warehouse coverage"),
    ("Factory - Pannala", "General Asset", "Pallet jack 2.5T", "Hyster", "2.5T", "", "Factory - Pannala", "Logistics", "Kasun Bandara", 885, None, "In Use", "Used for daily dispatch"),
    ("Factory - Pannala", "General Asset", "Welding machine 400A", "ESAB", "Warrior 400i", "", "Factory - Pannala", "Workshop", "", 1305, 140, "In Use", ""),
    ("Factory - Pannala", "General Asset", "Angle grinder set (4 pcs)", "Bosch", "GWS 900-100", "", "Factory - Pannala", "Workshop", "Sampath Weerasinghe", 355, -30, "Under Repair", "One unit sent for rewinding"),
    ("Factory - Pannala", "General Asset", "Steel racking bay (5 shelves)", "Local fabrication", "HD-5", "", "Factory - Pannala", "Warehouse", "", 1505, None, "In Use", ""),
    ("Factory - Pannala", "General Asset", "Air compressor 5 HP", "Ingersoll Rand", "T30", "", "Factory - Pannala", "Workshop", "", 985, -65, "In Use", ""),
    ("Factory - Pannala", "General Asset", "Hydraulic torque wrench set", "Norbar", "HT-3000", "", "Factory - Pannala", "Workshop", "", 765, 80, "Lost", "Reported missing after a site shutdown"),
    ("Factory - Pannala", "General Asset", "Digital platform scale 500 kg", "Metis", "TCS-500", "", "Factory - Pannala", "Stores", "", 645, None, "Disposed", "Replaced by a calibrated unit"),
]

# asset tag, from location, to location, days ago, remarks
_TRANSFERS = [
    ("GTB-FCTY-IT-0003", "Head Office - Colombo", "Factory - Pannala", 10, "Relocated to the factory IT room"),
    ("GTB-FCTY-GEN-0001", "Head Office - Colombo", "Factory - Pannala", 7, "Moved to dispatch for the new line"),
    ("GTB-HO-IT-0007", "Factory - Pannala", "Head Office - Colombo", 21, "Returned for board room use"),
]

# asset tag, days ago, details
_UPDATES = [
    ("GTB-HO-IT-0005", 9, "Status changed to Under Repair"),
    ("GTB-FCTY-GEN-0003", 2, "Status changed to Under Repair"),
]


def _iso(days_ago: int) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


def _insert(con: sqlite3.Connection) -> int:
    counters: dict[tuple[str, str], int] = {}
    stamp = datetime.now().replace(microsecond=0)
    tag_to_id: dict[str, int] = {}
    created_at: dict[str, str] = {}

    total = len(_ROWS)
    for index, row in enumerate(_ROWS):
        (
            tag_location,
            category,
            description,
            brand,
            model,
            serial,
            location,
            department,
            assigned_to,
            purchase_age,
            warranty_age,
            status,
            notes,
        ) = row

        key = (tag_location, category)
        counters[key] = counters.get(key, 0) + 1
        tag = (
            f"GTB-{LOCATION_CODES[tag_location]}-"
            f"{CATEGORY_CODES[category]}-{counters[key]:04d}"
        )

        registered = (stamp - timedelta(days=(total - index) * 2)).isoformat()
        updated = registered
        if status in ("Under Repair", "Disposed"):
            updated = (stamp - timedelta(days=1)).isoformat()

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
                tag_location,
                category,
                description,
                brand,
                model,
                serial,
                location,
                department,
                assigned_to,
                _iso(purchase_age),
                _iso(warranty_age) if warranty_age is not None else "",
                status,
                notes,
                registered,
                updated,
            ),
        )
        asset_id = int(cursor.lastrowid)
        tag_to_id[tag] = asset_id
        created_at[tag] = registered
        con.execute(
            "INSERT INTO audit_log(asset_id, asset_tag, action, details, created_at) "
            "VALUES(?,?,?,?,?)",
            (asset_id, tag, "created", f"Registered at {location}", registered),
        )

    for tag, source, target, days_ago, remarks in _TRANSFERS:
        asset_id = tag_to_id.get(tag)
        if asset_id is None:
            continue
        moved = _iso(days_ago)
        con.execute(
            "INSERT INTO transfers(asset_id, from_location, to_location, transfer_date, remarks) "
            "VALUES(?,?,?,?,?)",
            (asset_id, source, target, moved, remarks),
        )
        con.execute(
            "INSERT INTO audit_log(asset_id, asset_tag, action, details, created_at) "
            "VALUES(?,?,?,?,?)",
            (asset_id, tag, "transfer", f"{source} \u2192 {target} \u2014 {remarks}", moved),
        )

    for tag, days_ago, details in _UPDATES:
        asset_id = tag_to_id.get(tag)
        if asset_id is None:
            continue
        con.execute(
            "INSERT INTO audit_log(asset_id, asset_tag, action, details, created_at) "
            "VALUES(?,?,?,?,?)",
            (asset_id, tag, "updated", details, _iso(days_ago)),
        )

    return total


def seed_demo_data(db_path: str | Path) -> int:
    """Populate an empty database with sample assets. Returns rows added."""
    con = connect_db(db_path)
    try:
        existing = con.execute("SELECT COUNT(*) AS n FROM assets").fetchone()["n"]
        if existing:
            return 0
        con.execute("BEGIN IMMEDIATE")
        try:
            added = _insert(con)
        except BaseException:
            con.rollback()
            raise
        else:
            con.commit()
        return added
    finally:
        con.close()
