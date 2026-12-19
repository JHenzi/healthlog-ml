"""Findings → plain-language sentences.

Association language only (R10): "tends to", "goes with", "is followed by";
never causal or diagnostic words, which the wording lint in the tests
enforces. Every sentence carries its evidence: the number of days and a
strength word (R13); the exact statistics are on the explain view.
"""

from __future__ import annotations

from collections.abc import Mapping

from ..clock import clock_text, is_clock, shift_text
from ..metrics_view import fmt
from ..today import fmt_hours
from .engine import FeatureMeta, Finding

# Calendar facts as events; each reads after "On days", "The day after" and "When".
ALMANAC_EVENTS = {
    "almanac.holiday": "it was a public holiday",
}
# The one tags tracker describes the day (``trackers.DAY_TAGS_KEY``); its tags read as "you tagged the day …".
DAY_TAG_PREFIX = "tracker.day_tags.tag."
WEEKDAY_NAMES = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")


def value(v: float, meta: FeatureMeta) -> str:
    if is_clock(meta.unit):
        return clock_text(v, meta.unit)
    if meta.unit == "h":
        return fmt_hours(v)
    return fmt(v, meta.unit)


def _lower(word: str) -> str:
    """'Stand' → 'stand'; acronyms and mixed words (VO2, REM, PM2.5) stay as they are."""
    return word.lower() if word[:1].isupper() and word[1:] == word[1:].lower() and word[1:].isalpha() else word


def name(meta: FeatureMeta) -> str:
    """A feature's label as it reads mid-sentence. Apple's metric names come in Title Case ("Stand Time"), so every
    word is lowered; a tracker's name is yours and may hold a name ("Walks with Sam"), so only its first word is."""
    words = meta.label.split(" ")
    if not meta.family.startswith("tracker"):
        return " ".join(_lower(w) for w in words)
    return " ".join([_lower(words[0]), *words[1:]])


def happening(feature: str, meta: FeatureMeta) -> str:
    """A yes/no feature as an event: 'you logged feeling anxious'."""
    if feature.startswith("mood.label."):
        return f"you logged feeling {feature.removeprefix('mood.label.').replace('_', ' ')}"
    if feature in ALMANAC_EVENTS:
        return ALMANAC_EVENTS[feature]
    if feature.startswith("mood.assoc."):
        return f"you logged a mood about {feature.removeprefix('mood.assoc.').replace('_', ' ')}"
    if ".tag." in feature and ": " in meta.label:  # a tag is labelled "<tracker>: <tag>"
        tracker, tag = meta.label.split(": ", 1)
        if feature.startswith(DAY_TAG_PREFIX):
            return f"you tagged the day “{tag}”"
        return f"you tagged “{tag}” on {name(FeatureMeta(tracker, family='tracker'))}"
    return f"{name(meta)} was logged"


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _days(on: int, known: int, span: int, recent: bool) -> str:
    """'2 of the last 7 days', or '2 of 5 recorded days in the last 7' when some days are unknown (R7)."""
    window = f"last {span}" if recent else f"{span} before"
    if known == span:
        return f"{on} of the last {span} days" if recent else f"{on} of the {span} days before"
    return f"{on} of {known} recorded days in the {window}"


# A tracker's per-day summary of a rating (mean, highest, strongest) exists only on days it was logged: never 0 on
# the other days (R7: missing is not zero). Such a link speaks only for those days, so the sentence says so.
LOGGED_ONLY_SUFFIXES = (".mean", ".max", ".max_intensity")


def logged_only(feature: str) -> bool:
    return feature.startswith("tracker.") and feature.endswith(LOGGED_ONLY_SUFFIXES)


def _evidence(f: Finding, meta: Mapping[str, FeatureMeta] | None = None) -> str:
    if f.n_a is not None and f.n_b is not None:
        days = f"{f.n_a} vs {f.n_b} days"
    else:
        days = f"{f.n} days"
    only = [name(meta[x]) for x in (f.a, f.b) if x and meta and x in meta and logged_only(x)]
    if only:
        days += f", only days with {only[0]} logged"
    return f"{days}, {f.strength}"


def association(f: Finding, meta: Mapping[str, FeatureMeta]) -> str:
    a, b = meta[f.a], meta[f.b]
    if f.method == "distributed_lag":
        direction = "higher" if f.effect > 0 else "lower"
        peak = f.details["peak"]
        return (
            f"Higher {name(a)} tends to be followed by {direction} {name(b)} over the next days, "
            f"most around {peak} days later ({_evidence(f, meta)})."
        )
    if f.method == "spearman":
        direction = "higher" if f.effect > 0 else "lower"
        if f.lag == 0:
            return f"Days with higher {name(a)} tend to have {direction} {name(b)} ({_evidence(f, meta)})."
        return f"Higher {name(a)} tends to be followed by {direction} {name(b)} the next day ({_evidence(f, meta)})."
    if f.method == "fisher":
        w, wo = f.details["rate_with"], f.details["rate_without"]
        when = "the next day" if f.lag else "on the same day"
        return (
            f"When {happening(f.a, a)}, {happening(f.b, b)} {when} on {w:.0%} of days, "
            f"against {wo:.0%} otherwise ({_evidence(f, meta)})."
        )
    # Mann-Whitney: one side is a yes/no event.
    higher = "higher" if f.effect > 0 else "lower"
    mw, mwo = f.details["median_with"], f.details["median_without"]
    if f.details.get("flag_side") == "a":  # event on day t, measure on t + lag
        cont = b
        lead = f"On days {happening(f.a, a)}" if f.lag == 0 else f"The day after {happening(f.a, a)}"
        return (
            f"{lead}, {name(cont)} tended to be {higher}: median {value(mw, cont)} vs {value(mwo, cont)} "
            f"({_evidence(f, meta)})."
        )
    cont = a  # measure on day t, event on t + lag
    if f.lag == 0:
        return (
            f"On days {happening(f.b, b)}, {name(cont)} tended to be {higher}: median {value(mw, cont)} vs "
            f"{value(mwo, cont)} ({_evidence(f, meta)})."
        )
    return (
        f"The day before {happening(f.b, b)}, {name(cont)} tended to be {higher}: median {value(mw, cont)} vs "
        f"{value(mwo, cont)} ({_evidence(f, meta)})."
    )


def change(f: Finding, meta: Mapping[str, FeatureMeta]) -> str:
    m = meta[f.a]
    d = f.details
    if d.get("yes_no"):
        on, base_on = d["recent_on"], d["base_on"]
        rate, base_rate = on / f.n_a, base_on / f.n_b
        trend = "up from" if rate > base_rate else "down from" if rate < base_rate else "as on"
        return (
            f"{_cap(happening(f.a, m))} on {_days(on, f.n_a, d['recent_days'], True)}, {trend} "
            f"{_days(base_on, f.n_b, d['base_days'], False)} ({_evidence(f)})."
        )
    if "shift_min" in d:
        return (
            f"{m.label} over the last {d['recent_days']} days averaged {value(d['recent_mean'], m)}, "
            f"{shift_text(d['shift_min'])} than the {d['base_days']} days before ({value(d['base_mean'], m)}; "
            f"{_evidence(f)})."
        )
    if d.get("from_zero"):  # no % exists from nothing at all: say so, in the series' own unit
        return (
            f"{m.label} over the last {d['recent_days']} days averaged {value(d['recent_mean'], m)}, "
            f"{'up' if d['recent_mean'] > 0 else 'down'} from 0 on every one of the {d['base_days']} days before "
            f"({_evidence(f)})."
        )
    above = "above" if d["pct"] > 0 else "below"
    return (
        f"{m.label} over the last {d['recent_days']} days averaged {value(d['recent_mean'], m)}, "
        f"{abs(d['pct']):.0f}% {above} the {d['base_days']} days before ({value(d['base_mean'], m)}; "
        f"{_evidence(f)})."
    )


def weekday(f: Finding, meta: Mapping[str, FeatureMeta]) -> str:
    m = meta[f.a]
    means = {int(k): v for k, v in f.details["means"].items()}
    hi, lo = f.details["high"], f.details["low"]
    if f.details.get("yes_no"):
        return (
            f"{_cap(happening(f.a, m))} most often on {WEEKDAY_NAMES[hi]} ({means[hi]:.0%} of them) and least on "
            f"{WEEKDAY_NAMES[lo]} ({means[lo]:.0%}) ({_evidence(f)})."
        )
    return (
        f"{m.label} is highest on {WEEKDAY_NAMES[hi]} ({value(means[hi], m)}) and lowest on "
        f"{WEEKDAY_NAMES[lo]} ({value(means[lo], m)}) ({_evidence(f)})."
    )


def sentence(f: Finding, meta: Mapping[str, FeatureMeta]) -> str:
    return {"association": association, "change": change, "weekday": weekday}[f.kind](f, meta)
