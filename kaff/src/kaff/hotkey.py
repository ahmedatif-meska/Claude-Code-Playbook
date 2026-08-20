"""Global pause hotkey.

The pause shortcut is an accessibility guarantee: whatever the camera thinks it
sees, one keystroke always hands the mouse back to the user.
"""
from __future__ import annotations

import logging
from typing import Callable

from pynput import keyboard

log = logging.getLogger(__name__)


class GlobalHotkey:
    def __init__(self, combo: str, callback: Callable[[], None]) -> None:
        self.combo = combo
        self.callback = callback
        self._listener: keyboard.GlobalHotKeys | None = None

    def start(self) -> bool:
        self.stop()
        try:
            self._listener = keyboard.GlobalHotKeys({self.combo: self._fire})
            self._listener.daemon = True
            self._listener.start()
            log.info("global hotkey registered: %s", self.combo)
            return True
        except Exception:
            log.exception("could not register hotkey %r", self.combo)
            self._listener = None
            return False

    def _fire(self) -> None:
        try:
            self.callback()
        except Exception:  # pragma: no cover - defensive
            log.exception("hotkey handler failed")

    def rebind(self, combo: str) -> bool:
        self.combo = combo
        return self.start()

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:  # pragma: no cover - defensive
                pass
            self._listener = None


def describe(combo: str) -> str:
    """Turn '<ctrl>+<alt>+k' into 'Ctrl + Alt + K' for display."""
    parts = [p.strip("<>") for p in combo.split("+") if p.strip()]
    return " + ".join(p.upper() if len(p) == 1 else p.capitalize() for p in parts)
