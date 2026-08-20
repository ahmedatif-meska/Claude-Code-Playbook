"""Optional always-on-top HUD showing the tracked hand and current gesture.

Off by default: useful for calibration and demos, distracting in daily use. It
draws from landmarks only - no camera frame is ever put on screen here, which
keeps it cheap and keeps the video out of any screen recording.
"""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath
from PyQt6.QtWidgets import QApplication, QWidget

from ..engine import Metrics
from .icons import ACCENT_LIGHT, BACKGROUND, DANGER, MUTED, TEXT
from .skeleton import paint_skeleton

WIDTH, HEIGHT = 210, 190
MARGIN = 24


class HudOverlay(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.resize(WIDTH, HEIGHT)
        self._metrics = Metrics()
        self._paused = False
        self._pinch_threshold = 0.45
        self.move_to_corner()

    def move_to_corner(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.right() - WIDTH - MARGIN, area.bottom() - HEIGHT - MARGIN)

    def update_metrics(self, metrics: Metrics, paused: bool, pinch_threshold: float) -> None:
        self._metrics = metrics
        self._paused = paused
        self._pinch_threshold = pinch_threshold
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        panel = QRectF(0, 0, self.width(), self.height())
        path = QPainterPath()
        path.addRoundedRect(panel, 14, 14)
        painter.fillPath(path, QColor(BACKGROUND + "E6"))  # ~90% opaque
        painter.setPen(QColor(MUTED + "55"))
        painter.drawPath(path)

        m = self._metrics
        hand_area = QRectF(10, 10, self.width() - 20, self.height() - 52)
        if m.hand is not None:
            paint_skeleton(
                painter, hand_area, m.hand, pinching=m.pinch_ratio < self._pinch_threshold
            )
        else:
            painter.setPen(QColor(MUTED))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(hand_area, Qt.AlignmentFlag.AlignCenter, "no hand in frame")

        label = "paused" if self._paused else (m.gesture or "idle")
        color = DANGER if self._paused else ACCENT_LIGHT
        painter.setPen(QColor(color))
        font = QFont("Segoe UI", 10)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            QRectF(12, self.height() - 40, self.width() - 24, 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            label.upper(),
        )

        painter.setPen(QColor(TEXT))
        painter.setFont(QFont("Segoe UI", 8))
        detail = f"pinch {m.pinch_ratio:.2f}  conf {m.score:.2f}" if m.hand else "Kaff"
        painter.drawText(
            QRectF(12, self.height() - 24, self.width() - 24, 16),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            detail,
        )
        painter.end()
