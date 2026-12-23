"""Daily and hourly token bars retain totals, rounded stacks and interval-specific hover."""

import os
import sqlite3
from datetime import datetime, timedelta
from math import ceil

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCharts import QStackedBarSeries
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.services.llm import usage as token_usage
from gui.i18n import t
from gui.views.dashboard_interface import DashboardInterface


@pytest.fixture
def usage_db(tmp_path, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 1, 17, 23, 45)

    monkeypatch.setattr(token_usage, "datetime", Clock)
    monkeypatch.setattr("gui.views.dashboard_interface.datetime", Clock)
    monkeypatch.setattr(token_usage, "get_data_dir", lambda: tmp_path)
    with sqlite3.connect(tmp_path / "wence_ai.db") as db:
        db.executescript("""
            CREATE TABLE token_daily(bucket_time TEXT, input_tokens INT, output_tokens INT, cached_tokens INT);
            CREATE TABLE token_weekly(usage_date TEXT, input_tokens INT, output_tokens INT, cached_tokens INT);
            INSERT INTO token_daily VALUES
                ('2026-01-16 23:00:00', 100, 20, 40),
                ('2026-01-17 00:00:00', 60, 15, 30),
                ('2026-01-17 01:00:00', 40, 5, 10),
                ('2026-01-17 02:00:00', 6, 2, 4);
            INSERT INTO token_weekly VALUES
                ('2026-01-10', 2000, 80, 75),
                ('2026-01-11', 80, 6, 50),
                ('2026-01-16', 100, 20, 40),
                ('2026-01-17', 106, 22, 44);
        """)


def test_hourly_buckets_and_legacy_daily_totals(usage_db):
    today = token_usage.query_token_usage_sync("today", full_day=True)
    assert len(today["points"]) == 24
    assert today["points"][0] == {
        "timestamp": "2026-01-17T00:00:00",
        "inputTokens": 30,
        "cachedTokens": 30,
        "outputTokens": 15,
    }
    assert today["points"][1] == {
        "timestamp": "2026-01-17T01:00:00",
        "inputTokens": 30,
        "cachedTokens": 10,
        "outputTokens": 5,
    }
    assert today["points"][2]["inputTokens"] == 2

    week = token_usage.query_token_usage_sync("7d", full_day=True)
    assert len(week["points"]) == 7
    assert week["points"][0] == {
        "timestamp": "2026-01-11",
        "inputTokens": 30,
        "cachedTokens": 50,
        "outputTokens": 6,
    }
    assert week["points"][-2]["inputTokens"] == 60
    assert week["points"][-1] == {"timestamp": "2026-01-17", **today["totals"]}
    assert all(p["outputTokens"] == 0 for p in week["points"][1:5])
    assert week["totals"] == {"inputTokens": 152, "cachedTokens": 134, "outputTokens": 48}

    # The public usage API still returns hours for today and days for the weekly total.
    assert len(token_usage.query_token_usage_sync("today")["points"]) == 24
    original_week = token_usage.query_token_usage_sync("7d")
    assert len(original_week["points"]) == 7
    assert original_week["totals"] == week["totals"]


def assert_rounded_top(view, index):
    chart = view.chart()
    plot = chart.plotArea()
    (series,) = chart.series()
    sets = series.barSets()
    slot = plot.width() / sets[0].count()
    center = plot.left() + (index + 0.5) * slot
    left = center - slot * series.barWidth() / 2
    total = sum(bar.at(index) for bar in sets)
    top = plot.bottom() - total * plot.height() / chart.axes(Qt.Vertical)[0].max()
    color = next(bar.color() for bar in reversed(sets) if bar.at(index))
    image = view.grab().toImage()

    def pixel(x, y):
        ratio = image.devicePixelRatio()
        return image.pixelColor(round(x * ratio), round(y * ratio))

    # The first row contains the cap in the center and background at the outer corner.
    assert pixel(ceil(left), ceil(top)) == pixel(ceil(left) - 2, ceil(top))
    assert pixel(center, ceil(top) + 1) == color
    assert pixel(ceil(left) + 1, ceil(top) + 6) == color
    assert pixel(center, plot.bottom() - 2).name() == "#22c55e"


def test_stack_width_sizes_with_plot_and_hover_shows_the_correct_interval(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(DashboardInterface, "refresh", lambda self: None)
    widget = DashboardInterface()
    widget.resize(900, 560)
    widget.show()
    day = datetime(2024, 6, 1)
    points = [
        {
            "timestamp": (day + timedelta(hours=n)).isoformat(),
            "inputTokens": 360,
            "cachedTokens": 240,
            "outputTokens": 600,
        }
        for n in range(24)
    ]
    try:
        widget._render({"points": points})
        chart = widget._chart
        (series,) = chart.series()
        assert isinstance(series, QStackedBarSeries)
        assert [bar.at(0) for bar in series.barSets()] == [600, 360, 240]
        assert chart.axes(Qt.Vertical)[0].max() >= 1200
        widths = []
        for width, stride in ((720, 2), (1500, 1), (720, 2)):
            widget.resize(width, 560)
            app.processEvents()
            view = widget._chart_view
            plot = chart.plotArea()
            (axis,) = chart.axes(Qt.Horizontal)
            assert axis.categoriesLabels() == [f"{hour:02}:00" for hour in range(stride - 1, 24, stride)]
            assert not axis.isLineVisible() and not axis.isGridLineVisible()
            assert series.barSets()[0].count() == 24
            slot = plot.width() / len(points)
            center = round(plot.left() + 2.5 * slot)
            row = round(plot.bottom() - 4)
            assert_rounded_top(view, 2)
            image = view.grab().toImage()
            pixel_ratio = image.devicePixelRatio()
            color = series.barSets()[0].color()
            painted = sum(
                image.pixelColor(round(x * pixel_ratio), round(row * pixel_ratio)) == color
                for x in range(round(center - slot / 2), round(center + slot / 2))
            )
            assert painted == pytest.approx(slot * 0.88, abs=2)
            widths.append(painted)
            QTest.mouseMove(view.viewport(), QPoint(center, row))
            app.processEvents()
            assert widget._detail_label.isVisible()
            detail = widget._detail_label.text()
            assert "2024/06/01 02:00" in detail
            assert widget._hover_band.isVisible()
            band = widget._hover_band.rect()
            assert band.left() == pytest.approx(plot.left() + 2 * slot)
            assert band.width() == pytest.approx(slot)
            assert band.height() == pytest.approx(plot.height())
            assert widget._detail_label.graphicsEffect() is not None
            image = view.grab().toImage()
            band_color = image.pixelColor(round(center * pixel_ratio), round((plot.top() + 3) * pixel_ratio))
            assert band_color == widget._hover_band.brush().color()
            assert image.pixelColor(round(center * pixel_ratio), round(row * pixel_ratio)) == color
            assert all(str(count) in detail for count in (240, 360, 600))
            QTest.mouseMove(view.viewport(), QPoint(1, 1))
            app.processEvents()
            assert not widget._detail_label.isVisible() and not widget._hover_band.isVisible()
        assert widths[1] > widths[0]
    finally:
        widget.close()
        widget.deleteLater()


def test_week_view_has_seven_rounded_bars_with_daily_hover(usage_db, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(DashboardInterface, "refresh", lambda self: None)
    widget = DashboardInterface()
    widget._period = "7d"
    widget.resize(850, 550)
    widget.show()
    try:
        widget._render(token_usage.query_token_usage_sync("7d", full_day=True))
        app.processEvents()
        chart = widget._chart
        assert chart.axes(Qt.Horizontal)[0].count() == 7
        assert chart.axes(Qt.Horizontal)[0].categoriesLabels() == [f"01/{day}" for day in range(11, 18)]
        assert chart.series()[0].barSets()[0].count() == 7
        assert widget._chart_title_label.text() == t("dashboard.chart.daily")
        assert widget._metric_cards["cachedTokens"].value.text() == "134"
        plot = chart.plotArea()
        assert_rounded_top(widget._chart_view, 6)
        for index, expected in [(0, "2026/01/11"), (5, "2026/01/16"), (6, "2026/01/17")]:
            pos = QPoint(round(plot.left() + (index + 0.5) * plot.width() / 7), round(plot.center().y()))
            QTest.mouseMove(widget._chart_view.viewport(), pos)
            app.processEvents()
            assert widget._detail_label.isVisible()
            detail = widget._detail_label.text()
            assert expected in detail
            assert t("dashboard.chart.dailyTotal") in detail
            assert "00:00" not in detail
            if index == 0:
                assert all(f";{value}</td>" in detail for value in (30, 50, 6))
    finally:
        widget.close()
        widget.deleteLater()


@pytest.mark.asyncio
async def test_recording_usage_retains_midnight_six_days_ago(tmp_path, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.models.db_models import TokenDaily, TokenWeekly

    path = tmp_path / "wence_ai.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    monkeypatch.setattr(token_usage, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(token_usage, "AsyncSessionLocal", async_sessionmaker(engine))
    try:
        async with engine.begin() as connection:
            await connection.run_sync(TokenDaily.__table__.create)
            await connection.run_sync(TokenWeekly.__table__.create)
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        with sqlite3.connect(path) as db:
            for days_ago in (6, 7):
                time = (midnight - timedelta(days=days_ago)).isoformat(" ")
                db.execute("INSERT INTO token_daily VALUES (?, 18, 4, 8, ?)", (time, time))
        await token_usage.record_token_usage(input_tokens=100, cached_tokens=70, output_tokens=30)
        week = token_usage.query_token_usage_sync("7d", full_day=True)
        assert week["points"][0]["inputTokens"] == 10
        assert week["totals"] == {"inputTokens": 40, "cachedTokens": 78, "outputTokens": 34}
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT COUNT(*) FROM token_daily").fetchone() == (2,)
    finally:
        await engine.dispose()
