# tools/crash_window_experiment.py
"""Runs one booking through every crash window of P17 and checks the effects at the end.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/crash_window_experiment.py

It empties the databases first (docker compose down -v), so run it only on your laptop.

  W2  after the charge, before the saga records it         HOTEL_CRASH_AFTER_CHARGE=1   (Maya, R101)
  W4  after the relay publishes, before it marks sent       HOTEL_CRASH_BEFORE_MARK=1    (Nora, R102)
  W6  after the email is recorded, before the ack           HOTEL_CRASH_BEFORE_ACK=1     (Nora, R103)
  W5  after the email is sent, before its record commits    HOTEL_CRASH_AFTER_SEND=1     (Omar, R104)
After each crash the app is started again normally, which finishes whatever was left.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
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
SENT = re.compile(r"Email for (R\d+) sent \(note (\d+)\)")
EMAILS: list[str] = []  # every "Email for ... sent" line, from every run of the app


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
                if self.process.poll() is not None:
                    return  # it may have crashed on purpose while starting (a pending note)
                time.sleep(0.5)

    def finish(self, seconds: float = 3) -> list[str]:
        """Waits for a crash on purpose, or lets a normal run work for a few seconds and stops it."""
        try:
            self.process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait()
        time.sleep(0.2)
        EMAILS.extend(line for line in self.log if SENT.search(line))
        return [line for line in self.log if "HOTEL_CRASH" in line or "Recovery" in line or "Email for" in line
                or "already handled" in line]


def book(request_file: str) -> str:
    request = urllib.request.Request(f"{BASE}/reservations", method="POST",
                                     data=(PROJECT / request_file).read_bytes().strip(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return f"{response.status} {response.read().decode()}"
    except OSError as error:
        return f"no answer ({error.__class__.__name__})"


def window(name: str, switch: str, request_file: str, reservation: str) -> None:
    print(f"\n## {name}\n")
    app = App(**{switch: "1"})
    print(f"  POST {request_file}: {book(request_file)}")
    for line in app.finish(seconds=10):
        print(f"  app ({switch}=1): {line}")
    show(reservation, "left behind")
    app = App()
    for line in app.finish():
        print(f"  app (normal start): {line}")
    show(reservation, "after the restart")


def show(reservation: str, when: str) -> None:
    status = sql(DB_PORT, "hotel", f"SELECT status FROM reservations WHERE id = '{reservation}'")
    run_row = sql(DB_PORT, "hotel", f"SELECT state, outcome FROM saga_runs WHERE reservation_id = '{reservation}'")
    outbox = sql(DB_PORT, "hotel", f"SELECT id, sent FROM outbox WHERE reservation_id = '{reservation}'")
    emails = sql(DB_PORT, "hotel", f"SELECT note_id FROM emails WHERE reservation_id = '{reservation}'")
    charges = sql(PAYMENTS_PORT, "payments", f"SELECT request_id, kind FROM charges WHERE reservation_id = '{reservation}'")
    print(f"  {when}: reservation {status[0][0] if status else '-'}; saga_runs {run_row[0] if run_row else '-'}; "
          f"outbox {outbox}; emails {[row[0] for row in emails]}; charges {charges}")


if __name__ == "__main__":
    reset()
    window("W2 · after the charge, before the saga records it", "HOTEL_CRASH_AFTER_CHARGE",
           "docs/requests/maya-r7.json", "R101")
    window("W4 · after the relay publishes, before it marks sent", "HOTEL_CRASH_BEFORE_MARK",
           "docs/requests/nora-r8.json", "R102")
    window("W6 · after the email is recorded, before the ack", "HOTEL_CRASH_BEFORE_ACK",
           "docs/requests/nora-r7.json", "R103")
    window("W5 · after the email is sent, before its record commits", "HOTEL_CRASH_AFTER_SEND",
           "docs/requests/omar-r8-december.json", "R104")

    print("\n## The effects, counted at the end\n")
    print(f"  reservations: {sql(DB_PORT, 'hotel', 'SELECT id, status FROM reservations ORDER BY id')}")
    print(f"  saga_runs: {sql(DB_PORT, 'hotel', 'SELECT reservation_id, state FROM saga_runs ORDER BY 1')}")
    charges = sql(PAYMENTS_PORT, "payments", "SELECT reservation_id, count(*) FROM charges WHERE kind = 'charge' "
                  "GROUP BY 1 ORDER BY 1")
    print(f"  charges per reservation: {charges}")
    print(f"  outbox notes per reservation: "
          f"{sql(DB_PORT, 'hotel', 'SELECT reservation_id, count(*) FROM outbox GROUP BY 1 ORDER BY 1')}")
    print(f"  rows in emails: {sql(DB_PORT, 'hotel', 'SELECT note_id, reservation_id FROM emails ORDER BY 1')}")
    sent = Counter(SENT.search(line).group(1) for line in EMAILS)
    print(f"  emails actually sent, per reservation: {dict(sorted(sent.items()))}")
