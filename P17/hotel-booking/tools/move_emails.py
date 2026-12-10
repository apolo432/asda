# tools/move_emails.py
"""P14 migration step: copy the record of sent emails between the two databases.

  python tools/move_emails.py --to-service   hotel database -> notification service (before the cutover)
  python tools/move_emails.py --back         notification service -> hotel database (before a rollback)

Run it with the booking app stopped and the notification service stopped, so nobody sends an email while
the record is being copied. Rows already there are left alone, so running it twice changes nothing. Why
it is needed: a note the old reader had handed over but not yet acknowledged is handed to the new reader
again, and only this record stops it from becoming a second email.
"""
from __future__ import annotations

import os
import sys

import psycopg

HOTEL = (f"host=localhost port={os.getenv('HOTEL_DB_PORT', '5432')} dbname=hotel "
         "user=hotel password=hotel")
SERVICE = (f"host=localhost port={os.getenv('HOTEL_NOTIFY_PORT', '5435')} dbname=notifications "
           "user=notify password=notify")


def copy(source_dsn: str, target_dsn: str) -> tuple[int, int]:
    with psycopg.connect(source_dsn) as source, psycopg.connect(target_dsn) as target:
        rows = source.execute("SELECT note_id, reservation_id, sent_at FROM emails ORDER BY note_id").fetchall()
        copied = 0
        for row in rows:
            copied += target.execute("INSERT INTO emails (note_id, reservation_id, sent_at) VALUES (%s, %s, %s) "
                                     "ON CONFLICT (note_id) DO NOTHING", row).rowcount
        return len(rows), copied


if __name__ == "__main__":
    if sys.argv[1:] == ["--to-service"]:
        found, copied = copy(HOTEL, SERVICE)
        print(f"emails: {found} in the hotel database, {copied} copied to the notification service")
    elif sys.argv[1:] == ["--back"]:
        found, copied = copy(SERVICE, HOTEL)
        print(f"emails: {found} in the notification service, {copied} copied back to the hotel database")
    else:
        sys.exit(__doc__)
