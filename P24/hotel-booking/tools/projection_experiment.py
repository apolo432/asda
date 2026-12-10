# tools/projection_experiment.py
"""P19: the write side and the read side of the hotel, a projection that is behind, and two versions of
one message in the same log.

Run it from the hotel-booking folder, with Docker running and nothing on ports 5080 and 5081:
    python tools/projection_experiment.py

It empties the databases first (docker compose down -v), so run it only on your laptop. Step 1 runs the
P18 app from ../../P18/hotel-booking, which still writes contract 1.0 notes (no roomType).

  1  an old producer (P18, contract 1.0) books Omar
  2  the new app (P19, contract 1.1) books Maya; how long until the read side shows it
  3  the projection paused: Nora's booking is accepted, the read side does not show it, and says how far it got
  4  the projection resumed: it catches up
  5  rebuild from the log: the same answer, the old note still without a type
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
P18 = PROJECT.parent.parent / "P18" / "hotel-booking"

import psycopg  # noqa: E402
from redis import Redis  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
REPORT_PORT = os.getenv("HOTEL_REPORT_PORT", "5436")
BROKER = Redis(host="localhost", port=int(os.getenv("HOTEL_BROKER_PORT", "6380")), decode_responses=True)
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
WRITE, READ = "http://localhost:5080", "http://localhost:5081"


def report_sql(query: str) -> list[tuple]:
    with psycopg.connect(host="localhost", port=REPORT_PORT, dbname="reporting", user="report", password="report",
                         autocommit=True) as connection:
        cursor = connection.execute(query)
        return cursor.fetchall() if cursor.description else []


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=PROJECT).stdout.strip()


def reset() -> None:
    if LOCAL:
        admin = os.getenv("EXPERIMENT_ADMIN_USER", "postgres")
        for port, database, owner, script in ((DB_PORT, "hotel", "hotel", "db/init.sql"),
                                              (PAYMENTS_PORT, "payments", "hotel", "db/payments.sql"),
                                              (REPORT_PORT, "reporting", "report", "db/reporting.sql")):
            with psycopg.connect(host="localhost", port=port, dbname="postgres", user=admin, autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)")
                c.execute(f"CREATE DATABASE {database} OWNER {owner}")
            run("psql", "-q", "-h", "localhost", "-p", port, "-U", owner, "-d", database, "-f", script)
        run("redis-cli", "FLUSHALL")
        BROKER.flushall()
    else:
        run("docker", "compose", "down", "-v")
        run("docker", "compose", "up", "-d", "--wait")
    for _ in range(120):
        try:
            report_sql("SELECT count(*) FROM nights")
            with psycopg.connect(host="localhost", port=REPLICA_PORT, dbname="hotel", user="hotel",
                                 password="hotel") as replica:
                if replica.execute("SELECT count(*) FROM rooms").fetchone()[0] == 2:
                    return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The databases did not start: check docker compose ps")


class Program:
    def __init__(self, script: str, cwd: Path, ready: str, **env: str) -> None:
        self.log: list[str] = []
        self.process = subprocess.Popen([sys.executable, script], cwd=cwd, env={**os.environ, "PYTHONUNBUFFERED": "1", **env},
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=lambda: self.log.extend(line.strip() for line in self.process.stdout), daemon=True).start()
        for _ in range(60):
            try:
                urllib.request.urlopen(ready, timeout=1)
                return
            except OSError:
                time.sleep(0.25)
        sys.exit(f"{script} did not answer:\n" + "\n".join(self.log))

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait()


def book(body: dict) -> str:
    request = urllib.request.Request(f"{WRITE}/reservations", method="POST", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        answer = json.loads(response.read())
    print(f"  write side: POST /reservations ({body['guestName']}, {body['room']}): 201 {answer['id']}")
    return answer["id"]


def occupancy() -> dict:
    return json.loads(urllib.request.urlopen(f"{READ}/occupancy", timeout=5).read())


def show_read(label: str) -> dict:
    answer = occupancy()
    shown = ", ".join(f"{n['night']} {n['room']} {n['roomType']} {n['reservation']}" for n in answer["nights"])
    print(f"  read side ({label}): lastNote {answer['lastNote']}; nights: {shown or 'none'}")
    return answer


def until_read_shows(reservation: str, since: float) -> float:
    while not any(n["reservation"] == reservation for n in occupancy()["nights"]):
        time.sleep(0.01)
    return time.perf_counter() - since


def reporting(**env: str) -> Program:
    return Program("reporting_service.py", PROJECT, f"{READ}/occupancy", **env)


OMAR = {"guestName": "Omar", "guestEmail": "omar@example.com", "room": "R8", "checkIn": "2026-12-24", "checkOut": "2026-12-25"}
MAYA = {"guestName": "Maya", "guestEmail": "maya@example.com", "room": "R7", "checkIn": "2026-11-12", "checkOut": "2026-11-14"}
NORA = {"guestName": "Nora", "guestEmail": "nora@example.com", "room": "R8", "checkIn": "2026-11-20", "checkOut": "2026-11-22"}

if __name__ == "__main__":
    reset()

    print("## 1 · The old producer (P18, contract 1.0)\n")
    old = Program("main.py", P18, f"{WRITE}/stats")
    book(OMAR)
    time.sleep(1)
    old.stop()
    entry = BROKER.xrange("notes")[-1][1]
    print(f"  in the log: note {entry['note']}, payload {entry['payload']}")

    print("\n## 2 · The new app (P19, contract 1.1), and the read side\n")
    app = Program("main.py", PROJECT, f"{WRITE}/stats")
    read_side = reporting()
    time.sleep(1)
    show_read("after the old note")
    started = time.perf_counter()
    maya = book(MAYA)
    print(f"  the read side showed {maya} {until_read_shows(maya, started) * 1000:.0f} ms after the write was accepted")
    entry = BROKER.xrange("notes")[-1][1]
    print(f"  in the log: note {entry['note']}, payload {entry['payload']}")

    print("\n## 3 · The projection paused (HOTEL_REPORT_PAUSED=1)\n")
    read_side.stop()
    read_side = reporting(HOTEL_REPORT_PAUSED="1")
    nora = book(NORA)
    page = json.loads(urllib.request.urlopen(f"{WRITE}/reservations/{nora}", timeout=5).read())
    print(f"  write side: GET /reservations/{nora}: {page['status']}")
    stale = show_read("paused")
    print(f"  {nora} on the read side: {any(n['reservation'] == nora for n in stale['nights'])}; "
          f"the newest note in the log is {BROKER.xrange('notes')[-1][1]['note']}")
    time.sleep(3)
    show_read("still paused, 3 s later")

    print("\n## 4 · The projection resumed\n")
    read_side.stop()
    resumed = time.perf_counter()
    read_side = reporting()
    print(f"  {nora} shown {until_read_shows(nora, resumed) * 1000:.0f} ms after the reporting service was started again")
    show_read("caught up")

    print("\n## 5 · Rebuild from the log\n")
    read_side.stop()
    report_sql("TRUNCATE nights, handled_notes")
    BROKER.xgroup_setid("notes", "reporting", id="0")
    read_side = reporting()
    until_read_shows(nora, time.perf_counter())
    after = show_read("rebuilt")
    print(f"  nights without a room type: {sum(1 for n in after['nights'] if n['roomType'] is None)} "
          "(the 1.0 note never carried one; a rebuild cannot invent it)")
    read_side.stop()
    app.stop()
