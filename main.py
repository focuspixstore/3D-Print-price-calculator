"""PrintQuote 3D — Cross-Platform 3D Print Cost Calculator & Quote Generator (Flet 1.2.1)."""

from __future__ import annotations

import flet as ft

from ui.calculator_view import CalculatorView
from ui.history_view import HistoryView
from ui.profiles_view import ProfilesView
from ui.settings_view import SettingsView
from ui.state import AppController


def build_app(page: ft.Page) -> AppController:
    """Configure page theme, adaptive desktop/mobile navigation, and mount all views."""
    page.title = "Print Quote 3D - Price Estimate"
    if hasattr(page, "window") and page.window is not None:
        page.window.icon = "icon.ico"
    page.padding = 0
    page.theme = ft.Theme(color_scheme_seed=ft.Colors.TEAL, use_material3=True)
    page.dark_theme = ft.Theme(color_scheme_seed=ft.Colors.TEAL, use_material3=True)

    controller = AppController(page)

    saved_theme = controller.settings.get("theme_mode", "system")
    if saved_theme == "dark":
        page.theme_mode = ft.ThemeMode.DARK
    elif saved_theme == "light":
        page.theme_mode = ft.ThemeMode.LIGHT
    else:
        page.theme_mode = ft.ThemeMode.SYSTEM

    calc_view = CalculatorView(controller)
    profiles_view = ProfilesView(controller)
    history_view = HistoryView(controller)
    settings_view = SettingsView(controller)

    views = [
        calc_view.root,
        profiles_view.root,
        history_view.root,
        settings_view.root,
    ]
    current_index = {"value": 0}

    body_host = ft.Container(content=views[0], expand=True)

    # Theme toggle button
    def theme_icon() -> ft.Icons:
        if page.theme_mode == ft.ThemeMode.DARK:
            return ft.Icons.LIGHT_MODE_OUTLINED
        return ft.Icons.DARK_MODE_OUTLINED

    theme_btn = ft.IconButton(
        icon=theme_icon(),
        tooltip="Toggle Light / Dark Mode",
    )

    def toggle_theme(_e=None) -> None:
        if page.theme_mode == ft.ThemeMode.DARK:
            page.theme_mode = ft.ThemeMode.LIGHT
            controller.settings.set("theme_mode", "light")
        else:
            page.theme_mode = ft.ThemeMode.DARK
            controller.settings.set("theme_mode", "dark")
        theme_btn.icon = theme_icon()
        page.update()

    theme_btn.on_click = toggle_theme

    page.appbar = ft.AppBar(
        leading=ft.Container(
            padding=ft.Padding.only(left=10, top=8, bottom=8, right=2),
            alignment=ft.Alignment.CENTER,
            content=ft.Image(
                src="icon.png",
                width=32,
                height=32,
                fit=ft.BoxFit.CONTAIN,
                border_radius=ft.BorderRadius.all(8),
                semantics_label="PrintQuote 3D App Icon",
            ),
        ),
        leading_width=46,
        title=ft.Row(
            [
                ft.Text("PrintQuote 3D", weight=ft.FontWeight.BOLD, size=18),
                ft.Text(
                    "Cost Calculator & GST Quoter",
                    size=12,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                ),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        actions=[theme_btn],
        elevation=1,
    )

    nav_rail = ft.NavigationRail(
        selected_index=0,
        label_type=ft.NavigationRailLabelType.ALL,
        min_width=84,
        group_alignment=-0.9,
        destinations=[
            ft.NavigationRailDestination(
                icon=ft.Icons.CALCULATE_OUTLINED,
                selected_icon=ft.Icons.CALCULATE,
                label="Calculator",
            ),
            ft.NavigationRailDestination(
                icon=ft.Icons.INVENTORY_2_OUTLINED,
                selected_icon=ft.Icons.INVENTORY_2,
                label="Profiles",
            ),
            ft.NavigationRailDestination(
                icon=ft.Icons.HISTORY_OUTLINED,
                selected_icon=ft.Icons.HISTORY,
                label="History",
            ),
            ft.NavigationRailDestination(
                icon=ft.Icons.SETTINGS_OUTLINED,
                selected_icon=ft.Icons.SETTINGS,
                label="Settings",
            ),
        ],
    )

    nav_bar = ft.NavigationBar(
        selected_index=0,
        destinations=[
            ft.NavigationBarDestination(
                icon=ft.Icons.CALCULATE_OUTLINED,
                selected_icon=ft.Icons.CALCULATE,
                label="Calculator",
            ),
            ft.NavigationBarDestination(
                icon=ft.Icons.INVENTORY_2_OUTLINED,
                selected_icon=ft.Icons.INVENTORY_2,
                label="Profiles",
            ),
            ft.NavigationBarDestination(
                icon=ft.Icons.HISTORY_OUTLINED,
                selected_icon=ft.Icons.HISTORY,
                label="History",
            ),
            ft.NavigationBarDestination(
                icon=ft.Icons.SETTINGS_OUTLINED,
                selected_icon=ft.Icons.SETTINGS,
                label="Settings",
            ),
        ],
    )

    rail_divider = ft.VerticalDivider(width=1)

    def switch_tab(index: int) -> None:
        idx = max(0, min(len(views) - 1, int(index)))
        current_index["value"] = idx
        nav_rail.selected_index = idx
        nav_bar.selected_index = idx
        body_host.content = views[idx]
        if idx == 0:
            calc_view.refresh_profiles_and_defaults(apply_defaults=False)
        elif idx == 1:
            profiles_view.refresh(update_ui=False)
        elif idx == 2:
            history_view.refresh(update_ui=False)
        elif idx == 3:
            settings_view.refresh(update_ui=False)
        page.update()

    nav_rail.on_change = lambda e: switch_tab(e.control.selected_index)
    nav_bar.on_change = lambda e: switch_tab(e.control.selected_index)

    controller.navigate_to = switch_tab
    controller.on_load_quote = calc_view.load_quote
    controller.on_default_changed = calc_view.apply_default_profile
    controller.on_data_changed.extend(
        [
            lambda: calc_view.refresh_profiles_and_defaults(apply_defaults=False),
            lambda: profiles_view.refresh(update_ui=False),
            lambda: history_view.refresh(update_ui=False),
            lambda: settings_view.refresh(update_ui=False),
        ]
    )

    desktop_row = ft.Row(
        [nav_rail, rail_divider, body_host],
        expand=True,
        spacing=0,
    )

    def apply_responsive_layout(_e=None) -> None:
        width = page.width or 1200
        is_compact = width < 900
        nav_rail.visible = not is_compact
        rail_divider.visible = not is_compact
        page.navigation_bar = nav_bar if is_compact else None
        try:
            page.update()
        except Exception:
            pass

    page.on_resize = apply_responsive_layout
    page.add(desktop_row)
    apply_responsive_layout()
    return controller


def main(page: ft.Page) -> None:
    build_app(page)


if __name__ == "__main__":
    ft.run(main, assets_dir="assets")
