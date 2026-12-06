"""KPI-карточка и плитка статуса."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout

from app import config
from app.ui.widgets.base import Card, hbox, icon_label, label, link_button


class KpiCard(Card):
    """Карточка показателя: иконка, значение, динамика, подпись, ссылка."""

    link_clicked = Signal()

    def __init__(self, title: str, icon_name: str, color: str, soft: str, link: str = "") -> None:
        super().__init__(margins=18, spacing=4)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        badge = QLabel()
        badge.setFixedSize(30, 30)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(icon_label(icon_name, color, 16).pixmap())
        badge.setStyleSheet(f"background: {soft}; border-radius: 15px;")
        caption = label(title, "kpiTitle", wrap=True)
        caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row = hbox(badge, caption, spacing=10)
        row.setStretch(1, 1)
        self.body.addLayout(row)
        self.body.addSpacing(6)
        self.value = label("—", "kpiValue")
        self.value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.body.addWidget(self.value)
        self.trend_icon = QLabel()
        self.trend_icon.setFixedSize(16, 16)
        self.trend = QLabel()
        self.trend.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.body.addLayout(hbox(self.trend_icon, self.trend, spacing=4))
        self.note = label("", "muted", wrap=True)
        self.note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.body.addWidget(self.note)
        self.body.addStretch(1)
        if link:
            self.link = link_button(link)
            self.link.clicked.connect(self.link_clicked)
            self.body.addWidget(self.link, 0, Qt.AlignmentFlag.AlignLeft)

    def set_data(self, value: str, trend_text: str, good: bool, up: bool, note: str) -> None:
        """Обновить значение; good задаёт цвет, up — направление стрелки."""
        self.value.setText(value)
        color = config.COLORS["green"] if good else config.COLORS["red"]
        self.trend_icon.setPixmap(icon_label("trending-up" if up else "trending-down", color, 16).pixmap())
        self.trend.setText(trend_text)
        self.trend.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.note.setText(note)


class StatusTile(QFrame):
    """Плитка с цветной полосой, названием и значением."""

    def __init__(self, title: str, color: str) -> None:
        super().__init__()
        self.setObjectName("statusTile")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 10, 6)
        layout.setSpacing(6)
        bar = QFrame()
        bar.setFixedWidth(3)
        bar.setStyleSheet(f"background: {color}; border-radius: 1px; border: none;")
        layout.addWidget(bar)
        column = QVBoxLayout()
        column.setSpacing(0)
        column.addWidget(label(title, "tileTitle"))
        self.value = label("0", "tileValue")
        column.addWidget(self.value)
        layout.addLayout(column, 1)

    def set_value(self, value: int) -> None:
        """Обновить значение."""
        self.value.setText(str(value))
