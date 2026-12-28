"""Settings view: Business Profile, Default Rates/GST, Logo Picker, and SQLite Backup/Restore."""

from __future__ import annotations

from pathlib import Path

import flet as ft

from models.entities import GstMode, GstType, PricingStrategy
from ui.components import numeric_field, safe_float, section_card
from ui.state import AppController


class SettingsView:
    """Manages business profile metadata, default rates, and atomic SQLite backup/restore."""

    def __init__(self, controller: AppController) -> None:
        self.ctrl = controller
        self._build_controls()
        self.refresh(update_ui=False)

    def _build_controls(self) -> None:
        # Business profile controls
        self.company_name_tf = ft.TextField(label="Company / Studio Name", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "md": 6})
        self.company_gstin_tf = ft.TextField(label="Company GSTIN", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "md": 6})
        self.company_email_tf = ft.TextField(label="Business Email", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 6})
        self.company_phone_tf = ft.TextField(label="Business Phone", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 6})
        self.company_address_tf = ft.TextField(label="Business Address", multiline=True, min_lines=2, max_lines=3, dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12})
        self.quote_prefix_tf = ft.TextField(label="Quote Number Prefix", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 6, "sm": 4})
        self.validity_days_tf = numeric_field("Quote Validity (Days)", 15, col={"xs": 6, "sm": 4})
        self.currency_symbol_tf = ft.TextField(label="Currency Symbol", value="₹", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 4})
        self.terms_tf = ft.TextField(label="Default Terms & Conditions (Printed on PDF Footer)", multiline=True, min_lines=3, max_lines=6, dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12})

        self.logo_path_value: str = ""
        self.logo_preview = ft.Container(
            width=72,
            height=72,
            border_radius=ft.BorderRadius.all(10),
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            alignment=ft.Alignment.CENTER,
            content=ft.Icon(ft.Icons.IMAGE_OUTLINED, color=ft.Colors.ON_SURFACE_VARIANT),
        )
        self.logo_status_text = ft.Text("No logo selected", size=12, color=ft.Colors.ON_SURFACE_VARIANT)

        # Default rates & tax controls
        self.elec_rate_tf = numeric_field("Default Electricity Rate", 8.5, prefix_text="₹", suffix_text="/kWh", col={"xs": 12, "sm": 4})
        self.software_hr_tf = numeric_field("Default Software Overhead", 15.0, prefix_text="₹", suffix_text="/hr", col={"xs": 12, "sm": 4})
        self.software_flat_tf = numeric_field("Default Software Flat Fee", 0.0, prefix_text="₹", col={"xs": 12, "sm": 4})
        self.labor_rate_tf = numeric_field("Default Labor / Setup Rate", 250.0, prefix_text="₹", suffix_text="/hr", col={"xs": 12, "sm": 6})
        self.post_rate_tf = numeric_field("Default Post-Processing Rate", 200.0, prefix_text="₹", suffix_text="/hr", col={"xs": 12, "sm": 6})
        self.packaging_tf = numeric_field("Default Packaging Cost", 30.0, prefix_text="₹", col={"xs": 6, "sm": 3})
        self.shipping_tf = numeric_field("Default Shipping Cost", 80.0, prefix_text="₹", col={"xs": 6, "sm": 3})
        self.margin_tf = numeric_field("Default Profit %", 40.0, suffix_text="%", col={"xs": 6, "sm": 3})
        self.gst_rate_tf = numeric_field("Default GST Rate", 18.0, suffix_text="%", col={"xs": 6, "sm": 3})

        self.strategy_dd = ft.Dropdown(
            label="Default Pricing Strategy",
            value=PricingStrategy.MARGIN.value,
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            options=[
                ft.DropdownOption(key=PricingStrategy.MARGIN.value, text="Margin %"),
                ft.DropdownOption(key=PricingStrategy.MARKUP.value, text="Markup %"),
                ft.DropdownOption(key=PricingStrategy.MULTIPLIER.value, text="Multiplier (×)"),
            ],
            col={"xs": 12, "sm": 4},
        )
        self.gst_mode_dd = ft.Dropdown(
            label="Default GST Mode",
            value=GstMode.EXCLUSIVE.value,
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            options=[
                ft.DropdownOption(key=GstMode.EXCLUSIVE.value, text="GST Exclusive"),
                ft.DropdownOption(key=GstMode.INCLUSIVE.value, text="GST Inclusive"),
            ],
            col={"xs": 12, "sm": 4},
        )
        self.gst_type_dd = ft.Dropdown(
            label="Default GST Type",
            value=GstType.CGST_SGST.value,
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            options=[
                ft.DropdownOption(key=GstType.CGST_SGST.value, text="CGST + SGST (Intra-State)"),
                ft.DropdownOption(key=GstType.IGST.value, text="IGST (Inter-State)"),
            ],
            col={"xs": 12, "sm": 4},
        )

        self.db_path_text = ft.Text(
            str(self.ctrl.db.db_path),
            size=12,
            selectable=True,
            color=ft.Colors.ON_SURFACE_VARIANT,
        )

        business_card = section_card(
            "Business Profile (PDF Quote Header)",
            ft.Icons.BUSINESS_OUTLINED,
            ft.Column(
                [
                    ft.Row(
                        [
                            self.logo_preview,
                            ft.Column(
                                [
                                    ft.Text("Company Logo", size=13, weight=ft.FontWeight.W_600),
                                    self.logo_status_text,
                                    ft.Row(
                                        [
                                            ft.OutlinedButton(
                                                content="Upload Logo",
                                                icon=ft.Icons.UPLOAD_FILE_ROUNDED,
                                                on_click=self._on_pick_logo,
                                            ),
                                            ft.TextButton(
                                                content="Remove",
                                                on_click=self._on_clear_logo,
                                            ),
                                        ],
                                        spacing=8,
                                    ),
                                ],
                                spacing=4,
                                expand=True,
                            ),
                        ],
                        spacing=14,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.ResponsiveRow(
                        [
                            self.company_name_tf,
                            self.company_gstin_tf,
                            self.company_email_tf,
                            self.company_phone_tf,
                            self.company_address_tf,
                            self.quote_prefix_tf,
                            self.validity_days_tf,
                            self.currency_symbol_tf,
                            self.terms_tf,
                        ],
                        spacing=10,
                        run_spacing=10,
                    ),
                ],
                spacing=12,
            ),
        )

        rates_card = section_card(
            "Default Workshop Rates & GST Configuration",
            ft.Icons.SETTINGS_APPLICATIONS_OUTLINED,
            ft.Column(
                [
                    ft.ResponsiveRow(
                        [
                            self.elec_rate_tf,
                            self.software_hr_tf,
                            self.software_flat_tf,
                            self.labor_rate_tf,
                            self.post_rate_tf,
                            self.packaging_tf,
                            self.shipping_tf,
                            self.margin_tf,
                            self.gst_rate_tf,
                            self.strategy_dd,
                            self.gst_mode_dd,
                            self.gst_type_dd,
                        ],
                        spacing=10,
                        run_spacing=10,
                    ),
                    ft.Row(
                        [
                            ft.FilledButton(
                                content="Save All Settings",
                                icon=ft.Icons.SAVE_ROUNDED,
                                on_click=self._on_save_settings,
                            )
                        ],
                        alignment=ft.MainAxisAlignment.END,
                    ),
                ],
                spacing=12,
            ),
        )

        db_card = section_card(
            "Local SQLite Database Backup & Restore",
            ft.Icons.STORAGE_OUTLINED,
            ft.Column(
                [
                    ft.Text("Active Persistent Database Path:", size=12, weight=ft.FontWeight.W_600),
                    self.db_path_text,
                    ft.Row(
                        [
                            ft.FilledButton(
                                content="Backup Database (.db)",
                                icon=ft.Icons.BACKUP_ROUNDED,
                                on_click=self._on_backup_db,
                            ),
                            ft.OutlinedButton(
                                content="Restore from Backup",
                                icon=ft.Icons.RESTORE_ROUNDED,
                                on_click=self._on_restore_db,
                            ),
                        ],
                        wrap=True,
                        spacing=10,
                    ),
                ],
                spacing=8,
            ),
        )

        self.root = ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            content=ft.Column(
                [business_card, rates_card, db_card],
                spacing=14,
                scroll=ft.ScrollMode.AUTO,
                expand=True,
            ),
            expand=True,
        )

    def refresh(self, update_ui: bool = True) -> None:
        s = self.ctrl.settings.get_all()
        self.company_name_tf.value = s.get("company_name", "")
        self.company_gstin_tf.value = s.get("company_gstin", "")
        self.company_email_tf.value = s.get("company_email", "")
        self.company_phone_tf.value = s.get("company_phone", "")
        self.company_address_tf.value = s.get("company_address", "")
        self.quote_prefix_tf.value = s.get("quote_prefix", "QT")
        self.validity_days_tf.value = s.get("quote_validity_days", "15")
        self.currency_symbol_tf.value = s.get("currency_symbol", "₹")
        self.terms_tf.value = s.get("terms_and_conditions", "")

        self.logo_path_value = s.get("company_logo_path", "")
        self._refresh_logo_preview()

        self.elec_rate_tf.value = s.get("electricity_rate_per_kwh", "8.50")
        self.software_hr_tf.value = s.get("software_overhead_per_hour", "15.00")
        self.software_flat_tf.value = s.get("software_overhead_flat", "0.00")
        self.labor_rate_tf.value = s.get("labor_rate_per_hour", "250.00")
        self.post_rate_tf.value = s.get("post_processing_rate_per_hour", "200.00")
        self.packaging_tf.value = s.get("default_packaging_cost", "30.00")
        self.shipping_tf.value = s.get("default_shipping_cost", "80.00")
        self.margin_tf.value = s.get("default_margin_percent", "40.0")
        self.gst_rate_tf.value = s.get("default_gst_rate", "18.0")
        self.strategy_dd.value = s.get("default_pricing_strategy", PricingStrategy.MARGIN.value)
        self.gst_mode_dd.value = s.get("default_gst_mode", GstMode.EXCLUSIVE.value)
        self.gst_type_dd.value = s.get("default_gst_type", GstType.CGST_SGST.value)

        if update_ui:
            try:
                self.ctrl.page.update()
            except Exception:
                pass

    def _refresh_logo_preview(self) -> None:
        if self.logo_path_value and Path(self.logo_path_value).is_file():
            self.logo_preview.content = ft.Image(
                src=self.logo_path_value,
                width=66,
                height=66,
                fit=ft.BoxFit.CONTAIN,
            )
            self.logo_status_text.value = Path(self.logo_path_value).name
        else:
            self.logo_preview.content = ft.Icon(ft.Icons.IMAGE_OUTLINED, color=ft.Colors.ON_SURFACE_VARIANT)
            self.logo_status_text.value = "No logo selected (optional)"

    async def _on_pick_logo(self, _e=None) -> None:
        picked = await self.ctrl.pick_company_logo()
        if picked:
            self.logo_path_value = picked
            self.ctrl.settings.set("company_logo_path", picked)
            self._refresh_logo_preview()
            self.ctrl.notify("Company logo updated.")
            try:
                self.ctrl.page.update()
            except Exception:
                pass

    def _on_clear_logo(self, _e=None) -> None:
        self.logo_path_value = ""
        self.ctrl.settings.set("company_logo_path", "")
        self._refresh_logo_preview()
        self.ctrl.notify("Company logo removed.")
        try:
            self.ctrl.page.update()
        except Exception:
            pass

    def _on_save_settings(self, _e=None) -> None:
        updates = {
            "company_name": (self.company_name_tf.value or "Precision 3D Labs").strip(),
            "company_gstin": (self.company_gstin_tf.value or "").strip(),
            "company_email": (self.company_email_tf.value or "").strip(),
            "company_phone": (self.company_phone_tf.value or "").strip(),
            "company_address": (self.company_address_tf.value or "").strip(),
            "company_logo_path": self.logo_path_value,
            "quote_prefix": (self.quote_prefix_tf.value or "QT").strip().upper(),
            "quote_validity_days": str(max(1, int(safe_float(self.validity_days_tf.value, 15.0)))),
            "currency_symbol": (self.currency_symbol_tf.value or "₹").strip() or "₹",
            "terms_and_conditions": (self.terms_tf.value or "").strip(),
            "electricity_rate_per_kwh": f"{max(0.0, safe_float(self.elec_rate_tf.value, 8.5)):.2f}",
            "software_overhead_per_hour": f"{max(0.0, safe_float(self.software_hr_tf.value, 15.0)):.2f}",
            "software_overhead_flat": f"{max(0.0, safe_float(self.software_flat_tf.value, 0.0)):.2f}",
            "labor_rate_per_hour": f"{max(0.0, safe_float(self.labor_rate_tf.value, 250.0)):.2f}",
            "post_processing_rate_per_hour": f"{max(0.0, safe_float(self.post_rate_tf.value, 200.0)):.2f}",
            "default_packaging_cost": f"{max(0.0, safe_float(self.packaging_tf.value, 30.0)):.2f}",
            "default_shipping_cost": f"{max(0.0, safe_float(self.shipping_tf.value, 80.0)):.2f}",
            "default_margin_percent": f"{max(0.0, safe_float(self.margin_tf.value, 40.0)):.1f}",
            "default_gst_rate": f"{max(0.0, safe_float(self.gst_rate_tf.value, 18.0)):.1f}",
            "default_pricing_strategy": self.strategy_dd.value or PricingStrategy.MARGIN.value,
            "default_gst_mode": self.gst_mode_dd.value or GstMode.EXCLUSIVE.value,
            "default_gst_type": self.gst_type_dd.value or GstType.CGST_SGST.value,
        }
        self.ctrl.settings.set_many(updates)
        self.ctrl.broadcast_data_changed()
        self.ctrl.notify("Settings saved successfully.")

    async def _on_backup_db(self, _e=None) -> None:
        await self.ctrl.backup_database_interactive()

    async def _on_restore_db(self, _e=None) -> None:
        await self.ctrl.restore_database_interactive()
