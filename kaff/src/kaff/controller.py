"""Translates gesture events into real OS mouse actions via pynput."""
from __future__ import annotations

import ctypes
import logging
import threading

from pynput.mouse import Button, Controller as PynputMouse

from .gestures import Event, EventKind

log = logging.getLogger(__name__)

# GetSystemMetrics indices for the virtual desktop (all monitors combined).
SM_CXSCREEN, SM_CYSCREEN = 0, 1
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79


def enable_dpi_awareness() -> None:
    """Report physical pixels on scaled displays.

    Without this, cursor coordinates on a 150% display are silently rescaled by
    Windows and the pointer lands in the wrong place.
    """
    try:
        # -4 = PER_MONITOR_AWARE_V2
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:  # pragma: no cover - non-Windows
                log.debug("could not set DPI awareness")


def screen_bounds(mode: str = "primary") -> tuple[int, int, int, int]:
    """Return (left, top, width, height) in physical pixels."""
    try:
        gsm = ctypes.windll.user32.GetSystemMetrics
        if mode == "all":
            left = gsm(SM_XVIRTUALSCREEN)
            top = gsm(SM_YVIRTUALSCREEN)
            width = gsm(SM_CXVIRTUALSCREEN)
            height = gsm(SM_CYVIRTUALSCREEN)
            if width > 0 and height > 0:
                return left, top, width, height
        return 0, 0, gsm(SM_CXSCREEN), gsm(SM_CYSCREEN)
    except Exception:  # pragma: no cover - non-Windows fallback
        return 0, 0, 1920, 1080


def _click_sound() -> None:
    def beep() -> None:
        try:
            import winsound

            winsound.MessageBeep(winsound.MB_OK)
        except Exception:
            pass

    threading.Thread(target=beep, daemon=True).start()


class MouseController:
    """Applies semantic events to the OS cursor.

    Also owns the invariant that matters most for safety: whatever happens
    upstream, a held button is always released (see :meth:`release_all`).
    """

    def __init__(self, cursor_cfg, ui_cfg) -> None:
        self.cursor = cursor_cfg
        self.ui = ui_cfg
        self._mouse = PynputMouse()
        self._dragging = False
        self._last_pos: tuple[int, int] | None = None
        self.refresh_screen()

    def apply_config(self, cursor_cfg, ui_cfg) -> None:
        self.cursor = cursor_cfg
        self.ui = ui_cfg
        self.refresh_screen()

    def refresh_screen(self) -> None:
        self.origin_x, self.origin_y, self.screen_w, self.screen_h = screen_bounds(
            self.cursor.screen
        )

    @property
    def is_dragging(self) -> bool:
        return self._dragging

    # -- event dispatch ----------------------------------------------------

    def handle(self, event: Event) -> None:
        try:
            if event.kind is EventKind.MOVE:
                self.move_normalized(*event.value)
            elif event.kind is EventKind.CLICK_LEFT:
                self.click(Button.left)
            elif event.kind is EventKind.CLICK_RIGHT:
                self.click(Button.right)
            elif event.kind is EventKind.DOUBLE_CLICK:
                # Completes the pair started by the preceding CLICK_LEFT.
                self.click(Button.left)
            elif event.kind is EventKind.DRAG_START:
                self.drag_start()
            elif event.kind is EventKind.DRAG_END:
                self.drag_end()
            elif event.kind is EventKind.SCROLL:
                self.scroll(event.value)
        except Exception:
            log.exception("failed to apply %s", event)

    # -- primitives --------------------------------------------------------

    def move_normalized(self, nx: float, ny: float) -> None:
        x = int(self.origin_x + nx * (self.screen_w - 1))
        y = int(self.origin_y + ny * (self.screen_h - 1))
        if self._last_pos is not None:
            dead = self.cursor.dead_zone * max(self.screen_w, self.screen_h)
            if abs(x - self._last_pos[0]) < dead and abs(y - self._last_pos[1]) < dead:
                return
        self._last_pos = (x, y)
        self._mouse.position = (x, y)

    def click(self, button: Button) -> None:
        self._mouse.click(button)
        if self.ui.click_sound:
            _click_sound()
        log.debug("click %s", button)

    def drag_start(self) -> None:
        if not self._dragging:
            self._mouse.press(Button.left)
            self._dragging = True
            log.info("drag start")

    def drag_end(self) -> None:
        if self._dragging:
            self._mouse.release(Button.left)
            self._dragging = False
            log.info("drag end")

    def scroll(self, ticks: int) -> None:
        if ticks:
            self._mouse.scroll(0, ticks)

    def release_all(self) -> None:
        """Unconditional safety valve - called on pause, camera loss and exit."""
        try:
            if self._dragging:
                self._mouse.release(Button.left)
                log.info("released held button")
        except Exception:  # pragma: no cover - defensive
            log.exception("failed to release mouse button")
        finally:
            self._dragging = False
            self._last_pos = None
