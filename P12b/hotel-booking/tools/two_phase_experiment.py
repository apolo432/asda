# tools/two_phase_experiment.py
"""Runs the P12b experiments and prints the evidence for docs/two-databases.md.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/two_phase_experiment.py

It empties all the databases first (docker compose down -v), so run it only on your laptop.

  Step 2   the app's two commits done by hand: one after the other with a crash between them,
           then with PREPARE TRANSACTION first
  Step 3   bookings through the app: paid, declined, payments database stopped, and back
  Step 5   the app dies between the phases (HOTEL_CRASH_BETWEEN_PHASES=1); Omar waits on a promise;
           both halves are finished from the decisions table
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

import psycopg  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # PostgreSQL and Redis without Docker, for checking this script
BASE = "http://localhost:5080"


def connect(port: str, database: str, user: str = "hotel") -> psycopg.Connection:
    return psycopg.connect(host="localhost", port=port, dbname=database, user=user, password="hotel",
                           autocommit=True)


def hotel() -> psycopg.Connection:
    return connect(DB_PORT, "hotel")


def payments() -> psycopg.Connection:
    return connect(PAYMENTS_PORT, "payments")


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=PROJECT).stdout.strip()


def local_reset(port: str, database: str, script: str) -> None:
    admin = os.getenv("EXPERIMENT_ADMIN_USER", "postgres")
    with connect(port, "postgres", admin) as connection:
        for (gid,) in connection.execute("SELECT gid FROM pg_prepared_xacts").fetchall():
            connection.execute(f"ROLLBACK PREPARED '{gid}'")
        connection.execute(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)")
        connection.execute(f"CREATE DATABASE {database} OWNER hotel")
    run("psql", "-q", "-h", "localhost", "-p", port, "-U", "hotel", "-d", database, "-f", script)


def reset_databases() -> None:
    if LOCAL:
        local_reset(DB_PORT, "hotel", "db/init.sql")
        local_reset(PAYMENTS_PORT, "payments", "db/payments.sql")
        run("redis-cli", "FLUSHALL")
    else:
        run("docker", "compose", "down", "-v")
        run("docker", "compose", "up", "-d", "--wait")
    for _ in range(120):
        try:
            with connect(REPLICA_PORT, "hotel") as replica, payments() as accounts:
                if replica.execute("SELECT count(*) FROM rooms").fetchone()[0] == 2 \
                        and accounts.execute("SELECT count(*) FROM accounts").fetchone()[0] > 0:
                    return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The databases did not start: check docker compose ps")


def stop_payments() -> None:
    if LOCAL:
        subprocess.run(os.environ["EXPERIMENT_PAYMENTS_STOP"], shell=True, capture_output=True)
    else:
        run("docker", "compose", "stop", "payments")


def start_payments() -> None:
    if LOCAL:
        subprocess.run(os.environ["EXPERIMENT_PAYMENTS_START"], shell=True, capture_output=True)
    else:
        run("docker", "compose", "start", "payments")
    for _ in range(60):
        try:
            with payments():
                return
        except psycopg.Error:
            time.sleep(0.5)


@contextmanager
def app(**env: str):
    process = subprocess.Popen([sys.executable, "main.py"], cwd=PROJECT,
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
                    sys.exit("python main.py stopped: is port 5080 free and is Docker running?")
                time.sleep(0.5)
        yield process, log
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()


def book(body_file: str, timeout: float = 30) -> str:
    request = urllib.request.Request(f"{BASE}/reservations", method="POST",
                                     data=(PROJECT / body_file).read_bytes().strip(),
                                     headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            answer = f"{response.status} {response.read().decode()}"
    except urllib.error.HTTPError as error:
        answer = f"{error.code} {error.read().decode()}"
    except OSError as error:
        answer = f"no answer ({error.__class__.__name__}: {error})"
    seconds = time.perf_counter() - started
    print(f"  POST {body_file}: {answer}  ({seconds * 1000:.0f} ms)")
    return answer


def guest(email: str) -> str:
    with payments() as accounts:
        balance = accounts.execute("SELECT balance FROM accounts WHERE guest_email = %s", (email,)).fetchone()[0]
        paid = accounts.execute("SELECT reservation_id, amount FROM payments WHERE guest_email = %s ORDER BY 1",
                                (email,)).fetchall()
    with hotel() as rooms:
        booked = rooms.execute("SELECT id, room, check_in, check_out FROM reservations "
                               "WHERE guest_email = %s AND status = 'Confirmed' ORDER BY id", (email,)).fetchall()
    shown_bookings = ", ".join(f"{r[0]} {r[1]} {r[2]:%d}-{r[3]:%d %b}" for r in booked) or "none"
    shown_payments = ", ".join(f"{p[0]} {p[1]}" for p in paid) or "none"
    return f"bookings: {shown_bookings}; payments: {shown_payments}; balance {balance}"


def prepared() -> str:
    lines = []
    for name, connection in (("hotel", hotel()), ("payments", payments())):
        with connection:
            gids = [row[0] for row in connection.execute("SELECT gid FROM pg_prepared_xacts ORDER BY gid")]
        lines.append(f"{name}: {', '.join(gids) or 'none'}")
    return "; ".join(lines)


def insert_booking(connection: psycopg.Connection, reservation: str) -> None:
    connection.execute("INSERT INTO reservations VALUES (%s, 'Omar', 'omar@example.com', 'R8', "
                       "'2026-12-24', '2026-12-25', 'Confirmed')", (reservation,))


def take_deposit(connection: psycopg.Connection, reservation: str) -> None:
    connection.execute("UPDATE accounts SET balance = balance - 120 WHERE guest_email = 'omar@example.com'")
    connection.execute("INSERT INTO payments VALUES (%s, 'omar@example.com', 120)", (reservation,))


def step_2() -> None:
    print("## Step 2, Part A · One after the other, and the app dies between the commits\n")
    first, second = hotel(), payments()
    first.execute("BEGIN")
    insert_booking(first, "R901")
    second.execute("BEGIN")
    take_deposit(second, "R901")
    print("  both pieces of work done, nothing committed")
    first.execute("COMMIT")
    print("  hotel database: COMMIT")
    second.close()  # the app dies before the second COMMIT: PostgreSQL rolls that transaction back
    first.close()
    print("  the app dies before the payments COMMIT")
    print(f"  Omar now: {guest('omar@example.com')}")
    with hotel() as repair:
        repair.execute("DELETE FROM reservations WHERE id = 'R901'")
    print("  repaired by hand: DELETE FROM reservations WHERE id = 'R901'")

    print("\n## Step 2, Part B · Promises first, and the same crash\n")
    first, second = hotel(), payments()
    first.execute("BEGIN")
    insert_booking(first, "R902")
    first.execute("PREPARE TRANSACTION 'booking-R902'")
    second.execute("BEGIN")
    take_deposit(second, "R902")
    second.execute("PREPARE TRANSACTION 'payment-R902'")
    print(f"  both prepared. Omar now: {guest('omar@example.com')}")
    first.close()
    second.close()
    print(f"  both sessions closed. Still prepared: {prepared()}")
    with hotel() as coordinator, payments() as accounts:
        coordinator.execute("INSERT INTO decisions (reservation_id, decision) VALUES ('R902', 'commit')")
        print("  decision written: decisions R902 commit")
        coordinator.execute("COMMIT PREPARED 'booking-R902'")
        accounts.execute("COMMIT PREPARED 'payment-R902'")
    print("  COMMIT PREPARED on both")
    print(f"  Omar now: {guest('omar@example.com')}")


def step_3() -> None:
    print("\n## Step 3 · Bookings through the app\n")
    with app():
        book("docs/requests/maya-r8.json")
        print(f"  Maya: {guest('maya@example.com')}")
        book("docs/requests/ali-r7.json")
        print(f"  Ali:  {guest('ali@example.com')}")
        stop_payments()
        print("  payments database stopped")
        book("docs/requests/nora-r7.json")
        start_payments()
        print("  payments database started")
        book("docs/requests/nora-r7.json")
        print(f"  Nora: {guest('nora@example.com')}")
        print(f"  prepared transactions left: {prepared()}")


def step_5() -> None:
    print("\n## Step 5 · The coordinator dies between the phases\n")
    with app(HOTEL_CRASH_BETWEEN_PHASES="1") as (process, log):
        book("docs/requests/maya-r7.json", timeout=10)
        process.wait(timeout=10)
        print(f"  the app's last line: {log[-1].strip() if log else '(nothing)'}")
    with hotel() as coordinator:
        decisions = coordinator.execute("SELECT reservation_id, decision FROM decisions ORDER BY 1").fetchall()
    print(f"  decisions: {', '.join(f'{r[0]} {r[1]}' for r in decisions)}")
    print(f"  left behind: {prepared()}")
    print(f"  Maya: {guest('maya@example.com')}")

    with app():
        waiting = threading.Thread(target=book, args=("docs/requests/omar-r7.json",))
        waiting.start()
        time.sleep(2)
        with hotel() as watcher:
            for row in watcher.execute(
                    "SELECT wait_event_type, wait_event, pg_blocking_pids(pid), left(query, 40) FROM pg_stat_activity "
                    "WHERE datname = 'hotel' AND wait_event_type = 'Lock'"):
                print(f"  Omar's request waits: {row[0]} | {row[1]}, blocked by {row[2]}: {row[3]}...")
            locks = watcher.execute(
                "SELECT DISTINCT coalesce(c.relname, l.locktype) FROM pg_locks l "
                "LEFT JOIN pg_class c ON c.oid = l.relation WHERE l.pid IS NULL ORDER BY 1").fetchall()
            print(f"  locks no session holds (hotel): {', '.join(row[0] for row in locks)}")
        with payments() as accounts:
            locks = accounts.execute(
                "SELECT DISTINCT coalesce(c.relname, l.locktype) FROM pg_locks l "
                "LEFT JOIN pg_class c ON c.oid = l.relation WHERE l.pid IS NULL ORDER BY 1").fetchall()
            print(f"  locks no session holds (payments): {', '.join(row[0] for row in locks)}")

        with hotel() as coordinator, payments() as accounts:
            transaction = coordinator.execute(
                "SELECT reservation_id FROM decisions WHERE decision = 'commit' "
                "AND 'booking-' || reservation_id IN (SELECT gid FROM pg_prepared_xacts)").fetchone()[0]
            print(f"  decisions says {transaction} commit, so finish both - never the other way round:")
            coordinator.execute(f"COMMIT PREPARED 'booking-{transaction}'")
            accounts.execute(f"COMMIT PREPARED 'payment-{transaction}'")
            print(f"    COMMIT PREPARED 'booking-{transaction}'; COMMIT PREPARED 'payment-{transaction}'")
        waiting.join()
    print(f"  Maya: {guest('maya@example.com')}")
    print(f"  Omar: {guest('omar@example.com')}")
    print(f"  prepared transactions left: {prepared()}")


if __name__ == "__main__":
    reset_databases()
    step_2()
    step_3()
    step_5()
