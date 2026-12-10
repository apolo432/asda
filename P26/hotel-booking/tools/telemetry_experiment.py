# tools/telemetry_experiment.py
"""P23: the experiment card, run locally - 10 booking attempts over one minute, with the mail server made
5 seconds slow (the controlled failure). Prints the evidence for docs/telemetry-experiment.md.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/telemetry_experiment.py

Local only: it starts its own app on localhost and talks to nothing else. It empties the databases first
(docker compose down -v) and stops the app at the end - the reset is part of the card.
"""
from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent

import psycopg  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
BASE = "http://localhost:5080"
ATTEMPTS, MINUTE = 10, 60.0

# 10 attempts: 8 different stays, then 2 that overlap stays already booked (the final-room check needs them).
REQUESTS = [("Maya", "R7", 12, 14), ("Omar", "R8", 12, 13), ("Nora", "R7", 15, 16), ("Ali", "R8", 20, 21),
            ("Maya", "R8", 24, 25), ("Omar", "R7", 18, 19), ("Nora", "R8", 27, 28), ("Maya", "R7", 22, 23),
            ("Omar", "R7", 13, 15), ("Nora", "R8", 12, 13)]


def sql(query: str) -> list[tuple]:
    with psycopg.connect(host="localhost", port=DB_PORT, dbname="hotel", user="hotel", password="hotel",
                         autocommit=True) as connection:
        return connection.execute(query).fetchall()


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=PROJECT).stdout.strip()


def reset() -> None:
    if LOCAL:
        admin = os.getenv("EXPERIMENT_ADMIN_USER", "postgres")
        for port, database, script in ((DB_PORT, "hotel", "db/init.sql"), (PAYMENTS_PORT, "payments", "db/payments.sql")):
            with psycopg.connect(host="localhost", port=port, dbname="postgres", user=admin, autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)")
                c.execute(f"CREATE DATABASE {database} OWNER hotel")
            run("psql", "-q", "-h", "localhost", "-p", port, "-U", "hotel", "-d", database, "-f", script)
        run("redis-cli", "FLUSHALL")
        run("redis-cli", "-p", os.getenv("HOTEL_BROKER_PORT", "6380"), "FLUSHALL")
    else:
        run("docker", "compose", "down", "-v")
        run("docker", "compose", "up", "-d", "--wait")
    for _ in range(120):
        try:
            with psycopg.connect(host="localhost", port=REPLICA_PORT, dbname="hotel", user="hotel", password="hotel") as r:
                if r.execute("SELECT count(*) FROM rooms").fetchone()[0] == 2:
                    return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The databases did not start")


def stats() -> dict:
    return json.loads(urllib.request.urlopen(f"{BASE}/stats", timeout=5).read())


def book(number: int, guest: str, room: str, check_in: int, check_out: int, results: list) -> None:
    body = {"guestName": guest, "guestEmail": f"{guest.lower()}@example.com", "room": room,
            "checkIn": f"2026-11-{check_in:02d}", "checkOut": f"2026-11-{check_out:02d}"}
    trace = f"p23-{number:02d}"
    request = urllib.request.Request(f"{BASE}/reservations", method="POST", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "X-Request-Id": trace})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status, answer = response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        status, answer = error.code, json.loads(error.read())
    results.append({"n": number, "trace": trace, "room": room, "nights": f"{check_in}-{check_out}", "status": status,
                    "id": answer.get("id") or answer.get("title"), "ms": (time.perf_counter() - started) * 1000})


if __name__ == "__main__":
    reset()
    app = subprocess.Popen([sys.executable, "main.py"], cwd=PROJECT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, env={**os.environ, "PYTHONUNBUFFERED": "1", "HOTEL_EMAIL_SECONDS": "5"})
    log: list[str] = []
    threading.Thread(target=lambda: log.extend(line.strip() for line in app.stdout), daemon=True).start()
    for _ in range(60):
        try:
            stats()
            break
        except OSError:
            time.sleep(0.5)

    print(f"## {ATTEMPTS} booking attempts over {MINUTE:.0f} s; every email takes 5 s (HOTEL_EMAIL_SECONDS=5)\n")
    results: list[dict] = []
    samples: list[tuple[float, dict]] = []
    started = time.perf_counter()
    for number, (guest, room, check_in, check_out) in enumerate(REQUESTS, start=1):
        threading.Thread(target=book, args=(number, guest, room, check_in, check_out, results)).start()
        time.sleep(0.3)
        samples.append((time.perf_counter() - started, stats()["pendingNotifications"]))
        time.sleep(MINUTE / ATTEMPTS - 0.3)
    while len(results) < ATTEMPTS:
        time.sleep(0.1)
    for _ in range(40):
        pending = stats()["pendingNotifications"]
        samples.append((time.perf_counter() - started, pending))
        if pending["count"] == 0:
            break
        time.sleep(1)

    for row in sorted(results, key=lambda r: r["n"]):
        print(f"  {row['trace']}  {row['room']} Nov {row['nights']:<6} -> {row['status']} {row['id']:<12} {row['ms']:6.0f} ms")
    accepted = [row["ms"] for row in results if row["status"] == 201]
    every = sorted(row["ms"] for row in results)
    print(f"\n  latency, all {len(every)}: median {statistics.median(every):.0f} ms, slowest {every[-1]:.0f} ms; "
          f"accepted {len(accepted)}: median {statistics.median(accepted):.0f} ms")
    print("\n  pending confirmations (GET /stats), sampled 0.3 s after each attempt and then every second:")
    for at, pending in samples:
        print(f"    t={at:5.1f} s  count {pending['count']}  oldest {pending['oldestSeconds']} s")

    print("\n  the request log, as the app wrote it (one line per request; POSTs only):")
    for line in log:
        if line.startswith("{") and '"POST"' in line:
            print(f"    {line}")
    emails = [line for line in log if line.startswith("Email for")]
    print(f"\n  emails sent: {len(emails)}")

    overlaps = sql("SELECT count(*) FROM reservations a JOIN reservations b ON a.room = b.room AND a.id < b.id"
                   " AND a.status = 'Confirmed' AND b.status = 'Confirmed'"
                   " AND daterange(a.check_in, a.check_out) && daterange(b.check_in, b.check_out)")[0][0]
    confirmed = sql("SELECT count(*) FROM reservations WHERE status = 'Confirmed'")[0][0]
    print(f"  final-room check: {confirmed} confirmed, {overlaps} pairs of confirmed bookings sharing a room and a night")

    app.terminate()
    app.wait()
    print("  cleanup: the app stopped; run docker compose down -v to drop the experiment's data")
