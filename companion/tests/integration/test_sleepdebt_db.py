"""Sleep debt against the database (docs/sleep-debt.md §8): the Overview card in all four states, and the evening
push: once, then quiet while the debt stays flat, and never while last night's sleep is missing. Synthetic (R4)."""

from __future__ import annotations

import datetime as dt
import json
import os
import re

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app import auth, push, sleepdebt, sleepdebt_load, web_trackers
from app.config import get_settings
from app.models import DailyFeature, PushSubscription
from app.timeutil import current_day

PASSWORD = "sleep debt overview"
D = dt.date(2026, 12, 10)


def _seed(db, actual: dict[dt.date, float], wake_min: float = 420.0) -> None:
    for day, hours in actual.items():
        db.add(DailyFeature(day=day, feature="sleep.total_h", value=hours))
        db.add(DailyFeature(day=day, feature="sleep.wake_time", value=wake_min))
        db.add(DailyFeature(day=day, feature="sleep.awake_h", value=0.25))
    db.flush()


def _nights(end: dt.date, older: int, recent: list[float | None]) -> dict[dt.date, float]:
    values = [7.5 + (1 / 6 if i % 2 else -1 / 6) for i in range(older)] + recent
    first = end - dt.timedelta(days=len(values) - 1)
    return {first + dt.timedelta(days=i): v for i, v in enumerate(values) if v is not None}


# --- the Overview card ---


def _csrf(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


@pytest.fixture
def overview(client, db, monkeypatch):
    monkeypatch.setattr(web_trackers, "lookback_blind", lambda db, day: False)
    auth.set_password(db, PASSWORD)
    client.post("/login", data={"password": PASSWORD, "csrf": _csrf(client.get("/login").text)})
    settings = get_settings()
    today = current_day(dt.datetime.now(dt.UTC), settings.zone, settings.day_boundary)
    return client, today


def _card(html: str) -> str:
    start = html.index('id="sleep-debt"')
    return html[start : html.index("</section>", start)]


def test_card_learning(overview, db):
    client, today = overview
    _seed(db, _nights(today, 0, [7.5] * 12))
    assert "Learning your sleep need: 11 of 28 nights" in _card(client.get("/").text)


def test_card_not_enough_recent_nights(overview, db):
    client, today = overview
    _seed(db, _nights(today, 40, [7.5] * 9 + [None] * 4 + [7.5]))
    assert "Not enough nights recorded in the last 2 weeks (10 of 14" not in _card(client.get("/").text)
    db.query(DailyFeature).delete()
    _seed(db, _nights(today, 40, [7.5] * 8 + [None] * 5 + [7.5]))
    assert "Not enough nights recorded in the last 2 weeks (9 of 14" in _card(client.get("/").text)


def test_card_below_the_line(overview, db):
    client, today = overview
    _seed(db, _nights(today, 40, [7.5] * 13 + [6.5]))
    card = _card(client.get("/").text)
    assert "Sleep debt <strong>2 h" in card and "You're behind" not in card
    assert "Sleep need: 7 h 30 m, learned from the median of" in card


def test_card_behind_with_the_tonight_line(overview, db):
    client, today = overview
    _seed(db, _nights(today, 40, [6.5] * 14))
    card = _card(client.get("/").text)
    assert "You're behind: <strong>" in card
    assert "Asleep by <strong>" in card and "min</strong> back" in card


def test_evidence_page(overview, db):
    client, today = overview
    _seed(db, _nights(today, 40, [6.5] * 12 + [None, 7.0]))
    html = client.get("/sleep-debt").text
    assert "The 14 nights" in html and "no record" in html and "sd-short" in html


# --- the push ---


@pytest.fixture
def settings(tmp_path):
    public, private = push.generate_keys()
    return get_settings().model_copy(
        update={"vapid_public_key": public, "vapid_private_key": private, "push_dir": tmp_path}
    )


@pytest.fixture
def phone(db):
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    db.add(
        PushSubscription(
            endpoint="https://web.push.apple.com/synthetic",
            p256dh=push.b64url(public),
            auth=push.b64url(os.urandom(16)),
        )
    )
    db.flush()


def _outbox(settings) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted((settings.push_dir / "outbox").glob("*.json"))]


def _evening(settings, day: dt.date) -> dt.datetime:
    # Wake 7:00, need ~7.5 h, an hour back, 15 min awake in bed: lights out ~22:15, so the nudge is ~19:45.
    return dt.datetime.combine(day, dt.time(20, 30), tzinfo=settings.zone).astimezone(dt.UTC)


def test_the_push_goes_once_then_stays_quiet_while_flat(db, settings, phone, monkeypatch):
    monkeypatch.setattr(
        sleepdebt_load.freshness, "load", lambda db, now: sleepdebt_load.freshness.Freshness("current", now)
    )
    # Over the line since well before D-1 and flat: steady 1 h short.
    _seed(db, _nights(D + dt.timedelta(days=1), 40, [6.5] * 20))
    assert sleepdebt_load.run_push(db, settings, _evening(settings, D), D) == "evening"
    sent = _outbox(settings)
    assert len(sent) == 1
    # The next evening: still behind, debt flat, no new crossing → quiet.
    nxt = D + dt.timedelta(days=1)
    assert sleepdebt_load.run_push(db, settings, _evening(settings, nxt), nxt) is None
    assert len(_outbox(settings)) == 1


def test_no_push_when_last_nights_sleep_is_missing(db, settings, phone, monkeypatch):
    monkeypatch.setattr(
        sleepdebt_load.freshness, "load", lambda db, now: sleepdebt_load.freshness.Freshness("current", now)
    )
    _seed(db, _nights(D - dt.timedelta(days=1), 40, [6.5] * 20))  # nothing for wake date D yet
    assert sleepdebt_load.run_push(db, settings, _evening(settings, D), D) is None
    assert _outbox(settings) == []


def test_no_push_when_turned_off(db, settings, phone, monkeypatch):
    monkeypatch.setattr(
        sleepdebt_load.freshness, "load", lambda db, now: sleepdebt_load.freshness.Freshness("current", now)
    )
    _seed(db, _nights(D, 40, [6.5] * 20))
    sleepdebt_load.save_settings(db, sleepdebt.DebtSettings(push=False))
    assert sleepdebt_load.run_push(db, settings, _evening(settings, D), D) is None
