"""Measure POST /api/v1/routes on five fixed trips (NFR-P3: server time p50 under 3 s).

Server time comes from the response's `Server-Timing: app;dur=<ms>` header, so it leaves out
the network between this machine and the server.

    # Against a deployment (5 searches count towards its 30/hour/IP routes limit):
    uv run python scripts/measure_routes.py --base-url https://truckwx.vercel.app

    # In-process against live TomTom, with the key taken from the environment:
    TOMTOM_API_KEY=... uv run python scripts/measure_routes.py

Each run makes about 20 live TomTom calls (4 a trip, 5 with a retry). The key is never printed.
"""

import argparse
import gzip
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

TRIPS = {
    "Dallas TX -> Denver CO": ((32.7767, -96.7970), (39.7392, -104.9903)),
    "Chicago IL -> Atlanta GA": ((41.8781, -87.6298), (33.7490, -84.3880)),
    "Los Angeles CA -> Phoenix AZ": ((34.0522, -118.2437), (33.4484, -112.0740)),
    "Denver CO -> Chicago IL": ((39.7392, -104.9903), (41.8781, -87.6298)),
    "Seattle WA -> Salt Lake City UT": ((47.6062, -122.3321), (40.7608, -111.8910)),
}
PATH = "/api/v1/routes"

# (status, Server-Timing header, body) for one JSON body.
Post = Callable[[bytes], tuple[int, str, bytes]]


def http_post(base_url: str) -> Post:
    def post(data: bytes) -> tuple[int, str, bytes]:
        request = urllib.request.Request(
            base_url.rstrip("/") + PATH,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, response.headers.get("Server-Timing", ""), response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers.get("Server-Timing", ""), error.read()

    return post


def in_process_post() -> Post:
    if not os.environ.get("TOMTOM_API_KEY"):
        sys.exit("Set TOMTOM_API_KEY in the environment, or pass --base-url.")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
    import django

    django.setup()
    from django.test import Client

    client = Client(HTTP_HOST="localhost")  # in the default ALLOWED_HOSTS

    def post(data: bytes) -> tuple[int, str, bytes]:
        response = client.post(PATH, data, content_type="application/json")
        return response.status_code, response.get("Server-Timing", ""), response.content

    return post


def server_ms(header: str) -> float | None:
    """`app;dur=2710` -> 2710.0; None when the header is missing."""
    _, _, duration = header.partition("dur=")
    return float(duration) if duration else None


def measure(post: Post) -> list[float]:
    print("| Trip | Status | Routes | Notice or error | Server (s) | Wall (s) | KB raw / gzip |")
    print("|---|---|---|---|---|---|---|")
    server_times = []
    for name, ((o_lat, o_lon), (d_lat, d_lon)) in TRIPS.items():
        trip = {
            "origin": {"lat": o_lat, "lon": o_lon},
            "destination": {"lat": d_lat, "lon": d_lon},
        }
        started = time.perf_counter()
        status, timing, body = post(json.dumps(trip).encode())
        wall = time.perf_counter() - started
        server = server_ms(timing)
        if server is not None:
            server_times.append(server / 1000)
        answer = json.loads(body)
        routes = len(answer.get("routes", [])) if status == 200 else "-"
        said = answer.get("notice") if status == 200 else answer.get("error")
        code = said["code"] if said else "-"
        shown = f"{server / 1000:.2f}" if server is not None else "-"
        sizes = f"{len(body) // 1024} / {len(gzip.compress(body)) // 1024}"
        print(f"| {name} | {status} | {routes} | {code} | {shown} | {wall:.2f} | {sizes} |")
    return server_times


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--base-url", help="deployment to measure, e.g. https://truckwx.vercel.app"
    )
    args = parser.parse_args()
    server_times = measure(http_post(args.base_url) if args.base_url else in_process_post())
    if server_times:
        print(f"\nServer time p50 {statistics.median(server_times):.2f} s (NFR-P3 target < 3 s)")
    else:
        print("\nNo Server-Timing header came back: is this deployment older than STORY-08?")


if __name__ == "__main__":
    main()
