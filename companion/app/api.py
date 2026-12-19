"""JSON API, authenticated by scoped bearer tokens (Shortcuts can't do interactive login)."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Callable

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import auth, capture, dayrating, sleepdebt_load, today
from .auth import TRACKER_KEY_RE
from .config import get_settings
from .db import get_db
from .models import ApiToken, EarlierInsight, Insight, Observation, Tracker
from .timeutil import current_day
from .trackers import DAY_TAGS_KEY, TrackerInputError, tag_slug

router = APIRouter(prefix="/api")


def require_scope(needed: str) -> Callable[..., ApiToken]:
    def dependency(request: Request, db: Session = Depends(get_db)) -> ApiToken:
        header = request.headers.get("authorization", "")
        raw = header[7:].strip() if header.lower().startswith("bearer ") else None
        token = auth.token_for(db, raw)
        if token is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or missing token")
        if not auth.scope_allows(token.scope, needed):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "token scope does not allow this")
        db.commit()  # persist last_used_at
        return token

    return dependency


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    db.execute(sa.text("SELECT 1"))
    return {"status": "ok"}


@router.get("/today")
def get_today(db: Session = Depends(get_db), _token: ApiToken = Depends(require_scope("read"))) -> dict:
    settings = get_settings()
    day = current_day(dt.datetime.now(dt.UTC), settings.zone, settings.day_boundary)
    view = today.load_today(db, settings.zone, settings.day_boundary, day)
    return {
        "day": view.day.isoformat(),
        "sentences": view.sentences,
        "notes": list(view.notes),
        "problems": view.problems,
    }


@router.get("/sleep-debt")
def get_sleep_debt(
    date: dt.date | None = None,
    db: Session = Depends(get_db),
    _token: ApiToken = Depends(require_scope("read")),
) -> dict:
    """Sleep debt on a wake date (default: the latest complete night); docs/sleep-debt.md §7.4."""
    settings = get_settings()
    day = current_day(dt.datetime.now(dt.UTC), settings.zone, settings.day_boundary)
    if date is not None and date > day:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "date is in the future")
    return sleepdebt_load.as_json(sleepdebt_load.load(db, day, settings.zone, date).debt)


@router.get("/insights")
def get_insights(db: Session = Depends(get_db), _token: ApiToken = Depends(require_scope("read"))) -> dict:
    rows = db.execute(sa.select(Insight).order_by(Insight.score.desc())).scalars().all()
    return {
        "insights": [
            {
                "id": i.id,
                "kind": i.kind,
                "horizon": i.horizon,
                "sentence": i.sentence,
                "feature_a": i.feature_a,
                "feature_b": i.feature_b,
                "lag": i.lag,
                "method": i.method,
                "effect": i.effect,
                "p_adj": i.p_adj,
                "n": i.n,
                "strength": i.strength,
                "computed_at": i.computed_at.isoformat(),
                "first_seen": i.first_seen.isoformat() if i.first_seen else None,
            }
            for i in rows
        ],
        "earlier": [
            {
                "kind": e.kind,
                "horizon": e.horizon,
                "sentence": e.sentence,
                "feature_a": e.feature_a,
                "feature_b": e.feature_b,
                "lag": e.lag,
                "method": e.method,
                "effect": e.effect,
                "p_adj": e.p_adj,
                "n": e.n,
                "strength": e.strength,
                "first_seen": e.first_seen.isoformat() if e.first_seen else None,
                "last_held": e.last_held.isoformat(),
            }
            for e in db.execute(sa.select(EarlierInsight).order_by(EarlierInsight.dropped_on.desc())).scalars()
        ],
    }


# --- capture (M4) -----------------------------------------------------------


def _bearer(request: Request, db: Session) -> ApiToken:
    header = request.headers.get("authorization", "")
    raw = header[7:].strip() if header.lower().startswith("bearer ") else None
    token = auth.token_for(db, raw)
    if token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or missing token")
    return token


class LogRequest(BaseModel):
    """``value`` per the tracker's type (count default 1, check default yes); ``time`` ISO 8601 with offset."""

    value: float | int | str | bool | None = None
    time: dt.datetime | None = None
    client_id: uuid.UUID | None = None
    source: str = Field(default="api", max_length=32)


def _entry_json(o: Observation, t: Tracker) -> dict:
    return {
        "client_id": str(o.client_id),
        "tracker": t.key,
        "value": o.value_text if o.value_text is not None else o.value_num,
        "time": o.observed_at.isoformat(),
        "day": o.day.isoformat(),
        "tag": o.tag,
    }


@router.post("/log/{key}")
def log_entry(key: str, body: LogRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """Log one entry. A ``log:<key>`` token can log only that tracker (design §5.3)."""
    token = _bearer(request, db)
    if not TRACKER_KEY_RE.match(key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such tracker")
    if not auth.scope_allows(token.scope, f"log:{key}"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "token scope does not allow logging this tracker")
    if key == dayrating.LOOKBACK_KEY:
        # An entry lands on the day of its time; the look back is about the day before, so it's logged on the pages.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "log the look back on the Overview")
    if key == dayrating.EVENING_KEY:
        tracker = dayrating.ensure(db, key)
    else:
        tracker = db.execute(sa.select(Tracker).where(Tracker.key == key)).scalar_one_or_none()
    if tracker is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such tracker")
    settings = get_settings()
    try:
        # A Shortcut without a body logs one, for an amount as for a count; the spoken reply says what was logged.
        value = 1 if body.value is None and tracker.type == "quantity" else body.value
        logged = capture.log(
            db,
            tracker,
            value,
            observed_at=body.time,
            client_id=body.client_id,
            source=body.source,
            zone=settings.zone,
            boundary=settings.day_boundary,
        )
    except TrackerInputError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    db.commit()
    response.status_code = status.HTTP_201_CREATED if logged.created else status.HTTP_200_OK
    local = logged.observation.observed_at.astimezone(settings.zone)
    return {
        **_entry_json(logged.observation, tracker),
        "created": logged.created,
        # What a Shortcut speaks back, so a misheard entry is caught immediately.
        "message": f"Logged {tracker.name} at {local:%H:%M}",
    }


class TagRequest(BaseModel):
    """Pick (``on``, the default) or unpick one of the day's tags; ``day`` defaults to today (``DAY_BOUNDARY``)."""

    tag: str = Field(min_length=1, max_length=200)
    on: bool = True
    day: dt.date | None = None
    client_id: uuid.UUID | None = None
    source: str = Field(default="api", max_length=32)


@router.post("/log/day_tags/tag")
def log_day_tag(body: TagRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """Tag the day, as the Overview's tag chips do; only tags already on the list (no surprise tags)."""
    token = _bearer(request, db)
    if not auth.scope_allows(token.scope, f"log:{DAY_TAGS_KEY}"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "token scope does not allow logging day tags")
    tracker = capture.day_tags(db)
    known = {tag_slug(t): t for t in (tracker.tags or ())} if tracker is not None and not tracker.archived else {}
    slug = tag_slug(body.tag)
    if slug not in known:
        listed = ", ".join(known.values()) or "none yet"
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"no day tag {body.tag!r}; add it in the app first (tags: {listed})"
        )
    settings = get_settings()
    today_ = current_day(dt.datetime.now(dt.UTC), settings.zone, settings.day_boundary)
    day = body.day or today_
    if day > today_:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "that day is in the future")
    # Today: stamped now. An earlier day: midday, so the entry lands on that day (as on the pages).
    observed_at = None if day == today_ else dt.datetime.combine(day, dt.time(12), tzinfo=settings.zone)
    try:
        changed = capture.set_tag(
            db,
            tracker,
            slug,
            day,
            body.on,
            observed_at=observed_at,
            client_id=body.client_id,
            source=body.source,
            zone=settings.zone,
            boundary=settings.day_boundary,
        )
    except TrackerInputError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    db.commit()
    on = slug in capture.tags_for_day(db, day).get(tracker.id, set())
    response.status_code = status.HTTP_201_CREATED if changed and on else status.HTTP_200_OK
    name = known[slug]
    when = "today" if day == today_ else f"{day:%b %-d}"
    if changed:
        message = f"Tagged {when}: {name}" if on else f"Took {name} off {when}"
    else:
        message = f"{name} was already tagged {when}" if on else f"{name} wasn't tagged {when}"
    return {
        "tracker": DAY_TAGS_KEY,
        "tag": slug,
        "name": name,
        "day": day.isoformat(),
        "on": on,
        "changed": changed,
        "message": message,
    }


@router.get("/trackers")
def list_trackers(db: Session = Depends(get_db), _token: ApiToken = Depends(require_scope("read"))) -> dict:
    rows = db.execute(sa.select(Tracker).where(Tracker.archived.is_(False)).order_by(Tracker.name)).scalars()
    return {
        "trackers": [
            {
                "key": t.key,
                "name": t.name,
                "type": t.type,
                "unit": t.unit,
                "scale": [t.scale_min, t.scale_max] if t.type == "scale" else None,
                "options": list(t.options or []) if t.type == "choice" else None,
                "tags": list(t.tags or []) if t.type == "tags" else None,
                "pinned": t.pinned,
            }
            for t in rows
        ]
    }


@router.delete("/entries/{client_id}")
def delete_entry(client_id: uuid.UUID, request: Request, db: Session = Depends(get_db)) -> dict:
    token = _bearer(request, db)
    if token.scope != "all":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "deleting needs a token with scope 'all'")
    if not capture.delete(db, client_id, source="api"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such entry")
    db.commit()
    return {"deleted": str(client_id)}
