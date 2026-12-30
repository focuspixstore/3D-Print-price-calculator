"""Responsive Multi-Job Calculator, Inline Customer Quote Table & Live Cost Breakdown view (Flet 1.2.1)."""

from __future__ import annotations

import copy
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
    ProjectBreakdown,
    ProjectInput,
    QuoteRecord,
    QuoteStatus,
)
from services.pricing_service import (
    calculate_project_breakdown,
    format_inr,
    margin_to_markup,
    margin_to_multiplier,
    markup_to_margin,
    markup_to_multiplier,
    multiplier_to_margin,
    multiplier_to_markup,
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
    """Two-column desktop / single-column mobile multi-job 3D print pricing calculator."""

    def __init__(self, controller: AppController) -> None:
        self.ctrl = controller
        self.active_quote_id: int | None = None
        self.project_jobs: list[CalculationInput] = []
        self.active_job_index: int = 0
        self.misc_items: list[MiscCostItem] = []

        self.chart_mode: str = "pie"       # "pie" or "bar"
        self.summary_mode: str = "inline"  # "inline" (customer table) or "breakup" (internal)
        self._current_strategy: str = PricingStrategy.MARGIN.value

        self.last_project_input: ProjectInput | None = None
        self.last_project_breakdown: ProjectBreakdown | None = None
        # Keep compatibility aliases pointing to active job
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
        # 1. Project Header & Optional Customer Controls
        self.project_name_tf = ft.TextField(
            label="Project / Quote Title",
            value="Custom 3D Print Project",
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
            options=[ft.DropdownOption(key=s.value, text=s.value) for s in QuoteStatus],
            col={"xs": 12, "sm": 6, "md": 3},
        )
        self.preset_dd = ft.Dropdown(
            label="Apply Overhead / Tax Preset to Active Job",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            options=[],
            on_select=self._on_preset_selected,
            col={"xs": 12},
        )

        # Optional Customer Details (Name, Company, Mobile, E-mail, GSTIN, separate Billing & Shipping Address)
        self.customer_name_tf = ft.TextField(
            label="Customer Name (Optional)", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 6}
        )
        self.customer_company_tf = ft.TextField(
            label="Company / Organization (Optional)", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 6}
        )
        self.customer_phone_tf = ft.TextField(
            label="Mobile / Phone (Optional)", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 4}
        )
        self.customer_email_tf = ft.TextField(
            label="E-mail (Optional)", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 4}
        )
        self.customer_gstin_tf = ft.TextField(
            label="GSTIN (Optional)", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12, "sm": 4}
        )
        self.customer_billing_address_tf = ft.TextField(
            label="Billing Address (Optional)",
            multiline=True,
            min_lines=2,
            max_lines=3,
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            col={"xs": 12},
        )
        # Keep compatibility alias
        self.customer_address_tf = self.customer_billing_address_tf

        self.same_shipping_switch = ft.Switch(
            label="Shipping address same as Billing address",
            value=True,
            on_change=self._on_same_shipping_toggle,
            col={"xs": 12},
        )
        self.customer_shipping_address_tf = ft.TextField(
            label="Shipping Address (Separate Delivery Address)",
            multiline=True,
            min_lines=2,
            max_lines=3,
            dense=True,
            visible=False,
            border_radius=ft.BorderRadius.all(10),
            col={"xs": 12},
        )
        self.quote_notes_tf = ft.TextField(
            label="Quote Notes (Optional)", dense=True, border_radius=ft.BorderRadius.all(10), col={"xs": 12}
        )

        # 2. Multi-Job Project List Card Controls
        self.jobs_list_col = ft.Column(spacing=6)
        self.active_job_badge = ft.Text(
            "Editing Job #1", size=12, weight=ft.FontWeight.W_600, color=ft.Colors.PRIMARY
        )

        # 3. Active Job — Material, Filament & Machine/Overhead Controls
        self.part_name_tf = ft.TextField(
            label="Job / Part Name",
            value="Part 1 — Custom 3D Print",
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            on_change=self._on_input_change,
            col={"xs": 12, "md": 6},
        )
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
            "Print Hours", 3, self._on_input_change, suffix_text="h", col={"xs": 6, "md": 3}
        )
        self.print_mins_tf = numeric_field(
            "Print Mins", 30, self._on_input_change, suffix_text="m", col={"xs": 6, "md": 3}
        )

        # Inline configurable printer wattage & spool overrides
        self.printer_watts_tf = numeric_field(
            "Avg Power", 100.0, self._on_input_change, suffix_text="W", col={"xs": 6, "sm": 4}
        )
        self.printer_cost_tf = numeric_field(
            "Printer Cost", 64999.0, self._on_input_change, prefix_text="₹", col={"xs": 6, "sm": 4}
        )
        self.depreciation_hrs_tf = numeric_field(
            "Lifespan", 4000.0, self._on_input_change, suffix_text="hrs", col={"xs": 6, "sm": 4}
        )
        self.maintenance_hr_tf = numeric_field(
            "Maintenance/hr", 15.0, self._on_input_change, prefix_text="₹", col={"xs": 6, "sm": 6}
        )
        self.failure_rate_tf = numeric_field(
            "Failure Rate", 5.0, self._on_input_change, suffix_text="%", col={"xs": 12, "sm": 6}
        )
        self.spool_weight_tf = numeric_field(
            "Spool Weight", 1000.0, self._on_input_change, suffix_text="g", col={"xs": 6, "sm": 3}
        )
        self.spool_price_tf = numeric_field(
            "Spool Price", 2199.0, self._on_input_change, prefix_text="₹", col={"xs": 6, "sm": 3}
        )

        # 4. Energy, Software Overhead, Labor, Post-Processing & Packaging
        self.electricity_rate_tf = numeric_field(
            "Electricity Rate", 8.5, self._on_input_change, prefix_text="₹", suffix_text="/kWh", col={"xs": 6, "sm": 4}
        )
        self.software_hr_tf = numeric_field(
            "Software Overhead/hr", 15.0, self._on_input_change, prefix_text="₹", suffix_text="/hr", col={"xs": 6, "sm": 4}
        )
        self.software_flat_tf = numeric_field(
            "Software / CAD Flat Fee", 0.0, self._on_input_change, prefix_text="₹", col={"xs": 12, "sm": 4}
        )
        self.setup_mins_tf = numeric_field(
            "Setup / Slicing Time", 15.0, self._on_input_change, suffix_text="min", col={"xs": 6, "sm": 4}
        )
        self.labor_rate_tf = numeric_field(
            "Labor Rate", 250.0, self._on_input_change, prefix_text="₹", suffix_text="/hr", col={"xs": 6, "sm": 4}
        )
        self.post_proc_mins_tf = numeric_field(
            "Post-Processing Time", 20.0, self._on_input_change, suffix_text="min", col={"xs": 12, "sm": 4}
        )
        self.post_proc_rate_tf = numeric_field(
            "Post-Proc Rate", 200.0, self._on_input_change, prefix_text="₹", suffix_text="/hr", col={"xs": 6, "sm": 4}
        )
        self.consumables_tf = numeric_field(
            "Consumables (Glue/Paint)", 15.0, self._on_input_change, prefix_text="₹", col={"xs": 6, "sm": 4}
        )
        self.packaging_tf = numeric_field(
            "Box / Bubble Wrap", 30.0, self._on_input_change, prefix_text="₹", col={"xs": 6, "sm": 4}
        )
        self.shipping_tf = numeric_field(
            "Shipping Cost", 80.0, self._on_input_change, prefix_text="₹", col={"xs": 6, "sm": 4}
        )

        # 5. Misc Other Production Costs (Dynamic Line Items per Job)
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

        # 6. Profit (Margin % | Markup % | Multiplier ×), Discounts (% & Direct ₹) & GST
        self.strategy_seg = ft.SegmentedButton(
            selected={PricingStrategy.MARGIN.value},
            allow_empty_selection=False,
            allow_multiple_selection=False,
            on_change=self._on_strategy_change,
            segments=[
                ft.Segment(value=PricingStrategy.MARGIN.value, label=ft.Text("Margin %")),
                ft.Segment(value=PricingStrategy.MARKUP.value, label=ft.Text("Markup %")),
                ft.Segment(value=PricingStrategy.MULTIPLIER.value, label=ft.Text("Multiplier ×")),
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
            "Profit Margin", 40.0, self._on_profit_text_change, suffix_text="%", col={"xs": 5, "sm": 4}
        )
        self.multiplier_chips = ft.Row(
            [
                ft.Chip(label=ft.Text(f"{m:g}×"), on_click=lambda _e, mult=m: self._set_multiplier(mult))
                for m in (1.5, 2.0, 2.5, 3.0, 4.0)
            ],
            wrap=True,
            spacing=6,
            visible=False,
        )
        self.profit_equiv_text = ft.Text(
            "Markup: 66.7% • Multiplier: 1.67×", size=12, color=ft.Colors.ON_SURFACE_VARIANT
        )

        # Job Quantity & Per-Job Discounts (% + Direct ₹)
        self.quantity_tf = numeric_field(
            "Job Quantity", 1, self._on_input_change, suffix_text="pcs", col={"xs": 12, "sm": 4}
        )
        self.bulk_discount_tf = numeric_field(
            "Job Discount (%)", 0.0, self._on_input_change, suffix_text="%", col={"xs": 6, "sm": 4}
        )
        self.direct_discount_tf = numeric_field(
            "Job Direct Discount (₹)", 0.0, self._on_input_change, prefix_text="₹", col={"xs": 6, "sm": 4}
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

        # Project-level Discounts (% + Direct ₹)
        self.project_discount_pct_tf = numeric_field(
            "Project Discount (%)", 0.0, self._on_input_change, suffix_text="%", col={"xs": 6}
        )
        self.project_direct_discount_tf = numeric_field(
            "Project Direct Discount (₹)", 0.0, self._on_input_change, prefix_text="₹", col={"xs": 6}
        )

        # GST Controls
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
        self.hide_breakup_switch = ft.Switch(
            label="Hide detailed breakup for customers (Inline Item Table only on PDF/Excel/JSON)",
            value=True,
            on_change=self._on_hide_breakup_toggle,
        )
        # Keep backward-compatible attribute reference
        self.show_breakdown_switch = ft.Switch(value=False, visible=False)

        # 7. Right / Sticky Summary Panel Controls
        self.kpi_final_total = ft.Text("₹0.00", size=30, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE)
        self.kpi_unit_price = ft.Text("1 job • 1 unit", size=13, color=ft.Colors.WHITE_70)
        self.kpi_net_price = ft.Text("₹0.00", size=15, weight=ft.FontWeight.W_600)
        self.kpi_tax_total = ft.Text("₹0.00", size=15, weight=ft.FontWeight.W_600)
        self.kpi_profit = ft.Text("₹0.00 (0.0%)", size=15, weight=ft.FontWeight.W_600, color=ft.Colors.GREEN_600)
        self.profit_kpi_box = ft.Container(
            col={"xs": 4},
            padding=ft.Padding.all(10),
            border_radius=ft.BorderRadius.all(10),
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            content=ft.Column(
                [ft.Text("Est. Profit", size=11, color=ft.Colors.ON_SURFACE_VARIANT), self.kpi_profit],
                spacing=2,
            ),
        )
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

        # Inline Item Table (Customer) vs Detailed Breakup (Internal) Toggle
        self.summary_mode_seg = ft.SegmentedButton(
            selected={"inline"},
            allow_empty_selection=False,
            allow_multiple_selection=False,
            on_change=self._on_summary_mode_change,
            segments=[
                ft.Segment(value="inline", label=ft.Text("Inline Item Table"), icon=ft.Icon(ft.Icons.TABLE_ROWS_OUTLINED)),
                ft.Segment(value="breakup", label=ft.Text("Detailed Breakup"), icon=ft.Icon(ft.Icons.ANALYTICS_OUTLINED)),
            ],
        )

        self.inline_table_host = ft.Column(spacing=8)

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
        self.chart_host = ft.Container(height=205, alignment=ft.Alignment.CENTER)
        self.chart_legend_row = ft.Row(wrap=True, spacing=10, run_spacing=6)

        # Detailed Internal Breakup value texts
        self.val_material = ft.Text("₹0.00", size=13)
        self.val_energy = ft.Text("₹0.00", size=13)
        self.val_depreciation = ft.Text("₹0.00", size=13)
        self.val_maintenance = ft.Text("₹0.00", size=13)
        self.val_software = ft.Text("₹0.00", size=13)
        self.val_failure = ft.Text("₹0.00", size=13)
        self.val_labor = ft.Text("₹0.00", size=13)
        self.val_post_proc = ft.Text("₹0.00", size=13)
        self.val_packaging = ft.Text("₹0.00", size=13)
        self.val_misc = ft.Text("₹0.00", size=13)
        self.val_base_total = ft.Text("₹0.00", size=14, weight=ft.FontWeight.BOLD)
        self.val_profit_summary = ft.Text("₹0.00", size=13, color=ft.Colors.GREEN_600)

        # Shared Commercial & GST Totals (visible in BOTH inline & detailed modes)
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

        self.detailed_breakup_section = ft.Column(
            visible=False,
            spacing=8,
            controls=[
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
                ft.Divider(height=6, color=ft.Colors.OUTLINE_VARIANT),
                breakdown_row("1. Material (Part + Support/Purge)", self.val_material),
                breakdown_row("2. Electricity Consumption", self.val_energy),
                breakdown_row("3. Machine Depreciation", self.val_depreciation),
                breakdown_row("4. Printer Maintenance", self.val_maintenance),
                breakdown_row("5. Software Overhead (CAD / Slicer)", self.val_software),
                breakdown_row("6. Failure Risk Allowance", self.val_failure),
                breakdown_row("7. Labor & Setup", self.val_labor),
                breakdown_row("8. Post-Processing & Consumables", self.val_post_proc),
                breakdown_row("9. Packaging & Shipping", self.val_packaging),
                breakdown_row("10. Misc / Hardware Items", self.val_misc),
                ft.Divider(height=6, color=ft.Colors.OUTLINE_VARIANT),
                breakdown_row("Total Base Production Cost", self.val_base_total, bold=True),
                breakdown_row("Realized Profit (Margin / Multiplier)", self.val_profit_summary),
            ],
        )

        # Assemble Left Panel Cards
        customer_tile = ft.ExpansionTile(
            title=ft.Text("Optional Customer Details (Name, Billing/Shipping Address, Mobile, GSTIN)", size=13, weight=ft.FontWeight.W_600),
            subtitle=ft.Text("Leave blank for quick estimates, or enter separate billing & shipping addresses", size=11),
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
                            self.customer_billing_address_tf,
                            self.same_shipping_switch,
                            self.customer_shipping_address_tf,
                            self.quote_notes_tf,
                        ],
                        spacing=10,
                        run_spacing=10,
                    ),
                )
            ],
        )

        project_card = section_card(
            "Project & Optional Customer Info",
            ft.Icons.DESCRIPTION_OUTLINED,
            ft.Column(
                [
                    ft.ResponsiveRow(
                        [self.project_name_tf, self.quote_number_tf, self.status_dd, self.preset_dd],
                        spacing=10,
                        run_spacing=10,
                    ),
                    customer_tile,
                ],
                spacing=6,
            ),
            trailing=ft.TextButton(
                content="New Project",
                icon=ft.Icons.REFRESH_ROUNDED,
                on_click=self._on_reset_quote,
            ),
        )

        jobs_card = section_card(
            "Project Jobs / Multi-Part Line Items",
            ft.Icons.LAYERS_OUTLINED,
            ft.Column([self.jobs_list_col], spacing=8),
            subtitle="Add multiple 3D print jobs inside the same project and click any job to edit",
            trailing=ft.Row(
                [
                    ft.OutlinedButton(
                        content="Duplicate",
                        icon=ft.Icons.COPY_ALL_OUTLINED,
                        on_click=self._on_duplicate_active_job,
                    ),
                    ft.FilledButton(
                        content="Add Job",
                        icon=ft.Icons.ADD,
                        on_click=self._on_add_job,
                    ),
                ],
                spacing=6,
            ),
        )

        self.material_card = section_card(
            "Active Job — Material & Filament Cost",
            ft.Icons.DONUT_LARGE_OUTLINED,
            ft.Column(
                [
                    ft.ResponsiveRow([self.part_name_tf, self.filament_dd], spacing=10, run_spacing=10),
                    ft.Row([self.filament_swatch, self.filament_meta_text], spacing=8),
                    ft.ResponsiveRow(
                        [
                            self.part_weight_tf,
                            self.purge_weight_tf,
                            self.spool_weight_tf,
                            self.spool_price_tf,
                        ],
                        spacing=10,
                        run_spacing=10,
                    ),
                ],
                spacing=10,
            ),
            subtitle="Part weight, support/purge waste, filament profile & spool pricing",
            trailing=self.active_job_badge,
            illustration_src="illustrations/material_filament.png",
        )

        self.overhead_card = section_card(
            "Machine, Energy & Overhead Pricing",
            ft.Icons.PRECISION_MANUFACTURING_OUTLINED,
            ft.Column(
                [
                    ft.ResponsiveRow(
                        [self.printer_dd, self.print_hours_tf, self.print_mins_tf],
                        spacing=10,
                        run_spacing=10,
                    ),
                    ft.ResponsiveRow(
                        [
                            self.electricity_rate_tf,
                            self.software_hr_tf,
                            self.software_flat_tf,
                        ],
                        spacing=10,
                        run_spacing=10,
                    ),
                    ft.Text(
                        "Machine Wear & Failure Risk Overrides (Editable per job)",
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
                        ],
                        spacing=10,
                        run_spacing=10,
                    ),
                ],
                spacing=10,
            ),
            subtitle="Print time, electricity consumption, depreciation, maintenance, failure risk & software overhead",
            illustration_src="illustrations/overhead_pricing.png",
        )

        self.labor_card = section_card(
            "Labor, Tooling & Post-Processing",
            ft.Icons.BUILD_CIRCLE_OUTLINED,
            ft.ResponsiveRow(
                [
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
            subtitle="Setup/slicing prep, support removal, finishing labor, consumables & packaging",
            illustration_src="illustrations/tooling_processing.png",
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
            "Profit (Margin / Markup / Multiplier), Discounts & GST",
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
                    self.multiplier_chips,
                    ft.Divider(height=8, color=ft.Colors.OUTLINE_VARIANT),
                    ft.Text("Active Job Quantity & Discounts (% and Direct ₹)", size=12, weight=ft.FontWeight.W_600),
                    ft.ResponsiveRow(
                        [
                            self.quantity_tf,
                            self.bulk_discount_tf,
                            self.direct_discount_tf,
                        ],
                        spacing=10,
                        run_spacing=8,
                    ),
                    self.discount_chips,
                    ft.Divider(height=8, color=ft.Colors.OUTLINE_VARIANT),
                    ft.Text("Project-Wide Discounts & GST", size=12, weight=ft.FontWeight.W_600),
                    ft.ResponsiveRow(
                        [self.project_discount_pct_tf, self.project_direct_discount_tf],
                        spacing=10,
                        run_spacing=8,
                    ),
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
                    self.hide_breakup_switch,
                ],
                spacing=10,
            ),
        )

        left_panel = ft.Column(
            [
                project_card,
                jobs_card,
                self.material_card,
                self.overhead_card,
                self.labor_card,
                misc_card,
                pricing_card,
            ],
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
                    ft.Text("FINAL PROJECT QUOTE (INCL. TAX)", size=11, color=ft.Colors.WHITE_70, weight=ft.FontWeight.W_600),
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
                        [ft.Text("Taxable Net", size=11, color=ft.Colors.ON_SURFACE_VARIANT), self.kpi_net_price],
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
                self.profit_kpi_box,
            ],
            spacing=8,
            run_spacing=8,
        )

        tax_and_totals_block = ft.Column(
            [
                breakdown_row("Total Discounts (% + Direct ₹)", self.val_discount),
                breakdown_row("Taxable Subtotal (Before Tax)", self.val_net_sale, bold=True),
                ft.Row([self.val_tax_line_1_label, self.val_tax_line_1], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                self.tax_row_2,
                ft.Divider(height=10, thickness=1.5, color=ft.Colors.PRIMARY),
                breakdown_row("Grand Total Payable", self.val_grand_total, bold=True, highlight_color=ft.Colors.PRIMARY),
            ],
            spacing=5,
        )

        action_buttons = ft.ResponsiveRow(
            [
                ft.FilledButton(
                    content="Save Quote",
                    icon=ft.Icons.SAVE_ROUNDED,
                    on_click=self._on_save_quote,
                    col={"xs": 12, "sm": 6},
                ),
                ft.FilledButton(
                    content="Export PDF",
                    icon=ft.Icons.PICTURE_AS_PDF_ROUNDED,
                    bgcolor=ft.Colors.BLUE_700,
                    color=ft.Colors.WHITE,
                    on_click=self._on_export_pdf,
                    col={"xs": 6, "sm": 6},
                ),
                ft.OutlinedButton(
                    content="Export Excel",
                    icon=ft.Icons.TABLE_CHART_OUTLINED,
                    on_click=self._on_export_excel,
                    col={"xs": 6, "sm": 4},
                ),
                ft.OutlinedButton(
                    content="Export JSON",
                    icon=ft.Icons.DATA_OBJECT_ROUNDED,
                    on_click=self._on_export_json,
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

        self.summary_card = section_card(
            "Final Quote Summary & Customer Inline Table",
            ft.Icons.RECEIPT_LONG_OUTLINED,
            ft.Column(
                [
                    hero_banner,
                    kpi_strip,
                    self.loss_warning_banner,
                    self.error_banner,
                    ft.Container(content=self.summary_mode_seg, alignment=ft.Alignment.CENTER),
                    self.inline_table_host,
                    self.detailed_breakup_section,
                    ft.Divider(height=8, color=ft.Colors.OUTLINE_VARIANT),
                    tax_and_totals_block,
                    ft.Divider(height=8, color=ft.Colors.OUTLINE_VARIANT),
                    action_buttons,
                ],
                spacing=10,
            ),
            illustration_src="illustrations/final_summary.png",
            illustration_height=155,
        )

        right_panel = ft.Column([self.summary_card], spacing=12, col={"xs": 12, "lg": 5})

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
    # DATA REFRESH, DEFAULTS & MULTI-JOB MANAGEMENT
    # ------------------------------------------------------------------
    def _create_default_job(self, job_number: int = 1) -> CalculationInput:
        settings = self.ctrl.settings.get_all()
        printers = list(self._printers_map.values())
        filaments = list(self._filaments_map.values())
        default_p = next((p for p in printers if p.is_default), printers[0] if printers else None)
        default_f = next((f for f in filaments if f.is_default), filaments[0] if filaments else None)

        strategy = settings.get("default_pricing_strategy", PricingStrategy.MARGIN.value)
        margin_val = safe_float(settings.get("default_margin_percent", "40.0"), 40.0)
        mult_val = safe_float(settings.get("default_profit_multiplier", "1.67"), 1.67)

        return CalculationInput(
            printer_id=default_p.id if default_p else None,
            printer_name=default_p.name if default_p else "Bambu Lab P2S",
            printer_purchase_cost=default_p.purchase_cost if default_p else 64999.0,
            printer_power_watts=default_p.power_consumption_watts if default_p else 100.0,
            printer_depreciation_hours=default_p.depreciation_hours if default_p else 4000.0,
            maintenance_cost_per_hour=default_p.maintenance_cost_per_hour if default_p else 15.0,
            failure_rate_percent=default_p.failure_rate_percent if default_p else 5.0,
            filament_id=default_f.id if default_f else None,
            filament_name=f"{default_f.brand} — {default_f.name}" if default_f else "Bambu Lab — PLA Basic",
            spool_weight_grams=default_f.spool_weight_grams if default_f else 1000.0,
            spool_price=default_f.spool_price if default_f else 2199.0,
            part_name=f"Part {job_number} — Custom 3D Print",
            part_weight_g=85.0,
            support_purge_weight_g=15.0,
            print_hours=3,
            print_minutes=30,
            electricity_rate_per_kwh=safe_float(settings.get("electricity_rate_per_kwh", "8.50"), 8.50),
            software_overhead_per_hour=safe_float(settings.get("software_overhead_per_hour", "15.00"), 15.00),
            software_overhead_flat=safe_float(settings.get("software_overhead_flat", "0.00"), 0.00),
            setup_time_mins=15.0,
            labor_rate_per_hour=safe_float(settings.get("labor_rate_per_hour", "250.00"), 250.00),
            post_processing_time_mins=20.0,
            post_processing_rate_per_hour=safe_float(settings.get("post_processing_rate_per_hour", "200.00"), 200.00),
            consumables_cost=15.0,
            packaging_box_cost=safe_float(settings.get("default_packaging_cost", "30.00"), 30.00),
            shipping_cost=safe_float(settings.get("default_shipping_cost", "80.00"), 80.00),
            pricing_strategy=strategy,
            profit_percentage=margin_val,
            profit_multiplier=mult_val,
            quantity=1,
            bulk_discount_percent=0.0,
            direct_discount_amount=0.0,
            gst_mode=settings.get("default_gst_mode", GstMode.EXCLUSIVE.value),
            gst_type=settings.get("default_gst_type", GstType.CGST_SGST.value),
            gst_rate_percent=safe_float(settings.get("default_gst_rate", "18.0"), 18.0),
            show_breakdown_on_pdf=False,
        )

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
                    text=f"{'★ ' if pr.is_default else ''}{pr.name} (₹{pr.electricity_rate_per_kwh:g}/kWh • SW ₹{pr.software_overhead_per_hour:g}/hr • {pr.default_gst_rate:g}% GST)",
                )
                for pr in presets
            ]

            if apply_defaults or not self.project_jobs:
                settings = self.ctrl.settings.get_all()
                prefix = settings.get("quote_prefix", "QT")
                self.quote_number_tf.value = self.ctrl.quotes.next_quote_number(prefix)
                self.gst_rate_tf.value = settings.get("default_gst_rate", "18.0")
                self.gst_mode_seg.selected = {settings.get("default_gst_mode", GstMode.EXCLUSIVE.value)}
                self.gst_type_seg.selected = {settings.get("default_gst_type", GstType.CGST_SGST.value)}
                self.project_discount_pct_tf.value = "0"
                self.project_direct_discount_tf.value = "0"

                self.project_jobs = [self._create_default_job(1)]
                self.active_job_index = 0
                self._populate_form_from_job(self.project_jobs[0])
            else:
                if self.printer_dd.value and safe_int(self.printer_dd.value, -1) not in self._printers_map and printers:
                    self.printer_dd.value = str(printers[0].id)
                if self.filament_dd.value and safe_int(self.filament_dd.value, -1) not in self._filaments_map and filaments:
                    self.filament_dd.value = str(filaments[0].id)
        finally:
            self._suppress_recalc = False

        self.recalculate(update_ui=False)

    def apply_default_profile(self, kind: str) -> None:
        """Sync the active unsaved Calculator job when the user changes a default profile."""
        if self.active_quote_id is not None:
            return
        self._suppress_recalc = True
        changed = False
        try:
            if kind == "printer":
                default_p = next((p for p in self._printers_map.values() if p.is_default), None)
                if default_p is not None and default_p.id is not None:
                    self.printer_dd.value = str(default_p.id)
                    self._apply_printer_fields(default_p)
                    changed = True
            elif kind == "filament":
                default_f = next((f for f in self._filaments_map.values() if f.is_default), None)
                if default_f is not None and default_f.id is not None:
                    self.filament_dd.value = str(default_f.id)
                    self._apply_filament_fields(default_f)
                    changed = True
            elif kind == "preset":
                default_pr = next((pr for pr in self._presets_map.values() if pr.is_default), None)
                if default_pr is not None and default_pr.id is not None:
                    self.preset_dd.value = str(default_pr.id)
                    self.electricity_rate_tf.value = f"{default_pr.electricity_rate_per_kwh:g}"
                    self.software_hr_tf.value = f"{default_pr.software_overhead_per_hour:g}"
                    self.labor_rate_tf.value = f"{default_pr.labor_rate_per_hour:g}"
                    self.post_proc_rate_tf.value = f"{default_pr.post_processing_rate_per_hour:g}"
                    self.gst_rate_tf.value = f"{default_pr.default_gst_rate:g}"
                    self.gst_type_seg.selected = {default_pr.default_gst_type}
                    self._current_strategy = PricingStrategy.MARGIN.value
                    self.strategy_seg.selected = {PricingStrategy.MARGIN.value}
                    self._sync_profit_bounds(PricingStrategy.MARGIN.value, default_pr.default_margin_percent)
                    changed = True
        finally:
            self._suppress_recalc = False
        if changed:
            self.recalculate(update_ui=True)

    def _populate_form_from_job(self, job: CalculationInput) -> None:
        self.part_name_tf.value = job.part_name
        if job.printer_id and job.printer_id in self._printers_map:
            self.printer_dd.value = str(job.printer_id)
        if job.filament_id and job.filament_id in self._filaments_map:
            self.filament_dd.value = str(job.filament_id)
            self._update_filament_banner(self._filaments_map[job.filament_id])

        self.printer_watts_tf.value = f"{job.printer_power_watts:g}"
        self.printer_cost_tf.value = f"{job.printer_purchase_cost:g}"
        self.depreciation_hrs_tf.value = f"{job.printer_depreciation_hours:g}"
        self.maintenance_hr_tf.value = f"{job.maintenance_cost_per_hour:g}"
        self.failure_rate_tf.value = f"{job.failure_rate_percent:g}"
        self.spool_weight_tf.value = f"{job.spool_weight_grams:g}"
        self.spool_price_tf.value = f"{job.spool_price:g}"

        self.part_weight_tf.value = f"{job.part_weight_g:g}"
        self.purge_weight_tf.value = f"{job.support_purge_weight_g:g}"
        self.print_hours_tf.value = str(job.print_hours)
        self.print_mins_tf.value = str(job.print_minutes)

        self.electricity_rate_tf.value = f"{job.electricity_rate_per_kwh:g}"
        self.software_hr_tf.value = f"{job.software_overhead_per_hour:g}"
        self.software_flat_tf.value = f"{job.software_overhead_flat:g}"
        self.setup_mins_tf.value = f"{job.setup_time_mins:g}"
        self.labor_rate_tf.value = f"{job.labor_rate_per_hour:g}"
        self.post_proc_mins_tf.value = f"{job.post_processing_time_mins:g}"
        self.post_proc_rate_tf.value = f"{job.post_processing_rate_per_hour:g}"
        self.consumables_tf.value = f"{job.consumables_cost:g}"
        self.packaging_tf.value = f"{job.packaging_box_cost:g}"
        self.shipping_tf.value = f"{job.shipping_cost:g}"

        self.misc_items = list(job.misc_items)
        self._current_strategy = job.pricing_strategy
        self.strategy_seg.selected = {job.pricing_strategy}
        display_val = (
            job.profit_multiplier
            if job.pricing_strategy == PricingStrategy.MULTIPLIER.value
            else job.profit_percentage
        )
        self._sync_profit_bounds(job.pricing_strategy, display_val)

        self.quantity_tf.value = str(job.quantity)
        self.bulk_discount_tf.value = f"{job.bulk_discount_percent:g}"
        self.direct_discount_tf.value = f"{job.direct_discount_amount:g}"
        self.active_job_badge.value = f"Editing Job #{self.active_job_index + 1} of {len(self.project_jobs)}"

    def _apply_printer_fields(self, p: PrinterProfile) -> None:
        self.printer_watts_tf.value = f"{p.power_consumption_watts:g}"
        self.printer_cost_tf.value = f"{p.purchase_cost:g}"
        self.depreciation_hrs_tf.value = f"{p.depreciation_hours:g}"
        self.maintenance_hr_tf.value = f"{p.maintenance_cost_per_hour:g}"
        self.failure_rate_tf.value = f"{p.failure_rate_percent:g}"

    def _update_filament_banner(self, f: FilamentProfile) -> None:
        self.filament_swatch.bgcolor = f.color_hex or "#1E88E5"
        self.filament_meta_text.value = (
            f"{f.brand} {f.name} ({f.material_type}) • ₹{f.price_per_gram:.2f}/g • "
            f"Nozzle {f.nozzle_temp}°C / Bed {f.bed_temp}°C • {f.density_g_cm3:.2f} g/cm³"
        )

    def _apply_filament_fields(self, f: FilamentProfile) -> None:
        self.spool_weight_tf.value = f"{f.spool_weight_grams:g}"
        self.spool_price_tf.value = f"{f.spool_price:g}"
        self._update_filament_banner(f)

    def _sync_profit_bounds(self, strategy: str, val: float) -> None:
        if strategy == PricingStrategy.MARGIN.value:
            self.profit_slider.min = 0
            self.profit_slider.max = 90
            self.profit_slider.divisions = 90
            self.profit_slider.label = "{value}%"
            self.profit_pct_tf.label = "Profit Margin"
            self.profit_pct_tf.suffix = "%"
            self.multiplier_chips.visible = False
            clamped = max(0.0, min(90.0, val))
            self.profit_pct_tf.value = f"{val:.1f}".rstrip("0").rstrip(".")
        elif strategy == PricingStrategy.MULTIPLIER.value:
            self.profit_slider.min = 1.0
            self.profit_slider.max = 5.0
            self.profit_slider.divisions = 80
            self.profit_slider.label = "{value}×"
            self.profit_pct_tf.label = "Cost Multiplier"
            self.profit_pct_tf.suffix = "×"
            self.multiplier_chips.visible = True
            clamped = max(1.0, min(5.0, val))
            self.profit_pct_tf.value = f"{val:.2f}".rstrip("0").rstrip(".")
        else:
            self.profit_slider.min = 0
            self.profit_slider.max = 300
            self.profit_slider.divisions = 150
            self.profit_slider.label = "{value}%"
            self.profit_pct_tf.label = "Profit Markup"
            self.profit_pct_tf.suffix = "%"
            self.multiplier_chips.visible = False
            clamped = max(0.0, min(300.0, val))
            self.profit_pct_tf.value = f"{val:.1f}".rstrip("0").rstrip(".")
        self.profit_slider.value = clamped

    # ------------------------------------------------------------------
    # MULTI-JOB ACTIONS
    # ------------------------------------------------------------------
    def _sync_active_job_from_form(self) -> CalculationInput:
        inp = self.collect_input()
        if not self.project_jobs:
            self.project_jobs = [inp]
            self.active_job_index = 0
        else:
            self.active_job_index = max(0, min(self.active_job_index, len(self.project_jobs) - 1))
            self.project_jobs[self.active_job_index] = inp
        return inp

    def add_job_to_project(self, job: CalculationInput | None = None) -> int:
        self._sync_active_job_from_form()
        new_job = job or self._create_default_job(len(self.project_jobs) + 1)
        self.project_jobs.append(new_job)
        self.active_job_index = len(self.project_jobs) - 1
        self._suppress_recalc = True
        try:
            self._populate_form_from_job(new_job)
        finally:
            self._suppress_recalc = False
        self.recalculate(update_ui=True)
        self.ctrl.notify(f"Added Job #{self.active_job_index + 1} to project.")
        return self.active_job_index

    def _on_add_job(self, _e=None) -> None:
        self.add_job_to_project()

    def _on_duplicate_active_job(self, _e=None) -> None:
        current = self._sync_active_job_from_form()
        cloned = copy.deepcopy(current)
        cloned.part_name = f"{current.part_name} (Copy)"
        self.add_job_to_project(cloned)

    def select_job(self, index: int) -> None:
        if not (0 <= index < len(self.project_jobs)):
            return
        self._sync_active_job_from_form()
        self.active_job_index = index
        self._suppress_recalc = True
        try:
            self._populate_form_from_job(self.project_jobs[index])
        finally:
            self._suppress_recalc = False
        self.recalculate(update_ui=True)

    def remove_job(self, index: int) -> None:
        if len(self.project_jobs) <= 1:
            self.ctrl.notify("A project must contain at least one job.", error=True)
            return
        self._sync_active_job_from_form()
        if 0 <= index < len(self.project_jobs):
            self.project_jobs.pop(index)
            self.active_job_index = min(self.active_job_index, len(self.project_jobs) - 1)
            self._suppress_recalc = True
            try:
                self._populate_form_from_job(self.project_jobs[self.active_job_index])
            finally:
                self._suppress_recalc = False
            self.recalculate(update_ui=True)
            self.ctrl.notify("Removed job from project.")

    # ------------------------------------------------------------------
    # EVENT HANDLERS
    # ------------------------------------------------------------------
    def _selected_value(self, seg: ft.SegmentedButton, fallback: str) -> str:
        if seg.selected:
            return str(next(iter(seg.selected)))
        return fallback

    def _on_same_shipping_toggle(self, _e=None) -> None:
        self.customer_shipping_address_tf.visible = not bool(self.same_shipping_switch.value)
        try:
            self.ctrl.page.update()
        except Exception:
            pass

    def _on_hide_breakup_toggle(self, _e=None) -> None:
        hide = bool(self.hide_breakup_switch.value)
        self.show_breakdown_switch.value = not hide
        # Also mirror into the on-screen summary mode for instant visual confirmation
        self.summary_mode = "inline" if hide else "breakup"
        self.summary_mode_seg.selected = {self.summary_mode}
        self._apply_summary_visibility()
        self.recalculate()

    def _on_summary_mode_change(self, _e=None) -> None:
        self.summary_mode = self._selected_value(self.summary_mode_seg, "inline")
        self._apply_summary_visibility()
        try:
            self.ctrl.page.update()
        except Exception:
            pass

    def _apply_summary_visibility(self) -> None:
        is_inline = self.summary_mode == "inline"
        self.inline_table_host.visible = is_inline
        self.detailed_breakup_section.visible = not is_inline
        self.profit_kpi_box.visible = not is_inline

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
            self.software_hr_tf.value = f"{preset.software_overhead_per_hour:g}"
            self.labor_rate_tf.value = f"{preset.labor_rate_per_hour:g}"
            self.post_proc_rate_tf.value = f"{preset.post_processing_rate_per_hour:g}"
            self.gst_rate_tf.value = f"{preset.default_gst_rate:g}"
            self.gst_type_seg.selected = {preset.default_gst_type}
            self._current_strategy = PricingStrategy.MARGIN.value
            self.strategy_seg.selected = {PricingStrategy.MARGIN.value}
            self._sync_profit_bounds(PricingStrategy.MARGIN.value, preset.default_margin_percent)
        finally:
            self._suppress_recalc = False
        self.ctrl.notify(f"Applied preset: {preset.name}")
        self.recalculate()

    def _on_strategy_change(self, _e=None) -> None:
        old_strategy = self._current_strategy
        new_strategy = self._selected_value(self.strategy_seg, PricingStrategy.MARGIN.value)
        current_val = safe_float(self.profit_pct_tf.value, 40.0)

        # Convert current value seamlessly into the new strategy so quoted price stays smooth
        try:
            # Step 1: normalize to multiplier
            if old_strategy == PricingStrategy.MARGIN.value:
                mult = margin_to_multiplier(max(0.0, min(95.0, current_val)))
            elif old_strategy == PricingStrategy.MARKUP.value:
                mult = markup_to_multiplier(max(0.0, current_val))
            else:
                mult = max(0.01, current_val)

            # Step 2: project into new strategy
            if new_strategy == PricingStrategy.MARGIN.value:
                converted = max(0.0, min(90.0, multiplier_to_margin(mult)))
            elif new_strategy == PricingStrategy.MARKUP.value:
                converted = max(0.0, multiplier_to_markup(mult))
            else:
                converted = max(1.0, mult)
        except ValueError:
            converted = 1.67 if new_strategy == PricingStrategy.MULTIPLIER.value else 40.0

        self._current_strategy = new_strategy
        self._sync_profit_bounds(new_strategy, round(converted, 2))
        self.recalculate()

    def _on_slider_change(self, e) -> None:
        val = float(e.control.value)
        if self._current_strategy == PricingStrategy.MULTIPLIER.value:
            self.profit_pct_tf.value = f"{val:.2f}".rstrip("0").rstrip(".")
        else:
            self.profit_pct_tf.value = f"{val:g}"
        self.recalculate()

    def _on_profit_text_change(self, _e=None) -> None:
        val = safe_float(self.profit_pct_tf.value, 0.0)
        self.profit_slider.value = max(self.profit_slider.min, min(self.profit_slider.max, val))
        self.recalculate()

    def _set_multiplier(self, mult: float) -> None:
        self._current_strategy = PricingStrategy.MULTIPLIER.value
        self.strategy_seg.selected = {PricingStrategy.MULTIPLIER.value}
        self._sync_profit_bounds(PricingStrategy.MULTIPLIER.value, mult)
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
                    "No extra hardware/misc items added for this job.",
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

        strategy = self._selected_value(self.strategy_seg, PricingStrategy.MARGIN.value)
        raw_profit = safe_float(self.profit_pct_tf.value, 40.0)
        if strategy == PricingStrategy.MULTIPLIER.value:
            profit_mult = raw_profit
            profit_pct = max(0.0, multiplier_to_margin(raw_profit)) if raw_profit > 0 else 0.0
        else:
            profit_pct = raw_profit
            if strategy == PricingStrategy.MARGIN.value and 0 <= raw_profit < 100:
                profit_mult = margin_to_multiplier(raw_profit)
            elif strategy == PricingStrategy.MARKUP.value and raw_profit >= 0:
                profit_mult = markup_to_multiplier(raw_profit)
            else:
                profit_mult = 1.0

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
            part_name=(self.part_name_tf.value or f"Part {self.active_job_index + 1}").strip(),
            part_weight_g=safe_float(self.part_weight_tf.value, 0.0),
            support_purge_weight_g=safe_float(self.purge_weight_tf.value, 0.0),
            print_hours=max(0, safe_int(self.print_hours_tf.value, 0)),
            print_minutes=max(0, safe_int(self.print_mins_tf.value, 0)),
            electricity_rate_per_kwh=safe_float(self.electricity_rate_tf.value, 8.5),
            software_overhead_per_hour=safe_float(self.software_hr_tf.value, 0.0),
            software_overhead_flat=safe_float(self.software_flat_tf.value, 0.0),
            setup_time_mins=safe_float(self.setup_mins_tf.value, 0.0),
            labor_rate_per_hour=safe_float(self.labor_rate_tf.value, 250.0),
            post_processing_time_mins=safe_float(self.post_proc_mins_tf.value, 0.0),
            post_processing_rate_per_hour=safe_float(self.post_proc_rate_tf.value, 200.0),
            consumables_cost=safe_float(self.consumables_tf.value, 0.0),
            packaging_box_cost=safe_float(self.packaging_tf.value, 0.0),
            shipping_cost=safe_float(self.shipping_tf.value, 0.0),
            misc_items=list(self.misc_items),
            pricing_strategy=strategy,
            profit_percentage=profit_pct,
            profit_multiplier=profit_mult,
            quantity=max(1, safe_int(self.quantity_tf.value, 1)),
            bulk_discount_percent=safe_float(self.bulk_discount_tf.value, 0.0),
            direct_discount_amount=safe_float(self.direct_discount_tf.value, 0.0),
            gst_mode=self._selected_value(self.gst_mode_seg, GstMode.EXCLUSIVE.value),
            gst_type=self._selected_value(self.gst_type_seg, GstType.CGST_SGST.value),
            gst_rate_percent=safe_float(self.gst_rate_tf.value, 18.0),
            show_breakdown_on_pdf=not bool(self.hide_breakup_switch.value),
        )

    def collect_project_input(self) -> ProjectInput:
        self._sync_active_job_from_form()
        return ProjectInput(
            project_name=(self.project_name_tf.value or "Custom 3D Print Project").strip(),
            jobs=list(self.project_jobs),
            project_discount_percent=safe_float(self.project_discount_pct_tf.value, 0.0),
            project_direct_discount=safe_float(self.project_direct_discount_tf.value, 0.0),
            gst_mode=self._selected_value(self.gst_mode_seg, GstMode.EXCLUSIVE.value),
            gst_type=self._selected_value(self.gst_type_seg, GstType.CGST_SGST.value),
            gst_rate_percent=safe_float(self.gst_rate_tf.value, 18.0),
            hide_detailed_breakup=bool(self.hide_breakup_switch.value),
        )

    def recalculate(self, update_ui: bool = True) -> CostBreakdown | None:
        self._render_misc_items()
        self._apply_summary_visibility()
        proj_in = self.collect_project_input()
        active_job = proj_in.jobs[self.active_job_index]

        # Live equivalence indicator across Margin %, Markup %, and Multiplier ×
        try:
            if active_job.pricing_strategy == PricingStrategy.MARGIN.value:
                mk = margin_to_markup(active_job.profit_percentage)
                ml = margin_to_multiplier(active_job.profit_percentage)
                self.profit_equiv_text.value = f"Markup: {mk:.1f}% • Multiplier: {ml:.2f}×"
            elif active_job.pricing_strategy == PricingStrategy.MULTIPLIER.value:
                mg = multiplier_to_margin(active_job.profit_multiplier) if active_job.profit_multiplier > 0 else 0.0
                mk = multiplier_to_markup(active_job.profit_multiplier)
                self.profit_equiv_text.value = f"Margin: {mg:.1f}% • Markup: {mk:.1f}%"
            else:
                mg = markup_to_margin(active_job.profit_percentage)
                ml = markup_to_multiplier(active_job.profit_percentage)
                self.profit_equiv_text.value = f"Margin: {mg:.1f}% • Multiplier: {ml:.2f}×"
        except ValueError:
            self.profit_equiv_text.value = "Margin must be < 100%"

        try:
            pbd = calculate_project_breakdown(proj_in)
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

        self.last_project_input = proj_in
        self.last_project_breakdown = pbd
        self.last_input = active_job
        self.last_breakdown = pbd.job_breakdowns[self.active_job_index]

        sym = self.ctrl.get_business_profile().currency_symbol

        # Render multi-job selector list
        self._render_jobs_list(proj_in, pbd, sym)

        # Render customer-facing Inline Item Table
        self._render_inline_table(proj_in, pbd, sym)

        # Hero KPI & Totals
        self.kpi_final_total.value = format_inr(pbd.final_quote_price, sym)
        if pbd.total_jobs_count == 1 and pbd.total_units_count > 0:
            unit_final = pbd.final_quote_price / pbd.total_units_count
            self.kpi_unit_price.value = f"{format_inr(unit_final, sym)} / unit  •  1 job • Qty: {pbd.total_units_count}"
        else:
            self.kpi_unit_price.value = f"{pbd.total_jobs_count} jobs in project  •  {pbd.total_units_count} total units"

        self.kpi_net_price.value = format_inr(pbd.net_sale_price, sym)
        self.kpi_tax_total.value = format_inr(pbd.total_tax_amount, sym)
        self.kpi_profit.value = f"{format_inr(pbd.total_profit, sym)} ({pbd.effective_margin_percent:.1f}%)"
        self.kpi_profit.color = ft.Colors.ERROR if pbd.is_loss_warning else ft.Colors.GREEN_600
        self.loss_warning_banner.visible = pbd.is_loss_warning

        # Detailed internal breakup rows (Project totals)
        self.val_material.value = format_inr(pbd.total_material_cost, sym)
        self.val_energy.value = format_inr(pbd.total_electricity_cost, sym)
        self.val_depreciation.value = format_inr(pbd.total_depreciation_cost, sym)
        self.val_maintenance.value = format_inr(pbd.total_maintenance_cost, sym)
        self.val_software.value = format_inr(pbd.total_software_overhead_cost, sym)
        self.val_failure.value = format_inr(pbd.total_failure_risk_cost, sym)
        self.val_labor.value = format_inr(pbd.total_labor_setup_cost, sym)
        self.val_post_proc.value = format_inr(pbd.total_post_processing_cost, sym)
        self.val_packaging.value = format_inr(pbd.total_packaging_shipping_cost, sym)
        self.val_misc.value = format_inr(pbd.total_other_production_cost, sym)
        self.val_base_total.value = format_inr(pbd.total_base_production_cost, sym)
        self.val_profit_summary.value = (
            f"{format_inr(pbd.total_profit, sym)} ({pbd.effective_margin_percent:.1f}% • {pbd.effective_multiplier:.2f}×)"
        )
        self.val_profit_summary.color = ft.Colors.ERROR if pbd.is_loss_warning else ft.Colors.GREEN_600

        # Shared Discounts & GST
        self.val_discount.value = f"-{format_inr(pbd.total_discount_amount, sym)}"
        self.val_net_sale.value = format_inr(pbd.net_sale_price, sym)
        if pbd.gst_type == GstType.CGST_SGST.value:
            self.val_tax_line_1_label.value = f"CGST ({pbd.cgst_rate_percent:g}%)"
            self.val_tax_line_1.value = format_inr(pbd.cgst_amount, sym)
            self.val_tax_line_2_label.value = f"SGST ({pbd.sgst_rate_percent:g}%)"
            self.val_tax_line_2.value = format_inr(pbd.sgst_amount, sym)
            self.tax_row_2.visible = True
        else:
            self.val_tax_line_1_label.value = f"IGST ({pbd.igst_rate_percent:g}%)"
            self.val_tax_line_1.value = format_inr(pbd.igst_amount, sym)
            self.tax_row_2.visible = False
        self.val_grand_total.value = format_inr(pbd.final_quote_price, sym)

        self._update_chart(pbd, sym)
        self.active_job_badge.value = f"Editing Job #{self.active_job_index + 1} of {len(self.project_jobs)}"

        if update_ui:
            try:
                self.ctrl.page.update()
            except Exception:
                pass
        return self.last_breakdown

    def _render_jobs_list(self, proj_in: ProjectInput, pbd: ProjectBreakdown, sym: str) -> None:
        rows: list[ft.Control] = []
        for idx, (job_in, jb) in enumerate(zip(proj_in.jobs, pbd.job_breakdowns)):
            is_active = idx == self.active_job_index
            line_amt = (
                jb.net_sale_price
                if pbd.gst_mode == GstMode.EXCLUSIVE.value
                else jb.final_quote_price
            )
            subtitle = (
                f"{job_in.printer_name} • {job_in.filament_name} • "
                f"Qty: {jb.quantity} • {job_in.part_weight_g + job_in.support_purge_weight_g:g}g • "
                f"{job_in.print_hours}h {job_in.print_minutes:02d}m"
            )
            rows.append(
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                    border_radius=ft.BorderRadius.all(10),
                    border=ft.Border.all(
                        1.8 if is_active else 1,
                        ft.Colors.PRIMARY if is_active else ft.Colors.OUTLINE_VARIANT,
                    ),
                    bgcolor=(
                        ft.Colors.with_opacity(0.10, ft.Colors.PRIMARY)
                        if is_active
                        else ft.Colors.SURFACE_CONTAINER_LOW
                    ),
                    on_click=lambda _e, i=idx: self.select_job(i),
                    content=ft.Row(
                        [
                            ft.Container(
                                width=24,
                                height=24,
                                border_radius=ft.BorderRadius.all(12),
                                bgcolor=ft.Colors.PRIMARY if is_active else ft.Colors.SURFACE_CONTAINER_HIGHEST,
                                alignment=ft.Alignment.CENTER,
                                content=ft.Text(
                                    str(idx + 1),
                                    size=11,
                                    weight=ft.FontWeight.BOLD,
                                    color=ft.Colors.ON_PRIMARY if is_active else ft.Colors.ON_SURFACE,
                                ),
                            ),
                            ft.Column(
                                [
                                    ft.Text(
                                        job_in.part_name,
                                        size=13,
                                        weight=ft.FontWeight.W_600,
                                    ),
                                    ft.Text(subtitle, size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                                ],
                                spacing=1,
                                expand=True,
                            ),
                            ft.Text(format_inr(line_amt, sym), size=13, weight=ft.FontWeight.BOLD),
                            ft.IconButton(
                                icon=ft.Icons.DELETE_OUTLINE,
                                icon_size=18,
                                icon_color=ft.Colors.ERROR,
                                tooltip="Remove Job",
                                disabled=len(proj_in.jobs) <= 1,
                                on_click=lambda _e, i=idx: self.remove_job(i),
                            ),
                        ],
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )
        self.jobs_list_col.controls = rows

    def _render_inline_table(self, proj_in: ProjectInput, pbd: ProjectBreakdown, sym: str) -> None:
        """Render clean customer-facing Inline Item Table (hides internal costs & profit)."""
        table_rows: list[ft.DataRow] = []
        for idx, (job_in, jb) in enumerate(zip(proj_in.jobs, pbd.job_breakdowns), start=1):
            unit_rate = (
                jb.unit_net_sale_price
                if pbd.gst_mode == GstMode.EXCLUSIVE.value
                else jb.unit_final_price
            )
            line_total = (
                jb.net_sale_price
                if pbd.gst_mode == GstMode.EXCLUSIVE.value
                else jb.final_quote_price
            )
            table_rows.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Text(str(idx), size=12)),
                        ft.DataCell(
                            ft.Column(
                                [
                                    ft.Text(job_in.part_name, size=12, weight=ft.FontWeight.W_600),
                                    ft.Text(job_in.filament_name, size=10, color=ft.Colors.ON_SURFACE_VARIANT),
                                ],
                                spacing=1,
                                tight=True,
                            )
                        ),
                        ft.DataCell(ft.Text(str(jb.quantity), size=12)),
                        ft.DataCell(ft.Text(format_inr(unit_rate, sym), size=12)),
                        ft.DataCell(ft.Text(format_inr(line_total, sym), size=12, weight=ft.FontWeight.W_600)),
                    ]
                )
            )

        data_table = ft.DataTable(
            column_spacing=12,
            heading_row_height=34,
            data_row_min_height=40,
            columns=[
                ft.DataColumn(ft.Text("#", size=11, weight=ft.FontWeight.BOLD)),
                ft.DataColumn(ft.Text("Item", size=11, weight=ft.FontWeight.BOLD)),
                ft.DataColumn(ft.Text("Qty", size=11, weight=ft.FontWeight.BOLD), numeric=True),
                ft.DataColumn(ft.Text("Rate", size=11, weight=ft.FontWeight.BOLD), numeric=True),
                ft.DataColumn(ft.Text("Amount", size=11, weight=ft.FontWeight.BOLD), numeric=True),
            ],
            rows=table_rows,
        )

        self.inline_table_host.controls = [
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                border_radius=ft.BorderRadius.all(8),
                bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.TEAL),
                content=ft.Row(
                    [
                        ft.Icon(ft.Icons.VISIBILITY_OFF_OUTLINED, size=15, color=ft.Colors.PRIMARY),
                        ft.Text(
                            "Customer-safe Inline Item Table (internal costs & margins hidden)",
                            size=11,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                            expand=True,
                        ),
                    ],
                    spacing=6,
                ),
            ),
            ft.Row([data_table], scroll=ft.ScrollMode.AUTO),
        ]

    def _update_chart(self, pbd: ProjectBreakdown, sym: str) -> None:
        buckets = [
            ("Material", pbd.chart_material),
            ("Energy", pbd.chart_energy),
            ("Labor", pbd.chart_labor),
            ("Overhead", pbd.chart_overhead),
            ("Profit", pbd.chart_profit),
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
                        radius=56,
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
                center_space_radius=34,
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
    # QUOTE PERSISTENCE, RELOAD & EXPORT ACTIONS
    # ------------------------------------------------------------------
    def build_quote_record(self) -> tuple[QuoteRecord, ProjectInput, ProjectBreakdown]:
        self.recalculate(update_ui=False)
        if self.last_project_input is None or self.last_project_breakdown is None:
            raise ValueError("Fix invalid calculator inputs before saving or exporting.")

        proj_in = self.last_project_input
        pbd = self.last_project_breakdown
        first_job = proj_in.jobs[0]
        business = self.ctrl.get_business_profile()

        qnum = (self.quote_number_tf.value or "").strip()
        if not qnum:
            qnum = self.ctrl.quotes.next_quote_number(business.quote_prefix)
            self.quote_number_tf.value = qnum

        now = datetime.now()
        valid_until = (now + timedelta(days=business.quote_validity_days)).strftime("%Y-%m-%d")

        billing_addr = (self.customer_billing_address_tf.value or "").strip()
        shipping_addr = (
            billing_addr
            if bool(self.same_shipping_switch.value)
            else (self.customer_shipping_address_tf.value or "").strip()
        )

        title = proj_in.project_name if pbd.total_jobs_count > 1 else first_job.part_name
        printer_summary = (
            first_job.printer_name
            if pbd.total_jobs_count == 1
            else f"{first_job.printer_name} (+{pbd.total_jobs_count - 1} more)"
        )
        filament_summary = (
            first_job.filament_name
            if pbd.total_jobs_count == 1
            else f"{pbd.total_jobs_count} jobs / mixed materials"
        )
        unit_final = (
            round(pbd.final_quote_price / pbd.total_units_count, 2)
            if pbd.total_units_count > 0
            else pbd.final_quote_price
        )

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
            customer_address=billing_addr,
            customer_shipping_address=shipping_addr,
            customer_gstin=(self.customer_gstin_tf.value or "").strip(),
            part_name=title,
            printer_id=first_job.printer_id,
            printer_name=printer_summary,
            filament_id=first_job.filament_id,
            filament_name=filament_summary,
            quantity=pbd.total_units_count,
            job_count=pbd.total_jobs_count,
            bulk_discount_percent=pbd.project_discount_percent or first_job.bulk_discount_percent,
            direct_discount_amount=pbd.project_direct_discount_amount + sum(
                jb.direct_discount_amount for jb in pbd.job_breakdowns
            ),
            inputs_json=json.dumps(proj_in.to_dict()),
            breakdown_json=json.dumps(pbd.to_dict()),
            base_production_cost=pbd.total_base_production_cost,
            net_sale_price=pbd.net_sale_price,
            gst_rate_percent=pbd.gst_rate_percent,
            gst_type=pbd.gst_type,
            gst_mode=pbd.gst_mode,
            cgst_amount=pbd.cgst_amount,
            sgst_amount=pbd.sgst_amount,
            igst_amount=pbd.igst_amount,
            total_tax_amount=pbd.total_tax_amount,
            unit_final_price=unit_final,
            final_quote_price=pbd.final_quote_price,
            notes=(self.quote_notes_tf.value or "").strip(),
        )
        return record, proj_in, pbd

    def save_current_quote(self) -> QuoteRecord | None:
        try:
            record, _, _ = self.build_quote_record()
            saved = self.ctrl.quotes.save(record)
            self.active_quote_id = saved.id
            self.ctrl.broadcast_data_changed()
            self.ctrl.notify(f"Saved quote {saved.quote_number} ({saved.job_count} job(s)).")
            return saved
        except Exception as ex:
            self.ctrl.notify(f"Could not save quote: {ex}", error=True)
            return None

    def _on_save_quote(self, _e=None) -> None:
        self.save_current_quote()

    async def _on_export_pdf(self, _e=None) -> None:
        try:
            record, proj_in, pbd = self.build_quote_record()
            await self.ctrl.export_pdf_interactive(record, proj_in, pbd)
        except Exception as ex:
            self.ctrl.notify(f"PDF export failed: {ex}", error=True)

    async def _on_export_excel(self, _e=None) -> None:
        try:
            record, proj_in, pbd = self.build_quote_record()
            await self.ctrl.export_excel_interactive(record, proj_in, pbd)
        except Exception as ex:
            self.ctrl.notify(f"Excel export failed: {ex}", error=True)

    async def _on_export_json(self, _e=None) -> None:
        try:
            record, proj_in, pbd = self.build_quote_record()
            await self.ctrl.export_json_interactive(record, proj_in, pbd)
        except Exception as ex:
            self.ctrl.notify(f"JSON export failed: {ex}", error=True)

    async def _on_share_pdf(self, _e=None) -> None:
        try:
            record, proj_in, pbd = self.build_quote_record()
            await self.ctrl.share_or_print_pdf(record, proj_in, pbd)
        except Exception as ex:
            self.ctrl.notify(f"Share/Print failed: {ex}", error=True)

    def _on_reset_quote(self, _e=None) -> None:
        self.active_quote_id = None
        self.misc_items = []
        self.project_name_tf.value = "Custom 3D Print Project"
        self.customer_name_tf.value = ""
        self.customer_company_tf.value = ""
        self.customer_email_tf.value = ""
        self.customer_phone_tf.value = ""
        self.customer_billing_address_tf.value = ""
        self.customer_shipping_address_tf.value = ""
        self.same_shipping_switch.value = True
        self.customer_shipping_address_tf.visible = False
        self.customer_gstin_tf.value = ""
        self.quote_notes_tf.value = ""
        self.status_dd.value = QuoteStatus.DRAFT.value
        self.hide_breakup_switch.value = True
        self.summary_mode = "inline"
        self.summary_mode_seg.selected = {"inline"}
        self.refresh_profiles_and_defaults(apply_defaults=True)
        self.ctrl.notify("Started a fresh multi-job project.")
        try:
            self.ctrl.page.update()
        except Exception:
            pass

    def load_quote(self, quote: QuoteRecord) -> None:
        """Restore a saved QuoteRecord (v1 single-job or v2 multi-job) into the Calculator."""
        self._suppress_recalc = True
        try:
            proj_in = ProjectInput.from_dict(json.loads(quote.inputs_json))
            self.active_quote_id = quote.id
            self.quote_number_tf.value = quote.quote_number
            self.status_dd.value = quote.status
            self.project_name_tf.value = proj_in.project_name or quote.part_name

            self.customer_name_tf.value = quote.customer_name
            self.customer_company_tf.value = quote.customer_company
            self.customer_email_tf.value = quote.customer_email
            self.customer_phone_tf.value = quote.customer_phone
            self.customer_billing_address_tf.value = quote.customer_address
            separate_ship = bool(
                quote.customer_shipping_address
                and quote.customer_shipping_address.strip() != quote.customer_address.strip()
            )
            self.same_shipping_switch.value = not separate_ship
            self.customer_shipping_address_tf.visible = separate_ship
            self.customer_shipping_address_tf.value = quote.customer_shipping_address
            self.customer_gstin_tf.value = quote.customer_gstin
            self.quote_notes_tf.value = quote.notes

            self.project_discount_pct_tf.value = f"{proj_in.project_discount_percent:g}"
            self.project_direct_discount_tf.value = f"{proj_in.project_direct_discount:g}"
            self.gst_mode_seg.selected = {proj_in.gst_mode}
            self.gst_type_seg.selected = {proj_in.gst_type}
            self.gst_rate_tf.value = f"{proj_in.gst_rate_percent:g}"
            self.hide_breakup_switch.value = proj_in.hide_detailed_breakup
            self.summary_mode = "inline" if proj_in.hide_detailed_breakup else "breakup"
            self.summary_mode_seg.selected = {self.summary_mode}

            self.project_jobs = proj_in.jobs if proj_in.jobs else [self._create_default_job(1)]
            self.active_job_index = 0
            self._populate_form_from_job(self.project_jobs[0])
        finally:
            self._suppress_recalc = False

        self.recalculate(update_ui=True)
        self.ctrl.notify(f"Loaded quote {quote.quote_number} ({len(self.project_jobs)} job(s)).")
