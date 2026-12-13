"""Sleep debt against the database: the series, the owner's settings, the card and the pushes (app/sleepdebt.py).

The inputs are the ``sleep.*`` and ``energy.*`` daily features the refresh builds from ``upstream.sleep_day_rows``,
``upstream.sleep_session_rows`` and ``upstream.energy_day_rows`` (R3): one source per night, the same pick as the
sleep totals (R16), and no new query against ``public``.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from . import freshness, reminders, sleepdebt
from .auth import now_utc
from .config import Settings
from .models import DailyFeature, Setting

log = logging.getLogger("companion.sleepdebt")

SETTINGS_KEY = "sleep_debt"
NOTIFIED_KEY = "sleep_debt_notified"
FEATURES = ("sleep.total_h", "sleep.wake_time", "sleep.awake_h", "energy.low", "energy.high")
RECENT_DAYS = 8  # debt history kept for the push's "crossed since the last push" check


@dataclass(frozen=True)
class Series:
    actual: dict[dt.date, float]
    wake: dict[dt.date, float]
    awake: dict[dt.date, float]
    energy: dict[dt.date, tuple[float, float]]


def load_series(db: Session, today: dt.date) -> Series:
    found: dict[str, dict[dt.date, float]] = {f: {} for f in FEATURES}
    rows = db.execute(
        sa.select(DailyFeature.feature, DailyFeature.day, DailyFeature.value).where(
            DailyFeature.feature.in_(FEATURES), DailyFeature.day <= today
        )
    )
    for r in rows:
        found[r.feature][r.day] = r.value
    low, high = found["energy.low"], found["energy.high"]
    energy = {d: (low[d], high[d]) for d in low if d in high}
    return Series(found["sleep.total_h"], found["sleep.wake_time"], found["sleep.awake_h"], energy)


def latest_night(actual: dict[dt.date, float], today: dt.date) -> dt.date:
    """The latest complete night: last night once it's arrived, else the newest one on record (else today)."""
    return max((d for d in actual if d <= today), default=today)


def load_settings(db: Session) -> sleepdebt.DebtSettings:
    row = db.get(Setting, SETTINGS_KEY)
    return sleepdebt.parse_settings(row.value if row else None)


def save_settings(db: Session, s: sleepdebt.DebtSettings) -> None:
    value = sleepdebt.settings_value(s)
    row = db.get(Setting, SETTINGS_KEY)
    if row is None:
        db.add(Setting(key=SETTINGS_KEY, value=value))
    else:
        row.value = value
        row.updated_at = now_utc()


def validate(threshold: str, need: str, push: bool, fallback: str) -> sleepdebt.DebtSettings:
    """Form input to settings; ValueError with a message the page can show."""
    try:
        threshold_h = float(threshold)
    except ValueError:
        raise ValueError("the line must be a number of hours, like 5") from None
    lo, hi = sleepdebt.THRESHOLD_RANGE
    if not lo <= threshold_h <= hi:
        raise ValueError(f"the line must be between {lo:g} and {hi:g} hours")
    need_h = None
    if need.strip():
        try:
            need_h = float(need)
        except ValueError:
            raise ValueError("your sleep need must be a number of hours, like 7.5, or empty") from None
        lo, hi = sleepdebt.NEED_RANGE
        if not lo <= need_h <= hi:
            raise ValueError(f"your sleep need must be between {lo:g} and {hi:g} hours")
    try:
        at = dt.time.fromisoformat(fallback.strip() or "21:00")
    except ValueError:
        raise ValueError("pick a time like 21:00") from None
    return sleepdebt.DebtSettings(threshold_h, need_h, push, at)


@dataclass(frozen=True)
class Card:
    debt: sleepdebt.SleepDebt
    settings: sleepdebt.DebtSettings
    today: dt.date
    energy: tuple[float, float] | None  # HealthLog's energy reserve today (low, high), when it has one


def load(db: Session, today: dt.date, zone: ZoneInfo, day: dt.date | None = None) -> Card:
    s = load_series(db, today)
    settings = load_settings(db)
    day = day or latest_night(s.actual, today)
    debt = sleepdebt.assess(s.actual, s.wake, s.awake, day, zone, settings)
    return Card(debt, settings, today, s.energy.get(today))


def as_json(debt: sleepdebt.SleepDebt) -> dict:
    def r(x: float | None, places: int = 2) -> float | None:
        return None if x is None else round(x, places)

    learned = debt.need.learned
    return {
        "date": debt.day.isoformat(),
        "state": debt.state,
        "debt_h": r(debt.debt_h),
        "trend_h": r(debt.trend_h),
        "threshold_h": debt.threshold_h,
        "need_h": r(debt.need.hours),
        "need_source": debt.need.source,
        "learned_need_h": r(learned.hours),
        "need_nights": learned.nights,
        "need_min_nights": sleepdebt.NEED_MIN_NIGHTS,
        "rebound_nights_excluded": learned.rebound_excluded,
        "nights_present": debt.nights_present,
        "tonight": (
            {"asleep_by": sleepdebt.clock(debt.tonight.asleep_by), "payback_h": r(debt.tonight.payback_h)}
            if debt.tonight
            else None
        ),
        "nights": [
            {"date": n.day.isoformat(), "actual_h": r(n.actual_h), "gap_h": r(n.gap_h), "weight": r(n.weight, 4)}
            for n in debt.nights
        ],
    }


# --- the pushes ------------------------------------------------------------------------------------------------


def run_push(db: Session, settings: Settings, now: dt.datetime, today: dt.date) -> str | None:
    """Send the evening nudge or the paid-back note when one is due (caller commits). Returns its kind."""
    if not settings.push_on:
        return None
    own = load_settings(db)
    if not own.push:
        return None
    s = load_series(db, today)
    if today not in s.actual:
        return None  # last night's sleep hasn't arrived: never nag on stale data
    if freshness.load(db, now).state == "behind":
        return None  # newer data is waiting; the refresh within 15 minutes catches up, then this runs again
    debt = sleepdebt.assess(s.actual, s.wake, s.awake, today, settings.zone, own)
    days = [today - dt.timedelta(days=i) for i in range(1, RECENT_DAYS)]
    recent = sleepdebt.debt_series(s.actual, days, own.need_h)
    row = db.get(Setting, NOTIFIED_KEY)
    local = now.astimezone(settings.zone)
    picked, state = sleepdebt.pick_push(debt, recent, row.value if row else {}, local, today, own.fallback)
    if picked is None:
        return None
    kind, title, body = picked
    sealed = reminders.send(db, settings, title, body, "/sleep-debt")
    log.info("sleep debt push %s: sealed for %d device(s)", kind, sealed)
    if row is None:
        db.add(Setting(key=NOTIFIED_KEY, value=state))
    else:
        row.value = state
        row.updated_at = now_utc()
    return kind
