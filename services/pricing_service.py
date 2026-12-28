"""Deterministic 3D printing cost, software overhead, Margin/Markup/Multiplier,
direct Rs. & percentage discounts, multi-job project aggregation, and Indian GST engine.

Aligned with industry methodologies:
- https://3dprintingcostcalculator.com/
- https://blog.prusa3d.com/3d-printing-price-calculator_38905/
"""

from __future__ import annotations

from dataclasses import replace

from models.entities import (
    CalculationInput,
    CostBreakdown,
    GstMode,
    GstType,
    PricingStrategy,
    ProjectBreakdown,
    ProjectInput,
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


def margin_to_multiplier(margin_percent: float) -> float:
    """Convert gross profit Margin % to cost Multiplier (e.g., 50% margin -> 2.0x)."""
    if margin_percent < 0.0 or margin_percent >= 100.0:
        raise ValueError("Margin percentage must be in the range [0, 100).")
    return 1.0 / (1.0 - (margin_percent / 100.0))


def markup_to_multiplier(markup_percent: float) -> float:
    """Convert Markup % to cost Multiplier (e.g., 100% markup -> 2.0x)."""
    if markup_percent < 0.0:
        raise ValueError("Markup percentage cannot be negative.")
    return 1.0 + (markup_percent / 100.0)


def multiplier_to_margin(multiplier: float) -> float:
    """Convert cost Multiplier (e.g., 2.0x) to gross profit Margin % (50%)."""
    if multiplier <= 0.0:
        raise ValueError("Profit multiplier must be greater than 0.")
    return (1.0 - (1.0 / multiplier)) * 100.0


def multiplier_to_markup(multiplier: float) -> float:
    """Convert cost Multiplier (e.g., 2.0x) to Markup % (100%)."""
    if multiplier < 0.0:
        raise ValueError("Profit multiplier cannot be negative.")
    return (multiplier - 1.0) * 100.0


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
    if inp.direct_discount_amount < 0:
        raise ValueError("Direct Rs. discount amount cannot be negative.")
    if inp.gst_rate_percent < 0:
        raise ValueError("GST rate percentage cannot be negative.")
    if inp.pricing_strategy not in (
        PricingStrategy.MARGIN.value,
        PricingStrategy.MARKUP.value,
        PricingStrategy.MULTIPLIER.value,
    ):
        raise ValueError(f"Unsupported pricing strategy: {inp.pricing_strategy}")
    if inp.gst_mode not in (GstMode.EXCLUSIVE.value, GstMode.INCLUSIVE.value):
        raise ValueError(f"Unsupported GST mode: {inp.gst_mode}")
    if inp.gst_type not in (GstType.CGST_SGST.value, GstType.IGST.value):
        raise ValueError(f"Unsupported GST type: {inp.gst_type}")
    if inp.pricing_strategy == PricingStrategy.MULTIPLIER.value:
        if inp.profit_multiplier < 0:
            raise ValueError("Profit multiplier cannot be negative.")
    else:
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
        ("software_overhead_per_hour", inp.software_overhead_per_hour),
        ("software_overhead_flat", inp.software_overhead_flat),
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


def _split_gst(
    target_total: float,
    gst_mode: str,
    gst_type: str,
    gst_rate: float,
) -> tuple[float, float, float, float, float, float, float, float, float]:
    """Compute (net_sale, total_tax, final_total, cgst_rate, sgst_rate, igst_rate, cgst, sgst, igst)."""
    if gst_mode == GstMode.EXCLUSIVE.value:
        net_sale = round(target_total, 2)
        total_tax = round(net_sale * (gst_rate / 100.0), 2)
        final_total = round(net_sale + total_tax, 2)
    else:
        final_total = round(target_total, 2)
        net_sale = round(final_total / (1.0 + gst_rate / 100.0), 2)
        total_tax = round(final_total - net_sale, 2)

    if gst_type == GstType.CGST_SGST.value:
        cgst_rate = gst_rate / 2.0
        sgst_rate = gst_rate / 2.0
        igst_rate = 0.0
        cgst_amt = round(total_tax / 2.0, 2)
        sgst_amt = round(total_tax - cgst_amt, 2)
        igst_amt = 0.0
    else:
        cgst_rate = 0.0
        sgst_rate = 0.0
        igst_rate = gst_rate
        cgst_amt = 0.0
        sgst_amt = 0.0
        igst_amt = total_tax

    return (
        net_sale,
        total_tax,
        final_total,
        cgst_rate,
        sgst_rate,
        igst_rate,
        cgst_amt,
        sgst_amt,
        igst_amt,
    )


def calculate_cost_breakdown(inp: CalculationInput) -> CostBreakdown:
    """Execute the full single-job 3D printing production cost, discount & GST calculation."""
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

    # 4b. Software Overhead Cost: (Software Subscription ₹/hr * Print Time) + Flat CAD/Slicer Fee
    software_overhead_cost = (
        float(inp.software_overhead_per_hour) * print_time_hours
    ) + float(inp.software_overhead_flat)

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

    # 10. Base Production Cost: Sum of all production cost items
    unit_base_production_cost = (
        material_cost
        + electricity_cost
        + depreciation_cost
        + maintenance_cost
        + software_overhead_cost
        + failure_risk_cost
        + labor_setup_cost
        + post_processing_cost
        + packaging_shipping_cost
        + other_production_cost
    )

    # 11. Profit Margin vs Markup vs Multiplier
    if inp.pricing_strategy == PricingStrategy.MARGIN.value:
        unit_net_price_before_discount = unit_base_production_cost / (
            1.0 - (float(inp.profit_percentage) / 100.0)
        )
    elif inp.pricing_strategy == PricingStrategy.MULTIPLIER.value:
        unit_net_price_before_discount = unit_base_production_cost * float(inp.profit_multiplier)
    else:
        unit_net_price_before_discount = unit_base_production_cost * (
            1.0 + (float(inp.profit_percentage) / 100.0)
        )

    # Quantity, Percentage Bulk Discount & Direct Rs. Discount
    qty = int(inp.quantity)
    discount_pct = float(inp.bulk_discount_percent)
    gross_line_before_discount = unit_net_price_before_discount * qty
    percent_discount_amount = gross_line_before_discount * (discount_pct / 100.0)
    after_pct_total = max(0.0, gross_line_before_discount - percent_discount_amount)
    direct_discount_applied = min(float(inp.direct_discount_amount), after_pct_total)
    discount_amount_total = percent_discount_amount + direct_discount_applied
    discounted_line_total = max(0.0, gross_line_before_discount - discount_amount_total)

    # 12. GST Calculation (Exclusive vs Inclusive; CGST+SGST vs IGST)
    gst_rate = float(inp.gst_rate_percent)
    (
        net_sale_price,
        total_tax_amount,
        final_quote_price,
        cgst_rate_percent,
        sgst_rate_percent,
        igst_rate_percent,
        cgst_amount,
        sgst_amount,
        igst_amount,
    ) = _split_gst(discounted_line_total, inp.gst_mode, inp.gst_type, gst_rate)

    unit_net_sale_price = net_sale_price / qty
    unit_final_price = round(final_quote_price / qty, 2)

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
    effective_multiplier = (
        (net_sale_price / batch_base_production_cost)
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
            + software_overhead_cost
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
        software_overhead_cost=round(software_overhead_cost, 2),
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
        percent_discount_amount=round(percent_discount_amount, 2),
        direct_discount_amount=round(direct_discount_applied, 2),
        discount_amount_total=round(discount_amount_total, 2),
        unit_net_sale_price=round(unit_net_sale_price, 2),
        net_sale_price=round(net_sale_price, 2),
        unit_profit=round(unit_profit, 2),
        total_profit=round(total_profit, 2),
        effective_margin_percent=round(effective_margin_percent, 2),
        effective_markup_percent=round(effective_markup_percent, 2),
        effective_multiplier=round(effective_multiplier, 2),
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


def calculate_project_breakdown(project: ProjectInput) -> ProjectBreakdown:
    """Aggregate one or more jobs inside a single project with project discounts and GST."""
    if not project.jobs:
        raise ValueError("Project must contain at least one print job.")
    if project.project_discount_percent < 0 or project.project_discount_percent >= 100:
        raise ValueError("Project discount percentage must be in the range [0, 100).")
    if project.project_direct_discount < 0:
        raise ValueError("Project direct Rs. discount cannot be negative.")
    if project.gst_rate_percent < 0:
        raise ValueError("GST rate percentage cannot be negative.")
    if project.gst_mode not in (GstMode.EXCLUSIVE.value, GstMode.INCLUSIVE.value):
        raise ValueError(f"Unsupported GST mode: {project.gst_mode}")
    if project.gst_type not in (GstType.CGST_SGST.value, GstType.IGST.value):
        raise ValueError(f"Unsupported GST type: {project.gst_type}")

    job_breakdowns: list[CostBreakdown] = []
    for job in project.jobs:
        aligned_job = replace(
            job,
            gst_mode=project.gst_mode,
            gst_type=project.gst_type,
            gst_rate_percent=project.gst_rate_percent,
        )
        job_breakdowns.append(calculate_cost_breakdown(aligned_job))

    total_units = sum(jb.quantity for jb in job_breakdowns)
    total_material = sum(jb.material_cost * jb.quantity for jb in job_breakdowns)
    total_energy = sum(jb.electricity_cost * jb.quantity for jb in job_breakdowns)
    total_depreciation = sum(jb.depreciation_cost * jb.quantity for jb in job_breakdowns)
    total_maintenance = sum(jb.maintenance_cost * jb.quantity for jb in job_breakdowns)
    total_software = sum(jb.software_overhead_cost * jb.quantity for jb in job_breakdowns)
    total_failure = sum(jb.failure_risk_cost * jb.quantity for jb in job_breakdowns)
    total_labor = sum(jb.labor_setup_cost * jb.quantity for jb in job_breakdowns)
    total_post_proc = sum(jb.post_processing_cost * jb.quantity for jb in job_breakdowns)
    total_packaging = sum(jb.packaging_shipping_cost * jb.quantity for jb in job_breakdowns)
    total_other = sum(jb.other_production_cost * jb.quantity for jb in job_breakdowns)
    total_base = sum(jb.batch_base_production_cost for jb in job_breakdowns)

    # Pre-project-discount sum of all job target prices
    if project.gst_mode == GstMode.EXCLUSIVE.value:
        jobs_gross_subtotal = sum(jb.net_sale_price for jb in job_breakdowns)
    else:
        jobs_gross_subtotal = sum(jb.final_quote_price for jb in job_breakdowns)

    job_level_discount_total = sum(jb.discount_amount_total for jb in job_breakdowns)
    proj_pct_disc = jobs_gross_subtotal * (float(project.project_discount_percent) / 100.0)
    after_pct = max(0.0, jobs_gross_subtotal - proj_pct_disc)
    proj_direct_disc = min(float(project.project_direct_discount), after_pct)
    target_after_proj_discounts = max(0.0, jobs_gross_subtotal - proj_pct_disc - proj_direct_disc)
    total_discount_amount = job_level_discount_total + proj_pct_disc + proj_direct_disc

    (
        net_sale_price,
        total_tax_amount,
        final_quote_price,
        cgst_rate_percent,
        sgst_rate_percent,
        igst_rate_percent,
        cgst_amount,
        sgst_amount,
        igst_amount,
    ) = _split_gst(
        target_after_proj_discounts,
        project.gst_mode,
        project.gst_type,
        float(project.gst_rate_percent),
    )

    total_profit = net_sale_price - total_base
    effective_margin = (total_profit / net_sale_price) * 100.0 if net_sale_price > 0 else 0.0
    effective_markup = (total_profit / total_base) * 100.0 if total_base > 0 else 0.0
    effective_mult = (net_sale_price / total_base) if total_base > 0 else 0.0
    is_loss = total_profit < -0.005

    chart_material = round(total_material, 2)
    chart_energy = round(total_energy, 2)
    chart_labor = round(total_labor + total_post_proc, 2)
    chart_overhead = round(
        total_depreciation + total_maintenance + total_software + total_failure + total_packaging + total_other,
        2,
    )
    chart_profit = round(max(0.0, total_profit), 2)

    return ProjectBreakdown(
        job_breakdowns=job_breakdowns,
        total_jobs_count=len(job_breakdowns),
        total_units_count=total_units,
        total_material_cost=round(total_material, 2),
        total_electricity_cost=round(total_energy, 2),
        total_depreciation_cost=round(total_depreciation, 2),
        total_maintenance_cost=round(total_maintenance, 2),
        total_software_overhead_cost=round(total_software, 2),
        total_failure_risk_cost=round(total_failure, 2),
        total_labor_setup_cost=round(total_labor, 2),
        total_post_processing_cost=round(total_post_proc, 2),
        total_packaging_shipping_cost=round(total_packaging, 2),
        total_other_production_cost=round(total_other, 2),
        total_base_production_cost=round(total_base, 2),
        jobs_gross_subtotal=round(jobs_gross_subtotal, 2),
        job_level_discount_total=round(job_level_discount_total, 2),
        project_discount_percent=round(float(project.project_discount_percent), 2),
        project_percent_discount_amount=round(proj_pct_disc, 2),
        project_direct_discount_amount=round(proj_direct_disc, 2),
        total_discount_amount=round(total_discount_amount, 2),
        net_sale_price=round(net_sale_price, 2),
        total_profit=round(total_profit, 2),
        effective_margin_percent=round(effective_margin, 2),
        effective_markup_percent=round(effective_markup, 2),
        effective_multiplier=round(effective_mult, 2),
        is_loss_warning=is_loss,
        gst_mode=project.gst_mode,
        gst_type=project.gst_type,
        gst_rate_percent=round(float(project.gst_rate_percent), 2),
        cgst_rate_percent=round(cgst_rate_percent, 2),
        sgst_rate_percent=round(sgst_rate_percent, 2),
        igst_rate_percent=round(igst_rate_percent, 2),
        cgst_amount=round(cgst_amount, 2),
        sgst_amount=round(sgst_amount, 2),
        igst_amount=round(igst_amount, 2),
        total_tax_amount=round(total_tax_amount, 2),
        final_quote_price=round(final_quote_price, 2),
        chart_material=chart_material,
        chart_energy=chart_energy,
        chart_labor=chart_labor,
        chart_overhead=chart_overhead,
        chart_profit=chart_profit,
    )
