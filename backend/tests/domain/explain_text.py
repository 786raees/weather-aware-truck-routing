"""Parse the numbers out of the FR-14 explanation sentences (STORY-05 AC 11, STORY-09 AC 9).

Each pattern matches one reason template in full; the tests compare the numbers it captures
with the shown summary values, in the domain and in the `/assessments` response.
"""

import re

from truckwx.domain.explain import LEVEL_NAMES
from truckwx.domain.risk import RiskLevel
from truckwx.domain.units import MINUTES_PER_HOUR

NUM = r"[\d,]+(?:\.\d+)?"
DURATION = r"(?:(?P<{0}h>\d+) h (?P<{0}m>\d{{2}}) min|(?P<{0}only>\d+) min)"
TIME = r"(?P<time>\w{3} \d{1,2}:\d{2} [AP]M [A-Z]{3,4}), (?P<cause>[a-z ]+)"
TRADE_OFF = (
    rf"(?:Route (?P<tw>[A-Z]) is {DURATION.format('lg')} longer\."
    rf"|Route (?P<fw>[A-Z]) is also {DURATION.format('fa')} faster\."
    rf"|Both take {DURATION.format('bo')}\.)"
)
MILES_REASON = re.compile(
    rf"Route (?P<lo>[A-Z]) has (?P<lost>{NUM}) mi rated (?P<level>[A-Za-z ]+), "
    rf"first at mile (?P<mile>{NUM}) \({TIME}\), against (?P<won>{NUM}) mi on "
    rf"Route (?P<w>[A-Z])\. {TRADE_OFF}"
)
AVG_REASON = re.compile(
    rf"Route (?P<lo>[A-Z]) has an average risk of (?P<lost>{NUM}) against (?P<won>{NUM}) on "
    rf"Route (?P<w>[A-Z]), and reaches (?P<level>[A-Za-z ]+) at mile (?P<mile>{NUM}) "
    rf"\({TIME}\)\. {TRADE_OFF}"
)
NO_FORECAST_REASON = re.compile(
    rf"Route (?P<lo>[A-Z]) has no forecast for any of its miles\. {TRADE_OFF}"
)
DURATION_REASON = re.compile(
    rf"Route (?P<lo>[A-Z]) has the same weather risk and is {DURATION.format('dr')} longer\."
)
NUMBERLESS_REASON = re.compile(
    r"Route [A-Z] has the same weather risk (?:and is under a minute longer|and travel time "
    r"as Route [A-Z], which is listed first)\."
)
COVERAGE_REASON = re.compile(
    r"Route (?P<w>[A-Z]) has (?P<wp>\d+(?:\.\d)?)% of miles without forecast "
    r"\(Route (?P<o>[A-Z]): (?P<op>\d+(?:\.\d)?)%\)\."
)
LEVELS = {LEVEL_NAMES[level]: level for level in RiskLevel}


def num(text: str) -> float:
    return float(text.replace(",", ""))


def minutes(match: re.Match[str], prefix: str) -> int | None:
    if match[f"{prefix}only"] is not None:
        return int(match[f"{prefix}only"])
    if match[f"{prefix}h"] is not None:
        return int(match[f"{prefix}h"]) * MINUTES_PER_HOUR + int(match[f"{prefix}m"])
    return None
