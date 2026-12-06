"""Measure a Dallas -> Denver search: /routes, then /assessments and /heatmap cold and at
once (as the browser sends them), re-scored for a new load, and for a new interval (NFR-P4
and NFR-P5, server side).

Server time comes from each response's `Server-Timing: app;dur=<ms>` header, so it leaves
out the network between this machine and the server.

    # In-process against live TomTom and Open-Meteo, the weather cache emptied before each
    # run so every first /assessments is cold (TOMTOM_API_KEY from the environment):
    TOMTOM_API_KEY=... uv run python scripts/measure_assessments.py

    # Against a deployment. Its weather cache cannot be emptied from here: only a run whose
    # checkpoints no earlier search touched within 30 min is cold.
    uv run python scripts/measure_assessments.py --base-url https://truckwx.vercel.app

Each run makes 4-5 TomTom calls and, cold, about 90 Open-Meteo calls for the default
checkpoints, about 165 for the heatmap's lattice nodes, plus about 200 for the finest
interval. Runs start a minute apart so the free
tier's 600 calls a minute are never reached. The key is never printed.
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

ORIGIN = {"lat": 32.7767, "lon": -96.7970, "label": "Dallas, TX"}
DESTINATION = {"lat": 39.7392, "lon": -104.9903, "label": "Denver, CO"}
TIMEZONE = "America/Chicago"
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


def both(post: PathPost, body: dict[str, Any]) -> tuple[float, float, float, Any]:
    """/assessments and /heatmap at once: their server times, the wall clock of the pair (the
    browser waits for both), and the assessment."""
    heatmap_body = {key: body[key] for key in body if key != "interval_mi"}
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        scoring = pool.submit(timed, post, "/api/v1/assessments", body)
        mapping = pool.submit(timed, post, "/api/v1/heatmap", heatmap_body)
        (assess_s, assessed), (heatmap_s, _) = scoring.result(), mapping.result()
    return assess_s, heatmap_s, time.perf_counter() - started, assessed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", help="deployment to measure")
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    post, empty_cache = remote(args.base_url) if args.base_url else in_process()
    rows = []
    print(
        "| Run | /routes (s) | /assessments cold (s) | /heatmap cold (s) | both, wall (s) |"
        f" load change, both (s) | interval {INTERVAL_MI}->{NEW_INTERVAL_MI} (s) |"
    )
    print("|---|---|---|---|---|---|---|")
    for run in range(args.runs):
        if run:
            time.sleep(RUN_SPACING_S)
        empty_cache()
        routes_s, found = timed(
            post, "/api/v1/routes", {"origin": ORIGIN, "destination": DESTINATION}
        )
        body = {
            "routes": found["routes"],
            "departure_at": departure(run),
            "timezone": TIMEZONE,
            "load_lb": LOAD_LB,
            "interval_mi": INTERVAL_MI,
            "scenario": None,
        }
        cold_s, heatmap_s, wall_s, assessed = both(post, body)
        _, _, load_s, _ = both(post, {**body, "load_lb": NEW_LOAD_LB})
        interval_s, _ = timed(
            post, "/api/v1/assessments", {**body, "interval_mi": NEW_INTERVAL_MI}
        )
        unknown = assessed["partial_data"]["unknown_checkpoints"]
        rows.append((routes_s, cold_s, heatmap_s, wall_s, load_s, interval_s))
        print(
            f"| {run + 1} | {routes_s:.2f} ({len(found['routes'])} routes) | {cold_s:.2f}"
            f" ({unknown} UNKNOWN) | {heatmap_s:.2f} | {wall_s:.2f} | {load_s:.2f} |"
            f" {interval_s:.2f} |"
        )
    columns = list(zip(*rows, strict=True))
    names = (
        "/routes",
        "/assessments cold",
        "/heatmap cold",
        "both cold, wall",
        "load change, both",
        "interval change",
    )
    print()
    for name, values in zip(names, columns, strict=True):
        print(f"{name}: p50 {statistics.median(values):.2f} s, max {max(values):.2f} s")
    full = [r + wall for r, _, _, wall, _, _ in rows]
    print(f"/routes + both cold (full result): p50 {statistics.median(full):.2f} s")


if __name__ == "__main__":
    main()
