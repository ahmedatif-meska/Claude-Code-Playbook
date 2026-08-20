"""System tray icon: the app's normal home.

Left-click toggles pause (the fastest way back to a normal mouse); right-click
opens the menu.
"""
from __future__ import annotations

import logging

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

from . import APP_NAME, __version__
from .engine import Status
from .hotkey import describe
from .ui.icons import tray_icon

log = logging.getLogger(__name__)


class KaffTray(QSystemTrayIcon):
    toggle_pause_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    calibrate_requested = pyqtSignal()
    hud_toggled = pyqtSignal(bool)
    quit_requested = pyqtSignal()

    def __init__(self, config, parent=None) -> None:
        super().__init__(parent)
        self._state = "active"
        self.setIcon(tray_icon("active"))

        menu = QMenu()
        self.action_pause = QAction("Pause", menu)
        self.action_pause.triggered.connect(self.toggle_pause_requested.emit)
        menu.addAction(self.action_pause)
        menu.addSeparator()

        act_settings = QAction("Settings...", menu)
        act_settings.triggered.connect(self.settings_requested.emit)
        menu.addAction(act_settings)

        act_calibrate = QAction("Calibrate...", menu)
        act_calibrate.triggered.connect(self.calibrate_requested.emit)
        menu.addAction(act_calibrate)

        self.action_hud = QAction("Show HUD overlay", menu)
        self.action_hud.setCheckable(True)
        self.action_hud.setChecked(config.ui.hud)
        self.action_hud.toggled.connect(self.hud_toggled.emit)
        menu.addAction(self.action_hud)

        menu.addSeparator()
        act_quit = QAction("Quit Kaff", menu)
        act_quit.triggered.connect(self.quit_requested.emit)
        menu.addAction(act_quit)

        self.setContextMenu(menu)
        self._menu = menu
        self.activated.connect(self._on_activated)
        self.update_status(Status(), config)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_pause_requested.emit()
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.settings_requested.emit()

    # -- state -------------------------------------------------------------

    def update_status(self, status: Status, config) -> None:
        if status.error:
            state, headline = "error", f"Error: {status.error}"
        elif status.paused:
            state, headline = "paused", "Paused"
        else:
            state = "active"
            headline = "Tracking your hand" if status.hand_detected else "Looking for a hand"

        if state != self._state:
            self._state = state
            self.setIcon(tray_icon(state))

        self.action_pause.setText("Resume" if status.paused else "Pause")
        self.setToolTip(
            f"{APP_NAME} {__version__} - {headline}\n"
            f"Gesture: {status.gesture} | {status.fps:.0f} fps\n"
            f"{describe(config.hotkeys.pause)} to pause or resume"
        )

    def set_hud_checked(self, checked: bool) -> None:
        self.action_hud.blockSignals(True)
        self.action_hud.setChecked(checked)
        self.action_hud.blockSignals(False)

    def notify(self, title: str, message: str) -> None:
        try:
            self.showMessage(title, message, tray_icon(self._state), 4000)
        except Exception:  # pragma: no cover - notifications are best effort
            log.debug("tray notification failed", exc_info=True)
