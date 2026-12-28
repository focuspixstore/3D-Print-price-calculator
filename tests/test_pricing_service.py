"""Unit tests verifying all 13 cost calculation formulas, Margin/Markup, and GST math."""

from __future__ import annotations

import pytest

from models.entities import (
    CalculationInput,
    GstMode,
    GstType,
    MiscCostItem,
    PricingStrategy,
    ProjectInput,
)
from services.pricing_service import (
    calculate_cost_breakdown,
    calculate_project_breakdown,
    format_inr,
    margin_to_markup,
    margin_to_multiplier,
    markup_to_margin,
    markup_to_multiplier,
    multiplier_to_margin,
    multiplier_to_markup,
    number_to_indian_words,
)


def _baseline_input(**overrides) -> CalculationInput:
    """Clean hand-verifiable fixture with exact round intermediate numbers."""
    defaults = dict(
        printer_purchase_cost=40000.0,  # 40000 / 4000 = ₹10/hr depreciation
        printer_power_watts=100.0,      # 0.1 kW * 4h = 0.4 kWh * ₹10 = ₹4.00
        printer_depreciation_hours=4000.0,
        maintenance_cost_per_hour=15.0,  # 15 * 4h = ₹60.00
        failure_rate_percent=10.0,       # 10% of (Mat 200 + Elec 4 + Dep 40) = 24.40
        spool_weight_grams=1000.0,
        spool_price=2000.0,              # (80 + 20) / 1000 * 2000 = ₹200.00
        part_weight_g=80.0,
        support_purge_weight_g=20.0,
        print_hours=4,
        print_minutes=0,
        electricity_rate_per_kwh=10.0,
        setup_time_mins=30.0,            # 0.5h * 200 = ₹100.00
        labor_rate_per_hour=200.0,
        post_processing_time_mins=15.0,  # 0.25h * 200 + 25 = ₹75.00
        post_processing_rate_per_hour=200.0,
        consumables_cost=25.0,
        packaging_box_cost=30.0,         # 30 + 70 = ₹100.00
        shipping_cost=70.0,
        misc_items=[
            MiscCostItem("M3 Heat-Set Inserts", 40.0),
            MiscCostItem("Neodymium Magnets", 60.0),
        ],  # Other = ₹100.00
        pricing_strategy=PricingStrategy.MARKUP.value,
        profit_percentage=50.0,
        quantity=1,
        bulk_discount_percent=0.0,
        gst_mode=GstMode.EXCLUSIVE.value,
        gst_type=GstType.CGST_SGST.value,
        gst_rate_percent=18.0,
    )
    defaults.update(overrides)
    return CalculationInput(**defaults)


def test_all_10_base_production_cost_components():
    bd = calculate_cost_breakdown(_baseline_input())

    assert bd.material_cost == pytest.approx(200.00)
    assert bd.electricity_cost == pytest.approx(4.00)
    assert bd.depreciation_cost == pytest.approx(40.00)
    assert bd.maintenance_cost == pytest.approx(60.00)
    # Failure Risk = (Material 200 + Energy 4 + Depreciation 40) * 10% = 24.40
    assert bd.failure_risk_cost == pytest.approx(24.40)
    assert bd.labor_setup_cost == pytest.approx(100.00)
    assert bd.post_processing_cost == pytest.approx(75.00)
    assert bd.packaging_shipping_cost == pytest.approx(100.00)
    assert bd.other_production_cost == pytest.approx(100.00)

    expected_base = 200.0 + 4.0 + 40.0 + 60.0 + 24.4 + 100.0 + 75.0 + 100.0 + 100.0
    assert expected_base == pytest.approx(703.40)
    assert bd.unit_base_production_cost == pytest.approx(703.40)
    assert bd.batch_base_production_cost == pytest.approx(703.40)


def test_print_time_minutes_fraction():
    inp = _baseline_input(
        print_hours=2,
        print_minutes=30,  # 2.5 hours
        part_weight_g=0.0,
        support_purge_weight_g=0.0,
        failure_rate_percent=0.0,
        setup_time_mins=0.0,
        post_processing_time_mins=0.0,
        consumables_cost=0.0,
        packaging_box_cost=0.0,
        shipping_cost=0.0,
        misc_items=[],
        profit_percentage=0.0,
        gst_rate_percent=0.0,
    )
    bd = calculate_cost_breakdown(inp)
    assert bd.electricity_cost == pytest.approx(2.50)   # 0.1kW * 2.5h * 10
    assert bd.depreciation_cost == pytest.approx(25.00) # 10/hr * 2.5h
    assert bd.maintenance_cost == pytest.approx(37.50)  # 15/hr * 2.5h
    assert bd.unit_base_production_cost == pytest.approx(65.00)


def test_margin_vs_markup_formulas_and_converters():
    # Base cost = ₹703.40
    # 50% Markup => 703.40 * 1.50 = 1055.10 (Profit = 351.70, Effective Margin = 33.33%)
    bd_markup = calculate_cost_breakdown(
        _baseline_input(pricing_strategy=PricingStrategy.MARKUP.value, profit_percentage=50.0, gst_rate_percent=0.0)
    )
    assert bd_markup.net_sale_price == pytest.approx(1055.10)
    assert bd_markup.total_profit == pytest.approx(351.70)
    assert bd_markup.effective_markup_percent == pytest.approx(50.00)
    assert bd_markup.effective_margin_percent == pytest.approx(33.33, abs=0.01)

    # 50% Margin => 703.40 / (1 - 0.50) = 1406.80 (Profit = 703.40, Effective Markup = 100%)
    bd_margin = calculate_cost_breakdown(
        _baseline_input(pricing_strategy=PricingStrategy.MARGIN.value, profit_percentage=50.0, gst_rate_percent=0.0)
    )
    assert bd_margin.net_sale_price == pytest.approx(1406.80)
    assert bd_margin.total_profit == pytest.approx(703.40)
    assert bd_margin.effective_margin_percent == pytest.approx(50.00)
    assert bd_margin.effective_markup_percent == pytest.approx(100.00)

    # Helper round-trip
    assert margin_to_markup(40.0) == pytest.approx(66.666666, abs=1e-4)
    assert markup_to_margin(margin_to_markup(40.0)) == pytest.approx(40.0, abs=1e-6)


@pytest.mark.parametrize("gst_rate", [0.0, 5.0, 12.0, 18.0, 28.0])
def test_gst_exclusive_cgst_sgst_and_igst(gst_rate: float):
    # Base = 703.40, Markup 0% => Net = 703.40
    bd_intra = calculate_cost_breakdown(
        _baseline_input(
            profit_percentage=0.0,
            gst_mode=GstMode.EXCLUSIVE.value,
            gst_type=GstType.CGST_SGST.value,
            gst_rate_percent=gst_rate,
        )
    )
    expected_tax = round(703.40 * gst_rate / 100.0, 2)
    assert bd_intra.net_sale_price == pytest.approx(703.40)
    assert bd_intra.total_tax_amount == pytest.approx(expected_tax)
    assert bd_intra.cgst_amount + bd_intra.sgst_amount == pytest.approx(bd_intra.total_tax_amount)
    assert bd_intra.igst_amount == 0.0
    assert bd_intra.cgst_rate_percent == pytest.approx(gst_rate / 2.0)
    assert bd_intra.sgst_rate_percent == pytest.approx(gst_rate / 2.0)
    assert bd_intra.final_quote_price == pytest.approx(round(703.40 + expected_tax, 2))

    bd_inter = calculate_cost_breakdown(
        _baseline_input(
            profit_percentage=0.0,
            gst_mode=GstMode.EXCLUSIVE.value,
            gst_type=GstType.IGST.value,
            gst_rate_percent=gst_rate,
        )
    )
    assert bd_inter.igst_amount == pytest.approx(expected_tax)
    assert bd_inter.cgst_amount == 0.0
    assert bd_inter.sgst_amount == 0.0
    assert bd_inter.final_quote_price == bd_intra.final_quote_price


def test_gst_inclusive_back_calculation_and_odd_paisa_split():
    # Craft an input with exact base cost = ₹1000.00, 18% Markup => ₹1180.00 GST-Inclusive
    inp = _baseline_input(
        part_weight_g=500.0,
        support_purge_weight_g=0.0,
        spool_weight_grams=1000.0,
        spool_price=2000.0,  # Material = ₹1000.00
        print_hours=0,
        print_minutes=0,
        failure_rate_percent=0.0,
        setup_time_mins=0.0,
        post_processing_time_mins=0.0,
        consumables_cost=0.0,
        packaging_box_cost=0.0,
        shipping_cost=0.0,
        misc_items=[],
        pricing_strategy=PricingStrategy.MARKUP.value,
        profit_percentage=18.0,  # Target price = 1180.00
        gst_mode=GstMode.INCLUSIVE.value,
        gst_type=GstType.CGST_SGST.value,
        gst_rate_percent=18.0,
    )
    bd = calculate_cost_breakdown(inp)
    assert bd.final_quote_price == pytest.approx(1180.00)
    assert bd.net_sale_price == pytest.approx(1000.00)
    assert bd.total_tax_amount == pytest.approx(180.00)
    assert bd.cgst_amount == pytest.approx(90.00)
    assert bd.sgst_amount == pytest.approx(90.00)
    assert bd.net_sale_price + bd.total_tax_amount == pytest.approx(bd.final_quote_price)

    # Odd-paisa tax split check (₹100.00 at 5% inclusive => tax = ₹4.76; ₹101 at 18% exclusive => tax = ₹18.18; ₹100.05 at 18% => tax = ₹18.01)
    odd_inp = _baseline_input(
        part_weight_g=100.05,
        support_purge_weight_g=0.0,
        spool_weight_grams=1000.0,
        spool_price=1000.0,  # Material = 100.05
        print_hours=0,
        print_minutes=0,
        failure_rate_percent=0.0,
        setup_time_mins=0.0,
        post_processing_time_mins=0.0,
        consumables_cost=0.0,
        packaging_box_cost=0.0,
        shipping_cost=0.0,
        misc_items=[],
        pricing_strategy=PricingStrategy.MARKUP.value,
        profit_percentage=0.0,
        gst_mode=GstMode.EXCLUSIVE.value,
        gst_type=GstType.CGST_SGST.value,
        gst_rate_percent=18.0,
    )
    bd_odd = calculate_cost_breakdown(odd_inp)
    assert bd_odd.total_tax_amount == pytest.approx(18.01)
    assert round(bd_odd.cgst_amount + bd_odd.sgst_amount, 2) == pytest.approx(18.01)


def test_quantity_and_bulk_discount_and_loss_warning():
    inp = _baseline_input(
        pricing_strategy=PricingStrategy.MARKUP.value,
        profit_percentage=20.0,
        quantity=10,
        bulk_discount_percent=10.0,
        gst_mode=GstMode.EXCLUSIVE.value,
        gst_rate_percent=18.0,
    )
    bd = calculate_cost_breakdown(inp)
    # Unit net before disc = 703.40 * 1.2 = 844.08; after 10% disc = 759.672 * 10 = 7596.72
    assert bd.quantity == 10
    assert bd.net_sale_price == pytest.approx(7596.72)
    assert bd.discount_amount_total == pytest.approx(844.08)
    assert bd.is_loss_warning is False
    assert bd.chart_material == pytest.approx(2000.00)
    assert bd.chart_energy == pytest.approx(40.00)

    # High bulk discount causing loss warning
    loss_bd = calculate_cost_breakdown(
        _baseline_input(
            pricing_strategy=PricingStrategy.MARKUP.value,
            profit_percentage=5.0,
            quantity=10,
            bulk_discount_percent=25.0,
        )
    )
    assert loss_bd.total_profit < 0
    assert loss_bd.is_loss_warning is True
    assert loss_bd.chart_profit == 0.0


def test_validation_guards():
    with pytest.raises(ValueError, match="Spool weight"):
        calculate_cost_breakdown(_baseline_input(spool_weight_grams=0.0))
    with pytest.raises(ValueError, match="depreciation"):
        calculate_cost_breakdown(_baseline_input(printer_depreciation_hours=0.0))
    with pytest.raises(ValueError, match="Quantity"):
        calculate_cost_breakdown(_baseline_input(quantity=0))
    with pytest.raises(ValueError, match="Margin"):
        calculate_cost_breakdown(
            _baseline_input(pricing_strategy=PricingStrategy.MARGIN.value, profit_percentage=100.0)
        )
    with pytest.raises(ValueError, match="Bulk discount"):
        calculate_cost_breakdown(_baseline_input(bulk_discount_percent=100.0))
    with pytest.raises(ValueError, match="negative"):
        calculate_cost_breakdown(_baseline_input(part_weight_g=-5.0))


def test_indian_currency_formatting_and_words():
    assert format_inr(123456.78) == "₹1,23,456.78"
    assert format_inr(950.5) == "₹950.50"
    assert format_inr(-2500.0) == "-₹2,500.00"
    assert number_to_indian_words(1250.0) == "Rupees One Thousand Two Hundred and Fifty Only"
    assert number_to_indian_words(2450.50) == "Rupees Two Thousand Four Hundred and Fifty and Fifty Paise Only"


def test_software_overhead_cost_hourly_and_flat():
    # 4 hours * ₹25/hr + ₹50 flat = ₹150.00 software overhead
    bd_base = calculate_cost_breakdown(_baseline_input(profit_percentage=0.0, gst_rate_percent=0.0))
    bd_sw = calculate_cost_breakdown(
        _baseline_input(
            software_overhead_per_hour=25.0,
            software_overhead_flat=50.0,
            profit_percentage=0.0,
            gst_rate_percent=0.0,
        )
    )
    assert bd_sw.software_overhead_cost == pytest.approx(150.00)
    assert bd_sw.unit_base_production_cost == pytest.approx(bd_base.unit_base_production_cost + 150.00)
    assert bd_sw.chart_overhead == pytest.approx(bd_base.chart_overhead + 150.00)


def test_profit_multiplier_option_and_converters():
    # Base = ₹703.40; Multiplier 2.5x => Net = 703.40 * 2.5 = 1758.50 (Margin = 60%, Markup = 150%)
    bd = calculate_cost_breakdown(
        _baseline_input(
            pricing_strategy=PricingStrategy.MULTIPLIER.value,
            profit_multiplier=2.5,
            gst_rate_percent=0.0,
        )
    )
    assert bd.net_sale_price == pytest.approx(1758.50)
    assert bd.effective_multiplier == pytest.approx(2.50)
    assert bd.effective_margin_percent == pytest.approx(60.00)
    assert bd.effective_markup_percent == pytest.approx(150.00)

    assert margin_to_multiplier(50.0) == pytest.approx(2.0)
    assert markup_to_multiplier(100.0) == pytest.approx(2.0)
    assert multiplier_to_margin(2.0) == pytest.approx(50.0)
    assert multiplier_to_markup(2.0) == pytest.approx(100.0)

    with pytest.raises(ValueError, match="multiplier"):
        calculate_cost_breakdown(
            _baseline_input(pricing_strategy=PricingStrategy.MULTIPLIER.value, profit_multiplier=-1.0)
        )


def test_direct_rs_discount_combined_with_percentage_discount():
    # Base = 703.40, 2x Multiplier => Gross = 1406.80
    # 10% discount = 140.68 => remaining 1266.12
    # Direct ₹66.12 discount => Net = 1200.00 exactly!
    bd = calculate_cost_breakdown(
        _baseline_input(
            pricing_strategy=PricingStrategy.MULTIPLIER.value,
            profit_multiplier=2.0,
            bulk_discount_percent=10.0,
            direct_discount_amount=66.12,
            gst_rate_percent=18.0,
            gst_mode=GstMode.EXCLUSIVE.value,
        )
    )
    assert bd.percent_discount_amount == pytest.approx(140.68)
    assert bd.direct_discount_amount == pytest.approx(66.12)
    assert bd.discount_amount_total == pytest.approx(206.80)
    assert bd.net_sale_price == pytest.approx(1200.00)
    assert bd.total_tax_amount == pytest.approx(216.00)
    assert bd.final_quote_price == pytest.approx(1416.00)

    with pytest.raises(ValueError, match="Direct Rs. discount"):
        calculate_cost_breakdown(_baseline_input(direct_discount_amount=-10.0))


def test_multi_job_project_aggregation_with_discounts_and_gst():
    job1 = _baseline_input(
        part_name="Enclosure Base",
        software_overhead_per_hour=10.0,  # +40
        pricing_strategy=PricingStrategy.MULTIPLIER.value,
        profit_multiplier=2.0,
        quantity=2,
    )
    job2 = _baseline_input(
        part_name="Enclosure Lid",
        part_weight_g=40.0,
        support_purge_weight_g=10.0,
        print_hours=2,
        print_minutes=0,
        software_overhead_per_hour=10.0,  # +20
        pricing_strategy=PricingStrategy.MARGIN.value,
        profit_percentage=40.0,
        quantity=3,
    )
    proj = ProjectInput(
        project_name="Robot Chassis Assembly",
        jobs=[job1, job2],
        project_discount_percent=5.0,
        project_direct_discount=100.0,
        gst_mode=GstMode.EXCLUSIVE.value,
        gst_type=GstType.CGST_SGST.value,
        gst_rate_percent=18.0,
        hide_detailed_breakup=True,
    )
    pbd = calculate_project_breakdown(proj)
    assert pbd.total_jobs_count == 2
    assert pbd.total_units_count == 5
    # Software overhead across project: (40 * 2) + (20 * 3) = ₹140.00
    assert pbd.total_software_overhead_cost == pytest.approx(140.00)
    assert pbd.project_percent_discount_amount > 0
    assert pbd.project_direct_discount_amount == pytest.approx(100.00)
    assert pbd.cgst_amount + pbd.sgst_amount == pytest.approx(pbd.total_tax_amount)
    assert pbd.final_quote_price == pytest.approx(round(pbd.net_sale_price + pbd.total_tax_amount, 2))

