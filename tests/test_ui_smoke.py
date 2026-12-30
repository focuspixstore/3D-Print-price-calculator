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
        self.window = SimpleNamespace(icon=None)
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


def _collect_image_srcs(control: object) -> list[str]:
    """Recursively collect ft.Image.src values inside a Flet control tree."""
    found: list[str] = []
    if isinstance(control, ft.Image) and isinstance(control.src, str):
        found.append(control.src)
    content = getattr(control, "content", None)
    if content is not None:
        found.extend(_collect_image_srcs(content))
    controls = getattr(control, "controls", None)
    if isinstance(controls, list):
        for child in controls:
            found.extend(_collect_image_srcs(child))
    return found


def test_build_app_desktop_and_mobile_layouts(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PRINTQUOTE_DATA_DIR", str(tmp_path))

    desktop_page = _MockPage(width=1280)
    ctrl = build_app(desktop_page)  # type: ignore[arg-type]
    assert desktop_page.window.icon == "icon.ico"
    assert desktop_page.appbar is not None
    assert "icon.png" in _collect_image_srcs(desktop_page.appbar.leading)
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


def test_app_icon_and_section_illustrations_exist_and_are_wired(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PRINTQUOTE_DATA_DIR", str(tmp_path))
    assets_root = Path(__file__).resolve().parent.parent / "assets"
    expected_files = [
        assets_root / "icon.png",
        assets_root / "icon.ico",
        assets_root / "splash.png",
        assets_root / "windows" / "icon.ico",
        assets_root / "illustrations" / "material_filament.png",
        assets_root / "illustrations" / "overhead_pricing.png",
        assets_root / "illustrations" / "tooling_processing.png",
        assets_root / "illustrations" / "final_summary.png",
    ]
    for path in expected_files:
        assert path.is_file() and path.stat().st_size > 0, f"Missing asset: {path}"

    page = _MockPage(width=1280)
    ctrl = AppController(page)  # type: ignore[arg-type]
    calc = CalculatorView(ctrl)
    assert "illustrations/material_filament.png" in _collect_image_srcs(calc.material_card)
    assert "illustrations/overhead_pricing.png" in _collect_image_srcs(calc.overhead_card)
    assert "illustrations/tooling_processing.png" in _collect_image_srcs(calc.labor_card)
    assert "illustrations/final_summary.png" in _collect_image_srcs(calc.summary_card)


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

    # Add a misc item, software overhead, switch to Multiplier, add a 2nd job, apply % & direct Rs. discounts
    calc.software_hr_tf.value = "25"
    calc.software_flat_tf.value = "40"
    calc.misc_desc_tf.value = "M4 Threaded Inserts"
    calc.misc_cost_tf.value = "55"
    calc._on_add_misc_item()
    assert len(calc.misc_items) == 1

    calc._set_multiplier(2.25)
    calc.direct_discount_tf.value = "50"
    calc.quantity_tf.value = "3"
    calc.bulk_discount_tf.value = "5"

    # Separate shipping address toggle
    calc.customer_name_tf.value = "Meera Nair"
    calc.customer_billing_address_tf.value = "Billing Street, Kochi"
    calc.same_shipping_switch.value = False
    calc._on_same_shipping_toggle()
    assert calc.customer_shipping_address_tf.visible is True
    calc.customer_shipping_address_tf.value = "Warehouse 9, Ernakulam"

    # Add a second job to the same project
    calc.add_job_to_project()
    assert len(calc.project_jobs) == 2
    calc.part_name_tf.value = "Part 2 — Motor Cover"
    calc.project_discount_pct_tf.value = "5"
    calc.project_direct_discount_tf.value = "100"

    # Switch between Inline Item Table and Detailed Breakup + Bar Chart
    calc.summary_mode_seg.selected = {"breakup"}
    calc._on_summary_mode_change()
    calc.chart_toggle_seg.selected = {"bar"}
    calc._on_chart_mode_change()
    calc.gst_type_seg.selected = {GstType.IGST.value}
    calc.gst_mode_seg.selected = {GstMode.INCLUSIVE.value}
    bd = calc.recalculate(update_ui=False)
    assert bd is not None
    assert calc.last_project_breakdown is not None
    assert calc.last_project_breakdown.total_jobs_count == 2
    assert calc.last_project_breakdown.total_software_overhead_cost > 0
    assert calc.last_project_breakdown.igst_amount > 0

    # Save multi-job quote and verify History view picks it up
    saved = calc.save_current_quote()
    assert saved is not None
    assert saved.job_count == 2
    assert saved.customer_shipping_address == "Warehouse 9, Ernakulam"
    history.refresh(update_ui=False)
    assert len(ctrl.quotes.list_all()) == 1

    # Reload into calculator and verify both jobs & shipping address restored
    calc.load_quote(saved)
    assert len(calc.project_jobs) == 2
    assert calc.customer_shipping_address_tf.value == "Warehouse 9, Ernakulam"

    # Generate PDF, Excel, and JSON directly through controller
    pdf_path = ctrl.build_pdf_for_quote(saved)
    xlsx_path = ctrl.build_excel_for_quote(saved)
    json_path = ctrl.build_json_for_quote(saved)
    assert pdf_path.is_file() and pdf_path.read_bytes().startswith(b"%PDF-")
    assert xlsx_path.is_file() and xlsx_path.stat().st_size > 1000
    assert json_path.is_file() and '"line_items"' in json_path.read_text(encoding="utf-8")

    # Verify Settings save round-trip
    settings.company_name_tf.value = "NextGen 3D Studio"
    settings.software_hr_tf.value = "30"
    settings._on_save_settings()
    assert ctrl.get_business_profile().company_name == "NextGen 3D Studio"
    assert ctrl.settings.get("software_overhead_per_hour") == "30.00"
    profiles.refresh(update_ui=False)


def _iter_controls(control: object):
    """Yield a control and all descendant controls."""
    yield control
    content = getattr(control, "content", None)
    if content is not None:
        yield from _iter_controls(content)
    controls = getattr(control, "controls", None)
    if isinstance(controls, list):
        for child in controls:
            yield from _iter_controls(child)


def test_profiles_dialogs_layout_save_and_direct_default_switching(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PRINTQUOTE_DATA_DIR", str(tmp_path))
    page = _MockPage(width=1280)
    ctrl = AppController(page)  # type: ignore[arg-type]
    calc = CalculatorView(ctrl)
    profiles = ProfilesView(ctrl)
    ctrl.on_default_changed = calc.apply_default_profile
    ctrl.on_data_changed.extend(
        [
            lambda: calc.refresh_profiles_and_defaults(apply_defaults=False),
            lambda: profiles.refresh(update_ui=False),
        ]
    )

    # 1. Verify all 3 dialogs use AlertDialog(scrollable=True), no inner Column scroll,
    #    and every input inside horizontal ft.Row has expand=True (prevents right overflow)
    for open_fn in (
        lambda: profiles.open_printer_dialog(None),
        lambda: profiles.open_filament_dialog(None),
        lambda: profiles.open_preset_dialog(None),
    ):
        page.dialogs.clear()
        open_fn()
        assert len(page.dialogs) == 1
        dlg = page.dialogs[-1]
        assert isinstance(dlg, ft.AlertDialog)
        assert dlg.scrollable is True
        inner_col = dlg.content.content
        assert isinstance(inner_col, ft.Column)
        assert inner_col.scroll is None
        for row in inner_col.controls:
            if isinstance(row, ft.Row):
                for child in row.controls:
                    if isinstance(child, (ft.TextField, ft.Dropdown)):
                        assert child.expand is True
        # Cancel closes cleanly
        cancel_btn = dlg.actions[0]
        cancel_btn.on_click(None)
        assert len(page.dialogs) == 0

    # 2. Verify Edit Printer dialog Save pops AlertDialog BEFORE showing SnackBar
    printers = ctrl.printers.list_all()
    second_printer = next(p for p in printers if not p.is_default)
    profiles.open_printer_dialog(second_printer)
    dlg = page.dialogs[-1]
    save_btn = dlg.actions[1]
    # Toggle Set as Default Printer inside dialog and save
    switches = [c for c in _iter_controls(dlg.content) if isinstance(c, ft.Switch)]
    assert len(switches) == 1
    switches[0].value = True
    save_btn.on_click(None)
    assert all(not isinstance(d, ft.AlertDialog) for d in page.dialogs)
    assert any(isinstance(d, ft.SnackBar) for d in page.dialogs)
    assert ctrl.printers.get_default().id == second_printer.id
    assert calc.printer_dd.value == str(second_printer.id)

    # 3. Verify 1-click "Set Default" button exists on non-default cards across all 3 tabs
    #    and directly switches defaults + syncs unsaved Calculator job
    for tab_list in (profiles.printers_list, profiles.filaments_list, profiles.presets_list):
        set_default_btns = [
            c
            for c in _iter_controls(tab_list)
            if isinstance(c, ft.OutlinedButton) and c.content == "Set Default"
        ]
        assert len(set_default_btns) >= 1

    # Click Set Default directly on a non-default filament
    non_default_filament = next(f for f in ctrl.filaments.list_all() if not f.is_default)
    profiles._set_default_filament(non_default_filament.id)
    assert ctrl.filaments.get_default().id == non_default_filament.id
    assert calc.filament_dd.value == str(non_default_filament.id)

    # Click Set Default directly on a non-default overhead preset
    non_default_preset = next(pr for pr in ctrl.presets.list_all() if not pr.is_default)
    profiles._set_default_preset(non_default_preset.id)
    assert next(pr for pr in ctrl.presets.list_all() if pr.is_default).id == non_default_preset.id
    assert calc.preset_dd.value == str(non_default_preset.id)


def test_no_expanded_child_inside_wrapped_rows_across_all_views(tmp_path: Path, monkeypatch):
    """Guard against Flutter ParentDataWidget crash (Expanded inside Wrap -> release grey screen)."""
    monkeypatch.setenv("PRINTQUOTE_DATA_DIR", str(tmp_path))
    page = _MockPage(width=1280)
    ctrl = AppController(page)  # type: ignore[arg-type]

    calc = CalculatorView(ctrl)
    profiles = ProfilesView(ctrl)
    history = HistoryView(ctrl)
    settings = SettingsView(ctrl)

    # Save a quote so HistoryView also renders full quote cards
    saved = calc.save_current_quote()
    assert saved is not None
    history.refresh(update_ui=False)
    assert len(history.quotes_col.controls) == 1

    for view_name, root in [
        ("CalculatorView", calc.root),
        ("ProfilesView", profiles.root),
        ("HistoryView", history.root),
        ("SettingsView", settings.root),
    ]:
        for ctrl_node in _iter_controls(root):
            if isinstance(ctrl_node, ft.Row) and getattr(ctrl_node, "wrap", False):
                for child in ctrl_node.controls or []:
                    assert not getattr(child, "expand", False), (
                        f"Invalid Flutter layout in {view_name}: "
                        f"{type(child).__name__} has expand=True inside Row(wrap=True)"
                    )
