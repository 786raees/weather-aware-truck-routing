"""Corridor heatmap: 49 departure-anchored hours x 4 risk layers on lattice nodes (§3.5, §4).

The corridor is the union of `CORRIDOR_HALF_WIDTH_MI` buffers around the shown routes,
drawn in an equal-area projection (EPSG:5070), so a mile is a mile anywhere in the lower
48. Every node of the global lattice whose cell touches the corridor gets, for each offset
0…48 h after departure, the forecast hour that contains that instant, classified with the
user's load by the domain classifier: a heatmap colour means exactly what the same colour
means on a checkpoint (FR-19, FR-20).
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

import numpy as np
import numpy.typing as npt
import shapely
from pyproj import Transformer

from truckwx.clients import open_meteo
from truckwx.clients.errors import UpstreamRateLimited
from truckwx.domain.classify import classify, classify_rain, classify_snow, classify_wind
from truckwx.domain.explain import shown_gust, shown_variable
from truckwx.domain.forecast import HourlySeries, floor_hour_utc, hour_weather
from truckwx.domain.lattice import nearest_node, node_position
from truckwx.domain.risk import Classification, Driver, RiskLevel, UnknownReason
from truckwx.domain.sampling import sample_route
from truckwx.domain.thresholds import CORRIDOR_HALF_WIDTH_MI, HEATMAP_LATTICE_DEG
from truckwx.domain.units import METERS_PER_MILE
from truckwx.services import quota
from truckwx.services.deadline import Deadline
from truckwx.services.weather import Failure, Priority, cache_key, get_series, unfetched

# A step serves at most this many nodes (ADR-07): a cold corridor this size fits the free
# tier's 420-call heatmap share of one minute.
HEATMAP_MAX_NODES: Final = 400
# Finest first; each keeps every other node of the one before, so cache keys are shared.
LATTICE_STEPS: Final = (HEATMAP_LATTICE_DEG, 2 * HEATMAP_LATTICE_DEG, 4 * HEATMAP_LATTICE_DEG)
SLIDER_HOURS: Final = 48  # FR-20: offsets 0…48 h after departure, 49 positions
CORRIDOR_SIMPLIFY_MI: Final = 0.5
# Simplifying picks among a buffer arc's nearly equidistant vertices by their last bits, which
# differ between platforms' maths libraries; snapped to this grid first, every platform
# simplifies the same outline (and the committed fixtures match on any machine).
CORRIDOR_GRID_M: Final = 1.0
# A cell's edges along parallels are curves in the projection; sample them this often (°).
CELL_EDGE_STEP_DEG: Final = 0.1
UNKNOWN_LEVEL: Final = 5  # one past NO_TRAVEL in the Uint8 levels
MISSING_VALUE: Final = -32768  # Int16 minimum: no value
# Int16 scales of the values (§3.5): wind and gust in 0.1 mph, rain in 0.001 in/hr, snow in
# 0.01 in/hr.
WIND_SCALE: Final = 10
RAIN_SCALE: Final = 1000
SNOW_SCALE: Final = 100
_INT16_MAX: Final = 32767

_TO_EQUAL_AREA = Transformer.from_crs("EPSG:4326", "EPSG:5070", always_xy=True)
_TO_LON_LAT = Transformer.from_crs("EPSG:5070", "EPSG:4326", always_xy=True)

Node = tuple[int, int]
Codes = tuple[int, int, int, int]  # levels (overall, wind, rain, snow), or values (§3.5 order)
UNKNOWN_LEVELS: Final[Codes] = (UNKNOWN_LEVEL,) * 4
MISSING_VALUES: Final[Codes] = (MISSING_VALUE,) * 4


@dataclass(frozen=True, slots=True, eq=False)
class Heatmap:
    step_deg: float
    i_min: int
    j_min: int
    rows: int
    cols: int
    # Local cell index `(i - i_min) * cols + (j - j_min)` per node, ascending.
    nodes: npt.NDArray[np.uint16]
    slot_starts: tuple[datetime, ...]  # UTC, one per offset 0…48 h
    levels: npt.NDArray[np.uint8]  # [layer overall/wind/rain/snow][hour][node]
    values: npt.NDArray[np.int16]  # [variable wind/gust/rain/snow][hour][node]
    corridor: shapely.MultiPolygon  # lon/lat, simplified
    unknown_nodes: int  # nodes with an UNKNOWN overall level in at least one hour
    # Nodes left UNKNOWN because the quota had no room for them; a request after
    # `retry_after_s` can fill them.
    partial: bool
    retry_after_s: int | None


def _reproject(geometry: shapely.Geometry, transformer: Transformer) -> shapely.Geometry:
    return shapely.transform(
        geometry, lambda xy: np.column_stack(transformer.transform(xy[:, 0], xy[:, 1]))
    )


def _lines(routes: Sequence[Sequence[tuple[float, float]]]) -> list[shapely.Geometry]:
    return [_reproject(shapely.LineString(coords), _TO_EQUAL_AREA) for coords in routes]


def corridor_area(routes: Sequence[Sequence[tuple[float, float]]]) -> shapely.Geometry:
    """The union of the routes' buffers, in EPSG:5070 metres; routes are `[lon, lat]` lists."""
    return shapely.union_all(
        shapely.buffer(_lines(routes), CORRIDOR_HALF_WIDTH_MI * METERS_PER_MILE)
    )


def checkpoint_points(
    routes: Sequence[Mapping[str, Any]], departure: datetime, interval_mi: int
) -> list[tuple[float, float]]:
    """`(lat, lon)` of every checkpoint `/assessments` samples for the same request."""
    return [
        (c.lat, c.lon)
        for r in routes
        for c in sample_route(
            r["coordinates"], r["cum_s"], r["length_mi"], r["duration_s"], interval_mi, departure
        ).checkpoints
    ]


def _nearest_first(
    routes: Sequence[Sequence[tuple[float, float]]], positions: Sequence[tuple[float, float]]
) -> list[tuple[float, float]]:
    lat, lon = np.array(positions).T
    points = _reproject(shapely.points(lon, lat), _TO_EQUAL_AREA)
    order = np.argsort(shapely.distance(shapely.union_all(_lines(routes)), points), kind="stable")
    return [positions[k] for k in order]


def corridor_nodes(area: shapely.Geometry, step: float) -> list[Node]:
    """Nodes, in row-major order, of the `step` lattice whose cells intersect `area`."""
    west, south, east, north = _reproject(area, _TO_LON_LAT).bounds
    i0, j0 = nearest_node(south, west, step)
    i1, j1 = nearest_node(north, east, step)
    candidates = [(i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)]
    centres = np.array([node_position(i, j, step) for i, j in candidates])
    half = step / 2
    lat, lon = centres[:, 0], centres[:, 1]
    cells = shapely.box(lon - half, lat - half, lon + half, lat + half)
    cells = _reproject(shapely.segmentize(cells, CELL_EDGE_STEP_DEG), _TO_EQUAL_AREA)
    shapely.prepare(area)
    hits = shapely.intersects(area, cells)
    return [node for node, hit in zip(candidates, hits, strict=True) if hit]


def _code(level: RiskLevel | None) -> int:
    return UNKNOWN_LEVEL if level is None else int(level)


def classify_nodes(
    series: Sequence[HourlySeries | Failure], slot_starts: Sequence[datetime], load_lb: int
) -> tuple[npt.NDArray[np.uint8], npt.NDArray[np.int16]]:
    """Levels and values, both `[4][hour][node]`, for each node's forecast in each slot.

    The values are the numbers a checkpoint card would show: each inside its own band, and
    missing beside an UNKNOWN level.
    """
    # classify() depends on a sample only through what classify_wind, classify_rain and
    # classify_snow make of its values and on the two lower-bound flags, so samples that
    # agree on those share one classification: a few hundred classify() calls, not ~12,000.
    risks: dict[tuple[object, ...], tuple[Classification, Codes]] = {}
    # Each distinct value is rounded for display once: the band-safe rounding is slow.
    shown: dict[tuple[Driver | None, float, RiskLevel | None], int] = {}

    def scaled(driver: Driver | None, value: float, level: RiskLevel | None, scale: int) -> int:
        key = (driver, value, level)
        if key not in shown:
            number = (
                shown_gust(value)
                if driver is None
                else shown_variable(driver, value, level, load_lb)
            )
            # Already at the scale's precision: round() only drops float noise.
            shown[key] = (
                MISSING_VALUE if number is None else min(_INT16_MAX, round(number * scale))
            )
        return shown[key]

    levels: list[Codes] = []
    values: list[Codes] = []
    for result in series:
        if isinstance(result, Failure):
            levels.extend([UNKNOWN_LEVELS] * len(slot_starts))
            values.extend([MISSING_VALUES] * len(slot_starts))
            continue
        for start in slot_starts:
            slot = hour_weather(result, start)
            if isinstance(slot, UnknownReason):
                levels.append(UNKNOWN_LEVELS)
                values.append(MISSING_VALUES)
                continue
            key = (
                classify_wind(slot.wind_mph, load_lb),
                slot.wind_is_lower_bound,
                classify_rain(slot.rain_in_hr),
                slot.rain_is_lower_bound,
                classify_snow(slot.snow_in_hr),
            )
            known = risks.get(key)
            if known is None:
                risk = classify(slot.sample(), load_lb)
                known = risks[key] = (
                    risk,
                    (
                        _code(risk.level),
                        _code(risk.wind_level),
                        _code(risk.rain_level),
                        _code(risk.snow_level),
                    ),
                )
            risk, codes = known
            levels.append(codes)
            values.append(
                (
                    scaled(Driver.WIND, slot.wind_mph, risk.wind_level, WIND_SCALE),
                    scaled(None, slot.gust_mph, None, WIND_SCALE),
                    scaled(Driver.RAIN, slot.rain_in_hr, risk.rain_level, RAIN_SCALE),
                    scaled(Driver.SNOW, slot.snow_in_hr, risk.snow_level, SNOW_SCALE),
                )
            )
    shape = (len(series), len(slot_starts), 4)
    return (
        np.array(levels, np.uint8).reshape(shape).transpose(2, 1, 0),
        np.array(values, np.int16).reshape(shape).transpose(2, 1, 0),
    )


def build(
    routes: Sequence[Sequence[tuple[float, float]]],
    departure: datetime,
    load_lb: int,
    deadline: Deadline,
    checkpoints: Collection[tuple[float, float]] = (),
) -> Heatmap:
    """The heatmap around `routes` (`[lon, lat]` lists) for 49 hours from `departure`.

    The finest step whose nodes fit the quota's room, after the calls the same search's
    `checkpoints` still need (ADR-07). Nodes without a forecast are UNKNOWN in every layer
    (NFR-R3); so are nodes the minute has no room for, farthest from the routes first, and
    the heatmap is then `partial`. Raises `UpstreamRateLimited` when the hour or day window
    cannot hold the chosen step, or not one node gets a forecast (none cached, in flight
    or fitting the minute), and `SearchDeadlineExceeded` when the deadline runs out.
    """
    threshold = Priority.HEATMAP.value
    area = corridor_area(routes)
    for step in LATTICE_STEPS:  # pragma: no branch - the last step ends the loop
        nodes = corridor_nodes(area, step)
        positions = [node_position(i, j, step) for i, j in nodes]
        # Read after this step's geometry, the slow part of planning, as one snapshot under
        # the quota lock, so nodes another request put in flight are not counted both as
        # missing and as spent. Each chunk's reservation counts the room again, live.
        with quota.lock:
            missing = unfetched(positions)
            held_back = len(unfetched(checkpoints))
            room = quota.room(threshold, held_back)
        if len(nodes) <= HEATMAP_MAX_NODES and len(missing) <= min(room.values()):
            break
    # A minute with no room still serves a partial map when any node is cached or in flight.
    nothing_fits = len(missing) == len(positions) and not room["m"]
    if len(missing) > min(room["h"], room["d"]) or nothing_fits:
        raise UpstreamRateLimited(
            open_meteo.UPSTREAM, quota.wait_s(len(missing), threshold, held_back)
        )
    # Nearest first: when the minute is short, the nodes it has no room for are the
    # farthest from the routes, whether planning saw that or a later reservation did.
    fetched = get_series(
        _nearest_first(routes, positions), deadline, Priority.HEATMAP, checkpoints
    )
    series = [fetched[cache_key(lat, lon)] for lat, lon in positions]
    refused = sum(isinstance(s, Failure) and s.reason == "quota" for s in series)
    retry_after_s = None
    if refused:
        retry_after_s = quota.wait_s(refused, threshold, len(unfetched(checkpoints)))
        if refused == len(series):  # another caller took the room first, or a 429
            raise UpstreamRateLimited(open_meteo.UPSTREAM, retry_after_s)
    start = departure.astimezone(UTC)
    # FR-20: the slot containing departure + k h; UTC arithmetic, so DST cannot shift it.
    slot_starts = tuple(
        floor_hour_utc(start + timedelta(hours=k)) for k in range(SLIDER_HOURS + 1)
    )
    levels, values = classify_nodes(series, slot_starts, load_lb)
    i_min, j_min = min(i for i, _ in nodes), min(j for _, j in nodes)
    rows = max(i for i, _ in nodes) - i_min + 1
    cols = max(j for _, j in nodes) - j_min + 1
    snapped = shapely.set_precision(area, CORRIDOR_GRID_M)
    outline = _reproject(
        shapely.simplify(snapped, CORRIDOR_SIMPLIFY_MI * METERS_PER_MILE), _TO_LON_LAT
    )
    return Heatmap(
        step_deg=step,
        i_min=i_min,
        j_min=j_min,
        rows=rows,
        cols=cols,
        nodes=np.array([(i - i_min) * cols + (j - j_min) for i, j in nodes], np.uint16),
        slot_starts=slot_starts,
        levels=levels,
        values=values,
        corridor=outline
        if isinstance(outline, shapely.MultiPolygon)
        else shapely.MultiPolygon([outline]),
        unknown_nodes=int((levels[0] == UNKNOWN_LEVEL).any(axis=0).sum()),
        partial=bool(refused),
        retry_after_s=retry_after_s,
    )
