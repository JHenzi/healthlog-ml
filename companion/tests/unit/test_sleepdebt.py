"""Sleep debt, pure (app/sleepdebt.py, docs/sleep-debt.md §8). Synthetic nights only (R4)."""

from __future__ import annotations

import dataclasses
import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from app import features, sleepdebt
from app.upstream import SleepDayRow

NY = ZoneInfo("America/New_York")
D = dt.date(2026, 12, 10)


def nights(values: list[float | None], end: dt.date = D) -> dict[dt.date, float]:
    """values[0] is the oldest night, values[-1] the night to ``end``; None is a night with no record."""
    first = end - dt.timedelta(days=len(values) - 1)
    return {first + dt.timedelta(days=i): v for i, v in enumerate(values) if v is not None}


def history(need: float = 7.5, n: int = 40, recent: list[float | None] | None = None) -> dict[dt.date, float]:
    """``n`` nights alternating need ± 10 min before the last 14, then ``recent`` (default: all at need)."""
    recent = recent if recent is not None else [need] * 14
    older = [need + (1 / 6 if i % 2 else -1 / 6) for i in range(n)]
    return nights(older + recent)


# --- weights ---


def test_weights_sum_to_one_start_at_15_percent_and_fall_strictly():
    w = sleepdebt.WEIGHTS
    assert len(w) == 14 and sum(w) == pytest.approx(1.0)
    assert w[0] == pytest.approx(0.15)
    assert all(a > b for a, b in zip(w, w[1:], strict=False))


# --- debt ---


def test_all_at_need_is_no_debt():
    debt, _ = sleepdebt.debt_for(nights([7.5] * 14), 7.5, D)
    assert debt == pytest.approx(0.0)


def test_a_steady_hour_short_reads_14_hours():
    debt, _ = sleepdebt.debt_for(nights([6.5] * 14), 7.5, D)
    assert debt == pytest.approx(14.0)


def test_only_last_night_an_hour_short_reads_about_2_1_hours():
    debt, _ = sleepdebt.debt_for(nights([7.5] * 13 + [6.5]), 7.5, D)
    assert debt == pytest.approx(2.1, abs=0.01)


def test_surplus_pays_back_at_half_rate_and_never_below_zero():
    short = sleepdebt.debt_for(nights([7.5] * 13 + [6.5]), 7.5, D)[0]
    # last night short, the night before 1 h over: the surplus offsets half its own weight
    mixed = sleepdebt.debt_for(nights([7.5] * 12 + [8.5, 6.5]), 7.5, D)[0]
    expected = 14 * (0.15 * 1 - 0.5 * sleepdebt.WEIGHTS[1] * 1)
    assert mixed == pytest.approx(expected) and mixed < short
    assert sleepdebt.debt_for(nights([9.5] * 14), 7.5, D)[0] == 0.0


def test_missing_nights_renormalise_and_never_count_as_zero():
    # 4 missing nights among steady 1 h short ones: still a steady 14 h, not more (R7)
    values = [6.5, None, 6.5, None, 6.5, 6.5, None, 6.5, 6.5, 6.5, None, 6.5, 6.5, 6.5]
    debt, gaps = sleepdebt.debt_for(nights(values), 7.5, D)
    assert debt == pytest.approx(14.0)
    assert [g.actual_h for g in gaps].count(None) == 4


def test_nine_of_fourteen_is_no_value():
    values = [7.0] * 9 + [None] * 5
    debt, _ = sleepdebt.debt_for(nights(values), 7.5, D)
    assert debt is None
    ten = [7.0] * 10 + [None] * 4
    assert sleepdebt.debt_for(nights(ten), 7.5, D)[0] is not None


# --- need ---


def test_need_is_the_median_of_nights_before_the_date():
    actual = history(7.5, 40)
    need = sleepdebt.learned_need(actual, D)
    assert need.hours == pytest.approx(7.5, abs=1 / 6)


def test_need_and_debt_never_look_ahead():
    actual = history(7.5, 40)
    before_need = sleepdebt.learned_need(actual, D)
    before_debt = sleepdebt.assess(actual, {}, {}, D, NY).debt_h
    changed = dict(actual)
    changed[D + dt.timedelta(days=1)] = 3.0
    changed[D + dt.timedelta(days=2)] = 12.0
    assert sleepdebt.learned_need(changed, D) == before_need
    assert sleepdebt.assess(changed, {}, {}, D, NY).debt_h == before_debt
    # Night D itself isn't part of its own need either.
    changed[D] = 2.0
    assert sleepdebt.learned_need(changed, D) == before_need


def test_rebound_nights_are_left_out():
    # Two short nights, then a long one: the long one is a rebound and doesn't count.
    block = [7.5, 7.5, 5.5, 5.5, 10.0]
    actual = nights(block * 10)
    need = sleepdebt.learned_need(actual, D + dt.timedelta(days=1))
    assert need.rebound_excluded >= 9
    no_rule = sleepdebt.learned_need(actual, D + dt.timedelta(days=1), exclude_rebound=False)
    assert no_rule.rebound_excluded == 0


def test_fewer_than_28_usable_nights_is_learning():
    actual = nights([7.5] * 27)
    result = sleepdebt.assess(actual, {}, {}, D + dt.timedelta(days=1), NY)
    assert result.state == "learning" and result.debt_h is None
    assert result.need.learned.nights == 27
    enough = nights([7.5] * 28)
    assert sleepdebt.assess(enough, {}, {}, D + dt.timedelta(days=1), NY).state != "learning"


def test_an_override_replaces_the_learned_need_and_says_so():
    actual = history(7.5, 40, [7.5] * 14)
    s = sleepdebt.DebtSettings(need_h=8.5)
    result = sleepdebt.assess(actual, {}, {}, D, NY, s)
    assert result.need.source == "set_by_user" and result.need.hours == 8.5
    assert result.need.learned.hours == pytest.approx(7.5, abs=1 / 6)
    assert result.debt_h == pytest.approx(14.0)
    # Overrides work while still learning too.
    young = sleepdebt.assess(nights([7.5] * 5), {}, {}, D, NY, s)
    assert young.state != "learning" and young.need.source == "set_by_user"


def test_states_and_trend():
    ok = sleepdebt.assess(history(7.5, 40, [7.5] * 13 + [6.5]), {}, {}, D, NY)
    assert ok.state == "ok" and ok.debt_h == pytest.approx(2.1, abs=0.2)
    assert ok.trend_h is not None and ok.trend_h > 0
    behind = sleepdebt.assess(history(7.5, 40, [6.5] * 14), {}, {}, D, NY)
    assert behind.state == "behind"
    gaps = sleepdebt.assess(history(7.5, 40, [6.5] * 9 + [None] * 5), {}, {}, D, NY)
    assert gaps.state == "insufficient" and gaps.nights_present == 9


# --- tonight ---


def _wakes(minutes: float, end: dt.date = D, n: int = 28) -> dict[dt.date, float]:
    return {end - dt.timedelta(days=i): minutes for i in range(n)}


def test_tonight_line_from_your_usual_wake_time():
    # wake 7:00, need 7.5 h, 45 min back, 15 min awake in bed: asleep by 22:30 the evening before.
    t = sleepdebt.tonight(D, 0.75, 7.5, _wakes(420), _wakes(0.25), NY)
    assert t is not None
    assert t.asleep_by.date() == D and sleepdebt.clock(t.asleep_by) == "22:30"
    assert t.payback_h == pytest.approx(0.75)
    assert sleepdebt.tonight_line(t) == "Asleep by 22:30 gets about 45 min back."


def test_payback_is_capped_at_an_hour():
    t = sleepdebt.tonight(D, 9.0, 7.5, _wakes(420), {}, NY)
    assert t.payback_h == 1.0 and sleepdebt.clock(t.asleep_by) == "22:30"


def test_lights_out_after_midnight():
    # A late sleeper: wake 10:30, need 8 h, 30 min back → asleep by 2:00, on the wake date itself.
    t = sleepdebt.tonight(D, 0.5, 8.0, _wakes(630), {}, NY)
    assert sleepdebt.clock(t.asleep_by) == "2:00" and t.asleep_by.date() == D + dt.timedelta(days=1)


def test_spring_forward_night():
    # 2026-03-08: clocks jump 2:00 → 3:00. Wake 7:00, 8 h 30 m asleep: lights out at 21:30 wall clock, not 22:30.
    day = dt.date(2026, 3, 7)
    t = sleepdebt.tonight(day, 0.5, 8.0, _wakes(420, day), {}, NY)
    assert sleepdebt.clock(t.asleep_by) == "21:30"
    assert t.asleep_by.date() == day


def test_fall_back_night():
    # 2026-11-01: clocks fall 2:00 → 1:00. Wake 7:00, 8 h 30 m asleep: lights out at 23:30 wall clock, not 22:30.
    day = dt.date(2026, 10, 31)
    t = sleepdebt.tonight(day, 0.5, 8.0, _wakes(420, day), {}, NY)
    assert sleepdebt.clock(t.asleep_by) == "23:30"


def test_no_usual_wake_time_means_no_line():
    assert sleepdebt.tonight(D, 2.0, 7.5, _wakes(420, n=13), {}, NY) is None


# --- one source per night (R16) ---


def test_the_input_is_the_sleep_totals_one_source_pick():
    rows = [
        SleepDayRow(D, "Watch", 7.0, None, None, None, 0.3, 1),
        SleepDayRow(D, "Ring", 7.6, None, None, None, 0.1, 1),
        SleepDayRow(D - dt.timedelta(days=1), "Watch", 6.8, None, None, None, 0.2, 1),
    ]
    fs = features.sleep_features(rows)
    assert fs.values["sleep.total_h"][D] == 7.6  # the source with the most sleep, never summed
    assert fs.values["sleep.awake_h"][D] == 0.1  # and awake time from the same source


# --- settings and words ---


def test_settings_parse_with_defaults():
    s = sleepdebt.parse_settings(None)
    assert s.threshold_h == 5.0 and s.need_h is None and s.push and s.fallback == dt.time(21, 0)
    stored = sleepdebt.settings_value(sleepdebt.DebtSettings(4.0, 8.0, False, dt.time(20, 30)))
    assert sleepdebt.parse_settings(stored) == sleepdebt.DebtSettings(4.0, 8.0, False, dt.time(20, 30))
    assert sleepdebt.parse_settings({"threshold_h": "x", "need_h": "", "fallback_time": "nope"}) == s


def test_words():
    assert sleepdebt.hm(6 + 20 / 60) == "6 h 20 m"
    assert sleepdebt.hm(0.75) == "45 m"
    assert sleepdebt.hm(2.0) == "2 h"
    assert sleepdebt.about(6.3) == "6 h" and sleepdebt.about(0.66) == "40 min"


# --- the pushes ---


def _behind(trend: float = 0.5, tonight: bool = True) -> sleepdebt.SleepDebt:
    need = sleepdebt.Need(7.5, "learned", sleepdebt.LearnedNeed(7.5, 40, 0, 40))
    line = None
    if tonight:
        at = dt.datetime(2026, 12, 10, 22, 40, tzinfo=NY)
        line = sleepdebt.Tonight(at, 0.75, dt.time(7, 0), 0.2)
    return sleepdebt.SleepDebt(D, "behind", 6.3, trend, 5.0, need, (), line)


def _at(hour: int, minute: int = 0, day: dt.date = D) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(hour, minute), tzinfo=NY)


def test_evening_push_two_and_a_half_hours_before_lights_out():
    debt = _behind()
    assert sleepdebt.pick_push(debt, {}, {}, _at(20, 9), D)[0] is None  # too early
    picked, state = sleepdebt.pick_push(debt, {}, {}, _at(20, 10), D)
    assert picked == (
        "evening",
        "Sleep debt",
        "You're about 6 h behind on sleep. Asleep by 22:40 gets about 45 min back.",
    )
    assert state["pushes"] == [D.isoformat()] and state["last_evening"] == D.isoformat()
    assert sleepdebt.pick_push(debt, {}, state, _at(20, 30), D)[0] is None  # once a day


def test_fallback_time_without_a_lights_out():
    debt = _behind(tonight=False)
    picked, _ = sleepdebt.pick_push(debt, {}, {}, _at(21, 5), D, dt.time(21, 0))
    assert picked[2] == "You're about 6 h behind on sleep."


def test_no_push_when_flat_and_already_pushed_while_over():
    yesterday = D - dt.timedelta(days=1)
    state = {"pushes": [yesterday.isoformat()], "last_evening": yesterday.isoformat()}
    flat = _behind(trend=0.0)
    assert sleepdebt.pick_push(flat, {yesterday: 6.3}, state, _at(20, 15), D)[0] is None
    # It rose since yesterday: push again.
    assert sleepdebt.pick_push(_behind(trend=0.4), {yesterday: 5.9}, state, _at(20, 15), D)[0] is not None


def test_crossing_again_pushes_even_when_flat():
    two_ago = D - dt.timedelta(days=3)
    state = {"pushes": [two_ago.isoformat()], "last_evening": two_ago.isoformat()}
    recent = {D - dt.timedelta(days=2): 4.0, D - dt.timedelta(days=1): 6.3}
    assert sleepdebt.pick_push(_behind(trend=0.0), recent, state, _at(20, 15), D)[0] is not None


def test_at_most_three_a_week():
    days = [(D - dt.timedelta(days=i)).isoformat() for i in (1, 3, 5)]
    assert sleepdebt.pick_push(_behind(), {}, {"pushes": days}, _at(20, 15), D)[0] is None
    old = [(D - dt.timedelta(days=i)).isoformat() for i in (1, 3, 7)]
    assert sleepdebt.pick_push(_behind(), {}, {"pushes": old}, _at(20, 15), D)[0] is not None


def test_never_on_stale_data():
    stale = dataclasses.replace(_behind(), day=D - dt.timedelta(days=1))  # last night hasn't arrived
    assert sleepdebt.pick_push(stale, {}, {}, _at(20, 15), D)[0] is None


def test_paid_back_morning_push():
    need = sleepdebt.Need(7.5, "learned", sleepdebt.LearnedNeed(7.5, 40, 0, 40))
    under = sleepdebt.SleepDebt(D, "ok", 4.5, -0.8, 5.0, need)
    yesterday = {D - dt.timedelta(days=1): 5.3}
    picked, _ = sleepdebt.pick_push(under, yesterday, {}, _at(8, 0), D)
    assert picked == ("paid_back", "Back under your line", "Back under your line: sleep debt 4 h 30 m.")
    assert sleepdebt.pick_push(under, yesterday, {}, _at(13, 0), D)[0] is None  # mornings only
    assert sleepdebt.pick_push(under, {D - dt.timedelta(days=1): 4.9}, {}, _at(8, 0), D)[0] is None
