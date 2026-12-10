# tools/extraction_experiment.py
"""Rehearses the P14 extraction end to end and prints the evidence for docs/extraction-trace.md.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/extraction_experiment.py

It empties all the databases first (docker compose down -v), so run it only on your laptop.

  1  before: the app sends the emails itself (HOTEL_EMAILS_IN_APP=1)
  2  cutover: copy the email record, restart the app with the gate at 0, start the notification service
  3  the notification service is down while a guest books; then it comes back
  4  an email release: the notification service restarts while the booking API keeps answering
  5  rollback: stop the service, copy the record back, restart the app with the gate at 1
  At the end: every note emailed exactly once, by whichever program owned the emails at the time.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent

import psycopg  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
NOTIFY_PORT = os.getenv("HOTEL_NOTIFY_PORT", "5435")
BROKER_PORT = os.getenv("HOTEL_BROKER_PORT", "6380")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
BASE = "http://localhost:5080"
EMAIL_LINE = re.compile(r"Email for (R\d+) sent \(note (\d+)\)")


def sql(port: str, database: str, query: str, user: str = "hotel") -> list[tuple]:
    with psycopg.connect(host="localhost", port=port, dbname=database, user=user, password=user,
                         autocommit=True) as connection:
        return connection.execute(query).fetchall()


def run(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=PROJECT).stdout.strip()


def reset() -> None:
    if LOCAL:
        admin = os.getenv("EXPERIMENT_ADMIN_USER", "postgres")
        for port, database, owner, script in ((DB_PORT, "hotel", "hotel", "db/init.sql"),
                                              (PAYMENTS_PORT, "payments", "hotel", "db/payments.sql"),
                                              (NOTIFY_PORT, "notifications", "notify", "db/notifications.sql")):
            with psycopg.connect(host="localhost", port=port, dbname="postgres", user=admin, autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)")
                c.execute(f"CREATE DATABASE {database} OWNER {owner}")
            run("psql", "-q", "-h", "localhost", "-p", port, "-U", owner, "-d", database, "-f", script)
        run("redis-cli", "FLUSHALL")
        run("redis-cli", "-p", BROKER_PORT, "FLUSHALL")
    else:
        run("docker", "compose", "down", "-v")
        run("docker", "compose", "up", "-d", "--wait")
    for _ in range(120):
        try:
            if sql(REPLICA_PORT, "hotel", "SELECT count(*) FROM rooms")[0][0] == 2 \
                    and sql(NOTIFY_PORT, "notifications", "SELECT count(*) FROM emails", "notify")[0][0] == 0:
                return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The databases did not start: check docker compose ps")


class Program:
    """One running program, with everything it prints kept for later."""

    def __init__(self, name: str, script: str, **env: str) -> None:
        self.name = name
        self.log: list[str] = []
        self.process = subprocess.Popen([sys.executable, script], cwd=PROJECT,
                                        env={**os.environ, "PYTHONUNBUFFERED": "1", **env},
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=lambda: self.log.extend(self.process.stdout), daemon=True).start()

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait()


ALL_EMAILS: list[tuple[str, str, str]] = []  # (program, reservation, note)


def collect(program: Program) -> None:
    for line in program.log:
        found = EMAIL_LINE.search(line)
        if found:
            ALL_EMAILS.append((program.name, found.group(1), found.group(2)))


def start_app(gate: str) -> Program:
    app = Program(f"booking app (HOTEL_EMAILS_IN_APP={gate})", "main.py", HOTEL_EMAILS_IN_APP=gate)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"{BASE}/stats", timeout=1)
            return app
        except OSError:
            if app.process.poll() is not None:
                sys.exit("python main.py stopped:\n" + "".join(app.log))
            time.sleep(0.5)
    sys.exit("python main.py did not answer")


def start_service() -> Program:
    service = Program("notification service", "notification_service.py")
    time.sleep(1)
    return service


def book(request_file: str) -> str:
    request = urllib.request.Request(f"{BASE}/reservations", method="POST",
                                     data=(PROJECT / request_file).read_bytes().strip(),
                                     headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            answer = f"{response.status} {response.read().decode()}"
    except urllib.error.HTTPError as error:
        answer = f"{error.code} {error.read().decode()}"
    print(f"  POST {request_file}: {answer}  ({(time.perf_counter() - started) * 1000:.0f} ms)")
    return answer


def wait_for_email(program: Program, note: str, seconds: float = 10) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if any(f"(note {note})" in line for line in program.log):
            line = next(line for line in program.log if f"(note {note})" in line)
            print(f"  {program.name}: {line.strip()}")
            return
        time.sleep(0.2)
    print(f"  {program.name}: no email for note {note} within {seconds:.0f} s")


def records() -> str:
    hotel = [row[0] for row in sql(DB_PORT, "hotel", "SELECT note_id FROM emails ORDER BY 1")]
    service = [row[0] for row in sql(NOTIFY_PORT, "notifications", "SELECT note_id FROM emails ORDER BY 1", "notify")]
    return f"emails in the hotel database: {hotel or 'none'}; in the notification service's database: {service or 'none'}"


def broker(*command: str) -> str:
    cli = ["redis-cli", "-p", BROKER_PORT] if LOCAL else ["docker", "compose", "exec", "broker", "redis-cli"]
    return " ".join(run(*cli, *command).split())


def move(direction: str) -> None:
    print(f"  python tools/move_emails.py {direction}: {run(sys.executable, 'tools/move_emails.py', direction)}")


if __name__ == "__main__":
    reset()

    print("## 1 · Before: the app sends the emails (HOTEL_EMAILS_IN_APP=1)\n")
    app = start_app("1")
    book("docs/requests/maya-r7.json")
    wait_for_email(app, "9001")
    app.stop()
    collect(app)
    print(f"  {records()}")

    print("\n## 2 · Cutover\n")
    move("--to-service")
    app = start_app("0")
    print(f"  booking app: {next((l.strip() for l in app.log if 'Emails:' in l), '')}")
    service = start_service()
    book("docs/requests/nora-r8.json")
    wait_for_email(service, "9002")
    print(f"  {records()}")

    print("\n## 3 · The notification service is down while a guest books\n")
    service.stop()
    collect(service)
    print("  notification service stopped")
    book("docs/requests/nora-r7.json")
    time.sleep(1.5)
    print(f"  outbox: {sql(DB_PORT, 'hotel', 'SELECT id, sent FROM outbox ORDER BY id')}")
    print(f"  broker: XLEN notes = {broker('XLEN', 'notes')}; the email group has not read note 9003 yet")
    service = start_service()
    wait_for_email(service, "9003")

    print("\n## 4 · An email release: the notification service restarts, the booking API keeps answering\n")
    pid = app.process.pid
    service.stop()
    collect(service)
    answers = [urllib.request.urlopen(f"{BASE}/stats", timeout=2).status for _ in range(5)]
    service = start_service()
    print(f"  while the service was being replaced, GET /stats answered {answers}; the booking app's process "
          f"is the same one ({'yes' if app.process.pid == pid and app.process.poll() is None else 'no'})")
    book("docs/requests/omar-r8-december.json")
    wait_for_email(service, "9004")

    print("\n## 5 · Rollback\n")
    service.stop()
    collect(service)
    app.stop()
    collect(app)
    move("--back")
    app = start_app("1")
    book("docs/requests/maya-r8.json")
    wait_for_email(app, "9005")
    time.sleep(2)  # anything already handled must not come back as a second email
    app.stop()
    collect(app)
    print(f"  {records()}")

    print("\n## Every email sent, by whom\n")
    for program, reservation, note in ALL_EMAILS:
        print(f"  note {note} ({reservation}): {program}")
    counts = Counter(note for _, _, note in ALL_EMAILS)
    twice = sorted(note for note, count in counts.items() if count > 1)
    print(f"\n  {len(counts)} notes, {len(ALL_EMAILS)} emails; sent twice: {twice or 'none'}")
