"""Kaff entrypoint: wires the engine, the tray, the hotkey and the windows.

The engine runs on its own thread; everything Qt happens on the main thread.
The two meet through EngineBridge, whose signals are queued across the thread
boundary by Qt.
"""
from __future__ import annotations

import argparse
import logging
import signal
import sys
import time

from . import APP_NAME, __version__
from .config import Config
from .controller import enable_dpi_awareness
from .engine import KaffEngine, Metrics, Status
from .logging_setup import setup_logging
from .paths import config_file

log = logging.getLogger("kaff")

SINGLE_INSTANCE_KEY = "kaff-single-instance-v1"


# ---------------------------------------------------------------- CLI mode


def run_cli(config: Config) -> int:
    """Headless mode: cursor and gestures, no tray and no windows."""
    engine = KaffEngine(config)
    stopping = {"flag": False}

    def handle_sigint(*_args) -> None:
        stopping["flag"] = True

    signal.signal(signal.SIGINT, handle_sigint)
    engine.start()
    print(f"{APP_NAME} {__version__} running (headless). Ctrl+C to quit.")
    try:
        while not stopping["flag"]:
            time.sleep(0.5)
            status = engine.status
            state = "ERROR" if status.error else ("paused" if status.paused else status.gesture)
            print(
                f"\r{state:<12} hand={'yes' if status.hand_detected else 'no ':<3} "
                f"{status.fps:5.1f} fps  {status.error or '':<40}",
                end="",
                flush=True,
            )
    finally:
        print()
        engine.stop()
    return 0


# ----------------------------------------------------------------- GUI app


def run_gui(config: Config) -> int:
    from PyQt6.QtCore import QObject, QTimer, pyqtSignal
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    from PyQt6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

    from .autostart import is_enabled as autostart_enabled
    from .hotkey import GlobalHotkey, describe
    from .tray import KaffTray
    from .ui.calibration_wizard import CalibrationWizard
    from .ui.hud import HudOverlay
    from .ui.icons import app_icon
    from .ui.settings_window import SettingsWindow

    class EngineBridge(QObject):
        """Marshals engine-thread callbacks onto the Qt thread."""

        status = pyqtSignal(object)
        metrics = pyqtSignal(object)
        frame = pyqtSignal(object)

    class KaffApp(QObject):
        def __init__(self, app: QApplication, cfg: Config) -> None:
            super().__init__()
            self.app = app
            self.cfg = cfg
            self.settings: SettingsWindow | None = None
            self.wizard: CalibrationWizard | None = None
            self.hud: HudOverlay | None = None
            self._pause_before_wizard = False

            self.bridge = EngineBridge()
            self.bridge.status.connect(self.on_status)
            self.bridge.metrics.connect(self.on_metrics)
            self.bridge.frame.connect(self.on_frame)

            self.engine = KaffEngine(
                cfg,
                on_status=self.bridge.status.emit,
                on_metrics=self.bridge.metrics.emit,
                on_frame=self.bridge.frame.emit,
            )

            self.tray = KaffTray(cfg)
            self.tray.toggle_pause_requested.connect(self.toggle_pause)
            self.tray.settings_requested.connect(self.show_settings)
            self.tray.calibrate_requested.connect(self.show_wizard)
            self.tray.hud_toggled.connect(self.set_hud)
            self.tray.quit_requested.connect(self.quit)
            self.tray.show()

            self.hotkey = GlobalHotkey(cfg.hotkeys.pause, self._hotkey_pressed)
            if not self.hotkey.start():
                self.tray.notify(
                    APP_NAME,
                    f"Could not register {describe(cfg.hotkeys.pause)}. "
                    "Pause from the tray icon instead.",
                )

            # Keep the stored autostart flag honest about the registry.
            self.cfg.ui.autostart = autostart_enabled()

            self.engine.start()
            if cfg.ui.hud:
                self.set_hud(True)

        # -- engine events ------------------------------------------------

        def on_status(self, status: Status) -> None:
            self.tray.update_status(status, self.cfg)
            if self.settings is not None and self.settings.isVisible():
                self.settings.update_status(status)

        def on_metrics(self, metrics: Metrics) -> None:
            if self.wizard is not None:
                self.wizard.on_metrics(metrics)
            if self.hud is not None and self.hud.isVisible():
                self.hud.update_metrics(
                    metrics, self.engine.is_paused, self.cfg.gestures.pinch_threshold
                )
            if self.settings is not None and self.settings.isVisible():
                self.settings.update_metrics(metrics)

        def on_frame(self, frame) -> None:
            if self.wizard is not None:
                self.wizard.on_frame(frame)

        # -- commands ------------------------------------------------------

        def _hotkey_pressed(self) -> None:
            # Hotkeys arrive on pynput's thread; bounce to the Qt thread.
            QTimer.singleShot(0, self.toggle_pause)

        def toggle_pause(self) -> None:
            if self.engine.is_locked:
                return  # calibration in progress
            self.engine.toggle_pause()
            self.tray.update_status(self.engine.status, self.cfg)

        def show_settings(self) -> None:
            if self.settings is None:
                self.settings = SettingsWindow(self.cfg)
                self.settings.config_changed.connect(self.apply_config)
                self.settings.calibrate_requested.connect(self.show_wizard)
            self.settings.show()
            self.settings.raise_()
            self.settings.activateWindow()
            self.engine.set_detail_enabled(True)

        def show_wizard(self) -> None:
            if self.wizard is not None:
                self.wizard.raise_()
                return
            self._pause_before_wizard = self.engine.is_paused
            self.engine.set_locked(True)      # observe only while calibrating
            self.engine.set_preview_enabled(True)

            self.wizard = CalibrationWizard(self.cfg)
            self.wizard.calibrated.connect(self.apply_config)
            self.wizard.finished.connect(self._wizard_closed)
            self.wizard.show()
            self.wizard.raise_()
            self.wizard.activateWindow()

        def _wizard_closed(self, _result: int) -> None:
            self.engine.set_preview_enabled(False)
            self.engine.set_detail_enabled(
                bool(self.hud and self.hud.isVisible())
                or bool(self.settings and self.settings.isVisible())
            )
            self.engine.set_locked(False)
            if self._pause_before_wizard:
                self.engine.pause()
            wizard, self.wizard = self.wizard, None
            if wizard is not None:
                wizard.deleteLater()
            self.tray.notify(APP_NAME, "Calibration saved. Your hand is the mouse.")

        def set_hud(self, enabled: bool) -> None:
            if enabled:
                if self.hud is None:
                    self.hud = HudOverlay()
                self.hud.move_to_corner()
                self.hud.show()
            elif self.hud is not None:
                self.hud.hide()
            self.cfg.ui.hud = enabled
            self.tray.set_hud_checked(enabled)
            self.engine.set_detail_enabled(
                enabled or bool(self.settings and self.settings.isVisible())
            )
            self.save_config()

        def apply_config(self, cfg: Config) -> None:
            rebind = cfg.hotkeys.pause != self.cfg.hotkeys.pause
            hud_changed = cfg.ui.hud != self.cfg.ui.hud
            self.cfg = cfg.copy()
            self.engine.update_config(self.cfg)
            if rebind and not self.hotkey.rebind(self.cfg.hotkeys.pause):
                self.tray.notify(APP_NAME, "That shortcut could not be registered.")
            if hud_changed:
                self.set_hud(self.cfg.ui.hud)
            if self.settings is not None:
                self.settings.apply_external_config(self.cfg)
            self.save_config()
            self.tray.update_status(self.engine.status, self.cfg)

        def save_config(self) -> None:
            try:
                self.cfg.save()
            except OSError:
                log.exception("could not save settings")

        def quit(self) -> None:
            log.info("shutting down")
            self.save_config()
            self.hotkey.stop()
            self.engine.stop()
            self.tray.hide()
            self.app.quit()

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(app_icon())

    # Single instance: a second launch just wakes the first one's settings.
    socket = QLocalSocket()
    socket.connectToServer(SINGLE_INSTANCE_KEY)
    if socket.waitForConnected(300):
        socket.write(b"show")
        socket.flush()
        socket.waitForBytesWritten(300)
        socket.disconnectFromServer()
        log.info("another instance is already running")
        return 0
    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    server = QLocalServer()
    server.listen(SINGLE_INSTANCE_KEY)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(
            None, APP_NAME, "No system tray is available, so Kaff cannot run here."
        )
        return 1

    kaff = KaffApp(app, config)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), kaff.show_settings()))

    if config.ui.first_run:
        # First launch: calibrate before anything can touch the cursor.
        kaff.show_wizard()
        kaff.tray.notify(
            APP_NAME,
            "Welcome to Kaff. Calibration takes about a minute - your camera never "
            "leaves this machine.",
        )

    return app.exec()


# -------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kaff", description=f"{APP_NAME} - your hand is the mouse.")
    parser.add_argument("--cli", action="store_true", help="run headless, without the tray UI")
    parser.add_argument("--calibrate", action="store_true", help="force the calibration wizard")
    parser.add_argument("--reset-config", action="store_true", help="restore default settings")
    parser.add_argument("--debug", action="store_true", help="verbose logging to stderr")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args = parser.parse_args(argv)

    setup_logging(args.debug)
    log.info("starting %s %s", APP_NAME, __version__)

    enable_dpi_awareness()

    if args.reset_config:
        config_file().unlink(missing_ok=True)
        log.info("configuration reset")

    config = Config.load()
    if args.calibrate:
        config.ui.first_run = True

    try:
        return run_cli(config) if args.cli else run_gui(config)
    except Exception:
        log.exception("fatal error")
        raise


if __name__ == "__main__":
    raise SystemExit(main())
