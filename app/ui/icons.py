"""Загрузка SVG-иконок с подстановкой цвета."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from app import config

DEFAULT_SIZE = 18
RENDER_SCALE = 2  # двойная плотность для чётких иконок на HiDPI


@lru_cache(maxsize=512)
def pixmap(name: str, color: str = "#4B5563", size: int = DEFAULT_SIZE, stroke: float = 2.0) -> QPixmap:
    """Отрисовать иконку указанного цвета и размера."""
    path = config.ICONS_DIR / f"{name}.svg"
    svg = path.read_text(encoding="utf-8").replace("currentColor", color)
    svg = svg.replace('stroke-width="2"', f'stroke-width="{stroke}"')
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    image = QPixmap(size * RENDER_SCALE, size * RENDER_SCALE)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, image.width(), image.height()))
    painter.end()
    image.setDevicePixelRatio(RENDER_SCALE)
    return image


def icon(name: str, color: str = "#4B5563", size: int = DEFAULT_SIZE) -> QIcon:
    """Вернуть QIcon для кнопок и полей ввода."""
    return QIcon(pixmap(name, color, size))
