"""Core domain models and enumerations for PrintQuote 3D."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class PricingStrategy(str, Enum):
    MARGIN = "margin"
    MARKUP = "markup"
    MULTIPLIER = "multiplier"


class GstMode(str, Enum):
    EXCLUSIVE = "exclusive"
    INCLUSIVE = "inclusive"


class GstType(str, Enum):
    CGST_SGST = "cgst_sgst"
    IGST = "igst"


class QuoteStatus(str, Enum):
    DRAFT = "Draft"
    SENT = "Sent"
    APPROVED = "Approved"


@dataclass
class PrinterProfile:
    name: str
    brand: str
    purchase_cost: float
    power_consumption_watts: float
    depreciation_hours: float = 4000.0
    maintenance_cost_per_hour: float = 15.0
    failure_rate_percent: float = 5.0
    is_default: bool = False
    peak_power_watts: float = 1000.0
    notes: str = ""
    id: int | None = None

    @property
    def display_label(self) -> str:
        prefix = "★ " if self.is_default else ""
        return f"{prefix}{self.name} ({self.brand}) • {self.power_consumption_watts:.0f}W"


@dataclass
class FilamentProfile:
    brand: str
    material_type: str
    name: str
    spool_weight_grams: float = 1000.0
    spool_price: float = 1500.0
    density_g_cm3: float = 1.24
    bed_temp: int = 60
    nozzle_temp: int = 215
    color_hex: str = "#1E88E5"
    is_default: bool = False
    notes: str = ""
    id: int | None = None

    @property
    def display_label(self) -> str:
        prefix = "★ " if self.is_default else ""
        return f"{prefix}{self.brand} — {self.name} ({self.material_type}) • ₹{self.spool_price:,.0f}/{self.spool_weight_grams:.0f}g"

    @property
    def price_per_gram(self) -> float:
        if self.spool_weight_grams <= 0:
            return 0.0
        return self.spool_price / self.spool_weight_grams


@dataclass
class OverheadPreset:
    name: str
    electricity_rate_per_kwh: float = 8.50
    labor_rate_per_hour: float = 250.0
    post_processing_rate_per_hour: float = 200.0
    software_overhead_per_hour: float = 15.0
    default_gst_rate: float = 18.0
    default_gst_type: str = GstType.CGST_SGST.value
    default_margin_percent: float = 40.0
    is_default: bool = False
    notes: str = ""
    id: int | None = None


@dataclass
class BusinessProfile:
    company_name: str = "Precision 3D Labs"
    company_address: str = "Bengaluru, Karnataka, India"
    company_gstin: str = "29AAAAA0000A1Z5"
    company_email: str = "quotes@precision3dlabs.in"
    company_phone: str = "+91 98765 43210"
    company_logo_path: str = ""
    quote_prefix: str = "QT"
    quote_validity_days: int = 15
    terms_and_conditions: str = (
        "1. 50% advance payment required to initiate production.\n"
        "2. Standard FDM dimensional tolerance is ±0.2 mm or ±0.2%, whichever is greater.\n"
        "3. Quote valid for the period stated above; dispatch timeline begins after file approval."
    )
    currency_symbol: str = "₹"


@dataclass
class MiscCostItem:
    description: str
    cost: float

    def to_dict(self) -> dict[str, Any]:
        return {"description": self.description, "cost": float(self.cost)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MiscCostItem":
        return cls(
            description=str(data.get("description", "")),
            cost=float(data.get("cost", 0.0)),
        )


@dataclass
class CalculationInput:
    # Printer parameters
    printer_id: int | None = None
    printer_name: str = "Bambu Lab P2S"
    printer_purchase_cost: float = 64999.0
    printer_power_watts: float = 100.0
    printer_depreciation_hours: float = 4000.0
    maintenance_cost_per_hour: float = 15.0
    failure_rate_percent: float = 5.0

    # Filament parameters
    filament_id: int | None = None
    filament_name: str = "Bambu Lab — PLA Basic"
    spool_weight_grams: float = 1000.0
    spool_price: float = 2199.0

    # Job parameters
    part_name: str = "Custom 3D Printed Part"
    part_weight_g: float = 85.0
    support_purge_weight_g: float = 15.0
    print_hours: int = 3
    print_minutes: int = 30

    # Energy, software overhead, labor & post-processing
    electricity_rate_per_kwh: float = 8.50
    software_overhead_per_hour: float = 0.0
    software_overhead_flat: float = 0.0
    setup_time_mins: float = 15.0
    labor_rate_per_hour: float = 250.0
    post_processing_time_mins: float = 20.0
    post_processing_rate_per_hour: float = 200.0
    consumables_cost: float = 15.0

    # Logistics & misc
    packaging_box_cost: float = 30.0
    shipping_cost: float = 80.0
    misc_items: list[MiscCostItem] = field(default_factory=list)

    # Commercial & GST controls
    pricing_strategy: str = PricingStrategy.MARGIN.value
    profit_percentage: float = 40.0
    profit_multiplier: float = 1.67
    quantity: int = 1
    bulk_discount_percent: float = 0.0
    direct_discount_amount: float = 0.0
    gst_mode: str = GstMode.EXCLUSIVE.value
    gst_type: str = GstType.CGST_SGST.value
    gst_rate_percent: float = 18.0
    show_breakdown_on_pdf: bool = False

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["misc_items"] = [item.to_dict() for item in self.misc_items]
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CalculationInput":
        raw = dict(data)
        misc_raw = raw.pop("misc_items", []) or []
        misc_items = [
            item if isinstance(item, MiscCostItem) else MiscCostItem.from_dict(item)
            for item in misc_raw
        ]
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        return cls(**filtered, misc_items=misc_items)


@dataclass
class CostBreakdown:
    # Per-unit production costs
    material_cost: float
    electricity_cost: float
    depreciation_cost: float
    maintenance_cost: float
    failure_risk_cost: float
    labor_setup_cost: float
    post_processing_cost: float
    packaging_shipping_cost: float
    other_production_cost: float
    unit_base_production_cost: float

    # Batch & pricing
    quantity: int
    batch_base_production_cost: float
    unit_net_price_before_discount: float
    bulk_discount_percent: float
    discount_amount_total: float
    unit_net_sale_price: float
    net_sale_price: float

    # Profit metrics
    unit_profit: float
    total_profit: float
    effective_margin_percent: float
    effective_markup_percent: float
    is_loss_warning: bool

    # GST metrics
    gst_mode: str
    gst_type: str
    gst_rate_percent: float
    cgst_rate_percent: float
    sgst_rate_percent: float
    igst_rate_percent: float
    cgst_amount: float
    sgst_amount: float
    igst_amount: float
    total_tax_amount: float

    # Final totals
    unit_final_price: float
    final_quote_price: float

    # Chart category totals (batch totals for Material / Energy / Labor / Overhead / Profit)
    chart_material: float
    chart_energy: float
    chart_labor: float
    chart_overhead: float
    chart_profit: float

    # Extended fields (software overhead, direct Rs. discount, multiplier)
    software_overhead_cost: float = 0.0
    percent_discount_amount: float = 0.0
    direct_discount_amount: float = 0.0
    effective_multiplier: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CostBreakdown":
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


@dataclass
class ProjectInput:
    """Multi-job project container holding one or more 3D print jobs plus project-level commercials."""

    project_name: str = "3D Print Project"
    jobs: list[CalculationInput] = field(default_factory=list)
    project_discount_percent: float = 0.0
    project_direct_discount: float = 0.0
    gst_mode: str = GstMode.EXCLUSIVE.value
    gst_type: str = GstType.CGST_SGST.value
    gst_rate_percent: float = 18.0
    hide_detailed_breakup: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 2,
            "project_name": self.project_name,
            "jobs": [job.to_dict() for job in self.jobs],
            "project_discount_percent": float(self.project_discount_percent),
            "project_direct_discount": float(self.project_direct_discount),
            "gst_mode": self.gst_mode,
            "gst_type": self.gst_type,
            "gst_rate_percent": float(self.gst_rate_percent),
            "hide_detailed_breakup": bool(self.hide_detailed_breakup),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProjectInput":
        """Parse either a v2 multi-job ProjectInput dict or a legacy v1 single-job CalculationInput dict."""
        if "jobs" in data and isinstance(data["jobs"], list):
            jobs = [
                j if isinstance(j, CalculationInput) else CalculationInput.from_dict(j)
                for j in data["jobs"]
            ]
            return cls(
                project_name=str(data.get("project_name", "3D Print Project")),
                jobs=jobs,
                project_discount_percent=float(data.get("project_discount_percent", 0.0)),
                project_direct_discount=float(data.get("project_direct_discount", 0.0)),
                gst_mode=str(data.get("gst_mode", GstMode.EXCLUSIVE.value)),
                gst_type=str(data.get("gst_type", GstType.CGST_SGST.value)),
                gst_rate_percent=float(data.get("gst_rate_percent", 18.0)),
                hide_detailed_breakup=bool(data.get("hide_detailed_breakup", True)),
            )
        # Backward compatibility with v1 single-job serialized quotes
        single = CalculationInput.from_dict(data)
        return cls(
            project_name=single.part_name or "3D Print Project",
            jobs=[single],
            project_discount_percent=0.0,
            project_direct_discount=0.0,
            gst_mode=single.gst_mode,
            gst_type=single.gst_type,
            gst_rate_percent=single.gst_rate_percent,
            hide_detailed_breakup=not single.show_breakdown_on_pdf,
        )


@dataclass
class ProjectBreakdown:
    """Aggregated cost, discount, profit, and GST breakdown across all jobs in a project."""

    job_breakdowns: list[CostBreakdown]
    total_jobs_count: int
    total_units_count: int

    # Aggregated production costs across all jobs (batch totals)
    total_material_cost: float
    total_electricity_cost: float
    total_depreciation_cost: float
    total_maintenance_cost: float
    total_software_overhead_cost: float
    total_failure_risk_cost: float
    total_labor_setup_cost: float
    total_post_processing_cost: float
    total_packaging_shipping_cost: float
    total_other_production_cost: float
    total_base_production_cost: float

    # Pricing & discounts
    jobs_gross_subtotal: float
    job_level_discount_total: float
    project_discount_percent: float
    project_percent_discount_amount: float
    project_direct_discount_amount: float
    total_discount_amount: float
    net_sale_price: float

    # Profit metrics
    total_profit: float
    effective_margin_percent: float
    effective_markup_percent: float
    effective_multiplier: float
    is_loss_warning: bool

    # GST breakdown
    gst_mode: str
    gst_type: str
    gst_rate_percent: float
    cgst_rate_percent: float
    sgst_rate_percent: float
    igst_rate_percent: float
    cgst_amount: float
    sgst_amount: float
    igst_amount: float
    total_tax_amount: float

    # Grand total
    final_quote_price: float

    # Chart buckets
    chart_material: float
    chart_energy: float
    chart_labor: float
    chart_overhead: float
    chart_profit: float

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["job_breakdowns"] = [jb.to_dict() for jb in self.job_breakdowns]
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProjectBreakdown":
        raw = dict(data)
        jb_raw = raw.pop("job_breakdowns", []) or []
        job_breakdowns = [
            jb if isinstance(jb, CostBreakdown) else CostBreakdown.from_dict(jb)
            for jb in jb_raw
        ]
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        return cls(**filtered, job_breakdowns=job_breakdowns)


@dataclass
class QuoteRecord:
    quote_number: str
    created_at: str
    updated_at: str
    valid_until: str
    status: str
    customer_name: str
    customer_company: str
    customer_email: str
    customer_phone: str
    customer_address: str  # Billing Address
    customer_gstin: str
    part_name: str         # Project / Primary Part Name
    printer_id: int | None
    printer_name: str
    filament_id: int | None
    filament_name: str
    quantity: int
    bulk_discount_percent: float
    inputs_json: str
    breakdown_json: str
    base_production_cost: float
    net_sale_price: float
    gst_rate_percent: float
    gst_type: str
    gst_mode: str
    cgst_amount: float
    sgst_amount: float
    igst_amount: float
    total_tax_amount: float
    unit_final_price: float
    final_quote_price: float
    notes: str = ""
    customer_shipping_address: str = ""
    direct_discount_amount: float = 0.0
    job_count: int = 1
    id: int | None = None

    @property
    def customer_billing_address(self) -> str:
        return self.customer_address
