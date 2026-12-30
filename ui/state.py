"""Application controller coordinating repositories, dialogs, PDF/Excel/JSON export, and navigation."""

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
    ProjectBreakdown,
    ProjectInput,
    QuoteRecord,
)
from services.export_service import (
    export_quote_to_excel,
    export_quote_to_json,
    export_quotes_history_to_excel,
    export_quotes_history_to_json,
)
from services.pdf_service import generate_project_quote_pdf
from services.pricing_service import calculate_project_breakdown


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
        self.on_default_changed: Callable[[str], None] = lambda _kind: None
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
        try:
            self.page.update()
        except Exception:
            pass

    def get_business_profile(self) -> BusinessProfile:
        return self.settings.get_business_profile()

    @staticmethod
    def parse_quote_project(quote: QuoteRecord) -> tuple[ProjectInput, ProjectBreakdown]:
        """Parse either a v2 multi-job quote or legacy v1 single-job quote into Project objects."""
        raw_inputs = json.loads(quote.inputs_json)
        project_input = ProjectInput.from_dict(raw_inputs)
        project_breakdown = calculate_project_breakdown(project_input)
        return project_input, project_breakdown

    def _safe_stem(self, quote_number: str) -> str:
        return "".join(c if c.isalnum() or c in "-_" else "_" for c in quote_number) or "quote"

    def build_pdf_for_quote(
        self,
        quote: QuoteRecord,
        project_input: ProjectInput | None = None,
        project_breakdown: ProjectBreakdown | None = None,
        dest_path: Path | None = None,
    ) -> Path:
        """Generate a print-ready PDF file for a QuoteRecord and return its path."""
        if project_input is None or project_breakdown is None:
            project_input, project_breakdown = self.parse_quote_project(quote)
        business = self.get_business_profile()
        if dest_path is None:
            dest_path = get_exports_dir() / f"{self._safe_stem(quote.quote_number)}.pdf"
        return generate_project_quote_pdf(
            output_path=dest_path,
            quote=quote,
            project_input=project_input,
            project_breakdown=project_breakdown,
            business=business,
        )

    def build_excel_for_quote(
        self,
        quote: QuoteRecord,
        project_input: ProjectInput | None = None,
        project_breakdown: ProjectBreakdown | None = None,
        dest_path: Path | None = None,
        include_detailed_breakup: bool | None = None,
    ) -> Path:
        """Generate a formatted Excel (.xlsx) workbook for a QuoteRecord."""
        if project_input is None or project_breakdown is None:
            project_input, project_breakdown = self.parse_quote_project(quote)
        business = self.get_business_profile()
        if dest_path is None:
            dest_path = get_exports_dir() / f"{self._safe_stem(quote.quote_number)}.xlsx"
        return export_quote_to_excel(
            output_path=dest_path,
            quote=quote,
            project_input=project_input,
            project_breakdown=project_breakdown,
            business=business,
            include_detailed_breakup=include_detailed_breakup,
        )

    def build_json_for_quote(
        self,
        quote: QuoteRecord,
        project_input: ProjectInput | None = None,
        project_breakdown: ProjectBreakdown | None = None,
        dest_path: Path | None = None,
        include_detailed_breakup: bool | None = None,
    ) -> Path:
        """Generate a structured JSON export for a QuoteRecord."""
        if project_input is None or project_breakdown is None:
            project_input, project_breakdown = self.parse_quote_project(quote)
        business = self.get_business_profile()
        if dest_path is None:
            dest_path = get_exports_dir() / f"{self._safe_stem(quote.quote_number)}.json"
        return export_quote_to_json(
            output_path=dest_path,
            quote=quote,
            project_input=project_input,
            project_breakdown=project_breakdown,
            business=business,
            include_detailed_breakup=include_detailed_breakup,
        )

    async def _save_file_with_dialog(
        self,
        temp_file: Path,
        dialog_title: str,
        default_name: str,
        extension: str,
        label: str,
    ) -> Path | None:
        try:
            raw_bytes = temp_file.read_bytes()
            saved_path = await self.file_picker.save_file(
                dialog_title=dialog_title,
                file_name=default_name,
                allowed_extensions=[extension],
                src_bytes=raw_bytes,
            )
            if saved_path:
                dest = Path(saved_path)
                if dest.suffix.lower() != f".{extension}":
                    dest = dest.with_suffix(f".{extension}")
                if dest.resolve() != temp_file.resolve():
                    shutil.copy2(temp_file, dest)
                self.notify(f"{label} exported to {dest}")
                return dest
            return None
        except Exception:
            self.notify(f"{label} saved to {temp_file}")
            return temp_file

    async def export_pdf_interactive(
        self,
        quote: QuoteRecord,
        project_input: ProjectInput | None = None,
        project_breakdown: ProjectBreakdown | None = None,
    ) -> Path | None:
        temp_pdf = self.build_pdf_for_quote(quote, project_input, project_breakdown)
        return await self._save_file_with_dialog(
            temp_pdf,
            "Export PDF Quote",
            f"{self._safe_stem(quote.quote_number)}.pdf",
            "pdf",
            "PDF quote",
        )

    async def export_excel_interactive(
        self,
        quote: QuoteRecord,
        project_input: ProjectInput | None = None,
        project_breakdown: ProjectBreakdown | None = None,
    ) -> Path | None:
        temp_xlsx = self.build_excel_for_quote(quote, project_input, project_breakdown)
        return await self._save_file_with_dialog(
            temp_xlsx,
            "Export Quote to Excel (.xlsx)",
            f"{self._safe_stem(quote.quote_number)}.xlsx",
            "xlsx",
            "Excel workbook",
        )

    async def export_json_interactive(
        self,
        quote: QuoteRecord,
        project_input: ProjectInput | None = None,
        project_breakdown: ProjectBreakdown | None = None,
    ) -> Path | None:
        temp_json = self.build_json_for_quote(quote, project_input, project_breakdown)
        return await self._save_file_with_dialog(
            temp_json,
            "Export Quote to JSON (.json)",
            f"{self._safe_stem(quote.quote_number)}.json",
            "json",
            "JSON data",
        )

    async def export_history_excel_interactive(self, quotes: list[QuoteRecord]) -> Path | None:
        temp_xlsx = export_quotes_history_to_excel(
            get_exports_dir() / "printquote_history.xlsx",
            quotes,
            self.get_business_profile(),
        )
        return await self._save_file_with_dialog(
            temp_xlsx,
            "Export Quote History to Excel",
            "printquote_history.xlsx",
            "xlsx",
            "History Excel report",
        )

    async def export_history_json_interactive(self, quotes: list[QuoteRecord]) -> Path | None:
        temp_json = export_quotes_history_to_json(
            get_exports_dir() / "printquote_history.json",
            quotes,
            self.get_business_profile(),
        )
        return await self._save_file_with_dialog(
            temp_json,
            "Export Quote History to JSON",
            "printquote_history.json",
            "json",
            "History JSON archive",
        )

    async def share_or_print_pdf(
        self,
        quote: QuoteRecord,
        project_input: ProjectInput | None = None,
        project_breakdown: ProjectBreakdown | None = None,
    ) -> Path:
        """Trigger native OS share sheet on mobile or open system PDF viewer/print on desktop."""
        pdf_path = self.build_pdf_for_quote(quote, project_input, project_breakdown)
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
        return await self._save_file_with_dialog(
            temp_backup,
            "Save Database Backup",
            "printquote3d_backup.db",
            "db",
            "Database backup",
        )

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
