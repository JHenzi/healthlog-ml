# Next steps: picking this up again

A handoff note: where things stand, what you need to do (no code), how to
set up a machine to work on it, and the work queue in order. Strategy is in
[`roadmap.md`](roadmap.md), the milestone checklist in [`plan.md`](plan.md),
risks in [`risks.md`](risks.md), rules in [`../CLAUDE.md`](../CLAUDE.md).

*Last updated 2026-12-17.*

> **Back from the vacation pause on 2026-10-29.** The notes from the road are in
> [#45](https://github.com/JHenzi/healthlog-ml/issues/45) (`gh issue view 45 --comments`); what's
> still open from them is in §4.1 and §4.5.

## 1. Where things stand

| Piece | State |
|---|---|
| Fork `main` (`JHenzi/healthlog-ml`) | upstream `dev` as of #127 (synced 2026-10-29) + the Companion through reminders, the installable app and in-place forms (fork PRs #1–#50, CI green) |
| Upstream PRs | all ours merged: #104, #105, #108, #111 (State of Mind), #113, #117 (caffeine, HRV RMSSD), #118 (heart rate notifications, ECG), #126 (Outdoor/Indoor Cycling names). His #116 (symptoms, medications), #119 (German symptom names) #120 (telemetry off), #122 (workout `source` as an object, by marciotoze) and #127 (`rederive-workout-types`) are in too |
| Live HealthLog | `healthlog-local:f7485ce` (upstream synced to #154), built from the fork (`deploy.sh healthlog build`), schema `0027_timescaledb_telemetry_off`, on TimescaleDB 2.32.1 / PostgreSQL 16.16 (since 2026-12-19) |
| Live Companion | `healthlog-companion` (web, `127.0.0.1:8020`) and `healthlog-companion-jobs` (04:10 contract check, 04:15 refresh + analysis, and the same refresh within 15 min of new HealthLog data) |
| Companion DB | schema `companion`; role `companion` read-only on HealthLog; password in `.env` as `COMPANION_DB_PASSWORD` |
| Data | 106 daily series since 2026-07-15, weather (Cincinnati, since 2026-07-15) and the almanac included; sleep since 2026-09-24 (that is all Apple Health has); 3 heart rate notifications, 6 ECGs; 0 symptoms, 0 medications; workouts since 2026-10-28 (an HAE Workouts automation with workout metrics and route data on) |
| Insights | engine live and validated; 0 findings yet: 3,459 tests over 51 of 105 series on 2026-10-20 (R17 tests everything both ways). Sleep reaches 56 days (spread-over-days) in mid-November |
| Trends and signals | built 2026-11-25 (roadmap B20): *Worth noticing* on the Overview (pins: sleep, exercise, steps, resting heart rate by default), the **Trends** page, *Pin to Overview* on each metric, an 11:00 push only when something new clearly changes |
| Sleep debt | built 2026-12-10 (roadmap B21, [`sleep-debt.md`](sleep-debt.md)): Overview card, `/sleep-debt`, evening and paid-back pushes, `GET /api/sleep-debt`. With sleep since 2026-09-24 it has its 28 nights; open owner decisions in the doc's §11 |
| Good-day score | live since 2026-10-20 (Overview card, `/good-days`); scored days need two of active, sleep, water and mood, so they grow with sleep and mood |

## 2. Your to-dos (no code)

In order of how much they unblock:

1. **Set the Companion password**
   ```bash
   docker exec -it healthlog-companion companion set-password
   ```
2. **Put HTTPS in front.** Sign-in needs it, because the session cookie is
   `Secure`. Tailscale is the simplest (untested here):
   ```bash
   tailscale serve --bg --https=8443 http://127.0.0.1:8020
   ```
   Then open `https://<host>.<tailnet>.ts.net:8443` on the phone.
3. **Sleep history: nothing to re-import.** Apple Health has no sleep before
   2026-09-24, and every night since is already stored. Sleep reaches the
   56 days the spread-over-days analysis needs in mid-November. To import any
   other manual export, drop it in `config/import/` and name the file:
   ```bash
   docker exec healthlog-healthlog-1 healthlog backfill /config/import/<file>.json
   docker exec healthlog-companion companion refresh
   ```
4. ~~**Turn on weather.**~~ Done (Cincinnati, since 2026-07-15). For reference: add your area to `.env` (it's rounded to ~10 km
   before anything is sent; `WEATHER_SINCE` is your first HealthLog day):
   ```bash
   WEATHER_LATITUDE=40.7
   WEATHER_LONGITUDE=-74.0
   WEATHER_SINCE=2026-07-15
   ```
   Then `companion/scripts/deploy.sh companion`. The collector backfills on
   its first start; `docker exec healthlog-companion-collector collector
   backfill --since 2026-07-15` repeats it by hand.
5. **Add two HAE automations** (REST API, same URL and secret as the Health
   Metrics one):
   - ~~**Workouts**~~: done 2026-10-28, with workout metrics and route data on.
   - **State of Mind**: today mood only arrives with manual exports. The
     last one landed on Oct 16. **Matters more since 2026-11-13**: the new
     13:00 mood reminder counts the day as answered only once a mood has
     arrived, and the Mood page shows when the last one did.
6. **Rate each day** on the Overview: "How was today?" in the evening and
   the look back the next morning (built in since 2026-10-21, nothing to
   create). It is what the personal good-day weights will learn from (60–90
   days). Then **create a few trackers** at `/trackers` (coffee,
   productivity, whatever you're curious about), pin them for one-tap
   logging, and do the evening review at `/review`. Self-tracked data only
   starts counting once it exists.
7. **Optional, HealthLog recompute after the time-zone change** (plan M0,
   unverified):
   ```bash
   docker exec healthlog-healthlog-1 healthlog analyze
   docker exec healthlog-healthlog-1 healthlog rederive-stress
   docker exec healthlog-healthlog-1 healthlog rederive-body-battery
   docker exec healthlog-companion companion refresh
   ```

## 3. Setting up a machine to work on it

### Dependencies

| Tool | Why | Install (Debian) | Status on the server |
|---|---|---|---|
| Docker + compose plugin | runs everything, including the tests | `apt install docker.io docker-compose-plugin` | installed |
| git, with `origin` = the fork and `upstream` = `anym001/healthlog` | syncing and PRs | `git remote add upstream https://github.com/anym001/healthlog.git` | set up |
| GitHub CLI `gh`, logged in as `JHenzi` | PRs, CI status | `apt install gh` then `gh auth login` | installed (it went missing once, reinstalled 2026-10-17) |
| *optional:* `python3.13-venv` | run tests without Docker | `sudo apt install python3.13-venv` | **not installed** (use the Docker runner below) |

Python packages are pinned in `companion/requirements*.txt`: FastAPI,
SQLAlchemy, Alembic, psycopg, argon2-cffi, numpy, pandas, scipy, ruff and
pytest. Nothing needs installing on the host: the image and the test runner
install them inside containers. With a venv instead:

```bash
cd companion && python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
```

### Tests and lint

```bash
companion/scripts/test.sh                     # ruff + all suites, ~35 s
companion/scripts/test.sh tests/unit -x       # extra args go to pytest
STATS_SEEDS=200 companion/scripts/test.sh tests/stats   # the engine's validation suite at full strength
sh companion/scripts/check_paths.sh upstream/dev       # R1: only our paths changed
```

`test.sh` starts or reuses a throwaway TimescaleDB, `healthlog-testdb` on
127.0.0.1:55432. **Never point the suite at the live database**: it migrates
schemas down and up. `conftest.py` refuses any database name not ending in
`_test`. The suite runs HealthLog's own migrations from `backend/`, so the
contract tests check against the real upstream schema.

### Deploying a change

```bash
companion/scripts/deploy.sh companion
```

It takes a fresh backup, rebuilds and restarts both Companion containers
(`companion-web` applies new migrations when it starts), then runs the
contract check and a refresh. HealthLog upgrades, rehearsals and rollback:
[`upgrading.md`](upgrading.md).

### Working agreement

- **Branches and PRs:** a branch per slice (`feature/companion-…`), PR into
  the fork's `main` with auto-merge on (`gh pr merge --auto --merge`):
  GitHub merges it once CI is green and deletes the branch. `main` is
  protected: the required checks are `companion: check paths`,
  `companion: tests`, `companion: image` and upstream's `lint-backend`,
  `test`, `smoke` (set 2026-10-30). A Markdown-only change skips the
  Companion tests and image build (skipped counts as passed); the path
  check and upstream's three jobs still run. Deploy after the merge; for a UI
  change, deploy the working tree first so it can be looked at live.
  Upstream work branches from `upstream/dev` and gets a PR there.
- **Docs:** updated in the same PR. When a milestone moves, update `plan.md`
  (checkboxes + a **Status** line), `roadmap.md`, and this file.
- **Syncing upstream:** merge `upstream/dev` on a branch, rehearse, PR,
  deploy with `deploy.sh healthlog build`; the steps are in
  [`upgrading.md`](upgrading.md), *Folding in upstream changes*.

## 4. Work queue

### 4.0 Ranked queue (do in this order)

Everything below §4.0 merged into one list on 2026-12-17, ranked roughly by
WSJF: value ÷ size, with the thumb on the scale for correctness fixes,
staying in sync with upstream, and security for people who install this.
Value 1–10, size 1 (an hour) to 8 (several sessions); the scores are quick
guesses, not measurements. The detail for each item stays in §4.1–4.5. The
outside review in `Discovery engine fixes.md` is fully worked through (D3a–c,
roadmap.md; D3d is item 14), so that file can leave the repo root.

**Wave 1: get in sync, make parallel work safe, quick wins**

| # | Item | V | S | Why here |
|---|---|---|---|---|
| 1 | ~~**Sync `upstream/dev`**~~ **done 2026-12-18** (fork PR #90: clean merge, no migrations, HealthLog image on Python 3.15; rehearsal on the 12-18 backup: rows unchanged, contract ok). Was: (26 commits since #138: Grafana 13.3.2, Python deps, CI, README, and our own #148/#149 back). Merge branch, R1 path check, `deploy.sh healthlog build` | 8 | 2 | Everything upstream-facing (8, 9) branches from an up-to-date base; small diff now, bigger every week |
| 2 | ~~**TimescaleDB 2.31 → 2.32.1**~~ **done 2026-12-19** (move and rollback rehearsed, live in about two minutes; PostgreSQL 16.16). Was: (upstream #145) via `deploy.sh database`, rehearsed with rollback | 5 | 2 | Comes in with item 1; done once with the known-good procedure from 2026-11-18 |
| 3 | **Parallel-safe tests:** `TEST_DB` override in `scripts/test.sh` (default `companion_test`), so two worktrees can test at once on the same `healthlog-testdb` | 4 | 1 | Needed before a second agent works alongside (see *Working in parallel* below) |
| 4 | ~~**Hardening guide**~~ **done 2026-12-19**: README *Securing it* (defaults, then a 9-step checklist: tailnet grants, HealthLog's 0.0.0.0 ports and Docker bypassing ufw, token scopes, lost device, backups). Was: for people who install this: README *Securing it* (next to *HTTPS (required)*): the password is already mandatory (no data until `set-password`), HTTPS via `tailscale serve`, keep `127.0.0.1` binds, Tailscale ACLs/grants limiting which devices reach the port, token scopes, lockout settings, `SESSION_DAYS`, backups | 6 | 1 | Secure by default today, but undocumented; cheap |
| 5 | ~~**Zero-baseline changes never reported**~~ **done 2026-12-18**: yes/no and from-zero changes sized and floored in days (Cliff's δ ≥ 0.33, a third of the window's days); constant windows no longer skipped (analysis-engine.md, *Changes in days*). Was: (§4.5: `engine._changes`, `pct = 0`): a floor in day counts for yes/no series, with a stats test (R8) | 7 | 2 | A correctness bug in what Discovery reports: thumb on the scale |
| 6 | ~~**Day rating next to the score on `/good-days`**~~ **done 2026-12-19**: a Rating column beside each score in the grid (blank when unrated), and from 21 days with both a rank correlation of score vs rating with its *n* and strength. Was: (does the score agree with how the day felt?) | 5 | 1 | Ratings exist since 10-21; one template change |
| 7 | ~~**Day tags over the API**~~ **done 2026-12-19**: `POST /api/log/day_tags/tag` (scope `log:day_tags` or `all`; picks or unpicks a listed tag, today by default, `client_id`-safe, spoken `message`); `GET /api/trackers` lists the tags. Was: (`POST /api/log/day_tags/...`, docs/api.md R18) | 4 | 1 | Lets the Shortcut log tags too |
| 8 | ~~**Upstream issue**~~ **done 2026-12-19**: anym001/healthlog#157, asked as a question (28 overlapping same-source pairs of 113 since Default; his `sleep_nightly` copes, raw sums don't). Was: **catch-up syncs store a night twice** in `sleep_sessions` (§4.5), with synthetic examples | 5 | 1 | Their own sleep analysis sees it; an issue, not code |
| 9 | ~~**Upstream PR**~~ **done 2026-12-19**: anym001/healthlog#156 curates `alcohol_consumption` and `underwater_temperature` (a daily *sum* of temperatures; now avg). Water and mindful minutes were already curated. Was: **A2 registry entries** (alcohol, water, mindful minutes), from fresh `upstream/dev` | 4 | 2 | Long open; after item 1 |
| 10 | ~~**Repo root tidy:**~~ **done 2026-12-19** (moved to the private folder; agent worktrees ignored). Was: delete or ignore `healthlog-ml-favicon-AIgenerated.jpg`; move `Discovery engine fixes.md` to the git-ignored private folder | 2 | 1 | Five minutes |

**Wave 2: correctness and privacy, then capture**

| # | Item | V | S | Notes |
|---|---|---|---|---|
| 11 | ~~**Purge a tracker or tag**~~ **done 2026-12-19**: `app/purge.py` redacts the entries' events in place (op `redacted`, empty payload) plus one nameless `purge` event, and drops every derived row (observations, tracker and earlier versions, features, insights, settings, log-only tokens); *Delete for good* on the tracker page (typed name), the tag list (removed tags too) and a day's diary; `companion purge-tracker` / `purge-tag` / `purge-diary`; migration 0011. Was: (M11, redaction like the diary purge) | 5 | 2 | Privacy promise; thumb |
| 12 | ~~**Sleep need: rebound rule on live nights**~~ **done 2026-12-19**: no measurable rebound on live nights; the rule adds 4 min on average (10 at most), and in a no-rebound world it corrects slightly rather than inflating. A data-driven gate matched it without beating it, so rule kept (sleep-debt.md §4.1, §11 item 5). Was: (§4.5) | 5 | 2 | Measure with and without, then decide |
| 13 | **Sunday "How was last week?"** reminder (B16) | 5 | 2 | Feeds the learned good-day weights |
| 14 | **Hours worn as a series** (D3d, never a fixed covariate, R17) | 5 | 2 | Answers the wear-time questions from the review |
| 15 | **Mood from `public.state_of_mind`** (contract entry + equality check) | 4 | 2 | Drops our own raw parse |
| 16 | **Spans** (vacation, sick, travel) | 6 | 3 | Engine excludes span days by default |
| 17 | **Timing piece 2** (`after_wake_min` / `before_bed_min`, B19) | 6 | 3 | |
| 18 | **"Worth noting" driven by findings** | 6 | 3 | |
| 19 | **README screenshots** (synthetic data, §4.5) | 4 | 2 | |
| 20 | **Optional sign-in through Tailscale identity** (`AUTH_MODE=tailscale`: trust `Tailscale-User-Login` from `TRUSTED_PROXIES` only, allowlist of logins, password stays the default). Threat model first: anything that can reach the edge port locally could forge the header | 4 | 3 | Convenience, not hardening; item 4 is the hardening |
| 21 | **Offline queue** in the web app (`client_id` retries are already safe) | 5 | 3 | |

**Wave 3: bigger pieces** (in order): multivariate signals + Sunday summary
push (B20, V5 S3); edit over the API, `PATCH /api/entries/{id}` (V3 S2);
features from HealthLog's ECG / heart-rate-notification / symptom tables (V4
S3); Explore page with the sleep overlay (V7 S5); timing piece 3 (V5 S5); M6
within-day responses (V6 S5); M7 personal weights and next-day prediction
(V8 S8, once ~90 rated days, around mid-January).

**Parked:** weather along the route (privacy debate first), compare with
others (M12), Settings and Experiments pages, B15 on Grafana (no more work
on our dashboards, upstream #121 decision), almanac regions.

**Yours (no code):** HAE State of Mind automation (§2.5), the Track Shortcut
on the phone (§4.3), the midday "Day so far" tracker (roadmap D3).

#### Working in parallel

One person deploys; agents only build and test. The rules that keep two
sessions from colliding:

- **One slice, one branch, one worktree.** A second agent works in a git
  worktree (`isolation: worktree`) on its own `feature/companion-*` branch,
  never in the main checkout.
- **Its own test database:** `TEST_DB=companion_<slice>_test
  companion/scripts/test.sh` (item 3). The suite resets schemas, so two
  sessions on one database break each other.
- **Never deploy, never touch live:** no `deploy.sh`, no `docker exec` on
  `healthlog-*` containers. The agent stops at green tests and a pushed
  branch; the main session deploys it, checks it live, and opens the PR.
- **Pick slices that don't overlap:** upstream sync touches root files and
  the live stack, so it runs alone in the main session. Companion-only
  slices with separate files (e.g. 5 in `analysis/`, 6–7 in web/API) can run
  beside each other.
- **Merge in order, rebase the rest:** after each merge, the other branch
  rebases on `origin/main` and re-runs its tests before its PR.

### 4.1 Upstream (track A)

Follow upstream: merge his `dev` about monthly, or sooner for something we
need ([`upgrading.md`](upgrading.md), *Folding in upstream changes*).

- **Synced 2026-12-18** up to upstream #154 (merge of `upstream/dev`
  8a8db8e). Nothing waiting. TimescaleDB 2.32.1 (#145) is in his compose
  file; live moved to it on 2026-12-19. His new
  `image-freshness.yml` is manual-dispatch only and publishes his images, so
  it does nothing here.

- **Read API v1 (A6):** offered by the maintainer, requirements on #107. He
  mentions it again on #116 ("once that exists"). Not scheduled.
- **A2 registry entries:** alcohol and underwater temperature offered as
  #156 (2026-12-19); water and mindful minutes were already curated.
- **Sanitised fixtures he asked for (#118):** a German-locale ECG export
  (classification text is probably localised) and any heart rate
  notification other than `low_heart_rate_notification`. Only when one turns
  up in a real export.
- ~~**Workout names (#126)**~~: merged 2026-10-29, synced into the fork the
  same day. He keeps the hand-kept map, no fallback to Apple's label (a
  slugged label would split series when the phone language changes);
  `healthlog audit` lists unmapped names under "Unmapped workouts". His #127
  adds `healthlog rederive-workout-types`, run once after the deploy so the
  first two rides stop showing as "Other" in Grafana. The two lines in our
  `config/config.yaml` (`workouts.type_map`) are now redundant and harmless.
- **Medications:** his #116 keys doses on `(medication, dose_time)`. Nothing
  to do until we log any.

### 4.2 M3: weather (built 2026-10-20; waits on your location, §2)

- ~~**Day length and public holidays**~~: done 2026-10-20 as the almanac
  (`app/almanac.py`), with the moon and days until the next holiday (R17: no run-up window).
- **Weather along the workout route** (roadmap B14, plan M13): planned,
  with the privacy trade-off to debate first.
- **Weather on the Metrics pages** gets the same glance treatment as the
  rest once that lands (§4.3b).

### 4.3 M4 part 2: capture on the phone

- **Track Shortcut:** the generic Shortcut, built by hand on the iPhone (it
  can't be generated). It gets the list from `GET /api/trackers` (a `read`
  token), shows *Choose from List*, asks per type, posts to `/api/log/<key>`,
  and speaks `message`. Share it via an iCloud link and document the import
  questions. **Test from the Watch**: does it route through the phone's
  Tailscale?
- ~~**Installable web app**~~: done 2026-10-21 (`app/pwa.py`,
  `web/static/sw.js`, README *On your iPhone*): full screen from the Home
  Screen, saved page copies with a "Saved 9:42 · checking for updates…" note,
  a loading bar, and versioned static files. Still to do: an **offline
  queue** for entries logged without a connection (entries already carry
  `client_id`s, so retries are safe).
- ~~**Reminders at 10 AM and 7 PM**~~: built 2026-10-22 (`app/push.py`,
  `app/reminders.py`, the courier in `collector/collector.py`, README
  *Reminders*). Original notes: 7 PM for "How was
  today?" and the evening log, 10 AM for the look back. Web Push works for a
  Home Screen app on iOS 16.4 and later, and Tailscale doesn't stand in the
  way, because the push goes server → Apple → phone. But the server has to
  reach Apple's push service: a new outbound call, so it's **opt-in** like
  the weather (R5, privacy.md), and it needs VAPID keys in `.env`, a
  permission tap inside the installed app, and a job that sends at the
  times set. Until then, an iPhone Shortcuts automation at those times
  (*Ask for Number* → `POST /api/log/day_rating`, docs/api.md) works with no
  server change.
- **Spans** (vacation, sick, travel): a table plus a 0/1 daily mask; the
  engine excludes span days by default.
- The Apple Health *Log Health Sample* recipes doc. (Ideas on the Trackers
  page are done.)
- ~~**Day tags from the Shortcut and the API:** the web app toggles them
  (`POST /log/day_tags/tag`); the API doesn't log tags yet.~~ Done
  2026-12-19: `POST /api/log/day_tags/tag` (docs/api.md).
- **Minutes after waking** for time-of-day trackers, once sleep history is
  complete (§2.3).

### 4.3b Design

The warm look and the at-a-glance layer are live
([`design.md`](design.md)). Next:

- ~~The glance treatment on Metrics~~: done 2026-11-04 (see the log in
  §4.5). Still to do on the evidence page.
- Permanent per-tag colours, if shifting colours after a removal bothers
  anyone.

From the wireframes:

- ~~Evidence intervals~~: done 2026-10-19 (likely ranges, analysis-engine.md).
- **Explore** (3a).
- **Settings and data** (4b).
- **Experiments** (4a, with M9).

Regenerate the review page after UI changes with
`companion/scripts/design_preview/run.sh <dir>` (`SKIN=modernist` for the
old look), then republish it to https://claude.ai/artifact/5YEQVBwdtnxZx2SHLCD7pG.

### 4.3c Grafana extras

Two extra dashboards are live since 2026-10-21 (`companion/grafana/`): Sleep &
Activity, and All Metrics (no dropdowns). They read only HealthLog's own
views. Offered upstream on 2026-10-21 as an issue with screenshots from
synthetic data (anym001/healthlog#121; images in `companion/grafana/screenshots/`).
If the maintainer wants them, open a PR from `upstream/dev` adding the two JSON
files to `grafana/dashboards/`, without touching his three; feedback on the
issue goes into `build.py` first.

- **An overlap dashboard** (asked 2026-10-21): Sleep & Activity, expanded.
  **Sleep is the base line**, and a dropdown overlays **any other series**:
  steps, exercise, mood, the day rating, the good-day score, weather, and
  your own trackers and tags. Both lines are on one timeline, each ranked
  against your own days so they share a scale (as Sleep & Activity does),
  with the next day lined up after each night. It's two lines you choose,
  not everything at once: All Metrics covers everything. Sleep as the base
  is a presentation choice (R17 allows that), not an analysis assumption;
  the engine still tests every pair. It belongs in the Companion, not
  Grafana, because Grafana can't see the rating, mood or trackers. It's the
  default view of the Explore page (§6), and it may be worth letting the
  base line be swapped too.

### 4.4 M5 follow-ups and M6

- **Trends and signals, next** (roadmap B20, built 2026-11-25): several
  signals at once (HRV down, resting heart rate up and sleep short together:
  a multivariate score, with M7); a Sunday summary push ("this week against
  your usual", folding in Momentum's workout summary); the day rating and
  good-day score as default pins once they have 60+ days; a "since you
  pinned it" marker on each pin's chart. Watch the push for a week or two: if
  it's noisy, raise `Z_BAR`; if it never fires, check the pins' bar first.

- **Timing against your day** (roadmap B19, §4f of
  [`reflection-and-prediction.md`](reflection-and-prediction.md)): piece 1
  (sleep timing, clock times) built 2026-11-17. Next: piece 2,
  `X.after_wake_min` / `X.before_bed_min` for trackers, workouts, caffeine,
  alcohol and mood, with the both-parents family rule; then piece 3, the
  early/middle/late test with its validation suite.

- **Reflection and prediction over time** (roadmap B16, research
  2026-10-30, [`reflection-and-prediction.md`](reflection-and-prediction.md)):
  decided 2026-10-30 (§0). ~~The look-back hides the evening answer~~:
  done 2026-11-13, and yesterday's good-day score is hidden too until the
  look-back is in. To build: a Sunday "How was last week?" at 18:00, set on
  the Reminders page like the others; the ratings become inputs to the
  good-day score (how much each counts is learned, §4c). ~~Sleep timing
  features (§4d)~~: done 2026-11-17 (B19 piece 1). Also noted: warnings (§4e). Readiness is shelved (§4b).
  The descriptive layer comes at ~30 days.
- **exist.io import:** `companion import-days` (`app/importer.py`) brings
  your own tags, inputs and notes in, repeatably, so both apps can run side
  by side. Not Health or weather (HealthLog has them; a copy would correlate
  with itself) and not mood (the day rating is ours). The first slice of the
  diary came with it: one note a day on the Capture page.
- ~~Distributed lag models~~: done 2026-10-19 (analysis-engine.md, "Links
  spread over days"). Every ordered pair since 2026-10-20 (R17).
- ~~Adjusted re-check~~: done 2026-10-19; since 2026-10-20 it allows for
  the series the run found linked to both sides, not a fixed list (R17).
- ~~Streaks and records~~: done 2026-10-20, "Worth noting" on the Overview
  (`app/highlights.py`): tracker streaks (3+ days) and quiet runs (7+ recorded
  days), and records over 60+ days of data. Records wait for 60 days, so the
  first appear in mid-November for sleep. ~~Later: a streak against your own
  30-day median for key metrics~~: done 2026-11-13 as the **Momentum** card
  (roadmap B18, `app/momentum.py`): workout runs and weekly counts, activity
  above your usual or up on the week before, encouragement only. Next for
  it: a Sunday workout summary push, and tracker streaks you choose to
  cheer on (exercise-type trackers) in the same card.
- ~~Good-day score and best days~~: done 2026-10-20 (`app/goodday.py`,
  analysis-engine.md). Next for it:
  - **Personal weights** (M7): equal weights are the standard; a learned
    score, anchored on your own rating of the day, sits next to it and is
    shown only when it predicts better (analysis-engine.md, "Learned
    weights"). Anchored on the built-in day rating (since 2026-10-21).
  - **Day rating follow-ups:** ~~show it next to the score on `/good-days`
    (does the computed score agree with how the day felt?)~~ (done
    2026-12-19); an evening
    Shortcut for `POST /api/log/day_rating`; a reminder once M11 has push.
  - **Compare with others** (M12, roadmap B13): offline reference figures,
    an anonymous summary, and others' to compare with. How summaries are
    exchanged is an open question (privacy.md, *Planned*).
  - **Goals as a setting** (sleep hours, water): a part could then read
    "met / not met" instead of a rank. Only when you set one; nothing is
    guessed.
  - **M7 predicts the score** (next-day, with the features that pushed the
    prediction), once there are ~90 scored days.
  - Mood is the thinnest part: State of Mind only arrives when you log one.
  - **The parts are hand-picked** (raised 2026-10-21). Active, sleep,
    water and mood are this user's definition, coded in. Someone else's
    best days, or this user's later on, may hinge on a tracker or a metric
    that isn't a part. Planned: the **day rating is the outcome**, and the
    engine already tests it against every series. The score's parts become
    a setting (default: these four), and M7's learned score may draw on any
    series that predicts the rating, not only the four.
- **M6 within-day:** event-locked responses (coffee → steps, HR, stress over
  −60…+180 min against time-matched control days). Tracker entries already
  have timestamps.
- **Performance:** the pair loop is O(features²); about 7 s for a full
  refresh today. Watch it as trackers and weather add series (risks.md F1).

### 4.5 Found along the way (do when convenient)

- ~~**A change from a zero baseline is never reported**~~: done 2026-12-18.
  Yes/no changes and changes from 0 on every earlier day are sized and floored
  in days (Cliff's δ ≥ 0.33, a third of the window's days), with no % at all
  from zero; two constant windows that differ (7 of 7 after 0 of 28) are no
  longer skipped as flat. [`analysis-engine.md`](analysis-engine.md),
  "Changes in days".

- ~~**Sleep need: does the rebound rule help on real nights?**~~ Done
  2026-12-19: measured, rule kept (§4.0 item 12, [`sleep-debt.md`](sleep-debt.md)
  §4.1). The v2 regression stays open. Was: (found
  2026-12-10, building B21). On synthetic nights it halves the bias only when
  rebound sleep outlasts the deficit; with 1–2 long rebound nights it pulls
  the need low instead ([`sleep-debt.md`](sleep-debt.md) §4.1). The stats test
  sits exactly on its 95% bar at 200 seeds. Next: compare the learned need
  with and without the rule on live data, and build the v2 regression (§4.3).

- ~~**Move the database to TimescaleDB 2.31**~~: done 2026-11-18
  (`deploy.sh database`, rehearsed move and rollback; tests and CI on 2.31
  too). [`upgrading.md`](upgrading.md), "Moving the database engine".

- **LLM narration is upstream's** (decided 2026-11-17): HealthLog owns
  `healthlog narrate` and its Ollama setup, so we don't build on it. Note
  only: on our internal `private` network HealthLog can't reach an Ollama on
  another machine; the front page says so.

- **Catch-up syncs doubled a night's sleep (2026-11-14, fixed in the
  Companion):** HealthLog keys `sleep_sessions` on (sleep_end, source), so a
  night sent once cut off at sync time and again in full is stored twice and
  the Companion summed 4.5 h + 5.8 h into 10 h. The Companion now skips a
  session that lies inside a longer one from the same source (3 of 60 rows
  so far). The rows themselves stay in HealthLog; worth raising upstream,
  since their own sleep analysis sees the same duplicates.
  **Widened 2026-11-18:** a re-capture can also start *and end* later
  (04:48–12:14 plus 06:53–12:54), which containment missed: the night of
  11-18 read 11 h 33 min against Grafana's 6 h 24 min. The rule is now
  "overlaps a session from the same source with more total sleep"; it fixed
  5 nights in the history. Upstream's `sleep_nightly` keeps one row per day
  instead, which also drops naps.

- **Overview reworked (2026-11-14, Joe):** order is ratings, yesterday vs
  usual, yesterday's score, one Momentum card (momentum, worth noting and
  worth exploring together), then *Today was…* with the diary. *Data for
  analysis* hides once all of the last 30 days have something logged.
  **Reviewing is implied**: any entry checks the day in (R7 updated); the
  Capture page's "Mark reviewed" button is gone. Hand-marked days still
  count. Watch: a day with only a diary note or one rating now zero-fills
  every tracker you've used before; if that dilutes effects, narrow
  check-ins to days with a tracker or tag entry.

- **Mood can't be logged in the Companion (2026-11-13):** the mood reminder
  sends you to Apple Health, and the Companion only knows a mood was logged
  once HAE delivers it. Without a State of Mind automation (§2.5) the
  reminder can't tell. A deep link straight to the State of Mind screen
  would save taps; `x-apple-health://` only opens Health's front page.

- **Health Auto Export went quiet for a day (2026-11-09):** nothing arrived
  from 08:17 on 11/9 until 08:25 on 11/10, when the whole day came in one
  batch. The Companion now refreshes within 15 minutes of new data, so the
  late day shows up promptly. A "no HealthLog data for N hours" notice on
  Today would make such gaps visible instead of looking like an empty day.

**Paused 2026-11-04: not done yet** (fork PR #65 holds everything finished
that day):
- **Merge PR #65.** It also carries the rename, the icon and the README
  tour, which missed #64's merge; `main` lacks them until #65 lands.
- **README screenshots (Joe: "we should show photos").** Paused, nothing
  committed. The way to make them, with synthetic data only (R4): run
  `companion/scripts/test.sh` once (it starts the test DB), then
  `companion/scripts/design_preview/run.sh <out-dir>`, which renders every
  page to `<out-dir>/preview/screens/*.html`. Screenshot each one at phone
  width with the local headless Chrome image:
  `docker run --rm -v <dir>:/w zenika/alpine-chrome:124 --no-sandbox --headless --hide-scrollbars --window-size=390,1400 --screenshot=/w/<page>.png file:///w/<page>.html`.
  Pick Overview, Discovery, My Metrics, a tracker and Good days, save them
  under `companion/docs/screenshots/` and add them to the README tour.
  Check every image for real data before committing.
- **B15 on Grafana:** the stacked water chart is built on the Companion's
  water pages only; the Companion Grafana dashboard still shows three lines.
- **Editable history, the rest:** tag entries can't be edited (pick or
  unpick them), and there's no edit over the API (`PATCH /api/entries/{id}`
  would need a docs/api.md entry, R18).
- **B17 has no backfill:** Earlier discoveries starts with the first run
  after migration 0009. The two that vanished this autumn are only in the
  nightly backups.
- ~~**Purge a tracker or tag (M11)**~~ done 2026-12-19; the other items below are still open.
- **Repo root:** `healthlog-ml-favicon-AIgenerated.jpg` and
  `IntelligentHVAC.png` are untracked. The icon's source is already copied
  to `docs/design/icon-source.jpg`; delete or ignore the root copies.

**Fixed 2026-11-04** (one fork PR):
- *Rebuild on Discovery sent you to My Metrics.* It now returns to the page
  it was pressed on (only `/insights` or `/metrics`, never an outside URL),
  and on Discovery it's a quiet "Run it now" under the last run.
- *My Metrics was tables of numbers.* Redone with the Good days colours:
  tiles, day squares for counts and tags (no more 0/1 lines), one mood
  chart, Health and sleep first. Metric detail: coloured calendar and
  weekdays.
- *Shortcuts never reached the Companion.* The Connect page said `http://`
  on the HTTPS-only port behind `tailscale serve`; it now follows a trusted
  proxy's `X-Forwarded-Proto`.
- *Shortcuts were hard to build.* The Connect page gives a paste-ready prompt
  for Shortcuts' AI builder, named "Snap a …" for Siri. The body example no
  longer suggests sending `time` (the server stamps now).
- *An amount without a value was refused.* Over the API it now logs 1, like a
  count, and a missing number says so in the error Siri speaks.

- ~~**Editable history (2026-11-04, Joe)**~~: done 2026-11-04. Each entry in
  a tracker's History has **edit** (day, time, value; `POST
  /entries/{id}/edit`), which appends an `edit` event, so the original stays
  in the log and derived tables still rebuild from it. One-value-a-day kinds
  can't be moved onto a day that has a value. Tags aren't editable (pick or
  unpick them). Not over the API yet.

- **A discovery can vanish on a rebuild (2026-11-04):** the nightly run
  reported 1 discovery (12,093 tests); a manual rebuild that morning, with one
  more day of data (12,101 tests), reported 0. Correct under the FDR bar, but
  to the user the pattern they were reading just disappears. Consider saying
  so ("1 pattern from the last run no longer clears the bar") rather than
  showing an empty list. **Built as roadmap B17** (2026-11-04): dropped
  findings are listed under Earlier discoveries for 90 days. The history
  starts with the first run after migration 0009; the two lost this autumn
  aren't backfilled.

- ~~**Coffee and beer counted as water (#45)**~~: done 2026-10-29. Water
  Llama writes each drink to Apple Health twice: as caffeine or alcohol,
  and as a water sample at the same instant (about +71 mL per 50 mg of
  caffeine, −142 mL per standard drink). Those samples are now their own
  series, *Water from coffee* and *Water from alcohol*
  (`hl.dietary_water_from_<drink>`, in the drink's family), and *Water*
  holds plain water only; the three add up to Apple Health's total. 10/23:
  water 119, from coffee 142, from alcohol −308 mL. HealthLog's own daily
  sum (Grafana) still mixes them; an upstream question if it matters.
- **Water Llama's total doesn't reach Health:** it showed 39.9 oz consumed
  on 10/23, HAE delivered about 9 oz. Check Apple Health → Water for that
  day to see which side drops the rest.

- ~~**Purge a tracker or tag (plan M11):** removing a tag or archiving a
  tracker keeps its history (fixed 2026-10-20: removed tags used to vanish
  from the analysis, archived trackers kept getting zeros). Offer an explicit
  "delete its entries too" with a confirmation, built on the same redaction
  as the diary purge (risks.md E5).~~ **done 2026-12-19** (item 11).

- **Features from HealthLog's new tables:** heart rate notifications and ECGs
  (counts per day, ECG average HR), symptoms (present or not, by slug, once
  logged). Each needs a contract entry (R3) and a `check-upstream` update.
- **Mood from `public.state_of_mind`:** HealthLog parses it since 0023. We
  still parse `raw_ingest` ourselves (`mood.sync_from_raw`) so history and
  the analysis stay unchanged; switching means a contract entry and a check
  that both give the same entries.
- ~~**Grafana telemetry**~~: done 2026-10-20, turned off in `compose.local.yml`
  (upstream #120 documents the variables but doesn't ship our Grafana).
- **A change to upstream's `docker-compose.yml` recreates `healthlog-db`**
  on deploy (seen with #120's `TIMESCALEDB_TELEMETRY`): a few seconds of
  downtime, data safe on its volume.
- ~~**Weather missing from My Metrics**~~: the list only knew the original
  sources; weather and the almanac have their own groups since 2026-10-20.
- **Almanac, later:** more countries and regional holidays (states, Länder);
  day length as an analysed feature once there's a year of data (now the
  vacation and sick-day spans (M4 part 2) as the personal side of the
  calendar.
- **"Worth noting", driven by findings:** the threshold-based weather note
  and the holiday run-up note were dropped under R17 (they encoded our
  guesses). Instead: mention a series' latest value on the Overview only
  when the engine has reported a link between it and something of yours
  ("Pressure rose 9 hPa yesterday; for you, a rise tends to be followed by
  shorter sleep").
- **R17 cost to watch:** testing everything makes the FDR family bigger
  (more tests, a higher bar per finding). Expected and accepted; record the
  test count per run (`RunStats.tests`) as series are added.
- **Re-derives are slow:** each `rederive-*` re-reads every raw payload
  (~80 s each for 153 payloads). Fine now; worth a note to upstream if
  `raw_ingest` grows a lot.

**Security baseline (2026-10-31).** Measured with pip-audit, gitleaks, zizmor,
Trivy and a TCP probe from each container. Done: `python-multipart` bumped past
its six advisories; the database, HealthLog, Grafana and the Companion moved to
an internal network with `*-edge` forwarders, proved on each deploy by
`scripts/check_egress.sh`; Dependabot alerts, security updates, CodeQL and
private vulnerability reporting on; our own `.github/dependabot.yml` for
`/companion`; `companion-security.yml` (pip-audit, gitleaks, weekly); ruff `S`
rules; base image pinned by digest; Grafana 11.6.16 (with its plugin preinstall
off: the internal network caught it calling grafana.com). CodeQL's first scan
found one real bug, a `/\\` bypass in `_back()`, fixed; its other redirect and
logging alerts are false positives, dismissed with a reason. Still open:

- **The Hetzner Cloud dashboard no longer works in this Grafana,** by choice
  (2026-10-31): it needs the internet, and Grafana stays offline so the
  no-outbound promise holds. Plugin installs from the UI are off for the same
  reason. Its data source, dashboard and plugin are still there, unused.
- **Keep `.github/dependabot.yml` on an upstream sync.** It's ours now, and his
  `dev` changes to it will conflict. `/backend` and upstream's workflows are
  left out on purpose: those PRs would fail `companion: check paths`.
- **The fork's front page is `.github/README.md`** (2026-11-17). GitHub shows
  it in place of the root `README.md`, so the Companion leads on the fork's
  page while upstream's README stays untouched (R1). Upstream has no
  `.github/README.md`, so syncs don't conflict; if they ever add one, keep ours.
- **Grafana and HealthLog stay on `0.0.0.0`** (`3001`, `8000`): a tailnet client
  uses `:3001` directly. Moving Grafana to localhost needs a Tailscale Serve
  route first.
- **`timescale/timescaledb:2.17.2-pg16` shows 41 critical findings,** mostly in
  tools bundled with the image, with no published port and now no route out.
  A planned upgrade with a restore drill (risks.md A8), not an emergency.
- **If HealthLog ever needs notifications or an LLM outside this stack,** put it
  back on `default` and accept that check_egress.sh must allow it.
- **If this repo ever goes private,** CodeQL and secret scanning stop being free.

## 5. Things learned the hard way

- **Deleting from compressed `metric_samples` chunks** (older than 30 days)
  can fail on TimescaleDB's `max_tuples_decompressed_per_dml_transaction`
  limit (default 100k). Run
  `SET timescaledb.max_tuples_decompressed_per_dml_transaction = 0;` first,
  in the same session (upstream maintainer, #147).
- **Two named sources in one minute are not duplicates** (upstream
  maintainer, #147): `Apple Watch` and `Apple Watch|iPhone` split a minute
  and add up to the unnamed total. Only `''` next to a named source is a
  double. D1a still keeps one source per minute: on 11/30 adding them gives
  6,330 steps and one per minute 6,274, against Apple's 6,142, so the data
  doesn't back changing it yet (9 such step minutes in 5 days). Recheck
  against more of Apple's daily totals.
- **HAE timestamps differ by section.** Most sections use `2026-06-15
  12:28:00 +0200`; `stateOfMind` uses ISO `2026-06-15T10:28:00Z`. Our mood
  parser accepts both.
- **With a 04:00 day boundary**, the DST switch (02:00) lands in the
  *previous* Companion day. In the US, 2026-03-07 is 23 h and 2026-10-31 is
  25 h.
- **Autocorrelation:** a plain rank test on consecutive days flagged ~30% of
  pure noise as a "change". Effective sample sizes fixed it; see
  [`analysis-engine.md`](analysis-engine.md). Any new method needs its
  validation suite before it ships (R8).
- **The R3 guard test** fails if a module other than `app/upstream.py`
  queries a HealthLog table. Name our tables so they never collide with
  HealthLog's (we use `mood_entries`, not `state_of_mind`).
- **`.gitignore` ignores `*.sql`** (dumps), with an exception for
  `companion/bootstrap/*.sql`. Keep using that folder for hand-written SQL.
- **Alembic's `fileConfig` disables existing loggers** unless
  `disable_existing_loggers=False`. The web process migrates and then logs,
  so this matters.
- **PyPI downloads are DNS-blocked on this network** (seen 2026-10-18):
  `files.pythonhosted.org` resolves to `::` (Pi-hole via Tailscale DNS),
  while `pypi.org` resolves fine. The image no longer needs it for its own
  install (a `companion` wrapper replaces `pip install -e .`), but a change
  to `requirements.txt` needs that host. Allow it in Pi-hole, or build
  elsewhere.
- **Don't pipe `docker compose up --build` through `tail`.** The pipe hid a
  failed build once, and the old image kept running. Check `docker compose
  build` on its own, or `set -o pipefail`.
- **Signing in over plain `http://`** fails because the cookie is `Secure`.
  For a quick local look only, set `COMPANION_COOKIE_SECURE=false` in `.env`
  and recreate `companion-web`. Turn it back on afterwards.
