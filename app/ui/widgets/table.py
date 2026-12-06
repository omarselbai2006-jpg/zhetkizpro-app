"""Универсальная таблица: QTableView + QAbstractTableModel + QSortFilterProxyModel.

Строка таблицы — словарь. Способ отрисовки ячейки задаётся полем Column.kind,
поэтому заказы, курьеры и расходы используют одну и ту же реализацию.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QModelIndex,
    QPoint,
    QRect,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QStyledItemDelegate, QTableView

from app import config, utils
from app.ui import icons

SORT_ROLE = Qt.ItemDataRole.UserRole + 1
ROW_ROLE = Qt.ItemDataRole.UserRole + 2
CHECK_SIZE = 17
ACTION_SIZE = 18
ACTION_GAP = 14
ACTION_RIGHT = 12
PADDING = 8
MIN_STRETCH_WIDTH = 190
C = config.COLORS


@dataclass
class Column:
    """Описание колонки: key — ключ строки, kind — способ отрисовки."""

    key: str
    title: str
    kind: str = "text"
    width: int = 0
    sort_key: str = ""


class RecordModel(QAbstractTableModel):
    """Модель данных: список словарей плюс набор отмеченных строк."""

    checked_changed = Signal()

    def __init__(self, columns: list[Column]) -> None:
        super().__init__()
        self.columns = columns
        self.rows: list[dict[str, Any]] = []
        self.checked: set[int] = set()

    def set_rows(self, rows: list[dict[str, Any]]) -> None:
        """Заменить содержимое таблицы."""
        self.beginResetModel()
        self.rows = rows
        ids = {r["id"] for r in rows}
        self.checked &= ids
        self.endResetModel()
        self.checked_changed.emit()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802, B008
        """Количество строк."""
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802, B008
        """Количество колонок."""
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        """Заголовки колонок."""
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section].title
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        """Данные ячейки для заданной роли."""
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        column = self.columns[index.column()]
        if role == ROW_ROLE:
            return row
        value = row.get(column.key)
        if role == Qt.ItemDataRole.DisplayRole:
            return value
        if role == SORT_ROLE:
            return (
                row.get(column.sort_key or column.key, value)
                if column.kind != "two_line"
                else (row.get(column.sort_key) if column.sort_key else value[0])
            )
        return None

    def toggle(self, row_id: int) -> None:
        """Переключить отметку строки."""
        self.checked.symmetric_difference_update({row_id})
        self._notify()

    def set_all(self, state: bool) -> None:
        """Отметить все строки или снять отметки."""
        self.checked = {r["id"] for r in self.rows} if state else set()
        self._notify()

    def _notify(self) -> None:
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(self.columns) - 1))
        self.checked_changed.emit()


class CheckHeader(QHeaderView):
    """Заголовок с флажком «выбрать всё» в первой колонке."""

    toggled = Signal(bool)

    def __init__(self, parent=None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.state = False
        self.setSectionsClickable(True)

    def set_state(self, state: bool) -> None:
        """Обновить флажок."""
        self.state = state
        self.viewport().update()

    def paintSection(self, painter, rect, logical):  # noqa: N802
        """Дорисовать флажок поверх секции."""
        painter.save()
        super().paintSection(painter, rect, logical)
        painter.restore()
        if logical == 0:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            draw_check(painter, rect, self.state)

    def mousePressEvent(self, event):  # noqa: N802
        """Клик по первой секции переключает все строки."""
        if self.logicalIndexAt(event.position().toPoint()) == 0:
            self.state = not self.state
            self.viewport().update()
            self.toggled.emit(self.state)
            return
        super().mousePressEvent(event)


def draw_check(painter: QPainter, rect: QRect, checked: bool) -> None:
    """Нарисовать флажок по центру прямоугольника."""
    box = QRectF(
        rect.x() + (rect.width() - CHECK_SIZE) / 2, rect.y() + (rect.height() - CHECK_SIZE) / 2, CHECK_SIZE, CHECK_SIZE
    )
    painter.setPen(QPen(QColor(C["primary"] if checked else "#B8C1D1"), 1.4))
    painter.setBrush(QColor(C["primary"] if checked else "white"))
    painter.drawRoundedRect(box, 4, 4)
    if checked:
        painter.drawPixmap(box.adjusted(2, 2, -2, -2).toRect(), icons.pixmap("check", "#FFFFFF", 14, 3))


class RichDelegate(QStyledItemDelegate):
    """Отрисовка ячеек: аватары, бейджи, полосы загрузки, рейтинг, действия."""

    def __init__(self, table: DataTable) -> None:
        super().__init__(table)
        self.table = table

    def paint(self, painter: QPainter, option, index) -> None:
        """Нарисовать ячейку в зависимости от kind."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        column = self.table.columns[index.column()]
        row = index.data(ROW_ROLE)
        rect = option.rect
        highlighted = bool(option.state & QStyle.StateFlag.State_Selected) or row["id"] in self.table.model_.checked
        painter.fillRect(rect, QColor(C["primary_soft"] if highlighted else "white"))
        painter.setPen(QPen(QColor(C["border"]), 1))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        if highlighted and index.column() == 0:
            painter.fillRect(QRect(rect.x(), rect.y(), 3, rect.height()), QColor(C["primary"]))
        getattr(self, f"_paint_{column.kind}")(painter, rect.adjusted(PADDING, 0, -PADDING, 0), row, column)
        painter.restore()

    # --- Виды ячеек -----------------------------------------------------
    @staticmethod
    def _text(
        painter,
        rect,
        text,
        color=C["text"],
        bold=False,
        size=13,
        family=None,
        align=Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
    ) -> None:
        font = QFont(painter.font())
        font.setPixelSize(size)
        font.setBold(bold)
        if family:
            font.setFamily(family)
        painter.setFont(font)
        painter.setPen(QColor(color))
        elided = painter.fontMetrics().elidedText(str(text), Qt.TextElideMode.ElideRight, rect.width())
        painter.drawText(rect, align, elided)

    def _paint_text(self, p, rect, row, col):
        self._text(p, rect, row.get(col.key, ""))

    def _paint_bold(self, p, rect, row, col):
        self._text(p, rect, row.get(col.key, ""), bold=True)

    def _paint_mono(self, p, rect, row, col):
        self._text(p, rect, row.get(col.key, ""), color="#374151", family="Consolas")

    def _paint_check(self, p, rect, row, _col):
        draw_check(p, rect, row["id"] in self.table.model_.checked)

    def _two(self, p, rect, main, sub, bold=True, mono_sub=False):
        h = rect.height() // 2
        self._text(
            p,
            QRect(rect.x(), rect.y() + 1, rect.width(), h),
            main,
            bold=bold,
            align=Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
        )
        self._text(
            p,
            QRect(rect.x(), rect.y() + h + 1, rect.width(), h),
            sub,
            color=C["muted"],
            size=12,
            family="Consolas" if mono_sub else None,
            align=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
        )

    def _paint_two_line(self, p, rect, row, col):
        main, sub = row[col.key]
        self._two(p, rect, main, sub)

    def _paint_vehicle(self, p, rect, row, col):
        main, sub = row[col.key]
        self._two(p, rect, main, sub, bold=False, mono_sub=True)

    def _paint_avatar(self, p, rect, row, col):
        name, sub = row[col.key]
        size = 36
        y = rect.y() + (rect.height() - size) // 2
        color = C_AVATAR(name)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(rect.x(), y, size, size)
        self._text(
            p,
            QRect(rect.x(), y, size, size),
            utils.initials(name),
            color="white",
            bold=True,
            size=13,
            align=Qt.AlignmentFlag.AlignCenter,
        )
        self._two(p, rect.adjusted(size + 12, 0, 0, 0), name, sub)

    def _paint_route(self, p, rect, row, col):
        start, end = row[col.key]
        fm_font = QFont(p.font())
        fm_font.setPixelSize(13)
        p.setFont(fm_font)
        width = p.fontMetrics().horizontalAdvance(start)
        self._text(p, rect, start)
        y = rect.y() + (rect.height() - 14) // 2
        p.drawPixmap(rect.x() + width + 5, y, 14, 14, icons.pixmap("arrow-right", C["faint"], 14))
        self._text(p, rect.adjusted(width + 24, 0, 0, 0), end)

    def _paint_badge(self, p, rect, row, col):
        status = row.get(col.key, "")
        bg_key, fg_key = config.STATUS_STYLE.get(status, ("gray_soft", "gray"))
        text = f"● {status}"
        font = QFont(p.font())
        font.setPixelSize(12)
        font.setBold(True)
        p.setFont(font)
        width = p.fontMetrics().horizontalAdvance(text) + 20
        height = 22
        pill = QRectF(rect.x(), rect.y() + (rect.height() - height) / 2, min(width, rect.width()), height)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(C[bg_key]))
        p.drawRoundedRect(pill, 11, 11)
        p.setPen(QColor(C[fg_key]))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_progress(self, p, rect, row, col):
        value, share = row[col.key]
        number_width = 30
        bar_w = rect.width() - number_width - 8
        y = rect.y() + (rect.height() - 6) // 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#E9EDF5"))
        p.drawRoundedRect(QRectF(rect.x(), y, bar_w, 6), 3, 3)
        if share > 0:
            p.setBrush(QColor(col.sort_key if col.sort_key.startswith("#") else C["primary"]))
            p.drawRoundedRect(QRectF(rect.x(), y, bar_w * min(share, 1.0), 6), 3, 3)
        self._text(p, QRect(rect.x() + bar_w + 8, rect.y(), number_width, rect.height()), value)

    def _paint_rating(self, p, rect, row, col):
        y = rect.y() + (rect.height() - 16) // 2
        p.drawPixmap(rect.x(), y, 16, 16, icons.pixmap("star", C["amber"], 16))
        self._text(p, rect.adjusted(21, 0, 0, 0), utils.fmt_float(row[col.key]))

    def _paint_actions(self, p, rect, row, _col):
        for action, name, color in self.table.actions_for(row):
            area = self.table.action_rect(rect.adjusted(-PADDING, 0, PADDING, 0), action)
            p.drawPixmap(area, icons.pixmap(name, color, ACTION_SIZE))


def C_AVATAR(name: str) -> str:  # noqa: N802
    """Цвет аватара по имени (стабильный между запусками)."""
    return config.AVATAR_COLORS[sum(map(ord, name)) % len(config.AVATAR_COLORS)]


class _Proxy(QSortFilterProxyModel):
    """Сортировка по значениям SORT_ROLE с учётом разных типов."""

    def lessThan(self, left, right):  # noqa: N802
        """Сравнить значения; разнотипные сравниваются как строки."""
        a, b = left.data(SORT_ROLE), right.data(SORT_ROLE)
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)


class DataTable(QTableView):
    """Таблица с действиями в строке и отметками."""

    action_triggered = Signal(str, dict)
    row_activated = Signal(dict)
    row_selected = Signal(dict)
    checked_changed = Signal()
    sort_requested = Signal(str, bool)

    def __init__(
        self,
        columns: list[Column],
        row_height: int = 56,
        actions: tuple[tuple[str, str], ...] = (("edit", "pencil"), ("delete", "trash")),
    ) -> None:
        super().__init__()
        self.columns = columns
        self.actions = actions
        self.model_ = RecordModel(columns)
        self.proxy = _Proxy(self)
        self.proxy.setSourceModel(self.model_)
        self.proxy.setSortRole(SORT_ROLE)
        self.setModel(self.proxy)
        self.setItemDelegate(RichDelegate(self))
        self._setup_view(row_height)
        self._setup_header()
        self.model_.checked_changed.connect(self._sync_checked)
        self.selectionModel().currentRowChanged.connect(self._on_current)
        self.viewport().installEventFilter(self)
        self.setMouseTracking(True)

    def _setup_view(self, row_height: int) -> None:
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setShowGrid(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(row_height)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

    def _setup_header(self) -> None:
        self.has_check = bool(self.columns) and self.columns[0].kind == "check"
        if self.has_check:
            header = CheckHeader(self)
            header.toggled.connect(self.model_.set_all)
            self.setHorizontalHeader(header)
        header = self.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        header.setFixedHeight(44)
        for i, column in enumerate(self.columns):
            mode = QHeaderView.ResizeMode.Stretch if not column.width else QHeaderView.ResizeMode.Fixed
            header.setSectionResizeMode(i, mode)
            if column.width:
                self.setColumnWidth(i, column.width)
        self.setSortingEnabled(True)
        header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        header.sortIndicatorChanged.connect(self._on_sort)

    def resizeEvent(self, event) -> None:
        """На узком экране пропорционально сжать колонки фиксированной ширины."""
        super().resizeEvent(event)
        total = sum(c.width for c in self.columns)
        stretch = sum(not c.width for c in self.columns) * MIN_STRETCH_WIDTH
        scale = min(1.0, max(self.viewport().width() - stretch, 1) / total) if total else 1.0
        for i, column in enumerate(self.columns):
            if column.width:
                exact = column.kind in ("check", "actions")
                self.setColumnWidth(i, column.width if exact else int(column.width * scale))

    def _on_sort(self, section: int, order: Qt.SortOrder) -> None:
        if 0 <= section < len(self.columns):
            column = self.columns[section]
            self.sort_requested.emit(column.key, order == Qt.SortOrder.DescendingOrder)

    def actions_for(self, _row: dict) -> list[tuple[str, str, str]]:
        """Иконки действий строки: (действие, иконка, цвет)."""
        return [(a, name, "#374151") for a, name in self.actions]

    def action_rect(self, cell: QRect, action: str) -> QRect:
        """Область иконки действия внутри ячейки."""
        names = [a for a, _ in self.actions]
        position = len(names) - names.index(action)
        x = cell.right() - ACTION_RIGHT - position * ACTION_SIZE - (position - 1) * ACTION_GAP
        return QRect(x, cell.y() + (cell.height() - ACTION_SIZE) // 2, ACTION_SIZE, ACTION_SIZE)

    def set_rows(self, rows: list[dict]) -> None:
        """Обновить строки."""
        self.model_.set_rows(rows)

    def checked_rows(self) -> list[dict]:
        """Отмеченные строки."""
        return [r for r in self.model_.rows if r["id"] in self.model_.checked]

    def current_row(self) -> dict | None:
        """Текущая строка."""
        index = self.currentIndex()
        return index.data(ROW_ROLE) if index.isValid() else None

    def select_first(self) -> None:
        """Выбрать первую строку."""
        if self.proxy.rowCount():
            self.selectRow(0)

    def select_id(self, row_id: int) -> bool:
        """Выбрать строку по идентификатору."""
        for row in range(self.proxy.rowCount()):
            if self.proxy.index(row, 0).data(ROW_ROLE)["id"] == row_id:
                self.selectRow(row)
                return True
        return False

    def _sync_checked(self) -> None:
        if self.has_check:
            header = self.horizontalHeader()
            header.set_state(bool(self.model_.rows) and len(self.model_.checked) == len(self.model_.rows))
        self.viewport().update()
        self.checked_changed.emit()

    def _on_current(self, current, _previous) -> None:
        if current.isValid():
            self.row_selected.emit(current.data(ROW_ROLE))

    def eventFilter(self, obj, event):  # noqa: N802
        """Перехватить клики по флажкам и иконкам действий."""
        if obj is self.viewport() and event.type() in (
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick,
            QEvent.Type.MouseMove,
        ):
            return self._mouse(event)
        return super().eventFilter(obj, event)

    def _mouse(self, event) -> bool:
        point: QPoint = event.position().toPoint()
        index = self.indexAt(point)
        if not index.isValid():
            return False
        column = self.columns[index.column()]
        row = index.data(ROW_ROLE)
        if event.type() == QEvent.Type.MouseMove:
            self.viewport().setCursor(self._cursor_at(column, row, index, point))
            return False
        if column.kind == "check":
            if event.type() == QEvent.Type.MouseButtonRelease:
                self.model_.toggle(row["id"])
            return True
        if column.kind == "actions":
            for action, _name, _color in self.actions_for(row):
                if self.action_rect(self.visualRect(index), action).adjusted(-5, -5, 5, 5).contains(point):
                    if event.type() == QEvent.Type.MouseButtonRelease:
                        self.action_triggered.emit(action, row)
                    return True
        if event.type() == QEvent.Type.MouseButtonDblClick:
            self.row_activated.emit(row)
            return True
        return False

    def _cursor_at(self, column: Column, row: dict, index, point: QPoint):
        hit = column.kind == "check" or (
            column.kind == "actions"
            and any(
                self.action_rect(self.visualRect(index), a).adjusted(-5, -5, 5, 5).contains(point)
                for a, _n, _c in self.actions_for(row)
            )
        )
        return Qt.CursorShape.PointingHandCursor if hit else Qt.CursorShape.ArrowCursor

    def sizeHint(self) -> QSize:  # noqa: N802
        """Предпочтительный размер."""
        return QSize(600, 300)
