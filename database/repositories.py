"""Repository classes encapsulating SQLite CRUD, duplicate, and query logic."""

from __future__ import annotations

from datetime import datetime

from database.db_manager import DatabaseManager
from models.entities import (
    BusinessProfile,
    FilamentProfile,
    OverheadPreset,
    PrinterProfile,
    QuoteRecord,
)


class PrinterRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    @staticmethod
    def _row_to_entity(row) -> PrinterProfile:
        return PrinterProfile(
            id=int(row["id"]),
            name=str(row["name"]),
            brand=str(row["brand"]),
            purchase_cost=float(row["purchase_cost"]),
            power_consumption_watts=float(row["power_consumption_watts"]),
            peak_power_watts=float(row["peak_power_watts"]),
            depreciation_hours=float(row["depreciation_hours"]),
            maintenance_cost_per_hour=float(row["maintenance_cost_per_hour"]),
            failure_rate_percent=float(row["failure_rate_percent"]),
            is_default=bool(row["is_default"]),
            notes=str(row["notes"]),
        )

    def list_all(self) -> list[PrinterProfile]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM printers ORDER BY is_default DESC, brand ASC, name ASC"
            ).fetchall()
            return [self._row_to_entity(r) for r in rows]

    def get_by_id(self, printer_id: int) -> PrinterProfile | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM printers WHERE id = ?", (printer_id,)).fetchone()
            return self._row_to_entity(row) if row else None

    def get_default(self) -> PrinterProfile | None:
        printers = self.list_all()
        return printers[0] if printers else None

    def create(self, printer: PrinterProfile) -> PrinterProfile:
        with self.db.connect() as conn:
            if printer.is_default:
                conn.execute("UPDATE printers SET is_default = 0")
            cur = conn.execute(
                """
                INSERT INTO printers (
                    name, brand, purchase_cost, power_consumption_watts, peak_power_watts,
                    depreciation_hours, maintenance_cost_per_hour, failure_rate_percent,
                    is_default, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    printer.name.strip(),
                    printer.brand.strip(),
                    float(printer.purchase_cost),
                    float(printer.power_consumption_watts),
                    float(printer.peak_power_watts),
                    float(printer.depreciation_hours),
                    float(printer.maintenance_cost_per_hour),
                    float(printer.failure_rate_percent),
                    1 if printer.is_default else 0,
                    printer.notes.strip(),
                ),
            )
            printer.id = int(cur.lastrowid)
            return printer

    def update(self, printer: PrinterProfile) -> PrinterProfile:
        if printer.id is None:
            raise ValueError("Cannot update PrinterProfile without id.")
        with self.db.connect() as conn:
            if printer.is_default:
                conn.execute("UPDATE printers SET is_default = 0")
            conn.execute(
                """
                UPDATE printers SET
                    name = ?, brand = ?, purchase_cost = ?, power_consumption_watts = ?,
                    peak_power_watts = ?, depreciation_hours = ?, maintenance_cost_per_hour = ?,
                    failure_rate_percent = ?, is_default = ?, notes = ?
                WHERE id = ?
                """,
                (
                    printer.name.strip(),
                    printer.brand.strip(),
                    float(printer.purchase_cost),
                    float(printer.power_consumption_watts),
                    float(printer.peak_power_watts),
                    float(printer.depreciation_hours),
                    float(printer.maintenance_cost_per_hour),
                    float(printer.failure_rate_percent),
                    1 if printer.is_default else 0,
                    printer.notes.strip(),
                    printer.id,
                ),
            )
            if not printer.is_default:
                has_default = conn.execute(
                    "SELECT COUNT(*) FROM printers WHERE is_default = 1"
                ).fetchone()[0]
                if has_default == 0:
                    first = conn.execute("SELECT id FROM printers ORDER BY id ASC LIMIT 1").fetchone()
                    if first is not None:
                        conn.execute("UPDATE printers SET is_default = 1 WHERE id = ?", (first["id"],))
            return printer

    def set_default(self, printer_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute("UPDATE printers SET is_default = 0")
            conn.execute("UPDATE printers SET is_default = 1 WHERE id = ?", (printer_id,))

    def duplicate(self, printer_id: int) -> PrinterProfile:
        original = self.get_by_id(printer_id)
        if original is None:
            raise ValueError(f"Printer id={printer_id} not found.")
        copy = PrinterProfile(
            name=f"{original.name} (Copy)",
            brand=original.brand,
            purchase_cost=original.purchase_cost,
            power_consumption_watts=original.power_consumption_watts,
            peak_power_watts=original.peak_power_watts,
            depreciation_hours=original.depreciation_hours,
            maintenance_cost_per_hour=original.maintenance_cost_per_hour,
            failure_rate_percent=original.failure_rate_percent,
            is_default=False,
            notes=original.notes,
        )
        return self.create(copy)

    def delete(self, printer_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM printers WHERE id = ?", (printer_id,))
            remaining = conn.execute(
                "SELECT id, is_default FROM printers ORDER BY id ASC"
            ).fetchall()
            if remaining and not any(r["is_default"] for r in remaining):
                conn.execute("UPDATE printers SET is_default = 1 WHERE id = ?", (remaining[0]["id"],))


class FilamentRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    @staticmethod
    def _row_to_entity(row) -> FilamentProfile:
        keys = row.keys()
        return FilamentProfile(
            id=int(row["id"]),
            brand=str(row["brand"]),
            material_type=str(row["material_type"]),
            name=str(row["name"]),
            spool_weight_grams=float(row["spool_weight_grams"]),
            spool_price=float(row["spool_price"]),
            density_g_cm3=float(row["density_g_cm3"]),
            bed_temp=int(row["bed_temp"]),
            nozzle_temp=int(row["nozzle_temp"]),
            color_hex=str(row["color_hex"]),
            is_default=bool(row["is_default"]) if "is_default" in keys else False,
            notes=str(row["notes"]),
        )

    def list_all(self, search: str = "") -> list[FilamentProfile]:
        with self.db.connect() as conn:
            if search.strip():
                term = f"%{search.strip()}%"
                rows = conn.execute(
                    """
                    SELECT * FROM filaments
                    WHERE brand LIKE ? OR material_type LIKE ? OR name LIKE ? OR notes LIKE ?
                    ORDER BY is_default DESC, brand ASC, material_type ASC, name ASC
                    """,
                    (term, term, term, term),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM filaments ORDER BY is_default DESC, brand ASC, material_type ASC, name ASC"
                ).fetchall()
            return [self._row_to_entity(r) for r in rows]

    def get_by_id(self, filament_id: int) -> FilamentProfile | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM filaments WHERE id = ?", (filament_id,)).fetchone()
            return self._row_to_entity(row) if row else None

    def get_default(self) -> FilamentProfile | None:
        filaments = self.list_all()
        return filaments[0] if filaments else None

    def set_default(self, filament_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute("UPDATE filaments SET is_default = 0")
            conn.execute("UPDATE filaments SET is_default = 1 WHERE id = ?", (filament_id,))

    def create(self, filament: FilamentProfile) -> FilamentProfile:
        with self.db.connect() as conn:
            if filament.is_default:
                conn.execute("UPDATE filaments SET is_default = 0")
            cur = conn.execute(
                """
                INSERT INTO filaments (
                    brand, material_type, name, spool_weight_grams, spool_price,
                    density_g_cm3, bed_temp, nozzle_temp, color_hex, is_default, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filament.brand.strip(),
                    filament.material_type.strip(),
                    filament.name.strip(),
                    float(filament.spool_weight_grams),
                    float(filament.spool_price),
                    float(filament.density_g_cm3),
                    int(filament.bed_temp),
                    int(filament.nozzle_temp),
                    filament.color_hex.strip() or "#1E88E5",
                    1 if filament.is_default else 0,
                    filament.notes.strip(),
                ),
            )
            filament.id = int(cur.lastrowid)
            return filament

    def update(self, filament: FilamentProfile) -> FilamentProfile:
        if filament.id is None:
            raise ValueError("Cannot update FilamentProfile without id.")
        with self.db.connect() as conn:
            if filament.is_default:
                conn.execute("UPDATE filaments SET is_default = 0")
            conn.execute(
                """
                UPDATE filaments SET
                    brand = ?, material_type = ?, name = ?, spool_weight_grams = ?,
                    spool_price = ?, density_g_cm3 = ?, bed_temp = ?, nozzle_temp = ?,
                    color_hex = ?, is_default = ?, notes = ?
                WHERE id = ?
                """,
                (
                    filament.brand.strip(),
                    filament.material_type.strip(),
                    filament.name.strip(),
                    float(filament.spool_weight_grams),
                    float(filament.spool_price),
                    float(filament.density_g_cm3),
                    int(filament.bed_temp),
                    int(filament.nozzle_temp),
                    filament.color_hex.strip() or "#1E88E5",
                    1 if filament.is_default else 0,
                    filament.notes.strip(),
                    filament.id,
                ),
            )
            if not filament.is_default:
                has_default = conn.execute(
                    "SELECT COUNT(*) FROM filaments WHERE is_default = 1"
                ).fetchone()[0]
                if has_default == 0:
                    first = conn.execute("SELECT id FROM filaments ORDER BY id ASC LIMIT 1").fetchone()
                    if first is not None:
                        conn.execute("UPDATE filaments SET is_default = 1 WHERE id = ?", (first["id"],))
            return filament

    def duplicate(self, filament_id: int) -> FilamentProfile:
        original = self.get_by_id(filament_id)
        if original is None:
            raise ValueError(f"Filament id={filament_id} not found.")
        copy = FilamentProfile(
            brand=original.brand,
            material_type=original.material_type,
            name=f"{original.name} (Copy)",
            spool_weight_grams=original.spool_weight_grams,
            spool_price=original.spool_price,
            density_g_cm3=original.density_g_cm3,
            bed_temp=original.bed_temp,
            nozzle_temp=original.nozzle_temp,
            color_hex=original.color_hex,
            is_default=False,
            notes=original.notes,
        )
        return self.create(copy)

    def delete(self, filament_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM filaments WHERE id = ?", (filament_id,))
            remaining = conn.execute(
                "SELECT id, is_default FROM filaments ORDER BY id ASC"
            ).fetchall()
            if remaining and not any(r["is_default"] for r in remaining):
                conn.execute("UPDATE filaments SET is_default = 1 WHERE id = ?", (remaining[0]["id"],))


class PresetRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    @staticmethod
    def _row_to_entity(row) -> OverheadPreset:
        keys = row.keys()
        return OverheadPreset(
            id=int(row["id"]),
            name=str(row["name"]),
            electricity_rate_per_kwh=float(row["electricity_rate_per_kwh"]),
            labor_rate_per_hour=float(row["labor_rate_per_hour"]),
            post_processing_rate_per_hour=float(row["post_processing_rate_per_hour"]),
            software_overhead_per_hour=float(row["software_overhead_per_hour"])
            if "software_overhead_per_hour" in keys
            else 15.0,
            default_gst_rate=float(row["default_gst_rate"]),
            default_gst_type=str(row["default_gst_type"]),
            default_margin_percent=float(row["default_margin_percent"]),
            is_default=bool(row["is_default"]),
            notes=str(row["notes"]),
        )

    def list_all(self) -> list[OverheadPreset]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM overhead_presets ORDER BY is_default DESC, name ASC"
            ).fetchall()
            return [self._row_to_entity(r) for r in rows]

    def get_by_id(self, preset_id: int) -> OverheadPreset | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM overhead_presets WHERE id = ?", (preset_id,)
            ).fetchone()
            return self._row_to_entity(row) if row else None

    def create(self, preset: OverheadPreset) -> OverheadPreset:
        with self.db.connect() as conn:
            if preset.is_default:
                conn.execute("UPDATE overhead_presets SET is_default = 0")
            cur = conn.execute(
                """
                INSERT INTO overhead_presets (
                    name, electricity_rate_per_kwh, labor_rate_per_hour,
                    post_processing_rate_per_hour, software_overhead_per_hour,
                    default_gst_rate, default_gst_type, default_margin_percent,
                    is_default, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    preset.name.strip(),
                    float(preset.electricity_rate_per_kwh),
                    float(preset.labor_rate_per_hour),
                    float(preset.post_processing_rate_per_hour),
                    float(preset.software_overhead_per_hour),
                    float(preset.default_gst_rate),
                    preset.default_gst_type,
                    float(preset.default_margin_percent),
                    1 if preset.is_default else 0,
                    preset.notes.strip(),
                ),
            )
            preset.id = int(cur.lastrowid)
            return preset

    def update(self, preset: OverheadPreset) -> OverheadPreset:
        if preset.id is None:
            raise ValueError("Cannot update OverheadPreset without id.")
        with self.db.connect() as conn:
            if preset.is_default:
                conn.execute("UPDATE overhead_presets SET is_default = 0")
            conn.execute(
                """
                UPDATE overhead_presets SET
                    name = ?, electricity_rate_per_kwh = ?, labor_rate_per_hour = ?,
                    post_processing_rate_per_hour = ?, software_overhead_per_hour = ?,
                    default_gst_rate = ?, default_gst_type = ?, default_margin_percent = ?,
                    is_default = ?, notes = ?
                WHERE id = ?
                """,
                (
                    preset.name.strip(),
                    float(preset.electricity_rate_per_kwh),
                    float(preset.labor_rate_per_hour),
                    float(preset.post_processing_rate_per_hour),
                    float(preset.software_overhead_per_hour),
                    float(preset.default_gst_rate),
                    preset.default_gst_type,
                    float(preset.default_margin_percent),
                    1 if preset.is_default else 0,
                    preset.notes.strip(),
                    preset.id,
                ),
            )
            if not preset.is_default:
                has_default = conn.execute(
                    "SELECT COUNT(*) FROM overhead_presets WHERE is_default = 1"
                ).fetchone()[0]
                if has_default == 0:
                    first = conn.execute("SELECT id FROM overhead_presets ORDER BY id ASC LIMIT 1").fetchone()
                    if first is not None:
                        conn.execute("UPDATE overhead_presets SET is_default = 1 WHERE id = ?", (first["id"],))
            return preset

    def set_default(self, preset_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute("UPDATE overhead_presets SET is_default = 0")
            conn.execute("UPDATE overhead_presets SET is_default = 1 WHERE id = ?", (preset_id,))

    def duplicate(self, preset_id: int) -> OverheadPreset:
        original = self.get_by_id(preset_id)
        if original is None:
            raise ValueError(f"Preset id={preset_id} not found.")
        copy = OverheadPreset(
            name=f"{original.name} (Copy)",
            electricity_rate_per_kwh=original.electricity_rate_per_kwh,
            labor_rate_per_hour=original.labor_rate_per_hour,
            post_processing_rate_per_hour=original.post_processing_rate_per_hour,
            software_overhead_per_hour=original.software_overhead_per_hour,
            default_gst_rate=original.default_gst_rate,
            default_gst_type=original.default_gst_type,
            default_margin_percent=original.default_margin_percent,
            is_default=False,
            notes=original.notes,
        )
        return self.create(copy)

    def delete(self, preset_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM overhead_presets WHERE id = ?", (preset_id,))
            remaining = conn.execute(
                "SELECT id, is_default FROM overhead_presets ORDER BY id ASC"
            ).fetchall()
            if remaining and not any(r["is_default"] for r in remaining):
                conn.execute("UPDATE overhead_presets SET is_default = 1 WHERE id = ?", (remaining[0]["id"],))


class SettingsRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def get_all(self) -> dict[str, str]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT key, value FROM global_settings").fetchall()
            return {str(r["key"]): str(r["value"]) for r in rows}

    def get(self, key: str, default: str = "") -> str:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT value FROM global_settings WHERE key = ?", (key,)
            ).fetchone()
            return str(row["value"]) if row else default

    def get_float(self, key: str, default: float = 0.0) -> float:
        raw = self.get(key, "")
        try:
            return float(raw)
        except (TypeError, ValueError):
            return default

    def set(self, key: str, value: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO global_settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, str(value)),
            )

    def set_many(self, updates: dict[str, str]) -> None:
        with self.db.connect() as conn:
            conn.executemany(
                """
                INSERT INTO global_settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                [(k, str(v)) for k, v in updates.items()],
            )

    def get_business_profile(self) -> BusinessProfile:
        s = self.get_all()
        try:
            validity = int(float(s.get("quote_validity_days", "15")))
        except ValueError:
            validity = 15
        return BusinessProfile(
            company_name=s.get("company_name", "Precision 3D Labs"),
            company_address=s.get("company_address", ""),
            company_gstin=s.get("company_gstin", ""),
            company_email=s.get("company_email", ""),
            company_phone=s.get("company_phone", ""),
            company_logo_path=s.get("company_logo_path", ""),
            quote_prefix=s.get("quote_prefix", "QT") or "QT",
            quote_validity_days=max(1, validity),
            terms_and_conditions=s.get("terms_and_conditions", ""),
            currency_symbol=s.get("currency_symbol", "₹") or "₹",
        )


class QuoteRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    @staticmethod
    def _row_to_entity(row) -> QuoteRecord:
        keys = row.keys()
        return QuoteRecord(
            id=int(row["id"]),
            quote_number=str(row["quote_number"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            valid_until=str(row["valid_until"]),
            status=str(row["status"]),
            customer_name=str(row["customer_name"]),
            customer_company=str(row["customer_company"]),
            customer_email=str(row["customer_email"]),
            customer_phone=str(row["customer_phone"]),
            customer_address=str(row["customer_address"]),
            customer_shipping_address=str(row["customer_shipping_address"])
            if "customer_shipping_address" in keys
            else "",
            customer_gstin=str(row["customer_gstin"]),
            part_name=str(row["part_name"]),
            printer_id=int(row["printer_id"]) if row["printer_id"] is not None else None,
            printer_name=str(row["printer_name"]),
            filament_id=int(row["filament_id"]) if row["filament_id"] is not None else None,
            filament_name=str(row["filament_name"]),
            quantity=int(row["quantity"]),
            job_count=int(row["job_count"]) if "job_count" in keys else 1,
            bulk_discount_percent=float(row["bulk_discount_percent"]),
            direct_discount_amount=float(row["direct_discount_amount"])
            if "direct_discount_amount" in keys
            else 0.0,
            inputs_json=str(row["inputs_json"]),
            breakdown_json=str(row["breakdown_json"]),
            base_production_cost=float(row["base_production_cost"]),
            net_sale_price=float(row["net_sale_price"]),
            gst_rate_percent=float(row["gst_rate_percent"]),
            gst_type=str(row["gst_type"]),
            gst_mode=str(row["gst_mode"]),
            cgst_amount=float(row["cgst_amount"]),
            sgst_amount=float(row["sgst_amount"]),
            igst_amount=float(row["igst_amount"]),
            total_tax_amount=float(row["total_tax_amount"]),
            unit_final_price=float(row["unit_final_price"]),
            final_quote_price=float(row["final_quote_price"]),
            notes=str(row["notes"]),
        )

    def next_quote_number(self, prefix: str = "QT") -> str:
        clean_prefix = (prefix or "QT").strip().upper()
        today = datetime.now().strftime("%Y%m%d")
        like_pattern = f"{clean_prefix}-{today}-%"
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT quote_number FROM quotes WHERE quote_number LIKE ?",
                (like_pattern,),
            ).fetchall()
        max_seq = 0
        for r in rows:
            parts = str(r["quote_number"]).rsplit("-", 1)
            if len(parts) == 2 and parts[1].isdigit():
                max_seq = max(max_seq, int(parts[1]))
        return f"{clean_prefix}-{today}-{max_seq + 1:04d}"

    def list_all(self, search: str = "", status: str = "All") -> list[QuoteRecord]:
        clauses: list[str] = []
        params: list[object] = []
        if search.strip():
            term = f"%{search.strip()}%"
            clauses.append(
                "(quote_number LIKE ? OR customer_name LIKE ? OR customer_company LIKE ? OR part_name LIKE ?)"
            )
            params.extend([term, term, term, term])
        if status and status != "All":
            clauses.append("status = ?")
            params.append(status)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM quotes {where_sql} ORDER BY created_at DESC, id DESC",
                params,
            ).fetchall()
            return [self._row_to_entity(r) for r in rows]

    def get_by_id(self, quote_id: int) -> QuoteRecord | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
            return self._row_to_entity(row) if row else None

    def save(self, quote: QuoteRecord) -> QuoteRecord:
        """Insert a new quote or update an existing quote by id."""
        now_iso = datetime.now().isoformat(timespec="seconds")
        quote.updated_at = now_iso
        if not quote.created_at:
            quote.created_at = now_iso

        with self.db.connect() as conn:
            if quote.id is None:
                cur = conn.execute(
                    """
                    INSERT INTO quotes (
                        quote_number, created_at, updated_at, valid_until, status,
                        customer_name, customer_company, customer_email, customer_phone,
                        customer_address, customer_shipping_address, customer_gstin,
                        part_name, printer_id, printer_name, filament_id, filament_name,
                        quantity, job_count, bulk_discount_percent, direct_discount_amount,
                        inputs_json, breakdown_json, base_production_cost, net_sale_price,
                        gst_rate_percent, gst_type, gst_mode, cgst_amount, sgst_amount,
                        igst_amount, total_tax_amount, unit_final_price, final_quote_price, notes
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    """,
                    (
                        quote.quote_number,
                        quote.created_at,
                        quote.updated_at,
                        quote.valid_until,
                        quote.status,
                        quote.customer_name,
                        quote.customer_company,
                        quote.customer_email,
                        quote.customer_phone,
                        quote.customer_address,
                        quote.customer_shipping_address,
                        quote.customer_gstin,
                        quote.part_name,
                        quote.printer_id,
                        quote.printer_name,
                        quote.filament_id,
                        quote.filament_name,
                        int(quote.quantity),
                        int(quote.job_count),
                        float(quote.bulk_discount_percent),
                        float(quote.direct_discount_amount),
                        quote.inputs_json,
                        quote.breakdown_json,
                        float(quote.base_production_cost),
                        float(quote.net_sale_price),
                        float(quote.gst_rate_percent),
                        quote.gst_type,
                        quote.gst_mode,
                        float(quote.cgst_amount),
                        float(quote.sgst_amount),
                        float(quote.igst_amount),
                        float(quote.total_tax_amount),
                        float(quote.unit_final_price),
                        float(quote.final_quote_price),
                        quote.notes,
                    ),
                )
                quote.id = int(cur.lastrowid)
            else:
                conn.execute(
                    """
                    UPDATE quotes SET
                        quote_number = ?, updated_at = ?, valid_until = ?, status = ?,
                        customer_name = ?, customer_company = ?, customer_email = ?,
                        customer_phone = ?, customer_address = ?, customer_shipping_address = ?,
                        customer_gstin = ?, part_name = ?, printer_id = ?, printer_name = ?,
                        filament_id = ?, filament_name = ?, quantity = ?, job_count = ?,
                        bulk_discount_percent = ?, direct_discount_amount = ?,
                        inputs_json = ?, breakdown_json = ?, base_production_cost = ?,
                        net_sale_price = ?, gst_rate_percent = ?, gst_type = ?, gst_mode = ?,
                        cgst_amount = ?, sgst_amount = ?, igst_amount = ?, total_tax_amount = ?,
                        unit_final_price = ?, final_quote_price = ?, notes = ?
                    WHERE id = ?
                    """,
                    (
                        quote.quote_number,
                        quote.updated_at,
                        quote.valid_until,
                        quote.status,
                        quote.customer_name,
                        quote.customer_company,
                        quote.customer_email,
                        quote.customer_phone,
                        quote.customer_address,
                        quote.customer_shipping_address,
                        quote.customer_gstin,
                        quote.part_name,
                        quote.printer_id,
                        quote.printer_name,
                        quote.filament_id,
                        quote.filament_name,
                        int(quote.quantity),
                        int(quote.job_count),
                        float(quote.bulk_discount_percent),
                        float(quote.direct_discount_amount),
                        quote.inputs_json,
                        quote.breakdown_json,
                        float(quote.base_production_cost),
                        float(quote.net_sale_price),
                        float(quote.gst_rate_percent),
                        quote.gst_type,
                        quote.gst_mode,
                        float(quote.cgst_amount),
                        float(quote.sgst_amount),
                        float(quote.igst_amount),
                        float(quote.total_tax_amount),
                        float(quote.unit_final_price),
                        float(quote.final_quote_price),
                        quote.notes,
                        quote.id,
                    ),
                )
            return quote

    def update_status(self, quote_id: int, status: str) -> None:
        now_iso = datetime.now().isoformat(timespec="seconds")
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE quotes SET status = ?, updated_at = ? WHERE id = ?",
                (status, now_iso, quote_id),
            )

    def duplicate(self, quote_id: int, prefix: str = "QT") -> QuoteRecord:
        original = self.get_by_id(quote_id)
        if original is None:
            raise ValueError(f"Quote id={quote_id} not found.")
        now_iso = datetime.now().isoformat(timespec="seconds")
        copy = QuoteRecord(
            id=None,
            quote_number=self.next_quote_number(prefix),
            created_at=now_iso,
            updated_at=now_iso,
            valid_until=original.valid_until,
            status="Draft",
            customer_name=original.customer_name,
            customer_company=original.customer_company,
            customer_email=original.customer_email,
            customer_phone=original.customer_phone,
            customer_address=original.customer_address,
            customer_shipping_address=original.customer_shipping_address,
            customer_gstin=original.customer_gstin,
            part_name=f"{original.part_name} (Copy)",
            printer_id=original.printer_id,
            printer_name=original.printer_name,
            filament_id=original.filament_id,
            filament_name=original.filament_name,
            quantity=original.quantity,
            job_count=original.job_count,
            bulk_discount_percent=original.bulk_discount_percent,
            direct_discount_amount=original.direct_discount_amount,
            inputs_json=original.inputs_json,
            breakdown_json=original.breakdown_json,
            base_production_cost=original.base_production_cost,
            net_sale_price=original.net_sale_price,
            gst_rate_percent=original.gst_rate_percent,
            gst_type=original.gst_type,
            gst_mode=original.gst_mode,
            cgst_amount=original.cgst_amount,
            sgst_amount=original.sgst_amount,
            igst_amount=original.igst_amount,
            total_tax_amount=original.total_tax_amount,
            unit_final_price=original.unit_final_price,
            final_quote_price=original.final_quote_price,
            notes=original.notes,
        )
        return self.save(copy)

    def delete(self, quote_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM quotes WHERE id = ?", (quote_id,))
