"""Sleep debt: the sleep you owe against your own learned need (roadmap B21, docs/sleep-debt.md). Pure, no DB.

Presentation, not analysis, like Momentum (B18) and Worth noticing (B20): nothing here joins the FDR family. Debt
is a fixed function of ``sleep.total_h``, linked to sleep by definition, so the engine must never "discover" that
the two go together. The threshold and the nudge belong to the UI, and the user sets them (R17 allows that).

Per wake date ``D``:

- **Need** (§4): the median of the last 90 recorded nights before ``D`` (never ``D`` or later), leaving out
  *rebound* nights (2 of the 3 nights before them short), which run long after a deficit and would inflate it.
  Fewer than 28 usable nights: no need, so no debt ("learning"). A need you set replaces it, labelled as yours.
- **Debt** (§5): the last 14 nights' shortfall against that need, weighted toward recent nights (last night 15%,
  the 13 before sharing 85%, decaying), scaled to hours, with surplus paying back at half rate and a floor at 0.
  A missing night drops out and the weights renormalise (R7); fewer than 10 of the 14 present: no value.
- **Tonight** (§6): when to be asleep to get up to an hour back, from your usual wake time; wall clock, DST-safe.

Hours are hours asleep as the sleep totals count them (naps included), one source per night (R16): the inputs
are the ``sleep.*`` features, which ``features.sleep_features`` builds with that pick.
"""

from __future__ import annotations

import datetime as dt
import statistics
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal
from zoneinfo import ZoneInfo

# --- measurement choices (docs/sleep-debt.md) -------------------------------------------------------------------

NEED_WINDOW = 90  # recorded nights the need is learned from: about a season, so it follows slow changes
NEED_MIN_NIGHTS = 28  # usable nights before a need is shown: four weeks covers every weekday four times
REBOUND_MARGIN_H = 0.5  # a night this far under the window's median counts as short when marking rebounds
REBOUND_LOOKBACK = 3  # a rebound night has at least REBOUND_MIN_SHORT short nights among the 3 recorded before it
REBOUND_MIN_SHORT = 2
DEBT_NIGHTS = 14  # nights the debt looks back over
DEBT_MIN_NIGHTS = 10  # of those, present for a value (R7: missing nights are not short nights)
SURPLUS_CREDIT = 0.5  # surplus sleep pays back at half rate: recovery is slower than loss
LAST_NIGHT_WEIGHT = 0.15  # last night's share of the debt; the 13 before share the rest (Rise publishes this split)
DECAY = 0.9  # each earlier night weighs 0.9 of the one after it, so weights fall strictly
PAYBACK_CAP_H = 1.0  # the tonight line never asks for more than an hour back in one night
USUAL_DAYS = 28  # "your usual wake time": the median over the 28 nights ending on D …
USUAL_MIN_NIGHTS = 14  # … once 14 of them are recorded, as sleeptiming's "usual"
ROUND_MIN = 5  # times and durations are shown to 5 minutes

# --- UI defaults the owner can change (docs/sleep-debt.md §7.3) --------------------------------------------------

DEFAULT_THRESHOLD_H = 5.0  # "behind" from 5 h (Rise's target range is under 5 h)
DEFAULT_FALLBACK = dt.time(21, 0)  # evening nudge time when there's no lights-out time yet
NUDGE_LEAD = dt.timedelta(hours=2.5)  # the evening nudge comes this long before tonight's lights-out
THRESHOLD_RANGE = (0.5, 40.0)
NEED_RANGE = (3.0, 14.0)

State = Literal["learning", "insufficient", "ok", "behind"]


def _weights() -> tuple[float, ...]:
    rest = [DECAY**k for k in range(DEBT_NIGHTS - 1)]
    total = sum(rest)
    return (LAST_NIGHT_WEIGHT, *((1 - LAST_NIGHT_WEIGHT) * r / total for r in rest))


WEIGHTS = _weights()  # WEIGHTS[0] is night D, WEIGHTS[13] is night D-13


# --- need ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class LearnedNeed:
    hours: float | None  # None while learning
    nights: int  # non-rebound nights the median is taken over
    rebound_excluded: int
    window: int  # recorded nights looked at (at most NEED_WINDOW)


def learned_need(actual: Mapping[dt.date, float], day: dt.date, exclude_rebound: bool = True) -> LearnedNeed:
    """The need for wake date ``day``, from nights strictly before it (no look-ahead)."""
    before = sorted(d for d in actual if d < day)
    window = before[-NEED_WINDOW:]
    if not window:
        return LearnedNeed(None, 0, 0, 0)
    short = statistics.median(actual[d] for d in window) - REBOUND_MARGIN_H
    start = len(before) - len(window)
    kept: list[float] = []
    rebound = 0
    for i, d in enumerate(window, start=start):
        previous = before[max(0, i - REBOUND_LOOKBACK) : i]
        if exclude_rebound and sum(actual[p] < short for p in previous) >= REBOUND_MIN_SHORT:
            rebound += 1
            continue
        kept.append(actual[d])
    if len(kept) < NEED_MIN_NIGHTS:
        return LearnedNeed(None, len(kept), rebound, len(window))
    return LearnedNeed(statistics.median(kept), len(kept), rebound, len(window))


@dataclass(frozen=True)
class Need:
    hours: float | None
    source: Literal["learned", "set_by_user"]
    learned: LearnedNeed


def need_for(actual: Mapping[dt.date, float], day: dt.date, override_h: float | None = None) -> Need:
    learned = learned_need(actual, day)
    if override_h is not None:
        return Need(override_h, "set_by_user", learned)
    return Need(learned.hours, "learned", learned)


# --- debt ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class NightGap:
    day: dt.date
    actual_h: float | None  # None: no record (R7)
    gap_h: float | None  # need − actual: shortfall > 0, surplus < 0
    weight: float  # the night's nominal weight (before renormalising over the nights present)


def debt_for(actual: Mapping[dt.date, float], need_h: float, day: dt.date) -> tuple[float | None, list[NightGap]]:
    """Debt on wake date ``day`` in hours, and the 14 nights behind it (newest first)."""
    nights: list[NightGap] = []
    num = den = 0.0
    for i, w in enumerate(WEIGHTS):
        d = day - dt.timedelta(days=i)  # calendar dates, not instants (R14 is about datetimes)
        if d not in actual:
            nights.append(NightGap(d, None, None, w))
            continue
        gap = need_h - actual[d]
        num += w * (gap if gap > 0 else SURPLUS_CREDIT * gap)
        den += w
        nights.append(NightGap(d, actual[d], gap, w))
    present = sum(n.actual_h is not None for n in nights)
    if present < DEBT_MIN_NIGHTS:
        return None, nights
    return max(0.0, DEBT_NIGHTS * num / den), nights


def debt_series(
    actual: Mapping[dt.date, float], days: list[dt.date], override_h: float | None = None
) -> dict[dt.date, float | None]:
    """Debt on each date, each with the need estimated for that date (history never takes today's need)."""
    out: dict[dt.date, float | None] = {}
    for d in days:
        need = need_for(actual, d, override_h).hours
        out[d] = None if need is None else debt_for(actual, need, d)[0]
    return out


# --- tonight ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tonight:
    asleep_by: dt.datetime  # aware, local zone, floored to 5 minutes
    payback_h: float  # what the line promises back, to 5 minutes, at most PAYBACK_CAP_H
    usual_wake: dt.time
    in_bed_awake_h: float  # median time awake in bed, allowed for


def _round_h(hours: float) -> float:
    return round(hours * 60 / ROUND_MIN) * ROUND_MIN / 60


def tonight(
    day: dt.date,
    debt_h: float,
    need_h: float,
    wake: Mapping[dt.date, float],
    awake: Mapping[dt.date, float],
    zone: ZoneInfo,
) -> Tonight | None:
    """When to be asleep the night after wake date ``day``; None without a usual wake time (never a guess)."""
    window = [day - dt.timedelta(days=i) for i in range(USUAL_DAYS)]
    wakes = [wake[d] for d in window if d in wake]
    payback = min(_round_h(debt_h), PAYBACK_CAP_H)
    if len(wakes) < USUAL_MIN_NIGHTS or payback <= 0:
        return None
    usual_min = round(statistics.median(wakes)) % (24 * 60)
    usual = dt.time(*divmod(usual_min, 60))
    in_bed = [awake[d] for d in window if d in awake]
    in_bed_h = statistics.median(in_bed) if in_bed else 0.0
    # Wake on the wall clock tomorrow, then back by elapsed time: right on DST nights, and no "+24 h" (R14).
    wake_at = dt.datetime.combine(day + dt.timedelta(days=1), usual, tzinfo=zone)
    back = dt.timedelta(hours=need_h + payback + in_bed_h)
    at = (wake_at.astimezone(dt.UTC) - back).astimezone(zone)
    at = at.replace(minute=at.minute - at.minute % ROUND_MIN, second=0, microsecond=0)
    return Tonight(at, payback, usual, in_bed_h)


# --- the whole reading -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DebtSettings:
    threshold_h: float = DEFAULT_THRESHOLD_H
    need_h: float | None = None  # your own need, replacing the learned one
    push: bool = True
    fallback: dt.time = DEFAULT_FALLBACK


def parse_settings(stored: Mapping | None) -> DebtSettings:
    """Stored settings (JSON) to values; anything unset or unreadable keeps its default."""
    stored = stored or {}
    out = DebtSettings()
    try:
        threshold = float(stored.get("threshold_h", out.threshold_h))
    except (TypeError, ValueError):
        threshold = out.threshold_h
    need = stored.get("need_h")
    try:
        need = float(need) if need not in (None, "") else None
    except (TypeError, ValueError):
        need = None
    try:
        fallback = dt.time.fromisoformat(stored.get("fallback_time") or "21:00")
    except (TypeError, ValueError):
        fallback = out.fallback
    return DebtSettings(threshold, need, bool(stored.get("push", True)), fallback)


def settings_value(s: DebtSettings) -> dict:
    return {
        "threshold_h": s.threshold_h,
        "need_h": s.need_h,
        "push": s.push,
        "fallback_time": s.fallback.isoformat(timespec="minutes"),
    }


@dataclass(frozen=True)
class SleepDebt:
    day: dt.date  # the wake date read
    state: State
    debt_h: float | None
    trend_h: float | None  # debt[D] − debt[D−1]
    threshold_h: float
    need: Need
    nights: tuple[NightGap, ...] = field(default=())  # newest first
    tonight: Tonight | None = None

    @property
    def nights_present(self) -> int:
        return sum(n.actual_h is not None for n in self.nights)


def assess(
    actual: Mapping[dt.date, float],
    wake: Mapping[dt.date, float],
    awake: Mapping[dt.date, float],
    day: dt.date,
    zone: ZoneInfo,
    settings: DebtSettings = DebtSettings(),  # noqa: B008 - frozen, so a shared default is safe
) -> SleepDebt:
    need = need_for(actual, day, settings.need_h)
    if need.hours is None:
        nights = tuple(NightGap(n.day, n.actual_h, None, n.weight) for n in debt_for(actual, 0.0, day)[1])
        return SleepDebt(day, "learning", None, None, settings.threshold_h, need, nights)
    debt, nights = debt_for(actual, need.hours, day)
    if debt is None:
        return SleepDebt(day, "insufficient", None, None, settings.threshold_h, need, tuple(nights))
    before = debt_series(actual, [day - dt.timedelta(days=1)], settings.need_h)
    previous = next(iter(before.values()))
    trend = None if previous is None else debt - previous
    state: State = "behind" if debt >= settings.threshold_h else "ok"
    line = tonight(day, debt, need.hours, wake, awake, zone) if debt > 0 else None
    return SleepDebt(day, state, debt, trend, settings.threshold_h, need, tuple(nights), line)


# --- words -----------------------------------------------------------------------------------------------------


def hm(hours: float) -> str:
    """'6 h 20 m', '45 m': to 5 minutes."""
    minutes = round(abs(hours) * 60 / ROUND_MIN) * ROUND_MIN
    h, m = divmod(minutes, 60)
    if not h:
        return f"{m} m"
    return f"{h} h {m:02d} m" if m else f"{h} h"


def about(hours: float) -> str:
    """'6 h' for a debt in a push, '40 min' under an hour and a half."""
    if hours >= 1.5:
        return f"{round(hours)} h"
    return f"{round(hours * 60 / ROUND_MIN) * ROUND_MIN} min"


def clock(at: dt.datetime | dt.time) -> str:
    return f"{at.hour}:{at.minute:02d}"


def tonight_line(t: Tonight) -> str:
    return f"Asleep by {clock(t.asleep_by)} gets about {round(t.payback_h * 60)} min back."


# --- the pushes (docs/sleep-debt.md §7.2) ----------------------------------------------------------------------

PUSH_PER_WEEK = 3  # all sleep-debt pushes together, in any 7 days; and at most one a day
LATE_LIMIT = dt.timedelta(hours=2)  # as reminders: a push more than this late isn't sent
MORNING = (dt.time(7, 0), dt.time(12, 0))  # the paid-back push goes out in this window
PAID_BACK_TITLE = "Back under your line"
BEHIND_TITLE = "Sleep debt"


def nudge_at(debt: SleepDebt, fallback: dt.time, today: dt.date, zone: dt.tzinfo) -> dt.datetime:
    """Tonight's nudge: NUDGE_LEAD before lights-out (elapsed time), else the fallback time today."""
    if debt.tonight is not None:
        return (debt.tonight.asleep_by.astimezone(dt.UTC) - NUDGE_LEAD).astimezone(zone)
    return dt.datetime.combine(today, fallback, tzinfo=zone)


def pick_push(
    debt: SleepDebt,
    recent: Mapping[dt.date, float | None],
    state: Mapping,
    now_local: dt.datetime,
    today: dt.date,
    fallback: dt.time = DEFAULT_FALLBACK,
) -> tuple[tuple[str, str, str] | None, dict]:
    """The push to send now, as (kind, title, body), or None; and the state to store.

    ``debt`` must be read for ``today`` (last night arrived) for anything to go out: never on stale data.
    ``recent`` holds the debt for the days before ``today``. ``state`` remembers the pushes sent.
    """
    pushes = [dt.date.fromisoformat(d) for d in state.get("pushes", [])]
    pushes = [d for d in pushes if d > today - dt.timedelta(days=7)]
    last_evening = state.get("last_evening")
    last_evening = dt.date.fromisoformat(last_evening) if last_evening else None
    new_state = {"pushes": [d.isoformat() for d in pushes], "last_evening": state.get("last_evening")}
    if debt.day != today or debt.debt_h is None or today in pushes or len(pushes) >= PUSH_PER_WEEK:
        return None, new_state
    out: tuple[str, str, str] | None = None
    zone = now_local.tzinfo or dt.UTC  # callers pass local, aware time (R14)
    if debt.state == "behind":
        at = nudge_at(debt, fallback, today, zone)
        crossed = last_evening is None or any(
            v is None or v < debt.threshold_h for d, v in recent.items() if last_evening < d < today
        )
        rose = debt.trend_h is not None and debt.trend_h > 0
        if at <= now_local < at + LATE_LIMIT and (crossed or rose):
            body = f"You're about {about(debt.debt_h)} behind on sleep."
            if debt.tonight is not None:
                body += " " + tonight_line(debt.tonight)
            out = ("evening", BEHIND_TITLE, body)
            new_state["last_evening"] = today.isoformat()
    else:
        yesterday = recent.get(today - dt.timedelta(days=1))
        in_morning = MORNING[0] <= now_local.time() < MORNING[1]
        if in_morning and yesterday is not None and yesterday >= debt.threshold_h:
            out = ("paid_back", PAID_BACK_TITLE, f"Back under your line: sleep debt {hm(debt.debt_h)}.")
    if out is not None:
        new_state["pushes"].append(today.isoformat())
    return out, new_state
