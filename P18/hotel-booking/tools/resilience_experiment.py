# tools/resilience_experiment.py
"""P18: 60 bookings in 4 seconds against a slow card company - 5 s a call without and with the guards,
then 0.3 s a call with the guards.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/resilience_experiment.py

It empties the databases before each run (docker compose down -v), so run it only on your laptop.
For each run it prints what the guests were told and how long they waited, how searches fared meanwhile,
how many calls reached the card company, and - after a normal restart has finished every saga - whether
any money was lost or taken twice.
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
from collections import Counter
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent

import psycopg  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
BROKER_PORT = os.getenv("HOTEL_BROKER_PORT", "6380")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
BASE = "http://localhost:5080"
BOOKINGS, SECONDS = 60, 4.0


def sql(port: str, database: str, query: str) -> list[tuple]:
    with psycopg.connect(host="localhost", port=port, dbname=database, user="hotel", password="hotel",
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
        run("redis-cli", "-p", BROKER_PORT, "FLUSHALL")
    else:
        run("docker", "compose", "down", "-v")
        run("docker", "compose", "up", "-d", "--wait")
    for _ in range(120):
        try:
            if sql(REPLICA_PORT, "hotel", "SELECT count(*) FROM rooms")[0][0] == 2:
                return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The databases did not start: check docker compose ps")


class App:
    def __init__(self, **env: str) -> None:
        self.log: list[str] = []
        self.process = subprocess.Popen([sys.executable, "main.py"], cwd=PROJECT,
                                        env={**os.environ, "PYTHONUNBUFFERED": "1", **env},
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=lambda: self.log.extend(line.strip() for line in self.process.stdout),
                         daemon=True).start()
        for _ in range(60):
            try:
                urllib.request.urlopen(f"{BASE}/stats", timeout=1)
                return
            except OSError:
                time.sleep(0.5)
        sys.exit("python main.py did not answer:\n" + "\n".join(self.log))

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait()
        time.sleep(0.2)


def body(number: int) -> bytes:
    room = "R7" if number % 2 == 0 else "R8"
    day = number // 2 + 1
    guest = number // 2 % 15 + 1
    return json.dumps({"guestName": f"Guest {number}", "guestEmail": f"guest{guest}{room}@example.com", "room": room,
                       "checkIn": f"2027-01-{day:02d}", "checkOut": f"2027-01-{day + 1:02d}"}).encode()


def post(number: int, answers: list[tuple[str, float]]) -> None:
    request = urllib.request.Request(f"{BASE}/reservations", method="POST", data=body(number),
                                     headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            status = f"{response.status}"
    except urllib.error.HTTPError as error:
        status = f"{error.code} {json.loads(error.read()).get('title')}"
    except OSError as error:
        status = f"no answer ({error.__class__.__name__})"
    answers.append((status, time.perf_counter() - started))


def search_while(stop: threading.Event, waits: list[float]) -> None:
    url = f"{BASE}/rooms/availability?checkIn=2027-02-01&checkOut=2027-02-02"
    while not stop.is_set():
        started = time.perf_counter()
        try:
            urllib.request.urlopen(url, timeout=60).read()
        except OSError:
            pass
        waits.append(time.perf_counter() - started)
        stop.wait(0.25)


def experiment(guards: str, card_seconds: str) -> None:
    print(f"\n## HOTEL_RESILIENCE={guards}, HOTEL_CARD_SECONDS={card_seconds}: {BOOKINGS} bookings in {SECONDS:.0f} s\n")
    reset()
    app = App(HOTEL_RESILIENCE=guards, HOTEL_CARD_SECONDS=card_seconds)
    answers: list[tuple[str, float]] = []
    searches: list[float] = []
    stop = threading.Event()
    searcher = threading.Thread(target=search_while, args=(stop, searches))
    searcher.start()
    threads = []
    started = time.perf_counter()
    for number in range(BOOKINGS):
        thread = threading.Thread(target=post, args=(number, answers))
        thread.start()
        threads.append(thread)
        time.sleep(SECONDS / BOOKINGS)
    for thread in threads:
        thread.join()
    stop.set()
    searcher.join()
    took = time.perf_counter() - started
    guards_did = json.loads(urllib.request.urlopen(f"{BASE}/stats", timeout=5).read()).get("cardCompanyGuards")
    app.stop()

    counted = Counter(status for status, _ in answers)
    waits = sorted(seconds for _, seconds in answers)
    print(f"  answers: {dict(sorted(counted.items()))}")
    print(f"  booking wait: median {statistics.median(waits):.2f} s, slowest {waits[-1]:.2f} s; all answered after {took:.1f} s")
    print(f"  searches during the burst: {len(searches)}, median {statistics.median(searches) * 1000:.0f} ms, "
          f"slowest {max(searches) * 1000:.0f} ms")
    calls = sql(PAYMENTS_PORT, "payments", "SELECT count(*) FROM charges WHERE request_id LIKE 'c-%'")[0][0]
    print(f"  charge requests that reached the card company: {calls}")
    if guards_did:
        print(f"  GET /stats, cardCompanyGuards: {guards_did}")

    # A normal start finishes every saga the burst left halfway (refunds owed, voids), then the money is checked.
    app = App()
    time.sleep(3)
    app.stop()
    recovered = [line for line in app.log if line.startswith("Recovery")]
    print(f"  normal restart: {len(recovered)} runs finished ({Counter(line.split(', now ')[1].rstrip('.') for line in recovered)})")
    states = dict(sql(DB_PORT, "hotel", "SELECT state, count(*) FROM saga_runs GROUP BY state"))
    confirmed = {row[0] for row in sql(DB_PORT, "hotel", "SELECT id FROM reservations WHERE status = 'Confirmed'")}
    net = dict(sql(PAYMENTS_PORT, "payments",
                   "SELECT reservation_id, sum(CASE kind WHEN 'charge' THEN amount WHEN 'refund' THEN -amount ELSE 0 END) "
                   "FROM charges GROUP BY reservation_id"))
    wrong = [reservation for reservation, amount in net.items()
             if (reservation in confirmed and amount != 120) or (reservation not in confirmed and amount != 0)]
    print(f"  saga_runs: {states}; Confirmed {len(confirmed)}; money wrong for: {wrong or 'none'}")


if __name__ == "__main__":
    experiment("0", "5")    # no guards, a card company 5 s slow
    experiment("1", "5")    # the guards, the same slow card company
    experiment("1", "0.3")  # the guards, a card company inside its deadline
