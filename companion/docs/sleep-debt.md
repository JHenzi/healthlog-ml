# Sleep debt: "hey, you're behind" (roadmap B21)

*Owner's ask, 2026-12-10. **Built 2026-12-10** (v1, this doc's §4.1–§8); §9 is
later. What the build changed or decided against the spec is in
[§12](#12-as-built-notes-2026-12-10).*

Code: `app/sleepdebt.py` (pure math, words and the push decision),
`app/sleepdebt_load.py` (series, settings, card, push send),
`app/web_sleepdebt.py` (`/sleep-debt` page and settings form),
`web/templates/_sleep_debt.html` (Overview card), `GET /api/sleep-debt`.

## 1. What it is

A running total of the sleep you owe your body, measured against **your own
learned sleep need**, never a generic 8 hours. When the total passes a line
you set, the Companion says so once, in the evening, with one concrete thing
to do tonight ("asleep by 22:40 gets about 45 min back").

It is **presentation, not analysis**, like Momentum (B18) and Worth noticing
(B20). It doesn't join the FDR family. Debt is a fixed function of
`sleep.total_h`, so it's linked to sleep by definition, and the engine must
not "discover" that the two go together. R17 allows an opinionated UI. The
threshold and the nudge belong to the UI, and the user sets them.

**Out of scope:** a second battery. HealthLog already computes Body Battery
(`body_battery_intraday`, read through `upstream.energy_day_rows`). The card
shows it next to the debt and doesn't rebuild it. A two-process
(Borbély S + C) alertness curve is a possible later piece (§9).

## 2. Rules that apply (from `companion/CLAUDE.md`)

- **R1:** touch only `companion/**`, plus the allowed paths.
- **R3:** sleep comes through `app/upstream.py`. Reuse `sleep_day_rows` and
  `sleep_session_rows`. Add no new query against `public`.
- **R4:** synthetic data only in tests and docs.
- **R7:** a missing night is missing, not 0 h and not short.
- **R10:** no *causes / because / leads to*, nothing diagnostic.
- **R13:** every number carries its evidence: nights used, and how the need
  was learned.
- **R14:** wake dates follow the Companion's day boundary. Clock times are
  wall-clock (`clock.wall_minutes`). Never add 24 h to get "tomorrow".
- **R16:** one source per night, the same pick as `features.sleep_features`
  (the source with the most total sleep that wake date).
- **R18:** a new `/api` route ships with its `docs/api.md` entry.

## 3. Inputs

Per wake date `D`, from what the Companion already has:

| Input | From | Notes |
|---|---|---|
| `actual[D]` | `sleep.total_h` (`features.sleep_features`) | asleep hours, naps included, as the sleep totals count them |
| `wake[D]`, `bedtime[D]` | `sleeptiming.timing_features` | main sleep only |
| `awake_in_bed[D]` | `SleepDayRow.awake_h` | for the lights-out time (§6) |
| energy low/high | `upstream.energy_day_rows` | shown only, if present |

All of these are read from the `daily_features` cache the refresh builds from
those upstream rows (`sleep.total_h`, `sleep.wake_time`, `sleep.awake_h`,
`energy.low`, `energy.high`), so the one-source pick is the sleep totals' own
(R16) and there is no new query against `public` (R3).

Apple Health has no sleep before 2026-09-24, so expect about 75 nights at
first build. The design has to work at that size and get sharper as history
grows.

## 4. Sleep need (learned)

### 4.1 v1 estimator: median of non-rebound nights

For a date `D`, use **only nights before `D`** (no look-ahead), up to the last
`NEED_WINDOW = 90` recorded nights:

1. `N0` = median of `actual` over the window.
2. Mark **rebound nights**: any night whose 3 previous recorded nights include
   at least 2 below `N0 − 0.5 h`. Rebound sleep runs long after a deficit and
   would inflate the need.
3. `need` = median of the nights that aren't rebound nights.
4. Need at least `NEED_MIN_NIGHTS = 28` non-rebound nights. With fewer, there
   is **no need and no debt**. The card shows "Learning your sleep need:
   n of 28 nights".
5. Round to 5 minutes for display, and keep full precision for the math.

Why the median: the owner keeps no fixed alarm schedule, so most nights are
unconstrained, and their typical length is a fair read of need. The
estimator excludes the nights that are distorted on purpose and nothing else.

**What validation showed (2026-12-10).** Step 2 helps only when a rebound
lasts longer than the deficit before it. In the validation world (rebound
sleep proportional to the debt still owed, as §4.3's model assumes) a plain
median runs about +5 min high and the rule halves that (+2.4 min). The v1
estimate lands within ±15 min in exactly 95% of 200 seeds, right at the bar.
In a world where a rebound is just 1–2 long nights regardless of the debt,
the rule pulls the median **low** (−4 min, 92% within ±15 min, against 95%
for a plain median), because it drops nights above the median and keeps the
deficit nights below it. Which world the owner's nights resemble is
unmeasured; the v2 regression (§4.3) is the way to find out.

**Measured on live nights (2026-12-19), rule kept.** On 86 nights
(2026-09-24 → 12-19) the owner's nights show no rebound: the 22 nights the
rule marks ran a median 6 min *under* the window's median (36% above it),
the debt owed doesn't predict the next night (Spearman ρ −0.02, n 22;
regression slope −0.04 h per h owed, p 0.92, n 81), and after a long night
the next two mostly stayed short. The rule moves the need up by 4 min on
average over the last 60 days (10 min at most), because the nights it drops
are often short ones still inside a short stretch.

A third synthetic world settles whether that's a bias: deficit stretches with
**no rebound**. There every median reads low (the deficits pull it down):
plain −8.2 min, the rule −7.1 min, so dropping marked nights corrects a
little rather than inflating. We also tried a gate that turns the rule on only
when the marked nights run longer than ordinary ones (one-sided Mann-Whitney,
p < 0.05, short nights left out of both groups). Over 200 seeds per world it
opened 52% (debt rebound), 62% (short rebound) and 7% (no rebound), and its
error matched the plain rule's in the first two worlds (+2.7 vs +2.4,
−5.6 vs −5.7 min) and was slightly worse in the third (−8.4 vs −7.1). It
can't tell the debt-rebound world (where the rule helps) from the
short-rebound one (where it hurts), so it wasn't built. Revisit with the v2
regression (§4.3).

### 4.2 Override

A setting `sleep_need_h` (empty by default). When set, it replaces the
learned value everywhere, and the card says "Sleep need: 7 h 30 m (set by
you; learned: 7 h 40 m)". The setting is clearly labelled, so it never
passes as a measurement (R13). An override also ends the learning state.

### 4.3 v2, later (behind R8-style validation)

Rebound regression, as Rise describes it: fit `actual[n] = need + k ·
recent_debt[n] + ε` over the window, and take the intercept as need. Build
it only once v1 has been running for a while, and only if it beats v1 on the
synthetic suite (§8), including the "short rebound" world above.

## 5. Debt

For date `D`, look back over the last `DEBT_NIGHTS = 14` wake dates (`D`,
`D−1`, … `D−13`), with `i = 1` for night `D`:

```
gap_i      = need − actual_i                 (shortfall > 0, surplus < 0)
credit_i   = gap_i            if gap_i > 0
             SURPLUS_CREDIT · gap_i   otherwise      (SURPLUS_CREDIT = 0.5)
w_1        = 0.15
w_i        = 0.85 · r^(i−2) / Σ_{j=2..14} r^(j−2)   for i = 2..14, r = 0.9
debt[D]    = max(0, 14 · Σ_present w_i · credit_i / Σ_present w_i)
```

- **Weighted toward recent nights.** Last night counts 15%, and the 13 before
  it share 85%, decaying. With `r = 0.9`, the weights fall strictly.
- **Scaled to hours.** A steady 1 h shortfall every night reads 14 h, and a
  single 1 h short night reads about 2.1 h.
- **Repayment is slow.** Surplus sleep pays back at half rate, and the floor
  at 0 means no negative debt: you can't bank sleep.
- **Missing nights (R7)** drop out, and the weights renormalise over the
  nights present. With fewer than `DEBT_MIN_NIGHTS = 10` of the 14 present,
  there is **no value**. The card shows "Not enough nights recorded".
- The need used for `D` is the need estimated for `D` (§4.1), so a history
  never rewrites the past with today's need.

Also returned: `trend` = debt[D] − debt[D−1], and the 14 per-night gaps, for
the evidence view. All constants live at the top of `app/sleepdebt.py`, named,
with a one-line reason each.

## 6. "Tonight" line

When debt is above 0:

```
payback    = min(debt, PAYBACK_CAP_H)                       (PAYBACK_CAP_H = 1.0, to 5 min)
usual_wake = median wake[·] over the 28 nights ending on D (needs ≥ 14, as sleeptiming's "usual")
lights_out = usual_wake − need − payback − median awake_in_bed (same 28 nights)
```

Shown as "Asleep by **22:40** gets about **45 min** back." The usual wake time
is put on tomorrow's wall clock, then the hours are taken off as elapsed
time, so a DST night comes out right: on spring-forward night, 8 h 30 m
before 7:00 is 21:30, not 22:30. Lights-out is floored to 5 minutes. A target
after midnight is fine. With no usual wake time yet, there is no line.

## 7. Where it shows up

### 7.1 Overview card (`_sleep_debt.html`, just above Momentum)

| State | Shows |
|---|---|
| learning | "Learning your sleep need: n of 28 nights" |
| not enough recent nights | "Not enough nights recorded in the last 2 weeks (n of 14; it needs 10)" |
| below your line | "Sleep debt **2 h 10 m** ▼ 25 m", plus the need and your line |
| at or above your line | "You're behind: **6 h 20 m** ▲ 40 m", plus the tonight line |

Below that: HealthLog's energy reserve today (low–high), labelled as its
estimate, when it has one. The card is hidden while yesterday's look-back is
unanswered, like the good-day score: last night's sleep would sway it.
*The nights behind it ›* opens `/sleep-debt`: the 14 nights as bars (gap per
night, weight as opacity, a dashed box for no record), the same in words,
the need and how it was learned ("median of 61 nights, 6 rebound nights left
out"), and the settings. Icon `moon`; arrows show direction only.

### 7.2 Push ("hey, you're behind")

Through the existing push path (`reminders.send`, `app/push.py`), checked on
the jobs process's minute tick. At most one sleep-debt push a day and 3 in
any 7 days.

- **When:** `NUDGE_LEAD = 2.5 h` before tonight's lights-out (§6), so it
  moves with the owner's own schedule; up to 2 h late after downtime. With no
  lights-out time, the fallback time from settings (default 21:00).
- **Only if** debt ≥ the line **and** (it was under the line, or unknown, on
  some day since the last evening push, **or** it rose since yesterday),
  **and** last night's sleep has arrived, **and** HealthLog holds no
  unprocessed data (`freshness.py`). Never on stale data.
- **Text:** "You're about 6 h behind on sleep. Asleep by 22:40 gets about
  45 min back."
- **Paid back:** one morning push (07:00–12:00, once last night's sleep is
  in) when the debt drops under the line after being over it the day before:
  "Back under your line: sleep debt 4 h 30 m."
- Both open `/sleep-debt`, and both can be turned off in its settings.

### 7.3 Settings (on `/sleep-debt`; CSRF-protected form)

Stored as one row in `companion.settings` (key `sleep_debt`), like the
reminder times and pins, so no migration.

- `threshold_h`: default **5.0** (Rise's target range is under 5 h). A UI
  default the owner can change (0.5–40 h), not an analysis threshold.
- `need_h`: override, empty by default (§4.2), 3–14 h.
- `push`: on/off, default on.
- `fallback_time`: default 21:00.

### 7.4 API (R18)

`GET /api/sleep-debt`, scope `read`, documented in [`api.md`](api.md).
Optional `?date=YYYY-MM-DD` (wake date), defaulting to the latest complete
night (last night once it has arrived, else the newest on record).

## 8. Tests (synthetic only, R4)

- `tests/unit/test_sleepdebt.py`: weights; 0 / 14 h / 2.1 h; half-rate
  surplus and the floor; missing nights renormalise and 9 of 14 is no value;
  no look-ahead; learning under 28 nights; the override; lights-out after
  midnight and on spring-forward and fall-back nights; no usual wake time, no
  line; the one-source pick; settings; the push rules (lead time, fallback,
  flat, re-crossing, 3 a week, stale data, paid back).
- `tests/stats/test_sleepdebt_validation.py`: the planted 7.5 h need (§4.1's
  finding), at `STATS_SEEDS=200` too.
- `tests/security/test_sleep_debt.py`: the API refuses no token and `log:`
  tokens; the page and form need sign-in; the form needs CSRF and valid
  values; error text is escaped.
- `tests/integration/test_sleepdebt_db.py`: the Overview card in all four
  states, the evidence page, and the push: once, quiet the next evening while
  flat, never while last night is missing or when turned off.

## 9. Later, not now

- **v2 need estimator** (§4.3).
- **Sleep pressure / alertness curve:** two-process model (S rises while
  awake and falls asleep; C is circadian, phased from your usual midpoint),
  as a "how charged am I right now" line next to HealthLog's Body Battery.
  It needs validation against the owner's own ratings before it is shown.
- **Debt as an engine feature:** only if it's put in the `sleep` family, so
  pairs with `sleep.*` are skipped by definition. Decide after v1 has run.
- **Weekly summary line:** "Most behind on Tuesdays" belongs to the weekly
  push (B20 next).

## 10. Done when

- [x] `app/sleepdebt.py` (pure) plus unit and stats tests green, at
      `STATS_SEEDS=200` too.
- [x] Overview card in all four states. Evidence view.
- [x] Settings form (threshold, override, push on/off, fallback time); no
      table changed, so no migration.
- [x] Evening push plus the paid-back push, rate-limited, freshness-gated.
- [x] `GET /api/sleep-debt` plus its `docs/api.md` entry. Contract test green.
- [x] This doc in `companion/docs/`, B21 in `roadmap.md`, next-steps updated.
- [x] `ruff check . && ruff format --check .` and the path check pass.

## 11. Owner decisions (defaults built until answered)

1. Threshold: 5 h to start?
2. Should the "paid back" morning push exist, or only the evening nudge?
3. Push timing: tied to your lights-out time (default) or a fixed clock time?
4. Should naps count toward paying debt back? (Default yes, as the sleep
   totals count them.)
5. Keep the rebound rule (§4.1 step 2)? **Decided 2026-12-19: kept**, after
   measuring it on live nights (§4.1, "Measured on live nights").

## 12. As-built notes (2026-12-10)

Where the build went beyond, or differs from, the spec above:

- **Inputs from the features cache**, not fresh upstream calls (§3): same
  rows, same source pick, nothing new against `public`.
- **Settings live on `/sleep-debt`**, with no separate Settings page; push
  also needs reminders on (`/reminders`).
- **Card hidden until the look-back** is answered, as the good-day score.
- **Gate on unprocessed data:** besides last night having arrived, no push
  while HealthLog holds data the Companion hasn't refreshed from (it catches
  up within 15 minutes, inside the 2 h window).
- **"Crossed since the last push"** reads the debt for each day between the
  last evening push and today: a day under the line (or without a value)
  counts as a crossing.
- **Paid-back window** 07:00–12:00, counted in the same one-a-day, 3-a-week
  budget.
- **API extras:** `learned_need_h` and `need_min_nights`, so a Shortcut can
  show "set by you; learned …" and "n of 28".
- **The validation finding** in §4.1.
