"""Measure a search (Dallas -> Denver, or Seattle -> Miami with `--trip seattle-miami`):
/routes, then /assessments and /heatmap cold and at once (as the browser sends them),
re-scored for a new load, and for a new interval (NFR-P4 and NFR-P5, server side). Each run
also prints when the heatmap is ready (from the start of the search), its lattice step and
whether it is partial.

Server time comes from each response's `Server-Timing: app;dur=<ms>` header, so it leaves
out the network between this machine and the server.

    # In-process against live TomTom and Open-Meteo, the weather cache emptied before each
    # run so every first /assessments is cold (TOMTOM_API_KEY from the environment):
    TOMTOM_API_KEY=... uv run python scripts/measure_assessments.py [--interval 10]

    # Against a deployment. Its weather cache cannot be emptied from here: only a run whose
    # checkpoints no earlier search touched within 30 min is cold.
    uv run python scripts/measure_assessments.py --base-url https://truckwx.vercel.app

Each Dallas -> Denver run makes 4-5 TomTom calls and, cold, about 80 Open-Meteo calls for
the default checkpoints, about 165 for the heatmap's lattice nodes, plus about 120 more for
the finest interval. Runs start a minute apart, so each starts with the free tier's minute
empty. The key is never printed.
"""

import argparse
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from measure_routes import server_ms

from truckwx.domain.thresholds import CHECKPOINT_INTERVALS_MI, DEFAULT_INTERVAL_MI

# trip -> (origin, destination, the origin's zone)
TRIPS = {
    "dallas-denver": (
        {"lat": 32.7767, "lon": -96.7970, "label": "Dallas, TX"},
        {"lat": 39.7392, "lon": -104.9903, "label": "Denver, CO"},
        "America/Chicago",
    ),
    "seattle-miami": (
        {"lat": 47.6062, "lon": -122.3321, "label": "Seattle, WA"},
        {"lat": 25.7617, "lon": -80.1918, "label": "Miami, FL"},
        "America/Los_Angeles",
    ),
}
LOAD_LB, NEW_LOAD_LB = 42_000, 20_000
INTERVAL_MI, NEW_INTERVAL_MI = DEFAULT_INTERVAL_MI, min(CHECKPOINT_INTERVALS_MI)
RUN_SPACING_S = 65.0

# (path, body) -> (status, Server-Timing header, body)
PathPost = Callable[[str, bytes], tuple[int, str, bytes]]


def remote(base_url: str) -> tuple[PathPost, Callable[[], None]]:
    def post(path: str, data: bytes) -> tuple[int, str, bytes]:
        request = urllib.request.Request(
            base_url.rstrip("/") + path,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, response.headers.get("Server-Timing", ""), response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers.get("Server-Timing", ""), error.read()

    return post, lambda: None


def in_process() -> tuple[PathPost, Callable[[], None]]:
    if not os.environ.get("TOMTOM_API_KEY"):
        sys.exit("Set TOMTOM_API_KEY in the environment, or pass --base-url.")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
    import django

    django.setup()
    from django.core.cache import cache
    from django.test import Client

    client = Client(HTTP_HOST="localhost")

    def post(path: str, data: bytes) -> tuple[int, str, bytes]:
        response = client.post(path, data, content_type="application/json")
        return response.status_code, response.get("Server-Timing", ""), response.content

    return post, cache.clear


def timed(post: PathPost, path: str, body: dict[str, Any]) -> tuple[float, Any]:
    status, timing, raw = post(path, json.dumps(body).encode())
    if status != 200:
        sys.exit(f"{path} answered {status}: {raw[:300]!r}")
    ms = server_ms(timing)
    if ms is None:
        sys.exit(f"{path} sent no Server-Timing header: is the deployment older than STORY-09?")
    return ms / 1000, json.loads(raw)


def departure(run: int) -> str:
    # A fresh departure each run, on the quarter hour after now, in the trip's zone.
    now = datetime.now(UTC) + timedelta(minutes=30 + 15 * run)
    start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    return start.isoformat()


def both(post: PathPost, body: dict[str, Any]) -> tuple[float, float, float, Any, Any]:
    """/assessments and /heatmap at once, with the same body: their server times, the wall
    clock of the pair (the browser waits for both), the assessment and the heatmap."""
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        scoring = pool.submit(timed, post, "/api/v1/assessments", body)
        mapping = pool.submit(timed, post, "/api/v1/heatmap", body)
        (assess_s, assessed), (heatmap_s, mapped) = scoring.result(), mapping.result()
    return assess_s, heatmap_s, time.perf_counter() - started, assessed, mapped


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", help="deployment to measure")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--trip", choices=TRIPS, default="dallas-denver")
    parser.add_argument(
        "--interval", type=int, choices=CHECKPOINT_INTERVALS_MI, default=INTERVAL_MI
    )
    args = parser.parse_args()
    origin, destination, timezone = TRIPS[args.trip]
    post, empty_cache = remote(args.base_url) if args.base_url else in_process()
    rows = []
    print(
        "| Run | /routes (s) | /assessments cold (s) | /heatmap cold (s) | both, wall (s) |"
        " heatmap ready (s) | step, coverage |"
        f" load change, both (s) | interval {args.interval}->{NEW_INTERVAL_MI} (s) |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    for run in range(args.runs):
        if run:
            time.sleep(RUN_SPACING_S)
        empty_cache()
        routes_s, found = timed(
            post, "/api/v1/routes", {"origin": origin, "destination": destination}
        )
        body = {
            "routes": found["routes"],
            "departure_at": departure(run),
            "timezone": timezone,
            "load_lb": LOAD_LB,
            "interval_mi": args.interval,
            "scenario": None,
        }
        cold_s, heatmap_s, wall_s, assessed, mapped = both(post, body)
        _, _, load_s, _, _ = both(post, {**body, "load_lb": NEW_LOAD_LB})
        interval_s, _ = timed(
            post, "/api/v1/assessments", {**body, "interval_mi": NEW_INTERVAL_MI}
        )
        unknown = assessed["partial_data"]["unknown_checkpoints"]
        coverage = mapped["coverage"]
        ready_s = routes_s + heatmap_s  # both start together once /routes is back
        rows.append((routes_s, cold_s, heatmap_s, wall_s, ready_s, load_s, interval_s))
        print(
            f"| {run + 1} | {routes_s:.2f} ({len(found['routes'])} routes) | {cold_s:.2f}"
            f" ({unknown} UNKNOWN) | {heatmap_s:.2f} | {wall_s:.2f} | {ready_s:.2f} |"
            f" {mapped['lattice']['step_deg']}°, {coverage['nodes']} nodes,"
            f" {coverage['unknown_nodes']} UNKNOWN, partial {coverage['partial']}"
            f" | {load_s:.2f} | {interval_s:.2f} |"
        )
    columns = list(zip(*rows, strict=True))
    names = (
        "/routes",
        "/assessments cold",
        "/heatmap cold",
        "both cold, wall",
        "heatmap ready",
        "load change, both",
        "interval change",
    )
    print()
    for name, values in zip(names, columns, strict=True):
        print(f"{name}: p50 {statistics.median(values):.2f} s, max {max(values):.2f} s")
    full = [r + wall for r, _, _, wall, _, _, _ in rows]
    print(f"/routes + both cold (full result): p50 {statistics.median(full):.2f} s")


if __name__ == "__main__":
    main()
