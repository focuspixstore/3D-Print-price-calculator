"""Core domain models and enumerations for PrintQuote 3D."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class PricingStrategy(str, Enum):
    MARGIN = "margin"
    MARKUP = "markup"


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
    notes: str = ""
    id: int | None = None

    @property
    def display_label(self) -> str:
        return f"{self.brand} — {self.name} ({self.material_type}) • ₹{self.spool_price:,.0f}/{self.spool_weight_grams:.0f}g"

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

    # Energy, labor & post-processing
    electricity_rate_per_kwh: float = 8.50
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
    quantity: int = 1
    bulk_discount_percent: float = 0.0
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
    # Per-unit production costs (Items 1-10)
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

    # Batch & pricing (Items 11 & 13)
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

    # GST metrics (Item 12)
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

    # Final totals (Item 13)
    unit_final_price: float
    final_quote_price: float

    # Chart category totals (batch totals for Material / Energy / Labor / Overhead / Profit)
    chart_material: float
    chart_energy: float
    chart_labor: float
    chart_overhead: float
    chart_profit: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CostBreakdown":
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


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
    customer_address: str
    customer_gstin: str
    part_name: str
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
    id: int | None = None
