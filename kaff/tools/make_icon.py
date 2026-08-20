"""Render assets/logo.svg into assets/icon.ico at build time.

Kept as a build step rather than a checked-in binary so the logo stays the
single source of truth for the app icon, the tray icon and the installer.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16, 24, 32, 48, 64, 128, 256)


def render_png(svg: Path, size: int) -> bytes:
    from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PyQt6.QtGui import QImage, QPainter
    from PyQt6.QtSvg import QSvgRenderer

    renderer = QSvgRenderer(str(svg))
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()

    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(data)


def main() -> int:
    from PyQt6.QtGui import QGuiApplication
    from PIL import Image

    svg = ROOT / "assets" / "logo.svg"
    out = ROOT / "assets" / "icon.ico"
    if not svg.exists():
        print(f"missing {svg}", file=sys.stderr)
        return 1

    app = QGuiApplication.instance() or QGuiApplication(["-platform", "offscreen"])
    frames = [Image.open(io.BytesIO(render_png(svg, s))) for s in SIZES]
    frames[-1].save(out, format="ICO", sizes=[(s, s) for s in SIZES])
    del app
    print(f"wrote {out} ({out.stat().st_size} bytes, sizes {SIZES})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
