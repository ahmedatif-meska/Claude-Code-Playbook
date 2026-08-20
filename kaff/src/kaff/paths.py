"""Filesystem locations for bundled resources and per-user data.

Works both when running from source and when frozen by PyInstaller.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_NAME


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def resource_path(relative: str) -> Path:
    """Resolve a path to a bundled resource (assets, models)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative
    # src/kaff/paths.py -> project root
    return Path(__file__).resolve().parents[2] / relative


def model_path() -> Path:
    return resource_path("assets/models/hand_landmarker.task")


def logo_path() -> Path:
    return resource_path("assets/logo.svg")


def icon_path() -> Path:
    return resource_path("assets/icon.ico")


def app_data_dir() -> Path:
    root = os.environ.get("APPDATA")
    base = Path(root) if root else Path.home() / "AppData" / "Roaming"
    d = base / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_file() -> Path:
    return app_data_dir() / "config.json"


def log_dir() -> Path:
    d = app_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d
