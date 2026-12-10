"""Sleep debt: the API needs a read token (not a log: one), the page needs sign-in, the settings form needs CSRF."""

from __future__ import annotations

import re

import pytest

from app import auth, capture, sleepdebt_load

PASSWORD = "sleep debt password"


def _csrf(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


@pytest.fixture
def signed_in(client, db):
    auth.set_password(db, PASSWORD)
    page = client.get("/login")
    client.post("/login", data={"password": PASSWORD, "csrf": _csrf(page.text)})
    return client


def test_api_refuses_no_token_and_log_tokens(client, db):
    capture.create_tracker(db, key="coffee", name="Coffee", type="count")
    assert client.get("/api/sleep-debt").status_code == 401
    raw, _ = auth.create_token(db, "t", "log:coffee")
    assert client.get("/api/sleep-debt", headers={"Authorization": f"Bearer {raw}"}).status_code == 403


def test_api_answers_a_read_token(client, db):
    raw, _ = auth.create_token(db, "t", "read")
    reply = client.get("/api/sleep-debt", headers={"Authorization": f"Bearer {raw}"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["state"] == "learning" and body["debt_h"] is None and len(body["nights"]) == 14
    future = client.get("/api/sleep-debt?date=2999-01-01", headers={"Authorization": f"Bearer {raw}"})
    assert future.status_code == 422


def test_the_page_and_form_need_sign_in(client):
    assert client.get("/sleep-debt", follow_redirects=False).status_code == 303
    r = client.post("/sleep-debt/settings", data={"csrf": "x", "threshold_h": "4"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_settings_need_csrf_and_valid_values(signed_in, db):
    csrf = _csrf(signed_in.get("/sleep-debt").text)
    assert signed_in.post("/sleep-debt/settings", data={"csrf": "forged", "threshold_h": "4"}).status_code == 403
    assert sleepdebt_load.load_settings(db).threshold_h == 5.0
    bad = signed_in.post("/sleep-debt/settings", data={"csrf": csrf, "threshold_h": "-1"}, follow_redirects=False)
    assert "error=" in bad.headers["location"]
    form = {"csrf": csrf, "threshold_h": "4", "need_h": "7.75", "push": "on", "fallback_time": "20:30"}
    ok = signed_in.post("/sleep-debt/settings", data=form, follow_redirects=False)
    assert ok.headers["location"] == "/sleep-debt?note=Saved"
    s = sleepdebt_load.load_settings(db)
    assert (s.threshold_h, s.need_h, s.push, s.fallback.isoformat(timespec="minutes")) == (4.0, 7.75, True, "20:30")


def test_the_page_escapes_the_error_text(signed_in):
    html = signed_in.get("/sleep-debt?error=<script>x</script>").text
    assert "<script>x</script>" not in html
