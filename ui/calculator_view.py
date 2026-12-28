"""Responsive Calculator & Live Cost Breakdown Dashboard view (Flet 1.2.1)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import flet as ft
import flet_charts as fch

from models.entities import (
    CalculationInput,
    CostBreakdown,
    FilamentProfile,
    GstMode,
    GstType,
    MiscCostItem,
    OverheadPreset,
    PricingStrategy,
    PrinterProfile,
    QuoteRecord,
    QuoteStatus,
)
from services.pricing_service import (
    calculate_cost_breakdown,
    format_inr,
    margin_to_markup,
    markup_to_margin,
)
from ui.components import breakdown_row, numeric_field, safe_float, safe_int, section_card
from ui.state import AppController

CHART_COLORS = {
    "Material": ft.Colors.TEAL_500,
    "Energy": ft.Colors.AMBER_600,
    "Labor": ft.Colors.BLUE_500,
    "Overhead": ft.Colors.DEEP_PURPLE_400,
    "Profit": ft.Colors.GREEN_600,
}


class CalculatorView:
    """Two-column desktop / single-column mobile 3D print pricing calculator."""

    def __init__(self, controller: AppController) -> None:
        self.ctrl = controller
        self.active_quote_id: int | None = None
        self.misc_items: list[MiscCostItem] = []
        self.chart_mode: str = "pie"  # "pie" or "bar"
        self.last_input: CalculationInput | None = None
        self.last_breakdown: CostBreakdown | None = None

        self._printers_map: dict[int, PrinterProfile] = {}
        self._filaments_map: dict[int, FilamentProfile] = {}
        self._presets_map: dict[int, OverheadPreset] = {}
        self._suppress_recalc = False

        self._build_controls()
        self.refresh_profiles_and_defaults(apply_defaults=True)

    # ------------------------------------------------------------------
    # CONTROL CONSTRUCTION
    # ------------------------------------------------------------------
    def _build_controls(self) -> None:
        # 1. Quote Header & Customer Controls
        self.part_name_tf = ft.TextField(
            label="Part / Project Name",
            value="Custom 3D Printed Part",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            on_change=self._on_input_change,
            col={"xs": 12, "md": 6},
        )
        self.quote_number_tf = ft.TextField(
            label="Quote Number",
            value="",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            col={"xs": 12, "sm": 6, "md": 3},
        )
        self.status_dd = ft.Dropdown(
            label="Status",
            value=QuoteStatus.DRAFT.value,
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            options=[
                ft.DropdownOption(key=s.value, text=s.value) for s in QuoteStatus
            ],
            col={"xs": 12, "sm": 6, "md": 3},
        )
        self.preset_dd = ft.Dropdown(
            label="Apply Overhead / Tax Preset",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            options=[],
            on_select=self._on_preset_selected,
            col={"xs": 12},
        )

        # Collapsible customer details
        self.customer_name_tf = ft.TextField(
            label="Customer Name", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 6}
        )
        self.customer_company_tf = ft.TextField(
            label="Company / Organization", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 6}
        )
        self.customer_phone_tf = ft.TextField(
            label="Phone", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 4}
        )
        self.customer_email_tf = ft.TextField(
            label="Email", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 4}
        )
        self.customer_gstin_tf = ft.TextField(
            label="Customer GSTIN (Optional)", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 4}
        )
        self.customer_address_tf = ft.TextField(
            label="Billing / Shipping Address", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 8}
        )
        self.quote_notes_tf = ft.TextField(
            label="Quote Notes", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 4}
        )

        # 2. Machine & Material Controls
        self.printer_dd = ft.Dropdown(
            label="Printer Profile",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            options=[],
            on_select=self._on_printer_selected,
            col={"xs": 12, "md": 6},
        )
        self.filament_dd = ft.Dropdown(
            label="Filament Profile",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            options=[],
            on_select=self._on_filament_selected,
            col={"xs": 12, "md": 6},
        )
        self.filament_swatch = ft.Container(
            width=16,
            height=16,
            border_radius=ft.BorderRadius.all(8),
            bgcolor="#00AE42",
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
        )
        self.filament_meta_text = ft.Text(
            "Select a printer & filament profile to auto-fill specs.",
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
        )

        self.part_weight_tf = numeric_field(
            "Part Weight", 85.0, self._on_input_change, suffix_text="g", col={"xs": 6, "sm": 3}
        )
        self.purge_weight_tf = numeric_field(
            "Support / Purge / Tower", 15.0, self._on_input_change, suffix_text="g", col={"xs": 6, "sm": 3}
        )
        self.print_hours_tf = numeric_field(
            "Print Hours", 3, self._on_input_change, suffix_text="h", col={"xs": 6, "sm": 3}
        )
        self.print_mins_tf = numeric_field(
            "Print Mins", 30, self._on_input_change, suffix_text="m", col={"xs": 6, "sm": 3}
        )

        # Inline configurable printer wattage & spool price overrides
        self.printer_watts_tf = numeric_field(
            "Avg Power", 100.0, self._on_input_change, suffix_text="W", col={"xs": 6, "sm": 3}
        )
        self.printer_cost_tf = numeric_field(
            "Printer Cost", 64999.0, self._on_input_change, prefix_text="₹", col={"xs": 6, "sm": 3}
        )
        self.depreciation_hrs_tf = numeric_field(
            "Lifespan", 4000.0, self._on_input_change, suffix_text="hrs", col={"xs": 6, "sm": 3}
        )
        self.maintenance_hr_tf = numeric_field(
            "Maintenance/hr", 15.0, self._on_input_change, prefix_text="₹", col={"xs": 6, "sm": 3}
        )
        self.failure_rate_tf = numeric_field(
            "Failure Rate", 5.0, self._on_input_change, suffix_text="%", col={"xs": 6, "sm": 4}
        )
        self.spool_weight_tf = numeric_field(
            "Spool Weight", 1000.0, self._on_input_change, suffix_text="g", col={"xs": 6, "sm": 4}
        )
        self.spool_price_tf = numeric_field(
            "Spool Price", 2199.0, self._on_input_change, prefix_text="₹", col={"xs": 12, "sm": 4}
        )

        # 3. Energy, Labor, Post-Processing & Packaging
        self.electricity_rate_tf = numeric_field(
            "Electricity Rate", 8.5, self._on_input_change, prefix_text="₹", suffix_text="/kWh", col={"xs": 6, "sm": 4}
        )
        self.setup_mins_tf = numeric_field(
            "Setup / Slicing Time", 15.0, self._on_input_change, suffix_text="min", col={"xs": 6, "sm": 4}
        )
        self.labor_rate_tf = numeric_field(
            "Labor Rate", 250.0, self._on_input_change, prefix_text="₹", suffix_text="/hr", col={"xs": 12, "sm": 4}
        )
        self.post_proc_mins_tf = numeric_field(
            "Post-Processing Time", 20.0, self._on_input_change, suffix_text="min", col={"xs": 6, "sm": 4}
        )
        self.post_proc_rate_tf = numeric_field(
            "Post-Proc Rate", 200.0, self._on_input_change, prefix_text="₹", suffix_text="/hr", col={"xs": 6, "sm": 4}
        )
        self.consumables_tf = numeric_field(
            "Consumables (Glue/Paint)", 15.0, self._on_input_change, prefix_text="₹", col={"xs": 12, "sm": 4}
        )
        self.packaging_tf = numeric_field(
            "Box / Bubble Wrap", 30.0, self._on_input_change, prefix_text="₹", col={"xs": 6}
        )
        self.shipping_tf = numeric_field(
            "Shipping Cost", 80.0, self._on_input_change, prefix_text="₹", col={"xs": 6}
        )

        # 4. Misc Other Production Costs (Dynamic Line Items)
        self.misc_desc_tf = ft.TextField(
            label="Misc Item (e.g. M3 Heat-Set Inserts, Magnets)",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            col={"xs": 12, "sm": 6},
        )
        self.misc_cost_tf = numeric_field(
            "Cost / Unit", 0.0, prefix_text="₹", col={"xs": 7, "sm": 3}
        )
        self.misc_add_btn = ft.FilledButton(
            content="Add Item",
            icon=ft.Icons.ADD,
            on_click=self._on_add_misc_item,
            col={"xs": 5, "sm": 3},
        )
        self.misc_list_col = ft.Column(spacing=6)

        # 5. Profit Margin/Markup, Quantity, Bulk Discount & GST
        self.strategy_seg = ft.SegmentedButton(
            selected={PricingStrategy.MARGIN.value},
            allow_empty_selection=False,
            allow_multiple_selection=False,
            on_change=self._on_strategy_change,
            segments=[
                ft.Segment(value=PricingStrategy.MARGIN.value, label=ft.Text("Margin %")),
                ft.Segment(value=PricingStrategy.MARKUP.value, label=ft.Text("Markup %")),
            ],
        )
        self.profit_slider = ft.Slider(
            min=0,
            max=90,
            divisions=90,
            value=40.0,
            label="{value}%",
            on_change=self._on_slider_change,
            expand=True,
        )
        self.profit_pct_tf = numeric_field(
            "Profit %", 40.0, self._on_profit_text_change, suffix_text="%", col={"xs": 5, "sm": 4}
        )
        self.profit_equiv_text = ft.Text(
            "Equivalent Markup: 66.7%", size=12, color=ft.Colors.ON_SURFACE_VARIANT
        )

        self.quantity_tf = numeric_field(
            "Quantity", 1, self._on_input_change, suffix_text="pcs", col={"xs": 6, "sm": 4}
        )
        self.bulk_discount_tf = numeric_field(
            "Bulk Discount", 0.0, self._on_input_change, suffix_text="%", col={"xs": 6, "sm": 4}
        )
        self.discount_chips = ft.Row(
            [
                ft.Chip(label=ft.Text("0%"), on_click=lambda _: self._set_discount(0.0)),
                ft.Chip(label=ft.Text("5% (10+)"), on_click=lambda _: self._set_discount(5.0)),
                ft.Chip(label=ft.Text("10% (25+)"), on_click=lambda _: self._set_discount(10.0)),
                ft.Chip(label=ft.Text("15% (50+)"), on_click=lambda _: self._set_discount(15.0)),
            ],
            wrap=True,
            spacing=6,
        )

        self.gst_mode_seg = ft.SegmentedButton(
            selected={GstMode.EXCLUSIVE.value},
            allow_empty_selection=False,
            allow_multiple_selection=False,
            on_change=self._on_input_change,
            segments=[
                ft.Segment(value=GstMode.EXCLUSIVE.value, label=ft.Text("GST Exclusive")),
                ft.Segment(value=GstMode.INCLUSIVE.value, label=ft.Text("GST Inclusive")),
            ],
        )
        self.gst_type_seg = ft.SegmentedButton(
            selected={GstType.CGST_SGST.value},
            allow_empty_selection=False,
            allow_multiple_selection=False,
            on_change=self._on_input_change,
            segments=[
                ft.Segment(value=GstType.CGST_SGST.value, label=ft.Text("CGST + SGST")),
                ft.Segment(value=GstType.IGST.value, label=ft.Text("IGST")),
            ],
        )
        self.gst_rate_tf = numeric_field(
            "GST Rate", 18.0, self._on_input_change, suffix_text="%", col={"xs": 12, "sm": 4}
        )
        self.gst_chips = ft.Row(
            [
                ft.Chip(label=ft.Text(f"{r}%"), on_click=lambda _e, rate=r: self._set_gst_rate(rate))
                for r in (0, 5, 12, 18, 28)
            ],
            wrap=True,
            spacing=6,
        )
        self.show_breakdown_switch = ft.Switch(
            label="Show itemized internal cost breakdown on exported PDF",
            value=False,
            on_change=self._on_input_change,
        )

        # 6. Right / Sticky Summary Panel Controls
        self.kpi_final_total = ft.Text("₹0.00", size=30, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE)
        self.kpi_unit_price = ft.Text("₹0.00 / unit", size=13, color=ft.Colors.WHITE_70)
        self.kpi_net_price = ft.Text("₹0.00", size=15, weight=ft.FontWeight.W_600)
        self.kpi_tax_total = ft.Text("₹0.00", size=15, weight=ft.FontWeight.W_600)
        self.kpi_profit = ft.Text("₹0.00 (0.0%)", size=15, weight=ft.FontWeight.W_600, color=ft.Colors.GREEN_600)
        self.loss_warning_banner = ft.Container(
            visible=False,
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            border_radius=ft.BorderRadius.all(8),
            bgcolor=ft.Colors.with_opacity(0.14, ft.Colors.ERROR),
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=ft.Colors.ERROR, size=18),
                    ft.Text(
                        "Loss Warning: Net sale price is below base production cost.",
                        size=12,
                        weight=ft.FontWeight.W_600,
                        color=ft.Colors.ERROR,
                        expand=True,
                    ),
                ],
                spacing=8,
            ),
        )
        self.error_banner = ft.Container(
            visible=False,
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            border_radius=ft.BorderRadius.all(8),
            bgcolor=ft.Colors.with_opacity(0.14, ft.Colors.ERROR),
            content=ft.Text("", size=12, color=ft.Colors.ERROR),
        )

        self.chart_toggle_seg = ft.SegmentedButton(
            selected={"pie"},
            allow_empty_selection=False,
            allow_multiple_selection=False,
            on_change=self._on_chart_mode_change,
            segments=[
                ft.Segment(value="pie", label=ft.Text("Pie"), icon=ft.Icon(ft.Icons.PIE_CHART_ROUNDED)),
                ft.Segment(value="bar", label=ft.Text("Bar"), icon=ft.Icon(ft.Icons.BAR_CHART_ROUNDED)),
            ],
        )
        self.chart_host = ft.Container(height=210, alignment=ft.Alignment.CENTER)
        self.chart_legend_row = ft.Row(wrap=True, spacing=10, run_spacing=6)

        # Breakdown line texts
        self.val_material = ft.Text("₹0.00", size=13)
        self.val_energy = ft.Text("₹0.00", size=13)
        self.val_depreciation = ft.Text("₹0.00", size=13)
        self.val_maintenance = ft.Text("₹0.00", size=13)
        self.val_failure = ft.Text("₹0.00", size=13)
        self.val_labor = ft.Text("₹0.00", size=13)
        self.val_post_proc = ft.Text("₹0.00", size=13)
        self.val_packaging = ft.Text("₹0.00", size=13)
        self.val_misc = ft.Text("₹0.00", size=13)
        self.val_base_unit = ft.Text("₹0.00", size=14, weight=ft.FontWeight.BOLD)
        self.val_base_batch = ft.Text("₹0.00", size=13, color=ft.Colors.ON_SURFACE_VARIANT)
        self.val_discount = ft.Text("-₹0.00", size=13, color=ft.Colors.ORANGE_700)
        self.val_net_sale = ft.Text("₹0.00", size=14, weight=ft.FontWeight.BOLD)
        self.val_tax_line_1_label = ft.Text("CGST (9%)", size=13, color=ft.Colors.ON_SURFACE_VARIANT, expand=True)
        self.val_tax_line_1 = ft.Text("₹0.00", size=13)
        self.val_tax_line_2_label = ft.Text("SGST (9%)", size=13, color=ft.Colors.ON_SURFACE_VARIANT, expand=True)
        self.val_tax_line_2 = ft.Text("₹0.00", size=13)
        self.tax_row_2 = ft.Row(
            [self.val_tax_line_2_label, self.val_tax_line_2],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        )
        self.val_grand_total = ft.Text("₹0.00", size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.PRIMARY)

        # Assemble Left Panel
        customer_tile = ft.ExpansionTile(
            title=ft.Text("Customer Details & Notes (Optional)", size=13, weight=ft.FontWeight.W_600),
            subtitle=ft.Text("Populate client info & GSTIN for formal PDF quotation", size=11),
            controls=[
                ft.Container(
                    padding=ft.Padding.only(top=8, bottom=4),
                    content=ft.ResponsiveRow(
                        [
                            self.customer_name_tf,
                            self.customer_company_tf,
                            self.customer_phone_tf,
                            self.customer_email_tf,
                            self.customer_gstin_tf,
                            self.customer_address_tf,
                            self.quote_notes_tf,
                        ],
                        spacing=10,
                        run_spacing=10,
                    ),
                )
            ],
        )

        job_card = section_card(
            "Job & Quotation Info",
            ft.Icons.DESCRIPTION_OUTLINED,
            ft.Column(
                [
                    ft.ResponsiveRow(
                        [self.part_name_tf, self.quote_number_tf, self.status_dd, self.preset_dd],
                        spacing=10,
                        run_spacing=10,
                    ),
                    customer_tile,
                ],
                spacing=6,
            ),
            trailing=ft.TextButton(
                content="New Quote",
                icon=ft.Icons.REFRESH_ROUNDED,
                on_click=self._on_reset_quote,
            ),
        )

        machine_card = section_card(
            "Printer, Filament & Slicer Inputs",
            ft.Icons.PRECISION_MANUFACTURING_OUTLINED,
            ft.Column(
                [
                    ft.ResponsiveRow([self.printer_dd, self.filament_dd], spacing=10, run_spacing=10),
                    ft.Row([self.filament_swatch, self.filament_meta_text], spacing=8),
                    ft.ResponsiveRow(
                        [
                            self.part_weight_tf,
                            self.purge_weight_tf,
                            self.print_hours_tf,
                            self.print_mins_tf,
                        ],
                        spacing=10,
                        run_spacing=10,
                    ),
                    ft.Text(
                        "Machine & Spool Overrides (Editable per job)",
                        size=12,
                        weight=ft.FontWeight.W_600,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    ),
                    ft.ResponsiveRow(
                        [
                            self.printer_watts_tf,
                            self.printer_cost_tf,
                            self.depreciation_hrs_tf,
                            self.maintenance_hr_tf,
                            self.failure_rate_tf,
                            self.spool_weight_tf,
                            self.spool_price_tf,
                        ],
                        spacing=10,
                        run_spacing=10,
                    ),
                ],
                spacing=10,
            ),
        )

        labor_card = section_card(
            "Energy, Labor, Post-Processing & Packaging",
            ft.Icons.BUILD_CIRCLE_OUTLINED,
            ft.ResponsiveRow(
                [
                    self.electricity_rate_tf,
                    self.setup_mins_tf,
                    self.labor_rate_tf,
                    self.post_proc_mins_tf,
                    self.post_proc_rate_tf,
                    self.consumables_tf,
                    self.packaging_tf,
                    self.shipping_tf,
                ],
                spacing=10,
                run_spacing=10,
            ),
        )

        misc_card = section_card(
            "Other Production Costs (Hardware / Inserts / Assembly)",
            ft.Icons.EXTENSION_OUTLINED,
            ft.Column(
                [
                    ft.ResponsiveRow(
                        [self.misc_desc_tf, self.misc_cost_tf, self.misc_add_btn],
                        spacing=10,
                        run_spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.misc_list_col,
                ],
                spacing=10,
            ),
        )

        pricing_card = section_card(
            "Profit Margin / Markup, Quantity & GST",
            ft.Icons.CALCULATE_OUTLINED,
            ft.Column(
                [
                    ft.Row(
                        [self.strategy_seg, self.profit_equiv_text],
                        wrap=True,
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.ResponsiveRow(
                        [
                            ft.Container(content=self.profit_slider, col={"xs": 7, "sm": 8}),
                            self.profit_pct_tf,
                        ],
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Divider(height=8, color=ft.Colors.OUTLINE_VARIANT),
                    ft.ResponsiveRow(
                        [
                            self.quantity_tf,
                            self.bulk_discount_tf,
                            ft.Container(
                                content=self.discount_chips,
                                col={"xs": 12, "sm": 4},
                                alignment=ft.Alignment.CENTER_LEFT,
                            ),
                        ],
                        spacing=10,
                        run_spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Divider(height=8, color=ft.Colors.OUTLINE_VARIANT),
                    ft.Row([self.gst_mode_seg, self.gst_type_seg], wrap=True, spacing=10, run_spacing=8),
                    ft.ResponsiveRow(
                        [
                            self.gst_rate_tf,
                            ft.Container(
                                content=self.gst_chips,
                                col={"xs": 12, "sm": 8},
                                alignment=ft.Alignment.CENTER_LEFT,
                            ),
                        ],
                        spacing=10,
                        run_spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.show_breakdown_switch,
                ],
                spacing=12,
            ),
        )

        left_panel = ft.Column(
            [job_card, machine_card, labor_card, misc_card, pricing_card],
            spacing=12,
            col={"xs": 12, "lg": 7},
        )

        # Assemble Right Summary Panel
        hero_banner = ft.Container(
            padding=ft.Padding.all(18),
            border_radius=ft.BorderRadius.all(14),
            gradient=ft.LinearGradient(
                begin=ft.Alignment.TOP_LEFT,
                end=ft.Alignment.BOTTOM_RIGHT,
                colors=["#0F766E", "#0F172A"],
            ),
            content=ft.Column(
                [
                    ft.Text("FINAL QUOTE PRICE (INCL. TAX)", size=11, color=ft.Colors.WHITE_70, weight=ft.FontWeight.W_600),
                    self.kpi_final_total,
                    self.kpi_unit_price,
                ],
                spacing=2,
            ),
        )

        kpi_strip = ft.ResponsiveRow(
            [
                ft.Container(
                    col={"xs": 4},
                    padding=ft.Padding.all(10),
                    border_radius=ft.BorderRadius.all(10),
                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    content=ft.Column(
                        [ft.Text("Net Before Tax", size=11, color=ft.Colors.ON_SURFACE_VARIANT), self.kpi_net_price],
                        spacing=2,
                    ),
                ),
                ft.Container(
                    col={"xs": 4},
                    padding=ft.Padding.all(10),
                    border_radius=ft.BorderRadius.all(10),
                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    content=ft.Column(
                        [ft.Text("Total GST", size=11, color=ft.Colors.ON_SURFACE_VARIANT), self.kpi_tax_total],
                        spacing=2,
                    ),
                ),
                ft.Container(
                    col={"xs": 4},
                    padding=ft.Padding.all(10),
                    border_radius=ft.BorderRadius.all(10),
                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    content=ft.Column(
                        [ft.Text("Est. Profit", size=11, color=ft.Colors.ON_SURFACE_VARIANT), self.kpi_profit],
                        spacing=2,
                    ),
                ),
            ],
            spacing=8,
            run_spacing=8,
        )

        breakdown_lines = ft.Column(
            [
                breakdown_row("1. Material (Part + Support/Purge)", self.val_material),
                breakdown_row("2. Electricity Consumption", self.val_energy),
                breakdown_row("3. Machine Depreciation", self.val_depreciation),
                breakdown_row("4. Printer Maintenance", self.val_maintenance),
                breakdown_row("5. Failure Risk Allowance", self.val_failure),
                breakdown_row("6. Labor & Setup", self.val_labor),
                breakdown_row("7. Post-Processing & Consumables", self.val_post_proc),
                breakdown_row("8. Packaging & Shipping", self.val_packaging),
                breakdown_row("9. Misc / Hardware Items", self.val_misc),
                ft.Divider(height=8, color=ft.Colors.OUTLINE_VARIANT),
                breakdown_row("Base Production Cost (Per Unit)", self.val_base_unit, bold=True),
                breakdown_row("Batch Production Cost", self.val_base_batch),
                breakdown_row("Bulk Quantity Discount", self.val_discount),
                breakdown_row("Net Sale Price (Before Tax)", self.val_net_sale, bold=True),
                ft.Row([self.val_tax_line_1_label, self.val_tax_line_1], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                self.tax_row_2,
                ft.Divider(height=10, thickness=1.5, color=ft.Colors.PRIMARY),
                breakdown_row("Final Quote Total", self.val_grand_total, bold=True, highlight_color=ft.Colors.PRIMARY),
            ],
            spacing=5,
        )

        action_buttons = ft.ResponsiveRow(
            [
                ft.FilledButton(
                    content="Save Quote",
                    icon=ft.Icons.SAVE_ROUNDED,
                    on_click=self._on_save_quote,
                    col={"xs": 12, "sm": 4},
                ),
                ft.FilledButton(
                    content="Export PDF",
                    icon=ft.Icons.PICTURE_AS_PDF_ROUNDED,
                    bgcolor=ft.Colors.BLUE_700,
                    color=ft.Colors.WHITE,
                    on_click=self._on_export_pdf,
                    col={"xs": 6, "sm": 4},
                ),
                ft.OutlinedButton(
                    content="Share / Print",
                    icon=ft.Icons.SHARE_ROUNDED,
                    on_click=self._on_share_pdf,
                    col={"xs": 6, "sm": 4},
                ),
            ],
            spacing=8,
            run_spacing=8,
        )

        summary_card = section_card(
            "Live Cost Breakdown",
            ft.Icons.ANALYTICS_OUTLINED,
            ft.Column(
                [
                    hero_banner,
                    kpi_strip,
                    self.loss_warning_banner,
                    self.error_banner,
                    ft.Row(
                        [
                            ft.Text("Cost Distribution", size=13, weight=ft.FontWeight.W_600),
                            self.chart_toggle_seg,
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.chart_host,
                    self.chart_legend_row,
                    ft.Divider(height=8, color=ft.Colors.OUTLINE_VARIANT),
                    breakdown_lines,
                    ft.Divider(height=8, color=ft.Colors.OUTLINE_VARIANT),
                    action_buttons,
                ],
                spacing=10,
            ),
        )

        right_panel = ft.Column([summary_card], spacing=12, col={"xs": 12, "lg": 5})

        self.root = ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            content=ft.Column(
                [
                    ft.ResponsiveRow(
                        [left_panel, right_panel],
                        spacing=14,
                        run_spacing=14,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                    )
                ],
                scroll=ft.ScrollMode.AUTO,
                expand=True,
            ),
            expand=True,
        )

    # ------------------------------------------------------------------
    # DATA REFRESH & DEFAULTS
    # ------------------------------------------------------------------
    def refresh_profiles_and_defaults(self, apply_defaults: bool = False) -> None:
        self._suppress_recalc = True
        try:
            printers = self.ctrl.printers.list_all()
            filaments = self.ctrl.filaments.list_all()
            presets = self.ctrl.presets.list_all()

            self._printers_map = {p.id: p for p in printers if p.id is not None}
            self._filaments_map = {f.id: f for f in filaments if f.id is not None}
            self._presets_map = {pr.id: pr for pr in presets if pr.id is not None}

            self.printer_dd.options = [
                ft.DropdownOption(key=str(p.id), text=p.display_label) for p in printers
            ]
            self.filament_dd.options = [
                ft.DropdownOption(key=str(f.id), text=f.display_label) for f in filaments
            ]
            self.preset_dd.options = [
                ft.DropdownOption(
                    key=str(pr.id),
                    text=f"{'★ ' if pr.is_default else ''}{pr.name} (₹{pr.electricity_rate_per_kwh:g}/kWh • {pr.default_gst_rate:g}% GST)",
                )
                for pr in presets
            ]

            if apply_defaults:
                settings = self.ctrl.settings.get_all()
                prefix = settings.get("quote_prefix", "QT")
                self.quote_number_tf.value = self.ctrl.quotes.next_quote_number(prefix)

                if printers:
                    default_p = next((p for p in printers if p.is_default), printers[0])
                    self.printer_dd.value = str(default_p.id)
                    self._apply_printer_fields(default_p)

                if filaments:
                    default_f = filaments[0]
                    self.filament_dd.value = str(default_f.id)
                    self._apply_filament_fields(default_f)

                self.electricity_rate_tf.value = settings.get("electricity_rate_per_kwh", "8.50")
                self.labor_rate_tf.value = settings.get("labor_rate_per_hour", "250.00")
                self.post_proc_rate_tf.value = settings.get("post_processing_rate_per_hour", "200.00")
                self.packaging_tf.value = settings.get("default_packaging_cost", "30.00")
                self.shipping_tf.value = settings.get("default_shipping_cost", "80.00")
                self.gst_rate_tf.value = settings.get("default_gst_rate", "18.0")
                self.gst_mode_seg.selected = {settings.get("default_gst_mode", GstMode.EXCLUSIVE.value)}
                self.gst_type_seg.selected = {settings.get("default_gst_type", GstType.CGST_SGST.value)}
                strategy = settings.get("default_pricing_strategy", PricingStrategy.MARGIN.value)
                self.strategy_seg.selected = {strategy}
                margin_val = safe_float(settings.get("default_margin_percent", "40.0"), 40.0)
                self._sync_profit_bounds(strategy, margin_val)
            else:
                if self.printer_dd.value and int(self.printer_dd.value) not in self._printers_map and printers:
                    self.printer_dd.value = str(printers[0].id)
                if self.filament_dd.value and int(self.filament_dd.value) not in self._filaments_map and filaments:
                    self.filament_dd.value = str(filaments[0].id)
        finally:
            self._suppress_recalc = False

        self.recalculate(update_ui=False)

    def _apply_printer_fields(self, p: PrinterProfile) -> None:
        self.printer_watts_tf.value = f"{p.power_consumption_watts:g}"
        self.printer_cost_tf.value = f"{p.purchase_cost:g}"
        self.depreciation_hrs_tf.value = f"{p.depreciation_hours:g}"
        self.maintenance_hr_tf.value = f"{p.maintenance_cost_per_hour:g}"
        self.failure_rate_tf.value = f"{p.failure_rate_percent:g}"

    def _apply_filament_fields(self, f: FilamentProfile) -> None:
        self.spool_weight_tf.value = f"{f.spool_weight_grams:g}"
        self.spool_price_tf.value = f"{f.spool_price:g}"
        self.filament_swatch.bgcolor = f.color_hex or "#1E88E5"
        self.filament_meta_text.value = (
            f"{f.brand} {f.name} ({f.material_type}) • ₹{f.price_per_gram:.2f}/g • "
            f"Nozzle {f.nozzle_temp}°C / Bed {f.bed_temp}°C • {f.density_g_cm3:.2f} g/cm³"
        )

    def _sync_profit_bounds(self, strategy: str, pct: float) -> None:
        if strategy == PricingStrategy.MARGIN.value:
            self.profit_slider.max = 90
            self.profit_slider.divisions = 90
            clamped = max(0.0, min(90.0, pct))
        else:
            self.profit_slider.max = 300
            self.profit_slider.divisions = 150
            clamped = max(0.0, min(300.0, pct))
        self.profit_slider.value = clamped
        self.profit_pct_tf.value = f"{pct:.1f}".rstrip("0").rstrip(".")

    # ------------------------------------------------------------------
    # EVENT HANDLERS
    # ------------------------------------------------------------------
    def _selected_value(self, seg: ft.SegmentedButton, fallback: str) -> str:
        if seg.selected:
            return str(next(iter(seg.selected)))
        return fallback

    def _on_printer_selected(self, _e=None) -> None:
        pid = safe_int(self.printer_dd.value, -1)
        if pid in self._printers_map:
            self._apply_printer_fields(self._printers_map[pid])
        self.recalculate()

    def _on_filament_selected(self, _e=None) -> None:
        fid = safe_int(self.filament_dd.value, -1)
        if fid in self._filaments_map:
            self._apply_filament_fields(self._filaments_map[fid])
        self.recalculate()

    def _on_preset_selected(self, _e=None) -> None:
        pr_id = safe_int(self.preset_dd.value, -1)
        preset = self._presets_map.get(pr_id)
        if not preset:
            return
        self._suppress_recalc = True
        try:
            self.electricity_rate_tf.value = f"{preset.electricity_rate_per_kwh:g}"
            self.labor_rate_tf.value = f"{preset.labor_rate_per_hour:g}"
            self.post_proc_rate_tf.value = f"{preset.post_processing_rate_per_hour:g}"
            self.gst_rate_tf.value = f"{preset.default_gst_rate:g}"
            self.gst_type_seg.selected = {preset.default_gst_type}
            self.strategy_seg.selected = {PricingStrategy.MARGIN.value}
            self._sync_profit_bounds(PricingStrategy.MARGIN.value, preset.default_margin_percent)
        finally:
            self._suppress_recalc = False
        self.ctrl.notify(f"Applied preset: {preset.name}")
        self.recalculate()

    def _on_strategy_change(self, _e=None) -> None:
        new_strategy = self._selected_value(self.strategy_seg, PricingStrategy.MARGIN.value)
        current_val = safe_float(self.profit_pct_tf.value, 40.0)
        try:
            if new_strategy == PricingStrategy.MARKUP.value and current_val < 100.0:
                converted = margin_to_markup(max(0.0, current_val))
            elif new_strategy == PricingStrategy.MARGIN.value:
                converted = markup_to_margin(max(0.0, current_val))
            else:
                converted = current_val
        except ValueError:
            converted = 40.0
        self._sync_profit_bounds(new_strategy, round(converted, 1))
        self.recalculate()

    def _on_slider_change(self, e) -> None:
        val = float(e.control.value)
        self.profit_pct_tf.value = f"{val:g}"
        self.recalculate()

    def _on_profit_text_change(self, _e=None) -> None:
        val = safe_float(self.profit_pct_tf.value, 0.0)
        self.profit_slider.value = max(self.profit_slider.min, min(self.profit_slider.max, val))
        self.recalculate()

    def _set_discount(self, pct: float) -> None:
        self.bulk_discount_tf.value = f"{pct:g}"
        self.recalculate()

    def _set_gst_rate(self, rate: float) -> None:
        self.gst_rate_tf.value = f"{rate:g}"
        self.recalculate()

    def _on_chart_mode_change(self, _e=None) -> None:
        self.chart_mode = self._selected_value(self.chart_toggle_seg, "pie")
        self.recalculate()

    def _on_input_change(self, _e=None) -> None:
        if not self._suppress_recalc:
            self.recalculate()

    def _on_add_misc_item(self, _e=None) -> None:
        desc = (self.misc_desc_tf.value or "").strip()
        cost = safe_float(self.misc_cost_tf.value, -1.0)
        if not desc:
            self.ctrl.notify("Enter a description for the miscellaneous item.", error=True)
            return
        if cost < 0:
            self.ctrl.notify("Miscellaneous item cost cannot be negative.", error=True)
            return
        self.misc_items.append(MiscCostItem(description=desc, cost=cost))
        self.misc_desc_tf.value = ""
        self.misc_cost_tf.value = "0"
        self._render_misc_items()
        self.recalculate()

    def _remove_misc_item(self, index: int) -> None:
        if 0 <= index < len(self.misc_items):
            self.misc_items.pop(index)
            self._render_misc_items()
            self.recalculate()

    def _render_misc_items(self) -> None:
        rows: list[ft.Control] = []
        if not self.misc_items:
            rows.append(
                ft.Text(
                    "No extra hardware/misc items added.",
                    size=12,
                    italic=True,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                )
            )
        else:
            for idx, item in enumerate(self.misc_items):
                rows.append(
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                        border_radius=ft.BorderRadius.all(8),
                        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                        content=ft.Row(
                            [
                                ft.Text(item.description, size=13, expand=True),
                                ft.Text(format_inr(item.cost), size=13, weight=ft.FontWeight.W_600),
                                ft.IconButton(
                                    icon=ft.Icons.DELETE_OUTLINE,
                                    icon_size=18,
                                    icon_color=ft.Colors.ERROR,
                                    tooltip="Remove item",
                                    on_click=lambda _e, i=idx: self._remove_misc_item(i),
                                ),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    )
                )
        self.misc_list_col.controls = rows

    # ------------------------------------------------------------------
    # CORE CALCULATION & LIVE UI UPDATE
    # ------------------------------------------------------------------
    def collect_input(self) -> CalculationInput:
        pid = safe_int(self.printer_dd.value, -1)
        fid = safe_int(self.filament_dd.value, -1)
        printer = self._printers_map.get(pid)
        filament = self._filaments_map.get(fid)

        return CalculationInput(
            printer_id=printer.id if printer else None,
            printer_name=printer.name if printer else "Custom Printer",
            printer_purchase_cost=safe_float(self.printer_cost_tf.value, 64999.0),
            printer_power_watts=safe_float(self.printer_watts_tf.value, 100.0),
            printer_depreciation_hours=safe_float(self.depreciation_hrs_tf.value, 4000.0),
            maintenance_cost_per_hour=safe_float(self.maintenance_hr_tf.value, 15.0),
            failure_rate_percent=safe_float(self.failure_rate_tf.value, 5.0),
            filament_id=filament.id if filament else None,
            filament_name=(
                f"{filament.brand} — {filament.name}" if filament else "Custom Filament"
            ),
            spool_weight_grams=safe_float(self.spool_weight_tf.value, 1000.0),
            spool_price=safe_float(self.spool_price_tf.value, 1500.0),
            part_name=(self.part_name_tf.value or "Custom 3D Printed Part").strip(),
            part_weight_g=safe_float(self.part_weight_tf.value, 0.0),
            support_purge_weight_g=safe_float(self.purge_weight_tf.value, 0.0),
            print_hours=max(0, safe_int(self.print_hours_tf.value, 0)),
            print_minutes=max(0, safe_int(self.print_mins_tf.value, 0)),
            electricity_rate_per_kwh=safe_float(self.electricity_rate_tf.value, 8.5),
            setup_time_mins=safe_float(self.setup_mins_tf.value, 0.0),
            labor_rate_per_hour=safe_float(self.labor_rate_tf.value, 250.0),
            post_processing_time_mins=safe_float(self.post_proc_mins_tf.value, 0.0),
            post_processing_rate_per_hour=safe_float(self.post_proc_rate_tf.value, 200.0),
            consumables_cost=safe_float(self.consumables_tf.value, 0.0),
            packaging_box_cost=safe_float(self.packaging_tf.value, 0.0),
            shipping_cost=safe_float(self.shipping_tf.value, 0.0),
            misc_items=list(self.misc_items),
            pricing_strategy=self._selected_value(self.strategy_seg, PricingStrategy.MARGIN.value),
            profit_percentage=safe_float(self.profit_pct_tf.value, 40.0),
            quantity=max(1, safe_int(self.quantity_tf.value, 1)),
            bulk_discount_percent=safe_float(self.bulk_discount_tf.value, 0.0),
            gst_mode=self._selected_value(self.gst_mode_seg, GstMode.EXCLUSIVE.value),
            gst_type=self._selected_value(self.gst_type_seg, GstType.CGST_SGST.value),
            gst_rate_percent=safe_float(self.gst_rate_tf.value, 18.0),
            show_breakdown_on_pdf=bool(self.show_breakdown_switch.value),
        )

    def recalculate(self, update_ui: bool = True) -> CostBreakdown | None:
        self._render_misc_items()
        inp = self.collect_input()

        # Equivalence hint for Margin vs Markup
        try:
            if inp.pricing_strategy == PricingStrategy.MARGIN.value:
                equiv = margin_to_markup(inp.profit_percentage)
                self.profit_equiv_text.value = f"Equivalent Markup: {equiv:.1f}%"
            else:
                equiv = markup_to_margin(inp.profit_percentage)
                self.profit_equiv_text.value = f"Equivalent Margin: {equiv:.1f}%"
        except ValueError:
            self.profit_equiv_text.value = "Margin must be < 100%"

        try:
            bd = calculate_cost_breakdown(inp)
            self.error_banner.visible = False
        except ValueError as ex:
            self.error_banner.visible = True
            self.error_banner.content = ft.Text(str(ex), size=12, color=ft.Colors.ERROR)
            if update_ui:
                try:
                    self.ctrl.page.update()
                except Exception:
                    pass
            return None

        self.last_input = inp
        self.last_breakdown = bd
        sym = self.ctrl.get_business_profile().currency_symbol

        self.kpi_final_total.value = format_inr(bd.final_quote_price, sym)
        self.kpi_unit_price.value = (
            f"{format_inr(bd.unit_final_price, sym)} / unit  •  Qty: {bd.quantity}"
        )
        self.kpi_net_price.value = format_inr(bd.net_sale_price, sym)
        self.kpi_tax_total.value = format_inr(bd.total_tax_amount, sym)
        self.kpi_profit.value = f"{format_inr(bd.total_profit, sym)} ({bd.effective_margin_percent:.1f}%)"
        self.kpi_profit.color = ft.Colors.ERROR if bd.is_loss_warning else ft.Colors.GREEN_600
        self.loss_warning_banner.visible = bd.is_loss_warning

        self.val_material.value = format_inr(bd.material_cost, sym)
        self.val_energy.value = format_inr(bd.electricity_cost, sym)
        self.val_depreciation.value = format_inr(bd.depreciation_cost, sym)
        self.val_maintenance.value = format_inr(bd.maintenance_cost, sym)
        self.val_failure.value = format_inr(bd.failure_risk_cost, sym)
        self.val_labor.value = format_inr(bd.labor_setup_cost, sym)
        self.val_post_proc.value = format_inr(bd.post_processing_cost, sym)
        self.val_packaging.value = format_inr(bd.packaging_shipping_cost, sym)
        self.val_misc.value = format_inr(bd.other_production_cost, sym)
        self.val_base_unit.value = format_inr(bd.unit_base_production_cost, sym)
        self.val_base_batch.value = format_inr(bd.batch_base_production_cost, sym)
        self.val_discount.value = f"-{format_inr(bd.discount_amount_total, sym)}"
        self.val_net_sale.value = format_inr(bd.net_sale_price, sym)

        if bd.gst_type == GstType.CGST_SGST.value:
            self.val_tax_line_1_label.value = f"CGST ({bd.cgst_rate_percent:g}%)"
            self.val_tax_line_1.value = format_inr(bd.cgst_amount, sym)
            self.val_tax_line_2_label.value = f"SGST ({bd.sgst_rate_percent:g}%)"
            self.val_tax_line_2.value = format_inr(bd.sgst_amount, sym)
            self.tax_row_2.visible = True
        else:
            self.val_tax_line_1_label.value = f"IGST ({bd.igst_rate_percent:g}%)"
            self.val_tax_line_1.value = format_inr(bd.igst_amount, sym)
            self.tax_row_2.visible = False

        self.val_grand_total.value = format_inr(bd.final_quote_price, sym)
        self._update_chart(bd, sym)

        if update_ui:
            try:
                self.ctrl.page.update()
            except Exception:
                pass
        return bd

    def _update_chart(self, bd: CostBreakdown, sym: str) -> None:
        buckets = [
            ("Material", bd.chart_material),
            ("Energy", bd.chart_energy),
            ("Labor", bd.chart_labor),
            ("Overhead", bd.chart_overhead),
            ("Profit", bd.chart_profit),
        ]
        total = sum(v for _, v in buckets)

        if total <= 0:
            self.chart_host.content = ft.Text(
                "Enter weight, time, or costs to preview chart.",
                size=12,
                color=ft.Colors.ON_SURFACE_VARIANT,
            )
            self.chart_legend_row.controls = []
            return

        if self.chart_mode == "pie":
            sections: list[fch.PieChartSection] = []
            for label, val in buckets:
                if val <= 0:
                    continue
                pct = (val / total) * 100.0
                sections.append(
                    fch.PieChartSection(
                        value=val,
                        color=CHART_COLORS[label],
                        radius=58,
                        title=f"{pct:.0f}%" if pct >= 7 else "",
                        title_style=ft.TextStyle(
                            size=11,
                            weight=ft.FontWeight.BOLD,
                            color=ft.Colors.WHITE,
                        ),
                    )
                )
            self.chart_host.content = fch.PieChart(
                sections=sections,
                sections_space=2,
                center_space_radius=36,
            )
        else:
            max_val = max((v for _, v in buckets), default=10.0)
            groups = []
            axis_labels = []
            for idx, (label, val) in enumerate(buckets):
                groups.append(
                    fch.BarChartGroup(
                        x=idx,
                        rods=[
                            fch.BarChartRod(
                                from_y=0,
                                to_y=val,
                                width=22,
                                color=CHART_COLORS[label],
                                border_radius=ft.BorderRadius.all(6),
                            )
                        ],
                    )
                )
                axis_labels.append(
                    fch.ChartAxisLabel(value=idx, label=ft.Text(label[:5], size=10))
                )
            self.chart_host.content = fch.BarChart(
                groups=groups,
                max_y=max_val * 1.18,
                interactive=True,
                bottom_axis=fch.ChartAxis(labels=axis_labels, label_size=22),
                left_axis=fch.ChartAxis(show_labels=False),
            )

        legend_items: list[ft.Control] = []
        for label, val in buckets:
            pct = (val / total) * 100.0 if total > 0 else 0.0
            legend_items.append(
                ft.Row(
                    [
                        ft.Container(
                            width=10,
                            height=10,
                            border_radius=ft.BorderRadius.all(5),
                            bgcolor=CHART_COLORS[label],
                        ),
                        ft.Text(f"{label}: {format_inr(val, sym)} ({pct:.0f}%)", size=11),
                    ],
                    spacing=4,
                    tight=True,
                )
            )
        self.chart_legend_row.controls = legend_items

    # ------------------------------------------------------------------
    # QUOTE PERSISTENCE, RELOAD & PDF ACTIONS
    # ------------------------------------------------------------------
    def build_quote_record(self) -> tuple[QuoteRecord, CalculationInput, CostBreakdown]:
        bd = self.recalculate(update_ui=False)
        if bd is None or self.last_input is None:
            raise ValueError("Fix invalid calculator inputs before saving or exporting.")

        inp = self.last_input
        business = self.ctrl.get_business_profile()
        qnum = (self.quote_number_tf.value or "").strip()
        if not qnum:
            qnum = self.ctrl.quotes.next_quote_number(business.quote_prefix)
            self.quote_number_tf.value = qnum

        now = datetime.now()
        valid_until = (now + timedelta(days=business.quote_validity_days)).strftime("%Y-%m-%d")

        record = QuoteRecord(
            id=self.active_quote_id,
            quote_number=qnum,
            created_at=now.isoformat(timespec="seconds"),
            updated_at=now.isoformat(timespec="seconds"),
            valid_until=valid_until,
            status=self.status_dd.value or QuoteStatus.DRAFT.value,
            customer_name=(self.customer_name_tf.value or "").strip(),
            customer_company=(self.customer_company_tf.value or "").strip(),
            customer_email=(self.customer_email_tf.value or "").strip(),
            customer_phone=(self.customer_phone_tf.value or "").strip(),
            customer_address=(self.customer_address_tf.value or "").strip(),
            customer_gstin=(self.customer_gstin_tf.value or "").strip(),
            part_name=inp.part_name,
            printer_id=inp.printer_id,
            printer_name=inp.printer_name,
            filament_id=inp.filament_id,
            filament_name=inp.filament_name,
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
            notes=(self.quote_notes_tf.value or "").strip(),
        )
        return record, inp, bd

    def save_current_quote(self) -> QuoteRecord | None:
        try:
            record, _, _ = self.build_quote_record()
            saved = self.ctrl.quotes.save(record)
            self.active_quote_id = saved.id
            self.ctrl.broadcast_data_changed()
            self.ctrl.notify(f"Saved quote {saved.quote_number} ({saved.status}).")
            return saved
        except Exception as ex:
            self.ctrl.notify(f"Could not save quote: {ex}", error=True)
            return None

    def _on_save_quote(self, _e=None) -> None:
        self.save_current_quote()

    async def _on_export_pdf(self, _e=None) -> None:
        try:
            record, inp, bd = self.build_quote_record()
            await self.ctrl.export_pdf_interactive(record, inp, bd)
        except Exception as ex:
            self.ctrl.notify(f"PDF export failed: {ex}", error=True)

    async def _on_share_pdf(self, _e=None) -> None:
        try:
            record, inp, bd = self.build_quote_record()
            await self.ctrl.share_or_print_pdf(record, inp, bd)
        except Exception as ex:
            self.ctrl.notify(f"Share/Print failed: {ex}", error=True)

    def _on_reset_quote(self, _e=None) -> None:
        self.active_quote_id = None
        self.misc_items = []
        self.part_name_tf.value = "Custom 3D Printed Part"
        self.customer_name_tf.value = ""
        self.customer_company_tf.value = ""
        self.customer_email_tf.value = ""
        self.customer_phone_tf.value = ""
        self.customer_address_tf.value = ""
        self.customer_gstin_tf.value = ""
        self.quote_notes_tf.value = ""
        self.status_dd.value = QuoteStatus.DRAFT.value
        self.quantity_tf.value = "1"
        self.bulk_discount_tf.value = "0"
        self.part_weight_tf.value = "85"
        self.purge_weight_tf.value = "15"
        self.print_hours_tf.value = "3"
        self.print_mins_tf.value = "30"
        self.refresh_profiles_and_defaults(apply_defaults=True)
        self.ctrl.notify("Started a fresh quote.")
        try:
            self.ctrl.page.update()
        except Exception:
            pass

    def load_quote(self, quote: QuoteRecord) -> None:
        """Restore a saved QuoteRecord back into every Calculator input field."""
        self._suppress_recalc = True
        try:
            inp = CalculationInput.from_dict(json.loads(quote.inputs_json))
            self.active_quote_id = quote.id
            self.quote_number_tf.value = quote.quote_number
            self.status_dd.value = quote.status
            self.part_name_tf.value = quote.part_name
            self.customer_name_tf.value = quote.customer_name
            self.customer_company_tf.value = quote.customer_company
            self.customer_email_tf.value = quote.customer_email
            self.customer_phone_tf.value = quote.customer_phone
            self.customer_address_tf.value = quote.customer_address
            self.customer_gstin_tf.value = quote.customer_gstin
            self.quote_notes_tf.value = quote.notes

            if inp.printer_id and inp.printer_id in self._printers_map:
                self.printer_dd.value = str(inp.printer_id)
            if inp.filament_id and inp.filament_id in self._filaments_map:
                self.filament_dd.value = str(inp.filament_id)

            self.printer_watts_tf.value = f"{inp.printer_power_watts:g}"
            self.printer_cost_tf.value = f"{inp.printer_purchase_cost:g}"
            self.depreciation_hrs_tf.value = f"{inp.printer_depreciation_hours:g}"
            self.maintenance_hr_tf.value = f"{inp.maintenance_cost_per_hour:g}"
            self.failure_rate_tf.value = f"{inp.failure_rate_percent:g}"
            self.spool_weight_tf.value = f"{inp.spool_weight_grams:g}"
            self.spool_price_tf.value = f"{inp.spool_price:g}"

            self.part_weight_tf.value = f"{inp.part_weight_g:g}"
            self.purge_weight_tf.value = f"{inp.support_purge_weight_g:g}"
            self.print_hours_tf.value = str(inp.print_hours)
            self.print_mins_tf.value = str(inp.print_minutes)

            self.electricity_rate_tf.value = f"{inp.electricity_rate_per_kwh:g}"
            self.setup_mins_tf.value = f"{inp.setup_time_mins:g}"
            self.labor_rate_tf.value = f"{inp.labor_rate_per_hour:g}"
            self.post_proc_mins_tf.value = f"{inp.post_processing_time_mins:g}"
            self.post_proc_rate_tf.value = f"{inp.post_processing_rate_per_hour:g}"
            self.consumables_tf.value = f"{inp.consumables_cost:g}"
            self.packaging_tf.value = f"{inp.packaging_box_cost:g}"
            self.shipping_tf.value = f"{inp.shipping_cost:g}"

            self.misc_items = list(inp.misc_items)
            self.strategy_seg.selected = {inp.pricing_strategy}
            self._sync_profit_bounds(inp.pricing_strategy, inp.profit_percentage)
            self.quantity_tf.value = str(inp.quantity)
            self.bulk_discount_tf.value = f"{inp.bulk_discount_percent:g}"
            self.gst_mode_seg.selected = {inp.gst_mode}
            self.gst_type_seg.selected = {inp.gst_type}
            self.gst_rate_tf.value = f"{inp.gst_rate_percent:g}"
            self.show_breakdown_switch.value = inp.show_breakdown_on_pdf
        finally:
            self._suppress_recalc = False

        self.recalculate(update_ui=True)
        self.ctrl.notify(f"Loaded quote {quote.quote_number} into Calculator.")
