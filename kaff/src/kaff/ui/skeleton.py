"""Shared hand-skeleton painter, used by the HUD and the calibration preview."""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen

from ..landmarks import CONNECTIONS, INDEX_TIP, THUMB_TIP, HandFrame
from .icons import ACCENT, ACCENT_LIGHT, MUTED


def paint_skeleton(
    painter: QPainter,
    rect: QRectF,
    hand: HandFrame | None,
    pinching: bool = False,
) -> None:
    """Draw a hand into ``rect``, highlighting the index finger and its tip."""
    if hand is None or not hand.points:
        return

    def pt(idx: int) -> QPointF:
        x, y = hand.xy(idx)
        return QPointF(rect.left() + x * rect.width(), rect.top() + y * rect.height())

    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    bone = QPen(QColor(MUTED), 2.0)
    bone.setCapStyle(Qt.PenCapStyle.RoundCap)
    accent = QPen(QColor(ACCENT), 2.6)
    accent.setCapStyle(Qt.PenCapStyle.RoundCap)

    index_chain = {(0, 5), (5, 6), (6, 7), (7, 8)}
    for a, b in CONNECTIONS:
        painter.setPen(accent if (a, b) in index_chain else bone)
        painter.drawLine(pt(a), pt(b))

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(MUTED))
    for i in range(21):
        if i in (INDEX_TIP, THUMB_TIP):
            continue
        painter.drawEllipse(pt(i), 2.4, 2.4)

    # Thumb tip and index tip carry the click gesture, so give them weight.
    painter.setBrush(QColor(ACCENT_LIGHT))
    painter.drawEllipse(pt(THUMB_TIP), 4.0, 4.0)
    tip = pt(INDEX_TIP)
    painter.drawEllipse(tip, 5.0, 5.0)

    # The dashed "click ring" from the logo, closing in as a pinch tightens.
    ring = QPen(QColor(ACCENT_LIGHT if pinching else ACCENT))
    ring.setWidthF(1.4)
    ring.setStyle(Qt.PenStyle.DashLine)
    painter.setPen(ring)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    radius = 8.0 if pinching else 12.0
    painter.drawEllipse(tip, radius, radius)
