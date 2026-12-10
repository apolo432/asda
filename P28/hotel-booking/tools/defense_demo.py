# tools/defense_demo.py
"""P28: the three required scenarios, run on the hotel app - final room, a repeated request after a lost
reply, and a notification failure. Each prints its start, action, visible result and saved data.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/defense_demo.py

It empties the databases first (docker compose down -v): local, synthetic guests only.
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
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent

import psycopg  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
BROKER_PORT = os.getenv("HOTEL_BROKER_PORT", "6380")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
BASE = "http://localhost:5080"


def stay(guest: str, room: str, check_in: int, check_out: int) -> dict:
    return {"guestName": guest, "guestEmail": f"{guest.lower()}@example.com", "room": room,
            "checkIn": f"2026-11-{check_in:02d}", "checkOut": f"2026-11-{check_out:02d}"}


def sql(query: str) -> list[tuple]:
    with psycopg.connect(host="localhost", port=DB_PORT, dbname="hotel", user="hotel", password="hotel",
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
            with psycopg.connect(host="localhost", port=REPLICA_PORT, dbname="hotel", user="hotel", password="hotel") as r:
                if r.execute("SELECT count(*) FROM rooms").fetchone()[0] == 2:
                    return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The databases did not start")


def broker(action: str) -> None:
    if LOCAL:
        subprocess.run(os.environ[f"EXPERIMENT_BROKER_{action.upper()}"], shell=True, capture_output=True)
    else:
        run("docker", "compose", action, "broker")


def call(method: str, path: str, body: dict | None = None, key: str | None = None,
         timeout: float = 30) -> tuple[int | None, dict]:
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Idempotency-Key"] = key
    request = urllib.request.Request(BASE + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            answer = json.loads(response.read() or b"{}")
            status = response.status
    except urllib.error.HTTPError as error:
        status, answer = error.code, json.loads(error.read())
    except TimeoutError:
        return None, {}
    if isinstance(answer, dict):
        answer.pop("manageToken", None)  # a secret: not printed
    return status, answer


def shown(answer: tuple[int | None, dict]) -> str:
    status, body = answer
    if status is None:
        return "no reply - the client gave up waiting"
    if status >= 400:
        return f"{status} {body.get('title')}"
    return f"{status} {json.dumps(body)}"


class App:
    def __init__(self, **env: str) -> None:
        self.log: list[str] = []
        self.process = subprocess.Popen([sys.executable, "main.py"], cwd=PROJECT,
                                        env={**os.environ, "PYTHONUNBUFFERED": "1", **env},
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=lambda: self.log.extend(l.strip() for l in self.process.stdout), daemon=True).start()
        for _ in range(60):
            try:
                urllib.request.urlopen(f"{BASE}/stats", timeout=1)
                return
            except OSError:
                time.sleep(0.5)

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait()


def pending() -> dict:
    return json.loads(urllib.request.urlopen(f"{BASE}/stats", timeout=5).read())["pendingNotifications"]


def free(check_in: int, check_out: int) -> str:
    return shown(call("GET", f"/rooms/availability?checkIn=2026-11-{check_in:02d}&checkOut=2026-11-{check_out:02d}"))


def final_room() -> None:
    print("## 1 · The final room\n")
    print(f"  start: Nora books R8 for 12-14 Nov: {shown(call('POST', '/reservations', stay('Nora', 'R8', 12, 14)))}")
    print(f"  free rooms for 12-14 Nov: {free(12, 14)}")
    answers: dict[str, tuple] = {}
    threads = [threading.Thread(target=lambda g=g: answers.update({g: call("POST", "/reservations", stay(g, "R7", 12, 14))}))
               for g in ("Maya", "Omar")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print("  action: Maya and Omar ask for R7, 12-14 Nov, at the same moment")
    for guest in ("Maya", "Omar"):
        print(f"  visible: {guest}: {shown(answers[guest])}")
    print(f"  free rooms for 12-14 Nov now: {free(12, 14)}")
    rows = sql("SELECT id, guest_name, room, status FROM reservations WHERE room = 'R7' ORDER BY id")
    print(f"  saved: reservations of R7: {rows}")


def lost_reply() -> None:
    print("\n## 2 · A repeated request after a lost reply\n")
    request = stay("Omar", "R8", 20, 21)
    print(f"  start: free rooms for 20-21 Nov: {free(20, 21)}")
    print("  action: Omar books R8 with Idempotency-Key k-omar-1; his client waits only 0.5 s: "
          f"{shown(call('POST', '/reservations', request, key='k-omar-1', timeout=0.5))}")
    time.sleep(1.5)
    rows = sql("SELECT id, status FROM reservations WHERE room = 'R8' AND check_in = '2026-11-20'")
    print(f"  saved meanwhile: {rows} - the booking was made, only the reply was lost")
    again = call("POST", "/reservations", request, key="k-omar-1")
    print(f"  action: the client sends the same request with the same key: {shown(again)}")
    reservation = again[1].get("id")
    count = sql("SELECT count(*) FROM reservations WHERE room = 'R8' AND check_in = '2026-11-20'")[0][0]
    runs = sql(f"SELECT state, outcome FROM saga_runs WHERE reservation_id = '{reservation}'")
    key = sql("SELECT reservation_id FROM idempotency_keys WHERE key = 'k-omar-1'")
    charges = sql_payments(f"SELECT count(*) FROM charges WHERE request_id = 'c-{reservation}'")
    print(f"  saved: {count} reservation for R8 20-21 Nov; saga run {runs}; key k-omar-1 -> {key[0][0]}; "
          f"{charges[0][0]} charge c-{reservation}")


def notification_fails() -> None:
    print("\n## 3 · The notification fails\n")
    broker("stop")
    print("  start: the broker is stopped, so no confirmation note can leave the hotel")
    booked = call("POST", "/reservations", stay("Maya", "R8", 24, 25))
    print(f"  action: Maya books R8 for 24-25 Nov: {shown(booked)}")
    reservation = booked[1].get("id")
    time.sleep(2)
    print(f"  visible: GET /reservations/{reservation}: {shown(call('GET', f'/reservations/{reservation}'))}")
    print(f"  visible: GET /stats pendingNotifications: {pending()}")
    print(f"  saved: outbox {outbox(reservation)}; emails {emails(reservation)}")
    broker("start")
    print("  action: the broker is started again")
    for _ in range(50):
        if pending()["count"] == 0:
            break
        time.sleep(0.2)
    print(f"  visible: GET /stats pendingNotifications: {pending()}")
    print(f"  saved: outbox {outbox(reservation)}; emails {emails(reservation)}")


def outbox(reservation: str) -> list[tuple]:
    return sql(f"SELECT id, event, sent FROM outbox WHERE reservation_id = '{reservation}'")


def emails(reservation: str) -> list[tuple]:
    return sql(f"SELECT note_id FROM emails WHERE reservation_id = '{reservation}'")


def sql_payments(query: str) -> list[tuple]:
    with psycopg.connect(host="localhost", port=PAYMENTS_PORT, dbname="payments", user="hotel", password="hotel",
                         autocommit=True) as connection:
        return connection.execute(query).fetchall()


if __name__ == "__main__":
    reset()
    # Every booking waits 0.5 s between its check and its save (HOTEL_SLOW_STEP, P09): two requests really
    # are in flight together, and a client that waits only 0.5 s really loses its reply.
    app = App(HOTEL_SLOW_STEP="0.5")
    try:
        final_room()
        lost_reply()
        notification_fails()
    finally:
        app.stop()
        if LOCAL:
            broker("start")
    print("\n  app log lines about the broker:")
    for line in app.log:
        if "broker" in line.lower() or "relay" in line.lower():
            print(f"    {line}")
