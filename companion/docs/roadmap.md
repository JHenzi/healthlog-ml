# Roadmap

**The fork is the product.** We build our own health and lifestyle analysis
engine in this fork, at our own pace, and in parallel offer upstream
whatever fits HealthLog's scope. There's no separate repository: the
companion lives in `companion/` inside the fork. Design:
[`companion-app-design.md`](companion-app-design.md). Build plan
(milestones, tasks, "done when" tests): [`plan.md`](plan.md).

## Now: D3 discovery honesty (from the 2026-12-16 page review)

An outside review of the Discovery page (run of 2026-12-16 05:04 UTC: 34,706
tests, 37 patterns) flagged day length "linked" to ten moods and walking
measures, a holiday finding resting on about 2 holidays, duplicate cards and
wording that reads as certainty. Checked against the code: carry-over (effective
n), weekday removal, one FDR family over every lag and the one-test lag curve
were already in place; the review guessed at those from the page alone. What it
did surface were real bugs in the trend removal and the yes/no minimum, plus
page work. Variants (a scale tracker's mean and its "highest") stay separate
tests: the engine can't know which one matters (R17), so the page groups them
instead of the engine suppressing one.

| # | Slice | Status |
|---|---|---|
| D3a | **Engine: trend and rare-event fixes.** (1) `residualize` removed weekday means *before* the trend; on a trending series that leaves a 7-day sawtooth that lines up with anything (day length ↔ moods). Now trend first, weekday profile on what's left, fitted in turn (backfitting). (2) The trend is a local straight line over 28 days, not a rolling mean, which lagged at both ends of every series: a shared bend read as a link 20–30% of the time, now ~5%. (3) A series with nothing left after the trend (day length: 2.4% of its spread) sits out the relationship tests (`TREND_ONLY_SHARE`). (4) A yes/no series under 8 yes days was tested as a number instead of dropped (a holiday finding rested on 2 days); now it sits out of the relationship tests and still counts for changes. (5) The lag-curve model's own trend is straight pieces joined every 28 days, not one line (shared bend: 9.5% → 5.8% at p < .05). On one copy of the live data, old vs new engine: 37 → 35 findings; the 10 day-length and holiday ones are gone, and the stronger links got clearer (the test family shrank from 35,276 to 20,787, so expected physiology now clears the bar too, which is what D3c's wording is for) | **done** 2026-12-16 (live: 34 findings, none on day length or holidays) |
| D3b | **Page: group variants.** One card per pair of measures with "N versions" (mean/highest of one tracker; four mood-valence ↔ tracker pairs); every version one tap away, nothing hidden | **done** 2026-12-17: same family and label up to the brackets (clock times apart), so no list; live 34 relationship findings → 27 cards (4, 4 and 2 versions). `glance.group_versions` |
| D3c | **Page: honest wording.** Certainty as its own label next to strength (today "Strong · adjusted p 0.066"); a plain false-alarm line ("about 7 in 100 at this level would be flukes") with q kept in the numbers line; draw the stored lag curve (`details.curve`) instead of "most around 4 days later"; "on days you used" for intensity-type series (blank, not 0, on days without: R7); counts instead of a percent range on yes/no This-week cards, and no percent range below −100%; mid-sentence labels lower only their first letter ("stand Time", "active Energy") | **done** 2026-12-17: certainty word + "about N in 100 patterns this clear would be chance" on every card and the evidence page (`glance.certainty`); expected flukes in the run summary; the lag curve was already drawn on the evidence page; logged-days note (`sentences.logged_only`); yes/no changes show counts only, % ranges stop at −100% for quantities that can't go negative; Apple metric names lowered word by word, tracker names keep their capitals |
| D3e | **Engine: changes from zero.** "On 5 of the last 7 days, none in the 28 before" was never reported: a % from a zero mean doesn't exist, so it was set to 0 and failed the 15% floor; and 7 of 7 after 0 of 28 was skipped as flat because each window was constant. Yes/no changes and changes from 0 on every earlier day are now sized and floored in days (Cliff's δ ≥ 0.33, the change in the share of days); two constant windows get a pooled-noise p instead of being skipped | **done** 2026-12-18 ([`analysis-engine.md`](analysis-engine.md), "Changes in days") |
| D3d | **Maybe later.** Hours worn (hours with a heart-rate reading) as an ordinary series, so the adjusted re-check can pick it as a driver if the data says so (never a fixed covariate, R17). Not doing: a hand-made list of "definitional" pairs (a theory in the engine), dropping day length by name | later |

The midday-rating experiment from the review needs no code: a "Day so far"
scale tracker logged before deciding anything, and the engine finds what it
finds.

## D1 data completeness

Found 2026-12-01. Daily step totals run well under Apple's (11/29: 930 vs
1,329; 11/30: about 2.2k vs 6,142). Every sum metric is affected the same way.

- **Cause 1, HAE date range.** The Health Metrics automation sent
  **Since Last Sync** windows. Watch samples reach HealthKit late, after the
  window has moved on, so they are never sent. Ingest stored everything it
  received. **Fixed by the operator on 2026-12-01: Date range = Default**
  (previous day + today, re-sent every sync).
- **Cause 2, bucket anchoring (measured 2026-12-01).** Since Last Sync
  stamped per-minute buckets relative to each export's start second
  (`10:42:18`, `08:06:48` …). The first Default payload stamps them on the
  whole minute (`:00`). Ingest dedups on `(metric, time, source)`, so the
  old rows and the new ones for the same minute both stay: 11/30 steps now
  read 2,218 old + 6,274 new. Going forward Default re-sends the same `:00`
  keys and upserts cleanly; the old off-minute rows from 10/15 on must go
  (D1b).
- **Cause 3, per-device sources (iOS 27).** Since 2026-11-30 the export
  names devices (`Joseph's Apple Watch`, `jPhone`, and
  `Joseph's Apple Watch|jPhone` for a reading both contributed to), from
  HAE's *Enable iOS 27 Sources*. **We keep it on**: this is how Apple
  reports sources now, and we follow Apple rather than work around it. In
  the first Default payload no minute has more than one source, so the
  device rows partition the day. The companion still picks one source per
  day and prefers the merged `''`, so 11/30 shows 131 steps.

| # | Item | When |
|---|---|---|
| D1a | **First-class iOS 27 sources:** the merged stream is rebuilt per minute in the read contract (`upstream.samples_by_source`): one source per minute (combined `A\|B` label, then the old unnamed stream, then the first by name), so device minutes add up and R16 still holds. Named sources stay for a source priority. Tests: `tests/integration/test_sources_db.py` | **done** 2026-12-01 |
| D1b | **Backfill repair:** a manual export of 2026-10-15 → 12-01 (all metrics, minutes, iOS 27 sources) replaced every `metric_samples` row from 10/15 on (207,528 deleted, 237,410 stored; no duplicate minutes, no off-minute rows). Stress and Body Battery re-derived (50 days), analysis re-run, companion refreshed. 11/29 = 1,329 steps, exactly Apple's. **Leftover (found 2026-12-05 by the #149 check):** on the 10/14 boundary day, 409 heart-rate and 4 water minutes are stored both unnamed and under a device name; to remove, with the operator's OK | **done** 2026-12-01; leftover open |
| D1c | **Gap detection:** flag days whose step buckets cover too few waking hours or have long gaps, in the companion and `healthlog audit`. **Measured 2026-12-05: nothing to catch yet.** Since the D1b repair every day has step minutes in 15–22 local hours, and low days (11/29: 1,329, exactly Apple's) look like full ones, so an hours-covered threshold can't tell a quiet day from a missing one and can't be validated. Duplicates are covered by the upstream audit check (D1d). Revisit with a signal that can be checked: heart rate present (Watch worn) but no Watch step minutes for hours, or a periodic comparison against Apple's daily totals | on hold |
| D1d | **Upstream:** issue [anym001/healthlog#147](https://github.com/anym001/healthlog/issues/147) (Since Last Sync drops late Watch data; off-minute buckets don't dedup). The maintainer confirmed the iOS 27 doubling on his install (2026-12-03) and scoped it: docs PR [#148](https://github.com/anym001/healthlog/pull/148) **merged** (2026-12-05, plus the sentence that toggling iOS 27 Sources doubles the overlap day); audit check PR [#149](https://github.com/anym001/healthlog/pull/149) **open** (off-minute rows on minute-grouped days; a `''` row next to a named source in one minute, never two named sources). Ingest header warning later; no repair CLI | docs merged, audit PR open |
| D2 | **Finer detail (Summarize Data off):** raw readings instead of per-minute buckets. Their timestamps are real, so dedup keys are stable. Measure first: payload size of a two-day Default window hourly, and whether upstream's stress, Body Battery and workout parsers accept unbucketed heart rate and steps. Upstream topic if it works | later |

## How we work

- **Parallel tracks.** Upstream PRs and our own building run at the same
  time; neither waits for the other.
- **A light fork by default.** Our code lives in `companion/` and its own
  database schema; upstream's `backend/` stays untouched, so upstream
  releases keep merging cleanly and their fixes flow to us for free. When we
  *need* to change `backend/`, we do it, and if the change is useful upstream
  we also send it as a PR so it comes back to us through their releases.
  If the directions drift too far apart, we can stop syncing at any point.
- **Iterate fast.** Build a slice, use it on real data, look at what it
  tells us, and adjust. After each slice ask: *did we hit something generic
  in HealthLog?* If yes, it's an upstream item.

## Track A: upstream contributions

Rule of thumb: **getting Apple Health data in correctly is upstream; what the
data means is ours.**

| # | Item | Status |
|---|---|---|
| A0 | Large-backfill split fix | **merged** (#104; maintainer follow-up #105) |
| A1 | **State of Mind parsing** (`data.stateOfMind` → table, re-derive from `raw_ingest`) | **merged** (#111, 2026-10-18); maintainer follow-ups #112 (Grafana "Mood (State of Mind)" row, backfill counts). On `dev`, not yet in a release |
| A2 | **Registry entries** for lifestyle metrics: caffeine, alcohol, water, mindful minutes … (units, bounds, aggregation; which are `core` is discussed in the PR) | requested on #107 |
| A5 | **Symptoms and Medications**: in HAE these are their own data types (`data.symptoms`, `data.medications`), not Health Metrics, so they need their own parser and table like State of Mind, not registry entries (maintainer, #111) | **low priority**: we track neither today. Symptoms first, medications second (after a real iOS 26 sample). Shape proposed on #111 (2026-10-18); draft in [`next-steps.md`](next-steps.md) §4.1 |
| A3 | **Time zone fix**: `daily_metrics` view and Grafana dashboards hard-code `Europe/Vienna` regardless of `TZ`; add a `TZ`-mismatch warning to `healthlog audit` (risks.md L1b) | **merged** (#108; maintainer follow-ups #109, #110) |
| A4 | Ingest/parser bugs found along the way | **unaggregated sleep:** fixed upstream by the maintainer in #113 (folds segments into nights, counts what it can't use, adds `healthlog rederive-sleep`). We adopt it with the release that ships it; see *Folding in upstream changes* |
| A6 | **Read API v1** (`/api/v1`, read-only, own `READ_TOKEN`, audited, bounded, OpenAPI spec with a breaking-change check) | **offered, not scheduled.** The maintainer would take it as a PR on `dev`; full requirements on [#107](https://github.com/anym001/healthlog/issues/107). We build it only if reading the tables directly starts costing real time |

**Upstream's position (2026-10-19, #107).** HealthLog stays a single-user
pipeline: no editable user data, no write APIs, no external services in its
core. Apps on top of it are independent projects in their own repositories,
reading through a read API and using their own database. Its schema changes
for correctness fixes, new HAE data types, storage and performance, and
evolving analysis, so the internal schema is deliberately not a contract.
Core fixes stay welcome as PRs. **We keep the Companion in this fork.**
Upstream contributions are optional and case by case.

For reference, the maintainer's suggested order on
[#107](https://github.com/anym001/healthlog/issues/107) (State of Mind →
registry → entries/API design doc → entries & API → separate frontend →
within-day effects) is a map of **what HealthLog itself lacks** for manual
data: nowhere to store it, no read API, no auth for apps, daily-grid-only
analysis. We solve those gaps in our own layer instead of waiting for them
upstream; if he later builds an entries API, we can adopt it then.

## Track B: our product

Several streams can run in parallel once B1 exists:

| # | Stream | What |
|---|---|---|
| B0 | **Housekeeping** | **done** (2026-10-17): Grafana in `compose.local.yml`, docs and `.gitignore` on the fork's `main`. Still open: a project name |
| B1 | **Skeleton** | **built** (M1, 2026-10-17): `companion/` app + compose override; own schema/role (read-only on HealthLog); own Alembic; read contract + startup check; `password` auth + scoped API tokens; a **Today** page that shows HealthLog data as sentences. Running locally; HTTPS front end still to set up |
| B2 | **More Health metrics** | **built** (M2, 2026-10-17): read *every* metric HealthLog stores, not just its 19 `core` ones; our own per-metric settings (aggregation, bounds, source priority, which to analyse), editable on the Metrics page; State of Mind straight from `raw_ingest` until A1 lands; the daily feature table B5 builds on |
| B3 | **Custom tracking beyond Health** | **part 1 live** (M4, 2026-10-17): typed trackers as data, created in the web app; observations + event log; per-tracker URLs and scoped tokens; quick-add + evening review, feeding the analysis. Simpler setup (2026-10-18): a Trackers page of your trackers, today's tags and a short form with ideas that fill it in, name + kind only, ratings fixed at 1–10 and coloured low → high, **day tags** (each a daily 0/1 series), no "higher is better" setting. Part 2: the generic **Track** Shortcut (menus, automatic time, no free-text guessing), Apple Health "Log Health Sample" recipes, PWA offline queue, spans |
| B4 | **Outside data sources** | **weather** first (temperature, humidity, barometric pressure and its change, precipitation, cloud cover, UV, air quality), then calendar busyness, public holidays, sunrise/sunset and daylight. Opt-in, coarse location, fetch-only (design §2.5). **Design (2026-10-19):** the Companion makes no outbound calls at all. A collector sidecar with network access but no database credentials or health data fetches, validates each value against a strict numeric format, and writes CSV files to a shared volume; the Companion only reads those files |
| B5 | **Analysis engine (multi-timeframe)** | **v1 live** (M5, 2026-10-17): one feature table over all sources; horizons **day** (lags 0–1, both directions), **week/month** (change detection), weekday rhythm; one FDR family, validated on synthetic data. Still to come: lags 2–7 via distributed lag models, **season** (long trends), **within-day** (event-locked responses, e.g. coffee → steps over the next hours) |
| B6 | **ML models** | next-day prediction (mood, productivity, sleep, HRV, the good-day score) with feature importance as "what goes with X"; **personal good-day weights**, learned and shown next to the equal-weight standard ([`analysis-engine.md`](analysis-engine.md), "Learned weights"); day-type clustering; change-point detection; multivariate anomalies (design §4.7) |
| B7 | **Diary** | quick entries, local embeddings (pgvector), user concepts + discovered themes as features, with evidence shown |
| B8 | **Experiments** | n-of-1 interventions with baselines and confounder checks |
| B9 | **Imports & interop** | CSV import from other tracking apps (to run alongside them and bring their history in); export of our data |
| B11 | **Look and layout** | **Warm look live** (2026-10-19): paper and soil colours, moss green, rounded tiles, Fraunces and Nunito; the Modernist look (2026-10-18) stays one `<link>` away. **At a glance:** Overview tiles (icon, big value, ▲/▼ against the 30-day average, colour only when clearly different), discovery heads ("Sleep ▲ ↔ Productivity ▲", strength dots, days), day tags in eight fixed colours ([`design.md`](design.md)). **My Metrics** got it on 2026-11-04 (tiles, day rows, one mood chart; [`design.md`](design.md)). Still to do: the evidence page; from the wireframes: Explore, Experiments, Settings and data, evidence intervals |
| B12 | **Boundaries as tests** | the web port binds `127.0.0.1` only (2026-10-19). Planned CI checks: every route refuses requests without a session or token (explicit allowlist); the container runs with no route out; exactly one listening port; the `companion` role can't write HealthLog's tables; no extension in HealthLog's database; the collector sidecar (B4) has no database credentials and its files must match a strict format. Tightening: grant `SELECT` on the contract tables only, not all of `public`, and stop running `bootstrap.sql` as the superuser where possible |
| B13 | **Compare with others (opt-in, anonymous)** | *Planned.* What drives your good day against what drives someone else's, and your typical steps or sleep against wider figures. Nothing leaves the server unless you take it out yourself. Three levels: (1) **reference figures, offline**: published population figures (sleep, steps), with their sources, built into the image, with no network call; (2) an **anonymous summary** of coarse, dateless aggregates (banded medians, rounded learned weights, days of data, the kinds of links found between standard series) that you review field by field; (3) **others' summaries** to compare against. **Open question, not decided:** how summaries travel between people and come back. The only fixed constraint is that nothing leaves without your explicit action and the Companion makes no hidden calls (R5). Risks: re-identification from one person's card can't be ruled out, only made unlikely; people who share are a self-selected group ([`risks.md`](risks.md) E7, G6; [`privacy.md`](privacy.md), *Planned*) |
| B14 | **Weather along the workout route** | *Planned, to debate before building.* HealthLog keeps each outdoor workout's GPS track (`workout_route_points`, on since 2026-10-28). Weather and air quality for the time and place of the workout, not only at home, would let the engine line rides up with the heat, wind or air actually met. **Concerns:** the collector (B4) would ask the weather service about places and times you were, which the home location never revealed; repeated requests trace routines. **Mitigations:** round to the same coarse grid as home weather (~10 km), ask per workout hour rather than minute by minute, batch historical rides together, and make it opt-in. **Counterpoint:** the service learns a coarse place and an hour, not that it was a workout, nor any heart rate; Apple already holds the exact track. Weigh the two before building (R5, [`privacy.md`](privacy.md)) |
| B15 | **Stacked fluids chart** | **built on the Companion** (2026-11-04): "All water together" on each of the three water pages (`metrics_view.fluid_chart`). Grafana still to do. *Planned.* Since 2026-10-29 water is three series: water, water from coffee and water from alcohol (fork PR #53). Show them as one stacked chart, with alcohol below the axis since it's negative, and a line for the net, which is Apple Health's total. On the Metrics page for water and on the Companion Grafana dashboard. Presentation only: the analysis keeps the three apart |
| B16 | **Reflection and prediction over time** | *Research, 2026-10-30. Decided: blind next-morning look-back; a Sunday "How was last week?" (18:00 by default); your ratings (evening, next morning, weekly) are inputs to the good-day score, and how much each counts is learned from data (methods listed); no built-in extra questions (trackers and tags, exist.io history); no "today will be" forecast, readiness shelved as a note. Also noted: sleep timing (bedtime, wake time, regularity) and warnings when something departs from your normal.* The day rating is a reflection that changes (Monday felt good, looked bad from Tuesday, and Tuesday was bad too, or we recovered), so treat it as one of several signals and the whole as a forecast that learns. Options: a blind next-morning look-back, a weekly look-back (a rating plus best and worst day), carry-over and recovery measures, a latent day-state model fed by all the ratings, spells (good stretch, rough patch), forecasts with a stored track record, and drift handling. **Limits:** few days, anchoring, ratings skipped on bad days, scale drift, memory vs belief, circularity with M7, reactivity to shown forecasts. Details and open questions: [`reflection-and-prediction.md`](reflection-and-prediction.md) |
| B17 | **Earlier discoveries** | **built** (2026-11-04): `earlier_insights`, *since* dates, the Earlier discoveries list on Discovery and in `GET /api/insights`. *Planned, medium value (2026-11-04).* Each analysis run replaces the discovery list, so a pattern near the bar can vanish after one more day of data (two this autumn, each gone a day or two after it appeared), and the user can't tell where it went. Keep a small history in the Companion schema: when a discovery drops out, list it in a quieter **Earlier discoveries** section with the last date it held and "no longer clears the bar with the newer data". Presentation and storage only: the history never feeds back into the analysis or its FDR family (R8) |
| B18 | **Momentum and mood nudges** | **built** (2026-11-13, owner's ask: "trends, streaks… encouragement"). A *Momentum* card on the Overview (`app/momentum.py`): workout days in a row, the week's workout days against the week before or the most in any 7 days, and exercise, steps, active energy or stand hours above your own 30-day median 3+ days running or up 15%+ on the week before. Encouragement only: drops stay on the tiles, a missed workout gets one restart line. Presentation, not analysis (R17 allows an opinionated UI): nothing joins the FDR family. Also a 13:00 **mood reminder** opening `/mood` (Open Health, the State of Mind steps, the last mood received), skipped once a mood for the day has arrived. Later: a weekly workout summary push, and streaks for your own trackers in the same card |
| B19 | **Timing against your day** | *Owner's ask, 2026-11-17.* Place every timed event against the day you lived: minutes after you woke, minutes before you slept, and against your own usual, so "within an hour of waking" vs "at noon" can be measured without a built-in window (R17). **Piece 1 built** (2026-11-17): sleep timing features (bedtime, wake time, midpoint, vs your usual, 7-night spread; `app/sleeptiming.py`) and clock-time handling (shown as 7:42; changes as minute shifts, not %). To build: after-wake / before-bed offsets for every timed source, then an early/middle/late test on your own thirds. Plan: [`reflection-and-prediction.md`](reflection-and-prediction.md) §4d, §4f |
| B20 | **Trends, Worth noticing and pins** | **built** (2026-11-25, owner's ask: "Am I doing better, worse, am I declining after I was better? What's the long-term trend, changes right now to be aware of? Maybe the main page has pins for things to notice"). Moved ahead of B19 pieces 2–3 as the first slice of B16's warnings (reflection §4e). `app/signals.py`: each series' last 3 days, last 7 and last 14 against its own usual (the 60 days before), on rank scores with carry-over allowed for; "right now" is each of the last 3 days beyond your 5th/95th percentile; gaps when a daily series stops. A strict bar across everything (≈1% of noise series, `tests/stats/test_signals_validation.py`), a gentler one for **pins** you chose. **Up and down only, never better or worse** (owner, 2026-11-25). Overview card *Worth noticing* (pins + *Changing elsewhere*, hidden until the look-back), a **Trends** page (pinned long view with highest/lowest two weeks on record, every series' last 4 weeks, pin/unpin), *Pin to Overview* on each metric, and an 11:00 **push** only when something new clearly changes (once per change per week, at most 2 a week). Presentation, not analysis: nothing joins the FDR family. Next: several-at-once (multivariate) warnings, a weekly summary push, pins for the day rating and good-day score by default once they have history |
| B21 | **Sleep debt** | **built** (2026-12-10, owner's ask: "hey, you're behind"). The sleep you owe against your own learned need (median of up to 90 nights before, rebound nights left out, 28 needed), over the last 14 nights, last night weighing 15%; surplus pays back at half rate, floor 0; missing nights renormalise (10 of 14 needed). `app/sleepdebt.py` (pure). Overview card (learning / not enough nights / under your line / behind, with "Asleep by 22:40 gets about 45 min back"), `/sleep-debt` evidence page and settings (line 5 h, own need, push, fallback time), an evening push 2½ h before lights-out when over the line and newly crossed or rising (3 a week at most, never on stale data), a morning "back under your line" push, `GET /api/sleep-debt`. Presentation, not analysis: nothing joins the FDR family. Validation found the rebound rule helps only when rebounds outlast the deficit (doc §4.1). Later: v2 regression need, an alertness curve, debt as a `sleep`-family feature. Plan: [`sleep-debt.md`](sleep-debt.md) |
| B10 | **Polish** | reminders (web push), insight ranking, weekly summary, optional native iOS app (App Intents) later |

Dependencies: B1 first. After that, B2, B3 and B4 are independent input
streams and can be built side by side. B5 starts as soon as any one of them
produces data, and grows as each lands. B6 needs B5's feature table and a few
months of data. B7–B10 can happen in any order.

## Next steps

**Done** (as of 2026-10-19):
- B0, B1 (M1), B2 (M2), B3 part 1 (M4), B5 v1 (M5).
- B3 rework: day tags, one 1–10 scale, the number instead of entries.
- B11: warm look and at-a-glance layer live.
- A0, A1 (#111) and A3 merged upstream; upstream fixed A4 itself (#113).

The detailed handoff is [`next-steps.md`](next-steps.md): operator to-dos,
machine setup, the work queue, and lessons learned. In short:

1. **Unblock the data (no code).**
   - Set the Companion password and put HTTPS in front.
   - Re-import the sleep history summarized (risks.md L3).
   - Add the Workouts and State of Mind automations in HAE.
   - Create trackers. Until these land, the engine has too few overlapping
     days to report anything.
2. **Upstream, defensively:**
   - Pin the HealthLog image to a release instead of `:latest`:
     `HEALTHLOG_VERSION=v0.6.1` in `.env` (what runs today; their compose
     file already reads it).
   - Upgrade path tested end to end (2026-10-19, [`upgrading.md`](upgrading.md)):
     backup, rehearsal on a copy, deploy, rollback.
   - Add a nightly CI job that runs our contract check against
     `ghcr.io/anym001/healthlog:dev`, so a breaking schema change shows up
     the day it lands, before a release.
   - When a release ships #111 and #113: switch mood to
     `public.state_of_mind`, then run `healthlog rederive-sleep`.
   - A2 and A5 are optional now.
3. **B4 (M3) weather:** backfills the whole history, so it gives the engine
   data right away. It brings the first allowlisted outbound call (R5).
4. **B3 part 2 (M4):** the Track Shortcut (with day tags), offline PWA, spans.
5. **Design (B11):** collect feedback on the review page
   ([`design.md`](design.md)); next from the wireframes are evidence
   intervals (they need CIs from the engine), then Explore (3a).
6. **B5 follow-ups:**
   - distributed lag models
   - adjusted re-checks
   - **M6** within-day effects (coffee → steps over the next hours)

## Folding in upstream changes

**When:** on an upstream release, never from `dev` directly. A release is
worth taking when it fixes how data comes in (like #113 for sleep) or adds a
data type we read (like #111 for State of Mind). It can wait when it only
touches Grafana or HealthLog's own findings.

**Why it needs care:** we read HealthLog's tables directly, and its schema
changes for correctness, new data types and performance (#107). The
contract check is our early warning.

**How:** [`upgrading.md`](upgrading.md). In short:
`RUN="<re-derives>" companion/scripts/upgrade_rehearsal.sh <tag>` on a copy
of the data, then `companion/scripts/deploy.sh healthlog <tag>` (fresh
backup, rehearsal again, pin, migrate, re-derive, verify). `restore.sh` is
the tested way back. Read the release notes and
`git log <old>..<new> -- backend/migrations` first.
5. Merge `upstream/main` into the fork only if we want their files in the
   repo. The Companion doesn't need it, since it runs their published image.

**If we ever need to change HealthLog itself** and upstream won't take the
change, we build our own HealthLog image from the fork's `backend/` in our
own CI and point `docker-compose.yml` at it. From then on, every upstream
release is a merge we do ourselves, which is why this is the last resort.

Upstream PRs, when we choose to send one: branch from `upstream/dev`, one
topic per PR, their conventions (`CONTRIBUTING.md`).
