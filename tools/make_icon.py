"""Нарисовать иконку программы (packaging/zhetkizpro.ico) из SVG грузовика."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QByteArray, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

OUT_DIR = ROOT / "packaging"
SIZE = 256
RADIUS = 56
TRUCK_SHARE = 0.58


def render() -> QImage:
    """Синий скруглённый квадрат с белым грузовиком."""
    image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, SIZE, SIZE)
    gradient.setColorAt(0, QColor("#2563EB"))
    gradient.setColorAt(1, QColor("#1D4ED8"))
    painter.setBrush(gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(QRectF(0, 0, SIZE, SIZE), RADIUS, RADIUS)
    svg = (ROOT / "app/ui/icons/truck.svg").read_text(encoding="utf-8").replace("currentColor", "#FFFFFF")
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    side = SIZE * TRUCK_SHARE
    offset = (SIZE - side) / 2
    renderer.render(painter, QRectF(offset, offset, side, side))
    painter.end()
    return image


def main() -> None:
    """Сохранить .ico и .png (png нужен сайту)."""
    QGuiApplication(sys.argv)
    OUT_DIR.mkdir(exist_ok=True)
    image = render()
    image.save(str(OUT_DIR / "zhetkizpro.png"))
    if not image.save(str(OUT_DIR / "zhetkizpro.ico")):
        raise SystemExit("Qt не смог сохранить .ico")
    print("ok")


if __name__ == "__main__":
    main()
