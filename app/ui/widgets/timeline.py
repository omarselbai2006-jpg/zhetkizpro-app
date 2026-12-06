"""Вертикальный таймлайн: история заказа и остановки маршрута."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app import config
from app.ui.widgets.base import label

C = config.COLORS
DONE = "done"
CURRENT = "current"
PENDING = "pending"
RAIL_WIDTH = 34


@dataclass
class TimelineItem:
    """Элемент таймлайна."""

    title: str
    subtitle: str
    state: str = PENDING
    badge: str = ""
    right: str = ""


class _Rail(QWidget):
    """Точка (или номер) и соединительная линия одного элемента."""

    def __init__(self, item: TimelineItem, first: bool, last: bool, next_done: bool, numbered: bool) -> None:
        super().__init__()
        self.item = item
        self.first, self.last, self.next_done = first, last, next_done
        self.numbered = numbered
        self.setFixedWidth(RAIL_WIDTH)

    def sizeHint(self) -> QSize:  # noqa: N802
        """Ширина фиксирована, высота определяется текстом."""
        return QSize(RAIL_WIDTH, 40)

    def paintEvent(self, _event) -> None:  # noqa: N802
        """Нарисовать линию и узел."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() / 2
        radius = 13 if self.numbered else 7.5
        cy = radius + 3
        if not self.last:
            pen = QPen(
                QColor(C["green"] if self.item.state == DONE and self.next_done else "#D5DBE7"),
                2 if self.item.state == DONE else 1.5,
            )
            if not (self.item.state == DONE and self.next_done):
                pen.setStyle(Qt.PenStyle.DashLine if self.numbered else Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            painter.drawLine(int(cx), int(cy + radius), int(cx), self.height())
        if self.item.state == DONE:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(C["green"]))
        elif self.item.state == CURRENT:
            if self.numbered:
                painter.setPen(QPen(QColor("#CFE0FD"), 3))
                painter.setBrush(QColor(C["primary"]))
            else:
                painter.setPen(QPen(QColor(C["primary"]), 2.4))
                painter.setBrush(QColor("white"))
        else:
            painter.setPen(QPen(QColor("#C9D1DF"), 1.6))
            painter.setBrush(QColor("white"))
        painter.drawEllipse(QRectF(cx - radius, cy - radius, radius * 2, radius * 2))
        if self.numbered:
            font = QFont(self.font())
            font.setBold(True)
            font.setPixelSize(12)
            painter.setFont(font)
            painter.setPen(QColor("white" if self.item.state != PENDING else C["text_2"]))
            painter.drawText(
                QRectF(cx - radius, cy - radius, radius * 2, radius * 2), Qt.AlignmentFlag.AlignCenter, self.item.badge
            )


class Timeline(QWidget):
    """Список событий с вертикальной осью."""

    def __init__(self, numbered: bool = False) -> None:
        super().__init__()
        self.numbered = numbered
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

    def set_items(self, items: list[TimelineItem]) -> None:
        """Перестроить таймлайн."""
        while self._layout.count():
            entry = self._layout.takeAt(0)
            if entry.widget():
                entry.widget().deleteLater()
        for i, item in enumerate(items):
            next_done = i + 1 < len(items) and items[i + 1].state in (DONE, CURRENT)
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(10)
            layout.addWidget(_Rail(item, i == 0, i == len(items) - 1, next_done, self.numbered))
            texts = QVBoxLayout()
            texts.setContentsMargins(0, 2, 0, 14)
            texts.setSpacing(2)
            texts.addWidget(label(item.title, "h3"))
            subtitle = label(item.subtitle, "small", wrap=True)
            subtitle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            texts.addWidget(subtitle)
            layout.addLayout(texts, 1)
            if item.right:
                time = QLabel(item.right)
                time.setStyleSheet("font-weight: 600;")
                layout.addWidget(time, 0, Qt.AlignmentFlag.AlignTop)
            self._layout.addWidget(row)
        self._layout.addStretch(1)
