"""Apple Health State of Mind: copy HealthLog's parsed entries and turn them into daily features.

HealthLog parses State of Mind into its own table (upstream PR #111), one row per HAE id; an
edit on the phone replaces the row. Each refresh copies the whole table into ``mood_entries`` (a few
entries a day, so re-reading everything is cheap and needs no cursor). Entries are never deleted here:
HealthLog doesn't delete them either.

Daily features follow "missing is not zero" (R7): label and association
counts are 0 only on days that have at least one entry; days without entries
have no mood features at all.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from . import upstream
from .models import StateOfMindEntry
from .timeutil import local_day

log = logging.getLogger("companion.mood")


def _valence(value: float | None) -> float | None:
    """Apple's valence runs from -1 to 1; anything else is dropped, not clamped."""
    return value if value is not None and -1.0 <= value <= 1.0 else None


@dataclass
class SyncResult:
    entries: int = 0


def sync_from_upstream(db: Session) -> SyncResult:
    """Upsert every State of Mind entry HealthLog holds into ``mood_entries``. Idempotent."""
    rows = upstream.state_of_mind_rows(db)
    for r in rows:
        row = {
            "hae_id": r.hae_id,
            "start_time": r.start_time,
            "kind": r.kind,
            "valence": _valence(r.valence),
            "valence_classification": r.valence_classification,
            "labels": list(r.labels),
            "associations": list(r.associations),
        }
        stmt = pg_insert(StateOfMindEntry).values(row)
        stmt = stmt.on_conflict_do_update(
            index_elements=["hae_id"], set_={k: stmt.excluded[k] for k in row if k != "hae_id"}
        )
        db.execute(stmt)
    return SyncResult(entries=len(rows))


# --- daily features (pure) -------------------------------------------------


@dataclass(frozen=True)
class MoodEntry:
    start_time: dt.datetime
    kind: str | None
    valence: float | None
    labels: tuple[str, ...]
    associations: tuple[str, ...]


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def daily_features(
    entries: Iterable[MoodEntry], zone: ZoneInfo, boundary: dt.time
) -> tuple[dict[str, dict[dt.date, float]], dict[str, str]]:
    """``(feature → {day → value}, feature → label)`` for mood.

    Features: entry count, mean valence (all / daily mood / momentary), lowest
    valence, and per-day counts of each label and association.
    """
    by_day: dict[dt.date, list[MoodEntry]] = {}
    for e in entries:
        by_day.setdefault(local_day(e.start_time, zone, boundary), []).append(e)
    labels = sorted({lab for es in by_day.values() for e in es for lab in e.labels})
    assocs = sorted({a for es in by_day.values() for e in es for a in e.associations})

    out: dict[str, dict[dt.date, float]] = {}
    names: dict[str, str] = {
        "mood.entries": "Mood entries",
        "mood.valence_mean": "Mood valence (mean)",
        "mood.valence_min": "Mood valence (lowest)",
        "mood.daily_valence": "Daily mood valence",
        "mood.momentary_valence": "Momentary emotion valence",
    }
    names |= {f"mood.label.{x}": f"Feeling: {x.replace('_', ' ')}" for x in labels}
    names |= {f"mood.assoc.{x}": f"Mood about: {x.replace('_', ' ')}" for x in assocs}

    def put(feature: str, day: dt.date, value: float | None) -> None:
        if value is not None:
            out.setdefault(feature, {})[day] = value

    for day, es in by_day.items():
        valences = [e.valence for e in es if e.valence is not None]
        put("mood.entries", day, float(len(es)))
        put("mood.valence_mean", day, _mean(valences))
        put("mood.valence_min", day, min(valences) if valences else None)
        put(
            "mood.daily_valence",
            day,
            _mean([e.valence for e in es if e.kind == "daily_mood" and e.valence is not None]),
        )
        put(
            "mood.momentary_valence",
            day,
            _mean([e.valence for e in es if e.kind == "momentary_emotion" and e.valence is not None]),
        )
        for x in labels:  # observed day: absent label counts as 0 (R7)
            put(f"mood.label.{x}", day, float(sum(x in e.labels for e in es)))
        for x in assocs:
            put(f"mood.assoc.{x}", day, float(sum(x in e.associations for e in es)))
    return out, names
