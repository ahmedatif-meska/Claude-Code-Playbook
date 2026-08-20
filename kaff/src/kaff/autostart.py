"""Optional 'start Kaff with Windows' support.

Implemented with the per-user Run key (HKCU), which needs no elevation and is
removed cleanly when the user turns the setting off or uninstalls.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from . import APP_NAME
from .paths import is_frozen

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _command() -> str:
    if is_frozen():
        return f'"{Path(sys.executable)}"'
    # Running from source: use pythonw.exe so no console window appears.
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else exe
    return f'"{interpreter}" -m kaff.main'


def is_enabled() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_NAME)
        return True
    except FileNotFoundError:
        return False
    except Exception:
        log.exception("could not read autostart state")
        return False


def set_enabled(enabled: bool) -> bool:
    """Enable or disable autostart. Returns the resulting state."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _command())
                log.info("autostart enabled")
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                    log.info("autostart disabled")
                except FileNotFoundError:
                    pass
        return enabled
    except Exception:
        log.exception("could not change autostart")
        return is_enabled()
