# tools/queue_experiment.py
"""Runs every P10 measurement and prints the evidence for docs/queue-trace.md.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/queue_experiment.py

It takes about a minute and a half and empties the database between runs (docker compose down -v),
so run it only on your laptop. The one-booking timings and the shutdown are measured in-process;
the bursts go over HTTP with tools/burst.py, exactly as you would run them by hand.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from datetime import date
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

import psycopg  # noqa: E402

from hotel_booking.notifications import Confirmation  # noqa: E402
from hotel_booking.notifications.internal import EmailNotificationSender, QueuedNotificationSender  # noqa: E402
from hotel_booking.payments.internal import STARTING_BALANCES, InMemoryPaymentService  # noqa: E402
from hotel_booking.reservations import BookingService, DateRange, Guest  # noqa: E402
from hotel_booking.reservations.internal import InMemoryReservationStore  # noqa: E402
from hotel_booking.rooms import Room  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
DSN = f"host=localhost port={DB_PORT} user=hotel password=hotel dbname=hotel"
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # PostgreSQL and Redis without Docker, for checking this script
R7, R8 = Room("R7", "Standard"), Room("R8", "Deluxe")
MAYA = Guest("Maya", "maya@example.com")
DECEMBER_1 = DateRange(date(2026, 12, 1), date(2026, 12, 2))


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=PROJECT).stdout.strip()


def reset_database() -> None:
    """A fresh database from db/init.sql and an empty Redis, so every burst starts from nothing."""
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
def app(*flags: str, **env: str):
    """python main.py with HOTEL_EMAIL_SECONDS=1 and the given settings, stopped at the end."""
    environment = {**os.environ, "HOTEL_EMAIL_SECONDS": "1", **env}
    process = subprocess.Popen([sys.executable, "main.py", *flags], env=environment, cwd=PROJECT,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen("http://localhost:5080/stats", timeout=1)
                break
            except OSError:
                if process.poll() is not None:
                    sys.exit("python main.py stopped: is port 5080 free and is Docker running?")
                time.sleep(0.5)
        yield
    finally:
        process.terminate()
        process.wait()


def burst() -> None:
    print(run(sys.executable, "tools/burst.py"))


def stats() -> str:
    with urllib.request.urlopen("http://localhost:5080/stats") as response:
        return response.read().decode()


def one_booking(notifications) -> None:
    service = BookingService([R7, R8], InMemoryReservationStore(), InMemoryPaymentService(STARTING_BALANCES),
                             notifications)
    started = time.perf_counter()
    result = service.reserve(MAYA, R7, DECEMBER_1)
    seconds = time.perf_counter() - started
    print("BookingService.reserve(Maya, R7, 1-2 December)")
    print(f"  {result.outcome} in {seconds:.2f} s" if seconds >= 0.1 else f"  {result.outcome} in {seconds * 1000:.1f} ms")


def shutdown(drain: bool) -> None:
    sender = QueuedNotificationSender(EmailNotificationSender(send_seconds=1), capacity=10, workers=1)
    for number in range(10):
        sender.send_confirmation(Confirmation(f"R{101 + number}", f"guest{number}@example.com", "R7",
                                              date(2026, 12, 1 + number), date(2026, 12, 2 + number)))
    while sender.counts().completed < 3:
        time.sleep(0.05)
    counts = sender.counts()
    print(f"Stopping with {counts.accepted} confirmations accepted and {counts.completed} sent so far...")
    if drain:
        print(f"Draining the notification queue: {counts.accepted - counts.completed} to go")
    sender.close(drain=drain)
    counts = sender.counts()
    print(("" if drain else "(no drain) ") + "Notification worker stopped.")
    print(f"accepted={counts.accepted}  completed={counts.completed}  queued={counts.queued}")
    print(f"accepted == completed + queued: {counts.accepted == counts.completed + counts.queued}")


if __name__ == "__main__":
    print("## Step 1 · The email inside the request (HOTEL_EMAIL_SECONDS=1)\n")
    one_booking(EmailNotificationSender(send_seconds=1))
    print()
    reset_database()
    with app("--no-queue"):
        burst()

    print("\n## Step 2 · The same booking with a queue in front of the sender\n")
    queued = QueuedNotificationSender(EmailNotificationSender(send_seconds=1), capacity=10, workers=1)
    one_booking(queued)
    counts = queued.counts()
    print(f"  completed={counts.completed}  queued={counts.queued}")
    queued.close(drain=False)

    print("\n## Step 3 · Burst into an unbounded queue (HOTEL_QUEUE_CAPACITY=10000)\n")
    reset_database()
    with app(HOTEL_QUEUE_CAPACITY="10000"):
        burst()

    print("\n## Step 5 · Burst into the bounded queue (capacity 10, one worker)\n")
    reset_database()
    with app():
        burst()
        time.sleep(11)
        print("\nGET /stats, eleven seconds later")
        print(stats())

    print("\n## Step 6 · Stopping with ten confirmations queued, one second each\n")
    shutdown(drain=True)
    print()
    shutdown(drain=False)
