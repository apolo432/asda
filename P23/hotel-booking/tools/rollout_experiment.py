# tools/rollout_experiment.py
"""P22: the manage token released without breaking old clients - expand, a canary, a rollback, contract,
then a key rotation - with the audit record as the evidence for every decision.

Run it from the hotel-booking folder, with Docker running and nothing on ports 5080 and 5082:
    python tools/rollout_experiment.py

It empties the databases first (docker compose down -v), so run it only on your laptop. The script plays
the load balancer: it sends each change request either to the stable instance (5080) or to the canary
(5082), in the share the current step says.
"""
from __future__ import annotations

import atexit
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent

import psycopg  # noqa: E402

DB_PORT = os.getenv("HOTEL_DB_PORT", "5432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "5433")
PAYMENTS_PORT = os.getenv("HOTEL_PAYMENTS_PORT", "5434")
LOCAL = os.getenv("EXPERIMENT_LOCAL") == "1"  # the servers without Docker, for checking this script
STABLE, CANARY = 5080, 5082
ROLLBACK_THRESHOLD = 0.01    # more than 1% of a canary's change requests refused with 403: roll back
MINIMUM_REQUESTS = 5         # a canary step decides only after this many requests reached the canary
OLD_KEYS = "k1:dev-only-not-a-secret"
ROTATED_KEYS = "k2:rotated-secret-for-the-lab," + OLD_KEYS
NEW_ONLY = "k2:rotated-secret-for-the-lab"
booked = 0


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
        run("redis-cli", "-p", os.getenv("HOTEL_BROKER_PORT", "6380"), "FLUSHALL")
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


class Instance:
    def __init__(self, port: int, mode: str, keys: str, emails: bool = True) -> None:
        self.port, self.mode = port, mode
        env = {**os.environ, "HOTEL_PORT": str(port), "HOTEL_TOKEN_MODE": mode, "HOTEL_TOKEN_KEYS": keys,
               "HOTEL_EMAILS_IN_APP": "1" if emails else "0"}
        self.process = subprocess.Popen([sys.executable, "main.py"], cwd=PROJECT, env=env,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        atexit.register(self.stop)  # never leave an instance running, even when this script fails
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://localhost:{port}/stats", timeout=1)
                return
            except OSError:
                time.sleep(0.5)
        sys.exit(f"the instance on {port} did not start")

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait()


def call(port: int, method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Reservation-Token"] = token
    request = urllib.request.Request(f"http://localhost:{port}{path}", method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def book() -> tuple[str, str]:
    """A fresh booking on the stable instance: its id and manage token."""
    global booked
    room = "R7" if booked % 2 == 0 else "R8"
    night = date(2027, 1, 1) + timedelta(days=booked // 2)
    guest = f"guest{booked // 2 % 15 + 1}{room}@example.com"
    booked += 1
    time.sleep(0.12)  # under the rate limit of 10 bookings a second (P18)
    status, answer = call(STABLE, "POST", "/reservations", {"guestName": "Guest", "guestEmail": guest, "room": room,
                                                            "checkIn": night.isoformat(),
                                                            "checkOut": (night + timedelta(days=1)).isoformat()})
    assert status == 201, (status, answer)
    return answer["id"], answer["manageToken"]


def traffic(requests: int, old_share: float, canary_share: float) -> dict[int, Counter]:
    """Book and then cancel, `requests` times. Every 1/old_share-th client is old and sends no token;
    every 1/canary_share-th cancel goes to the canary."""
    answers = {STABLE: Counter(), CANARY: Counter()}
    for number in range(requests):
        reservation, token = book()
        old = old_share > 0 and number % round(1 / old_share) == 0
        port = CANARY if canary_share > 0 and number % round(1 / canary_share) == 0 else STABLE
        status, _ = call(port, "DELETE", f"/reservations/{reservation}", token=None if old else token)
        answers[port][status] += 1
    return answers


def audit_since(mark: int) -> str:
    rows = sql(f"SELECT token_mode, tokenless, status, count(*) FROM audit_log WHERE id > {mark} "
               "GROUP BY 1, 2, 3 ORDER BY 1, 2, 3")
    return "; ".join(f"{mode} tokenless={'yes' if tokenless else 'no'} -> {status}: {count}"
                     for mode, tokenless, status, count in rows)


def last_audit_id() -> int:
    return sql("SELECT coalesce(max(id), 0) FROM audit_log")[0][0]


def canary_decision(answers: dict[int, Counter]) -> str:
    total = sum(answers[CANARY].values())
    refused = answers[CANARY][403] / total if total else 0
    if total < MINIMUM_REQUESTS:
        return f"canary saw {total} requests - too few to decide"
    if refused > ROLLBACK_THRESHOLD:
        return f"ROLL BACK: {refused:.0%} of the canary's {total} requests refused (threshold {ROLLBACK_THRESHOLD:.0%})"
    return f"promote: {refused:.0%} of the canary's {total} requests refused (threshold {ROLLBACK_THRESHOLD:.0%})"


if __name__ == "__main__":
    reset()

    print("## Step 1 · Expand: 1.8.0 everywhere (HOTEL_TOKEN_MODE=optional); a third of the clients are old\n")
    stable = Instance(STABLE, "optional", OLD_KEYS)
    mark = last_audit_id()
    answers = traffic(15, old_share=1 / 3, canary_share=0)
    print(f"  stable answered: {dict(answers[STABLE])}")
    print(f"  audit: {audit_since(mark)}")
    tokenless = sql(f"SELECT avg(tokenless::int) FROM audit_log WHERE id > {mark}")[0][0]
    print(f"  tokenless share {float(tokenless):.0%}: the gate to 'required' stays closed (it opens below 1%)")

    print("\n## Step 2 · A canary with 'required' too early: 50% of the traffic, old clients still a third\n")
    canary = Instance(CANARY, "required", OLD_KEYS, emails=False)
    mark = last_audit_id()
    answers = traffic(24, old_share=1 / 3, canary_share=0.5)
    print(f"  stable answered: {dict(answers[STABLE])}; canary answered: {dict(answers[CANARY])}")
    print(f"  audit: {audit_since(mark)}")
    print(f"  decision: {canary_decision(answers)}")
    canary.stop()
    print("  canary stopped; all traffic back on the stable instance (still optional)")

    print("\n## Step 3 · The old clients upgraded (0% old); the canary again, 10% then 50%, then everybody\n")
    canary = Instance(CANARY, "required", OLD_KEYS, emails=False)
    for share, requests in ((0.1, 50), (0.5, 20)):
        mark = last_audit_id()
        answers = traffic(requests, old_share=0, canary_share=share)
        print(f"  canary at {share:.0%}: stable {dict(answers[STABLE])}, canary {dict(answers[CANARY])}; "
              f"{canary_decision(answers)}")
    stable.stop()
    stable = Instance(STABLE, "required", OLD_KEYS)
    print("  contract: the stable instance restarted with 'required' - 2.0.0 everywhere")
    mark = last_audit_id()
    status, _ = call(STABLE, "DELETE", f"/reservations/{book()[0]}")
    print(f"  an old client now: {status}; audit: {audit_since(mark)}")

    print("\n## Step 4 · Rotating the token key: k2 signs, k1 still verifies\n")
    first, first_token = book()
    second, second_token = book()
    print(f"  {first} and {second} booked before the rotation, tokens {first_token.split('.')[0]}.…")
    canary.stop()
    stable.stop()
    stable = Instance(STABLE, "required", ROTATED_KEYS)
    third, third_token = book()
    print(f"  {third} booked after the rotation, token {third_token.split('.')[0]}.…")
    mark = last_audit_id()
    print(f"  cancel {third} with its k2 token: {call(STABLE, 'DELETE', f'/reservations/{third}', token=third_token)[0]}")
    print(f"  cancel {first} with its k1 token: {call(STABLE, 'DELETE', f'/reservations/{first}', token=first_token)[0]}")
    print(f"  audit, accepted changes by key: {sql(f'SELECT key_id, count(*) FROM audit_log WHERE id > {mark} AND status = 204 GROUP BY 1 ORDER BY 1')}")
    stable.stop()
    stable = Instance(STABLE, "required", NEW_ONLY)
    status, _ = call(STABLE, "PUT", f"/reservations/{second}/special-request",
                     {"specialRequest": "late checkout", "basedOn": {}}, token=second_token)
    print(f"  k1 retired too early: {second}'s guest still holds a k1 token and gets {status} - "
          "k1 may go only when no stay signed with it is still ahead")
    stable.stop()

    print("\n## The audit record, in all\n")
    for row in sql("SELECT token_mode, key_id, tokenless, status, count(*) FROM audit_log GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4"):
        print(f"  mode {row[0]:<8} key {str(row[1]):<5} tokenless {'yes' if row[2] else 'no ':<3} -> {row[3]}: {row[4]}")
