"""CRUD & Duplicate management view for Printers, Filaments, and Overhead/Tax Presets."""

from __future__ import annotations

from typing import Callable

import flet as ft

from models.entities import FilamentProfile, GstType, OverheadPreset, PrinterProfile
from services.pricing_service import format_inr
from ui.components import illustration_banner, numeric_field, safe_float, safe_int, show_confirm_dialog
from ui.state import AppController

COLOR_SWATCH_PRESETS = [
    ("#00AE42", "Bambu Green"),
    ("#37474F", "Matte Charcoal"),
    ("#1565C0", "Cobalt Blue"),
    ("#E53935", "Crimson Red"),
    ("#D4AF37", "Metallic Silk Gold"),
    ("#AB47BC", "Silk Purple"),
    ("#26A69A", "Teal"),
    ("#FF7043", "Coral Orange"),
    ("#F5F5F5", "Pure White"),
    ("#212121", "Jet Black"),
]


class ProfilesView:
    """Dedicated Profiles tab supporting Add, Edit, Delete, Duplicate, and 1-click Default switching."""

    def __init__(self, controller: AppController) -> None:
        self.ctrl = controller
        self.filament_search_tf = ft.TextField(
            label="Search Filaments (brand, material, name...)",
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            on_change=lambda _: self.refresh(),
            expand=True,
        )
        self.printers_list = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)
        self.filaments_list = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)
        self.presets_list = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)

        self._build_layout()
        self.refresh(update_ui=False)

    def _dialog_width(self) -> int:
        page_w = self.ctrl.page.width or 1200
        return min(500, max(300, int(page_w) - 96))

    @staticmethod
    def _default_badge() -> ft.Container:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=2),
            border_radius=ft.BorderRadius.all(12),
            bgcolor=ft.Colors.TEAL_700,
            content=ft.Text("★ DEFAULT", size=10, color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD),
        )

    @staticmethod
    def _default_action_control(
        is_default: bool,
        label: str,
        on_set_default: Callable,
    ) -> ft.Control:
        if is_default:
            return ft.Container(
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                border_radius=ft.BorderRadius.all(20),
                bgcolor=ft.Colors.with_opacity(0.14, ft.Colors.AMBER_600),
                tooltip=f"Current Default {label}",
                content=ft.Row(
                    [
                        ft.Icon(ft.Icons.STAR_ROUNDED, size=16, color=ft.Colors.AMBER_600),
                        ft.Text("Default", size=12, weight=ft.FontWeight.W_600, color=ft.Colors.AMBER_600),
                    ],
                    spacing=4,
                    tight=True,
                ),
            )
        return ft.OutlinedButton(
            content="Set Default",
            icon=ft.Icons.STAR_BORDER_ROUNDED,
            tooltip=f"Set as Default {label}",
            on_click=on_set_default,
        )

    @staticmethod
    def _form_row(*controls: ft.Control) -> ft.Row:
        return ft.Row(list(controls), spacing=10)

    def _build_layout(self) -> None:
        printers_tab_content = ft.Container(
            padding=ft.Padding.only(top=12),
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text("3D Printer Profiles", size=16, weight=ft.FontWeight.W_600, expand=True),
                            ft.FilledButton(
                                content="Add Printer",
                                icon=ft.Icons.ADD,
                                on_click=lambda _: self.open_printer_dialog(None),
                            ),
                        ]
                    ),
                    self.printers_list,
                ],
                spacing=10,
                expand=True,
            ),
            expand=True,
        )

        filaments_tab_content = ft.Container(
            padding=ft.Padding.only(top=12),
            content=ft.Column(
                [
                    illustration_banner("illustrations/material_filament.png", "Filament Profiles", height=130),
                    ft.Row(
                        [
                            self.filament_search_tf,
                            ft.FilledButton(
                                content="Add Filament",
                                icon=ft.Icons.ADD,
                                on_click=lambda _: self.open_filament_dialog(None),
                            ),
                        ],
                        spacing=10,
                    ),
                    self.filaments_list,
                ],
                spacing=10,
                expand=True,
            ),
            expand=True,
        )

        presets_tab_content = ft.Container(
            padding=ft.Padding.only(top=12),
            content=ft.Column(
                [
                    illustration_banner("illustrations/overhead_pricing.png", "Overhead & Tax Presets", height=130),
                    ft.Row(
                        [
                            ft.Text(
                                "Overhead / Labor / Electricity / Tax Presets",
                                size=16,
                                weight=ft.FontWeight.W_600,
                                expand=True,
                            ),
                            ft.FilledButton(
                                content="Add Preset",
                                icon=ft.Icons.ADD,
                                on_click=lambda _: self.open_preset_dialog(None),
                            ),
                        ]
                    ),
                    self.presets_list,
                ],
                spacing=10,
                expand=True,
            ),
            expand=True,
        )

        # Flet 1.2.1 decoupled Tabs + TabBar + TabBarView
        self.tabs = ft.Tabs(
            selected_index=0,
            length=3,
            expand=True,
            content=ft.Column(
                [
                    ft.TabBar(
                        tabs=[
                            ft.Tab(label="Printers", icon=ft.Icons.PRECISION_MANUFACTURING_OUTLINED),
                            ft.Tab(label="Filaments", icon=ft.Icons.DONUT_LARGE_OUTLINED),
                            ft.Tab(label="Overhead & Tax Presets", icon=ft.Icons.TUNE_OUTLINED),
                        ]
                    ),
                    ft.TabBarView(
                        expand=True,
                        controls=[
                            printers_tab_content,
                            filaments_tab_content,
                            presets_tab_content,
                        ],
                    ),
                ],
                expand=True,
            ),
        )

        self.root = ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            content=self.tabs,
            expand=True,
        )

    def refresh(self, update_ui: bool = True) -> None:
        self._render_printers()
        self._render_filaments()
        self._render_presets()
        if update_ui:
            try:
                self.ctrl.page.update()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # PRINTERS CRUD
    # ------------------------------------------------------------------
    def _render_printers(self) -> None:
        printers = self.ctrl.printers.list_all()
        cards: list[ft.Control] = []
        for p in printers:
            badges: list[ft.Control] = [
                ft.Text(p.name, size=15, weight=ft.FontWeight.BOLD),
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                    border_radius=ft.BorderRadius.all(12),
                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    content=ft.Text(p.brand, size=11),
                ),
            ]
            if p.is_default:
                badges.append(self._default_badge())

            specs = (
                f"Cost: {format_inr(p.purchase_cost)}  •  Power: {p.power_consumption_watts:g}W avg / "
                f"{p.peak_power_watts:g}W peak  •  Lifespan: {p.depreciation_hours:g} hrs  •  "
                f"Maint: {format_inr(p.maintenance_cost_per_hour)}/hr  •  Failure Risk: {p.failure_rate_percent:g}%"
            )

            actions = ft.Row(
                [
                    self._default_action_control(
                        p.is_default,
                        "Printer",
                        lambda _e, pid=p.id: self._set_default_printer(pid),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.EDIT_OUTLINED,
                        tooltip="Edit Printer",
                        on_click=lambda _e, item=p: self.open_printer_dialog(item),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.COPY_ALL_OUTLINED,
                        tooltip="Duplicate Printer",
                        on_click=lambda _e, pid=p.id: self._duplicate_printer(pid),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.DELETE_OUTLINE,
                        icon_color=ft.Colors.ERROR,
                        tooltip="Delete Printer",
                        on_click=lambda _e, item=p: self._confirm_delete_printer(item),
                    ),
                ],
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )

            cards.append(
                ft.Card(
                    elevation=1,
                    content=ft.Container(
                        padding=ft.Padding.all(14),
                        content=ft.Row(
                            [
                                ft.Column(
                                    [
                                        ft.Row(badges, wrap=True, spacing=8),
                                        ft.Text(specs, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                                        ft.Text(p.notes, size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT)
                                        if p.notes
                                        else ft.Container(),
                                    ],
                                    spacing=4,
                                    expand=True,
                                ),
                                actions,
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=10,
                        ),
                    ),
                )
            )
        self.printers_list.controls = cards

    def open_printer_dialog(self, printer: PrinterProfile | None) -> None:
        is_edit = printer is not None
        name_tf = ft.TextField(
            label="Printer Name *",
            value=printer.name if printer else "",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
        )
        brand_tf = ft.TextField(
            label="Brand *",
            value=printer.brand if printer else "Bambu Lab",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
        )
        cost_tf = numeric_field(
            "Purchase Cost (₹)",
            printer.purchase_cost if printer else 64999.0,
            prefix_text="₹",
            expand=True,
        )
        watts_tf = numeric_field(
            "Avg Printing Power (W)",
            printer.power_consumption_watts if printer else 100.0,
            suffix_text="W",
            expand=True,
        )
        peak_tf = numeric_field(
            "Peak Heating Power (W)",
            printer.peak_power_watts if printer else 1000.0,
            suffix_text="W",
            expand=True,
        )
        hrs_tf = numeric_field(
            "Depreciation Lifespan (hrs)",
            printer.depreciation_hours if printer else 4000.0,
            suffix_text="hrs",
            expand=True,
        )
        maint_tf = numeric_field(
            "Maintenance Cost / hr (₹)",
            printer.maintenance_cost_per_hour if printer else 15.0,
            prefix_text="₹",
            expand=True,
        )
        fail_tf = numeric_field(
            "Failure Rate (%)",
            printer.failure_rate_percent if printer else 5.0,
            suffix_text="%",
            expand=True,
        )
        default_sw = ft.Switch(label="Set as Default Printer", value=printer.is_default if printer else False)
        notes_tf = ft.TextField(
            label="Notes",
            value=printer.notes if printer else "",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
        )
        error_text = ft.Text("", color=ft.Colors.ERROR, size=12, visible=False)

        def close_dialog(_e=None) -> None:
            self.ctrl.page.pop_dialog()
            self.ctrl.page.update()

        def save(_e=None) -> None:
            if not (name_tf.value or "").strip() or not (brand_tf.value or "").strip():
                error_text.value = "Printer Name and Brand are required."
                error_text.visible = True
                self.ctrl.page.update()
                return
            hrs = safe_float(hrs_tf.value, 0.0)
            if hrs <= 0:
                error_text.value = "Depreciation lifespan must be > 0 hours."
                error_text.visible = True
                self.ctrl.page.update()
                return
            entity = PrinterProfile(
                id=printer.id if printer else None,
                name=name_tf.value.strip(),
                brand=brand_tf.value.strip(),
                purchase_cost=max(0.0, safe_float(cost_tf.value, 0.0)),
                power_consumption_watts=max(0.0, safe_float(watts_tf.value, 100.0)),
                peak_power_watts=max(0.0, safe_float(peak_tf.value, 1000.0)),
                depreciation_hours=hrs,
                maintenance_cost_per_hour=max(0.0, safe_float(maint_tf.value, 0.0)),
                failure_rate_percent=max(0.0, safe_float(fail_tf.value, 0.0)),
                is_default=bool(default_sw.value),
                notes=(notes_tf.value or "").strip(),
            )
            if is_edit:
                self.ctrl.printers.update(entity)
                msg = f"Updated printer '{entity.name}'."
            else:
                self.ctrl.printers.create(entity)
                msg = f"Added printer '{entity.name}'."
            self.ctrl.page.pop_dialog()
            self.ctrl.broadcast_data_changed()
            if entity.is_default:
                self.ctrl.on_default_changed("printer")
            self.ctrl.notify(msg)

        dialog = ft.AlertDialog(
            modal=True,
            scrollable=True,
            title=ft.Text("Edit Printer Profile" if is_edit else "Add Printer Profile", weight=ft.FontWeight.BOLD),
            content=ft.Container(
                width=self._dialog_width(),
                content=ft.Column(
                    [
                        self._form_row(name_tf),
                        self._form_row(brand_tf),
                        self._form_row(cost_tf, hrs_tf),
                        self._form_row(watts_tf, peak_tf),
                        self._form_row(maint_tf, fail_tf),
                        self._form_row(notes_tf),
                        default_sw,
                        error_text,
                    ],
                    tight=True,
                    spacing=12,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
            ),
            actions=[
                ft.TextButton(content="Cancel", on_click=close_dialog),
                ft.FilledButton(content="Save Printer", on_click=save),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.ctrl.page.show_dialog(dialog)
        self.ctrl.page.update()

    def _set_default_printer(self, printer_id: int | None) -> None:
        if printer_id is None:
            return
        self.ctrl.printers.set_default(printer_id)
        self.ctrl.broadcast_data_changed()
        self.ctrl.on_default_changed("printer")
        self.ctrl.notify("Updated default printer.")

    def _duplicate_printer(self, printer_id: int | None) -> None:
        if printer_id is None:
            return
        dup = self.ctrl.printers.duplicate(printer_id)
        self.ctrl.broadcast_data_changed()
        self.ctrl.notify(f"Duplicated printer as '{dup.name}'.")

    def _confirm_delete_printer(self, printer: PrinterProfile) -> None:
        if len(self.ctrl.printers.list_all()) <= 1:
            self.ctrl.notify("Cannot delete the last remaining printer profile.", error=True)
            return
        show_confirm_dialog(
            self.ctrl.page,
            "Delete Printer Profile",
            f"Delete '{printer.name}' ({printer.brand})? Existing saved quotes will remain intact.",
            on_confirm=lambda: self._delete_printer(printer.id),
        )

    def _delete_printer(self, printer_id: int | None) -> None:
        if printer_id is None:
            return
        self.ctrl.printers.delete(printer_id)
        self.ctrl.broadcast_data_changed()
        self.ctrl.notify("Printer profile deleted.")

    # ------------------------------------------------------------------
    # FILAMENTS CRUD
    # ------------------------------------------------------------------
    def _render_filaments(self) -> None:
        query = self.filament_search_tf.value or ""
        filaments = self.ctrl.filaments.list_all(search=query)
        cards: list[ft.Control] = []
        for f in filaments:
            specs = (
                f"{format_inr(f.spool_price)} / {f.spool_weight_grams:g}g  "
                f"(₹{f.price_per_gram:.2f}/g)  •  Density: {f.density_g_cm3:.2f} g/cm³  •  "
                f"Nozzle: {f.nozzle_temp}°C  •  Bed: {f.bed_temp}°C"
            )
            title_badges: list[ft.Control] = [
                ft.Text(f"{f.brand} — {f.name}", size=15, weight=ft.FontWeight.BOLD),
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                    border_radius=ft.BorderRadius.all(12),
                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    content=ft.Text(f.material_type, size=11, weight=ft.FontWeight.W_600),
                ),
            ]
            if f.is_default:
                title_badges.append(self._default_badge())

            cards.append(
                ft.Card(
                    elevation=1,
                    content=ft.Container(
                        padding=ft.Padding.all(14),
                        content=ft.Row(
                            [
                                ft.Container(
                                    width=28,
                                    height=28,
                                    border_radius=ft.BorderRadius.all(14),
                                    bgcolor=f.color_hex or "#1E88E5",
                                    border=ft.Border.all(1.5, ft.Colors.OUTLINE_VARIANT),
                                ),
                                ft.Column(
                                    [
                                        ft.Row(title_badges, wrap=True, spacing=8),
                                        ft.Text(specs, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                                        ft.Text(f.notes, size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT)
                                        if f.notes
                                        else ft.Container(),
                                    ],
                                    spacing=3,
                                    expand=True,
                                ),
                                ft.Row(
                                    [
                                        self._default_action_control(
                                            f.is_default,
                                            "Filament",
                                            lambda _e, fid=f.id: self._set_default_filament(fid),
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.EDIT_OUTLINED,
                                            tooltip="Edit Filament",
                                            on_click=lambda _e, item=f: self.open_filament_dialog(item),
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.COPY_ALL_OUTLINED,
                                            tooltip="Duplicate Filament",
                                            on_click=lambda _e, fid=f.id: self._duplicate_filament(fid),
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.DELETE_OUTLINE,
                                            icon_color=ft.Colors.ERROR,
                                            tooltip="Delete Filament",
                                            on_click=lambda _e, item=f: self._confirm_delete_filament(item),
                                        ),
                                    ],
                                    spacing=4,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                            ],
                            spacing=12,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    ),
                )
            )
        if not cards:
            cards.append(ft.Text("No matching filaments found.", color=ft.Colors.ON_SURFACE_VARIANT))
        self.filaments_list.controls = cards

    def open_filament_dialog(self, filament: FilamentProfile | None) -> None:
        is_edit = filament is not None
        brand_tf = ft.TextField(
            label="Brand *",
            value=filament.brand if filament else "",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
        )
        mat_tf = ft.TextField(
            label="Material Type * (PLA, PETG...)",
            value=filament.material_type if filament else "PLA",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
        )
        name_tf = ft.TextField(
            label="Variant / Name *",
            value=filament.name if filament else "",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
        )
        wt_tf = numeric_field(
            "Spool Weight (g)",
            filament.spool_weight_grams if filament else 1000.0,
            suffix_text="g",
            expand=True,
        )
        price_tf = numeric_field(
            "Spool Price (₹)",
            filament.spool_price if filament else 1500.0,
            prefix_text="₹",
            expand=True,
        )
        dens_tf = numeric_field(
            "Density (g/cm³)",
            filament.density_g_cm3 if filament else 1.24,
            expand=True,
        )
        nozzle_tf = numeric_field(
            "Nozzle Temp (°C)",
            filament.nozzle_temp if filament else 215,
            suffix_text="°C",
            expand=True,
        )
        bed_tf = numeric_field(
            "Bed Temp (°C)",
            filament.bed_temp if filament else 60,
            suffix_text="°C",
            expand=True,
        )
        color_tf = ft.TextField(
            label="Color Hex",
            value=filament.color_hex if filament else "#1E88E5",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
        )
        notes_tf = ft.TextField(
            label="Notes",
            value=filament.notes if filament else "",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
        )
        default_sw = ft.Switch(
            label="Set as Default Filament",
            value=filament.is_default if filament else False,
        )
        error_text = ft.Text("", color=ft.Colors.ERROR, size=12, visible=False)

        def pick_swatch(hex_code: str) -> None:
            color_tf.value = hex_code
            self.ctrl.page.update()

        swatch_row = ft.Row(
            [
                ft.Container(
                    width=22,
                    height=22,
                    border_radius=ft.BorderRadius.all(11),
                    bgcolor=code,
                    tooltip=label,
                    border=ft.Border.all(1, ft.Colors.OUTLINE),
                    on_click=lambda _e, c=code: pick_swatch(c),
                )
                for code, label in COLOR_SWATCH_PRESETS
            ],
            wrap=True,
            spacing=6,
        )

        def close_dialog(_e=None) -> None:
            self.ctrl.page.pop_dialog()
            self.ctrl.page.update()

        def save(_e=None) -> None:
            if not (brand_tf.value or "").strip() or not (name_tf.value or "").strip():
                error_text.value = "Brand and Filament Name are required."
                error_text.visible = True
                self.ctrl.page.update()
                return
            wt = safe_float(wt_tf.value, 0.0)
            if wt <= 0:
                error_text.value = "Spool weight must be > 0 grams."
                error_text.visible = True
                self.ctrl.page.update()
                return
            entity = FilamentProfile(
                id=filament.id if filament else None,
                brand=brand_tf.value.strip(),
                material_type=(mat_tf.value or "PLA").strip(),
                name=name_tf.value.strip(),
                spool_weight_grams=wt,
                spool_price=max(0.0, safe_float(price_tf.value, 0.0)),
                density_g_cm3=max(0.1, safe_float(dens_tf.value, 1.24)),
                bed_temp=max(0, safe_int(bed_tf.value, 60)),
                nozzle_temp=max(0, safe_int(nozzle_tf.value, 215)),
                color_hex=(color_tf.value or "#1E88E5").strip(),
                is_default=bool(default_sw.value),
                notes=(notes_tf.value or "").strip(),
            )
            if is_edit:
                self.ctrl.filaments.update(entity)
                msg = f"Updated filament '{entity.brand} {entity.name}'."
            else:
                self.ctrl.filaments.create(entity)
                msg = f"Added filament '{entity.brand} {entity.name}'."
            self.ctrl.page.pop_dialog()
            self.ctrl.broadcast_data_changed()
            if entity.is_default:
                self.ctrl.on_default_changed("filament")
            self.ctrl.notify(msg)

        dialog = ft.AlertDialog(
            modal=True,
            scrollable=True,
            title=ft.Text("Edit Filament Profile" if is_edit else "Add Filament Profile", weight=ft.FontWeight.BOLD),
            content=ft.Container(
                width=self._dialog_width(),
                content=ft.Column(
                    [
                        self._form_row(brand_tf, mat_tf),
                        self._form_row(name_tf),
                        self._form_row(wt_tf, price_tf),
                        self._form_row(dens_tf, nozzle_tf, bed_tf),
                        self._form_row(color_tf),
                        swatch_row,
                        self._form_row(notes_tf),
                        default_sw,
                        error_text,
                    ],
                    tight=True,
                    spacing=12,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
            ),
            actions=[
                ft.TextButton(content="Cancel", on_click=close_dialog),
                ft.FilledButton(content="Save Filament", on_click=save),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.ctrl.page.show_dialog(dialog)
        self.ctrl.page.update()

    def _set_default_filament(self, filament_id: int | None) -> None:
        if filament_id is None:
            return
        self.ctrl.filaments.set_default(filament_id)
        self.ctrl.broadcast_data_changed()
        self.ctrl.on_default_changed("filament")
        self.ctrl.notify("Updated default filament.")

    def _duplicate_filament(self, filament_id: int | None) -> None:
        if filament_id is None:
            return
        dup = self.ctrl.filaments.duplicate(filament_id)
        self.ctrl.broadcast_data_changed()
        self.ctrl.notify(f"Duplicated filament as '{dup.name}'.")

    def _confirm_delete_filament(self, filament: FilamentProfile) -> None:
        if len(self.ctrl.filaments.list_all()) <= 1:
            self.ctrl.notify("Cannot delete the last remaining filament profile.", error=True)
            return
        show_confirm_dialog(
            self.ctrl.page,
            "Delete Filament Profile",
            f"Delete '{filament.brand} — {filament.name}'?",
            on_confirm=lambda: self._delete_filament(filament.id),
        )

    def _delete_filament(self, filament_id: int | None) -> None:
        if filament_id is None:
            return
        self.ctrl.filaments.delete(filament_id)
        self.ctrl.broadcast_data_changed()
        self.ctrl.notify("Filament profile deleted.")

    # ------------------------------------------------------------------
    # OVERHEAD / LABOR / ELECTRICITY / TAX PRESETS CRUD
    # ------------------------------------------------------------------
    def _render_presets(self) -> None:
        presets = self.ctrl.presets.list_all()
        cards: list[ft.Control] = []
        for pr in presets:
            tax_txt = "CGST+SGST" if pr.default_gst_type == GstType.CGST_SGST.value else "IGST"
            specs = (
                f"Electricity: ₹{pr.electricity_rate_per_kwh:g}/kWh  •  "
                f"Software: ₹{pr.software_overhead_per_hour:g}/hr  •  "
                f"Labor: ₹{pr.labor_rate_per_hour:g}/hr  •  Post-Proc: ₹{pr.post_processing_rate_per_hour:g}/hr  •  "
                f"GST: {pr.default_gst_rate:g}% ({tax_txt})  •  Margin: {pr.default_margin_percent:g}%"
            )
            title_row: list[ft.Control] = [ft.Text(pr.name, size=15, weight=ft.FontWeight.BOLD)]
            if pr.is_default:
                title_row.append(self._default_badge())

            cards.append(
                ft.Card(
                    elevation=1,
                    content=ft.Container(
                        padding=ft.Padding.all(14),
                        content=ft.Row(
                            [
                                ft.Column(
                                    [
                                        ft.Row(title_row, wrap=True, spacing=8),
                                        ft.Text(specs, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                                        ft.Text(pr.notes, size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT)
                                        if pr.notes
                                        else ft.Container(),
                                    ],
                                    spacing=4,
                                    expand=True,
                                ),
                                ft.Row(
                                    [
                                        self._default_action_control(
                                            pr.is_default,
                                            "Preset",
                                            lambda _e, pid=pr.id: self._set_default_preset(pid),
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.EDIT_OUTLINED,
                                            tooltip="Edit Preset",
                                            on_click=lambda _e, item=pr: self.open_preset_dialog(item),
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.COPY_ALL_OUTLINED,
                                            tooltip="Duplicate Preset",
                                            on_click=lambda _e, pid=pr.id: self._duplicate_preset(pid),
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.DELETE_OUTLINE,
                                            icon_color=ft.Colors.ERROR,
                                            tooltip="Delete Preset",
                                            on_click=lambda _e, item=pr: self._confirm_delete_preset(item),
                                        ),
                                    ],
                                    spacing=4,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=10,
                        ),
                    ),
                )
            )
        self.presets_list.controls = cards

    def open_preset_dialog(self, preset: OverheadPreset | None) -> None:
        is_edit = preset is not None
        name_tf = ft.TextField(
            label="Preset Name *",
            value=preset.name if preset else "",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
        )
        elec_tf = numeric_field(
            "Electricity Rate (₹/kWh)",
            preset.electricity_rate_per_kwh if preset else 8.5,
            prefix_text="₹",
            expand=True,
        )
        soft_tf = numeric_field(
            "Software Overhead (₹/hr)",
            preset.software_overhead_per_hour if preset else 15.0,
            prefix_text="₹",
            expand=True,
        )
        labor_tf = numeric_field(
            "Labor / Setup Rate (₹/hr)",
            preset.labor_rate_per_hour if preset else 250.0,
            prefix_text="₹",
            expand=True,
        )
        post_tf = numeric_field(
            "Post-Processing Rate (₹/hr)",
            preset.post_processing_rate_per_hour if preset else 200.0,
            prefix_text="₹",
            expand=True,
        )
        gst_tf = numeric_field(
            "Default GST Rate (%)",
            preset.default_gst_rate if preset else 18.0,
            suffix_text="%",
            expand=True,
        )
        gst_type_dd = ft.Dropdown(
            label="Default GST Type",
            value=preset.default_gst_type if preset else GstType.CGST_SGST.value,
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
            options=[
                ft.DropdownOption(key=GstType.CGST_SGST.value, text="CGST + SGST (Intra-State)"),
                ft.DropdownOption(key=GstType.IGST.value, text="IGST (Inter-State)"),
            ],
        )
        margin_tf = numeric_field(
            "Default Margin (%)",
            preset.default_margin_percent if preset else 40.0,
            suffix_text="%",
            expand=True,
        )
        notes_tf = ft.TextField(
            label="Notes",
            value=preset.notes if preset else "",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            expand=True,
        )
        default_sw = ft.Switch(label="Set as Default Preset", value=preset.is_default if preset else False)
        error_text = ft.Text("", color=ft.Colors.ERROR, size=12, visible=False)

        def close_dialog(_e=None) -> None:
            self.ctrl.page.pop_dialog()
            self.ctrl.page.update()

        def save(_e=None) -> None:
            if not (name_tf.value or "").strip():
                error_text.value = "Preset name is required."
                error_text.visible = True
                self.ctrl.page.update()
                return
            entity = OverheadPreset(
                id=preset.id if preset else None,
                name=name_tf.value.strip(),
                electricity_rate_per_kwh=max(0.0, safe_float(elec_tf.value, 8.5)),
                labor_rate_per_hour=max(0.0, safe_float(labor_tf.value, 250.0)),
                post_processing_rate_per_hour=max(0.0, safe_float(post_tf.value, 200.0)),
                software_overhead_per_hour=max(0.0, safe_float(soft_tf.value, 15.0)),
                default_gst_rate=max(0.0, safe_float(gst_tf.value, 18.0)),
                default_gst_type=gst_type_dd.value or GstType.CGST_SGST.value,
                default_margin_percent=max(0.0, min(95.0, safe_float(margin_tf.value, 40.0))),
                is_default=bool(default_sw.value),
                notes=(notes_tf.value or "").strip(),
            )
            if is_edit:
                self.ctrl.presets.update(entity)
                msg = f"Updated preset '{entity.name}'."
            else:
                self.ctrl.presets.create(entity)
                msg = f"Added preset '{entity.name}'."
            self.ctrl.page.pop_dialog()
            self.ctrl.broadcast_data_changed()
            if entity.is_default:
                self.ctrl.on_default_changed("preset")
            self.ctrl.notify(msg)

        dialog = ft.AlertDialog(
            modal=True,
            scrollable=True,
            title=ft.Text("Edit Overhead Preset" if is_edit else "Add Overhead Preset", weight=ft.FontWeight.BOLD),
            content=ft.Container(
                width=self._dialog_width(),
                content=ft.Column(
                    [
                        self._form_row(name_tf),
                        self._form_row(elec_tf, soft_tf),
                        self._form_row(labor_tf, post_tf),
                        self._form_row(gst_tf, margin_tf),
                        self._form_row(gst_type_dd),
                        self._form_row(notes_tf),
                        default_sw,
                        error_text,
                    ],
                    tight=True,
                    spacing=12,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
            ),
            actions=[
                ft.TextButton(content="Cancel", on_click=close_dialog),
                ft.FilledButton(content="Save Preset", on_click=save),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.ctrl.page.show_dialog(dialog)
        self.ctrl.page.update()

    def _set_default_preset(self, preset_id: int | None) -> None:
        if preset_id is None:
            return
        self.ctrl.presets.set_default(preset_id)
        self.ctrl.broadcast_data_changed()
        self.ctrl.on_default_changed("preset")
        self.ctrl.notify("Updated default overhead preset.")

    def _duplicate_preset(self, preset_id: int | None) -> None:
        if preset_id is None:
            return
        dup = self.ctrl.presets.duplicate(preset_id)
        self.ctrl.broadcast_data_changed()
        self.ctrl.notify(f"Duplicated preset as '{dup.name}'.")

    def _confirm_delete_preset(self, preset: OverheadPreset) -> None:
        show_confirm_dialog(
            self.ctrl.page,
            "Delete Overhead Preset",
            f"Delete preset '{preset.name}'?",
            on_confirm=lambda: self._delete_preset(preset.id),
        )

    def _delete_preset(self, preset_id: int | None) -> None:
        if preset_id is None:
            return
        self.ctrl.presets.delete(preset_id)
        self.ctrl.broadcast_data_changed()
        self.ctrl.notify("Preset deleted.")
