# tools/threat_demo.py
"""P21: threat T1 demonstrated - a stranger changes Maya's booking by guessing its id - first against the
P20 app (../../P20/hotel-booking, no mitigation), then against this one. Prints expected and actual.

Run it from the hotel-booking folder, with Docker running and nothing on port 5080:
    python tools/threat_demo.py

It empties the databases before each app (docker compose down -v), so run it only on your laptop.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
P20 = PROJECT.parent.parent / "P20" / "hotel-booking"

import psycopg  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
BASE = "http://localhost:5080"
MAYA = {"guestName": "Maya", "guestEmail": "maya@example.com", "room": "R7", "checkIn": "2026-11-12", "checkOut": "2026-11-14"}


def run(*command: str, cwd: Path = PROJECT) -> str:
    return subprocess.run(command, capture_output=True, text=True, cwd=cwd).stdout.strip()


def reset(project: Path) -> None:
    if LOCAL:
        admin = os.getenv("EXPERIMENT_ADMIN_USER", "postgres")
        for port, database, script in ((DB_PORT, "hotel", "db/init.sql"), (PAYMENTS_PORT, "payments", "db/payments.sql")):
            with psycopg.connect(host="localhost", port=port, dbname="postgres", user=admin, autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)")
                c.execute(f"CREATE DATABASE {database} OWNER hotel")
            run("psql", "-q", "-h", "localhost", "-p", port, "-U", "hotel", "-d", database, "-f", script, cwd=project)
        run("redis-cli", "FLUSHALL")
        run("redis-cli", "-p", os.getenv("HOTEL_BROKER_PORT", "6380"), "FLUSHALL")
    else:
        run("docker", "compose", "down", "-v", cwd=project)
        run("docker", "compose", "up", "-d", "--wait", cwd=project)
    for _ in range(120):
        try:
            with psycopg.connect(host="localhost", port=REPLICA_PORT, dbname="hotel", user="hotel", password="hotel") as r:
                if r.execute("SELECT count(*) FROM rooms").fetchone()[0] == 2:
                    return
        except psycopg.Error:
            pass
        time.sleep(0.5)
    sys.exit("The databases did not start")


def call(method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict | None]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Reservation-Token"] = token
    request = urllib.request.Request(BASE + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def attack(project: Path, label: str, expected: dict[str, int]) -> list[tuple[str, int, int]]:
    print(f"\n## {label}\n")
    reset(project)
    app = subprocess.Popen([sys.executable, "main.py"], cwd=project, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"{BASE}/stats", timeout=1)
                break
            except OSError:
                time.sleep(0.5)
        status, booked = call("POST", "/reservations", MAYA)
        token = booked.get("manageToken")
        print(f"  Maya books: {status} {booked}")
        rows = []
        for name, method, path, body, use in (
                ("Omar rewrites R101's special request", "PUT", "/reservations/R101/special-request",
                 {"specialRequest": "please cancel", "basedOn": {}}, None),
                ("Omar cancels R101, a guessed id", "DELETE", "/reservations/R101", None, None),
                ("Omar cancels R101 with a made-up token", "DELETE", "/reservations/R101", None, "k1.AAAAAAAAAAAAAAAAAAAAAA"),
                ("Maya cancels R101 with her token", "DELETE", "/reservations/R101", None, token)):
            if use is None and name.startswith("Maya"):
                continue
            status, answer = call(method, path, body, use)
            rows.append((name, expected[name], status))
            print(f"  {name}: expected {expected[name]}, actual {status} {answer if answer else ''}")
        _, page = call("GET", "/reservations/R101")
        print(f"  afterwards, GET /reservations/R101: {page}")
        return rows
    finally:
        app.terminate()
        app.wait()


if __name__ == "__main__":
    before = attack(P20, "P20, no mitigation: anybody who guesses R101 owns it",
                    {"Omar rewrites R101's special request": 403, "Omar cancels R101, a guessed id": 403,
                     "Omar cancels R101 with a made-up token": 403})
    after = attack(PROJECT, "P21, with the manage token",
                   {"Omar rewrites R101's special request": 403, "Omar cancels R101, a guessed id": 403,
                    "Omar cancels R101 with a made-up token": 403, "Maya cancels R101 with her token": 204})
    print("\n## Expected and actual\n")
    for label, rows in (("P20", before), ("P21", after)):
        for name, expected, actual in rows:
            print(f"  {label} | {name} | expected {expected} | actual {actual} | {'pass' if expected == actual else 'FAIL'}")
