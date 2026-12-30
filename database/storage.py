"""Cross-platform persistent storage directory resolution for Desktop & Mobile."""

from __future__ import annotations

import os
from pathlib import Path

from platformdirs import user_data_dir

APP_NAME = "Print Quote 3D - Price Estimate"
APP_AUTHOR = "FocusPix"
DB_FILENAME = "printquote3d.db"


def get_app_data_dir() -> Path:
    """Return durable app-data directory that persists across app updates.

    Resolution order:
    1. PRINTQUOTE_DATA_DIR (explicit override for tests / portable runs)
    2. FLET_APP_STORAGE_DATA (injected by Flet on Android, iOS, and packaged desktop apps)
    3. platformdirs.user_data_dir (OS-native standard directory on Windows/macOS/Linux)
    """
    override = os.getenv("PRINTQUOTE_DATA_DIR")
    if override:
        base = Path(override)
    else:
        flet_data = os.getenv("FLET_APP_STORAGE_DATA")
        if flet_data:
            base = Path(flet_data)
        else:
            base = Path(user_data_dir(APP_NAME, APP_AUTHOR, roaming=True))

    base.mkdir(parents=True, exist_ok=True)
    return base


def get_db_path() -> Path:
    """Return full path to the local SQLite database file."""
    return get_app_data_dir() / DB_FILENAME


def get_exports_dir() -> Path:
    """Return directory for exported PDF quotes and temporary share files."""
    flet_temp = os.getenv("FLET_APP_STORAGE_TEMP")
    if flet_temp and not os.getenv("PRINTQUOTE_DATA_DIR"):
        path = Path(flet_temp) / "exports"
    else:
        path = get_app_data_dir() / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_logos_dir() -> Path:
    """Return durable directory for stored business logo images."""
    path = get_app_data_dir() / "logos"
    path.mkdir(parents=True, exist_ok=True)
    return path
