# Companion API

Every JSON route the Companion serves, for Shortcuts, NFC tags, scripts and
anything else that can send an HTTP request. **Rule R18:** a route under
`/api` is added, changed or removed together with its entry here, and
`tests/contract/test_api_docs.py` fails if one is missing.

The web pages' own forms (`/log/…`, `/review`, `/trackers/…`) are not an API:
they need a browser session and a CSRF token. Use the routes below instead.

## Basics

- **Base URL:** your Companion over HTTPS, e.g. `https://<host>.<tailnet>.ts.net:8443`.
  Plain HTTP isn't supported (see the README, *HTTPS*).
- **Auth:** `Authorization: Bearer hlc_…` on every route except `/api/health`.
- **Body:** JSON, with `Content-Type: application/json`.
- **Days** follow the Companion's day boundary (`DAY_BOUNDARY`, default
  04:00): an entry at 01:30 belongs to the evening before.
- **Times** are ISO 8601 with an offset (`2026-10-21T21:30:00-04:00`).
- **Retries are safe** when you send a `client_id` (any UUID): the same id
  twice logs once.

## Tokens and scopes

A token has one scope:

| Scope | Allows |
|---|---|
| `read` | every `GET` route |
| `log:<tracker_key>` | `POST /api/log/<tracker_key>` for that one tracker, nothing else (`log:day_tags`: `POST /api/log/day_tags/tag`) |
| `all` | everything, including deleting entries |

Create them on a tracker's **Set up** panel (`log:<key>` tokens) or with the
CLI. A token is shown once and stored hashed.

```bash
docker exec healthlog-companion companion token create "iPhone" --scope all
docker exec healthlog-companion companion token list
docker exec healthlog-companion companion token revoke 3
```

## Errors

Errors come back as `{"detail": "<message>"}`. A Shortcut can show `detail`
as is.

| Status | Means |
|---|---|
| 401 | no token, or it's wrong or revoked |
| 403 | the token's scope doesn't allow this |
| 404 | no such tracker, entry or day tag |
| 422 | the value doesn't fit the tracker (e.g. a rating of 11), a time more than 5 minutes ahead, or a malformed body |

## Routes

### `GET /api/health`

No token. Whether the Companion and its database answer.

```json
{"status": "ok"}
```

### `GET /api/today`

Scope `read`. The Overview's sentences for today, plus notes (streaks,
records) and data problems.

```json
{"day": "2026-10-21", "sentences": ["…"], "notes": ["…"], "problems": []}
```

### `GET /api/insights`

Scope `read`. Every finding the latest run reported, strongest first, with
`first_seen`, the first run's day that reported it. `earlier` holds findings
an earlier run reported and the latest doesn't (they no longer clear the bar
with the newer data), most recently dropped first, with the days they held;
each is listed for 90 days or until it clears the bar again.

```json
{"insights": [{"id": 12, "kind": "association", "horizon": "day", "sentence": "…",
  "feature_a": "sleep.total_h", "feature_b": "hl.step_count", "lag": 1, "method": "spearman",
  "effect": 0.42, "p_adj": 0.01, "n": 61, "strength": "moderate", "computed_at": "2026-10-21T08:15:02+00:00",
  "first_seen": "2026-10-19"}],
 "earlier": [{"kind": "association", "horizon": "day", "sentence": "…", "feature_a": "weather.precipitation",
  "feature_b": "almanac.day_length", "lag": 1, "method": "spearman", "effect": 0.31, "p_adj": 0.09, "n": 58,
  "strength": "weak", "first_seen": "2026-10-31", "last_held": "2026-11-01"}]}
```

### `GET /api/sleep-debt`

Scope `read`. Sleep debt on a wake date: the sleep you owe against your own
learned need over the last 14 nights, last night weighing most
([`sleep-debt.md`](sleep-debt.md)). Query `?date=YYYY-MM-DD` (a wake date;
default the latest complete night; a future date is 422).

`state` is `learning` (fewer than 28 usable nights to learn your need from),
`insufficient` (fewer than 10 of the 14 nights recorded), `ok` (under your
line) or `behind` (at or over it). Fields that don't apply are `null`.
`need_source` is `learned` or `set_by_user` (then `learned_need_h` still
holds the learned value). `tonight` is when to be asleep tonight and what
that gets back (at most an hour); `null` with no debt or no usual wake time
yet. `nights` lists the 14 nights, newest first: `actual_h` and `gap_h`
(`need − actual`, so short is positive) are `null` for a night with no
record, `weight` is the night's share of the debt.

```json
{"date": "2026-12-10", "state": "behind", "debt_h": 6.33, "trend_h": 0.67, "threshold_h": 5.0,
 "need_h": 7.67, "need_source": "learned", "learned_need_h": 7.67, "need_nights": 61,
 "need_min_nights": 28, "rebound_nights_excluded": 6, "nights_present": 13,
 "tonight": {"asleep_by": "22:40", "payback_h": 0.75},
 "nights": [{"date": "2026-12-10", "actual_h": 6.1, "gap_h": 1.57, "weight": 0.15}, "…"]}
```

### `GET /api/trackers`

Scope `read`. The trackers that aren't archived, for a Shortcut's *Choose
from List*. `scale` is `[min, max]` for ratings, `options` the choices for a
pick-one, `tags` the day's tags on the `day_tags` tracker (`null` elsewhere).

```json
{"trackers": [{"key": "coffee", "name": "Coffee", "type": "count", "unit": "cups",
  "scale": null, "options": null, "tags": null, "pinned": true},
 {"key": "day_tags", "name": "Day", "type": "tags", "unit": null,
  "scale": null, "options": null, "tags": ["Travel", "Meeting heavy"], "pinned": true}]}
```

### `POST /api/log/<tracker_key>`

Scope `log:<tracker_key>` or `all`. Log one entry.

```json
{"value": 2, "time": "2026-10-21T07:10:00-04:00", "client_id": "5f1c…", "source": "shortcut"}
```

Every field is optional:

- `value` depends on the tracker's type:

  | Type | `value` |
  |---|---|
  | count | a whole number (default 1) |
  | yes/no | `yes`/`no`, `true`/`false` or `1`/`0` (default yes) |
  | rating | a number on its scale (1–10) |
  | amount | a number, 0 or more (default 1) |
  | minutes | a number, 0 or more |
  | pick-one | one of its options |
  | moment | an intensity from 1 to 3 (optional) |
  | time of day | none: the entry's time is the value |
- `time` back-dates the entry. It defaults to now.
- `client_id` makes a retry safe.
- `source` labels where the entry came from (at most 32 characters, default `api`).

Reply: `201` when it's new, `200` when the `client_id` was already logged.
`message` is meant to be spoken back, so a misheard entry is caught right
away.

```json
{"client_id": "5f1c…", "tracker": "coffee", "value": 2.0, "time": "2026-10-21T11:10:00+00:00",
 "day": "2026-10-21", "created": true, "message": "Logged Coffee at 07:10"}
```

```bash
curl -X POST -H "Authorization: Bearer hlc_…" -H "Content-Type: application/json" \
  -d '{"value": 2}' https://<host>:8443/api/log/coffee
```

**The day rating** is built in and needs no setup:

- `POST /api/log/day_rating` with `{"value": 7}` logs tonight's "How was
  today?" (1–10).
- The next-morning look back (`day_rating_lookback`) is about the day before,
  so it's refused here (422). Log it on the Overview.

Day tags have their own route, below.

### `POST /api/log/day_tags/tag`

Scope `log:day_tags` or `all`. Tag the day with one of your day tags, as
tapping its chip does on the Overview.

```json
{"tag": "Travel", "on": true, "day": "2026-10-21", "client_id": "5f1c…", "source": "shortcut"}
```

- `tag` (required): one of the tags already on your list, matched without
  regard to case or punctuation (`meeting heavy` finds *Meeting heavy*). An
  unknown tag is `404` and is not created: add new tags in the app. The
  `detail` lists the tags you have, so Siri can read them out.
- `on`: `true` (default) picks the tag, `false` takes it off the day.
- `day`: the day to tag (`YYYY-MM-DD`), default today by the day boundary.
  An earlier day is stamped at midday; a future day is `422`.
- `client_id` makes a retry safe; `source` as for `/api/log/<tracker_key>`.

Unlike the chip on the Overview this is not a toggle: picking a tag that is
already picked changes nothing, so running the Shortcut twice is harmless.

Reply: `201` when the tag was picked, `200` when nothing changed (already
in that state, or the `client_id` was already logged) or it was taken off.
`message` is meant to be spoken back.

```json
{"tracker": "day_tags", "tag": "travel", "name": "Travel", "day": "2026-10-21",
 "on": true, "changed": true, "message": "Tagged today: Travel"}
```

```bash
curl -X POST -H "Authorization: Bearer hlc_…" -H "Content-Type: application/json" \
  -d '{"tag": "Travel"}' https://<host>:8443/api/log/day_tags/tag
```

A token for day tags only: `companion token create "Tags" --scope log:day_tags`.

### `DELETE /api/entries/<client_id>`

Scope `all`. Remove one entry. It stays in the event log as a tombstone.

```json
{"deleted": "5f1c…"}
```

## In a Shortcut

The easiest way: each tracker's **Connect** page has a **Build the Shortcut
with a prompt** box (`app/shortcut_prompt.py`). Paste it into the Shortcuts
app's AI builder. It names the Shortcut the way you'll say it to Siri
("Snap a stretching session"), asks a question only when the type needs one
(rating, minutes, pick-one), and fills in the token if you just made one.
The URL it gives is `https://` when the page came through a TLS proxy such
as `tailscale serve` (from `TRUSTED_PROXIES`, `X-Forwarded-Proto`/`-Host`);
before 2026-11-04 it said `http://` on the HTTPS port, and requests never
arrived.

By hand, use **Get Contents of URL**:
- **Method:** `POST`
- **Headers:** key `Authorization` (no colon), value `Bearer hlc_…` (the
  word Bearer, a space, the token)
- **Request Body:** JSON with `value` as a top-level key, not inside another
  dictionary. Leave it out for a count, check, moment, time or amount (each
  run logs 1). Don't send `time`: the entry is stamped when the request
  arrives.

Then **Get Dictionary Value** `message` (or `detail` on an error) and
**Speak Text** it. A missing number is spelled out ("expected a number in
"value", and the request had none"), so a Shortcut built slightly wrong can
be fixed from what Siri says.

**Naming for Siri:** start with a verb Siri doesn't own. "Log a" creates a
calendar event; "record", "add" and "play" go to Voice Memos, Reminders and
Music. We use **"Snap a …"**.

For a generic "Track" Shortcut:
1. `GET /api/trackers` with a `read` token.
2. *Choose from List* on `name`.
3. Post to `/api/log/<key>` with an `all` token.
