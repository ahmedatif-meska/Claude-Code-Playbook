"""App and tray icons, derived from the one logo asset.

The tray icon has three states - tracking, paused, error - drawn as badges over
the same palm mark so the state is readable at 16px.
"""
from __future__ import annotations

from functools import lru_cache

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

from ..paths import icon_path, logo_path

# Brand palette (see the spec's branding section).
BACKGROUND = "#0B0F14"
PALM_DARK = "#111827"
PALM_MID = "#1F2937"
ACCENT = "#14B8A6"
ACCENT_LIGHT = "#2DD4BF"
TEXT = "#E5E7EB"
MUTED = "#9CA3AF"
DANGER = "#EF4444"
WARN = "#F59E0B"


def _base_pixmap(size: int = 128) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    svg = logo_path()
    if svg.exists():
        renderer = QSvgRenderer(str(svg))
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter)
        painter.end()
    return pixmap


@lru_cache(maxsize=8)
def app_icon() -> QIcon:
    ico = icon_path()
    if ico.exists():
        return QIcon(str(ico))
    return QIcon(_base_pixmap(256))


@lru_cache(maxsize=8)
def tray_icon(state: str = "active") -> QIcon:
    """state: active | paused | error"""
    size = 128
    pixmap = _base_pixmap(size)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    if state == "paused":
        # Dim the mark and stamp a pause badge.
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.fillRect(pixmap.rect(), QColor(0, 0, 0, 110))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        _badge(painter, size, QColor(MUTED))
        bar_w, bar_h = size * 0.07, size * 0.19
        cx, cy = size * 0.76, size * 0.76
        painter.setBrush(QBrush(QColor(BACKGROUND)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(QRectF(cx - bar_w * 1.6, cy - bar_h / 2, bar_w, bar_h))
        painter.drawRect(QRectF(cx + bar_w * 0.6, cy - bar_h / 2, bar_w, bar_h))
    elif state == "error":
        _badge(painter, size, QColor(DANGER))
        painter.setPen(QColor(BACKGROUND))
        font = painter.font()
        font.setPixelSize(int(size * 0.24))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            QRectF(size * 0.58, size * 0.58, size * 0.36, size * 0.36),
            Qt.AlignmentFlag.AlignCenter,
            "!",
        )

    painter.end()
    return QIcon(pixmap)


def _badge(painter: QPainter, size: int, color: QColor) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(QColor(BACKGROUND)))
    painter.drawEllipse(QRectF(size * 0.53, size * 0.53, size * 0.46, size * 0.46))
    painter.setBrush(QBrush(color))
    painter.drawEllipse(QRectF(size * 0.56, size * 0.56, size * 0.40, size * 0.40))
