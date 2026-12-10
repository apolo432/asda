# tools/replica_experiment.py
"""Runs the P12 measurements and experiments and prints the evidence for docs/replica-lag.md.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/replica_experiment.py

It empties both databases first (docker compose down -v), so run it only on your laptop. It takes
about a minute: one step waits 10 seconds for an answer that never comes, on purpose.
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
from contextlib import contextmanager
from email.message import Message
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent

import psycopg  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
# In docker-compose.yml the hotel user is the superuser that may pause the replica and change settings.
ADMIN = os.getenv("EXPERIMENT_ADMIN_USER", "hotel")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # PostgreSQL and Redis without Docker, for checking this script
BASE = "http://localhost:5080"


def dsn(port: str, user: str = "hotel") -> str:
    return f"host=localhost port={port} user={user} password=hotel dbname=hotel"


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=PROJECT).stdout.strip()


def primary(user: str = ADMIN) -> psycopg.Connection:
    return psycopg.connect(dsn(DB_PORT, user), autocommit=True)


def replica(user: str = ADMIN) -> psycopg.Connection:
    return psycopg.connect(dsn(REPLICA_PORT, user), autocommit=True)


def stop_replica() -> None:
    if LOCAL:
        subprocess.run(os.environ["EXPERIMENT_REPLICA_STOP"], shell=True, capture_output=True)
    else:
        run("docker", "compose", "stop", "replica")


def start_replica() -> None:
    if LOCAL:
        subprocess.run(os.environ["EXPERIMENT_REPLICA_START"], shell=True, capture_output=True)
    else:
        run("docker", "compose", "start", "replica")
    wait_until_streaming()


def wait_until_streaming() -> None:
    for _ in range(120):
        try:
            with primary() as connection:
                if connection.execute("SELECT count(*) FROM pg_stat_replication WHERE state = 'streaming'").fetchone()[0]:
                    return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The replica is not streaming: check docker compose logs replica")


def reset_database() -> None:
    if LOCAL:
        admin = ["psql", "-q", "-h", "localhost", "-p", DB_PORT, "-U", ADMIN, "-d", "postgres", "-c"]
        run(*admin, "DROP DATABASE IF EXISTS hotel WITH (FORCE)")
        run(*admin, "CREATE DATABASE hotel OWNER hotel")
        # The slot already exists in a cluster that is not new: that one line fails, harmlessly.
        run("psql", "-q", "-h", "localhost", "-p", DB_PORT, "-U", "hotel", "-d", "hotel", "-f", "db/init.sql")
        run("redis-cli", "FLUSHALL")
    else:
        run("docker", "compose", "down", "-v")
        run("docker", "compose", "up", "-d", "--wait")
    for _ in range(120):
        try:
            with replica() as connection:
                if connection.execute("SELECT count(*) FROM rooms").fetchone()[0] == 2:
                    wait_until_streaming()
                    return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The replica did not get the rooms table: check docker compose ps")


@contextmanager
def app():
    process = subprocess.Popen([sys.executable, "main.py"], cwd=PROJECT, env={**os.environ, "PYTHONUNBUFFERED": "1"}, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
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


def call(method: str, path: str, body_file: str | None = None, cookie: str | None = None,
         timeout: float = 30) -> tuple[str, Message, str, float]:
    """Status, headers, body and seconds taken; status 000 when no answer came in time."""
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    data = (PROJECT / body_file).read_bytes().strip() if body_file else None
    request = urllib.request.Request(BASE + path, method=method, data=data, headers=headers)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return str(response.status), response.headers, response.read().decode(), time.perf_counter() - started
    except urllib.error.HTTPError as error:
        return str(error.code), error.headers, error.read().decode(), time.perf_counter() - started
    except (TimeoutError, OSError):
        return "000", Message(), "", time.perf_counter() - started


def book(body_file: str, timeout: float = 30) -> tuple[str, str | None]:
    status, headers, body, seconds = call("POST", "/reservations", body_file, timeout=timeout)
    cookie = headers.get("Set-Cookie")
    reservation = json.loads(body)["id"] if status == "201" else "-"
    print(f"  POST {body_file}: {status} {reservation} in {seconds * 1000:.1f} ms"
          + (f"   Set-Cookie: {cookie}" if cookie else ""))
    return reservation, cookie.split(";")[0] if cookie else None


def show_read(label: str, reservation: str, cookie: str | None = None) -> None:
    status, headers, body, _ = call("GET", f"/reservations/{reservation}", cookie=cookie)
    print(f"  {label}: {status}, Hotel-Read-From: {headers.get('Hotel-Read-From', '-')}  {body}")


def lag_now(connection: psycopg.Connection) -> str:
    replay_lag, behind = connection.execute(
        "SELECT replay_lag, pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) FROM pg_stat_replication").fetchone()
    shown = "empty" if replay_lag is None else f"{replay_lag.total_seconds() * 1000:.1f} ms"
    return f"replay_lag {shown:>10}   bytes_behind {int(behind):>12,}".replace(",", " ")


def burst_until_replayed(connection: psycopg.Connection, follower: psycopg.Connection) -> float:
    connection.execute("CREATE TABLE lag_test (id int, note text)")
    connection.execute("INSERT INTO lag_test SELECT g, repeat('x', 100) FROM generate_series(1, 200000) g")
    target = connection.execute("SELECT pg_current_wal_lsn()").fetchone()[0]
    started = time.perf_counter()
    while not follower.execute("SELECT pg_wal_lsn_diff(pg_last_wal_replay_lsn(), %s) >= 0", (target,)).fetchone()[0]:
        time.sleep(0.001)
    took = time.perf_counter() - started
    connection.execute("DROP TABLE lag_test")
    return took


def bookings_of(connection: psycopg.Connection, guest: str) -> int:
    return connection.execute("SELECT count(*) FROM reservations WHERE guest_name = %s", (guest,)).fetchone()[0]


def commit_times(connection: psycopg.Connection, mode: str, runs: int = 30) -> str:
    connection.execute(f"SET synchronous_commit = '{mode}'")
    times = []
    for number in range(runs):
        with connection.transaction():
            started = time.perf_counter()
            connection.execute("INSERT INTO commit_test VALUES (%s)", (number,))
        times.append((time.perf_counter() - started) * 1000)
    return f"{min(times):.2f} - {max(times):.2f} ms (median {statistics.median(times):.2f} ms)"


if __name__ == "__main__":
    print("## Step 1 · The replica streams\n")
    reset_database()
    with primary() as connection:
        for row in connection.execute("SELECT state, sync_state FROM pg_stat_replication"):
            print(f"  primary, pg_stat_replication: state {row[0]}, sync_state {row[1]}")
    with replica() as connection:
        print(f"  replica, pg_is_in_recovery(): {connection.execute('SELECT pg_is_in_recovery()').fetchone()[0]}")
        try:
            connection.execute("INSERT INTO rooms VALUES ('R9', 'Suite')")
        except psycopg.Error as error:
            print(f"  replica, INSERT INTO rooms: {str(error).splitlines()[0]}")

    print("\n## Step 2 · How far behind\n")
    with primary() as connection, replica() as follower:
        time.sleep(1)
        print(f"  nothing happening:                    {lag_now(connection)}")
        connection.execute("CREATE TABLE lag_test (id int, note text)")
        connection.execute("INSERT INTO lag_test SELECT g, repeat('x', 100) FROM generate_series(1, 200000) g")
        print(f"  straight after 200 000 rows:          {lag_now(connection)}")
        time.sleep(1)
        print(f"  one second later:                     {lag_now(connection)}")
        connection.execute("DROP TABLE lag_test")
        bursts = [burst_until_replayed(connection, follower) for _ in range(3)]
        print("  three bursts, until the replica had the last row: "
              + ", ".join(f"{seconds * 1000:.0f} ms" for seconds in bursts))

    print("\n## Steps 3-4 · The replica is paused; Maya books and refreshes\n")
    with app() as log, replica() as follower:
        first, _ = book("docs/requests/maya-r7.json")
        time.sleep(0.5)
        show_read("Omar reads R101 (no cookie)", first)
        follower.execute("SELECT pg_wal_replay_pause()")
        print("  replica: SELECT pg_wal_replay_pause()")
        second, cookie = book("docs/requests/maya-r8.json")
        show_read("Maya refreshes, with the cookie", second, cookie)
        show_read("Maya on her laptop, no cookie", second)
        time.sleep(5.2)
        show_read("Maya again 5.2 s later, cookie expired", second, cookie)
        follower.execute("SELECT pg_wal_replay_resume()")
        print("  replica: SELECT pg_wal_replay_resume()")
        time.sleep(0.5)
        show_read("Maya on her laptop, after resume", second)

        print("\n## Step 5, experiment 1 · Stop the replica\n")
        stop_replica()
        print("  replica stopped")
        show_read("Omar reads R101", first)
        book("docs/requests/nora-r7.json")
        start_replica()
        print("  replica started")

        print("\n## Step 5, experiment 2 · Every commit waits for the replica, then the replica stops\n")
        with primary() as connection:
            connection.execute("ALTER SYSTEM SET synchronous_standby_names = '*'")
            connection.execute("ALTER SYSTEM SET synchronous_commit = 'remote_apply'")
            connection.execute("SELECT pg_reload_conf()")
            time.sleep(1)
            print(f"  sync_state: {connection.execute('SELECT sync_state FROM pg_stat_replication').fetchone()[0]}")
            nora, _ = book("docs/requests/nora-r8.json")
            show_read("Omar reads it straight away (no cookie)", nora)
            stop_replica()
            print("  replica stopped")
            answers: list[str] = []
            waiting = threading.Thread(target=lambda: answers.append(book("docs/requests/ali-r7.json", timeout=10)[0]))
            waiting.start()
            time.sleep(3)
            for row in connection.execute("SELECT wait_event, state, query FROM pg_stat_activity WHERE wait_event = 'SyncRep'"):
                print(f"  while it waits, pg_stat_activity: wait_event {row[0]}, state {row[1]}, query {row[2]}")
            print(f"  Ali's bookings while it waits: {bookings_of(connection, 'Ali')}")
            waiting.join()
            start_replica()
            print("  replica started")
            time.sleep(1)
            print(f"  Ali's bookings now: {bookings_of(connection, 'Ali')}")

            print("\n## What one single-row commit cost (30 commits each)\n")
            connection.execute("CREATE TABLE commit_test (n int)")
            print(f"  do not wait for the replica (local):     {commit_times(connection, 'local')}")
            print(f"  until the replica has it on disk (on):   {commit_times(connection, 'on')}")
            print(f"  until the replica applied it (remote_apply): {commit_times(connection, 'remote_apply')}")
            connection.execute("SET synchronous_commit = 'local'")
            connection.execute("DROP TABLE commit_test")

            connection.execute("ALTER SYSTEM RESET synchronous_standby_names")
            connection.execute("ALTER SYSTEM RESET synchronous_commit")
            connection.execute("SELECT pg_reload_conf()")
            time.sleep(1)
            print(f"\n  put back, sync_state: {connection.execute('SELECT sync_state FROM pg_stat_replication').fetchone()[0]}")

    fallbacks = [line.strip() for line in log if "did not answer" in line]
    if fallbacks:
        print("\n## What the app printed when the replica was stopped\n")
        print(f"  {fallbacks[0]}")
