"""Схематичная карта Казахстана на QGraphicsView (без внешних сервисов)."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from math import cos, hypot, radians

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsPolygonItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QToolButton,
    QWidget,
)

from app import config
from app.models import City
from app.ui import icons

C = config.COLORS
SCALE = 22.0
REFERENCE_LAT = 48.0
ZOOM_STEP = 1.2
MAX_ZOOM = 9.0
MIN_ZOOM = 0.7
MAJOR_CITIES = ("Алматы", "Астана")
PIN_SIZE = 24
OVERLAY_MARGIN = 14
MAP_DATA_FILE = config.ASSETS_DIR / "kz_outline.json"


def project(lat: float, lon: float) -> QPointF:
    """Равнопромежуточная проекция: долгота сжимается на cos(широты)."""
    return QPointF(lon * SCALE * cos(radians(REFERENCE_LAT)), -lat * SCALE)


@dataclass
class MapRoute:
    """Линия маршрута: точки (lat, lon), цвет, пунктир."""

    points: list[tuple[float, float]]
    color: str
    dashed: bool = False
    width: float = 2.4
    tooltip: str = ""
    marker_at: float | None = None
    marker_tooltip: str = ""


class _Pin(QGraphicsItem):
    """Маркер курьера: капля с иконкой грузовика. Размер не зависит от масштаба."""

    def __init__(self, color: str) -> None:
        super().__init__()
        self.color = QColor(color)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.setZValue(30)
        self._truck = icons.pixmap("truck", "#FFFFFF", 12, 2.4)

    def boundingRect(self) -> QRectF:  # noqa: N802
        """Границы рисунка; остриё находится в точке (0, 0)."""
        return QRectF(-PIN_SIZE / 2, -PIN_SIZE - 3, PIN_SIZE, PIN_SIZE + 4)

    def paint(self, painter: QPainter, _option, _widget=None) -> None:
        """Нарисовать каплю и иконку."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = PIN_SIZE / 2 - 2
        cy = -PIN_SIZE + r + 2
        path = QPainterPath()
        path.addEllipse(QPointF(0, cy), r, r)
        tip = QPainterPath(QPointF(-r * 0.72, cy + r * 0.68))
        tip.lineTo(0, 0)
        tip.lineTo(r * 0.72, cy + r * 0.68)
        path = path.united(tip)
        painter.setPen(QPen(QColor("white"), 1.6))
        painter.setBrush(self.color)
        painter.drawPath(path)
        painter.drawPixmap(QRectF(-6, cy - 6, 12, 12).toRect(), self._truck)


class MapWidget(QGraphicsView):
    """Карта: контур, водоёмы, города, маршруты, маркеры, масштабирование."""

    def __init__(
        self,
        cities: Iterable[City],
        controls: bool = True,
        label_names: Iterable[str] | None = None,
        background: str = C["map_bg"],
        parent: QWidget | None = None,
        radius: int = 0,
    ) -> None:
        super().__init__(parent)
        self.radius = radius
        # Таймер — дочерний объект: при удалении карты он отменяется вместе с ней
        self._overlay_timer = QTimer(self, singleShot=True, interval=0)
        self._overlay_timer.timeout.connect(self._place_overlays)
        self.cities = {c.name: c for c in cities}
        self._labels = set(label_names) if label_names is not None else None
        self._route_items: list[QGraphicsItem] = []
        self._city_items: dict[str, QGraphicsEllipseItem] = {}
        self._focus: QRectF | None = None
        self._user_zoomed = False
        self._controls: list[QToolButton] = []
        self._overlays: dict[str, QWidget] = {}
        self.setScene(QGraphicsScene(self))
        self._configure(background)
        self._build_static()
        if controls:
            self._add_zoom_controls()

    # --- Настройка ------------------------------------------------------
    def _configure(self, background: str) -> None:
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        tile = QPixmap(18, 18)
        tile.fill(QColor(background))
        painter = QPainter(tile)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 18))
        painter.drawEllipse(8, 8, 2, 2)
        painter.end()
        self.setBackgroundBrush(QBrush(tile))
        self.setCacheMode(QGraphicsView.CacheModeFlag.CacheNone)

    def _build_static(self) -> None:
        """Нарисовать неизменяемую подложку."""
        data = json.loads(MAP_DATA_FILE.read_text(encoding="utf-8"))
        scene = self.scene()
        self._polygon(data["caspian"], QColor(C["water"]), None, 1)
        land = self._polygon(data["outline"], QColor(C["map_land"]), QPen(QColor(C["map_border"]), 1.3), 2)
        self._land_rect = land.boundingRect().adjusted(-30, -30, 30, 30)
        for river in data["rivers"]:
            path = QPainterPath(self._lonlat(river[0]))
            for point in river[1:]:
                path.lineTo(self._lonlat(point))
            item = QGraphicsPathItem(path)
            pen = QPen(QColor("#CFE0F3"), 1.2)
            pen.setCosmetic(True)
            item.setPen(pen)
            item.setZValue(3)
            scene.addItem(item)
        for name, points in data["lakes"].items():
            polygon = self._polygon(points, QColor(C["water"]), None, 4)
            polygon.setToolTip(name)
            if name == "Балқаш көлі":
                self._text(name, polygon.boundingRect().center() + QPointF(0, 14), QColor("#6E8FB5"), 8, italic=True)
        self._text("Каспий теңізі", project(44.6, 49.3), QColor("#6E8FB5"), 8, italic=True, rotate=-65)
        for city in self.cities.values():
            self._add_city(city)

    def _lonlat(self, point: list[float]) -> QPointF:
        return project(point[1], point[0])

    def _polygon(self, points, brush: QColor, pen: QPen | None, z: int) -> QGraphicsPolygonItem:
        item = QGraphicsPolygonItem(QPolygonF([self._lonlat(p) for p in points]))
        item.setBrush(brush)
        if pen:
            pen.setCosmetic(True)
            item.setPen(pen)
        else:
            item.setPen(Qt.PenStyle.NoPen)
        item.setZValue(z)
        self.scene().addItem(item)
        return item

    def _text(
        self,
        text: str,
        pos: QPointF,
        color: QColor,
        size: int,
        bold: bool = False,
        italic: bool = False,
        rotate: float = 0,
    ) -> QGraphicsSimpleTextItem:
        item = QGraphicsSimpleTextItem(text)
        font = QFont("Segoe UI")
        font.setPixelSize(size + 3)
        font.setBold(bold)
        font.setItalic(italic)
        item.setFont(font)
        item.setBrush(color)
        item.setPos(pos)
        item.setRotation(rotate)
        item.setZValue(20)
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.scene().addItem(item)
        return item

    def _add_city(self, city: City) -> None:
        major = city.name in MAJOR_CITIES
        radius = 5.0 if major else 3.6
        dot = QGraphicsEllipseItem(-radius, -radius, radius * 2, radius * 2)
        dot.setPos(project(city.lat, city.lon))
        dot.setBrush(QColor("white"))
        pen = QPen(QColor(C["text"] if major else "#4B5B73"), 2 if major else 1.6)
        dot.setPen(pen)
        dot.setZValue(15)
        dot.setToolTip(f"{city.name} · {city.region}")
        dot.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.scene().addItem(dot)
        self._city_items[city.name] = dot
        if self._labels is None or city.name in self._labels:
            offset = QPointF(radius + 3, -9)
            item = self._text(
                city.name, dot.pos(), QColor(C["text"] if major else "#374151"), 9 if major else 7, bold=major
            )
            item.setTransform(item.transform().translate(offset.x(), offset.y()))

    # --- Динамические элементы ------------------------------------------
    def clear_routes(self) -> None:
        """Удалить маршруты и маркеры."""
        for item in self._route_items:
            self.scene().removeItem(item)
        self._route_items.clear()
        for name, dot in self._city_items.items():
            major = name in MAJOR_CITIES
            dot.setPen(QPen(QColor(C["text"] if major else "#4B5B73"), 2 if major else 1.6))

    def add_route(self, route: MapRoute) -> None:
        """Добавить маршрут плавной линией и маркер курьера на ней."""
        points = [project(lat, lon) for lat, lon in route.points]
        if len(points) < 2:
            return
        path = _smooth_path(points)
        item = QGraphicsPathItem(path)
        pen = QPen(QColor(route.color), route.width)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if route.dashed:
            pen.setDashPattern([4, 4])
        item.setPen(pen)
        item.setZValue(10)
        item.setToolTip(route.tooltip)
        self.scene().addItem(item)
        self._route_items.append(item)
        if route.marker_at is not None:
            pin = _Pin(route.color)
            pin.setPos(path.pointAtPercent(route.marker_at))
            pin.setToolTip(route.marker_tooltip or route.tooltip)
            self.scene().addItem(pin)
            self._route_items.append(pin)

    def highlight_cities(self, names: Iterable[str], color: str = C["primary"]) -> None:
        """Выделить города цветом."""
        for name in names:
            if name in self._city_items:
                self._city_items[name].setPen(QPen(QColor(color), 2.2))

    def focus_on(self, points: list[tuple[float, float]], margin: float = 70.0) -> None:
        """Показать область вокруг указанных точек."""
        if not points:
            self.show_all()
            return
        projected = [project(lat, lon) for lat, lon in points]
        xs, ys = [p.x() for p in projected], [p.y() for p in projected]
        self._focus = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)).adjusted(
            -margin, -margin, margin, margin
        )
        self._user_zoomed = False
        self._apply_fit()

    def show_all(self) -> None:
        """Показать всю страну."""
        self._focus = None
        self._user_zoomed = False
        self._apply_fit()

    def _apply_fit(self) -> None:
        rect = self._focus or self._land_rect
        self.setSceneRect(self._land_rect.united(rect).adjusted(-600, -600, 600, 600))
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    # --- Масштаб --------------------------------------------------------
    def zoom(self, factor: float) -> None:
        """Изменить масштаб в заданных пределах."""
        current = self.transform().m11()
        base = self._fit_scale()
        if MIN_ZOOM * base <= current * factor <= MAX_ZOOM * base:
            self._user_zoomed = True
            self.scale(factor, factor)

    def _fit_scale(self) -> float:
        rect = self._land_rect
        return min(self.viewport().width() / rect.width(), self.viewport().height() / rect.height())

    def wheelEvent(self, event) -> None:  # noqa: N802
        """Масштабирование колёсиком."""
        self.zoom(ZOOM_STEP if event.angleDelta().y() > 0 else 1 / ZOOM_STEP)

    def _add_zoom_controls(self) -> None:
        for name, factor in (("plus", ZOOM_STEP), ("minus", 1 / ZOOM_STEP)):
            control = QToolButton(self)
            control.setObjectName("mapZoom")
            control.setIcon(icons.icon(name, "#374151", 16))
            control.setIconSize(QSize(16, 16))
            control.setFixedSize(36, 36)
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.clicked.connect(lambda _=False, f=factor: self.zoom(f))
            self._controls.append(control)

    # --- Наложения ------------------------------------------------------
    def set_overlay(self, widget: QWidget, position: str) -> None:
        """Закрепить виджет поверх карты: top_left, top_stretch, bottom_left."""
        widget.setParent(self)
        widget.show()
        self._overlays[position] = widget
        self._place_overlays()

    def refresh_overlays(self) -> None:
        """Пересчитать положение наложений после изменения их содержимого."""
        self._overlay_timer.start()

    def _apply_mask(self) -> None:
        """Скруглить углы карты."""
        if self.radius:
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), self.radius, self.radius)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def _place_overlays(self) -> None:
        width, height = self.width(), self.height()
        y = height - OVERLAY_MARGIN
        for control in reversed(self._controls):
            y -= control.height()
            control.move(width - control.width() - OVERLAY_MARGIN, y)
            y -= 1
        for position, widget in self._overlays.items():
            widget.adjustSize()
            if position == "top_left":
                widget.move(OVERLAY_MARGIN, OVERLAY_MARGIN)
            elif position == "top_stretch":
                widget.setFixedWidth(width - OVERLAY_MARGIN * 2)
                widget.move(OVERLAY_MARGIN, OVERLAY_MARGIN)
            elif position == "bottom_left":
                widget.move(OVERLAY_MARGIN, height - widget.height() - OVERLAY_MARGIN)

    def resizeEvent(self, event) -> None:  # noqa: N802
        """Подогнать карту и наложения под новый размер."""
        super().resizeEvent(event)
        self._apply_mask()
        if not self._user_zoomed:
            self._apply_fit()
        self._place_overlays()

    def showEvent(self, event) -> None:  # noqa: N802
        """Подогнать карту при первом показе."""
        super().showEvent(event)
        if not self._user_zoomed:
            self._apply_fit()
        self._place_overlays()


def _smooth_path(points: list[QPointF]) -> QPainterPath:
    """Построить ломаную со слегка изогнутыми участками."""
    path = QPainterPath(points[0])
    for a, b in zip(points, points[1:], strict=False):
        dx, dy = b.x() - a.x(), b.y() - a.y()
        length = hypot(dx, dy)
        if length == 0:
            continue
        bend = min(length * 0.08, 16)
        control = QPointF((a.x() + b.x()) / 2 - dy / length * bend, (a.y() + b.y()) / 2 + dx / length * bend)
        path.quadTo(control, b)
    return path
