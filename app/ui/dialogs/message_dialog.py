"""Простое информационное окно и диалог подтверждения удаления (макет, окно 6)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QLabel, QVBoxLayout, QWidget

from app import config
from app.ui import icons
from app.ui.widgets.base import button, label
from app.ui.widgets.modal import ModalDialog

C = config.COLORS


def _mark(icon_name: str, soft: str, color: str) -> QLabel:
    """Круглая подложка с иконкой."""
    mark = QLabel()
    mark.setFixedSize(84, 84)
    mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
    mark.setPixmap(icons.pixmap(icon_name, color, 32))
    mark.setStyleSheet(f"background: {soft}; border-radius: 42px;")
    return mark


class MessageDialog(ModalDialog):
    """Сообщение с одной кнопкой."""

    def __init__(self, parent: QWidget | None, title: str, text: str, icon_name: str = "alert-circle") -> None:
        super().__init__(parent, 460)
        body = QVBoxLayout()
        body.setContentsMargins(32, 24, 32, 20)
        body.setSpacing(10)
        body.addWidget(_mark(icon_name, C["primary_soft"], C["primary"]), 0, Qt.AlignmentFlag.AlignHCenter)
        heading = label(title, "h2")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(heading)
        message = label(text, "muted", wrap=True)
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(message)
        self.content.addLayout(body)
        ok = button("Жақсы", "primary")
        ok.clicked.connect(self.accept)
        self.add_footer(ok)


class ConfirmDeleteDialog(ModalDialog):
    """Подтверждение необратимого удаления."""

    def __init__(self, parent: QWidget | None, title: str, html_text: str, notify_label: str | None = None) -> None:
        super().__init__(parent, 505)
        body = QVBoxLayout()
        body.setContentsMargins(40, 24, 40, 22)
        body.setSpacing(10)
        body.addWidget(_mark("alert-triangle", C["red_soft"], C["red"]), 0, Qt.AlignmentFlag.AlignHCenter)
        heading = label(title, "h2")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(heading)
        message = QLabel(html_text)
        message.setObjectName("muted")
        message.setWordWrap(True)
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(message)
        self.notify = QCheckBox(notify_label or "")
        self.notify.setVisible(bool(notify_label))
        body.addWidget(self.notify, 0, Qt.AlignmentFlag.AlignHCenter)
        self.content.addLayout(body)
        cancel = button("Жоқ, қалдыру")
        cancel.clicked.connect(self.reject)
        confirm = button("Иә, жою", "danger", "trash")
        confirm.clicked.connect(self.accept)
        self.add_footer(cancel, confirm)


class ConfirmDialog(ModalDialog):
    """Обычное подтверждение действия (не удаления)."""

    def __init__(
        self, parent: QWidget | None, title: str, text: str, confirm_text: str = "Иә", icon_name: str = "alert-circle"
    ) -> None:
        super().__init__(parent, 460)
        body = QVBoxLayout()
        body.setContentsMargins(32, 24, 32, 20)
        body.setSpacing(10)
        body.addWidget(_mark(icon_name, C["primary_soft"], C["primary"]), 0, Qt.AlignmentFlag.AlignHCenter)
        heading = label(title, "h2")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(heading)
        message = label(text, "muted", wrap=True)
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(message)
        self.content.addLayout(body)
        cancel = button("Болдырмау")
        cancel.clicked.connect(self.reject)
        confirm = button(confirm_text, "primary", icon_name)
        confirm.clicked.connect(self.accept)
        self.add_footer(cancel, confirm)


def order_delete_text(code: str, client: str) -> str:
    """Текст подтверждения удаления заказа."""
    return f"<b>{code}</b> ({client}) тапсырысы дерекқордан біржола жойылады. Бұл әрекетті қайтару мүмкін емес."
