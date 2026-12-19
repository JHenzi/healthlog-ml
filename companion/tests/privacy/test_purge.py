"""Purge (risks.md E5): after a purge, the purged content appears nowhere in the companion schema.

Synthetic data only (R4): the planted strings and numbers are made up and unique, so a hit anywhere in any
companion table (every column, read as the row's text) means something kept them.
"""

from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text

from app import auth, capture, purge
from app.models import (
    ApiToken,
    DailyFeature,
    DayReview,
    EarlierInsight,
    Event,
    FeatureDef,
    Insight,
    Observation,
    Setting,
    Tracker,
)
from app.trackers import DIARY_KEY

NY = ZoneInfo("America/New_York")
FOUR = dt.time(4, 0)
PASSWORD = "purge pages password"


def _found(db, needle: str) -> list[str]:
    """Every companion table whose rows mention ``needle`` (case-insensitive), as the E5 ``pg_dump`` grep."""
    db.flush()
    tables = db.execute(
        text(
            "SELECT table_name FROM information_schema.tables"
            " WHERE table_schema = 'companion' AND table_type = 'BASE TABLE'"
        )
    ).scalars()
    hits = []
    for table in tables:
        query = text(f'SELECT count(*) FROM companion."{table}" r WHERE r::text ILIKE :n')
        if db.execute(query, {"n": f"%{needle}%"}).scalar_one():
            hits.append(table)
    return hits


def _ago(days: int, hour: int = 12) -> dt.datetime:
    base = dt.datetime.now(NY) - dt.timedelta(days=days)
    return base.replace(hour=hour, minute=0, second=0, microsecond=0)


def _log(db, tracker, value=None, *, days=1, cid=None):
    return capture.log(
        db, tracker, value, observed_at=_ago(days), client_id=cid, source="test", zone=NY, boundary=FOUR
    ).observation


def _state(db) -> tuple:
    db.flush()
    db.expire_all()
    obs = sorted(
        (str(o.client_id), o.tracker_id, o.observed_at.astimezone(dt.UTC).isoformat(), o.value_num, o.value_text, o.tag)
        + (o.deleted,)
        for o in db.execute(select(Observation)).scalars()
    )
    return obs, sorted(r.day for r in db.execute(select(DayReview)).scalars())


@pytest.fixture
def coffee(db):
    return capture.create_tracker(db, key="coffee", name="Coffee", type="count", unit="cups")


@pytest.fixture
def pills(db):
    """A tracker with an earlier version (R12), a note-like twin, derived rows and a token that all name it."""
    old = capture.create_tracker(db, key="zephyr_pills", name="Zephyr pills", type="quantity", unit="mg")
    _log(db, old, 4242.75, days=5)
    edited = _log(db, old, 10, days=4)
    capture.edit(db, edited.client_id, 3131.25, observed_at=None, source="test", zone=NY, boundary=FOUR)
    gone = _log(db, old, 5757.5, days=3)
    capture.delete(db, gone.client_id, source="test")
    new = capture.new_version(db, old, unit="g")
    _log(db, new, 6464.125, days=2)
    feature = "tracker.zephyr_pills_v2.total"
    db.add(FeatureDef(feature=feature, label="Zephyr pills", unit="g", source="tracker", kind="continuous"))
    db.add(DailyFeature(day=_ago(2).date(), feature=feature, value=6464.125))
    common = dict(horizon="day", method="spearman", effect=0.5, p_adj=0.01, n=30, strength="moderate")
    db.add(
        Insight(
            kind="association",
            feature_a=feature,
            feature_b="hl.step_count",
            p=0.001,
            score=1,
            sentence="Zephyr pills and steps",
            **common,
        )
    )
    db.add(
        Insight(
            kind="association",
            feature_a="coffee_feature",
            feature_b="hl.step_count",
            p=0.001,
            score=1,
            sentence="Coffee and steps",
            details={"adjusted": {"drivers": ["tracker.zephyr_pills.total"]}},
            **common,
        )
    )
    db.add(
        EarlierInsight(
            key="k1",
            kind="change",
            feature_a="tracker.zephyr_pills.total",
            sentence="Zephyr pills went up",
            last_held=_ago(9).date(),
            dropped_on=_ago(8).date(),
            **common,
        )
    )
    db.add(Setting(key="pins", value={"features": ["sleep.total_h", feature]}))
    db.add(Setting(key="signals_notified", value={"keys": {f"pin:{feature}:up": "2026-12-01"}, "pushes": []}))
    auth.create_token(db, "Zephyr pills (log only)", "log:zephyr_pills_v2")
    db.flush()
    return new


PILL_NEEDLES = ("zephyr", "4242.75", "3131.25", "5757.5", "6464.125")


def test_a_purged_tracker_is_nowhere_in_the_database(db, pills, coffee):
    kept = _log(db, coffee, 2, days=2)
    assert all(_found(db, n) for n in PILL_NEEDLES)  # planted everywhere a real tracker would be
    done = purge.purge_tracker(db, pills, source="test")
    assert done.trackers == 2 and done.entries == 3 and done.events == 6 and done.tokens == 1
    for needle in PILL_NEEDLES:
        assert _found(db, needle) == [], needle
    # The log keeps its rows (redacted in place) and one purge record that doesn't say what was purged.
    ops = [e.op for e in db.execute(select(Event).order_by(Event.seq)).scalars()]
    assert ops.count("redacted") == done.events and ops.count("purge") == 1
    record = db.execute(select(Event).where(Event.op == "purge")).scalar_one()
    assert record.payload == {"what": "tracker", "events": done.events, "entries": 3}
    assert all(e.payload == {} for e in db.execute(select(Event).where(Event.op == "redacted")).scalars())
    # Everything else stays.
    assert db.get(Observation, kept.client_id).value_num == 2
    assert db.execute(select(Insight)).scalars().all() == []  # both named it (one as an adjustment driver)
    assert db.get(Setting, "pins").value == {"features": ["sleep.total_h"]}
    assert db.get(Setting, "signals_notified").value == {"keys": {}, "pushes": []}


def test_a_rebuild_after_a_purge_gives_the_same_state(db, pills, coffee):
    _log(db, coffee, 1, days=3)
    capture.set_reviewed(db, _ago(3).date(), True, source="test")
    purge.purge_tracker(db, pills, source="test")
    before = _state(db)
    capture.rebuild(db, NY, FOUR)
    assert _state(db) == before
    assert before[0] and all(o[1] == coffee.id for o in before[0])


def test_an_archived_tracker_can_be_purged_and_the_key_reused(db, coffee):
    old = capture.create_tracker(db, key="umbra", name="Umbra", type="count")
    _log(db, old, 7777, days=2)
    capture.update_tracker(db, old, archived=True)
    purge.purge_tracker(db, old, source="test")
    assert _found(db, "umbra") == [] and _found(db, "7777") == []
    again = capture.create_tracker(db, key="umbra", name="Umbra", type="count")
    _log(db, again, 3, days=1)
    capture.rebuild(db, NY, FOUR)
    assert [
        o.value_num for o in db.execute(select(Observation).where(Observation.tracker_id == again.id)).scalars()
    ] == [3]


def test_built_in_trackers_are_not_purged_whole(db):
    tags = capture.add_day_tags(db, ["travel"])
    with pytest.raises(purge.PurgeError):
        purge.purge_tracker(db, tags, source="test")
    assert not purge.can_purge("day_rating")


def _pick(db, tracker, tag, days):
    capture.set_tag(
        db, tracker, tag, _ago(days).date(), True, observed_at=_ago(days), source="test", zone=NY, boundary=FOUR
    )


def test_purging_a_tag_leaves_other_tags_alone(db, coffee):
    tracker = capture.add_day_tags(db, ["Velvetfog", "travel"])
    for days in (1, 2, 3):
        _pick(db, tracker, "Velvetfog", days)
        _pick(db, tracker, "travel", days)
    capture.set_tag(
        db, tracker, "Velvetfog", _ago(2).date(), False, observed_at=None, source="t", zone=NY, boundary=FOUR
    )
    db.add(FeatureDef(feature="tracker.day_tags.tag.velvetfog", label="Day: Velvetfog", source="tracker", kind="count"))
    db.add(FeatureDef(feature="tracker.day_tags.tag.travel", label="Day: travel", source="tracker", kind="count"))
    db.flush()
    done = purge.purge_tag(db, tracker, "Velvetfog", source="test")
    assert done.entries == 2 and done.trackers == 0
    assert _found(db, "velvetfog") == []
    db.refresh(tracker)
    assert tracker.tags == ["travel"]
    travel = db.execute(select(Observation).where(Observation.tag == "travel")).scalars().all()
    assert len(travel) == 3 and not any(o.deleted for o in travel)
    assert db.get(FeatureDef, "tracker.day_tags.tag.travel") is not None
    before = _state(db)
    capture.rebuild(db, NY, FOUR)
    assert _state(db) == before


def test_a_removed_tag_keeps_history_until_purged(db):
    tracker = capture.add_day_tags(db, ["Mossbank", "travel"])
    _pick(db, tracker, "Mossbank", 2)
    capture.remove_day_tag(db, "Mossbank")
    assert _found(db, "mossbank")  # removing keeps the entries
    assert purge.removed_tags(db, tracker) == ["mossbank"]
    purge.purge_tag(db, tracker, "mossbank", source="test")
    assert _found(db, "mossbank") == [] and purge.removed_tags(db, tracker) == []
    with pytest.raises(purge.PurgeError):
        purge.purge_tag(db, tracker, "never_there", source="test")


def _diary(db, day: dt.date, words: str) -> None:
    tracker = capture.diary(db)
    when = dt.datetime.combine(day, dt.time(20), tzinfo=NY)
    capture.set_day_value(db, tracker, words, day, observed_at=when, client_id=None, source="t", zone=NY, boundary=FOUR)


def test_a_diary_day_and_its_earlier_versions_are_purged(db):
    day, other = _ago(2).date(), _ago(3).date()
    _diary(db, day, "first draft alpha-kumquat")
    _diary(db, day, "second draft beta-kumquat")
    _diary(db, other, "another day gamma-kumquat")
    assert _found(db, "alpha-kumquat")  # the edit kept the first draft in the log
    purge.purge_diary_day(db, day, source="test")
    assert _found(db, "alpha-kumquat") == [] and _found(db, "beta-kumquat") == []
    assert _found(db, "gamma-kumquat") and capture.diary_text(db, other) == "another day gamma-kumquat"
    assert capture.diary_text(db, day) == ""
    with pytest.raises(purge.PurgeError):
        purge.purge_diary_day(db, day, source="test")


def test_confirmation_matches_the_name_loosely():
    assert purge.confirmed("  zephyr   PILLS ", "Zephyr pills")
    assert not purge.confirmed("", "") and not purge.confirmed("Zephyr", "Zephyr pills")


# --- the pages: CSRF and confirmation --------------------------------------------------------------------


def _csrf(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


@pytest.fixture
def signed_in(client, db):
    auth.set_password(db, PASSWORD)
    db.flush()
    page = client.get("/login")
    client.post("/login", data={"password": PASSWORD, "csrf": _csrf(page.text)})
    return client


def test_purge_writes_need_csrf(signed_in, db, pills):
    for path in ("/trackers/zephyr_pills_v2/purge", "/day-tags/purge", "/diary/purge"):
        reply = signed_in.post(
            path, data={"csrf": "forged", "confirm": "Zephyr pills", "tag": "x", "day": "2026-12-01"}
        )
        assert reply.status_code == 403, path
    assert db.get(Tracker, pills.id) is not None


def test_tracker_purge_from_its_page_needs_the_typed_name(signed_in, db, pills):
    page = signed_in.get("/trackers/zephyr_pills_v2").text
    assert "Delete for good" in page and "14 days" in page and "1 earlier version" in page
    csrf = _csrf(page)
    wrong = signed_in.post("/trackers/zephyr_pills_v2/purge", data={"csrf": csrf, "confirm": "zephyr"})
    assert wrong.status_code == 422 and "Nothing was deleted" in wrong.text
    assert db.get(Tracker, pills.id) is not None
    done = signed_in.post(
        "/trackers/zephyr_pills_v2/purge", data={"csrf": csrf, "confirm": "Zephyr Pills"}, follow_redirects=False
    )
    assert done.status_code == 303 and done.headers["location"] == "/trackers?purged=tracker"
    assert _found(db, "zephyr") == []
    assert "Deleted for good" in signed_in.get("/trackers?purged=tracker").text
    assert db.execute(select(ApiToken)).scalars().all() == []


def test_an_archived_tracker_page_offers_the_purge(signed_in, db, pills):
    old = db.execute(select(Tracker).where(Tracker.key == "zephyr_pills")).scalar_one()
    page = signed_in.get("/trackers/zephyr_pills").text
    assert old.archived and "Delete for good" in page
    signed_in.post("/trackers/zephyr_pills/purge", data={"csrf": _csrf(page), "confirm": "Zephyr pills"})
    assert db.execute(select(Tracker).where(Tracker.key == "zephyr_pills")).scalar_one_or_none() is None
    assert db.get(Tracker, pills.id) is not None  # a later version isn't an earlier one: it stays


def test_day_tags_page_purge_needs_the_box_ticked(signed_in, db):
    tracker = capture.add_day_tags(db, ["Velvetfog", "travel"])
    _pick(db, tracker, "Velvetfog", 1)
    page = signed_in.get("/trackers").text
    assert "delete for good" in page
    csrf = _csrf(page)
    signed_in.post("/day-tags/purge", data={"csrf": csrf, "tag": "Velvetfog"})
    assert _found(db, "velvetfog")
    signed_in.post("/day-tags/purge", data={"csrf": csrf, "tag": "Velvetfog", "confirm": "yes"})
    assert _found(db, "velvetfog") == []
    db.refresh(tracker)
    assert tracker.tags == ["travel"]


def test_diary_purge_from_the_review_page(signed_in, db):
    day = _ago(2).date()
    _diary(db, day, "secret delta-kumquat")
    page = signed_in.get(f"/review?day={day.isoformat()}").text
    assert "Delete this day's diary for good" in page
    csrf = _csrf(page)
    signed_in.post("/diary/purge", data={"csrf": csrf, "day": day.isoformat()})
    assert _found(db, "delta-kumquat")
    signed_in.post("/diary/purge", data={"csrf": csrf, "day": day.isoformat(), "confirm": "yes"})
    assert _found(db, "delta-kumquat") == []
    assert db.execute(select(Tracker).where(Tracker.key == DIARY_KEY)).scalar_one_or_none() is not None
