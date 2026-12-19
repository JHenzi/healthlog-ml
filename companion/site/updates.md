# Page updates

Newest first. Status is `pending` until the change is on henzis.com, then
`published YYYY-MM-DD`. See `README.md` for what belongs here.

## 2026-12 — Delete for good
Status: pending

Archiving a tracker or removing a tag keeps its history, on purpose. Now there
is also *Delete for good*, for a tracker, a day tag or a day's diary: the
entries go, and their copies in the event log are blanked in place, so nothing
can rebuild them; the log keeps only a note that something was purged, without
its name. Backups age out after 14 days. A test plants made-up values and text,
purges them, and checks every table of the database for them. Candidate for the
privacy section.

## 2026-12 — Changes from zero are reported, in days
Status: pending

"On 5 of the last 7 days, none in the 28 before" was never reported: a
percentage of nothing doesn't exist, so the engine called it 0% and its 15%
floor held it back. Yes/no changes are now sized and floored in days (a third
of the window's days must differ), and a count that starts from zero carries no
percentage at all. New validation tests plant such a change and check that one
or two stray days never fire. Candidate for the method section.

## 2026-12 — Discovery page: one card per pattern, certainty as its own word
Status: pending

The Discovery page now groups versions of one pattern (a rating's average and
its highest) into one card with the others a tap away, nothing hidden. Every
card gives certainty separately from strength (clear, likely, borderline) with
the false-alarm rate in plain words, and the run summary says how many of the
reported patterns to expect to be chance. Candidate for "What you see".

## 2026-12 — Discovery: trend removal fixed after an outside review
Status: pending

An outside review of the Discovery page caught day length "linked" to moods and
walking. The cause was in the trend removal: weekday averages came off before
the trend, leaving a 7-day sawtooth, and the rolling mean lagged at the ends of
every series. The engine now removes a local straight-line trend first, leaves
out series that are all trend (day length), and drops events with under 8 days
(a holiday finding rested on 2). New validation tests plant each failure. On the
real data the false day-length and holiday findings are gone, while the
stronger links got clearer. Candidate for
the method section ("how it stays honest").

## 2026-11 — Trends, "Worth noticing" pins and an earned push (PR #77)
Status: pending

The Companion now shows Trends (direction only: up or down, never good or bad),
pins signals that are worth noticing, and sends a push only when a signal has earned
it. The signal bars were validated on noise before shipping. Candidate for the
"What you see" section and the Roadmap (move from Next to Now/shipped).
