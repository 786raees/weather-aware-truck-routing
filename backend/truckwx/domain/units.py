"""Unit conversion factors, each defined once (rule.md section 6).

Internal units are miles, mph, inches/hour, pounds and seconds. Clients convert provider
units with these constants and nothing else.
"""

from typing import Final

METERS_PER_MILE: Final = 1609.344  # international mile, exact by definition
KILOGRAMS_PER_POUND: Final = 0.45359237  # avoirdupois pound, exact by definition
POUNDS_PER_KILOGRAM: Final = 1 / KILOGRAMS_PER_POUND
SECONDS_PER_MINUTE: Final = 60
MINUTES_PER_HOUR: Final = 60
SECONDS_PER_HOUR: Final = 60 * SECONDS_PER_MINUTE
SECONDS_PER_DAY: Final = 24 * SECONDS_PER_HOUR
