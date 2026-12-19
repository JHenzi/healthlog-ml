"""Purge: delete a tracker's, a tag's or a diary day's entries for good (risks.md E5, plan M11).

Removing a tag or archiving a tracker keeps its history, on purpose. A purge is the explicit opposite, for when
the entries themselves must go:

- every event of the purged entries is **redacted in place**: op ``redacted``, an empty payload, and its
  ``received_at`` set to the purge time. The log keeps its rows and order (append-only in shape, ``seq``
  untouched) but no values, text, times or tracker keys;
- the **derived rows** go: the observations; for a tracker, the tracker itself, its earlier versions (R12) and
  its log-only tokens; for a tag, its place on the list. Daily features and feature definitions built from them,
  insights and earlier insights that name those features (as a side or in their details), and mentions in
  settings (pins, the push memory) go too;
- one ``purge`` event records **that** it happened: what kind of thing and how many events, never its name. The
  key is the slug of the name, and the name is often the private part.

Replaying the log (``capture.rebuild``) skips redacted and purge events, and their observations are already
gone, so a rebuild after a purge gives the same state. Other trackers' zero-filling (R7) can change at the next
refresh, because a day you only logged the purged tracker on is no longer a check-in. Backups made before the
purge keep the content until they age out (14 days, ``backup.sh``).
"""

from __future__ import annotations

import datetime as dt
import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.orm import Session

from . import dayrating
from .auth import now_utc
from .jobs import REFRESH_LOCK  # a refresh running meanwhile could write purged features back
from .models import ApiToken, DailyFeature, EarlierInsight, Event, FeatureDef, Insight, Observation, Setting, Tracker
from .trackers import DAY_TAGS_KEY, DIARY_KEY, tag_slug

CHUNK = 1000
BACKUP_DAYS = 14  # backup.sh retention: until then, older backups still hold purged entries


class PurgeError(ValueError):
    """A purge that isn't allowed. The message is shown to the user."""


def can_purge(key: str) -> bool:
    """Day tags are purged tag by tag; the day rating is built in (its features mix both questions)."""
    return key != DAY_TAGS_KEY and not dayrating.is_built_in(key)


def confirmed(typed: str, name: str) -> bool:
    """The typed confirmation matches the name, ignoring case and extra spaces."""
    return bool(typed.strip()) and " ".join(typed.split()).casefold() == " ".join(name.split()).casefold()


@dataclass(frozen=True)
class Plan:
    """What a purge would remove: shown before you confirm, and used to do it."""

    what: str  # tracker | tag | diary_day
    trackers: tuple[Tracker, ...]  # purged with it (a tracker and its earlier versions); none for a tag or a day
    client_ids: frozenset[uuid.UUID]
    entries: int  # live entries (tombstoned ones are purged too, not counted here)
    feature_re: str | None  # matches the feature names to drop, anchored
    mention_re: str | None  # finds those names inside text (insight details, settings)


@dataclass(frozen=True)
class Purged:
    what: str
    entries: int
    events: int
    trackers: int
    features: int
    insights: int
    tokens: int


# --- planning ----------------------------------------------------------------------------------------------


def versions(db: Session, tracker: Tracker) -> list[Tracker]:
    """The tracker and every earlier version of it (trackers whose successor chain leads here)."""
    out = [tracker]
    seen = {tracker.id}
    frontier = [tracker.id]
    while frontier:
        rows = [
            t
            for t in db.execute(sa.select(Tracker).where(Tracker.successor_id.in_(frontier))).scalars()
            if t.id not in seen
        ]
        out += rows
        seen |= {t.id for t in rows}
        frontier = [t.id for t in rows]
    return out


def _ids(db: Session, observations: sa.ColumnElement[bool], events: sa.ColumnElement[bool] | None) -> set[uuid.UUID]:
    """Client ids from the derived rows and from the log itself, so no event of an entry is missed."""
    ids = set(db.execute(sa.select(Observation.client_id).where(observations)).scalars())
    if events is not None:
        ids |= set(db.execute(sa.select(Event.client_id).where(events)).scalars())
    return ids


def _live(db: Session, observations: sa.ColumnElement[bool]) -> int:
    query = sa.select(sa.func.count()).select_from(Observation).where(observations, Observation.deleted.is_(False))
    return db.execute(query).scalar_one()


def plan_tracker(db: Session, tracker: Tracker) -> Plan:
    if not can_purge(tracker.key):
        raise PurgeError("this tracker is built in: purge day tags one tag at a time")
    chain = versions(db, tracker)
    keys = [t.key for t in chain]
    on_tracker = Observation.tracker_id.in_([t.id for t in chain])
    ids = _ids(db, on_tracker, Event.payload["tracker"].astext.in_(keys))
    alternatives = "|".join(keys)  # keys are [a-z0-9_] only (KEY_RE), nothing to escape
    return Plan(
        "tracker",
        tuple(chain),
        frozenset(ids),
        _live(db, on_tracker),
        rf"^tracker\.({alternatives})\.",
        rf"tracker\.({alternatives})\.",
    )


def plan_tag(db: Session, tracker: Tracker, tag: str) -> Plan:
    slug = tag_slug(tag)
    if not slug:
        raise PurgeError("no such tag")
    picks = sa.and_(Observation.tracker_id == tracker.id, Observation.tag == slug)
    in_log = sa.and_(Event.payload["tracker"].astext == tracker.key, Event.payload["tag"].astext == slug)
    feature = rf"tracker\.{tracker.key}\.tag\.{slug}"
    return Plan(
        "tag", (), frozenset(_ids(db, picks, in_log)), _live(db, picks), f"^{feature}$", rf"{feature}([^a-z0-9_]|$)"
    )


def plan_diary_day(db: Session, day: dt.date) -> Plan:
    """The day's diary text and every earlier version of it (each save replaces the last, kept as a tombstone)."""
    tracker = db.execute(sa.select(Tracker).where(Tracker.key == DIARY_KEY)).scalar_one_or_none()
    if tracker is None:
        return Plan("diary_day", (), frozenset(), 0, None, None)
    on_day = sa.and_(Observation.tracker_id == tracker.id, Observation.day == day)
    return Plan("diary_day", (), frozenset(_ids(db, on_day, None)), _live(db, on_day), None, None)


def removed_tags(db: Session, tracker: Tracker | None) -> list[str]:
    """Slugs with entries that are no longer on the tag list (their history is kept until purged)."""
    if tracker is None:
        return []
    current = {tag_slug(t) for t in tracker.tags or ()}
    rows = db.execute(
        sa.select(Observation.tag).where(Observation.tracker_id == tracker.id, Observation.tag.is_not(None)).distinct()
    ).scalars()
    return sorted(s for s in rows if s not in current)


# --- doing it ----------------------------------------------------------------------------------------------


def _chunks(ids: Iterable[uuid.UUID]) -> Iterable[list[uuid.UUID]]:
    ordered = sorted(ids)
    for start in range(0, len(ordered), CHUNK):
        yield ordered[start : start + CHUNK]


def _redact(db: Session, client_ids: frozenset[uuid.UUID], now: dt.datetime) -> int:
    redacted = 0
    for chunk in _chunks(client_ids):
        result = db.execute(
            sa.update(Event)
            .where(Event.client_id.in_(chunk), Event.op != "redacted")
            .values(op="redacted", payload={}, received_at=now)
            .execution_options(synchronize_session=False)
        )
        redacted += result.rowcount
        db.execute(
            sa.delete(Observation).where(Observation.client_id.in_(chunk)).execution_options(synchronize_session=False)
        )
    return redacted


def _scrub(value: object, pattern: re.Pattern[str]) -> object:
    """A JSON value without the strings (and the dict entries keyed or valued by them) that mention a feature."""
    if isinstance(value, dict):
        return {
            k: _scrub(v, pattern)
            for k, v in value.items()
            if not pattern.search(k) and not (isinstance(v, str) and pattern.search(v))
        }
    if isinstance(value, list):
        return [_scrub(v, pattern) for v in value if not (isinstance(v, str) and pattern.search(v))]
    return value


def _drop_derived(db: Session, plan: Plan) -> tuple[int, int]:
    """Features built from the entries, the insights that name them, and their mentions in settings."""
    if plan.feature_re is None or plan.mention_re is None:
        return 0, 0
    features = db.execute(sa.delete(FeatureDef).where(FeatureDef.feature.op("~")(plan.feature_re))).rowcount
    db.execute(sa.delete(DailyFeature).where(DailyFeature.feature.op("~")(plan.feature_re)))
    insights = 0
    for model in (Insight, EarlierInsight):
        names_it = sa.or_(
            model.feature_a.op("~")(plan.feature_re),
            model.feature_b.op("~")(plan.feature_re),
            sa.cast(model.details, sa.Text).op("~")(plan.mention_re),
        )
        insights += db.execute(sa.delete(model).where(names_it)).rowcount
    pattern = re.compile(plan.mention_re)
    for row in db.execute(sa.select(Setting)).scalars():
        scrubbed = _scrub(row.value, pattern)
        if scrubbed != row.value:
            row.value = scrubbed
            row.updated_at = now_utc()
    return features, insights


def _record(db: Session, what: str, events: int, entries: int, source: str) -> None:
    """The purge itself, in the log: what kind of thing and how much, never which."""
    payload = {"what": what, "events": events, "entries": entries}
    db.add(Event(client_id=uuid.uuid4(), op="purge", payload=payload, source=source))


def execute(db: Session, plan: Plan, *, source: str) -> Purged:
    """Carry out a plan (the caller commits). Waits for a refresh that is running."""
    db.execute(sa.text("SELECT pg_advisory_xact_lock(:key)"), {"key": REFRESH_LOCK})
    db.flush()
    events = _redact(db, plan.client_ids, now_utc())
    features, insights = _drop_derived(db, plan)
    tokens = 0
    if plan.trackers:
        keys = [t.key for t in plan.trackers]
        tokens = db.execute(sa.delete(ApiToken).where(ApiToken.scope.in_([f"log:{k}" for k in keys]))).rowcount
        ids = [t.id for t in plan.trackers]
        db.execute(sa.update(Tracker).where(Tracker.id.in_(ids)).values(successor_id=None))
        db.execute(sa.delete(Tracker).where(Tracker.id.in_(ids)).execution_options(synchronize_session=False))
    _record(db, plan.what, events, plan.entries, source)
    db.flush()
    db.expire_all()
    return Purged(plan.what, plan.entries, events, len(plan.trackers), features, insights, tokens)


def purge_tracker(db: Session, tracker: Tracker, *, source: str) -> Purged:
    """Delete a tracker, its earlier versions and all their entries for good, archived or not."""
    return execute(db, plan_tracker(db, tracker), source=source)


def purge_tag(db: Session, tracker: Tracker, tag: str, *, source: str) -> Purged:
    """Delete every pick of a tag (listed or already removed) for good, and take it off the list."""
    plan = plan_tag(db, tracker, tag)
    slug = tag_slug(tag)
    listed = [t for t in tracker.tags or () if tag_slug(t) != slug]
    if not plan.client_ids and len(listed) == len(tracker.tags or ()):
        raise PurgeError(f"there's no tag {tag!r}")
    purged = execute(db, plan, source=source)
    db.refresh(tracker)
    if len(listed) != len(tracker.tags or ()):
        tracker.tags = listed
        tracker.updated_at = now_utc()
        db.flush()
    return purged


def purge_diary_day(db: Session, day: dt.date, *, source: str) -> Purged:
    """Delete a day's diary, with every earlier version of its text, for good."""
    plan = plan_diary_day(db, day)
    if not plan.client_ids:
        raise PurgeError("there's no diary entry on that day")
    return execute(db, plan, source=source)
