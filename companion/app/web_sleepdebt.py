"""The sleep-debt evidence page and its settings form (roadmap B21, docs/sleep-debt.md §7)."""

from __future__ import annotations

import datetime as dt
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from . import auth, sleepdebt_load
from .config import get_settings
from .db import get_db
from .models import WebSession
from .timeutil import current_day
from .web import _signed_in, current_session, templates

router = APIRouter()


@router.get("/sleep-debt", response_class=HTMLResponse)
def sleep_debt_page(
    request: Request,
    note: str = "",
    error: str = "",
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    if (redirect := _signed_in(session)) is not None:
        return redirect
    settings = get_settings()
    today = current_day(dt.datetime.now(dt.UTC), settings.zone, settings.day_boundary)
    card = sleepdebt_load.load(db, today, settings.zone)
    top = max((abs(n.gap_h) for n in card.debt.nights if n.gap_h is not None), default=0.0)
    return templates.TemplateResponse(
        request,
        "sleep_debt.html",
        {
            "card": card,
            "scale": max(top, 1.0),
            "csrf": session.csrf_token,
            "note": note[:200],
            "error": error[:200],
        },
    )


@router.post("/sleep-debt/settings")
def save_sleep_debt_settings(
    threshold_h: str = Form(""),
    need_h: str = Form(""),
    push: str = Form(""),
    fallback_time: str = Form(""),
    csrf: str = Form(""),
    session: WebSession | None = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    if (redirect := _signed_in(session)) is not None:
        return redirect
    if not auth.constant_time_equals(csrf, session.csrf_token):
        return Response("CSRF check failed", status_code=status.HTTP_403_FORBIDDEN)
    try:
        values = sleepdebt_load.validate(threshold_h, need_h, push == "on", fallback_time)
    except ValueError as e:
        return RedirectResponse(f"/sleep-debt?error={quote(str(e))}", status_code=status.HTTP_303_SEE_OTHER)
    sleepdebt_load.save_settings(db, values)
    db.commit()
    return RedirectResponse("/sleep-debt?note=Saved", status_code=status.HTTP_303_SEE_OTHER)
