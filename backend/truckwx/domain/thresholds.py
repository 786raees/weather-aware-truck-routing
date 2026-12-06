"""Every number from the brief and every fixed project decision, defined once (rule.md §7).

No other backend or frontend file re-types these values. Bands are lower-bound inclusive;
the brief's "No Travel >" bounds for rain and snow are strict, so the top value stays Severe.
"""

from typing import Final

# Wind (sustained 10 m wind, mph, A-01): inclusive lower bound of each band.
WIND_MODERATE_MPH: Final = 25.0
WIND_HIGH_MPH: Final = 35.0
WIND_SEVERE_MPH: Final = 45.0
WIND_NO_TRAVEL_MPH: Final = 55.0

# Rain (liquid only, in/hr, A-02): inclusive lower bounds, then a strict No Travel bound.
RAIN_MODERATE_IN_HR: Final = 0.10
RAIN_HIGH_IN_HR: Final = 0.25
RAIN_SEVERE_IN_HR: Final = 0.50
RAIN_NO_TRAVEL_ABOVE_IN_HR: Final = 1.00

# Snowfall (in/hr): inclusive lower bounds, then a strict No Travel bound.
SNOW_MODERATE_IN_HR: Final = 0.5
SNOW_HIGH_IN_HR: Final = 1.0
SNOW_SEVERE_IN_HR: Final = 2.0
SNOW_NO_TRAVEL_ABOVE_IN_HR: Final = 3.0

# Load rules (cargo lb, A-04), strict ">" as the brief writes them.
LOAD_NO_TRAVEL_ABOVE_LB: Final = 30_000  # with wind in the Severe band
LOAD_SEVERE_ABOVE_LB: Final = 40_000  # with wind in the High band

# Accepted cargo weight (FR-03). The cap catches typos; it is not a legal limit.
LOAD_MIN_LB: Final = 0
LOAD_MAX_LB: Final = 80_000

# Gross weight of the truck profile used for routing, so routes fit any cargo (C-3).
TRUCK_GROSS_LB: Final = 80_000

# Checkpoint spacing along a route (FR-04).
CHECKPOINT_INTERVALS_MI: Final = (10, 25, 50)
DEFAULT_INTERVAL_MI: Final = 25

# Heatmap corridor half-width around the routes (A-11).
CORRIDOR_HALF_WIDTH_MI: Final = 30

# Share of UNKNOWN miles above which a recommendation is low confidence (FR-13).
LOW_CONFIDENCE_UNKNOWN_SHARE: Final = 0.10

# Ranking compares, and the summary and explanation show, miles and average risk at these
# decimal places, so floating-point noise cannot decide a ranking (FR-13).
MILES_DECIMALS: Final = 1
# The smallest nonzero mile amount shown or ranked: nonzero miles never round to zero.
MIN_SHOWN_MI: Final = 10**-MILES_DECIMALS
AVG_RISK_DECIMALS: Final = 2
# Forecast values are shown at these decimals: wind and gusts in mph, rain and snow in in/hr.
WIND_DECIMALS: Final = 1
PRECIP_DECIMALS: Final = 2
# A percentage drops float error below this many decimals before its half is rounded, so
# 60.3 of 600 mi (10.049999...% in floats) shows as 10.1%, like 10.05%.
PCT_NOISE_DECIMALS: Final = 9
# UNKNOWN miles are compared, shown and checked against the low-confidence bound as a
# percentage at this many decimals (FR-13, FR-14).
PERCENT_DECIMALS: Final = 1
# The smallest nonzero percentage shown: 0% and 100% only ever mean exactly that.
MIN_SHOWN_PCT: Final = 10**-PERCENT_DECIMALS

# The provider's route length and the polyline's own length may differ by this share before
# the route is flagged (FR-08); a route outside it is still served.
LENGTH_SCALE_TOLERANCE: Final = 0.005

# The destination gets its own checkpoint when it is more than this past the last N-mile
# mark; a closer destination replaces that mark instead of duplicating it (FR-08).
DESTINATION_MIN_GAP_MI: Final = 0.01

# The route's time profile must end within this many seconds of the provider's duration
# (FR-07: the last checkpoint's ETA is the arrival).
DURATION_TOLERANCE_S: Final = 1.0

# Global heatmap lattice (ADR-07): node (i, j) sits at (origin lat + i·step, origin lon + j·step).
HEATMAP_LATTICE_DEG: Final = 0.5
LATTICE_ORIGIN_LAT: Final = 24.0
LATTICE_ORIGIN_LON: Final = -125.0
