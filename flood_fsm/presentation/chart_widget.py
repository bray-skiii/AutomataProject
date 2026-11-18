"""
Water level time-series chart component implemented using PySide6 QtCharts.
Justification: QtCharts is natively bundled in PySide6, providing hardware-accelerated,
zero-external-dependency time-series plotting with customized threshold overlays.
"""

from __future__ import annotations

from typing import List, Optional, Tuple
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QVBoxLayout, QWidget
from PySide6.QtCharts import QChart, QChartView, QLineSeries, QValueAxis


class WaterLevelChartWidget(QWidget):
    """
    Real-time water level chart displaying continuous hydrograph curve
    and standard Marikina flood response threshold indicator lines.
    """

    def __init__(
        self,
        prep_threshold: float = 15.0,
        critical_threshold: float = 16.0,
        forced_threshold: float = 18.0,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.prep_threshold = prep_threshold
        self.critical_threshold = critical_threshold
        self.forced_threshold = forced_threshold

        self._points: List[Tuple[float, float]] = []

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.chart = QChart()
        self.chart.setTitle("River Water Level Hydrograph (m) & Early Warning Thresholds")
        self.chart.setTitleFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        self.chart.legend().setVisible(True)
        self.chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        self.chart.setAnimationOptions(QChart.AnimationOption.NoAnimation)

        # 1. Main water level series
        self.series_level = QLineSeries()
        self.series_level.setName("River Level (m)")
        pen_level = QPen(QColor("#38bdf8"), 2.5)
        self.series_level.setPen(pen_level)
        self.series_level.setPointsVisible(True)
        self.chart.addSeries(self.series_level)

        # 2. Threshold reference lines
        # Forced (18m)
        self.series_forced = QLineSeries()
        self.series_forced.setName(f"Forced Evacuation ({self.forced_threshold:.1f} m)")
        pen_forced = QPen(QColor("#ef4444"), 1.8, Qt.PenStyle.DashLine)
        self.series_forced.setPen(pen_forced)
        self.chart.addSeries(self.series_forced)

        # Critical (16m)
        self.series_critical = QLineSeries()
        self.series_critical.setName(f"Mandatory Evacuation ({self.critical_threshold:.1f} m)")
        pen_critical = QPen(QColor("#f97316"), 1.8, Qt.PenStyle.DashLine)
        self.series_critical.setPen(pen_critical)
        self.chart.addSeries(self.series_critical)

        # Prep (15m)
        self.series_prep = QLineSeries()
        self.series_prep.setName(f"Preparation Range ({self.prep_threshold:.1f} m)")
        pen_prep = QPen(QColor("#eab308"), 1.8, Qt.PenStyle.DashLine)
        self.series_prep.setPen(pen_prep)
        self.chart.addSeries(self.series_prep)

        # Axes
        self.axis_x = QValueAxis()
        self.axis_x.setTitleText("Simulated Time (Minutes)")
        self.axis_x.setLabelFormat("%d")
        self.axis_x.setRange(0, 15)
        self.axis_x.setTickCount(16)
        self.chart.addAxis(self.axis_x, Qt.AlignmentFlag.AlignBottom)

        self.axis_y = QValueAxis()
        self.axis_y.setTitleText("Water Level (m)")
        self.axis_y.setLabelFormat("%.1f")
        self.axis_y.setRange(12.0, 20.0)
        self.chart.addAxis(self.axis_y, Qt.AlignmentFlag.AlignLeft)

        # Attach series to axes
        for s in [self.series_level, self.series_forced, self.series_critical, self.series_prep]:
            s.attachAxis(self.axis_x)
            s.attachAxis(self.axis_y)

        self.chart_view = QChartView(self.chart)
        self.chart_view.setRenderHint(QPainter.RenderHint.Antialiasing)
        layout.addWidget(self.chart_view)

        self._update_threshold_lines(max_x=15.0)

    def _update_threshold_lines(self, max_x: float) -> None:
        """Stretch horizontal threshold reference dashed lines across current x range."""
        bound_x = max(15.0, max_x)
        self.series_forced.clear()
        self.series_forced.append(0.0, self.forced_threshold)
        self.series_forced.append(bound_x, self.forced_threshold)

        self.series_critical.clear()
        self.series_critical.append(0.0, self.critical_threshold)
        self.series_critical.append(bound_x, self.critical_threshold)

        self.series_prep.clear()
        self.series_prep.append(0.0, self.prep_threshold)
        self.series_prep.append(bound_x, self.prep_threshold)

    def add_reading_point(self, minute: float, level: float) -> None:
        """Append a new data point to hydrograph and adjust axes dynamically."""
        self._points.append((minute, level))
        self.series_level.append(minute, level)

        # Dynamic axis scaling
        max_x = max(15.0, minute + 2.0)
        self.axis_x.setRange(0, max_x)

        all_y = [p[1] for p in self._points] + [self.prep_threshold, self.critical_threshold, self.forced_threshold]
        min_y = max(0.0, min(all_y) - 1.5)
        max_y = max(20.0, max(all_y) + 1.5)
        self.axis_y.setRange(min_y, max_y)

        self._update_threshold_lines(max_x)

    def reset_chart(self) -> None:
        """Clear all historical series data."""
        self._points.clear()
        self.series_level.clear()
        self.axis_x.setRange(0, 15)
        self.axis_y.setRange(12.0, 20.0)
        self._update_threshold_lines(max_x=15.0)

    def apply_theme(self, is_dark: bool) -> None:
        """Adjust chart theme styling for dark or light mode."""
        if is_dark:
            self.chart.setTheme(QChart.ChartTheme.ChartThemeDark)
            self.chart.setBackgroundBrush(QColor("#0f172a"))
            self.chart.setTitleBrush(QColor("#f8fafc"))
            self.axis_x.setLabelsBrush(QColor("#94a3b8"))
            self.axis_x.setTitleBrush(QColor("#cbd5e1"))
            self.axis_y.setLabelsBrush(QColor("#94a3b8"))
            self.axis_y.setTitleBrush(QColor("#cbd5e1"))
        else:
            self.chart.setTheme(QChart.ChartTheme.ChartThemeLight)
            self.chart.setBackgroundBrush(QColor("#ffffff"))
            self.chart.setTitleBrush(QColor("#0f172a"))
            self.axis_x.setLabelsBrush(QColor("#475569"))
            self.axis_x.setTitleBrush(QColor("#1e293b"))
            self.axis_y.setLabelsBrush(QColor("#475569"))
            self.axis_y.setTitleBrush(QColor("#1e293b"))

