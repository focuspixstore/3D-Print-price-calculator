"""Integration tests for SQLite initialization, seeding, CRUD, backup/restore, and PDF export."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from PIL import Image

from database.db_manager import DatabaseManager
from database.repositories import (
    FilamentRepository,
    PresetRepository,
    PrinterRepository,
    QuoteRepository,
    SettingsRepository,
)
from models.entities import (
    CalculationInput,
    FilamentProfile,
    GstMode,
    GstType,
    MiscCostItem,
    OverheadPreset,
    PrinterProfile,
    QuoteRecord,
)
from services.pdf_service import generate_quote_pdf
from services.pricing_service import calculate_cost_breakdown


def test_auto_seed_and_idempotency(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PRINTQUOTE_DATA_DIR", str(tmp_path))

    db1 = DatabaseManager()
    printers_repo = PrinterRepository(db1)
    filaments_repo = FilamentRepository(db1)
    presets_repo = PresetRepository(db1)
    settings_repo = SettingsRepository(db1)

    printers = printers_repo.list_all()
    filaments = filaments_repo.list_all()
    presets = presets_repo.list_all()

    # Bambu Lab P2S seeded as default
    assert any(p.name == "Bambu Lab P2S" and p.is_default for p in printers)
    assert len(printers) == 2

    # All 10 Bambu Lab / Numakers / Anycubic PLA variants seeded
    brands = {f.brand for f in filaments}
    assert {"Bambu Lab", "Numakers", "Anycubic"}.issubset(brands)
    assert len(filaments) == 10
    assert len(presets) == 3
    assert settings_repo.get("default_gst_rate") == "18.0"

    # Re-initialize on existing DB — counts MUST NOT duplicate
    db2 = DatabaseManager()
    assert len(PrinterRepository(db2).list_all()) == len(printers)
    assert len(FilamentRepository(db2).list_all()) == len(filaments)
    assert len(PresetRepository(db2).list_all()) == len(presets)


def test_repositories_crud_and_duplicate(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PRINTQUOTE_DATA_DIR", str(tmp_path))
    db = DatabaseManager()

    # Printer CRUD + Duplicate + Set Default
    p_repo = PrinterRepository(db)
    created_p = p_repo.create(
        PrinterProfile(
            name="Prusa MK4S",
            brand="Prusa",
            purchase_cost=95000.0,
            power_consumption_watts=110.0,
            depreciation_hours=5000.0,
            maintenance_cost_per_hour=12.0,
            failure_rate_percent=4.0,
        )
    )
    assert created_p.id is not None
    created_p.power_consumption_watts = 115.0
    p_repo.update(created_p)
    assert p_repo.get_by_id(created_p.id).power_consumption_watts == 115.0

    dup_p = p_repo.duplicate(created_p.id)
    assert dup_p.name == "Prusa MK4S (Copy)"
    assert dup_p.is_default is False
    p_repo.set_default(dup_p.id)
    assert p_repo.get_by_id(dup_p.id).is_default is True
    p_repo.delete(dup_p.id)
    assert p_repo.get_by_id(dup_p.id) is None

    # Filament CRUD + Duplicate + Search
    f_repo = FilamentRepository(db)
    created_f = f_repo.create(
        FilamentProfile(
            brand="eSUN",
            material_type="PETG",
            name="PETG Pro",
            spool_weight_grams=1000.0,
            spool_price=1850.0,
            color_hex="#0288D1",
        )
    )
    dup_f = f_repo.duplicate(created_f.id)
    assert dup_f.name == "PETG Pro (Copy)"
    assert len(f_repo.list_all(search="eSUN")) == 2
    f_repo.delete(dup_f.id)
    assert len(f_repo.list_all(search="eSUN")) == 1

    # Overhead Preset CRUD + Duplicate
    pr_repo = PresetRepository(db)
    created_pr = pr_repo.create(OverheadPreset(name="Night Tariff", electricity_rate_per_kwh=6.5))
    dup_pr = pr_repo.duplicate(created_pr.id)
    assert dup_pr.name == "Night Tariff (Copy)"
    pr_repo.delete(dup_pr.id)

    # Quote save, search, status update, duplicate
    q_repo = QuoteRepository(db)
    inp = CalculationInput(part_name="Drone Motor Mount", part_weight_g=45.0, print_hours=2, print_minutes=15)
    bd = calculate_cost_breakdown(inp)
    qnum = q_repo.next_quote_number("QT")
    q = QuoteRecord(
        quote_number=qnum,
        created_at=datetime.now().isoformat(timespec="seconds"),
        updated_at=datetime.now().isoformat(timespec="seconds"),
        valid_until="2027-01-15",
        status="Draft",
        customer_name="Aarav Sharma",
        customer_company="AeroWorks India",
        customer_email="aarav@aeroworks.in",
        customer_phone="+91 99887 76655",
        customer_address="Pune, Maharashtra",
        customer_gstin="27BBBBB1111B1Z2",
        part_name=inp.part_name,
        printer_id=1,
        printer_name="Bambu Lab P2S",
        filament_id=1,
        filament_name="Bambu Lab — PLA Tough",
        quantity=bd.quantity,
        bulk_discount_percent=bd.bulk_discount_percent,
        inputs_json=json.dumps(inp.to_dict()),
        breakdown_json=json.dumps(bd.to_dict()),
        base_production_cost=bd.batch_base_production_cost,
        net_sale_price=bd.net_sale_price,
        gst_rate_percent=bd.gst_rate_percent,
        gst_type=bd.gst_type,
        gst_mode=bd.gst_mode,
        cgst_amount=bd.cgst_amount,
        sgst_amount=bd.sgst_amount,
        igst_amount=bd.igst_amount,
        total_tax_amount=bd.total_tax_amount,
        unit_final_price=bd.unit_final_price,
        final_quote_price=bd.final_quote_price,
        notes="Deliver in matte black.",
    )
    saved_q = q_repo.save(q)
    assert saved_q.id is not None
    q_repo.update_status(saved_q.id, "Approved")
    assert q_repo.get_by_id(saved_q.id).status == "Approved"
    assert len(q_repo.list_all(search="AeroWorks", status="Approved")) == 1

    dup_q = q_repo.duplicate(saved_q.id)
    assert dup_q.quote_number != saved_q.quote_number
    assert dup_q.status == "Draft"


def test_atomic_backup_and_restore(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PRINTQUOTE_DATA_DIR", str(tmp_path / "data"))
    db = DatabaseManager()
    settings = SettingsRepository(db)
    settings.set("company_name", "Original Studio Pvt Ltd")

    backup_file = tmp_path / "backup.db"
    db.backup_database(backup_file)
    assert backup_file.is_file()

    # Mutate live database
    settings.set("company_name", "Mutated Name")
    assert settings.get("company_name") == "Mutated Name"

    # Restore from backup and verify original state returns
    db.restore_database(backup_file)
    assert settings.get("company_name") == "Original Studio Pvt Ltd"


def test_pdf_quote_generation_with_unicode_inr_logo_and_breakdown_toggle(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PRINTQUOTE_DATA_DIR", str(tmp_path / "data"))
    db = DatabaseManager()
    settings = SettingsRepository(db)

    # Create a real PNG logo for testing image embedding
    logo_path = tmp_path / "test_logo.png"
    Image.new("RGBA", (120, 120), (13, 148, 136, 255)).save(logo_path)
    settings.set("company_logo_path", str(logo_path))
    business = settings.get_business_profile()

    for show_breakdown, gst_type, gst_mode in [
        (False, GstType.CGST_SGST.value, GstMode.EXCLUSIVE.value),
        (True, GstType.IGST.value, GstMode.INCLUSIVE.value),
    ]:
        inp = CalculationInput(
            part_name="Enclosure Housing Rev-B",
            part_weight_g=140.0,
            support_purge_weight_g=25.0,
            print_hours=5,
            print_minutes=20,
            misc_items=[MiscCostItem("Brass Inserts x4", 32.0)],
            quantity=5,
            bulk_discount_percent=5.0,
            gst_type=gst_type,
            gst_mode=gst_mode,
            gst_rate_percent=18.0,
            show_breakdown_on_pdf=show_breakdown,
        )
        bd = calculate_cost_breakdown(inp)
        quote = QuoteRecord(
            quote_number=f"QT-TEST-{int(show_breakdown)}",
            created_at="2026-12-27T18:30:00",
            updated_at="2026-12-27T18:30:00",
            valid_until="2027-01-11",
            status="Sent",
            customer_name="Riya Verma",
            customer_company="MechaCraft Robotics",
            customer_email="riya@mechacraft.in",
            customer_phone="+91 98111 22334",
            customer_address="Hyderabad, Telangana",
            customer_gstin="36CCCCC2222C1Z9",
            part_name=inp.part_name,
            printer_id=1,
            printer_name="Bambu Lab P2S",
            filament_id=1,
            filament_name="Bambu Lab — PLA Basic",
            quantity=bd.quantity,
            bulk_discount_percent=bd.bulk_discount_percent,
            inputs_json=json.dumps(inp.to_dict()),
            breakdown_json=json.dumps(bd.to_dict()),
            base_production_cost=bd.batch_base_production_cost,
            net_sale_price=bd.net_sale_price,
            gst_rate_percent=bd.gst_rate_percent,
            gst_type=bd.gst_type,
            gst_mode=bd.gst_mode,
            cgst_amount=bd.cgst_amount,
            sgst_amount=bd.sgst_amount,
            igst_amount=bd.igst_amount,
            total_tax_amount=bd.total_tax_amount,
            unit_final_price=bd.unit_final_price,
            final_quote_price=bd.final_quote_price,
            notes="Urgent batch with ±0.2 mm tolerance.",
        )

        out_pdf = tmp_path / f"quote_{gst_type}_{int(show_breakdown)}.pdf"
        generated = generate_quote_pdf(out_pdf, quote, inp, bd, business)
        assert generated.is_file()
        raw = generated.read_bytes()
        assert raw.startswith(b"%PDF-")
        assert len(raw) > 2500
