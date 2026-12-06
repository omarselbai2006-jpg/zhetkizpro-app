"""Базовые строительные блоки интерфейса."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import config, utils
from app.ui import icons


def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    """Создать QLabel со стилем из темы."""
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


def hbox(*items, spacing: int = 8, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QHBoxLayout:
    """Горизонтальный layout; None в items означает растяжку."""
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    _fill(layout, items)
    return layout


def vbox(*items, spacing: int = 8, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QVBoxLayout:
    """Вертикальный layout; None в items означает растяжку."""
    layout = QVBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    _fill(layout, items)
    return layout


def _fill(layout, items) -> None:
    """Добавить виджеты, вложенные layout и растяжки."""
    for item in items:
        if item is None:
            layout.addStretch(1)
        elif isinstance(item, QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)


def divider() -> QFrame:
    """Горизонтальная линия-разделитель."""
    line = QFrame()
    line.setObjectName("divider")
    return line


def button(text: str, kind: str = "", icon_name: str | None = None) -> QPushButton:
    """Кнопка с вариантом оформления: primary, danger, dangerOutline, dangerSoft."""
    widget = QPushButton(text)
    if kind:
        widget.setObjectName(kind)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon_name:
        white = kind in ("primary", "danger")
        red = kind in ("dangerOutline", "dangerSoft")
        color = "#FFFFFF" if white else config.COLORS["red"] if red else "#374151"
        widget.setIcon(icons.icon(icon_name, color, 17))
        widget.setIconSize(QSize(17, 17))
    return widget


def link_button(text: str) -> QPushButton:
    """Кнопка-ссылка."""
    return button(text, "linkButton")


def icon_button(icon_name: str, tooltip: str = "", size: int = 18) -> QPushButton:
    """Квадратная кнопка с иконкой."""
    widget = QPushButton()
    widget.setObjectName("iconButton")
    widget.setIcon(icons.icon(icon_name, "#374151", size))
    widget.setIconSize(QSize(size, size))
    widget.setToolTip(tooltip)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


def icon_label(icon_name: str, color: str = "#4B5563", size: int = 18) -> QLabel:
    """QLabel с иконкой."""
    widget = QLabel()
    widget.setPixmap(icons.pixmap(icon_name, color, size))
    widget.setFixedSize(size, size)
    return widget


def add_shadow(widget: QWidget, blur: int = 24, alpha: int = 22, dy: int = 4) -> None:
    """Добавить виджету мягкую тень."""
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(blur)
    shadow.setOffset(0, dy)
    shadow.setColor(QColor(25, 45, 95, alpha))
    widget.setGraphicsEffect(shadow)


class Card(QFrame):
    """Белая карточка со скруглением и мягкой тенью."""

    def __init__(
        self, parent: QWidget | None = None, margins: int = 20, spacing: int = 12, shadow: bool = True
    ) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(margins, margins, margins, margins)
        self.body.setSpacing(spacing)
        if shadow:
            add_shadow(self)


class Banner(QFrame):
    """Цветной информационный блок с иконкой."""

    STYLES = {
        "info": ("infoBanner", "alert-circle", config.COLORS["primary"]),
        "warn": ("warnBanner", "alert-circle", config.COLORS["amber_text"]),
        "danger": ("dangerBanner", "alert-triangle", config.COLORS["red"]),
        "success": ("successBanner", "check", config.COLORS["green_text"]),
    }

    def __init__(self, text: str = "", kind: str = "info", icon_name: str | None = None) -> None:
        super().__init__()
        name, default_icon, color = self.STYLES[kind]
        self.setObjectName(name)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)
        layout.addWidget(icon_label(icon_name or default_icon, color, 18), 0, Qt.AlignmentFlag.AlignTop)
        self.text = QLabel(text)
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"color: {color};")
        self.text.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.text, 1)

    def set_text(self, text: str) -> None:
        """Заменить текст блока."""
        self.text.setText(text)


class StatusBadge(QLabel):
    """Цветная «таблетка» статуса."""

    def __init__(self, status: str = "") -> None:
        super().__init__()
        self.set_status(status)

    def set_status(self, status: str) -> None:
        """Показать статус с цветом из темы."""
        bg_key, fg_key = config.STATUS_STYLE.get(status, ("gray_soft", "gray"))
        bg, fg = config.COLORS[bg_key], config.COLORS[fg_key]
        self.setText(f"● {status}" if status else "")
        self.setStyleSheet(
            f"background: {bg}; color: {fg}; border-radius: 11px; padding: 3px 10px;font-size: 12px; font-weight: 600;"
        )
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)


class Avatar(QWidget):
    """Круглый аватар с инициалами."""

    def __init__(self, name: str = "", size: int = 40, color: str | None = None, text_color: str = "white") -> None:
        super().__init__()
        self.setFixedSize(size, size)
        self.text_color = text_color
        self.color = color
        self.set_name(name, color)

    def set_name(self, name: str, color: str | None = None) -> None:
        """Обновить инициалы и цвет."""
        self.text = utils.initials(name)
        self.color = color or config.AVATAR_COLORS[sum(map(ord, name)) % len(config.AVATAR_COLORS)]
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        """Нарисовать круг и инициалы."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(self.color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(0, 0, self.width(), self.height()))
        font = QFont(self.font())
        font.setBold(True)
        font.setPixelSize(int(self.height() * 0.34))
        painter.setFont(font)
        painter.setPen(QColor(self.text_color))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text)


class SearchBar(QLineEdit):
    """Поле поиска с иконкой лупы; сигнал отправляется с задержкой."""

    search_changed = Signal(str)
    DEBOUNCE_MS = 250

    def __init__(self, placeholder: str = "") -> None:
        super().__init__()
        self.setObjectName("fieldSearch")
        self.setPlaceholderText(placeholder)
        self.addAction(icons.icon("search", "#6B7280", 17), QLineEdit.ActionPosition.LeadingPosition)
        self.setClearButtonEnabled(True)
        self._timer = QTimer(self, singleShot=True, interval=self.DEBOUNCE_MS)
        self._timer.timeout.connect(lambda: self.search_changed.emit(self.text()))
        self.textChanged.connect(lambda _text: self._timer.start())


def icon_combo(combo: QComboBox, icon_name: str) -> None:
    """Показать одну иконку слева у всех пунктов списка."""
    qicon = icons.icon(icon_name, "#6B7280", 17)
    for index in range(combo.count()):
        combo.setItemIcon(index, qicon)
    combo.setIconSize(QSize(17, 17))


class Toast(QFrame):
    """Всплывающее уведомление в правом нижнем углу окна."""

    DURATION_MS = 3200
    FADE_MS = 220
    MARGIN = 28

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 20, 12)
        layout.setSpacing(12)
        self.mark = QLabel()
        self.mark.setFixedSize(26, 26)
        self.mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.mark)
        self.title = label("", "toastTitle")
        self.text = label("", "toastText")
        layout.addLayout(vbox(self.title, self.text, spacing=2))
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._animation = QPropertyAnimation(self._effect, b"opacity", self)
        self._animation.setDuration(self.FADE_MS)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._timer = QTimer(self, singleShot=True, interval=self.DURATION_MS)
        self._timer.timeout.connect(self._fade_out)
        self._hide_timer = QTimer(self, singleShot=True, interval=self.FADE_MS)
        self._hide_timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, title: str, text: str, error: bool = False) -> None:
        """Показать сообщение."""
        self.title.setText(title)
        self.text.setText(text)
        color = config.COLORS["red"] if error else config.COLORS["green"]
        self.mark.setPixmap(icons.pixmap("alert-circle" if error else "check", "#FFFFFF", 16))
        self.mark.setStyleSheet(f"background: {color}; border-radius: 13px;")
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._animate(0.0, 1.0)
        self._timer.start()

    def reposition(self) -> None:
        """Прижать к правому нижнему углу родителя."""
        parent = self.parentWidget()
        self.move(parent.width() - self.width() - self.MARGIN, parent.height() - self.height() - self.MARGIN)

    def _animate(self, start: float, end: float) -> None:
        self._animation.stop()
        self._animation.setStartValue(start)
        self._animation.setEndValue(end)
        self._animation.start()

    def _fade_out(self) -> None:
        self._animate(1.0, 0.0)
        self._hide_timer.start()


class EmptyState(QWidget):
    """Заглушка «нет данных» для пустых списков."""

    def __init__(self, text: str = "Деректер табылмады", icon_name: str = "search") -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark = icon_label(icon_name, config.COLORS["faint"], 36)
        layout.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(label(text, "muted"), 0, Qt.AlignmentFlag.AlignHCenter)


class Paginator(QWidget):
    """Постраничная навигация: ‹ 1 2 3 … 25 ›."""

    page_changed = Signal(int)
    VISIBLE = 3

    def __init__(self, page_size: int = config.DEFAULT_PAGE_SIZE) -> None:
        super().__init__()
        self.page_size = page_size
        self.page = 1
        self.total = 0
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)

    @property
    def pages(self) -> int:
        """Количество страниц."""
        return max(1, (self.total + self.page_size - 1) // self.page_size)

    @property
    def offset(self) -> int:
        """Смещение первой записи текущей страницы."""
        return (self.page - 1) * self.page_size

    def set_total(self, total: int) -> None:
        """Обновить общее количество записей."""
        self.total = total
        self.page = min(self.page, self.pages)
        self._rebuild()

    def reset(self) -> None:
        """Вернуться на первую страницу без сигнала."""
        self.page = 1

    def _rebuild(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._add_arrow("qss-left", self.page - 1, self.page > 1)
        for number in self._numbers():
            if number is None:
                gap = QPushButton("...")
                gap.setObjectName("pagerButton")
                gap.setEnabled(False)
                self._layout.addWidget(gap)
                continue
            item = QPushButton(str(number))
            item.setObjectName("pagerButton")
            item.setCheckable(True)
            item.setChecked(number == self.page)
            item.setCursor(Qt.CursorShape.PointingHandCursor)
            item.clicked.connect(lambda _=False, n=number: self._go(n))
            self._layout.addWidget(item)
        self._add_arrow("qss-right", self.page + 1, self.page < self.pages)

    def _numbers(self) -> list[int | None]:
        """Номера видимых кнопок; None — многоточие."""
        if self.pages <= self.VISIBLE + 2:
            return list(range(1, self.pages + 1))
        start = max(1, min(self.page - 1, self.pages - self.VISIBLE))
        numbers: list[int | None] = list(range(start, start + self.VISIBLE))
        if start + self.VISIBLE <= self.pages:
            numbers += [None, self.pages]
        return numbers

    def _add_arrow(self, icon_name: str, target: int, enabled: bool) -> None:
        arrow = QPushButton()
        arrow.setObjectName("pagerButton")
        arrow.setIcon(icons.QIcon(str(config.ICONS_DIR / f"{icon_name}.svg")))
        arrow.setEnabled(enabled)
        arrow.setCursor(Qt.CursorShape.PointingHandCursor)
        arrow.clicked.connect(lambda _=False: self._go(target))
        self._layout.addWidget(arrow)

    def _go(self, page: int) -> None:
        self.page = page
        self.page_changed.emit(page)
