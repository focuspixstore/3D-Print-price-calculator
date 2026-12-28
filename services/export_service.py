"""Excel (.xlsx) and JSON data export services for PrintQuote 3D quotes and history."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from models.entities import (
    BusinessProfile,
    GstMode,
    GstType,
    ProjectBreakdown,
    ProjectInput,
    QuoteRecord,
)

_HEADER_FILL = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
_ACCENT_FILL = PatternFill(start_color="0D9488", end_color="0D9488", fill_type="solid")
_SUBHEADER_FILL = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
_TOTAL_FILL = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")

_WHITE_BOLD = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_TITLE_FONT = Font(name="Calibri", size=14, bold=True, color="0F172A")
_SECTION_FONT = Font(name="Calibri", size=11, bold=True, color="0D9488")
_BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="0F172A")
_REGULAR_FONT = Font(name="Calibri", size=10, color="1E293B")

_THIN_SIDE = Side(style="thin", color="CBD5E1")
_CELL_BORDER = Border(left=_THIN_SIDE, right=_THIN_SIDE, top=_THIN_SIDE, bottom=_THIN_SIDE)
_INR_FORMAT = '₹#,##0.00'


def _auto_fit_columns(ws) -> None:
    for col_cells in ws.columns:
        max_len = 0
        col_idx = col_cells[0].column
        for cell in col_cells:
            val = "" if cell.value is None else str(cell.value)
            max_len = max(max_len, max((len(line) for line in val.splitlines()), default=0))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 12), 48)


def _customer_dict(quote: QuoteRecord) -> dict[str, str]:
    billing = (quote.customer_address or "").strip()
    shipping = (quote.customer_shipping_address or "").strip() or billing
    return {
        "name": quote.customer_name,
        "company": quote.customer_company,
        "email": quote.customer_email,
        "mobile": quote.customer_phone,
        "gstin": quote.customer_gstin,
        "billing_address": billing,
        "shipping_address": shipping,
    }


def export_quote_to_json(
    output_path: Path | str,
    quote: QuoteRecord,
    project_input: ProjectInput,
    project_breakdown: ProjectBreakdown,
    business: BusinessProfile,
    include_detailed_breakup: bool | None = None,
) -> Path:
    """Export a single or multi-job project quote to a clean structured JSON file."""
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    show_details = (
        not project_input.hide_detailed_breakup
        if include_detailed_breakup is None
        else bool(include_detailed_breakup)
    )

    line_items: list[dict[str, Any]] = []
    for idx, (job_in, jb) in enumerate(
        zip(project_input.jobs, project_breakdown.job_breakdowns), start=1
    ):
        item_entry: dict[str, Any] = {
            "line_no": idx,
            "part_name": job_in.part_name,
            "printer_name": job_in.printer_name,
            "filament_name": job_in.filament_name,
            "quantity": jb.quantity,
            "unit_rate": (
                jb.unit_net_sale_price
                if project_breakdown.gst_mode == GstMode.EXCLUSIVE.value
                else jb.unit_final_price
            ),
            "discount_percent": jb.bulk_discount_percent,
            "direct_discount_amount": jb.direct_discount_amount,
            "line_total": (
                jb.net_sale_price
                if project_breakdown.gst_mode == GstMode.EXCLUSIVE.value
                else jb.final_quote_price
            ),
        }
        if show_details:
            item_entry["inputs"] = job_in.to_dict()
            item_entry["cost_breakdown"] = jb.to_dict()
        line_items.append(item_entry)

    totals_payload: dict[str, Any] = {
        "jobs_count": project_breakdown.total_jobs_count,
        "total_units": project_breakdown.total_units_count,
        "project_discount_percent": project_breakdown.project_discount_percent,
        "project_percent_discount_amount": project_breakdown.project_percent_discount_amount,
        "project_direct_discount_amount": project_breakdown.project_direct_discount_amount,
        "total_discount_amount": project_breakdown.total_discount_amount,
        "taxable_subtotal": project_breakdown.net_sale_price,
        "gst_mode": project_breakdown.gst_mode,
        "gst_type": project_breakdown.gst_type,
        "gst_rate_percent": project_breakdown.gst_rate_percent,
        "cgst_amount": project_breakdown.cgst_amount,
        "sgst_amount": project_breakdown.sgst_amount,
        "igst_amount": project_breakdown.igst_amount,
        "total_tax_amount": project_breakdown.total_tax_amount,
        "grand_total": project_breakdown.final_quote_price,
    }
    if show_details:
        totals_payload["internal_breakup"] = {
            "material_cost": project_breakdown.total_material_cost,
            "electricity_cost": project_breakdown.total_electricity_cost,
            "depreciation_cost": project_breakdown.total_depreciation_cost,
            "maintenance_cost": project_breakdown.total_maintenance_cost,
            "software_overhead_cost": project_breakdown.total_software_overhead_cost,
            "failure_risk_cost": project_breakdown.total_failure_risk_cost,
            "labor_setup_cost": project_breakdown.total_labor_setup_cost,
            "post_processing_cost": project_breakdown.total_post_processing_cost,
            "packaging_shipping_cost": project_breakdown.total_packaging_shipping_cost,
            "other_production_cost": project_breakdown.total_other_production_cost,
            "base_production_cost": project_breakdown.total_base_production_cost,
            "total_profit": project_breakdown.total_profit,
            "effective_margin_percent": project_breakdown.effective_margin_percent,
            "effective_markup_percent": project_breakdown.effective_markup_percent,
            "effective_multiplier": project_breakdown.effective_multiplier,
        }

    payload = {
        "schema_version": 2,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "detailed_breakup_included": show_details,
        "business": {
            "company_name": business.company_name,
            "address": business.company_address,
            "gstin": business.company_gstin,
            "email": business.company_email,
            "phone": business.company_phone,
            "currency_symbol": business.currency_symbol,
        },
        "quote": {
            "quote_number": quote.quote_number,
            "project_name": project_input.project_name,
            "status": quote.status,
            "created_at": quote.created_at,
            "valid_until": quote.valid_until,
            "notes": quote.notes,
        },
        "customer": _customer_dict(quote),
        "line_items": line_items,
        "totals": totals_payload,
    }

    dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return dest


def export_quote_to_excel(
    output_path: Path | str,
    quote: QuoteRecord,
    project_input: ProjectInput,
    project_breakdown: ProjectBreakdown,
    business: BusinessProfile,
    include_detailed_breakup: bool | None = None,
) -> Path:
    """Export a single or multi-job project quote to a formatted Excel (.xlsx) workbook."""
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    show_details = (
        not project_input.hide_detailed_breakup
        if include_detailed_breakup is None
        else bool(include_detailed_breakup)
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "Quote Summary"

    # Business Header
    ws["A1"] = business.company_name or "PrintQuote 3D"
    ws["A1"].font = _TITLE_FONT
    ws["A2"] = f"{business.company_address} | GSTIN: {business.company_gstin}"
    ws["A2"].font = _REGULAR_FONT
    ws["A3"] = f"Phone: {business.company_phone} | Email: {business.company_email}"
    ws["A3"].font = _REGULAR_FONT

    # Quote Metadata
    ws["E1"] = "QUOTATION"
    ws["E1"].font = _WHITE_BOLD
    ws["E1"].fill = _ACCENT_FILL
    ws["E1"].alignment = Alignment(horizontal="center")
    ws.merge_cells("E1:F1")

    meta_pairs = [
        ("Quote #", quote.quote_number),
        ("Project", project_input.project_name),
        ("Date", quote.created_at[:10] if quote.created_at else ""),
        ("Valid Until", quote.valid_until),
        ("Status", quote.status),
    ]
    for idx, (k, v) in enumerate(meta_pairs, start=2):
        ws[f"E{idx}"] = k
        ws[f"E{idx}"].font = _BOLD_FONT
        ws[f"F{idx}"] = v
        ws[f"F{idx}"].font = _REGULAR_FONT

    # Optional Customer Block (Bill To / Ship To)
    cust = _customer_dict(quote)
    row = 8
    if any(cust.values()):
        ws[f"A{row}"] = "CUSTOMER DETAILS (OPTIONAL)"
        ws[f"A{row}"].font = _SECTION_FONT
        row += 1
        cust_rows = [
            ("Customer Name", cust["name"], "Billing Address", cust["billing_address"]),
            ("Company", cust["company"], "Shipping Address", cust["shipping_address"]),
            ("Mobile", cust["mobile"], "Email", cust["email"]),
            ("GSTIN", cust["gstin"], "", ""),
        ]
        for l1, v1, l2, v2 in cust_rows:
            if not any([v1, v2]):
                continue
            ws[f"A{row}"] = l1
            ws[f"A{row}"].font = _BOLD_FONT
            ws[f"B{row}"] = v1
            ws[f"D{row}"] = l2
            ws[f"D{row}"].font = _BOLD_FONT
            ws[f"E{row}"] = v2
            row += 1
        row += 1

    # Inline Line-Item Table
    ws[f"A{row}"] = "QUOTATION LINE ITEMS"
    ws[f"A{row}"].font = _SECTION_FONT
    row += 1

    headers = ["#", "Part / Item Name", "Specification", "Qty", "Unit Rate (₹)", "Line Total (₹)"]
    for col_i, h in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=col_i, value=h)
        cell.font = _WHITE_BOLD
        cell.fill = _HEADER_FILL
        cell.border = _CELL_BORDER
        cell.alignment = Alignment(horizontal="center" if col_i in (1, 4) else "left")
    row += 1

    for idx, (job_in, jb) in enumerate(
        zip(project_input.jobs, project_breakdown.job_breakdowns), start=1
    ):
        spec = (
            f"Material: {job_in.filament_name}"
            if not show_details
            else f"{job_in.printer_name} | {job_in.filament_name} | {job_in.part_weight_g + job_in.support_purge_weight_g:g}g | {job_in.print_hours}h {job_in.print_minutes:02d}m"
        )
        unit_rate = (
            jb.unit_net_sale_price
            if project_breakdown.gst_mode == GstMode.EXCLUSIVE.value
            else jb.unit_final_price
        )
        line_total = (
            jb.net_sale_price
            if project_breakdown.gst_mode == GstMode.EXCLUSIVE.value
            else jb.final_quote_price
        )
        vals = [idx, job_in.part_name, spec, jb.quantity, unit_rate, line_total]
        for col_i, val in enumerate(vals, start=1):
            c = ws.cell(row=row, column=col_i, value=val)
            c.font = _REGULAR_FONT
            c.border = _CELL_BORDER
            if col_i in (5, 6):
                c.number_format = _INR_FORMAT
                c.alignment = Alignment(horizontal="right")
            elif col_i in (1, 4):
                c.alignment = Alignment(horizontal="center")
        row += 1

    row += 1
    summary_rows: list[tuple[str, float, bool]] = []
    if project_breakdown.project_percent_discount_amount > 0:
        summary_rows.append(
            (
                f"Project Discount ({project_breakdown.project_discount_percent:g}%)",
                -project_breakdown.project_percent_discount_amount,
                False,
            )
        )
    if project_breakdown.project_direct_discount_amount > 0:
        summary_rows.append(
            ("Direct Project Discount (₹)", -project_breakdown.project_direct_discount_amount, False)
        )
    summary_rows.append(("Taxable Subtotal", project_breakdown.net_sale_price, True))
    if project_breakdown.gst_type == GstType.CGST_SGST.value:
        summary_rows.append((f"CGST ({project_breakdown.cgst_rate_percent:g}%)", project_breakdown.cgst_amount, False))
        summary_rows.append((f"SGST ({project_breakdown.sgst_rate_percent:g}%)", project_breakdown.sgst_amount, False))
    else:
        summary_rows.append((f"IGST ({project_breakdown.igst_rate_percent:g}%)", project_breakdown.igst_amount, False))
    summary_rows.append(("GRAND TOTAL", project_breakdown.final_quote_price, True))

    for label, amount, is_bold in summary_rows:
        lbl_cell = ws.cell(row=row, column=5, value=label)
        val_cell = ws.cell(row=row, column=6, value=amount)
        lbl_cell.font = _BOLD_FONT if is_bold else _REGULAR_FONT
        val_cell.font = _BOLD_FONT if is_bold else _REGULAR_FONT
        val_cell.number_format = _INR_FORMAT
        val_cell.alignment = Alignment(horizontal="right")
        lbl_cell.border = _CELL_BORDER
        val_cell.border = _CELL_BORDER
        if label == "GRAND TOTAL":
            lbl_cell.fill = _TOTAL_FILL
            val_cell.fill = _TOTAL_FILL
        row += 1

    _auto_fit_columns(ws)

    # Sheet 2: Detailed Production Cost Breakup (only included when NOT hidden for customers)
    if show_details:
        ws_cost = wb.create_sheet(title="Detailed Cost Breakup")
        cost_headers = [
            "Job #",
            "Part Name",
            "Qty",
            "Material (₹)",
            "Electricity (₹)",
            "Depreciation (₹)",
            "Maintenance (₹)",
            "Software Overhead (₹)",
            "Failure Risk (₹)",
            "Labor & Setup (₹)",
            "Post-Processing (₹)",
            "Packaging & Ship (₹)",
            "Misc Items (₹)",
            "Base Cost / Batch (₹)",
            "Strategy",
            "Profit (₹)",
            "Net Sale (₹)",
        ]
        for col_i, h in enumerate(cost_headers, start=1):
            cell = ws_cost.cell(row=1, column=col_i, value=h)
            cell.font = _WHITE_BOLD
            cell.fill = _HEADER_FILL
            cell.border = _CELL_BORDER

        for idx, (job_in, jb) in enumerate(
            zip(project_input.jobs, project_breakdown.job_breakdowns), start=1
        ):
            r = idx + 1
            q = jb.quantity
            row_vals = [
                idx,
                job_in.part_name,
                q,
                round(jb.material_cost * q, 2),
                round(jb.electricity_cost * q, 2),
                round(jb.depreciation_cost * q, 2),
                round(jb.maintenance_cost * q, 2),
                round(jb.software_overhead_cost * q, 2),
                round(jb.failure_risk_cost * q, 2),
                round(jb.labor_setup_cost * q, 2),
                round(jb.post_processing_cost * q, 2),
                round(jb.packaging_shipping_cost * q, 2),
                round(jb.other_production_cost * q, 2),
                jb.batch_base_production_cost,
                f"{job_in.pricing_strategy} ({jb.effective_multiplier:.2f}x)",
                jb.total_profit,
                jb.net_sale_price,
            ]
            for col_i, val in enumerate(row_vals, start=1):
                c = ws_cost.cell(row=r, column=col_i, value=val)
                c.font = _REGULAR_FONT
                c.border = _CELL_BORDER
                if col_i in (4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 16, 17):
                    c.number_format = _INR_FORMAT
                    c.alignment = Alignment(horizontal="right")

        # Project Totals Row
        tr = len(project_input.jobs) + 2
        total_vals = [
            "",
            "PROJECT TOTAL",
            project_breakdown.total_units_count,
            project_breakdown.total_material_cost,
            project_breakdown.total_electricity_cost,
            project_breakdown.total_depreciation_cost,
            project_breakdown.total_maintenance_cost,
            project_breakdown.total_software_overhead_cost,
            project_breakdown.total_failure_risk_cost,
            project_breakdown.total_labor_setup_cost,
            project_breakdown.total_post_processing_cost,
            project_breakdown.total_packaging_shipping_cost,
            project_breakdown.total_other_production_cost,
            project_breakdown.total_base_production_cost,
            f"Margin {project_breakdown.effective_margin_percent:.1f}%",
            project_breakdown.total_profit,
            project_breakdown.net_sale_price,
        ]
        for col_i, val in enumerate(total_vals, start=1):
            c = ws_cost.cell(row=tr, column=col_i, value=val)
            c.font = _BOLD_FONT
            c.fill = _TOTAL_FILL
            c.border = _CELL_BORDER
            if col_i in (4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 16, 17):
                c.number_format = _INR_FORMAT
                c.alignment = Alignment(horizontal="right")

        _auto_fit_columns(ws_cost)

    wb.save(str(dest))
    return dest


def export_quotes_history_to_json(
    output_path: Path | str,
    quotes: list[QuoteRecord],
    business: BusinessProfile,
) -> Path:
    """Export all filtered quotes from History to a structured JSON archive."""
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    items = []
    for q in quotes:
        items.append(
            {
                "quote_number": q.quote_number,
                "status": q.status,
                "created_at": q.created_at,
                "valid_until": q.valid_until,
                "project_or_part": q.part_name,
                "jobs_count": q.job_count,
                "total_units": q.quantity,
                "customer": _customer_dict(q),
                "base_production_cost": q.base_production_cost,
                "discount_percent": q.bulk_discount_percent,
                "direct_discount_amount": q.direct_discount_amount,
                "net_sale_price": q.net_sale_price,
                "gst_mode": q.gst_mode,
                "gst_type": q.gst_type,
                "gst_rate_percent": q.gst_rate_percent,
                "cgst_amount": q.cgst_amount,
                "sgst_amount": q.sgst_amount,
                "igst_amount": q.igst_amount,
                "total_tax_amount": q.total_tax_amount,
                "final_quote_price": q.final_quote_price,
                "notes": q.notes,
            }
        )
    payload = {
        "schema_version": 2,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "company_name": business.company_name,
        "quote_count": len(items),
        "quotes": items,
    }
    dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return dest


def export_quotes_history_to_excel(
    output_path: Path | str,
    quotes: list[QuoteRecord],
    business: BusinessProfile,
) -> Path:
    """Export all filtered quotes from History into a formatted Excel (.xlsx) report."""
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Quotes History"

    headers = [
        "Quote #",
        "Date",
        "Status",
        "Project / Part",
        "Jobs",
        "Total Qty",
        "Customer Name",
        "Company",
        "Mobile",
        "Email",
        "GSTIN",
        "Billing Address",
        "Shipping Address",
        "Base Cost (₹)",
        "Net Sale (₹)",
        "GST %",
        "Tax (₹)",
        "Grand Total (₹)",
    ]
    for col_i, h in enumerate(headers, start=1):
        c = ws.cell(row=1, column=col_i, value=h)
        c.font = _WHITE_BOLD
        c.fill = _HEADER_FILL
        c.border = _CELL_BORDER

    for r_idx, q in enumerate(quotes, start=2):
        cust = _customer_dict(q)
        vals = [
            q.quote_number,
            q.created_at[:10] if q.created_at else "",
            q.status,
            q.part_name,
            q.job_count,
            q.quantity,
            cust["name"],
            cust["company"],
            cust["mobile"],
            cust["email"],
            cust["gstin"],
            cust["billing_address"],
            cust["shipping_address"],
            q.base_production_cost,
            q.net_sale_price,
            q.gst_rate_percent,
            q.total_tax_amount,
            q.final_quote_price,
        ]
        for col_i, val in enumerate(vals, start=1):
            c = ws.cell(row=r_idx, column=col_i, value=val)
            c.font = _REGULAR_FONT
            c.border = _CELL_BORDER
            if col_i in (14, 15, 17, 18):
                c.number_format = _INR_FORMAT
                c.alignment = Alignment(horizontal="right")

    _auto_fit_columns(ws)
    wb.save(str(dest))
    return dest
