<p align="center"><img src="docs/design/icon.png" width="120" alt="The Companion icon: a light cross on a teal network of points"></p>

# Health and Discovery Companion

*The Companion*, for short. Our analysis engine and app, built in this fork
on top of [HealthLog](../README.md). HealthLog is
the data pipeline (Apple Health → TimescaleDB). The Companion reads its tables
**read-only**, keeps its own data in schema `companion`, and turns it into
plain-language sentences. Design: [`docs/companion-app-design.md`](docs/companion-app-design.md).
Rules: [`CLAUDE.md`](CLAUDE.md). Build plan: [`docs/plan.md`](docs/plan.md).

> [!IMPORTANT]
> **Bugs and questions about the Companion go to
> [this fork's issues](https://github.com/JHenzi/healthlog-ml/issues), never to HealthLog upstream.**
> HealthLog ([anym001/healthlog](https://github.com/anym001/healthlog)) is the excellent pipeline this
> stands on, and we contribute to it; its maintainer shouldn't have to field our bugs. If something turns
> out to be HealthLog's, we report it upstream ourselves.

Everything runs on your own server. The Companion makes **no outbound
calls**: no telemetry, no cloud, no model APIs. The two opt-in exceptions
(weather, phone reminders) leave from separate containers that hold no health
data, and every deploy proves the rest can't reach the internet
([`docs/privacy.md`](docs/privacy.md)).

## What it does

In one line: it pulls your Apple Health data together with what you log
yourself and the world outside (weather, daylight, the moon, holidays),
turns it all into one number per day per series, and tells you, in plain
sentences with their evidence attached, what tends to go together in **your**
data. It has no built-in theory of what matters (rule R17): everything is
compared with everything, in both directions, and only what clears a strict
false-discovery bar is shown.

The app has six sections: **Overview**, **Trends**, **Discovery**,
**Capture**, **My Metrics** and **Trackers**.

### Overview: your day at a glance

The Overview runs top to bottom: your ratings, *Worth noticing*, yesterday
against your usual, yesterday's score, sleep debt, Momentum, then today's tags and diary.

- **Your day**: the built-in day rating. "How was today?" (1–10) in the
  evening, and a blind "Looking back, how was yesterday?" the next morning:
  until you've answered it, yesterday's evening rating and good-day score stay
  hidden (here, in Capture and on Good days), so neither sways the answer.
  Nothing to set up. Both ratings and the change between them become daily
  series like any other.
- **Worth noticing** (new): the answer to "am I doing better or worse, and
  is anything changing right now?" Your **pinned** series (sleep, exercise,
  steps and resting heart rate until you choose your own) each show this
  week against your usual, how far it moved, whether that's *a clear change*
  or *within your usual ups and downs*, the last two weeks when they've
  clearly moved, and a 26-week chart of weekly averages. Below them,
  *Changing elsewhere*: anything else that has clearly moved lately, at most
  four, one per kind of series, each with the days behind it, plus a series
  that usually arrives daily and has stopped (the Watch off, a stalled
  sync). Arrows say **up** or **down**, never better or worse: which way is
  good is yours to judge. Hidden until you've looked back on yesterday, like
  the score. See *Trends* below.
- **Yesterday, compared with your usual**: tiles for last night's sleep and
  yesterday's HRV, resting heart rate, steps, stress, energy reserve and mood,
  each with ▲/▼ against your 30-day average and the number of days behind it.
  The same as sentences, if you prefer words.
- **Yesterday's score**: the good-day score (below) and its parts as coloured
  bars, once you've looked back on yesterday.
- **Sleep debt** (new): how far behind on sleep you are against your own
  learned need, with "Asleep by 0:20 gets about 60 min back" when you're over
  your line. See *Sleep debt* below.
- **Momentum**: one card for what's moving. Encouragement when you're moving
  more: workout days in a row, workout days this week against the week before
  (or your most in any 7 days), and exercise, steps, active energy or stand
  hours above your own usual several days running, or up on the week before.
  Only what's going well; a missed workout gets one gentle "one today starts
  a new run", and drops stay on the tiles. Then streaks and personal records
  as plain facts ("7 days in a row", "the highest of your 60+ days"), and
  *Worth exploring*: the strongest current discoveries.
- **Today was…**: today's day tags and today's diary entry.
- **Quick add**: one tap for your pinned trackers.
- **Data for analysis**: a 30-day coverage strip, so gaps are visible,
  shown until all of the last 30 days have something logged; and any problem
  reading HealthLog's data, stated outright.

<p align="center"><img src="docs/screenshots/overview-score.png" width="520" alt="Yesterday's score card: 53 out of 100, with bars for its four parts: active 73, sleep 14, water 89, mood 36. Higher than 51% of 55 scored days."></p>
<p align="center"><sub>Yesterday's score on the Overview: each part ranked against your own history.</sub></p>

### Trends: the long view, and what to watch

"Am I doing better or worse? Was I better before, and slipping now?" The
Trends page answers it per series, against your own history only:

- **Pinned** series, large: this week against your usual (the 60 days
  before), the last two weeks, a 26-week chart of weekly averages, and your
  highest and lowest two weeks on record, so "you were at 7 h, now 5 h 40"
  is one glance.
- **Everything, last 4 weeks**: every series you have, the last four weeks
  against your usual before them, clear changes first. **Pin** or **Unpin**
  any of them (up to eight); each metric's own page has *Pin to Overview*
  too.

How "clear" is decided (`app/signals.py`, measured, never presumed, R17):
each window is compared with your usual on rank scores (so a long tail, like
a 20,000-step day, can't fake a change), allowing for how much one day
carries into the next. The search across everything uses a strict bar, held
to about 1% of series on pure noise by a validation suite
(`tests/stats/test_signals_validation.py`); a pinned series, one you chose
to watch, uses a gentler one (about 2 standard errors). "Right now" means
each of the last three days beyond your own 5th or 95th percentile, all on
the same side. Weather and the almanac aren't listed: they describe the
place, not you (Discovery still tests them).

### Sleep debt: "hey, you're behind" (new)

A running total of the sleep you owe, measured against **your own sleep
need**, never a generic 8 hours. The need is learned from your nights: the
median of up to 90 recorded nights before the day in question, leaving out
the long *rebound* nights that follow short ones (they would inflate it).
It takes 28 nights to learn; until then the card says "Learning your sleep
need: n of 28 nights". You can set your own need instead, and the card then
says so ("set by you; learned: 6 h 35 m"), so it never passes as a
measurement.

The debt looks back over the last 14 nights, last night weighing most (15%;
each night before it a little less). A short night adds to it in full;
surplus sleep pays back at half rate, and the debt never goes below zero:
sleep can't be banked. A night without a record is left out, never counted
as short, and with fewer than 10 of the 14 nights recorded there is no
number at all.

- **On the Overview**: "Sleep debt 2 h 10 m ▼ 25 m" while you're under your
  line (5 h by default), "You're behind: 6 h 20 m ▲ 40 m" once you're over
  it, with one concrete thing to do tonight: *Asleep by 22:40 gets about
  45 min back*. That time is your usual wake time (the median of the last
  28 nights) minus your need, minus up to an hour back (recovery is slower
  than loss, so it never asks for more in one night), minus your usual time
  awake in bed. It's worked out on the wall clock, right on DST nights too.
  HealthLog's energy reserve for today sits underneath, labelled as its
  estimate.
- **The `/sleep-debt` page** (*The nights behind it ›*): the 14 nights as
  bars, short above the line and over below it, fainter the less they
  weigh, with how the need was learned ("median of 63 nights, 15 rebound
  nights left out") and the settings: your line, your own need, the push,
  and a fallback nudge time.
- **A push**, at most one a day and 3 a week: in the evening, 2½ hours
  before tonight's lights-out time, when you're over your line and either
  just crossed it or fell further behind; and one morning note when you're
  back under it. Only once last night's sleep has arrived, so it never nags
  on stale data.
- **`GET /api/sleep-debt`** for Shortcuts and scripts ([`docs/api.md`](docs/api.md)).

It's presentation, not analysis: debt is computed from sleep, so it is
never tested against sleep in Discovery. Design and validation:
[`docs/sleep-debt.md`](docs/sleep-debt.md).

<p align="center"><img src="docs/screenshots/sleep-debt.png" width="560" alt="The Sleep debt page: through the night to Saturday, December 12. You're behind: 5 h 35 m, down 3 h 20 m since the night before. Asleep by 0:20 gets about 60 min back, from a usual wake time of 8:38 minus the need, an hour back and 35 minutes usually awake in bed. Sleep need 6 h 35 m, learned from the median of 63 nights with 15 rebound nights left out. Below, the 14 nights as bars above and below a line, fainter for older nights."></p>
<p align="center"><sub>The sleep-debt page: where you stand, what tonight would get back, and the 14 nights behind the number.</sub></p>

### Discovery: what goes together in your data

- **Discoveries**, strongest first, grouped as *Relationships* (two series
  that move together the same day, the next day, or spread over the
  following week), *This week* and *This month* (a real change against the
  weeks before) and *Weekly rhythm* (a series that differs by weekday).
- Each one is a sentence such as "Higher X tends to be followed by lower Y
  the next day", with its **number of days**, a **strength** word, a
  **likely range** bar and a *Preliminary* tag under 30 days. The wording is
  association only: never *causes* or anything diagnostic (R10).
- **Re-checked**: a relationship is re-read after removing what else the
  run linked to both sides, and says whether it holds, fades or grows.
- **Earlier discoveries**: each run starts over, so a pattern near the bar
  can drop out after one more day of data. It isn't lost: it moves to a
  quieter list with the days it held, for 90 days, and moves back up if it
  clears the bar again. Current ones say *since* when they first appeared.
- **These clump**: discoveries that share a series form a group. When 3 or
  more day tags land in one group, or 2 tags you normally use (on 5+ days) and
  a series running above normal (a "spike"), Discoveries says so above the
  list. Presentation only; it never feeds back into the analysis.
- **Evidence page** for each: the method in words, effect size, raw and
  adjusted p, effective days after allowing for day-to-day carry-over, and
  for links over days a bar per day 0–7 showing when the link peaks.
- **Good days**: a score per day from four equally weighted parts (active,
  sleep, water, mood), each ranked against your own history. A grid of the
  last two weeks coloured low → high, with your evening day rating beside
  each score (blank on a day you didn't rate) and, from 21 days with both,
  how closely score and rating agree (with its *n*); **your best days** (the
  top quarter), and **what your best days have in common**: series the analysis linked to
  the score, with their typical value on best days vs the rest.
- Runs every night at 04:15, within 15 minutes of new HealthLog data
  arriving, or **Run it now**. Overview tells you when it's behind (with
  **Refresh now**) or when Health Auto Export has sent nothing for 6 hours. Statistically: residuals
  after removing weekday profiles and trends, effective sample sizes, one
  Benjamini-Hochberg family at 10% over every test of a run, effect floors,
  and a validation suite that plants effects and confounders on synthetic
  data before any method ships (R8,
  [`docs/analysis-engine.md`](docs/analysis-engine.md)).

<p align="center"><img src="docs/screenshots/discovery-card.png" width="560" alt="A discovery card: Feeling peaceful, up, and day length (sunrise to sunset), up: rise together, next day, 34 days. Higher feeling peaceful tends to be followed by higher day length the next day (34 days, strong)."></p>
<p align="center"><sub>A discovery, with its days and strength. Nothing is assumed about what matters (R17), so a link to day length counts as much as any other.</sub></p>

<p align="center"><img src="docs/screenshots/good-day-score.png" width="520" alt="The good-day score's page: 55 days of data, a 60-day line, latest 52.8 against 50.0 for the last 30 days and 53.9 for the 30 before, and a 30-day calendar coloured low, usual or high for you."></p>
<p align="center"><sub>The good-day score over the last 30 days, each day coloured among your own days.</sub></p>

### Capture: logging the day

- **The day page** (today or any earlier day): the day rating, **day tags**
  (one tap each: "worked from home", "late meal", anything you add), every
  tracker with a control that fits its type, and a short **diary** entry.
  Diary text is never analysed and never logged.
- **Checked-in days**: there's nothing to mark. Logging anything for a day
  (a rating, a tag, the diary, any tracker) checks it in, and on it an
  unlogged count or yes/no you've used before counts as zero. A day with
  nothing logged at all stays *unknown*, never "none" (R7: missing is not
  zero).
- **Reminders** (optional): a push at 10:00 for the look back, at 11:00
  with what's *worth noticing* (only when something new has clearly changed,
  at most twice a week), at 13:00 to log your mood in Apple Health, and at
  19:00 for the rating, skipped when already answered. Times are adjustable;
  **Send a test** checks the whole path.

### My Metrics: every series, readable

- A **tile per series**: the latest value, a 60-day sparkline, and a chip
  for where the latest day falls among all your own days ("high for you",
  "usual for you"), coloured clay → sand → moss. The colour means unusual
  *for you*, never good or bad. Under it, the 30-day average with ▲/▼ on the
  month before.
- **Counts and day tags** as rows of 30 day squares (filled on days they
  happened, hatched where nothing was recorded), most frequent first; ones
  you haven't used in 30 days fold away.
- **Mood** as one chart: a bar per day above or below neutral, with a tick at
  the day's lowest moment.
- **Water** as one stack on each water page: plain water and water from
  coffee above the line, what alcohol takes off below it, and the day's net
  (Apple Health's total). The analysis still keeps the three apart.
- Ordered sleep and Health first, then what you log, then outside data.
- **Each series' page**: a coloured calendar of the last 30 days, your
  average per weekday, and for HealthLog metrics the **settings** for how a
  day's value is formed (sum, average, lowest, highest), which sources to
  prefer (never added together, R16), plausibility bounds, and whether it's
  analysed.

<p align="center"><img src="docs/screenshots/metrics-sleep-tiles.png" width="520" alt="My Metrics sleep tiles: awake in bed, core, deep, REM and total sleep, each with its latest value, a 60-day sparkline, a chip such as very low for you or high for you, and the 30-day average against the month before."></p>
<p align="center"><sub>My Metrics: a tile per series, coloured by where the latest day falls among your own days.</sub></p>

<p align="center"><img src="docs/screenshots/metric-detail-cortisol.png" width="560" alt="A tracker's page in the Companion: Cortisol awakening response level (highest), 37 days of data. A 60-day sparkline, the latest value against the last 30 days and the 30 before, a 30-day calendar with each day coloured low, usual or high for you, and the average per weekday coloured the same way."></p>
<p align="center"><sub>A self-tracked series (a cortisol awakening response test, logged as a tracker) on its own page: where each day falls among your own days, and your weekday pattern.</sub></p>

What's there: all of HealthLog's metrics (not just its core ones), sleep and
its stages, stress and energy reserve, workout minutes, Apple Health State of
Mind (valence, every feeling and what it was about), the good-day score, the
day ratings, your trackers and tags, weather and the almanac.

### Trackers: measure anything

- **Kinds**: a count (coffee), a 1–10 rating, yes/no, an amount with a unit,
  minutes, a time of day, a pick-one (lunch at home / takeout / skipped), a
  moment with an intensity, or a day tag. Ratings are always 1–10 and
  coloured low → high; there's no "higher is better" setting, because the
  data finds the direction.
- **Opinionated setup**: a name and a kind, with ideas that fill in the
  form. A tracker's type and scale are locked once it has data; a change
  makes a successor, so history never silently changes meaning (R12).
- **Every entry is kept**: an append-only event log is the source of truth.
  Undo leaves a tombstone, and every daily series can be rebuilt from it.
  Archiving a tracker or removing a day tag keeps its history in the
  analysis too.
- **Delete for good** when the entries themselves must go: a tracker's page
  (archived or not) and the day-tag list (*Edit list*, removed tags
  included) have a **Delete for good** step, and the daily log has one for
  a day's diary. It asks you to type the tracker's name or tick a box, then
  deletes the entries, earlier versions included, and blanks their events
  in the log (values, text, times and names), so nothing can rebuild them;
  the log only notes that something was purged. Their features and
  discoveries go too. Nightly backups made before keep them until they age
  out (14 days). Same from the CLI: `companion purge-tracker`, `purge-tag`,
  `purge-diary`.
- **History is editable**: a tracker's History lists every entry with
  **edit** (day, time, value) and **delete**. A fix is a new event next to
  the original, so nothing is overwritten. A rating, yes/no, pick-one or
  time can't be moved onto a day that already has one.
- **Log from anywhere**: each tracker has a **Connect** page with its own
  URL and a token that can log that tracker and nothing else, plus a
  **paste-ready prompt for the Shortcuts app's AI builder**. It builds a
  Shortcut named the way you'll say it ("Snap a stretching session"), so
  Siri, a HomePod, an NFC sticker or the Action button logs it and speaks
  the reply back. See *Logging from Shortcuts* below.
- **Import your history** from another tracking app: `companion import-days`
  brings in day-by-day tags, trackers and notes, never overwriting a day you
  logged here.

### Outside data

- **Weather and air quality** (opt-in): temperature, humidity, pressure and
  its change, rain, cloud, UV, wind, PM2.5 and AQI for your area, backfilled
  over your whole history from [Open-Meteo](https://open-meteo.com), with
  your location rounded to ~10 km first.
- **The almanac**, computed here with nothing fetched: day length, the moon,
  public holidays and days until the next one.

Both are analysed like everything else, so "rainy days go with shorter
sleep" can turn up, and so can its absence.

### On the phone

- **Installable app** (Add to Home Screen): full screen, opens instantly
  from a saved copy, and says how fresh it is ("Saved 9:42 · checking for
  updates…"). Signing out deletes the saved copies.
- Forms save **in place**: no reload, same scroll position, a double tap
  posts once.

### Also

- **Grafana dashboards** next to HealthLog's: *Sleep & Activity* (with a
  0–7 day shift and a gap correlation chart) and *All Metrics* (every
  metric, no dropdowns), in [`grafana/`](grafana/README.md).
- A **JSON API** for everything above, every route documented in
  [`docs/api.md`](docs/api.md) (R18).
- **Security**: password sign-in with lockout, CSRF on every form, a strict
  content security policy, hashed tokens with one scope each, and the web
  port on localhost only behind HTTPS.
- **Safe to run next to HealthLog**: read-only access to its tables through
  one read contract, checked at startup and nightly
  (`companion check-upstream`), and nothing that depends on its schema, so
  HealthLog upgrades stay its own business (R2, R3).

## Quick start

From nothing to the Companion running on your server, HealthLog included.
You need a machine with Docker and the compose plugin, an iPhone with
[Health Auto Export](https://www.healthyapps.dev/) (HAE), and about twenty
minutes. Run everything from the repository root.

**1. Get the code and write your `.env`.** HealthLog's settings and the
fork's go into one file:

```bash
git clone https://github.com/JHenzi/healthlog-ml.git && cd healthlog-ml
cp .env.example .env && cat companion/.env.example >> .env
```

Fill in the required values. These one-liners do the passwords; set `TZ`
yourself (e.g. `America/New_York`):

```bash
for v in POSTGRES_PASSWORD INGEST_SECRET COMPANION_DB_PASSWORD GRAFANA_ADMIN_PASSWORD GRAFANA_RO_PASSWORD; do
  sed -i "s|^$v=$|$v=$(openssl rand -hex 24)|" .env
done
sed -i "s|^TZ=$|TZ=America/New_York|" .env      # your zone
grep -E '^(POSTGRES_PASSWORD|INGEST_SECRET|COMPANION_DB_PASSWORD|GRAFANA_ADMIN_PASSWORD|GRAFANA_RO_PASSWORD|TZ)=' .env
```

Every optional setting (weather, reminders, ports) is a commented line in
`.env`, with what it does. The table below lists them too.

**2. Start the database and create the two read-only roles.** The
Companion's role and Grafana's can read HealthLog's tables and write
nothing there. Both scripts are safe to re-run:

```bash
COMPOSE="docker compose -f docker-compose.yml -f compose.local.yml -f compose.companion.yml"
$COMPOSE up -d healthlog-db && sleep 10
set -a; . ./.env; set +a
docker exec -i healthlog-db psql -q -U healthlog -d healthlog -v ON_ERROR_STOP=1 \
  -v companion_password="$COMPANION_DB_PASSWORD" < companion/bootstrap/bootstrap.sql
docker exec -i healthlog-db psql -q -U healthlog -d healthlog -v ON_ERROR_STOP=1 \
  -v grafana_ro_password="$GRAFANA_RO_PASSWORD" < companion/bootstrap/grafana_ro.sql
```

**3. Start everything:**

```bash
$COMPOSE up -d --build
```

That's HealthLog (ingest and its nightly analysis), Grafana with the
dashboards provisioned, the Companion's web app and jobs, and the
collector. Nothing that holds health data can reach the internet; the
`*-edge` containers publish the ports. Prove it:

```bash
sh companion/scripts/check_egress.sh          # "ok … has no route out" for every container
curl -fsS http://localhost:8000/api/health   # HealthLog: {"status":"ok",…}
docker exec healthlog-companion companion check-upstream
```

**4. Set your password and put HTTPS in front.** Sign-in needs HTTPS (see
[HTTPS](#https-required)). With Tailscale:

```bash
docker exec -it healthlog-companion companion set-password
tailscale serve --bg --https=8443 http://127.0.0.1:8020
```

Then open `https://<host>.<tailnet>.ts.net:8443`, and on the iPhone
**Share → Add to Home Screen**.

**5. Send your Health data.** HAE posts to HealthLog's ingest endpoint
(port 8000), which needs its own TLS reverse proxy if the phone reaches it
over the internet. Do the one-time history import first, then add the
automations. HealthLog's README has the steps and the exact HAE settings:
[bulk backfill](../README.md#bulk-backfill-full-history), then
[sending data from your iPhone](../README.md#sending-data-from-your-iphone)
(Health Metrics, Workouts, and State of Mind for the mood series; see
[Data the Companion needs](#data-the-companion-needs-from-health-auto-export)).
The header value is your `INGEST_SECRET`.

**6. Use it.** The Companion rebuilds its series within 15 minutes of new
data and analyses every night at 04:15 (or **Run it now** on Discovery).
Rate your days on the Overview, make a few trackers, and give it time: the
first discoveries need about 21 days of a series, and links spread over days
need 56.

Grafana is on port 3001 (user `admin`, your `GRAFANA_ADMIN_PASSWORD`).
Updating later: `git pull`, then step 3 again.

## Settings (environment)

All of them are in [`.env.example`](.env.example), commented, to append to
the root `.env` (Quick start, step 1).

| Variable | Default | Meaning |
|---|---|---|
| `COMPANION_DB_PASSWORD` | *(required)* | password of the `companion` database role |
| `GRAFANA_ADMIN_PASSWORD`, `GRAFANA_RO_PASSWORD` | *(required)* | Grafana's admin password, and the password of its read-only database role `grafana_ro` |
| `TZ` | *(required)* | your IANA time zone, e.g. `America/New_York` |
| `DAY_BOUNDARY` | `04:00` | local time at which one day ends and the next begins, so late nights count as the evening before |
| `COMPANION_PORT` | `8020` | host port for the web app |
| `COMPANION_BIND` | `127.0.0.1` | host address the port is published on. Keep it on localhost; set it to another address only if a reverse proxy on a different machine must reach it directly |
| `COMPANION_COOKIE_SECURE` | `true` | send the session cookie over HTTPS only; leave on in production |
| `TRUSTED_PROXIES` | private ranges | same meaning as HealthLog's: which peers may set `X-Forwarded-For` |
| `WEATHER_LATITUDE`, `WEATHER_LONGITUDE` | *(off)* | your home area, for weather. The collector rounds both to 0.1° (~10 km) before anything is sent. Leave unset to keep weather off |
| `WEATHER_SINCE` | 92 days ago | first day of the automatic backfill, e.g. `2026-07-15` (your first HealthLog day) |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | *(off)* | reminders: the key pair from `companion push keys`. The private key is a secret |
| `VAPID_SUBJECT` | `https://github.com/JHenzi/healthlog-ml` | a contact the push services may use (a `mailto:` or `https:` URL; Apple refuses one at `localhost`) |
| `PUSH_ENABLED` | `false` | lets the courier deliver reminders; set `true` together with the keys |
| `HOLIDAYS_COUNTRY` | from `TZ` | public holidays for the almanac: `US`, `CA`, `GB` or `DE`, or `none`. A US, Canadian, UK or German time zone picks its country |

`SESSION_DAYS` (30), `LOGIN_MAX_FAILURES` (5) and `LOGIN_LOCKOUT_MINUTES` (15)
can also be set on the containers.

## HTTPS (required)

Sign-in needs HTTPS: the session cookie is `Secure`, and the installable web
app (from M4) needs a secure context. The Companion serves plain HTTP and
leaves TLS to whatever sits in front of it. It contains no code for any
particular proxy.

**Tailscale Serve**: on the Docker host,

```bash
tailscale serve --bg --https=8443 http://127.0.0.1:8020
```

Then open `https://<host>.<tailnet>.ts.net:8443` from any device on your
tailnet. Nothing is exposed to the internet. nginx or Caddy work the same way:
proxy to `127.0.0.1:8020` and set `X-Forwarded-For`.

## Securing it

The Companion holds your health data and diary, so it starts locked down:

- **No data without a password.** Until `companion set-password` has run,
  the sign-in page only says how to set one. Passwords have at least 12
  characters and are stored as argon2 hashes. After 5 failed attempts,
  sign-in locks for 15 minutes, and the lock survives restarts.
- **Sessions:** the cookie is `Secure`, `HttpOnly` and `SameSite=Strict`, and
  every form carries a CSRF token. Setting the password again ends every
  session.
- **API tokens** are random, stored only as hashes, scoped, and revocable
  one at a time ([API tokens](#api-tokens)).
- **Nothing leaves the machine:** the web app is published on `127.0.0.1`
  only. Everything that holds health data sits on an internal Docker network
  with no route out; `companion/scripts/check_egress.sh` proves it on every
  deploy. Nothing sends telemetry.

That's enough on a tailnet you use alone. The checklist below hardens the
rest, roughly in order of how much it matters.

1. **Use a long password** from a password manager or a passphrase. You
   type it rarely: a session lasts `SESSION_DAYS` (30).
2. **Keep it off the internet.** Use `tailscale serve`, never
   `tailscale funnel` (funnel publishes it to everyone). Leave
   `COMPANION_BIND=127.0.0.1`. If you use nginx or Caddy instead, don't open
   their port on your router.
3. **Limit who on your tailnet can reach it.** By default every device on a
   tailnet can reach every other device. If you share the tailnet (family,
   work), add a rule in the Tailscale admin console (*Access controls*) so
   only your own devices reach the host's HTTPS port. For example:
   ```json
   "grants": [
     {"src": ["you@example.com"], "dst": ["tag:healthlog"], "ip": ["tcp:8443"]}
   ]
   ```
   (Tag the server `tag:healthlog`; keep your other rules as they are.)
4. **Mind HealthLog's own ports.** HealthLog's ingest (`8000`) and Grafana
   (`3001`) are published on every interface, so the phone can reach them.
   Ingest needs its API key and Grafana its admin password, but both are
   open to your whole LAN. **Docker-published ports bypass `ufw` and most
   host firewalls**, so a firewall rule won't close them. To narrow them,
   publish them on the Tailscale address only (in `compose.local.yml`, e.g.
   `"100.x.y.z:8000:8000"`), or on `127.0.0.1` behind `tailscale serve` like
   the Companion.
5. **Give each Shortcut the smallest token.** Use `log:<tracker>` for a
   one-tracker Shortcut and `read` for anything that only reads. Use one
   token per device, so a lost phone costs one revoke.
6. **Lost or shared device:** run `companion set-password` (it ends every
   session) and revoke that device's tokens on the Connect page. On a shared
   computer, lower `SESSION_DAYS`. `LOGIN_MAX_FAILURES` and
   `LOGIN_LOCKOUT_MINUTES` tune the lockout.
7. **Protect the backups:** they hold everything. `deploy.sh` writes plain
   database dumps to `BACKUP_DIR` (default `/mnt/backup/healthlog`). Keep
   that folder readable by you only (`chmod 700`), on an encrypted disk. Any
   copy that leaves the machine should be encrypted first (restic, borg or
   age).
8. **Keep secrets in `.env`,** never in YAML or the repo, and make it
   readable by you only (`chmod 600 .env`).
9. **Stay updated.** Dependabot proposes dependency and base-image updates;
   redeploy after merging them.

*Not built yet:* signing in through your Tailscale identity in place of the
password. It's planned as an option, with the password staying the default
([`docs/next-steps.md`](docs/next-steps.md) §4.0 item 20).

## On your iPhone

Open the Companion in Safari, tap **Share → Add to Home Screen**, then open
it from the Home Screen and sign in once. It then runs full screen, with no
Safari toolbar, and the section tabs sit in the header.

- **Pages open at once.** The phone keeps a saved copy of each page and
  shows it straight away. Until the fresh one arrives, a note at the bottom
  says *Saved 9:42 · checking for updates…*. The page then swaps itself in,
  or offers *Newer numbers ready · tap to show* if you're scrolling or typing.
- **Right after you log something**, pages come from the server, so you see
  your entry.
- **Signing out deletes the saved copies.** So does an expired session.

## Logging from Shortcuts, NFC tags and scripts

**Every API route, with its token scope, body and reply, is in
[`docs/api.md`](docs/api.md)** (rule R18). In short:

Every tracker has its own endpoint, `POST /api/log/<key>`. Its **Connect**
page creates a token that can log only that tracker, so a leaked coffee
token can log coffee and nothing else.

**The easy way:** copy the **Build the Shortcut with a prompt** box from the
Connect page into the Shortcuts app's AI builder. Start every Shortcut's
name with **"Snap a"**: Siri keeps "log a" (Calendar), "record", "add" and
"play" for its own apps. Behind `tailscale serve`, the URL on that page is
`https://`, as it must be.

```bash
curl -X POST -H "Authorization: Bearer hlc_…" -H "Content-Type: application/json" \
  -d '{"value": 2}' https://<host>:8443/api/log/coffee
# {"tracker": "coffee", "value": 2.0, "day": "2026-10-17", "created": true, "message": "Logged Coffee at 07:10", …}
```

- `value` is per type and optional for counts and amounts (1), yes/no
  (yes), moments and time-of-day trackers.
- Entries are stamped when they arrive. Send `time` (ISO 8601 with an
  offset) only to back-date one; more than 5 minutes in the future is
  refused.
- `client_id` (a UUID) makes a retry safe: the same id twice logs once.
- A Shortcut can speak the reply's `message`, so a misheard entry is caught
  right away.
- `GET /api/trackers` (a `read` token) lists trackers.
- `POST /api/log/day_rating` logs tonight's day rating without any setup. The
  next-morning look back is about the day before, so it's logged on the pages.
- `POST /api/log/day_tags/tag` with `{"tag": "Travel"}` tags today with one
  of your day tags (scope `log:day_tags` or `all`; `"on": false` takes it
  off, `"day"` picks an earlier day). Only tags already on your list; an
  unknown one is refused, not created. Repeating it changes nothing.
- `DELETE /api/entries/<client_id>` (scope `all`) removes an entry.

**Missing is not zero.** An unlogged count or yes/no tracker counts as 0
only on a day you logged anything on (a rating, a tag, the diary, any tracker), from the tracker's own first entry on, or every day for a tracker you mark "I log this every
time". (Days marked reviewed with the old Capture button still count.) On other days it stays unknown, so a forgotten entry never
looks like "none" to the analysis.

## API tokens

Shortcuts can't do interactive sign-in, so they use tokens. Each token has
one scope: `all`, `read`, or `log:<tracker_key>` (logs a single tracker only,
from M4). Tokens are shown once and stored hashed.

```bash
docker exec healthlog-companion companion token create "iPhone" --scope read
docker exec healthlog-companion companion token list
docker exec healthlog-companion companion token revoke 3

curl -H "Authorization: Bearer hlc_…" https://<host>:8443/api/today
```

## CLI

| Command | What it does |
|---|---|
| `companion check-upstream` | verify every HealthLog table and column we read; exit 1 on a problem |
| `companion migrate` | apply the Companion's migrations (schema `companion`) |
| `companion set-password [--stdin]` | set the operator password (signs out all sessions) |
| `companion token create NAME --scope …` / `list` / `revoke ID` | manage API tokens |
| `companion push keys` | print a new VAPID key pair for `.env` (reminders) |
| `companion purge-tracker KEY [--yes]` | delete a tracker, its earlier versions and all their entries for good, the event log included (risks.md E5). A dry run that shows the counts unless `--yes` |
| `companion purge-tag TAG [--yes]` | delete a day tag and every day it was picked for good, and take it off the list (also a tag already removed). Dry run unless `--yes` |
| `companion purge-diary YYYY-MM-DD [--yes]` | delete a day's diary and every earlier version of its text for good. Dry run unless `--yes` |
| `companion import-days [--apply]` | bring in another app's day-by-day tags, trackers and notes from JSON on stdin (format: `app/importer.py`). A dry run unless `--apply`; repeatable, and a day you logged here keeps your entry |
| `companion refresh` | seed metric settings from HealthLog, copy new State of Mind entries, load the weather file, rebuild the daily feature table, run the insight engine (also nightly at 04:15, every 15 minutes when HealthLog has received new data, and *Run it now* on Discovery) |
| `companion web` | migrate, then serve on port 8000 (the `companion-web` service) |
| `companion jobs` | run the scheduler (the `companion-jobs` service) |

## Reminders (optional)

A nudge at 10:00 to look back on yesterday, at 13:00 to log your mood, and at
19:00 to rate today (change the times, or turn one off, on the **Reminders**
page, linked from *Your day*). A reminder whose question you've already
answered isn't sent.

**Worth noticing** (11:00) is different: it's sent only when a pinned series
or anything else has clearly changed and you haven't been told about that
change in the last 7 days, and never more than twice in 7 days. It names the
change ("Sleep (total): Last 2 weeks 5 h 47 min, down 42 min on your usual.")
and opens the Overview's card. It carries a health figure, so it shows on the
lock screen unless iOS hides previews; it's encrypted for your phone like
every reminder. Turn it off on the Reminders page if you'd rather look
yourself.

**Sleep debt** has its own timing: 2½ hours before tonight's lights-out
time when you're over your line (see *Sleep debt*), and a morning note once
you're back under it. Turn it off, or change its fallback time, on the
`/sleep-debt` page.

The mood reminder opens the **Mood** page: an **Open Health** button and the
steps to log a *State of Mind* (Health → Browse → Mental Wellbeing → State of
Mind, or Mindfulness on the Watch), plus when the last mood reached the
Companion. Mood is logged in Apple Health, not here, so it arrives through
Health Auto Export: a day is "answered" once one of that day's moods has
arrived, and with no State of Mind automation in HAE the reminder comes
anyway.

1. Make a key pair and add it to `.env`, with `PUSH_ENABLED=true`:
   ```bash
   docker exec healthlog-companion companion push keys
   ```
2. Redeploy: `companion/scripts/deploy.sh companion`.
3. On the iPhone, open the **installed** Companion (Home Screen, see *On
   your iPhone*; iOS 16.4 or later), go to **Reminders**, tap **Turn on
   reminders** and allow notifications. **Send a test** checks the whole path.

Reminders reach the phone through its push service (Apple's), so they work
away from home and don't need the phone on your tailnet. The server needs
outbound internet for the courier. Each reminder is encrypted for your phone
before it leaves the Companion (privacy.md).

## Weather (optional)

Weather and air quality for your area come from [Open-Meteo](https://open-meteo.com)
(no account or key). Set `WEATHER_LATITUDE` and `WEATHER_LONGITUDE` in `.env`
and `WEATHER_SINCE` to your first HealthLog day, then restart. The
`companion-collector` container backfills every hour since then on its first
start and refreshes the last ten days each night at 03:40, before the
Companion's 04:15 refresh. To backfill by hand (any range, safe to repeat):

```bash
docker exec healthlog-companion-collector collector backfill --since 2026-07-15
docker exec healthlog-companion companion refresh
```

`collector once` refreshes the recent days now. What is sent and why it's
safe: [`docs/privacy.md`](docs/privacy.md).

## The almanac

Worked out on the server from the date, with nothing fetched: the moon,
public holidays and days until the next one (by `HOLIDAYS_COUNTRY`, or your
time zone's country), plus day length when `WEATHER_LATITUDE` is set (the
latitude alone, rounded to 0.1°). Analysed like every other series.

## Data the Companion needs from Health Auto Export

The Companion reads what HealthLog stores, so each kind of data needs its own
HAE automation feeding HealthLog (see HealthLog's README):

- **Health Metrics** (sleep *summarized*): the basis of almost everything.
- **Workouts**: for the workout-minutes series.
- **State of Mind**: for the mood series, from the table HealthLog parses it
  into.

## Development

Next steps, machine setup and the work queue: [`docs/next-steps.md`](docs/next-steps.md).

With only Docker on the host, from the repository root:

```bash
companion/scripts/test.sh            # ruff + every suite against a throwaway TimescaleDB
```

Or in `companion/` with a virtualenv:

```bash
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
COMPANION_TEST_ADMIN_URL=postgresql+psycopg://healthlog:healthlog@127.0.0.1:5432/companion_test python -m pytest -q
```

The suite needs a TimescaleDB superuser URL whose database name ends in
`_test`. It refuses anything else, because it resets the schema. It runs
HealthLog's own migrations (from `../backend`, or `UPSTREAM_BACKEND_DIR`), then
our bootstrap and migrations, so the contract and permission tests run
against the real upstream schema. Suites: `unit`, `integration`, `contract`,
`security`, `privacy` and `stats` (the engine's validation suite, 20 seeds)
run on every push. The nightly CI job repeats them against upstream's `dev`
branch as an early warning, with `STATS_SEEDS=200`.
