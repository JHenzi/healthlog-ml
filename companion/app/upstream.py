"""The read contract with HealthLog (R3).

Every HealthLog table and column the Companion reads is listed in
``CONTRACT``, and every query against schema ``public`` lives in this module.
Reads go to base tables only, never HealthLog's views, which its migrations
drop and rebuild. ``check_upstream`` verifies the contract against the live
database at startup, in the nightly job and via ``companion check-upstream``;
a mismatch degrades the affected feature with a clear message instead of
breaking anything.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session

from .timeutil import boundary_interval, day_bounds, sql_day_expr

UPSTREAM_SCHEMA = "public"

CONTRACT: dict[str, tuple[str, ...]] = {
    "metric_samples": ("time", "metric", "source", "qty", "vmin", "vavg", "vmax"),
    "metric_registry": ("metric", "display_name", "unit_canonical", "agg_default", "category", "tier"),
    "sleep_sessions": (
        "id",
        "sleep_start",
        "sleep_end",
        "source",
        "total_sleep_h",
        "deep_h",
        "core_h",
        "rem_h",
        "awake_h",
    ),
    "stress_intraday": ("ts", "stress", "state"),
    "body_battery_intraday": ("ts", "level"),
    "workouts": ("start_time", "duration_s", "active_energy_kcal", "source"),
    # Parsed by HealthLog since upstream PR #111.
    "state_of_mind": (
        "hae_id",
        "start_time",
        "kind",
        "valence",
        "valence_classification",
        "labels",
        "associations",
    ),
    # Arrival only, never the payloads: the newest id and time tell whether new data has come in
    # (app/jobs.py, app/freshness.py). bootstrap.sql grants these two columns and nothing else of the table.
    "raw_ingest": ("id", "received_at"),
}

# HealthLog's stress states that carry a score (upstream analysis/constants.py).
MEASURED_STRESS_STATES = ("rest", "low", "medium", "high")

# Drink apps (Water Llama) write a coffee or a beer to Apple Health twice: as caffeine or alcohol, and as a
# water sample at the same instant (positive for coffee, negative for alcohol). Those drinks aren't water, so
# such a sample becomes its own metric, ``dietary_water_from_<drink>``, and plain water keeps only water.
WATER_DRINKS = ("caffeine", "alcohol_consumption")
DRINK_WATER_PREFIX = "dietary_water_from_"

# Health Auto Export can send the same night more than once: cut off at a catch-up sync's time, or re-captured
# with a later start and a later end (04:48-12:14 and 06:53-12:54). Each copy is its own row in HealthLog, so
# summing them double-counts the night. A session that overlaps another one from the same source with more total
# sleep (ties: the earlier start, then the lower id) is a partial copy and is skipped; separate sessions (a nap
# and the night) don't overlap and still add up. Upstream's sleep_nightly view goes further and keeps one row
# per day, which drops naps.
SLEEP_SESSIONS = (
    "(SELECT s.* FROM public.sleep_sessions s WHERE s.sleep_end IS NOT NULL AND s.total_sleep_h IS NOT NULL "
    "AND NOT EXISTS (SELECT 1 FROM public.sleep_sessions o WHERE o.source = s.source AND o.id <> s.id "
    "AND o.sleep_end IS NOT NULL AND o.total_sleep_h IS NOT NULL "
    "AND o.sleep_start < s.sleep_end AND o.sleep_end > s.sleep_start "
    "AND (o.total_sleep_h > s.total_sleep_h OR (o.total_sleep_h = s.total_sleep_h "
    "AND (o.sleep_start, o.id) < (s.sleep_start, s.id))))) AS sleep"
)


@dataclass(frozen=True)
class ContractProblem:
    table: str
    column: str | None
    message: str

    def __str__(self) -> str:
        where = f"{self.table}.{self.column}" if self.column else self.table
        return f"{where}: {self.message}"


def check_upstream(db: Session) -> list[ContractProblem]:
    """Every contracted table must exist with every contracted column, and each of them must be readable.

    Privileges are checked per column: bootstrap.sql grants only the columns the contract lists for some
    tables (``raw_ingest``), and a table-level check would call those unreadable.
    """
    # pg_catalog, not information_schema: the latter hides columns this role may not read, and those must
    # show up as "no privilege", not as "missing".
    rows = db.execute(
        sa.text(
            "SELECT c.relname, a.attname FROM pg_catalog.pg_class c "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            "JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped "
            "WHERE n.nspname = :schema AND c.relname = ANY(:tables)"
        ),
        {"schema": UPSTREAM_SCHEMA, "tables": list(CONTRACT)},
    ).all()
    present: dict[str, set[str]] = {}
    for table, column in rows:
        present.setdefault(table, set()).add(column)

    problems: list[ContractProblem] = []
    for table, columns in CONTRACT.items():
        if table not in present:
            problems.append(ContractProblem(table, None, "table missing or not visible to this role"))
            continue
        for column in columns:
            if column not in present[table]:
                problems.append(ContractProblem(table, column, "column missing"))
                continue
            readable = db.execute(
                sa.text("SELECT has_column_privilege(current_user, :qualified, :column, 'SELECT')"),
                {"qualified": f"{UPSTREAM_SCHEMA}.{table}", "column": column},
            ).scalar_one()
            if not readable:
                problems.append(ContractProblem(table, column, "no SELECT privilege (re-run bootstrap.sql)"))
    return problems


# --- daily reads -----------------------------------------------------------


@dataclass(frozen=True)
class SourceDay:
    """One metric's aggregate for one Companion day from one source."""

    day: dt.date
    source: str
    value: float
    n: int


# The merged stream (source ``''``), rebuilt one minute at a time so iOS 27 per-device sources count (D1a).
# Since iOS 27, HAE names the device behind every reading ("Watch", "iPhone", or "Watch|iPhone" for a reading
# both contributed to) instead of sending one unnamed stream. The devices take turns minute by minute, so the
# day's total is spread over several sources and no single source holds it. Within each minute we keep the
# rows of one source only (R16: overlapping sources are never added up): the combined "A|B" label first, then
# the old unnamed stream, then the first by name. A minute where an old unnamed row and a device row both sit
# (one minute exported twice under different labels) therefore counts once. Every reading of the kept source
# stays, so unsummarized exports (several readings a minute) aren't thinned.
MERGED_PER_MINUTE = (
    "SELECT time, metric, '' AS source, qty, vmin, vavg, vmax FROM ("
    "SELECT s.*, first_value(s.source) OVER (PARTITION BY s.metric, date_trunc('minute', s.time) "
    "ORDER BY (s.source LIKE '%|%') DESC, (s.source = '') DESC, s.source) AS kept "
    "FROM public.metric_samples s {where}) ranked WHERE source = kept"
)
# Each named source on its own as well, for an explicit per-metric source priority.
NAMED_SOURCES = (
    "SELECT time, metric, source, qty, vmin, vavg, vmax FROM public.metric_samples s WHERE s.source <> ''{and_where}"
)


def samples_by_source(where: str = "") -> str:
    """A ``metric_samples``-shaped subquery: the per-minute merged stream (``''``) plus every named source.

    ``where`` is an optional SQL condition on alias ``s`` (bind parameters are the caller's).
    """
    return (
        f"({MERGED_PER_MINUTE.format(where=f'WHERE {where}' if where else '')} "
        f"UNION ALL {NAMED_SOURCES.format(and_where=f' AND {where}' if where else '')})"
    )


def _params(zone: ZoneInfo, boundary: dt.time, first: dt.date, last: dt.date) -> dict:
    start, _ = day_bounds(first, zone, boundary)
    _, end = day_bounds(last, zone, boundary)
    return {"tz": zone.key, "boundary": boundary_interval(boundary), "start": start, "end": end}


def metric_by_source(
    db: Session, metric: str, agg: str, zone: ZoneInfo, boundary: dt.time, first: dt.date, last: dt.date
) -> list[SourceDay]:
    """Per-day, per-source aggregate of one metric (``agg`` is ``sum`` or ``avg``).

    Sources are kept apart so the caller can apply a source policy (R16)
    instead of summing overlapping streams; source ``''`` is the merged stream
    rebuilt per minute (``samples_by_source``).
    """
    if agg not in ("sum", "avg"):
        raise ValueError(f"unsupported aggregation {agg!r}")
    day = sql_day_expr("time")
    rows = db.execute(
        sa.text(
            f"SELECT {day} AS day, source, {agg}(coalesce(vavg, qty)) AS value, count(*) AS n "
            f"FROM {samples_by_source('s.metric = :metric AND s.time >= :start AND s.time < :end')} m "
            "GROUP BY 1, 2"
        ),
        {"metric": metric, **_params(zone, boundary, first, last)},
    ).all()
    return [SourceDay(r.day, r.source or "", float(r.value), int(r.n)) for r in rows if r.value is not None]


def sleep_by_source(db: Session, zone: ZoneInfo, first: dt.date, last: dt.date) -> list[SourceDay]:
    """Hours asleep per wake date (local calendar date of ``sleep_end``) and source.

    Sleep is keyed by the morning you woke up, not by the day boundary: the
    night ending on the 17th is "last night" on the 17th.
    """
    rows = db.execute(
        sa.text(
            "SELECT (sleep_end AT TIME ZONE :tz)::date AS day, source, sum(total_sleep_h) AS value, count(*) AS n "
            f"FROM {SLEEP_SESSIONS} "
            "WHERE (sleep_end AT TIME ZONE :tz)::date BETWEEN :first AND :last "
            "GROUP BY 1, 2"
        ),
        {"tz": zone.key, "first": first, "last": last},
    ).all()
    return [SourceDay(r.day, r.source or "", float(r.value), int(r.n)) for r in rows]


def stress_daily(db: Session, zone: ZoneInfo, boundary: dt.time, first: dt.date, last: dt.date) -> list[SourceDay]:
    """Mean stress over measured minutes per Companion day (HealthLog's own days use midnight)."""
    day = sql_day_expr("ts")
    rows = db.execute(
        sa.text(
            f"SELECT {day} AS day, avg(stress) AS value, count(*) AS n "
            "FROM public.stress_intraday "
            "WHERE ts >= :start AND ts < :end AND state = ANY(:states) AND stress IS NOT NULL "
            "GROUP BY 1"
        ),
        {"states": list(MEASURED_STRESS_STATES), **_params(zone, boundary, first, last)},
    ).all()
    return [SourceDay(r.day, "", float(r.value), int(r.n)) for r in rows]


def energy_reserve_daily(
    db: Session, zone: ZoneInfo, boundary: dt.time, first: dt.date, last: dt.date
) -> dict[dt.date, tuple[int, int]]:
    """``(low, high)`` Body-Battery level per Companion day."""
    day = sql_day_expr("ts")
    rows = db.execute(
        sa.text(
            f"SELECT {day} AS day, min(level) AS low, max(level) AS high "
            "FROM public.body_battery_intraday WHERE ts >= :start AND ts < :end GROUP BY 1"
        ),
        _params(zone, boundary, first, last),
    ).all()
    return {r.day: (int(r.low), int(r.high)) for r in rows}


# --- bulk reads for the daily feature table (M2) ----------------------------


@dataclass(frozen=True)
class MetricDayRow:
    """Every aggregate of one metric for one Companion day from one source; the caller picks one."""

    day: dt.date
    metric: str
    source: str
    sum: float | None
    avg: float | None
    min: float | None
    max: float | None
    n: int


def registry(db: Session) -> list[dict]:
    rows = db.execute(
        sa.text("SELECT metric, display_name, unit_canonical, agg_default, category, tier FROM public.metric_registry")
    ).mappings()
    return [dict(r) for r in rows]


def metric_day_rows(db: Session, zone: ZoneInfo, boundary: dt.time, since: dt.date | None = None) -> list[MetricDayRow]:
    """All metrics, per Companion day and source, over the whole history (or from ``since``).

    Source ``''`` is the merged stream rebuilt per minute (``samples_by_source``).

    A water sample written for a drink (``WATER_DRINKS``) is reported as ``dietary_water_from_<drink>``.
    """
    day = sql_day_expr("m.time")
    params: dict = {
        "tz": zone.key,
        "boundary": boundary_interval(boundary),
        "drinks": list(WATER_DRINKS),
        "prefix": DRINK_WATER_PREFIX,
    }
    metric = "CASE WHEN d.drink IS NULL THEN m.metric ELSE :prefix || d.drink END"
    drinks = (
        "LEFT JOIN (SELECT time, min(metric) AS drink FROM public.metric_samples "
        "WHERE metric = ANY(:drinks) GROUP BY time) d ON m.metric = 'dietary_water' AND d.time = m.time"
    )
    where = ""
    if since is not None:
        params["start"] = day_bounds(since, zone, boundary)[0]
        where = "s.time >= :start"
    rows = db.execute(
        sa.text(
            f"SELECT {day} AS day, {metric} AS metric, source, sum(qty) AS s, avg(coalesce(vavg, qty)) AS a, "
            "min(coalesce(vmin, vavg, qty)) AS lo, max(coalesce(vmax, vavg, qty)) AS hi, count(*) AS n "
            f"FROM {samples_by_source(where)} m {drinks} GROUP BY 1, 2, 3"
        ),
        params,
    ).all()
    return [MetricDayRow(r.day, r.metric, r.source or "", r.s, r.a, r.lo, r.hi, int(r.n)) for r in rows]


@dataclass(frozen=True)
class SleepDayRow:
    day: dt.date  # wake date
    source: str
    total_h: float
    deep_h: float | None
    core_h: float | None
    rem_h: float | None
    awake_h: float | None
    sessions: int


def sleep_day_rows(db: Session, zone: ZoneInfo) -> list[SleepDayRow]:
    rows = db.execute(
        sa.text(
            "SELECT (sleep_end AT TIME ZONE :tz)::date AS day, source, sum(total_sleep_h) AS total, "
            "sum(deep_h) AS deep, sum(core_h) AS core, sum(rem_h) AS rem, sum(awake_h) AS awake, count(*) AS n "
            f"FROM {SLEEP_SESSIONS} GROUP BY 1, 2"
        ),
        {"tz": zone.key},
    ).all()
    return [SleepDayRow(r.day, r.source or "", r.total, r.deep, r.core, r.rem, r.awake, int(r.n)) for r in rows]


@dataclass(frozen=True)
class SleepSession:
    start: dt.datetime
    end: dt.datetime
    source: str
    total_h: float


def sleep_session_rows(db: Session) -> list[SleepSession]:
    """Every sleep session (catch-up copies skipped, as above), for bedtime and wake time."""
    rows = db.execute(
        sa.text(
            "SELECT sleep_start, sleep_end, coalesce(source, '') AS source, total_sleep_h "
            f"FROM {SLEEP_SESSIONS} WHERE sleep_start IS NOT NULL ORDER BY sleep_start"
        )
    ).all()
    return [SleepSession(r.sleep_start, r.sleep_end, r.source, float(r.total_sleep_h)) for r in rows]


def workout_day_rows(db: Session, zone: ZoneInfo, boundary: dt.time) -> list[SourceDay]:
    """Workout minutes per Companion day and source (``n`` = number of workouts)."""
    day = sql_day_expr("start_time")
    rows = db.execute(
        sa.text(
            f"SELECT {day} AS day, coalesce(source, '') AS source, sum(duration_s) / 60.0 AS value, count(*) AS n "
            "FROM public.workouts WHERE start_time IS NOT NULL AND duration_s IS NOT NULL GROUP BY 1, 2"
        ),
        {"tz": zone.key, "boundary": boundary_interval(boundary)},
    ).all()
    return [SourceDay(r.day, r.source, float(r.value), int(r.n)) for r in rows]


def stress_day_rows(db: Session, zone: ZoneInfo, boundary: dt.time) -> list[SourceDay]:
    day = sql_day_expr("ts")
    rows = db.execute(
        sa.text(
            f"SELECT {day} AS day, avg(stress) AS value, count(*) AS n FROM public.stress_intraday "
            "WHERE state = ANY(:states) AND stress IS NOT NULL GROUP BY 1"
        ),
        {"tz": zone.key, "boundary": boundary_interval(boundary), "states": list(MEASURED_STRESS_STATES)},
    ).all()
    return [SourceDay(r.day, "", float(r.value), int(r.n)) for r in rows]


def energy_day_rows(db: Session, zone: ZoneInfo, boundary: dt.time) -> dict[dt.date, tuple[int, int]]:
    day = sql_day_expr("ts")
    rows = db.execute(
        sa.text(
            f"SELECT {day} AS day, min(level) AS low, max(level) AS high FROM public.body_battery_intraday GROUP BY 1"
        ),
        {"tz": zone.key, "boundary": boundary_interval(boundary)},
    ).all()
    return {r.day: (int(r.low), int(r.high)) for r in rows}


@dataclass(frozen=True)
class StateOfMindRow:
    hae_id: uuid.UUID
    start_time: dt.datetime
    kind: str | None
    valence: float | None
    valence_classification: str | None
    labels: tuple[str, ...]
    associations: tuple[str, ...]


def state_of_mind_rows(db: Session) -> list[StateOfMindRow]:
    """Every State of Mind entry HealthLog has parsed, oldest first (one row per HAE id; an edit replaces it)."""
    rows = db.execute(
        sa.text(
            "SELECT hae_id, start_time, kind, valence, valence_classification, labels, associations "
            "FROM public.state_of_mind ORDER BY start_time, hae_id"
        )
    ).all()
    return [
        StateOfMindRow(
            r.hae_id,
            r.start_time,
            r.kind,
            r.valence,
            r.valence_classification,
            tuple(r.labels or ()),
            tuple(r.associations or ()),
        )
        for r in rows
    ]


def newest_payload(db: Session) -> tuple[int, dt.datetime] | None:
    """``(id, received_at)`` of the newest archived payload, or ``None`` before the first one."""
    row = db.execute(sa.text("SELECT id, received_at FROM public.raw_ingest ORDER BY id DESC LIMIT 1")).first()
    return (int(row.id), row.received_at) if row else None


def max_raw_ingest_id(db: Session) -> int:
    return int(db.execute(sa.text("SELECT coalesce(max(id), 0) FROM public.raw_ingest")).scalar_one())


def metric_sources(db: Session, metric: str) -> list[tuple[str, int]]:
    """``(source, samples)`` for one metric, most samples first (for the source-priority setting)."""
    rows = db.execute(
        sa.text(
            "SELECT source, count(*) AS n FROM public.metric_samples WHERE metric = :metric "
            "GROUP BY source ORDER BY n DESC"
        ),
        {"metric": metric},
    ).all()
    return [(r.source or "", int(r.n)) for r in rows]
