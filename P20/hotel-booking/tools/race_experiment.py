# tools/race_experiment.py
"""Runs every P09 experiment and prints the evidence for docs/interleaving.md.

Run it from the hotel-booking folder, with Docker running and nothing on ports 5080 and 5081:
    python tools/race_experiment.py

It empties the database several times (docker compose down -v), so run it only on your laptop.
The order is 1, 3, 5, 6, 4, 7: Step 7 needs the double booking that Step 4 leaves behind.

"Before" (Steps 1, 4, 5 and 6) is the P09 database with the exclusion constraint dropped:
the same tables the app had at the end of P08, plus the id sequence from Step 1.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request
from contextlib import contextmanager

import psycopg

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
DSN = f"host=localhost port={DB_PORT} user=hotel password=hotel dbname=hotel"
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # PostgreSQL and Redis without Docker, for checking this script
OVERLAP = ("SELECT count(*) FROM reservations WHERE room = 'R7' AND status = 'Confirmed' "
           "AND check_in < '2026-11-14' AND '2026-11-12' < check_out")
INSERT = ("INSERT INTO reservations (id, guest_name, guest_email, room, check_in, check_out, status) "
          "VALUES (%s, %s, %s, 'R7', '2026-11-12', '2026-11-14', 'Confirmed')")


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True).stdout.strip()


def reset_database() -> None:
    """A fresh database from db/init.sql (with the constraint) and an empty Redis."""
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


def sql(statement: str, *params) -> str:
    """One statement in its own transaction; returns what psql would print, or the error."""
    try:
        with psycopg.connect(DSN, autocommit=True) as connection:
            cursor = connection.execute(statement, params or None)
            return cursor.statusmessage or ""
    except psycopg.Error as error:
        return "ERROR:  " + str(error).strip().replace("\n", "\n")


def before_repair() -> None:
    """The database as it was before Step 7: no exclusion constraint."""
    sql("ALTER TABLE reservations DROP CONSTRAINT reservations_no_overlap")


def show_r7() -> None:
    with psycopg.connect(DSN) as connection:
        rows = connection.execute(
            "SELECT id, room, check_in, check_out, status FROM reservations WHERE room = 'R7' ORDER BY id").fetchall()
    print("  id  | room |  check_in  | check_out  |  status")
    print("------+------+------------+------------+-----------")
    for row in rows:
        print(f" {row[0]:<4} | {row[1]:<4} | {row[2]} | {row[3]} | {row[4]}")
    print(f"({len(rows)} row{'s' if len(rows) != 1 else ''})")


@contextmanager
def apps(*ports: int):
    """Starts python main.py once per port, with HOTEL_SLOW_STEP=1, and stops them at the end."""
    processes = []
    for port in ports:
        env = {**os.environ, "HOTEL_SLOW_STEP": "1", "HOTEL_PORT": str(port)}
        processes.append(subprocess.Popen([sys.executable, "main.py"], env=env,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    try:
        for port, process in zip(ports, processes):
            for _ in range(60):
                try:
                    urllib.request.urlopen(f"http://localhost:{port}/stats", timeout=1)
                    break
                except OSError:
                    if process.poll() is not None:
                        sys.exit(f"python main.py on port {port} stopped: is the port free and is Docker running?")
                    time.sleep(0.5)
        yield
    finally:
        for process in processes:
            process.terminate()
            process.wait()


def race(*args: str) -> None:
    print(run(sys.executable, "tools/race_http.py", *args))


class Timeline:
    def __init__(self) -> None:
        self.start = time.perf_counter()
        self.lines: list[tuple[float, str, str]] = []
        self.lock = threading.Lock()

    def now(self) -> float:
        return time.perf_counter() - self.start

    def log(self, who: str, text: str) -> None:
        with self.lock:
            self.lines.append((self.now(), who, text))

    def print(self) -> None:
        for at, who, text in sorted(self.lines, key=lambda line: line[0]):
            print(f" {at:5.2f}s  {who:<5}  {text}")


def step5_for_update() -> None:
    sql("CREATE TABLE room_booking_guard (room text PRIMARY KEY, version integer NOT NULL DEFAULT 0)")
    sql("INSERT INTO room_booking_guard (room) VALUES ('R7'), ('R8')")
    timeline = Timeline()
    waited: dict[str, float] = {}

    def maya() -> None:
        with psycopg.connect(DSN) as connection:
            timeline.log("Maya", "BEGIN")
            connection.execute("SELECT version FROM room_booking_guard WHERE room = 'R7' FOR UPDATE")
            timeline.log("Maya", "SELECT ... FOR UPDATE returned, so Maya holds the lock on R7")
            seen = connection.execute(OVERLAP).fetchone()[0]
            timeline.log("Maya", f"overlap check sees {seen}")
            time.sleep(1.0)  # the transaction stays open for a second, as a slow booking would
            connection.execute(INSERT, ("R101", "Maya", "maya@example.com"))
            timeline.log("Maya", "INSERT R101")
            connection.commit()
            timeline.log("Maya", "COMMIT, which releases the lock")

    def omar() -> None:
        time.sleep(0.1)
        with psycopg.connect(DSN) as connection:
            timeline.log("Omar", "BEGIN")
            timeline.log("Omar", "SELECT ... FOR UPDATE  ... waiting ...")
            asked = time.perf_counter()
            connection.execute("SELECT version FROM room_booking_guard WHERE room = 'R7' FOR UPDATE")
            waited["Omar"] = time.perf_counter() - asked
            timeline.log("Omar", "... the wait ends, Omar now holds the lock")
            seen = connection.execute(OVERLAP).fetchone()[0]
            timeline.log("Omar", f"overlap check sees {seen}")
            if seen:
                timeline.log("Omar", "refuses: Unavailable")
            else:
                connection.execute(INSERT, ("R102", "Omar", "omar@example.com"))
                timeline.log("Omar", "INSERT R102")
            connection.commit()

    threads = [threading.Thread(target=maya), threading.Thread(target=omar)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    timeline.print()
    with psycopg.connect(DSN) as connection:
        confirmed = connection.execute(OVERLAP).fetchone()[0]
    print(f"\nConfirmed reservations for R7: {confirmed}")
    print(f"Omar waited {waited['Omar']:.2f} seconds for a room he was never going to get.")


def step6_version_check() -> None:
    sql("DELETE FROM reservations")
    sql("UPDATE room_booking_guard SET version = 0")
    timeline = Timeline()
    slowest: list[float] = []

    def timed(connection, statement: str, *params):
        started = time.perf_counter()
        cursor = connection.execute(statement, params or None)
        slowest.append(time.perf_counter() - started)
        return cursor

    def maya() -> None:
        with psycopg.connect(DSN) as connection:
            timeline.log("Maya", "BEGIN")
            version = timed(connection, "SELECT version FROM room_booking_guard WHERE room = 'R7'").fetchone()[0]
            timeline.log("Maya", f"reads version = {version}   (a plain SELECT: no lock, no wait)")
            seen = timed(connection, OVERLAP).fetchone()[0]
            timeline.log("Maya", f"overlap check sees {seen}")
            time.sleep(1.0)  # Maya is slow; Omar books in the meantime
            claimed = timed(connection, "UPDATE room_booking_guard SET version = version + 1 "
                                        "WHERE room = 'R7' AND version = %s", version).rowcount
            if claimed == 0:
                timeline.log("Maya", f"UPDATE ... WHERE version = {version} matched 0 rows, so somebody else booked first")
                connection.rollback()
                timeline.log("Maya", "ROLLBACK, then try again")
                version = timed(connection, "SELECT version FROM room_booking_guard WHERE room = 'R7'").fetchone()[0]
                timeline.log("Maya", f"reads version = {version}")
                seen = timed(connection, OVERLAP).fetchone()[0]
                timeline.log("Maya", f"overlap check sees {seen}")
                timeline.log("Maya", "refuses: Unavailable" if seen else "would book now")
            connection.commit()

    def omar() -> None:
        time.sleep(0.1)
        with psycopg.connect(DSN) as connection:
            timeline.log("Omar", "BEGIN")
            version = timed(connection, "SELECT version FROM room_booking_guard WHERE room = 'R7'").fetchone()[0]
            timeline.log("Omar", f"reads version = {version}   (the same {version}; Omar did not wait either)")
            seen = timed(connection, OVERLAP).fetchone()[0]
            timeline.log("Omar", f"overlap check sees {seen}")
            claimed = timed(connection, "UPDATE room_booking_guard SET version = version + 1 "
                                        "WHERE room = 'R7' AND version = %s", version).rowcount
            timeline.log("Omar", f"UPDATE ... WHERE version = {version} matched {claimed} row, so Omar owns the claim")
            timed(connection, INSERT, "R102", "Omar", "omar@example.com")
            timeline.log("Omar", "INSERT R102")
            connection.commit()
            timeline.log("Omar", "COMMIT")

    threads = [threading.Thread(target=maya), threading.Thread(target=omar)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    timeline.print()
    with psycopg.connect(DSN) as connection:
        confirmed = connection.execute(OVERLAP).fetchone()[0]
    print(f"\nConfirmed reservations for R7: {confirmed}")
    print(f"Nobody waited for a lock: the slowest statement took {max(slowest) * 1000:.1f} ms. "
          "The request that lost did its work twice instead.")


ADD_CONSTRAINT = ("ALTER TABLE reservations ADD CONSTRAINT reservations_no_overlap EXCLUDE USING gist ("
                  "room WITH =, daterange(check_in, check_out, '[)') WITH &&) WHERE (status = 'Confirmed')")


if __name__ == "__main__":
    print("## Step 1 · Reproduce the double booking (one instance, HOTEL_SLOW_STEP=1, no constraint)\n")
    reset_database()
    before_repair()
    with apps(5080):
        race()
    print()
    show_r7()

    print("\n## Step 3 · A lock inside the app (python main.py --race, the list store)\n")
    print(run(sys.executable, "main.py", "--race"))

    print("\n## Step 5 · SELECT ... FOR UPDATE on a guard row (no constraint)\n")
    reset_database()
    before_repair()
    step5_for_update()

    print("\n## Step 6 · Optimistic version check (same guard row)\n")
    step6_version_check()

    print("\n## Step 4 · A second instance (5080 and 5081, one database, no constraint)\n")
    reset_database()
    before_repair()
    with apps(5080, 5081):
        race("http://localhost:5081")
    print()
    show_r7()

    print("\n## Step 7 · The exclusion constraint\n")
    print("7.1 ALTER TABLE over the double booking Step 4 left:")
    print(sql(ADD_CONSTRAINT))
    print("\n7.2 UPDATE reservations SET status = 'Cancelled' WHERE id = 'R102';")
    print(sql("UPDATE reservations SET status = 'Cancelled' WHERE id = 'R102'"))
    print("\n7.3 the same ALTER TABLE again:")
    print(sql(ADD_CONSTRAINT))
    print("\nDirect INSERT in psql, with the app not involved:")
    print(sql("INSERT INTO reservations (id, guest_name, guest_email, room, check_in, check_out, status) "
              "VALUES ('R999', 'Direct Insert', 'direct@example.com', 'R7', '2026-11-13', '2026-11-15', 'Confirmed')"))

    print("\n## Step 7 · The race, repaired (fresh database from db/init.sql, two instances)\n")
    reset_database()
    with apps(5080, 5081):
        race("http://localhost:5081")
    print()
    show_r7()
