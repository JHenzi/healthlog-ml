"""The good-day page and the Overview card: sign-in required, synthetic data renders, labels escaped (D2/D3)."""

from __future__ import annotations

import datetime as dt
import re

import pytest

from app import auth, dayrating
from app.auth import now_utc
from app.config import get_settings
from app.goodday import FEATURE
from app.models import DailyFeature, FeatureDef, Insight
from app.timeutil import current_day

PASSWORD = "good days page password"


def _csrf(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


@pytest.fixture
def signed_in(client, db):
    auth.set_password(db, PASSWORD)
    db.flush()
    page = client.get("/login")
    client.post("/login", data={"password": PASSWORD, "csrf": _csrf(page.text)})
    # Look back on yesterday, so its score isn't blind (test_day_rating.py covers the blind state).
    settings = get_settings()
    yesterday = current_day(now_utc(), settings.zone, settings.day_boundary) - dt.timedelta(days=1)
    data = {"csrf": _csrf(client.get("/").text), "value": "7", "day": yesterday.isoformat()}
    client.post(f"/log/{dayrating.LOOKBACK_KEY}", data=data)
    return client


@pytest.fixture
def scored(db):
    settings = get_settings()
    today = current_day(now_utc(), settings.zone, settings.day_boundary)
    for feature, label in (("hl.step_count", "Steps"), ("sleep.total_h", "Sleep"), ("hl.hrv", "<b>HRV</b>")):
        db.add(FeatureDef(feature=feature, label=label, unit=None, source="healthlog", kind="continuous"))
        for k in range(1, 21):
            db.add(DailyFeature(day=today - dt.timedelta(days=k), feature=feature, value=float(30 - k)))
    db.add(FeatureDef(feature=FEATURE, label="Good-day score", unit=None, source="goodday", kind="continuous"))
    db.add(
        Insight(
            kind="association",
            horizon="day",
            feature_a=FEATURE,
            feature_b="hl.hrv",
            lag=0,
            method="spearman",
            effect=0.6,
            p=0.001,
            p_adj=0.01,
            n=20,
            strength="strong",
            score=1.0,
            sentence="Days with higher good-day score tend to have higher HRV (20 days, strong).",
            details={},
        )
    )
    db.flush()


def test_the_page_requires_sign_in(client):
    assert client.get("/good-days", follow_redirects=False).status_code == 303


def test_the_page_shows_parts_best_days_and_what_they_share(signed_in, scored):
    html = signed_in.get("/good-days").text
    assert "What your best days have in common" in html
    assert "higher HRV" in html and "&lt;b&gt;HRV&lt;/b&gt;: median" in html and "<b>HRV</b>" not in html
    assert "The top quarter of your 20 scored days" in html
    assert 'class="gd-grid"' in html and 'title="no data"' in html  # water and mood: no data, not 0


def test_the_overview_has_the_good_day_card(signed_in, scored):
    html = signed_in.get("/").text
    assert "Yesterday's score" in html and "/ 100 yesterday" in html
    assert "Higher than 95% of your 20 scored days" in html


def test_without_scores_the_page_says_what_it_needs(signed_in):
    html = signed_in.get("/good-days").text
    assert "Nothing stands out yet" in html and "needs at least 12" in html
    assert "No score for yesterday" in signed_in.get("/").text


def test_the_grid_shows_the_day_rating_blank_when_unrated(signed_in, scored, db):
    settings = get_settings()
    today = current_day(now_utc(), settings.zone, settings.day_boundary)
    db.add(
        FeatureDef(
            feature=dayrating.EVENING, label="Day rating (evening)", unit=None, source="rating", kind="continuous"
        )
    )
    for k in range(2, 21):  # rated every scored day but yesterday
        db.add(DailyFeature(day=today - dt.timedelta(days=k), feature=dayrating.EVENING, value=float(1 + k % 10)))
    db.flush()
    html = signed_in.get("/good-days").text
    assert ">Rating</th>" in html
    assert 'class="gd-cell gd-rating gd-unrated" title="not rated"></td>' in html  # blank, not 0 (R7)
    assert 'title="your rating: 3 of 10">3</td>' in html  # two days ago: 1 + 2 % 10
    assert "over the 19 days with both" not in html  # fewer than the minimum paired days
    assert "shows once 21 days have both (19 so far)" in html


def test_enough_rated_days_get_an_agreement_line_with_its_n(signed_in, db):
    settings = get_settings()
    today = current_day(now_utc(), settings.zone, settings.day_boundary)
    for feature in ("hl.step_count", "sleep.total_h", dayrating.EVENING):
        db.add(FeatureDef(feature=feature, label=feature, unit=None, source="test", kind="continuous"))
        for k in range(1, 26):
            value = float(1 + (25 - k) * 9 / 24) if feature == dayrating.EVENING else float(30 - k)
            db.add(DailyFeature(day=today - dt.timedelta(days=k), feature=feature, value=value))
    db.flush()
    html = signed_in.get("/good-days").text
    assert "go up and down together: rank correlation 1.00 (strong) over the 25 days with both" in html
    assert "not a tested finding" in html
