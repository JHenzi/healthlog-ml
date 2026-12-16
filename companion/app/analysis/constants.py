"""Engine tunables. Changing one changes what counts as a finding, so the stats suite pins their effect."""

from __future__ import annotations

# Benjamini-Hochberg target over the whole family (all features x lags x horizons, R8).
FDR_Q = 0.10

# Day-level relationships.
LAGS = (0, 1)  # same day; exposure today -> outcome tomorrow (both directions are tested)
MIN_PAIRED_DAYS = 21  # overlapping days a continuous pair needs
MIN_GROUP_DAYS = 8  # days in each group (with / without) for a yes/no exposure
RHO_FLOOR = 0.25  # |Spearman rho| below this is never reported, however small p is
CLIFF_FLOOR = 0.25  # |Cliff's delta| floor for yes/no comparisons
TREND_WINDOW_DAYS = 28  # centred rolling mean removed as the slow trend
TREND_MIN_PERIODS = 7
# A series whose residual (trend and weekday profile removed) keeps less than this share of its spread is all trend
# (day length: 2.4%; the next smoothest, temperature, keeps ~40%). It has no day-to-day movement to link, so it
# sits out the relationship tests; its changes over weeks and months are still reported.
TREND_ONLY_SHARE = 0.10
# Autocorrelation lags summed for the effective sample size. One lag was measurably too optimistic on
# autocorrelated noise (11% false positives at p<.05); ten lags are calibrated (~5%), see tests/stats.
NEFF_MAX_LAG = 10

# Week / month changes: recent window vs the window before it.
CHANGE_HORIZONS = {"week": (7, 28), "month": (28, 56)}  # recent days, baseline days
CHANGE_MIN_FRACTION = 0.7  # each window needs at least this share of its days observed
CHANGE_PCT_FLOOR = 15.0  # % change floor
CHANGE_CLOCK_FLOOR_MIN = 30.0  # clock-time series (bedtime): shift floor in minutes, since % has no meaning there
CHANGE_CLIFF_FLOOR = 0.33

# Weekday rhythm.
WEEKDAY_MIN_PER_DAY = 4
WEEKDAY_ETA2_FLOOR = 0.06  # Kruskal-Wallis effect size (~"medium")

# Distributed lags: a feature's link to another spread over days 0..DLM_MAX_LAG, as one smooth curve (Almon
# polynomial of DLM_DEGREE) and one test per ordered pair. Every analysed feature is tried on both sides (R17: no
# list of "exposures"). Only curves that peak at DLM_MIN_PEAK days or later are reported: same-day and next-day
# links are the day-level tests' job.
DLM_MAX_LAG = 7
DLM_DEGREE = 2
DLM_MIN_DAYS = 56
DLM_MIN_PEAK = 2
# The curve model's own trend: straight pieces joined every DLM_TREND_KNOT_DAYS days, so a drift that bends (day
# length near the solstice, a habit that rises then levels off) isn't left in for the lags to pick up.
DLM_TREND_KNOT_DAYS = 28

# Adjusted re-check of reported relationships: does a link survive once the series reported as linked to both
# sides are allowed for? The data picks them (R17), at most ADJUST_MAX_DRIVERS, the most strongly linked first. Not
# new tests (no p-values join the FDR family): a robustness reading of findings already reported.
ADJUST_MAX_DRIVERS = 3
ADJUST_EXPLAINED_SHARE = 0.5  # adjusted |rho| below this share of the unadjusted one, and unclear: "explained"

# Likely ranges shown with every finding (design 1b/1c).
INTERVAL_LEVEL = 0.95

# Wording thresholds for |rho| / |delta|.
STRENGTH_BANDS = ((0.5, "strong"), (0.3, "moderate"), (0.0, "weak"))
