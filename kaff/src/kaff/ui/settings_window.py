"""Settings panel: General, Sensitivity, Gestures, Privacy, About.

Every control writes straight back into the running engine - no Apply button,
no restart. Thresholds are useless if tuning them means restarting the app.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__
from ..autostart import is_enabled as autostart_enabled
from ..autostart import set_enabled as set_autostart
from ..capture import list_cameras
from ..config import Config
from ..engine import Metrics, Status
from ..hotkey import describe
from ..paths import app_data_dir, log_dir
from .icons import ACCENT, ACCENT_LIGHT, BACKGROUND, MUTED, PALM_MID, TEXT, app_icon

log = logging.getLogger(__name__)

STYLE = f"""
QWidget {{ background: {BACKGROUND}; color: {TEXT}; font-family: "Segoe UI", sans-serif; font-size: 10pt; }}
QGroupBox {{ border: 1px solid {PALM_MID}; border-radius: 8px; margin-top: 14px; padding: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {MUTED}; }}
QTabWidget::pane {{ border: 1px solid {PALM_MID}; border-radius: 8px; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; color: {MUTED}; }}
QTabBar::tab:selected {{ color: {ACCENT_LIGHT}; border-bottom: 2px solid {ACCENT}; }}
QPushButton {{ background: {PALM_MID}; border: none; border-radius: 6px; padding: 7px 14px; }}
QPushButton:hover {{ background: {ACCENT}; color: {BACKGROUND}; }}
QComboBox, QSpinBox, QLineEdit {{ background: {PALM_MID}; border: 1px solid #2b3644; border-radius: 6px; padding: 5px 8px; }}
QSlider::groove:horizontal {{ height: 4px; background: {PALM_MID}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {ACCENT}; width: 14px; margin: -6px 0; border-radius: 7px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid #2b3644; background: {PALM_MID}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; }}
QLabel[role="hint"] {{ color: {MUTED}; font-size: 9pt; }}
QLabel[role="status"] {{ color: {ACCENT_LIGHT}; font-size: 9pt; }}
"""


class _CameraScanner(QThread):
    """Opening cameras is slow, so probe them off the UI thread."""

    found = pyqtSignal(list)

    def run(self) -> None:
        try:
            self.found.emit([(c.index, c.name) for c in list_cameras()])
        except Exception:  # pragma: no cover - defensive
            log.exception("camera scan failed")
            self.found.emit([])


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "hint")
    label.setWordWrap(True)
    return label


class SettingsWindow(QWidget):
    config_changed = pyqtSignal(object)
    calibrate_requested = pyqtSignal()

    def __init__(self, config: Config, parent=None) -> None:
        super().__init__(parent)
        self.cfg = config.copy()
        self._loading = True

        self.setWindowTitle(f"{APP_NAME} Settings")
        self.setWindowIcon(app_icon())
        self.setStyleSheet(STYLE)
        self.resize(520, 620)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(250)
        self._debounce.timeout.connect(lambda: self.config_changed.emit(self.cfg))

        tabs = QTabWidget()
        tabs.addTab(self._general_tab(), "General")
        tabs.addTab(self._sensitivity_tab(), "Sensitivity")
        tabs.addTab(self._gestures_tab(), "Gestures")
        tabs.addTab(self._privacy_tab(), "Privacy")
        tabs.addTab(self._about_tab(), "About")

        self.status_label = QLabel("Starting...")
        self.status_label.setProperty("role", "status")

        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(self.status_label)

        self._scanner = _CameraScanner(self)
        self._scanner.found.connect(self._on_cameras_found)
        self._scanner.start()

        self._loading = False

    # -- change plumbing ---------------------------------------------------

    def _changed(self) -> None:
        if not self._loading:
            self.cfg.validate()
            self._debounce.start()

    def _slider(
        self, minimum: float, maximum: float, value: float, setter, decimals: int = 2, suffix: str = ""
    ) -> QWidget:
        """A float slider with a live value readout."""
        steps = 100
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, steps)
        slider.setValue(int(round((value - minimum) / (maximum - minimum) * steps)))
        readout = QLabel(f"{value:.{decimals}f}{suffix}")
        readout.setMinimumWidth(52)
        readout.setProperty("role", "hint")

        def on_move(pos: int) -> None:
            val = minimum + (maximum - minimum) * pos / steps
            readout.setText(f"{val:.{decimals}f}{suffix}")
            setter(val)
            self._changed()

        slider.valueChanged.connect(on_move)
        layout.addWidget(slider, 1)
        layout.addWidget(readout)
        return row

    def _spin(self, minimum: int, maximum: int, value: int, setter, step: int = 10, suffix: str = "") -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setSingleStep(step)
        spin.setValue(int(value))
        if suffix:
            spin.setSuffix(suffix)

        def on_change(val: int) -> None:
            setter(val)
            self._changed()

        spin.valueChanged.connect(on_change)
        return spin

    def _check(self, text: str, checked: bool, setter) -> QCheckBox:
        box = QCheckBox(text)
        box.setChecked(bool(checked))

        def on_toggle(state: bool) -> None:
            setter(state)
            self._changed()

        box.toggled.connect(on_toggle)
        return box

    # -- tabs --------------------------------------------------------------

    def _general_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        camera_box = QGroupBox("Camera")
        form = QFormLayout(camera_box)
        self.camera_combo = QComboBox()
        self.camera_combo.addItem(f"Camera {self.cfg.camera.index}", self.cfg.camera.index)
        self.camera_combo.currentIndexChanged.connect(self._on_camera_selected)
        form.addRow("Device", self.camera_combo)

        self.resolution_combo = QComboBox()
        for w, h in ((640, 480), (800, 600), (1280, 720)):
            self.resolution_combo.addItem(f"{w} x {h}", (w, h))
        current = (self.cfg.camera.width, self.cfg.camera.height)
        idx = self.resolution_combo.findData(current)
        self.resolution_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.resolution_combo.currentIndexChanged.connect(self._on_resolution_selected)
        form.addRow("Resolution", self.resolution_combo)

        form.addRow(self._check("Mirror the camera (selfie view)", self.cfg.camera.mirror,
                                lambda v: setattr(self.cfg.camera, "mirror", v)))

        hand_combo = QComboBox()
        for label, value in (("Either hand", "auto"), ("Left hand", "left"), ("Right hand", "right")):
            hand_combo.addItem(label, value)
        hand_combo.setCurrentIndex(max(0, hand_combo.findData(self.cfg.tracking.hand_preference)))
        hand_combo.currentIndexChanged.connect(
            lambda i: (setattr(self.cfg.tracking, "hand_preference", hand_combo.itemData(i)), self._changed())
        )
        form.addRow("Track", hand_combo)
        layout.addWidget(camera_box)

        screen_box = QGroupBox("Screen")
        form = QFormLayout(screen_box)
        screen_combo = QComboBox()
        for label, value in (("Primary monitor", "primary"), ("All monitors", "all")):
            screen_combo.addItem(label, value)
        screen_combo.setCurrentIndex(max(0, screen_combo.findData(self.cfg.cursor.screen)))
        screen_combo.currentIndexChanged.connect(
            lambda i: (setattr(self.cfg.cursor, "screen", screen_combo.itemData(i)), self._changed())
        )
        form.addRow("Map hand to", screen_combo)
        form.addRow(_hint("With 'All monitors' the whole desktop is one surface, so the "
                          "cursor can cross between screens."))
        layout.addWidget(screen_box)

        startup_box = QGroupBox("Startup and feedback")
        col = QVBoxLayout(startup_box)
        self.autostart_check = self._check(
            "Start Kaff when Windows starts", autostart_enabled(), self._set_autostart
        )
        col.addWidget(self.autostart_check)
        col.addWidget(self._check("Start paused", self.cfg.ui.start_paused,
                                  lambda v: setattr(self.cfg.ui, "start_paused", v)))
        col.addWidget(self._check("Play a sound on click", self.cfg.ui.click_sound,
                                  lambda v: setattr(self.cfg.ui, "click_sound", v)))
        self.hud_check = self._check("Show the HUD overlay", self.cfg.ui.hud,
                                     lambda v: setattr(self.cfg.ui, "hud", v))
        col.addWidget(self.hud_check)
        layout.addWidget(startup_box)

        layout.addStretch(1)
        return page

    def _sensitivity_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        cursor_box = QGroupBox("Cursor")
        form = QFormLayout(cursor_box)
        form.addRow("Speed", self._slider(0.2, 3.0, self.cfg.cursor.speed,
                                          lambda v: setattr(self.cfg.cursor, "speed", v)))
        form.addRow("Active zone", self._slider(0.3, 1.0, self.cfg.cursor.active_zone,
                                                lambda v: setattr(self.cfg.cursor, "active_zone", v)))
        form.addRow(_hint("The active zone is how much of the camera view is used. A smaller "
                          "zone means less hand movement covers the whole screen."))
        form.addRow("Dead zone", self._slider(0.0, 0.02, self.cfg.cursor.dead_zone,
                                              lambda v: setattr(self.cfg.cursor, "dead_zone", v), 3))
        layout.addWidget(cursor_box)

        smooth_box = QGroupBox("Smoothing")
        form = QFormLayout(smooth_box)
        self.filter_combo = QComboBox()
        for label, value in (("Adaptive (recommended)", "one_euro"), ("Simple average", "ema"), ("Off", "none")):
            self.filter_combo.addItem(label, value)
        self.filter_combo.setCurrentIndex(max(0, self.filter_combo.findData(self.cfg.smoothing.filter)))
        self.filter_combo.currentIndexChanged.connect(
            lambda i: (setattr(self.cfg.smoothing, "filter", self.filter_combo.itemData(i)), self._changed())
        )
        form.addRow("Filter", self.filter_combo)
        form.addRow("Steadiness", self._slider(
            0.2, 4.0, self.cfg.smoothing.min_cutoff,
            lambda v: setattr(self.cfg.smoothing, "min_cutoff", v)))
        form.addRow("Follow fast moves", self._slider(
            0.0, 0.2, self.cfg.smoothing.beta,
            lambda v: setattr(self.cfg.smoothing, "beta", v), 3))
        form.addRow("Simple average amount", self._slider(
            0.05, 1.0, self.cfg.smoothing.ema_alpha,
            lambda v: setattr(self.cfg.smoothing, "ema_alpha", v)))
        layout.addWidget(smooth_box)

        pinch_box = QGroupBox("Pinch")
        form = QFormLayout(pinch_box)
        form.addRow("Pinch threshold", self._slider(
            0.1, 1.0, self.cfg.gestures.pinch_threshold, self._set_pinch_threshold))
        form.addRow("Release threshold", self._slider(
            0.15, 1.2, self.cfg.gestures.pinch_release,
            lambda v: setattr(self.cfg.gestures, "pinch_release", v)))
        form.addRow(_hint("Lower values need a tighter pinch. Run Calibrate to set these "
                          "from your own hand."))
        form.addRow("Scroll speed", self._slider(
            1.0, 40.0, self.cfg.gestures.scroll_speed,
            lambda v: setattr(self.cfg.gestures, "scroll_speed", v), 1))
        layout.addWidget(pinch_box)

        layout.addStretch(1)
        return page

    def _gestures_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        toggles = QGroupBox("Enabled gestures")
        col = QVBoxLayout(toggles)
        g = self.cfg.gestures
        col.addWidget(self._check("Left click - pinch thumb and index", g.enable_left_click,
                                  lambda v: setattr(g, "enable_left_click", v)))
        col.addWidget(self._check("Double click - two quick pinches", g.enable_double_click,
                                  lambda v: setattr(g, "enable_double_click", v)))
        col.addWidget(self._check("Right click - pinch thumb and middle", g.enable_right_click,
                                  lambda v: setattr(g, "enable_right_click", v)))
        col.addWidget(self._check("Drag - hold the pinch and move", g.enable_drag,
                                  lambda v: setattr(g, "enable_drag", v)))
        col.addWidget(self._check("Scroll - index and middle, swipe up or down", g.enable_scroll,
                                  lambda v: setattr(g, "enable_scroll", v)))
        col.addWidget(self._check("Pause - hold an open palm", g.enable_palm_pause,
                                  lambda v: setattr(g, "enable_palm_pause", v)))
        layout.addWidget(toggles)

        timing = QGroupBox("Timing")
        form = QFormLayout(timing)
        form.addRow("Double click window", self._spin(120, 900, g.double_click_ms,
                                                      lambda v: setattr(g, "double_click_ms", v), 20, " ms"))
        form.addRow("Hold to start a drag", self._spin(80, 1200, g.drag_hold_ms,
                                                       lambda v: setattr(g, "drag_hold_ms", v), 20, " ms"))
        form.addRow("Hold palm to pause", self._spin(300, 4000, g.palm_hold_ms,
                                                     lambda v: setattr(g, "palm_hold_ms", v), 100, " ms"))
        layout.addWidget(timing)

        hotkey_box = QGroupBox("Pause hotkey")
        form = QFormLayout(hotkey_box)
        self.hotkey_edit = QLineEdit(self.cfg.hotkeys.pause)
        self.hotkey_edit.editingFinished.connect(self._on_hotkey_edited)
        form.addRow("Shortcut", self.hotkey_edit)
        form.addRow(_hint("pynput syntax, for example <ctrl>+<alt>+k. This shortcut always "
                          "works, even if the camera is confused - it is your way back to a "
                          "normal mouse."))
        layout.addWidget(hotkey_box)

        calibrate = QPushButton("Run the calibration wizard")
        calibrate.clicked.connect(self.calibrate_requested.emit)
        layout.addWidget(calibrate)

        layout.addStretch(1)
        return page

    def _privacy_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        box = QGroupBox("Your camera stays yours")
        col = QVBoxLayout(box)
        text = QLabel(
            "Kaff processes camera frames in memory only.\n\n"
            "- No video is ever written to disk.\n"
            "- No video or landmark data is ever transmitted anywhere.\n"
            "- Hand tracking runs entirely on this machine, offline.\n"
            "- Kaff needs no network access at all.\n\n"
            "The only files Kaff writes are your settings and a local text log "
            "of events and errors, used for troubleshooting. The log never "
            "contains images."
        )
        text.setWordWrap(True)
        col.addWidget(text)

        buttons = QHBoxLayout()
        open_config = QPushButton("Open settings folder")
        open_config.clicked.connect(lambda: _open_folder(app_data_dir()))
        open_logs = QPushButton("Open log folder")
        open_logs.clicked.connect(lambda: _open_folder(log_dir()))
        buttons.addWidget(open_config)
        buttons.addWidget(open_logs)
        buttons.addStretch(1)
        col.addLayout(buttons)

        layout.addWidget(box)
        layout.addStretch(1)
        return page

    def _about_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        title = QLabel(f"<h2 style='color:{ACCENT_LIGHT}'>{APP_NAME}</h2>")
        subtitle = QLabel("Your hand is the mouse.")
        subtitle.setProperty("role", "hint")
        version = QLabel(f"Version {__version__}")
        version.setProperty("role", "hint")

        icon = QLabel()
        icon.setPixmap(app_icon().pixmap(96, 96))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)

        gestures = QLabel(
            "<b>Gestures</b><br>"
            "Move - point with your index finger<br>"
            "Left click - pinch thumb and index<br>"
            "Double click - two quick pinches<br>"
            "Right click - pinch thumb and middle<br>"
            "Drag - hold the pinch and move, release to drop<br>"
            "Scroll - index and middle up, swipe up or down<br>"
            "Pause - hold an open palm for a second"
        )
        gestures.setWordWrap(True)

        for widget in (icon, title, subtitle, version, gestures):
            layout.addWidget(widget)
        layout.addStretch(1)
        return page

    # -- handlers ----------------------------------------------------------

    def _set_pinch_threshold(self, value: float) -> None:
        self.cfg.gestures.pinch_threshold = value
        # Keep the release threshold clear of the trigger so it cannot chatter.
        if self.cfg.gestures.pinch_release <= value + 0.05:
            self.cfg.gestures.pinch_release = value + 0.15

    def _set_autostart(self, enabled: bool) -> None:
        actual = set_autostart(enabled)
        self.cfg.ui.autostart = actual
        if actual != enabled:
            self.autostart_check.blockSignals(True)
            self.autostart_check.setChecked(actual)
            self.autostart_check.blockSignals(False)
            self.status_label.setText("Could not change the Windows startup entry.")

    def _on_camera_selected(self, index: int) -> None:
        data = self.camera_combo.itemData(index)
        if data is not None:
            self.cfg.camera.index = int(data)
            self._changed()

    def _on_resolution_selected(self, index: int) -> None:
        w, h = self.resolution_combo.itemData(index)
        self.cfg.camera.width, self.cfg.camera.height = w, h
        self._changed()

    def _on_cameras_found(self, cameras: list) -> None:
        if not cameras:
            return
        self._loading = True
        self.camera_combo.clear()
        names = _friendly_camera_names()
        for idx, fallback in cameras:
            self.camera_combo.addItem(names.get(idx, fallback), idx)
        target = self.camera_combo.findData(self.cfg.camera.index)
        self.camera_combo.setCurrentIndex(target if target >= 0 else 0)
        self._loading = False

    def _on_hotkey_edited(self) -> None:
        text = self.hotkey_edit.text().strip()
        if text and text != self.cfg.hotkeys.pause:
            self.cfg.hotkeys.pause = text
            self._changed()

    # -- live status -------------------------------------------------------

    def update_status(self, status: Status) -> None:
        if status.error:
            self.status_label.setText(f"Camera problem: {status.error}")
            return
        state = "paused" if status.paused else status.gesture
        hand = "hand detected" if status.hand_detected else "no hand"
        self.status_label.setText(
            f"{state} - {hand} - {status.fps:.0f} fps - "
            f"{describe(self.cfg.hotkeys.pause)} to pause"
        )

    def update_metrics(self, metrics: Metrics) -> None:
        if metrics.hand is not None:
            self.status_label.setText(
                f"{metrics.gesture} - pinch {metrics.pinch_ratio:.2f} "
                f"(threshold {self.cfg.gestures.pinch_threshold:.2f}) - "
                f"confidence {metrics.score:.2f}"
            )

    def apply_external_config(self, cfg: Config) -> None:
        """Refresh after the wizard (or another window) changed settings."""
        self.cfg = cfg.copy()
        self._loading = True
        self.hud_check.setChecked(cfg.ui.hud)
        self.filter_combo.setCurrentIndex(max(0, self.filter_combo.findData(cfg.smoothing.filter)))
        self.hotkey_edit.setText(cfg.hotkeys.pause)
        self._loading = False


def _friendly_camera_names() -> dict[int, str]:
    """Device names from Qt Multimedia, when it is available."""
    try:
        from PyQt6.QtMultimedia import QMediaDevices

        return {i: dev.description() for i, dev in enumerate(QMediaDevices.videoInputs())}
    except Exception:
        return {}


def _open_folder(path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606
        else:  # pragma: no cover - Kaff targets Windows
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        log.exception("could not open %s", path)
