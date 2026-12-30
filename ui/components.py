"""Reusable Material 3 Flet 1.2.1 UI helper components and parsers."""

from __future__ import annotations

from typing import Callable

import flet as ft


def safe_float(value: str | float | int | None, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = str(value).strip().replace(",", "")
    if not cleaned:
        return default
    try:
        return float(cleaned)
    except ValueError:
        return default


def safe_int(value: str | float | int | None, default: int = 0) -> int:
    return int(round(safe_float(value, float(default))))


def illustration_banner(
    src: str,
    semantics_label: str,
    height: int = 165,
) -> ft.Container:
    """Render a responsive rounded visual header banner matching the #F3F7F8 artwork backdrop."""
    return ft.Container(
        height=height,
        padding=ft.Padding.symmetric(horizontal=8, vertical=4),
        border_radius=ft.BorderRadius.all(12),
        bgcolor="#F3F7F8",
        border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
        alignment=ft.Alignment.CENTER,
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        content=ft.Image(
            src=src,
            fit=ft.BoxFit.CONTAIN,
            semantics_label=semantics_label,
            filter_quality=ft.FilterQuality.MEDIUM,
        ),
    )


def section_card(
    title: str,
    icon: ft.Icons,
    content: ft.Control,
    subtitle: str | None = None,
    trailing: ft.Control | None = None,
    padding: int = 16,
    illustration_src: str | None = None,
    illustration_height: int = 165,
) -> ft.Card:
    """Render a consistent Material 3 elevated card with header icon, optional banner & title."""
    title_col_controls: list[ft.Control] = [
        ft.Text(title, size=15, weight=ft.FontWeight.W_600),
    ]
    if subtitle:
        title_col_controls.append(
            ft.Text(subtitle, size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        )

    header_controls: list[ft.Control] = [
        ft.Container(
            content=ft.Icon(icon, size=18, color=ft.Colors.PRIMARY),
            padding=ft.Padding.all(8),
            border_radius=ft.BorderRadius.all(10),
            bgcolor=ft.Colors.with_opacity(0.12, ft.Colors.PRIMARY),
        ),
        ft.Column(title_col_controls, spacing=1, expand=True),
    ]
    if trailing is not None:
        header_controls.append(trailing)

    body_controls: list[ft.Control] = [
        ft.Row(header_controls, spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ft.Divider(height=12, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
    ]
    if illustration_src:
        body_controls.append(
            illustration_banner(
                illustration_src,
                semantics_label=title,
                height=illustration_height,
            )
        )
    body_controls.append(content)

    return ft.Card(
        elevation=1,
        content=ft.Container(
            padding=ft.Padding.all(padding),
            content=ft.Column(
                body_controls,
                spacing=10,
            ),
        ),
    )


def numeric_field(
    label: str,
    value: float | int,
    on_change: Callable | None = None,
    prefix_text: str | None = None,
    suffix_text: str | None = None,
    col: dict[str, int] | int | None = None,
    dense: bool = True,
    decimals: int | None = None,
    read_only: bool = False,
    expand: bool | int | None = None,
) -> ft.TextField:
    """Create a clean numeric TextField compatible with Flet 1.2.1."""
    if decimals is None:
        text_val = f"{value:g}" if isinstance(value, float) else str(value)
    else:
        text_val = f"{float(value):.{decimals}f}"

    kwargs: dict[str, object] = {
        "label": label,
        "value": text_val,
        "keyboard_type": ft.KeyboardType.NUMBER,
        "dense": dense,
        "border_radius": ft.BorderRadius.all(10),
        "on_change": on_change,
        "read_only": read_only,
    }
    if prefix_text:
        kwargs["prefix"] = prefix_text
    if suffix_text:
        kwargs["suffix"] = suffix_text
    if col is not None:
        kwargs["col"] = col
    if expand is not None:
        kwargs["expand"] = expand
    return ft.TextField(**kwargs)


def breakdown_row(
    label: str,
    value_text: ft.Text,
    bold: bool = False,
    highlight_color: str | None = None,
) -> ft.Row:
    """Single key-value line item inside the Live Cost Breakdown card."""
    return ft.Row(
        [
            ft.Text(
                label,
                size=13 if not bold else 14,
                weight=ft.FontWeight.W_600 if bold else ft.FontWeight.NORMAL,
                color=highlight_color or (ft.Colors.ON_SURFACE if bold else ft.Colors.ON_SURFACE_VARIANT),
                expand=True,
            ),
            value_text,
        ],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def status_chip_color(status: str) -> str:
    if status == "Approved":
        return ft.Colors.GREEN_600
    if status == "Sent":
        return ft.Colors.BLUE_600
    return ft.Colors.AMBER_700


def show_confirm_dialog(
    page: ft.Page,
    title: str,
    message: str,
    confirm_label: str = "Delete",
    on_confirm: Callable[[], None] | None = None,
) -> None:
    """Display a modal confirmation dialog using Flet 1.2.1 page.show_dialog."""

    def close_dialog(_e=None) -> None:
        page.pop_dialog()
        page.update()

    def handle_confirm(_e=None) -> None:
        page.pop_dialog()
        if on_confirm:
            on_confirm()
        page.update()

    dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text(title, weight=ft.FontWeight.BOLD),
        content=ft.Text(message),
        actions=[
            ft.TextButton(content="Cancel", on_click=close_dialog),
            ft.FilledButton(
                content=confirm_label,
                bgcolor=ft.Colors.ERROR,
                color=ft.Colors.ON_ERROR,
                on_click=handle_confirm,
            ),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    page.show_dialog(dialog)
    page.update()
