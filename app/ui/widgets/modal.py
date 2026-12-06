"""Модальное окно без рамки с затемнением и размытием фона."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QDialog, QFrame, QLabel, QPushButton, QVBoxLayout, QWidget

from app.ui import icons
from app.ui.widgets.base import add_shadow, hbox, label, vbox

BLUR_FACTOR = 5
TINT = QColor(40, 50, 75, 110)


class ModalDialog(QDialog):
    """Основа диалогов: карточка по центру, затемнённый размытый фон."""

    def __init__(self, parent: QWidget | None, width: int) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        self.card = QFrame()
        self.card.setObjectName("dialogCard")
        self.card.setFixedWidth(width)
        add_shadow(self.card, blur=40, alpha=70, dy=8)
        root.addWidget(self.card)
        self.content = QVBoxLayout(self.card)
        self.content.setContentsMargins(0, 0, 0, 0)
        self.content.setSpacing(0)
        self._overlay: QLabel | None = None

    def add_header(self, title: str, subtitle: str, icon_name: str = "plus") -> None:
        """Шапка: иконка, заголовок, подзаголовок и кнопка закрытия."""
        box = QFrame()
        box.setObjectName("plusBox")
        box.setFixedSize(44, 44)
        mark = QLabel(box)
        mark.setPixmap(icons.pixmap(icon_name, "#2563EB", 20))
        mark.setGeometry(12, 12, 20, 20)
        close = QPushButton()
        close.setObjectName("plainIcon")
        close.setIcon(icons.icon("x", "#6B7280", 18))
        close.setFixedSize(30, 30)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.reject)
        head = QFrame()
        head.setLayout(
            hbox(
                box,
                vbox(label(title, "h2"), label(subtitle, "muted"), spacing=1),
                None,
                close,
                spacing=14,
                margins=(24, 20, 20, 18),
            )
        )
        head.setStyleSheet(
            "QFrame { border-bottom: 1px solid #E5E9F2; } QLabel { border: none; }QFrame#plusBox { border: none; }"
        )
        self.content.addWidget(head)

    def add_footer(self, *widgets) -> None:
        """Подвал с кнопками, прижатыми вправо."""
        footer = QFrame()
        footer.setObjectName("dialogFooter")
        footer.setLayout(hbox(None, *widgets, spacing=10, margins=(24, 14, 24, 14)))
        self.content.addWidget(footer)

    def exec(self) -> int:
        """Показать диалог поверх размытого снимка главного окна."""
        self._show_overlay()
        try:
            self._center()
            return super().exec()
        finally:
            self._hide_overlay()

    def _center(self) -> None:
        self.adjustSize()
        parent = self.parentWidget()
        if parent is None:
            return
        window = parent.window()
        center = window.mapToGlobal(window.rect().center())
        self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)

    def _show_overlay(self) -> None:
        parent = self.parentWidget()
        if parent is None or not parent.window().isVisible():
            return
        window = parent.window()
        shot = window.grab()
        small = shot.scaled(
            max(1, shot.width() // BLUR_FACTOR),
            max(1, shot.height() // BLUR_FACTOR),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        blurred = small.scaled(
            shot.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        painter = QPainter(blurred)
        painter.fillRect(blurred.rect(), TINT)
        painter.end()
        self._overlay = QLabel(window)
        self._overlay.setPixmap(blurred)
        self._overlay.setScaledContents(True)
        self._overlay.setGeometry(window.rect())
        self._overlay.show()

    def _hide_overlay(self) -> None:
        if self._overlay is not None:
            self._overlay.deleteLater()
            self._overlay = None
