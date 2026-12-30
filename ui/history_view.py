"""Searchable, filterable Quote History view with Reload, Duplicate, Status, and PDF/Excel/JSON Export."""

from __future__ import annotations

import flet as ft

from models.entities import GstType, QuoteRecord, QuoteStatus
from services.pricing_service import format_inr
from ui.components import show_confirm_dialog, status_chip_color
from ui.state import AppController


class HistoryView:
    """Displays saved quotes with search, status filter, reload, duplicate, and PDF/Excel/JSON export."""

    def __init__(self, controller: AppController) -> None:
        self.ctrl = controller
        self._last_filtered_quotes: list[QuoteRecord] = []

        self.search_tf = ft.TextField(
            label="Search quotes (Quote #, Customer, Company, Project/Part...)",
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            border_radius=ft.BorderRadius.all(10),
            on_change=lambda _: self.refresh(),
            expand=True,
        )
        self.status_filter_dd = ft.Dropdown(
            label="Status",
            value="All",
            dense=True,
            width=175,
            border_radius=ft.BorderRadius.all(10),
            options=[
                ft.DropdownOption(key="All", text="All Statuses"),
                ft.DropdownOption(key=QuoteStatus.DRAFT.value, text=QuoteStatus.DRAFT.value),
                ft.DropdownOption(key=QuoteStatus.SENT.value, text=QuoteStatus.SENT.value),
                ft.DropdownOption(key=QuoteStatus.APPROVED.value, text=QuoteStatus.APPROVED.value),
            ],
            on_select=lambda _: self.refresh(),
        )
        self.summary_text = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.quotes_col = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)

        self.root = ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            content=ft.Column(
                [
                    ft.Row([self.search_tf, self.status_filter_dd], spacing=10),
                    ft.Row(
                        [
                            self.summary_text,
                            ft.Row(
                                [
                                    ft.OutlinedButton(
                                        content="Export All Excel",
                                        icon=ft.Icons.TABLE_CHART_OUTLINED,
                                        on_click=self._on_export_all_excel,
                                    ),
                                    ft.OutlinedButton(
                                        content="Export All JSON",
                                        icon=ft.Icons.DATA_OBJECT_ROUNDED,
                                        on_click=self._on_export_all_json,
                                    ),
                                ],
                                spacing=8,
                                tight=True,
                            ),
                        ],
                        wrap=True,
                        spacing=12,
                        run_spacing=8,
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.quotes_col,
                ],
                spacing=10,
                expand=True,
            ),
            expand=True,
        )
        self.refresh(update_ui=False)

    def refresh(self, update_ui: bool = True) -> None:
        search = self.search_tf.value or ""
        status = self.status_filter_dd.value or "All"
        quotes = self.ctrl.quotes.list_all(search=search, status=status)
        self._last_filtered_quotes = quotes
        sym = self.ctrl.get_business_profile().currency_symbol

        total_value = sum(q.final_quote_price for q in quotes)
        self.summary_text.value = (
            f"Showing {len(quotes)} quote{'s' if len(quotes) != 1 else ''}  •  "
            f"Combined Quoted Value: {format_inr(total_value, sym)}"
        )

        if not quotes:
            self.quotes_col.controls = [
                ft.Container(
                    padding=ft.Padding.all(32),
                    alignment=ft.Alignment.CENTER,
                    content=ft.Column(
                        [
                            ft.Icon(ft.Icons.RECEIPT_LONG_OUTLINED, size=48, color=ft.Colors.ON_SURFACE_VARIANT),
                            ft.Text("No saved quotes yet.", size=16, weight=ft.FontWeight.W_600),
                            ft.Text(
                                "Create a quote in the Calculator tab and click 'Save Quote' to track history here.",
                                size=12,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=6,
                    ),
                )
            ]
        else:
            self.quotes_col.controls = [self._build_quote_card(q, sym) for q in quotes]

        if update_ui:
            try:
                self.ctrl.page.update()
            except Exception:
                pass

    def _build_quote_card(self, q: QuoteRecord, sym: str) -> ft.Card:
        cust = q.customer_name or q.customer_company or "No Customer Info"
        if q.customer_name and q.customer_company:
            cust = f"{q.customer_name} ({q.customer_company})"
        tax_label = (
            f"CGST+SGST {q.gst_rate_percent:g}%"
            if q.gst_type == GstType.CGST_SGST.value
            else f"IGST {q.gst_rate_percent:g}%"
        )
        jobs_tag = f"{q.job_count} job{'s' if q.job_count != 1 else ''}"

        status_dd = ft.Dropdown(
            value=q.status,
            dense=True,
            width=135,
            border_radius=ft.BorderRadius.all(8),
            options=[ft.DropdownOption(key=s.value, text=s.value) for s in QuoteStatus],
            on_select=lambda e, qid=q.id: self._on_status_change(qid, e.control.value),
        )

        return ft.Card(
            elevation=1,
            content=ft.Container(
                padding=ft.Padding.all(14),
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Column(
                                    [
                                        ft.Row(
                                            [
                                                ft.Text(q.quote_number, size=14, weight=ft.FontWeight.BOLD, color=ft.Colors.PRIMARY),
                                                ft.Container(
                                                    padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                                                    border_radius=ft.BorderRadius.all(12),
                                                    bgcolor=status_chip_color(q.status),
                                                    content=ft.Text(q.status.upper(), size=10, color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD),
                                                ),
                                                ft.Container(
                                                    padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                                                    border_radius=ft.BorderRadius.all(12),
                                                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                                                    content=ft.Text(jobs_tag, size=10, weight=ft.FontWeight.W_600),
                                                ),
                                                ft.Text(q.created_at[:16].replace("T", " "), size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                                            ],
                                            wrap=True,
                                            spacing=8,
                                        ),
                                        ft.Text(f"{q.part_name}  •  {cust}", size=14, weight=ft.FontWeight.W_600),
                                        ft.Text(
                                            f"{q.printer_name} | {q.filament_name} | Total Qty: {q.quantity} | {tax_label}",
                                            size=12,
                                            color=ft.Colors.ON_SURFACE_VARIANT,
                                        ),
                                    ],
                                    spacing=3,
                                    expand=True,
                                ),
                                ft.Column(
                                    [
                                        ft.Text(format_inr(q.final_quote_price, sym), size=18, weight=ft.FontWeight.BOLD),
                                        ft.Text(
                                            f"Tax: {format_inr(q.total_tax_amount, sym)}",
                                            size=11,
                                            color=ft.Colors.ON_SURFACE_VARIANT,
                                        ),
                                    ],
                                    horizontal_alignment=ft.CrossAxisAlignment.END,
                                    spacing=2,
                                ),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.START,
                        ),
                        ft.Divider(height=8, color=ft.Colors.OUTLINE_VARIANT),
                        ft.Row(
                            [
                                status_dd,
                                ft.Row(
                                    [
                                        ft.OutlinedButton(
                                            content="Reload",
                                            icon=ft.Icons.OPEN_IN_NEW_ROUNDED,
                                            on_click=lambda _e, item=q: self._on_reload(item),
                                        ),
                                        ft.OutlinedButton(
                                            content="Duplicate",
                                            icon=ft.Icons.COPY_ALL_OUTLINED,
                                            on_click=lambda _e, qid=q.id: self._on_duplicate(qid),
                                        ),
                                        ft.FilledButton(
                                            content="PDF",
                                            icon=ft.Icons.PICTURE_AS_PDF_ROUNDED,
                                            on_click=lambda _e, item=q: self._on_export_pdf(item),
                                        ),
                                        ft.OutlinedButton(
                                            content="Excel",
                                            icon=ft.Icons.TABLE_CHART_OUTLINED,
                                            on_click=lambda _e, item=q: self._on_export_excel(item),
                                        ),
                                        ft.OutlinedButton(
                                            content="JSON",
                                            icon=ft.Icons.DATA_OBJECT_ROUNDED,
                                            on_click=lambda _e, item=q: self._on_export_json(item),
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.SHARE_ROUNDED,
                                            tooltip="Share / Print PDF",
                                            on_click=lambda _e, item=q: self._on_share_pdf(item),
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.DELETE_OUTLINE,
                                            icon_color=ft.Colors.ERROR,
                                            tooltip="Delete Quote",
                                            on_click=lambda _e, item=q: self._confirm_delete(item),
                                        ),
                                    ],
                                    wrap=True,
                                    spacing=6,
                                ),
                            ],
                            wrap=True,
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    ],
                    spacing=8,
                ),
            ),
        )

    def _on_status_change(self, quote_id: int | None, new_status: str | None) -> None:
        if quote_id is None or not new_status:
            return
        self.ctrl.quotes.update_status(quote_id, new_status)
        self.refresh()
        self.ctrl.notify(f"Updated quote status to {new_status}.")

    def _on_reload(self, quote: QuoteRecord) -> None:
        self.ctrl.on_load_quote(quote)
        self.ctrl.navigate_to(0)

    def _on_duplicate(self, quote_id: int | None) -> None:
        if quote_id is None:
            return
        prefix = self.ctrl.get_business_profile().quote_prefix
        dup = self.ctrl.quotes.duplicate(quote_id, prefix=prefix)
        self.refresh()
        self.ctrl.notify(f"Duplicated quote as {dup.quote_number}.")

    async def _on_export_pdf(self, quote: QuoteRecord) -> None:
        await self.ctrl.export_pdf_interactive(quote)

    async def _on_export_excel(self, quote: QuoteRecord) -> None:
        await self.ctrl.export_excel_interactive(quote)

    async def _on_export_json(self, quote: QuoteRecord) -> None:
        await self.ctrl.export_json_interactive(quote)

    async def _on_export_all_excel(self, _e=None) -> None:
        if not self._last_filtered_quotes:
            self.ctrl.notify("No quotes to export.", error=True)
            return
        await self.ctrl.export_history_excel_interactive(self._last_filtered_quotes)

    async def _on_export_all_json(self, _e=None) -> None:
        if not self._last_filtered_quotes:
            self.ctrl.notify("No quotes to export.", error=True)
            return
        await self.ctrl.export_history_json_interactive(self._last_filtered_quotes)

    async def _on_share_pdf(self, quote: QuoteRecord) -> None:
        await self.ctrl.share_or_print_pdf(quote)

    def _confirm_delete(self, quote: QuoteRecord) -> None:
        show_confirm_dialog(
            self.ctrl.page,
            "Delete Saved Quote",
            f"Permanently delete quote {quote.quote_number} ({quote.part_name})?",
            on_confirm=lambda: self._delete_quote(quote.id),
        )

    def _delete_quote(self, quote_id: int | None) -> None:
        if quote_id is None:
            return
        self.ctrl.quotes.delete(quote_id)
        self.refresh()
        self.ctrl.notify("Quote deleted.")
