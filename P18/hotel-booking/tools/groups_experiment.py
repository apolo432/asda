# tools/groups_experiment.py
"""P16 on the app itself: two consumer groups - email and reporting - on the one stream notes.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/groups_experiment.py

It empties all the databases first (docker compose down -v), so run it only on your laptop.

  1  both groups read Maya's note
  2  the reporting service is stopped; two more bookings; the email group keeps up, reporting lags
  3  the reporting service starts again and catches up from its own offset
  4  replay: the reporting group's offset is set back to 0; every note comes again, nothing is counted twice
  5  rebuild: the projection is emptied and the log replayed into it; the same nights come back
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent

import psycopg  # noqa: E402
from redis import Redis  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
REPORT_PORT = os.getenv("HOTEL_REPORT_PORT", "5436")
BROKER_PORT = int(os.getenv("HOTEL_BROKER_PORT", "6380"))
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
BASE = "http://localhost:5080"
BROKER = Redis(host="localhost", port=BROKER_PORT, decode_responses=True)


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
    def __init__(self, script: str) -> None:
        self.log: list[str] = []
        self.process = subprocess.Popen([sys.executable, script], cwd=PROJECT, env={**os.environ, "PYTHONUNBUFFERED": "1"},
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=lambda: self.log.extend(line.strip() for line in self.process.stdout), daemon=True).start()

    def lines(self, word: str) -> list[str]:
        return [line for line in self.log if word in line]

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait()


def book(request_file: str) -> None:
    request = urllib.request.Request(f"{BASE}/reservations", method="POST",
                                     data=(PROJECT / request_file).read_bytes().strip(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        print(f"  POST {request_file}: {response.status} {response.read().decode()}")


def groups() -> None:
    for group in BROKER.xinfo_groups("notes"):
        print(f"  group {group['name']:<9}: read up to {group['last-delivered-id']}, lag {group.get('lag')}, "
              f"pending {group['pending']}")


def nights() -> str:
    rows = report_sql("SELECT room, count(*) FROM nights GROUP BY room ORDER BY room")
    return ", ".join(f"{room}: {count} nights" for room, count in rows) or "none"


def settle(seconds: float = 2) -> None:
    time.sleep(seconds)


if __name__ == "__main__":
    reset()
    app = Program("main.py")
    for _ in range(60):
        try:
            urllib.request.urlopen(f"{BASE}/stats", timeout=1)
            break
        except OSError:
            time.sleep(0.5)

    print("## 1 · Both groups read Maya's note\n")
    reporting = Program("reporting_service.py")
    settle(1)
    book("docs/requests/maya-r7.json")
    settle()
    print(f"  app: {app.lines('Email for')}")
    print(f"  reporting: {reporting.lines('counted')}")
    groups()

    print("\n## 2 · Reporting stopped; two more bookings\n")
    reporting.stop()
    book("docs/requests/nora-r8.json")
    book("docs/requests/nora-r7.json")
    settle()
    print(f"  app: {app.lines('Email for')}")
    groups()
    print(f"  projection: {nights()}")

    print("\n## 3 · Reporting starts again\n")
    reporting = Program("reporting_service.py")
    settle()
    print(f"  reporting: {reporting.lines('counted')}")
    groups()
    print(f"  projection: {nights()}")

    print("\n## 4 · Replay: XGROUP SETID notes reporting 0\n")
    reporting.stop()
    BROKER.xgroup_setid("notes", "reporting", id="0")
    groups()
    reporting = Program("reporting_service.py")
    settle()
    print(f"  reporting: {reporting.lines('again')}")
    print(f"  projection: {nights()}   (unchanged)")
    print(f"  app: {len(app.lines('Email for'))} emails in all - the email group never saw the replay")

    print("\n## 5 · Rebuild: TRUNCATE nights, handled_notes; XGROUP SETID notes reporting 0\n")
    reporting.stop()
    report_sql("TRUNCATE nights, handled_notes")
    BROKER.xgroup_setid("notes", "reporting", id="0")
    print(f"  projection after TRUNCATE: {nights()}")
    reporting = Program("reporting_service.py")
    settle()
    print(f"  reporting: {reporting.lines('counted')}")
    print(f"  projection: {nights()}")
    groups()

    reporting.stop()
    app.stop()
