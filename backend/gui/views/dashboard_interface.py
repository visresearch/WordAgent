"""Responsive token usage dashboard built with PySide6 and QFluentWidgets."""

from __future__ import annotations

from datetime import datetime
from math import ceil, floor, log10

from PySide6.QtCharts import QBarSet, QCategoryAxis, QChart, QChartView, QStackedBarSeries
from PySide6.QtCore import QMargins, QObject, QPointF, QRectF, QRunnable, QThreadPool, QTimer, Signal, Slot, Qt
from PySide6.QtGui import QColor, QCursor, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QGraphicsRectItem,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    SegmentedWidget,
    StrongBodyLabel,
    TitleLabel,
    isDarkTheme,
    qconfig,
)
from gui.desktop.theme import ERROR_TEXT, SECONDARY_TEXT
from gui.i18n import get_locale, t


SERIES = (
    ("cachedTokens", "dashboard.metrics.cachedTokens", QColor("#3b82f6")),
    ("inputTokens", "dashboard.metrics.inputTokens", QColor("#a855f7")),
    ("outputTokens", "dashboard.metrics.outputTokens", QColor("#22c55e")),
)

METRIC_CARDS = SERIES + (("cacheHitRate", "dashboard.metrics.cacheHitRate", QColor("#f59e0b")),)


class _UsageLoadSignals(QObject):
    succeeded = Signal(int, str, object)
    failed = Signal(int, str, str)


class _UsageLoadWorker(QRunnable):
    """Load SQLite usage data outside the Qt GUI thread."""

    def __init__(self, request_id: int, period: str):
        super().__init__()
        self.request_id = request_id
        self.period = period
        self.signals = _UsageLoadSignals()

    @Slot()
    def run(self):
        try:
            from app.services.token_usage import query_token_usage_sync

            payload = query_token_usage_sync(self.period, full_day=True)
        except Exception as exc:
            self.signals.failed.emit(self.request_id, self.period, str(exc))
            return
        self.signals.succeeded.emit(self.request_id, self.period, payload)


class _UsageChartView(QChartView):
    """Chart view that reports the mouse across the whole plotting area."""

    plotMouseMoved = Signal(QPointF)
    plotMouseLeft = Signal()

    def __init__(self, chart: QChart, parent=None):
        super().__init__(chart, parent)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

    def drawForeground(self, painter, exposed):
        super().drawForeground(painter, exposed)
        chart = self.chart()
        series = chart.series()
        axes = chart.axes(Qt.Vertical)
        if not series or not axes:
            return
        stack = series[0]
        sets = stack.barSets()
        plot = chart.mapRectToScene(chart.plotArea())
        if not sets or not sets[0].count() or plot.isEmpty():
            return

        slot = plot.width() / sets[0].count()
        width = slot * stack.barWidth()
        scale = plot.height() / axes[0].max()
        for index in range(sets[0].count()):
            heights = [bar.at(index) * scale for bar in sets]
            height = sum(heights)
            if height <= 0:
                continue
            left = plot.left() + (index + 0.5) * slot - width / 2
            top = plot.bottom() - height
            radius = min(6.0, width / 2, height)
            outline = QPainterPath()
            # Extend the rounded bottom below the baseline so only the top corners are clipped.
            outline.addRoundedRect(QRectF(left, top, width, height + radius), radius, radius)
            painter.save()
            painter.setClipPath(outline, Qt.IntersectClip)
            # Overpaint from top to bottom to keep adjacent colors flush at fractional pixels.
            for bar, segment in zip(reversed(sets), reversed(heights)):
                if segment > 0:
                    painter.fillRect(QRectF(left, top, width, plot.bottom() - top), bar.color())
                    top += segment
            painter.restore()

    def mouseMoveEvent(self, event):
        position = event.position()
        if self.chart().plotArea().contains(position):
            self.plotMouseMoved.emit(position)
        else:
            self.plotMouseLeft.emit()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.plotMouseLeft.emit()
        super().leaveEvent(event)


class _MetricCard(CardWidget):
    def __init__(self, title: str, color: QColor, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(82)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(3)
        self._caption = CaptionLabel(title, self)
        self._caption.setTextColor(color, color.lighter(135))
        self.value = StrongBodyLabel("0", self)
        layout.addWidget(self._caption)
        layout.addWidget(self.value)

    def setTitle(self, title: str):
        """Update the card caption (used on language change)."""
        self._caption.setText(title)


class DashboardInterface(QWidget):
    """Usage dashboard with hourly bars for today and daily bars for the past week."""

    usageRecorded = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dashboardInterface")
        self._period = "today"
        self._display_period = "today"
        self._points: list[dict] = []
        self._time_axis: QCategoryAxis | None = None
        self._label_stride = 0
        self._load_request_id = 0
        self._load_workers: dict[int, _UsageLoadWorker] = {}
        self._thread_pool = QThreadPool.globalInstance()
        self._last_database_stamp: tuple | None = None
        self._usage_refresh_pending = False

        # The API and Qt GUI normally share one process, so a successful Token
        # write can refresh the visible dashboard immediately. The timer below
        # is a cheap file-stamp fallback for separate-process development runs.
        from app.services.token_usage import subscribe_token_usage_updates

        self.usageRecorded.connect(self._on_usage_recorded, Qt.QueuedConnection)
        self._unsubscribe_usage_updates = subscribe_token_usage_updates(self._emit_usage_recorded)
        self.destroyed.connect(self._unsubscribe_usage_listener)

        self._database_poll_timer = QTimer(self)
        self._database_poll_timer.setInterval(2000)
        self._database_poll_timer.timeout.connect(self._poll_database_change)
        self._database_poll_timer.start()

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 28)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        self._title_label = TitleLabel(t("dashboard.title"), self)
        title_col.addWidget(self._title_label)
        self._subtitle_label = CaptionLabel(t("dashboard.subtitle"), self)
        self._subtitle_label.setTextColor(*SECONDARY_TEXT)
        title_col.addWidget(self._subtitle_label)
        header.addLayout(title_col)
        header.addStretch(1)

        self._period_selector = SegmentedWidget(self)
        for route_key, text in (("today", t("dashboard.period.today")), ("7d", t("dashboard.period.7d"))):
            self._period_selector.addItem(routeKey=route_key, text=text)
        self._period_selector.setCurrentItem("today")
        self._period_selector.currentItemChanged.connect(self._set_period)
        header.addWidget(self._period_selector, alignment=Qt.AlignVCenter)
        root.addLayout(header)

        metrics = QHBoxLayout()
        metrics.setSpacing(12)
        self._metric_cards: dict[str, _MetricCard] = {}
        self._metric_title_keys: dict[str, str] = {}
        for key, title_key, color in METRIC_CARDS:
            card = _MetricCard(t(title_key), color, self)
            self._metric_cards[key] = card
            self._metric_title_keys[key] = title_key
            metrics.addWidget(card, 1)
        root.addLayout(metrics)

        chart_card = CardWidget(self)
        chart_layout = QVBoxLayout(chart_card)
        chart_layout.setContentsMargins(14, 14, 14, 10)
        chart_layout.setSpacing(8)
        chart_header = QHBoxLayout()
        self._chart_title_label = StrongBodyLabel(self._chart_title(), chart_card)
        chart_header.addWidget(self._chart_title_label)
        chart_header.addStretch(1)
        self._status = BodyLabel(t("dashboard.status.loading"), chart_card)
        self._status.setTextColor(*SECONDARY_TEXT)
        chart_header.addWidget(self._status)
        chart_layout.addLayout(chart_header)

        self._chart = QChart()
        self._chart.setMargins(QMargins(0, 2, 0, 0))
        self._chart.setBackgroundVisible(False)
        self._chart.setPlotAreaBackgroundVisible(False)
        self._chart.legend().setAlignment(Qt.AlignBottom)
        self._hover_band = QGraphicsRectItem(self._chart)
        self._hover_band.setPen(QPen(Qt.NoPen))
        self._hover_band.setZValue(-1)
        self._hover_band.setAcceptedMouseButtons(Qt.NoButton)
        self._hover_band.hide()
        self._chart_view = _UsageChartView(self._chart, chart_card)
        self._chart_view.setRenderHint(QPainter.Antialiasing)
        self._chart_view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._chart_view.setMinimumHeight(280)
        self._chart_view.plotMouseMoved.connect(self._show_plot_hover)
        chart_layout.addWidget(self._chart_view, 1)

        self._detail_label = QLabel(self._chart_view)
        self._detail_label.setTextFormat(Qt.RichText)
        self._detail_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        shadow = QGraphicsDropShadowEffect(self._detail_label)
        shadow.setBlurRadius(14)
        shadow.setOffset(0, 3)
        shadow.setColor(QColor(32, 35, 49, 48))
        self._detail_label.setGraphicsEffect(shadow)
        self._detail_label.hide()
        self._chart_view.plotMouseLeft.connect(self._hide_hover)
        self._chart.plotAreaChanged.connect(self._update_axis_labels)
        root.addWidget(chart_card, 1)

        from gui.i18n import subscribe_locale_changed

        subscribe_locale_changed(self._retranslate)
        self._apply_chart_theme()
        qconfig.themeChangedFinished.connect(self._apply_chart_theme)

    def _apply_chart_theme(self):
        dark = isDarkTheme()
        surface = "#2c2c2c" if dark else "#ffffff"
        text = "#eeeeee" if dark else "#242632"
        border = "#474950" if dark else "#e1e3e9"
        self._chart_view.setStyleSheet(f"background: {surface}; border: none; border-radius: 8px;")
        self._hover_band.setBrush(QColor("#3b3d44" if dark else "#eeeff3"))
        self._chart.legend().setLabelColor(QColor(text))
        self._chart.setTitleBrush(QColor(text))
        self._detail_label.setStyleSheet(
            f"QLabel {{ background: {surface}; color: {text}; font-size: 12px; "
            f"border: 1px solid {border}; border-radius: 8px; padding: 8px 11px; }}"
        )
        self._apply_axis_colors()

    def _apply_axis_colors(self):
        dark = isDarkTheme()
        for axis in self._chart.axes():
            axis.setLabelsColor(QColor("#c1c3cc" if dark else "#656875"))
            axis.setGridLinePen(QPen(QColor("#464850" if dark else "#e6e8ee"), 1))

    def _chart_title(self) -> str:
        return t("dashboard.chart.hourly" if self._display_period == "today" else "dashboard.chart.daily")

    def _retranslate(self, _locale: str = ""):
        """Update all translatable labels on this page after a language change."""
        self._title_label.setText(t("dashboard.title"))
        self._subtitle_label.setText(t("dashboard.subtitle"))
        self._chart_title_label.setText(self._chart_title())
        for route_key, text in (("today", t("dashboard.period.today")), ("7d", t("dashboard.period.7d"))):
            item = self._period_selector.widget(route_key)
            if item is not None:
                item.setText(text)
        # METRIC_CARDS now stores i18n keys; resolve t() for each card.
        for key, card in self._metric_cards.items():
            title_key = self._metric_title_keys.get(key)
            if title_key is not None:
                card.setTitle(t(title_key))
        self.refresh()

    def _set_period(self, period: str):
        if self._period == period:
            return
        self._period = period
        self.refresh()

    def _emit_usage_recorded(self):
        """May be called by the API thread; Qt queues the actual UI update."""
        self.usageRecorded.emit()

    @Slot()
    def _on_usage_recorded(self):
        self._last_database_stamp = self._database_stamp()
        if self.isVisible():
            self.refresh()
        else:
            self._usage_refresh_pending = True

    @Slot()
    def _poll_database_change(self):
        if not self.isVisible():
            return
        current_stamp = self._database_stamp()
        if self._last_database_stamp is None:
            self._last_database_stamp = current_stamp
            return
        if current_stamp != self._last_database_stamp:
            self._last_database_stamp = current_stamp
            self.refresh()

    @staticmethod
    def _database_stamp() -> tuple:
        try:
            from app.core.config import get_data_dir

            db_path = get_data_dir() / "wence_ai.db"
            candidates = (db_path, db_path.with_name(f"{db_path.name}-wal"))
            return (datetime.now().date(),) + tuple(
                (path.exists(), path.stat().st_mtime_ns, path.stat().st_size) if path.exists() else (False, 0, 0)
                for path in candidates
            )
        except OSError:
            return ()

    @Slot()
    def _unsubscribe_usage_listener(self, *_args):
        unsubscribe = getattr(self, "_unsubscribe_usage_updates", None)
        if unsubscribe is not None:
            unsubscribe()
            self._unsubscribe_usage_updates = None

    @staticmethod
    def _y_tick_step(maximum: int) -> int:
        if maximum <= 2:
            return 1
        half = maximum * 1.04 / 2
        magnitude = 10 ** floor(log10(half))
        factor = next(f for f in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if f * magnitude >= half)
        return ceil(factor * magnitude)

    @staticmethod
    def _token_label(value: int) -> str:
        if get_locale().startswith("zh"):
            units = ((100_000_000, "亿"), (10_000_000, "千万"), (10_000, "万"))
        else:
            units = ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "k"))
        for divisor, suffix in units:
            if value >= divisor:
                return f"{value / divisor:g}{suffix}"
        return str(value)

    def refresh(self):
        self._last_database_stamp = self._database_stamp()
        self._usage_refresh_pending = False
        self._load_request_id += 1
        request_id = self._load_request_id
        period = self._period
        self._status.setText(t("dashboard.status.loading"))
        self._status.setTextColor(*SECONDARY_TEXT)
        self._status.setToolTip("")

        worker = _UsageLoadWorker(request_id, period)
        worker.signals.succeeded.connect(self._on_load_succeeded)
        worker.signals.failed.connect(self._on_load_failed)
        self._load_workers[request_id] = worker
        self._thread_pool.start(worker)

    @Slot(int, str, object)
    def _on_load_succeeded(self, request_id: int, period: str, payload: object):
        self._load_workers.pop(request_id, None)
        if request_id != self._load_request_id or period != self._period:
            return
        if not isinstance(payload, dict):
            self._on_load_failed(request_id, period, t("dashboard.status.invalid"))
            return
        self._render(payload)
        has_usage = any(int(value or 0) for value in payload.get("totals", {}).values())
        self._status.setText(t("dashboard.status.hover") if has_usage else t("dashboard.status.empty"))

    @Slot(int, str, str)
    def _on_load_failed(self, request_id: int, period: str, error: str):
        self._load_workers.pop(request_id, None)
        if request_id != self._load_request_id or period != self._period:
            return
        self._render({})
        self._status.setText(t("dashboard.status.failed"))
        self._status.setTextColor(*ERROR_TEXT)
        self._status.setToolTip(error)

    def _render(self, payload: dict):
        self._display_period = payload.get("range", self._period)
        self._chart_title_label.setText(self._chart_title())
        totals = payload.get("totals") if isinstance(payload.get("totals"), dict) else {}
        for key, card in self._metric_cards.items():
            if key == "cacheHitRate":
                input_tokens = max(0, int(totals.get("inputTokens", 0) or 0))
                cached_tokens = max(0, int(totals.get("cachedTokens", 0) or 0))
                total_prompt_tokens = input_tokens + cached_tokens
                hit_rate = min(100.0, cached_tokens / total_prompt_tokens * 100) if total_prompt_tokens else 0.0
                card.value.setText(f"{hit_rate:.1f}%")
            else:
                card.value.setText(f"{int(totals.get(key, 0) or 0):,}")

        raw_points = payload.get("points")
        self._points = raw_points if isinstance(raw_points, list) else []
        self._hide_hover()
        self._time_axis = None
        self._label_stride = 0
        self._chart.removeAllSeries()
        for axis in self._chart.axes():
            self._chart.removeAxis(axis)
            axis.deleteLater()
        if not self._points:
            self._chart.setTitle(t("dashboard.chart.empty"))
            return
        self._chart.setTitle("")

        max_y = max(sum(point.get(key) or 0 for key, _, _ in SERIES) for point in self._points)
        step = self._y_tick_step(max_y)
        series = QStackedBarSeries()
        series.setBarWidth(0.88)
        # Qt stacks bottom-up; SERIES lists the visible layers from top to bottom.
        for key, title_key, color in reversed(SERIES):
            bar_set = QBarSet(t(title_key))
            bar_set.setColor(color)
            bar_set.setPen(QPen(Qt.NoPen))
            bar_set.append([point.get(key) or 0 for point in self._points])
            series.append(bar_set)
        self._chart.addSeries(series)

        axis_x = QCategoryAxis()
        axis_x.setStartValue(-0.5)
        axis_x.setRange(-0.5, len(self._points) - 0.5)
        axis_y = QCategoryAxis()
        axis_y.setStartValue(-step)
        for value in (0, step, 2 * step):
            axis_y.append(self._token_label(value), value)
        axis_y.setRange(0, 2 * step)
        font = self._chart.font()
        font.setPixelSize(12)
        for axis, alignment in ((axis_x, Qt.AlignBottom), (axis_y, Qt.AlignLeft)):
            axis.setLabelsPosition(QCategoryAxis.AxisLabelsPositionOnValue)
            axis.setLabelsFont(font)
            axis.setLineVisible(False)
            axis.setMinorGridLineVisible(False)
            axis.setGridLineVisible(axis is axis_y)
            self._chart.addAxis(axis, alignment)
            series.attachAxis(axis)

        # Hide the native square bars after attachment. The view paints the same series with rounded tops.
        self._apply_axis_colors()
        series.setOpacity(0)
        self._time_axis = axis_x
        self._update_axis_labels()
        if self._chart_view.viewport().underMouse():
            pos = self._chart_view.viewport().mapFromGlobal(QCursor.pos())
            self._show_plot_hover(QPointF(pos))

    def _update_axis_labels(self):
        self._hide_hover()
        axis = self._time_axis
        if axis is None:
            return
        width = self._chart.plotArea().width()
        label_width = QFontMetricsF(axis.labelsFont()).horizontalAdvance("00:00") + 14
        hourly = self._display_period == "today"
        stride = 2 if hourly and width < label_width * len(self._points) else 1
        if stride == self._label_stride:
            return
        self._label_stride = stride
        for label in axis.categoriesLabels():
            axis.remove(label)
        for index in range(stride - 1, len(self._points), stride):
            start = datetime.fromisoformat(self._points[index]["timestamp"])
            axis.append(start.strftime("%H:%M" if hourly else "%m/%d"), index)

    def _hide_hover(self):
        self._hover_band.hide()
        self._detail_label.hide()

    def _show_plot_hover(self, position: QPointF):
        plot = self._chart.plotArea()
        if not self._points or plot.width() <= 0 or not plot.contains(position):
            self._hide_hover()
            return
        slot = plot.width() / len(self._points)
        index = min(len(self._points) - 1, int((position.x() - plot.left()) / slot))
        point = self._points[index]
        start = datetime.fromisoformat(point["timestamp"])
        self._hover_band.setRect(plot.left() + index * slot, plot.top(), slot, plot.height())
        self._hover_band.show()
        if self._display_period == "7d":
            heading = f"{start:%Y/%m/%d} · {t('dashboard.chart.dailyTotal')}"
        else:
            heading = f"{start:%Y/%m/%d %H:%M}"

        rows = "".join(
            f"<tr><td><span style='color:{color.name()}'>■</span> {t(title_key)}</td>"
            f"<td align='right'>&nbsp;&nbsp;{point[key]:,}</td></tr>"
            for key, title_key, color in SERIES
        )
        self._detail_label.setText(f"<b>{heading}</b><table cellspacing='2'>{rows}</table>")
        self._detail_label.adjustSize()
        gap = 12
        x = position.x() + gap
        if x + self._detail_label.width() > plot.right():
            x = position.x() - gap - self._detail_label.width()
        y = min(position.y() + gap, plot.bottom() - self._detail_label.height())
        self._detail_label.move(round(max(plot.left(), x)), round(max(plot.top(), y)))
        self._detail_label.show()
        self._detail_label.raise_()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
