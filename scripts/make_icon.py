"""Generate assets/icon.png and assets/icon.ico for the app and the .exe.

Run with:  myenv\\Scripts\\python.exe scripts\\make_icon.py
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)


def render_icon(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.scale(size / 256.0, size / 256.0)

    # Rounded gradient background
    background = QLinearGradient(24, 16, 232, 240)
    background.setColorAt(0.0, QColor("#6366F1"))
    background.setColorAt(0.55, QColor("#4F46E5"))
    background.setColorAt(1.0, QColor("#3730A3"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(background)
    painter.drawRoundedRect(QRectF(10, 10, 236, 236), 54, 54)

    # Subtle top sheen
    sheen = QLinearGradient(0, 10, 0, 128)
    sheen.setColorAt(0.0, QColor(255, 255, 255, 40))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setBrush(sheen)
    painter.drawRoundedRect(QRectF(10, 10, 236, 236), 54, 54)

    # Soft shadow under the document
    painter.setBrush(QColor(23, 18, 84, 70))
    painter.drawRoundedRect(QRectF(67, 55, 116, 154), 18, 18)

    # White document sheet with a folded top-right corner
    doc = QPainterPath()
    doc.moveTo(72, 40)
    doc.lineTo(132, 40)
    doc.lineTo(178, 86)
    doc.lineTo(178, 180)
    doc.quadTo(178, 198, 160, 198)
    doc.lineTo(72, 198)
    doc.quadTo(54, 198, 54, 180)
    doc.lineTo(54, 58)
    doc.quadTo(54, 40, 72, 40)
    doc.closeSubpath()
    painter.setBrush(QColor("#FFFFFF"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawPath(doc)

    fold = QPainterPath()
    fold.moveTo(132, 40)
    fold.lineTo(132, 72)
    fold.quadTo(132, 86, 146, 86)
    fold.lineTo(178, 86)
    fold.closeSubpath()
    painter.setBrush(QColor("#C7D2FE"))
    painter.drawPath(fold)

    # Text lines on the document
    painter.setPen(QPen(QColor("#818CF8"), 11.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(78, 116), QPointF(150, 116))
    painter.drawLine(QPointF(78, 140), QPointF(140, 140))

    # Amber convert badge with two opposing arrows
    cx, cy, radius = 172.0, 174.0, 48.0
    painter.setPen(QPen(QColor("#FFFFFF"), 10.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(cx, cy), radius, radius)

    badge = QLinearGradient(cx - radius, cy - radius, cx + radius, cy + radius)
    badge.setColorAt(0.0, QColor("#FBBF24"))
    badge.setColorAt(1.0, QColor("#F59E0B"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(badge)
    painter.drawEllipse(QPointF(cx, cy), radius, radius)

    arrow_pen = QPen(
        QColor("#FFFFFF"),
        11.0,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
        Qt.PenJoinStyle.RoundJoin,
    )
    painter.setPen(arrow_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    top = 164.0
    painter.drawLine(QPointF(cx - 24, top), QPointF(cx + 21, top))
    head = QPainterPath()
    head.moveTo(cx + 9, top - 11)
    head.lineTo(cx + 23, top)
    head.lineTo(cx + 9, top + 11)
    painter.drawPath(head)

    bottom = 186.0
    painter.drawLine(QPointF(cx - 21, bottom), QPointF(cx + 24, bottom))
    head2 = QPainterPath()
    head2.moveTo(cx - 9, bottom - 11)
    head2.lineTo(cx - 23, bottom)
    head2.lineTo(cx - 9, bottom + 11)
    painter.drawPath(head2)

    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(data)


def main() -> None:
    app = QGuiApplication([])  # noqa: F841  (required for QPainter rendering)
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)

    preview = render_icon(256)
    preview.save(str(assets / "icon.png"), "PNG")

    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    payloads = [(size, png_bytes(render_icon(size))) for size in sizes]

    header = struct.pack("<HHH", 0, 1, len(payloads))
    entries = b""
    payload = b""
    offset = 6 + 16 * len(payloads)
    for size, data in payloads:
        dimension = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(data), offset)
        payload += data
        offset += len(data)
    (assets / "icon.ico").write_bytes(header + entries + payload)

    # Also keep a crisp 256px copy for the header of the UI.
    print(f"Wrote {assets / 'icon.png'} and {assets / 'icon.ico'}")


if __name__ == "__main__":
    main()
