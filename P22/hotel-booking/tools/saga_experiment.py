# tools/saga_experiment.py
"""Runs the P12c experiments and prints the evidence for docs/outbox-trace.md, docs/saga-trace.md and
docs/clash-report.md.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/saga_experiment.py

It empties all the databases several times (docker compose down -v), so run it only on your laptop.
Step 1 runs the P12b app from ../../P12b/hotel-booking, because Step 1 is about P12b's queue.

  Step 1   P12b's app killed after a booking: the email in the queue is lost
  Step 2   the outbox: the broker stopped while Maya books; the app killed between publish and mark
  Step 3   the saga: a paid booking and a declined card
  Step 4   the app killed after the charge; a room out of service; a closed card; the in-tray
  Step 5   three edits of one special request: accepted, refused as stale, kept as a clash
"""
from __future__ import annotations

import json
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
P12B = PROJECT.parent.parent / "P12b" / "hotel-booking"

import psycopg  # noqa: E402

sys.path.insert(0, str(PROJECT))
from hotel_booking.api_tokens import TokenKeys  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
BROKER_PORT = os.getenv("HOTEL_BROKER_PORT", "6380")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
BASE = "http://localhost:5080"


def connect(port: str, database: str, user: str = "hotel") -> psycopg.Connection:
    return psycopg.connect(host="localhost", port=port, dbname=database, user=user, password="hotel",
                           autocommit=True)


def hotel_sql(query: str, *args) -> list[tuple]:
    with connect(DB_PORT, "hotel") as connection:
        cursor = connection.execute(query, args or None)
        return cursor.fetchall() if cursor.description else []


def payments_sql(query: str, *args) -> list[tuple]:
    with connect(PAYMENTS_PORT, "payments") as connection:
        cursor = connection.execute(query, args or None)
        return cursor.fetchall() if cursor.description else []


def run(*command: str, cwd: Path = PROJECT) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=cwd).stdout.strip()


def reset(project: Path) -> None:
    """Empty every database and start again from the project's own SQL files."""
    if LOCAL:
        admin = os.getenv("EXPERIMENT_ADMIN_USER", "postgres")
        for port, database, script in ((DB_PORT, "hotel", "db/init.sql"), (PAYMENTS_PORT, "payments", "db/payments.sql")):
            with connect(port, "postgres", admin) as connection:
                for (gid,) in connection.execute("SELECT gid FROM pg_prepared_xacts").fetchall():
                    connection.execute(f"ROLLBACK PREPARED '{gid}'")
                connection.execute(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)")
                connection.execute(f"CREATE DATABASE {database} OWNER hotel")
            run("psql", "-q", "-h", "localhost", "-p", port, "-U", "hotel", "-d", database, "-f", script, cwd=project)
        run("redis-cli", "FLUSHALL")
        run("redis-cli", "-p", BROKER_PORT, "FLUSHALL")
    else:
        run("docker", "compose", "down", "-v", cwd=project)
        run("docker", "compose", "up", "-d", "--wait", cwd=project)
    for _ in range(120):
        try:
            with connect(REPLICA_PORT, "hotel") as replica, connect(PAYMENTS_PORT, "payments") as accounts:
                if replica.execute("SELECT count(*) FROM rooms").fetchone()[0] == 2 \
                        and accounts.execute("SELECT count(*) FROM accounts").fetchone()[0] > 0:
                    return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The databases did not start: check docker compose ps")


def broker(action: str) -> None:
    if LOCAL:
        subprocess.run(os.environ[f"EXPERIMENT_BROKER_{action.upper()}"], shell=True, capture_output=True)
    else:
        run("docker", "compose", action, "broker")


def broker_cli(*command: str) -> str:
    if LOCAL:
        return run("redis-cli", "-p", BROKER_PORT, *command)
    return run("docker", "compose", "exec", "broker", "redis-cli", *command)


@contextmanager
def app(project: Path = PROJECT, **env: str):
    process = subprocess.Popen([sys.executable, "main.py"], cwd=project,
                               env={**os.environ, "PYTHONUNBUFFERED": "1", **env},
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
                    sys.exit("python main.py stopped: is port 5080 free and is Docker running?\n" + "".join(log))
                time.sleep(0.5)
        yield process, log
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()


def app_said(log: list[str], *words: str) -> None:
    for line in log:
        if any(word in line for word in words):
            print(f"  app: {line.strip()}")


def call(method: str, path: str, body: bytes | None = None, timeout: float = 30, token: str | None = None) -> str:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Reservation-Token"] = token  # P21: changing a booking needs its manage token
    request = urllib.request.Request(BASE + path, method=method, data=body, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return f"{response.status} {response.read().decode()}"
    except urllib.error.HTTPError as error:
        return f"{error.code} {error.read().decode()}"
    except OSError as error:
        return f"no answer ({error.__class__.__name__})"


def book(request_file: str, label: str = "") -> str:
    answer = call("POST", "/reservations", (PROJECT / request_file).read_bytes().strip())
    print(f"  POST {request_file}{label}: {answer}")
    return answer


def edit(label: str, body: dict) -> None:
    answer = call("PUT", "/reservations/R101/special-request", json.dumps(body).encode(),
                  token=TokenKeys.from_environment().issue("R101"))
    print(f"  {label}, basedOn {json.dumps(body['basedOn'])}: {answer}")


def wait_for(condition, seconds: float = 15) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.2)
    return False


def outbox_rows() -> str:
    return ", ".join(f"{r[0]} {r[1]} sent={'t' if r[2] else 'f'}"
                     for r in hotel_sql("SELECT id, reservation_id, sent FROM outbox ORDER BY id")) or "none"


def emails_rows() -> str:
    return ", ".join(f"{r[0]} {r[1]}" for r in hotel_sql("SELECT note_id, reservation_id FROM emails ORDER BY note_id")) \
        or "none"


def step_1() -> None:
    print("## Step 1 · P12b's app, killed after the commit\n")
    reset(P12B)
    with app(P12B, HOTEL_EMAIL_SECONDS="10") as (process, _):
        answer = call("POST", "/reservations", (PROJECT / "docs/requests/maya-r7.json").read_bytes().strip())
        print(f"  POST docs/requests/maya-r7.json: {answer}")
        print(f"  /stats: {call('GET', '/stats')}")
        process.kill()  # the way a crash stops it: no drain, no goodbye
        process.wait()
        print("  the app was killed")
    with app(P12B):
        print(f"  after the restart, /stats: {call('GET', '/stats')}")
        print(f"  GET /reservations/R101: {call('GET', '/reservations/R101')}")
        time.sleep(11)
        print("  eleven seconds later: no email was sent, and nothing records that one is owed")
    balance = payments_sql("SELECT balance FROM accounts WHERE guest_email = 'maya@example.com'")[0][0]
    status = hotel_sql("SELECT status FROM reservations WHERE id = 'R101'")[0][0]
    print(f"  hotel database: R101 {status}; payments database: Maya {balance}")


def step_2() -> None:
    print("\n## Step 2 · The outbox and the relay\n")
    reset(PROJECT)
    with app() as (_, log):
        broker("stop")
        print("  broker stopped")
        book("docs/requests/maya-r7.json")
        time.sleep(2)
        print(f"  outbox: {outbox_rows()}; emails: {emails_rows()}")
        app_said(log, "did not answer")
        broker("start")
        print("  broker started")
        wait_for(lambda: hotel_sql("SELECT count(*) FROM emails")[0][0] == 1)
        app_said(log, "again", "Email for")
        print(f"  outbox: {outbox_rows()}; emails: {emails_rows()}")

    with app(HOTEL_CRASH_BEFORE_MARK="1") as (process, log):
        book("docs/requests/nora-r7.json")
        process.wait(timeout=15)
        app_said(log, "HOTEL_CRASH_BEFORE_MARK")
        print(f"  outbox: {outbox_rows()}")
    with app() as (_, log):
        wait_for(lambda: hotel_sql("SELECT count(*) FROM outbox WHERE NOT sent")[0][0] == 0
                 and any("already handled" in line for line in log))
        app_said(log, "Email for", "already handled")
        print(f"  outbox: {outbox_rows()}; emails: {emails_rows()}")
        print(f"  broker: XLEN notes = {broker_cli('XLEN', 'notes')}")


def saga_row(reservation: str) -> str:
    rows = hotel_sql("SELECT state, outcome, note FROM saga_runs WHERE reservation_id = %s", reservation)
    return " | ".join(str(value) for value in rows[0]) if rows else "none"


def charges_of(reservation: str) -> str:
    return ", ".join(f"{r[0]} {r[1]} {r[2]}" for r in payments_sql(
        "SELECT request_id, kind, amount FROM charges WHERE reservation_id = %s ORDER BY request_id", reservation)) or "none"


def step_3() -> None:
    print("\n## Step 3 · The booking as a saga\n")
    reset(PROJECT)
    with app():
        book("docs/requests/maya-r7.json")
        book("docs/requests/ali-r7.json")
    for reservation in ("R101", "R102"):
        status = hotel_sql("SELECT status FROM reservations WHERE id = %s", reservation)[0][0]
        print(f"  {reservation}: reservation {status}; saga_runs {saga_row(reservation)}; card {charges_of(reservation)}")


def step_4() -> None:
    print("\n## Step 4 · When a later step is refused\n")
    with app(HOTEL_CRASH_AFTER_CHARGE="1") as (process, log):
        book("docs/requests/nora-r8.json")
        process.wait(timeout=15)
        app_said(log, "HOTEL_CRASH_AFTER_CHARGE")
    status = hotel_sql("SELECT status FROM reservations WHERE id = 'R103'")[0][0]
    print(f"  R103: reservation {status}; saga_runs {saga_row('R103')}; card {charges_of('R103')}")
    try:
        hotel_sql("INSERT INTO reservations (id, guest_name, guest_email, room, check_in, check_out, status) "
                  "VALUES ('R999', 'Omar', 'omar@example.com', 'R8', '2026-11-21', '2026-11-23', 'Confirmed')")
        print("  an overlapping booking typed in psql was accepted (it should not be)")
    except psycopg.Error as error:
        print(f"  an overlapping booking typed in psql while the app is down: {str(error).splitlines()[0]}")

    hotel_sql("UPDATE rooms SET in_service = false WHERE number = 'R8'")
    payments_sql("UPDATE accounts SET closed = true WHERE guest_email = 'nora@example.com'")
    print("  R8 taken out of service; Nora's card closed; the app started again")
    with app() as (_, log):
        time.sleep(1)
        app_said(log, "Recovery")
    status = hotel_sql("SELECT status FROM reservations WHERE id = 'R103'")[0][0]
    balance = payments_sql("SELECT balance FROM accounts WHERE guest_email = 'nora@example.com'")[0][0]
    print(f"  R103: reservation {status}; saga_runs {saga_row('R103')}; card {charges_of('R103')}; Nora {balance}")

    hotel_sql("UPDATE rooms SET in_service = true WHERE number = 'R8'")
    with app(HOTEL_CRASH_AFTER_CHARGE="1") as (process, log):
        book("docs/requests/maya-r8.json")
        process.wait(timeout=15)
        app_said(log, "HOTEL_CRASH_AFTER_CHARGE")
    hotel_sql("UPDATE rooms SET in_service = false WHERE number = 'R8'")
    print("  the same crash with Maya's open card (R104), R8 out of service again; the app started again")
    with app() as (_, log):
        time.sleep(1)
        app_said(log, "Recovery")
    balance = payments_sql("SELECT balance FROM accounts WHERE guest_email = 'maya@example.com'")[0][0]
    print(f"  R104: saga_runs {saga_row('R104')}; card {charges_of('R104')}; Maya {balance}")
    hotel_sql("UPDATE rooms SET in_service = true WHERE number = 'R8'")

    print("\n  the in-tray: SELECT ... FROM saga_runs WHERE state NOT IN ('done', 'compensated')")
    for row in hotel_sql("SELECT reservation_id, state, outcome, note FROM saga_runs "
                         "WHERE state NOT IN ('done', 'compensated') ORDER BY reservation_id"):
        print(f"    {' | '.join(str(value) for value in row)}")


def step_5() -> None:
    print("\n## Step 5 · One counter per machine\n")
    with app():
        edit("Maya's phone: late checkout", {"specialRequest": "late checkout", "basedOn": {}})
        edit("Maya's phone: early check-in", {"specialRequest": "early check-in", "basedOn": {}})
        edit("the tablet: extra bed", {"specialRequest": "extra bed", "basedOn": {"B": 1}})
        edit("the tablet again, the same edit", {"specialRequest": "extra bed", "basedOn": {"B": 1}})
        print(f"  GET /reservations/R101: {call('GET', '/reservations/R101')}")
    for row in hotel_sql("SELECT reservation_id, kept_request, kept_version, other_request, other_version FROM clashes"):
        print(f"  clashes: {row[0]} kept {row[1]!r} {json.dumps(row[2])}, other {row[3]!r} {json.dumps(row[4])}")


if __name__ == "__main__":
    step_1()
    step_2()
    step_3()
    step_4()
    step_5()
