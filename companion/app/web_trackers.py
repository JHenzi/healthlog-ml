"""Tracker pages: create and edit trackers, quick-add, entries, the Set up panel and the evening review."""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from . import auth, capture, dayrating, purge, shortcut_prompt
from .config import get_settings
from .db import get_db
from .models import ApiToken, Observation, Tracker, WebSession
from .proxies import public_base_url
from .trackers import (
    COMMON_TYPES,
    DAY_TAGS_KEY,
    DEFAULT_SCALE,
    DIARY_KEY,
    TYPE_HINTS,
    TYPE_LABELS,
    TrackerInputError,
    parse_tags,
    slugify,
    tag_slug,
)
from .web import _signed_in, _today, current_session, templates

router = APIRouter()

# Ideas for a new tracker, by the kind of life they fit. Choosing one fills in the form; nothing is created
# until you tap Create. Caffeine, alcohol, water and mood are left out: Apple Health already records them.
IDEAS = (
    (
        "At work",
        (
            {"name": "Work day", "type": "scale"},
            {"name": "Focus", "type": "scale"},
            {"name": "Meetings", "type": "count", "unit": "meetings"},
            {"name": "Deep work", "type": "duration"},
        ),
    ),
    (
        "Training",
        (
            {"name": "Soreness", "type": "scale"},
            {"name": "Motivation", "type": "scale"},
            {"name": "Stretched", "type": "check"},
        ),
    ),
    (
        "Pain",
        (
            {"name": "Headache", "type": "moment"},
            {"name": "Pain", "type": "scale"},
            {"name": "Back pain", "type": "scale"},
        ),
    ),
    (
        "Hobbies",
        (
            {"name": "Crochet", "type": "duration"},
            {"name": "Reading", "type": "count", "unit": "pages"},
            {"name": "Articles proofread", "type": "count", "unit": "articles"},
        ),
    ),
    (
        "Anyone",
        (
            {"name": "Energy", "type": "scale"},
            {"name": "Productivity", "type": "scale"},
            {"name": "Screens after 10pm", "type": "check"},
        ),
    ),
)
IDEAS_BY_SLUG = {slugify(i["name"]): i for _, ideas in IDEAS for i in ideas}
# Fixed texts after a purge, picked by a word in the URL (the URL never carries text that is shown).
PURGED_NOTICES = {
    "tracker": "Deleted for good, with all its entries.",
    "tag": "Tag deleted for good, with every day it was on.",
}


def _csrf_ok(session: WebSession, csrf: str) -> bool:
    return auth.constant_time_equals(csrf, session.csrf_token)


def _forbidden() -> Response:
    return Response("CSRF check failed", status_code=status.HTTP_403_FORBIDDEN)


def _float(raw: str) -> float | None:
    raw = raw.strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError as exc:
        raise TrackerInputError(f"{raw!r} is not a number") from exc


def _options(raw: str) -> list[str]:
    return [o.strip().lower().replace(" ", "_") for o in raw.split(",") if o.strip()]


def _display(o: Observation, t: Tracker) -> str:
    if o.tag is not None:
        names = {tag_slug(x): x for x in t.tags or ()}
        name = names.get(o.tag, o.tag.replace("_", " "))
        return f"not #{name}" if o.value_num == 0 else f"#{name}"
    if t.type == "note":
        return o.value_text or ""
    if t.type == "choice":
        return (o.value_text or "").replace("_", " ")
    if t.type == "check":
        return "yes" if (o.value_num or 0) > 0 else "no"
    if t.type == "time":
        return ""
    if t.type == "moment":
        return f"intensity {o.value_num:g}" if o.value_num else ""
    unit = f" {t.unit}" if t.unit else ""
    return f"{o.value_num:g}{unit}" if o.value_num is not None else ""


def _local(ts: dt.datetime) -> dt.datetime:
    return ts.astimezone(get_settings().zone)


@router.get("/trackers", response_class=HTMLResponse)
def trackers_page(
    request: Request,
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
    error: str = "",
    form: dict | None = None,
    idea: str = "",
    tag_error: str = "",
    purged: str = "",
) -> Response:
    if (redirect := _signed_in(session)) is not None:
        return redirect
    rows = db.execute(sa.select(Tracker).order_by(Tracker.archived, Tracker.name)).scalars().all()
    keys = {t.key for t in rows}
    if form is None and (picked := IDEAS_BY_SLUG.get(idea)) is not None:
        form = dict(picked)
    day = capture.day_tags(db)
    return templates.TemplateResponse(
        request,
        "trackers.html",
        {
            "trackers": [t for t in rows if not t.archived and not _built_in(t.key)],
            "archived": [t for t in rows if t.archived and not _built_in(t.key)],
            "day": day,
            "tagged": capture.tags_for_day(db, _today()).get(day.id, set()) if day else set(),
            "removed_tags": purge.removed_tags(db, day),
            "purged": PURGED_NOTICES.get(purged, ""),
            "backup_days": purge.BACKUP_DAYS,
            "type_labels": TYPE_LABELS,
            "type_hints": list(TYPE_HINTS.items()),
            "common_types": COMMON_TYPES,
            "ideas": [
                (who, [(slugify(i["name"]), i) for i in ideas if slugify(i["name"]) not in keys])
                for who, ideas in IDEAS
            ],
            "csrf": session.csrf_token,
            "error": error,
            "tag_error": tag_error,
            "form": form or {},
        },
        status_code=422 if error else 200,
    )


@router.post("/trackers")
def create_tracker(
    request: Request,
    csrf: str = Form(""),
    name: str = Form(""),
    type: str = Form("scale"),
    unit: str = Form(""),
    options: str = Form(""),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    form = dict(name=name, type=type, unit=unit, options=options)
    try:
        # Assume what we can: the key comes from the name, every rating is 1–10 with 10 high, and a new
        # tracker shows up in Quick add and the daily log. Which way is "better" is left to the data.
        if type == "tags" or slugify(name) == DAY_TAGS_KEY:
            raise TrackerInputError("tags belong to the day: add them under Day tags")
        if dayrating.is_built_in(slugify(name)):
            raise TrackerInputError("the day rating is built in: it's on the Overview and in Capture")
        tracker = capture.create_tracker(
            db,
            key=slugify(name),
            name=name.strip(),
            type=type,
            unit=(unit.strip() or None) if type in ("count", "quantity") else None,
            scale_min=DEFAULT_SCALE[0] if type == "scale" else None,
            scale_max=DEFAULT_SCALE[1] if type == "scale" else None,
            options=_options(options) if type == "choice" else [],
            in_review=True,
            pinned=True,
        )
    except TrackerInputError as exc:
        db.rollback()
        return trackers_page(request, session, db, error=str(exc), form=form, idea="", tag_error="")
    db.commit()
    return RedirectResponse(f"/trackers/{tracker.key}", status_code=status.HTTP_303_SEE_OTHER)


def _tracker_or_404(db: Session, key: str) -> Tracker | None:
    return db.execute(sa.select(Tracker).where(Tracker.key == key)).scalar_one_or_none()


def _built_in(key: str) -> bool:
    """Day tags and the day rating have their own place on the pages, not in the tracker lists."""
    return key in (DAY_TAGS_KEY, DIARY_KEY) or dayrating.is_built_in(key)


BUILT_IN_FIXED = "the day rating is built in and can't be changed"


@router.get("/trackers/{key}", response_class=HTMLResponse)
def tracker_detail(
    key: str,
    request: Request,
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    if (redirect := _signed_in(session)) is not None:
        return redirect
    return _render_detail(key, request, session, db)


@router.get("/trackers/{key}/connect", response_class=HTMLResponse)
def tracker_connect(
    key: str,
    request: Request,
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Logging from a Shortcut, an NFC sticker or any HTTP client: the URL and log-only tokens."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    return _render_detail(key, request, session, db, page="tracker_connect.html")


def _render_detail(
    key: str,
    request: Request,
    session: WebSession,
    db: Session,
    *,
    error: str = "",
    new_token: str = "",
    page: str = "tracker_detail.html",
) -> Response:
    """``error`` and ``new_token`` come only from the POST that produced them, never from the URL."""
    tracker = _tracker_or_404(db, key)
    if tracker is None:
        return Response("No such tracker", status_code=status.HTTP_404_NOT_FOUND)
    entries = (
        db.execute(
            sa.select(Observation)
            .where(Observation.tracker_id == tracker.id, Observation.deleted.is_(False))
            .order_by(Observation.observed_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    tokens = db.execute(sa.select(ApiToken).where(ApiToken.scope == f"log:{key}").order_by(ApiToken.id)).scalars().all()
    successor = db.get(Tracker, tracker.successor_id) if tracker.successor_id else None
    purge_plan = purge.plan_tracker(db, tracker) if purge.can_purge(key) else None
    base_url = public_base_url(
        request.url.scheme,
        request.headers.get("host") or request.url.netloc,
        request.client.host if request.client else None,
        request.headers.get("x-forwarded-proto"),
        request.headers.get("x-forwarded-host"),
        get_settings().trusted_proxies,
    )
    return templates.TemplateResponse(
        request,
        page,
        {
            "t": tracker,
            "entries": [(e, _display(e, tracker), _local(e.observed_at)) for e in entries],
            "today": _today(),
            "locked": capture.has_data(db, tracker),
            "tokens": tokens,
            "new_token": new_token,
            "log_url": f"{base_url}/api/log/{key}",
            "shortcut_prompt": shortcut_prompt.build(
                name=tracker.name,
                t_type=tracker.type,
                unit=tracker.unit,
                scale=(tracker.scale_min or 1, tracker.scale_max or 10),
                options=list(tracker.options or []),
                url=f"{base_url}/api/log/{key}",
                token=new_token,
            ),
            "successor": successor,
            "purge": purge_plan,
            "earlier_versions": [t for t in purge_plan.trackers if t.id != tracker.id] if purge_plan else [],
            "backup_days": purge.BACKUP_DAYS,
            "tagged": capture.tags_for_day(db, _today()).get(tracker.id, set()),
            "state": day_state(db, _today()).get(tracker.id),
            "type_labels": TYPE_LABELS,
            "csrf": session.csrf_token,
            "error": error,
            "new_id": lambda: str(uuid.uuid4()),
        },
        status_code=422 if error else 200,
    )


@router.post("/trackers/{key}/edit")
def edit_tracker(
    key: str,
    request: Request,
    csrf: str = Form(""),
    name: str = Form(""),
    category: str = Form(""),
    always_logged: str = Form(""),
    archived: str = Form(""),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    tracker = _tracker_or_404(db, key)
    if tracker is None:
        return Response("No such tracker", status_code=status.HTTP_404_NOT_FOUND)
    if dayrating.is_built_in(key):
        return _render_detail(key, request, session, db, error=BUILT_IN_FIXED)
    try:
        capture.update_tracker(
            db,
            tracker,
            name=name.strip(),
            category=category.strip() or None,
            always_logged=always_logged == "on",
            archived=archived == "on",
        )
    except TrackerInputError as exc:
        db.rollback()
        return _render_detail(key, request, session, db, error=str(exc))
    db.commit()
    return RedirectResponse(f"/trackers/{key}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/day-tags")
def add_day_tags(
    csrf: str = Form(""),
    tags: str = Form(""),
    day: str = Form(""),
    back: str = Form("/trackers"),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Find or add tags (separated by commas) and pick them for the day: typing a tag means it applies."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    settings = get_settings()
    target = _back(back, "/trackers")
    try:
        the_day = dt.date.fromisoformat(day) if day else _today()
        if the_day > _today():
            raise TrackerInputError("that day is in the future")
        names = parse_tags(tags)
        if not names:
            raise TrackerInputError("type a tag")
        tracker = capture.add_day_tags(db, names)
        picked = capture.tags_for_day(db, the_day).get(tracker.id, set())
        for name in names:
            if tag_slug(name) not in picked:
                capture.toggle_tag(
                    db,
                    tracker,
                    name,
                    the_day,
                    observed_at=_when(the_day, ""),
                    source="web",
                    zone=settings.zone,
                    boundary=settings.day_boundary,
                )
    except (TrackerInputError, ValueError) as exc:
        db.rollback()
        path, _, anchor = target.partition("#")
        key = "tag_error" if path.startswith("/trackers") else "error"
        sep = "&" if "?" in path else "?"
        url = f"{path}{sep}{key}={str(exc)[:200]}" + (f"#{anchor}" if anchor else "")
        return RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)
    db.commit()
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)


@router.post("/day-tags/remove")
def remove_day_tag(
    csrf: str = Form(""),
    tag: str = Form(""),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    capture.remove_day_tag(db, tag)
    db.commit()
    return RedirectResponse("/trackers#tags", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/trackers/{key}/purge")
def purge_tracker(
    key: str,
    request: Request,
    csrf: str = Form(""),
    confirm: str = Form(""),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a tracker and all its entries for good, the event log included (risks.md E5). Typed confirmation."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    tracker = _tracker_or_404(db, key)
    if tracker is None:
        return Response("No such tracker", status_code=status.HTTP_404_NOT_FOUND)
    if not purge.confirmed(confirm, tracker.name):
        return _render_detail(
            key, request, session, db, error="Type the tracker's name to confirm. Nothing was deleted."
        )
    try:
        purge.purge_tracker(db, tracker, source="web")
    except purge.PurgeError as exc:
        db.rollback()
        return _render_detail(key, request, session, db, error=str(exc))
    db.commit()
    return RedirectResponse("/trackers?purged=tracker", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/day-tags/purge")
def purge_day_tag(
    csrf: str = Form(""),
    tag: str = Form(""),
    confirm: str = Form(""),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Delete every day a tag was picked, the event log included, and take it off the list (risks.md E5)."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    tracker = capture.day_tags(db)
    if confirm != "yes":
        error = "Tick the box to confirm. Nothing was deleted."
    elif tracker is None:
        error = "there are no day tags yet"
    else:
        try:
            purge.purge_tag(db, tracker, tag, source="web")
        except purge.PurgeError as exc:
            db.rollback()
            error = str(exc)
        else:
            db.commit()
            return RedirectResponse("/trackers?purged=tag#tags", status_code=status.HTTP_303_SEE_OTHER)
    return RedirectResponse(f"/trackers?tag_error={error[:200]}#tags", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/diary/purge")
def purge_diary_day(
    csrf: str = Form(""),
    day: str = Form(""),
    confirm: str = Form(""),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a day's diary and every earlier version of its text for good (risks.md E5)."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    try:
        the_day = dt.date.fromisoformat(day)
    except ValueError:
        return Response("Bad day", status_code=status.HTTP_400_BAD_REQUEST)
    target = f"/review?day={the_day.isoformat()}"
    if confirm != "yes":
        return RedirectResponse(
            f"{target}&error=Tick the box to confirm. Nothing was deleted.", status_code=status.HTTP_303_SEE_OTHER
        )
    try:
        purge.purge_diary_day(db, the_day, source="web")
    except purge.PurgeError as exc:
        db.rollback()
        return RedirectResponse(f"{target}&error={str(exc)[:200]}", status_code=status.HTTP_303_SEE_OTHER)
    db.commit()
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)


@router.post("/trackers/{key}/version")
def version_tracker(
    key: str,
    request: Request,
    csrf: str = Form(""),
    unit: str = Form(""),
    scale_min: str = Form(""),
    scale_max: str = Form(""),
    options: str = Form(""),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Change a locked field by creating a successor; the old tracker keeps its history (R12)."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    tracker = _tracker_or_404(db, key)
    if tracker is None:
        return Response("No such tracker", status_code=status.HTTP_404_NOT_FOUND)
    if dayrating.is_built_in(key):
        return _render_detail(key, request, session, db, error=BUILT_IN_FIXED)
    changes: dict = {"unit": unit.strip() or None}
    try:
        if tracker.type == "scale":
            changes |= {"scale_min": _float(scale_min), "scale_max": _float(scale_max)}
        if tracker.type == "choice":
            changes["options"] = _options(options)
        successor = capture.new_version(db, tracker, **changes)
    except TrackerInputError as exc:
        db.rollback()
        return _render_detail(key, request, session, db, error=str(exc))
    db.commit()
    return RedirectResponse(f"/trackers/{successor.key}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/trackers/{key}/token")
def create_tracker_token(
    key: str,
    request: Request,
    csrf: str = Form(""),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """A token that can only log this tracker; shown once on the page that answers this post."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    tracker = _tracker_or_404(db, key)
    if tracker is None:
        return Response("No such tracker", status_code=status.HTTP_404_NOT_FOUND)
    raw, _ = auth.create_token(db, f"{tracker.name} (log only)", f"log:{key}")
    db.commit()
    response = _render_detail(key, request, session, db, new_token=raw, page="tracker_connect.html")
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/tokens/{token_id}/revoke")
def revoke_token(
    token_id: int,
    csrf: str = Form(""),
    back: str = Form("/trackers"),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    auth.revoke_token(db, token_id)
    db.commit()
    target = _back(back, "/trackers")
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)


def _parse_local_time(day: dt.date, hhmm: str) -> dt.datetime | None:
    """'11:35' on a Companion day → an aware datetime; times before the boundary belong to the next date."""
    hhmm = hhmm.strip()
    if not hhmm:
        return None
    try:
        clock = dt.time.fromisoformat(hhmm)
    except ValueError as exc:
        raise TrackerInputError("use a time like 11:35") from exc
    settings = get_settings()
    date = day + dt.timedelta(days=1) if clock < settings.day_boundary else day
    return dt.datetime.combine(date, clock, tzinfo=settings.zone)


def _when(day: dt.date, hhmm: str) -> dt.datetime | None:
    """The entry's time: as typed, else now for today and midday for an earlier day (so it lands on that day)."""
    if hhmm.strip() or day >= _today():
        return _parse_local_time(day, hhmm)
    return _parse_local_time(day, "12:00")


def _back(back: str, default: str = "/") -> str:
    """Same-site paths only. Browsers read a backslash as a slash, so ``/\\evil.example`` leaves the site too."""
    same_site = back.startswith("/") and not back.startswith("//")
    return back if same_site and "\\" not in back and back.isprintable() else default


@router.post("/log/{key}")
def quick_log(
    key: str,
    request: Request,
    csrf: str = Form(""),
    value: str = Form(""),
    at: str = Form(""),
    day: str = Form(""),
    client_id: str = Form(""),
    back: str = Form("/"),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Quick-add from Today, the review or a tracker page. ``client_id`` from the form makes a double tap a no-op."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    if key == DIARY_KEY:
        tracker = capture.diary(db)
    else:
        tracker = dayrating.ensure(db, key) if dayrating.is_built_in(key) else _tracker_or_404(db, key)
    if tracker is None:
        return Response("No such tracker", status_code=status.HTTP_404_NOT_FOUND)
    settings = get_settings()
    target = _back(back)
    try:
        the_day = dt.date.fromisoformat(day) if day else _today()
        cid = uuid.UUID(client_id) if client_id else None
        if the_day > _today():
            raise TrackerInputError("that day is in the future")
        if key == dayrating.LOOKBACK_KEY and the_day >= _today():
            raise TrackerInputError("look back once the day is over")
        raw = value if value != "" else None
        how = dict(
            observed_at=_when(the_day, at),
            client_id=cid,
            source="web",
            zone=settings.zone,
            boundary=settings.day_boundary,
        )
        if tracker.type == "note" and not value.strip():
            for o in capture.day_values(db, tracker, the_day):  # saving an empty note clears the day's
                capture.delete(db, o.client_id, source="web")
        elif tracker.type == "time":
            if the_day < _today() and not at.strip():
                raise TrackerInputError("pick a time")
            capture.set_day_time(db, tracker, the_day, **how)
        elif tracker.type in capture.SINGLE_VALUE_TYPES:
            capture.set_day_value(db, tracker, raw, the_day, **how)
        else:
            capture.log(db, tracker, raw, **how)
    except (TrackerInputError, ValueError) as exc:
        db.rollback()
        sep = "&" if "?" in target else "?"
        return RedirectResponse(f"{target}{sep}error={str(exc)[:200]}", status_code=status.HTTP_303_SEE_OTHER)
    db.commit()
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)


@router.post("/log/{key}/undo")
def undo_log(
    key: str,
    csrf: str = Form(""),
    day: str = Form(""),
    back: str = Form("/"),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """The minus button: take back the day's latest entry."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    tracker = _tracker_or_404(db, key)
    if tracker is None:
        return Response("No such tracker", status_code=status.HTTP_404_NOT_FOUND)
    try:
        the_day = dt.date.fromisoformat(day) if day else _today()
    except ValueError:
        return Response("Bad day", status_code=status.HTTP_400_BAD_REQUEST)
    capture.undo_last(db, tracker, the_day, source="web")
    db.commit()
    return RedirectResponse(_back(back), status_code=status.HTTP_303_SEE_OTHER)


@dataclass
class DayState:
    """What a tracker shows for one day: the number, not the entries behind it."""

    n: int = 0
    total: float = 0.0
    num: float | None = None  # the latest value
    text: str | None = None
    first: dt.datetime | None = None


def day_state(db: Session, day: dt.date) -> dict[int, DayState]:
    out: dict[int, DayState] = {}
    for o, t in capture.entries_for_day(db, day):
        if o.tag is not None:
            continue
        st = out.setdefault(t.id, DayState())
        st.n += 1
        st.total += o.value_num or 0.0
        st.num, st.text = o.value_num, o.value_text
        st.first = st.first or _local(o.observed_at)
    return out


@router.post("/log/{key}/tag")
def toggle_tag(
    key: str,
    csrf: str = Form(""),
    tag: str = Form(""),
    day: str = Form(""),
    back: str = Form("/"),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Tap a tag to pick it for the day; tap it again to unpick it."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    tracker = _tracker_or_404(db, key)
    if tracker is None:
        return Response("No such tracker", status_code=status.HTTP_404_NOT_FOUND)
    settings = get_settings()
    target = _back(back)
    try:
        the_day = dt.date.fromisoformat(day) if day else _today()
        if the_day > _today():
            raise TrackerInputError("that day is in the future")
        capture.toggle_tag(
            db,
            tracker,
            tag,
            the_day,
            observed_at=_when(the_day, ""),
            source="web",
            zone=settings.zone,
            boundary=settings.day_boundary,
        )
    except (TrackerInputError, ValueError) as exc:
        db.rollback()
        sep = "&" if "?" in target else "?"
        return RedirectResponse(f"{target}{sep}error={str(exc)[:200]}", status_code=status.HTTP_303_SEE_OTHER)
    db.commit()
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)


@router.post("/entries/{client_id}/delete")
def delete_entry(
    client_id: uuid.UUID,
    csrf: str = Form(""),
    back: str = Form("/"),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    capture.delete(db, client_id, source="web")
    db.commit()
    target = _back(back)
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)


@router.post("/entries/{client_id}/edit")
def edit_entry(
    client_id: uuid.UUID,
    request: Request,
    csrf: str = Form(""),
    day: str = Form(""),
    at: str = Form(""),
    value: str = Form(""),
    back: str = Form("/"),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Fix an entry's day, time or value. The log keeps the old one: the edit is a new event (history editable)."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    settings = get_settings()
    target = _back(back)
    try:
        the_day = dt.date.fromisoformat(day)
        if the_day > _today():
            raise TrackerInputError("that day is in the future")
        if not at.strip():
            raise TrackerInputError("pick a time")
        capture.edit(
            db,
            client_id,
            value if value != "" else None,
            observed_at=_parse_local_time(the_day, at),
            source="web",
            zone=settings.zone,
            boundary=settings.day_boundary,
        )
    except KeyError:
        db.rollback()
        return Response("No such entry", status_code=status.HTTP_404_NOT_FOUND)
    except (TrackerInputError, ValueError) as exc:
        db.rollback()
        row = db.get(Observation, client_id)
        tracker = db.get(Tracker, row.tracker_id) if row else None
        if tracker is None:
            return Response("No such entry", status_code=status.HTTP_404_NOT_FOUND)
        message = str(exc) if isinstance(exc, TrackerInputError) else "use a day like 2026-11-04"
        return _render_detail(tracker.key, request, session, db, error=message)
    db.commit()
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)


@router.get("/review", response_class=HTMLResponse)
def review_page(
    request: Request,
    day: str = "",
    error: str = "",
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """The evening pass: every in-review tracker, what's logged so far, and 'mark the day reviewed'."""
    if (redirect := _signed_in(session)) is not None:
        return redirect
    today = _today()
    try:
        the_day = dt.date.fromisoformat(day) if day else today
    except ValueError:
        the_day = today
    if the_day > today:
        the_day = today
    rows = _active(db)
    return templates.TemplateResponse(
        request,
        "review.html",
        {
            "day_tags": capture.day_tags(db),
            "day": the_day,
            "prev": the_day - dt.timedelta(days=1),
            "next": the_day + dt.timedelta(days=1) if the_day < today else None,
            "trackers": [t for t in rows if not _built_in(t.key)],
            "state": day_state(db, the_day),
            "tagged": capture.tags_for_day(db, the_day),
            "reviewed": capture.is_reviewed(db, the_day),
            "rating": rating_card(db, the_day),
            "diary_text": capture.diary_text(db, the_day),
            "diary_kept": bool(purge.plan_diary_day(db, the_day).client_ids),
            "backup_days": purge.BACKUP_DAYS,
            "csrf": session.csrf_token,
            "error": error,
            "new_id": lambda: str(uuid.uuid4()),
        },
    )


@router.post("/review")
def submit_review(
    day: str = Form(""),
    csrf: str = Form(""),
    reviewed: str = Form("on"),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not _csrf_ok(session, csrf):
        return _forbidden()
    try:
        the_day = dt.date.fromisoformat(day)
    except ValueError:
        return Response("Bad day", status_code=status.HTTP_400_BAD_REQUEST)
    if the_day > _today():
        return Response("Can't review a future day", status_code=status.HTTP_400_BAD_REQUEST)
    capture.set_reviewed(db, the_day, reviewed == "on", source="web")
    db.commit()
    return RedirectResponse(f"/review?day={the_day.isoformat()}", status_code=status.HTTP_303_SEE_OTHER)


def _active(db: Session) -> list[Tracker]:
    """Every tracker that isn't archived: all of them show in Quick add and the daily log."""
    return list(db.execute(sa.select(Tracker).where(Tracker.archived.is_(False)).order_by(Tracker.name)).scalars())


def rating_card(db: Session, day: dt.date) -> dict:
    """The day rating for ``day``: the evening rating and, once the day is over, the next-morning look back."""
    ts = dayrating.trackers(db)
    evening, lookback = ts[dayrating.EVENING_KEY], ts[dayrating.LOOKBACK_KEY]
    state = day_state(db, day)
    return {
        "day": day,
        "evening": evening,
        "lookback": lookback,
        "evening_state": state.get(evening.id) if evening.id else None,
        "lookback_state": state.get(lookback.id) if lookback.id else None,
        "ask_lookback": day < _today(),
        # Blind until answered: yesterday's evening answer and score stay hidden so they can't sway the look back.
        "blind": day == _today() - dt.timedelta(days=1) and not (lookback.id and state.get(lookback.id)),
    }


def lookback_blind(db: Session, today: dt.date) -> bool:
    """True while yesterday's look back is unanswered: its evening rating and good-day score are hidden till then."""
    lookback = dayrating.trackers(db)[dayrating.LOOKBACK_KEY]
    yesterday = today - dt.timedelta(days=1)
    return not (lookback.id and day_state(db, yesterday).get(lookback.id))


def today_capture(db: Session, day: dt.date) -> dict:
    """Trackers, the day's tags and today's entries, for the Overview page."""
    rows = _active(db)
    return {
        "trackers": [t for t in rows if not _built_in(t.key)],
        "day_tags": next((t for t in rows if t.key == DAY_TAGS_KEY), None),
        "state": day_state(db, day),
        "tagged": capture.tags_for_day(db, day),
        "rating_today": rating_card(db, day),
        "rating_yesterday": rating_card(db, day - dt.timedelta(days=1)),
        "diary_text": capture.diary_text(db, day),
        "new_id": lambda: str(uuid.uuid4()),
    }
