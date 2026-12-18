"""Engine building blocks and wording (R10, R13)."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from app.analysis.engine import FeatureMeta, Finding
from app.analysis.pure import (
    as_daily,
    benjamini_hochberg,
    cliffs_delta,
    effective_n,
    lag1_autocorr,
    mean_shift_test,
    residualize,
    shift_days,
)
from app.analysis.sentences import happening, name, sentence

FORBIDDEN = re.compile(r"\b(cause[sd]?|causing|because|leads? to|due to|results? in|diagnos\w*)\b", re.IGNORECASE)


def test_benjamini_hochberg_matches_the_textbook_example():
    p = [0.01, 0.04, 0.03, 0.005]
    assert benjamini_hochberg(p) == pytest.approx([0.02, 0.04, 0.04, 0.02])
    assert benjamini_hochberg([]) == []


def test_effective_n_shrinks_with_shared_autocorrelation():
    none = np.zeros(10)
    ar = 0.5 ** np.arange(1, 11)
    assert effective_n(100, none, ar) == 100
    assert effective_n(100, ar, ar) == pytest.approx(100 / (1 + 2 * float(np.dot(ar, ar))))
    assert effective_n(10, np.full(10, 0.99), np.full(10, 0.99)) >= 3


def test_mean_shift_test_is_stricter_on_autocorrelated_data():
    recent, base = np.array([2.0, 2.5, 3.0, 2.2, 2.8, 2.6, 2.4]), np.linspace(0, 1, 28)
    assert mean_shift_test(recent, base, 0.0) < mean_shift_test(recent, base, 0.7)
    assert mean_shift_test(np.ones(7), np.ones(28), 0.3) == 1.0


def test_two_constant_windows_that_differ_get_a_measured_p_not_zero():
    """Every day of the last 7 after none of the 28 before: no spread within either window, so the noise is
    measured on both pooled, and more autocorrelation still means less certainty."""
    p = mean_shift_test(np.ones(7), np.zeros(28), 0.0)
    assert 0.0 < p < 0.001
    assert p < mean_shift_test(np.ones(7), np.zeros(28), 0.7) < 1.0


def test_cliffs_delta_extremes():
    assert cliffs_delta(np.array([3, 4]), np.array([1, 2])) == 1.0
    assert cliffs_delta(np.array([1, 2]), np.array([1, 2])) == 0.0


def test_residualize_removes_the_weekday_profile():
    start = dt.date(2026, 6, 1)
    values = {
        start + dt.timedelta(days=i): 10.0 + (5.0 if (start + dt.timedelta(days=i)).weekday() >= 5 else 0.0)
        for i in range(70)
    }
    resid = residualize(as_daily(values))
    assert resid.abs().max() < 1e-9


@pytest.mark.parametrize("span", [10, 12, 26, 27, 28, 60])
def test_residualize_handles_spans_shorter_and_longer_than_the_trend_window(span):
    start = dt.date(2026, 6, 1)
    values = {start + dt.timedelta(days=i): float(i % 5) + 0.1 * i for i in range(span) if i % 4 != 3}
    resid = residualize(as_daily(values))
    assert len(resid) == len(values)
    assert np.isfinite(resid.to_numpy()).all()


def test_residualize_leaves_nothing_of_a_straight_line_or_a_gentle_bend():
    start = dt.date(2026, 6, 1)
    line = {start + dt.timedelta(days=i): 3.0 + 0.2 * i for i in range(90)}
    assert residualize(as_daily(line)).abs().max() < 1e-9  # a local line follows a line to both edges
    bend = {start + dt.timedelta(days=i): 12 + 2.9 * np.sin(2 * np.pi * (i + 120) / 365) for i in range(150)}
    raw = as_daily(bend)
    assert residualize(raw).std() < 0.01 * raw.std()


def test_lag1_autocorr_uses_consecutive_days_only():
    s = as_daily({dt.date(2026, 6, 1) + dt.timedelta(days=i): float(i) for i in range(30)})
    assert lag1_autocorr(s) == pytest.approx(1.0)
    gappy = s.iloc[::2]  # no consecutive days left
    assert lag1_autocorr(gappy) == 0.0


def test_shift_days_moves_values_forward():
    s = pd.Series([1.0], index=pd.to_datetime(["2026-06-01"]))
    assert shift_days(s, 1).index[0] == pd.Timestamp("2026-06-02")


META = {
    "hl.step_count": FeatureMeta("Steps", "count", family="activity"),
    "sleep.total_h": FeatureMeta("Sleep (total)", "h", family="sleep"),
    "mood.label.anxious": FeatureMeta("Feeling: anxious", None, "count", family="mood"),
    "mood.assoc.work": FeatureMeta("Mood about: work", None, "count", family="mood"),
}


def _findings() -> list[Finding]:
    mw = {"median_with": 6.2, "median_without": 6.9}
    return [
        Finding(
            "association", "day", "hl.step_count", "sleep.total_h", 0, "spearman", 0.42, 0.001, 64, strength="moderate"
        ),
        Finding(
            "association", "day", "hl.step_count", "sleep.total_h", 1, "spearman", -0.31, 0.01, 63, strength="moderate"
        ),
        Finding(
            "association",
            "day",
            "mood.label.anxious",
            "sleep.total_h",
            0,
            "mann_whitney",
            -0.4,
            0.01,
            75,
            14,
            61,
            strength="moderate",
            details={**mw, "flag_side": "a"},
        ),
        Finding(
            "association",
            "day",
            "mood.label.anxious",
            "sleep.total_h",
            1,
            "mann_whitney",
            -0.4,
            0.01,
            75,
            14,
            61,
            strength="moderate",
            details={**mw, "flag_side": "a"},
        ),
        Finding(
            "association",
            "day",
            "sleep.total_h",
            "mood.label.anxious",
            0,
            "mann_whitney",
            -0.4,
            0.01,
            75,
            14,
            61,
            strength="moderate",
            details={**mw, "flag_side": "b"},
        ),
        Finding(
            "association",
            "day",
            "sleep.total_h",
            "mood.label.anxious",
            1,
            "mann_whitney",
            -0.4,
            0.01,
            75,
            14,
            61,
            strength="moderate",
            details={**mw, "flag_side": "b"},
        ),
        Finding(
            "association",
            "day",
            "mood.label.anxious",
            "mood.assoc.work",
            1,
            "fisher",
            0.3,
            0.01,
            80,
            14,
            66,
            strength="moderate",
            details={"rate_with": 0.31, "rate_without": 0.11},
        ),
        Finding(
            "change",
            "week",
            "hl.step_count",
            None,
            None,
            "mean_shift",
            0.6,
            0.001,
            35,
            7,
            28,
            strength="strong",
            details={"recent_mean": 9000, "base_mean": 7000, "pct": 28.6, "recent_days": 7, "base_days": 28},
        ),
        Finding(
            "association",
            "days",
            "hl.step_count",
            "sleep.total_h",
            3,
            "distributed_lag",
            0.4,
            0.001,
            80,
            strength="moderate",
            details={"curve": [0, 0.1, 0.3, 0.4, 0.3, 0.1, 0, 0], "peak": 3},
        ),
        Finding(
            "weekday",
            "week",
            "sleep.total_h",
            None,
            None,
            "kruskal",
            0.12,
            0.001,
            95,
            strength="moderate",
            details={"means": {str(k): 7.0 + k / 10 for k in range(7)}, "high": 6, "low": 0},
        ),
    ]


def test_sentences_read_naturally():
    lines = [sentence(f, META) for f in _findings()]
    assert lines[0] == "Days with higher steps tend to have higher sleep (total) (64 days, moderate)."
    assert lines[1] == "Higher steps tends to be followed by lower sleep (total) the next day (63 days, moderate)."
    assert lines[2] == (
        "On days you logged feeling anxious, sleep (total) tended to be lower: median 6 h 12 min vs 6 h 54 min "
        "(14 vs 61 days, moderate)."
    )
    assert lines[3].startswith("The day after you logged feeling anxious, sleep (total)")
    assert lines[5].startswith("The day before you logged feeling anxious, sleep (total)")
    assert lines[6].startswith("When you logged feeling anxious, you logged a mood about work the next day on 31%")
    assert (
        lines[7] == "Steps over the last 7 days averaged 9,000 count, 29% above the 28 days before "
        "(7,000 count; 7 vs 28 days, strong)."
    )
    assert lines[8] == (
        "Higher steps tends to be followed by higher sleep (total) over the next days, most around 3 days later "
        "(80 days, moderate)."
    )
    assert lines[9].startswith("Sleep (total) is highest on Sundays (7 h 36 min) and lowest on Mondays (7 h 00 min)")


def test_every_sentence_has_evidence_and_association_wording_only():
    for f in _findings():
        line = sentence(f, META)
        assert not FORBIDDEN.search(line), line
        evidence = r"\(\d+ (vs \d+ )?days(, only days with [^,]+ logged)?, (weak|moderate|strong)\)\.$"
        assert re.search(evidence + r"|; \d+ vs \d+ days, \w+\)\.$", line), line


def test_calendar_events_read_as_events():
    meta = FeatureMeta("Public holiday", kind="count", family="almanac")
    assert happening("almanac.holiday", meta) == "it was a public holiday"


def test_a_clock_time_reads_as_a_clock_time_and_its_change_in_minutes():
    meta = {"sleep.bedtime": FeatureMeta("Bedtime", "min after 18:00", family="sleep_timing")}
    f = Finding(
        "change",
        "week",
        "sleep.bedtime",
        None,
        None,
        "mean_shift",
        0.6,
        0.001,
        35,
        7,
        28,
        strength="strong",
        details={"recent_mean": 345.0, "base_mean": 300.0, "shift_min": 45.0, "recent_days": 7, "base_days": 28},
    )
    line = sentence(f, meta)
    assert line == (
        "Bedtime over the last 7 days averaged 23:45, 45 min later than the 28 days before (23:00; 7 vs 28 days, "
        "strong)."
    )
    assert not FORBIDDEN.search(line)


def _yes_no_change(n_a: int = 7, n_b: int = 28) -> Finding:
    return Finding(
        "change",
        "week",
        "tracker.day_tags.tag.walk",
        None,
        None,
        "mean_shift",
        -0.6,
        0.001,
        n_a + n_b,
        n_a,
        n_b,
        strength="strong",
        details={"yes_no": True, "recent_on": 0, "base_on": 13, "recent_days": 7, "base_days": 28},
    )


def test_a_yes_no_change_reads_in_days_not_as_an_average():
    meta = {"tracker.day_tags.tag.walk": FeatureMeta("Day: Walk", kind="count", family="t")}
    line = sentence(_yes_no_change(), meta)
    assert line == (
        "You tagged the day “Walk” on 0 of the last 7 days, down from 13 of the 28 days before (7 vs 28 days, strong)."
    )
    assert not FORBIDDEN.search(line)
    line = sentence(_yes_no_change(5, 26), meta)
    assert "0 of 5 recorded days in the last 7, down from 13 of 26 recorded days in the 28 before" in line


def test_a_change_from_none_reads_without_a_percentage():
    """From 0 on every day before there is no "% above": a tag reads in days, a count in its own unit."""
    tag = {"tracker.day_tags.tag.walk": FeatureMeta("Day: Walk", kind="count", family="t")}
    f = replace(
        _yes_no_change(),
        effect=0.71,
        details={"yes_no": True, "from_zero": True, "recent_on": 5, "base_on": 0, "recent_days": 7, "base_days": 28},
    )
    assert sentence(f, tag) == (
        "You tagged the day “Walk” on 5 of the last 7 days, up from 0 of the 28 days before (7 vs 28 days, strong)."
    )
    meta = {"tracker.coffee.total": FeatureMeta("Coffee", "cups", kind="count", family="t")}
    f = replace(
        f,
        a="tracker.coffee.total",
        details={"from_zero": True, "recent_mean": 1.9, "base_mean": 0.0, "recent_days": 7, "base_days": 28},
    )
    line = sentence(f, meta)
    assert "up from 0 on every one of the 28 days before (7 vs 28 days, strong)." in line
    assert "%" not in line and not FORBIDDEN.search(line)


def test_a_yes_no_weekday_pattern_reads_as_shares_of_days():
    meta = {"tracker.gym.any": FeatureMeta("Gym", kind="count", family="t")}
    f = Finding(
        "weekday",
        "week",
        "tracker.gym.any",
        None,
        None,
        "kruskal",
        0.12,
        0.001,
        95,
        strength="moderate",
        details={"means": {str(k): k / 10 for k in range(7)}, "high": 6, "low": 0, "yes_no": True},
    )
    assert sentence(f, meta) == (
        "Gym was logged most often on Sundays (60% of them) and least on Mondays (0%) (95 days, moderate)."
    )


def test_a_tag_on_another_tracker_names_its_tracker():
    meta = FeatureMeta("Symptoms: Headache", kind="count", family="t")
    assert happening("tracker.symptoms.tag.headache", meta) == "you tagged “Headache” on symptoms"


def test_apple_metric_names_read_in_lower_case_and_tracker_names_keep_theirs():
    assert name(FeatureMeta("Stand Time", family="activity")) == "stand time"
    assert name(FeatureMeta("VO2 Max", family="vital")) == "VO2 max"
    assert name(FeatureMeta("Fine particles PM2.5 (mean)", family="weather")) == "fine particles PM2.5 (mean)"
    assert name(FeatureMeta("Walks With Sam", family="tracker:walks")) == "walks With Sam"


def test_a_rating_that_exists_only_on_logged_days_says_so():
    meta = {
        "tracker.pain.max": FeatureMeta("Pain (highest)", family="tracker:pain"),
        "hl.step_count": FeatureMeta("Steps", family="activity"),
    }
    f = Finding(
        "association", "day", "hl.step_count", "tracker.pain.max", 0, "spearman", -0.5, 0.001, 40, strength="strong"
    )
    line = sentence(f, meta)
    assert (
        line == "Days with higher steps tend to have lower pain (highest) "
        "(40 days, only days with pain (highest) logged, strong)."
    )
