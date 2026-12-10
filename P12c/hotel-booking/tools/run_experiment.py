# tools/run_experiment.py
"""Runs the whole P08 experiment and prints every answer for docs/cache-experiment.md.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/run_experiment.py

It empties the database several times (docker compose down -v), so run it only on your laptop.
Steps: 1 (no cache), 4 (cache-aside), 5 (stale result), 6 (after invalidation), 7 (hot key).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager

BASE = "http://localhost:5080"
SEARCH = "/rooms/availability?checkIn=2026-11-12&checkOut=2026-11-14"
NEW_YEAR = "/rooms/availability?checkIn=2026-12-31&checkOut=2027-01-02"
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # PostgreSQL and Redis without Docker, for checking this script


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True).stdout.strip()


def compose(*args: str) -> str:
    return run("docker", "compose", *args)


def redis_cli(*args: str) -> str:
    if LOCAL:
        return run("redis-cli", *args)
    return compose("exec", "-T", "cache", "redis-cli", *args)


def reset_database() -> None:
    """An empty database with R7 and R8, and an empty cache."""
    if LOCAL:
        port = os.getenv("HOTEL_DB_PORT", "5432")
        run("psql", "-h", "localhost", "-p", port, "-U", "postgres", "-c", "DROP DATABASE IF EXISTS hotel")
        run("psql", "-h", "localhost", "-p", port, "-U", "postgres", "-c", "CREATE DATABASE hotel OWNER hotel")
        run("psql", "-q", "-h", "localhost", "-p", port, "-U", "hotel", "-d", "hotel", "-f", "db/init.sql")
        redis_cli("FLUSHALL")
        return
    compose("down", "-v")
    compose("up", "-d")
    for _ in range(60):
        rooms = compose("exec", "-T", "db", "psql", "-U", "hotel", "-d", "hotel", "-tAc", "SELECT count(*) FROM rooms")
        if rooms == "2" and redis_cli("PING") == "PONG":
            return
        time.sleep(1)
    sys.exit("PostgreSQL or Redis did not start: check docker compose ps")


def request(method: str, path: str, body: dict | None = None) -> str:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as response:
            return f"{response.status} {response.read().decode()}".strip()
    except urllib.error.HTTPError as error:
        return f"{error.code} {error.read().decode()}".strip()


@contextmanager
def app(*flags: str):
    """Starts python main.py with the flags and stops it at the end of the with-block."""
    process = subprocess.Popen([sys.executable, "main.py", *flags],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(BASE + "/stats", timeout=1)
                break
            except OSError:
                if process.poll() is not None:
                    sys.exit(f"python main.py {' '.join(flags)} stopped: is port 5080 free and are PostgreSQL and Redis running?")
                time.sleep(0.5)
        yield
    finally:
        process.terminate()
        process.wait()


def measure(*dates: str) -> None:
    print(run(sys.executable, "tools/measure.py", *dates))


def show(method: str, path: str, body: dict | None = None) -> None:
    print(f"{method} {path}" + (f"   {json.dumps(body, separators=(',', ':'))}" if body else ""))
    print(request(method, path, body))


MAYA = {"guestName": "Maya", "guestEmail": "maya@example.com", "room": "R7", "checkIn": "2026-11-12", "checkOut": "2026-11-14"}
OMAR = {"guestName": "Omar", "guestEmail": "omar@example.com", "room": "R7", "checkIn": "2026-11-13", "checkOut": "2026-11-15"}
MAYA_NEW_YEAR = {**MAYA, "checkIn": "2026-12-31", "checkOut": "2027-01-02"}


def four_requests() -> None:
    show("GET", SEARCH)
    show("POST", "/reservations", MAYA)
    show("GET", SEARCH)
    show("POST", "/reservations", OMAR)


if __name__ == "__main__":
    print("## Step 1 · No cache (python main.py --no-cache)")
    reset_database()
    with app("--no-cache"):
        measure()

    print("\n## Step 4 · Cache-aside, TTL 30 s (after FLUSHALL)")
    redis_cli("FLUSHALL")
    with app():
        measure()

    print("\n## Step 5 · Stale result (python main.py --no-invalidation, empty database and cache)")
    reset_database()
    with app("--no-invalidation"):
        four_requests()

    print("\n## Step 6 · After invalidation (python main.py, empty database and cache)")
    reset_database()
    with app():
        four_requests()

        print("\n## Step 7 · Hot key")
        measure("2026-12-31", "2027-01-02")
        print("KEYS availability:*  ->", redis_cli("KEYS", "availability:*").split())
        show("POST", "/reservations", MAYA_NEW_YEAR)
        show("GET", NEW_YEAR)
        print("KEYS availability:*  ->", redis_cli("KEYS", "availability:*").split())
