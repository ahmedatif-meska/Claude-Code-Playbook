"""First-run calibration.

Hand size, camera distance and lighting vary enough that shipped thresholds
feel wrong for many people. The wizard watches the user make each gesture once
and derives their personal thresholds from what it actually measured.

The engine is locked (observe only) for the whole wizard, so nothing here can
move the real cursor while the user is experimenting.
"""
from __future__ import annotations

import logging
import statistics

import numpy as np
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from .. import APP_NAME
from ..config import Config
from ..engine import Metrics
from .icons import ACCENT_LIGHT, BACKGROUND, DANGER, MUTED, PALM_MID, TEXT, app_icon
from .settings_window import STYLE
from .skeleton import paint_skeleton

log = logging.getLogger(__name__)

SAMPLES_NEEDED = 45  # roughly 1.5 seconds at 30fps
LOW_LIGHT_SCORE = 0.65


class PreviewWidget(QWidget):
    """Live camera preview with the detected skeleton drawn over it."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(360, 270)
        self._pixmap: QPixmap | None = None
        self._metrics = Metrics()
        self._pinch_threshold = 0.45

    def set_frame(self, frame) -> None:
        try:
            if not isinstance(frame, np.ndarray) or frame.ndim != 3:
                return
            h, w = frame.shape[:2]
            contiguous = np.ascontiguousarray(frame)
            image = QImage(contiguous.data, w, h, 3 * w, QImage.Format.Format_BGR888).copy()
            self._pixmap = QPixmap.fromImage(image)
        except Exception:  # pragma: no cover - preview is best effort
            log.debug("could not render preview frame", exc_info=True)
        self.update()

    def set_metrics(self, metrics: Metrics, pinch_threshold: float) -> None:
        self._metrics = metrics
        self._pinch_threshold = pinch_threshold
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(0, 0, self.width(), self.height())
        painter.fillRect(area, QColor(PALM_MID))

        target = area
        if self._pixmap is not None:
            scaled = self._pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (self.width() - scaled.width()) / 2
            y = (self.height() - scaled.height()) / 2
            painter.drawPixmap(int(x), int(y), scaled)
            target = QRectF(x, y, scaled.width(), scaled.height())
        else:
            painter.setPen(QColor(MUTED))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, "waiting for the camera...")

        m = self._metrics
        if m.hand is not None:
            paint_skeleton(painter, target, m.hand, pinching=m.pinch_ratio < self._pinch_threshold)
        else:
            painter.setPen(QColor(DANGER))
            painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            painter.drawText(
                target.adjusted(0, 8, 0, 0),
                Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter,
                "no hand detected",
            )
        painter.end()


class _MeasurePage(QWizardPage):
    """Base page that collects samples of one measurement while it is shown."""

    def __init__(self, title: str, instruction: str, parent=None) -> None:
        super().__init__(parent)
        self.setTitle(title)
        self.samples: list[float] = []
        self.low_light_frames = 0
        self.total_frames = 0

        self.preview = PreviewWidget()
        self.instruction = QLabel(instruction)
        self.instruction.setWordWrap(True)
        self.readout = QLabel("-")
        self.readout.setStyleSheet(f"color: {ACCENT_LIGHT}; font-weight: bold;")
        self.progress = QProgressBar()
        self.progress.setRange(0, SAMPLES_NEEDED)
        self.progress.setTextVisible(False)
        self.warning = QLabel("")
        self.warning.setStyleSheet(f"color: {DANGER};")
        self.warning.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addWidget(self.instruction)
        layout.addWidget(self.preview, 1)
        layout.addWidget(self.readout)
        layout.addWidget(self.progress)
        layout.addWidget(self.warning)

    def initializePage(self) -> None:  # noqa: N802 - Qt naming
        self.samples.clear()
        self.low_light_frames = 0
        self.total_frames = 0
        self.progress.setValue(0)
        self.warning.setText("")

    def on_metrics(self, metrics: Metrics, pinch_threshold: float) -> None:
        self.preview.set_metrics(metrics, pinch_threshold)
        if metrics.hand is None:
            return
        self.total_frames += 1
        if metrics.score < LOW_LIGHT_SCORE:
            self.low_light_frames += 1
            if self.total_frames > 30 and self.low_light_frames / self.total_frames > 0.6:
                self.warning.setText(
                    "Hand detection confidence is low. More light on your hand, or a plainer "
                    "background, will make Kaff much steadier."
                )
        self.collect(metrics)
        self.progress.setValue(min(len(self.samples), SAMPLES_NEEDED))
        self.completeChanged.emit()

    def on_frame(self, frame) -> None:
        self.preview.set_frame(frame)

    def collect(self, metrics: Metrics) -> None:  # pragma: no cover - overridden
        raise NotImplementedError

    def isComplete(self) -> bool:  # noqa: N802 - Qt naming
        return len(self.samples) >= SAMPLES_NEEDED


class CameraPage(_MeasurePage):
    def __init__(self, parent=None) -> None:
        super().__init__(
            "Step 1 - Camera check",
            "Hold your hand up in front of the camera, palm toward it, about an arm's "
            "length away. You should see your hand skeleton drawn over the preview.",
            parent,
        )

    def collect(self, metrics: Metrics) -> None:
        self.samples.append(metrics.score)
        self.readout.setText(f"Detection confidence: {metrics.score:.2f}")


class PinchPage(_MeasurePage):
    """Measures the user's own open-hand and pinched distances."""

    def __init__(self, parent=None) -> None:
        super().__init__(
            "Step 2 - Left click",
            "Pinch your thumb and index finger together, then open them wide again. "
            "Repeat a few times at a comfortable speed.",
            parent,
        )

    def collect(self, metrics: Metrics) -> None:
        self.samples.append(metrics.pinch_ratio)
        self.readout.setText(f"Thumb to index: {metrics.pinch_ratio:.2f}")

    def isComplete(self) -> bool:  # noqa: N802 - Qt naming
        if len(self.samples) < SAMPLES_NEEDED:
            return False
        low, high = _range(self.samples)
        return (high - low) > 0.25  # the user must actually open and close

    def thresholds(self) -> tuple[float, float]:
        low, high = _range(self.samples)
        span = high - low
        return low + span * 0.40, low + span * 0.65


class RightPinchPage(_MeasurePage):
    def __init__(self, parent=None) -> None:
        super().__init__(
            "Step 3 - Right click",
            "Now pinch your thumb and middle finger together, then open them again. "
            "Repeat a few times.",
            parent,
        )

    def collect(self, metrics: Metrics) -> None:
        self.samples.append(metrics.right_pinch_ratio)
        self.readout.setText(f"Thumb to middle: {metrics.right_pinch_ratio:.2f}")

    def isComplete(self) -> bool:  # noqa: N802 - Qt naming
        if len(self.samples) < SAMPLES_NEEDED:
            return False
        low, high = _range(self.samples)
        return (high - low) > 0.25

    def thresholds(self) -> tuple[float, float]:
        low, high = _range(self.samples)
        span = high - low
        return low + span * 0.40, low + span * 0.65


class PalmPage(_MeasurePage):
    def __init__(self, parent=None) -> None:
        super().__init__(
            "Step 4 - Pause gesture",
            "Open your whole hand wide, fingers spread, and hold it still. This is the "
            "gesture that pauses and resumes Kaff.",
            parent,
        )

    def collect(self, metrics: Metrics) -> None:
        if all(metrics.extended.values()) if metrics.extended else False:
            self.samples.append(metrics.spread)
            self.readout.setText(f"Finger spread: {metrics.spread:.2f}")
        else:
            self.readout.setText("Open all five fingers and spread them")

    def spread_threshold(self) -> float:
        if not self.samples:
            return 0.22
        # Sit comfortably below what the user actually managed.
        return max(0.08, statistics.median(self.samples) * 0.7)


class SummaryPage(QWizardPage):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setTitle("All set")
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Kaff is calibrated to your hand. You can retune any of this later in "
                "Settings, and the pause hotkey always gives you the mouse back."
            )
        )
        layout.addWidget(self.summary)
        layout.addStretch(1)

    def show_values(self, cfg: Config) -> None:
        g = cfg.gestures
        self.summary.setText(
            f"<b>Your thresholds</b><br>"
            f"Left click pinch: {g.pinch_threshold:.2f} (release {g.pinch_release:.2f})<br>"
            f"Right click pinch: {g.right_pinch_threshold:.2f} "
            f"(release {g.right_pinch_release:.2f})<br>"
            f"Open palm spread: {g.palm_spread:.2f}"
        )


class CalibrationWizard(QWizard):
    """Emits ``calibrated`` with the updated config when the user finishes."""

    calibrated = pyqtSignal(object)

    def __init__(self, config: Config, parent=None) -> None:
        super().__init__(parent)
        self.cfg = config.copy()
        self.setWindowTitle(f"{APP_NAME} - Calibration")
        self.setWindowIcon(app_icon())
        self.setStyleSheet(STYLE + f"QWizard {{ background: {BACKGROUND}; color: {TEXT}; }}")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnStartPage, True)
        self.resize(560, 640)

        self.camera_page = CameraPage()
        self.pinch_page = PinchPage()
        self.right_page = RightPinchPage()
        self.palm_page = PalmPage()
        self.summary_page = SummaryPage()
        for page in (self.camera_page, self.pinch_page, self.right_page,
                     self.palm_page, self.summary_page):
            self.addPage(page)

        self.currentIdChanged.connect(self._on_page_changed)
        self.finished.connect(self._on_finished)

    # -- live data from the engine ----------------------------------------

    def on_metrics(self, metrics: Metrics) -> None:
        page = self.currentPage()
        if isinstance(page, _MeasurePage):
            page.on_metrics(metrics, self.cfg.gestures.pinch_threshold)

    def on_frame(self, frame) -> None:
        page = self.currentPage()
        if isinstance(page, _MeasurePage):
            page.on_frame(frame)

    # -- results -----------------------------------------------------------

    def _on_page_changed(self, _id: int) -> None:
        if self.currentPage() is self.summary_page:
            self._collect_results()
            self.summary_page.show_values(self.cfg)

    def _collect_results(self) -> None:
        g = self.cfg.gestures
        if self.pinch_page.samples:
            g.pinch_threshold, g.pinch_release = self.pinch_page.thresholds()
        if self.right_page.samples:
            g.right_pinch_threshold, g.right_pinch_release = self.right_page.thresholds()
        if self.palm_page.samples:
            g.palm_spread = self.palm_page.spread_threshold()
        self.cfg.ui.first_run = False
        self.cfg.validate()
        log.info(
            "calibrated: pinch=%.2f/%.2f right=%.2f/%.2f palm_spread=%.2f",
            g.pinch_threshold, g.pinch_release,
            g.right_pinch_threshold, g.right_pinch_release, g.palm_spread,
        )

    def _on_finished(self, result: int) -> None:
        if result == QWizard.DialogCode.Accepted.value:
            self._collect_results()
            self.calibrated.emit(self.cfg)
        else:
            # Cancelled: keep existing thresholds, but do not nag on every start.
            self.cfg = self.cfg.copy()
            self.cfg.ui.first_run = False
            self.calibrated.emit(self.cfg)


def _range(samples: list[float]) -> tuple[float, float]:
    """Robust min/max: 10th and 90th percentile, so one bad frame cannot skew it."""
    if not samples:
        return 0.0, 1.0
    ordered = sorted(samples)
    low = ordered[max(0, int(len(ordered) * 0.10) - 1)]
    high = ordered[min(len(ordered) - 1, int(len(ordered) * 0.90))]
    return low, high
