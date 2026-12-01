"""iOS 27 per-device sources: the merged stream is rebuilt per minute (D1a, R16). Synthetic rows only (R4)."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from app import upstream
from app.features import MetricRule, pick_metric_value

NY = ZoneInfo("America/New_York")
FOUR = dt.time(4, 0)
OLD_DAY = dt.date(2026, 11, 28)  # before iOS 27 sources: one unnamed stream
NEW_DAY = dt.date(2026, 11, 29)  # after: every reading names its device(s)
SWITCH_DAY = dt.date(2026, 11, 30)  # switches from the unnamed stream to device sources at noon


def at(day: dt.date, hour: int, minute: int = 0, second: int = 0) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(hour, minute, second), tzinfo=NY)


ROWS = [
    # (time, metric, source, qty, vavg)
    (at(OLD_DAY, 10), "step_count", "", 1000, None),
    (at(OLD_DAY, 11), "step_count", "", 500, None),
    # The devices take turns: no source holds the whole day.
    (at(NEW_DAY, 10), "step_count", "Watch|Phone", 800, None),
    (at(NEW_DAY, 10, 1), "step_count", "Watch", 150, None),
    (at(NEW_DAY, 18), "step_count", "Phone", 50, None),
    # One minute exported twice: an old odd-second bucket and the device bucket. It counts once.
    (at(NEW_DAY, 12, 0, 18), "step_count", "", 40, None),
    (at(NEW_DAY, 12), "step_count", "Watch|Phone", 40, None),
    (at(SWITCH_DAY, 9), "step_count", "", 300, None),
    (at(SWITCH_DAY, 15), "step_count", "Watch", 700, None),
    # Two devices measured the same minute and neither reading is combined: one is kept, not added.
    (at(NEW_DAY, 9), "heart_rate", "Watch", None, 60),
    (at(NEW_DAY, 9), "heart_rate", "Phone", None, 80),
    (at(NEW_DAY, 9, 1), "heart_rate", "Watch", None, 70),
]


@pytest.fixture
def ios27_rows(admin_engine):
    with admin_engine.begin() as conn:
        for t, metric, source, qty, vavg in ROWS:
            conn.execute(
                text(
                    "INSERT INTO metric_samples (time, metric, source, unit, qty, vavg) "
                    "VALUES (:t, :m, :s, 'count', :q, :v)"
                ),
                {"t": t, "m": metric, "s": source, "q": qty, "v": vavg},
            )
    yield
    with admin_engine.begin() as conn:
        conn.execute(text("DELETE FROM metric_samples"))


def _merged(rows, metric: str, day: dt.date, agg: str) -> float | None:
    day_rows = [r for r in rows if r.metric == metric and r.day == day]
    return pick_metric_value(day_rows, MetricRule(agg))


def test_feature_rows_sum_device_sources_minute_by_minute(db, ios27_rows):
    rows = upstream.metric_day_rows(db, NY, FOUR)
    assert _merged(rows, "step_count", OLD_DAY, "sum") == 1500
    assert _merged(rows, "step_count", NEW_DAY, "sum") == 1040  # 800 + 150 + 50 + the double-exported 40 once
    assert _merged(rows, "step_count", SWITCH_DAY, "sum") == 1000
    # 09:00 keeps Phone's 80 or Watch's 60, never both readings, so the mean over the day's two minutes is 75 or 65.
    assert _merged(rows, "heart_rate", NEW_DAY, "avg") in (65, 75)


def test_named_sources_stay_available_for_a_source_priority(db, ios27_rows):
    rows = [r for r in upstream.metric_day_rows(db, NY, FOUR) if r.metric == "step_count" and r.day == NEW_DAY]
    by_source = {r.source: r.sum for r in rows}
    assert by_source == {"": 1040, "Watch|Phone": 840, "Watch": 150, "Phone": 50}
    assert pick_metric_value(rows, MetricRule("sum", source_priority=("Watch",))) == 150


def test_today_reads_the_same_merged_stream(db, ios27_rows):
    rows = upstream.metric_by_source(db, "step_count", "sum", NY, FOUR, OLD_DAY, SWITCH_DAY)
    merged = {r.day: r.value for r in rows if r.source == ""}
    assert merged == {OLD_DAY: 1500, NEW_DAY: 1040, SWITCH_DAY: 1000}
