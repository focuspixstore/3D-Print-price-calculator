"""Application controller coordinating repositories, dialogs, PDF export, and navigation."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Callable

import flet as ft

from database.db_manager import DatabaseManager
from database.repositories import (
    FilamentRepository,
    PresetRepository,
    PrinterRepository,
    QuoteRepository,
    SettingsRepository,
)
from database.storage import get_exports_dir, get_logos_dir
from models.entities import (
    BusinessProfile,
    CalculationInput,
    CostBreakdown,
    QuoteRecord,
)
from services.pdf_service import generate_quote_pdf


class AppController:
    """Central state coordinator shared across all views."""

    def __init__(self, page: ft.Page, db: DatabaseManager | None = None) -> None:
        self.page = page
        self.db = db or DatabaseManager()

        self.printers = PrinterRepository(self.db)
        self.filaments = FilamentRepository(self.db)
        self.presets = PresetRepository(self.db)
        self.settings = SettingsRepository(self.db)
        self.quotes = QuoteRepository(self.db)

        # Register Flet 1.2.1 services on the page
        self.file_picker = ft.FilePicker()
        self.share_service = ft.Share()
        if hasattr(self.page, "services") and isinstance(self.page.services, list):
            self.page.services.append(self.file_picker)
            self.page.services.append(self.share_service)

        # Navigation & refresh callbacks wired by main.py
        self.navigate_to: Callable[[int], None] = lambda _idx: None
        self.on_load_quote: Callable[[QuoteRecord], None] = lambda _q: None
        self.on_data_changed: list[Callable[[], None]] = []

    def notify(self, message: str, error: bool = False) -> None:
        """Display a non-blocking Material 3 SnackBar notification."""
        snack = ft.SnackBar(
            content=ft.Text(message, color=ft.Colors.WHITE),
            bgcolor=ft.Colors.RED_700 if error else ft.Colors.TEAL_700,
        )
        try:
            self.page.show_dialog(snack)
            self.page.update()
        except Exception:
            pass

    def broadcast_data_changed(self) -> None:
        """Notify all views when printers, filaments, presets, settings, or quotes change."""
        for callback in self.on_data_changed:
            try:
                callback()
            except Exception:
                pass

    def get_business_profile(self) -> BusinessProfile:
        return self.settings.get_business_profile()

    def build_pdf_for_quote(
        self,
        quote: QuoteRecord,
        calc_input: CalculationInput | None = None,
        breakdown: CostBreakdown | None = None,
        dest_path: Path | None = None,
    ) -> Path:
        """Generate a print-ready PDF file for a QuoteRecord and return its path."""
        ci = calc_input or CalculationInput.from_dict(json.loads(quote.inputs_json))
        bd = breakdown or CostBreakdown.from_dict(json.loads(quote.breakdown_json))
        business = self.get_business_profile()

        if dest_path is None:
            safe_num = "".join(c if c.isalnum() or c in "-_" else "_" for c in quote.quote_number)
            dest_path = get_exports_dir() / f"{safe_num}.pdf"

        return generate_quote_pdf(
            output_path=dest_path,
            quote=quote,
            calc_input=ci,
            breakdown=bd,
            business=business,
        )

    async def export_pdf_interactive(
        self,
        quote: QuoteRecord,
        calc_input: CalculationInput | None = None,
        breakdown: CostBreakdown | None = None,
    ) -> Path | None:
        """Save PDF locally using native Save File dialog (desktop) or exports dir (mobile)."""
        try:
            temp_pdf = self.build_pdf_for_quote(quote, calc_input, breakdown)
            pdf_bytes = temp_pdf.read_bytes()
            default_name = f"{quote.quote_number}.pdf"

            saved_path = await self.file_picker.save_file(
                dialog_title="Export PDF Quote",
                file_name=default_name,
                allowed_extensions=["pdf"],
                src_bytes=pdf_bytes,
            )
            if saved_path:
                dest = Path(saved_path)
                if dest.suffix.lower() != ".pdf":
                    dest = dest.with_suffix(".pdf")
                if dest.resolve() != temp_pdf.resolve():
                    shutil.copy2(temp_pdf, dest)
                self.notify(f"PDF quote exported to {dest}")
                return dest
            # If user cancelled Save As on desktop, keep cache copy silent
            return None
        except Exception:
            # Fallback if running in headless/mobile environment where save_file returns None/errors
            pdf_path = self.build_pdf_for_quote(quote, calc_input, breakdown)
            self.notify(f"PDF saved to {pdf_path}")
            return pdf_path

    async def share_or_print_pdf(
        self,
        quote: QuoteRecord,
        calc_input: CalculationInput | None = None,
        breakdown: CostBreakdown | None = None,
    ) -> Path:
        """Trigger native OS share sheet on mobile or open system PDF viewer/print on desktop."""
        pdf_path = self.build_pdf_for_quote(quote, calc_input, breakdown)
        page_platform = getattr(self.page, "platform", None)
        is_mobile = page_platform in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS)

        if is_mobile:
            try:
                await self.share_service.share_files(
                    files=[ft.ShareFile.from_path(str(pdf_path))],
                    title=f"Quote {quote.quote_number}",
                    subject=f"3D Print Quotation {quote.quote_number} - {quote.part_name}",
                    text=f"Please find attached quotation {quote.quote_number} for {quote.part_name}.",
                )
                self.notify("Opened native share sheet.")
                return pdf_path
            except Exception as ex:
                self.notify(f"Share sheet unavailable ({ex}); saved to {pdf_path}", error=True)
                return pdf_path

        # Desktop: try native share first or open directly in OS default PDF viewer for printing
        try:
            self.open_file_in_os(pdf_path)
            self.notify(f"Opened {pdf_path.name} in PDF viewer for printing/sharing.")
        except Exception as ex:
            self.notify(f"PDF saved to {pdf_path} (could not auto-open: {ex})")
        return pdf_path

    @staticmethod
    def open_file_in_os(path: Path) -> None:
        """Open a file with the host operating system's default viewer."""
        system = platform.system()
        if system == "Windows":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif system == "Darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])

    async def pick_company_logo(self) -> str | None:
        """Open native image picker and copy selected logo into durable app logos directory."""
        files = await self.file_picker.pick_files(
            dialog_title="Select Company Logo (PNG / JPG)",
            allowed_extensions=["png", "jpg", "jpeg", "webp"],
            allow_multiple=False,
        )
        if not files:
            return None
        chosen = files[0]
        src = getattr(chosen, "path", None)
        if not src or not Path(src).is_file():
            return None
        dest = get_logos_dir() / f"company_logo{Path(src).suffix.lower()}"
        shutil.copy2(src, dest)
        return str(dest)

    async def backup_database_interactive(self) -> Path | None:
        """Export an atomic SQLite backup via native Save File dialog."""
        temp_backup = get_exports_dir() / "printquote3d_backup.db"
        self.db.backup_database(temp_backup)
        raw_bytes = temp_backup.read_bytes()
        saved_path = await self.file_picker.save_file(
            dialog_title="Save Database Backup",
            file_name="printquote3d_backup.db",
            allowed_extensions=["db", "sqlite"],
            src_bytes=raw_bytes,
        )
        if saved_path:
            dest = Path(saved_path)
            if dest.resolve() != temp_backup.resolve():
                shutil.copy2(temp_backup, dest)
            self.notify(f"Database backed up to {dest}")
            return dest
        return None

    async def restore_database_interactive(self) -> bool:
        """Pick a SQLite backup file, validate schema, and atomically restore."""
        files = await self.file_picker.pick_files(
            dialog_title="Select PrintQuote 3D Backup (.db)",
            allowed_extensions=["db", "sqlite"],
            allow_multiple=False,
        )
        if not files:
            return False
        src = getattr(files[0], "path", None)
        if not src:
            self.notify("Could not read selected backup file path.", error=True)
            return False
        try:
            self.db.restore_database(Path(src))
            self.broadcast_data_changed()
            self.notify("Database restored successfully! All profiles and quotes reloaded.")
            return True
        except Exception as ex:
            self.notify(f"Restore failed: {ex}", error=True)
            return False
