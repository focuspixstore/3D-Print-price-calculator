"""Headless UI smoke tests verifying Flet 1.2.1 view instantiation and end-to-end flows."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import flet as ft

from main import build_app
from models.entities import GstMode, GstType, PricingStrategy
from ui.calculator_view import CalculatorView
from ui.history_view import HistoryView
from ui.profiles_view import ProfilesView
from ui.settings_view import SettingsView
from ui.state import AppController


class _MockPage:
    """Minimal Flet 1.2.1 Page stand-in for headless widget/controller verification."""

    def __init__(self, width: float = 1280) -> None:
        self.title = ""
        self.padding = 0
        self.width = width
        self.theme = None
        self.dark_theme = None
        self.theme_mode = ft.ThemeMode.SYSTEM
        self.appbar = None
        self.navigation_bar = None
        self.on_resize = None
        self.platform = ft.PagePlatform.WINDOWS
        self.controls: list[ft.Control] = []
        self.services: list[object] = []
        self.overlay: list[object] = []
        self.dialogs: list[object] = []

    def add(self, *controls) -> None:
        self.controls.extend(controls)

    def show_dialog(self, dialog) -> None:
        self.dialogs.append(dialog)

    def pop_dialog(self):
        return self.dialogs.pop() if self.dialogs else None

    def update(self) -> None:
        pass


def test_build_app_desktop_and_mobile_layouts(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PRINTQUOTE_DATA_DIR", str(tmp_path))

    desktop_page = _MockPage(width=1280)
    ctrl = build_app(desktop_page)  # type: ignore[arg-type]
    assert desktop_page.appbar is not None
    assert desktop_page.navigation_bar is None  # Uses NavigationRail on desktop
    assert len(desktop_page.controls) == 1
    assert len(desktop_page.services) == 2  # FilePicker + Share

    # Simulate resizing to compact mobile width (< 900)
    desktop_page.width = 420
    desktop_page.on_resize(None)
    assert desktop_page.navigation_bar is not None

    # Navigate across all 4 tabs cleanly
    for idx in (0, 1, 2, 3):
        ctrl.navigate_to(idx)


def test_calculator_save_reload_charts_and_pdf_export(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PRINTQUOTE_DATA_DIR", str(tmp_path))
    page = _MockPage(width=1280)
    ctrl = AppController(page)  # type: ignore[arg-type]

    calc = CalculatorView(ctrl)
    profiles = ProfilesView(ctrl)
    history = HistoryView(ctrl)
    settings = SettingsView(ctrl)

    assert calc.last_breakdown is not None
    assert calc.last_breakdown.final_quote_price > 0

    # Add a misc item, toggle Markup %, switch to Bar Chart, and set IGST Inclusive
    calc.misc_desc_tf.value = "M4 Threaded Inserts"
    calc.misc_cost_tf.value = "55"
    calc._on_add_misc_item()
    assert len(calc.misc_items) == 1

    calc.strategy_seg.selected = {PricingStrategy.MARKUP.value}
    calc._on_strategy_change()
    calc.chart_toggle_seg.selected = {"bar"}
    calc._on_chart_mode_change()
    calc.gst_type_seg.selected = {GstType.IGST.value}
    calc.gst_mode_seg.selected = {GstMode.INCLUSIVE.value}
    calc.quantity_tf.value = "3"
    calc.bulk_discount_tf.value = "5"
    bd = calc.recalculate(update_ui=False)
    assert bd is not None
    assert bd.quantity == 3
    assert bd.igst_amount > 0

    # Save quote and verify History view picks it up
    saved = calc.save_current_quote()
    assert saved is not None
    history.refresh(update_ui=False)
    assert len(ctrl.quotes.list_all()) == 1

    # Reload into calculator and verify fields restored
    calc.load_quote(saved)
    assert calc.quantity_tf.value == "3"
    assert len(calc.misc_items) == 1

    # Generate PDF directly through controller
    pdf_path = ctrl.build_pdf_for_quote(saved)
    assert pdf_path.is_file()
    assert pdf_path.read_bytes().startswith(b"%PDF-")

    # Verify Settings save round-trip
    settings.company_name_tf.value = "NextGen 3D Studio"
    settings._on_save_settings()
    assert ctrl.get_business_profile().company_name == "NextGen 3D Studio"
    profiles.refresh(update_ui=False)
