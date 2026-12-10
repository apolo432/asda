# tools/retry_experiment.py
"""Runs the P11 scenarios over HTTP and prints the evidence for docs/retry-trace.md.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/retry_experiment.py

It empties the database between scenarios (docker compose down -v), so run it only on your laptop.
Each POST is printed with the Idempotency-Key it carried (or "no key"), then the status and body,
then what PostgreSQL holds afterwards.
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

import psycopg  # noqa: E402

from hotel_booking.api_retry import with_backoff  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
DSN = f"host=localhost port={DB_PORT} user=hotel password=hotel dbname=hotel"
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # PostgreSQL and Redis without Docker, for checking this script
BASE = "http://localhost:5080"
MAYA = {"guestName": "Maya", "guestEmail": "maya@example.com", "room": "R7",
        "checkIn": "2026-11-12", "checkOut": "2026-11-14"}


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=PROJECT).stdout.strip()


def reset_database() -> None:
    if LOCAL:
        admin = ["psql", "-q", "-h", "localhost", "-p", DB_PORT, "-U", "postgres", "-c"]
        run(*admin, "DROP DATABASE IF EXISTS hotel")
        run(*admin, "CREATE DATABASE hotel OWNER hotel")
        run("psql", "-q", "-h", "localhost", "-p", DB_PORT, "-U", "hotel", "-d", "hotel", "-f", "db/init.sql")
        run("redis-cli", "FLUSHALL")
        return
    run("docker", "compose", "down", "-v")
    run("docker", "compose", "up", "-d")
    for _ in range(60):
        try:
            with psycopg.connect(DSN) as connection:
                if connection.execute("SELECT count(*) FROM rooms").fetchone()[0] == 2:
                    return
        except psycopg.Error:
            pass
        time.sleep(1)
    sys.exit("PostgreSQL did not start: check docker compose ps")


@contextmanager
def app(**env: str):
    process = subprocess.Popen([sys.executable, "main.py"], env={**os.environ, **env}, cwd=PROJECT,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"{BASE}/stats", timeout=1)
                break
            except OSError:
                if process.poll() is not None:
                    sys.exit("python main.py stopped: is port 5080 free and is Docker running?")
                time.sleep(0.5)
        yield
    finally:
        process.terminate()
        process.wait()


def post(body: dict, key: str | None = None) -> str:
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["Idempotency-Key"] = key
    request = urllib.request.Request(f"{BASE}/reservations", method="POST",
                                     data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(request) as response:
            return f"{response.status} {response.read().decode()}"
    except urllib.error.HTTPError as error:
        return f"{error.code} {error.read().decode()}"


def show(label: str, body: dict, key: str | None = None) -> str:
    answer = post(body, key)
    print(f"{label}  (key: {key or 'no key'}, room {body['room']})")
    print(f"  {answer}")
    return answer


def tables() -> None:
    with psycopg.connect(DSN) as connection:
        reservations = connection.execute(
            "SELECT id, guest_name, room, status FROM reservations ORDER BY id").fetchall()
        keys = connection.execute(
            "SELECT key, reservation_id FROM idempotency_keys ORDER BY key").fetchall()
    print("  reservations:     " + (", ".join(f"{r[0]} {r[1]} {r[2]} {r[3]}" for r in reservations) or "none"))
    print("  idempotency_keys: " + (", ".join(f"{k[0]} -> {k[1]}" for k in keys) or "none"))


if __name__ == "__main__":
    print("## Step 1 · The bug: Maya's reply is lost and she presses Book again, with no key\n")
    reset_database()
    with app():
        show("First attempt (the reply never reaches her phone)", MAYA)
        show("Retry", MAYA)
        tables()

    print("\n## Steps 3-4 · The same two attempts with an Idempotency-Key\n")
    reset_database()
    with app():
        first = show("First attempt", MAYA, "k-7f3a")
        retry = show("Retry", MAYA, "k-7f3a")
        print(f"  the same answer, byte for byte: {first == retry}")
        tables()

        print("\n## Step 5 · The same key on a different request\n")
        show("Same key, Maya now asks for R8", {**MAYA, "room": "R8"}, "k-7f3a")
        tables()

        print("\n## A refused booking leaves no key behind\n")
        show("Omar asks for R7 on Maya's nights", {**MAYA, "guestName": "Omar", "guestEmail": "omar@example.com"},
             "k-omar-1")
        tables()

    print("\n## Two attempts with the same key at the same moment (HOTEL_SLOW_STEP=1)\n")
    reset_database()
    with app(HOTEL_SLOW_STEP="1"):
        answers: dict[str, str] = {}
        first_thread = threading.Thread(target=lambda: answers.update(first=post(MAYA, "k-7f3a")))
        second_thread = threading.Thread(target=lambda: answers.update(second=post(MAYA, "k-7f3a")))
        started = time.perf_counter()
        first_thread.start()
        time.sleep(0.3)
        second_thread.start()
        first_thread.join()
        second_thread.join()
        print(f"  first:  {answers['first']}")
        print(f"  second: {answers['second']}  (it waited on the key until the first committed: "
              f"{time.perf_counter() - started:.1f} s in all)")
        tables()

    print("\n## Step 6 · The retry helper: backoff with full jitter and a 10-second deadline\n")
    random.seed(11)
    attempts: list[float] = []
    start = time.perf_counter()

    def always_fails() -> None:
        attempts.append((time.perf_counter() - start) * 1000)
        raise ConnectionError("503 Service Unavailable")

    try:
        with_backoff(always_fails, deadline_ms=10_000)
    except ConnectionError as error:
        print(f"  attempts at (ms): {', '.join(f'{at:.0f}' for at in attempts)}")
        print(f"  gave up after {len(attempts)} attempts, {(time.perf_counter() - start):.1f} s, "
              f"with the last error: {error}")
