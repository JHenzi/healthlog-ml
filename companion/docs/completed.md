# Completed

Finished work moved out of [`next-steps.md`](next-steps.md) so the queue
stays short. Newest first, grouped by month. Each entry keeps its date, the
fork PR where there is one, and the doc that holds the detail. The milestone
checklist is still [`plan.md`](plan.md); the strategy is
[`roadmap.md`](roadmap.md).

## December 2026

The ranked queue (next-steps §4.0), wave 1 and the start of wave 2. V and S
are the value and size guessed when it was ranked on 2026-12-17.

| # | Item | V | S | Done |
|---|---|---|---|---|
| 12 | **Sleep need: rebound rule on live nights** | 5 | 2 | 2026-12-19 (#97): no measurable rebound on live nights; the rule adds 4 min on average (10 at most), and in a no-rebound world it corrects slightly rather than inflating. A data-driven gate matched it without beating it, so rule kept ([`sleep-debt.md`](sleep-debt.md) §4.1, §11 item 5). The v2 regression (§4.3) stays open. |
| 11 | **Purge a tracker or tag** (M11, risks.md E5) | 5 | 2 | 2026-12-19 (#96): `app/purge.py` redacts the entries' events in place (op `redacted`, empty payload) plus one nameless `purge` event, and drops every derived row (observations, tracker and earlier versions, features, insights, settings, log-only tokens); *Delete for good* on the tracker page (typed name), the tag list (removed tags too) and a day's diary; `companion purge-tracker` / `purge-tag` / `purge-diary`; migration 0011. Background: removing a tag or archiving a tracker keeps its history (fixed 2026-10-20: removed tags used to vanish from the analysis, archived trackers kept getting zeros). |
| 10 | **Repo root tidy** | 2 | 1 | 2026-12-19: `healthlog-ml-favicon-AIgenerated.jpg` and `Discovery engine fixes.md` moved to the git-ignored private folder (the icon's source is in `docs/design/icon-source.jpg`); agent worktrees ignored. |
| 9 | **Upstream PR: A2 registry entries** | 4 | 2 | 2026-12-19: anym001/healthlog#156 curates `alcohol_consumption` and `underwater_temperature` (a daily *sum* of temperatures; now avg). Water and mindful minutes were already curated. |
| 8 | **Upstream issue: catch-up syncs store a night twice** in `sleep_sessions` | 5 | 1 | 2026-12-19: anym001/healthlog#157, asked as a question, with synthetic examples (28 overlapping same-source pairs of 113 since Default; his `sleep_nightly` copes, raw sums don't). |
| 7 | **Day tags over the API** | 4 | 1 | 2026-12-19 (#93): `POST /api/log/day_tags/tag` (scope `log:day_tags` or `all`; picks or unpicks a listed tag, today by default, `client_id`-safe, spoken `message`); `GET /api/trackers` lists the tags ([`api.md`](api.md)). Lets the Shortcut log tags too. |
| 6 | **Day rating next to the score on `/good-days`** | 5 | 1 | 2026-12-19 (#93): a Rating column beside each score in the grid (blank when unrated), and from 21 days with both a rank correlation of score vs rating with its *n* and strength. |
| 5 | **Zero-baseline changes never reported** (`engine._changes`, `pct = 0`) | 7 | 2 | 2026-12-18 (#91): yes/no changes and changes from 0 on every earlier day are sized and floored in days (Cliff's δ ≥ 0.33, a third of the window's days), with no % at all from zero; two constant windows that differ (7 of 7 after 0 of 28) are no longer skipped as flat ([`analysis-engine.md`](analysis-engine.md), *Changes in days*). |
| 4 | **Hardening guide** for people who install this | 6 | 1 | 2026-12-19 (#92): README *Securing it*: the defaults, then a 9-step checklist (tailnet grants, HealthLog's `0.0.0.0` ports and Docker bypassing ufw, token scopes, lost device, backups). |
| 3 | **Parallel-safe tests** | 4 | 1 | 2026-12-18 (#89): `TEST_DB=companion_<slice>_test companion/scripts/test.sh` (default `companion_test`, must end in `_test`), so two worktrees can test at once on the same `healthlog-testdb`. |
| 2 | **TimescaleDB 2.31 → 2.32.1** (upstream #145) | 5 | 2 | 2026-12-19 (#94): `deploy.sh database`, move and rollback rehearsed, live in about two minutes; PostgreSQL 16.16. Tests and CI follow. |
| 1 | **Sync `upstream/dev`** (26 commits since #138: Grafana 13.3.2, Python deps, CI, README, and our own #148/#149 back) | 8 | 2 | 2026-12-18 (#90): clean merge up to upstream #154, no migrations, HealthLog image on Python 3.15; rehearsal on the 12-18 backup: rows unchanged, contract ok. |

Also in December:

- **Sleep debt** (roadmap B21, 2026-12-10, [`sleep-debt.md`](sleep-debt.md)):
  Overview card, `/sleep-debt`, evening and paid-back pushes,
  `GET /api/sleep-debt`.
- The outside review in `Discovery engine fixes.md` is fully worked through
  (D3a–c in roadmap.md; D3d is next-steps §4.0 item 14).

## November 2026

- **Move the database to TimescaleDB 2.31** (2026-11-18): `deploy.sh
  database`, rehearsed move and rollback; tests and CI on 2.31 too
  ([`upgrading.md`](upgrading.md), *Moving the database engine*).
- **Sleep timing, piece 1** (roadmap B19, 2026-11-17): sleep timing features
  as clock times (reflection-and-prediction.md §4d).
- **The fork's front page is `.github/README.md`** (2026-11-17), so the
  Companion leads on the fork's page while upstream's README stays untouched
  (R1).
- **Catch-up syncs doubled a night's sleep** (2026-11-14, widened
  2026-11-18, fixed in the Companion): HealthLog keys `sleep_sessions` on
  (sleep_end, source), so a night sent once cut off at sync time and again in
  full was stored twice and summed (4.5 h + 5.8 h into 10 h). First rule: skip
  a session that lies inside a longer one from the same source (3 of 60 rows).
  A re-capture can also start *and end* later (04:48–12:14 plus 06:53–12:54),
  which containment missed (11-18 read 11 h 33 min against Grafana's
  6 h 24 min). The rule is now "overlaps a session from the same source with
  more total sleep"; it fixed 5 nights. Upstream's `sleep_nightly` keeps one
  row per day instead, which also drops naps. Raised upstream as #157.
- **Overview reworked** (2026-11-14, Joe): ratings, yesterday vs usual,
  yesterday's score, one Momentum card (momentum, worth noting and worth
  exploring together), then *Today was…* with the diary. *Data for analysis*
  hides once all of the last 30 days have something logged. **Reviewing is
  implied**: any entry checks the day in (R7 updated); the "Mark reviewed"
  button is gone. Still to watch: next-steps §4.5.
- **The look-back hides the evening answer** (B16, 2026-11-13), and
  yesterday's good-day score is hidden too until the look-back is in.
- **Momentum** (roadmap B18, 2026-11-13, `app/momentum.py`): a streak against
  your own 30-day median, as workout runs and weekly counts, activity above
  your usual or up on the week before; encouragement only.
- **Trends and signals** (roadmap B20, 2026-11-25): *Worth noticing* on the
  Overview, the Trends page, *Pin to Overview*, an 11:00 push only when
  something new clearly changes.
- **Earlier discoveries** (roadmap B17, 2026-11-04): a discovery that drops
  under the FDR bar on a rebuild is listed for 90 days instead of vanishing
  (seen 2026-11-04: 1 discovery at 12,093 tests, 0 at 12,101). History starts
  with migration 0009; the two lost this autumn aren't backfilled.
- **Editable history** (2026-11-04, Joe): each entry in a tracker's History
  has **edit** (day, time, value; `POST /entries/{id}/edit`), which appends an
  `edit` event, so the original stays in the log and derived tables still
  rebuild from it. One-value-a-day kinds can't be moved onto a day that has a
  value. (Tag edits and the API edit are still open.)
- **Fixed 2026-11-04** (fork PR #65, which also carried the rename, the icon
  and the README tour):
  - *Rebuild on Discovery sent you to My Metrics.* It now returns to the page
    it was pressed on (only `/insights` or `/metrics`, never an outside URL),
    and on Discovery it's a quiet "Run it now" under the last run.
  - *My Metrics was tables of numbers.* Redone with the Good days colours:
    tiles, day squares for counts and tags (no more 0/1 lines), one mood
    chart, Health and sleep first. Metric detail: coloured calendar and
    weekdays. The glance treatment on Metrics, done the same day.
  - *Shortcuts never reached the Companion.* The Connect page said `http://`
    on the HTTPS-only port behind `tailscale serve`; it now follows a trusted
    proxy's `X-Forwarded-Proto`.
  - *Shortcuts were hard to build.* The Connect page gives a paste-ready
    prompt for Shortcuts' AI builder, named "Snap a …" for Siri. The body
    example no longer suggests sending `time` (the server stamps now).
  - *An amount without a value was refused.* Over the API it now logs 1, like
    a count, and a missing number says so in the error Siri speaks.

## October 2026

- **Security baseline** (2026-10-31). Measured with pip-audit, gitleaks,
  zizmor, Trivy and a TCP probe from each container. `python-multipart`
  bumped past its six advisories; the database, HealthLog, Grafana and the
  Companion moved to an internal network with `*-edge` forwarders, proved on
  each deploy by `scripts/check_egress.sh`; Dependabot alerts, security
  updates, CodeQL and private vulnerability reporting on; our own
  `.github/dependabot.yml` for `/companion`; `companion-security.yml`
  (pip-audit, gitleaks, weekly); ruff `S` rules; base image pinned by digest;
  Grafana 11.6.16 (with its plugin preinstall off: the internal network caught
  it calling grafana.com). CodeQL's first scan found one real bug, a `/\\`
  bypass in `_back()`, fixed; its other redirect and logging alerts are false
  positives, dismissed with a reason. What's still open is in next-steps
  §4.5.
- **Coffee and beer counted as water (#45)** (2026-10-29): Water Llama writes
  each drink to Apple Health twice, as caffeine or alcohol and as a water
  sample at the same instant (about +71 mL per 50 mg of caffeine, −142 mL per
  standard drink). Those samples are now their own series, *Water from
  coffee* and *Water from alcohol* (`hl.dietary_water_from_<drink>`, in the
  drink's family), and *Water* holds plain water only; the three add up to
  Apple Health's total. HealthLog's own daily sum (Grafana) still mixes them.
- **Workout names (upstream #126)** (merged 2026-10-29, synced the same
  day): he keeps the hand-kept map, no fallback to Apple's label (a slugged
  label would split series when the phone language changes); `healthlog
  audit` lists unmapped names under "Unmapped workouts". His #127 adds
  `healthlog rederive-workout-types`, run once after the deploy. The two lines
  in our `config/config.yaml` (`workouts.type_map`) are now redundant and
  harmless.
- **Workouts HAE automation** (2026-10-28), with workout metrics and route
  data on.
- **Reminders at 10 AM and 7 PM** (2026-10-22, `app/push.py`,
  `app/reminders.py`, the courier in `collector/collector.py`, README
  *Reminders*): Web Push for the Home Screen app, opt-in like the weather (R5,
  privacy.md), VAPID keys in `.env`.
- **Installable web app** (2026-10-21, `app/pwa.py`, `web/static/sw.js`,
  README *On your iPhone*): full screen from the Home Screen, saved page
  copies with a "Saved 9:42 · checking for updates…" note, a loading bar, and
  versioned static files. (The offline queue is still open.)
- **Day rating** (2026-10-21): "How was today?" in the evening and the look
  back the next morning, on the Overview.
- **Weather** (M3, 2026-10-20; Cincinnati, since 2026-07-15) and the
  **almanac** (`app/almanac.py`): day length, public holidays, the moon and
  days until the next holiday (R17: no run-up window). Weather and the almanac
  have their own groups on My Metrics.
- **Good-day score and best days** (2026-10-20, `app/goodday.py`,
  analysis-engine.md): Overview card and `/good-days`.
- **Streaks and records** (2026-10-20): "Worth noting" on the Overview
  (`app/highlights.py`): tracker streaks (3+ days), quiet runs (7+ recorded
  days), and records over 60+ days of data.
- **Grafana telemetry** turned off in `compose.local.yml` (2026-10-20;
  upstream #120 documents the variables but doesn't ship our Grafana).
- **Distributed lag models** (2026-10-19, analysis-engine.md, *Links spread
  over days*): every ordered pair since 2026-10-20 (R17).
- **Adjusted re-check** (2026-10-19): since 2026-10-20 it allows for the
  series the run found linked to both sides, not a fixed list (R17).
- **Evidence intervals** (2026-10-19): likely ranges (analysis-engine.md).
