"""Диаграммы QtCharts в едином оформлении."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCharts import (
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QChart,
    QChartView,
    QLineSeries,
    QPieSeries,
    QScatterSeries,
    QValueAxis,
)
from PySide6.QtCore import QMargins, QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from app import config

C = config.COLORS
SERIES_COLORS = ("#2563EB", "#16A34A", "#F59E0B", "#DC2626", "#8B5CF6", "#0EA5E9", "#64748B", "#14B8A6")
MAX_FACTOR = 1.18
FONT_SIZE = 10


def _chart() -> QChart:
    """Пустая диаграмма без рамки и фона."""
    chart = QChart()
    chart.setBackgroundVisible(False)
    chart.setMargins(QMargins(0, 0, 0, 0))
    chart.setBackgroundRoundness(0)
    chart.legend().hide()
    chart.setLocalizeNumbers(True)
    chart.setAnimationOptions(QChart.AnimationOption.NoAnimation)
    return chart


def view_of(chart: QChart) -> QChartView:
    """Обернуть диаграмму в виджет со сглаживанием."""
    view = QChartView(chart)
    view.setRenderHint(QPainter.RenderHint.Antialiasing)
    view.setStyleSheet("background: transparent;")
    return view


def _style_axis(axis, grid: bool = False, labels: bool = True) -> None:
    axis.setGridLineVisible(grid)
    axis.setLabelsVisible(labels)
    axis.setLineVisible(False)
    if grid:
        axis.setGridLineColor(QColor(C["border"]))
    axis.setLabelsColor(QColor(C["muted"]))
    axis.setLabelsFont(QFont("Segoe UI", FONT_SIZE - 1))


def update_bars(
    chart_view: QChartView,
    categories: Sequence[str],
    values: Sequence[float],
    digits: int = 2,
    highlight: int | None = -1,
    color: str = C["primary"],
    soft: str = "#BDD3FA",
) -> None:
    """Перестроить столбчатую диаграмму; highlight выделяет один столбец."""
    chart = chart_view.chart()
    chart.removeAllSeries()
    for axis in chart.axes():
        chart.removeAxis(axis)
    bars = QBarSet("")
    bars.append(list(values))
    if highlight is None:
        bars.setColor(QColor(color))
    else:
        bars.setColor(QColor(soft))
        bars.setSelectedColor(QColor(color))
        if values:
            bars.selectBar(highlight % len(values))
    bars.setBorderColor(QColor(0, 0, 0, 0))
    bars.setLabelColor(QColor(C["text_2"]))
    bars.setLabelFont(QFont("Segoe UI", FONT_SIZE, QFont.Weight.DemiBold))
    series = QBarSeries()
    series.append(bars)
    series.setBarWidth(0.45)
    series.setLabelsVisible(True)
    series.setLabelsPosition(QBarSeries.LabelsPosition.LabelsOutsideEnd)
    series.setLabelsFormat("@value")
    series.setLabelsPrecision(digits + 1)
    chart.addSeries(series)
    axis_x = QBarCategoryAxis()
    axis_x.append(list(categories))
    _style_axis(axis_x)
    chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
    series.attachAxis(axis_x)
    axis_y = QValueAxis()
    axis_y.setRange(0, (max(values) if len(values) else 1) * MAX_FACTOR or 1)
    _style_axis(axis_y, labels=False)
    chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(axis_y)


def bar_chart() -> QChartView:
    """Создать пустую столбчатую диаграмму."""
    return view_of(_chart())


class DonutChart(QWidget):
    """Кольцевая диаграмма с подписью в центре."""

    def __init__(self) -> None:
        super().__init__()
        self.chart = _chart()
        self.view = view_of(self.chart)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)
        self.center = QLabel(self)
        self.center.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.center.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_data(self, slices: Sequence[tuple[str, float, str]], html_center: str) -> None:
        """Показать доли (название, значение, цвет) и текст в центре."""
        self.chart.removeAllSeries()
        series = QPieSeries()
        series.setHoleSize(0.62)
        series.setPieSize(0.95)
        for name, value, color in slices:
            item = series.append(name, value)
            item.setColor(QColor(color))
            item.setBorderColor(QColor("white"))
            item.setBorderWidth(1)
        self.chart.addSeries(series)
        self.center.setText(html_center)
        self._place()

    def _place(self) -> None:
        self.center.adjustSize()
        self.center.move((self.width() - self.center.width()) // 2, (self.height() - self.center.height()) // 2)

    def resizeEvent(self, event) -> None:  # noqa: N802
        """Держать подпись по центру."""
        super().resizeEvent(event)
        self._place()


def _axis(title: str, low: float, high: float, grid: bool = True) -> QValueAxis:
    axis = QValueAxis()
    axis.setRange(low, high)
    axis.setTitleText(title)
    axis.setTitleFont(QFont("Segoe UI", FONT_SIZE - 1))
    axis.setTitleBrush(QColor(C["muted"]))
    axis.setTickCount(6)
    _style_axis(axis, grid=grid)
    axis.setLineVisible(True)
    axis.setLinePenColor(QColor(C["border_2"]))
    return axis


def update_lines(
    chart_view: QChartView,
    x: Sequence[float],
    series_data: Sequence[tuple[str, Sequence[float]]],
    x_title: str,
    y_title: str,
    marker_x: float | None = None,
) -> None:
    """Линейный график с легендой и необязательной вертикальной отметкой."""
    chart = chart_view.chart()
    chart.removeAllSeries()
    for axis in chart.axes():
        chart.removeAxis(axis)
    values = [v for _name, ys in series_data for v in ys]
    low, high = min(values, default=0.0), max(values, default=1.0)
    pad = (high - low) * 0.1 or 1.0
    axis_x = _axis(x_title, min(x), max(x))
    axis_y = _axis(y_title, max(0.0, low - pad) if low >= 0 else low - pad, high + pad)
    if all(float(v).is_integer() for v in x):
        axis_x.setLabelFormat("%d")
        axis_x.setTickCount(len(x))
    chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
    chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
    for i, (name, ys) in enumerate(series_data):
        line = QLineSeries()
        line.setName(name)
        line.setPen(QPen(QColor(SERIES_COLORS[i % len(SERIES_COLORS)]), 2.2))
        for a, b in zip(x, ys, strict=True):
            line.append(QPointF(float(a), float(b)))
        chart.addSeries(line)
        line.attachAxis(axis_x)
        line.attachAxis(axis_y)
    if marker_x is not None:
        marker = QLineSeries()
        marker.setPen(QPen(QColor(C["muted"]), 1.2, Qt.PenStyle.DashLine))
        marker.append(QPointF(marker_x, axis_y.min()))
        marker.append(QPointF(marker_x, axis_y.max()))
        chart.addSeries(marker)
        marker.attachAxis(axis_x)
        marker.attachAxis(axis_y)
        chart.legend().markers(marker)[0].setVisible(False)
    chart.legend().setVisible(True)
    chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)


def update_scatter(chart_view: QChartView, actual: Sequence[float], predicted: Sequence[float]) -> None:
    """Диаграмма «факт против прогноза» с линией идеального совпадения."""
    chart = chart_view.chart()
    chart.removeAllSeries()
    for axis in chart.axes():
        chart.removeAxis(axis)
    top = max([*actual, *predicted, 1.0]) * 1.05
    axis_x = _axis("Факт, сағ", 0, top)
    axis_y = _axis("Болжам, сағ", 0, top)
    chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
    chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
    ideal = QLineSeries()
    ideal.setName("Идеал")
    ideal.setPen(QPen(QColor(C["faint"]), 1.4, Qt.PenStyle.DashLine))
    ideal.append(QPointF(0, 0))
    ideal.append(QPointF(top, top))
    points = QScatterSeries()
    points.setName("Тапсырыстар")
    points.setMarkerSize(7)
    points.setColor(QColor(C["primary"]))
    points.setBorderColor(QColor("white"))
    for a, b in zip(actual, predicted, strict=True):
        points.append(QPointF(float(a), float(b)))
    for series in (ideal, points):
        chart.addSeries(series)
        series.attachAxis(axis_x)
        series.attachAxis(axis_y)
    chart.legend().setVisible(True)
    chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)


def line_chart() -> QChartView:
    """Создать пустой линейный график или диаграмму рассеяния."""
    return view_of(_chart())
