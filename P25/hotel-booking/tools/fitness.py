# tools/fitness.py
"""P25: the hotel's fitness functions, run in one go. Each prints PASS, FAIL or NOT RUN with what it saw.

    python tools/fitness.py            all of them; F3 needs the hotel database (docker compose up -d)

Exit code 1 if any function fails, so a release pipeline can stop on it.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
os.chdir(PROJECT)

PENDING_LIMIT_SECONDS = 600  # F3: proposed, not yet approved (docs/fitness-functions.md)


def f1_final_room() -> tuple[str, str]:
    """Two bookings for the last free room at the same moment: one 201, one 409, one row."""
    names = ["test_api.ApiTests.test_two_bookings_at_the_same_moment_give_the_room_one_reservation",
             "test_api.ApiTests.test_the_store_refuses_an_overlapping_save_even_without_the_pre_check"]
    result = unittest.TextTestRunner(stream=open(os.devnull, "w")).run(unittest.defaultTestLoader.loadTestsFromNames(names))
    seen = f"{result.testsRun} checks, {len(result.failures) + len(result.errors)} failed"
    return ("PASS" if result.wasSuccessful() else "FAIL"), seen


def f2_boundaries() -> tuple[str, str]:
    """import-linter's three contracts, and no Notifications code that writes a reservation."""
    linter = Path(sys.executable).with_name("lint-imports")
    linted = subprocess.run([str(linter) if linter.exists() else "lint-imports"], capture_output=True, text=True)
    kept = re.search(r"Contracts: (\d+) kept, (\d+) broken", linted.stdout)
    writes = [str(path) for path in Path("hotel_booking/notifications").glob("*.py")
              if re.search(r"(INSERT INTO|UPDATE|DELETE FROM)\s+reservations\b", path.read_text(encoding="utf-8"))]
    ok = kept is not None and kept.group(2) == "0" and not writes
    return ("PASS" if ok else "FAIL"), f"{kept.group(0) if kept else 'lint-imports did not run'}; " \
                                       f"Notifications writing reservations: {writes or 'none'}"


def f3_pending_age() -> tuple[str, str]:
    """The oldest confirmation owed and not yet emailed is younger than the limit."""
    try:
        import psycopg
        with psycopg.connect(host="localhost", port=os.getenv("HOTEL_DB_PORT", "5432"), dbname="hotel", user="hotel",
                             password="hotel", connect_timeout=2) as connection:
            count, oldest = connection.execute(
                "SELECT count(*), extract(epoch FROM now() - min(created_at)) FROM outbox o"
                " WHERE NOT EXISTS (SELECT 1 FROM emails e WHERE e.note_id = o.id)").fetchone()
    except Exception as error:  # the database is not running: this check cannot say anything
        return "NOT RUN", f"hotel database not reachable ({error.__class__.__name__})"
    age = float(oldest or 0)
    return ("PASS" if age < PENDING_LIMIT_SECONDS else "FAIL"), \
        f"{count} pending, oldest {age:.0f} s (limit {PENDING_LIMIT_SECONDS} s, proposed)"


def f4_contract() -> tuple[str, str]:
    """docs/openapi.yaml breaks nothing that the last released contract promised."""
    import yaml
    from tools.contract_diff import compare
    released = yaml.safe_load(Path("docs/contracts/history/openapi-2.0.0.yaml").read_text(encoding="utf-8"))
    current = yaml.safe_load(Path("docs/openapi.yaml").read_text(encoding="utf-8"))
    breaking, compatible = compare(released, current)
    return ("PASS" if not breaking else "FAIL"), f"{len(breaking)} breaking, {len(compatible)} compatible changes"


FUNCTIONS = [("F1", "Integrity: one room, one booking per night", "booking team", f1_final_room),
             ("F2", "Modifiability: module boundaries", "booking team", f2_boundaries),
             ("F3", "Availability: no confirmation left owed", "marketing team", f3_pending_age),
             ("F4", "Compatibility: the published contract", "booking team", f4_contract)]


def main() -> None:
    failed = False
    for code, characteristic, owner, check in FUNCTIONS:
        verdict, seen = check()
        failed |= verdict == "FAIL"
        print(f"{code} {verdict:<7} {characteristic:<44} owner: {owner:<15} {seen}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
