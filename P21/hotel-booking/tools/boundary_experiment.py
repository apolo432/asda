# tools/boundary_experiment.py
"""Collects the evidence for docs/service-boundaries.md (P13). No code of the app changes in P13.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/boundary_experiment.py

It empties the databases first (docker compose down -v), so run it only on your laptop.

  Step 1   one booking, then every store is asked what it holds
  Step 4   the broker stopped (an event) and the card company stopped (a call), one booking each
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent

import psycopg  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
BROKER_PORT = os.getenv("HOTEL_BROKER_PORT", "6380")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
BASE = "http://localhost:5080"


def connect(port: str, database: str, user: str = "hotel") -> psycopg.Connection:
    return psycopg.connect(host="localhost", port=port, dbname=database, user=user, password="hotel",
                           autocommit=True)


def sql(port: str, database: str, query: str) -> list[tuple]:
    with connect(port, database) as connection:
        return connection.execute(query).fetchall()


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=PROJECT).stdout.strip()


def reset() -> None:
    if LOCAL:
        admin = os.getenv("EXPERIMENT_ADMIN_USER", "postgres")
        for port, database, script in ((DB_PORT, "hotel", "db/init.sql"), (PAYMENTS_PORT, "payments", "db/payments.sql")):
            with connect(port, "postgres", admin) as connection:
                connection.execute(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)")
                connection.execute(f"CREATE DATABASE {database} OWNER hotel")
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


def service(action: str, name: str) -> None:
    if LOCAL:
        subprocess.run(os.environ[f"EXPERIMENT_{name.upper()}_{action.upper()}"], shell=True, capture_output=True)
    else:
        run("docker", "compose", action, name)


@contextmanager
def app():
    process = subprocess.Popen([sys.executable, "main.py"], cwd=PROJECT, env={**os.environ, "PYTHONUNBUFFERED": "1"},
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log: list[str] = []
    threading.Thread(target=lambda: log.extend(process.stdout), daemon=True).start()
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"{BASE}/stats", timeout=1)
                break
            except OSError:
                if process.poll() is not None:
                    sys.exit("python main.py stopped: is port 5080 free and is Docker running?")
                time.sleep(0.5)
        yield log
    finally:
        process.terminate()
        process.wait()


def book(request_file: str) -> None:
    request = urllib.request.Request(f"{BASE}/reservations", method="POST",
                                     data=(PROJECT / request_file).read_bytes().strip(),
                                     headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            answer = f"{response.status} {response.read().decode()}"
    except urllib.error.HTTPError as error:
        answer = f"{error.code} {error.read().decode()}"
    print(f"  POST {request_file}: {answer}  ({time.perf_counter() - started:.2f} s)")


def show(label: str, port: str, database: str, query: str) -> None:
    rows = sql(port, database, query)
    print(f"  {label}: " + ("; ".join(" | ".join(str(value) for value in row) for row in rows) or "none"))


def step_1() -> None:
    print("## Step 1 · One booking, and the writes it leaves\n")
    with app():
        book("docs/requests/maya-r7.json")
        time.sleep(2)
    show("hotel tables", DB_PORT, "hotel",
         "SELECT string_agg(tablename, ', ' ORDER BY tablename) FROM pg_tables WHERE schemaname = 'public'")
    show("payments tables", PAYMENTS_PORT, "payments",
         "SELECT string_agg(tablename, ', ' ORDER BY tablename) FROM pg_tables WHERE schemaname = 'public'")
    show("reservations", DB_PORT, "hotel", "SELECT id, guest_name, room, check_in, check_out, status FROM reservations")
    show("saga_runs", DB_PORT, "hotel", "SELECT reservation_id, state, outcome, charge_request, amount FROM saga_runs")
    show("outbox", DB_PORT, "hotel", "SELECT id, event, reservation_id, sent FROM outbox")
    show("emails", DB_PORT, "hotel", "SELECT note_id, reservation_id FROM emails")
    show("charges", PAYMENTS_PORT, "payments", "SELECT request_id, reservation_id, kind, amount FROM charges")
    show("Maya's card", PAYMENTS_PORT, "payments", "SELECT balance FROM accounts WHERE guest_email = 'maya@example.com'")
    cli = ["redis-cli", "-p", BROKER_PORT] if LOCAL else ["docker", "compose", "exec", "broker", "redis-cli"]
    print("  broker, XRANGE notes - +: " + " ".join(run(*cli, "XRANGE", "notes", "-", "+").split()))


def step_4() -> None:
    print("\n## Step 4 · An event and a call, each with its far side down\n")
    with app() as log:
        service("stop", "broker")
        print("  broker stopped")
        book("docs/requests/nora-r8.json")
        show("outbox", DB_PORT, "hotel", "SELECT id, reservation_id, sent FROM outbox ORDER BY id")
        service("start", "broker")
        print("  broker started")
        for _ in range(50):
            if sql(DB_PORT, "hotel", "SELECT count(*) FROM emails")[0][0] == 2:
                break
            time.sleep(0.2)
        show("outbox", DB_PORT, "hotel", "SELECT id, reservation_id, sent FROM outbox ORDER BY id")
        show("emails", DB_PORT, "hotel", "SELECT note_id, reservation_id FROM emails ORDER BY note_id")

        service("stop", "payments")
        print("  card company stopped")
        book("docs/requests/nora-r7.json")
        show("saga_runs R103", DB_PORT, "hotel",
             "SELECT state, outcome, charge_request, refund_request FROM saga_runs WHERE reservation_id = 'R103'")
        show("reservation R103", DB_PORT, "hotel", "SELECT id, status FROM reservations WHERE id = 'R103'")
        service("start", "payments")
        print("  card company started; nothing happens until the app starts again")
    with app() as log:
        time.sleep(1)
        for line in log:
            if "Recovery" in line:
                print(f"  app: {line.strip()}")
    show("saga_runs R103", DB_PORT, "hotel", "SELECT state, outcome FROM saga_runs WHERE reservation_id = 'R103'")
    show("charges R103", PAYMENTS_PORT, "payments",
         "SELECT request_id, kind, amount FROM charges WHERE reservation_id = 'R103'")
    show("Nora's card", PAYMENTS_PORT, "payments", "SELECT balance FROM accounts WHERE guest_email = 'nora@example.com'")


if __name__ == "__main__":
    reset()
    step_1()
    step_4()
