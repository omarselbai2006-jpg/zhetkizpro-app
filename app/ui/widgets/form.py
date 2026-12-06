"""Элементы форм: поле с подписью и ошибкой, выбор даты."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import config, utils
from app.ui import icons
from app.ui.widgets.base import button, hbox, icon_label, label, vbox

DATE_MIN_WIDTH = 135


class Field(QWidget):
    """Подпись, виджет ввода и сообщение об ошибке под ним."""

    def __init__(self, title: str, widget: QWidget, required: bool = False) -> None:
        super().__init__()
        self.widget = widget
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        caption = QLabel(f'{title} <span style="color:#DC2626">*</span>' if required else title)
        caption.setObjectName("fieldLabel")
        layout.addWidget(caption)
        layout.addWidget(widget)
        self._mark = icon_label("alert-circle", config.COLORS["red"], 13)
        self._text = label("", "error")
        self._error_row = QWidget()
        self._error_row.setLayout(hbox(self._mark, self._text, None, spacing=4))
        self._error_row.hide()
        layout.addWidget(self._error_row)

    def set_error(self, message: str | None) -> bool:
        """Показать ошибку у поля. Возвращает True, если ошибки нет."""
        self._error_row.setVisible(bool(message))
        self._text.setText(message or "")
        self.widget.setProperty("error", "true" if message else "false")
        self.widget.style().unpolish(self.widget)
        self.widget.style().polish(self.widget)
        return not message


def line_edit(placeholder: str = "", icon_name: str | None = None) -> QLineEdit:
    """Поле ввода с необязательной иконкой слева."""
    widget = QLineEdit()
    widget.setPlaceholderText(placeholder)
    if icon_name:
        widget.addAction(icons.icon(icon_name, "#6B7280", 17), QLineEdit.ActionPosition.LeadingPosition)
    return widget


def combo(items: list[tuple[str, object]] | None = None, icon_name: str | None = None) -> QComboBox:
    """Выпадающий список из пар (подпись, значение)."""
    widget = QComboBox()
    for text, value in items or []:
        widget.addItem(text, value)
    if icon_name:
        widget.setIconSize(QSize(17, 17))
        qicon = icons.icon(icon_name, "#6B7280", 17)
        for index in range(widget.count()):
            widget.setItemIcon(index, qicon)
    return widget


def select_value(widget: QComboBox, value: object) -> None:
    """Выбрать пункт по значению."""
    index = widget.findData(value)
    if index >= 0:
        widget.setCurrentIndex(index)


def to_qdate(value: date) -> QDate:
    """Преобразовать date в QDate."""
    return QDate(value.year, value.month, value.day)


def from_qdate(value: QDate) -> date:
    """Преобразовать QDate в date."""
    return date(value.year(), value.month(), value.day())


def date_edit(value: date | None = None) -> QDateEdit:
    """Поле даты с календарём в формате 02.11.2026."""
    widget = QDateEdit()
    widget.setCalendarPopup(True)
    widget.setDisplayFormat("dd.MM.yyyy")
    widget.setMinimumWidth(DATE_MIN_WIDTH)
    widget.setDate(to_qdate(value or date.today()))
    return widget


class DateRangeButton(QPushButton):
    """Кнопка-фильтр периода с выпадающей панелью."""

    range_changed = Signal()

    def __init__(self, start: date | None, end: date | None) -> None:
        super().__init__()
        self.start = start
        self.end = end
        self.setIcon(icons.icon("calendar", "#6B7280", 17))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._open)
        self._refresh()

    def _refresh(self) -> None:
        if self.start and self.end:
            self.setText(f"{self.start:%d.%m} – {utils.fmt_date(self.end)}")
        else:
            self.setText("Барлық кезең")

    def set_range(self, start: date | None, end: date | None) -> None:
        """Задать период и сообщить об изменении."""
        self.start, self.end = start, end
        self._refresh()
        self.range_changed.emit()

    def _open(self) -> None:
        """Показать панель выбора периода под кнопкой."""
        panel = _RangePopup(self)
        panel.move(self.mapToGlobal(self.rect().bottomLeft()))
        panel.show()


class _RangePopup(QFrame):
    """Панель с быстрыми периодами и двумя датами."""

    PRESETS = (("Бүгін", 0), ("3 күн", 2), ("7 күн", 6), ("30 күн", 29))

    def __init__(self, owner: DateRangeButton) -> None:
        super().__init__(owner, Qt.WindowType.Popup)
        self.owner = owner
        self.setObjectName("subCard")
        today = date.today()
        presets = []
        for text, days in self.PRESETS:
            item = button(text)
            item.clicked.connect(lambda _=False, d=days: self._preset(d))
            presets.append(item)
        everything = button("Барлығы")
        everything.clicked.connect(lambda: self._apply(None, None))
        self.date_from = date_edit(owner.start or today)
        self.date_to = date_edit(owner.end or today)
        self.error = label("", "error")
        self.error.hide()
        apply_button = button("Қолдану", "primary")
        apply_button.clicked.connect(self._apply_custom)
        layout = vbox(
            hbox(*presets, everything, spacing=6),
            hbox(self.date_from, label("—", "muted"), self.date_to, spacing=6),
            self.error,
            apply_button,
            spacing=10,
            margins=(14, 14, 14, 14),
        )
        self.setLayout(layout)

    def _preset(self, days: int) -> None:
        self._apply(utils.date.fromisoformat(utils.days_ago(days)), date.today())

    def _apply_custom(self) -> None:
        from app.services.validation import validate_date_range

        start, end = from_qdate(self.date_from.date()), from_qdate(self.date_to.date())
        message = validate_date_range(start, end)
        if message:
            self.error.setText(message)
            self.error.show()
            return
        self._apply(start, end)

    def _apply(self, start: date | None, end: date | None) -> None:
        self.close()
        self.owner.set_range(start, end)
