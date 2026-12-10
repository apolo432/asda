# tools/poison_experiment.py
"""Runs the P15 delivery experiments and prints the evidence for docs/delivery-trace.md.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/poison_experiment.py

It empties the databases first (docker compose down -v), so run it only on your laptop.

  A  a normal note: published, consumed, recorded, acknowledged
  B  the consumer dies after the email and before the ack: handed back, recognised, one email
  C  a poison entry (not a note at all): four attempts, then notes.dead - and a note behind it is not held up
  D  the mail server refuses one guest's email: four attempts, dead-lettered; fixed, replayed, one email
  E  a replay of a note that was already emailed: skipped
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

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
BROKER_PORT = os.getenv("HOTEL_BROKER_PORT", "6380")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
BASE = "http://localhost:5080"
STARTED = time.monotonic()


def sql(query: str) -> list[tuple]:
    with psycopg.connect(host="localhost", port=DB_PORT, dbname="hotel", user="hotel", password="hotel",
                         autocommit=True) as connection:
        return connection.execute(query).fetchall()


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=PROJECT).stdout.strip()


def broker(*command: str) -> str:
    cli = ["redis-cli", "-p", BROKER_PORT] if LOCAL else ["docker", "compose", "exec", "-T", "broker", "redis-cli"]
    return " ".join(run(*cli, *command).split())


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
            with psycopg.connect(host="localhost", port=REPLICA_PORT, dbname="hotel", user="hotel",
                                 password="hotel") as replica:
                if replica.execute("SELECT count(*) FROM rooms").fetchone()[0] == 2:
                    return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The databases did not start: check docker compose ps")


class App:
    def __init__(self, **env: str) -> None:
        self.log: list[tuple[float, str]] = []
        self.process = subprocess.Popen([sys.executable, "main.py"], cwd=PROJECT,
                                        env={**os.environ, "PYTHONUNBUFFERED": "1", **env},
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=self._read, daemon=True).start()
        for _ in range(60):
            try:
                urllib.request.urlopen(f"{BASE}/stats", timeout=1)
                return
            except OSError:
                if self.process.poll() is not None:
                    sys.exit("python main.py stopped:\n" + "".join(line for _, line in self.log))
                time.sleep(0.5)

    def _read(self) -> None:
        for line in self.process.stdout:
            self.log.append((time.monotonic() - STARTED, line.strip()))

    def wait_for(self, words: str, seconds: float = 15) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not any(words in line for _, line in self.log):
            time.sleep(0.1)

    def said(self, *words: str, since: float = 0) -> None:
        for at, line in self.log:
            if at >= since and any(word in line for word in words):
                print(f"  [{at:6.1f} s] app: {line}")

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait()


def now() -> float:
    return time.monotonic() - STARTED


def book(request_file: str) -> None:
    request = urllib.request.Request(f"{BASE}/reservations", method="POST",
                                     data=(PROJECT / request_file).read_bytes().strip(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            answer = f"{response.status} {response.read().decode()}"
    except OSError as error:
        answer = f"no answer ({error.__class__.__name__})"
    print(f"  [{now():6.1f} s] POST {request_file}: {answer}")


def state() -> None:
    print(f"  outbox: {sql('SELECT id, reservation_id, sent FROM outbox ORDER BY id')}")
    print(f"  emails: {sql('SELECT note_id, reservation_id FROM emails ORDER BY note_id')}")
    print(f"  broker: XLEN notes {broker('XLEN', 'notes')}, pending {broker('XPENDING', 'notes', 'email')}, "
          f"XLEN notes.dead {broker('XLEN', 'notes.dead')}")


if __name__ == "__main__":
    reset()

    print("## A · A normal note\n")
    app = App()
    mark = now()
    book("docs/requests/maya-r7.json")
    app.wait_for("(note 9001)")
    app.said("Email for", since=mark)
    state()
    app.stop()

    print("\n## B · The consumer dies after the email and before the ack\n")
    app = App(HOTEL_CRASH_BEFORE_ACK="1")
    mark = now()
    book("docs/requests/nora-r8.json")
    app.process.wait(timeout=15)
    app.said("Email for", "HOTEL_CRASH_BEFORE_ACK", since=mark)
    state()
    mark = now()
    app = App()
    app.wait_for("again: already handled")
    app.said("Email for", "already handled", since=mark)
    state()
    app.stop()

    print("\n## C · A poison entry, and a note behind it\n")
    app = App()
    mark = now()
    print(f"  [{now():6.1f} s] XADD notes * note x (not a note): {broker('XADD', 'notes', '*', 'note', 'x')}")
    time.sleep(0.3)
    book("docs/requests/nora-r7.json")
    app.wait_for("Dead-lettered")
    app.said("failed (attempt", "Dead-lettered", "Email for", since=mark)
    state()

    print("\n## D · The mail server refuses one guest's email\n")
    app.stop()
    app = App(HOTEL_EMAIL_REFUSE="R104")
    mark = now()
    book("docs/requests/omar-r8-december.json")
    app.wait_for("Dead-lettered entry", seconds=20)
    time.sleep(0.5)
    app.said("failed (attempt", "Dead-lettered", "Email for", since=mark)
    state()
    print("\n  python tools/replay_dead.py")
    print("  " + run(sys.executable, "tools/replay_dead.py").replace("\n", "\n  "))
    app.stop()
    print("\n  the cause fixed (the app started without HOTEL_EMAIL_REFUSE), then:")
    app = App()
    mark = now()
    print("  python tools/replay_dead.py --replay")
    print("  " + run(sys.executable, "tools/replay_dead.py", "--replay").replace("\n", "\n  "))
    app.wait_for("(note 9004)")
    time.sleep(2.5)
    app.said("Email for", "failed (attempt", "Dead-lettered", "already handled", since=mark)
    state()

    print("\n## E · A replay of a note that was already emailed\n")
    mark = now()
    entry = broker("XADD", "notes.dead", "*", "note", "9001", "event", "BookingConfirmed", "reservation", "R101",
                   "payload", sql("SELECT payload::text FROM outbox WHERE id = 9001")[0][0],
                   "reason", "put here by hand for the experiment", "attempts", "4")
    print(f"  note 9001 put into notes.dead by hand: {entry}")
    print("  " + run(sys.executable, "tools/replay_dead.py", "--replay").replace("\n", "\n  "))
    app.wait_for("Note 9001 again")
    app.said("Note 9001", "Email for R101", since=mark)
    state()
    app.stop()
