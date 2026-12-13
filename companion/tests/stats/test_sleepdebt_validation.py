"""Sleep need, validated on synthetic nights (docs/sleep-debt.md §8, R4). ``STATS_SEEDS`` (default 20) sets the
datasets per check.

The planted world: a need of 7.5 h, night-to-night noise of σ = 40 min, 10% of nights missing, and random
1–3-night deficit stretches (1.5–2.5 h short). After a stretch, each night sleeps extra in proportion to the debt
still owed (30% of it, plus a little, at most 1.5 h) until it's repaid: the rebound shape §4.3's v2 model assumes
(``actual = need + k · recent_debt``). Rebound nights outnumber the short ones, so a plain median runs high;
leaving the rebound nights out (§4.1 step 2) is what pulls it back.

Finding while building (2026-12-10): if a rebound is instead just 1–2 long nights, independent of the debt, the
exclusion pulls the median *low* (it drops nights above it and keeps the deficits below it). See the doc, §4.1.
"""

from __future__ import annotations

import datetime as dt
import os
import random
import statistics

from app import sleepdebt

SEEDS = range(int(os.environ.get("STATS_SEEDS", "20")))
NEED = 7.5
NOISE_H = 40 / 60
TOLERANCE_MIN = 15
NIGHTS = 120


def planted(seed: int) -> tuple[dict[dt.date, float], dt.date]:
    rng = random.Random(seed)
    start = dt.date(2026, 1, 1)
    out: dict[dt.date, float] = {}
    left = 0
    owed = 0.0
    for i in range(NIGHTS):
        if left == 0 and owed < 0.25 and rng.random() < 0.08:
            left = rng.randint(1, 3)
        if left:
            delta = -rng.uniform(1.5, 2.5)
            left -= 1
            owed -= delta
        elif owed >= 0.25:
            delta = min(1.5, 0.3 * owed + 0.3)
            owed -= delta
        else:
            delta, owed = 0.0, 0.0
        if rng.random() >= 0.10:
            out[start + dt.timedelta(days=i)] = NEED + delta + rng.gauss(0, NOISE_H)
    return out, start + dt.timedelta(days=NIGHTS)


def _errors(exclude_rebound: bool) -> list[float]:
    out = []
    for seed in SEEDS:
        nights, day = planted(seed)
        need = sleepdebt.learned_need(nights, day, exclude_rebound=exclude_rebound)
        assert need.hours is not None
        out.append((need.hours - NEED) * 60)
    return out


def test_the_learned_need_lands_within_15_minutes_of_the_planted_need():
    errors = _errors(exclude_rebound=True)
    within = sum(abs(e) <= TOLERANCE_MIN for e in errors) / len(errors)
    assert within >= 0.95, f"only {within:.0%} of seeds within ±{TOLERANCE_MIN} min"


def test_without_the_rebound_rule_the_need_runs_high():
    """Documents why §4.1 step 2 exists: rebound sleep inflates a plain median."""
    kept = statistics.mean(_errors(exclude_rebound=False))
    excluded = statistics.mean(_errors(exclude_rebound=True))
    assert kept > 0
    assert abs(excluded) < kept
