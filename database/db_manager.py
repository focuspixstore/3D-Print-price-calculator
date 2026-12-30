"""SQLite schema management, automatic first-launch seeding, and atomic backup/restore."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from database.storage import get_db_path

REQUIRED_TABLES = {"printers", "filaments", "global_settings", "quotes"}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS printers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    brand TEXT NOT NULL,
    purchase_cost REAL NOT NULL,
    power_consumption_watts REAL NOT NULL,
    peak_power_watts REAL NOT NULL DEFAULT 1000.0,
    depreciation_hours REAL NOT NULL,
    maintenance_cost_per_hour REAL NOT NULL,
    failure_rate_percent REAL NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS filaments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    brand TEXT NOT NULL,
    material_type TEXT NOT NULL,
    name TEXT NOT NULL,
    spool_weight_grams REAL NOT NULL DEFAULT 1000.0,
    spool_price REAL NOT NULL,
    density_g_cm3 REAL NOT NULL DEFAULT 1.24,
    bed_temp INTEGER NOT NULL DEFAULT 60,
    nozzle_temp INTEGER NOT NULL DEFAULT 215,
    color_hex TEXT NOT NULL DEFAULT '#1E88E5',
    is_default INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS overhead_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    electricity_rate_per_kwh REAL NOT NULL DEFAULT 8.5,
    labor_rate_per_hour REAL NOT NULL DEFAULT 250.0,
    post_processing_rate_per_hour REAL NOT NULL DEFAULT 200.0,
    software_overhead_per_hour REAL NOT NULL DEFAULT 15.0,
    default_gst_rate REAL NOT NULL DEFAULT 18.0,
    default_gst_type TEXT NOT NULL DEFAULT 'cgst_sgst',
    default_margin_percent REAL NOT NULL DEFAULT 40.0,
    is_default INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS global_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quote_number TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    valid_until TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Draft',
    customer_name TEXT NOT NULL DEFAULT '',
    customer_company TEXT NOT NULL DEFAULT '',
    customer_email TEXT NOT NULL DEFAULT '',
    customer_phone TEXT NOT NULL DEFAULT '',
    customer_address TEXT NOT NULL DEFAULT '',
    customer_shipping_address TEXT NOT NULL DEFAULT '',
    customer_gstin TEXT NOT NULL DEFAULT '',
    part_name TEXT NOT NULL,
    printer_id INTEGER,
    printer_name TEXT NOT NULL,
    filament_id INTEGER,
    filament_name TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    job_count INTEGER NOT NULL DEFAULT 1,
    bulk_discount_percent REAL NOT NULL DEFAULT 0.0,
    direct_discount_amount REAL NOT NULL DEFAULT 0.0,
    inputs_json TEXT NOT NULL,
    breakdown_json TEXT NOT NULL,
    base_production_cost REAL NOT NULL,
    net_sale_price REAL NOT NULL,
    gst_rate_percent REAL NOT NULL,
    gst_type TEXT NOT NULL,
    gst_mode TEXT NOT NULL,
    cgst_amount REAL NOT NULL DEFAULT 0.0,
    sgst_amount REAL NOT NULL DEFAULT 0.0,
    igst_amount REAL NOT NULL DEFAULT 0.0,
    total_tax_amount REAL NOT NULL DEFAULT 0.0,
    unit_final_price REAL NOT NULL,
    final_quote_price REAL NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_quotes_created_at ON quotes(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_quotes_status ON quotes(status);
CREATE INDEX IF NOT EXISTS idx_filaments_brand ON filaments(brand);
"""

SEED_PRINTERS = [
    (
        "Bambu Lab P2S",
        "Bambu Lab",
        64999.0,
        100.0,
        1000.0,
        4000.0,
        15.0,
        5.0,
        1,
        "~100W average PLA printing / 1000W peak bed heating (editable); 3000-5000h expected lifespan.",
    ),
    (
        "Bambu Lab P2S Combo (AMS)",
        "Bambu Lab",
        89999.0,
        115.0,
        1000.0,
        4500.0,
        18.0,
        5.0,
        0,
        "Multi-color AMS setup; ~115W average printing / 1000W peak heating.",
    ),
]

SEED_FILAMENTS = [
    # Bambu Lab PLA variants (realistic 1000g INR retail defaults, fully editable)
    ("Bambu Lab", "PLA", "PLA Basic", 1000.0, 2199.0, 1.24, 55, 220, "#00AE42", 1, "High-speed RFID spool, crisp glossy finish"),
    ("Bambu Lab", "PLA", "PLA Matte", 1000.0, 2299.0, 1.31, 55, 220, "#37474F", 0, "Low-sheen matte texture that minimizes layer lines"),
    ("Bambu Lab", "PLA", "PLA Silk", 1000.0, 2699.0, 1.26, 55, 225, "#D4AF37", 0, "Metallic silk sheen for decorative & showcase models"),
    ("Bambu Lab", "PLA", "PLA Tough", 1000.0, 2599.0, 1.25, 55, 225, "#1565C0", 0, "Enhanced impact strength for mechanical/functional parts"),
    # Numakers PLA variants
    ("Numakers", "PLA+", "PLA+", 1000.0, 1399.0, 1.24, 60, 215, "#E53935", 0, "Indian-manufactured high-toughness PLA+"),
    ("Numakers", "PLA", "PLA Matte", 1000.0, 1549.0, 1.28, 60, 215, "#546E7A", 0, "Smooth architectural matte PLA finish"),
    ("Numakers", "PLA", "PLA Silk", 1000.0, 1799.0, 1.25, 60, 220, "#AB47BC", 0, "Vibrant silk-luster PLA for display pieces"),
    # Anycubic PLA variants
    ("Anycubic", "PLA", "PLA Standard", 1000.0, 1349.0, 1.24, 60, 210, "#42A5F5", 0, "Reliable everyday prototyping PLA"),
    ("Anycubic", "PLA", "PLA Matte", 1000.0, 1599.0, 1.29, 60, 215, "#26A69A", 0, "Frosted matte PLA for clean prototypes"),
    ("Anycubic", "PLA", "High-Speed PLA", 1000.0, 1699.0, 1.24, 60, 225, "#FF7043", 0, "High-flow formulation tuned for 300-600 mm/s printing"),
]

SEED_PRESETS = [
    (
        "Standard Commercial Workshop (18% GST)",
        8.50,
        250.0,
        200.0,
        15.0,
        18.0,
        "cgst_sgst",
        40.0,
        1,
        "Commercial tariff, CAD/slicer software overhead, intra-state CGST + SGST (9% + 9%).",
    ),
    (
        "Home Studio / Prototyping",
        7.00,
        150.0,
        150.0,
        5.0,
        18.0,
        "cgst_sgst",
        30.0,
        0,
        "Domestic electricity slab and prototyping margin.",
    ),
    (
        "Inter-State B2B Production (IGST 18%)",
        9.50,
        300.0,
        250.0,
        25.0,
        18.0,
        "igst",
        45.0,
        0,
        "Industrial power, commercial CAD license overhead, and inter-state IGST billing.",
    ),
]

SEED_SETTINGS: dict[str, str] = {
    "electricity_rate_per_kwh": "8.50",
    "labor_rate_per_hour": "250.00",
    "post_processing_rate_per_hour": "200.00",
    "software_overhead_per_hour": "15.00",
    "software_overhead_flat": "0.00",
    "default_gst_rate": "18.0",
    "default_gst_mode": "exclusive",
    "default_gst_type": "cgst_sgst",
    "default_pricing_strategy": "margin",
    "default_margin_percent": "40.0",
    "default_profit_multiplier": "1.67",
    "default_packaging_cost": "30.00",
    "default_shipping_cost": "80.00",
    "currency_symbol": "₹",
    "quote_prefix": "QT",
    "quote_validity_days": "15",
    "company_name": "Precision 3D Labs",
    "company_address": "Bengaluru, Karnataka, India",
    "company_gstin": "29AAAAA0000A1Z5",
    "company_email": "quotes@precision3dlabs.in",
    "company_phone": "+91 98765 43210",
    "company_logo_path": "",
    "terms_and_conditions": (
        "1. 50% advance payment required to initiate production.\n"
        "2. Standard FDM dimensional tolerance is ±0.2 mm or ±0.2%, whichever is greater.\n"
        "3. Quote valid for the period stated above; dispatch timeline begins after file approval."
    ),
    "theme_mode": "system",
}


class DatabaseManager:
    """Manages SQLite connections, migrations, idempotent seeding, and backups."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create schema, run lightweight column migrations, and seed empty tables."""
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.executescript(SCHEMA_SQL)
            self._ensure_migrations(conn)
            self._seed_if_empty(conn)

    def _ensure_migrations(self, conn: sqlite3.Connection) -> None:
        """Ensure optional newer columns exist on existing or restored SQLite DBs."""
        printer_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(printers)").fetchall()
        }
        if "peak_power_watts" not in printer_cols:
            conn.execute(
                "ALTER TABLE printers ADD COLUMN peak_power_watts REAL NOT NULL DEFAULT 1000.0"
            )
        if "notes" not in printer_cols:
            conn.execute("ALTER TABLE printers ADD COLUMN notes TEXT NOT NULL DEFAULT ''")

        filament_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(filaments)").fetchall()
        }
        if "is_default" not in filament_cols:
            conn.execute(
                "ALTER TABLE filaments ADD COLUMN is_default INTEGER NOT NULL DEFAULT 0"
            )

        preset_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(overhead_presets)").fetchall()
        }
        if "software_overhead_per_hour" not in preset_cols:
            conn.execute(
                "ALTER TABLE overhead_presets ADD COLUMN software_overhead_per_hour REAL NOT NULL DEFAULT 15.0"
            )

        quote_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(quotes)").fetchall()
        }
        if "customer_shipping_address" not in quote_cols:
            conn.execute(
                "ALTER TABLE quotes ADD COLUMN customer_shipping_address TEXT NOT NULL DEFAULT ''"
            )
        if "direct_discount_amount" not in quote_cols:
            conn.execute(
                "ALTER TABLE quotes ADD COLUMN direct_discount_amount REAL NOT NULL DEFAULT 0.0"
            )
        if "job_count" not in quote_cols:
            conn.execute(
                "ALTER TABLE quotes ADD COLUMN job_count INTEGER NOT NULL DEFAULT 1"
            )

    def _seed_if_empty(self, conn: sqlite3.Connection) -> None:
        """Populate default profiles & settings strictly when tables are empty."""
        if conn.execute("SELECT COUNT(*) FROM printers").fetchone()[0] == 0:
            conn.executemany(
                """
                INSERT INTO printers (
                    name, brand, purchase_cost, power_consumption_watts, peak_power_watts,
                    depreciation_hours, maintenance_cost_per_hour, failure_rate_percent,
                    is_default, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                SEED_PRINTERS,
            )

        if conn.execute("SELECT COUNT(*) FROM filaments").fetchone()[0] == 0:
            conn.executemany(
                """
                INSERT INTO filaments (
                    brand, material_type, name, spool_weight_grams, spool_price,
                    density_g_cm3, bed_temp, nozzle_temp, color_hex, is_default, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                SEED_FILAMENTS,
            )
        elif conn.execute("SELECT COUNT(*) FROM filaments WHERE is_default = 1").fetchone()[0] == 0:
            first_f = conn.execute("SELECT id FROM filaments ORDER BY id ASC LIMIT 1").fetchone()
            if first_f is not None:
                conn.execute("UPDATE filaments SET is_default = 1 WHERE id = ?", (first_f["id"],))

        if conn.execute("SELECT COUNT(*) FROM overhead_presets").fetchone()[0] == 0:
            conn.executemany(
                """
                INSERT INTO overhead_presets (
                    name, electricity_rate_per_kwh, labor_rate_per_hour,
                    post_processing_rate_per_hour, software_overhead_per_hour,
                    default_gst_rate, default_gst_type, default_margin_percent,
                    is_default, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                SEED_PRESETS,
            )

        if conn.execute("SELECT COUNT(*) FROM global_settings").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO global_settings (key, value) VALUES (?, ?)",
                list(SEED_SETTINGS.items()),
            )
        else:
            conn.executemany(
                "INSERT OR IGNORE INTO global_settings (key, value) VALUES (?, ?)",
                list(SEED_SETTINGS.items()),
            )

    def backup_database(self, dest_path: Path | str) -> Path:
        """Create an atomic, corruption-free online SQLite backup."""
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        src_conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        dst_conn = sqlite3.connect(str(dest), timeout=15.0)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
        return dest

    def restore_database(self, src_path: Path | str) -> None:
        """Validate backup schema and atomically restore it into the active database."""
        src = Path(src_path)
        if not src.exists() or not src.is_file():
            raise FileNotFoundError(f"Backup file not found: {src}")

        src_conn = sqlite3.connect(str(src), timeout=15.0)
        try:
            tables = {
                row[0]
                for row in src_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            missing = REQUIRED_TABLES - tables
            if missing:
                raise ValueError(
                    f"Invalid PrintQuote 3D backup: missing tables {', '.join(sorted(missing))}"
                )

            dst_conn = sqlite3.connect(str(self.db_path), timeout=15.0)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()

        self.initialize()
