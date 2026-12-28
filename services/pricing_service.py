"""Deterministic 13-step 3D printing cost, profit margin/markup, and Indian GST engine.

Aligned with industry methodologies:
- https://3dprintingcostcalculator.com/
- https://blog.prusa3d.com/3d-printing-price-calculator_38905/
"""

from __future__ import annotations

from models.entities import (
    CalculationInput,
    CostBreakdown,
    GstMode,
    GstType,
    PricingStrategy,
)


def margin_to_markup(margin_percent: float) -> float:
    """Convert gross profit Margin % to Markup % on cost."""
    if margin_percent < 0.0 or margin_percent >= 100.0:
        raise ValueError("Margin percentage must be in the range [0, 100).")
    if margin_percent == 0.0:
        return 0.0
    return (margin_percent / (100.0 - margin_percent)) * 100.0


def markup_to_margin(markup_percent: float) -> float:
    """Convert Markup % on cost to gross profit Margin %."""
    if markup_percent < 0.0:
        raise ValueError("Markup percentage cannot be negative.")
    if markup_percent == 0.0:
        return 0.0
    return (markup_percent / (100.0 + markup_percent)) * 100.0


def format_inr(amount: float, symbol: str = "₹") -> str:
    """Format a currency amount with Indian digit grouping (e.g. ₹1,23,456.78)."""
    negative = amount < 0
    abs_val = abs(amount)
    formatted = f"{abs_val:.2f}"
    integer_part, decimal_part = formatted.split(".")

    if len(integer_part) > 3:
        last_three = integer_part[-3:]
        rest = integer_part[:-3]
        chunks: list[str] = []
        while len(rest) > 2:
            chunks.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            chunks.append(rest)
        grouped = ",".join(reversed(chunks)) + "," + last_three
    else:
        grouped = integer_part

    sign = "-" if negative else ""
    return f"{sign}{symbol}{grouped}.{decimal_part}"


_ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
_TENS = [
    "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety",
]


def _two_digit_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return f"{_TENS[tens]} {_ONES[ones]}".strip()


def _indian_integer_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts: list[str] = []
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1_000)
    hundred, rem = divmod(n, 100)

    if crore:
        parts.append(f"{_indian_integer_words(crore)} Crore")
    if lakh:
        parts.append(f"{_two_digit_words(lakh)} Lakh")
    if thousand:
        parts.append(f"{_two_digit_words(thousand)} Thousand")
    if hundred:
        parts.append(f"{_ONES[hundred]} Hundred")
    if rem:
        if parts:
            parts.append(f"and {_two_digit_words(rem)}")
        else:
            parts.append(_two_digit_words(rem))
    return " ".join(parts)


def number_to_indian_words(amount: float) -> str:
    """Convert an INR amount to Indian numbering words for formal GST quotes."""
    rounded = round(max(0.0, float(amount)), 2)
    rupees = int(rounded)
    paise = int(round((rounded - rupees) * 100))
    rupee_words = f"Rupees {_indian_integer_words(rupees)}"
    if paise > 0:
        return f"{rupee_words} and {_two_digit_words(paise)} Paise Only"
    return f"{rupee_words} Only"


def _validate_inputs(inp: CalculationInput) -> None:
    if inp.spool_weight_grams <= 0:
        raise ValueError("Spool weight must be greater than 0 grams.")
    if inp.printer_depreciation_hours <= 0:
        raise ValueError("Printer depreciation lifespan must be greater than 0 hours.")
    if inp.quantity < 1:
        raise ValueError("Quantity must be at least 1.")
    if inp.bulk_discount_percent < 0 or inp.bulk_discount_percent >= 100:
        raise ValueError("Bulk discount percentage must be in the range [0, 100).")
    if inp.gst_rate_percent < 0:
        raise ValueError("GST rate percentage cannot be negative.")
    if inp.pricing_strategy not in (PricingStrategy.MARGIN.value, PricingStrategy.MARKUP.value):
        raise ValueError(f"Unsupported pricing strategy: {inp.pricing_strategy}")
    if inp.gst_mode not in (GstMode.EXCLUSIVE.value, GstMode.INCLUSIVE.value):
        raise ValueError(f"Unsupported GST mode: {inp.gst_mode}")
    if inp.gst_type not in (GstType.CGST_SGST.value, GstType.IGST.value):
        raise ValueError(f"Unsupported GST type: {inp.gst_type}")
    if inp.profit_percentage < 0:
        raise ValueError("Profit percentage cannot be negative.")
    if inp.pricing_strategy == PricingStrategy.MARGIN.value and inp.profit_percentage >= 100.0:
        raise ValueError("Profit Margin percentage must be strictly less than 100%.")

    non_negative_checks = [
        ("part_weight_g", inp.part_weight_g),
        ("support_purge_weight_g", inp.support_purge_weight_g),
        ("spool_price", inp.spool_price),
        ("print_hours", inp.print_hours),
        ("print_minutes", inp.print_minutes),
        ("printer_purchase_cost", inp.printer_purchase_cost),
        ("printer_power_watts", inp.printer_power_watts),
        ("electricity_rate_per_kwh", inp.electricity_rate_per_kwh),
        ("maintenance_cost_per_hour", inp.maintenance_cost_per_hour),
        ("failure_rate_percent", inp.failure_rate_percent),
        ("setup_time_mins", inp.setup_time_mins),
        ("labor_rate_per_hour", inp.labor_rate_per_hour),
        ("post_processing_time_mins", inp.post_processing_time_mins),
        ("post_processing_rate_per_hour", inp.post_processing_rate_per_hour),
        ("consumables_cost", inp.consumables_cost),
        ("packaging_box_cost", inp.packaging_box_cost),
        ("shipping_cost", inp.shipping_cost),
    ]
    for field_name, val in non_negative_checks:
        if val < 0:
            raise ValueError(f"{field_name} cannot be negative (got {val}).")

    for idx, item in enumerate(inp.misc_items):
        if item.cost < 0:
            raise ValueError(f"Misc cost item #{idx + 1} cannot have a negative cost.")


def calculate_cost_breakdown(inp: CalculationInput) -> CostBreakdown:
    """Execute the full 13-step 3D printing production cost & GST quote calculation."""
    _validate_inputs(inp)

    print_time_hours = float(inp.print_hours) + (float(inp.print_minutes) / 60.0)

    # 1. Material Cost: (Part Weight + Support/Purge/Tower Weight) / Spool Weight * Spool Price
    total_filament_g = float(inp.part_weight_g) + float(inp.support_purge_weight_g)
    material_cost = (total_filament_g / float(inp.spool_weight_grams)) * float(inp.spool_price)

    # 2. Electricity Cost: (Printer Avg Power in kW * Print Time in Hours) * Electricity Rate/kWh
    printer_avg_kw = float(inp.printer_power_watts) / 1000.0
    electricity_cost = (printer_avg_kw * print_time_hours) * float(inp.electricity_rate_per_kwh)

    # 3. Machine Depreciation: (Printer Cost / Lifespan Hours) * Print Time in Hours
    depreciation_cost = (
        float(inp.printer_purchase_cost) / float(inp.printer_depreciation_hours)
    ) * print_time_hours

    # 4. Maintenance Cost: Maintenance Cost per Hour * Print Time in Hours
    maintenance_cost = float(inp.maintenance_cost_per_hour) * print_time_hours

    # 5. Failure Risk Allowance: Subtotal (Material + Energy + Depreciation) * (Failure Rate % / 100)
    risk_base = material_cost + electricity_cost + depreciation_cost
    failure_risk_cost = risk_base * (float(inp.failure_rate_percent) / 100.0)

    # 6. Labor & Setup Cost: (Setup Time in mins / 60) * Labor Rate per Hour
    labor_setup_cost = (float(inp.setup_time_mins) / 60.0) * float(inp.labor_rate_per_hour)

    # 7. Post-Processing Cost: (Post-Processing Time / 60) * Post-Processing Rate + Consumables
    post_processing_cost = (
        (float(inp.post_processing_time_mins) / 60.0) * float(inp.post_processing_rate_per_hour)
    ) + float(inp.consumables_cost)

    # 8. Packaging & Shipping: Box/Bubble Wrap Cost + Shipping Cost
    packaging_shipping_cost = float(inp.packaging_box_cost) + float(inp.shipping_cost)

    # 9. Other Production Costs: Miscellaneous line items (inserts, magnets, assembly, etc.)
    other_production_cost = sum(float(item.cost) for item in inp.misc_items)

    # 10. Base Production Cost: Sum of items 1-9
    unit_base_production_cost = (
        material_cost
        + electricity_cost
        + depreciation_cost
        + maintenance_cost
        + failure_risk_cost
        + labor_setup_cost
        + post_processing_cost
        + packaging_shipping_cost
        + other_production_cost
    )

    # 11. Profit Margin vs Markup
    if inp.pricing_strategy == PricingStrategy.MARGIN.value:
        unit_net_price_before_discount = unit_base_production_cost / (
            1.0 - (float(inp.profit_percentage) / 100.0)
        )
    else:
        unit_net_price_before_discount = unit_base_production_cost * (
            1.0 + (float(inp.profit_percentage) / 100.0)
        )

    # Quantity & Bulk Quantity Discount Multiplier
    qty = int(inp.quantity)
    discount_pct = float(inp.bulk_discount_percent)
    discount_multiplier = 1.0 - (discount_pct / 100.0)

    gross_line_before_discount = unit_net_price_before_discount * qty
    discounted_line_total = (unit_net_price_before_discount * discount_multiplier) * qty
    discount_amount_total = gross_line_before_discount - discounted_line_total

    # 12. GST Calculation (Exclusive vs Inclusive; CGST+SGST vs IGST)
    gst_rate = float(inp.gst_rate_percent)
    if inp.gst_mode == GstMode.EXCLUSIVE.value:
        net_sale_price = round(discounted_line_total, 2)
        unit_net_sale_price = net_sale_price / qty
        total_tax_amount = round(net_sale_price * (gst_rate / 100.0), 2)
        final_quote_price = round(net_sale_price + total_tax_amount, 2)
        unit_final_price = round(final_quote_price / qty, 2)
    else:
        final_quote_price = round(discounted_line_total, 2)
        unit_final_price = round(final_quote_price / qty, 2)
        net_sale_price = round(final_quote_price / (1.0 + gst_rate / 100.0), 2)
        unit_net_sale_price = net_sale_price / qty
        total_tax_amount = round(final_quote_price - net_sale_price, 2)

    if inp.gst_type == GstType.CGST_SGST.value:
        cgst_rate_percent = gst_rate / 2.0
        sgst_rate_percent = gst_rate / 2.0
        igst_rate_percent = 0.0
        cgst_amount = round(total_tax_amount / 2.0, 2)
        sgst_amount = round(total_tax_amount - cgst_amount, 2)
        igst_amount = 0.0
    else:
        cgst_rate_percent = 0.0
        sgst_rate_percent = 0.0
        igst_rate_percent = gst_rate
        cgst_amount = 0.0
        sgst_amount = 0.0
        igst_amount = total_tax_amount

    # Batch totals & realized profit metrics
    batch_base_production_cost = unit_base_production_cost * qty
    total_profit = net_sale_price - batch_base_production_cost
    unit_profit = total_profit / qty
    effective_margin_percent = (
        (total_profit / net_sale_price) * 100.0 if net_sale_price > 0 else 0.0
    )
    effective_markup_percent = (
        (total_profit / batch_base_production_cost) * 100.0
        if batch_base_production_cost > 0
        else 0.0
    )
    is_loss_warning = total_profit < -0.005

    # 5 visual chart buckets (batch totals): Material, Energy, Labor, Overhead, Profit
    chart_material = round(material_cost * qty, 2)
    chart_energy = round(electricity_cost * qty, 2)
    chart_labor = round((labor_setup_cost + post_processing_cost) * qty, 2)
    chart_overhead = round(
        (
            depreciation_cost
            + maintenance_cost
            + failure_risk_cost
            + packaging_shipping_cost
            + other_production_cost
        )
        * qty,
        2,
    )
    chart_profit = round(max(0.0, total_profit), 2)

    return CostBreakdown(
        material_cost=round(material_cost, 2),
        electricity_cost=round(electricity_cost, 2),
        depreciation_cost=round(depreciation_cost, 2),
        maintenance_cost=round(maintenance_cost, 2),
        failure_risk_cost=round(failure_risk_cost, 2),
        labor_setup_cost=round(labor_setup_cost, 2),
        post_processing_cost=round(post_processing_cost, 2),
        packaging_shipping_cost=round(packaging_shipping_cost, 2),
        other_production_cost=round(other_production_cost, 2),
        unit_base_production_cost=round(unit_base_production_cost, 2),
        quantity=qty,
        batch_base_production_cost=round(batch_base_production_cost, 2),
        unit_net_price_before_discount=round(unit_net_price_before_discount, 2),
        bulk_discount_percent=round(discount_pct, 2),
        discount_amount_total=round(discount_amount_total, 2),
        unit_net_sale_price=round(unit_net_sale_price, 2),
        net_sale_price=round(net_sale_price, 2),
        unit_profit=round(unit_profit, 2),
        total_profit=round(total_profit, 2),
        effective_margin_percent=round(effective_margin_percent, 2),
        effective_markup_percent=round(effective_markup_percent, 2),
        is_loss_warning=is_loss_warning,
        gst_mode=inp.gst_mode,
        gst_type=inp.gst_type,
        gst_rate_percent=round(gst_rate, 2),
        cgst_rate_percent=round(cgst_rate_percent, 2),
        sgst_rate_percent=round(sgst_rate_percent, 2),
        igst_rate_percent=round(igst_rate_percent, 2),
        cgst_amount=round(cgst_amount, 2),
        sgst_amount=round(sgst_amount, 2),
        igst_amount=round(igst_amount, 2),
        total_tax_amount=round(total_tax_amount, 2),
        unit_final_price=round(unit_final_price, 2),
        final_quote_price=round(final_quote_price, 2),
        chart_material=chart_material,
        chart_energy=chart_energy,
        chart_labor=chart_labor,
        chart_overhead=chart_overhead,
        chart_profit=chart_profit,
    )
